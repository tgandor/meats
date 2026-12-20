import argparse
import os
import sys
from collections import defaultdict
from pathlib import Path

import pydicom
import tqdm
from pydicom.errors import InvalidDicomError

EPSILON = 1e-2
MAX_GROUPS = 5


def parse_args():
    parser = argparse.ArgumentParser(
        description="Skrypt do analizy i grupowania plików DICOM według serii."
    )
    parser.add_argument(
        "paths", nargs="+", help="Ścieżki do katalogów lub pojedynczych plików .dcm"
    )
    parser.add_argument(
        "--unique",
        "-u",
        action="store_true",
        help="Wyświetla SOPInstanceUID i ścieżki dla unikalnych plików",
    )
    parser.add_argument(
        "--no-repeats",
        "-nr",
        action="store_true",
        help="Nie wyświetla powtórzonych SOPInstanceUID w raporcie",
    )
    parser.add_argument(
        "--full-paths",
        "-fp",
        action="store_true",
        help="Wyświetla pełne ścieżki do plików zamiast skróconych",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Włącza tryb szczegółowy (debug) dla dodatkowych informacji",
    )
    return parser.parse_args()


def collect_dicom_files(paths):
    """Zbiera wszystkie ścieżki do plików z przekazanych argumentów."""
    files_to_process = []
    for path in paths:
        if os.path.isfile(path):
            files_to_process.append(path)
        elif os.path.isdir(path):
            for root, _, files in os.walk(path):
                for file in files:
                    files_to_process.append(os.path.join(root, file))
        else:
            print(f"[OSTRZEŻENIE] Ścieżka nie istnieje: {path}")
    return files_to_process


def get_transfer_syntax_info(ds):
    """Rozpoznaje Transfer Syntax UID i sprawdza, czy występuje kompresja."""
    ts_uid = getattr(ds.file_meta, "TransferSyntaxUID", None)
    if not ts_uid:
        return "Brak danych o Transfer Syntax"

    name = ts_uid.name
    is_compressed = ts_uid.is_compressed

    if is_compressed:
        return f"Kompresja: {name} (UID: {ts_uid})"
    else:
        return f"Brak kompresji: {name} (UID: {ts_uid})"


def analyze_dicoms(file_paths):
    """Wczytuje pliki DICOM i grupuje je według StudyInstanceUID i SeriesInstanceUID."""
    study_data = defaultdict(lambda: defaultdict(list))
    first_seen_sop_paths = {}
    repeated_sop_paths = []
    skipped_files = 0

    for file_path in tqdm.tqdm(file_paths, desc="Przetwarzanie plików DICOM"):
        try:
            # Wczytujemy nagłówek i tagi (stop_before_pixels=True przyspiesza działanie)
            ds = pydicom.dcmread(file_path, stop_before_pixels=True, force=False)

            study_uid = getattr(ds, "StudyInstanceUID", "Brak_StudyInstanceUID")
            series_uid = getattr(ds, "SeriesInstanceUID", "Brak_SeriesInstanceUID")
            study_data[study_uid][series_uid].append(ds)

            sop_instance_uid = getattr(ds, "SOPInstanceUID", None)
            if sop_instance_uid:
                first_seen_path = first_seen_sop_paths.setdefault(
                    sop_instance_uid, file_path
                )
                if first_seen_path != file_path:
                    repeated_sop_paths.append(
                        (sop_instance_uid, file_path, first_seen_path)
                    )

        except (InvalidDicomError, IsADirectoryError, PermissionError):
            skipped_files += 1
            continue
        except Exception as e:
            skipped_files += 1
            continue

    return study_data, skipped_files, repeated_sop_paths, first_seen_sop_paths


def _fmt(x, decimals=3):
    """Formatuje wartość do wyświetlenia w raporcie."""
    if isinstance(x, (list, tuple)):
        return ", ".join(f"{v:.{decimals}f}".rstrip("0").rstrip(".") for v in x)
    return f"{x:.{decimals}f}".rstrip("0").rstrip(".")


def _value_groups(values, epsilon=EPSILON):
    """Group values whose range stays within epsilon."""
    groups = []
    for value in sorted(values):
        for group in groups:
            if value - group["representative"] <= epsilon:
                group["values"].append(value)
                group["representative"] = sum(group["values"]) / len(group["values"])
                break
        else:
            groups.append({"representative": value, "values": [value]})
    return groups


def _format_group(group):
    return _fmt(group["representative"])


def _format_list(items, total, bracketed=False):
    rendered = ", ".join(items)
    if total > MAX_GROUPS:
        remaining = total - MAX_GROUPS
        truncated = f"... (+{remaining} grup)"
        rendered += f", [{truncated}]" if bracketed else f", {truncated}"
    return rendered


def analyze_values(values, epsilon=EPSILON):
    """Return a consistent value or stats and sequence for varying values."""
    values = [float(value) for value in values]
    if not values:
        return None

    minimum = min(values)
    maximum = max(values)
    if maximum - minimum <= epsilon:
        return {"consistent": True, "value": sum(values) / len(values)}

    groups = _value_groups(values, epsilon)
    frequency_groups = sorted(
        groups,
        key=lambda group: (-len(group["values"]), group["representative"]),
    )
    stats = []
    for group in frequency_groups[:MAX_GROUPS]:
        stats.append(f"{_format_group(group)} x {len(group['values'])}")

    sequence = []
    run_value = values[0]
    run_count = 1
    for value in values[1:]:
        if abs(value - run_value) <= epsilon:
            run_count += 1
        else:
            sequence.append(
                _fmt(run_value) if run_count == 1 else f"{_fmt(run_value)} x{run_count}"
            )
            run_value = value
            run_count = 1
    sequence.append(
        _fmt(run_value) if run_count == 1 else f"{_fmt(run_value)} x{run_count}"
    )

    return {
        "consistent": False,
        "minimum": minimum,
        "maximum": maximum,
        "stats": _format_list(stats, len(frequency_groups), bracketed=True),
        "sequence": _format_list(sequence, len(sequence)),
    }


def format_value_branch(label, values):
    """Format a report branch for a list of slice values."""
    analysis = analyze_values(values)
    if analysis is None:
        return [f"├── {label}: Brak"]
    if analysis["consistent"]:
        return [f"├── {label}: {_fmt(analysis['value'])} mm"]

    return [
        f"├── {label}:",
        f"│   ├── Wartości: {_fmt(analysis['minimum'])} ~ "
        f"{_fmt(analysis['maximum'])} mm; {analysis['stats']}",
        f"│   └── Ciąg [mm]: {analysis['sequence']}",
    ]


def _sort_datasets_by_z(datasets):
    """Sort datasets by Z, preserving original order for missing positions."""

    def z_key(dataset):
        ipp = getattr(dataset, "ImagePositionPatient", None)
        if ipp is not None and len(ipp) == 3:
            return (0, float(ipp[2]))
        return (1, 0)

    return sorted(datasets, key=z_key)


def calculate_ipps(ipp_list):
    """Oblicza Bounding Box (min/max X, Y, Z) z listy pozycji IPP."""
    if not ipp_list:
        return None

    xs = [ipp[0] for ipp in ipp_list]
    ys = [ipp[1] for ipp in ipp_list]
    zs = [ipp[2] for ipp in ipp_list]
    maxZ, minZ = max(zs), min(zs)
    unique_zs = sorted(set(zs))
    even_gaps = True

    if len(unique_zs) != len(zs):
        print("[OSTRZEŻENIE] Występują powtarzające się wartości Z w serii")
    for z1, z2, z3 in zip(unique_zs, unique_zs[1:], unique_zs[2:]):
        gap1 = z2 - z1
        gap2 = z3 - z2
        if abs(gap1 - gap2) > 1e-2:  # Tolerancja 0.01 mm
            if parse_args().verbose:
                print(
                    f"[OSTRZEŻENIE] Nierównomierne odstępy między plastrami w osi Z: "
                    f"{gap1:.3f} mm vs {gap2:.3f} mm"
                )
            even_gaps = False
    z_range = maxZ - minZ
    z_gap = z_range / (len(unique_zs) - 1) if len(unique_zs) > 1 else 0
    gaps = [z2 - z1 for z1, z2 in zip(unique_zs, unique_zs[1:])]
    return {
        "x": (
            _fmt(minX)
            if (minX := min(xs)) == (maxX := max(xs))
            else f"{_fmt(minX)} ~ {_fmt(maxX)} ({_fmt(maxX-minX)} mm)"
        ),
        "y": (
            _fmt(minY)
            if (minY := min(ys)) == (maxY := max(ys))
            else f"{_fmt(minY)} ~ {_fmt(maxY)} ({_fmt(maxY-minY)} mm)"
        ),
        "z": (
            _fmt(minZ)
            if minZ == maxZ
            else f"{_fmt(minZ)} ~ {_fmt(maxZ)} ({_fmt(z_range)} mm, gap: {_fmt(z_gap)} mm)"
        ),
        "even_gaps": even_gaps,
        "gaps": gaps,
    }


def _shorten_path(dataset: pydicom.Dataset, full_paths=False):
    """Skraca ścieżkę do pliku, jeśli jest zbyt długa."""
    if full_paths:
        return dataset.filename
    name = dataset.filename
    study_uid = getattr(dataset, "StudyInstanceUID", None)
    if study_uid and study_uid in name:
        name = name.replace(study_uid, "<study>")
    series_uid = getattr(dataset, "SeriesInstanceUID", None)
    if series_uid and series_uid in name:
        name = name.replace(series_uid, "<ser>")
    return name


def _dt(datestr: str):
    """Konwertuje datę DICOM (YYYYMMDD) na format YYYY-MM-DD."""
    if len(datestr) != 8:
        return datestr
    return f"{datestr[:4]}-{datestr[4:6]}-{datestr[6:]}"


def _ts(timestr: str, decimals=1):
    """Konwertuje czas DICOM (HHMMSS.FFFFFF) na format HH:MM:SS.FFFFFF."""
    if len(timestr) < 6:
        return timestr
    hours = timestr[:2]
    minutes = timestr[2:4]
    seconds = timestr[4:6]
    fractional = timestr[6:] if len(timestr) > 6 else ""
    if fractional and len(fractional) > 1:
        fractional = f".{fractional[1:decimals+1]}"
    return f"{hours}:{minutes}:{seconds}{fractional}"


def format_acquisition_time(datasets):
    """Zwraca pojedynczy czas akwizycji albo zakres czasów w serii."""
    acquisition_dates_times = []
    for ds in datasets:
        acquisition_time = getattr(ds, "AcquisitionTime", None)
        acquisition_date = getattr(ds, "AcquisitionDate", None)
        if acquisition_time not in (None, "") and acquisition_date not in (None, ""):
            acquisition_dates_times.append((acquisition_date, acquisition_time))

    if not acquisition_dates_times:
        return "Brak"

    unique_times = sorted(set(acquisition_dates_times))
    if len(unique_times) == 1:
        return f"{_dt(unique_times[0][0])} {_ts(unique_times[0][1], 1)}"
    if unique_times[0][0] == unique_times[-1][0]:
        return f"{_dt(unique_times[0][0])} {_ts(unique_times[0][1], 1)} ~ {_ts(unique_times[-1][1], 1)}"
    return f"{_dt(unique_times[0][0])} {_ts(unique_times[0][1], 1)} ~ {_dt(unique_times[-1][0])} {_ts(unique_times[-1][1], 1)}"


def print_report(study_data, skipped_files, repeated_sop_paths, full_paths=False):
    """Wyświetla sformatowane podsumowanie w konsoli."""
    total_studies = len(study_data)
    total_series = sum(len(series) for series in study_data.values())
    grand_total_mb = 0
    extra_data = {
        "uneven_gaps_series": [],
        "missing_pixel_spacing": [],
        "missing_ipp": [],
    }
    print("=" * 80)
    print(f" PODSUMOWANIE ANALIZY DICOM")
    print(f" Znaleziono badań: {total_studies}")
    print(f" Znaleziono unikalnych serii: {total_series}")
    print(f" Pominięto plików (nie-DICOM lub błędy): {skipped_files}")
    print(f" Powtórzone SOPInstanceUID: {len(repeated_sop_paths)}")
    print("=" * 80)

    global_series_idx = 0
    for study_idx, (study_uid, series_data) in enumerate(study_data.items(), 1):
        study_sample = next(iter(series_data.values()))[0]
        patient_id = getattr(study_sample, "PatientID", "N/A")
        patient_name = getattr(study_sample, "PatientName", "N/A")
        patient_birth_date = getattr(study_sample, "PatientBirthDate", "N/A")
        patient_sex = getattr(study_sample, "PatientSex", "N/A")
        patient_age = getattr(study_sample, "PatientAge", "N/A")
        study_date = getattr(study_sample, "StudyDate", "N/A")
        study_description = getattr(study_sample, "StudyDescription", "N/A")

        print(f"\n[BADANIE {study_idx}/{total_studies}] UID: {study_uid}")
        print(
            f"  Opis badania: {study_description} | Data: {_dt(study_date)}\n"
            f"  ID Pacjenta: {patient_id} | Imię i nazwisko: {patient_name}\n"
            f"  Płeć: {patient_sex} | Data urodzenia: {patient_birth_date} | Wiek: {patient_age}\n"
        )
        total_study_mb = 0

        for series_idx, (series_uid, datasets) in enumerate(series_data.items(), 1):
            global_series_idx += 1
            # Metadane reprezentatywne dla serii
            sample: pydicom.Dataset = min(
                datasets, key=lambda x: (getattr(x, "InstanceNumber", 0), x.filename)
            )
            modality = getattr(sample, "Modality", "N/A")
            series_description = getattr(sample, "SeriesDescription", "N/A")
            series_number = getattr(sample, "SeriesNumber", "N/A")

            # --- Transfer Syntax ---
            ts_info = get_transfer_syntax_info(sample)

            # --- Pixel Spacing ---
            pixel_spacing = getattr(sample, "PixelSpacing", None)
            if pixel_spacing:
                spacing_str = f"Row: {_fmt(pixel_spacing[0])} mm, Col: {_fmt(pixel_spacing[1])} mm"
            else:
                spacing_str = "Brak (PixelSpacing nieobecne)"

            z_sorted_datasets = _sort_datasets_by_z(datasets)
            thickness_values = [
                float(getattr(ds, "SliceThickness"))
                for ds in z_sorted_datasets
                if getattr(ds, "SliceThickness", None) is not None
            ]
            spacing_values = [
                float(getattr(ds, "SpacingBetweenSlices"))
                for ds in z_sorted_datasets
                if getattr(ds, "SpacingBetweenSlices", None) is not None
            ]

            # --- Rozmiar Rastrowy (Rozdzielczość) ---
            rows = getattr(sample, "Rows", "N/A")
            cols = getattr(sample, "Columns", "N/A")
            num_frames = len(datasets)
            total_mb = sum(os.path.getsize(ds.filename) for ds in datasets) / 2**20
            total_study_mb += total_mb
            raster_size_str = (
                f"{cols} x {rows} px (Liczba plików/plastrów: {num_frames})"
            )
            disk_size_str = f"{_fmt(total_mb, 2)} MB, Średni rozmiar pliku: {_fmt(total_mb*1024/num_frames, 1)} KB"

            # --- Rozmiar Fizyczny & Bounding Box Image Position Patient (IPP) ---
            ipp_list = []
            for ds in datasets:
                ipp = getattr(ds, "ImagePositionPatient", None)
                if ipp is not None and len(ipp) == 3:
                    ipp_list.append([float(x) for x in ipp])

            bbox = calculate_ipps(ipp_list)
            gap_values = bbox["gaps"] if bbox else []

            # Obliczanie fizycznych wymiarów pojedynczej macierzy (2D)
            if pixel_spacing and rows != "N/A" and cols != "N/A":
                phys_width = float(cols) * float(pixel_spacing[1])
                phys_height = float(rows) * float(pixel_spacing[0])
                phys_size_2d_str = (
                    f"{_fmt(phys_width)} mm x {_fmt(phys_height)} mm "
                    "(pojedynczy plaster)"
                )
            else:
                phys_size_2d_str = "Nie można obliczyć"
            # fmt: off
            print(
                f"\n[SERIA {series_idx}/{len(series_data)} "
                f"({global_series_idx}/{total_series})] UID: {series_uid}"
            )
            print(f"  ├── Liczba plików w serii : {len(datasets)}")
            print(f"  ├── Np. {_shorten_path(datasets[0], full_paths)}")
            print(f"  ├── Modality / Opis Serii : {modality} | Seria #{series_number}: {series_description}")
            print(f"  ├── Czas akwizycji        : {format_acquisition_time(datasets)}")
            print(f"  ├── Transfer Syntax       : {ts_info}")
            print(f"  ├── Pixel Spacing         : {spacing_str}")
            for line in format_value_branch("Thickness", thickness_values):
                print(f"  {line}")
            for line in format_value_branch("Slice Spacing", spacing_values):
                print(f"  {line}")
            for line in format_value_branch("Odstępy", gap_values):
                print(f"  {line}")
            print(f"  ├── Rozmiar Rastrowy      : {raster_size_str}")
            print(f"  ├── Rozmiar Fizyczny (2D) : {phys_size_2d_str}")
            print(f"  ├── Rozmiar na dysku      : {disk_size_str}")

            if bbox:
                print(f"  └── Bounding Box (IPP)    : X: {bbox['x']}, Y: {bbox['y']}, Z: {bbox['z']}")
                if not bbox["even_gaps"]:
                    extra_data["uneven_gaps_series"].append(Path(sample.filename).parent)
                    print(f"  └── [OSTRZEŻENIE] Nierównomierne odstępy między plastrami w osi Z")
            else:
                extra_data["missing_ipp"].append(Path(sample.filename).parent)
                print(f"  └── Bounding Box (IPP)    : Brak tagów ImagePositionPatient w serii")
            # fmt: on

        grand_total_mb += total_study_mb
        print(f"\nŁączny rozmiar badania na dysku: {_fmt(total_study_mb, 2)} MB")
        print("\n" + "=" * 80)

    print(f"\nŁączny rozmiar wszystkich badań na dysku: {_fmt(grand_total_mb, 2)} MB")

    if repeated_sop_paths:
        print("\nPOWTÓRZONE SOPInstanceUID (bieżąca ścieżka -> pierwsza ścieżka):")
        for sop_instance_uid, current_path, first_seen_path in repeated_sop_paths:
            print(f"  {sop_instance_uid}:\n    {current_path} -> {first_seen_path}")

    return extra_data


def main():
    args = parse_args()
    files = collect_dicom_files(args.paths)

    if not files:
        print("Nie znaleziono żadnych plików do przetworzenia.")
        sys.exit(1)

    print(f"Skanowanie {len(files)} plików...")
    study_data, skipped_files, repeated_sop_paths, first_seen_sop_paths = (
        analyze_dicoms(files)
    )

    if not study_data:
        print("Nie udało się odczytać prawidłowych plików DICOM.")
        sys.exit(1)

    extra_data = print_report(
        study_data,
        skipped_files,
        [] if args.no_repeats else repeated_sop_paths,
        args.full_paths,
    )

    if extra_data["uneven_gaps_series"]:
        print("\nSERIE Z NIERÓWNOMIERNIE ROZMIESZCZONYMI PLASTRAMI W OSI Z:")
        for series_uid in extra_data["uneven_gaps_series"]:
            print(f"  {series_uid}")

    if extra_data["missing_pixel_spacing"]:
        print("\nSERIE Z BRAKIEM TAGÓW PIXEL SPACING:")
        for series_uid in extra_data["missing_pixel_spacing"]:
            print(f"  {series_uid}")

    if extra_data["missing_ipp"]:
        print("\nSERIE Z BRAKIEM TAGÓW IMAGE POSITION PATIENT (IPP):")
        for series_uid in extra_data["missing_ipp"]:
            print(f"  {series_uid}")

    if args.unique:
        repeated_sop_uids = {x[0] for x in repeated_sop_paths}
        unique_sop_uids = set(first_seen_sop_paths) - repeated_sop_uids
        if not unique_sop_uids:
            print("Brak unikalnych SOPInstanceUID.")
            return
        print(f"\nUNIKALNE SOPInstanceUID i ich ścieżki ({len(unique_sop_uids)}):")
        for i, sop_instance_uid in enumerate(unique_sop_uids, 1):
            path = first_seen_sop_paths[sop_instance_uid]
            print(f"{i}  {sop_instance_uid} -> {path}")


if __name__ == "__main__":
    main()
