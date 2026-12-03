# -*- coding: utf-8 -*-
"""La reception Telegram du tampon de date (crypto_perso/tampon_telegram.py) : rien n'est depense sans le mot tampon."""
import hashlib
import importlib.util
import json
import os
import shutil
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _module(nom):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(RACINE, "crypto_perso", nom + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Banc:
    """Un faux Telegram : les fichiers sont des fichiers locaux, les messages et les appels au script sont notes."""

    def __init__(self, tmp_path, monkeypatch, jeton=True):
        self.tg = _module("tampon_telegram")
        self.dossier = tmp_path / "donnees"
        self.dossier.mkdir()
        monkeypatch.setenv("JETON_DOSSIER", str(self.dossier))
        monkeypatch.delenv("TAMPON_RESEAU", raising=False)
        monkeypatch.delenv("TAMPON_SYMBOLE", raising=False)
        monkeypatch.delenv("TAMPON_MAX_JOUR", raising=False)
        if jeton:
            (self.dossier / "jetons.jsonl").write_text(
                json.dumps({"reseau": "essai", "symbole": "TEST"}) + "\n" + json.dumps({"reseau": "reel", "symbole": "ELI7"}) + "\n")
        self.messages, self.appels, self.reponse = [], [], (0, "TAMPON_POSE")
        monkeypatch.setattr(self.tg, "_script", self._script)
        self.tmp = tmp_path

    def _script(self, *arguments, delai=240):
        self.appels.append(arguments)
        return self.reponse

    def envoyer(self, texte):
        self.messages.append(texte)
        return True

    def telecharger(self, jeton_bot, identifiant, destination):
        shutil.copy(identifiant, destination)
        contenu = open(destination, "rb").read()
        return hashlib.sha256(contenu).hexdigest(), len(contenu)

    def fichier(self, nom, contenu=b"mon oeuvre"):
        chemin = self.tmp / nom
        chemin.write_bytes(contenu)
        return {"file_id": str(chemin), "file_name": nom, "file_size": len(contenu)}

    def recu(self, message):
        return self.tg.traiter(message, self.envoyer, "JETON_DU_BOT", telecharger=self.telecharger, fond=False)


def test_lire_demande_et_nom_propre():
    tg = _module("tampon_telegram")
    assert tg.lire_demande("tampon") == ("tamponner", "")
    assert tg.lire_demande("Tampon Mon dessin du 3") == ("tamponner", "Mon dessin du 3")
    assert tg.lire_demande("TAMPONNER") == ("tamponner", "")
    assert tg.lire_demande("Vérifier") == ("verifier", "")
    assert tg.lire_demande("verifier " + "5" * 88) == ("verifier", "5" * 88)
    assert tg.lire_demande("vérifie les services du VPS") == (None, "")            # une phrase pour le chat, pas pour le tampon
    assert tg.lire_demande("tampons") == ("tampons", "")
    for autre in ("", None, "status", "tampons de date", "pnl", "bonjour tampon"):
        assert tg.lire_demande(autre) == (None, "")
    assert tg.nom_propre("../../etc/passwd") == "passwd"
    assert tg.nom_propre("..\\..\\.env") == "env"
    assert tg.nom_propre("Mon œuvre (v2).png") == "Mon œuvre (v2).png"
    assert tg.nom_propre("a;rm -rf $HOME.txt") == "a_rm -rf _HOME.txt" and tg.nom_propre("") == "fichier"


def test_un_fichier_sans_legende_ne_depense_rien_puis_tampon(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    assert b.recu({"document": b.fichier("dessin.png")}) is True
    assert b.appels == [] and "Rien n'est depense" in b.messages[-1] and "1 ELI7 detruit definitivement" in b.messages[-1]
    empreinte = hashlib.sha256(b"mon oeuvre").hexdigest()
    assert empreinte in b.messages[-1]
    range_ = b.dossier / "recus" / empreinte[:16] / "dessin.png"
    assert range_.read_bytes() == b"mon oeuvre"                                     # l'original est garde tel quel
    assert b.recu({"text": "Tampon Mon dessin"}) is True
    assert b.appels == [("tamponner", "reel", "ELI7", str(range_), "Mon dessin")]
    assert b.messages[-1] == "TAMPON_POSE"
    assert b.recu({"text": "tampon"}) is True and len(b.appels) == 1                # plus rien en attente : aide, pas de depense
    assert "envoie-moi un fichier" in b.messages[-1]


def test_legende_tampon_ou_verifier(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    assert b.recu({"document": b.fichier("a.pdf"), "caption": "tampon Contrat"}) is True
    assert b.appels[-1][:3] == ("tamponner", "reel", "ELI7") and b.appels[-1][4] == "Contrat"
    b.reponse = (1, "AUCUN_TAMPON_CONNU pour ce fichier sur le reseau reel.\nEmpreinte : abc\nS'il a ete tamponne ailleurs, ajouter...")
    assert b.recu({"document": b.fichier("b.pdf", b"autre"), "caption": "Vérifier"}) is True
    assert b.appels[-1][0] == "verifier" and len(b.appels[-1]) == 3
    assert "commande" not in b.messages[-1] and "Reponds tampon" in b.messages[-1]
    b.reponse = (0, "TAMPON_POSE")
    assert b.recu({"text": "tampon"}) is True and b.appels[-1][0] == "tamponner"    # le fichier verifie attendait encore
    assert b.appels[-1][3].endswith("b.pdf")


def test_fichier_deja_au_registre_est_verifie_sans_depense(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    empreinte = hashlib.sha256(b"mon oeuvre").hexdigest()
    (b.dossier / "tampons.jsonl").write_text(json.dumps({"reseau": "reel", "empreinte": empreinte, "date": 1}) + "\n")
    assert b.recu({"document": b.fichier("dessin.png")}) is True
    assert [a[0] for a in b.appels] == ["verifier"]


def test_refus_sans_depense(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    for media in ("photo", "video", "voice"):
        assert b.recu({media: [{"file_id": "x"}], "caption": "tampon"}) is True and "en tant que fichier" in b.messages[-1]
        assert b.recu({media: [{"file_id": "x"}]}) is False                          # sans le mot : le chat fait comme avant
        assert b.recu({media: [{"file_id": "x"}], "caption": "regarde ce graphique"}) is False
    for texte in ("status", "pnl", "vérifie les services", "", "combien de tampons ?"):
        assert b.recu({"text": texte}) is False
    assert b.recu("pas un message") is False
    gros = b.fichier("gros.bin")
    gros["file_size"] = 21 * 1024 * 1024
    assert b.recu({"document": gros, "caption": "tampon"}) is True and "trop gros" in b.messages[-1]
    assert b.recu({"document": b.fichier("vide.bin", b""), "caption": "tampon"}) is True and "vide" in b.messages[-1]
    assert b.recu({"document": {"file_id": "/n/existe/pas", "file_name": "x", "file_size": 3}, "caption": "tampon"}) is True
    assert "telechargement impossible" in b.messages[-1]
    assert b.appels == [] and not list((b.dossier / "recus").glob("*.tmp"))


def test_limite_par_jour_et_jeton_absent(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    maintenant = time.time()
    lignes = [{"reseau": "reel", "empreinte": "x%d" % i, "date": maintenant - 100} for i in range(9)]
    lignes += [{"reseau": "reel", "empreinte": "vieux", "date": maintenant - 90000}, {"reseau": "essai", "empreinte": "e", "date": maintenant}]
    (b.dossier / "tampons.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lignes))
    assert b.tg.tampons_du_jour() == 9
    assert b.recu({"document": b.fichier("a.txt"), "caption": "tampon"}) is True and len(b.appels) == 1     # le 10e passe
    with open(b.dossier / "tampons.jsonl", "a") as f:
        f.write(json.dumps({"reseau": "reel", "empreinte": "dixieme", "date": None}) + "\n")
    assert b.recu({"document": b.fichier("b.txt", b"b")}) is True
    assert b.recu({"text": "tampon"}) is True and "Limite atteinte" in b.messages[-1] and len(b.appels) == 1
    assert b.tg.lire_attente() is not None                                          # le fichier refuse attend toujours
    monkeypatch.setenv("TAMPON_MAX_JOUR", "0")
    assert b.recu({"text": "tampon"}) is True and len(b.appels) == 1
    sans = Banc(tmp_path / "autre", monkeypatch, jeton=False) if (tmp_path / "autre").mkdir() is None else None
    assert sans.recu({"document": sans.fichier("c.txt"), "caption": "tampon"}) is True
    assert "Aucun jeton" in sans.messages[-1] and sans.appels == []


def test_attente_perimee_delai_reseau_et_liste(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    assert b.recu({"document": b.fichier("a.txt")}) is True
    attente = json.loads((b.dossier / "tampon_attente.json").read_text())
    attente["quand"] -= 3601
    (b.dossier / "tampon_attente.json").write_text(json.dumps(attente))
    assert b.recu({"text": "tampon"}) is True and b.appels == [] and "envoie-moi un fichier" in b.messages[-1]
    b.reponse = (None, "")
    assert b.recu({"document": b.fichier("a.txt"), "caption": "tampon"}) is True
    assert "Attends deux minutes" in b.messages[-1] and "rien n'est paye deux fois" in b.messages[-1]
    b.reponse = (0, "1 tampon(s).")
    assert b.recu({"text": "Tampons"}) is True and b.appels[-1] == ("tampons",) and b.messages[-1] == "1 tampon(s)."


def test_le_script_est_lance_sans_envoi_double_et_le_jeton_du_bot_ne_fuit_pas(tmp_path, monkeypatch):
    tg = _module("tampon_telegram")
    vus = {}

    def faux_run(cmd, **k):
        vus.update(cmd=cmd, env=k.get("env"))
        return type("R", (), {"returncode": 0, "stdout": "ok\n", "stderr": ""})()
    monkeypatch.setattr(tg.subprocess, "run", faux_run)
    assert tg._script("tamponner", "reel", "ELI7", "/x/a b.png", "Titre; rm -rf /") == (0, "ok")
    assert vus["cmd"][:2] == ["bash", tg.SCRIPT] and vus["cmd"][-1] == "Titre; rm -rf /"     # une liste, jamais un shell
    assert vus["env"]["TAMPON_TELEGRAM"] == "non"

    def faux_ouvrir(url, timeout=0):
        raise OSError("echec sur " + url)
    monkeypatch.setattr(tg.urllib.request, "urlopen", faux_ouvrir)
    try:
        tg.telecharger_telegram("JETON_SECRET_DU_BOT", "abc", str(tmp_path / "x"))
        assert False
    except RuntimeError as ex:
        assert "SECRET" not in str(ex) and "telechargement impossible" in str(ex)
    script = open(os.path.join(RACINE, "crypto_perso", "creer_jeton.sh"), encoding="utf-8").read()
    assert '[ "${TAMPON_TELEGRAM:-oui}" = "non" ] && ENVOI=""' in script
    source = open(os.path.join(RACINE, "crypto_perso", "tampon_telegram.py"), encoding="utf-8").read()
    for interdit in ("portefeuille.json", "keypair", "shell=True", "import requests", "print("):
        assert interdit not in source


def test_le_chat_appelle_le_tampon_avant_le_reste():
    source = open(os.path.join(RACINE, "chat_naturel.py"), encoding="utf-8").read()
    appel = source.index("_tampon_telegram.traiter(msg, _telegram_send, TELEGRAM_TOKEN)")
    assert source.index("if chat_id != TELEGRAM_CHAT:") < appel < source.index('if "location" in msg:') < source.index('if "photo" in msg:')
    import sys
    sys.path.insert(0, RACINE)
    import chat_naturel as cn
    assert cn._tampon_telegram is not None and callable(cn._tampon_telegram.traiter)


# ---------------------------------------------------------------- tampon.py : le reseau fait foi, jamais deux depenses

def _args(t, tmp_path, fichier):
    return ["tamponner", "--donnees", str(tmp_path / "d"), "--reseau", "reel", "--url", "http://x", "--config", "c.yml",
            "--adresse", "MOI", "--jeton", "JETON", "--symbole", "ELI7", "--source", str(fichier)]


def _faux_reseau(t, historique):
    def faux_appel(url, methode, parametres, delai=20, transport=None):
        if methode == "getTokenAccountsByOwner":
            return {"value": [{"pubkey": "COMPTE", "account": {"data": {"parsed": {"info": {"tokenAmount": {"uiAmountString": "5"}}}}}}]}
        if methode == "getBalance":
            return {"value": 46000000}
        if methode == "getSignaturesForAddress":
            assert parametres[0] == "COMPTE" and parametres[1]["commitment"] == "confirmed"
            return historique()
        return None
    return faux_appel


def test_retrouver_sur_reseau_lit_les_memos():
    t = _module("tampon")
    texte = t.texte_du_tampon("ELI7", "a" * 64)
    historique = [{"signature": "S3", "blockTime": 300, "err": None, "memo": "[85] " + texte},
                  {"signature": "S2", "blockTime": 200, "err": {"x": 1}, "memo": "[85] " + texte},
                  {"signature": "S1", "blockTime": 100, "err": None, "memo": "[5] salut; [85] " + texte},
                  {"signature": "S0", "blockTime": 50, "err": None, "memo": None},
                  {"signature": "Sx", "blockTime": 40, "err": None, "memo": "[86] " + texte + "0"}]
    transport = lambda url, corps: {"result": historique}
    assert t.retrouver_sur_reseau("u", "COMPTE", texte, transport=transport) == {"signature": "S1", "date": 100}   # le plus ancien valide
    assert t.retrouver_sur_reseau("u", "COMPTE", t.texte_du_tampon("ELI7", "b" * 64), transport=transport) is None
    assert t.retrouver_sur_reseau("u", "COMPTE", texte, transport=lambda url, corps: {"result": []}) is None


def test_registre_perdu_le_tampon_du_reseau_evite_une_seconde_depense(tmp_path, monkeypatch, capsys):
    t = _module("tampon")
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    texte = t.texte_du_tampon("ELI7", t.empreinte_fichier(str(f))[0])
    monkeypatch.setattr(t, "appel", _faux_reseau(t, lambda: [{"signature": "5" * 88, "blockTime": 1796276220, "err": None, "memo": "[85] " + texte}]))
    monkeypatch.setattr(t, "depenser", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ne doit pas depenser")))
    assert t.main(_args(t, tmp_path, f)) == 0
    sortie = capsys.readouterr().out
    assert "DEJA_TAMPONNE : tampon retrouve sur le reseau" in sortie and "2026-12-03 05:37:00 UTC" in sortie
    registre = [json.loads(x) for x in (tmp_path / "d" / "tampons.jsonl").read_text().splitlines()]
    assert len(registre) == 1 and registre[0]["signature"] == "5" * 88 and registre[0]["date"] == 1796276220


def test_reponse_perdue_apres_la_depense(tmp_path, monkeypatch, capsys):
    t = _module("tampon")
    t.PAUSE_APRES_ECHEC = 0
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    texte = t.texte_du_tampon("ELI7", t.empreinte_fichier(str(f))[0])
    etat = {"parti": False, "depenses": 0}

    def depenser(config, compte, inscrit):
        etat["depenses"] += 1
        etat["parti"] = True                                   # le jeton part, mais la reponse ne revient pas
        raise t.Arret("le reseau n'a pas repondu a temps")
    monkeypatch.setattr(t, "depenser", depenser)
    monkeypatch.setattr(t, "appel", _faux_reseau(t, lambda: [{"signature": "6" * 88, "blockTime": 7, "err": None, "memo": "[85] " + texte}] if etat["parti"] else []))
    assert t.main(_args(t, tmp_path, f)) == 0
    assert "TAMPON_POSE" in capsys.readouterr().out and etat["depenses"] == 1
    assert t.main(_args(t, tmp_path, f)) == 0 and etat["depenses"] == 1 and "DEJA_TAMPONNE" in capsys.readouterr().out

    g = tmp_path / "b.bin"                                      # cette fois rien n'est parti : arret, registre intact
    g.write_bytes(b"xyz")
    monkeypatch.setattr(t, "depenser", lambda *a: (_ for _ in ()).throw(t.Arret("tampon refuse par le reseau : x")))
    assert t.main(_args(t, tmp_path, g)) == 1
    sortie = capsys.readouterr().out
    assert "ARRET" in sortie and "a priori rien n'a ete depense" in sortie
    assert len((tmp_path / "d" / "tampons.jsonl").read_text().splitlines()) == 1

    def trop_long(cmd):
        raise t.subprocess.TimeoutExpired(cmd, 120)
    try:
        neuf = _module("tampon")                                # le vrai depenser, pas celui remplace plus haut
        neuf.depenser("c", "COMPTE", "texte", trop_long)
        assert False
    except neuf.Arret as ex:
        assert "pas repondu" in str(ex)


def test_telechargement_telegram_en_deux_appels(tmp_path, monkeypatch):
    tg = _module("tampon_telegram")
    vus = []

    class Reponse:
        def __init__(self, morceaux): self.morceaux = list(morceaux)
        def read(self, n=-1): return self.morceaux.pop(0) if self.morceaux else b""
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def faux_ouvrir(url, timeout=0):
        vus.append(url)
        if "/getFile?" in url:
            return Reponse([json.dumps({"ok": True, "result": {"file_path": "documents/mon fichier.png"}}).encode()])
        return Reponse([b"abc", b"def"])
    monkeypatch.setattr(tg.urllib.request, "urlopen", faux_ouvrir)
    destination = tmp_path / "recu.tmp"
    assert tg.telecharger_telegram("JETON", "ID 1", str(destination)) == (hashlib.sha256(b"abcdef").hexdigest(), 6)
    assert destination.read_bytes() == b"abcdef"
    assert vus == ["https://api.telegram.org/botJETON/getFile?file_id=ID+1",
                   "https://api.telegram.org/file/botJETON/documents/mon%20fichier.png"]
    try:
        tg.telecharger_telegram("JETON", "ID", str(destination), maximum=4)          # plus gros qu'annonce : refuse et efface
        assert False
    except RuntimeError:
        assert not destination.exists()
