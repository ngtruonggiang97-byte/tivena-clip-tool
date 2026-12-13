@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Lam lai TAT CA clip trong input (ghi de file cu trong output)...
python tivena_logo.py --redo
echo.
echo Xong. Mo thu muc output de lay video va xem preview.
start "" "%~dp0output"
pause
