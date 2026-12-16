@echo off
setlocal
if exist "%USERPROFILE%\miniconda3\pythonw.exe" (
  start "" "%USERPROFILE%\miniconda3\pythonw.exe" -B "%~dp0tray_window.py"
  exit /b
)
where pythonw.exe >nul 2>nul
if not errorlevel 1 (
  start "" pythonw.exe -B "%~dp0tray_window.py"
  exit /b
)
where pyw.exe >nul 2>nul
if not errorlevel 1 (
  start "" pyw.exe -3 -B "%~dp0tray_window.py"
  exit /b
)
echo Sherd Fit needs Python 3.10 or later with Tk on this computer.
pause
