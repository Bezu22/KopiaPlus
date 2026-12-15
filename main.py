"""Punkt wejścia aplikacji KopiaPlus z automatyczną obsługą starszych i nowszych systemów."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from kopiaplus import __app_name__, __version__
from kopiaplus.compat import (
    configure_dpi_awareness,
    detect_preferred_ui,
    get_system_summary,
    set_windows_app_id,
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
    args = parser.parse_args(argv)

    chosen_ui, reason = detect_preferred_ui(args.ui)
    if args.sysinfo:
        print(f"{__app_name__} {__version__}")
        print(f"System: {get_system_summary()}")
        print(f"Wybrany interfejs: {chosen_ui} ({reason})")
        return 0

    configure_dpi_awareness()
    set_windows_app_id()

    if chosen_ui == "modern":
        try:
            from kopiaplus.ui.app import run_gui

            run_gui()
            return 0
        except Exception as exc:
            # Bezpieczne przełączenie na interfejs klasyczny w razie błędu biblioteki GUI
            sys.stderr.write(
                f"[KopiaPlus] Nie udało się uruchomić interfejsu nowoczesnego ({exc}). "
                "Uruchamianie trybu klasycznego...\n"
            )

    from kopiaplus.ui.app_tk import run_classic_gui

    run_classic_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
