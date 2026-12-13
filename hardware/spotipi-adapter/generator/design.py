"""Single source of truth for the spotipi adapter board.

Pi 1 B+ GPIO header  <->  adapter (MAX3232, jumper, connectors)  <->  ESP32 DevKitC 38-pin.
Schematic and PCB generators both read this file.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Side(Enum):
    TOP = "top"
    BOTTOM = "bottom"


@dataclass(frozen=True)
class Placement:
    x: float            # mm, board origin = top-left corner, y down
    y: float
    rot: float = 0.0    # degrees
    side: Side = Side.TOP


@dataclass
class Part:
    ref: str
    symbol: str          # "Lib:Name"
    value: str
    footprint: str       # "Lib:Name"
    pins: dict[str, str]  # pin number -> net name ("" = no connect)
    place: Placement
    sch: tuple[float, float, float] = (0, 0, 0)  # schematic x, y, rot
    fields: dict[str, str] = field(default_factory=dict)


# --- board geometry ---------------------------------------------------------------
BOARD_W, BOARD_H, CORNER_R = 65.0, 56.5, 3.0          # Raspberry Pi HAT outline
MOUNT_HOLES = [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]
PI_PIN1 = (8.37, 4.77)        # odd row 4.77 mm, even row (5V edge) 2.23 mm from top edge
ESP_ORIGIN = (2.0, 17.0)      # pad R1 (GND next to antenna); R row y=17, L row y=42.4
ESP_ROW_PITCH = 25.4

# --- ESP32 DevKitC V4 (38 pin) pinout, counted from the antenna end ----------------
ESP_L = ["3V3", "EN", "VP/IO36", "VN/IO39", "IO34", "IO35", "IO32", "IO33", "IO25", "IO26",
         "IO27", "IO14", "IO12", "GND", "IO13", "SD2/IO9", "SD3/IO10", "CMD/IO11", "5V"]
ESP_R = ["GND", "IO23", "IO22", "TX0/IO1", "RX0/IO3", "IO21", "GND", "IO19", "IO18", "IO5",
         "IO17", "IO16", "IO4", "IO0", "IO2", "IO15", "SD1/IO8", "SD0/IO7", "CLK/IO6"]

ESP_NETS = {"3V3": "+3V3", "GND": "GND", "5V": "+5V_ESP", "IO14": "SPOTIFY_ESP",
            "IO17": "UART_TX", "IO16": "UART_RX", "IO21": "I2C_SDA", "IO22": "I2C_SCL"}


def _esp_pins() -> dict[str, str]:
    pins = {}
    for row, names in (("L", ESP_L), ("R", ESP_R)):
        for i, name in enumerate(names, 1):
            pins[f"{row}{i}"] = ESP_NETS.get(name, "")
    return pins


PI_GND = (6, 9, 14, 20, 25, 30, 34, 39)
PI_PINS = {str(n): "" for n in range(1, 41)}
PI_PINS.update({"2": "+5V_PI", "4": "+5V_PI", "11": "SPOTIFY_PI"})
PI_PINS.update({str(n): "GND" for n in PI_GND})

FP = {
    "R": "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal",
    "C": "Capacitor_SMD:C_0805_2012Metric_Pad1.18x1.45mm_HandSolder",
    "CP": "Capacitor_THT:CP_Radial_D5.0mm_P2.00mm",
}

PARTS: list[Part] = [
    Part("J1", "Connector:Raspberry_Pi_2_3", "Pi GPIO (2x20 socket, bottom)",
         "Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical", PI_PINS,
         Placement(*PI_PIN1, side=Side.BOTTOM), sch=(76.2, 127.0, 0)),
    Part("U1", "spotipi:ESP32_DevKitC_38", "ESP32 DevKitC 38p (2x 1x19 sockets)",
         "spotipi:ESP32_DevKitC_38_Socket", _esp_pins(),
         Placement(*ESP_ORIGIN), sch=(190.5, 127.0, 0)),
    Part("U2", "Interface_UART:MAX3232", "MAX3232 (SOIC-16)",
         "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
         {"1": "C1P", "2": "VP", "3": "C1N", "4": "C2P", "5": "C2N", "6": "VN",
          "7": "", "8": "", "9": "", "10": "GND", "11": "UART_TX", "12": "UART_RX",
          "13": "RS232_RX", "14": "RS232_TX", "15": "GND", "16": "+3V3"},
         Placement(56.0, 17.5, 180), sch=(304.8, 124.46, 0)),
    Part("C1", "Device:C", "100n", FP["C"], {"1": "C1P", "2": "C1N"},
         Placement(61.6, 20.2, 90), sch=(353.06, 76.2, 0)),
    Part("C2", "Device:C", "100n", FP["C"], {"1": "C2P", "2": "C2N"},
         Placement(61.6, 15.6, 90), sch=(368.3, 76.2, 0)),
    Part("C3", "Device:C", "100n", FP["C"], {"1": "VP", "2": "GND"},
         Placement(61.6, 24.8, 270), sch=(383.54, 76.2, 0)),
    Part("C4", "Device:C", "100n", FP["C"], {"1": "GND", "2": "VN"},
         Placement(61.6, 11.0, 270), sch=(398.78, 76.2, 0)),
    Part("C5", "Device:C", "100n", FP["C"], {"1": "+3V3", "2": "GND"},
         Placement(54.5, 25.0), sch=(353.06, 177.8, 0)),
    Part("C6", "Device:C_Polarized", "100u 10V", FP["CP"], {"1": "+5V_ESP", "2": "GND"},
         Placement(53.0, 46.5), sch=(368.3, 177.8, 0)),
    Part("JP1", "Jumper:Jumper_2_Open", "5V Pi->ESP",
         "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
         {"1": "+5V_PI", "2": "5V_JMP"}, Placement(8.5, 9.5, 90), sch=(127.0, 205.74, 0)),
    Part("D1", "Diode:1N5819", "1N5819", "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
         {"1": "+5V_ESP", "2": "5V_JMP"}, Placement(26.16, 9.5, 180), sch=(170.18, 205.74, 0)),
    Part("R1", "Device:R", "1k", FP["R"], {"1": "SPOTIFY_PI", "2": "SPOTIFY_ESP"},
         Placement(29.0, 9.5), sch=(127.0, 236.22, 0)),
    Part("R2", "Device:R", "4k7", FP["R"], {"1": "+3V3", "2": "I2C_SDA"},
         Placement(8.0, 45.8), sch=(353.06, 218.44, 0)),
    Part("R3", "Device:R", "4k7", FP["R"], {"1": "+3V3", "2": "I2C_SCL"},
         Placement(8.0, 49.0), sch=(368.3, 218.44, 0)),
    Part("J3", "Connector_Generic:Conn_01x03", "RS-232 to Marantz (JST-XH)",
         "Connector_JST:JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical",
         {"1": "RS232_TX", "2": "RS232_RX", "3": "GND"}, Placement(42.0, 51.0),
         sch=(304.8, 177.8, 0)),
    Part("J4", "Connector_Generic:Conn_01x04", "I2C sensor (JST-XH)",
         "Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical",
         {"1": "GND", "2": "+3V3", "3": "I2C_SDA", "4": "I2C_SCL"}, Placement(24.0, 51.0),
         sch=(304.8, 218.44, 0)),
] + [
    Part(f"H{i}", "Mechanical:MountingHole", "M2.5", "MountingHole:MountingHole_2.7mm_M2.5",
         {}, Placement(x, y), sch=(38.1 + 12.7 * i, 254.0, 0))
    for i, (x, y) in enumerate(MOUNT_HOLES, 1)
]

POWER_NETS = {"GND", "+3V3", "+5V_PI", "+5V_ESP", "5V_JMP"}


def nets() -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {}
    for p in PARTS:
        for pin, net in p.pins.items():
            if net:
                out.setdefault(net, []).append((p.ref, pin))
    return out


if __name__ == "__main__":
    for n, conns in sorted(nets().items()):
        print(f"{n:12s} {' '.join(f'{r}.{p}' for r, p in conns)}")
