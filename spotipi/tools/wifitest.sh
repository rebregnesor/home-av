#!/usr/bin/env bash
# Packet loss vs. packet size to the router. Small pings passing while large ones fail
# means a bad radio link (interference), even if "signal" looks fine.
#   usage: wifitest.sh [interface] [gateway]
IF=${1:-wlan0}
GW=${2:-$(ip route show default dev "$IF" 2>/dev/null | awk '{print $3; exit}')}
GW=${GW:-192.168.178.1}
drv=$(basename "$(readlink /sys/class/net/$IF/device/driver)")
sig=$(iw dev "$IF" link | awk '/signal/ {print $2}')
freq=$(iw dev "$IF" link | awk '/freq/ {print $2}')
echo -n "$drv ${freq} MHz ${sig} dBm | "
for s in 200 600 1000 1400; do
    echo -n "$s: $(ping -I "$IF" -c20 -q -s $s "$GW" | grep -o '[0-9]*% packet loss' | cut -d' ' -f1)  "
done
echo
