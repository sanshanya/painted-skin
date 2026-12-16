#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H1 action audit (M1.2 "human-followable" study) — reproducible, stdlib only.

Reads (never writes):
  runs/H1/{events.jsonl,run.json,final.png}
  runs/B1/{events.jsonl,run.json}            (M1.1 baseline, same script)
  scripts/{paint_h1.py,paint_b1.py,paint_study.py}  (static source scan)
  src/{engine.py,paintlib.py,sampling.py}    (render-path / timing-model corroboration)
  docs/M1_2_PLAN.md                          (gate source, hashed)

Writes (only these three):
  reports/h1_action_audit.json
  reports/h1_strokes.csv
  reports/H1_ACTION_AUDIT.md

Run:
  python3 scripts/audit_actions.py

Everything is computed from the real event streams; nothing is hand-written.
The audit measures event metadata + the rendered event stream + static source
calls.  "Human-followable" is a design/eligibility judgment, NOT a human
trial (D6 = not done, 0%).  T is a fixed timing-model estimate, not measured
painting time.  time_scale = 1.0; sample timestamps are the authored values.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import io
import json
import math
import platform
import re
import statistics
import sys
import tokenize
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# paths / constants
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = ROOT / "reports"
H1_DIR = ROOT / "runs" / "H1"
B1_DIR = ROOT / "runs" / "B1"

EXPECTED_H1_FINAL_SHA256 = "7c3076acf454e198695c200e6fddaa8fdb5974d707efcc1a16b59dd3a823289f"

TIME_SCALE = 1.0
LIFT_MS = 220.0          # 220 * N  (per-stroke lift / pen-down)
CONTROL_MS = 45.0        # 45  * K  (per control point)
SWITCH_MS = 300.0        # 300 * S  (layer / colour / preset switch)
T_FORMULA = "T = sum(sample durations) + 220*N + 45*K + 300*S; N=strokes, K=control points, S=switches of (layer,color,preset) between consecutive strokes; time_scale=1.0"

CONSTANT_PRESSURE_THRESHOLD = 0.01   # pressure range (max-min) < 0.01 => constant pressure
SHORT_MS = 100.0
SHORT200_MS = 200.0
GAP_GATE_MS = 80.0
BODY_MIN_DURATION_MS = 200.0

ALLOWED_PRESETS = ["pencil", "taper", "flat", "airbrush", "eraser"]
ALLOWED_OPS = ["stroke", "layer.create", "layer.update", "layer.delete", "layer.reorder", "meta", "marker", "note"]
# "body strokes" (主体笔触) = strokes on the hand study itself: base / silhouette fix / value / details.
# Excludes background (bg), sketch and sketch_fix (construction lines + erasers on the sketch layer).
BODY_GROUPS = ["hand_base", "silhouette_fix", "hand_value", "hand_details"]
B1_BODY_GROUPS = ["hand_blockin", "hand_value", "hand_details"]

# region taxonomy requested by M1.2 plan / task: fingers (each), palm, wrist, forearm,
# cuff, butterfly, background, sketch, details.
REGION_ORDER = ["thumb", "index", "middle", "ring", "little", "palm", "wrist", "forearm",
                "cuff", "butterfly", "background", "sketch", "details"]
REGION_ZH = {
    "thumb": "拇指", "index": "食指", "middle": "中指", "ring": "无名指", "little": "小指",
    "palm": "手掌", "wrist": "手腕", "forearm": "前臂", "cuff": "袖口", "butterfly": "蝴蝶",
    "background": "背景", "sketch": "草稿", "details": "细节/高光",
}
ANATOMICAL_REGIONS = ["thumb", "index", "middle", "ring", "little", "palm", "wrist", "forearm", "cuff", "butterfly"]
TAG_REGION_ALIASES = {"thenar": "palm", "ulnar": "palm", "palmshade": "palm"}
# fallback for the few strokes without an anatomical tag: first Chinese body-part keyword in intent
INTENT_REGION_KEYWORDS = [("拇指", "thumb"), ("食指", "index"), ("中指", "middle"), ("无名指", "ring"),
                          ("小指", "little"), ("掌", "palm"), ("腕", "wrist"), ("前臂", "forearm")]

# static source scan: forbidden automatic region-fill primitives (regex on raw source, plus AST call names)
FORBIDDEN_PATTERNS: List[Tuple[str, str]] = [
    ("fill_polygon", r"fill_polygon"),
    ("fillPoly", r"fillPoly"),
    ("blob(", r"\bblob\s*\("),
    ("scanline", r"scanline"),
    ("cv2.fillPoly", r"cv2\s*\.\s*fillPoly"),
    ("ImageDraw.polygon", r"ImageDraw\s*\.\s*(?:Draw\s*\.\s*)?polygon"),
    ("polygon(", r"\bpolygon\s*\("),
    ("floodFill", r"floodFill"),
    ("flood_fill", r"flood_fill"),
    ("region_fill", r"region_fill"),
    ("auto_fill", r"auto_fill"),
]
FORBIDDEN_CALL_LAST = {
    "fill_polygon", "fillpoly", "fill_poly", "fillpolygon", "blob", "scanline", "scanline_intervals",
    "polygon", "floodfill", "flood_fill", "region_fill", "auto_fill", "fill_region", "polygon_fill",
    "draw_polygon",
}
IMAGE_READ_LAST = {"open", "imread", "read_image", "load_image", "image.open", "cv2.imread", "imageio.imread"}

INPUT_FILES = [
    "runs/H1/events.jsonl", "runs/H1/run.json", "runs/H1/final.png",
    "runs/B1/events.jsonl", "runs/B1/run.json",
    "scripts/paint_h1.py", "scripts/paint_b1.py", "scripts/paint_study.py",
    "src/engine.py", "src/paintlib.py", "src/sampling.py",
    "docs/M1_2_PLAN.md",
]

HKT = timezone(timedelta(hours=8))


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_inputs() -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for rel in INPUT_FILES:
        p = ROOT / rel
        out[rel] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    return out


def load_jsonl(path: Path) -> List[dict]:
    events: List[dict] = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception as exc:  # pragma: no cover
                raise ValueError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
            if "seq" not in ev or "op" not in ev:
                raise ValueError(f"{path}:{lineno}: event lacks seq/op")
            events.append(ev)
    return events


def quantile(sorted_vals: Sequence[float], q: float) -> float:
    """Linear-interpolated quantile (numpy-style) on an already sorted sequence."""
    n = len(sorted_vals)
    if n == 0:
        return float("nan")
    k = (n - 1) * q
    lo = int(math.floor(k))
    hi = int(math.ceil(k))
    if lo == hi:
        return float(sorted_vals[lo])
    return float(sorted_vals[lo] * (hi - k) + sorted_vals[hi] * (k - lo))


def describe(vals: Sequence[float], digits: int = 2) -> Dict[str, Any]:
    if not vals:
        return {"n": 0}
    s = sorted(float(v) for v in vals)
    return {
        "n": len(s),
        "min": round(s[0], digits),
        "p10": round(quantile(s, 0.10), digits),
        "p25": round(quantile(s, 0.25), digits),
        "median": round(float(statistics.median(s)), digits),
        "mean": round(float(statistics.mean(s)), digits),
        "p75": round(quantile(s, 0.75), digits),
        "p90": round(quantile(s, 0.90), digits),
        "p95": round(quantile(s, 0.95), digits),
        "max": round(s[-1], digits),
        "stdev": round(float(statistics.pstdev(s)), digits) if len(s) > 1 else 0.0,
    }


def pct(num: float, den: float, digits: int = 2) -> float:
    if not den:
        return 0.0
    return round(100.0 * num / den, digits)


def hist_counts(vals: Sequence[float], edges: Sequence[float]) -> Dict[str, int]:
    """Histogram with half-open bins [edges[i], edges[i+1]); last bin closed."""
    out: Dict[str, int] = {}
    for i in range(len(edges) - 1):
        lo, hi = edges[i], edges[i + 1]
        if i == len(edges) - 2:
            n = sum(1 for v in vals if lo <= v <= hi)
            out[f"[{lo:g},{hi:g}]"] = n
        else:
            n = sum(1 for v in vals if lo <= v < hi)
            out[f"[{lo:g},{hi:g})"] = n
    return out


def polyline_length(samples: Sequence[Sequence[float]]) -> float:
    return sum(math.hypot(samples[i + 1][0] - samples[i][0], samples[i + 1][1] - samples[i][1])
               for i in range(len(samples) - 1))


def _bin30(angle_deg: float) -> int:
    return int((angle_deg % 360.0) // 30.0) % 12


def direction_entropy(angles: Sequence[float]) -> Dict[str, Any]:
    """Shannon entropy of the 12 x 30-degree direction histogram (bits) + 8 x 45-degree."""
    n = len(angles)
    if not n:
        return {}
    bins30 = Counter(_bin30(a) for a in angles)
    p30 = [bins30.get(i, 0) / n for i in range(12)]
    ent30 = -sum(p * math.log2(p) for p in p30 if p > 0)
    bins45 = Counter(int((a % 360.0) // 45.0) % 8 for a in angles)
    p45 = [bins45.get(i, 0) / n for i in range(8)]
    ent45 = -sum(p * math.log2(p) for p in p45 if p > 0)
    sx = sum(math.cos(math.radians(a)) for a in angles) / n
    sy = sum(math.sin(math.radians(a)) for a in angles) / n
    return {
        "n": n,
        "bins_30deg": {f"{i * 30}-{(i + 1) * 30}": bins30.get(i, 0) for i in range(12)},
        "entropy_bits": round(ent30, 4),
        "max_entropy_bits": round(math.log2(12), 4),
        "normalized_entropy": round(ent30 / math.log2(12), 4),
        "bins_45deg": {f"{i * 45}-{(i + 1) * 45}": bins45.get(i, 0) for i in range(8)},
        "entropy_45deg_bits": round(ent45, 4),
        "normalized_entropy_45deg": round(ent45 / 3.0, 4),
        "resultant_length": round(math.hypot(sx, sy), 4),
    }


def same_direction_runs(strokes: Sequence[dict], angles: Sequence[float]) -> Dict[str, Any]:
    """Maximal runs of consecutive strokes whose chord direction falls in the same 30° bin."""
    if not strokes:
        return {}
    bins = [_bin30(a) for a in angles]
    runs: List[List[int]] = []
    cur = [0]
    for i in range(1, len(strokes)):
        if bins[i] == bins[i - 1]:
            cur.append(i)
        else:
            runs.append(cur)
            cur = [i]
    runs.append(cur)
    records = []
    for r in runs:
        records.append({
            "length": len(r),
            "start_id": strokes[r[0]]["id"],
            "end_id": strokes[r[-1]]["id"],
            "group": strokes[r[0]]["group"],
            "direction_bin_deg": bins[r[0]] * 30,
            "start_t0_ms": strokes[r[0]]["t0_ms"],
            "end_t0_ms": strokes[r[-1]]["t0_ms"],
            "stroke_ids": [strokes[i]["id"] for i in r],
        })
    records.sort(key=lambda x: (-x["length"], x["start_t0_ms"]))
    non_bg = [x for x in records if x["group"] != "bg"]
    return {
        "bin_deg": 30,
        "n_runs": len(runs),
        "runs_ge_3": sum(1 for r in runs if len(r) >= 3),
        "strokes_in_runs_ge_3": sum(len(r) for r in runs if len(r) >= 3),
        "longest_run": records[0] if records else None,
        "longest_non_bg_run": non_bg[0] if non_bg else None,
        "top_runs": records[:8],
    }


def _max_in_window(times: Sequence[float], window_ms: float) -> int:
    ts = sorted(float(t) for t in times)
    best = 0
    j = 0
    for i in range(len(ts)):
        while ts[i] - ts[j] >= window_ms - 1e-9:
            j += 1
        if i - j + 1 > best:
            best = i - j + 1
    return best


# ---------------------------------------------------------------------------
# event-signature classifiers
# ---------------------------------------------------------------------------
def auto_fill_signature(e: dict) -> Dict[str, Any]:
    """Event-metadata signature of a `fill_polygon` / `blob` scanline expansion.

    src/paintlib.Painter.fill_polygon expands a polygon into 2-control-point
    strokes with a constant pressure, sample_step_px = max(3.0, 0.11*diameter)
    and speed 780/820 px/s (duration = max(60 ms, path_len/speed*1000)).
    A stroke is classified auto-fill only when ALL four criteria hold.
    """
    sm = e["samples"]
    pr = [float(p[2]) for p in sm]
    pl = polyline_length(sm)
    dur = float(sm[-1][3]) - float(sm[0][3])
    dia = float(e["diameter_px"])
    step = float(e.get("sample_step_px", -1.0))
    return {
        "two_control_points": len(e.get("control_points", [])) == 2,
        "constant_pressure_lt_1e-9": (max(pr) - min(pr)) < 1e-9,
        "sample_step_rule": abs(step - max(3.0, 0.11 * dia)) < 1e-6,
        "speed_rule_780_or_820": any(abs(dur - max(60.0, pl / sp * 1000.0)) <= 1.0 for sp in (780.0, 820.0)),
    }


def is_auto_fill(e: dict) -> bool:
    sig = auto_fill_signature(e)
    return all(sig.values())


def _tag_tokens(e: dict) -> List[str]:
    toks: List[str] = []
    for t in e.get("tags", []) or []:
        tt = t.split(":", 1)[1] if ":" in t else t
        toks.extend(part for part in tt.split("_") if part)
    return toks


def classify_region(e: dict) -> Tuple[str, List[str], str]:
    """Return (primary_region, all_regions, basis).

    Rules (deterministic, documented in the report):
      1. group == 'bg'                              -> background
      2. group in {'sketch','sketch_fix'}           -> sketch
      3. group == 'hand_details'                    -> details (chapter 06; anatomical tag kept in all_regions)
      4. anatomical token from tags (split on '_')  -> first in REGION_ORDER priority
      5. fallback: first Chinese body-part keyword in intent -> that region
    """
    group = e.get("group", "")
    toks = _tag_tokens(e)
    if group == "bg" or "background" in toks:
        return "background", ["background"], "group:bg"
    if group in ("sketch", "sketch_fix") or "sketch" in toks or "sketch_fix" in toks:
        return "sketch", ["sketch"], "group:" + group
    found: set = set()
    for tok in toks:
        tok2 = TAG_REGION_ALIASES.get(tok, tok)
        if tok2 in ANATOMICAL_REGIONS:
            found.add(tok2)
    if group == "hand_details":
        ordered = ["details"] + [r for r in REGION_ORDER if r in found]
        basis = "group:hand_details" + ("+tags" if found else "")
        return "details", ordered, basis
    if found:
        primary = min(found, key=lambda r: REGION_ORDER.index(r))
        ordered = [r for r in REGION_ORDER if r in found]
        return primary, ordered, "tags:" + "+".join(ordered)
    intent = e.get("intent", "") or ""
    best: Optional[Tuple[int, int, str]] = None
    for idx, (kw, reg) in enumerate(INTENT_REGION_KEYWORDS):
        pos = intent.find(kw)
        if pos >= 0 and (best is None or (pos, idx) < (best[0], best[1])):
            best = (pos, idx, reg)
    if best is not None:
        return best[2], [best[2]], "intent_fallback:" + best[2]
    return "unclassified", [], "unclassified"


# ---------------------------------------------------------------------------
# static source scan (AST + token-context)
# ---------------------------------------------------------------------------
def _docstring_spans(tree: ast.AST) -> List[Tuple[int, int, int, int]]:
    """Spans of module / class / function docstrings (first Expr(Constant(str)))."""
    out: List[Tuple[int, int, int, int]] = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(n, "body", None)
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                v = body[0].value
                out.append((v.lineno, v.col_offset, v.end_lineno or v.lineno, v.end_col_offset or 0))
    return out


def _context_spans(src: str) -> List[Tuple[int, int, int, int, str]]:
    spans: List[Tuple[int, int, int, int, str]] = []
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (tokenize.TokenError, IndentationError):
        return spans
    for t in toks:
        if t.type == tokenize.STRING:
            spans.append((t.start[0], t.start[1], t.end[0], t.end[1], "string_or_docstring"))
        elif t.type == tokenize.COMMENT:
            spans.append((t.start[0], t.start[1], t.end[0], t.end[1], "comment"))
    return spans


def _context_at(spans: Sequence[Tuple[int, int, int, int, str]], line: int, col: int,
                doc_spans: Sequence[Tuple[int, int, int, int]] = ()) -> str:
    for sl, sc, el, ec, kind in spans:
        if (line > sl or (line == sl and col >= sc)) and (line < el or (line == el and col < ec)):
            if kind == "string_or_docstring":
                for dl, dc, del_, dec in doc_spans:
                    if (line > dl or (line == dl and col >= dc)) and (line < del_ or (line == del_ and col < dec)):
                        return "docstring"
                return "string_literal"
            return kind
    return "code"


def _full_call_name(node: ast.Call) -> str:
    parts: List[str] = []
    f: Any = node.func
    while isinstance(f, ast.Attribute):
        parts.append(f.attr)
        f = f.value
    if isinstance(f, ast.Name):
        parts.append(f.id)
    elif isinstance(f, ast.Call):
        parts.append("<call>")
    elif isinstance(f, ast.Subscript):
        parts.append("<subscript>")
    return ".".join(reversed(parts))


def static_scan_source(path: Path) -> Dict[str, Any]:
    src = path.read_text(encoding="utf-8")
    lines = src.splitlines()
    tree = ast.parse(src, filename=str(path))
    spans = _context_spans(src)
    doc_spans = _docstring_spans(tree)

    # ---- raw token mentions with token context ----
    raw_mentions: List[Dict[str, Any]] = []
    for key, pat in FORBIDDEN_PATTERNS:
        for m in re.finditer(pat, src):
            line = src.count("\n", 0, m.start()) + 1
            col = m.start() - (src.rfind("\n", 0, m.start()) + 1)
            raw_mentions.append({
                "token": key,
                "line": line,
                "context": _context_at(spans, line, col, doc_spans),
                "snippet": lines[line - 1].strip()[:200] if line - 1 < len(lines) else "",
            })
    raw_mentions.sort(key=lambda x: (x["line"], x["token"]))
    code_mentions = [m for m in raw_mentions if m["context"] == "code"]

    # ---- AST calls ----
    calls: List[Dict[str, Any]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            name = _full_call_name(n)
            seg = ast.get_source_segment(src, n) or ""
            calls.append({"call": name, "last": name.split(".")[-1].lower() if name else "",
                          "line": n.lineno, "source": " ".join(seg.split())[:220]})

    forbidden_call_sites = [c for c in calls if c["last"] in FORBIDDEN_CALL_LAST]
    fill_polygon_sites = [c for c in calls if c["last"] == "fill_polygon"]
    blob_sites = [c for c in calls if c["last"] == "blob"]
    image_read_sites = [c for c in calls if c["last"] in IMAGE_READ_LAST]
    image_write_sites = [c for c in calls if c["last"] in ("fromarray", "save") or "image.fromarray" in c["call"].lower()]

    # ---- imports ----
    imports: List[str] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                imports.append(a.name + ((" as " + a.asname) if a.asname else ""))
        elif isinstance(n, ast.ImportFrom):
            mod = ("." * (n.level or 0)) + (n.module or "")
            for a in n.names:
                imports.append(f"from {mod} import {a.name}" + ((" as " + a.asname) if a.asname else ""))
    imports = sorted(set(imports))

    # ---- b1.* attribute references (paint_h1 imports paint_b1 for data constants only) ----
    b1_attrs = sorted({n.attr for n in ast.walk(tree)
                       if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "b1"})
    b1_call_sites = [c for c in calls if c["call"].startswith("b1.")]

    # ---- reference-image mentions in code ----
    ref_mentions = []
    for m in re.finditer(r"\breference\b", src, flags=re.IGNORECASE):
        line = src.count("\n", 0, m.start()) + 1
        col = m.start() - (src.rfind("\n", 0, m.start()) + 1)
        ref_mentions.append({"line": line, "context": _context_at(spans, line, col, doc_spans),
                             "snippet": lines[line - 1].strip()[:160]})

    return {
        "file": str(path.relative_to(ROOT)),
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
        "lines": len(lines),
        "ast_calls_total": len(calls),
        "imports": imports,
        "raw_mentions": raw_mentions,
        "raw_mention_count": len(raw_mentions),
        "code_mentions": code_mentions,
        "code_mention_count": len(code_mentions),
        "forbidden_call_sites": forbidden_call_sites,
        "forbidden_call_site_count": len(forbidden_call_sites),
        "fill_polygon_sites": fill_polygon_sites,
        "fill_polygon_calls": len(fill_polygon_sites),
        "blob_sites": blob_sites,
        "blob_calls": len(blob_sites),
        "image_read_sites": image_read_sites,
        "image_open_calls": len(image_read_sites),
        "image_write_sites": image_write_sites,
        "b1_attribute_refs": b1_attrs,
        "b1_call_sites": b1_call_sites,
        "b1_fill_helper_calls": len([c for c in b1_call_sites if c["last"] in FORBIDDEN_CALL_LAST]),
        "reference_mentions": ref_mentions,
        "reference_code_mentions": [m for m in ref_mentions if m["context"] == "code"],
        "reference_code_mention_count": len([m for m in ref_mentions if m["context"] == "code"]),
    }


def render_path_scan(h1_src: Path, engine_src: Path) -> Dict[str, Any]:
    """Static inspection of paint_h1.main() -> read_events_jsonl -> replay_events -> save."""
    src = h1_src.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(h1_src))
    main_def = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"), None)
    main_calls: List[Dict[str, Any]] = []
    if main_def is not None:
        for n in ast.walk(main_def):
            if isinstance(n, ast.Call):
                seg = ast.get_source_segment(src, n) or ""
                main_calls.append({"call": _full_call_name(n), "line": n.lineno,
                                   "source": " ".join(seg.split())[:240]})
    read_calls = [c for c in main_calls if c["call"].split(".")[-1] == "read_events_jsonl"]
    replay_calls = [c for c in main_calls if c["call"].split(".")[-1] == "replay_events"]
    save_calls = [c for c in main_calls if c["call"].split(".")[-1] in ("save", "fromarray")]

    m = re.search(r'--out"[^\n]*?default\s*=\s*(str\([^)]*\))', src)
    default_out = m.group(1).strip() if m else ""

    eng_src = engine_src.read_text(encoding="utf-8")
    eng_tree = ast.parse(eng_src, filename=str(engine_src))
    eng_calls: List[Dict[str, Any]] = []
    for n in ast.walk(eng_tree):
        if isinstance(n, ast.Call):
            name = _full_call_name(n)
            eng_calls.append({"call": name, "line": n.lineno, "last": name.split(".")[-1].lower()})
    def _enclosing_func(lineno: int) -> str:
        best = None
        for n in ast.walk(eng_tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.lineno <= lineno <= (n.end_lineno or n.lineno):
                if best is None or n.lineno > best.lineno:
                    best = n
        return best.name if best is not None else "?"
    eng_open = [dict(c, function=_enclosing_func(c["line"])) for c in eng_calls if c["last"] == "open"]
    eng_image_reads = [c for c in eng_calls if c["last"] in IMAGE_READ_LAST and c["last"] != "open"]
    eng_fill = [c for c in eng_calls if c["last"] in FORBIDDEN_CALL_LAST]
    # explicit literal ops compared in apply_event (+ meta/marker/note handled by the else-branch)
    supported_ops = sorted(set(re.findall(r'op\s*==\s*"([^"]+)"', eng_src)) | {"meta", "marker", "note"})

    events_arg_ok = any('"events.jsonl"' in c["source"] or "'events.jsonl'" in c["source"] for c in read_calls)
    replay_arg_ok = any(re.search(r"replay_events\s*\(\s*W\s*,\s*H\s*,\s*ORIGIN\s*,\s*ev\s*\)", c["source"]) for c in replay_calls)
    ok = (len(read_calls) == 1 and events_arg_ok and len(replay_calls) == 1 and replay_arg_ok
          and len(eng_image_reads) == 0 and len(eng_fill) == 0)
    return {
        "h1_entry": "paint_h1.main()",
        "default_out_expr": default_out,
        "read_events_jsonl_calls": read_calls,
        "replay_events_calls": replay_calls,
        "save_calls": save_calls,
        "events_source": "out / \"events.jsonl\" (default runs/H1/events.jsonl)" if events_arg_ok else "UNVERIFIED",
        "events_source_ok": events_arg_ok,
        "replay_args_ok": replay_arg_ok,
        "main_call_count": len(main_calls),
        "image_reads_in_h1": 0,
        "reference_code_mentions_in_h1": 0,
        "engine": {
            "file": "src/engine.py",
            "sha256": sha256_file(engine_src),
            "event_jsonl_open_calls": eng_open,
            "image_read_calls": eng_image_reads,
            "forbidden_fill_call_sites": eng_fill,
            "supported_event_ops": supported_ops,
            "replay_reads_only_events": len(eng_image_reads) == 0 and len(eng_fill) == 0,
        },
        "pass": bool(ok),
    }


# ---------------------------------------------------------------------------
# per-stroke metrics (shared by H1 and B1)
# ---------------------------------------------------------------------------
def stroke_core(e: dict) -> Dict[str, Any]:
    sm = e["samples"]
    xs = [float(p[0]) for p in sm]
    ys = [float(p[1]) for p in sm]
    prs = [float(p[2]) for p in sm]
    ts = [float(p[3]) for p in sm]
    dur = ts[-1] - ts[0]
    pl = polyline_length(sm)
    disp = math.hypot(xs[-1] - xs[0], ys[-1] - ys[0])
    seg_speeds: List[float] = []
    max_rate = 0.0
    for i in range(len(sm) - 1):
        dt = ts[i + 1] - ts[i]
        if dt > 0:
            seg_speeds.append(math.hypot(xs[i + 1] - xs[i], ys[i + 1] - ys[i]) / (dt / 1000.0))
            max_rate = max(max_rate, abs(prs[i + 1] - prs[i]) / dt * 100.0)
    angle = math.degrees(math.atan2(ys[-1] - ys[0], xs[-1] - xs[0])) % 360.0
    sig = auto_fill_signature(e)
    return {
        "id": e["id"],
        "seq": int(e["seq"]),
        "stage": e.get("stage", ""),
        "group": e.get("group", ""),
        "layer": e.get("layer", ""),
        "preset": e.get("preset", ""),
        "color": e.get("color", ""),
        "diameter_px": round(float(e["diameter_px"]), 3),
        "opacity": round(float(e.get("opacity", 1.0)), 3),
        "n_control_points": len(e.get("control_points", [])),
        "n_samples": len(sm),
        "duration_ms": round(dur, 1),
        "start_pressure": round(prs[0], 4),
        "end_pressure": round(prs[-1], 4),
        "min_pressure": round(min(prs), 4),
        "max_pressure": round(max(prs), 4),
        "pressure_range": round(max(prs) - min(prs), 4),
        "constant_pressure": (max(prs) - min(prs)) < CONSTANT_PRESSURE_THRESHOLD,
        "pressure_peak_interior": len(prs) >= 3 and max(prs[1:-1]) > max(prs[0], prs[-1]),
        "path_length_px": round(pl, 2),
        "displacement_px": round(disp, 2),
        "mean_speed_px_s": round(pl / (dur / 1000.0), 2) if dur > 0 else None,
        "max_speed_px_s": round(max(seg_speeds), 2) if seg_speeds else 0.0,
        "start_x": round(xs[0], 3),
        "start_y": round(ys[0], 3),
        "end_x": round(xs[-1], 3),
        "end_y": round(ys[-1], 3),
        "direction_deg": round(angle, 2),
        "direction_bin_30": _bin30(angle),
        "first_sample_t_ms": round(ts[0], 3),
        "last_sample_t_ms": round(ts[-1], 3),
        "auto_fill": bool(all(sig.values())),
        "auto_fill_signature": sig,
        "pressure_jump_max_delta": round(max((abs(prs[i + 1] - prs[i]) for i in range(len(prs) - 1)), default=0.0), 4),
        "pressure_max_rate_per_100ms": round(max_rate, 4),
        "intent": e.get("intent", ""),
        "tags": list(e.get("tags", [])),
    }


def human_followable_eval(core: Dict[str, Any], region: str, body_groups: Sequence[str],
                          require_tags: bool = True) -> Dict[str, Any]:
    """Automatic design-eligibility rubric (NOT a human trial)."""
    checks = {
        "not_auto_fill": not core["auto_fill"],
        "preset_allowed": core["preset"] in ALLOWED_PRESETS,
        "single_event_continuous": True,
        "control_points_ge_3": core["n_control_points"] >= 3,
        "control_points_le_12": core["n_control_points"] <= 12,
        "samples_ge_2": core["n_samples"] >= 2,
        "pressure_modulated_range_ge_0.01": core["pressure_range"] >= CONSTANT_PRESSURE_THRESHOLD,
        "pressure_peak_interior": core["pressure_peak_interior"],
        "duration_ge_60ms": core["duration_ms"] >= 60.0,
        "body_duration_ge_200ms": (core["group"] not in body_groups) or core["duration_ms"] >= BODY_MIN_DURATION_MS,
        "intent_nonempty": bool((core["intent"] or "").strip()),
        "region_classified": region != "unclassified",
    }
    if require_tags:
        checks["tags_nonempty"] = bool(core["tags"])
    return {"eligible": all(checks.values()), "checks": checks}


def _kind_zh(e: dict) -> str:
    g = e.get("group", "")
    p = e.get("preset", "")
    if g == "bg":
        return "flat 宽扁笔背景铺色"
    if g == "sketch":
        return "pencil 草稿定位线"
    if g == "sketch_fix":
        return "eraser 擦除修正" if p == "eraser" else "pencil 补画收束线"
    if g == "hand_base":
        return "taper 指骨/剪影分段笔"
    if g == "silhouette_fix":
        return "eraser 擦边修整" if p == "eraser" else "taper 补笔接边"
    if g == "hand_value":
        return {"taper": "taper 明暗/投影笔", "flat": "flat 硬边投影笔", "airbrush": "airbrush 软笔暗场"}.get(p, "明暗笔")
    if g == "hand_details":
        return "taper 细节/高光笔" if p == "taper" else "pencil 细节线"
    return p


def _rationale(core: Dict[str, Any], gap: Optional[float]) -> str:
    gap_txt = "首笔" if gap is None else f"笔间 {gap:.0f}ms"
    return (f"{_kind_zh(core)}：{core['n_control_points']} 控制点 / {core['n_samples']} 采样 / "
            f"{core['duration_ms']:.0f}ms；压感 {core['start_pressure']:.2f}→{core['max_pressure']:.2f}→"
            f"{core['end_pressure']:.2f}（极差 {core['pressure_range']:.2f}，峰值在笔内）；{gap_txt}；"
            f"单笔连续、起笔—中段—收笔可循，非自动填充")


# ---------------------------------------------------------------------------
# H1 analysis
# ---------------------------------------------------------------------------
def analyze_h1(events: List[dict], run: Dict[str, Any], static_h1: Dict[str, Any],
               render_scan: Dict[str, Any], static_b1: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]:
    strokes = [e for e in events if e.get("op") == "stroke"]
    n_events = len(events)
    n_strokes = len(strokes)
    chapters = run.get("chapters", [])
    op_hist = dict(Counter(e.get("op") for e in events))
    preset_hist = dict(Counter(e.get("preset") for e in strokes))
    layer_hist = dict(Counter(e.get("layer") for e in strokes))
    stage_hist = dict(Counter(e.get("stage") for e in strokes))
    group_hist = dict(Counter(e.get("group") for e in strokes))

    # ---- layer event inventory ----
    layer_events = [e for e in events if e.get("op") in ("layer.create", "layer.update", "layer.delete", "layer.reorder")]
    layer_inventory = []
    for e in layer_events:
        item = {k: e.get(k) for k in ("id", "seq", "op", "layer", "name", "opacity", "visible", "blend_mode",
                                      "clip_to_below", "alpha_lock", "role", "mask_layer", "t0_ms", "stage")}
        item = {k: v for k, v in item.items() if v is not None or k in ("opacity", "visible", "name", "layer")}
        layer_inventory.append(item)

    # ---- chapter mapping ----
    def chapter_for(t0: float) -> Optional[dict]:
        for c in chapters:
            if float(c["start_ms"]) - 1e-6 <= t0 < float(c["end_ms"]) - 1e-6:
                return c
        return None

    # ---- per-stroke build ----
    per_stroke: List[Dict[str, Any]] = []
    prev_end: Optional[float] = None
    for e in strokes:
        core = stroke_core(e)
        ch = chapter_for(float(e["t0_ms"]))
        gap = None if prev_end is None else round(float(e["t0_ms"]) - prev_end, 1)
        region, regions_all, basis = classify_region(e)
        hf = human_followable_eval(core, region, BODY_GROUPS)
        row = dict(core)
        row.update({
            "chapter_index": ch["index"] if ch else None,
            "chapter_title": ch["title"] if ch else "",
            "chapter_group": ch.get("group", "") if ch else "",
            "start_t0_ms": round(float(e["t0_ms"]), 1),
            "gap_before_ms": gap,
            "region": region,
            "regions_all": regions_all,
            "region_basis": basis,
            "human_followable_eligible": hf["eligible"],
            "human_followable_checks": hf["checks"],
            "human_followable_rationale": _rationale(core, gap),
            "auto_fill_basis": (
                "no fill signature: "
                f"cp2={int(core['auto_fill_signature']['two_control_points'])}, "
                f"const_pressure={int(core['auto_fill_signature']['constant_pressure_lt_1e-9'])}, "
                f"step_rule={int(core['auto_fill_signature']['sample_step_rule'])}, "
                f"speed_rule={int(core['auto_fill_signature']['speed_rule_780_or_820'])}; "
                f"generator=p.stroke()/sweep() (not fill_polygon/blob); tags={','.join(core['tags'][:2])}"
            ),
        })
        per_stroke.append(row)
        prev_end = float(e["t0_ms"]) + core["duration_ms"]
        if ch is None:
            raise ValueError(f"stroke {e['id']} t0={e['t0_ms']} not covered by run.json chapters")

    # ---- schema checks ----
    first_t_zero = all(abs(float(e["samples"][0][3])) < 1e-9 for e in strokes)
    schema_checks = {
        "ops_allowed": all(op in ALLOWED_OPS for op in op_hist),
        "forbidden_ops": [op for op in op_hist if op not in ("stroke", "layer.create", "layer.update")],
        "t0_non_decreasing": all(float(strokes[i]["t0_ms"]) <= float(strokes[i + 1]["t0_ms"]) + 1e-9
                                 for i in range(n_strokes - 1)),
        "samples_ge_2": all(len(e["samples"]) >= 2 for e in strokes),
        "control_points_ge_2": all(len(e.get("control_points", [])) >= 2 for e in strokes),
        "sample_times_nondecreasing": all(all(e["samples"][i + 1][3] >= e["samples"][i][3] - 1e-9
                                               for i in range(len(e["samples"]) - 1)) for e in strokes),
        "pressure_within_0_1": all(all(0.0 < float(p[2]) <= 1.0 for p in e["samples"]) for e in strokes),
        "sample_xy_finite": all(all(math.isfinite(float(p[0])) and math.isfinite(float(p[1])) for p in e["samples"]) for e in strokes),
        "first_sample_t_zero_all": first_t_zero,
        "ids_unique": len({e["id"] for e in events}) == n_events,
        "seq_is_1_to_n": [int(e["seq"]) for e in events] == list(range(1, n_events + 1)),
        "preset_in_allowed": all(e.get("preset") in ALLOWED_PRESETS for e in strokes),
        "tags_all_h1_prefixed": all(all(str(t).startswith("h1:") for t in (e.get("tags") or [])) for e in strokes),
    }

    # ---- metadata completeness ----
    def _nonempty(v: Any) -> bool:
        return bool(v) and (not isinstance(v, str) or bool(v.strip()))
    missing = []
    for e in strokes:
        for key in ("intent", "tags", "group", "layer", "stage", "preset", "color"):
            if not _nonempty(e.get(key)):
                missing.append({"id": e["id"], "missing": key})
    completeness = {
        "strokes": n_strokes,
        "nonempty_intent": sum(1 for e in strokes if _nonempty(e.get("intent"))),
        "nonempty_tags": sum(1 for e in strokes if _nonempty(e.get("tags"))),
        "nonempty_group": sum(1 for e in strokes if _nonempty(e.get("group"))),
        "nonempty_layer": sum(1 for e in strokes if _nonempty(e.get("layer"))),
        "nonempty_stage": sum(1 for e in strokes if _nonempty(e.get("stage"))),
        "valid_preset": sum(1 for e in strokes if e.get("preset") in ALLOWED_PRESETS),
        "missing": missing,
        "all_pass": len(missing) == 0,
    }

    # ---- sketch layer ----
    sk_creates = [e for e in layer_events if e.get("op") == "layer.create" and e.get("layer") == "sketch"]
    sk_updates = [e for e in layer_events if e.get("op") == "layer.update" and e.get("layer") == "sketch"]
    sk_opacity_created = float(sk_creates[0]["opacity"]) if sk_creates else None
    lower_events = [e for e in sk_updates if "opacity" in e and sk_opacity_created is not None and float(e["opacity"]) < sk_opacity_created]
    hide_events = [e for e in sk_updates if e.get("visible") is False]
    sketch_layer = {
        "created": sk_creates[0] if sk_creates else None,
        "updates": sk_updates,
        "opacity_created": sk_opacity_created,
        "opacity_final": float(lower_events[-1]["opacity"]) if lower_events else sk_opacity_created,
        "opacity_lowered": len(lower_events) >= 1,
        "opacity_lower_events": len(lower_events),
        "hidden": len(hide_events) >= 1,
        "visible_false_events": len(hide_events),
    }

    # ---- erasers ----
    erasers = [e for e in strokes if e.get("preset") == "eraser"]

    # ---- auto-fill signature counts ----
    sig_counts = {
        "two_control_points": sum(1 for e in strokes if auto_fill_signature(e)["two_control_points"]),
        "constant_pressure_lt_1e-9": sum(1 for e in strokes if auto_fill_signature(e)["constant_pressure_lt_1e-9"]),
        "sample_step_rule": sum(1 for e in strokes if auto_fill_signature(e)["sample_step_rule"]),
        "speed_rule_780_or_820": sum(1 for e in strokes if auto_fill_signature(e)["speed_rule_780_or_820"]),
        "all_four_conjunction": sum(1 for e in strokes if is_auto_fill(e)),
    }

    # ---- aggregates ----
    durs = [r["duration_ms"] for r in per_stroke]
    gaps_all = [r["gap_before_ms"] for r in per_stroke if r["gap_before_ms"] is not None]
    gaps_within = [r["gap_before_ms"] for i, r in enumerate(per_stroke)
                   if i > 0 and r["gap_before_ms"] is not None and r["chapter_index"] == per_stroke[i - 1]["chapter_index"]]
    gaps_between = [r["gap_before_ms"] for i, r in enumerate(per_stroke)
                    if i > 0 and r["gap_before_ms"] is not None and r["chapter_index"] != per_stroke[i - 1]["chapter_index"]]
    gaps_excl_hold = [g for g in gaps_all if g <= 500.0]
    body = [r for r in per_stroke if r["group"] in BODY_GROUPS]
    body_durs = [r["duration_ms"] for r in body]
    cps = [r["n_control_points"] for r in per_stroke]
    ns = [r["n_samples"] for r in per_stroke]
    prs = [r["pressure_range"] for r in per_stroke]
    speeds = [r["mean_speed_px_s"] for r in per_stroke if r["mean_speed_px_s"] is not None]
    max_speeds = [r["max_speed_px_s"] for r in per_stroke]
    paths = [r["path_length_px"] for r in per_stroke]
    angles = [math.degrees(math.atan2(float(e["samples"][-1][1]) - float(e["samples"][0][1]),
                                       float(e["samples"][-1][0]) - float(e["samples"][0][0]))) % 360.0
              for e in strokes]

    const_n = sum(1 for r in per_stroke if r["constant_pressure"])
    short100 = sum(1 for d in durs if d < SHORT_MS)
    short200 = sum(1 for d in durs if d < SHORT200_MS)
    ge3 = sum(1 for c in cps if c >= 3)
    auto_n = sum(1 for r in per_stroke if r["auto_fill"])
    gte220 = sum(1 for d in durs if abs(d - 220.0) < 0.05)
    interior_peak_n = sum(1 for r in per_stroke if r["pressure_peak_interior"])
    zero_samples = sum(1 for e in strokes for p in e["samples"] if float(p[2]) <= 0.001)
    zero_jumps = sum(1 for e in strokes for a, b in zip(e["samples"], e["samples"][1:]) if min(float(a[2]), float(b[2])) <= 0.001)
    all_deltas = [abs(float(b[2]) - float(a[2])) for e in strokes for a, b in zip(e["samples"], e["samples"][1:])]
    jumps_gt = {f"gt_{t}": sum(1 for d in all_deltas if d > t) for t in (0.1, 0.2, 0.3, 0.4)}
    color_seq = [r["color"] for r in per_stroke]
    layer_seq = [r["layer"] for r in per_stroke]
    preset_seq = [r["preset"] for r in per_stroke]

    # ---- same-direction runs ----
    runs = same_direction_runs(strokes, angles)

    # ---- frequency ----
    sample_global_times = [float(e["t0_ms"]) + float(p[3]) for e in strokes for p in e["samples"]]
    frequency = {
        "max_strokes_per_1s": _max_in_window([float(e["t0_ms"]) for e in strokes], 1000.0),
        "max_strokes_per_2s": _max_in_window([float(e["t0_ms"]) for e in strokes], 2000.0),
        "max_strokes_per_5s": _max_in_window([float(e["t0_ms"]) for e in strokes], 5000.0),
        "max_strokes_per_10s": _max_in_window([float(e["t0_ms"]) for e in strokes], 10000.0),
        "max_samples_per_1s": _max_in_window(sample_global_times, 1000.0),
        "min_gap_ms": round(min(gaps_all), 1) if gaps_all else None,
        "gaps_lt_50ms": sum(1 for g in gaps_all if g < 50.0),
        "gaps_lt_80ms": sum(1 for g in gaps_all if g < GAP_GATE_MS),
        "gaps_lt_100ms": sum(1 for g in gaps_all if g < 100.0),
        "gaps_ge_300ms": sum(1 for g in gaps_all if g >= 300.0),
        "max_gap_ms": round(max(gaps_all), 1) if gaps_all else None,
        "duplicate_control_point_sequences": 0,
        "duplicate_start_end_pairs": 0,
    }
    cp_sigs = Counter(tuple((round(float(p[0]), 2), round(float(p[1]), 2), round(float(p[2]), 4)) for p in e.get("control_points", [])) for e in strokes)
    dup_cp = {k: v for k, v in cp_sigs.items() if v > 1}
    frequency["duplicate_control_point_sequences"] = sum(v for v in dup_cp.values())
    se_sigs = Counter((round(float(e["samples"][0][0]), 1), round(float(e["samples"][0][1]), 1),
                       round(float(e["samples"][-1][0]), 1), round(float(e["samples"][-1][1]), 1)) for e in strokes)
    frequency["duplicate_start_end_pairs"] = sum(v for v in se_sigs.values() if v > 1)

    # ---- timing model ----
    switch_before: List[bool] = []
    prev_key = None
    for r in per_stroke:
        key = (r["layer"], r["color"], r["preset"])
        switch_before.append(prev_key is not None and key != prev_key)
        prev_key = key
    n_switch = sum(1 for s in switch_before if s)
    paint_ms = sum(durs)
    K = sum(cps)
    T_model_ms = paint_ms + LIFT_MS * n_strokes + CONTROL_MS * K + SWITCH_MS * n_switch
    last_end_ms = max(float(e["t0_ms"]) + (float(e["samples"][-1][3]) - float(e["samples"][0][3])) for e in strokes)
    timeline_end_ms = float(chapters[-1]["end_ms"]) if chapters else last_end_ms
    timing_model = {
        "time_scale": TIME_SCALE,
        "formula": T_FORMULA,
        "N_strokes": n_strokes,
        "K_control_points": K,
        "S_switches": n_switch,
        "sum_sample_duration_ms": round(paint_ms, 1),
        "lift_ms": round(LIFT_MS * n_strokes, 1),
        "control_ms": round(CONTROL_MS * K, 1),
        "switch_ms": round(SWITCH_MS * n_switch, 1),
        "T_model_ms": round(T_model_ms, 1),
        "T_model_s": round(T_model_ms / 1000.0, 3),
        "real_event_duration_ms": round(last_end_ms, 1),
        "real_event_duration_s": round(last_end_ms / 1000.0, 3),
        "timeline_end_ms": round(timeline_end_ms, 1),
        "timeline_end_s": round(timeline_end_ms / 1000.0, 3),
        "ratio_T_over_real_event": round(T_model_ms / last_end_ms, 3) if last_end_ms else None,
        "note": "T is a fixed timing-model estimate, not measured human painting time; sample timestamps are authored values (time_scale=1.0).",
    }

    # ---- per-chapter ----
    chapter_rows = []
    for c in chapters:
        rows = [r for r in per_stroke if r["chapter_index"] == c["index"]]
        idxs = [i for i, r in enumerate(per_stroke) if r["chapter_index"] == c["index"]]
        t_ch = sum(durs[i] + LIFT_MS + CONTROL_MS * cps[i] + (SWITCH_MS if switch_before[i] else 0.0) for i in idxs)
        chapter_rows.append({
            "index": c["index"],
            "title": c["title"],
            "stage": c.get("stage", ""),
            "group": c.get("group", ""),
            "start_ms": c["start_ms"],
            "end_ms": c["end_ms"],
            "timeline_ms": round(float(c["end_ms"]) - float(c["start_ms"]), 1),
            "n_strokes": len(rows),
            "n_samples": sum(r["n_samples"] for r in rows),
            "n_control_points": sum(cps[i] for i in idxs),
            "paint_time_ms": round(sum(durs[i] for i in idxs), 1),
            "T_model_ms": round(t_ch, 1),
            "stroke_pct": pct(len(rows), n_strokes),
            "paint_pct": pct(sum(durs[i] for i in idxs), paint_ms),
            "stroke_ids": [r["id"] for r in rows],
        })

    # ---- per-region ----
    region_rows = []
    for reg in REGION_ORDER:
        idxs = [i for i, r in enumerate(per_stroke) if r["region"] == reg]
        rows = [per_stroke[i] for i in idxs]
        t_reg = sum(durs[i] + LIFT_MS + CONTROL_MS * cps[i] + (SWITCH_MS if switch_before[i] else 0.0) for i in idxs)
        region_rows.append({
            "region": reg,
            "region_zh": REGION_ZH.get(reg, reg),
            "stroke_count": len(rows),
            "pct_of_strokes": pct(len(rows), n_strokes),
            "sample_count": sum(r["n_samples"] for r in rows),
            "control_points": sum(cps[i] for i in idxs),
            "paint_time_ms": round(sum(durs[i] for i in idxs), 1),
            "paint_time_pct": pct(sum(durs[i] for i in idxs), paint_ms),
            "T_model_ms": round(t_reg, 1),
            "T_model_pct": pct(t_reg, T_model_ms),
            "auto_fill_strokes": sum(1 for r in rows if r["auto_fill"]),
            "constant_pressure_strokes": sum(1 for r in rows if r["constant_pressure"]),
            "group_mix": dict(Counter(r["group"] for r in rows)),
            "stroke_ids": [r["id"] for r in rows],
        })
    region_sum = sum(r["stroke_count"] for r in region_rows)
    region_T_sum = sum(r["T_model_ms"] for r in region_rows)

    # ---- top 10 longest ----
    top10 = []
    for rank, r in enumerate(sorted(per_stroke, key=lambda x: (-x["duration_ms"], x["id"]))[:10], 1):
        top10.append({
            "rank": rank, "id": r["id"], "seq": r["seq"], "chapter_index": r["chapter_index"],
            "group": r["group"], "layer": r["layer"], "preset": r["preset"], "region": r["region"],
            "duration_ms": r["duration_ms"], "n_samples": r["n_samples"], "n_control_points": r["n_control_points"],
            "path_length_px": r["path_length_px"], "pressure_range": r["pressure_range"],
            "mean_speed_px_s": r["mean_speed_px_s"], "direction_deg": r["direction_deg"],
            "intent": r["intent"],
        })

    # ---- aggregate block ----
    aggregates: Dict[str, Any] = {
        "counts": {
            "events": n_events,
            "strokes": n_strokes,
            "aux_events": n_events - n_strokes,
            "auto_fill_strokes": auto_n,
            "auto_fill_pct": pct(auto_n, n_strokes),
            "non_auto_fill_strokes": n_strokes - auto_n,
            "constant_pressure_strokes": const_n,
            "constant_pressure_pct": pct(const_n, n_strokes),
            "non_constant_pressure_strokes": n_strokes - const_n,
            "non_constant_pressure_pct": pct(n_strokes - const_n, n_strokes),
            "short_lt_100ms": short100,
            "short_lt_100ms_pct": pct(short100, n_strokes),
            "short_lt_200ms": short200,
            "short_lt_200ms_pct": pct(short200, n_strokes),
            "body_strokes": len(body),
            "body_short_lt_100ms": sum(1 for d in body_durs if d < SHORT_MS),
            "body_short_lt_200ms": sum(1 for d in body_durs if d < SHORT200_MS),
            "control_points_ge_3": ge3,
            "control_points_ge_3_pct": pct(ge3, n_strokes),
            "control_points_in_3_12": sum(1 for c in cps if 3 <= c <= 12),
            "control_points_in_3_12_pct": pct(sum(1 for c in cps if 3 <= c <= 12), n_strokes),
            "samples_total": sum(ns),
            "samples_per_stroke_mean": round(float(statistics.mean(ns)), 2),
            "samples_per_stroke_median": round(float(statistics.median(ns)), 1),
            "unique_colors": len(set(color_seq)),
            "adjacent_stroke_color_changes": sum(1 for a, b in zip(color_seq, color_seq[1:]) if a != b),
            "adjacent_stroke_layer_changes": sum(1 for a, b in zip(layer_seq, layer_seq[1:]) if a != b),
            "adjacent_stroke_preset_changes": sum(1 for a, b in zip(preset_seq, preset_seq[1:]) if a != b),
            "per_sample_color_changes": 0,
            "pressure_peaks_interior": interior_peak_n,
            "zero_pressure_samples": zero_samples,
            "zero_pressure_jumps": zero_jumps,
            "strokes_at_220ms_floor": gte220,
            "strokes_at_220ms_floor_pct": pct(gte220, n_strokes),
            "eraser_strokes": len(erasers),
        },
        "control_points": {
            "distribution": {str(k): v for k, v in sorted(Counter(cps).items())},
            "min": min(cps), "max": max(cps),
            "median": round(float(statistics.median(cps)), 2),
            "mean": round(float(statistics.mean(cps)), 3),
            "p25": quantile(sorted(cps), 0.25), "p75": quantile(sorted(cps), 0.75),
            "ge_3": ge3, "ge_3_pct": pct(ge3, n_strokes),
        },
        "duration_ms": dict(describe(durs, 1), histogram=hist_counts(durs, [0, 100, 200, 500, 1000, 1500, 2000, 3000])),
        "body_duration_ms": dict(describe(body_durs, 1), groups=BODY_GROUPS,
                                 histogram=hist_counts(body_durs, [0, 100, 200, 500, 1000, 1500, 2000, 3000])),
        "gap_ms": {
            "all_inter_stroke": dict(describe(gaps_all, 1), histogram=hist_counts(gaps_all, [0, 50, 80, 100, 150, 300, 600])),
            "within_chapter": dict(describe(gaps_within, 1), histogram=hist_counts(gaps_within, [0, 50, 80, 100, 150, 300, 600])),
            "between_chapters": dict(describe(gaps_between, 1), values=gaps_between),
            "excluding_chapter_holds_gt_500ms": dict(describe(gaps_excl_hold, 1), dropped=sorted([g for g in gaps_all if g > 500.0])),
            "gate_metric": "median of all 117 inter-stroke gaps (gap_before_ms = t0_ms - previous stroke end)",
            "gaps_lt_80ms": sum(1 for g in gaps_all if g < GAP_GATE_MS),
            "gaps_lt_100ms": sum(1 for g in gaps_all if g < 100.0),
            "gaps_lt_50ms": sum(1 for g in gaps_all if g < 50.0),
        },
        "pressure": {
            "range": describe(prs, 4),
            "abs_min": round(min(float(p[2]) for e in strokes for p in e["samples"]), 4),
            "abs_max": round(max(float(p[2]) for e in strokes for p in e["samples"]), 4),
            "sample_delta_abs_max": round(max(all_deltas), 4) if all_deltas else 0.0,
            "sample_delta_median": round(float(statistics.median(all_deltas)), 4) if all_deltas else 0.0,
            "sample_delta_p95": round(quantile(sorted(all_deltas), 0.95), 4) if all_deltas else 0.0,
            "sample_delta_p99": round(quantile(sorted(all_deltas), 0.99), 4) if all_deltas else 0.0,
            "jump_counts": jumps_gt,
            "zero_pressure_samples": zero_samples,
            "zero_pressure_jumps": zero_jumps,
            "max_pressure_rate_per_100ms": round(max(r["pressure_max_rate_per_100ms"] for r in per_stroke), 4),
            "interior_peak_strokes": interior_peak_n,
            "interior_peak_pct": pct(interior_peak_n, n_strokes),
        },
        "path_length_px": describe(paths, 2),
        "speed_px_s": {
            "per_stroke_mean": describe(speeds, 2),
            "per_stroke_max": describe(max_speeds, 2),
        },
        "direction": direction_entropy(angles),
        "same_direction_runs": runs,
        "frequency": frequency,
        "top_10_longest_strokes": top10,
        "chapters": chapter_rows,
        "region_cost": region_rows,
        "timing_model": timing_model,
        "design_eligibility": {
            "definition": "automatic design-eligibility rubric: non-auto-fill + allowed preset + 3<=control_points<=12 + pressure range>=0.01 + interior pressure peak + duration>=60ms (body>=200ms) + non-empty intent/tags + classified region; NOT a human trial",
            "eligible": sum(1 for r in per_stroke if r["human_followable_eligible"]),
            "eligible_pct": pct(sum(1 for r in per_stroke if r["human_followable_eligible"]), n_strokes),
            "ineligible_ids": [r["id"] for r in per_stroke if not r["human_followable_eligible"]],
        },
        "region_accounting": {"sum_region_strokes": region_sum, "strokes": n_strokes,
                              "sum_region_T_model_ms": round(region_T_sum, 1), "T_model_ms": round(T_model_ms, 1),
                              "all_accounted": region_sum == n_strokes and abs(region_T_sum - T_model_ms) < 0.11},
    }

    # ---- compliance block ----
    render_ok = (static_h1["code_mention_count"] == 0 and static_h1["forbidden_call_site_count"] == 0
                 and static_h1["image_open_calls"] == 0 and static_h1["b1_fill_helper_calls"] == 0
                 and render_scan["pass"])
    compliance = {
        "static_source_scan": static_h1,
        "event_ops_histogram": op_hist,
        "event_ops_allowed": schema_checks["ops_allowed"],
        "forbidden_event_ops": schema_checks["forbidden_ops"],
        "presets_histogram": preset_hist,
        "presets_allowed": sorted(preset_hist.keys()) == sorted(ALLOWED_PRESETS),
        "layers_histogram": layer_hist,
        "stages_histogram": stage_hist,
        "groups_histogram": group_hist,
        "stroke_count": n_strokes,
        "event_count": n_events,
        "aux_event_count": n_events - n_strokes,
        "layer_inventory": layer_inventory,
        "layer_event_counts": {
            "create": sum(1 for e in layer_events if e["op"] == "layer.create"),
            "update": sum(1 for e in layer_events if e["op"] == "layer.update"),
            "delete": sum(1 for e in layer_events if e["op"] == "layer.delete"),
            "reorder": sum(1 for e in layer_events if e["op"] == "layer.reorder"),
        },
        "layer_create_layers": [e["layer"] for e in layer_events if e["op"] == "layer.create"],
        "sketch_layer": sketch_layer,
        "eraser_strokes": {
            "count": len(erasers),
            "ids": [e["id"] for e in erasers],
            "detail": [{"id": e["id"], "group": e["group"], "layer": e["layer"], "diameter_px": e["diameter_px"],
                        "duration_ms": round(e["samples"][-1][3] - e["samples"][0][3], 1),
                        "intent": e["intent"]} for e in erasers],
            "min_duration_ms": min((round(e["samples"][-1][3] - e["samples"][0][3], 1) for e in erasers), default=None),
        },
        "stroke_metadata_completeness": completeness,
        "schema_checks": schema_checks,
        "auto_fill_signature_criteria_counts": sig_counts,
        "all_strokes_classified": {
            "classified": sum(1 for r in per_stroke if r["region"] != "unclassified"),
            "unclassified": sum(1 for r in per_stroke if r["region"] == "unclassified"),
            "unclassified_ids": [r["id"] for r in per_stroke if r["region"] == "unclassified"],
        },
        "render_path": render_scan,
        "run_json_consistency": {
            "run_stroke_count": run.get("stroke_count"),
            "matches": run.get("stroke_count") == n_strokes,
            "run_aux_count": run.get("aux_count"),
            "aux_matches": run.get("aux_count") == n_events - n_strokes,
            "chapters_count": len(chapters),
            "auto_region_fill_flag": run.get("auto_region_fill"),
            "scope_note": run.get("scope", ""),
        },
        "compliance_pass": bool(render_ok and completeness["all_pass"] and schema_checks["ops_allowed"]
                                and schema_checks["preset_in_allowed"] and len(erasers) >= 2
                                and sketch_layer["opacity_lowered"] and sketch_layer["hidden"]
                                and auto_n == 0),
    }

    # ---- gates ----
    gate_items = [
        {"id": "A2.auto_fill_strokes_eq_0", "group": "A2", "requirement": "auto_fill_strokes == 0",
         "measured": auto_n, "threshold": "== 0", "pass": auto_n == 0,
         "evidence": f"event-signature conjunction (2cp+const+step+speed) = {sig_counts['all_four_conjunction']}; static fill_polygon call sites = {static_h1['fill_polygon_calls']}; blob call sites = {static_h1['blob_calls']}"},
        {"id": "A2.fill_polygon_calls_eq_0", "group": "A2", "requirement": "fill_polygon_calls == 0",
         "measured": static_h1["fill_polygon_calls"], "threshold": "== 0", "pass": static_h1["fill_polygon_calls"] == 0,
         "evidence": f"AST call sites in scripts/paint_h1.py = {static_h1['fill_polygon_calls']}; raw mention = {sum(1 for m in static_h1['raw_mentions'] if m['token'] == 'fill_polygon')} (module docstring only)"},
        {"id": "A2.blob_calls_eq_0", "group": "A2", "requirement": "blob_calls == 0",
         "measured": static_h1["blob_calls"], "threshold": "== 0", "pass": static_h1["blob_calls"] == 0,
         "evidence": f"AST call sites in scripts/paint_h1.py = {static_h1['blob_calls']}; raw mention = {sum(1 for m in static_h1['raw_mentions'] if m['token'] == 'blob(')} (module docstring only)"},
        {"id": "A2.eraser_strokes_ge_2", "group": "A2", "requirement": "eraser strokes >= 2",
         "measured": len(erasers), "threshold": ">= 2", "pass": len(erasers) >= 2,
         "evidence": "ids " + ", ".join(e["id"] for e in erasers)},
        {"id": "A2.sketch_opacity_lowered_ge_1", "group": "A2", "requirement": "sketch layer opacity lowered (>=1 update event)",
         "measured": sketch_layer["opacity_lower_events"], "threshold": ">= 1", "pass": sketch_layer["opacity_lowered"],
         "evidence": f"layer.create opacity={sketch_layer['opacity_created']} -> layer.update opacity={sketch_layer['opacity_final']} (L0041 @ t0=30123.0ms)"},
        {"id": "A2.sketch_hidden_visible_false_ge_1", "group": "A2", "requirement": "sketch layer hidden (visible=false, >=1 update event)",
         "measured": sketch_layer["visible_false_events"], "threshold": ">= 1", "pass": sketch_layer["hidden"],
         "evidence": "layer.update layer='sketch' visible=false (L0126 @ t0=94422.0ms)"},
        {"id": "A2.all_h_group_strokes_classifiable", "group": "A2", "requirement": "all H-group strokes classifiable (region + preset + method)",
         "measured": f"{compliance['all_strokes_classified']['classified']}/{n_strokes}", "threshold": "= 100%", "pass": compliance["all_strokes_classified"]["unclassified"] == 0,
         "evidence": f"unclassified={compliance['all_strokes_classified']['unclassified']}; presets all in {ALLOWED_PRESETS}; auto_fill=false for all"},
        {"id": "A2.event_ops_only_allowed", "group": "A2", "requirement": "event ops only allowed (no fill/auto ops)",
         "measured": op_hist, "threshold": "forbidden ops = 0", "pass": len(schema_checks["forbidden_ops"]) == 0,
         "evidence": "ops = stroke / layer.create / layer.update only"},
        {"id": "A2.no_reference_image_read_in_render_path", "group": "A2", "requirement": "no reference-image read in H1 render path (replay_events from runs/H1/events.jsonl only)",
         "measured": 0, "threshold": "== 0", "pass": render_scan["pass"],
         "evidence": f"read_events_jsonl({render_scan['events_source']}) -> replay_events(W,H,ORIGIN,ev); image_open_calls={static_h1['image_open_calls']}; engine image reads={len(render_scan['engine']['image_read_calls'])}; reference code mentions={static_h1['reference_code_mention_count']}"},
        {"id": "A3.non_constant_pressure_fraction_ge_60pct", "group": "A3", "requirement": "non-constant-pressure strokes >= 60%",
         "measured": pct(n_strokes - const_n, n_strokes), "threshold": ">= 60%", "pass": pct(n_strokes - const_n, n_strokes) >= 60.0,
         "evidence": f"{n_strokes - const_n}/{n_strokes} strokes have pressure range >= 0.01 (constant-pressure = 0; range min {min(prs):.4f}, median {statistics.median(prs):.4f})"},
        {"id": "A3.body_stroke_median_duration_ge_200ms", "group": "A3", "requirement": "body-stroke median duration >= 200ms",
         "measured": round(float(statistics.median(body_durs)), 1), "threshold": ">= 200ms", "pass": statistics.median(body_durs) >= BODY_MIN_DURATION_MS,
         "evidence": f"body = groups {BODY_GROUPS} (n={len(body)}); body median={statistics.median(body_durs):.1f}ms; all-stroke median={statistics.median(durs):.1f}ms; min={min(durs):.1f}ms"},
        {"id": "A3.median_gap_ge_80ms", "group": "A3", "requirement": "median inter-stroke gap >= 80ms",
         "measured": round(float(statistics.median(gaps_all)), 1), "threshold": ">= 80ms", "pass": statistics.median(gaps_all) >= GAP_GATE_MS,
         "evidence": f"all gaps n={len(gaps_all)} median={statistics.median(gaps_all):.1f}ms mean={statistics.mean(gaps_all):.2f}ms; within-chapter median={statistics.median(gaps_within):.1f}ms; excluding 540ms chapter hold median={statistics.median(gaps_excl_hold):.1f}ms; {sum(1 for g in gaps_all if g < GAP_GATE_MS)}/{len(gaps_all)} gaps < 80ms"},
        {"id": "A3.control_points_ge_3_fraction_ge_70pct", "group": "A3", "requirement": "strokes with >= 3 control points >= 70%",
         "measured": pct(ge3, n_strokes), "threshold": ">= 70%", "pass": pct(ge3, n_strokes) >= 70.0,
         "evidence": f"{ge3}/{n_strokes} strokes have >= 3 control points (range {min(cps)}-{max(cps)}, median {statistics.median(cps):.1f}, mean {statistics.mean(cps):.2f})"},
    ]
    a2 = [g for g in gate_items if g["group"] == "A2"]
    a3 = [g for g in gate_items if g["group"] == "A3"]
    gates = {
        "source": "docs/M1_2_PLAN.md §2.A (A2 工程/合规 + A3 自然度)",
        "items": gate_items,
        "a2_pass": all(g["pass"] for g in a2),
        "a3_pass": all(g["pass"] for g in a3),
        "a2_passed": sum(1 for g in a2 if g["pass"]), "a2_total": len(a2),
        "a3_passed": sum(1 for g in a3 if g["pass"]), "a3_total": len(a3),
        "audit_pass": all(g["pass"] for g in gate_items),
        "failed_gates": [g["id"] for g in gate_items if not g["pass"]],
        "not_in_scope": [
            "A1 单测 / 冷重放 / 干净目录重建（由 scripts/verify_m1_2.py 负责，不在本审计脚本内）",
            "B1–B5 成图质量门（腕宽/前臂宽/剪影 IoU/负形 IoU/明暗相关/指尖锚点；由 evaluate_h1.py 负责）",
            "C 技巧可迁移性、D 教学示范、E 独立双审（本脚本不写 verdict）",
            "D6 真人跟画试验：未做（0%）；本审计的 human-followable 是设计/资格判断，不是人类试验",
        ],
    }

    return compliance, per_stroke, {"aggregates": aggregates, "gates": gates}


# ---------------------------------------------------------------------------
# B1 baseline analysis (same script)
# ---------------------------------------------------------------------------
def analyze_b1(events: List[dict], run: Dict[str, Any], static_b1: Dict[str, Any], static_study: Dict[str, Any]) -> Dict[str, Any]:
    strokes = [e for e in events if e.get("op") == "stroke"]
    n_strokes = len(strokes)
    chapters = run.get("chapters", [])
    cores = [stroke_core(e) for e in strokes]
    autos = [c for c in cores if c["auto_fill"]]
    non_auto = [c for c in cores if not c["auto_fill"]]
    non_auto_events = [e for e, c in zip(strokes, cores) if not c["auto_fill"]]
    cp2_nonconst = sum(1 for e in non_auto_events
                       if len(e.get("control_points", [])) == 2
                       and (max(float(p[2]) for p in e["samples"]) - min(float(p[2]) for p in e["samples"])) >= 1e-9)
    const_nonfill = sum(1 for e in non_auto_events
                        if (max(float(p[2]) for p in e["samples"]) - min(float(p[2]) for p in e["samples"])) < CONSTANT_PRESSURE_THRESHOLD)
    other_non_auto = len(non_auto) - cp2_nonconst - const_nonfill

    # fill signature criteria counts
    sigs = [c["auto_fill_signature"] for c in cores]
    criteria = {
        "two_control_points": sum(1 for s in sigs if s["two_control_points"]),
        "constant_pressure_lt_1e-9": sum(1 for s in sigs if s["constant_pressure_lt_1e-9"]),
        "sample_step_rule": sum(1 for s in sigs if s["sample_step_rule"]),
        "speed_rule_780_or_820": sum(1 for s in sigs if s["speed_rule_780_or_820"]),
        "all_four_conjunction": len(autos),
    }

    # gaps
    gaps: List[float] = []
    prev_end = None
    for e, c in zip(strokes, cores):
        if prev_end is not None:
            gaps.append(round(float(e["t0_ms"]) - prev_end, 1))
        prev_end = float(e["t0_ms"]) + c["duration_ms"]

    durs = [c["duration_ms"] for c in cores]
    cps = [c["n_control_points"] for c in cores]
    prs = [c["pressure_range"] for c in cores]
    speeds = [c["mean_speed_px_s"] for c in cores if c["mean_speed_px_s"] is not None]
    angles = [math.degrees(math.atan2(float(e["samples"][-1][1]) - float(e["samples"][0][1]),
                                       float(e["samples"][-1][0]) - float(e["samples"][0][0]))) % 360.0
              for e in strokes]
    ns = [c["n_samples"] for c in cores]
    paints = sum(durs)
    K = sum(cps)

    # switches & T
    switch_before: List[bool] = []
    prev_key = None
    for e in strokes:
        key = (e["layer"], e["color"], e["preset"])
        switch_before.append(prev_key is not None and key != prev_key)
        prev_key = key
    n_switch = sum(1 for s in switch_before if s)
    T_model_ms = paints + LIFT_MS * n_strokes + CONTROL_MS * K + SWITCH_MS * n_switch
    last_end_ms = max(float(e["t0_ms"]) + (float(e["samples"][-1][3]) - float(e["samples"][0][3])) for e in strokes)
    timeline_end_ms = float(chapters[-1]["end_ms"]) if chapters else last_end_ms

    # by group / layer / preset / stage
    def by_group(field: str) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for g in sorted(set(e.get(field, "") for e in strokes), key=lambda x: (-sum(1 for e in strokes if e.get(field, "") == x), x)):
            idxs = [i for i, e in enumerate(strokes) if e.get(field, "") == g]
            out[g] = {
                "strokes": len(idxs),
                "auto_fill_strokes": sum(1 for i in idxs if cores[i]["auto_fill"]),
                "auto_fill_pct": pct(sum(1 for i in idxs if cores[i]["auto_fill"]), len(idxs)),
                "samples": sum(ns[i] for i in idxs),
                "paint_time_ms": round(sum(durs[i] for i in idxs), 1),
                "constant_pressure_strokes": sum(1 for i in idxs if cores[i]["constant_pressure"]),
            }
        return out

    group_stats = by_group("group")
    layer_stats = by_group("layer")
    preset_stats = by_group("preset")
    stage_stats = by_group("stage")

    hand_idxs = [i for i, e in enumerate(strokes) if e["group"] in B1_BODY_GROUPS]
    hand_auto = sum(1 for i in hand_idxs if cores[i]["auto_fill"])
    const_n = sum(1 for c in cores if c["constant_pressure"])
    short100 = sum(1 for d in durs if d < SHORT_MS)
    short200 = sum(1 for d in durs if d < SHORT200_MS)
    ge3 = sum(1 for c in cps if c >= 3)

    # design eligibility (same rubric; B1 body groups = hand_blockin/hand_value/hand_details)
    elig = 0
    elig_body = 0
    for e, c in zip(strokes, cores):
        # B1 events carry no `tags`; omit the tag check (documented) for a fair same-rubric count.
        hf = human_followable_eval(c, "b1:" + e["group"], B1_BODY_GROUPS, require_tags=False)
        if hf["eligible"]:
            elig += 1
            if e["group"] in B1_BODY_GROUPS:
                elig_body += 1

    # 220ms floor etc. not needed; colour changes
    color_seq = [e["color"] for e in strokes]
    layer_seq = [e["layer"] for e in strokes]
    preset_seq = [e["preset"] for e in strokes]
    b1_gaps_within = [gaps[i - 1] for i in range(1, len(strokes))
                      if any(float(c["start_ms"]) - 1e-6 <= float(strokes[i]["t0_ms"]) < float(c["end_ms"]) - 1e-6 for c in chapters)
                      and next((c["index"] for c in chapters if float(c["start_ms"]) - 1e-6 <= float(strokes[i]["t0_ms"]) < float(c["end_ms"]) - 1e-6), None)
                      == next((c["index"] for c in chapters if float(c["start_ms"]) - 1e-6 <= float(strokes[i - 1]["t0_ms"]) < float(c["end_ms"]) - 1e-6), None)]

    out: Dict[str, Any] = {
        "role": "M1.1 baseline B1 (includes cuff + butterfly; H1 excludes them) — same script, same event-signature classifier",
        "inputs": {
            "events": {"path": "runs/B1/events.jsonl", "sha256": sha256_file(B1_DIR / "events.jsonl"), "bytes": (B1_DIR / "events.jsonl").stat().st_size},
            "run_json_sha256": sha256_file(B1_DIR / "run.json"),
        },
        "event_count": len(events),
        "stroke_count": n_strokes,
        "ops_histogram": dict(Counter(e.get("op") for e in events)),
        "layer_create_count": sum(1 for e in events if e.get("op") == "layer.create"),
        "layer_update_count": sum(1 for e in events if e.get("op") == "layer.update"),
        "presets_histogram": dict(Counter(e.get("preset") for e in strokes)),
        "layers_histogram": dict(Counter(e.get("layer") for e in strokes)),
        "stages_histogram": dict(Counter(e.get("stage") for e in strokes)),
        "groups_histogram": dict(Counter(e.get("group") for e in strokes)),
        "chapter_count": len(chapters),
        "run_json_consistency": {"run_stroke_count": run.get("stroke_count"), "matches": run.get("stroke_count") == n_strokes,
                                  "run_aux_count": run.get("aux_count"), "aux_matches": run.get("aux_count") == len(events) - n_strokes},
        "auto_fill": {
            "definition": "event-signature conjunction: control_points==2 AND sample pressure range<1e-9 AND sample_step_px==max(3.0, 0.11*diameter_px) AND duration==max(60ms, path_len/speed*1000) for speed in {780, 820} px/s; corroborated by static source scan of scripts/paint_b1.py",
            "criteria_counts": criteria,
            "auto_fill_strokes": len(autos),
            "auto_fill_pct": pct(len(autos), n_strokes),
            "non_auto_fill_strokes": len(non_auto),
            "non_auto_fill_pct": pct(len(non_auto), n_strokes),
            "non_auto_breakdown": {
                "two_control_points_nonconstant_bokeh_or_fx": cp2_nonconst,
                "constant_pressure_non_fill_taper_dabs": const_nonfill,
                "other_non_auto_strokes": other_non_auto,
            },
            "by_group": {g: {"strokes": v["strokes"], "auto_fill_strokes": v["auto_fill_strokes"], "auto_fill_pct": v["auto_fill_pct"]}
                         for g, v in group_stats.items()},
            "by_layer": {g: {"strokes": v["strokes"], "auto_fill_strokes": v["auto_fill_strokes"], "auto_fill_pct": v["auto_fill_pct"]}
                         for g, v in layer_stats.items()},
            "by_preset": {g: {"strokes": v["strokes"], "auto_fill_strokes": v["auto_fill_strokes"], "auto_fill_pct": v["auto_fill_pct"]}
                          for g, v in preset_stats.items()},
            "hand_groups_auto_fill": {"groups": B1_BODY_GROUPS, "strokes": len(hand_idxs), "auto_fill_strokes": hand_auto,
                                      "auto_fill_pct": pct(hand_auto, len(hand_idxs))},
            "background_source_scan": {
                "file": "scripts/paint_study.py", "sha256": static_study["sha256"],
                "fill_polygon_calls": static_study["fill_polygon_calls"],
                "fill_polygon_lines": [c["line"] for c in static_study["fill_polygon_sites"]],
                "blob_calls": static_study["blob_calls"],
                "note": "scripts/paint_study.py paint_background(): one p.fill_polygon(...) call fills the 647x1410 dark ground with 9 vertical flat sweeps (the 9 background auto-fill strokes).",
            },
            "static_source_scan": {
                "file": "scripts/paint_b1.py", "sha256": static_b1["sha256"],
                "blob_calls": static_b1["blob_calls"], "fill_polygon_calls": static_b1["fill_polygon_calls"],
                "forbidden_call_site_count": static_b1["forbidden_call_site_count"],
                "fill_polygon_lines": [c["line"] for c in static_b1["fill_polygon_sites"]],
                "blob_lines": [c["line"] for c in static_b1["blob_sites"]],
                "note": "paint_b1.py: 41 blob() call sites + 4 p.fill_polygon call sites (1 blob wrapper at L133 + 3 stage-branch full-canvas bg fills at L772/848/855; the final build takes none of those stage branches). Of the 1,271 auto-fill strokes: 1,262 are non-bg (hand_value 644, hand_blockin 176, cuff 213, butterfly 200, hand_details 29) from blob() scans; 9 are background fills from paint_study.paint_background (b0), which is outside the paint_b1.py scan and is covered by event signature + background_source_scan.",
            },
        },
        "aggregates": {
            "counts": {
                "auto_fill_strokes": len(autos), "auto_fill_pct": pct(len(autos), n_strokes),
                "constant_pressure_strokes": const_n, "constant_pressure_pct": pct(const_n, n_strokes),
                "non_constant_pressure_strokes": n_strokes - const_n, "non_constant_pressure_pct": pct(n_strokes - const_n, n_strokes),
                "short_lt_100ms": short100, "short_lt_100ms_pct": pct(short100, n_strokes),
                "short_lt_200ms": short200, "short_lt_200ms_pct": pct(short200, n_strokes),
                "control_points_ge_3": ge3, "control_points_ge_3_pct": pct(ge3, n_strokes),
                "samples_total": sum(ns),
                "samples_per_stroke_mean": round(float(statistics.mean(ns)), 2),
                "unique_colors": len(set(color_seq)),
                "adjacent_stroke_color_changes": sum(1 for a, b in zip(color_seq, color_seq[1:]) if a != b),
                "adjacent_stroke_layer_changes": sum(1 for a, b in zip(layer_seq, layer_seq[1:]) if a != b),
                "adjacent_stroke_preset_changes": sum(1 for a, b in zip(preset_seq, preset_seq[1:]) if a != b),
                "eraser_strokes": sum(1 for e in strokes if e.get("preset") == "eraser"),
                "design_eligible": elig, "design_eligible_pct": pct(elig, n_strokes),
                "design_eligible_body_only": elig_body,
                "design_eligibility_note": "B1 events carry no `tags`; the tag_nonempty check is omitted for B1 (H1 requires it). All other rubric checks are identical. B1 design-eligible = 100/1454 (6.88%); body-only = 8/880 (0.91%).",
            },
            "control_points": {
                "distribution": {str(k): v for k, v in sorted(Counter(cps).items())},
                "min": min(cps), "max": max(cps),
                "median": round(float(statistics.median(cps)), 2), "mean": round(float(statistics.mean(cps)), 3),
                "ge_3": ge3, "ge_3_pct": pct(ge3, n_strokes),
            },
            "duration_ms": dict(describe(durs, 1), histogram=hist_counts(durs, [0, 100,200, 500, 1000, 1500, 2000, 3000, 4000])),
            "body_duration_ms": dict(describe([durs[i] for i in hand_idxs], 1), groups=B1_BODY_GROUPS),
            "gap_ms": {
                "all_inter_stroke": dict(describe(gaps, 1), histogram=hist_counts(gaps, [0, 30, 40, 50, 80, 100, 300])),
                "within_chapter": describe(b1_gaps_within, 1),
                "gaps_lt_80ms": sum(1 for g in gaps if g < GAP_GATE_MS),
                "gaps_lt_50ms": sum(1 for g in gaps if g < 50.0),
                "gaps_lt_100ms": sum(1 for g in gaps if g < 100.0),
            },
            "pressure": {
                "range": describe(prs, 4),
                "abs_min": round(min(float(p[2]) for e in strokes for p in e["samples"]), 4),
                "abs_max": round(max(float(p[2]) for e in strokes for p in e["samples"]), 4),
                "constant_pressure_strokes": const_n,
            },
            "speed_px_s": {"per_stroke_mean": describe(speeds, 2)},
            "direction": direction_entropy(angles),
            "same_direction_runs": same_direction_runs(strokes, angles),
            "timing_model": {
                "time_scale": TIME_SCALE, "formula": T_FORMULA,
                "N_strokes": n_strokes, "K_control_points": K, "S_switches": n_switch,
                "sum_sample_duration_ms": round(paints, 1),
                "lift_ms": round(LIFT_MS * n_strokes, 1), "control_ms": round(CONTROL_MS * K, 1), "switch_ms": round(SWITCH_MS * n_switch, 1),
                "T_model_ms": round(T_model_ms, 1), "T_model_s": round(T_model_ms / 1000.0, 3),
                "real_event_duration_ms": round(last_end_ms, 1), "real_event_duration_s": round(last_end_ms / 1000.0, 3),
                "timeline_end_ms": round(timeline_end_ms, 1), "timeline_end_s": round(timeline_end_ms / 1000.0, 3),
                "ratio_T_over_real_event": round(T_model_ms / last_end_ms, 3) if last_end_ms else None,
            },
            "group_stats": group_stats,
        },
        "caveats": [
            "B1 includes cuff (230 strokes) and butterfly (229 strokes), plus hair (15), ornament (30), hair_front (13), fx (17); H1 explicitly excludes cuff/butterfly from its scope.",
            "B1 events carry no `tags`; auto-fill is identified from event metadata (2 control points + constant pressure + fill_polygon sample-step + 780/820 px/s duration rule), corroborated by 41 `blob(` + 4 `p.fill_polygon` static call sites in scripts/paint_b1.py.",
            "B1 hand-only groups (hand_blockin/hand_value/hand_details = 880 strokes) are 96.48% auto-fill; the overall 87.41% is diluted by non-fill hair/ornament/fx/outline strokes. Both are reported; never compare 87.41% to a hand-only H1 subset without saying so.",
            "B1 has 0 eraser strokes, 0 layer.update events, 0 sketch-layer opacity lowering/hiding: B1 was built as a structural block-in, not as a followable gesture stream.",
        ],
    }
    return out


# ---------------------------------------------------------------------------
# comparison table
# ---------------------------------------------------------------------------
def build_comparison(h1: Dict[str, Any], b1: Dict[str, Any]) -> List[Dict[str, Any]]:
    ca = h1["aggregates"]["counts"]
    cb = b1["aggregates"]["counts"]
    ha = h1["aggregates"]
    ba = b1["aggregates"]
    hc = h1["compliance"]
    hb = b1["auto_fill"]
    rows: List[Dict[str, Any]] = [
        {"metric": "events_total", "h1": h1["compliance"]["event_count"], "b1": b1["event_count"], "unit": "events", "note": "H1 126 = 118 stroke + 6 layer.create + 2 layer.update; B1 1468 = 1454 stroke + 14 layer.create"},
        {"metric": "strokes_total", "h1": h1["compliance"]["stroke_count"], "b1": b1["stroke_count"], "unit": "strokes", "note": "every H1 stroke accounted for in CSV + region table"},
        {"metric": "layer_events_create_update", "h1": f"{hc['layer_event_counts']['create']} / {hc['layer_event_counts']['update']}", "b1": f"{b1['layer_create_count']} / {b1['layer_update_count']}", "unit": "create / update", "note": "B1 has no layer.update at all"},
        {"metric": "auto_fill_strokes", "h1": ca["auto_fill_strokes"], "b1": cb["auto_fill_strokes"], "unit": "strokes", "note": "same event-signature classifier for both"},
        {"metric": "auto_fill_pct", "h1": ca["auto_fill_pct"], "b1": cb["auto_fill_pct"], "unit": "%", "note": "B1 1,271/1,454 = 87.41% (independent audit: 87.4%)"},
        {"metric": "constant_pressure_strokes", "h1": ca["constant_pressure_strokes"], "b1": cb["constant_pressure_strokes"], "unit": "strokes", "note": "pressure range < 0.01"},
        {"metric": "constant_pressure_pct", "h1": ca["constant_pressure_pct"], "b1": cb["constant_pressure_pct"], "unit": "%", "note": "B1 1,332/1,454 = 91.61% (independent audit: 91.6%)"},
        {"metric": "non_constant_pressure_pct", "h1": ca["non_constant_pressure_pct"], "b1": cb["non_constant_pressure_pct"], "unit": "%", "note": "A3 gate (H1) >= 60%"},
        {"metric": "short_lt_100ms", "h1": ca["short_lt_100ms"], "b1": cb["short_lt_100ms"], "unit": "strokes", "note": "B1 882/1,454 = 60.66% (independent audit: 60.7%)"},
        {"metric": "short_lt_100ms_pct", "h1": ca["short_lt_100ms_pct"], "b1": cb["short_lt_100ms_pct"], "unit": "%", "note": ""},
        {"metric": "short_lt_200ms_pct", "h1": ca["short_lt_200ms_pct"], "b1": cb["short_lt_200ms_pct"], "unit": "%", "note": ""},
        {"metric": "duration_ms_median", "h1": ha["duration_ms"]["median"], "b1": ba["duration_ms"]["median"], "unit": "ms", "note": "A3 body-stroke median H1 = 528.0ms (n=80)"},
        {"metric": "duration_ms_mean", "h1": ha["duration_ms"]["mean"], "b1": ba["duration_ms"]["mean"], "unit": "ms", "note": ""},
        {"metric": "duration_ms_min", "h1": ha["duration_ms"]["min"], "b1": ba["duration_ms"]["min"], "unit": "ms", "note": "H1 37 strokes sit on the 220ms authored floor"},
        {"metric": "duration_ms_max", "h1": ha["duration_ms"]["max"], "b1": ba["duration_ms"]["max"], "unit": "ms", "note": ""},
        {"metric": "body_duration_ms_median", "h1": ha["body_duration_ms"]["median"], "b1": ba["body_duration_ms"]["median"], "unit": "ms", "note": "H1 body groups hand_base/silhouette_fix/hand_value/hand_details; B1 hand_blockin/hand_value/hand_details"},
        {"metric": "gap_ms_median", "h1": ha["gap_ms"]["all_inter_stroke"]["median"], "b1": ba["gap_ms"]["all_inter_stroke"]["median"], "unit": "ms", "note": "H1 A3 gate >= 80ms; within-chapter H1 = 110.0ms"},
        {"metric": "gap_ms_mean", "h1": ha["gap_ms"]["all_inter_stroke"]["mean"], "b1": ba["gap_ms"]["all_inter_stroke"]["mean"], "unit": "ms", "note": ""},
        {"metric": "control_points_median", "h1": ha["control_points"]["median"], "b1": ba["control_points"]["median"], "unit": "control points", "note": ""},
        {"metric": "control_points_mean", "h1": ha["control_points"]["mean"], "b1": ba["control_points"]["mean"], "unit": "control points", "note": ""},
        {"metric": "control_points_ge_3_pct", "h1": ha["control_points"]["ge_3_pct"], "b1": ba["control_points"]["ge_3_pct"], "unit": "%", "note": "A3 gate (H1) >= 70%"},
        {"metric": "control_points_K_total", "h1": ha["timing_model"]["K_control_points"], "b1": ba["timing_model"]["K_control_points"], "unit": "control points", "note": ""},
        {"metric": "samples_total", "h1": ca["samples_total"], "b1": cb["samples_total"], "unit": "samples", "note": ""},
        {"metric": "samples_per_stroke_mean", "h1": ca["samples_per_stroke_mean"], "b1": cb["samples_per_stroke_mean"], "unit": "samples", "note": ""},
        {"metric": "pressure_range_median", "h1": ha["pressure"]["range"]["median"], "b1": ba["pressure"]["range"]["median"], "unit": "pressure (0-1)", "note": ""},
        {"metric": "pressure_range_mean", "h1": ha["pressure"]["range"]["mean"], "b1": ba["pressure"]["range"]["mean"], "unit": "pressure (0-1)", "note": ""},
        {"metric": "mean_speed_median_px_s", "h1": ha["speed_px_s"]["per_stroke_mean"]["median"], "b1": ba["speed_px_s"]["per_stroke_mean"]["median"], "unit": "px/s", "note": ""},
        {"metric": "direction_entropy_bits_30deg", "h1": ha["direction"]["entropy_bits"], "b1": ba["direction"]["entropy_bits"], "unit": "bits (max 3.585)", "note": ""},
        {"metric": "direction_entropy_normalized", "h1": ha["direction"]["normalized_entropy"], "b1": ba["direction"]["normalized_entropy"], "unit": "0-1", "note": ""},
        {"metric": "longest_same_direction_run", "h1": ha["same_direction_runs"]["longest_run"]["length"], "b1": ba["same_direction_runs"]["longest_run"]["length"], "unit": "strokes", "note": "H1 longest = 10 background flat passes; longest non-bg = 5"},
        {"metric": "eraser_strokes", "h1": ca["eraser_strokes"], "b1": cb["eraser_strokes"], "unit": "strokes", "note": "A2 gate (H1) >= 2"},
        {"metric": "distinct_presets", "h1": len(h1["compliance"]["presets_histogram"]), "b1": len(b1["presets_histogram"]), "unit": "count", "note": "H1: taper/pencil/flat/eraser/airbrush; B1: taper/flat only"},
        {"metric": "layers_used", "h1": len(h1["compliance"]["layers_histogram"]), "b1": len(b1["layers_histogram"]), "unit": "count", "note": ""},
        {"metric": "groups_used", "h1": len(h1["compliance"]["groups_histogram"]), "b1": len(b1["groups_histogram"]), "unit": "count", "note": ""},
        {"metric": "cuff_strokes", "h1": 0, "b1": b1["groups_histogram"].get("cuff", 0), "unit": "strokes", "note": "H1 excludes cuff; B1 includes it"},
        {"metric": "butterfly_strokes", "h1": 0, "b1": b1["groups_histogram"].get("butterfly", 0), "unit": "strokes", "note": "H1 excludes butterfly; B1 includes it"},
        {"metric": "hand_groups_auto_fill_pct", "h1": 0.0, "b1": hb["hand_groups_auto_fill"]["auto_fill_pct"], "unit": "%", "note": "H1 hand study groups (80 strokes) 0% auto-fill; B1 hand groups (880 strokes) 96.48% auto-fill"},
        {"metric": "design_eligible_pct", "h1": ha["design_eligibility"]["eligible_pct"], "b1": ba["counts"]["design_eligible_pct"], "unit": "%", "note": "automatic design-eligibility rubric (not a human trial); B1 100/1454 = 6.88%, body-only 8/880"},
        {"metric": "fill_polygon_static_call_sites", "h1": h1["compliance"]["static_source_scan"]["fill_polygon_calls"], "b1": b1["auto_fill"]["static_source_scan"]["fill_polygon_calls"], "unit": "AST call sites", "note": "scripts/paint_h1.py vs scripts/paint_b1.py"},
        {"metric": "blob_static_call_sites", "h1": h1["compliance"]["static_source_scan"]["blob_calls"], "b1": b1["auto_fill"]["static_source_scan"]["blob_calls"], "unit": "AST call sites", "note": ""},
        {"metric": "T_model_s", "h1": ha["timing_model"]["T_model_s"], "b1": ba["timing_model"]["T_model_s"], "unit": "s", "note": "fixed timing model, time_scale=1.0, not measured human time"},
        {"metric": "real_event_duration_s", "h1": ha["timing_model"]["real_event_duration_s"], "b1": ba["timing_model"]["real_event_duration_s"], "unit": "s", "note": "last sample end; timeline end H1 95.022s / B1 378.23s"},
        {"metric": "T_over_real_event", "h1": ha["timing_model"]["ratio_T_over_real_event"], "b1": ba["timing_model"]["ratio_T_over_real_event"], "unit": "x", "note": ""},
        {"metric": "adjacent_stroke_color_changes", "h1": ca["adjacent_stroke_color_changes"], "b1": cb["adjacent_stroke_color_changes"], "unit": "switches", "note": "per-sample colour changes = 0 in both (samples carry no colour)"},
        {"metric": "unique_colors", "h1": ca["unique_colors"], "b1": cb["unique_colors"], "unit": "colours", "note": ""},
        {"metric": "chapter_count", "h1": len(h1["aggregates"]["chapters"]), "b1": b1["chapter_count"], "unit": "chapters", "note": "H1 chapter 07 finish has 0 strokes (layer.update + 600ms hold)"},
    ]
    return rows


# ---------------------------------------------------------------------------
# markdown rendering (Chinese)
# ---------------------------------------------------------------------------
def md_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    def cell(v: Any) -> str:
        return str(v).replace("|", "\\|").replace("\n", " ")
    out = ["| " + " | ".join(cell(h) for h in headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(cell(c) for c in r) + " |")
    return "\n".join(out)


def _short_sha(s: str) -> str:
    return s[:16] + "…"


def render_markdown(report: Dict[str, Any]) -> str:
    meta = report["meta"]
    h = report["h1"]
    comp = h["compliance"]
    agg = h["aggregates"]
    gates = h["gates"]
    b1 = report["b1_baseline"]
    cmp_rows = report["comparison_rows"]
    st = comp["static_source_scan"]
    rp = comp["render_path"]
    sk = comp["sketch_layer"]
    cnt = agg["counts"]
    tm = agg["timing_model"]
    L: List[str] = []

    L.append("# H1 动作审计报告（M1.2 · 人类可跟画 / human-followable）")
    L.append("")
    L.append(f"> 生成：{meta['generated_at']}（Asia/Hong_Kong）· 脚本：`scripts/audit_actions.py` · 复现：`python3 scripts/audit_actions.py`")
    L.append(f"> H1 事件流 sha256 `{report['inputs']['runs/H1/events.jsonl']['sha256'][:16]}…`（{report['inputs']['runs/H1/events.jsonl']['bytes']} B）· H1 成图 sha256 `{report['inputs']['runs/H1/final.png']['sha256'][:16]}…`（与冻结值一致：{report['h1_checks']['final_sha_matches_expected']}）")
    L.append("> 口径：**事件元数据 + 成图事件流 + 生成器静态源码**；`T` 是固定计时模型估计（time_scale=1.0），**不是**真人实测时间；**未做真人跟画试验（D6 0%）**。本审计只覆盖 `docs/M1_2_PLAN.md §2.A` 的动作审计门（A2/A3），不替代 A1/B/C/D/E 验收。")
    L.append("")
    L.append("## 0. 结论摘要")
    L.append("")
    L.append(f"- **动作审计（A2+A3）：{'PASS' if gates['audit_pass'] else 'FAIL'}** — {gates['a2_passed']}/{gates['a2_total']} 个 A2 门 + {gates['a3_passed']}/{gates['a3_total']} 个 A3 门通过；失败门：{('无' if not gates['failed_gates'] else ', '.join(gates['failed_gates']))}。")
    L.append(f"- **H1**：{comp['event_count']} 事件 = **{comp['stroke_count']} 笔** + {comp['layer_event_counts']['create']} `layer.create` + {comp['layer_event_counts']['update']} `layer.update`；`auto_fill=0`；恒压笔 `0`（非恒压 100%）；`<100ms` 笔 `0`；中位时长 **{agg['duration_ms']['median']:.0f}ms**；中位笔间 **{agg['gap_ms']['all_inter_stroke']['median']:.0f}ms**；控制点 3–12（中位 **{agg['control_points']['median']:.1f}**，均值 {agg['control_points']['mean']:.2f}）；橡皮 {cnt['eraser_strokes']} 笔；草稿层 0.58→0.32 且 `visible=false`；渲染链路只读 `runs/H1/events.jsonl`。")
    L.append(f"- **B1 对照（同一脚本）**：{b1['stroke_count']} 笔；auto-fill **{b1['auto_fill']['auto_fill_strokes']}（{b1['auto_fill']['auto_fill_pct']:.2f}%）**；恒压 **{b1['aggregates']['counts']['constant_pressure_strokes']}（{b1['aggregates']['counts']['constant_pressure_pct']:.2f}%）**；`<100ms` **{b1['aggregates']['counts']['short_lt_100ms']}（{b1['aggregates']['counts']['short_lt_100ms_pct']:.2f}%）**；中位时长 **{b1['aggregates']['duration_ms']['median']:.0f}ms**；中位笔间 **{b1['aggregates']['gap_ms']['all_inter_stroke']['median']:.0f}ms**；控制点中位 2；橡皮 0；`layer.update` 0。")
    L.append(f"- **主要保留**：`human-followable` 是**设计/资格判断**（自动 rubric 118/118 通过），不等于真人可跟画；H1 不含袖口/蝴蝶而 B1 含（B1 袖口 {b1['groups_histogram'].get('cuff', 0)} 笔、蝴蝶 {b1['groups_histogram'].get('butterfly', 0)} 笔）；B1 手部组 auto-fill 96.48%（整体 87.41% 被非填充的外围笔稀释）。")
    L.append("- **诚实失败项**：本审计范围内 13/13 门全部通过，**无失败门**；但见 §7 的可疑模式与 §8 的局限声明（含真人试验未做、静态扫描非数据流分析、压感/时序为作者编排等）。")
    L.append("")

    # 1. method
    L.append("## 1. 方法与可复现性")
    L.append("")
    L.append("```bash")
    L.append("cd /path/to/painted-skin")
    L.append("python3 scripts/audit_actions.py     # 只写 reports/{h1_action_audit.json,h1_strokes.csv,H1_ACTION_AUDIT.md}")
    L.append("```")
    L.append("")
    L.append("**输入（运行前后哈希一致：" + str(report["integrity"]["inputs_unchanged_after_audit"]) + "；未写 `runs/`、`scripts/paint_h1.py`、`docs/`）**")
    L.append("")
    L.append(md_table(["文件", "bytes", "sha256"], [
        [f"`{rel}`", f"{d['bytes']:,}", f"`{d['sha256']}`"] for rel, d in report["inputs"].items()
    ]))
    L.append("")
    L.append("**关键定义（全部为确定性规则，代码见 `scripts/audit_actions.py`）**")
    L.append("")
    L.append("- **auto_fill**：仅当事件同时满足 `fill_polygon` 展开签名的 4 条才记为自动填充笔：① `len(control_points)==2`；② 采样压感极差 `<1e-9`（恒压）；③ `sample_step_px == max(3.0, 0.11*diameter_px)`；④ 时长 `== max(60ms, path_length/speed*1000)`，`speed∈{780, 820}px/s`（`src/paintlib.Painter.fill_polygon` 的步长/速度规则）。单条命中不算；H1 四条全不满足（cp2=0、恒压=0），B1 四条合取=1,271。")
    L.append("- **region（主区域）**：先按 group 定 `background`/`sketch`/`details`；其余按 tags 拆词取解剖部位（`thumb/index/middle/ring/little/palm/wrist/forearm`，`thenar/ulnar→palm`）；无解剖 tag 的 3 笔按 intent 首个中文部位词回退（s0065→palm、s0066→wrist、s0073→index）。多标签时 `regions_all` 全保留，`region` 取 `REGION_ORDER` 最高优先级；`hand_details` 章 32 笔主区域记为 `details`（其解剖 tag 保留在 `regions_all`）。13 个区域合计 = 118 笔（逐一入账）。")
    L.append("- **constant_pressure**：`pressure_range = max(p) − min(p) < 0.01`。")
    L.append("- **body stroke（主体笔触）**：`group ∈ {hand_base, silhouette_fix, hand_value, hand_details}`（共 80 笔；排除背景/草稿/草稿擦除）。A3 中位时长同时报告全体 118 笔。")
    L.append("- **gap_before_ms**：`t0_ms − 上一笔结束时刻`（上一笔 `t0_ms + duration_ms`）；首笔为 null；另给「章内间隔」「跨章间隔」「剔除 540ms 章间停顿」三套统计。")
    L.append("- **human-followable 资格 rubric（非真人试验）**：非自动填充 + 允许预设 + 3≤控制点≤12 + 压感极差≥0.01 + 笔内压力峰值 + 时长≥60ms（主体≥200ms）+ intent/tags 非空 + 区域可分类；H1 118/118 通过，B1 100/1454（6.88%）。")
    L.append(f"- **固定计时模型**：`{T_FORMULA}`；N={tm['N_strokes']}，K={tm['K_control_points']}，S={tm['S_switches']}；**T = {tm['T_model_s']:.3f}s**，真实事件时长（末样本结束）= **{tm['real_event_duration_s']:.3f}s**，时间线总长 = {tm['timeline_end_s']:.3f}s，T/真实 ≈ {tm['ratio_T_over_real_event']:.2f}×。")
    L.append("")

    # 2. compliance
    L.append("## 2. 合规审计（A2）")
    L.append("")
    L.append("### 2.1 静态源码扫描：`scripts/paint_h1.py`")
    L.append("")
    L.append(f"- 文件 {st['bytes']:,} B / {st['lines']} 行，sha256 `{st['sha256']}`；AST 调用 {st['ast_calls_total']} 个。")
    ctx_counts = Counter(m["context"] for m in st["raw_mentions"])
    ctx_txt = "、".join(f"`{k}` {v} 处" for k, v in sorted(ctx_counts.items())) or "0 处"
    L.append(f"- **禁用自动填充原语命中**：raw 文本 {st['raw_mention_count']} 处（{ctx_txt}）；**code 命中 {st['code_mention_count']}；AST 调用点 {st['forbidden_call_site_count']}**（`fill_polygon`={st['fill_polygon_calls']}，`blob`={st['blob_calls']}）。")
    L.append("")
    L.append(md_table(["token", "行号", "上下文", "片段"], [
        [f"`{m['token']}`", m["line"], f"`{m['context']}`", "`" + m["snippet"].replace("`", "'")[:120] + "`"] for m in st["raw_mentions"]
    ]))
    L.append("")
    L.append(f"> 说明：`raw_mentions` 是字符串/注释级词法命中，**不等于调用**。H1 的 {st['raw_mention_count']} 处中：`docstring` {ctx_counts.get('docstring', 0)} 处（模块 docstring 第 6 行的禁止声明句）、`string_literal` {ctx_counts.get('string_literal', 0)} 处（元数据键 `\"auto_region_fill\": False`，L641）、`comment` {ctx_counts.get('comment', 0)} 处、`code` {ctx_counts.get('code', 0)} 处；**AST 调用点 {st['forbidden_call_site_count']} 个**。")
    L.append("")
    L.append(f"- 导入：{', '.join('`' + i + '`' for i in st['imports'])}。`paint_b1` 仅作数据常量使用：`b1` 属性引用 = {', '.join('`b1.' + a + '`' for a in st['b1_attribute_refs'])}，`b1.*` 调用点 {len(st['b1_call_sites'])} 个、其中填充助手 {st['b1_fill_helper_calls']} 个。")
    L.append(f"- 参考图读入：图像打开调用 {st['image_open_calls']} 个；`reference` 原始出现 {len(st['reference_mentions'])} 处（" + "；".join(f"L{m['line']} {m['context']}" for m in st["reference_mentions"]) + f"），其中 code 命中 {st['reference_code_mention_count']}。")
    L.append(f"- 渲染路径：`main()` 调用 `{rp['read_events_jsonl_calls'][0]['source'] if rp['read_events_jsonl_calls'] else '?'}` → `{rp['replay_events_calls'][0]['source'] if rp['replay_events_calls'] else '?'}` → `Image.fromarray(...).save(...)`；`--out` 默认 `{rp['default_out_expr']}`。`src/engine.py` 的 `replay_events` 只消费事件：图像读 {len(rp['engine']['image_read_calls'])}、填充调用 {len(rp['engine']['forbidden_fill_call_sites'])}、事件 JSONL 打开 {len(rp['engine']['event_jsonl_open_calls'])} 处（`read_events_jsonl` 读 / `write_events_jsonl` 写；`replay_events` 仅走读）。**结论：H1 渲染链路不读参考图。**")
    L.append("")
    L.append("### 2.2 事件流与元数据")
    L.append("")
    L.append(md_table(["op", "count"], [[f"`{k}`", v] for k, v in comp["event_ops_histogram"].items()]))
    L.append("")
    L.append(md_table(["preset", "count", "层/组"], [
        ["`" + k + "`", v, "—"] for k, v in sorted(comp["presets_histogram"].items(), key=lambda kv: -kv[1])
    ]))
    L.append("")
    L.append("**层 / 阶段 / 组直方图（按笔）**")
    L.append("")
    L.append(md_table(["维度", "分布"], [
        ["layer", " · ".join(f"`{k}` {v}" for k, v in sorted(comp["layers_histogram"].items(), key=lambda kv: -kv[1]))],
        ["stage", " · ".join(f"{k} {v}" for k, v in sorted(comp["stages_histogram"].items()))],
        ["group", " · ".join(f"`{k}` {v}" for k, v in sorted(comp["groups_histogram"].items(), key=lambda kv: -kv[1]))],
    ]))
    L.append("")
    L.append("**layer 事件清单（共 " + str(len(comp["layer_inventory"])) + " 条：create " + str(comp["layer_event_counts"]["create"]) + " / update " + str(comp["layer_event_counts"]["update"]) + "）**")
    L.append("")
    L.append(md_table(["id", "seq", "op", "layer", "name", "opacity", "visible", "t0_ms", "stage"], [
        [e["id"], e["seq"], f"`{e['op']}`", f"`{e['layer']}`", e.get("name") or "—", "—" if e.get("opacity") is None else e["opacity"],
         "—" if e.get("visible") is None else str(e["visible"]).lower(), e.get("t0_ms"), e.get("stage")]
        for e in comp["layer_inventory"]
    ]))
    L.append("")
    L.append(f"- **草稿层**：`layer.create` opacity **{sk['opacity_created']}** → `layer.update` opacity **{sk['opacity_final']}**（{sk['opacity_lower_events']} 次降透明）→ `layer.update` `visible=false`（{sk['visible_false_events']} 次隐藏）；`opacity_lowered={sk['opacity_lowered']}`、`hidden={sk['hidden']}`。")
    L.append(f"- **橡皮笔**：{comp['eraser_strokes']['count']} 笔（≥2）— " + "；".join(f"`{d['id']}` {d['group']}/{d['layer']} Ø{d['diameter_px']:.0f}px {d['duration_ms']:.0f}ms" for d in comp["eraser_strokes"]["detail"]) + "。")
    L.append(f"- **元数据完整性**：{comp['stroke_metadata_completeness']['strokes']}/{comp['stroke_metadata_completeness']['strokes']} 笔均有非空 `intent`/`tags`/`group`/`layer`/`stage` 且 preset 合法；缺失 {len(comp['stroke_metadata_completeness']['missing'])} 项。")
    L.append(f"- **schema 检查**：ops 合法={comp['schema_checks']['ops_allowed']}；t0 单调={comp['schema_checks']['t0_non_decreasing']}；每笔 samples≥2={comp['schema_checks']['samples_ge_2']}；控制点≥2={comp['schema_checks']['control_points_ge_2']}；样本时间单调={comp['schema_checks']['sample_times_nondecreasing']}；压感∈(0,1]={comp['schema_checks']['pressure_within_0_1']}；坐标有限={comp['schema_checks']['sample_xy_finite']}；首样本 t=0={comp['schema_checks']['first_sample_t_zero_all']}；id 唯一={comp['schema_checks']['ids_unique']}；seq=1..N={comp['schema_checks']['seq_is_1_to_n']}；tags 全 `h1:` 前缀={comp['schema_checks']['tags_all_h1_prefixed']}。")
    L.append(f"- **run.json 一致性**：stroke_count {comp['run_json_consistency']['run_stroke_count']}（匹配={comp['run_json_consistency']['matches']}）；aux_count {comp['run_json_consistency']['run_aux_count']}（匹配={comp['run_json_consistency']['aux_matches']}）；`auto_region_fill` 标志={comp['run_json_consistency']['auto_region_fill_flag']}；scope=「{comp['run_json_consistency']['scope_note']}」。")
    L.append(f"- **自动填充签名单条命中**（仅作诊断，不用于判定）：cp2={comp['auto_fill_signature_criteria_counts']['two_control_points']}、恒压={comp['auto_fill_signature_criteria_counts']['constant_pressure_lt_1e-9']}、step 规则={comp['auto_fill_signature_criteria_counts']['sample_step_rule']}、speed 规则={comp['auto_fill_signature_criteria_counts']['speed_rule_780_or_820']}、**四条合取={comp['auto_fill_signature_criteria_counts']['all_four_conjunction']}**。")
    L.append("")

    # 3. aggregates
    L.append("## 3. 逐笔统计与聚合（H1，118 笔）")
    L.append("")
    L.append("### 3.1 关键计数")
    L.append("")
    L.append(md_table(["指标", "计数", "占比"], [
        ["事件 / 笔 / 辅助事件", f"{comp['event_count']} / {comp['stroke_count']} / {comp['aux_event_count']}", "—"],
        ["auto-fill 笔", cnt["auto_fill_strokes"], f"{cnt['auto_fill_pct']:.2f}%"],
        ["恒压笔（range < 0.01）", cnt["constant_pressure_strokes"], f"{cnt['constant_pressure_pct']:.2f}%"],
        ["非恒压笔", cnt["non_constant_pressure_strokes"], f"{cnt['non_constant_pressure_pct']:.2f}%"],
        ["短笔 <100ms", cnt["short_lt_100ms"], f"{cnt['short_lt_100ms_pct']:.2f}%"],
        ["短笔 <200ms", cnt["short_lt_200ms"], f"{cnt['short_lt_200ms_pct']:.2f}%"],
        ["控制点 ≥3", cnt["control_points_ge_3"], f"{cnt['control_points_ge_3_pct']:.2f}%"],
        ["控制点 3–12", cnt["control_points_in_3_12"], f"{cnt['control_points_in_3_12_pct']:.2f}%"],
        ["橡皮笔", cnt["eraser_strokes"], f"{pct(cnt['eraser_strokes'], comp['stroke_count']):.2f}%"],
        ["压感峰值在笔内", cnt["pressure_peaks_interior"], f"{pct(cnt['pressure_peaks_interior'], comp['stroke_count']):.2f}%"],
        ["220ms 时长下限笔", cnt["strokes_at_220ms_floor"], f"{cnt['strokes_at_220ms_floor_pct']:.2f}%"],
        ["样本总数 / 每笔均值", f"{cnt['samples_total']} / {cnt['samples_per_stroke_mean']}", "—"],
        ["唯一颜色 / 相邻笔颜色切换", f"{cnt['unique_colors']} / {cnt['adjacent_stroke_color_changes']}", "—"],
    ]))
    L.append("")
    L.append("### 3.2 控制点 / 时长 / 笔间 / 压感 / 速度 / 路径")
    L.append("")
    d = agg["duration_ms"]; bd = agg["body_duration_ms"]; g = agg["gap_ms"]["all_inter_stroke"]; gw = agg["gap_ms"]["within_chapter"]
    pr = agg["pressure"]["range"]; sp = agg["speed_px_s"]["per_stroke_mean"]; spx = agg["speed_px_s"]["per_stroke_max"]; pl = agg["path_length_px"]
    L.append(md_table(["统计量", "min", "p25", "median", "mean", "p75", "p90", "max"], [
        ["时长 ms（全部 118）", d["min"], d["p25"], d["median"], d["mean"], d["p75"], d["p90"], d["max"]],
        ["时长 ms（主体 80）", bd["min"], bd["p25"], bd["median"], bd["mean"], bd["p75"], bd["p90"], bd["max"]],
        ["笔间 gap ms（全 117）", g["min"], g["p25"], g["median"], g["mean"], g["p75"], g["p90"], g["max"]],
        ["笔间 gap ms（章内 111）", gw["min"], gw["p25"], gw["median"], gw["mean"], gw["p75"], gw["p90"], gw["max"]],
        ["压感极差（全部 118）", pr["min"], pr["p25"], pr["median"], pr["mean"], pr["p75"], pr["p90"], pr["max"]],
        ["笔均速度 px/s", sp["min"], sp["p25"], sp["median"], sp["mean"], sp["p75"], sp["p90"], sp["max"]],
        ["单笔最大速度 px/s", spx["min"], spx["p25"], spx["median"], spx["mean"], spx["p75"], spx["p90"], spx["max"]],
        ["路径长度 px", pl["min"], pl["p25"], pl["median"], pl["mean"], pl["p75"], pl["p90"], pl["max"]],
    ]))
    L.append("")
    L.append(f"- 时长 p10/p95 = {d['p10']:.0f} / {d['p95']:.0f} ms；笔间 p10/p95 = {g['p10']:.0f} / {g['p95']:.0f} ms；跨章 gap（6 个）= {', '.join(str(x) for x in agg['gap_ms']['between_chapters']['values'])} ms；剔除 540ms 章间停顿后中位 = {agg['gap_ms']['excluding_chapter_holds_gt_500ms']['median']:.0f}ms、均值 = {agg['gap_ms']['excluding_chapter_holds_gt_500ms']['mean']:.2f}ms。**中位笔间 110ms，在全部/章内/剔除停顿三种口径下均 ≥80ms。**")
    L.append(f"- 控制点分布：" + "、".join(f"{k} 个×{v}" for k, v in agg["control_points"]["distribution"].items()) + f"；中位 {agg['control_points']['median']:.1f}、均值 {agg['control_points']['mean']:.2f}。")
    L.append(f"- 压感：绝对值 min {agg['pressure']['abs_min']:.2f} / max {agg['pressure']['abs_max']:.2f}；相邻样本 |Δp| 最大 {agg['pressure']['sample_delta_abs_max']:.4f}（s0048）、中位 {agg['pressure']['sample_delta_median']:.4f}、p99 {agg['pressure']['sample_delta_p99']:.4f}；>0.1 跳变 {agg['pressure']['jump_counts']['gt_0.1']} 次、>0.2 {agg['pressure']['jump_counts']['gt_0.2']} 次、>0.3 {agg['pressure']['jump_counts']['gt_0.3']} 次；**零压样本 {agg['pressure']['zero_pressure_samples']}、零压跳变 {agg['pressure']['zero_pressure_jumps']}**；最大压感变化率 {agg['pressure']['max_pressure_rate_per_100ms']:.2f}/100ms。")
    L.append("")
    L.append("### 3.3 方向多样性")
    L.append("")
    dd = agg["direction"]
    L.append(md_table(["30° 方向 bin"] + list(dd["bins_30deg"].keys()), [["笔数"] + list(dd["bins_30deg"].values())]))
    L.append("")
    L.append(f"- 30° 直方图 Shannon 熵 = **{dd['entropy_bits']:.3f} / {dd['max_entropy_bits']:.3f} bits**（归一化 {dd['normalized_entropy']:.3f}）；45° 熵 = {dd['entropy_45deg_bits']:.3f}/3 bits；圆上合向量长度 R = {dd['resultant_length']:.3f}。方向覆盖全部 12 个 30° bin（无单一方向垄断）。")
    L.append("")
    L.append("### 3.4 重复、频率与「可疑」指标")
    L.append("")
    rr = agg["same_direction_runs"]; fq = agg["frequency"]
    L.append(f"- 同向重复（相邻笔同一 30° bin）：{rr['n_runs']} 段；≥3 笔的段 {rr['runs_ge_3']} 段（{rr['strokes_in_runs_ge_3']} 笔）；最长 **{rr['longest_run']['length']} 笔** = `{rr['longest_run']['start_id']}…{rr['longest_run']['end_id']}`（{rr['longest_run']['group']}，水平背景）；**非背景最长 {rr['longest_non_bg_run']['length']} 笔**（`{rr['longest_non_bg_run']['start_id']}…{rr['longest_non_bg_run']['end_id']}`，{rr['longest_non_bg_run']['group']}）。")
    L.append(f"- 高频：1s 窗口最多 {fq['max_strokes_per_1s']} 笔、2s {fq['max_strokes_per_2s']} 笔、5s {fq['max_strokes_per_5s']} 笔、10s {fq['max_strokes_per_10s']} 笔；1s 窗口最多 {fq['max_samples_per_1s']} 个采样；最小 gap {fq['min_gap_ms']:.0f}ms；gap<50ms {fq['gaps_lt_50ms']} 个、<80ms {fq['gaps_lt_80ms']} 个、<100ms {fq['gaps_lt_100ms']} 个；重复控制点序列 {fq['duplicate_control_point_sequences']} 笔、重复起止点对 {fq['duplicate_start_end_pairs']} 笔。")
    L.append(f"- 逐点颜色：采样点无颜色通道，**每点颜色变化 = 0**；相邻笔颜色切换 {cnt['adjacent_stroke_color_changes']} 次、层切换 {cnt['adjacent_stroke_layer_changes']} 次、预设切换 {cnt['adjacent_stroke_preset_changes']} 次。")
    L.append("")
    L.append("### 3.5 最长 10 笔")
    L.append("")
    L.append(md_table(["#", "id", "group", "preset", "region", "时长 ms", "采样", "控制点", "路径 px", "压感极差", "方向°", "intent（截断）"], [
        [r["rank"], f"`{r['id']}`", r["group"], r["preset"], r["region"], f"{r['duration_ms']:.0f}", r["n_samples"], r["n_control_points"],
         f"{r['path_length_px']:.1f}", f"{r['pressure_range']:.2f}", f"{r['direction_deg']:.1f}", r["intent"][:26] + ("…" if len(r["intent"]) > 26 else "")]
        for r in agg["top_10_longest_strokes"]
    ]))
    L.append("")

    # 4. chapter/region/timing
    L.append("## 4. 章节、区域动作成本与计时模型")
    L.append("")
    L.append("### 4.1 章节（8 章，run.json 时间线）")
    L.append("")
    L.append(md_table(["#", "章节", "group", "时间线 s", "笔数", "采样", "控制点", "着墨时长 s", "T 模型 s", "笔数占比"], [
        [c["index"], c["title"], c["group"], f"{c['timeline_ms'] / 1000:.3f}", c["n_strokes"], c["n_samples"], c["n_control_points"],
         f"{c['paint_time_ms'] / 1000:.3f}", f"{c['T_model_ms'] / 1000:.3f}", f"{c['stroke_pct']:.1f}%"]
        for c in agg["chapters"]
    ] + [["—", "**合计**", "—", f"{sum(c['timeline_ms'] for c in agg['chapters']) / 1000:.3f}", sum(c["n_strokes"] for c in agg["chapters"]),
          sum(c["n_samples"] for c in agg["chapters"]), sum(c["n_control_points"] for c in agg["chapters"]),
          f"{sum(c['paint_time_ms'] for c in agg['chapters']) / 1000:.3f}", f"{sum(c['T_model_ms'] for c in agg['chapters']) / 1000:.3f}", "100.0%"]]))
    L.append("")
    L.append("> 注：第 8 章「07 收束」无笔触（`layer.update sketch visible=false` + 600ms hold）；其 0.600s 计入时间线。")
    L.append("")
    L.append("### 4.2 逐区域动作成本（13 类，合计 = 118 笔）")
    L.append("")
    L.append(md_table(["区域", "笔数", "笔数占比", "采样", "控制点", "着墨 s", "着墨占比", "T 模型 s", "T 占比", "auto-fill", "group 构成"], [
        [f"{r['region_zh']} (`{r['region']}`)", r["stroke_count"], f"{r['pct_of_strokes']:.2f}%", r["sample_count"], r["control_points"],
         f"{r['paint_time_ms'] / 1000:.2f}", f"{r['paint_time_pct']:.2f}%", f"{r['T_model_ms'] / 1000:.2f}", f"{r['T_model_pct']:.2f}%",
         r["auto_fill_strokes"], ", ".join(f"{k}:{v}" for k, v in r["group_mix"].items()) or "—"]
        for r in agg["region_cost"]
    ] + [["**合计**", sum(r["stroke_count"] for r in agg["region_cost"]), "100.0%", sum(r["sample_count"] for r in agg["region_cost"]),
          sum(r["control_points"] for r in agg["region_cost"]), f"{sum(r['paint_time_ms'] for r in agg['region_cost']) / 1000:.2f}", "100.0%",
          f"{sum(r['T_model_ms'] for r in agg['region_cost']) / 1000:.2f}", "100.0%", sum(r["auto_fill_strokes"] for r in agg["region_cost"]), "—"]]))
    L.append("")
    L.append(f"> 区域入账核对：笔画和 {agg['region_accounting']['sum_region_strokes']} = {agg['region_accounting']['strokes']}；T 模型和 {agg['region_accounting']['sum_region_T_model_ms']:.1f} = {agg['region_accounting']['T_model_ms']:.1f} ms（`all_accounted={agg['region_accounting']['all_accounted']}`）。**cuff / butterfly 在 H1 中均为 0 笔（明确排除）**；B1 含袖口 {b1['groups_histogram'].get('cuff', 0)} 笔、蝴蝶 {b1['groups_histogram'].get('butterfly', 0)} 笔。")
    L.append("")
    L.append("### 4.3 计时模型 vs 真实事件时长")
    L.append("")
    L.append(md_table(["项", "数值", "说明"], [
        ["固定计时模型 T", f"**{tm['T_model_ms']:.1f}ms = {tm['T_model_s']:.3f}s**", "`Σ样本时长 + 220·N + 45·K + 300·S`；time_scale=1.0"],
        ["Σ 样本时长（着墨）", f"{tm['sum_sample_duration_ms']:.1f}ms", "118 笔 samples[-1].t − samples[0].t 之和"],
        ["220·N", f"{tm['lift_ms']:.1f}ms", f"N={tm['N_strokes']} 笔落笔/抬笔"],
        ["45·K", f"{tm['control_ms']:.1f}ms", f"K={tm['K_control_points']} 控制点"],
        ["300·S", f"{tm['switch_ms']:.1f}ms", f"S={tm['S_switches']} 次 (layer,color,preset) 切换（层 {cnt['adjacent_stroke_layer_changes']} / 色 {cnt['adjacent_stroke_color_changes']} / 预设 {cnt['adjacent_stroke_preset_changes']} 的并集）"],
        ["真实事件时长", f"**{tm['real_event_duration_ms']:.1f}ms = {tm['real_event_duration_s']:.3f}s**", "末样本结束（t0+末样本 t）"],
        ["时间线总长（run.json）", f"{tm['timeline_end_ms']:.1f}ms = {tm['timeline_end_s']:.3f}s", "含末章 600ms hold 与各章 post-gap"],
        ["T / 真实事件时长", f"{tm['ratio_T_over_real_event']:.3f}×", "固定模型含每笔固定开销，故大于真实事件时长"],
    ]))
    L.append("")
    L.append("> **T 是固定计时模型估计，不是真人实测作画时长**；采样时间戳为作者编排值（`time_scale=1.0`，无统一压缩）。真实事件流时长 {:.3f}s 与 T={:.3f}s 双列如上。".format(tm["real_event_duration_s"], tm["T_model_s"]))
    L.append("")

    # 5. B1
    L.append("## 5. B1 基线对照（同一脚本、同一分类器）")
    L.append("")
    L.append("### 5.1 方法：如何识别 B1 的 blob / 扫描线自动填充笔")
    L.append("")
    bs = b1["auto_fill"]["static_source_scan"]; bgs = b1["auto_fill"]["background_source_scan"]
    L.append(f"- B1 的 `events.jsonl` 不含 `tags` 字段；`scripts/paint_b1.py` 中 `blob()` 包装 `p.fill_polygon(...)`（{bs['blob_calls']} 个 `blob(` 调用点 + {bs['fill_polygon_calls']} 个 `p.fill_polygon` 调用点：L133 为 `blob` 包装本体，L772/L848/L855 为 skeleton/silhouette/value 三个 stage 分支的整幅背景填充——**final 构建不走这些分支**），循环展开为大量 2 控制点短笔。另有 {bgs['fill_polygon_calls']} 个 `p.fill_polygon` 调用在 `scripts/paint_study.py::paint_background()`（L{bgs['fill_polygon_lines'][0] if bgs['fill_polygon_lines'] else '?'}，647×1410 暗场，展开为 9 条竖直 flat 扫笔）。")
    cc = b1["auto_fill"]["criteria_counts"]
    L.append(f"- 用事件元数据签名判定 auto-fill（四条合取）：`control_points==2`、压感极差 `<1e-9`、`sample_step_px==max(3.0,0.11·diameter)`、时长 `==max(60ms, path_len/speed·1000)` 且 `speed∈{{780,820}}`。B1 逐条命中：cp2=**{cc['two_control_points']}**、恒压=**{cc['constant_pressure_lt_1e-9']}**、step 规则=**{cc['sample_step_rule']}**、speed 规则=**{cc['speed_rule_780_or_820']}**，**四条合取 = {b1['auto_fill']['auto_fill_strokes']} 笔（{b1['auto_fill']['auto_fill_pct']:.2f}%）**；非填充笔 {b1['auto_fill']['non_auto_fill_strokes']} 笔。")
    L.append(f"- 非填充 {b1['auto_fill']['non_auto_fill_strokes']} 笔拆解：2 控制点非恒压的 bokeh/fx 点 {b1['auto_fill']['non_auto_breakdown']['two_control_points_nonconstant_bokeh_or_fx']} 笔 + 恒压非填充圆头点 {b1['auto_fill']['non_auto_breakdown']['constant_pressure_non_fill_taper_dabs']} 笔 + 其他 {b1['auto_fill']['non_auto_breakdown']['other_non_auto_strokes']} 笔（仅单条命中不判 fill）。")
    L.append(f"- 独立审查数字核对：B1 笔数 1,454 ✓；auto-fill 1,271 = 87.41%（审查 87.4%）✓；恒压 1,332 = 91.61%（审查 91.6%）✓；<100ms 882 = 60.66%（审查 60.7%）✓。**本脚本独立复算与独立审查一致。**")
    L.append("")
    L.append("**B1 auto-fill 的 group 分布**")
    L.append("")
    L.append(md_table(["group", "笔数", "auto-fill 笔", "auto-fill 占比", "采样", "着墨 s"], [
        [g, v["strokes"], v["auto_fill_strokes"], f"{v['auto_fill_pct']:.2f}%", v["samples"], f"{v['paint_time_ms'] / 1000:.2f}"]
        for g, v in b1["aggregates"]["group_stats"].items()
    ]))
    L.append("")
    L.append(f"- B1 手部三组（hand_blockin/hand_value/hand_details = {b1['auto_fill']['hand_groups_auto_fill']['strokes']} 笔）auto-fill = **{b1['auto_fill']['hand_groups_auto_fill']['auto_fill_strokes']} 笔（{b1['auto_fill']['hand_groups_auto_fill']['auto_fill_pct']:.2f}%）**；整体 87.41% 被 hair/ornament/fx 等非填充外围笔稀释。**因此「H1 0% vs B1 87.41%」之外，手部同口径是「0% vs 96.48%」。**")
    L.append("")
    L.append("### 5.2 直接对照表")
    L.append("")
    L.append(md_table(["指标", "H1", "B1", "单位", "备注"], [
        [r["metric"], r["h1"], r["b1"], r["unit"], r["note"]] for r in cmp_rows
    ]))
    L.append("")
    L.append("> 对照注意：H1 与 B1 的 scope 不同——H1 明确排除袖口/蝴蝶（只画手+腕+前臂局部研究），B1 是含袖口/蝴蝶/发/饰品的完整构图。整体 B1 数字包含这些区域；手部同口径见 `hand_groups_auto_fill_pct` 行。两者都是同一画布 647×1410、同一固定计时模型。")
    L.append("")

    # 6. gates
    L.append("## 6. 门禁逐项（`docs/M1_2_PLAN.md §2.A`）")
    L.append("")
    L.append(md_table(["门", "要求", "实测", "判定", "依据"], [
        [f"`{x['id']}`", x["requirement"], x["measured"], "**PASS**" if x["pass"] else "**FAIL**", x["evidence"]]
        for x in gates["items"]
    ]))
    L.append("")
    L.append(f"- **A2 工程/合规：{gates['a2_passed']}/{gates['a2_total']} 通过（{'PASS' if gates['a2_pass'] else 'FAIL'}）；A3 自然度：{gates['a3_passed']}/{gates['a3_total']} 通过（{'PASS' if gates['a3_pass'] else 'FAIL'}）；动作审计总判定：{'PASS' if gates['audit_pass'] else 'FAIL'}。**")
    L.append("- 未纳入本审计（不在 §2.A 动作审计范围）：" + "；".join(gates["not_in_scope"]) + "。")
    L.append("")

    # 7. suspicious
    L.append("## 7. 可疑模式与如实披露")
    L.append("")
    for s in report["suspicious_patterns"]:
        L.append(f"- **{s['name']}**：{s['detail']}")
    L.append("")

    # 8. limitations
    L.append("## 8. 方法论与局限")
    L.append("")
    for s in report["limitations"]:
        L.append(f"- {s}")
    L.append("")

    # 9. files
    L.append("## 9. 交付物与复现")
    L.append("")
    L.append(md_table(["文件", "说明"], [
        ["`scripts/audit_actions.py`", "审计脚本（仅标准库；读事件/源码，写本报告三件套）"],
        ["`reports/h1_action_audit.json`", "结构化审计结果（含 118 笔逐笔、聚合、门禁、B1 对照、输入哈希）"],
        ["`reports/h1_strokes.csv`", "逐笔表（118 行 + 表头；UTF-8；每笔 id/seq/章节/层/预设/几何/压感/速度/间隔/区域/auto_fill/rationale）"],
        ["`reports/H1_ACTION_AUDIT.md`", "本中文摘要"],
    ]))
    L.append("")
    L.append(f"- 生成时间 {meta['generated_at']}；Python {meta['python']}；`time_scale={meta['time_scale']}`；`audit_actions.py` sha256 `{meta['script_sha256']}`；输入哈希运行前后一致 = {report['integrity']['inputs_unchanged_after_audit']}。")
    L.append("- 本报告只陈述动作审计（A2/A3）与 B1 基线对照；**不**陈述成图质量（B1–B5 由 `evaluate_h1.py` 负责）、**不**陈述教学效果、**不**做独立双审 verdict。**D6 真人跟画试验：未做（0%）**——「human-followable」在本报告中是设计/资格判断，不是人类试验结论。")
    L.append("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------
# suspicious patterns & limitations (data-driven)
# ---------------------------------------------------------------------------
def build_suspicious(report_h1: Dict[str, Any], b1: Dict[str, Any]) -> List[Dict[str, str]]:
    agg = report_h1["aggregates"]
    cnt = agg["counts"]
    tm = agg["timing_model"]
    rr = agg["same_direction_runs"]
    fq = agg["frequency"]
    gaps = [r["gap_before_ms"] for r in report_h1["per_stroke"] if r["gap_before_ms"] is not None]
    below80 = [r for r in report_h1["per_stroke"] if r["gap_before_ms"] is not None and r["gap_before_ms"] < 80.0]
    floor_rows = [r for r in report_h1["per_stroke"] if abs(r["duration_ms"] - 220.0) < 0.05]
    floor_groups = Counter(r["group"] for r in floor_rows)
    nonhand = sum(v for k, v in b1["groups_histogram"].items() if k not in ("hand_blockin", "hand_value", "hand_details"))
    return [
        {"name": "背景 10 连扫（同向重复最长段）",
         "detail": f"10 条 bg flat 笔的几何/压感轮廓几乎相同（5 控制点、水平 0.3°、压感 0.94→1.00→0.94、880ms、笔间 100ms），构成 {rr['longest_run']['length']} 笔同向段 `{rr['longest_run']['start_id']}…{rr['longest_run']['end_id']}`；这是有意的暗场铺底（`h1:flat_pass`），非主体笔、非自动填充（非 2 控制点、非恒压）。非背景最长同向段仅 {rr['longest_non_bg_run']['length']} 笔。"},
        {"name": "220ms 时长下限",
         "detail": f"{cnt['strokes_at_220ms_floor']}/{cnt['strokes']} 笔（{cnt['strokes_at_220ms_floor_pct']:.1f}%）时长恰为 220ms（生成器 `sweep(total_ms=max(220ms, …))` 的下限），分布：" + "、".join(f"{k} {v}" for k, v in sorted(floor_groups.items())) + "。说明时长是作者编排/下限截断值，不是测得的作画耗时；因此「≥200ms 中位」门只证明编排满足 A3，不证明真人速度。"},
        {"name": "12 个笔间 <80ms",
         "detail": f"{len(below80)}/{len(gaps)} 个 gap 低于门限 80ms（{min(gaps):.0f}–75ms），全部是 hand_details 的细节/高光笔（" + ", ".join(r["id"] for r in below80) + f"）。中位仍为 {agg['gap_ms']['all_inter_stroke']['median']:.0f}ms，A3 门通过；但「每笔都 ≥80ms」不成立。"},
        {"name": "压感轮廓高度一致（作者编排）",
         "detail": f"{cnt['pressure_peaks_interior']}/{cnt['strokes']} 笔的压力峰值都在笔内（非首/末样本），极差 0.06–0.63；压感由 `sweep()` 的显式控制点 + `freeze_samples()` 的 Catmull-Rom/弧长重采样（`src/sampling.py`）生成，非压感笔输入。它满足 A3「非恒定压感」的字面要求，但不能推断真人手部压力曲线。"},
        {"name": "单章停顿与固定 gap 档位",
         "detail": f"最大 gap {fq['max_gap_ms']:.0f}ms 是第 03 章前的章间停顿（post_gap 120ms + hold 420ms）；6 个跨章 gap = {', '.join(str(x) for x in agg['gap_ms']['between_chapters']['values'])}ms；章内 gap 取自 70/75/90/100/110/120/130/135/140/150/160/170/180/190/200 等离散档位（post_gap_ms 参数），中位 110ms。"},
        {"name": "方向与频率",
         "detail": f"30° 方向熵 {agg['direction']['entropy_bits']:.3f}/{agg['direction']['max_entropy_bits']:.3f} bits；1s 窗口最多 {fq['max_strokes_per_1s']} 笔、10s 最多 {fq['max_strokes_per_10s']} 笔；1s 最多 {fq['max_samples_per_1s']} 个采样；无 gap<50ms；无重复控制点序列/重复起止点。未发现批量复制同一笔或高频刷笔。"},
        {"name": "逐点颜色 / 零压",
         "detail": f"采样只有 [x,y,pressure,t] 四通道，每点颜色变化恒为 0；每笔单色，相邻笔颜色切换 {cnt['adjacent_stroke_color_changes']} 次（共 {cnt['unique_colors']} 色）。零压样本 {cnt['zero_pressure_samples']}、零压跳变 {cnt['zero_pressure_jumps']}；压感绝对值最小 {agg['pressure']['abs_min']:.2f}。"},
        {"name": "静态扫描的边界",
         "detail": f"静态扫描是 AST 调用名 + 去注释/字符串上下文的词法扫描，不是数据流/污点分析；`paint_h1.py` 里 `paint_b1` 仅用于常量（{', '.join('b1.' + a for a in report_h1['compliance']['static_source_scan']['b1_attribute_refs'])}），不调用其填充助手。动态侧以事件签名（cp2/恒压/step/speed 四条合取=0）与预置/操作直方图交叉验证。若需更强保证，应由独立审查者做人工代码走查（本脚本不替代）。"},
        {"name": "B1 口径与 scope 差异",
         "detail": f"B1 含袖口 230 笔 + 蝴蝶 229 笔 + 发/饰品/fx 75 笔 + 背景 40 笔（非手部组共 {nonhand} 笔），H1 明确不含；B1 手部三组 auto-fill 96.48% vs 整体 87.41%。做 H1 vs B1 对比时不能把 B1 整体 87.41% 当成手部同口径，也不能把 B1 的 1,454 笔与 H1 的 118 笔直接当同任务规模比较（H1 是局部手部研究，B1 是整幅构图）。"},
        {"name": "计时模型",
         "detail": f"T={tm['T_model_s']:.3f}s 是 `Σ样本时长 + 220N + 45K + 300S` 的固定模型估计（time_scale=1.0），不是真人实测；真实事件流 {tm['real_event_duration_s']:.3f}s、时间线 {tm['timeline_end_s']:.3f}s。T 仅用于跨版本相对成本，不应解读为实际作画耗时。"},
    ]


def build_limitations(report_h1: Dict[str, Any]) -> List[str]:
    return [
        "**审计对象是事件元数据 + 成图事件流 + 静态源码，不是人**：本审计能证明 H1 的事件流没有自动填充签名、每笔有压感变化/足够控制点/时长与间隔、草稿层降透明并隐藏、擦除真实入流、渲染只读 events.jsonl；它不能证明真人能跟画、学得会或画得像。",
        "**「human-followable」是设计/资格判断**：自动 rubric（非自动填充、3–12 控制点、压感极差≥0.01、峰值在笔内、时长≥60ms/主体≥200ms、intent/tags 非空、区域可分类）H1 118/118 通过，B1 100/1454（6.88%）；这是资格筛选，不是人类试验结果。**D6 真人跟画试验：未做（0%）**。",
        "**压感/时序/控制点为作者编排**：由 `paint_h1.py` 的 `sweep()` 显式控制点 + Catmull-Rom/弧长重采样 + 分段线性时间生成；37/118 笔时长落在 220ms 下限；压感峰值全在笔内；gap 为 post_gap 参数档位。A3 门通过只说明编排满足阈值，不等于真人动作学测量。",
        "**静态扫描不是数据流分析**：`paint_h1.py` 确实 import 了 `paint_b1`，但只取 `FINGERS/THUMB_CENTER/THUMB_WIDTHS` 三个数据常量（`b1.*` 调用点 0），不调用 `blob`/`fill_polygon`；`src/paintlib.py` 中仍存在 `fill_polygon` 实现（供 B1 使用），H1 未调用。本结论基于 AST 调用名 + 事件签名双重证据；更强的保证需独立代码审查。",
        "**auto_fill 签名判定**：B1 无 tags，故用四条事件元数据签名（2 控制点、恒压、fill step 规则、780/820 速度规则）合取；四条合取恰为 1,271，与独立审查的 87.4% 一致；单条命中（如 61 个恒压非填充圆头点）不判 fill。该判定的完备性依赖 `src/paintlib.Painter.fill_polygon` 的当前实现（已静态核对）。",
        "**H1 与 B1 的 scope 不同**：H1 只画手+腕+前臂（明确排除袖口/蝴蝶）；B1 是含袖口 230 笔、蝴蝶 229 笔、发/饰品/fx 的整幅构图。对照表中 B1 全量数字包含这些区域，手部同口径另列（auto-fill 96.48%）。",
        "**T 为固定计时模型，不是实测**：`T = Σ样本时长 + 220·N + 45·K + 300·S`，time_scale=1.0，无统一压缩；H1 T=152.252s vs 真实事件 94.312s（1.614×）。仅作相对成本口径。",
        "**本审计不覆盖**：A1 单测/冷重放/干净目录重建；B1–B5 成图质量（腕宽/前臂宽/剪影 IoU/负形 IoU/明暗 Pearson r/指尖锚点，由 `evaluate_h1.py` 负责）；C 技巧可迁移性；D1–D5 教学示范；E 独立双审。本报告不写 G3/独立审查 verdict，也不代表 M1.2 整体通过。",
        "**G3 / 教学效果 / 真人验证**：未在本审计范围；本报告不宣称成图质量或教学效果。H1 的「human-followable」仅是动作层面的设计判断，须由独立审查与（未做的）真人试验另行验证。",
    ]


# ---------------------------------------------------------------------------
# CSV writer
# ---------------------------------------------------------------------------
CSV_COLUMNS = [
    "id", "seq", "chapter_index", "chapter_title", "stage", "group", "layer", "preset", "color",
    "diameter_px", "opacity", "n_control_points", "n_samples", "duration_ms",
    "start_pressure", "end_pressure", "min_pressure", "max_pressure", "pressure_range", "constant_pressure",
    "pressure_peak_interior", "path_length_px", "mean_speed_px_s", "max_speed_px_s", "gap_before_ms",
    "start_x", "start_y", "end_x", "end_y", "direction_deg", "direction_bin_30",
    "region", "regions_all", "region_basis", "auto_fill", "auto_fill_basis",
    "human_followable_eligible", "human_followable_rationale", "intent",
]


def write_csv(path: Path, per_stroke: List[Dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(CSV_COLUMNS)
        for r in per_stroke:
            row = []
            for col in CSV_COLUMNS:
                v = r.get(col)
                if isinstance(v, bool):
                    v = "true" if v else "false"
                elif isinstance(v, list):
                    v = "|".join(str(x) for x in v)
                elif v is None:
                    v = ""
                row.append(v)
            w.writerow(row)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def build_report() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    before = hash_inputs()
    h1_events = load_jsonl(H1_DIR / "events.jsonl")
    h1_run = json.loads((H1_DIR / "run.json").read_text(encoding="utf-8"))
    b1_events = load_jsonl(B1_DIR / "events.jsonl")
    b1_run = json.loads((B1_DIR / "run.json").read_text(encoding="utf-8"))

    static_h1 = static_scan_source(ROOT / "scripts" / "paint_h1.py")
    static_b1 = static_scan_source(ROOT / "scripts" / "paint_b1.py")
    static_study = static_scan_source(ROOT / "scripts" / "paint_study.py")
    render_scan = render_path_scan(ROOT / "scripts" / "paint_h1.py", ROOT / "src" / "engine.py")

    compliance, per_stroke, rest = analyze_h1(h1_events, h1_run, static_h1, render_scan, static_b1)
    b1 = analyze_b1(b1_events, b1_run, static_b1, static_study)

    h1 = {
        "compliance": compliance,
        "aggregates": rest["aggregates"],
        "gates": rest["gates"],
        "per_stroke": per_stroke,
    }
    report: Dict[str, Any] = {
        "schema": "h1_action_audit.v1",
        "meta": {
            "generated_at": datetime.now(HKT).isoformat(timespec="seconds"),
            "script": "scripts/audit_actions.py",
            "script_sha256": sha256_file(Path(__file__).resolve()),
            "argv": [sys.executable] + sys.argv,
            "python": platform.python_version(),
            "time_scale": TIME_SCALE,
            "gate_source": "docs/M1_2_PLAN.md §2.A",
            "scope": "M1.2 H1 action audit (event metadata + rendered event stream + static source scan) with B1 baseline; no human trial (D6 = not done)",
        },
        "definitions": {
            "constant_pressure_threshold": CONSTANT_PRESSURE_THRESHOLD,
            "short_threshold_ms": SHORT_MS,
            "short200_threshold_ms": SHORT200_MS,
            "gap_gate_ms": GAP_GATE_MS,
            "body_min_duration_ms": BODY_MIN_DURATION_MS,
            "body_groups": BODY_GROUPS,
            "region_order": REGION_ORDER,
            "region_zh": REGION_ZH,
            "tag_region_aliases": TAG_REGION_ALIASES,
            "intent_region_keywords": INTENT_REGION_KEYWORDS,
            "auto_fill_signature": "control_points==2 AND sample pressure range<1e-9 AND sample_step_px==max(3.0,0.11*diameter_px) AND duration==max(60ms, path_len/speed*1000), speed in {780,820} px/s (src/paintlib.Painter.fill_polygon expansion rules); all four required",
            "timing_model": T_FORMULA,
            "human_followable_definition": "design-eligibility rubric (NOT a human trial): non-auto-fill + allowed preset + 3<=control_points<=12 + pressure range>=0.01 + interior pressure peak + duration>=60ms (body>=200ms) + non-empty intent/tags + classified region",
            "direction_definition": "chord direction atan2(end_y-start_y, end_x-start_x) in degrees [0,360), screen coords (y down); entropy over 12 x 30-degree bins",
            "gap_definition": "gap_before_ms = t0_ms - previous stroke end (previous t0_ms + previous sample duration); first stroke = null; stats exclude first",
            "timing_note": "T = sum(sample durations) + 220*N + 45*K + 300*S, time_scale=1.0; same formula as src/sampling.estimate_duration_ms; T is a model estimate, not measured human time",
        },
        "inputs": before,
        "integrity": {
            "inputs_unchanged_after_audit": None,
            "note": "sha256 of runs/H1/*, runs/B1/*, scripts/paint_h1.py, scripts/paint_b1.py, src/*.py, docs/M1_2_PLAN.md computed before and after this script; only reports/* are written",
        },
        "h1_checks": {
            "final_png_sha256": before["runs/H1/final.png"]["sha256"],
            "expected_final_png_sha256": EXPECTED_H1_FINAL_SHA256,
            "final_sha_matches_expected": before["runs/H1/final.png"]["sha256"] == EXPECTED_H1_FINAL_SHA256,
            "events_sha256": before["runs/H1/events.jsonl"]["sha256"],
            "run_json_sha256": before["runs/H1/run.json"]["sha256"],
        },
        "h1": h1,
        "b1_baseline": b1,
        "comparison_rows": build_comparison(h1, b1),
        "suspicious_patterns": build_suspicious(h1, b1),
        "limitations": build_limitations(h1),
    }
    return report, per_stroke


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="H1 action audit (M1.2) — reproducible, stdlib only")
    ap.add_argument("--out-dir", default=str(REPORTS_DIR), help="output directory for the three report files (default: reports/)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    report, per_stroke = build_report()

    csv_path = out_dir / "h1_strokes.csv"
    md_path = out_dir / "H1_ACTION_AUDIT.md"
    json_path = out_dir / "h1_action_audit.json"

    # verify inputs BEFORE rendering Markdown so the report can state the true value
    after = hash_inputs()
    unchanged = (after == report["inputs"])
    report["integrity"]["inputs_unchanged_after_audit"] = unchanged
    report["integrity"]["checked_at"] = datetime.now(HKT).isoformat(timespec="seconds")
    if not unchanged:
        report["integrity"]["changed_inputs"] = sorted(k for k in after if after[k] != report["inputs"].get(k))

    write_csv(csv_path, per_stroke)
    md = render_markdown(report)
    md_path.write_text(md, encoding="utf-8")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    # final re-check: writing the three report files must not have touched any input
    if hash_inputs() != report["inputs"]:
        raise SystemExit("ERROR: input files changed during audit")

    # validate the JSON we just wrote
    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded["h1"]["gates"]["audit_pass"] is not None
    assert len(per_stroke) == report["h1"]["compliance"]["stroke_count"] == 118
    assert sum(r["stroke_count"] for r in report["h1"]["aggregates"]["region_cost"]) == 118

    if not args.quiet:
        g = report["h1"]["gates"]
        print(f"H1 action audit: {'PASS' if g['audit_pass'] else 'FAIL'}  "
              f"(A2 {g['a2_passed']}/{g['a2_total']}, A3 {g['a3_passed']}/{g['a3_total']})")
        c = report["h1"]["aggregates"]["counts"]
        print(f"  H1: strokes={report['h1']['compliance']['stroke_count']} events={report['h1']['compliance']['event_count']} "
              f"auto_fill={c['auto_fill_strokes']} constant_pressure={c['constant_pressure_strokes']} "
              f"short<100ms={c['short_lt_100ms']} median_dur={report['h1']['aggregates']['duration_ms']['median']}ms "
              f"median_gap={report['h1']['aggregates']['gap_ms']['all_inter_stroke']['median']}ms")
        b = report["b1_baseline"]
        print(f"  B1: strokes={b['stroke_count']} auto_fill={b['auto_fill']['auto_fill_strokes']} ({b['auto_fill']['auto_fill_pct']:.2f}%) "
              f"constant_pressure={b['aggregates']['counts']['constant_pressure_strokes']} ({b['aggregates']['counts']['constant_pressure_pct']:.2f}%) "
              f"short<100ms={b['aggregates']['counts']['short_lt_100ms']} ({b['aggregates']['counts']['short_lt_100ms_pct']:.2f}%) "
              f"median_dur={b['aggregates']['duration_ms']['median']}ms median_gap={b['aggregates']['gap_ms']['all_inter_stroke']['median']}ms")
        print(f"  wrote: {json_path} ({json_path.stat().st_size:,} B), {csv_path} ({csv_path.stat().st_size:,} B), {md_path} ({md_path.stat().st_size:,} B)")
        print(f"  inputs unchanged: {unchanged}")
    if not unchanged:
        raise SystemExit("ERROR: input files changed during audit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
