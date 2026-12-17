import csv
import json
import tempfile
import unittest
from pathlib import Path

from painted_skin.analysis.strokes import analyze, inspect


def pen(uid, x, layer="ink", **kwargs):
    return (
        dict(
            op="stroke",
            id=uid,
            layer=layer,
            control_points=[[x, 0, 0.2], [x + 10, 0, 0.7]],
            preset="taper",
            color="#112233",
            opacity=1,
            diameter_px=5,
        )
        | kwargs
    )


class StrokesTest(unittest.TestCase):
    def test_same_layer_only(self):
        events = [pen("a", 0), pen("b", 900, "light"), pen("c", 13), pen("d", 800)]
        report, rows = inspect(
            events, {e["id"]: ("finish" if e["id"] == "d" else "ink", "") for e in events}
        )
        self.assertEqual([r["lift"] for r in rows], [None, None, 3, None])
        self.assertEqual(report["summary"]["travel"], 3)
        self.assertIsNone(report["stages"]["finish"]["median_lift"])
        self.assertEqual(rows[2]["previous"], "a")
        self.assertEqual(len(report["join_candidates"]), 1)
        self.assertEqual(report["join_candidates"][0]["pressure_jump"], 0.5)

    def test_filters(self):
        events = [
            pen("a", 0),
            pen("b", 11, color="#ffffff"),
            pen("c", 11, preset="flat"),
            pen("d", 11, opacity=0.4),
            pen("e", 330),
        ]
        report, _ = inspect(events, {e["id"]: ("s", "") for e in events})
        self.assertEqual(report["join_candidates"], [])
        self.assertEqual(report["summary"]["over_300px"], 1)

    def test_export(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "report"
            src = Path(__file__).resolve().parents[1] / "examples" / "harbor"
            analyze(src, out)
            with (out / "strokes.csv").open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            report = json.loads((out / "strokes.json").read_text())
            self.assertEqual(len(rows), report["summary"]["strokes"])
            self.assertGreater(len(rows), 0)
            with self.assertRaises(FileExistsError):
                analyze(src, out)
