#!/usr/bin/env python3
"""09_figures/src/summarize.py

Aggregates the big tables into small csv files that figures.R draws from, so that the
plotting step is light and doesn't need Slurm. Writes to scratch/09_figures/output/summaries/:

    masters_monthly.csv          per month of hearing date, from the last drop's schedule table
                                 with mega master status: master hearing groups (city, judge,
                                 shift, date) and primary respondents, all and in mega masters
    docket_size_<drop1>.csv      size of the master hearing groups scheduled after the first drop,
                                 in the first drop (bins of 5 primary cases)
    docket_before_after_<sample>.csv   docket size of the pairs of each final table at the first
                                 and second drop, by G (bins of 5)
    covariates_<sample>.csv      baseline covariates by G: counts of categories (NAT and CUSTODY
                                 keep their most frequent levels) and mean / sd of the first
                                 drop's docket size

The group-level numbers come from 03_classify's tbl_megamaster, the final tables from
07_posttreatment. The analysis rows are those 08_estimation uses: court, G and the outcome known.

Environment variables (the Makefile sets them): DROP1, DROP2, LAST_DROP.

Usage: python3 src/summarize.py

Date: Dec, 2026.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))  # for config file
from config import connect, input_path, output_dir

drop1 = os.environ.get("DROP1", "2026-0301")
drop2 = os.environ.get("DROP2", "2026-0501")
last_drop = os.environ.get("LAST_DROP", "2026-0901")
samples = ["normal", "nonmega"]
bin_width = 5
top_levels = {"NAT": 8, "CUSTODY": 6}   # levels kept per categorical covariate; the rest is 'other'


def write_csv(db, query, path):
    """COPY a query to csv through a temp name, so a killed job leaves no half file."""
    tmp = path.with_suffix(".csv.tmp")
    tmp.unlink(missing_ok=True)
    db.sql(f"COPY ({query}) TO '{tmp}' (FORMAT csv, HEADER)")
    tmp.rename(path)
    print("wrote", path)


def date_of(drop):
    return f"{drop[:4]}-{drop[5:7]}-{drop[7:9]}"


def masters_monthly(db, out):

    """Hearing groups per month: all master hearings and the ones that are mega masters."""

    pq = input_path(__file__, "03_classify", "tbl_megamaster", f"{last_drop}.parquet")
    write_csv(db, f"""
        WITH g AS (
            SELECT ADJ_DATE, IJ_CODE, BASE_CITY_CODE, ADJ_TIME_START_SHIFT,
                   max(n_primary_cases) AS n_primary,
                   max(belongs_to_mega_master) AS is_mega
            FROM read_parquet('{pq}')
            WHERE ADJ_DATE IS NOT NULL
            GROUP BY ALL
        )
        SELECT date_trunc('month', ADJ_DATE)::DATE AS month,
               count(*) AS n_groups,
               count(*) FILTER (WHERE is_mega = 1) AS n_mega_groups,
               sum(n_primary)::BIGINT AS primary_all,
               COALESCE(sum(n_primary) FILTER (WHERE is_mega = 1), 0)::BIGINT AS primary_mega
        FROM g
        WHERE n_primary > 0
        GROUP BY 1 ORDER BY 1
    """, out / "masters_monthly.csv")


def docket_size(db, out):

    """Docket size of the master hearing groups scheduled after the first drop, as of that drop."""

    pq = input_path(__file__, "03_classify", "tbl_megamaster", f"{drop1}.parquet")
    write_csv(db, f"""
        WITH g AS (
            SELECT ADJ_DATE, IJ_CODE, BASE_CITY_CODE, ADJ_TIME_START_SHIFT,
                   max(n_primary_cases) AS n_primary
            FROM read_parquet('{pq}')
            WHERE ADJ_DATE > DATE '{date_of(drop1)}'
            GROUP BY ALL
        )
        SELECT least((n_primary // {bin_width}) * {bin_width}, 200) AS bin_start, count(*) AS n_groups
        FROM g WHERE n_primary > 0
        GROUP BY 1 ORDER BY 1
    """, out / f"docket_size_{drop1}.csv")


def analysis_rows(sample):
    """FROM clause of the rows 08_estimation analyses for one sample."""
    pq = input_path(__file__, "07_posttreatment", f"tbl_post_{sample}", f"{last_drop}.parquet")
    return f"""read_parquet('{pq}')
               WHERE BASE_CITY_CODE IS NOT NULL AND G IS NOT NULL AND DeltaY_completed IS NOT NULL"""


def docket_before_after(db, out, sample):

    """Docket size of the analysed pairs at the first and the second drop, by G."""

    src = analysis_rows(sample)
    write_csv(db, f"""
        SELECT '{sample}' AS sample, G, 'drop 1' AS period,
               least((n_primary_cases // {bin_width}) * {bin_width}, 150) AS bin_start, count(*) AS n
        FROM {src} AND n_primary_cases IS NOT NULL GROUP BY ALL
        UNION ALL
        SELECT '{sample}', G, 'drop 2',
               least((n_primary_cases_d2 // {bin_width}) * {bin_width}, 150), count(*)
        FROM {src} AND n_primary_cases_d2 IS NOT NULL GROUP BY ALL
        ORDER BY 3, 2, 4
    """, out / f"docket_before_after_{sample}.csv")


def covariates(db, out, sample):

    """Counts of covariate categories by G, and mean / sd of the first drop's docket size."""

    src = analysis_rows(sample)
    cols = [r[0] for r in db.sql(f"DESCRIBE SELECT * FROM {src.split(' WHERE')[0]}").fetchall()]
    pick = lambda base: base + "_case" if base + "_case" in cols else base   # as in 08_estimation
    cat = {"has_attorney_d1": "has_attorney_d1", "NAT": pick("NAT"), "CUSTODY": pick("CUSTODY")}

    parts = []
    for variable, col in cat.items():
        k = top_levels.get(variable, 100)
        parts.append(f"""
            SELECT 'cat' AS type, '{variable}' AS variable,
                   CASE WHEN lvl IN (SELECT lvl FROM top_{variable}) THEN lvl ELSE 'other' END AS level,
                   G, count(*) AS n, NULL::DOUBLE AS mean, NULL::DOUBLE AS sd
            FROM lv_{variable} GROUP BY ALL""")
        db.sql(f"""CREATE OR REPLACE TEMP VIEW lv_{variable} AS
                   SELECT G, COALESCE(CAST("{col}" AS VARCHAR), 'missing') AS lvl FROM {src}""")
        db.sql(f"""CREATE OR REPLACE TEMP VIEW top_{variable} AS
                   SELECT lvl FROM lv_{variable} GROUP BY lvl ORDER BY count(*) DESC LIMIT {k}""")
    parts.append(f"""
        SELECT 'num', 'n_primary_cases_d1', NULL, G, count(*), avg(n_primary_cases),
               stddev_samp(n_primary_cases)
        FROM {src} AND n_primary_cases IS NOT NULL GROUP BY G""")
    write_csv(db, " UNION ALL ".join(parts) + " ORDER BY 1, 2, 3, 4", out / f"covariates_{sample}.csv")


def main():
    out = output_dir(__file__, "summaries")
    db = connect()
    masters_monthly(db, out)
    docket_size(db, out)
    for sample in samples:
        docket_before_after(db, out, sample)
        covariates(db, out, sample)
    db.close()


if __name__ == "__main__":
    main()