#!/usr/bin/env python3
"""Build the five frozen MyPaint-compatible presets for Phase 1.

The upstream `modelling.myb` is used only as a complete schema template
(every setting/input gets reset below).  All response curves are authored
for this project; they are starting points and are validated on the
calibration sheet.

Run:  python3 scripts/make_presets.py
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRESETS = ROOT / "presets"
BASE = PRESETS / "_upstream_brushsettings.json"


def mapping(*pairs):
    return [[float(x), float(y)] for x, y in pairs]


# ---------------------------------------------------------------------------
# Preset recipes.  `opaque` is whole-stroke opacity before event opacity.
# `flow_curve` is the pressure -> per-dab opacity-multiply curve (0..1).
# `radius_curve` is the pressure -> log-radius delta curve.
# ---------------------------------------------------------------------------
RECIPES = {
    "pencil": {
        "label_zh": "铅笔",
        "label_en": "Pencil",
        "role": "动势、指节定位、轻试探线",
        "diameter_default_px": 3.2,
        "opaque": 0.86,
        "hardness": 0.90,
        "elliptical_dab_ratio": 1.0,
        "elliptical_dab_angle_default_deg": 0.0,
        "dabs_per_actual_radius": 5.0,
        "anti_aliasing": 1.0,
        "direction_filter": 1.0,
        "flow_curve": mapping((0.0, 0.02), (0.18, 0.26), (0.50, 0.68), (1.0, 1.0)),
        "radius_curve": mapping((0.0, -0.14), (0.5, 0.0), (1.0, 0.12)),
        "response_note": "压力主要调透明度与印迹流量；半径仅轻微变化，硬边小直径。",
    },
    "taper": {
        "label_zh": "尖锋圆笔",
        "label_en": "Tapered round",
        "role": "手指轮廓、腕线、衣边、发丝与收尖",
        "diameter_default_px": 10.0,
        "opaque": 0.98,
        "hardness": 0.90,
        "elliptical_dab_ratio": 1.0,
        "elliptical_dab_angle_default_deg": 0.0,
        "dabs_per_actual_radius": 5.0,
        "anti_aliasing": 0.9,
        "direction_filter": 1.0,
        "flow_curve": mapping((0.0, 0.04), (0.18, 0.50), (0.55, 0.92), (1.0, 1.0)),
        "radius_curve": mapping((0.0, -2.0), (0.12, -1.35), (0.30, -0.65), (0.55, -0.10), (0.80, 0.20), (1.0, 0.38)),
        "response_note": "压力显著调半径；低压自然收尖，高压饱满，适合长弧与收笔。",
    },
    "flat": {
        "label_zh": "不透明扁笔",
        "label_en": "Opaque flat",
        "role": "手背/前臂明暗面、袖口褶面与大面积铺色",
        "diameter_default_px": 46.0,
        "opaque": 1.0,
        "hardness": 0.90,
        "elliptical_dab_ratio": 3.4,
        "elliptical_dab_angle_default_deg": 90.0,
        "dabs_per_actual_radius": 3.4,
        "anti_aliasing": 0.8,
        "direction_filter": 1.0,
        "flow_curve": mapping((0.0, 0.10), (0.22, 0.55), (0.60, 0.92), (1.0, 1.0)),
        "radius_curve": mapping((0.0, -0.45), (0.35, -0.12), (0.70, 0.06), (1.0, 0.16)),
        "response_note": "椭圆笔尖、方向可锁定、覆盖稳定；轻压收窄，中高压保持宽扁笔触。",
    },
    "airbrush": {
        "label_zh": "柔边喷笔",
        "label_en": "Soft airbrush",
        "role": "暗场渐变、冷反光、空气光与柔化过渡",
        "diameter_default_px": 150.0,
        "opaque": 0.62,
        "hardness": 0.10,
        "elliptical_dab_ratio": 1.0,
        "elliptical_dab_angle_default_deg": 0.0,
        "dabs_per_actual_radius": 1.6,
        "anti_aliasing": 0.25,
        "direction_filter": 0.0,
        "flow_curve": mapping((0.0, 0.08), (0.30, 0.38), (0.70, 0.78), (1.0, 1.0)),
        "radius_curve": mapping((0.0, -0.22), (0.5, 0.0), (1.0, 0.14)),
        "response_note": "低流量、柔和衰减、可重复叠色；单次很淡，靠叠层建立渐变。",
    },
    "eraser": {
        "label_zh": "橡皮",
        "label_en": "Eraser",
        "role": "指缝负形、亮边与袖口修整",
        "diameter_default_px": 24.0,
        "opaque": 1.0,
        "hardness": 0.82,
        "elliptical_dab_ratio": 1.0,
        "elliptical_dab_angle_default_deg": 0.0,
        "dabs_per_actual_radius": 5.0,
        "anti_aliasing": 0.9,
        "direction_filter": 1.0,
        "flow_curve": mapping((0.0, 0.05), (0.25, 0.55), (0.70, 0.94), (1.0, 1.0)),
        "radius_curve": mapping((0.0, -0.28), (0.5, 0.0), (1.0, 0.16)),
        "response_note": "同一轨迹协议，削减目标图层 alpha；低压轻擦，中高压切出干净负形。",
        "eraser": 1.0,
    },
}

# Settings that must stay deterministic/off in Phase 1.
DETERMINISTIC_OFF = [
    "change_color_h", "change_color_hsl_s", "change_color_hsv_s", "change_color_l", "change_color_v",
    "smudge", "smudge_bucket", "smudge_transparency", "colorize", "posterize",
    "offset_by_random", "offset_by_speed", "tracking_noise", "radius_by_random",
    "speed1_gamma", "speed2_gamma", "stroke_threshold", "restore_color",
    "pressure_gain_log", "custom_input", "custom_input_slowness", "slow_tracking",
    "slow_tracking_per_dab", "snap_to_pixel", "paint_mode",
]


def build_preset(name: str, recipe: dict, template: dict) -> dict:
    # Build a complete MyPaint brush document from the upstream settings schema.
    settings = {}
    for item in template["settings"]:
        settings[item["internal_name"]] = {
            "base_value": float(item["default"]),
            "inputs": {},
        }
    brush = {
        "version": 3,
        "group": "逐笔绘画教学系统 · Phase 1 frozen presets",
        "comment": (
            f"{name} | {recipe['label_zh']} | {recipe['response_note']} "
            "Deterministic: no random scatter, no smudge, no speed mapping."
        ),
        "settings": settings,
    }
    for key in DETERMINISTIC_OFF:
        if key in settings:
            # Keep upstream default for paint_mode; force the others to zero.
            if key != "paint_mode":
                settings[key]["base_value"] = 0.0
    # Explicit deterministic settings.
    settings["opaque"]["base_value"] = 1.0  # builder injects preset.opaque * event.opacity
    settings["opaque_multiply"]["base_value"] = 0.0
    settings["opaque_multiply"]["inputs"]["pressure"] = mapping(*recipe["flow_curve"])
    settings["radius_logarithmic"]["base_value"] = 1.0  # builder injects log(diameter/2)
    settings["radius_logarithmic"]["inputs"]["pressure"] = mapping(*recipe["radius_curve"])
    settings["hardness"]["base_value"] = recipe["hardness"]
    settings["anti_aliasing"]["base_value"] = recipe["anti_aliasing"]
    settings["elliptical_dab_ratio"]["base_value"] = recipe["elliptical_dab_ratio"]
    settings["elliptical_dab_angle"]["base_value"] = recipe["elliptical_dab_angle_default_deg"]
    settings["dabs_per_actual_radius"]["base_value"] = recipe["dabs_per_actual_radius"]
    settings["dabs_per_basic_radius"]["base_value"] = 0.0
    settings["dabs_per_second"]["base_value"] = 0.0
    settings["direction_filter"]["base_value"] = recipe["direction_filter"]
    settings["eraser"]["base_value"] = float(recipe.get("eraser", 0.0))
    settings["lock_alpha"]["base_value"] = 0.0
    settings["paint_mode"]["base_value"] = 1.0
    settings["opaque_linearize"]["base_value"] = 0.9
    settings["speed1_slowness"]["base_value"] = 0.04
    settings["speed2_slowness"]["base_value"] = 0.8
    return brush


def main():
    template = json.loads(BASE.read_text())
    index = {
        "schema": "draw_heart/presets-index/v1",
        "group": "hand_painted",
        "backend": "libmypaint 1.6.1_1",
        "note": "Starting presets frozen for Phase 1; calibration results in calibration/calibration_report.json.",
        "presets": {},
    }
    for name, recipe in RECIPES.items():
        brush = build_preset(name, recipe, template)
        path = PRESETS / f"{name}.json"
        text = json.dumps(brush, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        path.write_text(text)
        sha = hashlib.sha256(text.encode()).hexdigest()
        meta = {k: v for k, v in recipe.items() if k not in ("flow_curve", "radius_curve")}
        meta.update({
            "file": f"presets/{name}.json",
            "sha256": sha,
            "flow_curve": recipe["flow_curve"],
            "radius_curve": recipe["radius_curve"],
        })
        index["presets"][name] = meta
    index_text = json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    (PRESETS / "index.json").write_text(index_text)
    print(f"Wrote {len(RECIPES)} presets to {PRESETS}")
    for name, meta in index["presets"].items():
        print(f"  {name:9s} {meta['sha256'][:16]}…  {meta['label_zh']}")


if __name__ == "__main__":
    main()
