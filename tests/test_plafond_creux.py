# -*- coding: utf-8 -*-
"""Plafond d'achats de creux ouverts ensemble (plugins/plafond_creux.py, 6/12/2026)."""
import importlib.util
import os

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _charger(tmp_path, env=""):
    """Charge le plugin comme le fait paper_trading._charger_plugins, dans un dossier isole (.env propre)."""
    pdir = tmp_path / "plugins"
    pdir.mkdir(exist_ok=True)
    src = open(os.path.join(RACINE, "plugins", "plafond_creux.py"), encoding="utf-8").read()
    (pdir / "plafond_creux.py").write_text(src, encoding="utf-8")
    (tmp_path / ".env").write_text(env, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("plugin_plafond_creux", str(pdir / "plafond_creux.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def _env_propre(monkeypatch):
    monkeypatch.delenv("PLAFOND_CREUX", raising=False)
    monkeypatch.delenv("PLAFOND_CREUX_STRATEGIES", raising=False)


def _pos(sym, strat="rsi_oversold"):
    return {"symbole": sym + "USDT", "strategie": strat}


def test_defaut_deux_et_autres_strategies_libres(tmp_path):
    m = _charger(tmp_path)
    assert m.plafond() == 2
    creux = {"symbole": "INJUSDT", "strategie": "rsi_oversold"}
    assert m.hook_entree({"positions": []}, creux) == (True, "")
    assert m.hook_entree({"positions": [_pos("NEAR")]}, creux)[0] is True
    ok, raison = m.hook_entree({"positions": [_pos("NEAR"), _pos("ETH"), _pos("FET", "volume_spike")]}, creux)
    assert ok is False and "NEAR" in raison and "ETH" in raison and "FET" not in raison
    # une autre strategie n'est jamais bloquee, meme plafond atteint
    assert m.hook_entree({"positions": [_pos("NEAR"), _pos("ETH")]}, {"symbole": "SOLUSDT", "strategie": "volume_spike"})[0] is True
    # les positions d'autres strategies ne comptent pas
    assert m.hook_entree({"positions": [_pos("A", "ia_autonome"), _pos("B", "volume_spike"), _pos("C")]}, creux)[0] is True
    assert m.self_test() is True


def test_rejeu_du_24_novembre(tmp_path):
    """Les 8 trades du 24/11/2026 : le plafond a 2 refuse SOL, PENDLE, PENDLE et INJ (-9,51 EUR), garde NEAR, ETH, BTC."""
    m = _charger(tmp_path)
    trades = [("FET", "volume_spike", "02:35", "16:03", -1.53), ("NEAR", "rsi_oversold", "04:06", "11:16", -2.37),
              ("ETH", "rsi_oversold", "05:13", "15:17", -2.99), ("SOL", "rsi_oversold", "05:16", "11:15", -2.55),
              ("PENDLE", "rsi_oversold", "05:41", "09:02", -2.71), ("PENDLE", "rsi_oversold", "10:33", "13:08", -2.77),
              ("BTC", "rsi_oversold", "12:15", "17:03", -1.26), ("INJ", "rsi_oversold", "12:18", "13:10", -1.48)]
    gardes, refuses = [], []
    for sym, strat, o, f, g in trades:
        ouvertes = [_pos(s2, st2) for s2, st2, o2, f2, _ in gardes if o2 <= o < f2]
        ok, _ = m.hook_entree({"positions": ouvertes}, {"symbole": sym + "USDT", "strategie": strat})
        (gardes if ok else refuses).append((sym, strat, o, f, g))
    assert [(t[0], t[2]) for t in refuses] == [("SOL", "05:16"), ("PENDLE", "05:41"), ("PENDLE", "10:33"), ("INJ", "12:18")]
    assert round(sum(t[4] for t in refuses), 2) == -9.51


def test_reglages_env_relus_a_chaque_appel(tmp_path):
    m = _charger(tmp_path, "AUTRE=1\nPLAFOND_CREUX=1\n")
    creux = {"symbole": "INJUSDT", "strategie": "rsi_oversold"}
    assert m.plafond() == 1 and m.hook_entree({"positions": [_pos("NEAR")]}, creux)[0] is False
    (tmp_path / ".env").write_text("PLAFOND_CREUX=0  # coupe\n", encoding="utf-8")
    assert m.plafond() == 0 and m.hook_entree({"positions": [_pos("A"), _pos("B"), _pos("C")]}, creux)[0] is True
    assert m.self_test() is True
    (tmp_path / ".env").write_text("PLAFOND_CREUX=abc\n", encoding="utf-8")
    assert m.plafond() == 2
    (tmp_path / ".env").write_text("PLAFOND_CREUX=2\nPLAFOND_CREUX_STRATEGIES=rsi_oversold, pattern_reversal\n", encoding="utf-8")
    assert m.hook_entree({"positions": [_pos("A"), _pos("B", "pattern_reversal")]}, {"symbole": "CUSDT", "strategie": "pattern_reversal"})[0] is False


def test_entrees_inattendues_ne_plantent_pas(tmp_path):
    m = _charger(tmp_path)
    creux = {"symbole": "INJUSDT", "strategie": "rsi_oversold"}
    assert m.hook_entree({}, creux)[0] is True
    assert m.hook_entree({"positions": None}, creux)[0] is True
    assert m.hook_entree({"positions": {"a": _pos("A"), "b": _pos("B")}}, creux)[0] is False
    assert m.hook_entree({"positions": [None, "x", _pos("A")]}, creux)[0] is True
    assert m.hook_entree({"positions": [_pos("A"), _pos("B")]}, {"symbole": "X", "strategie": None, "source": "indicateurs"})[0] is True
    assert m.hook_entree({"positions": [_pos("A"), _pos("B")]}, None)[0] is True


# ------------------------------------------------------------------ couche propre du plafond (installer_plafond_couche.py)
import json
import sys

sys.path.insert(0, RACINE)

_BOUCLE = '''            for _fn, _mod in _plugins_charges:
                if hasattr(_mod, "hook_entree"):
                    try:
                        _allow, _raison = _mod.hook_entree(pf, signal)
                        if not _allow:
                            if _veto("plugin", signal, prix_actuel, f"  [PLUGIN {_fn}] bloque: {_raison}"):
                                return False
                    except Exception:
                        pass
'''


def test_correction_change_une_seule_ligne():
    import installer_plafond_couche as ins
    nouveau, etat = ins.corriger(_BOUCLE)
    assert etat == "pose"
    avant, apres = _BOUCLE.split("\n"), nouveau.split("\n")
    assert len(avant) == len(apres)
    assert sum(1 for a, b in zip(avant, apres) if a != b) == 1
    assert 'getattr(_mod, "COUCHE", "plugin")' in nouveau
    compile("def f(pf, signal, prix_actuel):\n" + nouveau, "<essai>", "exec")
    assert ins.corriger(nouveau) == (nouveau, "deja")


def test_correction_refusee_si_le_fichier_est_inattendu():
    import installer_plafond_couche as ins
    for texte in ("print('rien')\n", _BOUCLE + _BOUCLE,
                  'if _veto("plugin", signal, prix_actuel, "hors boucle"):\n    return False\n'):
        nouveau, etat = ins.corriger(texte)
        assert nouveau == texte and etat not in ("pose", "deja")


def test_le_depot_lit_la_couche_du_module(tmp_path):
    import installer_plafond_couche as ins
    src = open(os.path.join(RACINE, "paper_trading.py"), encoding="utf-8").read()
    assert src.count(ins.NOUVEAU) == 1 and ins.ANCIEN not in src
    assert _charger(tmp_path).COUCHE == ins.COUCHE == "plafond_creux"


def test_plafond_bloque_meme_si_la_couche_des_modules_est_desarmee(tmp_path, monkeypatch):
    import entonnoir as en
    monkeypatch.delenv("ENTONNOIR_PLUGIN", raising=False)
    monkeypatch.delenv("ENTONNOIR_PLAFOND_CREUX", raising=False)
    en.LOG = str(tmp_path / "log.jsonl")
    en.LOG_EVAL = str(tmp_path / "eval.jsonl")
    en._DEDUP.clear(); en._ETAT.clear(); en._BILAN["t"] = 0.0; en._BILAN["v"] = None
    with open(en.LOG_EVAL, "a") as f:   # la couche commune a coute : 25 objectifs manques, 5 stops evites
        for i, r in enumerate(["tp"] * 25 + ["sl"] * 5):
            f.write(json.dumps({"cle": f"plugin|X|s|{i}", "couche": "plugin", "sym": "XUSDT", "strategie": "s",
                                "armee": True, "resultat": r, "r": 2.0 if r == "tp" else -1.0}) + "\n")
    m = _charger(tmp_path)
    sig = {"symbole": "INJUSDT", "strategie": "rsi_oversold", "sl_pct": 1.5}
    ok, _ = m.hook_entree({"positions": [_pos("NEAR"), _pos("ETH")]}, sig)
    assert ok is False
    # ce que fait paper_trading.ouvrir_position apres un refus de module
    assert en.veto("plugin", sig, 20.0, msg="") is False                              # couche commune : note, laisse passer
    assert en.veto(getattr(m, "COUCHE", "plugin"), sig, 20.0, msg="") is True         # couche du plafond : bloque
    assert "plafond_creux" not in en.desarmees() and "plugin" in en.desarmees()
    en._DEDUP.clear(); en._ETAT.clear(); en._BILAN["t"] = 0.0; en._BILAN["v"] = None
