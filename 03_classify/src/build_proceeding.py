#!/usr/bin/env python3
"""03_classify/src/build_proceeding.py

Per drop: recasts the date and time columns of B_TblProceeding and writes the
typed table to output/B_TblProceeding/<drop>.parquet. Nothing in this task
uses it; later tasks do. We are just taking advantage of the recasting section 
of this task.

Usage: python3 src/build_proceeding.py --drop 2026-0301

Date: Dec, 2026.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, table_path, build_path, write_parquet
from recast import (recast_proceeding_tbl, cast_failures,
                    proceeding_date_cols, proceeding_time_cols)


def main():
    drop = parse_drop()
    parquet = table_path(__file__, "B_TblProceeding", drop)
    build = build_path(__file__, "build_proceeding", drop)

    db = connect()
    db.sql(f"CREATE TEMP TABLE proc AS {recast_proceeding_tbl(drop)}")
    n_rows = db.sql("SELECT count(*) FROM proc").fetchall()[0][0]
    failures = cast_failures(db, "B_TblProceeding", drop, "proc",
                             proceeding_date_cols + proceeding_time_cols)
    write_parquet(db, "SELECT * FROM proc", parquet)
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "build_proceeding.py",
            "drop": drop,
            "output_parquet": parquet.name,
        },
        "n_rows": n_rows,
        "cast_failures": failures,
    }, indent=2))


if __name__ == "__main__":
    main()