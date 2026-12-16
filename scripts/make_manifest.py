#!/usr/bin/env python3
"""Build manifest.json: deliverables, hashes, versions, verification and review index."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(p: Path):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def info(rel, role):
    p = ROOT / rel
    if not p.exists():
        return {"path": rel, "role": role, "exists": False}
    return {"path": rel, "role": role, "exists": True, "bytes": p.stat().st_size, "sha256": sha256(p)}


def load(p):
    try:
        return json.loads((ROOT / p).read_text())
    except Exception:
        return None


def main():
    deliverables = [
        ("PHASE1_PLAN.md", "冻结的第一阶段计划"),
        ("README.md", "项目入口与复现说明"),
        ("docs/PHASE1_REPORT.md", "第一阶段中文报告"),
        ("docs/ENVIRONMENT.md", "环境与复现"),
        ("docs/EXECUTION_LOG.md", "执行日志（含失败与回退）"),
        ("lesson.md", "逐章教学说明"),
        ("lesson.mp4", "逐笔教学视频（1080×1920@30fps）"),
        ("comparison.mp4", "B0 vs AB 并排对照（1920×1080@30fps，腕部暂停 1.8s；时间效率研究候选）"),
        ("comparison_A.mp4", "B0 vs A 并排对照（1920×1080@30fps，腕部暂停 1.8s；教学推荐版）"),
        ("metrics.csv", "成本/误差实测表"),
        ("frontier.csv", "候选前沿与停止原因"),
        ("verification_report.json", "一键验证结果"),
        ("assets/side_by_side_B0_AB.png", "B0 vs AB 并排图"),
        ("assets/hand_closeup_compare.png", "手部局部放大对照"),
        ("assets/cuff_closeup_compare.png", "袖口局部放大对照"),
        ("assets/diff_AB_vs_B0.png", "AB−B0 差异 ×12"),
        ("assets/lesson_poster.png", "教学视频腕部转折海报帧"),
        ("scripts/make_assets.py", "对照图/海报生成脚本"),
        ("runs/B0/events.jsonl", "B0 事件流（权威记录）"),
        ("runs/B0/final.png", "B0 成图"),
        ("runs/B0/run.json", "B0 运行元数据/章节"),
        ("runs/A/events.jsonl", "A 事件流"), ("runs/A/final.png", "A 成图"),
        ("runs/B/events.jsonl", "B 事件流"), ("runs/B/final.png", "B 成图"),
        ("runs/AB/events.jsonl", "AB 事件流"), ("runs/AB/final.png", "AB 成图"),
        ("runs/compare/side_by_side_ref_B0_AB.png", "参考图视口 / B0 / AB 并排"),
        ("runs/compare/side_by_side_B0_A_B_AB.png", "B0/A/B/AB 并排"),
        ("runs/compare/diff_A.png", "A−B0 差异 ×12"),
        ("runs/compare/diff_B.png", "B−B0 差异 ×12"),
        ("runs/compare/diff_AB.png", "AB−B0 差异 ×12"),
        ("calibration/calibration_sheet.png", "五预设校准页"),
        ("calibration/m0_self_test.png", "M0 自测图"),
        ("calibration/m0_report.json", "M0 校准/单测报告"),
        ("replay/report.json", "冷重放报告"),
        ("replay/B0_seed0.png", "冷重放 seed0 成图"),
        ("replay/B0_seed1.png", "冷重放 seed1 成图"),
        ("reference/source.jpg", "实际参考图副本（124539880_p0.jpg）"),
        ("reference/analysis/anchors.json", "锚点与保护区"),
        ("reference/analysis/palette.json", "调色板"),
        ("reference/analysis/REBUILD_NOTES.md", "参考图重建说明"),
        ("reference/analysis/study_viewport_ref.png", "参考图局部视口裁切"),
        ("reviews/README.md", "审查说明"),
        ("reviews/INTEGRATION.md", "双审合并说明（Lead 记录）"),
        ("reviews/alignment_review.json", "审查对齐 Agent 结构化结论（独立上下文）"),
        ("reviews/detail_review.json", "审查细节 Agent 结构化结论（独立上下文）"),
        ("reviews/alignment_B0.json", "审查对齐结论（计划文件名副本）"),
        ("reviews/detail_B0.json", "审查细节结论（计划文件名副本）"),
        ("checkpoints/B0_final.png", "B0 检查点成图"),
        ("checkpoints/B0_key_10.png", "B0 10% 关键帧"),
        ("checkpoints/B0_key_30.png", "B0 30% 关键帧"),
        ("checkpoints/B0_key_60.png", "B0 60% 关键帧"),
        ("checkpoints/B0_key_90.png", "B0 90% 关键帧"),
        ("checkpoints/lesson_last_canvas.png", "教学视频末帧原始画布（与 B0 final 比对）"),
        ("checkpoints/comparison_pause.png", "对照视频（AB）腕部暂停帧"),
        ("checkpoints/comparison_A_pause.png", "对照视频（A）腕部暂停帧"),
        ("checkpoints/lesson_frames/lesson_start.png", "教学视频起始 HUD 帧"),
        ("checkpoints/lesson_frames/lesson_10.png", "教学视频 10% HUD 帧"),
        ("checkpoints/lesson_frames/lesson_30.png", "教学视频 30% HUD 帧"),
        ("checkpoints/lesson_frames/lesson_55.png", "教学视频 55% HUD 帧"),
        ("checkpoints/lesson_frames/lesson_78_wrist_turn.png", "教学视频腕部转折 HUD 帧"),
        ("checkpoints/lesson_frames/lesson_last.png", "教学视频末帧 HUD 帧"),
        ("scripts/make_variants.py", "A/B/AB 生成与指标脚本"),
        ("scripts/render_lesson.py", "教学/对照视频渲染脚本"),
        ("scripts/verify_phase1.py", "一键验证脚本"),
        ("scripts/make_manifest.py", "本清单生成脚本"),
        ("tests/test_m0.py", "M0 单元测试"),
        ("src/engine.py", "画布/事件重放引擎"),
        ("src/native/paint_adapter.c", "libmypaint ctypes 适配层 C 源"),
        ("src/sampling.py", "采样/成本模型"),
        ("presets/index.json", "五预设索引与哈希"),
    ]
    # historical previews
    for i in range(1, 11):
        deliverables.append((f"study/preview_v{i}.png", f"B0 迭代预览 v{i}"))
    files = [info(rel, role) for rel, role in deliverables]

    vr = load("verification_report.json") or {}
    repl = load("replay/report.json") or {}
    cal = load("calibration/m0_report.json") or {}
    reviews = {}
    for fn in ("alignment_review.json", "detail_review.json"):
        j = load(f"reviews/{fn}")
        if j:
            reviews[fn] = {"verdict": j.get("verdict"), "reviewer_id": j.get("reviewer_id"), "role": j.get("role"),
                           "confidence": j.get("confidence"), "summary": j.get("summary"),
                           "findings_count": len(j.get("findings", [])), "required_revisions": j.get("required_revisions", [])}
        else:
            reviews[fn] = {"verdict": None, "status": "missing"}

    try:
        sysver = platform.platform()
    except Exception:
        sysver = ""
    ffv = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[0]
    manifest = {
        "project": "逐笔绘画教学系统",
        "phase": "第一阶段 M0–M1 局部原型",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "timezone_note": "UTC; local execution Asia/Hong_Kong (UTC+8)",
        "scope": {"M0": "离线画布 + libmypaint 适配 + 五预设校准 + 冷重放一致",
                   "M1": "参考图局部：抬起的右手/腕/前臂/白色褶边袖口；B0 初稿 → A/B/AB 优化 → 双审 + 逐笔教学视频 + 并排对照",
                   "not_in_scope": ["整图 1727×2428 八阶段 R0/Q", "全局 60 候选搜索", "真人学习者试验", "照片级写实重画"]},
        "reference": {"actual_attachment_label": "124539880_p0.jpg", "proposal_default_example": "149628477_p0.jpg（摩天轮/天空；不一致，未采用）",
                       "file": "reference/source.jpg", "original_sha256": "b7a2c6a98cbfbd9a3e95fac1e6b69a3f9e1f5e5a6389c28bc6a38bb8e447bb39",
                       "original_px": [1727, 2428], "viewport_xywh": [1080, 120, 647, 1410],
                       "mismatch_note": "若用户本意为 149628477_p0.jpg，M1 必须重做；引擎/流程可复用。"},
        "environment": {"platform": sysver, "python": platform.python_version(), "libmypaint_sha256": repl.get("libmypaint_sha256"),
                        "ffmpeg": ffv, "fonts": ["/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/STHeiti Medium.ttc"]},
        "versions": {
            "B0": {"events_sha256": sha256(ROOT / "runs/B0/events.jsonl"), "final_sha256": sha256(ROOT / "runs/B0/final.png"), "n_strokes": 280, "n_events": 293},
            "A": {"events_sha256": sha256(ROOT / "runs/A/events.jsonl"), "final_sha256": sha256(ROOT / "runs/A/final.png")},
            "B": {"events_sha256": sha256(ROOT / "runs/B/events.jsonl"), "final_sha256": sha256(ROOT / "runs/B/final.png")},
            "AB": {"events_sha256": sha256(ROOT / "runs/AB/events.jsonl"), "final_sha256": sha256(ROOT / "runs/AB/final.png")},
        },
        "cold_replay": {"report": repl, "two_process_rgba_identical": bool(repl.get("match")), "png_byte_identical": bool(repl.get("png_byte_identical"))},
        "m0_calibration": {"report": "calibration/m0_report.json", "unit_tests": cal.get("unit_tests"), "generated_at": cal.get("generated_at")},
        "videos": vr.get("videos", {}),
        "lesson_last_frame_check": vr.get("lesson_last_frame", {}),
        "reviews": reviews,
        "verification": {"file": "verification_report.json", "unit_tests_exit": (vr.get("unit_tests") or {}).get("exit"),
                         "cold_replay_ok": (vr.get("cold_replay") or {}).get("rgba_identical_across_seeds"),
                         "gates": vr.get("gates")},
        "deliverables": files,
        "commands": {
            "unit_tests": "python3 -m unittest tests.test_m0 -v",
            "cold_replay": "PYTHONHASHSEED=0 python3 replay/replay.py --events runs/B0/events.jsonl --out replay/B0_seed0.png --report replay/report.json",
            "variants": "python3 scripts/make_variants.py",
            "lesson_video": "python3 scripts/render_lesson.py --mode lesson",
            "comparison_videos": "python3 scripts/render_lesson.py --mode comparison  # comparison.mp4 (B0 vs AB) + comparison_A.mp4 (B0 vs A)",
            "verify": "python3 scripts/verify_phase1.py",
            "manifest": "python3 scripts/make_manifest.py",
        },
        "known_limitations": [
            "B0 是风格化手绘研究，不是照片级临摹；手仍偏管状/柔，指节、掌骨、拇指遮挡与白褶层次简化。",
            "仅局部视口；未做整图 R0/Q、全局 60 候选搜索、真人学习者试验。",
            "T 为固定计时模型估计，非真人实测；教学效果未做真人验证。",
            "审查为单模型环境独立上下文审查，不是人类画师盲评。",
            "参考图与提案默认示例不一致；若本意为默认图则 M1 须重做。",
            "视频为无声有损 H.264；画布末帧逐像素核对，成片末帧解码核对仅作一致性证据。",
        ],
    }
    (ROOT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print("wrote manifest.json with", len([f for f in files if f.get("exists")]), "existing deliverables")
    missing = [f["path"] for f in files if not f.get("exists")]
    if missing:
        print("MISSING:", missing)


if __name__ == "__main__":
    main()
