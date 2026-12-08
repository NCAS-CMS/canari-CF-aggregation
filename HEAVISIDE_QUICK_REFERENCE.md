# Heaviside Correction - Quick Reference

## What It Does
Masks unphysical "below-ground" pressure levels in UM atmospheric model output (high-elevation regions like Himalayas, Antarctica).

## Key Numbers
- **17 diagnostics** processed: 5×6hr + 4×daily + 2×daily_z + 3×monthly + 3×monthly_z
- **36 pressure levels** (DP36CCM dimension) for most diagnostics
- **Typical masking rate**: ~79% of unphysical values (<100K)
- **Processing time**: ~10-15 minutes for full year on job array

## Essential Files

| File | Purpose | Location |
|------|---------|----------|
| `batch-heaviside.sl` | SLURM job array orchestrator | `priority-variables/additional/` |
| `extract-cycle-variable.py` | Main extraction/correction script | `priority-variables/additional/` |
| `test_extract_cycle_variable.py` | Test suite (8 tests) | `tests/` |
| `HEAVISIDE_CORRECTION_README.md` | Full documentation | Repository root |

## Run Full Year Processing

```bash
cd /gws/ssde/j25b/canari/users/jonnyhtw/canari-CF-aggregation
export suite_dir=.../priority-variables/additional/u-cv575
export year=1950
sbatch priority-variables/additional/batch-heaviside.sl
```

## Validate Results

```bash
# Test that unphysical values are masked
pytest tests/test_extract_cycle_variable.py::test_heaviside_correction_masks_unphysical_temperature -v

# Run all extraction tests
pytest tests/test_extract_cycle_variable.py -v
```

## Input/Output Locations

**Input**: `suite_dir/YYYYMM01T0000Z/cv575a_1_*.nc` (12 monthly cycle files)
- Example: `u-cv575/19500101T0000Z/cv575a_1_mon__195001-195001.nc`

**Output**: `suite_dir/YYYY/cv575a_1_*_heaviside_corrected.nc` (17 annual corrected files)
- Example: `u-cv575/1950/cv575a_1_mon_m01s30i204_heaviside_corrected.nc`

## Heaviside Field Matching

Each diagnostic is automatically matched to the correct Heaviside variant:

| Diagnostic Dimension | Heaviside Field | Dimension |
|-----------------|-----------------|-----------|
| DP36CCM (36 levels) | m01s30i301_2 | DP36CCM |
| DP17 (17 levels) | m01s30i301 | DP17 |
| PLEV9H (9 levels) | m01s30i301_10 | PLEV9H |

## Verification

**Expected output**: Monthly temperature (m01s30i204) for 1950
- Original unphysical values: 875,652 (<100K)
- Corrected masked values: 690,938 (78.9% coverage)
- False positive rate: 0% (no valid values masked)

**Run the validation test**: Takes ~8 seconds
```bash
pytest tests/test_extract_cycle_variable.py::test_heaviside_correction_masks_unphysical_temperature -v
```

## Troubleshooting

| Issue | Cause | Solution |
|-------|-------|----------|
| "No matching heavyside grid" | Dimension mismatch | Check cycle file has expected Heaviside masks |
| "Ambiguous heavyside fields" | Multiple matches | Standard UM output shouldn't have this |
| Test fails: "Only X% masked" | Correction not applied | Verify cycle file format and Heaviside presence |
| Validation test skipped | Missing reference files | Copy 1950 corrected file to `u-cv575/1950/` |

## References

- Full docs: `HEAVISIDE_CORRECTION_README.md`
- Batch script: `priority-variables/additional/batch-heaviside.sl`
- Extraction script: `priority-variables/additional/extract-cycle-variable.py`
- Tests: `tests/test_extract_cycle_variable.py`
- UM docs: Heaviside function masks unphysical model levels at surface

## Recent Updates

**2026-12-08**: Added validation test for monthly temperature (m01s30i204)
- Confirms masking of unphysical values in Heaviside-corrected files
- Quick test suitable for routine quality assurance
