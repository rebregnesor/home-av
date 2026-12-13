# Debugging an unreliable Raspberry Pi 1 Spotify Connect receiver

Notes from one long debugging session on a Raspberry Pi 1 B+ running go-librespot, with HDMI audio into an AV receiver. The symptoms looked like several unrelated bugs. In the end almost all of them came from **one weak radio link plus a marginal power supply**. Written down so it's quicker next time, for me or anyone with a similar setup.

## Symptoms

- Music stops after minutes or hours. SSH freezes.
- `nmcli` says `disconnected`, the log shows `ssid-not-found` and NetworkManager gives up (`inactive`).
- Sometimes `nmcli` says **connected**, but go-librespot logs `did not receive pong from dealer`, `chunk download stalled`, `TLS handshake timeout`.
- The Spotify app "connects and gets kicked out right away".
- Occasional short audio stutters.

## Setup at the start

| | |
|---|---|
| Board | Raspberry Pi 1 B+, overclocked to 900 MHz, Raspberry Pi OS Lite 32-bit, kernel 6.18 |
| WiFi | Edimax EW-7811Un (RTL8188CUS, `7392:7811`), 2.4 GHz, plugged directly into the Pi |
| Location | Behind the TV, next to the AV receiver and HDMI cables |
| Power | Phone fast charger (5.0 V) on a 1.5 m thin micro-USB cable |

## What the logs said, and what it actually meant

### 1. The driver hangs after the AP changes something

```
rtlwifi: AP off, try to reconnect now
wlan0: Connection to AP ... lost
NetworkManager: state change: activated -> failed (reason 'ssid-not-found')
```

- `iw dev wlan0 scan` found **0 networks** while every other device saw plenty. Reloading the module (`modprobe -r rtl8192cu && modprobe rtl8192cu`) brought it back.
- The FRITZ!Box event log showed the 2.4 GHz band repeatedly switching from 40 to 20 MHz "because of interference", even with a fixed channel. A fixed channel does not stop that. Only a fixed **20 MHz channel width** does.

### 2. NetworkManager simply stops trying

- After a failed activation, NetworkManager gives up after 4 attempts by default.
- In that state `nmcli con up …` worked immediately, so the stick was fine and only NetworkManager had stopped.
- Fix: `connection.autoconnect-retries 0` (unlimited).
- With netplan-backed profiles on a Pi 1, `nmcli con mod` can report `Timeout was reached` while still applying the change. Check with `nmcli -g connection.autoconnect-retries con show <name>` instead of retrying blindly.

### 3. "Connected", but large packets don't get through

The decisive test is **packet loss as a function of packet size** (`spotipi/tools/wifitest.sh`):

```
signal: -51 dBm   200: 20%   600: 20%   1000: 100%   1400: 100%
signal: -54 dBm   200: 0%    600: 0%    1000: 70%    1400: 100%
signal: -49 dBm   200: 0%    600: 0%    1000: 0%     1400: 0%     <- Pi moved by a few cm
```

- Small pings pass, so `ping` and DNS look fine.
- A TLS handshake needs the server certificate in full-size frames, so every HTTPS connection times out. That alone explains the dealer timeouts, the stalled chunks and the "kicked out" behaviour.
- **The signal strength was good** (−49 to −54 dBm). The problem was **local interference right at the stick**, from the HDMI cable, the Pi's own clocks and the receiver electronics. Moving the Pi a few centimetres switched between 100 % and 0 % loss on large frames.
- The losses also varied over time in the same position, so the 2.4 GHz band itself was busy too.

### 4. The "untested" driver detour

- The RTL8188CUS can also be driven by `rtl8xxxu`, but the Raspberry Pi kernel builds it without `CONFIG_RTL8XXXU_UNTESTED`, so the Edimax ID is missing.
- Building the module out of tree works:

  ```
  # in drivers/net/wireless/realtek/rtl8xxxu of the matching rpi-X.Y.y kernel branch
  make -C /lib/modules/$(uname -r)/build M=$PWD CONFIG_RTL8XXXU=m KCFLAGS="-DCONFIG_RTL8XXXU_UNTESTED" modules
  sudo make -C /lib/modules/$(uname -r)/build M=$PWD modules_install && sudo depmod -a
  ```

- Do **not** use `new_id` with an ID from another chip family as a reference: `0bda:8179` is an RTL8188EUS, not the same chip.
- Result: the first comparison looked bad for `rtl8xxxu`, but it was made in a bad position, so it was confounded. A fair A/B test needs the same position and alternating drivers, with no watchdog reloading things in between.
- In the end the driver question didn't matter, because the radio link was the real problem.

### 5. Undervoltage from the cable, not the charger

After switching to a bigger 2×2 stick, `vcgencmd get_throttled` showed `0x50005`. Bit 0 means undervoltage right now; it was mostly `0x50000` (only the "has happened" bits) and only sometimes `0x50005`.

- A multimeter read 4.8 V on GPIO pin 2. That's an average; the short dips during transmit bursts are what trip the 4.63 V detector.
- **The phone fast charger isn't the issue:** without its proprietary handshake it acts as a plain 5.0 V supply with plenty of current.
- **The issue is the copper:** 1.5 m of thin micro-USB cable is 3 m round trip.

  | Gauge | Loop resistance (3 m) | Drop at 1 A |
  |---|---|---|
  | AWG 24 | 0.25 Ω | 0.25 V |
  | AWG 26 | 0.40 Ω | 0.40 V |
  | AWG 28 | 0.64 Ω | 0.64 V |

  Add the contacts and the Pi's input protection, and the measured 0.2 V drop at ~0.6 A means about 0.33 Ω in total. A ~1.1 A peak is then enough to cross 4.63 V.
- Fix: a **5.1 V supply with a thick cable**. Throttling disappeared completely.

### 6. Realtime priority on a single core is a trap

To fight a stutter during track prefetch (about 2 s at 0 % idle in `vmstat`), I set `CPUSchedulingPolicy=rr` for go-librespot.

- Immediately, the SSH console became laggy and go-librespot started missing dealer pongs.
- On a single-core Pi, a realtime process pre-empts **everything** non-realtime, including `ksoftirqd`, which processes incoming network packets.
- `Nice=-10` gives go-librespot about ten times the CPU share of normal processes without starving the kernel. That's the right setting.

### 7. Two phones, one Spotify account

- `playback was transferred to OnePlus …` followed by repeated `accepted zeroconf` from two devices means two phones on the same account fighting over the session. That's not a Pi problem.
- Let only one phone start playback. The other can select the Pi as its output device without starting playback locally.

## What fixed it

| Change | Effect |
|---|---|
| USB WiFi adapter with an **external antenna on 5 GHz** (RTL8812BU, in-kernel `rtw88_8822bu`) | −57 dBm, 0 % loss at all packet sizes, 400+ Mbit/s link |
| **5.1 V power supply with a thick cable** | No more undervoltage |
| `Nice=-10` for go-librespot (not `SCHED_RR`) | No stutters, responsive SSH |
| `autoconnect-retries 0` | NetworkManager never gives up |
| FRITZ!Box: fixed channel, **20 MHz** on 2.4 GHz | Stops the channel-width switching (matters for remaining 2.4 GHz clients) |

After the changes: one hour of playback with no stutter and no disconnect, CPU around 40 %, still overclocked to 900 MHz.

## Checklist for next time

1. Run `vcgencmd get_throttled` first. Anything other than `0x0` or `0x50000` means fix the power before anything else.
2. Run `wifitest.sh`. If large packets fail while small ones pass, it's the radio link: move the stick, use an extension cable or an antenna, or switch to 5 GHz.
3. Run `iw dev wlan0 scan | grep -c SSID` while it's down. If it finds 0, the driver is hung, so try `modprobe -r` / `modprobe`.
4. Run `nmcli dev status`. If it's `disconnected` but the scan works, NetworkManager gave up: check `autoconnect-retries`.
5. Check the go-librespot log only after 1–4 are clean. Most of its errors are consequences, not causes.
6. Change **one thing at a time**, and stop any watchdog while testing drivers.
