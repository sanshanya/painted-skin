#!/usr/bin/env python3
"""M0 acceptance tests: adapter, presets, sampling, layers, cold replay."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.adapter import PaintAdapter  # noqa: E402
from src.engine import Canvas, read_events_jsonl, replay_events, write_events_jsonl  # noqa: E402
from src.presets import PresetStore  # noqa: E402
from src.sampling import freeze_samples  # noqa: E402


def flat_event(layer="ink", color="#ff0000", diameter=50, pts=None, **kw):
    ev = {"id": "t", "op": "stroke", "layer": layer, "preset": "flat", "color": color,
          "diameter_px": diameter, "opacity": 1.0}
    ev.update(freeze_samples(pts or [[60, 60, 1.0], [140, 60, 1.0]], "flat"))
    ev.update(kw)
    return ev


class TestPresets(unittest.TestCase):
    def test_five_presets_and_hashes(self):
        store = PresetStore()
        self.assertEqual(set(store.names()), {"pencil", "taper", "flat", "airbrush", "eraser"})
        self.assertEqual(len(store.names()), 5)
        for name in store.names():
            doc = store.doc(name)
            self.assertEqual(doc["version"], 3)
            self.assertIn("settings", doc)
            for key in ("color_h", "color_s", "color_v", "radius_logarithmic", "opaque", "hardness", "dabs_per_actual_radius"):
                self.assertIn(key, doc["settings"])
            self.assertTrue(len(store.meta(name)["sha256"]) == 64)

    def test_brush_doc_colors_and_determinism(self):
        store = PresetStore()
        ev = {"color": "#d8a8b8", "diameter_px": 80, "opacity": 0.5, "flow": 0.7, "dab_angle_deg": 33}
        a = store.build_brush("flat", ev)
        b = store.build_brush("flat", ev)
        self.assertEqual(PresetStore.brush_hash(a), PresetStore.brush_hash(b))
        s = a["settings"]
        self.assertAlmostEqual(s["color_h"]["base_value"], 340 / 360, places=5)
        self.assertAlmostEqual(s["color_s"]["base_value"], (216 - 168) / 216, places=5)
        self.assertAlmostEqual(s["color_v"]["base_value"], 216 / 255, places=5)
        self.assertAlmostEqual(s["radius_logarithmic"]["base_value"], np.log(40.0), places=6)
        self.assertAlmostEqual(s["opaque"]["base_value"], 0.5, places=6)
        self.assertAlmostEqual(s["elliptical_dab_angle"]["base_value"], 33.0, places=6)


class TestSampling(unittest.TestCase):
    def test_freeze_deterministic_and_monotone(self):
        pts = [[0, 0, 0.2], [100, 30, 0.8], [200, 0, 0.4]]
        a = freeze_samples(pts, "taper", sample_step_px=3.0)
        b = freeze_samples(pts, "taper", sample_step_px=3.0)
        self.assertEqual(a, b)
        ts = [s[3] for s in a["samples"]]
        self.assertTrue(all(t2 > t1 for t1, t2 in zip(ts, ts[1:])))
        self.assertTrue(all(0.0 < s[2] <= 1.0 for s in a["samples"]))
        self.assertAlmostEqual(a["samples"][0][0], 0.0, places=4)
        self.assertAlmostEqual(a["samples"][0][1], 0.0, places=4)
        self.assertAlmostEqual(a["samples"][-1][0], 200.0, places=4)
        self.assertAlmostEqual(a["samples"][-1][1], 0.0, places=4)
        self.assertGreater(len(a["samples"]), 20)
        self.assertEqual(len(a["control_points"]), 3)

    def test_time_and_pressure_clamping(self):
        pts = [[10, 10, -0.4, 0], [50, 20, 1.8, 300], [90, 5, 0.5, 500]]
        a = freeze_samples(pts, "pencil", sample_step_px=4.0)
        self.assertTrue(all(0.001 <= s[2] <= 1.0 for s in a["samples"]))
        self.assertAlmostEqual(a["samples"][-1][3], 500.0, delta=0.5)

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            freeze_samples([[0, 0, 1.0]], "flat")
        with self.assertRaises(ValueError):
            freeze_samples([], "flat")


class TestAdapterAndCanvas(unittest.TestCase):
    def test_each_preset_draws_transparent_to_ink(self):
        for preset, color, dia, p in [
            ("pencil", "#f5e0e2", 4, 0.9), ("taper", "#f7eceb", 12, 0.8),
            ("flat", "#d8a8b8", 50, 1.0), ("airbrush", "#44d5ff", 90, 1.0),
        ]:
            with Canvas(220, 120) as c:
                c.create_layer("ink")
                ev = {"id": "s1", "op": "stroke", "layer": "ink", "preset": preset, "color": color,
                      "diameter_px": dia, "opacity": 1.0}
                ev.update(freeze_samples([[40, 60, p], [180, 60, p]], preset))
                c.draw_stroke(ev)
                out = c.export_layer("ink")
                self.assertEqual(out.shape, (120, 220, 4))
                self.assertGreater(int(out[:, :, 3].max()), 0, preset)
                if preset == "flat":
                    px = out[60, 110].astype(int)
                    self.assertLessEqual(abs(px[0] - 216), 2)
                    self.assertLessEqual(abs(px[1] - 168), 2)
                    self.assertLessEqual(abs(px[2] - 184), 2)
                    self.assertGreater(px[3], 240)

    def test_eraser_removes_alpha(self):
        with Canvas(200, 120) as c:
            c.create_layer("ink")
            c.draw_stroke(flat_event(color="#ffffff", diameter=80))
            self.assertGreater(int(c.export_layer("ink")[60, 100, 3]), 200)
            ev = {"id": "e1", "op": "stroke", "layer": "ink", "preset": "eraser", "color": "#000000",
                  "diameter_px": 60, "opacity": 1.0}
            ev.update(freeze_samples([[60, 60, 1.0], [140, 60, 1.0]], "eraser"))
            c.draw_stroke(ev)
            out = c.export_layer("ink")
            self.assertLess(int(out[60, 100, 3]), 30)

    def test_layer_opacity_and_multiply_blend(self):
        with Canvas(120, 120) as c:
            c.create_layer("base")
            c.create_layer("top", opacity=0.5, blend_mode="multiply")
            c.create_layer("normal", opacity=0.5)
            c.draw_stroke(flat_event(layer="base", color="#ffffff", diameter=390))
            c.draw_stroke(flat_event(layer="top", color="#ff0000", diameter=390))
            comp = c.composite(background="#000000")
            # white base * red top = red; 50% opacity over white => (255,128,128)
            self.assertEqual(int(comp[60, 60, 0]), 255)
            self.assertLessEqual(abs(int(comp[60, 60, 1]) - 128), 2)
            self.assertEqual(int(comp[60, 60, 3]), 255)
            c.update_layer("top", opacity=0.0)
            comp2 = c.composite(background="#000000")
            self.assertEqual(int(comp2[60, 60, 0]), 255)
            self.assertEqual(int(comp2[60, 60, 1]), 255)

    def test_clip_to_below(self):
        with Canvas(200, 100) as c:
            c.create_layer("mask")
            c.create_layer("paint", clip_to_below=True)
            c.draw_stroke(flat_event(layer="mask", color="#ffffff", diameter=200, pts=[[20, 50, 1.0], [100, 50, 1.0]]))
            c.draw_stroke(flat_event(layer="paint", color="#ff0000", diameter=200, pts=[[100, 50, 1.0], [180, 50, 1.0]]))
            comp = c.composite(background="#000000")
            # x=60: only white mask; x=110: red paint where mask is opaque; x=160: mask transparent -> black
            self.assertEqual(int(comp[50, 60, 0]), 255)
            self.assertEqual(int(comp[50, 60, 1]), 255)
            self.assertEqual(int(comp[50, 110, 0]), 255)
            self.assertEqual(int(comp[50, 110, 1]), 0)
            self.assertEqual(int(comp[50, 160, 0]), 0)
            self.assertEqual(int(comp[50, 160, 1]), 0)

    def test_alpha_lock(self):
        with Canvas(200, 120) as c:
            c.create_layer("ink")
            c.draw_stroke(flat_event(color="#0000ff", diameter=70))
            c.update_layer("ink", alpha_lock=True)
            before = c.export_layer("ink")[60, 100, 3]
            c.draw_stroke(flat_event(color="#ff0000", diameter=120))
            after = c.export_layer("ink")[60, 100, 3]
            self.assertEqual(int(before), int(after))
            self.assertGreater(int(before), 10)
            # color may change under alpha lock, alpha must not grow
            self.assertLessEqual(int(after), int(before) + 1)

    def test_event_error_context(self):
        with Canvas(80, 80) as c:
            with self.assertRaises(RuntimeError) as ctx:
                c.apply_events([flat_event(layer="missing")])
            self.assertIn("failed", str(ctx.exception))

    def test_unknown_preset_rejected(self):
        with Canvas(80, 80) as c:
            c.create_layer("ink")
            ev = flat_event()
            ev["preset"] = "oil"
            with self.assertRaises(RuntimeError):
                c.apply_events([ev])


class TestColdReplay(unittest.TestCase):
    def test_two_process_replays_match(self):
        events = ROOT / "runs" / "B0" / "events.jsonl"
        if not events.exists():
            self.skipTest("runs/B0 not generated yet")
        with tempfile.TemporaryDirectory() as td:
            hashes = []
            for seed in ("0", "1"):
                env = dict(os.environ, PYTHONHASHSEED=seed)
                out = Path(td) / f"seed{seed}.png"
                rp = Path(td) / f"seed{seed}.json"
                cmd = [sys.executable, str(ROOT / "replay" / "replay.py"), "--events", str(events),
                       "--out", str(out), "--report", str(rp)]
                subprocess.run(cmd, check=True, env=env, cwd=str(ROOT), capture_output=True, text=True)
                rep = json.loads(rp.read_text())
                self.assertTrue(rep["png_roundtrip_ok"])
                hashes.append(rep["rgba_sha256"])
            self.assertEqual(hashes[0], hashes[1])
            # byte-identical PNG as well (Pillow PNG encoder is deterministic)
            self.assertEqual((Path(td) / "seed0.png").read_bytes(), (Path(td) / "seed1.png").read_bytes())

    def test_in_process_replay_reproducible(self):
        events = ROOT / "runs" / "B0" / "events.jsonl"
        if not events.exists():
            self.skipTest("runs/B0 not generated yet")
        evs = read_events_jsonl(events)
        a = replay_events(647, 1410, (1080, 120), evs)
        b = replay_events(647, 1410, (1080, 120), evs)
        self.assertTrue(np.array_equal(a, b))
        self.assertEqual(hashlib.sha256(a.tobytes()).hexdigest(), hashlib.sha256(b.tobytes()).hexdigest())


if __name__ == "__main__":
    unittest.main(verbosity=2)
