"""Funkcje pomocnicze: formatowanie, walidacja ścieżek, sumy SHA-256 i nazwy plików."""

from __future__ import annotations

import datetime
import hashlib
import os
import shutil
import string
from pathlib import Path
from typing import List, Optional, Tuple


DEFAULT_SYSTEM_EXCLUDES: Tuple[str, ...] = (
    "~$*",
    "Thumbs.db",
    "thumbs.db",
    "desktop.ini",
    "Desktop.ini",
    ".DS_Store",
    "*.kopiaplus.tmp",
    ".kopiaplus_marker.json",
)

TEMP_SUFFIX = ".kopiaplus.tmp"


def format_bytes(num_bytes: Optional[int]) -> str:
    """Formatuje rozmiar w bajtach na czytelny zapis po polsku (np. 12,4 MB)."""
    if num_bytes is None:
        return "nieznany"
    if num_bytes < 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num_bytes)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} B"
            formatted = f"{value:.2f}" if value < 10 else f"{value:.1f}"
            return f"{formatted.replace('.', ',')} {unit}"
        value /= 1024.0
    return f"{num_bytes} B"


def format_speed(bytes_per_sec: float) -> str:
    """Formatuje prędkość transferu."""
    if bytes_per_sec <= 0:
        return "—"
    return f"{format_bytes(int(bytes_per_sec))}/s"


def format_duration(seconds: Optional[float]) -> str:
    """Formatuje czas trwania po polsku (np. '2 min 15 s')."""
    if seconds is None or seconds < 0:
        return "obliczanie..."
    total = int(round(seconds))
    if total < 1:
        return "poniżej 1 s"
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts: List[str] = []
    if hours:
        parts.append(f"{hours} godz.")
    if minutes:
        parts.append(f"{minutes} min")
    if secs or not parts:
        parts.append(f"{secs} s")
    return " ".join(parts)


def format_timestamp(ts: Optional[float]) -> str:
    """Formatuje znacznik czasu na czytelną datę lokalną."""
    if ts is None:
        return "brak"
    try:
        dt = datetime.datetime.fromtimestamp(ts)
        return dt.strftime("%Y-%m-%d  %H:%M:%S")
    except (OSError, ValueError, OverflowError):
        return "nieprawidłowa data"


def truncate_middle(text: str, max_len: int = 68) -> str:
    """Skraca długą ścieżkę w środku, zachowując początek i nazwę pliku."""
    if len(text) <= max_len or max_len < 10:
        return text
    keep = max_len - 3
    head = keep // 2
    tail = keep - head
    return f"{text[:head]}...{text[-tail:]}"


def to_fs_path(path: Path) -> str:
    """
    Konwertuje ścieżkę na bezpieczną ścieżkę systemową.
    Na Windows automatycznie dodaje prefiks '\\\\?\\' (lub '\\\\?\\UNC\\') dla ścieżek
    dłuższych niż 248 znaków, co eliminuje błędy limitu MAX_PATH (260 znaków)
    na Windows 7, 8.1 i 10/11.
    """
    raw = str(path)
    if os.name != "nt":
        return raw
    if raw.startswith("\\\\?\\"):
        return raw
    abs_path = os.path.abspath(raw)
    if len(abs_path) < 248:
        return abs_path
    if abs_path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + abs_path[2:]
    return "\\\\?\\" + abs_path


def compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Oblicza sumę kontrolną SHA-256 pliku."""
    hasher = hashlib.sha256()
    with open(to_fs_path(path), "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def generate_keep_both_path(dest_path: Path) -> Path:
    """Tworzy unikalną ścieżkę dla opcji 'Zachowaj oba', np. 'raport (kopia 2).pdf'."""
    parent = dest_path.parent
    stem = dest_path.stem
    suffix = dest_path.suffix
    counter = 2
    while True:
        candidate = parent / f"{stem} (kopia {counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def get_free_space_bytes(path: Path) -> Optional[int]:
    """Zwraca wolne miejsce na dysku dla podanej ścieżki (szuka najbliższego istniejącego rodzica)."""
    current = path
    try:
        while not current.exists():
            parent = current.parent
            if parent == current:
                break
            current = parent
        if current.exists():
            return shutil.disk_usage(str(current)).free
    except OSError:
        return None
    return None


def validate_folder_pair(source_str: str, dest_str: str) -> Tuple[bool, str]:
    """Waliduje parę ścieżek źródło/cel z jasnymi komunikatami dla użytkownika."""
    src_clean = source_str.strip()
    dst_clean = dest_str.strip()

    if not src_clean:
        return False, "Wybierz folder źródłowy (skąd kopiować pliki)."
    if not dst_clean:
        return False, "Wybierz folder docelowy (dokąd zapisać kopię)."

    src = Path(src_clean)
    dst = Path(dst_clean)

    if not src.exists():
        return False, "Wybrany folder źródłowy nie istnieje. Sprawdź, czy dysk jest podłączony."
    if not src.is_dir():
        return False, "Wskazane źródło nie jest folderem."

    try:
        src_resolved = src.resolve()
        dst_resolved = dst.resolve()
    except OSError:
        src_resolved = Path(os.path.abspath(str(src)))
        dst_resolved = Path(os.path.abspath(str(dst)))

    src_norm = os.path.normcase(str(src_resolved))
    dst_norm = os.path.normcase(str(dst_resolved))

    if src_norm == dst_norm:
        return False, "Folder źródłowy i docelowy nie mogą być takie same."

    # Sprawdzenie czy cel jest wewnątrz źródła (ryzyko nieskończonej pętli kopiowania)
    src_prefix = src_norm.rstrip("\\/") + os.sep
    if dst_norm.startswith(src_prefix):
        return (
            False,
            "Folder docelowy nie może znajdować się wewnątrz folderu źródłowego "
            "(spowodowałoby to kopiowanie kopii w kółko).",
        )

    # Sprawdzenie czy źródło jest wewnątrz celu
    dst_prefix = dst_norm.rstrip("\\/") + os.sep
    if src_norm.startswith(dst_prefix):
        return (
            False,
            "Folder źródłowy nie może znajdować się wewnątrz folderu docelowego.",
        )

    # Sprawdzenie czy napęd docelowy jest w ogóle dostępny (np. odłączony pendrive)
    if dst.drive:
        drive_root = Path(dst.drive + os.sep)
        if not drive_root.exists():
            return (
                False,
                f"Dysk docelowy ({dst.drive}) jest obecnie niedostępny. "
                "Podłącz dysk lub wybierz inną lokalizację.",
            )

    return True, ""


def list_available_drives() -> List[Path]:
    """Zwraca listę dostępnych liter dysków w systemie Windows (lub '/' w POSIX)."""
    if os.name != "nt":
        return [Path("/")]
    drives: List[Path] = []
    for letter in string.ascii_uppercase:
        root = Path(f"{letter}:\\")
        if root.exists():
            drives.append(root)
    return drives


def parse_custom_excludes(raw: str) -> List[str]:
    """Zamienia tekst wpisany przez użytkownika (po przecinku/średniku/nowej linii) na listę wzorców."""
    if not raw:
        return []
    separators = raw.replace(";", ",").replace("\n", ",")
    return [item.strip() for item in separators.split(",") if item.strip()]
