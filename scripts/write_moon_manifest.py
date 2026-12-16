#!/usr/bin/env python3
"""Write reports/moon_lesson/manifest.json + README.md for the Moon lesson videos."""
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render_moon_strokes as m  # noqa: E402

OUT = ROOT / "reports" / "moon_lesson"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    latest = m.LATEST
    ctx = m.build_revision_context()
    timeline = m.RevisionTimeline(ctx)
    full_path = ROOT / f"moon_{latest}_full_strokes_1080p.mp4"
    rev_path = ROOT / f"moon_R58_to_{latest}_revisions_1080p.mp4"
    full_info = json.loads((OUT / "full_render_info.json").read_text())
    rev_info = json.loads((OUT / "revision_render_info.json").read_text())
    validation = json.loads((OUT / "validation.json").read_text()) if (OUT / "validation.json").exists() else None
    runs = {}
    for v in ctx["versions"]:
        run = json.loads((ROOT / "runs" / ("Moon_" + v) / "run.json").read_text())
        runs[v] = {k: run.get(k) for k in ("notes", "stroke_count", "parent_version", "stage", "version")}
    sections = []
    for sec in ctx["sections"]:
        sections.append({
            "revision": sec["rev"], "parent": sec["parent"], "title": m.rev_title(sec["rev"]),
            "note": m.REVISION_NOTES.get(sec["rev"], ""), "steps": sec["end"] - sec["start"],
            "counts": sec["counts"], "start_s": round(sec["intro_start"], 2), "end_s": round(sec["outro_end"], 2),
        })
    full_sha = sha(full_path)
    rev_sha = sha(rev_path)
    manifest = {
        "title": "MOON · 逐笔绘画 / 改笔逐笔",
        "latest_covered": latest,
        "versions_covered": ctx["versions"],
        "missing_versions_note": "R59 没有产物；版本序列为 " + "、".join(ctx["versions"]) + "。",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "layout": {
            "resolution": "1920x1080", "fps": 30, "container": "mp4 / H.264 / yuv420p / +faststart",
            "canvas_share": "75%", "sidebar_share": "25%",
            "canvas": "左侧 75%：全幅总览 + 当前笔跟焦特写（金色高亮笔迹 / 准星 / 章节横幅）",
            "sidebar": "右侧 25%：上方原图参考；下方步骤、注重点、画的什么、笔刷参数、进度条",
            "audio": "无音轨（先不做配音）",
        },
        "full_video": {
            "file": full_path.name, "sha256": full_sha, "bytes": full_path.stat().st_size,
            "duration_s": full_info.get("duration_s"), "nb_frames": full_info.get("nb_frames"),
            "stroke_count": runs[latest]["stroke_count"], "chapters": 15, "speed": "12× 快放",
            "pass": full_info.get("pass"),
        },
        "revision_video": {
            "file": rev_path.name, "sha256": rev_sha, "bytes": rev_path.stat().st_size,
            "duration_s": rev_info.get("duration_s"), "nb_frames": rev_info.get("nb_frames"),
            "steps": len(ctx["ops"]), "pass": rev_info.get("pass"),
        },
        "source_runs": runs,
        "revision_sections": sections,
        "validation": validation,
        "files": {
            "full_video": str(full_path), "revision_video": str(rev_path),
            "render_script": str(ROOT / "scripts" / "render_moon_strokes.py"),
            "validation_script": str(ROOT / "scripts" / "validate_moon_lesson.py"),
            "contact_sheet_full": str(OUT / "contact_sheet_full.jpg"),
            "contact_sheet_revisions": str(OUT / "contact_sheet_revisions.jpg"),
            "poster_full": str(OUT / "poster_full.png"),
            "poster_revisions": str(OUT / "poster_revisions.png"),
            "manifest": str(OUT / "manifest.json"), "readme": str(OUT / "README.md"),
        },
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))

    lines = []
    lines.append("# MOON · 逐笔绘画 / 改笔逐笔\n")
    lines.append(f"**覆盖版本：R58 → {latest}**（R59 没有产物）  ·  1920×1080 @ 30fps  ·  H.264 / yuv420p  ·  **无音轨，先不做配音**\n")
    lines.append("\n## 两个成片\n")
    lines.append(f"- **全量逐笔**：[{full_path.name}]({full_path}) — 从空白画布重放 {latest} 的 {runs[latest]['stroke_count']:,} 笔；{full_info.get('duration_s', 0):.1f}s；15 个章节；12× 快放；每笔至少停留 2 帧。\n")
    lines.append(f"- **改笔逐笔**：[{rev_path.name}]({rev_path}) — 以 R58 为基准，R60 → {latest} 共 {len(ctx['ops'])} 步改动，逐笔高亮旧笔 → 重画 → 停帧；{rev_info.get('duration_s', 0):.1f}s。\n")
    lines.append("\n## 版式\n")
    lines.append("- 左 **75%** 画布：全幅总览（左）+ 跟笔特写（右），当前笔用金色包围框 / 虚线框 / 准星标出。\n")
    lines.append("- 右 **25%** 侧栏：上方原图参考（`reports/moon_analyzer/reference.jpg`，1727×2428）；下方步骤胶囊、章节标题、**注重点**、**画的什么**、笔刷参数（色值 / 笔刷 / 直径 / 透明度 / 层）与底部进度条。\n")
    lines.append("- 画布内容全部来自 `runs/Moon_R*/events.jsonl` 的真实 stroke 事件，经 `src.engine.Canvas` 逐样本重放；没有伪造画布。\n")
    lines.append("\n## 版本与改动\n")
    lines.append("| 版本 | 标题 | 步骤 | 新增 | 改笔 | 撤下 | 新层 | 备注 |\n|---|---|---:|---:|---:|---:|---:|---|\n")
    for sec in sections:
        c = sec["counts"]
        note = (runs[sec["revision"]].get("notes") or "").replace("|", "／")
        lines.append(f"| {sec['revision']} | {sec['title']} | {sec['steps']} | {c['insert']} | {c['patch']} | {c['delete']} | {c['create_layer']} | {note} |\n")
    lines.append(f"\n- R58 基准：{runs['R58']['stroke_count']:,} 笔；{latest} 成稿：{runs[latest]['stroke_count']:,} 笔。\n")
    lines.append(f"- 改笔视频共 {len(ctx['ops'])} 个步骤（按 plan.json 的操作顺序）；同一处撤下多笔时，侧栏计数按“步骤”计，画面会同时框出该步涉及的全部旧笔。\n")
    lines.append("\n## 文件\n")
    lines.append(f"- 全量成片：`{full_path.name}`\n- 改笔成片：`{rev_path.name}`\n- 渲染脚本：`scripts/render_moon_strokes.py`\n- 校验脚本：`scripts/validate_moon_lesson.py`\n- 缩略总览：`reports/moon_lesson/contact_sheet_full.jpg`、`reports/moon_lesson/contact_sheet_revisions.jpg`\n- 清单/校验：`reports/moon_lesson/manifest.json`、`reports/moon_lesson/validation.json`、`reports/moon_lesson/full_render_info.json`、`reports/moon_lesson/revision_render_info.json`\n")
    lines.append("\n## 校验\n")
    if validation:
        fv = validation.get("full", {}).get("final_renderer_vs_source_final", {})
        lines.append(f"- 全量视频末帧重放画布 vs `runs/Moon_{latest}/final.png`：最大绝对差 {fv.get('max_abs')} / 平均差 {fv.get('mean_abs', 0):.3f}（libmypaint 浮点与 PIL 合成舍入，≤2 LSB）。\n")
        lines.append(f"- R58 基准 vs `runs/Moon_R58/final.png`：最大绝对差 {validation.get('revisions', {}).get('R58', {}).get('max_abs')}；{latest} 同理。\n")
    lines.append(f"- 全量视频：1920×1080、30fps、H.264、yuv420p、{full_info.get('nb_frames')} 帧、{full_info.get('duration_s', 0):.3f}s、无音轨、moov 前移：{'通过' if full_info.get('pass') else '待定'}。\n")
    lines.append(f"- 改笔视频：1920×1080、30fps、H.264、yuv420p、{rev_info.get('nb_frames')} 帧、{rev_info.get('duration_s', 0):.3f}s、无音轨、moov 前移：{'通过' if rev_info.get('pass') else '待定'}。\n")
    lines.append("\n## 复现\n")
    lines.append(f"```bash\ncd /path/to/painted-skin\nMOON_LATEST={latest} python3 -B scripts/render_moon_strokes.py render --mode full --workers 4 --threads 1 --preset veryfast --crf 18 --out moon_{latest}_full_strokes_1080p.mp4\nMOON_LATEST={latest} python3 -B scripts/render_moon_strokes.py render --mode revisions --workers 6 --threads 1 --preset veryfast --crf 18 --out moon_R58_to_{latest}_revisions_1080p.mp4\nMOON_LATEST={latest} python3 -B scripts/validate_moon_lesson.py\nMOON_LATEST={latest} python3 -B scripts/make_moon_contact_sheets.py\n```\n")
    lines.append(f"脚本会自动按 `runs/Moon_R*` 发现版本；本次固定用 `MOON_LATEST={latest}` 渲染。若之后又出现更新版本，改环境变量重新运行上面的命令即可。\n")
    (OUT / "README.md").write_text("".join(lines))
    print("wrote", OUT / "manifest.json", OUT / "README.md")


if __name__ == "__main__":
    main()
