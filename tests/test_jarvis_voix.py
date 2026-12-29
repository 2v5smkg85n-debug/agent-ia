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
    for cle in ("JARVIS_VOIX", "JARVIS_VOIX_CHAT", "JARVIS_VOIX_MATIN", "JARVIS_TELEGRAM_API", "JARVIS_METIERS", "JARVIS_LECTEUR",
                "JARVIS_MATIN", "JARVIS_MATIN_HEURE", "VOIX"):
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
    for nom in ("jarvis_voix.py", "jarvis_metiers.py", "jarvis_lecteur.py"):
        with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
            (dossier / nom).write_text(f.read(), encoding="utf-8")
    canal = tmp_path / "telegram.py"
    canal.write_text(CANAL, encoding="utf-8")
    monkeypatch.setattr(INST, "RACINE", str(dossier))
    monkeypatch.setattr(INST, "MODULE", str(dossier / "jarvis_voix.py"))
    monkeypatch.setattr(INST, "METIERS", str(dossier / "jarvis_metiers.py"))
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
    assert len(pose["relances"]) == 1
    sauvegardes = os.listdir(str(pose["bot"] / "sauvegardes" / "jarvis_voix"))
    assert len(sauvegardes) == 1
    assert (pose["bot"] / "sauvegardes" / "jarvis_voix" / sauvegardes[0] / "telegram.py").read_text(encoding="utf-8") == CANAL
    assert INST.installer() == 0 and "bloc deja pose" in capsys.readouterr().out and len(pose["relances"]) == 1      # deuxieme pose : rien refait
    assert INST.etat() == 0 and "JARVIS_VOIX_ETAT : pose." in capsys.readouterr().out
    assert INST.annuler() == 0
    assert "JARVIS_VOIX_RETRAIT : fait." in capsys.readouterr().out
    assert pose["canal"].read_text(encoding="utf-8") == CANAL and JV.etat()["coupe"] is True and len(pose["relances"]) == 2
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
    for nom in ("jarvis_voix.py", "installer_jarvis_voix.py"):
        with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
            texte = f.read()
        import re
        assert not re.search(r"\d{5,}:[\w-]{25,}|\b(sk|gsk|nvapi|pplx|xai)[-_][\w\-]{12,}", texte), nom + " contient quelque chose qui ressemble a un secret"
        assert "print(jeton" not in texte and "journal_erreurs.json" not in texte
