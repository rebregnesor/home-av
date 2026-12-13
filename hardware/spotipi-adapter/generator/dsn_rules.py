"""Rewrite the DSN net classes: signals 0.3 mm, power 0.6 mm, 0.25 mm clearance."""
import re, sys
from design import POWER_NETS, nets
p = sys.argv[1]; s = open(p).read()
via = re.search(r'\(via "(Via[^"]+)"', s).group(1)
s = re.sub(r"\n\s*\(class .*?\n    \)(?=\n)", "", s, flags=re.S)
sig = sorted(n for n in nets() if n not in POWER_NETS)
def cls(name, members, w):
    return (f'    (class {name} "" {" ".join(members)}\n      (circuit\n        (use_via {via})\n      )\n'
            f'      (rule\n        (width {w})\n        (clearance 250)\n      )\n    )\n')
s = s.replace("  )\n  (wiring", cls("kicad_default", sig, 300) + cls("power", sorted(POWER_NETS), 600) + "  )\n  (wiring", 1)
s = s.replace("(width 200)\n      (clearance 200.1)", "(width 300)\n      (clearance 250)")
open(p, "w").write(s)
