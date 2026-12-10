# -*- coding: utf-8 -*-
"""Tests de ou_part_l_argent.py (10/12/2026) : lecture seule de la base des trades, aucun reseau, aucun module du bot."""
import ast
import hashlib
import os
import random
import socket
import sqlite3
import subprocess
import sys

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

import ou_part_l_argent as OA  # noqa: E402

SCRIPT = os.path.join(RACINE, "ou_part_l_argent.py")
SCHEMA = """create table trades (
  cle text primary key, symbole text, strategie text, source text, marche text, date_ouverture text, date_fermeture text,
  prix_entree real, prix_sortie real, montant_eur real, gain_eur real, variation_pct real, raison text, sl_risque real, tp_risque real,
  contexte text, origine text, insere_le text)"""


def _base(dossier, trades):
    chemin = os.path.join(str(dossier), "agent_ia.sqlite")
    co = sqlite3.connect(chemin)
    co.execute(SCHEMA)
    for i, t in enumerate(trades):
        co.execute("insert into trades (cle, symbole, strategie, source, date_ouverture, date_fermeture, montant_eur, gain_eur, variation_pct, raison, sl_risque)"
                   " values (?,?,?,?,?,?,?,?,?,?,?)",
                   ("c%d" % i, t.get("symbole"), t.get("strategie"), t.get("source"), t.get("date_ouverture"), t.get("date_fermeture"),
                    t.get("montant_eur"), t.get("gain_eur"), t.get("variation_pct"), t.get("raison"), t.get("sl_risque")))
    co.commit()
    co.close()
    return chemin


def _jeu(n=120, graine=3):
    r = random.Random(graine)
    out = []
    for i in range(n):
        jour = 1 + i % 28
        mois = 9 if i < n // 2 else 11
        stop = r.random() < 0.6
        out.append({"symbole": r.choice(["BTCUSDT", "ETHUSDT", "SOLUSDT"]), "strategie": r.choice(["volume_spike", "macd_cross", None]),
                    "source": "PAPER", "date_ouverture": "2026-%02d-%02d %02d:10" % (mois, jour, r.randrange(0, 23)),
                    "date_fermeture": "2026-%02d-%02d 23:%02d" % (mois, jour, r.randrange(11, 59)),
                    "montant_eur": 30.0, "gain_eur": round(-r.uniform(0.2, 0.9), 2) if stop else round(r.uniform(0.2, 1.4), 2),
                    "variation_pct": round(r.uniform(-1.5, 1.5), 2),
                    "raison": "SL (-0.45%)" if stop else r.choice(["TP1 (+0.8%)", "CUT-STAGNATION (+0.05% apres 61min)", "LIVE-EXIT: essoufflement"])})
    return out


def _empreinte(chemin):
    return hashlib.sha256(open(chemin, "rb").read()).hexdigest()


def test_totaux_exacts_et_decoupes_qui_se_recoupent(tmp_path):
    jeu = _jeu()
    trades = OA.lire(_base(tmp_path, jeu))
    assert len(trades) == len(jeu)
    s = OA.resume(trades)
    assert s["n"] == 120 and abs(s["net"] - sum(t["gain_eur"] for t in jeu)) < 1e-9
    assert s["gagnants"] == sum(1 for t in jeu if t["gain_eur"] > 0)
    for cle in (OA.strategie, OA.sortie, OA.classe_duree, OA.classe_heure, OA.classe_mouvement, OA.mois, lambda t: t["symbole"]):
        g = OA.grouper(trades, cle)
        assert sum(x["n"] for x in g.values()) == 120                      # aucun trade perdu ni compte deux fois
        assert abs(sum(x["net"] for x in g.values()) - s["net"]) < 1e-6
    assert set(OA.grouper(trades, OA.sortie)) == {"SL", "TP", "CUT-STAGNATION", "LIVE-EXIT"}
    assert "inconnue" not in OA.grouper(trades, OA.strategie) and "PAPER" in OA.grouper(trades, OA.strategie)   # strategie vide -> source


def test_seuil_de_reussite_et_petits_groupes():
    t = [{"gain_eur": 1.0}] * 2 + [{"gain_eur": -0.5}] * 6
    s = OA.resume(t)
    assert s["reussite"] == 25.0 and abs(s["seuil"] - 100 * 0.5 / 1.5) < 1e-9 and abs(s["net"] + 1.0) < 1e-9
    trades = [{"gain_eur": -1.0, "symbole": "A"}] * 6 + [{"gain_eur": 2.0, "symbole": "B"}] * 2 + [{"gain_eur": 1.0, "symbole": "C"}]
    g = OA.grouper(trades, lambda x: x["symbole"])
    assert set(g) == {"A", "autres (petits groupes)"} and g["autres (petits groupes)"]["n"] == 3
    assert OA.resume([]) == {"n": 0, "gagnants": 0, "net": 0, "reussite": 0.0, "gain_moyen": 0.0, "perte_moyenne": 0.0, "seuil": 0.0, "par_trade": 0.0}


def test_rapport_complet_filtre_par_date_et_plus_gros_trous(tmp_path):
    trades = OA.lire(_base(tmp_path, _jeu()))
    texte = OA.rapport(trades)
    for titre in ("ENSEMBLE", "PAR PERIODE", "PAR MOIS", "PAR STRATEGIE", "PAR CRYPTO", "PAR TYPE DE SORTIE", "PAR DUREE DU TRADE",
                  "PAR HEURE D'OUVERTURE", "PAR TAILLE DU MOUVEMENT", "LES 10 PIRES TRADES", "LES PLUS GROS TROUS", "fin du rapport"):
        assert titre in texte, titre
    assert "avant le nouveau depart" in texte and "depuis le nouveau depart" in texte and "2026-09" in texte and "2026-11" in texte
    fin = texte.split("LES PLUS GROS TROUS")[1]
    assert "sortie «" not in fin and "«" in fin                             # un stop perd toujours : pas un « trou » a montrer
    recent = OA.rapport(trades, "2026-10-17")
    assert "Trades fermes : 60" in recent and "2026-09" not in recent and "PAR PERIODE" not in recent
    assert "Aucun trade ferme" in OA.rapport(trades, "2030-01-01") and "Aucun trade ferme" in OA.rapport([])
    assert max(len(l) for l in texte.splitlines()) <= 100


def test_valeurs_manquantes_ou_bizarres_ne_cassent_rien(tmp_path):
    jeu = [{"symbole": None, "strategie": None, "source": None, "date_ouverture": None, "date_fermeture": None, "gain_eur": -1.0,
            "variation_pct": None, "raison": None},
           {"symbole": "X", "date_ouverture": "pas une date", "date_fermeture": "2026-11-02 10:00", "gain_eur": None, "raison": "12345"},
           {"symbole": "X", "date_ouverture": "2026-11-02T08:00:00", "date_fermeture": "2026-11-02 10:00:30", "gain_eur": 0.0,
            "variation_pct": 0.05, "raison": "  (vide)"}]
    trades = OA.lire(_base(tmp_path, jeu))
    assert len(trades) == 2                                                 # la ligne sans gain est ecartee, pas inventee
    texte = OA.rapport(trades)
    assert "inconnue" in texte and "fin du rapport" in texte
    assert OA.classe_duree(trades[1]) == "1 h a 4 h" and OA.classe_mouvement(trades[1]).startswith("plus petit que les frais")
    assert OA.resume(trades)["gagnants"] == 0                               # un trade a zero n'est pas un gagnant


def test_lecture_seule_stricte_rien_n_est_ecrit_ni_modifie(tmp_path):
    chemin = _base(tmp_path, _jeu(40))
    avant, date_avant, fichiers = _empreinte(chemin), os.stat(chemin).st_mtime_ns, sorted(os.listdir(str(tmp_path)))
    env = dict(os.environ, ARGENT_BASE=chemin)
    r = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True, env=env, cwd=str(tmp_path), timeout=60)
    assert r.returncode == 0 and "fin du rapport" in r.stdout and r.stderr == ""
    assert _empreinte(chemin) == avant and os.stat(chemin).st_mtime_ns == date_avant
    assert sorted(os.listdir(str(tmp_path))) == fichiers                    # ni journal, ni fichier -wal, ni copie
    os.chmod(chemin, 0o444)                                                 # meme sur une base protegee en ecriture
    r = subprocess.run([sys.executable, SCRIPT, "2026-10-17"], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0 and "depuis le 2026-10-17" in r.stdout
    co = sqlite3.connect("file:" + chemin + "?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        co.execute("delete from trades")
    co.close()


def test_base_absente_ou_illisible_message_clair_sans_rien_creer(tmp_path):
    absent = os.path.join(str(tmp_path), "agent_ia.sqlite")
    r = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True, env=dict(os.environ, ARGENT_BASE=absent), timeout=60)
    assert r.returncode == 1 and "Base introuvable" in r.stdout and not os.path.exists(absent)
    open(absent, "w").write("ceci n'est pas une base")
    r = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True, env=dict(os.environ, ARGENT_BASE=absent), timeout=60)
    assert r.returncode == 1 and "Base illisible" in r.stdout and open(absent).read() == "ceci n'est pas une base"


def test_aucun_module_du_bot_aucun_reseau_aucune_ecriture_dans_le_code(tmp_path, monkeypatch):
    texte = open(SCRIPT, encoding="utf-8").read()
    arbre = ast.parse(texte)
    importes = {a.name.split(".")[0] for n in ast.walk(arbre) if isinstance(n, ast.Import) for a in n.names}
    importes |= {(n.module or "").split(".")[0] for n in ast.walk(arbre) if isinstance(n, ast.ImportFrom)}
    assert importes == {"os", "re", "sqlite3", "sys", "datetime"}
    appels = {n.func.id for n in ast.walk(arbre) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "open" not in appels and "exec" not in appels and "eval" not in appels and "__import__" not in appels
    for interdit in ("urllib", "requests", "socket", "subprocess", "os.remove", "os.replace", "os.system", ".write(", "insert ", "update ",
                     "delete ", "drop ", "pragma", "/.env", '".env"', "dotenv"):
        assert interdit not in texte.lower(), interdit
    assert "mode=ro" in texte

    def _refus(*a, **k):
        raise AssertionError("appel reseau interdit")
    monkeypatch.setattr(socket.socket, "connect", _refus)
    monkeypatch.setattr(socket, "create_connection", _refus)
    assert "fin du rapport" in OA.rapport(OA.lire(_base(tmp_path, _jeu(30))))


def _jeu_urgence():
    base = {"source": "PAPER", "date_ouverture": "2026-11-03 13:05", "date_fermeture": "2026-11-03 13:40"}
    jeu = [dict(base, symbole="LDOUSDT", strategie="macd_cross", montant_eur=200.0, gain_eur=-2.6, variation_pct=-1.2,
                raison="SL-URGENCE-ABSOLU (perte -1.2%, seuil -1.1%)", sl_risque=0.8),
           dict(base, symbole="LDOUSDT", strategie="macd_cross", montant_eur=100.0, gain_eur=-1.0, variation_pct=-0.9,
                raison="SL-URGENCE-ABSOLU (perte -0.9%, seuil -0.8%)", date_fermeture="2026-11-03 17:40"),
           dict(base, symbole="SOLUSDT", strategie="rsi_oversold", montant_eur=100.0, gain_eur=-0.7, variation_pct=-0.55,
                raison="SL-EXEC (perte -0.6%, SL=0.5%)"),
           dict(base, symbole="SOLUSDT", strategie="rsi_oversold", montant_eur=100.0, gain_eur=-0.5, variation_pct=-0.35,
                raison="SL-EXEC (perte -0.4%, SL=0.3%)"),
           dict(base, symbole="SOLUSDT", strategie="rsi_oversold", montant_eur=100.0, gain_eur=0.4, variation_pct=0.6,
                raison="SL-EXEC (gain +0.6%, SL=0.5%)"),
           dict(base, symbole="ETHUSDT", strategie="rsi_oversold", montant_eur=100.0, gain_eur=1.1, variation_pct=1.3, raison="TP (+1.3%)")]
    return jeu


def test_stops_d_urgence_compares_aux_stops_normaux_et_frais(tmp_path):
    trades = OA.lire(_base(tmp_path, _jeu_urgence()))
    assert OA.seuil(trades[0]) in (1.1, 0.8) and OA.seuil({"raison": "SL-EXEC (perte -0.6%, SL=0.5%)"}) == 0.5
    assert OA.seuil({"raison": "TP (+1.3%)"}) is None and OA.seuil({"raison": None}) is None
    texte = OA.rapport_urgence(trades)
    assert "Stops d'urgence : 2, pour -3.60 EUR" in texte
    assert "stops d'urgence       2 trades  mise 150.00 EUR  perte -1.05 %  seuil 0.95 %  -1.80 EUR / trade" in texte
    assert "stops normaux         2 trades  mise 100.00 EUR  perte -0.45 %  seuil 0.40 %  -0.60 EUR / trade" in texte   # le stop gagnant n'y est pas
    assert "mise x 1.50, perte en % x 2.33" in texte
    assert "(le prix a saute le stop)      : 1" in texte and "(coupe avant le stop) : 0" in texte and "non note a l'ouverture                                : 1" in texte
    assert "-1.20 %   1.1 %   0.8 %   -2.60 EUR    35 min" in texte and "-0.90 %   0.8 %     ? %   -1.00 EUR   275 min" in texte
    assert "LDOUSDT" in texte and "UN PAR UN" in texte and texte.count(" min") >= 2 and "  35 min" in texte and " 275 min" in texte
    assert "Mise moyenne : 116.67 EUR sur 6 trades" in texte and "Frais estimes (0,2 % aller-retour) : 1.40 EUR" in texte
    assert "Resultat : -3.30 EUR ; avant frais, environ -1.90 EUR" in texte and texte.endswith("fin du rapport")
    assert max(len(l) for l in texte.splitlines()) <= 100
    sans = OA.rapport_urgence([t for t in trades if "URGENCE" not in t["raison"]])
    assert "Aucun stop d'urgence" in sans


def test_commande_urgence_en_lecture_seule(tmp_path):
    chemin = _base(tmp_path, _jeu_urgence())
    avant, fichiers = _empreinte(chemin), sorted(os.listdir(str(tmp_path)))
    r = subprocess.run([sys.executable, SCRIPT, "urgence"], capture_output=True, text=True, env=dict(os.environ, ARGENT_BASE=chemin), timeout=60)
    assert r.returncode == 0 and "LES STOPS D'URGENCE" in r.stdout and "fin du rapport" in r.stdout and r.stderr == ""
    assert _empreinte(chemin) == avant and sorted(os.listdir(str(tmp_path))) == fichiers
