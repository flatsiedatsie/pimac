@echo off
setlocal
if "%~1"=="" (
    echo Usage: %~nx0 ^<DietPi-Boot-Drive^>
    echo Example: %~nx0 D:\
    exit /b 1
)
python "%~dp0apply-dietpi-config.py" "%~1"
exit /b %errorlevel%
