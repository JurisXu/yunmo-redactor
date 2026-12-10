@echo off
rem Install the exact, tested Python dependencies (requirements-lock.txt).
setlocal
cd /d "%~dp0..\.."
call :find_python python.exe || exit /b 1
"%PY%" -m pip install -r requirements-lock.txt
if errorlevel 1 (
  echo Dependency installation failed. Review the messages above.
  pause
  exit /b 1
)
echo.
echo Dependencies installed.
pause
exit /b 0

:find_python
rem Prefer the tested per-user CPython 3.12, then whatever is on PATH.
set "PY=%LocalAppData%\Programs\Python\Python312\%~1"
if exist "%PY%" exit /b 0
set "PY="
for /f "delims=" %%I in ('where %~1 2^>nul') do if not defined PY set "PY=%%I"
if defined PY exit /b 0
echo Python 3.11+ was not found. Install it from https://www.python.org/ and retry.
pause
exit /b 1
