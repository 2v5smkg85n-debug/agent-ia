# -*- coding: utf-8 -*-
"""Tests hors ligne du 25/12/2026 : l'equipe des 55 regleurs de hausse_hebdo, le classement quotidien, le chemin
« carnet confirme -> essai dans le bot a blanc » (lance par l'utilisateur seulement), les carnets qui ne peuvent rien
apprendre, le regime du bitcoin note par le banc, et l'installateur. Aucun appel reseau : bougies simulees."""
import hashlib
import json
import math
import os
import random
import socket
import subprocess
import sys
import time

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

import agents_mille as A  # noqa: E402
import agents_mille_calculs as K  # noqa: E402
import agents_mille_hebdo as H  # noqa: E402
import agents_mille_metiers as MT  # noqa: E402
import essai_papier as E  # noqa: E402
import installer_equipe_hebdo as INST  # noqa: E402
import strategies_tendance as st  # noqa: E402

FIN = 1796500000 - 1796500000 % 86400          # 5 decembre 2026, minuit UTC
JOUR = 86400
IDS = list(range(520, 572)) + [589, 590, 591]
# empreinte des 945 metiers qui ne devaient pas bouger (numero, code), relevee avant la reaffectation
AUTRES = "230aaa0c8d19dfb4065bc5c30b2e1ac8cd99c7d3b5a57eee1a7fffc32a92b19b"


@pytest.fixture(autouse=True)
def _reseau_coupe(monkeypatch):
    def refus(*a, **k):
        raise AssertionError("appel reseau interdit dans les tests")
    monkeypatch.setattr(socket.socket, "connect", refus)
    monkeypatch.setattr(socket, "create_connection", refus)
    monkeypatch.delenv("AGENTS_TELEGRAM", raising=False)
    monkeypatch.delenv("AGENTS_TELEGRAM_CARNETS", raising=False)
    E._oublier()
    E._MEM.pop("compte", None)


@pytest.fixture()
def etat(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "ETAT", str(tmp_path / "agents_mille_etat"))
    monkeypatch.setattr(A, "RACINE", str(tmp_path))
    return tmp_path


def marche(graine, derive=0.0, n=12, jours=420, vol=0.03, coupe=None):
    """Bougies journalieres au hasard pour les n premieres cryptos (bitcoin compris). coupe : nombre de jours gardes."""
    r = random.Random(graine)
    series = {}
    for k, (sym, _) in enumerate(MT.PAIRES[:n]):
        p, L = 100.0, []
        for i in range(jours):
            o = p
            p *= math.exp(r.gauss(derive * (1 + 0.3 * math.sin(i / 40.0 + k)), vol))
            L.append([FIN - (jours - i) * JOUR, o, max(o, p) * (1 + abs(r.gauss(0, vol / 3))), min(o, p) * (1 - abs(r.gauss(0, vol / 3))), p,
                      abs(r.gauss(1000, 300)) + 1])
        series[(sym, 1440)] = K.Serie(sym, 1440, L[:coupe] if coupe else L)
    return MT.Marche(series)


@pytest.fixture(scope="module")
def M():
    return marche(3, derive=0.002)


def _hebdo():
    return [a for a in MT.catalogue() if a["type"] == "hebdo"]


def _agent(numero):
    return MT.catalogue()[numero - 1]


# ------------------------------------------------------------------ 1. l'equipe
def test_toujours_mille_metiers_differents_et_55_regleurs_a_leur_place():
    c = MT.catalogue()
    assert len(c) == 1000 and [a["id"] for a in c] == list(range(1, 1001))
    for champ in ("code", "intitule", "question"):
        assert len({a[champ] for a in c}) == 1000, champ
    h = _hebdo()
    assert [a["id"] for a in h] == IDS and all(a["famille"] == "risque" for a in h)
    assert MT.EFFECTIFS["risque"] == 100 == sum(1 for a in c if a["famille"] == "risque")
    assert all(a["intitule"].startswith("Régleur de hausse_hebdo : ") and a["question"].endswith("?") for a in h)
    autres = sorted((a["id"], a["code"]) for a in c if a["id"] not in IDS)
    assert hashlib.sha256(json.dumps(autres).encode()).hexdigest() == AUTRES          # les 945 autres n'ont pas bouge
    assert {a["p"]["mode"] for a in h} == {"gain", "compare", "paire", "touche"}
    assert all(a["nature"] == ("entree" if a["p"]["mode"] == "gain" else "constat") for a in h)


def test_la_regle_de_reference_est_celle_du_bot(monkeypatch):
    r = MT.HEBDO_REF
    assert (r["L"], r["atr_n"], r["k"], r["sl_min"], r["sl_max"], r["pause"]) == (28, 14, 2.0, 3.0, 30.0, 7)
    code = open(os.path.join(RACINE, "strategies_tendance.py"), encoding="utf-8").read()
    for ligne in ('_env("HAUSSE_HEBDO_JOURS", "28")', '_env("HAUSSE_HEBDO_ATR_J", "14")', '_env("HAUSSE_HEBDO_ATR_MULT", "2.0")',
                  '_env("HAUSSE_HEBDO_SL_MIN", "3.0")', '_env("HAUSSE_HEBDO_SL_MAX", "30.0")', '_env("HAUSSE_HEBDO_PAUSE_J", "7")',
                  '_env("TENDANCE_BARRIERE_H", "168")', '_env("TENDANCE_EMA_JOURS", "84")',
                  '_env("HAUSSE_HEBDO_BARRIERE_H", str(BARRIERE_H))'):
        assert ligne in code, ligne
    assert r["h"] * 24 == 168 and MT.HEBDO_EMA_J == 84 == E.EMA_J
    assert K.FRAIS_K_MARCHE == pytest.approx(1.6) and K.FRAIS_PAPIER == pytest.approx(0.2)


def test_le_stop_des_agents_est_le_stop_du_bot(M, monkeypatch):
    for nom, val in (("HEBDO_ATR_J", 14), ("HEBDO_ATR_MULT", 2.0), ("HEBDO_SL_MIN", 3.0), ("HEBDO_SL_MAX", 30.0)):
        monkeypatch.setattr(st, nom, val)
    S = M.serie(MT.PAIRES[1][0], 1440)
    for i in (40, 133, 300, len(S) - 1):
        assert MT._hebdo_stop(S, i, MT._hebdo_reglage(None)) == st._stop_large_pct(S.c, S.h, S.l, i)
    assert MT._hebdo_stop(S, 5, MT._hebdo_reglage(None)) is None and MT._hebdo_stop(S, 100, MT._hebdo_reglage({"k": None})) > 1e6


def test_un_achat_a_la_fois_et_un_essai_par_crypto_par_sept_jours(M):
    for v in ({}, {"h": 14}, {"h": 3}):
        v = MT._hebdo_reglage(v)
        chaine = MT._hebdo_chaine(M, v)
        assert len(chaine) > 100
        dernier = {}
        for S, i, r, _avant in chaine:
            assert i in set(MT._hebdo_signaux(S, v["L"]))                  # un vrai « oui » de la regle, a la cloture du jour i
            assert S.c[i] > S.c[i - v["L"]]
            if S.sym in dernier:
                assert i - dernier[S.sym] >= max(v["pause"], 1)            # jamais deux essais en moins de 7 jours
            dernier[S.sym] = i
            assert 1 <= r[3] <= v["h"]                                     # jours tenus


def test_rien_ne_regarde_apres_la_cloture_du_jour_du_signal():
    """Les conditions d'un jour donnent la meme reponse quand on efface tout ce qui vient apres ce jour."""
    complet = marche(5, derive=0.001, jours=400)
    filtres = [{"btc": "haut"}, {"btc_var": "hausse"}, {"largeur": [50, None]}, {"force": [10, 25]}, {"rang": 3}, {"court": "hausse"},
               {"stop": [0, 8]}, {"volume": "fort"}, {"propre": "haut"}, {"btc": "bas", "propre": "haut"}]
    v = MT._hebdo_reglage(None)
    for jour in (200, 287, 350):
        tronque = marche(5, derive=0.001, jours=400, coupe=jour + 1)
        for sym, _ in MT.PAIRES[:12]:
            S, T = complet.serie(sym, 1440), tronque.serie(sym, 1440)
            assert T.t[-1] == S.t[jour]
            for f in filtres:
                assert MT._hebdo_filtre(complet, S, jour, f, v) == MT._hebdo_filtre(tronque, T, jour, f, v), (sym, jour, f)
            assert MT._hebdo_stop(S, jour, v) == MT._hebdo_stop(T, jour, v)
        t = complet.serie(MT.BTC, 1440).t[jour]
        assert H.classer(complet, t) == H.classer(tronque, t)


def test_les_quatre_sortes_de_mesure(M):
    J = MT.Journal()
    exacte = MT.mesurer(_agent(529), M, J)                     # la regle exacte du bot
    assert exacte["unite"] == "%" and exacte["fk"] == K.FRAIS_K_MARCHE and exacte["fp"] == K.FRAIS_PAPIER
    assert exacte["horizon_s"] == 7 * JOUR and exacte["bloc_s"] == 7 * JOUR and exacte["itv"] == 1440 and exacte["reserve"]
    assert len(exacte["cas"]) == len(MT._hebdo_chaine(M, MT._hebdo_reglage(None)))
    haut, bas = MT.mesurer(_agent(522), M, J), MT.mesurer(_agent(520), M, J)
    assert haut["cas"] and bas["cas"] and len(haut["cas"]) + len(bas["cas"]) <= len(exacte["cas"])
    assert not {(c[0], c[2]) for c in haut["cas"]} & {(c[0], c[2]) for c in bas["cas"]}      # deux regimes, jamais le meme cas
    touche = MT.mesurer(_agent(549), M, J)                     # frequence du stop du bot
    assert touche["unite"] == "part" and {c[1] for c in touche["cas"]} <= {0.0, 1.0} and len(touche["cas"]) == len(exacte["cas"])
    serre, large = MT.mesurer(_agent(547), M, J), MT.mesurer(_agent(550), M, J)
    assert sum(c[1] for c in serre["cas"]) >= sum(c[1] for c in touche["cas"]) >= sum(c[1] for c in large["cas"])
    paire = MT.mesurer(_agent(534), M, J)                      # revente a 14 jours au lieu de 7, memes achats
    assert paire["unite"] == "%" and paire["cas"] and paire["horizon_s"] == 14 * JOUR and "règle du bot" in paire["detail"]
    compare = MT.mesurer(_agent(524), M, J)
    assert compare["cas"] and compare["temoins"]
    for numero in IDS:                                         # aucun regleur ne tombe
        m = MT.mesurer(_agent(numero), M, J)
        assert isinstance(m["cas"], list) and m.get("itv") == 1440, numero
        A.juger(m)


# ------------------------------------------------------------------ 2. le classement quotidien
def _portefeuille(racine, positions=(), historique=(), partiels=()):
    with open(os.path.join(str(racine), "paper_trading.json"), "w", encoding="utf-8") as f:
        json.dump({"positions": list(positions), "historique": list(historique), "trades_fermes": list(partiels) + list(historique)}, f)


def test_classement_note_une_fois_par_jour_sans_aucun_droit(etat, M):
    now = FIN + 3600
    assert H.noter(M, now) == H.RECUL_J and H.noter(M, now) == 0                 # le premier passage reconstitue, le second n'ajoute rien
    lignes = H.lire()
    assert len(lignes) == H.RECUL_J and lignes[-1]["t"] == FIN - JOUR and [x["t"] for x in lignes] == sorted(x["t"] for x in lignes)
    assert lignes[-1]["reconstitue"] is False and lignes[0]["reconstitue"] is True
    d = H.lire_dernier()
    assert d["droit_ouverture"] is False and d["jour"] == time.strftime("%Y-%m-%d", time.gmtime(FIN - JOUR))
    c = d["candidats"]
    assert c and [x["rang"] for x in c] == list(range(1, len(c) + 1)) and [x["hausse"] for x in c] == sorted((x["hausse"] for x in c), reverse=True)
    assert all(x["hausse"] > 0 and 3.0 <= x["stop"] <= 30.0 and x["source"] == "32" for x in c)
    assert d["btc"] in ("haut", "bas") and 0 <= d["largeur"] <= 100 and d["suivies"] == 12
    for x in c:                                                                  # chaque candidat est un vrai « oui » de la regle
        S = M.serie(x["sym"], 1440)
        assert len(S) - 1 in set(MT._hebdo_signaux(S, 28))
    assert sorted(os.listdir(str(etat))) == ["agents_mille_etat"]                # rien n'est ecrit hors du dossier des agents
    assert sorted(os.listdir(A.ETAT)) == ["classement_hebdo.json", "classement_hebdo.jsonl"]
    code = open(os.path.join(RACINE, "agents_mille_hebdo.py"), encoding="utf-8").read()
    for interdit in ("paper_trading.py", "import paper_trading", "import porte_entree", "kraken_reel", "requests", "urllib", "open(chemin, \"w\"",
                     "essai_papier.json"):
        assert interdit not in code, interdit


def test_classement_compare_a_ce_que_le_bot_a_pris(etat, M, capsys):
    H.noter(M, FIN + 3600)
    d = H.lire()[-3]                                                             # classement connu trois jours avant la fin
    premier, dernier = d["candidats"][0], d["candidats"][-1]
    hors = next(s for s, _ in MT.PAIRES[:12] if s not in {x["sym"] for x in d["candidats"]}) if len(d["candidats"]) < 12 else None
    ouverture = time.strftime("%Y-%m-%d %H:%M", time.localtime(d["t"] + JOUR + 5 * 3600))        # le lendemain a 5 h : dernier jour ferme = d
    base = {"strategie": "hausse_hebdo", "date_ouverture": ouverture}
    _portefeuille(etat, positions=[dict(base, symbole=premier["sym"])],
                  historique=[dict(base, symbole=dernier["sym"], gain_eur=-0.4, variation_pct=-3.0),
                              {"strategie": "tsmom", "symbole": "BTCUSDT", "date_ouverture": ouverture, "gain_eur": 9.0}]
                  + ([dict(base, symbole=hors, gain_eur=0.2, variation_pct=1.0)] if hors else []),
                  partiels=[dict(base, symbole=dernier["sym"], gain_eur=0.3)])
    essais = {e["sym"]: e for e in H.comparer(str(etat))}
    assert "BTCUSDT" not in essais or premier["sym"] == "BTCUSDT" or dernier["sym"] == "BTCUSDT"   # seuls les essais hausse_hebdo
    assert essais[premier["sym"]]["rang"] == 1 and essais[premier["sym"]]["ouverte"] is True
    assert essais[dernier["sym"]]["rang"] == len(d["candidats"]) and essais[dernier["sym"]]["jour"] == d["jour"]
    assert essais[dernier["sym"]]["gain_eur"] == pytest.approx(-0.1)             # vente partielle + fermeture, comme places_hebdo
    if hors:
        assert essais[hors]["rang"] is None and essais[hors]["note"] is True
    assert A.main(["agents_mille.py", "classement"]) in (0, None)
    sortie = capsys.readouterr().out.replace("\n", " ")
    assert "sans aucun droit d'ouvrir" in sortie and "rang 1 sur" in sortie and "encore ouverte" in sortie and "ne promet aucun" in sortie
    assert any("CLASSEMENT DU JOUR" in x for x in H.lignes_du_jour())


def test_tiers_du_classement_avec_la_regle_exacte_du_bot(etat):
    grand = marche(8, derive=0.004, n=24, jours=300)
    H.noter(grand, FIN + 3600)
    lignes = H.lire()
    t = H.tiers(grand, lignes)
    assert t and 1 <= t["jours"] <= H.RECUL_J - 7 and all(isinstance(t[k], float) for k in ("haut", "milieu", "bas"))
    assert H.resultats(grand, lignes[-1]) == {}                                  # 7 jours pas encore ecoules : rien n'est juge
    ligne = lignes[0]
    res = H.resultats(grand, ligne)
    ref = MT._hebdo_reglage(None)
    for sym, net in res.items():
        S = grand.serie(sym, 1440)
        i = grand.index(sym, 1440)[ligne["t"]]
        assert net == pytest.approx(MT._hebdo_jouer(S, i, ref)[0] - K.FRAIS_PAPIER)


def test_le_tour_note_le_classement_et_une_panne_ne_le_gene_pas(etat, monkeypatch):
    petit = marche(4, derive=0.001, n=3, jours=200)
    A.tour(petit, MT.Journal(), maintenant=FIN + 3600)
    assert len(H.lire()) == H.RECUL_J and "CLASSEMENT DU JOUR" in A.rapport(maintenant=FIN + 3600)
    monkeypatch.setattr(H, "noter", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("panne")))
    assert A.tour(petit, MT.Journal(), maintenant=FIN + 7200)["verdicts"]        # le tour va au bout
    monkeypatch.setenv("AGENTS_CLASSEMENT", "0")
    assert A.tour(petit, MT.Journal(), maintenant=FIN + 9000)["verdicts"]


# ------------------------------------------------------------------ 4. les carnets qui ne peuvent rien apprendre
def test_un_presque_oui_muet_est_range_et_les_autres_non(etat):
    pc = {a["code"]: a for a in MT.catalogue()}
    ag = _agent(530)
    now = 1797000000.0

    def carnet(**plus):
        c = A._carnet_neuf(ag, now, promis=0.5, genre="presque")
        c.update({"tenue_s": 14 * JOUR, "rythme_j": 2.0})
        c.update(plus)
        return c
    c = carnet()
    assert A._carnet_muet(c, now + 20 * JOUR) is None                            # 14 jours de tenue + 14 jours de patience
    assert "aucun cas possible avant" in A._texte_carnet(c, now + 5 * JOUR) and "tient 14 jours" in A._texte_carnet(c, now + 5 * JOUR)
    assert "aucun cas nouveau depuis" in A._texte_carnet(c, now + 20 * JOUR)
    assert "aucun cas nouveau en 28 jours" in A._carnet_muet(c, now + 28 * JOUR + 1)
    assert A._carnet_muet(carnet(n=3), now + 99 * JOUR) is None                  # il apprend : on le garde
    assert A._carnet_muet(carnet(genre="oui", oui=True), now + 99 * JOUR) is None
    assert A._carnet_muet(carnet(oui=True), now + 99 * JOUR) is None
    sans = carnet()
    del sans["tenue_s"]
    assert A._carnet_muet(sans, now + 99 * JOUR) is None                         # tenue pas encore notee : jamais range par cette regle
    lent = carnet(rythme_j=0.01)                                                 # 20 cas demanderaient 2 000 jours
    assert "trop lent" in A._carnet_muet(lent, now) and "2000 jours" in A._carnet_muet(lent, now)
    carnets = {ag["code"]: carnet(), _agent(531)["code"]: carnet(n=2), _agent(532)["code"]: lent}
    assert A._ranger_carnets(carnets, pc, now + 10 * JOUR)[0]["code"] == _agent(532)["code"]
    sortis = A._ranger_carnets(carnets, pc, now + 30 * JOUR)
    assert [x["code"] for x in sortis] == [ag["code"]] and list(carnets) == [_agent(531)["code"]]
    assert len(A.lire_carnets_fermes()) == 2 and all("id" in x and x["raison"] for x in A.lire_carnets_fermes())   # ranges, pas jetes


def test_la_tenue_et_le_rythme_sont_notes_et_un_carnet_trop_lent_n_est_pas_ouvert(etat, M):
    ag = _agent(530)
    m = MT.mesurer(ag, M, MT.Journal())
    s = A.juger(m)
    assert s["rythme_j"] == pytest.approx(len(m["cas"]) / ((m["periode"][1] - m["periode"][0]) / JOUR), abs=1e-3)
    c = A._carnet_neuf(ag, FIN - 60 * JOUR, genre="presque")
    A._avancer_carnet(c, m, s, FIN)
    assert c["tenue_s"] == 14 * JOUR and c["rythme_j"] == s["rythme_j"]
    achats = [a for a in MT.catalogue() if a["nature"] == "entree" and a["type"] != "bureau"][:3]
    v = {"verdict": A.NON, "avec_frais": True, "unite": "%", "effet": 0.5, "eff_dec": 0.4, "eff_val": 0.6, "p_val": 0.01, "ecart_temoin": 0.2}
    verdicts = {a["code"]: dict(v) for a in achats}
    stats = {achats[0]["code"]: {"base": 0.0, "rythme_j": 0.02}, achats[1]["code"]: {"base": 0.0, "rythme_j": 1.5}, achats[2]["code"]: {"base": 0.0}}
    ouverts = A._ouvrir_presque({}, verdicts, stats, {a["code"]: a for a in MT.catalogue()}, 1797000000.0)
    assert sorted(ouverts) == sorted([achats[1]["code"], achats[2]["code"]])     # 20 cas en 1 000 jours : pas de carnet


# ------------------------------------------------------------------ 3. du carnet confirme a l'essai
def test_le_message_d_un_carnet_confirme_donne_la_commande_d_essai(etat, monkeypatch):
    pc = {a["code"]: a for a in MT.catalogue()}
    appels = []
    monkeypatch.setattr(A, "_telegram", lambda texte: appels.append(texte))
    monkeypatch.setenv("AGENTS_TELEGRAM_CARNETS", "1")
    regleur, autre = _agent(534), MT.catalogue()[0]
    for ag in (regleur, autre):
        c = dict(A._carnet_neuf(ag, 1797000000.0, promis=1.2), n=70, jours=30, effet=0.9, statut=A.CARNET_CONFIRME)
        A._annoncer_carnets([(ag["code"], A.CARNET_COURS, A.CARNET_CONFIRME, c)], pc)
    assert len(appels) == 2 and "python3 essai_papier.py lancer 534" in appels[0] and "toi seul" in appels[0]
    assert "essai_papier" not in appels[1] and all("aucun ordre" in x for x in appels)
    c = dict(A._carnet_neuf(regleur, 1797000000.0, promis=1.2), n=70, jours=30, effet=-0.9, statut=A.CARNET_CONTREDIT)
    A._annoncer_carnets([(regleur["code"], A.CARNET_COURS, A.CARNET_CONTREDIT, c)], pc)
    assert "essai_papier" not in appels[2]                                       # un carnet contredit ne propose rien
    # la commande n'est proposee que pour une regle que le bot a blanc sait essayer (meme avis qu'essai_papier.plan)
    for ag in _hebdo():
        assert A._essayable(ag) == ("impossible" not in E.plan(ag)), ag["id"]
    assert not A._essayable(MT.catalogue()[0])
    sans_stop = _agent(540)
    c = dict(A._carnet_neuf(sans_stop, 1797000000.0, promis=0.4), n=70, jours=30, effet=0.4, statut=A.CARNET_CONFIRME)
    A._annoncer_carnets([(sans_stop["code"], A.CARNET_COURS, A.CARNET_CONFIRME, c)], pc)
    assert "essai_papier" not in appels[3] and "confirmé" in appels[3]


def test_ce_qui_est_essayable_et_ce_qui_ne_l_est_pas():
    plans = {a["id"]: E.plan(a) for a in _hebdo()}
    assert sum(1 for p in plans.values() if "impossible" not in p) == 42
    assert "sécurité" in plans[540]["impossible"]                                # sans aucun stop : refuse
    for numero in (545, 546, 551, 552, 553, 554):
        assert "ne sait pas faire" in plans[numero]["impossible"]
    for numero in (547, 548, 549, 550):
        assert "constat" in plans[numero]["impossible"]
    assert "rien à changer" in plans[529]["impossible"] and "après un stop" in plans[591]["impossible"]
    assert plans[534] == {"env": {"HAUSSE_HEBDO_BARRIERE_H": "336"}, "filtre": {}, "inverse": False}
    assert plans[538]["env"] == {"HAUSSE_HEBDO_ATR_MULT": "3"} and plans[543]["env"] == {"HAUSSE_HEBDO_SL_MAX": "20"}
    assert plans[568]["env"] == {"HAUSSE_HEBDO_JOURS": "14"} and plans[544]["env"] == {"HAUSSE_HEBDO_ATR_J": "28"}
    assert plans[522] == {"env": {}, "filtre": {"btc": "haut"}, "inverse": False}
    assert plans[524] == {"env": {}, "filtre": {"btc": "bas"}, "inverse": True}   # le groupe mesure fait moins bien : on l'evite
    assert plans[523]["env"] and plans[523]["filtre"]
    assert "impossible" in E.plan(MT.catalogue()[0]) and "impossible" in E.plan({"type": "hebdo", "p": {"mode": "gain", "v": {"k": 9}}})
    env = {cle for p in plans.values() for cle in p.get("env", {})}
    assert env <= {x[0] for x in E.REGLAGES.values()} and all(k.startswith("HAUSSE_HEBDO_") for k in env)
    assert "achat seulement si" in E.decrire(plans[522]) and "pas d'achat quand" in E.decrire(plans[524]) and "14 jours" in E.decrire(plans[534])


def _bougies(clotures, volume=10.0, amplitude=0.03, age_j=1.2, volumes=None):
    n = len(clotures)
    fin = (int(time.time()) // JOUR) * JOUR - JOUR                               # debut de la derniere bougie journaliere fermee
    return [{"temps": fin - (n - 1 - k) * JOUR, "ouverture": x, "haut": x * (1 + amplitude), "bas": x * (1 - amplitude), "cloture": x,
             "volume": (volumes[k] if volumes else volume)} for k, x in enumerate(clotures)]


HAUSSE = [100.0 * 1.004 ** k for k in range(150)]            # +11,8 % sur 28 jours
BAISSE = [300.0 * 0.996 ** k for k in range(150)]


def _bot(tmp_path, monkeypatch, btc=HAUSSE, autres=None):
    """Le module d'essai et la strategie du bot dans un dossier vide, avec des bougies simulees."""
    for nom in ("FICHIER", "COMPTE", "ANCIENS", "ENV", "PORTEFEUILLE"):
        monkeypatch.setattr(E, nom, str(tmp_path / os.path.basename(getattr(E, nom))))
    monkeypatch.setattr(E, "RACINE", str(tmp_path))
    monkeypatch.setenv("SANS_REDEMARRAGE", "1")
    monkeypatch.setenv("AGENTS_ETAT", str(tmp_path / "agents_mille_etat"))
    donnees = dict(autres or {})
    donnees["BTCUSDT"] = _bougies(btc)
    monkeypatch.setattr(st, "_bougies", lambda sym, intervalle, n: donnees.get(sym, []) if intervalle == "1d" else [])
    monkeypatch.setattr(st, "_essai_recent", lambda sym, maintenant=None: None)
    for nom, val in (("HEBDO_JOURS", 28), ("HEBDO_ATR_J", 14), ("HEBDO_ATR_MULT", 2.0), ("HEBDO_SL_MIN", 3.0), ("HEBDO_SL_MAX", 30.0)):
        monkeypatch.setattr(st, nom, val)
    E._oublier()
    return donnees


def _essai(filtre, inverse=False, univers=(), **plus):
    e = {"actif": True, "id": 522, "intitule": "essai de test", "lance": 1797000000, "filtre": filtre, "inverse": inverse,
         "univers": list(univers), "env": {}}
    e.update(plus)
    E._ecrire_json(E.FICHIER, e)
    E._oublier()
    return e


def test_sans_essai_le_bot_fait_comme_aujourd_hui(tmp_path, monkeypatch):
    _bot(tmp_path, monkeypatch)
    b = _bougies(HAUSSE)
    assert E.refus("XUSDT", b, 11.8, 12.0) is None and st.hausse_hebdo("XUSDT", b1d=b)["signal"] is True
    assert not os.path.exists(E.COMPTE)
    _essai({"btc": "haut"}, actif=False)                                         # un essai arrete ne joue plus
    assert E.refus("XUSDT", b, 11.8, 12.0) is None
    E._ecrire_json(E.FICHIER, ["n'importe quoi"])
    E._oublier()
    assert E.refus("XUSDT", b, 11.8, 12.0) is None and E.refus(None, None, None, None) is None      # ne leve jamais
    monkeypatch.setattr(E, "lire", lambda: (_ for _ in ()).throw(RuntimeError("panne")))
    assert st.hausse_hebdo("XUSDT", b1d=b)["signal"] is True                     # une panne de l'essai ne bloque rien


def test_une_condition_ne_peut_que_refuser(tmp_path, monkeypatch):
    _bot(tmp_path, monkeypatch, btc=BAISSE)
    b = _bougies(HAUSSE)
    _essai({"btc": "haut"})
    r = st.hausse_hebdo("XUSDT", b1d=b)
    assert r["signal"] is False and r["raison"].startswith("essai papier n° 522 : achat seulement si") and r["sl_pct"] and r["r_pct"] > 0
    assert st.hausse_hebdo("YUSDT", b1d=_bougies(BAISSE))["raison"].startswith("rendement 28 j")     # une crypto en baisse reste refusee par la regle
    compte = json.load(open(E.COMPTE))
    assert list(compte["refus"]) == ["XUSDT|" + time.strftime("%Y-%m-%d", time.gmtime(b[-1]["temps"]))] and not compte["passes"]
    st.hausse_hebdo("XUSDT", b1d=b)
    assert len(json.load(open(E.COMPTE))["refus"]) == 1                          # compte une fois par crypto et par jour
    _essai({"btc": "bas"})
    assert st.hausse_hebdo("XUSDT", b1d=b)["signal"] is True
    _essai({"btc": "bas"}, inverse=True)                                         # « pas d'achat quand le bitcoin est sous sa moyenne »
    r = st.hausse_hebdo("XUSDT", b1d=b)
    assert r["signal"] is False and "pas d'achat quand" in r["raison"]
    # la condition n'ajoute jamais d'entree et ne change ni le stop ni la hausse mesuree
    _essai({"btc": "bas"})
    avec = st.hausse_hebdo("XUSDT", b1d=b)
    os.remove(E.FICHIER)
    E._oublier()
    sans = st.hausse_hebdo("XUSDT", b1d=b)
    assert avec == sans and sans["signal"] is True


def test_condition_incalculable_le_bot_fait_comme_aujourd_hui(tmp_path, monkeypatch):
    _bot(tmp_path, monkeypatch, btc=HAUSSE[:40])                                 # trop peu de bougies du bitcoin pour sa moyenne de 84 jours
    b = _bougies(HAUSSE)
    _essai({"btc": "haut"})
    assert st.hausse_hebdo("XUSDT", b1d=b)["signal"] is True
    assert len(json.load(open(E.COMPTE))["inconnus"]) == 1
    _essai({"largeur": [75, None]}, univers=["AUSDT", "BUSDT"])                  # moins de 10 cryptos lisibles : largeur inconnue
    assert st.hausse_hebdo("XUSDT", b1d=b)["signal"] is True
    _essai({"propre": "haut"})
    assert st.hausse_hebdo("XUSDT", b1d=_bougies(HAUSSE[:60]))["signal"] is True  # moyenne de 84 jours de la crypto incalculable


def test_chaque_condition_lue_par_le_bot(tmp_path, monkeypatch):
    syms = ["C%02dUSDT" % k for k in range(12)]
    autres = {s: _bougies(HAUSSE if k < 9 else BAISSE) for k, s in enumerate(syms)}          # 9 cryptos sur 12 en hausse : 75 %
    autres[syms[0]] = _bougies([100.0 * 1.02 ** k for k in range(150)])                      # la plus forte
    _bot(tmp_path, monkeypatch, btc=HAUSSE, autres=autres)
    b = _bougies(HAUSSE)

    def dit(f, bougies=b, r=11.8, sl=12.0, sym="C05USDT"):
        E._oublier()
        return E.condition(f, sym, bougies, r, sl, syms, st)
    assert dit({"btc": "haut"}) is True and dit({"btc": "bas"}) is False and dit({"btc_var": "hausse"}) is True and dit({"btc_var": "baisse"}) is False
    assert dit({"force": [10, 25]}) is True and dit({"force": [25, 50]}) is False and dit({"force": [50, None]}, r=80.0) is True
    assert dit({"stop": [0, 8]}) is False and dit({"stop": [0, 8]}, sl=6.0) is True and dit({"stop": [15, None]}, sl=15.0) is True
    assert dit({"court": "hausse"}) is True and dit({"court": "hausse"}, bougies=_bougies(HAUSSE[:140] + [150.0] * 10)) is False
    fort = _bougies(HAUSSE, volumes=[10.0] * 143 + [30.0] * 7)
    assert dit({"volume": "fort"}, bougies=fort) is True and dit({"volume": "fort"}) is False and dit({"volume": "faible"}, bougies=fort) is False
    assert dit({"propre": "haut"}) is True and dit({"propre": "bas"}) is False
    assert dit({"largeur": [75, None]}) is True and dit({"largeur": [0, 50]}) is False and dit({"largeur": [50, 75]}) is False
    assert dit({"rang": 3}, r=11.9) is True                                      # une seule crypto fait mieux que +11,9 % : rang 2
    assert dit({"rang": 1}, r=11.9) is False and dit({"rang": 1}, r=999.0, sym=syms[0]) is True
    assert dit({"rang": 3}, r=11.0) is False                                     # huit cryptos font mieux que +11 %
    assert dit({"btc": "haut", "force": [25, 50]}) is False and dit({"btc": "haut", "force": [10, 25]}) is True
    assert dit({"btc": "haut"}, bougies=_bougies(HAUSSE[:20])) is None


def _agents_factices(tmp_path, statut=None, numero=534):
    d = tmp_path / "agents_mille_etat"
    d.mkdir(exist_ok=True)
    ag = _agent(numero)
    carnets = {} if statut is None else {ag["code"]: dict(A._carnet_neuf(ag, 1797000000.0, promis=1.0), n=70, statut=statut)}
    (d / "carnets.json").write_text(json.dumps(carnets), encoding="utf-8")
    (d / "verdicts.json").write_text(json.dumps({"verdicts": {ag["code"]: {"verdict": "oui"}}}), encoding="utf-8")


def test_lancer_exige_un_carnet_confirme_et_arreter_remet_les_reglages(tmp_path, monkeypatch, capsys):
    _bot(tmp_path, monkeypatch)
    env = "TELEGRAM_TOKEN=secret\nHAUSSE_HEBDO_SL_MIN=3.0\n# commentaire\nHEBDO_PLACES=20\n"
    (tmp_path / ".env").write_text(env, encoding="utf-8")
    _agents_factices(tmp_path, statut="en cours")
    assert E.cmd_lancer(["534"], dire=lambda x: None) == 1 and not os.path.exists(E.FICHIER)        # pas confirme : rien
    assert (tmp_path / ".env").read_text(encoding="utf-8") == env
    assert E.cmd_lancer(["540", "sans-preuve"], dire=lambda x: None) == 1                             # sans stop : jamais
    assert E.cmd_lancer(["12", "sans-preuve"], dire=lambda x: None) == 1 and E.cmd_lancer([], dire=lambda x: None) == 1
    assert not os.path.exists(E.FICHIER) and (tmp_path / ".env").read_text(encoding="utf-8") == env
    _agents_factices(tmp_path, statut="confirmé")
    dits = []
    assert E.cmd_lancer(["534"], dire=dits.append) == 0
    e = json.load(open(E.FICHIER))
    assert e["actif"] and e["id"] == 534 and e["env"] == {"HAUSSE_HEBDO_BARRIERE_H": "336"} and e["env_avant"] == {"HAUSSE_HEBDO_BARRIERE_H": None}
    assert e["sans_preuve"] is False and e["filtre"] == {} and "utilisateur" in e["lance_par"]
    assert (tmp_path / ".env").read_text(encoding="utf-8") == env + "HAUSSE_HEBDO_BARRIERE_H=336\n"   # une ligne ajoutee, rien d'autre
    assert any("ne promet aucun gain" in x for x in dits) and not any("secret" in x for x in dits)
    assert E.cmd_lancer(["538", "sans-preuve"], dire=dits.append) == 1 and any("Un seul à la fois" in x for x in dits)
    assert E.refus("XUSDT", _bougies(HAUSSE), 11.8, 12.0) is None                # un essai de reglage ne refuse rien
    assert E.cmd_etat(dire=dits.append) == 0 and E.cmd_bilan(dire=dits.append) == 0
    assert E.cmd_arreter(dire=dits.append) == 0
    assert (tmp_path / ".env").read_text(encoding="utf-8") == env and json.load(open(E.FICHIER))["actif"] is False
    assert len(open(E.ANCIENS).read().splitlines()) == 1 and E.cmd_arreter(dire=dits.append) == 0
    # une ligne deja presente retrouve sa valeur d'avant ; sans preuve : dit en clair
    _agents_factices(tmp_path, statut=None, numero=541)
    assert E.cmd_lancer(["541", "sans-preuve"], dire=dits.append) == 0
    assert "HAUSSE_HEBDO_SL_MIN=5\n" in (tmp_path / ".env").read_text(encoding="utf-8")
    assert json.load(open(E.FICHIER))["sans_preuve"] is True
    E.cmd_etat(dire=dits.append)
    assert any("SANS PREUVE" in x for x in dits)
    assert E.cmd_arreter(dire=dits.append) == 0 and (tmp_path / ".env").read_text(encoding="utf-8") == env


def test_essai_de_condition_sans_toucher_a_env_et_bilan(tmp_path, monkeypatch):
    _bot(tmp_path, monkeypatch, btc=BAISSE)
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")
    _agents_factices(tmp_path, statut="confirmé", numero=522)
    dits = []
    assert E.cmd_lancer(["522"], dire=dits.append) == 0
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "A=1\n" and any("Aucune relance" in x for x in dits)
    b = _bougies(HAUSSE)
    assert st.hausse_hebdo("XUSDT", b1d=b)["signal"] is False
    lance = json.load(open(E.FICHIER))["lance"]
    avant = time.strftime("%Y-%m-%d %H:%M", time.localtime(lance - 5 * JOUR))
    apres = time.strftime("%Y-%m-%d %H:%M", time.localtime(lance))
    h = {"strategie": "hausse_hebdo"}
    with open(E.PORTEFEUILLE, "w", encoding="utf-8") as f:
        json.dump({"positions": [dict(h, symbole="AUSDT", date_ouverture=apres)],
                   "historique": [dict(h, symbole="BUSDT", date_ouverture=avant, gain_eur=1.5), dict(h, symbole="CUSDT", date_ouverture=avant, gain_eur=-0.5),
                                  {"strategie": "tsmom", "symbole": "DUSDT", "date_ouverture": avant, "gain_eur": 50.0}],
                   "trades_fermes": [dict(h, symbole="BUSDT", date_ouverture=avant, gain_eur=1.5), dict(h, symbole="CUSDT", date_ouverture=avant, gain_eur=-0.5)]}, f)
    dits.clear()
    assert E.cmd_bilan(dire=dits.append) == 0
    texte = "\n".join(dits)
    assert "avant l'essai" in texte and "2 ouverture(s) ; 2 fermée(s) : 1 gagnante(s), total +1,00 EUR" in texte
    assert "pendant l'essai" in texte and "1 encore ouverte(s)" in texte and "1 refus ; 0 laissée(s) passer" in texte and "XUSDT".replace("USDT", "") in texte
    assert "ne promet aucun gain" in texte and "50,00" not in texte        # "50,00" et non "50" : une heure affichee en xx:50 faisait echouer le test
    assert E.cmd_arreter(dire=dits.append) == 0 and st.hausse_hebdo("XUSDT", b1d=b)["signal"] is True


def test_les_agents_n_ecrivent_ni_l_essai_ni_les_fichiers_du_bot():
    for nom in ("agents_mille.py", "agents_mille_metiers.py", "agents_mille_calculs.py", "agents_mille_hebdo.py"):
        code = open(os.path.join(RACINE, nom), encoding="utf-8").read()
        assert "essai_papier.json" not in code and "import essai_papier" not in code and "cmd_lancer" not in code, nom
        assert "HAUSSE_HEBDO_" not in code, nom
    code = open(os.path.join(RACINE, "essai_papier.py"), encoding="utf-8").read()
    assert "paper_trading.json" in code and 'open(PORTEFEUILLE, "w"' not in code            # le portefeuille est lu, jamais ecrit
    assert "import agents_mille" in code.split("def _refus_juges")[1] or "import agents_mille" in code.split("def _agents")[1]
    crochet = code.split("def refus(")[1].split("\ndef ")[0]
    assert "agents_mille" not in crochet and "carnets" not in crochet                         # le crochet du bot ne lit rien des agents


# ------------------------------------------------------------------ le bot : tenue propre et banc
def test_la_tenue_de_hausse_hebdo_reste_168_heures_par_defaut():
    assert st.HEBDO_BARRIERE_H == st.BARRIERE_H == 168 or os.environ.get("HAUSSE_HEBDO_BARRIERE_H") or os.environ.get("TENDANCE_BARRIERE_H")
    code = open(os.path.join(RACINE, "journal_erreurs.py"), encoding="utf-8").read()
    assert 'barriere = int(getattr(_st, "HEBDO_BARRIERE_H", _st.BARRIERE_H))' in code
    assert st.sortie({"strategie": "hausse_hebdo", "symbole": "XUSDT"}) == (False, "tenue %g jours : stop large ou barriere de temps, pas de sortie propre" % (st.HEBDO_BARRIERE_H / 24))


def test_regime_du_bitcoin_sur_bougie_fermee(tmp_path, monkeypatch):
    _bot(tmp_path, monkeypatch, btc=HAUSSE)
    assert st.regime_btc() == "haut" and E.marche_btc(st) == {"btc": "haut", "btc_var": "hausse"}
    _bot(tmp_path, monkeypatch, btc=BAISSE)
    assert st.regime_btc() == "bas" and E.marche_btc(st) == {"btc": "bas", "btc_var": "baisse"}
    en_cours = _bougies(BAISSE + [900.0])                                        # une bougie EN COURS tres haute ne compte pas
    en_cours[-1]["temps"] = time.time() - 3600
    monkeypatch.setattr(st, "_bougies", lambda sym, intervalle, n: en_cours)
    E._oublier()
    assert st.regime_btc() == "bas" and E.marche_btc(st)["btc"] == "bas"
    monkeypatch.setattr(st, "_bougies", lambda sym, intervalle, n: [])
    E._oublier()
    assert st.regime_btc() is None and E.marche_btc(st) == {"btc": None, "btc_var": None}


def test_le_banc_note_le_regime_du_bitcoin_des_cas_hausse_hebdo(tmp_path, monkeypatch):
    import banc_essai as B
    monkeypatch.setattr(B, "ETAT", str(tmp_path / "banc_essai_etat.json"))
    monkeypatch.setattr(B, "EVAL", str(tmp_path / "banc_essai_eval.jsonl"))
    monkeypatch.setattr(B, "_env", lambda nom, defaut: os.getenv(nom, defaut))
    monkeypatch.setattr(B, "_prix_hors_liste", lambda syms: {})
    monkeypatch.setattr(B, "_sl", lambda sym, signal: 1.0)
    for nom in ("BANC", "BANC_INTERVALLE_MIN", "BANC_HEURES", "BANC_MAX_OUVERTES"):
        monkeypatch.delenv(nom, raising=False)
    B._DERNIER_TIC[0] = B._DERNIER_HORS[0] = 0.0
    regime = ["bas"]
    monkeypatch.setattr(st, "regime_btc", lambda: regime[0])
    prix = {"AUSDT": 100.0, "BUSDT": 50.0}
    t0 = 1797200000.0
    hebdo = {"symbole": "AUSDT", "strategie": "hausse_hebdo", "score": 2, "sl_large": 12.0}
    autre = {"symbole": "BUSDT", "strategie": "tsmom", "score": 2}
    vus, t = {}, t0
    for k in range(400):                                                         # le banc alterne signaux et temoins
        regime[0] = "bas" if k < 200 else "haut"
        B.tic([hebdo, autre], prix, maintenant=t, dire=None)
        t += 120
    d = json.load(open(B.ETAT))
    for p in d["ouvertes"]:
        vus.setdefault(p["strategie"], set()).add(p.get("btc", "absent"))
    assert vus["hausse_hebdo"] <= {"bas", "haut"} and vus["hausse_hebdo"] and vus.get("tsmom", {"absent"}) == {"absent"}
    assert all(p.get("heures") == st.HEBDO_BARRIERE_H for p in d["ouvertes"] if p["strategie"] == "hausse_hebdo")
    monkeypatch.setattr(st, "regime_btc", lambda: (_ for _ in ()).throw(RuntimeError("panne")))
    assert B._regime_btc() is None                                               # ne leve jamais
    # le compte rendu separe les deux regimes ; les cas d'avant sont dits « non note »
    evs = [{"ts": t0 + k * 3600, "ts_fin": t0 + k * 3600 + 600000, "genre": "signal", "strategie": "hausse_hebdo", "sym": "AUSDT", "sortie": "temps",
            "brut": x, "net_papier": x - 0.2, "net_kraken": x - 1.6, "r": x / 12.0, **({"btc": b} if b else {})}
           for k, (x, b) in enumerate([(3.0, "haut")] * 6 + [(-4.0, "bas")] * 5 + [(1.0, None)] * 2)]
    B._ecrire_eval(evs)
    hb = B.bilan(maintenant=t0 + 9e6)["hebdo_btc"]
    assert hb["haut"]["n"] == 6 and hb["bas"]["n"] == 5 and hb["non_note"]["n"] == 2
    assert hb["haut"]["net_papier"] == pytest.approx(2.8) and hb["bas"]["net_papier"] == pytest.approx(-4.2)
    texte = B.rapport(maintenant=t0 + 9e6)
    assert "hausse_hebdo selon le bitcoin a l'ouverture" in texte and "bitcoin au-dessus" in texte and "bitcoin en dessous" in texte
    assert "regime non note" in texte and "ne promettent aucun gain" in texte


# ------------------------------------------------------------------ l'installateur
def _dossier_avant(tmp_path):
    """Un dossier de bot « d'avant » : les trois fichiers du bot sans les retouches, des agents d'une version plus ancienne."""
    cible = tmp_path / "bot"
    cible.mkdir(parents=True)
    for nom, blocs in INST.RETOUCHES:
        texte, e = INST.retirer(open(os.path.join(RACINE, nom), encoding="utf-8").read(), blocs)
        assert e == "retire", (nom, e)
        (cible / nom).write_text(texte, encoding="utf-8")
    for nom in INST.ENTIERS:
        (cible / nom).write_text("# version d'avant\n" + open(os.path.join(RACINE, nom), encoding="utf-8").read(), encoding="utf-8")
    for nom in ("agents_mille_calculs.py", "config_env.py"):
        (cible / nom).write_text(open(os.path.join(RACINE, nom), encoding="utf-8").read(), encoding="utf-8")
    (cible / ".env").write_text("SECRET=xyz\n", encoding="utf-8")
    pose = cible / "pose_equipe_hebdo"
    pose.mkdir()
    for nom in INST.ENTIERS + INST.NEUFS + (INST.MOI,):
        (pose / nom).write_text(open(os.path.join(RACINE, nom), encoding="utf-8").read(), encoding="utf-8")
    return cible


def _lancer(cible, script, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HAUSSE_HEBDO", "AGENTS_", "CIBLE"))}
    env.update({"SANS_REDEMARRAGE": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    return subprocess.run([sys.executable, "-B", str(script)] + list(args), cwd=str(cible), env=env, capture_output=True, text=True, timeout=600)


def test_installateur_pose_ne_refait_rien_et_annule(tmp_path):
    cible = _dossier_avant(tmp_path)
    avant = {nom: (cible / nom).read_text(encoding="utf-8") for nom in os.listdir(str(cible)) if (cible / nom).is_file()}
    r = _lancer(cible, cible / "pose_equipe_hebdo" / INST.MOI)
    assert r.returncode == 0 and "EQUIPE_HEBDO_POSE : en place." in r.stdout, r.stdout + r.stderr
    assert "55 regleurs de hausse_hebdo (42 essayables" in r.stdout and "tenue de hausse_hebdo inchangee (168 h)" in r.stdout
    for nom in INST.ENTIERS + INST.NEUFS + tuple(n for n, _b in INST.RETOUCHES):
        assert (cible / nom).read_text(encoding="utf-8") == open(os.path.join(RACINE, nom), encoding="utf-8").read(), nom
    assert (cible / ".env").read_text(encoding="utf-8") == "SECRET=xyz\n" and "xyz" not in r.stdout       # .env ni lu ni ecrit
    assert (cible / "agents_mille_etat" / "reglages.env").read_text(encoding="utf-8") == "AGENTS_TELEGRAM_CARNETS=1\n"
    assert not (cible / "essai_papier.json").exists()                            # aucun essai n'est lance a la pose
    assert (cible / INST.MOI).exists()
    r2 = _lancer(cible, cible / "pose_equipe_hebdo" / INST.MOI)
    assert r2.returncode == 0 and "deja en place" in r2.stdout
    e = _lancer(cible, cible / INST.MOI, "etat")
    assert e.returncode == 0 and e.stdout.count(": pose") == 7 and "EQUIPE_OK 55 42" in e.stdout and "Aucun essai papier en cours" in e.stdout
    a = _lancer(cible, cible / INST.MOI, "annuler")
    assert a.returncode == 0 and "EQUIPE_HEBDO_ANNULE" in a.stdout, a.stdout + a.stderr
    for nom, texte in avant.items():
        assert (cible / nom).read_text(encoding="utf-8") == texte, nom
    assert not (cible / "agents_mille_hebdo.py").exists() and not (cible / "essai_papier.py").exists()
    assert _lancer(cible, cible / INST.MOI, "annuler").stdout.startswith("Rien a annuler")


def test_installateur_refuse_une_version_inconnue_sans_rien_changer(tmp_path):
    cible = _dossier_avant(tmp_path)
    (cible / "banc_essai.py").write_text("# une autre version\n", encoding="utf-8")
    avant = {nom: (cible / nom).read_text(encoding="utf-8") for nom in os.listdir(str(cible)) if (cible / nom).is_file()}
    r = _lancer(cible, cible / "pose_equipe_hebdo" / INST.MOI)
    assert r.returncode == 1 and "Rien n'a ete change" in r.stdout and "banc_essai.py" in r.stdout
    assert {nom: (cible / nom).read_text(encoding="utf-8") for nom in avant} == avant
    assert not (cible / "agents_mille_hebdo.py").exists() and not (cible / "sauvegardes").exists()
    # un choix deja ecrit pour le message Telegram n'est jamais change
    cible2 = _dossier_avant(tmp_path / "b")
    (cible2 / "agents_mille_etat").mkdir()
    (cible2 / "agents_mille_etat" / "reglages.env").write_text("AGENTS_TELEGRAM_CARNETS=0\n", encoding="utf-8")
    r = _lancer(cible2, cible2 / "pose_equipe_hebdo" / INST.MOI)
    assert r.returncode == 0 and "laisse a 0" in r.stdout
    assert (cible2 / "agents_mille_etat" / "reglages.env").read_text(encoding="utf-8") == "AGENTS_TELEGRAM_CARNETS=0\n"


def test_les_blocs_poses_sont_ceux_du_depot_et_se_retirent():
    for nom, blocs in INST.RETOUCHES:
        texte = open(os.path.join(RACINE, nom), encoding="utf-8").read()
        assert INST.poser(texte, blocs) == (texte, "deja"), nom
        avant, e = INST.retirer(texte, blocs)
        assert e == "retire" and INST.poser(avant, blocs) == (texte, "pose"), nom
        assert INST.poser("rien", blocs)[1].startswith("le bloc attendu numero 1")
