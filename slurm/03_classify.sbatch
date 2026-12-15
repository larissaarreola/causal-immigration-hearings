#!/bin/bash
#SBATCH --job-name=imm-classify
#SBATCH --account=fc_gril
#SBATCH --partition=savio2_htc
#SBATCH --output=logs/%A_%a.out
#SBATCH --error=logs/%A_%a.err
#SBATCH --time=02:00:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --array=0-2

# One array task per drop. To add a drop, add it here and widen --array.
# Submit from 03_classify/ (logs/ must exist before submitting: mkdir -p logs).
DROPS=(2026-0301 2026-0501 2026-0901)

# -e: stop at the first failing command; -u: unset variables are errors;
# -o pipefail: a failure anywhere in a pipeline is reported.
set -euo pipefail

mkdir -p logs

DROP=${DROPS[$SLURM_ARRAY_TASK_ID]}
echo "Job is running for drop $DROP"

export IMM_SCRATCH=/global/scratch/users/$USER/eoir-panel-data
export DUCK_MEM=50GB

module load anaconda3
source activate /global/scratch/users/$USER/conda_envs/imm-hearings

cd ~/causal-immigration-hearings/03_classify
make DROPS="$DROP"
