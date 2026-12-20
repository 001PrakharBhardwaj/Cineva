@echo off
rem Edits every video in the test_media storage folder and records the numbers.
cd /d "%~dp0"
set "STORE=%USERPROFILE%\ai-video-editor"
set "PYTHONPYCACHEPREFIX=%STORE%\cache"
"%STORE%\venv\Scripts\python.exe" tools\evaluate.py "%STORE%\test_media" %*
pause
