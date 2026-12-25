#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
places_hebdo.py — le nombre de places de la strategie hausse_hebdo (25/12/2026).

LA DEMANDE (25/12/2026) : « On pourrait faire 20 places pour hausse_hebdo, je valide la garde de baisse et a chaque trade
gagne ouvre encore 10 places en plus il faut 5 trade gagnant pour ouvrir les places ».

LA REGLE
  places = HEBDO_PLACES + HEBDO_PLACES_PAS x (trades hausse_hebdo gagnants // HEBDO_PLACES_GAGNANTS), au plus HEBDO_PLACES_MAX.
  Avec les reglages poses : 20 places, puis 10 de plus a chaque serie de 5 trades gagnants, 80 au plus.
  Un trade gagnant = une position hausse_hebdo entierement fermee dont le total (ventes partielles comprises, frais
  deduits) est positif, fermee a partir de HEBDO_PLACES_DEPUIS. Les places gagnees ne se perdent pas.

CE QUE CELA REMPLACE, POUR hausse_hebdo SEULEMENT (les autres strategies gardent tous leurs plafonds)
  - registre : « 1 a 4 positions en probation »                 -> le nombre de places ;
  - bot      : « 5 positions au plus, toutes strategies »        -> le nombre de places ;
  - porte    : chaleur (4 positions, risque ouvert <= 2 % du capital) -> le nombre de places ;
  - porte    : garde de baisse, partie « 2 positions sous la moyenne du bitcoin » -> le nombre de places.
CE QUI RESTE, POUR hausse_hebdo AUSSI
  - garde de baisse, partie « plus d'achat apres 2 stops en 24 h » ; 200 EUR de liquidites ; 6 ouvertures par jour ;
    une ouverture par cycle ; un essai par crypto par 7 jours ; perte au stop d'un trade <= 1 % du capital ;
    protection du capital, coupe-circuit, filtres de la porte (flux, liquidite, regime...).

HEBDO_PLACES absent ou a 0 : ce module ne change rien (les anciens plafonds jouent). Aucun appel reseau, aucun ordre.
Voir : python3 places_hebdo.py
"""
import json
import os
import sys

DOSSIER = os.path.dirname(os.path.abspath(__file__))
PORTEFEUILLE = os.path.join(DOSSIER, "paper_trading.json")
STRATEGIE = "hausse_hebdo"


def _reglage(nom, defaut):
    try:
        from config_env import lire
        v = lire(nom, defaut)
    except Exception:
        v = os.getenv(nom, defaut)
    return defaut if v is None or str(v).strip() == "" else str(v).strip()


def _entier(nom, defaut, mini, maxi):
    try:
        return max(mini, min(maxi, int(float(_reglage(nom, str(defaut))))))
    except Exception:
        return defaut


def base():
    """Places de depart. 0 = regle coupee."""
    return _entier("HEBDO_PLACES", 0, 0, 200)


def pas():
    return _entier("HEBDO_PLACES_PAS", 10, 0, 200)


def gagnants_par_palier():
    return _entier("HEBDO_PLACES_GAGNANTS", 5, 1, 1000)


def plafond():
    """Jamais plus que cela, quels que soient les gains : (1 000 - 200 EUR de liquidites) / 10 EUR par position = 80."""
    return _entier("HEBDO_PLACES_MAX", 80, 1, 200)


def depuis():
    """Date 'AAAA-MM-JJ HH:MM' a partir de laquelle un trade ferme compte. Vide : tous comptent."""
    return _reglage("HEBDO_PLACES_DEPUIS", "").replace("T", " ")[:16]


def actif():
    return base() > 0


def concerne(strategie):
    return actif() and str(strategie or "").strip().lower() == STRATEGIE


def _portefeuille(pf=None):
    if isinstance(pf, dict):
        return pf
    try:
        with open(PORTEFEUILLE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _est_hebdo(t):
    return str((t or {}).get("strategie") or "").strip().lower() == STRATEGIE


def _nombre(x):
    try:
        return float(x or 0)
    except Exception:
        return 0.0


def ouvertes(pf=None):
    return sum(1 for p in (_portefeuille(pf).get("positions") or []) if _est_hebdo(p))


def gagnants(pf=None):
    """Nombre de positions hausse_hebdo entierement fermees, gagnantes, depuis HEBDO_PLACES_DEPUIS.
    « historique » ne contient que les fermetures completes ; « trades_fermes » contient aussi les ventes partielles :
    le gain d'une position est la somme de toutes ses lignes (meme crypto, meme date d'ouverture)."""
    pf = _portefeuille(pf)
    limite = depuis()
    finales = {}
    for t in pf.get("historique") or []:
        if not isinstance(t, dict) or not _est_hebdo(t):
            continue
        if limite and str(t.get("date_fermeture") or "")[:16] < limite:
            continue
        finales[(t.get("symbole"), str(t.get("date_ouverture") or ""))] = _nombre(t.get("gain_eur"))
    if not finales:
        return 0
    totaux, vues = {}, set()
    for t in pf.get("trades_fermes") or []:
        if not isinstance(t, dict) or not _est_hebdo(t):
            continue
        cle = (t.get("symbole"), str(t.get("date_ouverture") or ""))
        if cle in finales:
            totaux[cle] = totaux.get(cle, 0.0) + _nombre(t.get("gain_eur"))
            vues.add(cle)
    return sum(1 for cle, g in finales.items() if (totaux[cle] if cle in vues else g) > 0)


def places(pf=None):
    """Nombre de positions hausse_hebdo permises a la fois. 0 si la regle est coupee."""
    b = base()
    if b <= 0:
        return 0
    return max(1, min(plafond(), b + pas() * (gagnants(pf) // gagnants_par_palier())))


def verdict(pf=None):
    """{'places', 'ouvertes', 'gagnants', 'ok', 'raison'} pour un nouvel achat hausse_hebdo."""
    pf = _portefeuille(pf)
    n, p, g = ouvertes(pf), places(pf), gagnants(pf)
    ok = n < p
    raison = "" if ok else "places hausse_hebdo: deja %d positions ouvertes (max %d ; +%d tous les %d trades gagnants, %d gagnes)" % (
        n, p, pas(), gagnants_par_palier(), g)
    return {"places": p, "ouvertes": n, "gagnants": g, "ok": ok, "raison": raison}


def texte_etat(pf=None):
    if not actif():
        return "Places hausse_hebdo : regle coupee (HEBDO_PLACES absent ou a 0). Les anciens plafonds jouent."
    v = verdict(pf)
    par = gagnants_par_palier()
    reste = par - v["gagnants"] % par
    lignes = ["Places hausse_hebdo : %d (depart %d, +%d tous les %d trades gagnants, %d au plus)" % (v["places"], base(), pas(), par, plafond()),
              "Positions hausse_hebdo ouvertes : %d sur %d" % (v["ouvertes"], v["places"]),
              "Trades gagnants comptes%s : %d" % ((" depuis le " + depuis()) if depuis() else "", v["gagnants"])]
    if v["places"] < plafond() and pas() > 0:
        lignes.append("Prochaines places : encore %d trade%s gagnant%s" % (reste, "s" if reste > 1 else "", "s" if reste > 1 else ""))
    else:
        lignes.append("Plafond atteint : plus de place ajoutee.")
    lignes.append("Ces places ne valent que pour hausse_hebdo. Elles ne promettent aucun gain.")
    return "\n".join(lignes)


if __name__ == "__main__":
    print(texte_etat())
    sys.exit(0)
