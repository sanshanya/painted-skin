#!/usr/bin/env python3
"""Cold replay CLI: draw an event log from blank libmypaint surfaces and hash it.

Examples
  python3 replay/replay.py --events runs/B0/events.jsonl --out replay/B0.png
  PYTHONHASHSEED=1 python3 replay/replay.py --events runs/B0/events.jsonl --out replay/B0_seed1.png
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.engine import read_events_jsonl, replay_events  # noqa: E402
from PIL import Image  # noqa: E402


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, default=647)
    ap.add_argument("--height", type=int, default=1410)
    ap.add_argument("--origin", nargs=2, type=float, default=[1080.0, 120.0])
    ap.add_argument("--background", default=None)
    ap.add_argument("--report", default=None)
    args = ap.parse_args()
    events_path = Path(args.events)
    events = read_events_jsonl(events_path)
    t0 = time.time()
    rgba = replay_events(args.width, args.height, (args.origin[0], args.origin[1]), events, background=args.background)
    elapsed = time.time() - t0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(out)
    # verify PNG round-trip is byte-identical to the RGBA buffer
    decoded = Image.open(out).convert("RGBA").tobytes()
    report = {
        "events": str(events_path),
        "events_sha256": sha256_file(events_path),
        "out": str(out),
        "width": args.width,
        "height": args.height,
        "origin": args.origin,
        "rgba_sha256": hashlib.sha256(rgba.tobytes()).hexdigest(),
        "png_sha256": sha256_file(out),
        "png_roundtrip_ok": decoded == rgba.tobytes(),
        "n_events": len(events),
        "n_strokes": sum(1 for e in events if e.get("op") == "stroke"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "py_hash_seed": os.environ.get("PYTHONHASHSEED", "<unset>"),
        "replay_seconds": round(elapsed, 3),
        "libmypaint": subprocess.run(["shasum", "-a", "256", "/opt/homebrew/opt/libmypaint/lib/libmypaint.0.dylib"],
                                     capture_output=True, text=True).stdout.split()[0],
    }
    rp = Path(args.report) if args.report else out.with_suffix(".replay.json")
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
