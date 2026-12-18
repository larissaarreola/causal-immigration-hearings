#!/bin/bash
#SBATCH --job-name=imm-estimation
#SBATCH --account=fc_gril
#SBATCH --partition=savio2_htc
#SBATCH --output=logs/%j.out
#SBATCH --error=logs/%j.err
#SBATCH --time=06:00:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4

# Submit from 08_estimation/ (logs/ must exist before submitting: mkdir -p logs).
# DROPS is the last drop. BOOT_B is the number of court-clustered bootstrap draws for
# model 3 (each draw refits the propensity score; lower it for a quick check).
DROPS="2026-0901"
BOOT_B=200

# -e: stop at the first failing command; -u: unset variables are errors;
# -o pipefail: a failure anywhere in a pipeline is reported.
set -euo pipefail

mkdir -p logs

echo "Job is running for drops: $DROPS (bootstrap draws: $BOOT_B)"

export IMM_SCRATCH=/global/scratch/users/$USER/eoir-panel-data

# This task runs in R
module load anaconda3
source activate /global/scratch/users/$USER/conda_envs/imm-hearings

cd ~/causal-immigration-hearings/08_estimation
make DROPS="$DROPS" BOOT_B="$BOOT_B"
