#!/usr/bin/env python3
"""06_treatment/src/build_treatment.py

Per drop (the second drop): builds the binary treatment G for each of the two
pretreatment files of 05_pretreatment (normal and nonmega), keeps only the courts
that used mega masters, and writes the tables with G attached.

G, from the pair's latest hearing in the second drop (build_drop2_status.py):
    nonmega file: G = 1 if belongs_to_mega_master_d2 = 1; G = 0 if it is 0.
    normal file:  G = 1 if belongs_to_mega_master_d2 = 1;
                  G = 0 if n_primary_cases_d2 <= normal_threshold (still a normal docket).
                  A pair on an in-between docket (more than normal_threshold primary cases but
                  not a mega master) gets no G and is left out of this file.

Overlap: courts (BASE_CITY_CODE, the court of the first drop's hearing) with no G = 1
pair in the file are dropped, since they can't be compared. The count of G = 1 / G = 0 per
court is written to output/court_overlap/<file>/<drop>.csv.

Only pairs that appear in the second drop (and have a G) are kept, so this is the
05 table joined to the treatment on IDNCASE and IDNPROCEEDING, not a left join: a row
without a G can't be analysed. The rows lost at each step are in the build json.

Writes output/tbl_treatment_normal/<drop>.parquet and
       output/tbl_treatment_nonmega/<drop>.parquet.

The first drop is read from the environment variable DROP1 (the Makefile sets it).

Usage: python3 src/build_treatment.py --drop 2026-0501

Date: Dec, 2026.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, input_path, output_dir, table_path, build_path, write_parquet

drop1 = os.environ.get("DROP1", "2026-0301")
normal_threshold = 25   # same value as is_normal in 05_pretreatment

# name, 05 table, G definition
samples = {
    "normal": (
        "tbl_pre_normal",
        f"""CASE WHEN s.belongs_to_mega_master_d2 = 1 THEN 1
                 WHEN s.n_primary_cases_d2 <= {normal_threshold} THEN 0 END"""),
    "nonmega": (
        "tbl_pre_nonmega",
        """CASE WHEN s.belongs_to_mega_master_d2 = 1 THEN 1
                WHEN s.belongs_to_mega_master_d2 = 0 THEN 0 END"""),
}


def treat_one(db, name, pre_pq, g_expr, status_view, csv_path, parquet):

    """Builds one treatment table and returns its report."""

    db.sql(f"CREATE TEMP VIEW pre_{name} AS SELECT * FROM read_parquet('{pre_pq}')")
    n_pre = db.sql(f"SELECT count(*) FROM pre_{name}").fetchall()[0][0]

    # pairs of the 05 table that appear in the second drop, with G
    db.sql(f"""
        CREATE TEMP TABLE joined_{name} AS
        SELECT b.*, s.ADJ_DATE_d2, s.ADJ_TIME_START_SHIFT_d2, s.BASE_CITY_CODE_d2,
               s.IJ_CODE_d2, s.n_primary_cases_d2, s.n_all_cases_d2,
               s.belongs_to_mega_master_d2, {g_expr} AS G
        FROM pre_{name} b
        JOIN {status_view} s ON b.IDNCASE = s.IDNCASE AND b.IDNPROCEEDING = s.IDNPROCEEDING
    """)
    n_in_drop2 = db.sql(f"SELECT count(*) FROM joined_{name}").fetchall()[0][0]
    n_with_g = db.sql(f"SELECT count(*) FROM joined_{name} WHERE G IS NOT NULL").fetchall()[0][0]

    # courts, and which ones used mega masters
    db.sql(f"""
        CREATE TEMP TABLE courts_{name} AS
        SELECT BASE_CITY_CODE, count(*) AS n_pairs, sum(G) AS n_g1, count(*) - sum(G) AS n_g0
        FROM joined_{name} WHERE G IS NOT NULL
        GROUP BY BASE_CITY_CODE
    """)
    tmp_csv = csv_path.with_suffix(".csv.tmp")
    db.sql(f"""COPY (SELECT *, n_g1 > 0 AS kept FROM courts_{name} ORDER BY n_g1 DESC, BASE_CITY_CODE)
               TO '{tmp_csv}' (FORMAT csv, HEADER)""")
    tmp_csv.rename(csv_path)

    write_parquet(db, f"""
        SELECT j.* FROM joined_{name} j
        JOIN courts_{name} c ON j.BASE_CITY_CODE = c.BASE_CITY_CODE
        WHERE j.G IS NOT NULL AND c.n_g1 > 0
    """, parquet)

    n_final, n_g1, n_cases = db.sql(f"""
        SELECT count(*), count(*) FILTER (WHERE G = 1), count(DISTINCT IDNCASE)
        FROM read_parquet('{parquet}')""").fetchall()[0]
    n_courts, n_courts_kept = db.sql(
        "SELECT count(*), count(*) FILTER (WHERE n_g1 > 0) FROM courts_" + name).fetchall()[0]
    n_null_court = db.sql(f"""SELECT count(*) FROM joined_{name}
                              WHERE G IS NOT NULL AND BASE_CITY_CODE IS NULL""").fetchall()[0][0]
    n_court_moved = db.sql(f"""
        SELECT count(*) FROM read_parquet('{parquet}')
        WHERE BASE_CITY_CODE_d2 IS DISTINCT FROM BASE_CITY_CODE""").fetchall()[0][0]
    return {
        "funnel": [
            {"step": f"rows of the {pre_pq.parent.name} table", "n_rows": n_pre, "rows_dropped": None},
            {"step": "pair appears in the second drop", "n_rows": n_in_drop2,
             "rows_dropped": n_pre - n_in_drop2},
            {"step": "G is defined", "n_rows": n_with_g, "rows_dropped": n_in_drop2 - n_with_g},
            {"step": "court has at least one G = 1 pair", "n_rows": n_final,
             "rows_dropped": n_with_g - n_final},
        ],
        "final": {"n_rows": n_final, "n_cases": n_cases, "n_treated": n_g1,
                  "n_control": n_final - n_g1},
        "courts": {"with_g_defined": n_courts, "kept": n_courts_kept,
                   "dropped_no_mega_master": n_courts - n_courts_kept,
                   "rows_with_null_court": n_null_court},
        "rows_where_court_changed_in_d2": n_court_moved,
        "output_parquet": parquet.parent.name + "/" + parquet.name,
        "court_overlap_csv": csv_path.parent.name + "/" + csv_path.name,
    }


def main():
    drop = parse_drop()
    status_pq = table_path(__file__, "tbl_drop2_status", drop, intermediate=True)
    build = build_path(__file__, "build_treatment", drop)
    if not status_pq.exists():
        raise SystemExit(f"Missing input {status_pq}; run build_drop2_status first")

    db = connect()
    db.sql(f"CREATE TEMP VIEW status AS SELECT * FROM read_parquet('{status_pq}')")
    report = {}
    for name, (stem, g_expr) in samples.items():
        pre_pq = input_path(__file__, "05_pretreatment", stem, f"{drop1}.parquet")
        csv_path = output_dir(__file__, "court_overlap", name) / f"{drop}.csv"
        parquet = table_path(__file__, f"tbl_treatment_{name}", drop)
        report[name] = treat_one(db, name, pre_pq, g_expr, "status", csv_path, parquet)
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "build_treatment.py",
            "drop": drop,
            "first_drop": drop1,
        },
        "parameters": {
            "normal_threshold": normal_threshold,
            "G_nonmega": "1 if mega master in the second drop, 0 if not",
            "G_normal": f"1 if mega master, 0 if n_primary_cases_d2 <= {normal_threshold}, else no G",
            "court_filter": "keep courts with at least one G = 1 pair, within each file",
        },
        "samples": report,
    }, indent=2))


if __name__ == "__main__":
    main()