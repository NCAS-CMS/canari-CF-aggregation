import importlib.util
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


def make_file(path, ambiguous=False):
    with netCDF4.Dataset(path, "w") as dataset:
        for dimension, values in (
            ("time", [0]),
            ("pressure", [1000, 500]),
            ("other_pressure", [900, 400]),
            ("latitude", [10, 20]),
            ("other_latitude", [30, 40]),
            ("longitude", [0]),
        ):
            dataset.createDimension(dimension, len(values))
            coordinate = dataset.createVariable(dimension, "f8", (dimension,))
            coordinate[:] = values
        dataset.variables["time"].units = "days since 1950-01-01"
        dataset.variables["time"].standard_name = "time"
        dataset.variables["pressure"].units = "hPa"
        dataset.variables["other_pressure"].units = "hPa"
        dataset.variables["latitude"].units = "degrees_north"
        dataset.variables["other_latitude"].units = "degrees_north"
        dataset.variables["longitude"].units = "degrees_east"

        dims = ("time", "pressure", "latitude", "longitude")
        diagnostic = dataset.createVariable("m01s30i201_3", "f4", dims, fill_value=-999)
        diagnostic.units = "K"
        diagnostic[:] = [[[[10], [4]], [[2], [-999]]]]
        second_diagnostic = dataset.createVariable("m01s30i204_3", "f4", dims)
        second_diagnostic.units = "K"
        second_diagnostic[:] = 2
        mask = dataset.createVariable("m01s30i301_4", "f4", dims, fill_value=-999)
        mask.units = "1"
        mask[:] = [[[[1], [0.5]], [[0], [1]]]]

        other_dims = ("time", "other_pressure", "latitude", "longitude")
        other_mask = dataset.createVariable("m01s30i301_6", "f4", other_dims)
        other_mask.units = "1"
        other_mask[:] = 0.25
        unmatched_dims = ("time", "pressure", "other_latitude", "longitude")
        unmatched = dataset.createVariable("m01s30i202_3", "f4", unmatched_dims)
        unmatched.units = "K"
        unmatched[:] = 1
        if ambiguous:
            duplicate = dataset.createVariable("m01s30i301_7", "f4", dims)
            duplicate.units = "1"
            duplicate[:] = 1


@pytest.fixture
def cycle(tmp_path):
    for product in ("6hr_pt", "day", "day_z", "mon", "mon_z"):
        make_file(tmp_path / f"cv575a_1_{product}__195001-195001.nc")
    return tmp_path


def test_process_cycle_masks_zero_and_corrects_fractions(cycle, capsys):
    originals = {path: path.read_bytes() for path in cycle.glob("*.nc")}
    extract.process_cycle(cycle)

    for source, contents in originals.items():
        if "_6hr_pt__" in source.name:
            assert not list(cycle.glob(f"{source.stem}_*_heavyside_corrected.nc"))
            assert source.read_bytes() == contents
            continue
        output = source.with_name(f"{source.stem}_m01s30i201_3_heavyside_corrected.nc")
        fields = cf.read(str(output), aggregate=False)
        assert len(fields) == 1
        assert fields[0].nc_get_variable() == "m01s30i201_3"
        values = fields[0].array.reshape(-1)
        np.testing.assert_array_equal(values[:2], [10, 8])
        np.testing.assert_array_equal(np.ma.getmaskarray(values), [False, False, True, True])
        second_output = source.with_name(f"{source.stem}_m01s30i204_3_heavyside_corrected.nc")
        second_fields = cf.read(str(second_output), aggregate=False)
        assert len(second_fields) == 1
        assert second_fields[0].nc_get_variable() == "m01s30i204_3"
        assert source.read_bytes() == contents
    assert "m01s30i202_3 has no matching heavyside grid" in capsys.readouterr().out

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        extract.process_cycle(cycle)


def test_ambiguous_matching_heavyside_stops_before_writing(cycle):
    path = cycle / "cv575a_1_mon__195001-195001.nc"
    make_file(path, ambiguous=True)
    with pytest.raises(ValueError, match="Ambiguous heavyside fields"):
        extract.process_cycle(cycle)
    assert not list(cycle.glob("*_heavyside_corrected.nc"))


def test_six_hourly_input_is_not_required(cycle):
    (cycle / "cv575a_1_6hr_pt__195001-195001.nc").unlink()
    extract.process_cycle(cycle)
    assert len(list(cycle.glob("*_heavyside_corrected.nc"))) == 8


def test_missing_heavyside_value_is_masked(cycle):
    source = cycle / "cv575a_1_mon_z__195001-195001.nc"
    with netCDF4.Dataset(source, "a") as dataset:
        dataset.variables["m01s30i301_4"][0, 0, 1, 0] = -999

    output = source.with_name(f"{source.stem}_m01s30i201_3_heavyside_corrected.nc")
    extract.process_file(source, extract.matching_variables(source))
    values = cf.read(str(output), aggregate=False)[0].array.reshape(-1)
    np.testing.assert_array_equal(np.ma.getmaskarray(values), [False, True, True, True])
