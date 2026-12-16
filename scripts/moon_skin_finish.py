"""Selected edits, kept separate from the six diagnostic variants."""
from moon_skin_render import choices, OUT, json

def selection():
    # The long stroke at the collar was worse outside the test window.
    # Keep the original correction passes, including the arm's reflected light.
    diag=json.loads((OUT/'calibrated.json').read_text())
    diag[1]['values'].pop('hardness',None)  # unchanged default
    return diag+choices('ADBFAC')

if __name__=='__main__':
    from moon_clarity import save_plan
    save_plan('R67','R66',selection(),'保留皮肤的体积和边缘。先调下巴与双臂铺色硬度，在原图层内局部柔化脸颊和手臂阴影。')
