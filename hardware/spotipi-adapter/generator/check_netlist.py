"""Compare a KiCad-exported XML netlist with design.nets()."""
import sys
import xml.etree.ElementTree as ET

from design import nets

root = ET.parse(sys.argv[1]).getroot()
got = {}
for net in root.iter("net"):
    conns = {(n.get("ref"), n.get("pin")) for n in net.iter("node") if not n.get("ref").startswith("#")}
    if not net.get("name").startswith("unconnected") and conns:
        got[net.get("name").lstrip("/")] = conns
want = {k: set(v) for k, v in nets().items()}
ok = True
for name, conns in want.items():
    match = [g for g, c in got.items() if c == conns]
    if not match:
        ok = False
        near = max(got.items(), key=lambda kv: len(kv[1] & conns), default=("?", set()))
        print(f"MISMATCH {name}: want {sorted(conns)}\n         got {near[0]} {sorted(near[1])}")
extra = [g for g, c in got.items() if c not in want.values()]
for g in extra:
    ok = False
    print("EXTRA", g, sorted(got[g]))
print("NETLIST OK" if ok else "NETLIST DIFFERS")
