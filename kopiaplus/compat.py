"""Warstwa zgodności dla starszych (Windows 7/8.1, Python 3.8) i aktualnych (Windows 10/11) systemów."""

from __future__ import annotations

from contextlib import contextmanager
import ctypes
import os
import platform
import sys
from pathlib import Path
from typing import Any, Iterator, Optional, Tuple


def get_windows_version() -> Optional[Tuple[int, int, int]]:
    """Zwraca (major, minor, build) na Windows lub None na innych systemach."""
    if os.name != "nt":
        return None
    try:
        ver = sys.getwindowsversion()
        return (int(ver.major), int(ver.minor), int(ver.build))
    except AttributeError:
        return None


def is_legacy_windows() -> bool:
    """Zwraca True dla systemów starszych niż Windows 10 (np. Windows 7 / 8 / 8.1)."""
    ver = get_windows_version()
    if ver is None:
        return False
    return ver[0] < 10


def get_system_summary() -> str:
    """Czytelny opis systemu i wersji Pythona (np. do raportów i diagnostyki)."""
    py_ver = f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if os.name == "nt":
        ver = get_windows_version()
        if ver is not None:
            major, minor, build = ver
            if major == 6 and minor == 1:
                os_label = f"Windows 7 (build {build})"
            elif major == 6 and minor == 2:
                os_label = f"Windows 8 (build {build})"
            elif major == 6 and minor == 3:
                os_label = f"Windows 8.1 (build {build})"
            elif major >= 10 and build >= 22000:
                os_label = f"Windows 11 (build {build})"
            elif major >= 10:
                os_label = f"Windows 10 (build {build})"
            else:
                os_label = f"Windows {major}.{minor} (build {build})"
            return f"{os_label} | {py_ver}"
    return f"{platform.system()} {platform.release()} | {py_ver}"


def configure_dpi_awareness() -> None:
    """
    Bezpiecznie włącza obsługę wysokiego DPI na Windows 7, 8.1, 10 i 11.
    Nie rzuca błędów, jeśli biblioteka shcore.dll nie istnieje (Windows 7).
    """
    if os.name != "nt":
        return
    try:
        shcore = getattr(ctypes, "windll", None)
        if shcore is not None:
            try:
                # Windows 8.1 / 10 / 11 — System DPI Aware (1)
                ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
                return
            except (AttributeError, OSError):
                pass
            try:
                # Windows 7 fallback
                ctypes.windll.user32.SetProcessDPIAware()  # type: ignore[attr-defined]
            except (AttributeError, OSError):
                pass
    except Exception:
        pass


def set_windows_app_id(app_id: str = "KopiaPlus.Backup.1.0") -> None:
    """
    Ustawia identyfikator aplikacji w systemie Windows (Windows 7+),
    aby pasek zadań wyświetlał własną ikonę icon.ico zamiast domyślnej ikony Pythona.
    """
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)  # type: ignore[attr-defined]
    except Exception:
        pass


@contextmanager
def prevent_system_sleep() -> Iterator[None]:
    """
    Tymczasowo zapobiega automatycznemu uśpieniu systemu Windows (7/8.1/10/11)
    na czas trwania kopiowania. Ekran może się wygasić, ale komputer i dysk USB
    nie zostaną uśpione. Po wyjściu z bloku przywraca domyślne ustawienia zasilania.
    """
    es_continuous = 0x80000000
    es_system_required = 0x00000001
    activated = False
    if os.name == "nt":
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(  # type: ignore[attr-defined]
                es_continuous | es_system_required
            )
            activated = True
        except Exception:
            activated = False
    try:
        yield
    finally:
        if activated:
            try:
                ctypes.windll.kernel32.SetThreadExecutionState(es_continuous)  # type: ignore[attr-defined]
            except Exception:
                pass


def get_volume_filesystem(path: Path) -> Optional[str]:
    """Zwraca nazwę systemu plików dysku na Windows (np. 'NTFS', 'exFAT', 'FAT32') lub None."""
    if os.name != "nt":
        return None
    try:
        abs_path = os.path.abspath(str(path))
        drive, _ = os.path.splitdrive(abs_path)
        if not drive:
            return None
        root_path = drive + "\\"
        fs_buf = ctypes.create_unicode_buffer(64)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(  # type: ignore[attr-defined]
            ctypes.c_wchar_p(root_path),
            None,
            0,
            None,
            None,
            None,
            fs_buf,
            len(fs_buf),
        )
        if ok and fs_buf.value:
            return fs_buf.value.upper()
    except Exception:
        return None
    return None


def show_native_error_box(title: str, message: str) -> None:
    """Wyświetla natywne okno komunikatu Windows (działa nawet bez działającego Tk)."""
    if os.name == "nt":
        try:
            mb_iconerror = 0x10
            ctypes.windll.user32.MessageBoxW(0, message, title, mb_iconerror)  # type: ignore[attr-defined]
            return
        except Exception:
            pass
    if sys.stderr is not None:
        try:
            sys.stderr.write(f"[{title}] {message}\n")
        except Exception:
            pass


def show_native_info_box(title: str, message: str) -> None:
    """Wyświetla natywne okno informacyjne Windows (przydatne w trybie --windowed bez konsoli)."""
    if os.name == "nt":
        try:
            mb_iconinfo = 0x40
            ctypes.windll.user32.MessageBoxW(0, message, title, mb_iconinfo)  # type: ignore[attr-defined]
            return
        except Exception:
            pass
    if sys.stdout is not None:
        try:
            sys.stdout.write(f"{message}\n")
        except Exception:
            pass


def log_startup_issue(message: str) -> Optional[Path]:
    """Zapisuje komunikat startowy/błąd do pliku kopiaplus_startup.log bez rzucania wyjątków."""
    import datetime

    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "kopiaplus_startup.log")
    candidates.append(Path.home() / ".kopiaplus" / "kopiaplus_startup.log")

    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f"[{stamp}] {get_system_summary()}\n{message}\n\n"
    for path in candidates:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(entry)
            return path
        except OSError:
            continue
    return None


def get_resource_path(filename: str) -> Optional[Path]:
    """
    Odnajduje plik zasobu (np. icon.ico) zarówno podczas uruchamiania ze źródeł,
    jak i w spakowanej aplikacji PyInstaller (--onedir lub --onefile).
    """
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / filename)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / filename)
        candidates.append(exe_dir / "_internal" / filename)
    repo_root = Path(__file__).resolve().parent.parent
    candidates.append(repo_root / filename)

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def apply_window_icon(window: Any, icon_filename: str = "icon.ico", is_ctk: bool = False) -> None:
    """
    Ustawia ikonę okna (pasek tytułu, Alt+Tab, pasek zadań).
    Dla CustomTkinter ponawia ustawienie po 250 ms, aby nadpisać domyślną ikonę CTk.
    """
    icon_path = get_resource_path(icon_filename)
    if icon_path is None:
        return
    icon_str = str(icon_path)

    def _apply() -> None:
        try:
            if hasattr(window, "winfo_exists") and not window.winfo_exists():
                return
            window.iconbitmap(icon_str)
        except Exception:
            pass

    _apply()
    if is_ctk and hasattr(window, "after"):
        try:
            window.after(250, _apply)
        except Exception:
            pass


def detect_preferred_ui(requested: str = "auto") -> Tuple[str, str]:
    """
    Wybiera najbezpieczniejszy wariant interfejsu:
    - 'modern' (CustomTkinter) na aktualnych systemach Windows 10/11, jeśli dostępny,
    - 'classic' (czysty tkinter/ttk bez zewnętrznych zależności) na Windows 7/8.1
      lub gdy CustomTkinter jest niedostępny.
    Zwraca parę (wybrany_tryb, powód).
    """
    req = (requested or "auto").strip().lower()
    if req == "classic":
        return "classic", "Wybrano tryb klasyczny (zgodny ze starszymi systemami)."

    if req == "auto" and is_legacy_windows():
        return (
            "classic",
            "Wykryto starszą wersję systemu Windows — uruchomiono tryb klasyczny dla pełnej stabilności.",
        )

    try:
        import customtkinter  # noqa: F401
        return "modern", "Dostępny nowoczesny interfejs (CustomTkinter)."
    except Exception as exc:
        if req == "modern":
            return (
                "classic",
                f"Nie udało się załadować nowoczesnego interfejsu ({exc}); przełączono na tryb klasyczny.",
            )
        return (
            "classic",
            "Brak biblioteki CustomTkinter — uruchomiono wbudowany tryb klasyczny.",
        )
