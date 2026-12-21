"""Deterministic control-point interpolation and execution-sample freezing.

A stroke event stores sparse, independently editable control points
``[x, y, pressure, t_ms]`` (t relative to stroke start).  Execution samples
``[x, y, pressure, t_ms]`` are frozen separately.  Replay uses the frozen
samples; changing controls requires regenerating samples and hashes.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import Any, Dict, List, Sequence, Tuple

DEFAULT_SAMPLE_STEP = {
    "pencil": 1.6,
    "taper": 1.9,
    "flat": 3.6,
    "airbrush": 4.5,
    "eraser": 2.8,
}

DEFAULT_SPEED_PX_S = {
    "pencil": 150.0,
    "taper": 190.0,
    "flat": 260.0,
    "airbrush": 300.0,
    "eraser": 160.0,
}

MIN_STROKE_MS = 60
DEFAULT_LIFT_MS = 220
DEFAULT_CONTROL_MS = 45
DEFAULT_SWITCH_MS = 300


def _as_point(p: Any) -> List[float]:
    if isinstance(p, dict):
        return [
            float(p["x"]),
            float(p["y"]),
            float(p.get("pressure", 1.0)),
            float(p.get("t_ms", p.get("t", 0.0))),
        ]
    if len(p) == 2:
        return [float(p[0]), float(p[1]), 1.0, 0.0]
    if len(p) == 3:
        return [float(p[0]), float(p[1]), float(p[2]), 0.0]
    if len(p) == 4:
        return [float(p[0]), float(p[1]), float(p[2]), float(p[3])]
    raise ValueError(f"control point must have 2-4 values, got {p!r}")


def normalize_control_points(
    raw: Sequence[Any], preset: str = "taper", speed_px_s: float | None = None
) -> List[List[float]]:
    """Return control points as [x, y, pressure, t_ms], filling times by arc length."""
    pts = [_as_point(p) for p in raw]
    if len(pts) < 2:
        raise ValueError("a stroke needs at least two control points")
    if speed_px_s is None:
        speed_px_s = DEFAULT_SPEED_PX_S.get(preset, 170.0)
    has_explicit_t = any(p[3] > 0 for p in pts[1:])
    if not has_explicit_t:
        cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        for p, c in zip(pts, cum):
            p[3] = float(c) / speed_px_s * 1000.0
    else:
        # fill missing explicit times by arc-length interpolation
        cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        known = [i for i, p in enumerate(pts) if i == 0 or p[3] > 0]
        for i, p in enumerate(pts):
            if i == 0 or p[3] > 0:
                continue
            prev = max(k for k in known if k < i)
            nxt = min((k for k in known if k > i), default=None)
            if nxt is None:
                p[3] = pts[prev][3] + (cum[i] - cum[prev]) / max(speed_px_s, 1.0) * 1000.0
            else:
                span_l = max(cum[nxt] - cum[prev], 1e-6)
                span_t = max(pts[nxt][3] - pts[prev][3], 1.0)
                p[3] = pts[prev][3] + (cum[i] - cum[prev]) / span_l * span_t
    # enforce strictly increasing time
    for i in range(1, len(pts)):
        if pts[i][3] <= pts[i - 1][3]:
            pts[i][3] = pts[i - 1][3] + 1.0
    for p in pts:
        p[2] = max(0.001, min(1.0, p[2]))
    return pts


def _catmull_rom(p0, p1, p2, p3, u: float) -> float:
    """Uniform Catmull-Rom on one scalar coordinate."""
    u2 = u * u
    u3 = u2 * u
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * u
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u3
    )


def _dense_curve(
    control: Sequence[Sequence[float]], substeps: int = 24
) -> List[Tuple[float, float, float]]:
    """Dense polyline (x, y, pressure) through controls."""
    n = len(control)
    if n == 2:
        out = []
        for k in range(substeps + 1):
            u = k / substeps
            out.append(
                (
                    control[0][0] + (control[1][0] - control[0][0]) * u,
                    control[0][1] + (control[1][1] - control[0][1]) * u,
                    control[0][2] + (control[1][2] - control[0][2]) * u,
                )
            )
        return out
    dense: List[Tuple[float, float, float]] = []
    # Endpoint tangents are clamped by duplicating the end controls.
    for seg in range(n - 1):
        p0 = control[max(0, seg - 1)]
        p1 = control[seg]
        p2 = control[seg + 1]
        p3 = control[min(n - 1, seg + 2)]
        for k in range(substeps):
            if seg > 0 and k == 0:
                continue  # avoid duplicate joint
            u = k / substeps
            x = _catmull_rom(p0[0], p1[0], p2[0], p3[0], u)
            y = _catmull_rom(p0[1], p1[1], p2[1], p3[1], u)
            pr = _catmull_rom(p0[2], p1[2], p2[2], p3[2], u)
            dense.append((x, y, max(0.001, min(1.0, pr))))
    dense.append((control[-1][0], control[-1][1], control[-1][2]))
    return dense


def _sample_dense(dense, spacing: float) -> List[Tuple[float, float, float, float]]:
    """Sample dense polyline at ~spacing px. Returns (x,y,pressure,arc_fraction)."""
    cum = [0.0]
    for a, b in zip(dense, dense[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = cum[-1]
    if total <= 1e-9:
        return [(*dense[0], 0.0)]
    n_steps = max(1, int(math.ceil(total / spacing)))
    # Use equal arc positions; keep both exact endpoints for predictable anchors.
    targets = [total * i / n_steps for i in range(n_steps + 1)]
    out = []
    j = 0
    for t in targets:
        while j < len(cum) - 2 and cum[j + 1] < t:
            j += 1
        c0, c1 = cum[j], cum[j + 1]
        w = 0.0 if c1 == c0 else (t - c0) / (c1 - c0)
        a, b = dense[j], dense[j + 1]
        out.append(
            (
                a[0] + (b[0] - a[0]) * w,
                a[1] + (b[1] - a[1]) * w,
                a[2] + (b[2] - a[2]) * w,
                t / total,
            )
        )
    return out


def quantize_controls(controls):
    """Serialize normalized controls without interpolating the entire stroke."""
    return [[round(x, 3), round(y, 3), round(p, 4), int(round(t))] for x, y, p, t in controls]


@lru_cache(maxsize=1)
def _spatial_samples(xyp, spacing):
    """Pacing can change time repeatedly without altering the geometry.
    Cache only immutable coordinates. Validate controls and retime every call.
    """
    return tuple(
        (round(x, 3), round(y, 3), round(max(0.001, min(1.0, p)), 4), fraction)
        for x, y, p, fraction in _sample_dense(_dense_curve(xyp), spacing)
    )


_session_cache = ContextVar("spatial_samples", default=None)


class SpatialCache:
    """Bounded, opt-in memoization of the immutable geometry of a stroke.

    Each editor owns its cache. No input files or archived dense samples are
    accepted here. A timing change still runs interpolation and all audits.
    """

    def __init__(self, limit=250000):
        self._entries = OrderedDict()
        self._limit = limit
        self._cost = 0

    @contextmanager
    def active(self):
        token = _session_cache.set(self)
        try:
            yield
        finally:
            _session_cache.reset(token)

    def sample(self, xyp, spacing):
        key = xyp, spacing
        if key in self._entries:
            self._entries.move_to_end(key)
            return self._entries[key]
        result = _spatial_samples(xyp, spacing)
        cost = len(xyp) + len(result)
        if cost <= self._limit:
            while self._cost + cost > self._limit:
                (old, _), points = self._entries.popitem(last=False)
                self._cost -= len(old) + len(points)
            self._entries[key] = result
            self._cost += cost
        return result


def freeze_samples(
    control_points: Sequence[Any],
    preset: str = "taper",
    sample_step_px: float | None = None,
    speed_px_s: float | None = None,
) -> Dict[str, Any]:
    """Generate frozen execution samples from sparse control points.

    Returns {"control_points": ..., "samples": ..., "sample_step_px": ..., "fit_rule": ...}.
    Times are relative to stroke start in integer milliseconds, strictly increasing.
    """
    if sample_step_px is None:
        sample_step_px = DEFAULT_SAMPLE_STEP.get(preset, 2.5)
    controls = normalize_control_points(control_points, preset=preset, speed_px_s=speed_px_s)
    # Cumulative arc fraction -> time via piecewise linear map through controls.
    c_cum = [0.0]
    for a, b in zip(controls, controls[1:]):
        c_cum.append(c_cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    c_total = c_cum[-1] if c_cum[-1] > 0 else 1.0
    c_frac = [c / c_total for c in c_cum]
    c_t = [p[3] for p in controls]

    # Build arc-fraction -> time lookup from dense samples.
    cache = _session_cache.get()
    sample = _spatial_samples if cache is None else cache.sample
    samples_dense = sample(tuple((x, y, p) for x, y, p, _ in controls), float(sample_step_px))
    samples: List[List[float]] = []
    last_t = -1
    j = 0
    for x, y, pr, frac in samples_dense:
        # interpolate control time at this arc fraction
        if frac <= c_frac[0]:
            tt = c_t[0]
        elif frac >= c_frac[-1]:
            tt = c_t[-1]
        else:
            while j < len(c_frac) - 2 and c_frac[j + 1] < frac:
                j += 1
            w = (frac - c_frac[j]) / max(c_frac[j + 1] - c_frac[j], 1e-9)
            tt = c_t[j] + (c_t[j + 1] - c_t[j]) * w
        ti = int(round(tt))
        if ti <= last_t:
            ti = last_t + 1
        last_t = ti
        samples.append([x, y, pr, ti])
    # Ensure a minimum duration so short dabs remain visible/executable.
    if samples[-1][3] < MIN_STROKE_MS:
        # spread extra time proportionally to arc progress
        total_t = max(samples[-1][3], 1)
        for s in samples:
            s[3] = MIN_STROKE_MS if s is samples[-1] else int(round(s[3] / total_t * MIN_STROKE_MS))
        for i in range(1, len(samples)):
            if samples[i][3] <= samples[i - 1][3]:
                samples[i][3] = samples[i - 1][3] + 1
        samples[-1][3] = max(samples[-1][3], MIN_STROKE_MS)
    return {
        "control_points": quantize_controls(controls),
        "samples": samples,
        "sample_step_px": float(sample_step_px),
        "fit_rule": "centripetal-ish uniform Catmull-Rom (endpoint-clamped), arc-length resampling, pressure Catmull-Rom clamped [0.001,1], piecewise-linear time vs arc fraction",
    }


def samples_to_controls(
    samples: Sequence[Sequence[float]], max_points: int = 999
) -> List[List[float]]:
    """Fallback: treat existing samples as controls (used only by diagnostics)."""
    return [[float(s[0]), float(s[1]), float(s[2]), float(s[3])] for s in samples[:max_points]]


def path_length(samples: Sequence[Sequence[float]]) -> float:
    total = 0.0
    for a, b in zip(samples, samples[1:]):
        total += math.hypot(b[0] - a[0], b[1] - a[1])
    return total


def sharp_turns(samples: Sequence[Sequence[float]], angle_deg: float = 45.0) -> int:
    count = 0
    threshold = math.radians(angle_deg)
    for a, b, c in zip(samples, samples[1:], samples[2:]):
        v1 = (b[0] - a[0], b[1] - a[1])
        v2 = (c[0] - b[0], c[1] - b[1])
        n1 = math.hypot(*v1)
        n2 = math.hypot(*v2)
        if n1 < 1e-9 or n2 < 1e-9:
            continue
        cosang = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
        if math.acos(cosang) > threshold:
            count += 1
    return count


def pressure_jumps(samples: Sequence[Sequence[float]]) -> Dict[str, float]:
    if len(samples) < 2:
        return {"max_delta": 0.0, "max_rate_per_100ms": 0.0}
    max_d = 0.0
    max_rate = 0.0
    for a, b in zip(samples, samples[1:]):
        dp = abs(b[2] - a[2])
        dt = max(b[3] - a[3], 1.0)
        max_d = max(max_d, dp)
        max_rate = max(max_rate, dp / dt * 100.0)
    return {"max_delta": round(max_d, 4), "max_rate_per_100ms": round(max_rate, 4)}


def estimate_duration_ms(events: Sequence[dict]) -> float:
    """Fixed timing model: sample time + per-stroke lift + per-control planning + switches.

    T = sum(stroke sample duration) + 220ms*N + 45ms*K + 300ms*S
    This is an action-feasibility estimate, not measured human painting time.
    """
    strokes = [e for e in events if e.get("op", "stroke") == "stroke"]
    total = sum(float(e["samples"][-1][3]) for e in strokes if e.get("samples"))
    total += DEFAULT_LIFT_MS * len(strokes)
    total += DEFAULT_CONTROL_MS * sum(len(e.get("control_points", [])) for e in strokes)
    total += DEFAULT_SWITCH_MS * count_switches(events)
    return round(total, 1)


def count_switches(events: Sequence[dict]) -> int:
    prev = None
    switches = 0
    for e in events:
        if e.get("op", "stroke") != "stroke":
            continue
        key = (e.get("layer"), e.get("color"), e.get("preset"))
        if prev is not None and key != prev:
            switches += 1
        prev = key
    return switches
