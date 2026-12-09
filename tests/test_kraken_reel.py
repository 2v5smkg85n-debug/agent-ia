"""Tests hors ligne du 29/11/2026 : mode reel Kraken (kraken_reel.py). Aucun appel reseau : tout passe par un faux
Kraken qui controle la signature et le nonce de chaque appel prive et tient un carnet d'ordres.
On verifie surtout les securites : a blanc par defaut, plafonds, arret definitif, jamais de vente d'un actif que le
module n'a pas achete, jamais de second achat apres une panne."""
import ast
import base64
import fcntl
import json
import math
import os
import stat
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.join(RACINE, "tests"))

import kraken_reel as kr                       # noqa: E402
from faux_kraken import CLE, SECRET, FauxKraken  # noqa: E402

JOUR = 86400
MINUIT = 1795910400          # 2026-11-29 00:00 UTC
T = MINUIT + 180             # heure du premier passage de la journee


def serie(n=300, depart=10.0, pente=0.0, vol=200_000.0, fin=MINUIT, dernier=None):
    """n bougies journalieres terminees, la derniere etant celle de la veille de « fin ». Petite oscillation de 1 %.
    dernier=(o, h, l, c) remplace la derniere bougie (une cassure, par exemple)."""
    b, prix = [], depart
    for i in range(n):
        c = depart * (1 + pente) ** i * (1 + 0.01 * math.sin(i * 1.3))
        b.append([fin - (n - i) * JOUR, prix, max(prix, c) * 1.002, min(prix, c) * 0.998, c, vol / c])
        prix = c
    if dernier:
        b[-1][1:5] = list(dernier)
    return b


def marche(t=T, btc_pente=0.002, cassures=("AAAEUR",), calmes=("BBBEUR", "CCCEUR", "DDDEUR")):
    fk = FauxKraken(t)
    fk.ajouter("XXBTZEUR", serie(depart=30000.0, pente=btc_pente, vol=40e6), alt="XBTEUR", base="XXBT", prix_dec=1)
    for i, nom in enumerate(cassures):
        fk.ajouter(nom, serie(vol=5e6 - i * 1e6, dernier=(10.0, 11.6, 9.98, 11.5)), ordermin=0.5)
    for i, nom in enumerate(calmes):
        fk.ajouter(nom, serie(vol=1e6 - i * 1e5), ordermin=0.5)
    return fk


def chemins(tmp_path, reel=False, cle=False, verifie=False, **reglages):
    ch = kr.Chemins(str(tmp_path), str(tmp_path / "cle.json"))
    kr.ecrire_json(ch.reglages, dict(reglages, reel=reel))
    if cle:
        kr.ecrire_json(ch.cle, {"cle": CLE, "secret": SECRET}, prive=True)
    if verifie:
        kr.ecrire_json(ch.verif, {"ok": True, "empreinte": kr.empreinte(CLE), "quand": T})
    return ch


def passer(ch, fk, alertes=None):
    mot, texte = kr.construire(ch, transport=fk.transport, dormir=fk.dormir, horloge=fk.horloge,
                               alerter=(alertes.append if alertes is not None else (lambda t: None)))
    mot.passage()
    return mot


def reel(tmp_path, **reglages):
    return chemins(tmp_path, reel=True, cle=True, verifie=True, **reglages)


# ---------------------------------------------------------------------------------------------------------------------
# Signature et calculs
# ---------------------------------------------------------------------------------------------------------------------
def test_signature_identique_au_vecteur_de_la_documentation_kraken():
    secret = "kQH5HW/8p1uGOVjbgWA7FunAmGO8lsSUXNsu3eow76sz84Q18fWxnyRzBHCd3pd5nE9qa99HAZtuZuj6F1huXg=="
    donnees = "nonce=1616492376594&ordertype=limit&pair=XBTUSD&price=37500&type=buy&volume=1.25"
    assert kr.signer("/0/private/AddOrder", donnees, "1616492376594", secret) == \
        "4/dpxb3iT4tp/ZCVEwSnEsLxx0bqyhLpdfOpc6fn7OR8+UClSV5n9E6aSS8MPtnRfp32bAb0nmbRn6H8ndwLUQ=="


def test_mesures_suivent_les_definitions_de_la_recherche():
    b = [tuple(x) for x in serie(200, pente=0.003)]
    m = kr.mesures(b)
    h, l, c = [x[2] for x in b], [x[3] for x in b], [x[4] for x in b]
    assert m["haut_canal"] == max(h[-21:-1]) and m["bas_canal"] == min(l[-11:-1])      # le jour du signal est exclu
    tr = [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(180, 200)]
    assert m["atr"] == pytest.approx(sum(tr) / 20)
    assert m["moyenne"] == pytest.approx(sum(c[-100:]) / 100)
    assert m["volume_eur"] == pytest.approx(sorted(c[i] * b[i][5] for i in range(170, 200))[15], rel=1e-3)
    assert m["age"] == 199 and kr.mesures(b[:20]) is None


def test_la_bougie_du_jour_en_cours_n_est_jamais_lue_et_les_trous_sont_combles():
    lignes = [[MINUIT - 4 * JOUR, 1, 2, 0.5, 1.5, 0, 10, 1], [MINUIT - 2 * JOUR, 1.5, 3, 1, 2.5, 0, 10, 1],
              [MINUIT, 2.5, 99, 0.01, 50, 0, 10, 1]]
    b = kr.bougies_closes(lignes, T)
    assert [x[0] for x in b] == [MINUIT - 4 * JOUR, MINUIT - 3 * JOUR, MINUIT - 2 * JOUR, MINUIT - JOUR]
    assert b[1][1:] == (1.5, 1.5, 1.5, 1.5, 0.0) and b[3][1:] == (2.5, 2.5, 2.5, 2.5, 0.0)
    assert all(x[2] < 99 for x in b)
    assert kr.bougies_closes(lignes, T, combler_fin=False)[-1][0] == MINUIT - 2 * JOUR


def test_signal_d_achat_exige_cassure_et_anciennete():
    cassure = [tuple(x) for x in serie(dernier=(10.0, 11.6, 9.98, 11.5))]
    assert kr.signal_entree(kr.mesures(cassure))
    assert not kr.signal_entree(kr.mesures([tuple(x) for x in serie()]))
    assert not kr.signal_entree(kr.mesures(cassure[-100:]))                              # cotee depuis moins de 120 jours
    assert kr.signal_sortie(kr.mesures([tuple(x) for x in serie(dernier=(10.0, 10.0, 8.9, 9.0))]))


def test_taille_arrondie_vers_le_bas_minimums_et_bornes_du_stop():
    info = {"ordermin": 0.5, "costmin": 0.45, "lot_dec": 2, "prix_dec": 3, "pas": 0.001}
    assert kr.taille(info, 10.0, 0.27, 1.0) == (1.85, None)                              # 1 / (2 x 0,27) = 1,8518...
    assert kr.taille(info, 10.0, 0.27, 1.0)[0] * 2 * 0.27 <= 1.0
    assert kr.taille(info, 10.0, 0.04, 1.0)[0] is None                                    # stop de 0,8 % : trop serre
    assert kr.taille(info, 10.0, 2.0, 1.0)[0] is None                                     # stop de 40 % : trop large
    assert kr.taille(info, 10.0, 1.4, 1.0) == (0.5, None)                                 # minimum Kraken : 1,4 EUR risques
    assert kr.taille(info, 10.0, 1.6, 1.0)[0] is None                                     # minimum Kraken : 1,6 EUR, refuse
    assert kr.taille(dict(info, costmin=50.0), 10.0, 0.27, 1.0)[0] is None
    assert kr.au_pas(10.96449, info) == 10.964


def test_classement_ecarte_les_jetons_adosses_et_garde_vingt_paires():
    mes = {"P%02d" % i: {"volume_eur": 1e6 - i * 1e4, "cloture": 10.0, "atr": 0.3} for i in range(30)}
    mes["ADOSSE"] = {"volume_eur": 9e9, "cloture": 1.0, "atr": 0.001}
    mes["VIDE"] = None
    mes["PETITE"] = {"volume_eur": 5e4, "cloture": 10.0, "atr": 0.3}
    top = kr.classement(mes)
    assert top == ["P%02d" % i for i in range(20)]
    assert kr.classement({"PETITE": mes["PETITE"]}) == []


def test_les_stablecoins_ne_sont_jamais_des_paires_du_module():
    fk = marche()
    fk.ajouter("USDTEUR", serie(depart=0.92, vol=9e9))
    fk.ajouter("PAXGEUR", serie(depart=3300.0, vol=9e9))
    k = kr.Kraken(fk.transport, dormir=fk.dormir, horloge=fk.horloge)
    assert {"USDTEUR", "PAXGEUR"}.isdisjoint(kr.paires_eur(k)) and "AAAEUR" in kr.paires_eur(k)


def test_reglages_bornes_meme_si_le_fichier_est_modifie(tmp_path):
    ch = chemins(tmp_path, reel="true", risque=500, positions=99, plafond=1e9, perte_max=-3)
    r = kr.charger_reglages(ch)
    assert r == {"reel": False, "risque": 10.0, "positions": 12, "plafond": 2000.0, "perte_max": 5.0, "oi": 0,
                 "tirelire": 0.0, "tirelire_part": 0.0, "tirelire_reserve": 10.0}
    kr.ecrire_json(ch.reglages, {"risque": "n'importe quoi", "plafond": float("nan")})
    assert kr.charger_reglages(ch)["risque"] == 1.0 and kr.charger_reglages(ch)["plafond"] == 150.0
    assert kr.cmd_regler(ch, "risque", "50") == 1 and kr.cmd_regler(ch, "risque", "2,5") == 0
    assert kr.charger_reglages(ch)["risque"] == 2.5


# ---------------------------------------------------------------------------------------------------------------------
# A blanc par defaut ; le reel exige cle + verification + interrupteur
# ---------------------------------------------------------------------------------------------------------------------
def test_a_blanc_tant_que_les_trois_conditions_ne_sont_pas_reunies(tmp_path):
    assert kr.choisir_mode(chemins(tmp_path / "a"), T)[0] == "blanc"
    assert kr.choisir_mode(chemins(tmp_path / "b", reel=True), T)[0] == "blanc"
    assert kr.choisir_mode(chemins(tmp_path / "c", reel=True, cle=True), T)[0] == "blanc"
    assert kr.choisir_mode(chemins(tmp_path / "d", reel=False, cle=True, verifie=True), T)[0] == "blanc"
    ch = chemins(tmp_path / "e", reel=True, cle=True, verifie=True)
    assert kr.choisir_mode(ch, T)[:2] == ("reel", True)
    kr.ecrire_json(ch.cle, {"cle": CLE + "x", "secret": SECRET})                          # autre cle : a reverifier
    assert kr.choisir_mode(ch, T)[0] == "blanc"


@pytest.fixture(autouse=True)
def _dossiers(tmp_path):
    for nom in "abcde":
        (tmp_path / nom).mkdir(exist_ok=True)


def test_a_blanc_aucun_appel_prive_et_cycle_complet_jusqu_au_stop(tmp_path):
    ch, fk, alertes = chemins(tmp_path), marche(), []
    mot = passer(ch, fk, alertes)
    pos = mot.e["positions"]["AAAEUR"]
    m = kr.mesures(kr.bougies_closes([[b[0], b[1], b[2], b[3], b[4], 0, b[5], 0] for b in fk.jours["AAAEUR"]], T))
    assert pos["prix_entree"] == pytest.approx(11.5 * 1.001) and pos["volume"] * 2 * m["atr"] <= 1.0
    assert pos["stop"] == pytest.approx(pos["prix_entree"] - 2 * m["atr"], abs=1e-4) and pos["stop_txid"]
    assert pos["frais_entree"] == pytest.approx(pos["cout"] * 0.008)
    assert len(alertes) == 1 and "à blanc" in alertes[0]
    fk.heures["AAAEUR"] = [[MINUIT + 3600, 11.4, 11.4, pos["stop"] * 0.99, pos["stop"] * 0.995]]
    fk.t = MINUIT + 2 * 3600 + 120
    mot = passer(ch, fk, alertes)
    assert not mot.e["positions"] and mot.e["clos"][0]["motif"] == "stop"
    trade = mot.e["clos"][0]
    assert trade["recu"] == pytest.approx(trade["volume"] * pos["stop"] * 0.998)                # stop moins 0,2 % de glissement
    assert trade["pnl"] == pytest.approx(trade["recu"] * 0.992 - trade["cout"] * 1.008, abs=1e-3)   # frais 0,8 % de chaque cote
    assert -1.6 < trade["r"] < -1.0
    assert mot.e["pnl_realise"] == pytest.approx(trade["pnl"], abs=1e-3)
    assert all(genre in ("public", "contrats") for genre, _, _ in fk.appels) and not fk.ordres    # lectures publiques seulement
    assert not os.path.exists(ch.etat("reel")) and os.path.exists(ch.etat("blanc"))


def test_sortie_quand_la_cloture_passe_sous_le_plus_bas_de_dix_jours(tmp_path):
    ch, fk = chemins(tmp_path), marche()
    passer(ch, fk)
    prix = 11.5
    for _ in range(15):                                                                   # la tendance monte quinze jours
        fk.jour_suivant(AAAEUR=(prix, prix + 0.65, prix - 0.05, prix + 0.6))
        prix += 0.6
        mot = passer(ch, fk)
        assert "AAAEUR" in mot.e["positions"]
    fk.jour_suivant(AAAEUR=(prix, prix, 13.4, 13.5))                                      # puis casse le plus bas de 10 jours
    mot = passer(ch, fk)
    assert not mot.e["positions"]
    trade = mot.e["clos"][0]
    assert trade["motif"] == "canal" and trade["r"] > 2.5 and trade["pnl"] > 0
    assert trade["recu"] == pytest.approx(trade["volume"] * 13.5 * 0.999)
    assert mot.e["ordres_blancs"][[t for t, o in mot.e["ordres_blancs"].items() if "stop" in o][0]]["statut"] == "annule"


def test_btc_sous_sa_moyenne_cent_jours_aucun_achat_et_aucun_classement(tmp_path):
    ch, fk = chemins(tmp_path), marche(btc_pente=-0.002)
    mot = passer(ch, fk)
    assert not mot.e["positions"] and not mot.e["resume"]["btc_ok"] and mot.e["jour_traite"] == MINUIT - JOUR
    assert [m for _, m, _ in fk.appels] == ["OHLC"]                                       # BTC seulement
    passer(ch, fk)
    assert len(fk.appels) == 1                                                            # journee deja traitee


def test_passage_trop_tard_dans_la_journee_pas_d_achat(tmp_path):
    ch, fk = chemins(tmp_path), marche(t=MINUIT + 8 * 3600)
    mot = passer(ch, fk)
    assert not mot.e["positions"] and "trop tard" in mot.e["resume"]["entrees"]


def test_nombre_de_positions_et_capital_investi_plafonnes(tmp_path):
    ch, fk = chemins(tmp_path / "a", positions=2), marche(cassures=("AAAEUR", "EEEEUR", "FFFEUR"))
    mot = passer(ch, fk)
    assert sorted(mot.e["positions"]) == ["AAAEUR", "EEEEUR"]                             # les plus echangees d'abord
    assert any("FFFEUR" in x for x in mot.e["resume"]["ecartes"])
    ch, fk = chemins(tmp_path / "b", risque=10, plafond=150), marche()
    mot = passer(ch, fk)
    assert not mot.e["positions"] and "plafond" in mot.e["resume"]["ecartes"][0]
    ch, fk = chemins(tmp_path / "c", risque=1, plafond=30), marche(cassures=("AAAEUR", "EEEEUR", "FFFEUR"))
    mot = passer(ch, fk)
    assert len(mot.e["positions"]) == 1 and mot.investi() <= 30


def test_pas_de_rachat_le_lendemain_d_une_sortie(tmp_path):
    ch, fk = chemins(tmp_path), marche()
    stop = passer(ch, fk).e["positions"]["AAAEUR"]["stop"]
    fk.heures["AAAEUR"] = [[MINUIT + 3600, 11.4, 11.4, stop * 0.99, 11.0]]
    fk.jour_suivant(AAAEUR=(11.5, 12.6, stop * 0.99, 12.5))                               # stop touche, puis nouveau plus haut
    mot = passer(ch, fk)
    assert not mot.e["positions"] and mot.e["clos"][0]["motif"] == "stop"
    assert "sortie trop récente" in " ".join(mot.e["resume"]["ecartes"])


def test_arret_definitif_a_la_perte_maximale_et_le_module_ne_se_relance_pas(tmp_path):
    ch, fk, alertes = chemins(tmp_path, risque=5, perte_max=5, plafond=2000), marche(cassures=("AAAEUR", "EEEEUR")), []
    mot = passer(ch, fk, alertes)
    assert len(mot.e["positions"]) == 2
    stop = mot.e["positions"]["AAAEUR"]["stop"]
    fk.heures["AAAEUR"] = [[MINUIT + 3600, 11.4, 11.4, stop * 0.9, stop * 0.9]]
    fk.t = MINUIT + 2 * 3600
    mot = passer(ch, fk, alertes)
    assert not mot.e["positions"]                                                         # la seconde est vendue aussi
    assert {t["motif"] for t in mot.e["clos"]} == {"stop", "arrêt définitif"}
    assert os.path.exists(ch.stop("blanc")) and any("ARRÊT DÉFINITIF" in a for a in alertes)
    for _ in range(3):                                                                    # nouvelles cassures : rien
        fk.jour_suivant(EEEEUR=(11.5, 13.1, 11.4, 13.0), AAAEUR=(11.0, 13.1, 10.9, 13.0))
        mot = passer(ch, fk, alertes)
        assert not mot.e["positions"] and os.path.exists(ch.stop("blanc"))
        assert "arrêt définitif" in mot.e["resume"]["entrees"]
    source = open(os.path.join(RACINE, "kraken_reel.py"), encoding="utf-8").read()
    assert "os.remove" not in source and "os.unlink" not in source                        # le module n'efface rien
    os.remove(ch.stop("blanc"))                                                           # seul l'utilisateur le retire
    fk.jour_suivant(EEEEUR=(13.0, 15.1, 12.9, 15.0))
    mot = passer(ch, fk, alertes)
    assert mot.e["base_pnl"] == pytest.approx(mot.e["pnl_realise"]) and mot.e["coupe"] is None
    assert "EEEEUR" in mot.e["positions"]


def test_fichier_d_arret_cree_a_la_main_vend_tout(tmp_path):
    ch, fk = chemins(tmp_path), marche()
    assert passer(ch, fk).e["positions"]
    open(ch.stop("blanc"), "w").write("arret demande")
    fk.t += 900
    mot = passer(ch, fk)
    assert not mot.e["positions"] and mot.e["clos"][0]["motif"] == "arrêt définitif"


# ---------------------------------------------------------------------------------------------------------------------
# Mode reel, face au faux Kraken
# ---------------------------------------------------------------------------------------------------------------------
def test_reel_achat_limite_immediat_puis_stop_pose_chez_kraken(tmp_path):
    ch, fk, alertes = reel(tmp_path), marche(), []
    mot = passer(ch, fk, alertes)
    achats, stops = fk.ordres_envoyes("buy"), fk.ordres_envoyes("sell", "stop-loss")
    assert len(achats) == 1 and len(stops) == 1 and not fk.ordres_envoyes("sell", "market")
    assert achats[0]["ordertype"] == "limit" and achats[0]["timeinforce"] == "IOC" and achats[0]["oflags"] == "fciq"
    assert float(achats[0]["price"]) == pytest.approx(11.5 * 1.001 * 1.005, abs=1e-4)    # au plus 0,5 % au-dessus
    pos = mot.e["positions"]["AAAEUR"]
    assert float(stops[0]["volume"]) == pytest.approx(pos["volume"]) and float(stops[0]["price"]) == pos["stop"]
    assert fk.ordres[pos["stop_txid"]]["status"] == "open" and mot.mode == "reel"
    assert pos["frais_entree"] == pytest.approx(float(fk.ordres[pos["achat_txid"]]["fee"]))
    assert achats[0]["userref"] != stops[0]["userref"]
    assert "[KRAKEN RÉEL]" in alertes[0] and os.path.exists(ch.etat("reel")) and not os.path.exists(ch.etat("blanc"))


def test_reel_stop_execute_par_kraken_les_chiffres_viennent_de_kraken(tmp_path):
    ch, fk = reel(tmp_path), marche()
    pos = dict(passer(ch, fk).e["positions"]["AAAEUR"])
    fk.declencher("AAAEUR", pos["stop"] * 0.997)
    fk.t += 900
    mot = passer(ch, fk)
    trade = mot.e["clos"][0]
    o = fk.ordres[pos["stop_txid"]]
    assert not mot.e["positions"] and trade["motif"] == "stop"
    assert trade["recu"] == pytest.approx(float(o["cost"])) and trade["frais_sortie"] == pytest.approx(float(o["fee"]))
    assert trade["pnl"] == pytest.approx(float(fk.soldes["ZEUR"]) - 1000.0, abs=1e-3)   # le compte dit la meme chose
    assert len(fk.ordres_envoyes()) == 2


def test_reel_ne_vend_jamais_ce_qu_il_n_a_pas_achete(tmp_path):
    ch, fk = reel(tmp_path, risque=5, perte_max=5, plafond=2000), marche(cassures=("AAAEUR", "EEEEUR"))
    fk.soldes.update({"AAA": "1000.0000000000", "EEE": "7.0000000000", "XXBT": "2.0000000000", "DOT": "55.0000000000"})
    mot = passer(ch, fk)
    achetes = {p["paire"]: p["volume"] for p in mot.e["positions"].values()}
    fk.declencher("AAAEUR", mot.e["positions"]["AAAEUR"]["stop"] * 0.9)                  # grosse perte -> arret definitif
    fk.t += 900
    mot = passer(ch, fk)
    assert not mot.e["positions"] and os.path.exists(ch.stop("reel"))
    for p in fk.ordres_envoyes("sell"):
        assert float(p["volume"]) <= achetes[fk._nom(p["pair"])] + 1e-9
    assert {fk._nom(p["pair"]) for p in fk.ordres_envoyes()} == {"AAAEUR", "EEEEUR"}
    assert float(fk.soldes["AAA"]) == pytest.approx(1000.0, abs=1e-7) and float(fk.soldes["EEE"]) == pytest.approx(7.0, abs=1e-7)
    assert fk.soldes["XXBT"] == "2.0000000000" and fk.soldes["DOT"] == "55.0000000000"


def test_reel_stop_impossible_a_poser_vente_immediate(tmp_path):
    ch, fk, alertes = reel(tmp_path), marche(), []
    fk.pannes["AddOrder"] = [None] + [("erreur", "EOrder:Trading agreement required")] * 3
    mot = passer(ch, fk, alertes)
    assert not mot.e["positions"] and mot.e["clos"][0]["motif"] == "stop impossible à poser"
    ventes = fk.ordres_envoyes("sell", "market")
    assert len(ventes) == 1 and float(ventes[0]["volume"]) == pytest.approx(mot.e["clos"][0]["volume"])
    assert any("impossible à poser" in a for a in alertes)
    assert not [o for o in fk.ordres.values() if o["status"] == "open"]


def test_reel_reponse_perdue_l_achat_est_retrouve_jamais_renvoye(tmp_path):
    ch, fk, alertes = reel(tmp_path), marche(), []
    fk.pannes["AddOrder"] = ["reponse_perdue"]                                            # Kraken achete, la reponse se perd
    mot = passer(ch, fk, alertes)
    assert not mot.e["positions"] and mot.e["intention"] and mot.e["intention"]["txid"] is None
    assert any("aucun second envoi" in a for a in alertes)
    fk.t += 900
    mot = passer(ch, fk, alertes)
    assert len(fk.ordres_envoyes("buy")) == 1 and mot.e["intention"] is None
    pos = mot.e["positions"]["AAAEUR"]
    assert pos["volume"] == pytest.approx(float(fk.ordres[pos["achat_txid"]]["vol_exec"]))
    assert fk.ordres[pos["stop_txid"]]["status"] == "open" and len(fk.ordres_envoyes("sell", "stop-loss")) == 1


def test_reel_coupure_avant_l_envoi_rien_n_est_achete_ni_rachete(tmp_path):
    ch, fk = reel(tmp_path), marche()
    fk.pannes["AddOrder"] = ["coupure"]
    mot = passer(ch, fk)
    assert mot.e["intention"] and not fk.ordres
    fk.t += 300
    assert passer(ch, fk).e["intention"]                                                  # moins de 10 minutes : on attend
    fk.t += 600
    mot = passer(ch, fk)
    assert mot.e["intention"] is None and not mot.e["positions"] and not fk.ordres
    assert not fk.ordres_envoyes("sell")


def test_reel_arret_du_processus_entre_l_achat_et_le_stop(tmp_path):
    ch, fk = reel(tmp_path), marche()
    fk.pannes["QueryOrders"] = ["coupure"] * 40                                           # l'achat part, le suivi tombe
    with pytest.raises(Exception):
        passer(ch, fk)
    etat = json.load(open(ch.etat("reel")))
    assert etat["intention"]["txid"] and not etat["positions"] and len(fk.ordres_envoyes("buy")) == 1
    fk.pannes["QueryOrders"] = []
    fk.t += 900
    mot = passer(ch, fk)
    assert len(fk.ordres_envoyes("buy")) == 1 and fk.ordres[mot.e["positions"]["AAAEUR"]["stop_txid"]]["status"] == "open"


def test_reel_stop_annule_hors_du_module_il_est_repose(tmp_path):
    ch, fk, alertes = reel(tmp_path), marche(), []
    pos = passer(ch, fk).e["positions"]["AAAEUR"]
    fk.ordres[pos["stop_txid"]]["status"] = "canceled"
    fk.t += 900
    mot = passer(ch, fk, alertes)
    nouveau = mot.e["positions"]["AAAEUR"]["stop_txid"]
    assert nouveau != pos["stop_txid"] and fk.ordres[nouveau]["status"] == "open"
    assert any("reposé" in a for a in alertes)


def test_reel_stop_repose_dont_la_reponse_se_perd_pas_de_stop_en_double(tmp_path):
    ch, fk = reel(tmp_path), marche()
    fk.pannes["AddOrder"] = [None, "reponse_perdue"]
    mot = passer(ch, fk)
    assert mot.e["positions"]["AAAEUR"]["stop_txid"] is None and mot.e["positions"]["AAAEUR"]["stop_ref"]
    fk.t += 900
    mot = passer(ch, fk)
    assert len(fk.ordres_envoyes("sell", "stop-loss")) == 1
    assert fk.ordres[mot.e["positions"]["AAAEUR"]["stop_txid"]]["status"] == "open"


def test_reel_achat_execute_en_partie_le_stop_porte_sur_ce_qui_est_execute(tmp_path):
    ch, fk = reel(tmp_path), marche()
    fk.partiel = 0.5
    mot = passer(ch, fk)
    pos = mot.e["positions"]["AAAEUR"]
    assert pos["volume"] == pytest.approx(float(fk.ordres_envoyes("buy")[0]["volume"]) / 2)
    assert float(fk.ordres_envoyes("sell", "stop-loss")[0]["volume"]) == pytest.approx(pos["volume"])


def test_reel_achat_non_execute_le_signal_est_abandonne(tmp_path):
    ch, fk = reel(tmp_path), marche()
    fk.partiel = 0.0
    mot = passer(ch, fk)
    assert not mot.e["positions"] and mot.e["intention"] is None and not fk.ordres_envoyes("sell")
    fk.t += 900
    passer(ch, fk)
    assert len(fk.ordres_envoyes("buy")) == 1                                             # pas de nouvelle tentative


def test_reel_pas_assez_d_euros_aucun_ordre(tmp_path):
    ch, fk = reel(tmp_path), marche()
    fk.soldes["ZEUR"] = "5.0000"
    mot = passer(ch, fk)
    assert not fk.ordres_envoyes() and "pas assez d'euros" in mot.e["resume"]["ecartes"][0]


def test_reel_interrupteur_retire_plus_d_achat_mais_les_positions_restent_gerees(tmp_path):
    ch, fk = reel(tmp_path), marche(cassures=("AAAEUR",))
    pos = dict(passer(ch, fk).e["positions"]["AAAEUR"])
    assert kr.cmd_blanc(ch) == 0 and kr.choisir_mode(ch, T)[:2] == ("reel", False)
    fk.jour_suivant(BBBEUR=(10.0, 11.6, 9.98, 11.5))                                      # une cassure : pas d'achat
    mot = passer(ch, fk)
    assert sorted(mot.e["positions"]) == ["AAAEUR"] and len(fk.ordres_envoyes("buy")) == 1
    fk.declencher("AAAEUR", pos["stop"])
    fk.t += 900
    mot = passer(ch, fk)
    assert not mot.e["positions"] and mot.e["clos"][0]["motif"] == "stop"
    assert kr.choisir_mode(ch, T)[0] == "blanc"                                           # plus rien de reel a gerer


def test_reel_sortie_canal_annule_le_stop_puis_vend_exactement_l_achat(tmp_path):
    ch, fk = reel(tmp_path), marche()
    passer(ch, fk)
    prix = 11.5
    for _ in range(15):
        fk.jour_suivant(AAAEUR=(prix, prix + 0.65, prix - 0.05, prix + 0.6))
        prix += 0.6
        passer(ch, fk)
    fk.jour_suivant(AAAEUR=(prix, prix, 13.4, 13.5))
    mot = passer(ch, fk)
    trade = mot.e["clos"][0]
    assert trade["motif"] == "canal" and trade["pnl"] > 0 and not mot.e["positions"]
    assert not [o for o in fk.ordres.values() if o["status"] == "open"]                    # plus aucun stop orphelin
    vente = fk.ordres_envoyes("sell", "market")
    assert len(vente) == 1 and float(vente[0]["volume"]) == pytest.approx(trade["volume"])
    assert trade["pnl"] == pytest.approx(float(fk.soldes["ZEUR"]) - 1000.0, abs=1e-3)
    assert float(fk.soldes.get("AAA", 0)) == pytest.approx(0.0, abs=1e-7)


def test_reel_vente_refusee_le_stop_est_remis_et_la_sortie_reprise(tmp_path):
    ch, fk, alertes = reel(tmp_path), marche(), []
    passer(ch, fk)
    open(ch.stop("reel"), "w").write("arret demande")
    fk.pannes["AddOrder"] = [("erreur", "EService:Unavailable")]
    fk.t += 900
    mot = passer(ch, fk, alertes)
    pos = mot.e["positions"]["AAAEUR"]
    assert pos["sortie"] == "arrêt définitif" and fk.ordres[pos["stop_txid"]]["status"] == "open"
    fk.t += 900
    mot = passer(ch, fk, alertes)
    assert not mot.e["positions"] and not [o for o in fk.ordres.values() if o["status"] == "open"]
    assert sum("refusée" in a for a in alertes) == 1


# ---------------------------------------------------------------------------------------------------------------------
# Cle, verification, commandes
# ---------------------------------------------------------------------------------------------------------------------
def _kw(fk):
    return {"transport": fk.transport, "dormir": fk.dormir, "horloge": fk.horloge}


def test_verifier_ne_place_aucun_ordre_et_refuse_une_cle_qui_peut_retirer(tmp_path, capsys):
    ch, fk = chemins(tmp_path, cle=True), marche()
    assert kr.cmd_verifier(ch, **_kw(fk)) == 0 and kr.cle_verifiee(ch)
    assert "CLE_VERIFIEE" in capsys.readouterr().out
    assert not fk.ordres and not fk.ordres_envoyes()
    assert all(p.get("validate") == "true" for g, m, p in fk.appels if m == "AddOrder")
    fk.droit_retrait = True
    assert kr.cmd_verifier(ch, **_kw(fk)) == 1 and not kr.cle_verifiee(ch)
    assert "PEUT retirer" in capsys.readouterr().out
    fk.droit_retrait = False
    fk.pannes["Balance"] = [("erreur", "EGeneral:Permission denied")]
    assert kr.cmd_verifier(ch, **_kw(fk)) == 1 and not kr.cle_verifiee(ch)


def test_saisie_de_la_cle_masquee_fichier_prive_espaces_iphone_retires(tmp_path, capsys):
    ch, fk = chemins(tmp_path), marche()
    saisies = iter([CLE + "\u00a0", " " + SECRET + "\u00a0\n"])
    assert kr.cmd_cle(ch, lire=lambda invite: next(saisies), **_kw(fk)) == 0
    assert kr.lire_cle(ch) == (CLE, SECRET) and stat.S_IMODE(os.stat(ch.cle).st_mode) == 0o600
    sortie = capsys.readouterr().out
    assert SECRET not in sortie and CLE not in sortie
    saisies = iter(["trop court", "pas du base64 !"])
    assert kr.cmd_cle(ch, lire=lambda invite: next(saisies), **_kw(fk)) == 1 and kr.lire_cle(ch) == (CLE, SECRET)
    assert SECRET not in open(os.path.join(RACINE, ".gitignore")).read()
    assert not os.path.exists(ch.env)                                                     # rien n'est ecrit dans .env


def test_passage_en_reel_exige_cle_verifiee_et_confirmation(tmp_path):
    ch = chemins(tmp_path, cle=True)
    assert kr.cmd_reel(ch, lire=lambda invite: "REEL") == 1 and not kr.charger_reglages(ch)["reel"]
    kr.ecrire_json(ch.verif, {"ok": True, "empreinte": kr.empreinte(CLE)})
    assert kr.cmd_reel(ch, lire=lambda invite: "oui") == 1 and not kr.charger_reglages(ch)["reel"]
    assert kr.cmd_reel(ch, lire=lambda invite: "reel\u00a0") == 0 and kr.charger_reglages(ch)["reel"]
    assert kr.choisir_mode(ch, T)[0] == "reel"


def test_etat_et_signaux_ne_modifient_rien(tmp_path, capsys):
    ch, fk = chemins(tmp_path), marche()
    assert kr.cmd_signaux(ch, **_kw(fk)) == 0
    sortie = capsys.readouterr().out
    assert "SIGNAL D'ACHAT" in sortie and "achats permis" in sortie
    assert sorted(os.listdir(str(tmp_path))) == ["a", "b", "c", "d", "e", "kraken_reel_reglages.json"]
    passer(ch, fk)
    avant = open(ch.etat("blanc")).read()
    assert kr.cmd_etat(ch, horloge=fk.horloge) == 0
    sortie = capsys.readouterr().out
    assert "à blanc" in sortie and "AAAEUR" in sortie and "posé chez Kraken" in sortie
    assert open(ch.etat("blanc")).read() == avant


def test_un_seul_passage_a_la_fois_et_etat_illisible_rien_n_est_fait(tmp_path, capsys):
    ch, fk = chemins(tmp_path), marche()
    with open(ch.verrou, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert kr.cmd_passage(ch, **_kw(fk)) == 0 and not fk.appels
    assert "déjà en cours" in capsys.readouterr().out
    open(ch.etat("blanc"), "w").write("{ceci n'est pas du json")
    assert kr.cmd_passage(ch, **_kw(fk)) == 1 and not fk.appels
    assert "illisible" in capsys.readouterr().out


def test_panne_de_kraken_le_passage_echoue_proprement_et_reprend(tmp_path, capsys):
    ch, fk = chemins(tmp_path), marche()
    fk.pannes["OHLC"] = ["coupure"] * 3
    assert kr.cmd_passage(ch, alerter=lambda t: None, **_kw(fk)) == 1
    assert json.load(open(ch.etat("blanc")))["jour_traite"] == 0
    fk.t += 900
    assert kr.cmd_passage(ch, alerter=lambda t: None, **_kw(fk)) == 0
    assert "AAAEUR" in json.load(open(ch.etat("blanc")))["positions"]


def test_nonce_toujours_croissant_meme_si_l_horloge_recule(tmp_path):
    ch, fk = reel(tmp_path), marche()
    k = kr.Kraken(fk.transport, CLE, SECRET, fk.dormir, fk.horloge, ch.nonce)
    k.prive("Balance")
    fk.t -= 3600
    kr.Kraken(fk.transport, CLE, SECRET, fk.dormir, fk.horloge, ch.nonce).prive("Balance")    # le faux Kraken le controle


def test_module_autonome_bibliotheque_standard_seule_et_jamais_importe_par_le_bot():
    arbre = ast.parse(open(os.path.join(RACINE, "kraken_reel.py"), encoding="utf-8").read())
    importes = {a.name.split(".")[0] for n in ast.walk(arbre) if isinstance(n, ast.Import) for a in n.names}
    importes |= {n.module.split(".")[0] for n in ast.walk(arbre) if isinstance(n, ast.ImportFrom)}
    assert importes <= {"base64", "fcntl", "getpass", "hashlib", "hmac", "json", "math", "os", "re", "statistics", "sys",
                        "time", "urllib"}
    # 9/12 : l'inventaire et les veilleurs LISENT les fichiers d'etat du mode reel (kraken_reel_etat.json...) sans jamais
    # importer le module ; pour eux le controle porte donc sur les imports et sur l'absence de tout appel au module.
    lecteurs = {"inventaire_veilleurs.py", "agents_veille_metiers.py"}
    for nom in os.listdir(RACINE):
        if nom.endswith(".py") and nom != "kraken_reel.py":
            texte = open(os.path.join(RACINE, nom), encoding="utf-8", errors="replace").read()
            if nom not in lecteurs:
                assert "kraken_reel" not in texte, nom
                continue
            a = ast.parse(texte)
            noms = {x.name.split(".")[0] for n in ast.walk(a) if isinstance(n, ast.Import) for x in n.names}
            noms |= {(n.module or "").split(".")[0] for n in ast.walk(a) if isinstance(n, ast.ImportFrom)}
            assert "kraken_reel" not in noms and "kraken_reel.py" not in texte and "import_module" not in texte, nom
            assert "__import__" not in texte and "kraken_reel." not in texte.replace("kraken_reel.py", ""), nom
    assert base64.b64decode(SECRET)


def test_cle_inconnue_de_kraken_un_seul_appel_et_explication_sans_montrer_la_cle(tmp_path, capsys):
    ch, fk = chemins(tmp_path, cle=True), marche()
    fk.pannes["Balance"] = [("erreur", "EAPI:Invalid key")]
    assert kr.cmd_verifier(ch, **_kw(fk)) == 1 and not kr.cle_verifiee(ch)
    sortie = capsys.readouterr().out
    assert [m for g, m, p in fk.appels if g == "prive"] == ["Balance"]                    # pas six essais : un seul
    assert "ne reconnaît pas cette clé" in sortie and "CLE_REFUSEE" in sortie and "OK " not in sortie
    assert "%d caractères" % len(CLE) in sortie and "%d caractères" % len(SECRET) in sortie
    assert CLE not in sortie and SECRET not in sortie
    fk.pannes["Balance"] = [("erreur", "EAPI:Invalid signature")]
    assert kr.cmd_verifier(ch, **_kw(fk)) == 1 and "clé privée" in capsys.readouterr().out
    fk.pannes["Balance"] = [("erreur", "EGeneral:Temporary lockout")]
    assert kr.cmd_verifier(ch, **_kw(fk)) == 1 and "15 minutes" in capsys.readouterr().out
    assert kr.cmd_verifier(ch, **_kw(fk)) == 0 and kr.cle_verifiee(ch)                    # la bonne cle passe ensuite


def test_annulation_refusee_par_la_cle_n_est_pas_comptee_comme_un_droit(tmp_path, capsys):
    ch, fk = chemins(tmp_path, cle=True), marche()
    fk.pannes["CancelOrder"] = [("erreur", "EAPI:Invalid key")]
    assert kr.cmd_verifier(ch, **_kw(fk)) == 1 and "ÉCHEC annulation" in capsys.readouterr().out
    fk.pannes["CancelOrder"] = [("erreur", "EGeneral:Permission denied")]
    assert kr.cmd_verifier(ch, **_kw(fk)) == 1 and not kr.cle_verifiee(ch)


def test_collage_inverse_remis_dans_l_ordre_et_double_collage_refuse(tmp_path, capsys):
    ch, fk = chemins(tmp_path), marche()
    saisies = iter(["\x1b[200~" + SECRET + "\x1b[201~", "\u200b" + CLE + "\u00a0"])   # prive d'abord, parasites du collage
    assert kr.cmd_cle(ch, lire=lambda invite: next(saisies), **_kw(fk)) == 0
    assert kr.lire_cle(ch) == (CLE, SECRET) and "ordre inverse" in capsys.readouterr().out
    os.remove(ch.cle)
    saisies = iter([SECRET, SECRET])
    assert kr.cmd_cle(ch, lire=lambda invite: next(saisies), **_kw(fk)) == 1 and kr.lire_cle(ch) == (None, None)
    assert "deux fois" in capsys.readouterr().out


# ---------------------------------------------------------------------------------------------------------------------
# Essai reel : achat, stop, revente
# ---------------------------------------------------------------------------------------------------------------------
def _essai(ch, fk, mot="ESSAI", alertes=None):
    return kr.cmd_essai(ch, lire=lambda invite: mot, alerter=(alertes.append if alertes is not None else (lambda t: None)), **_kw(fk))


def test_essai_reel_achete_pose_le_stop_le_relit_et_revend_sans_rien_laisser(tmp_path, capsys):
    ch, fk, alertes = chemins(tmp_path, cle=True, verifie=True), marche(), []           # interrupteur reel NON mis
    assert _essai(ch, fk, alertes=alertes) == 0
    sortie = capsys.readouterr().out
    assert "ESSAI_REUSSI" in sortie and "ÉCART" not in sortie and sortie.count("OK   ") == 5
    assert CLE not in sortie and SECRET not in sortie
    achats, stops, ventes = fk.ordres_envoyes("buy"), fk.ordres_envoyes("sell", "stop-loss"), fk.ordres_envoyes("sell", "market")
    assert len(achats) == len(stops) == len(ventes) == 1 and achats[0]["pair"] == "XBTEUR"
    assert stops[0]["volume"] == ventes[0]["volume"] == achats[0]["volume"]
    assert float(stops[0]["price"]) < float(achats[0]["price"])
    assert not [o for o in fk.ordres.values() if o["status"] == "open"]                   # plus aucun ordre chez Kraken
    assert float(fk.soldes.get("XXBT", 0)) == 0 and 999.0 < float(fk.soldes["ZEUR"]) < 1000.0
    e = kr.lire_json(ch.etat("reel"), {})
    assert not e["positions"] and not e["clos"] and e["pnl_realise"] == 0 and len(e["essais"]) == 1
    assert e["essais"][0]["motif"] == "essai" and -1.0 < e["essais"][0]["pnl"] < 0
    assert any("Essai réel" in a for a in alertes) and any("Achat XBTEUR" in a for a in alertes)
    assert kr.choisir_mode(ch, fk.t)[0] == "blanc"                                        # l'essai n'active pas le reel
    kr.cmd_etat(ch, horloge=fk.horloge)
    assert "Essais réels faits : 1" in capsys.readouterr().out


def test_essai_sans_confirmation_ou_sans_cle_verifiee_n_envoie_aucun_ordre(tmp_path, capsys):
    ch, fk = chemins(tmp_path, cle=True, verifie=True), marche()
    assert _essai(ch, fk, mot="oui") == 1 and not fk.ordres_envoyes() and not fk.ordres
    assert "rien n'a été acheté" in capsys.readouterr().out
    ch2 = chemins(tmp_path / "b", cle=True)
    assert _essai(ch2, fk) == 1 and not fk.ordres_envoyes()
    kr.ecrire_json(ch.etat("reel"), dict(kr.etat_vide("reel", fk.t), intention={"ref": 1}))
    assert _essai(ch, fk) == 1 and not fk.ordres_envoyes()


def test_essai_arrete_avant_l_achat_si_kraken_refuse_la_forme_du_stop_ou_si_les_euros_manquent(tmp_path, capsys):
    ch, fk = chemins(tmp_path, cle=True, verifie=True), marche()
    fk.pannes["AddOrder"] = [("erreur", "EGeneral:Invalid arguments")]
    assert _essai(ch, fk) == 1 and not fk.ordres_envoyes()
    assert "refuse la forme de l'ordre de stop" in capsys.readouterr().out
    fk.pannes["AddOrder"] = [("erreur", "EOrder:Insufficient funds")]                     # sans BTC : refus normal, on continue
    fk.soldes["ZEUR"] = "3.0000"
    assert _essai(ch, fk) == 1 and not fk.ordres_envoyes()
    assert "Pas assez d'euros" in capsys.readouterr().out


def test_essai_stop_impossible_a_poser_revend_tout_de_suite_et_le_dit(tmp_path, capsys):
    ch, fk = chemins(tmp_path, cle=True, verifie=True), marche()
    fk.pannes["AddOrder"] = [None, None, None] + [("erreur", "EOrder:Trading agreement required")] * 3
    assert _essai(ch, fk) == 1
    sortie = capsys.readouterr().out
    assert "ESSAI_ECHEC" in sortie and "impossible à poser" in sortie and "il ne reste rien d'ouvert" in sortie
    assert float(fk.soldes.get("XXBT", 0)) == 0 and not [o for o in fk.ordres.values() if o["status"] == "open"]
    assert not kr.lire_json(ch.etat("reel"), {})["positions"]


def test_essai_interrompu_apres_l_achat_la_position_reste_geree_par_le_module(tmp_path, capsys):
    ch, fk = chemins(tmp_path, cle=True, verifie=True), marche()
    fk.pannes["CancelOrder"] = [("erreur", "EService:Unavailable")] * 3                   # le stop ne peut pas etre retire
    assert _essai(ch, fk) == 1 and "ESSAI_INCOMPLET" in capsys.readouterr().out
    e = kr.lire_json(ch.etat("reel"), {})
    assert list(e["positions"]) == ["XXBTZEUR"] and e["positions"]["XXBTZEUR"]["stop_txid"]
    assert [o for o in fk.ordres.values() if o["status"] == "open" and o["descr"]["ordertype"] == "stop-loss"]
    assert kr.choisir_mode(ch, fk.t)[:2] == ("reel", False)                               # gestion seule, sans achat
    passer(ch, fk)                                                                        # le passage suivant finit la sortie
    assert not kr.lire_json(ch.etat("reel"), {})["positions"] and float(fk.soldes.get("XXBT", 0)) == 0


# ---------------------------------------------------------------------------------------------------------------------
# Filtre facultatif « oi » du 01/12/2026 : positions ouvertes du contrat BTC de Kraken Futures
# ---------------------------------------------------------------------------------------------------------------------
def contrats(fk, fin, debut, jour=MINUIT - JOUR):
    """Positions ouvertes en fin de jour : « fin » la veille (jour du signal), « debut » sept jours plus tot ; le jour
    en cours porte une valeur absurde qui ne doit jamais etre lue."""
    fk.oi = {jour - 7 * JOUR: debut, jour: fin, jour + JOUR: 999999.0}


def test_oi_eteint_par_defaut_la_mesure_est_lue_et_consignee_mais_ne_bloque_rien(tmp_path):
    fk = marche()
    contrats(fk, fin=900.0, debut=1000.0)
    ch = chemins(tmp_path)
    assert kr.charger_reglages(ch)["oi"] == 0
    mot = passer(ch, fk)
    assert list(mot.e["positions"]) == ["AAAEUR"] and mot.e["positions"]["AAAEUR"]["oi"] == -10.0
    assert mot.e["resume"]["oi"] == -10.0 and mot.e["resume"]["oi_bloque"] is False
    appels = [a for a in fk.appels if a[0] == "contrats"]
    assert len(appels) == 1 and appels[0][1].endswith("/PF_XBTUSD/open-interest") and appels[0][2]["interval"] == "86400"


def test_oi_allume_positions_ouvertes_en_baisse_aucun_achat_et_c_est_dit(tmp_path, capsys):
    fk = marche()
    contrats(fk, fin=900.0, debut=1000.0)
    ch = chemins(tmp_path, oi=1)
    mot = passer(ch, fk)
    assert not mot.e["positions"] and mot.e["resume"]["oi_bloque"] is True and mot.e["jour_traite"] == MINUIT - JOUR
    assert "filtre des contrats BTC" in mot.e["resume"]["entrees"] and "-10.0 %" in mot.e["resume"]["entrees"]
    assert not [a for a in fk.appels if a[0] == "prive"]
    assert kr.cmd_etat(ch, horloge=fk.horloge) == 0
    assert "AUCUN ACHAT ce jour-là" in capsys.readouterr().out


def test_oi_allume_positions_ouvertes_en_hausse_l_achat_se_fait(tmp_path):
    fk = marche()
    contrats(fk, fin=1100.0, debut=1000.0)
    mot = passer(chemins(tmp_path, oi=1), fk)
    assert list(mot.e["positions"]) == ["AAAEUR"] and mot.e["positions"]["AAAEUR"]["oi"] == 10.0
    assert "+10.0 % sur 7 jours" in mot.e["resume"]["entrees"]


@pytest.mark.parametrize("cas", ["panne", "vide", "trou", "zero", "illisible"])
def test_oi_allume_mesure_absente_ou_illisible_le_filtre_est_ignore_et_le_passage_continue(tmp_path, cas):
    fk = marche()
    if cas == "panne":
        fk.oi_panne = True
    elif cas == "trou":
        fk.oi = {MINUIT - JOUR: 900.0}                       # la valeur d'il y a sept jours manque
    elif cas == "zero":
        contrats(fk, fin=900.0, debut=0.0)
    elif cas == "illisible":
        contrats(fk, fin="?", debut=1000.0)
    mot = passer(chemins(tmp_path, oi=1), fk)
    assert list(mot.e["positions"]) == ["AAAEUR"] and mot.e["positions"]["AAAEUR"]["oi"] is None
    assert mot.e["resume"]["oi"] is None and "filtre ignoré" in mot.e["resume"]["entrees"]


def test_oi_n_est_pas_lu_quand_aucun_achat_n_est_possible_et_ne_gene_pas_les_sorties(tmp_path):
    fk = marche(btc_pente=-0.002)                              # BTC sous sa moyenne : le filtre de base suffit
    contrats(fk, fin=900.0, debut=1000.0)
    mot = passer(chemins(tmp_path, oi=1), fk)
    assert not mot.e["positions"] and not [a for a in fk.appels if a[0] == "contrats"]
    fk = marche()                                              # une position ouverte puis les contrats se vident
    contrats(fk, fin=1100.0, debut=1000.0)
    ch = chemins(tmp_path / "b", oi=1, positions=1)
    os.makedirs(str(tmp_path / "b"), exist_ok=True)
    mot = passer(ch, fk)
    assert list(mot.e["positions"]) == ["AAAEUR"]
    fk.jour_suivant(AAAEUR=(11.5, 11.5, 8.0, 8.5))             # le stop saute chez le faux Kraken
    contrats(fk, fin=500.0, debut=1000.0, jour=MINUIT)
    mot = passer(ch, fk)
    assert not mot.e["positions"] and mot.e["clos"][-1]["oi"] == 10.0


def test_oi_reglage_borne_entier_et_reversible(tmp_path, capsys):
    ch = chemins(tmp_path)
    assert kr.cmd_regler(ch, "oi", "1") == 0 and kr.charger_reglages(ch)["oi"] == 1
    assert kr.cmd_regler(ch, "oi", "2") == 1 and kr.cmd_regler(ch, "oi", "0,5") == 1
    assert kr.charger_reglages(ch)["oi"] == 1
    assert kr.cmd_regler(ch, "oi", "0") == 0 and kr.charger_reglages(ch)["oi"] == 0
    kr.ecrire_json(ch.reglages, {"oi": "n'importe quoi"})
    assert kr.charger_reglages(ch)["oi"] == 0
    assert kr.cmd_regler(ch, "inconnu", "1") == 1 and "filtre des contrats BTC" in capsys.readouterr().out


def test_oi_signaux_affiche_la_mesure_sans_rien_modifier(tmp_path, capsys):
    fk = marche()
    contrats(fk, fin=900.0, debut=1000.0)
    ch = chemins(tmp_path, oi=1)
    avant = sorted(os.listdir(str(tmp_path)))
    assert kr.cmd_signaux(ch, transport=fk.transport, dormir=fk.dormir, horloge=fk.horloge) == 0
    sortie = capsys.readouterr().out
    assert "positions ouvertes -10.0 % sur 7 jours -> AUCUN ACHAT (positions ouvertes en baisse)" in sortie
    assert sorted(os.listdir(str(tmp_path))) == avant and not [a for a in fk.appels if a[0] == "prive"]
    fk.oi_panne = True
    assert kr.cmd_signaux(ch, transport=fk.transport, dormir=fk.dormir, horloge=fk.horloge) == 0
    assert "mesure indisponible -> filtre ignoré" in capsys.readouterr().out
    kr.cmd_regler(ch, "oi", "0")
    capsys.readouterr()
    fk.oi_panne = False
    assert kr.cmd_signaux(ch, transport=fk.transport, dormir=fk.dormir, horloge=fk.horloge) == 0
    assert "-> filtre éteint" in capsys.readouterr().out


def test_oi_les_contrats_ne_sont_jamais_appeles_avec_la_cle(tmp_path):
    fk = marche()
    contrats(fk, fin=1100.0, debut=1000.0)
    vus = []

    def espion(url, donnees=None, entetes=None, delai=20):
        if "futures.kraken.com" in url:
            vus.append((donnees, entetes))
        return fk.transport(url, donnees, entetes, delai)
    mot, _ = kr.construire(reel(tmp_path, oi=1), transport=espion, dormir=fk.dormir, horloge=fk.horloge, alerter=lambda t: None)
    mot.passage()
    assert vus == [(None, None)] and list(mot.e["positions"]) == ["AAAEUR"]


# ---------------------------------------------------------------------------------------------------------------------
# Portefeuille temoin et veille du 01/12/2026
# ---------------------------------------------------------------------------------------------------------------------
def test_temoin_toujours_a_blanc_meme_si_on_lui_donne_cle_verification_et_interrupteur(tmp_path):
    ch = reel(tmp_path)
    t = kr.chemins_temoin(ch)
    assert t.dossier == str(tmp_path / "temoin") and t.temoin and t.cle != ch.cle
    kr.ecrire_json(t.cle, {"cle": CLE, "secret": SECRET}, prive=True)                    # tout ce qu'il faudrait pour le reel
    kr.ecrire_json(t.verif, {"ok": True, "empreinte": kr.empreinte(CLE), "quand": T})
    kr.ecrire_json(t.reglages, {"reel": True})
    assert kr.choisir_mode(t, T)[0] == "blanc" and kr.choisir_mode(ch, T)[0] == "reel"
    fk = marche()
    mot = passer(t, fk)
    assert mot.mode == "blanc" and list(mot.e["positions"]) == ["AAAEUR"]
    assert not [a for a in fk.appels if a[0] == "prive"] and not fk.ordres
    assert os.path.exists(t.etat("blanc")) and not os.path.exists(t.etat("reel"))
    assert not os.path.exists(ch.etat("reel")) and not os.path.exists(ch.etat("blanc"))   # le compte principal n'est pas touche


def test_temoin_a_ses_propres_reglages_filtre_eteint_et_huit_positions(tmp_path):
    ch = chemins(tmp_path, oi=1, positions=1)
    t = kr.chemins_temoin(ch)
    assert kr.charger_reglages(t)["oi"] == 0 and kr.charger_reglages(t)["positions"] == 8
    fk = marche(cassures=("AAAEUR", "EEEEUR"))
    contrats(fk, fin=900.0, debut=1000.0)
    assert not passer(ch, fk).e["positions"]                                             # filtre allume : rien
    mot = passer(t, fk)
    assert sorted(mot.e["positions"]) == ["AAAEUR", "EEEEUR"] and mot.e["positions"]["AAAEUR"]["oi"] == -10.0
    assert kr.cmd_regler(t, "positions", "3") == 0
    assert kr.charger_reglages(t)["positions"] == 3 and kr.charger_reglages(ch)["positions"] == 1


def test_temoin_en_ligne_de_commande_refuse_tout_ce_qui_touche_a_l_argent(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("KRAKEN_REEL_DOSSIER", str(tmp_path))
    monkeypatch.setenv("KRAKEN_REEL_CLE", str(tmp_path / "cle.json"))
    for commande in ("cle", "reel", "essai", "liquider", "verifier", "blanc", "veille", "signaux"):
        assert kr.main(["temoin", commande]) == 1
        assert "toujours à blanc" in capsys.readouterr().out
    assert kr.main(["temoin"]) == 0
    sortie = capsys.readouterr().out
    assert "portefeuille témoin" in sortie and "Clé Kraken : aucune" in sortie
    assert kr.main(["temoin", "regler", "positions", "4"]) == 0
    assert json.load(open(str(tmp_path / "temoin" / "kraken_reel_reglages.json")))["positions"] == 4
    assert not os.path.exists(str(tmp_path / "kraken_reel_reglages.json"))


def veiller(ch, t, messages, panne=False):
    def envoyer(texte):
        if panne:
            raise OSError("Telegram injoignable")
        messages.append(texte)
    return kr.cmd_veille(ch, horloge=lambda: t, alerter=envoyer)


def test_veille_previent_une_fois_quand_les_passages_s_arretent_puis_rappelle_et_annonce_la_reprise(tmp_path, capsys):
    ch, fk, m = chemins(tmp_path), marche(), []
    passer(ch, fk)
    assert veiller(ch, T + 3600, m) == 0 and len(m) == 1 and m[0].startswith("Kraken — résumé de la semaine")
    del m[:]
    veiller(ch, T + 2 * 3600, m)
    assert m == []                                                                       # 2 h sans passage : rien
    veiller(ch, T + 4 * 3600, m)
    assert len(m) == 1 and "Aucun passage réussi depuis 4 h" in m[0] and m[0].startswith("[Kraken à blanc")
    veiller(ch, T + 5 * 3600, m)
    veiller(ch, T + 20 * 3600, m)
    assert len(m) == 1                                                                   # pas de repetition avant 24 h
    veiller(ch, T + 29 * 3600, m)
    assert len(m) == 2 and "depuis 29 h" in m[1]
    fk.jour_suivant()
    fk.t = T + 30 * 3600
    passer(ch, fk)
    veiller(ch, T + 30 * 3600 + 60, m)
    assert len(m) == 3 and "repris" in m[2]
    veiller(ch, T + 30 * 3600 + 1800, m)
    assert len(m) == 3


def test_veille_envoi_impossible_l_alerte_est_retentee_au_tour_suivant(tmp_path, capsys):
    ch, fk, m = chemins(tmp_path), marche(), []
    passer(ch, fk)
    veiller(ch, T + 60, m)
    del m[:]
    assert veiller(ch, T + 5 * 3600, m, panne=True) == 0 and m == []
    assert "Envoi Telegram impossible" in capsys.readouterr().out
    veiller(ch, T + 6 * 3600, m)
    assert len(m) == 1 and "depuis 6 h" in m[0]


def test_veille_resume_une_fois_par_semaine_le_lundi_matin_avec_le_temoin(tmp_path, capsys):
    ch, fk, m = reel(tmp_path, oi=1), marche(), []
    contrats(fk, fin=1100.0, debut=1000.0)
    passer(ch, fk)
    passer(kr.chemins_temoin(ch), fk)
    lundi7 = MINUIT + JOUR + 7 * 3600                                                    # lundi 30/11/2026, 7 h UTC
    veiller(ch, T + 600, m)
    assert len(m) == 1
    r = m[0]
    assert "Mode RÉEL" in r and "achats permis" in r and "+10.0 % sur 7 jours (filtre allumé)" in r
    assert "Positions ouvertes : 1 sur 8 (AAAEUR)" in r and "Trades terminés : 0" in r
    assert "Portefeuille témoin (aucun argent) :" in r and r.count("Positions ouvertes") == 2 and r.count("moyenne 100 jours") == 1
    assert CLE not in r and SECRET not in r
    fk.jour_suivant()
    fk.t = lundi7 - 2 * 3600
    passer(ch, fk)
    passer(kr.chemins_temoin(ch), fk)
    veiller(ch, lundi7 - 3600, m)
    assert len(m) == 1                                                                   # meme semaine : pas de second resume
    veiller(ch, lundi7, m)
    veiller(ch, lundi7 + 3600, m)
    assert len(m) == 2 and m[1].startswith("Kraken — résumé de la semaine")


def test_veille_ne_fait_aucun_appel_a_kraken_et_ne_modifie_aucun_etat(tmp_path, monkeypatch):
    ch, fk = reel(tmp_path), marche()
    passer(ch, fk)
    avant = open(ch.etat("reel")).read()

    def interdit(*a, **k):
        raise AssertionError("la veille ne doit appeler personne d'autre que Telegram")
    monkeypatch.setattr(kr, "transport_http", interdit)
    assert veiller(ch, T + 9 * 3600, []) == 0
    assert open(ch.etat("reel")).read() == avant
    assert "retards" in json.load(open(ch.veille))


# ---------------------------------------------------------------------------------------------------------------------
# Tirelire bitcoin (01/12/2026) : epargne a part du trading, eteinte par defaut
# ---------------------------------------------------------------------------------------------------------------------
BTC = "XXBTZEUR"


def minimum_btc(fk):
    """Ce que coute au pire le plus petit ordre BTC du faux Kraken : prix demande + 0,5 % de marge + 0,8 % de frais."""
    demande = fk.cours(BTC) * (1 + fk.ecart)
    return float(fk.paires[BTC]["ordermin"]) * round(demande * 1.005, 1) * 1.008


def achats_btc(fk):
    return [o for o in fk.ordres.values() if o["descr"]["type"] == "buy" and o["descr"]["pair"] == "XBTEUR"]


def test_tirelire_eteinte_par_defaut_rien_n_est_lu_ni_achete(tmp_path):
    ch, fk = reel(tmp_path / "a"), marche(cassures=())
    for _ in range(4):
        mot = passer(ch, fk)
        fk.jour_suivant()
    t = mot.e["tirelire"]
    assert t["btc"] == 0 and t["cagnotte"] == 0 and t["motif"] == "éteinte" and not fk.ordres_envoyes()
    assert not [1 for g, m, p in fk.appels if m in ("Ticker", "AssetPairs") and p.get("pair") == BTC]
    ch, fk = chemins(tmp_path / "b"), marche(btc_pente=-0.002)                            # ancien fichier d'etat sans tirelire
    e = kr.etat_vide("blanc", T)
    del e["tirelire"]
    kr.ecrire_json(ch.etat("blanc"), e)
    assert passer(ch, fk).e["tirelire"]["motif"] == "éteinte" and [m for _, m, _ in fk.appels] == ["OHLC"]


def test_tirelire_a_blanc_un_versement_par_jour_puis_achat_au_minimum_de_kraken(tmp_path):
    ch, fk, alertes = chemins(tmp_path, tirelire=2), marche(cassures=()), []
    mini = minimum_btc(fk)
    assert 4 < mini < 6
    t = passer(ch, fk, alertes).e["tirelire"]
    assert t["cagnotte"] == 2 and t["btc"] == 0 and "il faut" in t["motif"] and t["minimum"] == pytest.approx(mini, abs=0.02)
    appels = len(fk.appels)
    fk.t += 900
    assert passer(ch, fk, alertes).e["tirelire"]["cagnotte"] == 2 and len(fk.appels) == appels   # ni second versement ni relecture
    fk.jour_suivant()
    assert passer(ch, fk, alertes).e["tirelire"]["cagnotte"] == 4
    fk.jour_suivant()
    mot = passer(ch, fk, alertes)
    t = mot.e["tirelire"]
    achat = t["achats"][0]
    assert len(t["achats"]) == 1 and t["btc"] == pytest.approx(achat["volume"]) and achat["volume"] >= 0.0001
    assert achat["prix"] == pytest.approx(fk.cours(BTC) * 1.001, abs=0.1) and achat["frais"] == pytest.approx(achat["cout"] * 0.008, abs=1e-3)
    assert t["depense"] == pytest.approx(achat["cout"] + achat["frais"], abs=1e-3)
    assert t["cagnotte"] == pytest.approx(6 - t["depense"], abs=1e-3) and 0 <= t["cagnotte"] < mini
    assert len(alertes) == 1 and "à blanc" in alertes[0] and "Tirelire bitcoin : achat" in alertes[0]
    assert all(g in ("public", "contrats") for g, _, _ in fk.appels) and not fk.ordres    # aucun ordre reel, aucune cle
    assert mot.e["pnl_realise"] == 0 and not mot.e["positions"] and not mot.e["clos"]      # ce n'est pas un trade


def test_tirelire_reelle_l_ordre_et_les_chiffres_viennent_de_kraken(tmp_path):
    ch, fk, alertes = reel(tmp_path, tirelire=6), marche(cassures=()), []
    mot = passer(ch, fk, alertes)
    t = mot.e["tirelire"]
    envoyes = fk.ordres_envoyes()
    assert len(envoyes) == 1 and envoyes[0]["type"] == "buy" and envoyes[0]["ordertype"] == "limit"
    assert envoyes[0]["timeinforce"] == "IOC" and envoyes[0]["pair"] == "XBTEUR" and envoyes[0]["oflags"] == "fciq"
    assert float(envoyes[0]["volume"]) * float(envoyes[0]["price"]) * 1.008 <= 6.0         # jamais plus que la cagnotte
    o = fk.ordres[t["achats"][0]["txid"]]
    assert t["btc"] == pytest.approx(float(o["vol_exec"])) == pytest.approx(float(fk.soldes["XXBT"]))
    assert t["depense"] == pytest.approx(float(o["cost"]) + float(o["fee"]), abs=1e-3)
    assert float(fk.soldes["ZEUR"]) == pytest.approx(1000 - t["depense"], abs=1e-3)
    assert t["cagnotte"] == pytest.approx(6 - t["depense"], abs=1e-3) and t["intention"] is None
    assert "[KRAKEN RÉEL] Tirelire bitcoin : achat" in alertes[0] and len(alertes) == 1
    assert mot.e["pnl_realise"] == 0 and mot.e["resume"]["resultat"] == 0                  # hors de la perte maximale
    assert not [o for o in fk.ordres.values() if o["status"] == "open"]                    # aucun stop, aucun ordre en attente
    fk.t += 3700
    assert len(passer(ch, fk, alertes).e["tirelire"]["achats"]) == 1                       # la cagnotte est vide : rien de plus


def test_tirelire_respecte_la_reserve_d_euros_et_ne_prend_pas_plus_d_une_semaine_d_avance(tmp_path):
    ch, fk = reel(tmp_path / "a", tirelire=6), marche(cassures=())
    fk.soldes["ZEUR"] = "12.0000"
    t = passer(ch, fk).e["tirelire"]
    assert not fk.ordres_envoyes() and "pas assez d'euros libres" in t["motif"] and t["cagnotte"] == 6
    fk.soldes["ZEUR"] = "17.0000"
    fk.t += 900
    assert not fk.ordres_envoyes() and not passer(ch, fk).e["tirelire"]["achats"]          # pas avant une heure
    fk.t += 3600
    t = passer(ch, fk).e["tirelire"]
    assert len(t["achats"]) == 1 and float(fk.soldes["ZEUR"]) >= 10.0                      # la reserve de 10 EUR est intacte
    ch, fk = reel(tmp_path / "b", tirelire=1, tirelire_reserve=50), marche(cassures=())
    fk.soldes["ZEUR"] = "20.0000"
    for _ in range(30):
        mot = passer(ch, fk)
        fk.jour_suivant()
    assert not fk.ordres_envoyes() and 2 * minimum_btc(fk) - 0.1 <= mot.e["tirelire"]["cagnotte"] <= 2 * minimum_btc(fk) + 1.1


def test_tirelire_part_des_gains_seulement_au_dessus_du_plus_haut_resultat(tmp_path):
    ch, fk = reel(tmp_path, risque=5, plafond=2000, tirelire_part=50), marche()
    passer(ch, fk)
    prix = 11.5
    for _ in range(15):
        fk.jour_suivant(AAAEUR=(prix, prix + 0.65, prix - 0.05, prix + 0.6))
        prix += 0.6
        mot = passer(ch, fk)
        assert mot.e["tirelire"]["cagnotte"] == 0 and not achats_btc(fk)                   # un gain latent ne compte pas
    fk.jour_suivant(AAAEUR=(prix, prix, 13.4, 13.5))
    mot = passer(ch, fk)
    gain, t = mot.e["clos"][0]["pnl"], mot.e["tirelire"]
    assert gain > 2 * minimum_btc(fk) and t["sommet"] == pytest.approx(gain, abs=1e-3)
    assert len(achats_btc(fk)) == 1 and t["depense"] + t["cagnotte"] == pytest.approx(gain / 2, abs=1e-3)
    assert float(fk.soldes["XXBT"]) == pytest.approx(t["btc"]) and float(fk.soldes.get("AAA", 0)) == pytest.approx(0, abs=1e-7)
    mis = t["depense"] + t["cagnotte"]
    for resultat, attendu in ((gain - 3, mis), (gain - 1, mis), (gain + 1, mis + 0.5)):   # une perte, un retour partiel, un nouveau plus haut
        e = kr.lire_json(ch.etat("reel"), None)
        e["pnl_realise"] = resultat
        kr.ecrire_json(ch.etat("reel"), e)
        fk.t += 900
        t = passer(ch, fk).e["tirelire"]
        assert t["depense"] + t["cagnotte"] == pytest.approx(attendu, abs=1e-3)


def test_tirelire_reponse_perdue_l_achat_est_retrouve_et_compte_une_seule_fois(tmp_path):
    ch, fk, alertes = reel(tmp_path / "a", tirelire=6), marche(cassures=()), []
    fk.pannes["AddOrder"] = ["reponse_perdue"]
    t = passer(ch, fk, alertes).e["tirelire"]
    assert t["intention"] and t["intention"]["txid"] is None and t["btc"] == 0 and any("aucun second envoi" in a for a in alertes)
    fk.t += 900
    t = passer(ch, fk, alertes).e["tirelire"]
    assert len(fk.ordres_envoyes("buy")) == 1 and t["intention"] is None and len(t["achats"]) == 1
    assert t["btc"] == pytest.approx(float(fk.soldes["XXBT"]))
    ch, fk = reel(tmp_path / "b", tirelire=6), marche(cassures=())                         # la demande n'arrive pas chez Kraken
    fk.pannes["AddOrder"] = ["coupure"]
    assert passer(ch, fk).e["tirelire"]["intention"]
    fk.t += 300
    assert passer(ch, fk).e["tirelire"]["intention"] and not fk.ordres                     # dix minutes de patience avant de conclure
    fk.t += 600
    t = passer(ch, fk).e["tirelire"]
    assert t["intention"] is None and t["btc"] == 0 and not fk.ordres and t["cagnotte"] == 6
    fk.t += 3600
    t = passer(ch, fk).e["tirelire"]
    assert len(fk.ordres) == 1 and len(t["achats"]) == 1 and t["btc"] == pytest.approx(float(fk.soldes["XXBT"]))


def test_tirelire_pas_de_second_achat_tant_que_le_premier_n_est_pas_eclairci(tmp_path):
    ch, fk = reel(tmp_path, tirelire=6), marche(cassures=())
    fk.partiel = 0                                                                        # ordre pris par Kraken, rien d'execute...
    fk.priv_CancelOrder = lambda p: {"count": 1}                                          # ...et qui reste « ouvert » chez Kraken
    e = kr.etat_vide("reel", T)
    e["tirelire"] = dict(kr.TIRELIRE_VIDE, achats=[], cagnotte=6.0, jour=MINUIT, sommet=0.0,
                         intention={"ref": 77, "quand": T - 5000, "volume": 0.0001, "txid": "OFAUX1-AAAAA-000001"})
    kr.ecrire_json(ch.etat("reel"), e)
    fk.ordres["OFAUX1-AAAAA-000001"] = {"status": "open", "userref": 77, "vol": "0.00010000", "vol_exec": "0.00000000",
                                        "cost": "0.00000", "fee": "0.00000", "price": "0", "opentm": T - 5000, "oflags": "fciq",
                                        "descr": {"pair": "XBTEUR", "type": "buy", "ordertype": "limit", "price": "50000.0"}}
    t = passer(ch, fk).e["tirelire"]
    assert t["intention"]["txid"] == "OFAUX1-AAAAA-000001" and not fk.ordres_envoyes() and t["btc"] == 0 and t["cagnotte"] == 6


def test_tirelire_achat_partiel_ou_refuse(tmp_path):
    ch, fk = reel(tmp_path / "a", tirelire=12), marche(cassures=())
    fk.partiel = 0.5
    t = passer(ch, fk).e["tirelire"]
    o = list(fk.ordres.values())[0]
    assert t["btc"] == pytest.approx(float(o["vol_exec"])) and t["btc"] == pytest.approx(float(o["vol"]) / 2, abs=1e-8)
    assert t["cagnotte"] == pytest.approx(12 - float(o["cost"]) - float(o["fee"]), abs=1e-3)     # le reste attend
    ch, fk = reel(tmp_path / "b", tirelire=6), marche(cassures=())
    fk.pannes["AddOrder"] = [("erreur", "EOrder:Insufficient funds")]
    t = passer(ch, fk).e["tirelire"]
    assert t["btc"] == 0 and t["intention"] is None and t["cagnotte"] == 6 and "refusé" in t["motif"]
    ch, fk = reel(tmp_path / "c", tirelire=6), marche(cassures=())
    fk.prix[BTC] = fk.cours(BTC)
    fk.ecart = 0.02                                                                       # ecart achat-vente de 4 %
    t = passer(ch, fk).e["tirelire"]
    assert not fk.ordres and "écart" in t["motif"]


def test_tirelire_le_trading_ne_vend_jamais_le_bitcoin_de_la_tirelire(tmp_path):
    ch, fk = reel(tmp_path, tirelire=8), marche(cassures=())
    dernier = fk.jours[BTC][-1][4]
    fk.jours[BTC][-1][1:5] = [dernier, dernier * 1.11, dernier * 0.998, dernier * 1.10]   # le bitcoin casse son plus haut
    mot = passer(ch, fk)
    pos, t = mot.e["positions"][BTC], mot.e["tirelire"]
    assert t["btc"] > 0 and pos["volume"] > 0 and fk.ordres[pos["stop_txid"]]["status"] == "open"
    assert float(fk.ordres[pos["stop_txid"]]["vol"]) == pytest.approx(pos["volume"])       # le stop ne couvre que le trade
    assert float(fk.soldes["XXBT"]) == pytest.approx(pos["volume"] + t["btc"])
    fk.declencher(BTC, pos["stop"] * 0.997)
    fk.t += 900
    mot = passer(ch, fk)
    assert not mot.e["positions"] and mot.e["clos"][0]["motif"] == "stop" and mot.e["clos"][0]["vendu"] == pytest.approx(pos["volume"])
    assert float(fk.soldes["XXBT"]) == pytest.approx(t["btc"], abs=1e-9) and mot.e["tirelire"]["btc"] == t["btc"]
    ch2, fk2 = reel(tmp_path / "a", tirelire=8), marche(cassures=())                       # meme chose avec « liquider »
    fk2.jours[BTC][-1][1:5] = [dernier, dernier * 1.11, dernier * 0.998, dernier * 1.10]
    t2 = passer(ch2, fk2).e["tirelire"]
    assert kr.cmd_liquider(ch2, lire=lambda q: "VENDRE", transport=fk2.transport, dormir=fk2.dormir, horloge=fk2.horloge,
                           alerter=lambda x: None) == 0
    assert float(fk2.soldes["XXBT"]) == pytest.approx(t2["btc"], abs=1e-9) and t2["btc"] > 0


def test_tirelire_aucun_achat_pendant_un_arret_definitif_ni_interrupteur_retire(tmp_path):
    ch, fk = reel(tmp_path / "a", tirelire=6), marche(cassures=())
    open(ch.stop("reel"), "w").write("arrêt")
    t = passer(ch, fk).e["tirelire"]
    assert not fk.ordres_envoyes() and "arrêt définitif" in t["motif"] and t["btc"] == 0
    ch, fk = reel(tmp_path / "b", tirelire=6), marche(cassures=())
    mot, _ = kr.construire(ch, transport=fk.transport, dormir=fk.dormir, horloge=fk.horloge, alerter=lambda x: None)
    mot.achats = False
    mot.passage()
    assert not fk.ordres_envoyes() and "interrupteur" in mot.e["tirelire"]["motif"]


def test_tirelire_eteinte_la_cagnotte_est_abandonnee_le_bitcoin_reste(tmp_path, capsys):
    ch, fk = chemins(tmp_path, tirelire=7), marche(cassures=())
    t = passer(ch, fk).e["tirelire"]
    btc = t["btc"]
    assert btc > 0 and t["cagnotte"] > 0
    assert kr.cmd_tirelire_eteindre(ch) == 0 and not kr.tirelire_allumee(kr.charger_reglages(ch))
    fk.jour_suivant()
    appels = len([1 for g, m, p in fk.appels if p.get("pair") == BTC and m != "OHLC"])
    t = passer(ch, fk).e["tirelire"]
    assert t["cagnotte"] == 0 and t["btc"] == btc and t["motif"] == "éteinte"
    assert len([1 for g, m, p in fk.appels if p.get("pair") == BTC and m != "OHLC"]) == appels
    capsys.readouterr()
    assert kr.cmd_tirelire(ch, transport=fk.transport, dormir=fk.dormir, horloge=fk.horloge) == 0
    sortie = capsys.readouterr().out
    assert "éteinte" in sortie and "%.8f BTC en 1 achat" % btc in sortie and "Valeur aujourd'hui" in sortie
    assert "ne revend jamais" in sortie and "à blanc" in sortie


def test_tirelire_une_panne_ne_gene_pas_le_passage(tmp_path):
    ch, fk = reel(tmp_path), marche(cassures=())
    passer(ch, fk)
    assert kr.cmd_regler(ch, "tirelire", "6") == 0
    fk.pannes["Ticker"] = ["coupure"] * 3
    fk.t += 900
    mot = passer(ch, fk)
    assert mot.e["dernier_passage"] == int(fk.t) and mot.e["echecs"] == 0 and any("Tirelire bitcoin" in x for x in mot.lignes)
    assert not fk.ordres_envoyes() and mot.e["tirelire"]["cagnotte"] == 6
    fk.t += 900
    assert len(passer(ch, fk).e["tirelire"]["achats"]) == 1


def test_tirelire_reglages_bornes_commandes_et_affichages(tmp_path, capsys, monkeypatch):
    ch = reel(tmp_path)
    assert kr.cmd_regler(ch, "tirelire", "25") == 1 and kr.cmd_regler(ch, "tirelire_part", "150") == 1
    assert kr.cmd_regler(ch, "tirelire_reserve", "-1") == 1 and not kr.tirelire_allumee(kr.charger_reglages(ch))
    capsys.readouterr()
    assert kr.cmd_regler(ch, "tirelire", "1,5") == 0
    assert "ARGENT RÉEL" in capsys.readouterr().out
    assert kr.cmd_regler(ch, "tirelire_part", "50") == 0 and kr.cmd_regler(ch, "tirelire_reserve", "20") == 0
    r = kr.charger_reglages(ch)
    assert (r["tirelire"], r["tirelire_part"], r["tirelire_reserve"]) == (1.5, 50.0, 20.0)
    assert kr.texte_tirelire(r) == "1.5 EUR par jour + 50 % des gains réalisés, en laissant 20 EUR libres pour le trading"
    kr.ecrire_json(ch.reglages, dict(kr.lire_json(ch.reglages, {}), tirelire=9999, tirelire_part="x"))
    r = kr.charger_reglages(ch)
    assert r["tirelire"] == 20.0 and r["tirelire_part"] == 0.0 and r["reel"] is True       # bornes meme si le fichier est modifie
    fk = marche(cassures=())
    passer(ch, fk)
    capsys.readouterr()
    assert kr.cmd_etat(ch, horloge=fk.horloge) == 0
    sortie = capsys.readouterr().out
    assert "Tirelire bitcoin : 20 EUR par jour" in sortie and "BTC mis de côté en 1 achat" in sortie
    assert "tirelire" not in [x for x in sortie.splitlines() if x.startswith("Réglages")][0]
    assert any("Tirelire bitcoin" in x for x in kr._resume_compte(ch, fk.t, fk.t - 7 * JOUR))
    monkeypatch.setenv("KRAKEN_REEL_DOSSIER", str(tmp_path))
    monkeypatch.setenv("KRAKEN_REEL_CLE", str(tmp_path / "cle.json"))
    assert kr.main(["tirelire", "eteindre"]) == 0 and kr.main(["tirelire", "autre"]) == 1
    assert not kr.tirelire_allumee(kr.charger_reglages(ch))
    assert not any("Tirelire" in x for x in kr._resume_compte(chemins(tmp_path / "a"), fk.t, 0))
    capsys.readouterr()
    assert kr.main(["temoin", "regler", "tirelire", "2"]) == 0                              # le temoin peut l'essayer sans argent
    assert "à blanc" in capsys.readouterr().out and kr.charger_reglages(kr.chemins_temoin(ch))["tirelire"] == 2.0
    assert not kr.tirelire_allumee(kr.charger_reglages(ch))
