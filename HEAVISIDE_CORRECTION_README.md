# Heaviside Correction Process

## Overview

The Heaviside correction process masks unphysical "below-ground" pressure levels in atmospheric model output. When a model's pressure coordinates go below the Earth's surface topography (in high-elevation regions like the Himalayas or Antarctica), the temperature values become unphysical and unreliable. The Heaviside function (m01s30i301 and variants) masks these regions.

## Why It's Needed

The UM model uses a terrain-following coordinate system. At high elevations, some pressure levels may fall below the surface. The Heaviside function provides a masking field for each pressure level to identify which grid points are physically valid.

**Example Impact (1950 monthly temperature, m01s30i204):**
- Original uncorrected file: 875,652 unphysical values (<100K)
  - Level 0: 621,244 unphysical points (27% of level 0)
  - Level 1: 173,368 unphysical points (10% of level 1)
  - Level 2: 81,040 unphysical points (5% of level 2)
- After correction: 690,938 unphysical values masked (78.9% masking rate)

## Files Involved

### 1. `batch-heaviside.sl` (SLURM batch script)
**Location:** `priority-variables/additional/batch-heaviside.sl`

Orchestrates parallel processing of Heaviside corrections:
- Submits a job array where each task processes one diagnostic variable
- Calls `extract-cycle-variable.py` with appropriate job indices
- Environment variables:
  - `suite_dir`: Path to suite directory (e.g., `u-cv575`)
  - `year`: Year to process (e.g., `1950`)
  - `CONDA_DEFAULT_ENV`: Conda environment (default: `cfa_env`)

**Usage:**
```bash
export suite_dir=u-cv575
export year=1950
sbatch priority-variables/additional/batch-heaviside.sl
```

### 2. `extract-cycle-variable.py` (Main extraction script)
**Location:** `priority-variables/additional/extract-cycle-variable.py`

Extracts yearly Heaviside-corrected diagnostics from monthly cycle files.

**Key components:**

#### PRODUCT_VARIABLES
Defines which diagnostics to extract and their Heaviside masks:
```python
PRODUCT_VARIABLES = {
    "6hr_pt": ("m01s30i201_8", "m01s30i202_8", "m01s30i204_4",
               "m01s30i205_4", "m01s30i207_2"),
    "day": ("m01s30i201_3", "m01s30i202_3", "m01s30i204_3", "m01s30i207"),
    "day_z": ("m01s30i201_5", "m01s30i202_5"),
    "mon": ("m01s30i201", "m01s30i202", "m01s30i204"),
    "mon_z": ("m01s30i201_2", "m01s30i202_2", "m01s30i204_2"),
}
```
**Total: 17 diagnostics** (5 × 6-hourly, 4 × daily, 2 × daily zonal, 3 × monthly, 3 × monthly zonal)

#### Heaviside Matching
Multiple Heaviside variants exist in cycle files with different dimensionalities:
- `m01s30i301`: 17 pressure levels (DP17 dimension)
- `m01s30i301_2`: 36 pressure levels (DP36CCM dimension) ← **Main one for most diagnostics**
- `m01s30i301_10`: 9 pressure levels (PLEV9H dimension)

The script **automatically matches** each diagnostic to the correct Heaviside variant by comparing dimensions.

#### Processing Flow
1. Reads 12 monthly cycle files from `suite_dir/YYYYMM01T0000Z/`
2. For each diagnostic:
   - Finds matching Heaviside field in each month
   - Divides diagnostic by Heaviside field: `diagnostic / heaviside.where(cf.eq(0), x=cf.masked)`
   - Masks points where Heaviside = 0
   - Aggregates 12 corrected months into one annual file
3. Writes output to `suite_dir/YYYY/cv575a_1_{product}_{name}_heaviside_corrected.nc`

**Usage:**
```bash
# Process all diagnostics for a year
python priority-variables/additional/extract-cycle-variable.py u-cv575 --year 1950

# Process single diagnostic (job_index 0 = m01s30i201_8)
python priority-variables/additional/extract-cycle-variable.py u-cv575 --year 1950 --job-index 0
```

### 3. Test Suite
**Location:** `tests/test_extract_cycle_variable.py`

#### Existing Tests
- `test_yearly_outputs_contain_twelve_corrected_months`: Verifies 12 months are aggregated correctly
- `test_missing_month_stops_before_writing`: Error handling for missing input files
- `test_ambiguous_heavyside_stops_before_writing`: Error handling for multiple matching Heaviside fields
- `test_missing_heavyside_skips_entire_annual_diagnostic`: Skips diagnostics without matching Heaviside
- `test_job_index_processes_one_diagnostic_independently`: Job array independence
- `test_existing_output_is_replaced_only_after_success`: Atomic file replacement
- `test_batch_single_task_retry_uses_full_diagnostic_count`: Batch script job counting

#### New Test: `test_heaviside_correction_masks_unphysical_temperature()`
**Purpose:** Validates that unphysical temperature values are properly masked.

**What it checks:**
1. Compares original uncorrected file with corrected file for m01s30i204 (monthly temperature)
2. Identifies unphysical values (<100K) in original
3. Verifies ≥50% of unphysical values are masked in corrected file
4. Verifies <10% false positive rate (valid values incorrectly masked)

**Why monthly temperature only:**
- Takes ~8 seconds to run
- Fast enough to run routinely for validation
- Testing all 17 diagnostics would take much longer
- Temperature is a key variable (most likely to have unphysical values)

**Run the test:**
```bash
# Single test
pytest tests/test_extract_cycle_variable.py::test_heaviside_correction_masks_unphysical_temperature -v

# All tests
pytest tests/test_extract_cycle_variable.py -v
```

## Input Data Structure

Cycle files are organized by cycle quarter (Q1, Q2, Q3, Q4):
```
u-cv575/
├── 19500101T0000Z/      # Q1 (Jan-Mar)
│   ├── cv575a_1_6hr_pt__195001-195001.nc
│   ├── cv575a_1_mon__195001-195001.nc
│   └── ... (months 1-3)
├── 19500401T0000Z/      # Q2 (Apr-Jun)
└── ...
```

Each file contains:
- Diagnostic variables (e.g., m01s30i204 for temperature)
- Multiple Heaviside masks (m01s30i301, m01s30i301_2, m01s30i301_10)
- Dimension: (time, pressure_level, latitude, longitude)

## Output Data Structure

Corrected files are organized by year:
```
u-cv575/
└── 1950/
    ├── cv575a_1_6hr_pt_m01s30i201_8_heaviside_corrected.nc
    ├── cv575a_1_6hr_pt_m01s30i202_8_heaviside_corrected.nc
    ├── cv575a_1_day_m01s30i204_3_heaviside_corrected.nc  ← Monthly temperature equivalent
    └── ... (16 total files)
```

**Key properties of corrected files:**
- One diagnostic per file
- 12 time steps (monthly) or higher frequency (6-hourly, daily)
- Masked array format (masked values represented as NaN)
- Comment field updated to explain masking

## Example: Processing Year 1950

```bash
# Step 1: Submit batch job
cd /gws/ssde/j25b/canari/users/jonnyhtw/canari-CF-aggregation
export suite_dir=/gws/ssde/j25b/canari/users/jonnyhtw/canari-CF-aggregation/priority-variables/additional/u-cv575
export year=1950
sbatch priority-variables/additional/batch-heaviside.sl

# Step 2: Monitor progress
squeue -u $USER

# Step 3: Verify outputs
ls -lh priority-variables/additional/u-cv575/1950/

# Step 4: Run validation tests
pytest tests/test_extract_cycle_variable.py::test_heaviside_correction_masks_unphysical_temperature -v
```

## Common Issues & Troubleshooting

### No Heaviside mask found
**Symptom:** "Skipping {name} for the year: no matching heavyside grid"
**Cause:** The diagnostic dimensions don't match any Heaviside variant in the input file
**Fix:** Verify cycle files contain expected Heaviside masks: `ncdump -h file.nc | grep -i heavy`

### Ambiguous Heavyside fields
**Symptom:** "Ambiguous heavyside fields for {name}: ..."
**Cause:** Multiple Heaviside variants have matching dimensions
**Fix:** This shouldn't happen with standard UM output; check file integrity

### Unphysical values still present
**Symptom:** Corrected file contains values <100K or other unphysical extremes
**Cause:** Could indicate Heaviside correction wasn't applied, or masking didn't work
**Fix:** Run validation test: `pytest tests/test_extract_cycle_variable.py::test_heaviside_correction_masks_unphysical_temperature -v`

## Performance Notes

- Single diagnostic extraction: ~30-60 seconds (depending on data I/O)
- Full year (17 diagnostics): ~10-15 minutes on job array
- Monthly temperature validation test: ~8 seconds
- Full test suite: ~45 seconds

## References

**UM Documentation:**
- Heaviside function: Masks unphysical pressure levels at model surface
- m01s30i301: Primary Heaviside field (matches most diagnostics)
- m01s30i301_2: Heaviside on 36 pressure levels (matches main diagnostics)

**Code:**
- CF library: Used for field aggregation (cf.read, cf.write, cf.aggregate)
- netCDF4: Used for direct validation and testing
- numpy.ma: Masked array operations for validation

## Last Updated
December 8, 2026 - Added Heaviside validation test for monthly temperature (m01s30i204)
