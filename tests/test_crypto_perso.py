# -*- coding: utf-8 -*-
"""Le createur de jeton (crypto_perso/creer_jeton.sh) : refus avant toute installation, cle jamais affichee."""
import os
import subprocess

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(RACINE, "crypto_perso", "creer_jeton.sh")


def lancer(tmp_path, *args):
    env = dict(os.environ, JETON_DOSSIER=str(tmp_path / "donnees"), HOME=str(tmp_path), PATH="/usr/bin:/bin")
    r = subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True, env=env, timeout=20)
    return r.returncode, r.stdout + r.stderr


def test_syntaxe_et_refus_avant_toute_installation(tmp_path):
    assert subprocess.run(["bash", "-n", SCRIPT]).returncode == 0
    for args, mot in ((("creer", "ailleurs", "Nom", "ABC", "10"), "essai"),
                      (("creer", "reel", "", "ABC", "10"), "nom"),
                      (("creer", "reel", "N" * 33, "ABC", "10"), "nom"),
                      (("creer", "reel", "Nom", "abc", "10"), "symbole"),
                      (("creer", "reel", "Nom", "ABC", "1.5"), "quantite"),
                      (("creer", "reel", "Nom", "ABC", "0"), "quantite"),
                      (("lien", "reel", "ABC", "https://exemple.fr/a.json"), "aucun jeton"),
                      (("envoyer", "reel", "ABC", "x", "10"), "aucun jeton"),
                      (("adresse",), "reseau"), ((), "Usage")):
        code, sortie = lancer(tmp_path, *args)
        assert code == 1 and mot in sortie, (args, sortie)
    assert not (tmp_path / "donnees").exists()            # rien installe, aucun portefeuille cree
    code, sortie = lancer(tmp_path, "etat")
    assert code == 0 and "Aucun jeton" in sortie


def test_la_cle_n_est_jamais_affichee_ni_publiee():
    source = open(SCRIPT, encoding="utf-8").read()
    for interdit in ('cat "$CLE"', "cat $CLE", "recover", "--outfile -", "base58"):
        assert interdit not in source
    assert "authorize \"$JETON\" mint --disable" in source and "--enable-freeze" not in source
    assert "crypto_perso/donnees/" in open(os.path.join(RACINE, ".gitignore"), encoding="utf-8").read()


def test_fiche_du_jeton_eli7():
    import json
    fiche = json.load(open(os.path.join(RACINE, "crypto_perso", "jetons", "ELI7.json"), encoding="utf-8"))
    assert fiche["name"] == "Eli" and fiche["symbol"] == "ELI7" and fiche["image"].endswith("/crypto_perso/jetons/ELI7.png")
    assert os.path.getsize(os.path.join(RACINE, "crypto_perso", "jetons", "ELI7.png")) < 200_000
    source = open(SCRIPT, encoding="utf-8").read()
    assert "--fund-recipient" in source and "update-metadata" in source
