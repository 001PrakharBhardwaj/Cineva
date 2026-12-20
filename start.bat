@echo off
rem Starts the editor. Close this window to stop it.
cd /d "%~dp0"
set "STORE=%USERPROFILE%\ai-video-editor"
set "PYTHONPYCACHEPREFIX=%STORE%\cache"
if not exist "%STORE%\venv\Scripts\python.exe" (
  echo Run setup.bat first.
  pause
  exit /b 1
)
if not "%~1"=="--no-browser" start "" /min cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"
"%STORE%\venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
if errorlevel 1 pause
