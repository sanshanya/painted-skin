"""Independent post-render check. No comparison images enter the preview worker."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def compare(preview, cpu, cpu_omit):
    frames = [
        Image.open(path) for path in (preview / "preview.png", preview / "omit.png", cpu, cpu_omit)
    ]
    try:
        size = frames[0].size
        if any(i.size != size or i.mode != "RGBA" for i in frames):
            raise ValueError("expected four aligned RGBA images")
        width, height = size
        histograms = np.zeros((4, 256), dtype=np.int64)
        mask_diff = effect_diff = 0
        for y in range(0, height, 128):
            box = (0, y, width, min(y + 128, height))
            a, b, c, d = [np.asarray(im.crop(box), dtype=np.int16) for im in frames]
            gpu_effect, cpu_effect = a - b, c - d
            effect_diff += int(np.any(gpu_effect != cpu_effect, axis=2).sum())
            mask_diff += int((np.any(a != b, axis=2) != np.any(c != d, axis=2)).sum())
            for hist, delta in zip(histograms, (a - c, b - d, gpu_effect, cpu_effect)):
                m = np.abs(delta).max(axis=2)
                hist += np.bincount(m.ravel(), minlength=256)
        report = dict(
            image_size=list(size),
            channels="RGBA",
            difference_metric="pixelwise maximum absolute channel delta",
            omission_mask_disagreements=mask_diff,
            signed_omission_effect_disagreements=effect_diff,
        )
        names = ("gpu_vs_cpu", "gpu_omit_vs_cpu_omit", "gpu_vs_gpu_omit", "cpu_vs_cpu_omit")
        for name, hist in zip(names, histograms):
            report[name] = {str(k): int(hist[k]) for k in np.flatnonzero(hist)}
        return report
    finally:
        for frame in frames:
            frame.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preview", type=Path)
    parser.add_argument("cpu", type=Path)
    parser.add_argument("cpu_omit", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.preview, args.cpu, args.cpu_omit), indent=2))
