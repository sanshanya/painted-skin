"""Assess compression sensitivity without editing, saving or reranking art.

If the reference is JPEG and the candidate is lossless, repeat each local
residual measurement using a temporary encode/decode with the reference's
quantisation tables and subsampling. This cannot recover a pre-JPEG source.
"""

import hashlib
import io
import json
from collections import Counter

import numpy as np
from PIL import Image, JpegImagePlugin

from .detector import SCALES, axes, blur, luma, shoulder

LABELS = {"stable": "压缩后仍有差异", "reduced": "压缩后明显减弱", "amplified": "压缩后明显增强"}


def settings(image):
    if image.format != "JPEG" or image.mode != "RGB" or not image.quantization:
        return None
    sampling = JpegImagePlugin.get_sampling(image)
    tables = image.quantization
    if sampling not in (0, 1, 2) or sorted(tables) != list(range(len(tables))):
        return None
    if len(tables) not in (1, 2):
        return None
    return dict(subsampling=sampling, qtables=tables)


def recode(art, params):
    """In-memory diagnostic pair. No encoder quality is estimated or fitted."""
    buf = io.BytesIO()
    Image.fromarray(art).save(buf, "JPEG", **params)
    buf.seek(0)
    with Image.open(buf) as im:
        if settings(im) != params:
            raise ValueError("JPEG encoder changed quantisation or sampling")
        return np.array(im.convert("RGB"))


def compare(doc, ref, art, params):
    probe = recode(art, params)
    rows = doc["findings"] + doc["supplement"]
    if rows:
        left = luma(ref)
        actual = luma(art)
        control = luma(probe)
        for radius, sigma in SCALES:
            here = [q for q in rows if q["radius"] == radius]
            if not here:
                continue
            x, y = np.int32([q["point"] for q in here]).T
            sign = np.float32([q["correction"] for q in here])[:, None]
            a = blur(left, sigma)
            before = shoulder(a - blur(actual, sigma), x, y, radius, sign)[0]
            after = shoulder(a - blur(control, sigma), x, y, radius, sign)[0]
            # Lock the direction with strongest signed residual in the
            # untreated pair, even if a different direction would fit better.
            axis = before.argmax(1)
            ix = np.arange(len(x)), axis
            vectors = axes(radius)
            for q, old, new, direction in zip(here, before[ix], after[ix], axis):
                if old <= 0:
                    raise ValueError("no signed residual at selected point")
                kind = (
                    "reduced" if new < 0.5 * old else "amplified" if new > 1.5 * old else "stable"
                )
                q["codec"] = dict(
                    kind=kind,
                    before=round(float(old), 2),
                    after=round(float(new), 2),
                    axis=vectors[direction].tolist(),
                )

    def counts(entries):
        return dict(Counter(q["codec"]["kind"] for q in entries))

    doc["codec"] = dict(
        subsampling=params["subsampling"],
        tables_sha256=hashlib.sha256(
            json.dumps(params["qtables"], sort_keys=True).encode()
        ).hexdigest(),
        groups=counts(doc["findings"]),
        signals=counts(doc["supplement"]),
        focus=counts(q for q in rows if q["focus"]),
        batch=counts(q for q in rows if q.get("batch")),
    )


def inspect(doc, original, candidate, ref, art):
    with Image.open(original) as im:
        params = settings(im)
    if not params:
        return
    with Image.open(candidate) as im:
        if im.format not in ("PNG", "BMP"):
            return
    compare(doc, ref, art, params)
