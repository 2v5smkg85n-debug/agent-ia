"""Tests hors ligne du 10/12/2026 : le routeur des modeles repare (Groq qui n'avait plus la place de repondre,
OpenRouter dont les echecs restaient muets, Gemini refuse par adresse), et l'installeur qui pose cette reparation."""
import glob
import json
import os
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import llm_router as lr  # noqa: E402
import reparer_modeles as RM  # noqa: E402


def _nouveau():
    with open(os.path.join(RACINE, "llm_router.py"), encoding="utf-8") as f:
        return f.read()


def _defaire(texte, blocs):
    for ancien, nouveau in reversed(blocs):
        assert texte.count(nouveau) == 1
        texte = texte.replace(nouveau, ancien)
    return texte


def _premiere():
    """Le routeur apres la premiere reparation seulement (celui du VPS le 10/12 a 17:27 UTC)."""
    return _defaire(_nouveau(), RM.BLOCS2)


def _ancien():
    """Le routeur d'avant les deux reparations, retrouve en defaisant chaque bloc."""
    return _defaire(_premiere(), RM.BLOCS)


class Rep:
    def __init__(self, code, corps):
        self.status_code = code
        self.text = corps if isinstance(corps, str) else json.dumps(corps)

    def json(self):
        return json.loads(self.text)


def _bon(texte):
    return Rep(200, {"choices": [{"message": {"content": texte}}], "usage": {"total_tokens": 10}})


@pytest.fixture
def routeur(tmp_path, monkeypatch):
    """Le routeur dans un dossier vide, avec deux cles d'essai et un reseau simule : (vus, file)."""
    monkeypatch.setattr(lr, "DOSSIER", str(tmp_path))
    monkeypatch.setattr(lr, "FICHIER_QUOTA", str(tmp_path / "llm_quota.json"))
    monkeypatch.setattr(lr, "LIBRE_ACTIF", False)
    monkeypatch.setattr(lr, "ORDRE", {"decision": ["groq", "openrouter", "gemini"]})
    for nom in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(nom, raising=False)
    monkeypatch.setenv("GROQ_KEY", "valeur-d-essai")
    monkeypatch.setenv("OPENROUTER_KEY", "valeur-d-essai")
    monkeypatch.setenv("GEMINI_KEY", "valeur-d-essai")
    vus, file = [], []

    def post(url, headers=None, json=None, timeout=None):
        vus.append((url, json))
        return file.pop(0)
    monkeypatch.setattr(lr.requests, "post", post)
    return vus, file


REFUS = {"error": {"message": "Failed to validate JSON.", "code": "json_validate_failed", "failed_generation": '{"action": "RI'}}


def test_groq_recoit_moins_de_reflexion_et_plus_de_place(routeur):
    vus, file = routeur
    file[:] = [_bon('{"action": "RIEN"}')]
    (texte, _), modele = lr._groq("q", True, 0.2, 500)
    demande = vus[-1][1]
    assert texte == '{"action": "RIEN"}' and modele == lr.GROQ_MODELE
    assert demande["max_tokens"] == 500 + lr.MARGE_REFLEXION and demande["reasoning_effort"] == "low"
    assert demande["response_format"] == {"type": "json_object"}


def test_groq_refus_json_rattrape_par_ce_que_le_modele_a_ecrit(routeur):
    vus, file = routeur
    refus = json.loads(json.dumps(REFUS))
    refus["error"]["failed_generation"] = 'Voici ma reponse : {"action": "RIEN", "raison": "marche en baisse"} merci'
    file[:] = [Rep(400, refus)]
    (texte, _), _ = lr._groq("q", True, 0.2, 500)
    assert json.loads(texte) == {"action": "RIEN", "raison": "marche en baisse"} and len(vus) == 1


def test_groq_refus_json_une_seule_nouvelle_tentative_sans_mode_strict(routeur):
    vus, file = routeur
    file[:] = [Rep(400, REFUS), _bon('{"action": "ACHAT"}')]
    (texte, _), _ = lr._groq("q", True, 0.2, 500)
    assert texte == '{"action": "ACHAT"}' and len(vus) == 2
    assert "response_format" in vus[0][1] and "response_format" not in vus[1][1]


def test_groq_double_echec_reste_un_400_sans_pause(routeur):
    vus, file = routeur
    file[:] = [Rep(400, REFUS), Rep(429, "trop de demandes")]
    with pytest.raises(lr.ErreurDetail) as e:
        lr._groq("q", True, 0.2, 500)
    assert "json_validate_failed" in str(e.value) and "429" not in str(e.value)
    assert "ecrit par le modele" in e.value.detail and len(vus) == 2


def test_groq_demande_trop_grosse_refaite_sans_la_place_en_plus(routeur):
    vus, file = routeur
    file[:] = [Rep(413, "Request too large"), _bon('{"action": "RIEN"}')]
    (texte, _), _ = lr._groq("q", True, 0.2, 500)
    assert texte == '{"action": "RIEN"}' and [v[1]["max_tokens"] for v in vus] == [500 + lr.MARGE_REFLEXION, 500]


def test_groq_autre_refus_non_rattrape(routeur):
    vus, file = routeur
    file[:] = [Rep(401, "cle refusee")]
    with pytest.raises(lr.ErreurHTTP) as e:
        lr._groq("q", True, 0.2, 500)
    assert e.value.code == 401 and len(vus) == 1


def test_openrouter_reponse_vide_passe_au_suivant(routeur):
    vus, file = routeur
    file[:] = [_bon(""), _bon('{"action": "RIEN"}')]
    (texte, _), modele = lr._openrouter("q", True, 0.2, 500)
    assert texte == '{"action": "RIEN"}' and modele == lr.OPENROUTER_MODELES[1]
    assert vus[0][1]["max_tokens"] == 500 + lr.MARGE_REFLEXION


def test_openrouter_demande_sans_reflexion(routeur, monkeypatch):
    """Mesure du 10/12 sur le VPS : les modeles Nemotron depensaient toute la place en reflexion et ne redigeaient rien."""
    vus, file = routeur
    file[:] = [_bon('{"action": "RIEN"}')]
    lr._openrouter("q", True, 0.2, 500)
    assert vus[-1][1]["reasoning"] == {"enabled": False}
    monkeypatch.setattr(lr, "OPENROUTER_REFLEXION", "low")
    file[:] = [_bon('{"action": "RIEN"}')]
    lr._openrouter("q", True, 0.2, 500)
    assert vus[-1][1]["reasoning"] == {"effort": "low"}
    monkeypatch.setattr(lr, "OPENROUTER_REFLEXION", "")
    file[:] = [_bon('{"action": "RIEN"}')]
    lr._openrouter("q", True, 0.2, 500)
    assert "reasoning" not in vus[-1][1]


def test_openrouter_reglage_de_reflexion_refuse_meme_demande_sans_lui(routeur):
    vus, file = routeur
    file[:] = [Rep(400, "reasoning non accepte"), _bon('{"action": "RIEN"}')]
    (texte, _), modele = lr._openrouter("q", True, 0.2, 500)
    assert texte == '{"action": "RIEN"}' and modele == lr.OPENROUTER_MODELES[0] and len(vus) == 2
    assert "reasoning" in vus[0][1] and "reasoning" not in vus[1][1]
    assert vus[0][1]["max_tokens"] == vus[1][1]["max_tokens"]
    file[:] = [Rep(429, "limite"), _bon('{"action": "RIEN"}')]             # un autre refus : pas de seconde demande au meme modele
    (texte, _), modele = lr._openrouter("q", True, 0.2, 500)
    assert modele == lr.OPENROUTER_MODELES[1] and len(vus) == 4


def test_openrouter_le_modele_devenu_payant_n_est_plus_dans_la_liste():
    assert len(lr.OPENROUTER_MODELES) == 4 and all(m.endswith(":free") for m in lr.OPENROUTER_MODELES)
    assert not any("nemotron-3-super-120b" in m for m in lr.OPENROUTER_MODELES)


def test_openrouter_echec_general_le_detail_nomme_chaque_modele(routeur):
    vus, file = routeur
    file[:] = [Rep(429, "limite"), _bon(""), Rep(503, "panne"), Rep(404, "absent")]
    with pytest.raises(lr.ErreurDetail) as e:
        lr._openrouter("q", True, 0.2, 500)
    assert "HTTP 404" in str(e.value) and "429" not in str(e.value)      # seule la derniere erreur decide d'une pause
    assert all(m in e.value.detail for m in lr.OPENROUTER_MODELES) and "reponse vide" in e.value.detail


def test_appeler_journal_avec_detail_et_pause_gemini_par_adresse(routeur, tmp_path):
    vus, file = routeur
    lieu = {"error": {"code": 400, "message": "User location is not supported for the API use.", "status": "FAILED_PRECONDITION"}}
    file[:] = [Rep(400, REFUS), Rep(400, REFUS), Rep(404, "a"), Rep(404, "b"), Rep(404, "c"), Rep(404, "d"), Rep(400, lieu)]
    assert lr.appeler("q", role="decision", max_tokens=500) == (None, None)
    journal = (tmp_path / "llm_router.log").read_text()
    assert "groq echec (decision, 1 car.): HTTP 400 json_validate_failed" in journal and "ecrit par le modele" in journal
    assert all(m in journal for m in lr.OPENROUTER_MODELES)
    assert "valeur-d-essai" not in journal
    q = lr.quotas()["fournisseurs"]
    assert q["gemini"]["pause_min"] >= 350 and q["groq"]["pause_min"] == 0 and q["openrouter"]["pause_min"] == 0
    avant = len(vus)
    file[:] = [_bon('{"action": "RIEN"}')]
    assert lr.appeler("q", role="decision", max_tokens=500)[0] == '{"action": "RIEN"}'
    assert len(vus) == avant + 1                                           # Groq repond ; Gemini en pause n'est pas rappele


def test_json_lisible():
    assert lr._json_lisible('x {"a": 1} y') == '{"a": 1}'
    assert lr._json_lisible('{"a": ') is None and lr._json_lisible(None) is None and lr._json_lisible("[1]") is None


# ------------------------------------------------------------------ l'installeur
def test_corriger_pose_deja_et_fichier_inconnu():
    ancien, premiere, nouveau = _ancien(), _premiere(), _nouveau()
    assert RM.MARQUE not in ancien and RM.MARQUE in premiere and RM.MARQUE2 not in premiere
    assert RM.corriger(ancien) == (nouveau, "pose")
    assert RM.corriger(premiere) == (nouveau, "pose")                     # la premiere reparation est en place : seule la deuxieme est posee
    assert RM.corriger(nouveau) == (nouveau, "deja")
    bizarre = premiere.replace("mt, 60,", "mt, 61,")
    assert RM.corriger(bizarre)[0] == bizarre and "bloc attendu n° 2-" in RM.corriger(bizarre)[1]
    modifie = ancien.replace("max_tokens, 40), GROQ_MODELE", "max_tokens, 41), GROQ_MODELE")
    texte, etat = RM.corriger(modifie)
    assert texte == modifie and "bloc attendu" in etat


def test_essai_sans_reseau_du_routeur_corrige():
    assert RM._essai(_nouveau()) is None
    assert RM._essai(_ancien()) is not None                # l'ancien routeur ne passe pas l'essai
    assert RM._essai(_premiere()) is not None              # ni celui de la premiere reparation seule
    assert "ne se compile pas" in RM._essai("def (")


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    """Un dossier de bot avec l'ancien routeur, sans service ni reseau."""
    for f in glob.glob(os.path.join(RACINE, "*.py")):
        shutil.copy2(f, tmp_path)
    (tmp_path / "llm_router.py").write_text(_ancien(), encoding="utf-8")
    monkeypatch.setattr(RM, "RACINE", str(tmp_path))
    monkeypatch.setattr(RM, "MODULE", str(tmp_path / "llm_router.py"))
    monkeypatch.setattr(RM, "DOSSIER_SAUVEGARDE", str(tmp_path / "sauvegardes" / "reparer_modeles"))
    monkeypatch.setenv("SANS_REDEMARRAGE", "1")
    monkeypatch.setenv("SANS_ESSAI", "1")
    return tmp_path


def test_installer_puis_annuler(dossier, capsys):
    assert RM.etat() == 1
    assert RM.installer() == 0
    sortie = capsys.readouterr().out
    assert "REPARER_MODELES_POSE" in sortie and "Vraie question sautee" in sortie
    assert (dossier / "llm_router.py").read_text(encoding="utf-8") == _nouveau()
    assert (dossier / "sauvegardes" / "reparer_modeles" / "llm_router.py").read_text(encoding="utf-8") == _ancien()
    assert not list(dossier.glob("*.essai_reparer_modeles.py"))
    assert RM.etat() == 0
    assert RM.installer() == 0 and "deja en place" in capsys.readouterr().out
    assert RM.annuler() == 0
    assert (dossier / "llm_router.py").read_text(encoding="utf-8") == _ancien()
    assert "REPARER_MODELES_ANNULE" in capsys.readouterr().out


def test_installer_refuse_un_fichier_inconnu(dossier, capsys):
    modifie = _ancien() + "\n# modification locale\n"
    modifie = modifie.replace("max_tokens, 40), GROQ_MODELE", "max_tokens, 41), GROQ_MODELE")
    (dossier / "llm_router.py").write_text(modifie, encoding="utf-8")
    assert RM.installer() == 1
    sortie = capsys.readouterr().out
    assert "Rien n'a ete change" in sortie and "Empreinte sha256" in sortie
    assert (dossier / "llm_router.py").read_text(encoding="utf-8") == modifie
    assert not (dossier / "sauvegardes").exists()


def test_installer_retour_arriere_si_le_routeur_ne_se_charge_pas(dossier, capsys):
    os.remove(dossier / "cerveau.py")                      # le controle de chargement dans le dossier du bot echoue
    assert RM.installer() == 1
    assert "RETOUR ARRIERE" in capsys.readouterr().out
    assert (dossier / "llm_router.py").read_text(encoding="utf-8") == _ancien()


def test_annuler_sans_sauvegarde(dossier, capsys):
    assert RM.annuler() == 0 and "Rien a annuler" in capsys.readouterr().out
    assert (dossier / "llm_router.py").read_text(encoding="utf-8") == _ancien()


def test_installer_par_dessus_la_premiere_reparation_puis_annuler(dossier, capsys):
    """Le cas du VPS le 10/12 au soir : la premiere reparation est posee, seule la deuxieme s'ajoute."""
    (dossier / "llm_router.py").write_text(_premiere(), encoding="utf-8")
    assert RM.etat() == 1 and "premiere reparation" in capsys.readouterr().out
    assert RM.installer() == 0
    assert "REPARER_MODELES_POSE" in capsys.readouterr().out
    assert (dossier / "llm_router.py").read_text(encoding="utf-8") == _nouveau()
    assert (dossier / "sauvegardes" / "reparer_modeles" / "llm_router.py").read_text(encoding="utf-8") == _premiere()
    assert RM.annuler() == 0
    assert (dossier / "llm_router.py").read_text(encoding="utf-8") == _premiere()      # retour a la premiere reparation
