"""Same edge-aware pruning rule with and without early changes."""
import json
from moon_prune import OUT,solve
if __name__=='__main__':
    solve(json.loads((OUT/'refit.json').read_text()),[('Moon_R25',2350,True)])
    solve({'operations':[]},[('Moon_R25_light',2350,True)])
