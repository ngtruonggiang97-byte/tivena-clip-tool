@echo off
chcp 65001 >nul
cd /d "%~dp0"
set NEEDRESTART=0

python -c "import sys" >nul 2>nul
if errorlevel 1 (
  echo Dang cai Python, bam Yes neu Windows hoi quyen...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  set NEEDRESTART=1
)

ffmpeg -version >nul 2>nul
if errorlevel 1 (
  echo Dang cai ffmpeg...
  winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements
  set NEEDRESTART=1
)

if "%NEEDRESTART%"=="1" (
  echo.
  echo Da cai xong phan mem. DONG cua so nay, roi bam dup lai file 1_CAI_DAT_MOT_LAN.bat de cai not thu vien.
  pause
  exit /b
)

echo Dang cai thu vien Python...
python -m pip install -r requirements.txt
echo.
echo Kiem tra:
python --version
ffmpeg -version | findstr /b ffmpeg
echo.
echo CAI DAT XONG. Tu gio chi can bam dup 2_CHAY.bat
pause
