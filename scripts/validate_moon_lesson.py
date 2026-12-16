#!/usr/bin/env python3
"""Validate the rendered Moon lesson videos against the source final PNGs."""
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render_moon_strokes as m  # noqa: E402


def diff_stats(a, b):
    a = np.asarray(a.convert("RGB") if hasattr(a, "convert") else a).astype(np.int16)
    b = np.asarray(b.convert("RGB") if hasattr(b, "convert") else b).astype(np.int16)
    d = np.abs(a - b)
    return {
        "max_abs": int(d.max()),
        "mean_abs": float(d.mean()),
        "pixels_different": float(np.any(d > 0, axis=-1).mean()),
        "pixels_gt_2": float(np.any(d > 2, axis=-1).mean()),
    }


def main():
    t0 = time.time()
    ctx = m.build_revision_context()
    out = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S %Z"), "latest": m.LATEST,
           "versions": ctx["versions"], "operation_count": len(ctx["ops"]),
           "stroke_count_latest": sum(len(v) for v in ctx["targets"][m.LATEST].values())}
    # Replay the full-video renderer to the end and compare its final canvas.
    renderer, timeline, *_ = m.build_full_context()
    out["full"] = {"frames": timeline.n_frames, "timeline_seconds": round(timeline.total, 3),
                   "strokes": len(renderer.strokes), "latest": m.LATEST}
    renderer.advance(renderer.t_end)
    arr = np.asarray(renderer.full_image(renderer.t_end))
    ref = Image.open(ROOT / "runs" / ("Moon_" + m.LATEST) / "final.png").convert("RGB")
    out["full"]["final_renderer_vs_source_final"] = diff_stats(arr, ref)
    renderer.close()
    # Revisions: reconstruct R58 and latest directly from layer targets.
    rr = m.RevisionRenderer(ctx["creates"], ctx["base_updates"])
    for ver in ("R58", ctx["latest"]):
        for lid in rr.order:
            rr.rebuild_layer(lid, ctx["targets"][ver].get(lid, []))
        arr = np.asarray(rr.full_image())
        ref = Image.open(ROOT / "runs" / ("Moon_" + ver) / "final.png").convert("RGB")
        out.setdefault("revisions", {})[ver] = diff_stats(arr, ref)
    rr.close()
    # Video metadata for whatever has finished.
    out["videos"] = {}
    for label, name in (("full", f"moon_{m.LATEST}_full_strokes_1080p.mp4"),
                        ("revisions", f"moon_R58_to_{m.LATEST}_revisions_1080p.mp4")):
        for base in (ROOT, ROOT / "video"):
            p = base / name
            if p.exists():
                info = m.video_checks(p)
                info["sha256"] = m.sha256_file(p)
                info["path"] = str(p)
                out["videos"][label] = info
                break
    for f in ("full_render_info.json", "revision_render_info.json"):
        p = ROOT / "reports" / "moon_lesson" / f
        if p.exists():
            out[f.replace("_render_info.json", "_render_info")] = json.loads(p.read_text())
    out["validation_seconds"] = round(time.time() - t0, 2)
    dest = ROOT / "reports" / "moon_lesson" / "validation.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
