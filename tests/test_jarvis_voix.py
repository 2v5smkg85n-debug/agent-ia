"""Tests hors ligne du 29/12/2026 : la voix de Jarvis (jarvis_voix.py) et son installateur.
Aucun appel reseau, aucune fabrication de son : Piper et Telegram sont remplaces par des fonctions."""
import json
import os
import sys
import time

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import installer_jarvis_lecteur as IL  # noqa: E402
import installer_jarvis_voix as INST  # noqa: E402
import jarvis_lecteur as JL  # noqa: E402
import jarvis_metiers as JM  # noqa: E402
import jarvis_voix as JV  # noqa: E402
import jarvis_voix_moteur as MO  # noqa: E402

VRAI_POSER_POCKET = INST.poser_pocket
JETON = "1234567890:AAH9xyzABCDEFGHIJKLMNOPQRSTUVWX_1234"

MATIN = """Bonjour. Relevé du bot du 29/12 à 08:00 (heure de Paris). Les chiffres sont calculés par un programme à partir des fichiers du bot ; seules les lignes signées Jarvis sont des commentaires.

À FAIRE : la fiche du chat est coupée, lance python3 installer_jarvis_metiers.py

ÉTAT
Capital de départ : 1000 EUR. Liquidités : 820.50 EUR. Engagé dans les positions (au prix d'entrée) : 175.00 EUR.
Positions ouvertes : 2.
- SOL : entrée 180.2, stratégie hausse_hebdo
- LINK : entrée 14.1, stratégie hausse_hebdo
- AVAX : entrée 30.5, stratégie creux

24 DERNIÈRES HEURES
Trades fermés sur 24 h : 2, dont 1 gagnant. Résultat : +1.29 EUR.
- XRP : +2.31 EUR (TAKE-PROFIT)
- AVAX : -1.02 EUR (STOP-LOSS (-2.1%))

POURQUOI IL N'ACHÈTE PAS (refus sur 24 h)
Refus sur 24 h : 41 candidats refusés.
- 20 fois : tendance multitemporelle contraire
- 12 fois : volume insuffisant
- 9 fois : garde de baisse

KRAKEN
Page d'état de Kraken : aucun incident en cours.

LE MOT DE JARVIS (commentaire, à vérifier)
Le bot est resté prudent. Rien d'anormal ne ressort du journal."""

CANAL = '''import threading


class Canal:
    envoyes = []

    def _publish_sent(self, channel, content, conversation_id):
        self.envoyes.append((channel, content))

    def send(self, channel, content, *, conversation_id=""):
        try:
            chat_id = channel or conversation_id
            if not content:
                return False
            self._publish_sent(channel, content, conversation_id)
            return True
        except Exception:
            return False
'''


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    bot = tmp_path / "bot"
    bot.mkdir()
    maison = tmp_path / "home"
    (maison / ".openjarvis").mkdir(parents=True)
    for nom in ("NOTES", "REGLAGE", "CARNET", "ENV"):
        monkeypatch.setattr(JL, nom, str(bot / os.path.basename(getattr(JL, nom))))
    monkeypatch.setattr(JM, "DOSSIER", str(bot))
    monkeypatch.setattr(JM, "ETAT", str(bot / "jarvis_metiers.json"))
    monkeypatch.setattr(JV, "ETAT", str(bot / "jarvis_voix.json"))
    monkeypatch.setenv("HOME", str(maison))
    monkeypatch.setattr(JV, "DERNIER_MOTEUR", [""])
    for cle in ("JARVIS_VOIX", "JARVIS_VOIX_CHAT", "JARVIS_VOIX_MATIN", "JARVIS_TELEGRAM_API", "JARVIS_METIERS", "JARVIS_LECTEUR",
                "JARVIS_MATIN", "JARVIS_MATIN_HEURE", "VOIX", "MOTEUR", "JARVIS_VOIX_PORT", "JARVIS_VOIX_REPOS_S", "JARVIS_VOIX_MEMOIRE_MIN_MO",
                "JARVIS_VOIX_FILS"):
        monkeypatch.delenv(cle, raising=False)
    return bot


def _brancher(tmp_path, chats=("111",), telegram=True):
    oj = tmp_path / "home" / ".openjarvis"
    (oj / "service.env").write_text("TELEGRAM_BOT_TOKEN=%s\n" % JETON, encoding="utf-8")
    (oj / "reglage.json").write_text(json.dumps({"telegram": telegram, "chats": list(chats)}), encoding="utf-8")


def _poser(**plus):
    JV._sauver(dict({"pose": True, "coupe": False}, **plus))


def _faux_ogg(tmp_path):
    def fabrique(texte):
        d = tmp_path / ("jarvis_voix_%d" % len(os.listdir(str(tmp_path))))
        d.mkdir()
        (d / "voix.ogg").write_bytes(b"OggS" + texte.encode("utf-8"))
        return str(d / "voix.ogg")
    return fabrique


class Poste:
    def __init__(self, ok=True):
        self.appels, self.ok = [], ok

    def __call__(self, url, corps, type_contenu):
        self.appels.append((url, corps, type_contenu))
        return {"ok": self.ok}


# ------------------------------------------------------------------ du texte ecrit au texte a dire
@pytest.mark.parametrize("ecrit, dit", [
    ("**Bonjour** ! Le bot a `2` positions : _Solana_ et Chainlink.", "Bonjour! Le bot a 2 positions: Solana et Chainlink."),
    ("Capital : 1000 EUR. Liquidités : 820.50 EUR. Engagé : 175.00 EUR.", "Capital: 1000 euros. Liquidités: 820 euros 50. Engagé: 175 euros."),
    ("Le prix est de 1 000 € et 0.50 $, soit 1 EUR.", "Le prix est de 1000 euros et 0 dollar 50, soit 1 euro."),
    ("XRP : +2.31 EUR (TAKE-PROFIT)", "XRP: plus 2 euros 31 (TAKE-PROFIT)."),
    ("AVAX : -1.02 EUR (STOP-LOSS (-2.1%))", "AVAX: moins 1 euro 02 (STOP-LOSS (moins 2 virgule 1 pour cent))."),
    ("Relevé du 29/12 à 04:23, puis à 8 h, depuis 11 h 21, sur 24 h.", "Relevé du 29 décembre à 4 heures 23, puis à 8 heures, depuis 11 heures 21, sur 24 heures."),
    ("Le 1/1 à 01:00.", "Le 1er janvier à 1 heure."),
    ("Dernier passage : il y a 3 min.", "Dernier passage: il y a 3 minutes."),
    ("Hausse de 3,5 % sur hausse_hebdo — c'est « bien »", "Hausse de 3 virgule 5 pour cent sur hausse hebdo, c'est bien."),
    ("1. Premier point\n2. Deuxième point\n- une puce", "Premier point. Deuxième point. une puce."),
    ("# Titre\nVoir [la doc](https://a.b/c) et https://example.com/x?y=1 ici.", "Titre. Voir la doc et ici."),
    ("```python\nprint(1)\n```\nVoilà le code.", "Voilà le code."),
    ("<think>je réfléchis en secret</think>Voici la réponse.", "Voici la réponse."),
    ("Ratio 13/45 inchangé.", "Ratio 13 45 inchangé."),
])
def test_parler(ecrit, dit):
    assert JV.parler(ecrit) == dit


@pytest.mark.parametrize("ecrit", ["", None, "🙂👍", "```\nprint(1)\n```", "https://example.com", "1234", "- \n- "])
def test_parler_rien_a_dire(ecrit):
    assert JV.parler(ecrit) == ""


def test_parler_ne_dit_jamais_un_jeton():
    dit = JV.parler("Le jeton est bot%s et la cle sk-abcdefghijklmnopqrstuvwxyz0123456789 voila." % JETON)
    assert "AAH9" not in dit and "1234567890" not in dit and "abcdefghijklmnop" not in dit
    assert dit.startswith("Le jeton est") and dit.endswith("voila.")


def test_parler_coupe_en_fin_de_phrase():
    long = "Voici une phrase assez longue pour remplir la réponse. " * 60
    dit = JV.parler(long, 300)
    assert dit.endswith("réponse." + JV.SUITE) and len(dit) <= 300 + len(JV.SUITE)
    sans_point = JV.parler("mot " * 500, 200)
    assert sans_point.endswith("mot." + JV.SUITE) and len(sans_point) <= 200 + len(JV.SUITE) + 1
    assert JV.SUITE not in JV.parler("Court.", 300)


def test_resume_parle():
    dit = JV.resume_parle(MATIN)
    assert dit.startswith("Bonjour. Relevé du bot du 29 décembre à 8 heures (heure de Paris). Attention, une action est à faire")
    assert "calculés par un programme" not in dit and "installer_jarvis" not in dit and "python3" not in dit
    assert "ÉTAT" not in dit and "POURQUOI" not in dit and "KRAKEN" not in dit and "DERNIÈRES" not in dit      # titres de rubrique non lus
    assert "Liquidités: 820 euros 50" in dit and "Positions ouvertes: 2." in dit
    assert "SOL" in dit and "LINK" in dit and "AVAX: entrée" not in dit                 # deux lignes par rubrique, pas la troisieme
    assert "20 fois" in dit and "12 fois" in dit and "9 fois" not in dit
    assert "Résultat: plus 1 euro 29." in dit and "moins 1 euro 02" in dit
    assert dit.endswith("Le mot de Jarvis. Le bot est resté prudent. Rien d'anormal ne ressort du journal.")
    assert len(dit) <= JV.MAX_MATIN + len(JV.SUITE)


def test_resume_parle_essai_et_vide():
    dit = JV.resume_parle("ESSAI DE POSE — c'est ici que le résumé arrivera chaque matin.\n\n" + MATIN)
    assert dit.startswith("Ceci est un essai. Bonjour. Relevé du bot") and "calculés par un programme" not in dit
    assert JV.resume_parle("") == "" and JV.resume_parle(None) == ""


# ------------------------------------------------------------------ envoi
def test_corps_multipart():
    corps, type_contenu = JV.corps_multipart({"chat_id": "111"}, "jarvis.ogg", b"OggS\x00\x01")
    borne = type_contenu.split("boundary=")[1]
    assert type_contenu.startswith("multipart/form-data; boundary=") and corps.endswith(("\r\n--%s--\r\n" % borne).encode())
    assert b'name="chat_id"\r\n\r\n111\r\n' in corps and b'name="voice"; filename="jarvis.ogg"\r\nContent-Type: audio/ogg\r\n\r\nOggS\x00\x01\r\n' in corps
    assert corps.count(("--" + borne).encode()) == 3


def test_envoyer_vocal_seulement_aux_conversations_autorisees(dossier, tmp_path, monkeypatch):
    _brancher(tmp_path, chats=("111", "222"))
    monkeypatch.setenv("JARVIS_TELEGRAM_API", "http://faux/")
    ogg = tmp_path / "v.ogg"
    ogg.write_bytes(b"OggSabc")
    p = Poste()
    assert JV.envoyer_vocal(str(ogg), None, p) is True and len(p.appels) == 2
    assert p.appels[0][0] == "http://faux/bot" + JETON + "/sendVoice" and b"OggSabc" in p.appels[0][1]
    p = Poste()
    assert JV.envoyer_vocal(str(ogg), ["222", "999"], p) is True and len(p.appels) == 1 and b"\r\n222\r\n" in p.appels[0][1]
    p = Poste()
    assert JV.envoyer_vocal(str(ogg), ["999"], p) is False and p.appels == []
    assert JV.envoyer_vocal(str(ogg), None, Poste(ok=False)) is False
    assert JV.envoyer_vocal(str(tmp_path / "absent.ogg"), None, Poste()) is False

    def casse(*a):
        raise OSError("panne bot" + JETON)
    assert JV.envoyer_vocal(str(ogg), None, casse) is False


def test_envoyer_vocal_sans_telegram(dossier, tmp_path):
    ogg = tmp_path / "v.ogg"
    ogg.write_bytes(b"OggSabc")
    p = Poste()
    assert JV.envoyer_vocal(str(ogg), None, p) is False and p.appels == []
    _brancher(tmp_path, telegram=False)
    assert JV.envoyer_vocal(str(ogg), ["111"], p) is False and p.appels == []


def test_dire(dossier, tmp_path):
    _brancher(tmp_path)
    p = Poste()
    assert JV.dire("", None, p, _faux_ogg(tmp_path)) == "rien a dire"
    assert JV.dire("Bonjour.", ["999"], p, _faux_ogg(tmp_path)) == "refuse" and p.appels == []
    assert JV.dire("Bonjour.", None, p, lambda t: None) == "fabrication ratee"
    assert JV.dire("Bonjour.", None, Poste(ok=False), _faux_ogg(tmp_path)) == "envoi rate"
    assert JV.dire("Bonjour.", None, p, _faux_ogg(tmp_path)) == "envoye" and len(p.appels) == 1 and b"OggSBonjour." in p.appels[0][1]
    assert [n for n in os.listdir(str(tmp_path)) if n.startswith("jarvis_voix_")] == []          # les fichiers fabriques sont effaces

    def casse(texte):
        raise RuntimeError("piper en panne")
    assert JV.dire("Bonjour.", None, p, casse) == "erreur"


def test_dire_occupe_quand_une_autre_fabrication_tient_le_verrou(dossier, tmp_path):
    import fcntl
    _brancher(tmp_path)
    os.makedirs(JV.maison(), exist_ok=True)
    with open(os.path.join(JV.maison(), "verrou"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        p = Poste()
        assert JV.dire("Bonjour.", None, p, _faux_ogg(tmp_path), attente=0) == "occupe" and p.appels == []
    assert JV.dire("Bonjour.", None, Poste(), _faux_ogg(tmp_path), attente=0) == "envoye"


def test_repondre_et_interrupteurs(dossier, tmp_path, monkeypatch):
    _brancher(tmp_path)
    p = Poste()
    kw = dict(poster=p, fabrique=_faux_ogg(tmp_path))
    assert JV.repondre("111", "Bonjour.", **kw) == "coupe" and p.appels == []          # pas posee
    _poser()
    assert JV.repondre("111", "Le bot a **2** positions.", **kw) == "envoye"
    assert b"OggSLe bot a 2 positions." in p.appels[-1][1]
    assert JV.repondre("999", "Bonjour.", **kw) == "refuse"
    assert JV.repondre("111", "```\ncode\n```", **kw) == "rien a dire"
    assert len(p.appels) == 1
    d = JV.etat()
    assert d["dernier"]["quoi"] == "chat" and d["compte"] == {"envoye": 1, "refuse": 1, "rien a dire": 1} and d["pose"] is True
    for cle in ("JARVIS_VOIX", "JARVIS_VOIX_CHAT"):
        monkeypatch.setenv(cle, "0")
        assert JV.repondre("111", "Bonjour.", **kw) == "coupe"
        monkeypatch.delenv(cle)
    monkeypatch.setenv("JARVIS_VOIX_MATIN", "0")
    assert JV.repondre("111", "Bonjour.", **kw) == "envoye"
    _poser(coupe=True)
    assert JV.repondre("111", "Bonjour.", **kw) == "coupe" and len(p.appels) == 2


def test_interrupteur_dans_le_env_du_bot(dossier, tmp_path):
    _brancher(tmp_path)
    _poser()
    assert JV.actif("CHAT") and JV.actif("MATIN")
    (dossier / ".env").write_text("CLE_DU_BOT=secret\nJARVIS_VOIX_CHAT=0\n", encoding="utf-8")
    assert not JV.actif("CHAT") and JV.actif("MATIN") and JV.actif()
    (dossier / ".env").write_text("JARVIS_VOIX=0\n", encoding="utf-8")
    assert not JV.actif("MATIN") and not JV.actif()


def test_dire_matin(dossier, tmp_path, monkeypatch):
    _brancher(tmp_path, chats=("111", "222"))
    p = Poste()
    kw = dict(poster=p, fabrique=_faux_ogg(tmp_path))
    assert JV.dire_matin(MATIN, **kw) == "coupe"
    _poser()
    assert JV.dire_matin(MATIN, **kw) == "envoye" and len(p.appels) == 2 and b"OggSBonjour. Relev" in p.appels[0][1]
    assert JV.etat()["dernier"]["quoi"] == "matin"
    monkeypatch.setenv("JARVIS_VOIX_MATIN", "0")
    assert JV.dire_matin(MATIN, **kw) == "coupe" and len(p.appels) == 2


def test_fabriquer_sans_python_ni_voix(dossier, tmp_path, monkeypatch):
    assert JV.fabriquer("Bonjour.") is None and JV.fabriquer("") is None
    os.makedirs(os.path.join(JV.maison(), "venv", "bin"))
    open(JV.python_voix(), "w").close()
    open(JV.chemin_voix(), "w").close()
    commandes = []

    def lancer(commande, entree=None, delai=0):
        commandes.append(commande)
        return False
    monkeypatch.setattr(JV, "_lancer", lancer)
    monkeypatch.setattr(JV.tempfile, "mkdtemp", lambda prefix="": str(tmp_path / "jarvis_voix_x") if not os.makedirs(str(tmp_path / "jarvis_voix_x")) else None)
    assert JV.fabriquer("Bonjour.") is None and not os.path.exists(str(tmp_path / "jarvis_voix_x"))      # rien ne traine apres une panne
    assert [c[3:5] for c in commandes] == [["-m", "piper"], ["-m", "piper_tts"]] and "Bonjour." not in " ".join(commandes[0])


def test_fabriquer_avec_un_faux_piper(dossier, tmp_path, monkeypatch):
    os.makedirs(os.path.join(JV.maison(), "venv", "bin"))
    open(JV.python_voix(), "w").close()
    JV._sauver({"voix": "fr_FR-tom-medium"})
    open(JV.chemin_voix(), "w").close()
    assert JV.chemin_voix().endswith("fr_FR-tom-medium.onnx")
    monkeypatch.setattr(JV.shutil, "which", lambda nom: None)                # pas de ffmpeg : l'autre encodeur est demande

    def lancer(commande, entree=None, delai=0):
        if "encoder" in commande:
            with open(commande[-1], "wb") as f:
                f.write(b"OggS" + b"x" * 600)
            return os.path.exists(commande[-2])
        with open(commande[commande.index("-f") + 1], "wb") as f:
            f.write(b"RIFF" + (entree or b"") * 300)
        return True
    monkeypatch.setattr(JV, "_lancer", lancer)
    ogg = JV.fabriquer("Bonjour tout le monde.", str(tmp_path))
    assert ogg == str(tmp_path / "voix.ogg") and open(ogg, "rb").read(4) == b"OggS" and not os.path.exists(str(tmp_path / "voix.wav"))


def test_etat_et_commandes(dossier, tmp_path, capsys):
    assert "PAS posee" in JV.texte_etat() and "pas branche" in JV.texte_etat()
    _brancher(tmp_path)
    _poser()
    JV._noter("chat", "envoye")
    t = JV.texte_etat(time.time() + 120)
    assert "Voix de Jarvis : posee." in t and "FICHIER ABSENT" in t and "branche." in t and "chat, envoye, il y a 2 min" in t and "envoye 1" in t
    assert JETON not in t
    assert JV.main(["jarvis_voix.py", "etat"]) == 0 and JV.main(["jarvis_voix.py", "inconnu"]) == 2
    JV._sauver({})
    assert JV.main(["jarvis_voix.py", "dire", "Bonjour."]) == 1 and "voix pas posee" in capsys.readouterr().out


# ------------------------------------------------------------------ le resume du matin (jarvis_metiers)
def test_matin_le_vocal_suit_l_ecrit(dossier, tmp_path, monkeypatch):
    monkeypatch.setattr(JM, "texte_matin", lambda maintenant, poster=None, commentaires=True: MATIN)
    monkeypatch.setattr(JM, "_telegram", lambda: (JETON, ["111"]))
    maintenant = time.time()
    dits = []
    assert JM.matin(maintenant, envoyer=lambda t: True, force=True, vocal=lambda t: dits.append(t) or "envoye") == "envoye"
    assert dits == [MATIN] and JM.etat()["matin"]["vocal"] == "envoye"
    assert JM.matin(maintenant, envoyer=lambda t: False, force=True, vocal=lambda t: dits.append(t) or "envoye") == "echec"
    assert len(dits) == 1 and "vocal" not in JM.etat()["matin"]              # ecrit pas parti : pas de vocal
    monkeypatch.setattr(JM, "_vocal", lambda t: dits.append("defaut") or "envoye")
    assert JM.matin(maintenant, envoyer=lambda t: True, force=True) == "envoye" and len(dits) == 1      # envoi injecte : pas de voix par defaut
    monkeypatch.setattr(JM, "envoyer_telegram", lambda t, poster=None: True)
    assert JM.matin(maintenant, force=True) == "envoye" and dits[-1] == "defaut"

    def casse(t):
        raise RuntimeError("voix en panne")
    assert JM.matin(maintenant, envoyer=lambda t: True, force=True, vocal=casse) == "envoye" and JM.etat()["matin"]["vocal"] == "erreur"
    assert JM.essai_matin(maintenant, envoyer=lambda t: True, vocal=casse) is True
    assert JM.essai_matin(maintenant, envoyer=lambda t: True, vocal=lambda t: dits.append(t) or "envoye") is True and dits[-1].startswith("ESSAI DE POSE")
    assert JM.essai_matin(maintenant, envoyer=lambda t: False, vocal=casse) is False


def test_vocal_par_defaut_ne_leve_jamais(dossier, monkeypatch):
    assert JM._vocal(MATIN) == "coupe"                                       # voix pas posee
    monkeypatch.setattr(JV, "dire_matin", lambda t: 1 / 0)
    assert JM._vocal(MATIN) == "absente"


# ------------------------------------------------------------------ l'installateur
def test_bloc_pose_et_retire(tmp_path):
    b = INST.bloc("/usr/bin/python3", "/bot/jarvis_voix.py", "/bot")
    pose, e = INST.poser_bloc(CANAL, b)
    assert e == "pose" and pose.count(INST.DEBUT) == 1 and IL._compile(pose, "telegram.py") is None
    assert pose.index(INST.FIN) < pose.index(INST.ANCRE) and pose.index("chat_id = channel") < pose.index(INST.DEBUT)
    assert INST.poser_bloc(pose, b) == (pose, "deja")
    assert INST.retirer_bloc(pose) == (CANAL, "retire") and INST.retirer_bloc(CANAL) == (CANAL, "absent")
    autre = INST.bloc("/usr/bin/python3", "/ailleurs/jarvis_voix.py", "/ailleurs")
    rafraichi, e = INST.poser_bloc(pose, autre)
    assert e == "rafraichi" and rafraichi.count(INST.DEBUT) == 1 and "/ailleurs" in rafraichi and "/bot/" not in rafraichi
    assert "TOKEN" not in b and "token" not in b and len(b.splitlines()) == 11


@pytest.mark.parametrize("texte, attendu", [
    (CANAL.replace(INST.ANCRE, ""), "0 fois"),
    (CANAL + INST.ANCRE, "2 fois"),
    (CANAL.replace("import threading\n", ""), "forme attendue"),
    (CANAL.replace("chat_id = channel or conversation_id", "cible = channel"), "forme attendue"),
])
def test_bloc_refuse_une_version_inconnue(texte, attendu):
    sortie, e = INST.poser_bloc(texte, INST.bloc("/p", "/s", "/r"))
    assert sortie == texte and attendu in e


def test_bloc_reperes_abimes():
    pose = INST.poser_bloc(CANAL, INST.bloc("/p", "/s", "/r"))[0]
    for abime in (pose.replace(INST.FIN, ""), pose.replace(INST.DEBUT, ""), pose + INST.DEBUT + INST.FIN):
        assert INST.retirer_bloc(abime)[0] == abime and "reperes" in INST.retirer_bloc(abime)[1]
        assert INST.poser_bloc(abime, INST.bloc("/p", "/s", "/r"))[0] == abime


def test_le_bloc_lance_la_voix_sans_bloquer_l_envoi(tmp_path):
    temoin = tmp_path / "temoin.txt"
    script = tmp_path / "voix.py"
    script.write_text("import sys, time\ntime.sleep(0.5)\nopen(%r, 'w', encoding='utf-8').write(' '.join(sys.argv[1:]) + '|' + sys.stdin.buffer.read().decode('utf-8'))\n" % str(temoin),
                      encoding="utf-8")
    pose, e = INST.poser_bloc(CANAL, INST.bloc(sys.executable, str(script), str(tmp_path)))
    espace = {}
    exec(compile(pose, "telegram.py", "exec"), espace)
    canal = espace["Canal"]()
    t = time.time()
    assert canal.send("111", "Réponse écrite à 12 €") is True
    assert time.time() - t < 0.45 and canal.envoyes[-1] == ("111", "Réponse écrite à 12 €")      # l'envoi n'attend pas la voix
    fin = time.time() + 10
    while not temoin.exists() and time.time() < fin:
        time.sleep(0.05)
    time.sleep(0.1)
    assert temoin.read_text(encoding="utf-8") == "repondre 111|Réponse écrite à 12 €"
    assert canal.send("111", "") is False                                    # rien envoye : rien a dire


def test_le_bloc_ne_casse_jamais_l_envoi(tmp_path):
    pose, e = INST.poser_bloc(CANAL, INST.bloc(str(tmp_path / "python_absent"), str(tmp_path / "absent.py"), str(tmp_path / "dossier_absent")))
    espace = {}
    exec(compile(pose, "telegram.py", "exec"), espace)
    canal = espace["Canal"]()
    assert canal.send("111", "Bonjour") is True and canal.envoyes[-1] == ("111", "Bonjour")


@pytest.fixture
def pose(dossier, tmp_path, monkeypatch):
    """Un faux VPS : dossier du bot avec les modules, OpenJarvis avec son canal Telegram, tout le reste remplace."""
    for nom in ("jarvis_voix.py", "jarvis_metiers.py", "jarvis_lecteur.py", "jarvis_voix_moteur.py"):
        with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
            (dossier / nom).write_text(f.read(), encoding="utf-8")
    canal = tmp_path / "telegram.py"
    canal.write_text(CANAL, encoding="utf-8")
    monkeypatch.setattr(INST, "RACINE", str(dossier))
    monkeypatch.setattr(INST, "MODULE", str(dossier / "jarvis_voix.py"))
    monkeypatch.setattr(INST, "METIERS", str(dossier / "jarvis_metiers.py"))
    monkeypatch.setattr(INST, "MOTEUR_PY", str(dossier / "jarvis_voix_moteur.py"))
    monkeypatch.setattr(INST, "poser_pocket", lambda: (True, "chargement 4 s, phrase 2.9 s, memoire au pic 1033 Mo"))
    monkeypatch.setattr(INST, "poser_service_moteur", lambda: True)
    monkeypatch.setattr(INST, "moteur_servi", lambda: (True, JV.moteur_choisi(), "52000 octets en 3.4 s"))
    monkeypatch.setattr(INST, "_moteur", lambda *a, **k: 0)
    monkeypatch.setattr(INST, "DOSSIER_SAUVEGARDE", str(dossier / "sauvegardes" / "jarvis_voix"))
    monkeypatch.setattr(IL, "MODULE", str(dossier / "jarvis_lecteur.py"))
    monkeypatch.setattr(INST, "SANS_SYSTEMD", True)
    monkeypatch.setattr(INST, "fichier_telegram", lambda: str(canal))
    monkeypatch.setattr(INST, "_metiers_poses", lambda: True)
    monkeypatch.setattr(INST, "poser_python", lambda voix: True)
    monkeypatch.setattr(INST, "essai_fabrication", lambda: (True, "45000 octets en 1.2 s"))
    monkeypatch.setattr(INST, "envoyer_essai", lambda: True)
    monkeypatch.setattr(INST, "_module", lambda *a, **k: 0)
    monkeypatch.setattr(INST, "_noter", lambda **champs: JV._sauver(dict(JV.etat(), **champs)) or True)
    relances = []
    monkeypatch.setattr(INST, "_relancer_jarvis", lambda: relances.append(1) or "ok")
    return {"canal": canal, "relances": relances, "bot": dossier}


def test_installer_pose_puis_annule(pose, capsys):
    assert INST.installer() == 0
    sortie = capsys.readouterr().out
    assert "JARVIS_VOIX_POSE : en place." in sortie and "bloc pose" in sortie
    texte = pose["canal"].read_text(encoding="utf-8")
    assert INST.retirer_bloc(texte) == (CANAL, "retire") and str(pose["bot"] / "jarvis_voix.py") in texte and sys.executable in texte
    assert JV.etat()["pose"] is True and JV.etat()["coupe"] is False and JV.etat()["voix"] == "fr_FR-siwis-medium"
    assert JV.etat()["moteur"] == "pocket" and JV.etat()["service"] is True and "JARVIS_VOIX_MOTEUR : Estelle, Piper en secours." in sortie
    assert "Vocal fabrique par Estelle" in sortie and "ESTELLE NON RETENUE" not in sortie
    assert len(pose["relances"]) == 1
    sauvegardes = os.listdir(str(pose["bot"] / "sauvegardes" / "jarvis_voix"))
    assert len(sauvegardes) == 1
    assert (pose["bot"] / "sauvegardes" / "jarvis_voix" / sauvegardes[0] / "telegram.py").read_text(encoding="utf-8") == CANAL
    assert INST.installer() == 0 and "bloc deja pose" in capsys.readouterr().out and len(pose["relances"]) == 1      # deuxieme pose : rien refait
    assert INST.etat() == 0 and "JARVIS_VOIX_ETAT : pose." in capsys.readouterr().out
    assert INST.annuler() == 0
    assert "JARVIS_VOIX_RETRAIT : fait." in capsys.readouterr().out
    assert pose["canal"].read_text(encoding="utf-8") == CANAL and JV.etat()["coupe"] is True and len(pose["relances"]) == 2
    assert JV.etat()["service"] is False and JV.etat()["moteur"] == "pocket"                                        # le choix de la voix survit au retrait
    assert INST.annuler() == 0 and "aucun bloc a retirer" in capsys.readouterr().out and len(pose["relances"]) == 2
    assert INST.installer() == 0 and JV.etat()["coupe"] is False                                                    # nouvelle pose apres retrait
    assert INST.retirer_bloc(pose["canal"].read_text(encoding="utf-8"))[1] == "retire"


def test_installer_retour_arriere_si_jarvis_ne_repond_plus(pose, monkeypatch, capsys):
    monkeypatch.setattr(INST, "_relancer_jarvis", lambda: pose["relances"].append(1) or ("panne" if len(pose["relances"]) == 1 else "ok"))
    assert INST.installer() == 0
    sortie = capsys.readouterr().out
    assert "RETOUR ARRIERE" in sortie and "pour le resume du matin seulement" in sortie
    assert pose["canal"].read_text(encoding="utf-8") == CANAL and len(pose["relances"]) == 2 and JV.etat()["pose"] is True


@pytest.mark.parametrize("cas, message", [
    ("voix", "nom de voix inattendu"), ("module", "introuvable"), ("metiers", "pas la version qui sait parler"), ("openjarvis", "OpenJarvis n'est pas pose"),
    ("canal", "Ce n'est pas une version connue"), ("python", "Rien n'a ete change dans OpenJarvis"), ("fabrication", "la fabrication d'un vocal a rate"),
    ("place", "Go de libre"),
])
def test_installer_s_arrete_sans_rien_changer(pose, monkeypatch, capsys, cas, message):
    import installer_openjarvis as IO
    if cas == "voix":
        monkeypatch.setenv("VOIX", "../../etc/passwd")
    elif cas == "module":
        os.remove(str(pose["bot"] / "jarvis_voix.py"))
    elif cas == "metiers":
        (pose["bot"] / "jarvis_metiers.py").write_text("x = 1\n", encoding="utf-8")
    elif cas == "openjarvis":
        monkeypatch.setattr(INST, "fichier_telegram", lambda: None)
    elif cas == "canal":
        pose["canal"].write_text(CANAL.replace(INST.ANCRE, ""), encoding="utf-8")
    elif cas == "python":
        monkeypatch.setattr(INST, "poser_python", lambda voix: False)
    elif cas == "fabrication":
        monkeypatch.setattr(INST, "essai_fabrication", lambda: (False, "aucun fichier fabrique"))
    elif cas == "place":
        monkeypatch.setattr(IO, "_go_libres", lambda d: 0.3)
    avant = pose["canal"].read_text(encoding="utf-8")
    assert INST.installer() == 1
    assert message in capsys.readouterr().out
    assert pose["canal"].read_text(encoding="utf-8") == avant and pose["relances"] == [] and not JV.etat().get("pose")
    assert not os.path.exists(str(pose["bot"] / "sauvegardes"))


def test_installer_change_de_voix(pose, monkeypatch):
    monkeypatch.setenv("VOIX", "fr_FR-tom-medium")
    voix = []
    monkeypatch.setattr(INST, "poser_python", lambda v: voix.append(v) or True)
    assert INST.installer() == 0 and voix == ["fr_FR-tom-medium"] and JV.nom_voix() == "fr_FR-tom-medium"


def test_aucun_secret_dans_les_fichiers_de_la_voix():
    for nom in ("jarvis_voix.py", "installer_jarvis_voix.py", "jarvis_voix_moteur.py"):
        with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
            texte = f.read()
        import re
        assert not re.search(r"\d{5,}:[\w-]{25,}|\b(sk|gsk|nvapi|pplx|xai)[-_][\w\-]{12,}", texte), nom + " contient quelque chose qui ressemble a un secret"
        assert "print(jeton" not in texte and "journal_erreurs.json" not in texte


# ================================================================== la voix Estelle (Pocket TTS) et le service de fabrication
@pytest.mark.parametrize("n, lettres", [
    (0, "zéro"), (1, "un"), (16, "seize"), (17, "dix-sept"), (21, "vingt et un"), (70, "soixante-dix"), (71, "soixante et onze"),
    (80, "quatre-vingts"), (81, "quatre-vingt-un"), (91, "quatre-vingt-onze"), (99, "quatre-vingt-dix-neuf"), (100, "cent"),
    (101, "cent un"), (200, "deux cents"), (201, "deux cent un"), (1000, "mille"), (1071, "mille soixante et onze"),
    (2026, "deux mille vingt-six"), (80000, "quatre-vingt mille"), (200000, "deux cent mille"), (1000000, "un million"),
    (2500000, "deux millions cinq cent mille"), (-3, "moins trois"),
])
def test_nombre_en_lettres(n, lettres):
    assert JV.nombre_en_lettres(n) == lettres


def test_nombre_en_lettres_feminin_et_trop_long():
    assert JV.nombre_en_lettres(1, True) == "une" and JV.nombre_en_lettres(21, True) == "vingt et une" and JV.nombre_en_lettres(71, True) == "soixante et onze"
    assert JV.nombre_en_lettres(10 ** 12 + 5) == "un zéro zéro zéro zéro zéro zéro zéro zéro zéro zéro zéro cinq"


@pytest.mark.parametrize("ecrit, dit", [
    ("Le bot a 2 positions et 820 euros 50.", "Le bot a deux positions et huit cent vingt euros cinquante."),
    ("Il est 1 heure, 21 minutes, 1 position, 1 euro.", "Il est une heure, vingt et une minutes, une position, un euro."),
    ("AVAX: moins 1 euro 02 (moins 2 virgule 1 pour cent).", "AVAX: moins un euro zéro deux (moins deux virgule un pour cent)."),
    ("Le 1er janvier, la 2e place, le 9ème agent, le 5e.", "Le premier janvier, la deuxième place, le neuvième agent, le cinquième."),
    ("L'agent 1071 a vu 41 refus.", "L'agent mille soixante et onze a vu quarante et un refus."),
    ("Aucun chiffre ici.", "Aucun chiffre ici."),
    ("", ""),
])
def test_chiffres_en_lettres(ecrit, dit):
    assert JV.chiffres_en_lettres(ecrit) == dit
    assert not any(c.isdigit() for c in JV.chiffres_en_lettres(ecrit))


def test_pour_moteur():
    assert JV.pour_moteur("Le bot a 2 bots. Robot, bottes, sabot.", "piper") == "Le botte a 2 bottes. Robot, bottes, sabot."     # Piper dit « bot » comme « beau »
    assert JV.pour_moteur("Le bot a 2 positions.", "pocket") == "Le bot a deux positions."                                         # Estelle : mots intacts, nombres en lettres
    assert not any(c.isdigit() for c in JV.pour_moteur(JV.resume_parle(MATIN), "pocket"))


class _Reponse:
    def __init__(self, corps, moteur="pocket"):
        self.corps, self.headers = corps, {"X-Moteur": moteur}

    def read(self):
        return self.corps

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_demander_au_service(dossier):
    vues = []

    def ouvrir(req, timeout=0):
        vues.append((req.full_url, json.loads(req.data.decode("utf-8")), timeout))
        return _Reponse(b"OggS" + b"x" * 900, "pocket")
    assert JV.demander_au_service("Bonjour.", ouvrir=ouvrir) == (b"OggS" + b"x" * 900, "pocket")
    assert vues == [("http://127.0.0.1:8019/dire", {"texte": "Bonjour."}, JV.DELAI_MOTEUR_S)]
    assert JV.demander_au_service("Bonjour.", ouvrir=lambda req, timeout=0: _Reponse(b"<html>")) == (None, "reponse inattendue du service")
    assert JV.demander_au_service("Bonjour.", ouvrir=lambda req, timeout=0: 1 / 0) == (None, "ZeroDivisionError")
    JV._sauver({"port": 8123})
    assert JV.port_moteur() == 8123


def test_fabriquer_par_le_service_et_replis(dossier, tmp_path, monkeypatch):
    _poser(service=True, moteur="pocket")
    monkeypatch.setattr(JV, "demander_au_service", lambda texte, **k: (b"OggS" + b"y" * 800, "pocket"))
    piper = []
    monkeypatch.setattr(JV, "fabriquer_piper", lambda texte, d=None: piper.append(texte) or None)
    ogg = JV.fabriquer("Bonjour.", str(tmp_path))
    assert ogg == str(tmp_path / "voix.ogg") and open(ogg, "rb").read(4) == b"OggS" and JV.DERNIER_MOTEUR[0] == "pocket" and piper == []
    monkeypatch.setattr(JV, "demander_au_service", lambda texte, **k: (None, "HTTPError"))      # le service a dit non : Piper a deja ete essaye chez lui
    assert JV.fabriquer("Bonjour.") is None and piper == [] and JV.DERNIER_MOTEUR[0] == ""
    monkeypatch.setattr(JV, "demander_au_service", lambda texte, **k: (None, "TimeoutError"))
    assert JV.fabriquer("Bonjour.") is None and piper == []
    monkeypatch.setattr(JV, "demander_au_service", lambda texte, **k: (None, "ConnectionRefusedError"))      # service arrete : Piper, sur place
    monkeypatch.setattr(JV, "plafond_memoire_mo", lambda lire=None: None)
    assert JV.fabriquer("Bonjour.") is None and piper == ["Bonjour."]
    monkeypatch.setattr(JV, "plafond_memoire_mo", lambda lire=None: 300)                                     # ... sauf dans un groupe trop petit
    assert JV.fabriquer("Bonjour.") is None and piper == ["Bonjour."] and JV.DERNIER_MOTEUR[0] == "plafond"


def test_plafond_memoire():
    fichiers = {"/proc/self/cgroup": "0::/system.slice/jarvis_lecteur.service\n",
                "/sys/fs/cgroup/system.slice/jarvis_lecteur.service/memory.max": "314572800\n", "/sys/fs/cgroup/system.slice/memory.max": "max\n"}
    assert JV.plafond_memoire_mo(lambda c: fichiers[c]) == 300
    fichiers["/sys/fs/cgroup/system.slice/jarvis_lecteur.service/memory.max"] = "max\n"
    assert JV.plafond_memoire_mo(lambda c: fichiers[c]) is None
    fichiers["/sys/fs/cgroup/system.slice/memory.max"] = "209715200\n"
    assert JV.plafond_memoire_mo(lambda c: fichiers[c]) == 200                                  # le plafond d'un groupe parent compte aussi
    assert JV.plafond_memoire_mo(lambda c: {"/proc/self/cgroup": "0::/\n"}[c]) is None
    assert JV.plafond_memoire_mo(lambda c: 1 / 0) is None


def test_sans_service_le_lecteur_ne_fabrique_jamais_sur_place(dossier, tmp_path, monkeypatch):
    """Le defaut de la version du 29/12 au matin : Piper (250 Mo) dans le service de lecture (plafond 300 Mo)."""
    _poser()
    _brancher(tmp_path)
    piper = []
    monkeypatch.setattr(JV, "fabriquer_piper", lambda texte, d=None: piper.append(texte) or None)
    monkeypatch.setattr(JV, "plafond_memoire_mo", lambda lire=None: 300)
    assert JV.dire_matin(MATIN) == "fabrication ratee" and piper == []
    assert "memoire du service appelant trop petite" in JV.texte_etat()
    monkeypatch.setattr(JV, "plafond_memoire_mo", lambda lire=None: 1500)                      # OpenJarvis : assez de place pour Piper
    assert JV.repondre("111", "Bonjour.") == "fabrication ratee" and len(piper) == 1


def test_matin_enregistre_avant_de_parler(dossier, tmp_path, monkeypatch):
    """Si le service est arrete pendant le vocal, le resume ecrit ne doit jamais repartir a la relance."""
    monkeypatch.setattr(JM, "texte_matin", lambda maintenant, poster=None, commentaires=True: MATIN)
    monkeypatch.setattr(JM, "_telegram", lambda: (JETON, ["111"]))
    maintenant = time.time()
    ecrits, vus = [], []

    def vocal(t):
        vus.append(dict(JM.etat().get("matin") or {}))
        raise SystemExit("arret pendant le vocal")                                              # ce que ferait un arret brutal du service
    with pytest.raises(SystemExit):
        JM.matin(maintenant, envoyer=lambda t: ecrits.append(t) or True, force=True, vocal=vocal)
    assert len(ecrits) == 1 and vus and vus[0].get("jour") and "vocal" not in vus[0]            # l'etat etait deja sur le disque
    assert JM.etat()["matin"]["jour"] == vus[0]["jour"]
    resultat = JM.matin(maintenant, envoyer=lambda t: ecrits.append(t) or True, vocal=lambda t: "envoye")
    assert len(ecrits) == 1 and resultat != "envoye"                                            # a la relance : rien ne repart


# ------------------------------------------------------------------ le moteur (service)
class _Tuyau:
    """La sortie du faux ouvrier : se lit ligne a ligne, attend la suivante, se termine quand l'ouvrier s'arrete."""

    def __init__(self):
        import queue
        self.q = queue.Queue()

    def __iter__(self):
        while True:
            ligne = self.q.get()
            if ligne is None:
                return
            yield ligne


class _FauxOuvrier:
    """Tient lieu du Python d'Estelle : repond comme l'ouvrier, sans rien charger."""

    def __init__(self, pret=True, ok=True, meurt_apres=None):
        self.lu, self.vivant, self.ok, self.meurt_apres = [], True, ok, meurt_apres
        self.stdout = _Tuyau()
        self.stdin = self
        self.stdout.q.put(json.dumps({"pret": True, "t": 0.1} if pret else {"pret": False, "raison": "ImportError : pocket_tts"}) + "\n")
        if not pret:
            self._finir()

    def _finir(self):
        if self.vivant:
            self.vivant = False
            self.stdout.q.put(None)

    # --- cote entree
    def write(self, ligne):
        if not self.vivant:
            raise BrokenPipeError()
        d = json.loads(ligne)
        self.lu.append(d["texte"])
        if self.meurt_apres is not None and len(self.lu) > self.meurt_apres:
            return self._finir()
        if self.ok:
            with open(d["wav"], "wb") as f:
                f.write(b"RIFF" + b"w" * 4000)
        self.stdout.q.put(json.dumps({"ok": self.ok, "raison": "" if self.ok else "ValueError : son trop court"}) + "\n")

    def flush(self):
        pass

    def close(self):
        self._finir()

    # --- cote processus
    def poll(self):
        return None if self.vivant else 0

    def wait(self, timeout=None):
        self._finir()
        return 0

    def kill(self):
        self._finir()


@pytest.fixture
def moteur(dossier, tmp_path, monkeypatch):
    os.makedirs(os.path.join(JV.maison(), "venv_pocket", "bin"))
    open(JV.python_pocket(), "w").close()
    _poser(moteur="pocket", service=True)
    lances, piper, memoire, temps, options = [], [], [4000], [1000.0], {}

    def lancer():
        lances.append(_FauxOuvrier(**options))
        return lances[-1]

    def faux_piper(texte, d):
        piper.append(texte)
        chemin = os.path.join(d, "voix.ogg")
        with open(chemin, "wb") as f:
            f.write(b"OggS" + b"p" * 700)
        return chemin

    def encoder(wav, ogg):
        with open(ogg, "wb") as f:
            f.write(b"OggS" + b"e" * 700)
        return True
    m = MO.Moteur(lancer=lancer, memoire=lambda: memoire[0], piper=faux_piper, encoder=encoder, horloge=lambda: temps[0])
    return {"m": m, "lances": lances, "piper": piper, "memoire": memoire, "temps": temps, "options": options}


def test_moteur_estelle_puis_repos(moteur):
    m = moteur["m"]
    son, nom, detail = m.fabriquer("Le bot a 2 positions.")
    assert son[:4] == b"OggS" and nom == "pocket" and detail == "" and moteur["piper"] == []
    assert moteur["lances"][-1].lu == ["Le bot a deux positions."]                              # nombres en lettres pour Estelle, « bot » intact
    assert m.vivant() and m.etat()["estelle_chargee"] is True and m.etat()["compte"] == {"pocket": 1}
    m.fabriquer("Encore une phrase.")
    assert len(moteur["lances"]) == 1                                                           # le meme ouvrier sert deux fois
    moteur["temps"][0] += MO.repos_s() - 1
    assert m.veiller() is False and m.vivant()
    moteur["temps"][0] += 2
    assert m.veiller() is True and not m.vivant() and m.etat()["estelle_chargee"] is False      # au repos : memoire rendue
    assert m.veiller() is False
    son, nom, _ = m.fabriquer("Retour.")
    assert nom == "pocket" and len(moteur["lances"]) == 2                                       # relance a la demande


def test_moteur_memoire_insuffisante_piper_parle(moteur):
    m = moteur["m"]
    moteur["memoire"][0] = 900
    son, nom, detail = m.fabriquer("Le bot a 2 positions.")
    assert son[:4] == b"OggS" and nom == "piper" and "memoire disponible 900 Mo, il en faut 1400" in detail
    assert moteur["lances"] == [] and moteur["piper"] == ["Le bot a 2 positions."] and not m.vivant()      # Estelle n'a meme pas ete lancee
    moteur["memoire"][0] = None                                                                  # mesure impossible : on essaie Estelle
    assert m.fabriquer("Bonjour.")[1] == "pocket"


def test_moteur_ouvrier_mort_ou_en_panne(moteur):
    m = moteur["m"]
    moteur["options"].update(meurt_apres=1)
    assert m.fabriquer("Une.")[1] == "pocket"
    son, nom, detail = m.fabriquer("Deux.")                                                      # l'ouvrier est arrete en pleine phrase (memoire ?)
    assert nom == "piper" and "arrete en cours de phrase" in detail and not m.vivant() and moteur["piper"] == ["Deux."]
    moteur["options"].clear()
    assert m.fabriquer("Trois.")[1] == "pocket" and len(moteur["lances"]) == 2                   # un ouvrier neuf a la demande suivante
    m.arreter()
    moteur["options"].update(pret=False)
    son, nom, detail = m.fabriquer("Quatre.")
    assert nom == "piper" and "ImportError" in detail
    moteur["options"].clear()
    moteur["options"].update(ok=False)
    son, nom, detail = m.fabriquer("Cinq.")
    assert nom == "piper" and "son trop court" in detail and m.vivant()                          # une phrase ratee ne tue pas l'ouvrier


def test_moteur_piper_demande_ou_tout_en_panne(moteur):
    m = moteur["m"]
    JV._sauver(dict(JV.etat(), moteur="piper"))                                                  # le reglage est relu a chaque demande
    assert m.fabriquer("Bonjour.")[1] == "piper" and moteur["lances"] == []
    m.piper = lambda texte, d: None
    assert m.fabriquer("Bonjour.") == (None, "", "Piper n'a rien fabrique") and m.etat()["compte"] == {"piper": 1, "rate": 1}
    assert m.fabriquer("   ") == (None, "", "rien a dire")
    os.remove(JV.python_pocket())
    JV._sauver(dict(JV.etat(), moteur="pocket"))
    m.piper = lambda texte, d: None
    assert m.fabriquer("Bonjour.") == (None, "", "Estelle n'est pas installee")


def test_service_http(moteur, monkeypatch):
    import threading
    import urllib.error
    import urllib.request
    serveurs = []
    fil = threading.Thread(target=MO.servir, kwargs={"port": 0, "moteur": moteur["m"], "pret": serveurs.append}, daemon=True)
    fil.start()
    for _ in range(100):
        if serveurs:
            break
        time.sleep(0.05)
    port = serveurs[0].server_address[1]
    assert serveurs[0].server_address[0] == "127.0.0.1"                                          # jamais ouvert sur l'exterieur
    monkeypatch.setenv("JARVIS_VOIX_PORT", str(port))
    try:
        d = MO.demander_etat()
        assert d["service"] == "jarvis_voix_moteur" and d["moteur"] == "pocket" and d["estelle_chargee"] is False
        son, nom = JV.demander_au_service("Le bot a 2 positions.")
        assert son[:4] == b"OggS" and nom == "pocket"
        t = MO.texte_etat()
        assert "repond" in t and "Estelle 1" in t and "chargee en memoire" in t and "Le bot" not in t
        moteur["m"].piper = lambda texte, d: None
        moteur["memoire"][0] = 100
        moteur["m"].arreter()
        assert JV.demander_au_service("Bonjour.") == (None, "HTTPError")                         # rien fabrique : 503
        for chemin, corps, code in (("/dire", b"pas du json", 400), ("/autre", b"{}", 404), ("/dire", b"", 400)):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d%s" % (port, chemin), data=corps), timeout=10)
            assert e.value.code == code
    finally:
        serveurs[0].shutdown()
        fil.join(timeout=10)
    assert MO.demander_etat(2) is None and "ne repond pas" in MO.texte_etat()
    assert JV.demander_au_service("Bonjour.", delai=3) == (None, "ConnectionRefusedError")


def test_reglages_du_moteur(dossier, monkeypatch):
    assert MO.repos_s() == 300 and MO.memoire_min_mo() == 1400 and 1 <= MO.fils() <= 4
    (dossier / ".env").write_text("JARVIS_VOIX_REPOS_S=5\nJARVIS_VOIX_MEMOIRE_MIN_MO=2000\nJARVIS_VOIX_FILS=1\n", encoding="utf-8")
    assert MO.repos_s() == 20 and MO.memoire_min_mo() == 2000 and MO.fils() == 1                # plancher de 20 s pour le repos
    assert "HF_HUB_OFFLINE" not in MO.env_ouvrier()
    JV._sauver({"pocket_telecharge": True})
    e = MO.env_ouvrier()
    assert e["HF_HUB_OFFLINE"] == "1" and e["HF_HOME"] == os.path.join(JV.maison(), "modeles") and e["OMP_NUM_THREADS"] == "1"


# ------------------------------------------------------------------ l'installateur et Estelle
def test_installer_estelle_non_retenue_piper_reste(pose, monkeypatch, capsys):
    monkeypatch.setattr(INST, "poser_pocket", lambda: (False, "il reste 900 Mo de memoire disponible, Estelle en demande 1400 pour etre chargee"))
    assert INST.installer() == 0
    sortie = capsys.readouterr().out
    assert "ESTELLE NON RETENUE : il reste 900 Mo" in sortie and "JARVIS_VOIX_MOTEUR : Piper." in sortie and "JARVIS_VOIX_POSE : en place." in sortie
    assert JV.etat()["moteur"] == "piper" and JV.etat()["service"] is True and "Vocal fabrique par Piper" in sortie


def test_installer_moteur_piper_demande(pose, monkeypatch, capsys):
    monkeypatch.setenv("MOTEUR", "piper")
    monkeypatch.setattr(INST, "poser_pocket", lambda: 1 / 0)                                     # Estelle n'est meme pas tentee
    assert INST.installer() == 0 and "non demandee (MOTEUR=piper)" in capsys.readouterr().out and JV.etat()["moteur"] == "piper"


def test_installer_sans_service(pose, monkeypatch, capsys):
    monkeypatch.setattr(INST, "poser_service_moteur", lambda: False)
    assert INST.installer() == 0
    sortie = capsys.readouterr().out
    assert "sans le service de fabrication" in sortie and "ne sera PAS lu a voix haute" in sortie and JV.etat()["service"] is False
    monkeypatch.setattr(INST, "poser_service_moteur", lambda: True)
    monkeypatch.setattr(INST, "moteur_servi", lambda: (False, "", "aucun fichier fabrique"))
    assert INST.installer() == 0 and "n'a rien fabrique" in capsys.readouterr().out and JV.etat()["service"] is False
    monkeypatch.setattr(INST, "moteur_servi", lambda: (True, "piper", "45000 octets en 1.2 s"))
    assert INST.installer() == 0
    sortie = capsys.readouterr().out
    assert "Estelle n'a pas parle a travers le service" in sortie and JV.etat()["service"] is True and JV.etat()["moteur"] == "pocket"


def test_installer_refuse_un_ancien_module(pose, capsys):
    ancien = (pose["bot"] / "jarvis_metiers.py").read_text(encoding="utf-8").replace("note AVANT la voix", "note")
    (pose["bot"] / "jarvis_metiers.py").write_text(ancien, encoding="utf-8")
    assert INST.installer() == 1 and "version qui va avec le service de fabrication" in capsys.readouterr().out and not JV.etat().get("pose")
    os.remove(str(pose["bot"] / "jarvis_voix_moteur.py"))
    assert INST.installer() == 1 and "introuvable" in capsys.readouterr().out


def test_changer_de_voix_sans_reinstaller(pose, capsys):
    assert INST.choisir("pocket") == 1 and "Estelle n'est pas installee" in capsys.readouterr().out
    os.makedirs(os.path.join(JV.maison(), "venv_pocket", "bin"))
    open(JV.python_pocket(), "w").close()
    assert INST.choisir("pocket") == 0 and JV.moteur_choisi() == "pocket"
    assert INST.choisir("piper") == 0 and JV.moteur_choisi() == "piper" and "JARVIS_VOIX_CHOIX : fait." in capsys.readouterr().out


def test_poser_pocket_refuse_sans_memoire_ni_place(pose, monkeypatch):
    import installer_openjarvis as IO
    monkeypatch.setattr(IO, "_memoire_disponible_go", lambda: 0.9)
    assert VRAI_POSER_POCKET() == (False, "il reste 921 Mo de memoire disponible, Estelle en demande 1400 pour etre chargee")
    monkeypatch.setattr(IO, "_memoire_disponible_go", lambda: 3.0)
    monkeypatch.setattr(IO, "_go_libres", lambda d: 1.2)
    assert VRAI_POSER_POCKET() == (False, "il reste 1.2 Go de libre, il en faut 2.5 pour Estelle")
    monkeypatch.setattr(IO, "_go_libres", lambda d: 9.0)
    monkeypatch.setattr(IO, "trouver_uv", lambda: None)
    monkeypatch.setattr(IO, "installer_uv", lambda: None)
    assert VRAI_POSER_POCKET() == (False, "l'outil uv est introuvable")
    assert not os.path.exists(os.path.join(JV.maison(), "venv_pocket"))                           # rien n'a ete commence


def test_unite_du_moteur_et_interrupteurs(pose):
    u = INST.texte_unite_moteur("ubuntu", "/home/ubuntu")
    for attendu in ("User=ubuntu", "Environment=HOME=/home/ubuntu", "MemoryMax=1800M", "OOMPolicy=continue", "Nice=15", "Restart=on-failure",
                    "jarvis_voix_moteur.py servir", "WorkingDirectory=" + str(pose["bot"])):
        assert attendu in u
    assert "TOKEN" not in u.upper() and "EnvironmentFile" not in u                               # le moteur ne recoit aucun secret
    assert INST.interrupteurs_coupes() == []
    (pose["bot"] / ".env").write_text("AUTRE=1\nJARVIS_VOIX_MATIN=0\n JARVIS_VOIX_CHAT = 1\n#JARVIS_VOIX=0\n", encoding="utf-8")
    assert INST.interrupteurs_coupes() == ["JARVIS_VOIX_MATIN"]
