@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (python scout.py) else (py -3 scout.py)
if exist "out\index.html" start "" "out\index.html"
pause
