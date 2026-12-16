#!/usr/bin/env python3
"""04_deduplicate/src/dedupe_proceeding.py

Per drop: keeps only the open proceedings of the typed proceeding table
(03_classify), i.e. the records with no completion date (COMP_DATE IS NULL).
Writes output/intermediate/tbl_proceeding_open/<drop>.parquet.

COMP_DATE was recast with TRY_CAST in 03_classify, so a value that failed to
parse is also NULL here; the cast_failures in 03's build_proceeding json say
whether that happened.

Usage: python3 src/dedupe_proceeding.py --drop 2026-0301

Date: Dec, 2026.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, input_path, table_path, build_path, write_parquet


def funnel(db):

    """Row and pair counts before and after the filter, for traceability."""

    # we are assuming the duckdb connection has the view proc - done in main()
    n_rows, n_pairs = db.sql("""
        SELECT count(*), count(DISTINCT (IDNCASE, IDNPROCEEDING)) FROM proc""").fetchall()[0]
    n_open, n_open_pairs = db.sql("""
        SELECT count(*), count(DISTINCT (IDNCASE, IDNPROCEEDING))
        FROM proc WHERE COMP_DATE IS NULL""").fetchall()[0]
    return [
        {"step": "all records total", "n_rows": n_rows, "n_pairs": n_pairs,
         "rows_dropped": None},
        {"step": "records with no completion date (COMP_DATE is NULL)", "n_rows": n_open,
         "n_pairs": n_open_pairs, "rows_dropped": n_rows - n_open},
    ]


def main():
    drop = parse_drop()
    src = input_path(__file__, "B_TblProceeding", f"{drop}.parquet")
    parquet = table_path(__file__, "tbl_proceeding_open", drop, intermediate=True)
    build = build_path(__file__, "dedupe_proceeding", drop)

    db = connect()
    db.sql(f"CREATE TEMP VIEW proc AS SELECT * FROM read_parquet('{src}')")
    steps = funnel(db)
    write_parquet(db, "SELECT * FROM proc WHERE COMP_DATE IS NULL", parquet)
    db.close()

    n_rows, n_pairs = steps[-1]["n_rows"], steps[-1]["n_pairs"]
    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "dedupe_proceeding.py",
            "drop": drop,
            "input": src.name,
            "output_parquet": parquet.name,
        },
        "funnel": steps,
        # a repeated key would multiply rows in the join
        "kept_rows_sharing_a_key": n_rows - n_pairs,
    }, indent=2))


if __name__ == "__main__":
    main()