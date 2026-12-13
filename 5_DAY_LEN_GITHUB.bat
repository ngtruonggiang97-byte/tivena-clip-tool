@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Dang day code len GitHub...
git add -A
git commit -m "Cap nhat tool %date% %time%"
git push
echo.
echo Xong. Neu co loi dang nhap GitHub thi chup man hinh gui Claude.
pause
