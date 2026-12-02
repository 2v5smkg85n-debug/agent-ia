#!/usr/bin/env bash
# Installe le MODE JOURNEE (journee.py) : objectif de gain par jour, TOUJOURS VIRTUEL. A lancer depuis ~/agent-ia :
#   bash installer_journee.sh
# Reversible : bash installer_journee.sh desinstaller
#
# Ce que fait ce script, et rien d'autre :
#   1. journee.service + journee.timer : un passage toutes les 5 minutes (xx:01, xx:06, xx:11...). Le scan de l'heure a
#      lieu au passage de xx:06 : jamais en meme temps que le module reel (xx:03) ni que le temoin (xx:10).
#      Capital fictif, vrais prix Kraken : aucune cle lue, aucun ordre ; journee.py est autonome. Ses fichiers sont dans ~/agent-ia/journee/.
#   2. lance un premier passage et affiche l'etat.
# Le module reel, son minuteur, sa cle, le temoin, la veille et le bot de trading papier ne sont ni modifies ni redemarres.
set -e
RACINE="$(cd "$(dirname "$0")" && pwd)"
UTILISATEUR="$(id -un)"
UNITES="${UNITES:-/etc/systemd/system}"
cd "$RACINE"

if [ "${1:-}" = "desinstaller" ]; then
  sudo systemctl disable --now journee.timer 2>/dev/null || true
  sudo rm -f "$UNITES/journee.service" "$UNITES/journee.timer"
  sudo systemctl daemon-reload
  echo "Mode journee desinstalle : plus aucun passage. Le dossier journee/ (etat et journal) est conserve."
  exit 0
fi

PY="$(command -v python3 || true)"
if [ -z "$PY" ] || ! "$PY" -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)"; then
  echo "ARRET : python3 (3.8 ou plus) est introuvable. Rien n'a ete installe."; exit 1
fi
if [ ! -f "$RACINE/journee.py" ]; then
  echo "ARRET : journee.py est absent de $RACINE. Rien n'a ete installe."; exit 1
fi
if ! "$PY" -c "import journee" >/dev/null 2>&1; then
  echo "ARRET : journee.py ne se charge pas avec $PY. Rien n'a ete installe."; exit 1
fi

sudo tee "$UNITES/journee.service" >/dev/null <<UNIT
[Unit]
Description=Mode journee : objectif de gain par jour, toujours virtuel (aucune cle, aucun ordre)
After=network-online.target

[Service]
Type=oneshot
User=$UTILISATEUR
WorkingDirectory=$RACINE
ExecStart=$PY -u $RACINE/journee.py passage
StandardOutput=append:$RACINE/journee.log
StandardError=append:$RACINE/journee.log
Nice=10
TimeoutStartSec=10min
UNIT
sudo tee "$UNITES/journee.timer" >/dev/null <<UNIT
[Unit]
Description=Mode journee : un passage toutes les 5 minutes

[Timer]
OnCalendar=*:01/5
AccuracySec=1s
Persistent=true
Unit=journee.service

[Install]
WantedBy=timers.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now journee.timer
echo "Premier passage (quelques secondes, jusqu'a deux minutes s'il tombe sur le scan de l'heure)..."
sudo systemctl start journee.service || echo "Le premier passage a echoue : voir tail -5 $RACINE/journee.log (nouvel essai dans 5 minutes)."
"$PY" journee.py etat || true
echo "JOURNEE_INSTALLE : mode journee virtuel en place, un passage toutes les 5 minutes."
echo "Etat : python3 journee.py etat     Ce que voit le scan : python3 journee.py scan     Arreter : python3 journee.py arreter"
