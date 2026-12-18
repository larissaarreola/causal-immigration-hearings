#!/usr/bin/env python3
"""common/latest_hearing.py

How to pick one hearing per proceeding-case pair (IDNCASE, IDNPROCEEDING) from a
schedule table: the latest by ADJ_DATE, with tie-breakers. Shared by the tasks that
need the pair's current hearing (06_treatment, 07_posttreatment). 04_deduplicate has
its own copy of the same rule.

Ranking (best first): ADJ_DATE, then ADJ_TIME_START, UPDATE_DATE, INPUT_DATE and
IDNSCHEDULE, using only the columns the table has.

Date: Dec, 2026.
"""

tiebreak_cols = ["ADJ_TIME_START", "UPDATE_DATE", "INPUT_DATE", "IDNSCHEDULE"]


def order_cols(db, view):
    """Columns that rank the hearings of a pair, best first (only those the view has)."""
    have = {r[0].upper() for r in db.sql(f"DESCRIBE {view}").fetchall()}
    return ["ADJ_DATE"] + [c for c in tiebreak_cols if c in have]


def order_by(cols):
    """ORDER BY clause that puts the hearing to keep first."""
    return ", ".join(f"{c} DESC NULLS LAST" for c in cols)


def latest_hearing_sql(view, cols):
    """Query returning one row per pair of `view`: its latest hearing."""
    return f"""
        SELECT * FROM {view}
        QUALIFY row_number() OVER (PARTITION BY IDNCASE, IDNPROCEEDING
                                   ORDER BY {order_by(cols)}) = 1
    """


def unresolved_ties(db, view, cols):

    """Pairs whose 2 top-ranked hearings tie on every ranking column, so which one
    is kept is arbitrary."""

    nxt = ", ".join(f"lead({c}) OVER w AS next_{c}" for c in cols)
    same = " AND ".join(f"next_{c} IS NOT DISTINCT FROM {c}" for c in cols)
    return db.sql(f"""
        WITH r AS (
            SELECT {", ".join(cols)}, row_number() OVER w AS rn, {nxt}
            FROM {view}
            WINDOW w AS (PARTITION BY IDNCASE, IDNPROCEEDING ORDER BY {order_by(cols)})
        )
        SELECT count(*) FROM r WHERE rn = 1 AND {same}
    """).fetchall()[0][0]