#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rejeu_univers_kraken.py — mesure INDICATIVE de la regle hausse_hebdo sur les autres cryptos de Kraken (11/12/2026).

Question : la regle (hausse sur 28 jours, tenue 7 jours, stop 2 x ATR 14 j borne 3-30 %, objectif 3 x le stop, un essai
par crypto par 7 jours) tient-elle sur les cryptos de Kraken qui ne sont pas dans la liste du bot ?

Limites, a lire avant les chiffres :
  - Kraken ne rend que 720 bougies journalieres : la mesure couvre deux ans au plus, pas huit ;
  - les cryptos sont choisies sur leur volume D'AUJOURD'HUI : celles qui ont disparu ou seche manquent (biais favorable) ;
  - bougies journalieres : si le stop et l'objectif tombent le meme jour, le stop est compte (prudent) ;
  - frais 0,2 % aller-retour plus l'ecart achat/vente d'aujourd'hui ; les trades d'une meme semaine ne sont pas
    independants, les intervalles sont donc trop etroits.
Ce n'est pas une preuve. Bibliotheque standard seule, API publique de Kraken, aucun ordre, aucune cle.
Usage : python3 rejeu_univers_kraken.py [volume_min_eur, defaut 20000]
"""
import json
import math
import re
import statistics
import sys
import time
import urllib.request

API = "https://api.kraken.com/0/public/"
ALIAS = {"XBT": "BTC", "XDG": "DOGE", "RENDER": "RNDR"}
STABLES = set("USDT USDC DAI TUSD PYUSD RLUSD USDG USDS USDE USDD USDQ USDR USD1 FDUSD EURT EURC EURQ EURR PAXG XAUT WBTC TBTC CBBTC WETH STETH WSTETH MSOL".split())


def lire(chemin):
    for k in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(API + chemin, headers={"User-Agent": "agent-ia/mesure"}), timeout=30) as r:
                d = json.load(r)
            if not d.get("error"):
                return d["result"]
        except Exception:
            pass
        time.sleep(4 + 4 * k)
    return None


def trades(b, ecart):
    o, h, bas, c, v = ([x[k] for x in b] for k in (1, 2, 3, 4, 5))
    out, libre = [], 0
    for i in range(42, len(b) - 9):                      # la derniere bougie est en cours
        if i < libre or not c[i - 28] or not c[i] or c[i] / c[i - 28] <= 1:
            continue
        if sum(1 for x in v[i - 6:i + 1] if x > 0) < 6:
            continue
        tr = [max(h[k] - bas[k], abs(h[k] - c[k - 1]), abs(bas[k] - c[k - 1])) for k in range(i - 13, i + 1)]
        sl = min(30.0, max(3.0, 2 * (sum(tr) / 14) / c[i] * 100))
        entree = o[i + 1]
        if not entree:
            continue
        res = None
        for k in range(i + 1, i + 8):
            if bas[k] <= entree * (1 - sl / 100):
                res = -sl
                break
            if h[k] >= entree * (1 + 3 * sl / 100):
                res = 3 * sl
                break
        if res is None:
            res = (c[i + 7] / entree - 1) * 100
        out.append((b[i][0], (c[i] / c[i - 28] - 1) * 100, res - 0.2 - ecart))
        libre = i + 7
    return out


def ligne(nom, x):
    if len(x) < 2:
        return "%-26s n=%d" % (nom, len(x))
    m, s = statistics.mean(x), statistics.stdev(x) / math.sqrt(len(x))
    return "%-26s n=%5d  moyenne %+6.2f %%  [%+6.2f ; %+6.2f]  mediane %+6.2f %%  gagnants %4.1f %%" % (
        nom, len(x), m, m - 1.96 * s, m + 1.96 * s, statistics.median(x), 100 * sum(1 for a in x if a > 0) / len(x))


def main():
    seuil = float(sys.argv[1]) if len(sys.argv) > 1 else 20000.0
    paires, tickers = lire("AssetPairs"), lire("Ticker")
    if not paires or not tickers:
        print("Kraken ne repond pas.")
        return 1
    try:
        bot = set(re.findall(r'"([A-Z0-9]+)USDT": \{"nom"', open("paper_trading.py", encoding="utf-8").read()))
    except Exception:
        bot = set()
    choisies = []
    for nom, p in paires.items():
        base = ALIAS.get((p.get("wsname") or "").split("/")[0], (p.get("wsname") or "").split("/")[0])
        if p.get("quote") not in ("ZEUR", "EUR") or p.get("status") != "online" or nom.endswith(".d") or not base or base in STABLES \
                or "USD" in base or "EUR" in base or p.get("aclass_base", "currency") != "currency":
            continue
        t = tickers.get(nom)
        try:
            vol = float(t["v"][1]) * float(t["p"][1])
            ecart = (float(t["a"][0]) - float(t["b"][0])) / float(t["b"][0]) * 100
        except Exception:
            continue
        if vol >= seuil:
            choisies.append((base, nom, vol, ecart))
    groupes, courtes = {}, 0
    for base, nom, vol, ecart in sorted(choisies):
        r = lire("OHLC?pair=%s&interval=1440" % nom)
        time.sleep(1.1)
        if not r:
            continue
        b = [[int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[6])] for x in next(v for k, v in r.items() if k != "last")]
        courtes += len(b) < 400
        g = "dans le bot" if base in bot else ("hors bot, volume >= 100 000" if vol >= 100000 else "hors bot, 50 000 a 100 000" if vol >= 50000 else "hors bot, moins de 50 000")
        groupes.setdefault(g, []).extend((base,) + t for t in trades(b, ecart))
    print("Mesure du %s — %d paires en euros au-dessus de %.0f EUR de volume sur 24 h (%d ont moins de 400 jours de bougies)"
          % (time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), len(choisies), seuil, courtes))
    print("Resultat net par trade, frais 0,2 % et ecart achat/vente du jour deduits.")
    for g in sorted(groupes):
        print(ligne(g, [a[3] for a in groupes[g]]) + "  cryptos %d" % len({a[0] for a in groupes[g]}))
    hors = [a for g in groupes if g != "dans le bot" for a in groupes[g]]
    print(ligne("hors bot, tout", [a[3] for a in hors]))
    for bas, haut in ((0, 20), (20, 50), (50, 100), (100, 1e9)):
        print(ligne("hors bot, hausse %d-%s %%" % (bas, "%d" % haut if haut < 1e8 else "+"), [a[3] for a in hors if bas < a[2] <= haut]))
    for an in sorted({time.gmtime(a[1]).tm_year for a in hors}):
        print(ligne("hors bot, annee %d" % an, [a[3] for a in hors if time.gmtime(a[1]).tm_year == an]))
        print(ligne("dans le bot, annee %d" % an, [a[3] for a in groupes.get("dans le bot", []) if time.gmtime(a[1]).tm_year == an]))
    par = {}
    for a in hors:
        par[a[0]] = par.get(a[0], 0.0) + a[3]
    print("Cryptos hors bot dont la somme des trades est positive : %d sur %d" % (sum(1 for v in par.values() if v > 0), len(par)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
