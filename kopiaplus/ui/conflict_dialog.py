"""Okno dialogowe rozwiązywania konfliktu plików (tryb ASK_USER)."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Optional, Tuple

import customtkinter as ctk

from kopiaplus.compat import apply_window_icon
from kopiaplus.models import ConflictPromptInfo, ConflictResolution, UserDecision
from kopiaplus.ui import theme
from kopiaplus.utils import format_bytes, format_timestamp, generate_keep_both_path, truncate_middle


class ConflictDialog(ctk.CTkToplevel):
    """Modalne okno wyboru działania dla istniejącego pliku w trybie 'Pytaj użytkownika'."""

    def __init__(self, master: tk.Misc, info: ConflictPromptInfo) -> None:
        super().__init__(master)
        self.info = info
        self.result: ConflictResolution = ConflictResolution(
            decision=UserDecision.SKIP, apply_to_all=False
        )
        self._decided = False

        self.title("KopiaPlus — Plik już istnieje")
        self.configure(fg_color=theme.BG_APP)
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._on_window_close)
        apply_window_icon(self, is_ctk=True)

        self._apply_all_var = tk.BooleanVar(value=False)
        self._build_ui()
        self._center_on_parent(master)

    def _center_on_parent(self, master: tk.Misc) -> None:
        self.update_idletasks()
        w = max(620, self.winfo_reqwidth())
        h = self.winfo_reqheight()
        try:
            px = master.winfo_rootx()
            py = master.winfo_rooty()
            pw = master.winfo_width()
            ph = master.winfo_height()
            x = px + (pw - w) // 2
            y = py + (ph - h) // 2
        except tk.TclError:
            x = 200
            y = 150
        self.geometry(f"{w}x{h}+{max(20, x)}+{max(20, y)}")

    def _comparison_badge(self) -> Tuple[str, str, str]:
        """Zwraca (tekst, tło, kolor tekstu) porównujący oba pliki."""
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
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=22, pady=20)

        # Nagłówek
        ctk.CTkLabel(
            container,
            text="Taki plik już istnieje w folderze docelowym",
            font=(theme.FONT_FAMILY, 18, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x")

        file_name = self.info.relative_path.name
        parent_str = str(self.info.relative_path.parent)
        location_line = (
            f"Folder: {truncate_middle(parent_str, 58)}"
            if parent_str and parent_str != "."
            else "Główny folder kopii"
        )

        file_box = ctk.CTkFrame(
            container,
            fg_color=theme.BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        file_box.pack(fill="x", pady=(12, 10))

        ctk.CTkLabel(
            file_box,
            text=truncate_middle(file_name, 56),
            font=(theme.FONT_FAMILY, 15, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", padx=14, pady=(10, 2))

        ctk.CTkLabel(
            file_box,
            text=location_line,
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 10))

        # Baner porównania
        badge_text, badge_bg, badge_fg = self._comparison_badge()
        badge = ctk.CTkFrame(container, fg_color=badge_bg, corner_radius=8)
        badge.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(
            badge,
            text=badge_text,
            font=(theme.FONT_FAMILY, 13, "bold"),
            text_color=badge_fg,
            anchor="w",
        ).pack(fill="x", padx=12, pady=8)

        # Porównanie obok siebie: Źródło vs Kopia
        cols = ctk.CTkFrame(container, fg_color="transparent")
        cols.pack(fill="x", pady=(0, 14))
        cols.grid_columnconfigure(0, weight=1, uniform="col")
        cols.grid_columnconfigure(1, weight=1, uniform="col")

        self._make_file_card(
            cols,
            column=0,
            title="Plik ze źródła (nowy)",
            size_text=format_bytes(self.info.source_size),
            date_text=format_timestamp(self.info.source_mtime),
            accent=theme.PRIMARY,
            padx=(0, 6),
        )
        self._make_file_card(
            cols,
            column=1,
            title="Plik już obecny w kopii",
            size_text=format_bytes(self.info.dest_size),
            date_text=format_timestamp(self.info.dest_mtime),
            accent=theme.TEXT_MUTED,
            padx=(6, 0),
        )

        # Podgląd nazwy dla opcji "Zachowaj oba"
        keep_both_name = generate_keep_both_path(self.info.dest_path).name

        # Checkbox "Zastosuj dla wszystkich"
        ctk.CTkCheckBox(
            container,
            text="Zastosuj ten wybór dla wszystkich kolejnych powtarzających się plików",
            variable=self._apply_all_var,
            font=(theme.FONT_FAMILY, 13),
            text_color=theme.TEXT_PRIMARY,
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
        ).pack(anchor="w", pady=(0, 14))

        # Przyciski decyzji
        btn_row = ctk.CTkFrame(container, fg_color="transparent")
        btn_row.pack(fill="x", pady=(0, 8))
        btn_row.grid_columnconfigure((0, 1, 2), weight=1, uniform="btns")

        ctk.CTkButton(
            btn_row,
            text="Pomiń\n(zostaw plik w kopii)",
            height=52,
            font=(theme.FONT_FAMILY, 13, "bold"),
            fg_color=theme.NEUTRAL_BTN,
            hover_color=theme.NEUTRAL_BTN_HOVER,
            text_color=theme.NEUTRAL_BTN_TEXT,
            corner_radius=10,
            command=lambda: self._choose(UserDecision.SKIP),
        ).grid(row=0, column=0, sticky="ew", padx=(0, 6))

        ctk.CTkButton(
            btn_row,
            text="Zastąp\n(nadpisz nowym)",
            height=52,
            font=(theme.FONT_FAMILY, 13, "bold"),
            fg_color=theme.PRIMARY,
            hover_color=theme.PRIMARY_HOVER,
            text_color="#FFFFFF",
            corner_radius=10,
            command=lambda: self._choose(UserDecision.OVERWRITE),
        ).grid(row=0, column=1, sticky="ew", padx=3)

        ctk.CTkButton(
            btn_row,
            text="Zachowaj oba\n(zapisz jako kopię)",
            height=52,
            font=(theme.FONT_FAMILY, 13, "bold"),
            fg_color=theme.SUCCESS_BTN,
            hover_color=theme.SUCCESS_BTN_HOVER,
            text_color="#FFFFFF",
            corner_radius=10,
            command=lambda: self._choose(UserDecision.KEEP_BOTH),
        ).grid(row=0, column=2, sticky="ew", padx=(6, 0))

        ctk.CTkLabel(
            container,
            text=f"Opcja „Zachowaj oba” zapisze nowy plik pod nazwą: {truncate_middle(keep_both_name, 52)}",
            font=(theme.FONT_FAMILY, 11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        ).pack(fill="x", pady=(2, 10))

        # Przerwanie całej operacji
        footer = ctk.CTkFrame(container, fg_color="transparent")
        footer.pack(fill="x")
        ctk.CTkButton(
            footer,
            text="Przerwij całe kopiowanie",
            height=32,
            width=190,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.DANGER_BG,
            hover_color="#FEE2E2",
            text_color=theme.DANGER,
            border_width=1,
            border_color=theme.DANGER_BORDER,
            corner_radius=8,
            command=self._confirm_cancel,
        ).pack(side="right")

    def _make_file_card(
        self,
        parent: tk.Misc,
        column: int,
        title: str,
        size_text: str,
        date_text: str,
        accent: str,
        padx: Tuple[int, int],
    ) -> None:
        card = ctk.CTkFrame(
            parent,
            fg_color=theme.BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        card.grid(row=0, column=column, sticky="nsew", padx=padx)

        ctk.CTkLabel(
            card,
            text=title,
            font=(theme.FONT_FAMILY, 13, "bold"),
            text_color=accent,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            card,
            text=f"Rozmiar:  {size_text}",
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x", padx=12, pady=2)

        ctk.CTkLabel(
            card,
            text=f"Zmodyfikowano:  {date_text}",
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(2, 10))

    def _choose(self, decision: UserDecision) -> None:
        self._decided = True
        self.result = ConflictResolution(
            decision=decision,
            apply_to_all=bool(self._apply_all_var.get()),
        )
        self.grab_release()
        self.destroy()

    def _confirm_cancel(self) -> None:
        if messagebox.askyesno(
            "Przerwać kopiowanie?",
            "Czy na pewno chcesz zatrzymać całą operację kopiowania?\n"
            "Pliki już skopiowane pozostaną bezpieczne w folderze docelowym.",
            parent=self,
        ):
            self._choose(UserDecision.CANCEL)

    def _on_window_close(self) -> None:
        self._confirm_cancel()


def ask_conflict_resolution(
    master: tk.Misc, info: ConflictPromptInfo
) -> ConflictResolution:
    """Wyświetla okno konfliktu i czeka na decyzję użytkownika."""
    dialog = ConflictDialog(master, info)
    master.wait_window(dialog)
    return dialog.result
