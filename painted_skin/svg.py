"""Read a small, non-rendering SVG geometry profile.

One SVG unit is one project pixel. Only geometry and stable IDs enter the
painter. Never pass the source XML to a browser, image decoder or brush.
"""

import math
import re
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "{http://www.w3.org/2000/svg}"
NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
TOKEN = re.compile(rf"({NUMBER})|([a-zA-Z])|([ \t\r\n]+)|(,)")
PREVIEW = {"fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin"}
MAX_BYTES = 256 * 1024
MAX_COORD = 262144
MAX_SEGMENTS = 1024


@dataclass(frozen=True)
class Ellipse:
    cx: float
    cy: float
    rx: float
    ry: float
    degrees: float = 0.0
    closed = True

    @property
    def angle(self):
        return math.radians(self.degrees)


@dataclass(frozen=True)
class Curve:
    # Each segment holds the initial point, optional handles and final point.
    segments: tuple
    closed: bool


def number(value):
    if not isinstance(value, str) or not re.fullmatch(NUMBER, value.strip()):
        raise ValueError(f"expected a unitless SVG number, got {value!r}")
    n = float(value)
    if not math.isfinite(n) or abs(n) > MAX_COORD:
        raise ValueError("SVG number out of bounds")
    return n


def _tokens(data, commands=False):
    # A comma is allowed only between two numbers. Do not skip junk between
    # matches or let the remainder of a malformed path disappear silently.
    i, previous = 0, None
    while i < len(data):
        match = TOKEN.match(data, i)
        if match is None:
            raise ValueError(f"bad SVG token at position {i}")
        i = match.end()
        n, cmd, space, comma = match.groups()
        if space:
            continue
        if comma:
            if previous != "number":
                raise ValueError("unexpected comma")
            previous = "comma"
        elif cmd:
            if not commands or previous == "comma":
                raise ValueError("unexpected SVG command")
            previous = "command"
            yield cmd
        else:
            previous = "number"
            yield number(n)
    if previous == "comma":
        raise ValueError("trailing comma")


def _numbers(data, count):
    values = list(_tokens(data))
    if len(values) != count:
        raise ValueError(f"expected {count} numbers")
    return values


def path(data):
    """Decode one directed contour. Repeated arguments and relative commands work."""
    tokens = list(_tokens(data, commands=True))
    if not tokens or tokens[0] not in ("m", "M"):
        raise ValueError("a path must begin with M")
    arity = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "Q": 4, "S": 4, "T": 2}
    i, cmd, start, last = 0, None, None, None
    here, segments, closed = (0.0, 0.0), [], False
    while i < len(tokens):
        if isinstance(tokens[i], str):
            cmd = tokens[i]
            i += 1
        op = cmd.upper()
        if op == "Z":
            if i != len(tokens) or not segments:
                raise ValueError("Z must end one contour")
            if here != start:
                segments.append((here, start))
            closed = True
            break
        if op not in arity:
            raise ValueError(f"unsupported SVG path command {cmd}")
        n = arity[op]
        values = tokens[i : i + n]
        i += n
        if len(values) != n or not all(isinstance(v, float) for v in values):
            raise ValueError(f"missing arguments to {cmd}")
        x, y = here
        dx, dy = here if cmd.islower() else (0, 0)
        if op == "H":
            pts = [(dx + values[0], y)]
        elif op == "V":
            pts = [(x, dy + values[0])]
        else:
            pts = [(dx + a, dy + b) for a, b in zip(values[::2], values[1::2])]
        if op in ("S", "T"):
            prev = segments[-1][-2] if last in (("C", "S") if op == "S" else ("Q", "T")) else here
            pts.insert(0, (2 * x - prev[0], 2 * y - prev[1]))
        if any(abs(v) > MAX_COORD for p in pts for v in p):
            raise ValueError("SVG control outside geometry bounds")
        if op == "M":
            if start is not None:
                raise ValueError("give each subpath its own ID")
            start = pts[0]
            cmd = "l" if cmd == "m" else "L"
        else:
            if all(p == here for p in pts):
                raise ValueError("zero-length SVG segment")
            segments.append((here, *pts))
            if len(segments) > MAX_SEGMENTS:
                raise ValueError("too many SVG segments")
        here, last = pts[-1], op
    if not segments:
        raise ValueError("empty SVG path")
    return Curve(tuple(segments), closed)


def _attrs(element, allowed, required):
    attrs = element.attrib
    if set(attrs) - (allowed | PREVIEW) or required - attrs.keys():
        raise ValueError(f"unsupported or missing attributes on {element.tag}")
    if element.text and element.text.strip() or element.tail and element.tail.strip():
        raise ValueError("SVG guides may not contain text")
    for key in ("fill", "stroke"):
        if key in attrs and not re.fullmatch(
            r"none|#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?", attrs[key]
        ):
            raise ValueError("only literal preview swatches are supported")
    if "stroke-width" in attrs and number(attrs["stroke-width"]) < 0:
        raise ValueError("negative preview stroke width")
    if attrs.get("stroke-linecap", "butt") not in ("butt", "round", "square"):
        raise ValueError("unsupported linecap")
    if attrs.get("stroke-linejoin", "miter") not in ("miter", "round", "bevel"):
        raise ValueError("unsupported linejoin")
    return attrs


def _ellipse(element):
    fields = {"id", "cx", "cy", "rx", "ry"}
    a = _attrs(element, fields | {"transform"}, fields)
    x, y, rx, ry = [number(a[k]) for k in ("cx", "cy", "rx", "ry")]
    if min(rx, ry) <= 0:
        raise ValueError("ellipse radii must be positive")
    angle = 0.0
    if "transform" in a:
        m = re.fullmatch(r"\s*rotate\s*\(([^()]*)\)\s*", a["transform"])
        if not m:
            raise ValueError("only rotate(angle cx cy) is supported")
        angle, px, py = _numbers(m[1], 3)
        if (px, py) != (x, y):
            raise ValueError("rotate around the ellipse centre")
    return Ellipse(x, y, rx, ry, angle)


def tree(data):
    """Decode bounded UTF-8 XML without external declarations or instructions."""
    if isinstance(data, str):
        data = data.encode("utf8")
    if len(data) > MAX_BYTES:
        raise ValueError("SVG guide exceeds 256 KiB")
    text = data.decode("utf-8-sig")
    text = re.sub(
        r"""^<\?xml\s+version=["']1\.0["'](?:\s+encoding=["'](?i:utf-8)["'])?\s*\?>""", "", text
    )
    if any(token in text for token in ("<!", "<?", "\x00")):
        raise ValueError("SVG declarations, comments and processing instructions are disabled")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"invalid SVG: {exc}") from exc
    if root.tag != NS + "svg":
        raise ValueError("expected SVG namespace")
    return root


def geometry(root, size):
    a = _attrs(root, {"viewBox", "width", "height"}, {"viewBox"})
    if _numbers(a["viewBox"], 4) != [0, 0, *size]:
        raise ValueError("viewBox must match the project at 1:1 with origin 0 0")
    for name, dim in zip(("width", "height"), size):
        if name in a and number(a[name]) != dim:
            raise ValueError("SVG width and height must match viewBox")
    if not 1 <= len(root) <= 128:
        raise ValueError("expected 1 to 128 guides")
    guides, count = {}, 0
    for element in root:
        uid = element.get("id", "")
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9.-]{0,95}", uid) or uid in guides:
            raise ValueError(f"invalid or duplicate guide ID {uid!r}")
        if len(element):
            raise ValueError("nested SVG guides are not supported")
        if element.tag == NS + "ellipse":
            shape = _ellipse(element)
            count += 1
        elif element.tag == NS + "path":
            fields = {"id", "d"}
            shape = path(_attrs(element, fields, fields)["d"])
            count += len(shape.segments)
        else:
            raise ValueError(f"unsupported SVG element {element.tag}")
        if count > MAX_SEGMENTS:
            raise ValueError("too many SVG segments")
        guides[uid] = shape
    return guides


def parse(data, size):
    """Return ID -> Ellipse or Curve for a project of known dimensions."""
    return geometry(tree(data), size)


def read(file, size):
    with Path(file).open("rb") as f:
        return parse(f.read(MAX_BYTES + 1), size)
