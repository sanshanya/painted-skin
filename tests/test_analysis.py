"""Synthetic controls for signed light and shadow analysis."""

import io
import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin.analysis.detector import STAGE, axes, relief, scan
from painted_skin.analysis.jpeg import compare as codec_compare
from painted_skin.analysis.jpeg import recode, settings
from painted_skin.analysis.report import (
    build_report,
    compare_sites,
    detect,
    model_record,
    select_batch,
)
from painted_skin.analysis.report import rgb as read_rgb

Y, X = np.mgrid[-60:61, -68:69].astype("f")
BASE = 125 + 0 * X


def rgb(g):
    return np.repeat(np.clip(g, 0, 255).astype("f")[:, :, None], 3, axis=2)


def spot(amp, r, dx=0, dy=0, ratio=1):
    return amp * np.exp(-((X - dx) ** 2 + ((Y - dy) / ratio) ** 2) / (2 * r**2))


def run(ref, art, **opts):
    return detect(rgb(ref), rgb(art), **opts)[0]["findings"]


def near(q, x=68, y=60):
    return math.dist(q["point"], (x, y)) <= 3


def compressed(a, quality):
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, "JPEG", quality=quality, subsampling=2)
    buf.seek(0)
    with Image.open(buf) as im:
        return np.array(im.convert("RGB")), settings(im)


class LightAndShadow(unittest.TestCase):
    def test_identity_and_unrelated_colour_offsets(self):
        a = rgb(BASE + spot(54, 2) - spot(40, 7, 19, -28))
        before = a.copy()
        for b in [a, a + [4.0, 3.0, 7.0]]:
            report, raw = detect(a, b)
            self.assertFalse(report["findings"])
            self.assertFalse(raw["candidates"])
        np.testing.assert_array_equal(before, a)
        self.assertFalse(run(BASE + 0.4 * Y + 0.25 * X, BASE))

    def test_discover_both_polarities_without_named_areas(self):
        for magnitude, width in [(12, 0.75), (47, 1.5), (6, 3), (14, 8), (55, 10)]:
            fields = BASE + spot(magnitude, width, -26, -13) - spot(magnitude, width, 26, 13)
            found = run(fields, BASE)
            for x, y, polarity in [(42, 47, "light"), (94, 73, "shadow")]:
                self.assertTrue(
                    any(
                        near(q, x, y) and q["polarity"] == polarity and q["kind"] == "missing"
                        for q in found
                    ),
                    (width, polarity),
                )
            self.assertEqual(len(found), len({q["id"] for q in found}))

    def test_magnitude_and_width_are_independent(self):
        for sign in (-1, 1):
            for r1, r2, c1, c2, kind in [
                (2, 2, 60, 27, "weak"),
                (3, 3, 22, 66, "strong"),
                (1.8, 3.4, 68, 68, "wide"),
                (3.4, 1.8, 68, 68, "narrow"),
            ]:
                rows = run(BASE + spot(sign * c1, r1), BASE + spot(sign * c2, r2))
                q = rows[0]
                self.assertEqual(q["kind"], kind)
                self.assertEqual(q["polarity"], "light" if sign > 0 else "shadow")
                self.assertTrue(near(q))
                if kind in ("wide", "narrow"):
                    self.assertGreater(q["width_test"], q["radius"])
                    self.assertEqual(q["width"][0] < q["width"][1], kind == "wide")

    def test_shift_does_not_double_count_or_borrow_a_neighbour(self):
        centre = BASE + spot(62, 2)
        for dx, dy in [(1, 0), (1, 1)]:
            rows = run(centre, BASE + spot(62, 2, dx, dy))
            self.assertFalse(any(q["focus"] or q["kind"] == "missing" for q in rows))
        for dx, dy in [(3, 0), (3, 2), (0, -3)]:
            rows = run(centre, BASE + spot(62, 2, dx, dy))
            self.assertTrue(any(q["kind"] == "shift" and near(q) for q in rows))
            self.assertFalse(any(q["focus"] for q in rows))
        other = BASE + spot(55, 1)
        missing = run(other + spot(48, 1, 6), other)
        self.assertTrue(any(q["kind"] == "missing" and near(q, 74, 60) for q in missing))

    def test_one_sided_step_and_weak_line_beside_a_step(self):
        step = BASE + 72 * (X >= 0)
        for r in STAGE["finish"]:
            for result in relief(step, r):
                self.assertAlmostEqual(0, float(result.max()))
        self.assertFalse(any(q["focus"] for q in run(step, BASE + 72 * (X > 0))))
        z = BASE + 78 * (X > 3)
        self.assertTrue(any(near(q) and q["polarity"] == "light" for q in run(z + spot(8, 2), z)))
        line = run(BASE + spot(15, 1, ratio=17), BASE)
        self.assertEqual(line[0]["family"], "ridge")
        self.assertEqual(len(line), 1)

    def test_noise_and_offset_controls(self):
        random = np.random.default_rng(32)
        for sigma in (1.0, 2.0, 3.0):
            a = BASE + random.normal(0, sigma, BASE.shape)
            self.assertFalse(any(q["focus"] for q in run(a, BASE)))
        rows = run(BASE + spot(8, 3) + 12, BASE + 12)
        self.assertTrue(any(near(q) and q["kind"] == "missing" for q in rows))

    def test_coherent_weak_changes_on_a_gradient(self):
        slope = BASE + 0.5 * X + 0.31 * Y
        for sign in (-1, 1):
            ref = rgb(slope + spot(sign * 1.5, 3))
            art = rgb(slope)
            doc, _ = detect(ref, art)
            self.assertFalse(doc["findings"])
            self.assertEqual(len(doc["supplement"]), 1)
            q = doc["supplement"][0]
            self.assertTrue(near(q))
            self.assertEqual(q["correction"], sign)
            self.assertFalse(q["focus"])
            self.assertGreaterEqual(q["signals"], 3)
            self.assertGreaterEqual(q["support"], 5)
            compare_sites(doc, dict(reference=ref, painting=art))
            self.assertNotIn("course", q)
            self.assertIn("仅邻域证据", model_record(q)["diagnosis"])
            strong, _ = detect(rgb(slope + spot(sign * 46, 3)), art)
            self.assertTrue(strong["findings"])
            self.assertFalse(any(near(v) for v in strong["supplement"]))

    def test_supplement_rejects_isolated_noise_offsets_and_step_displacement(self):
        rng = np.random.default_rng(616)
        edge = BASE + 60 * (X > 0)
        for a, b in [
            (BASE + 0.31 * X, BASE),
            (BASE + 12, BASE),
            (edge, BASE + 60 * (X >= 0)),
            (BASE + ((X == 0) & (Y == 0)) * 30, BASE),
            (BASE + rng.normal(0, 2, X.shape), BASE),
        ]:
            d, _ = detect(rgb(a), rgb(b))
            self.assertFalse(d["supplement"])

    def test_matching_jpeg_tables_flags_pure_compression_without_mutating_input(self):
        a = rgb(BASE + 53 * (X > 0.4 * Y) - spot(50, 3)).astype("u1")
        initial = a.copy()
        ref, meta = compressed(a, 72)
        np.testing.assert_array_equal(ref, recode(a, meta))
        doc, _ = detect(ref, a)
        codes = [q["id"] for q in doc["findings"] + doc["supplement"]]
        self.assertTrue(codes)
        codec_compare(doc, ref, a, meta)
        rows = doc["findings"] + doc["supplement"]
        self.assertEqual(codes, [q["id"] for q in rows])
        self.assertTrue(
            all(q["codec"]["kind"] == "reduced" and q["codec"]["after"] == 0 for q in rows)
        )
        np.testing.assert_array_equal(initial, a)
        different = rgb(BASE + 53 * (X > 0.4 * Y)).astype("u1")
        doc, _ = detect(ref, different)
        codec_compare(doc, ref, different, meta)
        self.assertTrue(any(near(q) and q["codec"]["kind"] == "stable" for q in doc["findings"]))

    def test_named_areas_only_annotate(self):
        a, b = rgb(BASE + spot(50, 2) - spot(24, 1, 41, 27)), rgb(BASE)
        all_data, _ = detect(a, b)
        labelled, _ = detect(a, b, {"off axis": [0, 0, 10, 10]})
        self.assertEqual(all_data["findings"], labelled["findings"])
        self.assertEqual(
            [q["id"] for q in all_data["findings"] if q.get("batch")],
            [q["id"] for q in select_batch(labelled["findings"])],
        )
        with self.assertRaises(ValueError):
            detect(a, b, {"bad": [0, 0, 1000, 1000]})
        self.assertEqual([], select_batch([], 0))
        with self.assertRaises(ValueError):
            select_batch([], separation=-4)

    def test_fixed_sign_and_coordinates_across_stages(self):
        ref = rgb(BASE - spot(70, 2))
        art = rgb(BASE)
        previous = rgb(BASE - spot(45, 2))
        doc, raw = detect(ref, art)
        compare_sites(doc, dict(reference=ref, previous=previous, painting=art))
        q = doc["findings"][0]
        self.assertGreater(q["profiles"]["reference"][3], q["profiles"]["previous"][3])
        self.assertEqual(q["profiles"]["painting"][3], 0)
        self.assertGreater(q["change"], 0)
        self.assertEqual(raw["candidates"][0]["group"], q["id"])
        self.assertEqual([r["radius"] for r in scan(ref, art, "form")["scales"]], [12, 20])
        with self.assertRaises(ValueError):
            compare_sites(doc, dict(painting=previous))
        json.dumps(doc, allow_nan=False)

    def test_stage_diagnoses_are_post_scan_and_signed(self):
        for sign in (-1, 1):
            ref = rgb(BASE + spot(sign * 50, 2))
            blank = rgb(BASE)
            weak = rgb(BASE + spot(sign * 23, 2))
            opposite = rgb(BASE - spot(sign * 12, 2))
            doc, _ = detect(ref, blank)
            q = doc["findings"][0]
            original = [(v["id"], v["rank"], v.get("batch")) for v in doc["findings"]]

            def compare(a, b, c):
                compare_sites(
                    doc,
                    {
                        "reference": ref,
                        "previous": ref,
                        "early": a,
                        "middle": b,
                        "late": c,
                        "painting": blank,
                    },
                )
                self.assertEqual(
                    original, [(v["id"], v["rank"], v.get("batch")) for v in doc["findings"]]
                )
                return model_record(q)["course"]

            faded = compare(ref, ref, opposite)
            self.assertEqual(faded["kind"], "faded")
            self.assertEqual((faded["from_stage"], faded["to_stage"]), ("middle", "late"))
            self.assertLess(faded["after"], 0)
            self.assertEqual(compare(weak, blank, weak)["kind"], "partial")
            self.assertEqual(compare(blank, opposite, blank)["kind"], "unformed")
            compare_sites(doc, dict(reference=ref, painting=blank))
            self.assertNotIn("course", q)
            self.assertNotIn("courses", doc)
            self.assertNotIn("change", q)

    def test_blank_report_still_validates_frames_and_alpha(self):
        blank = rgb(BASE)
        doc, _ = detect(blank, blank)
        self.assertFalse(doc["findings"])
        with self.assertRaises(ValueError):
            compare_sites(doc, dict(reference=blank, previous=blank[:-1]))
        with self.assertRaises(ValueError):
            compare_sites(doc, dict(reference=blank, painting=blank + 1))
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp) / "alpha.png"
            for mode, fill in [("RGBA", (0, 255, 0, 254)), ("LA", (12, 100)), ("P", 0)]:
                im = Image.new(mode, (99, 99), fill)
                if mode == "P":
                    im.info["transparency"] = 0
                im.save(filename)
                with self.assertRaises(ValueError):
                    read_rgb(filename)

    def test_known_invalid_inputs(self):
        g = rgb(BASE)
        for bad in [g[1:], BASE, g[..., 0:2], g * 4, g * np.nan]:
            with self.assertRaises(ValueError):
                scan(g, bad)
        with self.assertRaises(ValueError):
            scan(g, g, "not-a-stage")
        for r in [2, 4, 7, 20]:
            self.assertEqual(len(set(map(tuple, axes(r)))), 8)

    def test_public_analyser_method_and_ordinary_files(self):
        ref = Image.fromarray(rgb(BASE + spot(48, 2)).astype("u1"))
        art = Image.fromarray(rgb(BASE).astype("u1"))
        doc, _ = detect(np.array(ref), np.array(art))
        self.assertTrue(doc["findings"][0]["focus"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            ref.save(path / "ref.png")
            art.save(path / "art.png")
            build_report(path / "ref.png", out=path / "report", candidate=path / "art.png")
            path = path / "report"
            report = json.loads((path / "analysis.json").read_text())
            self.assertEqual(report["findings"][0]["point"], [68, 60])
            self.assertFalse("witness" in report)
            source = (path / "index.html").read_text()
            self.assertNotIn("@DATA@", source)
            self.assertIn("data:image/png;base64,", source)
