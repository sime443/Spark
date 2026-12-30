@echo off
setlocal
if exist "%~dp0.venv\Scripts\python.exe" if exist "%~dp0.venv\.spark-runtime" goto ready
where py >nul 2>nul
if errorlevel 1 goto python
py -3 -I -B -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul
if errorlevel 1 goto python
py -3 -I -B "%~dp0spark.py" %*
exit /b %errorlevel%
:python
python -I -B "%~dp0spark.py" %*
exit /b %errorlevel%
:ready
"%~dp0.venv\Scripts\python.exe" -I -B "%~dp0spark.py" %*
exit /b %errorlevel%
