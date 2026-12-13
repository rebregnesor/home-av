#!/usr/bin/env python3
"""Drive a GPIO high while go-librespot is playing.

Signals the ESP32 Marantz bridge ("Spotify playing" input) so it can
switch the receiver on and to the right input.

Architecture:
    PlaybackSource  --(PlaybackState)-->  PlaybackMonitor  -->  PlayingIndicator
    (go-librespot HTTP API)                (polling loop)        (GPIO line)
"""

from __future__ import annotations

import enum
import json
import logging
import signal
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
    parser.add_argument("--api", default="http://localhost:3678", help="go-librespot API base URL")
    parser.add_argument("--pin", type=int, default=17, help="BCM GPIO number of the output")
    parser.add_argument("--interval", type=float, default=1.0, help="poll interval in seconds")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    monitor = PlaybackMonitor(
        source=GoLibrespotStatusSource(args.api),
        indicator=GpioIndicator(args.pin),
        poll_interval_s=args.interval,
    )
    signal.signal(signal.SIGTERM, monitor.stop)
    signal.signal(signal.SIGINT, monitor.stop)
    monitor.run()


if __name__ == "__main__":
    main()
