import base64
import io
import unittest
import zipfile

import numpy as np
from PIL import Image

from painted_skin import studio


def pixels(data):
    return np.array(Image.open(io.BytesIO(base64.b64decode(data.split(",")[1]))))


class StudioTests(unittest.TestCase):
    def test_blank_and_hidden_layers(self):
        events = [dict(op="layer.create", layer="水", id="w", visible=False)]
        data = dict(events=events, size=[150, 130])
        doc = studio.unpack(studio.archive(data))
        self.assertEqual(doc, data)
        frame = studio.frame(dict(doc, thumbs=True))
        self.assertEqual(len(frame["thumbs"]), 1)
        self.assertFalse(pixels(frame["image"]).any())
        self.assertFalse(frame["layers"][0]["visible"])

    def test_portable_early_revision(self):
        data = studio.read_painting(None)
        initial = studio.frame(dict(data, thumbs=True))
        self.assertEqual(len(initial["thumbs"]), 5)
        end = initial["thumbs"][1]["end"]
        original = data["events"].copy()
        stroke = dict(
            op="stroke",
            id="new",
            layer="hills",
            stage="远岸",
            preset="taper",
            diameter_px=8,
            color="#141111",
            control_points=[[21, 32, 0.6], [88, 71, 0.8]],
        )
        data["events"].insert(end, stroke)
        blob = studio.archive(dict(data, ref=initial["image"]))
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            self.assertEqual(set(z.namelist()), {"canvas.json", "events.jsonl"})
        doc = studio.unpack(blob)
        self.assertEqual(doc["events"][end + 1 :], original[end:])
        self.assertNotEqual(studio.frame(doc)["image"], initial["image"])
        self.assertEqual(
            studio.frame(dict(doc, end=end))["image"],
            studio.frame(dict(data, events=original, end=end))["image"],
        )
        self.assertEqual(studio.frame(dict(data, events=original))["image"], initial["image"])

    def test_rejects_external_pigment_and_invalid_position(self):
        data = studio.read_painting(None)
        with self.assertRaises(ValueError):
            studio.frame(dict(data, end=0))
        data["events"][1]["image"] = "forbidden"
        with self.assertRaises(ValueError):
            studio.archive(data)

    def test_review_is_independent(self):
        data = studio.read_painting(None)
        final = studio.frame(data)["image"]
        early = studio.frame(dict(data, end=6))["image"]
        report = studio.review(dict(ref=final, image=early, stage="finish"))
        self.assertGreater(report["mae"], 0)
        self.assertTrue(report["sites"])
        self.assertTrue(report["sites"][0]["label"])
        self.assertEqual(studio.frame(dict(data, ref=early))["image"], final)
