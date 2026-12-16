#!/usr/bin/env python3
"""04_deduplicate/src/dedupe_schedule.py

Per drop: keeps one hearing per proceeding-case pair (IDNCASE, IDNPROCEEDING)
in the schedule table with mega master status (03_classify): the latest one by
ADJ_DATE. Pairs whose latest hearing is not after the drop's date are dropped
(the date comes from the drop id: 2026-0301 -> 2026-03-01).

If a pair has several hearings on its latest date, the tie is broken by the
latest ADJ_TIME_START, then UPDATE_DATE, then IDNSCHEDULE. 
Pairs still tied on all of these are counted in the build
json (pairs_with_unresolved_tie); which row is kept for them is arbitrary.

Writes output/intermediate/tbl_schedule_latest/<drop>.parquet.

Usage: python3 src/dedupe_schedule.py --drop 2026-0301

Date: Dec, 2026.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, input_path, table_path, build_path, write_parquet


def drop_date(drop):
    """2026-0301 -> '2026-03-01' (validated)."""
    d = f"{drop[:4]}-{drop[5:7]}-{drop[7:9]}"
    datetime.strptime(d, "%Y-%m-%d")
    return d


def order_by(cols):
    """ORDER BY clause that puts the hearing to keep first."""
    return ", ".join(f"{c} DESC NULLS LAST" for c in cols)


def funnel(db, cutoff):

    """Row and pair counts after each cumulative step, for traceability."""

    # we are assuming the duckdb connection has the view sched - done in main()
    n_rows, n_pairs, n_cases = db.sql("""
        SELECT count(*), count(DISTINCT (IDNCASE, IDNPROCEEDING)), count(DISTINCT IDNCASE)
        FROM sched""").fetchall()[0]
    n_after, n_cases_after = db.sql(f"""
        SELECT count(*), count(DISTINCT IDNCASE) FROM (
            SELECT IDNCASE, IDNPROCEEDING FROM sched
            GROUP BY IDNCASE, IDNPROCEEDING
            HAVING max(ADJ_DATE) > DATE '{cutoff}')""").fetchall()[0]
    return [
        {"step": "all records total", "n_rows": n_rows, "n_pairs": n_pairs,
         "n_cases": n_cases, "rows_dropped": None},
        {"step": "latest hearing per case-proceeding pair", "n_rows": n_pairs,
         "n_pairs": n_pairs, "n_cases": n_cases, "rows_dropped": n_rows - n_pairs},
        {"step": f"latest hearing > {cutoff}", "n_rows": n_after,
         "n_pairs": n_after, "n_cases": n_cases_after, "rows_dropped": n_pairs - n_after},
    ]


def unresolved_ties(db, cutoff, cols):

    """Kept pairs where the 2 top-ranked hearings tie on every ranking column,
    so which one is kept is arbitrary."""

    nxt = ", ".join(f"lead({c}) OVER w AS next_{c}" for c in cols)
    same = " AND ".join(f"next_{c} IS NOT DISTINCT FROM {c}" for c in cols)
    return db.sql(f"""
        WITH r AS (
            SELECT {", ".join(cols)}, row_number() OVER w AS rn, {nxt}
            FROM sched
            WINDOW w AS (PARTITION BY IDNCASE, IDNPROCEEDING ORDER BY {order_by(cols)})
        )
        SELECT count(*) FROM r
        WHERE rn = 1 AND ADJ_DATE > DATE '{cutoff}' AND {same}
    """).fetchall()[0][0]


def latest_sql(cutoff, order):
    return f"""
        SELECT * FROM sched
        QUALIFY row_number() OVER (PARTITION BY IDNCASE, IDNPROCEEDING ORDER BY {order}) = 1
            AND ADJ_DATE > DATE '{cutoff}'
    """


def main():
    drop = parse_drop()
    cutoff = drop_date(drop)
    src = input_path(__file__, "tbl_megamaster", f"{drop}.parquet")
    parquet = table_path(__file__, "tbl_schedule_latest", drop, intermediate=True)
    build = build_path(__file__, "dedupe_schedule", drop)

    db = connect()
    db.sql(f"CREATE TEMP VIEW sched AS SELECT * FROM read_parquet('{src}')")
    cols = ["ADJ_DATE", "ADJ_TIME_START", "UPDATE_DATE", "IDNSCHEDULE"]
    order = order_by(cols)
    steps = funnel(db, cutoff)
    ties = unresolved_ties(db, cutoff, cols)
    write_parquet(db, latest_sql(cutoff, order), parquet)
    n_mm = db.sql(f"""SELECT count(*) FILTER (WHERE belongs_to_mega_master = 1)
                      FROM read_parquet('{parquet}')""").fetchall()[0][0]
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "dedupe_schedule.py",
            "drop": drop,
            "input": src.name,
            "output_parquet": parquet.name,
        },
        "parameters": {
            "drop_date": cutoff,
            "latest_hearing_date": f"> drop date",
            "order_by": order,
        },
        "funnel": steps,
        "pairs_with_unresolved_tie": ties,
        "kept_rows_in_mega_masters": n_mm,
    }, indent=2))


if __name__ == "__main__":
    main()