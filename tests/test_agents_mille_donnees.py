# -*- coding: utf-8 -*-
"""Tests des releves ajoutes aux 1000 agents le 13/12/2026 : ecart achat-vente, contrats a terme, univers large.
Aucun appel reseau : Kraken est remplace par un faux module."""
import os
import re
import socket
import sys
import time

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import agents_mille as A  # noqa: E402
import agents_mille_donnees as D  # noqa: E402
import agents_mille_metiers as MT  # noqa: E402

JOUR = 86400
NOW = 1797000000 - 1797000000 % JOUR + 5 * 3600           # 5 h UTC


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


class FauxKraken:
    """Ce que source_kraken offre aux releves : paire, _paires, _public, _appel."""

    def __init__(self):
        self.demandes, self.urls = [], []
        self.ecart = 0.2            # % entre vendeur et acheteur
        self.muet = False
        self.inconnues = set()
        self.cotees = [s for s, _ in MT.PAIRES] + ["NEUFUSDT", "USDCUSDT", "EURUSDT"]

    def paire(self, sym):
        return {"nom": "X" + sym[:-4] + "ZUSD", "alt": sym[:-4] + "USD"} if sym in self.cotees else None

    def _paires(self):
        return {s: self.paire(s) for s in self.cotees}

    def _public(self, methode, **params):
        self.demandes.append((methode, dict(params)))
        if self.muet:
            return None
        if methode == "Ticker":
            out = {}
            for alt in params["pair"].split(","):
                out["X" + alt[:-3] + "ZUSD"] = {"a": [str(100 * (1 + self.ecart / 200)), "1"], "b": [str(100 * (1 - self.ecart / 200)), "1"]}
            out["XABIMEZUSD"] = {"a": ["0", "1"], "b": ["0", "1"]}
            return out
        if methode == "OHLC":
            if params["pair"] in self.inconnues:
                return None
            j0 = NOW - NOW % JOUR
            lignes = [[j0 - (39 - i) * JOUR, "10", "11", "9", str(10 + i * 0.1), "0", "50", 7] for i in range(40)]   # la derniere : jour en cours
            return {"X" + params["pair"]: lignes, "last": j0}
        return None

    def _appel(self, url):
        self.urls.append(url)
        if self.muet:
            return None
        j0 = NOW - NOW % JOUR
        if "open-interest" in url:
            return {"result": {"timestamp": [j0 - 2 * JOUR, j0 - JOUR, j0],
                               "data": [["1", "2", "0.5", "100.5"], ["1", "2", "0.5", "110"], ["1", "2", "0.5", "120"]]}}
        if "historicalfundingrates" in url:
            def iso(t):
                return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
            return {"rates": [{"timestamp": iso(NOW - 3 * 3600), "fundingRate": 1.0, "relativeFundingRate": 1e-5},
                              {"timestamp": iso(NOW - 2 * 3600), "fundingRate": 1.0, "relativeFundingRate": -2e-5},
                              {"timestamp": iso(NOW), "fundingRate": 1.0, "relativeFundingRate": 9e-5}]}       # heure en cours
        return None


class FausseArchive:
    def __init__(self, fichiers):
        self.fichiers = fichiers

    def namelist(self):
        return list(self.fichiers)

    def read(self, nom):
        return self.fichiers[nom].encode()


def _csv(jours, prix=10.0, pas=0.01, debut=NOW - NOW % JOUR - 400 * JOUR):
    return "\n".join("%d,%s,%s,%s,%s,%s,%d" % (debut + i * JOUR, prix + i * pas, prix + i * pas + 1, prix + i * pas - 1, prix + (i + 1) * pas, 20, 5)
                     for i in range(jours)) + "\n"


def test_module_sans_cle_sans_ordre_et_un_seul_chemin_vers_le_reseau():
    code = open(os.path.join(RACINE, "agents_mille_donnees.py"), encoding="utf-8").read()
    bas = code.lower()
    for interdit in ("urllib", "requests", "socket", "binance", "api_key", "api-key", "apikey", "secret", "addorder", "private", "paper_trading",
                     "kraken_reel", "password", "token="):
        assert interdit not in bas, interdit
    adresses = set(re.findall(r"https?://[^\s\"']+", code))
    assert adresses == {"https://futures.kraken.com/"}                       # lecture publique, sans cle
    imports = set(re.findall(r"^(?:import|from) (\w+)", code, re.M)) | set(re.findall(r"^\s+import (\w+)", code, re.M))
    assert imports <= {"calendar", "os", "re", "sys", "time", "agents_mille", "agents_mille_calculs", "agents_mille_metiers", "agents_mille_archive"}


def test_ecarts_releves_gardes_et_medians(etat):
    sk = FauxKraken()
    e = D.relever_ecarts(sk, NOW)
    assert len(e) == len(MT.PAIRES) and all(abs(x - 0.2) < 1e-3 for x in e.values())
    assert [d[0] for d in sk.demandes] == ["Ticker"]                          # une seule demande pour toutes les cryptos
    assert D.ecarts_habituels(maintenant=NOW) == {}                           # un seul releve : pas encore de mediane
    for k, ecart in enumerate((0.2, 0.2, 0.2, 0.2, 0.2, 5.0)):                # un ecart aberrant ne deplace pas la mediane
        sk.ecart = ecart
        D.relever_ecarts(sk, NOW + (k + 1) * 3600)
    hab = D.ecarts_habituels(maintenant=NOW + 7 * 3600)
    assert len(hab) == len(MT.PAIRES) and all(abs(x - 0.2) < 1e-3 for x in hab.values())
    assert D.ecarts_habituels(maintenant=NOW + 30 * JOUR) == {}               # releves trop vieux : ignores
    sk.muet = True
    assert D.relever_ecarts(sk, NOW + 9 * 3600) == {} and len(D.lire_ecarts()["r"]) == 7       # panne : rien d'ecrit, rien de perdu
    assert D.relever_ecarts(None if False else type("Vide", (), {"paire": staticmethod(lambda s: None)})(), NOW) == {}


def test_contrats_a_terme_jours_et_heures_termines_seulement(etat):
    sk = FauxKraken()
    assert D.relever_externes(sk, NOW) == {"oi": 2, "fin": 2}
    E = D.lire_externes()
    j0 = NOW - NOW % JOUR
    assert E["oi"] == [[j0 - 2 * JOUR, 100.5], [j0 - JOUR, 110.0]]            # le jour en cours est ecarte
    assert [x[1] for x in E["fin"]] == [1e-5, -2e-5]                          # l'heure en cours aussi
    assert len(sk.urls) == 2 and all(u.startswith("https://futures.kraken.com/") for u in sk.urls)
    assert D.relever_externes(sk, NOW + 3600) == {"oi": None, "fin": None} and len(sk.urls) == 2      # pas avant 6 heures
    sk.muet = True
    assert D.relever_externes(sk, NOW + 7 * 3600) == {"oi": None, "fin": None} and D.lire_externes() == E   # panne : valeurs gardees
    assert D.empreinte_externes() == [2, j0 - JOUR, (NOW - 3600) // JOUR]
    M = MT.Marche({}, externes=D.lire_externes)
    assert M.externes()["oi"] == E["oi"]


def test_univers_pose_depuis_l_archive_puis_tenu_a_jour(etat):
    archive = FausseArchive({"AAAUSD_1440.csv": _csv(300), "XBTUSD_1440.csv": _csv(300, 30000.0, 10.0), "MORTEUSD_1440.csv": _csv(200),
                             "USDTUSD_1440.csv": _csv(300, 1.0, 0.0), "COLLEUSD_1440.csv": _csv(300, 1.0, 0.0), "EURUSD_1440.csv": _csv(300),
                             "COURTEUSD_1440.csv": _csv(20), "AAAUSD_60.csv": _csv(300), "AAAEUR_1440.csv": _csv(300), "notes.txt": "x"})
    sk = FauxKraken()
    sk.cotees += ["AAAUSDT"]
    sk.inconnues = {"MORTEUSD"}
    assert D.relever_univers(sk, NOW, dormir=lambda s: None)["demandes"] == 0          # rien tant que l'univers n'est pas pose
    lignes = []
    assert D.poser_univers(lignes.append, archive) == 0 and any("UNIVERS_POSE : 3 cryptos" in x for x in lignes)
    index = D.lire_index()
    assert sorted(index) == ["AAA", "BTC", "MORTE"]            # stables (liste ou prix colle a 1), devises, series courtes : ecartees
    assert index["AAA"]["n"] == 300 - D.DEBUT_ECARTE_J                              # la premiere semaine de cotation est ecartee
    ligne = A._lire_json(D._fichier_univers("AAA"))["b"][0]
    assert len(ligne) == 4 and abs(ligne[3] - 20 * ligne[2]) < 0.01                 # [jour, ouverture, cloture, volume en dollars]
    U = D.charger_univers()
    assert sorted(U) == ["AAA", "BTC", "MORTE"] and len(U["MORTE"]) == 193          # la crypto retiree de la cote reste classee
    b = D.relever_univers(sk, NOW, dormir=lambda s: None)
    assert b["mises_a_jour"] >= 2 and b["inconnues"] == 1 and b["nouvelles"] >= 1 and b["arret"] is None
    index = D.lire_index()
    assert index["MORTE"]["echecs"] == 1 and index["AAA"]["echecs"] == 0 and "NEUF" in index and "USDC" not in index and "EUR" not in index
    j0 = NOW - NOW % JOUR
    assert index["AAA"]["t"] == j0 - JOUR and index["NEUF"]["n"] == 39 - D.DEBUT_ECARTE_J     # bougies fermees seulement
    assert D.relever_univers(sk, NOW + 3600, dormir=lambda s: None)["demandes"] == 0          # pas redemandee avant 20 heures
    assert D.empreinte_univers() == [3, j0 - JOUR]
    # panne generale : cinq echecs de suite, arret, aucune crypto n'est comptee comme retiree
    sk.muet = True
    b = D.relever_univers(sk, NOW + 2 * JOUR, dormir=lambda s: None)
    assert b["arret"] and b["demandes"] == D.PANNES_DE_SUITE and b["inconnues"] == 0 and D.lire_index()["AAA"]["echecs"] == 0
    # une seconde pose ne raccourcit rien et garde le direct deja releve
    assert D.poser_univers(lambda x: None, archive) == 0 and D.lire_index()["AAA"]["t"] == j0 - JOUR


def test_releve_complet_ne_leve_jamais_et_n_ecrit_que_dans_l_etat(etat):
    avant = sorted(os.listdir(str(etat)))
    sk = FauxKraken()
    lignes = []
    b = D.relever(lignes.append, sk, NOW, dormir=lambda s: None)
    assert b["ecarts"] == len(MT.PAIRES) and b["externes"] == {"oi": 2, "fin": 2} and b["univers"]["demandes"] == 0 and len(lignes) == 1
    assert sorted(os.listdir(str(etat))) == sorted(set(avant) | {"agents_mille_etat"})

    class Casse:
        def __getattr__(self, nom):
            raise RuntimeError("panne")
    assert set(D.relever(None, Casse(), NOW, dormir=lambda s: None)) == {"ecarts", "externes", "univers"}
    assert D.main(["agents_mille_donnees.py", "etat"]) == 0


def test_les_agents_lisent_ces_donnees_par_le_marche(etat, monkeypatch):
    sk = FauxKraken()
    D.relever_externes(sk, NOW)
    D.poser_univers(lambda x: None, FausseArchive({"AAAUSD_1440.csv": _csv(300), "BBBUSD_1440.csv": _csv(300, 5.0, 0.02)}))
    M = A.charger_marche()
    assert sorted(M.large()) == ["AAA", "BBB"] and len(M.externes()["oi"]) == 2 and {"large", "ext"} <= M.vus
    e = A._empreintes(M, MT.Journal())
    assert e("large") and e("ext") and e("60") is None
    ancien = e("large")
    D._ecrire_index({})                                                          # univers vide : empreinte nulle, jamais en memoire
    assert A._empreintes(M, MT.Journal())("large") is None and ancien
    monkeypatch.setattr(A, "_donnees", lambda: None)                             # module absent : le marche se charge quand meme
    M2 = A.charger_marche()
    assert M2.large() == {} and M2.externes() == {}


def test_tour_de_service_fait_les_releves_sans_bloquer(etat, monkeypatch):
    faits = []

    class Releves:
        @staticmethod
        def relever(dire=None):
            faits.append(1)
            raise RuntimeError("panne des relevés")
    monkeypatch.setattr(A, "_donnees", lambda: Releves)
    monkeypatch.setattr(A, "maj_bougies", lambda: {"mises_a_jour": 0, "a_jour": 0, "requetes": 0, "arret": None})
    monkeypatch.setattr(A, "charger_marche", lambda: MT.Marche({}))
    lignes = []
    A.cmd_tour(dire=lignes.append)
    assert faits == [1] and any("Relevés reportés" in x for x in lignes) and A.lire_verdicts()        # le tour est fait malgre la panne
    monkeypatch.setenv("AGENTS_RELEVES", "0")
    A.cmd_tour(dire=lignes.append)
    assert faits == [1]
