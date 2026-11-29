#!/usr/bin/env bash
# Installe le minuteur du module Kraken (kraken_reel.py), A BLANC. A lancer depuis ~/agent-ia :
#   bash installer_kraken_reel.sh
# Reversible : bash installer_kraken_reel.sh desinstaller
#
# Ce que fait ce script, et rien d'autre :
#   1. verifie que python3 charge kraken_reel.py (bibliotheque standard seule : rien n'est telecharge) ;
#   2. cree kraken-reel.service (un passage) et kraken-reel.timer (toutes les 15 minutes : xx:03, xx:18, xx:33, xx:48) ;
#   3. lance un premier passage et affiche l'etat.
# Il ne met PAS le module en reel et ne touche a aucune cle : le reel se decide a part, avec
#   python3 kraken_reel.py cle        (saisie masquee de la cle, verifiee sans placer d'ordre)
#   python3 kraken_reel.py reel       (confirmation a taper)
# Le service de trading papier n'est ni modifie ni redemarre. Aucun reglage du bot n'est change.
set -e
RACINE="$(cd "$(dirname "$0")" && pwd)"
UTILISATEUR="$(id -un)"
UNITES="${UNITES:-/etc/systemd/system}"
cd "$RACINE"

PY="$(command -v python3 || true)"
if [ -z "$PY" ] || ! "$PY" -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)"; then
  echo "ARRET : python3 (3.8 ou plus) est introuvable. Rien n'a ete installe."; exit 1
fi

if [ "${1:-}" = "desinstaller" ]; then
  if "$PY" -c "import json,sys; sys.exit(0 if json.load(open('kraken_reel_etat.json')).get('positions') else 1)" 2>/dev/null; then
    echo "ARRET : des positions REELLES sont ouvertes. Vendez-les d'abord : python3 kraken_reel.py liquider"
    exit 1
  fi
  sudo systemctl disable --now kraken-reel.timer 2>/dev/null || true
  sudo rm -f "$UNITES/kraken-reel.service" "$UNITES/kraken-reel.timer"
  sudo systemctl daemon-reload
  echo "Module Kraken desinstalle : plus aucun passage. L'etat, le journal et la cle sont conserves."
  echo "Pour effacer la cle : rm -f $HOME/.kraken_reel.cle"
  exit 0
fi

if ! "$PY" -c "import kraken_reel" >/dev/null 2>&1; then
  echo "ARRET : $PY ne charge pas kraken_reel.py. Rien n'a ete installe."; exit 1
fi

sudo tee "$UNITES/kraken-reel.service" >/dev/null <<UNIT
[Unit]
Description=Kraken : suivi de tendance journalier (a blanc par defaut, reel sur decision de l'utilisateur)
After=network-online.target

[Service]
Type=oneshot
User=$UTILISATEUR
WorkingDirectory=$RACINE
Environment=KRAKEN_REEL_CLE=$HOME/.kraken_reel.cle
ExecStart=$PY -u $RACINE/kraken_reel.py passage
StandardOutput=append:$RACINE/kraken_reel.log
StandardError=append:$RACINE/kraken_reel.log
Nice=10
TimeoutStartSec=20min
UNIT
sudo tee "$UNITES/kraken-reel.timer" >/dev/null <<UNIT
[Unit]
Description=Kraken : un passage toutes les 15 minutes

[Timer]
OnCalendar=*:03/15
AccuracySec=1s
Unit=kraken-reel.service

[Install]
WantedBy=timers.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now kraken-reel.timer
echo "Premier passage (jusqu'a deux minutes)..."
sudo systemctl start kraken-reel.service || echo "Le premier passage a echoue : voir tail -5 $RACINE/kraken_reel.log (le minuteur reessaiera dans 15 minutes)."
"$PY" kraken_reel.py etat || true
echo "KRAKEN_REEL_INSTALLE : le module tourne A BLANC (aucun ordre reel, aucune cle). Vous pouvez fermer Termius."
echo "Etat : python3 kraken_reel.py etat     Ce que la strategie voit : python3 kraken_reel.py signaux"
