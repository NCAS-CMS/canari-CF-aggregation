#!/usr/bin/env python

"""Extract one atmosphere variable from all files in a retrieved cycle."""

import argparse
from pathlib import Path

import cf


def extract_variable(cycle_dir: Path, variable: str, six_hourly_prefix: str) -> None:
    """Write one variable-only NetCDF file per product type into cycle_dir."""
    products = []
    product_types = (six_hourly_prefix, "mon_z", "mon", "day")
    source_prefix = None

    for product_type in product_types:
        marker = f"_{product_type}__"
        files = sorted(cycle_dir.glob(f"*_{product_type}__*.nc"))
        if not files:
            raise FileNotFoundError(
                f"No {product_type} input files found in {cycle_dir}"
            )

        prefixes = {path.name.split(marker, maxsplit=1)[0] for path in files}
        if len(prefixes) != 1:
            raise ValueError(
                f"Expected one run/member for {product_type} files in {cycle_dir}; "
                f"found prefixes: {', '.join(sorted(prefixes))}"
            )

        prefix = prefixes.pop()
        if source_prefix is not None and prefix != source_prefix:
            raise ValueError(
                f"Product types do not belong to the same run/member: "
                f"{source_prefix!r} and {prefix!r}"
            )
        source_prefix = prefix
        output_path = cycle_dir / f"{prefix}_{product_type}_{variable}.nc"
        products.append((product_type, prefix, output_path))

    existing_outputs = [str(path) for _, _, path in products if path.exists()]
    if existing_outputs:
        raise FileExistsError(
            "Refusing to overwrite existing output file(s): "
            + ", ".join(existing_outputs)
        )

    for product_type, prefix, output_path in products:
        file_pattern = str(cycle_dir / f"{prefix}_{product_type}__*.nc")
        print(f"Extracting {variable} from {product_type} files: {file_pattern}")
        fields = cf.read(
            file_pattern,
            aggregate={"ncvar_identities": True, "concatenate": False},
            select=f"ncvar%{variable}",
            dask_chunks=None,
            store_dataset_chunks=False,
        )
        if not fields:
            raise ValueError(
                f"Variable {variable!r} was not found in {product_type} files"
            )

        print(f"Writing {output_path}")
        cf.write(fields, str(output_path), compress=1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "cycle_dir",
        type=Path,
        help="Retrieved cycle directory, e.g. u-cv575/19500101T0000Z",
    )
    parser.add_argument(
        "--variable",
        default="m01s30i301",
        help="NetCDF variable to extract (default: m01s30i301)",
    )
    parser.add_argument(
        "--six-hourly-prefix",
        choices=("6hr_pt", "6hr"),
        default="6hr_pt",
        help="Six-hourly input prefix (default: 6hr_pt)",
    )
    args = parser.parse_args()

    if not args.cycle_dir.is_dir():
        parser.error(f"cycle directory does not exist: {args.cycle_dir}")

    extract_variable(args.cycle_dir, args.variable, args.six_hourly_prefix)


if __name__ == "__main__":
    main()
