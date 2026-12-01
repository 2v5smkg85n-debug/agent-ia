# -*- coding: utf-8 -*-
"""Tests du coupe-circuit (protection_capital.py) et de son option de pause progressive du 01/12/2026."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import protection_capital as pc  # noqa: E402


def portefeuille(pertes, valeur=980.0):
    fermes = [{"gain_eur": 1.0}] + [{"gain_eur": -1.0} for _ in range(pertes)]
    return {"liquidites": valeur, "positions": [], "capital_initial": 1000, "trades_fermes": fermes}


@pytest.fixture
def cc(tmp_path, monkeypatch):
    horloge = {"t": 1_800_000_000.0}
    messages = []
    monkeypatch.setattr(pc, "STATE_FILE", str(tmp_path / "protection_capital.json"))
    monkeypatch.setattr(pc.time, "time", lambda: horloge["t"])
    monkeypatch.setattr(pc, "_alerter", lambda raison, duree=pc.RESUME_DELAI: messages.append((raison, duree)))
    monkeypatch.setattr(pc, "_env", lambda nom, defaut: os.environ.get(nom, defaut))
    monkeypatch.delenv("COUPE_CIRCUIT_PROGRESSIF", raising=False)
    horloge["messages"] = messages
    return horloge


def test_option_eteinte_par_defaut_rien_ne_change(cc):
    assert pc.progressif() is False
    assert pc.duree_pause(9) == pc.RESUME_DELAI == 1800
    assert pc.verifier_pause(portefeuille(4)) == (False, "")
    pause, raison = pc.verifier_pause(portefeuille(9))
    assert pause and "9 pertes" in raison
    assert cc["messages"] == [(raison, 1800)]
    cc["t"] += 1799
    assert pc.verifier_pause(portefeuille(9))[0] is True
    cc["t"] += 2
    assert pc.verifier_pause(portefeuille(9)) == (False, "")           # reprise apres 30 min, comme avant
    cc["t"] += 3599
    assert pc.verifier_pause(portefeuille(9))[0] is False              # une heure sans compter les pertes
    cc["t"] += 2
    assert pc.verifier_pause(portefeuille(9))[0] is True


@pytest.mark.parametrize("pertes,duree", [(5, 1800), (6, 1800), (7, 7200), (8, 7200), (9, 21600), (14, 21600)])
def test_pause_progressive(cc, monkeypatch, pertes, duree):
    monkeypatch.setenv("COUPE_CIRCUIT_PROGRESSIF", "1")
    assert pc.progressif() is True and pc.duree_pause(pertes) == duree
    assert pc.verifier_pause(portefeuille(pertes))[0] is True
    assert cc["messages"][-1][1] == duree
    cc["t"] += duree - 1
    assert pc.verifier_pause(portefeuille(pertes))[0] is True          # toujours en pause juste avant l'echeance
    cc["t"] += 2
    assert pc.verifier_pause(portefeuille(pertes)) == (False, "")      # jamais definitive : reprise automatique
    cc["t"] += 3599
    assert pc.verifier_pause(portefeuille(pertes))[0] is False         # la periode de grace n'a pas change


def test_pause_progressive_sous_le_seuil_et_drawdown(cc, monkeypatch):
    monkeypatch.setenv("COUPE_CIRCUIT_PROGRESSIF", "1")
    assert pc.verifier_pause(portefeuille(4)) == (False, "")
    assert pc.duree_pause(9, pour_pertes=False) == 1800
    pause, raison = pc.verifier_pause(portefeuille(9, valeur=850.0))   # drawdown de 15 % : pause de 30 min
    assert pause and "drawdown" in raison and cc["messages"][-1][1] == 1800


def test_couper_l_option_en_cours_de_pause(cc, monkeypatch):
    monkeypatch.setenv("COUPE_CIRCUIT_PROGRESSIF", "1")
    assert pc.verifier_pause(portefeuille(9))[0] is True               # pause de 6 h engagee
    monkeypatch.setenv("COUPE_CIRCUIT_PROGRESSIF", "0")
    cc["t"] += 21601
    assert pc.verifier_pause(portefeuille(9)) == (False, "")
    cc["t"] += 3601
    assert pc.verifier_pause(portefeuille(9))[0] is True
    assert cc["messages"][-1][1] == 1800                               # la pause suivante revient a 30 min


def test_texte_des_durees():
    assert [pc._texte_duree(x) for x in (1800, 7200, 21600, 5400)] == ["30 min", "2 h", "6 h", "90 min"]


def test_regler_l_option_dans_env(tmp_path, monkeypatch):
    monkeypatch.setattr(pc, "DOSSIER", str(tmp_path))
    env = tmp_path / ".env"
    env.write_text("TELEGRAM_BOT_TOKEN=abc\nRISQUE_PCT=0.10")          # pas de saut de ligne final
    os.chmod(env, 0o600)
    assert "Rien n'a ete change" in pc.regler_progressif("oui") and env.read_text() == "TELEGRAM_BOT_TOKEN=abc\nRISQUE_PCT=0.10"
    assert "ALLUMEE" in pc.regler_progressif("1")
    assert env.read_text() == "TELEGRAM_BOT_TOKEN=abc\nRISQUE_PCT=0.10\nCOUPE_CIRCUIT_PROGRESSIF=1\n"
    assert "ETEINTE" in pc.regler_progressif("0")
    assert env.read_text() == "TELEGRAM_BOT_TOKEN=abc\nRISQUE_PCT=0.10\nCOUPE_CIRCUIT_PROGRESSIF=0\n"
    assert oct(os.stat(env).st_mode & 0o777) == "0o600"                 # les droits du fichier ne bougent pas
    os.remove(env)
    pc.regler_progressif("1")
    assert env.read_text() == "COUPE_CIRCUIT_PROGRESSIF=1\n"
