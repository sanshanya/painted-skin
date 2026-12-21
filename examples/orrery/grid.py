"""Test two-area selection over a fixed grid of sea and foreground positions."""

import argparse
import json
from collections import Counter
from pathlib import Path

from painted_skin import project
from painted_skin.analysis import seek


def grid():
    return [
        dict(
            layer="shine",
            polarity="light",
            radius=24,
            target=[x, y],
            guard=[x + (64 if x < 1248 else -64), y],
            ceiling=5,
        )
        for y in range(576, 769, 48)
        for x in range(32, 1249, 64)
    ]


def check(native, browser):
    if len(browser) != len(native) or [r["request"] for r in native] != grid():
        raise ValueError("expected matching reports for the 20 × 5 study")
    checks = [seek.crosscheck(a, b) for a, b in zip(native, browser)]
    return dict(
        positions=len(native),
        versions_per_position=len(native[0]["views"]),
        advice=dict(Counter(r["advice"]["kind"] for r in native)),
        matching_advice=sum(c["same_advice"] for c in checks),
        matching_selection=sum(c["same_selection"] for c in checks),
        max_abs_difference=max(c["max_abs_difference"] for c in checks),
        changed_choice=sum(
            bool(r["selection"]["choices"])
            and r["selection"]["choices"] != r["selection"]["unconstrained"]
            for r in native
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--series", type=Path, help="compute CPU reports in a new folder")
    args = parser.parse_args()
    out = args.folder
    if args.series:
        out.mkdir(parents=True)
        questions = grid()
        project.write_json(out / "queries.json", questions)
        project.write_json(out / "cpu.json", seek.evaluate(args.series, questions))
    else:
        summary = check(
            *(
                json.loads((out / name).read_text(encoding="utf8"))
                for name in ["cpu.json", "web.json"]
            )
        )
        if (out / "summary.json").exists():
            raise FileExistsError(out / "summary.json")
        project.write_json(out / "summary.json", summary)
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
