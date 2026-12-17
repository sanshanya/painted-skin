import unittest

import numpy as np

from painted_skin.pacing import pace
from src.brush_limits import audit
from src.engine import Canvas
from src.presets import PresetStore
from src.sampling import freeze_samples


def mark(tool, pts, **settings):
    params = {
        "blur": dict(blur_radius_px=2, strength=0.9),
        "smudge": dict(drag_px=3, strength=0.45),
    }.get(tool, dict(color="#e73847", opacity=1, flow=1))
    params.update(settings)
    return dict(
        id="m",
        op="stroke",
        layer="ink",
        t0_ms=0,
        preset=tool,
        diameter_px=20,
        **params,
        **freeze_samples(pts, tool, 1.25),
    )


PATH = [[49, 28, 0.4], [63, 31, 0.97], [80, 34, 0.5]]


def setup(c):
    c.create_layer("ink")
    c.draw_stroke(mark("taper", [[57, 2, 0.98], [57, 30, 0.98], [57, 62, 0.98]], hardness=0.97))
    c.create_layer("top")


class MixingTests(unittest.TestCase):
    def test_local_and_streaming(self):
        for tool in ("smudge", "blur"):
            with self.subTest(tool=tool), Canvas(101, 65) as c:
                setup(c)
                before = c.export_layer("ink").copy()
                e = mark(tool, PATH)
                c.draw_stroke(e)
                after = c.export_layer("ink")
                self.assertGreater(np.count_nonzero(after != before), 10)
                np.testing.assert_array_equal(before[:16], after[:16])
                np.testing.assert_array_equal(before[46:], after[46:])
                self.assertFalse(c.export_layer("top").any())
                self.assertEqual(c.stroke_ops, 2)
                with Canvas(101, 65) as live:
                    setup(live)
                    live.stroke_begin(e)
                    for x, y, p, t in e["samples"]:
                        live.stroke_sample(e, (x, y, p, 3 * t), None)
                    live.stroke_end(e)
                    np.testing.assert_array_equal(after, live.export_layer("ink"))

    def test_lock_empty_and_brush_direction(self):
        for tool in ("blur", "smudge"):
            with Canvas(101, 65) as c:
                setup(c)
                a = c.export_layer("ink")[:, :, 3].copy()
                c.update_layer("ink", alpha_lock=True)
                c.draw_stroke(mark(tool, PATH))
                np.testing.assert_array_equal(a, c.export_layer("ink")[:, :, 3])
                c.draw_stroke(dict(mark(tool, PATH), layer="top"))
                self.assertFalse(c.export_layer("top").any())
        values = []
        for path in (PATH, PATH[::-1]):
            with Canvas(101, 65) as c:
                setup(c)
                c.draw_stroke(mark("smudge", path))
                values.append(c.export_layer("ink")[:, 68:, 3].sum())
        self.assertGreater(values[0], values[1])

    def test_translated_and_clipped(self):
        for tool in ("blur", "smudge"):
            with Canvas(101, 65) as c, Canvas(101, 65, (64, 64)) as d:
                for canvas, offset in [(c, 0), (d, 64)]:
                    canvas.create_layer("ink")
                    for p in ("taper", tool):
                        canvas.draw_stroke(
                            mark(
                                p,
                                [
                                    [offset + x, offset + y, 0.7]
                                    for x, y in [(-3, 0), (40, 8), (91, 62), (106, 71)]
                                ],
                            )
                        )
                np.testing.assert_array_equal(c.composite(), d.composite())

    def test_hardness(self):
        store = PresetStore()
        initial = store.build_brush("taper", {})
        self.assertEqual(
            store.build_brush("taper", dict(hardness=0.4))["settings"]["hardness"]["base_value"],
            0.4,
        )
        self.assertEqual(initial, store.build_brush("taper", {}))
        for h in [1.5, -1, True, float("nan")]:
            with self.assertRaises(ValueError):
                store.build_brush("taper", dict(hardness=h))

    def test_contract(self):
        layer = dict(op="layer.create", id="L", layer="ink", t0_ms=0)
        for tool in ("blur", "smudge"):
            e = mark(tool, PATH)
            clean, _ = audit([layer, e])
            audit(list(pace(clean)), compact=True)
            for bad in [
                dict(color="#ff0000"),
                dict(strength=1.2),
                dict(flow=0.5),
                dict(blur_radius_px=-1),
                dict(drag_px=23),
                dict(hardness=float("inf")),
                dict(mask=[1, 2]),
            ]:
                with self.assertRaises(ValueError):
                    audit([layer, dict(e, **bad)])
