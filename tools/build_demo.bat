@echo off
rem Builds the website demo of Cineva into site\demo. Run it after changing the pages, then commit site\demo.
setlocal
set "STORE=%USERPROFILE%\ai-video-editor"
set "HERE=%~dp0.."
robocopy "%HERE%\frontend" "%STORE%\frontend" /E /XD node_modules dist dist-demo /NJH /NJS /NFL /NDL /NP >nul
pushd "%STORE%\frontend"
call npm run build:demo -- --outDir "%HERE%\site\demo" || (popd & echo The demo could not be built. & exit /b 1)
popd
echo The demo is in site\demo.
