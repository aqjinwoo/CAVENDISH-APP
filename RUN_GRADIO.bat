@echo off
setlocal
title Cavendish Predictor (backup interface)
cd /d "%~dp0"

rem DEC-013: no network use by the ultralytics library.
set YOLO_OFFLINE=true

rem BACKUP launcher. Runs the older Gradio interface from app.py.
rem Use this only if RUN.bat will not start. Same models, same predictions,
rem plainer interface - and the camera needs a Record button pressed.

set PY=python
where python >nul 2>nul
if errorlevel 1 (
  set PY=py
  where py >nul 2>nul
  if errorlevel 1 goto nopython
)
if not exist "app.py" goto nocode

echo.
echo   CAVENDISH - BACKUP INTERFACE (Gradio)
echo   Use RUN.bat instead unless that one fails.
echo.
echo   LEAVE THIS WINDOW OPEN. Ctrl+C to stop.
echo.
%PY% app.py
if errorlevel 1 echo. & echo   Stopped with an error - see the message above.
goto done

:nopython
echo   Python was not found. Install from python.org and tick
echo   "Add Python to PATH".
goto done

:nocode
echo   app.py is not in this folder: %CD%

:done
echo.
pause
