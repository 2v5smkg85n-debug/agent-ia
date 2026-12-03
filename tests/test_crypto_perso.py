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


# ---------------------------------------------------------------- le tampon de date (crypto_perso/tampon.py)

def _tampon():
    import importlib.util
    spec = importlib.util.spec_from_file_location("tampon", os.path.join(RACINE, "crypto_perso", "tampon.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _operation(texte, jeton="JETON", erreur=None, date=1796275722):
    return {"blockTime": date, "meta": {"err": erreur, "innerInstructions": []},
            "transaction": {"message": {"instructions": [
                {"parsed": texte, "program": "spl-memo", "programId": "Memo4c2pN8afCj432Lb7RMVKi9PbQnnW7ewFFaV3oAH"},
                {"parsed": {"type": "burnChecked", "info": {"mint": jeton, "authority": "MOI",
                                                            "tokenAmount": {"uiAmountString": "1"}}}, "program": "spl-token"}]}}}


def test_tampon_empreinte_et_texte_inscrit(tmp_path):
    import hashlib
    t = _tampon()
    f = tmp_path / "Mon œuvre secrète.txt"
    f.write_bytes(b"bonjour")
    e, taille, nom = t.empreinte_source(str(f))
    assert e == hashlib.sha256(b"bonjour").hexdigest() and taille == 7 and nom == "Mon œuvre secrète.txt"
    texte = t.texte_du_tampon("ELI7", e)
    assert texte == "ELI7-TAMPON:1:sha256:" + e and "secr" not in texte            # seule l'empreinte part sur le reseau

    class Faux:
        def __init__(self): self.reste = [b"bon", b"jour", b""]
        def read(self, n): return self.reste.pop(0)
        def __enter__(self): return self
        def __exit__(self, *a): return False
    assert t.empreinte_source("https://exemple.fr/dossier/a.png", ouvrir=lambda u: Faux()) == (e, 7, "a.png")
    (tmp_path / "vide").write_bytes(b"")
    for mauvais in (str(tmp_path / "absent"), str(tmp_path / "vide")):
        try:
            t.empreinte_source(mauvais)
            assert False
        except t.Arret:
            pass


def test_tampon_controle_d_une_operation():
    t = _tampon()
    e, autre = "a" * 64, "b" * 64
    bon = t.controler(_operation(t.texte_du_tampon("ELI7", e)), e, "ELI7", "JETON")
    assert bon["valide"] and bon["date"] == 1796275722 and bon["jeton"] == "JETON" and bon["unites"] == "1"
    assert t.controler(_operation(t.texte_du_tampon("ELI7", e)), e)["valide"]                     # sans connaitre le jeton
    assert "FICHIER_DIFFERENT" in t.controler(_operation(t.texte_du_tampon("ELI7", e)), autre)["raison"]
    assert "echoue" in t.controler(_operation(t.texte_du_tampon("ELI7", e), erreur={"x": 1}), e)["raison"]
    assert "aucun tampon" in t.controler(_operation("bonjour"), e)["raison"]
    assert "aucun tampon" in t.controler(_operation("ELI7-TAMPON:1:sha256:" + e + "0"), e)["raison"]
    assert "autre jeton" in t.controler(_operation(t.texte_du_tampon("AUTRE", e)), e, "ELI7")["raison"]
    assert "jeton attendu" in t.controler(_operation(t.texte_du_tampon("ELI7", e), jeton="FAUX"), e, "ELI7", "JETON")["raison"]
    assert "inconnue" in t.controler(None, e)["raison"]
    faux_programme = _operation(t.texte_du_tampon("ELI7", e))
    faux_programme["transaction"]["message"]["instructions"][0].update(program="autre", programId="Faux111")
    assert not t.controler(faux_programme, e)["valide"]                                          # un texte hors programme memo ne compte pas


def test_tampon_pose_un_seul_jeton_par_fichier(tmp_path, monkeypatch, capsys):
    t = _tampon()
    f = tmp_path / "oeuvre.bin"
    f.write_bytes(b"x" * 1000)
    e = t.empreinte_fichier(str(f))[0]
    depenses = []

    def faux_appel(url, methode, parametres, delai=20, transport=None):
        if methode == "getTokenAccountsByOwner":
            return {"value": [{"pubkey": "COMPTE", "account": {"data": {"parsed": {"info": {"tokenAmount": {"uiAmountString": "21000000"}}}}}}]}
        if methode == "getBalance":
            return {"value": 46000000}
        if methode == "getSignaturesForAddress":
            return []
        return _operation(t.texte_du_tampon("ELI7", e))

    def faux_lancer(cmd):
        depenses.append(cmd)
        return type("R", (), {"returncode": 0, "stdout": '{"signature": "%s"}' % ("5" * 88), "stderr": ""})()

    monkeypatch.setattr(t, "appel", faux_appel)
    monkeypatch.setattr(t, "depenser", lambda config, compte, texte: t.__dict__["_vrai_depenser"](config, compte, texte, faux_lancer))
    t._vrai_depenser = _tampon().depenser
    monkeypatch.setattr(t, "envoyer_telegram", lambda texte: False)
    args = ["tamponner", "--donnees", str(tmp_path / "d"), "--reseau", "reel", "--url", "http://x", "--config", "c.yml",
            "--adresse", "MOI", "--jeton", "JETON", "--symbole", "ELI7", "--source", str(f), "--titre", "Mon titre", "--telegram"]
    assert t.main(args) == 0
    sortie = capsys.readouterr().out
    assert "TAMPON_POSE" in sortie and e in sortie and "2026-12-03" in sortie and "ESSAI" not in sortie
    assert "ni un depot legal ni un titre de propriete" in sortie and "pas : qui en est l'auteur" in sortie
    assert len(depenses) == 1
    cmd = depenses[0]
    assert cmd[:6] == ["spl-token", "--config", "c.yml", "--program-2022", "burn", "COMPTE"] and cmd[6] == "1"      # 1 jeton, jamais plus
    assert cmd[cmd.index("--with-memo") + 1] == "ELI7-TAMPON:1:sha256:" + e and "Mon titre" not in " ".join(cmd)
    assert (tmp_path / "d" / "certificats" / ("reel_%s.txt" % e[:16])).read_text(encoding="utf-8").startswith("CERTIFICAT")
    assert t.main(args) == 0                                                   # meme fichier : rien n'est depense
    assert "DEJA_TAMPONNE" in capsys.readouterr().out and len(depenses) == 1
    assert t.main(["verifier", "--donnees", str(tmp_path / "d"), "--reseau", "reel", "--url", "http://x", "--source", str(f)]) == 0
    assert "TAMPON_VALIDE" in capsys.readouterr().out
    assert t.main(["tampons", "--donnees", str(tmp_path / "d")]) == 0 and "1 tampon(s)" in capsys.readouterr().out


def test_tampon_refuse_sans_jeton_ni_sol(tmp_path, monkeypatch, capsys):
    t = _tampon()
    f = tmp_path / "a"
    f.write_bytes(b"a")
    appele = []
    monkeypatch.setattr(t, "depenser", lambda *a, **k: appele.append(a))
    base = ["tamponner", "--donnees", str(tmp_path / "d"), "--reseau", "reel", "--url", "http://x", "--adresse", "MOI",
            "--jeton", "JETON", "--symbole", "ELI7", "--source", str(f)]
    for comptes, sol, mot in (([], 46000000, "plus de ELI7"), ([("COMPTE", "0.5")], 46000000, "plus de ELI7"),
                              ([("COMPTE", "5")], 10, "frais de reseau")):
        def faux_appel(url, methode, parametres, delai=20, transport=None, comptes=comptes, sol=sol):
            if methode == "getBalance":
                return {"value": sol}
            if methode == "getSignaturesForAddress":
                return []
            return {"value": [{"pubkey": c, "account": {"data": {"parsed": {"info": {"tokenAmount": {"uiAmountString": q}}}}}}
                              for c, q in comptes]}
        monkeypatch.setattr(t, "appel", faux_appel)
        assert t.main(base) == 1 and mot in capsys.readouterr().out
    assert appele == [] and not (tmp_path / "d").exists()


def test_tampon_script_refus_et_cle_jamais_lue(tmp_path):
    for args, mot in (((("tamponner", "reel", "ELI7", "/etc/hostname")), "aucun jeton"),
                      (("tamponner", "ailleurs", "ELI7", "/etc/hostname"), "essai"),
                      (("verifier", "reel", str(tmp_path / "absent")), "introuvable"),
                      (("verifier", "ailleurs", "/etc/hostname"), "essai")):
        code, sortie = lancer(tmp_path, *args)
        assert code == 1 and mot in sortie, (args, sortie)
    code, sortie = lancer(tmp_path, "tampons")
    assert code == 0 and "Aucun tampon" in sortie
    assert not (tmp_path / "donnees").exists()                      # verifier et lister ne creent ni portefeuille ni outils
    source = open(os.path.join(RACINE, "crypto_perso", "tampon.py"), encoding="utf-8").read()
    for interdit in ("portefeuille.json", "keypair", "transfer", "ALL", "import requests"):
        assert interdit not in source
    assert source.count('"spl-token"') == 1 and '"burn", compte, "1"' in source      # une seule commande depense, et un seul jeton
    assert _tampon().envoyer_telegram("x", env=str(tmp_path / "pas_de_env")) is False
