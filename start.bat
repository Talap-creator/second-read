@echo off
rem Second Read: double-click to start. The first run sets everything up (a few minutes, needs internet once).
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Second Read for the first time...
  %PY% -m venv .venv || goto :nopython
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -e ".[nlp]" || goto :failed
  ".venv\Scripts\python.exe" -m spacy download en_core_web_sm
)
".venv\Scripts\python.exe" -m secondread.cli serve %*
goto :eof

:nopython
echo.
echo Python 3.10 or newer is needed: install it from https://www.python.org/downloads/
echo (tick "Add python.exe to PATH"), then double-click start.bat again.
pause
goto :eof

:failed
echo.
echo Setup failed. Check the internet connection and run start.bat again.
echo If it keeps failing, delete the .venv folder and try once more.
pause
