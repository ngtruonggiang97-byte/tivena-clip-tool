# -*- coding: utf-8 -*-
"""Tải hàng loạt video từ links.txt vào input/, lưu caption gốc + creator.

Mỗi dòng trong links.txt:  <link>  [tên file tuỳ chọn, có thể kèm _low/_top/_cut3...]
Ví dụ:
  https://www.instagram.com/reel/DgKWnd0PIh6/  Hoi An night
  https://www.instagram.com/reel/Df6O0JoyMgM/
Dòng bắt đầu bằng # bị bỏ qua.
"""
import json
import re
import sys
import datetime
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    print("Chưa có yt-dlp. Chạy: python -m pip install yt-dlp")
    sys.exit(1)

HERE = Path(__file__).resolve().parent
LINKS = HERE / "links.txt"
INPUT = HERE / "input"
OUTPUT = HERE / "output"
CAP_DIR = HERE / "caption_goc"
ARCHIVE = HERE / "da_tai.jsonl"
COOKIES = HERE / "cookies.txt"
FAILED = HERE / "links_loi.txt"


def safe_name(s, maxlen=50):
    s = re.sub(r'[<>:"/\\|?*\n\r\t#&\']', " ", s)
    s = re.sub(r"[^\w\s.\-]", "", s, flags=re.UNICODE)  # bỏ emoji
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:maxlen].strip(" .") or "video"


def norm_url(u):
    u = u.split("?")[0].rstrip("/")
    return u.replace("/reels/", "/reel/")


def read_links():
    if not LINKS.exists():
        LINKS.write_text("# Dán link vào đây, mỗi dòng 1 link (có thể thêm tên sau link)\n", encoding="utf-8")
        return []
    items = []
    for line in LINKS.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if not parts[0].startswith("http"):
            continue
        url = re.sub(r"instagram\.com/[^/]+/(reels?|p)/", r"instagram.com/\1/", parts[0])  # link dạng instagram.com/<user>/reel/...
        items.append((url, parts[1].strip() if len(parts) > 1 else ""))
    return items


def load_archive():
    done = {}
    if ARCHIVE.exists():
        for line in ARCHIVE.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                done[r["url"]] = r
            except Exception:
                pass
    return done


def already_have(rec):
    stem = Path(rec.get("file", "")).stem
    if not stem:
        return False
    return (INPUT / rec["file"]).exists() or any(OUTPUT.glob(f"{glob_escape(stem)}*"))


def glob_escape(s):
    return re.sub(r"([\[\]*?])", r"[\1]", s)


def pick_handle(info):
    for k in ("channel", "uploader_id", "uploader"):
        v = (info.get(k) or "").strip()
        if v and not v.isdigit() and " " not in v:
            return v.lstrip("@")
    return (info.get("uploader") or "").strip()



def main():
    INPUT.mkdir(exist_ok=True)
    CAP_DIR.mkdir(exist_ok=True)
    items = read_links()
    if not items:
        print("links.txt đang trống. Dán link vào links.txt rồi chạy lại.")
        return 2

    done = load_archive()
    opts = {
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(INPUT / "_dl_%(id)s.%(ext)s"),
        "noplaylist": True,
        "playlist_items": "1",
        "quiet": True,
        "no_warnings": True,
        "retries": 3,
        "socket_timeout": 30,
    }
    if COOKIES.exists():
        opts["cookiefile"] = str(COOKIES)
        print("Dùng cookies.txt")

    today = datetime.date.today().isoformat()
    cap_file = CAP_DIR / f"{today}.md"
    ok, skipped, failed = [], [], []

    with yt_dlp.YoutubeDL(opts) as ydl:
        for i, (url, name) in enumerate(items, 1):
            key = norm_url(url)
            # Số thứ tự: lấy theo tên nếu tên đã có sẵn "3. ..." (giữ đúng thứ tự trên sheet), không thì đánh 1, 2, 3...
            m = re.match(r"^\s*(\d+)\s*[.)]\s*(.*)$", name)
            if m:
                prefix, name = f"{int(m.group(1))}. ", m.group(2).strip()
            else:
                prefix = f"{i}. "
            if key in done and already_have(done[key]):
                print(f"[{prefix.strip()}] Bỏ qua (đã tải): {done[key]['file']}")
                skipped.append(key)
                continue
            print(f"[{prefix.strip()}] Đang tải: {url}")
            try:
                info = ydl.extract_info(url, download=True)
                if info and info.get("entries"):
                    info = next(e for e in info["entries"] if e)
                reqs = info.get("requested_downloads") or []
                src = Path(reqs[0]["filepath"]) if reqs else None
                if not src or not src.exists():
                    cands = sorted(INPUT.glob(f"_dl_{glob_escape(info['id'])}.*"))
                    src = cands[0] if cands else None
                if not src:
                    raise RuntimeError("không tìm thấy file sau khi tải")
                desc = (info.get("description") or "").strip()
                handle = pick_handle(info)
                if not name:
                    first = next((l for l in desc.splitlines() if safe_name(l, 40) != "video"), "")
                    name = " ".join(safe_name(first, 60).split()[:5]) or handle or info["id"]
                final = INPUT / f"{prefix}{safe_name(name)}.mp4"
                n = 2
                while final.exists():
                    final = INPUT / f"{prefix}{safe_name(name)} ({n}).mp4"
                    n += 1
                src.rename(final)
                with cap_file.open("a", encoding="utf-8") as f:
                    f.write(f"## {final.stem}\n")
                    f.write(f"Link: {url}\n")
                    f.write(f"Creator: @{handle}\n" if handle else "Creator: (không rõ)\n")
                    f.write("Caption gốc:\n")
                    f.write((desc or "(không có caption)") + "\n\n")
                with ARCHIVE.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"url": key, "file": final.name, "creator": handle,
                                        "date": today}, ensure_ascii=False) + "\n")
                print(f"     -> {final.name}  (@{handle})")
                ok.append(final.name)
            except Exception as e:
                msg = str(e).splitlines()[0][:200]
                print(f"     LỖI: {msg}")
                failed.append((url, msg))

    print()
    print(f"Tải xong: {len(ok)} | Bỏ qua: {len(skipped)} | Lỗi: {len(failed)}")
    if ok:
        print(f"Caption gốc: caption_goc\\{cap_file.name}")
    if failed:
        with FAILED.open("w", encoding="utf-8") as f:
            for url, msg in failed:
                f.write(f"{url}    # {msg}\n")
        print("Link lỗi ghi trong links_loi.txt.")
        if any(k in m.lower() for _, m in failed for k in ("login", "rate", "cookie", "private", "401", "403")):
            print("Gợi ý: Instagram đang đòi đăng nhập -> xuất cookies.txt (xem HUONG_DAN_TAI_VIDEO.txt).")
    return 0 if ok or skipped else 1


if __name__ == "__main__":
    sys.exit(main())
