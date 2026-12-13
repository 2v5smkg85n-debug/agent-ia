#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agents_mille_donnees.py — les donnees que les 1000 agents n'avaient pas (13/12/2026).

Trois releves, tous publics, sans cle, par le seul module du depot qui parle a Kraken (source_kraken.py) :
  1. ECARTS     l'ecart entre le prix vendeur et le prix acheteur des 32 cryptos du bot, une demande par tour. Les
                agents achetaient « a l'ouverture de la bougie » sans compter cet ecart : il est maintenant mesure
                et retire par le contradicteur des frais.
  2. EXTERNES   contrat perpetuel Bitcoin de Kraken Futures : positions ouvertes (un point par jour depuis mars
                2023) et financement (un point par heure, un an d'historique), relus toutes les 6 heures.
  3. UNIVERS    les bougies d'un jour de toutes les cryptos cotees en dollars chez Kraken, y compris celles qui ont
                ete retirees de la cote (un classement fait sur les seules survivantes se flatte). Posees une fois
                depuis l'archive publique de Kraken (« poser », environ 16 Mo lus), puis tenues a jour par petits
                paquets a chaque tour. Monnaies stables, devises et jetons adosses a un autre actif sont ecartes.

Il n'ecrit que dans agents_mille_etat/ ; il ne lit ni ne touche aucun fichier du bot ; aucun ordre, aucun droit
d'ouvrir. Bibliotheque standard seulement.

  python3 agents_mille_donnees.py poser     # pose l'univers large depuis l'archive (5 a 10 minutes)
  python3 agents_mille_donnees.py releve    # un releve tout de suite (ecarts, contrats a terme, 40 cryptos de l'univers)
  python3 agents_mille_donnees.py etat      # ce qui est garde
"""
import calendar
import os
import re
import sys
import time

import agents_mille as A
import agents_mille_calculs as K
import agents_mille_metiers as MT

FUTURES = "https://futures.kraken.com/"
URL_POSITIONS = FUTURES + "api/charts/v1/analytics/PF_XBTUSD/open-interest?interval=86400&since=%d"
URL_FINANCEMENT = FUTURES + "derivatives/api/v4/historicalfundingrates?symbol=PF_XBTUSD"
DEBUT_POSITIONS = calendar.timegm((2023, 3, 1, 0, 0, 0))
JOUR = 86400

ECARTS_GARDES = 24 * 45            # releves gardes (un par tour : environ 45 jours)
EXTERNES_AGE_S = 6 * 3600
UNIVERS_PAR_TOUR = int(os.environ.get("AGENTS_UNIVERS_PAR_TOUR", "40"))
UNIVERS_AGE_S = 20 * 3600          # une crypto de l'univers n'est pas redemandee avant 20 heures
UNIVERS_AGE_MORTE_S = 7 * JOUR     # ... ni avant 7 jours si Kraken ne la connait plus
UNIVERS_JOURS_MAX = 3000
PANNES_DE_SUITE = 5
DEBUT_ECARTE_J = 7                 # premiere semaine de cotation ecartee : prix aberrants, presque sans echange
ALIAS = {"XBT": "BTC", "XDG": "DOGE"}
# Ecartes du classement : monnaies stables, devises, or et uranium en jeton, jetons adosses a une autre crypto.
EXCLUS = set("""AUD EUR GBP CAD CHF JPY DAI USDT USDC USDD USDE USDG USDGO USDPT USDQ USDR USDSM USDS USDUC USD1 USAT
USTABLES UST TUSD PYUSD RLUSD EURC EUROP EURQ EURR EURT EURCV AUSD AUDX OUSD FIDD SOFID BRL1 MXNB QCAD TGBP MIM APXUSD
PAXG XAUT XU3O8 WBTC TBTC CMETH METH LSETH LSSOL JITOSOL MSOL XBTA XBTPY ETHPY WETH STETH WSTETH""".split())


def _base_archive(nom):
    m = re.fullmatch(r"([A-Z0-9]+)USD_1440\.csv", nom)
    return m.group(1) if m else None


def _nom(base):
    return ALIAS.get(base, base)


def _source(source=None):
    return source or A._source()


# ------------------------------------------------------------------ 1. ecarts achat-vente
def _fichier_ecarts():
    return A._chemin("ecarts.json")


def lire_ecarts():
    d = A._lire_json(_fichier_ecarts(), None)
    return d if isinstance(d, dict) and isinstance(d.get("r"), list) else {"r": []}


def relever_ecarts(source=None, maintenant=None):
    """Une demande pour les 32 cryptos. Rend {crypto: ecart en % du prix milieu} (vide si Kraken ne repond pas)."""
    sk = _source(source)
    now = time.time() if maintenant is None else maintenant
    if sk is None:
        return {}
    alts, demande = {}, []
    for sym, _ in MT.PAIRES:
        try:
            p = sk.paire(sym)
        except Exception:
            p = None
        if p:
            alts[p["alt"]] = alts[p["nom"]] = sym
            demande.append(p["alt"])
    if not demande:
        return {}
    try:
        r = sk._public("Ticker", pair=",".join(demande))
    except Exception:
        r = None
    out = {}
    for nom, t in (r or {}).items():
        try:
            a, b = float(t["a"][0]), float(t["b"][0])
            sym = alts.get(nom)
            if sym and a > 0 and b > 0 and a >= b:
                out[sym] = round((a - b) / ((a + b) / 2.0) * 100.0, 4)
        except Exception:
            continue
    if out:
        d = lire_ecarts()
        d["r"] = (d["r"] + [[round(now), out]])[-ECARTS_GARDES:]
        A._ecrire_json(_fichier_ecarts(), d)
    return out


def ecarts_habituels(jours=7, maintenant=None, minimum=6):
    """{crypto: ecart median en % sur les `jours` derniers jours} pour les cryptos relevees au moins `minimum` fois."""
    now = time.time() if maintenant is None else maintenant
    par = {}
    for t, e in lire_ecarts()["r"]:
        if now - t <= jours * JOUR:
            for sym, x in e.items():
                par.setdefault(sym, []).append(x)
    out = {}
    for sym, x in par.items():
        if len(x) >= minimum:
            x.sort()
            out[sym] = x[len(x) // 2]
    return out


# ------------------------------------------------------------------ 2. contrats a terme
def _fichier_externe(nom):
    return A._chemin("externes", nom + ".json")


def lire_externes():
    """{"oi": [[jour, positions ouvertes a la cloture]], "fin": [[heure, taux horaire]]} : ce que lisent les agents."""
    out = {}
    for cle, nom in (("oi", "positions_ouvertes"), ("fin", "financement")):
        d = A._lire_json(_fichier_externe(nom), None)
        out[cle] = d["b"] if isinstance(d, dict) and isinstance(d.get("b"), list) else []
    return out


def _fusion(fichier, nouveaux, now):
    d = A._lire_json(fichier, None)
    anciens = d["b"] if isinstance(d, dict) and isinstance(d.get("b"), list) else []
    tout = {int(x[0]): float(x[1]) for x in anciens}
    tout.update({int(t): float(v) for t, v in nouveaux})
    lignes = [[t, tout[t]] for t in sorted(tout)]
    A._ecrire_json(fichier, {"maj": now, "b": lignes})
    return len(lignes) - len(anciens)


def relever_externes(source=None, maintenant=None, force=False):
    """Positions ouvertes et financement du contrat Bitcoin. Rend {'oi': ajoutes, 'fin': ajoutes} ; None par cle si
    Kraken Futures n'a pas repondu (les anciennes valeurs restent). Jours et heures termines seulement."""
    sk = _source(source)
    now = time.time() if maintenant is None else maintenant
    bilan = {"oi": None, "fin": None}
    appel = getattr(sk, "_appel", None)
    if appel is None:
        return bilan
    d = A._lire_json(_fichier_externe("positions_ouvertes"), None) or {}
    if force or now - float(d.get("maj") or 0) >= EXTERNES_AGE_S:
        dernier = d["b"][-1][0] if d.get("b") else DEBUT_POSITIONS
        try:
            r = (appel(URL_POSITIONS % max(DEBUT_POSITIONS, dernier - 5 * JOUR)) or {}).get("result") or {}
            lignes = [(int(t), float(v[3])) for t, v in zip(r.get("timestamp") or [], r.get("data") or [])
                      if int(t) % JOUR == 0 and int(t) + JOUR <= now and float(v[3]) > 0]
        except Exception:
            lignes = []
        if lignes:
            bilan["oi"] = _fusion(_fichier_externe("positions_ouvertes"), lignes, now)
    d = A._lire_json(_fichier_externe("financement"), None) or {}
    if force or now - float(d.get("maj") or 0) >= EXTERNES_AGE_S:
        try:
            r = (appel(URL_FINANCEMENT) or {}).get("rates") or []
            lignes = []
            for e in r:
                t = calendar.timegm(time.strptime(str(e["timestamp"])[:19], "%Y-%m-%dT%H:%M:%S"))
                if t + 3600 <= now:
                    lignes.append((t, float(e["relativeFundingRate"])))
        except Exception:
            lignes = []
        if lignes:
            bilan["fin"] = _fusion(_fichier_externe("financement"), lignes, now)
    return bilan


# ------------------------------------------------------------------ 3. univers large
def _dossier_univers():
    return A._chemin("univers")


def _fichier_univers(base):
    return A._chemin("univers", base + ".json")


def lire_index():
    d = A._lire_json(A._chemin("univers", "index.json"), None)
    return d if isinstance(d, dict) else {}


def _ecrire_index(index):
    A._ecrire_json(A._chemin("univers", "index.json"), index)


def _stable(lignes):
    """Vrai si le prix reste colle a 1 dollar (monnaie stable non listee dans EXCLUS)."""
    c = [x[2] for x in lignes[-400:]]
    return len(c) >= 30 and sum(1 for v in c if abs(v - 1.0) <= 0.03) >= 0.9 * len(c)


def _lignes_archive(texte):
    """CSV de l'archive (instant, ouverture, haut, bas, cloture, volume, nombre) -> [[jour, ouverture, cloture,
    volume en dollars]], premiere semaine ecartee."""
    out = {}
    for ligne in texte.splitlines():
        r = ligne.split(",")
        try:
            t, o, h, l, c, v = int(float(r[0])), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
        except Exception:
            continue
        if t % JOUR or min(o, h, l, c) <= 0 or v < 0 or h < l:
            continue
        out[t] = [t, o, c, round(v * c, 2)]
    ts = sorted(out)
    if not ts:
        return []
    return [out[t] for t in ts if t >= ts[0] + DEBUT_ECARTE_J * JOUR]


def poser_univers(dire=print, archive=None):
    """Pose l'univers large depuis l'archive de Kraken. Ne touche pas une crypto deja posee et plus longue.
    Rend 0 si des cryptos ont ete posees, 1 sinon."""
    t0 = time.time()
    try:
        if archive is None:
            import agents_mille_archive
            archive = agents_mille_archive.ouvrir_archive()
        noms = [n for n in archive.namelist() if _base_archive(n)]
    except Exception as e:
        dire("ARRET : l'archive Kraken ne repond pas (%s). Rien n'a ete change." % str(e)[:120])
        return 1
    index, poses, ecartes = lire_index(), 0, 0
    for k, nom in enumerate(sorted(noms)):
        brut = _base_archive(nom)
        base = _nom(brut)
        if brut in EXCLUS or base in EXCLUS:
            ecartes += 1
            continue
        try:
            lignes = _lignes_archive(archive.read(nom).decode("utf-8", "replace"))
        except Exception as e:
            dire("  %s : illisible (%s)" % (nom, str(e)[:60]))
            continue
        if len(lignes) < 30 or _stable(lignes):
            ecartes += 1
            continue
        ancien = A._lire_json(_fichier_univers(base), None) or {}
        fusion = {x[0]: x for x in lignes}
        fusion.update({x[0]: x for x in ancien.get("b") or []})          # le direct deja releve gagne
        garde = [fusion[t] for t in sorted(fusion)][-UNIVERS_JOURS_MAX:]
        A._ecrire_json(_fichier_univers(base), {"maj": float(ancien.get("maj") or 0), "b": garde})
        index[base] = {"n": len(garde), "t": garde[-1][0], "maj": float(ancien.get("maj") or 0),
                       "echecs": int((index.get(base) or {}).get("echecs") or 0)}
        poses += 1
        if (k + 1) % 100 == 0:
            dire("  %d fichiers lus sur %d..." % (k + 1, len(noms)))
            _ecrire_index(index)
    _ecrire_index(index)
    dire("Univers large : %d cryptos posees, %d ecartees (monnaies stables, devises, jetons adosses, moins de 30 jours), en %d s."
         % (poses, ecartes, time.time() - t0))
    dire("UNIVERS_POSE : %d cryptos." % poses if poses else "UNIVERS_NON_POSE.")
    return 0 if poses else 1


def _nouvelles_cotations(sk, index):
    """Les cryptos cotees en dollars que l'univers ne connait pas encore : elles entrent avec zero bougie."""
    try:
        paires = sk._paires()
    except Exception:
        return 0
    ajout = 0
    for sym, p in (paires or {}).items():
        base = sym[:-4] if sym.endswith("USDT") else None
        if not base or base in EXCLUS or not re.fullmatch(r"[A-Z0-9]+", base) or base in index:
            continue
        index[base] = {"n": 0, "t": 0, "maj": 0.0, "echecs": 0, "alt": p.get("alt")}
        ajout += 1
    return ajout


def relever_univers(source=None, maintenant=None, dormir=time.sleep, combien=None):
    """Met a jour les `combien` cryptos de l'univers les plus anciennement relevees. Rend {'demandes', 'mises_a_jour',
    'inconnues', 'nouvelles', 'arret'}. Ne fait rien tant que l'univers n'a pas ete pose."""
    bilan = {"demandes": 0, "mises_a_jour": 0, "inconnues": 0, "nouvelles": 0, "arret": None}
    sk = _source(source)
    index = lire_index()
    if sk is None or not index:
        return bilan
    now = time.time() if maintenant is None else maintenant
    bilan["nouvelles"] = _nouvelles_cotations(sk, index)
    file_ = sorted((b for b, e in index.items()
                    if now - float(e.get("maj") or 0) >= (UNIVERS_AGE_MORTE_S if int(e.get("echecs") or 0) >= 3 else UNIVERS_AGE_S)),
                   key=lambda b: (float(index[b].get("maj") or 0), b))[:UNIVERS_PAR_TOUR if combien is None else combien]
    attente, suite = [], 0                                  # echecs pas encore ecrits : panne ou crypto retiree ?
    for base in file_:
        e = index[base]
        try:
            connue = sk.paire(base + "USDT")
        except Exception:
            connue = None
        alt = (connue or {}).get("alt") or e.get("alt") or ({v: k for k, v in ALIAS.items()}.get(base, base) + "USD")
        try:
            r = sk._public("OHLC", pair=alt, interval=1440)
        except Exception:
            r = None
        bilan["demandes"] += 1
        dormir(A.PAUSE_S)
        frais = []
        if isinstance(r, dict):
            for b in next((v for k, v in r.items() if k != "last"), []):
                try:
                    t, o, c, v = int(b[0]), float(b[1]), float(b[4]), float(b[6])
                    if t % JOUR == 0 and t + JOUR <= now and o > 0 and c > 0:
                        frais.append([t, o, c, round(v * c, 2)])
                except Exception:
                    continue
        if not frais:
            attente.append(base)
            suite += 1
            if suite >= PANNES_DE_SUITE:
                bilan["arret"] = "Kraken ne répond pas : univers large reporté au prochain tour"
                attente = []
                break
            continue
        suite = 0
        for b in attente:                                   # Kraken repond : ces cryptos-la sont vraiment inconnues
            index[b]["maj"], index[b]["echecs"] = now, int(index[b].get("echecs") or 0) + 1
            bilan["inconnues"] += 1
        attente = []
        ancien = A._lire_json(_fichier_univers(base), None) or {}
        fusion = {x[0]: x for x in ancien.get("b") or []}
        fusion.update({x[0]: x for x in frais})
        garde = [fusion[t] for t in sorted(fusion)]
        if not ancien.get("b"):                             # nouvelle cotation : premiere semaine ecartee
            garde = [x for x in garde if x[0] >= garde[0][0] + DEBUT_ECARTE_J * JOUR]
        garde = garde[-UNIVERS_JOURS_MAX:]
        if garde:
            A._ecrire_json(_fichier_univers(base), {"maj": now, "b": garde})
        e.update({"n": len(garde), "t": garde[-1][0] if garde else 0, "maj": now, "echecs": 0})
        bilan["mises_a_jour"] += 1
    for b in attente:                                       # fin de file sans panne generale : inconnues aussi
        if bilan["mises_a_jour"]:
            index[b]["maj"], index[b]["echecs"] = now, int(index[b].get("echecs") or 0) + 1
            bilan["inconnues"] += 1
    _ecrire_index(index)
    return bilan


def charger_univers():
    """{crypto: Feuille} : ce que lisent les agents du classement large (au moins 60 jours de bougies)."""
    out = {}
    for base, e in lire_index().items():
        if int(e.get("n") or 0) < 60:
            continue
        d = A._lire_json(_fichier_univers(base), None)
        if isinstance(d, dict) and len(d.get("b") or []) >= 60 and not _stable(d["b"]):
            out[base] = K.Feuille(base, d["b"])
    return out


# ------------------------------------------------------------------ empreintes (pour le cache du tour)
def empreinte_univers():
    """[cryptos utilisables, dernier jour connu]. Ne change qu'une fois par jour (ou a l'arrivee d'une crypto) : les
    agents du classement tiennent leurs positions au moins 7 jours, un dernier jour incomplet ne change aucun cas."""
    index = lire_index()
    return [sum(1 for e in index.values() if int(e.get("n") or 0) >= 60), max([int(e.get("t") or 0) for e in index.values()] or [0])]


def empreinte_externes():
    """[jours de positions ouvertes, dernier jour, dernier jour entier de financement]."""
    E = lire_externes()
    return [len(E["oi"]), E["oi"][-1][0] if E["oi"] else 0, (E["fin"][-1][0] + 3600) // JOUR if E["fin"] else 0]


# ------------------------------------------------------------------ releve complet, etat
def relever(dire=None, source=None, maintenant=None, dormir=time.sleep):
    """Les trois releves, a la suite. Ne leve jamais : une panne laisse les anciennes valeurs."""
    bilan = {}
    for nom, faire in (("ecarts", lambda: len(relever_ecarts(source, maintenant))),
                       ("externes", lambda: relever_externes(source, maintenant)),
                       ("univers", lambda: relever_univers(source, maintenant, dormir))):
        try:
            bilan[nom] = faire()
        except Exception as e:
            bilan[nom] = "erreur : %s" % type(e).__name__
    if dire:
        u = bilan.get("univers")
        x = bilan.get("externes")
        if isinstance(x, dict):                           # None = pas redemande (deja releve il y a moins de 6 heures)
            x = " et ".join("%s points de %s" % (x[k], nom) for k, nom in (("oi", "positions ouvertes"), ("fin", "financement"))
                            if x.get(k) is not None) or "déjà à jour"
        dire("Relevés : écart achat-vente de %s cryptos ; contrat à terme Bitcoin : %s ; univers large %s."
             % (bilan.get("ecarts"), x,
                ("%d mises à jour sur %d demandes" % (u["mises_a_jour"], u["demandes"])) if isinstance(u, dict) else u))
    return bilan


def etat(dire=print):
    e = ecarts_habituels()
    n = len(lire_ecarts()["r"])
    dire("Écart achat-vente : %d relevés gardés ; écart médian sur 7 jours connu pour %d cryptos." % (n, len(e)))
    if e:
        tri = sorted(e.items(), key=lambda x: -x[1])
        dire("  les plus larges : " + ", ".join("%s %.2f %%" % (MT.NOMS.get(s, s), x) for s, x in tri[:5]))
    E = lire_externes()
    for cle, nom in (("oi", "Positions ouvertes (contrat Bitcoin)"), ("fin", "Financement (contrat Bitcoin)")):
        if E[cle]:
            dire("%s : %d points, du %s au %s." % (nom, len(E[cle]), A._date(E[cle][0][0], "%d/%m/%Y"), A._date(E[cle][-1][0], "%d/%m/%Y")))
        else:
            dire("%s : pas encore relevé." % nom)
    index = lire_index()
    if not index:
        dire("Univers large : pas encore posé (python3 agents_mille_donnees.py poser).")
        return 0
    now = time.time()
    vivantes = sum(1 for x in index.values() if now - int(x.get("t") or 0) <= 3 * JOUR)
    dire("Univers large : %d cryptos gardées, dont %d avec une bougie de moins de 3 jours ; %d ne sont plus connues de Kraken."
         % (len(index), vivantes, sum(1 for x in index.values() if int(x.get("echecs") or 0) >= 3)))
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "etat"
    if cmd == "poser":
        return poser_univers()
    if cmd == "releve":
        relever(dire=print)
        return 0
    if cmd == "etat":
        return etat()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
