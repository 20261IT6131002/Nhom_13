@echo off
setlocal
cd /d "%~dp0"

set "VENV_PY=.venv\Scripts\python.exe"
if exist "%VENV_PY%" goto :install
if exist ".venv" (
    echo Thu muc .venv da ton tai nhung thieu Python. Kiem tra truoc khi thu lai.
    goto :failed
)

py -3 -c "import sys, tkinter; sys.exit(not sys.version_info >= (3, 11))" >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv .venv
    if errorlevel 1 goto :failed
    goto :install
)
python -c "import sys, tkinter; sys.exit(not sys.version_info >= (3, 11))" >nul 2>&1
if errorlevel 1 (
    echo Hay cai Python 3.11 tro len kem Tcl/Tk va bat Add Python to PATH.
    goto :failed
)
python -m venv .venv
if errorlevel 1 goto :failed

:install
"%VENV_PY%" -c "import sys, tkinter; sys.exit(not sys.version_info >= (3, 11))"
if errorlevel 1 goto :failed
"%VENV_PY%" -X utf8 -m pip install --disable-pip-version-check --progress-bar off -r requirements.txt
if errorlevel 1 goto :failed
"%VENV_PY%" -X utf8 -m pip check
if errorlevel 1 goto :failed
"%VENV_PY%" -X utf8 setup_local.py
if errorlevel 1 goto :failed
exit /b 0

:failed
echo.
echo Cai dat dung lai. Doc thong bao phia tren va huong dan trong README.md.
pause
exit /b 1
