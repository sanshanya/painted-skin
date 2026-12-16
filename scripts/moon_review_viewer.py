"""Bundle unaltered files for an offline wipe comparison."""
from pathlib import Path
import base64
import json

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'reports/moon_review'
files = {'new': 'runs/Moon_R49/final.png', 'ref': 'reference/source.jpg', 'old': 'runs/Moon_R45/final.png'}
data = {}
for key, name in files.items():
    mime = 'jpeg' if name.endswith('.jpg') else 'png'
    data[key] = f'data:image/{mime};base64,'+base64.b64encode((ROOT/name).read_bytes()).decode('ascii')
html = Path(__file__).with_suffix('.html').read_text()
(OUT/'验收.html').write_text(html.replace('IMAGES', json.dumps(data)))
