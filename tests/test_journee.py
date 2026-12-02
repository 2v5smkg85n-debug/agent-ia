"""Tests hors ligne du 2/12/2026 : mode journee (journee.py). Aucun appel reseau : un faux Kraken public sert les
paires, les prix et les bougies. On verifie la regle demandee : scan sans bitcoin, stop a 2 %, objectif du jour a 4 %
puis arret jusqu'au lendemain, reserve de 200 EUR, et surtout qu'il n'y a ni cle ni ordre."""
import ast
import json
import os
import sys
import urllib.parse

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import journee as jn  # noqa: E402

HEURE, JOUR = 3600, 86400
MINUIT = 1795910400          # 2026-11-29 00:00 UTC
T = MINUIT + 10 * HEURE + 390  # 10:06:30 UTC


def heures(n=720, prix=10.0, ampl=0.08, vol=2000.0, fin=MINUIT + 10 * HEURE, part=True):
    """n bougies d'une heure terminees avant « fin ». Chaque jour le cours monte de « ampl » puis revient : l'amplitude
    journaliere vaut a peu pres ampl. part=True : la derniere heure casse le plus haut de 24 h avec un gros volume."""
    b = []
    for i in range(n):
        t = fin - (n - i) * HEURE
        h = (t % JOUR) // HEURE
        c = prix * (1 + ampl * (1 - abs(h - 11.5) / 11.5))
        o = b[-1][4] if b else c
        b.append([t, o, max(o, c) * 1.001, min(o, c) * 0.999, c, c, vol, 10])
    if part:
        haut = max(x[2] for x in b[-25:-1])
        b[-1] = [b[-1][0], b[-2][4], haut * 1.012, b[-2][4] * 0.999, haut * 1.01, haut, vol * 5, 50]
    return b


class Faux:
    """Kraken public : paires, prix et bougies. Aucun appel prive n'existe : il leve une erreur si on en tente un."""

    def __init__(self, cryptos):
        self.cryptos = cryptos      # nom -> {"b": bougies 1 h, "prix": prix du moment, "vol24": euros, "b5": bougies 5 min}
        self.appels = []

    def __call__(self, url, donnees=None, entetes=None, delai=20):
        assert "/0/public/" in url and donnees is None and not entetes, "le mode journée ne fait que des lectures publiques"
        q = urllib.parse.urlparse(url)
        methode, p = q.path.rsplit("/", 1)[1], dict(urllib.parse.parse_qsl(q.query))
        self.appels.append((methode, p.get("pair"), p.get("interval")))
        if methode == "AssetPairs":
            return {"error": [], "result": {n + "EUR": {"altname": n + "EUR", "quote": "ZEUR", "base": n, "ordermin": "0.1",
                                                         "costmin": "0.5", "pair_decimals": 4, "lot_decimals": 8,
                                                         "status": "online"} for n in self.cryptos}}
        if methode == "Ticker":
            out = {}
            for n, c in self.cryptos.items():
                px = c["prix"]
                out[n + "EUR"] = {"a": [str(px * 1.001)], "b": [str(px * 0.999)], "v": ["0", str(c["vol24"] / px)], "p": ["0", str(px)]}
            return {"error": [], "result": out}
        if methode == "OHLC":
            c = self.cryptos[p["pair"][:-3]]
            return {"error": [], "result": {p["pair"]: c["b"] if p["interval"] == "60" else c.get("b5", []), "last": 0}}
        raise AssertionError(methode)


def moteur(tmp_path, faux, t, messages=None, non_stop=0):
    ch = jn.Chemins(str(tmp_path / "journee"))
    ch.env = str(tmp_path / "absent.env")
    m = jn.construire(ch, transport=faux, dormir=lambda s: None, horloge=lambda: t[0],
                      alerter=(messages.append if messages is not None else (lambda x: None)))
    m.dire = lambda *a: None
    m.r["non_stop"] = non_stop      # les tests de la regle de depart tournent sans le non stop ; il a ses propres tests
    return m


def marche(part=("AAA", "BBB")):
    cr = {}
    for n in ("AAA", "BBB", "CCC", "XBT"):
        b = heures(part=n in part, ampl=0.02 if n == "XBT" else 0.08, prix=50000.0 if n == "XBT" else 10.0)
        cr[n] = {"b": b, "prix": b[-1][4], "vol24": 500_000.0}
    cr["PETIT"] = {"b": heures(), "prix": 10.9, "vol24": 20_000.0}   # pas assez echangee
    return cr


def test_fonctions_pures():
    b = jn.bougies_heures(heures(), T)
    assert len(b) == 720 and b[-1][0] == MINUIT + 9 * HEURE
    a = jn.amplitude(b, T // JOUR)
    assert a is not None and 7.0 < a < 10.0
    assert jn.elan(b) and not jn.elan(jn.bougies_heures(heures(part=False), T))
    assert jn.amplitude(b[-200:], T // JOUR) is None                    # moins de 14 jours complets : pas de mesure
    # une heure sans echange devient une bougie plate
    troue = [x for i, x in enumerate(heures(part=False)) if i not in (100, 101)]
    assert len(jn.bougies_heures(troue, T)) == 720
    # le juge du rejeu : stop a -2 %, objectif a +4 %, les deux dans la meme bougie = stop
    plat = [(i * HEURE, 100.0, 100.5, 99.5, 100.0, 1.0) for i in range(40)]
    monte = list(plat); monte[5] = (5 * HEURE, 100.0, 104.5, 99.5, 104.0, 1.0)
    assert jn.juger(monte, 2, 4.0, 2.0, 24)[::2] == (4.0, "objectif")
    tombe = list(plat); tombe[5] = (5 * HEURE, 100.0, 104.5, 97.0, 98.0, 1.0)
    assert jn.juger(tombe, 2, 4.0, 2.0, 24)[::2] == (-2.0, "stop")
    assert jn.juger(plat, 2, 4.0, 2.0, 24)[2] == "duree"


def test_scan_libre_sans_bitcoin_et_reserve(tmp_path):
    faux, t = Faux(marche()), [T - 300]
    m = moteur(tmp_path, faux, t)
    m.passage()                                                              # 10:01:30 : trop tot, le scan attend xx:05
    assert not m.e["positions"] and not any(a[0] == "OHLC" for a in faux.appels)
    t[0] = T
    m.passage()
    e = m.e
    # les deux cryptos qui partent sont achetees ; ni celle qui ne part pas, ni la trop petite, ni le bitcoin (2 % d'amplitude)
    assert sorted(p["alt"] for p in e["positions"].values()) == ["AAAEUR", "BBBEUR"]
    for p in e["positions"].values():
        assert abs(p["cout"] - 200.0) < 1e-6                                 # (1000 - 200 de reserve) / 4 positions
        assert abs(p["stop"] / p["prix"] - 0.98) < 1e-9 and abs(p["cible"] / p["prix"] - 1.04) < 1e-9
    assert abs(e["liquidites"] - 600.0) < 1e-6 and e["frais"] > 3.0          # 0,8 % de frais a l'achat
    # aucune bougie du bitcoin n'a ete demandee pour decider d'ouvrir : seulement comme candidat parmi les autres
    assert not any(a[0] not in ("AssetPairs", "Ticker", "OHLC") for a in faux.appels)
    # dans la meme heure, pas de second scan
    n = len(faux.appels)
    t[0] += 300
    m.passage()
    assert not any(a == ("OHLC", "CCCEUR", "60") for a in faux.appels[n:])
    # huit candidates : quatre positions au plus, et jamais moins de 200 EUR libres
    cr = {f"C{i}": {"b": heures(), "prix": heures()[-1][4], "vol24": 500_000.0 + i} for i in range(8)}
    m2 = moteur(tmp_path / "b", Faux(cr), [T])
    m2.passage()
    assert len(m2.e["positions"]) == 4 and abs(m2.e["liquidites"] - 200.0) < 1e-6


def test_stop_a_deux_pour_cent(tmp_path):
    cr = marche(part=("AAA",))
    faux, t = Faux(cr), [T]
    m = moteur(tmp_path, faux, t)
    m.passage()
    p = dict(m.e["positions"]["AAAEUR"])
    # le cours plonge de 6 % entre deux passages : la vente se fait au stop (-2 %, 0,2 % de glissement), pas a -6 %
    t[0] += 300
    cr["AAA"]["prix"] = p["prix"] * 0.94
    cr["AAA"]["b5"] = [[t[0] - 200, p["prix"], p["prix"], p["prix"] * 0.94, p["prix"] * 0.94, 0, 10, 5]]
    m.passage()
    assert not m.e["positions"] and m.e["motifs"] == {"stop": 1}
    perte = m.e["realise_jour"]
    assert -200 * 0.04 < perte < -200 * 0.02          # 2 % de stop + frais, loin des 6 % de la chute
    assert m.e["fini"] is None                         # une perte de 0,7 % du capital n'arrete pas la journee


def test_objectif_du_jour_puis_arret_jusqu_au_lendemain(tmp_path):
    cr = marche(part=("AAA", "BBB"))
    faux, t, messages = Faux(cr), [T], []
    m = moteur(tmp_path, faux, t, messages)
    m.r["positions"], m.r["reserve"] = 1, 0.0          # une seule position de 1000 EUR : +4 % sur le trade = le jour
    m.r["cible"] = 9.0
    m.passage()
    (paire, p), = m.e["positions"].items()
    assert abs(p["cout"] - 1000.0) < 1e-6
    t[0] += 300
    cr[paire[:-3]]["prix"] = p["prix"] * 1.06          # +6 % : apres frais, plus de 4 % du capital du matin
    m.passage()
    assert not m.e["positions"] and m.e["fini"] == "objectif" and m.e["motifs"] == {"objectif_jour": 1}
    assert m.e["realise_jour"] >= 40.0 and any("Objectif du jour atteint" in x for x in messages)
    # une heure plus tard, une autre crypto part : rien n'est ouvert
    t[0] += HEURE
    for n in cr:
        cr[n]["b"] = heures(fin=t[0] // HEURE * HEURE)
    m.passage()
    assert not m.e["positions"] and m.e["trades_jour"] == 1
    # le lendemain, le compteur repart et le bot rouvre
    t[0] = MINUIT + JOUR + 10 * HEURE + 390
    for n in cr:
        cr[n]["b"] = heures(fin=t[0] // HEURE * HEURE)
        cr[n]["prix"] = cr[n]["b"][-1][4]
    m.passage()
    assert m.e["fini"] is None and len(m.e["positions"]) == 1 and m.e["jours"][-1]["fini"] == "objectif"
    assert any("Bilan d'hier" in x for x in messages)


def test_limite_de_perte_et_arret_a_la_main(tmp_path):
    cr = marche(part=("AAA", "BBB"))
    faux, t = Faux(cr), [T]
    m = moteur(tmp_path, faux, t)
    m.r["perte_jour"] = 0.5                              # 5 EUR
    m.passage()
    t[0] += 300
    for n in ("AAA", "BBB"):
        cr[n]["prix"] *= 0.95
    m.passage()
    assert m.e["fini"] == "perte" and not m.e["positions"]
    # arret a la main : plus d'ouverture, meme un autre jour
    ch = m.ch
    assert jn.main.__module__ == "journee"
    open(ch.stop, "w").close()
    t[0] = MINUIT + JOUR + 10 * HEURE + 390
    for n in cr:
        cr[n]["b"] = heures(fin=t[0] // HEURE * HEURE)
        cr[n]["prix"] = cr[n]["b"][-1][4]
    m.passage()
    assert not m.e["positions"] and m.e["fini"] is None


def chute(cr, nom, m, t):
    """Le cours de la crypto plonge de 6 % : au passage suivant, elle sort au stop."""
    p = m.e["positions"][nom + "EUR"]
    cr[nom]["prix"] = p["prix"] * 0.94
    cr[nom]["b5"] = [[t[0] - 200, p["prix"], p["prix"], p["prix"] * 0.94, p["prix"] * 0.94, 0, 10, 5]]


def test_non_stop_rachete_des_qu_une_place_est_libre(tmp_path):
    assert jn.REGLAGES_DEFAUT["non_stop"] == 2                    # le reglage par defaut, demandes du 2/12 au soir
    cr = marche(part=("AAA",))
    faux, t = Faux(cr), [T]
    m = moteur(tmp_path, faux, t, non_stop=1)
    m.r["positions"] = 2
    m.passage()
    # le depart d'abord, puis une crypto ample qui monte depuis 6 heures ; jamais le bitcoin (2 % d'amplitude)
    noms = [p["alt"] for p in m.e["positions"].values()]
    assert noms[0] == "AAAEUR" and noms[1] in ("BBBEUR", "CCCEUR") and len(noms) == 2
    reste = [c["alt"] for c in m.e["file"]]
    assert len(reste) == 1 and reste[0] in ("BBBEUR", "CCCEUR") and reste[0] != noms[1]
    # cinq minutes plus tard, AAA sort au stop : la place est reprise au meme passage par la suivante de la liste
    t[0] += 300
    chute(cr, "AAA", m, t)
    n = len(faux.appels)
    m.passage()
    assert sorted(p["alt"] for p in m.e["positions"].values()) == ["BBBEUR", "CCCEUR"] and m.e["motifs"] == {"stop": 1}
    assert m.e["trades_jour"] == 3 and not m.e["file"]
    assert not any(a[0] == "OHLC" and a[2] == "60" for a in faux.appels[n:])    # pas de nouveau scan dans l'heure
    # un autre stop dans la meme heure : la liste est vide, rien n'est rachete (une crypto, une fois par heure)
    t[0] += 300
    chute(cr, "BBB", m, t)
    m.passage()
    assert [p["alt"] for p in m.e["positions"].values()] == ["CCCEUR"] and m.e["trades_jour"] == 3
    # l'heure suivante : nouvelle liste, la place est reprise
    t[0] += HEURE
    for nom in ("AAA", "BBB"):
        cr[nom]["b"] = heures(fin=t[0] // HEURE * HEURE, part=False)
        cr[nom]["prix"], cr[nom]["b5"] = cr[nom]["b"][-1][4], []
    m.passage()
    assert len(m.e["positions"]) == 2 and m.e["trades_jour"] == 4
    assert 200.0 <= m.e["liquidites"]                              # la reserve est toujours la


def test_non_stop_ne_prend_pas_une_hausse_retombee_et_respecte_la_limite_du_jour(tmp_path):
    cr = marche(part=())
    faux, t, messages = Faux(cr), [T], []
    m = moteur(tmp_path, faux, t, messages, non_stop=1)
    for nom in ("AAA", "BBB", "CCC"):                              # depuis le scan, le prix est repasse sous le repere
        cr[nom]["prix"] = cr[nom]["b"][-7][4] * 0.99
    m.passage()
    assert not m.e["positions"] and not m.e["file"]
    # sans non stop, ces cryptos qui montent sans partir ne sont jamais achetees
    cr2 = marche(part=())
    m2 = moteur(tmp_path / "b", Faux(cr2), [T], non_stop=0)
    m2.passage()
    assert not m2.e["positions"]
    # la limite de perte du jour arrete le non stop : plus aucune ouverture jusqu'au lendemain
    cr3 = marche(part=())
    t3 = [T]
    m3 = moteur(tmp_path / "c", Faux(cr3), t3, messages, non_stop=1)
    m3.r["perte_jour"] = 0.5
    m3.passage()
    assert len(m3.e["positions"]) == 3
    t3[0] += 300
    for nom in ("AAA", "BBB", "CCC"):
        chute(cr3, nom, m3, t3)
    m3.passage()
    assert not m3.e["positions"] and m3.e["fini"] == "perte" and any("Limite de perte" in x for x in messages)
    t3[0] += HEURE
    for nom in ("AAA", "BBB", "CCC"):
        cr3[nom]["b"] = heures(fin=t3[0] // HEURE * HEURE, part=False)
        cr3[nom]["prix"], cr3[nom]["b5"] = cr3[nom]["b"][-1][4], []
    m3.passage()
    assert not m3.e["positions"] and m3.e["trades_jour"] == 3


def test_tout_de_suite_et_toutes_les_cryptos_capables(tmp_path):
    """Rythme 2 : il n'attend ni xx:05 ni un depart ni une hausse. Toute crypto assez ample est achetable."""
    soir = MINUIT + 20 * HEURE + 90                                # 20:01:30 UTC : les cours baissent depuis 6 heures
    cr = {}
    for n in ("AAA", "BBB", "CCC", "DDD", "EEE", "XBT"):
        b = heures(fin=MINUIT + 20 * HEURE, part=False, ampl=0.02 if n == "XBT" else 0.08)
        cr[n] = {"b": b, "prix": b[-1][4], "vol24": 500_000.0}
    cr["PETIT"] = {"b": heures(fin=MINUIT + 20 * HEURE, part=False), "prix": 10.0, "vol24": 20_000.0}
    assert jn.hausse(jn.bougies_heures(cr["AAA"]["b"], soir)) < 0
    for rythme, attendu in ((0, 0), (1, 0), (2, 4)):
        faux = Faux(cr)
        m = moteur(tmp_path / str(rythme), faux, [soir], non_stop=rythme)
        m.passage()
        assert len(m.e["positions"]) == attendu, rythme
        achetees = {p["alt"] for p in m.e["positions"].values()}
        assert "XBTEUR" not in achetees and "PETITEUR" not in achetees     # pas assez ample, pas assez echangee
        if rythme == 2:
            assert abs(m.e["liquidites"] - 200.0) < 1e-6 and len(m.e["file"]) == 1   # la cinquieme attend une place
            lues = {a[1] for a in faux.appels if a[0] == "OHLC" and a[2] == "60"}
            assert lues == {n + "EUR" for n in ("AAA", "BBB", "CCC", "DDD", "EEE", "XBT")}   # toutes sont regardees


def test_voir_en_direct_ecran_et_telegram(tmp_path):
    cr = marche(part=("AAA", "BBB"))
    faux, t, messages = Faux(cr), [T], []
    m = moteur(tmp_path, faux, t, messages)
    m.passage()
    # un seul message Telegram pour les achats du passage, avec le compteur du jour
    assert len(messages) == 1 and "Achat AAA" in messages[0] and "Achat BBB" in messages[0] and "Jour :" in messages[0]
    avant = json.load(open(m.ch.etat))
    # l'ecran en direct : prix du moment, sans rien changer au portefeuille
    cr["AAA"]["prix"] *= 1.03
    lignes = []
    assert jn.cmd_direct(m.ch, transport=faux, dormir=lambda s: None, horloge=lambda: t[0] + 60, tours=2,
                         ecrire=lignes.append) == 0
    ecran = lignes[-1]
    assert len(lignes) == 2 and "JOURNÉE VIRTUELLE" in ecran and "AAA" in ecran and "BBB" in ecran
    assert "objectif à" in ecran and "stop à" in ecran and "achat AAA" in ecran and "Ctrl+C" in ecran
    assert max(len(x) for x in ecran.replace("\033[2J\033[H", "").split("\n")) <= 46        # tient sur un iPhone
    assert json.load(open(m.ch.etat)) == avant
    # une vente : un message ; messages coupes : plus rien
    t[0] += 300
    chute(cr, "BBB", m, t)
    m.passage()
    assert len(messages) == 2 and "Vente BBB" in messages[1] and "(stop)" in messages[1]
    m.r["messages"] = 0
    t[0] += 300
    chute(cr, "AAA", m, t)
    m.passage()
    assert len(messages) == 2 and not m.e["positions"]
    # sans portefeuille : l'ecran le dit
    vide = []
    jn.cmd_direct(jn.Chemins(str(tmp_path / "vide")), transport=faux, dormir=lambda s: None, tours=1, ecrire=vide.append)
    assert "Aucun passage" in vide[0]


def test_signal_et_simulation(tmp_path):
    b = jn.bougies_heures(heures(part=False), T)
    assert jn.signal(b, 0) is None and jn.signal(b, 1)[0] == "hausse" and jn.signal(b, 1)[1] > 0
    tombe = jn.bougies_heures(heures(fin=MINUIT + 20 * HEURE, part=False), MINUIT + 20 * HEURE + 90)
    assert jn.signal(tombe, 1) is None and jn.signal(tombe, 2)[0] == "ample" and jn.signal(tombe, 2)[1] < 0
    assert jn.signal(jn.bougies_heures(heures(), T), 1) == ("elan", None)
    lignes = [f"{x[0]},{x[1]},{x[2]},{x[3]},{x[4]},{x[6]},{x[7]}" for x in heures(n=24 * 260, fin=MINUIT, part=False)]
    (tmp_path / "AAAEUR_60.csv").write_text("\n".join(lignes) + "\n")
    series = jn.charger_archive(str(tmp_path))
    r = dict(jn.REGLAGES_DEFAUT)
    calme, vif, tout = jn.simuler(series, r, 0), jn.simuler(series, r, 1), jn.simuler(series, r, 2)
    assert tout["trades"] >= vif["trades"] > calme["trades"] and vif["jours"] == calme["jours"]
    assert vif["trades"] == sum(vif["motifs"].values())            # chaque achat a une sortie
    sortie = []
    assert jn.cmd_rejeu(str(tmp_path), journal=sortie.append) in (0, 1)


def test_reglages_bornes_et_etat(tmp_path, capsys):
    ch = jn.Chemins(str(tmp_path / "journee"))
    assert jn.cmd_regler(ch, "stop", "50") == 1 and jn.cmd_regler(ch, "inconnu", "1") == 1
    assert jn.cmd_regler(ch, "objectif_jour", "3") == 0 and jn.charger_reglages(ch)["objectif_jour"] == 3.0
    assert jn.charger_reglages(ch)["non_stop"] == 2 and jn.cmd_regler(ch, "non_stop", "3") == 1
    assert jn.cmd_regler(ch, "non_stop", "0") == 0 and jn.charger_reglages(ch)["non_stop"] == 0
    assert jn.cmd_etat(ch) == 0
    assert "VIRTUEL" in capsys.readouterr().out


def test_jamais_de_cle_ni_d_ordre():
    """Le module ne contient aucun appel prive a Kraken et ne lit pas la cle : il ne peut pas passer d'ordre."""
    source = open(os.path.join(RACINE, "journee.py"), encoding="utf-8").read()
    arbre = ast.parse(source)
    appels = {n.func.attr for n in ast.walk(arbre) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "prive" not in appels and "lire_cle" not in appels and "AddOrder" not in source
    assert "BourseReelle" not in source and "/0/private" not in source and "API-Sign" not in source
    # autonome : bibliotheque standard seulement, aucun autre module du depot (ni le module reel, ni le bot papier)
    importes = {x.name.split(".")[0] for n in ast.walk(arbre) if isinstance(n, ast.Import) for x in n.names}
    importes |= {n.module.split(".")[0] for n in ast.walk(arbre) if isinstance(n, ast.ImportFrom)}
    assert importes <= {"datetime", "fcntl", "glob", "json", "os", "socket", "statistics", "sys", "time", "urllib", "zoneinfo"}
    assert "kraken" + "_reel" not in source and "paper_trading" not in source
    # personne dans le depot n'importe le mode journee, sauf sa page d'affichage (lecture seule, verifiee plus bas)
    for nom in os.listdir(RACINE):
        if nom.endswith(".py") and nom not in ("journee.py", "page_journee.py"):
            assert "import journee" not in open(os.path.join(RACINE, nom), encoding="utf-8", errors="replace").read(), nom
    page = open(os.path.join(RACINE, "page_journee.py"), encoding="utf-8").read()
    arbre = ast.parse(page)
    appels = {n.func.attr for n in ast.walk(arbre) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not appels & {"passage", "ouvrir", "vendre", "acheter", "ecrire_json", "noter", "construire", "cmd_passage",
                         "cmd_regler", "write", "prive"}, "la page ne fait que lire"
    assert "open(" not in page and "kraken" + "_reel" not in page and "paper_trading" not in page


def test_point_regulier_sur_telegram(tmp_path):
    cr = marche(part=("AAA", "BBB"))
    faux, t, messages = Faux(cr), [T], []
    m = moteur(tmp_path, faux, t, messages)
    m.passage()
    assert len(messages) == 1 and "Achat AAA" in messages[0]
    for _ in range(11):                                  # 55 minutes : pas encore de point
        t[0] += 300
        m.passage()
    assert len(messages) == 1
    t[0] += 300
    m.passage()                                          # une heure : le point, avec les positions aux prix du passage
    assert len(messages) == 2 and messages[1].startswith("JOURNÉE VIRTUELLE") and "Jour :" in messages[1]
    assert "AAA" in messages[1] and "stop à" in messages[1] and "% de l'objectif" in messages[1]
    t[0] += 300
    m.passage()
    assert len(messages) == 2                            # pas deux points de suite
    m.r["point"] = 0                                     # coupe : plus jamais
    for _ in range(14):
        t[0] += 300
        m.passage()
    assert len(messages) == 2
    assert jn.BORNES["point"] == (0, 720) and jn.REGLAGES_DEFAUT["point"] == 60


def test_page_du_tableau_de_bord_et_lien(tmp_path, monkeypatch):
    import page_journee
    cr = marche(part=("AAA", "BBB"))
    faux, t = Faux(cr), [T]
    monkeypatch.setenv("JOURNEE_DOSSIER", str(tmp_path / "journee"))
    monkeypatch.setenv("JOURNEE_ENV", str(tmp_path / "absent.env"))
    page_journee._cache.update(t=0.0, essai=0.0, cours={})
    assert "Aucun passage" in page_journee.build_page(transport=faux, horloge=lambda: t[0])       # rien d'installe
    m = moteur(tmp_path, faux, t)
    m.passage()
    avant = json.load(open(m.ch.etat))
    cr["AAA"]["prix"] *= 1.03
    appels = len(faux.appels)
    page = page_journee.build_page(transport=faux, horloge=lambda: t[0] + 30)
    assert "http-equiv='refresh'" in page and "AAA" in page and "BBB" in page and "Virtuel" in page
    assert "objectif à" in page and "stop à" in page and "achat AAA" in page and "% de l'objectif" in page
    assert len(faux.appels) == appels + 1 and faux.appels[-1][0] == "Ticker"          # un seul appel public
    page_journee.build_page(transport=faux, horloge=lambda: t[0] + 33)
    assert len(faux.appels) == appels + 1                                               # prix gardes 8 secondes
    v = json.loads(page_journee.json_etat(transport=faux, horloge=lambda: t[0] + 45))
    assert len(faux.appels) == appels + 2 and len(v["positions"]) == 2 and v["achats"] == 2 and v["objectif"] == 40.0
    aaa = [x for x in v["positions"] if x["nom"] == "AAA"][0]
    assert aaa["variation"] > 2.5 and aaa["gain"] > 0 and 0 < aaa["place"] < 1
    assert json.load(open(m.ch.etat)) == avant                                          # la page ne change rien

    def panne(url, donnees=None, entetes=None, delai=20):
        raise OSError("Kraken ne répond pas")
    v = json.loads(page_journee.json_etat(transport=panne, horloge=lambda: t[0] + 100))
    assert v["positions"][0]["prix"] and v["prix_age"] == 55                            # derniers prix lus gardes
    # le lien : envoye sur Telegram, jamais ecrit dans le terminal
    env = tmp_path / "env"
    env.write_text("DASHBOARD_TOKEN=secret-abc\nDASHBOARD_PORT=9999\nTELEGRAM_BOT_TOKEN=x\nTELEGRAM_CHAT_ID=1\n")
    m.ch.env = str(env)
    vus, recus, lignes = [], [], []

    def tableau(url, donnees=None, entetes=None, delai=20):
        vus.append(url)
        return {}
    assert jn.cmd_lien(m.ch, transport=tableau, alerter=lambda x: recus.append(x) or True, ecrire=lignes.append,
                       adresse="1.2.3.4") == 0
    assert vus == ["http://127.0.0.1:9999/api/journee?token=secret-abc"]
    assert "http://1.2.3.4:9999/journee?token=secret-abc" in recus[0] and "secret-abc" not in " ".join(lignes)
    assert jn.cmd_lien(m.ch, transport=panne, alerter=lambda x: recus.append(x) or True, ecrire=lignes.append,
                       dormir=lambda s: None) == 1
    assert len(recus) == 1 and "dashboard.service" in " ".join(lignes) and "secret-abc" not in " ".join(lignes)


def test_rejeu_sur_une_petite_archive(tmp_path):
    lignes = []
    b = heures(n=24 * 260, fin=MINUIT, part=False)
    for i, x in enumerate(b):
        lignes.append(f"{x[0]},{x[1]},{x[2]},{x[3]},{x[4]},{x[6]},{x[7]}")
    (tmp_path / "AAAEUR_60.csv").write_text("\n".join(lignes) + "\n")
    sortie = []
    assert jn.cmd_rejeu(str(tmp_path), journal=sortie.append) in (0, 1)
    assert sortie and jn.cmd_rejeu(str(tmp_path / "vide"), journal=sortie.append) == 1
