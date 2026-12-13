# Tivena clip tool

Gắn logo Tivena hàng loạt vào video trong `input/`, tự tránh chữ, xóa watermark bên khác, cắt outro đối thủ và nối outro Tivena. Chi tiết xem `HUONG_DAN.txt`.

## macOS
1. Một lần: bấm đúp `mac_1_cai_dat.command` (cần Homebrew; lần đầu macOS có thể chặn file: chuột phải > Open, hoặc chạy `chmod +x *.command`).
2. Bỏ video vào `input/`, bấm đúp `mac_2_chay.command`. Kết quả ở `output/`.
3. Làm lại tất cả: `mac_3_chay_lai_tat_ca.command`.

Hoặc dùng terminal:
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python tivena_logo.py
```

## Windows
Dùng `1_CAI_DAT_MOT_LAN.bat`, `2_CHAY.bat`, `3_CHAY_LAI_TAT_CA.bat`.

## Lưu ý
- Video trong `input/` và `output/` không nằm trong git, hãy copy riêng.
- Muốn đổi logo/outro: thay file trong `logo/` và `outtro/Outtro.mp4`.
