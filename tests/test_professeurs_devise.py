"""Tests hors ligne du 6/12/2026 : le jugement des professeurs externes (professeurs_externes.evaluer_votes) prend son
prix de depart dans les bougies elles-memes (meme devise), et la fiabilite ne repose plus que sur les votes juges ainsi."""
import copy
import json
import os
import sys
import time
import types

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import professeurs_externes as PX  # noqa: E402

EUR, USD = 1.50, 1.62          # le bot note le prix en euros, les bougies sont en dollars : 8 % d'ecart
SL, TP = 1.5, 3.0


@pytest.fixture()
def px(tmp_path, monkeypatch):
    monkeypatch.setattr(PX, "FICHIER", str(tmp_path / "professeurs_externes.json"))
    monkeypatch.setattr(PX, "_actif", lambda: True)
    PX._CACHE.clear()
    return PX


def _vote(age_h, prof="NASOS", sym="ICPUSDT", prix=EUR, **plus):
    v = {"ts": time.time() - age_h * 3600, "date": "2026-12-06 10:00", "sym": sym, "prof": prof, "tag": "ewo1", "detail": "essai",
         "prix": prix, "sl_pct": SL, "tp_pct": TP, "resultat": None, "rendement": None, "heure_utc": 10}
    v.update(plus)
    return v


def _ecrire(votes, stats=None, **plus):
    d = {"votes": votes, "stats": stats or {p: {"n": 0, "tp": 0, "sl": 0, "neutre": 0, "rendement_cumule": 0.0} for p in PX.PROFESSEURS}}
    d.update(plus)
    with open(PX.FICHIER, "w", encoding="utf-8") as f:
        json.dump(d, f)


def _lire():
    with open(PX.FICHIER, encoding="utf-8") as f:
        return json.load(f)


def _bougies(ts, suite, unite=1, avant=3, sans=()):
    """Bougies d'une heure en dollars. La bougie n° 0 contient l'instant du vote et cloture a USD (avec de grandes meches,
    qui ne doivent pas compter) ; `suite` donne pour les bougies suivantes (haut, bas, cloture) en % de USD.
    `unite`=1000 : temps en millisecondes. `sans` : numeros des bougies absentes (0 = celle du vote)."""
    h0 = int(ts) // 3600 * 3600
    out = [{"temps": (h0 - 3600 * k) * unite, "ouverture": USD, "haut": USD * 1.002, "bas": USD * 0.998, "cloture": USD, "volume": 1.0}
           for k in range(avant, 0, -1)]
    if 0 not in sans:
        out.append({"temps": h0 * unite, "ouverture": USD, "haut": USD * 1.05, "bas": USD * 0.95, "cloture": USD, "volume": 1.0})
    for i, (haut, bas, clot) in enumerate(suite, start=1):
        if i not in sans:
            out.append({"temps": (h0 + 3600 * i) * unite, "ouverture": USD, "haut": USD * (1 + haut / 100), "bas": USD * (1 + bas / 100),
                        "cloture": USD * (1 + clot / 100), "volume": 1.0})
    return out


def _brancher(monkeypatch, bougies):
    faux = types.ModuleType("indicateurs")
    faux.historique_ohlcv = (bougies if callable(bougies) else (lambda sym, tf, n: list(bougies)))
    monkeypatch.setitem(sys.modules, "indicateurs", faux)


CALME = (0.3, -0.3, 0.0)


def _ancien_juge(d, bougies):
    """L'ancien code, tel qu'il tourne encore dans un processus non redemarre : prix du bot contre bougies, compteurs "stats"."""
    now = time.time()
    for v in d["votes"]:
        if v.get("resultat") is not None or now - v["ts"] < 3600:
            continue
        b1 = [b for b in bougies if b.get("temps", 0) > v["ts"]]
        if not b1:
            continue
        p0 = v["prix"]
        stop, obj = p0 * (1 - v["sl_pct"] / 100), p0 * (1 + v["tp_pct"] / 100)
        res, rend = None, None
        for b in b1:
            if b["bas"] <= stop:
                res, rend = "sl", -v["sl_pct"]; break
            if b["haut"] >= obj:
                res, rend = "tp", v["tp_pct"]; break
        if res is None:
            continue
        v["resultat"], v["rendement"], v["evalue_le"] = res, rend, "ancien"
        st = d["stats"][v["prof"]]
        st["n"] += 1; st[res] += 1; st["rendement_cumule"] = round(st["rendement_cumule"] + rend, 2)
    return d


# ------------------------------------------------------------------ le jugement
def test_ancien_juge_disait_tp_le_nouveau_dit_sl(px, monkeypatch):
    """Vote note 1,50 (euros), bougies a 1,62 (dollars) qui baissent de 2 % : l'ancien juge voyait l'objectif touche."""
    v = _vote(5)
    b = _bougies(v["ts"], [CALME, (0.2, -2.0, -1.8), CALME, CALME])
    assert _ancien_juge({"votes": [copy.deepcopy(v)], "stats": {"NASOS": {"n": 0, "tp": 0, "sl": 0, "neutre": 0, "rendement_cumule": 0.0}}},
                        b)["votes"][0]["resultat"] == "tp"
    _ecrire([v]); _brancher(monkeypatch, b)
    assert px.evaluer_votes() == 1
    j = _lire()["votes"][0]
    assert (j["resultat"], j["rendement"], j["juge"]) == ("sl", -SL, 2) and j["ref"] == pytest.approx(USD)
    assert _lire()["stats_juge2"]["NASOS"] == {"n": 1, "tp": 0, "sl": 1, "neutre": 0, "rendement_cumule": -SL}
    assert _lire()["stats"]["NASOS"]["n"] == 0                       # les anciens compteurs ne sont plus touches


def test_objectif_touche_donne_tp(px, monkeypatch):
    v = _vote(5)
    _ecrire([v]); _brancher(monkeypatch, _bougies(v["ts"], [CALME, (3.2, -0.2, 3.0), CALME]))
    assert px.evaluer_votes() == 1
    j = _lire()["votes"][0]
    assert (j["resultat"], j["rendement"], j["juge"]) == ("tp", TP, 2)


def test_stop_et_objectif_dans_la_meme_bougie_donne_sl(px, monkeypatch):
    v = _vote(5)
    _ecrire([v]); _brancher(monkeypatch, _bougies(v["ts"], [(3.5, -2.0, 0.0), CALME]))
    assert px.evaluer_votes() == 1 and _lire()["votes"][0]["resultat"] == "sl"


def test_meches_de_la_bougie_du_vote_ignorees(px, monkeypatch):
    """La bougie qui contient le vote a des meches de 5 % : elles sont d'avant ou de pendant le vote, elles ne jugent rien."""
    v = _vote(3)
    _ecrire([v]); _brancher(monkeypatch, _bougies(v["ts"], [CALME, CALME]))
    assert px.evaluer_votes() == 0 and _lire()["votes"][0]["resultat"] is None


@pytest.mark.parametrize("fin, attendu", [(0.6, 0.6), (-0.9, -0.9)])
def test_neutre_seulement_quand_la_fenetre_est_complete(px, monkeypatch, fin, attendu):
    v = _vote(26.5)
    suite = [CALME] * 23 + [(max(0.3, fin), min(-0.3, fin), fin)]
    _ecrire([v]); _brancher(monkeypatch, _bougies(v["ts"], suite[:20]))
    assert px.evaluer_votes() == 0 and _lire()["votes"][0]["resultat"] is None        # 20 h de bougies : on attend
    _brancher(monkeypatch, _bougies(v["ts"], suite))
    assert px.evaluer_votes() == 1
    j = _lire()["votes"][0]
    assert j["resultat"] == "neutre" and j["rendement"] == pytest.approx(attendu) and j["juge"] == 2
    assert _lire()["stats_juge2"]["NASOS"]["neutre"] == 1


def test_bougies_apres_la_fenetre_ignorees(px, monkeypatch):
    """Un stop touche 30 h apres le vote ne compte pas : la barriere est de 24 h."""
    v = _vote(40)
    _ecrire([v]); _brancher(monkeypatch, _bougies(v["ts"], [CALME] * 28 + [(0.2, -4.0, -3.5)] + [CALME] * 5))
    assert px.evaluer_votes() == 1 and _lire()["votes"][0]["resultat"] == "neutre"


def test_temps_en_millisecondes(px, monkeypatch):
    v = _vote(5)
    _ecrire([v]); _brancher(monkeypatch, _bougies(v["ts"], [CALME, (0.2, -2.0, -1.8), CALME], unite=1000))
    assert px.evaluer_votes() == 1
    j = _lire()["votes"][0]
    assert j["resultat"] == "sl" and j["ref"] == pytest.approx(USD)


def test_bougie_du_vote_introuvable_on_reessaie(px, monkeypatch):
    v = _vote(5)
    suite = [CALME, (0.2, -2.0, -1.8), CALME]
    _ecrire([v]); _brancher(monkeypatch, _bougies(v["ts"], suite, sans=(0,)))
    assert px.evaluer_votes() == 0 and _lire()["votes"][0]["resultat"] is None and "juge" not in _lire()["votes"][0]
    _brancher(monkeypatch, [])
    assert px.evaluer_votes() == 0 and _lire()["votes"][0]["resultat"] is None        # aucune bougie : on reessaie aussi
    _brancher(monkeypatch, _bougies(v["ts"], suite))
    assert px.evaluer_votes() == 1 and _lire()["votes"][0]["resultat"] == "sl"


def test_trou_au_milieu_de_la_suite(px, monkeypatch):
    v = _vote(6)
    _ecrire([v]); _brancher(monkeypatch, _bougies(v["ts"], [CALME, CALME, (0.2, -2.0, -1.8), CALME], sans=(2,)))
    assert px.evaluer_votes() == 1 and _lire()["votes"][0]["resultat"] == "sl"


def test_vote_trop_vieux_expire_sans_compter(px, monkeypatch):
    """La serie ne remonte pas jusqu'au vote : il ne sera jamais jugeable. Il est classe « expire » et ne compte nulle part."""
    v, w = _vote(100), _vote(80, prof="NFI")
    _ecrire([v, w]); _brancher(monkeypatch, _bougies(time.time() - 50 * 3600, [CALME] * 49))
    assert px.evaluer_votes() == 0
    d = _lire()
    assert [(x["resultat"], x["rendement"], x["juge"], x["ref"]) for x in d["votes"]] == [("expire", None, 2, None)] * 2
    assert all(s["n"] == 0 for s in d["stats_juge2"].values())
    assert px.evaluer_votes() == 0 and "expire" in px.rapport()                       # plus jamais revu, et le rapport tient
    _ecrire([_vote(80)]); _brancher(monkeypatch, [])                                  # aucune bougie du tout depuis 72 h
    assert px.evaluer_votes() == 0 and _lire()["votes"][0]["resultat"] == "expire"


# ------------------------------------------------------------------ fiabilite : anciens compteurs ignores
def _faux_fiable():
    """Ce que l'ancien juge a laisse : 40 votes « evalues », 39 objectifs. Le professeur etait declare FIABLE a tort."""
    return {"NASOS": {"n": 40, "tp": 39, "sl": 1, "neutre": 0, "rendement_cumule": 115.5},
            "E0V1E": {"n": 3, "tp": 3, "sl": 0, "neutre": 0, "rendement_cumule": 9.0},
            "NFI": {"n": 0, "tp": 0, "sl": 0, "neutre": 0, "rendement_cumule": 0.0}}


def test_professeur_fiable_a_tort_repasse_en_observation(px):
    _ecrire([], stats=_faux_fiable())
    assert px.fiabilite("NASOS") == (0, None, False)
    px._CACHE["ICPUSDT"] = (time.time(), {"votes": [("NASOS", "ewo1", "essai"), ("E0V1E", "buy_1", "essai")]})
    assert px.bonus_preselection("ICPUSDT") == (0.0, [])
    r = px.rapport()
    assert "FIABLE" not in r and r.count("en observation") == 3
    assert "NASOS  ancien jugement, fausse par la devise, ignore : 40 evalues | 39 objectifs / 1 stops / 0 neutres" in r
    assert "NFI    ancien jugement" not in r                                           # rien a dire quand il n'y avait rien
    assert _lire()["stats"] == _faux_fiable() and "stats_juge2" not in _lire()         # lire ne change rien au fichier


def test_contexte_pour_cerveau_ne_cite_que_le_juge_corrige(px, monkeypatch):
    _ecrire([], stats=_faux_fiable())
    monkeypatch.setattr(px, "journaliser_votes", lambda symboles, prix_data=None: {})
    texte = px.contexte_pour_cerveau(["ICPUSDT"], {"ICPUSDT": EUR})
    assert "NASOS: aucun vote evalue encore" in texte and "FIABLE" not in texte and "39 objectifs" not in texte


def test_fiable_avec_vingt_votes_justes(px, monkeypatch):
    """Les seuils n'ont pas change : 20 votes tranches et 45 % d'objectifs, comptes sur le juge corrige."""
    assert (px.N_FIABLE, px.WR_FIABLE, px.BARRIERE_H, px.REFROIDISSEMENT_VOTE_S) == (20, 45.0, 24, 7200)
    ts = time.time() - 5 * 3600
    votes = [_vote(5, sym=f"S{i}USDT", ts=ts) for i in range(20)]
    gagne, perdu = _bougies(ts, [CALME, (3.2, -0.2, 3.0)]), _bougies(ts, [CALME, (0.2, -2.0, -1.8)])
    _ecrire(votes, stats=_faux_fiable())
    _brancher(monkeypatch, lambda sym, tf, n: gagne if int(sym[1:-4]) < 9 else perdu)
    assert px.evaluer_votes() == 20
    assert px.fiabilite("NASOS") == (20, 45.0, True)
    px._CACHE["ICPUSDT"] = (time.time(), {"votes": [("NASOS", "ewo1", "essai"), ("E0V1E", "buy_1", "essai")]})
    assert px.bonus_preselection("ICPUSDT") == (0.5, ["NASOS(ewo1)"])
    assert "NASOS   20 evalues | 9 objectifs / 11 stops / 0 neutres | 45% sur les tranches" in px.rapport()
    monkeypatch.setattr(px, "journaliser_votes", lambda symboles, prix_data=None: {})
    assert "NASOS: 20 votes evalues -> 9 objectifs / 11 stops / 0 neutres (45% sur les tranches, FIABLE)" in px.contexte_pour_cerveau([], None)
    d = _lire()
    d["stats_juge2"]["NASOS"].update({"tp": 8, "sl": 12})
    with open(px.FICHIER, "w") as f:
        json.dump(d, f)
    assert px.fiabilite("NASOS") == (20, 40.0, False) and px.bonus_preselection("ICPUSDT") == (0.0, [])


# ------------------------------------------------------------------ votes deja juges par l'ancien juge
def test_anciens_votes_recents_rejuges_les_vieux_marques(px, monkeypatch):
    recent = _vote(5, resultat="tp", rendement=TP, evalue_le="2026-12-06 11:00")
    en_cours = _vote(2, prof="E0V1E", resultat="tp", rendement=TP, evalue_le="2026-12-06 14:00")
    vieux = _vote(90, prof="NFI", resultat="tp", rendement=TP, evalue_le="2026-12-03 01:00")
    _ecrire([vieux, recent, en_cours], stats=_faux_fiable())
    serie = _bougies(recent["ts"], [CALME, (0.2, -2.0, -1.8), CALME, CALME, CALME], avant=40)
    _brancher(monkeypatch, serie)
    assert px.evaluer_votes() == 1
    d = _lire()
    v, r, c = d["votes"]
    assert (r["resultat"], r["juge"], r["ancien_resultat"]) == ("sl", 2, "tp")                     # rejuge, et juste
    assert c["resultat"] is None and c["ancien_resultat"] == "tp" and "evalue_le" not in c        # remis en attente
    assert (v["resultat"], v["rendement"], v.get("ancien"), v.get("juge")) == ("tp", TP, True, None)   # garde, marque
    assert d["stats_juge2"]["NASOS"]["sl"] == 1 and d["stats_juge2"]["NFI"]["n"] == 0 and d["stats"] == _faux_fiable()
    assert "(ancien jugement, ignore)" in px.rapport()
    avant = open(px.FICHIER).read()
    assert px.evaluer_votes() == 0 and open(px.FICHIER).read() == avant                            # rien a refaire, rien d'ecrit


def test_ancien_vote_sans_bougie_pour_l_instant_reste_tel_quel(px, monkeypatch):
    """Pas de bougie aujourd'hui (source en panne) : un vote de l'ancien juge n'est ni rouvert ni classe, on reessaiera."""
    v = _vote(5, resultat="tp", rendement=TP, evalue_le="x")
    _ecrire([v]); _brancher(monkeypatch, [])
    avant = open(px.FICHIER).read()
    assert px.evaluer_votes() == 0 and open(px.FICHIER).read() == avant


def test_processus_reste_sur_l_ancien_code(px, monkeypatch):
    """Un service non redemarre garde l'ancien code : il juge a sa facon (tout « tp ») et reecrit le fichier. La nouvelle
    mesure n'en est pas faussee : ses votes sont rouverts et rejuges, ses compteurs ne sont jamais lus, rien n'est compte deux fois."""
    ts = time.time() - 5 * 3600
    perdu = _bougies(ts, [CALME, (0.2, -2.0, -1.8), CALME])
    _brancher(monkeypatch, perdu)
    _ecrire([_vote(5, sym=f"S{i}USDT", ts=ts) for i in range(25)])
    for tour in range(3):
        d = _ancien_juge(_lire(), perdu)                 # l'ancien processus passe d'abord : 25 « tp » de plus dans "stats"
        with open(px.FICHIER, "w") as f:
            json.dump(d, f)
        assert all(v["resultat"] == "tp" for v in d["votes"]) if tour == 0 else True
        assert px.fiabilite("NASOS")[2] is False
        px.evaluer_votes()                               # puis le nouveau
        d = _lire()
        assert all(v["resultat"] == "sl" and v["juge"] == 2 for v in d["votes"])
        assert d["stats_juge2"]["NASOS"] == {"n": 25, "tp": 0, "sl": 25, "neutre": 0, "rendement_cumule": round(-SL * 25, 2)}
    assert _lire()["stats"]["NASOS"]["tp"] == 25         # l'ancien processus a bien ecrit ses faux compteurs, ignores
    assert px.fiabilite("NASOS") == (25, 0.0, False)
    # l'ancien processus repart d'une copie perimee (lue avant le passage du nouveau) et l'ecrit par-dessus : coherent quand meme
    perime = _lire()
    perime["votes"].append(_vote(4, sym="NEUFUSDT", ts=ts))
    with open(px.FICHIER, "w") as f:
        json.dump(perime, f)
    assert px.evaluer_votes() == 1
    perime = _ancien_juge(perime, perdu)                 # sa copie contient le vote en attente : il le juge « tp » et reecrit
    with open(px.FICHIER, "w") as f:
        json.dump(perime, f)
    assert px.fiabilite("NASOS") == (25, 0.0, False)     # le compte du juge 2 est revenu a 25, sans doublon
    assert px.evaluer_votes() == 1 and px.fiabilite("NASOS") == (26, 0.0, False)


def test_lecture_du_rapport_sans_ecriture(px):
    _ecrire([_vote(5), _vote(30, resultat="tp", rendement=TP)], stats=_faux_fiable())
    avant, date = open(px.FICHIER).read(), os.path.getmtime(px.FICHIER)
    assert "PROFESSEURS EXTERNES" in px.rapport() and px.fiabilite("NASOS")[2] is False
    assert open(px.FICHIER).read() == avant and os.path.getmtime(px.FICHIER) == date
    assert sorted(os.listdir(os.path.dirname(px.FICHIER))) == ["professeurs_externes.json"]
