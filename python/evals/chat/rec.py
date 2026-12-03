"""Record grades read by hand: python rec.py <file> 'ID=G ID=G ...' ['ID:note' ...]"""
import json, sys
from pathlib import Path
p = Path(__file__).parent / "data" / sys.argv[1]
g = json.load(open(p)) if p.exists() else {"_notes": {}}
for tok in sys.argv[2].split():
    k, v = tok.split("=")
    g[k] = v
for n in sys.argv[3:]:
    k, v = n.split(":", 1)
    g["_notes"][k] = v
json.dump(g, open(p, "w"), indent=1, sort_keys=True)
print(len([k for k in g if not k.startswith("_")]), "graded in", p.name)
