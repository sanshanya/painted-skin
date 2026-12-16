"""Standalone cross-section viewer, source crops and measured curves only."""
import base64,io,json
from moon_skin_probe import Image,ROOT,OUT
def crop(path):
    buf=io.BytesIO()
    Image.open(ROOT/path).convert('RGB').crop((817,1970,990,2170)).save(buf,'PNG')
    return base64.b64encode(buf.getvalue()).decode()
data=json.loads((OUT/'section.json').read_text())['results']
html=(ROOT/'scripts/moon_skin.html').read_text().replace('@REF@',crop('reference/source.jpg')).replace('@ART@',crop('runs/Moon_R66/final.png'))
(OUT/'index.html').write_text(html.replace('@RESULTS@',json.dumps(data,ensure_ascii=False)))
