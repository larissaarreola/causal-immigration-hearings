#!/bin/bash
#SBATCH --job-name=imm-rewrite
#SBATCH --account=fc_gril
#SBATCH --partition=savio2_htc
#SBATCH --output=logs/%j.out
#SBATCH --error=logs/%j.err
#SBATCH --time=08:00:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1

# -e (exit on error): if any command fails, the script stops immediately.
# -u (unset variables are errors): using a variable that was never set stops the script.
# -o pipefail: by default, a pipeline (commands joined with |) reports the exit code of only the last command, so earlier failures are hidden.
set -euo pipefail

# Create the logs folder if it does not exist yet
mkdir -p logs

# Your actual commands follow here
echo "Job is running"

export IMM_SCRATCH=/global/scratch/users/$USER/eoir-panel-data
export DUCK_MEM=56GB

# load the environment
module load anaconda3
source activate /global/scratch/users/$USER/conda_envs/imm-hearings

cd ~/causal-immigration-hearings/02_rewrite
make