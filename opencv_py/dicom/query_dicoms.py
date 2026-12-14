#!/usr/bin/env python3

import argparse
import os
from collections import Counter
from pathlib import Path

import pydicom


def parse_arguments():
    parser = argparse.ArgumentParser(description="Query DICOM files in a directory.")
    parser.add_argument("query", type=str, help="tag or keyword to query DICOM files.")
    parser.add_argument(
        "directory",
        type=str,
        help="Path to the directory containing DICOM files.",
        default=os.getcwd(),
        nargs="?",
    )
    parser.add_argument(
        "--output", "-o", type=str, help="Output file to save query results."
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable verbose output."
    )
    return parser.parse_args()


def main():
    args = parse_arguments()
    directory = args.directory
    query = args.query
    output_file = args.output
    verbose = args.verbose

    if not os.path.isdir(directory):
        print(f"Error: The specified directory '{directory}' does not exist.")
        return

    dicom_files = [f for f in Path(directory).rglob("*.dcm")]

    if not dicom_files:
        print(f"No DICOM files found in the directory '{directory}'.")
        return

    print(f"Found {len(dicom_files)} DICOM files in '{directory}':")
    stats = Counter()

    for dicom_file in sorted(dicom_files):
        try:
            ds = pydicom.dcmread(dicom_file, stop_before_pixels=True)
            if query in ds:
                if verbose:
                    print(f"Match found in file: {dicom_file}")
                    print(ds[query])
                element = ds[query]
                value = element.value
                if element.VM > 1:
                    value = tuple(value)
                stats[value] += 1
            else:
                if verbose:
                    print(f"No match for '{query}' in file: {dicom_file}")
                stats["No Match"] += 1
        except Exception as e:
            print(f"Error reading DICOM file '{dicom_file}': {e}")

    print(f"Query results for '{query}':")
    for tag, count in stats.items():
        print(f"  {tag}: {count}")
    if not stats:
        print("No matches found.")


if __name__ == "__main__":
    main()
