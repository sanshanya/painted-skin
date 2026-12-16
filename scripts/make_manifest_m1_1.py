#!/usr/bin/env python3
"""Build M1.1 manifest.json: M1.0 deliverables (unchanged) + B1/C/teaching/sync/reviews."""
from __future__ import annotations
import hashlib
import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def info(rel: str, role: str) -> dict:
    p = ROOT / rel
    return {"path": rel, "role": role, "exists": p.exists(), "bytes": p.stat().st_size if p.exists() else None,
            "sha256": sha256(p) if p.exists() and p.is_file() else None}


def load(rel: str):
    p = ROOT / rel
    return json.loads(p.read_text()) if p.exists() else None


def main():
    old = load("archive/m1_0/manifest.json") or {}
    old_del = old.get("deliverables", [])
    deliverables = [(d["path"], d.get("role", "")) for d in old_del]
    for rel, role in [("lesson.mp4", "B0 基线完整逐笔教学视频（保留）")]:
        if rel not in [d[0] for d in deliverables]:
            deliverables.append((rel, role))
    new = [
        # B1
        ("scripts/paint_b1.py", "B1 结构修订稿生成脚本（真实 libmypaint 事件，四阶段）"),
        ("runs/B1/events.jsonl", "B1 权威事件流（1454 笔 / 1468 事件）"),
        ("runs/B1/final.png", "B1 最终成图 647×1410 RGBA"),
        ("runs/B1/run.json", "B1 运行元数据与 10 章章节"),
        ("runs/B1_skeleton/events.jsonl", "B1 阶段 1 骨架事件流"),
        ("runs/B1_skeleton/final.png", "B1 阶段 1 骨架检查点"),
        ("runs/B1_silhouette/events.jsonl", "B1 阶段 2 纯色剪影事件流"),
        ("runs/B1_silhouette/final.png", "B1 阶段 2 纯色剪影检查点"),
        ("runs/B1_value/events.jsonl", "B1 阶段 3 明暗体积事件流"),
        ("runs/B1_value/final.png", "B1 阶段 3 明暗体积检查点"),
        ("runs/B1/checkpoints/01_skeleton.png", "B1 四阶段检查点 01 骨架（带说明条）"),
        ("runs/B1/checkpoints/02_silhouette.png", "B1 四阶段检查点 02 纯色剪影（带说明条）"),
        ("runs/B1/checkpoints/03_value.png", "B1 四阶段检查点 03 明暗体积（带说明条）"),
        ("runs/B1/checkpoints/04_final.png", "B1 四阶段检查点 04 最终细节（带说明条）"),
        ("runs/B1/checkpoints/raw_01_skeleton.png", "B1 骨架成图 RGB 转换（逐像素等于 runs/B1_skeleton/final.png）"),
        ("runs/B1/checkpoints/raw_02_silhouette.png", "B1 剪影成图 RGB 转换（逐像素等于 runs/B1_silhouette/final.png）"),
        ("runs/B1/checkpoints/raw_03_value.png", "B1 明暗体积成图 RGB 转换（逐像素等于 runs/B1_value/final.png）"),
        ("runs/B1/checkpoints/raw_04_final.png", "B1 最终成图 RGB 转换（逐像素等于 runs/B1/final.png）"),
        # structure metrics
        ("scripts/structure_metrics.py", "绝对结构误差检查脚本（参考 vs B0/B1）"),
        ("reports/structure_metrics.json", "绝对结构误差指标与预注册门限结果"),
        ("reports/structure_curves.csv", "掌/腕/前臂轮廓宽度曲线（参考/B0/B1）"),
        ("reports/structure_overlays/reference_contour.png", "参考轮廓提取叠加"),
        ("reports/structure_overlays/B0_contour_overlay.png", "B0 轮廓 vs 参考"),
        ("reports/structure_overlays/B1_contour_overlay.png", "B1 轮廓 vs 参考"),
        # C experiments
        ("scripts/paint_c_variants.py", "C 类画法重构实验生成脚本"),
        ("scripts/evaluate_c.py", "C 类实验评估脚本"),
        ("reports/c_experiments.json", "C 类实验指标（固定 time_scale=1.0）"),
        ("reports/C_EXPERIMENTS.md", "C 类实验中文报告"),
        ("reports/c_variants_grid.png", "C 类 12 变体联系表"),
        # sync comparison
        ("scripts/render_comparison_sync.py", "同动作完成状态对齐对照视频渲染脚本"),
        ("reports/comparison_sync.json", "同步对照指标（legacy 78% vs 同笔完成状态）"),
        ("comparison.mp4", "B0 vs AB 同步对照（16.5s，s0217 完成状态主暂停）"),
        ("comparison_A.mp4", "B0 vs A 同步对照（16.5s）"),
        ("comparison_B.mp4", "B0 vs B 同步对照（16.5s）"),
        ("checkpoints/comparison_pause.png", "AB 同步对照 s0217 腕部转折暂停帧"),
        ("checkpoints/comparison_A_pause.png", "A 同步对照 s0217 暂停帧"),
        ("checkpoints/comparison_B_pause.png", "B 同步对照 s0217 暂停帧"),
        ("archive/legacy_comparison/comparison.mp4", "旧 78% 总时长暂停版 AB（归档，未改）"),
        ("archive/legacy_comparison/comparison_A.mp4", "旧 78% 总时长暂停版 A（归档，未改）"),
        ("archive/legacy_comparison/comparison_pause.png", "旧版暂停帧（归档）"),
        # teaching
        ("scripts/render_teaching_b1.py", "B1 完整重放 + 教学编排版渲染脚本"),
        ("lesson_b1_full.mp4", "B1 完整逐笔重放（1080×1920@12fps，约 6 分 18 秒）"),
        ("lesson_b1_teaching.mp4", "B1 教学编排版（1920×1080@20fps，160s，15/30/20/15/10/10）"),
        ("reports/full_replay_b1.json", "B1 完整重放元数据/哈希/ffprobe"),
        ("reports/teaching_b1.json", "教学编排版元数据/分配/哈希/ffprobe"),
        ("scripts/check_lesson_text.py", "文案-动作方向自动检查脚本"),
        ("reports/lesson_text_check.json", "文案-动作方向自动检查结果"),
        ("docs/M1_1_REPORT.md", "M1.1 中文报告（四类验收分列）"),
        ("docs/M1_1_PLAN.md", "M1.1 计划（预注册门限与分工）"),
        ("scripts/verify_m1_1.py", "M1.1 一键验证脚本（四类验收分列）"),
        ("scripts/make_manifest_m1_1.py", "M1.1 清单生成脚本"),
        ("archive/m1_0/manifest.json", "M1.0 清单归档"),
        ("archive/m1_0/verification_report.json", "M1.0 验证报告归档"),
        ("reviews/m1_1_alignment.json", "M1.1 独立对齐/结构审查（JSON）"),
        ("reviews/m1_1_alignment.md", "M1.1 独立对齐/结构审查（中文）"),
        ("reviews/m1_1_detail.json", "M1.1 独立细节/教学审查（JSON）"),
        ("reviews/m1_1_detail.md", "M1.1 独立细节/教学审查（中文）"),
    ]
    for i in range(1, 13):
        for suf, role in [("events.jsonl", "事件流"), ("final.png", "成图"), ("run.json", "元数据")]:
            pass
    # C runs
    cj = load("reports/c_experiments.json") or {}
    for v in cj.get("variants", []):
        name = v.get("name") or v.get("id")
        if name:
            new.append((f"runs/{name}/events.jsonl", f"C 实验 {name} 事件流"))
            new.append((f"runs/{name}/final.png", f"C 实验 {name} 成图"))
            new.append((f"runs/{name}/run.json", f"C 实验 {name} 元数据"))
    if (ROOT / "runs/C_best").exists():
        for suf, role in [("events.jsonl", "事件流"), ("final.png", "成图"), ("run.json", "元数据")]:
            new.append((f"runs/C_best/{suf}", f"C_best 组合 {role}"))
    deliverables += new

    files = [info(rel, role) for rel, role in deliverables]
    # dedupe by path
    seen, uniq = set(), []
    for f in files:
        if f["path"] not in seen:
            seen.add(f["path"]); uniq.append(f)
    files = uniq
    vr = load("verification_report.json") or {}
    reviews = {}
    for fn in ["m1_1_alignment.json", "m1_1_detail.json"]:
        j = load(f"reviews/{fn}") or {}
        reviews[fn] = {"verdict": j.get("verdict"), "confidence": j.get("confidence"), "reviewer_id": j.get("reviewer_id"),
                       "role": j.get("role"), "g3_decision": j.get("g3_decision"), "summary": j.get("summary"),
                       "findings_count": len(j.get("findings", [])), "required_revisions": j.get("required_revisions", [])}
    try:
        sysver = platform.platform()
    except Exception:
        sysver = ""
    manifest = {
        "project": "逐笔绘画教学系统",
        "phase": "M1.1 结构修订 + C 类画法重构 + 教学/对照同步",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "timezone_note": "UTC; local execution Asia/Hong_Kong (UTC+8)",
        "scope": {
            "M0": "离线画布 + libmypaint 适配 + 五预设校准 + 冷重放一致",
            "M1.0": "B0 基线 + A/B/AB 优化研究 + 旧双审与旧对照视频（归档保留）",
            "M1.1": "以参考图为准的 B1 结构修订稿：骨架→纯色剪影→明暗体积→最终细节四检查点；绝对结构误差；C1 手指 / C2 腕 / C3 前臂 / C4 袖口 各 ≥2 种实质不同画法（固定 time_scale=1.0）；同动作完成状态对齐对照视频；B1 完整逐笔重放 + 教学编排版；重新独立双审与四类分离验收",
            "not_in_scope": ["整图 1727×2428 八阶段 R0/Q", "全局 60 候选搜索", "真人学习者试验（仍 0%）", "照片级写实重画"],
        },
        "reference": old.get("reference"),
        "environment": {"platform": sysver, "python": platform.python_version(), "ffmpeg": subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[0],
                        "fonts": ["/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/STHeiti Medium.ttc"]},
        "versions": {
            "B0": {"events_sha256": sha256(ROOT / "runs/B0/events.jsonl"), "final_sha256": sha256(ROOT / "runs/B0/final.png"), "n_strokes": 280, "n_events": 293, "role": "历史基线（保留）"},
            "A": {"events_sha256": sha256(ROOT / "runs/A/events.jsonl"), "final_sha256": sha256(ROOT / "runs/A/final.png")},
            "B": {"events_sha256": sha256(ROOT / "runs/B/events.jsonl"), "final_sha256": sha256(ROOT / "runs/B/final.png")},
            "AB": {"events_sha256": sha256(ROOT / "runs/AB/events.jsonl"), "final_sha256": sha256(ROOT / "runs/AB/final.png")},
            "B1": {"events_sha256": sha256(ROOT / "runs/B1/events.jsonl"), "final_sha256": sha256(ROOT / "runs/B1/final.png"), "n_strokes": 1454, "n_events": 1468, "role": "结构修订候选（G3 未通过，尚未成为新优化基准）"},
        },
        "m1_1": {
            "structure_gates": (vr.get("painting_quality_acceptance") or {}).get("b1_gates"),
            "g3_passed": (vr.get("painting_quality_acceptance") or {}).get("g3_passed"),
            "failed_gates": (vr.get("painting_quality_acceptance") or {}).get("failed_gates"),
            "sync_summary": (vr.get("teaching_validation") or {}).get("sync_summary"),
            "c_experiment_regions": list((vr.get("optimization_acceptance") or {}).get("regions", {}).keys()),
            "new_optimization_baseline": (vr.get("optimization_acceptance") or {}).get("new_baseline"),
        },
        "videos": {"lesson.mp4": (vr.get("engineering_verification") or {}).get("videos", {}).get("lesson.mp4"),
                   "lesson_b1_full.mp4": (vr.get("engineering_verification") or {}).get("videos", {}).get("lesson_b1_full.mp4"),
                   "lesson_b1_teaching.mp4": (vr.get("engineering_verification") or {}).get("videos", {}).get("lesson_b1_teaching.mp4"),
                   "comparison.mp4": (vr.get("engineering_verification") or {}).get("videos", {}).get("comparison.mp4"),
                   "comparison_A.mp4": (vr.get("engineering_verification") or {}).get("videos", {}).get("comparison_A.mp4"),
                   "comparison_B.mp4": (vr.get("engineering_verification") or {}).get("videos", {}).get("comparison_B.mp4")},
        "reviews": reviews,
        "verification": {"file": "verification_report.json", "overall": vr.get("overall"),
                         "engineering_pass": (vr.get("engineering_verification") or {}).get("pass"),
                         "g3_passed": (vr.get("painting_quality_acceptance") or {}).get("g3_passed")},
        "deliverables": files,
        "commands": {
            "unit_tests": "python3 -m unittest tests.test_m0 -v",
            "b1_render": "python3 scripts/paint_b1.py --stage final --out runs/B1",
            "structure_metrics": "python3 scripts/structure_metrics.py",
            "c_experiments": "python3 scripts/paint_c_variants.py && python3 scripts/evaluate_c.py",
            "comparison_sync": "python3 scripts/render_comparison_sync.py --variants AB,A,B",
            "teaching_videos": "python3 scripts/render_teaching_b1.py --mode both",
            "lesson_text_check": "python3 scripts/check_lesson_text.py",
            "verify": "python3 scripts/verify_m1_1.py",
            "manifest": "python3 scripts/make_manifest_m1_1.py",
        },
        "known_limitations": [
            "B1 是程序化柔边数字绘画，不是照片级/原画级：明暗与参考亮度相关性仅 0.108（门限 0.45，未过），柔边云状阴影、偏圆指根仍在。",
            "绝对结构指标参考蒙版为暖色阈值启发式（±数 px）；B1 的 IoU 用作者控制多边形并集而非渲染 alpha，阈值预注册但并非人类分割真值。",
            "C 类实验是区域隔离研究（手指/腕/前臂/袖口分别落笔），不是完整场景；T 为固定计时模型估计，非真人实测。",
            "教学效果无真人试验（0%）；教学验证只覆盖设计、同步、文案-动作一致与真实视频输出。",
            "旧 B0/A/B/AB 与旧对照视频保留于 archive；旧审查结论不覆盖 M1.1。",
        ],
    }
    (ROOT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    missing = [f["path"] for f in files if not f["exists"]]
    print("wrote manifest.json:", len(files), "deliverables;", len(missing), "missing")
    if missing:
        print("MISSING:", missing)


if __name__ == "__main__":
    main()
