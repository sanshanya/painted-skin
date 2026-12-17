import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from painted_skin import delivery, film


class DeliveryTests(TestCase):
    def test_chapters_match_video_cues(self):
        root = Path(__file__).resolve().parents[1] / "examples/moon"
        events = [json.loads(line) for line in (root / "events.jsonl").read_text().splitlines()]
        pens = [dict(e, samples=[0]) for e in events if e["op"] == "stroke"]
        doc = json.loads((root / "film.json").read_text())
        self.assertEqual(len(pens), 3696)
        self.assertEqual(len(doc["shots"]), len(doc["cues"]))
        starts = {}
        count = 0
        for n, heading, _ in film.schedule(pens, doc["cues"]):
            starts.setdefault(heading[:3] if heading.startswith("03b") else heading[:2], count)
            count += n
        self.assertEqual(count + doc["closing"][-1], 240 * film.FPS)
        times = [line.split()[0] for line in (root / "chapters.txt").read_text().splitlines()]
        self.assertEqual(
            [sum(int(v) * u for v, u in zip(t.split(":"), (60, 1))) * film.FPS for t in times],
            [starts[k] for k in ("01", "03b", "04", "06", "08", "09", "13", "16")],
        )

    @patch("painted_skin.delivery.subprocess.run")
    @patch("painted_skin.delivery.subprocess.check_output")
    def test_audio_crossfade_preserves_constant_level(self, decode, encode):
        decode.return_value = np.full((delivery.RATE, 2), 0.5, dtype="<f4").tobytes()
        delivery.soundtrack(Path("a"), dict(points=[[0, 0], [0.5, 0.5], [1, 1]]), 1, Path("b"))
        pcm = np.frombuffer(encode.call_args.kwargs["input"], dtype="<f4")
        self.assertEqual(len(pcm), delivery.RATE * 2)
        np.testing.assert_allclose(pcm, 0.5)
        for pts in ([[0, 0], [1, 0.9]], [[0, 0], [0.8, 0.1], [1, 1]]):
            with self.assertRaises(ValueError):
                delivery.soundtrack(Path("a"), dict(points=pts), 1, Path("b"))
