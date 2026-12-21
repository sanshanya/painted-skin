"""Opt-in native integration tests. Run after building the release worker."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from gpu.preview import ROOT, render
from painted_skin import project
from src.engine import Canvas


class PreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.art = self.base / "input"
        self.out = self.base / "output"

    def assert_replay(self, source, probe):
        stats = render(source, self.out, probe)
        self.assertTrue(stats["probe"]["matches_full"])
        size, events = project.load(source)
        score, _, _ = project.compile_score(events, size)
        for name, skip in [("preview", None), ("omit", probe)]:
            with Canvas(*size) as c:
                c.apply_events(e for e in score if e["id"] != skip)
                gpu = np.asarray(Image.open(self.out / (name + ".png")), dtype=np.int16)
                diff = np.abs(c.composite().astype(np.int16) - gpu)
                self.assertLessEqual(int(diff.max()), 1)
        return stats["probe"]

    def test_harbor(self):
        p = self.assert_replay(ROOT.parent / "examples/harbor", "hull")
        self.assertGreater(p["changed_pixels"], 0)
        self.assertGreater(p["dirty_tiles"], 0)
        self.assertTrue((self.out / "review.html").exists())

    def test_layer_order_clip_lock_and_eraser(self):
        def line(id, layer, y, tool, color):
            return dict(
                op="stroke",
                id=id,
                layer=layer,
                preset=tool,
                color=color,
                diameter_px=21,
                aspect_ratio=1.6,
                dab_angle_deg=35,
                control_points=[[-7, y, 0.5], [28, y + 9, 0.9], [93, y, 0.6]],
            )

        project.save(
            self.art,
            (85, 65),
            [
                dict(op="layer.create", id="layer0", layer="paper"),
                line("paper", "paper", 30, "flat", "#135ABC"),
                dict(op="layer.create", id="layer1", layer="paint", clip_to_below=True),
                line("light", "paint", 31, "taper", "#FFD48B"),
                dict(op="layer.update", id="lock", layer="paper", alpha_lock=True),
                line("old", "paper", 27, "airbrush", "#FF0000"),
                line("cut", "paper", 26, "eraser", "#000000"),
                dict(op="layer.update", id="fade", layer="paint", opacity=0.75),
            ],
        )
        p = self.assert_replay(self.art, "old")
        self.assertGreater(p["changed_pixels"], 0)

    def test_hidden_probe(self):
        size, events = project.load(ROOT.parent / "examples/harbor")
        events.append(dict(op="layer.update", id="hide", layer="sailboat", visible=False))
        project.save(self.art, size, events)
        p = self.assert_replay(self.art, "hull")
        self.assertEqual(p["changed_pixels"], 0)
        self.assertIsNone(p["bounds"])

    def test_unsupported_tool(self):
        project.save(
            self.art,
            (50, 40),
            [
                dict(op="layer.create", id="create", layer="sky"),
                dict(
                    op="stroke",
                    id="mix",
                    layer="sky",
                    preset="blur",
                    diameter_px=12,
                    blur_radius_px=2,
                    strength=0.5,
                    control_points=[[5, 6, 0.4], [40, 25, 0.8]],
                ),
            ],
        )
        with self.assertRaisesRegex(ValueError, "pixel feedback"):
            render(self.art, self.out)
        self.assertFalse(self.out.exists())
