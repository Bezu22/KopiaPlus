"""Okno podglądu zmian przed rozpoczęciem kopiowania (Dry-Run)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Dict, List, Tuple, Union

import customtkinter as ctk

from kopiaplus.compat import apply_window_icon
from kopiaplus.models import FileAction, FilePlanItem, ScanSummary
from kopiaplus.ui import theme
from kopiaplus.utils import format_bytes, format_duration

MAX_PREVIEW_ROWS = 4000


def _ctk_dpi_scale(window: tk.Misc) -> float:
    try:
        scale = float(ctk.ScalingTracker.get_window_dpi_scaling(window))
        return scale if scale > 0.5 else 1.0
    except Exception:
        return 1.0


class PreviewDialog(ctk.CTkToplevel):
    """Prezentuje użytkownikowi czytelne podsumowanie symulacji przed skopiowaniem plików."""

    def __init__(self, master: tk.Misc, summary: ScanSummary) -> None:
        super().__init__(master)
        self.summary = summary
        self.start_confirmed = False
        self._active_filter = "TO_COPY"

        self.title("KopiaPlus — Podgląd przed kopiowaniem")
        self.configure(fg_color=theme.BG_APP)
        self.transient(master)
        self.grab_set()
        apply_window_icon(self, is_ctk=True)

        self._filter_buttons: Dict[str, ctk.CTkButton] = {}
        self._build_ui()
        self._fit_and_center(master)
        self._populate_table()

    def _fit_and_center(self, master: tk.Misc) -> None:
        self.update_idletasks()
        scale = _ctk_dpi_scale(self)
        eff_w = max(540, int(self.winfo_screenwidth() / scale))
        eff_h = max(400, int(self.winfo_screenheight() / scale))

        w = min(900, eff_w - 40)
        h = min(620, eff_h - 70)
        self.minsize(min(520, w), min(380, h))

        x = max(12, (eff_w - w) // 2)
        y = max(12, (eff_h - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build_ui(self) -> None:
        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(fill="both", expand=True, padx=16, pady=14)

        # Nagłówek
        header = ctk.CTkFrame(root, fg_color="transparent")
        header.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            header,
            text="Podgląd zmian — jeszcze nic nie zostało skopiowane",
            font=(theme.FONT_FAMILY, 17, "bold"),
            text_color=theme.TEXT_PRIMARY,
            anchor="w",
        ).pack(fill="x")

        subtitle = (
            f"Tryb: {self.summary.mode.label_pl}  •  "
            f"Przeskanowano: {self.summary.total_files_scanned} plików "
            f"({format_duration(self.summary.scan_duration_sec)})"
        )
        if self.summary.ignored_count > 0:
            subtitle += f"  •  Wykluczone: {self.summary.ignored_count}"

        ctk.CTkLabel(
            header,
            text=subtitle,
            font=(theme.FONT_FAMILY, 12),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        # Karty statystyk (2x2 lub 4 w rzędzie — 4 równe kolumny dobrze skalują się nawet przy 560 px)
        cards = ctk.CTkFrame(root, fg_color="transparent")
        cards.pack(fill="x", pady=(0, 8))
        cards.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="stat")

        self._make_stat_card(
            cards,
            col=0,
            title="Nowe pliki",
            count=self.summary.new_count,
            size=self.summary.new_bytes,
            accent=theme.SUCCESS,
            bg=theme.SUCCESS_BG,
            padx=(0, 4),
        )
        self._make_stat_card(
            cards,
            col=1,
            title="Zastąpi / aktualizuje",
            count=self.summary.overwrite_count,
            size=self.summary.overwrite_bytes,
            accent=theme.PRIMARY,
            bg=theme.INFO_BG,
            padx=3,
        )
        self._make_stat_card(
            cards,
            col=2,
            title="Do decyzji",
            count=self.summary.ask_count,
            size=self.summary.ask_bytes,
            accent=theme.WARNING,
            bg=theme.WARNING_BG if self.summary.ask_count > 0 else theme.BG_CARD,
            padx=3,
        )
        self._make_stat_card(
            cards,
            col=3,
            title="Pominięte",
            count=self.summary.skip_count,
            size=self.summary.skip_bytes,
            accent=theme.TEXT_SECONDARY,
            bg=theme.BG_CARD,
            padx=(4, 0),
        )

        # Pasek miejsca na dysku
        needed = self.summary.planned_transfer_bytes
        free = self.summary.dest_free_bytes
        enough = self.summary.has_enough_space

        if enough is False:
            space_bg = theme.DANGER_BG
            space_fg = theme.DANGER
            space_msg = (
                f"UWAGA — za mało miejsca na dysku docelowym! "
                f"Potrzeba ok. {format_bytes(needed)}, wolne: {format_bytes(free)}."
            )
        elif free is not None:
            space_bg = theme.SUCCESS_BG
            space_fg = theme.SUCCESS
            space_msg = (
                f"Do przeniesienia: {self.summary.planned_transfer_count} plików "
                f"({format_bytes(needed)})  •  "
                f"Wolne miejsce na dysku: {format_bytes(free)} — wystarczy miejsca."
            )
        else:
            space_bg = theme.INFO_BG
            space_fg = theme.INFO
            space_msg = (
                f"Do przeniesienia: {self.summary.planned_transfer_count} plików "
                f"({format_bytes(needed)})"
            )

        space_bar = ctk.CTkFrame(root, fg_color=space_bg, corner_radius=8)
        space_bar.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(
            space_bar,
            text=space_msg,
            font=(theme.FONT_FAMILY, 12, "bold"),
            text_color=space_fg,
            anchor="w",
            wraplength=760,
            justify="left",
        ).pack(fill="x", padx=12, pady=7)

        if self.summary.errors:
            err_bar = ctk.CTkFrame(root, fg_color=theme.WARNING_BG, corner_radius=8)
            err_bar.pack(fill="x", pady=(0, 8))
            ctk.CTkLabel(
                err_bar,
                text=(
                    f"Uwaga: Nie udało się odczytać {len(self.summary.errors)} "
                    "elementów (zostaną pominięte i zapisane w raporcie)."
                ),
                font=(theme.FONT_FAMILY, 11),
                text_color=theme.WARNING,
                anchor="w",
            ).pack(fill="x", padx=12, pady=5)

        # Filtry tabeli w kompaktowej siatce 2x3 (mieści się nawet na wąskim ekranie!)
        filter_grid = ctk.CTkFrame(root, fg_color="transparent")
        filter_grid.pack(fill="x", pady=(0, 6))
        filter_grid.grid_columnconfigure((0, 1, 2), weight=1, uniform="flt")

        filter_defs = [
            ("TO_COPY", f"Do skopiowania ({self.summary.planned_transfer_count})"),
            ("NEW", f"Nowe ({self.summary.new_count})"),
            ("OVERWRITE", f"Zastąpione ({self.summary.overwrite_count})"),
            ("ASK", f"Do decyzji ({self.summary.ask_count})"),
            ("SKIP", f"Pominięte ({self.summary.skip_count})"),
            ("ALL", f"Wszystkie ({self.summary.total_files_scanned})"),
        ]
        for idx, (key, label) in enumerate(filter_defs):
            r, c = divmod(idx, 3)
            btn = ctk.CTkButton(
                filter_grid,
                text=label,
                height=28,
                font=(theme.FONT_FAMILY, 11),
                corner_radius=8,
                command=lambda k=key: self._set_filter(k),
            )
            btn.grid(row=r, column=c, sticky="ew", padx=2, pady=2)
            self._filter_buttons[key] = btn

        self._limit_label = ctk.CTkLabel(
            root,
            text="",
            font=(theme.FONT_FAMILY, 11),
            text_color=theme.TEXT_MUTED,
            anchor="e",
        )
        self._limit_label.pack(fill="x", pady=(0, 4))

        # Przyciski dolne przypięte ZAWSZE u dołu okna (widoczne także przy wysokim DPI)
        footer = ctk.CTkFrame(root, fg_color="transparent")
        footer.pack(side="bottom", fill="x", pady=(10, 0))

        ctk.CTkButton(
            footer,
            text="Zamknij podgląd",
            height=38,
            width=145,
            font=(theme.FONT_FAMILY, 12),
            fg_color=theme.NEUTRAL_BTN,
            hover_color=theme.NEUTRAL_BTN_HOVER,
            text_color=theme.NEUTRAL_BTN_TEXT,
            corner_radius=10,
            command=self._close,
        ).pack(side="left")

        can_copy = self.summary.planned_transfer_count > 0
        start_text = (
            f"Rozpocznij kopiowanie ({self.summary.planned_transfer_count})"
            if can_copy
            else "Wszystkie pliki są już aktualne"
        )
        ctk.CTkButton(
            footer,
            text=start_text,
            height=38,
            width=250,
            font=(theme.FONT_FAMILY, 12, "bold"),
            fg_color=theme.SUCCESS_BTN if can_copy else theme.NEUTRAL_BTN,
            hover_color=theme.SUCCESS_BTN_HOVER if can_copy else theme.NEUTRAL_BTN,
            text_color="#FFFFFF" if can_copy else theme.TEXT_MUTED,
            corner_radius=10,
            state="normal" if can_copy else "disabled",
            command=self._confirm_start,
        ).pack(side="right")

        # Tabela plików (ttk.Treeview w spójnym szarym stylu niezależnym od Windows)
        table_card = ctk.CTkFrame(
            root,
            fg_color=theme.BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        table_card.pack(fill="both", expand=True)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "KopiaPreview.Treeview",
            background=theme.BG_INPUT,
            foreground=theme.TEXT_PRIMARY,
            fieldbackground=theme.BG_INPUT,
            rowheight=25,
            font=(theme.FONT_FAMILY, 10),
            borderwidth=0,
        )
        style.configure(
            "KopiaPreview.Treeview.Heading",
            background=theme.BG_TABLE_HEAD,
            foreground=theme.TEXT_PRIMARY,
            font=(theme.FONT_FAMILY, 10, "bold"),
            relief="flat",
        )
        style.map(
            "KopiaPreview.Treeview",
            background=[("selected", theme.BG_SELECTED)],
            foreground=[("selected", theme.TEXT_PRIMARY)],
        )
        style.configure(
            "KopiaPreview.Vertical.TScrollbar",
            background=theme.SCROLLBAR_BG,
            troughcolor=theme.BG_SUBTLE,
            bordercolor=theme.BORDER_DEFAULT,
            arrowcolor=theme.TEXT_PRIMARY,
        )

        columns = ("path", "size", "action", "reason")
        self.tree = ttk.Treeview(
            table_card,
            columns=columns,
            show="headings",
            style="KopiaPreview.Treeview",
        )
        self.tree.heading("path", text="Plik", anchor="w")
        self.tree.heading("size", text="Rozmiar", anchor="e")
        self.tree.heading("action", text="Co zrobi program", anchor="w")
        self.tree.heading("reason", text="Szczegóły", anchor="w")

        self.tree.column("path", width=280, minwidth=140, anchor="w")
        self.tree.column("size", width=85, minwidth=70, anchor="e", stretch=False)
        self.tree.column("action", width=135, minwidth=105, anchor="w", stretch=False)
        self.tree.column("reason", width=180, minwidth=110, anchor="w")

        v_scroll = ttk.Scrollbar(
            table_card,
            orient="vertical",
            command=self.tree.yview,
            style="KopiaPreview.Vertical.TScrollbar",
        )
        self.tree.configure(yscrollcommand=v_scroll.set)

        self.tree.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        v_scroll.pack(side="right", fill="y", padx=(0, 4), pady=6)

        self._refresh_filter_styles()

    def _make_stat_card(
        self,
        parent: tk.Misc,
        col: int,
        title: str,
        count: int,
        size: int,
        accent: str,
        bg: str,
        padx: Union[Tuple[int, int], int],
    ) -> None:
        card = ctk.CTkFrame(
            parent,
            fg_color=bg,
            corner_radius=10,
            border_width=1,
            border_color=theme.BORDER_DEFAULT,
        )
        card.grid(row=0, column=col, sticky="nsew", padx=padx)

        ctk.CTkLabel(
            card,
            text=title,
            font=(theme.FONT_FAMILY, 11),
            text_color=theme.TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", padx=10, pady=(6, 1))

        ctk.CTkLabel(
            card,
            text=str(count),
            font=(theme.FONT_FAMILY, 19, "bold"),
            text_color=accent,
            anchor="w",
        ).pack(fill="x", padx=10)

        ctk.CTkLabel(
            card,
            text=format_bytes(size),
            font=(theme.FONT_FAMILY, 10),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        ).pack(fill="x", padx=10, pady=(0, 6))

    def _set_filter(self, key: str) -> None:
        self._active_filter = key
        self._refresh_filter_styles()
        self._populate_table()

    def _refresh_filter_styles(self) -> None:
        for key, btn in self._filter_buttons.items():
            if key == self._active_filter:
                btn.configure(
                    fg_color=theme.PRIMARY,
                    hover_color=theme.PRIMARY_HOVER,
                    text_color="#FFFFFF",
                )
            else:
                btn.configure(
                    fg_color=theme.NEUTRAL_BTN,
                    hover_color=theme.NEUTRAL_BTN_HOVER,
                    text_color=theme.NEUTRAL_BTN_TEXT,
                )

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
        shown = filtered[:MAX_PREVIEW_ROWS]
        for item in shown:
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
            self._limit_label.configure(
                text=f"Pokazano pierwsze {MAX_PREVIEW_ROWS} z {len(filtered)} plików"
            )
        elif not filtered:
            self._limit_label.configure(text="Brak plików w tej kategorii")
        else:
            self._limit_label.configure(text=f"Pozycji na liście: {len(filtered)}")

    def _confirm_start(self) -> None:
        self.start_confirmed = True
        self.grab_release()
        self.destroy()

    def _close(self) -> None:
        self.start_confirmed = False
        self.grab_release()
        self.destroy()
