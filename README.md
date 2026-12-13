# Tivena clip tool

Gắn logo Tivena hàng loạt vào video trong `input/`, tự tránh chữ, xóa watermark bên khác, cắt outro đối thủ và nối outro Tivena. Chi tiết xem `HUONG_DAN.txt`.

## macOS
1. Một lần: bấm đúp `mac_1_cai_dat.command` (cần Homebrew; lần đầu macOS có thể chặn file: chuột phải > Open, hoặc chạy `chmod +x *.command`).
2. Bỏ video vào `input/`, bấm đúp `mac_2_chay.command`. Kết quả ở `output/`.
3. Làm lại tất cả: `mac_3_chay_lai_tat_ca.command`.
4. Tải video từ `links.txt` rồi gắn logo: `mac_4_tai_video_va_gan_logo.command` (xem `HUONG_DAN_TAI_VIDEO.txt`).

Lấy bản mới nhất từ GitHub: mở Terminal trong thư mục này, chạy `git pull`.

Hoặc dùng terminal:
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python tivena_logo.py
```

## Windows
Dùng `1_CAI_DAT_MOT_LAN.bat`, `2_CHAY.bat`, `3_CHAY_LAI_TAT_CA.bat`, `4_TAI_VIDEO_VA_GAN_LOGO.bat`.
Đẩy thay đổi lên GitHub: `5_DAY_LEN_GITHUB.bat`.

## Lưu ý
- Video trong `input/`, `output/`, `input_da_lam/` không nằm trong git, hãy copy riêng.
- `cookies.txt`, `links.txt`, `caption_goc/`, `da_tai.jsonl` không lên git (dữ liệu riêng từng máy).
- Muốn đổi logo/outro: thay file trong `logo/` và `outtro/Outtro.mp4`.
