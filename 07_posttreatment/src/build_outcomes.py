#!/usr/bin/env python3
"""07_posttreatment/src/build_outcomes.py

Per drop (the last drop, e.g. 2026-0901): for every proceeding-case pair in the
06_treatment tables (the union of the normal and nonmega files, so the pairs of the
first two drops), builds one row of post-period outcomes and related variables:

    Y_in_absentia     1 if ABSENTIA = 'Y' in the last drop's proceeding table, else 0
    Y_completed       1 if COMP_DATE is not NULL in that table, else 0
    Y_attorney        1 if any schedule row of the pair in the last drop has a non-empty
                      attorney id (EOIRAttorneyID), else 0
    has_attorney_d1   the same attorney check on the first drop's schedule table
    mm_<drop>         belongs_to_mega_master of the pair's latest hearing in each late drop
                      (late_drops; the last drop by default), NULL if the pair is not there
    late_mm           1 if any mm_<drop> is 1, else 0
    in_last_drop      1 if the pair has a record in the last drop's proceeding table

A pair with no record in the last drop's proceeding table gets NULL Y_in_absentia,
Y_completed and Y_attorney (the outcome is unknown, not 0).

Environment variables (the Makefile sets them): DROP1 (first drop), DROP2 (second drop,
where 06 wrote its tables), LATE_DROPS (space-separated drops used to find late switchers).

Writes output/intermediate/tbl_outcomes/<drop>.parquet.

Usage: python3 src/build_outcomes.py --drop 2026-0901

Date: Dec, 2026.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, input_path, table_path, build_path, write_parquet
from latest_hearing import order_cols, latest_hearing_sql

drop1 = os.environ.get("DROP1", "2026-0301")
drop2 = os.environ.get("DROP2", "2026-0501")
late_drops = os.environ.get("LATE_DROPS", "2026-0901").split()
attorney_column = "EOIRAttorneyID"


def find_column(db, view, wanted, label):
    """The column of `view` named `wanted` (any capitalization), or a clear error."""
    cols = [r[0] for r in db.sql(f"DESCRIBE {view}").fetchall()]
    for c in cols:
        if c.upper() == wanted.upper():
            return c
    hints = [c for c in cols if "ATT" in c.upper() or "EOIR" in c.upper()]
    raise SystemExit(f"No column {wanted} in {label}. Columns that look similar: {hints}. "
                     "Change attorney_column at the top of build_outcomes.py.")


def attorney_view(db, name, schedule_pq):

    """View `name` with one row per pair that has schedule rows: 1 if any row has an attorney id."""

    db.sql(f"CREATE TEMP VIEW {name}_raw AS SELECT * FROM read_parquet('{schedule_pq}')")
    col = find_column(db, f"{name}_raw", attorney_column, f"{schedule_pq.parent.name}/{schedule_pq.name}")
    db.sql(f"""
        CREATE TEMP VIEW {name} AS
        SELECT s.IDNCASE, s.IDNPROCEEDING,
               max((NULLIF(TRIM(s."{col}"), '') IS NOT NULL)::INTEGER) AS has_attorney
        FROM {name}_raw s
        JOIN pairs p ON s.IDNCASE = p.IDNCASE AND s.IDNPROCEEDING = p.IDNPROCEEDING
        GROUP BY s.IDNCASE, s.IDNPROCEEDING
    """)


def main():
    drop = parse_drop()
    treat_pqs = [input_path(__file__, "06_treatment", f"tbl_treatment_{n}", f"{drop2}.parquet")
                 for n in ("normal", "nonmega")]
    proc_pq = input_path(__file__, "03_classify", "B_TblProceeding", f"{drop}.parquet")
    sched_last = input_path(__file__, "02_rewrite", "case_data", "tbl_schedule", f"{drop}.parquet")
    sched_first = input_path(__file__, "02_rewrite", "case_data", "tbl_schedule", f"{drop1}.parquet")
    parquet = table_path(__file__, "tbl_outcomes", drop, intermediate=True)
    build = build_path(__file__, "build_outcomes", drop)

    db = connect()
    union = " UNION ".join(f"SELECT IDNCASE, IDNPROCEEDING FROM read_parquet('{p}')" for p in treat_pqs)
    db.sql(f"CREATE TEMP TABLE pairs AS {union}")
    n_pairs = db.sql("SELECT count(*) FROM pairs").fetchall()[0][0]

    # outcomes from the last drop's proceeding table (typed in 03_classify)
    db.sql(f"""
        CREATE TEMP VIEW proc AS
        SELECT p.IDNCASE, p.IDNPROCEEDING,
               max(COALESCE(UPPER(TRIM(p.ABSENTIA)) = 'Y', FALSE)::INTEGER) AS y_in_absentia,
               max((p.COMP_DATE IS NOT NULL)::INTEGER) AS y_completed
        FROM read_parquet('{proc_pq}') p
        JOIN pairs k ON p.IDNCASE = k.IDNCASE AND p.IDNPROCEEDING = k.IDNPROCEEDING
        GROUP BY p.IDNCASE, p.IDNPROCEEDING
    """)
    attorney_view(db, "att_last", sched_last)
    attorney_view(db, "att_first", sched_first)

    # mega master status of the latest hearing in each late drop
    late_selects, late_cols = "", []
    for ld in late_drops:
        col = "mm_" + ld.replace("-", "_")
        mm_pq = input_path(__file__, "03_classify", "tbl_megamaster", f"{ld}.parquet")
        view = f"late_{ld.replace('-', '_')}"
        db.sql(f"""CREATE TEMP VIEW {view}_all AS
                   SELECT m.* FROM read_parquet('{mm_pq}') m
                   JOIN pairs k ON m.IDNCASE = k.IDNCASE AND m.IDNPROCEEDING = k.IDNPROCEEDING""")
        cols = order_cols(db, f"{view}_all")
        db.sql(f"""CREATE TEMP VIEW {view} AS
                   SELECT IDNCASE, IDNPROCEEDING, belongs_to_mega_master AS {col}
                   FROM ({latest_hearing_sql(f"{view}_all", cols)})""")
        late_selects += f" LEFT JOIN {view} ON {view}.IDNCASE = k.IDNCASE AND {view}.IDNPROCEEDING = k.IDNPROCEEDING"
        late_cols.append(f"{view}.{col} AS {col}")
    late_any = " OR ".join(f"{c.split(' AS ')[1]} = 1" for c in late_cols) if late_cols else "FALSE"

    write_parquet(db, f"""
        SELECT k.IDNCASE, k.IDNPROCEEDING,
               (proc.IDNCASE IS NOT NULL)::INTEGER AS in_last_drop,
               proc.y_in_absentia AS Y_in_absentia,
               proc.y_completed AS Y_completed,
               CASE WHEN proc.IDNCASE IS NULL THEN NULL
                    ELSE COALESCE(att_last.has_attorney, 0) END AS Y_attorney,
               COALESCE(att_first.has_attorney, 0) AS has_attorney_d1,
               {", ".join(late_cols)},
               COALESCE(({late_any}), FALSE)::INTEGER AS late_mm
        FROM pairs k
        LEFT JOIN proc ON proc.IDNCASE = k.IDNCASE AND proc.IDNPROCEEDING = k.IDNPROCEEDING
        LEFT JOIN att_last ON att_last.IDNCASE = k.IDNCASE AND att_last.IDNPROCEEDING = k.IDNPROCEEDING
        LEFT JOIN att_first ON att_first.IDNCASE = k.IDNCASE AND att_first.IDNPROCEEDING = k.IDNPROCEEDING
        {late_selects}
    """, parquet)

    n_in_last, n_absentia, n_completed, n_attorney, n_att1, n_late = db.sql(f"""
        SELECT sum(in_last_drop), sum(Y_in_absentia), sum(Y_completed), sum(Y_attorney),
               sum(has_attorney_d1), sum(late_mm)
        FROM read_parquet('{parquet}')""").fetchall()[0]
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "build_outcomes.py",
            "drop": drop,
            "inputs": [p.name for p in treat_pqs] + [proc_pq.name, sched_last.name, sched_first.name],
            "output_parquet": parquet.parent.name + "/" + parquet.name,
        },
        "parameters": {"first_drop": drop1, "second_drop": drop2, "late_drops": late_drops,
                       "attorney_column": attorney_column},
        "summary": {
            "n_pairs": n_pairs,
            "pairs_in_last_drop_proceeding_table": n_in_last,
            "pairs_not_in_last_drop": n_pairs - n_in_last,
            "Y_in_absentia_1": n_absentia,
            "Y_completed_1": n_completed,
            "Y_attorney_1": n_attorney,
            "has_attorney_d1_1": n_att1,
            "pairs_with_mega_master_hearing_in_late_drops": n_late,
        },
    }, indent=2))


if __name__ == "__main__":
    main()