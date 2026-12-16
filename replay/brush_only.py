"""Render an audited Moon drawing from controls only. No image input."""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.brush_limits import audit, rebuild
from src.engine import Canvas
from PIL import Image


def render(source, destination):
    with source.open() as stream:
        score,_ = audit(map(json.loads,stream), compact=True)
    with Canvas(1727,2428) as canvas:
        for e in score:
            if e['op']=='stroke':
                e['samples']=rebuild(e)
            canvas.apply_event(e)
        Image.fromarray(canvas.composite()).save(destination)


if __name__=='__main__':
    if len(sys.argv)!=3:
        raise SystemExit('usage: brush_only.py controls.jsonl output.png')
    render(Path(sys.argv[1]),Path(sys.argv[2]))
