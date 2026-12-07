#!/usr/bin/env python

"""Divide m01s30i20* diagnostics by matching m01s30i301 heavyside fields.

Each matched diagnostic produces a separate
*_<variable>_heavyside_corrected.nc file in the cycle directory. Daily, daily
zonal, monthly, and monthly zonal inputs are processed. Fields without
matching dimensions are reported and skipped; zero or missing heavyside
values yield missing results.
"""

import argparse
import re
from pathlib import Path

import cf
import netCDF4


DIAGNOSTIC = re.compile(r"m01s30i20\d(?:_\d+)?\Z")
HEAVYSIDE = re.compile(r"m01s30i301(?:_\d+)?\Z")


def matching_variables(path: Path):
    """Find diagnostics and heavyside fields with identical dimensions."""
    with netCDF4.Dataset(path) as dataset:
        diagnostics = {
            name: variable.dimensions
            for name, variable in dataset.variables.items()
            if DIAGNOSTIC.fullmatch(name)
        }
        heavyside = {
            name: variable.dimensions
            for name, variable in dataset.variables.items()
            if HEAVYSIDE.fullmatch(name)
        }

    pairs = []
    for name, dimensions in diagnostics.items():
        matches = [
            mask_name for mask_name, mask_dimensions in heavyside.items()
            if dimensions == mask_dimensions
        ]
        if not matches:
            print(f"Skipping {path.name}: {name} has no matching heavyside grid")
        elif len(matches) > 1:
            raise ValueError(
                f"Ambiguous heavyside fields for {name} in {path}: "
                f"{', '.join(matches)}"
            )
        else:
            pairs.append((name, matches[0]))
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


def output_path(path: Path, variable: str) -> Path:
    return path.with_name(f"{path.stem}_{variable}_heavyside_corrected.nc")


def process_file(path: Path, pairs) -> None:
    """Write each corrected diagnostic, masking zero and missing values."""
    masks = {}
    for name, mask_name in pairs:
        if mask_name not in masks:
            heavyside = read_field(path, mask_name)
            if not heavyside.Units.equals(cf.Units("1")):
                raise ValueError(f"Heavyside field {mask_name} in {path} is not dimensionless")
            masks[mask_name] = heavyside.where(cf.eq(0), x=cf.masked)

        diagnostic = read_field(path, name)
        result = diagnostic / masks[mask_name]
        comment = diagnostic.get_property("comment", "")
        result.set_property(
            "comment",
            f"{comment + ' ' if comment else ''}"
            f"Divided by {mask_name}; zero heavyside values are masked.",
        )
        destination = output_path(path, name)
        print(f"Writing {destination}")
        cf.write(result, str(destination), compress=1, overwrite=False)

    if not pairs:
        print(f"No matching diagnostics in {path}; no output written")


def process_cycle(cycle_dir: Path) -> None:
    """Create one file per input diagnostic, without overwriting outputs."""
    product_types = ("day", "day_z", "mon", "mon_z")
    inputs = []
    source_prefix = None
    for product_type in product_types:
        marker = f"_{product_type}__"
        filename_pattern = re.compile(
            rf".*_{re.escape(product_type)}__\d{{6}}-\d{{6}}\.nc\Z"
        )
        files = sorted(
            path for path in cycle_dir.glob(f"*_{product_type}__*.nc")
            if filename_pattern.fullmatch(path.name)
        )
        if not files:
            raise FileNotFoundError(f"No {product_type} input files found in {cycle_dir}")
        prefixes = {path.name.split(marker, maxsplit=1)[0] for path in files}
        if len(prefixes) != 1:
            raise ValueError(f"Expected one run/member in {cycle_dir}: {sorted(prefixes)}")
        prefix = prefixes.pop()
        if source_prefix is not None and prefix != source_prefix:
            raise ValueError(f"Product types have different run/member prefixes: {source_prefix}, {prefix}")
        source_prefix = prefix
        inputs.extend(files)

    jobs = [(path, matching_variables(path)) for path in inputs]
    outputs = [output_path(path, name) for path, pairs in jobs for name, _ in pairs]
    existing = [str(path) for path in outputs if path.exists() or path.is_symlink()]
    if existing:
        raise FileExistsError("Refusing to overwrite existing output file(s): " + ", ".join(existing))

    for path, pairs in jobs:
        process_file(path, pairs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "cycle_dir",
        type=Path,
        help="Retrieved cycle directory, e.g. u-cv575/19500101T0000Z",
    )
    args = parser.parse_args()
    if not args.cycle_dir.is_dir():
        parser.error(f"cycle directory does not exist: {args.cycle_dir}")
    process_cycle(args.cycle_dir)


if __name__ == "__main__":
    main()
