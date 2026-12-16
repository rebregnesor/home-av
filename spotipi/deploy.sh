#!/usr/bin/env bash
# Put every file from this repo where it belongs and (re)start what changed.
# Safe to run any time:  sudo ./deploy.sh      (update.sh calls it after git pull)
set -euo pipefail

USER_NAME="${SUDO_USER:-philipp}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
REPO="$(cd "$(dirname "$0")" && pwd)"          # .../home-av/spotipi
[[ $EUID -eq 0 ]] || { echo "run with sudo"; exit 1; }

changed=()   # units whose service needs a restart

# install SRC to DST (mode MODE) only if content differs; remember UNIT if given
put() {
    local src=$1 dst=$2 mode=$3 unit=${4:-}
    if ! cmp -s "$src" "$dst"; then
        install -m "$mode" "$src" "$dst"
        echo "   updated $dst"
        [[ -n $unit ]] && changed+=("$unit")
    fi
    return 0
}

link() {   # symlink DST -> SRC (replaces stale copies)
    local src=$1 dst=$2
    if [[ -e $dst && ! -L $dst ]]; then mv "$dst" "$dst.old"; echo "   moved old copy to $dst.old"; fi
    ln -sfn "$src" "$dst"
}

echo "== systemd units"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
for f in "$REPO"/systemd/*.service; do
    name=$(basename "$f")
    sed -e "s#@USER@#$USER_NAME#g" -e "s#@HOME@#$HOME_DIR#g" -e "s#@REPO@#$REPO#g" "$f" > "$tmp/$name"
    put "$tmp/$name" "/etc/systemd/system/$name" 644 "${name%.service}"
done
systemctl daemon-reload

echo "== udev"
if ! cmp -s "$REPO/udev/99-cec.rules" /etc/udev/rules.d/99-cec.rules; then
    install -m 644 "$REPO/udev/99-cec.rules" /etc/udev/rules.d/
    udevadm control --reload; echo "   updated 99-cec.rules"
fi

echo "== scripts (symlinked, so git pull updates them)"
chmod +x "$REPO"/spotify_gpio.py "$REPO"/tools/*.sh
link "$REPO/tools/wifi-watchdog.sh" /usr/local/bin/wifi-watchdog.sh
link "$REPO/tools/wifitest.sh" "$HOME_DIR/wifitest.sh"
if [[ -f $HOME_DIR/spotify_gpio.py && ! -L $HOME_DIR/spotify_gpio.py ]]; then
    mv "$HOME_DIR/spotify_gpio.py" "$HOME_DIR/spotify_gpio.py.old"
    echo "   old ~/spotify_gpio.py moved to .old (the service runs the repo copy now)"
    changed+=(spotify-gpio)
fi

echo "== squeezelite"
if [[ -f /etc/init.d/squeezelite ]]; then
    put "$REPO/squeezelite/squeezelite.default" /etc/default/squeezelite 644 squeezelite
fi

echo "== go-librespot config (never overwritten)"
cfg="$HOME_DIR/.config/go-librespot/config.yml"
if [[ ! -f $cfg ]]; then
    install -o "$USER_NAME" -m 644 -D "$REPO/go-librespot/config.yml" "$cfg"; echo "   installed $cfg"
elif ! cmp -s "$REPO/go-librespot/config.yml" "$cfg"; then
    echo "   NOTE: $cfg differs from the repo (kept yours):"
    diff -u "$REPO/go-librespot/config.yml" "$cfg" | sed 's/^/     /' || true
fi

echo "== enable + restart"
# Always on: they only signal the receiver. go-librespot, squeezelite and wifi-watchdog
# keep whatever state you gave them (install.sh enables go-librespot once).
systemctl enable --quiet spotify-gpio cec-playback
# the GPIO/CEC script is cheap to restart and may have changed via git pull
changed+=(spotify-gpio)
for unit in $(printf '%s\n' "${changed[@]}" | sort -u); do
    # never start something you've switched off
    systemctl is-enabled --quiet "$unit" 2>/dev/null || systemctl is-active --quiet "$unit" || continue
    if [[ $unit == go-librespot ]]; then echo "   restarting go-librespot (playback stops briefly)"; fi
    systemctl restart "$unit" && echo "   restarted $unit"
done

echo "== status"
for unit in go-librespot spotify-gpio cec-playback squeezelite wifi-watchdog; do
    printf "   %-15s %s\n" "$unit" "$(systemctl is-active "$unit" 2>/dev/null || true)"
done
