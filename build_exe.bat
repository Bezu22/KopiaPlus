@echo off
setlocal
cd /d "%~dp0"

echo ============================================================================
echo  Budowanie paczki onedirectory: dist\KopiaPlus\KopiaPlus.exe
echo  Zgodnosc: Windows 7 SP1 / 8.1 / 10 / 11 (32-bit i 64-bit)
echo ============================================================================
echo.

set "PY_CMD="
if exist ".venv_win7\Scripts\python.exe" (
    set "PY_CMD=.venv_win7\Scripts\python.exe"
    echo Uzywam srodowiska .venv_win7 ^(Python 3.8 32-bit + PyInstaller 5.13.2^).
) else (
    where py >nul 2>&1
    if %errorlevel%==0 (
        py -3.8-32 --version >nul 2>&1
        if %errorlevel%==0 (
            echo Tworze srodowisko .venv_win7 na Pythonie 3.8 ^(32-bit^)...
            py -3.8-32 -m venv .venv_win7
            if errorlevel 1 exit /b 1
            .venv_win7\Scripts\python.exe -m pip install --upgrade pip
            .venv_win7\Scripts\python.exe -m pip install "pyinstaller==5.13.2" "pyinstaller-hooks-contrib==2023.8" "customtkinter==5.2.2"
            if errorlevel 1 exit /b 1
            set "PY_CMD=.venv_win7\Scripts\python.exe"
        )
    )
)

if "%PY_CMD%"=="" (
    echo [UWAGA] Nie znaleziono Pythona 3.8 ^(32-bit^). Uzywam domyslnego Pythona
    echo         ^(paczka bedzie dzialac na Windows 10/11, ale nie na Windows 7^).
    set "PY_CMD=python"
)

%PY_CMD% --version
%PY_CMD% -m PyInstaller --version
if errorlevel 1 (
    echo [BLAD] Brak PyInstaller. Zainstaluj go poleceniem:
    echo        %PY_CMD% -m pip install "pyinstaller==5.13.2" "pyinstaller-hooks-contrib==2023.8"
    pause
    exit /b 1
)

set "ICON_ARG="
set "ICON_DATA="
if exist "icon.ico" (
    set "ICON_ARG=--icon icon.ico"
    set "ICON_DATA=--add-data icon.ico;."
)

set "DOC_DATA="
if exist "INSTRUKCJA.md" (
    set "DOC_DATA=--add-data INSTRUKCJA.md;."
)
set "PDF_DATA="
if exist "INSTRUKCJA_KopiaPlus.pdf" (
    set "PDF_DATA=--add-data INSTRUKCJA_KopiaPlus.pdf;."
)
set "VER_ARG="
if exist "version_info.txt" (
    set "VER_ARG=--version-file version_info.txt"
)

echo.
echo Budowanie dist\KopiaPlus\KopiaPlus.exe ^(--onedir^)...
%PY_CMD% -m PyInstaller --noconfirm --clean --onedir --windowed ^
    --name "KopiaPlus" ^
    %ICON_ARG% ^
    %VER_ARG% ^
    %ICON_DATA% ^
    %DOC_DATA% ^
    %PDF_DATA% ^
    --collect-all customtkinter ^
    --hidden-import kopiaplus.ui.app ^
    --hidden-import kopiaplus.ui.app_tk ^
    --hidden-import kopiaplus.ui.preview_dialog ^
    --hidden-import kopiaplus.ui.conflict_dialog ^
    --hidden-import kopiaplus.ui.theme ^
    main.py

if errorlevel 1 (
    echo.
    echo [BLAD] Budowanie nie powiodlo sie.
    pause
    exit /b 1
)

echo.
echo GOTOWE! Calkowicie przenosny folder z aplikacja znajduje sie w:
echo   dist\KopiaPlus\
echo Skopiuj caly folder KopiaPlus na docelowy komputer i uruchom KopiaPlus.exe.
pause
