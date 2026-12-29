"""Tests hors ligne du 29/12/2026 : l'installateur qui pose OpenJarvis A COTE du bot
(reglage sans outil, ecoute locale, deuxieme bot Telegram, refus, retrait). Aucun appel reseau."""
import http.server
import io
import json
import os
import stat
import sys
import tarfile
import threading

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import installer_openjarvis as OJ  # noqa: E402

JETON_BOT = "7000000001:" + "A" * 35       # valeurs d'essai, sans aucun droit
JETON_NEUF = "7000000002:" + "B" * 35


@pytest.fixture
def maison(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(OJ, "SANS_SYSTEMD", True)
    bot = tmp_path / "bot"
    bot.mkdir()
    (bot / ".env").write_text("TELEGRAM_TOKEN=%s\nTELEGRAM_CHAT=111\nGROQ_KEY=fausse\n" % JETON_BOT)
    monkeypatch.setattr(OJ, "RACINE_BOT", str(bot))
    return tmp_path


def _faux_serveur(reponses):
    """Petit serveur local : reponses = {chemin: (code, objet)} ; le chemin est compare par son debut."""
    vus = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _rep(self):
            n = int(self.headers.get("Content-Length") or 0)
            vus.append((self.path, self.rfile.read(n) if n else b""))
            for debut, (code, objet) in reponses.items():
                if self.path.startswith(debut):
                    corps = json.dumps(objet).encode()
                    self.send_response(code)
                    self.send_header("Content-Length", str(len(corps)))
                    self.end_headers()
                    self.wfile.write(corps)
                    return
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = _rep
        do_POST = _rep

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, vus


# ------------------------------------------------------------------ le reglage ecrit pour OpenJarvis
def test_config_sans_outil_local_sans_statistiques():
    t = OJ.texte_config("qwen3.5:4b", "http://127.0.0.1:11434", 8017)
    assert 'host = "127.0.0.1"' in t and "port = 8017" in t
    assert 'default_agent = "simple"' in t
    assert "[analytics]\nenabled = false" in t
    for interdit in ("shell_exec", "file_read", "code_interpreter", "web_search"):
        assert interdit not in t
    assert "[channel]\nenabled = false" in t and "[channel.telegram]" not in t
    assert "default_system_prompt" in t and "conseil d'achat" in t


def test_config_se_lit_comme_du_toml():
    tomllib = pytest.importorskip("tomllib")
    d = tomllib.loads(OJ.texte_config("qwen3.5:4b", "http://127.0.0.1:11434", 8017, ["111", " 222 "]))
    assert d["server"]["port"] == 8017 and d["engine"]["ollama"]["host"].endswith(":11434")
    assert d["channel"]["enabled"] is True and d["channel"]["telegram"]["allowed_chat_ids"] == "111,222"
    assert d["agent"]["default_system_prompt"] == OJ.CONSIGNE
    assert d["analytics"]["enabled"] is False


def test_config_ne_contient_jamais_de_jeton(maison):
    OJ.ecrire_env_service(dict(OJ.env_service_de_base(), TELEGRAM_BOT_TOKEN=JETON_NEUF))
    OJ.ecrire_config("qwen3.5:4b", ["111"])
    assert JETON_NEUF not in open(OJ.chemin("config.toml")).read()
    assert stat.S_IMODE(os.stat(OJ.chemin("service.env")).st_mode) == 0o600


def test_config_garde_une_copie_quand_elle_change(maison):
    assert OJ.ecrire_config("qwen3.5:4b") is True
    assert OJ.ecrire_config("qwen3.5:4b") is False            # identique : rien a faire
    assert OJ.ecrire_config("qwen3.5:4b", ["111"]) is True
    assert os.path.exists(OJ.chemin("config.toml.avant"))


def test_service_ecoute_en_local_et_passe_apres_le_bot(maison):
    u = OJ.texte_unite("ubuntu", "/home/ubuntu/.openjarvis", "/home/ubuntu", 8017)
    assert "serve --host 127.0.0.1 --port 8017" in u
    assert "User=ubuntu" in u and "Nice=10" in u and "MemoryMax=1500M" in u
    assert "EnvironmentFile=-/home/ubuntu/.openjarvis/service.env" in u
    assert "agent-ia" not in u                                 # ne lit jamais le .env du bot


def test_env_du_service_limite_le_contexte_et_coupe_la_verification_de_version(maison):
    e = OJ.env_service_de_base({"TELEGRAM_BOT_TOKEN": JETON_NEUF})
    assert e["JARVIS_NUM_CTX"] == "8192" and e["OPENJARVIS_NO_UPDATE_CHECK"] == "1"
    assert e["TELEGRAM_BOT_TOKEN"] == JETON_NEUF and e["OPENJARVIS_HOME"] == OJ.maison()


def test_contexte_aligne_sur_celui_du_cerveau(maison):
    assert OJ.contexte_du_bot() == 8192
    with open(os.path.join(OJ.RACINE_BOT, ".env"), "a") as f:
        f.write("LLM_NUM_CTX=4096\n")
    assert OJ.contexte_du_bot() == 4096 and OJ.env_service_de_base()["JARVIS_NUM_CTX"] == "4096"
    with open(os.path.join(OJ.RACINE_BOT, ".env"), "a") as f:
        f.write("LLM_NUM_CTX=nimporte\n")
    assert OJ.contexte_du_bot() == 8192


# ------------------------------------------------------------------ le choix du modele et l'archive
def test_choix_du_modele():
    assert OJ.choisir_modele(["a", "qwen3.5:4b"]) == "qwen3.5:4b"
    assert OJ.choisir_modele(["a", "qwen3.5:4b"], "a") == "a"
    assert OJ.choisir_modele(["a"], "absent") == "a"
    assert OJ.choisir_modele([]) is None and OJ.choisir_modele(None) is None


def test_archive_seuls_les_morceaux_utiles_et_jamais_hors_du_dossier():
    p = OJ.PREFIXE
    noms = [p + "src/openjarvis/__init__.py", p + "pyproject.toml", p + "tests/t.py", p + "rust/x.rs",
            p + "src/../../etc/passwd", "autre/src/x.py", p + "deploy/windows/a", p + "srcx/y.py", p]
    assert OJ.membres_a_garder(noms) == [p + "src/openjarvis/__init__.py", p + "pyproject.toml", p + "deploy/windows/a"]


def test_telechargement_refuse_une_archive_incomplete(maison, monkeypatch):
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode="w:gz") as tar:
        info = tarfile.TarInfo(OJ.PREFIXE + "src/openjarvis/__init__.py")
        info.size = 0
        tar.addfile(info, io.BytesIO(b""))
    srv, _ = _faux_serveur({})
    donnees = tampon.getvalue()

    class Rep(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(OJ.urllib.request, "urlopen", lambda *a, **k: Rep(donnees))
    assert OJ.telecharger_sources() is False                   # pas de pyproject.toml
    assert not os.path.exists(OJ.chemin("src"))
    srv.shutdown()


# ------------------------------------------------------------------ les refus de la pose
def test_pose_refusee_si_ollama_ne_repond_pas(maison, monkeypatch, capsys):
    monkeypatch.setenv("OJ_OLLAMA", "http://127.0.0.1:9")
    assert OJ.poser() == 1
    sortie = capsys.readouterr().out
    assert "OPENJARVIS_POSE : refuse." in sortie and "Rien n'a ete pose" in sortie
    assert not os.path.exists(OJ.chemin(".venv"))


def test_pose_refusee_si_disque_trop_plein(maison, monkeypatch, capsys):
    monkeypatch.setattr(OJ, "_go_libres", lambda d: 0.5)
    assert OJ.poser() == 1
    assert "Pas assez de place" in capsys.readouterr().out
    assert not os.path.exists(OJ.maison())


def test_pose_refusee_si_ollama_sans_modele(maison, monkeypatch, capsys):
    srv, _ = _faux_serveur({"/api/tags": (200, {"models": []})})
    monkeypatch.setenv("OJ_OLLAMA", "http://127.0.0.1:%d" % srv.server_address[1])
    assert OJ.poser() == 1
    assert "aucun modele" in capsys.readouterr().out
    srv.shutdown()


# ------------------------------------------------------------------ Telegram : un deuxieme bot, jamais le meme
def test_forme_du_jeton():
    assert OJ.jeton_valide(JETON_NEUF)
    for mauvais in ("", "bonjour", "123:abc", "abc:" + "A" * 35, JETON_NEUF + " x"):
        assert not OJ.jeton_valide(mauvais)


def test_refus_du_jeton_du_bot_de_trading():
    env = {"TELEGRAM_TOKEN": JETON_BOT, "TELEGRAM_CHAT": "111"}
    assert "DEUXIEME" in OJ.refus_jeton(JETON_BOT, env)
    assert "DEUXIEME" in OJ.refus_jeton(JETON_BOT, {"TELEGRAM_BOT_TOKEN": JETON_BOT, "TELEGRAM_CHAT_ID": "111"})
    assert OJ.refus_jeton(JETON_NEUF, env) is None


def test_refus_sans_conversation_autorisee():
    assert "n'importe qui" in OJ.refus_jeton(JETON_NEUF, {"TELEGRAM_TOKEN": JETON_BOT})
    assert OJ.chats_du_bot({"TELEGRAM_CHAT": "111, -100222;abc", "TELEGRAM_CHAT_ID": "111"}) == ["111", "-100222"]


def _poser_faux(maison):
    os.makedirs(os.path.join(OJ.chemin(".venv"), "bin"))
    open(os.path.join(OJ.chemin(".venv"), "bin", "jarvis"), "w").close()
    OJ.ecrire_reglage({"modele": "qwen3.5:4b", "commit": OJ.COMMIT})


def test_branchement_telegram_sans_jamais_afficher_le_jeton(maison, monkeypatch, capsys):
    _poser_faux(maison)
    srv, vus = _faux_serveur({"/bot" + JETON_NEUF + "/getMe": (200, {"ok": True, "result": {"username": "essai_bot"}})})
    monkeypatch.setenv("OJ_TELEGRAM_API", "http://127.0.0.1:%d" % srv.server_address[1])
    monkeypatch.setenv("OJ_JETON_STDIN", "1")
    monkeypatch.setattr(sys, "stdin", io.StringIO(JETON_NEUF + "\n"))
    assert OJ.brancher_telegram() == 0
    sortie = capsys.readouterr().out
    assert "OPENJARVIS_TELEGRAM : branche." in sortie and "@essai_bot" in sortie
    assert JETON_NEUF not in sortie and JETON_BOT not in sortie
    assert OJ.lire_env(OJ.chemin("service.env"))["TELEGRAM_BOT_TOKEN"] == JETON_NEUF
    assert 'allowed_chat_ids = "111"' in open(OJ.chemin("config.toml")).read()
    assert JETON_NEUF not in open(OJ.chemin("reglage.json")).read()
    # le .env du bot n'a pas bouge
    assert open(os.path.join(OJ.RACINE_BOT, ".env")).read().startswith("TELEGRAM_TOKEN=" + JETON_BOT)
    srv.shutdown()


def test_branchement_refuse_si_telegram_ne_reconnait_pas_le_jeton(maison, monkeypatch, capsys):
    _poser_faux(maison)
    srv, _ = _faux_serveur({"/bot": (401, {"ok": False, "description": "Unauthorized"})})
    monkeypatch.setenv("OJ_TELEGRAM_API", "http://127.0.0.1:%d" % srv.server_address[1])
    monkeypatch.setenv("OJ_JETON_STDIN", "1")
    monkeypatch.setattr(sys, "stdin", io.StringIO(JETON_NEUF + "\n"))
    assert OJ.brancher_telegram() == 1
    assert "ne reconnait pas" in capsys.readouterr().out
    assert "TELEGRAM_BOT_TOKEN" not in OJ.lire_env(OJ.chemin("service.env"))
    srv.shutdown()


def test_branchement_refuse_si_rien_n_est_pose(maison, capsys):
    assert OJ.brancher_telegram() == 1
    assert "n'est pas pose" in capsys.readouterr().out


def test_debranchement_efface_le_jeton(maison, capsys):
    _poser_faux(maison)
    OJ.ecrire_env_service(dict(OJ.env_service_de_base(), TELEGRAM_BOT_TOKEN=JETON_NEUF))
    OJ.ecrire_reglage({"modele": "qwen3.5:4b", "telegram": True, "chats": ["111"], "bot": "@essai_bot"})
    assert OJ.debrancher_telegram() == 0
    assert "TELEGRAM_BOT_TOKEN" not in OJ.lire_env(OJ.chemin("service.env"))
    assert "[channel]\nenabled = false" in open(OJ.chemin("config.toml")).read()
    assert OJ.lire_reglage().get("telegram") is False


# ------------------------------------------------------------------ essai, etat, retrait
def test_essai_lit_la_reponse_du_serveur_local(maison, monkeypatch, capsys):
    srv, vus = _faux_serveur({"/v1/chat/completions": (200, {"choices": [{"message": {"content": "17 x 23 font 391."}}]})})
    monkeypatch.setenv("OJ_PORT", str(srv.server_address[1]))
    OJ.ecrire_reglage({"modele": "qwen3.5:4b"})
    assert OJ.essai() == 0
    sortie = capsys.readouterr().out
    assert "OPENJARVIS_ESSAI : il repond." in sortie and "est juste" in sortie
    assert json.loads(vus[-1][1])["model"] == "qwen3.5:4b"
    srv.shutdown()


def test_essai_dit_quand_rien_ne_tourne(maison, monkeypatch, capsys):
    monkeypatch.setenv("OJ_PORT", "9")
    assert OJ.essai() == 1
    assert "OPENJARVIS_ESSAI : pas de reponse." in capsys.readouterr().out


def test_essai_reponse_vide(maison, monkeypatch, capsys):
    srv, _ = _faux_serveur({"/v1/chat/completions": (200, {"choices": [{"message": {"content": ""}}]})})
    monkeypatch.setenv("OJ_PORT", str(srv.server_address[1]))
    assert OJ.essai() == 1
    assert "Reponse vide" in capsys.readouterr().out
    srv.shutdown()


def test_etat_absent_puis_pose(maison, monkeypatch, capsys):
    monkeypatch.setenv("OJ_PORT", "9")
    assert OJ.etat() == 0
    assert "OPENJARVIS_ETAT : absent." in capsys.readouterr().out
    _poser_faux(maison)
    assert OJ.etat() == 0
    sortie = capsys.readouterr().out
    assert "Telegram : non branche" in sortie and "OPENJARVIS_ETAT : arrete." in sortie


def test_retrait_efface_tout_sans_toucher_au_bot(maison, capsys):
    _poser_faux(maison)
    OJ.ecrire_env_service(dict(OJ.env_service_de_base(), TELEGRAM_BOT_TOKEN=JETON_NEUF))
    assert OJ.retirer() == 0
    assert not os.path.exists(OJ.maison())
    assert os.path.exists(os.path.join(OJ.RACINE_BOT, ".env"))
    assert "OPENJARVIS_RETRAIT : fait." in capsys.readouterr().out


def test_usage_inconnu():
    assert OJ.main(["x", "nimporte"]) == 2


def test_l_installateur_ne_touche_a_aucun_fichier_du_bot():
    source = open(os.path.join(RACINE, "installer_openjarvis.py"), encoding="utf-8").read()
    for interdit in ("paper_trading", "llm_router", "agents_mille", "NVIDIA_", "systemctl\", \"stop\", \"chat_naturel"):
        assert interdit not in source
    assert source.count("RACINE_BOT") <= 5                    # seulement pour LIRE le .env du bot
