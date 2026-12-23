"""Frame-accurate painting films. Commentary is edited separately from the score."""

import json
import math
import os
import base64
from functools import lru_cache
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image, ImageDraw

from . import project
from src.engine import Canvas
from src.mixing import MIX_TOOLS

FPS = 30
WIDTH, HEIGHT = 1920, 1080
INK = "#171819"
TOOLS = {
    "pencil": "铅笔",
    "taper": "压感笔",
    "flat": "平头笔",
    "airbrush": "喷枪",
    "eraser": "橡皮擦",
    "blur": "模糊",
    "smudge": "涂抹",
}


def schedule(pens, cues):
    """Inclusive stroke IDs are stable even when an earlier stroke is inserted."""
    index = {e["id"]: i + 1 for i, e in enumerate(pens)}
    first = 0
    plan = []
    for stop, seconds, heading, why in cues:
        end = index.get(stop, 0)
        count = round(seconds * FPS)
        if end <= first or count < end - first or not heading or not why:
            raise ValueError(f"invalid film cue ending at {stop}")
        # Square root compression keeps short marks legible without dwelling on big washes.
        weights = [math.sqrt(len(e["samples"])) for e in pens[first:end]]
        total = sum(weights)
        prev = 0
        for i in range(len(weights)):
            frame = i + 1 + round((count - len(weights)) * sum(weights[: i + 1]) / total)
            plan.append((frame - prev, heading, why))
            prev = frame
        first = end
    if first != len(pens):
        raise ValueError("film cues must cover the entire painting")
    return plan


def load(folder, script):
    doc = json.loads(script.read_text(encoding="utf8"))
    if doc.get("revision"):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "draft"
            project.revise(folder, script.parent / doc["revision"], source)
            size, events = project.load(source)
    else:
        size, events = project.load(folder)
    score, notes, _ = project.compile_score(events, size)
    stages = []
    pens = []
    for e in score:
        if e["op"] != "stroke":
            continue
        name = notes[e["id"]][0]
        if not stages or name != stages[-1]:
            stages.append(name)
        pens.append(e)
    return doc["title"], size, score, notes, stages, schedule(pens, doc["cues"])


def timestamp(n):
    s = n // FPS
    return f"{s // 60:02d}:{s % 60:02d}"


@lru_cache(maxsize=128)
def brush(preset, color, force):
    """A presentation-only brush. The point at (24, 164) follows the score."""
    from PIL import ImageColor, ImageFilter

    scale = 3
    sprite = Image.new("RGBA", (144 * scale, 194 * scale))
    d = ImageDraw.Draw(sprite)
    pigment = ImageColor.getrgb(color)
    flat = preset in {"flat", "eraser"}
    # Centre line runs from the contact point up the shaft. Shade a round
    # lacquered handle, ferrule and loaded bristles in this local frame.
    for y in range(154 * scale):
        h = y / scale
        if h < 38:
            u = h / 38
            radius = (
                (9.5 + force * 0.35)
                if flat
                else 0.65 + 8 * u + (5 + force * 0.39) * math.sin(u * math.pi)
            )
            base = tuple(int(c * (1 - u**2) + k * u**2) for c, k in zip(pigment, (100, 65, 45)))
        elif h < 72:
            radius = 10.6 if flat else 9.3
            base = (110, 112, 113) if int(h) in (38, 40, 66, 69, 71) else (190, 193, 194)
        else:
            radius = 8.9 - (h - 72) * 0.037
            if h > 147:
                radius *= math.sqrt(max(0, 1 - ((h - 147) / 7) ** 2))
            base = (241, 224, 22) if 77 <= h < 83 else (39, 40, 42)
        for i in range(-int(radius * scale), int(radius * scale) + 1):
            u = i / (radius * scale)
            shade = 0.58 + 0.42 * math.sqrt(max(0, 1 - u * u)) - 0.22 * u
            if 38 <= h < 72:
                shade -= 0.42 * math.exp(-(((u - 0.4) * 5) ** 2))
            shine = (35 if h < 38 else 65) * math.exp(-(((u + 0.48) * 7) ** 2))
            rgb = tuple(max(0, min(255, round(c * shade + shine))) for c in base)
            d.point((24 * scale + i, 164 * scale - y), rgb)
    sprite = sprite.rotate(-38, Image.Resampling.BICUBIC, center=(24 * scale, 164 * scale))
    # The tilt moves the contact point neither horizontally nor vertically.
    shadow = Image.new("RGBA", sprite.size)
    shadow.putalpha(
        sprite.getchannel("A").filter(ImageFilter.GaussianBlur(3 * scale)).point(lambda a: a * 0.42)
    )
    out = Image.new("RGBA", sprite.size)
    out.alpha_composite(shadow, (3 * scale, 5 * scale))
    out.alpha_composite(sprite)
    return out.resize((144, 194), Image.Resampling.LANCZOS)


def brush_settings(event, store):
    """Show the artist's controls, independent of video scaling and playback speed."""
    tool = event["preset"]
    width = f"{event['diameter_px']:.2f}".rstrip("0").rstrip(".") + " px"
    settings = [("直径", width)]
    if tool in MIX_TOOLS:
        if tool == "blur":
            settings.append(("半径", f"{event['blur_radius_px']:g} px"))
        else:
            settings.append(("拖动", f"{event['drag_px']:g} px"))
        settings.append(("强度", f"{event['strength']:.0%}"))
        hardness = event.get("hardness", 0.15)
    else:
        if tool != "eraser":
            settings.append(("", event["color"].upper()))
        settings.append(("不透明度", f"{event.get('opacity', 1):.0%}"))
        hardness = event.get("hardness")
        if hardness is None:
            hardness = store.doc(tool)["settings"]["hardness"]["base_value"]
    if "edge_profile" in event:
        _, h, a = zip(*event["edge_profile"])
        strength = event.get("opacity", 1)
        settings[-1] = ("不透明度", f"{min(a)*strength:.0%}–{max(a)*strength:.0%}")
        settings.append(("硬度", f"{min(h):.0%}–{max(h):.0%}"))
    else:
        settings.append(("硬度", f"{hardness:.0%}"))
    return settings


class Layout:
    def __init__(self, size):
        self.size = size
        self.scale = min(WIDTH / size[0], HEIGHT / size[1])
        self.w, self.h = [max(1, round(n * self.scale)) for n in size]
        self.x, self.y = (WIDTH - self.w) // 2, (HEIGHT - self.h) // 2

    def clean(self, art):
        image = Image.new("RGB", (WIDTH, HEIGHT), INK)
        image.paste(art, (self.x, self.y))
        return image

    def compose(self, art, event, sample, progress):
        image = self.clean(art)
        x, y, p, _ = sample
        if progress < 1:
            a, b = round(self.x + self.scale * x), round(self.y + self.scale * y)
            if -120 < a < WIDTH + 8 and -4 < b < HEIGHT + 100:
                tool = event["preset"]
                tip = brush(tool, event.get("color", "#B1B1B1"), round(p * 5))
                image.paste(tip, (a - 24, b - 164), tip)
        return image


def stroke_frames(canvas, event, count, size):
    """Yield live samples without lifting the brush between presentation frames."""
    samples = event["samples"]
    pen = event["preset"] not in MIX_TOOLS
    layer = next(item for item in canvas.layers if item.id == event["layer"])
    # Trim the viewing time spent beyond the canvas, but execute every input sample.
    radius = event["diameter_px"] * 0.32
    visible = [
        i
        for i, (x, y, *_) in enumerate(samples)
        if -radius <= x <= size[0] + radius and -radius <= y <= size[1] + radius
    ]
    a, b = (visible[0], visible[-1]) if visible else (0, len(samples) - 1)
    canvas.stroke_begin(event)
    prev = None
    sent = 0
    for frame in range(1, count + 1):
        t = frame / count
        # A short hold on the finished mark makes the change legible.
        move = min(1, t / 0.91)
        end = len(samples) if move >= 1 else 1 + a + int((b - a) * move)
        changed = sent < end
        while sent < end:
            sample = samples[sent]
            canvas.stroke_sample(event, sample, prev)
            prev = sample[3]
            sent += 1
        if changed:
            if end == len(samples):
                canvas.stroke_end(event)
            elif pen:
                canvas.adapter.end_atomic(layer.surface)
                layer.invalidate()
                canvas.adapter.begin_atomic(layer.surface)
        yield changed, samples[end - 1], move


def artwork(canvas, layout):
    rgba = Image.fromarray(canvas.composite())
    paper = Image.new("RGB", rgba.size, "#FAFAF7")
    paper.paste(rgba, mask=rgba.getchannel("A"))
    return paper.resize((layout.w, layout.h), Image.Resampling.LANCZOS)


def frames(title, size, score, notes, stages, plan, track):
    """Render a clean painting stream and record exactly one pressure per frame."""
    layout = Layout(size)
    cues = iter(plan)
    stage = None
    n = 0
    with Canvas(*size) as canvas:
        for event in score:
            if event["op"] != "stroke":
                canvas.apply_event(event)
                continue
            name = notes[event["id"]][0]
            if stage != name:
                stage = name
                print(timestamp(n), name, flush=True)
            count, _, why = next(cues)
            tool = event["preset"]
            row = dict(
                start=n,
                tool=TOOLS[tool],
                settings=brush_settings(event, canvas.store),
                why=why,
                pressure=[],
            )
            track.append(row)
            for changed, sample, t in stroke_frames(canvas, event, count, size):
                if changed:
                    art = artwork(canvas, layout)
                n += 1
                row["pressure"].append(round(sample[2] * 100) if t < 1 else 0)
                yield layout.compose(art, event, sample, t)
        final = layout.clean(artwork(canvas, layout))
        for _ in range(3 * FPS):
            track[-1]["pressure"].append(0)
            yield final


def paint_stream(data, movie):
    track = []
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{WIDTH}x{HEIGHT}",
        "-framerate",
        str(FPS),
        "-i",
        "pipe:0",
        "-an",
        "-vf",
        "scale=out_color_matrix=bt709,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "13",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-movflags",
        "+faststart",
        "-metadata",
        "title=画皮 · " + data[0],
        str(movie),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as ff:
        for frame in frames(*data, track):
            ff.stdin.write(frame.tobytes())
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("ffmpeg failed")
    return track


FOOTER_HEIGHT = 152
PRESSURE_LEFT, PRESSURE_WIDTH = 792, 216
SHEET_SIZE = 36
UI = Path(__file__).with_name("ui")


def html_player(title, rows, movie=None, *, scale=1):
    def encode(path):
        return base64.b64encode(path.read_bytes()).decode("ascii")

    data = json.dumps(
        dict(title=title, rows=rows, fps=FPS, print=movie is None), ensure_ascii=False
    ).replace("<", "\\u003c")
    html = (UI / "film.html").read_text(encoding="utf8")
    html = html.replace("__FONT__", encode(UI / "Saira.ttf")).replace(
        "__MOVIE__", encode(movie) if movie else ""
    )
    return (
        html.replace("__SCALE__", str(scale)).replace("__DATA__", data)
        + "\n<!--"
        + (UI / "OFL.txt").read_text(encoding="utf8")
        + "-->\n"
    )


def browser():
    for exe in (
        os.environ.get("PAINTED_SKIN_CHROME"),
        "chrome-headless-shell",
        "chromium",
        "google-chrome",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ):
        if exe and shutil.which(exe):
            return exe
    for exe in sorted(
        (Path.home() / "Library/Caches/ms-playwright").glob(
            "chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"
        ),
        reverse=True,
    ):
        if os.access(exe, os.X_OK):
            return str(exe)
    raise RuntimeError(
        "MP4 export requires Chrome or Chromium. Set PAINTED_SKIN_CHROME or export .html."
    )


def footer_frames(rows, tmp, title="", scale=1):
    """Rasterize the actual HTML once per stroke, and reuse the 101 pressure cells."""
    width, bar_height = WIDTH * scale, FOOTER_HEIGHT * scale
    cell_width, pressure_left = PRESSURE_WIDTH * scale, PRESSURE_LEFT * scale
    batch = 32 if scale == 2 else SHEET_SIZE
    for start in range(0, len(rows), batch):
        group = rows[start : start + batch]
        page = tmp / "sheet.html"
        png = tmp / "sheet.png"
        page.write_text(html_player(title, group, scale=scale), encoding="utf8")
        atlas_y = len(group) * bar_height
        height = atlas_y + 13 * bar_height
        subprocess.run(
            [
                browser(),
                "--headless",
                "--disable-gpu",
                "--hide-scrollbars",
                "--no-first-run",
                "--disable-background-networking",
                "--force-device-scale-factor=1",
                "--user-data-dir=" + str(tmp / "chrome"),
                "--virtual-time-budget=1000",
                f"--window-size={width},{height}",
                "--screenshot=" + str(png),
                page.as_uri(),
            ],
            check=True,
            timeout=60,
        )
        with Image.open(png) as screenshot:
            if screenshot.size != (width, height):
                raise RuntimeError("Unexpected screenshot dimensions")
            sheet = screenshot.convert("RGB")
        cells = []
        for i in range(101):
            x = (i % 8) * cell_width
            y = atlas_y + (i // 8) * bar_height
            cells.append(sheet.crop((x, y, x + cell_width, y + bar_height)))
        for i, row in enumerate(group):
            footer = sheet.crop((0, i * bar_height, width, (i + 1) * bar_height))
            for p in row["pressure"]:
                footer.paste(cells[p], (pressure_left, 0))
                yield footer.tobytes()


def stack_movie(title, rows, clean, output, tmp):
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(clean),
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{WIDTH}x{FOOTER_HEIGHT}",
        "-framerate",
        str(FPS),
        "-i",
        "pipe:0",
        "-filter_complex",
        "[1:v]scale=out_color_matrix=bt709,format=yuv420p[bar];[0:v][bar]vstack=inputs=2:shortest=1",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "14",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-movflags",
        "+faststart",
        "-metadata",
        "title=画皮 · " + title,
        str(output),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as ff:
        for pixels in footer_frames(rows, tmp, title):
            ff.stdin.write(pixels)
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError("ffmpeg failed to attach the HTML footer")


def export(title, rows, clean, output, tmp):
    player = tmp / "player.html"
    player.write_text(html_player(title, rows, clean), encoding="utf8")
    player.replace(output if output.suffix.lower() == ".html" else output.with_suffix(".html"))
    if output.suffix.lower() == ".mp4":
        movie = tmp / "final.mp4"
        stack_movie(title, rows, clean, movie, tmp)
        movie.replace(output)
    print(output)


def render(folder, output, script=None):
    if output.suffix.lower() not in (".mp4", ".html"):
        raise ValueError("expected .html or .mp4 output")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg with libx264 is required")
    if output.suffix.lower() == ".mp4":
        browser()
    script = script or folder / "film.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent.resolve()) as temp:
        tmp = Path(temp)
        clean = tmp / "canvas.mp4"
        if "shots" in json.loads(script.read_text(encoding="utf8")):
            from . import portrait_film

            title, rows = portrait_film.render(folder, tmp, script)
        else:
            data = load(folder, script)
            title = data[0]
            rows = paint_stream(data, clean)
        export(title, rows, clean, output, tmp)
