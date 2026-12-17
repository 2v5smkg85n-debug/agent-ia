# -*- coding: utf-8 -*-
"""Tests de l'agent n° 1071, l'argent du monde (17/12/2026).

Aucun appel au reseau : le transport est remplace par un faux qui fabrique des reponses de la forme de chaque
source (chiffres inventes pour le test, sans rapport avec le marche)."""
import ast
import json
import os
import re
import sys
import time
import urllib.error

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import argent_monde as AM  # noqa: E402

T0 = 1797500000.0                 # 17/12/2026 vers 10 h UTC
JOUR = 86400


def _mois(n, depart=(2025, 9)):
    a, m = depart
    sortie = []
    for _ in range(n):
        sortie.append(f"{a}-{m:02d}")
        m += 1
        if m == 13:
            a, m = a + 1, 1
    return sortie


def _trimestres(n):
    return [f"{2025 + (i + 0) // 4}-Q{i % 4 + 1}" for i in range(n)]


def _jours(n, fin=T0):
    return [fin - (n - 1 - i) * JOUR for i in range(n)]


def _bri(colonnes, lignes):
    tete = colonnes + ["TITLE", "TIME_PERIOD", "OBS_VALUE"]
    corps = [",".join(list(cle) + ['"Titre, avec une virgule"', p, str(v)]) for cle, p, v in lignes]
    return ",".join(tete) + "\n" + "\n".join(corps) + "\n"


def _yahoo(pente):
    js = _jours(250)
    return json.dumps({"chart": {"result": [{"timestamp": [int(t) for t in js],
                                               "indicators": {"quote": [{"close": [100 * (1 + pente) ** i if i != 5 else None
                                                                                   for i in range(len(js))]}]}}],
                                 "error": None}})


def _kraken(paire, pente):
    return json.dumps({"error": [], "result": {paire: [[int(t), "1", "1", "1", str(50 * (1 + pente) ** i), "1", "1", 1]
                                                         for i, t in enumerate(_jours(300))], "last": 1}})


class Faux:
    """Faux transport : repond selon l'adresse, compte les demandes, peut mettre des maisons en panne."""

    def __init__(self, pannes=(), pentes=None):
        self.demandes, self.pannes = [], set(pannes)
        self.pentes = {"ACWI": 0.001, "XBTUSD": 0.002, "PAXGUSD": -0.001, "BNDW": 0.0, "CL%3DF": -0.002}
        self.pentes.update(pentes or {})

    def __call__(self, url, delai=None):
        assert AM.hote_permis(url), url
        self.demandes.append(url)
        if any(p in url for p in self.pannes):
            raise urllib.error.URLError("panne simulée")
        if "WS_TC" in url:
            return _bri(["TC_BORROWERS", "VALUATION"],
                        [((b, v), p, 1000 * k * (1.01 ** i)) for (b, v, k) in (("C", "M", 3), ("G", "N", 1), ("G", "M", 1),
                                                                               ("H", "M", 1), ("N", "M", 1))
                         for i, p in enumerate(_trimestres(6))])
        if "WS_CBTA" in url:
            lignes = []
            for zone, unite, n in (("US", "XDC", 14), ("US", "XDF_R_B1GQ", 14), ("XM", "USD", 14), ("JP", "USD", 14),
                                   ("CN", "USD", 13), ("GB", "USD", 14), ("CH", "USD", 14)):
                lignes += [((zone, unite), p, 1000 + 10 * i) for i, p in enumerate(_mois(n))]
            return _bri(["REF_AREA", "UNIT_MEASURE"], lignes)
        if "WS_CBPOL" in url:
            return _bri(["REF_AREA"], [((z,), p, 4.0 - (0.25 if i >= 12 else 0)) for z in ("US", "XM", "JP", "GB", "CN")
                                      for i, p in enumerate(_mois(14))])
        if "WS_EER" in url:
            return _bri(["REF_AREA"], [((z,), AM._periode_du(t), 100 + 0.01 * i) for z in ("US", "XM")
                                      for i, t in enumerate(_jours(270))])
        if "WS_SPP" in url:
            return _bri(["REF_AREA"], [((z,), p, 100 + i) for z in ("XW", "5R", "4T") for i, p in enumerate(_trimestres(6))])
        if "WS_GLI" in url:
            return _bri(["CURR_DENOM"], [(("USD",), p, 15_000_000 + 100_000 * i) for i, p in enumerate(_trimestres(6))])
        if "ecb.europa.eu" in url:
            return "KEY,TIME_PERIOD,OBS_VALUE\n" + "".join(f"k,{p},{17_000_000 + 50_000 * i}\n" for i, p in enumerate(_mois(14)))
        if "federalreserve.gov" in url:
            return ('"Series Description","M1","M2; Seasonally adjusted"\n"Unit:","Currency","Currency"\n'
                    '"Time Period","M1_N.M","M2.M"\n' + "".join(f"{p},1,{20000 + 100 * i}\n" for i, p in enumerate(_mois(14))))
        if "fiscaldata.treasury.gov" in url:
            return json.dumps({"data": [{"record_date": AM._periode_du(t), "tot_pub_debt_out_amt": str(4e13 + 1e10 * i)}
                                        for i, t in enumerate(_jours(300))][::-1]})
        if "worldbank.org" in url:
            base = 60.0 if "FM.LBL" in url else 1e14
            return json.dumps([{"page": 1}, [{"date": str(a), "value": base * (1 + 0.05 * (a - 2022))} for a in (2024, 2023, 2022)]])
        if "finance.yahoo.com" in url:
            symbole = url.split("/chart/")[1].split("?")[0]
            return _yahoo(self.pentes.get(symbole, 0.0005))
        if "kraken.com" in url:
            paire = url.split("pair=")[1].split("&")[0]
            return _kraken(paire, self.pentes.get(paire, 0.0))
        if "coingecko.com" in url:
            return json.dumps({"data": {"total_market_cap": {"usd": 2e12}, "market_cap_percentage": {"btc": 55.5},
                                        "updated_at": int(self.maintenant if hasattr(self, "maintenant") else T0)}})
        if "stablecoins.llama.fi" in url:
            return json.dumps([{"date": str(int(t)), "totalCirculatingUSD": {"peggedUSD": 2.5e11 * (1.001 ** i), "peggedEUR": 1e9}}
                               for i, t in enumerate(_jours(500))])
        if "api.llama.fi" in url:
            return json.dumps([{"date": int(t), "tvl": 6e10} for t in _jours(500)])
        raise AssertionError("adresse inattendue : " + url)


@pytest.fixture
def agent(tmp_path, monkeypatch):
    etat = tmp_path / "agents_mille_etat"
    monkeypatch.setattr(AM, "RACINE", str(tmp_path))
    monkeypatch.setattr(AM, "ETAT", str(etat))
    monkeypatch.setattr(AM, "DOSSIER", str(etat / "argent_monde"))
    monkeypatch.setattr(AM, "PAUSE_S", 0)
    faux = Faux()
    monkeypatch.setattr(AM, "_transport", faux)
    return faux


def _fichiers(base):
    return sorted(os.path.relpath(os.path.join(d, f), base) for d, _, fs in os.walk(base) for f in fs)


# ------------------------------------------------------------------ le passage complet
def test_passage_complet_lit_tous_les_reservoirs(agent, tmp_path):
    dits = []
    bilan = AM.passage(dire=dits.append, maintenant=T0)
    assert bilan["lues"] == len(AM.SOURCES) == 24 and bilan["pannes"] == 0 and bilan["a_jour"] == 24
    texte = open(AM._chemin("rapport.txt"), encoding="utf-8").read()
    for titre in ("L'ARGENT DU MONDE — agent n° 1071", "OÙ VA L'ARGENT", "LES ROBINETS", "LA MONNAIE", "LES DETTES",
                  "LES ACTIONS", "LES OBLIGATIONS", "L'OR ET LE PÉTROLE", "LE DOLLAR ET L'EURO", "LES LOGEMENTS",
                  "LES DOLLARS HORS DES ÉTATS-UNIS", "LES CRYPTOS", "LES ORDRES DE GRANDEUR", "CE QUE JE NE VOIS PAS"):
        assert titre in texte, titre
    assert "Sources à jour : 24 sur 24" in texte and "SOURCES EN PANNE" not in texte
    assert "ne promettent aucun gain" in texte and "ne pas les additionner" in texte
    assert "1071" in dits[0] and "24 sources lues" in dits[0]
    assert all(len(l) <= AM.LARGEUR for l in texte.splitlines()), "une ligne dépasse l'écran du téléphone"
    assert not re.search(r"\d\.\d", texte), "un nombre garde un point au lieu de la virgule française"
    assert _fichiers(str(tmp_path)) == sorted(os.path.join("agents_mille_etat", "argent_monde", f)
                                               for f in ("journal.json", "passage.json", "rapport.txt", "sources.json"))


def test_un_nombre_et_son_unite_ne_sont_jamais_coupes(agent):
    AM.passage(maintenant=T0)
    for ligne in AM.rapport(maintenant=T0).splitlines():
        assert not ligne.strip().startswith(("%", "Md$", "pt ")), ligne
        assert not ligne.rstrip().endswith(("−", "+")), ligne


def test_les_six_banques_centrales_s_additionnent_au_dernier_mois_commun(agent):
    AM.passage(maintenant=T0)
    c = AM._compteurs(AM._lire_json(AM._chemin("sources.json"), {}))
    total = c["bilans_total"]
    assert total["date"] == _mois(13)[-1]                    # la Chine a un mois de retard : on s'arrete a son dernier mois
    assert total["valeur"] == pytest.approx(6 * (1000 + 10 * 12))
    assert c["bilan_US"]["date"] == _mois(14)[-1] and c["bilan_US"]["valeur"] == 1130    # serie en dollars, pas la part de la production
    assert c["dollars_dehors"]["valeur"] == pytest.approx(15500.0)                       # millions -> milliards
    assert c["credit_etats"]["valeur"] == pytest.approx(1000 * 1.01 ** 5)
    assert c["monnaie_monde"]["valeur"] == pytest.approx(0.66 * 1.1e14 / 1e9)


# ------------------------------------------------------------------ pannes
def test_une_source_en_panne_ne_gene_pas_les_autres(agent):
    agent.pannes = {"finance.yahoo.com", "worldbank.org"}
    bilan = AM.passage(maintenant=T0)
    assert bilan["pannes"] == 10 and bilan["lues"] == 14      # 8 cours Yahoo + 2 lectures Banque mondiale
    texte = " ".join(AM.rapport(maintenant=T0).replace(AM.INSECABLE, " ").split())
    assert "SOURCES EN PANNE OU PAS ENCORE LUES" in texte and "donnée introuvable" in texte
    assert "LES CRYPTOS" in texte and "LES DETTES" in texte and "Sources à jour : 14 sur 24" in texte
    assert "Actions du monde" in texte.split("SOURCES EN PANNE")[1]


def test_une_panne_garde_le_dernier_releve_avec_sa_date(agent):
    AM.passage(maintenant=T0)
    agent.pannes = {"kraken.com"}
    AM.passage(maintenant=T0 + 2 * 3600)
    e = AM._lire_json(AM._chemin("sources.json"), {})["bitcoin"]
    assert e["ok"] is False and e["lu"] == T0 and e["compteurs"] and "URLError" in e["erreur"]
    texte = " ".join(AM.rapport(maintenant=T0 + 2 * 3600).replace(AM.INSECABLE, " ").split())
    assert "Bitcoin" in texte and "source en panne, dernier relevé gardé" in texte
    assert "dernier relevé du 17/12/2026" in texte


def test_une_reponse_illisible_est_une_panne_pas_un_plantage(agent, monkeypatch):
    monkeypatch.setattr(AM, "_transport", lambda url, delai=None: "<html>erreur 502</html>")
    bilan = AM.passage(maintenant=T0)
    assert bilan["lues"] == 0 and bilan["pannes"] == 24
    assert "Pas encore assez de relevés" in AM.rapport(maintenant=T0)


# ------------------------------------------------------------------ politesse
def test_l_agent_ne_redemande_pas_ce_qu_il_vient_de_lire(agent):
    AM.passage(maintenant=T0)
    n = len(agent.demandes)
    assert n == 25                                             # 24 sources, dont une qui lit deux tableaux
    assert AM.passage(maintenant=T0 + 600)["demandes"] == 0   # dix minutes plus tard : rien
    heure = AM.passage(maintenant=T0 + 3700)
    assert heure["demandes"] == 11                             # seules les sources horaires
    assert all(any(h in u for h in ("yahoo", "kraken", "coingecko")) for u in agent.demandes[n:])
    assert AM.passage(maintenant=T0 + JOUR + 4000)["demandes"] > 11       # le lendemain : les sources du jour aussi
    assert AM.passage(maintenant=T0 + JOUR + 4100, tout=True)["demandes"] == 25


def test_une_source_en_panne_attend_trois_heures(agent):
    agent.pannes = {"WS_TC"}
    AM.passage(maintenant=T0)
    agent.demandes.clear()
    AM.passage(maintenant=T0 + 3700)
    assert not any("WS_TC" in u for u in agent.demandes)
    AM.passage(maintenant=T0 + 3 * 3600 + 60)
    assert any("WS_TC" in u for u in agent.demandes)


def test_pause_entre_deux_demandes(agent, monkeypatch):
    pauses = []
    monkeypatch.setattr(AM, "PAUSE_S", 1)
    monkeypatch.setattr(AM.time, "sleep", pauses.append)
    AM.passage(maintenant=T0)
    assert pauses == [1] * 24                                  # 25 demandes, 24 pauses


# ------------------------------------------------------------------ adresses, cles, liens
def test_seules_les_maisons_permises_et_jamais_binance():
    texte = open(os.path.join(RACINE, "argent_monde.py"), encoding="utf-8").read()
    assert "binance" not in texte.lower()
    adresses = list(AM.URLS.values()) + [AM.YAHOO % "ACWI", AM.KRAKEN % "XBTUSD", AM.BANQUE_MONDIALE % "X", AM.BRI]
    assert all(AM.hote_permis(u) for u in adresses)
    for refuse in ("http://stats.bis.org/x", "https://api.binance.com/api", "https://stats.bis.org.exemple.fr/x",
                   "ftp://api.kraken.com/x", "https://exemple.fr/?u=https://api.kraken.com"):
        assert not AM.hote_permis(refuse)
        with pytest.raises(PermissionError):
            AM._transport(refuse)
    with pytest.raises(urllib.error.URLError):
        AM._Renvois().redirect_request(None, None, 302, "", {}, "https://ailleurs.exemple/")


def test_aucune_cle_aucun_modele_bibliotheque_standard_seulement():
    chemin = os.path.join(RACINE, "argent_monde.py")
    texte = open(chemin, encoding="utf-8").read()
    arbre = ast.parse(texte)
    imports = set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            imports |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            imports.add((n.module or "").split(".")[0])
    assert imports <= {"calendar", "csv", "io", "json", "math", "os", "re", "sys", "textwrap", "time", "urllib"}, imports
    for mot in ("api_key", "apikey", "secret", "password", "authorization", "bearer", "token", "openai", "ollama", "groq",
                "paper_trading", "kraken_paper", "revolut", "entonnoir", "ouvrir_position", "acheter(", "addorder", "private"):
        assert mot not in texte.lower(), mot
    for n in ast.walk(arbre):                                   # aucune suppression, aucune commande lancee, lecture simple (GET)
        if isinstance(n, ast.Call):
            cible = getattr(n.func, "attr", getattr(n.func, "id", ""))
            assert cible not in ("remove", "unlink", "rmtree", "system", "Popen", "run", "call", "chmod"), cible
    assert "data=" not in texte and 'method="POST"' not in texte


def test_ecriture_refusee_hors_de_son_dossier(agent, tmp_path):
    for ailleurs in (tmp_path / "paper_trading.json", tmp_path / "agents_mille_etat" / "etat.json",
                     tmp_path / "agents_mille_etat" / "argent_monde" / ".." / "rapport.txt"):
        with pytest.raises(PermissionError):
            AM._ecrire(str(ailleurs), "x")
    assert not os.path.exists(tmp_path / "paper_trading.json")


# ------------------------------------------------------------------ calculs
def test_variations_sur_une_serie_connue():
    serie = [(AM._periode_du(t), 100.0 + i) for i, t in enumerate(_jours(400))]
    v = AM.variations(serie, "jour")
    assert v["1 sem."] == pytest.approx((499 / 492 - 1) * 100, abs=1e-3)
    assert v["1 mois"] == pytest.approx((499 / 469 - 1) * 100, abs=1e-3)
    assert v["1 an"] == pytest.approx((499 / 134 - 1) * 100, abs=1e-3)
    assert AM.variations(serie[-5:], "jour") == {"1 sem.": None, "1 mois": None, "3 mois": None, "1 an": None}
    assert AM.variations([("2026-Q1", 100), ("2026-Q2", 102)], "trimestre") == {"3 mois": 2.0, "1 an": None}
    assert AM.variations([("2026-09", 4.0), ("2026-10", 3.75)], "mois", "taux")["1 mois"] == -0.25
    assert AM.variations([("2024", 100), ("2025", 110)], "an") == {"1 an": 10.0}


def test_dates_lues_et_ecrites_en_francais():
    assert AM._jour_de("2026-12-15") - AM._jour_de("2026-12-08") == 7
    assert AM._jour_de("2026-Q2") == AM._jour_de("2026-06")
    assert AM._date_fr("2026-10") == "oct. 2026" and AM._date_fr("2026-Q2") == "2e trim. 2026"
    assert AM._date_fr("2026-12-15") == "15/12/2026" and AM._date_fr("2025") == "2025"
    with pytest.raises(ValueError):
        AM._jour_de("hier")


def test_sens_tient_compte_du_seuil_et_de_la_duree():
    c = AM.compteur("x", "actions", "X", [("2026-11-17", 100), ("2026-12-10", 101.5), ("2026-12-17", 101.9)], "jour", "prix",
                    2.0, "test")
    assert AM.sens(c, "1 mois") == "stable" and AM.sens(c, "3 mois") is None       # +1,9 % sous le seuil de 2 %
    c["var"]["1 mois"] = 2.1
    assert AM.sens(c, "1 mois") == "entre"
    c["var"]["1 sem."] = -1.1                                                      # seuil d'une semaine : 2 % x racine(7/30)
    assert AM.sens(c, "1 sem.") == "sort"


def _verdict(pentes):
    AM._transport.pentes.update(pentes)
    AM.passage(maintenant=T0, tout=True)
    return "\n".join(AM._lignes_verdict(AM._compteurs(AM._lire_json(AM._chemin("sources.json"), {}))))


def test_lecture_vers_le_risque(agent):
    v = _verdict({"ACWI": 0.002, "XBTUSD": 0.004})
    assert "l'argent va vers le risque" in v and "Monte ou grossit : actions du monde" in v
    assert "les monnaies stables grossissent" in v and "ajoutent de la monnaie" in v


def test_lecture_vers_l_abri(agent):
    v = _verdict({"ACWI": -0.002, "XBTUSD": -0.004, "PAXGUSD": 0.002})
    assert "l'argent cherche un abri" in v and "or" in v.split("montent :")[1]


def test_lecture_sans_direction(agent):
    v = _verdict({"ACWI": 0.0, "XBTUSD": 0.0, "PAXGUSD": 0.0})
    assert "pas de direction nette" in v


# ------------------------------------------------------------------ le carnet de l'agent
def test_le_total_des_cryptos_prend_sa_tendance_dans_le_carnet(agent):
    AM.passage(maintenant=T0)
    assert "premier relevé, la tendance viendra avec les jours" in AM.rapport(maintenant=T0)
    for j in range(1, 9):
        agent.maintenant = T0 + j * JOUR
        AM.passage(maintenant=T0 + j * JOUR)
    journal = AM._lire_json(AM._chemin("journal.json"), {})
    assert len(journal["cryptos_total"]) == 9 and len(journal["part_bitcoin"]) == 9
    c = AM._compteurs(AM._lire_json(AM._chemin("sources.json"), {}))["cryptos_total"]
    assert c["var"]["1 sem."] == 0.0 and c["var"]["1 mois"] is None


def test_le_carnet_oublie_ce_qui_a_plus_de_400_jours(agent):
    c = AM.compteur("k", "cryptos", "K", [(AM._periode_du(T0), 1.0)], "jour", "quantite", 1.0, "test")
    c["journal"] = True
    journal = {"k": {AM._periode_du(T0 - 500 * JOUR): 2.0, AM._periode_du(T0 - 100 * JOUR): 3.0}}
    AM._journal([c], journal, T0)
    assert sorted(journal["k"]) == [AM._periode_du(T0 - 100 * JOUR), AM._periode_du(T0)]


# ------------------------------------------------------------------ commandes et branchement
def test_rapport_et_resume_ne_demandent_rien_a_personne(agent, monkeypatch, capsys):
    assert AM.resume() == [] and AM.main(["x", "rapport"]) == 1
    AM.passage(maintenant=T0)

    def interdit(url, delai=None):
        raise AssertionError("aucune demande permise ici")
    monkeypatch.setattr(AM, "_transport", interdit)
    capsys.readouterr()
    assert AM.main(["x", "rapport"]) == 0 and AM.main(["x", "etat"]) == 0
    sortie = capsys.readouterr().out
    assert "L'ARGENT DU MONDE" in sortie and "24 sources à jour sur 24" in sortie and "une fois par semaine" in sortie
    r = AM.resume()
    assert 3 <= len(r) <= 8 and "python3 argent_monde.py rapport" in r[-1]
    assert AM.main(["x", "inconnu"]) == 1


def test_branche_sur_les_1000_agents_sans_les_changer(agent, tmp_path, monkeypatch):
    import agents_mille as A
    import agents_mille_metiers as MT
    etat = str(tmp_path / "agents_mille_etat")
    monkeypatch.setattr(A, "RACINE", str(tmp_path))
    monkeypatch.setattr(A, "ETAT", etat)
    assert len(MT.catalogue()) == 1000                          # un agent de plus a cote, pas dans le catalogue
    assert A._lignes_argent() == []
    dits = []
    bilan = A.argent(dire=dits.append, maintenant=T0)
    assert bilan["a_jour"] == 24 and AM.DOSSIER == os.path.join(etat, "argent_monde")
    assert any("Lecture" in l for l in A._lignes_argent())
    monkeypatch.setenv("AGENTS_ARGENT", "0")
    assert A.argent(dire=dits.append) is None
    monkeypatch.delenv("AGENTS_ARGENT")

    def casse(**_):
        raise RuntimeError("panne")
    monkeypatch.setattr(AM, "passage", casse)
    assert A.argent(dire=dits.append) is None and "les 1000 agents continuent" in dits[-1]
    texte = open(os.path.join(RACINE, "agents_mille.py"), encoding="utf-8").read()
    assert "http" not in texte.lower() and "urllib" not in texte


def test_tourne_avec_python_3_10():
    """Le VPS est en Python 3.10 : le fichier doit se compiler avec la grammaire de cette version."""
    texte = open(os.path.join(RACINE, "argent_monde.py"), encoding="utf-8").read()
    ast.parse(texte, feature_version=(3, 10))
    assert time.gmtime(T0).tm_year == 2026
