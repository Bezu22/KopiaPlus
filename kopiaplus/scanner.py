"""Silnik skanowania katalogów i planowania operacji (dry-run)."""

from __future__ import annotations

import fnmatch
import os
import threading
import time
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

from kopiaplus.models import (
    ConflictMode,
    FileAction,
    FilePlanItem,
    ScanError,
    ScanSummary,
)
from kopiaplus.utils import (
    DEFAULT_SYSTEM_EXCLUDES,
    TEMP_SUFFIX,
    compute_sha256,
    get_free_space_bytes,
    to_fs_path,
)

ScanProgressCallback = Callable[[int, str], None]


def build_exclude_patterns(
    ignore_system_files: bool = True,
    custom_excludes: Optional[Sequence[str]] = None,
) -> List[str]:
    """Buduje listę wzorców plików i folderów pomijanych podczas skanowania."""
    patterns: List[str] = [f"*{TEMP_SUFFIX}", ".kopiaplus_marker.json"]
    if ignore_system_files:
        for pat in DEFAULT_SYSTEM_EXCLUDES:
            if pat not in patterns:
                patterns.append(pat)
    if custom_excludes:
        for pat in custom_excludes:
            cleaned = pat.strip()
            if cleaned and cleaned not in patterns:
                patterns.append(cleaned)
    return patterns


def is_excluded(name: str, rel_posix: str, patterns: Iterable[str]) -> bool:
    """Sprawdza, czy nazwa pliku/folderu lub ścieżka względna pasuje do wzorców wykluczeń."""
    name_low = name.lower()
    rel_low = rel_posix.lower()
    for pat in patterns:
        pat_low = pat.lower()
        if fnmatch.fnmatch(name_low, pat_low) or fnmatch.fnmatch(rel_low, pat_low):
            return True
    return False


def _describe_existing_diff(
    src_size: int,
    src_mtime: float,
    dst_size: int,
    dst_mtime: float,
    time_tolerance_sec: float,
) -> str:
    """Tworzy krótki, zrozumiały opis różnicy między plikiem źródłowym a docelowym."""
    diff_time = src_mtime - dst_mtime
    size_differs = src_size != dst_size

    if diff_time > time_tolerance_sec and size_differs:
        return "Źródło jest nowsze i ma inny rozmiar"
    if diff_time > time_tolerance_sec:
        return "Źródło jest nowsze"
    if diff_time < -time_tolerance_sec and size_differs:
        return "Plik w kopii jest nowszy i ma inny rozmiar"
    if diff_time < -time_tolerance_sec:
        return "Plik w kopii jest nowszy"
    if size_differs:
        return "Inny rozmiar pliku"
    return "Taka sama data i rozmiar"


def decide_file_action(
    mode: ConflictMode,
    src_path: Path,
    dst_path: Path,
    src_size: int,
    src_mtime: float,
    dst_exists: bool,
    dst_size: Optional[int],
    dst_mtime: Optional[float],
    time_tolerance_sec: float = 2.0,
    compare_hash_on_same_meta: bool = False,
) -> Tuple[FileAction, str]:
    """Wyznacza planowaną akcję i czytelny powód dla pojedynczego pliku."""
    if not dst_exists:
        return FileAction.COPY_NEW, "Pliku jeszcze nie ma w kopii"

    assert dst_size is not None and dst_mtime is not None

    if mode == ConflictMode.SKIP_EXISTING:
        return FileAction.SKIP, "Plik już istnieje (tryb: Tylko nowe)"

    if mode == ConflictMode.OVERWRITE_ALL:
        return FileAction.UPDATE_OVERWRITE, "Zastąpienie (tryb: Zastąp wszystkie)"

    if mode == ConflictMode.ASK_USER:
        reason = _describe_existing_diff(
            src_size, src_mtime, dst_size, dst_mtime, time_tolerance_sec
        )
        return FileAction.ASK, f"Plik już istnieje ({reason})"

    # Domyślny tryb: ConflictMode.UPDATE_NEWER
    size_differs = src_size != dst_size
    source_is_newer = (src_mtime - dst_mtime) > time_tolerance_sec

    if size_differs and source_is_newer:
        return FileAction.UPDATE_OVERWRITE, "Nowsza wersja i inny rozmiar"
    if source_is_newer:
        return FileAction.UPDATE_OVERWRITE, "Plik źródłowy jest nowszy"
    if size_differs:
        return FileAction.UPDATE_OVERWRITE, "Zmienił się rozmiar pliku"

    if compare_hash_on_same_meta:
        try:
            if compute_sha256(src_path) != compute_sha256(dst_path):
                return (
                    FileAction.UPDATE_OVERWRITE,
                    "Inna zawartość pliku (suma SHA-256)",
                )
        except OSError:
            # Jeśli nie udało się porównać hasha przy skanowaniu, skopiuj podczas właściwej fazy
            # lub zgłoś błąd podczas kopiowania.
            return FileAction.UPDATE_OVERWRITE, "Nie udało się zweryfikować sumy SHA-256"

    return FileAction.SKIP, "Plik jest już aktualny"


def scan_folders(
    source_dir: Path,
    dest_dir: Path,
    mode: ConflictMode,
    ignore_system_files: bool = True,
    custom_excludes: Optional[Sequence[str]] = None,
    time_tolerance_sec: float = 2.0,
    compare_hash_on_same_meta: bool = False,
    cancel_event: Optional[threading.Event] = None,
    on_progress: Optional[ScanProgressCallback] = None,
) -> ScanSummary:
    """Skanuje rekurencyjnie folder źródłowy i tworzy plan kopiowania (dry-run)."""
    start_ts = time.monotonic()
    src_root = Path(source_dir)
    dst_root = Path(dest_dir)
    patterns = build_exclude_patterns(ignore_system_files, custom_excludes)

    summary = ScanSummary(
        source_dir=src_root,
        dest_dir=dst_root,
        mode=mode,
        dest_free_bytes=get_free_space_bytes(dst_root),
    )

    def handle_walk_error(err: OSError) -> None:
        err_path = Path(err.filename) if err.filename else src_root
        summary.errors.append(
            ScanError(
                path=err_path,
                message=f"Brak dostępu do folderu: {err.strerror or str(err)}",
            )
        )

    last_report = 0.0

    for current_dir, dirnames, filenames in os.walk(
        str(src_root), topdown=True, onerror=handle_walk_error
    ):
        if cancel_event is not None and cancel_event.is_set():
            break

        current_path = Path(current_dir)
        rel_dir = current_path.relative_to(src_root)

        # Odfiltruj wykluczone podkatalogi w miejscu, żeby os.walk do nich nie wchodził
        kept_dirs: List[str] = []
        for dirname in dirnames:
            rel_sub = (rel_dir / dirname).as_posix() if str(rel_dir) != "." else dirname
            if is_excluded(dirname, rel_sub, patterns):
                summary.ignored_count += 1
            else:
                kept_dirs.append(dirname)
        dirnames[:] = sorted(kept_dirs, key=str.lower)

        for filename in sorted(filenames, key=str.lower):
            if cancel_event is not None and cancel_event.is_set():
                break

            rel_path = rel_dir / filename if str(rel_dir) != "." else Path(filename)
            rel_posix = rel_path.as_posix()

            if is_excluded(filename, rel_posix, patterns):
                summary.ignored_count += 1
                continue

            src_file = current_path / filename
            dst_file = dst_root / rel_path

            try:
                src_stat = os.stat(to_fs_path(src_file))
            except OSError as exc:
                summary.errors.append(
                    ScanError(
                        path=src_file,
                        message=f"Nie można odczytać pliku: {exc.strerror or str(exc)}",
                    )
                )
                continue

            dst_exists = False
            dst_size: Optional[int] = None
            dst_mtime: Optional[float] = None
            dst_fs = to_fs_path(dst_file)
            try:
                if os.path.exists(dst_fs):
                    if os.path.isdir(dst_fs):
                        summary.errors.append(
                            ScanError(
                                path=dst_file,
                                message=(
                                    "W folderze docelowym istnieje katalog o tej samej nazwie co plik."
                                ),
                            )
                        )
                        continue
                    dst_stat = os.stat(dst_fs)
                    dst_exists = True
                    dst_size = dst_stat.st_size
                    dst_mtime = dst_stat.st_mtime
            except OSError as exc:
                summary.errors.append(
                    ScanError(
                        path=dst_file,
                        message=f"Nie można sprawdzić pliku docelowego: {exc.strerror or str(exc)}",
                    )
                )
                continue

            action, reason = decide_file_action(
                mode=mode,
                src_path=src_file,
                dst_path=dst_file,
                src_size=src_stat.st_size,
                src_mtime=src_stat.st_mtime,
                dst_exists=dst_exists,
                dst_size=dst_size,
                dst_mtime=dst_mtime,
                time_tolerance_sec=time_tolerance_sec,
                compare_hash_on_same_meta=compare_hash_on_same_meta,
            )

            item = FilePlanItem(
                relative_path=rel_path,
                source_path=src_file,
                dest_path=dst_file,
                source_size=src_stat.st_size,
                source_mtime=src_stat.st_mtime,
                dest_exists=dst_exists,
                dest_size=dst_size,
                dest_mtime=dst_mtime,
                action=action,
                reason=reason,
            )
            summary.items.append(item)
            summary.total_files_scanned += 1

            if action == FileAction.COPY_NEW:
                summary.new_count += 1
                summary.new_bytes += src_stat.st_size
            elif action == FileAction.UPDATE_OVERWRITE:
                summary.overwrite_count += 1
                summary.overwrite_bytes += src_stat.st_size
            elif action == FileAction.ASK:
                summary.ask_count += 1
                summary.ask_bytes += src_stat.st_size
            elif action == FileAction.SKIP:
                summary.skip_count += 1
                summary.skip_bytes += src_stat.st_size

            now = time.monotonic()
            if on_progress is not None and (now - last_report >= 0.08 or summary.total_files_scanned == 1):
                last_report = now
                on_progress(summary.total_files_scanned, str(rel_path))

    if on_progress is not None:
        on_progress(summary.total_files_scanned, "")

    summary.scan_duration_sec = time.monotonic() - start_ts
    return summary
