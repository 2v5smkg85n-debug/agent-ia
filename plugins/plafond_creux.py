# -*- coding: utf-8 -*-
"""plafond_creux.py — plafond d'achats de creux ouverts en meme temps (6/12/2026).

Pourquoi : le 24/11/2026 le bot a ouvert 7 achats de creux (rsi_oversold) dans un marche qui baissait toute la journee,
dont 4 en meme temps avant le premier stop : 7 stops, -16,13 EUR. Plusieurs achats de creux ouverts ensemble sont le
meme pari repete. Rejeu sur les 107 lignes du journal (96 positions, 18/10 -> 3/12/2026) :
  - plafond 1 : 10 positions evitees dont 4 gagnantes, +12,50 EUR le 24/11, -5,16 EUR les autres jours ;
  - plafond 2 :  4 positions evitees, 0 gagnante, +9,51 EUR le 24/11, jamais declenche un autre jour ;
  - plafond 3 :  2 positions evitees, +5,48 EUR le 24/11.
Reserve : tout le benefice mesure vient d'une seule journee ; c'est une limite de risque, pas une promesse de gain.

Regle : un nouvel achat de creux est refuse tant que PLAFOND_CREUX positions de la meme famille sont deja ouvertes.
Les autres strategies ne sont jamais touchees. Rien n'est ferme, rien n'est modifie : seulement un veto a l'entree.

Reglages (.env, relu a chaque appel, sans redemarrage) :
  PLAFOND_CREUX=2                        # 0 = regle coupee
  PLAFOND_CREUX_STRATEGIES=rsi_oversold  # familles comptees, separees par des virgules
Retour arriere : PLAFOND_CREUX=0 dans .env, ou supprimer ce fichier.

Hook : hook_entree(pf, signal) -> (autorise, raison), appele par paper_trading.ouvrir_position.

Couche de l'entonnoir : "plafond_creux" (COUCHE ci-dessous), separee de la couche commune "plugin". Sans cela le plafond
ne bloquait rien : la couche "plugin" est desarmee sur le VPS a cause des trois autres modules (mesuree nuisible), et un
refus de module y est seulement note. Avec sa propre couche, le plafond bloque, et l'entonnoir continue de le mesurer
comme les autres filtres (il le desarmerait s'il le mesurait nuisible). Forcer : ENTONNOIR_PLAFOND_CREUX=1 (toujours
bloquant) ou =0 (jamais) dans .env. La ligne de paper_trading.py qui lit COUCHE est posee par installer_plafond_couche.py.
Aucun acces reseau, aucune ecriture disque.
Etat : python3 plugins/plafond_creux.py
"""
import os

_DOSSIER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COUCHE = "plafond_creux"
PLAFOND_DEFAUT = 2
STRATEGIES_DEFAUT = "rsi_oversold"


def _reglage(nom, defaut):
    """Valeur du .env (relu a chaque appel), sinon variable d'environnement, sinon defaut."""
    try:
        with open(os.path.join(_DOSSIER, ".env"), encoding="utf-8") as f:
            for ligne in f:
                ligne = ligne.strip()
                if ligne.startswith(nom + "="):
                    return ligne.split("=", 1)[1].split("#", 1)[0].strip().strip('"').strip("'")
    except Exception:
        pass
    return os.getenv(nom, str(defaut))


def plafond():
    try:
        return max(0, int(float(_reglage("PLAFOND_CREUX", PLAFOND_DEFAUT))))
    except Exception:
        return PLAFOND_DEFAUT


def _familles():
    brut = str(_reglage("PLAFOND_CREUX_STRATEGIES", STRATEGIES_DEFAUT) or STRATEGIES_DEFAUT)
    return [m.strip().lower() for m in brut.split(",") if m.strip()] or [STRATEGIES_DEFAUT]


def est_creux(objet):
    """Vrai si le signal ou la position vient d'une strategie d'achat de creux."""
    try:
        nom = str(objet.get("strategie") or objet.get("source") or "").lower()
    except Exception:
        return False
    return any(m in nom for m in _familles())


def creux_ouverts(pf):
    try:
        positions = pf.get("positions") or []
        if isinstance(positions, dict):
            positions = list(positions.values())
        return [p for p in positions if isinstance(p, dict) and est_creux(p)]
    except Exception:
        return []


def hook_entree(pf, signal):
    n = plafond()
    if n <= 0 or not est_creux(signal):
        return True, ""
    ouverts = creux_ouverts(pf)
    if len(ouverts) >= n:
        noms = ", ".join(str(p.get("symbole", "?")).replace("USDT", "") for p in ouverts)
        return False, f"plafond de {n} achats de creux ouverts ensemble atteint ({noms})"
    return True, ""


def self_test():
    creux = {"symbole": "AUSDT", "strategie": "rsi_oversold"}
    autre = {"symbole": "BUSDT", "strategie": "volume_spike"}
    pf0 = {"positions": []}
    pf1 = {"positions": [dict(creux)]}
    pf2 = {"positions": [dict(creux), dict(creux, symbole="CUSDT"), dict(autre)]}
    n = plafond()
    if n <= 0:
        return hook_entree(pf2, creux)[0] is True
    if n != 2:
        return hook_entree(pf0, creux)[0] is True and hook_entree(pf2, autre)[0] is True
    return (hook_entree(pf0, creux)[0] is True and hook_entree(pf1, creux)[0] is True
            and hook_entree(pf2, creux)[0] is False and hook_entree(pf2, autre)[0] is True)


if __name__ == "__main__":
    import json
    n = plafond()
    print(f"Plafond d'achats de creux ouverts ensemble : {n if n > 0 else 'coupe (0)'} | familles : {', '.join(_familles())}")
    try:
        with open(os.path.join(_DOSSIER, "paper_trading.json"), encoding="utf-8") as f:
            pf = json.load(f)
    except Exception as e:
        pf = {"positions": []}
        print(f"Journal illisible ({e}) : controle fait sur un portefeuille vide")
    tous = pf.get("positions") or []
    ouverts = creux_ouverts(pf)
    print(f"Positions ouvertes : {len(tous)} | dont achats de creux : {len(ouverts)}"
          + (" (" + ", ".join(str(p.get('symbole', '?')).replace('USDT', '') for p in ouverts) + ")" if ouverts else ""))
    ok, raison = hook_entree(pf, {"symbole": "TESTUSDT", "strategie": "rsi_oversold"})
    print("Un nouvel achat de creux maintenant : " + ("autorise" if ok else "refuse — " + raison))
    print("Controle interne : " + ("ok" if self_test() else "ECHEC"))
