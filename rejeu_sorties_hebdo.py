"""Mesure des SORTIES de la strategie hausse_hebdo (observation seule, hors du bot), sur les bougies Kraken 1 h en euros.

Lancer :  python3 rejeu_sorties_hebdo.py        (ecrit rejeu_sorties_hebdo.txt ; demande numpy et pandas)

Question (11/12/2026, remarque de l'utilisateur : « c'est enorme ce TP et ce SL ») : avec les MEMES entrees que la
strategie hausse_hebdo (crypto en hausse sur 28 jours, position d'une semaine), que donnent des sorties plus serrees ?

Regles ecrites AVANT de voir un resultat. Toutes les variantes essayees sont affichees, y compris celles qui echouent.
  - entrees : ouverture du jour a 00:00 UTC, si le cours a monte sur les 28 jours clos precedents (comme rejeu_candidates) ;
  - chaque position est suivie heure par heure pendant 168 h ; si le stop et l'objectif sont touches dans la meme heure,
    on compte le STOP (hypothese defavorable) ; un stop est execute au pire du niveau et de l'ouverture de l'heure, moins
    0,05 % de glissement ; frais 0,2 % aller-retour ;
  - le resultat est la moyenne nette par position, en % du montant engage (le bot engage aujourd'hui son minimum de 10 EUR
    quelle que soit la largeur du stop) ; intervalle a 95 % par grappes (les positions d'une meme date bougent ensemble) ;
  - chaque variante est comparee a la regle actuelle POSITION PAR POSITION (ecart apparie), car c'est le test le plus fin ;
  - vingt variantes sont essayees : une ou deux peuvent paraitre meilleures par hasard. Une variante n'est retenue que si
    son ecart a la regle actuelle est positif avec un intervalle qui exclut zero, sur les DEUX moities de la periode.
Limite connue : les 37 cryptos sont celles cotees aujourd'hui (biais du survivant).
Ce fichier ne passe aucun ordre, ne lit aucune cle et n'est importe par aucun module du bot.
"""
import glob
import os
import sys


class _Double:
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
    FRAIS, GLISSE = 0.002, 0.0005
    DEBUT = pd.Timestamp("2018-01-01", tz="UTC")
    NOMS = {"XBT": "BTC", "XDG": "DOGE", "RENDER": "RNDR"}
    HEURES = 168
    SL_MIN, SL_MAX = 0.03, 0.30                     # bornes du stop large dans le bot (HAUSSE_HEBDO_SL_MIN / _SL_MAX)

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
            d = d.reindex(pd.date_range(d.index[0], d.index[-1], freq="h"))
            c = d["c"].ffill()
            for k in ("o", "h", "l"):
                d[k] = d[k].fillna(c)
            d["c"] = c; d["v"] = d["v"].fillna(0.0)
            out[s] = d
        return out

    def jour(d):
        return pd.DataFrame({"o": d["o"].resample("1D").first(), "h": d["h"].resample("1D").max(), "l": d["l"].resample("1D").min(),
                             "c": d["c"].resample("1D").last(), "v": d["v"].resample("1D").sum()}).dropna()

    H = charger()
    D = {s: jour(d) for s, d in H.items()}
    C = pd.DataFrame({s: d["c"] for s, d in D.items()}); V = pd.DataFrame({s: d["v"] for s, d in D.items()})
    O = pd.DataFrame({s: d["o"] for s, d in D.items()})
    Hh = pd.DataFrame({s: d["h"] for s, d in D.items()}); Ll = pd.DataFrame({s: d["l"] for s, d in D.items()})
    tr = pd.concat([(Hh - Ll).stack(), (Hh - C.shift(1)).abs().stack(), (Ll - C.shift(1)).abs().stack()], axis=1).max(axis=1).unstack()
    ATRJ = tr.rolling(14).mean()
    actif7 = (V > 0).rolling(7).sum()
    print("cryptos : %d | bougies 1 h du %s au %s" % (len(H), min(d.index[0] for d in H.values()).date(), max(d.index[-1] for d in H.values()).date()))

    def entrees(decalages):
        """Positions candidates : (date, crypto, ATR / prix, chemin horaire relatif a l'entree)."""
        lig = []
        for t in [x for x in C.index if x.dayofweek in decalages and x >= DEBUT]:
            t1 = t + pd.Timedelta(days=7); veille, passe = t - pd.Timedelta(days=1), t - pd.Timedelta(days=29)
            if t1 not in O.index or veille not in C.index or passe not in C.index: continue
            mom = C.loc[veille] / C.loc[passe] - 1
            ok = mom.notna() & (actif7.loc[veille] >= 6) & O.loc[t].notna() & O.loc[t1].notna() & ATRJ.loc[veille].notna()
            syms = list(mom[ok].index)
            if len(syms) < 8: continue                       # meme condition que la mesure de reference
            for s in syms:
                if mom[s] > 0:
                    lig.append((t, s, ATRJ.at[veille, s] / O.at[t, s], O.at[t1, s] / O.at[t, s] - 1))
        X = pd.DataFrame(lig, columns=["date", "sym", "atr", "fut"])
        op = np.empty((len(X), HEURES)); hi = np.empty_like(op); lo = np.empty_like(op); fin = np.empty(len(X)); garde = np.ones(len(X), bool)
        for s, G in X.groupby("sym"):
            d = H[s]; i0 = ((G["date"] - d.index[0]) / pd.Timedelta(hours=1)).astype(int).values
            bon = (i0 >= 0) & (i0 + HEURES < len(d))
            garde[G.index[~bon]] = False
            i0 = np.where(bon, i0, 0); idx = i0[:, None] + np.arange(HEURES)[None, :]
            p0 = d["o"].values[i0]
            op[G.index] = d["o"].values[idx] / p0[:, None] - 1; hi[G.index] = d["h"].values[idx] / p0[:, None] - 1
            lo[G.index] = d["l"].values[idx] / p0[:, None] - 1; fin[G.index] = d["o"].values[np.minimum(i0 + HEURES, len(d) - 1)] / p0 - 1
        X = X[garde].reset_index(drop=True)
        return X, op[garde], hi[garde], lo[garde], fin[garde]

    def simuler(X, op, hi, lo, fin, sl, tp=None, be=None, suivi=None, suivi_depart=None, plancher=None):
        """Resultat brut (avant frais) de chaque position. sl, tp, be, suivi, suivi_depart : tableaux (fraction du prix) ou None.
        be : des que le plus haut atteint +be, le stop passe au prix d'entree (a partir de l'heure suivante).
        suivi : stop suiveur a (plus haut atteint - suivi), actif quand le plus haut atteint a depasse suivi_depart ; plancher : niveau minimal du suiveur.
        Rend (resultat, sortie) avec sortie = 0 fin des 7 jours, 1 stop, 2 objectif, 3 stop remonte (entree ou suiveur)."""
        n = len(X)
        niveau = np.repeat(-sl[:, None], HEURES, axis=1) if sl is not None else np.full((n, HEURES), -np.inf)
        remonte = np.zeros((n, HEURES), bool)
        pic_avant = np.concatenate([np.zeros((n, 1)), np.maximum.accumulate(hi, axis=1)[:, :-1]], axis=1)   # plus haut atteint AVANT l'heure
        if be is not None:
            m = pic_avant >= be[:, None]
            remonte |= m & (niveau < 0); niveau = np.where(m, np.maximum(niveau, 0.0), niveau)
        if suivi is not None:
            dep = suivi_depart[:, None] if suivi_depart is not None else 0.0
            cand = pic_avant - suivi[:, None]
            if plancher is not None:
                cand = np.maximum(cand, plancher[:, None])
            m = (pic_avant >= dep) & (cand > niveau)
            remonte |= m; niveau = np.where(m, cand, niveau)
        touche_s = lo <= niveau
        i_s = np.where(touche_s.any(axis=1), touche_s.argmax(axis=1), HEURES)
        if tp is not None:
            touche_t = hi >= tp[:, None]
            i_t = np.where(touche_t.any(axis=1), touche_t.argmax(axis=1), HEURES)
        else:
            i_t = np.full(n, HEURES)
        r = fin.copy(); sortie = np.zeros(n, int); lignes = np.arange(n)
        stop = (i_s < HEURES) & (i_s <= i_t)                      # meme heure : le stop d'abord
        js = np.minimum(i_s, HEURES - 1)
        r[stop] = (np.minimum(niveau[lignes, js], op[lignes, js]) - GLISSE)[stop]
        sortie[stop] = np.where(remonte[lignes, js], 3, 1)[stop]
        obj = (i_t < HEURES) & (i_t < i_s)
        if tp is not None:
            jt = np.minimum(i_t, HEURES - 1)
            r[obj] = np.maximum(tp, op[lignes, jt])[obj]          # ouverture au-dessus de l'objectif : on prend l'ouverture
            sortie[obj] = 2
        return r, sortie

    def stats(r, g):
        n = len(r); m = r.mean()
        s = pd.Series(r - m).groupby(g.values).sum(); k = len(s)
        se = np.sqrt(k / (k - 1.0) * (s ** 2).sum()) / n
        return m * 100, (m - 1.96 * se) * 100, (m + 1.96 * se) * 100

    def variantes(X):
        atr = X["atr"].values; n = len(X)
        sl2 = np.clip(2 * atr, SL_MIN, SL_MAX); c = lambda v: np.full(n, v)
        V = [("REGLE ACTUELLE : stop 2 ATR, objectif 3 x stop puis suiveur", dict(sl=sl2, suivi=0.5 * sl2, suivi_depart=3 * sl2, plancher=2.7 * sl2)),
             ("aucun stop, aucun objectif (7 jours)", dict(sl=None))]
        for p in (2, 3, 5, 8, 12, 20):
            V.append(("stop 2 ATR, objectif +%d %%" % p, dict(sl=sl2, tp=c(p / 100.0))))
        for k in (0.5, 1.0, 2.0):
            V.append(("stop 2 ATR, objectif %.1f x stop" % k, dict(sl=sl2, tp=k * sl2)))
        V += [("stop 1 ATR, pas d'objectif", dict(sl=np.clip(atr, 0.015, SL_MAX))),
              ("stop 0,5 ATR, pas d'objectif", dict(sl=np.clip(0.5 * atr, 0.0075, SL_MAX))),
              ("stop 1 ATR, objectif 2 ATR", dict(sl=np.clip(atr, 0.015, SL_MAX), tp=2 * np.clip(atr, 0.015, SL_MAX))),
              ("stop 0,5 ATR, objectif 1 ATR", dict(sl=np.clip(0.5 * atr, 0.0075, SL_MAX), tp=2 * np.clip(0.5 * atr, 0.0075, SL_MAX))),
              ("stop 1 %, objectif 2 % (ce qu'affichait l'ecran)", dict(sl=c(0.01), tp=c(0.02))),
              ("stop 2 ATR, remonte a l'entree apres +1 ATR", dict(sl=sl2, be=atr)),
              ("stop 2 ATR, remonte a l'entree apres +5 %", dict(sl=sl2, be=c(0.05))),
              ("stop 2 ATR, puis suiveur a 1 ATR du plus haut apres +1 ATR", dict(sl=sl2, suivi=atr, suivi_depart=atr)),
              ("stop suiveur a 2 ATR du plus haut des le depart", dict(sl=sl2, suivi=sl2, suivi_depart=c(0.0)))]
        return V, sl2

    def tableau(titre, decalages, grappe):
        X, op, hi, lo, fin = entrees(decalages)
        g = grappe(X["date"]); an = X["date"].dt.year.values; moitie1 = an <= 2022
        V, sl2 = variantes(X)
        print("\n=== %s : %d positions, %d grappes, stop large moyen %.1f %%" % (titre, len(X), g.nunique(), sl2.mean() * 100))
        print("    %-58s %7s %17s %5s %5s %5s %7s %8s | %7s %17s | %8s %8s" % ("variante", "moy %", "intervalle 95 %", "gagn.", "stop", "obj.", "pire %", "annees+", "ecart", "intervalle 95 %", "ec.18-22", "ec.23-26"))
        pic = hi.max(axis=1); large = sl2 >= 0.25
        print("    part des positions dont le plus haut de la semaine atteint l'objectif de la regle actuelle (3 x stop) : %.1f %% ; parmi celles a stop >= 25 %% (%d positions) : %.1f %%" % (
            (pic >= 3 * sl2).mean() * 100, int(large.sum()), (pic[large] >= 3 * sl2[large]).mean() * 100 if large.any() else 0.0))
        print("    part des positions qui passent par +2 %% dans la semaine : %.0f %% ; dont finissent la semaine en perte (sans stop) : %.0f %%" % (
            (pic >= 0.02).mean() * 100, (fin[pic >= 0.02] < 0).mean() * 100))
        ref = None; sorties = {}
        for nom, kw in V + [("MOITIE vendue a +5 %, le reste suit la regle actuelle", None), ("MOITIE vendue a +1 ATR, le reste suit la regle actuelle", None)]:
            if kw is None:
                cible = np.full(len(X), 0.05) if "+5" in nom else X["atr"].values
                a, sa = simuler(X, op, hi, lo, fin, sl=sl2, tp=cible)
                r = 0.5 * a + 0.5 * (ref + FRAIS) - FRAIS; so = sa
            else:
                r, so = simuler(X, op, hi, lo, fin, **kw); r = r - FRAIS
            if ref is None:
                ref = r
            m, b, h = stats(r, g); par_an = pd.Series(r).groupby(an).mean()
            em, eb, eh = stats(r - ref, g) if r is not ref else (0.0, 0.0, 0.0)
            e1 = (r - ref)[moitie1].mean() * 100; e2 = (r - ref)[~moitie1].mean() * 100
            sorties[nom] = (m, b, h, em, eb, eh, e1, e2)
            print("    %-58s %+7.2f [%+6.2f ; %+6.2f] %4.0f%% %4.0f%% %4.0f%% %+7.1f %5d/%-2d | %+7.2f [%+6.2f ; %+6.2f] | %+8.2f %+8.2f" % (
                nom[:58], m, b, h, (r > 0).mean() * 100, np.isin(so, (1, 3)).mean() * 100, (so == 2).mean() * 100, r.min() * 100,
                int((par_an > 0).sum()), len(par_an), em, eb, eh, e1, e2))
        return sorties

    semaine = lambda d: d.dt.tz_localize(None).dt.to_period("W").astype(str)
    R1 = tableau("1. Depart le lundi (comme la mesure qui a justifie la strategie)", (0,), lambda d: d)
    R7 = tableau("2. Depart n'importe quel jour (plus proche du bot, qui entre tous les jours) ; grappes = semaines", tuple(range(7)), semaine)
    print("\n=== 3. Verdict (regle ecrite avant la mesure : ecart positif, intervalle excluant zero, et positif sur les deux moities, dans les DEUX tableaux)")
    retenues = []
    for nom in R1:
        if nom.startswith("REGLE"): continue
        ok = all(R[nom][4] > 0 and R[nom][6] > 0 and R[nom][7] > 0 for R in (R1, R7))
        if ok: retenues.append(nom)
    print("    variantes qui font mieux que la regle actuelle : " + ("; ".join(retenues) if retenues else "AUCUNE"))
    pires = [nom for nom in R1 if not nom.startswith("REGLE") and all(R[nom][5] < 0 for R in (R1, R7))]
    print("    variantes qui font moins bien (intervalle entierement negatif dans les deux tableaux) : " + ("; ".join(pires) if pires else "aucune"))


if __name__ == "__main__":
    f = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rejeu_sorties_hebdo.txt"), "w", encoding="utf-8")
    sys.stdout = _Double(sys.__stdout__, f)
    principal()
    sys.stdout = sys.__stdout__
    f.close()
