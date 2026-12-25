#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""registre_strategies.py — Le casier judiciaire des strategies. JAMAIS remis a zero.

Chaque strategie a une fiche a vie (tous les trades fermes depuis le debut) et un statut:
  - active     : >= 30 trades, net > 0, WR >= 55%  -> peut ouvrir normalement
  - probation  : pas assez de recul                  -> 1 position max a la fois
  - retiree    : >= 30 trades et net < 0, ou >= 15 trades et net < -10 EUR -> n'ouvre plus
  - candidate  : aucun trade

Le statut peut etre force a la main (forcer()). Les changements de statut sont journalises.
Depuis le 22/11/2026 le laboratoire (laboratoire.py) peut donner tout seul le droit d'ouvrir a une strategie prouvee
en observation, ou reprendre une strategie retiree (promotion_labo) ; un statut force a la main n'est jamais touche.
Le droit d'ouverture reste separe (droit_ouverture): aujourd'hui seule ia_autonome ouvre,
les professeurs nourrissent l'IA sans ouvrir (decision user). Le registre indique quand
une strategie bloquee meriterait d'etre reactivee — la decision reste humaine.
"""
import json
import time
import os
from datetime import datetime, timedelta

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(DOSSIER, "registre_strategies.json")
PT_FILE = os.path.join(DOSSIER, "paper_trading.json")

N_PROMO, WR_PROMO = 30, 55.0
N_RETRAIT, N_RETRAIT_RAPIDE, PERTE_RETRAIT_RAPIDE = 30, 15, -10.0
FRAIS_AR_PCT = 0.2  # frais aller-retour paper (0.1% x 2) deja inclus dans gain_eur

# Qui a le droit d'ouvrir des positions aujourd'hui (decision user: IA seulement)
DROIT_OUVERTURE = {"ia_autonome", "ouverture_ia_chat", "manuel", "ia_chat"}   # droits de base (jamais retires)
# Strategies VEHICULES : "ia_autonome" n'est pas une regle fixe, c'est le canal par lequel le cerveau (presel. -> analyste
# -> critique -> porte) ouvre. Ses regles ont change le 16, 19 et 22/10. La retirer sur le net a vie = plus aucune
# ouverture ET plus aucun trade pour la rejuger : impasse (constatee le 22/10 au soir). Elle est jugee sur l'EPOQUE
# courante (depuis REGISTRE_EPOQUE) et, au pire, passe en probation (1 position, demi-taille), jamais "retiree".
VEHICULES = {"ia_autonome", "ouverture_ia_chat", "ia_chat"}
# Strategies REMISES EN SERVICE (26/10) : l'historique les a vues gagner (peak_fader = consensus_reversion +15,48 EUR
# en sept., pattern_reversal +20,22 EUR sur 43 trades, volume_spike 3/3) puis perdre sous d'autres reglages (sorties
# cassees, positions a 300 EUR). Elles repartent en PROBATION (1 position, risque du palier) et sont jugees sur leurs
# trades depuis la date de reprise, pas sur le passe : 30 trades, puis les regles normales s'appliquent a cette epoque.
# Modifiable sans code : REGISTRE_REPRISES="consensus_reversion:2026-10-26,pattern_reversal:2026-10-26" dans .env.
def _reprises():
    brut = None
    try:
        from config_env import lire
        brut = lire("REGISTRE_REPRISES", None)
    except Exception:
        brut = os.environ.get("REGISTRE_REPRISES")
    if brut is None:
        brut = "consensus_reversion:2026-10-26,pattern_reversal:2026-10-26,volume_spike:2026-10-26"
    out = {}
    for part in str(brut).split(","):
        part = part.strip()
        if not part:
            continue
        nom, _, date = part.partition(":")
        out[nom.strip()] = (date.strip() or "2026-10-26")
    # 22/11/2026 : reprises decidees par le laboratoire (laboratoire.py) sur des preuves posterieures au dernier vrai
    # trade de la strategie. La date la plus recente l'emporte : la strategie est rejugee sur ses trades depuis cette date.
    try:
        for nom, date in (_charger().get("reprises_auto") or {}).items():
            if str(date) > out.get(nom, ""):
                out[nom] = str(date)
    except Exception:
        pass
    return out
def _epoque():
    try:
        from config_env import lire
        return str(lire("REGISTRE_EPOQUE", "2026-10-19"))
    except Exception:
        return "2026-10-19"
ARCHIVE_FILE = os.path.join(DOSSIER, "trades_archive.json")


def tous_les_trades(pf_trades=None):
    """Historique complet = archive (nouveaux departs) + trades du portefeuille courant. Jamais perdu."""
    trades = []
    try:
        trades += json.load(open(ARCHIVE_FILE)).get("trades", [])
    except Exception:
        pass
    if pf_trades is None:
        try:
            pf_trades = json.load(open(PT_FILE)).get("trades_fermes", [])
        except Exception:
            pf_trades = []
    return trades + list(pf_trades)


# ---------------------------------------------------------------- casier mesure (remplace les listes noires en dur)
CASIER_MIN_N = 15          # il faut au moins 15 trades sur une crypto / un jour pour la juger
CASIER_Z = 1.645           # intervalle de confiance 90 % sur le gain moyen par trade
_CASIER = {"t": 0.0, "d": {}}


def _ic_haut(gains):
    """Borne haute (90 %) du gain moyen par trade. Negative = perdant avec confiance."""
    n = len(gains)
    if n < 2:
        return None
    m = sum(gains) / n
    var = sum((g - m) ** 2 for g in gains) / (n - 1)
    return m + CASIER_Z * (var ** 0.5) / (n ** 0.5)


def casier(trades=None):
    """Cryptos et jours de semaine INTERDITS parce que mesures perdants avec confiance (>= CASIER_MIN_N trades et borne
    haute 90 % du gain moyen < 0). Revise automatiquement : une crypto qui redevient gagnante sort du casier.
    Remplace les anciennes listes noires fixes (LDO/ADA/DOT/PEPE/AVAX/BNB, lundi) qui dataient de 211 trades."""
    if time.time() - _CASIER["t"] < 600 and _CASIER["d"]:
        return _CASIER["d"]
    tr = trades if trades is not None else tous_les_trades()
    # Ne juger que les trades des strategies ENCORE EN SERVICE : les pertes de macd_cross / essai_bougies (retirees)
    # ne doivent pas condamner un jour ou une crypto pour ia_autonome et rsi_oversold.
    try:
        retirees = {k for k, s in _charger().get("strategies", {}).items() if s.get("statut") == "retiree"}
    except Exception:
        retirees = set()
    tr = [t for t in tr if _nom_strat(t) not in retirees and "_PARTIAL" not in str(t.get("source", ""))]
    par_sym, par_jour = {}, {}
    for t in tr:
        try:
            g = float(t.get("gain_eur", 0) or 0)
        except Exception:
            continue
        s = str(t.get("symbole", "")).upper()
        if s:
            par_sym.setdefault(s, []).append(g)
        try:
            j = datetime.strptime(str(t.get("date_ouverture", t.get("date", "")))[:16], "%Y-%m-%d %H:%M").weekday()
            par_jour.setdefault(j, []).append(g)
        except Exception:
            pass
    def _juge(groupes):
        out = {}
        for k, gs in groupes.items():
            if len(gs) >= CASIER_MIN_N:
                h = _ic_haut(gs)
                if h is not None and h < 0:
                    out[k] = {"n": len(gs), "net": round(sum(gs), 2), "ic_haut": round(h, 3)}
        return out
    d = {"cryptos": _juge(par_sym), "jours": _juge(par_jour), "maj": datetime.now().strftime("%Y-%m-%d %H:%M"),
         "n_trades_juges": len(tr), "strategies_exclues": sorted(retirees)}
    _CASIER["t"], _CASIER["d"] = time.time(), d
    return d


def crypto_interdite(sym):
    """(interdite ?, motif) d'apres le casier mesure."""
    s = str(sym or "").upper()
    k = casier().get("cryptos", {}).get(s)
    if k:
        return True, f"{s}: {k['n']} trades, net {k['net']:+.2f} EUR, borne haute 90% {k['ic_haut']:+.3f} < 0"
    return False, ""


def jour_interdit(dt=None):
    j = (dt or datetime.now()).weekday()
    k = casier().get("jours", {}).get(j)
    noms = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    if k:
        return True, f"{noms[j]}: {k['n']} trades, net {k['net']:+.2f} EUR, borne haute 90% {k['ic_haut']:+.3f} < 0"
    return False, ""


def promotion_labo(strat, reprise=False, motif=""):
    """Appele par laboratoire.py : une strategie prouvee en observation (trades virtuels, frais deduits) recoit le droit
    d'ouvrir. Elle demarre en probation (1 position, demi-risque) : si elle n'a encore aucun vrai trade, une fiche vide
    'probation' est creee pour que le calcul du risque (stop_atr) la traite comme telle ; son premier vrai trade la
    remplace par une vraie fiche. `reprise=True` pour une strategie retiree : elle repart en probation et n'est plus
    jugee que sur ses trades a partir d'aujourd'hui. Le registre garde la main ensuite : il la retire si ses vrais
    trades perdent."""
    d = _charger()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    droits = set(d.get("droits", []))
    avait = strat in droits or a_le_droit(strat)
    droits.add(strat)
    d["droits"] = sorted(droits)
    p = d.setdefault("promotions_labo", {}).setdefault(strat, {"n": 0})
    p["n"] = int(p.get("n", 0)) + 1
    p["date"], p["motif"], p["reprise"] = now, motif, bool(reprise)
    if reprise:
        d.setdefault("reprises_auto", {})[strat] = now[:10]
    if strat not in d.setdefault("strategies", {}):
        d["strategies"][strat] = {
            "n": 0, "g": 0, "net": 0.0, "brut_gains": 0.0, "brut_pertes": 0.0, "n_30j": 0, "net_30j": 0.0, "premier": None,
            "dernier": None, "pire_serie": 0, "stops": 0, "wr": 0.0, "esperance": 0.0, "gain_moyen": 0.0, "perte_moyenne": 0.0,
            "taux_stops": 0, "statut_auto": "probation", "statut": "probation", "force": False, "droit_ouverture": True,
            "recommandation": "promue par le laboratoire, aucun vrai trade pour l'instant", "mis_a_jour": now}
    d.setdefault("historique_statuts", []).append({
        "date": now, "strategie": strat, "de": "retiree" if reprise else ("avec droit" if avait else "sans droit"),
        "vers": "REPRISE (laboratoire)" if reprise else "DROIT D'OUVERTURE (laboratoire)", "motif": motif})
    _sauver(d)
    return mettre_a_jour()


# ---------------------------------------------------------------- preuve longue (10/12/2026)
# Le rejeu sur huit ans (bougies Kraken 1 h en euros, 37 cryptos, 2018 -> 2026, frais deduits) mesure chaque
# strategie sur des dizaines de milliers de trades virtuels. Jusqu'au 10/12 ce resultat n'etait lu par personne : une
# strategie perdante 9 annees sur 9 pouvait recevoir le droit d'ouvrir (remise en service, ou 60 trades virtuels recents
# au laboratoire), perdre ses 15 a 30 trades de probation, etre retiree, puis revenir. Bilan des 508 trades du bot au
# 06/12 : environ +21 EUR avant frais, -109 EUR apres : les frais (0,2 % par aller-retour) mangent tout.
# Regle : une strategie dont la borne HAUTE de l'intervalle a 95 % du R net est sous zero sur >= PREUVE_N_MIN trades
# virtuels n'ouvre pas, meme si un droit lui a ete accorde. Elle reste observee (laboratoire, professeurs) et nourrit
# l'IA. Le droit accorde n'est pas efface : il rejoue des qu'un nouveau rejeu ne la donne plus perdante (nouveau
# preuve_longue.json) ou si PREUVE_LONGUE=0 dans .env. Les vehicules (ia_autonome...) ne sont jamais concernes.
PREUVE_FICHIER = os.path.join(DOSSIER, "preuve_longue.json")
PREUVE_N_MIN = 300
_PREUVE = {"cle": None, "d": {}}


def _preuve_active():
    v = None
    try:
        from config_env import lire
        v = lire("PREUVE_LONGUE", None)
    except Exception:
        v = None
    if v in (None, ""):
        v = os.environ.get("PREUVE_LONGUE", "1")
    return str(v).strip().lower() not in ("0", "non", "off", "false")


def preuve_longue():
    """{strategie en minuscules: fiche} du rejeu sur huit ans. Vide si preuve_longue.json manque ou est illisible."""
    try:
        cle = os.path.getmtime(PREUVE_FICHIER)
    except OSError:
        return {}
    if _PREUVE["cle"] != cle:
        try:
            with open(PREUVE_FICHIER, encoding="utf-8") as f:
                brut = json.load(f).get("strategies") or {}
            _PREUVE["d"] = {str(k).lower(): v for k, v in brut.items() if isinstance(v, dict)}
        except Exception:
            _PREUVE["d"] = {}
        _PREUVE["cle"] = cle
    return _PREUVE["d"]


def perdantes_longues():
    """Strategies (en minuscules) mesurees perdantes sur des annees : >= PREUVE_N_MIN trades et borne haute < 0."""
    if not _preuve_active():
        return set()
    out = set()
    for k, v in preuve_longue().items():
        try:
            if int(v.get("n", 0)) >= PREUVE_N_MIN and float(v["haut"]) < 0 and not any(x in k for x in VEHICULES):
                out.add(k)
        except Exception:
            continue
    return out


def droits_accordes():
    """Droits d'ouverture inscrits au registre (par l'utilisateur ou le laboratoire), sans la preuve longue."""
    try:
        return set(_charger().get("droits", []))
    except Exception:
        return set()


def droits_supplementaires():
    """Droits accordes MOINS les strategies mesurees perdantes sur des annees (preuve longue)."""
    droits = droits_accordes()
    if not droits:
        return droits
    try:
        longues = perdantes_longues()
    except Exception:
        longues = set()
    return {x for x in droits if str(x).lower() not in longues}


def rapport_preuve():
    """Texte : les verdicts du rejeu sur huit ans et ce qu'ils changent aux droits d'ouverture."""
    p, longues, droits = preuve_longue(), perdantes_longues(), droits_accordes()
    l = ["=== PREUVE LONGUE (rejeu sur huit ans, frais deduits) ==="]
    if not p:
        return "\n".join(l + ["  preuve_longue.json absent ou illisible : la regle ne joue pas."])
    if not _preuve_active():
        l.append("  PREUVE_LONGUE=0 : la regle est coupee, les droits accordes jouent tous.")
    for k, v in sorted(p.items(), key=lambda kv: -int(kv[1].get("n", 0))):
        try:
            mesure = "%6d trades  R net %+.3f [%+.3f ; %+.3f]" % (int(v["n"]), float(v["r"]), float(v["bas"]), float(v["haut"]))
        except Exception:
            mesure = "fiche illisible"
        l.append("  %-18s %s  %s" % (k[:18], mesure, "n'ouvre pas" if k in longues else "pas de preuve contre elle"))
    bloques = sorted(x for x in droits if str(x).lower() in longues)
    jouent = sorted(x for x in droits if str(x).lower() not in longues)
    l.append("  Droits accordes mais suspendus par la preuve : " + (", ".join(bloques) or "aucun"))
    l.append("  Droits accordes qui jouent : " + (", ".join(jouent) or "aucun"))
    l.append("  Ouvrent toujours : ia_autonome et le chat (vehicules, juges sur leurs vrais trades).")
    return "\n".join(l)


def a_le_droit(strat):
    """La strategie a-t-elle le droit d'OUVRIR des positions ? (base + droits accordes par l'utilisateur)"""
    s = str(strat or "").lower()
    return any(x in s for x in DROIT_OUVERTURE) or s in {x.lower() for x in droits_supplementaires()}


def donner_droit(strat, actif=True, motif=""):
    d = _charger()
    droits = set(d.get("droits", []))
    if actif:
        droits.add(strat)
    else:
        droits.discard(strat)
    d["droits"] = sorted(droits)
    d.setdefault("historique_statuts", []).append({"date": datetime.now().strftime("%Y-%m-%d %H:%M"), "strategie": strat,
                                                   "de": "sans droit" if actif else "avec droit", "vers": "DROIT D'OUVERTURE" if actif else "RETRAIT DU DROIT", "motif": motif})
    _sauver(d)
    return mettre_a_jour()


def _charger():
    try:
        with open(FICHIER) as f:
            return json.load(f)
    except Exception:
        return {"cree_le": datetime.now().strftime("%Y-%m-%d %H:%M"), "strategies": {},
                "historique_statuts": [], "forces": {}}


def _sauver(d):
    tmp = FICHIER + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, indent=2, ensure_ascii=False)
    os.replace(tmp, FICHIER)


def _nom_strat(t):
    return str(t.get("strategie") or t.get("source") or "inconnu")


def _statut_auto(s):
    """Regles historiques + lecture bayesienne (Beta(5,5), intervalle de credibilite 90 %) :
       - retiree si le HAUT de l'intervalle reste sous le point mort apres >= 15 trades (perdante meme en etant optimiste)
       - active si le BAS de l'intervalle depasse le point mort de 5 points apres >= 20 trades et net > 0"""
    n, net, wr = s["n"], s["net"], s["wr"]
    if n == 0:
        return "candidate"
    ic_bas, ic_haut, pmort = s.get("wr_ic_bas"), s.get("wr_ic_haut"), s.get("point_mort")
    if (n >= N_RETRAIT and net < 0) or (n >= N_RETRAIT_RAPIDE and net <= PERTE_RETRAIT_RAPIDE):
        return "retiree"
    if n >= 15 and ic_haut is not None and pmort is not None and ic_haut < pmort and net < 0:
        return "retiree"
    if n >= N_PROMO and net > 0 and wr >= WR_PROMO:
        return "active"
    if n >= 20 and net > 0 and ic_bas is not None and pmort is not None and ic_bas > pmort + 5:
        return "active"
    return "probation"


def facteur_taille(strat, regime=None, mini=0.5, maxi=1.5):
    """Echantillonnage de Thompson : tire un WR plausible dans la loi a posteriori de la strategie et le compare
    a son point mort. Retourne un multiplicateur de taille [mini, maxi] (1.0 si inconnu). Ne touche pas au risque max."""
    try:
        import validation_stats as vs
        d = _charger()
        s = d["strategies"].get(str(strat))
        if not s or s.get("n", 0) < 5:
            return 1.0
        a, b = 5.0 + s.get("g", 0), 5.0 + s.get("n", 0) - s.get("g", 0)
        if regime and isinstance(s.get("par_regime"), dict) and s["par_regime"].get(regime, {}).get("n", 0) >= 5:
            r = s["par_regime"][regime]
            a, b = 5.0 + r["g"], 5.0 + r["n"] - r["g"]
        tirage = vs.echantillon_beta(a, b) * 100
        pmort = s.get("point_mort") or 50.0
        # +20 points au-dessus du point mort -> x1.5 ; -10 points -> x0.5 (11/11 : plafond 1.25 -> 1.5)
        f = 1.0 + (tirage - pmort) / 40.0
        return round(max(mini, min(maxi, f)), 2)
    except Exception:
        return 1.0


def calculer(trades):
    """Stats a vie + 30 derniers jours par strategie."""
    stats = {}
    seuil_30j = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M")
    for t in trades or []:
        k = _nom_strat(t)
        s = stats.setdefault(k, {"n": 0, "g": 0, "net": 0.0, "brut_gains": 0.0, "brut_pertes": 0.0,
                                 "n_30j": 0, "net_30j": 0.0, "premier": None, "dernier": None,
                                 "pire_serie": 0, "_serie": 0, "stops": 0})
        gain = float(t.get("gain_eur", 0) or 0)
        s["n"] += 1
        s["net"] += gain
        s.setdefault("_gains", []).append(gain)
        # ventilation par regime (si le contexte d'entree l'a enregistre)
        _reg = (t.get("contexte") or {}).get("regime") if isinstance(t.get("contexte"), dict) else None
        if _reg:
            r = s.setdefault("par_regime", {}).setdefault(_reg, {"n": 0, "g": 0, "net": 0.0})
            r["n"] += 1; r["g"] += 1 if gain > 0 else 0; r["net"] = round(r["net"] + gain, 2)
        if gain > 0:
            s["g"] += 1; s["brut_gains"] += gain; s["_serie"] = 0
        else:
            s["brut_pertes"] += gain; s["_serie"] += 1; s["pire_serie"] = max(s["pire_serie"], s["_serie"])
        if str(t.get("raison", "")).upper().startswith("SL"):
            s["stops"] += 1
        d = str(t.get("date_fermeture") or t.get("date_ouverture") or "")[:16]
        if d:
            s["premier"] = min(s["premier"], d) if s["premier"] else d
            s["dernier"] = max(s["dernier"], d) if s["dernier"] else d
            if d >= seuil_30j:
                s["n_30j"] += 1; s["net_30j"] += gain
    # stats de l'epoque courante (depuis REGISTRE_EPOQUE) pour les vehicules du cerveau
    ep = _epoque()
    reprises = _reprises()
    for t in trades:
        if "_PARTIAL" in str(t.get("source", "")):
            continue
        k = _nom_strat(t)
        if k not in stats:
            continue
        d_ = str(t.get("date_fermeture") or t.get("date_ouverture") or "")[:10]
        ep_k = reprises.get(k, ep)
        if d_ and d_ >= ep_k:
            e = stats[k].setdefault("epoque", {"depuis": ep_k, "n": 0, "g": 0, "net": 0.0, "brut_gains": 0.0, "brut_pertes": 0.0})
            try:
                g_ = float(t.get("gain_eur", 0) or 0)
            except Exception:
                g_ = 0.0
            e["n"] += 1; e["net"] = round(e["net"] + g_, 2)
            if g_ > 0: e["g"] += 1; e["brut_gains"] += g_
            else: e["brut_pertes"] += g_
    for k, s in stats.items():
        s.pop("_serie", None)
        if s.get("epoque"):
            e = s["epoque"]
            e["wr"] = round(100 * e["g"] / e["n"], 1) if e["n"] else 0.0
            try:
                import validation_stats as vs
                post = vs.beta_posterior(e["g"], e["n"])
                e["wr_ic_bas"], e["wr_ic_haut"] = post["ic_bas"], post["ic_haut"]
                gm = e["brut_gains"] / e["g"] if e["g"] else 0.0
                pm = e["brut_pertes"] / (e["n"] - e["g"]) if e["n"] - e["g"] else 0.0
                e["point_mort"] = vs.point_mort(round(gm, 2), round(pm, 2))
            except Exception:
                pass
        s["wr"] = round(100 * s["g"] / s["n"], 1) if s["n"] else 0.0
        s["esperance"] = round(s["net"] / s["n"], 3) if s["n"] else 0.0   # EUR par trade, frais inclus
        s["gain_moyen"] = round(s["brut_gains"] / s["g"], 2) if s["g"] else 0.0
        s["perte_moyenne"] = round(s["brut_pertes"] / (s["n"] - s["g"]), 2) if s["n"] - s["g"] else 0.0
        s["taux_stops"] = round(100 * s["stops"] / s["n"]) if s["n"] else 0
        s["net"] = round(s["net"], 2); s["net_30j"] = round(s["net_30j"], 2)
        # Lecture bayesienne : WR a posteriori Beta(5,5) + intervalle 90 % + point mort + Sharpe deflate
        try:
            import validation_stats as vs
            post = vs.beta_posterior(s["g"], s["n"])
            s["wr_bayes"], s["wr_ic_bas"], s["wr_ic_haut"] = post["moyenne"], post["ic_bas"], post["ic_haut"]
            s["point_mort"] = vs.point_mort(s["gain_moyen"], s["perte_moyenne"])
            gains = s.pop("_gains", [])
            mo = vs.moments(gains)
            s["dsr"] = vs.sharpe_deflate(mo["sharpe"], s["n"], 1, mo["skew"], mo["kurt"]) if mo else None
            for r in s.get("par_regime", {}).values():
                r["wr"] = round(100 * r["g"] / r["n"], 1) if r["n"] else 0.0
        except Exception:
            s.pop("_gains", None)
        s["statut_auto"] = _statut_auto(s)
        if k in VEHICULES:
            s["statut_auto"] = _statut_vehicule(s)
        elif k in reprises:
            s["statut_auto"] = _statut_reprise(s, reprises[k])
    return stats


def _statut_reprise(s, depuis):
    """Strategie remise en service : probation tant que l'epoque de reprise compte < 30 trades ; ensuite les regles
    normales (_statut_auto) appliquees aux seuls trades depuis la reprise. Le passe reste visible, il ne juge plus."""
    e = s.get("epoque") or {}
    if e.get("depuis") != depuis:
        s.setdefault("epoque", {"depuis": depuis, "n": 0, "g": 0, "net": 0.0})
        return "probation"
    n = e.get("n", 0)
    # 11/11/2026 : la lecture bayesienne de retrait (>= 15 trades, HAUT de l'intervalle 90 % du WR sous le point mort,
    # net < 0) s'applique aussi pendant la probation d'une reprise. Avant, une strategie reprise pouvait perdre 30 trades
    # avant d'etre rejugee (pattern_reversal : 19 trades, -4,99 EUR, ic_haut 60,0 < point mort 60,4 et toujours en service).
    if n >= 15 and n < N_RETRAIT and e.get("net", 0.0) < 0 and e.get("wr_ic_haut") is not None and e.get("point_mort") is not None \
            and e["wr_ic_haut"] < e["point_mort"]:
        return "retiree"
    if n < N_RETRAIT:
        return "probation"
    return _statut_auto({"n": e["n"], "net": e["net"], "wr": e.get("wr", 0.0), "wr_ic_bas": e.get("wr_ic_bas"),
                         "wr_ic_haut": e.get("wr_ic_haut"), "point_mort": e.get("point_mort")})


def _statut_vehicule(s):
    """Vehicule du cerveau : juge sur l'epoque courante. active par defaut ; probation (1 position, demi-taille) seulement
    si l'epoque compte >= 30 trades perdants avec confiance (haut de l'intervalle 90 % du WR sous le point mort et net < 0).
    Jamais 'retiree' : le cerveau doit pouvoir continuer a produire des trades pour etre rejuge."""
    e = s.get("epoque") or {}
    n, net = e.get("n", 0), e.get("net", 0.0)
    ic_haut, pmort = e.get("wr_ic_haut"), e.get("point_mort")
    if n >= 30 and net < 0 and ic_haut is not None and pmort is not None and ic_haut < pmort:
        return "probation"
    # 11/11/2026 : tant que l'epoque courante est dans le rouge apres >= 15 trades, le vehicule tourne a demi-taille
    # (probation) ; il redevient 'active' des que l'epoque repasse au-dessus de zero. Jamais 'retiree'.
    if n >= 15 and net < 0:
        return "probation"
    return "active"


def mettre_a_jour(trades=None, verbose=False):
    """Recalcule le registre depuis paper_trading.json et journalise les changements de statut."""
    d = _charger()
    trades = tous_les_trades(trades)   # archive + courant
    stats = calculer(trades)
    forces = d.get("forces", {})
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    for k, s in stats.items():
        ancien = d["strategies"].get(k, {})
        statut = forces.get(k, {}).get("statut") or s["statut_auto"]
        s["statut"] = statut
        s["force"] = k in forces
        s["droit_ouverture"] = a_le_droit(k)
        s["recommandation"] = ""
        if statut == "active" and not s["droit_ouverture"]:
            s["recommandation"] = "merite une reactivation (active mais sans droit d'ouverture)"
        elif statut == "retiree" and s["droit_ouverture"]:
            s["recommandation"] = "ATTENTION: a le droit d'ouvrir mais statistiquement perdante"
        elif statut == "probation" and s["n"] >= 15 and s["wr"] >= 60 and s["net"] > 0:
            s["recommandation"] = f"prometteuse ({s['n']}/{N_PROMO} trades vers la promotion)"
        if ancien and ancien.get("statut") != statut:
            d["historique_statuts"].append({"date": now, "strategie": k, "de": ancien.get("statut"), "vers": statut,
                                            "n": s["n"], "net": s["net"], "wr": s["wr"]})
            if verbose:
                print(f"  [REGISTRE] {k}: {ancien.get('statut')} -> {statut} ({s['n']} trades, net {s['net']:+.2f})")
        elif not ancien:
            d["historique_statuts"].append({"date": now, "strategie": k, "de": None, "vers": statut,
                                            "n": s["n"], "net": s["net"], "wr": s["wr"]})
        s["mis_a_jour"] = now
        d["strategies"][k] = s
    d["derniere_maj"] = now
    d["total_trades"] = len(trades)
    _sauver(d)
    return d


def statut(strat):
    d = _charger()
    s = d["strategies"].get(str(strat))
    return s["statut"] if s else "candidate"


def _max_probation(strat):
    # Positions ouvertes a la fois pour une strategie en probation ou candidate : 1. Seule exception, sur reglage
    # explicite de l'utilisateur dans .env (11/12/2026) : HAUSSE_HEBDO_MAX_POSITIONS=2 a 4, pour hausse_hebdo seulement.
    if str(strat or "").lower() != "hausse_hebdo":
        return 1
    try:
        from config_env import lire
        return max(1, min(4, int(str(lire("HAUSSE_HEBDO_MAX_POSITIONS", "1")).strip())))
    except Exception:
        return 1


def autorisee(strat, pf=None):
    """(ok, raison). retiree -> non. probation -> 1 position max de cette strategie."""
    st = statut(strat)
    if st == "retiree":
        return False, f"strategie '{strat}' retiree du registre (perdante a vie)"
    # Places hausse_hebdo (25/12/2026, demande de l'utilisateur) : avec HEBDO_PLACES dans .env, ses places remplacent,
    # quel que soit son statut, la limite « 1 a 4 positions en probation ». Regle coupee ou erreur : la limite d'avant joue.
    if pf is not None and str(strat or "").lower() == "hausse_hebdo":
        try:
            import places_hebdo as _ph
            _v_h = _ph.verdict(pf) if _ph.actif() else None
        except Exception:
            _v_h = None
        if _v_h is not None:
            return (True, st) if _v_h["ok"] else (False, _v_h["raison"])
    if st in ("probation", "candidate") and pf is not None:
        n_ouv = sum(1 for p in pf.get("positions", []) if _nom_strat(p) == str(strat))
        _max = _max_probation(strat)
        if n_ouv >= _max:
            return False, f"strategie '{strat}' en probation: {_max} position{'s' if _max > 1 else ''} max (deja {n_ouv})"
    return True, st


def forcer(strat, nouveau_statut, motif=""):
    assert nouveau_statut in ("active", "probation", "retiree", "auto")
    d = _charger()
    if nouveau_statut == "auto":
        d["forces"].pop(strat, None)
    else:
        d["forces"][strat] = {"statut": nouveau_statut, "motif": motif, "date": datetime.now().strftime("%Y-%m-%d %H:%M")}
    _sauver(d)
    return mettre_a_jour()


def resume_pour_ia():
    """Texte court pour le prompt de l'IA."""
    d = _charger()
    lignes = []
    for k, s in sorted(d["strategies"].items(), key=lambda x: -x[1]["n"]):
        bayes = f", WR bayesien {s['wr_bayes']:.0f}% [{s['wr_ic_bas']:.0f}-{s['wr_ic_haut']:.0f}] vs point mort {s['point_mort']:.0f}%" if s.get("wr_bayes") is not None else ""
        lignes.append(f"  {k}: {s['statut'].upper()} — {s['n']} trades, WR {s['wr']:.0f}%, net {s['net']:+.1f}EUR, esperance {s['esperance']:+.2f}EUR/trade{bayes}")
    return "\n".join(lignes)


def rapport_casier():
    k = casier()
    noms = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    l = [f"=== CASIER MESURE (>= {CASIER_MIN_N} trades, borne haute 90% du gain moyen < 0 ; maj {k.get('maj')}) ===",
         f"  juge sur {k.get('n_trades_juges', '?')} trades des strategies en service (exclues : {', '.join(k.get('strategies_exclues', [])) or 'aucune'})"]
    for s, v in sorted(k.get("cryptos", {}).items(), key=lambda kv: kv[1]["net"]):
        l.append(f"  crypto {s:10s} {v['n']:3d} trades  net {v['net']:+7.2f}  ic_haut {v['ic_haut']:+.3f}  -> interdite")
    for j, v in sorted(k.get("jours", {}).items()):
        l.append(f"  jour   {noms[j]:10s} {v['n']:3d} trades  net {v['net']:+7.2f}  ic_haut {v['ic_haut']:+.3f}  -> interdit")
    if len(l) == 2:
        l.append("  rien d'interdit : aucune crypto ni aucun jour n'est perdant avec confiance")
    return "\n".join(l)


def rapport():
    d = mettre_a_jour()
    ordre = {"active": 0, "probation": 1, "candidate": 2, "retiree": 3}
    lignes = [f"=== REGISTRE DES STRATEGIES ({d.get('total_trades', 0)} trades a vie, maj {d.get('derniere_maj')}) ==="]
    for k, s in sorted(d["strategies"].items(), key=lambda x: (ordre.get(x[1]["statut"], 9), -x[1]["n"])):
        tag = " [FORCE]" if s.get("force") else ""
        ouvre = "ouvre" if s.get("droit_ouverture") else "n'ouvre pas"
        lignes.append(f"{s['statut'].upper():9s}{tag} {k:22s} {s['n']:4d} trades | WR {s['wr']:5.1f}% | net {s['net']:+7.2f} | /trade {s['esperance']:+.2f} | stops {s['taux_stops']}% | 30j {s['net_30j']:+.1f} | {ouvre}")
        if k in VEHICULES and s.get("epoque"):
            e = s["epoque"]
            lignes.append(f"          epoque depuis {e.get('depuis')}: {e.get('n', 0)} trades | WR {e.get('wr', 0):.0f}% [{e.get('wr_ic_bas', '?')}-{e.get('wr_ic_haut', '?')}] | point mort {e.get('point_mort', '?')}% | net {e.get('net', 0):+.2f} (vehicule du cerveau: jamais retiree, probation si perdante avec confiance sur >= 30 trades)")
        elif k in _reprises() and s.get("epoque"):
            e = s["epoque"]
            lignes.append(f"          REMISE EN SERVICE le {e.get('depuis')}: {e.get('n', 0)}/{N_RETRAIT} trades de probation | net depuis {e.get('net', 0):+.2f} (jugee sur cette epoque seulement ; le passe ci-dessus ne compte plus)")
        if s.get("recommandation"):
            lignes.append(f"          -> {s['recommandation']}")
    if d.get("historique_statuts"):
        lignes.append("Derniers changements:")
        for h in d["historique_statuts"][-5:]:
            lignes.append(f"  {h['date']} {h['strategie']}: {h['de']} -> {h['vers']}")
    return "\n".join(lignes)


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "forcer":
        print(rapport() if forcer(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "auto", " ".join(sys.argv[4:])) else "")
    elif len(sys.argv) >= 4 and sys.argv[1] == "droit":
        donner_droit(sys.argv[2], sys.argv[3].lower() in ("on", "oui", "1", "true"), " ".join(sys.argv[4:]))
        print(rapport())
    elif len(sys.argv) >= 2 and sys.argv[1] == "casier":
        print(rapport_casier())
    else:
        print(rapport())
        print(rapport_casier())
