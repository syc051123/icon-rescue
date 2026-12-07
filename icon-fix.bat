@echo off
chcp 65001 >nul 2>&1
setlocal EnableExtensions DisableDelayedExpansion
title Icon Rescue

rem ---------------------------------------------------------------
rem  Icon Rescue - single entry point
rem
rem  Keep this file ASCII-only. cmd.exe mis-parses UTF-8 Chinese in
rem  .bat files (byte-offset shift breaks lines), so every Chinese
rem  message comes from the Python scripts instead.
rem
rem  Usage:
rem    double click              full fix (check + repair + cache)
rem    drag .lnk onto it         pin that shortcut's icon only
rem    ... -admin                relaunch elevated (UAC prompt)
rem    ... -selftest             print environment, change nothing
rem    ... --check               report only, change nothing
rem    ... --no-cache / --yes    passed through to icon_fix.py
rem ---------------------------------------------------------------

rem  %0 is shifted by SHIFT, so snapshot self path before parsing args
set "HERE=%~dp0"
set "SELF=%~f0"
set "PY="
set "PYEXE="
set "PYCMD="
set "PYOPTS="
set "FILES="
set "NEED_ADMIN="
set "SELFTEST="

rem ================= 1. locate python =================
call :find_python
if not defined PYCMD goto :no_python

rem ================= 2. parse args =================
:args
if "%~1"=="" goto after_args
set "A=%~1"
if /i "%A%"=="-admin"    (set "NEED_ADMIN=1" & shift & goto args)
if /i "%A%"=="-selftest" (set "SELFTEST=1"   & shift & goto args)
if "%A:~0,1%"=="-"       (set "PYOPTS=%PYOPTS% %A%" & shift & goto args)
if /i "%~x1"==".lnk"     (set "FILES=%FILES% "%~f1"" & shift & goto args)
echo   skipped (not a shortcut): %~nx1
shift
goto args
:after_args

rem ================= 3. privileges =================
set "ADMIN=0"
"%SystemRoot%\System32\fltmc.exe" >nul 2>&1 && set "ADMIN=1"

if defined SELFTEST goto :selftest
if defined NEED_ADMIN if "%ADMIN%"=="0" goto :elevate

rem ================= 4. dependency preflight =================
%PYCMD% -c "import PIL" >nul 2>&1
if errorlevel 1 (
  echo   [warn] Pillow missing, pin-to-ico will fail:
  echo     %PYEXE% -m pip install -r "%HERE%requirements.txt"
  echo.
)

rem ================= 5. run =================
if defined FILES goto :pin_mode

:fix_mode
title Icon Rescue - one click
%PYCMD% "%HERE%icon_fix.py" %PYOPTS%
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" goto :oops
echo.
echo   Done. Press F5 on the desktop to refresh.
pause
exit /b 0

:pin_mode
title Icon Rescue - drag mode
for %%F in (%FILES%) do (
  echo.
  echo --- %%~nxF
  %PYCMD% "%HERE%icon_pin.py" "%%~fF"
)
echo.
echo   Pinned. If the icon is still blank, run this script once without dragging.
pause
exit /b 0

rem ================= branches =================
:elevate
echo   Elevating for admin rights ...
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -Command "Start-Process -FilePath '%SELF%' -Verb RunAs"
if errorlevel 1 (
  echo   Elevation cancelled, continuing as normal user.
  goto :fix_mode
)
exit /b 0

:oops
echo.
echo  [ERROR] exit code %RC%
if "%RC%"=="2" echo    - exit 2 usually means the .py is missing: check "%HERE%icon_fix.py"
echo    - missing Pillow: %PYEXE% -m pip install -r "%HERE%requirements.txt"
echo    - or blocked by security software?
echo  Send the text above back for a look.
pause
exit /b %RC%

:selftest
echo.
echo  ===== selftest =====
echo   script : %SELF%
echo   python : %PYEXE%
echo   cmd    : %PYCMD%
if "%ADMIN%"=="1" (echo   rights : admin) else (echo   rights : user)
if defined FILES (echo   files  : %FILES%) else (echo   mode   : full fix)
echo   opts   : %PYOPTS%
echo  ====================
pause
exit /b 0

:no_python
echo.
echo  [ERROR] No usable Python found.
echo   1. install Python 3.9+ from https://www.python.org/downloads/
echo      (tick "Add python.exe to PATH" during setup)
echo   2. pip install -r requirements.txt
echo   3. run this script again
pause
exit /b 1

rem ================= subroutines =================
rem  Scan candidates, prefer one that already has Pillow installed.
rem  py launcher first (standard on python.org installs), then a plain
rem  "python" on PATH, then the usual per-user install folders.
rem  PYFB keeps the first interpreter that runs at all, as a fallback.
:find_python
for %%P in (
  "py -3"
  "python"
  "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
  "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
  "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
  "C:\Python313\python.exe"
  "C:\Python312\python.exe"
  "C:\Python311\python.exe"
) do (
  if not defined PY call :probe "%%~P"
)
if not defined PY if defined PYFB (
  set "PY=1"
  set "PYEXE=%PYFB%"
  set "PYCMD=%PYFBCMD%"
)
goto :eof

:probe
set "CAND=%~1"
if exist "%~1" (set "RUN="%~1"") else (set "RUN=%~1")
%RUN% -c "import sys" >nul 2>&1
if errorlevel 1 goto :eof
%RUN% -c "import PIL" >nul 2>&1
if not errorlevel 1 (
  set "PY=1"
  set "PYEXE=%RUN%"
  set "PYCMD=%RUN% -X utf8"
  goto :eof
)
if not defined PYFB (
  set "PYFB=%RUN%"
  set "PYFBCMD=%RUN% -X utf8"
)
goto :eof
goto :eof
