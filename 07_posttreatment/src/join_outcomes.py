#!/usr/bin/env python3
"""07_posttreatment/src/join_outcomes.py

Per drop (the last drop): left-joins the outcomes (build_outcomes.py) onto each of the two
treatment tables of 06_treatment (normal and nonmega), by IDNCASE and IDNPROCEEDING.
Every row ends up with G, the baseline covariates, Y_pre = 0, the post outcomes and the
change DeltaY = Y_post - Y_pre (which equals Y_post, since Y_pre = 0):

    Y_pre                        0 (replaces the constant 1 that 05_pretreatment used to
                                 label the pretreatment rows)
    Y_in_absentia, Y_completed, Y_attorney     post outcomes
    DeltaY_in_absentia, DeltaY_completed, DeltaY_attorney    = Y_post - Y_pre
    has_attorney_d1              attorney on the first drop's schedule (a covariate)
    late_switch                  1 if G = 0 and the pair's latest hearing in a late drop is a
                                 mega master (control that was treated later), else 0

Writes output/tbl_post_normal/<drop>.parquet and output/tbl_post_nonmega/<drop>.parquet.

DROP2 (the drop where 06 wrote its tables) is read from the environment (the Makefile sets it).

Usage: python3 src/join_outcomes.py --drop 2026-0901

Date: Dec, 2026.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, input_path, table_path, build_path, write_parquet

drop2 = os.environ.get("DROP2", "2026-0501")
samples = ["normal", "nonmega"]
outcomes = ["in_absentia", "completed", "attorney"]


def join_one(db, name, treat_pq, outcomes_pq, parquet):

    """Builds one final table and returns its report."""

    db.sql(f"CREATE TEMP VIEW treat_{name} AS SELECT * FROM read_parquet('{treat_pq}')")
    # Y_pre (the constant 1 from 05) is replaced; the outcome columns come from outcomes
    deltas = ", ".join(f"o.Y_{y} - 0 AS DeltaY_{y}" for y in outcomes)
    write_parquet(db, f"""
        SELECT t.* EXCLUDE (Y_pre),
               0 AS Y_pre,
               o.in_last_drop, o.Y_in_absentia, o.Y_completed, o.Y_attorney,
               {deltas},
               o.has_attorney_d1, o.late_mm,
               CASE WHEN t.G = 0 AND o.late_mm = 1 THEN 1 ELSE 0 END AS late_switch
        FROM treat_{name} t
        LEFT JOIN read_parquet('{outcomes_pq}') o
          ON t.IDNCASE = o.IDNCASE AND t.IDNPROCEEDING = o.IDNPROCEEDING
    """, parquet)

    n_in = db.sql(f"SELECT count(*) FROM treat_{name}").fetchall()[0][0]
    n_out, n_last, n_late = db.sql(f"""
        SELECT count(*), sum(in_last_drop), sum(late_switch)
        FROM read_parquet('{parquet}')""").fetchall()[0]
    means = db.sql(f"""
        SELECT G, count(*), avg(Y_in_absentia), avg(Y_completed), avg(Y_attorney),
               avg(has_attorney_d1), sum(late_switch)
        FROM read_parquet('{parquet}') GROUP BY G ORDER BY G""").fetchall()
    return {
        "rows_in": n_in,
        "rows_out": n_out,
        "rows_added_by_join": n_out - n_in,
        "rows_with_last_drop_record": n_last,
        "rows_without_last_drop_record": n_out - n_last,
        "late_switchers": n_late,
        "by_G": [{"G": g, "n": n, "mean_Y_in_absentia": a, "mean_Y_completed": c,
                  "mean_Y_attorney": t, "mean_has_attorney_d1": h, "late_switchers": ls}
                 for g, n, a, c, t, h, ls in means],
        "output_parquet": parquet.parent.name + "/" + parquet.name,
    }


def main():
    drop = parse_drop()
    outcomes_pq = table_path(__file__, "tbl_outcomes", drop, intermediate=True)
    build = build_path(__file__, "join_outcomes", drop)
    if not outcomes_pq.exists():
        raise SystemExit(f"Missing input {outcomes_pq}; run build_outcomes first")

    db = connect()
    report = {}
    for name in samples:
        treat_pq = input_path(__file__, "06_treatment", f"tbl_treatment_{name}", f"{drop2}.parquet")
        parquet = table_path(__file__, f"tbl_post_{name}", drop)
        report[name] = join_one(db, name, treat_pq, outcomes_pq, parquet)
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "join_outcomes.py",
            "drop": drop,
            "second_drop": drop2,
        },
        "parameters": {"join": "left", "keys": ["IDNCASE", "IDNPROCEEDING"], "Y_pre": 0},
        "samples": report,
    }, indent=2))


if __name__ == "__main__":
    main()