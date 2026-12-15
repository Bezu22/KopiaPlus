# Instrukcja obsługi programu KopiaPlus

**KopiaPlus** to prosty program do bezpiecznego kopiowania Twoich plików (dokumentów, zdjęć, projektów) na dysk zewnętrzny USB, pendrive, drugi dysk w komputerze lub dysk sieciowy (NAS).

### 3 najważniejsze zasady bezpieczeństwa
1. **Program nigdy niczego nie usuwa** — pliki, które już masz na dysku z kopią, pozostają bezpieczne, nawet jeśli usuniesz je z komputera.
2. **Zwykłe pliki 1:1** — kopia wygląda dokładnie tak samo jak na komputerze. Możesz ją otworzyć na dowolnym innym komputerze bez instalowania KopiaPlus.
3. **Odporność na przerwanie** — jeśli w trakcie kopiowania zabraknie prądu lub przypadkiem wypniesz kabel USB, stara (dobra) kopia pliku nie zostanie uszkodzona.

---

## Jak zrobić kopię zapasową — krok po kroku

### Krok 1: Podłącz dysk docelowy
Podłącz dysk zewnętrzny USB lub pendrive do komputera i poczekaj chwilę, aż Windows go wykryje (zobaczysz go w oknie *Ten komputer*, np. jako `Dysk (E:)`).

### Krok 2: Uruchom KopiaPlus
- Jeśli masz gotowy plik programu — kliknij dwukrotnie **`KopiaPlus.exe`**.
- Jeśli uruchamiasz wersję ze skryptów — kliknij dwukrotnie **`KopiaPlus.bat`** (na starszym komputerze możesz też użyć **`KopiaPlus_Klasyczny.bat`**).

### Krok 3: Wybierz foldery (Sekcja 1 w oknie programu)
1. Przy polu **Skąd kopiować (folder źródłowy)** kliknij **`Wybierz folder...`** i wskaż folder ze swoimi plikami (np. `Dokumenty` albo `Zdjęcia`).
2. Przy polu **Dokąd zapisać kopię (folder docelowy / dysk USB)** kliknij **`Wybierz folder...`** i wskaż folder na dysku zewnętrznym (np. `E:\Kopia_Dokumenty`).
3. Sprawdź pasek pod polami:
   - **Zielony komunikat** oznacza, że wszystko jest w porządku i pokazuje, ile wolnego miejsca masz na dysku docelowym.
   - **Czerwony komunikat** podpowie wprost, co poprawić (np. jeśli przypadkiem wybrałeś ten sam folder jako źródło i cel).

### Krok 4: Wybierz, co zrobić z powtarzającymi się plikami (Sekcja 2)
Kliknij jedną z czterech dużych kart. **Nowe pliki kopiowane są zawsze**, a wybór dotyczy tylko sytuacji, gdy w kopii istnieje już plik o tej samej nazwie:

| Opcja w programie | Kiedy wybrać? | Co dokładnie zrobi program? |
| :--- | :--- | :--- |
| **Aktualizuj tylko nowe i zmienione** *(Zalecane)* | **Na co dzień** — regularne kopie tego samego folderu. | Skopiuje nowe pliki oraz zaktualizuje tylko te, które zmieniły się na komputerze. Niezmienione pliki pominie, więc kopia trwa bardzo krótko. |
| **Tylko nowe pliki (nigdy nie nadpisuj)** | Gdy chcesz tylko **dograć brakujące pliki** i masz pewność, że nie chcesz ruszać niczego, co już jest na dysku. | Skopiuje wyłącznie pliki, których jeszcze nie ma w kopii. Istniejących plików w ogóle nie zmienia. |
| **Pytaj mnie za każdym razem** | Gdy chcesz **samodzielnie decydować** o każdym powtarzającym się pliku. | Przy powtórce zatrzyma się, pokaże datę i rozmiar obu wersji i pozwoli wybrać: *Pomiń*, *Zastąp* lub *Zachowaj oba*. |
| **Zastąp wszystkie pliki** *(Uwaga: nadpisuje)* | Gdy chcesz zrobić **świeżą, pełną kopię od zera** i nadpisać stare wersje. | Skopiuje wszystkie pliki ponownie, zastępując istniejące pliki w kopii. Przed startem poprosi o dodatkowe potwierdzenie. |

### Krok 5: Sprawdź plan przed kopiowaniem *(Zalecane)*
Kliknij przycisk **`Sprawdź przed kopiowaniem (Podgląd)`**.
- Program szybko przejrzy foldery **bez kopiowania ani jednego pliku**.
- Zobaczysz przejrzyste okno z liczbą nowych plików, plików do aktualizacji, pominiętych oraz **sprawdzenie, czy wystarczy wolnego miejsca na dysku**.
- Jeśli wszystko się zgadza, możesz od razu kliknąć zielony przycisk **`Rozpocznij kopiowanie`** w tym samym oknie.

### Krok 6: Poczekaj na zakończenie i bezpiecznie odłącz dysk
- W trakcie pracy widzisz pasek postępu, prędkość kopiowania, szacowany czas do końca oraz nazwę bieżącego pliku.
- W każdej chwili możesz kliknąć **`Wstrzymaj`** (pauza) albo **`Przerwij`** (bezpieczne zatrzymanie).
- Po zakończeniu zobaczysz okno z podsumowaniem oraz przyciski **`Otwórz raport`** i **`Otwórz folder docelowy`**.
- Przed odpięciem dysku USB użyj w Windows standardowej ikony **Bezpieczne usuwanie sprzętu**.

---

## Jak działa okno „Plik już istnieje” (tryb „Pytaj mnie za każdym razem”)

Gdy wybierzesz tryb **Pytaj mnie za każdym razem** i program trafi na plik, który już jest w kopii, wyświetli porównanie obu wersji (rozmiar, datę modyfikacji oraz wyraźny komunikat, która wersja jest nowsza). Masz do wyboru:

- **Pomiń** — zostawia plik w kopii bez zmian i przechodzi do następnego.
- **Zastąp** — nadpisuje plik w kopii nową wersją z komputera.
- **Zachowaj oba** — nie usuwa starego pliku, a nowy zapisuje obok pod zmienioną nazwą, np. `umowa (kopia 2).pdf`.
- Pole **„Zastosuj ten wybór dla wszystkich kolejnych powtarzających się plików”** — zaznacz, jeśli nie chcesz odpowiadać na kolejne powtórki podczas tej sesji.
- **Przerwij całe kopiowanie** — bezpiecznie zatrzymuje operację.

---

## Jak ułatwić sobie regularne kopie (Profile i dyski USB)

### Zapisywanie profilu (1 kliknięcie następnym razem)
Jeśli regularnie kopiujesz te same foldery (np. co tydzień „Dokumenty” na dysk zewnętrzny):
1. Ustaw foldery i wybierz tryb kopiowania.
2. Na górnym pasku kliknij **`Zapisz profil`** i wpisz własną nazwę, np. `Dokumenty -> Dysk USB`.
3. Następnym razem wystarczy wybrać ten profil z listy **Profil:** w prawym górnym rogu i kliknąć **Rozpocznij kopiowanie**.

### Gdy Windows zmienia literę dysku USB (np. z `E:` na `F:`)
System Windows potrafi przypisać temu samemu dyskowi USB inną literę po podłączeniu go do innego gniazda. KopiaPlus potrafi sobie z tym poradzić:
1. Wybierz folder docelowy na podłączonym dysku USB.
2. Rozwiń sekcję **`Dodatkowe ustawienia`**.
3. Kliknij **`Oznacz dysk docelowy (rozpoznawanie USB przy zmianie litery)`**, a potem zapisz profil.
4. Przy kolejnym uruchomieniu, nawet jeśli dysk pojawi się pod inną literą, KopiaPlus sam go odnajdzie i zaktualizuje ścieżkę.

---

## Dodatkowe ustawienia (dla chętnych)

Sekcja **Dodatkowe ustawienia** jest domyślnie zwinięta, aby nie komplikować ekranu. Warto do niej zajrzeć, gdy chcesz:
- **Pomijać pliki tymczasowe i systemowe** *(domyślnie włączone — zalecane)* — pomija niepotrzebne śmieci systemowe (`Thumbs.db`, `desktop.ini`) oraz pliki blokad Worda/Excela (`~$...`).
- **Sprawdzać poprawność zapisu sumą SHA-256** — po skopiowaniu każdego pliku program odczytuje go ponownie z dysku docelowego i sprawdza co do bajtu, czy zapisał się bezbłędnie. Działa wolniej, ale daje maksymalną pewność (świetne przy archiwizacji cennych zdjęć lub dokumentów).
- **Porównywać treść plików (SHA-256) w trybie aktualizacji** — wykrywa zmiany nawet wtedy, gdy jakiś program zmodyfikował plik bez zmiany jego rozmiaru i daty.
- **Dodać własne wykluczenia** — możesz wpisać po przecinku nazwy plików lub folderów do pominięcia, np. `*.bak, *.tmp, cache`.

---

## Najczęstsze pytania i rozwiązywanie problemów

**1. Program zgłosił błąd przy 1–2 plikach (np. „Plik jest obecnie otwarty lub zablokowany”). Co robić?**
Program nie przerywa pracy z powodu jednego otwartego dokumentu — skopiował całą resztę, a problematyczny plik zapisał na samej górze raportu. Zamknij otwarty program (np. Excela, Worda) i uruchom kopiowanie jeszcze raz w trybie **Aktualizuj tylko nowe i zmienione** — KopiaPlus pominie już skopiowane pliki i w sekundę dogra tylko brakujący plik.

**2. Przypadkiem odłączyłem kabel USB albo wyłączył się prąd. Czy straciłem starą kopię?**
Nie. KopiaPlus zapisuje każdy plik najpierw jako plik tymczasowy i dopiero po pełnym zapisie podmienia właściwy plik. Podłącz dysk ponownie i uruchom kopię w trybie **Aktualizuj tylko nowe i zmienione** — program dokończy kopiowanie od miejsca, w którym przerwano.

**3. Gdzie znajdę listę skopiowanych plików i ewentualnych błędów?**
Po każdej kopii program zapisuje czytelny plik tekstowy w folderze `logs\`. Możesz go otworzyć przyciskiem **`Otwórz raport`** po zakończeniu kopiowania lub przyciskiem **`Raporty`** na górnym pasku.

**4. Na starszym komputerze okno wygląda inaczej (bardziej klasycznie). Czy brakuje jakichś funkcji?**
Nie — na starszych systemach (np. Windows 7 / 8.1) KopiaPlus automatycznie uruchamia **tryb klasyczny**, który jest szybszy i w 100% stabilny na starszym Windowsie. Ma dokładnie te same funkcje, zabezpieczenia i tryby kopiowania.

---

## Informacje techniczne: Starsze i aktualne systemy Windows oraz budowanie `.exe`

KopiaPlus został zaprojektowany tak, aby działać zarówno na starszych systemach (**Windows 7 SP1, Windows 8.1**), jak i na aktualnych (**Windows 10, Windows 11**):

### 1. Automatyczny dobór interfejsu
- **Windows 10 / 11** (z zainstalowanym `customtkinter`): uruchamia się interfejs nowoczesny (`--ui modern`). Jeśli z jakiegoś powodu biblioteka nie jest dostępna lub nie może się uruchomić, program automatycznie przełącza się na wbudowany interfejs klasyczny.
- **Windows 7 / 8.1** lub środowisko bez dodatkowych bibliotek: uruchamia się lekki interfejs klasyczny (`--ui classic`) oparty wyłącznie na standardowej bibliotece Pythona (`tkinter`/`ttk` — **zero zewnętrznych zależności**).
- Diagnostyka środowiska i wybranego trybu:
  ```powershell
  python main.py --sysinfo
  ```
- Ręczne wymuszenie trybu:
  ```powershell
  python main.py --ui classic
  python main.py --ui modern
  ```

### 2. Uruchamianie z kodu źródłowego (Python)
- **Windows 7 SP1:** wymaga **Pythona 3.8.10** (ostatnia oficjalna wersja Pythona wspierająca Windows 7). Nie wymaga instalacji żadnych dodatkowych pakietów (`pip install` nie jest potrzebny dla trybu klasycznego).
- **Windows 8.1 / 10 / 11:** działa na **Pythonie 3.8 – 3.13+**. Opcjonalnie dla nowoczesnego wyglądu:
  ```powershell
  python -m pip install -r requirements.txt
  ```

### 3. Tworzenie przenośnego pliku `KopiaPlus.exe` (bez instalacji Pythona u użytkownika)
W projekcie znajduje się gotowy skrypt **`build_exe.bat`** (wymaga `pyinstaller`):
- **Uniwersalny plik `.exe` działający na Windows 7 SP1, 8.1, 10 i 11:**
  Zbuduj go w środowisku z **Pythonem 3.8.10** (Python 3.9+ wymaga bibliotek systemowych obecnych dopiero od Windows 8.1/10):
  ```bat
  build_exe.bat classic
  ```
  *(powstanie lekki plik `dist\KopiaPlus_Klasyczny.exe` działający od Windows 7 aż po Windows 11).*
- **Pełny plik `.exe` dla Windows 10 i 11 (nowoczesny wygląd + fallback klasyczny):**
  Zbuduj na aktualnym Pythonie (3.10–3.13):
  ```bat
  build_exe.bat
  ```
  *(powstanie plik `dist\KopiaPlus.exe`).*
