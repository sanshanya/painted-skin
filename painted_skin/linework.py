"""Expand authored light, shadow and material guides into ordinary brush profiles.

Neither the source image nor any rendered pixels are available here. Offsets
are measured along the local normal, in canvas pixels, before the curve bends.
"""

import json
import math
from functools import lru_cache

import numpy as np

from src.brush_limits import PAINT
from src.presets import PRESET_DIR


KINDS = ("structure", "light", "shadow", "material")
_COMMON = {"layer", "owner", "stage", "intent"}
_LINE = _COMMON | {
    "op",
    "guide",
    "kind",
    "material",
    "label",
    "profile",
    "passes",
    "style",
    "id",
    "opposite",
}
_PASS = (PAINT - {"control_points"}) | {"profile", "offset_px", "span", "suffix", "intent"}


def _text(value):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError("expected a nonempty linework label")
    return value


def _number(n, low, high):
    if type(n) not in (float, int) or not low <= n <= high:
        raise ValueError(f"linework number must be in [{low}, {high}]")
    return n


def _profile(rows, settings):
    if not isinstance(rows, list) or not 2 <= len(rows) <= 24:
        raise ValueError("line pass needs 2 to 24 pressure controls")
    offset = _number(settings.get("offset_px", 0), -1024, 1024)
    span = settings.get("span", [0, 1])
    if not isinstance(span, list) or len(span) != 2 or span[0] == span[1]:
        raise ValueError("expected two distinct fractions for span")
    start, end = [_number(t, 0, 1) for t in span]
    result = []
    for row in rows:
        if not isinstance(row, list) or len(row) not in (3, 4):
            raise ValueError("expected [fraction, normal_px, pressure, optional ms]")
        t = _number(row[0], 0, 1)
        dy = _number(row[1], -1024, 1024)
        result.append([start + (end - start) * t, dy + offset, *row[2:]])
    return result


def expand(raw, styles):
    """Preserve the order of passes and stable IDs across geometry-only edits."""
    if not isinstance(styles, dict):
        raise ValueError("expected a dictionary of named styles")
    events, lines, used = [], {}, set()
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError("expected brush event object")
        if row.get("op") != "line":
            events.append(row)
            continue
        if row.keys() - _LINE or ("passes" in row) == ("style" in row):
            raise ValueError("a line takes either passes or a named style")
        guide, prefix = _text(row.get("guide")), _text(row.get("id"))
        kind = row.get("kind")
        if kind not in KINDS:
            raise ValueError("expected structure, light, shadow or material")
        desc = dict(kind=kind, label=_text(row.get("label", guide)))
        if "material" in row or kind == "material":
            desc["material"] = _text(row.get("material"))
        if "opposite" in row:
            peer = _text(row["opposite"])
            if peer == guide:
                raise ValueError("two different boundaries required")
            desc.update(peer=peer, primary=guide)
            second = dict(desc, label=desc["label"] + " · 对边", peer=guide)
            if lines.setdefault(peer, second) != second:
                raise ValueError("opposite boundary reused")
        if lines.setdefault(guide, desc) != desc:
            raise ValueError(f"{guide}: inconsistent line description")
        if "style" in row:
            style = _text(row["style"])
            used.add(style)
            passes = styles.get(style)
        else:
            passes = row["passes"]
        if not isinstance(passes, list) or not 1 <= len(passes) <= 16:
            raise ValueError(f"{guide}: expected 1 to 16 brush passes")
        for settings in passes:
            if not isinstance(settings, dict) or settings.keys() - _PASS:
                raise ValueError(f"{guide}: invalid brush pass")
            uid = prefix + "-" + _text(settings.get("suffix"))
            brush = {k: row[k] for k in _COMMON if k in row}
            brush.update({k: v for k, v in settings.items() if k in PAINT or k == "intent"})
            brush.setdefault("preset", "taper")
            profile = _profile(settings.get("profile", row.get("profile")), settings)
            events.append(dict(brush, op="stroke", id=uid, guide=guide, profile=profile))
        if len(events) > 2048:
            raise ValueError("too many expanded sketch events")
    if len(events) > 2048 or used != styles.keys():
        raise ValueError("too many events or unused line styles")
    if any(
        row.get("op") == "stroke"
        and isinstance(row.get("guide"), str)
        and "peer" in lines.get(row["guide"], {})
        for row in raw
    ):
        raise ValueError("a band must have its own pair of guides")
    return events, lines


@lru_cache(maxsize=1)
def _taper_curve():
    settings = json.loads((PRESET_DIR / "taper.json").read_text())["settings"]
    return np.asarray(settings["radius_logarithmic"]["inputs"]["pressure"]).T


def band_profile(first, second, event):
    """Fit a pressure gesture to the projected gap between two directed edges.

    The third profile coordinate scales the nominal gap, not absolute pressure.
    Brush softness and overlap remain visible. No fill or clip path is applied.
    """
    if event.get("preset") != "taper" or any(
        getattr(a.guide, "closed", True) for a in (first, second)
    ):
        raise ValueError("a band needs two open paths and a taper brush")
    diameter = _number(event.get("diameter_px"), 1, 800)
    p, radius_log = _taper_curve()
    rows, along = [], []
    side = None
    for s in sorted(set(np.linspace(0, 1, 33)) | {r[0] for r in event["profile"]}):
        a, basis = first.frame(s)
        b, other = second.frame(s)
        gap = b - a
        widths = [float(gap @ axis[:, 1]) for axis in (basis, other)]
        if side is None:
            side = math.copysign(1, widths[0])
        if any(w * side <= 1e-6 for w in widths):
            raise ValueError("crossed, touching or reversed band edges")
    for s, offset, gain, *time in event["profile"]:
        a, basis = first.frame(s)
        b, other = second.frame(s)
        tangent, normal = basis.T @ (b - a)
        width = abs(normal + (b - a) @ other[:, 1]) * 0.5 * _number(gain, 0.01, 4)
        pressure = float(np.interp(math.log(width / diameter), radius_log, p))
        rows.append([s, float(normal * 0.5 + offset), max(0.001, round(pressure, 5)), *time])
        along.append(float(tangent * 0.5))
    return dict(event, profile=rows, along_px=along)
