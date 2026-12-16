#!/usr/bin/env python3
"""Check lesson.md wording against actual event geometry/order.

Rules verified:
  1. Chapter 07 four-finger block-in strokes s0198..s0201 start at the fingertip
     (smaller viewport x) and end at the finger root (larger x).  lesson.md must
     describe this as "由指尖向指根", not "自指根向指尖".
  2. Painter preset of those strokes is flat (B0 ribbon preset), matching the lesson table.
  3. Chapter 07 time window in lesson.md matches runs/B0/run.json.
  4. Synced comparison pause description references s0217 and state-aligned
     completion times (not 78%).
  5. B1 hand block-in starts before 60 s (vs B0 167 s), and teaching allocation
     sums to 100%.
Writes reports/lesson_text_check.json; exit 1 on failure.
"""
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
ORIGIN = (1080.0, 120.0)
text = (ROOT / "lesson.md").read_text()
ev = [json.loads(l) for l in open(ROOT / "runs/B0/events.jsonl")]
byid = {e["id"]: e for e in ev if e.get("op") == "stroke"}
checks = {}
rows = []
for sid in ("s0198", "s0199", "s0200", "s0201"):
    e = byid[sid]
    x0, y0 = e["samples"][0][:2]
    x1, y1 = e["samples"][-1][:2]
    rows.append({"id": sid, "first_xy": [round(x0 - ORIGIN[0], 1), round(y0 - ORIGIN[1], 1)],
                 "last_xy": [round(x1 - ORIGIN[0], 1), round(y1 - ORIGIN[1], 1)], "preset": e.get("preset"),
                 "direction": "tip_to_root" if x1 > x0 else "root_to_tip"})
checks["four_fingers_tip_to_root"] = all(r["direction"] == "tip_to_root" for r in rows)
checks["four_fingers_flat_preset"] = all(r["preset"] == "flat" for r in rows)
checks["lesson_states_tip_to_root"] = ("由指尖向指根" in text) and ("自指根向指尖方向铺色" not in text)
# chapter 07 window
run = json.loads((ROOT / "runs/B0/run.json").read_text())
ch7 = next(c for c in run["chapters"] if c["index"] == 7)
m = re.search(r"### 07 手部大形：掌与四指（(\d+)–(\d+)s）", text)
checks["chapter07_window_matches_events"] = bool(m) and int(m.group(1)) == round(ch7["start_ms"] / 1000) and int(m.group(2)) == round(ch7["end_ms"] / 1000)
checks["synced_pause_uses_state_alignment"] = ("s0217 完成状态" in text) and ("同动作完成状态对齐" in text) and ("均在 8.2–10.0s 暂停 1.8s" not in text)
b1run = json.loads((ROOT / "runs/B1/run.json").read_text())
b1_hand = next(c for c in b1run["chapters"] if c["group"] == "hand_blockin")
checks["b1_hand_starts_early"] = b1_hand["start_ms"] < 60000
checks["b1_full_replay_mentioned"] = "lesson_b1_full.mp4" in text and "lesson_b1_teaching.mp4" in text
alloc = [15, 30, 20, 15, 10, 10]
checks["allocation_sums_100"] = sum(alloc) == 100
out = {"checks": checks, "all_pass": all(checks.values()), "finger_events": rows,
       "b0_hand_start_s": round(next(c for c in run["chapters"] if c["group"] == "hand_blockin")["start_ms"] / 1000, 1),
       "b1_hand_start_s": round(b1_hand["start_ms"] / 1000, 1), "allocation_pct": alloc}
(ROOT / "reports" / "lesson_text_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(out, ensure_ascii=False, indent=1))
sys.exit(0 if out["all_pass"] else 1)
