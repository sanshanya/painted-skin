import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from painted_skin import series
from painted_skin.analysis import seek


class ChoiceTests(unittest.TestCase):
    def test_ties_limit_and_no_result(self):
        def make(final, exposed=0):
            return [
                dict(index=i, target=t, guard=b, exposed=exposed) for i, (t, b) in enumerate(final)
            ]

        rows = make([(14, 5), (22, 6), (14, 4), (7, 0)])
        q = dict(guard=[1, 1], ceiling=5)
        s = seek.choose(q, rows)
        self.assertEqual(s, dict(reason="ok", choices=[0, 2], unconstrained=[1], eligible=3))
        self.assertEqual(seek.choose({}, rows)["choices"], [1])
        self.assertEqual(seek.choose(q, make([(14, 7), (0, 0)]))["reason"], "constraint")
        self.assertEqual(seek.choose(q, make([(0, 0)], 30))["reason"], "covered")
        self.assertEqual(seek.choose(q, make([(0, 0)]))["reason"], "no_effect")

    def test_disk_white_background_and_direction(self):
        # A clipped disk on a corner contains three pixels. Unpainted RGBA
        # and transparent color must both have the white background value.
        area = seek.disk((9, 6), [0, 0], 1)
        self.assertEqual(len(area[0]), 3)
        a = np.zeros((6, 9, 4), np.uint8)
        a[1, 0] = [160, 160, 160, 255]
        a[0, 1] = [0, 120, 10, 0]
        change = seek.encoded(a)
        values = seek.readings(dict(polarity="shadow"), [area], change, change)
        self.assertAlmostEqual(values["target"], 95 / 3)
        self.assertEqual(seek.readings(dict(polarity="light"), [area], change, change)["target"], 0)
        self.assertIsNone(values["guard"])

    def test_do_not_oversell_weak_or_tied_effects(self):
        q = dict(guard=[1, 1], ceiling=3)

        def assess(values):
            rows = [dict(index=i, target=t, guard=0) for i, t in enumerate(values)]
            rows.append(dict(index=len(rows), target=20, guard=4))
            return seek.advice(q, rows, seek.choose(q, rows))

        self.assertEqual(assess([0.00049, 0.9]), dict(kind="weak", candidates=[]))
        self.assertEqual(assess([5, 5, 4.2, 4]), dict(kind="close", candidates=[0, 1, 2]))
        self.assertEqual(assess([5, 4, 0]), dict(kind="clear", candidates=[0]))

    def test_request_contract(self):
        q = dict(layer="ink", polarity="light", target=[4, 1], radius=2)

        def check(o):
            return seek.request(o, (5, 3), ["ink"])

        self.assertEqual(check(q), q)
        for patch in [
            dict(layer="absent"),
            dict(target=[-1, 0]),
            dict(target=[1, 3]),
            dict(target=[True, 2]),
            dict(radius=0),
            dict(radius=0.5),
            dict(polarity="both"),
            dict(ceiling=16),
            dict(guard=[0, 1]),
            dict(guard=[3, 1], ceiling=float("nan")),
            dict(typo=9),
        ]:
            with self.assertRaises(ValueError):
                check(dict(q, **patch))

    def test_real_intervention_and_immutable_parent(self):
        def stroke(uid, x, y, color, width, layer):
            return dict(
                op="stroke",
                id=uid,
                layer=layer,
                preset="flat",
                diameter_px=width,
                color=color,
                aspect_ratio=1,
                hardness=0.99,
                control_points=[[x - 9, y, 1], [x + 9, y, 1]],
            )

        base = [
            dict(op="layer.create", id="paper", layer="paper"),
            stroke("ground", 27, 16, "#1c2539", 63, "paper"),
            dict(op="layer.create", id="light", layer="light"),
            stroke("white", 18, 16, "#ffefcc", 10, "light"),
            dict(op="layer.create", id="board", layer="board"),
            stroke("cover", 34, 16, "#1D2531", 16, "board"),
        ]
        alt = base.copy()
        alt[3] = stroke("white", 34, 16, "#ffefcc", 10, "light")
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "editions"
            series.save(root, (60, 32), "Test", [(dict(label="a"), base), (dict(label="b"), alt)])
            q = dict(layer="light", polarity="light", target=[18, 16], radius=2)
            results = seek.evaluate(root, [q, dict(q, target=[34, 16]), dict(q, target=[1, 30])])
            self.assertEqual(results[0]["selection"]["choices"], [0])
            self.assertEqual(results[1]["selection"]["reason"], "covered")
            self.assertEqual(results[2]["selection"]["reason"], "no_effect")
            r = results[0]
            self.assertEqual(seek.crosscheck(r, r)["max_abs_difference"], 0)
            with self.assertRaises(ValueError):
                seek.crosscheck(r, dict(r, inputs={}))
            path = root / "plans/01.json"
            path.write_text(path.read_text() + "\n")
            report = seek.evaluate(root, [q])[0]
            with self.assertRaises(ValueError):
                seek.crosscheck(r, report)
