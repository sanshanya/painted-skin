#!/usr/bin/env python3
"""Build labelled contact sheets for the two Moon lesson videos."""
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "moon_lesson"
FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_B = "/System/Library/Fonts/STHeiti Medium.ttc"


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size)


def frame_at(video: Path, t: float, dst: Path):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}",
                    "-i", str(video), "-frames:v", "1", str(dst)], check=True)


def contact_sheet(video: Path, times: list[float], title: str, out: Path, cols: int = 3,
                  cell=(640, 360), label_h: int = 44):
    rows = (len(times) + cols - 1) // cols
    W = cols * cell[0]
    H = 96 + rows * (cell[1] + label_h)
    sheet = Image.new("RGB", (W, H), (7, 12, 24))
    d = ImageDraw.Draw(sheet)
    d.text((32, 20), title, font=font(38, True), fill=(242, 247, 255))
    d.text((W - 32, 38), "R58 → R68  ·  Moon", font=font(22), fill=(124, 156, 204), anchor="ra")
    d.line((32, 78, W - 32, 78), fill=(45, 75, 125), width=2)
    with tempfile.TemporaryDirectory() as td:
        for i, t in enumerate(times):
            fp = Path(td) / f"f_{i:02d}.png"
            frame_at(video, t, fp)
            im = Image.open(fp).convert("RGB").resize(cell, Image.Resampling.LANCZOS)
            r, c = divmod(i, cols)
            x = c * cell[0]
            y = 96 + r * (cell[1] + label_h)
            sheet.paste(im, (x, y))
            mm, ss = divmod(int(t), 60)
            d.rectangle((x, y + cell[1] - 34, x + 118, y + cell[1] - 4), fill=(5, 10, 22))
            d.text((x + 10, y + cell[1] - 30), f"{mm:02d}:{ss:02d}", font=font(20, True), fill=(250, 210, 120))
    sheet.save(out, quality=90)
    print("saved", out, sheet.size)


def main():
    full = ROOT / "moon_R68_full_strokes_1080p.mp4"
    rev = ROOT / "moon_R58_to_R68_revisions_1080p.mp4"
    contact_sheet(full, [1.5, 20, 80, 160, 250, 340, 420, 485, 510],
                  "MOON · 逐笔绘画 / 全幅 + 跟笔特写", OUT / "contact_sheet_full.jpg")
    contact_sheet(rev, [1.5, 5.5, 16, 30, 60, 95, 125, 160, 200, 235, 275, 340, 348, 356, 363, 400, 470, 555],
                  "MOON · 改笔逐笔 / R58 → R68", OUT / "contact_sheet_revisions.jpg")
    # 单张封面：从 revision 预览里挑一帧改笔动作
    import shutil
    src = Path("/tmp/rev68_a.png")
    if src.exists():
        shutil.copyfile(src, OUT / "poster_revisions.png")
    if full.exists():
        frame_at(full, 500.0, OUT / "poster_full.png")


if __name__ == "__main__":
    main()
