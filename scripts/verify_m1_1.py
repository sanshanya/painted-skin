#!/usr/bin/env python3
"""M1.1 verification: four separated acceptances + real cold replay + video probes.

Writes verification_report.json (replaces M1.0 report; M1.0 archived in
archive/m1_0/verification_report.json).  VERIFY PASS is engineering evidence
only and is NOT the same as the G3 painting-quality acceptance.
"""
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

TMP = Path(tempfile.mkdtemp(prefix="verify_m1_1_"))


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(cmd, env=None, timeout=1800):
    t = time.time()
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=env, timeout=timeout)
    return {"cmd": " ".join(str(x) for x in cmd), "exit": p.returncode, "seconds": round(time.time() - t, 2),
            "stdout_tail": p.stdout[-1200:], "stderr_tail": p.stderr[-1200:]}


def ffprobe(path: Path):
    if not path.exists():
        return {"missing": True}
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate,nb_frames,codec_name,pix_fmt,duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    try:
        s = json.loads(p.stdout)["streams"][0]
    except Exception:
        return {"error": p.stderr[-400:]}
    return {"width": s.get("width"), "height": s.get("height"), "fps": s.get("r_frame_rate"), "nb_frames": int(s.get("nb_frames", 0) or 0),
            "codec": s.get("codec_name"), "pix_fmt": s.get("pix_fmt"), "duration_s": float(s.get("duration", 0) or 0),
            "bytes": path.stat().st_size, "sha256": sha256(path)}


def extract_frame(video: Path, t: float, out: Path):
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video),
                        "-frames:v", "1", str(out)], capture_output=True, text=True)
    return r.returncode == 0 and out.exists()


def cold_replay(events_rel: str, seed: str, tag: str):
    out = TMP / f"{tag}_seed{seed}.png"
    rep = TMP / f"{tag}_seed{seed}.json"
    env = dict(os.environ, PYTHONHASHSEED=seed)
    r = run([sys.executable, "replay/replay.py", "--events", events_rel, "--out", str(out), "--report", str(rep)], env=env)
    j = json.loads(rep.read_text()) if rep.exists() else {}
    return {"exit": r["exit"], "seconds": r["seconds"], "report": j, "png": str(out) if out.exists() else None}


def main():
    t_start = time.time()
    rep = {"schema": "m1.1-verification-v1", "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}

    # ---------------- 1) engineering: unit tests + cold replay + stage/C replays + videos
    ut = run([sys.executable, "-m", "unittest", "tests.test_m0"], timeout=420)
    eng = {"unit_tests": {"exit": ut["exit"], "seconds": ut["seconds"], "stdout_tail": ut["stdout_tail"], "stderr_tail": ut["stderr_tail"]}}
    print("unit tests", ut["exit"])

    cold = {}
    for tag, rel in [("B1", "runs/B1/events.jsonl"), ("B1_skeleton", "runs/B1_skeleton/events.jsonl"), ("B1_silhouette", "runs/B1_silhouette/events.jsonl"), ("B1_value", "runs/B1_value/events.jsonl")]:
        a, b = cold_replay(rel, "0", tag), cold_replay(rel, "1", tag)
        final = ROOT / rel.replace("events.jsonl", "final.png")
        cold[tag] = {"seed0": {"exit": a["exit"], "rgba_sha256": a["report"].get("rgba_sha256"), "png_sha256": a["report"].get("png_sha256"), "seconds": a["seconds"]},
                     "seed1": {"exit": b["exit"], "rgba_sha256": b["report"].get("rgba_sha256"), "png_sha256": b["report"].get("png_sha256"), "seconds": b["seconds"]},
                     "events_sha256": sha256(ROOT / rel),
                     "replay_png_equals_saved": bool(a["report"].get("png_sha256") == b["report"].get("png_sha256") == sha256(final)),
                     "saved_final_sha256": sha256(final),
                     "events": a["report"].get("n_events"), "strokes": a["report"].get("n_strokes")}
        print("cold", tag, cold[tag]["replay_png_equals_saved"])
    eng["cold_replay"] = cold

    # C variants replay equals saved final
    cj = json.loads((ROOT / "reports" / "c_experiments.json").read_text())
    c_replay = {}
    for v in cj.get("variants", []):
        name = v.get("name") or v.get("id")
        evp = ROOT / "runs" / name / "events.jsonl"
        fp = ROOT / "runs" / name / "final.png"
        if not evp.exists() or not fp.exists():
            c_replay[name] = {"missing": True}
            continue
        ev = read_events_jsonl(evp)
        rgba = replay_events(647, 1410, (1080.0, 120.0), ev)
        saved = np.asarray(Image.open(fp).convert("RGBA"))
        same = bool(np.array_equal(rgba, saved))
        c_replay[name] = {"replay_equals_final": same, "events_sha256": sha256(evp), "final_sha256": sha256(fp),
                          "n_events": len(ev), "n_strokes": sum(1 for e in ev if e.get("op", "stroke") == "stroke"),
                          "time_scale": v.get("time_scale")}
        print("C replay", name, same)
    eng["c_variants_replay"] = c_replay

    # videos
    vids = {}
    for name in ["lesson.mp4", "lesson_b1_full.mp4", "lesson_b1_teaching.mp4", "comparison.mp4", "comparison_A.mp4", "comparison_B.mp4"]:
        vids[name] = ffprobe(ROOT / name)
    eng["videos"] = vids
    # full replay last frame vs B1 final (canvas region 42,88,748,1630)
    last_chk = {}
    if (ROOT / "lesson_b1_full.mp4").exists():
        lp = TMP / "full_last.png"
        v = vids.get("lesson_b1_full.mp4", {})
        ok = extract_frame(ROOT / "lesson_b1_full.mp4", max(0.0, v.get("duration_s", 1) - 0.25), lp)
        if ok:
            im = np.asarray(Image.open(lp).convert("RGB"))[88:88 + 1630, 42:42 + 748]
            im = np.asarray(Image.fromarray(im).resize((647, 1410), Image.LANCZOS)).astype(np.float32) / 255.0
            fin = np.asarray(Image.open(ROOT / "runs/B1/final.png").convert("RGB")).astype(np.float32) / 255.0
            last_chk = {"extracted": True, "canvas_mae_0_1": float(np.abs(im - fin).mean()), "inner_mae": float(np.abs(im[80:-80, 60:-60] - fin[80:-80, 60:-60]).mean())}
        else:
            last_chk = {"extracted": False}
    eng["full_replay_last_frame"] = last_chk
    # teaching key frames for reviewers
    tfdir = ROOT / "checkpoints" / "teaching_b1_frames"
    tfdir.mkdir(parents=True, exist_ok=True)
    tinfo = {}
    if (ROOT / "lesson_b1_teaching.mp4").exists():
        for label, t in [("00_observe", 3.0), ("01_error_fingers", 25.0), ("02_hand_roots", 34.0), ("03_hand_index", 65.0), ("04_value_wrist", 124.0), ("05_error_cuff", 141.0), ("06_cuff", 155.0), ("07_butterfly", 162.0), ("08_compare", 153.0 if False else 154.5), ("09_final", 158.5)]:
            # actual times: S0 0-24, error 24-28, S1 28-72, S2 72-104, error_cuff 104-108, S3 108-128, S4 128-144, compare 144-160
            pass
        for label, t in [("00_observe", 6.0), ("01_error_fingers", 25.5), ("02_hand_roots", 31.0), ("03_hand_index", 68.0), ("04_value_wrist", 89.0), ("05_value_forearm", 80.0), ("06_error_cuff", 106.0), ("07_cuff", 118.0), ("08_butterfly", 133.0), ("09_env", 140.0), ("10_compare", 150.0), ("11_final", 159.0)]:
            p = tfdir / f"{label}.png"
            tinfo[label] = {"t": t, "ok": extract_frame(ROOT / "lesson_b1_teaching.mp4", t, p), "file": str(p.relative_to(ROOT))}
    eng["teaching_frames"] = tinfo
    # comparison pause png vs decoded frame
    cp = {}
    for v, t, png in [("AB", 9.1, "checkpoints/comparison_pause.png"), ("A", 9.1, "checkpoints/comparison_A_pause.png"), ("B", 9.1, "checkpoints/comparison_B_pause.png")]:
        if (ROOT / png).exists() and vids.get(f"comparison{'' if v == 'AB' else '_' + v}.mp4", {}).get("width"):
            fp = TMP / f"cmp_{v}.png"
            ok = extract_frame(ROOT / f"comparison{'' if v == 'AB' else '_' + v}.mp4", t, fp)
            if ok:
                a = np.asarray(Image.open(fp).convert("RGB")).astype(np.float32) / 255.0
                b = np.asarray(Image.open(ROOT / png).convert("RGB")).astype(np.float32) / 255.0
                cp[v] = {"extracted": True, "mae_vs_pause_png": float(np.abs(a - b).mean())}
            else:
                cp[v] = {"extracted": False}
        else:
            cp[v] = {"missing": True}
    eng["comparison_pause_frame"] = cp

    # hashes of historical baselines unchanged vs archived M1.0 manifest
    hist = {}
    old_man = json.loads((ROOT / "archive/m1_0/manifest.json").read_text()) if (ROOT / "archive/m1_0/manifest.json").exists() else {}
    old_hash = {d["path"]: d.get("sha256") for d in old_man.get("deliverables", [])}
    for rel in ["runs/B0/events.jsonl", "runs/B0/final.png", "runs/A/events.jsonl", "runs/A/final.png", "runs/B/events.jsonl", "runs/B/final.png", "runs/AB/events.jsonl", "runs/AB/final.png", "lesson.mp4"]:
        hist[rel] = {"current": sha256(ROOT / rel), "archived_m1_0": old_hash.get(rel), "unchanged": sha256(ROOT / rel) == old_hash.get(rel)}
    eng["historical_files_unchanged"] = hist
    eng["pass"] = bool(ut["exit"] == 0 and all(v["replay_png_equals_saved"] for v in cold.values()) and all(v.get("replay_equals_final") for v in c_replay.values() if not v.get("missing"))
                       and all(h["unchanged"] for h in hist.values()) and all(v.get("width") for v in vids.values()))
    rep["engineering_verification"] = eng

    # ---------------- 2) painting quality acceptance
    sm = json.loads((ROOT / "reports" / "structure_metrics.json").read_text())
    gates = sm.get("gates_B1", {})
    b0, b1 = sm["versions"].get("B0", {}), sm["versions"].get("B1", {})
    gates_r = sm.get("gates_B1_rendered", {})
    b1r = sm["versions"].get("B1_rendered", {})
    pq = {"reference": sm.get("reference", {}).get("source"), "method": "scripts/structure_metrics.py; reference warm-colour mask (heuristic, ±few px); B1 pre-registered silhouette from authored control-polygon union; B0 warm mask; post-hoc B1_rendered = same warm-colour heuristic on rendered runs/B1/final.png; thresholds pre-registered in script",
          "b1_gates": gates, "gates_all_pass": bool(sm.get("gates_B1_all_pass")),
          "b1_rendered_check": {"gates": gates_r, "gates_all_pass": bool(sm.get("gates_B1_rendered_all_pass")),
                                "failed_gates": [k for k, g in gates_r.items() if not g.get("pass")],
                                "fallback_detector_only": ["fingertip_anchor_mae_px", "fingertip_anchor_max_px", "nail_axis_mean_err_deg"],
                                "valid_gates": {k: g for k, g in gates_r.items() if k not in ("fingertip_anchor_mae_px", "fingertip_anchor_max_px", "nail_axis_mean_err_deg")},
                                "valid_gates_pass_count": sum(1 for k, g in gates_r.items() if k not in ("fingertip_anchor_mae_px", "fingertip_anchor_max_px", "nail_axis_mean_err_deg") and g.get("pass")),
                                "valid_gates_count": len([k for k in gates_r if k not in ("fingertip_anchor_mae_px", "fingertip_anchor_max_px", "nail_axis_mean_err_deg")]),
                                "wrist_y880": b1r.get("wrist_y880"), "forearm_y1400": b1r.get("forearm_y1400"),
                                "silhouette_iou": b1r.get("silhouette_iou"), "negative_space_iou": b1r.get("negative_space_iou"),
                                "anchor_mean_px": b1r.get("anchor_mean_px"), "anchor_max_px": b1r.get("anchor_max_px"),
                                "value_pearson_r": (b1r.get("value_union") or {}).get("pearson_r"),
                                "note": sm.get("render_mask_note")},
          "b0_vs_b1": {
              "wrist_y880_px": {"B0": b0.get("wrist_y880"), "B1": b1.get("wrist_y880"), "ref": sm["reference"].get("wrist_y880")},
              "forearm_y1400_px": {"B0": b0.get("forearm_y1400"), "B1": b1.get("forearm_y1400"), "ref": sm["reference"].get("forearm_y1400")},
              "silhouette_iou": {"B0": b0.get("silhouette_iou"), "B1": b1.get("silhouette_iou")},
              "negative_space_iou": {"B0": b0.get("negative_space_iou"), "B1": b1.get("negative_space_iou")},
              "anchor_mean_px": {"B0": b0.get("anchor_mean_px"), "B1": b1.get("anchor_mean_px")},
              "anchor_max_px": {"B0": b0.get("anchor_max_px"), "B1": b1.get("anchor_max_px")},
              "nail_axis_mean_err_deg": {"B0": b0.get("nail_axis_mean_err_deg"), "B1": b1.get("nail_axis_mean_err_deg")},
              "value_pearson_r": {"B0": b0.get("value_union", {}).get("pearson_r"), "B1": b1.get("value_union", {}).get("pearson_r")},
              "cuff_fold_count_heuristic": {"B0": b0.get("cuff_fold_count"), "B1": b1.get("cuff_fold_count")},
          }}
    # reviews
    revs = {}
    for fn in ["m1_1_alignment.json", "m1_1_detail.json"]:
        p = ROOT / "reviews" / fn
        if p.exists():
            j = json.loads(p.read_text())
            revs[fn] = {"verdict": j.get("verdict"), "confidence": j.get("confidence"), "g3_decision": j.get("g3_decision"),
                        "required_revisions": j.get("required_revisions", []), "findings_count": len(j.get("findings", [])),
                        "sha256": sha256(p), "reviewer_id": j.get("reviewer_id")}
        else:
            revs[fn] = {"missing": True}
    pq["independent_reviews"] = revs
    both_reviews_pass = all(v.get("verdict") == "PASS" and v.get("g3_decision") == "PASS" for v in revs.values())
    pq["g3_passed"] = bool(sm.get("gates_B1_all_pass") and both_reviews_pass)
    pq["decision"] = "PASSED" if pq["g3_passed"] else "NOT_PASSED / REVISE"
    pq["failed_gates"] = [k for k, g in gates.items() if not g.get("pass")]
    pq["rendered_failed_gates_valid"] = [k for k, g in pq["b1_rendered_check"]["valid_gates"].items() if not g.get("pass")]
    pq["rendered_fallback_detector_only"] = pq["b1_rendered_check"]["fallback_detector_only"]
    pq["gate_caveats"] = ["value_pearson_r gate fails on authored-geometry mask (0.108 vs 0.45) and on rendered warm-mask (0.057 vs 0.45): value planes do not track reference luminance",
                          "B1 pre-registered geometry mask passes 10/11 gates (wrist 138px, IoU 0.8405) but post-hoc rendered warm-mask check on runs/B1/final.png passes only 1/8 valid gates: wrist 185px (+53px vs ref 132), palm right 29.26px, forearm left/right 28.26/51.62px, IoU 0.6904, negative-space IoU 0.132, value r 0.057; only forearm width (175 vs 171, +4) passes. Fallback tip-anchor (50.8/160.1px) and nail (49.2°) detectors are not valid for the wide rendered silhouette and are recorded but excluded from the gate count. Flat-brush scan-fill overflow / soft halo makes rendered silhouette wider than authored polygons; therefore B1's structure fix is only partially realized in rendered pixels. This is a major methodological caveat and one reason G3 is NOT passed.",
                          "reference warm mask misses pale highlights; B1 analytic silhouette is not a measurement of rendered alpha; cuff_fold_count heuristic = 0 for both (not informative; visual review used instead)"]
    rep["painting_quality_acceptance"] = pq

    # ---------------- 3) optimization acceptance
    opt = {"fixed_time_scale": cj.get("time_scale"), "T_formula": cj.get("T_formula"), "regions": {}, "historical_attribution": {
        "B0": {"N": 280, "T_ms": 400425.0}, "A": {"N": 272, "T_ms": 389253.0}, "B": {"N": 280, "T_ms": 372416.0}, "AB": {"N": 272, "T_ms": 362116.0},
        "B_time_scale": 0.88, "B_T_gain_share_from_time_scale": 0.965, "AB_speed_share": 0.68,
        "note": "M1.0 历史归因保留；B 单独不满足 N 减笔门；AB 相对 A 无 N/L 额外收益"}, "new_baseline": {
        "status": "NOT FROZEN — G3 未通过（value 门失败 + 独立审查见上）", "candidate": "B1", "reason": "按计划：B1 双审通过后才建立新优化基准"}}
    for v in cj.get("variants", []):
        name = v.get("name") or v.get("id")
        reg = v.get("region")
        opt["regions"].setdefault(reg, []).append({"name": name, "method": v.get("method"), "method_family": v.get("method_family"),
                                                    "n_region_strokes": v.get("n_region_strokes"), "n_base_strokes": v.get("n_base_strokes"),
                                                    "n_strokes_total": v.get("n_strokes_total"), "T_region_ms": v.get("T_region_ms"),
                                                    "T_ms": v.get("T_ms"), "sample_count": v.get("sample_count"),
                                                    "time_scale": v.get("time_scale"), "key_metrics": {k: val for k, val in (v.get("metrics") or {}).items() if isinstance(val, (int, float))}})
    opt["c_best"] = cj.get("c_best")
    opt["recommendations"] = cj.get("recommendations")
    opt["pass"] = bool(cj.get("time_scale") == 1.0 and len(cj.get("variants", [])) >= 8)
    rep["optimization_acceptance"] = opt

    # ---------------- 4) teaching validation
    tv = {"full_replay": json.loads((ROOT / "reports/full_replay_b1.json").read_text()) if (ROOT / "reports/full_replay_b1.json").exists() else None,
          "teaching": json.loads((ROOT / "reports/teaching_b1.json").read_text()) if (ROOT / "reports/teaching_b1.json").exists() else None,
          "comparison_sync": json.loads((ROOT / "reports/comparison_sync.json").read_text()) if (ROOT / "reports/comparison_sync.json").exists() else None,
          "lesson_text_check": json.loads((ROOT / "reports/lesson_text_check.json").read_text()) if (ROOT / "reports/lesson_text_check.json").exists() else None,
          "human_learner_trial": {"status": "not conducted", "n": 0, "note": "本阶段没有任何真人学习效果数据；教学效果仅做设计/同步/文案一致性验证，不能宣称学习效果"}}
    if tv["comparison_sync"]:
        sync = {}
        for v, info in tv["comparison_sync"].get("variants", {}).items():
            a = next((x for x in info["anchors"] if x["stroke"] == "s0217"), {})
            sync[v] = {"legacy78_hand_mae": info["legacy_78pct_pause"]["mae"]["hand"], "aligned_s0217_hand_mae": a.get("mae", {}).get("hand"),
                       "legacy78_full_mae": info["legacy_78pct_pause"]["mae"]["full"], "aligned_s0217_full_mae": a.get("mae", {}).get("full"),
                       "hand_mae_improvement_x": (info["legacy_78pct_pause"]["mae"]["hand"] / a["mae"]["hand"]) if a.get("mae", {}).get("hand") else None,
                       "video": info.get("video"), "duration_s": info.get("duration_s"), "sha256": info.get("sha256")}
        tv["sync_summary"] = sync
    tv["pass"] = bool(tv["lesson_text_check"] and tv["lesson_text_check"].get("all_pass") and tv["teaching"] and tv["full_replay"] and tv["comparison_sync"] and all(v.get("width") for v in vids.values()))
    tv["note"] = "teaching validation = design/alignment/copy consistency + real video outputs; human trial not done (0%)"
    rep["teaching_validation"] = tv

    rep["overall"] = {"engineering_verification_pass": eng["pass"], "painting_quality_g3_pass": pq["g3_passed"],
                      "optimization_acceptance_pass": opt["pass"], "teaching_validation_pass": tv["pass"],
                      "note": "Engineering VERIFY PASS is not G3. G3 requires all pre-registered structure gates AND both independent reviews to pass."}
    rep["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    rep["elapsed_s"] = round(time.time() - t_start, 1)
    (ROOT / "verification_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n")
    print("WROTE verification_report.json", rep["overall"])
    print("elapsed", rep["elapsed_s"])


if __name__ == "__main__":
    main()
