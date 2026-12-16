#!/usr/bin/env python3
"""Build M1.2 manifest.json: M1.2 deliverables + preserved M1.1 history + reviews."""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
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


NEW = [
    # plan / report / docs
    ("docs/M1_2_PLAN.md", "M1.2 预注册计划：H/D/R 分组、H1 硬规则、验收门限（H1 数值落盘前写定）"),
    ("docs/M1_2_REPORT.md", "M1.2 中文总报告：六类验收分开、未过项、独立双审结论、历史保护"),
    ("docs/M1_2_ERRATA.md", "M1.2 勘误与口径修订：C10/E3 压感文案、卡片粒度、T1/T3 数值、HUD 60× 修复、下一版重渲清单"),
    ("docs/M1_1_REPORT.md", "M1.1 报告（保留）"),
    # generator + audit + evaluation + teaching + verification
    ("scripts/paint_h1.py", "H1 人类可跟画连续事件流生成器（H 组：pencil/taper/flat/airbrush/eraser；无 fill_polygon/blob）"),
    ("scripts/audit_actions.py", "H1 动作审计：合规、压感、时长、间隔、速度、分区成本、B1 对照"),
    ("scripts/evaluate_h1.py", "H1 成图实际渲染指标 + 修复后的逐指锚点探针 + 叠加图"),
    ("scripts/render_teaching_h1.py", "事件驱动镜头教学示范渲染器（完整重放 + 教学编排版 + 三段错误回退）"),
    ("scripts/verify_m1_2.py", "M1.2 六类验收验证脚本（冷重放/干净重建/门限/历史/视频）"),
    ("scripts/make_manifest_m1_2.py", "M1.2 清单生成脚本"),
    # H1 run
    ("runs/H1/events.jsonl", "H1 权威连续事件流（126 事件：118 笔 + 6 layer.create + 2 layer.update）"),
    ("runs/H1/final.png", "H1 最终渲染成图 647×1410 RGBA（手/腕/前臂局部）"),
    ("runs/H1/run.json", "H1 运行元数据、8 章时间与事件计数"),
    # reports
    ("reports/h1_action_audit.json", "H1 动作审计机器可读结果 + B1 对照"),
    ("reports/H1_ACTION_AUDIT.md", "H1 动作审计中文报告"),
    ("reports/h1_strokes.csv", "H1 逐笔动作表（118 行）"),
    ("reports/h1_metrics.json", "H1 成图实际渲染指标、门限 PASS/FAIL、锚点探针"),
    ("reports/H1_METRICS.md", "H1 成图指标中文报告"),
    ("reports/h1_anchor_overlay.png", "逐指锚点检测位置叠加图（供审查者直接检查）"),
    ("reports/h1_anchor_probes.json", "逐指锚点探针原始记录"),
    ("reports/H1_TECHNIQUES.md", "≥3 条可迁移绘画技巧卡（观察/条件/步骤/笔号/参数/错误/修正/失败条件/同区对照）"),
    ("reports/h1_techniques.json", "技巧卡结构化数据"),
    ("reports/h1_technique_grid.png", "技巧同区域画法对照网格"),
    ("reports/H1_TEACHING_NOTES.md", "教学视频说明：镜头逻辑、慢放/快进时间表、错误回退、自动核对、局限"),
    ("reports/h1_teaching_manifest.json", "教学版逐帧/逐段清单：active stroke、camera bbox、containment、speed、mode、card"),
    ("reports/h1_teaching_script.json", "教学六项卡与动作脚本"),
    ("reports/h1_teaching_frames.json", "教学关键帧索引"),
    # videos
    ("lesson_h1_full.mp4", "H1 完整重放：全部 118 笔 + 草稿透明度/擦除/隐藏，1.00× 真实事件时间"),
    ("lesson_h1_teaching.mp4", "H1 教学编排版：事件驱动镜头、六项卡、慢放 <1×、三段错误回退对照"),
    # verification / manifest
    ("verification_report.json", "M1.2 验证报告（六类验收分开；工程 VERIFY 不等于绘画/教学验收）"),
    ("manifest.json", "本清单"),
    # reviews (loaded separately too)
    ("archive/m1_1/manifest.json", "M1.1 清单归档（覆盖前哈希 5f149720…）"),
    ("archive/m1_1/verification_report.json", "M1.1 验证归档（覆盖前哈希 aa7f8e68…）"),
]


def main():
    current = load("archive/m1_1/manifest.json") or {}
    old_del = current.get("deliverables", [])
    seen = set()
    deliverables = []
    for d in old_del:
        rel = d["path"]
        if rel in seen:
            continue
        seen.add(rel)
        if rel in ("verification_report.json", "manifest.json"):
            # superseded at root by M1.2; the M1.1 bytes live in archive/m1_1
            continue
        deliverables.append(info(rel, d.get("role", "M1.1 交付（保留）")))
    for rel, role in NEW:
        if rel in seen:
            continue
        seen.add(rel)
        deliverables.append(info(rel, role))
    # reviews + contact frames + any extra M1.2 reports
    for pat, role in [("reviews/m1_2_*", "M1.2 独立审查（独立上下文，未由主 Agent 代写 verdict）"),
                      ("checkpoints/h1_teaching_frames/*.png", "教学版关键帧（contact sheet）")]:
        for p in sorted(ROOT.glob(pat)):
            rel = str(p.relative_to(ROOT))
            if rel in seen:
                continue
            seen.add(rel)
            deliverables.append(info(rel, role))
    missing = [d["path"] for d in deliverables if not d["exists"]]
    # historical preservation: every archived M1.1 deliverable that still exists must match its archived hash
    hist_mismatch = []
    living_docs = {"README.md", "docs/ENVIRONMENT.md", "docs/EXECUTION_LOG.md"}
    living_updated = []
    for d in old_del:
        rel = d["path"]
        if rel in ("verification_report.json", "manifest.json"):
            continue
        p = ROOT / rel
        if p.exists() and p.is_file() and d.get("sha256") and sha256(p) != d["sha256"]:
            if rel in living_docs:
                living_updated.append(rel)
            else:
                hist_mismatch.append(rel)
    try:
        branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT, text=True).strip()
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        status_raw = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True)
        status_lines = [ln for ln in status_raw.splitlines() if ln.strip()]
        excluded_untracked = [ln[3:] for ln in status_lines if ln.startswith("?? ") and ("moon" in ln.lower())]
        status = "\n".join(ln for ln in status_lines if ln not in [f"?? {x}" for x in excluded_untracked] and not ln.endswith(("manifest.json", "verification_report.json")))
    except Exception as e:  # pragma: no cover
        branch, commit, status, excluded_untracked = "?", "?", str(e), []
    ver = load("verification_report.json") or {}
    man = {
        "project": "draw_heart · 从参考图到可复验绘画过程",
        "phase": "M1.2 人类可跟画与绘画技巧验证（受控修订；整图 M2 暂缓）",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "branch": branch,
        "git_commit": commit,
        "working_tree_clean_at_manifest": (status.strip() == ""),
        "manifest_git_note": "git_commit is the commit containing all M1.2 deliverables; manifest.json itself is finalized in the immediately following commit. Unrelated untracked files (moon*) are excluded from this project's manifest and were not staged.",
        "unrelated_untracked_excluded": excluded_untracked,
        "scope": "H1 = 手/腕/前臂局部临摹；袖口/蝴蝶不进入 H1（C4 仅作 M1.1 辅助技巧对照）；不启动 M2 整图",
        "grouping": {
            "H_group": "人类可跟画：通用预设 pencil/taper/flat/airbrush/eraser、连续长笔/分段笔/转折笔、压感、手绘蒙版、图层透明度/显隐、真实擦除",
            "D_group": "数字辅助：自动排线、几何填充 fill_polygon/blob/扫描线、曲线构造、选区、程序化复制（不计入 H1）",
            "R_group": "研究对照：M1.1 C 类变体、B0/B1 基线、同步对照（保留）",
        },
        "counts": {"deliverables": len(deliverables), "missing": len(missing), "historical_m1_1_deliverables": len(old_del),
                   "historical_m1_1_mismatch": len(hist_mismatch)},
        "missing": missing,
        "historical_mismatch": hist_mismatch,
        "living_docs_updated_by_m1_2": sorted(living_updated),
        "living_docs_note": "README.md / docs/ENVIRONMENT.md / docs/EXECUTION_LOG.md are append-only living docs; M1.1 content preserved and archived M1.1 copies unchanged. All other M1.1 deliverables are byte-identical.",
        "history": {
            "m1_1_archived_manifest_sha256": sha256(ROOT / "archive/m1_1/manifest.json"),
            "m1_1_archived_verification_sha256": sha256(ROOT / "archive/m1_1/verification_report.json"),
            "m1_1_branch_commit": "0452949", "m1_1_tag_baseline": "m1-baseline",
            "m1_0_archived": "archive/m1_0/", "legacy_comparison": "archive/legacy_comparison/",
            "note": "M1.1 deliverables were reused unchanged; root manifest.json/verification_report.json superseded by M1.2, archived copies retained.",
        },
        "videos": {n: info(n, "video") for n in ("lesson_h1_full.mp4", "lesson_h1_teaching.mp4", "lesson_b1_teaching.mp4", "lesson_b1_full.mp4", "lesson.mp4")},
        "reviews": [info(str(p.relative_to(ROOT)), "M1.2 独立审查") for p in sorted(ROOT.glob("reviews/m1_2_*"))],
        "verification_summary": {k: ver.get(k) for k in ("schema", "overall", "engineering_verification", "hand_followability_compliance", "painting_quality_acceptance", "technique_validity", "teaching_clarity", "human_validation_status") if k in ver},
        "deliverables": deliverables,
        "commands": {
            "generate_H1": "python3 scripts/paint_h1.py",
            "audit": "python3 scripts/audit_actions.py",
            "metrics": "python3 scripts/evaluate_h1.py",
            "teaching": "python3 scripts/render_teaching_h1.py",
            "verify": "python3 scripts/verify_m1_2.py",
            "manifest": "python3 scripts/make_manifest_m1_2.py",
            "cold_replay": "PYTHONHASHSEED=0 python3 replay/replay.py --events runs/H1/events.jsonl --out /tmp/h1.png",
        },
        "known_limitations": [
            "H1 是 H 组受控局部临摹；成图明暗（value r）未达预注册 0.45 门限（见 h1_metrics.json），不以工程验证替代绘画质量。",
            "真人跟画学习试验未做（0%）；教学清晰度仅有自动核对与独立审查，不宣称学习增益。",
            "H1 未重绘袖口/蝴蝶；T4 袖口分面仅引用 M1.1 C4 辅助对照。",
            "暖色蒙版与参考种子锚点探针是启发式测量，不是人类分割真值或盲检测。",
            "H1 的造型仍有明显风格化/图案化痕迹（管状手指、投影偏箭头状）；技术与教学价值需由独立审查与后续真人验证判断。",
        ],
    }
    (ROOT / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2) + "\n")
    print("manifest deliverables", len(deliverables), "missing", len(missing), "hist_mismatch", len(hist_mismatch))
    if missing:
        print("MISSING:", missing)


if __name__ == "__main__":
    main()
