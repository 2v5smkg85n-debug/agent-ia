#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""installer_apprentissage_preuve.py — l'apprentissage garde sa memoire et ne donne plus de bonus sans preuve (10/12/2026).

Deux defauts, lus dans apprentissage_trader.py :
  1. l'apprentissage n'analysait que les trades du portefeuille courant. A chaque nouveau depart a 1000 EUR (17/10,
     puis 10/12) les trades partent dans trades_archive.json : des le 5e nouveau trade, learning_trader.json etait
     refait sur 5 trades et tout ce qui avait ete appris etait oublie ;
  2. il distribuait des bonus de score sur de tout petits echantillons (heure « favorable » des 5 trades, crypto
     « gagnante » des 8 trades, serie de 3 gains, strategie « en progres »). Mesure du 10/12 sur huit ans : les
     creneaux horaires sont du bruit, et aucune strategie courte n'a d'avantage avant frais.

Ce que fait ce script, et rien d'autre :
  - controle que apprentissage_trader.py contient une fois chacun des blocs attendus ; sinon il s'arrete, affiche
    l'empreinte du fichier trouve et ne change rien ;
  - prepare le fichier corrige a part, verifie qu'il se compile et qu'il repond juste sur un essai ;
  - arrete paper_trading.service et chat_naturel.service (ceux qui tournent) ;
  - garde l'ancien code et l'ancien learning_trader.json dans sauvegardes/apprentissage_preuve/ ;
  - pose le code, refait l'apprentissage sur archive + courant, redemarre et verifie ; si le bot ne repart pas, il
    remet l'ancien code et l'ancien learning_trader.json.

Les regles posees :
  - memoire : l'apprentissage lit trades_archive.json + les trades courants (sans doublon, toujours a partir du
    13/10/2026 11:00, date de reparation des bougies). APPRENTISSAGE_ARCHIVE=0 dans .env pour revenir en arriere ;
  - preuve : l'apprentissage peut toujours BAISSER un score ou BLOQUER un signal, comme avant. Il ne peut MONTER un
    score que pour une strategie prouvee gagnante sur ses vrais trades : au moins 30 trades et borne basse de
    l'intervalle a 95 % du gain moyen au-dessus de zero. APPRENTISSAGE_PREUVE=0 dans .env pour revenir en arriere.
Aucun blocage, aucun filtre, aucun seuil, aucune securite n'est retire.

Lancer (depuis ~/agent-ia)     : python3 installer_apprentissage_preuve.py
Voir l'etat                    : python3 installer_apprentissage_preuve.py etat
Revenir en arriere             : python3 installer_apprentissage_preuve.py annuler
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(RACINE, "apprentissage_trader.py")
LEARNING = os.path.join(RACINE, "learning_trader.json")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "apprentissage_preuve")
SERVICES = ("paper_trading.service", "chat_naturel.service")
BOT = SERVICES[0]

BLOCS = [
    # 1. les outils : archive, preuve, recalcul, rapport
    ('''

def charger_learning():
    """Charge le fichier d'apprentissage. Cree s'il n'existe pas."""
''', '''

# ---------------------------------------------------------------- memoire et preuve (10/12/2026)
# Memoire : l'apprentissage n'analysait que les trades du portefeuille courant. A chaque nouveau depart a 1000 EUR les
# trades partent dans trades_archive.json : des le 5e nouveau trade, tout etait refait sur 5 trades et oublie.
# Il lit maintenant archive + courant, sans doublon. APPRENTISSAGE_ARCHIVE=0 dans .env pour revenir en arriere.
# Preuve : les bonus de score etaient donnes sur 5 a 8 trades (heure favorable, crypto gagnante, serie de gains).
# Sur huit ans, ces ecarts sont du bruit. L'apprentissage peut toujours baisser un score ou bloquer ; il ne peut le
# monter que pour une strategie prouvee gagnante sur ses vrais trades. APPRENTISSAGE_PREUVE=0 pour revenir en arriere.
FICHIER_ARCHIVE = os.path.join(DOSSIER, "trades_archive.json")
PREUVE_N_MIN = 30
PREUVE_Z = 1.96


def _reglage_actif(nom):
    v = None
    try:
        from config_env import lire
        v = lire(nom, None)
    except Exception:
        v = None
    if v in (None, ""):
        v = os.environ.get(nom, "1")
    return str(v).strip().lower() not in ("0", "non", "off", "false")


def avec_archive(trades_fermes):
    """Trades de l'archive (nouveaux departs) + trades courants, sans doublon, du plus ancien au plus recent."""
    courants = [t for t in (trades_fermes or []) if isinstance(t, dict)]
    if not _reglage_actif("APPRENTISSAGE_ARCHIVE"):
        return courants
    try:
        with open(FICHIER_ARCHIVE) as f:
            archive = json.load(f).get("trades") or []
    except Exception:
        archive = []
    vus, out = set(), []
    for t in list(archive) + courants:
        if not isinstance(t, dict) or t.get("strategie") == "nouveau_depart":
            continue
        try:
            cle = (t.get("date_fermeture"), t.get("symbole"), round(float(t.get("gain_eur", 0) or 0), 4))
        except Exception:
            continue
        if cle in vus:
            continue
        vus.add(cle)
        out.append(t)
    out.sort(key=lambda t: str(t.get("date_fermeture", "")))
    return out


def preuves_strategies(learning=None):
    """{strategie: {n, net, moyenne, bas, haut, prouvee}} sur les trades analyses. prouvee : n >= PREUVE_N_MIN et bas > 0."""
    learning = learning if learning is not None else charger_learning()
    gains = defaultdict(list)
    for t in learning.get("trades_analyses", []) or []:
        try:
            gains[str(t.get("strategie", ""))].append(float(t.get("gain_eur", 0) or 0))
        except Exception:
            continue
    out = {}
    for strat, g in gains.items():
        n = len(g)
        m = sum(g) / n
        ecart = (sum((x - m) ** 2 for x in g) / (n - 1)) ** 0.5 if n > 1 else 0.0
        marge = PREUVE_Z * ecart / (n ** 0.5) if n > 1 else float("inf")
        out[strat] = {"n": n, "net": round(sum(g), 2), "moyenne": round(m, 4), "bas": m - marge, "haut": m + marge,
                      "prouvee": bool(n >= PREUVE_N_MIN and m - marge > 0)}
    return out


def strategies_prouvees(learning=None):
    """Strategies qui ont droit aux bonus de score. None = regle coupee (APPRENTISSAGE_PREUVE=0) : tout le monde y a droit."""
    if not _reglage_actif("APPRENTISSAGE_PREUVE"):
        return None
    return {k for k, v in preuves_strategies(learning).items() if v["prouvee"]}


def recalculer_avec_archive():
    """Refait l'apprentissage sur archive + courant, sans compter les trades de l'archive comme des trades « nouveaux »."""
    try:
        with open(FICHIER_PORTFOLIO) as f:
            courants = json.load(f).get("trades_fermes", []) or []
    except Exception:
        courants = []
    valides = _trades_valides(avec_archive(courants))
    if not valides:
        return None
    learning = charger_learning()
    learning["_dernier_n_compte"] = len(valides)
    sauver_learning(learning)
    return analyser_trades(courants)


def rapport_preuve():
    """Texte : ce que l'apprentissage sait, sur combien de trades, et qui a droit aux bonus."""
    learning = charger_learning()
    recs = get_recommandations()
    l = ["=== APPRENTISSAGE : MEMOIRE ET PREUVE ==="]
    l.append("  Trades analyses : %d (archive + courant, depuis le %s)" % (len(learning.get("trades_analyses", []) or []), DATE_DEBUT_APPRENTISSAGE[:10]))
    if not _reglage_actif("APPRENTISSAGE_ARCHIVE"):
        l.append("  APPRENTISSAGE_ARCHIVE=0 : l'archive n'est pas lue.")
    if not _reglage_actif("APPRENTISSAGE_PREUVE"):
        l.append("  APPRENTISSAGE_PREUVE=0 : la regle de preuve est coupee, les bonus sont donnes comme avant.")
    for strat, p in sorted(preuves_strategies(learning).items(), key=lambda kv: -kv[1]["n"]):
        if p["n"] > 1:
            mesure = "%4d trades  net %+8.2f EUR  moyenne %+.3f [%+.3f ; %+.3f]" % (p["n"], p["net"], p["moyenne"], p["bas"], p["haut"])
        else:
            mesure = "%4d trade   net %+8.2f EUR" % (p["n"], p["net"])
        l.append("  %-20s %s  %s" % ((strat or "?")[:20], mesure, "bonus permis" if p["prouvee"] else "pas de preuve"))
    l.append("  Strategies bloquees par l'apprentissage : " + (", ".join(sorted(recs["strategies_a_eviter"])) or "aucune"))
    l.append("  Cryptos bloquees : " + (", ".join(sorted(recs["cryptos_a_eviter"])) or "aucune"))
    l.append("  Heures bloquees (UTC) : " + (", ".join(str(h) for h in sorted(recs["heures_a_eviter"])) or "aucune"))
    return "\\n".join(l)


def charger_learning():
    """Charge le fichier d'apprentissage. Cree s'il n'existe pas."""
'''),
    # 2. la memoire : archive + courant
    ('''    MERGE avec l'apprentissage existant: preserve les anciennes stats meme apres un reset."""
    trades_fermes = _trades_valides(trades_fermes)
''', '''    MERGE avec l'apprentissage existant: preserve les anciennes stats meme apres un reset."""
    trades_fermes = _trades_valides(avec_archive(trades_fermes))    # 10/12/2026 : l'archive compte aussi
'''),
    # 3. la preuve : le score d'avant est note
    ('''    for signal in signaux:
        sym = signal.get("symbole", "")
        strat = signal.get("strategie", "")

        # Booster le score pendant les heures et jours favorables
''', '''    _prouvees = strategies_prouvees(learning)    # 10/12/2026 : None = regle coupee
    _bonus_retenus = 0
    for signal in signaux:
        sym = signal.get("symbole", "")
        strat = signal.get("strategie", "")
        _score_avant, _mc_avant, _score_absent = signal.get("score", 0), signal.get("meta_confiance"), "score" not in signal

        # Booster le score pendant les heures et jours favorables
'''),
    # 4. la preuve : pas de bonus sans preuve (les malus et les blocages restent)
    ('''        if sl_opt:
            signal["sl_optimal"] = sl_opt

        signaux_filtres.append(signal)
''', '''        if sl_opt:
            signal["sl_optimal"] = sl_opt

        # 10/12/2026 : sans preuve sur les vrais trades de la strategie, l'apprentissage ne monte pas le score.
        # Les baisses restent entieres : un bonus sans preuve ne compense pas une penalite.
        if _prouvees is not None and strat not in _prouvees:
            _baisse = min(0, _boost_val) + (-4 if _evo.get("tendance", 0) == -1 else 0) + (-2 if _streak_actuel <= -3 else 0)
            _mc_base = 0.5 if _mc_avant is None else _mc_avant
            _mc_plafond = _mc_base - 0.2 if _confiance < 35 else _mc_base
            _retenu = False
            if signal.get("score", 0) > _score_avant + _baisse:
                if _score_absent and _baisse == 0:
                    signal.pop("score", None)
                else:
                    signal["score"] = _score_avant + _baisse
                _retenu = True
            if signal.get("meta_confiance", 0.5) > _mc_plafond:
                if _mc_avant is None and _mc_plafond == _mc_base:
                    signal.pop("meta_confiance", None)
                else:
                    signal["meta_confiance"] = _mc_plafond
                _retenu = True
            _bonus_retenus += 1 if _retenu else 0

        signaux_filtres.append(signal)
'''),
    # 5. la preuve : une ligne de journal
    ('''    if signaux_bloques > 0:
        print(f"  [LEARNING] {signaux_bloques} signaux bloques par apprentissage")
''', '''    if _bonus_retenus > 0:
        print(f"  [PREUVE] {_bonus_retenus} bonus d'apprentissage retenus (strategie sans preuve sur {PREUVE_N_MIN} trades)")
    if signaux_bloques > 0:
        print(f"  [LEARNING] {signaux_bloques} signaux bloques par apprentissage")
'''),
]

ESSAI = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
def tr(i, strat, gain, jour):
    return {"symbole": "S%dUSDT" % (i % 4), "strategie": strat, "gain_eur": gain, "date_ouverture": "2026-%s 10:%02d" % (jour, i % 60),
            "date_fermeture": "2026-%s 12:%02d" % (jour, i % 60), "raison": "x"}
arch = [tr(i, "gagnante", 1.0 + (i % 3) * 0.1, "10-20") for i in range(40)] + [tr(i, "vieille", 1.0, "10-01") for i in range(5)]
arch.append({"symbole": "ZUSDT", "strategie": "nouveau_depart", "gain_eur": 0.0, "date_ouverture": "2026-11-01 10:00", "date_fermeture": "2026-11-01 10:00"})
cour = [tr(i, "petite", 0.5, "12-01") for i in range(5)]
json.dump({"trades": arch + cour[:2]}, open("trades_archive.json", "w"))
json.dump({"trades_fermes": cour}, open("paper_trading.json", "w"))
import apprentissage_trader as ap
assert len(ap.avec_archive(cour)) == 40 + 5 + 5, len(ap.avec_archive(cour))
r = ap.recalculer_avec_archive()
assert r["total_trades"] == 45 and r["stats_strategies"]["gagnante"]["n"] == 40 and "vieille" not in r["stats_strategies"], r["total_trades"]
assert ap.strategies_prouvees() == {"gagnante"}, ap.strategies_prouvees()
l = ap.charger_learning()
l["stats_horaires"] = {str(h): {"n": 9, "win_rate": 90.0, "pnl_total": 5.0} for h in range(24)}
l["stats_par_crypto"] = {"S0USDT": {"n": 9, "win_rate": 90.0, "pnl_total": 5.0}}
l["stats_strategies"] = {}
ap.sauver_learning(l)
s = ap.filtrer_signaux_avec_apprentissage([{"symbole": "S0USDT", "strategie": "petite", "score": 5}, {"symbole": "S0USDT", "strategie": "gagnante", "score": 5}])
assert s[0]["score"] == 5 and "meta_confiance" not in s[0], s[0]
assert s[1]["score"] > 5 and s[1]["meta_confiance"] > 0.5, s[1]
l["streak"] = {"actuel": -3, "meilleur": 0, "pire": -3}
l["confiance_globale"] = 20.0
ap.sauver_learning(l)
s = ap.filtrer_signaux_avec_apprentissage([{"symbole": "S0USDT", "strategie": "petite", "score": 5}, {"symbole": "S0USDT", "strategie": "petite"}])
assert s[0]["score"] == 3 and abs(s[0]["meta_confiance"] - 0.3) < 1e-9, s[0]
assert s[1]["score"] == -2, s[1]
l["streak"] = {"actuel": 0, "meilleur": 0, "pire": 0}
l["confiance_globale"] = 50.0
ap.sauver_learning(l)
s = ap.filtrer_signaux_avec_apprentissage([{"symbole": "S0USDT", "strategie": "petite"}])
assert "score" not in s[0] and "meta_confiance" not in s[0], s[0]
os.environ["APPRENTISSAGE_PREUVE"] = "0"
s = ap.filtrer_signaux_avec_apprentissage([{"symbole": "S0USDT", "strategie": "petite", "score": 5}])
assert s[0]["score"] > 5, s[0]
os.environ["APPRENTISSAGE_ARCHIVE"] = "0"
assert len(ap.avec_archive(cour)) == 5
assert "MEMOIRE ET PREUVE" in ap.rapport_preuve()
print("ESSAI_OK")
'''


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def corriger(texte):
    """(nouveau_texte, etat). etat : 'pose', 'deja', ou un message d'arret (le texte rendu est alors inchange)."""
    if all(texte.count(nouveau) == 1 for _, nouveau in BLOCS) and "def avec_archive(" in texte:
        return texte, "deja"
    if "def avec_archive(" in texte or "def strategies_prouvees(" in texte:
        return texte, "une autre version de la reparation est deja dans le fichier"
    out = texte
    for i, (ancien, nouveau) in enumerate(BLOCS, 1):
        n = out.count(ancien)
        if n != 1:
            return texte, "le bloc attendu n° %d est present %d fois au lieu d'une" % (i, n)
        out = out.replace(ancien, nouveau)
    return out, "pose"


def _lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def _ecrire(chemin, texte):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def _essai(module_corrige):
    """None si le module corrige se compile et repond juste dans un dossier a part, sinon le message d'erreur."""
    try:
        compile(module_corrige, "apprentissage_trader.py", "exec")
    except Exception as e:
        return "le fichier corrige ne se compile pas : " + str(e)[:160]
    d = tempfile.mkdtemp(prefix="essai_apprentissage_")
    try:
        _ecrire(os.path.join(d, "apprentissage_trader.py"), module_corrige)
        env = {k: v for k, v in os.environ.items() if k not in ("APPRENTISSAGE_PREUVE", "APPRENTISSAGE_ARCHIVE", "PYTHONPATH")}
        r = subprocess.run([sys.executable, "-B", "-c", ESSAI], cwd=d, capture_output=True, text=True, timeout=120, env=env)
        if r.returncode == 0 and "ESSAI_OK" in (r.stdout or ""):
            return None
        return "l'essai a echoue : " + ((r.stderr or r.stdout or "").strip().splitlines() or ["sans message"])[-1][:200]
    except Exception as e:
        return "l'essai n'a pas pu tourner : " + str(e)[:200]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _actif(service):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", service], timeout=20).returncode == 0
    except Exception:
        return False


def _sudo(*cmd, delai=120):
    """True si la commande, lancee par sudo sans mot de passe (ou directement si on est deja root), a reussi."""
    try:
        prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
        return subprocess.run(prefixe + list(cmd), timeout=delai, capture_output=True).returncode == 0
    except Exception:
        return False


def _arreter():
    """(etat, services arretes). etat : 'arrete', 'inactif', 'saute' (SANS_REDEMARRAGE=1) ou 'refus' (sudo)."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return "saute", []
    actifs = [s for s in SERVICES if _actif(s)]
    if not actifs:
        return "inactif", []
    if not _sudo("true", delai=20):
        return "refus", []
    arretes = []
    for s in actifs:
        if not _sudo("systemctl", "stop", s):
            for a in arretes:
                _sudo("systemctl", "start", a)
            return "refus", []
        arretes.append(s)
    return "arrete", arretes


def _demarrer(services):
    for s in services:
        _sudo("systemctl", "start", s)
    if services:
        time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    return [s for s in services if not _actif(s)]


def _python(code, delai=300):
    """(code de retour, sortie) d'un petit programme lance dans le dossier du bot, sans ecrire de .pyc."""
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _resume_learning():
    """(texte, {strategies, cryptos, heures bloquees}) de learning_trader.json tel qu'il est."""
    code = ("import json, apprentissage_trader as ap; l = ap.charger_learning(); r = ap.get_recommandations(); "
            "print('RESUME' + json.dumps({'n': len(l.get('trades_analyses', []) or []), 's': sorted(r['strategies_a_eviter']), "
            "'c': sorted(r['cryptos_a_eviter']), 'h': sorted(r['heures_a_eviter'])}))")
    rc, sortie = _python(code)
    for ligne in sortie.splitlines():
        if ligne.startswith("RESUME"):
            d = json.loads(ligne[6:])
            return "%d trades analyses ; bloquees : %d strategie(s), %d crypto(s), %d heure(s)" % (d["n"], len(d["s"]), len(d["c"]), len(d["h"])), d
    return "illisible", None


def _garder(chemin):
    """Copie `chemin` dans le dossier de sauvegarde ; une copie deja presente est gardee sous un nom date."""
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    cible = os.path.join(DOSSIER_SAUVEGARDE, os.path.basename(chemin))
    if os.path.isfile(cible):
        shutil.copy2(cible, cible + time.strftime(".%Y%m%d_%H%M%S"))
    shutil.copy2(chemin, cible)
    return cible


def etat():
    rc, sortie = _python("import apprentissage_trader as ap; print(ap.rapport_preuve())")
    if rc != 0 or "MEMOIRE ET PREUVE" not in sortie:
        print("La reparation de l'apprentissage n'est pas en place dans apprentissage_trader.py.")
        return 1
    print(sortie.strip())
    return 0


def annuler():
    code_garde = os.path.join(DOSSIER_SAUVEGARDE, "apprentissage_trader.py")
    if not os.path.isfile(code_garde):
        print("Rien a annuler : aucune sauvegarde dans " + DOSSIER_SAUVEGARDE + ".")
        return 0
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    shutil.copy2(code_garde, MODULE)
    print("apprentissage_trader.py remis comme avant.")
    learning_garde = os.path.join(DOSSIER_SAUVEGARDE, "learning_trader.json")
    if os.path.isfile(learning_garde) and not (bot == "saute" and _actif(BOT)):
        if os.path.isfile(LEARNING):
            shutil.copy2(LEARNING, os.path.join(DOSSIER_SAUVEGARDE, "learning_trader_remplace" + time.strftime("_%Y%m%d_%H%M%S") + ".json"))
        shutil.copy2(learning_garde, LEARNING)
        print("learning_trader.json remis comme avant (celui d'aujourd'hui est range dans la sauvegarde, pas efface).")
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    if bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que l'annulation joue : sudo systemctl restart " + " ".join(SERVICES))
    print("APPRENTISSAGE_PREUVE_ANNULE : l'ancien code est de retour.")
    return 0


def installer():
    if not os.path.isfile(MODULE):
        print("ARRET : " + MODULE + " introuvable. Rien n'a ete change.")
        return 1
    ancien = _lire(MODULE)
    nouveau, etat_code = corriger(ancien)
    if etat_code == "deja":
        print("La reparation de l'apprentissage est deja en place : rien a faire.")
        print("APPRENTISSAGE_PREUVE_POSE : deja en place.")
        return 0
    if etat_code != "pose":
        print("ARRET : apprentissage_trader.py : %s. Ce n'est pas une version connue." % etat_code)
        print("Empreinte sha256 du fichier trouve : " + empreinte(ancien))
        print("Rien n'a ete change.")
        return 1
    erreur = _essai(nouveau)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    print("Code corrige pret : il se compile et il repond juste sur l'essai (dans un dossier a part).")

    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    recalcul = not (bot == "saute" and _actif(BOT))

    avant_txt, avant = _resume_learning()
    _garder(MODULE)
    learning_avant = os.path.isfile(LEARNING)
    if learning_avant:
        _garder(LEARNING)
    print("Sauvegarde dans sauvegardes/apprentissage_preuve/ : apprentissage_trader.py" + (", learning_trader.json" if learning_avant else ""))
    print("Apprentissage avant : " + avant_txt)
    essai = MODULE + ".essai_apprentissage.py"
    _ecrire(essai, nouveau)
    shutil.copymode(MODULE, essai)
    os.replace(essai, MODULE)

    def retour_arriere(motif):
        for s in arretes:
            _sudo("systemctl", "stop", s)
        shutil.copy2(os.path.join(DOSSIER_SAUVEGARDE, "apprentissage_trader.py"), MODULE)
        if learning_avant:
            shutil.copy2(os.path.join(DOSSIER_SAUVEGARDE, "learning_trader.json"), LEARNING)
        en_panne = _demarrer(arretes)
        print("RETOUR ARRIERE : " + motif + ". L'ancien code et l'ancien learning_trader.json ont ete remis"
              + (" et le bot tourne." if not en_panne else ". ATTENTION : ne tourne pas : " + ", ".join(en_panne) + " (sudo systemctl status " + BOT + ")."))
        return 1

    rc, sortie = _python("import apprentissage_trader as ap; ap.get_recommandations(); ap.filtrer_signaux_avec_apprentissage([]); print('IMPORT_OK')")
    if rc != 0 or "IMPORT_OK" not in sortie:
        return retour_arriere("le code corrige ne se charge pas dans le dossier du bot (" + (sortie.strip().splitlines() or ["sans message"])[-1][:160] + ")")
    if recalcul:
        rc, sortie = _python("import apprentissage_trader as ap; r = ap.recalculer_avec_archive(); print('RECALCUL_OK', 0 if r is None else r.get('total_trades', 0))")
        if rc != 0 or "RECALCUL_OK" not in sortie:
            return retour_arriere("le recalcul de l'apprentissage a echoue (" + (sortie.strip().splitlines() or ["sans message"])[-1][:160] + ")")
        apres_txt, apres = _resume_learning()
        print("Apprentissage apres : " + apres_txt)
        if avant and apres:
            for cle, nom in (("s", "Strategies"), ("c", "Cryptos"), ("h", "Heures")):
                plus = [str(x) for x in apres[cle] if x not in avant[cle]]
                moins = [str(x) for x in avant[cle] if x not in apres[cle]]
                if plus or moins:
                    print("  %s bloquees : en plus [%s] ; en moins [%s]" % (nom, ", ".join(plus) or "aucune", ", ".join(moins) or "aucune"))
    else:
        print("SANS_REDEMARRAGE=1 et le bot tourne : le recalcul sur l'archive est saute ; il se fera au 5e trade ferme.")

    en_panne = _demarrer(arretes)
    if BOT in en_panne:
        return retour_arriere("le bot ne repartait pas")
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
    if arretes:
        print("Services redemarres et en marche : " + ", ".join(s for s in arretes if s not in en_panne))
    elif bot == "inactif":
        print("Aucun service ne tournait : rien a redemarrer, la reparation jouera au prochain demarrage du bot.")
    elif bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que la reparation joue : sudo systemctl restart " + " ".join(SERVICES))
    rc, sortie = _python("import apprentissage_trader as ap; print(ap.rapport_preuve())")
    if rc == 0:
        print(sortie.strip())
    print("APPRENTISSAGE_PREUVE_POSE : l'apprentissage lit aussi l'archive, et ne monte plus un score sans preuve.")
    print("Pour revenir en arriere : python3 installer_apprentissage_preuve.py annuler")
    return 0


if __name__ == "__main__":
    commande = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit({"annuler": annuler, "etat": etat}.get(commande, installer)())
