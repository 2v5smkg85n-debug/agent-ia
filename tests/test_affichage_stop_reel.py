"""Affichage du stop reel (11/12/2026) : le tableau de bord, Telegram et le chat montrent le stop et l'objectif appliques."""
import json
import os
import subprocess
import sys
from datetime import datetime

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
import affichage_stop_reel as aff  # noqa: E402

ALGO = {"symbole": "ALGOUSDT", "strategie": "hausse_hebdo", "date_ouverture": "2026-12-10 20:05", "montant_eur": 10.0,
        "tp_adaptatif": 2.0, "sl_adaptatif": 1.0, "sl_risque": 28.72, "tp_risque": 86.16, "barriere_h": 168}
ANCIENNE = {"symbole": "BTCUSDT", "strategie": "essai_bougies", "date_ouverture": "2026-12-10 08:00", "montant_eur": 50.0,
            "tp_adaptatif": 0.9, "sl_adaptatif": 0.5}


def test_depot_deja_corrige_et_ancre_unique_dans_la_version_d_avant():
    actuel = open(os.path.join(RACINE, "paper_trading.py"), encoding="utf-8").read()
    assert aff.poser(actuel) == (actuel, "deja")
    avant, etat = aff.retirer(actuel)
    assert etat == "retire" and avant.count(aff.ANCIEN) == 1 and aff.NOUVEAU not in avant
    assert aff.poser(avant) == (actuel, "pose")
    assert aff.retirer(avant) == (avant, "absent")
    assert aff.poser("rien")[1] == "le bloc attendu est present 0 fois au lieu d'une"
    assert aff.poser(avant + aff.ANCIEN)[1] == "le bloc attendu est present 2 fois au lieu d'une"


def test_seul_l_affichage_change_dans_le_code():
    # le bloc pose ne touche que les deux champs affiches ; les champs appliques (sl_risque, tp_risque) ne bougent pas
    for cle in ("sl_risque", "tp_risque\"", "barriere_h", "montant"):
        assert cle not in aff.NOUVEAU.replace("_tp_risque or", "").replace("_sl_risque or", "").replace("(tp_risque / sl_risque)", "")
    code = open(os.path.join(RACINE, "paper_trading.py"), encoding="utf-8").read()
    assert code.count('"sl_risque": _sl_risque,') == 1 and code.count('"tp_risque": _tp_risque,') == 1


def test_positions_ouvertes_alignees_sur_les_valeurs_appliquees():
    pf = {"positions": [dict(ALGO), dict(ANCIENNE)], "liquidites": 940.0}
    changes = aff.corriger_positions(pf)
    assert changes == [{"tp_adaptatif": 2.0, "sl_adaptatif": 1.0, "symbole": "ALGOUSDT", "date_ouverture": "2026-12-10 20:05"}]
    assert pf["positions"][0]["tp_adaptatif"] == 86.16 and pf["positions"][0]["sl_adaptatif"] == 28.72
    assert pf["positions"][0]["sl_risque"] == 28.72 and pf["positions"][0]["tp_risque"] == 86.16 and pf["positions"][0]["barriere_h"] == 168
    assert pf["positions"][1] == ANCIENNE and pf["liquidites"] == 940.0        # une position sans stop applique n'est pas touchee
    assert aff.corriger_positions(pf) == []                                     # deuxieme passage : plus rien a faire
    assert aff.remettre_positions(pf, changes) == 1 and pf["positions"][0] == ALGO


def test_ligne_lisible_avec_la_date_limite():
    l = aff.ligne_position(ALGO, maintenant=datetime(2026, 12, 11, 15, 48))
    assert "stop applique -28.72 %" in l and "objectif applique +86.16 %" in l
    assert "sortie au plus tard le 17/12 a 20:05 UTC (dans 148 h)" in l
    assert "AFFICHE A TORT : TP 2.0 % / SL 1.0 %" in l
    corrigee = dict(ALGO, tp_adaptatif=86.16, sl_adaptatif=28.72)
    assert "AFFICHE A TORT" not in aff.ligne_position(corrigee)
    assert "celui du bot par defaut" in aff.ligne_position(ANCIENNE)


def _lancer(cible, *args):
    e = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    e.update(CIBLE=str(cible), SANS_REDEMARRAGE="1")
    r = subprocess.run([sys.executable, "-B", os.path.join(RACINE, "affichage_stop_reel.py")] + list(args), capture_output=True, text=True, timeout=120, env=e)
    return r.returncode, r.stdout + r.stderr


def _dossier(tmp_path, positions):
    code = "def ouvrir(_tp_etoile, _sl_etoile, _tp_risque, _sl_risque):\n    return {\n" + aff.ANCIEN + '        "sl_risque": _sl_risque,\n    }\n'
    (tmp_path / "paper_trading.py").write_text(code, encoding="utf-8")
    (tmp_path / "paper_trading.json").write_text(json.dumps({"positions": positions, "liquidites": 990.0, "historique": []}))
    return code


def test_pose_etat_deja_annuler_de_bout_en_bout(tmp_path):
    code = _dossier(tmp_path, [dict(ALGO), dict(ANCIENNE)])
    rc, sortie = _lancer(tmp_path, "etat")
    assert rc == 1 and "PAS posee" in sortie and "AFFICHE A TORT" in sortie
    rc, sortie = _lancer(tmp_path)
    assert rc == 0 and "AFFICHAGE_POSE : le stop et l'objectif affiches sont ceux que le bot applique." in sortie, sortie
    assert "Positions ouvertes corrigees (affichage seulement) : 1" in sortie
    pf = json.loads((tmp_path / "paper_trading.json").read_text())
    assert pf["positions"][0]["tp_adaptatif"] == 86.16 and pf["positions"][0]["sl_adaptatif"] == 28.72 and pf["positions"][1] == ANCIENNE
    assert pf["liquidites"] == 990.0 and pf["historique"] == []
    assert aff.NOUVEAU in (tmp_path / "paper_trading.py").read_text(encoding="utf-8")
    ns = {}
    exec((tmp_path / "paper_trading.py").read_text(encoding="utf-8"), ns)
    assert ns["ouvrir"](2.0, 1.0, 86.16, 28.72) == {"tp_adaptatif": 86.16, "sl_adaptatif": 28.72, "sl_risque": 28.72}
    assert ns["ouvrir"](2.0, 1.0, None, None) == {"tp_adaptatif": 2.0, "sl_adaptatif": 1.0, "sl_risque": None}   # sans stop applique : comme avant
    gardes = os.listdir(tmp_path / "sauvegardes" / "affichage_stop_reel")
    assert "fiche.json" in gardes and len(gardes) == 2
    rc, sortie = _lancer(tmp_path, "etat")
    assert rc == 0 and "posee" in sortie and "AFFICHE A TORT" not in sortie
    rc, sortie = _lancer(tmp_path)
    assert rc == 0 and "deja posee" in sortie
    rc, sortie = _lancer(tmp_path, "annuler")
    assert rc == 0 and "AFFICHAGE_ANNULE" in sortie, sortie
    assert (tmp_path / "paper_trading.py").read_text(encoding="utf-8") == code
    assert json.loads((tmp_path / "paper_trading.json").read_text())["positions"] == [ALGO, ANCIENNE]
    rc, sortie = _lancer(tmp_path, "annuler")
    assert rc == 0 and "Rien a annuler" in sortie


def test_arret_sans_rien_changer_sur_une_version_inconnue(tmp_path):
    _dossier(tmp_path, [dict(ALGO)])
    (tmp_path / "paper_trading.py").write_text("x = 1\n", encoding="utf-8")
    avant = (tmp_path / "paper_trading.json").read_text()
    rc, sortie = _lancer(tmp_path)
    assert rc == 1 and "Ce n'est pas une version connue" in sortie
    assert (tmp_path / "paper_trading.json").read_text() == avant and not (tmp_path / "sauvegardes").exists()


def test_le_tableau_de_bord_et_le_chat_lisent_bien_ces_champs():
    # garde-fou : si l'affichage change de champ un jour, ce test le signale
    assert 'p.get("tp_adaptatif")' in open(os.path.join(RACINE, "dashboard_premium.py"), encoding="utf-8").read()
    chat = open(os.path.join(RACINE, "chat_naturel.py"), encoding="utf-8").read()
    assert 'tp = pos.get("tp_adaptatif", 0)' in chat and 'sl = pos.get("sl_adaptatif", 0)' in chat


def test_la_fermeture_automatique_du_chat_reste_inerte_pour_les_positions_du_bot():
    # chat_naturel.py (cerveau proactif) ferme une position si la perte depasse 0,7 x sl_adaptatif, MAIS seulement si la
    # position porte un champ prix_actuel. Le bot n'ecrit jamais ce champ : ce bloc ne s'applique donc pas a ses positions,
    # et changer la valeur affichee ne change aucune sortie. Si le bot se met un jour a ecrire prix_actuel, ce test le dit.
    code = open(os.path.join(RACINE, "paper_trading.py"), encoding="utf-8").read()
    assert '"prix_actuel":' not in code and '["prix_actuel"] =' not in code
    chat = open(os.path.join(RACINE, "chat_naturel.py"), encoding="utf-8").read()
    assert 'prix_actuel = pos.get("prix_actuel", 0)\n            if prix_entree and prix_actuel:' in chat
