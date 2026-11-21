#!/usr/bin/env python3
"""Create a movie from DICOM images, in the order supplied on the command line."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterator

try:
    import cv2
    import numpy as np
    import pydicom
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "This script requires pydicom, numpy, and opencv-python; "
        "install them with `poetry install --with heavy`."
    ) from exc


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs",
        nargs="+",
        type=Path,
        help="DICOM files or directories containing .dcm files",
    )
    parser.add_argument("-o", "--output", type=Path, default=Path("dicoms.mp4"))
    parser.add_argument("--fps", type=float, default=10, help="Movie frame rate")
    parser.add_argument(
        "--window-center",
        type=float,
        default=40,
        help="CT window center in HU (default: brain window, 40)",
    )
    parser.add_argument(
        "--window-width",
        type=float,
        default=80,
        help="CT window width in HU (default: brain window, 80)",
    )
    args = parser.parse_args()
    if args.fps <= 0:
        parser.error("--fps must be greater than zero")
    if args.window_width <= 1:
        parser.error("--window-width must be greater than one")
    return args


def collect_files(inputs: list[Path]) -> list[Path]:
    """Expand directories in place, retaining input order and sorting each directory."""
    files = []
    for path in inputs:
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files.extend(
                sorted(
                    child
                    for child in path.iterdir()
                    if child.is_file() and child.suffix.lower() == ".dcm"
                )
            )
        else:
            raise FileNotFoundError(f"Input does not exist: {path}")
    if not files:
        raise ValueError("No DICOM files found in the supplied inputs")
    return files


def dicom_frames(path: Path) -> Iterator[tuple[np.ndarray, pydicom.Dataset]]:
    dataset = pydicom.dcmread(path)
    pixels = dataset.pixel_array
    samples_per_pixel = int(getattr(dataset, "SamplesPerPixel", 1))

    if samples_per_pixel > 1:
        frames = pixels if pixels.ndim == 4 else pixels[np.newaxis, ...]
    else:
        frames = pixels if pixels.ndim == 3 else pixels[np.newaxis, ...]

    for frame in frames:
        yield frame, dataset


def render_frame(
    pixels: np.ndarray,
    dataset: pydicom.Dataset,
    window_center: float,
    window_width: float,
) -> np.ndarray:
    """Convert DICOM grayscale/RGB pixels to an 8-bit OpenCV BGR frame."""
    if pixels.ndim == 3:
        if pixels.shape[2] != 3:
            raise ValueError(f"Unsupported color image shape: {pixels.shape}")
        if pixels.dtype != np.uint8:
            max_value = float(np.iinfo(pixels.dtype).max)
            pixels = np.clip(pixels.astype(np.float32) * (255.0 / max_value), 0, 255)
        return cv2.cvtColor(pixels.astype(np.uint8), cv2.COLOR_RGB2BGR)

    if pixels.ndim != 2:
        raise ValueError(f"Unsupported grayscale image shape: {pixels.shape}")

    if pixels.dtype == np.uint8:
        return cv2.cvtColor(pixels, cv2.COLOR_GRAY2BGR)

    values = pixels.astype(np.float32)
    if (
        str(getattr(dataset, "Modality", "")).upper() == "CT"
        and int(getattr(dataset, "BitsStored", pixels.dtype.itemsize * 8)) > 8
    ):
        values = values * float(getattr(dataset, "RescaleSlope", 1))
        values += float(getattr(dataset, "RescaleIntercept", 0))
        lower = window_center - 0.5 - (window_width - 1) / 2
        upper = window_center - 0.5 + (window_width - 1) / 2
        values = (values - lower) / (upper - lower)
    else:
        bits_stored = int(
            getattr(dataset, "BitsStored", pixels.dtype.itemsize * 8)
        )
        if int(getattr(dataset, "PixelRepresentation", 0)):
            minimum = -(2 ** (bits_stored - 1))
            maximum = 2 ** (bits_stored - 1) - 1
        else:
            minimum = 0
            maximum = 2**bits_stored - 1
        values = (values - minimum) / (maximum - minimum)

    grayscale = np.clip(values * 255, 0, 255).astype(np.uint8)
    if str(getattr(dataset, "PhotometricInterpretation", "")) == "MONOCHROME1":
        grayscale = 255 - grayscale
    return cv2.cvtColor(grayscale, cv2.COLOR_GRAY2BGR)


def main() -> None:
    args = parse_args()
    files = collect_files(args.inputs)
    writer = None
    frame_size = None

    try:
        for path in files:
            print(f"Reading {path}")
            for pixels, dataset in dicom_frames(path):
                frame = render_frame(
                    pixels, dataset, args.window_center, args.window_width
                )
                height, width = frame.shape[:2]
                if frame_size is None:
                    frame_size = (width, height)
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    writer = cv2.VideoWriter(
                        str(args.output),
                        cv2.VideoWriter_fourcc(*"mp4v"),
                        args.fps,
                        frame_size,
                    )
                    if not writer.isOpened():
                        raise RuntimeError(f"Could not open video output: {args.output}")
                elif frame_size != (width, height):
                    raise ValueError(
                        f"Frame in {path} is {width}x{height}; "
                        f"expected {frame_size[0]}x{frame_size[1]}"
                    )
                writer.write(frame)
    finally:
        if writer is not None:
            writer.release()

    if writer is None:
        raise ValueError("No pixel frames found in the supplied DICOM files")
    print(f"Wrote {args.output} ({len(files)} DICOM file(s))")


if __name__ == "__main__":
    main()