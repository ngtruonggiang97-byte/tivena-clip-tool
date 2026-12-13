#!/bin/bash
cd "$(dirname "$0")"
source .venv/bin/activate
echo "Làm lại TẤT CẢ clip trong input (ghi đè file cũ trong output)..."
python tivena_logo.py --redo
echo; open output
read -n 1 -s -r -p "Bấm phím bất kỳ để đóng..."
