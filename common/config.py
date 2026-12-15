#!/usr/bin/env python3
"""common/config.py

Shared by every pipeline task.
Contains paths, drop arg parsing, parquet writing and the duckdb connection. 
Nothing table-specific lives here.

Scripts pass __file__, so the task folder is found from where the script lives.

Output layout (one parquet per table per drop, same idea as 02_rewrite):
    scratch/<task>/output/<stem>/<drop>.parquet
    scratch/<task>/output/intermediate/<stem>/<drop>.parquet
    scratch/<task>/output/build_json/<name>/<drop>.json

Date: Dec, 2026.
"""
import argparse
import os
import re
from pathlib import Path
import duckdb

scratch = Path(os.environ.get(
    "IMM_SCRATCH",
    f"/global/scratch/users/{os.environ.get('USER', '')}/eoir-panel-data"))


def task_dir(script):
    """Task folder of a script that lives in <task>/src/. Call with __file__."""
    return Path(script).resolve().parent.parent


def input_path(script, *parts):
    """<task>/input/<parts>, e.g. input_path(__file__, "case_data", "tbl_schedule", "2026-0301.parquet")."""
    return task_dir(script).joinpath("input", *parts)


def output_dir(script, *sub):
    """scratch/<task>/output[/<sub>], created if missing."""
    d = scratch / task_dir(script).name / "output"
    d = d.joinpath(*sub)
    d.mkdir(parents=True, exist_ok=True)
    return d


def table_path(script, stem, drop, intermediate=False):
    """scratch/<task>/output[/intermediate]/<stem>/<drop>.parquet"""
    sub = ("intermediate", stem) if intermediate else (stem,)
    return output_dir(script, *sub) / f"{drop}.parquet"


def build_path(script, name, drop):
    """scratch/<task>/output/build_json/<name>/<drop>.json"""
    return output_dir(script, "build_json", name) / f"{drop}.json"


def parse_drop():
    """Parses --drop (passed from the Makefile), e.g. 2026-0301, and validates the format."""
    p = argparse.ArgumentParser()
    p.add_argument("--drop", required=True, help="drop id, e.g. 2026-0301")
    drop = p.parse_args().drop
    if not re.fullmatch(r"\d{4}-\d{4}", drop):
        raise SystemExit(f"--drop must look like 2026-0301, got: {drop}")
    return drop


def write_parquet(db, query, parquet_path):
    """COPY a query to parquet. Writes to a temp name and renames, so a killed
    job never leaves a half-written parquet behind."""
    tmp = parquet_path.with_suffix(".parquet.tmp")
    tmp.unlink(missing_ok=True)
    db.sql(f"COPY ({query}) TO '{tmp}' (FORMAT parquet)")
    tmp.rename(parquet_path)


def connect():
    """DuckDB connection with memory/temp settings for SLURM jobs.
    (build_megamaster has run out of memory in the past.)"""
    db = duckdb.connect()
    tmp = os.environ.get("SLURM_TMPDIR") or str(scratch / "tmp")
    Path(tmp).mkdir(parents=True, exist_ok=True)
    db.sql(f"SET temp_directory = '{tmp}'")
    db.sql(f"SET memory_limit = '{os.environ.get('DUCK_MEM', '16GB')}'")
    db.sql(f"SET threads = {os.environ.get('SLURM_CPUS_PER_TASK', 4)}")
    return db