@echo off
setlocal
cd /d "%~dp0"
rem v2.77: makes a desktop shortcut that starts Local SessionKeeper without a console window.
rem Right-click the shortcut and choose Pin to taskbar if you want it there.
if not exist ".venv\Scripts\pythonw.exe" (
    echo Virtual environment not found. Run INSTALL.bat first.
    pause
    exit /b 1
)
if not exist "logs" mkdir "logs"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=(Get-Location).Path; $s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Local SessionKeeper.lnk'); $s.TargetPath=$d+'\.venv\Scripts\pythonw.exe'; $s.Arguments='app\run_logged.py --log \"'+$d+'\logs\LocalSessionKeeper.log\" -- \"'+$d+'\.venv\Scripts\python.exe\" -m app.main'; $s.WorkingDirectory=$d; $s.Description='Local SessionKeeper'; $s.Save()"
if errorlevel 1 (
    echo The shortcut could not be made.
    pause
    exit /b 1
)
echo A shortcut "Local SessionKeeper" is on your desktop. Right-click it and choose Pin to taskbar if you like.
pause
