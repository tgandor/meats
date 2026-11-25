#!/usr/bin/env python3
"""
Rozwiązywanie konfliktów UU dla plików *.png (w tym Git LFS) z podglądem w OpenCV.
Klawisze:
  1      -> wybierz BASE (:1:), zapisz do pliku docelowego i wykonaj `git add`
  2      -> wybierz OURS (:2:), zapisz do pliku docelowego i wykonaj `git add`
  3      -> wybierz THEIRS (:3:), zapisz do pliku docelowego i wykonaj `git add`
  SPACJA -> pomiń (zostaw plik w konflikcie bez `git add`)
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2


def get_uu_png_conflicts() -> list[str]:
    """Zwraca listę ścieżek plików *.png ze statusem konfliktu UU w `git status --porcelain`."""
    res = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z"],
        capture_output=True,
        text=False,
        check=True,
    )
    # Format -z rozdziela wpisy bajtem NUL (\x00).
    # Dla standardowych wpisów (bez rename/copy): "XY PATH\0"
    entries = res.stdout.split(b"\x00")
    conflicts: list[str] = []

    i = 0
    while i < len(entries):
        raw = entries[i]
        i += 1
        if not raw or len(raw) < 4:
            continue

        xy = raw[:2].decode("utf-8", errors="replace")
        # Separator po XY to spacja (b' ')
        path_str = raw[3:].decode("utf-8", errors="replace")

        # Jeśli wpis miał R lub C (nie dotyczy UU, ale bezpiecznie obsługujemy drugi wpis)
        if xy[0] in ("R", "C") and i < len(entries):
            i += 1
            continue

        if xy == "UU" and path_str.lower().endswith(".png"):
            conflicts.append(path_str)

    return conflicts


def materialize_stage_to_file(stage: int, repo_path: str, dest_file: Path) -> bool:
    """
    Wyciąga etap (:1:, :2:, :3:) z indeksu Gita, przepuszcza przez `git lfs smudge`
    (jeśli LFS jest skonfigurowane) i zapisuje do `dest_file`.
    """
    git_show = subprocess.Popen(
        ["git", "show", f":{stage}:{repo_path}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert git_show.stdout is not None

    if shutil.which("git-lfs"):
        smudge = subprocess.Popen(
            ["git", "lfs", "smudge"],
            stdin=git_show.stdout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        git_show.stdout.close()
        out_bytes, smudge_err = smudge.communicate()
        _, show_err = git_show.communicate()

        if git_show.returncode != 0:
            print(
                f"  [!] Błąd `git show :{stage}:{repo_path}`: "
                f"{show_err.decode('utf-8', errors='replace').strip()}",
                file=sys.stderr,
            )
            return False

        if smudge.returncode != 0:
            print(
                f"  [!] Błąd `git lfs smudge` dla stage {stage} ({repo_path}): "
                f"{smudge_err.decode('utf-8', errors='replace').strip()}",
                file=sys.stderr,
            )
            return False
    else:
        out_bytes, show_err = git_show.communicate()
        if git_show.returncode != 0:
            print(
                f"  [!] Błąd `git show :{stage}:{repo_path}`: "
                f"{show_err.decode('utf-8', errors='replace').strip()}",
                file=sys.stderr,
            )
            return False

    dest_file.write_bytes(out_bytes)
    return True


def show_three_versions(
    repo_path: str,
    base_path: Path,
    ours_path: Path,
    theirs_path: Path,
) -> str:
    """
    Otwiera 3 okna cv2.imshow i czeka na klawisz:
    '1' -> 'base'
    '2' -> 'ours'
    '3' -> 'theirs'
    ' ' (spacja) -> 'skip'
    """
    imgs = {
        "base": cv2.imread(str(base_path), cv2.IMREAD_UNCHANGED),
        "ours": cv2.imread(str(ours_path), cv2.IMREAD_UNCHANGED),
        "theirs": cv2.imread(str(theirs_path), cv2.IMREAD_UNCHANGED),
    }

    for label, img in imgs.items():
        if img is None:
            print(
                f"  [!] Nie udało się wczytać obrazu '{label}' z {base_path if label=='base' else ours_path if label=='ours' else theirs_path}. "
                f"(Sprawdź, czy plik jest poprawnym PNG / czy obiekt LFS został pobrany)."
            )

    win_base = f"[1] BASE - {repo_path}"
    win_ours = f"[2] OURS - {repo_path}"
    win_theirs = f"[3] THEIRS - {repo_path}"

    choices = {
        win_base: "base",
        win_ours: "ours",
        win_theirs: "theirs",
    }
    positions = [
        (win_base, imgs["base"]),
        (win_ours, imgs["ours"]),
        (win_theirs, imgs["theirs"]),
    ]

    selected: list[str] = []

    def select_on_click(event: int, _x: int, _y: int, _flags: int, choice: str) -> None:
        del _x, _y, _flags
        if event == cv2.EVENT_LBUTTONDOWN:
            selected.append(choice)

    opened_any = False
    for win_name, img in positions:
        if img is not None:
            cv2.namedWindow(win_name, cv2.WINDOW_NORMAL)
            # cv2.resizeWindow(win_name, 420, 420)
            cv2.setMouseCallback(win_name, select_on_click, choices[win_name])
            cv2.imshow(win_name, img)
            opened_any = True

    if not opened_any:
        # Awaryjnie utwórz małe okno informacyjne, aby cv2.waitKey działało
        info_win = f"Brak podglądu PNG - {repo_path}"
        cv2.namedWindow(info_win, cv2.WINDOW_NORMAL)
        cv2.setMouseCallback(info_win, select_on_click, "skip")
        cv2.imshow(
            info_win,
            255
            * (
                cv2.imread.__module__ is not None
                and __import__("numpy").zeros((120, 480, 3), dtype="uint8")
            ),
        )

    print(
        f"\nPlik: {repo_path}\n"
        "  [1] -> BASE   (nadpisz + git add)\n"
        "  [2] -> OURS   (nadpisz + git add)\n"
        "  [3] -> THEIRS (nadpisz + git add)\n"
        "  [SPACJA] -> pomiń (zostaw w konflikcie)\n"
        "  Kliknij podgląd, aby wybrać tę wersję."
    )

    try:
        while True:
            key = cv2.waitKey(50) & 0xFF
            if selected:
                return selected[0]
            if key == ord("1"):
                return "base"
            if key == ord("2"):
                return "ours"
            if key == ord("3"):
                return "theirs"
            if key == ord(" "):
                return "skip"
            if key in (27, ord("q")):  # ESC
                print("Przerwano przez użytkownika (ESC).")
                sys.exit(1)
    finally:
        cv2.destroyAllWindows()
        cv2.waitKey(1)


def main() -> int:
    # Sprawdź, czy jesteśmy w repozytorium Git
    check_repo = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
    )
    if check_repo.returncode != 0:
        print("Błąd: bieżący katalog nie jest repozytorium Git.", file=sys.stderr)
        return 1

    repo_root = Path(check_repo.stdout.strip())
    conflicts = get_uu_png_conflicts()

    if not conflicts:
        print("Brak plików *.png ze statusem konfliktu UU.")
        return 0

    print(f"Znaleziono {len(conflicts)} konflikt(ów) UU dla *.png:")
    for c in conflicts:
        print(f"  - {c}")

    tmp_dir = Path(tempfile.mkdtemp(prefix="git_lfs_png_conflicts_"))
    print(f"\nPliki tymczasowe zapisywane w: {tmp_dir}")

    try:
        for rel_path in conflicts:
            digest = hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:8]
            safe_stem = Path(rel_path).stem.replace("/", "_")

            base_tmp = tmp_dir / f"{safe_stem}_{digest}_1_base.png"
            ours_tmp = tmp_dir / f"{safe_stem}_{digest}_2_ours.png"
            theirs_tmp = tmp_dir / f"{safe_stem}_{digest}_3_theirs.png"

            ok1 = materialize_stage_to_file(1, rel_path, base_tmp)
            ok2 = materialize_stage_to_file(2, rel_path, ours_tmp)
            ok3 = materialize_stage_to_file(3, rel_path, theirs_tmp)

            if not (ok1 and ok2 and ok3):
                print(
                    f"  [!] Pomijam {rel_path} z powodu błędu podczas pobierania etapów."
                )
                continue

            choice = show_three_versions(rel_path, base_tmp, ours_tmp, theirs_tmp)

            if choice == "skip":
                print(f"  -> Pominięto: {rel_path} (pozostaje w konflikcie).")
                continue

            chosen_src = {
                "base": base_tmp,
                "ours": ours_tmp,
                "theirs": theirs_tmp,
            }[choice]

            target_file = repo_root / rel_path
            target_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(chosen_src, target_file)

            subprocess.run(["git", "add", "--", rel_path], cwd=repo_root, check=True)
            print(
                f"  -> Zastosowano '{choice.upper()}' i wykonano `git add`: {rel_path}"
            )
    finally:
        # Jeśli chcesz zachować pliki w /tmp do ręcznej inspekcji po zakończeniu, usuń poniższą linię:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    print("\nGotowe.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
