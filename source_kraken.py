#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
source_kraken.py — donnees de marche publiques de Kraken pour le bot a blanc, a la place de Binance (01/12/2026).

Pourquoi : le bot ne doit plus passer par Binance. Tout ce qui lui etait demande (bougies, prix, resume 24 h,
financement des contrats) existe chez Kraken en acces public, sans cle. Ce fichier rend les memes formes de reponse
que Binance pour que les modules appelants n'aient qu'une ligne a changer.

Ce que ca change par rapport a Binance, a savoir :
- les prix sont en dollars (paires .../USD de Kraken) la ou Binance donnait des USDT : ecart de l'ordre de 0,1 % ;
- Kraken ne rend que les 720 dernieres bougies d'un intervalle (Binance : 1000, avec pagination) ;
- le resume 24 h est recalcule sur les 24 dernieres bougies d'une heure : il est juste a une heure pres ;
- une monnaie que Kraken ne cote pas en dollars rend une reponse vide : l'appelant passe a sa source suivante.

Politesse envers Kraken (le module reel tourne sur la meme adresse IP) : un appel a la fois, un espace minimal entre
deux appels, des reponses gardees en memoire, et une minute de silence des que Kraken dit « trop de demandes ».
Les bougies sont lues sur les paires en dollars alors que le module reel lit les paires en euros : Kraken compte les
appels de bougies par paire, les deux ne se marchent donc pas dessus.

Bibliotheque standard seule. Ne passe aucun ordre, ne lit aucune cle.
"""
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.kraken.com/0/public/"
API_CONTRATS = "https://futures.kraken.com/derivatives/api/v3/tickers/"

INTERVALLES = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440, "1w": 10080}
MAX_BOUGIES = 720
ESPACEMENT_S = 0.35          # entre deux appels, quel que soit le module qui demande
RECUL_S = 60.0               # silence apres « trop de demandes » ou plusieurs pannes de suite
PANNES_AVANT_RECUL = 3
TTL_PAIRES_S = 24 * 3600.0
TTL_PAIRES_ECHEC_S = 300.0
TTL_PRIX_S = 10.0
TTL_VIDE_S = 30.0            # une reponse vide n'est pas redemandee tout de suite
TTL_FINANCEMENT_S = 300.0
LOT_PRIX = 30

_ALIAS_KRAKEN = {"XBT": "BTC", "XDG": "DOGE"}      # nom Kraken -> nom courant
_ALIAS_BOT = {"RNDR": "RENDER"}                     # ancien nom garde par le bot -> nom actuel

_VERROU = threading.RLock()
_etat = {"dernier": 0.0, "recul": 0.0, "pannes": 0}
_cache_paires = {"t": 0.0, "ok": False, "paires": {}, "inverse": {}}
_cache_bougies = {}
_cache_prix = {}
_cache_financement = {}


def _transport(url, delai=10):
    req = urllib.request.Request(url, headers={"User-Agent": "agent-ia/1.0"})
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.loads(r.read().decode())


_dormir = time.sleep
_horloge = time.time


def reinitialiser():
    """Vide les memoires (tests)."""
    with _VERROU:
        _etat.update({"dernier": 0.0, "recul": 0.0, "pannes": 0})
        _cache_paires.update({"t": 0.0, "ok": False, "paires": {}, "inverse": {}})
        _cache_bougies.clear()
        _cache_prix.clear()
        _cache_financement.clear()


def _trop_de_demandes(erreurs):
    texte = " ".join(str(e) for e in erreurs).lower()
    return "too many requests" in texte or "rate limit" in texte


def _appel(url):
    """Un appel a la fois, espace, avec recul. Rend le JSON ou None. Ne leve jamais."""
    with _VERROU:
        maintenant = _horloge()
        if maintenant < _etat["recul"]:
            return None
        attente = _etat["dernier"] + ESPACEMENT_S - maintenant
        if attente > 0:
            _dormir(attente)
        _etat["dernier"] = _horloge()
        try:
            r = _transport(url)
        except urllib.error.HTTPError as e:
            if e.code in (429, 418, 403):
                _etat["recul"] = _horloge() + RECUL_S
            else:
                _panne()
            return None
        except Exception:
            _panne()
            return None
        if not isinstance(r, dict):
            _panne()
            return None
        erreurs = r.get("error")
        if isinstance(erreurs, list) and erreurs and _trop_de_demandes(erreurs):
            _etat["recul"] = _horloge() + RECUL_S
            return None
        _etat["pannes"] = 0
        return r


def _panne():
    _etat["pannes"] += 1
    if _etat["pannes"] >= PANNES_AVANT_RECUL:
        _etat["pannes"] = 0
        _etat["recul"] = _horloge() + RECUL_S


def _public(methode, **params):
    """Appel a l'API publique au comptant. Rend le champ « result » ou None."""
    url = API + methode
    if params:
        url += "?" + urllib.parse.urlencode(params, safe=",")
    r = _appel(url)
    if r is None or r.get("error"):
        return None
    return r.get("result")


def base_de(symbole):
    """« BTCUSDT » -> « BTC ». Rend None pour ce qui n'est pas une paire crypto du bot."""
    s = str(symbole or "").upper().strip()
    for fin in ("USDT", "USD", "EUR"):
        if s.endswith(fin) and len(s) > len(fin):
            base = s[:-len(fin)]
            return _ALIAS_BOT.get(base, base) if base.isalnum() else None
    return None


def _paires():
    """Table symbole du bot -> paire Kraken en dollars. Gardee un jour en memoire."""
    with _VERROU:
        maintenant = _horloge()
        duree = TTL_PAIRES_S if _cache_paires["ok"] else TTL_PAIRES_ECHEC_S
        if _cache_paires["t"] and maintenant - _cache_paires["t"] < duree:
            return _cache_paires["paires"]
        r = _public("AssetPairs")
        _cache_paires["t"] = _horloge()
        if not isinstance(r, dict) or not r:
            _cache_paires["ok"] = False          # on garde l'ancienne table s'il y en a une
            return _cache_paires["paires"]
        paires, inverse = {}, {}
        for nom, v in r.items():
            try:
                if v.get("quote") not in ("ZUSD", "USD") or v.get("aclass_base", "currency") != "currency":
                    continue
                base = (v.get("wsname") or "").split("/")[0]
                if not base:
                    continue
                base = _ALIAS_KRAKEN.get(base, base)
                symbole = base + "USDT"
                if symbole in paires:
                    continue
                alt = v.get("altname") or nom
                paires[symbole] = {"nom": nom, "alt": alt}
                inverse[nom] = symbole
                inverse[alt] = symbole
            except Exception:
                continue
        _cache_paires.update({"ok": True, "paires": paires, "inverse": inverse})
        return paires


def paire(symbole):
    """La paire Kraken d'un symbole du bot, ou None si Kraken ne la cote pas en dollars."""
    base = base_de(symbole)
    if not base:
        return None
    return _paires().get(base + "USDT")


def klines(symbole, intervalle="1h", limite=500, debut_ms=None):
    """Bougies au format Binance : [ouverture_ms, ouverture, haut, bas, cloture, volume, fermeture_ms, volume_en_dollars].
    La derniere bougie est celle en cours, comme chez Binance. Liste vide si indisponible."""
    minutes = INTERVALLES.get(intervalle)
    if not minutes:
        return []
    p = paire(symbole)
    if not p:
        return []
    cle = (p["nom"], minutes)
    with _VERROU:
        maintenant = _horloge()
        garde = _cache_bougies.get(cle)
        duree = min(300.0, max(20.0, minutes * 20.0))
        if garde and maintenant - garde[0] < (duree if garde[1] else TTL_VIDE_S):
            lignes = garde[1]
        else:
            lignes = []
            r = _public("OHLC", pair=p["alt"], interval=minutes)
            if isinstance(r, dict):
                brut = next((v for k, v in r.items() if k != "last"), [])
                for b in brut:
                    try:
                        t = int(b[0]) * 1000
                        vol = float(b[6])
                        lignes.append([t, str(b[1]), str(b[2]), str(b[3]), str(b[4]), str(b[6]),
                                       t + minutes * 60000 - 1, float(b[5]) * vol])
                    except Exception:
                        continue
                lignes.sort(key=lambda x: x[0])
            _cache_bougies[cle] = (_horloge(), lignes)      # vide en cas de panne : jamais d'anciennes bougies
    if debut_ms is not None:
        lignes = [x for x in lignes if x[0] >= debut_ms]
    try:
        limite = int(limite)
    except Exception:
        limite = MAX_BOUGIES
    if limite > 0 and len(lignes) > limite:
        lignes = lignes[-limite:]
    return [list(x) for x in lignes]


def prix_lot(symboles):
    """{symbole: dernier prix en dollars} pour les symboles que Kraken cote. Les autres sont absents."""
    out, demandes, alts = {}, {}, {}
    with _VERROU:
        maintenant = _horloge()
        for s in symboles or []:
            s = str(s).upper()
            garde = _cache_prix.get(s)
            if garde and maintenant - garde[0] < TTL_PRIX_S:
                out[s] = garde[1]
                continue
            p = paire(s)
            if p:
                canonique = base_de(s) + "USDT"
                demandes.setdefault(canonique, []).append(s)
                alts[p["alt"]] = canonique
        noms = sorted(alts)
        for i in range(0, len(noms), LOT_PRIX):
            r = _public("Ticker", pair=",".join(noms[i:i + LOT_PRIX]))
            if not isinstance(r, dict):
                continue
            for nom, t in r.items():
                try:
                    valeur = float(t["c"][0])
                except Exception:
                    continue
                if valeur <= 0:
                    continue
                canonique = _cache_paires["inverse"].get(nom) or alts.get(nom)
                for s in demandes.get(canonique, []):
                    out[s] = valeur
                    _cache_prix[s] = (_horloge(), valeur)
    return out


def prix(symbole):
    """Dernier prix en dollars, ou None."""
    s = str(symbole or "").upper()
    return prix_lot([s]).get(s)


def ticker_24h(symbole):
    """Resume 24 h aux cles de Binance (lastPrice, priceChangePercent, highPrice, lowPrice, volume, quoteVolume),
    recalcule sur les 24 dernieres bougies d'une heure. None si indisponible."""
    lignes = klines(symbole, "1h", 30)
    if len(lignes) < 24:
        return None
    fenetre = lignes[-24:]
    try:
        dernier = float(fenetre[-1][4])
        depart = float(fenetre[0][1])
        haut = max(float(x[2]) for x in fenetre)
        bas = min(float(x[3]) for x in fenetre)
        volume = sum(float(x[5]) for x in fenetre)
        volume_dollars = sum(float(x[7]) for x in fenetre)
    except Exception:
        return None
    if dernier <= 0 or depart <= 0:
        return None
    return {"symbol": str(symbole).upper(), "lastPrice": dernier,
            "priceChangePercent": round((dernier / depart - 1.0) * 100.0, 3),
            "highPrice": haut, "lowPrice": bas, "volume": volume, "quoteVolume": volume_dollars}


def financement(symbole="BTCUSDT"):
    """Taux de financement du contrat perpetuel de Kraken Futures, ramene a 8 heures pour rester comparable aux
    seuils ecrits pour Binance (Kraken le publie par heure, en dollars par contrat). None si indisponible."""
    base = base_de(symbole)
    if not base:
        return None
    contrat = "PF_" + {"BTC": "XBT"}.get(base, base) + "USD"
    with _VERROU:
        maintenant = _horloge()
        garde = _cache_financement.get(contrat)
        if garde and maintenant - garde[0] < (TTL_FINANCEMENT_S if garde[1] is not None else TTL_VIDE_S):
            return garde[1]
        resultat = None
        r = _appel(API_CONTRATS + contrat)
        if r and r.get("result") == "success":
            try:
                t = r["ticker"]
                marque = float(t["markPrice"])
                if marque > 0:
                    par_heure = float(t["fundingRate"]) / marque
                    resultat = {"symbole": contrat, "lastFundingRate": par_heure * 8.0, "par_heure": par_heure,
                                "markPrice": marque}
            except Exception:
                resultat = None
        _cache_financement[contrat] = (_horloge(), resultat)
        return resultat


if __name__ == "__main__":
    import sys
    sym = sys.argv[1] if len(sys.argv) > 1 else "BTCUSDT"
    print("paire Kraken :", paire(sym))
    b = klines(sym, "1d", 3)
    print("bougies 1 j  :", len(b), b[-1][:6] if b else "-")
    print("prix (USD)   :", prix(sym))
    print("resume 24 h  :", ticker_24h(sym))
    print("financement  :", financement(sym))
