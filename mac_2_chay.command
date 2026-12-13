#!/bin/bash
cd "$(dirname "$0")"
for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do [ -x "$b" ] && eval "$($b shellenv)" && break; done
source .venv/bin/activate
python tivena_logo.py "$@"
echo; echo "Xong. Mở thư mục output để lấy video và xem preview."
open output
read -n 1 -s -r -p "Bấm phím bất kỳ để đóng..."
