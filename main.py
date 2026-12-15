"""Punkt wejścia aplikacji KopiaPlus z automatyczną obsługą starszych i nowszych systemów."""

from __future__ import annotations

import argparse
import sys
import traceback
from typing import List, Optional

from kopiaplus import __app_name__, __version__
from kopiaplus.compat import (
    configure_dpi_awareness,
    detect_preferred_ui,
    get_system_summary,
    log_startup_issue,
    set_windows_app_id,
    show_native_error_box,
    show_native_info_box,
)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="KopiaPlus",
        description="KopiaPlus — bezpieczna i szybka kopia zapasowa plików 1:1.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{__app_name__} {__version__}",
    )
    parser.add_argument(
        "--ui",
        choices=("auto", "modern", "classic"),
        default="auto",
        help=(
            "Tryb interfejsu: 'auto' (domyślnie: nowoczesny na Win 10/11, "
            "klasyczny na Win 7/8.1 lub bez CustomTkinter), 'modern', 'classic'."
        ),
    )
    parser.add_argument(
        "--sysinfo",
        action="store_true",
        help="Wyświetla informacje o systemie i domyślnym trybie interfejsu, po czym kończy.",
    )

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    chosen_ui, reason = detect_preferred_ui(args.ui)
    if args.sysinfo:
        info_text = (
            f"{__app_name__} {__version__}\n"
            f"System: {get_system_summary()}\n"
            f"Wybrany interfejs: {chosen_ui} ({reason})"
        )
        if sys.stdout is not None:
            print(info_text)
        else:
            show_native_info_box(f"{__app_name__} — Informacje o systemie", info_text)
        return 0

    configure_dpi_awareness()
    set_windows_app_id()

    if chosen_ui == "modern":
        try:
            from kopiaplus.ui.app import run_gui

            run_gui()
            return 0
        except Exception as exc:
            # Bezpieczne przełączenie na interfejs klasyczny (bez polegania na sys.stderr,
            # który w trybie PyInstaller --windowed ma wartość None).
            detail = f"Fallback na tryb klasyczny po błędzie UI nowoczesnego: {exc}\n{traceback.format_exc()}"
            log_startup_issue(detail)
            if sys.stderr is not None:
                try:
                    sys.stderr.write(
                        f"[KopiaPlus] Nie udało się uruchomić interfejsu nowoczesnego ({exc}). "
                        "Uruchamianie trybu klasycznego...\n"
                    )
                except Exception:
                    pass

    try:
        from kopiaplus.ui.app_tk import run_classic_gui

        run_classic_gui()
        return 0
    except Exception as exc:
        log_path = log_startup_issue(
            f"Krytyczny błąd uruchomienia interfejsu klasycznego: {exc}\n{traceback.format_exc()}"
        )
        hint = f"\n\nSzczegóły zapisano w:\n{log_path}" if log_path else ""
        show_native_error_box(
            f"{__app_name__} — Błąd uruchamiania",
            f"Nie udało się uruchomić okna aplikacji KopiaPlus.\n\nPowód: {exc}{hint}",
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
