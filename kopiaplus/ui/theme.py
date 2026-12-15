"""
Stonowana, poszarzona paleta kolorów i typografia dla KopiaPlus.

Wszystkie kolory są definiowane jawnie (bez dziedziczenia po motywie Windows),
dzięki czemu aplikacja wygląda tak samo czytelnie na Windows 7, 10 i 11 —
niezależnie od trybu ciemnego/jasnego czy nakładek systemowych.
"""

from __future__ import annotations

# Tła (przyjemne, poszarzone odcienie — zero rażącej bieli i zero smolistej czerni)
BG_APP = "#CFD6DF"          # główne tło okna (stonowany szary)
BG_HEADER = "#C4CCD7"       # górny pasek nagłówkowy
BG_CARD = "#DDE3EB"         # karty sekcji (lekko jaśniejszy szary)
BG_SUBTLE = "#D2D9E3"       # zagłębione panele (postęp, pasek statusu)
BG_INPUT = "#E7ECF2"        # pola tekstowe i wiersze tabeli (miękki jasnoszary)
BG_TABLE_HEAD = "#C9D2DD"   # nagłówki kolumn tabeli

BG_SELECTED = "#C5D8EE"       # zaznaczona karta trybu
BG_SELECTED_WARN = "#E6D9BB"  # zaznaczona karta trybu nadpisującego

# Obramowania
BORDER_DEFAULT = "#A7B3C3"
BORDER_SELECTED = "#1D4ED8"
BORDER_WARN = "#B45309"

# Tekst (wysoki kontrast na szarym tle, czytelny także na starszych monitorach)
TEXT_PRIMARY = "#141C27"
TEXT_SECONDARY = "#334155"
TEXT_MUTED = "#4A596E"

# Kolory akcji i stanów
PRIMARY = "#1E56C5"
PRIMARY_HOVER = "#1744A0"

SUCCESS = "#14532D"
SUCCESS_BG = "#C8DFD1"
SUCCESS_BORDER = "#78AC8F"
SUCCESS_BTN = "#15803D"
SUCCESS_BTN_HOVER = "#116630"

WARNING = "#7C2D12"
WARNING_BG = "#E8D9B5"
WARNING_BORDER = "#C5A35E"

DANGER = "#991B1B"
DANGER_BG = "#E7CBCB"
DANGER_BORDER = "#C78A8A"
DANGER_BTN = "#B91C1C"
DANGER_BTN_HOVER = "#991B1B"

INFO = "#1E3A8A"
INFO_BG = "#C8D9EE"
INFO_BORDER = "#87A7D4"

NEUTRAL_BTN = "#BCC6D4"
NEUTRAL_BTN_HOVER = "#AAB6C7"
NEUTRAL_BTN_TEXT = "#141C27"

SCROLLBAR_BG = "#B5C0CE"
SCROLLBAR_HOVER = "#94A2B5"

FONT_FAMILY = "Segoe UI"
