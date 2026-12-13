@echo off
rem Run PzKpfw from the source folder (Python 3.10+). Installs Qt (PySide6) once if it is missing.
cd /d "%~dp0"
set "PYTHONPATH=%CD%\src"
set "PY=python"
where py >nul 2>nul
if %errorlevel%==0 set "PY=py -3"
%PY% -c "import PySide6.QtWidgets" >nul 2>nul
if errorlevel 1 (
  echo Installing engine Qt ^(PySide6^) for the smooth interface - about 80 MB, only once...
  %PY% -m pip install --user --disable-pip-version-check -r requirements.txt
)
%PY% -m is2_re.app %*
if errorlevel 1 pause
