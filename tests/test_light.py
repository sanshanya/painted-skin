"""The authoring helpers emit normal projects with independently editable IDs."""

import unittest
from copy import deepcopy
from math import pi, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

from painted_skin import project, series
from painted_skin.light import Sphere, disk_visibility, illumination, mix
from src.sampling import freeze_samples


class LightTests(unittest.TestCase):
    def test_visibility_and_contact(self):
        self.assertEqual(disk_visibility(0, 66, 72), 0)
        self.assertEqual(disk_visibility(6, 66, 72), 0)
        self.assertEqual(disk_visibility(138, 66, 72), 1)
        self.assertEqual(disk_visibility(0, 6, 3), 0.75)
        self.assertEqual(disk_visibility(3, 6, 0), 1)
        self.assertAlmostEqual(disk_visibility(1, 1, 1), 1 - (2 * pi / 3 - sqrt(3) / 2) / pi)
        v = [disk_visibility(d, 5, 6) for d in range(13)]
        self.assertEqual(v, sorted(v))
        for d, r, b in [(-1, 2, 2), (1, 0, 2), (1, 1, -2), (float("nan"), 1, 2)]:
            with self.assertRaises(ValueError):
                disk_visibility(d, r, b)

    def test_incident_direction_and_occlusion(self):
        z = (0, 0, 0)
        normal = (0, 0, 2)
        light = Sphere((0, 0, 10), 2)
        self.assertEqual(illumination(z, normal, light), (1.0, 1.0, 1.0))
        self.assertEqual(illumination(z, (0, 0, -1), light), (0.0, 0.0, 1.0))
        self.assertEqual(illumination(z, normal, Sphere((0, 0, -1), 2)), (0.0, 0.0, 1.0))
        self.assertEqual(illumination(z, normal, light, [Sphere((0, 0, 5), 2)]), (0.0, 0.0, 0.0))
        self.assertEqual(
            illumination(z, normal, light, [Sphere((0, 0, 5), 0.5)]), (0.75, 0.75, 0.75)
        )
        self.assertEqual(illumination(z, normal, light, [Sphere((0, 0, 11), 2)]), (1.0, 1.0, 1.0))
        with self.assertRaises(ValueError):
            illumination(z, z, light)
        with self.assertRaises(ValueError):
            Sphere((2, 3), 4)
        with self.assertRaises(ValueError):
            illumination(z, normal, light, gloss=-1)

    def test_swatch(self):
        self.assertEqual(mix("#101010", "#ffffff", 0.5), "#888888")
        self.assertEqual(mix("#010203", "#FFFFFF", -1), "#010203")
        with self.assertRaises(ValueError):
            mix("11223344", "#FFFFFF", 0.2)


class VersionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "sample"
        self.base = [
            dict(op="layer.create", layer="paint", id="layer"),
            dict(
                op="stroke",
                layer="paint",
                id="stroke",
                color="#272934",
                preset="taper",
                diameter_px=6,
                control_points=[[4, 6, 0.3], [30, 11, 0.8]],
            ),
        ]
        self.updated = deepcopy(self.base)
        self.updated[1]["color"] = "#DDEEFF"

    def test_independent_edits(self):
        views = [(dict(label="a"), self.base), (dict(label="b"), self.updated)]
        series.save(self.folder, (40, 22), "test", views)
        self.assertEqual(project.load(self.folder / "base")[1], self.base)
        out = self.folder.parent / "branch"
        project.revise(self.folder / "base", self.folder / "plans/01.json", out)
        self.assertEqual(project.load(out)[1], self.updated)
        self.assertEqual(project.load(self.folder / "base")[1], self.base)
        with self.assertRaises(FileExistsError):
            series.save(self.folder, (40, 22), "test", views)

    def test_structure_and_redundancy(self):
        with self.assertRaises(ValueError):
            series.patch_between(self.base, list(reversed(self.base)))
        with self.assertRaises(ValueError):
            series.patch_between(self.base, self.updated[:-1])
        with self.assertRaises(ValueError):
            series.save(self.folder, (40, 22), "test", [(dict(label="a"), self.base)] * 2)
        self.assertFalse(self.folder.exists())
        plan = series.patch_between(self.base, self.updated)
        self.assertEqual(series.verify_branch(self.base, plan), self.updated)
        for bogus in (
            plan * 2,
            [dict(plan[0], id="wrong")],
            [dict(plan[0], values={"texture": 1})],
            [dict(plan[0], values={"color": "#272934"})],
            [dict(op="delete", id="stroke")],
        ):
            with self.assertRaises(ValueError):
                series.verify_branch(self.base, bogus)

    def test_control_cache_is_private_and_retimed(self):
        pts = [[5, 9, 0.27, 0], [14, 15, 0.85, 140], [52, 18, 0.52, 350]]
        a = freeze_samples(pts, "taper", 1.7)
        keep = deepcopy(a)
        a["samples"][0][0] = 999
        a["control_points"][0][2] = 0.1
        slow = freeze_samples([[x, y, p, t * 3] for x, y, p, t in pts], "taper", 1.7)
        self.assertEqual([s[:3] for s in keep["samples"]], [s[:3] for s in slow["samples"]])
        self.assertEqual(slow["samples"][-1][3], 1050)
        self.assertEqual(freeze_samples(pts, "taper", 1.7), keep)
        self.assertNotEqual(len(freeze_samples(pts, "taper", 2)["samples"]), len(keep["samples"]))
        self.assertEqual(freeze_samples([[1, 2, 0.5], [1, 2, 0.5]])["samples"][0][:3], [1, 2, 0.5])

    def test_compiler_does_not_trust_or_leak_dense_samples(self):
        expected = deepcopy(self.base)
        a = project.compile_score(self.base, (40, 22))[0]
        b = project.compile_score(self.base, (40, 22))[0]
        a[1]["samples"][0][2] = 1
        self.assertNotEqual(a[1]["samples"], b[1]["samples"])
        self.assertEqual(self.base, expected)
        with self.assertRaisesRegex(ValueError, "unknown event"):
            project.compile_score(
                [self.base[0], dict(self.base[1], samples=b[1]["samples"])], (40, 22)
            )
        with self.assertRaisesRegex(ValueError, "control bounds"):
            project.compile_score(
                [
                    self.base[0],
                    dict(self.base[1], control_points=[[4, 6, 0.3, 0], [1100, 11, 0.8, 3000]]),
                ],
                (40, 22),
            )
