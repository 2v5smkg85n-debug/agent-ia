#!/usr/bin/env bash
# Retire Binance du bot de trading papier : ses donnees de repli viennent desormais de Kraken (source_kraken.py).
# A lancer depuis le dossier ou l'archive du depot a ete extraite :
#   bash /tmp/maj/installer_sans_binance.sh
# Revenir en arriere : bash ~/agent-ia/installer_sans_binance.sh annuler
#
# Ce que fait ce script, et rien d'autre :
#   1. copie source_kraken.py (nouveau fichier, bibliotheque standard seule) dans ~/agent-ia ;
#   2. remplace 10 fichiers du bot, UN PAR UN, et seulement si la copie du serveur est exactement celle du depot
#      d'avant ce changement. Un fichier different (modifie a la main, ou version plus ancienne) n'est PAS touche :
#      il est signale, pour ne rien installer d'autre par surprise. Neuf fichiers quittent Binance pour Kraken ;
#      le dixieme, protection_capital.py, recoit l'option de pause progressive du coupe-circuit, ETEINTE : tant que
#      vous ne l'allumez pas (python3 protection_capital.py progressif 1), le coupe-circuit se comporte comme avant ;
#   3. garde l'ancienne version de chaque fichier remplace dans ~/agent-ia/sauvegardes/sans_binance/ ;
#   4. redemarre les services du bot papier qui tournent (paper_trading, chat_naturel, dashboard).
# Aucun reglage n'est change. paper_trading.py n'est pas remplace. Le module reel Kraken n'est ni touche ni redemarre.
set -e
SOURCE="$(cd "$(dirname "$0")" && pwd)"
CIBLE="${CIBLE:-$HOME/agent-ia}"
SAUVEGARDE="$CIBLE/sauvegardes/sans_binance"
FICHIERS="indicateurs.py agent.py strategies.py prix_revolut.py flash_crash.py social_consensus.py master_traders.py super_intelligence.py backtest.py protection_capital.py"
SERVICES="paper_trading.service chat_naturel.service dashboard.service"

attendu() {  # empreinte de la version du depot juste avant ce changement (commit 4cc23f8)
  case "$1" in
    indicateurs.py) echo d5f8ef5af8d76a7949317ce625106c0ce100ec3b7f9b86a4067da5b546f35b03 ;;
    agent.py) echo c013997da85f8d83bca2db13948145c651422a096e1684aad3272d8c201f09d4 ;;
    strategies.py) echo b6c9d5ab5f8f36afcd882ad8fbe6d0523411c955e117365a9a81f52539bd8c51 ;;
    prix_revolut.py) echo 2426153460c44c5d59f4c64561103800fac65f7ade050e4a79b21f46a75a7f59 ;;
    flash_crash.py) echo 74bd3cc8ad517d316b87744a83f106040149c994bc8cede2912073b9831e7802 ;;
    social_consensus.py) echo 149a5e044625411b8241e217b8326ddd59f699357e5b27d645d0cfd37492f316 ;;
    master_traders.py) echo 6291444dea0dd812ac96aa4e72dd25694896cff90c9cfa00485543c63f8aef12 ;;
    super_intelligence.py) echo fa91ad224eac7620f1c3cea50035765e3c5126d7f6c3ddb25fff38f44da8cdb2 ;;
    backtest.py) echo 364bcb8d43406dfb716decc8ed6c89c04ca785e2b9d7f13187ed5e6243b7bd5f ;;
    protection_capital.py) echo b725d2e442bf2d8418471473f3690c6f1226488389d020dba782eacdeecc3c8f ;;
  esac
}
empreinte() { sha256sum "$1" | cut -d' ' -f1; }

redemarrer() {
  if [ "${SANS_REDEMARRAGE:-0}" = "1" ]; then echo "Redemarrage saute (SANS_REDEMARRAGE=1)."; return 0; fi
  for s in $SERVICES; do
    if systemctl is-active --quiet "$s" 2>/dev/null; then
      if sudo systemctl restart "$s"; then echo "  redemarre : $s"; else echo "  ATTENTION : $s n'a pas redemarre (sudo systemctl restart $s)"; fi
    else
      echo "  pas en marche, laisse tel quel : $s"
    fi
  done
}

if [ ! -d "$CIBLE" ]; then echo "ARRET : le dossier $CIBLE n'existe pas. Rien n'a ete change."; exit 1; fi

if [ "${1:-}" = "annuler" ]; then
  if [ ! -d "$SAUVEGARDE" ] || [ -z "$(ls "$SAUVEGARDE" 2>/dev/null)" ]; then
    echo "Rien a annuler : aucune sauvegarde dans $SAUVEGARDE."; exit 0
  fi
  for f in $FICHIERS; do
    if [ -f "$SAUVEGARDE/$f" ]; then cp "$SAUVEGARDE/$f" "$CIBLE/$f" && echo "  remis comme avant : $f"; fi
  done
  redemarrer
  echo "SANS_BINANCE_ANNULE : les anciens fichiers sont revenus (ils appellent de nouveau Binance en repli)."
  echo "Si la pause progressive etait allumee, elle ne joue plus : l'ancien coupe-circuit ne la connait pas."
  exit 0
fi

PY="$(systemctl show -p ExecStart paper_trading.service 2>/dev/null | grep -oE '/[^ ;]*python[0-9.]*' | head -1 || true)"
if [ -z "$PY" ] || [ ! -x "$PY" ]; then PY="$(command -v python3 || true)"; fi
if [ -z "$PY" ]; then echo "ARRET : python3 introuvable. Rien n'a ete change."; exit 1; fi

for f in source_kraken.py $FICHIERS; do
  if [ ! -f "$SOURCE/$f" ]; then echo "ARRET : $f manque dans $SOURCE (archive incomplete). Rien n'a ete change."; exit 1; fi
  if ! "$PY" -m py_compile "$SOURCE/$f"; then echo "ARRET : $f ne se compile pas avec $PY. Rien n'a ete change."; exit 1; fi
done
if grep -l "binance\.com" $(for f in $FICHIERS; do echo "$SOURCE/$f"; done) >/dev/null 2>&1; then
  echo "ARRET : l'archive est ancienne (ses fichiers appellent encore Binance). Rien n'a ete change."; exit 1
fi

A_REMPLACER=""; DEJA=""; REFUSES=""; ABSENTS=""
for f in $FICHIERS; do
  if [ ! -f "$CIBLE/$f" ]; then ABSENTS="$ABSENTS $f"
  elif cmp -s "$SOURCE/$f" "$CIBLE/$f"; then DEJA="$DEJA $f"
  elif [ "$(empreinte "$CIBLE/$f")" = "$(attendu "$f")" ]; then A_REMPLACER="$A_REMPLACER $f"
  else REFUSES="$REFUSES $f"
  fi
done

mkdir -p "$SAUVEGARDE"
cp "$SOURCE/source_kraken.py" "$CIBLE/source_kraken.py"
if [ "$SOURCE" != "$CIBLE" ]; then cp "$SOURCE/installer_sans_binance.sh" "$CIBLE/installer_sans_binance.sh"; fi
for f in $A_REMPLACER; do
  if [ ! -f "$SAUVEGARDE/$f" ]; then cp "$CIBLE/$f" "$SAUVEGARDE/$f"; fi
  cp "$SOURCE/$f" "$CIBLE/$f"
done

echo "Fichiers mis a jour :${A_REMPLACER:- aucun}"
[ -n "$DEJA" ] && echo "Deja a jour :$DEJA"
[ -n "$ABSENTS" ] && echo "Absents du serveur (rien a faire) :$ABSENTS"
if [ -n "$REFUSES" ]; then
  echo "NON REMPLACES, car differents de la version attendue du depot :$REFUSES"
  echo "  -> ces fichiers appellent peut-etre encore Binance. Envoyez cette liste : ils seront traites a part."
fi

echo "Essai de la nouvelle source (lecture publique chez Kraken) :"
if (cd "$CIBLE" && "$PY" source_kraken.py BTCUSDT); then :; else echo "  ATTENTION : l'essai a echoue (reseau ?). Le bot garde ses autres sources ; relancer plus tard."; fi

if [ -n "$A_REMPLACER" ]; then
  echo "Redemarrage des services du bot papier :"
  redemarrer
else
  echo "Aucun fichier remplace : aucun redemarrage."
fi

RESTE="$(cd "$CIBLE" && grep -l "binance\.com" $FICHIERS paper_trading.py 2>/dev/null | tr '\n' ' ' || true)"
if [ -z "$RESTE" ] && [ -z "$REFUSES" ]; then
  echo "SANS_BINANCE_INSTALLE : plus aucun appel a Binance dans les fichiers du bot."
  echo "(donnees_1m.py, outil manuel de telechargement d'archives que le bot ne lance jamais, n'est pas concerne.)"
else
  echo "SANS_BINANCE_PARTIEL : il reste des appels a Binance dans : ${RESTE:-(aucun trouve)}"
fi
