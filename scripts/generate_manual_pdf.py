"""
Generator szczegółowej, ilustrowanej instrukcji obsługi KopiaPlus w formacie PDF.

Uruchamia prawdziwe okna aplikacji KopiaPlus na realistycznych danych przykładowych,
wykonuje zrzuty ekranu z precyzyjnymi ponumerowanymi znacznikami przypiętymi do
współrzędnych widżetów, a następnie składa estetyczny, 6-stronicowy przewodnik PDF (A4)
z pełnymi polskimi znakami (czcionka Segoe UI).
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont, ImageGrab
from fpdf import FPDF

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kopiaplus import __app_name__, __author__, __version__
from kopiaplus.compat import configure_dpi_awareness
from kopiaplus.config import ConfigManager
from kopiaplus.models import (
    BackupProfile,
    ConflictMode,
    ConflictPromptInfo,
)
from kopiaplus.scanner import scan_folders
from kopiaplus.ui import theme
from kopiaplus.ui.app import KopiaPlusApp
from kopiaplus.ui.conflict_dialog import ConflictDialog
from kopiaplus.ui.preview_dialog import PreviewDialog

FONT_REGULAR = Path(r"C:\Windows\Fonts\segoeui.ttf")
FONT_BOLD = Path(r"C:\Windows\Fonts\segoeuib.ttf")
FONT_ITALIC = Path(r"C:\Windows\Fonts\segoeuii.ttf")


def _grab_window(win: object) -> Tuple[Image.Image, Tuple[int, int]]:
    """Przechwytuje dokładny obszar okna (bez ramki systemowej) w pikselach ekranu."""
    win.update_idletasks()  # type: ignore[attr-defined]
    win.update()  # type: ignore[attr-defined]
    time.sleep(0.35)
    win.update()  # type: ignore[attr-defined]

    x = win.winfo_rootx()  # type: ignore[attr-defined]
    y = win.winfo_rooty()  # type: ignore[attr-defined]
    w = win.winfo_width()  # type: ignore[attr-defined]
    h = win.winfo_height()  # type: ignore[attr-defined]
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
    return img, (x, y)


def _widget_rel_box(widget: object, origin: Tuple[int, int]) -> Tuple[int, int, int, int]:
    """Zwraca (x1, y1, x2, y2) widżetu względem lewego górnego rogu zrzutu."""
    wx = widget.winfo_rootx() - origin[0]  # type: ignore[attr-defined]
    wy = widget.winfo_rooty() - origin[1]  # type: ignore[attr-defined]
    ww = widget.winfo_width()  # type: ignore[attr-defined]
    wh = widget.winfo_height()  # type: ignore[attr-defined]
    return (wx, wy, wx + ww, wy + wh)


def _annotate_image(
    img: Image.Image,
    callouts: List[Tuple[str, Tuple[int, int, int, int], str, Tuple[int, int, int]]],
) -> Image.Image:
    """
    Rysuje na zrzucie ekranu czytelne, wygładzone (2x supersampling) ramki i
    ponumerowane kółka-znaczniki przypięte do konkretnych elementów interfejsu.
    """
    scale = 2
    base = img.convert("RGBA")
    overlay = Image.new("RGBA", (base.width * scale, base.height * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    font_size = 15 * scale
    try:
        font = ImageFont.truetype(str(FONT_BOLD), font_size)
    except OSError:
        font = ImageFont.load_default()

    radius = 14 * scale

    for label, (x1, y1, x2, y2), pos, color in callouts:
        rx1 = max(2, x1) * scale
        ry1 = max(2, y1) * scale
        rx2 = min(base.width - 3, x2) * scale
        ry2 = min(base.height - 3, y2) * scale
        if rx2 <= rx1 + 8 or ry2 <= ry1 + 8:
            continue

        draw.rounded_rectangle(
            [rx1, ry1, rx2, ry2],
            radius=8 * scale,
            outline=(color[0], color[1], color[2], 235),
            width=3 * scale,
        )

        if pos == "tr":
            cx = min((base.width - 18) * scale, rx2 - 6 * scale)
            cy = max(18 * scale, ry1 + 6 * scale)
        elif pos == "br":
            cx = min((base.width - 18) * scale, rx2 - 6 * scale)
            cy = min((base.height - 18) * scale, ry2 - 6 * scale)
        elif pos == "tl":
            cx = max(18 * scale, rx1 + 8 * scale)
            cy = max(18 * scale, ry1 + 8 * scale)
        else:
            cx = min((base.width - 18) * scale, rx2 - 8 * scale)
            cy = (ry1 + ry2) // 2

        draw.ellipse(
            [cx - radius - 3, cy - radius - 3, cx + radius + 3, cy + radius + 3],
            fill=(255, 255, 255, 255),
        )
        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            fill=(color[0], color[1], color[2], 255),
        )

        bbox = draw.textbbox((0, 0), label, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        tx = cx - tw / 2 - bbox[0]
        ty = cy - th / 2 - bbox[1]
        draw.text((tx, ty), label, fill=(255, 255, 255, 255), font=font)

    overlay_small = overlay.resize(base.size, Image.LANCZOS)
    combined = Image.alpha_composite(base, overlay_small)
    return combined.convert("RGB")


def capture_manual_screenshots(out_dir: Path) -> Dict[str, Path]:
    """Uruchamia prawdziwe okna KopiaPlus i zapisuje 4 ilustrowane zrzuty ekranu."""
    out_dir.mkdir(parents=True, exist_ok=True)
    configure_dpi_awareness()

    shots: Dict[str, Path] = {}
    c_blue = (30, 86, 197)
    c_green = (21, 128, 61)
    c_amber = (180, 83, 9)
    c_red = (185, 28, 28)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / "Dokumenty"
        dst = root / "Kopia_Dysk_USB"
        src.mkdir()
        dst.mkdir()

        base_ts = time.time() - 86400 * 5

        def make_file(base_dir: Path, rel: str, content: bytes, ts: float) -> None:
            p = base_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content)
            os.utime(str(p), (ts, ts))

        make_file(src, "Umowy\\Umowa_Najmu_2026.pdf", b"A" * 145_000, base_ts + 3600)
        make_file(src, "Zdjecia\\Wakacje_Morze_01.jpg", b"B" * 2_450_000, base_ts + 7200)
        make_file(src, "Zdjecia\\Wakacje_Morze_02.jpg", b"C" * 3_120_000, base_ts + 7300)
        make_file(src, "Finanse\\Budzet_Domowy_2026.xlsx", b"D" * 68_400, base_ts + 90_000)
        make_file(dst, "Finanse\\Budzet_Domowy_2026.xlsx", b"D" * 52_100, base_ts)
        make_file(src, "Notatki\\Lista_Spraw.docx", b"E" * 24_000, base_ts)
        make_file(dst, "Notatki\\Lista_Spraw.docx", b"E" * 24_000, base_ts)
        make_file(src, "Archiwum\\Faktura_Prad_2025.pdf", b"F" * 91_000, base_ts)
        make_file(dst, "Archiwum\\Faktura_Prad_2025.pdf", b"F" * 91_000, base_ts)

        cfg = ConfigManager(config_path=root / "cfg.json")
        cfg.upsert_profile(
            BackupProfile(
                name="Dokumenty -> Dysk 1TB",
                source_dir=str(src),
                dest_dir=str(dst),
                conflict_mode=ConflictMode.UPDATE_NEWER,
            )
        )

        app = KopiaPlusApp(config_manager=cfg)
        app.attributes("-topmost", True)
        app.geometry("920x710+60+20")
        app.lift()
        app.update()
        time.sleep(0.4)

        try:
            # --- ZRZUT 1: Główne okno (góra: Profil + Krok 1 + Krok 2) ---
            # Podstawiamy czytelne przykładowe ścieżki bez brzydkiego AppData\Local\Temp
            app._source_var.set("C:\\Users\\Jan\\Dokumenty")
            app._dest_var.set("E:\\Kopia_Dokumenty")
            app._folder_status_box.configure(fg_color=theme.SUCCESS_BG)
            app._folder_status_lbl.configure(
                text="Ścieżki są poprawne.  •  Wolne miejsce na dysku docelowym: 842,5 GB.",
                text_color=theme.SUCCESS,
            )
            app.update()

            img1, orig1 = _grab_window(app)
            callouts1 = [
                ("1", _widget_rel_box(app._profile_menu, orig1), "tr", c_blue),
                ("2", _widget_rel_box(app._browse_src_btn, orig1), "tr", c_blue),
                ("3", _widget_rel_box(app._browse_dst_btn, orig1), "tr", c_blue),
                ("4", _widget_rel_box(app._folder_status_box, orig1), "tr", c_green),
                (
                    "5",
                    _widget_rel_box(app._mode_cards[ConflictMode.UPDATE_NEWER], orig1),
                    "tr",
                    c_green,
                ),
            ]
            p1 = out_dir / "shot1_main_top.png"
            _annotate_image(img1, callouts1).save(p1, "PNG")
            shots["main_top"] = p1

            # --- ZRZUT 2: Rozwinięte Dodatkowe ustawienia + Krok 3 + Postęp ---
            app.geometry("920x820+60+10")
            app._preview_btn.configure(state="normal")
            app._start_btn.configure(state="normal")
            app._toggle_advanced()
            app._progress_bar.set(0.68)
            app._percent_lbl.configure(text="68%")
            app._status_lbl.configure(text="Kopiowanie plików (4 / 6)...")
            app._metrics_lbl.configure(
                text="Prędkość: 92,4 MB/s   •   Pozostało: 12 s   •   Dane: 3,9 MB / 5,8 MB"
            )
            app._current_file_lbl.configure(
                text="Bieżący plik: Zdjecia\\Wakacje_Morze_02.jpg"
            )
            app._counters_lbl.configure(
                text="Nowe: 3   |   Zastąpione: 1   |   Pominięte: 2   |   Błędy: 0"
            )
            app.update()
            # Przewiń idealnie tak, aby widać było pełne Dodatkowe ustawienia i cały Krok 3
            app._scroll._parent_canvas.yview_moveto(1.0)
            app.update()
            time.sleep(0.35)

            img2, orig2 = _grab_window(app)
            callouts2 = [
                ("1", _widget_rel_box(app._chk_verify_sha, orig2), "tr", c_blue),
                ("2", _widget_rel_box(app._tag_usb_btn, orig2), "tr", c_blue),
                ("3", _widget_rel_box(app._preview_btn, orig2), "tr", c_blue),
                ("4", _widget_rel_box(app._start_btn, orig2), "tr", c_green),
                ("5", _widget_rel_box(app._progress_bar, orig2), "tr", c_amber),
            ]
            p2 = out_dir / "shot2_main_bottom.png"
            _annotate_image(img2, callouts2).save(p2, "PNG")
            shots["main_bottom"] = p2

            # --- ZRZUT 3: Okno Podglądu przed kopiowaniem (Dry-Run) ---
            summary = scan_folders(src, dst, ConflictMode.UPDATE_NEWER)
            preview = PreviewDialog(app, summary)
            preview.attributes("-topmost", True)
            preview.geometry("860x620+90+30")
            preview.lift()
            preview.update()
            time.sleep(0.4)

            # Znajdź zielony przycisk "Rozpocznij kopiowanie" w stopce okna podglądu
            import customtkinter as ctk

            start_preview_btn = None

            def _find_preview_start(w: object) -> None:
                nonlocal start_preview_btn
                for ch in w.winfo_children():  # type: ignore[attr-defined]
                    if isinstance(ch, ctk.CTkButton):
                        try:
                            if "Rozpocznij kopiowanie" in str(ch.cget("text")):
                                start_preview_btn = ch
                                return
                        except Exception:
                            pass
                    _find_preview_start(ch)

            _find_preview_start(preview)

            img3, orig3 = _grab_window(preview)
            callouts3 = [
                ("1", _widget_rel_box(preview._filter_buttons["TO_COPY"], orig3), "tr", c_blue),
                ("2", _widget_rel_box(preview.tree, orig3), "tr", c_blue),
            ]
            if start_preview_btn is not None:
                callouts3.append(("3", _widget_rel_box(start_preview_btn, orig3), "tr", c_green))
            p3 = out_dir / "shot3_preview.png"
            _annotate_image(img3, callouts3).save(p3, "PNG")
            shots["preview"] = p3
            preview._close()

            # --- ZRZUT 4: Okno Konfliktu (tryb ASK_USER) ---
            conflict_info = ConflictPromptInfo(
                relative_path=Path("Finanse\\Budzet_Domowy_2026.xlsx"),
                source_path=src / "Finanse\\Budzet_Domowy_2026.xlsx",
                dest_path=dst / "Finanse\\Budzet_Domowy_2026.xlsx",
                source_size=68_400,
                source_mtime=base_ts + 90_000,
                dest_size=52_100,
                dest_mtime=base_ts,
            )
            conflict = ConflictDialog(app, conflict_info)
            conflict.attributes("-topmost", True)
            conflict.geometry("640x520+140+60")
            conflict.lift()
            conflict.update()
            time.sleep(0.4)

            img4, orig4 = _grab_window(conflict)
            # Znajdź kluczowe elementy w oknie konfliktu
            badge_box = None
            chk_box = None
            over_btn = None
            cancel_btn = None

            def _walk_widgets(w: object) -> None:
                nonlocal badge_box, chk_box, over_btn, cancel_btn
                for ch in w.winfo_children():  # type: ignore[attr-defined]
                    if isinstance(ch, (ctk.CTkLabel, ctk.CTkCheckBox, ctk.CTkButton)):
                        try:
                            txt = str(ch.cget("text"))
                            if "Plik ze źródła jest NOWSZY" in txt:
                                badge_box = _widget_rel_box(ch, orig4)
                            elif "Zastosuj ten wybór" in txt:
                                chk_box = _widget_rel_box(ch, orig4)
                            elif "Zastąp" in txt and "nadpisz" in txt:
                                over_btn = _widget_rel_box(ch, orig4)
                            elif "Przerwij całe kopiowanie" in txt:
                                cancel_btn = _widget_rel_box(ch, orig4)
                        except Exception:
                            pass
                    _walk_widgets(ch)

            _walk_widgets(conflict)
            callouts4: List[Tuple[str, Tuple[int, int, int, int], str, Tuple[int, int, int]]] = []
            if badge_box:
                callouts4.append(("1", badge_box, "tr", c_blue))
            if chk_box:
                callouts4.append(("2", chk_box, "tr", c_blue))
            if over_btn:
                callouts4.append(("3", over_btn, "tr", c_green))
            if cancel_btn:
                callouts4.append(("4", cancel_btn, "tr", c_red))

            p4 = out_dir / "shot4_conflict.png"
            _annotate_image(img4, callouts4).save(p4, "PNG")
            shots["conflict"] = p4
            conflict.grab_release()
            conflict.destroy()
        finally:
            app.destroy()

    return shots


class ManualPDF(FPDF):
    """Spójny szablon dokumentu PDF A4 z nagłówkiem, stopką i obsługą polskich znaków."""

    def __init__(self) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.set_auto_page_break(auto=True, margin=15)
        self.add_font("Segoe", "", str(FONT_REGULAR))
        self.add_font("Segoe", "B", str(FONT_BOLD))
        self.add_font("Segoe", "I", str(FONT_ITALIC))
        self.alias_nb_pages()

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.set_font("Segoe", "", 8.5)
        self.set_text_color(90, 104, 122)
        self.cell(0, 5.5, f"{__app_name__} {__version__} — Instrukcja obsługi użytkownika", align="L")
        self.ln(5)
        self.set_draw_color(190, 200, 214)
        self.set_line_width(0.3)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3.5)

    def footer(self) -> None:
        self.set_y(-12.5)
        self.set_draw_color(190, 200, 214)
        self.set_line_width(0.3)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(1.8)
        self.set_font("Segoe", "", 8.5)
        self.set_text_color(90, 104, 122)
        self.cell(
            0,
            5.5,
            f"{__app_name__} v{__version__}  •  Autor: {__author__}    |    Strona {self.page_no()} z {{nb}}",
            align="C",
        )

    def section_heading(self, num: str, title: str) -> None:
        self.ln(1.5)
        y = self.get_y()
        self.set_fill_color(30, 86, 197)
        self.set_text_color(255, 255, 255)
        self.set_font("Segoe", "B", 11)
        self.cell(8.5, 7.5, num, align="C", fill=True)
        self.set_x(self.get_x() + 3)
        self.set_text_color(20, 28, 39)
        self.set_font("Segoe", "B", 13)
        self.cell(0, 7.5, title, new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(185, 198, 214)
        self.set_line_width(0.4)
        self.line(self.l_margin, y + 8.6, self.w - self.r_margin, y + 8.6)
        self.ln(2.5)

    def body_text(self, text: str, space_after: float = 2.2) -> None:
        self.set_text_color(30, 41, 59)
        self.set_font("Segoe", "", 9.8)
        self.multi_cell(0, 5.2, text)
        if space_after > 0:
            self.ln(space_after)

    def info_box(
        self,
        title: str,
        lines: List[str],
        fill_rgb: Tuple[int, int, int],
        border_rgb: Tuple[int, int, int],
        title_rgb: Tuple[int, int, int],
    ) -> None:
        x = self.l_margin
        w = self.w - self.l_margin - self.r_margin
        pad = 3.8
        line_h = 5.0
        self.set_font("Segoe", "", 9.4)

        total_h = pad * 2 + 6.5
        for ln_txt in lines:
            wrapped = self.multi_cell(w - pad * 2, line_h, ln_txt, dry_run=True, output="LINES")
            total_h += len(wrapped) * line_h + 1.0

        start_y = self.get_y()
        self.set_fill_color(*fill_rgb)
        self.set_draw_color(*border_rgb)
        self.set_line_width(0.5)
        self.rect(x, start_y, w, total_h, style="DF")

        self.set_xy(x + pad, start_y + pad)
        self.set_font("Segoe", "B", 10.3)
        self.set_text_color(*title_rgb)
        self.cell(w - pad * 2, 5.8, title, new_x="LMARGIN", new_y="NEXT")

        self.set_font("Segoe", "", 9.4)
        self.set_text_color(24, 34, 48)
        for ln_txt in lines:
            self.set_x(x + pad)
            self.multi_cell(w - pad * 2, line_h, ln_txt)
            self.ln(0.8)

        self.set_y(max(self.get_y() + 1.5, start_y + total_h + 3))

    def embed_screenshot(
        self, img_path: Path, caption: str, max_w: float = 176.0, max_h: float = 132.0
    ) -> None:
        with Image.open(img_path) as im:
            iw, ih = im.size
        ratio = min(max_w / iw, max_h / ih)
        disp_w = iw * ratio
        disp_h = ih * ratio

        x = self.l_margin + (self.w - self.l_margin - self.r_margin - disp_w) / 2
        y = self.get_y()
        self.set_draw_color(145, 160, 178)
        self.set_line_width(0.4)
        self.rect(x - 0.6, y - 0.6, disp_w + 1.2, disp_h + 1.2)
        self.image(str(img_path), x=x, y=y, w=disp_w, h=disp_h)
        self.set_y(y + disp_h + 2)
        self.set_font("Segoe", "I", 8.6)
        self.set_text_color(75, 89, 110)
        self.multi_cell(0, 4.4, caption, align="C")
        self.ln(2.5)

    def legend_item(
        self,
        badge: str,
        title: str,
        desc: str,
        badge_rgb: Tuple[int, int, int] = (30, 86, 197),
    ) -> None:
        """Element legendy z równym wcięciem lewej krawędzi (zero przesunięcia drugiej linii)."""
        orig_l = self.l_margin
        y = self.get_y()

        self.set_fill_color(*badge_rgb)
        self.set_text_color(255, 255, 255)
        self.set_font("Segoe", "B", 9)
        self.set_xy(orig_l, y + 0.3)
        self.cell(6.5, 5.2, badge, align="C", fill=True)

        text_x = orig_l + 9.0
        self.set_left_margin(text_x)
        self.set_xy(text_x, y)
        self.set_text_color(20, 28, 39)
        self.set_font("Segoe", "", 9.4)
        self.multi_cell(0, 5.0, f"**{title}** — {desc}", markdown=True)
        self.set_left_margin(orig_l)
        self.set_x(orig_l)
        self.ln(1.3)


def _prepare_logo_png(tmp_dir: Path) -> Optional[Path]:
    ico = REPO_ROOT / "icon.ico"
    if not ico.exists():
        return None
    out = tmp_dir / "logo.png"
    with Image.open(ico) as im:
        im.convert("RGBA").resize((128, 128), Image.LANCZOS).save(out, "PNG")
    return out


def build_pdf_manual(shots: Dict[str, Path], output_pdf: Path, tmp_dir: Path) -> None:
    pdf = ManualPDF()
    pdf.set_title(f"{__app_name__} v{__version__} — Instrukcja obsługi")
    pdf.set_author(__author__)
    pdf.set_creator(f"{__app_name__} v{__version__}")
    pdf.set_subject("Ilustrowana instrukcja archiwizacji plików KopiaPlus")
    pdf.set_margins(16, 14, 16)

    # =========================================================================
    # STRONA 1: Okładka, 3 zasady bezpieczeństwa + Tabela 4 trybów kopiowania
    # =========================================================================
    pdf.add_page()

    banner_x = pdf.l_margin
    banner_y = pdf.get_y()
    banner_w = pdf.w - pdf.l_margin - pdf.r_margin
    banner_h = 30

    pdf.set_fill_color(202, 211, 223)
    pdf.set_draw_color(145, 160, 178)
    pdf.set_line_width(0.5)
    pdf.rect(banner_x, banner_y, banner_w, banner_h, style="DF")

    logo_png = _prepare_logo_png(tmp_dir)
    text_left = banner_x + 6
    if logo_png is not None:
        pdf.image(str(logo_png), x=banner_x + 5, y=banner_y + 4, w=22, h=22)
        text_left = banner_x + 32

    pdf.set_xy(text_left, banner_y + 4)
    pdf.set_font("Segoe", "B", 20)
    pdf.set_text_color(30, 86, 197)
    pdf.cell(0, 9, f"{__app_name__} — Instrukcja obsługi")

    pdf.set_xy(text_left, banner_y + 13.8)
    pdf.set_font("Segoe", "", 10.5)
    pdf.set_text_color(30, 41, 59)
    pdf.cell(0, 6, "Ilustrowany przewodnik krok po kroku: bezpieczna kopia Twoich plików")

    pdf.set_xy(text_left, banner_y + 21)
    pdf.set_font("Segoe", "I", 9)
    pdf.set_text_color(75, 89, 110)
    pdf.cell(
        0,
        5,
        f"Wersja: {__version__}   •   Autor: {__author__}   •   Zgodność: Windows 7 SP1, 8.1, 10 oraz 11",
    )

    pdf.set_y(banner_y + banner_h + 6)

    pdf.body_text(
        "KopiaPlus to prosty program stworzony do bezpiecznego kopiowania dokumentów, zdjęć i "
        "projektów na dysk przenośny USB, pendrive lub drugi dysk. Został zaprojektowany tak, aby "
        "nie dało się przypadkiem skasować ani uszkodzić Twoich danych."
    )

    pdf.info_box(
        title="3 żelazne zasady bezpieczeństwa KopiaPlus",
        lines=[
            "1. Pliki źródłowe są TYLKO ODCZYTYWANE — program nigdy niczego nie usuwa ani nie modyfikuje w folderze źródłowym na Twoim komputerze.",
            "2. Brak automatycznego usuwania w kopii — stare pliki na dysku docelowym pozostają bezpieczne, nawet jeśli usuniesz je później z komputera.",
            "3. Zapis atomowy i kopia 1:1 — pliki w kopii są zwykłymi plikami (otworzysz je na każdym komputerze), a nagłe odpięcie USB lub brak prądu nie uszkodzi starej wersji pliku.",
        ],
        fill_rgb=(205, 227, 214),
        border_rgb=(120, 172, 143),
        title_rgb=(20, 83, 45),
    )

    pdf.section_heading("1", "Który tryb traktowania plików wybrać?")
    pdf.body_text(
        "Nowe pliki (których jeszcze nie ma w kopii) są kopiowane ZAWSZE. Cztery duże karty w oknie "
        "programu określają wyłącznie to, co ma się wydarzyć, gdy na dysku docelowym istnieje już plik "
        "o tej samej nazwie:"
    )

    col_w = [44, 52, 82]
    headers = ["Tryb w programie", "Kiedy najlepiej go użyć?", "Co dokładnie zrobi program?"]
    pdf.set_fill_color(201, 210, 221)
    pdf.set_draw_color(155, 168, 185)
    pdf.set_text_color(20, 28, 39)
    pdf.set_font("Segoe", "B", 9.4)
    for w, h_txt in zip(col_w, headers):
        pdf.cell(w, 7.5, h_txt, border=1, align="L", fill=True)
    pdf.ln()

    rows = [
        (
            "Aktualizuj tylko nowe i zmienione\n(ZALECANE)",
            "Na co dzień — regularne kopie co tydzień lub co miesiąc.",
            "Skopiuje nowe pliki i nadpisze tylko te, które zmieniły się na komputerze (nowsza data lub inny rozmiar). Niezmienione pliki pominie — działa bardzo szybko.",
            (210, 231, 218),
        ),
        (
            "Tylko nowe pliki\n(nigdy nie nadpisuj)",
            "Gdy chcesz wyłącznie dograć brakujące pliki bez ruszania istniejących.",
            "Skopiuje wyłącznie pliki, których jeszcze nie ma w kopii. Istniejących plików w kopii w ogóle nie nadpisuje.",
            (231, 236, 242),
        ),
        (
            "Pytaj mnie za każdym razem\n(PEŁNA KONTROLA)",
            "Gdy chcesz samodzielnie decydować o każdej powtórce pliku.",
            "Nowe pliki skopiuje sam, a przy powtórce zatrzyma się, pokaże datę i rozmiar obu wersji i pozwoli wybrać: Pomiń, Zastąp albo Zachowaj oba.",
            (231, 236, 242),
        ),
        (
            "Zastąp wszystkie pliki\n(NADPISUJE)",
            "Gdy chcesz zrobić świeżą, pełną kopię od zera.",
            "Skopiuje wszystko ponownie, zastępując istniejące pliki o tej samej nazwie. Przed startem poprosi o dodatkowe potwierdzenie.",
            (235, 222, 194),
        ),
    ]

    for mode_txt, when_txt, what_txt, bg_rgb in rows:
        y_start = pdf.get_y()
        pdf.set_font("Segoe", "", 9)
        h1 = len(pdf.multi_cell(col_w[0] - 3, 4.7, mode_txt, dry_run=True, output="LINES")) * 4.7 + 4
        h2 = len(pdf.multi_cell(col_w[1] - 3, 4.7, when_txt, dry_run=True, output="LINES")) * 4.7 + 4
        h3 = len(pdf.multi_cell(col_w[2] - 3, 4.7, what_txt, dry_run=True, output="LINES")) * 4.7 + 4
        row_h = max(h1, h2, h3, 14)

        pdf.set_fill_color(*bg_rgb)
        pdf.set_draw_color(160, 172, 188)
        x_cur = pdf.l_margin
        for cw in col_w:
            pdf.rect(x_cur, y_start, cw, row_h, style="DF")
            x_cur += cw

        pdf.set_xy(pdf.l_margin + 1.5, y_start + 2)
        pdf.set_font("Segoe", "B", 8.9)
        pdf.set_text_color(20, 28, 39)
        pdf.multi_cell(col_w[0] - 3, 4.7, mode_txt)

        pdf.set_xy(pdf.l_margin + col_w[0] + 1.5, y_start + 2)
        pdf.set_font("Segoe", "", 8.9)
        pdf.multi_cell(col_w[1] - 3, 4.7, when_txt)

        pdf.set_xy(pdf.l_margin + col_w[0] + col_w[1] + 1.5, y_start + 2)
        pdf.multi_cell(col_w[2] - 3, 4.7, what_txt)

        pdf.set_y(y_start + row_h)

    pdf.ln(5)
    pdf.info_box(
        title="Szybka ściągawka — 4 kroki przy każdej kopii",
        lines=[
            "Krok 1: Podłącz dysk przenośny USB  ->  Krok 2: Uruchom KopiaPlus.exe  ->  Krok 3: Wskaż foldery (lub wybierz zapisany profil) i kliknij „Rozpocznij kopiowanie”  ->  Krok 4: Po komunikacie „Gotowe!” bezpiecznie wysuń dysk USB.",
        ],
        fill_rgb=(200, 217, 238),
        border_rgb=(135, 167, 212),
        title_rgb=(30, 58, 138),
    )

    # =========================================================================
    # STRONA 2: Główne okno — Krok 1 (foldery) i Krok 2 (tryby) + Rys. 1
    # =========================================================================
    pdf.add_page()
    pdf.section_heading("2", "Uruchomienie programu, wybór folderów i trybu pracy")
    pdf.body_text(
        "Podłącz dysk przenośny USB i poczekaj chwilę, aż pojawi się w oknie „Ten komputer” "
        "(np. jako Dysk E:). Otwórz folder KopiaPlus i kliknij dwukrotnie KopiaPlus.exe. "
        "Jeśli na Windows 10/11 pojawi się niebieskie okno ochrony SmartScreen, kliknij "
        "„Więcej informacji” -> „Uruchom mimo to” (pojawia się tylko przy pierwszym uruchomieniu)."
    )

    pdf.embed_screenshot(
        shots["main_top"],
        caption="Rys. 1. Główne okno programu KopiaPlus — profile, wybór folderów oraz 4 karty trybów kopiowania.",
        max_w=174,
        max_h=128,
    )

    pdf.legend_item("1", "Lista profili (opcjonalnie)", "Umożliwia wybranie zapisanych wcześniej ustawień jednym kliknięciem. Obok znajdują się przyciski „Zapisz profil” oraz „Usuń”, a po prawej „Raporty”.", (30, 86, 197))
    pdf.legend_item("2", "Skąd kopiować (folder źródłowy)", "Kliknij „Wybierz folder...” i wskaż folder na komputerze, który chcesz zabezpieczyć (np. Dokumenty albo Zdjęcia).", (30, 86, 197))
    pdf.legend_item("3", "Dokąd zapisać kopię (folder docelowy)", "Kliknij „Wybierz folder...” i wskaż folder na dysku przenośnym USB (np. E:\\Kopia_Dokumenty).", (30, 86, 197))
    pdf.legend_item("4", "Pasek sprawdzenia ścieżek i miejsca", "Zielony komunikat potwierdza poprawność ścieżek i pokazuje wolne miejsce na dysku. Czerwony komunikat podpowie, jeśli np. wybrałeś ten sam folder dwa razy.", (21, 128, 61))
    pdf.legend_item("5", "Karty wyboru trybu kopiowania", "Kliknij wybraną kartę (zaznaczona ma wyraźną ramkę). Na co dzień wybierz zieloną opcję „Aktualizuj tylko nowe i zmienione”.", (21, 128, 61))

    # =========================================================================
    # STRONA 3: Opcje dodatkowe, Podgląd, Start i pasek postępu + Rys. 2
    # =========================================================================
    pdf.add_page()
    pdf.section_heading("3", "Uruchomienie kopii, postęp pracy i ustawienia dodatkowe")
    pdf.body_text(
        "Przewiń okno w dół do Sekcji 3. Sekcja „Dodatkowe ustawienia” jest domyślnie zwinięta, "
        "aby ekran pozostał przejrzysty — możesz ją rozwinąć kliknięciem, jeśli chcesz włączyć "
        "weryfikację SHA-256 lub oznaczyć dysk USB."
    )

    pdf.embed_screenshot(
        shots["main_bottom"],
        caption="Rys. 2. Rozwinięte „Dodatkowe ustawienia” oraz Sekcja 3: Podgląd, Start i pasek postępu w trakcie pracy.",
        max_w=174,
        max_h=130,
    )

    pdf.legend_item("1", "Weryfikacja zapisu SHA-256 (opcjonalna)", "Po zapisaniu każdego pliku program ponownie go odczytuje i sprawdza co do bajtu poprawność zapisu. Wolniejsze, ale daje maksymalną pewność.", (30, 86, 197))
    pdf.legend_item("2", "Oznacz dysk docelowy (USB)", "Zapisuje niewielki plik-znacznik na dysku USB. Po zapisaniu profilu program rozpozna ten dysk nawet wtedy, gdy Windows przypisze mu inną literę (np. F: zamiast E:).", (30, 86, 197))
    pdf.legend_item("3", "Sprawdź przed kopiowaniem (Podgląd)", "Uruchamia bezpieczną symulację (bez kopiowania) i otwiera szczegółowe podsumowanie plików do skopiowania.", (30, 86, 197))
    pdf.legend_item("4", "Rozpocznij kopiowanie", "Startuje właściwe kopiowanie. W trakcie pracy pojawią się przyciski „Wstrzymaj” (pauza) i „Przerwij” (bezpieczne zatrzymanie).", (21, 128, 61))
    pdf.legend_item("5", "Pasek postępu i liczniki na żywo", "Widać procent ukończenia, prędkość, szacowany czas do końca, nazwę bieżącego pliku oraz liczniki Nowe / Zastąpione / Pominięte / Błędy.", (180, 83, 9))

    # =========================================================================
    # STRONA 4: Okno Podglądu przed kopiowaniem (Dry-Run) + Rys. 3
    # =========================================================================
    pdf.add_page()
    pdf.section_heading("4", "Okno „Podgląd przed kopiowaniem” (bezpieczna symulacja)")
    pdf.body_text(
        "Gdy klikniesz „Sprawdź przed kopiowaniem (Podgląd)”, program szybko porówna oba foldery "
        "bez zapisywania ani jednego pliku. Dzięki temu jeszcze przed startem wiesz dokładnie, ile "
        "danych zostanie przeniesionych i czy wystarczy miejsca na dysku docelowym."
    )

    pdf.embed_screenshot(
        shots["preview"],
        caption="Rys. 3. Okno podglądu — kafelki statystyk, kontrola wolnego miejsca, filtry oraz przycisk bezpośredniego startu.",
        max_w=174,
        max_h=126,
    )

    pdf.legend_item("1", "Kafelki statystyk, miejsce na dysku i filtry", "Górne kafelki pokazują liczbę i rozmiar plików nowych, do zastąpienia, do decyzji i pominiętych. Zielony pasek potwierdza, że wystarczy miejsca na dysku. Filtrami możesz zawęzić listę.", (30, 86, 197))
    pdf.legend_item("2", "Szczegółowa lista plików", "Każdy wiersz pokazuje nazwę pliku, rozmiar, planowaną akcję oraz czytelny powód (np. „Nowsza wersja i inny rozmiar” lub „Pliku jeszcze nie ma w kopii”).", (30, 86, 197))
    pdf.legend_item("3", "Rozpocznij kopiowanie", "Jeśli plan się zgadza, kliknij ten zielony przycisk — kopiowanie ruszy natychmiast bez ponownego skanowania folderów. Jeśli chcesz coś zmienić, kliknij „Zamknij podgląd”.", (21, 128, 61))

    # =========================================================================
    # STRONA 5: Okno Konfliktu (tryb Pytaj mnie za każdym razem) + Rys. 4
    # =========================================================================
    pdf.add_page()
    pdf.section_heading("5", "Okno „Plik już istnieje” (tryb „Pytaj mnie za każdym razem”)")
    pdf.body_text(
        "Jeśli w Sekcji 2 wybrałeś tryb „Pytaj mnie za każdym razem”, program skopiuje wszystkie "
        "nowe pliki automatycznie, a zatrzyma się wyłącznie przy plikach o nazwie już obecnej w kopii. "
        "Zobaczysz wtedy przejrzyste okno porównania obu wersji:"
    )

    pdf.embed_screenshot(
        shots["conflict"],
        caption="Rys. 4. Okno decyzji przy powtarzającym się pliku — porównanie rozmiaru i daty obu wersji obok siebie.",
        max_w=156,
        max_h=124,
    )

    pdf.legend_item("1", "Podpowiedź porównania", "Wyraźny pasek od razu mówi, czy plik ze źródła jest nowszy, starszy, ma inny rozmiar czy wygląda identycznie. Pod nim widzisz dokładny rozmiar i datę obu plików.", (30, 86, 197))
    pdf.legend_item("2", "Zastosuj dla wszystkich", "Zaznacz to pole, jeśli chcesz zastosować swój wybór automatycznie do wszystkich kolejnych powtarzających się plików podczas tej sesji.", (30, 86, 197))
    pdf.legend_item("3", "Trzy bezpieczne decyzje", "Pomiń (zostawia plik w kopii bez zmian), Zastąp (nadpisuje nowym plikiem) lub Zachowaj oba (zapisuje nowy plik obok pod nazwą np. „Budzet_Domowy_2026 (kopia 2).xlsx”).", (21, 128, 61))
    pdf.legend_item("4", "Przerwij całe kopiowanie", "Bezpiecznie zatrzymuje całą operację — pliki już skopiowane wcześniej pozostają na dysku nienaruszone.", (185, 28, 28))

    # =========================================================================
    # STRONA 6: Profile, dyski USB, raporty oraz rozwiązywanie problemów (FAQ)
    # =========================================================================
    pdf.add_page()
    pdf.section_heading("6", "Zapisywanie profili i rozpoznawanie dysku USB")
    pdf.body_text("Aby przy kolejnych archiwizacjach nie wybierać ręcznie tych samych folderów:", space_after=1.4)
    pdf.body_text("1. Wskaż folder źródłowy, folder docelowy na dysku przenośnym oraz wybrany tryb pracy.", space_after=1.0)
    pdf.body_text("2. (Zalecane) Rozwiń „Dodatkowe ustawienia” i kliknij „Oznacz dysk docelowy” — program zapamięta ten konkretny dysk USB niezależnie od litery dysku.", space_after=1.0)
    pdf.body_text("3. Na górnym pasku kliknij „Zapisz profil” i wpisz prostą nazwę, np. „Dokumenty -> Dysk 1TB”.", space_after=1.0)
    pdf.body_text("4. Następnym razem podłącz dysk, uruchom KopiaPlus, wybierz profil z listy i kliknij „Rozpocznij kopiowanie”.", space_after=3.5)

    pdf.section_heading("7", "Po zakończeniu kopii i najczęstsze pytania (FAQ)")

    faqs = [
        (
            "Co zrobić po zakończeniu kopiowania?",
            "Po komunikacie „Zakończono pomyślnie!” możesz kliknąć „Otwórz raport” (zapisywany w folderze logs\\) "
            "lub „Otwórz folder docelowy”. Przed odpięciem dysku USB użyj w Windows ikony „Bezpieczne usuwanie sprzętu”.",
        ),
        (
            "Program zgłosił błąd przy 1–2 plikach („Plik jest otwarty w innym programie”)",
            "Zdarza się, gdy podczas kopii masz otwarty plik Excela lub Worda. Program nie przerywa pracy — kopiuje "
            "całą resztę, a zablokowany plik wypisuje na samej górze raportu. Zamknij ten dokument i uruchom kopię "
            "ponownie w trybie „Aktualizuj tylko nowe i zmienione” — dogra brakujący plik w kilka sekund.",
        ),
        (
            "Czy komputer uśpi się w trakcie długiego kopiowania?",
            "Nie — KopiaPlus automatycznie blokuje usypianie komputera na czas kopiowania (ekran może się wygasić, "
            "ale komputer i dysk pracują dalej). Po zakończeniu przywraca zwykłe ustawienia zasilania.",
        ),
        (
            "Odłączył się kabel USB lub zabrakło prądu — czy dane są bezpieczne?",
            "Tak. Pliki źródłowe są nietknięte, a stara kopia na dysku nie została uszkodzona dzięki zapisowi "
            "atomowemu. Podłącz dysk ponownie i uruchom kopię w trybie „Aktualizuj tylko nowe i zmienione”.",
        ),
        (
            "Komunikat o błędzie zapisu dużego pliku (> 4 GB) na starszym pendrive",
            "Starsze pendrive'y z systemem plików FAT32 nie obsługują pojedynczych plików większych niż 4 GB. "
            "Przenośne dyski 1 TB (NTFS / exFAT) nie mają tego ograniczenia.",
        ),
        (
            "Na starszym komputerze (Windows 7) przyciski wyglądają nieco klasyczniej",
            "To celowe zachowanie — na Windows 7 / 8.1 program automatycznie uruchamia lżejszy, w 100% stabilny "
            "tryb klasyczny w tej samej spokojnej szarej kolorystyce. Wszystkie funkcje i zabezpieczenia są identyczne.",
        ),
    ]

    for q, a in faqs:
        pdf.set_font("Segoe", "B", 9.8)
        pdf.set_text_color(30, 86, 197)
        pdf.multi_cell(0, 5.0, f"• {q}")
        pdf.set_font("Segoe", "", 9.3)
        pdf.set_text_color(35, 48, 66)
        pdf.set_left_margin(19)
        pdf.set_x(19)
        pdf.multi_cell(0, 4.9, a)
        pdf.set_left_margin(16)
        pdf.set_x(16)
        pdf.ln(2.0)

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(output_pdf))


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        print("1/3 Przechwytywanie prawdziwych zrzutów ekranu KopiaPlus...")
        shots = capture_manual_screenshots(tmp_dir / "shots")

        root_pdf = REPO_ROOT / "INSTRUKCJA_KopiaPlus.pdf"
        print(f"2/3 Generowanie PDF: {root_pdf}")
        build_pdf_manual(shots, root_pdf, tmp_dir)

        dist_dir = REPO_ROOT / "dist" / "KopiaPlus"
        if dist_dir.exists():
            dist_pdf = dist_dir / "INSTRUKCJA_KopiaPlus.pdf"
            shutil.copy2(str(root_pdf), str(dist_pdf))
            print(f"3/3 Skopiowano instrukcję PDF do: {dist_pdf}")
        else:
            print("3/3 Folder dist\\KopiaPlus nie istnieje — zapisano PDF w katalogu projektu.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
