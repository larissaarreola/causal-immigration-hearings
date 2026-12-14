#!/usr/bin/env python3
"""02_rewrite/src/csv_to_parquet.py

EOIR's csvs come malformed and are very big files.
For every drop (e.g. 2026-0301) under input/, reads all csvs
(data tables and lookup tables), adds a `drop_id` column labeling
the drop, and writes one parquet per table per drop:

    output/<group>/<table>/<drop>.parquet

Rejected lines / read errors go to output/errors/.
Existing parquets are skipped, so a timed-out job can be resubmitted.
"""
import os
from pathlib import Path
import duckdb
import yaml
from tqdm import tqdm


def header_names(csv_path, append_columns):
    """Names from the file's own header line plus placeholders for unnamed trailing columns."""
    with open(csv_path, encoding="latin-1", newline="") as f:
        names = f.readline().rstrip("\r\n").split("\t")
    return names + list(append_columns)


def find_drops(root):
    """Return [(drop_id, release_dir)] for each drop folder under root, sorted.

    Layout: root/<drop>/EOIR Case Data <drop>/{EOIR Case Data, Lookup, ...}
    """
    drops = []
    for d in sorted(p for p in Path(root).iterdir() if p.is_dir()):
        release = d / f"EOIR Case Data {d.name}"
        if release.is_dir():
            drops.append((d.name, release))
        else:
            tqdm.write(f"Skipping {d}: no 'EOIR Case Data {d.name}' folder inside")
    return drops


def read_csv_write_pq(yaml_file, drops, outpath, db_connection, lookup=False):
    """
    Reads EOIR's csvs for every drop and rewrites them to parquets with a
    `drop_id` column. Default: the 19 database tables; lookup=True: lookup tables.
    """
    group = "lookup" if lookup else "case_data"
    folder = yaml_file["groups"][group]["dir"]
    table_names = yaml_file["groups"][group]["tables"]
    overrides = yaml_file["groups"][group].get("header_overrides", {})

    failed = []
    jobs = [(t, drop, rel) for t in table_names for drop, rel in drops]
    bar = tqdm(jobs, desc=group, unit="file")

    for table, drop, release in bar:
        bar.set_postfix_str(f"{table} {drop}")
        csv_path = str(release / folder / f"{table}.csv")
        out_file = Path(outpath) / group / table / f"{drop}.parquet"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        if out_file.exists():
            continue

        opts = {}
        if table in overrides:
            # e.g. Court Motions had errors in the header
            opts["names"] = header_names(csv_path, overrides[table]["append_columns"])

        # write to a temp name, then rename, so a killed job never leaves a half-written parquet
        tmp_file = out_file.with_suffix(".parquet.tmp")
        try:
            rel = db_connection.read_csv(csv_path,
                                         delimiter="\t",
                                         quotechar="",
                                         header=True,
                                         all_varchar=True,
                                         strict_mode=False,
                                         store_rejects=True,
                                         **opts)
            rel.project(f"*, '{drop}' AS drop_id").write_parquet(str(tmp_file))
            tmp_file.rename(out_file)
        except duckdb.Error as e:
            tqdm.write(f"Failed: {table} ({drop})\n{e}\n")
            failed.append((table, drop))
            tmp_file.unlink(missing_ok=True)

    if failed:
        tqdm.write(f"Failed ({len(failed)}): {failed}")
    return failed


def dump_rejects(db_connection, outpath):
    """Rejects tables accumulate over the connection (they carry file_path, so the drop is identifiable)."""
    errdir = Path(outpath) / "errors"
    errdir.mkdir(parents=True, exist_ok=True)
    for reject in ["reject_scans", "reject_errors"]:
        try:
            db_connection.sql(f"SELECT * FROM {reject}").write_parquet(
                str(errdir / f"{reject}.parquet"))
        except duckdb.CatalogException:
            tqdm.write(f"{reject} does not exist (nothing was read this run)")


if __name__ == '__main__':
    here = Path(__file__).resolve().parent # .../imm-hearings/02_rewrite/src
    task = here.parent # .../imm-hearings/02_rewrite
    catalog = task.parent / "common" / "eoir_table_cat.yaml"
    root = task / "input" # symlink made by the Makefile -> 01_import/output
    scratch = Path(os.environ.get("IMM_SCRATCH", task.parent))
    outpath = scratch / "02_rewrite" / "output"

    with open(catalog, 'r') as file:
        data_tables = yaml.safe_load(file)

    drops = find_drops(root)
    if not drops:
        raise SystemExit(f"No drop folders found in {root}")
    print("Drops found:", [d for d, _ in drops])

    db = duckdb.connect()
    # memory intensive task: keep DuckDB from getting killed
    tmp = os.environ.get("SLURM_TMPDIR") or str(scratch / "tmp")
    Path(tmp).mkdir(parents=True, exist_ok=True)
    db.sql(f"SET temp_directory = '{tmp}'")
    db.sql(f"SET memory_limit = '{os.environ.get('DUCK_MEM', '16GB')}'")
    db.sql(f"SET threads = {os.environ.get('SLURM_CPUS_PER_TASK', 4)}")

    failed = read_csv_write_pq(data_tables, drops, outpath, db)
    failed += read_csv_write_pq(data_tables, drops, outpath, db, lookup=True)
    dump_rejects(db, outpath)
    db.close()

    if failed:
        raise SystemExit(1)   # non-zero exit so make doesn't touch the stamp