import unittest
from pathlib import Path

from painted_skin import film
from src.engine import Canvas
import numpy as np


HARBOR = Path(__file__).resolve().parents[1] / "examples/harbor"


class FilmTests(unittest.TestCase):
    def test_boundaries_and_duration(self):
        pens = [{"id": str(i), "samples": [0] * n} for i, n in enumerate([2, 10, 6])]
        cues = [("1", 3, "甲", "一"), ("2", 2, "乙", "二")]
        result = film.schedule(pens, cues)
        self.assertEqual([row[1] for row in result], ["甲", "甲", "乙"])
        self.assertEqual(sum(row[0] for row in result[:2]), 3 * film.FPS)
        self.assertEqual(result[-1][0], 2 * film.FPS)
        for bad in (cues[:1], cues[::-1], [("3", 1, "甲", "一")], [("2", 0.01, "甲", "一")]):
            with self.assertRaises(ValueError):
                film.schedule(pens, bad)

    def test_full_canvas_and_unobstructed_finish(self):
        from PIL import Image

        layout = film.Layout((600, 340))
        self.assertEqual((layout.w, layout.h), (1906, 1080))
        art = Image.new("RGB", (layout.w, layout.h), "#de7623")
        finish = layout.clean(art)
        self.assertEqual(finish.size, (1920, 1080))
        self.assertEqual(finish.crop((7, 0, 1913, 1080)).tobytes(), art.tobytes())

    def test_settings_keep_native_units(self):
        e = dict(preset="taper", diameter_px=3.2, color="#f2aa7e", opacity=0.96, hardness=0.3)
        self.assertEqual(
            film.brush_settings(e, None),
            [("直径", "3.2 px"), ("", "#F2AA7E"), ("不透明度", "96%"), ("硬度", "30%")],
        )
        blur = dict(preset="blur", diameter_px=20, strength=0.7, blur_radius_px=3)
        self.assertEqual(
            film.brush_settings(blur, None),
            [("直径", "20 px"), ("半径", "3 px"), ("强度", "70%"), ("硬度", "15%")],
        )

    def test_offline_player_escapes_script_text(self):
        page = film.html_player("</script><script>1</script>", [])
        self.assertNotIn("</script><script>", page)
        for token in ("__DATA__", "__MOVIE__", "__FONT__"):
            self.assertNotIn(token, page)

    def test_pressure_track_matches_replay(self):
        size = (64, 64)
        events = [
            dict(op="layer.create", id="base", layer="paper"),
            dict(
                op="stroke",
                id="s1",
                layer="paper",
                preset="taper",
                color="#ed9076",
                diameter_px=3,
                control_points=[[1, 8, 0.1], [26, 24, 0.6], [45, 49, 1]],
            ),
        ]
        score, notes, _ = film.project.compile_score(events, size)
        track = []
        stream = film.frames(
            "test", size, score, notes, ["paint"], [(10, "title", "reason")], track
        )
        self.assertEqual(sum(1 for _ in stream), 10 + 3 * film.FPS)
        self.assertEqual(track[0]["start"], 0)
        self.assertEqual(track[0]["why"], "reason")
        self.assertEqual(len(track[0]["pressure"]), 10 + 3 * film.FPS)
        self.assertGreater(max(track[0]["pressure"]), 50)
        self.assertEqual(track[0]["pressure"][-3 * film.FPS :], [0] * (3 * film.FPS))

    def test_intermediate_frames_keep_final_pixels(self):
        _, size, score, notes, stages, plan = film.load(HARBOR, HARBOR / "film.json")
        self.assertEqual(len(stages), 5)
        self.assertEqual(len(plan), 46)
        partial = []
        with Canvas(*size) as streamed, Canvas(*size) as original:
            i = 0
            for event in score:
                original.apply_event(event)
                if event["op"] != "stroke":
                    streamed.apply_event(event)
                    continue
                count = plan[i][0]
                for changed, sample, fraction in film.stroke_frames(streamed, event, count, size):
                    if not i and changed:
                        partial.append(streamed.export_layer(event["layer"])[:, :, 3].mean())
                self.assertEqual(fraction, 1)
                self.assertEqual(sample, event["samples"][-1])
                i += 1
            self.assertTrue(any(0 < a < 255 for a in partial))
            np.testing.assert_array_equal(streamed.composite(), original.composite())
