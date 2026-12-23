"""Colourless, layer-local strokes. Travel, not replay speed, controls deposition."""

from math import ceil, exp, hypot, isfinite

MIX_TOOLS = {"blur", "smudge"}
MIX_FIELDS = {"strength", "blur_radius_px", "drag_px"}


def validate_tool(event):
    preset = event.get("preset")

    def check(key, a, b):
        n = event.get(key)
        if type(n) not in (int, float) or not isfinite(n) or not a <= n <= b:
            raise ValueError(f"{key} outside [{a}, {b}]")

    if "hardness" in event:
        check("hardness", 0, 1)
    if "edge_profile" in event:
        profile = event["edge_profile"]
        if preset not in ("pencil", "flat", "taper", "airbrush") or not isinstance(profile, list) or not 2 <= len(profile) <= 12:
            raise ValueError("edge_profile needs 2 to 12 knots on a pigment brush")
        previous = -1
        for row in profile:
            if (not isinstance(row, list) or len(row) != 3
                    or not all(type(n) in (int, float) and 0 <= n <= 1 for n in row)
                    or row[0] <= previous):
                raise ValueError("expected increasing [fraction, hardness, opacity multiplier]")
            previous = row[0]
        if profile[0][0] != 0 or profile[-1][0] != 1:
            raise ValueError("edge_profile must span the whole stroke")
    if preset not in MIX_TOOLS:
        if MIX_FIELDS.intersection(event):
            raise ValueError("mixing parameters on pigment brush")
        return
    check("diameter_px", 2, 200)
    check("strength", 0, 1)
    radius = event["diameter_px"] / 2
    if preset == "blur":
        check("blur_radius_px", 0.35, min(radius, 16))
        extra = {"drag_px"}
    else:
        check("drag_px", 1, min(radius, 16))
        extra = {"blur_radius_px"}
    if (
        extra
        | {"color", "opacity", "flow", "aspect_ratio", "dab_angle_deg", "dabs_per_actual_radius"}
    ).intersection(event):
        raise ValueError("unexpected setting on colourless brush")


class MixingStroke:
    def __init__(self, event):
        validate_tool(event)
        self.radius = event["diameter_px"] / 2
        self.hardness = event.get("hardness", 0.15)
        self.strength = event["strength"]
        self.sigma = event.get("blur_radius_px", 0.0)
        self.drag = event.get("drag_px", 0.0)
        self.last = None

    def sample(self, adapter, layer, x, y, p):
        if not all(map(isfinite, (x, y, p))) or not 0 <= p <= 1:
            raise ValueError("invalid mix sample")
        previous, self.last = self.last, (x, y, p)
        if previous is None:
            return
        u, v, q = previous
        dx, dy = x - u, y - v
        length = hypot(dx, dy)
        if not length:
            return
        if length > 128:
            raise ValueError("lift the mixing brush before a discontinuous move")
        steps = ceil(length / max(0.5, self.radius * 0.24))
        for i in range(steps):
            f = (i + 0.5) / steps
            amount = 1 - exp(
                -3 * self.strength * (q + (p - q) * f) * length / (steps * self.radius)
            )
            adapter.mix_dab(
                layer.surface,
                u + dx * f,
                v + dy * f,
                self.radius,
                amount,
                self.hardness,
                self.sigma,
                self.drag * dx / length,
                self.drag * dy / length,
                layer.alpha_lock,
            )
        layer.invalidate()
