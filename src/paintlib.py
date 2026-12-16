"""Authoring helpers for the hand-painted Phase 1 study.

Everything here produces ordinary stroke events (or layer property events):
a polygon fill is expanded into multiple legal flat-brush strokes in the
event log; there is no fill/vector-trace op in the engine and no reference
pixel is read.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .engine import Canvas, write_events_jsonl
from .sampling import freeze_samples

Point = Sequence[float]


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def _mul(a, s):
    return (a[0] * s, a[1] * s)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _norm(v):
    n = math.hypot(v[0], v[1])
    return (v[0] / n, v[1] / n) if n > 1e-12 else (1.0, 0.0)


def _angle_deg(v) -> float:
    return math.degrees(math.atan2(v[1], v[0]))


def _ellipse_poly(cx, cy, rx, ry, n=24, rot_deg=0.0):
    r = math.radians(rot_deg)
    cr, sr = math.cos(r), math.sin(r)
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
    return pts


def _smooth_poly(points: Sequence[Point], samples_per_seg: int = 8) -> List[Tuple[float, float]]:
    """Closed Catmull-Rom smoothing for hand-authored silhouettes."""
    n = len(points)
    if n < 3:
        return [(float(p[0]), float(p[1])) for p in points]
    out = []
    for i in range(n):
        p0 = points[(i - 1) % n]
        p1 = points[i]
        p2 = points[(i + 1) % n]
        p3 = points[(i + 2) % n]
        for k in range(samples_per_seg):
            u = k / samples_per_seg
            u2, u3 = u * u, u * u * u
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * u + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * u2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * u3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * u + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * u2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * u3)
            out.append((x, y))
    return out


def scanline_intervals(poly: Sequence[Point], theta_deg: float, spacing: float):
    """Intersect a family of parallel lines with a polygon.

    Returns list of (offset, t_start, t_end) in the (u, n) basis where
    u = (cosθ, sinθ) is the stroke direction and n = (-sinθ, cosθ).
    """
    th = math.radians(theta_deg)
    u = (math.cos(th), math.sin(th))
    nvec = (-math.sin(th), math.cos(th))
    ns = [_dot(p, nvec) for p in poly]
    nmin, nmax = min(ns), max(ns)
    if nmax - nmin < 1e-6:
        return []
    count = max(1, int(math.ceil((nmax - nmin) / max(spacing, 1e-3))))
    # center the scan family
    span = nmax - nmin
    step = span / count
    offsets = [nmin + step * (i + 0.5) for i in range(count)]
    result = []
    m = len(poly)
    for off in offsets:
        ts = []
        for i in range(m):
            a = poly[i]
            b = poly[(i + 1) % m]
            da = _dot(a, nvec) - off
            db = _dot(b, nvec) - off
            if abs(da) < 1e-9 and abs(db) < 1e-9:
                continue
            if (da <= 0 < db) or (db <= 0 < da):
                lam = da / (da - db)
                p = (a[0] + (b[0] - a[0]) * lam, a[1] + (b[1] - a[1]) * lam)
                ts.append(_dot(p, u))
            elif abs(da) < 1e-9:
                ts.append(_dot(a, u))
        ts.sort()
        # pair consecutive intersections; handle duplicates from vertices
        dedup = []
        for t in ts:
            if not dedup or abs(t - dedup[-1]) > 1e-5:
                dedup.append(t)
        for j in range(0, len(dedup) - 1, 2):
            t0, t1 = dedup[j], dedup[j + 1]
            if t1 - t0 > 0.75:
                p0 = (u[0] * t0 + nvec[0] * off, u[1] * t0 + nvec[1] * off)
                p1 = (u[0] * t1 + nvec[0] * off, u[1] * t1 + nvec[1] * off)
                result.append((off, p0, p1))
    return result


class Painter:
    def __init__(self, version: str = "B0", parent_version: str = "blank",
                 width: int = 647, height: int = 1410, origin: Tuple[float, float] = (1080.0, 120.0),
                 seed: int = 20261216):
        self.version = version
        self.parent_version = parent_version
        self.width = width
        self.height = height
        self.origin = (float(origin[0]), float(origin[1]))
        self.events: List[dict] = []
        self.cursor_ms: float = 0.0
        self.seq = 0
        self.stroke_count = 0
        self.aux_count = 0
        self.chapters: List[dict] = []
        self._chapter_start = 0.0
        self._chapter = "0 准备"
        self._group = "setup"
        self._stage = "0 环境"
        self.seed = seed

    # -- coordinate helpers ------------------------------------------------
    def _abs_points(self, points: Sequence[Point], local: bool) -> List[Tuple[float, float, float]]:
        out = []
        for p in points:
            x, y = float(p[0]), float(p[1])
            pr = float(p[2]) if len(p) > 2 else 1.0
            out.append((x + (self.origin[0] if local else 0.0),
                        y + (self.origin[1] if local else 0.0), pr))
        return out

    def _next_id(self, prefix: str) -> str:
        self.seq += 1
        return f"{prefix}{self.seq:04d}"

    # -- timeline ----------------------------------------------------------
    def begin_chapter(self, title: str, hold_before_ms: float = 0.0, stage: str = "", group: str = ""):
        if self.chapters:
            self.chapters[-1]["end_ms"] = self.cursor_ms
        if hold_before_ms > 0:
            self.cursor_ms += hold_before_ms
        self._chapter = title
        self._chapter_start = self.cursor_ms
        self.chapters.append({"index": len(self.chapters) + 1, "title": title, "start_ms": self.cursor_ms,
                              "end_ms": None, "stage": stage or title, "group": group})
        if stage:
            self._stage = stage
        if group:
            self._group = group

    def end_chapter(self):
        if self.chapters:
            self.chapters[-1]["end_ms"] = self.cursor_ms

    def hold(self, ms: float):
        self.cursor_ms += float(ms)

    # -- layer ops ---------------------------------------------------------
    def layer_create(self, layer: str, name: Optional[str] = None, opacity: float = 1.0,
                     blend_mode: str = "normal", visible: bool = True,
                     clip_to_below: bool = False, alpha_lock: bool = False, role: str = "paint",
                     mask_layer: Optional[str] = None):
        ev = {"id": self._next_id("L"), "seq": len(self.events) + 1, "parent_version": self.parent_version,
              "stage": self._stage, "group": "layer", "op": "layer.create", "layer": layer,
              "name": name or layer, "opacity": float(opacity), "blend_mode": blend_mode,
              "visible": bool(visible), "clip_to_below": bool(clip_to_below),
              "alpha_lock": bool(alpha_lock), "role": role, "mask_layer": mask_layer,
              "t0_ms": round(self.cursor_ms, 1)}
        self.events.append(ev)
        self.aux_count += 1

    def layer_update(self, layer: str, **props):
        ev = {"id": self._next_id("L"), "seq": len(self.events) + 1, "parent_version": self.parent_version,
              "stage": self._stage, "group": "layer", "op": "layer.update", "layer": layer,
              "t0_ms": round(self.cursor_ms, 1)}
        ev.update(props)
        self.events.append(ev)
        self.aux_count += 1

    # -- stroke ------------------------------------------------------------
    def stroke(self, layer: str, preset: str, color: str, diameter: float,
               points: Sequence[Point], *, local: bool = True, opacity: float = 1.0, flow: float = 1.0,
               intent: str = "", group: Optional[str] = None, stage: Optional[str] = None,
               angle_deg: Optional[float] = None, sample_step_px: Optional[float] = None,
               speed_px_s: Optional[float] = None, post_gap_ms: float = 110.0, flow_curve=None,
               radius_curve=None, tags: Optional[Sequence[str]] = None) -> dict:
        """Create one continuous stroke event. `points` are [x,y,pressure(,t_ms)]."""
        pts = [list(p) for p in points]
        if len(pts) < 2:
            raise ValueError("stroke needs >= 2 control points")
        # add origin to XY; times are relative and stay relative
        abs_pts = []
        for p in pts:
            x = float(p[0]) + (self.origin[0] if local else 0.0)
            y = float(p[1]) + (self.origin[1] if local else 0.0)
            abs_pts.append([x, y] + [float(v) for v in p[2:]])
        if sample_step_px is None:
            step_map = {"pencil": 1.8, "taper": 1.9, "flat": 4.0, "airbrush": 6.0, "eraser": 2.8}
            sample_step_px = step_map.get(preset, 2.5)
        frozen = freeze_samples(abs_pts, preset=preset, sample_step_px=sample_step_px, speed_px_s=speed_px_s)
        ev = {
            "id": self._next_id("s"), "seq": len(self.events) + 1,
            "parent_version": self.parent_version,
            "stage": stage or self._stage, "group": group or self._group,
            "op": "stroke", "layer": layer, "preset": preset, "color": color,
            "diameter_px": float(diameter), "opacity": float(opacity), "flow": float(flow),
            "t0_ms": round(self.cursor_ms, 1), "intent": intent,
            **frozen,
        }
        if angle_deg is not None:
            ev["dab_angle_deg"] = float(angle_deg)
        if tags:
            ev["tags"] = list(tags)
        if flow_curve is not None:
            ev["flow_curve_override"] = flow_curve
        self.events.append(ev)
        self.stroke_count += 1
        self.cursor_ms += float(ev["samples"][-1][3]) + post_gap_ms
        return ev

    # -- polygon fill via legal flat-brush strokes -------------------------
    def fill_polygon(self, layer: str, color: str, poly: Sequence[Point], *, diameter: float = 100.0,
                     angle_deg: Optional[float] = None, spacing_ratio: float = 0.22,
                     opacity: float = 1.0, flow: float = 1.0, pressure: float = 0.95,
                     intent: str = "铺面", group: Optional[str] = None, stage: Optional[str] = None,
                     local: bool = True, smooth: bool = False, smooth_samples: int = 6,
                     post_gap_ms: float = 55.0, tags: Optional[Sequence[str]] = None,
                     preset: str = "flat", speed_px_s: float = 780.0,
                     inset_ratio: Optional[float] = None) -> List[dict]:
        """Cover a hand-authored polygon with parallel flat-brush strokes.

        The stroke direction is `angle_deg`; the flat brush's major axis is
        set perpendicular to it so its band width is ≈ `diameter`.
        """
        pts = [(float(p[0]), float(p[1])) for p in poly]
        if smooth:
            pts = _smooth_poly(pts, smooth_samples)
        if angle_deg is None:
            # principal axis by covariance
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            sxx = sum((p[0] - cx) ** 2 for p in pts)
            syy = sum((p[1] - cy) ** 2 for p in pts)
            sxy = sum((p[0] - cx) * (p[1] - cy) for p in pts)
            angle_deg = 0.5 * math.atan2(2 * sxy, sxx - syy) * 180 / math.pi
        # For a flat brush, dabs are largest perpendicular to motion when
        # elliptical_dab_angle ≈ direction + 90.  We pass the brush angle
        # explicitly, while scanning along `angle_deg`.
        spacing = diameter * spacing_ratio
        th = math.radians(angle_deg)
        u = (math.cos(th), math.sin(th))
        nvec = (-math.sin(th), math.cos(th))
        # A round (taper) dab at pressure ~0.92 renders ≈1.35× its nominal diameter.
        # Inset the scanline family by half that rendered band so the *union* of
        # strokes follows the hand-authored polygon instead of inflating it.
        band = diameter * (1.35 if preset == "taper" else 1.0)
        if inset_ratio is None:
            inset = band * 0.5 if preset == "taper" else 0.0
        else:
            inset = band * inset_ratio
        intervals = scanline_intervals(pts, angle_deg, spacing)
        evs = []
        nproj = [p[0] * nvec[0] + p[1] * nvec[1] for p in pts]
        nlo, nhi = min(nproj) + inset, max(nproj) - inset
        for i, (off, p0, p1) in enumerate(intervals):
            if off < nlo - 1e-6 or off > nhi + 1e-6:
                continue
            # trim rounded-cap overhang at both ends
            t0 = p0[0] * u[0] + p0[1] * u[1] + inset
            t1 = p1[0] * u[0] + p1[1] * u[1] - inset
            if t1 - t0 < 1.0:
                continue
            ext = min(diameter * 0.03, 2.0)
            a = (u[0] * (t0 - ext) + nvec[0] * off, u[1] * (t0 - ext) + nvec[1] * off)
            b = (u[0] * (t1 + ext) + nvec[0] * off, u[1] * (t1 + ext) + nvec[1] * off)
            # tiny pressure variation per scanline makes joins less mechanical
            pr = max(0.05, min(1.0, pressure * (0.97 + 0.03 * math.sin(i * 1.7 + 0.3))))
            ev = self.stroke(layer, preset, color, diameter,
                             [[a[0], a[1], pr], [b[0], b[1], pr]], local=local, opacity=opacity,
                             flow=flow, intent=intent, group=group, stage=stage,
                             angle_deg=(angle_deg + 90.0) % 180.0, post_gap_ms=post_gap_ms,
                             sample_step_px=max(3.0, diameter * 0.11), speed_px_s=speed_px_s, tags=tags)
            evs.append(ev)
        return evs

    def ribbon(self, layer: str, color: str, path: Sequence[Point], width: float, *,
               preset: str = "flat", opacity: float = 1.0, flow: float = 1.0,
               intent: str = "带状铺面", group: Optional[str] = None, stage: Optional[str] = None,
               local: bool = True, post_gap_ms: float = 110.0, angle_override: Optional[float] = None,
               sample_step_px: Optional[float] = None, tags: Optional[Sequence[str]] = None) -> dict:
        """One broad stroke following a hand-authored centerline (e.g. a finger)."""
        # brush angle perpendicular to mean path direction so band width ≈ width
        if angle_override is None:
            p0, p1 = path[0], path[-1]
            ang = _angle_deg((p1[0] - p0[0], p1[1] - p0[1]))
            angle_override = ang + 90.0
        return self.stroke(layer, preset, color, width, path, local=local, opacity=opacity, flow=flow,
                           intent=intent, group=group, stage=stage, angle_deg=angle_override % 180.0,
                           sample_step_px=sample_step_px or max(3.0, width * 0.10),
                           post_gap_ms=post_gap_ms, tags=tags)

    # -- persistence / rendering ------------------------------------------
    def dump(self, run_dir: Path, notes: str = "", extra_meta: Optional[dict] = None) -> dict:
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        write_events_jsonl(run_dir / "events.jsonl", self.events)
        meta = {
            "version": self.version,
            "parent_version": self.parent_version,
            "candidate_id": self.version,
            "stage": "M1 局部教学实验",
            "preset_group": "hand_painted",
            "canvas": {"width": self.width, "height": self.height},
            "viewport_xywh": [int(self.origin[0]), int(self.origin[1]), self.width, self.height],
            "seed": self.seed,
            "stroke_count": self.stroke_count,
            "aux_count": self.aux_count,
            "chapters": self.chapters,
            "notes": notes,
        }
        if extra_meta:
            meta.update(extra_meta)
        (run_dir / "run.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
        return meta

    def render(self, run_dir: Path, background: Optional[str] = None, notes: str = "", extra_meta: Optional[dict] = None) -> Path:
        self.dump(run_dir, notes=notes, extra_meta=extra_meta)
        from .engine import read_events_jsonl, replay_events
        rgba = replay_events(self.width, self.height, self.origin, read_events_jsonl(Path(run_dir) / "events.jsonl"),
                             background=background)
        from PIL import Image
        Image.fromarray(rgba, mode="RGBA").save(Path(run_dir) / "final.png")
        return Path(run_dir) / "final.png"


def centerline_polygon(points: Sequence[Sequence[float]], widths: Sequence[float], samples_per_seg: int = 10,
                       cap_segments: int = 5) -> List[Tuple[float, float]]:
    """Turn a hand-authored centreline + widths into a closed, round-capped silhouette.

    `points` are (x, y), `widths` the full brush width at each control point.
    The result is a polygon suitable for `Painter.fill_polygon` (which expands
    it into ordinary brush strokes); no reference pixels are involved.
    """
    pts = [(float(p[0]), float(p[1])) for p in points]
    ws = [float(w) for w in widths]
    n = len(pts)
    if n == 2:
        # linearly subdivided 2-point path
        ctrl = []
        for k in range(samples_per_seg + 1):
            u = k / samples_per_seg
            ctrl.append((pts[0][0] * (1 - u) + pts[1][0] * u,
                         pts[0][1] * (1 - u) + pts[1][1] * u,
                         ws[0] * (1 - u) + ws[1] * u))
    else:
        ctrl = []
        for i in range(n - 1):
            p0 = pts[max(i - 1, 0)]
            p1 = pts[i]
            p2 = pts[i + 1]
            p3 = pts[min(i + 2, n - 1)]
            w1, w2 = ws[i], ws[i + 1]
            for k in range(samples_per_seg):
                u = k / samples_per_seg
                u2, u3 = u * u, u * u * u
                x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * u + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * u2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * u3)
                y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * u + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * u2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * u3)
                ctrl.append((x, y, w1 * (1 - u) + w2 * u))
        ctrl.append((pts[-1][0], pts[-1][1], ws[-1]))
    # tangents & normals
    m = len(ctrl)
    left, right = [], []
    for i in range(m):
        a = ctrl[max(i - 1, 0)]
        b = ctrl[min(i + 1, m - 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / ln, tx / ln
        hw = ctrl[i][2] * 0.5
        left.append((ctrl[i][0] + nx * hw, ctrl[i][1] + ny * hw))
        right.append((ctrl[i][0] - nx * hw, ctrl[i][1] - ny * hw))
    # start cap (semicircle around ctrl[0], from right[0] to left[0])
    cap0 = []
    cx, cy = ctrl[0][0], ctrl[0][1]
    r0 = ctrl[0][2] * 0.5
    a0 = math.atan2(right[0][1] - cy, right[0][0] - cx)
    # choose the sweep that goes through the backward tangent
    tx, ty = ctrl[1][0] - cx, ctrl[1][1] - cy
    back = math.atan2(-ty, -tx)
    # sweep from a0 to a0+pi in the direction that passes near `back`
    for direction in (1, -1):
        mid = a0 + direction * (math.pi / 2)
        d = abs((mid - back + math.pi) % (2 * math.pi) - math.pi)
        if d < math.pi / 2:
            sweep = direction
            break
    else:
        sweep = 1
    for k in range(1, cap_segments):
        ang = a0 + sweep * (math.pi * k / cap_segments)
        cap0.append((cx + r0 * math.cos(ang), cy + r0 * math.sin(ang)))
    # end cap
    cap1 = []
    cx, cy = ctrl[-1][0], ctrl[-1][1]
    r1 = ctrl[-1][2] * 0.5
    a1 = math.atan2(left[-1][1] - cy, left[-1][0] - cx)
    fwd = math.atan2(cy - ctrl[-2][1], cx - ctrl[-2][0])
    for direction in (1, -1):
        mid = a1 + direction * (math.pi / 2)
        d = abs((mid - fwd + math.pi) % (2 * math.pi) - math.pi)
        if d < math.pi / 2:
            sweep = direction
            break
    else:
        sweep = 1
    for k in range(1, cap_segments):
        ang = a1 + sweep * (math.pi * k / cap_segments)
        cap1.append((cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)))
    return left + cap1 + list(reversed(right)) + list(reversed(cap0))
