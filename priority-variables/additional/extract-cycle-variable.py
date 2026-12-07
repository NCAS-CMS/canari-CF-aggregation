#!/usr/bin/env python

"""Create yearly heavyside-corrected diagnostics from monthly cycle files.

The four cycle directories for a year must contain all twelve monthly files.
Outputs are written to <suite_dir>/<year>, one *_heaviside_corrected.nc
file per listed diagnostic.
Zero or missing heavyside values yield missing results. Diagnostics without a
matching heavyside field in any month are skipped for the whole year.
Existing output files are replaced only after the new output is written.
"""

import argparse
import re
import tempfile
from pathlib import Path

import cf
import netCDF4


PRODUCT_VARIABLES = {
    "6hr_pt": ("m01s30i201_8", "m01s30i202_8", "m01s30i204_4",
               "m01s30i205_4", "m01s30i207_2"),
    "day": ("m01s30i201_3", "m01s30i202_3", "m01s30i204_3", "m01s30i207"),
    "day_z": ("m01s30i201_5", "m01s30i202_5"),
    "mon": ("m01s30i201", "m01s30i202", "m01s30i204"),
    "mon_z": ("m01s30i201_2", "m01s30i202_2", "m01s30i204_2"),
}
HEAVYSIDE = re.compile(r"m01s30i301(?:_\d+)?\Z")


def matching_variables(path: Path, names):
    """Find heavyside fields with exactly the same dimensions as each diagnostic."""
    with netCDF4.Dataset(path) as dataset:
        missing = [name for name in names if name not in dataset.variables]
        if missing:
            raise ValueError(f"Missing diagnostics in {path}: {', '.join(missing)}")

        heavyside = {
            name: variable.dimensions
            for name, variable in dataset.variables.items()
            if HEAVYSIDE.fullmatch(name)
        }
        pairs = {}
        for name in names:
            dimensions = dataset.variables[name].dimensions
            matches = [
                mask_name for mask_name, mask_dimensions in heavyside.items()
                if dimensions == mask_dimensions
            ]
            if len(matches) > 1:
                raise ValueError(
                    f"Ambiguous heavyside fields for {name} in {path}: "
                    f"{', '.join(matches)}"
                )
            if matches:
                pairs[name] = matches[0]
            else:
                print(f"Skipping {name} for the year: no matching heavyside grid in {path}")
        return pairs


def read_field(path: Path, name: str):
    fields = cf.read(
        str(path),
        select=f"ncvar%{name}",
        aggregate=False,
        dask_chunks=None,
        store_dataset_chunks=False,
    )
    if len(fields) != 1:
        raise ValueError(f"Expected one field for {name} in {path}; found {len(fields)}")
    return fields[0]


def process_year(suite_dir: Path, year: int, job_index: int | None = None) -> None:
    """Process all twelve months, writing one file per diagnostic."""
    diagnostics = [
        (product, name)
        for product, names in PRODUCT_VARIABLES.items()
        for name in names
    ]
    if job_index is not None:
        if not 0 <= job_index < len(diagnostics):
            raise ValueError(f"Job index must be between 0 and {len(diagnostics) - 1}")
        product, name = diagnostics[job_index]
        selected = {product: (name,)}
    else:
        selected = PRODUCT_VARIABLES

    inputs = {}
    source_prefix = None
    for product, names in selected.items():
        months = []
        for month in range(1, 13):
            cycle_month = ((month - 1) // 3) * 3 + 1
            cycle_dir = suite_dir / f"{year:04d}{cycle_month:02d}01T0000Z"
            date = f"{year:04d}{month:02d}"
            marker = f"_{product}__"
            paths = sorted(cycle_dir.glob(f"*{marker}{date}-{date}.nc"))
            if len(paths) != 1:
                raise ValueError(
                    f"Expected one {product} file for {date} in {cycle_dir}; "
                    f"found {len(paths)}"
                )
            path = paths[0]
            prefix = path.name.split(marker, maxsplit=1)[0]
            if source_prefix is not None and prefix != source_prefix:
                raise ValueError(
                    f"Files have different run/member prefixes: {source_prefix}, {prefix}"
                )
            source_prefix = prefix
            months.append((path, matching_variables(path, names)))
        inputs[product] = months

    output_dir = suite_dir / f"{year:04d}"
    jobs = []
    for product, names in selected.items():
        for name in names:
            if all(name in pairs for _, pairs in inputs[product]):
                output = output_dir / f"{source_prefix}_{product}_{name}_heaviside_corrected.nc"
                jobs.append((name, inputs[product], output))

    output_dir.mkdir(parents=True, exist_ok=True)
    for name, months, output in jobs:
        fields = cf.FieldList()
        time_sizes = 0
        for path, pairs in months:
            mask_name = pairs[name]
            heavyside = read_field(path, mask_name)
            if not heavyside.Units.equals(cf.Units("1")):
                raise ValueError(f"Heavyside field {mask_name} in {path} is not dimensionless")
            diagnostic = read_field(path, name)
            result = diagnostic / heavyside.where(cf.eq(0), x=cf.masked)
            time_sizes += result.dim("T").size
            fields.append(result)

        annual = cf.aggregate(fields, ncvar_identities=True, overlap=False)
        if len(annual) != 1 or annual[0].dim("T").size != time_sizes:
            raise ValueError(f"Monthly fields for {name} could not be combined into one year")
        result = annual[0]
        comment = result.get_property("comment", "")
        result.set_property(
            "comment",
            f"{comment + ' ' if comment else ''}"
            "Divided by the matching heavyside field; zero heavyside values are masked.",
        )
        print(f"Writing {output}")
        with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".{output.name}.") as directory:
            temporary_output = Path(directory) / output.name
            cf.write(result, str(temporary_output), compress=1, overwrite=False)
            temporary_output.replace(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite_dir", type=Path, help="Suite directory, e.g. u-cv575")
    parser.add_argument("--year", type=int, required=True, help="Year to process, e.g. 1950")
    parser.add_argument(
        "--job-index", type=int, help="Process only the diagnostic at this zero-based index"
    )
    parser.add_argument(
        "--job-count", type=int, help="Expected number of diagnostics in the job array"
    )
    args = parser.parse_args()
    if not args.suite_dir.is_dir():
        parser.error(f"suite directory does not exist: {args.suite_dir}")
    if not 1 <= args.year <= 9999:
        parser.error("year must be between 1 and 9999")
    if args.job_count is not None and args.job_count != sum(map(len, PRODUCT_VARIABLES.values())):
        parser.error("job array size does not match the number of diagnostics")
    if args.job_index is not None and not 0 <= args.job_index < sum(map(len, PRODUCT_VARIABLES.values())):
        parser.error("job index is outside the range of diagnostics")
    process_year(args.suite_dir, args.year, args.job_index)


if __name__ == "__main__":
    main()
