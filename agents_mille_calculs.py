#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agents_mille_calculs.py — les outils de calcul des 1000 agents (6/12/2026).

Rien que des calculs : indicateurs techniques, figures de bougies, simulation d'un trade (stop, objectif, duree),
et les statistiques du garde-fou contre la chance (test de moyenne par grappes de jours, Benjamini-Hochberg,
permutations). Bibliotheque standard seule. Aucun acces reseau, aucun fichier, aucun modele d'IA.
"""
import math
import random
from collections import deque

# Frais repris de kraken_paper.py (premier palier Kraken Pro) : achat au marche 0,80 %, vente par ordre limite
# (objectif) 0,40 %, vente au marche (stop, temps) 0,80 %. Le bot a blanc, lui, compte 0,1 % par cote.
FRAIS_ACHAT = 0.80
FRAIS_VENTE_LIMITE = 0.40
FRAIS_VENTE_MARCHE = 0.80
FRAIS_K_MARCHE = FRAIS_ACHAT + FRAIS_VENTE_MARCHE      # 1,60 % aller-retour
FRAIS_K_LIMITE = FRAIS_ACHAT + FRAIS_VENTE_LIMITE      # 1,20 % aller-retour
FRAIS_PAPIER = 0.20                                    # aller-retour du bot a blanc (stop_atr.FRAIS_AR_PCT)
# 13/12/2026 : achat par ordre limite (0,40 %, meme palier que la vente par ordre limite) puis vente au marche (0,80 %).
FRAIS_K_ACHAT_LIMITE = FRAIS_VENTE_LIMITE + FRAIS_VENTE_MARCHE   # 1,20 % aller-retour


# ------------------------------------------------------------------ series de bougies
class Serie:
    """Bougies fermees d'une crypto sur un intervalle. Les indicateurs sont calcules une fois puis gardes."""
    __slots__ = ("sym", "itv", "t", "o", "h", "l", "c", "v", "_m")

    def __init__(self, sym, itv, lignes):
        self.sym, self.itv = sym, int(itv)
        self.t = [int(x[0]) for x in lignes]
        self.o = [float(x[1]) for x in lignes]
        self.h = [float(x[2]) for x in lignes]
        self.l = [float(x[3]) for x in lignes]
        self.c = [float(x[4]) for x in lignes]
        self.v = [float(x[5]) for x in lignes]
        self._m = {}

    def __len__(self):
        return len(self.t)

    def ind(self, nom, *a):
        cle = (nom,) + a
        r = self._m.get(cle)
        if r is None:
            r = self._m[cle] = _INDICATEURS[nom](self, *a)
        return r


class Feuille:
    """Bougies journalieres legeres (instant, ouverture, cloture, volume en dollars) d'une crypto de l'univers large :
    assez pour un classement, dix fois moins de memoire qu'une Serie. Les jours sans echange peuvent manquer."""
    __slots__ = ("sym", "itv", "t", "o", "c", "v", "_m")

    def __init__(self, sym, lignes):
        self.sym, self.itv = sym, 1440
        self.t = [int(x[0]) for x in lignes]
        self.o = [float(x[1]) for x in lignes]
        self.c = [float(x[2]) for x in lignes]
        self.v = [float(x[3]) for x in lignes]
        self._m = {}

    def __len__(self):
        return len(self.t)


def sma(x, n):
    out, s = [None] * len(x), 0.0
    for i, v in enumerate(x):
        s += v
        if i >= n:
            s -= x[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(x, n):
    out = [None] * len(x)
    if len(x) < n:
        return out
    k = 2.0 / (n + 1)
    e = sum(x[:n]) / n
    out[n - 1] = e
    for i in range(n, len(x)):
        e = x[i] * k + e * (1 - k)
        out[i] = e
    return out


def ecart_type(x, n):
    out, s, s2 = [None] * len(x), 0.0, 0.0
    for i, v in enumerate(x):
        s += v
        s2 += v * v
        if i >= n:
            s -= x[i - n]
            s2 -= x[i - n] ** 2
        if i >= n - 1:
            out[i] = math.sqrt(max(0.0, s2 / n - (s / n) ** 2))
    return out


def _glissant(x, n, plus_haut):
    """Plus haut (ou plus bas) des n dernieres valeurs, bougie courante comprise."""
    out, q = [None] * len(x), deque()
    for i, v in enumerate(x):
        while q and ((x[q[-1]] <= v) if plus_haut else (x[q[-1]] >= v)):
            q.pop()
        q.append(i)
        if q[0] <= i - n:
            q.popleft()
        if i >= n - 1:
            out[i] = x[q[0]]
    return out


def _avant(x):
    """Decale d'une bougie : la valeur connue AVANT la bougie courante."""
    return [None] + x[:-1]


def _rsi(S, n):
    c, out = S.c, [None] * len(S.c)
    if len(c) <= n:
        return out
    g = p = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]
        g += max(d, 0.0)
        p += max(-d, 0.0)
    g, p = g / n, p / n
    out[n] = 100.0 if p == 0 else 100.0 - 100.0 / (1 + g / p)
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (n - 1) + max(d, 0.0)) / n
        p = (p * (n - 1) + max(-d, 0.0)) / n
        out[i] = 100.0 if p == 0 else 100.0 - 100.0 / (1 + g / p)
    return out


def _tr(S):
    h, l, c = S.h, S.l, S.c
    return [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]


def _lisse(x, n):
    """Moyenne de Wilder."""
    out = [None] * len(x)
    if len(x) < n:
        return out
    a = sum(x[:n]) / n
    out[n - 1] = a
    for i in range(n, len(x)):
        a = (a * (n - 1) + x[i]) / n
        out[i] = a
    return out


def _atr_pct(S, n):
    a, c = _lisse(S.ind("tr"), n), S.c
    return [None if a[i] is None or c[i] <= 0 else a[i] / c[i] * 100.0 for i in range(len(c))]


def _macd(S):
    c = S.c
    a, b = ema(c, 12), ema(c, 26)
    m = [None if a[i] is None or b[i] is None else a[i] - b[i] for i in range(len(c))]
    debut = next((i for i, v in enumerate(m) if v is not None), len(c))
    s = [None] * debut + ema(m[debut:], 9)
    return [None if m[i] is None or s[i] is None else m[i] - s[i] for i in range(len(c))]


def _z(S, n):
    m, e, c = S.ind("sma", n), S.ind("std", n), S.c
    return [None if m[i] is None or not e[i] else (c[i] - m[i]) / e[i] for i in range(len(c))]


def _stoch(S, n):
    hh, ll, c = S.ind("max_h", n), S.ind("min_l", n), S.c
    return [None if hh[i] is None or hh[i] <= ll[i] else (c[i] - ll[i]) / (hh[i] - ll[i]) * 100.0 for i in range(len(c))]


def _cci(S, n):
    tp = [(S.h[i] + S.l[i] + S.c[i]) / 3.0 for i in range(len(S.c))]
    m = sma(tp, n)
    out = [None] * len(tp)
    for i in range(n - 1, len(tp)):
        d = sum(abs(tp[j] - m[i]) for j in range(i - n + 1, i + 1)) / n
        out[i] = (tp[i] - m[i]) / (0.015 * d) if d else 0.0
    return out


def _adx(S, n):
    h, l = S.h, S.l
    pdm, mdm = [0.0], [0.0]
    for i in range(1, len(h)):
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm.append(up if up > dn and up > 0 else 0.0)
        mdm.append(dn if dn > up and dn > 0 else 0.0)
    tr, p, m = _lisse(S.ind("tr"), n), _lisse(pdm, n), _lisse(mdm, n)
    dx, pdi, mdi = [], [None] * len(h), [None] * len(h)
    for i in range(len(h)):
        if tr[i] is None or not tr[i]:
            dx.append(0.0)
            continue
        pdi[i], mdi[i] = 100.0 * p[i] / tr[i], 100.0 * m[i] / tr[i]
        s = pdi[i] + mdi[i]
        dx.append(100.0 * abs(pdi[i] - mdi[i]) / s if s else 0.0)
    a = [None] * (n - 1) + _lisse(dx[n - 1:], n) if len(h) >= 2 * n else [None] * len(h)
    return a, pdi, mdi


def _mfi(S, n):
    tp = [(S.h[i] + S.l[i] + S.c[i]) / 3.0 for i in range(len(S.c))]
    pos, neg = [0.0], [0.0]
    for i in range(1, len(tp)):
        f = tp[i] * S.v[i]
        pos.append(f if tp[i] > tp[i - 1] else 0.0)
        neg.append(f if tp[i] < tp[i - 1] else 0.0)
    sp, sn = sma(pos, n), sma(neg, n)
    return [None if sp[i] is None else (100.0 if not sn[i] else 100.0 - 100.0 / (1 + sp[i] / sn[i])) for i in range(len(tp))]


def _var(S, n):
    """Variation en % sur n bougies (cloture a cloture)."""
    c = S.c
    return [None] * n + [(c[i] / c[i - n] - 1.0) * 100.0 if c[i - n] > 0 else None for i in range(n, len(c))]


def _serie_coul(S, verte):
    """Nombre de bougies vertes (ou rouges) de suite, bougie courante comprise."""
    out, k = [], 0
    for i in range(len(S.c)):
        ok = S.c[i] > S.o[i] if verte else S.c[i] < S.o[i]
        k = k + 1 if ok else 0
        out.append(k)
    return out


def _vol_ratio(S, n):
    m = _avant(sma(S.v, n))
    return [None if m[i] is None or m[i] <= 0 else S.v[i] / m[i] for i in range(len(S.v))]


_INDICATEURS = {
    "sma": lambda S, n: sma(S.c, n),
    "ema": lambda S, n: ema(S.c, n),
    "std": lambda S, n: ecart_type(S.c, n),
    "rsi": _rsi,
    "tr": _tr,
    "atr": _atr_pct,
    "macd": _macd,
    "z": _z,
    "stoch": _stoch,
    "cci": _cci,
    "adx": _adx,
    "mfi": _mfi,
    "var": _var,
    "max_h": lambda S, n: _glissant(S.h, n, True),
    "min_l": lambda S, n: _glissant(S.l, n, False),
    "max_c": lambda S, n: _glissant(S.c, n, True),
    "min_c": lambda S, n: _glissant(S.c, n, False),
    "haut_avant": lambda S, n: _avant(_glissant(S.h, n, True)),     # plus haut des n bougies PRECEDENTES
    "bas_avant": lambda S, n: _avant(_glissant(S.l, n, False)),
    "vertes": lambda S: _serie_coul(S, True),
    "rouges": lambda S: _serie_coul(S, False),
    "vol_ratio": _vol_ratio,
    "corps_moy": lambda S, n: _avant(sma([abs(S.c[i] - S.o[i]) for i in range(len(S.c))], n)),
    "largeur": lambda S, n: [None if a is None or not b else 4.0 * a / b * 100.0 for a, b in zip(S.ind("std", n), S.ind("sma", n))],
}


def _passe(x, seuil, vers_le_bas):
    """Indices ou la valeur franchit le seuil (elle etait de l'autre cote a la bougie d'avant)."""
    out = []
    for i in range(1, len(x)):
        a, b = x[i - 1], x[i]
        if a is None or b is None:
            continue
        if (a >= seuil > b) if vers_le_bas else (a <= seuil < b):
            out.append(i)
    return out


def _croise(x, y, vers_le_haut=True):
    out = []
    for i in range(1, len(x)):
        if None in (x[i], y[i], x[i - 1], y[i - 1]):
            continue
        d0, d1 = x[i - 1] - y[i - 1], x[i] - y[i]
        if (d0 <= 0 < d1) if vers_le_haut else (d0 >= 0 > d1):
            out.append(i)
    return out


def _ou(x, test):
    return [i for i, v in enumerate(x) if v is not None and test(v)]


# ------------------------------------------------------------------ evenements d'indicateurs
def ev_indicateur(S, nom):
    c, n = S.c, len(S.c)
    if nom == "rsi14_sous_30":
        return _passe(S.ind("rsi", 14), 30.0, True)
    if nom == "rsi14_sur_70":
        return _passe(S.ind("rsi", 14), 70.0, False)
    if nom == "rsi7_sous_20":
        return _passe(S.ind("rsi", 7), 20.0, True)
    if nom == "rsi14_ressort_30":
        return _passe(S.ind("rsi", 14), 30.0, False)
    if nom == "macd_haussier":
        return _passe(S.ind("macd"), 0.0, False)
    if nom == "macd_baissier":
        return _passe(S.ind("macd"), 0.0, True)
    if nom == "prix_sur_sma20":
        return _croise(c, S.ind("sma", 20), True)
    if nom == "croix_doree":
        return _croise(S.ind("sma", 20), S.ind("sma", 50), True)
    if nom == "croix_mort":
        return _croise(S.ind("sma", 20), S.ind("sma", 50), False)
    if nom == "ema9_sur_ema21":
        return _croise(S.ind("ema", 9), S.ind("ema", 21), True)
    if nom == "boll_sous_basse":
        return _passe(S.ind("z", 20), -2.0, True)
    if nom == "boll_sur_haute":
        return _passe(S.ind("z", 20), 2.0, False)
    if nom == "stoch_ressort_20":
        return _passe(S.ind("stoch", 14), 20.0, False)
    if nom == "cci_sous_100":
        return _passe(S.ind("cci", 20), -100.0, True)
    if nom == "cci_sur_100":
        return _passe(S.ind("cci", 20), 100.0, False)
    if nom == "adx_fort_haussier":
        a, p, m = S.ind("adx", 14)
        return [i for i in _passe(a, 25.0, False) if p[i] is not None and p[i] > m[i]]
    if nom == "donchian_haut_20":
        hh = S.ind("haut_avant", 20)
        return [i for i in range(1, n) if hh[i] is not None and c[i] > hh[i] and not (hh[i - 1] is not None and c[i - 1] > hh[i - 1])]
    if nom == "donchian_bas_20":
        ll = S.ind("bas_avant", 20)
        return [i for i in range(1, n) if ll[i] is not None and c[i] < ll[i] and not (ll[i - 1] is not None and c[i - 1] < ll[i - 1])]
    if nom == "mfi_sous_20":
        return _passe(S.ind("mfi", 14), 20.0, True)
    if nom == "boll_compression":
        w = S.ind("largeur", 20)
        bas = _avant(_glissant([v if v is not None else 1e9 for v in w], 100, False))
        return [i for i in range(120, n) if w[i] is not None and bas[i] is not None and w[i] < bas[i]]
    raise KeyError(nom)


# ------------------------------------------------------------------ figures de bougies
def ev_figure(S, nom):
    o, h, l, c = S.o, S.h, S.l, S.c
    n = len(c)
    cm = S.ind("corps_moy", 20)
    out = []
    for i in range(22, n):
        e = h[i] - l[i]
        if e <= 0 or cm[i] is None or cm[i] <= 0:
            continue
        corps = abs(c[i] - o[i])
        haut_corps, bas_corps = max(o[i], c[i]), min(o[i], c[i])
        mh, mb = h[i] - haut_corps, bas_corps - l[i]
        vert, rouge = c[i] > o[i], c[i] < o[i]
        o1, h1, l1, c1 = o[i - 1], h[i - 1], l[i - 1], c[i - 1]
        corps1 = abs(c1 - o1)
        vert1, rouge1 = c1 > o1, c1 < o1
        o2, c2 = o[i - 2], c[i - 2]
        ok = False
        if nom == "marteau":
            ok = corps >= 0.1 * e and mb >= 2 * corps and mh <= 0.15 * e
        elif nom == "marteau_inverse":
            ok = corps >= 0.1 * e and mh >= 2 * corps and mb <= 0.15 * e
        elif nom == "doji":
            ok = corps < 0.1 * e and mh >= 0.25 * e and mb >= 0.25 * e
        elif nom == "doji_libellule":
            ok = corps < 0.1 * e and mb >= 0.65 * e
        elif nom == "doji_tombale":
            ok = corps < 0.1 * e and mh >= 0.65 * e
        elif nom == "toupie":
            ok = 0.1 * e <= corps <= 0.3 * e and mh >= 0.25 * e and mb >= 0.25 * e
        elif nom == "marubozu_vert":
            ok = vert and corps >= 0.9 * e and corps >= cm[i]
        elif nom == "marubozu_rouge":
            ok = rouge and corps >= 0.9 * e and corps >= cm[i]
        elif nom == "avalement_haussier":
            ok = rouge1 and vert and c[i] > o1 and o[i] <= c1 and corps > corps1 > 0
        elif nom == "avalement_baissier":
            ok = vert1 and rouge and c[i] < o1 and o[i] >= c1 and corps > corps1 > 0
        elif nom == "harami_haussier":
            ok = rouge1 and vert and corps1 >= cm[i] and haut_corps < o1 and bas_corps > c1 and corps <= 0.6 * corps1
        elif nom == "harami_baissier":
            ok = vert1 and rouge and corps1 >= cm[i] and haut_corps < c1 and bas_corps > o1 and corps <= 0.6 * corps1
        elif nom == "ligne_percante":
            ok = rouge1 and vert and corps1 >= cm[i] and o[i] <= c1 and (o1 + c1) / 2 < c[i] < o1
        elif nom == "nuage_noir":
            ok = vert1 and rouge and corps1 >= cm[i] and o[i] >= c1 and o1 < c[i] < (o1 + c1) / 2
        elif nom == "etoile_matin":
            ok = c2 < o2 and (o2 - c2) >= cm[i] and corps1 <= 0.4 * (o2 - c2) and vert and c[i] > (o2 + c2) / 2
        elif nom == "etoile_soir":
            ok = c2 > o2 and (c2 - o2) >= cm[i] and corps1 <= 0.4 * (c2 - o2) and rouge and c[i] < (o2 + c2) / 2
        elif nom == "trois_soldats":
            ok = vert and vert1 and c2 > o2 and c[i] > c1 > c2 and min(corps, corps1, c2 - o2) >= 0.6 * cm[i]
        elif nom == "trois_corbeaux":
            ok = rouge and rouge1 and c2 < o2 and c[i] < c1 < c2 and min(corps, corps1, o2 - c2) >= 0.6 * cm[i]
        elif nom == "pince_basse":
            ok = rouge1 and vert and abs(l[i] - l1) <= 0.1 * cm[i] and min(corps, corps1) >= 0.5 * cm[i]
        elif nom == "pince_haute":
            ok = vert1 and rouge and abs(h[i] - h1) <= 0.1 * cm[i] and min(corps, corps1) >= 0.5 * cm[i]
        elif nom == "bougie_interieure":
            ok = h[i] < h1 and l[i] > l1 and (h1 - l1) >= 1.5 * cm[i]
        elif nom == "exterieure_verte":
            ok = vert and h[i] > h1 and l[i] < l1 and corps >= cm[i]
        elif nom == "exterieure_rouge":
            ok = rouge and h[i] > h1 and l[i] < l1 and corps >= cm[i]
        elif nom == "grande_verte":
            ok = vert and corps >= 2.5 * cm[i]
        elif nom == "grande_rouge":
            ok = rouge and corps >= 2.5 * cm[i]
        else:
            raise KeyError(nom)
        if ok:
            out.append(i)
    return out


def filtre_contexte(S, indices, contexte, recul=10):
    """Garde les figures apparues apres une baisse (ou une hausse) sur les `recul` bougies precedentes."""
    c = S.c
    if contexte == "baisse":
        return [i for i in indices if i > recul and c[i - 1] < c[i - 1 - recul]]
    return [i for i in indices if i > recul and c[i - 1] > c[i - 1 - recul]]


# ------------------------------------------------------------------ evenements de scenario (une crypto)
def ev_scenario(S, nom, a=None, b=None):
    o, h, l, c = S.o, S.h, S.l, S.c
    n = len(c)
    if nom == "chute":            # baisse d'au moins a % sur b bougies (premiere bougie ou le seuil est franchi)
        v = S.ind("var", b)
        return [i for i in range(1, n) if v[i] is not None and v[i] <= -a and not (v[i - 1] is not None and v[i - 1] <= -a)]
    if nom == "hausse":
        v = S.ind("var", b)
        return [i for i in range(1, n) if v[i] is not None and v[i] >= a and not (v[i - 1] is not None and v[i - 1] >= a)]
    if nom == "en_hausse":        # etat, pas franchissement : cloture au-dessus de celle d'il y a b bougies (+ a %).
        v = S.ind("var", b)       # cas_apres ne garde qu'un achat a la fois par crypto : un essai par duree de tenue
        return [i for i in range(n) if v[i] is not None and v[i] > a]
    if nom in ("chute_atr", "hausse_atr"):   # mouvement d'au moins a fois l'ATR 14 sur b bougies
        v, at = S.ind("var", b), S.ind("atr", 14)
        sens = -1.0 if nom == "chute_atr" else 1.0
        fort = [v[i] is not None and i >= b and at[i - b] is not None and sens * v[i] >= a * at[i - b] for i in range(n)]
        return [i for i in range(1, n) if fort[i] and not fort[i - 1]]
    if nom == "rouges":
        return _ou(S.ind("rouges"), lambda k: k == a)
    if nom == "vertes":
        return _ou(S.ind("vertes"), lambda k: k == a)
    if nom == "plus_haut":
        hh = S.ind("haut_avant", a)
        return [i for i in range(1, n) if hh[i] is not None and c[i] > hh[i] and not (hh[i - 1] is not None and c[i - 1] > hh[i - 1])]
    if nom == "plus_bas":
        ll = S.ind("bas_avant", a)
        return [i for i in range(1, n) if ll[i] is not None and c[i] < ll[i] and not (ll[i - 1] is not None and c[i - 1] < ll[i - 1])]
    if nom == "volume_vert":
        r = S.ind("vol_ratio", b or 24)
        return [i for i in range(n) if r[i] is not None and r[i] >= a and c[i] > o[i]]
    if nom == "volume_rouge":
        r = S.ind("vol_ratio", b or 24)
        return [i for i in range(n) if r[i] is not None and r[i] >= a and c[i] < o[i]]
    if nom == "volume_fort":
        return _ou(S.ind("vol_ratio", b or 24), lambda r: r >= a)
    if nom == "volume_calme":
        r = S.ind("vol_ratio", 24)
        return [i for i in range(1, n) if r[i] is not None and r[i] <= a and not (r[i - 1] is not None and r[i - 1] <= a)]
    if nom in ("bougie_geante_verte", "bougie_geante_rouge"):
        at = S.ind("atr", 14)
        vert = nom.endswith("verte")
        return [i for i in range(1, n) if at[i - 1] is not None and c[i - 1] > 0 and (h[i] - l[i]) / c[i - 1] * 100.0 >= a * at[i - 1]
                and ((c[i] > o[i]) if vert else (c[i] < o[i]))]
    if nom == "compression":      # etendue des a dernieres bougies au plus etroit depuis b bougies
        hh, ll = S.ind("max_h", a), S.ind("min_l", a)
        e = [None if hh[i] is None or c[i] <= 0 else (hh[i] - ll[i]) / c[i] for i in range(n)]
        bas = _avant(_glissant([v if v is not None else 1e9 for v in e], b, False))
        return [i for i in range(a + b, n) if e[i] is not None and e[i] < bas[i]]
    if nom == "meche_basse":
        return [i for i in range(n) if l[i] > 0 and (min(o[i], c[i]) - l[i]) / l[i] * 100.0 >= a]
    if nom == "meche_haute":
        return [i for i in range(n) if c[i] > 0 and (h[i] - max(o[i], c[i])) / c[i] * 100.0 >= a]
    if nom == "reprise_en_v":     # chute d'au moins a % en 6 bougies, puis la moitie reprise en 3 bougies
        out = []
        for i in range(9, n):
            creux = min(l[i - 3:i + 1])
            depart = c[i - 9]
            if depart > 0 and (creux / depart - 1) * 100.0 <= -a and c[i] >= creux + 0.5 * (depart - creux) and c[i - 1] < creux + 0.5 * (depart - creux):
                out.append(i)
        return out
    if nom == "fausse_cassure_haut":
        hh = S.ind("haut_avant", a)
        return [i for i in range(4, n) if hh[i - 3] is not None and max(h[i - 3:i]) > hh[i - 3] and c[i] < hh[i - 3] and c[i - 1] >= hh[i - 3]]
    if nom == "fausse_cassure_bas":
        ll = S.ind("bas_avant", a)
        return [i for i in range(4, n) if ll[i - 3] is not None and min(l[i - 3:i]) < ll[i - 3] and c[i] > ll[i - 3] and c[i - 1] <= ll[i - 3]]
    if nom == "sortie_de_range":  # cassure du plus haut de a bougies alors que leur etendue etait sous b %
        hh, ll = S.ind("haut_avant", a), S.ind("bas_avant", a)
        return [i for i in range(1, n) if hh[i] is not None and ll[i] > 0 and (hh[i] / ll[i] - 1) * 100.0 <= b and c[i] > hh[i] and c[i - 1] <= hh[i]]
    if nom == "repli_sur_moyenne":
        m20, m50 = S.ind("sma", 20), S.ind("sma", 50)
        return [i for i in range(1, n) if m50[i] is not None and c[i] > m50[i] and m20[i] > m50[i] and l[i] <= m20[i] < c[i] and l[i - 1] > m20[i - 1]]
    if nom == "rsi_bas_en_tendance":
        r, m = S.ind("rsi", 14), S.ind("sma", b)
        return [i for i in range(1, n) if r[i] is not None and m[i] is not None and r[i] < a <= (r[i - 1] if r[i - 1] is not None else 0) and c[i] > m[i]]
    if nom == "sur_moyenne":      # etat : cloture au-dessus de sa moyenne a (13/12/2026)
        m = S.ind("sma", a)
        return [i for i in range(n) if m[i] is not None and c[i] > m[i]]
    if nom == "croix_moyennes":   # la moyenne a passe au-dessus de la moyenne b
        return _croise(S.ind("sma", a), S.ind("sma", b), True)
    if nom == "double_hausse":    # etat : cloture au-dessus de celle d'il y a a bougies ET de celle d'il y a b bougies
        va, vb = S.ind("var", a), S.ind("var", b)
        return [i for i in range(n) if va[i] is not None and vb[i] is not None and va[i] > 0 and vb[i] > 0]
    if nom == "accord":           # etat : au moins a signaux de tendance sur 5 (voir signaux_tendance)
        k = signaux_tendance(S)
        return [i for i in range(n) if k[i] is not None and k[i] >= a]
    if nom == "prix_sur_moyenne":
        return _croise(c, S.ind("sma", a), True)
    if nom == "prix_sous_moyenne":
        return _croise(c, S.ind("sma", a), False)
    if nom == "rsi_sous":
        return _passe(S.ind("rsi", 14), float(a), True)
    if nom == "gap_weekend":      # dimanche 21 h UTC, baisse d'au moins a % depuis vendredi 21 h UTC (bougies d'une heure)
        out = []
        for i in range(48, n):
            jour, heure = (S.t[i] // 86400 + 4) % 7, (S.t[i] % 86400) // 3600      # 0 = dimanche
            if jour == 0 and heure == 21 and c[i - 48] > 0 and (c[i] / c[i - 48] - 1) * 100.0 <= -a:
                out.append(i)
        return out
    raise KeyError(nom)


def signaux_tendance(S):
    """Par bougie : combien de ces cinq signaux sont allumes (None tant que la moyenne 200 n'existe pas) :
    cloture au-dessus de celle d'il y a 28 bougies, au-dessus de la moyenne 50, au-dessus de la moyenne 200,
    moyenne 50 au-dessus de la moyenne 200, RSI 14 au-dessus de 50."""
    def calcul():
        c, v, m50, m200, r = S.c, S.ind("var", 28), S.ind("sma", 50), S.ind("sma", 200), S.ind("rsi", 14)
        out = []
        for i in range(len(c)):
            if m200[i] is None or v[i] is None or r[i] is None:
                out.append(None)
            else:
                out.append((v[i] > 0) + (c[i] > m50[i]) + (c[i] > m200[i]) + (m50[i] > m200[i]) + (r[i] > 50))
        return out
    cle = ("signaux_tendance",)
    if cle not in S._m:
        S._m[cle] = calcul()
    return S._m[cle]


# ------------------------------------------------------------------ cas : ce qui se passe apres un evenement
def cas_apres(S, indices, horizon, retard=0, pas=None):
    """Achat a l'ouverture de la bougie qui suit l'evenement (aucune information du futur), revente a la cloture
    `horizon` bougies plus tard. Un seul achat a la fois par crypto. Rend [(instant, variation brute en %, crypto)].
    `pas` (secondes par bougie) : si donne, un cas dont les bougies ne se suivent pas sans trou est ecarte."""
    out, libre, n = [], -1, len(S.c)
    o, c, t = S.o, S.c, S.t
    for i in indices:
        if i < libre:
            continue
        e, s = i + 1 + retard, i + retard + horizon
        if s >= n:
            break
        if pas is not None and t[s] - t[i] != (s - i) * pas:
            continue
        if o[e] > 0:
            out.append((t[e], (c[s] / o[e] - 1.0) * 100.0, S.sym))
            libre = s
    return out


def cas_limite(S, indices, horizon, decote, retard=0):
    """Comme cas_apres, mais l'achat est un ordre limite pose a `decote` % sous la cloture de la bougie du signal et
    valable pendant la seule bougie suivante. Il n'est servi que si le prix descend SOUS la limite (bas strictement
    inferieur) ; servi au prix limite, ou a l'ouverture si elle est deja plus basse. Non servi : aucun cas (et la
    crypto reste libre pour le signal suivant). Revente a la cloture `horizon` bougies apres le signal, comme
    cas_apres. Rend ([(instant, variation brute en %, crypto)], nombre de signaux tentes)."""
    out, libre, n, tentes = [], -1, len(S.c), 0
    o, l, c, t = S.o, S.l, S.c, S.t
    for i in indices:
        if i < libre:
            continue
        e, s = i + 1 + retard, i + retard + horizon
        if s >= n:
            break
        limite = c[e - 1] * (1.0 - decote / 100.0)
        if limite <= 0:
            continue
        tentes += 1
        if l[e] < limite:
            prix = min(limite, o[e]) if o[e] > 0 else limite
            out.append((t[e], (c[s] / prix - 1.0) * 100.0, S.sym))
            libre = s
    return out, tentes


def cas_temoins(S, horizon):
    """Achats « n'importe quand » : une fenetre de meme duree toutes les `horizon` bougies."""
    cle = ("temoins", horizon)
    r = S._m.get(cle)
    if r is None:
        o, c, t, n = S.o, S.c, S.t, len(S.c)
        r = S._m[cle] = [(t[j], (c[j + horizon - 1] / o[j] - 1.0) * 100.0, S.sym)
                         for j in range(30, n - horizon + 1, max(1, horizon)) if o[j] > 0]
    return r


# ------------------------------------------------------------------ simulation d'un trade
def simuler(S, i, stop, objectif, duree, atr=None, suiveur=None, be=None, partiel=None, stop_cloture=False, stagnation=None):
    """Joue un achat a l'ouverture de la bougie i. stop et objectif en % ; duree en bougies.
    suiveur : distance du stop suiveur en % ; be : gain (en multiples du stop) a partir duquel le stop remonte au prix
    d'achat ; partiel : gain (en multiples du stop) ou la moitie est vendue ; stop_cloture : le stop ne joue que sur
    une cloture ; stagnation : sortie si le trade n'est pas en gain apres ce nombre de bougies.
    Stop et objectif dans la meme bougie : on compte le stop (prudent).
    Rend (variation brute %, frais Kraken %, stop touche, bougies tenues) ou None s'il manque des bougies."""
    o, h, l, c, n = S.o, S.h, S.l, S.c, len(S.c)
    if i + duree > n or o[i] <= 0:
        return None
    px = o[i]
    niveau_stop = px * (1 - stop / 100.0)
    niveau_obj = px * (1 + objectif / 100.0)
    reste, acquis, frais_vente = 1.0, 0.0, 0.0
    pic = px
    for k in range(duree):
        j = i + k
        touche = (c[j] <= niveau_stop) if stop_cloture else (l[j] <= niveau_stop)
        if touche:
            sortie = c[j] if stop_cloture else min(niveau_stop, o[j])
            acquis += reste * (sortie / px - 1.0) * 100.0
            frais_vente += reste * FRAIS_VENTE_MARCHE
            return acquis, FRAIS_ACHAT + frais_vente, niveau_stop < px, k + 1
        if partiel is not None and reste == 1.0 and h[j] >= px * (1 + partiel * stop / 100.0):
            acquis += 0.5 * partiel * stop
            frais_vente += 0.5 * FRAIS_VENTE_LIMITE
            reste = 0.5
        if h[j] >= niveau_obj:
            acquis += reste * objectif
            frais_vente += reste * FRAIS_VENTE_LIMITE
            return acquis, FRAIS_ACHAT + frais_vente, False, k + 1
        pic = max(pic, h[j])
        if be is not None and pic >= px * (1 + be * stop / 100.0):
            niveau_stop = max(niveau_stop, px)
        if suiveur is not None:
            niveau_stop = max(niveau_stop, pic * (1 - suiveur / 100.0))
        if stagnation is not None and k + 1 == stagnation and c[j] <= px:
            acquis += reste * (c[j] / px - 1.0) * 100.0
            frais_vente += reste * FRAIS_VENTE_MARCHE
            return acquis, FRAIS_ACHAT + frais_vente, False, k + 1
    fin = c[i + duree - 1]
    acquis += reste * (fin / px - 1.0) * 100.0
    frais_vente += reste * FRAIS_VENTE_MARCHE
    return acquis, FRAIS_ACHAT + frais_vente, False, duree


# ------------------------------------------------------------------ statistiques
def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
        c = 1.0 + aa / c
        c = c if abs(c) > 1e-300 else 1e-300
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
        c = 1.0 + aa / c
        c = c if abs(c) > 1e-300 else 1e-300
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-12:
            break
    return h


def _beta_inc(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def p_student(t, ddl):
    """Probabilite qu'une loi de Student a `ddl` degres de liberte depasse t (un seul cote)."""
    if ddl < 1:
        return 1.0
    x = ddl / (ddl + t * t)
    p = 0.5 * _beta_inc(ddl / 2.0, 0.5, x)
    return p if t >= 0 else 1.0 - p


def moyenne_grappes(valeurs, grappes):
    """(moyenne, erreur type par grappes, nombre de grappes). Les cas d'un meme jour ne sont pas des preuves
    independantes : l'erreur est calculee sur les sommes par grappe, comme le fait laboratoire.py."""
    n = len(valeurs)
    if not n:
        return None, None, 0
    m = sum(valeurs) / n
    sommes = {}
    for v, g in zip(valeurs, grappes):
        sommes[g] = sommes.get(g, 0.0) + (v - m)
    k = len(sommes)
    if k < 2:
        return m, None, k
    se = math.sqrt((k / (k - 1.0)) * sum(s * s for s in sommes.values())) / n
    return m, se, k


def tester(cas, temoins=None):
    """Test « l'effet moyen est-il positif ? ». cas et temoins : listes de (valeur, grappe).
    Rend {'effet', 'se', 'grappes', 'p', 'n', 'n_temoins'} ; p vaut None si le calcul est impossible."""
    r = {"effet": None, "se": None, "grappes": 0, "p": None, "n": len(cas), "n_temoins": len(temoins or [])}
    if not cas:
        return r
    m, se, k = moyenne_grappes([x[0] for x in cas], [x[1] for x in cas])
    r["effet"], r["grappes"] = m, k
    if temoins is not None:
        if not temoins:
            r["effet"] = None
            return r
        m2, se2, k2 = moyenne_grappes([x[0] for x in temoins], [x[1] for x in temoins])
        r["effet"] = m - m2
        r["grappes"] = min(k, k2)
        if se is None or se2 is None:
            return r
        se = math.sqrt(se * se + se2 * se2)
    if se is None:
        return r
    r["se"] = se
    if se <= 1e-12:
        return r                       # valeurs sans variation : pas de test possible
    r["p"] = p_student(r["effet"] / se, r["grappes"] - 1)
    return r


def benjamini_hochberg(p_par_cle, q):
    """Cles retenues au taux de fausses decouvertes q (procedure de Benjamini-Hochberg)."""
    tri = sorted((p, k) for k, p in p_par_cle.items() if p is not None)
    m = len(tri)
    dernier = -1
    for rang, (p, _) in enumerate(tri, 1):
        if p <= q * rang / m:
            dernier = rang
    return {k for _, k in tri[:max(dernier, 0)]}


def p_permutation(valeurs, grappes, tirages=2000, graine=0):
    """Test par changement de signe des grappes : part des tirages au hasard ou la moyenne fait au moins aussi bien."""
    sommes = {}
    for v, g in zip(valeurs, grappes):
        sommes[g] = sommes.get(g, 0.0) + v
    s = list(sommes.values())
    if len(s) < 2:
        return None
    reel = sum(s)
    alea = random.Random(graine)
    mieux = 0
    for _ in range(tirages):
        if sum(v if alea.random() < 0.5 else -v for v in s) >= reel:
            mieux += 1
    return (mieux + 1.0) / (tirages + 1.0)


# ------------------------------------------------------------------ suivi lu tous les jours (13/12/2026)
MARGE_ALPHA = 0.05     # risque total de se tromper, tous les jours de lecture confondus (les deux sens ensemble)
MARGE_R = 1.0 / 30.0   # reglage du melange : la marge est la plus serree autour de 30 grappes


def marge_valable(grappes, alpha=MARGE_ALPHA, r=MARGE_R):
    """Nombre d'erreurs types a retirer (ou ajouter) a la moyenne pour que la conclusion reste vraie MEME si on
    regarde le resultat tous les jours et qu'on s'arrete des qu'il plait (frontiere « melange normal » des tests
    sequentiels). Une marge fixe de 2 erreurs types n'est juste que pour UNE lecture : lue chaque jour pendant un an,
    elle finit par dire « confirme » ou « contredit » par pur hasard. Mesure par simulation (1000 carnets sans effet
    reel, lus chaque jour pendant un an, valeurs a queues epaisses, cas groupes) : « confirme » a tort moins de 2 %,
    « contredit » a tort moins de 3 %. None s'il y a moins de 2 grappes."""
    k = int(grappes or 0)
    if k < 2:
        return None
    return math.sqrt(((1.0 + k * r) / (k * r)) * (2.0 * math.log(1.0 / alpha) + math.log(1.0 + k * r)))


def bornes_valables(valeurs, grappes, alpha=MARGE_ALPHA):
    """(moyenne, borne basse, borne haute, nombre de grappes) avec la marge de marge_valable."""
    m, se, k = moyenne_grappes(valeurs, grappes)
    c = marge_valable(k, alpha)
    if m is None or se is None or c is None:
        return m, None, None, k
    return m, m - c * se, m + c * se, k


# ------------------------------------------------------------------ classement entre cryptos (13/12/2026)
JOUR_S = 86400


def _score(F, i, idx, critere, L):
    """Note de la crypto a la bougie i, calculee avec les seules bougies deja fermees. None si une bougie manque."""
    t, c = F.t, F.c
    if critere in ("elan", "elan_saute"):
        j = idx.get(t[i] - L * JOUR_S)
        k = i if critere == "elan" else idx.get(t[i] - 7 * JOUR_S)
        if j is None or k is None or c[j] <= 0:
            return None
        return c[k] / c[j] - 1.0
    if i < L or t[i] - t[i - L] != L * JOUR_S:
        return None                                   # fenetre trouee : pas de note
    if critere == "pres_sommet":
        haut = max(c[i - L + 1:i + 1])
        return c[i] / haut if haut > 0 else None
    if critere == "volume_monte":
        court, long_ = sum(F.v[i - 6:i + 1]) / 7.0, sum(F.v[i - L + 1:i + 1]) / float(L)
        return court / long_ if long_ > 0 else None
    if critere == "calme":                            # la moins agitee d'abord
        r = [c[k] / c[k - 1] - 1.0 for k in range(i - L + 1, i + 1) if c[k - 1] > 0]
        if len(r) < L:
            return None
        m = sum(r) / len(r)
        return -math.sqrt(sum((x - m) ** 2 for x in r) / len(r))
    raise KeyError(critere)


def classement(feuilles, critere, L, univers=None, jours_volume=30, minimum=10):
    """{crypto: {instant: (rang, nombre de classees)}} ; rang 1 = la mieux notee. Point dans le temps : la note d'un
    jour n'utilise que les clotures jusqu'a ce jour. `feuilles` : objets avec sym, t, c (et v, en dollars, si
    `univers` est donne). `univers` = N : seules les N cryptos les plus echangees des `jours_volume` derniers jours
    (a cette date, cryptos retirees de la cote depuis comprises) sont classees. Un jour ou moins de `minimum` cryptos
    ont une note n'est pas classe."""
    par_jour = {}
    for F in feuilles:
        idx = {t: i for i, t in enumerate(F.t)}
        vol, somme = None, 0.0
        if univers:
            vol = [None] * len(F.t)
            for i in range(len(F.t)):
                somme += F.v[i]
                if i >= jours_volume:
                    somme -= F.v[i - jours_volume]
                if i >= jours_volume - 1 and F.t[i] - F.t[i - jours_volume + 1] <= 1.5 * jours_volume * JOUR_S:
                    vol[i] = somme / jours_volume
        for i in range(len(F.t)):
            if univers and (vol[i] is None or vol[i] <= 0):
                continue
            x = _score(F, i, idx, critere, L)
            if x is None:
                continue
            par_jour.setdefault(F.t[i], []).append((x, vol[i] if univers else 0.0, F.sym))
    out = {}
    for t, lignes in par_jour.items():
        if univers and len(lignes) > univers:
            lignes = sorted(lignes, key=lambda z: (-z[1], z[2]))[:univers]
        if len(lignes) < minimum:
            continue
        lignes.sort(key=lambda z: (-z[0], z[2]))
        nb = len(lignes)
        for rang, (_, _, sym) in enumerate(lignes, 1):
            out.setdefault(sym, {})[t] = (rang, nb)
    return out

