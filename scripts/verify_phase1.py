#!/usr/bin/env python3
"""One-command verification for Phase 1 (M0–M1). Writes verification_report.json."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from src.engine import read_events_jsonl, replay_events  # noqa: E402

REPORT = {}
TMP = Path(tempfile.mkdtemp(prefix="verify_phase1_"))


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(cmd, env=None, timeout=900):
    t = time.time()
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=env, timeout=timeout)
    return {"cmd": " ".join(str(x) for x in cmd), "exit": p.returncode, "seconds": round(time.time() - t, 2),
            "stdout_tail": p.stdout[-1500:], "stderr_tail": p.stderr[-1500:]}


def main():
    REPORT["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    # 1) unit tests
    ut = run([sys.executable, "-m", "unittest", "tests.test_m0"], timeout=300)
    REPORT["unit_tests"] = {"exit": ut["exit"], "seconds": ut["seconds"], "stdout_tail": ut["stdout_tail"], "stderr_tail": ut["stderr_tail"]}
    print("unit tests exit", ut["exit"], ut["stderr_tail"][-200:])

    # 2) two cold replays with different hash seeds
    seeds = {}
    for seed in ("0", "1"):
        out = TMP / f"B0_seed{seed}.png"
        rep = TMP / f"B0_seed{seed}.json"
        env = dict(os.environ, PYTHONHASHSEED=seed)
        r = run([sys.executable, "replay/replay.py", "--events", "runs/B0/events.jsonl", "--out", str(out), "--report", str(rep)], env=env)
        j = json.loads(rep.read_text()) if rep.exists() else {}
        seeds[seed] = {"exit": r["exit"], "report": j, "png_sha256": sha256(out) if out.exists() else None,
                       "rgba_sha256": j.get("rgba_sha256"), "png_bytes": out.stat().st_size if out.exists() else None}
    rr = json.loads((ROOT / "replay" / "report.json").read_text())
    seeds_ok = (seeds["0"]["rgba_sha256"] == seeds["1"]["rgba_sha256"] == rr["rgba_sha256"])
    png_bytes_ok = (seeds["0"]["png_sha256"] == seeds["1"]["png_sha256"] == sha256(ROOT / "runs" / "B0" / "final.png"))
    REPORT["cold_replay"] = {"seeds": {k: {"exit": v["exit"], "rgba_sha256": v["rgba_sha256"], "png_sha256": v["png_sha256"]} for k, v in seeds.items()},
                             "report_json_rgba_sha256": rr["rgba_sha256"], "report_json_png_sha256": rr["png_sha256"],
                             "events_sha256": rr["events_sha256"], "rgba_identical_across_seeds": seeds_ok,
                             "png_identical_to_B0_final": png_bytes_ok, "replay_seconds": rr.get("replay_seconds")}
    print("cold replay identical:", seeds_ok, "png==final:", png_bytes_ok)

    # 3) variants: re-render each from events and compare to final.png; recompute metrics
    import make_variants as mv
    base = np.asarray(Image.open(ROOT / "runs" / "B0" / "final.png").convert("RGBA"))
    variant_checks = {}
    for name in ("A", "B", "AB"):
        ev = read_events_jsonl(ROOT / "runs" / name / "events.jsonl")
        rgba = replay_events(mv.W, mv.H, mv.ORIGIN, ev)
        saved = np.asarray(Image.open(ROOT / "runs" / name / "final.png").convert("RGBA"))
        variant_checks[name] = {"events": len(ev), "strokes": sum(1 for e in ev if e.get("op") == "stroke"),
                                "replay_equals_final": bool(np.array_equal(rgba, saved)),
                                "final_sha256": sha256(ROOT / "runs" / name / "final.png")}
    REPORT["variants"] = variant_checks
    print("variants:", {k: v["replay_equals_final"] for k, v in variant_checks.items()})

    # 4) videos
    vids = {}
    for name in ("lesson.mp4", "comparison.mp4", "comparison_A.mp4"):
        p = ROOT / name
        if not p.exists():
            vids[name] = {"exists": False}
            continue
        pr = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                  "stream=codec_name,profile,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames,duration,bit_rate:format=duration,size", "-of", "json", str(p)], timeout=120)
        meta = json.loads(pr["stdout_tail"]) if pr["stdout_tail"].strip() else {}
        st = (meta.get("streams") or [{}])[0]
        vids[name] = {"exists": True, "sha256": sha256(p), "bytes": p.stat().st_size,
                      "codec": st.get("codec_name"), "profile": st.get("profile"), "width": st.get("width"), "height": st.get("height"),
                      "pix_fmt": st.get("pix_fmt"), "r_frame_rate": st.get("r_frame_rate"), "avg_frame_rate": st.get("avg_frame_rate"),
                      "nb_frames": st.get("nb_frames"), "duration_s": float(st.get("duration", 0) or 0),
                      "bit_rate": st.get("bit_rate"), "ffprobe_exit": pr["exit"]}
    REPORT["videos"] = vids

    # 4a) lesson last frame: raw canvas == runs/B0/final.png; decoded video last frame vs HUD-composited last frame
    try:
        lc = np.asarray(Image.open(ROOT / "checkpoints" / "lesson_last_canvas.png").convert("RGBA"))
        b0 = np.asarray(Image.open(ROOT / "runs" / "B0" / "final.png").convert("RGBA"))
        raw_diff = np.abs(lc.astype(np.int16) - b0.astype(np.int16))
        last_raw_ok = bool(raw_diff.max() <= 1)
        last_png = TMP / "lesson_last_decoded.png"
        r = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-sseof", "-0.2", "-i", str(ROOT / "lesson.mp4"), "-frames:v", "1", str(last_png)], timeout=180)
        dec = np.asarray(Image.open(last_png).convert("RGB")).astype(np.float32) if last_png.exists() else None
        # compare decoded last frame central canvas region with resized B0 final
        import cv2
        canvas_rgb = np.asarray(Image.open(ROOT / "runs" / "B0" / "final.png").convert("RGB").resize((826, 1800), Image.LANCZOS)).astype(np.float32)
        region = dec[70:70 + 1800, 127:127 + 826] if dec is not None else None
        mae = float(np.abs(region - canvas_rgb).mean() / 255.0) if region is not None else None
        # HUD pixels differ; restrict to central 70% area to avoid HUD overlays
        inner_mae = float(np.abs(region[180:1600, 40:786] - canvas_rgb[180:1600, 40:786]).mean() / 255.0) if region is not None else None
        REPORT["lesson_last_frame"] = {"raw_canvas_equals_B0_final": last_raw_ok, "raw_max_abs_diff_8bit": int(raw_diff.max()),
                                        "raw_nonzero_values": int(np.count_nonzero(raw_diff)), "ffmpeg_extract_exit": r["exit"],
                                        "decoded_exists": last_png.exists(), "decoded_canvas_region_mae": mae,
                                        "decoded_inner_region_mae": inner_mae,
                                        "note": "有损 H.264；内区避开 HUD 叠加与进度条，仅作一致性证据"}
        print("lesson last frame raw ok:", last_raw_ok, "decoded inner mae:", inner_mae)
    except Exception as e:
        REPORT["lesson_last_frame"] = {"error": repr(e)}

    # 4b) comparison pause frame
    try:
        REPORT["comparison_pause"] = {name: {"exists": (ROOT / "checkpoints" / name).exists(), "sha256": sha256(ROOT / "checkpoints" / name) if (ROOT / "checkpoints" / name).exists() else None} for name in ("comparison_pause.png", "comparison_A_pause.png")}
    except Exception as e:
        REPORT["comparison_pause"] = {"error": repr(e)}

    # 5) metrics.csv consistency with events
    import csv
    rows = {r["version"]: r for r in csv.DictReader(open(ROOT / "metrics.csv"))}
    mchecks = {}
    for name in ("B0", "A", "B", "AB"):
        ev = read_events_jsonl(ROOT / "runs" / name / "events.jsonl")
        c = mv.cost_metrics(ev)
        mchecks[name] = {"csv_N": int(rows[name]["N"]), "events_N": c["N"], "csv_K": int(rows[name]["K"]), "events_K": c["K"],
                         "csv_T_ms": float(rows[name]["T_ms"]), "events_T_ms": c["T_ms"], "match": int(rows[name]["N"]) == c["N"] and int(rows[name]["K"]) == c["K"] and abs(float(rows[name]["T_ms"]) - c["T_ms"]) < 0.2}
    REPORT["metrics_consistency"] = mchecks
    # gate evaluation
    base_m = rows["B0"]
    gates = {}
    for name in ("A", "B", "AB"):
        m = rows[name]
        ratios = {k: round(float(m[k]) / float(base_m[k]), 4) for k in ("N", "K", "L_px", "T_ms")}
        max_roi = max(float(m[k + "_mae"]) for k in mv.ROIS)
        pass_all = (int(m["N"]) <= int(base_m["N"]) - 1 and all(ratios[k] <= 1.10 for k in ("K", "L_px", "T_ms")))
        pass_mae = (float(m["rgb_mae"]) <= 0.002 and float(m["thumb_gray_mae"]) <= 0.002 and max_roi <= 0.002 and float(m["anchor_delta_max_px"]) <= 1.55)
        gates[name] = {"ratios_vs_B0": ratios, "max_roi_mae": round(max_roi, 6), "action_gate": pass_all, "protection_gate": pass_mae, "pass": pass_all and pass_mae}
    REPORT["gates"] = gates
    print("gates:", gates)

    # 6) reviews
    revs = {}
    for fn in ("alignment_review.json", "detail_review.json"):
        p = ROOT / "reviews" / fn
        if p.exists():
            try:
                j = json.loads(p.read_text())
                revs[fn] = {"exists": True, "verdict": j.get("verdict"), "reviewer_id": j.get("reviewer_id"), "sha256": sha256(p), "findings": len(j.get("findings", []))}
            except Exception as e:
                revs[fn] = {"exists": True, "parse_error": repr(e)}
        else:
            revs[fn] = {"exists": False}
    REPORT["reviews"] = revs

    REPORT["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (ROOT / "verification_report.json").write_text(json.dumps(REPORT, ensure_ascii=False, indent=2) + "\n")
    ok = (ut["exit"] == 0 and seeds_ok and png_bytes_ok and all(v["replay_equals_final"] for v in variant_checks.values())
          and all(m["match"] for m in mchecks.values()) and any(g["pass"] for g in gates.values())
          and REPORT.get("lesson_last_frame", {}).get("raw_canvas_equals_B0_final") is True)
    print("VERIFY", "PASS" if ok else "FAIL", "-> verification_report.json")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
