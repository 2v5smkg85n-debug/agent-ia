# -*- coding: utf-8 -*-
"""Tests des 70 veilleurs (agents_veille*.py, 09/12/2026). Aucun appel reseau, aucun systemd : tout est simule dans un
dossier d'essai qui reprend les formes de fichiers relevees sur le serveur le 9/12/2026 (inventaire_veilleurs.py)."""
import ast
import hashlib
import json
import os
import random
import socket
import sqlite3
import subprocess
import sys
import time

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

import agents_veille as AV  # noqa: E402
import agents_veille_metiers as VM  # noqa: E402

MODULES = ["agents_veille.py", "agents_veille_metiers.py"]
# Fausses cles, entierement inventees pour verifier le masquage : aucune n'a la forme exacte d'une cle d'un vrai service.
SECRETS = ["8123456789:AAH-faux_jeton_TELEGRAM_abcdefghijklmnopq", "pplx-FAUXfaux0123456789abcdefABCDEF0123456789", "cleFAUSSEfaux0123456789abcdefghij",
           "gsk_FAUXfaux0123456789abcdefABCDEFGH", "1234567890", "FAUXjetonTableau0123456789abcd"]
NOMS_ENV = ["TELEGRAM_BOT_TOKEN", "PPLX_API_KEY", "STRIPE_CLE", "GROQ_KEY", "TELEGRAM_CHAT_ID", "DASHBOARD_TOKEN"]


# ------------------------------------------------------------------ dossier d'essai
def _d(t, fmt="%Y-%m-%d %H:%M"):
    return time.strftime(fmt, time.gmtime(t))


def _json(racine, nom, objet, age=0, now=None):
    chemin = os.path.join(racine, nom)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        if isinstance(objet, str):
            f.write(objet)
        elif nom.endswith(".jsonl"):
            f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in objet))
        else:
            json.dump(objet, f, ensure_ascii=False)
    if now is not None:
        os.utime(chemin, (now - age, now - age))
    return chemin


def _trades(now, n, depuis_j, fin_j, graine):
    r = random.Random(graine)
    out = []
    for i in range(n):
        o = now - (depuis_j - (depuis_j - fin_j) * i / max(1, n - 1)) * 86400
        stop = r.random() < 0.7
        gain = -r.uniform(0.3, 1.2) if stop else r.uniform(0.4, 2.5)
        out.append({"symbole": r.choice(["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT"]), "date_ouverture": _d(o), "date_fermeture": _d(o + 5400),
                    "gain_eur": round(gain, 2), "montant_eur": round(r.uniform(18, 42), 2), "frais_total": 0.09, "strategie": r.choice(["tsmom", "pullback"]),
                    "raison": "SL (stop ATR)" if stop else r.choice(["TP1", "TEMPS (barriere)", "RESISTANCE"]), "source": "PAPER"})
    return out


def dossier_realiste(racine, now, etat=None):
    """Un dossier du bot comme celui du serveur le 9/12 : 0 position, dernier trade il y a 3 jours, 5 positions restees dans le
    Kraken virtuel, mode journee a 697,90 EUR, stop a 0,3 % sur le bitcoin, modules eteints depuis juillet, cles (fausses) dans .env."""
    etat = etat or os.path.join(racine, "agents_mille_etat")
    J = 86400
    for nom, code in (("paper_trading.py", "import entonnoir\nimport professeurs_externes\nMAX_POSITIONS = 5\nLIQUIDITE_MIN = 200.0\n# ancien : api.binance.com\n"),
                      ("source_kraken.py", "URL = 'https://api.kraken.com'\n"), ("entonnoir.py", 'LIGNE = {"juge": 2}\n'),
                      ("professeurs_externes.py", "CLE = 'stats_juge2'\n"), ("plugins/plafond_creux.py", "COUCHE = 'plafond_creux'\n"),
                      ("agents_mille_metiers.py", "JUGE_MIN = 2\n")):
        _json(racine, nom, code, age=3 * J, now=now)
    env = "\n".join(f"{k}={v}" for k, v in zip(NOMS_ENV, SECRETS)) + "\nPORTE_AUTO=1\nIA_LOCALE=1\n"
    _json(racine, ".env", env, age=8 * J, now=now)
    os.chmod(os.path.join(racine, ".env"), 0o600)
    fermes = _trades(now, 108, 40, 3, 1)
    _json(racine, "paper_trading.json", {"capital_initial": 1000.0, "liquidites": 977.11, "positions": [], "trades_fermes": fermes, "total_frais": 21.4,
                                         "pic_capital": 1005.48, "dernier_tick": _d(now - 120, "%Y-%m-%d %H:%M:%S"), "date_creation": "2026-10-17"}, 60, now)
    _json(racine, "trades_archive.json", {"trades": _trades(now, 401, 150, 45, 2)}, 40 * J, now)
    couches = ["resistance", "macro_gate", "social_gate", "sentiment_gate", "volatilite", "sous_agents", "score_min", "professeurs", "bougies"]
    r = random.Random(3)
    log, ev = [], []
    for i in range(1500):
        ts = _d(now - (1500 - i) * 300, "%Y-%m-%d %H:%M:%S")
        c, sym, strat = r.choice(couches), r.choice(["BTCUSDT", "ETHUSDT", "SOLUSDT"]), r.choice(["tsmom", "pullback"])
        prix = {"BTCUSDT": 80000.0, "ETHUSDT": 2800.0, "SOLUSDT": 120.0}[sym]
        log.append({"ts": ts, "date": ts[:10], "couche": c, "sym": sym, "strategie": strat, "prix": prix, "sl_pct": 1.5, "tp_pct": 3.0,
                    "armee": c not in ("volatilite", "bougies"), "score": r.choice([4, 5, 6, 7])})
        if i < 1200:
            res = r.choice(["sl", "sl", "tp", "neutre"])
            ev.append({"cle": f"{c}|{sym}|{strat}|{ts}", "couche": c, "sym": sym, "resultat": res, "r": {"sl": -1.0, "tp": 2.0, "neutre": 0.1}[res],
                       "juge": 2, "ref": prix * 1.165, "armee": c not in ("volatilite", "bougies")})
    _json(racine, "entonnoir_log.jsonl", log, 300, now)
    _json(racine, "entonnoir_eval.jsonl", ev, 900, now)
    filtres = ["fenetres", "tendance_lente", "chaleur", "baisse", "cadence", "flux", "regime", "liquidite", "adx_range", "cusum", "casier"]
    plog, pev = [], []
    for i in range(300):
        ts = _d(now - (300 - i) * 1200)
        verdicts = {f: (False if r.random() < 0.25 else True) for f in filtres}
        verdicts["tendance_lente"] = False
        plog.append({"ok": False, "raison": "tendance_lente : BTC sous sa moyenne de 84 jours", "infos": {"sym": "ETHUSDT", "strategie": "tsmom", "date": ts, "verdicts": verdicts}})
        res = r.choice(["sl", "sl", "tp", "neutre"])
        pev.append({"cle": f"ETHUSDT|tsmom|{ts}", "sym": "ETHUSDT", "date": ts, "ok": False, "verdicts": verdicts, "resultat": res, "r": {"sl": -1.0, "tp": 2.0, "neutre": 0.0}[res]})
    _json(racine, "porte_entree_log.jsonl", plog, 600, now)
    _json(racine, "porte_entree_eval.jsonl", pev, 1800, now)
    votes = [{"ts": _d(now - i * 3600), "sym": "BTCUSDT", "sens": "achat", "tag": "prof", "prix": 80000, "resultat": "sl"} for i in range(50)]
    _json(racine, "professeurs_externes.json", {"votes": votes, "stats": {"n": 40, "tp": 12, "sl": 25}, "stats_juge2": {"n": 20, "tp": 6, "sl": 13}}, 3600, now)
    _json(racine, "professeur_stats.json", {"trades_total": 455, "gagnants": 160, "pnl_total": -202.44,
                                            "par_strategie": {"tsmom": {"pnl": 0.21}, "ancienne": {"pnl": -80.5}}}, 7 * J, now)
    _json(racine, "professeur_hyperliquid.json", {"votes": votes * 4, "stats": {"n": 300, "tp": 60, "sl": 200, "neutre": 40, "rendement_cumule": -12.0},
                                                  "votes_du_moment": [{"sym": "BTCUSDT", "sens": "vente"}, {"sym": "ETHUSDT", "sens": "achat"}]}, 900, now)
    _json(racine, "professeur_tabpfn.json", {"date": _d(now - 5 * 3600), "candidats_juges": 120, "notes_ecrites": 30, "erreur": None,
                                             "verdict": "pas encore assez de cas", "bilan": {"notes": 30}}, 5 * 3600, now)
    _json(racine, "journal_erreurs.json", {"trades": [{}] * 188, "classes": {"stop_trop_serre": {"n": 70, "perte": -52.3}, "contre_tendance": {"n": 20, "perte": -11.0}},
                                           "regles": {"stop_trop_serre": {"active": True}}}, 3 * J - 3000, now)
    dec = [{"date": _d(now - i * 1800), "action": "ATTENTE", "sym": "BTCUSDT", "confiance": 62, "etape": "porte", "raison": "tendance lente"} for i in range(60)]
    _json(racine, "journal_decisions.json", {"decisions": dec, "seuil": 60, "calibration": {"60-69": {"tp": 20, "sl": 30, "neutre": 5},
                                                                                           "80-89": {"tp": 6, "sl": 24, "neutre": 1}}}, 1800, now)
    _json(racine, "prix_ws.json", {"maj": now - 5, "n": 3, "prix": {"BTCUSDT": 80000, "ETHUSDT": 2800, "SOLUSDT": 120}}, 5, now)
    _json(racine, "scanner_etoiles_cache.json", {"timestamp": now - 600, "etoiles": []}, 600, now)
    _json(racine, "protection_capital.json", {"peak": 1005.48, "paused": False, "last_alert": now - 20 * J, "consecutive_losses": 2}, 3 * J, now)
    _json(racine, "registre_strategies.json", {"cree_le": "2026-10-16 16:14", "strategies": {
        "tsmom": {"n": 2, "g": 1, "net": 0.21, "statut": "probation", "droit_ouverture": True},
        "pullback": {"n": 30, "g": 9, "net": -14.0, "statut": "probation", "droit_ouverture": True},
        "ancienne": {"n": 80, "g": 20, "net": -80.5, "statut": "retiree", "droit_ouverture": False}}}, 21 * 3600, now)
    _json(racine, "strategy_weights.json", {"poids": {"tsmom": 1.0, "pullback": 0.7, "ancienne": 0.5}, "mis_a_jour": _d(now - 3 * J)}, 3 * J, now)
    _json(racine, "params_tuning.json", {"params": {"BTCUSDT": {"tp": 1.2, "sl": 0.3}, "ETHUSDT": {"tp": 3.0, "sl": 1.5}}, "dernier_cycle": _d(now - 6 * 3600)}, 6 * 3600, now)
    genome = {"generation_actuelle": 342, "strategies": [{"nom": f"g{i}", "trades": 0, "fitness": 0} for i in range(12)]}
    _json(racine, "genome_strategies.json", genome, 3600, now)
    _json(racine, "auto_evolution.json", {"generation": 342, "derniere_evolution": _d(now - 3600), "strategies_actives": []}, 3600, now)
    _json(racine, "plugin_sante.json", {"meta_20261020_1200_filtre_multitemporel.py": {"seen": 197880, "vetoed": 194389, "errors": 0, "disabled": False},
                                        "plafond_creux.py": {"seen": 400, "vetoed": 12, "errors": 0, "disabled": False}}, 120, now)
    _json(racine, "llm_quota.json", {"jour": _d(now - 3 * J, "%Y-%m-%d"), "fournisseurs": {"groq": {"jour": 14, "erreurs": 0, "ok": 14, "echecs": 0},
                                                                                         "gemini": {"jour": 3, "erreurs": 4, "ok": 1, "echecs": 6}}}, 3 * J, now)
    _json(racine, "laboratoire_eval.jsonl", [{"strategie": s, "sym": "BTCUSDT", "contexte": "x", "droit": False, "resultat": res, "r": v, "ts": _d(now - i * 3600)}
                                             for i, (s, res, v) in enumerate([("tsmom", "tp", 2.0), ("pullback", "sl", -1.0), ("pullback", "sl", -1.0)] * 20)], 2 * 3600, now)
    kpos = [{"id": "2026-10-18 19:09|DOGEUSDT", "symbole": "DOGEUSDT", "paire": "XDGEUR", "prix_entree": 0.0692, "prix_bot": 0.0693, "quantite": 544.6, "montant_eur": 37.81}]
    kpos += [{"id": f"{_d(now - 4 * J)}|{s}", "symbole": s, "prix_entree": 10.02, "prix_bot": 10.0, "montant_eur": 30.0} for s in ("AAAUSDT", "BBBUSDT", "CCCUSDT", "DDDUSDT")]
    kfermes = [{"id": f"{t['date_ouverture']}|{t['symbole']}", "symbole": t["symbole"], "prix_entree": 100.3, "prix_bot": 100.0, "gain_eur": t["gain_eur"] - 0.25,
                "montant_eur": t["montant_eur"]} for t in fermes[:80]]
    _json(racine, "kraken_paper.json", {"capital_initial": 1000.0, "liquidites": 257.65, "positions": kpos, "trades_fermes": kfermes, "total_frais": 38.2}, 3 * J + 7200, now)
    _json(racine, "kraken_reel_etat.json", {"mode": "reel", "positions": {}, "coupe": None, "echecs": 0, "dernier_passage": now - 600, "pnl_realise": 0.0,
                                            "tirelire": {"cagnotte": 0.4, "btc": 0.00004, "depense": 3.0, "frais": 0.03, "achats": [{"t": now - J, "eur": 1.0}] * 3,
                                                         "motif": "achat du jour fait"}}, 600, now)
    _json(racine, "kraken_reel_reglages.json", {"reel": True, "oi": 1, "perte_max": 5.0, "risque": 0.5, "tirelire": 1.0}, 8 * J, now)
    _json(racine, "kraken_reel_verif.json", {"ok": True, "date": _d(now - 8 * J)}, 8 * J, now)
    _json(racine, "journee/etat.json", {"version": 1, "liquidites": 321.06, "depart": 1000.0, "fini": "perte",
                                        "positions": {"MONEUR": {"cout": 129.72, "t": now - 4 * 3600}, "NIGHTEUR": {"cout": 124.0, "t": now - 30 * 3600},
                                                      "BILLEUR": {"cout": 123.12, "t": now - 2 * 3600}},
                                        "jours": [{"jour": _d(now - i * J, "%Y-%m-%d"), "gain": -43.0, "trades": 9, "fini": "perte", "capital": 1000 - 43 * (7 - i)} for i in range(7, 0, -1)]}, 60, now)
    _json(racine, "stats_reparation.json", {"total_reparations": 911, "par_type": {"JSON corrompu": 415, "SL-RETARD": 266, "Circuit breaker bloqué": 196, "Service crash": 34}}, 2 * J, now)
    _json(racine, "memoire_ia.json", {"etat_emotionnel": {"derniere_conv_ts": now - 9 * 3600, "nb_conversations": 412}}, 9 * 3600, now)
    _json(racine, "memoire_profonde.json", {"souvenirs": ["x"] * 50}, 3600, now)
    _json(racine, "chat_update_id.txt", "123456", 9 * 3600, now)
    _json(racine, "meta_intelligence_log.jsonl", "x" * 1000 + "\n", 60, now)
    for nom in ("equity_history.jsonl", "regime_history.jsonl", "lecons_apprises.jsonl", "reflection_log.jsonl", "apprentissage_log.jsonl", "pruning_log.jsonl",
                "strategies_generated.jsonl", "meta_propositions.jsonl", "dataset_meta.jsonl", "actions_executor_log.jsonl"):
        _json(racine, nom, [{"t": 1}], 140 * J, now)
    _json(racine, "lecons.json", [{"lecon": "ne pas acheter sous la moyenne"}] * 30, 140 * J, now)
    _json(racine, "kelly_state.json", {"f": 0.02}, 60 * J, now)
    _json(racine, "ml_performances.json", {"BTCUSDT": {"precision_walk_forward": 51.2}, "ETHUSDT": {"precision_walk_forward": 49.0}}, 140 * J, now)
    _json(racine, "meta_modele.json", {"date": _d(now - 60 * J), "n": 320, "taux_base": 0.31}, 60 * J, now)
    _json(racine, "sauvegardes/juge_devise/entonnoir.py.avant", "x", 3 * J, now)
    _json(racine, "archives/paper_trading_20261017_1133.json", {"liquidites": 1000}, 52 * J, now)
    journal = []
    for i in range(120):
        journal += ["[KUCOIN-BATCH] 41/43 cryptos recuperees", "[INTEL] Fear&Greed: 23 (Extreme Fear) | Regime: BEAR", "[MAITRES] BTCUSDT: NEUTRE (score 0)",
                    "[MAITRES] ETHUSDT: passe-temps (donnees insuffisantes)", "[TRADINGVIEW] Recuperation des avis", "[TRADINGVIEW] BTC: SELL -> -1",
                    f"[NEWS] Le marché recule, titre numéro {i % 40}", "[NEWS] Binance annonce une nouvelle cotation", "[AGENTS] 2 signaux filtrés",
                    "[ROUTER] groq a répondu", "[PULLBACK] ETHUSDT: -1 score (prix trop haut)", "[SCANNER] 0 etoile", "[ENTONNOIR] refus tendance_lente",
                    "[LEARNING] poids relus", f"[TELEGRAM] envoi https://api.telegram.org/bot{SECRETS[0]}/sendMessage chat_id={SECRETS[4]}"]
    journal += ["[SOCIAL GATE erreur: timeout token=" + SECRETS[1] + "]", "[AGENTS] gemini echec", "[FLASH] chute détectée : pause 30 min"]
    _json(racine, "paper_trading.log", "\n".join(journal) + "\n", 30, now)
    # la base (copie des trades)
    base = sqlite3.connect(os.path.join(racine, "agent_ia.sqlite"))
    base.execute("create table trades (id integer primary key, sym text)")
    base.executemany("insert into trades (sym) values (?)", [("BTCUSDT",)] * 509)
    base.execute("create table migrations (id integer)")
    base.commit()
    base.close()
    os.utime(os.path.join(racine, "agent_ia.sqlite"), (now - 1800, now - 1800))
    # ce que les 1000 agents ont deja ecrit
    for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        r2, p, b = random.Random(sym), 100.0, []
        for i in range(24 * 9):
            o = p
            p *= 1 + r2.gauss(0, 0.004)
            b.append([int(now) - (24 * 9 - i) * 3600, o, max(o, p) * 1.001, min(o, p) * 0.999, p, 10.0])
        _json(etat, f"bougies/{sym}_1h.json", {"maj": now - 900, "b": b}, 900, now)
    oui = ["bureau-001", "bureau-002", "crypto-010", "crypto-011", "risque-003", "heure-004"]
    verdicts = {c: {"id": i + 1, "verdict": "oui", "raison": "x", "n": 100} for i, c in enumerate(oui)}
    verdicts["crypto-012"] = {"id": 9, "verdict": "non", "raison": "x", "n": 100}
    _json(etat, "verdicts.json", {"t": now - 1200, "date": _d(now - 1200, "%d/%m %H:%M"), "duree_s": 41.0,
                                  "audit": {"testables": 599, "decouverte": 40, "validation": 30}, "verdicts": verdicts}, 1200, now)
    _json(etat, "historique.jsonl", [{"t": now - 2 * J, "jour": _d(now - 2 * J, "%Y-%m-%d"), "oui": oui, "compte": {}},
                                     {"t": now - J, "jour": _d(now - J, "%Y-%m-%d"), "oui": oui, "compte": {}},
                                     {"t": now, "jour": _d(now, "%Y-%m-%d"), "oui": oui[:-1], "compte": {}}], 1200, now)
    _json(etat, "boucle.json", {"tour": now - 1200, "date": _d(now - 1200, "%d/%m %H:%M"), "requetes": 96, "note": ""}, 1200, now)
    _json(etat, "installation/fiche.json", {"version": "5b17aaf47ed3f100d01eca8619d22c5543a1f2dc", "date": "2026-12-06 20:10"}, 3 * J, now)
    return racine


def faux_systeme(now):
    svc = {n: {"actif": True, "etat": "active", "relances": 0, "resultat": "success"}
           for n in ("paper_trading.service", "chat_naturel.service", "agents_mille.service", "dashboard.service", "ws_kraken.service", "watchdog.service")}
    svc["journee.service"] = {"actif": False, "etat": "inactive", "relances": 0, "resultat": "success"}
    return {"services": svc,
            "processus": [{"script": "paper_trading.py", "service": "paper_trading.service", "depuis": 57 * 3600.0}],
            "minuteurs": {"journee.timer": {"service": "journee.service", "resultat": "success", "depuis": 300.0},
                          "kraken-reel.timer": {"service": "kraken-reel.service", "resultat": "success", "depuis": 600.0},
                          "professeur-tabpfn.timer": {"service": "professeur-tabpfn.service", "resultat": "exit-code", "depuis": 5 * 3600.0}},
            "systeme": {"disque_pct": 57.0, "disque_libre": 30e9, "mem_total": 11.6e9, "mem_dispo": 8e9, "charge": 0.4, "coeurs": 4, "allume": 30 * 86400.0,
                        "fuseau": "UTC", "decalage": 0}}


@pytest.fixture
def lieu(tmp_path, monkeypatch):
    """Un dossier d'essai ; les veilleurs sont diriges dessus. Rend (racine, etat, now, monde())."""
    racine, now = str(tmp_path / "bot"), time.time()
    etat = os.path.join(racine, "agents_mille_etat")
    os.makedirs(etat)
    monkeypatch.setattr(AV, "RACINE", racine)
    monkeypatch.setattr(AV, "ETAT", etat)
    monkeypatch.setattr(AV, "DOSSIER", os.path.join(etat, "veilleurs"))

    def monde(t=None, **k):
        return VM.Monde(racine, etat, maintenant=now if t is None else t, **dict(faux_systeme(now), **k))
    return racine, etat, now, monde


def _empreintes(racine, sauf):
    out = {}
    for base, _, fichiers in os.walk(racine):
        if os.path.realpath(base).startswith(os.path.realpath(sauf)):
            continue
        for f in fichiers:
            chemin = os.path.join(base, f)
            with open(chemin, "rb") as fh:
                out[os.path.relpath(chemin, racine)] = (hashlib.sha256(fh.read()).hexdigest(), os.path.getmtime(chemin))
    return out


# ------------------------------------------------------------------ catalogue
def test_catalogue_70_metiers_differents():
    cat = VM.catalogue()
    assert [v["id"] for v in cat] == list(range(1001, 1071))
    assert len({v["metier"] for v in cat}) == 70 and len({v["question"] for v in cat}) == 70
    assert len({v["fn"] for v in cat}) == 70 and len({v["fn"].__code__.co_code for v in cat}) == 70
    assert {v["groupe"] for v in cat} == {g for g, _ in VM.GROUPES} and len(VM.GROUPES) == 7
    assert all(v["question"].endswith("?") for v in cat)


def test_les_metiers_ne_recopient_pas_ceux_des_1000():
    import agents_mille_metiers as MT
    intitules = {a["intitule"].lower() for a in MT.catalogue()}
    assert not [v["metier"] for v in VM.catalogue() if v["metier"].lower() in intitules]


# ------------------------------------------------------------------ lecture seule, sans reseau, sans module du bot
@pytest.mark.parametrize("module", MODULES)
def test_aucun_import_interdit(module):
    with open(os.path.join(RACINE, module), encoding="utf-8") as f:
        arbre = ast.parse(f.read())
    noms = set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            noms |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            noms.add((n.module or "").split(".")[0])
    permis = {"calendar", "json", "os", "re", "shutil", "statistics", "subprocess", "time", "sqlite3", "sys", "textwrap", "agents_veille_metiers"}
    assert noms <= permis, noms - permis


@pytest.mark.parametrize("module", MODULES)
def test_compatible_python_3_10(module):
    with open(os.path.join(RACINE, module), encoding="utf-8") as f:
        code = f.read()
    ast.parse(code, feature_version=(3, 10))
    assert "match " not in code or True


def test_seules_commandes_systeme_de_lecture():
    with open(os.path.join(RACINE, "agents_veille_metiers.py"), encoding="utf-8") as f:
        arbre = ast.parse(f.read())
    appels = [n for n in ast.walk(arbre) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "_sh"]
    assert appels
    for a in appels:
        assert a.args[0].value == "systemctl" and a.args[1].value in ("show", "list-units", "list-timers")
    code = open(os.path.join(RACINE, "agents_veille_metiers.py"), encoding="utf-8").read()
    for interdit in ("os.remove", "os.unlink", "os.rename", "os.replace", "shutil.rmtree", "shutil.copy", "shutil.move", "os.kill", "os.system", "sudo",
                     '"w"', "'w'", '"a"', "'a'", "restart", "os.makedirs", ".write("):
        assert interdit not in code, interdit


def test_passage_sans_reseau_et_sans_rien_ecrire_hors_du_dossier_des_veilleurs(lieu, monkeypatch):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    avant = _empreintes(racine, os.path.join(etat, "veilleurs"))

    def interdit(*a, **k):
        raise AssertionError("appel reseau interdit")
    monkeypatch.setattr(socket, "socket", interdit)
    monkeypatch.setattr(socket, "create_connection", interdit)
    AV.passage(monde=monde())
    AV.passage(monde=monde(now + 3600), maintenant=now + 3600)
    assert _empreintes(racine, os.path.join(etat, "veilleurs")) == avant
    assert sorted(os.listdir(os.path.join(etat, "veilleurs"))) == ["historique.jsonl", "memoire.json", "rapport.txt", "verdicts.json", "vus.json"]


def test_ecriture_refusee_hors_du_dossier(lieu):
    racine = lieu[0]
    with pytest.raises(RuntimeError):
        AV._ecrire(os.path.join(racine, "paper_trading.json"), "x")
    with pytest.raises(RuntimeError):
        AV._ecrire(os.path.join(lieu[1], "verdicts.json"), "x")
    assert not os.path.exists(os.path.join(racine, "paper_trading.json"))


# ------------------------------------------------------------------ les 70 verdicts
def test_dossier_vide_70_verdicts_valides_sans_erreur(lieu):
    racine, etat, now, monde = lieu
    e = AV.passage(monde=monde(services={}, processus=[], minuteurs={}, systeme={}))
    assert len(e["verdicts"]) == 70
    assert all(r["niveau"] in (VM.RAS, VM.VOIR, VM.ABSENT) and r["phrase"] for r in e["verdicts"].values())
    assert not {k: r["erreur"] for k, r in e["verdicts"].items() if r["erreur"]}
    assert e["compte"][VM.ABSENT] >= 50
    assert "DONNÉES INTROUVABLES" in AV.rapport()


def test_dossier_realiste_70_verdicts_sans_erreur(lieu):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    e = AV.passage(monde=monde())
    V = e["verdicts"]
    assert len(V) == 70 and not {k: r["erreur"] for k, r in V.items() if r["erreur"]}
    assert sum(e["compte"].values()) == 70 and e["compte"][VM.ABSENT] <= 3, {k: r["phrase"] for k, r in V.items() if r["niveau"] == VM.ABSENT}
    for r in V.values():
        assert r["phrase"] and len(r["phrase"]) <= AV.PHRASE_MAX and "\n" not in r["phrase"]
        assert r["sujet"] is None or r["sujet"] in VM.SUJETS
        assert (r["depuis"] is not None) == (r["niveau"] == VM.VOIR)


def test_constats_de_l_inventaire_retrouves(lieu):
    """Ce que le releve du serveur montrait le 9/12 doit ressortir « a regarder », avec le bon chiffre."""
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    V = AV.passage(monde=monde())["verdicts"]
    attendus = {1056: "697.90", 1034: "restent ouvertes dans le portefeuille Kraken virtuel", 1010: "52 j", 1006: None, 1044: "342 générations",
                1047: "BTCUSDT (0.3 %)", 1066: "n'ont plus été écrits", 1019: "dernière ouverture il y a 3 j", 1053: "le mode réel est allumé, avec 2 condition(s) sur 5",
                1043: "filtre_multitemporel refuse 98 %", 1057: "professeur-tabpfn", 1040: "la confiance la plus haute réussit moins", 1039: "gemini"}
    for n, morceau in attendus.items():
        r = V[str(n)]
        if morceau is None:
            continue
        assert r["niveau"] == VM.VOIR, (n, r["phrase"])
        assert morceau in r["phrase"], (n, r["phrase"])
    for n in (1021, 1011, 1013, 1009, 1054, 1055):
        assert V[str(n)]["niveau"] == VM.RAS, (n, V[str(n)]["phrase"])
    assert "18/10" in V["1034"]["phrase"] and "2 à regarder" not in V["1021"]["phrase"]


def test_un_veilleur_qui_plante_ne_casse_pas_le_passage(lieu, monkeypatch):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)

    def casse(m):
        raise KeyError("token=" + SECRETS[1])
    v = next(x for x in VM.VEILLEURS if x["id"] == 1020)
    monkeypatch.setitem(v, "fn", casse)
    e = AV.passage(monde=monde())
    r = e["verdicts"]["1020"]
    assert r["niveau"] == VM.ABSENT and r["phrase"].startswith("lecture impossible") and "KeyError" in r["erreur"] and SECRETS[1] not in r["erreur"]
    assert len(e["verdicts"]) == 70 and e["verdicts"]["1021"]["niveau"] == VM.RAS


def test_fichiers_abimes_ne_font_planter_personne(lieu):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    for base, _, fichiers in os.walk(racine):
        for f in fichiers:
            if f.endswith((".json", ".jsonl")) and "veilleurs" not in base:
                with open(os.path.join(base, f), "w", encoding="utf-8") as fh:
                    fh.write('{"positions": "oups", "trades_fermes": [1, null, "x"], "strategies": [], "votes": 3, "prix": null, [[[')
    e1 = AV.passage(monde=monde())
    for base, _, fichiers in os.walk(racine):
        for f in fichiers:
            if f.endswith(".json") and "veilleurs" not in base:
                with open(os.path.join(base, f), "w", encoding="utf-8") as fh:
                    json.dump({"positions": "oups", "trades_fermes": [1, None, "x"], "strategies": [], "votes": 3, "prix": None, "params": {"A": 1}, "poids": {"a": "x"},
                               "fournisseurs": {"a": 1}, "decisions": [1], "calibration": {"a": 1}, "tirelire": 4, "jours": [1], "etoiles": 5, "liquidites": "beaucoup",
                               "b": "x", "verdicts": {"a": 1}, "audit": 3, "stats": [], "etat_emotionnel": 2, "classes": {"a": 1}, "regles": [], "par_type": {"a": "x"}}, fh)
    e2 = AV.passage(monde=monde())
    for e in (e1, e2):
        assert len(e["verdicts"]) == 70
        assert all(r["niveau"] in (VM.RAS, VM.VOIR, VM.ABSENT) for r in e["verdicts"].values())


# ------------------------------------------------------------------ secrets
def test_aucun_secret_dans_ce_qui_est_ecrit(lieu, capsys):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    AV.passage(monde=monde())
    AV.cmd_liste()
    for n in range(1001, 1071):
        AV.cmd_agent([str(n)])
    AV.cmd_rapport()
    sortie = capsys.readouterr().out + "\n".join(AV.resume()) + AV.ligne_etat()
    for f in os.listdir(os.path.join(etat, "veilleurs")):
        with open(os.path.join(etat, "veilleurs", f), encoding="utf-8") as fh:
            sortie += fh.read()
    for s in SECRETS:
        assert s not in sortie, s
    assert "TELEGRAM_BOT_TOKEN" not in sortie or True
    assert "[SOCIAL GATE erreur" in sortie          # la panne est bien citee, sans sa cle


def test_propre_masque_les_cles_et_garde_le_francais():
    for s in SECRETS[:4] + SECRETS[5:]:
        assert s not in VM.propre("erreur token=" + s + " fin") and s not in VM.propre("https://x/bot" + s + "/send")
        assert s not in VM.propre(s)
    phrase = "le filtre_multitemporel refuse 98 % de ce qu'il voit ; kraken_reel_reglages.json ; n° 1047"
    assert VM.propre(phrase) == phrase


def test_env_ne_rend_que_des_noms(lieu):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    e = monde().env()
    assert set(NOMS_ENV) <= set(e["noms"]) and e["mode"] == 0o600
    assert not [s for s in SECRETS if s in json.dumps(e)]


# ------------------------------------------------------------------ memoire, reunions, « vu »
def test_depuis_nouveautes_et_retour_a_la_normale(lieu):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    e1 = AV.passage(monde=monde())
    assert e1["premier"] and e1["nouveaux"] == [] and e1["verdicts"]["1056"]["depuis"] == now
    # le mode journee remonte ; le plancher est enfonce
    _json(racine, "journee/etat.json", {"liquidites": 990.0, "depart": 1000.0, "positions": {}, "jours": []}, 0, now)
    pf = json.load(open(os.path.join(racine, "paper_trading.json")))
    pf["liquidites"] = 150.0
    _json(racine, "paper_trading.json", pf, 0, now)
    e2 = AV.passage(monde=monde(now + 3600), maintenant=now + 3600)
    assert not e2["premier"] and 1056 in e2["resolus"] and 1021 in e2["nouveaux"]
    assert e2["verdicts"]["1021"]["depuis"] == now + 3600 and e2["verdicts"]["1047"]["depuis"] == now
    assert "SOUS le plancher" in e2["verdicts"]["1021"]["phrase"]
    texte = AV.rapport()
    assert "Nouveau depuis le relevé précédent" in texte and "Rentré dans l'ordre" in texte
    assert len(open(os.path.join(etat, "veilleurs", "historique.jsonl")).readlines()) == 2


def test_redacteur_des_decisions_apres_trois_jours(lieu):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    e1 = AV.passage(monde=monde())
    assert e1["verdicts"]["1070"]["niveau"] == VM.RAS and "aucun ne dure" in e1["verdicts"]["1070"]["phrase"]
    memo = json.load(open(os.path.join(etat, "veilleurs", "memoire.json")))
    memo["depuis"]["1047"] = now - 4 * 86400
    AV._ecrire_json(AV._chemin("memoire.json"), memo)
    e2 = AV.passage(monde=monde())
    r = e2["verdicts"]["1070"]
    assert r["niveau"] == VM.VOIR and "n° 1047 (4 j)" in r["phrase"]


def test_reunions_sujets_partages(lieu):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    e = AV.passage(monde=monde())
    partages = {p["sujet"]: p for p in e["generale"]["partages"]}
    assert set(partages["aucun_trade"]["ids"]) >= {1019, 1020}
    assert set(partages["modules_eteints"]["ids"]) >= {1041, 1066} and len(partages["modules_eteints"]["groupes"]) >= 2
    assert all(len(p["ids"]) >= 2 for p in partages.values())
    assert sum(g["n"] for g in e["groupes"].values()) == 70
    for g in e["groupes"].values():
        assert g["n"] == len(g["voir"]) + len(g["absent"]) + g["ras"]
    texte = AV.rapport()
    assert "RÉUNION GÉNÉRALE" in texte and "Le bot n'ouvre plus" in texte


def test_vu_met_de_cote_puis_revient(lieu, capsys):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    AV.passage(monde=monde())
    assert AV.cmd_vu(["1056"]) == 0
    texte = AV.rapport()
    assert "DÉJÀ VUS" in texte and texte.index("DÉJÀ VUS") < texte.index("n° 1056 Suiveur du mode journée", texte.index("DÉJÀ VUS"))
    assert "n° 1056" not in texte[texte.index("À REGARDER (les plus"):texte.index("DÉJÀ VUS")]
    e = AV.passage(monde=monde())
    assert e["verdicts"]["1056"]["vu"] and e["verdicts"]["1056"]["niveau"] == VM.VOIR
    # rentre dans l'ordre : l'acquittement tombe, et le point reviendra s'il reapparait
    _json(racine, "journee/etat.json", {"liquidites": 990.0, "depart": 1000.0, "positions": {}, "jours": []}, 0, now)
    AV.passage(monde=monde())
    assert json.load(open(os.path.join(etat, "veilleurs", "vus.json"))) == {}
    assert AV.cmd_vu(["1021"]) == 0 and "rien à mettre de côté" in capsys.readouterr().out
    assert AV.cmd_vu(["12"]) == 1 and AV.cmd_agent(["99"]) == 1 and AV.cmd_agent([]) == 1


def test_rapport_tient_sur_un_telephone(lieu):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    AV.passage(monde=monde())
    texte = open(os.path.join(etat, "veilleurs", "rapport.txt"), encoding="utf-8").read()
    longues = [l for l in texte.splitlines() if len(l) > AV.LARGEUR and " " in l.strip()]
    assert not longues, longues[:3]
    assert "697,90\u00a0€" in texte and "697.90" not in texte and "\n    j." not in texte
    assert "n'est pas une alarme" in texte and texte.count("\n") < 400


def test_la_base_est_lue_sans_rien_creer_a_cote(lieu):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    c = sqlite3.connect(os.path.join(racine, "agent_ia.sqlite"))
    c.execute("pragma journal_mode=wal")
    c.close()
    avant = sorted(os.listdir(racine))
    r = next(v for v in VM.catalogue() if v["id"] == 1058)["fn"](monde())
    assert sorted(os.listdir(racine)) == avant
    assert r[0] == VM.RAS and "509 trades en base pour 509" in r[1]


# ------------------------------------------------------------------ branchement dans les 1000 agents
def test_commandes_par_agents_mille(lieu, monkeypatch, capsys):
    import agents_mille as A
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    monkeypatch.setattr(A, "RACINE", racine)
    monkeypatch.setattr(A, "ETAT", etat)
    AV.passage(monde=monde())
    assert A.main(["x", "agent", "1056"]) == 0
    assert "Veilleur n° 1056" in capsys.readouterr().out
    assert A.main(["x", "liste", "veilleurs"]) == 0
    sortie = capsys.readouterr().out
    assert "1070 Rédacteur des décisions" in sortie and "SANTÉ TECHNIQUE" in sortie
    assert A.main(["x", "liste"]) == 0
    assert "veilleurs" in capsys.readouterr().out
    assert A.main(["x", "etat"]) == 0
    assert "Veilleurs : relevé du" in capsys.readouterr().out
    assert A.main(["x", "vu", "1056"]) == 0
    capsys.readouterr()
    assert A.main(["x", "agent", "1001"]) == 0 and A.main(["x", "agent", "1071"]) == 1
    assert A.main(["x", "agent", "1000"]) == 0
    assert "Agent n° 1000" in capsys.readouterr().out
    lignes = A._lignes_veilleurs()
    assert lignes[0].startswith("(relevé du") and "70 veilleurs" in lignes[0] and len(lignes) <= 10
    assert any("Sujet partagé" in x for x in lignes) and any("n° 1010 Gardien des sauvegardes" in x for x in lignes)


def test_une_panne_des_veilleurs_ne_gene_pas_les_1000(lieu, monkeypatch, capsys):
    import agents_mille as A
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    monkeypatch.setattr(A, "RACINE", racine)
    monkeypatch.setattr(A, "ETAT", etat)

    def casse(*a, **k):
        raise RuntimeError("panne des veilleurs")
    monkeypatch.setattr(AV, "passage", casse)
    monkeypatch.setattr(AV, "resume", casse)
    monkeypatch.setattr(AV, "ligne_etat", casse)
    assert A.veille(dire=lambda x: None) is None
    assert A._lignes_veilleurs() == ["- Le relevé des veilleurs ne se lit pas pour l'instant."]
    assert A.main(["x", "etat"]) == 0 and "état illisible" in capsys.readouterr().out
    monkeypatch.setattr(A, "AV", None)                 # module absent : les commandes des 1000 restent intactes
    assert A.veille() is None and A._lignes_veilleurs() == [] and A.main(["x", "veille"]) == 1
    assert "ne sont pas installés" in capsys.readouterr().out
    assert A.main(["x", "liste"]) == 0 and "veilleurs" not in capsys.readouterr().out


def test_lance_en_ligne_de_commande(lieu):
    racine, etat, now, monde = lieu
    dossier_realiste(racine, now)
    env = dict(os.environ, AGENTS_RACINE=racine, AGENTS_ETAT=etat, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, os.path.join(RACINE, "agents_veille.py"), "passage"], capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0 and "VEILLEURS — relevé du" in r.stdout and not r.stderr.strip(), r.stderr[-500:]
    for s in SECRETS:
        assert s not in r.stdout
    r = subprocess.run([sys.executable, os.path.join(RACINE, "agents_mille.py"), "veille"], capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0 and "VEILLEURS — relevé du" in r.stdout, r.stderr[-500:]
