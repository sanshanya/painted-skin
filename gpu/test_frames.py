"""Run with the release worker and native adapter available."""

import unittest

import numpy as np

from gpu.capture import ROOT
from gpu.frames import capture_frame, magnify, painter
from painted_skin import project
from src.engine import Canvas


class FrameTests(unittest.TestCase):
    def test_scale_is_applied_to_footprints_only(self):
        d = np.arange(24, dtype="<f4").reshape(-1, 12)
        header = dict(size=(200, 104))
        scaled, buf = magnify(header, d.tobytes(), 1.5)
        self.assertEqual(scaled["size"], [300, 156])
        self.assertEqual(header["size"], (200, 104))
        other = np.frombuffer(buf, "<f4").reshape(-1, 12)
        np.testing.assert_array_equal(other[:, :3], d[:, :3] * 1.5)
        np.testing.assert_array_equal(other[:, 3:], d[:, 3:])
        for factor in [-1, 0, 9, 0.501, float("nan")]:
            with self.assertRaises(ValueError):
                magnify(header, d.tobytes(), factor)
        with self.assertRaises(ValueError):
            magnify(header, b"x", 1)

    def test_persistent_worker_alternates_size_and_clears_canvas(self):
        size, events = project.load(ROOT.parent / "examples/harbor")
        score, _, _ = project.compile_score(events, size)
        with Canvas(*size) as canvas:
            canvas.apply_events(score)
            ref = canvas.composite().copy()
        meta, data = capture_frame(size, score)
        with painter() as draw:
            a, info = draw(meta, data)
            blank, _ = draw(dict(size=[17, 9], strokes=[], layers=[]), b"")
            self.assertFalse(blank.any())
            b, _ = draw(meta, data, 2)
            self.assertEqual(b.shape, (size[1] * 2, size[0] * 2, 4))
            c, again = draw(meta, data)
            np.testing.assert_array_equal(a, c)
            self.assertEqual(info["dabs"], again["dabs"])
            self.assertLessEqual(int(abs(ref.astype(np.int16) - a).max()), 1)
