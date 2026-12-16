"""Explicit review of stroke ownership in R52. Remove butterfly marks for analysis."""
from moon_hand_trace import OUT, ROOT, BOX, REF, ES, hits, render, Image, np, json

SHADOW='s0403 s1388 s1509 s1629 s1720 s1727 s3205 s2934 R30_0502 R30_0649'.split()
WINGS=('s0404 s0405 s0406 s0407 s0801 s0802 s0803 s0804 s0805 s1038 s1039 s1040 s1041 '
       's1872 s2204 s2304 s2316 s2370 s2376 s2380 s2554 s2581 s2676 s2792 '
       'R30_0275 R30_0474 R30_0501 R34_0123 R34_0124 R48_0014 R49_0037 R49_0038').split()
removed=set(SHADOW+WINGS)
if __name__=='__main__':
    assert removed<={e['id'] for e in ES}
    base=render([e for e in ES if e['id'] not in removed])
    base.save(OUT/'native.png')
