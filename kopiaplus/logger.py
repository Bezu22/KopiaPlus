"""Generator czytelnych raportów (logów) z każdej sesji archiwizacji."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import List, Optional

from kopiaplus import __app_name__, __author__, __version__
from kopiaplus.compat import get_system_summary
from kopiaplus.config import get_app_data_dir
from kopiaplus.models import CopyResult, FileAction
from kopiaplus.utils import format_bytes, format_duration, format_timestamp


def get_logs_dir(base_dir: Optional[Path] = None) -> Path:
    root = base_dir if base_dir is not None else get_app_data_dir()
    logs_dir = root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir


def write_session_report(
    result: CopyResult,
    profile_name: Optional[str] = None,
    logs_dir: Optional[Path] = None,
) -> Path:
    """Zapisuje czytelny raport sesji w formacie tekstowym UTF-8 i zwraca jego ścieżkę."""
    target_dir = logs_dir if logs_dir is not None else get_logs_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    dt = datetime.datetime.fromtimestamp(result.started_at)
    filename = f"raport_{dt.strftime('%Y-%m-%d_%H-%M-%S')}.txt"
    log_path = target_dir / filename
    counter = 2
    while log_path.exists():
        log_path = target_dir / f"raport_{dt.strftime('%Y-%m-%d_%H-%M-%S')}_{counter}.txt"
        counter += 1

    if result.cancelled:
        status_text = "PRZERWANE PRZEZ UŻYTKOWNIKA"
    elif result.errors:
        status_text = f"ZAKOŃCZONO Z BŁĘDAMI ({len(result.errors)})"
    else:
        status_text = "ZAKOŃCZONO POMYŚLNIE"

    with log_path.open("w", encoding="utf-8") as fh:
        def write_line(line: str = "") -> None:
            fh.write(line + "\n")

        write_line("========================================================================")
        write_line(f"          RAPORT KOPII ZAPASOWEJ — {__app_name__} v{__version__} ({__author__})")
        write_line("========================================================================")
        write_line(f"Status:              {status_text}")
        write_line(f"System:              {get_system_summary()}")
        write_line(f"Profil:              {profile_name or '(brak — ustawienia ręczne)'}")
        write_line(f"Rozpoczęcie:         {format_timestamp(result.started_at)}")
        write_line(f"Zakończenie:         {format_timestamp(result.finished_at)}")
        write_line(f"Czas trwania:        {format_duration(result.duration_sec)}")
        write_line(f"Folder źródłowy:     {result.source_dir}")
        write_line(f"Folder docelowy:     {result.dest_dir}")
        write_line(f"Wybrany tryb:        {result.mode.label_pl} ({result.mode.value})")
        write_line()
        write_line("------------------------------------------------------------------------")
        write_line("PODSUMOWANIE")
        write_line("------------------------------------------------------------------------")
        write_line(f"Nowe skopiowane pliki:       {result.copied_new}")
        write_line(f"Zaktualizowane / zastąpione: {result.overwritten}")
        write_line(f"Zachowane obie wersje:       {result.kept_both}")
        write_line(f"Pominięte (bez zmian):       {result.skipped}")
        write_line(f"Błędy / pliki zablokowane:   {len(result.errors)}")
        write_line(f"Łącznie skopiowano danych:   {format_bytes(result.bytes_copied)}")
        if result.verified_count > 0:
            write_line(f"Zweryfikowano SHA-256:       {result.verified_count}")
        write_line()

        if result.errors:
            write_line("------------------------------------------------------------------------")
            write_line(f"BŁĘDY I PLIKI ZABLOKOWANE ({len(result.errors)})")
            write_line("------------------------------------------------------------------------")
            for err in result.errors:
                write_line(f"  [BŁĄD] {err.relative_path}")
                write_line(f"         Powód: {err.message}")
            write_line()

        transferred_count = sum(
            1
            for r in result.records
            if r.action in (FileAction.COPY_NEW, FileAction.UPDATE_OVERWRITE, FileAction.KEEP_BOTH)
        )
        if transferred_count:
            write_line("------------------------------------------------------------------------")
            write_line(f"SKOPIOWANE I ZAKTUALIZOWANE PLIKI ({transferred_count})")
            write_line("------------------------------------------------------------------------")
            for rec in result.records:
                if rec.action not in (
                    FileAction.COPY_NEW,
                    FileAction.UPDATE_OVERWRITE,
                    FileAction.KEEP_BOTH,
                ):
                    continue
                tag = {
                    FileAction.COPY_NEW: "NOWY",
                    FileAction.UPDATE_OVERWRITE: "ZASTĄPIONY",
                    FileAction.KEEP_BOTH: "ZACHOWANO OBA",
                }.get(rec.action, rec.action.value)
                write_line(
                    f"  [{tag}] {rec.relative_path} ({format_bytes(rec.size_bytes)}) — {rec.detail}"
                )
            write_line()

        skipped_count = sum(1 for r in result.records if r.action == FileAction.SKIP)
        if skipped_count:
            write_line("------------------------------------------------------------------------")
            write_line(f"POMINIĘTE PLIKI ({skipped_count})")
            write_line("------------------------------------------------------------------------")
            for rec in result.records:
                if rec.action == FileAction.SKIP:
                    write_line(f"  [POMINIĘTY] {rec.relative_path} — {rec.detail}")
            write_line()

        write_line("========================================================================")

    result.log_path = log_path
    return log_path
