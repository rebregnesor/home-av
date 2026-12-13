# spotipi adapter board (rev A)

A board that sits on the Raspberry Pi 1 B+ GPIO header and carries the ESP32 DevKitC (38-pin) and a MAX3232 for the Marantz RS-232 link. It replaces the separate ESP32 power supply and the GPIO cable.


| Path | Content |
|---|---|
| `kicad/` | KiCad project (opens in KiCad 7, 8, 9) |
| `fab/spotipi-adapter-gerbers.zip` | Gerbers + drill files, ready to upload to JLCPCB / PCBWay / Aisler |
| `docs/` | Schematic and top/bottom layer PDFs |
| `mechanical/spotipi-adapter.step` | Board outline + holes for the housing CAD |
| `bom.csv` | Parts list, marked by what is probably in stock |
| `generator/` | Python scripts that generate schematic + PCB from `design.py`, route with Freerouting and run DRC |

## Circuit

- **Power:** Pi 5 V (header pins 2/4) → **JP1** → **D1 (Schottky)** → ESP32 `5V` pin.
  - On the AZ-Delivery board, VUSB is tied directly to the 5V pin. D1 stops the ESP's USB from back-feeding the Pi, so JP1 can stay closed even while flashing over USB.
  - Open JP1 to run the ESP from its own USB only.
- **Spotify signal:** Pi GPIO17 (pin 11) → 1 kΩ → ESP **GPIO14**.
- **RS-232:** ESP **GPIO17 (TX)** / **GPIO16 (RX)** (UART2) → MAX3232, powered from the ESP's 3V3 pin → **J3**.
- **I2C:** ESP **GPIO21 (SDA)** / **GPIO22 (SCL)** → **J4** (GND, 3V3, SDA, SCL), for the SHT35 on a short cable outside the housing. Only fit the pull-ups R2/R3 if the sensor board has none.
- **Not connected:** the Pi's 3V3 pins, so the two regulators never run in parallel.

### RS-232 cable (J3 → Marantz DB-9, male connector on the cable)

| J3 pin | Signal | DB-9 pin |
|---|---|---|
| 1 | TX (from MAX3232 T1OUT) | 3 (Marantz RxD) |
| 2 | RX (to MAX3232 R1IN) | 2 (Marantz TxD) |
| 3 | GND | 5 |

## Before soldering

1. **Check the ESP32 pinout** against your board's silkscreen. The footprint assumes the standard DevKitC V4 order, counted from the antenna end:
   - left row (3V3 … 5V) lies toward the connector edge
   - right row (GND, IO23, IO22, TX, RX, IO21, GND, IO19, IO18, IO5, IO17, IO16 …) lies toward the Pi header
2. **Check the MAX3232 marking:** MAX3232, ICL3232, SP3232 and ST3232 all work. A plain MAX232 does not work at 3.3 V.
3. **Order of assembly:**
   - SMD first: U2, then C1–C5.
   - Then the THT parts and C6.
   - Then the ESP sockets and JST headers on top.
   - Last, the 2×20 socket **on the bottom side**: insert it from below and solder from the top.
4. **Before plugging in the ESP:** power the board on the Pi and measure 5 V at the ESP 5V socket pin (≈4.7 V after D1).

## Mechanics (for the housing)

- Board 65 × 56.5 mm, the Raspberry Pi HAT outline. M2.5 holes at (3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5) mm, aligned with the Pi's holes, with the left edges flush.
- **ESP32 antenna:**
  - It overhangs the left edge (SD-card side) by about 5 mm, so leave free space in the housing there.
  - Avoid metal and avoid running cables past the antenna.
  - The board's GND pour has a strip kept free of copper under the overhang.
- **ESP USB port:** about 49 mm from the left edge, centred about 30 mm from the top edge, facing right. Normally you update over the air. Add a cut-out if you want USB access.
- **J3/J4:** vertical JST-XH at the bottom edge, the same side as the Pi's HDMI and power. Leave room above them for the plugs.
- **Heights** (estimated, measure your parts):
  - Adapter bottom ≈ 11 mm above the Pi PCB (8.5 mm socket on the Pi's pin spacer).
  - ESP PCB bottom ≈ 11 mm above the adapter.
  - Top of the ESP module ≈ 4 mm above the ESP PCB.
  - C6 ≈ 11 mm tall, or lay it flat.

## Regenerating

```
cd generator && ./run.sh      # needs KiCad 7+, Java, xvfb, Freerouting 1.9 jar in /opt/fr
```

`design.py` is the single source of truth for parts, placement and nets. `check_netlist.py` compares KiCad's exported netlist with it.
