"""Tests hors ligne du 6/12/2026 : le juge des refus (entonnoir.juger) prend son prix de depart dans les bougies
elles-memes (meme devise), et son installateur (remplacement cible, mise de cote des anciens jugements, retour arriere)."""
import hashlib
import json
import os
import subprocess
import sys
import time
import types

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

import installer_juge_devise as INST  # noqa: E402

EUR, USD = 1.50, 1.62          # le bot note le prix en euros, les bougies sont en dollars : 8 % d'ecart


def _isole(tmp_path):
    import entonnoir as en
    en.LOG = str(tmp_path / "log.jsonl")
    en.LOG_EVAL = str(tmp_path / "eval.jsonl")
    en._DEDUP.clear(); en._ETAT.clear(); en._BILAN["t"] = 0.0; en._BILAN["v"] = None
    en._ETAT_JOURNAL["src"], en._ETAT_JOURNAL["d"] = None, {}
    return en


def _refus(en, age_h=10.0, couche="bougies", armee=False, sym="ICPUSDT", prix=EUR):
    t0 = round(time.time() - age_h * 3600)
    with open(en.LOG, "a") as f:
        f.write(json.dumps({"ts": t0, "date": "x", "couche": couche, "sym": sym, "strategie": "s", "prix": prix,
                            "sl_pct": 1.5, "tp_pct": 3.0, "armee": armee}) + "\n")
    return t0


def _bougies(t0, suite, unite=1, sans=()):
    """Bougies d'une heure en dollars. La bougie n° 0 contient l'instant du refus et cloture a USD ; `suite` donne pour
    les bougies suivantes (haut, bas, cloture) en % de USD. `unite`=1000 : temps en millisecondes. `sans` : bougies absentes."""
    h0 = int(t0) // 3600 * 3600
    out = [{"temps": (h0 - 3600 * k) * unite, "ouverture": USD, "haut": USD * 1.002, "bas": USD * 0.998, "cloture": USD, "volume": 1.0}
           for k in (3, 2, 1)]
    out.append({"temps": h0 * unite, "ouverture": USD, "haut": USD * 1.05, "bas": USD * 0.95, "cloture": USD, "volume": 1.0})
    for i, (haut, bas, clot) in enumerate(suite, start=1):
        if i not in sans:
            out.append({"temps": (h0 + 3600 * i) * unite, "ouverture": USD, "haut": USD * (1 + haut / 100), "bas": USD * (1 + bas / 100),
                        "cloture": USD * (1 + clot / 100), "volume": 1.0})
    return out


def _brancher(monkeypatch, bougies):
    faux = types.ModuleType("indicateurs")
    faux.historique_ohlcv = lambda sym, tf, n: list(bougies)
    monkeypatch.setitem(sys.modules, "indicateurs", faux)


def _jugements(en):
    try:
        return [json.loads(x) for x in open(en.LOG_EVAL) if x.strip()]
    except FileNotFoundError:
        return []


CALME = [(0.4, -0.4, 0.1)] * 8


def test_refus_en_euros_bougies_en_dollars_stop(tmp_path, monkeypatch):
    en = _isole(tmp_path)
    t0 = _refus(en)
    _brancher(monkeypatch, _bougies(t0, [(0.3, -0.5, -0.2), (0.1, -1.8, -1.6)] + CALME[:6]))
    assert en.juger() == 1
    e = _jugements(en)[0]
    assert e["resultat"] == "sl" and e["r"] == -1.0           # l'ancien juge disait « tp » (+2) a cause des 8 % d'ecart
    assert e["juge"] == 2 and abs(e["ref"] - USD) < 1e-9


def test_refus_en_euros_bougies_en_dollars_objectif(tmp_path, monkeypatch):
    en = _isole(tmp_path)
    t0 = _refus(en)
    _brancher(monkeypatch, _bougies(t0, [(0.5, -0.5, 0.2), (3.2, -0.2, 2.9)] + CALME[:6]))
    assert en.juger() == 1
    e = _jugements(en)[0]
    assert e["resultat"] == "tp" and e["r"] == 2.0 and e["juge"] == 2


def test_refus_en_euros_bougies_en_dollars_neutre(tmp_path, monkeypatch):
    en = _isole(tmp_path)
    t0 = _refus(en)
    _brancher(monkeypatch, _bougies(t0, CALME[:7] + [(0.8, -0.3, 0.6)]))
    assert en.juger() == 1
    e = _jugements(en)[0]
    assert e["resultat"] == "neutre" and e["var_fin"] == 0.6 and e["r"] == 0.4      # +0,6 % pour un stop a 1,5 %
    en2 = _isole(tmp_path / "b") if (tmp_path / "b").mkdir() is None else None
    t0 = _refus(en2)
    _brancher(monkeypatch, _bougies(t0, CALME[:7] + [(0.2, -1.2, -0.9)]))
    assert en2.juger() == 1
    e = _jugements(en2)[0]
    assert e["resultat"] == "neutre" and e["var_fin"] == -0.9 and e["r"] == -0.6


def test_la_bougie_du_refus_ne_sert_que_de_depart(tmp_path, monkeypatch):
    """La bougie qui contient le refus a de grandes meches (+5 % / -5 %) : elles ne comptent pas, seules les suivantes jugent."""
    en = _isole(tmp_path)
    t0 = _refus(en)
    _brancher(monkeypatch, _bougies(t0, CALME))
    assert en.juger() == 1
    assert _jugements(en)[0]["resultat"] == "neutre"


def test_temps_en_millisecondes(tmp_path, monkeypatch):
    en = _isole(tmp_path)
    t0 = _refus(en)
    _brancher(monkeypatch, _bougies(t0, [(0.1, -1.8, -1.6)] + CALME[:7], unite=1000))
    assert en.juger() == 1
    e = _jugements(en)[0]
    assert e["resultat"] == "sl" and abs(e["ref"] - USD) < 1e-9


def test_bougie_de_depart_introuvable_rien_d_ecrit(tmp_path, monkeypatch):
    en = _isole(tmp_path)
    t0 = _refus(en)
    toutes = _bougies(t0, [(3.5, -0.1, 3.0)] + CALME[:7])
    _brancher(monkeypatch, [b for b in toutes if b["temps"] != int(t0) // 3600 * 3600])     # la bougie du refus manque
    assert en.juger() == 0 and _jugements(en) == []
    _brancher(monkeypatch, [])                                                              # aucune bougie
    assert en.juger() == 0 and _jugements(en) == []
    _brancher(monkeypatch, toutes)                                                          # elle revient : juge
    assert en.juger() == 1 and _jugements(en)[0]["resultat"] == "tp"


def test_suite_incomplete_on_attend_sauf_si_deja_tranche(tmp_path, monkeypatch):
    en = _isole(tmp_path)
    t0 = _refus(en)
    _brancher(monkeypatch, _bougies(t0, CALME[:5]))                 # 5 bougies sur 8, rien de touche : on attend
    assert en.juger() == 0 and _jugements(en) == []
    _brancher(monkeypatch, _bougies(t0, CALME[:2] + [(0.1, -2.0, -1.9)]))   # stop touche a la 3e : tranche
    assert en.juger() == 1 and _jugements(en)[0]["resultat"] == "sl"


def test_bougie_manquante_au_milieu(tmp_path, monkeypatch):
    """KuCoin n'envoie pas les bougies sans echange : un trou au milieu n'empeche pas de juger."""
    en = _isole(tmp_path)
    t0 = _refus(en)
    _brancher(monkeypatch, _bougies(t0, CALME[:7] + [(0.8, -0.3, 0.6)], sans=(3, 4)))
    assert en.juger() == 1 and _jugements(en)[0]["resultat"] == "neutre"


def test_vieux_refus_expire_et_refus_recent_attend(tmp_path, monkeypatch):
    en = _isole(tmp_path)
    _refus(en, age_h=100, sym="AAAUSDT")
    _refus(en, age_h=3, sym="BBBUSDT")
    _brancher(monkeypatch, [])
    assert en.juger() == 1
    e = _jugements(en)
    assert len(e) == 1 and e[0]["resultat"] == "expire" and e[0]["r"] == 0.0 and e[0]["juge"] == 2 and e[0]["ref"] is None
    assert en.bilan()["n_juges"] == 0                               # un refus expire ne compte dans aucun bilan


def _vieux_jugements(en, couche, n, resultat):
    with open(en.LOG_EVAL, "a") as f:
        for i in range(n):
            f.write(json.dumps({"cle": f"{couche}|X|s|v{i}", "couche": couche, "sym": "XUSDT", "strategie": "s", "armee": False,
                                "resultat": resultat, "r": 2.0 if resultat == "tp" else -1.0}) + "\n")
    en._BILAN["t"] = 0.0


def test_couches_apres_mise_de_cote_des_anciens_jugements(tmp_path):
    """Ce que fait vraiment l'entonnoir quand l'ancien fichier de jugements est mis de cote et que le bot redemarre :
    les couches desarmees redeviennent ARMEES (etat par defaut sous 30 jugements) ; elles ne sont desarmees de nouveau
    qu'avec 30 jugements ou plus et un R evite <= -10."""
    en = _isole(tmp_path)
    for _ in range(3):
        _refus(en, couche="bougies", armee=False)          # le journal des refus dit : couche desarmee
    _vieux_jugements(en, "bougies", 40, "tp")              # anciens jugements faux : tout « tp »
    assert en.armee("bougies") is False and en.desarmees() == ["bougies"]

    os.replace(en.LOG_EVAL, str(tmp_path / "eval_mis_de_cote.jsonl"))       # l'installateur
    en = _isole(tmp_path)                                                   # le redemarrage : memoire vide
    assert en.armee("bougies") is True and en.desarmees() == []            # de nouveau armee, tout de suite

    _vieux_jugements(en, "bougies", 29, "tp")                               # 29 jugements : toujours trop peu
    assert en.armee("bougies") is True
    _vieux_jugements(en, "bougies", 1, "tp")                                # 30 jugements, R evite = -60 : desarmee
    assert en.armee("bougies") is False and en.desarmees() == ["bougies"]
    _vieux_jugements(en, "bougies", 70, "sl")                               # R evite remonte a +10 : rearmee seule
    assert en.armee("bougies") is True

    en = _isole(tmp_path / "b") if (tmp_path / "b").mkdir() is None else None
    _vieux_jugements(en, "volatilite", 30, "sl")                            # 30 jugements justes, R evite +30
    assert en.armee("volatilite") is True


def test_entre_moins_dix_et_zero_l_etat_vient_du_journal_des_refus(tmp_path):
    """A 30 jugements, avec un R evite entre -10 et 0, l'entonnoir reprend le dernier etat note dans le journal des refus :
    desarmee si la couche n'a refuse aucun signal depuis le redemarrage, armee si elle en a refuse un (note « armee »)."""
    en2 = _isole(tmp_path / "b") if (tmp_path / "b").mkdir() is None else None
    _refus(en2, couche="bougies", armee=False)
    _refus(en2, couche="bougies", armee=True, sym="AUTREUSDT")      # un refus depuis le redemarrage, note « armee »
    _vieux_jugements(en2, "bougies", 16, "sl")
    _vieux_jugements(en2, "bougies", 14, "tp")             # 30 jugements, R evite = 16 - 28 = -12 : desarmee
    assert en2.armee("bougies") is False
    en3 = _isole(tmp_path / "c") if (tmp_path / "c").mkdir() is None else None
    _refus(en3, couche="bougies", armee=False)
    _refus(en3, couche="bougies", armee=True, sym="AUTREUSDT")
    _vieux_jugements(en3, "bougies", 18, "sl")
    _vieux_jugements(en3, "bougies", 12, "tp")             # 30 jugements, R evite = 18 - 24 = -6 : reste armee
    assert en3.armee("bougies") is True
    en4 = _isole(tmp_path / "d") if (tmp_path / "d").mkdir() is None else None
    _refus(en4, couche="bougies", armee=False)             # aucun refus depuis le redemarrage
    _vieux_jugements(en4, "bougies", 18, "sl")
    _vieux_jugements(en4, "bougies", 12, "tp")             # meme R evite -6 : reprend l'ancien etat, desarmee
    assert en4.armee("bougies") is False


def test_couche_coupee_a_la_main_reste_coupee(tmp_path, monkeypatch):
    en = _isole(tmp_path)
    monkeypatch.setenv("ENTONNOIR_BOUGIES", "0")
    assert en.armee("bougies") is False                    # sans aucun jugement, ENTONNOIR_<COUCHE>=0 suffit
    monkeypatch.setenv("ENTONNOIR_LIQUIDITE_PLANCHER", "0")
    assert en.armee("liquidite_plancher") is True          # une couche de securite ne se coupe pas


# ------------------------------------------------------------------ installateur
def _ancien_entonnoir():
    actuel = open(os.path.join(RACINE, "entonnoir.py"), encoding="utf-8").read()
    assert actuel.count(INST.NOUVEAU) == 1 and INST.ANCIEN not in actuel
    return actuel.replace(INST.NOUVEAU, INST.ANCIEN), actuel


def test_bloc_de_l_installateur_egal_au_depot():
    ancien, actuel = _ancien_entonnoir()
    juger = ancien[ancien.index("def juger("):ancien.index("def bilan(")]
    # empreinte de la fonction juger des trois versions de entonnoir.py du depot (6e7bdeb, 5ef53f3, 493d869)
    assert hashlib.sha256(juger.encode("utf-8")).hexdigest().startswith("3253c8af7be5")
    assert INST.corriger(ancien) == (actuel, "pose")
    assert INST.corriger(actuel) == (actuel, "deja")
    for touche in (ancien.replace("def juger(", "def autre("), ancien.replace(INST.ANCIEN, ""), ancien + INST.ANCIEN):
        texte, etat = INST.corriger(touche)
        assert texte == touche and etat not in ("pose", "deja")
    # hors du bloc du juge, rien ne change : seuils, armee, bilan, veto, enregistrer, PROTEGEES
    a, b = actuel.index(INST.NOUVEAU), ancien.index(INST.ANCIEN)
    assert actuel[:a] == ancien[:b] and actuel[a + len(INST.NOUVEAU):] == ancien[b + len(INST.ANCIEN):]


def _faux_systeme(dossier, bot):
    """Faux « sudo » et faux « systemctl » : le service est « actif » si le fichier temoin existe. Avec
    FAUX_BOT_CASSE=1, le bot ne demarre pas tant que entonnoir.py contient le nouveau juge."""
    faux = dossier / "fauxbin"
    faux.mkdir()
    temoin, journal = dossier / "bot_actif", dossier / "journal"
    (faux / "sudo").write_text("#!/bin/sh\n[ \"$1\" = \"-n\" ] && shift\n[ \"$FAUX_SUDO_REFUSE\" = \"1\" ] && exit 1\nexec \"$@\"\n", encoding="utf-8")
    (faux / "systemctl").write_text(
        "#!/bin/sh\ncase \"$1\" in\n"
        "  is-active) [ -f '" + str(temoin) + "' ]; exit $? ;;\n"
        "  stop) echo stop >> '" + str(journal) + "'; rm -f '" + str(temoin) + "'; exit 0 ;;\n"
        "  start|restart) echo start >> '" + str(journal) + "'\n"
        "     if [ \"$FAUX_BOT_CASSE\" = \"1\" ] && grep -q '\"juge\": 2' '" + str(bot / "entonnoir.py") + "'; then exit 0; fi\n"
        "     touch '" + str(temoin) + "'; exit 0 ;;\nesac\nexit 0\n", encoding="utf-8")
    for nom in ("sudo", "systemctl"):
        os.chmod(str(faux / nom), 0o755)
    temoin.write_text("1", encoding="utf-8")
    return str(faux) + os.pathsep + os.environ.get("PATH", "")


def _lancer(bot, chemin, *args, **env):
    e = dict(os.environ, CIBLE=str(bot), PATH=chemin, ATTENTE_S="0")
    e.pop("SANS_REDEMARRAGE", None)
    e.update(env)
    return subprocess.run([sys.executable, os.path.join(RACINE, "installer_juge_devise.py")] + list(args), env=e,
                          capture_output=True, text=True, timeout=300)


def _copie(tmp_path):
    ancien, actuel = _ancien_entonnoir()
    bot = tmp_path / "bot"
    bot.mkdir()
    (bot / "entonnoir.py").write_text(ancien, encoding="utf-8")
    (bot / "paper_trading.py").write_text("# bot\n", encoding="utf-8")
    vieux = "".join(json.dumps({"cle": f"bougies|X|s|{i}", "couche": "bougies", "resultat": "tp", "r": 2.0, "armee": False}) + "\n"
                    for i in range(40))
    (bot / "entonnoir_eval.jsonl").write_text(vieux, encoding="utf-8")
    (bot / "entonnoir_log.jsonl").write_text(json.dumps({"ts": 1, "couche": "bougies", "sym": "X", "strategie": "s", "prix": 1.0,
                                                         "sl_pct": 1.5, "armee": False}) + "\n", encoding="utf-8")
    return bot, ancien, actuel, vieux


def _cotes(bot):
    d = bot / "sauvegardes" / "juge_devise"
    return sorted(p.name for p in d.iterdir() if p.name.startswith("entonnoir_eval")) if d.exists() else []


def test_installateur_normal_puis_relance_puis_annuler(tmp_path):
    bot, ancien, actuel, vieux = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    r = _lancer(bot, chemin)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "JUGE_DEVISE_POSE" in r.stdout and "de nouveau ARMEES" in r.stdout and "moins de trades" in r.stdout
    assert "desarmees sur les anciens jugements (faux) : bougies" in r.stdout
    assert (bot / "entonnoir.py").read_text(encoding="utf-8") == actuel
    assert (bot / "sauvegardes" / "juge_devise" / "entonnoir.py").read_text(encoding="utf-8") == ancien
    assert not (bot / "entonnoir_eval.jsonl").exists()
    cotes = _cotes(bot)
    assert len(cotes) == 1 and (bot / "sauvegardes" / "juge_devise" / cotes[0]).read_text(encoding="utf-8") == vieux
    assert (tmp_path / "journal").read_text().split() == ["stop", "start"] and (tmp_path / "bot_actif").exists()
    assert (bot / "paper_trading.py").read_text(encoding="utf-8") == "# bot\n"
    assert (bot / "entonnoir_log.jsonl").exists()
    assert sorted(p.name for p in bot.iterdir()) == ["entonnoir.py", "entonnoir_log.jsonl", "paper_trading.py", "sauvegardes"]

    r = _lancer(bot, chemin)                                         # relance : rien a faire
    assert r.returncode == 0 and "deja en place" in r.stdout
    assert (tmp_path / "journal").read_text().split() == ["stop", "start"]

    nouveaux = json.dumps({"cle": "k", "couche": "bougies", "resultat": "sl", "r": -1.0, "juge": 2, "ref": 1.62}) + "\n"
    (bot / "entonnoir_eval.jsonl").write_text(nouveaux, encoding="utf-8")
    r = _lancer(bot, chemin, "annuler")
    assert r.returncode == 0 and "JUGE_DEVISE_ANNULE" in r.stdout
    assert (bot / "entonnoir.py").read_text(encoding="utf-8") == ancien
    assert (bot / "entonnoir_eval.jsonl").read_text(encoding="utf-8") == vieux
    gardes = [n for n in _cotes(bot) if n.startswith("entonnoir_eval_juge2")]
    assert len(gardes) == 1 and (bot / "sauvegardes" / "juge_devise" / gardes[0]).read_text(encoding="utf-8") == nouveaux
    assert (tmp_path / "bot_actif").exists()

    r = _lancer(bot, chemin)                                         # et on peut reposer apres une annulation
    assert r.returncode == 0 and "JUGE_DEVISE_POSE" in r.stdout
    assert (bot / "entonnoir.py").read_text(encoding="utf-8") == actuel and not (bot / "entonnoir_eval.jsonl").exists()


def test_installateur_bloc_introuvable_arret_sans_changement(tmp_path):
    bot, ancien, actuel, vieux = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    autre = ancien.replace("ref = float(rec[\"prix\"]) or float(apres[0][\"ouverture\"])", "ref = float(rec[\"prix\"])")
    (bot / "entonnoir.py").write_text(autre, encoding="utf-8")
    r = _lancer(bot, chemin)
    assert r.returncode == 1 and "ARRET" in r.stdout and "Rien n'a ete change" in r.stdout
    assert hashlib.sha256(autre.encode("utf-8")).hexdigest() in r.stdout
    assert (bot / "entonnoir.py").read_text(encoding="utf-8") == autre
    assert (bot / "entonnoir_eval.jsonl").read_text(encoding="utf-8") == vieux
    assert not (bot / "sauvegardes").exists() and not (tmp_path / "journal").exists()
    os.remove(str(bot / "entonnoir.py"))
    r = _lancer(bot, chemin)
    assert r.returncode == 1 and "introuvable" in r.stdout


def test_installateur_redemarrage_qui_echoue_retour_arriere(tmp_path):
    bot, ancien, actuel, vieux = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    r = _lancer(bot, chemin, FAUX_BOT_CASSE="1")
    assert r.returncode == 1 and "RETOUR ARRIERE" in r.stdout and "et il tourne" in r.stdout
    assert "JUGE_DEVISE_POSE" not in r.stdout
    assert (bot / "entonnoir.py").read_text(encoding="utf-8") == ancien          # le code
    assert (bot / "entonnoir_eval.jsonl").read_text(encoding="utf-8") == vieux   # ET le fichier de jugements
    assert _cotes(bot) == [] and (tmp_path / "bot_actif").exists()
    assert not (bot / "entonnoir.py.essai_juge.py").exists()


def test_installateur_sudo_refuse_ou_sans_redemarrage(tmp_path):
    bot, ancien, actuel, vieux = _copie(tmp_path)
    chemin = _faux_systeme(tmp_path, bot)
    r = _lancer(bot, chemin, FAUX_SUDO_REFUSE="1")                   # le bot tourne et sudo demande un mot de passe
    assert r.returncode == 1 and "ARRET" in r.stdout and "Rien n'a ete change" in r.stdout
    assert (bot / "entonnoir.py").read_text(encoding="utf-8") == ancien
    assert (bot / "entonnoir_eval.jsonl").read_text(encoding="utf-8") == vieux and not (bot / "sauvegardes").exists()
    assert not (bot / "entonnoir.py.essai_juge.py").exists()

    r = _lancer(bot, chemin, SANS_REDEMARRAGE="1")                   # bot en marche, pas de redemarrage
    assert r.returncode == 0 and "PAS mis de cote" in r.stdout
    assert (bot / "entonnoir.py").read_text(encoding="utf-8") == actuel
    assert (bot / "entonnoir_eval.jsonl").read_text(encoding="utf-8") == vieux and not (tmp_path / "journal").exists()
    r = _lancer(bot, chemin)                                         # relance normale : range les anciens jugements
    assert r.returncode == 0 and "JUGE_DEVISE_POSE" in r.stdout and "de nouveau ARMEES" in r.stdout
    assert not (bot / "entonnoir_eval.jsonl").exists() and len(_cotes(bot)) == 1
    assert (tmp_path / "journal").read_text().split() == ["stop", "start"]

    os.remove(str(tmp_path / "bot_actif"))                           # bot arrete : annuler sans rien redemarrer
    r = _lancer(bot, chemin, "annuler")
    assert r.returncode == 0 and (bot / "entonnoir.py").read_text(encoding="utf-8") == ancien
    assert (bot / "entonnoir_eval.jsonl").read_text(encoding="utf-8") == vieux and not (tmp_path / "bot_actif").exists()
