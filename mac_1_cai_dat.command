#!/bin/bash
# Cài đặt 1 lần trên macOS: Homebrew, Python, ffmpeg, thư viện Python (trong venv .venv)
cd "$(dirname "$0")"
if ! command -v brew >/dev/null 2>&1; then
  echo "Chưa có Homebrew. Cài theo hướng dẫn tại https://brew.sh rồi chạy lại file này."
  read -n 1 -s -r -p "Bấm phím bất kỳ để đóng..."; exit 1
fi
command -v python3 >/dev/null 2>&1 || brew install python
command -v ffmpeg  >/dev/null 2>&1 || brew install ffmpeg
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
echo; python --version; ffmpeg -version | head -1
echo; echo "CÀI ĐẶT XONG. Từ giờ chỉ cần bấm đúp mac_2_chay.command"
read -n 1 -s -r -p "Bấm phím bất kỳ để đóng..."
