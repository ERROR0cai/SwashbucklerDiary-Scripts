@echo off
setlocal
set "PYTHONUTF8=1"
if defined PYTHON_EXE goto use_custom
where py >nul 2>&1
if not errorlevel 1 goto use_py
where python >nul 2>&1
if not errorlevel 1 goto use_python
echo Python 3 was not found. Install Python 3 and try again.
pause
exit /b 1

:use_custom
"%PYTHON_EXE%" "%~dp0install.py" "%~dp0." %*
goto done

:use_py
py -3 "%~dp0install.py" "%~dp0." %*
goto done

:use_python
python "%~dp0install.py" "%~dp0." %*

:done
set "result=%errorlevel%"
if not "%result%"=="0" echo Installation failed. See the message above.
pause
exit /b %result%
