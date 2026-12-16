"""Package unmodified original and replay PNG in a portable offline comparison."""
from pathlib import Path
from base64 import b64encode
from hashlib import sha256
import json

root=Path(__file__).resolve().parents[1]
def build():
    ref=(root/'reference/source.jpg').read_bytes()
    art=(root/'runs/Moon_R55/final.png').read_bytes()
    audit=json.loads((root/'reports/moon_brush/R55/audit.json').read_text())
    if not audit['byte_identical'] or sha256(art).hexdigest()!=audit['output_sha256']:
        raise ValueError('R55 differs from the brush-only replay')
    html=Path(__file__).with_suffix('.html').read_text()
    out=root/'reports/moon_hand/R55-full.html'
    out.parent.mkdir(exist_ok=True,parents=True)
    out.write_text(html.replace('@REF@',b64encode(ref).decode()).replace('@ART@',b64encode(art).decode()))
    print(out)
if __name__=='__main__':build()
