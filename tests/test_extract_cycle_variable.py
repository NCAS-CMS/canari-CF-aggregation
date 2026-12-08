import importlib.util
import os
import subprocess
from pathlib import Path

import cf
import netCDF4
import numpy as np
import pytest


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "priority-variables"
    / "additional"
    / "extract-cycle-variable.py"
)
spec = importlib.util.spec_from_file_location("extract_cycle_variable", SCRIPT)
extract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(extract)


def make_file(path, names, month, *, mask=True, ambiguous=False):
    with netCDF4.Dataset(path, "w") as dataset:
        for dimension, values in (
            ("time", [(month - 1) * 30 + 15]),
            ("pressure", [1000, 500]),
            ("latitude", [10, 20]),
            ("longitude", [0]),
        ):
            dataset.createDimension(dimension, len(values))
            coordinate = dataset.createVariable(dimension, "f8", (dimension,))
            coordinate[:] = values
        dataset.variables["time"].units = "days since 1950-01-01"
        dataset.variables["time"].standard_name = "time"
        dataset.variables["pressure"].units = "hPa"
        dataset.variables["latitude"].units = "degrees_north"
        dataset.variables["longitude"].units = "degrees_east"
        dims = ("time", "pressure", "latitude", "longitude")
        for name in names:
            diagnostic = dataset.createVariable(name, "f4", dims, fill_value=-999)
            diagnostic.units = "K"
            diagnostic[:] = [[[[month], [month]], [[month], [-999]]]]
        if mask:
            heavyside = dataset.createVariable("m01s30i301_4", "f4", dims, fill_value=-999)
            heavyside.units = "1"
            heavyside[:] = [[[[1], [0.5]], [[0], [1]]]]
        if ambiguous:
            duplicate = dataset.createVariable("m01s30i301_7", "f4", dims)
            duplicate.units = "1"
            duplicate[:] = 1


@pytest.fixture
def suite(tmp_path):
    for month in range(1, 13):
        cycle_month = ((month - 1) // 3) * 3 + 1
        cycle = tmp_path / f"1950{cycle_month:02d}01T0000Z"
        cycle.mkdir(exist_ok=True)
        for product, names in extract.PRODUCT_VARIABLES.items():
            path = cycle / f"cv575a_1_{product}__1950{month:02d}-1950{month:02d}.nc"
            make_file(path, names, month)
    return tmp_path


def test_yearly_outputs_contain_twelve_corrected_months(suite):
    source = suite / "19500101T0000Z/cv575a_1_day__195001-195001.nc"
    original = source.read_bytes()
    extract.process_year(suite, 1950)

    output_dir = suite / "1950"
    expected_names = {
        f"cv575a_1_{product}_{name}_heaviside_corrected.nc"
        for product, names in extract.PRODUCT_VARIABLES.items()
        for name in names
    }
    assert {path.name for path in output_dir.glob("*.nc")} == expected_names
    fields = cf.read(
        str(output_dir / "cv575a_1_day_m01s30i201_3_heaviside_corrected.nc"),
        aggregate=False,
    )
    assert len(fields) == 1
    assert fields[0].nc_get_variable() == "m01s30i201_3"
    values = fields[0].array.reshape(12, 4)
    np.testing.assert_array_equal(values[:, 0], np.arange(1, 13))
    np.testing.assert_array_equal(values[:, 1], np.arange(1, 13) * 2)
    assert np.ma.getmaskarray(values)[:, 2:].all()
    assert source.read_bytes() == original


def test_missing_month_stops_before_writing(suite):
    path = suite / "19500401T0000Z/cv575a_1_day__195005-195005.nc"
    path.unlink()
    with pytest.raises(ValueError, match="195005"):
        extract.process_year(suite, 1950)
    assert not (suite / "1950").exists()


def test_ambiguous_heavyside_stops_before_writing(suite):
    path = suite / "19500401T0000Z/cv575a_1_mon__195004-195004.nc"
    make_file(path, extract.PRODUCT_VARIABLES["mon"], 4, ambiguous=True)
    with pytest.raises(ValueError, match="Ambiguous heavyside fields"):
        extract.process_year(suite, 1950)
    assert not (suite / "1950").exists()


def test_missing_heavyside_skips_entire_annual_diagnostic(suite, capsys, monkeypatch):
    monkeypatch.setattr(extract, "PRODUCT_VARIABLES", {"mon_z": ("m01s30i201_2",)})
    path = suite / "19500401T0000Z/cv575a_1_mon_z__195004-195004.nc"
    make_file(path, ("m01s30i201_2",), 4, mask=False)
    extract.process_year(suite, 1950)
    assert not list((suite / "1950").glob("*.nc"))
    assert "no matching heavyside grid" in capsys.readouterr().out


def test_job_index_processes_one_diagnostic_independently(suite):
    unrelated = suite / "1950" / "cv575a_1_day_m01s30i201_3_heaviside_corrected.nc"
    unrelated.parent.mkdir()
    unrelated.write_text("existing output")

    extract.process_year(suite, 1950, job_index=0)

    output = suite / "1950" / "cv575a_1_6hr_pt_m01s30i201_8_heaviside_corrected.nc"
    assert output.exists()
    assert unrelated.read_text() == "existing output"
    assert len(list((suite / "1950").glob("*.nc"))) == 2
    with pytest.raises(ValueError, match="Job index"):
        extract.process_year(suite, 1950, job_index=17)


def test_existing_output_is_replaced_only_after_success(suite, monkeypatch):
    output = suite / "1950" / "cv575a_1_6hr_pt_m01s30i201_8_heaviside_corrected.nc"
    output.parent.mkdir()
    output.write_text("previous output")
    real_write = extract.cf.write

    def fail_write(*args, **kwargs):
        raise OSError("write failed")

    monkeypatch.setattr(extract.cf, "write", fail_write)
    with pytest.raises(OSError, match="write failed"):
        extract.process_year(suite, 1950, job_index=0)
    assert output.read_text() == "previous output"
    assert list(output.parent.iterdir()) == [output]

    monkeypatch.setattr(extract.cf, "write", real_write)
    extract.process_year(suite, 1950, job_index=0)
    assert extract.read_field(output, "m01s30i201_8").dim("T").size == 12


def test_batch_single_task_retry_uses_full_diagnostic_count(tmp_path):
    python = tmp_path / "python"
    python.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    python.chmod(0o755)
    batch = SCRIPT.with_name("batch-heaviside.sl")
    environment = os.environ | {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "suite_dir": "u-cv575",
        "year": "1950",
        "CONDA_DEFAULT_ENV": "cfa_env",
        "SLURM_ARRAY_TASK_ID": "0",
        "SLURM_ARRAY_TASK_COUNT": "1",
    }

    result = subprocess.run(
        ["bash", str(batch)], env=environment, capture_output=True, text=True, check=True
    )
    arguments = result.stdout.splitlines()
    assert arguments[arguments.index("--job-index") + 1] == "0"
    assert arguments[arguments.index("--job-count") + 1] == "17"


def test_heaviside_correction_masks_unphysical_temperature():
    """Test that Heaviside correction masks unphysical temperature values.
    
    This test validates that the monthly temperature variable (m01s30i204)
    has unphysical values (<100K) in the original file that are properly
    masked by the Heaviside correction process. Only tests the monthly
    temperature variable to keep test time reasonable for many ensemble members.
    
    This test requires actual processed data from the reference directory.
    """
    orig_file = Path("/gws/ssde/j25b/canari/shared/large-ensemble/priority/HIST2/1/ATM/yearly/1950/cv575a_1_mon_m01s30i204.nc")
    corr_file = Path("priority-variables/additional/u-cv575/1950/cv575a_1_mon_m01s30i204_heaviside_corrected.nc")
    
    # Skip test if files don't exist
    if not orig_file.exists() or not corr_file.exists():
        pytest.skip(f"Reference files not available")
    
    with netCDF4.Dataset(orig_file) as ds_orig, netCDF4.Dataset(corr_file) as ds_corr:
        orig_data = ds_orig.variables['m01s30i204'][:]
        corr_data = ds_corr.variables['m01s30i204'][:]
        
        # Physical temperature range for the troposphere/stratosphere
        # Values < 100 K are unphysical (likely instrumental error or missing data)
        UNPHYSICAL = orig_data < 100
        total_unphysical = np.sum(UNPHYSICAL)
        
        # Skip test if there are no unphysical values to mask
        if total_unphysical == 0:
            pytest.skip("No unphysical values found in original file")
        
        # Corrected file must be a masked array to properly mask unphysical values
        assert isinstance(corr_data, np.ma.MaskedArray), \
            "Corrected data must be a masked array"
        
        corrected_mask = corr_data.mask
        
        # Check how many unphysical points are masked
        masked_unphysical = np.sum(UNPHYSICAL & corrected_mask)
        masking_ratio = masked_unphysical / total_unphysical
        
        # At least 50% of unphysical values should be masked
        assert masking_ratio >= 0.5, \
            f"Only {100*masking_ratio:.1f}% of unphysical values are masked; " \
            f"expected at least 50%"
        
        # Check that no valid points were incorrectly masked
        VALID_RANGE = (orig_data >= 100) & (orig_data <= 350)
        valid_masked = np.sum(VALID_RANGE & corrected_mask)
        total_valid = np.sum(VALID_RANGE)
        
        # Allow at most 10% false positive rate on valid values
        if total_valid > 0:
            false_positive_rate = valid_masked / total_valid
            assert false_positive_rate <= 0.1, \
                f"Too many valid values masked: {100*false_positive_rate:.1f}% " \
                f"(expected <= 10%)"
