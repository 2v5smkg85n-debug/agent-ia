"""Univers Kraken (11/12/2026) : les autres cryptos de Kraken en hausse sur 28 jours entrent dans le bot a blanc pour
hausse_hebdo, avec des prix et des bougies lus chez Kraken seulement. Aucun appel reseau dans ces tests."""
import json
import os
import subprocess
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
import installer_univers_kraken as inst  # noqa: E402
import source_kraken as sk  # noqa: E402
import univers_kraken as uk  # noqa: E402

T0 = 1797000000.0          # un instant fixe, en secondes
JOUR = 86400


def paire(base, devise, statut="online", classe="currency"):
    return {"wsname": "%s/%s" % (base, devise), "quote": "Z" + devise, "altname": base + devise, "status": statut, "aclass_base": classe}


def ticker(volume_eur, achat=1.0, vente=1.001):
    return {"a": [str(vente)], "b": [str(achat)], "c": [str(achat)], "v": ["0", str(volume_eur)], "p": ["0", "1.0"]}


def bougies(debut, fin, n=45, maintenant=T0, volume=10.0, creux=0.9):
    """n bougies journalieres ; la derniere est en cours (ouverte il y a une heure). Cloture de debut a fin."""
    out = []
    for k in range(n):
        c = debut + (fin - debut) * k / (n - 2) if k < n - 1 else fin * 5       # la bougie en cours ment : elle doit etre ignoree
        t = (maintenant - 3600 - (n - 1 - k) * JOUR) * 1000
        out.append([t, str(c), str(c * 1.01), str(c * creux), str(c), str(volume), t + JOUR * 1000 - 1, 0.0])
    return out


class FauxKraken:
    def __init__(self):
        self.paires = {}
        self.tickers = {}
        self.bougies = {}
        self.appels = []
        self.panne = False
        for base in ("XBT", "RENDER", "MONTE", "BAISSE", "PETITE", "FIXE", "USDC", "SANSUSD", "ARRET", "ACTION"):
            self.paires[base + "EUR"] = paire(base, "EUR")
            self.paires[base + "USD"] = paire(base, "USD")
            self.tickers[base + "EUR"] = ticker(500000)
        del self.paires["SANSUSDUSD"]
        self.paires["ARRETEUR"]["status"] = "cancel_only"
        self.paires["ACTIONEUR"]["aclass_base"] = "tokenized_asset"
        self.paires["MONTEEUR.d"] = paire("MONTE", "EUR")
        self.tickers["PETITEEUR"] = ticker(40000)
        self.jour(T0)

    def jour(self, maintenant, monte=(1.0, 1.3)):
        """Les bougies telles que Kraken les rendrait a cet instant."""
        self.bougies = {"MONTEUSDT": bougies(*monte, maintenant=maintenant), "BAISSEUSDT": bougies(1.3, 1.0, maintenant=maintenant),
                        "PETITEUSDT": bougies(1.0, 1.3, maintenant=maintenant), "FIXEUSDT": bougies(1.0, 1.001, maintenant=maintenant, creux=0.999)}

    def public(self, methode, **params):
        self.appels.append((methode, params.get("pair")))
        if self.panne:
            return None
        if methode == "AssetPairs":
            return self.paires
        if methode == "Ticker":
            demande = params.get("pair")
            return dict(self.tickers) if not demande else {p: self.tickers[p] for p in demande.split(",") if p in self.tickers}
        return None

    def klines(self, symbole, intervalle="1h", limite=500, debut_ms=None):
        self.appels.append(("OHLC", symbole))
        return [] if self.panne else [list(x) for x in self.bougies.get(symbole, [])]


@pytest.fixture
def monde(tmp_path, monkeypatch):
    k = FauxKraken()
    monkeypatch.setattr(sk, "_public", k.public)
    monkeypatch.setattr(sk, "klines", k.klines)
    monkeypatch.setattr(uk, "FICHIER", str(tmp_path / "univers_kraken.json"))
    monkeypatch.setattr(uk, "PORTEFEUILLE", str(tmp_path / "paper_trading.json"))
    monkeypatch.delenv("UNIVERS_KRAKEN", raising=False)
    monkeypatch.delenv("UNIVERS_KRAKEN_VOL_MIN", raising=False)
    horloge = {"t": T0}
    monkeypatch.setattr(uk, "_horloge", lambda: horloge["t"])
    uk._memo.update({"mtime": None, "etat": {}})
    uk._dernier["t"] = 0.0
    uk._cache_prix.clear()
    k.horloge = horloge
    yield k
    uk._memo.update({"mtime": None, "etat": {}})
    uk._dernier["t"] = 0.0
    uk._cache_prix.clear()


def marches_du_bot():
    return {"BTCUSDT": {"nom": "Bitcoin", "marche": "crypto", "source": "binance"},
            "RNDRUSDT": {"nom": "Render", "marche": "crypto", "source": "binance"}}


# ------------------------------------------------------------------ depot et ancres
def test_depot_deja_pose_et_ancres_uniques_dans_la_version_d_avant():
    for chemin, blocs in inst.FICHIERS:
        actuel = open(chemin, encoding="utf-8").read()
        assert inst.poser(actuel, blocs) == (actuel, "deja"), chemin
        avant, etat = inst.retirer(actuel, blocs)
        assert etat == "retire", chemin
        assert inst.poser(avant, blocs) == (actuel, "pose"), chemin
        assert inst.retirer(avant, blocs) == (avant, "absent")
        assert "une" in inst.poser("rien", blocs)[1]
        compile(avant, chemin, "exec")
    assert "'''" not in "".join(n for _c, blocs in inst.FICHIERS for _a, n in blocs)


def test_le_bot_reserve_ces_cryptos_a_hausse_hebdo_et_garde_les_portes():
    code = open(os.path.join(RACINE, "paper_trading.py"), encoding="utf-8").read()
    garde = code.index('if _univers_k and str(signal.get("strategie") or "").lower() != "hausse_hebdo":')
    filtre = code.index('and not _univers_k and not _negociable(signal["symbole"])')
    assert code.index("def ouvrir_position(") < garde < filtre
    # seul le filtre Revolut X est saute : aucune porte de liquidite ni limite n'est touchee par les blocs poses
    poses = "".join(n for _a, n in inst.BLOCS_BOT)
    for mot in ("porte_entree", "LIQUIDITE_MIN", "MAX_POSITIONS", "SPREAD_MAX", "PROFONDEUR", "kraken_reel"):
        assert mot not in poses
    assert code.count("LIQUIDITE_MIN = 200.0") == 1 and code.count("MAX_POSITIONS = 5") == 1


# ------------------------------------------------------------------ passage journalier
def test_le_passage_ne_garde_que_les_liquides_en_hausse_hors_bot(monde):
    e = uk.scanner(marches_du_bot(), {})
    assert sorted(e["eligibles"]) == ["MONTEUSDT"]
    assert e["eligibles"]["MONTEUSDT"]["r28"] == pytest.approx(17.68, abs=0.01)     # 28 jours termines, bougie en cours ignoree
    assert e["regardees"]["BAISSEUSDT"]["refus"] == "en baisse sur 28 jours"
    assert e["regardees"]["FIXEUSDT"]["refus"] == "prix presque fixe"
    for absent in ("BTCUSDT", "XBTUSDT", "RENDERUSDT", "RNDRUSDT", "USDCUSDT", "SANSUSDUSDT", "ARRETUSDT", "ACTIONUSDT", "PETITEUSDT"):
        assert absent not in e["regardees"], absent                                  # deja dans le bot, stable, sans dollars, arretee, action, trop petite
    assert e["connues"]["MONTEUSDT"]["paire_eur"] == "MONTEEUR"
    assert not os.path.exists(uk.FICHIER)                                            # scanner n'ecrit rien


def test_le_seuil_de_volume_se_regle(monde, monkeypatch):
    monkeypatch.setenv("UNIVERS_KRAKEN_VOL_MIN", "20000")
    assert sorted(uk.scanner(marches_du_bot(), {})["eligibles"]) == ["MONTEUSDT", "PETITEUSDT"]


def test_volume_absent_et_bougies_courtes_refusent(monde):
    monde.bougies["MONTEUSDT"] = bougies(1.0, 1.3, volume=0.0)
    monde.bougies["BAISSEUSDT"] = bougies(1.0, 1.3, n=20)
    e = uk.scanner(marches_du_bot(), {})
    assert e["eligibles"] == {}
    assert e["regardees"]["MONTEUSDT"]["refus"] == "volume absent sur la derniere semaine"
    assert e["regardees"]["BAISSEUSDT"]["refus"] == "moins de 29 jours de bougies"


def test_un_seul_passage_reseau_par_jour(monde):
    m = marches_du_bot()
    assert uk.rafraichir(m, []) == (["MONTEUSDT"], [])
    assert m["MONTEUSDT"] == {"nom": "MONTE", "marche": "crypto", "source": "binance", "univers": "kraken"}
    n = len(monde.appels)
    monde.horloge["t"] += 3600
    assert uk.rafraichir(m, []) == ([], []) and len(monde.appels) == n               # meme jour : aucun appel
    monde.horloge["t"] += JOUR
    monde.jour(monde.horloge["t"], monte=(1.3, 1.0))
    assert uk.rafraichir(m, []) == ([], ["MONTEUSDT"]) and len(monde.appels) > n     # lendemain : elle ne monte plus, elle sort
    assert "MONTEUSDT" not in m and sorted(m) == ["BTCUSDT", "RNDRUSDT"]
    assert uk.est_univers("MONTEUSDT")                                               # mais son prix reste lu chez Kraken


def test_une_position_ouverte_reste_suivie(monde):
    m = marches_du_bot()
    uk.rafraichir(m, [])
    monde.horloge["t"] += JOUR
    monde.jour(monde.horloge["t"], monte=(1.3, 1.0))
    assert uk.rafraichir(m, ["MONTEUSDT"]) == ([], []) and m["MONTEUSDT"]["univers"] == "kraken"
    # au demarrage du bot : la liste est vide, la position est relue dans le portefeuille, sans reseau
    with open(uk.PORTEFEUILLE, "w") as f:
        json.dump({"positions": [{"symbole": "MONTEUSDT"}]}, f)
    neuf, n = marches_du_bot(), len(monde.appels)
    assert uk.rafraichir(neuf, None, reseau=False) == (["MONTEUSDT"], []) and len(monde.appels) == n
    os.remove(uk.PORTEFEUILLE)
    assert uk.rafraichir(neuf, None, reseau=False) == ([], ["MONTEUSDT"])


def test_panne_de_kraken_garde_la_liste_et_reessaie_dix_minutes_plus_tard(monde, capsys):
    m = marches_du_bot()
    uk.rafraichir(m, [])
    monde.horloge["t"] += JOUR
    monde.panne = True
    n = len(monde.appels)
    assert uk.rafraichir(m, []) == ([], []) and "MONTEUSDT" in m
    assert "Kraken ne repond pas" in capsys.readouterr().out
    n2 = len(monde.appels)
    assert n2 > n
    monde.horloge["t"] += 60
    uk.rafraichir(m, [])
    assert len(monde.appels) == n2                                                   # pas de martelage
    monde.horloge["t"] += 600
    monde.panne = False
    monde.jour(monde.horloge["t"])
    uk.rafraichir(m, [])
    assert len(monde.appels) > n2 and uk.etat()["jour"] != ""


def test_bougies_coupees_en_plein_passage_ne_vident_pas_la_liste(monde):
    m = marches_du_bot()
    uk.rafraichir(m, [])
    monde.bougies.clear()
    assert uk.scanner(m, uk.etat()) is None


def test_coupure_par_env(monde, monkeypatch):
    m = marches_du_bot()
    uk.rafraichir(m, [])
    monkeypatch.setenv("UNIVERS_KRAKEN", "0")
    n = len(monde.appels)
    monde.horloge["t"] += JOUR
    assert uk.rafraichir(dict(m), ["MONTEUSDT"]) == ([], [])                          # position ouverte : gardee
    assert uk.rafraichir(m, []) == ([], ["MONTEUSDT"]) and len(monde.appels) == n     # sinon retiree, sans appel


def test_prix_et_ecart_viennent_de_la_paire_en_euros(monde):
    uk.rafraichir(marches_du_bot(), [])
    monde.tickers["MONTEEUR"] = ticker(500000, achat=2.0, vente=2.01)
    assert uk.prix_eur(["MONTEUSDT", "BTCUSDT"]) == {"MONTEUSDT": pytest.approx(2.005)}
    assert uk.ecart_pct("MONTEUSDT") == pytest.approx(0.5)
    assert uk.ecart_pct("BTCUSDT") == 100.0                                          # inconnue ici : illisible -> taille reduite
    monde.panne = True
    monde.horloge["t"] += 60
    assert uk.prix_eur(["MONTEUSDT"]) == {} and uk.ecart_pct("MONTEUSDT") == 100.0
    assert "MONTE" in uk.texte_etat() and "CANDIDATE" in uk.texte_etat()


# ------------------------------------------------------------------ routage des prix (bloc pose dans prix_revolut.py)
def faux_module_de_prix():
    vus = []

    def lot(nom, reponse):
        def f(symboles, *a, **k):
            vus.append((nom, list(symboles)))
            return reponse(symboles)
        return f
    ns = {"__name__": "faux_prix", "vus": vus, "panne": {"kucoin": False},
          "get_prix_kraken_batch": lot("kraken_usd", lambda s: {x: 7.0 for x in s}),
          "get_prix_coingecko_batch": lot("coingecko", lambda s: {x: 2.0 for x in s}),
          "get_prix_batch": lot("revolut_lot", lambda s: {x: 3.0 for x in s}),
          "get_prix_revolut": lambda s, force_refresh=False: vus.append(("revolut", [s])) or 4.0,
          "get_prix_secours": lambda s: vus.append(("secours", [s])) or 5.0,
          "get_spread_pct": lambda s: vus.append(("ecart_revolut", [s])) or 0.2}
    ns["get_prix_kucoin_batch"] = lot("kucoin", lambda s: {} if ns["panne"]["kucoin"] else {x: 1.0 for x in s})
    exec(inst.R1_NOUVEAU[:-len(inst.R1_ANCIEN)], ns)
    return ns


def test_une_crypto_de_l_univers_n_est_jamais_demandee_ailleurs_que_chez_kraken(monde):
    uk.rafraichir(marches_du_bot(), [])
    monde.tickers["MONTEEUR"] = ticker(500000, achat=2.0, vente=2.0)
    p = faux_module_de_prix()
    assert p["_UNIVERS_KRAKEN_BRANCHE"] is True
    assert p["get_prix_kucoin_batch"](["BTCUSDT", "MONTEUSDT"], force_fresh=True) == {"BTCUSDT": 1.0, "MONTEUSDT": 2.0}
    assert p["get_prix_coingecko_batch"](["MONTEUSDT"]) == {"MONTEUSDT": 2.0}
    assert p["get_prix_batch"](["MONTEUSDT", "BTCUSDT"]) == {"BTCUSDT": 3.0, "MONTEUSDT": 2.0}
    assert p["get_prix_revolut"]("MONTEUSDT", force_refresh=True) == 2.0 and p["get_prix_secours"]("MONTEUSDT") == 2.0
    assert p["get_spread_pct"]("MONTEUSDT") == 0.0
    assert all("MONTEUSDT" not in syms for _nom, syms in p["vus"]), p["vus"]
    # les cryptos du bot passent comme avant
    assert p["get_prix_revolut"]("BTCUSDT") == 4.0 and p["get_prix_secours"]("BTCUSDT") == 5.0 and p["get_spread_pct"]("BTCUSDT") == 0.2
    assert p["get_prix_kucoin_batch"](["BTCUSDT"]) == {"BTCUSDT": 1.0}


def test_source_en_panne_l_appelant_passe_toujours_a_la_suivante(monde):
    uk.rafraichir(marches_du_bot(), [])
    p = faux_module_de_prix()
    p["panne"]["kucoin"] = True
    assert p["get_prix_kucoin_batch"](["BTCUSDT", "MONTEUSDT"]) == {}                 # vide -> paper_trading essaie la source suivante
    # paire en euros illisible : repli sur la paire en dollars de Kraken, jamais sur une autre bourse
    monde.panne = True
    p["panne"]["kucoin"] = False
    assert p["get_prix_kucoin_batch"](["BTCUSDT", "MONTEUSDT"]) == {"BTCUSDT": 1.0, "MONTEUSDT": 7.0}
    assert ("kraken_usd", ["MONTEUSDT"]) in p["vus"]


def test_bougies_de_l_univers_lues_chez_kraken_seulement(monde, monkeypatch):
    ind = pytest.importorskip("indicateurs")
    uk.rafraichir(marches_du_bot(), [])

    def interdit(*a, **k):
        raise AssertionError("source interdite pour une crypto de l'univers Kraken")
    for nom in ("_historique_kucoin", "_historique_coingecko"):
        monkeypatch.setattr(ind, nom, interdit)
    monkeypatch.setattr(ind, "_historique_kraken", lambda s, i, n: [{"temps": 1, "cloture": 1.0, "source": "kraken", "n": n}])
    assert ind.historique_ohlcv("MONTEUSDT", "1d", 62)[0]["source"] == "kraken"
    assert ind.historique_ohlcv("MONTEUSDT", "1h", 5000)[0]["n"] == 720


# ------------------------------------------------------------------ nombre de positions hausse_hebdo
def test_une_position_a_la_fois_par_defaut_et_reglage_explicite(monkeypatch):
    import config_env
    import registre_strategies as rs
    monkeypatch.setattr(config_env, "_env_fichier", lambda: {})
    monkeypatch.delenv("HAUSSE_HEBDO_MAX_POSITIONS", raising=False)
    monkeypatch.setattr(rs, "statut", lambda s: "candidate")
    pf = {"positions": [{"strategie": "hausse_hebdo", "symbole": "ALGOUSDT"}, {"strategie": "ia_autonome", "symbole": "BTCUSDT"}]}
    assert rs._max_probation("hausse_hebdo") == 1
    assert rs.autorisee("hausse_hebdo", pf) == (False, "strategie 'hausse_hebdo' en probation: 1 position max (deja 1)")
    monkeypatch.setenv("HAUSSE_HEBDO_MAX_POSITIONS", "3")
    assert rs.autorisee("hausse_hebdo", pf) == (True, "candidate")
    pf["positions"] += [{"strategie": "hausse_hebdo", "symbole": "A"}, {"strategie": "hausse_hebdo", "symbole": "B"}]
    assert rs.autorisee("hausse_hebdo", pf) == (False, "strategie 'hausse_hebdo' en probation: 3 positions max (deja 3)")
    assert rs.autorisee("ia_autonome", pf)[0] is False and rs._max_probation("ia_autonome") == 1     # les autres : toujours 1
    monkeypatch.setenv("HAUSSE_HEBDO_MAX_POSITIONS", "50")
    assert rs._max_probation("hausse_hebdo") == 4
    for mauvais in ("0", "-2", "abc", ""):
        monkeypatch.setenv("HAUSSE_HEBDO_MAX_POSITIONS", mauvais)
        assert rs._max_probation("hausse_hebdo") == 1


# ------------------------------------------------------------------ installateur de bout en bout (sans services)
def _lancer(cible, *args):
    env = dict(os.environ, CIBLE=str(cible), SANS_REDEMARRAGE="1")
    r = subprocess.run([sys.executable, "-B", os.path.join(RACINE, "installer_univers_kraken.py")] + list(args),
                       capture_output=True, text=True, env=env, timeout=300)
    return r.returncode, r.stdout + r.stderr


def test_installateur_pose_puis_annule_a_l_identique(tmp_path):
    pytest.importorskip("requests")
    avant = {}
    for chemin, blocs in inst.FICHIERS:
        nom = os.path.basename(chemin)
        avant[nom], etat = inst.retirer(open(chemin, encoding="utf-8").read(), blocs)
        assert etat == "retire"
        (tmp_path / nom).write_text(avant[nom], encoding="utf-8")
    for nom in ("univers_kraken.py", "source_kraken.py", "config_env.py"):
        (tmp_path / nom).write_text(open(os.path.join(RACINE, nom), encoding="utf-8").read(), encoding="utf-8")
    rc, sortie = _lancer(tmp_path)
    assert rc == 0 and "UNIVERS_KRAKEN_POSE : le code est en place." in sortie, sortie
    for chemin, _b in inst.FICHIERS:
        nom = os.path.basename(chemin)
        assert (tmp_path / nom).read_text(encoding="utf-8") == open(chemin, encoding="utf-8").read()
    assert "deja en place" in _lancer(tmp_path)[1]
    rc, sortie = _lancer(tmp_path, "etat")
    assert rc == 0 and "aucun passage enregistre" in sortie and sortie.count(": pose") == 4, sortie
    # une position ouverte sur une crypto de l'univers : l'annulation refuse
    (tmp_path / "univers_kraken.json").write_text(json.dumps({"connues": {"MONTEUSDT": {"paire_eur": "MONTEEUR"}}}))
    (tmp_path / "paper_trading.json").write_text(json.dumps({"positions": [{"symbole": "MONTEUSDT"}]}))
    rc, sortie = _lancer(tmp_path, "annuler")
    assert rc == 1 and "Rien n'a ete change" in sortie and "MONTEUSDT" in sortie
    (tmp_path / "paper_trading.json").write_text(json.dumps({"positions": [{"symbole": "ALGOUSDT"}]}))
    rc, sortie = _lancer(tmp_path, "annuler")
    assert rc == 0 and "UNIVERS_KRAKEN_ANNULE" in sortie, sortie
    for nom, texte in avant.items():
        assert (tmp_path / nom).read_text(encoding="utf-8") == texte
    assert "Rien a annuler" in _lancer(tmp_path, "annuler")[1]


def test_fichier_inconnu_rien_n_est_change(tmp_path):
    for chemin, _b in inst.FICHIERS:
        (tmp_path / os.path.basename(chemin)).write_text("# autre version\n", encoding="utf-8")
    (tmp_path / "univers_kraken.py").write_text("x = 1\n")
    rc, sortie = _lancer(tmp_path)
    assert rc == 1 and "Rien n'a ete change" in sortie and "Empreinte sha256" in sortie
    assert (tmp_path / "paper_trading.py").read_text() == "# autre version\n"
