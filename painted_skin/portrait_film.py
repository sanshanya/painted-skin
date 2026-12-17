"""Full-height portrait replay plus a sequence of art-directed detail shots."""

import ctypes as ct
import json
from pathlib import Path
import sys
import subprocess
import hashlib

import cv2
import numpy as np
from PIL import Image
from src.engine import Canvas
from src.adapter import PaintAdapter
from . import film as f


class Regions(PaintAdapter):
    rect = None

    def end_atomic(self, handle):
        values = [ct.c_int() for _ in range(4)]
        self.lib.adapter_surface_end_atomic(ct.c_void_p(handle), *[ct.byref(v) for v in values])
        self.rect = tuple(v.value for v in values)


def timeline(doc, score, plan):
    shots = iter(zip(doc["cues"], doc["shots"]))
    cue, shot = next(shots)
    for e, item in zip((e for e in score if e["op"] == "stroke"), plan):
        yield item, shot
        if e["id"] == cue[0]:
            cue, shot = next(shots, (None, None))


def render(folder, root, script=None, *, uhd=False):
    width, height, left_width = (3840, 1856, 1320) if uhd else (1920, 1080, 768)
    detail_width = width - left_width
    interp = cv2.INTER_CUBIC if uhd else cv2.INTER_LINEAR
    line = 2 if uhd else 1
    root.mkdir(exist_ok=True, parents=True)
    script = script or folder / "film.json"
    doc = json.loads(script.read_text())
    title, size, score, notes, stages, plan = f.load(folder, script)
    clock = timeline(doc, score, plan)
    cx, cy, begin, end, tail = doc["closing"]
    if len(doc["shots"]) != len(doc["cues"]) or tail < 2:
        raise ValueError(
            "Each cue needs a detail shot and a closing shot must have at least two frames"
        )
    if any(
        not 2 <= span <= min(size[0], size[1] * detail_width / height)
        for span in [s[2] for s in doc["shots"]] + [begin, end]
    ):
        raise ValueError("Detail shot exceeds painting bounds")
    extension = "dylib" if sys.platform == "darwin" else "so"
    lib = ct.CDLL(
        str(Path(__file__).resolve().parents[1] / "src/native/build" / ("film_region." + extension))
    )
    paint = lib.film_region
    paint.restype = None
    adapter = Regions()
    w, h = size
    rgb = np.full((h, w, 3), [250, 250, 247], dtype=np.uint8)
    out = np.empty((height, width, 3), np.uint8)
    full = (0, 0, w, h)
    track = []
    count = 0
    dirty = True
    cv2.setNumThreads(3)
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        "30",
        "-i",
        "-",
        "-an",
        "-vf",
        "scale=out_color_matrix=bt709,format=" + ("yuv444p" if uhd else "yuv420p"),
        "-c:v",
        "libx264",
        "-crf",
        "10" if uhd else "14",
        "-preset",
        "ultrafast" if uhd else "veryfast",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-movflags",
        "+faststart",
        str(root / "canvas.mp4"),
    ]
    with Canvas(w, h, adapter=adapter) as c, subprocess.Popen(cmd, stdin=subprocess.PIPE) as ff:

        def display(shot):
            x, y, span = shot
            crop_h = round(span * height / detail_width)
            u = min(w - span, max(0, x - span // 2))
            v = min(h - crop_h, max(0, y - crop_h // 2))
            cv2.resize(rgb, (left_width, height), out[:, :left_width], interpolation=interp)
            cv2.resize(
                rgb[v : v + crop_h, u : u + span],
                (detail_width, height),
                out[:, left_width:],
                interpolation=interp,
            )
            out[:, left_width - line : left_width + line] = [24, 26, 31]
            return u, v, detail_width / span

        def send(img):
            nonlocal count
            ff.stdin.write(memoryview(img))
            count += 1

        for e in score:
            if e["op"] != "stroke":
                c.apply_event(e)
                dirty = dirty or e["op"] == "layer.update"
                continue
            (frames, stage, why), shot = next(clock)
            if not track or track[-1]["why"] != why:
                print(count, len(track), stage, why, flush=True)
            row = dict(
                start=count,
                tool=f.TOOLS[e["preset"]],
                settings=f.brush_settings(e, c.store),
                why=why,
                pressure=[],
                id=e["id"],
                stage=stage,
            )
            track.append(row)
            layers = [a for a in c.layers if a.visible and a.opacity]
            if any(a.clip_to_below or a.blend_mode != "normal" for a in layers):
                raise ValueError("unsupported layer")
            if not layers:
                raise ValueError("No visible layers")
            surfaces = (ct.c_void_p * len(layers))(*(a.surface for a in layers))
            opacity = (ct.c_float * len(layers))(*(a.opacity for a in layers))
            for changed, s, t in f.stroke_frames(c, e, frames, size):
                if changed:
                    rect = full if dirty or e["preset"] in f.MIX_TOOLS else adapter.rect
                    paint(surfaces, opacity, len(layers), *rect, ct.c_void_p(rgb.ctypes.data))
                    dirty = False
                u, v, r = display(shot)
                x, y, p, _ = s
                row["pressure"].append(round(p * 100))
                if t < 1 or frames <= 2:
                    xx, yy = round(x * left_width / w), round(y * height / h)
                    a, b = round(left_width + (x - u) * r), round((y - v) * r)
                    if left_width + 2 <= a < width and 0 <= b < height:
                        radius = 10 if uhd else 6
                        cv2.circle(out, (xx, yy), radius, (18, 20, 25), 2 * line + 1, cv2.LINE_AA)
                        cv2.circle(out, (xx, yy), radius, (255, 255, 255), line, cv2.LINE_AA)
                    else:
                        a, b = xx, yy
                    if 0 <= a < width and 0 <= b < height:
                        tip = f.brush(e["preset"], "#667188", round(p * 5))
                        if frames < 4:
                            tw, th, dx, dy = (124, 167, 21, 141) if uhd else (72, 97, 12, 82)
                        else:
                            tw, th, dx, dy = (248, 334, 41, 282) if uhd else (144, 194, 24, 164)
                        tip = tip.resize((tw, th), Image.Resampling.LANCZOS)
                        left, top = a - dx, b - dy
                        x1, y1 = max(0, left), max(0, top)
                        x2, y2 = min(width, left + tip.width), min(height, top + tip.height)
                        tile = Image.fromarray(out[y1:y2, x1:x2])
                        tile.paste(tip, (left - x1, top - y1), tip)
                        out[y1:y2, x1:x2] = np.asarray(tile)
                send(out)
        print("final composite", count, flush=True)
        final = c.composite()
        Image.fromarray(final).save(root / "final.png")
        print("sha256", hashlib.sha256((root / "final.png").read_bytes()).hexdigest(), flush=True)
        paper = Image.new("RGB", size, "#fafaf7")
        paper.paste(Image.fromarray(final), mask=Image.fromarray(final[:, :, 3]))
        delta = cv2.absdiff(rgb, np.asarray(paper))
        print("difference", delta.mean(), delta.max(), (delta > 2).sum(), flush=True)
        rgb[:] = np.asarray(paper)
        for j in range(tail):
            display(
                (cx, cy, round(begin + (end - begin) * (1 - np.cos(j * np.pi / (tail - 1))) / 2))
            )
            row["pressure"].append(0)
            send(out)
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError("Portrait stream encoding failed")
    return title, track
