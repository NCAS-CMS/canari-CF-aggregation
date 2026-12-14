#!/bin/bash
#SBATCH --account=canari
#SBATCH --partition=debug
#SBATCH --qos=debug
#SBATCH --mem=200G
#SBATCH --output=%x_%j.out
#SBATCH --error=%x_%j.err

set -e

if [ "$#" -lt 2 ]; then
    echo "Usage: sbatch batch-get-heaviside.sl RUNID YEAR [YEAR ...]" >&2
    exit 1
fi

runid=$1
shift

conda activate cfa_env

for year in "$@"; do
    papermill heaviside.ipynb \
        "output-heaviside-${runid}-${year}-${SLURM_JOB_ID}.ipynb" \
        -p year "$year" -p runid "$runid"
done
