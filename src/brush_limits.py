"""Validate sparse pressure gestures before replaying on a blank canvas."""

import hashlib
import json
import math
import re
from collections import Counter, defaultdict

from .mixing import MIX_FIELDS, MIX_TOOLS, validate_tool
from .presets import PRESET_DIR
from .sampling import freeze_samples, path_length, pressure_jumps, sharp_turns

INDEX_SHA = "8c05fcc2c76e5a86a49615b57654db58fdc73a243153489673d781df966cf96f"
TOOLS = {"pencil", "taper", "flat", "airbrush", "eraser"}
COMMON = {"id", "layer", "op", "t0_ms"}
INFO = {"seq", "stage", "group", "parent_version", "intent", "tags", "fit_rule", "guide_id"}
PAINT = MIX_FIELDS | {
    "edge_profile",
    "hardness",
    "preset",
    "color",
    "control_points",
    "sample_step_px",
    "diameter_px",
    "opacity",
    "flow",
    "dabs_per_actual_radius",
    "aspect_ratio",
    "dab_angle_deg",
}
LAYER = {
    "opacity",
    "visible",
    "alpha_lock",
    "clip_to_below",
    "blend_mode",
    "role",
    "mask_layer",
    "name",
}
FIELDS = {"stroke": PAINT, "layer.create": LAYER, "layer.update": LAYER}


def verify_presets(folder=PRESET_DIR):
    index = (folder / "index.json").read_bytes()
    if hashlib.sha256(index).hexdigest() != INDEX_SHA:
        raise ValueError("unexpected brush index")
    docs = json.loads(index)["presets"]
    for name in sorted(TOOLS):
        if (
            hashlib.sha256((folder / (name + ".json")).read_bytes()).hexdigest()
            != docs[name]["sha256"]
        ):
            raise ValueError("unexpected brush preset " + name)


def require(ok, uid, reason):
    if not ok:
        raise ValueError(f"{uid}: {reason}")


def number(x, low, high):
    return type(x) in (float, int) and low <= x <= high


def rebuild(e, size=None):
    """One tool along a continuous pressure path. Only pigment brushes take colour."""
    width, height = size or (65535, 65535)
    uid = e["id"]
    tool = e.get("preset")
    require(tool in TOOLS or tool in MIX_TOOLS, uid, "unknown brush")
    validate_tool(e)
    if tool not in MIX_TOOLS:
        require(
            isinstance(e.get("color"), str) and re.fullmatch("#[0-9a-fA-F]{6}", e["color"]),
            uid,
            "expected a single RGB colour",
        )
    for field, low, high in [
        ("diameter_px", 1, 800),
        ("flow", 0, 1),
        ("opacity", 0, 1),
        ("sample_step_px", 0.5, 12),
    ]:
        if tool in MIX_TOOLS and field in ("flow", "opacity"):
            continue
        require(number(e.get(field), low, high), uid, field)
    for field, low, high in [
        ("dab_angle_deg", 0, 180),
        ("aspect_ratio", 1, 10),
        ("dabs_per_actual_radius", 1, 12),
    ]:
        if field in e:
            require(number(e[field], low, high), uid, field)
    require("dabs_per_actual_radius" not in e or tool == "airbrush", uid, "spray spacing")
    p = e.get("control_points")
    require(isinstance(p, list) and 2 <= len(p) <= 24, uid, "split complex path")
    for point in p:
        require(isinstance(point, list) and len(point) == 4, uid, "expected x, y, pressure, ms")
        x, y, pressure, t = point
        require(
            number(x, -1024, width + 1024)
            and number(y, -1024, height + 1024)
            and number(pressure, 0.001, 1)
            and number(t, 0, 120000),
            uid,
            "control bounds",
        )
    require(p[0][3] == 0, uid, "start time")
    for a, b in zip(p, p[1:]):
        length = math.dist(a[:2], b[:2])
        dt = b[3] - a[3]
        require(dt > 0 and length <= 1.5 * dt, uid, "discontinuous travel")
        require(length <= 24 or max(a[2], b[2]) >= 0.08, uid, "lift before travelling")
    require(path_length(p) >= 2 * (len(p) - 1) or len(p) <= 3, uid, "dense path")
    s = freeze_samples(p, tool, e["sample_step_px"])["samples"]
    require(len(s) >= 2, uid, "empty gesture")
    require(sharp_turns(s, 60) <= 4, uid, "split repeated reversals")
    require(
        all(math.dist(a[:2], b[:2]) <= 2 * (b[3] - a[3]) for a, b in zip(s, s[1:])),
        uid,
        "sample speed",
    )
    return s


def audit(events, compact=False, size=None, *, keep_samples=False):
    """Return a whitelisted minimal score and a diagnostic summary.

    In compact mode dense samples and annotations are forbidden. In archive
    mode inspect frozen samples but never forward them to the restricted brush.
    """
    verify_presets()
    score, layers, seen = [], set(), set()
    counts, dots, rows = Counter(), defaultdict(set), defaultdict(set)
    translated = defaultdict(list)
    turns, short, pressure, drift = [], [], [], []
    lengths, sizes, gap_speeds = [], [], []
    end, previous = 0, None
    for event in events:
        uid, op, layer = (event.get(k) for k in ("id", "op", "layer"))
        require(
            all(isinstance(v, str) and 0 < len(v) <= 100 for v in (uid, op, layer)),
            uid,
            "identifier",
        )
        require(uid not in seen and op in FIELDS, uid, "duplicate id or unsupported operation")
        seen.add(uid)
        allowed = COMMON | FIELDS[op]
        ignored = set() if compact else INFO | ({"samples"} if op == "stroke" else set())
        require(not set(event) - allowed - ignored, uid, "unknown event fields")
        e = {k: v for k, v in event.items() if k in allowed}
        require(number(e.get("t0_ms"), end, 1e12), uid, "overlapping actions")
        end = e["t0_ms"]
        if op == "layer.create":
            require(layer not in layers, uid, "duplicate layer")
            layers.add(layer)
        require(layer in layers, uid, "unknown layer")
        if op != "stroke":
            require(
                e.get("role", "paint") == "paint"
                and e.get("mask_layer") is None
                and e.get("blend_mode", "normal") == "normal"
                and number(e.get("opacity", 1), 0, 1)
                and all(
                    type(e[k]) is bool for k in ("visible", "alpha_lock", "clip_to_below") if k in e
                )
                and isinstance(e.get("name", ""), str),
                uid,
                "layer settings",
            )
            score.append(e)
            continue
        s = rebuild(e, size)
        if not compact:
            raw = event.get("samples")
            require(isinstance(raw, list) and len(raw) == len(s), uid, "sample count mismatch")
            if raw != s:
                # Some original times were interpolated before rounding the controls.
                require(
                    all(
                        isinstance(a, list)
                        and len(a) == 4
                        and a[:3] == b[:3]
                        and type(a[3]) is int
                        and abs(a[3] - b[3]) <= 1
                        for a, b in zip(raw, s)
                    )
                    and raw[0][3] == 0
                    and raw[-1][3] == s[-1][3]
                    and all(a[3] < b[3] for a, b in zip(raw, raw[1:])),
                    uid,
                    "sample mismatch",
                )
                drift.append(uid)
        if previous:
            gap = end - previous[2]
            require(gap > 0, uid, "missing pen lift")
            gap_speeds.append(1000 * math.dist(previous[:2], s[0][:2]) / gap)
        end += s[-1][3]
        previous = (*s[-1][:2], end)
        counts[e["preset"]] += 1
        length = path_length(s)
        lengths.append(length)
        p = e["control_points"]
        sizes.append(len(p))
        if s[-1][3] < 100:
            short.append(uid)
        if pressure_jumps(s)["max_rate_per_100ms"] > 2:
            pressure.append(uid)
        if sharp_turns(s, 60):
            turns.append(uid)
        x, y = s[0][:2]
        if length < 5 and e["diameter_px"] <= 5:
            for dx in (0, 16):
                for dy in (0, 16):
                    cell = dots[dx, dy, (x + dx) // 32, (y + dy) // 32]
                    cell.add(uid)
                    require(len(cell) < 16, uid, "dense micro-dab cluster")
        # Catch narrow horizontal or vertical line scans, across layers and in either direction.
        for a, b in ((0, 1), (1, 0)):
            if (
                length >= 8
                and e["diameter_px"] <= 4
                and max(q[b] for q in p) - min(q[b] for q in p) < 0.5
            ):
                for offset in (0, 16):
                    cell = rows[a, offset, (p[0][b] + offset) // 32]
                    cell.add(round(p[0][b], 1))
                    require(len(cell) < 16, uid, "dense parallel scans")
        if keep_samples:
            # Only the reconstruction is returned, never the caller's samples.
            e["samples"] = s
        # Count translated paths only once at a given origin (e.g. guide + ink).
        key = tuple((round(a - x, 3), round(b - y, 3)) for a, b, *_ in p)
        translated[key].append((uid, x, y, e["preset"]))
        score.append(e)
    require(lengths, "score", "empty drawing")
    repeats = []
    shifts = defaultdict(set)
    for key, group in translated.items():
        if len({(x, y) for _, x, y, _ in group}) < 2:
            continue
        a, b = key[-1]
        deviation = max(abs(u * b - v * a) for u, v in key) / max(math.hypot(a, b), 0.001)
        require(
            len(key) < 5 or (math.hypot(a, b) > 0 and deviation < 0.1),
            group[-1][0],
            "translated complex gesture",
        )
        # Several different simple gestures copied by the same offset can
        # amount to stamping an entire motif, even across different layers.
        origins = sorted({(x, y) for _, x, y, _ in group})
        for i, (x, y) in enumerate(origins):
            for u, v in origins[i + 1 :]:
                shapes = shifts[round(u - x, 3), round(v - y, 3)]
                shapes.add(key)
                require(len(shapes) < 3, group[-1][0], "translated multi-stroke motif")
        repeats.append([g[0] for g in group])
    return score, dict(
        strokes=len(lengths),
        presets=dict(counts),
        controls=sum(sizes),
        max_controls=max(sizes),
        shortest_px=round(min(lengths), 3),
        under_10px=sum(v < 10 for v in lengths),
        under_100ms=short,
        rapid_pressure=pressure,
        sharp_turns=turns,
        rounded_ms=drift,
        max_lift_speed_px_s=round(max(gap_speeds, default=0), 2),
        translated_groups=repeats,
        timeline_ms=end,
    )
