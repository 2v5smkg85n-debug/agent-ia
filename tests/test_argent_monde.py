# -*- coding: utf-8 -*-
"""Tests de l'agent n° 1071, l'argent du monde (17/12/2026, elargi le meme jour : 45 sources, cles facultatives).

Aucun appel au reseau : le transport est remplace par un faux qui fabrique des reponses de la forme de chaque
source (chiffres inventes pour le test, sans rapport avec le marche)."""
import ast
import json
import os
import re
import sys
import stat
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import argent_monde as AM  # noqa: E402

VRAI_TRANSPORT = AM._transport   # garde avant que les tests le remplacent par un faux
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


def _semestres(n):
    return [f"{2024 + i // 2}-S{i % 2 + 1}" for i in range(n)]


def _yahoo(pente):
    js = _jours(250)
    return json.dumps({"chart": {"result": [{"timestamp": [int(t) for t in js],
                                               "indicators": {"quote": [{"close": [100 * (1 + pente) ** i if i != 5 else None
                                                                                   for i in range(len(js))]}]}}],
                                 "error": None}})


def _kraken(paire, pente):
    return json.dumps({"error": [], "result": {paire: [[int(t), "1", "1", "1", str(50 * (1 + pente) ** i), "1", "1", 1]
                                                         for i, t in enumerate(_jours(300))], "last": 1}})


CLE_FRED = "abcdefghijklmnop0123456789abcdef"          # forme d'une cle FRED, inventee pour le test
CLE_CG = "CG-cleDeDemonstration42"
CLE_CMC = "cmc-1234-cle-inventee-5678"
RYTHMES_FRED = dict({s[3]: s[4] for s in AM.SERIES_FRED}, WTREGEN="semaine", RRPONTSYD="jour")


def _observations(serie, combien):
    """Reponse de la forme de FRED : du plus recent au plus ancien, une valeur manquante notee par un point."""
    rythme = RYTHMES_FRED[serie]
    if rythme == "jour":
        dates = [AM._periode_du(t) for t in _jours(combien)]
    elif rythme == "semaine":
        dates = [AM._periode_du(T0 - 8 * JOUR - 7 * JOUR * i) for i in range(combien)][::-1]
    elif rythme == "mois":
        dates = [m + "-01" for m in _mois(combien)]
    else:
        dates = ["2025-04-01", "2025-07-01", "2025-10-01", "2026-01-01", "2026-04-01", "2026-07-01"][-combien:]
    base = {"WALCL": 6_700_000, "WTREGEN": 800_000, "RRPONTSYD": 10}.get(serie)
    obs = [{"date": d, "value": str(base if base else 100 + i)} for i, d in enumerate(dates)]
    if serie == "RRPONTSYD":
        obs[-1]["value"] = "."                       # jour ferie : pas de valeur
    return json.dumps({"observations": obs[::-1]})


class Faux:
    """Faux transport : repond selon l'adresse, compte les demandes, garde les en-tetes, peut mettre des maisons en
    panne."""

    def __init__(self, pannes=(), pentes=None):
        self.demandes, self.entetes, self.pannes = [], [], set(pannes)
        self.pentes = {"ACWI": 0.001, "XBTUSD": 0.002, "PAXGUSD": -0.001, "BNDW": 0.0, "CL=F": -0.002}
        self.pentes.update(pentes or {})
        self.refus = None                                    # code de refus simule pour la maison de Saint-Louis
        self.trop = {}                                       # morceau d'adresse -> nombre de « trop de demandes » a rendre
        self.bavard = False                                  # la maison recopie la cle dans son message d'erreur

    def __call__(self, url, delai=None, entetes=None):
        assert AM.hote_permis(url), url
        self.demandes.append(url)
        self.entetes.append(dict(entetes or {}))
        if any(p in url for p in self.pannes):
            raise urllib.error.URLError("panne simulée sur " + url)
        for morceau in self.trop:
            if morceau in url and self.trop[morceau] > 0:
                self.trop[morceau] -= 1
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
        hote = urllib.parse.urlsplit(url).hostname
        if "WS_TC" in url:
            return _bri(["BORROWERS_CTY", "TC_BORROWERS", "VALUATION"],
                        [((z, b, v), p, 1000 * k * (1.01 ** i))
                         for z in ("5A", "US", "CN", "XM", "JP")
                         for (b, v, k) in (("C", "M", 3), ("G", "N", 1), ("G", "M", 1), ("H", "M", 1), ("N", "M", 1))
                         for i, p in enumerate(_trimestres(6))])
        if "WS_CBTA" in url:
            lignes = []
            for zone, unite, n in (("US", "XDC", 14), ("US", "XDF_R_B1GQ", 14), ("XM", "USD", 14), ("JP", "USD", 14),
                                   ("CN", "USD", 13), ("GB", "USD", 14), ("CH", "USD", 14)):
                lignes += [((zone, unite), p, 1000 + 10 * i) for i, p in enumerate(_mois(n))]
            return _bri(["REF_AREA", "UNIT_MEASURE"], lignes)
        if "WS_CBPOL" in url:
            # cinq grandes banques qui baissent, deux qui montent, une qui ne bouge pas, et une serie arretee en 1998
            lignes = [((z,), p, 4.0 - (0.25 if i >= 12 else 0)) for z in ("US", "XM", "JP", "GB", "CN")
                      for i, p in enumerate(_mois(14))]
            lignes += [((z,), p, 9.0 + (0.5 if i >= 12 else 0)) for z in ("BR", "TR") for i, p in enumerate(_mois(14))]
            lignes += [(("CH",), p, 1.0) for p in _mois(14)]
            lignes += [(("FR",), p, 3.3) for p in _mois(14, depart=(1997, 11))]
            return _bri(["REF_AREA"], lignes)
        if "WS_EER" in url:
            return _bri(["REF_AREA"], [((z,), AM._periode_du(t), 100 + 0.01 * i) for z in ("US", "XM")
                                      for i, t in enumerate(_jours(270))])
        if "WS_SPP" in url:
            return _bri(["REF_AREA"], [((z,), p, 100 + i) for z in ("XW", "5R", "4T") for i, p in enumerate(_trimestres(6))])
        if "WS_GLI" in url and "Q.TO1" in url:
            return _bri(["CURR_DENOM"], [(("TO1",), p, 50_000_000 + 100_000 * i) for i, p in enumerate(_trimestres(6))])
        if "WS_GLI" in url:
            return _bri(["CURR_DENOM", "UNIT_MEASURE"],
                        [((d, d), p, k + 100_000 * i) for d, k in (("USD", 15_000_000), ("EUR", 5_000_000))
                         for i, p in enumerate(_trimestres(6))])
        if "WS_OTC_DERIV2" in url:
            return _bri(["DER_TYPE"], [((d,), p, k * (1 + 0.1 * i)) for d, k in (("A", 800_000_000), ("D", 20_000_000))
                                      for i, p in enumerate(_semestres(4))])
        if hote == "data-api.ecb.europa.eu":
            return "KEY,TIME_PERIOD,OBS_VALUE\n" + "".join(f"k,{p},{17_000_000 + 50_000 * i}\n" for i, p in enumerate(_mois(14)))
        if hote == "www.federalreserve.gov":
            return ('"Series Description","M1","M2; Seasonally adjusted"\n"Unit:","Currency","Currency"\n'
                    '"Time Period","M1_N.M","M2.M"\n' + "".join(f"{p},1,{20000 + 100 * i}\n" for i, p in enumerate(_mois(14))))
        if "debt_to_penny" in url:
            return json.dumps({"data": [{"record_date": AM._periode_du(t), "tot_pub_debt_out_amt": str(4e13 + 1e10 * i)}
                                        for i, t in enumerate(_jours(300))][::-1]})
        if "operating_cash_balance" in url:
            return json.dumps({"data": [{"record_date": AM._periode_du(t), "open_today_bal": str(900_000 + 100 * i),
                                         "close_today_bal": "null", "account_type": "TGA"}
                                        for i, t in enumerate(_jours(300))][::-1]})
        if "reverserepo" in url:
            ops = [{"operationType": "Reverse Repo", "operationDate": AM._periode_du(t), "totalAmtAccepted": 5e9 + 1e7 * i}
                   for i, t in enumerate(_jours(300))]
            ops.append({"operationType": "Repo", "operationDate": AM._periode_du(T0), "totalAmtAccepted": 9e12})
            return json.dumps({"repo": {"operations": ops}})
        if "/sofr/" in url:
            return json.dumps({"refRates": [{"effectiveDate": AM._periode_du(t), "percentRate": 4.2, "volumeInBillions": 3000 + i}
                                            for i, t in enumerate(_jours(270))][::-1]})
        if hote == "data.financialresearch.gov":
            return json.dumps([[m + "-28", 8e12 + 1e10 * i] for i, m in enumerate(_mois(14))])
        if hote == "api.worldbank.org":
            base = 60.0 if "FM.LBL" in url else 1e14
            return json.dumps([{"page": 1}, [{"date": str(a), "value": base * (1 + 0.05 * (a - 2022))} for a in (2024, 2023, 2022)]])
        if "/spark?" in url:
            symboles = [urllib.parse.unquote(s) for s in url.split("symbols=")[1].split("&")[0].split(",")]
            assert len(symboles) <= 20, "Yahoo refuse plus de vingt cours par demande"
            js = _jours(250)
            return json.dumps({s: {"symbol": s, "timestamp": [int(x) for x in js],
                                   "close": [100 * (1 + self.pentes.get(s, 0.0005)) ** i if i != 5 else None
                                             for i in range(len(js))]} for s in symboles})
        if hote == "query1.finance.yahoo.com":
            symbole = urllib.parse.unquote(url.split("/chart/")[1].split("?")[0])
            return _yahoo(self.pentes.get(symbole, 0.0005))
        if hote == "futures.kraken.com":
            return json.dumps({"tickers": [
                {"tag": "perpetual", "openInterest": 1000, "markPrice": 50000.0, "suspended": False},
                {"tag": "month", "openInterest": 5, "markPrice": 50000.0, "suspended": False},
                {"tag": "perpetual", "openInterest": 9e9, "markPrice": 1.0, "suspended": True}]})
        if hote == "api.kraken.com":
            paire = url.split("pair=")[1].split("&")[0]
            return _kraken(paire, self.pentes.get(paire, 0.0))
        if hote == "publicreporting.cftc.gov":
            finance = "gpe5-46if" in url
            assert finance or "72hh-3qpy" in url
            lignes = []
            for code, _c, _n in (AM.MARCHES_FINANCE if finance else AM.MARCHES_MATIERES):
                assert code in url
                for i in range(60):
                    x = {"report_date_as_yyyy_mm_dd": AM._periode_du(T0 - 3 * JOUR - 7 * JOUR * i) + "T00:00:00.000",
                         "cftc_contract_market_code": code}
                    if finance:
                        x.update(lev_money_positions_long="1000", lev_money_positions_short=str(3000 + 10 * i),
                                 asset_mgr_positions_long="9000", asset_mgr_positions_short="4000")
                    else:
                        x.update(m_money_positions_long_all="7000", m_money_positions_short_all="2000")
                    lignes.append(x)
            return json.dumps(lignes)
        if hote == "api.coingecko.com":
            if url.endswith("/ping"):
                return json.dumps({"gecko_says": "(V3) To the Moon!"})
            if "coins/markets" in url:
                stables = [{"symbol": "usdt", "name": "Tether", "price_change_percentage_30d_in_currency": 0.0,
                            "price_change_percentage_7d_in_currency": 0.0}] * 10
                autres = [{"symbol": f"c{i}", "name": f"Crypto {i}",
                           "price_change_percentage_30d_in_currency": 1.0 if i < 30 else -1.0,
                           "price_change_percentage_7d_in_currency": 1.0 if i < 45 else -1.0} for i in range(90)]
                return json.dumps(stables + autres)
            if "public_treasury" in url:
                return json.dumps({"total_holdings": 1_000_000, "market_cap_dominance": 4.76, "companies": []})
            return json.dumps({"data": {"total_market_cap": {"usd": 2e12}, "market_cap_percentage": {"btc": 55.5, "eth": 11.5},
                                        "updated_at": int(self.maintenant if hasattr(self, "maintenant") else T0)}})
        if hote == "stablecoins.llama.fi":
            if "stablecoincharts" in url:
                return json.dumps([{"date": str(int(t)), "totalCirculatingUSD": {"peggedUSD": 2.5e11 * (1.001 ** i), "peggedEUR": 1e9}}
                                   for i, t in enumerate(_jours(500))])
            if "stablecoinchains" in url:
                return json.dumps([{"name": n, "totalCirculatingUSD": {"peggedUSD": v, "peggedEUR": 0}}
                                   for n, v in (("Ethereum", 5e10), ("Tron", 3e10), ("Solana", 1e10), ("Base", 6e9), ("Autre", 4e9))])
            return json.dumps({"peggedAssets": [
                {"symbol": s, "pegType": "peggedUSD", "circulating": {"peggedUSD": v},
                 "circulatingPrevWeek": {"peggedUSD": v * 0.99}, "circulatingPrevMonth": {"peggedUSD": v * 0.95}}
                for s, v in (("USDT", 1.5e11), ("USDC", 6e10))] + [{"symbol": "USDT", "pegType": "peggedEUR", "circulating": {}}]})
        if hote == "api.llama.fi":
            if "historicalChainTvl" in url:
                return json.dumps([{"date": int(t), "tvl": 6e10} for t in _jours(500)])
            if "overview/dexs" in url:
                return json.dumps({"total7d": 4e10, "total14dto7d": 5e10, "total30d": 2e11, "total60dto30d": 1.6e11})
            return json.dumps([{"name": n, "tvl": v} for n, v in (("Ethereum", 3e10), ("Solana", 1e10), ("Tron", 5e9),
                                                                  ("Base", 3e9), ("Autre", 2e9))])
        if hote == "api.alternative.me":
            return json.dumps({"data": [{"value": str(20 + (i % 3)), "value_classification": "Extreme Fear",
                                         "timestamp": str(int(t))} for i, t in enumerate(_jours(400))][::-1]})
        if hote == "api.blockchain.info":
            return json.dumps({"values": [{"x": int(t), "y": 1e10} for t in _jours(360, fin=T0 - 9 * JOUR)]})
        if hote == "api.stlouisfed.org":
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
            assert q.get("api_key") == CLE_FRED and not entetes, "la clé FRED voyage dans l'adresse, vers Saint-Louis seulement"
            if self.bavard:
                raise urllib.error.URLError("la maison répète la clé " + q["api_key"])
            if self.refus:
                raise urllib.error.HTTPError(url, self.refus, "Bad Request", {}, None)
            return _observations(q["series_id"], int(q["limit"]))
        if hote == "pro-api.coinmarketcap.com":
            if "/public-api/" in url:                        # la porte sans cle : aucune en-tete de cle
                assert not entetes
            else:
                assert (entetes or {}).get("X-CMC_PRO_API_KEY") == CLE_CMC
                if self.refus:
                    raise urllib.error.HTTPError(url, self.refus, "Unauthorized", {}, None)
            return json.dumps({"status": {"error_code": 0}, "data": {
                "stablecoin_volume_24h": 7e10, "derivatives_volume_24h": 5e11, "last_updated": "2026-12-17T10:00:00.000Z",
                "quote": {"USD": {"total_volume_24h": 9e10, "altcoin_market_cap": 8e11, "defi_volume_24h": 6e9}}}})
        raise AssertionError("adresse inattendue : " + url)


@pytest.fixture
def agent(tmp_path, monkeypatch):
    etat = tmp_path / "agents_mille_etat"
    monkeypatch.setattr(AM, "RACINE", str(tmp_path))
    monkeypatch.setattr(AM, "ETAT", str(etat))
    monkeypatch.setattr(AM, "DOSSIER", str(etat / "argent_monde"))
    monkeypatch.setattr(AM, "PAUSE_S", 0)
    monkeypatch.setattr(AM, "ATTENTE_S", 0)
    for variable, _usage, _lien in AM.CLES.values():       # aucune cle de la machine ne doit entrer dans les tests
        monkeypatch.delenv(variable, raising=False)
    faux = Faux()
    monkeypatch.setattr(AM, "_transport", faux)
    return faux


def _fichiers(base):
    return sorted(os.path.relpath(os.path.join(d, f), base) for d, _, fs in os.walk(base) for f in fs)


def _compteurs():
    return AM._compteurs(AM._lire_json(AM._chemin("sources.json"), {}))


def _plat(texte):
    return " ".join(texte.replace(AM.INSECABLE, " ").split())


SANS_CLE = 44            # sources qui tournent sans aucune cle
DEMANDES = 46            # deux d'entre elles lisent deux tableaux


# ------------------------------------------------------------------ le passage complet
def test_passage_complet_lit_tous_les_reservoirs(agent, tmp_path):
    dits = []
    bilan = AM.passage(dire=dits.append, maintenant=T0)
    assert len(AM.SOURCES) == 45 and len(AM._allumees()) == SANS_CLE and [s[0] for s in AM._eteintes()] == ["fred"]
    assert bilan["lues"] == SANS_CLE and bilan["pannes"] == 0 and bilan["a_jour"] == SANS_CLE
    assert bilan["sources"] == SANS_CLE and bilan["eteintes"] == 1 and bilan["remises"] == 0
    texte = open(AM._chemin("rapport.txt"), encoding="utf-8").read()
    for titre in ("L'ARGENT DU MONDE — agent n° 1071", "OÙ VA L'ARGENT", "LES SIGNAUX", "LES ROBINETS",
                  "LA LIQUIDITÉ AMÉRICAINE", "LA MONNAIE", "LES DETTES", "LE CRÉDIT AUX ENTREPRISES", "LES ACTIONS",
                  "LES SECTEURS", "LES OBLIGATIONS ET LES TAUX", "L'OR ET LES MATIÈRES PREMIÈRES",
                  "LE DOLLAR ET LES MONNAIES", "LES LOGEMENTS ET L'IMMOBILIER", "L'ARGENT QUI PASSE LES FRONTIÈRES",
                  "LES PARIS FINANCIERS", "LES GROS ACTEURS", "LA PEUR ET LA TENSION", "LES CRYPTOS",
                  "LES ORDRES DE GRANDEUR", "SOURCES ÉTEINTES (une clé gratuite les allume)", "CE QUE JE NE VOIS PAS"):
        assert titre in texte, titre
    assert "LES BANQUES AMÉRICAINES" not in texte and "LES MÉNAGES AMÉRICAINS" not in texte     # elles demandent la cle FRED
    assert "Sources à jour : 44 sur 44 ; 1 éteinte faute de clé" in _plat(texte) and "SOURCES EN PANNE" not in texte
    assert "python3 argent_monde.py cle fred" in _plat(texte) and "argent_monde.py cle coinmarketcap" not in _plat(texte)
    assert "ne promettent aucun gain" in texte and "ne pas les additionner" in texte
    assert "1071" in dits[0] and "44 sources lues" in dits[0] and "1 éteinte faute de clé" in dits[0]
    assert all(len(l) <= AM.LARGEUR for l in texte.splitlines()), "une ligne dépasse l'écran du téléphone"
    assert not re.search(r"\d\.\d", texte), "un nombre garde un point au lieu de la virgule française"
    assert _fichiers(str(tmp_path)) == sorted(os.path.join("agents_mille_etat", "argent_monde", f)
                                               for f in ("journal.json", "passage.json", "rapport.txt", "sources.json"))
    assert len(_compteurs()) >= 125                              # plus de cent vingt-cinq lignes suivies sans aucune cle


def test_un_nombre_et_son_unite_ne_sont_jamais_coupes(agent):
    AM.passage(maintenant=T0)
    for ligne in AM.rapport(maintenant=T0).splitlines():
        assert not ligne.strip().startswith(("%", "Md$", "pt ", ";", ":", "contrats")), ligne
        assert not ligne.rstrip().endswith(("−", "+")), ligne


def test_les_ecarts_s_ecrivent_proprement():
    def e(genre, v, unite=""):
        return AM._fr(AM._ecart({"genre": genre, "unite": unite, "var": {"h": v}}, "h")).replace(AM.INSECABLE, " ")
    assert e("prix", -0.04) == "0,0 %"                           # pas de « moins zéro »
    assert e("prix", 3412.8) == "+3 413 %" and e("prix", -4.66) == "−4,7 %"
    assert e("taux", 0.25, "%") == "+0,25 pt" and e("taux", -3, "/100") == "−3 pt"
    assert e("solde", -1478, "contrats") == "−1 478"
    assert AM._ecart({"genre": "prix", "var": {}}, "h") is None


def test_les_six_banques_centrales_s_additionnent_au_dernier_mois_commun(agent):
    AM.passage(maintenant=T0)
    c = _compteurs()
    total = c["bilans_total"]
    assert total["date"] == _mois(13)[-1]                    # la Chine a un mois de retard : on s'arrete a son dernier mois
    assert total["valeur"] == pytest.approx(6 * (1000 + 10 * 12))
    assert c["bilan_US"]["date"] == _mois(14)[-1] and c["bilan_US"]["valeur"] == 1130    # serie en dollars, pas la part de la production
    assert c["dollars_dehors"]["valeur"] == pytest.approx(15500.0)                       # millions -> milliards
    assert c["euros_dehors"]["valeur"] == pytest.approx(5500.0) and c["euros_dehors"]["unite"] == "Md€"
    assert c["banques_monde"]["valeur"] == pytest.approx(50500.0)
    assert c["credit_etats"]["valeur"] == pytest.approx(1000 * 1.01 ** 5)
    assert c["credit_CN"]["valeur"] == pytest.approx(3000 * 1.01 ** 5)
    assert c["monnaie_monde"]["valeur"] == pytest.approx(0.66 * 1.1e14 / 1e9)
    assert c["production_monde"]["valeur"] == pytest.approx(1.1e14 / 1e9)


def test_les_nouveaux_compteurs_sont_bien_lus(agent):
    AM.passage(maintenant=T0)
    c = _compteurs()
    assert c["derives_engages"]["valeur"] == pytest.approx(800_000 * 1.3) and c["derives_engages"]["date"] == "2025-S2"
    assert c["derives_valeur"]["var"] == {"6 mois": pytest.approx(100 * (1.3 / 1.2 - 1), abs=1e-3),
                                          "1 an": pytest.approx(100 * (1.3 / 1.1 - 1), abs=1e-3)}
    assert c["pension"]["valeur"] == pytest.approx(5 + 0.01 * 299)                   # les prises en pension « Repo » sont ecartees
    assert c["taux_jour"]["valeur"] == 4.2 and c["volume_jour"]["valeur"] == 3269
    assert c["compte_tresor"]["valeur"] == pytest.approx(900 + 0.1 * 299)
    assert c["fonds_monetaires"]["valeur"] == pytest.approx(8130) and c["fonds_monetaires"]["date"] == _mois(14)[-1]
    assert c["speculateurs_bitcoin"]["valeur"] == -2000 and c["speculateurs_bitcoin"]["var"]["1 sem."] == 10
    assert c["gerants_actions"]["valeur"] == 5000 and c["speculateurs_or"]["valeur"] == 5000
    assert c["peur_cryptos"]["note"] == "peur extrême" and c["peur_cryptos"]["valeur"] in (20, 21, 22)
    assert c["largeur"]["valeur"] == pytest.approx(100 / 3) and c["largeur"]["note"] == "30 sur 90 ; sur 7 jours : 45 sur 90"
    assert c["tresoreries"]["valeur"] == 1_000_000 and "4,8" in AM._fr(c["tresoreries"]["note"])
    assert c["contrats_kraken"]["valeur"] == pytest.approx(0.05)                     # ni les contrats a echeance, ni les suspendus
    assert c["stable_USDT"]["valeur"] == 150 and c["stable_USDT"]["var"]["1 mois"] == pytest.approx(100 * (1 / 0.95 - 1), abs=1e-3)
    assert c["echanges_7j"]["var"]["1 sem."] == -20.0 and c["echanges_30j"]["var"]["1 mois"] == 25.0
    assert c["reseau_bitcoin"]["valeur"] == pytest.approx(10.0) and c["reseau_bitcoin"]["date"] == AM._periode_du(T0 - 9 * JOUR)
    assert c["part_ether"]["valeur"] == 11.5 and c["ether_bitcoin"]["unite"] == "BTC"
    assert c["cmc_volume"]["valeur"] == 90 and c["cmc_volume_stables"]["valeur"] == 70     # lus par la porte sans cle
    assert c["cmc_volume_derives"]["valeur"] == 500 and c["cmc_volume"]["date"] == "2026-12-17"
    assert [u for u in agent.demandes if "coinmarketcap" in u] == [AM.URLS["coinmarketcap_libre"]]
    assert "Ethereum 50 %, Tron 30 %, Solana 10 %, Base 6 %" in _plat(c["stables_chaines"]["nom"])
    assert "Ethereum 60 %" in _plat(c["chaines"]["nom"])
    t = c["taux_monde"]                                      # la serie arretee en 1998 n'est pas comptee
    assert t["nom"].startswith("Sur 8 banques centrales, en trois mois : 5 ont baissé leur taux, 2 l'ont monté, 1 ")
    assert t["valeur"] == 3 and t["genre"] == "fait"
    assert c["vix"]["verdict"] == "vix" and c["credit_risque"]["reservoir"] == "credit"
    texte = _plat(AM.rapport(maintenant=T0))
    assert "Fonds spéculatifs sur le bitcoin : vendeurs nets de 2 000 contrats" in texte
    assert "Gérants de fonds sur l'euro : acheteurs nets de 5 000 contrats" in texte
    assert "Humeur des cryptos" in texte and "Secteurs américains sur un mois" in texte and "Largeur des cryptos" in texte


def test_vingt_cours_au_plus_par_demande(agent):
    AM.passage(maintenant=T0)
    lots = [u for u in agent.demandes if "/spark?" in u]
    assert len(lots) == len(AM.GROUPES_YAHOO) == 6 and not any("/chart/" in u for u in agent.demandes)
    assert all(len(g) <= AM.LOT_YAHOO == 20 for g in AM.GROUPES_YAHOO.values())
    assert sum(len(g) for g in AM.GROUPES_YAHOO.values()) == 50
    assert "%5EGSPC" in lots[0] and "^" not in lots[0] and any("CL%3DF" in u for u in lots)
    cles = [l[0] for g in AM.GROUPES_YAHOO.values() for l in g]
    assert len(cles) == len(set(cles)) and all(k in _compteurs() for k in cles)


# ------------------------------------------------------------------ pannes
def test_une_source_en_panne_ne_gene_pas_les_autres(agent):
    agent.pannes = {"finance.yahoo.com", "worldbank.org"}
    bilan = AM.passage(maintenant=T0)
    assert bilan["pannes"] == 11 and bilan["lues"] == 33      # 6 groupes de cours + 5 lectures Banque mondiale
    texte = _plat(AM.rapport(maintenant=T0))
    assert "SOURCES EN PANNE OU PAS ENCORE LUES" in texte and "donnée introuvable" in texte
    assert "LES CRYPTOS" in texte and "LES DETTES" in texte and "Sources à jour : 33 sur 44" in texte
    assert "Actions du monde" in texte.split("SOURCES EN PANNE")[1]


def test_si_le_lot_de_cours_tombe_les_lignes_du_verdict_sont_relues_une_a_une(agent):
    agent.pannes = {"/spark?"}
    bilan = AM.passage(maintenant=T0)
    assert bilan["pannes"] == 2                                # secteurs et grandes monnaies n'ont aucune ligne du verdict
    c = _compteurs()
    for cle in ("actions_monde", "obligations_monde", "credit_risque", "petrole", "vix"):
        assert cle in c, cle
    assert "actions_usa" not in c and "secteur_techno" not in c
    seuls = [urllib.parse.unquote(u.split("/chart/")[1].split("?")[0]) for u in agent.demandes if "/chart/" in u]
    assert seuls == ["ACWI", "BNDW", "HYG", "CL=F", "^VIX"]
    assert "Monte ou grossit" in AM.rapport(maintenant=T0) or "Stable" in AM.rapport(maintenant=T0)


def test_une_panne_garde_le_dernier_releve_avec_sa_date(agent):
    AM.passage(maintenant=T0)
    agent.pannes = {"api.kraken.com"}
    AM.passage(maintenant=T0 + 2 * 3600)
    e = AM._lire_json(AM._chemin("sources.json"), {})["bitcoin"]
    assert e["ok"] is False and e["lu"] == T0 and e["compteurs"] and "URLError" in e["erreur"]
    texte = _plat(AM.rapport(maintenant=T0 + 2 * 3600))
    assert "Bitcoin" in texte and "source en panne, dernier relevé gardé" in texte
    assert "dernier relevé du 17/12/2026" in texte
    assert AM._lire_json(AM._chemin("sources.json"), {})["contrats"]["ok"] is True        # l'autre maison Kraken repond


def test_une_reponse_illisible_est_une_panne_pas_un_plantage(agent, monkeypatch):
    monkeypatch.setattr(AM, "_transport", lambda url, delai=None, entetes=None: "<html>erreur 502</html>")
    bilan = AM.passage(maintenant=T0)
    assert bilan["lues"] == 0 and bilan["pannes"] == SANS_CLE
    assert "Pas encore assez de relevés" in AM.rapport(maintenant=T0)
    for vide in ("{}", "[]", "null", ""):
        monkeypatch.setattr(AM, "_transport", lambda url, delai=None, entetes=None, v=vide: v)
        assert AM.passage(maintenant=T0, tout=True)["lues"] == 0


# ------------------------------------------------------------------ politesse
def test_l_agent_ne_redemande_pas_ce_qu_il_vient_de_lire(agent):
    AM.passage(maintenant=T0)
    n = len(agent.demandes)
    assert n == DEMANDES
    assert AM.passage(maintenant=T0 + 600)["demandes"] == 0   # dix minutes plus tard : rien
    heure = AM.passage(maintenant=T0 + 3700)
    assert heure["demandes"] == 11                             # six lots de cours, or, bitcoin, ether (deux), total des cryptos
    assert all(any(h in u for h in ("yahoo", "api.kraken.com", "coingecko")) for u in agent.demandes[n:])
    assert AM.passage(maintenant=T0 + JOUR + 4000)["demandes"] > 11       # le lendemain : les sources du jour aussi
    assert AM.passage(maintenant=T0 + JOUR + 4100, tout=True)["demandes"] == DEMANDES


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
    assert pauses == [1] * (DEMANDES - 1)


def test_trop_de_demandes_une_seule_nouvelle_tentative_apres_attente(agent, monkeypatch):
    pauses = []
    monkeypatch.setattr(AM, "ATTENTE_S", 8)
    monkeypatch.setattr(AM.time, "sleep", pauses.append)
    agent.trop = {"coins/markets": 1, "public_treasury": 2}
    bilan = AM.passage(maintenant=T0)
    assert pauses == [8, 8]                                    # une attente par maison qui a dit « trop de demandes »
    assert bilan["pannes"] == 1 and bilan["demandes"] == DEMANDES + 2
    etat = AM._lire_json(AM._chemin("sources.json"), {})
    assert etat["largeur"]["ok"] is True                       # la seconde tentative a reussi
    assert etat["tresoreries"]["ok"] is False and "429" in etat["tresoreries"]["erreur"]      # deux refus : en panne, sans insister
    assert sum(1 for u in agent.demandes if "public_treasury" in u) == 2


def test_un_passage_trop_long_remet_la_suite_au_passage_suivant(agent, monkeypatch):
    horloge = iter(range(0, 100000, 40))                       # chaque regard a l'horloge avance de 40 secondes
    monkeypatch.setattr(AM.time, "monotonic", lambda: next(horloge))
    dits = []
    bilan = AM.passage(dire=dits.append, maintenant=T0)
    assert AM.BUDGET_S == 300 and bilan["lues"] == 7 and bilan["remises"] == SANS_CLE - 7 and bilan["pannes"] == 0
    assert "37 remises au prochain passage" in dits[0]
    etat = AM._lire_json(AM._chemin("sources.json"), {})
    assert len(etat) == 7 and "stables" not in etat            # une source remise n'est pas notee comme essayee
    assert "pas encore lue" in AM.rapport(maintenant=T0)
    monkeypatch.setattr(AM.time, "monotonic", lambda: 0.0)
    suite = AM.passage(maintenant=T0 + 60)
    assert suite["lues"] == SANS_CLE - 7 and suite["a_jour"] == SANS_CLE and suite["remises"] == 0


# ------------------------------------------------------------------ adresses, maisons, liens
def test_seules_les_maisons_permises_et_jamais_binance():
    texte = open(os.path.join(RACINE, "argent_monde.py"), encoding="utf-8").read()
    assert "binance" not in texte.lower()
    adresses = [u % "2026-01-01" if "%s" in u else u for u in AM.URLS.values()]
    adresses += [AM.YAHOO % "ACWI", AM.YAHOO_LOT % "ACWI,BNDW", AM.KRAKEN % "XBTUSD", AM.BANQUE_MONDIALE % "X", AM.BRI,
                 AM.FRED % ("WALCL", 2), AM.CFTC % ("gpe5-46if", "a,b", "%27133741%27", 60), AM.COINGECKO + "ping"]
    assert all(AM.hote_permis(u) for u in adresses)
    assert len(AM.HOTES) == 18 and set(AM.HOTE_CLE.values()) <= set(AM.HOTES) and set(AM.HOTE_CLE) == set(AM.CLES)
    for refuse in ("http://stats.bis.org/x", "https://api.binance.com/api", "https://stats.bis.org.exemple.fr/x",
                   "ftp://api.kraken.com/x", "https://exemple.fr/?u=https://api.kraken.com",
                   "https://fred.stlouisfed.org.exemple.fr/x", "https://api.stlouisfed.org@exemple.fr/x"):
        assert not AM.hote_permis(refuse)
        with pytest.raises(PermissionError):
            AM._transport(refuse)
    with pytest.raises(urllib.error.URLError):
        AM._Renvois().redirect_request(None, None, 302, "", {}, "https://ailleurs.exemple/")


def test_bibliotheque_standard_aucun_module_du_bot_aucun_ordre():
    chemin = os.path.join(RACINE, "argent_monde.py")
    texte = open(chemin, encoding="utf-8").read()
    arbre = ast.parse(texte)
    imports = set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            imports |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            imports.add((n.module or "").split(".")[0])
    assert imports <= {"calendar", "csv", "getpass", "io", "json", "math", "os", "re", "sys", "textwrap", "time",
                       "urllib"}, imports
    # « api_key » est permis depuis que l'agent sait lire avec une cle ; tout le reste demeure interdit
    for mot in ("apikey", "secret", "password", "authorization", "bearer", "token", "openai", "ollama", "groq",
                "paper_trading", "kraken_paper", "revolut", "entonnoir", "ouvrir_position", "acheter(", "addorder", "private",
                "dotenv", "load_env"):
        assert mot not in texte.lower(), mot
    assert '".env"' not in texte and "'.env'" not in texte      # il ne lit jamais le fichier de reglages du bot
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
        with pytest.raises(PermissionError):
            AM._ecrire(str(ailleurs), "x", prive=True)
    assert not os.path.exists(tmp_path / "paper_trading.json")


# ------------------------------------------------------------------ les cles
def test_sans_cle_les_maisons_a_cle_ne_sont_jamais_appelees(agent):
    AM.passage(maintenant=T0, tout=True)
    assert not any("stlouisfed" in u for u in agent.demandes)
    assert all("/public-api/" in u for u in agent.demandes if "coinmarketcap" in u)
    assert all(e == {} for e in agent.entetes)                 # aucune en-tete de cle nulle part
    assert AM.cle_de("fred") == "" and AM.origine_cle("fred") == ""
    with pytest.raises(AM.CleAbsente):
        AM._avec_cle(AM.FRED % ("WALCL", 2), "fred")


def test_la_cle_fred_allume_la_source_et_ne_s_ecrit_nulle_part(agent, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("ARGENT_CLE_FRED", CLE_FRED)
    dits = []
    bilan = AM.passage(dire=dits.append, maintenant=T0)
    assert bilan["sources"] == 45 and bilan["eteintes"] == 0 and bilan["a_jour"] == 45 and bilan["pannes"] == 0
    assert bilan["demandes"] == DEMANDES + len(AM.SERIES_FRED) + 3 and AM.origine_cle("fred") == "variable d'environnement"
    saint_louis = [u for u in agent.demandes if "stlouisfed" in u]
    assert len(saint_louis) == 15 and all("api_key=" + CLE_FRED in u for u in saint_louis)
    assert not any(CLE_FRED in u for u in agent.demandes if "stlouisfed" not in u)
    c = _compteurs()
    assert c["fed_bilan"]["valeur"] == 6700 and c["liquidite_nette"]["valeur"] == pytest.approx(6700 - 800 - 10)
    assert c["liquidite_nette"]["verdict"] == "liquidite_nette" and c["liquidite_nette"]["var"]["1 mois"] == 0
    assert c["menages_fortune"]["date"] == "2026-Q3" and c["menages_fortune"]["rythme"] == "trimestre"
    assert c["menages_credit"]["date"] == _mois(14)[-1] and c["menages_credit"]["valeur"] == pytest.approx(0.113)
    assert c["banques_credit"]["valeur"] == 159 and c["ecart_risque"]["valeur"] == 499
    texte = AM.rapport(maintenant=T0)
    for titre in ("LES BANQUES AMÉRICAINES", "LES MÉNAGES AMÉRICAINS", "Liquidité nette des États-Unis",
                  "Tension financière aux États-Unis", "Crédit risqué"):
        assert titre in texte, titre
    assert all(len(l) <= AM.LARGEUR for l in texte.splitlines())
    assert "13 séries sur 13" in AM._lire_json(AM._chemin("sources.json"), {})["fred"]["detail"]
    AM.main(["x", "etat"])
    AM.main(["x", "cles"])
    sortie = capsys.readouterr().out
    assert "13 séries sur 13" in sortie and "posée (variable d'environnement)" in sortie
    for nom in _fichiers(str(tmp_path)):                        # la cle n'est dans aucun fichier, ni a l'ecran
        assert CLE_FRED not in open(os.path.join(str(tmp_path), nom), encoding="utf-8").read(), nom
    assert CLE_FRED not in sortie and CLE_FRED not in " ".join(dits)
    assert "cles.json" not in " ".join(_fichiers(str(tmp_path)))


def test_une_serie_fred_en_echec_ne_fait_pas_tomber_les_autres(agent, monkeypatch):
    monkeypatch.setenv("ARGENT_CLE_FRED", CLE_FRED)
    agent.pannes = {"series_id=NFCI", "series_id=WTREGEN"}
    AM.passage(maintenant=T0)
    e = AM._lire_json(AM._chemin("sources.json"), {})["fred"]
    assert e["ok"] is True and e["detail"] == "11 séries sur 13"
    c = _compteurs()
    assert "tension_chicago" not in c and "liquidite_nette" not in c and "fed_bilan" in c and "tension_saint_louis" in c


def test_un_refus_de_la_maison_dit_de_verifier_la_cle_sans_la_montrer(agent, monkeypatch):
    monkeypatch.setenv("ARGENT_CLE_FRED", CLE_FRED)
    agent.refus = 400
    bilan = AM.passage(maintenant=T0)
    e = AM._lire_json(AM._chemin("sources.json"), {})["fred"]
    assert bilan["pannes"] == 1 and e["ok"] is False and "clé à vérifier" in e["erreur"] and "400" in e["erreur"]
    assert CLE_FRED not in json.dumps(AM._lire_json(AM._chemin("sources.json"), {}))
    agent.refus, agent.pannes = None, {"stlouisfed"}            # une panne dont le message contient l'adresse entiere
    AM.passage(maintenant=T0, tout=True)
    for nom in ("sources.json", "rapport.txt"):
        texte = open(AM._chemin(nom), encoding="utf-8").read()
        assert CLE_FRED not in texte and "panne simulée" in texte, nom
    assert len(AM._lire_json(AM._chemin("sources.json"), {})["fred"]["erreur"]) <= 120       # masquee, puis raccourcie
    agent.pannes, agent.bavard = set(), True
    AM.passage(maintenant=T0, tout=True)
    for nom in ("sources.json", "rapport.txt"):
        texte = open(AM._chemin(nom), encoding="utf-8").read()
        assert CLE_FRED not in texte and "la maison répète la clé ***" in _plat(texte), nom
    assert AM.essayer_cle("fred")[0] is False and CLE_FRED not in AM.essayer_cle("fred")[1]


def test_une_cle_coinmarketcap_refusee_laisse_la_porte_sans_cle_faire_le_travail(agent, monkeypatch):
    monkeypatch.setenv("ARGENT_CLE_COINMARKETCAP", CLE_CMC)
    agent.refus = 401
    bilan = AM.passage(maintenant=T0)
    assert bilan["pannes"] == 0 and _compteurs()["cmc_volume"]["valeur"] == 90
    assert [u for u in agent.demandes if "coinmarketcap" in u] == [AM.URLS["coinmarketcap"], AM.URLS["coinmarketcap_libre"]]
    for nom in ("sources.json", "rapport.txt", "passage.json", "journal.json"):
        assert CLE_CMC not in open(AM._chemin(nom), encoding="utf-8").read(), nom
    bon, raison = AM.essayer_cle("coinmarketcap")               # l'essai, lui, dit bien que la cle est refusee
    assert bon is False and "clé à vérifier" in raison and CLE_CMC not in raison


def test_une_cle_ne_part_que_vers_sa_maison(agent, monkeypatch):
    monkeypatch.setenv("ARGENT_CLE_FRED", CLE_FRED)
    monkeypatch.setenv("ARGENT_CLE_COINGECKO", CLE_CG)
    monkeypatch.setenv("ARGENT_CLE_COINMARKETCAP", CLE_CMC)
    for nom, ailleurs in (("fred", AM.KRAKEN % "XBTUSD"), ("coingecko", AM.URLS["coinmarketcap"]),
                          ("coinmarketcap", AM.COINGECKO + "ping"), ("fred", "https://api.stlouisfed.org.exemple.fr/x")):
        with pytest.raises(PermissionError):
            AM._avec_cle(ailleurs, nom)
    bilan = AM.passage(maintenant=T0)
    assert bilan["sources"] == 45 and bilan["eteintes"] == 0 and bilan["pannes"] == 0
    for url, entetes in zip(agent.demandes, agent.entetes):
        hote = urllib.parse.urlsplit(url).hostname
        attendu = {"api.coingecko.com": {"x-cg-demo-api-key": CLE_CG},
                   "pro-api.coinmarketcap.com": {"X-CMC_PRO_API_KEY": CLE_CMC, "Accept": "application/json"}}.get(hote, {})
        assert entetes == attendu, url
        assert (CLE_FRED in url) == (hote == "api.stlouisfed.org") and CLE_CG not in url and CLE_CMC not in url
    assert sum(1 for u in agent.demandes if "coingecko" in u) == 3
    c = _compteurs()
    assert c["cmc_volume"]["valeur"] == 90 and c["cmc_volume_stables"]["valeur"] == 70      # deux emplacements possibles
    assert [u for u in agent.demandes if "coinmarketcap" in u] == [AM.URLS["coinmarketcap"]]   # avec cle : la porte officielle
    assert c["cmc_hors_bitcoin"]["valeur"] == 800 and c["cmc_volume_defi"]["valeur"] == 6
    texte = AM.rapport(maintenant=T0)
    assert "SOURCES ÉTEINTES" not in texte and "Échanges de cryptos en 24 heures" in _plat(texte)
    for valeur in (CLE_FRED, CLE_CG, CLE_CMC):
        assert valeur not in texte and valeur not in open(AM._chemin("sources.json"), encoding="utf-8").read()
    # un renvoi ne fait jamais sortir une cle de sa maison ; a l'interieur de la maison, il est suivi
    depart = urllib.request.Request(AM.FRED % ("WALCL", 2) + "&api_key=" + CLE_FRED)
    with pytest.raises(urllib.error.URLError):
        AM._Renvois().redirect_request(depart, None, 302, "", {}, "https://api.kraken.com/0/public/Time")
    assert AM._Renvois().redirect_request(depart, None, 302, "", {}, "https://api.stlouisfed.org/fred/autre") is not None
    sans_cle = urllib.request.Request("https://stats.bis.org/x")
    assert AM._Renvois().redirect_request(sans_cle, None, 302, "", {}, "https://data-api.ecb.europa.eu/y") is not None


def test_masquer_retire_toute_cle(agent, monkeypatch):
    monkeypatch.setenv("ARGENT_CLE_COINMARKETCAP", "cle+avec/signes=")
    assert AM._masquer("refus pour cle+avec/signes= ici") == "refus pour *** ici"
    assert AM._masquer("https://x/?a=1&k=cle%2Bavec%2Fsignes%3D") == "https://x/?a=1&k=***"
    assert AM._masquer("https://api.stlouisfed.org/fred?series_id=X&api_key=inconnue123&file_type=json") == \
        "https://api.stlouisfed.org/fred?series_id=X&api_key=***&file_type=json"
    with pytest.raises(PermissionError) as refus:
        VRAI_TRANSPORT("https://exemple.fr/?api_key=inconnue123")
    assert "inconnue123" not in str(refus.value)


def test_poser_une_cle_fichier_prive_saisie_cachee(agent, tmp_path, capsys):
    reponses = []

    def saisir(texte):
        assert "rien ne s'affiche" in texte
        return reponses.pop(0)
    assert AM.main(["x", "cle"]) == 1 and AM.cmd_cle(["x", "cle", "inconnue"]) == 1
    reponses[:] = ["", "trop court", "avec un espace dedans", "ABCDEFGHIJKLMNOP0123456789ABCDEF", CLE_FRED[:-1]]
    for _ in range(5):                                           # rien, trop court, espace, majuscules, 31 caracteres
        assert AM.cmd_cle(["x", "cle", "fred"], saisir=saisir) == 1
    assert not os.path.exists(AM._chemin("cles.json")) and AM.cle_de("fred") == ""
    reponses[:] = ["  " + CLE_FRED + "\n"]
    assert AM.cmd_cle(["x", "cle", "FRED"], saisir=saisir) == 0  # la cle est rangee, puis essayee une fois
    assert AM.cle_de("fred") == CLE_FRED and AM.origine_cle("fred") == "fichier de l'agent"
    assert stat.S_IMODE(os.stat(AM._chemin("cles.json")).st_mode) == 0o600
    assert sum(1 for u in agent.demandes if "stlouisfed" in u) == 1
    assert len(AM._allumees()) == 45
    AM.cmd_cles()
    sortie = capsys.readouterr().out
    assert "Essai : la clé répond." in sortie and "posée (fichier de l'agent)" in sortie and CLE_FRED not in sortie
    assert "https://fred.stlouisfed.org/docs/api/api_key.html" in sortie
    AM.passage(maintenant=T0)                                    # un passage ne touche pas au fichier des cles
    assert json.load(open(AM._chemin("cles.json"))) == {"fred": CLE_FRED}
    assert stat.S_IMODE(os.stat(AM._chemin("cles.json")).st_mode) == 0o600
    for nom in ("sources.json", "rapport.txt", "passage.json", "journal.json"):
        assert CLE_FRED not in open(AM._chemin(nom), encoding="utf-8").read()
    agent.refus = 403                                            # une cle refusee : rangee quand meme, et c'est dit
    reponses[:] = [CLE_FRED]
    assert AM.cmd_cle(["x", "cle", "fred"], saisir=saisir) == 2
    sortie = capsys.readouterr().out
    assert "clé à vérifier" in _plat(sortie) and "cle fred --retirer" in _plat(sortie) and CLE_FRED not in sortie
    assert AM.cmd_cle(["x", "cle", "fred", "--retirer"]) == 0
    assert AM.cle_de("fred") == "" and json.load(open(AM._chemin("cles.json"))) == {} and len(AM._allumees()) == SANS_CLE
    with pytest.raises(ValueError):
        AM.poser_cle("inconnue", "x")


def test_la_variable_d_environnement_passe_avant_le_fichier(agent, monkeypatch):
    AM.poser_cle("coingecko", "cle-du-fichier")
    assert AM.cle_de("coingecko") == "cle-du-fichier"
    monkeypatch.setenv("ARGENT_CLE_COINGECKO", " " + CLE_CG + " ")
    assert AM.cle_de("coingecko") == CLE_CG and AM.origine_cle("coingecko") == "variable d'environnement"
    assert AM.essayer_cle("coingecko") == (True, "") and agent.entetes[-1] == {"x-cg-demo-api-key": CLE_CG}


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
    assert AM.variations([("2025-S2", 100), ("2026-S1", 110)], "semestre") == {"6 mois": 10.0, "1 an": None}
    assert AM.variations([("2026-12-07", -500), ("2026-12-14", -2000)], "jour", "solde")["1 sem."] == -1500


def test_dates_lues_et_ecrites_en_francais():
    assert AM._jour_de("2026-12-15") - AM._jour_de("2026-12-08") == 7
    assert AM._jour_de("2026-Q2") == AM._jour_de("2026-06")
    assert AM._date_fr("2026-10") == "oct. 2026" and AM._date_fr("2026-Q2") == "2e trim. 2026"
    assert AM._date_fr("2026-12-15") == "15/12/2026" and AM._date_fr("2025") == "2025"
    assert AM._jour_de("2026-S1") == AM._jour_de("2026-06") and AM._jour_de("2025-S2") == AM._jour_de("2025-12")
    assert AM._date_fr("2026-S1") == "1er sem. 2026" and AM._date_fr("2025-S2") == "2e sem. 2025"
    assert AM._jour_de("2026-12-14T00:00:00.000") == AM._jour_de("2026-12-14")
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


def test_un_solde_et_un_fait_s_ecrivent_en_toutes_lettres():
    c = AM.compteur("s", "acteurs", "Fonds sur X", [("2026-12-07", 300), ("2026-12-14", -1200)], "jour", "solde", 1e12,
                    "test", "contrats")
    assert _plat(AM._ligne(c)) == "- Fonds sur X : vendeurs nets de 1 200 contrats (14/12/2026) ; 1 sem. −1 500"
    assert AM.sens(c, "1 sem.") == "stable"                      # un solde ne dit jamais « entre » ou « sort » tout seul
    f = AM.fait("f", "cryptos", "Où sont les jetons : A 60 %, B 40 %", "2026-12-17", "test")
    assert AM._ligne(f) == "- Où sont les jetons : A 60 %, B 40 % (17/12/2026)" and f["var"] == {}
    with pytest.raises(ValueError):
        AM.compteur("v", "x", "Vide", [("hier", 1), ("2026-12-01", "rien")], "jour", "prix", 1, "test")
    assert "Tron" in AM._parts([("Ethereum", 6.0), ("Tron", 4.0)]) and AM._parts([("A", 1)] * 6).count("%") == 4
    with pytest.raises(ValueError):
        AM._parts([("A", 0.0)])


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
    assert set(journal) == {"cryptos_total", "part_bitcoin", "part_ether", "largeur", "tresoreries", "contrats_kraken",
                            "cmc_volume", "cmc_volume_stables", "cmc_volume_derives", "cmc_volume_defi", "cmc_hors_bitcoin"}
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
    assert AM.resume() == [] and AM.main(["x", "rapport"]) == 1 and AM.main(["x"]) == 1 and AM.main(["x", "resume"]) == 1
    assert "pas encore de relevé" in AM.ligne_etat()
    AM.passage(maintenant=T0)

    def interdit(url, delai=None, entetes=None):
        raise AssertionError("aucune demande permise ici")
    monkeypatch.setattr(AM, "_transport", interdit)
    capsys.readouterr()
    assert AM.main(["x", "rapport"]) == 0 and AM.main(["x", "etat"]) == 0 and AM.main(["x", "cles"]) == 0
    sortie = capsys.readouterr().out
    assert "L'ARGENT DU MONDE" in sortie and "44 sources à jour sur 44" in sortie and "une fois par semaine" in sortie
    assert "ÉTEINTE, clé absente (python3 argent_monde.py cle fred)" in _plat(sortie) and "toutes les 6 h" in sortie
    assert "- fred : absente" in sortie and "La poser : python3 argent_monde.py cle coingecko" in sortie
    r = AM.resume()
    assert 3 <= len(r) <= 8 and "python3 argent_monde.py rapport" in r[-1] and "44 sources à jour sur 44" in r[-1]
    assert "44 sources à jour sur 44" in AM.ligne_etat()
    assert AM.main(["x"]) == 0                                   # sans rien preciser : l'essentiel du dernier releve
    court = capsys.readouterr().out
    assert "OÙ VA L'ARGENT" in court and "LES SIGNAUX" in court and "LES CRYPTOS" not in court
    assert "Le détail : python3 argent_monde.py rapport" in court and len(court.splitlines()) < 40
    assert all(len(l) <= AM.LARGEUR for l in court.splitlines())
    assert AM.main(["x", "rapport", "cryptos"]) == 0             # une seule partie du compte rendu
    partie = capsys.readouterr().out
    assert partie.startswith("LES CRYPTOS") and "Bitcoin" in partie and "LES DETTES" not in partie
    assert AM.main(["x", "rapport", "licornes"]) == 1 and "Aucune partie" in capsys.readouterr().out
    assert AM.main(["x", "inconnu"]) == 1 and "cle <nom>" in capsys.readouterr().out


def test_passage_en_ligne_de_commande_affiche_l_essentiel(agent, capsys):
    assert AM.main(["x", "passage"]) == 0
    sortie = capsys.readouterr().out
    assert sortie.startswith("Agent n° 1071") and "OÙ VA L'ARGENT" in sortie and "LES ORDRES DE GRANDEUR" not in sortie
    assert len(agent.demandes) == DEMANDES
    assert AM.main(["x", "passage", "--tout"]) == 0 and len(agent.demandes) == 2 * DEMANDES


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
    assert bilan["a_jour"] == SANS_CLE and AM.DOSSIER == os.path.join(etat, "argent_monde")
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
