# KopiaPlus — Cel i założenia projektowe

Narzędzie desktopowe w Pythonie przeznaczone do bezpiecznej, szybkiej i w pełni kontrolowanej archiwizacji danych w wybranej lokalizacji (dysk zewnętrzny USB, drugi dysk wewnętrzny, udział sieciowy NAS).

---

## 1. Cel projektu i problemy, które rozwiązuje

### Po co powstaje ta aplikacja?
Standardowe narzędzia systemowe (np. kopiowanie przez Eksplorator Windows) nie sprawdzają się przy regularnym archiwizowaniu dużych zbiorów danych (dziesiątki gigabajtów, tysiące małych plików). Zazwyczaj kopiują wszystko od nowa, zawieszają się na pojedynczym otwartym pliku albo wymuszają ręczne przeklikiwanie komunikatów w połowie operacji. Z kolei profesjonalne programy do backupu są często przeładowane funkcjami, wymagają instalacji lub szyfrują dane do własnych formatów, z których trudno odzyskać pojedynczy plik bez użycia dedykowanego oprogramowania.

**KopiaPlus** wypełnia tę lukę — łączy prostotę zwykłego kopiowania plików 1:1 (pełna czytelność kopii na każdym komputerze) z szybkością i bezpieczeństwem narzędzi przyrostowych.

### Główne założenia filozofii projektu:
1. **Bezpieczeństwo ponad szybkość:** Kopia zapasowa nie może uszkodzić ani nadpisać poprawnych plików w razie przerwania połączenia, braku prądu czy błędu odczytu.
2. **Szybkość dzięki pracy przyrostowej:** Program nie traci czasu na ponowne kopiowanie niezmienionych gigabajtów danych — przenosi wyłącznie to, co faktycznie nowe lub zmodyfikowane.
3. **Pełna kontrola użytkownika:** Aplikacja nie podejmuje nieodwracalnych decyzji za plecami użytkownika (niczego nie kasuje automatycznie), a sposób traktowania istniejących plików jest jawnie wybierany przed startem lub w trakcie pracy.
4. **Przejrzystość kopii (brak własnych kontenerów):** Pliki w lokalizacji docelowej zachowują swoją oryginalną strukturę folderów i formaty. W razie awarii głównego komputera dane są natychmiast gotowe do odczytu z dysku docelowego na dowolnym innym sprzęcie.
5. **Niski próg wejścia (Portable):** Aplikacja ma działać jako lekki program niewymagający skomplikowanej konfiguracji ani stałego działania w tle.

---

## 2. Tryby traktowania plików (Polityka konfliktów)

Kluczową funkcją programu jest oddanie użytkownikowi decyzji, jak aplikacja zachowuje się w momencie napotkania w lokalizacji docelowej pliku o tej samej nazwie.

Użytkownik wybiera przed uruchomieniem zadania jedną z czterech głównych strategii:

| Tryb | Nazwa robocza | Zachowanie dla nowych plików | Zachowanie dla istniejących plików |
| :--- | :--- | :--- | :--- |
| **1. Tylko nowe** | `SKIP_EXISTING` | Kopiuje do celu | **Pomija** bez względu na datę i rozmiar (nigdy nie nadpisuje) |
| **2. Aktualizacja przyrostowa** | `UPDATE_NEWER` | Kopiuje do celu | **Nadpisuje tylko wtedy**, gdy plik źródłowy jest nowszy lub ma inny rozmiar |
| **3. Pełne nadpisywanie** | `OVERWRITE_ALL` | Kopiuje do celu | **Zawsze nadpisuje** plik docelowy świeżą kopią ze źródła |
| **4. Pytaj użytkownika** | `ASK_USER` | Kopiuje do celu | **Zatrzymuje się i pyta**, co zrobić z danym plikiem (z opcją „Zastosuj dla wszystkich”) |

### Dodatkowe mechanizmy ochrony danych:
* **Brak automatycznego usuwania:** Program domyślnie nie usuwa z miejsca docelowego plików, które zniknęły ze źródła (chroni to archiwum przed skutkami przypadkowego skasowania plików na dysku roboczym).
* **Zapis atomowy (Atomic Write):** Każdy kopiowany plik jest najpierw zapisywany pod nazwą tymczasową (np. `dokument.pdf.tmp`), a dopiero po pełnym i poprawnym zapisie przemianowywany na nazwę docelową. Nagłe odłączenie dysku USB nie pozostawi uszkodzonego pliku w miejscu starej, dobrej kopii.
* **Zachowanie metadanych:** Kopiowanie przenosi oryginalne znaczniki czasu utworzenia i modyfikacji pliku (`shutil.copy2`), co zapewnia wiarygodne wykrywanie zmian w kolejnych sesjach.

---

## 3. Architektura i warstwy aplikacji

Projekt podzielony jest na niezależne moduły, co ułatwia rozwój, testowanie oraz ewentualną zmianę interfejsu w przyszłości:

1. **Silnik skanowania i porównywania (`scanner.py`):**
   * Rekurencyjne przechodzenie drzewa katalogów źródłowych.
   * Filtrowanie plików (ignorowanie plików tymczasowych pakietów biurowych `~$*`, plików systemowych `Thumbs.db`, `desktop.ini` oraz wykluczeń zdefiniowanych przez użytkownika).
   * Obliczanie podsumowania przed startem („dry-run”): ile plików zostanie skopiowanych, ile zaktualizowanych, ile pominiętych oraz łączny rozmiar danych do przeniesienia.
2. **Silnik kopiowania (`copier.py`):**
   * Realizacja wybranej strategii konfliktów.
   * Przekazywanie postępu na żywo (procent ukończenia, nazwa bieżącego pliku, prędkość transferu, szacowany czas do końca) do warstwy interfejsu.
   * Odporność na błędy I/O — zablokowane (otwarte w innym programie) lub uszkodzone pliki nie przerywają całej archiwizacji, lecz trafiają do raportu błędów.
3. **Konfiguracja i profile (`config.py`):**
   * Zapis ustawień w czytelnym formacie (`JSON` lub `INI`).
   * Obsługa wielu profili zadań (np. „Dokumenty -> Dysk USB”, „Projekty -> Dysk D:”) z zapamiętaną ścieżką źródłową, docelową oraz wybraną polityką konfliktów.
   * Opcjonalne wykrywanie dysku docelowego po pliku-znaczniku (odporność na zmianę litery dysku USB w systemie Windows).
4. **Raportowanie (`logger.py`):**
   * Zapis przebiegu każdej sesji do czytelnego pliku logu (data, czas trwania, lista skopiowanych/pominiętych plików, lista błędów i odmów dostępu).
5. **Interfejs użytkownika (`ui/`):**
   * **Etap 1 (CLI):** Wersja konsolowa z paskiem postępu i interaktywnym wyborem reakcji w przypadku konfliktu.
   * **Etap 2 (GUI):** Proste okno graficzne (`Tkinter` / `CustomTkinter`) z wyborem folderów, wyborem trybu traktowania plików, podglądem zmian przed startem („Symulacja”) i paskiem postępu.

---

## 4. Wymagania techniczne i ograniczenia

* **Język:** Python (kompatybilność wsteczna z Python 3.8+, co pozwala uruchamiać aplikację zarówno na starszych systemach Windows 7/8.1, jak i nowoczesnych Windows 10/11).
* **Zależności:** Rdzeń aplikacji oparty wyłącznie o bibliotekę standardową Pythona (`pathlib`, `shutil`, `os`, `hashlib`, `configparser`, `concurrent.futures`).
* **Tolerancja czasu systemów plików:** Porównywanie dat modyfikacji uwzględnia margines błędu (domyślnie `2.0 s`), aby uniknąć fałszywych wykryć zmian przy kopiowaniu między systemem `NTFS` a `exFAT`/`FAT32`.
* **Dystrybucja:** Możliwość spakowania do pojedynczego pliku wykonywalnego (`.exe` przy użyciu PyInstaller), niewymagającego instalacji środowiska Python na docelowym komputerze.

---

## 5. Plan rozwoju (Kamienie milowe)

- [ ] **Krok 1 – Rdzeń (Core):** Implementacja skanera plików, obsługi 4 trybów konfliktów oraz zapisu atomowego.
- [ ] **Krok 2 – Dry-Run (Podgląd):** Tryb symulacji prezentujący użytkownikowi listę zmian przed skopiowaniem pierwszego pliku.
- [ ] **Krok 3 – Profile i logi:** Obsługa wielu zapisanych zadań w konfiguracji oraz generowanie raportów po zakończeniu pracy.
- [ ] **Krok 4 – Interfejs graficzny (GUI):** Budowa okna aplikacji z obsługą okna dialogowego dla trybu `ASK_USER` (opcje: *Pomiń*, *Zastąp*, *Zachowaj oba*, *Zastosuj dla wszystkich*).
- [ ] **Krok 5 – Weryfikacja integralności (opcjonalnie):** Porównywanie sum kontrolnych (`SHA-256`) dla plików o identycznym rozmiarze i dacie lub weryfikacja pliku po zapisie.