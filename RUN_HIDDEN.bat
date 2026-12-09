@echo off
setlocal
cd /d "%~dp0"
rem v2.77: starts Local SessionKeeper without the black console window. Output still goes to logs\LocalSessionKeeper.log
if not exist "logs" mkdir "logs"
set "LSK_LOG=%CD%\logs\LocalSessionKeeper.log"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Virtual environment not found. Run INSTALL.bat first.
    pause
    exit /b 1
)
echo [%date% %time%] APPLICATION STARTED WITHOUT A CONSOLE>>"%LSK_LOG%"
start "" ".venv\Scripts\pythonw.exe" app\run_logged.py --log "%LSK_LOG%" -- ".venv\Scripts\python.exe" -m app.main
exit /b 0
