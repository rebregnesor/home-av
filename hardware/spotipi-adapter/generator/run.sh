#!/usr/bin/env bash
# Full pipeline: schematic -> placed PCB -> Freerouting -> import, pour, DRC
set -euo pipefail
cd "$(dirname "$0")"
python3 gen_sch.py
python3 gen_pcb.py place
python3 dsn_rules.py out/spotipi-adapter.dsn
(cd out && timeout 300 xvfb-run -a java -jar /opt/fr/freerouting.jar \
    -de spotipi-adapter.dsn -do spotipi-adapter.ses -mp 30 -dct 0 > freerouting.log 2>&1)
python3 gen_pcb.py finish out/spotipi-adapter.ses
# fabrication + mechanical outputs
cd out && rm -rf fab && mkdir -p fab
kicad-cli pcb export gerbers -l F.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,F.Paste,Edge.Cuts -o fab/ spotipi-adapter.kicad_pcb >/dev/null
kicad-cli pcb export drill --format excellon --excellon-separate-th -o fab/ spotipi-adapter.kicad_pcb >/dev/null
kicad-cli pcb export step --subst-models -f -o spotipi-adapter.step spotipi-adapter.kicad_pcb >/dev/null 2>&1 || true
kicad-cli pcb export pdf -l F.Cu,F.SilkS,F.Mask,Edge.Cuts -o spotipi-adapter-top.pdf spotipi-adapter.kicad_pcb >/dev/null
kicad-cli pcb export pdf -l B.Cu,B.SilkS,B.Mask,Edge.Cuts --mirror -o spotipi-adapter-bottom.pdf spotipi-adapter.kicad_pcb >/dev/null
rm -f spotipi-adapter-gerbers.zip && (cd fab && zip -q ../spotipi-adapter-gerbers.zip *)
