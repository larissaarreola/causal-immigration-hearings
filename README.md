# Immigration Hearings through a Causal Inference lens

Causal effect of being reassigned into a mega master hearing on outcomes in US immigration court (EOIR), using a panel built from three FOIA data releases from 2026.

The pipeline goes from the raw EOIR release files to the figures and tables of the report. It ws ran on the Berkeley Savio cluster with Make, Slurm (sbatch), DuckDB (Python) and R, files will need to be adjusted to personal setup if reproduction of this work is considered.

## Design of the research project

- Unit: proceeding-case pair (`IDNPROCEEDING`, `IDNCASE`).
- A **mega master hearing** is a master calendar hearing with 50 or more primary respondents (riders excluded) on the same date, city, judge and shift (AM or PM).
- Baseline (drop 1, March 2026): open proceedings scheduled on normal dockets. Covariates are measured here.
- Treatment (drop 2, May 2026): `G = 1` if the pair's latest hearing is in a mega master, `G = 0` if it is on a normal docket.
- Outcomes (drop 4, September 2026): in absentia order, case completed, attorney on schedule.
- Estimators: raw difference, conditional DID with court fixed effects, and Abadie IPW-DID (unnormalized and normalized), with court-clustered inference.

Four releases exist (`2026-0301`, `2026-0501`, `2026-0701`, `2026-0901`). Only `0301`, `0501` and `0901` are used; `0701` is never processed.

## Samples

| Sample | Baseline pairs | Control (`G = 0`) | Treated (`G = 1`) |
|---|---|---|---|
| `normal` (main) | docket of 25 or fewer at drop 1 | docket of 25 or fewer at drop 2 | mega master at drop 2 |
| `nonmega` | any pair not in a mega master at drop 1 | not in a mega master at drop 2 | mega master at drop 2 |

Courts (drop 1 `BASE_CITY_CODE`) with no treated pair are dropped within each sample. Pairs on in-between dockets (26 to 49) in the `normal` sample have no `G` and are excluded. Each model is also run excluding *late switchers*, which are controls that are in a mega master in the last drop (`full` versus `excl_late_switchers`).

## Repository layout

```
common/                 shared python helpers (config.py, latest_hearing.py)
01_import/              download and unzip the raw releases
02_rewrite/             csv to parquet (a lot of the raw csv come malformed, turning into parquets optimizes storage and file handling), adds drop_id column
03_classify/            recast tables (since everything was turned into a parquet, columns are string formatted, to use dates and times, they need to be recasted), lead/rider, schedule, megamaster per drop
04_deduplicate/         latest hearing per pair, open proceedings, join schedule and proceeding
05_pretreatment/        baseline labels, is_normal, covariates from the case table
06_treatment/           drop 2 status and G
07_posttreatment/       outcomes from the last drop, DeltaY, late switchers
08_estimation/          models (R, fixest), results csv and markdown report
09_figures/             figures and tables for the report
report/                 LaTeX sections, pdf output, figures and tables folders, these last two come directly from running 09_figures 
```

Every task has the same format, this structure is inspired by ["The task is a quantum of workflow](https://hrdag.org/2016/06/14/the-task-is-a-quantum-of-workflow/):

```
<task>/Makefile          what to build and in which order
<task>/<name>.sbatch     Slurm wrapper that runs make on a compute node
<task>/src/              scripts
<task>/input/<upstream>  symlink to the upstream task's output
```

## Where the data lives

Data and outputs are heavy and live in scratch (cause a cluster was used), an option to pull data from Hugging Face is considered in the import task, it is activated through the DOWNLOAD argument. The data releases are on Hugging Face: `larissaarreola/eoir-panel-data`. The original source is the EOIR FOIA library.

In the cluster, this is how all tasks operate
```
$IMM_SCRATCH = /global/scratch/users/$USER/eoir-panel-data     (default)
$IMM_SCRATCH/<task>/output/<table>/<drop>.parquet
$IMM_SCRATCH/<task>/output/intermediate/...
$IMM_SCRATCH/<task>/output/build_json/<script>/<drop>.json      row counts and funnels
```

Each task reads only through its `input/` symlinks, to keep them isolated. The Makefiles create them (`make` stops with a message if the upstream output does not exist yet).

## Environment

Everything is handled through a conda environment (`imm-hearings`). This repository uses R and Python, both dependencies, libraries and packages are handled through a single environment.yml file using conda. 

## Running the pipeline

Run the tasks in order (the order as defined by the tasks numbering), one at a time, after the previous one has finished, because one task's input depends on the previous task's outputs. From the slurm folder:

```bash
cd slurm
sbatch 0X_taskname.sbatch
```

The same pattern applies to the rest:

| Task | Submit | Notes |
|---|---|---|
| 03_classify | `sbatch 03_classify.sbatch` | array over the three drops |
| 04_deduplicate | `sbatch 04_deduplicate.sbatch` | |
| 05_pretreatment | `sbatch 05_pretreatment.sbatch` | |
| 06_treatment | `sbatch 06_treatment.sbatch` | uses drop 1 and drop 2 |
| 07_posttreatment | `sbatch 07_posttreatment.sbatch` | uses the last drop |
| 08_estimation | `sbatch 08_estimation.sbatch` | 4 CPUs, 6 hours, bootstrap |
| 09_figures | `sbatch 09_figures.sbatch` | summaries (python), then figures (R) |

Tasks 06 to 09 read the drops from environment variables (`DROP1`, `DROP2`, `LAST_DROP`, `LATE_DROPS`), set at the top of each sbatch file. `BOOT_B` (default 200) sets the bootstrap replications in 08.

Make is used because it only rebuilds what changed (stamp files in `<task>/output/.stamps`). To rerun a task from scratch, delete its stamps.

To rerun only the plots after editing them, no Slurm is needed, just run:

```bash
cd 09_figures && make figures
```

## Outputs

- `08_estimation/output/results/<drop>.csv`: sample, variant, n, n_treated, n_control, n_courts, outcome, model, estimate, se, ci_low, ci_high.
- `08_estimation/output/results/report_<drop>.md`: readable summary of the estimates.
- `09_figures/output/figures/`: 7 figures (pdf and png).
- `09_figures/output/tables/`: 3 tables (csv, md and tex).

## Things to know before interpreting the results

- `Y_pre = 0` for every pair, so the DID estimate equals the post-period difference. Parallel trends cannot be tested, and identification rests on selection on observables.
- Scheduled hearings are assumed to have happened. EOIR does not record reliably which ones did.
- The attorney outcome is closely tied to `has_attorney_d1` (representation at baseline).
- The estimation code (08) has been tested on synthetic data with stand-ins for `fixest` and `duckdb`. The first run on the cluster may need small fixes.

## Conventions

Each task produces a json file as a built-in report of what that task it, for reproducibility and traceability.

## Note

This is the final project for UC Berkeley's STAT 256 - Causal Inference with Prof. Peng Ding.