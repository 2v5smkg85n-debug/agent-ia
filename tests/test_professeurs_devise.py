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


# ------------------------------------------------------------------ l'installateur
import hashlib      # noqa: E402
import subprocess   # noqa: E402

import installer_professeurs_devise as INST  # noqa: E402

SHA_AVANT = "6165f4539fc18e3cb0709dd0dafb14c2549b69386a84031508eaf8002adc0983"     # professeurs_externes.py du depot a 405bc40


def _versions():
    """(ancien, actuel) : le professeurs_externes.py d'avant la correction, retrouve en remettant les anciens blocs."""
    with open(os.path.join(RACINE, "professeurs_externes.py"), encoding="utf-8") as f:
        actuel = f.read()
    ancien = actuel
    for a, n in INST.BLOCS:
        assert ancien.count(n) == 1
        ancien = ancien.replace(n, a)
    return ancien, actuel


def test_blocs_de_l_installateur_egaux_au_depot():
    ancien, actuel = _versions()
    assert hashlib.sha256(ancien.encode("utf-8")).hexdigest() == SHA_AVANT       # seule version passee du fichier (a9f1805)
    assert INST.corriger(ancien) == (actuel, "pose")
    assert INST.corriger(actuel) == (actuel, "deja")
    a1, n1 = INST.BLOCS[0]
    a3, n3 = INST.BLOCS[2]
    for touche in (ancien.replace("def evaluer_votes(", "def autre("), ancien.replace(a3, ""), ancien + a1, ancien.replace(a1, n1),
                   actuel + a3, actuel.replace(n3, "")):
        texte, etat = INST.corriger(touche)
        assert texte == touche and etat not in ("pose", "deja")
    # ce qui ne devait pas bouger n'a pas bouge : seuils, votes, barriere, bonus, ecriture du fichier
    for nom in ("_votes_5m", "evaluer_symbole", "_barriere", "bonus_preselection", "journaliser_votes", "_charger", "_sauver"):
        def corps(texte):
            debut = texte.index("\ndef " + nom + "(")
            return texte[debut:texte.index("\n\n\n", debut + 5)]
        assert corps(ancien) == corps(actuel), nom
    assert ancien[:ancien.index("def _actif")] == actuel[:actuel.index("def _actif")]


def _faux_systeme(dossier, bot):
    """Faux « sudo » et faux « systemctl » : le service est « actif » si le fichier temoin existe. Avec
    FAUX_BOT_CASSE=1, le bot ne demarre pas tant que professeurs_externes.py contient le nouveau jugement."""
    faux = dossier / "fauxbin"
    faux.mkdir()
    temoin, journal = dossier / "bot_actif", dossier / "journal"
    (faux / "sudo").write_text("#!/bin/sh\n[ \"$1\" = \"-n\" ] && shift\n[ \"$FAUX_SUDO_REFUSE\" = \"1\" ] && exit 1\nexec \"$@\"\n", encoding="utf-8")
    (faux / "systemctl").write_text(
        "#!/bin/sh\ncase \"$1\" in\n"
        "  is-active) [ -f '" + str(temoin) + "' ]; exit $? ;;\n"
        "  stop) echo \"$*\" >> '" + str(journal) + "'; rm -f '" + str(temoin) + "'; exit 0 ;;\n"
        "  start|restart) echo \"$*\" >> '" + str(journal) + "'\n"
        "     if [ \"$FAUX_BOT_CASSE\" = \"1\" ] && grep -q 'stats_juge2' '" + str(bot / "professeurs_externes.py") + "'; then exit 0; fi\n"
        "     cp '" + str(dossier / "stat_neuf") + "' '" + str(dossier / "proc" / "811" / "stat") + "'\n"      # le bot repart : nouveau demarrage
        "     touch '" + str(temoin) + "'; exit 0 ;;\nesac\nexit 0\n", encoding="utf-8")
    for nom in ("sudo", "systemctl"):
        os.chmod(str(faux / nom), 0o755)
    temoin.write_text("1", encoding="utf-8")
    tics = int((86400 + 3600) * os.sysconf("SC_CLK_TCK"))
    (dossier / "stat_neuf").write_text("811 (python3) S 1 " + " ".join(["0"] * 17) + f" {tics} 0 0\n", encoding="utf-8")
    return str(faux) + os.pathsep + os.environ.get("PATH", "")


def _programme(proc, pid, args, unite=None, age_s=3600, cwd=None):
    """Un faux programme en marche dans le faux /proc : ligne de commande, heure de demarrage, service (cgroup)."""
    d = proc / str(pid)
    d.mkdir(exist_ok=True)
    (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in args) + b"\0")
    tics = int((86400 - age_s) * os.sysconf("SC_CLK_TCK"))
    (d / "stat").write_text(f"{pid} (python3 (x)) S 1 " + " ".join(["0"] * 17) + f" {tics} 0 0\n", encoding="utf-8")
    (d / "cgroup").write_text(f"0::/system.slice/{unite}\n" if unite else "0::/user.slice/user-1000.slice/session-3.scope\n", encoding="utf-8")
    if cwd and not (d / "cwd").exists():
        os.symlink(str(cwd), str(d / "cwd"))


def _copie(tmp_path, donnees=True):
    """Un faux dossier du bot (ancien code), un faux /proc : le chat et le tableau de bord tournent depuis une heure
    sous des noms de service que l'installateur ne connait pas d'avance."""
    ancien, actuel = _versions()
    bot = tmp_path / "bot"
    bot.mkdir()
    (bot / "professeurs_externes.py").write_text(ancien, encoding="utf-8")
    for nom, texte in (("paper_trading.py", "def f():\n    import cerveau\n"), ("cerveau.py", "def g():\n    try:\n        import professeurs_externes as _pex\n    except Exception:\n        pass\n"),
                       ("chat_naturel.py", "import os, json\ndef a():\n    import professeurs_externes as _pex\n"), ("lancer_analyse.py", "import chat_naturel as cn\n"),
                       ("dashboard_premium.py", "from cerveau import g\n"), ("watchdog.py", "import os\n# import professeurs_externes\n")):
        (bot / nom).write_text(texte, encoding="utf-8")
    vieux = json.dumps({"votes": [_vote(5), _vote(30, resultat="tp", rendement=TP)], "stats": _faux_fiable()})
    if donnees:
        (bot / "professeurs_externes.json").write_text(vieux, encoding="utf-8")
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "stat").write_text(f"cpu 1 2 3\nbtime {int(time.time()) - 86400}\n", encoding="utf-8")
    ailleurs = tmp_path / "ailleurs"
    ailleurs.mkdir()
    _programme(proc, 811, ["/usr/bin/python3", str(bot / "paper_trading.py")], "paper_trading.service")
    _programme(proc, 812, ["/usr/bin/python3", str(bot / "chat_naturel.py")], "causette.service")
    _programme(proc, 813, ["python3", "-u", "dashboard_premium.py"], "tableau.service", cwd=bot)
    _programme(proc, 814, ["python3", "lancer_analyse.py"], None, cwd=bot)
    _programme(proc, 815, ["/usr/bin/python3", str(bot / "watchdog.py")], "watchdog.service")          # ne charge pas le module
    _programme(proc, 816, ["/usr/bin/python3", str(ailleurs / "chat_naturel.py")], "autre.service")    # autre dossier
    _programme(proc, 817, ["/bin/sh", str(bot / "chat_naturel.py")], "coquille.service")               # pas du Python
    return bot, proc, ancien, actuel, vieux


def _lancer(bot, proc, chemin, *args, **env):
    e = dict(os.environ, CIBLE=str(bot), PATH=chemin, ATTENTE_S="0", PROC_RACINE=str(proc))
    e.pop("SANS_REDEMARRAGE", None)
    e.update(env)
    return subprocess.run([sys.executable, "-B", os.path.join(RACINE, "installer_professeurs_devise.py")] + list(args), env=e,
                          capture_output=True, text=True, timeout=300)


def _garde(bot):
    d = bot / "sauvegardes" / "professeurs_devise"
    return sorted(p.name for p in d.iterdir()) if d.exists() else []


def test_installateur_normal_puis_relance_puis_annuler(tmp_path):
    bot, proc, ancien, actuel, vieux = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    r = _lancer(bot, proc, chemin)
    assert r.returncode == 0, r.stdout + r.stderr
    s = r.stdout
    assert "PROFESSEURS_DEVISE_POSE" in s and "juge juste le cas d'essai" in s and "paper_trading.service redemarre et en marche" in s
    assert "repasse « en observation » et perd son bonus" in s and "20 votes juges justes" in s and "45 % d'objectifs" in s
    assert "Declares fiables par l'ancien jugement (fausse par la devise) : NASOS (39 objectifs sur 40 votes tranches)." in s
    assert (bot / "professeurs_externes.py").read_text(encoding="utf-8") == actuel
    assert (bot / "professeurs_externes.json").read_text(encoding="utf-8") == vieux           # le fichier des votes n'est pas touche
    assert _garde(bot) == ["fiche.json", "professeurs_externes.json", "professeurs_externes.py"]
    assert (bot / "sauvegardes" / "professeurs_devise" / "professeurs_externes.py").read_text(encoding="utf-8") == ancien
    assert (bot / "sauvegardes" / "professeurs_devise" / "professeurs_externes.json").read_text(encoding="utf-8") == vieux
    assert not (bot / "professeurs_externes.py.essai_professeurs.py").exists()
    # les autres programmes restes sur l'ancien code : nommes d'apres ce que dit le systeme, jamais redemarres d'office
    assert "- chat_naturel.py (numero 812) : service causette.service" in s
    assert "- dashboard_premium.py (numero 813) : service tableau.service" in s
    assert "- lancer_analyse.py (numero 814) : aucun service reconnu, a relancer a la main" in s
    assert "Pour les redemarrer : sudo -n systemctl restart causette.service tableau.service ; echo fin" in s
    assert "c'est chat_naturel.py qui note et juge les votes. Tant qu'il n'est pas redemarre" in s
    assert "811" not in s and "watchdog" not in s and "autre.service" not in s and "coquille" not in s
    assert (tmp_path / "journal").read_text().split("\n")[:2] == ["stop paper_trading.service", "start paper_trading.service"]
    assert (tmp_path / "journal").read_text().count("\n") == 2

    r = _lancer(bot, proc, chemin)                                    # relance : rien a refaire, le rappel reste
    assert r.returncode == 0 and "PROFESSEURS_DEVISE_POSE : deja en place." in r.stdout
    assert "sudo -n systemctl restart causette.service tableau.service ; echo fin" in r.stdout
    assert (tmp_path / "journal").read_text().count("\n") == 2 and len(_garde(bot)) == 3
    for pid, args, unite in ((812, ["/usr/bin/python3", str(bot / "chat_naturel.py")], "causette.service"),
                             (813, ["python3", "-u", "dashboard_premium.py"], "tableau.service")):
        _programme(proc, pid, args, unite, age_s=-3600)              # redemarres apres la correction
    os.remove(str(proc / "814" / "cmdline"))
    r = _lancer(bot, proc, chemin)
    assert "Aucun autre programme en marche de ce dossier n'a ete trouve avec l'ancien code" in r.stdout and "A savoir" not in r.stdout

    depuis = json.loads(vieux)
    depuis["stats_juge2"] = {"NASOS": {"n": 1, "tp": 0, "sl": 1, "neutre": 0, "rendement_cumule": -1.5}}
    (bot / "professeurs_externes.json").write_text(json.dumps(depuis), encoding="utf-8")     # le code corrige a ecrit depuis
    for pid, args, unite in ((812, ["/usr/bin/python3", str(bot / "chat_naturel.py")], "causette.service"),
                             (813, ["python3", "-u", "dashboard_premium.py"], "tableau.service")):
        _programme(proc, pid, args, unite, age_s=1)                  # en marche avec le code corrige au moment d'annuler
    r = _lancer(bot, proc, chemin, "annuler")
    assert r.returncode == 0 and "PROFESSEURS_DEVISE_ANNULE" in r.stdout, r.stdout + r.stderr
    assert (bot / "professeurs_externes.py").read_text(encoding="utf-8") == ancien
    assert (bot / "professeurs_externes.json").read_text(encoding="utf-8") == vieux
    ranges = [n for n in _garde(bot) if n.startswith("professeurs_externes_juge2.json")]
    assert len(ranges) == 1 and json.loads((bot / "sauvegardes" / "professeurs_devise" / ranges[0]).read_text()) == depuis
    assert "ont encore le code corrige en memoire" in r.stdout and "sudo -n systemctl restart causette.service tableau.service ; echo fin" in r.stdout
    assert (tmp_path / "journal").read_text().count("\n") == 4 and (tmp_path / "bot_actif").exists()

    r = _lancer(bot, proc, chemin)                                    # on peut reposer la correction apres une annulation
    assert r.returncode == 0 and "PROFESSEURS_DEVISE_POSE : le jugement" in r.stdout
    assert (bot / "professeurs_externes.py").read_text(encoding="utf-8") == actuel
    noms = _garde(bot)
    assert len([n for n in noms if n.startswith("professeurs_externes.py")]) == 2            # l'ancienne sauvegarde est gardee aussi


def test_installateur_code_non_reconnu_arret_sans_changement(tmp_path):
    bot, proc, ancien, actuel, vieux = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    autre = ancien.replace("if b[\"bas\"] <= stop:", "if b[\"bas\"] < stop:")
    assert autre != ancien
    (bot / "professeurs_externes.py").write_text(autre, encoding="utf-8")
    r = _lancer(bot, proc, chemin)
    assert r.returncode == 1 and "ARRET" in r.stdout and "n'est pas une version connue" in r.stdout and "Rien n'a ete change" in r.stdout
    assert "Empreinte sha256 du fichier trouve : " + hashlib.sha256(autre.encode("utf-8")).hexdigest() in r.stdout
    assert (bot / "professeurs_externes.py").read_text(encoding="utf-8") == autre and not (bot / "sauvegardes").exists()
    assert not (tmp_path / "journal").exists() and (tmp_path / "bot_actif").exists()
    os.remove(str(bot / "professeurs_externes.py"))
    r = _lancer(bot, proc, chemin)
    assert r.returncode == 1 and "introuvable" in r.stdout
    r = _lancer(bot, proc, chemin, "annuler")
    assert r.returncode == 0 and "Rien a annuler" in r.stdout


def test_installateur_redemarrage_qui_echoue_retour_arriere(tmp_path):
    bot, proc, ancien, actuel, vieux = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    r = _lancer(bot, proc, chemin, FAUX_BOT_CASSE="1")
    assert r.returncode == 1 and "RETOUR ARRIERE" in r.stdout and "et il tourne" in r.stdout
    assert "PROFESSEURS_DEVISE_POSE" not in r.stdout
    assert (bot / "professeurs_externes.py").read_text(encoding="utf-8") == ancien           # le code
    assert (bot / "professeurs_externes.json").read_text(encoding="utf-8") == vieux          # ET le fichier des votes
    assert (tmp_path / "bot_actif").exists() and not (bot / "professeurs_externes.py.essai_professeurs.py").exists()
    assert [n for n in _garde(bot) if "pendant_echec" in n] == []                            # rien n'avait ete ecrit entre-temps


def test_installateur_sudo_refuse_ou_sans_redemarrage(tmp_path):
    bot, proc, ancien, actuel, vieux = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    r = _lancer(bot, proc, chemin, FAUX_SUDO_REFUSE="1")              # le bot tourne et sudo demande un mot de passe
    assert r.returncode == 1 and "ARRET" in r.stdout and "Rien n'a ete change" in r.stdout
    assert (bot / "professeurs_externes.py").read_text(encoding="utf-8") == ancien
    assert (bot / "professeurs_externes.json").read_text(encoding="utf-8") == vieux and not (bot / "sauvegardes").exists()
    assert not (bot / "professeurs_externes.py.essai_professeurs.py").exists()
    r = _lancer(bot, proc, chemin, "annuler", FAUX_SUDO_REFUSE="1")
    assert r.returncode == 0 and "Rien a annuler" in r.stdout

    r = _lancer(bot, proc, chemin, SANS_REDEMARRAGE="1")             # bot en marche, pas de redemarrage : il est dans la liste
    assert r.returncode == 0 and "Redemarrage saute" in r.stdout and "PROFESSEURS_DEVISE_POSE" in r.stdout
    assert (bot / "professeurs_externes.py").read_text(encoding="utf-8") == actuel and not (tmp_path / "journal").exists()
    assert "- paper_trading.py (numero 811) : service paper_trading.service" in r.stdout
    assert "sudo -n systemctl restart causette.service paper_trading.service tableau.service ; echo fin" in r.stdout

    r = _lancer(bot, proc, chemin, "annuler", FAUX_SUDO_REFUSE="1")   # annuler : sudo refuse -> rien ne bouge
    assert r.returncode == 1 and "Rien n'a ete change" in r.stdout
    assert (bot / "professeurs_externes.py").read_text(encoding="utf-8") == actuel


def test_installateur_bot_arrete_et_aucun_fichier_de_votes(tmp_path):
    bot, proc, ancien, actuel, vieux = _copie(tmp_path, donnees=False)
    chemin = _faux_systeme(tmp_path, bot)
    os.remove(str(tmp_path / "bot_actif"))
    r = _lancer(bot, proc, chemin)
    assert r.returncode == 0 and "ne tournait pas" in r.stdout and "PROFESSEURS_DEVISE_POSE" in r.stdout
    assert "Declares fiables" not in r.stdout
    assert _garde(bot) == ["fiche.json", "professeurs_externes.py"] and not (tmp_path / "journal").exists()
    (bot / "professeurs_externes.json").write_text("{\"votes\": []}", encoding="utf-8")       # cree depuis par le code corrige
    r = _lancer(bot, proc, chemin, "annuler")
    assert r.returncode == 0 and (bot / "professeurs_externes.py").read_text(encoding="utf-8") == ancien
    assert not (bot / "professeurs_externes.json").exists()                                    # comme avant : il n'y en avait pas
    assert len([n for n in _garde(bot) if n.startswith("professeurs_externes_juge2.json")]) == 1
    assert not (tmp_path / "bot_actif").exists() and not (tmp_path / "journal").exists()
