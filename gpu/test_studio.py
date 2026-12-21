"""Opt-in CPU/native/browser-package checks. Run after gpu/build.sh --release."""

import base64
import gzip
import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from painted_skin import project, series
from painted_skin.analysis.compare import measured
from painted_skin.analysis.detector import SCALES, blur, luma
from src.engine import Canvas

from . import studio
from .series import build, delta
from .trace import contribution, coordinates, kernel


def brush(uid, layer, color, y):
    return dict(
        op="stroke",
        layer=layer,
        id=uid,
        color=color,
        preset="flat",
        diameter_px=12,
        opacity=0.82,
        sample_step_px=1.5,
        control_points=[[-2, y, 0.85], [31, y + 2, 0.92], [77, y, 0.83]],
    )


def fixture():
    return [
        dict(op="layer.create", id="one", layer="base"),
        brush("a", "base", "#23312E", 19),
        dict(op="layer.create", id="two", layer="metal", clip_to_below=True),
        brush("b", "metal", "#DDA730", 21),
        dict(op="layer.update", id="alpha", layer="metal", opacity=0.54),
        brush("c", "base", "#69ACE3", 15),
        dict(op="layer.create", id="three", layer="hidden"),
        brush("h", "hidden", "#FF00FF", 20),
        dict(op="layer.update", id="hide", layer="hidden", visible=False),
        dict(op="layer.update", id="after", layer="base", opacity=0.8),
    ]


def cpu(events, size, omit=None):
    score, _, _ = project.compile_score(events, size)
    with Canvas(*size) as canvas:
        canvas.apply_events(e for e in score if e["id"] != omit)
        return canvas.composite()


class PointTests(unittest.TestCase):
    def test_filter_reproduces_native_detector_near_edges(self):
        image = np.random.default_rng(7).integers(0, 256, size=(49, 45, 3), dtype="u1")
        other = image.copy()
        other[8:28, 10:23] = [212, 147, 61]
        stroke = dict(id="s", layer="a")
        for radius, sigma in SCALES:
            q = dict(point=[radius, radius], axis=[radius, 0], polarity="shadow", radius=radius)
            pts = coordinates([q], (45, 49))
            obs = {}
            for x, y in pts:
                rgb = image[y, x].tolist()
                change = (image[y, x].astype(int) - other[y, x]).tolist()
                obs[x, y] = dict(rgba=rgb + [255], effects={1: change + [0]}, tested=1)
            row = contribution(q, obs, [stroke], (45, 49))
            a = measured(q, blur(luma(image), sigma))
            b = measured(q, blur(luma(other), sigma))
            self.assertAlmostEqual(row["relief"], a, delta=0.0002)
            self.assertAlmostEqual(row["effects"][0]["contrast"], a - b, delta=0.0002)

    def test_side_only_and_limiting_side_change(self):
        q = dict(point=[1, 0], axis=[1, 0], polarity="light", profile=dict(reference=64))
        # The same center remains 100. Removing stroke 1 makes the left
        # shoulder brighter than the right; the limiting side switches.
        obs = {
            (x, 0): dict(rgba=[v] * 3 + [255], tested=2, effects=effect)
            for x, (v, effect) in enumerate(
                [(25, {1: [-45] * 3 + [0]}), (100, {2: [12] * 3 + [0]}), (36, {})]
            )
        }
        out = contribution(
            q, obs, [dict(id="edge", layer="a"), dict(id="center", layer="b")], (3, 1)
        )
        self.assertEqual(out["relief"], 64)
        first = out["effects"][0]
        self.assertEqual(first["id"], "edge")
        self.assertEqual(first["peak_rgb"], 0)
        self.assertEqual(first["contrast"], 34)
        self.assertEqual(first["gain_on_omit"], -34)

    def test_bad_points_fail_before_render(self):
        for row in [
            dict(point=[True, 1]),
            dict(point=[-1, 5]),
            dict(point=[2, 5], axis=[3, 2]),
            dict(point=[4, 6], axis=[0, 0]),
            dict(point=[9, 8], axis=[0, 1], polarity="unknown"),
            dict(point=[2, 3], radius=2),
            dict(point=[2, 3], radius=3, axis=[1, 0]),
        ]:
            with self.assertRaises(ValueError):
                coordinates([row], (10, 10))
        self.assertEqual(coordinates([dict(point=[1, 1])] * 4, (3, 3)), [(1, 1)])
        self.assertAlmostEqual(sum(kernel(20)), 1.0)

    def test_compressed_edits_keep_nonuniform_dabs(self):
        a = np.arange(36, dtype="<u4").reshape(-1, 12)
        b = a.copy()
        b[:, 4:7] = [245, 616, 147]
        c = b.copy()
        c[-1, 6] = 2342
        out = delta([a, a, a, a], [a, b, c, a[:2]])
        self.assertEqual(out["changes"], [[1, 245, 616, 147], [2, 3], [3, 2]])
        self.assertEqual(
            gzip.decompress(base64.b64decode(out["extra"])), c.tobytes() + a[:2].tobytes()
        )


class NativeStudioTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.source = self.path / "project"
        self.size = (77, 44)
        self.events = fixture()
        project.save(self.source, self.size, self.events)

    def test_all_point_contributors_against_cpu_leave_one_out(self):
        q = self.path / "points.jsonl"
        points = [[31, 20], [30, 19], [31, 18], [0, 0], [76, 43], [31, 20]]
        q.write_text("".join(json.dumps(dict(point=p)) + "\n" for p in points))
        out = self.path / "native"
        stats = studio.build(self.source, out, points=q, page=False)
        self.assertEqual(stats["inspection"]["points"], len(points) - 1)
        self.assertFalse((out / "index.html").exists())
        rows = [json.loads(line) for line in (out / "evidence.jsonl").read_text().splitlines()]
        self.assertEqual(rows[0], rows[-1])
        full = cpu(self.events, self.size).astype(int)
        for uid in ["a", "b", "c", "h"]:
            diff = full - cpu(self.events, self.size, uid)
            for row in rows:
                x, y = row["point"]
                effects = {hit["id"]: hit["delta_rgba"] for hit in row["effects"]}
                self.assertNotIn("h", effects)
                np.testing.assert_allclose(effects.get(uid, [0] * 4), diff[y, x], atol=1)
                np.testing.assert_allclose(row["rgba"], full[y, x], atol=1)

    def test_packed_page_has_original_event_history_no_active_markup(self):
        q = self.path / "points.csv"
        q.write_text("id,x,y,change\nwrong,31,20,255\nh,31,20,0\n")
        title = "</script><script>fake()</script>"
        out = self.path / "native"
        report = studio.build(self.source, out, points=q, focus=[31, 20], title=title)
        self.assertEqual(report["evidence"]["exact_rgb"], 1)
        self.assertEqual(report["evidence"]["differences"][0]["measured"], 0)
        page = (out / "index.html").read_text()
        self.assertNotIn(title, page)
        data = re.search('id="meta">([^<]+)', page).group(1)
        restored = json.loads(gzip.decompress(base64.b64decode(data)))
        self.assertEqual(restored["title"], title)
        self.assertEqual([e["id"] for e in restored["events"]], [e["id"] for e in self.events])
        self.assertEqual(
            restored["stats"]["inputs"]["events.jsonl"],
            project.digest(self.source / "events.jsonl"),
        )
        with self.assertRaises(FileExistsError):
            studio.build(self.source, out)

    def test_two_versions_and_changed_base(self):
        new = [dict(e, color="#8791AC") if e["id"] == "a" else e for e in self.events]
        source = self.path / "series"
        series.save(
            source, self.size, "test", [(dict(label="A"), self.events), (dict(label="B"), new)]
        )
        out = self.path / "proof"
        build(source, out)
        records = json.loads((out / "metrics.json").read_text())["views"]
        self.assertNotEqual(records[0]["cpu_sha256"], records[1]["cpu_sha256"])
        self.assertEqual(records[1]["patches"], 1)
        self.assertLessEqual(records[1]["peak_error"], 1)
        (source / "base/events.jsonl").write_text("")
        with self.assertRaisesRegex(ValueError, "base project"):
            build(source, self.path / "next")
        self.assertFalse((self.path / "next").exists())
