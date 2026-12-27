"""Tests hors ligne du 27/12/2026 : Kimi K3.1 Pro branche comme analyste du cerveau par l'adresse de NVIDIA,
et l'installateur qui pose ce branchement (pose, cle masquee, essai, etat, annulation)."""
import http.server
import importlib
import json
import os
import shutil
import stat
import subprocess
import sys
import threading

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import llm_router as lr  # noqa: E402
import installer_kimi as IK  # noqa: E402

CLE = "nvapi-" + "essai" * 8          # valeur d'essai, sans aucun droit
ORDRE_AVANT = {
    "decision": ["groq", "openrouter", "ovh_llama", "llm7", "gemini", "ovh_gptoss", "pollinations", "local"],
    "critique": ["openrouter", "ovh_gptoss", "llm7", "gemini", "groq", "ovh_llama", "pollinations", "local_critique"],
    "leger": ["ovh_llama", "llm7", "local", "groq", "openrouter", "gemini"],
    "chat": ["gemini", "ovh_llama", "llm7", "ovh_gptoss", "groq", "openrouter", "pollinations"],
}


class Rep:
    def __init__(self, code, corps):
        self.status_code = code
        self.text = corps if isinstance(corps, str) else json.dumps(corps)

    def json(self):
        return json.loads(self.text)


def _bon(texte, tokens=321):
    return Rep(200, {"choices": [{"message": {"content": texte}}], "usage": {"total_tokens": tokens}})


@pytest.fixture
def routeur(tmp_path, monkeypatch):
    """Le routeur dans un dossier vide, reseau simule, cles Groq et OpenRouter d'essai, pas de cle NVIDIA : (vus, file)."""
    monkeypatch.setattr(lr, "DOSSIER", str(tmp_path))
    monkeypatch.setattr(lr, "FICHIER_QUOTA", str(tmp_path / "llm_quota.json"))
    monkeypatch.setattr(lr, "LIBRE_ACTIF", False)
    for nom in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GEMINI_KEY", "NVIDIA_KEY", "NVIDIA_API_KEY"):
        monkeypatch.delenv(nom, raising=False)
    monkeypatch.setenv("GROQ_KEY", "valeur-d-essai")
    monkeypatch.setenv("OPENROUTER_KEY", "valeur-d-essai")
    vus, file = [], []

    def post(url, headers=None, json=None, timeout=None):
        vus.append({"url": url, "entetes": headers or {}, "corps": json, "delai": timeout})
        return file.pop(0)
    monkeypatch.setattr(lr.requests, "post", post)
    return vus, file


# ------------------------------------------------------------------ l'ordre des fournisseurs
def test_nvidia_passe_en_premier_pour_l_analyste_seulement():
    assert lr.ORDRE["decision"][0] == "nvidia"
    assert lr.ORDRE["decision"][1:] == ORDRE_AVANT["decision"]
    for role in ("critique", "leger", "chat"):
        assert lr.ORDRE[role] == ORDRE_AVANT[role], role
    assert lr.NVIDIA_MODELE == "moonshotai/kimi-k3.1-pro"
    assert lr.NVIDIA_URL == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert lr.LIMITES["nvidia"] == (30, 1000, None)


def test_sans_cle_rien_ne_change(routeur):
    vus, file = routeur
    file.append(_bon('{"action": "RIEN"}'))
    texte, modele = lr.appeler("question", role="decision", max_tokens=500)
    assert modele == lr.GROQ_MODELE and texte == '{"action": "RIEN"}'
    assert [v["url"] for v in vus] == [lr.GROQ_URL]
    assert "nvidia" not in json.load(open(lr.FICHIER_QUOTA))["fournisseurs"]     # saute sans compter d'echec
    assert lr.quotas()["fournisseurs"]["nvidia"]["cle"] is False


def test_avec_cle_kimi_repond_a_l_analyste(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    file.append(_bon('{"action": "ACHAT", "confiance": 71}'))
    texte, modele = lr.appeler("question", role="decision", temperature=0.2, max_tokens=500)
    assert modele == "moonshotai/kimi-k3.1-pro" and json.loads(texte)["confiance"] == 71
    assert len(vus) == 1
    v = vus[0]
    assert v["url"] == lr.NVIDIA_URL and v["delai"] == 75
    assert v["entetes"]["Authorization"] == "Bearer " + CLE
    assert v["corps"]["model"] == "moonshotai/kimi-k3.1-pro"
    assert v["corps"]["max_tokens"] == 500 + 1500              # la reponse demandee + la marge de reflexion
    assert v["corps"]["reasoning_effort"] == "low"
    assert v["corps"]["response_format"] == {"type": "json_object"}
    assert v["corps"]["temperature"] == 0.2
    f = json.load(open(lr.FICHIER_QUOTA))["fournisseurs"]["nvidia"]
    assert f["ok"] == 1 and f["dernier_modele"] == "moonshotai/kimi-k3.1-pro"
    assert lr.quotas()["fournisseurs"]["nvidia"]["cle"] is True


def test_l_avocat_du_diable_et_le_chat_ne_passent_jamais_par_nvidia(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    file.extend([_bon('{"veto": false}'), _bon("bonjour")])
    _t, modele_critique = lr.appeler("question", role="critique", max_tokens=200, eviter="nvidia")
    _t, modele_chat = lr.appeler("question", role="chat", json_mode=False)
    assert all("nvidia" not in v["url"] for v in vus)
    assert modele_critique in lr.OPENROUTER_MODELES
    assert modele_chat != lr.NVIDIA_MODELE
    assert lr.fournisseur_de("moonshotai/kimi-k3.1-pro") == "nvidia"
    assert lr.fournisseur_de(lr.GROQ_MODELE) == "groq"


# ------------------------------------------------------------------ les refus et les pannes
def test_reglage_de_reflexion_refuse_puis_format_json_refuse(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    file.extend([Rep(400, "unknown field reasoning_effort"), Rep(422, "response_format not supported"),
                 _bon('Voici : {"action": "RIEN", "confiance": 20}')])
    texte, modele = lr.appeler("question", role="decision", max_tokens=500)
    assert modele == lr.NVIDIA_MODELE and lr.extraire_json(texte) == {"action": "RIEN", "confiance": 20}
    assert [v["url"] for v in vus] == [lr.NVIDIA_URL] * 3
    assert "reasoning_effort" in vus[0]["corps"] and "response_format" in vus[0]["corps"]
    assert "reasoning_effort" not in vus[1]["corps"] and "response_format" in vus[1]["corps"]
    assert "reasoning_effort" not in vus[2]["corps"] and "response_format" not in vus[2]["corps"]


def test_cle_refusee_le_cerveau_garde_son_modele_d_avant(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    file.extend([Rep(401, "Unauthorized access"), _bon('{"action": "RIEN"}')])
    _t, modele = lr.appeler("question", role="decision", max_tokens=500)
    assert modele == lr.GROQ_MODELE
    assert [v["url"] for v in vus] == [lr.NVIDIA_URL, lr.GROQ_URL]              # pas de nouvel essai sur un 401
    f = json.load(open(lr.FICHIER_QUOTA))["fournisseurs"]["nvidia"]
    assert f["echecs"] == 1 and not f.get("pause_jusqua")
    journal = open(os.path.join(lr.DOSSIER, "llm_router.log")).read()
    assert "nvidia echec" in journal and CLE not in journal                     # la cle n'est jamais journalisee


def test_limite_atteinte_pause_de_cinq_minutes(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    monkeypatch.setattr(lr.time, "time", lambda: 1_000_000.0)
    file.extend([Rep(429, "Too Many Requests"), _bon('{"action": "RIEN"}'), _bon('{"action": "RIEN"}')])
    _t, modele = lr.appeler("question", role="decision", max_tokens=500)
    assert modele == lr.GROQ_MODELE
    f = json.load(open(lr.FICHIER_QUOTA))["fournisseurs"]["nvidia"]
    assert f["pause_jusqua"] == 1_000_000.0 + 300
    _t, modele = lr.appeler("question", role="decision", max_tokens=500)          # pendant la pause : NVIDIA n'est pas appele
    assert modele == lr.GROQ_MODELE
    assert [v["url"] for v in vus] == [lr.NVIDIA_URL, lr.GROQ_URL, lr.GROQ_URL]
    monkeypatch.setattr(lr.time, "time", lambda: 1_000_000.0 + 301)
    file.append(_bon('{"action": "RIEN", "confiance": 5}'))
    _t, modele = lr.appeler("question", role="decision", max_tokens=500)          # apres la pause : Kimi revient
    assert modele == lr.NVIDIA_MODELE


def test_reponse_vide_ou_reflexion_seule(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    file.extend([_bon("<think>je reflechis {sans fin}</think>"), _bon('{"action": "RIEN"}')])
    _t, modele = lr.appeler("question", role="decision", max_tokens=500)
    assert modele == lr.GROQ_MODELE                                             # rien d'ecrit -> fournisseur suivant
    file.append(_bon('<think>le prix {monte}</think>\n{"action": "ACHAT", "confiance": 64}'))
    texte, modele = lr.appeler("question", role="decision", max_tokens=500)
    assert modele == lr.NVIDIA_MODELE and lr.extraire_json(texte) == {"action": "ACHAT", "confiance": 64}


def test_panne_reseau_ne_leve_jamais(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)

    def post(url, headers=None, json=None, timeout=None):
        if url == lr.NVIDIA_URL:
            raise lr.requests.exceptions.ReadTimeout("Read timed out.")
        return _bon('{"action": "RIEN"}')
    monkeypatch.setattr(lr.requests, "post", post)
    _t, modele = lr.appeler("question", role="decision", max_tokens=500)
    assert modele == lr.GROQ_MODELE


def test_le_cerveau_recoit_kimi_comme_analyste(routeur, monkeypatch):
    import cerveau
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    file.append(_bon('{"action": "RIEN", "confiance": 30, "raison": "essai"}'))
    texte, modele = cerveau._llm("dossier", prefer="gemini", temperature=0.2, max_tokens=500)
    assert modele == "moonshotai/kimi-k3.1-pro" and vus[0]["url"] == lr.NVIDIA_URL
    file.append(_bon('{"veto": false, "faille": ""}'))
    _t, modele_c = cerveau._llm("critique", prefer="critique", max_tokens=200, eviter=lr.fournisseur_de(modele))
    assert modele_c != modele and vus[1]["url"] == lr.OPENROUTER_URL           # un autre modele que l'analyste


# ------------------------------------------------------------------ les reglages
def test_reglages_par_l_environnement(monkeypatch):
    monkeypatch.setenv("NVIDIA_ROLES", "aucun")
    monkeypatch.setenv("NVIDIA_REASONING_EFFORT", "sans")
    monkeypatch.setenv("NVIDIA_MARGE_REFLEXION", "pas un nombre")
    monkeypatch.setenv("NVIDIA_RPM", "10")
    try:
        m = importlib.reload(lr)
        assert m.ORDRE == ORDRE_AVANT                    # coupe sans rien retirer : l'ordre d'avant, a l'identique
        assert m.NVIDIA_MARGE == 1500 and m.LIMITES["nvidia"] == (10, 1000, None)
        vus = []

        def post(url, headers=None, json=None, timeout=None):
            vus.append(json)
            return _bon("{}")
        monkeypatch.setattr(m.requests, "post", post)
        monkeypatch.setenv("NVIDIA_KEY", CLE)
        m._nvidia("question", True, 0.2, 100)
        assert "reasoning_effort" not in vus[0]
    finally:
        for nom in ("NVIDIA_ROLES", "NVIDIA_REASONING_EFFORT", "NVIDIA_MARGE_REFLEXION", "NVIDIA_RPM", "NVIDIA_KEY"):
            monkeypatch.delenv(nom, raising=False)
        importlib.reload(lr)
    assert lr.ORDRE["decision"][0] == "nvidia"


# ------------------------------------------------------------------ l'installateur : les blocs
def _avant():
    """Le routeur d'avant ce branchement, retrouve en defaisant chaque bloc."""
    texte, e = IK.retirer(open(os.path.join(RACINE, "llm_router.py"), encoding="utf-8").read())
    assert e == "retire"
    return texte


def test_blocs_pose_deja_annulation():
    actuel = open(os.path.join(RACINE, "llm_router.py"), encoding="utf-8").read()
    avant = _avant()
    assert "NVIDIA_" not in avant and '"nvidia"' not in avant and "kimi" not in avant.lower()
    pose, e = IK.poser(avant)
    assert e == "pose" and pose == actuel
    assert IK.poser(pose) == (pose, "deja")
    assert IK.retirer(pose) == (avant, "retire")
    assert IK.retirer(avant) == (avant, "absent")
    compile(pose, "llm_router.py", "exec")
    compile(avant, "llm_router.py", "exec")


def test_version_inconnue_ou_a_moitie_posee_rien_n_est_change():
    avant = _avant()
    autre = avant.replace(IK.K5_ANCIEN, "                pause = 99\n")
    texte, e = IK.poser(autre)
    assert texte == autre and "numero 5" in e
    moitie = avant.replace(IK.K2_ANCIEN, IK.K2_NOUVEAU)
    texte, e = IK.poser(moitie)
    assert texte == moitie and "une partie seulement" in e
    texte, e = IK.retirer(moitie)
    assert texte == moitie and e not in ("retire", "absent")


# ------------------------------------------------------------------ l'installateur : la cle
def test_controle_et_rangement_de_la_cle(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    env.write_text("GROQ_KEY=abc\n# commentaire\nNVIDIA_KEY=ancienne\nHEBDO_PLACES=20")
    os.chmod(env, 0o600)
    monkeypatch.setattr(IK, "ENV", str(env))
    for mauvaise in ("", "   ", "nvapi-court", "NVIDIA_KEY=" + CLE, "nvapi-avec espace au milieu de la cle"):
        ok, motif = IK.ranger_cle(mauvaise)
        assert ok is False and CLE not in motif
    assert "NVIDIA_KEY=ancienne" in env.read_text()                              # un refus ne touche a rien
    ok, message = IK.ranger_cle('  "Bearer ' + CLE + '"\n')
    assert ok and CLE not in message and "non affichee" in message
    assert env.read_text() == "GROQ_KEY=abc\n# commentaire\nNVIDIA_KEY=" + CLE + "\nHEBDO_PLACES=20"
    assert stat.S_IMODE(os.stat(env).st_mode) == 0o600
    ok, message = IK.ranger_cle("une-cle-sans-le-prefixe-habituel-000")
    assert ok and "nvapi-" in message and "une-cle-sans" not in message
    assert CLE not in capsys.readouterr().out
    assert IK.cle_presente()


def test_cle_ajoutee_quand_la_ligne_manque(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("GROQ_KEY=abc")
    monkeypatch.setattr(IK, "ENV", str(env))
    monkeypatch.delenv("NVIDIA_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    assert not IK.cle_presente()
    assert IK.ranger_cle(CLE)[0]
    assert env.read_text() == "GROQ_KEY=abc\nNVIDIA_KEY=" + CLE + "\n"


def test_lecture_des_echecs():
    assert "installer_kimi.py cle" in IK.lecture_echec("pas de cle NVIDIA_KEY")
    assert "refuse la cle" in IK.lecture_echec("HTTP 401: Unauthorized access")
    assert "limite" in IK.lecture_echec("HTTP 429: Too Many Requests")
    assert "delai" in IK.lecture_echec("HTTPSConnectionPool: Read timed out. (read timeout=75)")
    assert "paiement" in IK.lecture_echec("HTTP 402: payment required")
    assert IK.lecture_echec("autre chose") == "echec non reconnu"


# ------------------------------------------------------------------ l'installateur de bout en bout, faux serveur NVIDIA
class _Faux(http.server.BaseHTTPRequestHandler):
    recus = []
    reponses = []

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
        type(self).recus.append({"chemin": self.path, "autorisation": self.headers.get("Authorization"), "corps": corps})
        code, rep = type(self).reponses.pop(0) if type(self).reponses else (500, "plus de reponse prevue")
        donnees = (rep if isinstance(rep, str) else json.dumps(rep)).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(donnees)))
        self.end_headers()
        self.wfile.write(donnees)

    def log_message(self, *a):
        pass


@pytest.fixture
def faux_nvidia():
    _Faux.recus, _Faux.reponses = [], []
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Faux)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/v1/chat/completions" % serveur.server_address[1]
    serveur.shutdown()
    serveur.server_close()


def _lancer(dossier, *args, url=None, saisie=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("NVIDIA_")}
    env.update({"CIBLE": str(dossier), "SANS_REDEMARRAGE": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    if url:
        env["NVIDIA_URL"] = url
    r = subprocess.run([sys.executable, "-B", os.path.join(str(dossier), "installer_kimi.py")] + list(args),
                       capture_output=True, text=True, timeout=120, env=env, input=saisie,
                       start_new_session=True)   # sans terminal : la saisie masquee lit l'entree fournie
    return r.returncode, r.stderr + r.stdout       # l'invite de saisie part sur la sortie d'erreur : on la met devant


@pytest.fixture
def dossier_bot(tmp_path):
    """Un dossier de bot avec le routeur d'AVANT ce branchement, comme sur le VPS."""
    (tmp_path / "llm_router.py").write_text(_avant(), encoding="utf-8")
    for nom in ("config_env.py", "installer_kimi.py"):
        shutil.copy2(os.path.join(RACINE, nom), tmp_path / nom)
    (tmp_path / ".env").write_text("GROQ_KEY=valeur-d-essai\nHEBDO_PLACES=20\n")
    os.chmod(tmp_path / ".env", 0o600)
    return tmp_path


def test_installateur_de_bout_en_bout(dossier_bot, faux_nvidia):
    avant = (dossier_bot / "llm_router.py").read_text(encoding="utf-8")
    rc, sortie = _lancer(dossier_bot, "essai")
    assert rc == 1 and "n'est pas pose" in sortie

    rc, sortie = _lancer(dossier_bot)
    assert rc == 0 and sortie.strip().splitlines()[-1] == "KIMI_POSE : en place."
    assert "Cle NVIDIA : absente" in sortie
    pose = (dossier_bot / "llm_router.py").read_text(encoding="utf-8")
    assert pose == open(os.path.join(RACINE, "llm_router.py"), encoding="utf-8").read()
    sauvegardes = list((dossier_bot / "sauvegardes" / "kimi").glob("*/llm_router.py"))
    assert len(sauvegardes) == 1 and sauvegardes[0].read_text(encoding="utf-8") == avant
    assert not list((dossier_bot / "sauvegardes").rglob(".env"))                 # .env n'est jamais copie

    rc, sortie = _lancer(dossier_bot)
    assert rc == 0 and sortie.strip().splitlines()[-1] == "KIMI_POSE : deja en place."

    rc, sortie = _lancer(dossier_bot, "essai", url=faux_nvidia)                  # pas encore de cle
    assert rc == 1 and "installer_kimi.py cle" in sortie and _Faux.recus == []

    _Faux.reponses.append((200, {"choices": [{"message": {"content": '{"action": "RIEN", "confiance": 12, "calcul": 391}'}}],
                                 "usage": {"total_tokens": 88}}))
    rc, sortie = _lancer(dossier_bot, "cle", url=faux_nvidia, saisie=CLE + "\n")
    assert rc == 0, sortie
    assert CLE not in sortie                                                    # la cle n'est jamais affichee
    assert "Reponse recue de moonshotai/kimi-k3.1-pro" in sortie and "391" in sortie
    assert sortie.strip().splitlines()[-1] == "KIMI_ESSAI : il repond."
    assert (dossier_bot / ".env").read_text() == "GROQ_KEY=valeur-d-essai\nHEBDO_PLACES=20\nNVIDIA_KEY=" + CLE + "\n"
    assert stat.S_IMODE(os.stat(dossier_bot / ".env").st_mode) == 0o600
    recu = _Faux.recus[-1]
    assert recu["autorisation"] == "Bearer " + CLE and recu["corps"]["model"] == "moonshotai/kimi-k3.1-pro"
    assert recu["corps"]["max_tokens"] == 200 + 1500 and recu["corps"]["reasoning_effort"] == "low"

    _Faux.reponses.append((401, "Unauthorized access"))
    rc, sortie = _lancer(dossier_bot, "essai", url=faux_nvidia)
    assert rc == 1 and "refuse la cle" in sortie and CLE not in sortie
    assert sortie.strip().splitlines()[-1] == "KIMI_ESSAI : pas de reponse."

    (dossier_bot / "journal_decisions.json").write_text(json.dumps({"decisions": [
        {"etape": "porte", "action": "RIEN"}, {"etape": "analyste", "modele": "moonshotai/kimi-k3.1-pro"},
        {"etape": "analyste", "modele": "moonshotai/kimi-k3.1-pro"}, {"etape": "analyste", "modele": "openai/gpt-oss-120b"}]}))
    rc, sortie = _lancer(dossier_bot, "etat")
    assert rc == 0 and "llm_router.py : pose." in sortie and "presente (non affichee)" in sortie
    assert "moonshotai/kimi-k3.1-pro x2, openai/gpt-oss-120b x1" in sortie and CLE not in sortie

    rc, sortie = _lancer(dossier_bot, "annuler")
    assert rc == 0 and sortie.strip().splitlines()[-1] == "KIMI_ANNULE : le cerveau reprend ses modeles d'avant."
    assert (dossier_bot / "llm_router.py").read_text(encoding="utf-8") == avant   # identique a l'octet pres
    assert "NVIDIA_KEY=" + CLE in (dossier_bot / ".env").read_text()             # la cle reste, sans effet
    rc, sortie = _lancer(dossier_bot, "annuler")
    assert rc == 0 and "Rien a annuler" in sortie


def test_version_inconnue_sur_le_vps(dossier_bot):
    chemin = dossier_bot / "llm_router.py"
    autre = chemin.read_text(encoding="utf-8").replace(IK.K5_ANCIEN, "                pause = 99\n")
    chemin.write_text(autre, encoding="utf-8")
    rc, sortie = _lancer(dossier_bot)
    assert rc == 1 and "Rien n'a ete change." in sortie and "Empreinte sha256" in sortie
    assert chemin.read_text(encoding="utf-8") == autre and not (dossier_bot / "sauvegardes").exists()


def test_code_pose_qui_ne_se_charge_pas_retour_arriere(dossier_bot):
    (dossier_bot / "config_env.py").write_text("def lire(nom, defaut=None):\n    raise RuntimeError('casse')\n")
    avant = (dossier_bot / "llm_router.py").read_text(encoding="utf-8")
    rc, sortie = _lancer(dossier_bot)
    assert rc == 1 and "RETOUR ARRIERE" in sortie
    assert (dossier_bot / "llm_router.py").read_text(encoding="utf-8") == avant


def test_usage_inconnu(dossier_bot):
    rc, sortie = _lancer(dossier_bot, "autre")
    assert rc == 2 and "Usage" in sortie
