@echo off
cd /d "%~dp0"
if exist ".venv\klaar.txt" goto start
echo Noutuspotify wordt de eerste keer klaargezet. Dit duurt ongeveer een minuut.
where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
if not exist ".venv\Scripts\python.exe" (
  echo Python is niet gevonden. Installeer Python 3.10 of nieuwer via https://www.python.org/downloads/
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 (
  echo Installeren is niet gelukt. Controleer je internetverbinding en probeer het opnieuw.
  pause
  exit /b 1
)
echo ok> ".venv\klaar.txt"
:start
start "" ".venv\Scripts\pythonw.exe" main.py
