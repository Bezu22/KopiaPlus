@echo off
setlocal
cd /d "%~dp0"

where pyw >nul 2>&1
if %errorlevel%==0 (
    start "" pyw -3 main.py %*
    exit /b 0
)

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw main.py %*
    exit /b 0
)

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 main.py %*
    exit /b %errorlevel%
)

where python >nul 2>&1
if %errorlevel%==0 (
    python main.py %*
    exit /b %errorlevel%
)

echo.
echo [KopiaPlus] Nie znaleziono zainstalowanego Pythona (wymagany Python 3.8 lub nowszy).
echo Zainstaluj Python 3.8.10 (dla Windows 7) lub nowszy (dla Windows 10/11) albo uzyj wersji .exe.
echo.
pause
exit /b 1
