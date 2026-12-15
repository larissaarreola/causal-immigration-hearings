#!/usr/bin/env python3
"""03_classify/src/build_lead_rider.py

Per drop: selects the leader/rider case pairs, along with their corresponding
proceeding numbers and their created and severed dates, from a recast copy of
tbl_Lead_Rider. Writes a de-duplicated subset of the table to
output/intermediate/tbl_lead_rider_clean/<drop>.parquet, which
build_megamaster.py reads.

Usage: python3 src/build_lead_rider.py --drop 2026-0301

Date: Dec, 2026.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, table_path, build_path, write_parquet
from recast import recast_lead_rider_tbl, cast_failures, lead_rider_ts_cols


def select_pairs_sql():
    return """
        SELECT DISTINCT
            drop_id
            ,IDNLEADCASE
            ,IDNLEADPROCEEDINGSTART
            ,IDNRIDERCASE
            ,IDNRIDERPROCEEDINGSTART
            ,DATECREATEDON
            ,DATESEVEREDON
        FROM lr
    """


def count_rows(db):

    """Row counts before and after de-duplicating the selected columns,
    for better traceability."""

    # we are assuming the duckdb connection
    # has the temp table called lr - this is done in main()
    n_raw = db.sql("SELECT count(*) FROM lr").fetchall()[0][0]
    n_distinct = db.sql(f"SELECT count(*) FROM ({select_pairs_sql()})").fetchall()[0][0]
    return [
        {"step": "all records total", "n_rows": n_raw, "rows_dropped": None},
        {"step": "distinct leader/rider pairs", "n_rows": n_distinct,
         "rows_dropped": n_raw - n_distinct},
    ]


def main():
    drop = parse_drop()
    parquet = table_path(__file__, "tbl_lead_rider_clean", drop, intermediate=True)
    build = build_path(__file__, "build_lead_rider", drop)

    db = connect()
    # recasting only once; the counts and the output table both read from this
    db.sql(f"CREATE TEMP TABLE lr AS {recast_lead_rider_tbl(drop)}")
    steps = count_rows(db)
    failures = cast_failures(db, "tbl_Lead_Rider", drop, "lr", lead_rider_ts_cols)
    write_parquet(db, select_pairs_sql(), parquet)
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "build_lead_rider.py",
            "drop": drop,
            "output_parquet": parquet.name,
        },
        "funnel": steps,
        "cast_failures": failures,
    }, indent=2))


if __name__ == "__main__":
    main()