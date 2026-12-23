import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from painted_skin import project
from painted_skin.analysis.objects import changed, inspect_object, validate

SIZE = (80, 60)


def stroke(uid, owner, layer, x, color):
    return dict(
        op="stroke",
        id=uid,
        layer=layer,
        owner=owner,
        stage=uid,
        preset="flat",
        diameter_px=14,
        hardness=1,
        color=color,
        control_points=[[x, 3, 1], [x, 57, 1]],
    )


def example():
    return [
        dict(op="layer.create", id="a", layer="back"),
        dict(op="layer.create", id="b", layer="front"),
        stroke("handle", "fan/handle", "back", 30, "#995511"),
        stroke("tip", "fan/tassel/highlight", "front", 60, "#dd3333"),
        dict(
            stroke("grip", "hand/finger", "front", 10, "#eecc99"),
            control_points=[[8, 30, 1], [46, 30, 1]],
            diameter_px=20,
        ),
        stroke("other", "fancy", "back", 5, "#111111"),
    ]


def spec():
    return dict(
        target="fan",
        required=["fan/handle", "fan/tassel"],
        regions={
            "grip": dict(
                box=[28, 28, 32, 32], min_solo=16, max_changed=0, cover="hand", min_revealed=16
            ),
            "end": dict(box=[58, 28, 62, 32], min_changed=12),
        },
    )


class ObjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "src"
        project.save(self.src, SIZE, example())

    def test_markup_changes_neither_timing_nor_brush_input(self):
        events = example()
        raw = [{k: v for k, v in e.items() if k != "owner"} for e in events]
        self.assertEqual(project.compile_score(events, SIZE), project.compile_score(raw, SIZE))
        self.assertEqual(project.object_ids(events, "fan"), {"tip", "handle"})
        for bad in ("", "/a", "a//b", "a/..", "a/ b", "b\nx", 42, None, {}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                project.compile_score([*events[:-1], dict(events[-1], owner=bad)], SIZE)
        with self.assertRaises(ValueError):
            project.compile_score([dict(events[0], owner="x"), *events[1:]], SIZE)

    def test_occlusion_and_filters(self):
        out = self.root / "check"
        result = inspect_object(self.src, spec(), out)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["regions"]["grip"]["revealed"], 16)
        self.assertEqual(result["layers"], {"back": 1, "front": 1})
        for view, opts in [("solo", dict(only_object="fan")), ("without", dict(omit_object="fan"))]:
            project.render(self.src, self.root / view, **opts)
            self.assertEqual(
                (out / (view + ".png")).read_bytes(), (self.root / view / "final.png").read_bytes()
            )
        with (self.root / "solo/order.csv").open(encoding="utf-8-sig") as f:
            self.assertEqual(
                [r["owner"] for r in csv.DictReader(f)], ["fan/handle", "fan/tassel/highlight"]
            )
        with self.assertRaises(ValueError):
            project.render(self.src, self.root / "empty", until="handle", only_object="fan/tassel")

    def test_broken_order_and_missing_paint(self):
        events = example()
        for i, bad in enumerate(
            [
                project.apply_plan(
                    events,
                    [
                        dict(op="patch", id="handle", values={"layer": "front"}),
                        dict(op="move", id="handle", after="grip"),
                    ],
                ),
                project.apply_plan(events, [dict(op="delete", id="handle")]),
                project.apply_plan(
                    events, [dict(op="patch", id="grip", values={"owner": "sleeve"})]
                ),
            ]
        ):
            path = self.root / str(i)
            project.save(path, SIZE, bad)
            result = inspect_object(path, spec(), path / "check")
            self.assertFalse(result["passed"])
            self.assertIn("min_revealed", result["regions"]["grip"]["failed"])
            if i == 0:
                self.assertIn("max_changed", result["regions"]["grip"]["failed"])
            elif i == 1:
                self.assertIn("fan/handle", result["missing"])
            else:
                self.assertIn("hand", result["missing"])

    def test_strict_fails_after_saving_evidence(self):
        s = spec()
        s["required"].append("fan/paper")
        project.write_json(self.root / "spec.json", s)
        out = self.root / "out"
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "painted_skin",
                "check-object",
                self.src,
                self.root / "spec.json",
                out,
                "--strict",
            ],
            capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("fan/paper", (out / "index.html").read_text())

    def test_bad_contract_and_invisible_rgb(self):
        rule = spec()["regions"]["grip"]
        for overrides in [
            dict(box=[0, 0, 81, 1]),
            dict(min_solo=True),
            dict(cover="fan/hand"),
            dict(min_changed=2),
            dict(min_revealed=17),
            dict(misspelled=1),
        ]:
            with self.assertRaises(ValueError):
                validate(dict(spec(), regions={"x": dict(rule, **overrides)}), SIZE)
        a = np.array([[[255, 255, 255, 0], [3, 4, 5, 1]]], dtype=np.uint8)
        self.assertEqual(changed(a, np.zeros_like(a)).tolist(), [[False, True]])
