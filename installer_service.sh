#!/bin/bash
set -e

DOSSIER="$HOME/reflect"
URL="${1:-http://localhost:8000}"
UNITS="$HOME/.config/systemd/user"

if [ ! -f "$DOSSIER/interface.py" ]; then
    echo "interface.py introuvable dans $DOSSIER"
    exit 1
fi

mkdir -p "$UNITS"

cat > "$DOSSIER/lancer_kiosque.sh" <<'FIN'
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
exec chromium --kiosk --incognito --disable-gpu --password-store=basic \
    --no-first-run --disable-features=Translate,TranslateUI "$URL"
FIN
chmod +x "$DOSSIER/lancer_kiosque.sh"

cat > "$UNITS/reflect-miroir.service" <<FIN
[Unit]
Description=Reflect AI - miroir
After=graphical-session.target

[Service]
Type=simple
WorkingDirectory=$DOSSIER
ExecStart=/usr/bin/python3 $DOSSIER/interface.py
Restart=always
RestartSec=3
StandardOutput=append:$DOSSIER/miroir.log
StandardError=append:$DOSSIER/miroir.log

[Install]
WantedBy=default.target
FIN

cat > "$UNITS/reflect-kiosque.service" <<FIN
[Unit]
Description=Reflect AI - affichage kiosque
After=reflect-miroir.service
Wants=reflect-miroir.service

[Service]
Type=simple
ExecStartPre=/bin/sleep 10
ExecStart=$DOSSIER/lancer_kiosque.sh $URL
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
FIN

systemctl --user daemon-reload
systemctl --user enable reflect-miroir.service reflect-kiosque.service

echo
echo "installe. URL du kiosque : $URL"
echo
echo "demarrer      systemctl --user start reflect-miroir reflect-kiosque"
echo "arreter       systemctl --user stop reflect-kiosque reflect-miroir"
echo "etat          systemctl --user status reflect-miroir"
echo "journal       journalctl --user -u reflect-miroir -f"
echo "sortie        tail -f $DOSSIER/miroir.log"
echo "desactiver    systemctl --user disable reflect-miroir reflect-kiosque"
