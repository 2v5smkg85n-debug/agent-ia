#!/usr/bin/env bash
# Installe le SUIVI du module Kraken : le portefeuille temoin et la veille. A lancer depuis ~/agent-ia :
#   bash installer_kraken_suivi.sh
# Reversible : bash installer_kraken_suivi.sh desinstaller
#
# Ce que fait ce script, et rien d'autre :
#   1. kraken-temoin.service + .timer : un passage du portefeuille temoin toutes les 15 minutes (xx:10, xx:25, xx:40,
#      xx:55, decale de 7 minutes par rapport au module reel). Le temoin est TOUJOURS a blanc : aucune cle lue, aucun
#      ordre. Ses fichiers sont dans ~/agent-ia/temoin/.
#   2. kraken-veille.service + .timer : chaque heure (xx:50), verifie que les passages ont lieu et previent sur
#      Telegram si aucun n'a reussi depuis 3 heures ; resume chaque lundi matin. Lecture seule, aucun appel a Kraken.
#   3. lance un premier passage du temoin et une premiere veille (le premier resume part tout de suite sur Telegram).
# Le minuteur du module reel, ses reglages, sa cle et le bot de trading papier ne sont ni modifies ni redemarres.
set -e
RACINE="$(cd "$(dirname "$0")" && pwd)"
UTILISATEUR="$(id -un)"
UNITES="${UNITES:-/etc/systemd/system}"
cd "$RACINE"

if [ "${1:-}" = "desinstaller" ]; then
  sudo systemctl disable --now kraken-temoin.timer kraken-veille.timer 2>/dev/null || true
  sudo rm -f "$UNITES/kraken-temoin.service" "$UNITES/kraken-temoin.timer" "$UNITES/kraken-veille.service" "$UNITES/kraken-veille.timer"
  sudo systemctl daemon-reload
  echo "Suivi desinstalle : plus de temoin ni de veille. Le module reel continue comme avant ; le dossier temoin/ est conserve."
  exit 0
fi

PY="$(command -v python3 || true)"
if [ -z "$PY" ] || ! "$PY" -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)"; then
  echo "ARRET : python3 (3.8 ou plus) est introuvable. Rien n'a ete installe."; exit 1
fi
if ! "$PY" -c "import kraken_reel, sys; sys.exit(0 if hasattr(kraken_reel, 'cmd_veille') and hasattr(kraken_reel, 'chemins_temoin') else 1)" >/dev/null 2>&1; then
  echo "ARRET : kraken_reel.py est trop ancien (pas de temoin ni de veille). Rien n'a ete installe."; exit 1
fi

unite() {  # unite NOM DESCRIPTION COMMANDE JOURNAL [LIGNE D'ENVIRONNEMENT]
  sudo tee "$UNITES/$1.service" >/dev/null <<UNIT
[Unit]
Description=$2
After=network-online.target

[Service]
Type=oneshot
User=$UTILISATEUR
WorkingDirectory=$RACINE
$5
ExecStart=$PY -u $RACINE/kraken_reel.py $3
StandardOutput=append:$RACINE/$4
StandardError=append:$RACINE/$4
Nice=10
TimeoutStartSec=20min
UNIT
}
minuteur() {  # minuteur NOM DESCRIPTION CALENDRIER
  sudo tee "$UNITES/$1.timer" >/dev/null <<UNIT
[Unit]
Description=$2

[Timer]
OnCalendar=$3
AccuracySec=1s
Persistent=true
Unit=$1.service

[Install]
WantedBy=timers.target
UNIT
}
unite kraken-temoin "Kraken : portefeuille temoin, toujours a blanc (aucune cle, aucun ordre)" "temoin passage" kraken_temoin.log "# aucune cle : le temoin n'en lit jamais"
minuteur kraken-temoin "Kraken temoin : un passage toutes les 15 minutes" "*:10/15"
unite kraken-veille "Kraken : veille des passages et resume du lundi (lecture seule)" "veille" kraken_veille.log "Environment=KRAKEN_REEL_CLE=$HOME/.kraken_reel.cle"
minuteur kraken-veille "Kraken veille : chaque heure" "*:50"
sudo systemctl daemon-reload
sudo systemctl enable --now kraken-temoin.timer kraken-veille.timer
echo "Premier passage du temoin (jusqu'a deux minutes)..."
sudo systemctl start kraken-temoin.service || echo "Le premier passage du temoin a echoue : voir tail -5 $RACINE/kraken_temoin.log (nouvel essai dans 15 minutes)."
sudo systemctl start kraken-veille.service || echo "La premiere veille a echoue : voir tail -5 $RACINE/kraken_veille.log"
"$PY" kraken_reel.py temoin || true
echo "KRAKEN_SUIVI_INSTALLE : temoin a blanc et veille en place. Un premier resume a du arriver sur Telegram."
echo "Etat du temoin : python3 kraken_reel.py temoin     Etat du reel : python3 kraken_reel.py etat"
