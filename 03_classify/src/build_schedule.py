#!/usr/bin/env python3
"""03_classify/src/build_schedule.py

Per drop: filters a recast copy of tbl_schedule (start date and master schedule
types) and adds a shift column (ADJ_TIME_START_SHIFT) and a duration column.
Writes output/intermediate/tbl_schedule_clean/<drop>.parquet, which
build_megamaster.py reads.

There is no end cutoff: each drop is filtered only by the start date.

Usage: python3 src/build_schedule.py --drop 2026-0301

Date: Dec, 2026.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, table_path, build_path, write_parquet
from recast import recast_schedule_tbl, cast_failures, schedule_date_cols, schedule_time_cols

# ---- filtering parameters ----
start_date = "1996-01-01"

master_categories = ["MM",  # initial masters
                     "MR",  # master reset
                     "MD",  # detained masters
                     "MP",  # special masters
                     "MA",  # master asylum
                     "PD",  # detained special master
                     "RD",  # detained master reset
                     "CI",  # special master
                     "MC",  # Master CFR/RFR
                     "MS",  # All-Purpose
                     "DC",  # Detained Master CFR/RFR
                    ]
sch_types = ", ".join(f"'{c}'" for c in master_categories)  # SQL-readable


def funnel(db):

    """Filters by steps: first by date, then by schedule type.
    Row and case counts after each cumulative step, for traceability."""

    # we are assuming the duckdb connection has the temp table sched - done in main()
    rows = db.sql(f"""
    WITH step1 AS (SELECT * FROM sched WHERE ADJ_DATE >= DATE '{start_date}'),
         step2 AS (SELECT * FROM step1 WHERE SCHEDULE_TYPE IN ({sch_types}))
    SELECT 0 AS step_no, 'all records total' AS step,
           count(*) AS n_rows, count(DISTINCT IDNCASE) AS n_cases FROM sched
    UNION ALL
    SELECT 1, 'records with date on or after {start_date}', count(*), count(DISTINCT IDNCASE) FROM step1
    UNION ALL
    SELECT 2, 'records for schedule type in selected master categories', count(*), count(DISTINCT IDNCASE) FROM step2
    ORDER BY step_no
    """).fetchall()

    result = []
    prev = None
    for _, step, n_rows, n_cases in rows:
        result.append({
            "step": step,
            "n_rows": n_rows,
            "n_cases": n_cases,
            "rows_dropped": None if prev is None else prev - n_rows,
        })
        prev = n_rows
    return result


def schedule_clean_sql():

    """Filters by date and schedule type. Creates a shift column
    (ADJ_TIME_START_SHIFT) based on time start, and a duration column."""

    return f"""
        SELECT *,
            CASE
                WHEN ADJ_TIME_START >= TIME '05:00:00' AND ADJ_TIME_START <  TIME '12:00:00' THEN 'AM Shift'
                WHEN ADJ_TIME_START >= TIME '12:00:00' AND ADJ_TIME_START <= TIME '19:00:00' THEN 'PM Shift'
                ELSE 'Other Shift'
            END AS ADJ_TIME_START_SHIFT,
            CASE
                WHEN ADJ_TIME_STOP >= ADJ_TIME_START
                THEN date_diff('minute', ADJ_TIME_START, ADJ_TIME_STOP)
            END AS ADJ_DURATION_MIN
        FROM sched
        WHERE ADJ_DATE >= DATE '{start_date}'
          AND SCHEDULE_TYPE IN ({sch_types})
    """


def main():
    drop = parse_drop()
    parquet = table_path(__file__, "tbl_schedule_clean", drop, intermediate=True)
    build = build_path(__file__, "build_schedule", drop)

    db = connect()
    # recasting only once; the funnel and the output table both read from this
    db.sql(f"CREATE TEMP TABLE sched AS {recast_schedule_tbl(drop)}")
    steps = funnel(db)
    failures = cast_failures(db, "tbl_schedule", drop, "sched",
                             schedule_date_cols + schedule_time_cols)
    write_parquet(db, schedule_clean_sql(), parquet)
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "build_schedule.py",
            "drop": drop,
            "output_parquet": parquet.name,
        },
        "parameters": {
            "start_date": start_date,
            "schedule_types": master_categories,
        },
        "funnel": steps,
        "cast_failures": failures,
    }, indent=2))


if __name__ == "__main__":
    main()