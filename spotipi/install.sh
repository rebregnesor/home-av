#!/usr/bin/env bash
# Rebuild the spotipi from a fresh Raspberry Pi OS Lite (32-bit) install.
# Clone the repo to ~/home-av first, then:  sudo ~/home-av/spotipi/install.sh
# Safe to re-run. Everyday updates afterwards: ~/home-av/spotipi/update.sh
set -euo pipefail

USER_NAME="${SUDO_USER:-philipp}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
HERE="$(cd "$(dirname "$0")" && pwd)"
GO_LIBRESPOT_REF="${GO_LIBRESPOT_REF:-}"   # empty = latest release tag
BOOT_CFG=/boot/firmware/config.txt

[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }

as_user() { sudo -u "$USER_NAME" -H "$@"; }

echo "== packages"
apt-get update
apt-get install -y git build-essential pkg-config curl \
    libasound2-dev libogg-dev libvorbis-dev libflac-dev libmpg123-dev \
    v4l-utils python3-gpiozero python3-lgpio \
    firmware-realtek iw squeezelite

echo "== Go toolchain (official armv6l build; Debian's is too old)"
if [[ ! -x /usr/local/go/bin/go ]]; then
    GO_VER="$(curl -fsSL 'https://go.dev/VERSION?m=text' | head -1)"
    curl -fsSL "https://go.dev/dl/${GO_VER}.linux-armv6l.tar.gz" | tar -C /usr/local -xz
fi
export PATH=/usr/local/go/bin:$PATH

echo "== go-librespot (native build; the prebuilt armv6 binary segfaults on the Pi 1)"
SRC="$HOME_DIR/go-librespot-src"
[[ -d $SRC ]] || as_user git clone https://github.com/devgianlu/go-librespot.git "$SRC"
as_user git -C "$SRC" fetch --tags
REF="${GO_LIBRESPOT_REF:-$(as_user git -C "$SRC" describe --tags "$(as_user git -C "$SRC" rev-list --tags --max-count=1)")}"
as_user git -C "$SRC" checkout -q "$REF"
echo "   building $REF (takes ~1 h on a Pi 1)"
as_user mkdir -p "$HOME_DIR/go-librespot"
as_user env PATH="$PATH" GOFLAGS=-buildvcs=false \
    bash -c "cd '$SRC' && go build -o '$HOME_DIR/go-librespot/go-librespot' ./cmd/daemon"

if ! grep -q "# >>> spotipi" "$BOOT_CFG"; then
    { echo; echo "# >>> spotipi"; echo "[all]"; cat "$HERE/boot/config-spotipi.txt"; echo "# <<< spotipi"; } >> "$BOOT_CFG"
fi

echo "== files, services"
"$HERE/deploy.sh"
systemctl enable go-librespot

echo "   wifi-watchdog is installed but not enabled (systemctl enable --now wifi-watchdog if needed)"
echo "== done. Reboot, then pair from the Spotify app ('Wohnzimmer')."
