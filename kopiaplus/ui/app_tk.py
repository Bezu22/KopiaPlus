"""
Klasyczny interfejs graficzny KopiaPlus oparty wyłącznie o wbudowany moduł tkinter/ttk.

Zapewnia pełną zgodność ze starszymi systemami (Windows 7 / 8.1, Python 3.8+)
oraz działa bez żadnych zewnętrznych bibliotek także na Windows 10 i 11.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Dict, List, Optional, Tuple

from kopiaplus import __app_name__, __version__
from kopiaplus.compat import apply_window_icon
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
    FileAction,
    FilePlanItem,
    ScanSummary,
    UserDecision,
)
from kopiaplus.scanner import scan_folders
from kopiaplus.ui import theme
from kopiaplus.utils import (
    format_bytes,
    format_duration,
    format_speed,
    format_timestamp,
    generate_keep_both_path,
    get_free_space_bytes,
    parse_custom_excludes,
    truncate_middle,
    validate_folder_pair,
)

NO_PROFILE_LABEL = "— Wybierz zapisany profil —"
MAX_PREVIEW_ROWS = 4000


def open_path_in_os(path: Path) -> None:
    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError as exc:
        messagebox.showerror("Nie można otworzyć", f"Nie udało się otworzyć:\n{path}\n\n{exc}")


class ClassicConflictDialog(tk.Toplevel):
    """Modalne okno wyboru działania w trybie 'Pytaj użytkownika' (czysty tkinter)."""

    def __init__(self, master: tk.Misc, info: ConflictPromptInfo) -> None:
        super().__init__(master)
        self.info = info
        self.result = ConflictResolution(decision=UserDecision.SKIP, apply_to_all=False)
        self._apply_all_var = tk.BooleanVar(value=False)

        self.title("KopiaPlus — Plik już istnieje")
        self.configure(bg=theme.BG_APP)
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        apply_window_icon(self, is_ctk=False)
        self.protocol("WM_DELETE_WINDOW", self._confirm_cancel)
        apply_window_icon(self, is_ctk=False)

        self._build_ui()
        self._center_on_parent(master)

    def _center_on_parent(self, master: tk.Misc) -> None:
        self.update_idletasks()
        w = max(610, self.winfo_reqwidth())
        h = self.winfo_reqheight()
        try:
            x = master.winfo_rootx() + (master.winfo_width() - w) // 2
            y = master.winfo_rooty() + (master.winfo_height() - h) // 2
        except tk.TclError:
            x, y = 180, 120
        self.geometry(f"{w}x{h}+{max(20, x)}+{max(20, y)}")

    def _comparison_badge(self) -> Tuple[str, str, str]:
        diff_time = self.info.source_mtime - self.info.dest_mtime
        tol = self.info.time_tolerance_sec
        size_same = self.info.source_size == self.info.dest_size

        if diff_time > tol:
            extra = " (ten sam rozmiar)" if size_same else " (inny rozmiar)"
            return f"Plik ze źródła jest NOWSZY{extra}", theme.INFO_BG, theme.INFO
        if diff_time < -tol:
            extra = " (ten sam rozmiar)" if size_same else " (inny rozmiar)"
            return f"UWAGA: Plik w kopii jest NOWSZY niż źródło{extra}", theme.WARNING_BG, theme.WARNING
        if not size_same:
            return "Pliki mają tę samą datę, ale RÓŻNY rozmiar", theme.WARNING_BG, theme.WARNING
        return "Pliki wyglądają na identyczne (taka sama data i rozmiar)", theme.SUCCESS_BG, theme.SUCCESS

    def _build_ui(self) -> None:
        box = tk.Frame(self, bg=theme.BG_APP)
        box.pack(fill="both", expand=True, padx=18, pady=16)

        tk.Label(
            box,
            text="Taki plik już istnieje w folderze docelowym",
            font=(theme.FONT_FAMILY, 13, "bold"),
            bg=theme.BG_APP,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x")

        file_card = tk.Frame(
            box, bg=theme.BG_CARD, highlightbackground=theme.BORDER_DEFAULT, highlightthickness=1
        )
        file_card.pack(fill="x", pady=(10, 8))

        tk.Label(
            file_card,
            text=truncate_middle(self.info.relative_path.name, 60),
            font=(theme.FONT_FAMILY, 11, "bold"),
            bg=theme.BG_CARD,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(8, 2))

        parent_str = str(self.info.relative_path.parent)
        loc = (
            f"Folder: {truncate_middle(parent_str, 60)}"
            if parent_str and parent_str != "."
            else "Główny folder kopii"
        )
        tk.Label(
            file_card,
            text=loc,
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_CARD,
            fg=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 8))

        badge_text, badge_bg, badge_fg = self._comparison_badge()
        tk.Label(
            box,
            text=badge_text,
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=badge_bg,
            fg=badge_fg,
            anchor="w",
            padx=10,
            pady=7,
        ).pack(fill="x", pady=(0, 10))

        cols = tk.Frame(box, bg=theme.BG_APP)
        cols.pack(fill="x", pady=(0, 10))
        cols.grid_columnconfigure(0, weight=1, uniform="c")
        cols.grid_columnconfigure(1, weight=1, uniform="c")

        self._make_card(
            cols,
            0,
            "Plik ze źródła (nowy)",
            format_bytes(self.info.source_size),
            format_timestamp(self.info.source_mtime),
            theme.PRIMARY,
            (0, 5),
        )
        self._make_card(
            cols,
            1,
            "Plik już obecny w kopii",
            format_bytes(self.info.dest_size),
            format_timestamp(self.info.dest_mtime),
            theme.TEXT_SECONDARY,
            (5, 0),
        )

        tk.Checkbutton(
            box,
            text="Zastosuj ten wybór dla wszystkich kolejnych powtarzających się plików",
            variable=self._apply_all_var,
            bg=theme.BG_APP,
            fg=theme.TEXT_PRIMARY,
            activebackground=theme.BG_APP,
            font=(theme.FONT_FAMILY, 10),
        ).pack(anchor="w", pady=(0, 10))

        btns = tk.Frame(box, bg=theme.BG_APP)
        btns.pack(fill="x", pady=(0, 6))
        btns.grid_columnconfigure((0, 1, 2), weight=1, uniform="b")

        tk.Button(
            btns,
            text="Pomiń\n(zostaw plik w kopii)",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.NEUTRAL_BTN,
            fg=theme.NEUTRAL_BTN_TEXT,
            relief="flat",
            padx=8,
            pady=8,
            cursor="hand2",
            command=lambda: self._choose(UserDecision.SKIP),
        ).grid(row=0, column=0, sticky="ew", padx=(0, 5))

        tk.Button(
            btns,
            text="Zastąp\n(nadpisz nowym)",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.PRIMARY,
            fg="#FFFFFF",
            relief="flat",
            padx=8,
            pady=8,
            cursor="hand2",
            command=lambda: self._choose(UserDecision.OVERWRITE),
        ).grid(row=0, column=1, sticky="ew", padx=3)

        tk.Button(
            btns,
            text="Zachowaj oba\n(zapisz jako kopię)",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.SUCCESS_BTN,
            fg="#FFFFFF",
            relief="flat",
            padx=8,
            pady=8,
            cursor="hand2",
            command=lambda: self._choose(UserDecision.KEEP_BOTH),
        ).grid(row=0, column=2, sticky="ew", padx=(5, 0))

        keep_name = generate_keep_both_path(self.info.dest_path).name
        tk.Label(
            box,
            text=f"Opcja „Zachowaj oba” zapisze nowy plik jako: {truncate_middle(keep_name, 52)}",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_APP,
            fg=theme.TEXT_MUTED,
            anchor="w",
        ).pack(fill="x", pady=(2, 8))

        footer = tk.Frame(box, bg=theme.BG_APP)
        footer.pack(fill="x")
        tk.Button(
            footer,
            text="Przerwij całe kopiowanie",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.DANGER_BG,
            fg=theme.DANGER,
            relief="solid",
            bd=1,
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._confirm_cancel,
        ).pack(side="right")

    def _make_card(
        self,
        parent: tk.Misc,
        col: int,
        title: str,
        size_txt: str,
        date_txt: str,
        accent: str,
        padx: Tuple[int, int],
    ) -> None:
        card = tk.Frame(
            parent, bg=theme.BG_CARD, highlightbackground=theme.BORDER_DEFAULT, highlightthickness=1
        )
        card.grid(row=0, column=col, sticky="nsew", padx=padx)
        tk.Label(
            card,
            text=title,
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.BG_CARD,
            fg=accent,
            anchor="w",
        ).pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(
            card,
            text=f"Rozmiar:  {size_txt}",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_CARD,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", padx=10, pady=2)
        tk.Label(
            card,
            text=f"Zmodyfikowano:  {date_txt}",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_CARD,
            fg=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", padx=10, pady=(2, 8))

    def _choose(self, decision: UserDecision) -> None:
        self.result = ConflictResolution(
            decision=decision, apply_to_all=bool(self._apply_all_var.get())
        )
        self.grab_release()
        self.destroy()

    def _confirm_cancel(self) -> None:
        if messagebox.askyesno(
            "Przerwać kopiowanie?",
            "Czy na pewno chcesz zatrzymać całą operację kopiowania?\n"
            "Dotychczas skopiowane pliki pozostaną bezpieczne.",
            parent=self,
        ):
            self._choose(UserDecision.CANCEL)


class ClassicPreviewDialog(tk.Toplevel):
    """Okno podglądu zmian przed startem (Dry-Run) dla interfejsu klasycznego."""

    def __init__(self, master: tk.Misc, summary: ScanSummary) -> None:
        super().__init__(master)
        self.summary = summary
        self.start_confirmed = False
        self._active_filter = "TO_COPY"
        self._filter_buttons: Dict[str, tk.Button] = {}

        self.title("KopiaPlus — Podgląd przed kopiowaniem")
        self.configure(bg=theme.BG_APP)
        self.geometry("880x600")
        self.minsize(740, 480)
        self.transient(master)
        self.grab_set()
        apply_window_icon(self, is_ctk=False)

        self._build_ui()
        self._center_on_parent(master)
        self._populate_table()

    def _center_on_parent(self, master: tk.Misc) -> None:
        self.update_idletasks()
        w, h = 880, 600
        try:
            x = master.winfo_rootx() + (master.winfo_width() - w) // 2
            y = master.winfo_rooty() + (master.winfo_height() - h) // 2
        except tk.TclError:
            x, y = 100, 80
        self.geometry(f"{w}x{h}+{max(20, x)}+{max(20, y)}")

    def _build_ui(self) -> None:
        root = tk.Frame(self, bg=theme.BG_APP)
        root.pack(fill="both", expand=True, padx=16, pady=14)

        tk.Label(
            root,
            text="Podgląd zmian — jeszcze nic nie zostało skopiowane",
            font=(theme.FONT_FAMILY, 13, "bold"),
            bg=theme.BG_APP,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x")

        sub = (
            f"Tryb: {self.summary.mode.label_pl}  •  "
            f"Przeskanowano: {self.summary.total_files_scanned} plików "
            f"({format_duration(self.summary.scan_duration_sec)})"
        )
        tk.Label(
            root,
            text=sub,
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_APP,
            fg=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", pady=(2, 10))

        # Karty statystyk
        cards = tk.Frame(root, bg=theme.BG_APP)
        cards.pack(fill="x", pady=(0, 8))
        cards.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="s")

        stats = [
            (0, "Nowe pliki", self.summary.new_count, self.summary.new_bytes, theme.SUCCESS, theme.SUCCESS_BG),
            (1, "Zastąpi / zaktualizuje", self.summary.overwrite_count, self.summary.overwrite_bytes, theme.PRIMARY, theme.INFO_BG),
            (2, "Zapyta o decyzję", self.summary.ask_count, self.summary.ask_bytes, theme.WARNING, theme.WARNING_BG if self.summary.ask_count > 0 else theme.BG_CARD),
            (3, "Bez zmian (pominięte)", self.summary.skip_count, self.summary.skip_bytes, theme.TEXT_SECONDARY, theme.BG_CARD),
        ]
        for col, title, cnt, sz, fg, bg in stats:
            c = tk.Frame(cards, bg=bg, highlightbackground=theme.BORDER_DEFAULT, highlightthickness=1)
            c.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 4, 0 if col == 3 else 4))
            tk.Label(c, text=title, font=(theme.FONT_FAMILY, 9), bg=bg, fg=theme.TEXT_SECONDARY, anchor="w").pack(fill="x", padx=10, pady=(6, 0))
            tk.Label(c, text=str(cnt), font=(theme.FONT_FAMILY, 16, "bold"), bg=bg, fg=fg, anchor="w").pack(fill="x", padx=10)
            tk.Label(c, text=format_bytes(sz), font=(theme.FONT_FAMILY, 8), bg=bg, fg=theme.TEXT_MUTED, anchor="w").pack(fill="x", padx=10, pady=(0, 6))

        # Pasek miejsca na dysku
        needed = self.summary.planned_transfer_bytes
        free = self.summary.dest_free_bytes
        if self.summary.has_enough_space is False:
            s_bg, s_fg = theme.DANGER_BG, theme.DANGER
            s_txt = f"UWAGA — za mało miejsca na dysku! Potrzeba: {format_bytes(needed)}, wolne: {format_bytes(free)}."
        elif free is not None:
            s_bg, s_fg = theme.SUCCESS_BG, theme.SUCCESS
            s_txt = (
                f"Do skopiowania: {self.summary.planned_transfer_count} plików ({format_bytes(needed)})  •  "
                f"Wolne miejsce na dysku: {format_bytes(free)} — wystarczy miejsca."
            )
        else:
            s_bg, s_fg = theme.INFO_BG, theme.INFO
            s_txt = f"Do skopiowania: {self.summary.planned_transfer_count} plików ({format_bytes(needed)})"

        tk.Label(
            root,
            text=s_txt,
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=s_bg,
            fg=s_fg,
            anchor="w",
            padx=10,
            pady=6,
        ).pack(fill="x", pady=(0, 8))

        # Filtry
        f_row = tk.Frame(root, bg=theme.BG_APP)
        f_row.pack(fill="x", pady=(0, 6))
        for key, label in [
            ("TO_COPY", f"Do skopiowania ({self.summary.planned_transfer_count})"),
            ("NEW", f"Nowe ({self.summary.new_count})"),
            ("OVERWRITE", f"Zastąpione ({self.summary.overwrite_count})"),
            ("ASK", f"Do decyzji ({self.summary.ask_count})"),
            ("SKIP", f"Pominięte ({self.summary.skip_count})"),
            ("ALL", f"Wszystkie ({self.summary.total_files_scanned})"),
        ]:
            b = tk.Button(
                f_row,
                text=label,
                font=(theme.FONT_FAMILY, 9),
                relief="flat",
                padx=8,
                pady=4,
                cursor="hand2",
                command=lambda k=key: self._set_filter(k),
            )
            b.pack(side="left", padx=(0, 5))
            self._filter_buttons[key] = b

        self._limit_lbl = tk.Label(
            f_row, text="", font=(theme.FONT_FAMILY, 8), bg=theme.BG_APP, fg=theme.TEXT_MUTED
        )
        self._limit_lbl.pack(side="right")

        # Tabela
        t_frame = tk.Frame(
            root, bg=theme.BG_CARD, highlightbackground=theme.BORDER_DEFAULT, highlightthickness=1
        )
        t_frame.pack(fill="both", expand=True, pady=(0, 10))

        self.tree = ttk.Treeview(
            t_frame, columns=("path", "size", "action", "reason"), show="headings"
        )
        self.tree.heading("path", text="Plik", anchor="w")
        self.tree.heading("size", text="Rozmiar", anchor="e")
        self.tree.heading("action", text="Co zrobi program", anchor="w")
        self.tree.heading("reason", text="Szczegóły", anchor="w")
        self.tree.column("path", width=340, minwidth=160, anchor="w")
        self.tree.column("size", width=90, minwidth=75, anchor="e", stretch=False)
        self.tree.column("action", width=145, minwidth=110, anchor="w", stretch=False)
        self.tree.column("reason", width=220, minwidth=120, anchor="w")

        vsb = ttk.Scrollbar(t_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
        vsb.pack(side="right", fill="y", pady=4)

        footer = tk.Frame(root, bg=theme.BG_APP)
        footer.pack(fill="x")
        tk.Button(
            footer,
            text="Zamknij podgląd",
            font=(theme.FONT_FAMILY, 10),
            bg=theme.NEUTRAL_BTN,
            fg=theme.NEUTRAL_BTN_TEXT,
            relief="flat",
            padx=14,
            pady=7,
            cursor="hand2",
            command=self._close,
        ).pack(side="left")

        can_copy = self.summary.planned_transfer_count > 0
        tk.Button(
            footer,
            text=(
                f"Rozpocznij kopiowanie ({self.summary.planned_transfer_count} plików)"
                if can_copy
                else "Wszystkie pliki są już aktualne"
            ),
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.SUCCESS_BTN if can_copy else theme.NEUTRAL_BTN,
            fg="#FFFFFF" if can_copy else theme.TEXT_MUTED,
            relief="flat",
            padx=16,
            pady=7,
            state="normal" if can_copy else "disabled",
            cursor="hand2" if can_copy else "arrow",
            command=self._confirm_start,
        ).pack(side="right")

        self._refresh_filter_styles()

    def _set_filter(self, key: str) -> None:
        self._active_filter = key
        self._refresh_filter_styles()
        self._populate_table()

    def _refresh_filter_styles(self) -> None:
        for k, btn in self._filter_buttons.items():
            if k == self._active_filter:
                btn.configure(bg=theme.PRIMARY, fg="#FFFFFF")
            else:
                btn.configure(bg=theme.NEUTRAL_BTN, fg=theme.NEUTRAL_BTN_TEXT)

    def _filtered_items(self) -> List[FilePlanItem]:
        items = self.summary.items
        if self._active_filter == "TO_COPY":
            return [i for i in items if i.action != FileAction.SKIP]
        if self._active_filter == "NEW":
            return [i for i in items if i.action == FileAction.COPY_NEW]
        if self._active_filter == "OVERWRITE":
            return [i for i in items if i.action == FileAction.UPDATE_OVERWRITE]
        if self._active_filter == "ASK":
            return [i for i in items if i.action == FileAction.ASK]
        if self._active_filter == "SKIP":
            return [i for i in items if i.action == FileAction.SKIP]
        return items

    def _populate_table(self) -> None:
        for row_id in self.tree.get_children():
            self.tree.delete(row_id)
        filtered = self._filtered_items()
        for item in filtered[:MAX_PREVIEW_ROWS]:
            self.tree.insert(
                "",
                "end",
                values=(
                    str(item.relative_path),
                    format_bytes(item.source_size),
                    item.action.label_pl,
                    item.reason,
                ),
            )
        if len(filtered) > MAX_PREVIEW_ROWS:
            self._limit_lbl.configure(
                text=f"Pokazano pierwsze {MAX_PREVIEW_ROWS} z {len(filtered)} plików"
            )
        else:
            self._limit_lbl.configure(text=f"Pozycji: {len(filtered)}")

    def _confirm_start(self) -> None:
        self.start_confirmed = True
        self.grab_release()
        self.destroy()

    def _close(self) -> None:
        self.start_confirmed = False
        self.grab_release()
        self.destroy()


class ClassicModeCard(tk.Frame):
    """Klikalna karta wyboru strategii konfliktów (czysty tkinter)."""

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
            bg=theme.BG_CARD,
            highlightbackground=theme.BORDER_DEFAULT,
            highlightcolor=theme.BORDER_DEFAULT,
            highlightthickness=2,
            cursor="hand2",
        )
        self.mode = mode
        self._is_warning_mode = is_warning_mode
        self._on_select = on_select
        self._disabled = False

        self._header = tk.Frame(self, bg=theme.BG_CARD)
        self._header.pack(fill="x", padx=10, pady=(8, 3))

        self._indicator = tk.Label(
            self._header,
            text="○",
            font=(theme.FONT_FAMILY, 12, "bold"),
            bg=theme.BG_CARD,
            fg=theme.TEXT_MUTED,
        )
        self._indicator.pack(side="left", padx=(0, 6))

        self._title_lbl = tk.Label(
            self._header,
            text=title,
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.BG_CARD,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._title_lbl.pack(side="left", fill="x", expand=True)

        self._badge_lbl: Optional[tk.Label] = None
        if badge_text:
            self._badge_lbl = tk.Label(
                self._header,
                text=f" {badge_text} ",
                font=(theme.FONT_FAMILY, 8, "bold"),
                bg=badge_bg,
                fg=badge_fg,
            )
            self._badge_lbl.pack(side="right", padx=(4, 0))

        self._desc_lbl = tk.Label(
            self,
            text=description,
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_CARD,
            fg=theme.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            wraplength=360,
        )
        self._desc_lbl.pack(fill="x", padx=(30, 10), pady=(0, 8))

        widgets: List[tk.Widget] = [
            self,
            self._header,
            self._indicator,
            self._title_lbl,
            self._desc_lbl,
        ]
        if self._badge_lbl is not None:
            widgets.append(self._badge_lbl)
        for w in widgets:
            w.bind("<Button-1>", self._handle_click)

    def _handle_click(self, _event: Any = None) -> None:
        if not self._disabled and self._on_select is not None:
            self._on_select(self.mode)

    def set_selected(self, selected: bool) -> None:
        if selected:
            border = theme.BORDER_WARN if self._is_warning_mode else theme.BORDER_SELECTED
            bg = theme.BG_SELECTED_WARN if self._is_warning_mode else theme.BG_SELECTED
            ind_txt = "●"
            ind_fg = border
        else:
            border = theme.BORDER_DEFAULT
            bg = theme.BG_CARD
            ind_txt = "○"
            ind_fg = theme.TEXT_MUTED

        self.configure(bg=bg, highlightbackground=border, highlightcolor=border)
        self._header.configure(bg=bg)
        self._indicator.configure(text=ind_txt, bg=bg, fg=ind_fg)
        self._title_lbl.configure(bg=bg)
        self._desc_lbl.configure(bg=bg)

    def set_disabled(self, disabled: bool) -> None:
        self._disabled = disabled
        self.configure(cursor="arrow" if disabled else "hand2")


class KopiaPlusClassicApp(tk.Tk):
    """Pełnofunkcjonalne okno KopiaPlus w trybie klasycznym (Windows 7 / 8.1 / 10 / 11)."""

    def __init__(self, config_manager: Optional[ConfigManager] = None) -> None:
        super().__init__()
        self.config_manager = config_manager or ConfigManager()
        self.title(f"{__app_name__} {__version__} — Bezpieczna kopia zapasowa (Tryb klasyczny)")
        self.configure(bg=theme.BG_APP)
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        init_w = min(930, max(760, screen_w - 60))
        init_h = min(740, max(560, screen_h - 90))
        self.geometry(f"{init_w}x{init_h}")
        self.minsize(760, 540)
        self.protocol("WM_DELETE_WINDOW", self._on_close_app)
        apply_window_icon(self, is_ctk=False)

        style = ttk.Style(self)
        for preferred in ("vista", "xpnative", "clam"):
            if preferred in style.theme_names():
                try:
                    style.theme_use(preferred)
                    break
                except tk.TclError:
                    continue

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

        self._is_busy = False
        self._is_paused = False
        self._cancel_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._ui_queue: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
        self._last_log_path: Optional[Path] = None
        self._last_dest_path: Optional[Path] = None
        self._poll_job_id: Optional[str] = None
        self._mode_cards: Dict[ConflictMode, ClassicModeCard] = {}

        self._build_ui()
        self._restore_saved_state()

        self._source_var.trace_add("write", lambda *_: self._refresh_validation())
        self._dest_var.trace_add("write", lambda *_: self._refresh_validation())
        self._refresh_validation()
        self._poll_ui_queue()

    def _build_ui(self) -> None:
        # Górny pasek
        top = tk.Frame(
            self, bg=theme.BG_CARD, highlightbackground=theme.BORDER_DEFAULT, highlightthickness=1
        )
        top.pack(fill="x", side="top")

        top_in = tk.Frame(top, bg=theme.BG_CARD)
        top_in.pack(fill="x", padx=18, pady=10)

        left = tk.Frame(top_in, bg=theme.BG_CARD)
        left.pack(side="left")
        tk.Label(
            left,
            text=__app_name__,
            font=(theme.FONT_FAMILY, 16, "bold"),
            bg=theme.BG_CARD,
            fg=theme.PRIMARY,
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            left,
            text="Prosta i bezpieczna kopia plików 1:1  •  niczego nie usuwa automatycznie",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_CARD,
            fg=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w")

        right = tk.Frame(top_in, bg=theme.BG_CARD)
        right.pack(side="right")

        tk.Label(
            right,
            text="Profil:",
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=theme.BG_CARD,
            fg=theme.TEXT_SECONDARY,
        ).pack(side="left", padx=(0, 5))

        self._profile_combo = ttk.Combobox(
            right,
            textvariable=self._profile_var,
            state="readonly",
            width=24,
            font=(theme.FONT_FAMILY, 9),
        )
        self._profile_combo.pack(side="left", padx=(0, 6))
        self._profile_combo.bind("<<ComboboxSelected>>", self._on_profile_selected)

        self._save_profile_btn = tk.Button(
            right,
            text="Zapisz profil",
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=theme.NEUTRAL_BTN,
            fg=theme.NEUTRAL_BTN_TEXT,
            relief="flat",
            padx=9,
            pady=4,
            cursor="hand2",
            command=self._on_save_profile,
        )
        self._save_profile_btn.pack(side="left", padx=(0, 5))

        self._delete_profile_btn = tk.Button(
            right,
            text="Usuń",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_SUBTLE,
            fg=theme.DANGER,
            relief="solid",
            bd=1,
            padx=8,
            pady=3,
            cursor="hand2",
            command=self._on_delete_profile,
        )
        self._delete_profile_btn.pack(side="left", padx=(0, 6))

        tk.Button(
            right,
            text="Raporty",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.INFO_BG,
            fg=theme.INFO,
            relief="flat",
            padx=9,
            pady=4,
            cursor="hand2",
            command=lambda: open_path_in_os(get_logs_dir()),
        ).pack(side="left")

        # Przewijalny kontener główny (wygodny także na mniejszych ekranach 1024x768)
        canvas_wrap = tk.Frame(self, bg=theme.BG_APP)
        canvas_wrap.pack(fill="both", expand=True)

        self._canvas = tk.Canvas(canvas_wrap, bg=theme.BG_APP, highlightthickness=0)
        vsb = ttk.Scrollbar(canvas_wrap, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self._body = tk.Frame(self._canvas, bg=theme.BG_APP)
        self._body_win = self._canvas.create_window((0, 0), window=self._body, anchor="nw")

        self._body.bind(
            "<Configure>",
            lambda _e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas.bind(
            "<Configure>",
            lambda e: self._canvas.itemconfigure(self._body_win, width=e.width),
        )
        self._canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        pad_frame = tk.Frame(self._body, bg=theme.BG_APP)
        pad_frame.pack(fill="x", padx=18, pady=14)

        self._build_step1(pad_frame)
        self._build_step2(pad_frame)
        self._build_advanced(pad_frame)
        self._build_step3(pad_frame)

    def _on_mousewheel(self, event: Any) -> None:
        try:
            if not self._canvas.winfo_exists():
                return
            # Przewijaj główne okno tylko wtedy, gdy kursor znajduje się nad głównym oknem
            widget = getattr(event, "widget", None)
            if widget is not None and widget.winfo_toplevel() is not self:
                return
            if getattr(event, "delta", 0):
                self._canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except tk.TclError:
            pass

    def _make_section(
        self, parent: tk.Misc, num: str, title: str, subtitle: str
    ) -> tk.Frame:
        card = tk.Frame(
            parent, bg=theme.BG_CARD, highlightbackground=theme.BORDER_DEFAULT, highlightthickness=1
        )
        card.pack(fill="x", pady=(0, 12))

        head = tk.Frame(card, bg=theme.BG_CARD)
        head.pack(fill="x", padx=14, pady=(12, 8))

        tk.Label(
            head,
            text=f" {num} ",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.PRIMARY,
            fg="#FFFFFF",
            padx=5,
            pady=2,
        ).pack(side="left", padx=(0, 10), anchor="n")

        txt = tk.Frame(head, bg=theme.BG_CARD)
        txt.pack(side="left", fill="x", expand=True)
        tk.Label(
            txt,
            text=title,
            font=(theme.FONT_FAMILY, 11, "bold"),
            bg=theme.BG_CARD,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            txt,
            text=subtitle,
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_CARD,
            fg=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x")

        content = tk.Frame(card, bg=theme.BG_CARD)
        content.pack(fill="x", padx=14, pady=(0, 12))
        return content

    def _build_step1(self, parent: tk.Misc) -> None:
        c = self._make_section(
            parent,
            "1",
            "Wybierz foldery",
            "Wskaż, skąd chcesz skopiować pliki i gdzie zapisać ich kopię (np. dysk zewnętrzny USB).",
        )

        tk.Label(
            c,
            text="Skąd kopiować (folder źródłowy):",
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=theme.BG_CARD,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", pady=(0, 3))

        r1 = tk.Frame(c, bg=theme.BG_CARD)
        r1.pack(fill="x", pady=(0, 8))
        self._source_entry = ttk.Entry(r1, textvariable=self._source_var, font=(theme.FONT_FAMILY, 10))
        self._source_entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=3)
        self._browse_src_btn = tk.Button(
            r1,
            text="Wybierz folder...",
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=theme.PRIMARY,
            fg="#FFFFFF",
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=self._browse_source,
        )
        self._browse_src_btn.pack(side="right")

        tk.Label(
            c,
            text="Dokąd zapisać kopię (folder docelowy / dysk USB):",
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=theme.BG_CARD,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", pady=(0, 3))

        r2 = tk.Frame(c, bg=theme.BG_CARD)
        r2.pack(fill="x", pady=(0, 6))
        self._dest_entry = ttk.Entry(r2, textvariable=self._dest_var, font=(theme.FONT_FAMILY, 10))
        self._dest_entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=3)
        self._browse_dst_btn = tk.Button(
            r2,
            text="Wybierz folder...",
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=theme.PRIMARY,
            fg="#FFFFFF",
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=self._browse_dest,
        )
        self._browse_dst_btn.pack(side="right")

        self._folder_status_lbl = tk.Label(
            c,
            text="Wskaż oba foldery, aby rozpocząć.",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_SUBTLE,
            fg=theme.TEXT_SECONDARY,
            anchor="w",
            justify="left",
            padx=10,
            pady=6,
            wraplength=820,
        )
        self._folder_status_lbl.pack(fill="x", pady=(2, 0))

    def _build_step2(self, parent: tk.Misc) -> None:
        c = self._make_section(
            parent,
            "2",
            "Co zrobić, gdy plik o tej samej nazwie już istnieje w kopii?",
            "Nowe pliki kopiowane są zawsze. Wybierz sposób traktowania plików już obecnych w kopii.",
        )

        grid = tk.Frame(c, bg=theme.BG_CARD)
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1, uniform="m")
        grid.grid_columnconfigure(1, weight=1, uniform="m")

        specs = [
            (0, 0, ConflictMode.UPDATE_NEWER, "Aktualizuj tylko nowe i zmienione", ConflictMode.UPDATE_NEWER.short_description_pl, "ZALECANE", theme.SUCCESS_BG, theme.SUCCESS, False),
            (0, 1, ConflictMode.SKIP_EXISTING, "Tylko nowe pliki (nigdy nie nadpisuj)", ConflictMode.SKIP_EXISTING.short_description_pl, "BEZ NADPISYWANIA", theme.INFO_BG, theme.INFO, False),
            (1, 0, ConflictMode.ASK_USER, "Pytaj mnie za każdym razem", ConflictMode.ASK_USER.short_description_pl, "PEŁNA KONTROLA", theme.BG_SUBTLE, theme.TEXT_SECONDARY, False),
            (1, 1, ConflictMode.OVERWRITE_ALL, "Zastąp wszystkie pliki", ConflictMode.OVERWRITE_ALL.short_description_pl, "NADPISUJE", theme.WARNING_BG, theme.WARNING, True),
        ]
        for row, col, mode, title, desc, badge, b_bg, b_fg, is_warn in specs:
            card = ClassicModeCard(
                grid,
                mode=mode,
                title=title,
                description=desc,
                badge_text=badge,
                badge_bg=b_bg,
                badge_fg=b_fg,
                is_warning_mode=is_warn,
                on_select=self._select_mode,
            )
            card.grid(
                row=row,
                column=col,
                sticky="nsew",
                padx=(0, 5) if col == 0 else (5, 0),
                pady=(0, 8) if row == 0 else (0, 0),
            )
            self._mode_cards[mode] = card

        self._select_mode(ConflictMode.UPDATE_NEWER)

    def _build_advanced(self, parent: tk.Misc) -> None:
        wrap = tk.Frame(
            parent, bg=theme.BG_CARD, highlightbackground=theme.BORDER_DEFAULT, highlightthickness=1
        )
        wrap.pack(fill="x", pady=(0, 12))

        self._adv_btn = tk.Button(
            wrap,
            text="▸  Dodatkowe ustawienia (filtry, weryfikacja SHA-256, rozpoznawanie dysku USB)",
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=theme.BG_CARD,
            fg=theme.TEXT_SECONDARY,
            relief="flat",
            anchor="w",
            padx=12,
            pady=8,
            cursor="hand2",
            command=self._toggle_advanced,
        )
        self._adv_btn.pack(fill="x")

        self._adv_panel = tk.Frame(wrap, bg=theme.BG_CARD)

        self._chk_ignore_sys = tk.Checkbutton(
            self._adv_panel,
            text="Pomijaj pliki tymczasowe i systemowe (zalecane: ~$*, Thumbs.db, desktop.ini)",
            variable=self._ignore_sys_var,
            bg=theme.BG_CARD,
            fg=theme.TEXT_PRIMARY,
            activebackground=theme.BG_CARD,
            font=(theme.FONT_FAMILY, 9),
        )
        self._chk_ignore_sys.pack(anchor="w", pady=(2, 4))

        self._chk_verify_sha = tk.Checkbutton(
            self._adv_panel,
            text="Sprawdzaj poprawność zapisu każdego pliku sumą SHA-256 (wolniejsze, maksymalna pewność)",
            variable=self._verify_sha_var,
            bg=theme.BG_CARD,
            fg=theme.TEXT_PRIMARY,
            activebackground=theme.BG_CARD,
            font=(theme.FONT_FAMILY, 9),
        )
        self._chk_verify_sha.pack(anchor="w", pady=(0, 4))

        self._chk_compare_hash = tk.Checkbutton(
            self._adv_panel,
            text="W trybie aktualizacji sprawdzaj treść pliku (SHA-256), nawet gdy data i rozmiar są identyczne",
            variable=self._compare_hash_var,
            bg=theme.BG_CARD,
            fg=theme.TEXT_PRIMARY,
            activebackground=theme.BG_CARD,
            font=(theme.FONT_FAMILY, 9),
        )
        self._chk_compare_hash.pack(anchor="w", pady=(0, 6))

        ex_row = tk.Frame(self._adv_panel, bg=theme.BG_CARD)
        ex_row.pack(fill="x", pady=(0, 6))
        tk.Label(
            ex_row,
            text="Dodatkowe wykluczenia (po przecinku, np. *.bak, temp):",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_CARD,
            fg=theme.TEXT_SECONDARY,
        ).pack(side="left", padx=(0, 8))
        self._excludes_entry = ttk.Entry(ex_row, textvariable=self._custom_excludes_var)
        self._excludes_entry.pack(side="left", fill="x", expand=True)

        bot_row = tk.Frame(self._adv_panel, bg=theme.BG_CARD)
        bot_row.pack(fill="x", pady=(0, 4))
        tk.Label(
            bot_row,
            text="Tolerancja czasu (s, dla dysków FAT32/exFAT):",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_CARD,
            fg=theme.TEXT_SECONDARY,
        ).pack(side="left", padx=(0, 6))
        self._tol_entry = ttk.Entry(bot_row, textvariable=self._tolerance_var, width=8)
        self._tol_entry.pack(side="left")

        self._tag_usb_btn = tk.Button(
            bot_row,
            text="Oznacz dysk docelowy (rozpoznawanie USB przy zmianie litery)",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.INFO_BG,
            fg=theme.INFO,
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._on_tag_usb_drive,
        )
        self._tag_usb_btn.pack(side="right")

    def _build_step3(self, parent: tk.Misc) -> None:
        c = self._make_section(
            parent,
            "3",
            "Sprawdź i uruchom kopiowanie",
            "Możesz najpierw uruchomić bezpieczny podgląd (bez kopiowania), albo od razu rozpocząć archiwizację.",
        )

        tk.Label(
            c,
            text=(
                "Bezpieczeństwo danych: KopiaPlus nigdy nie kasuje plików z folderu docelowego. "
                "Każdy plik jest zapisywany atomowo — nagłe odłączenie dysku nie uszkodzi starej kopii."
            ),
            font=(theme.FONT_FAMILY, 9),
            bg=theme.SUCCESS_BG,
            fg=theme.SUCCESS,
            anchor="w",
            justify="left",
            padx=10,
            pady=6,
            wraplength=820,
        ).pack(fill="x", pady=(0, 10))

        act = tk.Frame(c, bg=theme.BG_CARD)
        act.pack(fill="x", pady=(0, 10))

        self._preview_btn = tk.Button(
            act,
            text="Sprawdź przed kopiowaniem (Podgląd)",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.INFO_BG,
            fg=theme.INFO,
            relief="solid",
            bd=1,
            padx=14,
            pady=8,
            cursor="hand2",
            command=self._on_preview_click,
        )
        self._preview_btn.pack(side="left", padx=(0, 8))

        self._start_btn = tk.Button(
            act,
            text="Rozpocznij kopiowanie",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.SUCCESS_BTN,
            fg="#FFFFFF",
            relief="flat",
            padx=18,
            pady=9,
            cursor="hand2",
            command=self._on_start_click,
        )
        self._start_btn.pack(side="left")

        self._cancel_btn = tk.Button(
            act,
            text="Przerwij",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.DANGER_BTN,
            fg="#FFFFFF",
            relief="flat",
            padx=14,
            pady=8,
            cursor="hand2",
            command=self._on_cancel_click,
        )
        self._pause_btn = tk.Button(
            act,
            text="Wstrzymaj",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.NEUTRAL_BTN,
            fg=theme.NEUTRAL_BTN_TEXT,
            relief="flat",
            padx=14,
            pady=8,
            cursor="hand2",
            command=self._on_pause_toggle,
        )

        # Panel postępu
        pbox = tk.Frame(
            c, bg=theme.BG_SUBTLE, highlightbackground=theme.BORDER_DEFAULT, highlightthickness=1
        )
        pbox.pack(fill="x")

        ph = tk.Frame(pbox, bg=theme.BG_SUBTLE)
        ph.pack(fill="x", padx=12, pady=(8, 4))

        self._status_lbl = tk.Label(
            ph,
            text="Gotowy do pracy",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.BG_SUBTLE,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._status_lbl.pack(side="left", fill="x", expand=True)

        self._percent_lbl = tk.Label(
            ph,
            text="0%",
            font=(theme.FONT_FAMILY, 10, "bold"),
            bg=theme.BG_SUBTLE,
            fg=theme.PRIMARY,
        )
        self._percent_lbl.pack(side="right")

        self._progress_bar = ttk.Progressbar(pbox, mode="determinate", maximum=100.0)
        self._progress_bar.pack(fill="x", padx=12, pady=(2, 6))

        self._metrics_lbl = tk.Label(
            pbox,
            text="Prędkość: —   •   Pozostały czas: —   •   Dane: 0 B / 0 B",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_SUBTLE,
            fg=theme.TEXT_SECONDARY,
            anchor="w",
        )
        self._metrics_lbl.pack(fill="x", padx=12, pady=(0, 2))

        self._current_file_lbl = tk.Label(
            pbox,
            text="Bieżący plik: —",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.BG_SUBTLE,
            fg=theme.TEXT_MUTED,
            anchor="w",
        )
        self._current_file_lbl.pack(fill="x", padx=12, pady=(0, 6))

        bp = tk.Frame(pbox, bg=theme.BG_SUBTLE)
        bp.pack(fill="x", padx=12, pady=(0, 10))

        self._counters_lbl = tk.Label(
            bp,
            text="Nowe: 0   |   Zastąpione: 0   |   Pominięte: 0   |   Błędy: 0",
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=theme.BG_SUBTLE,
            fg=theme.TEXT_PRIMARY,
            anchor="w",
        )
        self._counters_lbl.pack(side="left")

        self._open_dest_btn = tk.Button(
            bp,
            text="Otwórz folder docelowy",
            font=(theme.FONT_FAMILY, 9),
            bg=theme.NEUTRAL_BTN,
            fg=theme.NEUTRAL_BTN_TEXT,
            relief="flat",
            padx=10,
            pady=3,
            cursor="hand2",
            command=self._on_open_dest,
        )
        self._open_report_btn = tk.Button(
            bp,
            text="Otwórz raport",
            font=(theme.FONT_FAMILY, 9, "bold"),
            bg=theme.INFO_BG,
            fg=theme.INFO,
            relief="flat",
            padx=10,
            pady=3,
            cursor="hand2",
            command=self._on_open_report,
        )

    # ------------------------------------------------------------------
    # Logika formularza, profili i walidacji
    # ------------------------------------------------------------------
    def _select_mode(self, mode: ConflictMode) -> None:
        self._mode = mode
        for m, card in self._mode_cards.items():
            card.set_selected(m == mode)

    def _toggle_advanced(self) -> None:
        self._advanced_open = not self._advanced_open
        if self._advanced_open:
            self._adv_btn.configure(
                text="▾  Dodatkowe ustawienia (filtry, weryfikacja SHA-256, rozpoznawanie dysku USB)"
            )
            self._adv_panel.pack(fill="x", padx=14, pady=(0, 10))
        else:
            self._adv_btn.configure(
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
            self._folder_status_lbl.configure(
                text="Wskaż folder źródłowy oraz folder docelowy, aby odblokować podgląd i kopiowanie.",
                bg=theme.BG_SUBTLE,
                fg=theme.TEXT_SECONDARY,
            )
            self._set_action_buttons_ready(False)
            return

        ok, msg = validate_folder_pair(src, dst)
        if not ok:
            self._folder_status_lbl.configure(
                text=f"Uwaga: {msg}", bg=theme.DANGER_BG, fg=theme.DANGER
            )
            self._set_action_buttons_ready(False)
            return

        dst_path = Path(dst)
        free = get_free_space_bytes(dst_path)
        parts: List[str] = ["Ścieżki są poprawne."]
        if free is not None:
            parts.append(f"Wolne miejsce na dysku docelowym: {format_bytes(free)}.")
        if not dst_path.exists():
            parts.append("Folder docelowy zostanie utworzony automatycznie.")
        self._folder_status_lbl.configure(
            text="  •  ".join(parts), bg=theme.SUCCESS_BG, fg=theme.SUCCESS
        )
        self._set_action_buttons_ready(True)

    def _set_action_buttons_ready(self, ready: bool) -> None:
        if self._is_busy:
            return
        st = "normal" if ready else "disabled"
        self._preview_btn.configure(state=st)
        self._start_btn.configure(state=st)

    def _refresh_profile_dropdown(self) -> None:
        names = [NO_PROFILE_LABEL] + [p.name for p in self.config_manager.profiles]
        self._profile_combo.configure(values=names)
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

    def _on_profile_selected(self, _event: Any = None) -> None:
        choice = self._profile_var.get()
        if choice == NO_PROFILE_LABEL:
            self.config_manager.last_profile_name = None
            self.config_manager.save()
            return
        prof = self.config_manager.get_profile(choice)
        if prof:
            self.config_manager.last_profile_name = prof.name
            self.config_manager.save()
            self._apply_profile(prof)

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
        name = simpledialog.askstring(
            "Zapisz profil",
            "Podaj czytelną nazwę dla tego profilu (np. „Dokumenty -> Dysk USB”):",
            parent=self,
        )
        if not name or not name.strip():
            return
        clean = name.strip()
        prof = BackupProfile(
            name=clean,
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
        self.config_manager.upsert_profile(prof)
        self._refresh_profile_dropdown()
        self._profile_var.set(clean)
        messagebox.showinfo("Profil zapisany", f"Zapisano profil „{clean}”.", parent=self)

    def _on_delete_profile(self) -> None:
        selected = self._profile_var.get()
        if selected == NO_PROFILE_LABEL:
            messagebox.showinfo("Brak profilu", "Wybierz z listy profil do usunięcia.", parent=self)
            return
        if messagebox.askyesno(
            "Usunąć profil?",
            f"Czy na pewno usunąć profil „{selected}”?\n(Pliki na dysku pozostaną nietknięte.)",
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
        try:
            label = self._profile_var.get()
            if label == NO_PROFILE_LABEL:
                label = "Dysk kopii KopiaPlus"
            marker_id, rel_subpath = create_drive_marker(Path(dst), label=label)
        except OSError as exc:
            messagebox.showerror("Błąd", f"Nie można zapisać pliku-znacznika:\n{exc}", parent=self)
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
            "Dysk oznaczony",
            "Zapisano plik-znacznik na dysku docelowym.\n"
            "Po zapisaniu profilu program rozpozna ten dysk USB nawet po zmianie jego litery.",
            parent=self,
        )

    # ------------------------------------------------------------------
    # Operacje skanowania i kopiowania
    # ------------------------------------------------------------------
    def _set_busy(self, busy: bool, allow_pause: bool = False) -> None:
        self._is_busy = busy
        st = "disabled" if busy else "normal"
        self._source_entry.configure(state=st)
        self._dest_entry.configure(state=st)
        self._browse_src_btn.configure(state=st)
        self._browse_dst_btn.configure(state=st)
        self._profile_combo.configure(state="disabled" if busy else "readonly")
        self._save_profile_btn.configure(state=st)
        self._delete_profile_btn.configure(state=st)
        self._chk_ignore_sys.configure(state=st)
        self._chk_verify_sha.configure(state=st)
        self._chk_compare_hash.configure(state=st)
        self._excludes_entry.configure(state=st)
        self._tol_entry.configure(state=st)
        self._tag_usb_btn.configure(state=st)
        for card in self._mode_cards.values():
            card.set_disabled(busy)

        if busy:
            self._preview_btn.configure(state="disabled")
            self._start_btn.configure(state="disabled")
            self._open_report_btn.pack_forget()
            self._open_dest_btn.pack_forget()
            self._cancel_btn.pack(side="right")
            if allow_pause:
                self._pause_btn.configure(text="Wstrzymaj")
                self._pause_btn.pack(side="right", padx=(0, 6))
            else:
                self._pause_btn.pack_forget()
        else:
            self._cancel_btn.pack_forget()
            self._pause_btn.pack_forget()
            self._is_paused = False
            self._pause_event.set()
            self._refresh_validation()

    def _collect_run_params(self) -> Dict[str, Any]:
        prof = self._profile_var.get()
        return {
            "source_dir": Path(self._source_var.get().strip()),
            "dest_dir": Path(self._dest_var.get().strip()),
            "mode": self._mode,
            "ignore_system_files": bool(self._ignore_sys_var.get()),
            "custom_excludes": parse_custom_excludes(self._custom_excludes_var.get()),
            "verify_after_copy": bool(self._verify_sha_var.get()),
            "compare_hash_on_same_meta": bool(self._compare_hash_var.get()),
            "time_tolerance_sec": self._get_time_tolerance(),
            "profile_name": None if prof == NO_PROFILE_LABEL else prof,
        }

    def _on_preview_click(self) -> None:
        ok, msg = validate_folder_pair(self._source_var.get(), self._dest_var.get())
        if not ok:
            messagebox.showwarning("Sprawdź foldery", msg, parent=self)
            return
        self.config_manager.save_last_state(self._current_state_dict())
        self._cancel_event.clear()
        self._pause_event.set()
        self._set_busy(True, allow_pause=False)
        self._progress_bar.configure(mode="indeterminate")
        self._progress_bar.start(15)
        self._status_lbl.configure(text="Skanowanie folderów (podgląd zmian)...", fg=theme.PRIMARY)
        self._percent_lbl.configure(text="Skanowanie")
        self._metrics_lbl.configure(text="Trwa analizowanie plików — nic jeszcze nie jest kopiowane.")

        params = self._collect_run_params()
        threading.Thread(target=self._worker_scan_only, args=(params,), daemon=True).start()

    def _on_start_click(self) -> None:
        ok, msg = validate_folder_pair(self._source_var.get(), self._dest_var.get())
        if not ok:
            messagebox.showwarning("Sprawdź foldery", msg, parent=self)
            return
        if self._mode == ConflictMode.OVERWRITE_ALL:
            if not messagebox.askyesno(
                "Potwierdź nadpisywanie plików",
                "Wybrano tryb „Zastąp wszystkie pliki”.\n\n"
                "Istniejące pliki o tej samej nazwie w folderze docelowym zostaną zastąpione.\n"
                "Czy na pewno chcesz kontynuować?",
                parent=self,
            ):
                return
        self._start_backup_pipeline(None)

    def _start_backup_pipeline(self, precomputed_plan: Optional[ScanSummary]) -> None:
        self.config_manager.save_last_state(self._current_state_dict())
        self._cancel_event.clear()
        self._pause_event.set()
        self._is_paused = False
        self._set_busy(True, allow_pause=True)
        self._progress_bar.stop()
        self._progress_bar.configure(mode="determinate", value=0.0)
        self._percent_lbl.configure(text="0%")
        self._status_lbl.configure(
            text="Przygotowywanie kopiowania..." if precomputed_plan else "Skanowanie folderów...",
            fg=theme.PRIMARY,
        )
        params = self._collect_run_params()
        threading.Thread(
            target=self._worker_run_backup, args=(params, precomputed_plan), daemon=True
        ).start()

    def _on_pause_toggle(self) -> None:
        if not self._is_busy:
            return
        self._is_paused = not self._is_paused
        if self._is_paused:
            self._pause_event.clear()
            self._pause_btn.configure(text="Wznów")
            self._status_lbl.configure(text="Kopiowanie wstrzymane", fg=theme.WARNING)
        else:
            self._pause_event.set()
            self._pause_btn.configure(text="Wstrzymaj")
            self._status_lbl.configure(text="Wznawianie kopiowania...", fg=theme.PRIMARY)

    def _on_cancel_click(self) -> None:
        if not self._is_busy:
            return
        if messagebox.askyesno(
            "Przerwać operację?",
            "Czy na pewno chcesz przerwać bieżącą operację?\n"
            "Skopiowane pliki pozostaną bezpieczne i nienaruszone.",
            parent=self,
        ):
            self._cancel_event.set()
            self._pause_event.set()
            self._status_lbl.configure(text="Przerywanie...", fg=theme.DANGER)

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
                    if not resp_q.get():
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

    def _poll_ui_queue(self) -> None:
        if not self.winfo_exists():
            return
        try:
            while True:
                ev, payload = self._ui_queue.get_nowait()
                self._handle_ui_event(ev, payload)
        except queue.Empty:
            pass
        self._poll_job_id = self.after(50, self._poll_ui_queue)

    def _handle_ui_event(self, ev: str, payload: Any) -> None:
        if ev == "scan_progress":
            cnt, rel = payload
            self._status_lbl.configure(
                text=f"Skanowanie folderów... znaleziono plików: {cnt}", fg=theme.PRIMARY
            )
            if rel:
                self._current_file_lbl.configure(text=f"Sprawdzanie: {truncate_middle(rel, 76)}")

        elif ev == "scan_done":
            summary, cancelled = payload
            self._progress_bar.stop()
            self._progress_bar.configure(mode="determinate", value=0.0)
            self._set_busy(False)
            if cancelled:
                self._status_lbl.configure(text="Skanowanie przerwane", fg=theme.WARNING)
                return
            self._status_lbl.configure(text="Podgląd gotowy", fg=theme.TEXT_PRIMARY)
            self._percent_lbl.configure(text="Podgląd")
            dialog = ClassicPreviewDialog(self, summary)
            self.wait_window(dialog)
            if dialog.start_confirmed:
                self._start_backup_pipeline(summary)

        elif ev == "low_space_prompt":
            plan, resp_q = payload
            proceed = messagebox.askyesno(
                "Za mało miejsca na dysku",
                f"Do skopiowania: {format_bytes(plan.planned_transfer_bytes)}, "
                f"wolne miejsce: {format_bytes(plan.dest_free_bytes)}.\n"
                "Czy mimo to chcesz spróbować kontynuować?",
                parent=self,
            )
            resp_q.put(proceed)

        elif ev == "conflict_prompt":
            info, resp_q = payload
            dlg = ClassicConflictDialog(self, info)
            self.wait_window(dlg)
            resp_q.put(dlg.result)

        elif ev == "copy_progress":
            prog: CopyProgress = payload
            pct = prog.percent
            self._progress_bar.configure(value=pct)
            self._percent_lbl.configure(text=f"{int(round(pct))}%")
            if prog.phase == "paused":
                self._status_lbl.configure(text="Kopiowanie wstrzymane", fg=theme.WARNING)
            elif prog.phase == "verifying":
                self._status_lbl.configure(
                    text=f"Weryfikacja SHA-256 ({prog.files_processed + 1} / {prog.files_total})...",
                    fg=theme.PRIMARY,
                )
            elif prog.phase == "copying":
                self._status_lbl.configure(
                    text=f"Kopiowanie plików ({prog.files_processed} / {prog.files_total})...",
                    fg=theme.PRIMARY,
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
                    text=f"Bieżący plik: {truncate_middle(prog.current_file, 76)}"
                )
            parts = [f"Nowe: {prog.copied_new}", f"Zastąpione: {prog.overwritten}"]
            if prog.kept_both > 0:
                parts.append(f"Zachowane oba: {prog.kept_both}")
            parts.extend([f"Pominięte: {prog.skipped}", f"Błędy: {prog.errors_count}"])
            self._counters_lbl.configure(text="   |   ".join(parts))

        elif ev == "backup_cancelled_during_scan":
            self._set_busy(False)
            self._progress_bar.configure(value=0.0)
            self._percent_lbl.configure(text="0%")
            self._status_lbl.configure(text="Operacja przerwana", fg=theme.WARNING)

        elif ev == "backup_done":
            result: CopyResult = payload
            self._set_busy(False)
            self._last_log_path = result.log_path
            self._last_dest_path = result.dest_dir
            if result.cancelled:
                self._status_lbl.configure(
                    text=f"Przerwane przez użytkownika ({format_duration(result.duration_sec)})",
                    fg=theme.WARNING,
                )
            elif result.errors:
                self._progress_bar.configure(value=100.0)
                self._percent_lbl.configure(text="100%")
                self._status_lbl.configure(
                    text=f"Zakończono z błędami ({len(result.errors)}) — {format_duration(result.duration_sec)}",
                    fg=theme.WARNING,
                )
            else:
                self._progress_bar.configure(value=100.0)
                self._percent_lbl.configure(text="100%")
                self._status_lbl.configure(
                    text=f"Zakończono pomyślnie! Czas: {format_duration(result.duration_sec)}",
                    fg=theme.SUCCESS,
                )

            self._metrics_lbl.configure(
                text=(
                    f"Skopiowano: {result.total_transferred_files} plików "
                    f"({format_bytes(result.bytes_copied)})   •   Pominięte: {result.skipped}"
                )
            )
            if result.log_path:
                self._current_file_lbl.configure(
                    text=f"Raport: {truncate_middle(str(result.log_path), 74)}"
                )
                if result.log_path.exists():
                    self._open_report_btn.pack(side="right", padx=(6, 0))
            if result.dest_dir.exists():
                self._open_dest_btn.pack(side="right")

            summary_lines = [
                f"Nowe skopiowane pliki: {result.copied_new}",
                f"Zastąpione / zaktualizowane: {result.overwritten}",
                f"Pominięte (bez zmian): {result.skipped}",
                f"Skopiowano danych: {format_bytes(result.bytes_copied)}",
                f"Czas trwania: {format_duration(result.duration_sec)}",
            ]
            if result.errors:
                summary_lines.append(
                    f"\nUwaga: {len(result.errors)} plików nie udało się skopiować. Szczegóły w raporcie."
                )
                messagebox.showwarning("Kopiowanie zakończone z uwagami", "\n".join(summary_lines), parent=self)
            elif result.cancelled:
                messagebox.showinfo("Kopiowanie przerwane", "\n".join(summary_lines), parent=self)
            else:
                messagebox.showinfo("Kopia zapasowa gotowa!", "\n".join(summary_lines), parent=self)

        elif ev == "worker_error":
            self._progress_bar.stop()
            self._progress_bar.configure(mode="determinate")
            self._set_busy(False)
            self._status_lbl.configure(text="Wystąpił błąd", fg=theme.DANGER)
            messagebox.showerror("Błąd operacji", str(payload), parent=self)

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
                "Kopiowanie jeszcze trwa. Czy na pewno przerwać i zamknąć program?",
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


def run_classic_gui() -> None:
    """Uruchamia klasyczny interfejs KopiaPlus (bez zewnętrznych zależności)."""
    app = KopiaPlusClassicApp()
    app.mainloop()
