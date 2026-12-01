# -*- coding: utf-8 -*-
"""Tests de source_kraken.py : les donnees publiques de Kraken a la place de Binance (01/12/2026). Aucun appel reseau."""
import os
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

import source_kraken as sk  # noqa: E402

PAIRES = {
    "XXBTZUSD": {"altname": "XBTUSD", "wsname": "XBT/USD", "quote": "ZUSD", "aclass_base": "currency"},
    "XXBTZEUR": {"altname": "XBTEUR", "wsname": "XBT/EUR", "quote": "ZEUR", "aclass_base": "currency"},
    "XETHZUSD": {"altname": "ETHUSD", "wsname": "ETH/USD", "quote": "ZUSD", "aclass_base": "currency"},
    "XDGUSD": {"altname": "XDGUSD", "wsname": "XDG/USD", "quote": "ZUSD", "aclass_base": "currency"},
    "RENDERUSD": {"altname": "RENDERUSD", "wsname": "RENDER/USD", "quote": "ZUSD", "aclass_base": "currency"},
    "AAPLxUSD": {"altname": "AAPLxUSD", "wsname": "AAPLx/USD", "quote": "ZUSD", "aclass_base": "tokenized_asset"},
}


def bougies(n, pas_s=3600, debut=1_700_000_000, prix=100.0):
    out = []
    for i in range(n):
        o = prix + i
        out.append([debut + i * pas_s, str(o), str(o + 2), str(o - 1), str(o + 1), str(o + 0.5), "10.0", 7])
    return out


class Faux:
    """Faux Kraken : compte les appels, avance une horloge, peut tomber en panne ou dire « trop de demandes »."""

    def __init__(self):
        self.t = 1_800_000_000.0
        self.appels = []
        self.siestes = []
        self.trop = False
        self.panne = False
        self.ohlc = {"XBTUSD": bougies(30), "ETHUSD": bougies(30, prix=10.0), "XDGUSD": bougies(5, prix=1.0),
                     "RENDERUSD": bougies(30, prix=2.0)}
        self.tickers = {"XXBTZUSD": "60000.0", "XETHZUSD": "2000.0", "XDGUSD": "0.06", "RENDERUSD": "1.3"}
        self.contrat = {"result": "success", "ticker": {"symbol": "PF_XBTUSD", "markPrice": 60000.0, "fundingRate": 1.5}}

    def horloge(self):
        return self.t

    def dormir(self, s):
        self.siestes.append(round(s, 3))
        self.t += s

    def transport(self, url, delai=10):
        self.appels.append(url)
        if self.panne:
            raise OSError("reseau coupe")
        if self.trop:
            return {"error": ["EGeneral:Too many requests"]}
        if "/AssetPairs" in url:
            return {"error": [], "result": PAIRES}
        if "/OHLC" in url:
            paire = url.split("pair=")[1].split("&")[0]
            if paire not in self.ohlc:
                return {"error": ["EQuery:Unknown asset pair"]}
            return {"error": [], "result": {paire: self.ohlc[paire], "last": 1}}
        if "/Ticker" in url:
            alts = url.split("pair=")[1].split(",")
            noms = {v["altname"]: k for k, v in PAIRES.items()}
            return {"error": [], "result": {noms[a]: {"c": [self.tickers[noms[a]], "1"]} for a in alts}}
        if "futures.kraken.com" in url:
            return self.contrat
        raise AssertionError("appel inattendu : " + url)

    def nombre(self, motif):
        return sum(1 for u in self.appels if motif in u)


@pytest.fixture
def fk(monkeypatch):
    f = Faux()
    sk.reinitialiser()
    monkeypatch.setattr(sk, "_transport", f.transport)
    monkeypatch.setattr(sk, "_dormir", f.dormir)
    monkeypatch.setattr(sk, "_horloge", f.horloge)
    yield f
    sk.reinitialiser()


def test_table_des_paires(fk):
    assert sk.paire("BTCUSDT") == {"nom": "XXBTZUSD", "alt": "XBTUSD"}       # XBT chez Kraken
    assert sk.paire("DOGEUSDT")["alt"] == "XDGUSD"                           # XDG chez Kraken
    assert sk.paire("RNDRUSDT")["alt"] == "RENDERUSD"                        # ancien nom garde par le bot
    assert sk.paire("INCONNUUSDT") is None
    for pas_crypto in ("AAPL", "EURUSD=X", "^GSPC", "GC=F", "", None, "USDT"):
        assert sk.paire(pas_crypto) is None
    assert sk.paire("AAPLXUSDT") is None                                     # action en jeton : pas une crypto
    assert fk.nombre("/AssetPairs") == 1                                     # la table est gardee en memoire


def test_bougies_au_format_binance(fk):
    k = sk.klines("BTCUSDT", "1h", 10)
    assert len(k) == 10
    assert k[-1][0] == (1_700_000_000 + 29 * 3600) * 1000                    # millisecondes, la plus recente en dernier
    assert [float(x) for x in k[-1][1:6]] == [129.0, 131.0, 128.0, 130.0, 10.0]   # ouverture, haut, bas, cloture, volume
    assert k[-1][6] == k[-1][0] + 3600 * 1000 - 1
    assert k[-1][7] == pytest.approx(129.5 * 10.0)                           # volume en dollars = prix moyen x volume
    assert "interval=60" in fk.appels[-1] and "pair=XBTUSD" in fk.appels[-1]
    assert len(sk.klines("BTCUSDT", "1h", 1000)) == 30                       # jamais plus que ce que Kraken rend
    debut = (1_700_000_000 + 25 * 3600) * 1000
    assert [x[0] for x in sk.klines("BTCUSDT", "1h", 720, debut_ms=debut)][0] == debut
    assert fk.nombre("/OHLC") == 1                                           # tout le reste est sorti de la memoire
    k[0][1] = "truque"
    assert sk.klines("BTCUSDT", "1h", 10)[0][1] != "truque"                  # la memoire n'est pas modifiable du dehors


def test_bougies_indisponibles(fk):
    assert sk.klines("BTCUSDT", "2h") == []                                  # intervalle que Kraken n'a pas
    assert sk.klines("INCONNUUSDT", "1h") == []
    assert sk.klines("AAPL", "1d") == []
    assert fk.nombre("/OHLC") == 0                                           # aucun appel inutile
    del fk.ohlc["ETHUSD"]
    assert sk.klines("ETHUSDT", "1h") == []
    assert sk.klines("ETHUSDT", "1h") == []
    assert fk.nombre("/OHLC") == 1                                           # un vide n'est pas redemande tout de suite
    fk.t += sk.TTL_VIDE_S + 1
    fk.ohlc["ETHUSD"] = bougies(30)
    assert len(sk.klines("ETHUSDT", "1h")) == 30


def test_memoire_des_bougies_expire(fk):
    sk.klines("BTCUSDT", "1d", 5)
    fk.t += 299
    sk.klines("BTCUSDT", "1d", 5)
    assert fk.nombre("/OHLC") == 1
    fk.t += 2
    sk.klines("BTCUSDT", "1d", 5)
    assert fk.nombre("/OHLC") == 2


def test_espace_entre_deux_appels(fk):
    sk.klines("BTCUSDT", "1h")           # AssetPairs puis OHLC, coup sur coup
    sk.klines("ETHUSDT", "1h")
    assert fk.siestes == [sk.ESPACEMENT_S, sk.ESPACEMENT_S]
    fk.t += 5
    sk.klines("DOGEUSDT", "1h")
    assert len(fk.siestes) == 2          # assez de temps a passe : pas d'attente


def test_recul_si_trop_de_demandes(fk):
    assert len(sk.klines("BTCUSDT", "1h")) == 30
    fk.trop = True
    assert sk.klines("ETHUSDT", "1h") == []
    n = len(fk.appels)
    for sym in ("DOGEUSDT", "RNDRUSDT", "BTCUSDT"):
        sk.klines(sym, "15m")
        sk.prix(sym)
    assert sk.financement("BTCUSDT") is None
    assert len(fk.appels) == n           # une minute de silence : plus aucun appel
    fk.trop = False
    fk.t += sk.RECUL_S + 1
    assert len(sk.klines("ETHUSDT", "1h")) == 30


def test_recul_apres_pannes_repetees(fk):
    sk.paire("BTCUSDT")
    fk.panne = True
    for sym in ("BTCUSDT", "ETHUSDT", "DOGEUSDT"):
        assert sk.klines(sym, "1h") == []
    n = len(fk.appels)
    assert n == 1 + sk.PANNES_AVANT_RECUL
    assert sk.klines("RNDRUSDT", "1h") == [] and sk.prix("BTCUSDT") is None
    assert len(fk.appels) == n           # on arrete d'insister
    fk.panne = False
    fk.t += sk.RECUL_S + 1
    assert sk.prix("BTCUSDT") == 60000.0


def test_table_des_paires_en_panne_puis_revenue(fk):
    fk.panne = True
    assert sk.paire("BTCUSDT") is None
    assert sk.paire("BTCUSDT") is None
    assert fk.nombre("/AssetPairs") == 1                                     # pas redemandee a chaque fois
    fk.panne = False
    fk.t += sk.TTL_PAIRES_ECHEC_S + 1
    assert sk.paire("BTCUSDT")["alt"] == "XBTUSD"
    fk.panne = True
    fk.t += sk.TTL_PAIRES_S + 1
    assert sk.paire("BTCUSDT")["alt"] == "XBTUSD"                            # l'ancienne table reste valable


def test_prix_par_lot(fk):
    p = sk.prix_lot(["BTCUSDT", "ethusdt", "DOGEUSDT", "RNDRUSDT", "INCONNUUSDT", "AAPL"])
    assert p == {"BTCUSDT": 60000.0, "ETHUSDT": 2000.0, "DOGEUSDT": 0.06, "RNDRUSDT": 1.3}
    assert fk.nombre("/Ticker") == 1                                         # un seul appel pour tout le lot
    assert sk.prix("BTCUSDT") == 60000.0 and fk.nombre("/Ticker") == 1       # memoire de quelques secondes
    fk.t += sk.TTL_PRIX_S + 1
    fk.tickers["XXBTZUSD"] = "61000.0"
    assert sk.prix("BTCUSDT") == 61000.0
    assert sk.prix("INCONNUUSDT") is None and sk.prix_lot([]) == {} and sk.prix_lot(None) == {}


def test_resume_24h(fk):
    d = sk.ticker_24h("BTCUSDT")
    fenetre = bougies(30)[-24:]
    assert d["lastPrice"] == float(fenetre[-1][4])
    assert d["priceChangePercent"] == pytest.approx((float(fenetre[-1][4]) / float(fenetre[0][1]) - 1) * 100, abs=1e-3)
    assert d["highPrice"] == max(float(x[2]) for x in fenetre) and d["lowPrice"] == min(float(x[3]) for x in fenetre)
    assert d["volume"] == pytest.approx(240.0)
    assert d["quoteVolume"] == pytest.approx(sum(float(x[5]) * 10.0 for x in fenetre))
    for cle in ("lastPrice", "priceChangePercent", "highPrice", "lowPrice", "quoteVolume"):
        float(d[cle])                                                        # les modules appelants font float(...)
    assert sk.ticker_24h("DOGEUSDT") is None                                 # moins de 24 heures de bougies
    assert sk.ticker_24h("INCONNUUSDT") is None


def test_financement_ramene_a_huit_heures(fk):
    f = sk.financement("BTCUSDT")
    assert "tickers/PF_XBTUSD" in fk.appels[-1]
    assert f["par_heure"] == pytest.approx(1.5 / 60000.0)
    assert f["lastFundingRate"] == pytest.approx(8 * 1.5 / 60000.0)
    sk.financement("BTCUSDT")
    assert fk.nombre("futures.kraken.com") == 1
    fk.contrat = {"result": "error", "error": "contrat inconnu"}
    assert sk.financement("ETHUSDT") is None and "tickers/PF_ETHUSD" in fk.appels[-1]
    assert sk.financement("AAPL") is None


# ---------- les modules du bot passent bien par Kraken ----------------------------------------------------------------

def test_indicateurs_lit_les_bougies_kraken(fk):
    import indicateurs
    b = indicateurs._historique_kraken("BTCUSDT", "1h", 5)
    assert len(b) == 5
    assert set(b[0]) == {"temps", "ouverture", "haut", "bas", "cloture", "volume"}
    assert b[-1]["cloture"] == 130.0 and b[-1]["temps"] == (1_700_000_000 + 29 * 3600) * 1000
    assert indicateurs._historique_kraken("INCONNUUSDT", "1h", 5) == []
    assert not hasattr(indicateurs, "_historique_binance")


def test_prix_par_lot_convertis_en_euros(fk, monkeypatch):
    import prix_revolut
    monkeypatch.setattr(prix_revolut, "_get_eur_usdt_rate", lambda: 0.5)
    assert prix_revolut.get_prix_kraken_batch(["BTCUSDT", "ETHUSDT", "INCONNUUSDT"]) == {"BTCUSDT": 30000.0,
                                                                                         "ETHUSDT": 1000.0}
    assert prix_revolut.get_prix_kraken_batch([]) == {}
    assert prix_revolut.get_prix_binance_batch is prix_revolut.get_prix_kraken_batch   # ancien nom : meme fonction


def test_taux_euro_dollar_par_kraken(fk, monkeypatch):
    import prix_revolut
    monkeypatch.setattr(prix_revolut, "_eur_usdt_rate", 0)
    monkeypatch.setattr(prix_revolut, "_eur_usdt_ts", 0)
    monkeypatch.setattr(prix_revolut, "get_prix_revolut", lambda s, *a, **k: 54000.0)
    assert prix_revolut._get_eur_usdt_rate() == pytest.approx(0.9)
    assert fk.nombre("/Ticker") == 1


def test_coupe_circuit_lit_le_btc_chez_kraken(fk, monkeypatch):
    import flash_crash

    def interdit(*a, **k):
        raise AssertionError("aucune autre source ne doit etre appelee quand Kraken repond")
    monkeypatch.setattr(flash_crash.urllib.request, "urlopen", interdit)
    assert flash_crash.get_prix_btc() == 60000.0


def test_coupe_circuit_garde_son_repli(fk, monkeypatch):
    import io
    import flash_crash
    fk.panne = True
    vus = []

    def coingecko(req, timeout=10):
        vus.append(req.full_url)
        return io.BytesIO(b'{"bitcoin": {"usd": 59000}}')
    monkeypatch.setattr(flash_crash.urllib.request, "urlopen", coingecko)
    assert flash_crash.get_prix_btc() == 59000.0
    assert len(vus) == 1 and "coingecko" in vus[0]


def test_financement_dans_super_intelligence(fk, monkeypatch):
    import super_intelligence as si
    for taux_horaire_dollars, sentiment, score in ((1.5, "equilibre", 0), (6.0, "trop de longs", -1),
                                                   (-6.0, "trop de shorts", 1)):
        sk.reinitialiser()
        monkeypatch.setattr(si, "_cache_funding", {"data": None, "ts": 0})
        fk.contrat = {"result": "success", "ticker": {"markPrice": 60000.0, "fundingRate": taux_horaire_dollars}}
        r = si.get_funding_rates("BTCUSDT")
        assert (r["sentiment"], r["score"]) == (sentiment, score)
        assert r["rate"] == pytest.approx(8 * taux_horaire_dollars / 60000.0)


def test_maitres_lisent_kraken(fk):
    import master_traders as mt
    for f in (mt.get_ohlc, mt.get_prix_histo):
        if hasattr(f, "_cache"):
            f._cache.clear()
    b = mt.get_ohlc("BTCUSDT", 30)
    assert len(b) == 30 and b[-1] == {"ts": (1_700_000_000 + 29 * 3600) * 1000, "open": 129.0, "high": 131.0,
                                      "low": 128.0, "close": 130.0}
    assert "interval=1440" in [u for u in fk.appels if "/OHLC" in u][-1]
    assert mt.get_prix_histo("BTCUSDT", 30)[-1] == 130.0
    for f in (mt.get_ohlc, mt.get_prix_histo):
        f._cache.clear()


def test_contexte_marche_du_consensus_social(fk, monkeypatch):
    import social_consensus as sc
    if sc.requests is None:
        pytest.skip("requests absent")
    monkeypatch.setattr(sc, "_load_cache", lambda: {})
    monkeypatch.setattr(sc, "_save_cache", lambda c: None, raising=False)

    class Rien:
        def raise_for_status(self):
            raise OSError("pas de reseau en test")
    monkeypatch.setattr(sc.requests, "get", lambda *a, **k: Rien())
    ctx = sc._fetch_market_context()
    assert set(ctx["prix"]) == {"BTCUSDT", "ETHUSDT"}                        # SOL, BNB, XRP absents du faux Kraken
    assert ctx["prix"]["BTCUSDT"]["prix"] == 130.0
    assert set(ctx["prix"]["BTCUSDT"]) == {"prix", "variation_24h_pct", "volume_24h", "high_24h", "low_24h"}


def test_plus_aucune_adresse_binance_dans_le_bot():
    """Le bot ne passe plus par Binance. Seule exception connue : donnees_1m.py, outil manuel hors ligne que le bot
    ne lance jamais de lui-meme (telechargement d'archives d'une minute, sans equivalent public chez Kraken)."""
    fautifs = []
    for nom in sorted(os.listdir(RACINE)):
        if not nom.endswith(".py") or nom == "donnees_1m.py":
            continue
        with open(os.path.join(RACINE, nom), encoding="utf-8", errors="replace") as f:
            for i, ligne in enumerate(f, 1):
                bas = ligne.lower()
                if "binance.com" in bas or "binance.vision" in bas or "binance.us" in bas:
                    fautifs.append("%s:%d" % (nom, i))
    assert fautifs == []
