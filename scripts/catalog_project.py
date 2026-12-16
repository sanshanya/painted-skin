#!/usr/bin/env python3
"""Read-only project catalog: code files + one-line purpose + category -> docs/code_inventory.{json,csv}.

No painting, replay or training. Run from anywhere:
    python3 -B scripts/catalog_project.py
"""
import ast, csv, json, os, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs'

CURRENT = {
    # current mainline / shared observation and replay tools (R60–R70)
    'moon_ink.py', 'moon_ink_marks.py', 'moon_ink_refit.py', 'moon_ink_guard.py',
    'moon_ink_stack.py', 'moon_ink_check.py', 'moon_ink_process.py', 'moon_ink_review.py',
    'moon_junctions.py', 'moon_junction_paint.py', 'moon_junction_review.py', 'moon_junction_scan.py',
    'moon_analysis.py', 'moon_analyzer.py', 'moon_audit.py', 'moon_loupe.py', 'moon_patch_review.py',
    'moon_progress.py', 'moon_regions.py', 'moon_review.py', 'moon_profiles.py', 'moon_sections.py',
    'moon_relief.py', 'moon_history.py', 'moon_timeline.py', 'moon_rollback.py', 'moon_revise.py',
    'moon_prune.py', 'moon_select.py', 'moon_guard.py', 'moon_budget.py', 'moon_balance.py',
    'moon_clarity.py', 'moon_reduce_clarity.py', 'moon_clean.py', 'moon_soften.py', 'moon_fit.py',
    'moon_detail.py', 'moon_edges.py', 'moon_edge_strokes_probe.py', 'moon_contour_probe.py',
    'moon_tone_probe.py', 'moon_retouch_probe.py', 'moon_scale_probe.py', 'moon_color_blocks.py',
    'moon_align.py', 'moon_gloss.py', 'moon_gloss_marks.py', 'moon_gloss_report.py',
    'moon_water.py', 'moon_water_report.py', 'moon_glaze.py', 'moon_glaze_report.py',
    'moon_optics.py', 'moon_optics_trials.py', 'moon_optics_check.py', 'moon_optics_report.py',
    'moon_skin.py', 'moon_skin_section.py', 'moon_skin_probe.py', 'moon_skin_trials.py',
    'moon_skin_render.py', 'moon_skin_review.py', 'moon_skin_report.py', 'moon_skin_finish.py',
    'moon_lustre.py', 'moon_lustre_base.py', 'moon_lustre_finish.py', 'moon_lustre_review.py',
    'audit_moon_brush.py', 'inspect_moon_brush.py', 'validate_moon_lesson.py',
    'write_moon_manifest.py', 'make_moon_contact_sheets.py', 'render_moon_strokes.py',
    'check_moon_detail.py', 'check_moon_direct.py', 'measure_moon_clarity.py',
    'verify_moon_clarity.py', 'verify_moon_history.py', 'moon_compare_full.py',
    'moon_visible_review.py', 'moon_review_fit.py', 'moon_review_ink.py', 'moon_review_finish.py',
    'moon_review_viewer.py', 'moon_surface.py', 'moon_surface_review.py', 'moon_spray.py',
    'moon_hand_fit.py', 'moon_hand_commit.py', 'moon_hand_edges.py', 'moon_hand_finish.py',
    'moon_hand_refine.py', 'moon_hand_report.py', 'moon_hand_silhouette.py', 'moon_hand_split.py',
    'moon_hand_trace.py', 'moon_hand_verify.py', 'moon_hand_build.py', 'moon_hand_accents.py',
    'moon_silver.py', 'moon_silver_fit.py', 'moon_silver_report.py', 'moon_metal.py',
    'moon_metal_report.py', 'moon_eyes.py', 'moon_eye_fit.py', 'moon_eye_commit.py',
    'moon_lash_accents.py', 'moon_linework.py', 'moon_inlay.py', 'moon_cleanup.py',
    'moon_cleanup_report.py', 'moon_complete_lines.py', 'moon_borders.py', 'moon_accents.py',
    'moon_choose_fields.py', 'moon_finish_detail.py', 'moon_finish_fields.py', 'moon_quiet.py',
    'moon_repair.py', 'moon_direct.py', 'moon_drop_pair.py', 'moon_unspot.py', 'moon_gloss_marks.py',
}
LEGACY_PHASE1 = {
    'paint_b1.py', 'paint_c_variants.py', 'paint_h1.py', 'paint_study.py', 'paint_moon.py',
    'paint_moon_next.py', 'evaluate_c.py', 'evaluate_h1.py', 'verify_m1_1.py', 'verify_m1_2.py',
    'verify_phase1.py', 'make_manifest.py', 'make_manifest_m1_1.py', 'make_manifest_m1_2.py',
    'make_assets.py', 'make_calibration.py', 'make_presets.py', 'make_variants.py',
    'render_teaching_b1.py', 'render_teaching_h1.py', 'render_comparison_sync.py', 'render_lesson.py',
    'structure_metrics.py', 'audit_actions.py', 'check_lesson_text.py', 'compare_moon.py',
    'compare_moon_detail.py', 'compare_moon_direct.py', 'compare_moon_next.py',
    'agent_forensics.py', 'agent_probe.py', 'try_moon_eyes.py', 'view_moon_eyes.py',
    'view_moon_layers.py', 'lead_manual.py', 'lead_sweep.py', 'lead_targeted.py',
    'lead_targeted_taper.py', 'lead_water.py', 'lead_clarity.py',
}


def category(rel: str) -> str:
    p = Path(rel)
    if p.parts[0] == 'src':
        return 'core'
    if p.parts[0] == 'tests':
        return 'test'
    if p.parts[0] == 'replay':
        return 'replay'
    if p.parts[0] == 'presets':
        return 'preset'
    n = p.name
    if n in ('build_adapter.sh',):
        return 'core'
    if n == 'catalog_project.py':
        return 'tooling'
    if n == 'check_moon_replay.sh':
        return 'current_moon'
    if n.startswith('lead_ai_'):
        return 'deprecated_mlp'
    if n in LEGACY_PHASE1:
        return 'legacy_phase1_or_lead'
    if n in CURRENT:
        return 'current_moon'
    return 'moon_experiment'


def summary(path: Path) -> str:
    try:
        text = path.read_text(encoding='utf-8', errors='ignore')
        t = ast.parse(text)
        doc = (ast.get_docstring(t) or '').strip()
        if doc:
            return ' '.join(doc.split())[:240]
    except Exception:
        pass
    return ''


def main():
    rows = []
    for top in ['src', 'scripts', 'tests', 'replay', 'presets']:
        base = ROOT / top
        for p in sorted(base.rglob('*')):
            if not p.is_file() or p.suffix not in ('.py', '.c', '.sh', '.json', '.txt'):
                continue
            if 'build' in p.parts or p.name.startswith('_upstream'):
                continue
            rel = str(p.relative_to(ROOT))
            st = p.stat()
            rows.append(dict(path=rel, category=category(rel), bytes=st.st_size,
                             modified=time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime)),
                             summary=summary(p) if p.suffix == '.py' else ''))
    rows.sort(key=lambda r: (r['category'], r['path']))
    OUT.mkdir(exist_ok=True)
    (OUT / 'code_inventory.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    with (OUT / 'code_inventory.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['path', 'category', 'summary', 'bytes', 'modified'])
        w.writeheader(); w.writerows(rows)
    from collections import Counter
    print('total', len(rows), dict(Counter(r['category'] for r in rows)))


if __name__ == '__main__':
    main()
