"""Główne okno aplikacji KopiaPlus — stonowany szary motyw, responsywny układ pod wysokie DPI."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Dict, List, Optional, Tuple

import customtkinter as ctk

from kopiaplus import __app_name__, __author__, __copyright__, __version__
from kopiaplus.compat import apply_window_icon, get_resource_path, get_system_summary
from kopiaplus.config import (
    ConfigManager,
    create_drive_marker,
    find_destination_by_marker,
)
from kopiaplus.copier import execute_backup
from kopiaplus.logger import get_logs_dir, write_session_report
from kopiaplus.models import (
    BackupProfile,
    ConflictMode,
    ConflictPromptInfo,
    ConflictResolution,
    CopyProgress,
    CopyResult,
    ScanSummary,
)
from kopiaplus.scanner import scan_folders
from kopiaplus.ui import theme
from kopiaplus.ui.conflict_dialog import ask_conflict_resolution
from kopiaplus.ui.preview_dialog import PreviewDialog
from kopiaplus.utils import (
    format_bytes,
    format_duration,
    format_speed,
    get_free_space_bytes,
    parse_custom_excludes,
    truncate_middle,
    validate_folder_pair,
)

NO_PROFILE_LABEL = "— Wybierz zapisany profil —"


def open_path_in_os(path: Path) -> None:
    """Otwiera plik lub folder w domyślnym programie systemu operacyjnego."""
    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError as exc:
        messagebox.showerror("Nie można otworzyć", f"Nie udało się otworzyć:\n{path}\n\n{exc}")


def _ctk_dpi_scale(window: tk.Misc) -> float:
    try:
        scale = float(ctk.ScalingTracker.get_window_dpi_scaling(window))
        return scale if scale > 0.5 else 1.0
    except Exception:
        return 1.0


class AboutDialog(ctk.CTkToplevel):
    """Okno 'O programie' z wersją, autorem i szybkim dostępem do instrukcji PDF."""

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.title(f"O programie — {__app_name__}")
        self.configure(fg_color=theme.BG_APP)
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        apply_window_icon(self, is_ctk=True)

        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=20, pady=18)

        card = ctk.CTkFrame(
            box,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        card.pack(fill="x", pady=(0, 14))

        ctk.CTkLabel(
            card,
            text=f"{__app_name__}  v{__version__}",
            font=(theme.FONT_FAMILY, 19, "bold"),
            text_color=theme.PRIMARY,
            anchor="w",
        ).pack(fill="x", padx=16, pady=(14, 2))

        ctk.CTkLabel(
            card,
            text=f"Autor: {__author__}   •   {__copyright__}",
            font=(theme.FONT_FAMILY, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkLabel(
            card,
            text=(
                "Bezpieczna i prosta archiwizacja plików 1:1. "
                "Pliki źródłowe są wyłącznie odczytywane, program nigdy nie usuwa "
                "plików z kopii, a każdy zapis odbywa się atomowo."
            ),
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=390,
        ).pack(fill="x", padx=16, pady=(0, 10))

        ctk.CTkLabel(
            card,
            text=f"Środowisko: {get_system_summary()}",
            font=(theme.FONT_FAMILY, 11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 14))

        btns = ctk.CTkFrame(box, fg_color="transparent")
        btns.pack(fill="x")

        manual_path = (
            get_resource_path("INSTRUKCJA_KopiaPlus.pdf")
            or get_resource_path("INSTRUKCJA.md")
        )
        if manual_path is not None:
            ctk.CTkButton(
                btns,
                text="Otwórz instrukcję (PDF)",
                height=34,
                font=(theme.FONT_FAMILY, 12, "bold"),
                fg_color=theme.INFO_BG,
                hover_color="#B8CEE9",
                text_color=theme.INFO,
                border_width=1,
                border_color=theme.INFO_BORDER,
                corner_radius=8,
                command=lambda p=manual_path: open_path_in_os(p),
            ).pack(side="left")

        ctk.CTkButton(
            btns,
            text="Zamknij",
            height=34,
            width=100,
            font=(theme.FONT_FAMILY, 12, "bold"),
            fg_color=theme.NEUTRAL_BTN,
            hover_color=theme.NEUTRAL_BTN_HOVER,
            text_color=theme.NEUTRAL_BTN_TEXT,
            corner_radius=8,
            command=self._close,
        ).pack(side="right")

        self.bind("<Escape>", lambda _e: self._close())
        self.update_idletasks()
        scale = _ctk_dpi_scale(self)
        eff_w = max(480, int(self.winfo_screenwidth() / scale))
        eff_h = max(340, int(self.winfo_screenheight() / scale))
        w = min(460, eff_w - 40)
        h = 265
        x = max(12, (eff_w - w) // 2)
        y = max(12, (eff_h - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _close(self) -> None:
        self.grab_release()
        self.destroy()


class ProfileNameDialog(ctk.CTkToplevel):
    """Proste okno wpisania nazwy profilu w pełnej zgodności z paletą theme.py."""

    def __init__(self, master: tk.Misc, initial_value: str = "") -> None:
        super().__init__(master)
        self.value: Optional[str] = None
        self._var = tk.StringVar(value=initial_value)

        self.title("KopiaPlus — Zapisz profil")
        self.configure(fg_color=theme.BG_APP)
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        apply_window_icon(self, is_ctk=True)

        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=18, pady=16)

        ctk.CTkLabel(
            box,
            text="Podaj czytelną nazwę dla tego profilu:",
            font=(theme.FONT_FAMILY, 13, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        ctk.CTkLabel(
            box,
            text="Np. „Dokumenty -> Dysk USB” albo „Zdjęcia -> Dysk 1TB”",
            font=(theme.FONT_FAMILY, 11),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", pady=(0, 10))

        self._entry = ctk.CTkEntry(
            box,
            textvariable=self._var,
            height=36,
            font=(theme.FONT_FAMILY, 13),
            fg_color=theme.BG_INPUT,
            border_color=theme.BORDER_DEFAULT,
            text_color=theme.TEXT_PRIMARY,
            placeholder_text_color=theme.TEXT_MUTED,
        )
        self._entry.pack(fill="x", pady=(0, 14))
        self._entry.bind("<Return>", lambda _e: self._ok())
        self._entry.bind("<Escape>", lambda _e: self._cancel())

        btns = ctk.CTkFrame(box, fg_color="transparent")
        btns.pack(fill="x")

        ctk.CTkButton(
            btns,
            text="Anuluj",
            height=34,
            width=100,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.NEUTRAL_BTN,
            hover_color=theme.NEUTRAL_BTN_HOVER,
            text_color=theme.NEUTRAL_BTN_TEXT,
            corner_radius=8,
            command=self._cancel,
        ).pack(side="left")

        ctk.CTkButton(
            btns,
            text="Zapisz profil",
            height=34,
            width=130,
            font=(theme.FONT_FAMILY, 12, "bold"),
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            corner_radius=8,
            command=self._ok,
        ).pack(side="right")

        self.update_idletasks()
        scale = _ctk_dpi_scale(self)
        eff_w = max(460, int(self.winfo_screenwidth() / scale))
        eff_h = max(320, int(self.winfo_screenheight() / scale))
        w = min(430, eff_w - 40)
        h = 185
        x = max(12, (eff_w - w) // 2)
        y = max(12, (eff_h - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")
        self._entry.focus_set()

    def _ok(self) -> None:
        cleaned = self._var.get().strip()
        if cleaned:
            self.value = cleaned
        self.grab_release()
        self.destroy()

    def _cancel(self) -> None:
        self.value = None
        self.grab_release()
        self.destroy()


class ModeOptionCard(ctk.CTkFrame):
    """Duża, klikalna karta wyboru trybu traktowania plików."""

    def __init__(
        self,
        master: tk.Misc,
        mode: ConflictMode,
        title: str,
        description: str,
        badge_text: Optional[str] = None,
        badge_bg: str = theme.SUCCESS_BG,
        badge_fg: str = theme.SUCCESS,
        is_warning_mode: bool = False,
        on_select: Any = None,
    ) -> None:
        super().__init__(
            master,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=2,
            border_color=theme.BORDER_DEFAULT,
            cursor="hand2",
        )
        self.mode = mode
        self._is_warning_mode = is_warning_mode
        self._on_select = on_select
        self._disabled = False
        self._selected = False

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(10, 4))

        self._indicator = ctk.CTkLabel(
            header,
            text="○",
            font=(theme.FONT_FAMILY, 16, "bold"),
            text_color=theme.TEXT_MUTED,
            width=22,
        )
        self._indicator.pack(side="left", padx=(0, 6))

        self._title_lbl = ctk.CTkLabel(
            header,
            text=title,
            font=(theme.FONT_FAMILY, 13, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
            justify="left",
        )
        self._title_lbl.pack(side="left", fill="x", expand=True)

        self._badge_lbl: Optional[ctk.CTkLabel] = None
        if badge_text:
            self._badge_lbl = ctk.CTkLabel(
                header,
                text=f" {badge_text} ",
                font=(theme.FONT_FAMILY, 10, "bold"),
                text_color=badge_fg,
                fg_color=badge_bg,
                corner_radius=6,
            )
            self._badge_lbl.pack(side="right", padx=(6, 0))

        self._desc_lbl = ctk.CTkLabel(
            self,
            text=description,
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=340,
        )
        self._desc_lbl.pack(fill="x", padx=(38, 12), pady=(0, 10))

        widgets = [self, header, self._indicator, self._title_lbl, self._desc_lbl]
        if self._badge_lbl is not None:
            widgets.append(self._badge_lbl)
        for w in widgets:
            w.bind("<Button-1>", self._handle_click)

    def _handle_click(self, _event: Any = None) -> None:
        if not self._disabled and self._on_select is not None:
            self._on_select(self.mode)

    def set_wraplength(self, width_px: int) -> None:
        self._desc_lbl.configure(wraplength=max(200, width_px))

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        if selected:
            border = theme.BORDER_WARN if self._is_warning_mode else theme.BORDER_SELECTED
            bg = theme.BG_SELECTED_WARN if self._is_warning_mode else theme.BG_SELECTED
            self.configure(fg_color=bg, border_color=border)
            self._indicator.configure(text="●", text_color=border)
        else:
            self.configure(fg_color=theme.BG_CARD, border_color=theme.BORDER_DEFAULT)
            self._indicator.configure(text="○", text_color=theme.TEXT_MUTED)

    def set_disabled(self, disabled: bool) -> None:
        self._disabled = disabled
        self.configure(cursor="arrow" if disabled else "hand2")


class KopiaPlusApp(ctk.CTk):
    """Główne okno aplikacji desktopowej KopiaPlus (stonowany szary, responsywny pod DPI)."""

    def __init__(self, config_manager: Optional[ConfigManager] = None) -> None:
        # Wymuś stały tryb niezależny od trybu ciemnego/jasnego systemu Windows
        ctk.set_appearance_mode("light")
        super().__init__()

        self.config_manager = config_manager or ConfigManager()
        self.title(f"{__app_name__} v{__version__} — Bezpieczna kopia zapasowa")
        self.configure(fg_color=theme.BG_APP)
        self._configure_dpi_safe_geometry()
        self.protocol("WM_DELETE_WINDOW", self._on_close_app)
        apply_window_icon(self, is_ctk=True)

        # Stan formularza
        self._source_var = tk.StringVar()
        self._dest_var = tk.StringVar()
        self._profile_var = tk.StringVar(value=NO_PROFILE_LABEL)
        self._mode: ConflictMode = ConflictMode.UPDATE_NEWER
        self._ignore_sys_var = tk.BooleanVar(value=True)
        self._verify_sha_var = tk.BooleanVar(value=False)
        self._compare_hash_var = tk.BooleanVar(value=False)
        self._custom_excludes_var = tk.StringVar(value="")
        self._tolerance_var = tk.StringVar(value="2.0")
        self._active_marker_id: Optional[str] = None
        self._active_marker_subpath: str = ""
        self._advanced_open = False

        # Stan operacji w tle
        self._is_busy = False
        self._is_paused = False
        self._cancel_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._ui_queue: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
        self._last_log_path: Optional[Path] = None
        self._last_dest_path: Optional[Path] = None
        self._poll_job_id: Optional[str] = None
        self._mode_cards: Dict[ConflictMode, ModeOptionCard] = {}
        self._mode_card_order: List[ConflictMode] = []
        self._mode_cols = 0

        self._build_ui()
        self._restore_saved_state()

        self._source_var.trace_add("write", lambda *_: self._refresh_validation())
        self._dest_var.trace_add("write", lambda *_: self._refresh_validation())
        self._refresh_validation()
        self._poll_ui_queue()

    def _configure_dpi_safe_geometry(self) -> None:
        """Dopasowuje rozmiar i pozycję okna nawet przy 150%/175% DPI i nietypowych ekranach."""
        scale = _ctk_dpi_scale(self)
        eff_w = max(560, int(self.winfo_screenwidth() / scale))
        eff_h = max(440, int(self.winfo_screenheight() / scale))

        init_w = min(920, eff_w - 44)
        init_h = min(760, eff_h - 76)
        min_w = min(560, init_w)
        min_h = min(420, init_h)

        x = max(10, (eff_w - init_w) // 2)
        y = max(10, (eff_h - init_h) // 2)
        self.geometry(f"{init_w}x{init_h}+{x}+{y}")
        self.minsize(min_w, min_h)

    # ------------------------------------------------------------------
    # Budowa interfejsu
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        # Górny pasek w układzie 2-wierszowym (zawsze czytelny także na wąskich ekranach / 150% DPI)
        top_bar = ctk.CTkFrame(
            self,
            fg_color=theme.BG_HEADER,
            corner_radius=0,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        top_bar.pack(fill="x", side="top")

        top_row1 = ctk.CTkFrame(top_bar, fg_color="transparent")
        top_row1.pack(fill="x", padx=18, pady=(10, 4))

        brand_col = ctk.CTkFrame(top_row1, fg_color="transparent")
        brand_col.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            brand_col,
            text=f"{__app_name__}",
            font=(theme.FONT_FAMILY, 20, "bold"),
            text_color=theme.PRIMARY,
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            brand_col,
            text="Prosta i bezpieczna kopia plików 1:1  •  niczego nie usuwa automatycznie",
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkButton(
            top_row1,
            text="O programie",
            height=34,
            width=104,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.NEUTRAL_BTN,
            hover_color=theme.NEUTRAL_BTN_HOVER,
            text_color=theme.NEUTRAL_BTN_TEXT,
            corner_radius=8,
            command=self._on_about_click,
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            top_row1,
            text="Raporty",
            height=34,
            width=92,
            font=(theme.FONT_FAMILY, 12, "bold"),
            fg_color=theme.INFO_BG,
            hover_color="#B8CEE9",
            text_color=theme.INFO,
            border_width=1,
            border_color=theme.INFO_BORDER,
            corner_radius=8,
            command=lambda: open_path_in_os(get_logs_dir()),
        ).pack(side="right", padx=(10, 0))

        top_row2 = ctk.CTkFrame(top_bar, fg_color="transparent")
        top_row2.pack(fill="x", padx=18, pady=(2, 10))

        ctk.CTkLabel(
            top_row2,
            text="Profil:",
            font=(theme.FONT_FAMILY, 12, "bold"),
            text_color=theme.TEXT_SECONDARY,
        ).pack(side="left", padx=(0, 6))

        self._profile_menu = ctk.CTkOptionMenu(
            top_row2,
            variable=self._profile_var,
            values=[NO_PROFILE_LABEL],
            width=210,
            height=32,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.BG_INPUT,
            button_color=theme.NEUTRAL_BTN,
            button_hover_color=theme.NEUTRAL_BTN_HOVER,
            text_color=theme.TEXT_PRIMARY,
            dropdown_fg_color=theme.BG_CARD,
            dropdown_hover_color=theme.BG_SELECTED,
            dropdown_text_color=theme.TEXT_PRIMARY,
            command=self._on_profile_selected,
        )
        self._profile_menu.pack(side="left", padx=(0, 6))

        self._save_profile_btn = ctk.CTkButton(
            top_row2,
            text="Zapisz profil",
            height=32,
            width=105,
            font=(theme.FONT_FAMILY, 12, "bold"),
            fg_color=theme.NEUTRAL_BTN,
            hover_color=theme.NEUTRAL_BTN_HOVER,
            text_color=theme.NEUTRAL_BTN_TEXT,
            corner_radius=8,
            command=self._on_save_profile,
        )
        self._save_profile_btn.pack(side="left", padx=(0, 6))

        self._delete_profile_btn = ctk.CTkButton(
            top_row2,
            text="Usuń",
            height=32,
            width=62,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.BG_SUBTLE,
            hover_color=theme.DANGER_BG,
            text_color=theme.DANGER,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
            corner_radius=8,
            command=self._on_delete_profile,
        )
        self._delete_profile_btn.pack(side="left")

        # Dyskretna stopka z wersją i autorem przypięta u dołu okna
        footer_bar = ctk.CTkFrame(
            self,
            fg_color=theme.BG_HEADER,
            corner_radius=0,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        footer_bar.pack(fill="x", side="bottom")
        ctk.CTkLabel(
            footer_bar,
            text=f"{__app_name__} v{__version__}   •   Autor: {__author__}",
            font=(theme.FONT_FAMILY, 11),
            text_color=theme.TEXT_MUTED,
            anchor="e",
        ).pack(fill="x", padx=18, pady=4)

        # Główny przewijany obszar roboczy
        self._scroll = ctk.CTkScrollableFrame(
            self,
            fg_color=theme.BG_APP,
            scrollbar_button_color=theme.SCROLLBAR_BG,
            scrollbar_button_hover_color=theme.SCROLLBAR_HOVER,
            corner_radius=0,
        )
        self._scroll.pack(fill="both", expand=True, padx=0, pady=0)

        self._body = ctk.CTkFrame(self._scroll, fg_color="transparent")
        self._body.pack(fill="x", padx=18, pady=14)

        self._build_step1_folders(self._body)
        self._build_step2_modes(self._body)
        self._build_advanced_section(self._body)
        self._build_step3_actions_and_progress(self._body)

        self._body.bind("<Configure>", self._on_body_resize)

    def _on_body_resize(self, event: Any) -> None:
        avail = max(320, int(event.width) - 56)
        self._folder_status_lbl.configure(wraplength=avail)
        self._safe_lbl.configure(wraplength=avail)
        self._relayout_mode_cards(int(event.width))

    def _make_section_card(
        self, parent: tk.Misc, step_num: str, title: str, subtitle: str
    ) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            parent,
            fg_color=theme.BG_CARD,
            corner_radius=14,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        card.pack(fill="x", pady=(0, 12))

        head = ctk.CTkFrame(card, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(12, 8))

        badge = ctk.CTkLabel(
            head,
            text=step_num,
            width=28,
            height=28,
            corner_radius=14,
            fg_color=theme.PRIMARY,
            text_color="#FFFFFF",
            font=(theme.FONT_FAMILY, 13, "bold"),
        )
        badge.pack(side="left", padx=(0, 10), anchor="n")

        text_box = ctk.CTkFrame(head, fg_color="transparent")
        text_box.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            text_box,
            text=title,
            font=(theme.FONT_FAMILY, 15, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
            justify="left",
        ).pack(fill="x")

        ctk.CTkLabel(
            text_box,
            text=subtitle,
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
            justify="left",
        ).pack(fill="x")

        content = ctk.CTkFrame(card, fg_color="transparent")
        content.pack(fill="x", padx=16, pady=(0, 14))
        return content

    def _build_step1_folders(self, parent: tk.Misc) -> None:
        content = self._make_section_card(
            parent,
            step_num="1",
            title="Wybierz foldery",
            subtitle="Wskaż, skąd chcesz skopiować pliki i gdzie zapisać ich kopię (np. dysk zewnętrzny USB).",
        )

        ctk.CTkLabel(
            content,
            text="Skąd kopiować (folder źródłowy):",
            font=(theme.FONT_FAMILY, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        src_row = ctk.CTkFrame(content, fg_color="transparent")
        src_row.pack(fill="x", pady=(0, 10))

        self._source_entry = ctk.CTkEntry(
            src_row,
            textvariable=self._source_var,
            placeholder_text="Np. C:\\Users\\Jan\\Dokumenty",
            height=36,
            font=(theme.FONT_FAMILY, 13),
            fg_color=theme.BG_INPUT,
            border_color=theme.BORDER_DEFAULT,
            text_color=theme.TEXT_PRIMARY,
            placeholder_text_color=theme.TEXT_MUTED,
        )
        self._source_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._browse_src_btn = ctk.CTkButton(
            src_row,
            text="Wybierz folder...",
            height=36,
            width=140,
            font=(theme.FONT_FAMILY, 12, "bold"),
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            corner_radius=8,
            command=self._browse_source,
        )
        self._browse_src_btn.pack(side="right")

        ctk.CTkLabel(
            content,
            text="Dokąd zapisać kopię (folder docelowy / dysk USB):",
            font=(theme.FONT_FAMILY, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        dst_row = ctk.CTkFrame(content, fg_color="transparent")
        dst_row.pack(fill="x", pady=(0, 6))

        self._dest_entry = ctk.CTkEntry(
            dst_row,
            textvariable=self._dest_var,
            placeholder_text="Np. E:\\Kopia_Dokumenty",
            height=36,
            font=(theme.FONT_FAMILY, 13),
            fg_color=theme.BG_INPUT,
            border_color=theme.BORDER_DEFAULT,
            text_color=theme.TEXT_PRIMARY,
            placeholder_text_color=theme.TEXT_MUTED,
        )
        self._dest_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._browse_dst_btn = ctk.CTkButton(
            dst_row,
            text="Wybierz folder...",
            height=36,
            width=140,
            font=(theme.FONT_FAMILY, 12, "bold"),
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            corner_radius=8,
            command=self._browse_dest,
        )
        self._browse_dst_btn.pack(side="right")

        self._folder_status_box = ctk.CTkFrame(
            content, fg_color=theme.BG_SUBTLE, corner_radius=8
        )
        self._folder_status_box.pack(fill="x", pady=(4, 0))

        self._folder_status_lbl = ctk.CTkLabel(
            self._folder_status_box,
            text="Wybierz oba foldery, aby rozpocząć.",
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self._folder_status_lbl.pack(fill="x", padx=12, pady=7)

    def _build_step2_modes(self, parent: tk.Misc) -> None:
        content = self._make_section_card(
            parent,
            step_num="2",
            title="Co zrobić, gdy plik o tej samej nazwie już istnieje w kopii?",
            subtitle="Nowe pliki kopiowane są zawsze. Poniżej zdecyduj, jak traktować pliki już obecne w folderze docelowym.",
        )

        self._mode_grid = ctk.CTkFrame(content, fg_color="transparent")
        self._mode_grid.pack(fill="x")

        cards_spec = [
            (
                ConflictMode.UPDATE_NEWER,
                "Aktualizuj tylko nowe i zmienione",
                ConflictMode.UPDATE_NEWER.short_description_pl,
                "ZALECANE",
                theme.SUCCESS_BG,
                theme.SUCCESS,
                False,
            ),
            (
                ConflictMode.SKIP_EXISTING,
                "Tylko nowe pliki (nigdy nie nadpisuj)",
                ConflictMode.SKIP_EXISTING.short_description_pl,
                "BEZ NADPISYWANIA",
                theme.INFO_BG,
                theme.INFO,
                False,
            ),
            (
                ConflictMode.ASK_USER,
                "Pytaj mnie za każdym razem",
                ConflictMode.ASK_USER.short_description_pl,
                "PEŁNA KONTROLA",
                theme.BG_SUBTLE,
                theme.TEXT_SECONDARY,
                False,
            ),
            (
                ConflictMode.OVERWRITE_ALL,
                "Zastąp wszystkie pliki",
                ConflictMode.OVERWRITE_ALL.short_description_pl,
                "NADPISUJE",
                theme.WARNING_BG,
                theme.WARNING,
                True,
            ),
        ]

        for mode, title, desc, badge, b_bg, b_fg, is_warn in cards_spec:
            card = ModeOptionCard(
                self._mode_grid,
                mode=mode,
                title=title,
                description=desc,
                badge_text=badge,
                badge_bg=b_bg,
                badge_fg=b_fg,
                is_warning_mode=is_warn,
                on_select=self._select_mode,
            )
            self._mode_cards[mode] = card
            self._mode_card_order.append(mode)

        self._relayout_mode_cards(840)
        self._select_mode(ConflictMode.UPDATE_NEWER)

    def _relayout_mode_cards(self, body_width: int) -> None:
        """Przełącza karty trybów między układem 2-kolumnowym a 1-kolumnowym na wąskich ekranach."""
        target_cols = 2 if body_width >= 700 else 1
        card_wrap = (
            max(220, (body_width - 140) // 2) if target_cols == 2 else max(240, body_width - 110)
        )
        for card in self._mode_cards.values():
            card.set_wraplength(card_wrap)

        if target_cols == self._mode_cols:
            return
        self._mode_cols = target_cols

        for card in self._mode_cards.values():
            card.grid_forget()

        if target_cols == 2:
            self._mode_grid.grid_columnconfigure(0, weight=1, uniform="mode_col")
            self._mode_grid.grid_columnconfigure(1, weight=1, uniform="mode_col")
            for idx, mode in enumerate(self._mode_card_order):
                r, c = divmod(idx, 2)
                self._mode_cards[mode].grid(
                    row=r,
                    column=c,
                    sticky="nsew",
                    padx=(0, 5) if c == 0 else (5, 0),
                    pady=(0, 8) if r == 0 else (0, 0),
                )
        else:
            self._mode_grid.grid_columnconfigure(0, weight=1, uniform="mode_col")
            self._mode_grid.grid_columnconfigure(1, weight=0, uniform="")
            for idx, mode in enumerate(self._mode_card_order):
                self._mode_cards[mode].grid(
                    row=idx,
                    column=0,
                    sticky="nsew",
                    padx=0,
                    pady=(0, 8) if idx < len(self._mode_card_order) - 1 else (0, 0),
                )

    def _build_advanced_section(self, parent: tk.Misc) -> None:
        wrapper = ctk.CTkFrame(
            parent,
            fg_color=theme.BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        wrapper.pack(fill="x", pady=(0, 12))

        self._adv_toggle_btn = ctk.CTkButton(
            wrapper,
            text="▸  Dodatkowe ustawienia (filtry, weryfikacja SHA-256, rozpoznawanie dysku USB)",
            anchor="w",
            height=38,
            font=(theme.FONT_FAMILY, 12, "bold"),
            fg_color="transparent",
            hover_color=theme.BG_SUBTLE,
            text_color=theme.TEXT_SECONDARY,
            corner_radius=10,
            command=self._toggle_advanced,
        )
        self._adv_toggle_btn.pack(fill="x", padx=8, pady=4)

        self._adv_panel = ctk.CTkFrame(wrapper, fg_color="transparent")

        self._chk_ignore_sys = ctk.CTkCheckBox(
            self._adv_panel,
            text="Pomijaj pliki tymczasowe i systemowe (zalecane: ~$*, Thumbs.db, desktop.ini)",
            variable=self._ignore_sys_var,
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_PRIMARY,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            border_color=theme.BORDER_DEFAULT,
            checkmark_color="#FFFFFF",
        )
        self._chk_ignore_sys.pack(anchor="w", pady=(4, 8))

        self._chk_verify_sha = ctk.CTkCheckBox(
            self._adv_panel,
            text="Sprawdzaj poprawność zapisu każdego pliku sumą SHA-256 (wolniejsze, maksymalna pewność)",
            variable=self._verify_sha_var,
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_PRIMARY,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            border_color=theme.BORDER_DEFAULT,
            checkmark_color="#FFFFFF",
        )
        self._chk_verify_sha.pack(anchor="w", pady=(0, 8))

        self._chk_compare_hash = ctk.CTkCheckBox(
            self._adv_panel,
            text="W trybie aktualizacji sprawdzaj treść pliku (SHA-256), nawet gdy data i rozmiar są identyczne",
            variable=self._compare_hash_var,
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_PRIMARY,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            border_color=theme.BORDER_DEFAULT,
            checkmark_color="#FFFFFF",
        )
        self._chk_compare_hash.pack(anchor="w", pady=(0, 10))

        ctk.CTkLabel(
            self._adv_panel,
            text="Dodatkowe wykluczenia (po przecinku, np. *.bak, temp, cache):",
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        self._excludes_entry = ctk.CTkEntry(
            self._adv_panel,
            textvariable=self._custom_excludes_var,
            placeholder_text="np. *.bak, *.tmp, cache",
            height=32,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.BG_INPUT,
            border_color=theme.BORDER_DEFAULT,
            text_color=theme.TEXT_PRIMARY,
            placeholder_text_color=theme.TEXT_MUTED,
        )
        self._excludes_entry.pack(fill="x", pady=(0, 10))

        tol_row = ctk.CTkFrame(self._adv_panel, fg_color="transparent")
        tol_row.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(
            tol_row,
            text="Tolerancja czasu (s, dla dysków FAT32/exFAT):",
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
        ).pack(side="left", padx=(0, 8))

        self._tol_entry = ctk.CTkEntry(
            tol_row,
            textvariable=self._tolerance_var,
            width=64,
            height=32,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.BG_INPUT,
            border_color=theme.BORDER_DEFAULT,
            text_color=theme.TEXT_PRIMARY,
        )
        self._tol_entry.pack(side="left")

        self._tag_usb_btn = ctk.CTkButton(
            self._adv_panel,
            text="Oznacz dysk docelowy (rozpoznawanie USB przy zmianie litery)",
            height=34,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.INFO_BG,
            hover_color="#B8CEE9",
            text_color=theme.INFO,
            border_width=1,
            border_color=theme.INFO_BORDER,
            corner_radius=8,
            command=self._on_tag_usb_drive,
        )
        self._tag_usb_btn.pack(anchor="w", pady=(2, 4))

    def _build_step3_actions_and_progress(self, parent: tk.Misc) -> None:
        content = self._make_section_card(
            parent,
            step_num="3",
            title="Sprawdź i uruchom kopiowanie",
            subtitle="Możesz najpierw uruchomić bezpieczny podgląd (bez kopiowania), albo od razu rozpocząć archiwizację.",
        )

        safe_bar = ctk.CTkFrame(
            content,
            fg_color=theme.SUCCESS_BG,
            corner_radius=8,
            border_width=1,
            border_color=theme.SUCCESS_BORDER,
        )
        safe_bar.pack(fill="x", pady=(0, 12))
        self._safe_lbl = ctk.CTkLabel(
            safe_bar,
            text=(
                "Bezpieczeństwo danych: KopiaPlus nigdy nie kasuje plików z folderu docelowego. "
                "Każdy plik jest zapisywany atomowo — nagłe odłączenie dysku nie uszkodzi starej kopii."
            ),
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.SUCCESS,
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self._safe_lbl.pack(fill="x", padx=12, pady=8)

        # Przyciski główne w elastycznej 2-kolumnowej siatce (nie wychodzą poza ekran przy 150% DPI)
        action_grid = ctk.CTkFrame(content, fg_color="transparent")
        action_grid.pack(fill="x", pady=(0, 10))
        action_grid.grid_columnconfigure((0, 1), weight=1, uniform="act")

        self._preview_btn = ctk.CTkButton(
            action_grid,
            text="Sprawdź przed kopiowaniem (Podgląd)",
            height=44,
            font=(theme.FONT_FAMILY, 13, "bold"),
            fg_color=theme.INFO_BG,
            hover_color="#B8CEE9",
            text_color=theme.INFO,
            border_width=1,
            border_color=theme.INFO_BORDER,
            corner_radius=10,
            command=self._on_preview_click,
        )
        self._preview_btn.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self._start_btn = ctk.CTkButton(
            action_grid,
            text="Rozpocznij kopiowanie",
            height=44,
            font=(theme.FONT_FAMILY, 13, "bold"),
            fg_color=theme.SUCCESS_BTN,
            hover_color=theme.SUCCESS_BTN_HOVER,
            text_color="#FFFFFF",
            corner_radius=10,
            command=self._on_start_click,
        )
        self._start_btn.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        # Osobny wiersz sterowania aktywną operacją (Wstrzymaj / Przerwij)
        self._run_controls_row = ctk.CTkFrame(content, fg_color="transparent")
        self._run_controls_row.grid_columnconfigure((0, 1), weight=1, uniform="ctrl")

        self._pause_btn = ctk.CTkButton(
            self._run_controls_row,
            text="Wstrzymaj",
            height=38,
            font=(theme.FONT_FAMILY, 13, "bold"),
            fg_color=theme.NEUTRAL_BTN,
            hover_color=theme.NEUTRAL_BTN_HOVER,
            text_color=theme.NEUTRAL_BTN_TEXT,
            corner_radius=10,
            command=self._on_pause_toggle,
        )

        self._cancel_btn = ctk.CTkButton(
            self._run_controls_row,
            text="Przerwij",
            height=38,
            font=(theme.FONT_FAMILY, 13, "bold"),
            fg_color=theme.DANGER_BTN,
            hover_color=theme.DANGER_BTN_HOVER,
            text_color="#FFFFFF",
            corner_radius=10,
            command=self._on_cancel_click,
        )

        # Panel postępu
        prog_box = ctk.CTkFrame(
            content,
            fg_color=theme.BG_SUBTLE,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        prog_box.pack(fill="x")

        prog_head = ctk.CTkFrame(prog_box, fg_color="transparent")
        prog_head.pack(fill="x", padx=14, pady=(10, 4))

        self._status_lbl = ctk.CTkLabel(
            prog_head,
            text="Gotowy do pracy",
            font=(theme.FONT_FAMILY, 13, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._status_lbl.pack(side="left", fill="x", expand=True)

        self._percent_lbl = ctk.CTkLabel(
            prog_head,
            text="0%",
            font=(theme.FONT_FAMILY, 13, "bold"),
            text_color=theme.PRIMARY,
            anchor="e",
        )
        self._percent_lbl.pack(side="right")

        self._progress_bar = ctk.CTkProgressBar(
            prog_box,
            height=14,
            corner_radius=7,
            fg_color=theme.BORDER_DEFAULT,
            progress_color=theme.PRIMARY,
        )
        self._progress_bar.pack(fill="x", padx=14, pady=(2, 8))
        self._progress_bar.set(0.0)

        self._metrics_lbl = ctk.CTkLabel(
            prog_box,
            text="Prędkość: —   •   Pozostały czas: —   •   Dane: 0 B / 0 B",
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        )
        self._metrics_lbl.pack(fill="x", padx=14, pady=(0, 3))

        self._current_file_lbl = ctk.CTkLabel(
            prog_box,
            text="Bieżący plik: —",
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        self._current_file_lbl.pack(fill="x", padx=14, pady=(0, 6))

        self._counters_lbl = ctk.CTkLabel(
            prog_box,
            text="Nowe: 0   |   Zastąpione: 0   |   Pominięte: 0   |   Błędy: 0",
            font=(theme.FONT_FAMILY, 12, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._counters_lbl.pack(fill="x", padx=14, pady=(0, 8))

        self._post_btns_row = ctk.CTkFrame(prog_box, fg_color="transparent")
        self._open_report_btn = ctk.CTkButton(
            self._post_btns_row,
            text="Otwórz raport",
            height=32,
            font=(theme.FONT_FAMILY, 12, "bold"),
            fg_color=theme.INFO_BG,
            hover_color="#B8CEE9",
            text_color=theme.INFO,
            border_width=1,
            border_color=theme.INFO_BORDER,
            corner_radius=8,
            command=self._on_open_report,
        )
        self._open_dest_btn = ctk.CTkButton(
            self._post_btns_row,
            text="Otwórz folder docelowy",
            height=32,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.NEUTRAL_BTN,
            hover_color=theme.NEUTRAL_BTN_HOVER,
            text_color=theme.NEUTRAL_BTN_TEXT,
            corner_radius=8,
            command=self._on_open_dest,
        )

    # ------------------------------------------------------------------
    # Obsługa formularza, profili i walidacji
    # ------------------------------------------------------------------
    def _select_mode(self, mode: ConflictMode) -> None:
        self._mode = mode
        for m, card in self._mode_cards.items():
            card.set_selected(m == mode)

    def _toggle_advanced(self) -> None:
        self._advanced_open = not self._advanced_open
        if self._advanced_open:
            self._adv_toggle_btn.configure(
                text="▾  Dodatkowe ustawienia (filtry, weryfikacja SHA-256, rozpoznawanie dysku USB)"
            )
            self._adv_panel.pack(fill="x", padx=16, pady=(0, 12))
        else:
            self._adv_toggle_btn.configure(
                text="▸  Dodatkowe ustawienia (filtry, weryfikacja SHA-256, rozpoznawanie dysku USB)"
            )
            self._adv_panel.pack_forget()

    def _browse_source(self) -> None:
        initial = self._source_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(
            title="Wybierz folder źródłowy (skąd kopiować pliki)",
            initialdir=initial if Path(initial).exists() else str(Path.home()),
        )
        if chosen:
            self._source_var.set(str(Path(chosen)))

    def _browse_dest(self) -> None:
        initial = self._dest_var.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(
            title="Wybierz folder docelowy (dokąd zapisać kopię)",
            initialdir=initial if Path(initial).exists() else str(Path.home()),
        )
        if chosen:
            self._dest_var.set(str(Path(chosen)))
            self._active_marker_id = None
            self._active_marker_subpath = ""

    def _get_time_tolerance(self) -> float:
        raw = self._tolerance_var.get().strip().replace(",", ".")
        try:
            return max(0.0, float(raw))
        except ValueError:
            return 2.0

    def _refresh_validation(self) -> None:
        src = self._source_var.get().strip()
        dst = self._dest_var.get().strip()

        if not src and not dst:
            self._folder_status_box.configure(fg_color=theme.BG_SUBTLE)
            self._folder_status_lbl.configure(
                text="Wskaż folder źródłowy oraz folder docelowy, aby odblokować podgląd i kopiowanie.",
                text_color=theme.TEXT_SECONDARY,
            )
            self._set_action_buttons_ready(False)
            return

        ok, msg = validate_folder_pair(src, dst)
        if not ok:
            self._folder_status_box.configure(fg_color=theme.DANGER_BG)
            self._folder_status_lbl.configure(text=f"Uwaga: {msg}", text_color=theme.DANGER)
            self._set_action_buttons_ready(False)
            return

        dst_path = Path(dst)
        free = get_free_space_bytes(dst_path)
        parts: List[str] = ["Ścieżki są poprawne."]
        if free is not None:
            parts.append(f"Wolne miejsce na dysku docelowym: {format_bytes(free)}.")
        if not dst_path.exists():
            parts.append("Folder docelowy zostanie utworzony automatycznie.")

        self._folder_status_box.configure(fg_color=theme.SUCCESS_BG)
        self._folder_status_lbl.configure(
            text="  •  ".join(parts),
            text_color=theme.SUCCESS,
        )
        self._set_action_buttons_ready(True)

    def _set_action_buttons_ready(self, ready: bool) -> None:
        if self._is_busy:
            return
        state = "normal" if ready else "disabled"
        self._preview_btn.configure(state=state)
        self._start_btn.configure(state=state)

    def _refresh_profile_dropdown(self) -> None:
        names = [NO_PROFILE_LABEL] + [p.name for p in self.config_manager.profiles]
        self._profile_menu.configure(values=names)
        if self._profile_var.get() not in names:
            self._profile_var.set(NO_PROFILE_LABEL)

    def _restore_saved_state(self) -> None:
        self._refresh_profile_dropdown()
        last_prof = self.config_manager.last_profile_name
        if last_prof and self.config_manager.get_profile(last_prof):
            self._profile_var.set(last_prof)
            prof = self.config_manager.get_profile(last_prof)
            if prof is not None:
                self._apply_profile(prof)
            return

        st = self.config_manager.last_state
        if not st:
            return
        self._source_var.set(str(st.get("source_dir", "")))
        self._dest_var.set(str(st.get("dest_dir", "")))
        try:
            self._select_mode(ConflictMode(st.get("conflict_mode", ConflictMode.UPDATE_NEWER.value)))
        except ValueError:
            self._select_mode(ConflictMode.UPDATE_NEWER)
        self._ignore_sys_var.set(bool(st.get("ignore_system_files", True)))
        self._verify_sha_var.set(bool(st.get("verify_after_copy", False)))
        self._compare_hash_var.set(bool(st.get("compare_hash_on_same_meta", False)))
        self._custom_excludes_var.set(str(st.get("custom_excludes_raw", "")))
        self._tolerance_var.set(str(st.get("time_tolerance_sec", "2.0")))
        self._active_marker_id = st.get("marker_id") or None
        self._active_marker_subpath = str(st.get("marker_relative_subpath", ""))
        self._try_rediscover_usb_marker()

    def _current_state_dict(self) -> Dict[str, Any]:
        return {
            "source_dir": self._source_var.get().strip(),
            "dest_dir": self._dest_var.get().strip(),
            "conflict_mode": self._mode.value,
            "ignore_system_files": bool(self._ignore_sys_var.get()),
            "verify_after_copy": bool(self._verify_sha_var.get()),
            "compare_hash_on_same_meta": bool(self._compare_hash_var.get()),
            "custom_excludes_raw": self._custom_excludes_var.get().strip(),
            "time_tolerance_sec": self._get_time_tolerance(),
            "marker_id": self._active_marker_id,
            "marker_relative_subpath": self._active_marker_subpath,
        }

    def _apply_profile(self, profile: BackupProfile) -> None:
        self._source_var.set(profile.source_dir)
        self._dest_var.set(profile.dest_dir)
        self._select_mode(profile.conflict_mode)
        self._ignore_sys_var.set(profile.ignore_system_files)
        self._verify_sha_var.set(profile.verify_after_copy)
        self._compare_hash_var.set(profile.compare_hash_on_same_meta)
        self._custom_excludes_var.set(", ".join(profile.custom_excludes))
        self._tolerance_var.set(str(profile.time_tolerance_sec))
        self._active_marker_id = profile.marker_id
        self._active_marker_subpath = profile.marker_relative_subpath
        self._try_rediscover_usb_marker(profile_name=profile.name)
        self._refresh_validation()

    def _try_rediscover_usb_marker(self, profile_name: Optional[str] = None) -> None:
        if not self._active_marker_id:
            return
        current_dst = Path(self._dest_var.get().strip()) if self._dest_var.get().strip() else None
        drive_missing = (
            current_dst is not None
            and bool(current_dst.drive)
            and not Path(current_dst.drive + "\\").exists()
        )
        if drive_missing or current_dst is None:
            found = find_destination_by_marker(
                self._active_marker_id, self._active_marker_subpath
            )
            if found is not None and str(found) != str(current_dst):
                self._dest_var.set(str(found))
                messagebox.showinfo(
                    "Rozpoznano dysk USB",
                    f"Twój oznaczony dysk docelowy został podłączony pod inną literą.\n\n"
                    f"Ścieżka docelowa została automatycznie zaktualizowana na:\n{found}",
                    parent=self,
                )
                if profile_name:
                    prof = self.config_manager.get_profile(profile_name)
                    if prof:
                        prof.dest_dir = str(found)
                        self.config_manager.upsert_profile(prof)

    def _on_profile_selected(self, choice: str) -> None:
        if choice == NO_PROFILE_LABEL:
            self.config_manager.last_profile_name = None
            self.config_manager.save()
            return
        profile = self.config_manager.get_profile(choice)
        if profile:
            self.config_manager.last_profile_name = profile.name
            self.config_manager.save()
            self._apply_profile(profile)

    def _on_save_profile(self) -> None:
        src = self._source_var.get().strip()
        dst = self._dest_var.get().strip()
        if not src or not dst:
            messagebox.showwarning(
                "Brak folderów",
                "Najpierw wybierz folder źródłowy i docelowy, a potem zapisz profil.",
                parent=self,
            )
            return

        current_name = self._profile_var.get()
        initial = "" if current_name == NO_PROFILE_LABEL else current_name
        dlg = ProfileNameDialog(self, initial_value=initial)
        self.wait_window(dlg)
        if not dlg.value:
            return
        clean_name = dlg.value

        profile = BackupProfile(
            name=clean_name,
            source_dir=src,
            dest_dir=dst,
            conflict_mode=self._mode,
            ignore_system_files=bool(self._ignore_sys_var.get()),
            custom_excludes=parse_custom_excludes(self._custom_excludes_var.get()),
            verify_after_copy=bool(self._verify_sha_var.get()),
            compare_hash_on_same_meta=bool(self._compare_hash_var.get()),
            time_tolerance_sec=self._get_time_tolerance(),
            marker_id=self._active_marker_id,
            marker_relative_subpath=self._active_marker_subpath,
        )
        self.config_manager.upsert_profile(profile)
        self._refresh_profile_dropdown()
        self._profile_var.set(clean_name)
        messagebox.showinfo(
            "Profil zapisany",
            f"Zapisano profil „{clean_name}”.\nNastępnym razem możesz go wybrać jednym kliknięciem.",
            parent=self,
        )

    def _on_delete_profile(self) -> None:
        selected = self._profile_var.get()
        if selected == NO_PROFILE_LABEL:
            messagebox.showinfo(
                "Brak wybranego profilu",
                "Wybierz z listy profil, który chcesz usunąć.",
                parent=self,
            )
            return
        if messagebox.askyesno(
            "Usunąć profil?",
            f"Czy na pewno chcesz usunąć zapisany profil „{selected}”?\n"
            "(Same pliki na dysku pozostaną nietknięte.)",
            parent=self,
        ):
            self.config_manager.delete_profile(selected)
            self._profile_var.set(NO_PROFILE_LABEL)
            self._refresh_profile_dropdown()

    def _on_tag_usb_drive(self) -> None:
        dst = self._dest_var.get().strip()
        if not dst:
            messagebox.showwarning(
                "Wybierz folder docelowy",
                "Najpierw wskaż folder docelowy na dysku, który chcesz oznaczyć.",
                parent=self,
            )
            return
        dst_path = Path(dst)
        try:
            label = self._profile_var.get()
            if label == NO_PROFILE_LABEL:
                label = "Dysk kopii KopiaPlus"
            marker_id, rel_subpath = create_drive_marker(dst_path, label=label)
        except OSError as exc:
            messagebox.showerror(
                "Nie udało się oznaczyć dysku",
                f"Nie można zapisać pliku-znacznika na dysku docelowym:\n{exc}",
                parent=self,
            )
            return

        self._active_marker_id = marker_id
        self._active_marker_subpath = rel_subpath
        selected = self._profile_var.get()
        if selected != NO_PROFILE_LABEL:
            prof = self.config_manager.get_profile(selected)
            if prof:
                prof.marker_id = marker_id
                prof.marker_relative_subpath = rel_subpath
                self.config_manager.upsert_profile(prof)

        messagebox.showinfo(
            "Dysk został oznaczony",
            "Zapisano plik-znacznik na dysku docelowym.\n\n"
            "Gdy zapiszesz profil, KopiaPlus automatycznie odnajdzie ten dysk USB "
            "nawet wtedy, gdy Windows przypisze mu inną literę dysku.",
            parent=self,
        )

    # ------------------------------------------------------------------
    # Uruchamianie skanowania (Podgląd) i kopiowania
    # ------------------------------------------------------------------
    def _set_busy(self, busy: bool, allow_pause: bool = False) -> None:
        self._is_busy = busy
        state = "disabled" if busy else "normal"

        self._source_entry.configure(state=state)
        self._dest_entry.configure(state=state)
        self._browse_src_btn.configure(state=state)
        self._browse_dst_btn.configure(state=state)
        self._profile_menu.configure(state=state)
        self._save_profile_btn.configure(state=state)
        self._delete_profile_btn.configure(state=state)
        self._chk_ignore_sys.configure(state=state)
        self._chk_verify_sha.configure(state=state)
        self._chk_compare_hash.configure(state=state)
        self._excludes_entry.configure(state=state)
        self._tol_entry.configure(state=state)
        self._tag_usb_btn.configure(state=state)

        for card in self._mode_cards.values():
            card.set_disabled(busy)

        if busy:
            self._preview_btn.configure(state="disabled")
            self._start_btn.configure(state="disabled")
            self._post_btns_row.pack_forget()
            self._pause_btn.grid_forget()
            self._cancel_btn.grid_forget()
            self._run_controls_row.pack(fill="x", pady=(0, 10))
            if allow_pause:
                self._pause_btn.configure(text="Wstrzymaj")
                self._pause_btn.grid(row=0, column=0, sticky="ew", padx=(0, 5))
                self._cancel_btn.grid(row=0, column=1, sticky="ew", padx=(5, 0))
            else:
                self._cancel_btn.grid(row=0, column=0, columnspan=2, sticky="ew")
        else:
            self._run_controls_row.pack_forget()
            self._is_paused = False
            self._pause_event.set()
            self._refresh_validation()

    def _on_preview_click(self) -> None:
        ok, msg = validate_folder_pair(self._source_var.get(), self._dest_var.get())
        if not ok:
            messagebox.showwarning("Sprawdź wybrane foldery", msg, parent=self)
            return

        self.config_manager.save_last_state(self._current_state_dict())
        self._cancel_event.clear()
        self._pause_event.set()
        self._set_busy(True, allow_pause=False)
        self._progress_bar.configure(mode="indeterminate")
        self._progress_bar.start()
        self._status_lbl.configure(
            text="Skanowanie folderów (podgląd zmian)...", text_color=theme.PRIMARY
        )
        self._percent_lbl.configure(text="Skanowanie")
        self._metrics_lbl.configure(text="Trwa analizowanie plików — nic jeszcze nie jest kopiowane.")
        self._current_file_lbl.configure(text="Bieżący plik: —")

        params = self._collect_run_params()
        thread = threading.Thread(
            target=self._worker_scan_only, args=(params,), daemon=True
        )
        thread.start()

    def _on_start_click(self) -> None:
        ok, msg = validate_folder_pair(self._source_var.get(), self._dest_var.get())
        if not ok:
            messagebox.showwarning("Sprawdź wybrane foldery", msg, parent=self)
            return

        if self._mode == ConflictMode.OVERWRITE_ALL:
            confirmed = messagebox.askyesno(
                "Potwierdź nadpisywanie plików",
                "Wybrano tryb „Zastąp wszystkie pliki”.\n\n"
                "Wszystkie istniejące pliki o tej samej nazwie w folderze docelowym "
                "zostaną zastąpione wersją ze źródła.\n\n"
                "Czy na pewno chcesz kontynuować?",
                parent=self,
            )
            if not confirmed:
                return

        self._start_backup_pipeline(precomputed_plan=None)

    def _start_backup_pipeline(self, precomputed_plan: Optional[ScanSummary]) -> None:
        self.config_manager.save_last_state(self._current_state_dict())
        self._cancel_event.clear()
        self._pause_event.set()
        self._is_paused = False
        self._set_busy(True, allow_pause=True)

        self._progress_bar.stop()
        self._progress_bar.configure(mode="determinate", progress_color=theme.PRIMARY)
        self._progress_bar.set(0.0)
        self._percent_lbl.configure(text="0%")
        self._status_lbl.configure(
            text=(
                "Przygotowywanie kopiowania..."
                if precomputed_plan is not None
                else "Skanowanie folderów przed kopiowaniem..."
            ),
            text_color=theme.PRIMARY,
        )
        self._counters_lbl.configure(
            text="Nowe: 0   |   Zastąpione: 0   |   Pominięte: 0   |   Błędy: 0"
        )

        params = self._collect_run_params()
        thread = threading.Thread(
            target=self._worker_run_backup,
            args=(params, precomputed_plan),
            daemon=True,
        )
        thread.start()

    def _collect_run_params(self) -> Dict[str, Any]:
        profile_name = self._profile_var.get()
        return {
            "source_dir": Path(self._source_var.get().strip()),
            "dest_dir": Path(self._dest_var.get().strip()),
            "mode": self._mode,
            "ignore_system_files": bool(self._ignore_sys_var.get()),
            "custom_excludes": parse_custom_excludes(self._custom_excludes_var.get()),
            "verify_after_copy": bool(self._verify_sha_var.get()),
            "compare_hash_on_same_meta": bool(self._compare_hash_var.get()),
            "time_tolerance_sec": self._get_time_tolerance(),
            "profile_name": None if profile_name == NO_PROFILE_LABEL else profile_name,
        }

    def _on_pause_toggle(self) -> None:
        if not self._is_busy:
            return
        self._is_paused = not self._is_paused
        if self._is_paused:
            self._pause_event.clear()
            self._pause_btn.configure(text="Wznów")
            self._status_lbl.configure(text="Kopiowanie wstrzymane", text_color=theme.WARNING)
        else:
            self._pause_event.set()
            self._pause_btn.configure(text="Wstrzymaj")
            self._status_lbl.configure(text="Wznawianie kopiowania...", text_color=theme.PRIMARY)

    def _on_cancel_click(self) -> None:
        if not self._is_busy:
            return
        if messagebox.askyesno(
            "Przerwać operację?",
            "Czy na pewno chcesz przerwać bieżącą operację?\n"
            "Dotychczas skopiowane pliki pozostaną bezpieczne i nienaruszone.",
            parent=self,
        ):
            self._cancel_event.set()
            self._pause_event.set()
            self._status_lbl.configure(text="Przerywanie...", text_color=theme.DANGER)

    # ------------------------------------------------------------------
    # Wątki robocze (Worker Threads)
    # ------------------------------------------------------------------
    def _worker_scan_only(self, params: Dict[str, Any]) -> None:
        try:
            summary = scan_folders(
                source_dir=params["source_dir"],
                dest_dir=params["dest_dir"],
                mode=params["mode"],
                ignore_system_files=params["ignore_system_files"],
                custom_excludes=params["custom_excludes"],
                time_tolerance_sec=params["time_tolerance_sec"],
                compare_hash_on_same_meta=params["compare_hash_on_same_meta"],
                cancel_event=self._cancel_event,
                on_progress=lambda cnt, rel: self._ui_queue.put(("scan_progress", (cnt, rel))),
            )
            self._ui_queue.put(("scan_done", (summary, self._cancel_event.is_set())))
        except Exception as exc:
            self._ui_queue.put(("worker_error", str(exc)))

    def _worker_run_backup(
        self, params: Dict[str, Any], precomputed_plan: Optional[ScanSummary]
    ) -> None:
        try:
            plan = precomputed_plan
            if plan is None:
                plan = scan_folders(
                    source_dir=params["source_dir"],
                    dest_dir=params["dest_dir"],
                    mode=params["mode"],
                    ignore_system_files=params["ignore_system_files"],
                    custom_excludes=params["custom_excludes"],
                    time_tolerance_sec=params["time_tolerance_sec"],
                    compare_hash_on_same_meta=params["compare_hash_on_same_meta"],
                    cancel_event=self._cancel_event,
                    on_progress=lambda cnt, rel: self._ui_queue.put(
                        ("scan_progress", (cnt, rel))
                    ),
                )
                if self._cancel_event.is_set():
                    self._ui_queue.put(("backup_cancelled_during_scan", None))
                    return

                if plan.has_enough_space is False:
                    resp_q: "queue.Queue[bool]" = queue.Queue(maxsize=1)
                    self._ui_queue.put(("low_space_prompt", (plan, resp_q)))
                    proceed = resp_q.get()
                    if not proceed:
                        self._ui_queue.put(("backup_cancelled_during_scan", None))
                        return

            def resolve_conflict_on_ui(info: ConflictPromptInfo) -> ConflictResolution:
                resp_q: "queue.Queue[ConflictResolution]" = queue.Queue(maxsize=1)
                self._ui_queue.put(("conflict_prompt", (info, resp_q)))
                return resp_q.get()

            result = execute_backup(
                plan=plan,
                verify_after_copy=params["verify_after_copy"],
                time_tolerance_sec=params["time_tolerance_sec"],
                conflict_resolver=resolve_conflict_on_ui,
                progress_callback=lambda prog: self._ui_queue.put(("copy_progress", prog)),
                cancel_event=self._cancel_event,
                pause_event=self._pause_event,
            )

            try:
                write_session_report(result, profile_name=params["profile_name"])
            except OSError:
                pass

            self._ui_queue.put(("backup_done", result))
        except Exception as exc:
            self._ui_queue.put(("worker_error", str(exc)))

    # ------------------------------------------------------------------
    # Obsługa komunikatów z kolejki w wątku UI
    # ------------------------------------------------------------------
    def _poll_ui_queue(self) -> None:
        if not self.winfo_exists():
            return
        try:
            while True:
                event_type, payload = self._ui_queue.get_nowait()
                self._handle_ui_event(event_type, payload)
        except queue.Empty:
            pass
        self._poll_job_id = self.after(50, self._poll_ui_queue)

    def _handle_ui_event(self, event_type: str, payload: Any) -> None:
        if event_type == "scan_progress":
            cnt, rel = payload
            self._status_lbl.configure(
                text=f"Skanowanie folderów... znaleziono plików: {cnt}",
                text_color=theme.PRIMARY,
            )
            if rel:
                self._current_file_lbl.configure(
                    text=f"Sprawdzanie: {truncate_middle(rel, 64)}"
                )

        elif event_type == "scan_done":
            summary, cancelled = payload
            self._progress_bar.stop()
            self._progress_bar.configure(mode="determinate")
            self._progress_bar.set(0.0)
            self._set_busy(False)
            if cancelled:
                self._status_lbl.configure(text="Skanowanie przerwane", text_color=theme.WARNING)
                self._percent_lbl.configure(text="—")
                return

            self._status_lbl.configure(text="Podgląd gotowy", text_color=theme.TEXT_PRIMARY)
            self._percent_lbl.configure(text="Podgląd")
            self._metrics_lbl.configure(
                text=(
                    f"Do skopiowania: {summary.planned_transfer_count} plików "
                    f"({format_bytes(summary.planned_transfer_bytes)})  •  "
                    f"Pominięte: {summary.skip_count}"
                )
            )
            self._current_file_lbl.configure(text="Bieżący plik: —")

            dialog = PreviewDialog(self, summary)
            self.wait_window(dialog)
            if dialog.start_confirmed:
                self._start_backup_pipeline(precomputed_plan=summary)

        elif event_type == "low_space_prompt":
            plan, resp_q = payload
            proceed = messagebox.askyesno(
                "Za mało miejsca na dysku docelowym",
                f"Do skopiowania jest ok. {format_bytes(plan.planned_transfer_bytes)}, "
                f"a na dysku docelowym pozostało {format_bytes(plan.dest_free_bytes)}.\n\n"
                "Kopiowanie może się nie powieść dla części plików.\n"
                "Czy mimo to chcesz spróbować kontynuować?",
                parent=self,
            )
            resp_q.put(proceed)

        elif event_type == "conflict_prompt":
            info, resp_q = payload
            resolution = ask_conflict_resolution(self, info)
            resp_q.put(resolution)

        elif event_type == "copy_progress":
            prog: CopyProgress = payload
            pct = prog.percent
            self._progress_bar.set(pct / 100.0)
            self._percent_lbl.configure(text=f"{int(round(pct))}%")

            if prog.phase == "paused":
                self._status_lbl.configure(text="Kopiowanie wstrzymane", text_color=theme.WARNING)
            elif prog.phase == "verifying":
                self._status_lbl.configure(
                    text=f"Weryfikacja SHA-256 ({prog.files_processed + 1} / {prog.files_total})...",
                    text_color=theme.PRIMARY,
                )
            elif prog.phase == "copying":
                self._status_lbl.configure(
                    text=f"Kopiowanie plików ({prog.files_processed} / {prog.files_total})...",
                    text_color=theme.PRIMARY,
                )

            self._metrics_lbl.configure(
                text=(
                    f"Prędkość: {format_speed(prog.speed_bps)}   •   "
                    f"Pozostało: {format_duration(prog.eta_seconds)}   •   "
                    f"Dane: {format_bytes(prog.bytes_transferred)} / {format_bytes(prog.bytes_total)}"
                )
            )
            if prog.current_file:
                self._current_file_lbl.configure(
                    text=f"Bieżący plik: {truncate_middle(prog.current_file, 64)}"
                )

            counter_parts = [
                f"Nowe: {prog.copied_new}",
                f"Zastąpione: {prog.overwritten}",
            ]
            if prog.kept_both > 0:
                counter_parts.append(f"Zachowane oba: {prog.kept_both}")
            counter_parts.extend(
                [f"Pominięte: {prog.skipped}", f"Błędy: {prog.errors_count}"]
            )
            self._counters_lbl.configure(text="   |   ".join(counter_parts))

        elif event_type == "backup_cancelled_during_scan":
            self._set_busy(False)
            self._progress_bar.set(0.0)
            self._percent_lbl.configure(text="0%")
            self._status_lbl.configure(
                text="Operacja przerwana przed kopiowaniem", text_color=theme.WARNING
            )
            self._current_file_lbl.configure(text="Bieżący plik: —")

        elif event_type == "backup_done":
            result: CopyResult = payload
            self._set_busy(False)
            self._last_log_path = result.log_path
            self._last_dest_path = result.dest_dir

            if result.cancelled:
                self._progress_bar.configure(progress_color=theme.WARNING)
                self._status_lbl.configure(
                    text=f"Kopiowanie przerwane przez użytkownika ({format_duration(result.duration_sec)})",
                    text_color=theme.WARNING,
                )
            elif result.errors:
                self._progress_bar.set(1.0)
                self._percent_lbl.configure(text="100%")
                self._progress_bar.configure(progress_color=theme.WARNING)
                self._status_lbl.configure(
                    text=(
                        f"Zakończono z błędami ({len(result.errors)}) — "
                        f"czas: {format_duration(result.duration_sec)}"
                    ),
                    text_color=theme.WARNING,
                )
            else:
                self._progress_bar.set(1.0)
                self._percent_lbl.configure(text="100%")
                self._progress_bar.configure(progress_color=theme.SUCCESS_BTN)
                self._status_lbl.configure(
                    text=f"Zakończono pomyślnie! Czas: {format_duration(result.duration_sec)}",
                    text_color=theme.SUCCESS,
                )

            self._metrics_lbl.configure(
                text=(
                    f"Skopiowano łącznie: {result.total_transferred_files} plików "
                    f"({format_bytes(result.bytes_copied)})   •   "
                    f"Pominięto: {result.skipped}"
                )
            )
            self._current_file_lbl.configure(
                text=(
                    f"Raport zapisano w: {truncate_middle(str(result.log_path), 64)}"
                    if result.log_path
                    else "Gotowe."
                )
            )

            counter_parts = [
                f"Nowe: {result.copied_new}",
                f"Zastąpione: {result.overwritten}",
            ]
            if result.kept_both > 0:
                counter_parts.append(f"Zachowane oba: {result.kept_both}")
            counter_parts.extend(
                [f"Pominięte: {result.skipped}", f"Błędy: {len(result.errors)}"]
            )
            self._counters_lbl.configure(text="   |   ".join(counter_parts))

            has_post = False
            self._open_report_btn.pack_forget()
            self._open_dest_btn.pack_forget()
            if result.log_path and result.log_path.exists():
                self._open_report_btn.pack(side="left", padx=(0, 8))
                has_post = True
            if result.dest_dir.exists():
                self._open_dest_btn.pack(side="left")
                has_post = True
            if has_post:
                self._post_btns_row.pack(fill="x", padx=14, pady=(0, 12))

            self._show_finish_summary_popup(result)

        elif event_type == "worker_error":
            self._progress_bar.stop()
            self._progress_bar.configure(mode="determinate")
            self._set_busy(False)
            self._status_lbl.configure(text="Wystąpił nieoczekiwany błąd", text_color=theme.DANGER)
            messagebox.showerror(
                "Błąd operacji",
                f"Wystąpił błąd podczas pracy programu:\n\n{payload}",
                parent=self,
            )

    def _show_finish_summary_popup(self, result: CopyResult) -> None:
        lines = [
            f"Nowe skopiowane pliki: {result.copied_new}",
            f"Zastąpione / zaktualizowane: {result.overwritten}",
        ]
        if result.kept_both > 0:
            lines.append(f"Zachowane obie wersje: {result.kept_both}")
        lines.extend(
            [
                f"Pominięte (bez zmian): {result.skipped}",
                f"Skopiowano danych: {format_bytes(result.bytes_copied)}",
                f"Czas trwania: {format_duration(result.duration_sec)}",
            ]
        )
        if result.errors:
            lines.append("")
            lines.append(
                f"Uwaga: {len(result.errors)} plików nie udało się skopiować "
                "(np. były otwarte w innym programie). Szczegóły znajdziesz w raporcie."
            )
            messagebox.showwarning("Kopiowanie zakończone z uwagami", "\n".join(lines), parent=self)
        elif result.cancelled:
            messagebox.showinfo("Kopiowanie przerwane", "\n".join(lines), parent=self)
        else:
            messagebox.showinfo("Kopia zapasowa gotowa!", "\n".join(lines), parent=self)

    def _on_about_click(self) -> None:
        dlg = AboutDialog(self)
        self.wait_window(dlg)

    def _on_open_report(self) -> None:
        if self._last_log_path and self._last_log_path.exists():
            open_path_in_os(self._last_log_path)

    def _on_open_dest(self) -> None:
        if self._last_dest_path and self._last_dest_path.exists():
            open_path_in_os(self._last_dest_path)

    def destroy(self) -> None:
        if self._poll_job_id is not None:
            try:
                self.after_cancel(self._poll_job_id)
            except tk.TclError:
                pass
            self._poll_job_id = None
        super().destroy()

    def _on_close_app(self) -> None:
        if self._is_busy:
            if not messagebox.askyesno(
                "Kopiowanie w trakcie",
                "Kopiowanie jeszcze trwa. Czy na pewno chcesz przerwać i zamknąć program?\n"
                "(Plik tymczasowy zostanie bezpiecznie posprzątany.)",
                parent=self,
            ):
                return
            self._cancel_event.set()
            self._pause_event.set()
        try:
            self.config_manager.save_last_state(self._current_state_dict())
        except OSError:
            pass
        self.destroy()


def run_gui() -> None:
    """Uruchamia graficzny interfejs KopiaPlus."""
    app = KopiaPlusApp()
    app.mainloop()
