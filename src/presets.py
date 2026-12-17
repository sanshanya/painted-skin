"""Preset loading and deterministic MyPaint brush-document construction."""

from __future__ import annotations

import colorsys
import copy
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict

from .mixing import validate_tool

ROOT = Path(__file__).resolve().parents[1]
PRESET_DIR = ROOT / "presets"


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def hex_to_hsv(color: str) -> tuple:
    s = color.lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError(f"invalid hex color: {color!r}")
    r, g, b = (int(s[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    return colorsys.rgb_to_hsv(r, g, b)


class PresetStore:
    def __init__(self, preset_dir: Path = PRESET_DIR):
        self.dir = Path(preset_dir)
        self.index = json.loads((self.dir / "index.json").read_text())
        self._docs: Dict[str, dict] = {}
        for name, meta in self.index["presets"].items():
            doc = json.loads((self.dir / f"{name}.json").read_text())
            self._docs[name] = doc
        self._docs_sha = {
            name: hashlib.sha256(
                json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            for name, doc in self._docs.items()
        }
        self._cache: Dict[tuple, dict] = {}

    def names(self):
        return list(self._docs.keys())

    def meta(self, name: str) -> dict:
        return self.index["presets"][name]

    def doc(self, name: str) -> dict:
        return self._docs[name]

    def build_brush(
        self, preset_name: str, event: Dict[str, Any], alpha_lock: bool = False
    ) -> dict:
        if preset_name not in self._docs:
            raise KeyError(f"unknown preset {preset_name!r}")
        validate_tool(event)
        meta = self.index["presets"][preset_name]
        doc = copy.deepcopy(self._docs[preset_name])
        settings = doc["settings"]
        color = event.get("color", "#000000")
        h, s, v = hex_to_hsv(color)
        settings["color_h"]["base_value"] = _clamp(h, 0.0, 1.0)
        settings["color_s"]["base_value"] = _clamp(s, -0.5, 1.5)
        settings["color_v"]["base_value"] = _clamp(v, -0.5, 1.5)

        diameter = float(event.get("diameter_px", meta["diameter_default_px"]))
        if diameter <= 0:
            raise ValueError("diameter_px must be positive")
        # MyPaint's radius is exp(radius_logarithmic); mapping adds log deltas.
        settings["radius_logarithmic"]["base_value"] = _clamp(math.log(diameter / 2.0), -2.0, 6.0)

        opacity = _clamp(meta["opaque"] * float(event.get("opacity", 1.0)), 0.0, 1.0)
        settings["opaque"]["base_value"] = opacity

        flow = _clamp(float(event.get("flow", 1.0)), 0.0, 1.0)
        flow_curve = settings["opaque_multiply"]["inputs"].get("pressure")
        if flow_curve:
            settings["opaque_multiply"]["inputs"]["pressure"] = [
                [float(x), _clamp(float(y) * flow, 0.0, 1.0)] for x, y in flow_curve
            ]
        settings["opaque_multiply"]["base_value"] = 0.0

        if "hardness" in event:
            settings["hardness"] = {"base_value": float(event["hardness"]), "inputs": {}}
        if "dab_angle_deg" in event:
            settings["elliptical_dab_angle"]["base_value"] = _clamp(
                float(event["dab_angle_deg"]), 0.0, 180.0
            )
        else:
            settings["elliptical_dab_angle"]["base_value"] = float(
                meta.get("elliptical_dab_angle_default_deg", 0.0)
            )
        if "aspect_ratio" in event:
            settings["elliptical_dab_ratio"]["base_value"] = _clamp(
                float(event["aspect_ratio"]), 1.0, 10.0
            )
        # An opt-in spacing control for continuous spray. Historical events
        # keep the exact preset value, including its original brush hash.
        if preset_name == "airbrush" and "dabs_per_actual_radius" in event:
            density = float(event["dabs_per_actual_radius"])
            if not math.isfinite(density) or not 1.0 <= density <= 12.0:
                raise ValueError("airbrush density must be between 1 and 12")
            settings["dabs_per_actual_radius"]["base_value"] = density

        settings["lock_alpha"]["base_value"] = (
            1.0 if (alpha_lock or event.get("alpha_lock", False)) else 0.0
        )
        # eraser setting comes from preset; no random or speed mappings exist.
        return doc

    @staticmethod
    def brush_hash(brush_doc: dict) -> str:
        payload = json.dumps(
            brush_doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        return hashlib.sha256(payload).hexdigest()
