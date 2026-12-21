import json
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.guides import eyes, orbit
from examples.orrery.compose import SIZE, Drawing, read_rings, views
from painted_skin import project, series, svg
from painted_skin.curve_studio import Editor


class GuideExampleTests(unittest.TestCase):
    def test_legacy_light_sweep(self):
        # Pinned to the 17 independently saved light positions before SVG.
        digest = sha256()
        total = 0
        for _, events in views():
            total += 1
            digest.update(json.dumps(events, sort_keys=True, separators=(",", ":")).encode())
        self.assertEqual(total, 17)
        self.assertEqual(
            digest.hexdigest(), "4603276bc22f01ec15fc522180a83de5c91bf27742f480063f10d1f02519ce10"
        )

    def test_same_projection_depth_and_relighting_controls(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            variants = list(orbit.views(folder))
            self.assertEqual(len(variants), 6)
            self.assertEqual(project.digest(folder / "01.svg"), project.digest(folder / "02.svg"))
            self.assertEqual(project.digest(folder / "01.svg"), project.digest(folder / "03.svg"))
            orig, low, reverse, locked = [v[1] for v in variants[:4]]
            plan = series.patch_between(orig, low)
            self.assertEqual(len(plan), 142)
            self.assertEqual(sum(p["id"].startswith("far_") for p in plan), 71)
            self.assertEqual(sum(p["id"].startswith("near_") for p in plan), 71)
            self.assertNotEqual(reverse, low)
            relight = series.patch_between(locked, low)
            self.assertEqual(len(relight), 70)
            self.assertTrue(all(set(p["values"]) == {"color"} for p in relight))
            self.assertEqual(project.compile_score(low, SIZE)[2]["strokes"], 1542)

    def test_reject_impossible_orbit(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "input.svg"
            for data in (
                orbit.orbit_svg(310),
                orbit.orbit_svg(0),
                orbit.orbit_svg(40).replace(b'rx="301"', b'rx="220"'),
                orbit.orbit_svg(40).replace(b'id="dial"', b'id="foo"'),
            ):
                file.write_bytes(data)
                with self.assertRaises(ValueError):
                    read_rings(file)
        self.assertEqual(len(Drawing(0).paint()), 1557)

    def test_old_portrait_noop_pressure_and_inverse(self):
        size, rig = eyes.binding()
        self.assertEqual(len(rig.links), 59)
        both = svg.parse(eyes.edit(9, 8, 14), size)
        left = svg.parse(eyes.edit(9, 0, 0), size)
        self.assertEqual(rig.transfer(svg.parse(eyes.edit(), size))[1], [])
        result, plan = rig.transfer(both)
        self.assertEqual(len(plan), 59)
        self.assertEqual(len(rig.transfer(left)[1]), 30)
        self.assertTrue(
            all(
                [p[2:] for p in a.get("control_points", [])]
                == [p[2:] for p in b.get("control_points", [])]
                for a, b in zip(rig.events, result)
            )
        )
        restored, _ = rig.transfer(rig.rest, onto=result, previous=both)
        self.assertEqual(restored, rig.events)
        editor = Editor(eyes.REST, base=eyes.BASE, links=eyes.LINKS)
        self.assertEqual(editor.edited(editor.points)[2], [])
        self.assertEqual(len(editor.origins), 59)
