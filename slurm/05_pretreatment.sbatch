#!/bin/bash
#SBATCH --job-name=imm-pretreat
#SBATCH --account=fc_gril
#SBATCH --partition=savio2_htc
#SBATCH --output=logs/%j.out
#SBATCH --error=logs/%j.err
#SBATCH --time=02:00:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1

# Submit from 05_pretreatment/ (logs/ must exist before submitting: mkdir -p logs).
# One drop for now. To run more drops, list them: DROPS="2026-0301 2026-0501"
DROPS="2026-0301"

# -e: stop at the first failing command; -u: unset variables are errors;
# -o pipefail: a failure anywhere in a pipeline is reported.
set -euo pipefail

mkdir -p logs

echo "Job is running for drops: $DROPS"

export IMM_SCRATCH=/global/scratch/users/$USER/eoir-panel-data
export DUCK_MEM=56GB

module load anaconda3
source activate /global/scratch/users/$USER/conda_envs/imm-hearings

cd ~/causal-immigration-hearings/05_pretreatment
make DROPS="$DROPS"
