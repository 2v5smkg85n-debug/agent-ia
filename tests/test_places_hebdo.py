"""Places de hausse_hebdo (25/12/2026) : 20 places, 10 de plus tous les 5 trades gagnants, pour cette strategie seule.
Aucun appel reseau dans ces tests."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
import installer_places_hebdo as inst  # noqa: E402
import places_hebdo as ph  # noqa: E402

REGLAGES = ("HEBDO_PLACES", "HEBDO_PLACES_PAS", "HEBDO_PLACES_GAGNANTS", "HEBDO_PLACES_DEPUIS", "HEBDO_PLACES_MAX")


@pytest.fixture
def sans_regle(monkeypatch):
    for k in REGLAGES:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(ph, "_reglage", lambda nom, defaut: (os.environ.get(nom) or defaut))


@pytest.fixture
def regle(monkeypatch, sans_regle):
    monkeypatch.setenv("HEBDO_PLACES", "20")
    monkeypatch.setenv("HEBDO_PLACES_PAS", "10")
    monkeypatch.setenv("HEBDO_PLACES_GAGNANTS", "5")


def trade(sym, gain, ouv="2026-12-26 10:00", ferm="2027-01-02 10:00", strategie="hausse_hebdo"):
    return {"symbole": sym, "gain_eur": gain, "strategie": strategie, "date_ouverture": ouv, "date_fermeture": ferm, "raison": "BARRIERE-TEMPS"}


def portefeuille(fermes=(), partiels=(), ouvertes=0, autres=0):
    """fermes : fermetures completes (dans historique ET trades_fermes, comme le bot) ; partiels : ventes partielles."""
    pos = [{"symbole": "H%dUSDT" % k, "marche": "crypto", "strategie": "hausse_hebdo", "montant_eur": 10.0, "sl_risque": 23.0} for k in range(ouvertes)]
    pos += [{"symbole": "A%dUSDT" % k, "marche": "crypto", "strategie": "rsi_oversold", "montant_eur": 90.0, "sl_risque": 2.5} for k in range(autres)]
    return {"liquidites": 800.0, "positions": pos, "historique": list(fermes), "trades_fermes": list(partiels) + list(fermes)}


def gagnes(n, perdus=0):
    return [trade("G%dUSDT" % k, 0.5) for k in range(n)] + [trade("P%dUSDT" % k, -1.5) for k in range(perdus)]


# ------------------------------------------------------------------ la regle
def test_sans_reglage_rien_ne_change(sans_regle):
    assert not ph.actif() and ph.places(portefeuille(gagnes(50))) == 0
    assert not ph.concerne("hausse_hebdo")
    assert "coupee" in ph.texte_etat(portefeuille())
    os.environ["HEBDO_PLACES"] = "0"
    try:
        assert not ph.actif()
    finally:
        del os.environ["HEBDO_PLACES"]


def test_vingt_places_puis_dix_de_plus_tous_les_cinq_gagnants(regle):
    assert ph.actif() and ph.concerne("hausse_hebdo") and ph.concerne(" Hausse_Hebdo ")
    assert not ph.concerne("rsi_oversold") and not ph.concerne(None)
    attendu = {0: 20, 1: 20, 4: 20, 5: 30, 9: 30, 10: 40, 14: 40, 15: 50, 29: 70, 30: 80, 31: 80, 60: 80}
    for n, places in attendu.items():
        assert ph.places(portefeuille(gagnes(n))) == places, n
    assert ph.places(portefeuille(gagnes(4, perdus=30))) == 20          # les perdants n'ouvrent rien et ne retirent rien
    assert ph.places(portefeuille(gagnes(5, perdus=30))) == 30


def test_plafond_et_reglages_bornes(regle, monkeypatch):
    monkeypatch.setenv("HEBDO_PLACES_MAX", "25")
    assert ph.places(portefeuille(gagnes(10))) == 25
    monkeypatch.setenv("HEBDO_PLACES_MAX", "80")
    monkeypatch.setenv("HEBDO_PLACES", "pas un nombre")
    assert not ph.actif()                                              # reglage illisible : regle coupee, anciens plafonds
    monkeypatch.setenv("HEBDO_PLACES", "20")
    monkeypatch.setenv("HEBDO_PLACES_GAGNANTS", "0")
    assert ph.gagnants_par_palier() == 1                               # jamais de division par zero
    monkeypatch.setenv("HEBDO_PLACES_PAS", "0")
    assert ph.places(portefeuille(gagnes(40))) == 20


def test_seuls_les_trades_hausse_hebdo_gagnants_et_recents_comptent(regle, monkeypatch):
    fermes = gagnes(3) + [trade("XUSDT", 4.0, strategie="rsi_oversold"), trade("YUSDT", 9.0, strategie="ia_autonome"),
                          trade("ZUSDT", 0.0), trade("VIEUXUSDT", 2.6, ouv="2026-12-11 18:05", ferm="2026-12-18 18:05")]
    pf = portefeuille(fermes)
    assert ph.gagnants(pf) == 4                                        # sans date de depart, le vieux trade compte
    monkeypatch.setenv("HEBDO_PLACES_DEPUIS", "2026-12-25T14:30")       # ecrit avec un T dans .env
    assert ph.depuis() == "2026-12-25 14:30" and ph.gagnants(pf) == 3
    assert ph.gagnants({}) == 0 and ph.gagnants({"historique": None, "trades_fermes": None}) == 0
    assert ph.gagnants({"historique": ["n'importe quoi", {"strategie": "hausse_hebdo", "gain_eur": "abc"}]}) == 0


def test_une_position_vendue_en_plusieurs_fois_compte_une_fois(regle):
    part = dict(trade("AUSDT", 2.0, ferm="2026-12-30 10:00"), raison="PARTIAL-TP")
    fin = trade("AUSDT", -0.5)
    assert ph.gagnants(portefeuille([fin], [part])) == 1               # +2,00 puis -0,50 : gagnante, une seule fois
    part2 = dict(trade("BUSDT", 0.2, ferm="2026-12-30 10:00"), raison="PARTIAL-TP")
    assert ph.gagnants(portefeuille([trade("BUSDT", -1.0)], [part2])) == 0   # +0,20 puis -1,00 : perdante
    assert ph.gagnants(portefeuille([], [part])) == 0                  # vente partielle seule : la position est encore ouverte
    # deux essais sur la meme crypto a deux dates : deux trades
    deux = [trade("CUSDT", 0.5, ouv="2026-12-26 10:00"), trade("CUSDT", 0.7, ouv="2027-01-03 10:00", ferm="2027-01-10 10:00")]
    assert ph.gagnants(portefeuille(deux)) == 2
    # « historique » absent de trades_fermes (vieille ligne) : le gain de la fermeture fait foi
    assert ph.gagnants({"historique": [trade("DUSDT", 0.4)], "trades_fermes": []}) == 1


def test_verdict_et_texte(regle):
    v = ph.verdict(portefeuille(gagnes(5), ouvertes=29, autres=3))
    assert v == {"places": 30, "ouvertes": 29, "gagnants": 5, "ok": True, "raison": ""}
    v = ph.verdict(portefeuille(gagnes(5), ouvertes=30))
    assert not v["ok"] and v["raison"].startswith("places hausse_hebdo: deja 30 positions ouvertes (max 30")
    t = ph.texte_etat(portefeuille(gagnes(3), ouvertes=2))
    assert "Places hausse_hebdo : 20" in t and "ouvertes : 2 sur 20" in t and "encore 2 trades gagnants" in t and "aucun gain" in t
    assert "encore 1 trade gagnant\n" in ph.texte_etat(portefeuille(gagnes(4))) + "\n"
    assert "Plafond atteint" in ph.texte_etat(portefeuille(gagnes(30)))


# ------------------------------------------------------------------ le registre
def test_registre_les_places_remplacent_la_limite_de_probation(regle, monkeypatch):
    import registre_strategies as rs
    monkeypatch.setattr(rs, "statut", lambda strat: "probation")
    assert rs.autorisee("hausse_hebdo", portefeuille(ouvertes=19)) == (True, "probation")
    ok, why = rs.autorisee("hausse_hebdo", portefeuille(ouvertes=20))
    assert not ok and why.startswith("places hausse_hebdo")
    assert rs.autorisee("hausse_hebdo", portefeuille(gagnes(5), ouvertes=20))[0]          # 5 gagnants : 30 places
    ok, why = rs.autorisee("donchian_breakout", portefeuille(autres=0, ouvertes=0) | {"positions": [{"strategie": "donchian_breakout"}]})
    assert not ok and "probation: 1 position max" in why                                  # les autres strategies : inchangees
    monkeypatch.setattr(rs, "statut", lambda strat: "active")                              # active : les places jouent encore
    assert not rs.autorisee("hausse_hebdo", portefeuille(ouvertes=20))[0]
    monkeypatch.setattr(rs, "statut", lambda strat: "retiree")
    assert not rs.autorisee("hausse_hebdo", portefeuille())[0]                             # retiree : jamais


def test_registre_sans_la_regle_la_limite_d_avant_joue(sans_regle, monkeypatch):
    import registre_strategies as rs
    monkeypatch.delenv("HAUSSE_HEBDO_MAX_POSITIONS", raising=False)
    monkeypatch.setattr(rs, "statut", lambda strat: "probation")
    assert rs.autorisee("hausse_hebdo", portefeuille(ouvertes=0))[0]
    ok, why = rs.autorisee("hausse_hebdo", portefeuille(ouvertes=1))
    assert not ok and "probation: 1 position max" in why


# ------------------------------------------------------------------ la porte
@pytest.fixture
def porte(monkeypatch):
    import porte_entree as pe
    for k in ("PORTE_BAISSE", "BAISSE_MAX_POSITIONS", "BAISSE_STOPS_MAX", "BAISSE_STOPS_H", "PORTE_AUTO_LIMITES", "PORTE_CHALEUR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(pe, "_reglage", lambda nom, defaut: float(defaut))
    monkeypatch.setattr(pe, "tendance_lente_btc", lambda: {"haussiere": False, "ecart_pct": -19.3})
    monkeypatch.setattr(pe, "_journaliser", lambda rec: None)
    monkeypatch.setattr(pe, "filtres_desarmes", lambda: {"tendance_lente"})
    monkeypatch.setattr(pe, "fenetre_interdite", lambda maintenant=None: (False, ""))
    monkeypatch.setattr(pe, "regime_actuel", lambda sym="BTCUSDT": {"mode": "tendance"})
    monkeypatch.setattr(pe, "cadence", lambda pf, sym: {"ok": True, "raison": "", "depuis_h": None, "n_jour": 0})
    return pe


PLAFONDS = ("garde de baisse", "deja", "risque total", "places hausse_hebdo")


def _porte(pe, pf, strategie):
    v = pe.verifier("ALGOUSDT", 0.1, {}, pf, 10.0, 23.0, strategie=strategie, risque_nouveau=2.3)
    return v, str(v.get("raison") or "")


def test_porte_hausse_hebdo_passe_la_ou_les_autres_sont_arretees(regle, porte):
    pf = portefeuille(ouvertes=12)                       # 12 positions, 27,60 EUR de risque ouvert, bitcoin sous sa moyenne
    v, raison = _porte(porte, pf, "hausse_hebdo")
    assert not raison.startswith(PLAFONDS), raison
    assert v["infos"]["verdicts"]["chaleur"] is True and v["infos"]["places_hebdo"] == {"places": 20, "ouvertes": 12, "gagnants": 0}
    assert v["infos"]["verdicts"]["baisse"] is False     # ce que la garde aurait dit reste note pour le bilan
    for autre in ("rsi_oversold", "ia_autonome", "donchian_breakout"):
        v, raison = _porte(porte, pf, autre)
        assert not v["ok"] and raison.startswith("deja 12 positions crypto ouvertes (max 4"), raison
        assert "places_hebdo" not in v["infos"]
    v, raison = _porte(porte, portefeuille(ouvertes=2), "rsi_oversold")
    assert not v["ok"] and raison.startswith("garde de baisse: deja 2 positions")


def test_porte_places_pleines_et_deux_stops_bloquent_hausse_hebdo(regle, porte):
    v, raison = _porte(porte, portefeuille(ouvertes=20), "hausse_hebdo")
    assert not v["ok"] and raison.startswith("places hausse_hebdo: deja 20") and v["infos"]["verdicts"]["chaleur"] is False
    v, raison = _porte(porte, portefeuille(gagnes(5), ouvertes=20), "hausse_hebdo")
    assert not raison.startswith(PLAFONDS), raison       # 5 gagnants : 30 places
    # deux stops dans les 24 heures : la garde de baisse arrete aussi hausse_hebdo
    il_y_a = lambda h: (datetime.now() - timedelta(hours=h)).strftime("%Y-%m-%d %H:%M")  # noqa: E731
    pf = portefeuille(ouvertes=3)
    pf["trades_fermes"] = [{"gain_eur": -2.3, "raison": "SL-EXEC (perte)", "date_fermeture": il_y_a(3), "strategie": "hausse_hebdo"},
                           {"gain_eur": -2.1, "raison": "SL-EXEC (perte)", "date_fermeture": il_y_a(1), "strategie": "hausse_hebdo"}]
    v, raison = _porte(porte, pf, "hausse_hebdo")
    assert not v["ok"] and raison.startswith("garde de baisse: 2 stops"), raison


def test_porte_sans_la_regle_rien_ne_change(sans_regle, porte):
    v, raison = _porte(porte, portefeuille(ouvertes=2), "hausse_hebdo")
    assert not v["ok"] and raison.startswith("garde de baisse: deja 2 positions") and "places_hebdo" not in v["infos"]
    v, raison = _porte(porte, portefeuille(ouvertes=4), "hausse_hebdo")
    assert not v["ok"] and raison.startswith("deja 4 positions crypto")


def test_porte_module_en_panne_les_anciens_plafonds_jouent(regle, porte, monkeypatch):
    monkeypatch.setattr(ph, "verdict", lambda pf=None: 1 / 0)
    v, raison = _porte(porte, portefeuille(ouvertes=4), "hausse_hebdo")
    assert not v["ok"] and raison.startswith("deja 4 positions crypto"), raison


# ------------------------------------------------------------------ le bot
def test_bot_le_plafond_de_cinq_ne_s_ouvre_que_pour_hausse_hebdo(regle, monkeypatch):
    import paper_trading as pt
    assert pt.MAX_POSITIONS == 5 and pt.LIQUIDITE_MIN == 200.0 and pt.MAX_NOUVELLES_PAR_CYCLE == 1
    assert pt._places_hebdo() is True
    assert pt._places_hebdo({"strategie": "hausse_hebdo"}) is True
    assert pt._places_hebdo({"strategie": "ia_autonome"}) is False and pt._places_hebdo({}) is False
    monkeypatch.setenv("HEBDO_PLACES", "0")
    assert pt._places_hebdo() is False and pt._places_hebdo({"strategie": "hausse_hebdo"}) is False
    monkeypatch.setenv("HEBDO_PLACES", "20")
    monkeypatch.setattr(ph, "actif", lambda: 1 / 0)
    assert pt._places_hebdo() is False                    # module en panne : plafond de 5 pour tous


# ------------------------------------------------------------------ l'installateur
def test_depot_deja_pose_et_ancres_uniques_dans_la_version_d_avant():
    for chemin, blocs in inst.FICHIERS:
        texte = open(chemin, encoding="utf-8").read()
        assert inst.poser(texte, blocs) == (texte, "deja"), chemin
        avant, etat = inst.retirer(texte, blocs)
        assert etat == "retire" and avant != texte
        for ancien, nouveau in blocs:
            assert avant.count(ancien) == 1 and nouveau not in avant
        assert inst.poser(avant, blocs) == (texte, "pose")
        assert inst.retirer(avant, blocs) == (avant, "absent")


def test_env_seules_les_lignes_des_places_bougent():
    env = "CLE_SECRETE=abc\n# commentaire\nHAUSSE_HEBDO_MAX_POSITIONS=2\nexport AUTRE='x y'"
    voulus = {"HEBDO_PLACES": "20", "HEBDO_PLACES_PAS": "10", "HEBDO_PLACES_GAGNANTS": "5", "HEBDO_PLACES_DEPUIS": "2026-12-25T14:30"}
    apres, ajoutees = inst.env_avec_reglages(env, voulus)
    assert ajoutees == list(inst.CLES) and apres.startswith(env + "\n")
    assert apres.endswith("HEBDO_PLACES=20\nHEBDO_PLACES_PAS=10\nHEBDO_PLACES_GAGNANTS=5\nHEBDO_PLACES_DEPUIS=2026-12-25T14:30\n")
    assert inst.env_avec_reglages(apres, dict(voulus, HEBDO_PLACES="40")) == (apres, [])     # une ligne presente n'est pas changee
    assert inst.env_sans_reglages(apres) == env + "\n"
    assert inst.valeur_env(apres, "HEBDO_PLACES") == "20" and inst.valeur_env(apres, "HEBDO_PLACES_PAS") == "10"
    assert inst.valeur_env(env, "HEBDO_PLACES") is None


def test_reglages_voulus_par_defaut_et_bornes(monkeypatch):
    for k in ("PLACES", "PAS", "GAGNANTS", "DEPUIS"):
        monkeypatch.delenv(k, raising=False)
    r = inst.reglages_voulus()
    assert (r["HEBDO_PLACES"], r["HEBDO_PLACES_PAS"], r["HEBDO_PLACES_GAGNANTS"]) == ("20", "10", "5")
    assert len(r["HEBDO_PLACES_DEPUIS"]) == 16 and r["HEBDO_PLACES_DEPUIS"][10] == "T" and " " not in r["HEBDO_PLACES_DEPUIS"]
    monkeypatch.setenv("PLACES", "500")
    monkeypatch.setenv("DEPUIS", "2026-12-10 00:00")
    r = inst.reglages_voulus()
    assert r["HEBDO_PLACES"] == "80" and r["HEBDO_PLACES_DEPUIS"] == "2026-12-10T00:00"


def _lancer(cible, *args):
    env = {k: v for k, v in os.environ.items() if k not in REGLAGES + ("PLACES", "PAS", "GAGNANTS", "DEPUIS")}
    env.update(CIBLE=str(cible), SANS_REDEMARRAGE="1")
    r = subprocess.run([sys.executable, "-B", os.path.join(RACINE, "installer_places_hebdo.py")] + list(args),
                       capture_output=True, text=True, env=env, timeout=300)
    return r.returncode, r.stdout + r.stderr


def _dossier_d_avant(tmp_path):
    avant = {}
    for chemin, blocs in inst.FICHIERS:
        nom = os.path.basename(chemin)
        avant[nom], etat = inst.retirer(open(chemin, encoding="utf-8").read(), blocs)
        assert etat == "retire"
        (tmp_path / nom).write_text(avant[nom], encoding="utf-8")
    for nom in ("places_hebdo.py", "config_env.py"):
        (tmp_path / nom).write_text(open(os.path.join(RACINE, nom), encoding="utf-8").read(), encoding="utf-8")
    return avant


def test_installateur_pose_puis_annule_a_l_identique(tmp_path):
    avant = _dossier_d_avant(tmp_path)
    env0 = "TELEGRAM_TOKEN=secret\nHAUSSE_HEBDO_MAX_POSITIONS=2\n"
    (tmp_path / ".env").write_text(env0)
    os.chmod(tmp_path / ".env", 0o600)
    gagnes_avant = [trade("ALGOUSDT", 0.53, ouv="2026-12-10 19:52", ferm="2026-12-17 19:52")]
    (tmp_path / "paper_trading.json").write_text(json.dumps(portefeuille(gagnes_avant, ouvertes=2)))
    rc, sortie = _lancer(tmp_path)
    assert rc == 0 and "PLACES_HEBDO_POSE : le code est en place." in sortie, sortie
    assert "Places hausse_hebdo : 20 (depart 20, +10 tous les 5 trades gagnants, 80 au plus)" in sortie
    assert "ouvertes : 2 sur 20" in sortie and "secret" not in sortie
    assert ": 0\n" in sortie.split("Trades gagnants comptes")[1][:40]            # le trade d'avant la pose ne compte pas
    for chemin, _b in inst.FICHIERS:
        nom = os.path.basename(chemin)
        assert (tmp_path / nom).read_text(encoding="utf-8") == open(chemin, encoding="utf-8").read()
    env1 = (tmp_path / ".env").read_text()
    assert env1.startswith(env0) and "HEBDO_PLACES=20\nHEBDO_PLACES_PAS=10\nHEBDO_PLACES_GAGNANTS=5\nHEBDO_PLACES_DEPUIS=20" in env1
    assert os.stat(tmp_path / ".env").st_mode & 0o777 == 0o600
    assert not [f for f in os.listdir(tmp_path / "sauvegardes" / "places_hebdo" / os.listdir(tmp_path / "sauvegardes" / "places_hebdo")[0]) if f == ".env"]
    rc, sortie = _lancer(tmp_path)
    assert rc == 0 and "deja en place" in sortie
    rc, sortie = _lancer(tmp_path, "etat")
    assert rc == 0 and sortie.count(": pose\n") == 4 and ".env : HEBDO_PLACES = 20" in sortie and "secret" not in sortie, sortie
    rc, sortie = _lancer(tmp_path, "annuler")
    assert rc == 0 and "PLACES_HEBDO_ANNULE" in sortie, sortie
    for nom, texte in avant.items():
        assert (tmp_path / nom).read_text(encoding="utf-8") == texte
    assert (tmp_path / ".env").read_text() == env0
    assert "Rien a annuler" in _lancer(tmp_path, "annuler")[1]
    rc, sortie = _lancer(tmp_path, "etat")
    assert rc == 0 and "regle coupee" in sortie and "anciens plafonds" in sortie


def test_fichier_inconnu_rien_n_est_change(tmp_path):
    _dossier_d_avant(tmp_path)
    (tmp_path / "porte_entree.py").write_text("# autre version\n", encoding="utf-8")
    (tmp_path / ".env").write_text("A=1\n")
    avant = {f: (tmp_path / f).read_text(encoding="utf-8") for f in os.listdir(tmp_path)}
    rc, sortie = _lancer(tmp_path)
    assert rc == 1 and "Rien n'a ete change" in sortie and "Empreinte sha256" in sortie and "porte_entree.py" in sortie
    assert {f: (tmp_path / f).read_text(encoding="utf-8") for f in os.listdir(tmp_path)} == avant


def test_retour_arriere_si_le_code_pose_ne_se_charge_pas(tmp_path):
    avant = _dossier_d_avant(tmp_path)
    (tmp_path / ".env").write_text("A=1\n")
    (tmp_path / "places_hebdo.py").write_text("def actif():\n    return False\n", encoding="utf-8")   # un module qui ne fait pas l'affaire
    rc, sortie = _lancer(tmp_path)
    assert rc == 1 and "RETOUR ARRIERE" in sortie, sortie
    for nom, texte in avant.items():
        assert (tmp_path / nom).read_text(encoding="utf-8") == texte
    assert (tmp_path / ".env").read_text() == "A=1\n"


def test_sans_fichier_env_la_pose_le_cree(tmp_path):
    _dossier_d_avant(tmp_path)
    rc, sortie = _lancer(tmp_path)
    assert rc == 0 and "PLACES_HEBDO_POSE" in sortie, sortie
    assert (tmp_path / ".env").read_text().startswith("HEBDO_PLACES=20\n")
    assert os.stat(tmp_path / ".env").st_mode & 0o777 == 0o600
