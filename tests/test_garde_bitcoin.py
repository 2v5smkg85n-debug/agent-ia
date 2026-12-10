"""Tests hors ligne du 10/12/2026 : garde_bitcoin.py coupe la regle « pas d'achat tant que le BTC est sous sa moyenne »
par un reglage dans .env, sans toucher aux autres lignes, et sait tout remettre."""
import os
import shutil
import stat
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import garde_bitcoin as GB  # noqa: E402

FACTICE = "valeur-factice-pour-le-test"
ENV_AVANT = "# reglages\nJETON_FACTICE=" + FACTICE + "\nPORTE_AUTO=1\nAUTRE='a=b'"      # pas de saut de ligne final


def test_poser_ajoute_la_ligne_sans_coller_a_la_derniere():
    t = GB.poser(ENV_AVANT, GB.CLE_TENDANCE, "0")
    assert t == ENV_AVANT + "\nPORTE_TENDANCE_LENTE=0\n"
    assert GB.valeur(t, GB.CLE_TENDANCE) == "0" and GB.valeur(ENV_AVANT, GB.CLE_TENDANCE) is None
    assert GB.poser(t, GB.CLE_TENDANCE, "0") == t


def test_poser_remplace_sur_place_et_retire_les_doublons():
    t = "A=1\nPORTE_TENDANCE_LENTE=1\nB=2\n  export PORTE_TENDANCE_LENTE = '1'\nPORTE_TENDANCE_LENTE_X=1\n"
    assert GB.valeur(t, GB.CLE_TENDANCE) == "1"
    assert GB.poser(t, GB.CLE_TENDANCE, "0") == "A=1\nPORTE_TENDANCE_LENTE=0\nB=2\nPORTE_TENDANCE_LENTE_X=1\n"
    assert GB.poser(t, GB.CLE_TENDANCE, None) == "A=1\nB=2\nPORTE_TENDANCE_LENTE_X=1\n"
    assert GB.poser("", GB.CLE_TENDANCE, "0") == "PORTE_TENDANCE_LENTE=0\n"
    assert GB.poser("# PORTE_TENDANCE_LENTE=1\n", GB.CLE_TENDANCE, "0") == "# PORTE_TENDANCE_LENTE=1\nPORTE_TENDANCE_LENTE=0\n"


def test_le_reglage_est_bien_celui_que_la_porte_lit(tmp_path, monkeypatch):
    import config_env
    import porte_entree as pe
    monkeypatch.delenv("PORTE_TENDANCE_LENTE", raising=False)
    monkeypatch.setattr(pe, "filtres_desarmes", lambda: set())
    monkeypatch.setattr(config_env, "DOSSIER", str(tmp_path))
    for texte, attendu in ((ENV_AVANT, True), (GB.poser(ENV_AVANT, GB.CLE_TENDANCE, "0"), False)):
        (tmp_path / ".env").write_text(texte)
        monkeypatch.setattr(config_env, "_CACHE", {"t": 0.0, "d": {}})
        assert pe._actif("TENDANCE_LENTE") is attendu
        assert pe._actif("BAISSE") is True          # la garde de baisse n'est pas concernee


def test_le_module_d_argent_reel_ne_lit_pas_ces_reglages():
    reel = open(os.path.join(RACINE, "kraken" + "_reel.py"), encoding="utf-8").read()
    for mot in ("PORTE_", "ENTONNOIR_", "porte_entree", "import entonnoir"):
        assert mot not in reel, mot


def _copie(tmp_path, env=ENV_AVANT):
    d = tmp_path / "bot"
    d.mkdir()
    for f in ("garde_bitcoin.py", "porte_entree.py", "config_env.py", "entonnoir.py"):
        shutil.copy(os.path.join(RACINE, f), d / f)
    if env is not None:
        (d / ".env").write_text(env)
        os.chmod(d / ".env", 0o600)
    return d


def _lancer(d, *args):
    env = {k: v for k, v in os.environ.items() if k not in ("CIBLE", "PYTHONPATH", "PORTE_TENDANCE_LENTE", "ENTONNOIR_PROFESSEURS", "PORTE_AUTO")}
    env.update({"SANS_REDEMARRAGE": "1", "ATTENTE_S": "0"})
    return subprocess.run([sys.executable, "-B", "garde_bitcoin.py"] + list(args), cwd=str(d), capture_output=True, text=True, timeout=300, env=env)


def test_couper_puis_remettre(tmp_path):
    d = _copie(tmp_path)
    r = _lancer(d)
    assert r.returncode == 0 and "GARDE_BITCOIN_COUPEE" in r.stdout, r.stdout + r.stderr
    assert FACTICE not in r.stdout + r.stderr
    texte = (d / ".env").read_text()
    assert texte == ENV_AVANT + "\nPORTE_TENDANCE_LENTE=0\n"
    assert stat.S_IMODE(os.stat(d / ".env").st_mode) == 0o600
    assert "Regle du bitcoin (porte, tendance lente)  : ne bloque plus" in r.stdout
    assert "Veto des professeurs                      : bloque" in r.stdout
    assert "Garde de baisse (2 positions, 2 stops)    : bloque" in r.stdout
    r = _lancer(d)                                   # deuxieme lancement : rien de plus
    assert r.returncode == 0 and "deja en place" in r.stdout and (d / ".env").read_text() == texte
    r = _lancer(d, "etat")
    assert r.returncode == 0 and "PORTE_TENDANCE_LENTE = 0" in r.stdout and "ENTONNOIR_PROFESSEURS absent" in r.stdout and FACTICE not in r.stdout
    r = _lancer(d, "remettre")
    assert r.returncode == 0 and "GARDE_BITCOIN_REMISE" in r.stdout, r.stdout + r.stderr
    assert (d / ".env").read_text() == ENV_AVANT + "\n"
    assert "Regle du bitcoin (porte, tendance lente)  : bloque" in r.stdout
    assert "Rien a remettre" in _lancer(d, "remettre").stdout


def test_professeurs_en_plus_puis_tout_remettre_aux_valeurs_d_avant(tmp_path):
    avant = "PORTE_TENDANCE_LENTE=1\nENTONNOIR_PROFESSEURS=1\nX=3\n"
    d = _copie(tmp_path, avant)
    r = _lancer(d)
    assert r.returncode == 0 and (d / ".env").read_text() == "PORTE_TENDANCE_LENTE=0\nENTONNOIR_PROFESSEURS=1\nX=3\n"
    r = _lancer(d, "professeurs")
    assert r.returncode == 0 and (d / ".env").read_text() == "PORTE_TENDANCE_LENTE=0\nENTONNOIR_PROFESSEURS=0\nX=3\n"
    assert "Veto des professeurs                      : ne bloque plus" in r.stdout
    r = _lancer(d, "remettre")
    assert r.returncode == 0 and (d / ".env").read_text() == avant


def test_sans_env_rien_n_est_cree(tmp_path):
    d = _copie(tmp_path, env=None)
    r = _lancer(d)
    assert r.returncode == 1 and "Rien n'a ete change" in r.stdout
    assert not (d / ".env").exists() and not (d / "sauvegardes").exists()
