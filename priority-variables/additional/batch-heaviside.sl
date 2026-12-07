#!/bin/bash
#SBATCH --account=canari
#SBATCH --partition=debug
#SBATCH --qos=debug
#SBATCH --job-name=heaviside
#SBATCH --array=0-16%2
#SBATCH --cpus-per-task=1
#SBATCH --mem=200G
#SBATCH --time=01:00:00
#SBATCH --output=%x_%A_%a.out
#SBATCH --error=%x_%A_%a.err

set -euo pipefail

: "${suite_dir:?Set suite_dir to the suite directory}"
: "${year:?Set year to the year to process}"

if [[ "${CONDA_DEFAULT_ENV:-}" != cfa_env ]]; then
    echo "Activate cfa_env before submitting this job." >&2
    exit 1
fi

python -u extract-cycle-variable.py "$suite_dir" --year "$year" \
    --job-index "${SLURM_ARRAY_TASK_ID:?}" --job-count "${SLURM_ARRAY_TASK_COUNT:?}"
