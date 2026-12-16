#!/bin/sh
# Rebuild and replay away from the reference, prior images and optimizer.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
r=reports/moon_explore
dest=runs/Moon_R9
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/scripts" "$work/replay" "$work/$r"
cp -R src presets "$work"
cp scripts/paint_moon.py scripts/paint_moon_next.py scripts/moon_*.paint "$work/scripts"
cp "$r/trial3.json" "$r/gesture3.json" "$r/finish3.json" "$r/light3.json" "$r/balance2.json" "$work/$r"
cp replay/replay.py "$work/replay"
cd "$work"
export PYTHONDONTWRITEBYTECODE=1
python3 scripts/paint_moon_next.py 9
cmp "$dest/events.jsonl" "$root/$dest/events.jsonl"
cmp "$dest/final.png" "$root/$dest/final.png"
for seed in 0 1; do
    PYTHONHASHSEED=$seed python3 replay/replay.py --width 1727 --height 2428 --origin 0 0 \
        --events "$dest/events.jsonl" --out "check$seed.png" --report "$r/seed$seed.json"
    cmp "$dest/final.png" "check$seed.png"
done
cp "$r"/seed*.json "$root/$r/"
echo "Rebuild and both cold replays agree."
