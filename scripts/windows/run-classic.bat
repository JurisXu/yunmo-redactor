@echo off
rem Start the classic single-file edition.
setlocal
cd /d "%~dp0..\.."
call :find_python pythonw.exe || exit /b 1
start "" "%PY%" "yunmo_redactor_classic.pyw"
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
