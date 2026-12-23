import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from painted_skin import project
from painted_skin.analysis.compare import rescore
from painted_skin.analysis.report import build_report

ROOT = Path(__file__).resolve().parents[1]
HARBOR = ROOT / "examples/harbor"


class ProjectTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name)

    def cli(self, *args, seed="0"):
        subprocess.run(
            [sys.executable, "-B", "-m", "painted_skin", *args],
            cwd=ROOT,
            check=True,
            capture_output=True,
            env=dict(os.environ, PYTHONHASHSEED=seed),
        )

    def test_two_process_replays_match(self):
        for seed in ("0", "1"):
            self.cli("render", HARBOR, self.tmp / seed, seed=seed)
        self.assertEqual(
            (self.tmp / "0/final.png").read_bytes(), (self.tmp / "1/final.png").read_bytes()
        )

    def test_init_uses_size_only_and_allows_large_coordinates(self):
        ref = self.tmp / "private.png"
        Image.new("RGB", (3035, 57), "red").save(ref)
        base = self.tmp / "blank"
        self.cli("init", base, "--reference", ref)
        self.assertNotIn(str(ref), (base / "canvas.json").read_text())
        ref.unlink()
        with (base / "events.jsonl").open("a") as f:
            print(
                json.dumps(
                    dict(
                        op="stroke",
                        id="sun",
                        layer="paint",
                        preset="taper",
                        color="#313141",
                        diameter_px=11,
                        control_points=[[2900, 12, 0.3], [2960, 26, 0.97]],
                    )
                ),
                file=f,
            )
        self.cli("render", base, self.tmp / "image")
        with Image.open(self.tmp / "image/final.png") as im:
            self.assertEqual(im.size, (3035, 57))
            self.assertEqual(im.getpixel((0, 0))[3], 0)
            self.assertGreater(im.getbbox()[0], 2800)
        with self.assertRaises(FileExistsError):
            project.render(base, self.tmp / "image")

    def test_in_memory_edits_isolate_parent_and_plan_even_on_failure(self):
        original = [dict(id="a", op="stroke", control_points=[[1, 2, 1]])]
        plan = [
            dict(op="insert", after="a", event=dict(id="b", op="stroke")),
            dict(op="patch", id="b", values=dict(control_points=[[4, 5, 1]])),
            dict(op="move", id="b", after=None),
        ]
        result = project.apply_plan(original, plan)
        self.assertEqual([e["id"] for e in result], ["b", "a"])
        for e in result:
            e["control_points"][0][0] = 15
        self.assertEqual(original[0]["control_points"][0][0], 1)
        self.assertEqual(plan[1]["values"]["control_points"][0][0], 4)
        self.assertNotIn("control_points", plan[0]["event"])
        with self.assertRaisesRegex(ValueError, "unknown"):
            project.apply_plan(original, [dict(op="delete", id="a"), dict(op="delete", id="a")])
        self.assertEqual(len(original), 1)

    def test_revise_omit_and_fixed_positions(self):
        draft, done, variant, scan = [self.tmp / k for k in ("draft", "done", "v2", "scan")]
        base = project.digest(HARBOR / "events.jsonl")
        old = project.render(HARBOR, draft, snapshots=True)
        self.assertEqual(old["rendered"], 42)
        project.revise(HARBOR, HARBOR / "finish.json", variant)
        result = project.render(variant, done)
        self.assertEqual(result["rendered"], 46)
        self.assertEqual(base, project.digest(HARBOR / "events.jsonl"))
        with (
            Image.open(done / "final.png") as actual,
            Image.open(HARBOR / "finished.png") as expected,
        ):
            np.testing.assert_array_equal(actual, expected)
        report = build_report(
            done / "final.png",
            draft / "final.png",
            scan,
            project=HARBOR,
            probes=["hull"],
            checkpoints=[draft / f"stage-0{i}.png" for i in range(1, 4)],
        )
        self.assertTrue(any(q["influence"] for q in report["findings"]))
        self.assertTrue((scan / "full.html").exists())
        self.assertTrue((scan / "stages.png").exists())
        check = rescore(
            scan / "batch.jsonl",
            done / "final.png",
            draft / "final.png",
            done / "final.png",
            self.tmp / "delta.json",
        )
        self.assertEqual(check["mae"][1], 0)
        self.assertGreater(check["mae"][0], 0)
        self.assertEqual(check["summary"]["all"]["15"]["after"], 0)
        with (done / "order.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        first = {}
        for row in rows:
            first.setdefault((row["stage"], row["layer"]), row["lift_in_stage_layer_px"])
        self.assertEqual(set(first.values()), {""})

    def test_insert_move_delete_and_bad_plan(self):
        plan = self.tmp / "plan.json"
        new = self.tmp / "v2"
        project.write_json(
            plan, [dict(op="move", id="bird", after="air"), dict(op="delete", id="shadow")]
        )
        project.revise(HARBOR, plan, new)
        self.assertNotIn("shadow", [e["id"] for e in project.load(new)[1]])
        self.assertEqual(project.render(new, self.tmp / "until", until="paper")["rendered"], 1)
        for op in [
            dict(op="move", id="bird", after="absent"),
            dict(op="patch", id="hull", values={"samples": []}),
            dict(op="insert", after="mast", event={"id": "mast"}),
            dict(op="patch", id="bird", values={"layer": "nonexistent"}),
        ]:
            project.write_json(plan, [op])
            with self.assertRaises(ValueError):
                project.revise(HARBOR, plan, self.tmp / "invalid")
            self.assertFalse((self.tmp / "invalid").exists())

    def test_omission_must_match_actual_candidate(self):
        with self.assertRaisesRegex(ValueError, "complete project replay"):
            build_report(
                HARBOR / "finished.png",
                HARBOR / "finished.png",
                self.tmp / "invalid",
                project=HARBOR,
                probes=["hull"],
            )
