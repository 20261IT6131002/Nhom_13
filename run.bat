@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" main.py
    if errorlevel 1 goto :run_failed
    exit /b 0
)

where py >nul 2>nul
if not errorlevel 1 (
    py main.py
    if errorlevel 1 goto :run_failed
    exit /b 0
)

where python >nul 2>nul
if not errorlevel 1 (
    python main.py
    if errorlevel 1 goto :run_failed
    exit /b 0
)

echo Khong tim thay Python. Hay cai Python 3.11 tro len hoac tao .venv.
exit /b 1

:run_failed
echo.
echo Ung dung da dung do co loi. Hay xem thong bao o tren de biet chi tiet.
exit /b 1
