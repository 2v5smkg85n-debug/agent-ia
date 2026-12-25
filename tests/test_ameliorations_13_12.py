# -*- coding: utf-8 -*-
"""Tests des ameliorations du 13/12/2026 : historique long des agents (agents_mille_archive.py), metiers de la
strategie hebdomadaire, positions oubliees du portefeuille Kraken virtuel (kraken_paper.py) et installateur unique
(installer_ameliorations_13_12.py). Aucun appel reseau."""
import json
import os
import socket
import stat
import sys
from datetime import datetime

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

import agents_mille as A  # noqa: E402
import agents_mille_archive as AR  # noqa: E402
import agents_mille_calculs as K  # noqa: E402
import agents_mille_metiers as MT  # noqa: E402
import installer_agents_mille as INST_AG  # noqa: E402
import installer_ameliorations_13_12 as INST  # noqa: E402
import kraken_paper as KP  # noqa: E402

H = 3600
T0 = 1790000000 - 1790000000 % 86400


@pytest.fixture(autouse=True)
def _reseau_coupe(monkeypatch):
    def refus(*a, **k):
        raise AssertionError("appel reseau interdit dans les tests")
    monkeypatch.setattr(socket.socket, "connect", refus)
    monkeypatch.setattr(socket, "create_connection", refus)


@pytest.fixture()
def etat(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "ETAT", str(tmp_path / "agents_mille_etat"))
    monkeypatch.setattr(A, "RACINE", str(tmp_path))
    return tmp_path


def bougies(debut, n, pas, prix=100.0, vol=5.0):
    return {debut + i * pas: [debut + i * pas, prix + i, prix + i + 2, prix + i - 2, prix + i + 1, vol] for i in range(n)}


# ------------------------------------------------------------------ historique long
def test_noms_de_l_archive_et_anciens_codes():
    assert AR.noms_archive("BTCUSDT", 60) == ["XBTUSD_60.csv"]
    assert AR.noms_archive("DOGEUSDT", 1440) == ["XDGUSD_1440.csv"]
    assert AR.noms_archive("RNDRUSDT", 240) == ["RNDRUSD_240.csv", "RENDERUSD_240.csv"]
    assert AR.noms_archive("SOLUSDT", 240) == ["SOLUSD_240.csv"]
    assert len(AR.ARCHIVE_URLS) == 5 and AR.ARCHIVE_URLS[0].endswith("part00")


def test_lignes_csv_ignore_ce_qui_est_illisible():
    texte = "%d,1,2,0.5,1.5,10,3\n%d,1,2,0.5,1.5,10,3\nabc,1,2,3,4,5,6\n%d,0,2,0.5,1.5,10,3\n%d,1,0.4,0.5,1.5,10,3\n" % (
        T0, T0 + 1800, T0 + H, T0 + 2 * H)
    d = AR.lignes_csv(texte, 60)
    assert list(d) == [T0] and d[T0] == [T0, 1.0, 2.0, 0.5, 1.5, 10.0]


def test_continu_comble_les_petits_trous_et_coupe_aux_grands():
    b = bougies(T0, 10, H)
    del b[T0 + 4 * H], b[T0 + 5 * H]                       # petit trou de 2 heures
    serie, plates = AR.continu(b, 60)
    assert plates == 2 and len(serie) == 10
    assert all(serie[i][0] - serie[i - 1][0] == H for i in range(1, len(serie)))
    avant = b[T0 + 3 * H][4]
    assert serie[4] == [T0 + 4 * H, avant, avant, avant, avant, 0.0]
    grand = dict(bougies(T0, 5, H))
    grand.update(bougies(T0 + 100 * H, 6, H))              # trou de 95 heures : tout ce qui precede est ecarte
    serie, plates = AR.continu(grand, 60)
    assert plates == 0 and len(serie) == 6 and serie[0][0] == T0 + 100 * H
    assert AR.continu({}, 60) == ([], 0)


def test_fusion_4h_le_direct_gagne_et_la_premiere_semaine_est_ecartee():
    pas = 4 * H
    archive = bougies(T0, 300, pas, prix=10.0)
    direct = [list(v) for v in bougies(T0 + 280 * pas, 100, pas, prix=999.0).values()]
    serie, note = AR.fusionner("SOLUSDT", 240, archive, direct, maximum=10000)
    assert serie is not None and "de plus" in note
    assert all(serie[i][0] - serie[i - 1][0] == pas for i in range(1, len(serie)))
    assert serie[0][0] == T0 + AR.DEBUT_ECARTE[240] * pas                   # premiere semaine de cotation ecartee
    assert serie[-1] == direct[-1] and [b for b in serie if b[0] == T0 + 280 * pas][0][1] == 999.0   # le direct gagne
    assert len(serie) == 380 - AR.DEBUT_ECARTE[240]
    court, _ = AR.fusionner("SOLUSDT", 240, archive, direct, maximum=150)
    assert len(court) == 150 and court[-1] == direct[-1]


def test_fusion_refuse_une_serie_trouee():
    pas = 4 * H
    archive = bougies(T0, 300, pas)
    loin = [list(v) for v in bougies(T0 + 400 * pas, 50, pas).values()]
    serie, note = AR.fusionner("SOLUSDT", 240, archive, loin)
    assert serie is None and "il manque 100 bougies" in note
    assert AR.fusionner("SOLUSDT", 240, {}, loin)[0] is None
    assert AR.fusionner("SOLUSDT", 240, archive, [])[0] is None
    tout = [list(v) for v in bougies(T0 - 10 * pas, 400, pas).values()]
    assert AR.fusionner("SOLUSDT", 240, archive, tout)[0] is None             # rien de plus ancien que le direct


def test_fusion_1h_passe_par_le_pont_ou_ne_touche_a_rien():
    archive = bougies(T0, 2000, H, vol=4.0)
    direct = [list(v) for v in bougies(T0 + 2600 * H, 700, H).values()]

    def pont_complet(sym, debut, fin):
        assert (sym, debut, fin) == ("SOLUSDT", T0 + 2000 * H, T0 + 2600 * H)
        return bougies(debut, 600, H, vol=400.0)

    serie, note = AR.fusionner("SOLUSDT", 60, archive, direct, pont_complet, maximum=100000)
    assert serie is not None and "600 bougies de pont lues chez Coinbase" in note
    assert all(serie[i][0] - serie[i - 1][0] == H for i in range(1, len(serie)))
    assert len(serie) == 3300 - AR.DEBUT_ECARTE[60]
    du_pont = [b for b in serie if T0 + 2000 * H <= b[0] < T0 + 2600 * H]
    assert len(du_pont) == 600 and abs(du_pont[0][5] - 4.0) < 1e-9          # volumes ramenes a l'echelle de Kraken
    for pont in (lambda s, d, f: {}, lambda s, d, f: bougies(d, 100, H), None):
        serie, note = AR.fusionner("SOLUSDT", 60, archive, direct, pont)
        assert serie is None and ("pont incomplet" in note or "il manque" in note)


def test_pont_coinbase_lit_par_paquets_et_ne_leve_jamais():
    demandes = []

    def demander(url):
        demandes.append(url)
        return [[T0 + i * H, 9.0, 11.0, 10.0, 10.5, 7.0] for i in range(700)] + [["x"], [T0 + 5 * H + 60, 1, 1, 1, 1, 1]]

    d = AR.pont_coinbase("RNDRUSDT", T0, T0 + 700 * H, demander, dormir=lambda s: None)
    assert len(d) == 700 and len(demandes) == 3 and all("/RENDER-USD/" in u for u in demandes)
    assert d[T0] == [T0, 10.0, 11.0, 9.0, 10.5, 7.0]                         # Coinbase : bas, haut, ouverture, cloture

    def panne(url):
        raise OSError("coupe")
    assert AR.pont_coinbase("SOLUSDT", T0, T0 + 10 * H, panne, dormir=lambda s: None) == {}
    assert AR.pont_coinbase("SOLUSDT", T0, T0 + 10 * H, lambda u: {"message": "NotFound"}, dormir=lambda s: None) == {}
    assert AR.pont_coinbase("SOLUSDT", T0, T0 + (AR.PONT_MAX_H + 5) * H, demander, dormir=lambda s: None) == {}


class FausseArchive:
    def __init__(self, fichiers):
        self.fichiers = fichiers

    def namelist(self):
        return list(self.fichiers)

    def read(self, nom):
        return self.fichiers[nom].encode("utf-8")


def _csv(b):
    return "".join("%d,%s,%s,%s,%s,%s,12\n" % tuple(x) for x in b.values())


def test_poser_n_ecrit_que_dans_le_dossier_d_etat_et_refuse_si_le_service_tourne(etat):
    pas = 4 * H
    direct = [list(v) for v in bougies(T0 + 280 * pas, 100, pas).values()]
    A._ecrire_json(A._fichier_bougies("SOLUSDT", 240), {"maj": 123.0, "b": direct})
    z = FausseArchive({"SOLUSD_240.csv": _csv(bougies(T0, 300, pas))})
    lignes = []
    assert AR.poser(lignes.append, archive=z, pont=None) == 0
    b, maj = A.lire_bougies("SOLUSDT", 240)
    assert maj == 123.0 and len(b) == 380 - AR.DEBUT_ECARTE[240] and b[-1] == direct[-1]
    assert any("ARCHIVE_POSEE : 1 series" in x for x in lignes)
    fiche = json.loads((etat / "agents_mille_etat" / "archive" / "etat.json").read_text(encoding="utf-8"))
    assert fiche["series"]["SOLUSDT_4h"]["pose"] is True and fiche["series"]["BTCUSDT_1h"]["pose"] is False
    assert sorted(os.listdir(etat)) == ["agents_mille_etat"]
    assert AR.poser(lambda x: None, archive=z, pont=None) == 1               # deja colle : rien de plus ancien
    assert AR.etat(lignes.append) == 0 and any("4h : 1 cryptos" in x for x in lignes)
    import fcntl
    with open(A._chemin("verrou"), "w") as f:                                 # la boucle du service tient ce verrou
        fcntl.flock(f, fcntl.LOCK_EX)
        assert AR.poser(lignes.append, archive=z, pont=None) == 2
    assert "ARRET : le service des agents tourne" in lignes[-1]


def test_le_cache_garde_l_historique_long():
    assert A.MAX_BOUGIES == {60: 8760, 240: 17600, 1440: 3000}
    assert "agents_mille_archive.py" in INST_AG.FICHIERS and "MemoryMax=1500M" in INST_AG.unite()


def test_le_module_d_archive_n_ecrit_pas_ailleurs_et_n_importe_rien_du_bot():
    code = open(os.path.join(RACINE, "agents_mille_archive.py"), encoding="utf-8").read()
    for interdit in ("paper_trading", "import requests", "subprocess", "os.remove", "shutil", "binance"):
        assert interdit not in code
    ouverts = [x for x in code.splitlines() if " open(" in x]
    assert len(ouverts) == 1 and 'A._chemin("verrou")' in ouverts[0]            # un seul fichier ouvert : le verrou


# ------------------------------------------------------------------ metiers
def test_catalogue_1000_metiers_avec_la_strategie_hebdomadaire():
    c = MT.catalogue()
    assert len(c) == len({a["intitule"] for a in c}) == len({a["question"] for a in c}) == len({a["code"] for a in c}) == 1000
    hebdo = [a for a in c if a["type"] == "evt" and a["p"].get("ev") == "en_hausse"]
    # 13/12 (soir) : la meme hausse sert aussi a de nouveaux metiers (tenues plus longues, achat par ordre limite)
    assert len(hebdo) >= 36 and sum(1 for a in hebdo if a["p"].get("sym")) == len(MT.PAIRES) == 32
    assert all(a["p"]["itv"] == 1440 for a in hebdo) and all(a["p"]["b"] == 28 for a in hebdo if a["p"].get("sym"))
    assert sum(1 for a in hebdo if a["p"].get("limite") is not None) >= 6
    assert {a["p"]["h"] for a in hebdo if a["p"].get("sym")} == {7}
    assert "hausse_hebdo" in MT.STRATEGIES and len(MT.STRATEGIES) == 20
    # les numeros connus ne bougent pas
    assert c[571]["intitule"] == "Régleur du stop élargi pendant la session d'Asie" and c[571]["code"] == "risque-2791f45920"
    # 25/12 : 55 numeros (520 a 571, 589 a 591) sont passes a l'equipe de hausse_hebdo (tests/test_equipe_hebdo.py)
    assert c[565]["type"] == "hebdo" and sum(1 for a in c if a["type"] == "hebdo") == 55
    assert c[706]["intitule"] == "Météo : dispersion forte" and c[706]["code"] == "meteo-188be2a0d6"
    assert c[650]["intitule"] == "Contrôleur de la stratégie « hausse_hebdo »"
    assert c[2]["intitule"] == "Spécialiste de la hausse hebdomadaire de Bitcoin"


def test_evenement_en_hausse_un_achat_a_la_fois():
    n = 120
    monte = K.Serie("X", 1440, [[T0 + i * 86400, 100 + i, 101 + i, 99 + i, 100.5 + i, 1.0] for i in range(n)])
    idx = K.ev_scenario(monte, "en_hausse", 0, 28)
    assert idx == list(range(28, n))                                         # un etat, pas un franchissement
    cas = K.cas_apres(monte, idx, 7)
    assert len(cas) == (n - 28 - 7) // 7 + 1 or len(cas) == (n - 28 - 7) // 7
    assert all(cas[i][0] - cas[i - 1][0] == 7 * 86400 for i in range(1, len(cas)))   # tenue 7 jours, puis l'achat suivant
    baisse = K.Serie("X", 1440, [[T0 + i * 86400, 500 - i, 501 - i, 499 - i, 499.5 - i, 1.0] for i in range(n)])
    assert K.ev_scenario(baisse, "en_hausse", 0, 28) == []


def test_oublier_ne_change_aucun_resultat():
    import random
    r = random.Random(7)
    series = {}
    for sym, _ in MT.PAIRES[:6]:
        p, lignes = 100.0, []
        for i in range(900):
            o = p
            p *= 1 + r.gauss(0, 0.02)
            lignes.append([T0 + i * 86400, o, max(o, p) * 1.01, min(o, p) * 0.99, p, 10.0])
        series[(sym, 1440)] = K.Serie(sym, 1440, lignes)
    M = MT.Marche(series)
    ag = next(a for a in MT.catalogue() if a["intitule"] == "Scénariste de la hausse sur 28 jours, suite à 7 jours")
    avant = MT.mesurer(ag, M)["cas"]
    assert len(avant) > 50 and M._c is not None
    M.oublier()
    assert not M._c and all(not S._m for S in M.s.values())
    assert MT.mesurer(ag, M)["cas"] == avant


# ------------------------------------------------------------------ portefeuille Kraken virtuel
@pytest.fixture()
def kp(tmp_path, monkeypatch):
    monkeypatch.setattr(KP, "FICHIER", str(tmp_path / "kraken_paper.json"))
    monkeypatch.setattr(KP, "FICHIER_BOT", str(tmp_path / "paper_trading.json"))
    monkeypatch.setattr(KP, "FICHIER_ARCHIVE_BOT", str(tmp_path / "trades_archive.json"))
    monkeypatch.setattr(KP, "glissement_pct", lambda *a, **k: 0.0)
    return tmp_path


def _position(sym, date, prix=10.0, prix_bot=20.0, montant=100.0):
    return {"id": date + "|" + sym, "symbole": sym, "nom": sym, "paire": sym, "prix_entree": prix, "prix_bot": prix_bot,
            "quantite": montant / prix, "montant_eur": montant, "frais_entree": 0.8, "frais_pct_entree": 0.8,
            "date_ouverture": date, "strategie": "ia_autonome", "raison": ""}


def _ecrire(chemin, objet):
    with open(chemin, "w") as f:
        json.dump(objet, f)


def test_reconciliation_solde_seulement_les_positions_que_le_bot_n_a_plus(kp):
    maintenant = datetime(2026, 12, 13, 18, 0)
    vieille = _position("AAAUSDT", "2026-10-16 09:00")          # fermee par le bot : trade retrouve
    perdue = _position("BBBUSDT", "2026-11-02 10:00")           # aucune trace chez le bot : prix Kraken du moment
    tenue = _position("CCCUSDT", "2026-12-10 19:52")            # le bot l'a encore
    jeune = _position("DDDUSDT", "2026-12-13 17:40")            # ouverte il y a 20 minutes
    sans_prix = _position("EEEUSDT", "2026-11-05 10:00")        # Kraken ne donne pas de prix
    _ecrire(KP.FICHIER, {"capital_initial": 1000.0, "liquidites": 500.0, "total_frais": 4.0, "trades_fermes": [],
                         "positions": [vieille, perdue, tenue, jeune, sans_prix]})
    _ecrire(KP.FICHIER_BOT, {"positions": [{"symbole": "CCCUSDT", "date_ouverture": "2026-12-10 19:52"}],
                             "trades_fermes": [
                                 {"symbole": "AAAUSDT", "date_ouverture": "2026-10-16 09:00", "prix_sortie": 5.0, "source": "x_PARTIAL"},
                                 {"symbole": "AAAUSDT", "date_ouverture": "2026-10-16 09:00", "prix_sortie": 22.0,
                                  "date_fermeture": "2026-10-17 11:30", "raison": "TP (+10%)"}]})
    assert [p["symbole"] for p in KP.orphelines(maintenant=maintenant)] == ["AAAUSDT", "BBBUSDT", "EEEUSDT"]
    lignes = []
    prix = {"BBBUSDT": (8.0, 8.1)}
    assert KP.reconcilier(lignes.append, maintenant, prix=prix.get) == 2
    d = json.load(open(KP.FICHIER))
    assert [p["symbole"] for p in d["positions"]] == ["CCCUSDT", "DDDUSDT", "EEEUSDT"]
    a, b = d["trades_fermes"]
    assert a["symbole"] == "AAAUSDT" and abs(a["prix_sortie"] - 11.0) < 1e-9          # 10 x 22 / 20 : sortie du bot transposee
    assert a["date_fermeture"] == "2026-10-17 11:30" and a["reconciliation"] is True and "sortie du bot" in a["raison"]
    assert abs(a["gain_eur"] - round(110.0 * (1 - 0.008) - 100.0, 2)) < 1e-9          # frais de vente au marche : 0,80 %
    assert b["symbole"] == "BBBUSDT" and b["prix_sortie"] == 8.0 and "prix Kraken du moment" in b["raison"]
    assert abs(d["liquidites"] - (500.0 + 110.0 * 0.992 + 80.0 * 0.992)) < 1e-6
    assert any("EEEUSDT" in x and "laissee" in x for x in lignes)
    assert KP.reconcilier(lignes.append, maintenant, prix=prix.get) == 0              # rien de plus a faire


def test_reconciliation_ne_conclut_rien_sans_le_portefeuille_du_bot(kp):
    _ecrire(KP.FICHIER, {"capital_initial": 1000.0, "liquidites": 500.0, "total_frais": 0.0, "trades_fermes": [],
                         "positions": [_position("AAAUSDT", "2026-10-16 09:00")]})
    assert KP.orphelines() is None and KP.reconcilier(prix=lambda s: (1.0, 1.0)) == 0
    (kp / "paper_trading.json").write_text("{pas du json", encoding="utf-8")
    assert KP.orphelines() is None
    _ecrire(KP.FICHIER_BOT, {"positions": "x"})
    assert KP.orphelines() is None and len(json.load(open(KP.FICHIER))["positions"]) == 1
    KP._reconcilier_sans_bruit()                                                       # ne leve jamais


def test_la_sortie_du_bot_est_aussi_cherchee_dans_son_archive(kp):
    maintenant = datetime(2026, 12, 13, 18, 0)
    _ecrire(KP.FICHIER, {"capital_initial": 1000.0, "liquidites": 500.0, "total_frais": 0.0, "trades_fermes": [],
                         "positions": [_position("AAAUSDT", "2026-10-16 09:00"), _position("BBBUSDT", "2026-10-17 05:10")]})
    _ecrire(KP.FICHIER_BOT, {"positions": [], "trades_fermes": []})
    _ecrire(KP.FICHIER_ARCHIVE_BOT, {"departs": [], "trades": [
        {"symbole": "AAAUSDT", "date_ouverture": "2026-10-16 09:00", "prix_sortie": 19.0, "date_fermeture": "2026-10-16 15:00", "raison": "SL (-5%)"},
        {"symbole": "BBBUSDT", "date_ouverture": "2026-10-17 05:10", "prix_sortie": 20.0, "date_fermeture": "2026-12-10 12:00",
         "raison": "NOUVEAU-DEPART (position ouverte archivee, non comptee)"}]})
    assert KP.reconcilier(lambda x: None, maintenant, prix={"BBBUSDT": (4.0, 4.1)}.get) == 2
    a, b = json.load(open(KP.FICHIER))["trades_fermes"]
    assert abs(a["prix_sortie"] - 9.5) < 1e-9 and a["date_fermeture"] == "2026-10-16 15:00" and "sortie du bot" in a["raison"]
    assert b["prix_sortie"] == 4.0 and "prix Kraken du moment" in b["raison"]      # rangee au nouveau depart : pas une vraie sortie


def test_recalcul_des_positions_soldees_au_prix_du_moment(kp):
    maintenant = datetime(2026, 12, 13, 18, 0)
    _ecrire(KP.FICHIER, {"capital_initial": 1000.0, "liquidites": 500.0, "total_frais": 0.0, "trades_fermes": [
        {"symbole": "ZZZUSDT", "prix_sortie": 1.0, "raison": "TP", "gain_eur": 3.0, "date_fermeture": "2026-12-01 10:00"}],
        "positions": [_position("AAAUSDT", "2026-10-16 09:00"), _position("BBBUSDT", "2026-10-17 05:10")]})
    _ecrire(KP.FICHIER_BOT, {"positions": [], "trades_fermes": []})
    assert KP.reconcilier(lambda x: None, maintenant, prix={"AAAUSDT": (4.0, 4.1), "BBBUSDT": (5.0, 5.1)}.get) == 2
    avant = json.load(open(KP.FICHIER))
    assert abs(avant["liquidites"] - (500.0 + 40.0 * 0.992 + 50.0 * 0.992)) < 1e-6
    assert KP.recalculer(lambda x: None) == 0                                       # aucune archive : rien ne bouge
    assert json.load(open(KP.FICHIER)) == avant
    _ecrire(KP.FICHIER_ARCHIVE_BOT, {"trades": [
        {"symbole": "AAAUSDT", "date_ouverture": "2026-10-16 09:00", "prix_sortie": 19.0, "date_fermeture": "2026-10-16 15:00", "raison": "SL (-5%)"}]})
    lignes = []
    assert KP.recalculer(lignes.append) == 1 and "AAAUSDT" in lignes[0] and "etait -60.00%" in lignes[0]
    d = json.load(open(KP.FICHIER))
    z, a, b = d["trades_fermes"]
    assert z == avant["trades_fermes"][0] and b == avant["trades_fermes"][2]         # les autres trades ne bougent pas
    assert abs(a["prix_sortie"] - 9.5) < 1e-9 and a["variation_pct"] == -5.0 and a["recalcule"] is True
    assert abs(a["gain_eur"] - round(95.0 * 0.992 - 100.0, 2)) < 1e-9 and a["date_fermeture"] == "2026-10-16 15:00"
    assert abs(d["liquidites"] - (500.0 + 95.0 * 0.992 + 50.0 * 0.992)) < 1e-6      # liquidites corrigees de la difference
    assert abs(d["total_frais"] - (95.0 + 50.0) * 0.008) < 1e-6
    assert KP.recalculer(lambda x: None) == 0                                       # une seule fois


# ------------------------------------------------------------------ installateur unique
def _ancien_kraken_paper():
    """Le fichier d'avant le 13/12, retrouve en retirant du fichier actuel les trois ajouts."""
    nouveau = open(os.path.join(RACINE, "kraken_paper.py"), encoding="utf-8").read()
    ancien = nouveau[:nouveau.index(INST.MARQUE_DEBUT)] + nouveau[nouveau.index(INST.MARQUE_FIN):]
    ancien = ancien.replace(INST.POSE_ACHAT, INST.ANCRE_ACHAT)
    return ancien[:ancien.rindex(INST.DEBUT_MAIN)] + INST.ANCRE_MAIN, nouveau


def test_correction_de_kraken_paper_par_ancres():
    ancien, nouveau = _ancien_kraken_paper()
    assert "reconcilier" not in ancien
    texte, etat = INST.corriger_kraken_paper(ancien, nouveau)
    assert etat == "pose" and texte == nouveau
    assert INST.corriger_kraken_paper(nouveau, nouveau) == (nouveau, "deja")
    v1 = nouveau.replace('FICHIER_ARCHIVE_BOT = os.path.join(DOSSIER, "trades_archive.json")\n', "")   # pose plus ancienne
    v1 = v1[:v1.rindex(INST.DEBUT_MAIN)] + INST.DEBUT_MAIN + "    print(bilan())\n"
    assert INST.corriger_kraken_paper(v1, nouveau) == (nouveau, "pose")              # le bloc deja pose est mis a jour
    derive = ancien.replace("CAPITAL_INITIAL = 1000.0", "CAPITAL_INITIAL = 1000.0  # reglage du serveur")
    texte, etat = INST.corriger_kraken_paper(derive, nouveau)                          # les differences du serveur sont gardees
    assert etat == "pose" and "# reglage du serveur" in texte and "def reconcilier(" in texte
    casse, etat = INST.corriger_kraken_paper(ancien.replace(INST.ANCRE_ACHAT, "        _sauver(d)\n"), nouveau)
    assert "forme attendue" in etat and "reconcilier" not in casse


def test_droits_du_fichier_de_reglages(tmp_path, monkeypatch):
    monkeypatch.setattr(INST, "RACINE", str(tmp_path))
    monkeypatch.setattr(INST, "GARDE", str(tmp_path / "sauvegardes_13_12"))
    monkeypatch.setattr(INST, "FICHE", str(tmp_path / "sauvegardes_13_12" / "fiche.json"))
    assert INST.etape_reglages()[0] is False                                           # pas de .env
    env = tmp_path / ".env"
    env.write_text("CLE_FICTIVE=valeur\n", encoding="utf-8")
    os.chmod(env, 0o664)
    monkeypatch.setattr(INST, "autres_comptes", lambda uid: ["nginx (compte n° 33)"])
    ok, texte = INST.etape_reglages()
    assert ok is False and "autre compte" in texte and stat.S_IMODE(os.stat(env).st_mode) == 0o664
    monkeypatch.setattr(INST, "autres_comptes", lambda uid: [])
    ok, texte = INST.etape_reglages()
    assert ok is True and stat.S_IMODE(os.stat(env).st_mode) == 0o600 and "valeur" not in texte
    assert INST._fiche()["env_mode"] == 0o664
    assert INST.etape_reglages() == (True, ".env etait deja ferme aux autres comptes (droits 600)")
    monkeypatch.setattr(INST, "_lancer", lambda *a, **k: 0)
    monkeypatch.setattr(INST, "_sudo", lambda *a, **k: False)
    assert INST.annuler() == 0 and stat.S_IMODE(os.stat(env).st_mode) == 0o664


def test_relance_des_programmes_au_code_ancien(tmp_path, monkeypatch):
    monkeypatch.setattr(INST, "RACINE", str(tmp_path))
    for nom, code in (("watchdog.py", "x = 1\n"), ("casse.py", "def (:\n"), ("mode_reel.py", "x = 1\n"), ("seul.py", "x = 1\n")):
        (tmp_path / nom).write_text(code, encoding="utf-8")
    monkeypatch.setattr(INST, "programmes_anciens", lambda: [
        ("watchdog.py", "watchdog.service", ["watchdog.py"]), ("casse.py", "casse.service", ["casse.py"]),
        ("mode_reel.py", "reel.service", ["mode_reel.py"]), ("seul.py", "", ["seul.py"]),
        ("agents_mille.py", "agents_mille.service", ["agents_mille.py"]), ("tache.py", "tache.service", ["tache.py"])])
    relances = []
    monkeypatch.setattr(INST, "_sudo", lambda *cmd, **k: relances.append(cmd) or True)
    monkeypatch.setattr(INST, "_attendre_actif", lambda s, secondes=20: True)
    monkeypatch.setattr(INST, "_montre", lambda s, cle: "oneshot" if s == "tache.service" else "simple")
    lignes = []
    monkeypatch.setattr(INST, "dire", lignes.append)
    ok, texte = INST.etape_programmes(deja=("agents_mille.service",))
    assert relances == [("systemctl", "restart", "watchdog.service")]
    assert ok is False and "1 service(s) relance(s) : watchdog.service (watchdog.py)" in texte and "4 a regarder" in texte
    sortie = "\n".join(lignes)
    assert "casse.service NON relance" in sortie and "mode reel" in sortie and "a la main" in sortie and "tache ponctuelle" in sortie
    monkeypatch.setattr(INST, "programmes_anciens", lambda: [])
    assert INST.etape_programmes() == (True, "tous les programmes tournent deja avec le code du disque")
    monkeypatch.setattr(INST, "programmes_anciens", lambda: None)
    assert INST.etape_programmes()[0] is False


def test_installateur_refuse_un_mauvais_dossier_ou_une_mauvaise_version(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(INST, "RACINE", str(tmp_path))
    monkeypatch.delenv("SOURCE", raising=False)
    assert INST.installer("abc") == 1 and "version exacte" in capsys.readouterr().out
    assert INST.installer("a" * 40) == 1 and "paper_trading.py introuvable" in capsys.readouterr().out
    assert sorted(os.listdir(tmp_path)) == []


def test_installateur_ne_lit_pas_les_reglages_et_ne_touche_pas_au_trading():
    code = open(os.path.join(RACINE, "installer_ameliorations_13_12.py"), encoding="utf-8").read()
    for interdit in ("dotenv", "open(env", "_lire(env", "paper_trading.json", "HAUSSE_HEBDO", "meta_tuning", "journee"):
        assert interdit not in code


# ------------------------------------------------------------------ etape 6 : donnees des agents (13/12 au soir)
def test_etape_des_donnees_pose_releve_regle_et_relance(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(INST, "RACINE", str(tmp_path))
    monkeypatch.setattr(INST, "GARDE", str(tmp_path / "sauvegardes_13_12"))
    monkeypatch.setattr(INST, "FICHE", str(tmp_path / "sauvegardes_13_12" / "fiche.json"))
    assert INST.etape_donnees() == (False, "agents_mille_donnees.py absent (l'etape 1 n'a pas abouti) ; rien n'a ete change")
    (tmp_path / "agents_mille_donnees.py").write_text("# faux\n")
    faits, actif, codes = [], {"oui": True}, {"poser": 0, "releve": 0}

    def sudo(*cmd, delai=120):
        faits.append(" ".join(cmd))
        actif["oui"] = cmd[1] == "start"
        return True
    monkeypatch.setattr(INST, "_sudo", sudo)
    monkeypatch.setattr(INST, "_actif", lambda service: actif["oui"])
    monkeypatch.setattr(INST, "_attendre_actif", lambda service, secondes=20: actif["oui"])
    monkeypatch.setattr(INST, "_lancer", lambda args, delai, prefixe="  ": (faits.append(" ".join(args)), codes[args[1]])[1])
    ok, texte = INST.etape_donnees()
    assert ok and "univers large pose" in texte and "premier releve fait" in texte and "message Telegram des carnets active" in texte
    assert faits == ["systemctl stop agents_mille.service", "agents_mille_donnees.py poser", "agents_mille_donnees.py releve",
                     "systemctl start agents_mille.service"]                               # service arrete pendant la pose, puis relance
    reglages = tmp_path / "agents_mille_etat" / "reglages.env"
    assert reglages.read_text() == "AGENTS_TELEGRAM_CARNETS=1\n" and INST._fiche()["message_carnets_pose"] is True
    # un choix deja ecrit n'est jamais change, les autres lignes sont gardees
    reglages.write_text("AGENTS_TOUR_MIN=60\nAGENTS_TELEGRAM_CARNETS=0\n")
    assert INST.regler_message_carnets() == "deja" and reglages.read_text() == "AGENTS_TOUR_MIN=60\nAGENTS_TELEGRAM_CARNETS=0\n"
    reglages.write_text("AGENTS_TOUR_MIN=60\n")
    assert INST.regler_message_carnets() == "ajoute" and reglages.read_text() == "AGENTS_TOUR_MIN=60\nAGENTS_TELEGRAM_CARNETS=1\n"
    # archive muette : dit, sans bloquer la relance du service
    del faits[:]
    codes["poser"] = 1
    ok, texte = INST.etape_donnees()
    assert not ok and "NON pose" in texte and faits[-1] == "systemctl start agents_mille.service"
    # annuler retire le reglage ajoute et garde les autres lignes
    capsys.readouterr()
    assert INST.annuler() == 0
    assert reglages.read_text() == "AGENTS_TOUR_MIN=60\n" and "reglage retire" in capsys.readouterr().out
    # sudo refuse : rien n'est lance
    del faits[:]
    actif["oui"] = True
    monkeypatch.setattr(INST, "_sudo", lambda *cmd, delai=120: False)
    assert INST.etape_donnees() == (False, "le service des agents n'a pas pu etre arrete (sudo) ; rien n'a ete change") and faits == []
    assert "agents_mille_donnees.py" in INST_AG.FICHIERS
