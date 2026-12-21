import json
import math
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from painted_skin import guides, project, series, svg


def layout(bindings):
    return dict(format=1, bindings=bindings)


def link(*ids, **kw):
    return dict(guide="a", strokes=list(ids), **kw)


def curve(d):
    return {"a": svg.path(d)}


def sheet(d):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 90"><path id="a" d="{d}"/></svg>'
    )


def stroke(uid, pts):
    return dict(
        op="stroke",
        id=uid,
        layer="ink",
        preset="taper",
        diameter_px=8,
        color="#7faeba",
        control_points=pts,
        stage="ink",
        intent="eye contour",
    )


def fixture():
    return [
        dict(op="layer.create", id="ink-layer", layer="ink"),
        stroke("lash", [[12, 14, 0.4, 0], [40, 20, 0.9, 180], [105, 22, 0.14, 500]]),
        stroke("tip", [[40, 20, 0.6], [42, 12, 0.85], [60, 4, 0.09]]),
        stroke("rest", [[80, 18, 0.25], [91, 30, 0.8], [98, 40, 0.3]]),
    ]


class EditTests(unittest.TestCase):
    def setUp(self):
        self.events = fixture()
        self.rest = curve("M10 20 H100")
        self.spec = layout([link("lash"), link("tip", anchor=0)])
        self.rig = guides.Rig(self.events, self.rest, self.spec)
        self.move = curve("M15 25 H105")
        self.bend = curve("M10 20C29 3 70 12 100 20")

    def test_noop_and_translation(self):
        snapshot = deepcopy(self.events)
        result, plan = self.rig.transfer(self.rest)
        self.assertEqual(plan, [])
        self.assertEqual(result, self.events)
        result, plan = self.rig.transfer(self.move)
        self.assertEqual([e["id"] for e in plan], ["lash", "tip"])
        self.assertEqual(series.verify_branch(self.events, plan), result)
        self.assertEqual(result[-1], self.events[-1])
        self.assertEqual(self.events, snapshot)
        self.assertEqual(
            result[1]["control_points"],
            [[17, 19, 0.4, 0], [45, 25, 0.9, 180], [110, 27, 0.14, 500]],
        )
        for row in plan:
            self.assertEqual(set(row["values"]), {"control_points"})

    def test_root_and_weighted_follow(self):
        result, _ = self.rig.transfer(self.bend)
        tip = result[2]["control_points"]
        self.assertEqual(tip[0][:2], result[1]["control_points"][1][:2])
        for i, j in ((0, 1), (0, 2), (1, 2)):
            old = fixture()[2]["control_points"]
            self.assertLess(
                abs(math.dist(tip[i][:2], tip[j][:2]) - math.dist(old[i][:2], old[j][:2])), 0.002
            )
        rig = guides.Rig(self.events, self.rest, layout([link("lash", weights=[0, 0.5, 1])]))
        res, plan = rig.transfer(self.move)
        self.assertEqual(len(plan), 1)
        self.assertEqual(
            res[1]["control_points"],
            [[12, 14, 0.4, 0], [42.5, 22.5, 0.9, 180], [110, 27, 0.14, 500]],
        )

    def test_rebase_undo_and_competing_edits(self):
        into = deepcopy(self.events)
        into[1]["control_points"][0][2] = 0.81
        into[2]["color"] = "#28a1d3"
        into[3]["diameter_px"] = 7
        into[1:] = reversed(into[1:])
        bent, _ = self.rig.transfer(self.bend, onto=into)
        self.assertEqual(bent[3]["control_points"][0][2], 0.81)
        self.assertEqual(bent[2]["color"], into[2]["color"])
        undo, _ = self.rig.transfer(self.rest, onto=bent, previous=self.bend)
        self.assertEqual(undo, into)
        direct, _ = self.rig.transfer(self.move, onto=into)
        twice, _ = self.rig.transfer(self.move, onto=bent, previous=self.bend)
        self.assertEqual(direct, twice)
        self.assertEqual(self.rig.transfer(self.move, onto=twice)[1], [])
        bent[3]["control_points"][0][0] += 1
        for previous in (None, self.bend):
            with self.assertRaisesRegex(ValueError, "conflict"):
                self.rig.transfer(self.move, onto=bent, previous=previous)
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.rig.transfer(self.bend, onto=self.events[0:2])

    def test_other_guide_and_pinned_points_preserve_hand_edits(self):
        rest = dict(self.rest, b=svg.path("M20 16 H60"))
        rig = guides.Rig(
            self.events,
            rest,
            layout([link("lash", weights=[0, 1, 1]), dict(guide="b", strokes=["tip"])]),
        )
        local = deepcopy(self.events)
        local[1]["control_points"][0][1] = 9
        local[2]["control_points"][1][0] = 52
        local[1]["layer"] = "other"
        local.insert(1, dict(op="layer.create", id="other-layer", layer="other"))
        out, plan = rig.transfer(dict(rest, **self.move), onto=local)
        self.assertEqual(len(plan), 1)
        self.assertEqual(out[2]["layer"], "other")
        self.assertEqual(out[2]["control_points"][0], local[2]["control_points"][0])
        self.assertEqual(out[2]["control_points"][1][:2], [45, 25])
        self.assertEqual(out[3], local[3])
        project.compile_score(out, (120, 90))
        local[2]["control_points"].pop()
        with self.assertRaisesRegex(ValueError, "binding conflict"):
            rig.transfer(dict(rest, **self.move), onto=local)

    def test_reject_bad_bindings_and_shape_changes(self):
        for items in (
            [],
            [link("ink-layer")],
            [link("x")],
            [link("lash"), link("lash")],
            [link("lash", anchor=4)],
            [link("lash", weight=-1)],
            [link("tip", weight=True)],
            [link("tip", weights=[1, 0])],
            [link("tip", weight=0.4, anchor=0)],
            [link("tip", color="red")],
            [dict(guide="none", strokes=["lash"])],
        ):
            with self.subTest(items=items), self.assertRaises(ValueError):
                guides.Rig(self.events, self.rest, layout(items))
        for changed in (
            curve("M100 20H10"),
            curve("M10 20H100Z"),
            {},
            {"a": svg.Ellipse(22, 40, 9, 4)},
        ):
            with self.assertRaises(ValueError):
                self.rig.transfer(changed)

    def test_closed_winding_is_preserved_for_grafts(self):
        rest = curve("M0 0H80V90H0Z")
        rig = guides.Rig(self.events, rest, self.spec)
        with self.assertRaisesRegex(ValueError, "direction"):
            rig.transfer(curve("M0 0V90H80V0Z"))
        result, plan = rig.transfer(curve("M0 0H86V90H0Z"))
        self.assertTrue(plan)
        self.assertEqual(result[-1], self.events[-1])

    def test_cli_output_is_a_normal_revision_and_rejects_collisions(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            project.save(root / "base", (120, 90), self.events)
            rest = root / "rest.svg"
            target = root / "new.svg"
            rest.write_text(sheet("M10 20 H100"))
            target.write_text(sheet("M15 25 H105"))
            project.write_json(root / "links.json", self.spec)
            args = (root / "base", rest, root / "links.json", target)
            out = root / "edited"
            summary = guides.apply(*args, out)
            self.assertEqual(summary["changed"], 2)
            self.assertEqual(summary["fields"], dict(control_points=2))
            self.assertEqual(
                json.loads((out / "parent.json").read_text())["events.jsonl"],
                project.digest(root / "base/events.jsonl"),
            )
            project.revise(root / "base", out / "plan.json", root / "other")
            self.assertEqual(project.load(out), project.load(root / "other"))
            with self.assertRaises(FileExistsError):
                guides.apply(*args, out)
            guides.apply(
                root / "base",
                rest,
                root / "links.json",
                rest,
                root / "undo",
                onto=out,
                previous=target,
            )
            self.assertEqual(project.load(root / "undo"), project.load(root / "base"))
            target.write_text(sheet("M9999 10 H10100"))
            with self.assertRaises(ValueError):
                guides.apply(*args, root / "bad")
            self.assertFalse((root / "bad").exists())
