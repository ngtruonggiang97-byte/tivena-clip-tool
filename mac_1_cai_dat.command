#!/bin/bash
# Cài đặt 1 lần trên macOS: Homebrew, Python 3.12, ffmpeg, thư viện Python (trong venv .venv)
# Lưu ý: rapidocr-onnxruntime chưa chạy trên Python 3.13+, nên ép dùng Python 3.9-3.12.
cd "$(dirname "$0")"
pause() { read -n 1 -s -r -p "Bấm phím bất kỳ để đóng..."; }

# Homebrew (đường dẫn khác nhau giữa Mac Apple Silicon và Intel)
for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do
  [ -x "$b" ] && eval "$($b shellenv)" && break
done
if ! command -v brew >/dev/null 2>&1; then
  echo "Chưa có Homebrew. Cài theo hướng dẫn tại https://brew.sh rồi chạy lại file này."
  pause; exit 1
fi

# Chọn Python 3.9-3.12
PY=""
for c in python3.12 python3.11 python3.10 python3.9; do
  command -v "$c" >/dev/null 2>&1 && PY="$c" && break
done
if [ -z "$PY" ]; then
  brew install python@3.12 || { echo "Cài Python lỗi."; pause; exit 1; }
  PY="$(brew --prefix python@3.12)/bin/python3.12"
fi

command -v ffmpeg >/dev/null 2>&1 || brew install ffmpeg

rm -rf .venv
"$PY" -m venv .venv || { echo "Tạo venv lỗi."; pause; exit 1; }
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt || { echo "Cài thư viện lỗi."; pause; exit 1; }
echo; python --version; ffmpeg -version | head -1
echo; echo "CÀI ĐẶT XONG. Từ giờ chỉ cần bấm đúp mac_2_chay.command"
pause
