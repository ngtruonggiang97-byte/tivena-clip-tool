#!/bin/bash
# Tải video trong links.txt rồi gắn logo (bản macOS của 4_TAI_VIDEO_VA_GAN_LOGO.bat)
cd "$(dirname "$0")"
source .venv/bin/activate
echo "Cập nhật yt-dlp (Instagram hay đổi, nên mỗi lần chạy đều cập nhật)..."
python -m pip install -U -q yt-dlp
echo
if ! python tai_video.py; then
  echo; echo "Không có video mới để gắn logo. Xem lỗi ở trên."
  read -n 1 -s -r -p "Bấm phím bất kỳ để đóng..."; exit 1
fi
echo; echo "Đang gắn logo..."
python tivena_logo.py
echo; echo "Xong. Caption gốc nằm trong thư mục caption_goc."
open output
read -n 1 -s -r -p "Bấm phím bất kỳ để đóng..."
