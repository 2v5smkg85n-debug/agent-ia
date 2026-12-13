"""Tests hors ligne du 13/12/2026 (nuit) : le banc d'entrainement (une position virtuelle toutes les 2 minutes, sans
argent), ses deux appels dans le cycle du bot, sa section dans le compte rendu des agents, la correction du plafond de
risque du cerveau et l'etape 7 de l'installateur."""
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T0 = 1797200000 - 1797200000 % 86400


def _lire(nom):
    with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
        return f.read()


def _banc(tmp_path, monkeypatch, sl=1.0):
    import banc_essai as B
    monkeypatch.setattr(B, "ETAT", str(tmp_path / "banc_essai_etat.json"))
    monkeypatch.setattr(B, "EVAL", str(tmp_path / "banc_essai_eval.jsonl"))
    monkeypatch.setattr(B, "_sl", lambda sym, signal: float(signal.get("sl_pct") or sl))
    for nom in ("BANC", "BANC_INTERVALLE_MIN", "BANC_HEURES", "BANC_MAX_OUVERTES"):
        monkeypatch.delenv(nom, raising=False)
    monkeypatch.setattr(B, "_env", lambda nom, defaut: os.getenv(nom, defaut))
    B._DERNIER_TIC[0] = 0.0
    B._DERNIER_HORS[0] = 0.0
    monkeypatch.setattr(B, "_prix_hors_liste", lambda syms: {})          # jamais de reseau dans les tests
    return B


PRIX = {"BTCUSDT": 100.0, "ETHUSDT": 50.0, "SOLUSDT": 10.0, "EURUSD=X": 1.1}


def test_une_position_toutes_les_deux_minutes_en_moyenne(tmp_path, monkeypatch):
    B = _banc(tmp_path, monkeypatch)
    r, t, n = random.Random(1), T0, 0
    while t < T0 + 6 * 3600:                               # des cycles de 55 a 85 secondes, comme le bot
        out = B.tic([], PRIX, maintenant=t, dire=None)
        n += 1 if out and out["ouverte"] else 0
        t += r.uniform(55, 85)
    assert 178 <= n <= 181                                  # 6 h = 180 echeances de 2 minutes
    d = json.load(open(B.ETAT))
    assert d["total_ouvertes"] == n and len(d["ouvertes"]) == n
    assert {p["genre"] for p in d["ouvertes"]} == {"temoin"}
    assert {p["sym"] for p in d["ouvertes"]} == {"BTCUSDT", "ETHUSDT", "SOLUSDT"}       # chacune a son tour, jamais le change


def test_pas_de_rafale_apres_un_arret(tmp_path, monkeypatch):
    B = _banc(tmp_path, monkeypatch)
    assert B.tic([], PRIX, maintenant=T0, dire=None)["ouverte"]
    assert B.tic([], PRIX, maintenant=T0 + 6 * 3600, dire=None)["ouverte"]             # six heures d'arret
    assert B.tic([], PRIX, maintenant=T0 + 6 * 3600 + 60, dire=None)["ouverte"] is None
    assert B.tic([], PRIX, maintenant=T0 + 6 * 3600 + 125, dire=None)["ouverte"]


def test_le_signal_passe_avant_le_temoin_et_les_strategies_tournent(tmp_path, monkeypatch):
    B = _banc(tmp_path, monkeypatch)
    signaux = [{"symbole": "BTCUSDT", "strategie": "a", "score": 9}, {"symbole": "ETHUSDT", "strategie": "a", "score": 8},
               {"symbole": "SOLUSDT", "strategie": "b", "score": 1}, {"symbole": "INCONNU", "strategie": "c", "score": 99}]
    vus = []
    for i in range(5):
        o = B.tic(signaux, PRIX, maintenant=T0 + i * 120, dire=None)["ouverte"]
        vus.append((o["genre"], o["strategie"], o["sym"]))
    # meilleur score d'abord, puis la strategie la moins representee, jamais deux fois la meme (strategie, crypto),
    # jamais une crypto sans prix ; quand tout est pris : le temoin
    assert vus[:3] == [("signal", "a", "BTCUSDT"), ("signal", "b", "SOLUSDT"), ("signal", "a", "ETHUSDT")]
    assert [v[0] for v in vus[3:]] == ["temoin", "temoin"]


def test_soldes_stop_objectif_duree_et_frais(tmp_path, monkeypatch):
    B = _banc(tmp_path, monkeypatch)
    s = [{"symbole": "BTCUSDT", "strategie": "a", "sl_pct": 2.0}]
    o = B.tic(s, PRIX, maintenant=T0, dire=None)["ouverte"]
    assert o["sl_pct"] == 2.0 and o["tp_pct"] == round(2.0 * B.TP_RATIO, 2) and o["prix"] == 100.0
    B.tic([{"symbole": "ETHUSDT", "strategie": "a", "sl_pct": 2.0}], PRIX, maintenant=T0 + 120, dire=None)
    B.tic([{"symbole": "SOLUSDT", "strategie": "a", "sl_pct": 2.0}], PRIX, maintenant=T0 + 240, dire=None)
    # BTC saute sous son stop (-3 % lu : la perte comptee est la vraie), ETH atteint l'objectif, SOL ne bouge pas
    out = B.tic([], {"BTCUSDT": 97.0, "ETHUSDT": 50.0 * (1 + 2.0 * B.TP_RATIO / 100) + 0.01, "SOLUSDT": 10.05}, maintenant=T0 + 300, dire=None)
    assert out["soldees"] == 2 and out["ouvertes"] == 1
    out = B.tic([], {"SOLUSDT": 10.05}, maintenant=T0 + 240 + 24 * 3600, dire=None)
    assert out["soldees"] == 1 and out["ouverte"]["sym"] == "SOLUSDT"       # seule crypto encore cotee : le temoin la prend
    evs = {e["sym"]: e for e in B.lire_eval()}
    assert evs["BTCUSDT"]["sortie"] == "sl" and abs(evs["BTCUSDT"]["brut"] + 3.0) < 1e-6
    assert abs(evs["BTCUSDT"]["net_papier"] - (-3.0 - B.FRAIS_PAPIER)) < 1e-6
    assert abs(evs["BTCUSDT"]["net_kraken"] - (-3.0 - B.FRAIS_KRAKEN)) < 1e-6
    assert abs(evs["BTCUSDT"]["r"] - (-3.2 / 2.0)) < 1e-6
    assert evs["ETHUSDT"]["sortie"] == "tp" and evs["SOLUSDT"]["sortie"] == "temps" and abs(evs["SOLUSDT"]["brut"] - 0.5) < 1e-6


def test_frais_alignes_sur_ceux_du_bot_et_des_agents():
    import agents_mille_calculs as C
    import banc_essai as B
    import stop_atr
    assert B.FRAIS_PAPIER == C.FRAIS_PAPIER == stop_atr.FRAIS_AR_PCT
    assert B.FRAIS_KRAKEN == C.FRAIS_K_MARCHE
    assert B.TP_RATIO == stop_atr.TP_RATIO


def test_coupure_et_jamais_d_exception(tmp_path, monkeypatch):
    B = _banc(tmp_path, monkeypatch)
    monkeypatch.setenv("BANC", "0")
    assert B.tic([], PRIX, maintenant=T0, dire=None) is None and not os.path.exists(B.ETAT)
    assert B.rattrapage(lambda: PRIX, dire=None) is None
    monkeypatch.setenv("BANC", "1")
    assert B.tic(None, None, maintenant=T0, dire=None) is None
    assert B.tic("n'importe quoi", {"BTCUSDT": "abc", "ETHUSDT": None}, maintenant=T0, dire=None)["ouverte"] is None
    with open(B.ETAT, "w") as f:
        f.write("{ casse")
    assert B.tic([{"symbole": 3}, None, 7], PRIX, maintenant=T0, dire=None)["ouverte"]["genre"] == "temoin"

    def casse():
        raise RuntimeError("pas de reseau")
    B._DERNIER_TIC[0] = 0.0
    assert B.rattrapage(casse, dire=None) is None


def test_rattrapage_seulement_si_le_cycle_n_a_pas_servi_le_banc(tmp_path, monkeypatch):
    B = _banc(tmp_path, monkeypatch)
    appels = []

    def lire_prix():
        appels.append(1)
        return PRIX
    assert B.rattrapage(lire_prix, dire=None)["ouverte"]["genre"] == "temoin"        # le cycle s'est arrete avant les prix
    assert B.rattrapage(lire_prix, dire=None) is None and len(appels) == 1           # banc deja servi : aucun appel de prix


def test_le_banc_ne_touche_ni_au_portefeuille_ni_aux_ordres():
    texte = _lire("banc_essai.py")
    for interdit in ("paper_trading", "kraken_paper", "kraken_reel", "sauver_portefeuille", "ouvrir_position", "acheter", "requests",
                     "urllib", "registre_strategies", "promouvoir", "llm", "cerveau"):
        assert interdit not in texte, interdit
    ecrits = [ligne for ligne in texte.splitlines() if "open(" in ligne and ('"w"' in ligne or '"a"' in ligne)]
    assert len(ecrits) == 3 and all(("tmp" in x or "EVAL" in x) for x in ecrits)


def _remplir(B, jours, signal, temoin, graine=3):
    """Un journal de positions soldees : `jours` jours, 40 temoins et 20 signaux par jour, moyennes brutes donnees."""
    r = random.Random(graine)
    with open(B.EVAL, "w", encoding="utf-8") as f:
        for j in range(jours):
            commun = r.gauss(0, 1.5)                        # la journee porte tout le monde dans le meme sens
            for genre, moyenne, n, strat in (("temoin", temoin, 40, "temoin"), ("signal", signal, 20, "hausse_hebdo")):
                for i in range(n):
                    brut = moyenne + commun + r.gauss(0, 1.0)
                    f.write(json.dumps({"ts": T0 + j * 86400 + i * 120, "ts_fin": T0 + j * 86400 + i * 120 + 3600, "genre": genre,
                                        "strategie": strat, "sym": "BTCUSDT", "sl_pct": 2.0, "sortie": "temps", "brut": brut,
                                        "net_papier": brut - B.FRAIS_PAPIER, "net_kraken": brut - B.FRAIS_KRAKEN,
                                        "r": (brut - B.FRAIS_PAPIER) / 2.0}) + "\n")


def test_bilan_marge_par_jour_et_comparaison_au_temoin(tmp_path, monkeypatch):
    B = _banc(tmp_path, monkeypatch)
    _remplir(B, 3, 0.0, 0.0)
    b = B.bilan(T0 + 3 * 86400)
    assert b["genres"]["temoin"]["n"] == 120 and b["genres"]["temoin"]["bas"] is None       # 3 jours : pas de marge
    assert "trop tot" in b["comparaison"]["avis"] and "trop tot" in B.rapport(T0 + 3 * 86400)
    _remplir(B, 30, 0.0, 0.0)                               # du bruit pur : rien ne doit ressortir
    b = B.bilan(T0 + 30 * 86400)
    assert b["genres"]["temoin"]["jours"] == 30 and b["genres"]["temoin"]["bas"] < 0 < b["genres"]["temoin"]["haut"]
    assert b["comparaison"]["avis"] == "les signaux ne se distinguent pas du temoin"
    _remplir(B, 30, 1.0, 0.0)                               # un vrai avantage de 1 % : il doit ressortir
    b = B.bilan(T0 + 30 * 86400)
    assert b["comparaison"]["bas"] > 0 and "mieux" in b["comparaison"]["avis"] and 0.7 < b["comparaison"]["ecart"] < 1.3
    assert abs(b["genres"]["signal"]["net_papier"] - b["genres"]["signal"]["net_kraken"] - (B.FRAIS_KRAKEN - B.FRAIS_PAPIER)) < 1e-9
    texte = B.rapport(T0 + 30 * 86400)
    assert "hausse_hebdo" in texte and "aucun droit d'ouvrir" in texte and "Signaux contre temoin" in texte


def test_beaucoup_de_positions_le_meme_jour_ne_font_pas_une_preuve(tmp_path, monkeypatch):
    B = _banc(tmp_path, monkeypatch)
    with open(B.EVAL, "w", encoding="utf-8") as f:          # 2 000 positions gagnantes, mais sur deux jours seulement
        for i in range(2000):
            f.write(json.dumps({"ts": T0 + i * 80, "ts_fin": T0 + i * 80 + 60, "genre": "signal", "strategie": "a", "sym": "BTCUSDT",
                                "sl_pct": 1.0, "sortie": "tp", "brut": 2.0, "net_papier": 1.8, "net_kraken": 0.4, "r": 1.8}) + "\n")
    st = B.bilan(T0 + 3 * 86400)["strategies"]["a"]
    assert st["n"] == 2000 and st["jours"] == 2 and st["bas"] is None and "trop tot" in B._avis(st)


def test_section_dans_le_compte_rendu_des_agents(tmp_path, monkeypatch):
    import agents_mille as AM
    import banc_essai as B
    monkeypatch.setattr(AM, "RACINE", str(tmp_path))
    assert AM._lignes_banc(T0) == []                                                    # banc jamais lance : aucune ligne
    monkeypatch.setattr(B, "EVAL", str(tmp_path / "banc_essai_eval.jsonl"))
    _remplir(B, 30, 1.0, 0.0)
    with open(tmp_path / "banc_essai_etat.json", "w") as f:
        json.dump({"ouvertes": [{"sym": "BTCUSDT"}], "total_ouvertes": 1801, "dernier": T0}, f)
    l = "\n".join(AM._lignes_banc(T0 + 30 * 86400))
    assert "BANC D'ENTRAÎNEMENT DU BOT" in l and "1 ouverte(s)" in l and "1801 depuis le début" in l
    assert "témoin (achat sans raison)" in l and "hausse_hebdo" in l and "mieux que le témoin" in l and "aucun droit d'ouvrir" in l
    assert "30 j" in l and "600 cas" in l and "1200 cas" in l
    _remplir(B, 3, 1.0, 0.0)                                                            # trois jours : rien n'est affirme
    l = "\n".join(AM._lignes_banc(T0 + 3 * 86400))
    assert l.count("trop tôt") == 4 and "mieux" not in l and "gagne" not in l
    with open(B.EVAL, "a", encoding="utf-8") as f:
        f.write("{ ligne cassee\n")
    assert len(AM._lignes_banc(T0 + 3 * 86400)) > 4                                     # une ligne abimee n'arrete rien
    assert "banc_essai" not in "".join(x for x in _lire("agents_mille.py").splitlines() if "import" in x)


def test_les_appels_du_bot_sont_ceux_de_l_installateur():
    import installer_ameliorations_13_12 as INST
    bot = _lire("paper_trading.py")
    assert bot.count(INST.ANCRE_BANC_TIC + INST.POSE_BANC_TIC) == 1 and bot.count(INST.ANCRE_BANC_BOUCLE + INST.POSE_BANC_BOUCLE) == 1
    assert _lire("cerveau.py").count(INST.POSE_CERVEAU) == 1 and INST.ANCRE_CERVEAU not in _lire("cerveau.py")
    sans = bot.replace(INST.POSE_BANC_TIC, "").replace(INST.POSE_BANC_BOUCLE, "")
    assert "banc_essai" not in sans
    texte, etat = INST.poser_banc(sans)
    assert etat == "pose" and texte == bot                                             # la pose redonne exactement le fichier du depot
    assert INST.poser_banc(bot) == (bot, "deja")
    assert INST.poser_banc(sans.replace("            tick()\n", "            tick( )\n"))[1].startswith("paper_trading.py du serveur n'a pas la forme attendue")
    cerveau = _lire("cerveau.py")
    avant = cerveau.replace(INST.POSE_CERVEAU, INST.ANCRE_CERVEAU)
    assert INST.corriger_cerveau(avant) == (cerveau, "pose") and INST.corriger_cerveau(cerveau) == (cerveau, "deja")
    assert INST.corriger_cerveau("x = 1\n")[1] == "cerveau.py du serveur n'a pas la forme attendue"
    assert INST.corriger_cerveau(avant.replace("positions, liquidites, memoire_txt", "positions, memoire_txt"))[1] == "cerveau.py du serveur n'a pas la forme attendue"


def test_le_cerveau_compte_les_liquidites_dans_le_plafond_de_risque():
    import porte_entree as pe
    positions = [{"symbole": "ALGOUSDT", "montant_eur": 150.0}, {"symbole": "XRPUSDT", "montant_eur": 150.0}]
    assert pe.risque_total_max({"positions": positions}) < pe.risque_total_max({"positions": positions, "liquidites": 700.0})
    assert pe.risque_total_max({"positions": positions, "liquidites": 700.0}) == round(max(pe.RISQUE_TOTAL_MAX, 1000.0 * pe.RISQUE_TOTAL_PCT / 100.0), 2)


def test_etape_7_pose_et_retrait(tmp_path, monkeypatch):
    import installer_ameliorations_13_12 as INST
    racine = tmp_path / "bot"
    racine.mkdir()
    bot, cerveau = _lire("paper_trading.py"), _lire("cerveau.py")
    avant_bot = bot.replace(INST.POSE_BANC_TIC, "").replace(INST.POSE_BANC_BOUCLE, "") + "# particularite du serveur\n"
    avant_cerveau = cerveau.replace(INST.POSE_CERVEAU, INST.ANCRE_CERVEAU) + "# particularite du serveur\n"
    (racine / "paper_trading.py").write_text(avant_bot, encoding="utf-8")
    (racine / "cerveau.py").write_text(avant_cerveau, encoding="utf-8")
    monkeypatch.setattr(INST, "RACINE", str(racine))
    monkeypatch.setattr(INST, "GARDE", str(racine / "sauvegardes_13_12"))
    monkeypatch.setattr(INST, "FICHE", str(racine / "sauvegardes_13_12" / "fiche.json"))
    monkeypatch.setattr(INST, "SANS_REDEMARRAGE", True)
    monkeypatch.setattr(INST, "_actif", lambda service: False)
    monkeypatch.setenv("SOURCE", RACINE)
    ok, texte = INST.etape_banc("x")
    assert ok and "banc pose" in texte and "plafond de risque du cerveau corrige" in texte
    pose = (racine / "paper_trading.py").read_text(encoding="utf-8")
    assert pose.count("banc_essai") == 3 and pose.endswith("# particularite du serveur\n")     # le reste du fichier du serveur est garde
    assert INST.POSE_CERVEAU in (racine / "cerveau.py").read_text(encoding="utf-8")
    assert (racine / "banc_essai.py").read_text(encoding="utf-8") == _lire("banc_essai.py")
    ok, texte = INST.etape_banc("x")                                                    # une deuxieme fois : rien ne change
    assert ok and "deja pose" in texte and (racine / "paper_trading.py").read_text(encoding="utf-8") == pose
    assert INST.retirer_banc() == 2
    assert (racine / "paper_trading.py").read_text(encoding="utf-8") == avant_bot
    assert (racine / "cerveau.py").read_text(encoding="utf-8") == avant_cerveau
    assert INST.retirer_banc() == 0
    (racine / "paper_trading.py").write_text("print('autre programme')\n", encoding="utf-8")   # forme inconnue : rien n'est touche
    ok, texte = INST.etape_banc("x")
    assert not ok and "rien n'a ete change" in texte and not (racine / "sauvegardes_13_12" / "paper_trading.py.avant_banc").exists()


def test_une_crypto_sortie_de_la_liste_du_bot_est_quand_meme_soldee(tmp_path, monkeypatch):
    B = _banc(tmp_path, monkeypatch)
    B.tic([{"symbole": "SOLUSDT", "strategie": "a", "sl_pct": 2.0}], PRIX, maintenant=T0, dire=None)
    demandes = []

    def hors(syms):
        demandes.append(set(syms))
        return {"SOLUSDT": 9.0}
    monkeypatch.setattr(B, "_prix_hors_liste", hors)
    out = B.tic([], {"BTCUSDT": 100.0}, maintenant=T0 + 60, dire=None)                 # SOL n'est plus dans les prix du bot
    assert demandes == [{"SOLUSDT"}] and out["soldees"] == 1
    e = B.lire_eval()[0]
    assert e["sortie"] == "sl" and abs(e["brut"] + 10.0) < 1e-6
    # sans aucun prix pendant quatre jours : sortie sans resultat, dite et non comptee
    monkeypatch.setattr(B, "_prix_hors_liste", lambda syms: {})
    B.tic([{"symbole": "ETHUSDT", "strategie": "a"}], PRIX, maintenant=T0 + 200, dire=None)
    out = B.tic([], {"BTCUSDT": 100.0}, maintenant=T0 + 200 + 97 * 3600, dire=None)
    assert out["soldees"] == 1 and B.bilan(T0 + 5 * 86400)["sans_prix"] == 1
    assert B.bilan(T0 + 5 * 86400)["strategies"]["a"]["n"] == 1 and "Non comptees : 1" in B.rapport(T0 + 5 * 86400)


def test_la_hausse_hebdomadaire_garde_sa_vraie_sortie(tmp_path, monkeypatch):
    import strategies_tendance as st
    B = _banc(tmp_path, monkeypatch)
    o = B.tic([{"symbole": "BTCUSDT", "strategie": "hausse_hebdo", "score": 2, "sl_large": 30.0}], PRIX, maintenant=T0, dire=None)["ouverte"]
    assert o["sl_pct"] == 30.0 and o["tp_pct"] is None and o["heures"] == float(st.BARRIERE_H) == 168.0
    monkeypatch.setenv("BANC_INTERVALLE_MIN", "100000")                               # plus d'ouverture : on regarde la sortie
    # +12 % apres deux jours : ni objectif ni duree de 24 h ne la soldent ; -31 % : le stop large ; sinon 7 jours
    B.tic([], dict(PRIX, BTCUSDT=112.0), maintenant=T0 + 2 * 86400, dire=None)
    assert not [x for x in B.lire_eval() if x["strategie"] == "hausse_hebdo"]
    B.tic([], dict(PRIX, BTCUSDT=112.0), maintenant=T0 + 7 * 86400 + 60, dire=None)
    e = [x for x in B.lire_eval() if x["strategie"] == "hausse_hebdo"][0]
    assert e["sortie"] == "temps" and abs(e["brut"] - 12.0) < 1e-6 and abs(e["r"] - (12.0 - B.FRAIS_PAPIER) / 30.0) < 1e-4
    assert "sans objectif, tenue 7 j" in B._fin(o)
