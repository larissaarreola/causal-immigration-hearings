#!/usr/bin/env python3
"""05_pretreatment/src/label_pretreatment.py

Per drop: takes the joined schedule-proceeding table (04_deduplicate), keeps the
rows whose ABSENTIA is NULL, adds

    is_normal  1 when n_primary_cases <= normal_threshold, else 0
    Y_pre      1 (every row kept is labeled as a pretreatment hearing)

and writes two labeled tables:

    output/intermediate/tbl_pre_normal_labeled/<drop>.parquet   is_normal = 1
    output/intermediate/tbl_pre_nonmega_labeled/<drop>.parquet  belongs_to_mega_master = 0

The first is contained in the second (a group with at most 25 primary cases is
not a mega master), and the build json checks it.

This is to test robustness: we first try our analysis with a "normal" master calendar hearing, 
assuming there is a grey area that isn't "normal" but also isn't a MEGA master;
we then try with a dichotomic variable: is the session a MEGA master or not.

A NULL n_primary_cases gets is_normal = 0 (normality can't be asserted); the
count is in the build json.

Usage: python3 src/label_pretreatment.py --drop 2026-0301

Date: Dec, 2026.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, input_path, table_path, build_path, write_parquet

normal_threshold = 25
needed_columns = ["IDNCASE", "IDNPROCEEDING", "ABSENTIA", "n_primary_cases", "belongs_to_mega_master"]


def check_columns(db):
    have = {r[0] for r in db.sql("DESCRIBE src").fetchall()}
    missing = [c for c in needed_columns if c not in have]
    if missing:
        raise SystemExit(f"Columns missing from the 04 table: {missing}. "
                         "(If ABSENTIA exists in both tables it was renamed ABSENTIA_PROC in 04.)")


def counts(db, view):
    n_rows, n_cases = db.sql(f"SELECT count(*), count(DISTINCT IDNCASE) FROM {view}").fetchall()[0]
    return n_rows, n_cases


def funnel(db):

    """Row and case counts after each step, for traceability."""

    # we are assuming the duckdb connection has the table base (ABSENTIA filter + labels)
    # and the views src, normal and nonmega - done in main()
    n_all, c_all = counts(db, "src")
    n_abs, c_abs = counts(db, "base")
    n_norm, c_norm = counts(db, "normal")
    n_non, c_non = counts(db, "nonmega")
    return [
        {"step": "all records total", "n_rows": n_all, "n_cases": c_all, "rows_dropped": None},
        {"step": "ABSENTIA is empty", "n_rows": n_abs, "n_cases": c_abs,
         "rows_dropped": n_all - n_abs},
        {"step": "table normal: is_normal = 1", "n_rows": n_norm, "n_cases": c_norm,
         "rows_dropped": n_abs - n_norm},
        {"step": "table nonmega: belongs_to_mega_master = 0", "n_rows": n_non, "n_cases": c_non,
         "rows_dropped": n_abs - n_non},
    ]


def main():
    drop = parse_drop()
    src_pq = input_path(__file__, "04_deduplicate", "tbl_schedule_proceeding", f"{drop}.parquet")
    normal_pq = table_path(__file__, "tbl_pre_normal_labeled", drop, intermediate=True)
    nonmega_pq = table_path(__file__, "tbl_pre_nonmega_labeled", drop, intermediate=True)
    build = build_path(__file__, "label_pretreatment", drop)

    db = connect()
    db.sql(f"CREATE TEMP VIEW src AS SELECT * FROM read_parquet('{src_pq}')")
    check_columns(db)
    # NULLIF(TRIM(..)) so that blank strings count as empty too
    db.sql(f"""
        CREATE TEMP TABLE base AS
        SELECT *,
               CASE WHEN n_primary_cases <= {normal_threshold} THEN 1 ELSE 0 END AS is_normal,
               1 AS Y_pre
        FROM src
        WHERE NULLIF(TRIM(ABSENTIA), '') IS NULL
    """)
    db.sql("CREATE TEMP VIEW normal AS SELECT * FROM base WHERE is_normal = 1")
    db.sql("CREATE TEMP VIEW nonmega AS SELECT * FROM base WHERE belongs_to_mega_master = 0")

    steps = funnel(db)
    n_null_primary = db.sql("SELECT count(*) FROM base WHERE n_primary_cases IS NULL").fetchall()[0][0]
    n_normal_not_nonmega = db.sql("""
        SELECT count(*) FROM base WHERE is_normal = 1 AND belongs_to_mega_master <> 0""").fetchall()[0][0]
    write_parquet(db, "SELECT * FROM normal", normal_pq)
    write_parquet(db, "SELECT * FROM nonmega", nonmega_pq)
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "label_pretreatment.py",
            "drop": drop,
            "input": src_pq.name,
            "output_parquets": [normal_pq.parent.name + "/" + normal_pq.name,
                                nonmega_pq.parent.name + "/" + nonmega_pq.name],
        },
        "parameters": {
            "absentia": "must be empty (NULL or blank)",
            "is_normal": f"n_primary_cases <= {normal_threshold}",
            "Y_pre": 1,
        },
        "funnel": steps,
        "rows_with_null_n_primary_cases": n_null_primary,
        "normal_rows_that_belong_to_mega_master": n_normal_not_nonmega,
    }, indent=2))


if __name__ == "__main__":
    main()