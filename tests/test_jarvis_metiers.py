"""Tests hors ligne du 29/12/2026 : les six metiers de Jarvis (jarvis_metiers.py) et leur installateur.
Aucun appel reseau : Jarvis, Telegram, le calendrier et Kraken sont remplaces par des fonctions."""
import calendar
import json
import os
import sys
import time

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import installer_jarvis_lecteur as IL  # noqa: E402
import installer_jarvis_metiers as INST  # noqa: E402
import jarvis_lecteur as JL  # noqa: E402
import jarvis_metiers as JM  # noqa: E402

UNIV = {"BTC": ["Bitcoin"], "ETH": ["Ethereum", "Ether"], "SOL": ["Solana"], "TRX": ["TRON"], "AVAX": ["Avalanche"]}
T0 = float(calendar.timegm((2026, 12, 29, 10, 0, 0)))      # mardi 29/12/2026, 10:00 UTC = 11:00 a Paris


def _local(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def _utc(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts))


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    bot = tmp_path / "bot"
    bot.mkdir()
    maison = tmp_path / "home"
    (maison / ".openjarvis").mkdir(parents=True)
    for nom in ("NOTES", "REGLAGE", "CARNET", "ENV"):
        monkeypatch.setattr(JL, nom, str(bot / os.path.basename(getattr(JL, nom))))
    monkeypatch.setattr(JM, "DOSSIER", str(bot))
    monkeypatch.setattr(JM, "ETAT", str(bot / "jarvis_metiers.json"))
    monkeypatch.setattr(JM, "LECONS", str(bot / "jarvis_lecons.json"))
    monkeypatch.setenv("HOME", str(maison))
    for cle in ("JARVIS_LECTEUR", "JARVIS_METIERS", "JARVIS_MATIN", "JARVIS_FICHE", "JARVIS_LECONS", "JARVIS_FAITS_IA",
                "JARVIS_MATIN_HEURE", "JARVIS_TELEGRAM_API"):
        monkeypatch.delenv(cle, raising=False)
    monkeypatch.setattr(JL, "univers", lambda: UNIV)
    monkeypatch.setattr(JM, "faits_places", lambda pf=None: [])
    monkeypatch.setattr(JM, "_pid_jarvis", lambda: "100")
    return bot


def _ecrire(chemin, objet):
    with open(str(chemin), "w", encoding="utf-8") as f:
        if isinstance(objet, str):
            f.write(objet)
        else:
            json.dump(objet, f)


def _jarvis(regle):
    """Faux Jarvis : regle(consigne, question) -> texte (None = panne). Rend (poster, requetes vues)."""
    vus = []

    def poster(url, corps, delai):
        vus.append(corps)
        r = regle(corps["messages"][0]["content"], corps["messages"][-1]["content"])
        if r is None:
            raise OSError("pas de reponse")
        return {"choices": [{"message": {"content": r}}]}
    return poster, vus


def _portefeuille(bot):
    pf = {"capital_initial": 1000, "liquidites": 820.5, "dernier_tick": _local(T0 - 180),
          "positions": [{"symbole": "SOLUSDT", "nom": "Solana", "strategie": "hausse_hebdo", "montant_eur": 100},
                        {"symbole": "LINKUSDT", "nom": "Chainlink", "strategie": "hausse_hebdo", "montant_eur": 75}],
          "historique": [{"symbole": "AVAXUSDT", "nom": "Avalanche", "gain_eur": -1.02, "raison": "STOP-LOSS (-2.1%)",
                          "date_ouverture": _local(T0 - 9000), "date_fermeture": _local(T0 - 7200)},
                         {"symbole": "XRPUSDT", "nom": "XRP", "gain_eur": 2.31, "raison": "TAKE-PROFIT",
                          "date_ouverture": _local(T0 - 20000), "date_fermeture": _local(T0 - 3600)},
                         {"symbole": "ADAUSDT", "nom": "Cardano", "gain_eur": -5.0, "raison": "STOP-LOSS",
                          "date_ouverture": _local(T0 - 4 * 86400), "date_fermeture": _local(T0 - 3 * 86400)}],
          "trades_fermes": [{"symbole": "XRPUSDT", "nom": "XRP", "gain_eur": 2.31, "raison": "TAKE-PROFIT",
                             "date_ouverture": _local(T0 - 20000), "date_fermeture": _local(T0 - 3600)}]}
    _ecrire(bot / "paper_trading.json", pf)
    return pf


def _carnets(bot):
    porte = [{"ok": False, "raison": "fenetre interdite (3h-5h)", "infos": {"sym": "SOLUSDT", "date": _utc(T0 - 600 * k)}} for k in range(1, 4)]
    porte += [{"ok": False, "raison": "aucun evenement de prix : CUSUM 0.4", "infos": {"sym": "ADAUSDT", "date": _utc(T0 - 900)}},
              {"ok": True, "raison": "", "infos": {"sym": "XRPUSDT", "date": _utc(T0 - 1200)}},
              {"ok": False, "raison": "fenetre interdite", "infos": {"sym": "SOLUSDT", "date": _utc(T0 - 3 * 86400)}}]       # trop vieux
    _ecrire(bot / "porte_entree_log.jsonl", "\n".join(json.dumps(x) for x in porte) + '\n{"ok": false, "raison": "coup')   # derniere ligne coupee
    ent = [{"ts": T0 - 100, "couche": "mtf", "sym": "DOGEUSDT", "armee": True}, {"ts": T0 - 200, "couche": "mtf", "sym": "DOGEUSDT"},
           {"ts": T0 - 300, "couche": "mtf", "sym": "DOGEUSDT", "armee": False}, {"ts": T0 - 5 * 86400, "couche": "mtf", "sym": "DOGEUSDT"}]
    _ecrire(bot / "entonnoir_log.jsonl", "\n".join(json.dumps(x) for x in ent) + "\n")
    _ecrire(bot / "journal_decisions.json", {"decisions": [
        {"date": _local(T0 - 500), "action": "ATTENDRE", "sym": "SOLUSDT", "etape": "analyste"},
        {"date": _local(T0 - 900), "action": "ATTENDRE", "sym": "SOLUSDT", "etape": "analyste"},
        {"date": _local(T0 - 1500), "action": "ATTENDRE", "sym": None, "etape": "porte"},
        {"date": _local(T0 - 2000), "action": "ACHAT", "sym": "XRPUSDT", "etape": "fin"},
        {"date": _local(T0 - 9 * 86400), "action": "ATTENDRE", "etape": "analyste"}]})


# ------------------------------------------------------------------ secrets et controle des phrases
@pytest.mark.parametrize("ligne, interdit", [
    ("url /bot1234567890:AAH9xyzABCDEFGHIJKLMNOPQRSTUVWX_1234/sendMessage", "AAH9xyz"),
    ("chat 99 jeton 1234567890:AAH9xyzABCDEFGHIJKLMNOPQRSTUVWX_1234 fin", "AAH9xyz"),
    ("api_key=abcd1234efgh5678 refuse", "abcd1234efgh5678"),
    ("Authorization: Bearer abcdefgh12345678", "abcdefgh12345678"),
    ("cle sk-proj-abcdefghijklmnop refusee", "abcdefghijklmnop"),
    ("cle gsk_abcdefghijklmnop12 refusee", "abcdefghijklmnop12"),
    ("signature 0123456789abcdef0123456789abcdef0123456789abcdef", "0123456789abcdef0123456789abcdef"),
])
def test_masquer_retire_les_secrets(ligne, interdit):
    assert interdit not in JM.masquer(ligne)


def test_masquer_garde_une_ligne_ordinaire():
    ligne = "[KRAKEN] erreur HTTP 502 sur /0/public/Ticker (essai 5)"
    assert JM.masquer(ligne) == ligne


def test_nombres_normalise():
    assert JM.nombres("perte de 1,50 EUR sur 24 h, RSI 07, 0.30 %") == {"1.5", "24", "7", "0.3"}


@pytest.mark.parametrize("texte, faits, kw, garde", [
    ("Achat trop pres du plus haut : attendre un repli.", "", {}, True),
    ("La perte de 1,02 EUR vient d'un achat au sommet.", "resultat -1.02 EUR", {}, True),
    ("La perte de 12.5 EUR vient d'un achat au sommet.", "resultat -1.02 EUR", {}, False),      # nombre invente
    ("Le bot a gagne 500 EUR ce matin.", "", {}, False),
    ("Le bot est reste prudent sur 24 heures.", "sur 24 h", {"sans_nombre": True}, False),      # aucun nombre permis
    ("INCONNU", "", {}, False),
    ("Je ne sais pas, inconnu pour moi.", "", {}, False),
    ("Oui.", "", {}, False),
    (" ".join(["mot"] * 60), "", {}, False),
    ("", "", {}, False),
    (None, "", {}, False),
    ("<think>je compte 3 choses</think>Le bot a attendu un meilleur moment.", "", {}, True),
])
def test_phrase_sure(texte, faits, kw, garde):
    assert (JM.phrase_sure(texte, faits, **kw) is not None) == garde


def test_phrase_sure_une_seule_ligne_sans_balise():
    p = JM.phrase_sure("**Lecon** :\nacheter moins pres\ndu plus haut.", "")
    assert "\n" not in p and "*" not in p


# ------------------------------------------------------------------ faits du bot
def test_faits_etat_et_24h(dossier):
    _portefeuille(dossier)
    e = JM.faits_etat(T0)
    assert "Capital de départ : 1000 EUR. Liquidités : 820.50 EUR." in e[0] and "175.00 EUR" in e[0]
    assert e[1].startswith("Positions ouvertes : 2 — Solana (hausse_hebdo), Chainlink (hausse_hebdo)")
    assert e[2] == "Dernier passage du bot : il y a 3 min."
    f = JM.faits_24h(T0)
    assert f[0] == "Trades fermés sur 24 h : 2 (1 gagnant, 1 perdant), résultat total +1.29 EUR."     # doublon et vieux trade ecartes
    assert f[1].startswith("- Avalanche : -1.02 EUR") and f[2].startswith("- XRP : +2.31 EUR")


def test_faits_sans_portefeuille(dossier):
    assert JM.faits_etat(T0) == ["Portefeuille : fichier introuvable ou illisible."]
    assert JM.faits_24h(T0) == ["Trades fermés sur 24 h : 0."]
    _ecrire(dossier / "paper_trading.json", "{abime")
    assert JM.faits_etat(T0) == ["Portefeuille : fichier introuvable ou illisible."]


def test_refus_lus_dans_les_carnets(dossier):
    _carnets(dossier)
    r = JM.refus(T0)
    assert (r["porte_total"], r["porte_ok"]) == (5, 1)
    assert r["porte_motifs"]["fenetre interdite"] == 3 and r["porte_motifs"]["aucun evenement de prix"] == 1
    assert r["entonnoir"] == 2 and r["couches"]["mtf"] == 2                 # mesure non armee et vieille ligne ecartees
    assert (r["cerveau"], r["achats"]) == (4, 1) and r["etapes"]["analyste"] == 2
    assert r["par_crypto"]["SOL"]["fenetre interdite"] == 3 and r["par_crypto"]["DOGE"]["filtre mtf"] == 2
    lignes = JM.faits_refus(T0, 24, r)
    assert "Cerveau : 4 décisions, 1 achat." in lignes
    assert "- 2 fois : l'analyste a dit non" in lignes
    assert "Porte d'entrée : 5 passages, 1 ouvert, 4 refusés." in lignes
    assert any(x.startswith("- 3 fois : fenetre interdite — tranche horaire") for x in lignes)
    assert "Filtres d'avant la porte : 2 candidats arrêtés (mtf 2)." in lignes
    par = JM.faits_par_crypto(r)
    assert par[0].startswith("- SOL : 3 refus, surtout « fenetre interdite » (tranche horaire")


def test_refus_sans_carnet(dossier):
    assert JM.faits_refus(T0)[0].startswith("Refus sur 24 h : aucun candidat enregistré")
    assert JM.faits_par_crypto(JM.refus(T0)) == []


@pytest.mark.parametrize("motif, mot", [("fenetre interdite", "tranche horaire"), ("regime turbulent", "agité"),
                                        ("deja 5 positions", "maximal"), ("motif jamais vu", "")])
def test_traduire(motif, mot):
    t = JM.traduire(motif)
    assert (mot in t) if mot else t == ""


# ------------------------------------------------------------------ 3. calendrier
def _feed(*ev):
    from datetime import datetime, timezone
    return lambda: [{"date": datetime.fromtimestamp(ts, timezone.utc).isoformat(), "title": titre, "country": pays, "impact": impact,
                     "forecast": prev} for ts, titre, pays, impact, prev in ev]


def test_calendrier_garde_le_fort_impact_dollar_euro(dossier):
    n = JM.maj_calendrier(T0, _feed((T0 + 4800, "CPI m/m", "USD", "High", "0.3%"), (T0 + 5000, "Trade Balance", "USD", "Low", ""),
                                    (T0 + 6000, "BOJ Policy Rate", "JPY", "High", ""), (T0 + 30 * 3600, "ECB Press Conference", "EUR", "High", ""),
                                    (T0 - 7200, "Vieux", "USD", "High", ""), (T0 + 9 * 86400, "Loin", "USD", "High", "")))
    assert n == 2
    ligne = JM.ligne_calendrier(T0)
    assert "publication a fort impact dans 1 h 20 : USD CPI m/m" in ligne and "CONSULTATIF" in ligne
    assert "ECB" not in ligne                                             # dans 30 h : pas dans les 6 h
    faits = JM.faits_calendrier(T0, expliquer_aussi=True)
    assert len(faits) == 1 and "USD CPI m/m (prévision 0.3%) : mesure de l'inflation" in faits[0]
    assert JM.ligne_calendrier(T0 + 8 * 3600) == ""
    assert JM.ligne_calendrier(T0 + 40 * 3600) == ""                      # releve trop vieux : plus rien


def test_calendrier_panne_garde_l_ancien(dossier):
    JM.maj_calendrier(T0, _feed((T0 + 4800, "CPI m/m", "USD", "High", "")))

    def panne():
        raise OSError("flux coupe")
    assert JM.maj_calendrier(T0 + 60, panne) is None and JM.maj_calendrier(T0 + 60, lambda: []) is None
    assert "CPI" in JM.ligne_calendrier(T0 + 60)


def test_calendrier_pas_redemande_avant_trois_heures(dossier, monkeypatch):
    JM.maj_calendrier(T0, _feed((T0 + 4800, "CPI m/m", "USD", "High", "")))
    import types
    appels = []
    monkeypatch.setitem(sys.modules, "macro_calendar", types.SimpleNamespace(_charger_feed=lambda: appels.append(1) or []))
    assert JM.maj_calendrier(T0 + 3600) == 1 and appels == []
    JM.maj_calendrier(T0 + 4 * 3600)
    assert appels == [1]


def test_expliquer_glossaire_puis_jarvis_controle(dossier):
    poster, vus = _jarvis(lambda c, q: "Cette publication mesure l'activite des usines du pays.")
    d = {}
    assert "inflation" in JM.expliquer("Core CPI y/y", d, poster) and vus == []         # glossaire : Jarvis pas appele
    assert JM.expliquer("Empire State Manufacturing Index", d, poster).startswith("lecture de Jarvis, à vérifier : Cette publication")
    JM.expliquer("Empire State Manufacturing Index", d, poster)
    assert len(vus) == 1                                                                # garde en memoire
    poster2, _ = _jarvis(lambda c, q: "Elle vaut 52.3 points en general.")
    assert JM.expliquer("Autre Indice", {}, poster2) == ""                              # nombre : phrase jetee
    poster3, _ = _jarvis(lambda c, q: None)
    assert JM.expliquer("Encore Un", {}, poster3) == ""


# ------------------------------------------------------------------ 4. Kraken
INCIDENTS = {"incidents": [{"name": "TRON (TRX) Funding Delays", "status": "investigating", "created_at": "2026-12-28T22:39:00Z"},
                           {"name": "Gno.land (GNOT) Funding Delays", "status": "identified", "created_at": "2026-12-27T08:00:00Z"},
                           {"name": "Spot trading degraded performance", "status": "monitoring", "created_at": "2026-12-29T09:30:00Z"}]}
FLUX = """<rss><channel>
<item><title><![CDATA[Solana staking fund SOLX is available for trading!]]></title><pubDate>Tue, 29 Dec 2026 08:00:00 +0000</pubDate></item>
<item><title>Vieux jeton is available</title><pubDate>Mon, 21 Dec 2026 08:00:00 +0000</pubDate></item>
<item><title>Sans date</title></item>
</channel></rss>"""


def _url(incidents=INCIDENTS, flux=FLUX):
    def lire(url):
        x = incidents if "incidents" in url else flux
        if x is None:
            raise OSError("coupe")
        return json.dumps(x) if isinstance(x, dict) else x
    return lire


def test_kraken_incidents_et_annonces(dossier):
    assert JM.maj_kraken(T0, _url()) == (3, 2)
    faits = JM.faits_kraken(T0)
    assert faits[0] == "Page d'état de Kraken : 3 incidents en cours."
    assert "- TRON (TRX) Funding Delays (statut investigating, depuis 11 h 21)" in faits
    assert any("annonce du 29/12 : Solana staking fund SOLX" in x for x in faits) and not any("Vieux" in x for x in faits)
    arts = JM.articles_kraken(T0)
    assert [a["titre"] for a in arts] == ["Kraken : Solana staking fund SOLX is available for trading!"] and arts[0]["source"] == "Kraken"


def test_ligne_kraken_seulement_ce_qui_touche_la_crypto(dossier):
    JM.maj_kraken(T0, _url())
    sol = JM.ligne_kraken(["SOLUSDT"], T0)
    assert "Spot trading degraded performance" in sol and "TRON" not in sol and "GNOT" not in sol and "CONSULTATIF" in sol
    trx = JM.ligne_kraken(["TRXUSDT"], T0)
    assert "TRON (TRX) Funding Delays" in trx and "Spot trading" in trx
    JM.maj_kraken(T0, _url({"incidents": INCIDENTS["incidents"][:2]}))
    assert JM.ligne_kraken(["SOLUSDT"], T0) == ""                         # retards de depot d'autres cryptos : rien
    assert JM.ligne_kraken(["SOLUSDT"], T0 + 4 * 3600) == ""              # releve de plus de 3 h : plus presente comme en cours
    assert JM.faits_kraken(T0 + 4 * 3600)[0] == "Page d'état de Kraken : pas lue récemment."


def test_kraken_panne(dossier):
    assert JM.maj_kraken(T0, _url(None, None)) is None
    assert JM.maj_kraken(T0, _url(INCIDENTS, None)) == (3, 0)
    assert JM.maj_kraken(T0 + 60, _url({"incidents": []}, None)) == (0, 0)
    assert JM.faits_kraken(T0 + 60) == ["Page d'état de Kraken : aucun incident en cours."]


def test_lignes_pour_ia_vide_quand_rien_a_dire(dossier):
    assert JM.lignes_pour_ia(["SOLUSDT"], T0) == ""
    assert JL.contexte_pour_ia(["SOLUSDT"], T0) == ""                    # prompt de l'analyste inchange
    JM.maj_calendrier(T0, _feed((T0 + 4800, "CPI m/m", "USD", "High", "")))
    JM.maj_kraken(T0, _url())
    t = JM.lignes_pour_ia(["SOLUSDT"], T0)
    assert t.count("\n") == 1 and t.startswith("CALENDRIER ECONOMIQUE") and "KRAKEN, PAGE D'ETAT OFFICIELLE" in t
    assert JL.contexte_pour_ia(["SOLUSDT"], T0) == t                     # lecteur pas arme : seulement les faits


@pytest.mark.parametrize("cle", ["JARVIS_METIERS", "JARVIS_LECTEUR", "JARVIS_FAITS_IA"])
def test_interrupteurs_coupent_les_faits(dossier, monkeypatch, cle):
    JM.maj_calendrier(T0, _feed((T0 + 4800, "CPI m/m", "USD", "High", "")))
    assert JM.lignes_pour_ia([], T0)
    monkeypatch.setenv(cle, "0")
    assert JM.lignes_pour_ia([], T0) == ""


def test_coupe_par_l_installateur(dossier):
    JM.maj_calendrier(T0, _feed((T0 + 4800, "CPI m/m", "USD", "High", "")))
    d = JM.etat()
    d["coupe"] = True
    JM._sauver(d)
    assert not JM.actif() and JM.lignes_pour_ia([], T0) == "" and JM.tour(T0) == {"coupe": True}
    assert JM.rapide(T0) == {"fiche": "coupee", "matin": "coupe"}


def test_lignes_pour_ia_ne_leve_jamais(dossier, monkeypatch):
    monkeypatch.setattr(JM, "ligne_calendrier", lambda *a: 1 / 0)
    assert JM.lignes_pour_ia(["SOLUSDT"], T0) == ""


# ------------------------------------------------------------------ 1. lecons
def _journal(bot, n=3):
    trades = [{"id": "2026-12-2%d 10:00|AVAXUSDT" % k, "sym": "AVAXUSDT", "gain": -1.02 - k, "strategie": "hausse_hebdo", "raison": "STOP-LOSS",
               "prix_entree": 40.0, "prix_sortie": 39.1, "date_fermeture": "2026-12-2%d 12:00" % k, "post_mortem": "",
               "contexte": {"btc_var_1h": -0.4, "rsi": 71}, "classes": ["achat_sommet"]} for k in range(n)]
    trades += [{"id": "g|XRPUSDT", "sym": "XRPUSDT", "gain": 2.0, "post_mortem": ""},
               {"id": "p|SOLUSDT", "sym": "SOLUSDT", "gain": -3.0, "post_mortem": "Lecon d'origine."},
               {"sym": "ADAUSDT", "gain": -1.0}, "abime"]
    _ecrire(bot / "journal_erreurs.json", {"trades": trades})
    return (bot / "journal_erreurs.json").read_bytes()


BONNE = "Achat trop pres du plus haut pendant que le bitcoin reculait : attendre un repli avant d'entrer."


def test_lecons_rattrapage_plafonne_et_journal_intact(dossier):
    avant = _journal(dossier)
    poster, vus = _jarvis(lambda c, q: BONNE)
    b = JM.rattraper_lecons(T0, poster=poster)
    assert b == {"ecrites": 2, "rejetees": 0, "restantes": 1, "panne": False} and len(vus) == 2
    assert "2026-12-22 10:00|AVAXUSDT" in JM.lecons()["lecons"]             # les plus recentes d'abord
    assert "Trade perdant : AVAXUSDT" in vus[0]["messages"][-1]["content"] and "achat_sommet" in vus[0]["messages"][-1]["content"]
    assert JM.rattraper_lecons(T0 + 60, poster=poster)["ecrites"] == 1
    assert JM.rattraper_lecons(T0 + 120, poster=poster) == {"ecrites": 0, "rejetees": 0, "restantes": 0, "panne": False}
    assert len(vus) == 3                                                     # gagnant, deja explique, sans id : jamais demandes
    assert (dossier / "journal_erreurs.json").read_bytes() == avant
    assert not [f for f in os.listdir(str(dossier)) if f.startswith("journal_erreurs") and f != "journal_erreurs.json"]


def test_lecons_rejet_deux_fois_puis_abandon(dossier):
    _journal(dossier, 1)
    poster, vus = _jarvis(lambda c, q: "La perte de 12.5 EUR vient d'un achat au sommet, il faut attendre.")
    assert JM.rattraper_lecons(T0, poster=poster)["rejetees"] == 1
    assert JM.rattraper_lecons(T0, poster=poster)["rejetees"] == 1
    assert JM.rattraper_lecons(T0, poster=poster) == {"ecrites": 0, "rejetees": 0, "restantes": 0, "panne": False}
    assert len(vus) == 2 and not JM.lecons()["lecons"]["2026-12-20 10:00|AVAXUSDT"].get("texte")


def test_lecons_jarvis_muet_ne_compte_pas_comme_rejet(dossier):
    _journal(dossier)
    poster, vus = _jarvis(lambda c, q: None)
    assert JM.rattraper_lecons(T0, poster=poster) == {"ecrites": 0, "rejetees": 0, "restantes": 3, "panne": True}
    assert len(vus) == 1 and not os.path.exists(JM.LECONS)                  # arret a la premiere panne, rien d'ecrit


@pytest.mark.parametrize("cle", ["JARVIS_LECONS", "JARVIS_METIERS"])
def test_lecons_coupees(dossier, monkeypatch, cle):
    _journal(dossier)
    monkeypatch.setenv(cle, "0")
    poster, vus = _jarvis(lambda c, q: BONNE)
    assert JM.rattraper_lecons(T0, poster=poster)["ecrites"] == 0 and vus == []


def test_avec_lecons_complete_sans_ecraser(dossier):
    _ecrire(JM.LECONS, {"lecons": {"a|AVAXUSDT": {"sym": "AVAXUSDT", "texte": "Lecon de Jarvis.", "t": T0},
                                   "p|SOLUSDT": {"sym": "SOLUSDT", "texte": "Autre.", "t": T0}}})
    trades = [{"id": "a|AVAXUSDT", "post_mortem": ""}, {"id": "p|SOLUSDT", "post_mortem": "Lecon d'origine."}, {"id": "z|XRPUSDT"}]
    res = JM.avec_lecons(trades)
    assert [t.get("post_mortem") for t in res] == ["Lecon de Jarvis.", "Lecon d'origine.", None]
    assert trades[0]["post_mortem"] == ""                                   # l'objet du bot n'est pas modifie
    assert JM.avec_lecons([]) == [] and JM.avec_lecons(None) == []
    _ecrire(JM.LECONS, "{abime")
    assert JM.avec_lecons(trades) == trades
    assert JM.avec_lecons(["texte", 3]) == ["texte", 3]


def test_faits_lecons_sans_doublon(dossier):
    _ecrire(JM.LECONS, {"lecons": {"a": {"sym": "AVAXUSDT", "texte": BONNE, "t": T0 - 60}, "b": {"sym": "AVAXUSDT", "texte": BONNE, "t": T0 - 120},
                                   "c": {"sym": "SOLUSDT", "texte": "Vieille lecon.", "t": T0 - 3 * 86400}, "d": {"sym": "XRPUSDT", "rejets": 2}}})
    assert JM.faits_lecons(T0) == ["- AVAX : " + BONNE]


# ------------------------------------------------------------------ 6. journal
def _jour(k):
    return time.strftime("%Y-%m-%d", time.gmtime(T0 - k * 86400))


def test_journal_compte_par_forme_et_masque(dossier):
    log = dossier / "paper_trading.log"
    _ecrire(log, "tick ok\n[KRAKEN] erreur HTTP 502 sur /0/public/Ticker (essai 1)\n[KRAKEN] erreur HTTP 503 sur /0/public/Ticker (essai 2)\n"
                 "ERREUR-APPRISE : rien\nrequests.exceptions.ConnectionError: /bot1234567890:AAH9xyzABCDEFGHIJKLMNOPQRSTUVWX_1234/sendMessage\n")
    assert JM.relire_journal(T0, ("paper_trading.log", "absent.log")) == 3
    j = JM.etat()["journal"]
    assert j["jours"][_jour(0)]["[KRAKEN] erreur HTTP N sur /N/public/Ticker (essai N)"] == 2
    assert "AAH9xyz" not in json.dumps(j)
    assert JM.relire_journal(T0 + 60, ("paper_trading.log",)) == 0          # rien de neuf : rien de recompte
    with open(str(log), "a", encoding="utf-8") as f:
        f.write("Timeout sur le flux\nValueError: ligne en cours d'ecri")
    assert JM.relire_journal(T0 + 120, ("paper_trading.log",)) == 1         # la ligne sans fin attend
    with open(str(log), "a", encoding="utf-8") as f:
        f.write("ture\n")
    assert JM.relire_journal(T0 + 180, ("paper_trading.log",)) == 1


def test_journal_rotation_repart_du_debut(dossier):
    log = dossier / "paper_trading.log"
    _ecrire(log, "erreur un\n" * 5)
    assert JM.relire_journal(T0, ("paper_trading.log",)) == 5
    _ecrire(log, "erreur deux\n")                                           # fichier plus court : journal vide ou tourne
    assert JM.relire_journal(T0 + 60, ("paper_trading.log",)) == 1


def test_journal_apprentissage_puis_alertes(dossier):
    forme_connue, forme_neuve = "erreur connue", "FATAL base illisible"
    d = {"journal": {"jours": {_jour(0): {forme_connue: 4, forme_neuve: 3}}, "exemples": {forme_neuve: "FATAL base illisible"}}}
    assert JM.inhabituel(T0, d)["apprentissage"] and "comparaison commence" in JM.faits_journal(T0, d, expliquer_aussi=False)[0]
    d["journal"]["jours"].update({_jour(2): {forme_connue: 5}, _jour(3): {forme_connue: 3}})
    r = JM.inhabituel(T0, d)
    assert not r["apprentissage"] and [(a[0], a[1], a[2]) for a in r["alertes"]] == [(forme_neuve, 3, "nouvelle")]
    d["journal"]["jours"][_jour(0)][forme_connue] = 40
    assert any(a[0] == forme_connue and a[2].startswith("plus fréquente (au plus 5") for a in JM.inhabituel(T0, d)["alertes"])
    poster, vus = _jarvis(lambda c, q: "Le programme n'arrive pas a lire sa base de donnees.")
    lignes = JM.faits_journal(T0, d, poster)
    assert lignes[0] == "Journal du bot : 2 formes d'erreur inhabituelles." and any("lecture de Jarvis, à vérifier" in x for x in lignes)
    d["journal"]["jours"][_jour(0)] = {forme_connue: 4}
    assert JM.faits_journal(T0, d)[0].startswith("Journal du bot : rien d'inhabituel")


def test_journal_oublie_les_vieux_jours(dossier):
    d = {"journal": {"jours": {_jour(k): {"vieille forme %d" % k: 1} for k in range(1, 14)}, "exemples": {"vieille forme 13": "x"}}}
    JM._sauver(d)
    JM.relire_journal(T0, ())
    j = JM.etat()["journal"]
    assert len(j["jours"]) == JM.JOURS_GARDES and "vieille forme 13" not in j["exemples"]


# ------------------------------------------------------------------ 5. fiche
def _garde(pid=None):
    d = JM.etat()
    d["fiche"] = {"garde": True}
    if pid:
        d["fiche"]["pid"] = pid
    JM._sauver(d)


def test_fiche_texte_borne_sans_accent_sans_secret(dossier):
    _portefeuille(dossier)
    _carnets(dossier)
    JM.maj_kraken(T0, _url())
    t = JM.texte_fiche(T0)
    assert t.startswith(JM.MARQUE_FICHE) and len(t) <= JM.FICHE_MAX + 1 and t == JM.sans_accents(t)
    for bout in ("Liquidites : 820.50 EUR", "POURQUOI LE BOT N'ACHETE PAS", "- SOL : 3 refus", "Page d'etat de Kraken : 3 incidents"):
        assert bout in t


def test_fiche_pas_ecrite_sans_garde(dossier):
    poster, vus = _jarvis(lambda c, q: "OK")
    assert JM.ecrire_fiche(T0, poster) == "garde absente" and vus == [] and not os.path.exists(JM.chemin_fiche())


def test_fiche_amorce_avant_la_premiere_ecriture(dossier):
    _portefeuille(dossier)
    _garde()
    muet, _ = _jarvis(lambda c, q: None)
    assert JM.ecrire_fiche(T0, muet) == "Jarvis absent" and not os.path.exists(JM.chemin_fiche())
    poster, vus = _jarvis(lambda c, q: "OK")
    assert JM.ecrire_fiche(T0, poster) == "ecrite" and len(vus) == 1          # question d'amorce : le chemin du lecteur se fige sans fiche
    assert open(JM.chemin_fiche(), encoding="utf-8").read().startswith(JM.MARQUE_FICHE)
    assert JM.etat()["fiche"] == {"garde": True, "pid": "100"}
    assert JM.ecrire_fiche(T0 + 300, poster) == "ecrite" and len(vus) == 1   # fichier deja la : pas de nouvelle amorce
    assert not os.path.exists(JM.chemin_fiche() + ".tmp")


def test_fiche_fichier_etranger_intact(dossier):
    _garde()
    _ecrire(JM.chemin_fiche(), "Mes notes personnelles\n")
    poster, vus = _jarvis(lambda c, q: "OK")
    assert JM.ecrire_fiche(T0, poster) == "fichier memoire deja utilise par autre chose"
    assert open(JM.chemin_fiche(), encoding="utf-8").read() == "Mes notes personnelles\n"
    JM._retirer_fiche()
    assert os.path.exists(JM.chemin_fiche())


def test_fiche_coupee_si_jarvis_a_redemarre_avec_la_fiche(dossier, monkeypatch):
    _garde()
    poster, _ = _jarvis(lambda c, q: "OK")
    assert JM.ecrire_fiche(T0, poster) == "ecrite"
    monkeypatch.setattr(JM, "_pid_jarvis", lambda: "200")                    # redemarrage, et la fiche est restee : la garde n'a pas joue
    assert JM.ecrire_fiche(T0 + 300, poster).startswith("coupee : Jarvis a redemarre")
    assert not os.path.exists(JM.chemin_fiche()) and JM.etat()["fiche"]["garde"] is False and JM.etat()["fiche"]["alerte"]
    assert JM.ecrire_fiche(T0 + 600, poster) == "garde absente"
    assert "COUPEE, Jarvis a redemarre" in JM.texte_etat(T0 + 600) and "À FAIRE" in JM.texte_matin(T0 + 600, commentaires=False)


def test_fiche_reecrite_apres_un_redemarrage_avec_garde(dossier, monkeypatch):
    _garde()
    poster, vus = _jarvis(lambda c, q: "OK")
    JM.ecrire_fiche(T0, poster)
    os.remove(JM.chemin_fiche())                                             # ce que fait la garde au demarrage
    monkeypatch.setattr(JM, "_pid_jarvis", lambda: "200")
    assert JM.ecrire_fiche(T0 + 300, poster) == "ecrite" and len(vus) == 2 and JM.etat()["fiche"]["pid"] == "200"


def test_fiche_retiree_si_jarvis_redemarre_pendant_l_ecriture(dossier, monkeypatch):
    _garde()
    pids = iter(["100", "200"])
    monkeypatch.setattr(JM, "_pid_jarvis", lambda: next(pids))
    poster, _ = _jarvis(lambda c, q: "OK")
    assert JM.ecrire_fiche(T0, poster) == "Jarvis redemarre" and not os.path.exists(JM.chemin_fiche())


def test_fiche_retiree_quand_le_metier_est_coupe(dossier, monkeypatch):
    _garde()
    poster, _ = _jarvis(lambda c, q: "OK")
    JM.ecrire_fiche(T0, poster)
    monkeypatch.setenv("JARVIS_FICHE", "0")
    assert JM.ecrire_fiche(T0, poster) == "coupee" and not os.path.exists(JM.chemin_fiche())


# ------------------------------------------------------------------ 2. resume du matin
def _telegram(maison, chats=("111",), actif=True):
    _ecrire(os.path.join(maison, "service.env"), "AUTRE=1\nTELEGRAM_BOT_TOKEN=1234567890:AAH9xyzABCDEFGHIJKLMNOPQRSTUVWX_1234\n")
    _ecrire(os.path.join(maison, "reglage.json"), {"telegram": actif, "chats": list(chats)})


def _paris(jour, heure, minute=0):
    return float(calendar.timegm((2026, 12, jour, heure - 1, minute, 0)))    # Paris = UTC+1 en decembre


def test_matin_texte_faits_sans_jarvis(dossier):
    _portefeuille(dossier)
    _carnets(dossier)
    t = JM.texte_matin(T0, commentaires=False)
    assert t.startswith("Bonjour. Relevé du bot du 29/12 à 11:00 (heure de Paris).")
    for bout in ("ÉTAT", "24 DERNIÈRES HEURES", "POURQUOI IL N'ACHÈTE PAS", "KRAKEN", "JOURNAL"):
        assert bout in t
    assert "LE MOT DE JARVIS" not in t and len(t) <= 3900


def test_matin_mot_de_jarvis_controle(dossier):
    _portefeuille(dossier)
    bon, _ = _jarvis(lambda c, q: "Le bot est reste prudent. Rien d'anormal ne ressort.")
    assert "LE MOT DE JARVIS (commentaire, à vérifier)\nLe bot est reste prudent." in JM.texte_matin(T0, bon)
    invente, _ = _jarvis(lambda c, q: "Le bot a gagne 500 EUR.")
    t = JM.texte_matin(T0, invente)
    assert "LE MOT DE JARVIS" not in t and "500" not in t and "Liquidités : 820.50 EUR" in t      # phrase jetee, faits gardes
    muet, _ = _jarvis(lambda c, q: None)
    assert "LE MOT DE JARVIS" not in JM.texte_matin(T0, muet)


def test_matin_heure_et_une_fois_par_jour(dossier):
    partis = []
    envoyer = lambda texte: partis.append(texte) or True        # noqa: E731
    muet, _ = _jarvis(lambda c, q: None)
    assert JM.matin(_paris(29, 7, 59), muet, envoyer) == "pas l'heure"
    assert JM.matin(_paris(29, 8, 1), muet, envoyer) == "envoye"
    assert JM.matin(_paris(29, 8, 6), muet, envoyer) == "deja" and JM.matin(_paris(29, 23, 0), muet, envoyer) == "deja"
    assert JM.matin(_paris(30, 9, 30), muet, envoyer) == "envoye" and len(partis) == 2
    assert JM.matin(_paris(30, 9, 31), muet, envoyer, force=True) == "envoye" and len(partis) == 3


def test_matin_trois_essais_au_plus(dossier):
    appels = []
    rate = lambda texte: appels.append(1) and False             # noqa: E731
    muet, _ = _jarvis(lambda c, q: None)
    assert [JM.matin(_paris(29, 8, 5 * k), muet, rate) for k in range(5)] == ["echec", "echec", "echec", "deja", "deja"]
    assert len(appels) == 3 and JM.etat()["matin"]["envoye"] is False


def test_matin_heure_reglable_et_coupure(dossier, monkeypatch):
    envoyer = lambda texte: True                                 # noqa: E731
    muet, _ = _jarvis(lambda c, q: None)
    monkeypatch.setenv("JARVIS_MATIN_HEURE", "10")
    assert JM.matin(_paris(29, 9, 0), muet, envoyer) == "pas l'heure"
    monkeypatch.setenv("JARVIS_MATIN", "0")
    assert JM.matin(_paris(29, 11, 0), muet, envoyer) == "coupe"


def test_matin_sans_telegram(dossier):
    muet, _ = _jarvis(lambda c, q: None)
    assert JM.matin(_paris(29, 9, 0), muet) == "sans telegram" and "matin" not in JM.etat()


def test_envoi_telegram_jeton_lu_sur_le_disque(dossier, monkeypatch):
    maison = os.path.dirname(JM.chemin_fiche())
    _telegram(maison, ("111", "222"))
    monkeypatch.setenv("JARVIS_TELEGRAM_API", "http://127.0.0.1:9/")
    vus = []

    def poster(url, corps, delai):
        vus.append((url, corps))
        return {"ok": True}
    assert JM.envoyer_telegram("bonjour", poster) is True
    assert [c["chat_id"] for _, c in vus] == ["111", "222"] and all(c["text"] == "bonjour" and "parse_mode" not in c for _, c in vus)
    assert vus[0][0] == "http://127.0.0.1:9/bot1234567890:AAH9xyzABCDEFGHIJKLMNOPQRSTUVWX_1234/sendMessage"
    assert JM.envoyer_telegram("bonjour", lambda u, c, d: {"ok": False}) is False

    def panne(url, corps, delai):
        raise OSError(url)
    assert JM.envoyer_telegram("bonjour", panne) is False
    _telegram(maison, ("111",), actif=False)
    assert JM.envoyer_telegram("bonjour", poster) is False and len(vus) == 2          # Telegram pas branche : rien ne part


def test_essai_matin_ne_compte_pas_pour_le_jour(dossier):
    partis = []
    muet, _ = _jarvis(lambda c, q: None)
    assert JM.essai_matin(T0, muet, lambda t: partis.append(t) or True) is True
    assert partis[0].startswith("ESSAI DE POSE") and "matin" not in JM.etat()


def test_matin_ne_montre_aucun_jeton(dossier):
    _ecrire(dossier / "paper_trading.log", "\n".join(
        "requests.exceptions.ConnectionError: echec /bot1234567890:AAH9xyzABCDEFGHIJKLMNOPQRSTUVWX_1234/sendMessage" for _ in range(4)) + "\n")
    d = {"journal": {"jours": {_jour(2): {"a": 1}, _jour(3): {"a": 1}}}}
    JM._sauver(d)
    JM.relire_journal(T0)
    t = JM.texte_matin(T0, commentaires=False)
    assert "forme d'erreur inhabituelle" in t and "AAH9xyz" not in t


# ------------------------------------------------------------------ boucle et etat
def test_tour_et_rapide_ne_levent_jamais(dossier, monkeypatch):
    monkeypatch.setattr(JM, "maj_calendrier", lambda m: 1 / 0)
    monkeypatch.setattr(JM, "maj_kraken", lambda m: (0, 0))
    monkeypatch.setattr(JM, "ecrire_fiche", lambda m: 1 / 0)
    r = JM.tour(T0)
    assert r["calendrier"].startswith("erreur : ") and r["kraken"] == (0, 0) and r["journal"] == 0 and r["lecons"]["ecrites"] == 0
    assert JM.rapide(T0)["fiche"].startswith("erreur : ")


def test_texte_etat_six_lignes(dossier):
    t = JM.texte_etat(T0)
    assert t.startswith("Metiers de Jarvis : actifs.") and all(("%d. " % k) in t for k in range(1, 7))
    assert "garde absente, pas ecrite" in t and "pas branche" in t


def test_lecteur_ajoute_les_annonces_kraken(dossier, monkeypatch):
    import types
    monkeypatch.setitem(sys.modules, "news_crypto", types.SimpleNamespace(get_news_crypto=lambda n: [{"titre": "Presse"}]))
    monkeypatch.setattr(JM.time, "time", lambda: T0)
    JM.maj_kraken(T0, _url())
    assert [a["titre"] for a in JL._articles()] == ["Kraken : Solana staking fund SOLX is available for trading!", "Presse"]
    d = JM.etat()
    d["coupe"] = True
    JM._sauver(d)
    assert [a["titre"] for a in JL._articles()] == ["Presse"]


def test_metiers_appeles_par_la_boucle_sans_bruit(dossier, monkeypatch, capsys):
    monkeypatch.setattr(JM, "rapide", lambda: {"fiche": "ecrite"})
    JL._DERNIER_METIERS.clear()
    JL._metiers("rapide")
    JL._metiers("rapide")
    assert capsys.readouterr().out.count("metiers rapide") == 1              # n'ecrit que ce qui change
    monkeypatch.setattr(JM, "rapide", lambda: 1 / 0)
    JL._metiers("rapide")
    assert "metiers rapide rate" in capsys.readouterr().out


# ------------------------------------------------------------------ installateur
def test_bloc_du_journal_pose_et_retire_a_l_identique():
    texte = IL._lire(os.path.join(RACINE, "journal_erreurs.py"))
    pose, e = IL.poser(texte, INST.BLOCS)
    assert e == "pose" and "_jm.avec_lecons" in pose and IL._compile(pose, "journal_erreurs.py") is None
    assert IL.poser(pose, INST.BLOCS)[1] == "deja"
    assert IL.retirer(pose, INST.BLOCS) == (texte, "retire")
    assert IL.retirer(texte, INST.BLOCS)[1] == "absent"
    assert IL.poser("x = 1\n", INST.BLOCS)[1] not in ("pose", "deja")


def test_bloc_pose_lecon_de_jarvis_lue_par_similaires(dossier, monkeypatch):
    espace = {"__name__": "journal_essai"}
    exec(compile("def similaires(sym, ctx=None, n=4):\n    return [{'id': 'a|AVAXUSDT', 'post_mortem': ''}]\n\n\n"
                 + INST.J_NOUVEAU + "    return ''\n", "journal_essai", "exec"), espace)
    assert espace["similaires"]("AVAXUSDT")[0]["post_mortem"] == ""
    _ecrire(JM.LECONS, {"lecons": {"a|AVAXUSDT": {"texte": "Lecon de Jarvis.", "t": T0}}})
    assert espace["similaires"]("AVAXUSDT")[0]["post_mortem"] == "Lecon de Jarvis."
    monkeypatch.setattr(JM, "avec_lecons", lambda res: 1 / 0)
    assert espace["similaires"]("AVAXUSDT")[0]["post_mortem"] == ""         # la moindre erreur : comportement d'avant


def test_consigne_changee_puis_remise():
    import installer_openjarvis as OJ
    assert INST.CONSIGNE_NOUVELLE in OJ.CONSIGNE and INST.CONSIGNE_ANCIENNE not in OJ.CONSIGNE
    ancienne = 'system_prompt = "Tu es Jarvis. ' + INST.CONSIGNE_ANCIENNE + ' Fin."\n'
    nouvelle, e = INST.changer_consigne(ancienne)
    assert e == "change" and JM.MARQUE_FICHE in nouvelle and INST.CONSIGNE_ANCIENNE not in nouvelle
    assert INST.changer_consigne(nouvelle) == (nouvelle, "deja")
    assert INST.changer_consigne(nouvelle, vers_nouvelle=False) == (ancienne, "change")
    assert INST.changer_consigne('system_prompt = "Ma consigne a moi."\n') == ('system_prompt = "Ma consigne a moi."\n', "autre")


def test_garde_efface_seulement_la_fiche(dossier):
    t = INST.texte_garde()
    assert t == "[Service]\nExecStartPre=/bin/rm -f %s\n" % JM.chemin_fiche() and t.count("rm ") == 1
