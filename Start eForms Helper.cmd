@echo off
rem Double-click this to start the eForms Form 1 helper. The first time, it installs the helper (a few minutes; this
rem window closes by itself), then opens the setup window. After that it opens the window straight away.
setlocal
cd /d "%~dp0"
if exist .venv\Scripts\pythonw.exe goto :run
echo Installing the eForms Form 1 helper. This takes a few minutes; this window closes by itself when it's done.
echo.
rem CI=1 only stops install.cmd pausing at the end; a failed install pauses below instead.
set "CI=1"
rem By full path: on a PC with NoDefaultCurrentDirectoryInExePath set, cmd won't run a bare name from this folder.
call "%~dp0install.cmd"
if errorlevel 1 goto :failed
:run
.venv\Scripts\python.exe -c "import tkinter" >nul 2>&1 || goto :notk
rem One line with "& exit /b" (as in atf.cmd): an update that replaces this file while it runs can't make cmd read on.
start "" .venv\Scripts\pythonw.exe src\gui.py & exit /b

:failed
echo.
echo The install didn't finish. Read the messages above, then double-click this file again to try once more.
pause
exit /b 1

:notk
echo.
echo This Python has no Tkinter, which the setup window needs. Use atf.cmd instead, or reinstall Python with
echo "tcl/tk and IDLE" ticked, delete the .venv folder, and double-click this file again.
pause
exit /b 1
