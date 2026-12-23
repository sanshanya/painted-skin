"""Local handle editor. Validate imported lines before exposing any handles."""

import json
import mimetypes
import webbrowser
from http.server import HTTPServer
from pathlib import Path
from time import perf_counter
from xml.etree import ElementTree as ET

from PIL import Image

from src.sampling import SpatialCache

from . import guides, project, series, sketch, studio, svg
from .arc import check_correspondence
from .layer_preview import Preview

WEB = Path(__file__).with_name("ui")


def describe(shape):
    if isinstance(shape, svg.Ellipse):
        return dict(
            kind="ellipse", points=[[shape.cx, shape.cy], [shape.rx, shape.ry], [shape.degrees, 0]]
        )
    points = [shape.segments[0][0]]
    degrees = []
    for segment in shape.segments:
        degrees.append(len(segment) - 1)
        points.extend(segment[1:])
    return dict(kind="path", degrees=degrees, closed=shape.closed, points=[list(p) for p in points])


def update(element, spec, points):
    if (
        not isinstance(points, list)
        or len(points) != len(spec["points"])
        or any(
            not isinstance(p, list)
            or len(p) != 2
            or not all(type(n) in (int, float) and -svg.MAX_COORD <= n <= svg.MAX_COORD for n in p)
            for p in points
        )
    ):
        raise ValueError("expected one finite XY pair per handle")
    if points == spec["points"]:
        return
    if spec["kind"] == "ellipse":
        (x, y), (rx, ry), (angle, zero) = points
        if zero != 0 or min(rx, ry) <= 0:
            raise ValueError("invalid ellipse geometry")
        element.attrib.update(
            cx=str(x), cy=str(y), rx=str(rx), ry=str(ry), transform=f"rotate({angle} {x} {y})"
        )
    else:
        parts = ["M", *points[0]]
        cursor = 1
        for degree in spec["degrees"]:
            parts.append({1: "L", 2: "Q", 3: "C"}[degree])
            for pair in points[cursor : cursor + degree]:
                parts.extend(pair)
            cursor += degree
        if spec["closed"]:
            if points[-1] != points[0]:
                raise ValueError("keep the seam of a closed path connected")
            parts.append("Z")
        element.set("d", " ".join(map(str, parts)))


class Editor:
    def __init__(self, file, base=None, links=None):
        if (base is None) != (links is None):
            raise ValueError("an existing painting requires --base and --links")
        with file.open("rb") as f:
            self.source = f.read(svg.MAX_BYTES + 1)
        self.rig = None
        self.lines = {}
        self.title = file.stem
        root = svg.tree(self.source)
        if base is not None:
            self.size, self.events = project.load(base)
            shapes = svg.geometry(root, self.size)
            self.rig = guides.Rig(self.events, shapes, json.loads(links.read_text(encoding="utf8")))
            self.origins = {uid: item[0] for uid, item in self.rig.links.items()}
        else:
            self.size, self.events, self.origins, _, _, self.lines = sketch.unpack(self.source)
            root.remove(root.find(svg.NS + "metadata"))
            shapes = svg.geometry(root, self.size)
        self.geometry = shapes
        self.preview = Preview(self.size)
        self.sampling = SpatialCache()
        self.shapes = {k: describe(g) for k, g in shapes.items()}
        self.points = {k: g["points"] for k, g in self.shapes.items()}

    def read_guides(self, data):
        """Retain the original brush score, shape order, IDs and preview style."""
        shapes = svg.parse(data, self.size)
        check_correspondence(self.geometry, shapes)
        points = {}
        for name, original in self.shapes.items():
            new = describe(shapes[name])
            if original.get("degrees") != new.get("degrees"):
                raise ValueError(f"{name}: keep the same handles in this editor")
            points[name] = new["points"]
        return points

    def edited(self, points):
        if not isinstance(points, dict) or points.keys() != self.points.keys():
            raise ValueError("expected the original guide IDs")
        root = svg.tree(self.source)
        for el in root:
            if el.tag != svg.NS + "metadata":
                k = el.get("id")
                update(el, self.shapes[k], points[k])
        if points == self.points:
            return self.source, self.events, []
        ET.register_namespace("", svg.NS[1:-1])
        ET.register_namespace("ps", "urn:painted-skin:1")
        data = ET.tostring(root, encoding="utf-8") + b"\n"
        if self.rig:
            events, plan = self.rig.transfer(svg.parse(data, self.size))
        else:
            self.read_guides(sketch.geometry_only(data))
            _, events, _ = sketch.decode(data)
            plan = series.patch_between(self.events, events)
        return data, events, plan

    def without(self, points, guide):
        if guide not in self.geometry:
            raise ValueError("unknown guide")
        _, events, _ = self.edited(points)
        with self.sampling.active():
            _, score, _ = studio.materialize(dict(size=self.size, events=events))
        primary = self.lines.get(guide, {}).get("primary", guide)
        kept = [e for e in score if self.origins.get(e["id"]) != primary]
        return dict(picture=studio.encode(Image.fromarray(self.preview.render(kept))))

    def frame(self, points):
        start = perf_counter()
        data, events, plan = self.edited(points)
        with self.sampling.active():
            _, score, _ = studio.materialize(dict(size=self.size, events=events))
        picture = studio.encode(Image.fromarray(self.preview.render(score)))
        strokes = [e for e in events if e["op"] == "stroke"]
        detail = [
            dict(
                id=e["id"],
                guide=self.origins[e["id"]],
                tool=e["preset"],
                layer=e["layer"],
                color=e.get("color"),
                width=e["diameter_px"],
                edge=e.get("edge_profile"),
                opacity=e.get("opacity", 1),
                index=i,
                intent=e.get("intent", ""),
                points=e["control_points"],
            )
            for i, e in enumerate(strokes, 1)
            if e["id"] in self.origins
        ]
        return dict(
            picture=picture,
            layers=self.preview.stats,
            source=data.decode("utf-8-sig"),
            guides=(data if self.rig else sketch.geometry_only(data)).decode("utf-8-sig"),
            plan=plan,
            strokes=len(strokes),
            detail=detail,
            ms=round((perf_counter() - start) * 1000),
        )

    def initial(self):
        return dict(
            title=self.title,
            size=self.size,
            standalone=self.rig is None,
            lines=self.lines,
            shapes=self.shapes,
            frame=self.frame(self.points),
        )


class Handler(studio.Handler):
    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        path = self.path.split("?")[0]
        if path == "/start":
            return self.respond(self.server.draft)
        file = {
            "/": "curves.html",
            "/curves.js": "curves.js",
            "/curves.css": "curves.css",
            "/Saira.ttf": "Saira.ttf",
        }.get(path)
        if not file:
            return self.send_error(404)
        return self.respond((WEB / file).read_bytes(), mimetypes.guess_type(file)[0] or "font/ttf")

    def do_POST(self):
        if not self.allowed() or self.headers.get("X-Studio") != "1":
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= svg.MAX_BYTES:
                raise ValueError("invalid editor message size")
            body = self.rfile.read(length)
            editor = self.server.editor
            if self.path == "/guides":
                return self.respond(editor.read_guides(body))
            pts = json.loads(body)
            if self.path == "/without":
                return self.respond(editor.without(pts["points"], pts["guide"]))
            if self.path == "/render":
                return self.respond(editor.frame(pts))
            if self.path == "/archive":
                source, events, _ = editor.edited(pts)
                return self.respond(
                    studio.archive(
                        dict(size=editor.size, events=events),
                        drawing=source if editor.lines else None,
                    ),
                    "application/zip",
                )
            return self.send_error(404)
        except (
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            OverflowError,
            RecursionError,
            RuntimeError,
            OSError,
        ) as exc:
            return self.respond(dict(error=str(exc)), status=400)


def serve(file, base=None, links=None, port=8767, open_browser=True):
    with HTTPServer(("127.0.0.1", port), Handler) as server:
        server.editor = Editor(file, base, links)
        server.draft = server.editor.initial()
        server.host = f"127.0.0.1:{server.server_port}"
        server.url = "http://" + server.host
        print("Painted Skin / curves  " + server.url, flush=True)
        if open_browser:
            webbrowser.open(server.url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
