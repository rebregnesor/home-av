#!/usr/bin/env bash
# Escalating WiFi recovery. Only needed with flaky sticks; optional with a good one.
#   step 1: rescan + reconnect   (NetworkManager gave up)
#   step 2: reload the driver    (driver hung, scan finds nothing)
#   step 3+: USB power cycle if uhubctl is installed, otherwise reload again
# Stop this service while testing drivers by hand: with no wlan0 it can't know which
# driver you want and will reload the default one.
IF=wlan0
DEFAULT_MOD=rtw88_8822bu
fails=0
level=0

gateway() {
    ip route show default dev "$IF" 2>/dev/null | awk '{print $3; exit}'
}

wifi_con() {
    nmcli -t -f NAME,TYPE con show | awk -F: '$2=="802-11-wireless" {print $1; exit}'
}

reload_driver() {
    MOD=$(basename "$(readlink /sys/class/net/$IF/device/driver 2>/dev/null)")
    MOD=${MOD:-$DEFAULT_MOD}
    logger -t wifi-watchdog "reload $MOD"
    modprobe -r "$MOD"; sleep 5; modprobe "$MOD"
}

recover() {
    case $1 in
        1) logger -t wifi-watchdog "step 1: reconnect"
           nmcli dev wifi rescan 2>/dev/null; nmcli con up "$(wifi_con)" ;;
        2) logger -t wifi-watchdog "step 2: driver reload"
           reload_driver ;;
        *) if command -v uhubctl >/dev/null; then
               logger -t wifi-watchdog "step $1: USB power cycle"
               uhubctl -l 1-1 -a cycle -d 5
           else
               logger -t wifi-watchdog "step $1: driver reload (no uhubctl)"
               reload_driver
           fi ;;
    esac
}

GW=$(gateway)
while true; do
    GW=$(gateway); GW=${GW:-$LAST_GW}
    if [ -n "$GW" ] && ping -c1 -W3 "$GW" >/dev/null 2>&1; then
        LAST_GW=$GW
        [ "$level" -gt 0 ] && logger -t wifi-watchdog "recovered after step $level"
        fails=0
        level=0
    else
        fails=$((fails + 1))
        if [ "$fails" -ge 3 ]; then
            level=$((level + 1))
            recover "$level"
            fails=0
            sleep 60
        fi
    fi
    sleep 20
done
