@echo off
setlocal
cd /d "%~dp0..\.."
if not defined SCADA_PYTHON set "SCADA_PYTHON=%CD%\.venv\Scripts\python.exe"
if not exist "%SCADA_PYTHON%" set "SCADA_PYTHON=python"
set "DAEMON_FLAG=--daemon"
:check_args
if "%~1"=="" goto run_server
if /I "%~1"=="--foreground" set "DAEMON_FLAG="
shift
goto check_args
:run_server
"%SCADA_PYTHON%" -B -m scdfe_d.web.server %DAEMON_FLAG% %*
set "RC=%ERRORLEVEL%"
endlocal & exit /b %RC%
