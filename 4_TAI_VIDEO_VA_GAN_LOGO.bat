@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
echo Cap nhat yt-dlp (Instagram hay doi, nen moi lan chay deu cap nhat)...
python -m pip install -U -q yt-dlp
echo.
python tai_video.py
if errorlevel 1 (
  echo.
  echo Khong co video moi de gan logo. Xem loi o tren.
  pause
  exit /b
)
echo.
echo Dang gan logo...
python tivena_logo.py
echo.
echo Xong. Caption goc nam trong thu muc caption_goc.
start "" "%~dp0output"
pause
