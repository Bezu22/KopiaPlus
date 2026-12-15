"""Silnik kopiowania plików z zapisem atomowym, zachowaniem metadanych i odpornością na błędy."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from kopiaplus.compat import get_volume_filesystem, prevent_system_sleep
from kopiaplus.models import (
    ConflictMode,
    ConflictPromptInfo,
    ConflictResolution,
    CopyError,
    CopyFileRecord,
    CopyProgress,
    CopyResult,
    FileAction,
    FilePlanItem,
    ScanSummary,
    UserDecision,
)
from kopiaplus.utils import TEMP_SUFFIX, compute_sha256, generate_keep_both_path, to_fs_path

ProgressCallback = Callable[[CopyProgress], None]
ConflictResolver = Callable[[ConflictPromptInfo], ConflictResolution]

CHUNK_SIZE = 1024 * 1024  # 1 MB


class _CopyCancelledError(Exception):
    """Wewnętrzny wyjątek używany do czystego przerwania kopiowania w trakcie pliku."""


def _preserve_metadata(src: Path, dst: Path) -> None:
    """Zachowuje znaczniki czasu i atrybuty pliku (z bezpiecznym fallbackiem dla FAT32/exFAT/NAS)."""
    src_s = to_fs_path(src)
    dst_s = to_fs_path(dst)
    try:
        shutil.copystat(src_s, dst_s, follow_symlinks=True)
    except OSError:
        try:
            st = os.stat(src_s)
            os.utime(dst_s, (st.st_atime, st.st_mtime))
        except OSError:
            pass


def _safe_unlink(path: Path) -> None:
    """Usuwa plik tymczasowy bez rzucania wyjątków."""
    p_str = to_fs_path(path)
    try:
        if os.path.exists(p_str):
            try:
                os.chmod(p_str, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
            os.unlink(p_str)
    except OSError:
        pass


def _atomic_replace(tmp_path: Path, dest_path: Path) -> None:
    """
    Atomowo podmienia plik docelowy plikiem tymczasowym.
    Uwzględnia krótkie ponowienia (retry) na wypadek chwilowego zablokowania pliku
    tymczasowego przez skaner antywirusowy oraz atrybut 'tylko do odczytu' na Windows.
    """
    tmp_s = to_fs_path(tmp_path)
    dst_s = to_fs_path(dest_path)
    retry_delays = (0.15, 0.30, 0.50)

    for attempt in range(len(retry_delays) + 1):
        try:
            os.replace(tmp_s, dst_s)
            return
        except OSError as exc:
            winerr = getattr(exc, "winerror", None)
            is_transient_lock = isinstance(exc, PermissionError) or winerr in (5, 32, 33)
            if not is_transient_lock:
                raise
            # Spróbuj zdjąć atrybut 'tylko do odczytu' z celu przy pierwszej próbie
            if attempt == 0 and os.path.exists(dst_s):
                try:
                    os.chmod(dst_s, stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
            if attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
            else:
                raise


def atomic_copy_file(
    source_path: Path,
    dest_path: Path,
    verify_after_copy: bool = False,
    cancel_event: Optional[threading.Event] = None,
    pause_event: Optional[threading.Event] = None,
    on_chunk: Optional[Callable[[int], None]] = None,
    on_verifying: Optional[Callable[[], None]] = None,
    chunk_size: int = CHUNK_SIZE,
) -> int:
    """
    Kopiuje pojedynczy plik w sposób atomowy:
    1. Zapisuje dane do pliku tymczasowego w tym samym katalogu docelowym.
    2. Wymusza zrzut buforów na dysk (fsync).
    3. Opcjonalnie weryfikuje sumę kontrolną SHA-256 odczytując zapisany plik z dysku.
    4. Kopiuje znaczniki czasu (mtime/atime).
    5. Atomowo zmienia nazwę pliku tymczasowego na docelową (os.replace).
    W razie błędu lub przerwania usuwa plik tymczasowy, nie uszkadzając starej kopii.
    """
    os.makedirs(to_fs_path(dest_path.parent), exist_ok=True)
    tmp_name = f".{dest_path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}{TEMP_SUFFIX}"
    tmp_path = dest_path.parent / tmp_name

    src_hasher = hashlib.sha256() if verify_after_copy else None
    bytes_written = 0

    try:
        with open(to_fs_path(source_path), "rb") as src_fh, open(
            to_fs_path(tmp_path), "wb"
        ) as dst_fh:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise _CopyCancelledError()
                if pause_event is not None:
                    while not pause_event.is_set():
                        if cancel_event is not None and cancel_event.is_set():
                            raise _CopyCancelledError()
                        time.sleep(0.05)

                chunk = src_fh.read(chunk_size)
                if not chunk:
                    break
                dst_fh.write(chunk)
                if src_hasher is not None:
                    src_hasher.update(chunk)
                chunk_len = len(chunk)
                bytes_written += chunk_len
                if on_chunk is not None:
                    on_chunk(chunk_len)

            dst_fh.flush()
            try:
                os.fsync(dst_fh.fileno())
            except OSError:
                # Niektóre udziały sieciowe nie wspierają fsync — samo flush musi wystarczyć
                pass

        if cancel_event is not None and cancel_event.is_set():
            raise _CopyCancelledError()

        if verify_after_copy and src_hasher is not None:
            if on_verifying is not None:
                on_verifying()
            dst_digest = compute_sha256(tmp_path, chunk_size=chunk_size)
            if dst_digest != src_hasher.hexdigest():
                raise IOError(
                    "Weryfikacja SHA-256 nie powiodła się — zapisany plik różni się od oryginału."
                )

        _preserve_metadata(source_path, tmp_path)
        _atomic_replace(tmp_path, dest_path)
        return bytes_written
    except Exception:
        _safe_unlink(tmp_path)
        raise


def execute_backup(
    plan: ScanSummary,
    verify_after_copy: bool = False,
    time_tolerance_sec: float = 2.0,
    conflict_resolver: Optional[ConflictResolver] = None,
    progress_callback: Optional[ProgressCallback] = None,
    cancel_event: Optional[threading.Event] = None,
    pause_event: Optional[threading.Event] = None,
) -> CopyResult:
    """Wykonuje archiwizację na podstawie wcześniej obliczonego planu (ScanSummary)."""
    started_at = time.time()
    result = CopyResult(
        source_dir=plan.source_dir,
        dest_dir=plan.dest_dir,
        mode=plan.mode,
        started_at=started_at,
        finished_at=started_at,
    )

    # Przenieś błędy ze skanowania, jeśli wystąpiły
    for scan_err in plan.errors:
        result.errors.append(
            CopyError(
                relative_path=scan_err.path,
                source_path=scan_err.path,
                dest_path=plan.dest_dir,
                message=f"[Skanowanie] {scan_err.message}",
            )
        )

    with prevent_system_sleep():
        return _execute_backup_inner(
            plan=plan,
            result=result,
            verify_after_copy=verify_after_copy,
            time_tolerance_sec=time_tolerance_sec,
            conflict_resolver=conflict_resolver,
            progress_callback=progress_callback,
            cancel_event=cancel_event,
            pause_event=pause_event,
        )


def _execute_backup_inner(
    plan: ScanSummary,
    result: CopyResult,
    verify_after_copy: bool,
    time_tolerance_sec: float,
    conflict_resolver: Optional[ConflictResolver],
    progress_callback: Optional[ProgressCallback],
    cancel_event: Optional[threading.Event],
    pause_event: Optional[threading.Event],
) -> CopyResult:
    items = plan.items
    files_total = len(items)
    bytes_total = plan.planned_transfer_bytes
    bytes_transferred = 0
    files_processed = 0

    active_transfer_time = 0.0
    last_tick = time.monotonic()
    last_progress_emit = 0.0

    remembered_decision: Optional[UserDecision] = None

    def emit_progress(phase: str, current_file: str = "", force: bool = False) -> None:
        nonlocal last_progress_emit
        if progress_callback is None:
            return
        now = time.monotonic()
        if not force and (now - last_progress_emit) < 0.07:
            return
        last_progress_emit = now

        speed_bps = (
            bytes_transferred / active_transfer_time
            if active_transfer_time > 0.15 and bytes_transferred > 0
            else 0.0
        )
        remaining_bytes = max(0, bytes_total - bytes_transferred)
        eta = (remaining_bytes / speed_bps) if speed_bps > 0 else None

        progress_callback(
            CopyProgress(
                phase=phase,
                current_file=current_file,
                files_processed=files_processed,
                files_total=files_total,
                bytes_transferred=bytes_transferred,
                bytes_total=bytes_total,
                speed_bps=speed_bps,
                eta_seconds=eta,
                copied_new=result.copied_new,
                overwritten=result.overwritten,
                kept_both=result.kept_both,
                skipped=result.skipped,
                errors_count=len(result.errors),
            )
        )

    emit_progress("copying", "", force=True)

    for item in items:
        if cancel_event is not None and cancel_event.is_set():
            result.cancelled = True
            break

        # Obsługa wstrzymania przed kolejnym plikiem
        if pause_event is not None and not pause_event.is_set():
            emit_progress("paused", str(item.relative_path), force=True)
            while not pause_event.is_set():
                if cancel_event is not None and cancel_event.is_set():
                    result.cancelled = True
                    break
                time.sleep(0.05)
            last_tick = time.monotonic()
            if result.cancelled:
                break

        rel_str = str(item.relative_path)

        # Pliki oznaczone do pominięcia w fazie skanowania
        if item.action == FileAction.SKIP:
            result.skipped += 1
            result.records.append(
                CopyFileRecord(
                    relative_path=item.relative_path,
                    action=FileAction.SKIP,
                    size_bytes=item.source_size,
                    detail=item.reason,
                )
            )
            files_processed += 1
            emit_progress("copying", rel_str)
            continue

        target_path = item.dest_path
        effective_action = item.action

        # Obsługa trybu ASK_USER (pytaj użytkownika)
        if item.action == FileAction.ASK:
            if remembered_decision is not None:
                decision = remembered_decision
            elif conflict_resolver is not None:
                emit_progress("copying", f"Oczekiwanie na decyzję: {rel_str}", force=True)
                prompt_info = ConflictPromptInfo(
                    relative_path=item.relative_path,
                    source_path=item.source_path,
                    dest_path=item.dest_path,
                    source_size=item.source_size,
                    source_mtime=item.source_mtime,
                    dest_size=item.dest_size if item.dest_size is not None else 0,
                    dest_mtime=item.dest_mtime if item.dest_mtime is not None else 0.0,
                    time_tolerance_sec=time_tolerance_sec,
                )
                resolution = conflict_resolver(prompt_info)
                # Zresetuj licznik czasu, żeby czas namysłu użytkownika nie zaniżał prędkości transferu
                last_tick = time.monotonic()
                decision = resolution.decision
                if resolution.apply_to_all and decision in (
                    UserDecision.SKIP,
                    UserDecision.OVERWRITE,
                    UserDecision.KEEP_BOTH,
                ):
                    remembered_decision = decision
            else:
                # Brak resolvera — bezpieczny domyślny wybór: pomiń
                decision = UserDecision.SKIP

            if decision == UserDecision.CANCEL:
                result.cancelled = True
                break
            elif decision == UserDecision.SKIP:
                result.skipped += 1
                bytes_total = max(bytes_transferred, bytes_total - item.source_size)
                result.records.append(
                    CopyFileRecord(
                        relative_path=item.relative_path,
                        action=FileAction.SKIP,
                        size_bytes=item.source_size,
                        detail="Pominięty na życzenie użytkownika",
                    )
                )
                files_processed += 1
                emit_progress("copying", rel_str)
                continue
            elif decision == UserDecision.OVERWRITE:
                effective_action = FileAction.UPDATE_OVERWRITE
            elif decision == UserDecision.KEEP_BOTH:
                effective_action = FileAction.KEEP_BOTH
                target_path = generate_keep_both_path(item.dest_path)

        # Właściwe atomowe kopiowanie pliku
        emit_progress("copying", rel_str)
        last_tick = time.monotonic()
        file_bytes_reported = 0

        def on_chunk(chunk_len: int) -> None:
            nonlocal bytes_transferred, active_transfer_time, last_tick, file_bytes_reported
            now = time.monotonic()
            active_transfer_time += max(0.0, now - last_tick)
            last_tick = now
            bytes_transferred += chunk_len
            file_bytes_reported += chunk_len
            emit_progress("copying", rel_str)

        def on_verifying() -> None:
            emit_progress("verifying", f"Weryfikacja SHA-256: {rel_str}", force=True)

        try:
            written = atomic_copy_file(
                source_path=item.source_path,
                dest_path=target_path,
                verify_after_copy=verify_after_copy,
                cancel_event=cancel_event,
                pause_event=pause_event,
                on_chunk=on_chunk,
                on_verifying=on_verifying,
            )
            now = time.monotonic()
            active_transfer_time += max(0.0, now - last_tick)
            last_tick = now

            # Wyrównaj bytes_transferred, jeśli rozmiar zmienił się nieznacznie w trakcie kopiowania
            if written == 0 and item.source_size == 0:
                pass
            result.bytes_copied += written
            if verify_after_copy:
                result.verified_count += 1

            if effective_action == FileAction.COPY_NEW:
                result.copied_new += 1
                detail = "Skopiowano nowy plik"
            elif effective_action == FileAction.UPDATE_OVERWRITE:
                result.overwritten += 1
                detail = item.reason or "Zastąpiono istniejący plik"
            else:
                result.kept_both += 1
                detail = f"Zachowano oba (zapisano jako: {target_path.name})"

            result.records.append(
                CopyFileRecord(
                    relative_path=item.relative_path,
                    action=effective_action,
                    size_bytes=written,
                    detail=detail,
                )
            )
        except _CopyCancelledError:
            result.cancelled = True
            break
        except OSError as exc:
            # Plik zablokowany (otwarty w innym programie), błąd dysku lub brak uprawnień —
            # nie przerywamy całej archiwizacji, rejestrujemy błąd i idziemy dalej.
            err_msg = _friendly_os_error(
                exc, file_size=item.source_size, dest_path=target_path
            )
            result.errors.append(
                CopyError(
                    relative_path=item.relative_path,
                    source_path=item.source_path,
                    dest_path=target_path,
                    message=err_msg,
                )
            )
            result.records.append(
                CopyFileRecord(
                    relative_path=item.relative_path,
                    action=FileAction.ERROR,
                    size_bytes=item.source_size,
                    detail=err_msg,
                )
            )
            # Skoryguj pozostałe bajty, aby pasek postępu doszedł do 100%
            untransferred = max(0, item.source_size - file_bytes_reported)
            bytes_total = max(bytes_transferred, bytes_total - untransferred)
        except Exception as exc:
            err_msg = str(exc)
            result.errors.append(
                CopyError(
                    relative_path=item.relative_path,
                    source_path=item.source_path,
                    dest_path=target_path,
                    message=err_msg,
                )
            )
            result.records.append(
                CopyFileRecord(
                    relative_path=item.relative_path,
                    action=FileAction.ERROR,
                    size_bytes=item.source_size,
                    detail=err_msg,
                )
            )

        files_processed += 1
        emit_progress("copying", rel_str)

    result.finished_at = time.time()
    final_phase = "cancelled" if result.cancelled else "finished"
    emit_progress(final_phase, "", force=True)
    return result


FAT32_MAX_FILE_SIZE = 4 * 1024 * 1024 * 1024 - 1  # 4 GiB - 1 B


def _friendly_os_error(
    exc: OSError,
    file_size: Optional[int] = None,
    dest_path: Optional[Path] = None,
) -> str:
    """Tłumaczy typowe błędy systemowe na zrozumiały komunikat dla użytkownika."""
    winerr = getattr(exc, "winerror", None)
    if winerr in (32, 33):
        return "Plik jest obecnie otwarty lub zablokowany przez inny program."
    if winerr == 5 or isinstance(exc, PermissionError):
        return "Brak uprawnień do odczytu lub zapisu pliku (plik może być zablokowany)."
    if winerr == 112 or getattr(exc, "errno", None) == 28:
        if file_size is not None and file_size > FAT32_MAX_FILE_SIZE:
            fs_name = get_volume_filesystem(dest_path) if dest_path is not None else None
            if fs_name == "FAT32":
                return (
                    "Plik przekracza 4 GB, a dysk docelowy używa systemu plików FAT32 "
                    "(FAT32 obsługuje pliki maksymalnie do 4 GB — wymagany jest exFAT lub NTFS)."
                )
            return (
                "Brak miejsca na dysku docelowym lub dysk używa systemu plików FAT32 "
                "(który nie obsługuje pojedynczych plików większych niż 4 GB)."
            )
        return "Brak wolnego miejsca na dysku docelowym."
    if winerr in (2, 3) or isinstance(exc, FileNotFoundError):
        return "Plik lub ścieżka przestały być dostępne w trakcie kopiowania."
    return exc.strerror or str(exc)
