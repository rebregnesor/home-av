# home-av

Living-room audio setup: a Marantz SR5011 controlled from Home Assistant over RS-232, plus a Raspberry Pi 1 B+ ("spotipi") as Spotify Connect receiver over HDMI.

```
Spotify app ──WiFi──> spotipi (Pi 1 B+, go-librespot) ──HDMI──> Marantz "Game" input ──HDMI ARC──> Samsung TV
                         │ GPIO17 (pin 11) "playing"                ▲
                         ▼                                          │ RS-232 (9600 8N1)
                      ESP32 "marantz-bridge" (ESPHome) ─────────────┘
                         │ WiFi / native API
                         ▼
                      Home Assistant (Proxmox VM, HAOS)
```

## Repository layout

| Path | What |
|---|---|
| `spotipi/install.sh` | Rebuilds the Pi from a fresh SD card (packages, go-librespot build, then `deploy.sh`) |
| `spotipi/deploy.sh` | Puts every repo file in place, restarts what changed; safe to re-run |
| `spotipi/update.sh` | Everyday update: `git pull` + `deploy.sh` |
| `spotipi/squeezelite/` | squeezelite config (Music Assistant player) |
| `spotipi/spotify_gpio.py` | Detects playback (any player, via ALSA); drives GPIO17 and wakes/switches the receiver via HDMI-CEC |
| `spotipi/go-librespot/config.yml` | go-librespot config (no credentials) |
| `spotipi/systemd/` | `go-librespot`, `spotify-gpio`, `cec-playback` services |
| `spotipi/udev/99-cec.rules` | Makes `/dev/cec0` visible to systemd and starts `cec-playback` |
| `spotipi/tools/wifitest.sh` | Packet loss vs. packet size: the quickest radio-link check |
| `spotipi/tools/wifi-watchdog.sh` | Optional escalating WiFi recovery (installed, not enabled) |
| `docs/spotipi-wifi-debugging.md` | Write-up: dropouts, stutters, undervoltage and what fixed them |
| `spotipi/boot/config-spotipi.txt` | Lines appended to `/boot/firmware/config.txt` |
| `esphome/` | ESP32 RS-232 bridge config + protocol codec |
| `homeassistant/` | Marantz dashboard, overview dashboard, scripts |
| `hardware/spotipi-adapter/` | Adapter PCB: Pi GPIO + ESP32 DevKitC + MAX3232 (KiCad, Gerbers, BOM) |

## Hardware

**spotipi**
- Raspberry Pi 1 Model B+ (ARMv6), Raspberry Pi OS Lite 32-bit, overclocked to 900 MHz
- WiFi: dual-band USB adapter with external antenna, **RTL8812BU** (in-kernel `rtw88_8822bu`, needs `firmware-realtek`), on **5 GHz**
- Power: **5.1 V supply with a thick, short cable**. A 5.0 V phone charger on a thin 1.5 m micro-USB cable caused undervoltage dips
- HDMI → Marantz **Game** input (audio via HDMI, `hdmi:CARD=vc4hdmi,DEV=0`)
- Pi **GPIO17 / pin 11** → ESP32 **GPIO14**, plus a common GND (pin 6)

**marantz-bridge**
- ESP32 (WROOM-32E) + RS-232 transceiver → Marantz RS-232 (DB-9: pin 2 TxD, 3 RxD, 5 GND)
- UART TX GPIO17 / RX GPIO16 (check against the live config), SHT35 on I2C GPIO21 (SDA) / GPIO22 (SCL), address 0x44

## Rebuilding the spotipi

1. Flash **Raspberry Pi OS Lite (32-bit)** with Raspberry Pi Imager: hostname `spotipi`, user `philipp`, WiFi, SSH key.
   First boot on a Pi 1 takes several minutes (cloud-init) — wait before SSHing in.
2. On the Pi:
   ```
   sudo apt install -y git
   git clone https://github.com/rebregnesor/home-av.git ~/home-av
   sudo ~/home-av/spotipi/install.sh
   sudo reboot
   ```
   The go-librespot build takes roughly an hour on the Pi 1.
3. Open Spotify on the phone, pick **Wohnzimmer** (zeroconf pairing, credentials persist on the Pi).
4. Check:
   ```
   systemctl status go-librespot spotify-gpio cec-playback
   cec-ctl -d /dev/cec0          # expect Logical Address 4 (Playback Device 1)
   vcgencmd get_throttled         # expect throttled=0x0
   ~/wifitest.sh                  # expect 0% loss at all packet sizes
   ```
5. Power-cycle TV and Marantz once and confirm the TV still offers the receiver as audio output.

A full SD image backup (`dd` / `rpi-clone`) is the fastest way back; this repo is how to rebuild without one.

## Updating the spotipi

Change files **only in the repo**, never the deployed copies. Then on the Pi:

```
~/home-av/spotipi/update.sh
```

It pulls, re-renders the systemd units (user/home/repo paths are filled in), symlinks the scripts, restarts only what changed and prints the service status. Services you've switched off (go-librespot, squeezelite, wifi-watchdog) stay off. Your `~/.config/go-librespot/config.yml` is never overwritten; differences are shown.

## Rebuilding the ESP32 bridge

1. Copy `esphome/marantz-bridge.yaml` and `esphome/marantz_protocol.h` to `/config/esphome/` in Home Assistant.
2. Add the keys from `esphome/secrets.yaml.example` to the ESPHome `secrets.yaml` (never commit that file).
3. Install via USB the first time, OTA afterwards. Adopt the device in Home Assistant.

## Lessons learned (don't repeat these)

**WiFi dropouts and stutters on the spotipi.** The full story with logs and measurements is in [docs/spotipi-wifi-debugging.md](docs/spotipi-wifi-debugging.md). In short:
- A tiny 2.4 GHz stick plugged straight into the Pi, next to HDMI and the AV receiver, suffers from **local interference**. Signal strength looks fine (−50 dBm), but full-size frames get lost, so every TLS handshake fails while `ping` works. Test with packet loss vs. size (`wifitest.sh`), not with `ping` alone.
- The Edimax EW-7811Un's `rtl8192cu` driver hangs after AP changes (scan finds 0 networks; a module reload fixes it). The Pi kernel's `rtl8xxxu` doesn't include its ID (compiled as "untested").
- NetworkManager gives up after 4 failures by default. Set `connection.autoconnect-retries 0`.
- `get_throttled` = `0x50005` with 4.8 V on the multimeter is still undervoltage: transmit bursts cause short dips. It's the cable's resistance, not the charger's rating.
- **Never** use `CPUSchedulingPolicy=rr` on a single-core Pi. It starves the kernel's network processing. `Nice=-10` is enough.
- Two phones on one Spotify account steal the session from each other ("playback was transferred to …").

**HDMI-CEC / ARC broke when the Pi was running.** With the Pi powered and booted, the Samsung lost the Marantz as audio output and TV volume keys stopped reaching the receiver. Unpowered or halted Pi: fine. Booting the Pi while TV + Marantz were already on: fine. Only TV/AVR start-up with a running Pi failed.
Cause (most likely): with KMS the kernel owns the CEC block. With no logical address claimed, the Pi still acknowledged CEC polls, so the Marantz couldn't claim address 5 (Audio System) during start-up.
Fix: claim a proper address — `cec-ctl --playback` (address 4) at boot via `cec-playback.service`.
- `hdmi_ignore_cec` / `hdmi_ignore_cec_init` in config.txt do nothing under KMS.
- `/dev/cec0` is not tagged for systemd by default, so `dev-cec0.device` times out unless the udev rule is installed.

**go-librespot:** the prebuilt `linux_armv6` release segfaults on the Pi 1 (its C libraries are built for ARMv7). Build natively with the official Go `linux-armv6l` toolchain; needs `libflac-dev` and `libmpg123-dev`.

**lgpio under systemd** fails with "Can't set permissions … .lgd-nfy" unless the working directory is writable → `WorkingDirectory=` plus `Environment=LG_WD=/tmp`.

**config.txt:** no spaces around `=`. `core_freq=250` on the Pi 1, not 450. Don't set `hdmi_force_hotplug`.

**Marantz RS-232:**
- Tone control is locked while Dynamic EQ is on, and Dynamic EQ needs a valid Audyssey calibration (the AVR shows "run audyssey").
- `CV?` only reports channels that are active in the current sound mode, and there's no `CVSW` without a configured subwoofer.

**ESPHome:** don't name a script `send` — it collides with lwip's `send()`.
