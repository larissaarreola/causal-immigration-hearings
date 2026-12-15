#!/usr/bin/env python3
"""03_classify/src/build_megamaster.py

Per drop: merges the clean schedule table with the clean leader/rider table
(both in output/intermediate/) and identifies mega master hearings.
Writes output/tbl_megamaster/<drop>.parquet.

1. Flags each hearing-case as leader and/or rider, active on the hearing date.
2. Groups by the mega master definition's variables (date, judge, city, shift)
   and counts cases per group: primary cases only, and all cases (riders, leaders, standalones).
3. Flags rows that belong to a mega master, using the threshold on the
   primary-case count.

Usage: python3 src/build_megamaster.py --drop 2026-0301

Date: Dec, 2026.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, table_path, build_path, write_parquet

# A mega master is a master hearing with at least this many primary respondents
# at the same city, judge, shift and date.
mm_threshold = 50


def megamaster_sql():

    """Creates the output table's query, in steps:
    1. hearing_keys: each distinct hearing-case (case, proceeding, date) in the schedule.
    2. leader_keys: hearing-cases that are the lead of a pair active on the hearing date.
    3. rider_keys: hearing-cases that are the rider of a pair active on the hearing date,
       with the leader they point back to.
    4. flagged: the schedule rows plus is_leader, is_rider, the leader pointer and is_primary.
    5. counts: cases per hearing group (date, judge, city, shift).
    6. final select: attaches the counts and the mega master flag.

    A pair is 'active' on a hearing date if it was created on or before that date
    and not yet severed. A pair severed ON the hearing date is not active.
    Missing created date: assumed active from the start. Missing severed date: still active.
    A hearing matches a pair side only if both the case and the proceeding agree.

    Output columns:
    is_leader / is_rider: the hearing-case is the lead / the rider of an active pair.
    n_active_leaders: number of active leaders pointing at this rider (normally 1).
    LEADER_IDNCASE / LEADER_IDNPROCEEDING: for riders, the leader to backtrack to
        (the lowest IDNLEADCASE if there is more than one). NULL for non-riders.
    is_primary: the hearing-case is not an active rider (leaders and standalone cases).
    n_primary_cases: distinct primary cases in the hearing group.
    n_all_cases: distinct cases in the hearing group (primary + riders).
    belongs_to_mega_master: 1 if the row's group has n_primary_cases >= threshold.
    NOTE: this does not say the row itself is a mega master, but that this
    hearing-case belongs to one."""

    # we are assuming the duckdb connection has the views sched and lr - this is done in main()
    return f"""
        -- 1. one row per distinct hearing-case, so the pair matching runs on fewer rows
        WITH hearing_keys AS (
            SELECT DISTINCT IDNCASE, IDNPROCEEDING, ADJ_DATE
            FROM sched
        ),

        -- 2. hearing-cases that are the lead of an active pair
        leader_keys AS (
            SELECT DISTINCT h.IDNCASE, h.IDNPROCEEDING, h.ADJ_DATE
            FROM hearing_keys h
            JOIN lr
              ON  lr.IDNLEADCASE = h.IDNCASE
              AND lr.IDNLEADPROCEEDINGSTART = h.IDNPROCEEDING
            WHERE (lr.DATECREATEDON IS NULL OR lr.DATECREATEDON <= h.ADJ_DATE)
              AND (lr.DATESEVEREDON IS NULL OR h.ADJ_DATE < lr.DATESEVEREDON)
        ),

        -- 3. hearing-cases that are the rider of an active pair, and who their leader is
        rider_keys AS (
            SELECT h.IDNCASE, h.IDNPROCEEDING, h.ADJ_DATE,
                   count(DISTINCT (lr.IDNLEADCASE, lr.IDNLEADPROCEEDINGSTART)) AS n_active_leaders,
                   arg_min(lr.IDNLEADCASE, TRY_CAST(lr.IDNLEADCASE AS INT)) AS LEADER_IDNCASE,
                   arg_min(lr.IDNLEADPROCEEDINGSTART, TRY_CAST(lr.IDNLEADCASE AS INT)) AS LEADER_IDNPROCEEDING
            FROM hearing_keys h
            JOIN lr
              ON  lr.IDNRIDERCASE = h.IDNCASE
              AND lr.IDNRIDERPROCEEDINGSTART = h.IDNPROCEEDING
            WHERE (lr.DATECREATEDON IS NULL OR lr.DATECREATEDON <= h.ADJ_DATE)
              AND (lr.DATESEVEREDON IS NULL OR h.ADJ_DATE < lr.DATESEVEREDON)
            GROUP BY h.IDNCASE, h.IDNPROCEEDING, h.ADJ_DATE
        ),

        -- 4. schedule rows with the leader / rider flags
        flagged AS (
            SELECT s.*,
                   l.IDNCASE IS NOT NULL AS is_leader,
                   r.IDNCASE IS NOT NULL AS is_rider,
                   COALESCE(r.n_active_leaders, 0) AS n_active_leaders,
                   r.LEADER_IDNCASE,
                   r.LEADER_IDNPROCEEDING,
                   r.IDNCASE IS NULL AS is_primary
            FROM sched s
            LEFT JOIN leader_keys l
              ON  s.IDNCASE = l.IDNCASE
              AND s.IDNPROCEEDING = l.IDNPROCEEDING
              AND s.ADJ_DATE = l.ADJ_DATE
            LEFT JOIN rider_keys r
              ON  s.IDNCASE = r.IDNCASE
              AND s.IDNPROCEEDING = r.IDNPROCEEDING
              AND s.ADJ_DATE = r.ADJ_DATE
        ),

        -- 5. cases per hearing group (the mega master definition)
        counts AS (
            SELECT ADJ_DATE, IJ_CODE, BASE_CITY_CODE, ADJ_TIME_START_SHIFT,
                   count(DISTINCT IDNCASE) FILTER (WHERE is_primary) AS n_primary_cases,
                   count(DISTINCT IDNCASE) AS n_all_cases
            FROM flagged
            GROUP BY ALL
        )

        -- 6. attach the group counts and the mega master flag to every row
        SELECT f.*, c.n_primary_cases, c.n_all_cases,
               CASE WHEN c.n_primary_cases >= {mm_threshold} THEN 1 ELSE 0 END AS belongs_to_mega_master
        FROM flagged f
        LEFT JOIN counts c
          ON  f.ADJ_DATE IS NOT DISTINCT FROM c.ADJ_DATE
          AND f.IJ_CODE IS NOT DISTINCT FROM c.IJ_CODE
          AND f.BASE_CITY_CODE IS NOT DISTINCT FROM c.BASE_CITY_CODE
          AND f.ADJ_TIME_START_SHIFT = c.ADJ_TIME_START_SHIFT
    """


def summarize(db, parquet_path):

    """Counts on the output table, for traceability in the build json."""

    n_rows, n_cases, n_leader, n_rider, n_mm_rows, n_mm_cases, n_mm_groups = db.sql(f"""
        SELECT count(*),
               count(DISTINCT IDNCASE),
               count(*) FILTER (WHERE is_leader),
               count(*) FILTER (WHERE is_rider),
               count(*) FILTER (WHERE belongs_to_mega_master = 1),
               count(DISTINCT IDNCASE) FILTER (WHERE belongs_to_mega_master = 1),
               count(DISTINCT (ADJ_DATE, IJ_CODE, BASE_CITY_CODE, ADJ_TIME_START_SHIFT))
                   FILTER (WHERE belongs_to_mega_master = 1)
        FROM read_parquet('{parquet_path}')
    """).fetchall()[0]
    return {
        "n_rows": n_rows,
        "n_cases": n_cases,
        "rows_flagged_leader": n_leader,
        "rows_flagged_rider": n_rider,
        "rows_in_mega_masters": n_mm_rows,
        "cases_in_mega_masters": n_mm_cases,
        "n_mega_master_hearings": n_mm_groups,
    }


def main():
    drop = parse_drop()
    sched_pq = table_path(__file__, "tbl_schedule_clean", drop, intermediate=True)
    lr_pq = table_path(__file__, "tbl_lead_rider_clean", drop, intermediate=True)
    parquet = table_path(__file__, "tbl_megamaster", drop)
    build = build_path(__file__, "build_megamaster", drop)

    for p in (sched_pq, lr_pq):
        if not p.exists():
            raise SystemExit(f"Missing input {p}; run build_schedule / build_lead_rider first")

    db = connect()
    db.sql(f"CREATE TEMP VIEW sched AS SELECT * FROM read_parquet('{sched_pq}')")
    db.sql(f"CREATE TEMP VIEW lr AS SELECT * FROM read_parquet('{lr_pq}')")
    write_parquet(db, megamaster_sql(), parquet)
    summary = summarize(db, parquet)
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "build_megamaster.py",
            "drop": drop,
            "output_parquet": parquet.name,
            "inputs": [sched_pq.name, lr_pq.name],
        },
        "parameters": {
            "mega_master_threshold": mm_threshold,
            "threshold_counts": "primary cases (cases that are not active riders)",
        },
        "summary": summary,
    }, indent=2))


if __name__ == "__main__":
    main()