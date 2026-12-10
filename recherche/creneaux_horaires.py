"""Le creneau 12 h - 16 h UTC est-il vraiment mauvais ? Lecture des trades virtuels du rejeu (rejeu_data/trades).
Regle annoncee AVANT de regarder : le creneau est declare mauvais seulement si
  (a) l'ecart (R net moyen du creneau - R net moyen des autres heures) a un intervalle a 95 % entierement sous zero
      (reechantillonnage par journees entieres), ET
  (b) cet ecart est negatif au moins 6 annees sur 9.
Sinon : bruit."""
import csv, glob, json, sys
from datetime import datetime, timezone
import numpy as np

rng = np.random.default_rng(7)
lignes = []
for f in sorted(glob.glob(sys.argv[1] + "/*.csv")):
    with open(f, newline="") as h:
        for d in csv.DictReader(h):
            if d["res"] == "ecart" or d["r"] == "":
                continue
            t = int(d["ts"])
            lignes.append((t // 86400, (t % 86400) // 3600, datetime.fromtimestamp(t, timezone.utc).year, d["strat"], float(d["r"]), float(d["r_brut"]),
                           int(d["rang"] or 0), float(d["sl"] or 0), d["res"]))
jour = np.array([l[0] for l in lignes]); heure = np.array([l[1] for l in lignes]); an = np.array([l[2] for l in lignes])
strat = np.array([l[3] for l in lignes]); r = np.array([l[4] for l in lignes]); rb = np.array([l[5] for l in lignes])
rang = np.array([l[6] for l in lignes]); sl = np.array([l[7] for l in lignes]); res = np.array([l[8] for l in lignes])
TEND = {"donchian_breakout", "tsmom", "tendance_multi"}
court = np.array([s not in TEND for s in strat])
print("trades lus :", len(r), "dont strategies courtes :", int(court.sum()), "; du", datetime.fromtimestamp(int(jour.min()) * 86400, timezone.utc).date(),
      "au", datetime.fromtimestamp(int(jour.max()) * 86400, timezone.utc).date())


def ic_moy(m, x):
    """Moyenne et intervalle 95 % par grappes journalieres."""
    j = jour[m]; v = x[m]
    u, inv = np.unique(j, return_inverse=True)
    s = np.bincount(inv, v); n = np.bincount(inv)
    k = rng.integers(0, len(u), (2000, len(u)))
    b = s[k].sum(1) / n[k].sum(1)
    return v.mean(), np.percentile(b, 2.5), np.percentile(b, 97.5)


def ecart(m, dans, x):
    """Ecart (creneau - reste) et intervalle 95 % par grappes journalieres."""
    j = jour[m]; v = x[m]; d = dans[m]
    u, inv = np.unique(j, return_inverse=True)
    s1 = np.bincount(inv, v * d, len(u)); n1 = np.bincount(inv, d.astype(float), len(u))
    s0 = np.bincount(inv, v * ~d, len(u)); n0 = np.bincount(inv, (~d).astype(float), len(u))
    k = rng.integers(0, len(u), (2000, len(u)))
    b = s1[k].sum(1) / n1[k].sum(1) - s0[k].sum(1) / n0[k].sum(1)
    return v[d].mean() - v[~d].mean(), np.percentile(b, 2.5), np.percentile(b, 97.5)


sortie = {}
for nom, base in (("strategies courtes, toutes lignes", court), ("strategies courtes, un trade par signal (rang 0)", court & (rang == 0))):
    print("\n==", nom, "==")
    print("creneau UTC      trades   R net [IC 95 %]            R brut   stop moyen  % stop touche")
    T = []
    for c in range(6):
        m = base & (heure // 4 == c)
        a, lo, hi = ic_moy(m, r)
        T.append([c, int(m.sum()), round(a, 3), round(lo, 3), round(hi, 3), round(rb[m].mean(), 3), round(sl[m].mean(), 2), round(100 * (res[m] == "sl").mean(), 1)])
        print("%02d h - %02d h   %8d   %+.3f [%+.3f ; %+.3f]   %+.3f   %.2f %%      %.1f %%" % (4 * c, 4 * c + 4, m.sum(), a, lo, hi, rb[m].mean(), sl[m].mean(), 100 * (res[m] == "sl").mean()))
    dans = heure // 4 == 3
    e = ecart(base, dans, r); eb = ecart(base, dans, rb)
    print("ecart 12-16 h contre le reste : net %+.3f R [%+.3f ; %+.3f] ; brut %+.3f R [%+.3f ; %+.3f]" % (e + eb))
    A = []
    for y in sorted(set(an.tolist())):
        m = base & (an == y)
        if (m & dans).sum() < 200:
            continue
        ey = ecart(m, dans, r)
        A.append([y, int((m & dans).sum()), round(r[m & dans].mean(), 3), round(r[m & ~dans].mean(), 3), round(ey[0], 3), round(ey[1], 3), round(ey[2], 3)])
        print("  %d : 12-16 h %+.3f R (%d trades) ; reste %+.3f R ; ecart %+.3f [%+.3f ; %+.3f]" % (y, A[-1][2], A[-1][1], A[-1][3], ey[0], ey[1], ey[2]))
    print("  annees ou le creneau fait moins bien que le reste : %d sur %d" % (sum(1 for a in A if a[4] < 0), len(A)))
    # heure par heure
    print("  heure par heure (R net) :", " ".join("%02d:%+.2f" % (h, r[base & (heure == h)].mean()) for h in range(24)))
    sortie[nom] = {"creneaux": T, "ecart_net": [round(x, 3) for x in e], "ecart_brut": [round(x, 3) for x in eb], "annees": A}

print("\n== par strategie (ecart 12-16 h contre le reste, R net) ==")
S = []
for s in sorted(set(strat.tolist())):
    m = strat == s
    d = heure // 4 == 3
    if (m & d).sum() < 300:
        print("  %-20s trop peu de trades dans le creneau (%d)" % (s, (m & d).sum())); continue
    e = ecart(m, d, r)
    S.append([s, int(m.sum()), round(r[m & d].mean(), 3), round(r[m & ~d].mean(), 3)] + [round(x, 3) for x in e])
    print("  %-20s %7d trades ; 12-16 h %+.3f ; reste %+.3f ; ecart %+.3f [%+.3f ; %+.3f]" % (s, m.sum(), S[-1][2], S[-1][3], e[0], e[1], e[2]))
sortie["strategies"] = S
# controle : decalage de l'heure d'ete (ouverture US 13 h 30 UTC l'ete, 14 h 30 l'hiver) -> meme calcul sur 13-17 h (session US du code)
m = court; d = (heure >= 13) & (heure < 17)
e = ecart(m, d, r); print("\ncontrole session US du code (13-17 h UTC) : ecart net %+.3f [%+.3f ; %+.3f] ; stop moyen %.2f %% contre %.2f %%" % (e + (sl[m & d].mean(), sl[m & ~d].mean())))
sortie["session_us"] = [round(x, 3) for x in e]
json.dump(sortie, open(sys.argv[2], "w"), indent=1)
