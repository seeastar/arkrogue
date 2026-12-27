@echo off
setlocal
call "%~dp0arkrogue.cmd" setup %*
set "ARK_EXIT=%errorlevel%"
echo.
if "%ARK_EXIT%"=="0" (
    echo [ArkRogue] Setup completed.
) else (
    echo [ArkRogue] Setup failed ^(exit code %ARK_EXIT%^). If a resident Player window is running, close it first and retry.
)
if "%~1"=="" pause
exit /b %ARK_EXIT%
