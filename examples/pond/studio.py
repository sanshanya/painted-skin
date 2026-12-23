"""Loopback-only pose editor. The browser keeps changes until the user exports."""

import argparse
import io
import json
import mimetypes
import subprocess
import webbrowser
import zipfile
from functools import lru_cache
from http.server import HTTPServer
from pathlib import Path

from PIL import Image

from painted_skin import project, series
from painted_skin.studio import Handler as BaseHandler
from painted_skin.studio import encode

from . import take
from .compare import CHANGE, delta
from .evidence import measures, outline, score_hash
from .render import reference
from .swim import Pond
from .volume import sample_model

WEB = Path(__file__).parent
CONTROLS = {
    "motion": {
        "amplitude": (0.10, 0.48, "摆尾幅度", 0.01),
        "tail_span": (0.60, 1.05, "尾鳍展开", 0.01),
        "fin_sweep": (0.0, 0.4, "胸鳍摆动", 0.01),
    },
    "light": {
        "azimuth": (-180, 180, "主光方向", 1),
        "elevation": (10, 90, "主光高度", 1),
        "power": (0, 1.4, "受光强度", 0.01),
    },
    "water": {
        "wind": (0, 1.8, "风浪", 0.01),
        "wake": (0, 1.8, "游痕", 0.01),
        "refraction": (0, 2.2, "折射", 0.01),
    },
}


def checked(request, count):
    if not isinstance(request, dict) or set(request) != {"frame", "options"}:
        raise ValueError("需要帧号和改动")
    i, options = request["frame"], request["options"]
    if type(i) is not int or not 0 <= i < count or not isinstance(options, dict):
        raise ValueError("帧号或指令格式不正确")
    for family, values in options.items():
        if family == "cues":
            if not isinstance(values, list) or len(values) > 12:
                raise ValueError("画室最多同时编辑 12 个转向点")
            for item in values:
                if (
                    not isinstance(item, dict)
                    or type(item.get("width")) not in (int, float)
                    or not 1 <= item["width"] <= 3
                ):
                    raise ValueError("局部转向的单侧过渡请设在 1 到 3 秒")
            continue
        if family not in CONTROLS or not isinstance(values, dict):
            raise ValueError("未知的指令类别")
        for key, value in values.items():
            if key not in CONTROLS[family]:
                raise ValueError("未知的画笔参数")
            lo, hi, label, _ = CONTROLS[family][key]
            if type(value) not in (int, float) or not lo <= value <= hi:
                raise ValueError(f"{label}应在 {lo} 到 {hi} 之间")
    return i, options


def archive(scene, i, base, events, options, pic):
    plan = series.patch_between(base, events)
    if plan and series.verify_branch(base, plan) != events:
        raise ValueError("笔画改动无法重建本帧")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=4) as z:

        def put(path, content):
            z.writestr(
                path, json.dumps(content, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
            )

        for prefix, items in [("", events), ("base/", base)]:
            put(prefix + "canvas.json", dict(format=1, width=scene.size[0], height=scene.size[1]))
            z.writestr(
                prefix + "events.jsonl",
                "".join(
                    json.dumps(v, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
                    for v in items
                ),
            )
        put("changes.json", options)
        if plan:
            put("plan.json", plan)
        put(
            "pose.json",
            dict(
                frame=i,
                fps=scene.config["fps"],
                drawing_sha256=score_hash(events),
                base_sha256=score_hash(base),
                changed=len(plan),
            ),
        )
        png = io.BytesIO()
        Image.fromarray(pic).save(png, "PNG")
        z.writestr("still.png", png.getvalue())
    return buf.getvalue()


class Editor:
    def __init__(self, cpu_only=False):
        self.rest = Pond()
        self.engine = take.backend(cpu_only)
        self.preview = lru_cache(maxsize=3)(self._base)
        self.edited = lru_cache(maxsize=3)(lambda s: Pond(options=json.loads(s)))

    def initial(self):
        config = self.rest.config
        return dict(
            count=self.rest.count,
            fps=config["fps"],
            title=config["title"],
            controls=CONTROLS,
            engine=self.engine,
            values={
                group: {key: config[group][key] for key in keys} for group, keys in CONTROLS.items()
            },
            example=json.loads(CHANGE.read_text(encoding="utf8")),
        )

    def _base(self, i):
        events = self.rest.frame(i / self.rest.count)[0]
        score, _, stats = project.compile_score(events, self.rest.size)
        return encode(Image.fromarray(reference(self.rest, score))), stats["strokes"]

    def resolve(self, request):
        i, options = checked(request, self.rest.count)
        scene = (
            self.edited(json.dumps(options, sort_keys=True, allow_nan=False))
            if options
            else self.rest
        )
        return i, options, scene

    def result(self, request, action):
        i, options, scene = self.resolve(request)
        if action == "before":
            return dict(image=self.preview(i)[0])
        if action == "model":
            return sample_model(scene)
        posed = scene.frame(i / scene.count)
        events, poses, places = posed
        raw = self.rest.frame(i / self.rest.count) if scene is not self.rest else posed
        info = dict(
            frame=i,
            rig=outline(scene, i, poses, places, events),
            delta=delta(scene, raw, posed),
            geometry=measures(scene, poses, places),
        )
        if action == "rig":
            return info
        if info["delta"]["changed"] == 0 and action == "paint":
            image, count = self.preview(i)
            return dict(info, image=image, strokes=count)
        score, _, stats = project.compile_score(events, scene.size)
        pic = reference(scene, score)
        if action == "archive":
            return archive(scene, i, raw[0], events, options, pic)
        return dict(info, image=encode(Image.fromarray(pic)), strokes=stats["strokes"])


class Handler(BaseHandler):
    content_security_policy = BaseHandler.content_security_policy + "; media-src blob:"

    def preview_clip(self, request):
        editor = self.server.editor
        i, options, scene = editor.resolve(request)
        if not editor.engine:
            raise ValueError("试播需要 FFmpeg 和 ffprobe")

        def push(obj):
            line = json.dumps(obj, ensure_ascii=False, allow_nan=False)
            self.wfile.write((line + "\n").encode("utf8"))
            self.wfile.flush()

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            take.render(scene, options, i, editor.engine, push)
        except (
            OSError,
            ValueError,
            RuntimeError,
            ArithmeticError,
            subprocess.SubprocessError,
        ) as e:
            push(dict(error=str(e)))

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        name = self.path.split("?")[0]
        if name == "/api/start":
            return self.respond(self.server.editor.initial())
        if name == "/":
            name = "/editor.html"
        if name not in {
            "/editor.html",
            "/editor.css",
            "/editor.js",
            "/review.css",
            "/volume.js",
            "/volume.css",
        }:
            return self.send_error(404)
        content = (WEB / name[1:]).read_bytes()
        self.respond(content, mimetypes.guess_type(name)[0] or "application/octet-stream")

    def do_POST(self):
        if not self.allowed() or self.headers.get("X-Studio") != "1":
            return self.send_error(403)
        if self.path not in {
            "/api/paint",
            "/api/rig",
            "/api/archive",
            "/api/before",
            "/api/model",
            "/api/take",
        }:
            return self.send_error(404)
        action = self.path[5:]
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 16384:
                raise ValueError("指令长度不合适")
            request = json.loads(self.rfile.read(length))
            if action == "take":
                return self.preview_clip(request)
            result = self.server.editor.result(request, action)
            return self.respond(
                result, "application/zip" if action == "archive" else "application/json"
            )
        except (ValueError, KeyError, TypeError, IndexError, RecursionError, ArithmeticError) as e:
            return self.respond(dict(error=str(e)), status=400)
        except (BrokenPipeError, ConnectionResetError):
            return


def make_server(port=0, cpu_only=False):
    editor = Editor(cpu_only)
    server = HTTPServer(("127.0.0.1", port), Handler)
    server.host = f"127.0.0.1:{server.server_port}"
    server.url = "http://" + server.host
    server.editor = editor
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument(
        "--cpu-preview", action="store_true", help="use native CPU brushes for video proofs"
    )
    args = parser.parse_args()
    with make_server(args.port, args.cpu_preview) as server:
        print(server.url, flush=True)
        if not args.no_open:
            webbrowser.open(server.url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
