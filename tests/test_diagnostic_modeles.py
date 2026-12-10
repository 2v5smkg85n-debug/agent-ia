"""Tests hors ligne du 10/12/2026 : diagnostic_modeles.py relit les echecs du routeur des modeles sans jamais afficher
une cle, sans rien ecrire et, en mode « journal », sans aucun appel vers l'exterieur."""
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import diagnostic_modeles as DM  # noqa: E402

FAUSSE = "fausse" + "-valeur-" + "de-test-0001"            # valeur factice, sans forme de vraie cle
JOURNAL = (
    "2026-12-10 16:18:21 groq echec (decision, 16171 car.): HTTP 413: {\"error\":{\"message\":\"Request too large\"}}\n"
    "2026-12-10 16:18:33 gemini echec (decision, 16171 car.): HTTP 404: {\n"
    "  \"error\": {\n"
    "    \"code\": 404,\n"
    "    \"message\": \"modele introuvable, url https://exemple.invalid/v1?key=" + FAUSSE + "\",\n"
    "    \"status\": \"NOT_FOUND\"\n"
    "2026-12-10 16:21:34 local echec (decision, 16171 car.): HTTPConnectionPool(host='localhost', port=11434): Read timed out. (read timeout=180)\n"
    "2026-12-10 16:22:00 une ligne qui n'est pas un echec\n"
)


def test_propre_masque_les_cles_sous_toutes_leurs_formes():
    assert FAUSSE not in DM.propre("refus pour " + FAUSSE, [FAUSSE])
    assert DM.propre("GET /v1/x?key=abc123&alt=json") == "GET /v1/x?key=***&alt=json"
    assert "abcdef" not in DM.propre("Authorization: Bearer abcdef.ghi") and "ghi" not in DM.propre("Authorization: Bearer abcdef.ghi")
    assert "abc123" not in DM.propre('{"api_key": "abc123", "autre": 1}') and "autre" in DM.propre('{"api_key": "abc123", "autre": 1}')
    assert DM.propre("Limit 8000, Requested 9120 tokens per minute (TPM), max_tokens: 500") == "Limit 8000, Requested 9120 tokens per minute (TPM), max_tokens: 500"
    assert "abcdef" not in DM.propre("en-tete Bearer abcdef-123")
    longue = "A1b2" * 9
    assert longue not in DM.propre("jeton " + longue + " refuse") and "refuse" in DM.propre("jeton " + longue + " refuse")
    for prefixe in ("gsk_", "sk-or-", "AIza"):
        assert "Zz9Yy8Xx7" not in DM.propre("cle " + prefixe + "Zz9Yy8Xx7 invalide")
    assert DM.propre("a\n  b\n\tc") == "a b c" and len(DM.propre("x" * 20 + " " + "y " * 400)) <= 261


def test_propre_garde_ce_qui_sert_a_comprendre():
    t = DM.propre('HTTP 404: {"error":{"message":"The model `openai/gpt-oss-120b` does not exist","code":"model_not_found"}}')
    assert "HTTP 404" in t and "openai/gpt-oss-120b" in t and "model_not_found" in t
    assert "nvidia/nemotron-3-ultra-550b-a55b:free" in DM.propre("No endpoints found for nvidia/nemotron-3-ultra-550b-a55b:free")


def test_secrets_ne_retient_que_les_noms_de_cles(tmp_path):
    p = tmp_path / ".env"
    p.write_text("GROQ_KEY=" + FAUSSE + "\nexport TELEGRAM_TOKEN='jeton-factice-42'\nGROQ_MODEL=openai/gpt-oss-120b\nPORTE_AUTO=1\n# X_KEY=non\n")
    env = DM.lire_env(str(p))
    assert env["GROQ_MODEL"] == "openai/gpt-oss-120b" and env["TELEGRAM_TOKEN"] == "jeton-factice-42" and "X_KEY" not in env
    s = DM.secrets(env)
    assert FAUSSE in s and "jeton-factice-42" in s and "openai/gpt-oss-120b" not in s and "1" not in s


def test_lire_journal_recolle_les_messages_sur_plusieurs_lignes(tmp_path):
    p = tmp_path / "llm_router.log"
    p.write_text(JOURNAL)
    e = DM.lire_journal(str(p))
    assert [(x["fournisseur"], x["role"], x["taille"]) for x in e] == [("groq", "decision", 16171), ("gemini", "decision", 16171), ("local", "decision", 16171)]
    assert [DM.code_http(x["message"]) for x in e] == ["413", "404", "delai"]
    assert "NOT_FOUND" in e[1]["message"] and FAUSSE in e[1]["message"]            # brut : la cle y est encore
    assert FAUSSE not in DM.propre(e[1]["message"]) and "NOT_FOUND" in DM.propre(e[1]["message"], longueur=400)
    assert DM.lire_journal(str(tmp_path / "absent.log")) is None


def test_derniere_reponse_d_un_modele(tmp_path):
    p = tmp_path / "journal_decisions.json"
    p.write_text(json.dumps({"decisions": [
        {"date": "2026-11-02 10:00", "action": "RIEN", "etape": "analyste", "modele": "openai/gpt-oss-120b"},
        {"date": "2026-12-10 15:51", "action": "RIEN", "etape": "preselection"}]}))
    x, n, debut = DM.derniere_reponse(str(p))
    assert x["date"] == "2026-11-02 10:00" and n == 2 and debut == "2026-11-02 10:00"
    assert DM.derniere_reponse(str(tmp_path / "absent.json")) == (None, 0, None)


def _etat(d):
    return sorted((os.path.relpath(os.path.join(r, f), d), os.path.getsize(os.path.join(r, f)), os.path.getmtime(os.path.join(r, f)))
                  for r, _, fs in os.walk(d) for f in fs if "__pycache__" not in r)


def test_mode_journal_n_ecrit_rien_et_n_affiche_aucune_cle(tmp_path):
    for f in ("diagnostic_modeles.py", "llm_router.py", "config_env.py"):
        shutil.copy(os.path.join(RACINE, f), tmp_path / f)
    (tmp_path / ".env").write_text("GROQ_KEY=" + FAUSSE + "\nGEMINI_KEY=" + FAUSSE + "\nGROQ_MODEL=modele-de-test\nLLM_LIBRE=0\n")
    (tmp_path / "llm_router.log").write_text(JOURNAL)
    avant = _etat(tmp_path)
    env = {k: v for k, v in os.environ.items() if not DM.NOM_SECRET.search(k) and k not in DM.REGLAGES and k != "CIBLE"}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    r = subprocess.run([sys.executable, str(tmp_path / "diagnostic_modeles.py"), "journal"], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert FAUSSE not in r.stdout and FAUSSE not in r.stderr
    assert "3 echec(s)" in r.stdout and "HTTP 413" in r.stdout and "NOT_FOUND" in r.stdout and "Read timed out" in r.stdout
    assert "modele modele-de-test" in r.stdout and "cle=oui" in r.stdout and "COUPES" in r.stdout
    assert "essais reels non faits" in r.stdout and "Petit essai" not in r.stdout
    assert _etat(tmp_path) == avant                                   # lecture seule : aucun fichier cree ni modifie


def test_essais_passent_par_le_nettoyage_et_ne_comptent_pas_dans_les_quotas(tmp_path, monkeypatch):
    class Faux:
        GROQ_URL = OPENROUTER_URL = "https://exemple.invalid"
        GROQ_MODELE, GEMINI_MODELE, MODELE_LOCAL = "g", "gm", "loc"
        OPENROUTER_MODELES = ["a:free", "b:free"]
        LIBRES = {"llm7": ("https://exemple.invalid", "d", True)}
        notes = []

        @staticmethod
        def cle_groq():
            return FAUSSE

        cle_openrouter = cle_gemini = cle_groq

        @staticmethod
        def _openai_compatible(url, cle, modele, prompt, json_mode, temperature, max_tokens, timeout, extra=None):
            if modele == "a:free":
                raise RuntimeError("HTTP 401: cle " + FAUSSE + " refusee")
            return '{"ok": true, "calcul": 391}', 10

        @staticmethod
        def _gemini(prompt, json_mode, temperature, max_tokens):
            return ('{"calcul": 12}', 5), "gm"

        @staticmethod
        def _local(prompt, json_mode, temperature, max_tokens, modele, timeout):
            raise RuntimeError("Read timed out")

        @staticmethod
        def _noter(*a, **k):
            Faux.notes.append(a)

    res = DM.essais(Faux, [FAUSSE])
    d = {n: (ok, t) for n, ok, t in res}
    assert [n for n, _, _ in res] == ["groq g", "openrouter a:free", "openrouter b:free", "gemini gm", "llm7 d", "local loc"]
    assert d["groq g"][0] and d["openrouter b:free"][0] and d["llm7 d"][0]
    assert not d["openrouter a:free"][0] and "HTTP 401" in d["openrouter a:free"][1] and FAUSSE not in d["openrouter a:free"][1]
    assert not d["gemini gm"][0] and "INATTENDUE" in d["gemini gm"][1]
    assert not d["local loc"][0] and "Read timed out" in d["local loc"][1]
    assert Faux.notes == []


def test_question_longue_modele_par_modele(tmp_path, monkeypatch, capsys):
    """Le mode « long » dit, pour Groq et pour chaque modele OpenRouter : lisible, vide (et pourquoi), ou refuse."""
    import requests

    class Rep:
        def __init__(self, code, corps):
            self.status_code, self.text = code, corps if isinstance(corps, str) else json.dumps(corps)

        def json(self):
            return json.loads(self.text)

    vus = []

    def post(url, headers=None, json=None, timeout=None):
        vus.append((url, headers, json))
        m = json["model"]
        if m == "modele-vide":
            return Rep(200, {"choices": [{"message": {"content": ""}, "finish_reason": "length"}],
                             "usage": {"prompt_tokens": 6000, "completion_tokens": 1200, "completion_tokens_details": {"reasoning_tokens": 1200}}})
        if m == "modele-refuse":
            return Rep(429, '{"error": {"message": "limite", "cle": "Bearer ' + FAUSSE + '"}}')
        return Rep(200, {"choices": [{"message": {"content": '{"action": "RIEN"}'}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 6000, "completion_tokens": 90}})
    monkeypatch.setattr(requests, "post", post)

    class LR:
        MARGE_REFLEXION, GROQ_EFFORT = 700, "low"
        GROQ_URL, GROQ_MODELE = "https://groq.invalid", "openai/gpt-oss-120b"
        OPENROUTER_URL, OPENROUTER_MODELES = "https://openrouter.invalid", ["modele-vide", "modele-refuse"]
        cle_groq = staticmethod(lambda: FAUSSE)
        cle_openrouter = staticmethod(lambda: FAUSSE)
    q = DM.question_longue()
    assert 14000 < len(q) < 16500
    res = DM.section_longue(LR, [FAUSSE])
    sortie = capsys.readouterr().out
    assert FAUSSE not in sortie
    assert [ok for _, ok, _ in res] == [True, False, False]
    assert "REPOND, JSON lisible" in res[0][2] and "arret : stop" in res[0][2]
    assert "REPONSE VIDE" in res[1][2] and "arret : length" in res[1][2] and "dont 1200 de reflexion" in res[1][2] and "place accordee : 1200" in res[1][2]
    assert "HTTP 429" in res[2][2]
    groq = [v for v in vus if v[0] == LR.GROQ_URL][0][2]
    assert groq["reasoning_effort"] == "low" and groq["max_tokens"] == 1200 and groq["response_format"] == {"type": "json_object"}
    assert all("reasoning_effort" not in v[2] and "reasoning" not in v[2] for v in vus if v[0] == LR.OPENROUTER_URL)
    LR._reflexion_openrouter = staticmethod(lambda: {"reasoning": {"enabled": False}})       # le routeur repare : meme reglage que lui
    del vus[:]
    DM.section_longue(LR, [FAUSSE])
    assert all(v[2]["reasoning"] == {"enabled": False} for v in vus if v[0] == LR.OPENROUTER_URL)
    assert all("reasoning" not in v[2] for v in vus if v[0] == LR.GROQ_URL)


def test_journal_garde_le_detail_de_chaque_modele(tmp_path, monkeypatch, capsys):
    detail = " | ".join("modele-%d:free : HTTP 429: limite atteinte pour ce modele gratuit" % i for i in range(3))
    (tmp_path / "llm_router.log").write_text("2026-12-10 17:48:39 openrouter echec (critique, 3000 car.): aucun modele OpenRouter n'a repondu (HTTP 404: absent) | " + detail + "\n")
    monkeypatch.setattr(DM, "JOURNAL", str(tmp_path / "llm_router.log"))
    DM.section_journal([])
    sortie = capsys.readouterr().out
    assert all("modele-%d:free" % i in sortie for i in range(3))
