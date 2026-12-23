"""Loopback-only editor. The client owns the draft, the native player owns its pixels."""

import base64
import io
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import tempfile
import webbrowser
import zipfile

from PIL import Image, ImageChops

from src.engine import Canvas
from . import project
from .analysis.report import detect
from .analysis.detector import TYPES

WEB = Path(__file__).with_name("ui")
MAX_BYTES = 32 * 1024 * 1024
STATIC = {"index.html", "studio.css", "studio.js", "Saira.ttf", "OFL.txt"}


def encode(image, thumb=None):
    if thumb:
        image.thumbnail(thumb, Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    image.save(buf, "PNG", compress_level=2)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def read_painting(folder):
    if folder is not None:
        size, events = project.load(folder)
        name = folder.name
    else:
        example = WEB.parents[1] / "examples" / "harbor"
        with tempfile.TemporaryDirectory() as root:
            draft = Path(root) / "finished"
            project.revise(example, example / "finish.json", draft)
            size, events = project.load(draft)
        name = "归帆"
        for event in events:
            if event["op"] == "layer.create":
                event.setdefault("name", event["stage"])
    return dict(name=name, size=size, events=events)


def materialize(data):
    size = project.dimensions(data["size"])
    events = data["events"]
    if not isinstance(events, list) or not events or len(events) > 20000:
        raise ValueError("画稿需要图层，最多可载入 20,000 条事件")
    layers = sum(e["op"] == "layer.create" for e in events)
    if not layers or size[0] * size[1] * (layers + 1) > 320_000_000 or max(size) > 16384:
        raise ValueError("请检查尺寸和图层数，画布可能超出本地内存预算")
    # The command-line player checks for empty drawings. For a new canvas
    # validate layer operations with a temporary control, never render it.
    blank = not any(e["op"] == "stroke" for e in events)
    if blank:
        events = events + [
            dict(
                op="stroke",
                layer=events[0]["layer"],
                id="__blank_validation__",
                preset="pencil",
                color="#000000",
                diameter_px=2,
                control_points=[[0, 0, 0.2], [3, 4, 0.5]],
            )
        ]
    score, notes, _ = project.compile_score(events, size)
    return size, score[:-1] if blank else score, notes


def stage_preview(canvas, cache):
    """Downsample individual layers only for the filmstrip, never for artwork."""
    result = None
    below = None
    for layer in canvas.layers:
        if not layer.visible:
            continue
        if layer.id not in cache:
            tile = Image.fromarray(canvas.export_layer(layer.id))
            tile.thumbnail((272, 168), Image.Resampling.BILINEAR)
            cache[layer.id] = tile
        tile = cache[layer.id].copy()
        if result is None:
            result = Image.new("RGBA", tile.size)
        alpha = tile.getchannel("A")
        raw = alpha
        if layer.clip_to_below:
            if below is None:
                below = raw
                continue
            alpha = ImageChops.multiply(alpha, below)
        below = raw
        if layer.opacity != 1:
            alpha = alpha.point(lambda x: x * layer.opacity)
        tile.putalpha(alpha)
        result.alpha_composite(tile)
    if result is None:
        result = Image.new("RGBA", (canvas.width, canvas.height))
    return encode(result, (136, 84))


def frame(data):
    size, score, notes = materialize(data)
    end = data.get("end", len(score))
    if type(end) is not int or not 1 <= end <= len(score):
        raise ValueError("无效的画稿位置")
    thumbs = []
    cache = {}
    with Canvas(*size) as canvas:
        for i, e in enumerate(score[:end], 1):
            canvas.apply_event(e)
            cache.pop(e["layer"], None)
            if data.get("thumbs") and (
                i == len(score) or notes[e["id"]][0] != notes[score[i]["id"]][0]
            ):
                thumbs.append(dict(end=i, src=stage_preview(canvas, cache)))
        layers = [
            dict(
                id=layer.id,
                visible=layer.visible,
                opacity=layer.opacity,
                src=encode(Image.fromarray(canvas.export_layer(layer.id)), (86, 54)),
            )
            for layer in canvas.layers
        ]
        return dict(image=encode(Image.fromarray(canvas.composite())), layers=layers, thumbs=thumbs)


def samples():
    swatches = {}
    for name in ("pencil", "taper", "flat", "airbrush", "eraser", "blur", "smudge"):
        base = dict(layer="mark", op="stroke")
        seq = [dict(op="layer.create", layer="mark", id="paper")]
        if name in ("eraser", "blur", "smudge"):
            seq.append(
                dict(
                    base,
                    id="ground",
                    color="#171717",
                    preset="flat",
                    diameter_px=24,
                    aspect_ratio=1,
                    control_points=[[16, 27, 0.6], [54, 19, 0.92], [90, 23, 0.98], [137, 22, 0.66]],
                )
            )
        mark = dict(
            base,
            id="stroke",
            preset=name,
            diameter_px=18,
            control_points=[
                [7, 33, 0.05],
                [44, 14, 0.74],
                [81, 19, 0.99],
                [116, 24, 0.58],
                [146, 11, 0.07],
            ],
        )
        if name in ("blur", "smudge"):
            mark.update(strength=0.95, diameter_px=38)
            if name == "blur":
                mark.update(
                    blur_radius_px=10,
                    control_points=[[13, 22, 0.9], [70, 22, 0.95], [132, 22, 0.92]],
                )
            else:
                mark.update(
                    drag_px=11, control_points=[[56, 16, 0.9], [93, 34, 0.99], [136, 31, 0.38]]
                )
        else:
            mark.update(
                color="#171717", diameter_px={"pencil": 6, "airbrush": 34, "flat": 23}.get(name, 18)
            )
            if name == "airbrush":
                mark["dabs_per_actual_radius"] = 7
            if name == "eraser":
                mark.update(control_points=[[61, 39, 0.6], [75, 25, 1], [96, 0, 0.5]])
        seq.append(mark)
        swatches[name] = frame(dict(size=(154, 46), events=seq))["image"]
    return swatches


def archive(data, *, drawing=None):
    materialize(data)
    buf = io.BytesIO()
    w, h = data["size"]
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        if drawing is not None:
            z.writestr("drawing.svg", drawing)
        z.writestr("canvas.json", json.dumps(dict(format=1, width=w, height=h)))
        z.writestr(
            "events.jsonl",
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in data["events"]),
        )
    return buf.getvalue()


def unpack(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if any(z.getinfo(k).file_size > MAX_BYTES for k in ("canvas.json", "events.jsonl")):
            raise ValueError("画稿文件过大")
        meta = json.loads(z.read("canvas.json"))
        if set(meta) != {"format", "width", "height"} or meta.get("format") != 1:
            raise ValueError("仅支持画稿格式 1")
        data = dict(
            size=[meta["width"], meta["height"]],
            events=[json.loads(s) for s in z.read("events.jsonl").splitlines() if s.strip()],
        )
    materialize(data)
    return data


def review(data):
    import numpy as np

    def pixels(value):
        buf = io.BytesIO(base64.b64decode(value.split(",", 1)[1], validate=True))
        with Image.open(buf, formats=["PNG"]) as im:
            if im.width * im.height > 16_000_000:
                raise ValueError("请缩小检查图")
            im = im.convert("RGBA")
            paper = Image.new("RGB", im.size, "white")
            paper.paste(im, mask=im.getchannel("A"))
            return np.array(paper)

    a, b = pixels(data["ref"]), pixels(data["image"])
    doc, _ = detect(a, b, stage=data["stage"])
    rows = sorted((r for r in doc["findings"] if r.get("batch")), key=lambda r: r["batch"])
    return dict(
        mae=round(float(np.abs(a.astype("f") - b).mean()), 2),
        sites=[
            {
                "label": TYPES[r["kind"]],
                **{k: r[k] for k in ("point", "kind", "polarity", "radius", "source", "observed")},
            }
            for r in rows
        ],
    )


class Handler(BaseHTTPRequestHandler):
    content_security_policy = (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'; base-uri 'none'"
    )

    def respond(self, content, kind="application/json", status=200):
        if kind == "application/json":
            content = json.dumps(content, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", self.content_security_policy)
        self.end_headers()
        self.wfile.write(content)

    def allowed(self):
        return (
            self.headers.get("Host") == self.server.host
            and self.headers.get("Origin", self.server.url) == self.server.url
        )

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        name = self.path.split("?")[0].lstrip("/") or "index.html"
        if name == "api/start":
            return self.respond(self.server.painting)
        if name == "api/tools":
            return self.respond(self.server.swatches)
        if name not in STATIC:
            return self.send_error(404)
        self.respond(
            (WEB / name).read_bytes(), mimetypes.guess_type(name)[0] or "application/octet-stream"
        )

    def do_POST(self):
        if not self.allowed() or self.headers.get("X-Studio") != "1":
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= MAX_BYTES:
                raise ValueError("请求过大或为空")
            body = self.rfile.read(length)
            if self.path == "/api/open":
                return self.respond(unpack(body))
            data = json.loads(body)
            if self.path == "/api/save":
                return self.respond(archive(data), "application/zip")
            if self.path == "/api/frame":
                return self.respond(frame(data))
            if self.path == "/api/review":
                return self.respond(review(data))
            self.send_error(404)
        except (
            Image.DecompressionBombError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            RuntimeError,
            OverflowError,
            OSError,
            zipfile.BadZipFile,
        ) as e:
            self.respond(dict(error=str(e)), status=400)


def serve(folder=None, port=8765, open_browser=True):
    with HTTPServer(("127.0.0.1", port), Handler) as server:
        server.painting = read_painting(folder)
        server.swatches = samples()
        server.host = f"127.0.0.1:{server.server_port}"
        server.url = "http://" + server.host
        print("Painted Skin  " + server.url, flush=True)
        if open_browser:
            webbrowser.open(server.url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
