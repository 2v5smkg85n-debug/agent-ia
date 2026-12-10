#!/usr/bin/env python3
"""
Apprentissage Trader — Le bot apprend de ses propres trades et adapte ses strategies.
Analyse les trades gagnants/perdants pour trouver les meilleurs conditions d'entree.
Ajuste TP/SL/strategies dynamiquement selon la performance recente.
"""
import json
import os
from datetime import datetime, timedelta
from collections import defaultdict, Counter

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FICHIER_LEARNING = os.path.join(DOSSIER, "learning_trader.json")
FICHIER_PORTFOLIO = os.path.join(DOSSIER, "paper_trading.json")
# Avant cette date, les bougies KuCoin etaient corrompues (ordre inverse, vieilles
# de 4 jours, haut/bas/cloture melanges). Les trades d'avant ont ete pris sur des
# donnees fausses -> l'apprentissage ne les compte plus.
DATE_DEBUT_APPRENTISSAGE = "2026-10-13 11:00"


def _trades_valides(trades_fermes):
    """Garde uniquement les trades ouverts apres le fix des bougies."""
    return [t for t in (trades_fermes or [])
            if str(t.get("date_ouverture", ""))[:16] >= DATE_DEBUT_APPRENTISSAGE]


# ---------------------------------------------------------------- memoire et preuve (10/12/2026)
# Memoire : l'apprentissage n'analysait que les trades du portefeuille courant. A chaque nouveau depart a 1000 EUR les
# trades partent dans trades_archive.json : des le 5e nouveau trade, tout etait refait sur 5 trades et oublie.
# Il lit maintenant archive + courant, sans doublon. APPRENTISSAGE_ARCHIVE=0 dans .env pour revenir en arriere.
# Preuve : les bonus de score etaient donnes sur 5 a 8 trades (heure favorable, crypto gagnante, serie de gains).
# Sur huit ans, ces ecarts sont du bruit. L'apprentissage peut toujours baisser un score ou bloquer ; il ne peut le
# monter que pour une strategie prouvee gagnante sur ses vrais trades. APPRENTISSAGE_PREUVE=0 pour revenir en arriere.
FICHIER_ARCHIVE = os.path.join(DOSSIER, "trades_archive.json")
PREUVE_N_MIN = 30
PREUVE_Z = 1.96


def _reglage_actif(nom):
    v = None
    try:
        from config_env import lire
        v = lire(nom, None)
    except Exception:
        v = None
    if v in (None, ""):
        v = os.environ.get(nom, "1")
    return str(v).strip().lower() not in ("0", "non", "off", "false")


def avec_archive(trades_fermes):
    """Trades de l'archive (nouveaux departs) + trades courants, sans doublon, du plus ancien au plus recent."""
    courants = [t for t in (trades_fermes or []) if isinstance(t, dict)]
    if not _reglage_actif("APPRENTISSAGE_ARCHIVE"):
        return courants
    try:
        with open(FICHIER_ARCHIVE) as f:
            archive = json.load(f).get("trades") or []
    except Exception:
        archive = []
    vus, out = set(), []
    for t in list(archive) + courants:
        if not isinstance(t, dict) or t.get("strategie") == "nouveau_depart":
            continue
        try:
            cle = (t.get("date_fermeture"), t.get("symbole"), round(float(t.get("gain_eur", 0) or 0), 4))
        except Exception:
            continue
        if cle in vus:
            continue
        vus.add(cle)
        out.append(t)
    out.sort(key=lambda t: str(t.get("date_fermeture", "")))
    return out


def preuves_strategies(learning=None):
    """{strategie: {n, net, moyenne, bas, haut, prouvee}} sur les trades analyses. prouvee : n >= PREUVE_N_MIN et bas > 0."""
    learning = learning if learning is not None else charger_learning()
    gains = defaultdict(list)
    for t in learning.get("trades_analyses", []) or []:
        try:
            gains[str(t.get("strategie", ""))].append(float(t.get("gain_eur", 0) or 0))
        except Exception:
            continue
    out = {}
    for strat, g in gains.items():
        n = len(g)
        m = sum(g) / n
        ecart = (sum((x - m) ** 2 for x in g) / (n - 1)) ** 0.5 if n > 1 else 0.0
        marge = PREUVE_Z * ecart / (n ** 0.5) if n > 1 else float("inf")
        out[strat] = {"n": n, "net": round(sum(g), 2), "moyenne": round(m, 4), "bas": m - marge, "haut": m + marge,
                      "prouvee": bool(n >= PREUVE_N_MIN and m - marge > 0)}
    return out


def strategies_prouvees(learning=None):
    """Strategies qui ont droit aux bonus de score. None = regle coupee (APPRENTISSAGE_PREUVE=0) : tout le monde y a droit."""
    if not _reglage_actif("APPRENTISSAGE_PREUVE"):
        return None
    return {k for k, v in preuves_strategies(learning).items() if v["prouvee"]}


def recalculer_avec_archive():
    """Refait l'apprentissage sur archive + courant, sans compter les trades de l'archive comme des trades « nouveaux »."""
    try:
        with open(FICHIER_PORTFOLIO) as f:
            courants = json.load(f).get("trades_fermes", []) or []
    except Exception:
        courants = []
    valides = _trades_valides(avec_archive(courants))
    if not valides:
        return None
    learning = charger_learning()
    learning["_dernier_n_compte"] = len(valides)
    sauver_learning(learning)
    return analyser_trades(courants)


def rapport_preuve():
    """Texte : ce que l'apprentissage sait, sur combien de trades, et qui a droit aux bonus."""
    learning = charger_learning()
    recs = get_recommandations()
    l = ["=== APPRENTISSAGE : MEMOIRE ET PREUVE ==="]
    l.append("  Trades analyses : %d (archive + courant, depuis le %s)" % (len(learning.get("trades_analyses", []) or []), DATE_DEBUT_APPRENTISSAGE[:10]))
    if not _reglage_actif("APPRENTISSAGE_ARCHIVE"):
        l.append("  APPRENTISSAGE_ARCHIVE=0 : l'archive n'est pas lue.")
    if not _reglage_actif("APPRENTISSAGE_PREUVE"):
        l.append("  APPRENTISSAGE_PREUVE=0 : la regle de preuve est coupee, les bonus sont donnes comme avant.")
    for strat, p in sorted(preuves_strategies(learning).items(), key=lambda kv: -kv[1]["n"]):
        if p["n"] > 1:
            mesure = "%4d trades  net %+8.2f EUR  moyenne %+.3f [%+.3f ; %+.3f]" % (p["n"], p["net"], p["moyenne"], p["bas"], p["haut"])
        else:
            mesure = "%4d trade   net %+8.2f EUR" % (p["n"], p["net"])
        l.append("  %-20s %s  %s" % ((strat or "?")[:20], mesure, "bonus permis" if p["prouvee"] else "pas de preuve"))
    l.append("  Strategies bloquees par l'apprentissage : " + (", ".join(sorted(recs["strategies_a_eviter"])) or "aucune"))
    l.append("  Cryptos bloquees : " + (", ".join(sorted(recs["cryptos_a_eviter"])) or "aucune"))
    l.append("  Heures bloquees (UTC) : " + (", ".join(str(h) for h in sorted(recs["heures_a_eviter"])) or "aucune"))
    return "\n".join(l)


def charger_learning():
    """Charge le fichier d'apprentissage. Cree s'il n'existe pas."""
    try:
        with open(FICHIER_LEARNING) as f:
            return json.load(f)
    except Exception:
        return {
            "trades_analyses": [],
            "patterns_gagnants": {},
            "patterns_perdants": {},
            "stats_strategies": {},
            "stats_horaires": {},
            "stats_par_regime": {},
            "tp_optimal_par_crypto": {},
            "sl_optimal_par_crypto": {},
            "derniere_analyse": None,
            "version": 1,
        }


def sauver_learning(data):
    with open(FICHIER_LEARNING, "w") as f:
        json.dump(data, f, indent=2, default=str)


def analyser_trade_ferme(trade):
    """Extrait les donnees d'un trade ferme pour l'apprentissage."""
    return {
        "symbole": trade.get("symbole", ""),
        "strategie": trade.get("strategie", ""),
        "source": trade.get("source", ""),
        "gain_eur": trade.get("gain_eur", 0),
        "gain_pct": trade.get("gain_pct", 0),
        "prix_entree": trade.get("prix_entree", 0),
        "prix_sortie": trade.get("prix_sortie", 0),
        "date_ouverture": trade.get("date_ouverture", ""),
        "date_fermeture": trade.get("date_fermeture", ""),
        "raison_fermeture": trade.get("raison", ""),
        "duree_min": trade.get("duree_min", 0),
        "marche": trade.get("marche", ""),
        "gagnant": trade.get("gain_eur", 0) > 0,
    }


def analyser_trades(trades_fermes):
    """Analyse TOUS les trades fermes pour extraire les patterns gagnants/perdants.
    Utilise un decay temporel: les 20 derniers trades comptent plus que les anciens.
    MERGE avec l'apprentissage existant: preserve les anciennes stats meme apres un reset."""
    trades_fermes = _trades_valides(avec_archive(trades_fermes))    # 10/12/2026 : l'archive compte aussi
    if not trades_fermes:
        # Aucun trade propre encore: apprentissage vierge (rien n'est bloque)
        vierge = charger_learning()
        if vierge.get("date_debut") != DATE_DEBUT_APPRENTISSAGE:
            vierge = {k: v for k, v in vierge.items() if k in ("version",)}
            vierge.update({"trades_analyses": [], "stats_strategies": {}, "stats_par_crypto": {},
                           "stats_horaires": {}, "stats_par_regime": {}, "total_trades": 0,
                           "win_rate_global": 0, "confiance_globale": 50.0,
                           "date_debut": DATE_DEBUT_APPRENTISSAGE})
            sauver_learning(vierge)
        return {}

    learning = charger_learning()
    learning["date_debut"] = DATE_DEBUT_APPRENTISSAGE
    # Sauvegarder les anciennes stats pour le merge
    _anc_stats_strat = learning.get("stats_strategies", {})
    _anc_stats_crypto = learning.get("stats_par_crypto", {})
    _anc_total = learning.get("total_trades", 0)
    _anc_gagnants = learning.get("total_gagnants", 0)
    _anc_perdants = learning.get("total_perdants", 0)
    _anc_pnl = learning.get("pnl_total", 0)
    trades_analyses = []

    # Stats accumulees avec decay temporel
    stats_strategies = defaultdict(lambda: {"n": 0, "gagnants": 0, "pnl_total": 0, "win_rate": 0, "poids_recent": 0})
    stats_horaires = defaultdict(lambda: {"n": 0, "gagnants": 0, "pnl_total": 0})
    stats_par_regime = defaultdict(lambda: {"n": 0, "gagnants": 0, "pnl_total": 0})
    stats_par_crypto = defaultdict(lambda: {"n": 0, "gagnants": 0, "pnl_total": 0, "meilleur_tp": 2.0, "meilleur_sl": 1.0})
    stats_raison = defaultdict(lambda: {"n": 0, "gagnants": 0, "pnl_total": 0})
    stats_jour_semaine = defaultdict(lambda: {"n": 0, "gagnants": 0, "pnl_total": 0})
    stats_duree = {"court": {"n": 0, "gagnants": 0, "pnl_total": 0}, "moyen": {"n": 0, "gagnants": 0, "pnl_total": 0}, "long": {"n": 0, "gagnants": 0, "pnl_total": 0}}

    _total = len(trades_fermes)
    for idx, trade in enumerate(trades_fermes):
        t = analyser_trade_ferme(trade)
        trades_analyses.append(t)

        # Decay temporel: les trades recents comptent 2x, les anciens 0.5x
        _recency = idx / max(_total - 1, 1)  # 0 (vieux) -> 1 (recent)
        _poids = 0.5 + _recency * 1.5  # 0.5x pour les vieux, 2x pour les recents

        # Stats par strategie
        strat = t["strategie"]
        s = stats_strategies[strat]
        s["n"] += 1
        s["pnl_total"] += t["gain_eur"]
        s["poids_recent"] += _poids
        if t["gagnant"]:
            s["gagnants"] += 1

        # Stats par heure (quel moment de la journee)
        try:
            dt = datetime.strptime(t["date_ouverture"][:16], "%Y-%m-%d %H:%M")
            heure = dt.hour
            h = stats_horaires[heure]
            h["n"] += 1
            h["pnl_total"] += t["gain_eur"]
            if t["gagnant"]:
                h["gagnants"] += 1
            # Stats par jour de semaine (0=lundi ... 6=dimanche)
            jour = dt.weekday()
            j = stats_jour_semaine[jour]
            j["n"] += 1
            j["pnl_total"] += t["gain_eur"]
            if t["gagnant"]:
                j["gagnants"] += 1
        except Exception:
            pass

        # Stats par crypto
        sym = t["symbole"]
        c = stats_par_crypto[sym]
        c["n"] += 1
        c["pnl_total"] += t["gain_eur"]
        if t["gagnant"]:
            c["gagnants"] += 1
            # Si le trade etait gagnant, le TP etait peut-etre trop bas
            if t["gain_pct"] > 0 and t["gain_pct"] < 3:
                c["meilleur_tp"] = max(c["meilleur_tp"], t["gain_pct"] + 1.0)
        else:
            # Si perdant, le SL etait peut-etre trop large
            if t["gain_pct"] < -2:
                c["meilleur_sl"] = min(c["meilleur_sl"], abs(t["gain_pct"]) * 0.8)

        # Stats par duree (< 60min = court, 60-240 = moyen, > 240 = long)
        duree = t.get("duree_min", 0) or 0
        if duree < 60:
            d = stats_duree["court"]
        elif duree < 240:
            d = stats_duree["moyen"]
        else:
            d = stats_duree["long"]
        d["n"] += 1
        d["pnl_total"] += t["gain_eur"]
        if t["gagnant"]:
            d["gagnants"] += 1

        # Stats par raison de fermeture
        r = stats_raison[t["raison_fermeture"][:20]]
        r["n"] += 1
        r["pnl_total"] += t["gain_eur"]
        if t["gagnant"]:
            r["gagnants"] += 1

    # Calculer win rates
    for s in stats_strategies.values():
        s["win_rate"] = (s["gagnants"] / s["n"] * 100) if s["n"] > 0 else 0
    for h in stats_horaires.values():
        h["win_rate"] = (h["gagnants"] / h["n"] * 100) if h["n"] > 0 else 0
    for c in stats_par_crypto.values():
        c["win_rate"] = (c["gagnants"] / c["n"] * 100) if c["n"] > 0 else 0
    for r in stats_raison.values():
        r["win_rate"] = (r["gagnants"] / r["n"] * 100) if r["n"] > 0 else 0
    for j in stats_jour_semaine.values():
        j["win_rate"] = (j["gagnants"] / j["n"] * 100) if j["n"] > 0 else 0
    for d in stats_duree.values():
        d["win_rate"] = (d["gagnants"] / d["n"] * 100) if d["n"] > 0 else 0

    # Identifier les patterns gagnants
    patterns_gagnants = {
        "meilleures_strategies": sorted(
            [(k, v) for k, v in stats_strategies.items() if v["n"] >= 2 and v["win_rate"] >= 50],
            key=lambda x: x[1]["pnl_total"], reverse=True
        )[:5],
        "meilleures_cryptos": sorted(
            [(k, v) for k, v in stats_par_crypto.items() if v["n"] >= 2 and v["win_rate"] >= 50],
            key=lambda x: x[1]["pnl_total"], reverse=True
        )[:5],
        "meilleures_heures": sorted(
            [(str(k), v) for k, v in stats_horaires.items() if v["n"] >= 2 and v["win_rate"] >= 50],
            key=lambda x: x[1]["pnl_total"], reverse=True
        )[:3],
        "pires_strategies": sorted(
            [(k, v) for k, v in stats_strategies.items() if v["n"] >= 2 and v["win_rate"] < 40],
            key=lambda x: x[1]["pnl_total"]
        )[:5],
        "pires_cryptos": sorted(
            [(k, v) for k, v in stats_par_crypto.items() if v["n"] >= 2 and v["win_rate"] < 40],
            key=lambda x: x[1]["pnl_total"]
        )[:5],
    }

    # Sauvegarder
    learning["trades_analyses"] = trades_analyses
    learning["patterns_gagnants"] = {k: [{**{"strategie": s[0]}, **s[1]} for s in v] if k.startswith("meilleures") or k.startswith("pires") else v for k, v in patterns_gagnants.items()}
    learning["stats_strategies"] = {k: v for k, v in stats_strategies.items()}
    learning["stats_horaires"] = {str(k): v for k, v in stats_horaires.items()}
    learning["stats_par_crypto"] = {k: v for k, v in stats_par_crypto.items()}
    learning["stats_jour_semaine"] = {str(k): v for k, v in stats_jour_semaine.items()}
    learning["stats_duree"] = stats_duree
    # TP/SL OPTIMAL PAR STRATEGIE (evolution continue)
    stats_tp_sl_strat = defaultdict(lambda: {"n": 0, "gains": [], "pertes": [], "tp_optimal": 2.0, "sl_optimal": 1.0})
    for t in trades_analyses:
        strat = t["strategie"]
        s = stats_tp_sl_strat[strat]
        s["n"] += 1
        if t["gagnant"]:
            s["gains"].append(t.get("gain_pct", 0))
        else:
            s["pertes"].append(abs(t.get("gain_pct", 0)))
    # Calcule TP/SL optimal: TP = median des gains gagnants + 0.5, SL = median des pertes - 0.3
    for strat, s in stats_tp_sl_strat.items():
        if s["gains"]:
            _med_gain = sorted(s["gains"])[len(s["gains"])//2]
            s["tp_optimal"] = max(1.0, min(_med_gain + 0.5, 5.0))
        if s["pertes"]:
            _med_perte = sorted(s["pertes"])[len(s["pertes"])//2]
            s["sl_optimal"] = max(1.0, min(_med_perte * 0.8, 1.5))
    learning["tp_sl_optimal_par_strategie"] = {k: {"tp_optimal": v["tp_optimal"], "sl_optimal": v["sl_optimal"], "n": v["n"]} for k, v in stats_tp_sl_strat.items()}
    # BOOST DYNAMIQUE PAR STRATEGIE (evolution: plus une strategie gagne, plus elle est boostee)
    boost_strat = {}
    for strat, s in stats_strategies.items():
        _n = s["n"]
        _wr = s["win_rate"]
        _pnl = s["pnl_total"]
        if _n >= 5:
            # Boost proportionnel au win rate (plus agressif)
            # 55% WR = +1, 60% = +2, 65% = +3, 70% = +4, 75%+ = +5
            _boost = max(0, round((_wr - 50) / 5))
            # Malus pour les strategies perdantes: -1 a -3
            if _wr < 45 and _n >= 5:
                _boost = -max(1, round((45 - _wr) / 10))
            boost_strat[strat] = {"boost": _boost, "n": _n, "wr": _wr, "pnl": _pnl}
    learning["boost_strategies"] = boost_strat
    # HEURES FAVORABLES PAR STRATEGIE (quand chaque strategie gagne le plus)
    heures_par_strat = defaultdict(lambda: defaultdict(lambda: {"n": 0, "gagnants": 0, "pnl": 0}))
    for t in trades_analyses:
        try:
            _dt = datetime.strptime(t["date_ouverture"][:16], "%Y-%m-%d %H:%M")
            _h = _dt.hour
            _s = heures_par_strat[t["strategie"]][_h]
            _s["n"] += 1
            _s["pnl"] += t["gain_eur"]
            if t["gagnant"]:
                _s["gagnants"] += 1
        except Exception:
            pass
    learning["heures_par_strategie"] = {strat: {str(h): v for h, v in heures.items() if v["n"] >= 3} for strat, heures in heures_par_strat.items()}
    learning["tp_optimal_par_crypto"] = {k: v["meilleur_tp"] for k, v in stats_par_crypto.items()}
    learning["sl_optimal_par_crypto"] = {k: v["meilleur_sl"] for k, v in stats_par_crypto.items()}

    # === EVOLUTION CONSTANTE ===
    # 1. TENDANCE par strategie: recent vs ancien (amelioration ou declin?)
    evolution_strat = {}
    for strat, s in stats_strategies.items():
        _n = s["n"]
        if _n < 5:
            continue
        # Split: 70% anciens, 30% recents
        _strat_trades = [t for t in trades_analyses if t["strategie"] == strat]
        _split = int(len(_strat_trades) * 0.7)
        _anciens = _strat_trades[:_split]
        _recents = _strat_trades[_split:]
        if not _recents or not _anciens:
            continue
        _wr_ancien = sum(1 for t in _anciens if t["gagnant"]) / len(_anciens) * 100
        _wr_recent = sum(1 for t in _recents if t["gagnant"]) / len(_recents) * 100
        _pnl_ancien = sum(t["gain_eur"] for t in _anciens)
        _pnl_recent = sum(t["gain_eur"] for t in _recents)
        # Tendance: +1 si amelioration, -1 si declin, 0 si stable
        _tendance = 0
        if _wr_recent > _wr_ancien + 5 and _pnl_recent > _pnl_ancien:
            _tendance = 1  # en amelioration
        elif _wr_recent < _wr_ancien - 5 and _pnl_recent < _pnl_ancien:
            _tendance = -1  # en declin
        evolution_strat[strat] = {
            "wr_ancien": round(_wr_ancien, 1),
            "wr_recent": round(_wr_recent, 1),
            "pnl_ancien": round(_pnl_ancien, 2),
            "pnl_recent": round(_pnl_recent, 2),
            "tendance": _tendance,
            "n_total": _n,
        }
    learning["evolution_strategies"] = evolution_strat

    # 2. TP PROGRESSIF: monte quand une strategie gagne souvent
    # Si les 5 derniers trades sont gagnants -> TP +0.5%
    # Si les 5 derniers trades ont des pertes -> TP -0.3%
    tp_progressif = {}
    for strat, s in stats_strategies.items():
        _n = s["n"]
        if _n < 5:
            continue
        _strat_trades = [t for t in trades_analyses if t["strategie"] == strat]
        _derniers = _strat_trades[-5:]
        _gagnants_recents = sum(1 for t in _derniers if t["gagnant"])
        _tp_base = learning.get("tp_sl_optimal_par_strategie", {}).get(strat, {}).get("tp_optimal", 2.0)
        _tp_base = max(2.0, _tp_base)  # FLOOR 2.0% minimum
        # Ajustement progressif
        if _gagnants_recents >= 4:
            _tp_base = min(_tp_base + 0.5, 6.0)  # monte le TP, max 6%
        elif _gagnants_recents <= 1:
            _tp_base = max(_tp_base - 0.3, 2.0)  # baisse le TP, min 2.0%
        tp_progressif[strat] = round(_tp_base, 1)
    learning["tp_progressif"] = tp_progressif

    # 3. MEMOIRE DES ERREURS: analyse les raisons de sortie perdantes
    erreurs = defaultdict(lambda: {"n": 0, "perte_total": 0, "strategies": []})
    for t in trades_analyses:
        if not t["gagnant"] and t["gain_eur"] < 0:
            _raison = t.get("raison_fermeture", "inconnu")
            # Normaliser la raison
            _raison_courte = _raison.split("(")[0].strip()[:30]
            erreurs[_raison_courte]["n"] += 1
            erreurs[_raison_courte]["perte_total"] += t["gain_eur"]
            if t["strategie"] not in erreurs[_raison_courte]["strategies"]:
                erreurs[_raison_courte]["strategies"].append(t["strategie"])
    # Trier par frequence
    erreurs_triees = dict(sorted(erreurs.items(), key=lambda x: x[1]["n"], reverse=True)[:10])
    learning["memoire_erreurs"] = {k: {"n": v["n"], "perte_total": round(v["perte_total"], 2), "strategies": v["strategies"]} for k, v in erreurs_triees.items()}

    # 4. CONFIANCE PROGRESSIVE (anti-yoyo: monte vite, descend lentement)
    _anc_confiance = learning.get("confiance_globale", 50.0)
    _nouveaux = len(trades_analyses) - learning.get("_dernier_n_compte", 0)
    if _nouveaux > 0:
        _recents_trades = trades_analyses[-_nouveaux:] if _nouveaux <= len(trades_analyses) else trades_analyses
        _gains_recents = sum(1 for t in _recents_trades if t["gagnant"])
        _pertes_recentes = len(_recents_trades) - _gains_recents
        # +0.8 par gain, -0.3 par perte (asymetrique: monte plus vite qu'elle descend)
        _delta = (_gains_recents * 0.8) - (_pertes_recentes * 0.3)
        _anc_confiance = max(20.0, min(100.0, _anc_confiance + _delta))
    learning["confiance_globale"] = round(_anc_confiance, 1)
    learning["_dernier_n_compte"] = len(trades_analyses)

    # 5. STREAK TRACKING: suites de gains/pertes consecutifs
    _streak_actuel = 0  # positif = suite de gains, negatif = suite de pertes
    _meilleur_streak = 0
    _pire_streak = 0
    for t in trades_analyses:
        if t["gagnant"]:
            _streak_actuel = _streak_actuel + 1 if _streak_actuel > 0 else 1
        else:
            _streak_actuel = _streak_actuel - 1 if _streak_actuel < 0 else -1
        _meilleur_streak = max(_meilleur_streak, _streak_actuel)
        _pire_streak = min(_pire_streak, _streak_actuel)
    # Streak recent (derniers trades)
    _streak_recent = 0
    for t in reversed(trades_analyses):
        if t["gagnant"]:
            _streak_recent = _streak_recent + 1 if _streak_recent > 0 else 1
        else:
            break
    if _streak_recent == 0:
        for t in reversed(trades_analyses):
            if not t["gagnant"]:
                _streak_recent = _streak_recent - 1 if _streak_recent < 0 else -1
            else:
                break
    learning["streak"] = {
        "actuel": _streak_recent,
        "meilleur": _meilleur_streak,
        "pire": _pire_streak,
    }

    # 6. PROGRESSION P&L: P&L par tranche de 20 trades (pour voir la courbe)
    _pnl_par_tranche = []
    _taille_tranche = max(10, len(trades_analyses) // 10) if len(trades_analyses) >= 20 else len(trades_analyses)
    if _taille_tranche > 0:
        for i in range(0, len(trades_analyses), _taille_tranche):
            _tranche = trades_analyses[i:i + _taille_tranche]
            _pnl_tranche = sum(t["gain_eur"] for t in _tranche)
            _wr_tranche = sum(1 for t in _tranche if t["gagnant"]) / len(_tranche) * 100 if _tranche else 0
            _pnl_par_tranche.append({"pnl": round(_pnl_tranche, 2), "wr": round(_wr_tranche, 1), "n": len(_tranche)})
    learning["progression_pnl"] = _pnl_par_tranche

    learning["derniere_analyse"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    learning["total_trades"] = len(trades_analyses)
    learning["total_gagnants"] = sum(1 for t in trades_analyses if t["gagnant"])
    learning["total_perdants"] = sum(1 for t in trades_analyses if not t["gagnant"])
    learning["pnl_total"] = sum(t["gain_eur"] for t in trades_analyses)
    learning["win_rate_global"] = (learning["total_gagnants"] / len(trades_analyses) * 100) if trades_analyses else 0

    # PAS DE MERGE DES TOTAUX: trades_analyses contient deja TOUS les trades.
    # Les totaux sont exacts tels quels (calcules lignes 256-260).
    # L'ancien merge causait un bug de double-comptage exponentiel.

    sauver_learning(learning)
    return learning


def get_recommandations():
    """Retourne les recommandations d'apprentissage pour le cycle actuel."""
    learning = charger_learning()
    recs = {
        "strategies_a_eviter": [],
        "strategies_a_privilegier": [],
        "cryptos_a_eviter": [],
        "cryptos_a_privilegier": [],
        "tp_optimal": {},
        "sl_optimal": {},
        "heures_favorables": [],
        "heures_a_eviter": [],
        "jours_favorables": [],
        "jours_a_eviter": [],
        "win_rate_global": learning.get("win_rate_global", 0),
        "total_trades": learning.get("total_trades", 0),
    }

    # Strategies a eviter: bloque AGRESSIVEMENT les strategies perdantes
    # Seuils stricts: des 3 trades, WR < 55% OU PnL < -3EUR = bloque
    # Seul pattern_reversal (65% WR, +20EUR) devrait survivre
    for strat, stats in learning.get("stats_strategies", {}).items():
        _n = stats.get("n", 0)
        _wr = stats.get("win_rate", 0)
        _pnl = stats.get("pnl_total", 0)
        if _n >= 3 and (_wr < 55 or _pnl < -3):
            recs["strategies_a_eviter"].append(strat)
        elif _n >= 5 and _wr >= 55 and _pnl > 0:
            recs["strategies_a_privilegier"].append(strat)

    # Cryptos a eviter (win rate < 40% avec au moins 8 trades, OU pnl < -5EUR)
    for sym, stats in learning.get("stats_par_crypto", {}).items():
        _n = stats.get("n", 0)
        _wr = stats.get("win_rate", 0)
        _pnl = stats.get("pnl_total", 0)
        if (_n >= 8 and _wr < 40) or (_n >= 10 and _pnl < -5):
            recs["cryptos_a_eviter"].append(sym)
        elif _n >= 8 and _wr >= 55 and _pnl > 0:
            recs["cryptos_a_privilegier"].append(sym)

    # TP/SL optimaux par crypto (seulement si au moins 3 trades)
    for sym, stats in learning.get("stats_par_crypto", {}).items():
        if stats.get("n", 0) >= 3:
            recs["tp_optimal"][sym] = stats.get("meilleur_tp", 3.0)
            recs["sl_optimal"][sym] = stats.get("meilleur_sl", 1.0)

    # Heures favorables / a eviter (seuil: 5 trades min)
    for heure, stats in learning.get("stats_horaires", {}).items():
        _n = stats.get("n", 0)
        _wr = stats.get("win_rate", 0)
        _pnl = stats.get("pnl_total", 0)
        if _n >= 5 and _wr >= 60 and _pnl > 0:
            recs["heures_favorables"].append(int(heure))
        elif _n >= 5 and _wr < 35 and _pnl < 0:
            recs["heures_a_eviter"].append(int(heure))

    # Jours favorables / a eviter (0=lundi ... 6=dimanche, seuil: 10 trades min)
    _jours_noms = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    for jour, stats in learning.get("stats_jour_semaine", {}).items():
        _n = stats.get("n", 0)
        _wr = stats.get("win_rate", 0)
        _pnl = stats.get("pnl_total", 0)
        try:
            _j = int(jour)
        except Exception:
            continue
        if _n >= 5 and _wr >= 60 and _pnl > 0:
            recs["jours_favorables"].append(_j)
        elif _n >= 10 and _wr < 30 and _pnl < 0:
            recs["jours_a_eviter"].append(_j)

    return recs


def filtrer_signaux_avec_apprentissage(signaux):
    """Filtre les signaux en utilisant l'apprentissage: evite les cryptos et strategies perdantes."""
    recs = get_recommandations()
    learning = charger_learning()
    signaux_filtres = []
    signaux_bloques = 0

    _heure_actuelle = datetime.now().hour
    _jour_actuel = datetime.now().weekday()
    _jours_noms = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

    # FILTRE TEMPOREL: bloquer les heures et jours perdants
    # SAUF pour les etoiles filantes (deja filtrees par le scanner)
    _etoiles = [s.get("symbole", "") for s in signaux if s.get("etoile", False)]
    _signaux_normaux = [s for s in signaux if not s.get("etoile", False)]
    _signaux_etoiles = [s for s in signaux if s.get("etoile", False)]

    if _signaux_normaux and _heure_actuelle in recs.get("heures_a_eviter", []):
        _h_stats = learning.get("stats_horaires", {}).get(str(_heure_actuelle), {})
        print(f"  [TEMPS] SKIP signaux normaux — heure {_heure_actuelle}h perdante (WR {_h_stats.get('win_rate',0):.0f}%, {_h_stats.get('n',0)} trades) — etoiles conservees")
        return _signaux_etoiles
    # Filtre jours DESACTIVE: le bot trade tous les jours pour continuer a apprendre
    # if _signaux_normaux and _jour_actuel in recs.get("jours_a_eviter", []):
    #     _j_stats = learning.get("stats_jour_semaine", {}).get(str(_jour_actuel), {})
    #     print(f"  [TEMPS] SKIP signaux normaux — {_jours_noms[_jour_actuel]} perdant (WR {_j_stats.get('win_rate',0):.0f}%, {_j_stats.get('n',0)} trades) — etoiles conservees")
    #     return _signaux_etoiles

    _prouvees = strategies_prouvees(learning)    # 10/12/2026 : None = regle coupee
    _bonus_retenus = 0
    for signal in signaux:
        sym = signal.get("symbole", "")
        strat = signal.get("strategie", "")
        _score_avant, _mc_avant, _score_absent = signal.get("score", 0), signal.get("meta_confiance"), "score" not in signal

        # Booster le score pendant les heures et jours favorables
        if _heure_actuelle in recs.get("heures_favorables", []):
            signal["score"] = signal.get("score", 0) + 1
        if _jour_actuel in recs.get("jours_favorables", []):
            signal["score"] = signal.get("score", 0) + 1

        # Bloquer les cryptos qui perdent systematiquement
        if sym in recs["cryptos_a_eviter"]:
            signaux_bloques += 1
            print(f"  [LEARNING] SKIP {sym} — crypto perdante ({recs['win_rate_global']:.0f}% global)")
            continue

        # Bloquer les strategies qui perdent systematiquement
        if strat in recs["strategies_a_eviter"]:
            signaux_bloques += 1
            print(f"  [LEARNING] SKIP {strat} sur {sym} — strategie perdante")
            continue

        # Booster le score des cryptos gagnantes
        if sym in recs["cryptos_a_privilegier"]:
            signal["score"] = signal.get("score", 0) + 3
            signal["meta_confiance"] = signal.get("meta_confiance", 0.5) + 0.3
            print(f"  [LEARNING] BOOST {sym} — crypto gagnante (+3 score)")

        # BOOST DYNAMIQUE PAR STRATEGIE (evolution continue)
        _boost_strat = learning.get("boost_strategies", {})
        _bs = _boost_strat.get(strat, {})
        _boost_val = _bs.get("boost", 0)
        if _boost_val != 0:
            signal["score"] = signal.get("score", 0) + _boost_val
            _wr_s = _bs.get("wr", 0)
            _n_s = _bs.get("n", 0)
            if _boost_val > 0:
                print(f"  [EVOLUTION] {strat} sur {sym} — WR {_wr_s:.0f}% ({_n_s} trades) -> +{_boost_val} score")
            else:
                print(f"  [EVOLUTION] {strat} sur {sym} — WR {_wr_s:.0f}% ({_n_s} trades) -> {_boost_val} score (strategie faible)")

        # TP/SL OPTIMAL PAR STRATEGIE (adapte les seuils selon la performance)
        _tp_sl_strat = learning.get("tp_sl_optimal_par_strategie", {})
        _ts = _tp_sl_strat.get(strat, {})
        if _ts.get("n", 0) >= 5:
            signal["tp_learning"] = max(2.0, _ts.get("tp_optimal", 2.0))  # TP minimum 2.0%
            signal["sl_learning"] = max(1.0, _ts.get("sl_optimal", 1.0))  # SL minimum 1.0%
            print(f"  [EVOLUTION] {strat} TP/SL adapte: TP={signal['tp_learning']:.1f}% SL={signal['sl_learning']:.1f}%")

        # TP PROGRESSIF: si la strategie est en feu (4/5 derniers gagnants), TP plus ambitieux
        _tp_prog = learning.get("tp_progressif", {}).get(strat)
        if _tp_prog is not None:
            signal["tp_learning"] = max(signal.get("tp_learning", 2.0), _tp_prog)
            if _tp_prog > 2.5:
                print(f"  [EVOLUTION] {strat} TP progressif: {signal['tp_learning']:.1f}% (strategie en feu)")

        # TENDANCE: boost si la strategie s'amelior
        _evo = learning.get("evolution_strategies", {}).get(strat, {})
        if _evo.get("tendance", 0) == 1:
            signal["score"] = signal.get("score", 0) + 3  # +3 au lieu de +2 (amelioration forte)
            print(f"  [EVOLUTION] {strat} sur {sym} — TENDANCE HAUSSIERE (WR {_evo.get('wr_ancien',0):.0f}% -> {_evo.get('wr_recent',0):.0f}%) -> +3 score")
        elif _evo.get("tendance", 0) == -1:
            signal["score"] = signal.get("score", 0) - 4  # -4 au lieu de -1 (declin fort)
            print(f"  [EVOLUTION] {strat} sur {sym} — TENDANCE BAISSIERE (WR {_evo.get('wr_ancien',0):.0f}% -> {_evo.get('wr_recent',0):.0f}%) -> -4 score (strategie en declin)")

        # STREAK: si suite de gains, boost; si suite de pertes, prudence
        _streak = learning.get("streak", {})
        _streak_actuel = _streak.get("actuel", 0)
        if _streak_actuel >= 3:
            signal["score"] = signal.get("score", 0) + 2
            print(f"  [EVOLUTION] STREAK de {_streak_actuel} gains consecutifs -> +2 score")
        elif _streak_actuel <= -3:
            signal["score"] = signal.get("score", 0) - 2
            print(f"  [EVOLUTION] STREAK de {abs(_streak_actuel)} pertes consecutives -> -2 score (prudence)")

        # CONFIANCE GLOBALE: ajuste la taille de position
        _confiance = learning.get("confiance_globale", 50.0)
        if _confiance > 70:
            signal["meta_confiance"] = signal.get("meta_confiance", 0.5) + 0.2
        elif _confiance < 35:
            signal["meta_confiance"] = signal.get("meta_confiance", 0.5) - 0.2

        # BOOST HORAIRE PAR STRATEGIE (boost pendant les meilleures heures de chaque strategie)
        _heures_strat = learning.get("heures_par_strategie", {})
        _hs = _heures_strat.get(strat, {})
        try:
            _heure_actuelle = datetime.now().hour
            _h_data = _hs.get(str(_heure_actuelle), {})
            if _h_data.get("n", 0) >= 3 and _h_data.get("pnl", 0) > 0:
                _h_wr = _h_data.get("gagnants", 0) / _h_data["n"] * 100
                if _h_wr >= 60:
                    signal["score"] = signal.get("score", 0) + 1
                    print(f"  [EVOLUTION] {strat} a {_heure_actuelle}h — heure favorable (WR {_h_wr:.0f}%) -> +1 score")
        except Exception:
            pass

        # Ajuster le TP/SL selon l'apprentissage
        tp_opt = recs["tp_optimal"].get(sym)
        sl_opt = recs["sl_optimal"].get(sym)
        if tp_opt:
            signal["tp_optimal"] = tp_opt
        if sl_opt:
            signal["sl_optimal"] = sl_opt

        # 10/12/2026 : sans preuve sur les vrais trades de la strategie, l'apprentissage ne monte pas le score.
        # Les baisses restent entieres : un bonus sans preuve ne compense pas une penalite.
        if _prouvees is not None and strat not in _prouvees:
            _baisse = min(0, _boost_val) + (-4 if _evo.get("tendance", 0) == -1 else 0) + (-2 if _streak_actuel <= -3 else 0)
            _mc_base = 0.5 if _mc_avant is None else _mc_avant
            _mc_plafond = _mc_base - 0.2 if _confiance < 35 else _mc_base
            _retenu = False
            if signal.get("score", 0) > _score_avant + _baisse:
                if _score_absent and _baisse == 0:
                    signal.pop("score", None)
                else:
                    signal["score"] = _score_avant + _baisse
                _retenu = True
            if signal.get("meta_confiance", 0.5) > _mc_plafond:
                if _mc_avant is None and _mc_plafond == _mc_base:
                    signal.pop("meta_confiance", None)
                else:
                    signal["meta_confiance"] = _mc_plafond
                _retenu = True
            _bonus_retenus += 1 if _retenu else 0

        signaux_filtres.append(signal)

    if _bonus_retenus > 0:
        print(f"  [PREUVE] {_bonus_retenus} bonus d'apprentissage retenus (strategie sans preuve sur {PREUVE_N_MIN} trades)")
    if signaux_bloques > 0:
        print(f"  [LEARNING] {signaux_bloques} signaux bloques par apprentissage")

    return signaux_filtres


def rapport_learning():
    """Genere un rapport textuel de l'apprentissage."""
    learning = charger_learning()
    if not learning.get("trades_analyses"):
        return "Aucun trade analyse encore. L'apprentissage commence apres les premiers trades fermes."

    lignes = []
    lignes.append("=== APPRENTISSAGE TRADER ===\n")
    lignes.append(f"Trades analyses: {learning.get('total_trades', 0)}")
    lignes.append(f"Gagnants: {learning.get('total_gagnants', 0)} | Perdants: {learning.get('total_perdants', 0)}")
    lignes.append(f"Win rate global: {learning.get('win_rate_global', 0):.1f}%")
    lignes.append(f"PnL total: {learning.get('pnl_total', 0):+.2f}EUR")
    lignes.append(f"Derniere analyse: {learning.get('derniere_analyse', 'jamais')}\n")

    # Top strategies
    lignes.append("--- STRATEGIES ---")
    strats = sorted(learning.get("stats_strategies", {}).items(), key=lambda x: x[1].get("pnl_total", 0), reverse=True)
    for strat, s in strats[:10]:
        wr = s.get("win_rate", 0)
        n = s.get("n", 0)
        pnl = s.get("pnl_total", 0)
        emoji = "+" if pnl > 0 else "-"
        lignes.append(f"  {emoji} {strat:20s} | {n:3d} trades | WR {wr:5.1f}% | PnL {pnl:+.2f}EUR")

    # Top cryptos
    lignes.append("\n--- CRYPTOS ---")
    cryptos = sorted(learning.get("stats_par_crypto", {}).items(), key=lambda x: x[1].get("pnl_total", 0), reverse=True)
    for sym, s in cryptos[:10]:
        wr = s.get("win_rate", 0)
        n = s.get("n", 0)
        pnl = s.get("pnl_total", 0)
        tp_opt = s.get("meilleur_tp", 2.0)
        sl_opt = s.get("meilleur_sl", 1.0)
        emoji = "+" if pnl > 0 else "-"
        lignes.append(f"  {emoji} {sym:12s} | {n:3d} trades | WR {wr:5.1f}% | PnL {pnl:+.2f}EUR | TP {tp_opt:.1f}% SL {sl_opt:.1f}%")

    # Heures favorables
    lignes.append("\n--- HEURES FAVORABLES ---")
    heures = sorted(learning.get("stats_horaires", {}).items(), key=lambda x: x[1].get("pnl_total", 0), reverse=True)
    for heure, s in heures[:5]:
        wr = s.get("win_rate", 0)
        n = s.get("n", 0)
        pnl = s.get("pnl_total", 0)
        lignes.append(f"  {heure}h | {n:3d} trades | WR {wr:5.1f}% | PnL {pnl:+.2f}EUR")

    # Recommandations
    recs = get_recommandations()
    if recs["strategies_a_eviter"]:
        lignes.append(f"\n--- A EVITER ---")
        lignes.append(f"  Strategies: {', '.join(recs['strategies_a_eviter'])}")
        lignes.append(f"  Cryptos: {', '.join(recs['cryptos_a_eviter'])}")
    if recs["strategies_a_privilegier"]:
        lignes.append(f"\n--- A PRIVILEGIER ---")
        lignes.append(f"  Strategies: {', '.join(recs['strategies_a_privilegier'])}")
        lignes.append(f"  Cryptos: {', '.join(recs['cryptos_a_privilegier'])}")

    # Evolution
    lignes.append(f"\n--- EVOLUTION ---")
    _conf = learning.get("confiance_globale", 50.0)
    _streak = learning.get("streak", {})
    lignes.append(f"  Confiance globale: {_conf:.1f}/100")
    lignes.append(f"  Streak actuel: {_streak.get('actuel', 0)} (meilleur: {_streak.get('meilleur', 0)}, pire: {_streak.get('pire', 0)})")
    _evo = learning.get("evolution_strategies", {})
    for strat, e in sorted(_evo.items(), key=lambda x: x[1].get("tendance", 0), reverse=True):
        _fleche = "^" if e.get("tendance", 0) == 1 else ("v" if e.get("tendance", 0) == -1 else "-")
        lignes.append(f"  {_fleche} {strat:20s} | WR {e.get('wr_ancien',0):.0f}% -> {e.get('wr_recent',0):.0f}% | PnL {e.get('pnl_ancien',0):+.2f} -> {e.get('pnl_recent',0):+.2f}")
    _tp_prog = learning.get("tp_progressif", {})
    if _tp_prog:
        lignes.append(f"  TP progressif: {', '.join(f'{k}={v}%' for k, v in _tp_prog.items())}")
    _erreurs = learning.get("memoire_erreurs", {})
    if _erreurs:
        lignes.append(f"\n--- ERREURS FREQUENTES ---")
        for raison, d in list(_erreurs.items())[:5]:
            lignes.append(f"  {raison:30s} | {d['n']}x | {d['perte_total']:+.2f}EUR | {', '.join(d.get('strategies',[])[:3])}")
    _prog = learning.get("progression_pnl", [])
    if _prog:
        lignes.append(f"\n--- PROGRESSION P&L ---")
        for i, p in enumerate(_prog):
            _barre = "+" * max(0, int(abs(p["pnl"]) * 2)) if p["pnl"] > 0 else "-" * max(0, int(abs(p["pnl"]) * 2))
            lignes.append(f"  #{i+1:2d} | {p['n']:3d} trades | WR {p['wr']:5.1f}% | PnL {p['pnl']:+.2f}EUR {_barre}")

    return "\n".join(lignes)


if __name__ == "__main__":
    # Analyser les trades fermes
    try:
        with open(FICHIER_PORTFOLIO) as f:
            pf = json.load(f)
        trades = pf.get("trades_fermes", [])
        if trades:
            print(f"Analyse de {len(trades)} trades fermes...")
            result = analyser_trades(trades)
            print(f"OK! {result.get('total_trades', 0)} trades analyses.")
            print(f"Win rate: {result.get('win_rate_global', 0):.1f}%")
            print(f"PnL total: {result.get('pnl_total', 0):+.2f}EUR")
            print()
            print(rapport_learning())
        else:
            print("Aucun trade ferme a analyser.")
    except Exception as e:
        print(f"Erreur: {e}")
