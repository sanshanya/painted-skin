#!/usr/bin/env python3
"""Render B1 full replay and the teaching-edited edition (real events only).

Outputs
  lesson_b1_full.mp4       1080x1920, 12 fps, every B1 event from t=0 to t_end, HUD per stroke
  lesson_b1_teaching.mp4   1920x1080, 20 fps, 160 s storyboard:
                           观察/骨架负形 15% · 掌指前臂结构 30% · 明暗体积 20% ·
                           袖口 15% · 蝴蝶与环境 10% · 原稿/修订对照 10%
  reports/teaching_b1.json metadata + ffprobe + hashes
The video frames are produced by replaying the same libmypaint stroke samples as
runs/B1/final.png; no reference pixels are pasted into the study (the reference
appears only in the comparison / observation slides, clearly labelled).
"""
from __future__ import annotations
import argparse
import bisect
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_lesson import FastRenderer, read_events_jsonl  # noqa: E402

FONT_B = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_H = "/System/Library/Fonts/STHeiti Medium.ttc"
BG = (10, 17, 34)
BG2 = (15, 25, 48)
ACC = (127, 169, 238)
WARM = (255, 213, 168)
GREEN = (129, 230, 170)
RED = (255, 135, 135)
WHITE = (242, 246, 255)
MUTED = (165, 184, 214)

_fcache = {}


def F(size, bold=False, hei=False):
    key = (size, bold, hei)
    if key not in _fcache:
        path = FONT_H if hei else FONT_B
        try:
            _fcache[key] = ImageFont.truetype(path, size)
        except Exception:
            _fcache[key] = ImageFont.load_default()
    return _fcache[key]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ffprobe_info(path: Path) -> dict:
    out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height,r_frame_rate,nb_frames,codec_name,duration", "-of", "json", str(path)])
    j = json.loads(out)
    s = j["streams"][0]
    return {"width": s.get("width"), "height": s.get("height"), "fps": s.get("r_frame_rate"), "nb_frames": s.get("nb_frames"),
            "codec": s.get("codec_name"), "duration": s.get("duration"), "sha256": sha256(path), "bytes": path.stat().st_size}


def wrap(d: ImageDraw.ImageDraw, text: str, font, maxw: int):
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur); cur = ""; continue
        if d.textlength(cur + ch, font=font) > maxw and cur:
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def load_events():
    ev = read_events_jsonl(ROOT / "runs" / "B1" / "events.jsonl")
    run = json.loads((ROOT / "runs" / "B1" / "run.json").read_text())
    strokes = [e for e in ev if e.get("op", "stroke") == "stroke"]
    strokes.sort(key=lambda e: float(e.get("t0_ms", 0)))
    starts = [float(e.get("t0_ms", 0)) for e in strokes]
    chapters = run.get("chapters", [])
    return ev, strokes, starts, chapters, float(run.get("t_end_ms", strokes[-1]["t0_ms"] + strokes[-1]["samples"][-1][3]))


def cur_stroke(strokes, starts, t):
    i = bisect.bisect_right(starts, t) - 1
    if i < 0:
        i = 0
    return i, strokes[i]


def cur_chapter(chapters, t):
    for c in chapters:
        if c["start_ms"] <= t < c["end_ms"]:
            return c
    return chapters[-1] if chapters else {"index": 0, "title": "", "start_ms": 0, "end_ms": 1}


def paste_cover(canvas: Image.Image, img: Image.Image, x, y, w, h):
    im = img.convert("RGB").resize((w, h), Image.LANCZOS)
    canvas.paste(im, (x, y))


def paste_fit(canvas: Image.Image, img: Image.Image, x, y, w, h):
    """Preserve aspect ratio; fit inside w x h; centre on dark background."""
    im = img.convert("RGB")
    sc = min(w / im.width, h / im.height)
    nw, nh = max(1, int(round(im.width * sc))), max(1, int(round(im.height * sc)))
    im2 = im.resize((nw, nh), Image.LANCZOS)
    canvas.paste(im2, (x + (w - nw) // 2, y + (h - nh) // 2))


def crop_zoom(frame_rgb: np.ndarray, box, out_w, out_h):
    x0, y0, x1, y1 = box
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(647, x1), min(1410, y1)
    crop = frame_rgb[y0:y1, x0:x1]
    return Image.fromarray(crop).resize((out_w, out_h), Image.LANCZOS)


def border(d, x, y, w, h, col=ACC, width=3):
    d.rectangle([x, y, x + w - 1, y + h - 1], outline=col, width=width)


# ----------------------------------------------------------------------------- full replay
def render_full(out_name="lesson_b1_full.mp4", fps=12, preview=False):
    ev, strokes, starts, chapters, t_end = load_events()
    W, H = 1080, 1920
    CW, CH = 748, 1630
    cx, cy = 42, 88
    nframes = int(t_end / 1000.0 * fps) + 1
    if preview:
        nframes = 90
    out = Path("/tmp") / out_name if preview else ROOT / out_name
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-g", str(fps * 2),
           "-keyint_min", str(fps), "-sc_threshold", "0", "-movflags", "+faststart", "-an", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    r = FastRenderer(ev)
    t0 = time.time()
    for fi in range(nframes):
        t = min(t_end, fi / fps * 1000.0)
        rgba = r.frame(t)
        rgb = rgba[..., :3]
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        paste_cover(im, Image.fromarray(rgb), cx, cy, CW, CH)
        border(d, cx - 2, cy - 2, CW + 4, CH + 4, (44, 64, 106), 2)
        # top
        d.text((42, 20), "B1 结构修订稿 · 完整逐笔重放", font=F(34, True, True), fill=WHITE)
        d.text((W - 330, 32), f"647×1410 · {fps} fps · 1.0× 实时", font=F(18), fill=MUTED)
        # right panel
        px = cx + CW + 24
        pw = W - px - 24
        ch = cur_chapter(chapters, t)
        si, st = cur_stroke(strokes, starts, t)
        d.rounded_rectangle([px, cy, W - 24, cy + 500], radius=14, fill=BG2, outline=(42, 60, 98), width=2)
        d.text((px + 16, cy + 16), "当前章节", font=F(18), fill=MUTED)
        yy = cy + 46
        for line in wrap(d, ch.get("title", ""), F(26, True, True), pw - 32):
            d.text((px + 16, yy), line, font=F(26, True, True), fill=WARM); yy += 34
        yy += 10
        d.text((px + 16, yy), f"第 {ch.get('index', 0)} / {len(chapters)} 章", font=F(18), fill=MUTED); yy += 34
        d.line([(px + 16, yy), (W - 40, yy)], fill=(48, 68, 108), width=1); yy += 18
        d.text((px + 16, yy), "当前笔", font=F(18), fill=MUTED); yy += 28
        d.text((px + 16, yy), f"{st['id']}  ·  第 {si+1} / {len(strokes)} 笔", font=F(22, True), fill=WHITE); yy += 36
        for line in wrap(d, st.get("intent", ""), F(20), pw - 32):
            d.text((px + 16, yy), line, font=F(20), fill=(205, 220, 244)); yy += 28
        yy += 14
        for lab, val in [("已落笔", f"{si+1} 笔"), ("样本", f"{sum(len(s['samples']) for s in strokes[:si+1])}"),
                         ("当前时间", f"{t/1000:6.1f}s / {t_end/1000:.1f}s")]:
            d.text((px + 16, yy), lab, font=F(17), fill=MUTED)
            d.text((px + 112, yy), val, font=F(18, True), fill=WHITE); yy += 28
        # chapter list
        ly = cy + 560
        d.rounded_rectangle([px, ly, W - 24, ly + 600], radius=14, fill=BG2, outline=(42, 60, 98), width=2)
        d.text((px + 16, ly + 14), "章节 / 笔序", font=F(18), fill=MUTED)
        lyy = ly + 48
        for c in chapters:
            act = c["index"] == ch["index"]
            col = ACC if act else (150, 170, 202)
            if act:
                d.rounded_rectangle([px + 8, lyy - 4, W - 32, lyy + 31], radius=6, fill=(26, 44, 80))
            d.text((px + 16, lyy), f"{c['index']:02d}  {c['title'][:17]}", font=F(17, act), fill=col)
            lyy += 38
        # bottom
        by = cy + CH + 22
        d.rounded_rectangle([cx, by, cx + CW, by + 12], radius=6, fill=(27, 41, 71))
        d.rounded_rectangle([cx, by, cx + int(CW * t / t_end), by + 12], radius=6, fill=ACC)
        for c in chapters:
            xx = cx + int(CW * c["start_ms"] / t_end)
            d.line([(xx, by - 4), (xx, by + 16)], fill=(140, 165, 205), width=1)
        d.text((cx, by + 24), "00:00", font=F(16), fill=MUTED)
        d.text((cx + CW - 74, by + 24), f"{t_end/1000:.0f}s", font=F(16), fill=MUTED)
        d.text((cx + CW // 2 - 120, by + 24), "逐笔增量 · 无贴图", font=F(16), fill=MUTED)
        ff.stdin.write(np.asarray(im, dtype=np.uint8).tobytes())
        if fi % 600 == 0:
            print(f"[full] {fi}/{nframes} t={t/1000:.1f}s elapsed={time.time()-t0:.1f}s", flush=True)
    ff.stdin.close(); rc = ff.wait(); r.close()
    meta = {"video": str(out.relative_to(ROOT)) if not preview else str(out), "frames": nframes, "fps": fps, "ffmpeg_exit": rc,
            "events": len(ev), "strokes": len(strokes), "t_end_ms": t_end, "duration_s": round(nframes / fps, 3),
            "size": [W, H], "replay": "FastRenderer from runs/B1/events.jsonl; every event from 0 to t_end; no stills pasted"}
    if not preview:
        meta.update(ffprobe_info(out))
        (ROOT / "reports" / "full_replay_b1.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    print("[full] done", meta.get("sha256", "")[:16], meta["duration_s"], "s")
    return meta


# ----------------------------------------------------------------------------- teaching edition
def E(t):
    return t


def build_storyboard():
    # (kind, duration_s, params)
    return [
        ("obs", 24.0, {}),
        ("error_fingers", 4.0, {}),
        ("play", 44.0, {"ev": [45.996, 46.7, 48.2, 55.0, 58.0, 98.0, 104.0, 113.768],
                         "fr": [0.0, 0.05, 0.11, 0.19, 0.24, 0.76, 0.83, 1.0], "focus": "hand"}),
        ("play", 32.0, {"ev": [113.768, 148.0, 166.0, 174.0, 189.745],
                         "fr": [0.0, 0.38, 0.60, 0.69, 1.0], "focus": "value"}),
        ("error_cuff", 4.0, {}),
        ("play", 20.0, {"ev": [211.635, 228.0, 255.0, 271.635], "fr": [0.0, 0.24, 0.80, 1.0], "focus": "cuff"}),
        ("play", 16.0, {"ev": [271.635, 290.0, 310.0, 324.352, 345.767, 364.497, 376.700],
                         "fr": [0.0, 0.20, 0.42, 0.58, 0.72, 0.87, 1.0], "focus": "env"}),
        ("compare", 16.0, {}),
    ]


def map_time(u, evs, frs):
    u = min(max(u, 0.0), 1.0)
    for i in range(len(evs) - 1):
        if u <= frs[i + 1]:
            k = (u - frs[i]) / max(1e-9, frs[i + 1] - frs[i])
            return (evs[i] + (evs[i + 1] - evs[i]) * k) * 1000.0
    return evs[-1] * 1000.0


ZOOM = {
    "fingers": (270, 330, 590, 650),
    "roots": (300, 430, 600, 730),
    "wrist": (330, 730, 647, 1047),
    "palm": (300, 560, 620, 880),
    "forearm": (370, 960, 647, 1237),
    "hand_wide": (240, 240, 620, 620),
    "cuff": (40, 840, 420, 1220),
    "cuff2": (20, 880, 380, 1240),
    "butterfly": (230, 0, 570, 340),
    "env_wide": (0, 0, 647, 500),
    "wide": (0, 0, 647, 647),
}


def zoom_for(focus, t):
    if focus == "hand":
        if t < 57_000:
            return "roots", "指根连接：四指根部与掌背的遮挡、拇指柱藏在掌后"
        if t < 84_000:
            return "hand_wide", "连续剪影：掌—腕—前臂一条剪影，腕口收窄、下段外扩"
        return "fingers", "指骨分段：PIP / DIP 转折，远节向指尖自然收细"
    if focus == "value":
        # zoom follows the actually active stroke group (verified against events):
        # 113.8-120 palm/thumb + wrist turn; 120-131 forearm left dark plane;
        # 131-140 finger under-sides; 140-163 finger lower/upper planes;
        # 163-181 finger upper highlights; 181-184.5 little-finger highlight;
        # 184.5-189.7 forearm highlight ridge.
        if t < 126_000:
            return "palm", "掌背与腕根转折：鱼际暗面、掌根向腕的冷紫灰转折"
        if t < 131_000:
            return "forearm", "前臂左侧大转折面：从腕骨一路向左下外扩"
        if t < 163_000:
            return "fingers", "四指背光/受光面：沿指骨轴线走，不横切指节"
        if t < 184_500:
            return "roots", "指根与指节受光：窄亮带只贴受光侧，掌右缘亮带贴轮廓"
        return "forearm", "前臂高光脊：一条窄长亮带顺圆柱轴，不横切"
    if focus == "cuff":
        if t < 236_000:
            return "cuff", "袖口第 1–2 组褶片：受光面 / 冷灰紫转折面 / 褶谷暗面"
        if t < 255_000:
            return "cuff2", "第 3–4 组翻卷与长垂褶：上层压住下层的遮挡影"
        return "cuff", "褶脊提白与深色金属滚边：最后加，压住边缘"
    if focus == "env":
        if t < 324_500:
            return "butterfly", "四片翼膜：上左 / 上右 / 下左 / 下右；翼根→翼尖明度渐变"
        if t < 364_500:
            return "env_wide", "发缘、光弧与手后的白色蝶饰：只做环境，不抢主体"
        return "cuff", "蓝发压在袖口上：发束与细丝，后加"
    return "wide", "整体"


BULLETS = {
    "obs": ["先看整体：腕部收窄、前臂外扩", "四指由根到尖收细，指间留负形", "拇指柱上移，压入掌根后方", "参考视口 647×1410；先定关节再落笔"],
    "hand": ["46s 起笔：连续掌—腕—前臂剪影", "四指从指根到指尖分段收细", "先定遮挡：拇指在掌后、小指在最下", "错误对照：B0 四指等粗 → 回退重画"],
    "value": ["先铺大转折面，再叠指根投影", "腕横纹只做柔影，不画成腕带", "前臂左暗右亮，高光脊顺骨轴", "播放：仅开头拇指柱/掌根 0.32–0.57× 慢放；本段 1.6–2.82× 快进"],
    "cuff": ["4 组扇贝褶片，每组 4 个面", "受光面 → 转折面 → 褶谷暗面 → 遮挡影", "深色滚边与金属扣最后加", "错误对照：宽条平铺 → 回退分面"],
    "env": ["四片翼膜：上左 / 上右 / 下左 / 下右", "翼根向翼尖：深青 → 亮青 → 冰白", "翼缘虚实 + 翼根放射翼脉", "发缘与蝶饰只做环境，不抢主体"],
    "compare": ["作者几何腕宽 188→138px（参考 132）；成图蒙版 185px，仍偏宽", "前臂下段 106→171px（参考 171；成图蒙版 175px）", "剪影 IoU 0.668→0.840（作者几何）；成图蒙版 0.690", "明暗相关 0.04→0.11（成图 0.057），未过门"],
}


def slide_compare():
    """4-panel reference | B0 | B1 | C_best (or B1 value) with annotations (1920x1080)."""
    im = Image.new("RGB", (1920, 1080), BG)
    d = ImageDraw.Draw(im)
    d.text((36, 20), "原稿 / 修订 / 优化对照 · 修改原因", font=F(34, True, True), fill=WHITE)
    d.text((1920 - 520, 30), "错误示范 → 回退重画 → 对照验证", font=F(20), fill=WARM)
    ref = Image.open(ROOT / "reference/analysis/study_viewport_ref.png").convert("RGB")
    b0 = Image.open(ROOT / "runs/B0/final.png").convert("RGB")
    b1 = Image.open(ROOT / "runs/B1/final.png").convert("RGB")
    cbest_p = ROOT / "runs/C_best/final.png"
    panels = [("参考视口（实际附件裁切）", ref, ACC, "参考"), ("B0 初版 · 错误示范", b0, RED, "B0"), ("B1 结构修订稿", b1, GREEN, "B1")]
    if cbest_p.exists():
        panels.append(("C_best · 区域最优画法组合", Image.open(cbest_p).convert("RGB"), WARM, "C_best"))
    n = len(panels)
    pw = 360 if n == 4 else 400
    ph = int(pw * 1410 / 647)
    y0 = 84
    gap = (1920 - 60 - n * pw) // max(1, n - 1) if n > 1 else 0
    x0 = 30
    for i, (lab, img, col, short) in enumerate(panels):
        x = x0 + i * (pw + gap)
        paste_cover(im, img, x, y0, pw, ph)
        border(d, x - 2, y0 - 2, pw + 4, ph + 4, col, 3)
        d.text((x + 4, y0 + ph + 10), lab, font=F(21, True), fill=col)
    # annotations on B0: wrist bracket & forearm width
    xb0 = x0 + 1 * (pw + gap)
    xb1 = x0 + 2 * (pw + gap)
    def px(x, p):  # p is panel index, x in 0..647
        return x0 + p * (pw + gap) + int(x / 647 * pw)
    def py(y):
        return y0 + int(y / 1410 * ph)
    # wrist y=880: B0 359..546 ; B1 384..521 ; ref 385..516
    for pi, col, yv, lx, rx2 in [(1, RED, 880, 359, 546), (2, GREEN, 880, 384, 521)]:
        d.line([(px(lx, pi), py(yv)), (px(rx2, pi), py(yv))], fill=col, width=4)
        if pi == 1:
            for j, lab in enumerate(["腕宽 188px（成图蒙版）"]):
                d.text((px(lx, pi) - 6, py(yv) - 30 - j * 20), lab, font=F(15, True), fill=col)
        else:
            for j, lab in enumerate(["作者几何 138px", "成图 185px（蒙版）"]):
                d.text((px(lx, pi) - 6, py(yv) - 48 + j * 20), lab, font=F(15, True), fill=col)
    d.line([(px(541, 1), py(1400)), (px(646, 1), py(1400))], fill=RED, width=4)
    d.text((px(520, 1) - 25, py(1400) - 30), "前臂 106px", font=F(19, True), fill=RED)
    d.line([(px(476, 2), py(1400)), (px(646, 2), py(1400))], fill=GREEN, width=4)
    for j, lab in enumerate(["作者几何 171px", "成图 175px（蒙版）"]):
        d.text((px(476, 2) - 20, py(1400) - 48 + j * 20), lab, font=F(15, True), fill=GREEN)
    # bottom notes
    d.rounded_rectangle([30, 992, 1890, 1074], radius=10, fill=BG2, outline=(48, 70, 112), width=2)
    d.text((48, 1000), "改了什么：", font=F(19, True), fill=WARM)
    d.text((164, 1000), "B0 四指近等粗、掌过宽、腕根断开、前臂过窄 → B1 指骨分段收细、掌—腕—前臂连续剪影、拇指柱上移入掌根。", font=F(18), fill=WHITE)
    d.text((48, 1028), "仍不足：", font=F(19, True), fill=RED)
    d.text((164, 1028), "明暗相关低（0.04→0.11，门限 0.45 未过）；成图腕宽 185px 仍偏宽（作者几何 138px）；柔边/偏圆指根/风格化翼膜。", font=F(18), fill=(225, 232, 246))
    d.text((48, 1053), "注：C_best 未生成（区域画法拼接研究不等同全画面）；参考图仅用于对照观察，不进入画稿重放。", font=F(14), fill=MUTED)
    return im


def render_teaching(out_name="lesson_b1_teaching.mp4", fps=20, preview=False):
    ev, strokes, starts, chapters, t_end = load_events()
    W, H = 1920, 1080
    MAW, MAH = 404, 880
    MX, MY = 30, 86
    ZW = 500
    ZX, ZY = 510, 132
    nframes = int(sum(s[1] for s in build_storyboard()) * fps)
    if preview:
        nframes = 100
    out = Path("/tmp") / out_name if preview else ROOT / out_name
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-g", str(fps * 2),
           "-keyint_min", str(fps), "-sc_threshold", "0", "-movflags", "+faststart", "-an", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    r = FastRenderer(ev)
    board = build_storyboard()
    total_s = sum(b[1] for b in board)

    # source frames for slides
    ref_img = Image.open(ROOT / "reference/analysis/study_viewport_ref.png").convert("RGB")
    skel = Image.open(ROOT / "runs/B1_skeleton/final.png").convert("RGB")
    b0img = Image.open(ROOT / "runs/B0/final.png").convert("RGB")
    b1img = Image.open(ROOT / "runs/B1/final.png").convert("RGB")
    compare_img = slide_compare()
    # reference with faint grid
    ref_grid = ref_img.copy()
    dg = ImageDraw.Draw(ref_grid)
    for gx in range(0, 648, 50):
        dg.line([(gx, 0), (gx, 1410)], fill=(255, 255, 255), width=1)
    for gy in range(0, 1411, 50):
        dg.line([(0, gy), (647, gy)], fill=(255, 255, 255), width=1)
    ref_grid = Image.blend(ref_img, ref_grid, 0.22)

    t0 = time.time()
    fi = 0
    for si, (kind, dur, par) in enumerate(board):
        nf = int(round(dur * fps))
        for k in range(nf):
            u = k / max(1, nf - 1)
            im = Image.new("RGB", (W, H), BG)
            d = ImageDraw.Draw(im)
            # header
            d.text((30, 20), "B1 结构修订稿 · 教学编排版", font=F(32, True, True), fill=WHITE)
            d.text((W - 620, 30), "观察 → 骨架负形 → 明暗体积 → 袖口 / 蝴蝶 → 对照", font=F(19), fill=MUTED)
            # left main
            if kind == "obs":
                main = ref_grid if u < 0.55 else skel
                paste_cover(im, main, MX, MY, MAW, MAH)
                border(d, MX - 2, MY - 2, MAW + 4, MAH + 4, ACC, 2)
                d.text((MX + 4, MY + MAH + 8), "参考视口（实际附件裁切）· 先看负形与关节位置" if u < 0.55 else "B1 骨架检查点 · 腕骨 / 掌骨 / 指骨 / 关节", font=F(18, True), fill=ACC)
                # zoom: other image
                zimg = skel if u < 0.55 else ref_img
                paste_cover(im, zimg, ZX, ZY, ZW, ZW)
                border(d, ZX - 2, ZY - 2, ZW + 4, ZW + 4, WARM, 2)
                d.text((ZX + 4, ZY + ZW + 8), "B1 骨架检查点（先定关节再落笔）" if u < 0.55 else "参考视口：腕宽 132px · 前臂下段 171px", font=F(19, True), fill=WARM)
                title = "01 结构观察 · 先看负形与骨架"
                sub = "参考 vs 骨架：腕部收窄、前臂外扩；四指由根到尖收细；拇指柱上移入掌根"
                bullets = BULLETS["obs"]; ch_t = 0.0
                cur_txt = "观察阶段：不落笔，先读腕—掌—指根的比例与遮挡"
                mode = "参考 / 骨架"
            elif kind == "error_fingers":
                # main: B0 hand wide; zoom: B1 skeleton hand wide
                paste_fit(im, b0img.crop((215, 215, 647, 900)), MX, MY, MAW, MAH)
                border(d, MX - 2, MY - 2, MAW + 4, MAH + 4, RED, 3)
                d.text((MX + 4, MY + MAH + 8), "错误示范 B0：四指近等粗弯管 / 指尖截断 / 平行轮廓", font=F(18, True), fill=RED)
                paste_fit(im, skel.crop((235, 215, 627, 700)), ZX, ZY, ZW, ZW)
                border(d, ZX - 2, ZY - 2, ZW + 4, ZW + 4, GREEN, 3)
                d.text((ZX + 4, ZY + ZW + 8), "回退：先按指骨分段定轴线、关节与收尖", font=F(19, True), fill=GREEN)
                title = "01b 错误对照 → 回退结构"
                sub = "不用高光/阴影遮结构：先退回骨架，重定指根、指节转折与指尖收细"
                bullets = BULLETS["hand"]; ch_t = 46_000.0
                cur_txt = "回退修订：四指中心线由根到尖逐节收细；拇指柱上移入掌根"
                mode = "错误示范 · 回退"
            elif kind == "error_cuff":
                paste_fit(im, b0img.crop((20, 840, 430, 1250)), MX, MY, MAW, MAH)
                border(d, MX - 2, MY - 2, MAW + 4, MAH + 4, RED, 3)
                d.text((MX + 4, MY + MAH + 8), "错误示范 B0：宽条平铺，褶片层级与受光面不清", font=F(18, True), fill=RED)
                paste_fit(im, b1img.crop((20, 840, 430, 1250)), ZX, ZY, ZW, ZW)
                border(d, ZX - 2, ZY - 2, ZW + 4, ZW + 4, GREEN, 3)
                d.text((ZX + 4, ZY + ZW + 8), "修订：4 组扇贝分面，受光 / 转折 / 褶谷 / 遮挡影", font=F(19, True), fill=GREEN)
                title = "04b 错误对照 → 回退分面"
                sub = "把平行宽条拆成 4 组褶片：每组先定受光面与转折面，再压褶谷与遮挡影，滚边最后加"
                bullets = BULLETS["cuff"]; ch_t = 211_800.0
                cur_txt = "回退修订：宽条 → 扇贝分面；深色滚边与金属扣后置"
                mode = "错误示范 · 回退"
            elif kind == "compare":
                # full-frame compare slide, no left panel
                im.paste(compare_img, (0, 0))
                ff.stdin.write(np.asarray(im, dtype=np.uint8).tobytes())
                fi += 1
                if fi % 200 == 0:
                    print(f"[teach] {fi}/{nframes} elapsed={time.time()-t0:.1f}s", flush=True)
                continue
            else:  # play
                focus = par["focus"]
                t_ev = map_time(u, par["ev"], par["fr"])
                rgba = r.frame(t_ev)
                rgb = rgba[..., :3]
                paste_cover(im, Image.fromarray(rgb), MX, MY, MAW, MAH)
                border(d, MX - 2, MY - 2, MAW + 4, MAH + 4, (44, 64, 106), 2)
                zname, zlab = zoom_for(focus, t_ev)
                zbox = ZOOM[zname]
                zim = crop_zoom(rgb, zbox, ZW, ZW)
                im.paste(zim, (ZX, ZY))
                border(d, ZX - 2, ZY - 2, ZW + 4, ZW + 4, WARM, 3)
                d.text((ZX + 4, ZY + ZW + 8), "局部放大 · " + zlab[:34], font=F(18, True), fill=WARM)
                ch = cur_chapter(chapters, t_ev)
                csi, cst = cur_stroke(strokes, starts, t_ev)
                title = f"{ch.get('index', 0):02d} {ch.get('title', '')}"
                sub = zlab
                bullets = BULLETS[focus]
                ch_t = t_ev
                cur_txt = f"{cst['id']} · {cst.get('intent', '')}"
                mode = "逐笔重放"
                # playback speed
                evs, frs = par["ev"], par["fr"]
                # local slope
                dt_ev = 0.0
                for q in range(len(evs) - 1):
                    if frs[q] <= u <= frs[q + 1] + 1e-9:
                        dt_ev = (evs[q + 1] - evs[q]) / max(1e-9, (frs[q + 1] - frs[q]) * dur) if frs[q + 1] > frs[q] else 0
                        break
                spd = f"{dt_ev:.2f}×" if dt_ev > 0 else "1.0×"
                d.text((ZX + ZW - 96, ZY + 8), f"速度 {spd}", font=F(17, True), fill=(12, 20, 40))
                # right panel
                rx = ZX + ZW + 34
                rw = W - rx - 34
                d.rounded_rectangle([rx, 86, W - 30, 420], radius=14, fill=BG2, outline=(48, 70, 112), width=2)
                yy = 102
                d.text((rx + 18, yy), mode, font=F(17), fill=ACC); yy += 30
                for line in wrap(d, title, F(28, True, True), rw - 36)[:2]:
                    d.text((rx + 18, yy), line, font=F(28, True, True), fill=WHITE); yy += 38
                yy += 6
                for line in wrap(d, sub, F(19), rw - 36)[:2]:
                    d.text((rx + 18, yy), line, font=F(19), fill=(200, 216, 240)); yy += 27
                yy += 12
                d.line([(rx + 18, yy), (W - 48, yy)], fill=(48, 70, 112), width=1); yy += 16
                d.text((rx + 18, yy), "本阶段要点", font=F(18, True), fill=WARM); yy += 32
                for b in bullets:
                    for line in wrap(d, "· " + b, F(19), rw - 36):
                        d.text((rx + 18, yy), line, font=F(19), fill=(225, 233, 247)); yy += 28
                    yy += 4
                # current stroke box
                d.rounded_rectangle([rx, 442, W - 30, 640], radius=14, fill=BG2, outline=(48, 70, 112), width=2)
                d.text((rx + 18, 456), "当前笔 / 动作解释", font=F(18), fill=MUTED)
                yy = 490
                for line in wrap(d, cur_txt, F(21, True), rw - 36)[:4]:
                    d.text((rx + 18, yy), line, font=F(21, True), fill=WHITE); yy += 31
                yy += 6
                d.text((rx + 18, yy), f"已落笔 {csi+1} / {len(strokes)} 笔   ·   事件时间 {t_ev/1000:.1f}s / {t_end/1000:.1f}s", font=F(17), fill=MUTED)
                # chapter list
                ly = 660
                d.rounded_rectangle([rx, ly, W - 30, 1030], radius=14, fill=BG2, outline=(48, 70, 112), width=2)
                d.text((rx + 18, ly + 14), "章节进度", font=F(18), fill=MUTED)
                lyy = ly + 46
                for c in chapters:
                    act = c["index"] == ch["index"]
                    col = ACC if act else (150, 170, 202)
                    if act:
                        d.rounded_rectangle([rx + 10, lyy - 4, W - 42, lyy + 29], radius=6, fill=(26, 44, 80))
                    d.text((rx + 18, lyy), f"{c['index']:02d}  {c['title'][:20]}", font=F(16, act), fill=col)
                    lyy += 33
                # bottom progress
                bx, bw = 30, W - 60
                by = 1062
                d.rounded_rectangle([bx, by, bx + bw, by + 8], radius=4, fill=(27, 41, 71))
                d.rounded_rectangle([bx, by, bx + int(bw * min(1.0, (fi + 1) / nframes)), by + 8], radius=4, fill=ACC)
                # segment ticks
                acc = 0.0
                for sb in board:
                    acc += sb[1]
                    xx = bx + int(bw * acc / total_s)
                    d.line([(xx, by - 3), (xx, by + 11)], fill=(140, 165, 205), width=1)
            # common header/footer for non-compare frames
            if kind != "compare":
                d.text((30, 58), "结构观察 15% · 掌指前臂结构 30% · 明暗体积 20% · 袖口 15% · 蝴蝶环境 10% · 对照 10%", font=F(16), fill=(120, 140, 172))
                d.text((30, 1034), "B1 结构修订稿 · 实时逐笔重放（仅参考/对照画面使用参考图，且不入画稿）", font=F(16), fill=MUTED)
                # time
                d.text((W - 330, 1034), f"B1 事件 {ch_t/1000:6.1f}s / {t_end/1000:.0f}s", font=F(16), fill=MUTED)
            ff.stdin.write(np.asarray(im, dtype=np.uint8).tobytes())
            fi += 1
            if fi % 300 == 0:
                print(f"[teach] {fi}/{nframes} elapsed={time.time()-t0:.1f}s", flush=True)
    ff.stdin.close(); rc = ff.wait(); r.close()
    meta = {"video": str(out.relative_to(ROOT)) if not preview else str(out), "frames": nframes, "fps": fps, "ffmpeg_exit": rc,
            "duration_s": round(nframes / fps, 3), "size": [W, H], "storyboard": [{"kind": k, "duration_s": dd} for k, dd, _ in board],
            "allocation": {"观察/骨架负形": "15.0%", "掌指前臂结构": "30.0%", "明暗体积": "20.0%", "袖口": "15.0%", "蝴蝶与环境": "10.0%", "原稿/修订对照": "10.0%"},
            "note": "playback maps teaching time to B1 event time with piecewise keyframes; ONLY the opening thumb-column/palm-root (hand 45.996-48.2s, 0.32-0.57x) is slow-motion; the rest is fast-forward (hand 1.3-1.95x, value 1.6-2.8x, cuff 2.4-4.2x, env 5.6-9.6x); zoom follows the actually active stroke group (value: palm/wrist turn 113.8-126s, forearm 126-131s, fingers 131-163s, roots/finger highlights 163-184.5s, forearm ridge 184.5-189.7s); error slides use B0 crops; comparison slide uses reference+B0+B1 (C_best absent)"}
    if not preview:
        meta.update(ffprobe_info(out))
        (ROOT / "reports" / "teaching_b1.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    print("[teach] done", meta.get("sha256", "")[:16], meta["duration_s"], "s")
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["full", "teaching", "both"], default="both")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()
    if args.mode in ("full", "both"):
        render_full(preview=args.preview)
    if args.mode in ("teaching", "both"):
        render_teaching(preview=args.preview)


if __name__ == "__main__":
    main()
