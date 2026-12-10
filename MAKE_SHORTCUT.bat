@echo off
setlocal
cd /d "%~dp0"
rem v2.77: makes a shortcut that starts Local SessionKeeper without a console window.
rem v2.80.1: on the desktop and in the Start menu, with the d20 icon and the app's Windows ID, so Pin to taskbar works.
if not exist ".venv\Scripts\pythonw.exe" (
    echo Virtual environment not found. Run INSTALL.bat first.
    pause
    exit /b 1
)
if not exist "logs" mkdir "logs"
if not exist "data" mkdir "data"
".venv\Scripts\python.exe" -m app.icon "%CD%\data\d20.ico" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -File "%CD%\make_shortcut.ps1" -Root "%CD%" -Icon "%CD%\data\d20.ico"
if errorlevel 1 (
    echo The shortcut could not be made.
    pause
    exit /b 1
)
echo.
echo Shortcuts "Local SessionKeeper" are on your desktop and in the Start menu, with the d20 icon.
echo If an old Local SessionKeeper or Python button is pinned to the taskbar, right-click it and choose Unpin.
echo Then start the app from the new shortcut, right-click its taskbar button and choose Pin to taskbar.
pause
