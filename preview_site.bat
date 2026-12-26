@echo off
rem Shows the website (site folder) at http://127.0.0.1:8090, as Vercel will. Close this window to stop it.
cd /d "%~dp0site"
start "" http://127.0.0.1:8090/
py -3 -m http.server 8090 --bind 127.0.0.1
