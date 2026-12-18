#!/bin/bash
#SBATCH --job-name=imm-posttreat
#SBATCH --account=fc_gril
#SBATCH --partition=savio2_htc
#SBATCH --output=logs/%j.out
#SBATCH --error=logs/%j.err
#SBATCH --time=03:00:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1

# Submit from 07_posttreatment/ (logs/ must exist before submitting: mkdir -p logs).
# DROPS is the last drop (outcomes), DROP1 and DROP2 are the first two drops, and
# LATE_DROPS are the drops used to find late switchers (controls treated later).
# To use drop 3 as well: run 03_classify for 2026-0701 and set LATE_DROPS="2026-0701 2026-0901".
DROPS="2026-0901"
DROP1="2026-0301"
DROP2="2026-0501"
LATE_DROPS="2026-0901"

# -e: stop at the first failing command; -u: unset variables are errors;
# -o pipefail: a failure anywhere in a pipeline is reported.
set -euo pipefail

mkdir -p logs

echo "Job is running for drops: $DROPS (first: $DROP1, second: $DROP2, late: $LATE_DROPS)"

export IMM_SCRATCH=/global/scratch/users/$USER/eoir-panel-data
export DUCK_MEM=56GB

module load anaconda3
source activate /global/scratch/users/$USER/conda_envs/imm-hearings

cd ~/causal-immigration-hearings/07_posttreatment
make DROPS="$DROPS" DROP1="$DROP1" DROP2="$DROP2" LATE_DROPS="$LATE_DROPS"
