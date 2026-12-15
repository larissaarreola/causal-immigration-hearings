#!/usr/bin/env python3
"""03_classify/src/recast.py

This module is called in other scripts, not as a direct part of the pipeline.
All tables and columns were read in as strings (02_rewrite/src/csv_to_parquet.py), 
so dates and times need to be cast to their real types. Although there are more
dates and times in other tables, only Lead_Rider, schedule and proceedings tables
have columns recast.

One function per table; each takes a drop id and returns
a SQL query reading that drop's parquet from input/.

Casting uses TRY_CAST, so values that don't parse become NULL.
cast_failures() counts those, so the build json shows whether a format
assumption (e.g. HHMM times) was wrong.

Date: Dec, 2026.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import input_path

# columns that get recast, per table
lead_rider_ts_cols = ["DATCREATEDON", "DATMODIFIEDON", "DATSEVEREDON"]  # timestamps, split into date + time

schedule_date_cols = ["ADJ_DATE", "UPDATE_DATE", "INPUT_DATE"]
schedule_time_cols = ["ADJ_TIME_START", "ADJ_TIME_STOP"]  # stored as HHMM

proceeding_date_cols = ["OSC_DATE", "INPUT_DATE", "TRANS_IN_DATE", "HEARING_DATE",
                        "COMP_DATE", "DATE_APPEAL_DUE_STATUS",
                        "DATE_DETAINED", "DATE_RELEASED"]
proceeding_time_cols = ["HEARING_TIME"]  # assumed HHMM like the schedule times; check cast_failures


def raw_path(table, drop):
    """Where 02_rewrite left this table for this drop (through the input/ symlink)."""
    return input_path(__file__, "case_data", table, f"{drop}.parquet")


def _date_expr(col):
    return f"TRY_CAST({col} AS TIMESTAMP)::DATE AS {col}"


def _time_expr(col):
    return f"try_strptime({col}, '%H%M')::TIME AS {col}"


def recast_lead_rider_tbl(drop):

    """SQL query to recast some columns from tbl_Lead_Rider into their correct dtype;
    and to split each timestamp into a date and a time column."""

    src = raw_path("tbl_Lead_Rider", drop)
    replaced = ",\n            ".join(
        f"TRY_CAST({c} AS TIMESTAMP) AS {c}" for c in lead_rider_ts_cols)
    query = f"""
    WITH typed AS (
        SELECT * REPLACE (
            {replaced}
        )
        FROM read_parquet('{src}')
    )
    SELECT *,
        DATCREATEDON::DATE  AS DATECREATEDON,
        DATCREATEDON::TIME  AS TIMECREATEDON,
        DATMODIFIEDON::DATE AS DATEMODIFIEDON,
        DATMODIFIEDON::TIME AS TIMEMODIFIEDON,
        DATSEVEREDON::DATE  AS DATESEVEREDON,
        DATSEVEREDON::TIME  AS TIMESEVEREDON
    FROM typed
    """
    return query


def recast_schedule_tbl(drop):

    """SQL query to recast some columns from tbl_schedule into their correct dtype."""

    src = raw_path("tbl_schedule", drop)
    replaced = ",\n    ".join(
        [_date_expr(c) for c in schedule_date_cols] +
        [_time_expr(c) for c in schedule_time_cols])
    query = f"""
    SELECT * REPLACE (
    {replaced}
    )
    FROM read_parquet('{src}')
    """
    return query


def recast_proceeding_tbl(drop):

    """SQL query to recast the date and time columns from B_TblProceeding."""

    src = raw_path("B_TblProceeding", drop)
    replaced = ",\n    ".join(
        [_date_expr(c) for c in proceeding_date_cols] +
        [_time_expr(c) for c in proceeding_time_cols])
    query = f"""
    SELECT * REPLACE (
    {replaced}
    )
    FROM read_parquet('{src}')
    """
    return query


def cast_failures(db, table, drop, typed_table, cols):

    """For each recast column: how many non-empty raw values turned into NULL
    after the cast. Assumes the duckdb connection has `typed_table` holding
    the recast result (created in main())."""

    raw = raw_path(table, drop)
    raw_counts = db.sql(
        "SELECT " + ", ".join(
            f"count(*) FILTER (WHERE NULLIF(TRIM({c}), '') IS NOT NULL)" for c in cols)
        + f" FROM read_parquet('{raw}')").fetchall()[0]
    typed_counts = db.sql(
        "SELECT " + ", ".join(f"count({c})" for c in cols)
        + f" FROM {typed_table}").fetchall()[0]
    return {c: r - t for c, r, t in zip(cols, raw_counts, typed_counts)}