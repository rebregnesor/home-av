#!/usr/bin/env python3
"""Signal "the Pi is playing audio" to the AV receiver.

Two outputs, usable together or alone:
  - a GPIO line for the ESP32 Marantz bridge (RS-232 input switching)
  - HDMI-CEC: on playback start, send <System Audio Mode Request> to the audio
    system (LA 5). It wakes the receiver and switches it to the Pi's HDMI input;
    the TV stays off. The Pi's physical address is read fresh every time, so
    moving it to another HDMI input needs no change.

Architecture:
    PlaybackSource  --(PlaybackState)-->  PlaybackMonitor  -->  PlayingIndicator
                                           (polling loop)        (GPIO line, CEC, both)
    Sources:
      AlsaPcmSource          any player (go-librespot, squeezelite, ...): ALSA stream state
      GoLibrespotStatusSource go-librespot only: its HTTP API
"""

from __future__ import annotations

import enum
import glob
import json
import logging
import re
import signal
import subprocess
import time
import urllib.error
import urllib.request
from typing import Protocol

log = logging.getLogger("spotify-gpio")


class PlaybackState(enum.Enum):
    PLAYING = "playing"
    PAUSED = "paused"
    STOPPED = "stopped"
    UNKNOWN = "unknown"  # API unreachable


# ---- ports --------------------------------------------------------------------


class PlaybackSource(Protocol):
    def current_state(self) -> PlaybackState: ...


class PlayingIndicator(Protocol):
    def set_playing(self, playing: bool) -> None: ...

    def close(self) -> None: ...


class CommandRunner(Protocol):
    """Runs an external command and returns its stdout (raises on failure)."""

    def run(self, args: list[str]) -> str: ...


# ---- adapters -----------------------------------------------------------------


class GoLibrespotStatusSource:
    """Reads playback state from go-librespot's HTTP API (GET /status)."""

    def __init__(self, base_url: str, timeout_s: float = 2.0) -> None:
        self._url = base_url.rstrip("/") + "/status"
        self._timeout_s = timeout_s

    def current_state(self) -> PlaybackState:
        try:
            with urllib.request.urlopen(self._url, timeout=self._timeout_s) as resp:
                body = resp.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            log.debug("status request failed: %s", exc)
            return PlaybackState.UNKNOWN

        if not body:  # no active Spotify session
            return PlaybackState.STOPPED
        try:
            status = json.loads(body)
        except json.JSONDecodeError:
            log.warning("unexpected /status body: %r", body[:200])
            return PlaybackState.UNKNOWN

        if status.get("stopped", True) or not status.get("track"):
            return PlaybackState.STOPPED
        if status.get("paused", False):
            return PlaybackState.PAUSED
        return PlaybackState.PLAYING


class AlsaPcmSource:
    """Reads the state of the card's playback substreams from /proc/asound.

    Player-agnostic: whatever opens the HDMI output (go-librespot, squeezelite,
    aplay...) shows up here. One file per substream, e.g.
    /proc/asound/vc4hdmi/pcm0p/sub0/status containing "closed" or "state: RUNNING".
    """

    # Stream states that mean audio is (about to be) coming out.
    _ACTIVE = {"RUNNING", "DRAINING", "XRUN"}
    # Open but idle (set up, paused, suspended).
    _IDLE = {"OPEN", "SETUP", "PREPARED", "PAUSED", "SUSPENDED", "DISCONNECTED"}

    def __init__(self, card: str = "vc4hdmi", proc_root: str = "/proc/asound") -> None:
        self._pattern = f"{proc_root.rstrip('/')}/{card}/pcm*p/sub*/status"

    def current_state(self) -> PlaybackState:
        paths = glob.glob(self._pattern)
        if not paths:
            log.debug("no playback substreams match %s", self._pattern)
            return PlaybackState.UNKNOWN
        states = [self._read_state(p) for p in paths]
        if any(s in self._ACTIVE for s in states):
            return PlaybackState.PLAYING
        if any(s in self._IDLE for s in states):
            return PlaybackState.PAUSED
        return PlaybackState.STOPPED

    @staticmethod
    def _read_state(path: str) -> str:
        try:
            with open(path) as f:
                first = f.readline().strip()
        except OSError as exc:
            log.debug("cannot read %s: %s", path, exc)
            return "UNKNOWN"
        if first == "closed":
            return "CLOSED"
        # "state: RUNNING"
        return first.split(":", 1)[1].strip() if first.startswith("state:") else "UNKNOWN"


class GpioIndicator:
    """Drives one GPIO line: high = playing."""

    def __init__(self, bcm_pin: int) -> None:
        from gpiozero import OutputDevice  # imported here so the core stays testable

        self._out = OutputDevice(bcm_pin, active_high=True, initial_value=False)

    def set_playing(self, playing: bool) -> None:
        self._out.value = playing

    def close(self) -> None:
        self._out.off()
        self._out.close()


class SubprocessRunner:
    def __init__(self, timeout_s: float = 5.0) -> None:
        self._timeout_s = timeout_s

    def run(self, args: list[str]) -> str:
        return subprocess.run(
            args, check=True, capture_output=True, text=True, timeout=self._timeout_s
        ).stdout


class CecSystemAudioIndicator:
    """On the transition to playing, asks the audio system (LA 5) to turn on and
    switch to us. Edge-triggered: nothing is sent while playback continues or stops.

    Requires the Pi to hold a CEC logical address (cec-playback.service).
    """

    _PHYS_ADDR = re.compile(r"Physical Address\s*:\s*([0-9a-f]\.[0-9a-f]\.[0-9a-f]\.[0-9a-f])")
    _AUDIO_SYSTEM_LA = "5"

    def __init__(self, runner: CommandRunner, device: str = "/dev/cec0") -> None:
        self._runner = runner
        self._device = device
        self._was_playing = False

    def set_playing(self, playing: bool) -> None:
        if playing and not self._was_playing:
            self._request_system_audio()
        self._was_playing = playing

    def close(self) -> None:
        pass

    def _physical_address(self) -> str | None:
        out = self._runner.run(["cec-ctl", "-d", self._device])
        match = self._PHYS_ADDR.search(out)
        if not match or match.group(1) == "f.f.f.f":
            return None  # not connected / no HPD
        return match.group(1)

    def _request_system_audio(self) -> None:
        try:
            phys = self._physical_address()
            if phys is None:
                log.warning("CEC: no valid physical address, not sending")
                return
            self._runner.run([
                "cec-ctl", "-d", self._device, "--to", self._AUDIO_SYSTEM_LA,
                "--system-audio-mode-request", f"phys-addr={phys}",
            ])
            log.info("CEC: system audio mode request sent (phys-addr %s)", phys)
        except (subprocess.SubprocessError, OSError) as exc:
            log.warning("CEC request failed: %s", exc)


class CompositeIndicator:
    """Fans one playing state out to several indicators."""

    def __init__(self, indicators: list[PlayingIndicator]) -> None:
        self._indicators = indicators

    def set_playing(self, playing: bool) -> None:
        for indicator in self._indicators:
            indicator.set_playing(playing)

    def close(self) -> None:
        for indicator in self._indicators:
            indicator.close()


# ---- core ---------------------------------------------------------------------


class PlaybackMonitor:
    """Polls the source and mirrors 'playing' onto the indicator."""

    def __init__(
        self,
        source: PlaybackSource,
        indicator: PlayingIndicator,
        poll_interval_s: float = 1.0,
    ) -> None:
        self._source = source
        self._indicator = indicator
        self._poll_interval_s = poll_interval_s
        self._running = True
        self._last: PlaybackState | None = None

    def stop(self, *_: object) -> None:
        self._running = False

    def run(self) -> None:
        try:
            while self._running:
                state = self._source.current_state()
                if state is not self._last:
                    log.info("playback state: %s", state.value)
                    self._last = state
                # UNKNOWN (API down) counts as not playing
                self._indicator.set_playing(state is PlaybackState.PLAYING)
                time.sleep(self._poll_interval_s)
        finally:
            self._indicator.close()


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("alsa", "go-librespot"), default="alsa",
                        help="alsa: any player on the card (default); go-librespot: its API only")
    parser.add_argument("--card", default="vc4hdmi", help="ALSA card id for --source alsa")
    parser.add_argument("--api", default="http://localhost:3678", help="go-librespot API base URL")
    parser.add_argument("--pin", type=int, default=17, help="BCM GPIO number of the output")
    parser.add_argument("--no-gpio", action="store_true", help="don't drive the GPIO line")
    parser.add_argument("--cec", action="store_true",
                        help="on playback start, wake the receiver via HDMI-CEC and switch to the Pi")
    parser.add_argument("--cec-device", default="/dev/cec0")
    parser.add_argument("--interval", type=float, default=1.0, help="poll interval in seconds")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    source: PlaybackSource = (
        AlsaPcmSource(args.card) if args.source == "alsa" else GoLibrespotStatusSource(args.api)
    )
    indicators: list[PlayingIndicator] = []
    if not args.no_gpio:
        indicators.append(GpioIndicator(args.pin))
    if args.cec:
        indicators.append(CecSystemAudioIndicator(SubprocessRunner(), args.cec_device))
    if not indicators:
        parser.error("nothing to do: --no-gpio without --cec")

    monitor = PlaybackMonitor(
        source=source,
        indicator=CompositeIndicator(indicators),
        poll_interval_s=args.interval,
    )
    signal.signal(signal.SIGTERM, monitor.stop)
    signal.signal(signal.SIGINT, monitor.stop)
    monitor.run()


if __name__ == "__main__":
    main()
