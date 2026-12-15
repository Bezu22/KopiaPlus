"""Modele danych i wyliczenia dla silnika KopiaPlus."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import List, Optional


class ConflictMode(str, Enum):
    """Strategia postępowania przy napotkaniu pliku o tej samej nazwie w celu."""

    SKIP_EXISTING = "SKIP_EXISTING"
    UPDATE_NEWER = "UPDATE_NEWER"
    OVERWRITE_ALL = "OVERWRITE_ALL"
    ASK_USER = "ASK_USER"

    @property
    def label_pl(self) -> str:
        labels = {
            ConflictMode.UPDATE_NEWER: "Aktualizuj tylko nowe i zmienione",
            ConflictMode.SKIP_EXISTING: "Tylko nowe pliki (nigdy nie nadpisuj)",
            ConflictMode.OVERWRITE_ALL: "Zastąp wszystkie pliki",
            ConflictMode.ASK_USER: "Pytaj mnie za każdym razem",
        }
        return labels[self]

    @property
    def short_description_pl(self) -> str:
        descriptions = {
            ConflictMode.UPDATE_NEWER: (
                "Kopiuje nowe pliki. Istniejące nadpisuje tylko wtedy, gdy plik "
                "źródłowy jest nowszy lub ma inny rozmiar. Najszybsza opcja do "
                "regularnych kopii."
            ),
            ConflictMode.SKIP_EXISTING: (
                "Kopiuje wyłącznie pliki, których jeszcze nie ma w folderze docelowym. "
                "Istniejących plików w kopii nigdy nie nadpisuje."
            ),
            ConflictMode.OVERWRITE_ALL: (
                "Kopiuje wszystko od nowa i zawsze nadpisuje istniejące pliki "
                "w kopii świeżą wersją ze źródła."
            ),
            ConflictMode.ASK_USER: (
                "Nowe pliki kopiuje od razu. Gdy plik już istnieje w kopii, "
                "zatrzyma się i zapyta: Pomiń, Zastąp czy Zachowaj oba."
            ),
        }
        return descriptions[self]


class FileAction(str, Enum):
    """Planowana lub wykonana operacja dla pojedynczego pliku."""

    COPY_NEW = "COPY_NEW"
    UPDATE_OVERWRITE = "UPDATE_OVERWRITE"
    SKIP = "SKIP"
    ASK = "ASK"
    KEEP_BOTH = "KEEP_BOTH"
    ERROR = "ERROR"

    @property
    def label_pl(self) -> str:
        labels = {
            FileAction.COPY_NEW: "Nowy plik",
            FileAction.UPDATE_OVERWRITE: "Zastąpi istniejący",
            FileAction.SKIP: "Bez zmian (pominięty)",
            FileAction.ASK: "Zapyta o decyzję",
            FileAction.KEEP_BOTH: "Zachowaj oba",
            FileAction.ERROR: "Błąd",
        }
        return labels[self]


class UserDecision(str, Enum):
    """Decyzja użytkownika w oknie konfliktu (tryb ASK_USER)."""

    SKIP = "SKIP"
    OVERWRITE = "OVERWRITE"
    KEEP_BOTH = "KEEP_BOTH"
    CANCEL = "CANCEL"


@dataclass
class ConflictResolution:
    """Wynik okna dialogowego konfliktu."""

    decision: UserDecision
    apply_to_all: bool = False


@dataclass
class ConflictPromptInfo:
    """Informacje prezentowane użytkownikowi w oknie konfliktu."""

    relative_path: Path
    source_path: Path
    dest_path: Path
    source_size: int
    source_mtime: float
    dest_size: int
    dest_mtime: float
    time_tolerance_sec: float = 2.0


@dataclass
class FilePlanItem:
    """Pojedynczy element planu archiwizacji wyliczony przez skaner."""

    relative_path: Path
    source_path: Path
    dest_path: Path
    source_size: int
    source_mtime: float
    dest_exists: bool
    dest_size: Optional[int] = None
    dest_mtime: Optional[float] = None
    action: FileAction = FileAction.COPY_NEW
    reason: str = ""


@dataclass
class ScanError:
    """Błąd napotkany podczas skanowania katalogu."""

    path: Path
    message: str


@dataclass
class ScanSummary:
    """Wynik skanowania (dry-run) przed rozpoczęciem kopiowania."""

    source_dir: Path
    dest_dir: Path
    mode: ConflictMode
    items: List[FilePlanItem] = field(default_factory=list)
    errors: List[ScanError] = field(default_factory=list)
    ignored_count: int = 0
    total_files_scanned: int = 0
    new_count: int = 0
    new_bytes: int = 0
    overwrite_count: int = 0
    overwrite_bytes: int = 0
    ask_count: int = 0
    ask_bytes: int = 0
    skip_count: int = 0
    skip_bytes: int = 0
    dest_free_bytes: Optional[int] = None
    scan_duration_sec: float = 0.0

    @property
    def planned_transfer_count(self) -> int:
        return self.new_count + self.overwrite_count + self.ask_count

    @property
    def planned_transfer_bytes(self) -> int:
        return self.new_bytes + self.overwrite_bytes + self.ask_bytes

    @property
    def has_enough_space(self) -> Optional[bool]:
        if self.dest_free_bytes is None:
            return None
        return self.dest_free_bytes >= self.planned_transfer_bytes


@dataclass
class CopyError:
    """Błąd napotkany podczas kopiowania konkretnego pliku."""

    relative_path: Path
    source_path: Path
    dest_path: Path
    message: str


@dataclass
class CopyFileRecord:
    """Zapis pojedynczej operacji do raportu sesji."""

    relative_path: Path
    action: FileAction
    size_bytes: int
    detail: str = ""


@dataclass
class CopyProgress:
    """Bieżący stan postępu przekazywany do warstwy UI."""

    phase: str  # "scanning", "copying", "verifying", "paused", "finished", "cancelled"
    current_file: str = ""
    files_processed: int = 0
    files_total: int = 0
    bytes_transferred: int = 0
    bytes_total: int = 0
    speed_bps: float = 0.0
    eta_seconds: Optional[float] = None
    copied_new: int = 0
    overwritten: int = 0
    kept_both: int = 0
    skipped: int = 0
    errors_count: int = 0

    @property
    def percent(self) -> float:
        if self.bytes_total > 0:
            return min(100.0, (self.bytes_transferred / self.bytes_total) * 100.0)
        if self.files_total > 0:
            return min(100.0, (self.files_processed / self.files_total) * 100.0)
        return 100.0 if self.phase == "finished" else 0.0


@dataclass
class CopyResult:
    """Końcowe podsumowanie sesji kopiowania."""

    source_dir: Path
    dest_dir: Path
    mode: ConflictMode
    started_at: float
    finished_at: float
    cancelled: bool = False
    copied_new: int = 0
    overwritten: int = 0
    kept_both: int = 0
    skipped: int = 0
    bytes_copied: int = 0
    verified_count: int = 0
    errors: List[CopyError] = field(default_factory=list)
    records: List[CopyFileRecord] = field(default_factory=list)
    log_path: Optional[Path] = None

    @property
    def duration_sec(self) -> float:
        return max(0.0, self.finished_at - self.started_at)

    @property
    def total_transferred_files(self) -> int:
        return self.copied_new + self.overwritten + self.kept_both


@dataclass
class BackupProfile:
    """Zapisany profil zadania archiwizacji."""

    name: str
    source_dir: str
    dest_dir: str
    conflict_mode: ConflictMode = ConflictMode.UPDATE_NEWER
    ignore_system_files: bool = True
    custom_excludes: List[str] = field(default_factory=list)
    verify_after_copy: bool = False
    compare_hash_on_same_meta: bool = False
    time_tolerance_sec: float = 2.0
    marker_id: Optional[str] = None
    marker_relative_subpath: str = ""
