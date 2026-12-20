@echo off
rem Run once, and again after changing the web page or moving the project.
rem Tools, models and videos go in STORE, outside OneDrive. The code stays here.
cd /d "%~dp0"
set "STORE=%USERPROFILE%\ai-video-editor"
set "PYTHONPYCACHEPREFIX=%STORE%\cache"
set "PY=%STORE%\venv\Scripts\python.exe"
if not exist "%STORE%\test_media" mkdir "%STORE%\test_media" || goto failed
if not exist "%PY%" py -3 -m venv "%STORE%\venv" || goto failed
"%PY%" -m pip install -q -r backend\requirements.txt || goto failed
"%PY%" tools\setup_models.py || goto failed
robocopy frontend "%STORE%\frontend" /MIR /XD node_modules dist /NJH /NJS /NFL /NDL /NP >nul
if errorlevel 8 goto failed
pushd "%STORE%\frontend"
call npm install --silent || goto failed
call npm run build || goto failed
popd
echo.
echo Setup finished. Double-click start.bat to open the editor.
pause
exit /b 0
:failed
echo.
echo Setup did not finish. The message above says why.
pause
exit /b 1
