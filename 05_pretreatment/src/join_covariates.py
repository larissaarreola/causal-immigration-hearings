#!/usr/bin/env python3
"""05_pretreatment/src/join_covariates.py

Per drop: joins each labeled table (label_pretreatment.py) to the same drop's
case table (A_TblCase, from 02_rewrite) on IDNCASE to get the covariates, and
writes the final pretreatment tables:

    output/tbl_pre_normal/<drop>.parquet
    output/tbl_pre_nonmega/<drop>.parquet

It is a left join: a labeled row with no case record is kept, with empty
covariates, and counted in the build json. Case columns that share a name with a
labeled-table column get the suffix _case (e.g. CUSTODY_case); the case table's
drop_id is not repeated. All case columns are kept; choose covariates later.

Also writes a catalogue of ids, output/tbl_pre_ids/<drop>.parquet: one row per
proceeding-case pair of the nonmega table (the larger one) with is_normal and
belongs_to_mega_master, to filter later drops with a small file.

Usage: python3 src/join_covariates.py --drop 2026-0301

Date: Dec, 2026.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, parse_drop, input_path, table_path, build_path, write_parquet

# (name in the build json, labeled stem in intermediate/, final stem in output/)
tables = [("normal", "tbl_pre_normal_labeled", "tbl_pre_normal"),
          ("nonmega", "tbl_pre_nonmega_labeled", "tbl_pre_nonmega")]


def column_names(db, view):
    return [r[0] for r in db.sql(f"DESCRIBE {view}").fetchall()]


def join_sql(db, labeled_view):

    """Left join of a labeled view to the case table (view casetbl); case columns
    that collide with labeled columns are suffixed."""

    taken = {c.upper() for c in column_names(db, labeled_view)}
    skip = {"IDNCASE", "DROP_ID"}
    case_cols = []
    for c in column_names(db, "casetbl"):
        if c.upper() in skip:
            continue
        case_cols.append(f'c."{c}" AS "{c}_case"' if c.upper() in taken else f'c."{c}"')
    return f"""
        SELECT l.*, {", ".join(case_cols)}
        FROM {labeled_view} l
        LEFT JOIN casetbl c ON l.IDNCASE = c.IDNCASE
    """


def join_report(db, labeled_view, final_pq):

    """Counts for the join. rows_added_by_join > 0 means IDNCASE is repeated
    in the case table."""

    n_in, n_cases = db.sql(f"SELECT count(*), count(DISTINCT IDNCASE) FROM {labeled_view}").fetchall()[0]
    n_out = db.sql(f"SELECT count(*) FROM read_parquet('{final_pq}')").fetchall()[0][0]
    n_no_case = db.sql(f"""
        SELECT count(*) FROM {labeled_view} l
        WHERE NOT EXISTS (SELECT 1 FROM casetbl c WHERE c.IDNCASE = l.IDNCASE)""").fetchall()[0][0]
    return {
        "rows_in": n_in,
        "cases_in": n_cases,
        "rows_out": n_out,
        "rows_without_case_record": n_no_case,
        "rows_added_by_join": n_out - n_in,
    }


def main():
    drop = parse_drop()
    case_pq = input_path(__file__, "02_rewrite", "case_data", "A_TblCase", f"{drop}.parquet")
    ids_pq = table_path(__file__, "tbl_pre_ids", drop)
    build = build_path(__file__, "join_covariates", drop)

    db = connect()
    db.sql(f"CREATE TEMP VIEW casetbl AS SELECT * FROM read_parquet('{case_pq}')")
    n_case_rows, n_case_ids = db.sql(
        "SELECT count(*), count(DISTINCT IDNCASE) FROM casetbl").fetchall()[0]

    report = {}
    for name, labeled_stem, final_stem in tables:
        labeled_pq = table_path(__file__, labeled_stem, drop, intermediate=True)
        final_pq = table_path(__file__, final_stem, drop)
        if not labeled_pq.exists():
            raise SystemExit(f"Missing input {labeled_pq}; run label_pretreatment first")
        view = f"labeled_{name}"
        db.sql(f"CREATE TEMP VIEW {view} AS SELECT * FROM read_parquet('{labeled_pq}')")
        write_parquet(db, join_sql(db, view), final_pq)
        report[name] = join_report(db, view, final_pq)
        report[name]["output_parquet"] = final_pq.parent.name + "/" + final_pq.name

    # ids catalogue, from the final nonmega table
    nonmega_final = table_path(__file__, "tbl_pre_nonmega", drop)
    write_parquet(db, f"""
        SELECT DISTINCT drop_id, IDNCASE, IDNPROCEEDING, is_normal, belongs_to_mega_master
        FROM read_parquet('{nonmega_final}')""", ids_pq)
    n_ids = db.sql(f"SELECT count(*) FROM read_parquet('{ids_pq}')").fetchall()[0][0]
    db.close()

    build.write_text(json.dumps({
        "run": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "script": "join_covariates.py",
            "drop": drop,
            "case_table": case_pq.name,
        },
        "parameters": {"join": "left", "key": "IDNCASE", "collision_suffix": "_case"},
        "case_table": {"rows": n_case_rows, "distinct_idncase": n_case_ids},
        "tables": report,
        "ids_catalogue": {"output_parquet": ids_pq.parent.name + "/" + ids_pq.name, "n_rows": n_ids},
    }, indent=2))


if __name__ == "__main__":
    main()