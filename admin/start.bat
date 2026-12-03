@echo off
rem CoinViewer admin - first run sets everything up, later runs just start it.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv (
  echo Creating Python environment...
  %PY% -m venv .venv || goto :nopython
)
call .venv\Scripts\activate.bat
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt || goto :fail
if not exist config.toml copy config.example.toml config.toml >nul
echo.
echo CoinViewer admin is running at http://localhost:8765  (close this window to stop it)
echo On your phone: press "Phone" in the admin for the address and PIN.
start "" /min cmd /c "timeout /t 4 >nul & start http://localhost:8765"
python -m uvicorn server.main:app --host 0.0.0.0 --port 8765
echo.
echo The admin server stopped. If that was unexpected, the error is shown above.
pause
goto :eof
:nopython
echo Python 3.10 or newer is needed: https://www.python.org/downloads/
pause
goto :eof
:fail
echo Installing packages failed, see the messages above.
pause
