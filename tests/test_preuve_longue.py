"""Tests hors ligne du 10/12/2026 : la preuve longue (une strategie mesuree perdante sur huit ans n'ouvre pas) et
l'installeur qui la pose puis remet le portefeuille virtuel a 1000 EUR sans rien effacer."""
import hashlib
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import installer_preuve_longue as INST  # noqa: E402

ETAT = ("paper_trading.json", "trades_archive.json", "protection_capital.json", "learning_trader.json", "registre_strategies.json")


def _rs(tmp_path, monkeypatch, droits=("pattern_reversal", "donchian_breakout", "Volume_Spike"), preuve=True):
    import registre_strategies as rs
    monkeypatch.setattr(rs, "FICHIER", str(tmp_path / "registre.json"))
    monkeypatch.setattr(rs, "PT_FILE", str(tmp_path / "pt.json"))
    monkeypatch.setattr(rs, "ARCHIVE_FILE", str(tmp_path / "archive.json"))
    monkeypatch.setattr(rs, "PREUVE_FICHIER", str(tmp_path / "preuve_longue.json"))
    monkeypatch.setattr(rs, "_PREUVE", {"cle": None, "d": {}})
    monkeypatch.delenv("PREUVE_LONGUE", raising=False)
    monkeypatch.setenv("REGISTRE_REPRISES", "")
    (tmp_path / "registre.json").write_text(json.dumps({"strategies": {}, "historique_statuts": [], "forces": {}, "droits": list(droits)}))
    if preuve:
        (tmp_path / "preuve_longue.json").write_text(INST.texte_preuve(), encoding="utf-8")
    return rs


# ------------------------------------------------------------------ la regle
def test_fichier_du_depot_egal_aux_verdicts_de_l_installeur():
    assert open(os.path.join(RACINE, "preuve_longue.json"), encoding="utf-8").read() == INST.texte_preuve()
    s = INST.VERDICTS["strategies"]
    assert len(s) == 14 and sum(v["n"] for v in s.values()) == 459105
    for k, v in s.items():
        assert v["bas"] <= v["r"] <= v["haut"], k
        assert (v["verdict"] == "PERDANTE") == (v["haut"] < 0), k


def test_une_perdante_sur_huit_ans_n_ouvre_pas_meme_avec_un_droit(tmp_path, monkeypatch):
    rs = _rs(tmp_path, monkeypatch)
    assert rs.droits_accordes() == {"pattern_reversal", "donchian_breakout", "Volume_Spike"}
    assert rs.droits_supplementaires() == {"donchian_breakout"}
    assert rs.a_le_droit("donchian_breakout") and not rs.a_le_droit("pattern_reversal") and not rs.a_le_droit("volume_spike")
    assert rs.perdantes_longues() == {"pattern_reversal", "macd_cross", "vwap_bounce", "volume_spike", "breakout", "bollinger_bounce",
                                      "sma_trend", "rsi_oversold", "momentum", "divergence_rsi", "tsmom", "technique"}
    # le droit accorde n'est pas efface du registre : il est suspendu
    assert json.loads((tmp_path / "registre.json").read_text())["droits"] == ["pattern_reversal", "donchian_breakout", "Volume_Spike"]
    texte = rs.rapport_preuve()
    assert "suspendus par la preuve : Volume_Spike, pattern_reversal" in texte and "qui jouent : donchian_breakout" in texte
    assert max(len(x) for x in texte.splitlines()) <= 110


def test_les_vehicules_et_les_non_mesurees_ne_sont_jamais_concernes(tmp_path, monkeypatch):
    rs = _rs(tmp_path, monkeypatch, droits=("consensus_reversion", "tendance_multi"))
    for v in ("ia_autonome", "ouverture_ia_chat", "ia_chat", "manuel"):
        assert rs.a_le_droit(v)
    assert rs.droits_supplementaires() == {"consensus_reversion", "tendance_multi"}      # non mesuree, et « pas de preuve »
    d = json.loads(INST.texte_preuve())
    d["strategies"]["ia_autonome"] = {"n": 5000, "r": -0.2, "bas": -0.3, "haut": -0.1}     # meme si un rejeu le disait un jour
    d["strategies"]["petite"] = {"n": 299, "r": -0.5, "bas": -0.6, "haut": -0.4}           # trop peu de trades
    d["strategies"]["cassee"] = {"n": "beaucoup"}
    (tmp_path / "preuve_longue.json").write_text(json.dumps(d))
    os.utime(str(tmp_path / "preuve_longue.json"), (1, 1))
    assert rs.a_le_droit("ia_autonome") and not ({"ia_autonome", "petite", "cassee"} & rs.perdantes_longues())
    assert "pattern_reversal" in rs.perdantes_longues()


def test_regle_coupee_fichier_absent_ou_illisible(tmp_path, monkeypatch):
    rs = _rs(tmp_path, monkeypatch)
    tous = {"pattern_reversal", "donchian_breakout", "Volume_Spike"}
    for v in ("0", "non", "OFF", "false"):
        monkeypatch.setenv("PREUVE_LONGUE", v)
        assert rs.droits_supplementaires() == tous and rs.perdantes_longues() == set()
    assert "regle est coupee" in rs.rapport_preuve()
    monkeypatch.setenv("PREUVE_LONGUE", "1")
    assert rs.droits_supplementaires() == {"donchian_breakout"}
    (tmp_path / "preuve_longue.json").write_text("{pas du json")
    os.utime(str(tmp_path / "preuve_longue.json"), (2, 2))
    assert rs.droits_supplementaires() == tous
    os.remove(str(tmp_path / "preuve_longue.json"))
    assert rs.droits_supplementaires() == tous and "absent ou illisible" in rs.rapport_preuve()


def test_un_nouveau_rejeu_rend_le_droit_sans_toucher_au_registre(tmp_path, monkeypatch):
    rs = _rs(tmp_path, monkeypatch)
    assert not rs.a_le_droit("pattern_reversal")
    d = json.loads(INST.texte_preuve())
    d["strategies"]["pattern_reversal"].update({"r": 0.05, "bas": -0.01, "haut": 0.11})
    (tmp_path / "preuve_longue.json").write_text(json.dumps(d))
    os.utime(str(tmp_path / "preuve_longue.json"), (3, 3))
    assert rs.a_le_droit("pattern_reversal") and not rs.a_le_droit("volume_spike")


def test_le_laboratoire_ne_promeut_plus_une_perdante_sur_huit_ans(tmp_path, monkeypatch):
    from test_laboratoire import _evals, _labo
    lab, rs = _labo(tmp_path, monkeypatch)
    monkeypatch.setattr(rs, "PREUVE_FICHIER", str(tmp_path / "preuve_longue.json"))
    monkeypatch.setattr(rs, "_PREUVE", {"cle": None, "d": {}})
    monkeypatch.delenv("PREUVE_LONGUE", raising=False)
    (tmp_path / "preuve_longue.json").write_text(INST.texte_preuve(), encoding="utf-8")
    jours = [[2.0, 2.0, 2.0, -1.0, 2.0, 2.0]] * 14                       # 84 trades virtuels gagnants sur 14 jours
    _evals(lab, "macd_cross", jours)
    _evals(lab, "donchian_breakout", jours)
    assert [c["strategie"] for c in lab.candidats()] == ["donchian_breakout"]
    monkeypatch.setenv("PREUVE_LONGUE", "0")                              # regle coupee : comme avant
    assert [c["strategie"] for c in lab.candidats()] == ["donchian_breakout", "macd_cross"]


# ------------------------------------------------------------------ les blocs de l'installeur
def _anciens():
    reg = open(os.path.join(RACINE, "registre_strategies.py"), encoding="utf-8").read()
    lab = open(os.path.join(RACINE, "laboratoire.py"), encoding="utf-8").read()
    # 11/12/2026 : le registre a recu depuis le reglage HAUSSE_HEBDO_MAX_POSITIONS (installer_univers_kraken.py) ;
    # on le retire d'abord pour retrouver le fichier tel qu'il etait au moment de la reparation.
    # 25/12/2026 : puis les places de hausse_hebdo (installer_places_hebdo.py), retirees de la meme facon.
    import installer_places_hebdo as places
    reg, etat = places.retirer(reg, places.BLOCS_REG)
    assert etat == "retire"
    import installer_univers_kraken as univers
    reg, etat = univers.retirer(reg, univers.BLOCS_REG)
    assert etat == "retire"
    assert reg.count(INST.NOUVEAU_REGISTRE) == 1 and lab.count(INST.NOUVEAU_LABO) == 1
    return reg.replace(INST.NOUVEAU_REGISTRE, INST.ANCIEN_REGISTRE), reg, lab.replace(INST.NOUVEAU_LABO, INST.ANCIEN_LABO), lab


def test_blocs_de_l_installeur_egaux_au_depot():
    reg0, reg1, lab0, lab1 = _anciens()
    # empreintes des deux fichiers du depot avant la reparation (commit 96c6af0)
    assert hashlib.sha256(reg0.encode("utf-8")).hexdigest().startswith(EMPREINTE_REGISTRE)
    assert hashlib.sha256(lab0.encode("utf-8")).hexdigest().startswith(EMPREINTE_LABO)
    assert INST.corriger_registre(reg0) == (reg1, "pose") and INST.corriger_registre(reg1) == (reg1, "deja")
    assert INST.corriger_labo(lab0) == (lab1, "pose") and INST.corriger_labo(lab1) == (lab1, "deja")
    for touche in (reg0.replace(INST.ANCIEN_REGISTRE, ""), reg0 + INST.ANCIEN_REGISTRE, reg1.replace("PREUVE_N_MIN = 300", "PREUVE_N_MIN = 3")):
        assert INST.corriger_registre(touche)[1] not in ("pose", "deja") and INST.corriger_registre(touche)[0] == touche
    for touche in (lab0.replace("def candidats(", "def autres("), lab0.replace(INST.ANCIEN_LABO, ""), lab0 + INST.ANCIEN_LABO):
        assert INST.corriger_labo(touche)[1] not in ("pose", "deja") and INST.corriger_labo(touche)[0] == touche
    assert INST._essai(reg1) is None and INST._essai(reg0) is not None


def test_l_installeur_ne_retire_aucune_securite_et_ne_touche_pas_au_reel():
    reg0, reg1, lab0, lab1 = _anciens()
    # lignes de l'ancien code absentes du nouveau : aucune dans le registre, une seule dans le laboratoire (la condition, elargie)
    assert [x for x in reg0.splitlines() if x.strip() and x not in reg1.splitlines()] == []
    assert [x for x in lab0.splitlines() if x.strip() and x not in lab1.splitlines()] == [
        "        if k in forces or int((promos.get(k) or {}).get(\"n\", 0)) >= PROMOS_MAX:"]
    source = open(os.path.join(RACINE, "installer_preuve_longue.py"), encoding="utf-8").read()
    for interdit in ("kraken" + "_reel", "REGISTRE_EPOQUE", "binance", "rmtree(RACINE", "entonnoir", "protection_capital.py"):
        assert interdit not in source, interdit
    # le seul fichier de reglages cite l'est dans un commentaire ou un message : l'installeur ne l'ouvre jamais
    assert '".env"' not in source and "'.env'" not in source


EMPREINTE_REGISTRE = "dfd4baa5febf"
EMPREINTE_LABO = "d40c7ff94f67"


# ------------------------------------------------------------------ l'installeur joue sur une copie
def _faux_systeme(dossier, bot):
    """Faux « sudo » et faux « systemctl » : un service est « actif » si son fichier temoin existe. Avec FAUX_BOT_CASSE=1,
    paper_trading.service ne demarre pas tant que registre_strategies.py contient la preuve longue."""
    faux = dossier / "fauxbin"
    faux.mkdir()
    journal = dossier / "journal"
    (faux / "sudo").write_text("#!/bin/sh\n[ \"$1\" = \"-n\" ] && shift\n[ \"$FAUX_SUDO_REFUSE\" = \"1\" ] && exit 1\nexec \"$@\"\n", encoding="utf-8")
    (faux / "systemctl").write_text(
        "#!/bin/sh\nT='" + str(dossier) + "/actif_'\"$2\"\n[ \"$2\" = \"--quiet\" ] && T='" + str(dossier) + "/actif_'\"$3\"\ncase \"$1\" in\n"
        "  is-active) [ -f \"$T\" ]; exit $? ;;\n"
        "  stop) echo \"stop $2\" >> '" + str(journal) + "'; rm -f \"$T\"; exit 0 ;;\n"
        "  start|restart) echo \"start $2\" >> '" + str(journal) + "'\n"
        "     if [ \"$FAUX_BOT_CASSE\" = \"1\" ] && [ \"$2\" = \"paper_trading.service\" ] && grep -q 'def perdantes_longues' '"
        + str(bot / "registre_strategies.py") + "'; then exit 0; fi\n"
        "     touch \"$T\"; exit 0 ;;\nesac\nexit 0\n", encoding="utf-8")
    for nom in ("sudo", "systemctl"):
        os.chmod(str(faux / nom), 0o755)
    for s in INST.SERVICES:
        (dossier / ("actif_" + s)).write_text("1", encoding="utf-8")
    return str(faux) + os.pathsep + os.environ.get("PATH", "")


def _lancer(bot, chemin, *args, **env):
    e = dict(os.environ, CIBLE=str(bot), PATH=chemin, ATTENTE_S="0")
    for k in ("SANS_REDEMARRAGE", "SANS_DEPART", "PREUVE_LONGUE", "REGISTRE_REPRISES", "PYTHONPATH"):
        e.pop(k, None)
    e.update(env)
    return subprocess.run([sys.executable, os.path.join(RACINE, "installer_preuve_longue.py")] + list(args), env=e,
                          capture_output=True, text=True, timeout=600)


def _trade(i, strat, gain):
    return {"symbole": "S%dUSDT" % (i % 7), "nom": "S%d" % (i % 7), "strategie": strat, "gain_eur": gain, "montant": 120.0,
            "prix_entree": 10.0, "prix_sortie": 10.0 + gain / 12.0, "variation_pct": gain / 1.2,
            "date_ouverture": "2026-11-%02d 10:%02d" % (1 + i % 28, i % 60), "date_fermeture": "2026-11-%02d 14:%02d" % (1 + i % 28, i % 60),
            "raison": "STOP" if gain < 0 else "OBJECTIF"}


def _copie(tmp_path):
    reg0, reg1, lab0, lab1 = _anciens()
    bot = tmp_path / "bot"
    bot.mkdir()
    for nom in os.listdir(RACINE):
        if nom.endswith(".py") and os.path.isfile(os.path.join(RACINE, nom)):
            shutil.copy2(os.path.join(RACINE, nom), str(bot / nom))
    (bot / "registre_strategies.py").write_text(reg0, encoding="utf-8")
    (bot / "laboratoire.py").write_text(lab0, encoding="utf-8")
    os.remove(str(bot / "installer_preuve_longue.py"))
    trades = [_trade(i, "ia_autonome" if i % 3 else "pattern_reversal", -1.5 if i % 2 else 1.1) for i in range(40)]
    pf = {"capital_initial": 1000.0, "liquidites": 742.5, "trades_fermes": trades, "total_frais": 9.6, "etoiles": ["SOLUSDT"],
          "positions": [{"symbole": "ICPUSDT", "nom": "ICP", "strategie": "ia_autonome", "montant": 120.0, "prix_entree": 3.2, "quantite": 37.5,
                         "date_ouverture": "2026-12-05 21:10"}],
          "historique": [{"date": "2026-10-17 10:00", "valeur": 1000.0}]}
    (bot / "paper_trading.json").write_text(json.dumps(pf), encoding="utf-8")
    (bot / "trades_archive.json").write_text(json.dumps({"cree_le": "2026-10-17 10:00", "departs": [], "trades": [
        _trade(100 + i, "momentum", -2.0) for i in range(5)]}), encoding="utf-8")
    (bot / "protection_capital.json").write_text(json.dumps({"peak": 1011.0, "paused": True, "raison": "drawdown", "consecutive_losses": 4,
                                                           "pause_start": 5}), encoding="utf-8")
    (bot / "learning_trader.json").write_text(json.dumps({"montant_ia": 120, "lecons": ["ne pas acheter un couteau qui tombe"]}), encoding="utf-8")
    (bot / "registre_strategies.json").write_text(json.dumps({"strategies": {}, "historique_statuts": [], "forces": {},
                                                             "droits": ["pattern_reversal", "volume_spike", "donchian_breakout"]}), encoding="utf-8")
    return bot, reg0, reg1, lab0, lab1


def _etat(bot):
    return {f: (bot / f).read_text(encoding="utf-8") if (bot / f).exists() else None for f in ETAT}


def _journal(tmp_path):
    return (tmp_path / "journal").read_text().split("\n")[:-1] if (tmp_path / "journal").exists() else []


def test_installeur_normal_puis_relance_puis_annulations(tmp_path):
    bot, reg0, reg1, lab0, lab1 = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    avant = _etat(bot)
    r = _lancer(bot, chemin)
    assert r.returncode == 0, r.stdout + r.stderr
    for attendu in ("PREUVE_LONGUE_POSEE", "NOUVEAU_DEPART_FAIT", "NOUVEAU DEPART OK", "Portefeuille avant : liquidites 742.50 EUR, 1 position(s), 40 trade(s)",
                    "Portefeuille apres : liquidites 1000.00 EUR, 0 position(s), 0 trade(s)", "suspendus par la preuve : pattern_reversal, volume_spike",
                    "qui jouent : donchian_breakout", "Services redemarres et en marche : paper_trading.service, chat_naturel.service"):
        assert attendu in r.stdout, attendu + "\n" + r.stdout
    assert (bot / "registre_strategies.py").read_text(encoding="utf-8") == reg1 and (bot / "laboratoire.py").read_text(encoding="utf-8") == lab1
    assert (bot / "preuve_longue.json").read_text(encoding="utf-8") == INST.texte_preuve()
    garde = bot / "sauvegardes" / "preuve_longue"
    assert (garde / "registre_strategies.py").read_text(encoding="utf-8") == reg0 and (garde / "laboratoire.py").read_text(encoding="utf-8") == lab0
    dossiers = sorted(p for p in garde.iterdir() if p.is_dir() and p.name.startswith("etat_avant_"))
    assert len(dossiers) == 1 and {f: (dossiers[0] / f).read_text(encoding="utf-8") for f in ETAT} == avant   # tout l'etat d'avant est garde
    # le portefeuille repart a 1000 EUR, rien n'est efface
    pf = json.loads((bot / "paper_trading.json").read_text())
    assert pf["liquidites"] == 1000.0 and pf["positions"] == [] and pf["trades_fermes"] == [] and pf["etoiles"] == ["SOLUSDT"]
    arch = json.loads((bot / "trades_archive.json").read_text())
    assert len(arch["trades"]) == 5 + 40 + 1 and arch["departs"][-1]["trades_archives"] == 40
    assert len(list((bot / "archives").iterdir())) == 1
    pc = json.loads((bot / "protection_capital.json").read_text())
    assert pc["peak"] == 1000.0 and pc["paused"] is False
    lt = json.loads((bot / "learning_trader.json").read_text())
    assert lt["montant_ia"] == 200 and lt["lecons"] == ["ne pas acheter un couteau qui tombe"]            # la memoire reste
    reg = json.loads((bot / "registre_strategies.json").read_text())
    assert reg["droits"] == ["donchian_breakout", "pattern_reversal", "volume_spike"] or sorted(reg["droits"]) == ["donchian_breakout", "pattern_reversal", "volume_spike"]
    assert _journal(tmp_path) == ["stop paper_trading.service", "stop chat_naturel.service", "start paper_trading.service", "start chat_naturel.service"]
    assert not list(bot.glob("*.essai_preuve.py")) and not (bot / "__pycache__").exists()

    r = _lancer(bot, chemin, "etat")
    assert r.returncode == 0 and "PREUVE LONGUE" in r.stdout and "liquidites 1000.00 EUR" in r.stdout

    r = _lancer(bot, chemin, SANS_DEPART="1")                           # relance sans depart : rien a faire, rien n'est arrete
    assert r.returncode == 0 and "deja en place" in r.stdout and len(_journal(tmp_path)) == 4

    apres = _etat(bot)
    r = _lancer(bot, chemin, "annuler")                                 # le code seul
    assert r.returncode == 0 and "PREUVE_LONGUE_ANNULEE" in r.stdout
    assert (bot / "registre_strategies.py").read_text(encoding="utf-8") == reg0 and (bot / "laboratoire.py").read_text(encoding="utf-8") == lab0
    assert _etat(bot) == apres and (tmp_path / "actif_paper_trading.service").exists()

    r = _lancer(bot, chemin, "annuler-depart")                          # le portefeuille d'avant, rien d'efface
    assert r.returncode == 0 and "DEPART_ANNULE" in r.stdout and "liquidites 742.50 EUR, 1 position(s), 40 trade(s)" in r.stdout
    assert _etat(bot) == avant
    remplaces = sorted(p for p in garde.iterdir() if p.is_dir() and p.name.startswith("etat_remplace_"))
    assert len(remplaces) == 1 and {f: (remplaces[0] / f).read_text(encoding="utf-8") for f in ETAT} == apres
    r = _lancer(bot, chemin, "annuler-depart")                          # une seconde fois : plus rien a remettre
    assert r.returncode == 0 and "Rien a remettre" in r.stdout and _etat(bot) == avant

    r = _lancer(bot, chemin, SANS_DEPART="1")                           # on peut reposer la regle sans toucher au portefeuille
    assert r.returncode == 0 and "PREUVE_LONGUE_POSEE" in r.stdout and "NOUVEAU_DEPART_FAIT" not in r.stdout
    assert (bot / "registre_strategies.py").read_text(encoding="utf-8") == reg1 and _etat(bot)["paper_trading.json"] == avant["paper_trading.json"]


def test_installeur_version_inconnue_arret_sans_changement(tmp_path):
    bot, reg0, reg1, lab0, lab1 = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    autre = lab0.replace("if k in forces or int(", "if k in forces or float(")
    (bot / "laboratoire.py").write_text(autre, encoding="utf-8")
    avant = _etat(bot)
    r = _lancer(bot, chemin)
    assert r.returncode == 1 and "ARRET" in r.stdout and "Rien n'a ete change" in r.stdout
    assert hashlib.sha256(autre.encode("utf-8")).hexdigest() in r.stdout
    assert (bot / "registre_strategies.py").read_text(encoding="utf-8") == reg0 and (bot / "laboratoire.py").read_text(encoding="utf-8") == autre
    assert _etat(bot) == avant and not (bot / "sauvegardes").exists() and not (bot / "preuve_longue.json").exists() and _journal(tmp_path) == []
    (bot / "laboratoire.py").write_text(lab0, encoding="utf-8")
    os.remove(str(bot / "nouveau_depart.py"))
    r = _lancer(bot, chemin)
    assert r.returncode == 1 and "nouveau_depart.py introuvable" in r.stdout and _etat(bot) == avant and _journal(tmp_path) == []


def test_installeur_bot_qui_ne_repart_pas_retour_arriere_complet(tmp_path):
    bot, reg0, reg1, lab0, lab1 = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    avant = _etat(bot)
    r = _lancer(bot, chemin, FAUX_BOT_CASSE="1")
    assert r.returncode == 1 and "RETOUR ARRIERE" in r.stdout and "et le bot tourne" in r.stdout
    assert "PREUVE_LONGUE_POSEE" not in r.stdout and "NOUVEAU_DEPART_FAIT" not in r.stdout
    assert (bot / "registre_strategies.py").read_text(encoding="utf-8") == reg0 and (bot / "laboratoire.py").read_text(encoding="utf-8") == lab0
    assert _etat(bot) == avant and not (bot / "preuve_longue.json").exists()
    assert (tmp_path / "actif_paper_trading.service").exists() and (tmp_path / "actif_chat_naturel.service").exists()


def test_installeur_nouveau_depart_qui_echoue_retour_arriere(tmp_path):
    bot, reg0, reg1, lab0, lab1 = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    (bot / "nouveau_depart.py").write_text("import json, sys\njson.dump({'liquidites': 1}, open('paper_trading.json', 'w'))\nsys.exit(3)\n")
    avant = _etat(bot)
    r = _lancer(bot, chemin)
    assert r.returncode == 1 and "RETOUR ARRIERE : le nouveau depart a echoue" in r.stdout
    assert _etat(bot) == avant and (bot / "registre_strategies.py").read_text(encoding="utf-8") == reg0
    assert (tmp_path / "actif_paper_trading.service").exists()


def test_installeur_sudo_refuse_sans_redemarrage_et_bot_arrete(tmp_path):
    bot, reg0, reg1, lab0, lab1 = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    avant = _etat(bot)
    r = _lancer(bot, chemin, FAUX_SUDO_REFUSE="1")                      # le bot tourne et sudo demande un mot de passe
    assert r.returncode == 1 and "ARRET" in r.stdout and "Rien n'a ete change" in r.stdout
    assert (bot / "registre_strategies.py").read_text(encoding="utf-8") == reg0 and _etat(bot) == avant
    assert not (bot / "sauvegardes").exists() and not list(bot.glob("*.essai_preuve.py"))

    r = _lancer(bot, chemin, SANS_REDEMARRAGE="1")                      # bot en marche, pas d'arret : la regle seule, pas de depart
    assert r.returncode == 0 and "la remise a 1000 EUR est sautee" in r.stdout and "PREUVE_LONGUE_POSEE" in r.stdout
    assert "NOUVEAU_DEPART_FAIT" not in r.stdout and "sudo systemctl restart" in r.stdout
    assert (bot / "registre_strategies.py").read_text(encoding="utf-8") == reg1 and _etat(bot)["paper_trading.json"] == avant["paper_trading.json"]
    assert _journal(tmp_path) == []

    for s in INST.SERVICES:                                             # bot arrete : le depart se fait, rien n'est redemarre
        os.remove(str(tmp_path / ("actif_" + s)))
    r = _lancer(bot, chemin)
    assert r.returncode == 0 and "NOUVEAU_DEPART_FAIT" in r.stdout and "Aucun service ne tournait" in r.stdout
    assert json.loads((bot / "paper_trading.json").read_text())["liquidites"] == 1000.0 and _journal(tmp_path) == []
