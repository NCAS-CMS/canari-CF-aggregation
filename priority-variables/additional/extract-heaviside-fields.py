#!/usr/bin/env python

"""Extract all Heaviside fields (s30i301) from monthly cycle files for a year.

For each month, extracts all variables matching s30i301 from each product file
(6hr_pt, day, day_z, mon, mon_z) and combines them into individual monthly files.
Then combines all 12 monthly files into a single yearly file and removes the
monthly constituent files.
"""

import argparse
import re
import tempfile
from pathlib import Path

import cf
import netCDF4


PRODUCTS = ("6hr_pt", "day", "day_z", "mon", "mon_z")
HEAVISIDE_PATTERN = re.compile(r".*s30i301.*")


def extract_heaviside_fields(suite_dir: Path, year: int) -> None:
    """Extract all Heaviside fields (s30i301) from each month and combine into yearly file."""
    output_dir = suite_dir / f"{year:04d}"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    source_prefix = None
    monthly_files = []
    
    # Iterate through 12 months
    for month in range(1, 13):
        cycle_month = ((month - 1) // 3) * 3 + 1
        cycle_dir = suite_dir / f"{year:04d}{cycle_month:02d}01T0000Z"
        date = f"{year:04d}{month:02d}"
        
        if not cycle_dir.exists():
            raise ValueError(f"Cycle directory does not exist: {cycle_dir}")
        
        monthly_fields = cf.FieldList()
        
        # Try each product type to find Heaviside fields
        for product in PRODUCTS:
            marker = f"_{product}__"
            paths = sorted(cycle_dir.glob(f"*{marker}{date}-{date}.nc"))
            
            if len(paths) != 1:
                continue  # This product not available for this month
            
            path = paths[0]
            
            # Determine source prefix from first file found
            if source_prefix is None:
                source_prefix = path.name.split(marker, maxsplit=1)[0]
            
            # First, use netCDF4 to find which variables contain s30i301
            with netCDF4.Dataset(path) as dataset:
                heaviside_vars = [
                    var_name for var_name in dataset.variables
                    if HEAVISIDE_PATTERN.match(var_name)
                ]
            
            if not heaviside_vars:
                continue
            
            # Read each Heaviside variable
            for var_name in heaviside_vars:
                try:
                    fields = cf.read(
                        str(path),
                        select=f"ncvar%{var_name}",
                        aggregate=False,
                        dask_chunks=None,
                        store_dataset_chunks=False,
                    )
                    if len(fields) >= 1:
                        for field in fields:
                            monthly_fields.append(field)
                            print(f"  Extracted {var_name} from {product} for {date}")
                except Exception as e:
                    print(f"Warning: Could not read {var_name} from {path}: {e}")
        
        if monthly_fields:
            # Aggregate and write this month's Heaviside fields
            annual = cf.aggregate(monthly_fields, ncvar_identities=True, overlap=False)
            if len(annual) != 1:
                print(f"Warning: Got {len(annual)} fields after aggregation for {date}")
            
            result = annual[0] if len(annual) == 1 else cf.FieldList(annual)
            
            output_file = output_dir / f"{source_prefix}_heaviside_{date}.nc"
            print(f"Writing {output_file}")
            with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".{output_file.name}.") as directory:
                temporary_output = Path(directory) / output_file.name
                cf.write(result, str(temporary_output), compress=1, overwrite=False)
                temporary_output.replace(output_file)
            monthly_files.append(output_file)
            print(f"  Successfully wrote {output_file}")
        else:
            print(f"No Heaviside fields found for {date}")
    
    # Combine all monthly files into a single yearly file
    if monthly_files:
        print(f"\nCombining {len(monthly_files)} monthly files into yearly file...")
        all_yearly_fields = cf.FieldList()
        
        for monthly_file in monthly_files:
            try:
                fields = cf.read(
                    str(monthly_file),
                    aggregate=False,
                    dask_chunks=None,
                    store_dataset_chunks=False,
                )
                all_yearly_fields.extend(fields)
            except Exception as e:
                print(f"Warning: Could not read {monthly_file}: {e}")
        
        if all_yearly_fields:
            # Aggregate all yearly fields
            annual = cf.aggregate(all_yearly_fields, ncvar_identities=True, overlap=False)
            if len(annual) != 1:
                print(f"Warning: Got {len(annual)} fields after final aggregation")
            
            result = annual[0] if len(annual) == 1 else cf.FieldList(annual)
            
            yearly_file = output_dir / f"{source_prefix}_heaviside_all_{year:04d}.nc"
            print(f"Writing {yearly_file}")
            with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".{yearly_file.name}.") as directory:
                temporary_output = Path(directory) / yearly_file.name
                cf.write(result, str(temporary_output), compress=1, overwrite=False)
                temporary_output.replace(yearly_file)
            print(f"Successfully created {yearly_file}")
            
            # Remove constituent monthly files
            print(f"\nRemoving {len(monthly_files)} monthly constituent files...")
            for monthly_file in monthly_files:
                monthly_file.unlink()
                print(f"  Deleted {monthly_file.name}")
            print("Done!")
        else:
            print("Warning: No fields found in monthly files for final aggregation")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite_dir", type=Path, help="Suite directory, e.g. u-cv575")
    parser.add_argument("--year", type=int, required=True, help="Year to process, e.g. 1950")
    args = parser.parse_args()
    
    if not args.suite_dir.is_dir():
        parser.error(f"suite directory does not exist: {args.suite_dir}")
    if not 1 <= args.year <= 9999:
        parser.error("year must be between 1 and 9999")
    
    extract_heaviside_fields(args.suite_dir, args.year)


if __name__ == "__main__":
    main()
