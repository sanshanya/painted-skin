import json
import shutil
import tempfile
import unittest
from pathlib import Path

from painted_skin.pacing import pace
from src.brush_limits import PRESET_DIR, audit, verify_presets
from src.sampling import freeze_samples

LAYER = dict(id="L", op="layer.create", layer="ink", t0_ms=0)


def stroke(i=0, points=None):
    raw = points or [[1, 0, 0.1], [4, 8, 0.8], [9, 15, 0.1]]
    return dict(
        id=f"g{i}",
        op="stroke",
        layer="ink",
        t0_ms=i * 1000,
        preset="taper",
        color="#263249",
        diameter_px=3,
        opacity=1,
        flow=1,
        **freeze_samples(raw, "taper", 1),
    )


class TestBrushLimits(unittest.TestCase):
    def test_only_controls_pass_to_player(self):
        e = stroke()
        e.update(tags=["test"], intent="line")
        score, _ = audit([LAYER, e])
        self.assertNotIn("samples", score[-1])
        self.assertNotIn("tags", score[-1])
        self.assertEqual(score, audit(score, compact=True)[0])
        with self.assertRaisesRegex(ValueError, "unknown event fields"):
            audit([LAYER, e], compact=True)

    def test_rejects_payload_and_spoofed_trajectory(self):
        for change in [
            dict(color=["#ff0000"]),
            dict(texture="image"),
            dict(op="paste"),
            dict(preset="stamp"),
            dict(opacity=float("nan")),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit([LAYER, dict(stroke(), **change)])
        for column in (0, 1, 2, 3):
            e = stroke()
            e["samples"][1][column] += 2
            with self.assertRaisesRegex(ValueError, "sample mismatch"):
                audit([LAYER, e])

    def test_rejects_teleport_and_dense_paths(self):
        for points in [
            [[0, 0, 0.2, 0], [300, 300, 0.9, 10]],
            [[0, 0, 0.01], [60, 40, 0.02]],
            [[i * 0.2, 3, 0.8] for i in range(21)],
            [[1, 2, 0.5], [1, 2, 0.5]],
        ]:
            with self.assertRaises(ValueError):
                audit([LAYER, stroke(0, points)])

    def test_translation_of_one_design(self):
        paths = [[(0, 0), (2, 3), (8, 4), (12, 9), (12, 15)]]
        for shapes in [paths, [[(0, 0), (k, 5), (7, 9)] for k in (2, 4, 6)]]:
            events = [LAYER]
            for offset in [0, 100]:
                for seq in shapes:
                    events.append(stroke(len(events), [[x + offset, y, 0.6] for x, y in seq]))
            with self.assertRaisesRegex(ValueError, "translated"):
                audit(events)

    def test_grid_and_scan_lines(self):
        dots = [
            stroke(i, [[i % 4 * 2, i // 4 * 2, 0.6], [i % 4 * 2 + 1, i // 4 * 2, 0.6]])
            for i in range(16)
        ]
        lines = [stroke(i, [[0, i, 0.2], [40, i, 0.8]]) for i in range(16)]
        with self.assertRaisesRegex(ValueError, "micro-dab"):
            audit([LAYER, *dots])
        with self.assertRaisesRegex(ValueError, "scans"):
            audit([LAYER, *lines])

    def test_pacing_preserves_geometry(self):
        events = [
            LAYER,
            stroke(0, [[0, 0, 0.1, 0], [5, 5, 1, 20], [9, 8, 0.1, 40]]),
            stroke(1, [[1550, 2010, 0.8], [1558, 2015, 0.2]]),
        ]
        program, old = audit(events)
        paced = list(pace(program))
        _, new = audit(paced, compact=True)
        self.assertGreater(new["timeline_ms"], old["timeline_ms"])
        self.assertEqual(new["under_100ms"], [])
        self.assertEqual(new["rapid_pressure"], [])
        for a, b in zip(program[1:], paced[1:]):
            self.assertEqual(
                [p[:3] for p in a["control_points"]], [p[:3] for p in b["control_points"]]
            )

    def test_replaced_preset(self):
        with tempfile.TemporaryDirectory() as path:
            folder = Path(path) / "brushes"
            shutil.copytree(PRESET_DIR, folder)
            (folder / "taper.json").write_text(json.dumps({"stamp": True}))
            with self.assertRaisesRegex(ValueError, "unexpected brush preset"):
                verify_presets(folder)
