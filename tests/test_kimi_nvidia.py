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
import time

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
    assert f["echecs"] == 1 and f["pause_jusqua"] > lr.time.time() + 1700       # cle refusee : inutile d'insister 30 min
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
    assert not json.load(open(lr.FICHIER_QUOTA))["fournisseurs"]["nvidia"].get("pause_jusqua")   # une reponse vide ne met pas Kimi de cote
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


def test_delai_depasse_nvidia_est_laisse_de_cote_trente_minutes(routeur, monkeypatch):
    """27/12, 2 h : cle acceptee mais aucune reponse en 75 s. Le cerveau ne doit pas attendre 75 s a chaque analyse."""
    vus, _file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    maintenant = [1_000_000.0]
    monkeypatch.setattr(lr.time, "time", lambda: maintenant[0])

    def post(url, headers=None, json=None, timeout=None):
        vus.append(url)
        if url == lr.NVIDIA_URL:
            raise lr.requests.exceptions.ReadTimeout("HTTPSConnectionPool(host='integrate.api.nvidia.com', port=443): Read timed out. (read timeout=75)")
        return _bon('{"action": "RIEN"}')
    monkeypatch.setattr(lr.requests, "post", post)
    for _ in range(4):                                                          # quatre analyses de suite
        assert lr.appeler("question", role="decision", max_tokens=500)[1] == lr.GROQ_MODELE
    assert vus.count(lr.NVIDIA_URL) == 1                                        # un seul appel perdu, pas quatre
    f = json.load(open(lr.FICHIER_QUOTA))["fournisseurs"]["nvidia"]
    assert f["pause_jusqua"] == 1_000_000.0 + 1800
    maintenant[0] += 1799
    lr.appeler("question", role="decision", max_tokens=500)
    assert vus.count(lr.NVIDIA_URL) == 1
    maintenant[0] += 2                                                          # la demi-heure est passee : un nouvel essai
    lr.appeler("question", role="decision", max_tokens=500)
    assert vus.count(lr.NVIDIA_URL) == 2
    monkeypatch.setenv("NVIDIA_PAUSE_PANNE", "120")                             # duree reglable
    maintenant[0] += 1801
    lr.appeler("question", role="decision", max_tokens=500)
    assert json.load(open(lr.FICHIER_QUOTA))["fournisseurs"]["nvidia"]["pause_jusqua"] == maintenant[0] + 120


def test_file_pleine_504_meme_pause_et_les_autres_fournisseurs_inchanges(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    file.extend([Rep(504, "Gateway Timeout"), Rep(500, "panne"), _bon('{"action": "RIEN"}')])
    _t, modele = lr.appeler("question", role="decision", max_tokens=500)
    q = json.load(open(lr.FICHIER_QUOTA))["fournisseurs"]
    assert q["nvidia"]["pause_jusqua"] > lr.time.time() + 1700
    assert not q["groq"].get("pause_jusqua")                                    # Groq en panne : aucune pause, comme avant
    assert modele is not None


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


def test_mise_a_niveau_depuis_la_version_publiee_a_1h50():
    """Le VPS a deja les sept blocs du 27/12 a 1 h 50 : seul l'ajout de la pause doit etre pose, et l'annulation retire tout."""
    actuel = open(os.path.join(RACINE, "llm_router.py"), encoding="utf-8").read()
    v1, e = IK._retirer_blocs(actuel, IK.BLOCS_V2)
    assert e == "retire" and "NVIDIA_PAUSE_PANNE" not in v1 and "NVIDIA_URL" in v1
    assert IK._poser_blocs(_avant(), IK.BLOCS_V1) == (v1, "pose")               # v1 = ce qui tourne sur le VPS
    assert IK.poser(v1) == (actuel, "pose")
    assert IK.retirer(v1) == (_avant(), "retire")
    compile(v1, "llm_router.py", "exec")
    double = v1.replace(IK.K8_ANCIEN, IK.K8_ANCIEN + IK.K8_ANCIEN)
    texte, e = IK.poser(double)
    assert texte == double and "numero 1" in e                                   # ancre en double : rien n'est touche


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
    lu = IK.lecture_echec("HTTPSConnectionPool(host='integrate.api.nvidia.com', port=443): Read timed out. (read timeout=75)")
    assert "delai" in lu and "file d'attente" in lu and "essai long" in lu
    assert "file d'attente" in IK.lecture_echec("HTTP 504: Gateway Timeout")
    long = IK.lecture_echec("Read timed out. (read timeout=300)", "nvidia", long=True)
    assert "meme en 5 minutes" in long and "modele glm" in long and "essai long" not in long
    assert "confidentialite" in IK.lecture_echec("HTTP 404: No endpoints found matching your data policy", "openrouter")
    assert "50 par jour" in IK.lecture_echec("HTTP 429: Rate limit exceeded: free-models-per-day", "openrouter")
    assert "credit" in IK.lecture_echec("HTTP 402: Insufficient credits", "openrouter")
    assert "OpenRouter refuse" in IK.lecture_echec("HTTP 401: No auth credentials found", "openrouter")
    assert "OpenRouter" in IK.lecture_echec("Read timed out.", "openrouter")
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


def _lancer(dossier, *args, url=None, saisie=None, plus=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("NVIDIA_") and not k.startswith("KIMI_")}
    env.update({"CIBLE": str(dossier), "SANS_REDEMARRAGE": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    env.update(plus or {})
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
    assert "Kimi passe en premier pour : l'analyste du cerveau." in sortie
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


# ------------------------------------------------------------------ le carnet : ce que Kimi a dit reste sur le disque du bot
def _carnet(dossier):
    chemin = os.path.join(str(dossier), "kimi_carnet.jsonl")
    return [json.loads(x) for x in open(chemin, encoding="utf-8")] if os.path.isfile(chemin) else []


def test_carnet_chaque_reponse_de_kimi_est_recopiee(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    file.extend([_bon('<think>hum</think>{"action": "ACHAT", "confiance": 66}', tokens=412), Rep(401, "Unauthorized access"),
                 _bon('{"action": "RIEN"}')])
    lr.appeler("dossier de la crypto ABC, élan fort", role="decision", max_tokens=500)
    lr.appeler("autre dossier", role="decision", max_tokens=500)                 # NVIDIA refuse, Groq repond : rien au carnet
    lignes = _carnet(lr.DOSSIER)
    assert len(lignes) == 1
    x = lignes[0]
    assert x["role"] == "decision" and x["modele"] == "moonshotai/kimi-k3.1-pro" and x["tokens"] == 412
    assert x["question"] == "dossier de la crypto ABC, élan fort"
    assert x["reponse"] == '{"action": "ACHAT", "confiance": 66}'                # sans le bloc de reflexion
    assert CLE not in open(os.path.join(lr.DOSSIER, "kimi_carnet.jsonl"), encoding="utf-8").read()


def test_carnet_tourne_et_ne_gene_jamais_un_appel(routeur, monkeypatch):
    vus, file = routeur
    monkeypatch.setenv("NVIDIA_KEY", CLE)
    monkeypatch.setattr(lr, "NVIDIA_CARNET_MO", 0)                               # plafond a zero : le fichier tourne a chaque fois
    file.extend([_bon('{"n": 1}'), _bon('{"n": 2}'), _bon('{"n": 3}')])
    for _ in range(3):
        lr.appeler("q", role="decision")
    assert [x["reponse"] for x in _carnet(lr.DOSSIER)] == ['{"n": 3}']
    ancien = [json.loads(x) for x in open(os.path.join(lr.DOSSIER, "kimi_carnet.jsonl.1"), encoding="utf-8")]
    assert [x["reponse"] for x in ancien] == ['{"n": 2}']                        # un seul ancien fichier garde
    assert sorted(n for n in os.listdir(lr.DOSSIER) if n.startswith("kimi_carnet")) == ["kimi_carnet.jsonl", "kimi_carnet.jsonl.1"]
    monkeypatch.setattr(lr, "NVIDIA_CARNET_MO", 20)
    monkeypatch.setattr(lr, "NVIDIA_CARNET", False)                              # coupe : plus rien n'est ecrit
    file.append(_bon('{"n": 4}'))
    _t, modele = lr.appeler("q", role="decision")
    assert modele == lr.NVIDIA_MODELE and [x["reponse"] for x in _carnet(lr.DOSSIER)] == ['{"n": 3}']
    monkeypatch.setattr(lr, "NVIDIA_CARNET", True)
    os.remove(os.path.join(lr.DOSSIER, "kimi_carnet.jsonl"))
    os.mkdir(os.path.join(lr.DOSSIER, "kimi_carnet.jsonl"))                      # ecriture impossible : l'appel reussit quand meme
    file.append(_bon('{"n": 5}'))
    texte, modele = lr.appeler("q", role="decision")
    assert modele == lr.NVIDIA_MODELE and texte == '{"n": 5}'


def test_kimi_partout_le_chat_passe_aussi_par_nvidia(tmp_path, monkeypatch):
    monkeypatch.setenv("NVIDIA_ROLES", "decision,chat")
    try:
        m = importlib.reload(lr)
        assert m.ORDRE["chat"] == ["nvidia"] + ORDRE_AVANT["chat"] and m.ORDRE["decision"][0] == "nvidia"
        assert m.ORDRE["critique"] == ORDRE_AVANT["critique"] and m.ORDRE["leger"] == ORDRE_AVANT["leger"]
        monkeypatch.setattr(m, "DOSSIER", str(tmp_path))
        monkeypatch.setattr(m, "FICHIER_QUOTA", str(tmp_path / "llm_quota.json"))
        monkeypatch.setenv("NVIDIA_KEY", CLE)
        vus = []

        def post(url, headers=None, json=None, timeout=None):
            vus.append((url, json))
            return _bon("Bonjour, le bot a deux positions ouvertes.")
        monkeypatch.setattr(m.requests, "post", post)
        texte, modele = m.appeler("combien de positions ?", role="chat", json_mode=False, temperature=0.4, max_tokens=700)
        assert modele == "moonshotai/kimi-k3.1-pro" and texte.startswith("Bonjour")
        assert vus[0][0] == m.NVIDIA_URL and "response_format" not in vus[0][1] and vus[0][1]["max_tokens"] == 700 + 1500
        assert _carnet(tmp_path)[0]["role"] == "chat"
        _t, modele_c = m.appeler("critique", role="critique", eviter=m.fournisseur_de(modele))
        assert all(u != m.NVIDIA_URL for u, _j in vus[1:])                       # l'avocat du diable : jamais NVIDIA
    finally:
        monkeypatch.delenv("NVIDIA_ROLES", raising=False)
        monkeypatch.delenv("NVIDIA_KEY", raising=False)
        importlib.reload(lr)
    assert lr.ORDRE["chat"] == ORDRE_AVANT["chat"]


def test_lecture_du_choix_des_roles():
    assert IK.lire_roles("partout") == ("decision,chat", None)
    assert IK.lire_roles(" Analyste ") == ("decision", None)
    assert IK.lire_roles("aucun") == ("aucun", None)
    assert IK.lire_roles("chat, decision ;critique") == ("decision,critique,chat", None)
    for mauvais in ("", "tout", "decision,autre", "NVIDIA_KEY=x"):
        v, refus = IK.lire_roles(mauvais)
        assert v is None and "Choix possibles" in refus


def test_installateur_roles_et_carnet(dossier_bot, faux_nvidia):
    rc, sortie = _lancer(dossier_bot, "partout")
    assert rc == 1 and "n'est pas pose" in sortie
    assert _lancer(dossier_bot)[0] == 0
    env_avant = (dossier_bot / ".env").read_text()

    rc, sortie = _lancer(dossier_bot, "roles", "tout")
    assert rc == 2 and "Rien n'a ete change." in sortie and (dossier_bot / ".env").read_text() == env_avant
    rc, sortie = _lancer(dossier_bot, "roles")
    assert rc == 2 and "Usage" in sortie

    rc, sortie = _lancer(dossier_bot, "carnet")
    assert rc == 0 and "vide pour l'instant" in sortie

    rc, sortie = _lancer(dossier_bot, "partout")
    assert rc == 0, sortie
    assert sortie.strip().splitlines()[-1] == "KIMI_ROLES : decision,chat."
    assert "l'analyste du cerveau, le chat Telegram" in sortie and "deux avis independants" in sortie
    assert (dossier_bot / ".env").read_text() == env_avant + "NVIDIA_ROLES=decision,chat\n"
    assert stat.S_IMODE(os.stat(dossier_bot / ".env").st_mode) == 0o600
    rc, sortie = _lancer(dossier_bot, "etat")
    assert "Kimi passe en premier pour : l'analyste du cerveau, le chat Telegram." in sortie

    _Faux.reponses.append((200, {"choices": [{"message": {"content": '{"action": "RIEN", "confiance": 12, "calcul": 391}'}}],
                                 "usage": {"total_tokens": 88}}))
    rc, sortie = _lancer(dossier_bot, "cle", url=faux_nvidia, saisie=CLE + "\n")
    assert rc == 0, sortie
    rc, sortie = _lancer(dossier_bot, "carnet")
    assert rc == 0 and "1 reponses gardees sur ce VPS" in sortie and '"calcul": 391' in sortie and CLE not in sortie
    rc, sortie = _lancer(dossier_bot, "etat")
    assert "Carnet de Kimi sur ce VPS : 1 reponses gardees" in sortie

    rc, sortie = _lancer(dossier_bot, "roles", "decision,critique")
    assert rc == 0 and "prend toujours un autre modele" in sortie
    rc, sortie = _lancer(dossier_bot, "analyste")
    assert rc == 0 and sortie.strip().splitlines()[-1] == "KIMI_ROLES : decision."
    rc, sortie = _lancer(dossier_bot, "roles", "aucun")
    assert rc == 0 and "plus consulte nulle part" in sortie
    assert (dossier_bot / ".env").read_text().count("NVIDIA_ROLES=") == 1 and "NVIDIA_ROLES=aucun\n" in (dossier_bot / ".env").read_text()
    rc, sortie = _lancer(dossier_bot, "annuler")                                 # annuler puis reposer avec un reglage de roles deja la
    assert rc == 0
    rc, sortie = _lancer(dossier_bot)
    assert rc == 0 and sortie.strip().splitlines()[-1] == "KIMI_POSE : en place."
    assert (dossier_bot / "kimi_carnet.jsonl").is_file()                         # le carnet reste apres une annulation


# ------------------------------------------------------------------ 27/12, 2 h : mise a niveau, essai long, autre source
REP_OK = (200, {"choices": [{"message": {"content": '{"action": "RIEN", "confiance": 12, "calcul": 391}'}}], "usage": {"total_tokens": 88}})


def test_installateur_mise_a_niveau_sur_un_vps_deja_pose(dossier_bot, faux_nvidia):
    actuel = open(os.path.join(RACINE, "llm_router.py"), encoding="utf-8").read()
    v1 = IK._retirer_blocs(actuel, IK.BLOCS_V2)[0]
    (dossier_bot / "llm_router.py").write_text(v1, encoding="utf-8")            # l'etat du VPS apres la pose de 1 h 50
    (dossier_bot / ".env").write_text("GROQ_KEY=valeur-d-essai\nNVIDIA_KEY=" + CLE + "\n")
    rc, sortie = _lancer(dossier_bot, "etat")
    assert rc == 0 and "llm_router.py : pose." in sortie and "Mise a niveau a faire" in sortie
    rc, sortie = _lancer(dossier_bot)
    assert rc == 0, sortie
    assert "Mise a niveau posee" in sortie and sortie.strip().splitlines()[-1] == "KIMI_POSE : en place."
    assert (dossier_bot / "llm_router.py").read_text(encoding="utf-8") == actuel
    assert (dossier_bot / ".env").read_text() == "GROQ_KEY=valeur-d-essai\nNVIDIA_KEY=" + CLE + "\n"   # .env intact
    rc, sortie = _lancer(dossier_bot, "etat")
    assert "Mise a niveau a faire" not in sortie and "l'acces gratuit de NVIDIA" in sortie
    rc, sortie = _lancer(dossier_bot)
    assert rc == 0 and sortie.strip().splitlines()[-1] == "KIMI_POSE : deja en place."
    rc, sortie = _lancer(dossier_bot, "annuler")
    assert rc == 0 and (dossier_bot / "llm_router.py").read_text(encoding="utf-8") == _avant()


def test_essai_long_et_levee_de_la_mise_de_cote(dossier_bot, faux_nvidia):
    assert _lancer(dossier_bot)[0] == 0
    (dossier_bot / ".env").write_text("GROQ_KEY=valeur-d-essai\nNVIDIA_KEY=" + CLE + "\n")
    quota = dossier_bot / "llm_quota.json"
    jour = time.strftime("%Y-%m-%d", time.gmtime())
    quota.write_text(json.dumps({"jour": jour, "fournisseurs": {
        "nvidia": {"jour": 3, "minute": [], "erreurs": 2, "pause_jusqua": time.time() + 1500},
        "groq": {"jour": 40, "minute": [], "erreurs": 1, "pause_jusqua": time.time() + 900}}}))
    rc, sortie = _lancer(dossier_bot, "etat")
    assert "laisse de cote encore" in sortie

    _Faux.reponses.append((504, "Gateway Timeout"))                              # echec : la mise de cote reste
    rc, sortie = _lancer(dossier_bot, "essai", "long", url=faux_nvidia)
    assert rc == 1 and "Essai long" in sortie and "file d'attente" in sortie
    assert json.loads(quota.read_text())["fournisseurs"]["nvidia"]["pause_jusqua"] > time.time()

    _Faux.reponses.append(REP_OK)                                               # reussite : Kimi revient tout de suite
    rc, sortie = _lancer(dossier_bot, "essai", "long", url=faux_nvidia)
    assert rc == 0 and "sa mise de cote est levee" in sortie and sortie.strip().splitlines()[-1] == "KIMI_ESSAI : il repond."
    q = json.loads(quota.read_text())["fournisseurs"]
    assert q["nvidia"]["pause_jusqua"] == 0 and q["nvidia"]["erreurs"] == 0 and q["nvidia"]["jour"] == 3
    assert q["groq"]["pause_jusqua"] > time.time() and q["groq"]["erreurs"] == 1   # les autres ne sont pas touches
    _Faux.reponses.append(REP_OK)
    rc, sortie = _lancer(dossier_bot, "essai", url=faux_nvidia)
    assert rc == 0 and "mise de cote" not in sortie                               # plus rien a lever


def test_env_pour_source_les_cles_ne_se_croisent_jamais():
    env = "GROQ_KEY=g\nOPENROUTER_KEY=sk-or-essai\nNVIDIA_KEY=" + CLE + "\nNVIDIA_ROLES=decision,chat\n"
    payant, refus = IK.env_pour_source(env, "openrouter")
    assert refus is None
    assert IK.valeur_env(payant, "NVIDIA_KEY") == "sk-or-essai" and IK.valeur_env(payant, "NVIDIA_KEY_GRATUITE") == CLE
    assert IK.valeur_env(payant, "NVIDIA_URL") == IK.URL_OPENROUTER and IK.valeur_env(payant, "NVIDIA_MODEL") == "moonshotai/kimi-k3.1-pro"
    assert IK.valeur_env(payant, "NVIDIA_RPD") == "100" and IK.valeur_env(payant, "NVIDIA_ROLES") == "decision,chat"
    assert IK.source_actuelle(payant) == "openrouter" and IK.source_actuelle(env) == "nvidia"
    assert IK.env_pour_source(payant, "openrouter") == (payant, None)             # deux fois de suite : rien ne bouge
    retour, refus = IK.env_pour_source(payant, "nvidia")
    assert refus is None and sorted(retour.splitlines()) == sorted(env.splitlines())   # tout revient, cle NVIDIA comprise
    assert IK.env_pour_source(env, "nvidia") == (env, None)
    sans, refus = IK.env_pour_source("GROQ_KEY=g\nNVIDIA_KEY=" + CLE + "\n", "openrouter")
    assert sans is None and "aucune cle OpenRouter" in refus
    # sans cle NVIDIA gardee : au retour, la cle OpenRouter ne reste jamais dans NVIDIA_KEY
    payant2, _ = IK.env_pour_source("OPENROUTER_API_KEY=sk-or-essai\n", "openrouter")
    assert "NVIDIA_KEY_GRATUITE" not in payant2
    assert IK.env_pour_source(payant2, "nvidia") == ("OPENROUTER_API_KEY=sk-or-essai\n", None)
    assert IK.source_actuelle("NVIDIA_URL=https://exemple.test/v1\n") == "autre"


def test_installateur_source_openrouter_puis_retour(dossier_bot, faux_nvidia):
    plus = {"KIMI_URL_OPENROUTER": faux_nvidia}
    rc, sortie = _lancer(dossier_bot, "source", "openrouter", plus=plus)
    assert rc == 1 and "n'est pas pose" in sortie
    assert _lancer(dossier_bot)[0] == 0
    depart = (dossier_bot / ".env").read_text()
    rc, sortie = _lancer(dossier_bot, "source", "openrouter", plus=plus)          # pas de cle OpenRouter
    assert rc == 1 and "aucune cle OpenRouter" in sortie and (dossier_bot / ".env").read_text() == depart
    rc, sortie = _lancer(dossier_bot, "source", "ailleurs", plus=plus)
    assert rc == 2 and "Rien n'a ete change." in sortie
    rc, sortie = _lancer(dossier_bot, "source")
    assert rc == 2 and "Usage" in sortie

    depart = depart + "OPENROUTER_KEY=sk-or-essai-sans-aucun-droit\n"
    (dossier_bot / ".env").write_text(depart)
    (dossier_bot / "llm_quota.json").write_text(json.dumps({"jour": time.strftime("%Y-%m-%d", time.gmtime()), "fournisseurs": {
        "nvidia": {"jour": 1, "minute": [], "erreurs": 1, "pause_jusqua": time.time() + 1500}}}))
    _Faux.reponses.append(REP_OK)
    rc, sortie = _lancer(dossier_bot, "source", "openrouter", plus=plus)
    assert rc == 0, sortie
    assert "KIMI_SOURCE : openrouter." in sortie and "payant" in sortie and "100 appels par jour" in sortie
    assert sortie.strip().splitlines()[-1] == "KIMI_ESSAI : il repond." and "sk-or-essai" not in sortie
    recu = _Faux.recus[-1]
    assert recu["autorisation"] == "Bearer sk-or-essai-sans-aucun-droit" and recu["corps"]["model"] == "moonshotai/kimi-k3.1-pro"
    assert json.loads((dossier_bot / "llm_quota.json").read_text())["fournisseurs"]["nvidia"]["pause_jusqua"] == 0
    assert stat.S_IMODE(os.stat(dossier_bot / ".env").st_mode) == 0o600
    rc, sortie = _lancer(dossier_bot, "etat", plus=plus)
    assert "OpenRouter (payant, sur le credit du compte)" in sortie and "sk-or-essai" not in sortie
    rc, sortie = _lancer(dossier_bot, "cle", plus=plus, saisie=CLE + "\n")
    assert rc == 1 and "source gratuit" in sortie and CLE not in (dossier_bot / ".env").read_text()

    _Faux.reponses.append((402, "Insufficient credits"))                         # compte sans credit
    rc, sortie = _lancer(dossier_bot, "essai", plus=plus)
    assert rc == 1 and "demande du credit" in sortie

    rc, sortie = _lancer(dossier_bot, "source", "gratuit", plus=plus)
    assert rc == 0, sortie
    assert sortie.strip().splitlines()[-1] == "KIMI_SOURCE : nvidia." and "installer_kimi.py cle" in sortie
    assert (dossier_bot / ".env").read_text() == depart                          # .env revenu a l'identique


# ------------------------------------------------------------------ 27/12, 2 h 30 : « desinstaller et trouver une autre IA »
def test_env_pour_une_autre_ia_et_retour_a_kimi():
    env = "GROQ_KEY=g\nOPENROUTER_KEY=sk-or-essai\nNVIDIA_KEY=" + CLE + "\nNVIDIA_ROLES=decision,chat\n"
    glm, refus = IK.env_pour_source(env, "openrouter", IK.IAS["glm"]["modele"], IK.IAS["glm"]["appels_jour"])
    assert refus is None
    assert IK.valeur_env(glm, "NVIDIA_MODEL") == "z-ai/glm-5.3:free" and IK.valeur_env(glm, "NVIDIA_RPD") == "30"
    assert IK.valeur_env(glm, "NVIDIA_KEY") == "sk-or-essai" and IK.valeur_env(glm, "NVIDIA_KEY_GRATUITE") == CLE
    assert IK.nom_ia(glm) == "GLM 5.3" and IK.nom_ia(env) == "Kimi" and IK.modele_gratuit(glm) and not IK.modele_gratuit(env)
    assert IK.nom_ia("NVIDIA_MODEL=autre/modele\n") == "autre/modele"
    payant, _ = IK.env_pour_source(glm, "openrouter")                              # de GLM gratuit vers Kimi payant
    assert IK.valeur_env(payant, "NVIDIA_MODEL") == "moonshotai/kimi-k3.1-pro" and IK.valeur_env(payant, "NVIDIA_RPD") == "100"
    assert IK.valeur_env(payant, "NVIDIA_KEY_GRATUITE") == CLE                     # la cle NVIDIA gardee n'est pas ecrasee
    retour, _ = IK.env_pour_source(glm, "nvidia")
    assert sorted(retour.splitlines()) == sorted(env.splitlines())                  # retour a Kimi : tout revient


def test_installateur_modele_glm_remplace_kimi_puis_retour(dossier_bot, faux_nvidia):
    plus = {"KIMI_URL_OPENROUTER": faux_nvidia}
    rc, sortie = _lancer(dossier_bot, "modele", "glm", plus=plus)
    assert rc == 1 and "n'est pas pose" in sortie
    assert _lancer(dossier_bot)[0] == 0
    rc, sortie = _lancer(dossier_bot, "modele", "autre", plus=plus)
    assert rc == 2 and "glm, kimi" in sortie and "Rien n'a ete change." in sortie
    rc, sortie = _lancer(dossier_bot, "modele")
    assert rc == 2 and "Usage" in sortie
    rc, sortie = _lancer(dossier_bot, "modele", "glm", plus=plus)                  # pas de cle OpenRouter
    assert rc == 1 and "aucune cle OpenRouter" in sortie

    depart = "GROQ_KEY=valeur-d-essai\nOPENROUTER_KEY=sk-or-essai-sans-aucun-droit\nNVIDIA_KEY=" + CLE + "\nNVIDIA_ROLES=aucun\n"
    (dossier_bot / ".env").write_text(depart)                                      # l'etat du VPS : cle NVIDIA rangee, Kimi coupe ou non
    (dossier_bot / "llm_quota.json").write_text(json.dumps({"jour": time.strftime("%Y-%m-%d", time.gmtime()), "fournisseurs": {
        "nvidia": {"jour": 2, "minute": [], "erreurs": 2, "pause_jusqua": time.time() + 1500}}}))
    _Faux.reponses.append(REP_OK)
    rc, sortie = _lancer(dossier_bot, "modele", "glm", plus=plus)
    assert rc == 0, sortie
    assert "IA_MODELE : GLM 5.3." in sortie and "Kimi n'est plus consulte" in sortie and "gratuit" in sortie and "30 par jour" in sortie
    assert sortie.strip().splitlines()[-1] == "KIMI_ESSAI : il repond." and "Reponse recue de z-ai/glm-5.3:free" in sortie
    assert "sk-or-essai" not in sortie and CLE not in sortie
    recu = _Faux.recus[-1]
    assert recu["autorisation"] == "Bearer sk-or-essai-sans-aucun-droit"            # la cle NVIDIA ne part jamais chez OpenRouter
    assert recu["corps"]["model"] == "z-ai/glm-5.3:free" and recu["corps"]["reasoning_effort"] == "low"
    env = (dossier_bot / ".env").read_text()
    assert IK.valeur_env(env, "NVIDIA_ROLES") == "decision" and IK.valeur_env(env, "NVIDIA_KEY_GRATUITE") == CLE
    assert json.loads((dossier_bot / "llm_quota.json").read_text())["fournisseurs"]["nvidia"]["pause_jusqua"] == 0

    # le routeur, relance sur ce dossier : GLM 5.3 en tete pour l'analyste seulement, 30 appels par jour au plus,
    # et l'avocat du diable evite OpenRouter (regle du cerveau : jamais la meme maison que l'analyste)
    code = ("import llm_router as r; print(r.NVIDIA_MODELE, r.ORDRE['decision'][0], 'nvidia' in r.ORDRE['chat'], "
            "'nvidia' in r.ORDRE['critique'], r.LIMITES['nvidia'][1], r.fournisseur_de(r.NVIDIA_MODELE))")
    env_p = {k: v for k, v in os.environ.items() if not k.startswith("NVIDIA_")}
    r = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(dossier_bot), capture_output=True, text=True, env=env_p)
    assert r.stdout.split() == ["z-ai/glm-5.3:free", "nvidia", "False", "False", "30", "openrouter"], r.stdout + r.stderr

    rc, sortie = _lancer(dossier_bot, "etat", plus=plus)
    assert "GLM 5.3 passe par : OpenRouter (gratuit, 50 appels par jour au plus pour tout le compte)." in sortie
    assert "GLM 5.3 passe en premier pour : l'analyste du cerveau." in sortie and "sk-or-essai" not in sortie
    assert "Carnet de GLM 5.3 sur ce VPS : 1 reponses gardees" in sortie
    rc, sortie = _lancer(dossier_bot, plus=plus)                                   # relancer la pose : rien ne bouge
    assert rc == 0 and "IA branchee : GLM 5.3." in sortie and "KIMI_POSE : deja en place." in sortie
    rc, sortie = _lancer(dossier_bot, "partout", plus=plus)
    assert rc == 0 and "peut vider ce quota" in sortie
    assert _lancer(dossier_bot, "analyste", plus=plus)[0] == 0

    _Faux.reponses.append((429, "Rate limit exceeded: free-models-per-day"))
    rc, sortie = _lancer(dossier_bot, "essai", plus=plus)
    assert rc == 1 and "50 par jour" in sortie and "sans reponse de GLM 5.3" in sortie

    _Faux.reponses.append((403, "Authorization failed"))                           # retour a Kimi : vers l'adresse de NVIDIA
    rc, sortie = _lancer(dossier_bot, "modele", "kimi", url=None, plus=plus)
    assert "KIMI_SOURCE : nvidia." in sortie
    env = (dossier_bot / ".env").read_text()
    assert IK.valeur_env(env, "NVIDIA_KEY") == CLE and IK.valeur_env(env, "NVIDIA_MODEL") is None and "NVIDIA_KEY_GRATUITE" not in env
