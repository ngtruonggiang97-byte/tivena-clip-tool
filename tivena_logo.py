#!/usr/bin/env python3
"""
Tivena logo batch tool.

Gắn logo Tivena vào tất cả video trong thư mục input/, tự dò chữ trong clip
để chọn vị trí logo không đè chữ. Kết quả ở output/, kèm ảnh preview và
bảng tổng kết report.csv.

Cần: Python 3.9+, ffmpeg (trong PATH), pip install pillow rapidocr-onnxruntime
"""
import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}

# ---- Cấu hình mặc định (chỉnh ở đây hoặc qua tham số dòng lệnh) ----
LOGO_WIDTH = 0.24      # chiều rộng logo = 24% chiều rộng video
TOP_Y = 0.11           # vị trí mặc định khi logo ở trên: mép trên logo (phần nhìn thấy) ở 11% chiều cao
TOP_MIN = 0.07         # logo được phép trượt lên cao nhất tới 7% chiều cao nếu chữ ở thấp
LOW_Y = 0.68           # vị trí "low": TÂM logo ở 68% chiều cao (khoảng 1/3 từ đáy)
TEXT_PAD = 0.03        # logo cách chữ ít nhất ngần này (tỉ lệ chiều cao khung hình)
OCR_MIN_SCORE = 0.55
# --- Dò watermark của bên khác: quét THEO THỜI GIAN ở dải trên và dải dưới khung hình ---
WM_FPS = 2             # lấy mẫu 2 khung/giây
WM_OCR_W = 720         # ảnh OCR dải trên/dưới thu về rộng 720px (nhanh hơn ~2x, chữ vẫn đọc được)
WM_TOP_BAND = 0.14     # dải trên: 14% chiều cao
WM_BOT_BAND = 0.22     # dải dưới: 22% chiều cao
WM_MAX_H = 0.026       # chữ watermark nhỏ: cao <= 2.6% khung hình
WM_MAX_W = 0.45        # và rộng <= 45% khung hình
WM_MIN_SCORE = 0.30    # watermark mờ nên ngưỡng OCR thấp hơn chữ thường
WM_GAP = 1.1           # giây: cho phép OCR sót tối đa chừng này giữa 2 lần thấy cùng 1 watermark
WM_MIN_DUR = 0.5       # giây: phải thấy ít nhất 2 lần, kéo dài >= 0.5 giây
WM_PAD_T = 0.3         # giây: mở rộng 2 đầu đoạn xóa cho chắc
WM_PAD_TEXT = 0.01     # khoảng đệm với chữ khác
# --- Cắt outro của đối thủ ---
CUT_TAIL = 6.0         # giây: chỉ dò outro đối thủ trong chừng này giây cuối clip
CUT_FPS = 4            # lấy mẫu 4 khung/giây ở đoạn cuối
CUT_OCR_W = 540
CUT_MIN_SCORE = 0.45
CUT_MATCH = 0.6        # độ giống tối thiểu giữa chữ OCR và tên đối thủ
CUT_MIN_KEEP = 3.0     # giây: không cắt nếu phần còn lại < ngần này
CUT_MAX_FRAC = 0.4     # không tự cắt quá 40% độ dài clip (quá thì báo REVIEW, không cắt)
CUT_GAP = 1.0          # giây: cho phép OCR sót giữa các lần thấy tên đối thủ
SAMPLES = 12          # số khung hình lấy mẫu để dò chữ
CRF = 22


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def _fps(r):
    try:
        a, b = r.split("/")
        return float(a) / float(b)
    except Exception:
        return 30.0


def probe(path):
    out = run(["ffprobe", "-v", "error", "-print_format", "json",
               "-show_streams", "-show_format", str(path)]).stdout
    info = json.loads(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    return {
        "w": int(v["width"]), "h": int(v["height"]),
        "dur": float(info["format"]["duration"]),
        "fps": _fps(v.get("r_frame_rate", "30/1")),
        "acodec": a["codec_name"] if a else None,
    }


def make_logo(logo_path, inner_w, out_path):
    """Logo đã có sẵn viền trắng (glow) trong file, nên KHÔNG thêm glow nữa.
    Cắt phần trong suốt thừa, scale sao cho phần logo thật (không tính viền glow) rộng inner_w.
    Trả về (kích thước ảnh, pad) với pad = bề dày viền glow, để choose_slot bỏ viền khi tránh chữ."""
    im = Image.open(logo_path).convert("RGBA")
    a = im.getchannel("A")
    full = a.point(lambda v: 255 if v > 5 else 0).getbbox()
    core = a.point(lambda v: 255 if v > 230 else 0).getbbox()
    scale = inner_w / (core[2] - core[0])
    im = im.crop(full)
    out = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    pad = max(0, round(min(core[0] - full[0], core[1] - full[1],
                           full[2] - core[2], full[3] - core[3]) * scale))
    out.save(out_path)
    return out.size, pad


_ocr = None


def get_ocr():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    return _ocr


def detect_text_boxes(video, info, tmp):
    """Hộp chữ thường (x0,y0,x1,y1 chuẩn hóa 0..1) trên SAMPLES khung hình, để logo tránh chữ."""
    fdir = Path(tmp) / "frames"
    fdir.mkdir(exist_ok=True)
    for f in fdir.glob("*.jpg"):
        f.unlink()
    fps = SAMPLES / max(info["dur"], 0.5)
    run(["ffmpeg", "-v", "error", "-y", "-i", str(video),
         "-vf", f"fps={fps:.5f},scale=640:-2", "-frames:v", str(SAMPLES),
         str(fdir / "f_%02d.jpg")])
    boxes = []
    ocr = get_ocr()
    for fp in sorted(fdir.glob("*.jpg")):
        res, _ = ocr(str(fp))
        w, h = Image.open(fp).size
        for box, text, score in (res or []):
            if float(score) < OCR_MIN_SCORE or len(text.strip()) < 2:
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            boxes.append((min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h))
    return boxes


def detect_watermarks(video, info, tmp):
    """Tìm watermark chữ của bên khác THEO THỜI GIAN.

    Quét dải trên + dải dưới khung hình (độ phân giải gốc) 2 lần/giây, tìm chữ nhỏ
    đứng yên cùng chỗ, cùng nội dung, kéo dài >= 0.5 giây. Trả về list dict:
    rect (chuẩn hóa), t0, t1 (giây), text, n (số lần thấy), whole (True nếu có suốt clip).
    """
    from difflib import SequenceMatcher
    W, H, dur = info["w"], info["h"], info["dur"]
    d = Path(tmp) / "wmf"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir()
    sw = min(W, WM_OCR_W)
    sh = round(H * sw / W)            # chiều cao khung sau khi thu nhỏ
    top_h = round(sh * WM_TOP_BAND)
    bot_h = round(sh * WM_BOT_BAND)
    bot_y = sh - bot_h
    run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-filter_complex",
         f"[0:v]fps={WM_FPS},scale={sw}:{sh},split[a][b];"
         f"[a]crop={sw}:{top_h}:0:0[t];[b]crop={sw}:{bot_h}:0:{bot_y}[u]",
         "-map", "[t]", "-q:v", "3", str(d / "t_%04d.jpg"),
         "-map", "[u]", "-q:v", "3", str(d / "b_%04d.jpg")])
    ocr = get_ocr()
    dets = []  # (t, x0, y0, x1, y1, text, score)
    for prefix, y_off in (("t", 0), ("b", bot_y)):
        for fp in sorted(d.glob(prefix + "_*.jpg")):
            t = (int(fp.stem.split("_")[1]) - 1) / WM_FPS
            res, _ = ocr(str(fp))
            for box, text, score in (res or []):
                text = text.strip()
                if float(score) < WM_MIN_SCORE or len(text) < 3:
                    continue
                xs = [p[0] for p in box]
                ys = [p[1] for p in box]
                x0, x1 = min(xs) / sw, max(xs) / sw
                y0, y1 = (min(ys) + y_off) / sh, (max(ys) + y_off) / sh
                if (y1 - y0) > WM_MAX_H or (x1 - x0) > WM_MAX_W:
                    continue
                dets.append((t, x0, y0, x1, y1, text, float(score)))
    dets.sort(key=lambda m: m[0])

    # gom theo vị trí
    clusters = []
    for m in dets:
        cx, cy = (m[1] + m[3]) / 2, (m[2] + m[4]) / 2
        for c in clusters:
            if abs(c["cx"] - cx) < 0.03 and abs(c["cy"] - cy) < 0.015:
                c["m"].append(m)
                c["cx"], c["cy"] = cx, cy
                break
        else:
            clusters.append({"cx": cx, "cy": cy, "m": [m]})

    wms = []
    for c in clusters:
        run_ = []
        runs = []
        for m in c["m"]:
            if run_ and m[0] - run_[-1][0] > WM_GAP:
                runs.append(run_)
                run_ = []
            run_.append(m)
        if run_:
            runs.append(run_)
        for r in runs:
            if len(r) < 2 or (r[-1][0] - r[0][0]) < WM_MIN_DUR:
                continue
            best = max(r, key=lambda m: m[6])
            # chữ phải ổn định: caption/phụ đề đổi nội dung liên tục thì không phải watermark
            same = sum(1 for m in r if SequenceMatcher(
                None, m[5].lower(), best[5].lower()).ratio() >= 0.5)
            if same < 2 or same / len(r) < 0.6:
                continue
            rect = [min(m[1] for m in r), min(m[2] for m in r),
                    max(m[3] for m in r), max(m[4] for m in r)]
            h_ = rect[3] - rect[1]
            w_ = rect[2] - rect[0]
            cxr, cyr = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
            if cyr < WM_TOP_BAND and (cxr < 0.3 or cxr > 0.7):
                # logo góc trên thường có biểu tượng nằm TRÊN dòng chữ: mở rộng lên trên
                rect = [rect[0] - 0.15 * w_, max(0.0, rect[1] - 5 * h_),
                        rect[2] + 0.15 * w_, rect[3] + 1.2 * h_]
            t0, t1 = r[0][0], r[-1][0]
            whole = t0 <= 0.8 and t1 >= dur - 1.3
            wms.append({"rect": tuple(rect), "t0": t0, "t1": t1, "text": best[5],
                        "n": len(r), "whole": whole})
    wms.sort(key=lambda w: w["t0"])
    return wms


def load_competitors(here):
    """competitors.txt: mỗi dòng 1 tên/handle đối thủ (bỏ qua dòng trống và dòng bắt đầu bằng #)."""
    f = Path(here) / "competitors.txt"
    names = []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip().lower().lstrip("@")
            if len(line) >= 3:
                names.append(line)
    return names


def manual_cut(video):
    """Cắt tay: thêm _cut<giây> vào tên file (vd clip_cut3.5.mp4 = cắt 3.5 giây cuối),
    hoặc file <tên clip>.cut.txt chứa 1 số = số giây cắt ở cuối. Trả về số giây hoặc None."""
    m = re.search(r"_cut(\d+(?:\.\d+)?)", Path(video).stem.lower())
    if m:
        return float(m.group(1))
    f = Path(video).with_suffix(".cut.txt")
    if f.exists():
        try:
            return float(f.read_text(encoding="utf-8").split("#")[0].split()[0])
        except Exception:
            pass
    return None


CTA_RE = re.compile(r"follow|subscribe|@|www\.|\.com|\.vn|bio|like|share|visit|contact|book|"
                    r"tour|travel|journey|explore|more about|thank", re.I)


def detect_outro(video, info, tmp, names):
    """Tự nhận diện end card / outro của bên khác ở cuối clip, KHÔNG cần biết tên trước.

    Đặc điểm end card: các dòng chữ MỚI xuất hiện ở cuối clip, đứng yên cho tới hết clip,
    và nằm ở vị trí chưa từng có chữ trong phần thân clip (caption địa danh đổi liên tục thì không tính).
    Cần >= 2 dòng chữ như vậy, hoặc 1 dòng có dáng CTA/tên page (follow, @, www, tour...).
    names (tùy chọn): tên đối thủ trong competitors.txt / watermark đã dò được, khớp là cắt luôn.
    Trả về (thời điểm cắt, mô tả) hoặc None.
    """
    from difflib import SequenceMatcher
    dur = info["dur"]
    tail = min(CUT_TAIL, 0.5 * dur)
    t_start = max(0.0, dur - tail)

    def read(frames_dir, t0, fps):
        out = []
        ocr = get_ocr()
        for fp in sorted(frames_dir.glob("*.jpg")):
            t = t0 + (int(fp.stem.split("_")[1]) - 1) / fps
            res, _ = ocr(str(fp))
            w, h = Image.open(fp).size
            for box, text, score in (res or []):
                text = text.strip()
                if float(score) < CUT_MIN_SCORE or len(text) < 3:
                    continue
                xs = [q[0] for q in box]
                ys = [q[1] for q in box]
                out.append((t, text, (min(xs) + max(xs)) / 2 / w, (min(ys) + max(ys)) / 2 / h))
        return out

    d = Path(tmp) / "cutf"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir()
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t_start:.2f}", "-i", str(video),
         "-vf", f"fps={CUT_FPS},scale={CUT_OCR_W}:-2", "-q:v", "3", str(d / "c_%04d.jpg")])
    tail_dets = read(d, t_start, CUT_FPS)
    if not tail_dets:
        return None

    # chữ mới, đứng yên tới cuối clip, ở chỗ phần thân chưa có chữ ---
    body = []
    if t_start > 1.0:
        bd = Path(tmp) / "bodyf"
        shutil.rmtree(bd, ignore_errors=True)
        bd.mkdir()
        n = min(24, max(4, int(t_start * 2)))
        run(["ffmpeg", "-v", "error", "-y", "-t", f"{t_start:.2f}", "-i", str(video),
             "-vf", f"fps={n / t_start:.4f},scale={CUT_OCR_W}:-2", "-frames:v", str(n), "-q:v", "3",
             str(bd / "b_%04d.jpg")])
        body = read(bd, 0.0, n / t_start)

    clusters = []   # mỗi cụm = 1 dòng chữ cố định tại 1 vị trí
    for det in tail_dets:
        t, text, cx, cy = det
        for c in clusters:
            if abs(c["cy"] - cy) < 0.02 and abs(c["cx"] - cx) < 0.10:
                c["m"].append(det)
                break
        else:
            clusters.append({"cx": cx, "cy": cy, "m": [det]})

    good = []
    for c in clusters:
        ts = [m[0] for m in c["m"]]
        if len(ts) < 3 or dur - max(ts) > 0.8:            # phải còn tới sát cuối clip
            continue
        if any(abs(b[3] - c["cy"]) < 0.04 and abs(b[2] - c["cx"]) < 0.15 for b in body):
            continue                                        # chỗ này phần thân đã có chữ (caption/watermark)
        # liên tục tới cuối: không đứt quãng quá CUT_GAP
        ts.sort()
        start = ts[-1]
        for t in reversed(ts[:-1]):
            if start - t > CUT_GAP:
                break
            start = t
        if dur - start < 0.75:
            continue
        txt = max((m[1] for m in c["m"]), key=len)
        good.append((start, c["cy"], txt, c["cx"]))
    # end card thật: >= 2 dòng chữ, nằm GIỮA khung, xếp gọn thành 1 khối (logo + tagline), không rải khắp khung
    central = [g for g in good if 0.3 <= g[3] <= 0.7]
    lines = {round(g[1] / 0.03) for g in central}
    block_ok = bool(central) and (max(g[1] for g in central) - min(g[1] for g in central)) <= 0.25
    if len(lines) < 2 or not block_ok:
        return None
    first = min(g[0] for g in central)
    why = "end card: " + " / ".join(g[2] for g in sorted(central, key=lambda g: g[1]))[:60]
    cands = [(first, why)]
    t0, why = min(cands)
    cut_t = max(t_start, t0 - 0.2)
    # bám vào điểm chuyển cảnh gần nhất phía trước (trong 1.5 giây) để cắt gọn
    try:
        ss = max(0.0, cut_t - 1.5)
        out = subprocess.run(
            ["ffmpeg", "-v", "info", "-ss", f"{ss:.2f}", "-t", "2.5", "-i", str(video),
             "-vf", "select='gt(scene,0.25)',showinfo", "-an", "-f", "null", "-"],
            capture_output=True, text=True).stderr
        cuts = [ss + float(x) for x in re.findall(r"pts_time:([\d.]+)", out)]
        cuts = [c for c in cuts if cut_t - 0.5 <= c <= cut_t + 0.5]
        if cuts:
            cut_t = min(cuts, key=lambda c: abs(c - cut_t)) - 0.05
    except Exception:
        pass
    return max(0.0, cut_t), why


def read_manual_wm(video):
    """Tùy chọn: file <tên clip>.wm.txt, mỗi dòng: x y w h [t0 t1] (x,y,w,h tính theo % khung hình,
    t0 t1 tính bằng giây; bỏ t0 t1 = suốt clip). Dùng khi tool không tự bắt được (vd logo chỉ là hình)."""
    f = Path(video).with_suffix(".wm.txt")
    out = []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            parts = line.split("#")[0].split()
            if len(parts) in (4, 6):
                v = [float(p) for p in parts]
                x, y, w, h = v[0] / 100, v[1] / 100, v[2] / 100, v[3] / 100
                t0, t1 = (v[4], v[5]) if len(v) == 6 else (0.0, 1e9)
                out.append({"rect": (x, y, x + w, y + h), "t0": t0, "t1": t1,
                            "text": "thủ công", "n": 0, "whole": len(v) == 4})
    return out


def wm_to_delogo(w, W, H, dur):
    """(x, y, w, h, t_start, t_end) cho ffmpeg delogo; t_start/t_end = None nếu áp dụng suốt clip."""
    r = w["rect"]
    px, py = int(0.012 * W), int(0.006 * H)
    x0 = max(1, int(r[0] * W) - px)
    y0 = max(1, int(r[1] * H) - py)
    x1 = min(W - 2, int(r[2] * W) + px)
    y1 = min(H - 2, int(r[3] * H) + py)
    if r[1] < 0.03:
        y0 = 1  # logo sát mép trên: xóa tới sát mép để không sót nét
    if w["whole"]:
        return (x0, y0, x1 - x0, y1 - y0, None, None)
    ts = 0.0 if w["t0"] <= 0.8 else max(0.0, w["t0"] - WM_PAD_T)  # watermark mở đầu clip: xóa từ giây 0
    return (x0, y0, x1 - x0, y1 - y0, ts, min(dur, w["t1"] + WM_PAD_T + 1.0 / WM_FPS))


def overlap(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    return max(0, x1 - x0) * max(0, y1 - y0)


def choose_slot(boxes, info, logo_size, pad, force=None):
    """Chọn vị trí logo. Chỉ tính phần logo NHÌN THẤY (bỏ viền glow trong suốt).

    Ưu tiên logo ở TRÊN: bắt đầu ở vị trí mặc định (TOP_Y), nếu chạm chữ thì
    trượt dần lên cao (tối đa tới TOP_MIN). Chỉ khi vẫn chạm mới xuống DƯỚI.
    """
    W, H = info["w"], info["h"]
    lw, lh = logo_size
    x = (W - lw) // 2

    def vis_rect(sy):
        return ((x + pad) / W, (sy + pad) / H, (x + lw - pad) / W, (sy + lh - pad) / H)

    padded = [(b[0] - TEXT_PAD, b[1] - TEXT_PAD, b[2] + TEXT_PAD, b[3] + TEXT_PAD)
              for b in boxes]

    def cost(sy):
        r = vis_rect(sy)
        return sum(overlap(r, b) for b in padded)

    # các vị trí ứng viên ở trên: từ TOP_Y đi lên dần tới TOP_MIN (bước 0.5% chiều cao)
    tops = []
    v = TOP_Y
    while v >= TOP_MIN - 1e-9:
        tops.append(round(v * H) - pad)
        v -= 0.005
    low_y = round(LOW_Y * H - (lh - 2 * pad) / 2) - pad

    if force == "top":
        return "top", (x, tops[0]), cost(tops[0]), "forced"
    if force == "low":
        return "low", (x, low_y), cost(low_y), "forced"

    for sy in tops:
        if cost(sy) == 0:
            return "top", (x, sy), 0.0, "ok"
    if cost(low_y) == 0:
        return "low", (x, low_y), 0.0, "ok"
    best_top = min(tops, key=cost)
    if cost(best_top) <= cost(low_y):
        return "top", (x, best_top), cost(best_top), "REVIEW"
    return "low", (x, low_y), cost(low_y), "REVIEW"


def render(video, out, info, logo_png, pos, delogos=None, end=None, outro=None):
    """end = cắt clip tại giây này (None = giữ hết). outro = video outro Tivena nối vào cuối (None = không nối)."""
    W, H = info["w"], info["h"]
    D = end if end else info["dur"]
    ov = f"overlay=x={pos[0]}:y={pos[1]}:format=auto"
    if delogos:
        parts = []
        for x, y, w, h, t0, t1 in delogos:
            f = f"delogo=x={x}:y={y}:w={w}:h={h}"
            if t0 is not None:
                f += f":enable='between(t,{t0:.2f},{min(t1, D):.2f})'"
            parts.append(f)
        fc = f"[0:v]{','.join(parts)}[v0];[v0][1:v]{ov}[vm]"
    else:
        fc = f"[0:v][1:v]{ov}[vm]"
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if end:
        cmd += ["-t", f"{end:.3f}"]
    cmd += ["-i", str(video), "-i", str(logo_png)]
    if outro:
        cmd += ["-i", str(outro)]
        fps = info.get("fps", 30)
        fc += (f";[vm]setsar=1,format=yuv420p[va]"
               f";[2:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
               f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={fps:.3f},format=yuv420p[vo]")
        if info["acodec"]:
            fc += (f";[0:a]aresample=48000,aformat=channel_layouts=stereo,"
                   f"atrim=duration={D:.3f},apad=whole_dur={D:.3f}[a0]")
        else:
            fc += f";anullsrc=r=48000:cl=stereo,atrim=duration={D:.3f}[a0]"
        fc += ";[2:a]aresample=48000,aformat=channel_layouts=stereo[a1]"
        fc += ";[va][a0][vo][a1]concat=n=2:v=1:a=1[vout][aout]"
        maps = ["-map", "[vout]", "-map", "[aout]", "-c:a", "aac", "-b:a", "160k"]
    else:
        maps = ["-map", "[vm]"]
        if info["acodec"]:
            maps += ["-map", "0:a:0"]
            maps += ["-c:a", "copy"] if info["acodec"] == "aac" else ["-c:a", "aac", "-b:a", "160k"]
    cmd += ["-filter_complex", fc] + maps + [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(CRF),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    run(cmd + [str(out)])


def preview(out_video, out_png, info):
    run(["ffmpeg", "-v", "error", "-y", "-i", str(out_video),
         "-vf", f"fps=4/{max(info['dur'], 1):.3f},scale=270:-2,tile=4x1",
         "-frames:v", "1", str(out_png)])


def main():
    global LOGO_WIDTH, TOP_Y, LOW_Y, CRF
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="Gắn logo Tivena hàng loạt")
    ap.add_argument("--input", default=str(here / "input"))
    ap.add_argument("--output", default=str(here / "output"))
    ap.add_argument("--logo", default=None,
                    help="file logo PNG (mặc định: ảnh mới nhất trong thư mục logo/, tên gì cũng được)")
    ap.add_argument("--logo-width", type=float, default=LOGO_WIDTH,
                    help="chiều rộng logo / chiều rộng video (mặc định 0.24)")
    ap.add_argument("--top-y", type=float, default=TOP_Y, help="vị trí mặc định khi logo ở trên (0.11 = 11%% chiều cao)")
    ap.add_argument("--low-y", type=float, default=LOW_Y)
    ap.add_argument("--crf", type=int, default=CRF, help="nhỏ = nét hơn, file nặng hơn")
    ap.add_argument("--wm-mode", choices=["delogo", "off"], default="delogo",
                    help="xử lý watermark: delogo = xóa bằng nội suy (mặc định), off = tắt")
    ap.add_argument("--no-cover", action="store_true", help="tắt tính năng che watermark của bên khác")
    ap.add_argument("--outro", default=str(here / "outtro" / "Outtro.mp4"),
                    help="video outro Tivena nối vào cuối mỗi clip")
    ap.add_argument("--no-outro", action="store_true", help="không nối outro Tivena")
    ap.add_argument("--no-cut", action="store_true", help="tắt tự động cắt outro của đối thủ")
    ap.add_argument("--redo", action="store_true", help="làm lại cả file đã có trong output")
    args = ap.parse_args()
    LOGO_WIDTH, TOP_Y, LOW_Y, CRF = args.logo_width, args.top_y, args.low_y, args.crf

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"Không tìm thấy {tool}. Cài ffmpeg trước (xem HUONG_DAN.txt).")

    if not args.logo:
        imgs = [p for p in (here / "logo").glob("*")
                if p.suffix.lower() in (".png", ".webp") and not p.name.startswith(".")]
        if not imgs:
            sys.exit("Không thấy logo. Bỏ 1 file PNG nền trong suốt vào thư mục logo/")
        args.logo = str(max(imgs, key=lambda p: p.stat().st_mtime))
    print(f"Logo: {Path(args.logo).name}")
    outro = None if args.no_outro else Path(args.outro)
    if outro and not outro.exists():
        sys.exit(f"Không thấy file outro: {outro} (hoặc dùng --no-outro)")
    competitors = load_competitors(here)

    inp, outd = Path(args.input), Path(args.output)
    inp.mkdir(parents=True, exist_ok=True)
    outd.mkdir(parents=True, exist_ok=True)
    (outd / "preview").mkdir(exist_ok=True)
    videos = sorted(p for p in inp.iterdir()
                    if p.suffix.lower() in VIDEO_EXT and not p.name.startswith("."))
    if not videos:
        sys.exit(f"Không có video trong {inp}")

    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, v in enumerate(videos, 1):
            out = outd / f"{v.stem}_tivena.mp4"
            if out.exists() and not args.redo:
                print(f"[{i}/{len(videos)}] bỏ qua (đã có): {v.name}")
                continue
            try:
                info = probe(v)
                W, H = info["w"], info["h"]
                inner_w = round(W * LOGO_WIDTH)
                logo_png = Path(tmp) / "logo.png"
                size, pad = make_logo(args.logo, inner_w, logo_png)
                stem = v.stem.lower()
                force = "top" if "_top" in stem else "low" if "_low" in stem else None
                cover = not args.no_cover and args.wm_mode != "off" and "_nocover" not in stem
                boxes = detect_text_boxes(v, info, tmp)
                note = ""
                delogos = None
                wms = []
                if cover:
                    wms = detect_watermarks(v, info, tmp) + read_manual_wm(v)
                # logo theo luật trên/dưới; tránh luôn vùng watermark
                wm_boxes = [w["rect"] for w in wms]
                slot, pos, ov, status = choose_slot(boxes + wm_boxes, info, size, pad, force)
                note = ""
                if wms and force is None:
                    delogos = [wm_to_delogo(w_, W, H, info["dur"]) for w_ in wms]
                    desc = []
                    for w_ in wms:
                        when = "suốt clip" if w_["whole"] else f"{w_['t0']:.1f}-{w_['t1']:.1f}s"
                        desc.append(f"'{w_['text']}' ({when})")
                    note = "xóa watermark: " + "; ".join(desc) + " - xem lại các đoạn này"
                elif wms and force:
                    note = f"CÓ watermark {wms[0]['text']!r} nhưng không xử lý vì đang ép _{force}"
                    status = "REVIEW"
                # cắt outro của đối thủ
                end = None
                cut = manual_cut(v)
                if cut:
                    end = max(0.5, info["dur"] - cut)
                    note += f" | cắt {cut:.1f}s cuối (thủ công)"
                elif not args.no_cut and "_nocut" not in stem:
                    if True:
                        res = detect_outro(v, info, tmp, None)
                        if res:
                            t_cut, why = res
                            removed = info["dur"] - t_cut
                            if t_cut < CUT_MIN_KEEP or removed > CUT_MAX_FRAC * info["dur"]:
                                note += f" | NGHI có outro đối thủ ({why}, từ {t_cut:.1f}s) nhưng quá dài, KHÔNG tự cắt"
                                status = "REVIEW"
                            else:
                                end = t_cut
                                note += f" | tự cắt outro đối thủ: {removed:.1f}s cuối ({why})"
                render(v, out, info, logo_png, pos, delogos, end, outro)
                preview(out, outd / "preview" / f"{v.stem}.png",
                        {"dur": (end or info["dur"]) + (0.5 if outro else 0)})
                top_txt = f"{min(b[1] for b in boxes)*100:.0f}%" if boxes else "-"
                print(f"[{i}/{len(videos)}] {v.name}: logo {slot} ({status}), {len(boxes)} hộp chữ, chữ cao nhất ở {top_txt}" + (f" | {note}" if note else ""))
                rows.append([v.name, out.name, slot, status, len(boxes), note])
            except Exception as e:  # không để 1 clip lỗi làm hỏng cả lô
                print(f"[{i}/{len(videos)}] LỖI {v.name}: {e}")
                rows.append([v.name, "", "", f"LỖI: {e}", 0, ""])

    with open(outd / "report.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["file_goc", "file_ra", "vi_tri_logo", "trang_thai", "so_hop_chu", "ghi_chu"])
        w.writerows(rows)
    review = [r[0] for r in rows if r[3] != "ok" and r[3] != "forced"]
    print(f"\nXong {len(rows)} clip. Kết quả: {outd}")
    if review:
        print("CẦN XEM LẠI (logo có thể đè chữ hoặc bị lỗi):")
        for r in review:
            print("  -", r)


if __name__ == "__main__":
    main()
