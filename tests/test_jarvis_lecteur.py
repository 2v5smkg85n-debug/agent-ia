"""Tests hors ligne du 29/12/2026 : Jarvis lecteur d'actualite (jarvis_lecteur.py) et son installateur.
Aucun appel reseau : Jarvis est remplace par une fonction, le cerveau par ses fonctions simulees."""
import importlib.util
import json
import os
import re
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import installer_jarvis_lecteur as INST  # noqa: E402
import jarvis_lecteur as JL  # noqa: E402

UNIV = {"BTC": ["Bitcoin"], "ETH": ["Ethereum", "Ether"], "SOL": ["Solana"], "NEAR": ["NEAR"], "AVAX": ["Avalanche"],
        "LINK": ["Chainlink"], "OP": ["Optimism"], "AI": [], "ZRO": [], "XRP": ["XRP", "Ripple"]}


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    for nom in ("NOTES", "REGLAGE", "CARNET", "ENV"):
        monkeypatch.setattr(JL, nom, str(tmp_path / os.path.basename(getattr(JL, nom))))
    monkeypatch.delenv("JARVIS_LECTEUR", raising=False)
    monkeypatch.delenv("JARVIS_LECTEUR_MAX", raising=False)
    monkeypatch.delenv("JARVIS_LECTEUR_LECTURES", raising=False)
    monkeypatch.setattr(JL, "univers", lambda: UNIV)
    return tmp_path


def _jarvis(regle):
    """Faux Jarvis : regle(question) -> texte de reponse (ou None = panne). Rend (poster, questions vues)."""
    vus = []

    def poster(url, corps, delai):
        vus.append(corps)
        r = regle(corps["messages"][-1]["content"])
        if r is None:
            raise OSError("pas de reponse")
        return {"choices": [{"message": {"content": r}}]}
    return poster, vus


def _bon(question):
    q = question.lower()
    if "skiers" in q or ("miners near" in q and "(near)" in q):
        return "CONCERNE: NON\nVERDICT: NEUTRE\nRAISON: autre sujet"
    if any(k in q for k in ("drops its lawsuit", "approved", "completes", "dismisses", "adds polkadot", "inflows")):
        return "CONCERNE: OUI\nVERDICT: FAVORABLE\nRAISON: bonne nouvelle"
    if any(k in q for k in ("halted", "delist", "drained", "wallet bug", "unlocks one billion", "hack")):
        return "CONCERNE: OUI\nVERDICT: DEFAVORABLE\nRAISON: mauvaise nouvelle"
    return "CONCERNE: OUI\nVERDICT: NEUTRE\nRAISON: rien de net"


# ------------------------------------------------------------------ recherche des cryptos dans un titre
@pytest.mark.parametrize("titre, attendu", [
    ("Bitcoin miners near record revenue as hashrate climbs", ["BTC"]),            # « near » n'est pas NEAR
    ("NEAR Protocol ships sharding upgrade", ["NEAR"]),
    ("Solana and Ethereum ETFs see inflows", ["SOL", "ETH"]),
    ("How AI agents link to DeFi", []),                                            # AI = mot courant, link en minuscules
    ("$AI token doubles in a day", ["AI"]),                                        # avec le dollar, c'est bien le jeton
    ("ZRO jumps after listing", ["ZRO"]),
    ("Nothing to see here", []),
    ("Ripple, Solana, Bitcoin and Ethereum all rally", ["XRP", "SOL"]),            # deux cryptos au plus par titre
    ("the optimism of traders returns", []),                                      # minuscules : pas Optimism
    ("OP Stack gains users", []),                                                 # sigle de 2 lettres : jamais seul
])
def test_cryptos_citees(titre, attendu):
    assert JL.cryptos_citees(titre, UNIV) == attendu


def test_propre_retire_ce_qui_casse_un_prompt():
    t = JL.propre('Titre {avec} "accolades"\n<b>et</b> balise `x` \\ fin' + "a" * 300, 60)
    assert len(t) <= 60 and not re.search(r'[{}"`\\\n<>]', t)


# ------------------------------------------------------------------ lecture de la reponse
@pytest.mark.parametrize("texte, attendu", [
    ("CONCERNE: OUI\nVERDICT: FAVORABLE\nRAISON: proces abandonne", (True, "FAVORABLE")),
    ("<think>VERDICT: FAVORABLE ?</think>\n**CONCERNE :** non\n**VERDICT :** Défavorable\n**RAISON :** panne", (False, "DEFAVORABLE")),
    ("Concerné: oui\nVerdict - neutre", (True, "NEUTRE")),
    ("VERDICT: DEFAVORABLE", (True, "DEFAVORABLE")),
])
def test_lire_reponse(texte, attendu):
    r = JL.lire_reponse(texte)
    assert (r["concerne"], r["verdict"]) == attendu


@pytest.mark.parametrize("texte", ["", None, "Je ne donne pas de conseil financier.", "VERDICT: ACHETER"])
def test_reponse_illisible(texte):
    assert JL.lire_reponse(texte) is None


def test_question_envoyee_a_jarvis(dossier):
    poster, vus = _jarvis(_bon)
    JL.demander("Solana", "SOL", 'Solana "halted" {x}', "<p>debut</p>", poster=poster)
    m = vus[0]["messages"]
    assert m[0]["role"] == "system" and "aucun conseil d'achat" in m[0]["content"]
    assert "Crypto : Solana (SOL)" in m[1]["content"] and "{" not in m[1]["content"] and "<p>" not in m[1]["content"]
    assert "tools" not in vus[0]          # jamais d'outil demande au modele


# ------------------------------------------------------------------ deux lectures
def test_deux_lectures_d_accord(dossier):
    poster, vus = _jarvis(_bon)
    etat, r = JL.avis("Solana", "SOL", "Solana network halted", poster=poster)
    assert etat == "ok" and r["verdict"] == "DEFAVORABLE" and len(vus) == 2


def test_deux_lectures_en_desaccord_donnent_neutre(dossier):
    rep = iter(["CONCERNE: OUI\nVERDICT: FAVORABLE\nRAISON: a", "CONCERNE: OUI\nVERDICT: DEFAVORABLE\nRAISON: b"])
    poster, _vus = _jarvis(lambda q: next(rep))
    etat, r = JL.avis("Solana", "SOL", "Solana does something", poster=poster)
    assert etat == "ok" and r["verdict"] == "NEUTRE" and r.get("desaccord")


def test_panne_et_illisible(dossier):
    assert JL.avis("Solana", "SOL", "Solana x", poster=_jarvis(lambda q: None)[0])[0] == "panne"
    assert JL.avis("Solana", "SOL", "Solana x", poster=_jarvis(lambda q: "bla bla")[0])[0] == "illisible"


# ------------------------------------------------------------------ un passage
ARTICLES = [
    {"titre": "Solana network halted after validator hack", "url": "u1", "body": "<p>x</p>"},
    {"titre": "Bitcoin and Ethereum ETFs see record inflows this week", "url": "u2", "body": ""},
    {"titre": "Avalanche kills three skiers in the Alps", "url": "u3", "body": ""},
    {"titre": "Nothing about any coin in this headline", "url": "u4", "body": ""},
]


def test_passage_note_et_ne_relit_pas(dossier):
    poster, vus = _jarvis(_bon)
    b = JL.lire(articles=ARTICLES, poster=poster, pause=0, bavard=False, maintenant=1000.0)
    assert (b["demandes"], b["notees"], b["illisibles"], b["pannes"]) == (4, 4, 0, 0) and len(vus) == 8
    notes = JL.charger_notes()["notes"]
    assert sorted(n["sym"] for n in notes.values()) == ["AVAX", "BTC", "ETH", "SOL"]
    assert [n for n in notes.values() if n["sym"] == "AVAX"][0]["concerne"] is False
    b2 = JL.lire(articles=ARTICLES, poster=poster, pause=0, bavard=False, maintenant=1100.0)
    assert b2["demandes"] == 0 and len(vus) == 8


def test_plafonds_par_passage_et_par_crypto(dossier, monkeypatch):
    poster, vus = _jarvis(_bon)
    arts = [{"titre": "Bitcoin news number %d approved by someone" % k, "url": "", "body": ""} for k in range(6)]
    b = JL.lire(articles=arts, poster=poster, pause=0, bavard=False)
    assert b["demandes"] == JL.MAX_PAR_CRYPTO and b["en_attente"] == 3
    monkeypatch.setenv("JARVIS_LECTEUR_MAX", "2")
    arts = [{"titre": "%s gets approved again today" % n, "url": "", "body": ""} for n in ("Solana", "Ethereum", "Chainlink", "Ripple")]
    b = JL.lire(articles=arts, poster=poster, pause=0, bavard=False)
    assert b["demandes"] == 2 and b["en_attente"] == 2


def test_panne_arrete_le_passage_sans_rien_noter(dossier):
    b = JL.lire(articles=ARTICLES, poster=_jarvis(lambda q: None)[0], pause=0, bavard=False)
    assert b["pannes"] == 1 and b["demandes"] == 1 and JL.charger_notes()["notes"] == {}


def test_illisible_redemande_une_fois_seulement(dossier):
    poster, vus = _jarvis(lambda q: "je ne sais pas")
    for k in range(4):
        JL.lire(articles=ARTICLES[:1], poster=poster, pause=0, bavard=False, maintenant=1000.0 + k)
    assert len(vus) == JL.ESSAIS_MAX      # une lecture illisible par passage, deux passages, puis plus rien


def test_coupure(dossier, monkeypatch):
    monkeypatch.setenv("JARVIS_LECTEUR", "0")
    poster, vus = _jarvis(_bon)
    assert JL.lire(articles=ARTICLES, poster=poster, pause=0, bavard=False)["coupe"] and not vus
    JL._ecrire_json(JL.REGLAGE, {"arme": True})
    assert JL.contexte_pour_ia(["SOLUSDT"]) == ""


def test_coupure_par_le_env_du_bot_sans_lire_les_secrets(dossier, monkeypatch):
    with open(JL.ENV, "w") as f:
        f.write("OPENROUTER_KEY=secret\nJARVIS_LECTEUR=0\n")
    assert JL.actif() is False
    assert JL._env_fichier("OPENROUTER_KEY") is None


# ------------------------------------------------------------------ ce que recoit l'analyste
def _notes(dossier, t=1000.0):
    JL.lire(articles=ARTICLES, poster=_jarvis(_bon)[0], pause=0, bavard=False, maintenant=t)


def test_rien_pour_l_analyste_tant_que_pas_arme(dossier):
    _notes(dossier)
    assert JL.contexte_pour_ia(["SOLUSDT"], maintenant=2000.0) == ""
    assert not os.path.exists(JL.CARNET)


def test_bloc_pour_l_analyste_quand_arme(dossier):
    _notes(dossier)
    JL._ecrire_json(JL.REGLAGE, {"arme": True})
    t = JL.contexte_pour_ia(["SOLUSDT", "AVAXUSDT"], maintenant=1000.0 + 3 * 3600)
    lignes = t.splitlines()
    assert "CONSULTATIF" in lignes[0] and "jamais un achat" in lignes[0]
    assert lignes[1].startswith("- SOL : DEFAVORABLE, il y a 3 h.")
    assert lignes[2].startswith("- MARCHE (bitcoin) : FAVORABLE")
    assert "AVAX" not in t and "ETH" not in t.replace("ETFs", "")      # hors sujet et crypto non candidate : rien
    assert "{" not in t and '"' not in t
    carnet = [json.loads(x) for x in open(JL.CARNET)]
    assert carnet[0]["candidates"] == ["SOL", "AVAX"] and [n["sym"] for n in carnet[0]["notes"]] == ["SOL", "BTC"]


def test_notes_trop_vieilles_ou_neutres_ne_sont_pas_montrees(dossier):
    _notes(dossier)
    JL._ecrire_json(JL.REGLAGE, {"arme": True})
    assert JL.contexte_pour_ia(["SOLUSDT"], maintenant=1000.0 + JL.AGE_NOTE_S + 1) == ""
    JL.lire(articles=[{"titre": "Chainlink trades sideways again", "url": "", "body": ""}], poster=_jarvis(_bon)[0], pause=0,
            bavard=False, maintenant=5000.0)
    assert "LINK" not in JL.contexte_pour_ia(["LINKUSDT"], maintenant=5001.0)


def test_deux_notes_par_crypto_et_six_lignes_au_plus(dossier):
    d = {"notes": {}}
    for k in range(5):
        for s in ("SOL", "ETH", "XRP", "BTC"):
            d["notes"]["%s%d" % (s, k)] = {"t": 1000.0 + k, "sym": s, "titre": "t%d" % k, "verdict": "FAVORABLE", "concerne": True, "raison": ""}
    JL._ecrire_json(JL.NOTES, d)
    n = JL.notes_utiles(["SOLUSDT", "ETHUSDT", "XRPUSDT"], maintenant=2000.0)
    assert len(n) == JL.LIGNES_MAX and [x["sym"] for x in n] == ["SOL", "SOL", "ETH", "ETH", "XRP", "XRP"]
    assert n[0]["titre"] == "t4"          # la plus recente d'abord


def test_contexte_ne_leve_jamais(dossier, monkeypatch):
    JL._ecrire_json(JL.REGLAGE, {"arme": True})
    with open(JL.NOTES, "w") as f:
        f.write("{pas du json")
    assert JL.contexte_pour_ia(["SOLUSDT"]) == ""
    monkeypatch.setattr(JL, "notes_utiles", lambda *a, **k: 1 / 0)
    assert JL.contexte_pour_ia(["SOLUSDT"]) == ""


# ------------------------------------------------------------------ l'essai etiquete
def test_jugement():
    assert JL.juger("FAVORABLE", True, "FAVORABLE") == "juste"
    assert JL.juger("FAVORABLE", True, "DEFAVORABLE") == "inverse"
    assert JL.juger("FAVORABLE", True, "NEUTRE") == "manque"
    assert JL.juger("NON", False, "FAVORABLE") == "juste"
    assert JL.juger("NEUTRE", True, "DEFAVORABLE") == "fausse_alerte"


def test_essai_arme_un_bon_lecteur(dossier):
    r = JL.essai(poster=_jarvis(_bon)[0], pause=0, bavard=False)
    assert r["arme"] is True and r["essai"]["juste"] == len(JL.ESSAIS) and r["essai"]["inverse"] == 0
    assert r["essai"]["mots_cles_justes"] < r["essai"]["juste"]


def test_essai_n_arme_pas_un_lecteur_qui_dit_toujours_favorable(dossier):
    JL._ecrire_json(JL.REGLAGE, {"arme": True})
    r = JL.essai(poster=_jarvis(lambda q: "CONCERNE: OUI\nVERDICT: FAVORABLE\nRAISON: x")[0], pause=0, bavard=False)
    assert r["arme"] is False and r["essai"]["inverse"] > 0


def test_une_seule_inversion_suffit_a_ne_pas_armer(dossier):
    def regle(q):
        return "CONCERNE: OUI\nVERDICT: FAVORABLE\nRAISON: x" if "delist" in q else _bon(q)
    r = JL.essai(poster=_jarvis(regle)[0], pause=0, bavard=False)
    assert r["essai"]["juste"] == len(JL.ESSAIS) - 1 and r["essai"]["inverse"] == 1 and r["arme"] is False


def test_essai_illisible_ou_sans_reponse_n_arme_pas(dossier):
    assert JL.essai(poster=_jarvis(lambda q: "pas de conseil")[0], pause=0, bavard=False)["arme"] is False
    r = JL.essai(poster=_jarvis(lambda q: None)[0], pause=0, bavard=False)
    assert r["arme"] is False and r["essai"]["pannes"] == 2


def test_les_titres_d_essai_sont_trouves_par_la_recherche():
    univ = {s: [n] for s, n, _t, _a in JL.ESSAIS}
    for sigle, _nom, titre, _att in JL.ESSAIS:
        assert sigle in JL.cryptos_citees(titre, univ) or sigle == "NEAR"   # « near » en minuscules : ecarte avant Jarvis


def test_etat_et_notes_se_lisent(dossier):
    assert "Aucune note" in JL.texte_notes() and "pas arme" in JL.texte_etat()
    _notes(dossier, t=__import__("time").time())
    JL.essai(poster=_jarvis(_bon)[0], pause=0, bavard=False)
    e = JL.texte_etat()
    assert "ARME" in e and "DEFAVORABLE 1" in e and "hors sujet 1" in e and "SOL" in JL.texte_notes()


# ------------------------------------------------------------------ installateur : cerveau.py
def test_pose_et_retrait_rendent_le_fichier_d_origine():
    origine = open(os.path.join(RACINE, "cerveau.py"), encoding="utf-8").read()
    pose, e = INST.poser(origine)
    assert e == "pose" and pose != origine and INST._compile(pose, "cerveau.py") is None
    assert INST.poser(pose) == (pose, "deja")
    assert INST.retirer(pose) == (origine, "retire") and INST.retirer(origine) == (origine, "absent")


def test_version_inconnue_refusee():
    t, e = INST.poser("def decider():\n    pass\n")
    assert t == "def decider():\n    pass\n" and "numero 1" in e


def test_unite_sans_env_du_bot():
    u = INST.texte_unite("ubuntu", "/home/ubuntu")
    assert "EnvironmentFile" not in u and "jarvis_lecteur.py boucle" in u and "Nice=15" in u and "MemoryMax=300M" in u


def _cerveau_pose(tmp_path):
    origine = open(os.path.join(RACINE, "cerveau.py"), encoding="utf-8").read()
    pose, _e = INST.poser(origine)
    chemin = tmp_path / "cerveau_pose.py"
    chemin.write_text(pose, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("cerveau_pose", str(chemin))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _prompt(mod, monkeypatch):
    """Prompt que decider() envoie a l'analyste, toutes ses dependances simulees."""
    vus = []
    monkeypatch.setattr(mod, "_charger", lambda: {})
    monkeypatch.setattr(mod, "seuil_adaptatif", lambda d=None: 60)
    monkeypatch.setattr(mod, "regime_btc", lambda: {"tendance_4h": "haussiere", "var_1h": 0.1, "var_24h": 1.0, "atr_1h": 0.5})
    monkeypatch.setattr(mod, "preselection", lambda *a, **k: [(2.0, "SOLUSDT", ["essai"])])
    monkeypatch.setattr(mod, "dossier", lambda sym, *a, **k: {"sym": sym, "texte": "bougies", "tendance_4h": "haussiere", "atr_pct": 1.0,
                                                               "dist_haut_24h": 2.0, "support": 1.0, "resistance": 2.0, "similaires": []})
    monkeypatch.setattr(mod, "resume_calibration", lambda d=None: "CALIBRATION")
    monkeypatch.setattr(mod, "_journaliser", lambda *a, **k: None)
    monkeypatch.setattr(mod, "_llm", lambda prompt, **k: (vus.append(prompt), ("", "faux"))[1])
    import entonnoir
    import porte_entree
    monkeypatch.setattr(porte_entree, "blocage_global", lambda *a, **k: (None, None))
    monkeypatch.setattr(porte_entree, "contexte_pour_ia", lambda *a, **k: "PORTE")
    monkeypatch.setattr(porte_entree, "regime_actuel", lambda *a, **k: {})
    monkeypatch.setattr(entonnoir, "contexte_pour_ia", lambda *a, **k: "")
    monkeypatch.setenv("CERVEAU_SEUIL_REGIME", "0")
    mod.decider({"SOLUSDT": 100.0}, {"SOLUSDT": 40}, {}, [], [], 800.0, memoire_txt="MEMOIRE", prof_txt="PROFESSEURS")
    assert len(vus) == 1
    return re.sub(r"Heure UTC: \d+h", "Heure UTC: Xh", vus[0])


def test_prompt_identique_quand_jarvis_n_a_rien_a_dire(dossier, tmp_path, monkeypatch):
    import cerveau
    avant = _prompt(cerveau, monkeypatch)
    pose = _cerveau_pose(tmp_path)
    assert _prompt(pose, monkeypatch) == avant                 # pas arme, pas de note
    JL._ecrire_json(JL.REGLAGE, {"arme": True})
    assert _prompt(pose, monkeypatch) == avant                 # arme mais aucune note
    _notes(dossier, t=__import__("time").time())
    JL._ecrire_json(JL.REGLAGE, {"arme": False})
    assert _prompt(pose, monkeypatch) == avant                 # des notes mais pas arme
    monkeypatch.setattr(JL, "contexte_pour_ia", lambda *a, **k: 1 / 0)
    assert _prompt(pose, monkeypatch) == avant                 # le lecteur plante : le cerveau ne le voit pas


def test_prompt_avec_le_bloc_juste_apres_les_professeurs(dossier, tmp_path, monkeypatch):
    import cerveau
    avant = _prompt(cerveau, monkeypatch)
    _notes(dossier, t=__import__("time").time())
    JL._ecrire_json(JL.REGLAGE, {"arme": True})
    apres = _prompt(_cerveau_pose(tmp_path), monkeypatch)
    bloc = JL.contexte_pour_ia(["SOLUSDT"])
    assert "ACTUALITE LUE PAR JARVIS" in bloc and "- SOL : DEFAVORABLE" in bloc
    assert apres == avant.replace("PROFESSEURS\n\nCADRE:", "PROFESSEURS\n" + bloc + "\n\nCADRE:")
    assert apres.count("Reponds UNIQUEMENT en JSON") == 1


# ------------------------------------------------------------------ installateur : pose, retour arriere, retrait (dossier simule)
@pytest.fixture
def bot(tmp_path, monkeypatch):
    import shutil
    d = tmp_path / "bot"
    d.mkdir()
    for nom in ("cerveau.py", "jarvis_lecteur.py"):
        shutil.copy(os.path.join(RACINE, nom), str(d / nom))
    (d / ".env").write_text("JARVIS_URL=http://127.0.0.1:9\nOPENROUTER_KEY=secret\n")
    monkeypatch.setattr(INST, "RACINE", str(d))
    monkeypatch.setattr(INST, "CERVEAU_PY", str(d / "cerveau.py"))
    monkeypatch.setattr(INST, "MODULE", str(d / "jarvis_lecteur.py"))
    monkeypatch.setattr(INST, "DOSSIER_SAUVEGARDE", str(d / "sauvegardes" / "jarvis_lecteur"))
    monkeypatch.setattr(INST, "SANS_SYSTEMD", True)
    monkeypatch.setattr(INST, "_python", lambda code, delai=0: (0, "IMPORT_OK ARME_NON RECENT_NON"))
    monkeypatch.setattr(INST, "_jarvis_repond", lambda: False)
    monkeypatch.setenv("HOME", str(tmp_path))
    return d


def test_pose_sans_jarvis_ne_plante_pas_et_garde_une_sauvegarde(bot, capsys):
    origine = (bot / "cerveau.py").read_text(encoding="utf-8")
    assert INST.installer() == 0
    sortie = capsys.readouterr().out
    assert "JARVIS_LECTEUR_POSE : en place." in sortie and "essai pas fait" in sortie and "pas arme" in sortie
    assert "_jarvis_txt" in (bot / "cerveau.py").read_text(encoding="utf-8")
    gardes = list((bot / "sauvegardes" / "jarvis_lecteur").iterdir())
    assert len(gardes) == 1 and (gardes[0] / "cerveau.py").read_text(encoding="utf-8") == origine
    assert "EnvironmentFile" not in (bot / "jarvis_lecteur.service").read_text()
    assert INST.installer() == 0 and "deja poses" in capsys.readouterr().out
    assert len(list((bot / "sauvegardes" / "jarvis_lecteur").iterdir())) == 1      # pas de nouvelle sauvegarde


def test_retour_arriere_si_le_code_ne_se_charge_pas(bot, monkeypatch, capsys):
    origine = (bot / "cerveau.py").read_text(encoding="utf-8")
    monkeypatch.setattr(INST, "_python", lambda code, delai=0: (1, "Traceback\nImportError: casse"))
    assert INST.installer() == 1
    assert "RETOUR ARRIERE" in capsys.readouterr().out
    assert (bot / "cerveau.py").read_text(encoding="utf-8") == origine


def test_cerveau_inconnu_rien_n_est_change(bot, capsys):
    (bot / "cerveau.py").write_text("def decider():\n    return None\n", encoding="utf-8")
    assert INST.installer() == 1
    assert "Rien n'a ete change" in capsys.readouterr().out
    assert not (bot / "sauvegardes").exists() and not (bot / "jarvis_lecteur.service").exists()


def test_annuler_remet_l_origine_et_desarme(bot, capsys):
    origine = (bot / "cerveau.py").read_text(encoding="utf-8")
    INST.installer()
    (bot / "jarvis_lecteur_reglage.json").write_text('{"arme": true}')
    (bot / "jarvis_notes.json").write_text('{"notes": {}}')
    assert INST.annuler() == 0
    assert "JARVIS_LECTEUR_RETRAIT : fait." in capsys.readouterr().out
    assert (bot / "cerveau.py").read_text(encoding="utf-8") == origine
    assert not (bot / "jarvis_lecteur_reglage.json").exists() and not (bot / "jarvis_lecteur.service").exists()
    assert (bot / "jarvis_notes.json").exists()
    assert INST.annuler() == 0


def test_installateur_ne_touche_pas_au_env(bot):
    avant = (bot / ".env").read_text()
    INST.installer()
    INST.annuler()
    assert (bot / ".env").read_text() == avant
    assert sorted(p.name for p in bot.iterdir()) == [".env", "cerveau.py", "jarvis_lecteur.py", "sauvegardes"]
