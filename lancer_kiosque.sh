#!/bin/bash
URL="$1"
for i in $(seq 1 60); do
    for sock in /tmp/.X11-unix/X*; do
        [ -e "$sock" ] || continue
        export DISPLAY=":${sock##*/X}"
        break
    done
    [ -n "$DISPLAY" ] && break
    sleep 1
done
if [ -z "$DISPLAY" ]; then
    echo "aucun serveur X trouve"
    exit 1
fi
echo "affichage sur $DISPLAY"
pkill -9 -f chrom || true
sleep 2
xrandr --output DP-0 --rotate inverted
sleep 1

exec chromium --kiosk --incognito --disable-gpu --password-store=basic \
    --no-first-run --disable-background-networking --disable-component-update --disable-sync --no-pings --disable-domain-reliability --disable-background-networking --disable-component-update --disable-sync --no-pings --disable-domain-reliability --disable-background-networking --disable-component-update --disable-sync --no-pings --disable-domain-reliability --disable-features=Translate,TranslateUI "$URL"
