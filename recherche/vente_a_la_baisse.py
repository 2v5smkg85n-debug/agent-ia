#!/usr/bin/env python3
"""recherche/vente_a_la_baisse.py — recherche du 10/12/2026 : la strategie de tendance journaliere et son miroir a la baisse.
HORS DU BOT : ce fichier n'est importe par rien, ne tourne pas sur le serveur et ne passe aucun ordre.
Usage (sur un poste de travail) : python3 recherche/vente_a_la_baisse.py telecharger   puis   python3 recherche/vente_a_la_baisse.py
Regles fixees AVANT de voir un resultat : miroir exact (canal 20 j, sortie 10 j, stop 2 x amplitude 20 j, 8 positions,
20 paires les plus echangees), vente seulement quand le BTC cloture SOUS sa moyenne 100 j. Aucun reglage cherche.
Lecture seule sur des fichiers de bougies ; rien a voir avec le bot."""
import csv, glob, os, random, statistics, sys

JOUR = 86400
CANAL_E, CANAL_S, ATR_J, ATR_M, MOY, VOL_J, TOP, VOL_MIN, AGE_MIN, PEG = 20, 10, 20, 2.0, 100, 30, 20, 100_000.0, 120, 0.3
STABLES = {"USDT","USDC","DAI","EURT","EURC","EUROP","EURQ","EURR","TUSD","PYUSD","USDD","USDE","USDG","USDQ","USDR","USDS",
           "USDUC","UST","PAXG","WBTC","TBTC","LSETH","LSSOL","JITOSOL","MSOL","MIM","GBP","AUD","CAD","CHF","JPY","USD","EUR",
           "AED","ZUSD","ZGBP","ZJPY","ZCAD","XAUT","USD1","RLUSD","FDUSD","BUSD","EURS","AUSD","USTC","USDY","USUAL","STETH",
           "WETH","CBETH","RETH","BSOL","XSTSLA"}
DOSSIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "donnees_journalieres")


def charger():
    series = {}
    for f in sorted(glob.glob(os.path.join(DOSSIER, "*EUR_1440.csv"))):
        base = os.path.basename(f)[:-len("EUR_1440.csv")]
        if base in STABLES or base.endswith("X") and base[:-1] in ("AAPL", "TSLA", "NVDA", "SPY", "QQQ", "GLD", "MSTR", "COIN", "HOOD", "GOOGL", "META", "AMZN", "CRCL"):
            continue
        b = {}
        for l in csv.reader(open(f)):
            try:
                t = int(float(l[0])); t -= t % JOUR
                b[t] = (float(l[1]), float(l[2]), float(l[3]), float(l[4]), float(l[5]))
            except Exception:
                continue
        if len(b) < 40:
            continue
        ts = sorted(b)
        d, prec = {}, None
        for t in range(ts[0], ts[-1] + 1, JOUR):
            x = b.get(t)
            if x is None:
                x = (prec, prec, prec, prec, 0.0)
            d[t] = x; prec = x[3]
        series[base] = (ts[0], [d[t] for t in range(ts[0], ts[-1] + 1, JOUR)])
    return series


def preparer(series):
    """Pour chaque paire et chaque jour i (bougie close) : mesures utiles."""
    mes = {}
    for p, (t0, b) in series.items():
        n = len(b)
        h = [x[1] for x in b]; l = [x[2] for x in b]; c = [x[3] for x in b]; v = [x[4] for x in b]
        m = [None] * n
        for i in range(max(CANAL_E, ATR_J, VOL_J), n):
            tr = [max(h[j] - l[j], abs(h[j] - c[j - 1]), abs(l[j] - c[j - 1])) for j in range(i - ATR_J + 1, i + 1)]
            m[i] = (max(h[i - CANAL_E:i]), min(l[i - CANAL_E:i]), min(l[i - CANAL_S:i]), max(h[i - CANAL_S:i]),
                    sum(tr) / ATR_J, statistics.median(c[j] * v[j] for j in range(i - VOL_J + 1, i + 1)),
                    sum(c[i - MOY + 1:i + 1]) / MOY if i >= MOY - 1 else None)
        mes[p] = m
    return mes


def simuler(series, mes, sens, frais, gliss_e=0.1, gliss_stop=0.2, fin_jour=0.0, univers=None, places=8,
            filtre_btc=True, debut=None, fin=None):
    """sens=+1 achat (BTC au-dessus de sa moyenne), sens=-1 vente (BTC en dessous). Frais en % par cote.
    fin_jour : cout de portage en % du montant par jour (financement des contrats), pour les ventes."""
    t0b, bb = series["XBT"]; mb = mes["XBT"]
    tmin = min(t for t, _ in series.values()); tmax = max(t + (len(b) - 1) * JOUR for t, b in series.values())
    ouvertes, trades = {}, []
    for t in range(tmin, tmax + 1, JOUR):
        # 1) gerer les positions ouvertes sur la bougie du jour t
        for p in list(ouvertes):
            pos = ouvertes[p]; s0, b = series[p]; i = (t - s0) // JOUR
            if i >= len(b):
                pos["fin"] = True; del ouvertes[p]; continue       # fin de cotation : non compte
            o, h, l, c, _ = b[i]
            sortie = None
            if pos.get("sortir"):
                sortie = o * (1 - sens * gliss_e / 100); raison = "canal"
            if sortie is None:
                if sens > 0:
                    if o <= pos["stop"]: sortie, raison = o * (1 - gliss_stop / 100), "stop"
                    elif l <= pos["stop"]: sortie, raison = pos["stop"] * (1 - gliss_stop / 100), "stop"
                else:
                    if o >= pos["stop"]: sortie, raison = o * (1 + gliss_stop / 100), "stop"
                    elif h >= pos["stop"]: sortie, raison = pos["stop"] * (1 + gliss_stop / 100), "stop"
            if sortie is not None:
                e = pos["entree"]; jours = (t - pos["t"]) // JOUR + 1
                brut = sens * (sortie - e)
                cout = frais / 100 * (e + sortie) + fin_jour / 100 * e * jours
                trades.append({"p": p, "t": pos["t"], "ts": t, "r": (brut - cout) / pos["risque"], "rb": brut / pos["risque"],
                               "j": jours, "raison": raison, "pct": (brut - cout) / e * 100})
                del ouvertes[p]; continue
            m = mes[p][i]
            if m and ((sens > 0 and c < m[2]) or (sens < 0 and c > m[3])):
                pos["sortir"] = True
        # 2) signaux a la cloture de la veille (jour t - JOUR), entree a l'ouverture de t
        tv = t - JOUR; ib = (tv - t0b) // JOUR
        if ib < 0 or ib >= len(bb) or mb[ib] is None or mb[ib][6] is None:
            continue
        if (debut and t < debut) or (fin and t > fin):
            continue
        btc_haut = bb[ib][3] > mb[ib][6]
        if filtre_btc and ((sens > 0) != btc_haut):
            continue
        cand = []
        for p, (s0, b) in series.items():
            i = (tv - s0) // JOUR
            if i < 0 or i + 1 >= len(b): continue
            m = mes[p][i]
            if not m: continue
            c = b[i][3]
            if c <= 0 or m[4] / c * 100 < PEG: continue
            cand.append((m[5], p, i))
        cand.sort(reverse=True)
        top = [(v, p, i) for v, p, i in cand[:TOP] if v >= VOL_MIN]
        if univers is not None:
            top = [(v, p, i) for v, p, i in cand if p in univers and v >= VOL_MIN][:TOP]
        for v, p, i in top:
            if len(ouvertes) >= places: break
            if p in ouvertes or i < AGE_MIN: continue
            s0, b = series[p]; m = mes[p][i]; c = b[i][3]
            if (sens > 0 and c > m[0]) or (sens < 0 and c < m[1]):
                o, h, l, cj, _ = b[i + 1]
                e = o * (1 + sens * gliss_e / 100)
                risque = ATR_M * m[4]
                stop = e - sens * risque
                if stop <= 0: continue
                pos = {"t": t, "entree": e, "stop": stop, "risque": risque}
                # stop touche le jour meme de l'entree
                if (sens > 0 and l <= stop) or (sens < 0 and h >= stop):
                    sortie = stop * (1 - sens * gliss_stop / 100)
                    brut = sens * (sortie - e); cout = frais / 100 * (e + sortie) + fin_jour / 100 * e
                    trades.append({"p": p, "t": t, "ts": t, "r": (brut - cout) / risque, "rb": brut / risque, "j": 1,
                                   "raison": "stop", "pct": (brut - cout) / e * 100})
                    continue
                mj = mes[p][i + 1]
                if mj and ((sens > 0 and cj < mj[2]) or (sens < 0 and cj > mj[3])):
                    pos["sortir"] = True
                ouvertes[p] = pos
    return trades, len(ouvertes)


def annee(t):
    import time
    return time.gmtime(t).tm_year


def mois(t):
    import time
    g = time.gmtime(t); return g.tm_year * 12 + g.tm_mon


def bilan(trades, graine=7, tirages=4000):
    if not trades:
        return {"n": 0}
    r = [x["r"] for x in trades]
    # intervalle a 95 % par grappes mensuelles (les trades d'un meme mois ne sont pas independants)
    g = {}
    for x in trades: g.setdefault(mois(x["t"]), []).append(x["r"])
    cles = list(g); rnd = random.Random(graine); moy = []
    for _ in range(tirages):
        s = n = 0
        for _ in cles:
            k = g[rnd.choice(cles)]; s += sum(k); n += len(k)
        moy.append(s / n)
    moy.sort()
    cumul = pic = creux = 0.0
    for x in sorted(trades, key=lambda x: x["ts"]):
        cumul += x["r"]; pic = max(pic, cumul); creux = max(creux, pic - cumul)
    pa = {}
    for x in trades: pa[annee(x["t"])] = pa.get(annee(x["t"]), 0) + x["r"]
    tri = sorted(r)
    k = max(1, len(r) // 100)
    return {"n": len(r), "total": round(sum(r), 1), "moy": round(statistics.mean(r), 3),
            "ic": [round(moy[int(0.025 * tirages)], 3), round(moy[int(0.975 * tirages)], 3)],
            "avant_frais": round(statistics.mean(x["rb"] for x in trades), 3),
            "gagnants": round(100 * sum(1 for v in r if v > 0) / len(r)), "median": round(statistics.median(r), 2),
            "pire": round(min(r), 2), "meilleur": round(max(r), 1), "sans_1pct": round(statistics.mean(tri[:-k]), 3),
            "creux": round(creux, 1), "duree": round(statistics.mean(x["j"] for x in trades), 1),
            "annees": {a: round(v, 1) for a, v in sorted(pa.items())},
            "annees_pos": "%d/%d" % (sum(1 for v in pa.values() if v > 0), len(pa))}


def telecharger():
    """Bougies journalieres en euros de l'archive publique Kraken (lecture par morceaux, environ 650 Mo lus)."""
    import zipfile
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import rejeu_historique as rh
    os.makedirs(DOSSIER, exist_ok=True)
    zf = zipfile.ZipFile(rh.ZipDistant([rh.URL % i for i in range(5)]))
    for n in zf.namelist():
        dest = os.path.join(DOSSIER, os.path.basename(n))
        if n.endswith("EUR_1440.csv") and not os.path.exists(dest):
            with open(dest, "wb") as f:
                f.write(zf.read(n))


def principal():
    import calendar
    series = charger(); mes = preparer(series)
    D = calendar.timegm((2017, 1, 1, 0, 0, 0))

    def montrer(nom, tr, reste):
        b = bilan(tr)
        print("\n" + nom, "| restees ouvertes", reste)
        print("   n=%(n)s total=%(total)s moy=%(moy)s ic=%(ic)s avant_frais=%(avant_frais)s gagnants=%(gagnants)s%% median=%(median)s pire=%(pire)s meilleur=%(meilleur)s sans1%%=%(sans_1pct)s creux=%(creux)s duree=%(duree)s annees+=%(annees_pos)s" % b)
        print("   ", b["annees"])
    montrer("ACHAT (reference, frais 0,8 %)", *simuler(series, mes, +1, 0.8, debut=D))
    montrer("V1 VENTE miroir, 20 plus echangees, frais contrats 0,05 %", *simuler(series, mes, -1, 0.05, debut=D))
    montrer("V2 VENTE miroir, frais 0,8 % (comme au comptant)", *simuler(series, mes, -1, 0.8, debut=D))
    montrer("V4 VENTE, BTC et ETH seulement", *simuler(series, mes, -1, 0.05, debut=D, univers={"XBT", "ETH"}))
    montrer("V5 VENTE miroir + portage 0,03 % par jour", *simuler(series, mes, -1, 0.05, debut=D, fin_jour=0.03))
    montrer("V6 VENTE sans filtre BTC (info)", *simuler(series, mes, -1, 0.05, debut=D, filtre_btc=False))
    montrer("V7 ACHAT sans filtre BTC (info, frais 0,8 %)", *simuler(series, mes, +1, 0.8, debut=D, filtre_btc=False))


if __name__ == "__main__":
    if sys.argv[1:2] == ["telecharger"]:
        telecharger()
    else:
        principal()
