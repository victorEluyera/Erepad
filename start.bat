@echo off
title Erepad
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
set FIRST=1
:run
if defined FIRST (python server.py %*) else (python server.py --no-browser %*)
set FIRST=
echo.
echo Erepad stopped. Restarting in 2 seconds (close this window to quit)...
timeout /t 2 /nobreak >nul
goto run
