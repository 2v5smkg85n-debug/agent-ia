#!/usr/bin/env python3
"""
ou_part_l_argent.py — ou le bot papier a gagne et perdu son argent (10/12/2026).

LECTURE SEULE. Ce script ouvre agent_ia.sqlite en lecture seule, n'importe aucun module du bot, n'appelle
aucun reseau, n'ecrit aucun fichier et ne change aucun reglage. Il affiche des tableaux, c'est tout.

Il decoupe tous les trades fermes de la base (table « trades ») :
    ensemble, par periode, par strategie, par crypto, par type de sortie, par duree, par heure d'ouverture,
    par taille du mouvement, puis les plus gros trous.

Usage :  python3 ou_part_l_argent.py            tout l'historique
         python3 ou_part_l_argent.py 2026-10-17 seulement les trades fermes depuis cette date
         python3 ou_part_l_argent.py urgence    les stops d'urgence un par un, compares aux stops normaux, et les frais
"""
import os
import re
import sqlite3
import sys
from datetime import datetime

DOSSIER = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("ARGENT_BASE") or os.path.join(DOSSIER, "agent_ia.sqlite")
NOUVEAU_DEPART = "2026-10-17"
FRAIS_AR_PCT = 0.2            # frais aller-retour du bot papier (0,1 % par cote)
N_MIN = 5                     # en dessous, une ligne est regroupee dans « autres »
COLONNES = ("symbole", "strategie", "source", "date_ouverture", "date_fermeture", "montant_eur", "gain_eur",
            "variation_pct", "raison", "sl_risque")


def lire(base=None):
    """Trades fermes, du plus ancien au plus recent. La base est ouverte en lecture seule (mode=ro)."""
    base = base or BASE
    if not os.path.exists(base):
        raise FileNotFoundError(base)
    co = sqlite3.connect("file:" + base + "?mode=ro", uri=True, timeout=10)
    try:
        lignes = co.execute("select " + ", ".join(COLONNES) + " from trades").fetchall()
    finally:
        co.close()
    trades = []
    for l in lignes:
        t = dict(zip(COLONNES, l))
        try:
            t["gain_eur"] = float(t["gain_eur"])
        except (TypeError, ValueError):
            continue
        trades.append(t)
    trades.sort(key=lambda t: str(t.get("date_fermeture") or ""))
    return trades


def _date(texte):
    for forme in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(texte)[:19], forme)
        except (TypeError, ValueError):
            continue
    return None


def strategie(t):
    return str(t.get("strategie") or t.get("source") or "inconnue")


def sortie(t):
    """Famille de sortie : le debut du texte de la raison, sans les chiffres (« CUT-STAGNATION », « LIVE-EXIT »...)."""
    r = str(t.get("raison") or "").strip()
    m = re.match(r"[A-Za-zÀ-ÿ_\-]+(?: [A-Za-zÀ-ÿ_\-]+)?", r)
    mot = (m.group(0) if m else "inconnue").upper()
    return mot.split(" ")[0] if len(mot) > 22 else mot


def duree_min(t):
    a, b = _date(t.get("date_ouverture")), _date(t.get("date_fermeture"))
    if not a or not b:
        return None
    return (b - a).total_seconds() / 60.0


def classe_duree(t):
    d = duree_min(t)
    if d is None:
        return "inconnue"
    for borne, nom in ((15, "moins de 15 min"), (60, "15 min a 1 h"), (240, "1 h a 4 h"), (1440, "4 h a 24 h")):
        if d < borne:
            return nom
    return "plus de 24 h"


def classe_heure(t):
    a = _date(t.get("date_ouverture"))
    if not a:
        return "inconnue"
    h = a.hour // 4 * 4
    return "%02d h - %02d h UTC" % (h, h + 4)


def classe_mouvement(t):
    try:
        v = abs(float(t.get("variation_pct")))
    except (TypeError, ValueError):
        return "inconnu"
    if v < FRAIS_AR_PCT:
        return "plus petit que les frais (< 0,2 %)"
    if v < 0.5:
        return "0,2 a 0,5 %"
    if v < 1.0:
        return "0,5 a 1 %"
    return "plus de 1 %"


def mois(t):
    return str(t.get("date_fermeture") or "inconnu")[:7]


def resume(trades):
    """Chiffres d'un groupe de trades. « seuil » = taux de reussite qu'il faudrait pour etre a zero."""
    n = len(trades)
    gains = [t["gain_eur"] for t in trades if t["gain_eur"] > 0]
    pertes = [-t["gain_eur"] for t in trades if t["gain_eur"] <= 0]
    gm = sum(gains) / len(gains) if gains else 0.0
    pm = sum(pertes) / len(pertes) if pertes else 0.0
    return {"n": n, "gagnants": len(gains), "net": sum(t["gain_eur"] for t in trades),
            "reussite": 100.0 * len(gains) / n if n else 0.0, "gain_moyen": gm, "perte_moyenne": pm,
            "seuil": 100.0 * pm / (gm + pm) if gm + pm > 0 else 0.0,
            "par_trade": sum(t["gain_eur"] for t in trades) / n if n else 0.0}


def grouper(trades, cle, n_min=N_MIN):
    """{nom: resume}, les petits groupes fondus dans « autres (petits groupes) »."""
    g = {}
    for t in trades:
        g.setdefault(cle(t), []).append(t)
    petits = [t for k, v in g.items() if len(v) < n_min for t in v]
    out = {k: resume(v) for k, v in g.items() if len(v) >= n_min}
    if petits:
        out["autres (petits groupes)"] = resume(petits)
    return out


def _ligne(nom, s):
    return "  %-34s %4d trades  %3.0f %% gagnants  %+9.2f EUR  %+6.2f / trade" % (
        nom[:34], s["n"], s["reussite"], s["net"], s["par_trade"])


def tableau(titre, groupes, tri="net", limite=None, ordre=None):
    lignes = ["", titre]
    cles = list(ordre) if ordre else sorted(groupes, key=lambda k: groupes[k][tri])
    cles = [k for k in cles if k in groupes]
    if limite and len(cles) > 2 * limite:
        coupe = cles[:limite] + [None] + cles[-limite:]
    else:
        coupe = cles
    for k in coupe:
        lignes.append("  ..." if k is None else _ligne(k, groupes[k]))
    return lignes


def trous(trades, limite=3):
    """Les groupes qui ont le plus coute parmi strategies, cryptos, durees et heures (au moins N_MIN trades)."""
    cand = []
    for nom, cle in (("strategie", strategie), ("crypto", lambda t: str(t.get("symbole") or "?")),
                     ("duree", classe_duree), ("heure", classe_heure)):          # pas les sorties : un stop perd toujours
        for k, s in grouper(trades, cle).items():
            if s["net"] < 0 and not k.startswith("autres"):
                cand.append((s["net"], nom, k, s))
    cand.sort(key=lambda x: x[0])
    return cand[:limite]


def rapport(trades, depuis=None):
    if depuis:
        trades = [t for t in trades if str(t.get("date_fermeture") or "") >= depuis]
    L = ["=== OU PART L'ARGENT — bot papier ===",
         "Base lue en lecture seule. Rien n'est ecrit, rien n'est modifie."]
    if not trades:
        return "\n".join(L + ["Aucun trade ferme dans la base" + (" depuis le " + depuis if depuis else "") + "."])
    s = resume(trades)
    L += ["Trades fermes : %d, du %s au %s%s" % (s["n"], str(trades[0].get("date_fermeture"))[:10],
                                               str(trades[-1].get("date_fermeture"))[:10],
                                               " (depuis le %s)" % depuis if depuis else ""),
          "", "ENSEMBLE",
          "  Resultat : %+.2f EUR, soit %+.2f EUR par trade" % (s["net"], s["par_trade"]),
          "  Gagnants : %d sur %d (%.0f %%)" % (s["gagnants"], s["n"], s["reussite"]),
          "  Gain moyen d'un gagnant : %.2f EUR ; perte moyenne d'un perdant : %.2f EUR" % (s["gain_moyen"], s["perte_moyenne"]),
          "  Pour etre a zero avec ces tailles il faudrait %.0f %% de gagnants ; le bot en a %.0f %%" % (s["seuil"], s["reussite"])]
    partiels = sum(1 for t in trades if "_PARTIAL" in str(t.get("source") or ""))
    if partiels:
        L.append("  Dont %d ventes partielles (comptees comme des trades)" % partiels)
    if not depuis:
        avant = [t for t in trades if str(t.get("date_fermeture") or "") < NOUVEAU_DEPART]
        apres = [t for t in trades if str(t.get("date_fermeture") or "") >= NOUVEAU_DEPART]
        g = {}
        if avant:
            g["avant le nouveau depart (17/10)"] = resume(avant)
        if apres:
            g["depuis le nouveau depart (17/10)"] = resume(apres)
        L += tableau("PAR PERIODE", g, ordre=list(g))
    pm = grouper(trades, mois, n_min=1)
    L += tableau("PAR MOIS", pm, ordre=sorted(pm))
    L += tableau("PAR STRATEGIE (les pires en haut)", grouper(trades, strategie), limite=8)
    L += tableau("PAR CRYPTO (les pires en haut)", grouper(trades, lambda t: str(t.get("symbole") or "?")), limite=8)
    L += tableau("PAR TYPE DE SORTIE (les pires en haut)", grouper(trades, sortie), limite=8)
    L += tableau("PAR DUREE DU TRADE", grouper(trades, classe_duree, n_min=1),
                 ordre=["moins de 15 min", "15 min a 1 h", "1 h a 4 h", "4 h a 24 h", "plus de 24 h", "inconnue"])
    ph = grouper(trades, classe_heure, n_min=1)
    L += tableau("PAR HEURE D'OUVERTURE", ph, ordre=sorted(ph))
    L += tableau("PAR TAILLE DU MOUVEMENT (en valeur absolue)", grouper(trades, classe_mouvement, n_min=1),
                 ordre=["plus petit que les frais (< 0,2 %)", "0,2 a 0,5 %", "0,5 a 1 %", "plus de 1 %", "inconnu"])
    pires = sorted(trades, key=lambda t: t["gain_eur"])[:10]
    pertes = -sum(t["gain_eur"] for t in trades if t["gain_eur"] < 0)
    L += ["", "LES 10 PIRES TRADES : %.2f EUR, soit %.0f %% de toutes les pertes" % (
        sum(t["gain_eur"] for t in pires), 100.0 * -sum(t["gain_eur"] for t in pires) / pertes if pertes else 0.0)]
    for t in pires[:5]:
        L.append("  %-10s %s  %+7.2f EUR  %s / %s" % (str(t.get("symbole"))[:10], str(t.get("date_fermeture"))[:16],
                                                    t["gain_eur"], strategie(t)[:20], sortie(t)[:20]))
    L += ["", "LES PLUS GROS TROUS (groupes d'au moins %d trades)" % N_MIN]
    tr = trous(trades)
    if not tr:
        L.append("  aucun groupe perdant")
    for net, nom, k, g in tr:
        L.append("  %s « %s » : %+.2f EUR sur %d trades (%.0f %% gagnants)" % (nom, k, net, g["n"], g["reussite"]))
    L += ["", "A lire avec prudence : un groupe de quelques trades peut etre perdant par hasard.", "fin du rapport"]
    return "\n".join(L)


def _nombre(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _moy(valeurs):
    v = [x for x in valeurs if x is not None]
    return sum(v) / len(v) if v else None


def seuil(t):
    """Seuil ecrit dans la raison de sortie : « seuil -1.1% » (urgence) ou « SL=0.5% » (stop normal). None si absent."""
    m = re.search(r"(?:seuil -|SL=)(\d+(?:\.\d+)?)", str(t.get("raison") or ""))
    return float(m.group(1)) if m else None


def _f(x, forme="%.2f", vide="?"):
    return forme % x if x is not None else vide


def _bloc_stops(nom, tr):
    return "  %-18s %4d trades  mise %s EUR  perte %s %%  seuil %s %%  %s EUR / trade" % (
        nom, len(tr), _f(_moy(_nombre(t.get("montant_eur")) for t in tr)), _f(_moy(_nombre(t.get("variation_pct")) for t in tr)),
        _f(_moy(seuil(t) for t in tr)), _f(_moy(t["gain_eur"] for t in tr)))


def rapport_urgence(trades):
    L = ["=== LES STOPS D'URGENCE — bot papier ===",
         "Base lue en lecture seule. Rien n'est ecrit, rien n'est modifie."]
    urg = [t for t in trades if sortie(t).startswith("SL-URGENCE")]
    norm = [t for t in trades if sortie(t) == "SL-EXEC" and t["gain_eur"] < 0]
    if not urg:
        return "\n".join(L + ["Aucun stop d'urgence dans la base.", "fin du rapport"])
    L += ["Stops d'urgence : %d, pour %+.2f EUR" % (len(urg), sum(t["gain_eur"] for t in urg)), "",
          "URGENCE CONTRE STOP NORMAL (moyennes)", _bloc_stops("stops d'urgence", urg)]
    if norm:
        L.append(_bloc_stops("stops normaux", norm))
        mu, mn = _moy(_nombre(t.get("montant_eur")) for t in urg), _moy(_nombre(t.get("montant_eur")) for t in norm)
        vu, vn = _moy(_nombre(t.get("variation_pct")) for t in urg), _moy(_nombre(t.get("variation_pct")) for t in norm)
        if mu and mn and vu and vn:
            L.append("  L'urgence coute plus cher : mise x %.2f, perte en %% x %.2f" % (mu / mn, vu / vn))
    ecarts = [(seuil(t), _nombre(t.get("sl_risque"))) for t in urg]
    saut = sum(1 for se, sl in ecarts if se is not None and sl and se > sl + 0.001)
    serre = sum(1 for se, sl in ecarts if se is not None and sl and se <= sl + 0.001)
    L += ["", "SEUIL D'URGENCE CONTRE STOP PREVU A L'OUVERTURE",
          "  seuil plus loin que le stop prevu (le prix a saute le stop)      : %d" % saut,
          "  seuil egal ou plus serre que le stop prevu (coupe avant le stop) : %d" % serre,
          "  stop prevu non note a l'ouverture                                : %d" % (len(urg) - saut - serre)]
    L += tableau("PAR CRYPTO", grouper(urg, lambda t: str(t.get("symbole") or "?"), n_min=2))
    L += tableau("PAR STRATEGIE", grouper(urg, strategie, n_min=1))
    pm = grouper(urg, mois, n_min=1)
    L += tableau("PAR MOIS", pm, ordre=sorted(pm))
    ph = grouper(urg, classe_heure, n_min=1)
    L += tableau("PAR HEURE D'OUVERTURE", ph, ordre=sorted(ph))
    L += tableau("PAR DUREE DU TRADE", grouper(urg, classe_duree, n_min=1),
                 ordre=["moins de 15 min", "15 min a 1 h", "1 h a 4 h", "4 h a 24 h", "plus de 24 h", "inconnue"])
    L += ["", "UN PAR UN (sortie UTC, crypto, strategie, mise, perte %, seuil %, stop prevu %, EUR, duree)"]
    for t in sorted(urg, key=lambda t: str(t.get("date_fermeture") or "")):
        d = duree_min(t)
        L.append("  %s %-9s %-16s %7s EUR %6s %% %5s %% %5s %% %+7.2f EUR %5s min" % (
            str(t.get("date_fermeture"))[5:16], str(t.get("symbole") or "?")[:9], strategie(t)[:16],
            _f(_nombre(t.get("montant_eur"))), _f(_nombre(t.get("variation_pct"))), _f(seuil(t), "%.1f"),
            _f(_nombre(t.get("sl_risque")) or None, "%.1f"), t["gain_eur"], _f(d, "%.0f")))
    mises = [m for m in (_nombre(t.get("montant_eur")) for t in trades) if m is not None and m > 0]
    if mises:
        frais = sum(mises) * FRAIS_AR_PCT / 100.0
        net = sum(t["gain_eur"] for t in trades)
        L += ["", "MISES ET FRAIS (tous les trades, estimation)",
              "  Mise moyenne : %.2f EUR sur %d trades" % (sum(mises) / len(mises), len(mises)),
              "  Frais estimes (0,2 %% aller-retour) : %.2f EUR" % frais,
              "  Resultat : %+.2f EUR ; avant frais, environ %+.2f EUR" % (net, net + frais)]
    return "\n".join(L + ["fin du rapport"])


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    depuis = argv[0] if argv and re.match(r"^\d{4}-\d{2}-\d{2}$", argv[0]) else None
    try:
        trades = lire()
    except FileNotFoundError as e:
        print("Base introuvable : %s" % e)
        return 1
    except sqlite3.Error as e:
        print("Base illisible : %s" % e)
        return 1
    print(rapport_urgence(trades) if argv[:1] == ["urgence"] else rapport(trades, depuis))
    return 0


if __name__ == "__main__":
    sys.exit(main())
