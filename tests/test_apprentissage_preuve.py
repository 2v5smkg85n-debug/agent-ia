"""Tests hors ligne du 10/12/2026 : l'apprentissage garde sa memoire apres un nouveau depart (il lit l'archive) et ne
monte plus un score sans preuve ; l'installeur qui pose ces deux regles, et son retour en arriere."""
import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import installer_apprentissage_preuve as INST  # noqa: E402


def _trade(i, strat, gain, jour, sym=None):
    return {"symbole": sym or "S%dUSDT" % (i % 4), "strategie": strat, "gain_eur": gain, "raison": "x",
            "date_ouverture": "2026-%s 10:%02d" % (jour, i % 60), "date_fermeture": "2026-%s 12:%02d" % (jour, i % 60)}


@pytest.fixture
def ap(tmp_path, monkeypatch):
    import apprentissage_trader as m
    monkeypatch.setattr(m, "FICHIER_LEARNING", str(tmp_path / "learning_trader.json"))
    monkeypatch.setattr(m, "FICHIER_PORTFOLIO", str(tmp_path / "paper_trading.json"))
    monkeypatch.setattr(m, "FICHIER_ARCHIVE", str(tmp_path / "trades_archive.json"))
    monkeypatch.setenv("APPRENTISSAGE_ARCHIVE", "1")
    monkeypatch.setenv("APPRENTISSAGE_PREUVE", "1")
    return m


def _poser(ap, archive, courants):
    json.dump({"trades": archive}, open(ap.FICHIER_ARCHIVE, "w"))
    json.dump({"trades_fermes": courants}, open(ap.FICHIER_PORTFOLIO, "w"))


def _gagnante(n=40):
    return [_trade(i, "gagnante", 1.0 + (i % 3) * 0.1, "10-20") for i in range(n)]


def _learning_genereux(ap, **plus):
    """Un apprentissage qui distribue tous les bonus : toutes les heures et tous les jours favorables, crypto gagnante."""
    l = ap.charger_learning()
    l["stats_horaires"] = {str(h): {"n": 9, "win_rate": 90.0, "pnl_total": 5.0} for h in range(24)}
    l["stats_jour_semaine"] = {str(j): {"n": 9, "win_rate": 90.0, "pnl_total": 5.0} for j in range(7)}
    l["stats_par_crypto"] = {"S0USDT": {"n": 9, "win_rate": 90.0, "pnl_total": 5.0}}
    l["stats_strategies"] = {}
    l["streak"] = {"actuel": 0, "meilleur": 0, "pire": 0}
    l["confiance_globale"] = 50.0
    l["evolution_strategies"] = {}
    l["boost_strategies"] = {}
    l["heures_par_strategie"] = {}
    l.update(plus)
    ap.sauver_learning(l)


# ------------------------------------------------------------------ la memoire
def test_l_archive_est_lue_sans_doublon_et_dans_l_ordre(ap):
    cour = [_trade(i, "petite", 0.5, "12-01") for i in range(5)]
    marque = {"symbole": "ZUSDT", "strategie": "nouveau_depart", "gain_eur": 0.0, "date_ouverture": "2026-11-01 10:00", "date_fermeture": "2026-11-01 10:00"}
    _poser(ap, _gagnante() + cour[:2] + [marque, "pas un trade"], cour)
    tous = ap.avec_archive(cour)
    assert len(tous) == 45
    assert [t["date_fermeture"] for t in tous] == sorted(t["date_fermeture"] for t in tous)
    assert all(t["strategie"] != "nouveau_depart" for t in tous)


def test_sans_archive_les_trades_courants_passent_tels_quels(ap):
    cour = [_trade(i, "petite", 0.5, "12-01") for i in range(5)]
    assert ap.avec_archive(cour) == cour
    open(ap.FICHIER_ARCHIVE, "w").write("{pas du json")
    assert ap.avec_archive(cour) == cour
    assert ap.avec_archive(None) == []


def test_apres_un_nouveau_depart_l_apprentissage_n_oublie_plus(ap):
    cour = [_trade(i, "petite", 0.5, "12-01") for i in range(5)]
    _poser(ap, _gagnante(), cour)
    r = ap.analyser_trades(cour)                       # l'appel du bot : seulement les trades courants
    assert r["total_trades"] == 45
    assert r["stats_strategies"]["gagnante"]["n"] == 40 and r["stats_strategies"]["petite"]["n"] == 5


def test_le_defaut_d_avant_revient_si_on_coupe_la_regle(ap, monkeypatch):
    cour = [_trade(i, "petite", 0.5, "12-01") for i in range(5)]
    _poser(ap, _gagnante(), cour)
    monkeypatch.setenv("APPRENTISSAGE_ARCHIVE", "0")
    r = ap.analyser_trades(cour)
    assert r["total_trades"] == 5 and "gagnante" not in r["stats_strategies"]


def test_les_trades_d_avant_la_reparation_des_bougies_restent_ecartes(ap):
    vieux = [_trade(i, "vieille", 1.0, "10-01") for i in range(20)]
    _poser(ap, vieux + _gagnante(), [])
    r = ap.analyser_trades([])
    assert r["total_trades"] == 40 and "vieille" not in r["stats_strategies"]


def test_le_recalcul_ne_compte_pas_l_archive_comme_des_trades_nouveaux(ap):
    cour = [_trade(i, "petite", 0.5, "12-01") for i in range(5)]
    _poser(ap, _gagnante(), cour)
    l = ap.charger_learning()
    l["confiance_globale"] = 41.5
    l["_dernier_n_compte"] = 5
    ap.sauver_learning(l)
    r = ap.recalculer_avec_archive()
    assert r["total_trades"] == 45 and r["confiance_globale"] == 41.5
    _poser(ap, [], [])
    assert ap.recalculer_avec_archive() is None


# ------------------------------------------------------------------ la preuve
def test_une_strategie_n_est_prouvee_qu_avec_assez_de_trades_et_une_borne_basse_positive(ap):
    perd = [_trade(i, "perdante", -1.0 - (i % 3) * 0.1, "10-21") for i in range(40)]
    floue = [_trade(i, "floue", 5.0 if i % 2 else -4.5, "10-22") for i in range(40)]
    peu = [_trade(i, "peu", 2.0 + (i % 2) * 0.1, "10-23") for i in range(29)]
    _poser(ap, _gagnante() + perd + floue + peu, [])
    ap.recalculer_avec_archive()
    p = ap.preuves_strategies()
    assert ap.strategies_prouvees() == {"gagnante"}
    assert p["gagnante"]["n"] == 40 and p["gagnante"]["bas"] > 0
    assert p["perdante"]["haut"] < 0 and not p["perdante"]["prouvee"]
    assert p["floue"]["moyenne"] > 0 and p["floue"]["bas"] < 0 and not p["floue"]["prouvee"]
    assert p["peu"]["bas"] > 0 and p["peu"]["n"] < ap.PREUVE_N_MIN and not p["peu"]["prouvee"]


def test_sans_preuve_aucun_bonus_avec_preuve_les_bonus_restent(ap):
    _poser(ap, _gagnante(), [_trade(i, "petite", 0.5, "12-01") for i in range(5)])
    ap.recalculer_avec_archive()
    _learning_genereux(ap)
    s = ap.filtrer_signaux_avec_apprentissage([{"symbole": "S0USDT", "strategie": "petite", "score": 5},
                                               {"symbole": "S0USDT", "strategie": "gagnante", "score": 5},
                                               {"symbole": "S0USDT", "strategie": "inconnue", "score": 7, "meta_confiance": 0.6}])
    assert s[0]["score"] == 5 and "meta_confiance" not in s[0]
    assert s[1]["score"] >= 5 + 1 + 1 + 3 and s[1]["meta_confiance"] > 0.5
    assert s[2]["score"] == 7 and s[2]["meta_confiance"] == 0.6


def test_un_signal_sans_score_ne_recoit_pas_de_score(ap):
    _poser(ap, _gagnante(), [])
    ap.recalculer_avec_archive()
    _learning_genereux(ap)
    s = ap.filtrer_signaux_avec_apprentissage([{"symbole": "S0USDT", "strategie": "petite"}])
    assert "score" not in s[0] and "meta_confiance" not in s[0]


def test_les_penalites_restent_entieres_un_bonus_ne_les_compense_pas(ap):
    _poser(ap, _gagnante(), [])
    ap.recalculer_avec_archive()
    _learning_genereux(ap, streak={"actuel": -3, "meilleur": 0, "pire": -3}, confiance_globale=20.0,
                       evolution_strategies={"petite": {"tendance": -1}}, boost_strategies={"petite": {"boost": -1, "wr": 30, "n": 9}})
    s = ap.filtrer_signaux_avec_apprentissage([{"symbole": "S0USDT", "strategie": "petite", "score": 10}, {"symbole": "S0USDT", "strategie": "petite"}])
    assert s[0]["score"] == 10 - 1 - 4 - 2
    assert abs(s[0]["meta_confiance"] - 0.3) < 1e-9
    assert s[1]["score"] == -7


def test_les_blocages_ne_bougent_pas(ap):
    """Strategie, crypto et heure a eviter : les memes signaux sautent, regle de preuve en place ou coupee."""
    from datetime import datetime
    _poser(ap, _gagnante(), [])
    ap.recalculer_avec_archive()
    signaux = [{"symbole": "S0USDT", "strategie": "petite", "score": 5}, {"symbole": "S1USDT", "strategie": "mauvaise", "score": 5},
               {"symbole": "BADUSDT", "strategie": "petite", "score": 5}]
    sorties = {}
    for regle in ("1", "0"):
        os.environ["APPRENTISSAGE_PREUVE"] = regle
        _learning_genereux(ap, stats_strategies={"mauvaise": {"n": 20, "gagnants": 2, "pnl_total": -30.0, "win_rate": 10.0}},
                           stats_par_crypto={"BADUSDT": {"n": 20, "gagnants": 2, "win_rate": 10.0, "pnl_total": -30.0}})
        recs = ap.get_recommandations()
        assert "mauvaise" in recs["strategies_a_eviter"] and "BADUSDT" in recs["cryptos_a_eviter"]
        sorties[regle] = [(s["symbole"], s["strategie"]) for s in ap.filtrer_signaux_avec_apprentissage([dict(s) for s in signaux])]
    assert sorties["1"] == sorties["0"] == [("S0USDT", "petite")]
    os.environ["APPRENTISSAGE_PREUVE"] = "1"
    h = datetime.now().hour
    _learning_genereux(ap, stats_horaires={str(h): {"n": 20, "gagnants": 2, "win_rate": 10.0, "pnl_total": -30.0}})
    assert h in ap.get_recommandations()["heures_a_eviter"]
    for regle in ("1", "0"):
        os.environ["APPRENTISSAGE_PREUVE"] = regle
        assert ap.filtrer_signaux_avec_apprentissage([dict(s) for s in signaux] + [{"symbole": "E", "strategie": "x", "etoile": True}]) == [{"symbole": "E", "strategie": "x", "etoile": True}]


def test_regle_coupee_les_bonus_reviennent_comme_avant(ap, monkeypatch):
    _poser(ap, _gagnante(), [])
    ap.recalculer_avec_archive()
    _learning_genereux(ap)
    monkeypatch.setenv("APPRENTISSAGE_PREUVE", "0")
    assert ap.strategies_prouvees() is None
    s = ap.filtrer_signaux_avec_apprentissage([{"symbole": "S0USDT", "strategie": "petite", "score": 5}])
    assert s[0]["score"] >= 5 + 1 + 1 + 3 and s[0]["meta_confiance"] > 0.5


def test_le_rapport_dit_qui_a_droit_aux_bonus(ap):
    _poser(ap, _gagnante(), [_trade(i, "petite", 0.5, "12-01") for i in range(5)])
    ap.recalculer_avec_archive()
    r = ap.rapport_preuve()
    assert "Trades analyses : 45" in r
    lignes = {l.split()[0]: l for l in r.splitlines()[1:] if l.strip()}
    assert "bonus permis" in lignes["gagnante"] and "pas de preuve" in lignes["petite"]


# ------------------------------------------------------------------ l'installeur
def _avant():
    """apprentissage_trader.py tel qu'il etait avant la reparation (le commit ou l'installeur a ete ecrit)."""
    r = subprocess.run(["git", "show", "a519f89d864baf22815891d6242842e2220a6fbc:apprentissage_trader.py"], cwd=RACINE, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("historique git indisponible")
    return r.stdout


def test_le_depot_est_exactement_l_ancien_code_plus_les_blocs():
    avant = _avant()
    nouveau, etat = INST.corriger(avant)
    assert etat == "pose"
    assert nouveau == open(os.path.join(RACINE, "apprentissage_trader.py"), encoding="utf-8").read()
    assert INST.corriger(nouveau) == (nouveau, "deja")
    for ancien, _ in INST.BLOCS:
        assert avant.count(ancien) == 1


def test_un_fichier_inconnu_n_est_pas_touche():
    avant = _avant()
    for texte in ("print('autre chose')\n", avant.replace("trades_fermes = _trades_valides(trades_fermes)", "trades_fermes = list(trades_fermes)"),
                  avant + "\ndef avec_archive(x):\n    return x\n"):
        rendu, etat = INST.corriger(texte)
        assert rendu == texte and etat not in ("pose", "deja")


def test_l_essai_refuse_l_ancien_code_et_un_code_casse():
    avant = _avant()
    assert INST._essai(INST.corriger(avant)[0]) is None
    assert INST._essai(avant) is not None
    assert "compile" in INST._essai("def x(:\n")


def test_l_installeur_ne_retire_aucun_blocage():
    """Les blocs poses n'enlevent aucune ligne de l'ancien code, sauf les deux lignes qu'ils completent."""
    for i, (ancien, nouveau) in enumerate(INST.BLOCS):
        manquantes = [l for l in ancien.splitlines() if l.strip() and l not in nouveau.splitlines()]
        if i == 1:
            assert manquantes == ["    trades_fermes = _trades_valides(trades_fermes)"]
        else:
            assert manquantes == [], (i, manquantes)


def _copie(tmp_path):
    d = tmp_path / "bot"
    d.mkdir()
    (d / "apprentissage_trader.py").write_text(_avant(), encoding="utf-8")
    shutil.copy(os.path.join(RACINE, "installer_apprentissage_preuve.py"), d / "installer_apprentissage_preuve.py")
    cour = [_trade(i, "petite", 0.5, "12-01") for i in range(5)]
    (d / "trades_archive.json").write_text(json.dumps({"trades": _gagnante()}))
    (d / "paper_trading.json").write_text(json.dumps({"trades_fermes": cour}))
    (d / "learning_trader.json").write_text(json.dumps({"trades_analyses": [], "confiance_globale": 44.0, "souvenir": "d'avant"}))
    return d


def _lancer(d, *args):
    env = {k: v for k, v in os.environ.items() if k not in ("CIBLE", "APPRENTISSAGE_PREUVE", "APPRENTISSAGE_ARCHIVE", "PYTHONPATH")}
    env.update({"SANS_REDEMARRAGE": "1", "ATTENTE_S": "0"})
    return subprocess.run([sys.executable, "-B", "installer_apprentissage_preuve.py"] + list(args), cwd=str(d), capture_output=True, text=True, timeout=300, env=env)


def test_pose_etat_puis_annulation_a_l_identique(tmp_path):
    d = _copie(tmp_path)
    code_avant = (d / "apprentissage_trader.py").read_bytes()
    learning_avant = (d / "learning_trader.json").read_bytes()
    r = _lancer(d)
    assert r.returncode == 0 and "APPRENTISSAGE_PREUVE_POSE" in r.stdout, r.stdout + r.stderr
    assert (d / "apprentissage_trader.py").read_text(encoding="utf-8") == open(os.path.join(RACINE, "apprentissage_trader.py"), encoding="utf-8").read()
    assert (d / "sauvegardes" / "apprentissage_preuve" / "apprentissage_trader.py").read_bytes() == code_avant
    assert (d / "sauvegardes" / "apprentissage_preuve" / "learning_trader.json").read_bytes() == learning_avant
    l = json.loads((d / "learning_trader.json").read_text())
    assert l["total_trades"] == 45 and l["confiance_globale"] == 44.0
    assert "Trades analyses : 45" in r.stdout and "bonus permis" in r.stdout
    r = _lancer(d)
    assert r.returncode == 0 and "deja en place" in r.stdout
    r = _lancer(d, "etat")
    assert r.returncode == 0 and "MEMOIRE ET PREUVE" in r.stdout
    r = _lancer(d, "annuler")
    assert r.returncode == 0 and "APPRENTISSAGE_PREUVE_ANNULE" in r.stdout, r.stdout + r.stderr
    assert (d / "apprentissage_trader.py").read_bytes() == code_avant
    assert (d / "learning_trader.json").read_bytes() == learning_avant
    assert _lancer(d, "etat").returncode == 1


def test_version_inconnue_arret_sans_rien_changer(tmp_path):
    d = _copie(tmp_path)
    (d / "apprentissage_trader.py").write_text("print('une autre version')\n", encoding="utf-8")
    learning_avant = (d / "learning_trader.json").read_bytes()
    r = _lancer(d)
    assert r.returncode == 1 and "Rien n'a ete change" in r.stdout and "sha256" in r.stdout
    assert (d / "apprentissage_trader.py").read_text() == "print('une autre version')\n"
    assert (d / "learning_trader.json").read_bytes() == learning_avant and not (d / "sauvegardes").exists()
    assert "Rien a annuler" in _lancer(d, "annuler").stdout
