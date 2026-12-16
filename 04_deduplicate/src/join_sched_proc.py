#!/usr/bin/env python3
"""04_deduplicate/src/join_sched_proc.py

Per drop: inner join of the latest-hearing schedule table (dedupe_schedule.py)
with the open proceeding table (dedupe_proceeding.py), on IDNCASE and
IDNPROCEEDING. Writes output/tbl_schedule_proceeding/<drop>.parquet.

Columns: all schedule columns, then the proceeding columns. A proceeding column
whose name is also a schedule column gets the suffix _PROC (e.g. INPUT_DATE_PROC);
proceeding's drop_id is not repeated.

The build json says why schedule rows did not make it into the join: their
proceeding is completed (it is in the full proceeding table but not in the open
one) or there is no proceeding record at all.

Usage: python3 src/join_sched_proc.py --drop 2026-0301

Date: Dec, 2026.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, input_path, table_path, build_path, write_parquet

keys = ["IDNCASE", "IDNPROCEEDING"]


def column_names(db, view):
    return [r[0] for r in db.sql(f"DESCRIBE {view}").fetchall()]


def join_sql(db):

    """Inner join query; proceeding columns that collide with schedule columns are suffixed."""

    # we are assuming the duckdb connection has the views sched and proc - done in main()
    taken = {c.upper() for c in column_names(db, "sched")}
    skip = {c.upper() for c in keys} | {"DROP_ID"}
    proc_cols = []
    for c in column_names(db, "proc"):
        if c.upper() in skip:
            continue
        proc_cols.append(f'p."{c}" AS "{c}_PROC"' if c.upper() in taken else f'p."{c}"')
    on = " AND ".join(f"s.{k} = p.{k}" for k in keys)
    return f"""
        SELECT s.*, {", ".join(proc_cols)}
        FROM sched s
        INNER JOIN proc p ON {on}
    """


def funnel(db, parquet, full_proc_pq):

    """Counts for the join, and the reasons schedule rows did not match."""

    n_sched = db.sql("SELECT count(*) FROM sched").fetchall()[0][0]
    n_proc = db.sql("SELECT count(*) FROM proc").fetchall()[0][0]
    n_joined, n_cases = db.sql(f"""
        SELECT count(*), count(DISTINCT IDNCASE) FROM read_parquet('{parquet}')""").fetchall()[0]
    on_p = " AND ".join(f"s.{k} = p.{k}" for k in keys)
    on_f = " AND ".join(f"s.{k} = f.{k}" for k in keys)
    completed, no_record = db.sql(f"""
        SELECT count(*) FILTER (WHERE f.IDNCASE IS NOT NULL),
               count(*) FILTER (WHERE f.IDNCASE IS NULL)
        FROM sched s
        LEFT JOIN (SELECT DISTINCT {", ".join(keys)} FROM proc) p ON {on_p}
        LEFT JOIN (SELECT DISTINCT {", ".join(keys)}
                   FROM read_parquet('{full_proc_pq}')) f ON {on_f}
        WHERE p.IDNCASE IS NULL
    """).fetchall()[0]
    n_proc_matched = db.sql(f"""
        SELECT count(*) FROM proc p
        WHERE EXISTS (SELECT 1 FROM sched s WHERE {on_p})""").fetchall()[0][0]
    return {
        "schedule_rows_in": n_sched,
        "proceeding_rows_in": n_proc,
        "joined_rows": n_joined,
        "joined_cases": n_cases,
        "schedule_rows_dropped": n_sched - n_joined,
        "schedule_rows_dropped_proceeding_completed": completed,
        "schedule_rows_dropped_no_proceeding_record": no_record,
        "proceeding_rows_dropped_no_schedule": n_proc - n_proc_matched,
        # joined rows beyond the schedule rows means a proceeding key was repeated
        "join_fan_out_rows": max(n_joined - (n_sched - completed - no_record), 0),
    }


def main():
    drop = parse_drop()
    sched_pq = table_path(__file__, "tbl_schedule_latest", drop, intermediate=True)
    proc_pq = table_path(__file__, "tbl_proceeding_open", drop, intermediate=True)
    full_proc_pq = input_path(__file__, "B_TblProceeding", f"{drop}.parquet")
    parquet = table_path(__file__, "tbl_schedule_proceeding", drop)
    build = build_path(__file__, "join_sched_proc", drop)

    for p in (sched_pq, proc_pq):
        if not p.exists():
            raise SystemExit(f"Missing input {p}; run dedupe_schedule / dedupe_proceeding first")

    db = connect()
    db.sql(f"CREATE TEMP VIEW sched AS SELECT * FROM read_parquet('{sched_pq}')")
    db.sql(f"CREATE TEMP VIEW proc AS SELECT * FROM read_parquet('{proc_pq}')")
    write_parquet(db, join_sql(db), parquet)
    summary = funnel(db, parquet, full_proc_pq)
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "join_sched_proc.py",
            "drop": drop,
            "inputs": [sched_pq.name, proc_pq.name],
            "output_parquet": parquet.name,
        },
        "parameters": {"join": "inner", "keys": keys},
        "summary": summary,
    }, indent=2))


if __name__ == "__main__":
    main()