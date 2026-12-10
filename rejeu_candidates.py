"""Mesure de strategies candidates (observation seule, hors du bot) sur les bougies Kraken 1 h en euros de rejeu_data/brut.

Lancer :  python3 rejeu_candidates.py            (ecrit rejeu_candidates.txt ; demande numpy et pandas)

Regles ecrites AVANT de voir un resultat, d'apres les publications ; toutes les variantes essayees sont affichees,
y compris celles qui echouent. Frais 0,2 % aller-retour. Intervalles a 95 % par grappes (les positions prises a la
meme date bougent ensemble). Limite connue : les 37 cryptos sont celles cotees aujourd'hui (biais du survivant).
  A / H : momentum hebdomadaire (Liu, Tsyvinski & Wu 2022 ; Dobrynskaya 2023), positions d'une semaine
  C     : cassure de volatilite de Larry Williams (ouverture + 0,5 x etendue de la veille)
  D     : bitcoin achete a 21 h UTC, vendu a 23 h UTC (Quantpedia)
  E     : achat de creux en tendance haussiere (RSI 2 jours < 10 au-dessus de la moyenne 200 jours)
Ce fichier ne passe aucun ordre, ne lit aucune cle et n'est importe par aucun module du bot.
"""
import glob
import os
import sys


class _Double:
    """Ecrit a la fois a l'ecran et dans le fichier de resultats."""
    def __init__(self, *sorties):
        self.sorties = sorties

    def write(self, x):
        for s in self.sorties:
            s.write(x)

    def flush(self):
        for s in self.sorties:
            s.flush()


def principal():
    import numpy as np
    import pandas as pd
    BRUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rejeu_data", "brut")
    FRAIS = 0.002                      # aller-retour, comme le bot (0,1 % par cote)
    DEBUT = pd.Timestamp("2018-01-01", tz="UTC")
    NOMS = {"XBT": "BTC", "XDG": "DOGE", "RENDER": "RNDR"}

    def charger():
        H = {}
        for f in sorted(glob.glob(os.path.join(BRUT, "*EUR_60.csv"))):
            s = os.path.basename(f).replace("EUR_60.csv", ""); s = NOMS.get(s, s)
            d = pd.read_csv(f, header=None, usecols=[0, 1, 2, 3, 4, 5], names=["t", "o", "h", "l", "c", "v"])
            d["t"] = pd.to_datetime(d["t"] - d["t"] % 3600, unit="s", utc=True)
            d = d.drop_duplicates("t").set_index("t").sort_index()
            H[s] = pd.concat([H[s], d]).sort_index() if s in H else d
        out = {}
        for s, d in H.items():
            d = d[~d.index.duplicated()]
            idx = pd.date_range(d.index[0], d.index[-1], freq="h")
            d = d.reindex(idx)
            c = d["c"].ffill()
            for k in ("o", "h", "l"):
                d[k] = d[k].fillna(c)
            d["c"] = c; d["v"] = d["v"].fillna(0.0)
            out[s] = d
        return out

    def jour(d):
        return pd.DataFrame({"o": d["o"].resample("1D").first(), "h": d["h"].resample("1D").max(), "l": d["l"].resample("1D").min(),
                             "c": d["c"].resample("1D").last(), "v": d["v"].resample("1D").sum()}).dropna()

    def stats(df, col="r", grappe="g"):
        """Moyenne par trade et intervalle a 95 % par grappes (toutes les positions d'une meme date bougent ensemble)."""
        n = len(df)
        if n < 2: return {"n": n}
        m = df[col].mean()
        s = (df[col] - m).groupby(df[grappe]).sum()
        g = len(s)
        se = np.sqrt(g / (g - 1.0) * (s ** 2).sum()) / n if g > 1 else np.nan
        return {"n": n, "m": m * 100, "bas": (m - 1.96 * se) * 100, "haut": (m + 1.96 * se) * 100, "gagnants": (df[col] > 0).mean() * 100}

    def par_an(df, col="r"):
        a = df.groupby(df["date"].dt.year)[col].agg(["size", "mean"])
        return {int(y): (int(r["size"]), round(r["mean"] * 100, 2)) for y, r in a.iterrows()}

    def ligne(nom, df, col="r", extra=""):
        st = stats(df, col)
        if st.get("n", 0) < 2:
            print("%-46s n=%d" % (nom, st.get("n", 0))); return st
        an = par_an(df, col)
        pos = sum(1 for y, (n, m) in an.items() if m > 0)
        print("%-46s n=%6d  moy %+6.2f %%  IC [%+6.2f ; %+6.2f]  gagnants %4.1f %%  annees + %d/%d %s" % (nom, st["n"], st["m"], st["bas"], st["haut"], st["gagnants"], pos, len(an), extra))
        print("      par an : " + "  ".join("%d:%+.2f(%d)" % (y, m, n) for y, (n, m) in an.items()))
        st["annees_pos"], st["annees"] = pos, len(an); st["par_an"] = an
        return st

    H = charger()
    D = {s: jour(d) for s, d in H.items()}
    print("cryptos:", len(H), "| debut de chacune:", {s: str(d.index[0].date()) for s, d in sorted(D.items(), key=lambda kv: kv[1].index[0])})
    RES = {}

    # ---------------------------------------------------------------- A / H : momentum hebdomadaire (Liu, Tsyvinski & Wu 2022)
    C = pd.DataFrame({s: d["c"] for s, d in D.items()})
    V = pd.DataFrame({s: d["v"] for s, d in D.items()})
    O = pd.DataFrame({s: d["o"] for s, d in D.items()})
    lundis = [t for t in C.index if t.dayofweek == 0 and t >= DEBUT]
    actif7 = (V > 0).rolling(7).sum()
    for L in (1, 2, 3, 4):
        lig = []
        for t in lundis:
            t1 = t + pd.Timedelta(days=7)
            if t1 not in O.index: continue
            veille, passe = t - pd.Timedelta(days=1), t - pd.Timedelta(days=7 * L + 1)
            if veille not in C.index or passe not in C.index: continue
            mom = C.loc[veille] / C.loc[passe] - 1                     # rendement des L semaines closes avant lundi 00:00
            ok = mom.notna() & (actif7.loc[veille] >= 6) & O.loc[t].notna() & O.loc[t1].notna()
            syms = list(mom[ok].index)
            if len(syms) < 8: continue
            fut = O.loc[t1, syms] / O.loc[t, syms] - 1
            marche = fut.mean()
            k = max(1, int(round(len(syms) / 5.0)))
            rang = mom[syms].rank(ascending=False, method="first")
            for s in syms:
                lig.append((t, s, mom[s], fut[s], marche, rang[s] <= k, rang[s] > len(syms) - k))
        X = pd.DataFrame(lig, columns=["date", "sym", "mom", "brut", "marche", "haut", "bas"])
        X["g"] = X["date"]; X["r"] = X["brut"] - FRAIS; X["exces"] = X["brut"] - X["marche"]
        print("\n=== Momentum sur %d semaine(s), positions d'une semaine (lundi 00:00 UTC), frais %.1f %% retires" % (L, FRAIS * 100))
        RES["tout_%d" % L] = ligne("  toutes les cryptos (reference)", X)
        RES["xs_%d" % L] = ligne("  A. le cinquieme le plus fort", X[X["haut"]])
        RES["xs_%d_exces" % L] = ligne("     ... son ecart au marche (avant frais)", X[X["haut"]], "exces")
        RES["xs_%d_bas_exces" % L] = ligne("     le cinquieme le plus faible, ecart au marche", X[X["bas"]], "exces")
        RES["ts_%d" % L] = ligne("  H. seulement si la crypto a monte (momentum > 0)", X[X["mom"] > 0])
        RES["ts_%d_neg" % L] = ligne("     ... et quand elle a baisse (momentum <= 0)", X[X["mom"] <= 0])
        RES["dual_%d" % L] = ligne("  A+H. cinquieme le plus fort ET en hausse", X[X["haut"] & (X["mom"] > 0)])

    # ---------------------------------------------------------------- C : cassure de volatilite (Larry Williams), k = 0,5
    lig = []
    for s, d in H.items():
        dj = D[s]
        sma20 = dj["c"].rolling(20).mean()
        jours = dj.index[dj.index >= DEBUT]
        hh, ho, hidx = d["h"].values, d["o"].values, d.index
        pos = {t: i for i, t in enumerate(hidx)}
        for t in jours:
            hier, demain = t - pd.Timedelta(days=1), t + pd.Timedelta(days=1)
            if hier not in dj.index or demain not in dj.index or t not in pos: continue
            etendue = dj.at[hier, "h"] - dj.at[hier, "l"]
            if not etendue > 0 or dj.at[hier, "v"] <= 0: continue
            cible = dj.at[t, "o"] + 0.5 * etendue
            i0 = pos[t]
            fen = hh[i0:i0 + 24]
            touche = np.nonzero(fen >= cible)[0]
            if len(touche) == 0: continue
            j = i0 + touche[0]
            entree = max(cible, ho[j])
            sortie = dj.at[demain, "o"]
            lig.append((t, s, sortie / entree - 1 - FRAIS, sortie / entree - 1, bool(dj.at[hier, "c"] > sma20.get(hier, np.nan))))
    X = pd.DataFrame(lig, columns=["date", "sym", "r", "brut", "tendance"]); X["g"] = X["date"]
    print("\n=== C. Cassure de volatilite (ouverture + 0,5 x etendue de la veille, sortie a l'ouverture suivante)")
    RES["vb_brut"] = ligne("  avant frais", X, "brut")
    RES["vb"] = ligne("  apres frais", X)
    RES["vb_tendance"] = ligne("  apres frais, crypto au-dessus de sa moyenne 20 j", X[X["tendance"]])
    RES["vb_btc"] = ligne("  apres frais, bitcoin seul", X[X["sym"] == "BTC"])

    # ---------------------------------------------------------------- D : saisonnalite 21 h -> 23 h UTC (Quantpedia)
    b = H["BTC"]; b = b[b.index >= DEBUT]
    o21, o23 = b["o"][b.index.hour == 21], b["o"][b.index.hour == 23]
    o23.index = o23.index - pd.Timedelta(hours=2)
    X = pd.DataFrame({"brut": (o23 / o21 - 1)}).dropna(); X["date"] = X.index; X["g"] = X["date"]; X["r"] = X["brut"] - FRAIS
    print("\n=== D. Bitcoin achete a 21 h UTC, vendu a 23 h UTC, chaque jour")
    RES["h21_brut"] = ligne("  avant frais", X, "brut")
    RES["h21"] = ligne("  apres frais", X)

    # ---------------------------------------------------------------- E : creux en tendance haussiere (RSI 2 jours < 10, au-dessus de la moyenne 200 j)
    def rsi2(c):
        d = c.diff(); g = d.clip(lower=0).ewm(alpha=0.5, adjust=False).mean(); p = (-d.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
        return 100 - 100 / (1 + g / p.replace(0, np.nan))
    lig = []
    for s, dj in D.items():
        c, o = dj["c"], dj["o"]
        sma200, sma5, r2 = c.rolling(200).mean(), c.rolling(5).mean(), rsi2(c)
        idx = dj.index; libre = 0
        for i in range(200, len(idx) - 1):
            if i < libre or idx[i] < DEBUT: continue
            if c.iloc[i] > sma200.iloc[i] and r2.iloc[i] < 10:
                e = i + 1; x = None
                for j in range(e, min(e + 10, len(idx) - 1)):
                    if c.iloc[j] > sma5.iloc[j]: x = j + 1; break
                if x is None: x = min(e + 10, len(idx) - 1)
                lig.append((idx[e], s, o.iloc[x] / o.iloc[e] - 1 - FRAIS, (x - e)))
                libre = x
    X = pd.DataFrame(lig, columns=["date", "sym", "r", "jours"]); X["g"] = X["date"]
    print("\n=== E. Achat de creux en tendance haussiere (cloture > moyenne 200 j et RSI 2 j < 10 ; sortie au-dessus de la moyenne 5 j ou a 10 j)")
    RES["creux"] = ligne("  apres frais", X, extra="| duree moyenne %.1f j" % (X["jours"].mean() if len(X) else 0))
    RES["creux_btc_eth"] = ligne("  apres frais, bitcoin et ethereum", X[X["sym"].isin(["BTC", "ETH"])])

    # ================================================================ solidite des pistes qui ressortent
    Hh = pd.DataFrame({s: d["h"] for s, d in D.items()}); Ll = pd.DataFrame({s: d["l"] for s, d in D.items()})
    tr = pd.concat([(Hh - Ll).stack(), (Hh - C.shift(1)).abs().stack(), (Ll - C.shift(1)).abs().stack()], axis=1).max(axis=1).unstack()
    ATRJ = tr.rolling(14).mean()
    ema84 = C["BTC"].ewm(span=84, adjust=False).mean()
    btc_haut = C["BTC"] > ema84

    def semaine(L, decalage):
        lig = []
        for t in [x for x in C.index if x.dayofweek == decalage and x >= DEBUT]:
            t1 = t + pd.Timedelta(days=7); veille, passe = t - pd.Timedelta(days=1), t - pd.Timedelta(days=7 * L + 1)
            if t1 not in O.index or veille not in C.index or passe not in C.index: continue
            mom = C.loc[veille] / C.loc[passe] - 1
            ok = mom.notna() & (actif7.loc[veille] >= 6) & O.loc[t].notna() & O.loc[t1].notna() & ATRJ.loc[veille].notna()
            syms = list(mom[ok].index)
            if len(syms) < 8: continue
            fut = O.loc[t1, syms] / O.loc[t, syms] - 1
            k = max(1, int(round(len(syms) / 5.0))); rang = mom[syms].rank(ascending=False, method="first")
            # stop large : 2 x ATR 14 j ; pas d'objectif ; sortie a 7 jours ou au stop (plus bas de la semaine)
            for s in syms:
                sl = 2 * ATRJ.at[veille, s] / O.at[t, s]
                bas = Ll.loc[t:t1 - pd.Timedelta(days=1), s].min() / O.at[t, s] - 1
                r_pct = -sl if bas <= -sl else fut[s]
                lig.append((t, s, mom[s], fut[s], fut.mean(), rang[s] <= k, bool(btc_haut.get(veille, False)), sl, (r_pct - FRAIS) / sl, r_pct - FRAIS, bas <= -sl))
        X = pd.DataFrame(lig, columns=["date", "sym", "mom", "brut", "marche", "haut", "btc_haut", "sl", "R", "r_stop", "stoppe"])
        X["g"] = X["date"]; X["r"] = X["brut"] - FRAIS
        return X

    print("=== 1. Meme regle, sept jours de depart possibles (lundi ... dimanche) : moyenne nette par trade en %, [borne basse ; borne haute]")
    for L in (1, 2, 3, 4):
        for nom, f in (("H  hausse sur %d sem." % L, lambda X: X[X["mom"] > 0]), ("A+H plus forts et en hausse", lambda X: X[X["haut"] & (X["mom"] > 0)]), ("tout le marche", lambda X: X)):
            out = []
            for dcl in range(7):
                st = stats(f(semaine(L, dcl)))
                out.append("%+.2f[%+.2f;%+.2f]" % (st["m"], st["bas"], st["haut"]))
            print("  L=%d %-28s %s" % (L, nom, "  ".join(out)))

    X = semaine(4, 0); X2 = semaine(2, 0)
    print("\n=== 2. Deux moities (depart lundi)")
    for nom, Y in (("H 4 sem.", X[X["mom"] > 0]), ("H 2 sem.", X2[X2["mom"] > 0]), ("A+H 3 sem.", (lambda Z: Z[Z["haut"] & (Z["mom"] > 0)])(semaine(3, 0))), ("tout", X)):
        for per, m in (("2019-2022", Y["date"].dt.year <= 2022), ("2023-2026", Y["date"].dt.year >= 2023)):
            st = stats(Y[m]); print("  %-11s %s  n=%5d  %+.2f %% [%+.2f ; %+.2f]" % (nom, per, st["n"], st["m"], st["bas"], st["haut"]))

    print("\n=== 3. La hausse passee ajoute-t-elle quelque chose au marche ? Ecart par semaine : panier « en hausse » moins panier « tout »")
    for L in (1, 2, 3, 4):
        Z = semaine(L, 0)
        a = Z[Z["mom"] > 0].groupby("date")["brut"].mean(); b = Z.groupby("date")["brut"].mean(); c = Z[Z["mom"] <= 0].groupby("date")["brut"].mean()
        d = (a - b.reindex(a.index)).dropna(); e = (a - c).dropna()
        print("  L=%d  semaines avec au moins une crypto en hausse : %d/%d ; ecart au marche %+.2f %% (t = %.2f) ; ecart hausse - baisse %+.2f %% (t = %.2f, %d sem.)" % (L, len(a), len(b), d.mean() * 100, d.mean() / d.std() * np.sqrt(len(d)), e.mean() * 100, e.mean() / e.std() * np.sqrt(len(e)), len(e)))

    print("\n=== 4. Selon la tendance lente du bitcoin (cours au-dessus / au-dessous de sa moyenne 84 j la veille)")
    for nom, Y in (("H 4 sem.", X[X["mom"] > 0]), ("H 2 sem.", X2[X2["mom"] > 0]), ("tout", X)):
        for per, m in (("BTC au-dessus", Y["btc_haut"]), ("BTC au-dessous", ~Y["btc_haut"])):
            st = stats(Y[m]); print("  %-9s %-15s n=%5d  %+.2f %% [%+.2f ; %+.2f]  gagnants %.0f %%" % (nom, per, st["n"], st["m"], st["bas"], st["haut"], st["gagnants"]))

    print("\n=== 5. Avec un stop (2 x ATR 14 j, sortie a 7 jours) : resultat en R net, comme la preuve longue")
    for nom, Y in (("H 4 sem.", X[X["mom"] > 0]), ("H 2 sem.", X2[X2["mom"] > 0]), ("A+H 3 sem.", (lambda Z: Z[Z["haut"] & (Z["mom"] > 0)])(semaine(3, 0))), ("H 4 sem. BTC au-dessus", X[(X["mom"] > 0) & X["btc_haut"]]), ("tout", X)):
        st = stats(Y, "R"); an = par_an(Y, "R")
        print("  %-24s n=%5d  R net %+.3f [%+.3f ; %+.3f]  stop moyen %.1f %%  stoppes %.0f %%  | %s" % (nom, st["n"], st["m"] / 100, st["bas"] / 100, st["haut"] / 100, Y["sl"].mean() * 100, Y["stoppe"].mean() * 100, " ".join("%d:%+.2f" % (y, m / 100) for y, (n, m) in an.items())))

    # ---------------------------------------------------------------- E : creux en tendance, avec temoin
    print("\n=== 6. Achat de creux en tendance haussiere : le creux ajoute-t-il quelque chose ? Temoin = meme tendance (cloture > moyenne 200 j), n'importe quel jour, tenu 4 jours")
    lig, tem = [], []
    for s, dj in D.items():
        c, o = dj["c"], dj["o"]; sma200, sma5, r2 = c.rolling(200).mean(), c.rolling(5).mean(), rsi2(c); idx = dj.index; libre = 0
        for i in range(200, len(idx) - 5):
            if idx[i] < DEBUT or not c.iloc[i] > sma200.iloc[i]: continue
            tem.append((idx[i + 1], s, o.iloc[i + 5] / o.iloc[i + 1] - 1 - FRAIS))
            if i >= libre and r2.iloc[i] < 10:
                e = i + 1; x = None
                for j in range(e, min(e + 10, len(idx) - 1)):
                    if c.iloc[j] > sma5.iloc[j]: x = j + 1; break
                if x is None: x = min(e + 10, len(idx) - 1)
                lig.append((idx[e], s, o.iloc[x] / o.iloc[e] - 1 - FRAIS, bool(btc_haut.get(idx[i], False)))); libre = x
    E = pd.DataFrame(lig, columns=["date", "sym", "r", "btc_haut"]); E["g"] = E["date"]
    T = pd.DataFrame(tem, columns=["date", "sym", "r"]); T["g"] = T["date"]
    for nom, Y in (("creux", E), ("temoin (4 jours)", T), ("creux 2018-2022", E[E["date"].dt.year <= 2022]), ("creux 2023-2026", E[E["date"].dt.year >= 2023]), ("creux, BTC au-dessus 84 j", E[E["btc_haut"]]), ("creux, BTC au-dessous 84 j", E[~E["btc_haut"]])):
        st = stats(Y); print("  %-28s n=%6d  %+.2f %% [%+.2f ; %+.2f]  gagnants %.0f %%" % (nom, st["n"], st["m"], st["bas"], st["haut"], st["gagnants"]))


if __name__ == "__main__":
    _f = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rejeu_candidates.txt"), "w")
    _ecran = sys.stdout
    sys.stdout = _Double(_ecran, _f)
    try:
        principal()
    finally:
        sys.stdout = _ecran
        _f.close()
