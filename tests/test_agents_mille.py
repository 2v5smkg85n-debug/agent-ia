# -*- coding: utf-8 -*-
"""Tests des 1000 agents d'observation (agents_mille*.py, 06/12/2026). Aucun appel reseau : bougies simulees."""
import ast
import hashlib
import json
import math
import os
import random
import socket
import subprocess
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

import agents_mille as A  # noqa: E402
import agents_mille_calculs as K  # noqa: E402
import agents_mille_metiers as MT  # noqa: E402
import installer_agents_mille as INST  # noqa: E402

MODULES = ["agents_mille.py", "agents_mille_calculs.py", "agents_mille_metiers.py"]
FIN = 1796500000 - 1796500000 % 86400          # 5 decembre 2026, minuit UTC
NOMS_FRAIS = ["FRAIS_ACHAT", "FRAIS_VENTE_LIMITE", "FRAIS_VENTE_MARCHE", "FRAIS_K_MARCHE", "FRAIS_K_LIMITE", "FRAIS_PAPIER"]


# ------------------------------------------------------------------ bougies simulees
def marche(graine, derive=0.0, paires=None, jours=720, n1h=1440, sous=4, vol=0.006):
    """Marche au hasard : chaque heure est faite de `sous` petits pas, et les bougies de 4 heures et d'un jour sont
    bien la somme des bougies d'une heure. derive = pente ajoutee a chaque petit pas (0 : bruit pur)."""
    r = random.Random(graine)
    g, s = r.gauss, vol / math.sqrt(sous)
    series = {}
    for sym, _ in MT.PAIRES:
        if paires is not None and sym not in paires:
            continue
        H, p, t0 = [], 100.0, FIN - jours * 86400
        for i in range(jours * 24):
            o = h = b = p
            for _k in range(sous):
                p *= math.exp(g(derive, s))
                h, b = max(h, p), min(b, p)
            H.append([t0 + i * 3600, o, h, b, p, abs(g(1000, 300))])

        def groupe(k):
            return [[H[j][0], H[j][1], max(x[2] for x in H[j:j + k]), min(x[3] for x in H[j:j + k]), H[j + k - 1][4],
                     sum(x[5] for x in H[j:j + k])] for j in range(0, len(H), k)]
        series[(sym, 60)] = K.Serie(sym, 60, H[-n1h:])
        series[(sym, 240)] = K.Serie(sym, 240, groupe(4)[-720:])
        series[(sym, 1440)] = K.Serie(sym, 1440, groupe(24))
    return MT.Marche(series)


@pytest.fixture(autouse=True)
def _reseau_coupe(monkeypatch):
    """Toute tentative de connexion fait echouer le test."""
    def refus(*a, **k):
        raise AssertionError("appel reseau interdit dans les tests")
    monkeypatch.setattr(socket.socket, "connect", refus)
    monkeypatch.setattr(socket, "create_connection", refus)
    monkeypatch.delenv("AGENTS_TELEGRAM", raising=False)


@pytest.fixture()
def etat(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "ETAT", str(tmp_path / "agents_mille_etat"))
    monkeypatch.setattr(A, "RACINE", str(tmp_path))
    return tmp_path


@pytest.fixture(scope="module")
def bruit(tmp_path_factory):
    """Un tour complet, les reunions et le compte rendu sur du bruit pur (aucune regle ne peut y gagner)."""
    dossier = tmp_path_factory.mktemp("bruit")
    mp = pytest.MonkeyPatch()
    mp.setattr(A, "ETAT", str(dossier / "agents_mille_etat"))
    mp.setattr(A, "RACINE", str(dossier))
    try:
        M, J = marche(1), MT.Journal.charger(str(dossier))
        tour = A.tour(M, J, maintenant=FIN + 3600)
        pv = A.reunion_familles(M, J, maintenant=FIN + 3600)
        generale = A.reunion_generale(M, J, maintenant=FIN + 3600)
        final = A.lire_verdicts()
        rapport = A.rapport(maintenant=FIN + 3600)
        fichiers = sorted(os.path.relpath(os.path.join(b, f), str(dossier)) for b, _, fs in os.walk(str(dossier)) for f in fs)
    finally:
        mp.undo()
    return {"M": M, "tour": tour, "pv": pv, "generale": generale, "verdicts": final["verdicts"], "rapport": rapport,
            "fichiers": fichiers, "dossier": dossier}


def _par_code():
    return {a["code"]: a for a in MT.catalogue()}


def _oui(verdicts, garder):
    pc = _par_code()
    return [pc[c] for c, v in verdicts.items() if v["verdict"] == A.OUI and garder(pc[c])]


# ------------------------------------------------------------------ le catalogue : 1000 agents, 1000 metiers
def test_exactement_mille_agents():
    cat = MT.catalogue()
    assert len(cat) == 1000
    assert [a["id"] for a in cat] == list(range(1, 1001))
    compte = {}
    for a in cat:
        compte[a["famille"]] = compte.get(a["famille"], 0) + 1
    assert compte == MT.EFFECTIFS
    assert sum(MT.EFFECTIFS.values()) == 1000
    assert set(compte) == {f for f, _ in MT.FAMILLES} and len(MT.FAMILLES) == 10


def test_un_metier_different_par_agent():
    cat = MT.catalogue()

    def net(texte):
        return " ".join(texte.lower().split())
    for champ in ("intitule", "question", "signature", "code"):
        assert len({net(a[champ]) for a in cat}) == 1000, f"doublon dans {champ}"
    # la signature ne depend que du genre et des parametres : deux agents ne font jamais le meme calcul
    assert len({(a["type"], json.dumps(a["p"], sort_keys=True, ensure_ascii=False)) for a in cat}) == 1000
    for a in cat:
        assert a["intitule"].strip() and a["question"].strip().endswith("?")
        assert a["nature"] in ("entree", "constat", "bot", "bureau")


def test_bureau_contradicteurs_et_auditeurs():
    roles = {}
    for a in MT.catalogue():
        if a["famille"] == "bureau":
            roles[a["p"]["role"]] = roles.get(a["p"]["role"], 0) + 1
    assert roles == {"president_general": 1, "secretaire_general": 1, "president": 9, "secretaire": 9,
                     "contradicteur": 10, "auditeur": 10}
    assert len(MT.CONTRADICTEURS) == 10 and len(MT.AUDITEURS) == 10


def test_paires_du_bot_et_frais_de_kraken():
    import kraken_paper
    import prix_revolut
    with open(os.path.join(RACINE, "paper_trading.py"), encoding="utf-8") as f:
        arbre = ast.parse(f.read())
    marches = next(n.value for n in arbre.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "MARCHES_PAPER")
    du_bot = [k.value for k in marches.keys]
    attendu = [s for s in du_bot if s.endswith("USDT") and prix_revolut.negociable(s)]
    assert sorted(s for s, _ in MT.PAIRES) == sorted(attendu)
    assert K.FRAIS_ACHAT == kraken_paper.PALIERS[0][2] == K.FRAIS_VENTE_MARCHE
    assert K.FRAIS_VENTE_LIMITE == kraken_paper.PALIERS[0][1]
    assert K.FRAIS_K_MARCHE == pytest.approx(1.6) and K.FRAIS_K_LIMITE == pytest.approx(1.2)


# ------------------------------------------------------------------ ni IA, ni Binance, ni droit d'ouvrir
def _imports(chemin):
    with open(chemin, encoding="utf-8") as f:
        arbre = ast.parse(f.read())
    noms = set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            noms |= {x.name.split(".")[0] for x in n.names}
        elif isinstance(n, ast.ImportFrom):
            noms.add((n.module or "").split(".")[0])
    return noms


def test_aucun_modele_d_ia_aucune_dependance_nouvelle():
    permis = {"json", "os", "re", "sys", "textwrap", "time", "math", "random", "collections", "calendar", "hashlib", "fcntl",
              "getpass", "shutil", "subprocess", "urllib",
              "agents_mille_calculs", "agents_mille_metiers", "source_kraken", "telegram_alerte",
              "agents_veille",                    # 9/12 : les 70 veilleurs, lances par le meme service (tests/test_agents_veille.py)
              "agents_mille_donnees",             # 13/12 : les releves (ecart, contrats a terme, univers large), via source_kraken
              "argent_monde",                     # 17/12 : l'agent n° 1071, seul a lire ses sources publiques (tests/test_argent_monde.py)
              "agents_mille_hebdo"}               # 25/12 : le classement quotidien de hausse_hebdo, note seulement (tests/test_equipe_hebdo.py)
    for nom in MODULES + ["installer_agents_mille.py"]:
        en_trop = _imports(os.path.join(RACINE, nom)) - permis
        assert not en_trop, f"{nom} importe {sorted(en_trop)}"
    interdits = ["openai", "anthropic", "mistral", "gemini", "ollama", "groq", "llm", "gpt", "claude", "cerveau", "chat_naturel",
                 "api_key", "completions"]
    for nom in MODULES:
        with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
            texte = f.read().lower()
        for mot in interdits:
            assert mot not in texte, f"{nom} mentionne {mot}"


def test_aucune_adresse_binance_ni_autre_adresse():
    for nom in MODULES + ["installer_agents_mille.py"]:
        with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
            texte = f.read()
        assert "binance" not in texte.lower(), nom
        if nom in MODULES:
            assert "http" not in texte.lower(), f"{nom} contient une adresse"
            assert "urllib" not in texte and "socket" not in texte and "requests" not in texte
        else:
            adresses = [m for m in texte.split() if "http" in m]
            assert adresses and all("raw.githubusercontent.com/2v5smkg85n-debug/agent-ia" in m for m in adresses)


def test_aucun_lien_avec_ce_qui_ouvre_des_positions():
    """Le module n'importe ni le bot, ni l'entonnoir, ni le laboratoire, ni le registre : il ne peut rien ouvrir."""
    for nom in MODULES:
        assert not _imports(os.path.join(RACINE, nom)) & {"paper_trading", "entonnoir", "laboratoire", "registre_strategies",
                                                         "kraken_paper", "revolut_x", "stop_atr"}
        with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
            texte = f.read()
        for mot in ("promouvoir", "promotion_labo", "ouvrir_position", "acheter(", "hook_entree", "_veto("):
            assert mot not in texte, f"{nom} contient {mot}"


def test_ecritures_seulement_dans_le_dossier_d_etat(etat):
    """Les deux modules de calcul n'ecrivent rien ; agents_mille.py n'ecrit que par ses fonctions gardees."""
    for nom in MODULES:
        with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
            arbre = ast.parse(f.read())
        for n in ast.walk(arbre):
            if isinstance(n, ast.Call):
                cible = getattr(n.func, "attr", getattr(n.func, "id", ""))
                assert cible not in ("remove", "unlink", "rmtree", "rename", "copy", "copy2", "copyfile", "move", "system",
                                     "Popen", "run", "call", "chmod", "mkdir", "write_text"), f"{nom} appelle {cible}"
                if cible == "open":
                    mode = n.args[1].value if len(n.args) > 1 else next((k.value.value for k in n.keywords if k.arg == "mode"), "r")
                    if mode != "r":
                        assert nom == "agents_mille.py", f"{nom} ouvre un fichier en ecriture"
    for chemin in (str(etat / "paper_trading.json"), str(etat / ".env"), "/tmp/ailleurs.json",
                   str(etat / "agents_mille_etat" / ".." / "registre_strategies.json")):
        with pytest.raises(RuntimeError):
            A._ecrire_json(chemin, {"x": 1})
        with pytest.raises(RuntimeError):
            A._ajouter(chemin, {"x": 1})
        assert not os.path.exists(chemin)
    A._ecrire_json(A._chemin("essai.json"), {"x": 1})
    assert A._lire_json(A._chemin("essai.json")) == {"x": 1}


def test_fichiers_du_bot_jamais_touches(bruit):
    """Apres un tour, les reunions et le compte rendu, rien n'existe hors du dossier d'etat."""
    assert bruit["fichiers"], "rien n'a ete ecrit"
    assert all(f.startswith("agents_mille_etat" + os.sep) for f in bruit["fichiers"]), bruit["fichiers"]
    for nom in ("verdicts.json", "reunions.json", "generale.json", "rapport.txt", "historique.jsonl"):
        assert os.path.join("agents_mille_etat", nom) in bruit["fichiers"]


def test_journal_du_bot_lu_sans_etre_modifie(etat):
    trades = []
    for i in range(400):
        avant = i < 200
        jour = (1 + i % 28) if avant else (26 + (i - 200) % 10)
        mois = "10" if avant else "11"
        if not avant and jour > 30:
            mois, jour = "12", jour - 30
        stop = (i % 100) < (31 if avant else 57)
        trades.append({"symbole": "BTCUSDT", "prix_entree": 100.0, "montant_eur": 50.0, "gain_eur": (-0.6 if stop else 0.5) + i * 1e-6,
                       "raison": "STOP-LOSS (-1.2%)" if stop else "TAKE-PROFIT (+1.0%)", "strategie": "RSI Mean Reversion",
                       "date_ouverture": f"2026-{mois}-{jour:02d} {i % 20:02d}:00", "date_fermeture": f"2026-{mois}-{jour:02d} {i % 20 + 3:02d}:{i % 60:02d}",
                       "sl_risque": 2.0 if avant else 1.0})
    chemins = {"paper_trading.json": json.dumps({"capital": 1000, "trades_fermes": trades}),
               "registre_strategies.json": "{}", ".env": "CLE=secret\n", "entonnoir_eval.jsonl": "pas du json\n"}
    for nom, contenu in chemins.items():
        (etat / nom).write_text(contenu, encoding="utf-8")
    empreintes = {nom: hashlib.sha256((etat / nom).read_bytes()).hexdigest() for nom in chemins}
    J = MT.Journal.charger(str(etat))
    assert len(J.trades) == 400 and J.vetos == []
    e = A.tour(MT.Marche({}), J, maintenant=FIN)
    for nom in chemins:
        assert hashlib.sha256((etat / nom).read_bytes()).hexdigest() == empreintes[nom], f"{nom} a change"
    assert sorted(os.listdir(str(etat))) == sorted(list(chemins) + ["agents_mille_etat"])
    assert len(e["verdicts"]) == 1000
    ag = next(a for a in MT.catalogue() if a["type"] == "bot" and a["p"]["quoi"] == "part_stops")
    v = e["verdicts"][ag["code"]]
    assert "31 % avant le 11/11" in v["detail"] and "57 % depuis le 26/11" in v["detail"]


def test_journal_absent_pas_assez_de_preuves(bruit):
    bot = [v for c, v in bruit["verdicts"].items() if c.startswith("bot-")]
    assert len(bot) == MT.EFFECTIFS["bot"]
    assert all(v["verdict"] == A.PAS_ASSEZ and not v["erreur"] for v in bot)


def _jugement(couche, i, r, juge=2):
    """Une ligne de entonnoir_eval.jsonl, etalee sur 40 jours. juge=None : ligne de l'ancien juge (sans le champ)."""
    e = {"cle": f"{couche}|BTCUSDT|s|{i}", "couche": couche, "sym": "BTCUSDT", "strategie": "s",
         "date": f"2026-{10 + (i % 40) // 28:02d}-{1 + (i % 40) % 28:02d} {i % 24:02d}:00", "armee": True, "sl_pct": 1.5, "tp_pct": 3.0,
         "resultat": "tp" if r >= 2 else "sl" if r <= -1 else "neutre", "var_fin": 0.0, "r": r}
    if juge is not None:
        e.update({"juge": juge, "ref": 100.0})
    return json.dumps(e)


def test_controleurs_de_filtres_juge_corrige_seulement(etat, capsys):
    """Les jugements de l'ancien juge (sans champ "juge") ne sont jamais des preuves ; la fiche dit en clair si les signaux
    refuses auraient gagne ou perdu, sans chiffre negatif a interpreter."""
    lignes = [_jugement("volatilite", i, 2.0, juge=None) for i in range(500)]            # ancien juge : tout « tp », faux
    lignes += [_jugement("apprentissage", i, 2.0, juge=1) for i in range(300)]           # version trop ancienne : ignoree aussi
    lignes += [_jugement("bougies", i, 2.0 if i % 5 else 0.5) for i in range(300)]       # refus qui auraient gagne
    lignes += [_jugement("score_min", i, -1.0 if i % 5 else -0.4) for i in range(300)]   # refus qui auraient perdu
    lignes += [_jugement("plugin", i, -1.0 if i % 2 else 2.0) for i in range(10)]        # trop peu de cas
    (etat / "entonnoir_eval.jsonl").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    empreinte = hashlib.sha256((etat / "entonnoir_eval.jsonl").read_bytes()).hexdigest()
    J = MT.Journal.charger(str(etat))
    assert len(J.vetos) == 610 and J.anciens == 800
    e = A.tour(MT.Marche({}), J, maintenant=FIN)
    assert hashlib.sha256((etat / "entonnoir_eval.jsonl").read_bytes()).hexdigest() == empreinte
    assert e["audit"]["journal_bot"] == {"trades": 0, "vetos": 610, "vetos_anciens": 800}

    def fiche(couche):
        ag = next(a for a in MT.catalogue() if a["type"] == "bot" and a["p"].get("couche") == couche)
        assert A.main(["x", "agent", str(ag["id"])]) == 0
        return e["verdicts"][ag["code"]], " ".join(capsys.readouterr().out.split())      # lignes repliees remises a plat
    for couche in ("volatilite", "apprentissage"):
        v, texte = fiche(couche)
        assert v["verdict"] == A.PAS_ASSEZ and v["n"] == 0 and "800 anciens jugements" in v["raison"] and "ignorés" in v["raison"]
        assert "PAS ASSEZ" in texte.upper() and "Mesure :" not in texte
    v, texte = fiche("plugin")
    assert v["verdict"] == A.PAS_ASSEZ and v["n"] == 10 and "trop peu de cas" in v["raison"]
    v, texte = fiche("bougies")
    assert v["verdict"] == A.NON and v["effet"] == pytest.approx(-1.7)
    assert "les signaux refusés auraient gagné 1,70 R chacun en moyenne, selon le juge du bot" in texte
    assert "-1,70" not in texte and "-1.70" not in texte and "R par cas" not in texte and "Lecture : OUI = ce filtre a évité des pertes" in texte
    v, texte = fiche("score_min")
    assert v["verdict"] == A.OUI and v["effet"] == pytest.approx(0.88)
    assert "les signaux refusés auraient perdu 0,88 R chacun en moyenne, selon le juge du bot" in texte
    v, texte = fiche("resistance")                       # filtre sans aucun jugement
    assert v["verdict"] == A.PAS_ASSEZ and "juge corrigé" in v["raison"]
    assert "610 refus jugés par le juge corrigé ; 800 anciens jugements ignorés" in " ".join(A.rapport(maintenant=FIN).split())


def test_fiche_filtre_d_un_ancien_tour_reformulee(etat, capsys):
    """Un verdict ecrit par l'ancienne version (« -1.99 R par cas ») est redit en clair par la fiche, sans attendre un tour."""
    A.tour(MT.Marche({}), MT.Journal.charger(str(etat)), maintenant=FIN)
    chemin = etat / "agents_mille_etat" / "verdicts.json"
    d = json.loads(chemin.read_text(encoding="utf-8"))
    ag = next(a for a in MT.catalogue() if a["type"] == "bot" and a["p"].get("couche") == "volatilite")
    d["verdicts"][ag["code"]].update({"verdict": A.NON, "raison": "effet nul ou négatif", "n": 181, "jours": 12, "effet": -1.99,
                                      "effet_txt": "-1.99 R par cas", "unite": "R", "detail": None})
    chemin.write_text(json.dumps(d), encoding="utf-8")
    assert A.main(["x", "agent", str(ag["id"])]) == 0
    texte = " ".join(capsys.readouterr().out.split())
    assert "auraient gagné 1,99 R chacun" in texte and "R par cas" not in texte


# ------------------------------------------------------------------ verdicts et garde-fou contre la chance
def test_verdicts_parmi_les_trois_valeurs(bruit):
    V = bruit["verdicts"]
    assert len(V) == 1000 and set(V) == {a["code"] for a in MT.catalogue()}
    for v in V.values():
        assert v["verdict"] in (A.OUI, A.NON, A.PAS_ASSEZ)
        assert isinstance(v["n"], int) and v["raison"] and v["effet_txt"]
        assert not v["erreur"]
        if v["verdict"] != A.PAS_ASSEZ and v["unite"]:
            assert v["effet"] is not None and v["n"] >= A.N_MIN_DECOUVERTE + A.N_MIN_VALIDATION
    assert not bruit["tour"]["audit"]["erreurs"]


def test_bruit_pur_quasi_aucun_oui(bruit):
    """Sur un marche au hasard, aucune idee d'achat ne passe. Les seuls « oui » permis sont des verites mecaniques
    des regleurs de risque (un stop serre est touche plus souvent ; une vente par ordre limite coute moins de frais)."""
    V = bruit["verdicts"]
    assert _oui(V, lambda a: a["nature"] == "entree") == []
    hors_risque = _oui(V, lambda a: a["famille"] not in ("risque", "bureau"))
    assert len(hors_risque) <= 2, [a["intitule"] for a in hors_risque]
    assert bruit["tour"]["audit"]["testables"] >= 400          # le test porte bien sur des centaines de questions jugees


def test_bruit_pur_sans_frais_quasi_aucun_oui(etat, monkeypatch, bruit):
    """Le meme bruit, frais remis a zero : ce n'est donc pas les frais qui protegent, mais le garde-fou
    (deux periodes + Benjamini-Hochberg). Sans correction, des dizaines de questions « reussiraient » par chance."""
    for nom in NOMS_FRAIS:
        monkeypatch.setattr(K, nom, 0.0)
    e = A.tour(MT.Marche(bruit["M"].s), MT.Journal(), maintenant=FIN + 3600)
    achats = _oui(e["verdicts"], lambda a: a["nature"] == "entree")
    assert len(achats) <= 2, [a["intitule"] for a in achats]
    assert len(_oui(e["verdicts"], lambda a: a["famille"] not in ("risque", "bureau"))) <= 3
    pc = _par_code()
    naifs = [c for c, v in e["verdicts"].items() if pc[c]["nature"] == "entree" and v["p_dec"] is not None
             and v["p_dec"] <= 0.05 and (v["eff_dec"] or 0) > 0]
    assert len(naifs) >= 5, "sans garde-fou, la chance seule doit produire des faux succes"


def test_benjamini_hochberg_et_minimum_de_cas():
    p = {"a": 0.001, "b": 0.008, "c": 0.039, "d": 0.041, "e": 0.042, "f": 0.06, "g": 0.074, "h": 0.205, "i": 0.212, "j": 0.216}
    assert K.benjamini_hochberg(p, 0.05) == {"a", "b"}
    assert K.benjamini_hochberg({"a": 0.5}, 0.05) == set()
    jour = 86400
    peu = MT._mesure([(i * jour, 5.0 + i % 3, "X") for i in range(40)], jour, (0, 40 * jour))
    assert not A.juger(peu)["suffisant"] and A.juger(peu)["manque"] == "cas"
    meme_jour = MT._mesure([(i, 5.0 + i % 3, "X") for i in range(600)], jour, (0, 600))
    s = A.juger(meme_jour)
    assert not s["suffisant"] and s["manque"] == "jours"            # beaucoup de cas, mais un seul jour
    decisions, _ = A.decider({"x": A.juger(peu), "y": s})
    assert decisions["x"][0] == A.PAS_ASSEZ and decisions["y"][0] == A.PAS_ASSEZ
    vrai = MT._mesure([(i * jour // 4, 3.0 + (i % 5) - 2, "X") for i in range(400)], jour, (0, 100 * jour), fk=1.6, fp=0.2)
    faux = MT._mesure([(i * jour // 4, 1.0 + (i % 5) - 2, "X") for i in range(400)], jour, (0, 100 * jour), fk=1.6, fp=0.2)
    decisions, _ = A.decider({"vrai": A.juger(vrai), "faux": A.juger(faux)})
    assert decisions["vrai"][0] == A.OUI
    assert decisions["faux"][0] == A.NON                             # +1 % avant frais, negatif apres les frais de Kraken
    assert A.juger(faux)["effet"] == pytest.approx(1.0 - 1.6)


def test_resultat_seulement_en_decouverte_est_refuse():
    jour = 86400
    cas = [(i * jour // 4, (4.0 if i < 240 else -1.0) + (i % 5) - 2, "X") for i in range(400)]
    s = A.juger(MT._mesure(cas, jour, (0, 100 * jour)))
    assert s["eff_dec"] > 0 > s["eff_val"]
    assert A.decider({"x": s})[0]["x"][0] == A.NON


def test_frais_retires_de_chaque_cas():
    S = K.Serie("X", 60, [[i * 3600, 100.0, 100.0, 100.0, 100.0, 1.0] for i in range(100)])
    brut, frais, stop, _ = K.simuler(S, 50, 2.0, 4.0, 24)
    assert brut == pytest.approx(0.0) and frais == pytest.approx(K.FRAIS_K_MARCHE) and stop is False
    ag = next(a for a in MT.catalogue() if a["nature"] == "entree" and a["famille"] == "indicateur")
    m = MT.mesurer(ag, marche(3, paires={"BTCUSDT", "ETHUSDT", "SOLUSDT"}))
    assert m["fk"] == K.FRAIS_K_MARCHE and m["fp"] == K.FRAIS_PAPIER
    s = A.juger(m)
    assert s["effet"] == pytest.approx(s["brut"] - K.FRAIS_K_MARCHE)


# ------------------------------------------------------------------ reunions : contradicteurs et auditeurs
def _mesure_gagnante(n=400, **plus):
    jour = 86400
    cas = [(i * jour // 4, 3.0 + (i % 5) - 2, "ABCDEFGH"[i % 8]) for i in range(n)]
    return MT._mesure(cas, jour, (0, n * jour // 4), fk=1.6, fp=0.2, **plus)


def _decisions(lignes):
    return {c: d for c, d, _ in lignes}


def test_les_contradicteurs_font_tomber_une_proposition():
    ag = MT.catalogue()[0]
    solide = _decisions(A.contredire(ag, _mesure_gagnante(), None, None))
    assert "tombe" not in solide.values()
    assert solide["frais"] == "tient" and solide["concentration"] == "tient" and solide["extremes"] == "tient"
    jour = 86400
    # tout le gain vient d'une seule crypto
    m = _mesure_gagnante()
    m["cas"] = [(t, 30.0 if e == "A" else 1.0, e) for t, v, e in m["cas"]]
    assert _decisions(A.contredire(ag, m, None, None))["concentration"] == "tombe"
    # tout le gain vient d'une seule journee
    m = _mesure_gagnante()
    m["cas"] = [(t, 400.0 if t // jour == 7 else 1.0, e) for t, v, e in m["cas"]]
    assert _decisions(A.contredire(ag, m, None, None))["meilleur_jour"] == "tombe"
    # tout le gain vient de quelques coups d'eclat
    m = _mesure_gagnante()
    m["cas"] = [(t, 80.0 if i % 25 == 0 else 1.0, e) for i, (t, v, e) in enumerate(m["cas"])]
    assert _decisions(A.contredire(ag, m, None, None))["extremes"] == "tombe"
    # le gain a disparu sur la fin
    m = _mesure_gagnante()
    m["cas"] = [(t, 6.0 if i < 270 else 0.5, e) for i, (t, v, e) in enumerate(m["cas"])]
    assert _decisions(A.contredire(ag, m, None, None))["recent"] == "tombe"
    # un gain qui ne resiste pas a des frais un peu plus lourds
    m = _mesure_gagnante()
    m["cas"] = [(t, 1.9 + (i % 3) * 0.1, e) for i, (t, v, e) in enumerate(m["cas"])]
    assert _decisions(A.contredire(ag, m, None, None))["frais"] == "tombe"
    # pas mieux qu'un achat fait n'importe quand
    m = _mesure_gagnante(reserve=[(i * jour // 4 + 5, 3.0 + (i % 5) - 2, "A") for i in range(400)])
    assert _decisions(A.contredire(ag, m, None, None))["temoin"] == "tombe"


def test_les_auditeurs_de_la_chance_retiennent_ou_font_tomber(etat):
    ag = MT.catalogue()[0]
    audit = {"audit": {"p_seuil_bonferroni": 1e-4, "fraicheur": {"60": 32, "240": 32, "1440": 32}}}
    v = {"p_dec": 1e-9}
    lignes = _decisions(A.auditer(ag, _mesure_gagnante(itv=60), v, audit, None, None))
    assert lignes["permutations"] == "tient" and lignes["bonferroni"] == "tient" and lignes["fraicheur"] == "tient"
    assert lignes["persistance"] == "attend"                    # jamais vu « oui » un autre jour : pas de transmission
    for jour in ("2026-12-04", "2026-12-05"):
        A._ajouter(A._chemin("historique.jsonl"), {"jour": jour, "oui": [ag["code"]]})
    assert _decisions(A.auditer(ag, _mesure_gagnante(itv=60), v, audit, None, None))["persistance"] == "tient"
    # sans la correction la plus severe : un jour de confirmation de plus est exige
    lignes = _decisions(A.auditer(ag, _mesure_gagnante(itv=60), {"p_dec": 0.01}, audit, None, None))
    assert lignes["bonferroni"] == "prudence" and lignes["persistance"] == "attend"
    # ... et au troisieme jour la proposition sort de l'attente (elle y restait pour toujours avant le 13/12)
    A._ajouter(A._chemin("historique.jsonl"), {"jour": "2026-12-06", "oui": [ag["code"]]})
    lignes = _decisions(A.auditer(ag, _mesure_gagnante(itv=60), {"p_dec": 0.01}, audit, None, None))
    assert lignes["bonferroni"] == "prudence" and lignes["persistance"] == "tient"
    assert "attend" not in lignes.values() and "tombe" not in lignes.values()
    # bougies perimees : on attend
    vieux = {"audit": {"p_seuil_bonferroni": 1e-4, "fraicheur": {"60": 3, "240": 32, "1440": 32}}}
    assert _decisions(A.auditer(ag, _mesure_gagnante(itv=60), v, vieux, None, None))["fraicheur"] == "attend"
    # une validation qui ne tient qu'a une journee : le tirage au sort fait aussi bien
    m = _mesure_gagnante(itv=60)
    coupe = A._coupe(m["periode"])
    m["cas"] = [(t, (500.0 if t // 86400 == 90 else -1.0) if t >= coupe else x, e) for t, x, e in m["cas"]]
    assert _decisions(A.auditer(ag, m, v, audit, None, None))["permutations"] == "tombe"


@pytest.fixture(scope="module")
def truque(tmp_path_factory):
    """Un marche truque (tout monte) sur huit cryptos, suivi trois jours de suite."""
    dossier = tmp_path_factory.mktemp("truque")
    mp = pytest.MonkeyPatch()
    mp.setattr(A, "ETAT", str(dossier / "agents_mille_etat"))
    mp.setattr(A, "RACINE", str(dossier))
    appels = []
    mp.setattr(A, "_telegram", lambda texte: appels.append(texte))
    mp.setattr(A, "fraicheur", lambda M, now=None: {60: 32, 240: 32, 1440: 32})     # la fraicheur a son propre test
    try:
        M, J = marche(5, derive=0.0006, paires={s for s, _ in MT.PAIRES[:8]}, jours=400, n1h=720), MT.Journal()
        for jour in range(3):
            now = FIN + 7 * 3600 + jour * 86400
            A.tour(M, J, maintenant=now)
            pv = A.reunion_familles(M, J, maintenant=now)
            generale = A.reunion_generale(M, J, maintenant=now)
        verdicts = A.lire_verdicts()["verdicts"]
        rapport = A.rapport(maintenant=now)
        propositions = A._lire_lignes(A._chemin("propositions_labo.jsonl")) + A._lire_lignes(A._chemin("constats.jsonl"))
        fichiers = sorted(os.listdir(str(dossier)))
        carnets = A.lire_carnets()
    finally:
        mp.undo()
    return {"pv": pv, "generale": generale, "verdicts": verdicts, "rapport": rapport, "propositions": propositions,
            "fichiers": fichiers, "telegram": appels, "carnets": carnets}


def test_marche_truque_des_oui_et_des_propositions_qui_tombent(truque):
    """Le garde-fou n'est pas sourd : un effet reel donne des « oui ». Et en reunion, les contradicteurs en font
    reellement tomber (acheter « n'importe quand » rapportait autant : la regle n'apporte rien)."""
    achats = _oui(truque["verdicts"], lambda a: a["nature"] == "entree")
    assert len(achats) >= 10
    props = [p for f in truque["pv"]["familles"].values() for p in f["propositions"]]
    tombees = [p for p in props if p["etat"] == "tombée"]
    assert props and tombees
    assert any(o[0] == "temoin" and o[1] == "tombe" for p in tombees for o in p["objections"])
    codes_tombes = {p["code"] for p in tombees}
    retenues_familles = {c for f in truque["pv"]["familles"].values() for c in f["retenues"]}
    assert not codes_tombes & retenues_familles
    assert all(len(f["retenues"]) <= A.PAR_FAMILLE_MAX for f in truque["pv"]["familles"].values())
    examinees = {p["code"] for p in truque["generale"]["examinees"]}
    assert examinees <= retenues_familles and not examinees & codes_tombes
    assert not set(truque["generale"]["retenues"]) & codes_tombes
    for p in truque["generale"]["examinees"]:
        if any(c[1] == "tombe" for c in p["controles"]):
            assert p["code"] not in truque["generale"]["retenues"]


def test_propositions_ecrites_a_part_sans_droit_d_ouvrir(truque):
    assert truque["fichiers"] == ["agents_mille_etat"]           # ni registre, ni journal du laboratoire, ni rien d'autre
    assert truque["propositions"], "apres trois jours, le marche truque doit avoir transmis au moins une proposition"
    for p in truque["propositions"]:
        assert p["droit_ouverture"] is False and "aucun droit d'ouvrir" in p["statut"]
        assert p["strategie"].startswith("agent_") and p["n"] >= 50
    par_jour = {}
    for p in truque["propositions"]:
        par_jour[p["date"][:10]] = par_jour.get(p["date"][:10], 0) + 1
    assert max(par_jour.values()) <= A.PAR_JOUR_MAX
    transmises = [p for p in truque["generale"]["examinees"] if "transmise" in p["issue"]]
    assert all(not any(c[1] in ("tombe", "attend") for c in p["controles"]) for p in transmises)
    assert "aucune ne donne le droit d'ouvrir" in truque["rapport"]


def test_telegram_coupe_par_defaut(truque, etat, monkeypatch):
    assert truque["telegram"] == []                              # trois reunions generales, aucun envoi
    appels = []
    monkeypatch.setattr(A, "_telegram", lambda texte: appels.append(texte))
    A.tour(MT.Marche({}), MT.Journal(), maintenant=FIN)
    A.reunion_generale(MT.Marche({}), MT.Journal(), maintenant=FIN)
    assert appels == []
    monkeypatch.setenv("AGENTS_TELEGRAM", "1")
    A.reunion_generale(MT.Marche({}), MT.Journal(), maintenant=FIN)
    assert len(appels) == 1 and "LES 1000 AGENTS" in appels[0]


def test_reunions_et_compte_rendu_sans_reseau(bruit):
    pv, generale, rapport = bruit["pv"], bruit["generale"], bruit["rapport"]
    assert set(pv["familles"]) == set(MT.FAMILLES_REUNIES) and len(MT.FAMILLES_REUNIES) == 9
    assert generale["tour"] == bruit["tour"]["t"]
    for f in MT.FAMILLES_REUNIES:
        assert os.path.join("agents_mille_etat", "reunions", f"famille_{f}.txt") in bruit["fichiers"]
    for titre in ("LES 1000 AGENTS", "EN BREF", "GARDE-FOU CONTRE LA CHANCE", "CE QUE LA RÉUNION GÉNÉRALE A RETENU",
                  "CE QUI EST TOMBÉ EN RÉUNION", "PAR FAMILLE", "LES STOPS DU BOT", "SUIVI DES PROPOSITIONS TRANSMISES",
                  "promettent aucun gain"):
        assert titre in rapport, titre
    assert "aucun agent ne peut ouvrir de position" in rapport
    lignes = rapport.splitlines()
    assert max(len(x) for x in lignes) <= A.LARGEUR + 12 and len(lignes) <= 155     # lisible sur un telephone
    for f, nom in MT.FAMILLES:
        assert f"- {nom} ({MT.EFFECTIFS[f]})" in rapport
    bureau = [v for c, v in bruit["verdicts"].items() if c.startswith("bureau-")]
    assert len(bureau) == 40 and all(v["verdict"] in (A.OUI, A.NON, A.PAS_ASSEZ) for v in bureau)


# ------------------------------------------------------------------ bougies : Kraken seulement, cache, pannes
class FauxKraken:
    def __init__(self, panne=False):
        self.panne, self.demandes = panne, []

    def _transport(self, url, delai=10):
        return {}

    def klines(self, sym, intervalle, limite):
        self.demandes.append((sym, intervalle, limite))
        self._transport("faux")
        if self.panne:
            return []
        pas = {"1h": 3600, "4h": 14400, "1d": 86400}[intervalle]
        dernier = FIN - FIN % pas
        return [[(dernier - (99 - i) * pas) * 1000, "100", "101", "99", "100.5", "12", 0, 0] for i in range(100)]


def test_bougies_cache_cadence_et_pannes(etat):
    pauses = []
    faux = FauxKraken()
    b = A.maj_bougies(maintenant=FIN + 60, source=faux, dormir=pauses.append)
    assert b["requetes"] == 96 == len(faux.demandes) and b["mises_a_jour"] == 96 and b["arret"] is None
    assert {d[1] for d in faux.demandes} == {"1h", "4h", "1d"} and {d[2] for d in faux.demandes} == {720}
    assert len(pauses) == 96 and min(pauses) >= 1.5              # une pause entre deux demandes
    lignes, _ = A.lire_bougies("BTCUSDT", 60)
    assert len(lignes) == 99 and lignes[-1][0] + 3600 <= FIN + 60   # la bougie en cours n'est pas gardee
    # tout de suite apres : rien n'est redemande
    b = A.maj_bougies(maintenant=FIN + 120, source=faux, dormir=pauses.append)
    assert b["requetes"] == 0 and b["a_jour"] == 96
    # une heure plus tard : seules les bougies d'une heure sont redemandees
    b = A.maj_bougies(maintenant=FIN + 3700, source=faux, dormir=pauses.append)
    assert b["requetes"] == 32 and b["a_jour"] == 64
    assert len(A.lire_bougies("BTCUSDT", 60)[0]) == 100          # fusion sans doublon : une seule bougie de plus
    # panne de reseau le lendemain : pas d'erreur, arret au bout de trois echecs, le cache reste
    b = A.maj_bougies(maintenant=FIN + 90000, source=FauxKraken(panne=True), dormir=pauses.append)
    assert b["pannes"] == 3 and b["requetes"] == 3 and "reportée" in b["arret"]
    assert len(A.lire_bougies("BTCUSDT", 60)[0]) == 100
    M = A.charger_marche()
    assert len(M.s) == 96 and len(A.tour(M, MT.Journal(), maintenant=FIN + 90000)["verdicts"]) == 1000


def test_source_kraken_seule_source(etat, monkeypatch):
    import source_kraken
    assert A._source() is source_kraken
    vu = []
    monkeypatch.setattr(source_kraken, "klines", lambda s, i, n: vu.append((s, i)) or [])
    b = A.maj_bougies(maintenant=FIN, dormir=lambda s: None)
    assert vu and b["mises_a_jour"] == 0 and b["arret"]


# ------------------------------------------------------------------ commandes
def test_commandes(bruit, monkeypatch, capsys):
    monkeypatch.setattr(A, "ETAT", str(bruit["dossier"] / "agents_mille_etat"))
    assert A.main(["x", "liste"]) == 0
    sortie = capsys.readouterr().out
    assert "1000 agents" in sortie and len(sortie.splitlines()) <= 14
    assert A.main(["x", "liste", "crypto"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == MT.EFFECTIFS["crypto"]
    assert A.main(["x", "liste", "tout"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1000
    assert A.main(["x", "liste", "inconnue"]) == 1
    capsys.readouterr()
    assert A.main(["x", "etat"]) == 0
    sortie = capsys.readouterr().out
    assert "Verdicts :" in sortie and len(sortie.splitlines()) <= 10
    assert A.main(["x", "rapport"]) == 0
    assert "LES 1000 AGENTS" in capsys.readouterr().out
    assert A.main(["x", "agent", "561"]) == 0
    assert "Question :" in capsys.readouterr().out
    assert A.main(["x", "agent", "abc"]) == 1 and A.main(["x", "nimporte"]) == 1


def test_veilleurs_dans_le_compte_rendu_des_1000(bruit, monkeypatch):
    """9/12 : les 70 veilleurs (n° 1001 a 1070) ajoutent une section au compte rendu, sans rien changer au reste."""
    monkeypatch.setattr(A, "ETAT", str(bruit["dossier"] / "agents_mille_etat"))
    monkeypatch.setattr(A, "RACINE", str(bruit["dossier"]))
    assert "CE QUE LES VEILLEURS SIGNALENT" in bruit["rapport"] and "pas encore fait de relevé" in bruit["rapport"]
    etat = A.veille(maintenant=FIN + 3600)
    assert etat and len(etat["verdicts"]) == 70 and not [r["erreur"] for r in etat["verdicts"].values() if r["erreur"]]
    texte = A.rapport(maintenant=FIN + 3600)
    assert texte.index("SUIVI DES PROPOSITIONS") < texte.index("CE QUE LES VEILLEURS SIGNALENT") < texte.index("POUR ALLER PLUS LOIN")
    assert "70 veilleurs" in texte and "python3 agents_mille.py veille" in texte
    lignes = texte.splitlines()
    assert max(len(x) for x in lignes) <= A.LARGEUR + 12 and len(lignes) <= 165
    sans = texte[:texte.index("CE QUE LES VEILLEURS")] + texte[texte.index("POUR ALLER PLUS LOIN"):]
    avant = bruit["rapport"]
    assert sans == avant[:avant.index("CE QUE LES VEILLEURS")] + avant[avant.index("POUR ALLER PLUS LOIN"):]
    ecrits = sorted(os.path.relpath(os.path.join(b, f), str(bruit["dossier"])) for b, _, fs in os.walk(str(bruit["dossier"])) for f in fs)
    assert all(f.startswith("agents_mille_etat" + os.sep) for f in ecrits)
    assert A.main(["x", "agent", "0"]) == 1


def test_commandes_sans_aucun_tour(etat, capsys):
    assert A.main(["x", "etat"]) == 0 and A.main(["x", "rapport"]) == 0
    assert A.main(["x", "reunion"]) == 0 and A.main(["x", "generale"]) == 0
    assert "Aucun" in capsys.readouterr().out
    assert not os.path.exists(str(etat / "agents_mille_etat" / "verdicts.json"))


# ------------------------------------------------------------------ installateur
def _installateur(cible, *args, **env):
    e = dict(os.environ, CIBLE=str(cible), SOURCE=RACINE, SANS_SERVICE="1", DOSSIER_UNITES=str(cible / "unites"), ATTENTE_S="0")
    e.update(env)
    return subprocess.run([sys.executable, os.path.join(RACINE, "installer_agents_mille.py")] + list(args), env=e,
                          capture_output=True, text=True, timeout=300)


def test_service_en_priorite_basse():
    u = INST.unite()
    for ligne in ("Nice=19", "IOSchedulingClass=idle", "CPUQuota=30%", "Restart=always", "agents_mille.py boucle"):
        assert ligne in u
    assert "paper_trading" not in u and INST.SERVICE == "agents_mille.service"


def test_installateur_pose_puis_annule(tmp_path):
    for nom in ("paper_trading.py", "source_kraken.py"):
        (tmp_path / nom).write_text("# bot\n", encoding="utf-8")
    (tmp_path / "paper_trading.json").write_text("{}", encoding="utf-8")
    r = _installateur(tmp_path)
    assert r.returncode == 0 and "AGENTS_MILLE_POSES_SANS_SERVICE" in r.stdout and "SERVICE NON CREE" in r.stdout
    for nom in INST.FICHIERS:
        assert (tmp_path / nom).read_bytes() == open(os.path.join(RACINE, nom), "rb").read()
    assert (tmp_path / "paper_trading.py").read_text(encoding="utf-8") == "# bot\n"
    r = _installateur(tmp_path)                                  # relance : meme resultat
    assert r.returncode == 0 and "AGENTS_MILLE_POSES_SANS_SERVICE" in r.stdout
    r = _installateur(tmp_path, "annuler")
    assert r.returncode == 0 and "AGENTS_MILLE_ANNULES" in r.stdout
    assert sorted(os.listdir(str(tmp_path))) == ["agents_mille_etat", "paper_trading.json", "paper_trading.py", "source_kraken.py"]
    r = _installateur(tmp_path, "annuler", "tout")
    assert r.returncode == 0 and not (tmp_path / "agents_mille_etat").exists()
    assert "Rien a annuler" in _installateur(tmp_path, "annuler").stdout


def test_installateur_refuse_sans_rien_changer(tmp_path):
    r = _installateur(tmp_path)                                  # pas le dossier du bot
    assert r.returncode == 1 and "ARRET" in r.stdout and os.listdir(str(tmp_path)) == []
    (tmp_path / "paper_trading.py").write_text("# bot\n", encoding="utf-8")
    r = _installateur(tmp_path)                                  # source_kraken.py manque
    assert r.returncode == 1 and "source_kraken.py introuvable" in r.stdout
    (tmp_path / "source_kraken.py").write_text("# kraken\n", encoding="utf-8")
    r = _installateur(tmp_path, "main", SOURCE="")               # version non epinglee
    assert r.returncode == 1 and "40 caracteres" in r.stdout
    mauvais = tmp_path / "mauvais"
    mauvais.mkdir()
    for nom in INST.FICHIERS:
        (mauvais / nom).write_text("x = (\n" + "# " * 2000, encoding="utf-8")
    r = _installateur(tmp_path, SOURCE=str(mauvais))             # fichiers qui ne se compilent pas
    assert r.returncode == 1 and "ne se compile pas" in r.stdout
    assert sorted(os.listdir(str(tmp_path))) == ["agents_mille_etat", "mauvais", "paper_trading.py", "source_kraken.py"]
    assert not any((tmp_path / nom).exists() for nom in INST.FICHIERS)


def _faux_systeme(dossier):
    """Un faux « sudo » et un faux « systemctl » (aucun vrai service) : rend le PATH a utiliser."""
    faux = dossier / "fauxbin"
    faux.mkdir()
    temoin = dossier / "service_actif"
    (faux / "sudo").write_text(
        "#!/bin/sh\n[ \"$1\" = \"-n\" ] && shift\n[ \"$FAUX_SUDO_REFUSE\" = \"1\" ] && exit 1\nexec \"$@\"\n", encoding="utf-8")
    (faux / "systemctl").write_text(
        "#!/bin/sh\ncase \"$1\" in\n"
        "  is-active) case \"$*\" in *agents_mille*) [ -f '" + str(temoin) + "' ]; exit $? ;; esac; exit 3 ;;\n"
        "  restart) [ \"$FAUX_SERVICE_CASSE\" = \"1\" ] && rm -f '" + str(temoin) + "' || touch '" + str(temoin) + "'; exit 0 ;;\n"
        "  disable|stop) rm -f '" + str(temoin) + "'; exit 0 ;;\nesac\nexit 0\n", encoding="utf-8")
    for nom in ("sudo", "systemctl"):
        os.chmod(str(faux / nom), 0o755)
    return str(faux) + os.pathsep + os.environ.get("PATH", "")


def test_installateur_service_retour_arriere_et_annulation(tmp_path):
    bot = tmp_path / "bot"
    bot.mkdir()
    (tmp_path / "unites").mkdir()
    for nom in ("paper_trading.py", "source_kraken.py"):
        (bot / nom).write_text("# bot\n", encoding="utf-8")
    unite = tmp_path / "unites" / "agents_mille.service"
    commun = dict(PATH=_faux_systeme(tmp_path), SANS_SERVICE="", DOSSIER_UNITES=str(tmp_path / "unites"))

    r = _installateur(bot, FAUX_SERVICE_CASSE="1", **commun)        # premiere pose, service qui ne demarre pas
    assert r.returncode == 1 and "RETOUR ARRIERE" in r.stdout and "tout a ete enleve" in r.stdout
    assert sorted(os.listdir(str(bot))) == ["agents_mille_etat", "paper_trading.py", "source_kraken.py"]
    assert not unite.exists() and os.listdir(str(bot / "agents_mille_etat")) == []

    r = _installateur(bot, FAUX_SUDO_REFUSE="1", **commun)          # sudo demande un mot de passe
    assert r.returncode == 0 and "AGENTS_MILLE_POSES_SANS_SERVICE" in r.stdout and not unite.exists()

    r = _installateur(bot, **commun)                                # cas normal
    assert r.returncode == 0 and "AGENTS_MILLE_INSTALLES" in r.stdout
    texte = unite.read_text(encoding="utf-8")
    assert "Nice=19" in texte and "IOSchedulingClass=idle" in texte and str(bot / "agents_mille.py") + " boucle" in texte
    assert (tmp_path / "service_actif").exists()

    casse = tmp_path / "casse"
    casse.mkdir()
    for nom in INST.FICHIERS:
        (casse / nom).write_bytes(open(os.path.join(RACINE, nom), "rb").read() + b"\n# autre version\n")
    r = _installateur(bot, SOURCE=str(casse), FAUX_SERVICE_CASSE="1", **commun)   # relance qui echoue
    assert r.returncode == 1 and "RETOUR ARRIERE" in r.stdout and "la version precedente a ete remise" in r.stdout
    for nom in INST.FICHIERS:
        assert (bot / nom).read_bytes() == open(os.path.join(RACINE, nom), "rb").read()
    assert unite.exists()

    r = _installateur(bot, "annuler", FAUX_SUDO_REFUSE="1", **commun)   # annulation impossible : rien n'est change
    assert r.returncode == 1 and "ATTENTION" in r.stdout and unite.exists() and (bot / "agents_mille.py").exists()
    r = _installateur(bot, "annuler", **commun)
    assert r.returncode == 0 and "AGENTS_MILLE_ANNULES" in r.stdout
    assert not unite.exists() and not (tmp_path / "service_actif").exists()
    assert sorted(os.listdir(str(bot))) == ["agents_mille_etat", "paper_trading.py", "source_kraken.py"]
    assert (bot / "paper_trading.py").read_text(encoding="utf-8") == "# bot\n"


def test_installateur_version_precedente(tmp_path):
    """9/12 : « precedent » remet les fichiers d'avant la derniere installation (ici : les 1000 agents sans les veilleurs)."""
    bot = tmp_path / "bot"
    bot.mkdir()
    (tmp_path / "unites").mkdir()
    for nom in ("paper_trading.py", "source_kraken.py"):
        (bot / nom).write_text("# bot\n", encoding="utf-8")
    commun = dict(PATH=_faux_systeme(tmp_path), SANS_SERVICE="", DOSSIER_UNITES=str(tmp_path / "unites"))
    assert "Rien a remettre" in _installateur(bot, "precedent", **commun).stdout
    ancien = {}
    for nom in MODULES:                                # une installation du 6/12 : trois fichiers, pas de veilleurs
        ancien[nom] = open(os.path.join(RACINE, nom), "rb").read() + b"\n# version du 6/12\n"
        (bot / nom).write_bytes(ancien[nom])
    etat = bot / "agents_mille_etat" / "installation"
    etat.mkdir(parents=True)
    (etat / "fiche.json").write_text(json.dumps({"avant": [], "service_avant": False, "version": "5b17aaf"}), encoding="utf-8")

    r = _installateur(bot, **commun)
    assert r.returncode == 0 and "AGENTS_MILLE_INSTALLES" in r.stdout and "70 veilleurs differents" in r.stdout
    assert (bot / "agents_veille.py").exists() and (bot / "agents_veille_metiers.py").exists()
    fiche = json.loads((etat / "fiche.json").read_text(encoding="utf-8"))
    assert fiche["precedent"] == MODULES and fiche["version_precedente"] == "5b17aaf" and fiche["avant"] == []
    (bot / "agents_mille_etat" / "veilleurs").mkdir(exist_ok=True)
    (bot / "agents_mille_etat" / "veilleurs" / "rapport.txt").write_text("releve", encoding="utf-8")

    r = _installateur(bot, "precedent", FAUX_SUDO_REFUSE="1", **commun)      # relance impossible : c'est dit
    assert r.returncode == 1 and "sudo systemctl restart agents_mille.service" in r.stdout
    r = _installateur(bot, "precedent", **commun)
    assert r.returncode == 0 and "AGENTS_MILLE_VERSION_PRECEDENTE" in r.stdout and "relance et en marche" in r.stdout
    for nom in MODULES:
        assert (bot / nom).read_bytes() == ancien[nom]
    assert not (bot / "agents_veille.py").exists() and not (bot / "agents_veille_metiers.py").exists()
    assert (bot / "agents_mille_etat" / "veilleurs" / "rapport.txt").read_text(encoding="utf-8") == "releve"
    assert json.loads((etat / "fiche.json").read_text(encoding="utf-8"))["version"] == "5b17aaf"
    assert (tmp_path / "service_actif").exists() and (bot / "paper_trading.py").read_text(encoding="utf-8") == "# bot\n"
    r = subprocess.run([sys.executable, "-B", str(bot / "agents_mille.py"), "liste"], cwd=str(bot), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "1000 agents" in r.stdout

    r = _installateur(bot, **commun)                                         # on peut reinstaller ensuite
    assert r.returncode == 0 and (bot / "agents_veille.py").exists()
    r = _installateur(bot, "annuler", **commun)
    assert r.returncode == 0 and sorted(os.listdir(str(bot))) == ["agents_mille_etat", "paper_trading.py", "source_kraken.py"]


def test_francais_des_intitules_et_aucun_fichier_compile():
    for a in MT.catalogue():
        for champ in ("intitule", "question"):
            texte = " " + a[champ] + " "
            for faute in (" de le ", " de les ", " à le ", " à les ", " de Ethereum ", " que Ethereum ", " de Aave "):
                assert faute not in texte, (a["id"], a[champ])
    assert A.sys.dont_write_bytecode is True      # aucun .pyc ecrit dans le dossier du bot


# ------------------------------------------------------------------ carnets virtuels des « oui » (13/12/2026)
def _mesure_carnet(avant, apres, t_ouverture, par_jour=4):
    """Cas reguliers : `avant` = valeurs nettes des cas d'avant l'ouverture du carnet, `apres` = celles d'apres."""
    pas = 86400 // par_jour
    cas = [(t_ouverture - (len(avant) - i) * pas, x, "A") for i, x in enumerate(avant)]
    cas += [(t_ouverture + (i + 1) * pas, x, "B") for i, x in enumerate(apres)]
    return MT._mesure(cas, 86400, (cas[0][0], cas[-1][0] + pas))


def test_carnet_ne_compte_que_les_cas_arrives_apres_son_ouverture():
    ag, t = MT.catalogue()[0], 500 * 86400
    stats = {"unite": "%", "base": 0.0}
    c = A._carnet_neuf(ag, t)
    A._avancer_carnet(c, _mesure_carnet([2.0] * 100, [], t), stats, t)
    assert c["n"] == 0 and c["statut"] == A.CARNET_JEUNE and c["promis"] == 2.0 and c["effet"] is None
    assert "aucun cas nouveau" in A._texte_carnet(c) and "+2.00 % par cas" in A._texte_carnet(c)
    # 19 cas : trop jeune, quoi qu'ils disent
    A._avancer_carnet(c, _mesure_carnet([2.0] * 100, [-9.0] * 19, t), stats, t)
    assert c["n"] == 19 and c["statut"] == A.CARNET_JEUNE and c["promis"] == 2.0          # la promesse ne bouge plus
    # 20 cas sur un seul jour : toujours trop jeune (il faut 5 jours)
    A._avancer_carnet(c, _mesure_carnet([2.0] * 100, [-9.0] * 20, t, par_jour=400), stats, t)
    assert c["n"] == 20 and c["jours"] < A.CARNET_JOURS_MIN and c["statut"] == A.CARNET_JEUNE
    # 40 cas perdants sur 10 jours : le carnet contredit
    perdants = [-1.0 - (i % 3) * 0.2 for i in range(40)]
    A._avancer_carnet(c, _mesure_carnet([2.0] * 100, perdants, t), stats, t)
    assert c["n"] == 40 and c["jours"] >= 10 and c["haut"] < 0 and c["statut"] == A.CARNET_CONTREDIT and c["gagnants"] == 0
    assert "contredit" in A._texte_carnet(c) and "sur 40 cas nouveaux" in A._texte_carnet(c) and len(c["derniers"]) == 5
    # 40 cas gagnants : en cours (pas encore les 60 cas du laboratoire)
    gagnants = [1.0 + (i % 3) * 0.2 for i in range(40)]
    A._avancer_carnet(c, _mesure_carnet([2.0] * 100, gagnants, t), stats, t)
    assert c["statut"] == A.CARNET_COURS and c["gagnants"] == 40
    # 80 cas gagnants sur 20 jours : confirme
    A._avancer_carnet(c, _mesure_carnet([2.0] * 100, gagnants * 2, t), stats, t)
    assert c["n"] == 80 and c["bas"] > 0 and c["statut"] == A.CARNET_CONFIRME
    # 80 cas dont la moyenne est negative mais sans certitude : « en cours », plus « contredit » (13/12 soir : une
    # moyenne negative arrive une fois sur deux par hasard ; seul un plafond sous zero contredit)
    change = A._avancer_carnet(c, _mesure_carnet([2.0] * 100, [5.0, -5.5] * 40, t), stats, t + 500)
    assert c["effet"] < 0 and c["haut"] > 0 and c["statut"] == A.CARNET_COURS
    assert change == (A.CARNET_CONFIRME, A.CARNET_COURS) and c["depuis"] == t + 500      # date du changement de statut
    assert A._avancer_carnet(c, _mesure_carnet([2.0] * 100, [5.0, -5.5] * 40, t), stats, t + 900) is None and c["depuis"] == t + 500
    # les frais et les temoins sont retires comme dans le calcul de l'agent
    m = _mesure_carnet([3.0] * 100, [3.0] * 40, t)
    m["fk"] = 1.6
    c2 = A._carnet_neuf(ag, t)
    A._avancer_carnet(c2, m, stats, t)
    assert abs(c2["promis"] - 1.4) < 1e-9 and abs(c2["effet"] - 1.4) < 1e-9


def test_premiers_carnets_dates_du_premier_oui_y_compris_ceux_qui_sont_tombes(etat):
    a, b = MT.catalogue()[0]["code"], MT.catalogue()[1]["code"]
    par_code = {x["code"]: x for x in MT.catalogue()}
    assert A._premiers_carnets(par_code) == {}
    bureau = next(x["code"] for x in MT.catalogue() if x["type"] == "bureau")                   # le bureau ne mesure rien : pas de carnet
    A._ajouter(A._chemin("historique.jsonl"), {"t": 2000.0, "jour": "j2", "oui": [a, b, "code-inconnu", bureau]})
    A._ajouter(A._chemin("historique.jsonl"), {"t": 1000.0, "jour": "j1", "oui": [a]})
    A._ajouter(A._chemin("historique.jsonl"), {"t": 3000.0, "jour": "j3", "oui": [a]})          # b n'est plus « oui »
    A._ajouter(A._chemin("historique.jsonl"), {"jour": "j4", "oui": [b]})                        # ligne sans instant : ignoree
    c = A._premiers_carnets(par_code)
    assert sorted(c) == sorted([a, b]) and c[a]["t"] == 1000.0 and c[b]["t"] == 2000.0
    assert c[a]["promis"] is None and c[a]["statut"] == A.CARNET_JEUNE and c[a]["id"] == 1


def test_tour_ouvre_un_carnet_par_oui_et_les_fait_avancer(truque):
    carnets, verdicts = truque["carnets"], truque["verdicts"]
    oui = {c for c, v in verdicts.items() if v["verdict"] == "oui" and not c.startswith("bureau")}
    assert oui and oui <= set(carnets)
    assert all(c["statut"] == A.CARNET_JEUNE and c["n"] == 0 for c in carnets.values())           # marche fige : aucun cas nouveau
    assert all(c["oui"] == (k in oui) for k, c in carnets.items())
    un = carnets[sorted(oui)[0]]
    assert un["promis"] == verdicts[sorted(oui)[0]]["effet"] and un["date"].startswith("2026-12-05")
    assert "CARNETS VIRTUELS DES « OUI »" in truque["rapport"] and f"- {len(carnets)} carnets ouverts" in truque["rapport"].replace("\n", " ")
    assert truque["fichiers"] == ["agents_mille_etat"]


def test_un_carnet_repris_avance_au_tour_suivant(etat):
    """Un carnet ouvert au milieu de l'historique : le tour y range les cas arrives depuis."""
    M = marche(11, derive=0.0004, paires={s for s, _ in MT.PAIRES[:3]}, jours=300, n1h=720)
    ag = next(a for a in MT.catalogue() if a["type"] == "evt" and a["p"].get("ev") == "en_hausse" and not a["p"].get("sym") and a["p"]["h"] == 1)
    ouverture = FIN - 120 * 86400
    A._ajouter(A._chemin("historique.jsonl"), {"t": ouverture, "jour": "2026-08-07", "oui": [ag["code"]]})
    A.tour(M, MT.Journal(), maintenant=FIN + 3600)
    c = A.lire_carnets()[ag["code"]]
    m = MT.mesurer(ag, M, MT.Journal())
    apres = [x for x in A._centre(m) if x[0] > ouverture]
    assert c["t"] == ouverture and c["n"] == len(apres) > 60 and c["statut"] != A.CARNET_JEUNE
    assert abs(c["effet"] - sum(x[1] for x in apres) / len(apres)) < 1e-9 and c["promis"] is not None
    assert c["oui"] == (A.lire_verdicts()["verdicts"][ag["code"]]["verdict"] == "oui")
    avant = dict(c)
    A.tour(M, MT.Journal(), maintenant=FIN + 7200)                                               # rejoue : meme carnet
    apres_tour = A.lire_carnets()[ag["code"]]
    assert {k: apres_tour[k] for k in ("t", "n", "effet", "promis", "statut")} == {k: avant[k] for k in ("t", "n", "effet", "promis", "statut")}


def test_le_carnet_fait_tomber_une_proposition_en_reunion_generale(etat, capsys):
    ag = MT.catalogue()[0]
    audit = {"audit": {"p_seuil_bonferroni": 1e-4, "fraicheur": {"60": 32, "240": 32, "1440": 32}}}
    lignes = A.auditer(ag, _mesure_gagnante(itv=60), {"p_dec": 1e-9}, audit, None, None)
    assert _decisions(lignes)["carnet"] == "sans objet"                                          # pas de carnet : ne bloque rien
    c = A._carnet_neuf(ag, 1796000000.0, promis=1.5)
    A._ecrire_json(A._chemin("carnets.json"), {ag["code"]: c})
    assert _decisions(A.auditer(ag, _mesure_gagnante(itv=60), {"p_dec": 1e-9}, audit, None, None))["carnet"] == "sans objet"
    c.update({"n": 45, "jours": 9, "effet": -0.8, "statut": A.CARNET_CONTREDIT})
    A._ecrire_json(A._chemin("carnets.json"), {ag["code"]: c})
    ligne = [x for x in A.auditer(ag, _mesure_gagnante(itv=60), {"p_dec": 1e-9}, audit, None, None) if x[0] == "carnet"][0]
    assert ligne[1] == "tombe" and "-0.80 % par cas sur 45 cas nouveaux" in ligne[2] and "+1.50 % par cas" in ligne[2]
    assert A._nom_controle("carnet") == "teneur des carnets virtuels"
    for statut in (A.CARNET_COURS, A.CARNET_CONFIRME):
        c.update({"effet": 0.9, "statut": statut})
        A._ecrire_json(A._chemin("carnets.json"), {ag["code"]: c})
        assert _decisions(A.auditer(ag, _mesure_gagnante(itv=60), {"p_dec": 1e-9}, audit, None, None))["carnet"] == "tient"
    assert A.main(["agents_mille.py", "carnets"]) == 0
    sortie = capsys.readouterr().out
    assert "n° 1 " in sortie and "confirmé" in sortie and "Il ne promet aucun gain" in sortie


# ------------------------------------------------------------------ 13/12/2026 (soir) : marge, presque oui, memoire, donnees
def test_marge_du_carnet_valable_a_chaque_lecture():
    """Un carnet sans effet reel, relu chaque jour : la marge fixe de 2 erreurs types finit par se tromper, la marge
    « toujours valable » presque jamais."""
    assert K.marge_valable(1) is None and K.marge_valable(0) is None
    marges = [K.marge_valable(k) for k in (2, 5, 10, 30, 60, 365)]
    assert all(m > 2.4 for m in marges) and marges == sorted(marges, reverse=True)       # toujours plus severe que 2
    assert K.bornes_valables([1.0], [0]) == (1.0, None, None, 1)
    r = random.Random(7)
    faux_fixe = faux_valable = 0
    for _carnet in range(150):
        valeurs, jours, fixe, valable = [], [], False, False
        for jour in range(250):
            valeurs.append(r.gauss(0.0, 3.0))
            jours.append(jour)
            if jour < 20:
                continue
            m, se, _k = K.moyenne_grappes(valeurs, jours)
            fixe = fixe or m + 2 * se < 0 or (jour >= 60 and m - 2 * se > 0)
            _m, bas, haut, _k = K.bornes_valables(valeurs, jours)
            valable = valable or haut < 0 or (jour >= 60 and bas > 0)
        faux_fixe += fixe
        faux_valable += valable
    assert faux_fixe >= 20 and faux_valable <= 8 and faux_fixe >= 3 * faux_valable, (faux_fixe, faux_valable)
    # un vrai effet finit confirme
    valeurs = [0.8 + r.gauss(0.0, 3.0) for _ in range(400)]
    _m, bas, _haut, _k = K.bornes_valables(valeurs, list(range(400)))
    assert bas > 0


def test_carnet_grappes_de_la_mesure_et_delai_de_grace(etat):
    ag, t = MT.catalogue()[0], 500 * 86400
    # 80 cas gagnants en 20 jours, mais la regle se tient 28 jours : une seule grappe, rien n'est confirme
    m = _mesure_carnet([2.0] * 100, [1.0 + (i % 3) * 0.2 for i in range(80)], t)
    m["bloc_s"] = 28 * 86400
    c = A._carnet_neuf(ag, t)
    A._avancer_carnet(c, m, {"unite": "%"}, t)
    assert c["n"] == 80 and c["jours"] >= 20 and c["grappes"] <= 2 and c["statut"] == A.CARNET_COURS
    # contredit depuis moins de 3 jours : l'auditeur attend ; apres 3 jours, la proposition tombe
    audit = {"t": 1796000000.0 + 86400, "audit": {"p_seuil_bonferroni": 1e-4, "fraicheur": {"60": 32, "240": 32, "1440": 32}}}
    c = A._carnet_neuf(ag, 1795000000.0, promis=1.5)
    c.update({"n": 45, "jours": 9, "effet": -0.8, "statut": A.CARNET_CONTREDIT, "depuis": 1796000000.0})
    A._ecrire_json(A._chemin("carnets.json"), {ag["code"]: c})
    ligne = [x for x in A.auditer(ag, _mesure_gagnante(itv=60), {"p_dec": 1e-9}, audit, None, None) if x[0] == "carnet"][0]
    assert ligne[1] == "attend" and "moins de 3 jours" in ligne[2]
    audit["t"] += 3 * 86400
    assert _decisions(A.auditer(ag, _mesure_gagnante(itv=60), {"p_dec": 1e-9}, audit, None, None))["carnet"] == "tombe"


def _verdict_presque(p_val, **plus):
    v = {"verdict": A.NON, "avec_frais": True, "unite": "%", "effet": 0.5, "eff_dec": 0.4, "eff_val": 0.6, "p_val": p_val, "ecart_temoin": 0.2}
    v.update(plus)
    return v


def test_presque_oui_ouverts_plafonnes_fermes_et_ranges(etat, capsys):
    pc = _par_code()
    achats = [a for a in MT.catalogue() if a["nature"] == "entree" and a["type"] != "bureau"]
    autre = next(a for a in MT.catalogue() if a["nature"] != "entree" and a["type"] != "bureau")
    assert len(achats) > 40
    verdicts = {a["code"]: _verdict_presque(0.01 + i * 0.001) for i, a in enumerate(achats[:30])}
    verdicts[achats[30]["code"]] = _verdict_presque(0.0001, effet=-0.1)             # perd frais deduits
    verdicts[achats[31]["code"]] = _verdict_presque(0.0001, eff_val=-0.2)           # perd en validation
    verdicts[achats[32]["code"]] = _verdict_presque(0.0001, ecart_temoin=-0.1)      # pas mieux qu'un achat fait n'importe quand
    verdicts[achats[33]["code"]] = _verdict_presque(0.0001, verdict=A.OUI)          # deja « oui » : carnet de « oui »
    verdicts[achats[34]["code"]] = _verdict_presque(0.0001, verdict=A.PAS_ASSEZ)
    verdicts[autre["code"]] = _verdict_presque(0.0001)                               # pas une regle d'achat
    stats = {c: {"base": 0.0} for c in verdicts}
    carnets = {}
    now = 1797000000.0
    ouverts = A._ouvrir_presque(carnets, verdicts, stats, pc, now)
    assert ouverts == [a["code"] for a in achats[:20]] and len(carnets) == A.PRESQUE_MAX == 20      # les mieux confirmes d'abord
    assert all(c["genre"] == "presque" and c["oui"] is False and c["promis"] == 0.5 and c["t"] == now for c in carnets.values())
    assert A._ouvrir_presque(carnets, verdicts, stats, pc, now) == []                               # plafond atteint
    # marge plus severe que pour un « oui » : les memes cas confirment un « oui », pas un « presque oui »
    gagnants = [0.6 + (i % 5) * 0.5 - 1.0 for i in range(80)] + [1.2] * 4
    m = _mesure_carnet([2.0] * 100, gagnants, now)
    presque, oui = carnets[achats[0]["code"]], A._carnet_neuf(achats[0], now)
    A._avancer_carnet(presque, m, {"unite": "%"}, now)
    A._avancer_carnet(oui, m, {"unite": "%"}, now)
    assert presque["bas"] < oui["bas"] and presque["haut"] > oui["haut"]
    # contredit : ferme seulement apres 3 jours, garde dans carnets_fermes.json, pas rouvert avant 90 jours
    A._avancer_carnet(presque, _mesure_carnet([2.0] * 100, [-1.0 - (i % 3) * 0.2 for i in range(60)], now), {"unite": "%"}, now)
    assert presque["statut"] == A.CARNET_CONTREDIT and presque["depuis"] == now
    assert A._ranger_carnets(carnets, pc, now + 2 * 86400) == [] and achats[0]["code"] in carnets
    sortis = A._ranger_carnets(carnets, pc, now + 3 * 86400 + 1)
    assert [x["code"] for x in sortis] == [achats[0]["code"]] and achats[0]["code"] not in carnets and "contredit" in sortis[0]["raison"]
    assert [x["code"] for x in A.lire_carnets_fermes()] == [achats[0]["code"]]
    assert A._ouvrir_presque(carnets, verdicts, stats, pc, now + 4 * 86400) == [achats[20]["code"]]   # la place libre va au suivant
    assert A._ouvrir_presque(dict(list(carnets.items())[:5]), verdicts, stats, pc, now + 100 * 86400)[0] == achats[0]["code"]
    # un carnet de « oui » contredit n'est jamais ferme ; un carnet dont le metier a disparu est range, pas jete
    vieux = A._carnet_neuf(achats[35], now)
    vieux.update({"statut": A.CARNET_CONTREDIT, "depuis": now - 30 * 86400, "n": 50})
    carnets[achats[35]["code"]] = vieux
    carnets["evt-metier-disparu"] = dict(A._carnet_neuf({"id": 77}, now), n=12, effet=0.4)
    sortis = A._ranger_carnets(carnets, pc, now + 5 * 86400)
    assert [x["code"] for x in sortis] == ["evt-metier-disparu"] and sortis[0]["raison"] == "métier remplacé" and achats[35]["code"] in carnets
    assert len(A.lire_carnets_fermes()) == 2
    A._ecrire_json(A._chemin("carnets.json"), carnets)
    assert A.main(["agents_mille.py", "carnets", "tout"]) == 0
    sortie = capsys.readouterr().out.replace("\n", " ")
    assert "« PRESQUE OUI »" in sortie and "20 de « presque oui »" in sortie and "2 carnet(s) rangé(s)" in sortie
    assert A.main(["agents_mille.py", "carnets", "fermes"]) == 0
    sortie = capsys.readouterr().out.replace("\n", " ")
    assert "métier remplacé" in sortie and "n° 77 (métier remplacé)" in sortie
    assert "CARNETS DES « PRESQUE OUI »" in "\n".join(A._lignes_carnets(pc))


def test_message_de_carnet_coupe_par_defaut(etat, monkeypatch):
    pc = _par_code()
    ag = MT.catalogue()[0]
    c = dict(A._carnet_neuf(ag, 1797000000.0, promis=1.2), n=70, jours=30, effet=0.9, statut=A.CARNET_CONFIRME)
    appels = []
    monkeypatch.setattr(A, "_telegram", lambda texte: appels.append(texte))
    monkeypatch.delenv("AGENTS_TELEGRAM_CARNETS", raising=False)
    assert A._annoncer_carnets([(ag["code"], A.CARNET_JEUNE, A.CARNET_COURS, c)], pc) is None        # rien a dire
    texte = A._annoncer_carnets([(ag["code"], A.CARNET_COURS, A.CARNET_CONFIRME, c)], pc)
    assert "en cours → confirmé" in texte and "aucun ordre" in texte and appels == []                # coupe par defaut
    monkeypatch.setenv("AGENTS_TELEGRAM_CARNETS", "1")
    A._annoncer_carnets([(ag["code"], A.CARNET_COURS, A.CARNET_CONTREDIT, c)], pc)
    assert len(appels) == 1 and "contredit" in appels[0]


def _sans_duree(etat_tour):
    return json.dumps({k: v for k, v in etat_tour.items() if k not in ("duree_s",)}, sort_keys=True, default=str)


def test_memoire_des_calculs_memes_verdicts_qu_un_recalcul_complet(etat, monkeypatch):
    paires = {s for s, _ in MT.PAIRES[:3]}
    M, J = marche(21, derive=0.0003, paires=paires, jours=200, n1h=720), MT.Journal()
    monkeypatch.setenv("AGENTS_CACHE", "0")
    reference = A.tour(M, J, maintenant=FIN + 3600)
    assert reference["audit"]["memoire"] == {"repris": 0, "calcules": 960} and not os.path.exists(A._chemin("cache_stats.json"))
    os.remove(A._chemin("carnets.json"))
    monkeypatch.delenv("AGENTS_CACHE")
    premier = A.tour(M, J, maintenant=FIN + 3600)
    assert premier["audit"]["memoire"]["repris"] == 0 and premier["verdicts"] == reference["verdicts"]
    appels = []
    vrai = MT.mesurer
    monkeypatch.setattr(MT, "mesurer", lambda ag, *a, **k: (appels.append(ag["code"]), vrai(ag, *a, **k))[1])
    second = A.tour(M, J, maintenant=FIN + 3600)
    assert second["verdicts"] == reference["verdicts"]
    carnets = A.lire_carnets()
    cache = A._lire_json(A._chemin("cache_stats.json"))["agents"]
    # jamais gardes en memoire : les agents dont une source est vide ici (univers large et contrats a terme absents)
    sans_memoire = {a["code"] for a in MT.catalogue() if a["type"] != "bureau" and a["code"] not in cache}
    assert sans_memoire and all(MT.catalogue()[0]["code"] != c for c in sans_memoire) and len(sans_memoire) == 36
    assert second["audit"]["memoire"]["repris"] >= 900 and set(appels) <= set(carnets) | sans_memoire   # + les carnets tout neufs
    troisieme = A.tour(M, J, maintenant=FIN + 3600)
    assert troisieme["audit"]["memoire"]["repris"] == 960 - 36 and troisieme["verdicts"] == reference["verdicts"]
    # une bougie d'une heure de plus pour une crypto : seuls les agents qui lisent les bougies d'une heure sont refaits
    del appels[:]
    sym = sorted(paires)[0]
    S = M.s[(sym, 60)]
    lignes = [[S.t[i], S.o[i], S.h[i], S.l[i], S.c[i], S.v[i]] for i in range(len(S))]
    M.s[(sym, 60)] = K.Serie(sym, 60, lignes + [[S.t[-1] + 3600, S.c[-1], S.c[-1] * 1.01, S.c[-1] * 0.99, S.c[-1] * 1.005, 900.0]])
    M.oublier()
    quatrieme = A.tour(M, J, maintenant=FIN + 7200)
    cache = A._lire_json(A._chemin("cache_stats.json"))["agents"]
    assert appels and all("60" in cache[c]["sources"] for c in appels if c not in sans_memoire)
    assert 36 < len(appels) < 400 and quatrieme["audit"]["memoire"]["calcules"] == len(appels)
    monkeypatch.setenv("AGENTS_CACHE", "0")
    assert A.tour(M, J, maintenant=FIN + 7200)["verdicts"] == quatrieme["verdicts"]            # recalcul complet : pareil
    monkeypatch.delenv("AGENTS_CACHE")
    # le fichier est jete si le code de calcul change
    monkeypatch.setattr(A, "N_MIN_VALIDATION", A.N_MIN_VALIDATION + 1)
    assert A._lire_cache() == {}


def test_un_agent_sans_source_lue_n_est_jamais_repris(etat):
    """Marche vide : rien n'est lu de fiable, donc rien n'est garde en memoire (sauf le journal du bot, vide mais lu)."""
    A.tour(MT.Marche({}), MT.Journal(), maintenant=FIN)
    cache = A._lire_json(A._chemin("cache_stats.json"))["agents"]
    assert all(set(e["sources"]) == {"journal"} for e in cache.values()) and len(cache) < 200
    e = A._empreintes(MT.Marche({}), MT.Journal())
    assert e("60") is None and e("large") is None and e("ext") is None and e("inconnue") is None and e("journal")


def test_contradicteur_des_frais_retire_l_ecart_mesure(etat, monkeypatch):
    m = _mesure_gagnante()
    ag = MT.catalogue()[0]

    class Releves:
        ecarts = {}

        @staticmethod
        def ecarts_habituels(*a, **k):
            return Releves.ecarts
    monkeypatch.setattr(A, "_donnees", lambda: Releves)
    avant = [x for x in A.contredire(ag, m, None, None) if x[0] == "frais"][0]
    assert avant[1] == "tient" and "0,1 % de glissement par ordre" in avant[2]
    Releves.ecarts = {x: 0.1 for x in "ABCDEFGH"}                       # ecart etroit : le plancher de 0,1 % par ordre reste
    etroit = [x for x in A.contredire(ag, m, None, None) if x[0] == "frais"][0]
    assert etroit[2].split(" : ")[-1] == avant[2].split(" : ")[-1] and "glissement mesuré" in etroit[2]
    Releves.ecarts = {x: 3.0 for x in "ABCDEFGH"}                       # ecart de 3 % : 1,5 % par ordre, la regle ne tient plus
    large = [x for x in A.contredire(ag, m, None, None) if x[0] == "frais"][0]
    assert large[1] == "tombe"
    monkeypatch.setattr(A, "_donnees", lambda: None)                    # module absent : comme avant
    assert [x for x in A.contredire(ag, m, None, None) if x[0] == "frais"][0] == avant


def test_essai_note_la_demande_sans_rien_ouvrir(etat, capsys):
    avant = sorted(os.listdir(str(etat)))
    assert A.main(["agents_mille.py", "essai", "920"]) == 0
    sortie = capsys.readouterr().out
    assert "Essai demandé pour l'agent n° 920" in sortie and "ne lit pas ce fichier" in sortie.replace("\n", " ") and "Aucune position" in sortie
    assert "essai_papier.py" not in sortie                                      # 25/12 : le vrai essai n'est propose qu'aux regleurs de hausse_hebdo
    assert A.main(["agents_mille.py", "essai", "534"]) == 0
    assert "python3 essai_papier.py lancer 534" in capsys.readouterr().out
    os.remove(A._chemin("essais_demandes.jsonl"))
    assert A.main(["agents_mille.py", "essai", "920"]) == 0
    capsys.readouterr()
    lignes = A._lire_lignes(A._chemin("essais_demandes.jsonl"))
    assert len(lignes) == 1 and lignes[0]["id"] == 920 and lignes[0]["droit_ouverture"] is False
    assert sorted(os.listdir(str(etat))) == sorted(set(avant) | {"agents_mille_etat"})           # rien hors du dossier d'etat
    assert A.main(["agents_mille.py", "essai", "0"]) == 1 and A.main(["agents_mille.py", "essai"]) == 1
    capsys.readouterr()
    bureau = next(a["id"] for a in MT.catalogue() if a["type"] == "bureau")
    assert A.main(["agents_mille.py", "essai", str(bureau)]) == 1


def test_plus_aucune_regle_d_achat_sur_les_bougies_d_une_heure():
    """13/12 (soir) : sur huit ans, une seule des 289 regles d'achat en bougies d'une heure gagnait frais deduits. Elles
    ont ete remplacees, a effectif egal et sans changer le numero des autres agents."""
    achats_1h = [a for a in MT.catalogue() if a["nature"] == "entree" and a["type"] in ("evt", "lien") and a["p"].get("itv") == 60]
    assert achats_1h == []
    genres = {a["type"] for a in MT.catalogue()}
    assert "rang" in genres
    assert sum(1 for a in MT.catalogue() if a["type"] == "rang") >= 40
    assert sum(1 for a in MT.catalogue() if a["type"] == "evt" and a["p"].get("limite") is not None) == 48
    assert sum(1 for a in MT.catalogue() if a["type"] == "evt" and a["p"].get("src") == "ext") == 24


def test_ordre_limite_servi_seulement_si_le_prix_descend_dessous():
    t0 = 1700000000 - 1700000000 % 86400
    #            ouverture, haut, bas, cloture
    bougies = [(100, 101, 99, 100),      # 0 : signal, cloture 100 -> limite a 99 (decote 1 %)
               (100, 102, 99.5, 101),    # 1 : le bas reste au-dessus de 99 : pas servi
               (101, 103, 100, 102),     # 2 : signal, cloture 102 -> limite 100,98
               (102, 102, 98, 99),       # 3 : bas 98 < 100,98 : servi a 100,98
               (99, 104, 99, 104),       # 4 : revente a la cloture (horizon 2) : 104
               (104, 105, 103, 104),     # 5 : signal, cloture 104 -> limite 102,96
               (101, 102, 100, 101),     # 6 : ouverture 101 deja sous la limite : servi a 101
               (101, 110, 101, 110)]     # 7 : revente 110
    S = K.Serie("X", 1440, [[t0 + i * 86400, o, h, b, c, 10.0] for i, (o, h, b, c) in enumerate(bougies)])
    cas, tentes = K.cas_limite(S, [0, 2, 5], 2, 1.0)
    assert tentes == 3 and len(cas) == 2
    assert cas[0][0] == t0 + 3 * 86400 and abs(cas[0][1] - (104 / 100.98 - 1) * 100) < 1e-9
    assert cas[1][0] == t0 + 6 * 86400 and abs(cas[1][1] - (110 / 101.0 - 1) * 100) < 1e-9
    # limite touchee sans etre franchie (bas egal a la limite) : pas servi
    S2 = K.Serie("X", 1440, [[t0, 100, 100, 100, 100, 1.0], [t0 + 86400, 100, 100, 99.0, 100, 1.0], [t0 + 2 * 86400, 100, 100, 100, 100, 1.0]] * 1)
    assert K.cas_limite(S2, [0], 1, 1.0) == ([], 1)


def test_classement_sans_regard_vers_le_futur():
    r = random.Random(3)
    t0 = 1700000000 - 1700000000 % 86400
    feuilles = []
    for k in range(25):
        p, lignes = 10.0 + k, []
        for i in range(200):
            o = p
            p *= math.exp(r.gauss(0.0, 0.04))
            lignes.append([t0 + i * 86400, o, p, 1000.0 * (k + 1) * (1 + r.random())])
        feuilles.append(K.Feuille("C%02d" % k, lignes))
    coupe = t0 + 150 * 86400
    courtes = [K.Feuille(F.sym, [[F.t[i], F.o[i], F.c[i], F.v[i]] for i in range(len(F)) if F.t[i] <= coupe]) for F in feuilles]
    for critere in MT.CRITERES_RANG:
        for univers in (None, 10):
            long = K.classement(feuilles, critere, 28, univers=univers, minimum=5)
            court = K.classement(courtes, critere, 28, univers=univers, minimum=5)
            assert long and court, critere
            for sym, jours in court.items():
                for jour, rang in jours.items():
                    assert long[sym][jour] == rang, (critere, univers, sym)       # ajouter le futur ne change aucun rang passe
            if univers:
                assert all(rang[1] <= univers for jours in long.values() for rang in jours.values())
