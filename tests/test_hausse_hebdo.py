"""Hausse hebdomadaire (10/12/2026) : le momentum hebdomadaire sans condition bitcoin, son stop large, sa taille, son installateur."""
import inspect
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
import installer_hausse_hebdo as inst  # noqa: E402
import journal_erreurs as je  # noqa: E402
import strategies_tendance as st  # noqa: E402


def _bougies(clotures, amplitude=0.03, en_cours=False, volume=10.0, age_j=2):
    n = len(clotures)
    fin = time.time() - (0 if en_cours else age_j * 86400)
    return [{"temps": fin - (n - 1 - k) * 86400, "ouverture": x, "haut": x * (1 + amplitude), "bas": x * (1 - amplitude), "cloture": x, "volume": volume}
            for k, x in enumerate(clotures)]


def _patch(monkeypatch, b1d, essai=None):
    monkeypatch.setattr(st, "_bougies", lambda sym, intervalle, n: b1d if intervalle == "1d" else [])
    monkeypatch.setattr(st, "_essai_recent", lambda sym, maintenant=None: essai)


HAUSSE = [100.0 + k for k in range(60)]
BAISSE = [200.0 - k for k in range(60)]


# ------------------------------------------------------------------ le signal
def test_signal_quand_la_crypto_monte_sur_28_jours(monkeypatch):
    _patch(monkeypatch, _bougies(HAUSSE))
    r = st.hausse_hebdo("XUSDT")
    assert r["signal"] is True
    assert r["r_pct"] == round((159.0 / 131.0 - 1) * 100, 2)
    assert "28 jours" in r["raison"] and "stop large" in r["raison"]


def test_pas_de_signal_quand_elle_baisse(monkeypatch):
    _patch(monkeypatch, _bougies(BAISSE))
    r = st.hausse_hebdo("XUSDT")
    assert r["signal"] is False and r["r_pct"] < 0 and "<= 0" in r["raison"]


def test_seule_la_bougie_terminee_compte(monkeypatch):
    # 59 jours plats a 100, puis une bougie EN COURS a 150 : la hausse n'existe pas encore a la cloture -> pas de signal
    _patch(monkeypatch, _bougies([100.0] * 59 + [150.0], en_cours=True))
    assert st.hausse_hebdo("XUSDT")["signal"] is False
    # la meme bougie une fois terminee -> signal
    _patch(monkeypatch, _bougies([100.0] * 59 + [150.0]))
    assert st.hausse_hebdo("XUSDT")["signal"] is True


def test_pas_de_signal_sans_assez_de_bougies_ni_sur_bougies_perimees(monkeypatch):
    _patch(monkeypatch, _bougies(HAUSSE[:20]))
    assert st.hausse_hebdo("XUSDT") == {"signal": False, "raison": "bougies journalieres insuffisantes", "r_pct": None, "sl_pct": None}
    _patch(monkeypatch, _bougies(HAUSSE, age_j=6))
    assert st.hausse_hebdo("XUSDT")["raison"] == "bougies journalieres trop anciennes"
    _patch(monkeypatch, [])
    assert st.hausse_hebdo("XUSDT")["signal"] is False


def test_volume_absent_bloque_mais_source_sans_volume_ne_bloque_pas(monkeypatch):
    b = _bougies(HAUSSE)
    for x in b[-5:]:
        x["volume"] = 0.0
    _patch(monkeypatch, b)
    assert st.hausse_hebdo("XUSDT")["raison"] == "volume absent sur la derniere semaine"
    _patch(monkeypatch, _bougies(HAUSSE, volume=None))   # une source qui ne donne aucun volume ne ferme pas la strategie
    assert st.hausse_hebdo("XUSDT")["signal"] is True


def test_aucune_condition_sur_le_bitcoin(monkeypatch):
    for f in (st.hausse_hebdo, st.hausse_hebdo_active, st.stop_large, st._stop_large_pct):
        code = inspect.getsource(f).split('"""')[-1].lower()
        assert "btc" not in code and "bitcoin" not in code and "_ema(" not in code and "au_dessus_ema" not in code
    demandes = []
    monkeypatch.setattr(st, "_bougies", lambda sym, intervalle, n: demandes.append(sym) or _bougies(HAUSSE))
    monkeypatch.setattr(st, "_essai_recent", lambda sym, maintenant=None: None)
    assert st.hausse_hebdo("XUSDT")["signal"] is True and demandes == ["XUSDT"]   # seules les bougies de la crypto sont lues


# ------------------------------------------------------------------ le stop large
def test_stop_large_deux_fois_l_amplitude_de_14_jours(monkeypatch):
    b = _bougies([100.0] * 60, amplitude=0.03)          # amplitude vraie = 6 par jour, cloture 100 -> ATR 6 % -> stop 12 %
    _patch(monkeypatch, b)
    assert st.stop_large("XUSDT") == 12.0


def test_stop_large_borne_entre_3_et_30(monkeypatch):
    _patch(monkeypatch, _bougies([100.0] * 60, amplitude=0.001))
    assert st.stop_large("XUSDT") == st.HEBDO_SL_MIN == 3.0
    _patch(monkeypatch, _bougies([100.0] * 60, amplitude=0.2))
    assert st.stop_large("XUSDT") == st.HEBDO_SL_MAX == 30.0


def test_stop_large_inconnu_si_une_bougie_manque(monkeypatch):
    b = _bougies([100.0] * 60)
    b[-5]["haut"] = None
    _patch(monkeypatch, b)
    assert st.stop_large("XUSDT") is None
    _patch(monkeypatch, [])
    assert st.stop_large("XUSDT") is None


# ------------------------------------------------------------------ un essai par crypto par 7 jours
def _portefeuille(tmp_path, monkeypatch, positions=(), historique=()):
    monkeypatch.setattr(st, "DOSSIER", str(tmp_path))
    (tmp_path / "paper_trading.json").write_text(json.dumps({"positions": list(positions), "historique": list(historique)}))


def _il_y_a(jours):
    return (datetime.now() - timedelta(days=jours)).strftime("%Y-%m-%d %H:%M")


def test_pause_de_7_jours_apres_un_essai(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "_bougies", lambda sym, intervalle, n: _bougies(HAUSSE))
    _portefeuille(tmp_path, monkeypatch, historique=[{"symbole": "XUSDT", "strategie": "hausse_hebdo", "date_ouverture": _il_y_a(2)}])
    r = st.hausse_hebdo("XUSDT")
    assert r["signal"] is False and "un essai par crypto par 7 jours" in r["raison"]
    assert st.hausse_hebdo("YUSDT")["signal"] is True                       # une autre crypto n'est pas concernee
    _portefeuille(tmp_path, monkeypatch, historique=[{"symbole": "XUSDT", "strategie": "hausse_hebdo", "date_ouverture": _il_y_a(7.1)}])
    assert st.hausse_hebdo("XUSDT")["signal"] is True                       # la semaine est finie : nouvel essai permis
    _portefeuille(tmp_path, monkeypatch, historique=[{"symbole": "XUSDT", "strategie": "tsmom", "date_ouverture": _il_y_a(1)}])
    assert st.hausse_hebdo("XUSDT")["signal"] is True                       # les trades d'une autre strategie ne comptent pas


def test_position_ouverte_bloque_et_portefeuille_illisible_aussi(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "_bougies", lambda sym, intervalle, n: _bougies(HAUSSE))
    _portefeuille(tmp_path, monkeypatch, positions=[{"symbole": "XUSDT", "strategie": "hausse_hebdo", "date_ouverture": _il_y_a(3)}])
    assert st.hausse_hebdo("XUSDT")["signal"] is False
    (tmp_path / "paper_trading.json").write_text("{pas du json")
    r = st.hausse_hebdo("XUSDT")
    assert r["signal"] is False and "portefeuille illisible" in r["raison"]
    os.remove(tmp_path / "paper_trading.json")
    assert st.hausse_hebdo("XUSDT")["signal"] is True                       # pas de portefeuille : rien a compter


# ------------------------------------------------------------------ le branchement dans le bot
def test_signaux_au_format_du_bot_et_interrupteurs(monkeypatch):
    _patch(monkeypatch, _bougies(HAUSSE))
    monkeypatch.setattr(st, "donchian", lambda sym, b1d=None: {"signal": False})
    monkeypatch.setattr(st, "tsmom", lambda sym, b1d=None: {"signal": False})
    monkeypatch.setattr(st, "_env", lambda nom, defaut: defaut)
    s = st.signaux("XUSDT", 12.5, nom="X")
    assert [x["strategie"] for x in s] == ["hausse_hebdo"]
    assert s[0]["source"] == "tendance" and s[0]["prix_entree"] == 12.5 and s[0]["score"] == 2 and s[0]["sl_large"] == st.stop_large("XUSDT")
    monkeypatch.setattr(st, "_env", lambda nom, defaut: "0" if nom == "HAUSSE_HEBDO" else defaut)
    assert st.signaux("XUSDT", 12.5) == [] and st.actif()                    # HAUSSE_HEBDO=0 coupe cette strategie seule
    monkeypatch.setattr(st, "_env", lambda nom, defaut: "0" if nom == "TENDANCE" else defaut)
    assert st.signaux("XUSDT", 12.5) == [] and not st.hausse_hebdo_active()  # TENDANCE=0 coupe tout


def test_famille_tendance_et_pas_de_sortie_propre():
    assert st.TENDANCE == ("donchian_breakout", "tsmom", "hausse_hebdo")
    assert st.est_tendance("hausse_hebdo") and not st.est_tendance("momentum")
    fin, pourquoi = st.sortie({"strategie": "hausse_hebdo", "symbole": "XUSDT"})
    assert fin is False and "7 jours" in pourquoi
    assert je._famille({"strategie": "hausse_hebdo"}) == "tendance"


def test_le_nom_n_est_pas_sur_la_liste_des_perdantes():
    import registre_strategies as rs
    assert "hausse_hebdo" not in rs.perdantes_longues()
    assert "momentum" not in "hausse_hebdo"


# ------------------------------------------------------------------ la taille et le risque (journal_erreurs.preparer_entree)
def _entree(monkeypatch, strategie, stop_large, liquidites=1000.0, thompson=1.0, sl_court=2.5, risque=1.0):
    import porte_entree
    import registre_strategies
    import stop_atr
    vu = {}
    monkeypatch.setattr(je, "contexte_entree", lambda sym, prix: {"atr_pct": 1.2})
    monkeypatch.setattr(je, "regles_bloquent", lambda ctx, exemptees=(): (False, ""))
    monkeypatch.setattr(porte_entree, "regime_actuel", lambda sym: {"mode": "normal"})
    monkeypatch.setattr(stop_atr, "calculer", lambda atr, liq, liq_min, regime="normal", strategie=None: {
        "sl_pct": sl_court, "tp_pct": sl_court * 2, "barriere_h": 24, "montant": round(risque / ((sl_court + 0.2) / 100), 2), "risque_eur": risque, "raison": "stop court"})
    monkeypatch.setattr(registre_strategies, "facteur_taille", lambda strat, regime=None: thompson)
    monkeypatch.setattr(st, "stop_large", lambda sym, b1d=None: stop_large)

    def porte(sym, prix, ctx, pf, montant, sl_pct=None, strategie=None, risque_nouveau=1.0):
        vu.update(montant=montant, sl=sl_pct, risque=risque_nouveau, strategie=strategie)
        return {"ok": True, "raison": "", "infos": {}}
    monkeypatch.setattr(porte_entree, "verifier", porte)
    return je.preparer_entree("XUSDT", 10.0, 50.0, liquidites, 200.0, strategie=strategie), vu


def test_taille_portee_au_minimum_et_vrai_risque_annonce_a_la_porte(monkeypatch):
    r, vu = _entree(monkeypatch, "hausse_hebdo", 15.0)
    assert r["ok"] is True and r["sl_pct"] == 15.0 and r["tp_pct"] == 45.0 and r["barriere_h"] == 168
    assert r["montant"] == je.MONTANT_MIN == 10.0                 # 1 EUR / 15,2 % = 6,58 EUR -> porte au minimum
    assert vu == {"montant": 10.0, "sl": 15.0, "risque": 1.52, "strategie": "hausse_hebdo"}
    assert "taille portee au minimum" in r["raison"] and "1.52 EUR" in r["raison"]


def test_taille_normale_quand_le_stop_est_plus_serre(monkeypatch):
    r, vu = _entree(monkeypatch, "hausse_hebdo", 4.8)
    assert r["montant"] == 20.0 and vu["risque"] == 1.0 and "minimum" not in r["raison"]   # 1 EUR / (4,8 + 0,2) %
    r, vu = _entree(monkeypatch, "hausse_hebdo", 4.8, thompson=1.5)
    assert r["montant"] == 30.0 and vu["risque"] == 1.5


def test_pire_cas_stop_de_30_pour_cent(monkeypatch):
    r, vu = _entree(monkeypatch, "hausse_hebdo", 30.0, thompson=1.5)
    assert r["ok"] is True and r["montant"] == 10.0 and vu["risque"] == 3.02   # jamais plus de 3,02 EUR au stop avec 10 EUR


def test_refus_si_stop_inconnu_si_plafond_depasse_ou_si_pas_de_liquidite(monkeypatch):
    r, vu = _entree(monkeypatch, "hausse_hebdo", None)
    assert r["ok"] is False and "stop large incalculable" in r["raison"] and vu == {}
    r, vu = _entree(monkeypatch, "hausse_hebdo", 30.0, liquidites=250.0)         # plafond 1 % de 250 = 2,50 EUR < 3,02 EUR
    assert r["ok"] is False and "plafond" in r["raison"] and vu == {}
    r, vu = _entree(monkeypatch, "hausse_hebdo", 15.0, liquidites=205.0)         # 5 EUR au-dessus de la reserve de 200 EUR
    assert r["ok"] is False and "minimum" in r["raison"] and vu == {}


def test_la_porte_garde_le_dernier_mot(monkeypatch):
    import porte_entree
    r, _vu = _entree(monkeypatch, "hausse_hebdo", 15.0)
    monkeypatch.setattr(porte_entree, "verifier", lambda *a, **k: {"ok": False, "raison": "garde de baisse", "infos": {}})
    r = je.preparer_entree("XUSDT", 10.0, 50.0, 1000.0, 200.0, strategie="hausse_hebdo")
    assert r["ok"] is False and r["raison"] == "PORTE: garde de baisse"


def test_les_autres_strategies_de_tendance_ne_changent_pas(monkeypatch):
    r, vu = _entree(monkeypatch, "tsmom", 15.0)
    assert r["sl_pct"] == 2.5 and r["tp_pct"] == 7.5 and r["barriere_h"] == 168 and r["montant"] == 37.04 and vu["risque"] == 1.0
    r, vu = _entree(monkeypatch, "ia_autonome", 15.0)
    assert r["sl_pct"] == 2.5 and r["tp_pct"] == 5.0 and r["barriere_h"] == 24 and vu["sl"] == 2.5


# ------------------------------------------------------------------ l'installateur
def _actuel(nom):
    """Le fichier du depot sans la couche posee par-dessus le 25/12 (equipe de hausse_hebdo : tenue propre, crochet
    d'essai), qui retouche des lignes posees ici. Pour defaire hausse_hebdo, on defait d'abord cette couche."""
    import installer_equipe_hebdo as equipe
    texte = open(os.path.join(RACINE, nom), encoding="utf-8").read()
    for fichier, blocs in equipe.RETOUCHES:
        if fichier == nom:
            texte, etat = equipe.retirer(texte, blocs)
            assert etat == "retire"
    return texte


def _avant(nom, blocs):
    texte, etat = inst.retirer(_actuel(nom), blocs)
    assert etat == "retire"
    return texte


def test_depot_deja_pose_et_ancres_uniques_dans_la_version_d_avant():
    for nom, blocs in (("strategies_tendance.py", inst.BLOCS_TENDANCE), ("journal_erreurs.py", inst.BLOCS_JOURNAL)):
        actuel = _actuel(nom)
        assert inst.poser(actuel, blocs) == (actuel, "deja")
        avant = _avant(nom, blocs)
        assert "hausse_hebdo" not in avant
        assert [avant.count(a) for a, _n in blocs] == [1] * len(blocs)
        assert inst.poser(avant, blocs) == (actuel, "pose")
        assert inst.retirer(avant, blocs) == (avant, "absent")


def test_installateur_s_arrete_sur_une_version_inconnue_ou_a_moitie_posee():
    avant = _avant("strategies_tendance.py", inst.BLOCS_TENDANCE)
    double = avant + inst.T5_ANCIEN
    assert inst.poser(double, inst.BLOCS_TENDANCE) == (double, "le bloc attendu numero 5 est present 2 fois au lieu d'une")
    moitie = avant.replace(inst.T1_ANCIEN, inst.T1_NOUVEAU)
    texte, etat = inst.poser(moitie, inst.BLOCS_TENDANCE)
    assert texte == moitie and etat.startswith("une partie seulement")
    assert inst.retirer(moitie, inst.BLOCS_TENDANCE)[0] == moitie


def test_installateur_ne_touche_que_deux_fichiers_de_code_et_garde_les_filtres():
    code = open(os.path.join(RACINE, "installer_hausse_hebdo.py"), encoding="utf-8").read()
    for interdit in ("porte_entree.py", "paper_trading.py", "protection_capital", "PORTE_", "kraken_reel", "rejeu_historique", "rejeu_modeles"):
        assert interdit not in code, interdit
    for _ancien, nouveau in inst.BLOCS_TENDANCE + inst.BLOCS_JOURNAL:
        assert "BTC" not in nouveau.upper().replace("BITCOIN", "")


def _lancer(cible, *args, **env):
    e = {k: v for k, v in os.environ.items() if k not in ("SANS_DROIT", "PYTHONPATH")}
    e.update(CIBLE=str(cible), SANS_REDEMARRAGE="1", **env)
    r = subprocess.run([sys.executable, "-B", os.path.join(RACINE, "installer_hausse_hebdo.py")] + list(args), capture_output=True, text=True, timeout=240, env=e)
    return r.returncode, r.stdout + r.stderr


FAUX_REGISTRE = '''import json, os
F = os.path.join(os.path.dirname(os.path.abspath(__file__)), "registre_strategies.json")
def _d():
    return json.load(open(F)) if os.path.isfile(F) else {"droits": []}
def donner_droit(s, actif=True, motif=""):
    d = _d(); d["droits"] = sorted(set(d["droits"]) | {s}) if actif else [x for x in d["droits"] if x != s]
    json.dump(d, open(F, "w"))
def a_le_droit(s):
    return s in _d()["droits"]
def statut(s):
    return "candidate"
'''


def _dossier_bot(tmp_path, casse=False):
    (tmp_path / "strategies_tendance.py").write_text(_avant("strategies_tendance.py", inst.BLOCS_TENDANCE), encoding="utf-8")
    journal = "import strategies_tendance\n" + ("import module_qui_n_existe_pas\n" if casse else "") + "def preparer_entree():\n" + inst.J1_ANCIEN + "    return None\n"
    (tmp_path / "journal_erreurs.py").write_text(journal, encoding="utf-8")
    (tmp_path / "registre_strategies.py").write_text(FAUX_REGISTRE, encoding="utf-8")
    (tmp_path / "registre_strategies.json").write_text(json.dumps({"droits": ["donchian_breakout"]}))
    return {n: (tmp_path / n).read_text(encoding="utf-8") for n in ("strategies_tendance.py", "journal_erreurs.py", "registre_strategies.json")}


def test_pose_puis_deja_puis_annuler_de_bout_en_bout(tmp_path):
    avant = _dossier_bot(tmp_path)
    rc, sortie = _lancer(tmp_path)
    assert rc == 0 and "HAUSSE_HEBDO_POSEE : la strategie est en place." in sortie, sortie
    assert json.loads((tmp_path / "registre_strategies.json").read_text())["droits"] == ["donchian_breakout", "hausse_hebdo"]
    assert (tmp_path / "strategies_tendance.py").read_text(encoding="utf-8") == _actuel("strategies_tendance.py")
    assert inst.J1_NOUVEAU in (tmp_path / "journal_erreurs.py").read_text(encoding="utf-8")
    gardes = sorted(os.listdir(tmp_path / "sauvegardes" / "hausse_hebdo"))
    assert len(gardes) == 1 and sorted(os.listdir(tmp_path / "sauvegardes" / "hausse_hebdo" / gardes[0])) == ["journal_erreurs.py", "registre_strategies.json", "strategies_tendance.py"]
    rc, sortie = _lancer(tmp_path)
    assert rc == 0 and "deja posee et a le droit d'ouvrir" in sortie and len(os.listdir(tmp_path / "sauvegardes" / "hausse_hebdo")) == 1
    rc, sortie = _lancer(tmp_path, "annuler")
    assert rc == 0 and "HAUSSE_HEBDO_ANNULEE" in sortie, sortie
    assert json.loads((tmp_path / "registre_strategies.json").read_text())["droits"] == ["donchian_breakout"]
    for nom in ("strategies_tendance.py", "journal_erreurs.py"):
        assert (tmp_path / nom).read_text(encoding="utf-8") == avant[nom]
    rc, sortie = _lancer(tmp_path, "annuler")
    assert rc == 0 and "Rien a annuler" in sortie


def test_sans_droit_pose_le_code_seul(tmp_path):
    avant = _dossier_bot(tmp_path)
    rc, sortie = _lancer(tmp_path, SANS_DROIT="1")
    assert rc == 0 and "la strategie signale mais n'ouvre pas" in sortie
    assert (tmp_path / "registre_strategies.json").read_text() == avant["registre_strategies.json"]


def test_retour_arriere_si_le_code_pose_ne_se_charge_pas(tmp_path):
    avant = _dossier_bot(tmp_path, casse=True)
    rc, sortie = _lancer(tmp_path)
    assert rc == 1 and "RETOUR ARRIERE" in sortie and "HAUSSE_HEBDO_POSEE" not in sortie, sortie
    for nom, texte in avant.items():
        assert (tmp_path / nom).read_text(encoding="utf-8") == texte


def test_arret_sans_rien_changer_sur_un_fichier_inconnu(tmp_path):
    avant = _dossier_bot(tmp_path)
    (tmp_path / "journal_erreurs.py").write_text("def preparer_entree():\n    return None\n", encoding="utf-8")
    rc, sortie = _lancer(tmp_path)
    assert rc == 1 and "Ce n'est pas une version connue" in sortie and "Rien n'a ete change." in sortie
    assert (tmp_path / "strategies_tendance.py").read_text(encoding="utf-8") == avant["strategies_tendance.py"]
    assert not (tmp_path / "sauvegardes").exists()
    rc, sortie = _lancer(tmp_path, "etat")
    assert rc == 1 and "n'est pas posee" in sortie


# ------------------------------------------------------------------ la tenue de la position dans la boucle de sorties du bot
def _sorties(monkeypatch, variation_pct, age_h, pic=None):
    import paper_trading as pt
    fermees = []
    monkeypatch.setattr(pt, "fermer_position", lambda pf, pos, prix, raison, var: fermees.append((raison, round(var, 2))))
    monkeypatch.setattr(pt.time, "sleep", lambda s: None)
    pos = {"symbole": "XUSDT", "nom": "X", "marche": "crypto", "strategie": "hausse_hebdo", "source": "tendance", "prix_entree": 100.0,
           "quantite": 0.1, "montant_eur": 10.0, "sl_risque": 15.0, "tp_risque": 45.0, "barriere_h": 168,
           "date_ouverture": (datetime.now() - timedelta(hours=age_h)).strftime("%Y-%m-%d %H:%M")}
    if pic is not None:
        pos["pic_pct"] = pic
    pt.verifier_sorties({"positions": [pos], "liquidites": 990.0, "historique": []}, {"XUSDT": 100.0 * (1 + variation_pct / 100.0)})
    return fermees


def test_position_tenue_malgre_une_baisse_de_8_pour_cent(monkeypatch):
    # -8 % apres 3 jours : au-dela de tous les stops courts du bot (0,8 a 3 %), mais sous le stop large de 15 % -> tenue
    assert _sorties(monkeypatch, -8.0, 72) == []
    assert _sorties(monkeypatch, +6.0, 30) == []          # un gain de +6 % n'est pas encaisse avant la semaine


def test_position_fermee_au_stop_large_et_a_la_barriere_de_7_jours(monkeypatch):
    f = _sorties(monkeypatch, -16.0, 72)
    assert len(f) == 1 and f[0][0].startswith("SL-EXEC") and "[tendance]" in f[0][0] and -15.2 < f[0][1] < -15.0
    f = _sorties(monkeypatch, +4.0, 169)
    assert len(f) == 1 and f[0][0].startswith("BARRIERE-TEMPS") and f[0][1] == 4.0
    f = _sorties(monkeypatch, -3.0, 169)
    assert len(f) == 1 and f[0][0].startswith("BARRIERE-TEMPS")
