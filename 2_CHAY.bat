@echo off
chcp 65001 >nul
cd /d "%~dp0"
python tivena_logo.py
echo.
echo Xong. Mo thu muc output de lay video va xem preview.
start "" "%~dp0output"
pause
