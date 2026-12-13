"""Build spotipi-adapter.kicad_pcb (placement, outline, labels) from design.py.

Stage 1 (this script, `place`): board without tracks -> DSN for Freerouting.
Stage 2 (`finish`): import Freerouting .ses, pour GND, DRC, fabrication outputs.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys

import pcbnew

from design import (BOARD_H, BOARD_W, CORNER_R, ESP_L, ESP_R, ESP_ORIGIN, ESP_ROW_PITCH,
                    PARTS, POWER_NETS, Side, nets)
from gen_sch import ROOT_UUID, uid

OUT = os.path.abspath("out")
NAME = "spotipi-adapter"
PCB = f"{OUT}/{NAME}.kicad_pcb"
FPLIB = f"{OUT}/spotipi.pretty"
KILIB = "/usr/share/kicad/footprints"
OX, OY = 100.0, 50.0           # board origin inside the KiCad page


def mm(v: float) -> int:
    return pcbnew.FromMM(v)


def pt(x: float, y: float) -> pcbnew.VECTOR2I:
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


# --- custom ESP32 DevKitC socket footprint -------------------------------------------
def esp_footprint(board: pcbnew.BOARD) -> pcbnew.FOOTPRINT:
    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID("spotipi", "ESP32_DevKitC_38_Socket"))
    fp.SetDescription("Two 1x19 female headers, 25.4 mm row pitch, for ESP32 DevKitC (38 pin). "
                      "Origin = R1 (GND next to antenna). L row = 3V3..5V.")
    for row, names, y in (("R", ESP_R, 0.0), ("L", ESP_L, ESP_ROW_PITCH)):
        for i, _ in enumerate(names, 1):
            pad = pcbnew.PAD(fp)
            pad.SetNumber(f"{row}{i}")
            pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
            pad.SetShape(pcbnew.PAD_SHAPE_RECT if i == 1 else pcbnew.PAD_SHAPE_OVAL)
            pad.SetSize(pcbnew.VECTOR2I(mm(1.7), mm(1.7)))
            pad.SetDrillSize(pcbnew.VECTOR2I(mm(1.0), mm(1.0)))
            pad.SetLayerSet(pcbnew.PAD.PTHMask())
            pad.SetPos0(pcbnew.VECTOR2I(mm((i - 1) * 2.54), mm(y)))
            pad.SetPosition(pcbnew.VECTOR2I(mm((i - 1) * 2.54), mm(y)))
            fp.Add(pad)

    def rect(layer, x0, y0, x1, y1, w=0.12):
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            s = pcbnew.FP_SHAPE(fp, pcbnew.SHAPE_T_SEGMENT)
            s.SetLayer(layer)
            s.SetStart0(pcbnew.VECTOR2I(mm(a[0]), mm(a[1])))
            s.SetEnd0(pcbnew.VECTOR2I(mm(b[0]), mm(b[1])))
            s.SetWidth(mm(w))
            fp.Add(s)

    # DevKitC outline: 54.4 x 27.9 mm, antenna end ~7 mm before pin 1
    rect(pcbnew.F_Fab, -7.0, -1.25, 47.4, 26.65, 0.1)
    rect(pcbnew.F_Fab, -7.0, 2.5, -1.0, 22.9, 0.1)            # antenna area of the module
    rect(pcbnew.F_CrtYd, -7.25, -1.5, 47.65, 26.9, 0.05)
    rect(pcbnew.F_SilkS, -1.0, -1.25, 47.4, 26.65)             # silk only on-board part
    fp.Reference().SetPos0(pcbnew.VECTOR2I(mm(22.0), mm(5.0)))
    fp.Value().SetPos0(pcbnew.VECTOR2I(mm(22.0), mm(20.0)))
    fp.Value().SetLayer(pcbnew.F_Fab)
    os.makedirs(FPLIB, exist_ok=True)
    pcbnew.FootprintSave(FPLIB, fp)
    return pcbnew.FootprintLoad(FPLIB, "ESP32_DevKitC_38_Socket")


def load_fp(board, fpid: str) -> pcbnew.FOOTPRINT:
    lib, name = fpid.split(":")
    if lib == "spotipi":
        return esp_footprint(board)
    return pcbnew.FootprintLoad(f"{KILIB}/{lib}.pretty", name)


def pad_xy(fp, number) -> tuple[float, float]:
    p = next(p for p in fp.Pads() if p.GetNumber() == number).GetPosition()
    return pcbnew.ToMM(p.x) - OX, pcbnew.ToMM(p.y) - OY


def place_pi_header(fp: pcbnew.FOOTPRINT, pin1: tuple[float, float]):
    """Find the orientation on the bottom side that puts odd pins at y=pin1.y (inner row),
    even pins 2.54 mm closer to the board edge, numbering increasing in +x."""
    fp.Flip(fp.GetPosition(), False)
    want = {str(n): (pin1[0] + ((n - 1) // 2) * 2.54, pin1[1] - (0 if n % 2 else 2.54)) for n in range(1, 41)}
    for rot in (0, 90, 180, 270):
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(pt(0, 0))
        dx = pin1[0] - pad_xy(fp, "1")[0]
        dy = pin1[1] - pad_xy(fp, "1")[1]
        fp.SetPosition(pt(dx, dy))
        if all(math.dist(pad_xy(fp, n), xy) < 0.01 for n, xy in want.items()):
            return
    raise RuntimeError("no orientation matches the Pi header")


def add_text(board, text, x, y, size=1.0, layer=pcbnew.F_SilkS, rot=0, just=0):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetPosition(pt(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(size * 0.15))
    t.SetTextAngleDegrees(rot)
    if just:
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT if just < 0 else pcbnew.GR_TEXT_H_ALIGN_RIGHT)
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    board.Add(t)


def outline(board):
    w, h, r = BOARD_W, BOARD_H, CORNER_R
    segs = [((r, 0), (w - r, 0)), ((w, r), (w, h - r)), ((w - r, h), (r, h)), ((0, h - r), (0, r))]
    for a, b in segs:
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pt(*a)); s.SetEnd(pt(*b))
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); board.Add(s)
    for cx, cy, a0 in ((r, r, 180), (w - r, r, 270), (w - r, h - r, 0), (r, h - r, 90)):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
        s.SetCenter(pt(cx, cy))
        s.SetStart(pt(cx + r * math.cos(math.radians(a0)), cy + r * math.sin(math.radians(a0))))
        s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T), True)
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(mm(0.1)); board.Add(s)


def keepout(board, x0, y0, x1, y1, pour_only=False):
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True)
    z.SetDoNotAllowCopperPour(True)
    z.SetDoNotAllowTracks(not pour_only)
    z.SetDoNotAllowVias(not pour_only)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    ls = pcbnew.LSET(); ls.AddLayer(pcbnew.F_Cu); ls.AddLayer(pcbnew.B_Cu)
    z.SetLayerSet(ls)
    poly = z.Outline(); poly.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        poly.Append(mm(OX + x), mm(OY + y))
    board.Add(z)


def write_project():
    pro = {
        "board": {"design_settings": {"rules": {"min_clearance": 0.2, "min_track_width": 0.2,
                                                "min_via_diameter": 0.6, "min_through_hole_diameter": 0.3,
                                                "min_copper_edge_clearance": 0.3}}},
        "net_settings": {
            "classes": [
                {"name": "Default", "clearance": 0.25, "track_width": 0.3, "via_diameter": 0.8,
                 "via_drill": 0.4, "microvia_diameter": 0.3, "microvia_drill": 0.1,
                 "diff_pair_width": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
                 "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
                 "schematic_color": "rgba(0, 0, 0, 0.000)"},
                {"name": "Power", "clearance": 0.25, "track_width": 0.6, "via_diameter": 1.0,
                 "via_drill": 0.5, "microvia_diameter": 0.3, "microvia_drill": 0.1,
                 "diff_pair_width": 0.2, "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25,
                 "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
                 "schematic_color": "rgba(0, 0, 0, 0.000)"}],
            "meta": {"version": 3},
            "net_colors": None,
            "netclass_assignments": None,
            "netclass_patterns": [{"netclass": "Power", "pattern": n} for n in sorted(POWER_NETS)]},
        "meta": {"filename": f"{NAME}.kicad_pro", "version": 1},
        "pcbnew": {"page_layout_descr_file": ""},
        "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
        "sheets": [[ROOT_UUID, ""]],
        "text_variables": {},
    }
    json.dump(pro, open(f"{OUT}/{NAME}.kicad_pro", "w"), indent=2)
    open(f"{OUT}/fp-lib-table", "w").write(
        '(fp_lib_table\n  (lib (name "spotipi")(type "KiCad")(uri "${KIPRJMOD}/spotipi.pretty")(options "")(descr ""))\n)\n')
    open(f"{OUT}/sym-lib-table", "w").write(
        '(sym_lib_table\n  (lib (name "spotipi")(type "KiCad")(uri "${KIPRJMOD}/spotipi.kicad_sym")(options "")(descr ""))\n)\n')


REF_POS = {"U2": (56.0, 11.4, 0), "J3": (39.0, 53.3, 1), "J4": (21.0, 53.3, 1), "R2": (6.9, 45.8, 1), "R3": (6.9, 49.0, 1)}


def place():
    board = pcbnew.NewBoard(PCB)
    board.GetDesignSettings().SetCopperLayerCount(2)
    netinfo = {}
    for name in sorted(nets()):
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        netinfo[name] = ni

    for part in PARTS:
        fp = load_fp(board, part.footprint)
        fp.SetReference(part.ref)
        fp.SetValue(part.value)
        lib, name = part.footprint.split(":")
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetPath(pcbnew.KIID_PATH(f"/{uid('sym', part.ref)}"))
        board.Add(fp)
        if part.ref == "J1":
            place_pi_header(fp, (part.place.x, part.place.y))
        else:
            fp.SetOrientationDegrees(part.place.rot)
            fp.SetPosition(pt(part.place.x, part.place.y))
            if part.place.side is Side.BOTTOM:
                fp.Flip(fp.GetPosition(), False)
        if part.ref.startswith("H"):
            fp.Reference().SetVisible(False)
        if part.ref in REF_POS:
            x, y, j = REF_POS[part.ref]
            fp.Reference().SetPosition(pt(x, y))
            fp.Reference().SetTextAngleDegrees(0)
            fp.Reference().SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_RIGHT if j else pcbnew.GR_TEXT_H_ALIGN_CENTER)
        for pad in fp.Pads():
            net = part.pins.get(pad.GetNumber(), "")
            if net:
                pad.SetNet(netinfo[net])

    outline(board)
    keepout(board, 0.0, 15.5, 1.2, 43.9)          # board part under the ESP antenna overhang
    # silkscreen
    add_text(board, "spotipi adapter rev A", 33, 20.0, 1.5, layer=pcbnew.B_SilkS)
    add_text(board, "ANT <-", 4.0, 29.7, 1.0, rot=90)
    add_text(board, "USB ->", 45.0, 29.7, 0.9)
    add_text(board, "TX RX GND", 44.5, 47.8, 0.8)
    add_text(board, "to DB9: 3  2  5", 44.5, 46.3, 0.8)
    add_text(board, "GND 3V3 SDA SCL", 27.75, 47.3, 0.8)
    add_text(board, "I2C", 21.0, 51.0, 0.8, just=1)
    add_text(board, "RS232", 39.0, 51.0, 0.8, just=1)
    add_text(board, "5V Pi>ESP", 9.77, 12.8, 0.8)
    add_text(board, "github.com/rebregnesor/home-av", 33, 36.0, 1.0, layer=pcbnew.B_SilkS)
    pcbnew.SaveBoard(PCB, board)
    write_project()
    open(f"{OUT}/{NAME}.kicad_dru", "w").write(
        '(version 1)\n(rule "single spoke ok" (condition "A.Type == \'Pad\'") (constraint min_resolved_spokes 1))\n')
    board = pcbnew.LoadBoard(PCB)
    pcbnew.ExportSpecctraDSN(board, f"{OUT}/{NAME}.dsn")
    print("placed; DSN written")


# --- stage 2 -------------------------------------------------------------------------
def import_ses(board, path):
    text = open(path).read()
    res = re.search(r"\(resolution\s+(\w+)\s+(\d+)\)", text)
    unit, div = res.group(1), float(res.group(2))
    scale = {"um": 1e-3, "mm": 1.0, "mil": 0.0254, "inch": 25.4}[unit] / div   # -> mm
    nets_by_name = board.GetNetsByName()
    tracks = vias = 0
    for m in re.finditer(r'\(net\s+("?)(.*?)\1\s*\n(.*?)(?=\n\s*\(net\s|\Z)', text.split("network_out", 1)[1], re.S):
        name, body = m.group(2), m.group(3)
        net = nets_by_name[name]
        for w in re.finditer(r"\(path\s+(\S+)\s+([\d.]+)\s+([-\d.\s]+)\)", body):
            layer = board.GetLayerID(w.group(1))
            width = float(w.group(2)) * scale
            c = [float(v) * scale for v in w.group(3).split()]
            pts = [(c[i], -c[i + 1]) for i in range(0, len(c), 2)]
            for a, b in zip(pts, pts[1:]):
                t = pcbnew.PCB_TRACK(board)
                t.SetStart(pcbnew.VECTOR2I(mm(a[0]), mm(a[1])))
                t.SetEnd(pcbnew.VECTOR2I(mm(b[0]), mm(b[1])))
                t.SetWidth(mm(width)); t.SetLayer(layer); t.SetNet(net)
                board.Add(t); tracks += 1
        for v in re.finditer(r'\(via\s+"?([^"\s]+)"?\s+([-\d.]+)\s+([-\d.]+)', body):
            pad_d, drill = map(float, re.search(r"_(\d+):(\d+)_um", v.group(1)).groups())
            via = pcbnew.PCB_VIA(board)
            via.SetPosition(pcbnew.VECTOR2I(mm(float(v.group(2)) * scale), mm(-float(v.group(3)) * scale)))
            via.SetWidth(mm(pad_d / 1000)); via.SetDrill(mm(drill / 1000)); via.SetNet(net)
            board.Add(via); vias += 1
    return tracks, vias


def gnd_pour(board):
    gnd = board.GetNetsByName()["GND"]
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer); z.SetNet(gnd)
        z.SetLocalClearance(mm(0.3)); z.SetMinThickness(mm(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.4)); z.SetThermalReliefSpokeWidth(mm(0.5))
        poly = z.Outline(); poly.NewOutline()
        for x, y in ((0, 0), (BOARD_W, 0), (BOARD_W, BOARD_H), (0, BOARD_H)):
            poly.Append(mm(OX + x), mm(OY + y))
        board.Add(z)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def finish(ses):
    board = pcbnew.LoadBoard(PCB)
    t, v = import_ses(board, ses)
    gnd_pour(board)
    pcbnew.SaveBoard(PCB, board)
    board = pcbnew.LoadBoard(PCB)
    assert pcbnew.WriteDRCReport(board, f"{OUT}/drc.rpt", pcbnew.EDA_UNITS_MILLIMETRES, True)
    print(f"imported {t} track segments, {v} vias; DRC report written")


if __name__ == "__main__":
    {"place": lambda: place(), "finish": lambda: finish(sys.argv[2])}[sys.argv[1]]()
