#!/usr/bin/env python3
"""01_import/src/check_tables.py

Compares one unzipped EOIR drop against common/eoir_table_cat.yaml.
Usage: check_tables.py DROP_DIR

Checks only: file names, sizes, header column counts.
This is not the file to read whole tables, this has to do with imports only.
"""
import csv
import os
import sys
from pathlib import Path
import yaml

here = Path(__file__).resolve().parent
catalog = here.parent.parent / "common" / "eoir_table_cat.yaml"

root = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ["EOIR_DATA_DIR"]) # check for dir as argument
drop = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ["EOIR_DATA_DIR"])
if not drop.is_dir():
    sys.exit(f"ERROR: {drop} is not a directory")

# Zips extract into <version>/EOIR Case Data <version>/..., so descend into
# that wrapper folder when present.
wrappers = [p for p in drop.glob("EOIR Case Data*") if p.is_dir()]
root = wrappers[0] if len(wrappers) == 1 else drop

cat = yaml.safe_load(catalog.read_text())
ext = cat["ext"]


def n_header_cols(path):
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        return len(next(csv.reader([f.readline()]), []))


ok = True
rows = []  # (group, table, bytes, header_cols)
print(f"== {drop.name} ==")

for name, group in cat["groups"].items():
    d = root / group["dir"]
    if not d.is_dir():
        ok = False
        print(f"{name}: DIRECTORY MISSING: {d}")
        continue
    files = {p.stem: p for p in d.glob(f"*.{ext}")}
    expected = set(group["tables"])
    missing = sorted(expected - files.keys())
    extra = sorted(files.keys() - expected)
    print(f"{name}: {len(expected)} in catalog, {len(files)} in drop")
    if missing:
        ok = False
        print(f"  MISSING from drop: {missing}")
    if extra:
        ok = False
        print(f"  NEW in drop, not in yaml: {extra}")
    for stem, p in sorted(files.items()):
        size = p.stat().st_size
        if size == 0:
            ok = False
            print(f"  EMPTY file: {p.name}")
        rows.append((name, stem, size, n_header_cols(p)))

missing_other = [f for f in cat.get("other", []) if not (root / f).exists()]
if missing_other:
    ok = False
    print(f"other: MISSING {missing_other}")

# Per-drop report
report = drop.parent / f"report_{drop.name}.tsv"
with open(report, "w") as f:
    f.write("group\ttable\tbytes\theader_cols\n")
    for r in rows:
        f.write("\t".join(map(str, r)) + "\n")
print(f"Report written to {report}")
print("OK: drop matches catalog" if ok else "DIFFERENCES FOUND (see above)")