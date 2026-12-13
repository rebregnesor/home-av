"""Generate spotipi-adapter.kicad_sch from design.py (label-style schematic)."""
from __future__ import annotations

import copy
import uuid

from design import ESP_L, ESP_R, PARTS
from sexpr import Q, dump, find, first, parse

LIBDIR = "/usr/share/kicad/symbols/"
PROJECT = "spotipi-adapter"
ROOT_UUID = str(uuid.uuid5(uuid.NAMESPACE_URL, PROJECT))
STUB = 2.54
POWER_SYMBOLS = {"GND": "power:GND", "+3V3": "power:+3V3"}

_lib_cache: dict[str, list] = {}


def uid(*parts: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "/".join((PROJECT,) + parts)))


def esp_symbol() -> list:
    """Custom 38-pin ESP32 DevKitC symbol: L row on the left, R row on the right."""
    h = 19 * 2.54
    pins = []
    for side, names, x, rot in (("L", ESP_L, -15.24, 0), ("R", ESP_R, 15.24, 180)):
        for i, name in enumerate(names, 1):
            y = h / 2 - i * 2.54
            ptype = "power_in" if name in ("3V3", "5V", "GND") else "bidirectional"
            pins.append(["pin", ptype, "line", ["at", x, round(y, 2), rot], ["length", 2.54],
                         ["name", Q(name), ["effects", ["font", ["size", 1.27, 1.27]]]],
                         ["number", Q(f"{side}{i}"), ["effects", ["font", ["size", 1.27, 1.27]]]]])
    prop = lambda k, v, y, hide=False: ["property", Q(k), Q(v), ["at", 0, y, 0],
                                        ["effects", ["font", ["size", 1.27, 1.27]]] + (["hide"] if hide else [])]
    return ["symbol", Q("ESP32_DevKitC_38"), ["in_bom", "yes"], ["on_board", "yes"],
            prop("Reference", "U", h / 2 + 2.54), prop("Value", "ESP32_DevKitC_38", -h / 2 - 2.54),
            prop("Footprint", "", 0, True), prop("Datasheet", "", 0, True),
            ["symbol", Q("ESP32_DevKitC_38_0_1"),
             ["rectangle", ["start", -12.7, h / 2 + 1.27], ["end", 12.7, -h / 2 - 1.27],
              ["stroke", ["width", 0.254], ["type", "default"]], ["fill", ["type", "background"]]],
             ["text", Q("ANTENNA END"), ["at", 0, h / 2 - 1.27, 0], ["effects", ["font", ["size", 1.0, 1.0]]]]],
            ["symbol", Q("ESP32_DevKitC_38_1_1")] + pins]


def lib_symbol(lib_id: str) -> list:
    """Return a flattened (no 'extends') copy of a library symbol, named 'Lib:Name'."""
    lib, name = lib_id.split(":")
    if lib == "spotipi":
        s = esp_symbol()
    else:
        if lib not in _lib_cache:
            _lib_cache[lib] = parse(open(f"{LIBDIR}{lib}.kicad_sym").read())
        syms = {s[1]: s for s in find(_lib_cache[lib], "symbol")}
        s = copy.deepcopy(syms[name])
        while (ext := first(s, "extends")) is not None:
            parent = copy.deepcopy(syms[ext[1]])
            props = find(s, "property")
            keep = [c for c in parent if not (isinstance(c, list) and c[0] == "property")]
            for c in keep:
                if isinstance(c, list) and c[0] == "symbol":
                    c[1] = Q(c[1].replace(ext[1], name, 1))
            s = [c for c in keep if not (isinstance(c, list) and c[0] in ("extends",))]
            s[1] = Q(name)
            idx = next(i for i, c in enumerate(s) if isinstance(c, list) and c[0] == "symbol")
            s[idx:idx] = props
    s[1] = Q(lib_id)
    return s


def lib_pins(sym: list) -> list[tuple[str, float, float, float]]:
    out = []

    def walk(n):
        for c in n:
            if isinstance(c, list):
                if c and c[0] == "pin":
                    at = first(c, "at")
                    out.append((str(first(c, "number")[1]), float(at[1]), float(at[2]), float(at[3])))
                elif c and c[0] == "symbol":
                    walk(c)
    walk(sym)
    return out


def rot_pt(x: float, y: float, rot: float) -> tuple[float, float]:
    """Library coords (y up) -> schematic offset (y down) for a symbol rotated rot° CCW."""
    import math
    a = math.radians(rot)
    rx, ry = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    return round(rx, 3), round(-ry, 3)


OUTWARD = {0: (-1, 0), 180: (1, 0), 90: (0, 1), 270: (0, -1)}   # schematic direction away from body


class Sheet:
    def __init__(self):
        self.items: list = []
        self.libs: dict[str, list] = {}
        self.n = 0

    def _sym(self, lib_id: str) -> list:
        if lib_id not in self.libs:
            self.libs[lib_id] = lib_symbol(lib_id)
        return self.libs[lib_id]

    def place(self, lib_id: str, ref: str, value: str, footprint: str, x: float, y: float,
              rot: float, pin_numbers: list[str], hide_ref: bool = False) -> list:
        sym = self._sym(lib_id)
        sid = uid("sym", ref)
        props = []
        for p in find(sym, "property"):
            k = p[1]
            v = {"Reference": ref, "Value": value, "Footprint": footprint}.get(k, p[2])
            at = first(p, "at")
            dx, dy = rot_pt(float(at[1]), float(at[2]), rot)
            eff = copy.deepcopy(first(p, "effects"))
            if k == "Reference" and hide_ref and "hide" not in eff:
                eff.append("hide")
            props.append(["property", Q(k), Q(v), ["at", round(x + dx, 2), round(y + dy, 2), float(at[3])], eff])
        node = (["symbol", ["lib_id", Q(lib_id)], ["at", x, y, rot], ["unit", 1],
                 ["in_bom", "yes"], ["on_board", "yes"], ["dnp", "no"], ["uuid", Q(sid)]] + props
                + [["pin", Q(n), ["uuid", Q(uid("pin", ref, n))]] for n in pin_numbers]
                + [["instances", ["project", Q(PROJECT), ["path", Q("/" + ROOT_UUID), ["reference", Q(ref)], ["unit", 1]]]]])
        self.items.append(node)
        return node

    def wire(self, x1, y1, x2, y2):
        self.n += 1
        self.items.append(["wire", ["pts", ["xy", x1, y1], ["xy", x2, y2]],
                           ["stroke", ["width", 0], ["type", "default"]], ["uuid", Q(uid("w", str(self.n)))]])

    def label(self, net: str, x, y, d):
        self.n += 1
        ang = {(1, 0): 0, (-1, 0): 180, (0, -1): 90, (0, 1): 270}[d]
        just = "left" if ang in (0, 90) else "right"
        self.items.append(["label", Q(net), ["at", x, y, ang], ["fields_autoplaced"],
                           ["effects", ["font", ["size", 1.27, 1.27]], ["justify", just, "bottom"]],
                           ["uuid", Q(uid("l", str(self.n)))]])

    def noconnect(self, x, y):
        self.n += 1
        self.items.append(["no_connect", ["at", x, y], ["uuid", Q(uid("nc", str(self.n)))]])

    def power(self, net: str, x, y, d):
        self.n += 1
        lib_id = POWER_SYMBOLS[net]
        # GND symbol body points down at rot 0, +3V3 points up at rot 0
        base = (0, 1) if net == "GND" else (0, -1)
        rot = next(r for r in (0, 90, 180, 270) if _rot_dir(base, r) == d)
        ref = f"#PWR{self.n:03d}"
        self.place(lib_id, ref, net, "", x, y, rot, ["1"], hide_ref=True)


def _rot_dir(d, rot):
    x, y = d
    for _ in range(int(rot // 90)):
        x, y = y, -x          # 90° CCW on screen (y down)
    return (x, y)


def build() -> str:
    sh = Sheet()
    for part in PARTS:
        x, y, rot = part.sch
        sym = sh._sym(part.symbol)
        pins = lib_pins(sym)
        sh.place(part.symbol, part.ref, part.value, part.footprint, x, y, rot,
                 sorted({p[0] for p in pins}, key=lambda s: (len(s), s)))
        done = set()
        hpow = 0
        for num, px, py, prot in pins:
            dx, dy = rot_pt(px, py, rot)
            ax, ay = round(x + dx, 2), round(y + dy, 2)
            if (ax, ay) in done:
                continue                      # stacked pins share one stub
            done.add((ax, ay))
            d = OUTWARD[int((prot + rot) % 360)]
            net = part.pins.get(num, "")
            if not net:
                sh.noconnect(ax, ay)
                continue
            stub = STUB
            if net in POWER_SYMBOLS and d[1] == 0:
                stub = STUB + 5.08 * hpow          # stagger adjacent horizontal power symbols
                hpow += 1
            ex, ey = round(ax + d[0] * stub, 2), round(ay + d[1] * stub, 2)
            sh.wire(ax, ay, ex, ey)
            if net in POWER_SYMBOLS:
                sh.power(net, ex, ey, d)
            else:
                sh.label(net, ex, ey, d)

    title = ["title_block", ["title", Q("spotipi adapter: Pi 1 B+ / ESP32 DevKitC / MAX3232")],
             ["date", Q("2026-12-13")], ["rev", Q("A")],
             ["comment", 1, Q("ESP GPIO17=TX, GPIO16=RX (UART2), GPIO14=Spotify-playing input, GPIO21/22=I2C")],
             ["comment", 2, Q("JP1 closed + D1: Pi powers ESP; ESP USB cannot back-feed the Pi")]]
    notes = [
        "RS-232 cable J3 -> Marantz DB-9: J3.1 TX -> pin 3 (RxD), J3.2 RX <- pin 2 (TxD), J3.3 GND -> pin 5",
        "Pi 3V3 (pins 1/17) intentionally NOT connected: ESP has its own regulator",
        "R2/R3 I2C pull-ups: fit only if the sensor breakout has none",
        "VERIFY ESP32 pinout against your board's silkscreen before soldering",
    ]
    for i, t in enumerate(notes):
        sh.items.append(["text", Q(t), ["at", 25.4, 30.48 + i * 3.81, 0],
                         ["effects", ["font", ["size", 1.5, 1.5]], ["justify", "left", "bottom"]],
                         ["uuid", Q(uid("note", str(i)))]])
    doc = (["kicad_sch", ["version", 20230121], ["generator", "eeschema"], ["uuid", Q(ROOT_UUID)],
            ["paper", Q("A3")], title, ["lib_symbols"] + list(sh.libs.values())]
           + sh.items + [["sheet_instances", ["path", Q("/"), ["page", Q("1")]]]])
    return dump(doc) + "\n"


if __name__ == "__main__":
    import os
    os.makedirs("out", exist_ok=True)
    open(f"out/{PROJECT}.kicad_sch", "w").write(build())
    print("written")
