#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""installer_plafond_couche.py — rend le plafond d'achats de creux effectif (6/12/2026).

Pourquoi : le module plugins/plafond_creux.py refuse bien le 3e achat de creux, mais son refus passait par la couche
commune "plugin" de l'entonnoir. Cette couche est desarmee sur le VPS (mesuree nuisible a cause des trois autres
modules) : le refus etait note, puis le signal continuait. Le plafond ne bloquait donc rien.

Ce que fait ce script, et rien d'autre :
  1. controle que paper_trading.py contient UNE fois la ligne attendue, dans la boucle des modules ;
  2. garde l'ancienne version dans sauvegardes/plafond_couche/ ;
  3. change cette seule ligne : la couche n'est plus "plugin" en dur mais celle que le module declare (COUCHE), et
     "plugin" pour les modules qui n'en declarent pas. Les trois autres modules gardent donc exactement leur etat ;
  4. verifie que le fichier se compile ; sinon il n'est pas remplace ;
  5. redemarre paper_trading.service s'il tourne, et remet l'ancienne version s'il ne repart pas.
Aucun reglage n'est change, aucune couche n'est rearmee, aucun autre fichier n'est touche.

Lancer (depuis ~/agent-ia) : python3 installer_plafond_couche.py
Revenir en arriere        : python3 installer_plafond_couche.py annuler
Sans redemarrage          : SANS_REDEMARRAGE=1 python3 installer_plafond_couche.py
"""
import os
import shutil
import subprocess
import sys
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
PRINCIPAL = os.path.join(RACINE, "paper_trading.py")
MODULE = os.path.join(RACINE, "plugins", "plafond_creux.py")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "plafond_couche")
SAUVEGARDE = os.path.join(DOSSIER_SAUVEGARDE, "paper_trading.py")
SERVICE = "paper_trading.service"
ANCIEN = '_veto("plugin", signal, prix_actuel,'
NOUVEAU = '_veto(getattr(_mod, "COUCHE", "plugin"), signal, prix_actuel,'
COUCHE = "plafond_creux"


def corriger(texte):
    """(nouveau_texte, etat). etat : 'pose', 'deja', ou un message d'arret (le texte rendu est alors inchange)."""
    if NOUVEAU in texte and ANCIEN not in texte:
        return texte, "deja"
    n = texte.count(ANCIEN)
    if n != 1:
        return texte, f"la ligne attendue est presente {n} fois au lieu d'une"
    lignes = texte.split("\n")
    i = next(k for k, ligne in enumerate(lignes) if ANCIEN in ligne)
    avant = "\n".join(lignes[max(0, i - 15):i])
    if "_mod.hook_entree(" not in avant or " _mod in " not in avant:
        return texte, "la ligne attendue n'est pas dans la boucle des modules"
    return texte.replace(ANCIEN, NOUVEAU), "pose"


def _compile(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            compile(f.read(), chemin, "exec")   # controle de syntaxe seul, aucun fichier ecrit
        return True
    except Exception as e:
        print(f"  compilation refusee : {str(e)[:200]}")
        return False


def _actif():
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", SERVICE], timeout=20).returncode == 0
    except Exception:
        return False


def _redemarrer():
    """True si le service tourne apres le redemarrage, False s'il ne repart pas, None si rien n'a ete fait."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : le changement jouera au prochain demarrage du bot.")
        return None
    if not _actif():
        print(f"{SERVICE} ne tourne pas : rien a redemarrer, le changement jouera a son prochain demarrage.")
        return None
    try:
        r = subprocess.run(["sudo", "-n", "systemctl", "restart", SERVICE], timeout=120)
    except Exception as e:
        print(f"Redemarrage impossible ({e}).")
        return None
    if r.returncode != 0:
        print(f"Redemarrage non fait (sudo demande un mot de passe). A lancer : sudo systemctl restart {SERVICE}")
        return None
    time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    return _actif()


def _couche_armee():
    """True / False selon l'entonnoir du serveur, None s'il ne repond pas."""
    code = "import entonnoir; print('ARMEE' if entonnoir.armee('%s') else 'DESARMEE')" % COUCHE
    try:
        r = subprocess.run([sys.executable, "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=120)
        sortie = (r.stdout or "").strip().splitlines()
        if sortie and sortie[-1] in ("ARMEE", "DESARMEE"):
            return sortie[-1] == "ARMEE"
    except Exception:
        pass
    return None


def annuler():
    if not os.path.isfile(SAUVEGARDE):
        print(f"Rien a annuler : aucune sauvegarde dans {DOSSIER_SAUVEGARDE}.")
        return 0
    shutil.copy2(SAUVEGARDE, PRINCIPAL)
    print("paper_trading.py remis comme avant.")
    etat = _redemarrer()
    if etat is False:
        print(f"ATTENTION : {SERVICE} n'a pas redemarre. A lancer : sudo systemctl restart {SERVICE}")
        return 1
    print("PLAFOND_COUCHE_ANNULE : le plafond repasse par la couche commune des modules (desarmee : il ne bloque plus).")
    return 0


def installer():
    if not os.path.isfile(PRINCIPAL):
        print(f"ARRET : {PRINCIPAL} introuvable. Rien n'a ete change.")
        return 1
    try:
        with open(MODULE, encoding="utf-8") as f:
            module_ok = f'COUCHE = "{COUCHE}"' in f.read()
    except Exception:
        module_ok = False
    if not module_ok:
        print("ARRET : plugins/plafond_creux.py est absent ou ancien (il ne declare pas sa couche). Rien n'a ete change.")
        return 1
    armee = _couche_armee()
    if armee is None:
        print("ARRET : l'entonnoir du serveur ne repond pas (entonnoir.armee). Rien n'a ete change.")
        return 1
    if armee is False:
        print(f"ARRET : la couche {COUCHE} est coupee (ENTONNOIR_{COUCHE.upper()}=0 dans .env ?). Rien n'a ete change.")
        return 1

    with open(PRINCIPAL, encoding="utf-8") as f:
        texte = f.read()
    nouveau, etat = corriger(texte)
    if etat == "deja":
        print("paper_trading.py lit deja la couche du module : rien a changer dans le fichier.")
    elif etat != "pose":
        print(f"ARRET : {etat}. Rien n'a ete change.")
        return 1
    else:
        os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
        if os.path.isfile(SAUVEGARDE):
            shutil.copy2(SAUVEGARDE, SAUVEGARDE + time.strftime(".%Y%m%d_%H%M%S"))
        shutil.copy2(PRINCIPAL, SAUVEGARDE)
        essai = PRINCIPAL + ".essai_plafond.py"
        with open(essai, "w", encoding="utf-8") as f:
            f.write(nouveau)
        if not _compile(essai):
            os.remove(essai)
            print("ARRET : la version corrigee ne se compile pas. Rien n'a ete change.")
            return 1
        shutil.copymode(PRINCIPAL, essai)
        os.replace(essai, PRINCIPAL)
        print("paper_trading.py : 1 ligne changee (ancienne version gardee dans sauvegardes/plafond_couche/).")
        reparti = _redemarrer()
        if reparti is False:
            shutil.copy2(SAUVEGARDE, PRINCIPAL)
            subprocess.run(["sudo", "-n", "systemctl", "restart", SERVICE], timeout=120)
            time.sleep(5)
            print("RETOUR ARRIERE : le bot ne repartait pas avec la correction, l'ancienne version a ete remise"
                  + (" et il tourne." if _actif() else f". ATTENTION : il ne tourne pas (sudo systemctl status {SERVICE})."))
            return 1
        if reparti:
            print(f"{SERVICE} redemarre et en marche.")
    print(f"PLAFOND_COUCHE_POSEE : le plafond a sa propre couche ({COUCHE}), armee. Il bloque le 3e achat de creux.")
    print("Les autres modules restent sur la couche commune, dans l'etat ou ils etaient.")
    return 0


if __name__ == "__main__":
    sys.exit(annuler() if (len(sys.argv) > 1 and sys.argv[1] == "annuler") else installer())
