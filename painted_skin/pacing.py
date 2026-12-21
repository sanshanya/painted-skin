import math

from src.brush_limits import rebuild
from src.sampling import pressure_jumps


def pace(score, size=None):
    """Conservative playback design, not estimates of individual human limits."""
    previous = None
    cursor = 0
    for original in score:
        e = dict(original)
        cursor = max(cursor, e["t0_ms"])
        if e["op"] != "stroke":
            yield dict(e, t0_ms=cursor)
            cursor += 300
            continue
        s = rebuild(e, size)
        controls = e["control_points"]
        if previous:
            last, finish, tool = previous
            travel = math.ceil(math.dist(last[:2], controls[0][:2]) / 2)
            switches = sum(a != b for a, b in zip(tool, settings(e)))
            cursor = max(cursor, finish + 110 + travel + 300 * switches)
        e["t0_ms"] = cursor
        for _ in range(8):
            rate = pressure_jumps(s)["max_rate_per_100ms"]
            scale = max(120 / s[-1][3], rate / 1.8)
            if scale <= 1:
                break
            e["control_points"] = [
                [x, y, p, math.ceil(t * scale * 1.05)] for x, y, p, t in e["control_points"]
            ]
            s = rebuild(e, size)
        if s[-1][3] < 120 or pressure_jumps(s)["max_rate_per_100ms"] > 2:
            raise ValueError("cannot pace " + e["id"])
        cursor += s[-1][3]
        previous = (s[-1], cursor, settings(e))
        yield e


def settings(e):
    return e["layer"], e["preset"], e.get("color"), e["diameter_px"]
