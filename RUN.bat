@echo off
setlocal
title Cavendish Predictor
cd /d "%~dp0"

rem DEC-013: stop the ultralytics library from probing the network and
rem sending usage statistics, so nothing leaves the laptop.
set YOLO_OFFLINE=true

rem Double-click launcher for the web version (server.py + index.html).
rem Everything below exists so a failure explains itself instead of flashing
rem a black window shut, which is impossible to debug in front of a panel.

set PY=python
where python >nul 2>nul
if errorlevel 1 (
  set PY=py
  where py >nul 2>nul
  if errorlevel 1 goto nopython
)

if not exist "server.py" goto nocode
if not exist "index.html" goto nopage
if not exist "yolov8n-seg.pt" goto nodetector

echo.
echo   CAVENDISH QUALITY AND SHELF-LIFE PREDICTOR
echo   -----------------------------------------
echo   Starting. Your browser opens on its own in a few seconds.
echo   Allow camera access when it asks - the camera starts by itself,
echo   there is no Record button.
echo.
echo   LEAVE THIS WINDOW OPEN while you use the app.
echo   Close it, or press Ctrl+C, to stop.
echo.

%PY% server.py
if errorlevel 1 goto failed
goto done

:nopython
echo.
echo   Python was not found on this computer.
echo   Install it from python.org and tick "Add Python to PATH"
echo   on the first screen of the installer.
goto done

:nocode
echo.
echo   server.py is not in this folder:
echo   %CD%
goto done

:nopage
echo.
echo   index.html is missing. It is the whole interface and must sit
echo   next to server.py.
goto done

:nodetector
echo.
echo   yolov8n-seg.pt is missing. That is the banana detector.
echo   Copy yolov8n-seg.pt into this folder (%CD%).
goto done

:failed
echo.
echo   -----------------------------------------
echo   The app stopped with an error. The message above says why.
echo   Commonest causes:
echo.
echo     No module named torch    the libraries are not installed yet
echo     No model weights found   the weights_*.pt files are elsewhere
echo.
echo   SETUP.md has the fix for each one.
echo   You can also try the backup interface: RUN_GRADIO.bat

:done
echo.
pause
