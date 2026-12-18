#!/usr/bin/env python3
"""06_treatment/src/build_drop2_status.py

Per drop (the second drop, e.g. 2026-0501): looks up the proceeding-case pairs selected
in the first drop (the ids catalogue of 05_pretreatment, written for DROP1) in the
schedule table with mega master status (03_classify), and keeps each pair's latest
hearing (same ranking as 04, no date cutoff; see common/latest_hearing.py).

Writes output/intermediate/tbl_drop2_status/<drop>.parquet: one row per pair that
appears in the second drop, with the second drop's hearing columns suffixed _d2.

The first drop is read from the environment variable DROP1 (the Makefile sets it).

Usage: python3 src/build_drop2_status.py --drop 2026-0501

Date: Dec, 2026.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, input_path, table_path, build_path, write_parquet
from latest_hearing import order_cols, latest_hearing_sql, unresolved_ties

drop1 = os.environ.get("DROP1", "2026-0301")

# columns of the latest hearing that are carried forward (suffixed _d2)
keep_cols = ["ADJ_DATE", "ADJ_TIME_START_SHIFT", "BASE_CITY_CODE", "IJ_CODE",
             "n_primary_cases", "n_all_cases", "belongs_to_mega_master"]


def main():
    drop = parse_drop()
    ids_pq = input_path(__file__, "05_pretreatment", "tbl_pre_ids", f"{drop1}.parquet")
    mm_pq = input_path(__file__, "03_classify", "tbl_megamaster", f"{drop}.parquet")
    parquet = table_path(__file__, "tbl_drop2_status", drop, intermediate=True)
    build = build_path(__file__, "build_drop2_status", drop)

    db = connect()
    db.sql(f"""CREATE TEMP VIEW ids AS
               SELECT DISTINCT IDNCASE, IDNPROCEEDING FROM read_parquet('{ids_pq}')""")
    # only the selected pairs, so the ranking runs on far fewer rows
    db.sql(f"""CREATE TEMP VIEW d2 AS
               SELECT m.* FROM read_parquet('{mm_pq}') m
               JOIN ids i ON m.IDNCASE = i.IDNCASE AND m.IDNPROCEEDING = i.IDNPROCEEDING""")
    cols = order_cols(db, "d2")

    n_ids = db.sql("SELECT count(*) FROM ids").fetchall()[0][0]
    n_rows, n_pairs = db.sql(
        "SELECT count(*), count(DISTINCT (IDNCASE, IDNPROCEEDING)) FROM d2").fetchall()[0]
    ties = unresolved_ties(db, "d2", cols)

    select = ", ".join(f"{c} AS {c}_d2" for c in keep_cols)
    write_parquet(db, f"""
        SELECT IDNCASE, IDNPROCEEDING, {select}
        FROM ({latest_hearing_sql("d2", cols)})""", parquet)

    n_mm, n_before_drop1 = db.sql(f"""
        SELECT count(*) FILTER (WHERE belongs_to_mega_master_d2 = 1),
               count(*) FILTER (WHERE ADJ_DATE_d2 <= DATE '{drop1[:4]}-{drop1[5:7]}-{drop1[7:9]}')
        FROM read_parquet('{parquet}')""").fetchall()[0]
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "build_drop2_status.py",
            "drop": drop,
            "first_drop": drop1,
            "inputs": [ids_pq.name, mm_pq.name],
            "output_parquet": parquet.parent.name + "/" + parquet.name,
        },
        "parameters": {"hearing_rule": "latest hearing per pair, no date cutoff", "order_by": cols},
        "funnel": [
            {"step": f"pairs selected in {drop1} (ids catalogue)", "n_pairs": n_ids},
            {"step": f"pairs with at least one hearing in {drop}", "n_pairs": n_pairs,
             "pairs_not_in_drop": n_ids - n_pairs},
        ],
        "hearing_rows_of_selected_pairs": n_rows,
        "pairs_with_unresolved_tie": ties,
        "pairs_flagged_mega_master": n_mm,
        "pairs_whose_latest_hearing_is_not_after_first_drop": n_before_drop1,
    }, indent=2))


if __name__ == "__main__":
    main()