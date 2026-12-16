#!/usr/bin/env python3
"""Create assets/ comparison cards from the actual rendered frames."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import shutil

ROOT = Path(__file__).resolve().parents[1]
A = ROOT / "assets"
A.mkdir(exist_ok=True)
FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_B = "/System/Library/Fonts/STHeiti Medium.ttc"


def font(sz, bold=False):
    try:
        return ImageFont.truetype(FONT_B if bold else FONT, sz)
    except Exception:
        return ImageFont.load_default()


def card(images, labels, title, path, gap=20, bg="#0b1328", scale=1.0):
    ims = [im.convert("RGB") for im in images]
    if scale != 1.0:
        ims = [im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS) for im in ims]
    tw = sum(i.width for i in ims) + gap * (len(ims) + 1)
    th = ims[0].height + 100
    c = Image.new("RGB", (tw, th), bg)
    d = ImageDraw.Draw(c)
    d.text((gap + 4, 16), title, font=font(28, True), fill="#f2f0f7")
    x = gap
    for im, lab in zip(ims, labels):
        c.paste(im, (x, 72))
        d.text((x + 6, 72 + im.height + 8), lab, font=font(18), fill="#b7c7e8")
        x += im.width + gap
    c.save(path)


ref = Image.open(ROOT / "reference/analysis/study_viewport_ref.png")
b0 = Image.open(ROOT / "runs/B0/final.png")
ab = Image.open(ROOT / "runs/AB/final.png")
a = Image.open(ROOT / "runs/A/final.png")
b = Image.open(ROOT / "runs/B/final.png")

card([b0, ab], ["B0 · 初版 · 280 笔", "AB · 组合优化 · 272 笔"], "B0 初版 vs AB 组合优化", A / "side_by_side_B0_AB.png", scale=0.72)
# hand close-up: local (230,240)-(590,910)
box = (230, 240, 590, 910)
card([ref.crop(box), b0.crop(box), ab.crop(box)], ["参考图视口 · 手部局部", "B0 · 手部局部", "AB · 手部局部"],
     "手 / 指 / 腕 / 指根投影 局部放大对照", A / "hand_closeup_compare.png", gap=18)
# cuff close-up: local (0,820)-(470,1410)
box2 = (0, 820, 470, 1410)
card([ref.crop(box2), b0.crop(box2), ab.crop(box2)], ["参考图视口 · 袖口局部", "B0 · 袖口局部", "AB · 袖口局部"],
     "白色褶边袖口 / 滚边 / 垂褶 局部放大对照", A / "cuff_closeup_compare.png", gap=18)
shutil.copyfile(ROOT / "runs/compare/diff_AB.png", A / "diff_AB_vs_B0.png")
shutil.copyfile(ROOT / "runs/compare/side_by_side_ref_B0_AB.png", A / "side_by_side_ref_B0_AB.png")
poster = ROOT / "checkpoints/lesson_frames/lesson_78_wrist_turn.png"
if poster.exists():
    shutil.copyfile(poster, A / "lesson_poster.png")
print("assets written:", sorted(p.name for p in A.iterdir()))
