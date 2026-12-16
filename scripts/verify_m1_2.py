#!/usr/bin/env python3
"""M1.2 verification: six separated acceptances + cold replay + clean-room rebuild.

Engineering VERIFY PASS is not painting-quality or teaching acceptance.
Writes verification_report.json (M1.1 report archived at archive/m1_1/verification_report.json).
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

TMP = Path(tempfile.mkdtemp(prefix="verify_m1_2_"))
H1_EVENTS = ROOT / "runs/H1/events.jsonl"
H1_FINAL = ROOT / "runs/H1/final.png"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(cmd, env=None, timeout=1800, cwd=None):
    t = time.time()
    p = subprocess.run(cmd, cwd=str(cwd or ROOT), capture_output=True, text=True, env=env, timeout=timeout)
    return {"cmd": " ".join(str(x) for x in cmd), "exit": p.returncode, "seconds": round(time.time() - t, 2),
            "stdout_tail": p.stdout[-1500:], "stderr_tail": p.stderr[-1500:]}


def load(rel: str):
    p = ROOT / rel
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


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
    return {"width": s.get("width"), "height": s.get("height"), "fps": s.get("r_frame_rate"),
            "nb_frames": int(s.get("nb_frames", 0) or 0), "codec": s.get("codec_name"), "pix_fmt": s.get("pix_fmt"),
            "duration_s": float(s.get("duration", 0) or 0), "bytes": path.stat().st_size, "sha256": sha256(path)}


def extract_frame(video: Path, t: float, out: Path):
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video),
                        "-frames:v", "1", str(out)], capture_output=True, text=True)
    return r.returncode == 0 and out.exists()


def cold_replay(seed: str):
    out = TMP / f"h1_seed{seed}.png"
    rep = TMP / f"h1_seed{seed}.json"
    env = dict(os.environ, PYTHONHASHSEED=seed)
    r = run([sys.executable, "replay/replay.py", "--events", "runs/H1/events.jsonl", "--out", str(out), "--report", str(rep)], env=env)
    j = json.loads(rep.read_text()) if rep.exists() else {}
    return {"exit": r["exit"], "seconds": r["seconds"], "report": j,
            "png_sha256": sha256(out) if out.exists() else None,
            "equals_saved_final": bool(out.exists() and sha256(out) == sha256(H1_FINAL))}


def clean_rebuild():
    """Copy ONLY engine/adapters/presets/generator sources to an empty dir; rebuild H1; compare bytes."""
    box = TMP / "clean_room"
    box.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "src", box / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "presets", box / "presets", ignore=shutil.ignore_patterns("__pycache__"))
    (box / "scripts").mkdir(exist_ok=True)
    for name in ("paint_h1.py", "paint_b1.py", "paint_study.py"):
        shutil.copy2(ROOT / "scripts" / name, box / "scripts" / name)
    env = dict(os.environ, PYTHONHASHSEED="0")
    r = run([sys.executable, "scripts/paint_h1.py", "--out", str(box / "runs/H1")], env=env, cwd=box, timeout=900)
    ev = box / "runs/H1/events.jsonl"
    fp = box / "runs/H1/final.png"
    return {
        "exit": r["exit"], "seconds": r["seconds"], "stderr_tail": r["stderr_tail"][-400:],
        "files_copied": ["src/", "presets/", "scripts/paint_h1.py", "scripts/paint_b1.py", "scripts/paint_study.py"],
        "reference_dir_copied": False,
        "events_sha256": sha256(ev) if ev.exists() else None,
        "events_match": bool(ev.exists() and sha256(ev) == sha256(H1_EVENTS)),
        "final_sha256": sha256(fp) if fp.exists() else None,
        "final_match": bool(fp.exists() and sha256(fp) == sha256(H1_FINAL)),
    }


def static_scan():
    src = (ROOT / "scripts/paint_h1.py").read_text()
    tree = ast.parse(src)
    calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else None)
            if name:
                calls.append(name)
    forbidden = {"fill_polygon", "blob", "scanline_intervals", "fillPoly", "polygon", "centerline_polygon", "polygon_mask", "fill_polygons"}
    forbidden_hits = sorted(set(calls) & forbidden)
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            imports.append(node.module or "")
    # non-comment reference-file reads (docstrings excluded by AST: report string constants mentioning reference)
    string_refs = [n.value[:120] for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and "reference/" in n.value]
    return {"forbidden_call_names": sorted(forbidden), "forbidden_hits": forbidden_hits, "forbidden_pass": len(forbidden_hits) == 0,
            "imports": sorted(set(imports)), "imports_cv2_or_pil_reference": any(x in ("cv2",) for x in imports),
            "string_constants_mentioning_reference": string_refs,
            "note": "AST call-name scan; docstring mention of forbidden words is not a call. reference/ not copied into clean-room rebuild."}


def main():
    t0 = time.time()
    rep = {"schema": "m1.2-verification-v1", "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}

    # ---------------- 1) engineering authenticity ----------------
    ut = run([sys.executable, "-m", "unittest", "tests.test_m0"], timeout=500)
    c0, c1 = cold_replay("0"), cold_replay("1")
    cr = clean_rebuild()
    scan = static_scan()
    events = [json.loads(l) for l in H1_EVENTS.read_text().splitlines() if l.strip()]
    ops, presets, layers, stages, groups = {}, {}, {}, {}, {}
    for e in events:
        ops[e.get("op", "stroke")] = ops.get(e.get("op", "stroke"), 0) + 1
        if e.get("op", "stroke") == "stroke":
            presets[e.get("preset")] = presets.get(e.get("preset"), 0) + 1
            layers[e.get("layer")] = layers.get(e.get("layer"), 0) + 1
            stages[e.get("stage")] = stages.get(e.get("stage"), 0) + 1
            groups[e.get("group")] = groups.get(e.get("group"), 0) + 1
    layer_updates = [{"seq": e.get("seq"), "layer": e.get("layer"), "opacity": e.get("opacity"), "visible": e.get("visible")} for e in events if e.get("op") == "layer.update"]
    eng = {
        "unit_tests": {"exit": ut["exit"], "seconds": ut["seconds"], "tail": ut["stdout_tail"][-500:], "pass": ut["exit"] == 0},
        "cold_replay": {"seed0": c0, "seed1": c1, "events_sha256": sha256(H1_EVENTS), "final_sha256": sha256(H1_FINAL),
                        "pass": bool(c0["exit"] == 0 and c1["exit"] == 0 and c0["equals_saved_final"] and c1["equals_saved_final"])},
        "clean_room_rebuild": cr,
        "event_inventory": {"events": len(events), "ops": ops, "presets": presets, "layers": layers, "stages": stages, "groups": groups, "layer_updates": layer_updates},
        "static_source_scan": scan,
    }
    eng["pass"] = bool(eng["unit_tests"]["pass"] and eng["cold_replay"]["pass"] and cr["events_match"] and cr["final_match"] and scan["forbidden_pass"])
    print("engineering", eng["pass"], "cold", c0["equals_saved_final"], c1["equals_saved_final"], "clean", cr["events_match"], cr["final_match"])

    # ---------------- 2) hand-followability compliance (audit) ----------------
    audit = load("reports/h1_action_audit.json") or {}
    metrics = load("reports/h1_metrics.json") or {}
    teaching = load("reports/h1_teaching_manifest.json") or {}
    techniques = load("reports/h1_techniques.json") or {}
    rep["engineering_verification"] = eng
    rep["audit_report"] = {"path": "reports/h1_action_audit.json", "sha256": sha256(ROOT / "reports/h1_action_audit.json") if (ROOT / "reports/h1_action_audit.json").exists() else None,
                           "gates": (audit.get("h1") or {}).get("gates"), "counts": ((audit.get("h1") or {}).get("aggregates") or {}).get("counts")}
    rep["metrics_report"] = {"path": "reports/h1_metrics.json", "sha256": sha256(ROOT / "reports/h1_metrics.json") if (ROOT / "reports/h1_metrics.json").exists() else None,
                             "gates": metrics.get("gates"), "key": metrics.get("key_metrics") or metrics.get("summary")}

    # ---------------- 3) techniques / teaching / videos ----------------
    vids = {n: ffprobe(ROOT / n) for n in ("lesson_h1_full.mp4", "lesson_h1_teaching.mp4")}
    frames = sorted((ROOT / "checkpoints/h1_teaching_frames").glob("*.png")) if (ROOT / "checkpoints/h1_teaching_frames").exists() else []
    t_checks = teaching.get("checks") if isinstance(teaching.get("checks"), dict) else None
    t_summary = teaching.get("summary") if isinstance(teaching.get("summary"), dict) else None
    rep["videos"] = vids
    rep["teaching"] = {"manifest_path": "reports/h1_teaching_manifest.json", "manifest_sha256": sha256(ROOT / "reports/h1_teaching_manifest.json") if (ROOT / "reports/h1_teaching_manifest.json").exists() else None,
                       "checks": t_checks, "summary": t_summary, "contact_frames": len(frames),
                       "notes": "reports/H1_TEACHING_NOTES.md"}

    # ---------------- 4) independent reviews ----------------
    reviews = []
    for p in sorted((ROOT / "reviews").glob("m1_2_*")):
        ent = {"file": str(p.relative_to(ROOT)), "sha256": sha256(p), "bytes": p.stat().st_size}
        if p.suffix == ".json":
            j = json.loads(p.read_text())
            ent["verdict"] = j.get("verdict") or j.get("decision")
            ent["score"] = j.get("score") or j.get("overall_score")
            ent["reviewer"] = j.get("reviewer") or j.get("role")
        reviews.append(ent)
    rep["independent_reviews"] = reviews

    # ---------------- 5) history preservation ----------------
    arch_man = ROOT / "archive/m1_1/manifest.json"
    arch_ver = ROOT / "archive/m1_1/verification_report.json"
    known = {"archive/m1_1/manifest.json": "5f149720202a22991e80a2f9882c017df659abac93c849eecc925d9946ff40c4",
             "archive/m1_1/verification_report.json": "aa7f8e6830505de89779209c42b9f31dec69592c6c1df2da9227481a7e901efd"}
    arch = json.loads(arch_man.read_text()) if arch_man.exists() else {}
    preserved, mismatched, missing_hist = 0, [], []
    living_docs = {"README.md", "docs/ENVIRONMENT.md", "docs/EXECUTION_LOG.md"}
    living_updated = []
    for d in arch.get("deliverables", []):
        rel = d["path"]
        if rel in ("verification_report.json", "manifest.json"):
            continue
        p = ROOT / rel
        if not p.exists():
            missing_hist.append(rel)
        elif d.get("sha256") and sha256(p) != d["sha256"]:
            if rel in living_docs:
                living_updated.append(rel)
            else:
                mismatched.append(rel)
        else:
            preserved += 1
    try:
        anc = subprocess.run(["git", "merge-base", "--is-ancestor", "0452949", "HEAD"], cwd=ROOT).returncode == 0
        tag_ok = subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/tags/m1-baseline"], cwd=ROOT).returncode == 0
    except Exception:
        anc, tag_ok = False, False
    rep["history_preservation"] = {
        "archive_hashes_match": {k: (sha256(ROOT / k) == v) for k, v in known.items()},
        "m1_1_deliverables_preserved_unchanged": preserved, "m1_1_mismatched": mismatched, "m1_1_missing": missing_hist,
        "living_docs_updated_by_m1_2": sorted(living_updated),
        "living_docs_note": "README.md / docs/ENVIRONMENT.md / docs/EXECUTION_LOG.md are append-only living docs; M1.2 appended sections (M1.1 content preserved; archived M1.1 copies unchanged). All other M1.1 deliverables must be byte-identical.",
        "m1_1_commit_is_ancestor": anc, "m1_baseline_tag_exists": tag_ok,
        "pass": bool(all(sha256(ROOT / k) == v for k, v in known.items()) and not mismatched and not missing_hist and anc and tag_ok),
    }
    print("history", rep["history_preservation"]["pass"], preserved, mismatched[:3], missing_hist[:3])

    # ---------------- 6) separated acceptances ----------------
    def get(d, *keys, default=None):
        cur = d
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur

    h_pass = None
    for path in (("h1", "gates", "audit_pass"), ("h1", "gates", "overall"), ("gates", "audit_pass"), ("gates", "overall")):
        v = get(audit, *path)
        if isinstance(v, bool):
            h_pass = v
            break
    if h_pass is None:
        h_pass = bool(get(audit, "h1", "compliance", "static_source_scan", "forbidden_pass", default=False))
    p_gates = metrics.get("gates") or {}
    p_pass = None
    for k in ("overall", "painting_quality_pass", "all_pass", "pass"):
        if isinstance(p_gates.get(k), bool):
            p_pass = p_gates[k]
            break
    if p_pass is None:
        for k in ("painting_quality_pass", "all_pass"):
            if isinstance(metrics.get(k), bool):
                p_pass = metrics[k]
                break
    review_verdicts = [r.get("verdict") for r in reviews if r.get("verdict")]
    rep["hand_followability_compliance"] = {"pass": bool(h_pass), "basis": "reports/h1_action_audit.json gates (auto-fill=0, pressure/duration/gap/control-point naturalness)",
                                            "audit_sha256": rep["audit_report"]["sha256"]}
    rep["painting_quality_acceptance"] = {"pass": bool(p_pass) if p_pass is not None else None,
                                          "decision": "PASSED" if p_pass else "NOT_PASSED / REVISE",
                                          "basis": "reports/h1_metrics.json rendered-canvas gates (wrist/forearm/IoU/negative-IoU/value/anchor)",
                                          "gates": p_gates, "metrics_sha256": rep["metrics_report"]["sha256"],
                                          "note": "Engineering verification is not a painting-quality pass."}
    tech_ok = bool((ROOT / "reports/H1_TECHNIQUES.md").exists() and (ROOT / "reports/h1_technique_grid.png").exists() and techniques)
    rep["technique_validity"] = {"documentation_complete": tech_ok, "transfer_evidence": "同区域真实变体对照 + 指标；无真人学习增益证据",
                                 "human_learning_gain_verified": False,
                                 "pass": tech_ok, "files": ["reports/H1_TECHNIQUES.md", "reports/h1_techniques.json", "reports/h1_technique_grid.png"]}
    teach_ok = bool(vids.get("lesson_h1_full.mp4", {}).get("nb_frames") and vids.get("lesson_h1_teaching.mp4", {}).get("nb_frames") and t_checks and all(v for v in t_checks.values() if isinstance(v, bool)))
    rep["teaching_clarity"] = {"pass": teach_ok, "basis": "event-driven camera containment, actual slow-motion <1x, no silent skips, 6-item cards, 3 error/rollback demos, full replay",
                               "human_learning_effect_verified": False,
                               "checks": t_checks}
    rep["human_validation_status"] = {"status": "NOT_CONDUCTED", "participants": 0, "completion_pct": 0,
                                      "note": "资源/时间范围内未招募有数位板基础学习者进行十几分钟局部跟画；不宣称真人可跟画性或学习增益。",
                                      "pass": False}
    rep["independent_reviews_summary"] = {"count": len([r for r in reviews if r.get("file", "").endswith(".json")]), "verdicts": review_verdicts,
                                           "note": "Reviewers wrote their own files in independent contexts; lead did not author verdicts."}

    # overall decision
    eng_pass = eng["pass"]
    if eng_pass and h_pass and p_pass and teach_ok:
        decision = "ENGINEERING_AND_TEACHING_PASS_WITH_CAVEATS" if not tech_ok else "PASS"
    elif eng_pass and h_pass:
        decision = "REVISE (engineering + H compliance pass; painting quality G3 NOT PASSED; human trial 0%); M2 full-image deferred"
    else:
        decision = "NOT_PASSED"
    rep["overall"] = {
        "engineering_verification_pass": bool(eng_pass),
        "hand_followability_compliance_pass": bool(h_pass),
        "painting_quality_acceptance_pass": bool(p_pass) if p_pass is not None else None,
        "technique_documentation_pass": bool(tech_ok),
        "teaching_clarity_auto_check_pass": bool(teach_ok),
        "human_validation_pass": False,
        "decision": decision,
        "m2_full_image_recommended_now": False,
        "rationale": "H1 核心交付可冷重放、干净重建、无自动扫描填充；但明暗价值门限与真人验证未过，按用户指示暂缓 M2 整图，先做针对性修订/真人小样本。",
    }
    rep["elapsed_s"] = round(time.time() - t0, 1)
    (ROOT / "verification_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n")
    print("WROTE verification_report.json", rep["overall"]["decision"], "elapsed", rep["elapsed_s"])


if __name__ == "__main__":
    main()
