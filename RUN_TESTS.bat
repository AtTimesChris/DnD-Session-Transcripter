@echo off
setlocal
cd /d "%~dp0"
rem v2.47: runs the automated tests. INSTALL.bat installs pytest with the other main packages.
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Run INSTALL.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -c "import pytest" >nul 2>nul
if errorlevel 1 (
    echo pytest is not installed yet. Run INSTALL.bat once - it installs it with the other packages.
    pause
    exit /b 1
)
set "QT_QPA_PLATFORM=offscreen"
".venv\Scripts\python.exe" -m pytest -q tests
set "TEST_EXIT=%ERRORLEVEL%"
rem v2.74: the roll finder is scored too, when saved counts exist. Fewer rolls found than saved counts as a failure.
if not exist "data\roll_answers\scores\baseline.json" goto skipscore
echo.
echo Roll finder score against the saved counts:
".venv\Scripts\python.exe" -m app.roll_eval --check baseline
if errorlevel 1 set "TEST_EXIT=1"
:skipscore
if "%TEST_EXIT%"=="0" echo All tests passed.
if not "%TEST_EXIT%"=="0" echo Some tests failed - see the lines above.
pause
exit /b %TEST_EXIT%
