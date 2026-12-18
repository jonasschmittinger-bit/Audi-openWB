#!/bin/bash
set -euo pipefail
umask 077
if (( EUID == 0 )); then
    echo "Bitte als normaler Benutzer ohne sudo starten."
    exit 1
fi
src=$(cd -- "$(dirname -- "$0")" && pwd)
base="$HOME/.local/share/audi-openwb"
unit="audi-openwb.service"
mkdir -p "$base"
cd "$base"
chmod 700 .
exec 9>.setup-lock
flock -n 9 || { echo "Einrichtung läuft bereits."; exit 1; }
for cmd in git python3 systemctl; do
    command -v "$cmd" >/dev/null || { echo "$cmd fehlt. Siehe Anleitung."; exit 1; }
done
systemctl --user show-environment >/dev/null || { echo "Bitte direkt per SSH als Zielbenutzer anmelden."; exit 1; }
if systemctl --user is-active --quiet "$unit"; then
    echo "Zum Ändern zuerst systemctl --user stop $unit ausführen."
    exit 1
fi
rev=828f576cdf22c18126d65721c43d115e226a3254
if [[ ! -d connector ]]; then
    git clone https://github.com/foobar26/CarConnectivity-connector-audi.git connector
fi
git -C connector checkout --detach "$rev"
[[ $(git -C connector rev-parse HEAD) == "$rev" ]]
git -C connector diff --exit-code HEAD --quiet || { echo "Connector wurde geändert."; exit 1; }
python3 -m venv venv
py="$base/venv/bin/python"
"$py" -m pip install 'carconnectivity==0.11.11' ./connector
install -m 600 "$src/bruecke.py" "$base/dienst.py"
unset AUDI_AUTH0_REFRESH_TOKEN AUDI_REFRESH_TOKEN AUDI_REFRESH_TOKEN_FILE AUDI_AUTH0_REFRESH_TOKEN_FILE
"$py" -I dienst.py setup
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/$unit" <<'UNIT'
[Unit]
Description=Audi Ladestand und Reichweite fuer openWB

[Service]
WorkingDirectory=%h/.local/share/audi-openwb
ExecStart=%h/.local/share/audi-openwb/venv/bin/python -I -u %h/.local/share/audi-openwb/dienst.py run
UnsetEnvironment=AUDI_AUTH0_REFRESH_TOKEN AUDI_REFRESH_TOKEN AUDI_REFRESH_TOKEN_FILE AUDI_AUTH0_REFRESH_TOKEN_FILE
UMask=0077
NoNewPrivileges=yes
KillSignal=SIGINT
Restart=on-failure
RestartSec=60

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now "$unit"
echo "Der Benutzerdienst wurde gestartet. Prüfe /status nach etwa einer Minute."
read -r -p "Auch nach Abmeldung und Neustart alle aktivierten Benutzerdienste starten (linger)? [j/N] " answer
if [[ "$answer" == j || "$answer" == J ]]; then
    sudo loginctl enable-linger "$(id -un)"
fi
