"""Sweep the edge-aware pruning budget after the upstream refit."""
import json
from moon_prune import OUT,solve
if __name__=='__main__':
    solve(json.loads((OUT/'refit.json').read_text()),[('Moon_R26',3300,True),('Moon_R27',4100,True)])
