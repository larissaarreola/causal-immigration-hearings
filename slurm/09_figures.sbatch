#!/bin/bash
#SBATCH --job-name=imm-figures
#SBATCH --account=fc_gril
#SBATCH --partition=savio2_htc
#SBATCH --output=logs/%j.out
#SBATCH --error=logs/%j.err
#SBATCH --time=02:00:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1

# Submit from 09_figures/ (logs/ must exist before submitting: mkdir -p logs).
# Step 1 aggregates the big tables into small csv files (python + duckdb, heavy).
# Step 2 draws the figures and tables (R + ggplot2, light). After step 1 has run once,
# step 2 can be repeated on its own, without Slurm, with:  make figures
DROP1="2026-0301"
DROP2="2026-0501"
LAST_DROP="2026-0901"
PLOT_FROM="auto"

# -e: stop at the first failing command; -u: unset variables are errors;
# -o pipefail: a failure anywhere in a pipeline is reported.
set -euo pipefail

mkdir -p logs

echo "Job is running (drops $DROP1, $DROP2, $LAST_DROP)"

export IMM_SCRATCH=/global/scratch/users/$USER/eoir-panel-data
export DUCK_MEM=56GB

module load anaconda3
cd ~/causal-immigration-hearings/09_figures

# step 1: summaries, in the python environment
source activate /global/scratch/users/$USER/conda_envs/imm-hearings
make summaries DROP1="$DROP1" DROP2="$DROP2" LAST_DROP="$LAST_DROP"
make figures DROP1="$DROP1" DROP2="$DROP2" LAST_DROP="$LAST_DROP" PLOT_FROM="$PLOT_FROM"
