#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""installer_preuve_longue.py — la preuve sur huit ans compte enfin, et le portefeuille virtuel repart a 1000 EUR (10/12/2026).

Le constat (10/12) : sur les 508 trades du bot papier, environ +21 EUR avant frais et -109 EUR apres. Les frais
(0,2 % par aller-retour) mangent tout. Le rejeu sur huit ans (37 cryptos, 459 105 trades virtuels) dit la meme chose :
toutes les strategies courtes sont a zero avant frais et perdantes apres, 9 annees sur 9. Or ce rejeu n'etait lu par
personne : une strategie perdante sur huit ans pouvait retrouver le droit d'ouvrir (remise en service, ou 60 trades
virtuels recents au laboratoire), perdre ses trades de probation, etre retiree, puis revenir.

Ce que fait ce script, et rien d'autre :
  1. controle que registre_strategies.py et laboratoire.py contiennent chacun UNE fois le bloc attendu ; sinon il
     s'arrete, affiche l'empreinte du fichier trouve et ne change rien ;
  2. prepare les deux fichiers corriges a part, verifie qu'ils se compilent et que la regle repond juste sur un essai ;
  3. arrete paper_trading.service et chat_naturel.service (ceux qui tournent) ;
  4. garde dans sauvegardes/preuve_longue/ les deux anciens fichiers de code ET l'etat complet d'avant
     (paper_trading.json, trades_archive.json, protection_capital.json, learning_trader.json, registre_strategies.json) ;
  5. pose le code corrige et preuve_longue.json (les verdicts du rejeu) ;
  6. lance nouveau_depart.py --oui : 1000 EUR, 0 position, tous les trades ARCHIVES (pas effaces), protections remises
     a 1000. Le casier des strategies, celui des cryptos, l'apprentissage et les agents ne sont pas touches ;
  7. redemarre les services et verifie que le bot tourne ; sinon il remet l'ancien code ET l'ancien etat, et le dit.

La regle posee : une strategie mesuree perdante sur huit ans (au moins 300 trades virtuels, borne haute de l'intervalle
a 95 % sous zero) n'ouvre plus de position, meme si un droit lui a ete accorde. Elle reste observee et continue de
nourrir l'IA. Son droit n'est pas efface : il rejoue si un nouveau rejeu ne la donne plus perdante, ou si
PREUVE_LONGUE=0 est ecrit dans .env. ia_autonome et les autres vehicules ne sont jamais concernes. Aucun filtre, aucun
seuil, aucune securite n'est retire.

Lancer (depuis ~/agent-ia)          : python3 installer_preuve_longue.py
Sans remise a 1000 EUR              : SANS_DEPART=1 python3 installer_preuve_longue.py
Voir la regle et les droits         : python3 installer_preuve_longue.py etat
Revenir a l'ancien code             : python3 installer_preuve_longue.py annuler
Revenir au portefeuille d'avant     : python3 installer_preuve_longue.py annuler-depart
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
REGISTRE = os.path.join(RACINE, "registre_strategies.py")
LABO = os.path.join(RACINE, "laboratoire.py")
PREUVE = os.path.join(RACINE, "preuve_longue.json")
DEPART = os.path.join(RACINE, "nouveau_depart.py")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "preuve_longue")
FICHE = os.path.join(DOSSIER_SAUVEGARDE, "fiche.json")
SERVICES = ("paper_trading.service", "chat_naturel.service")
BOT = SERVICES[0]
ETAT = ("paper_trading.json", "trades_archive.json", "protection_capital.json", "learning_trader.json", "registre_strategies.json")

# Verdicts du rejeu sur huit ans, relance le 10/12/2026 : n trades virtuels, R net moyen, intervalle a 95 % par jour, R avant frais.
VERDICTS = {
    "source": "rejeu sur huit ans du bot : bougies Kraken 1 h en euros, 37 cryptos, du 2018-01-01 au 2026-10-01, 459 105 trades virtuels",
    "date": "2026-12-10",
    "frais_aller_retour_pct": 0.2,
    "regle": "n >= 300 et borne haute de l'intervalle a 95 % du R net < 0 : la strategie n'ouvre pas",
    "strategies": {
        "pattern_reversal": {"n": 64022, "r": -0.116, "bas": -0.142, "haut": -0.091, "brut": -0.002, "verdict": "PERDANTE"},
        "macd_cross": {"n": 54846, "r": -0.098, "bas": -0.129, "haut": -0.067, "brut": 0.017, "verdict": "PERDANTE"},
        "vwap_bounce": {"n": 53726, "r": -0.099, "bas": -0.129, "haut": -0.069, "brut": 0.017, "verdict": "PERDANTE"},
        "volume_spike": {"n": 49884, "r": -0.12, "bas": -0.148, "haut": -0.092, "brut": -0.003, "verdict": "PERDANTE"},
        "breakout": {"n": 44641, "r": -0.12, "bas": -0.152, "haut": -0.088, "brut": 0.005, "verdict": "PERDANTE"},
        "bollinger_bounce": {"n": 40170, "r": -0.152, "bas": -0.184, "haut": -0.119, "brut": -0.035, "verdict": "PERDANTE"},
        "sma_trend": {"n": 39960, "r": -0.102, "bas": -0.134, "haut": -0.071, "brut": 0.013, "verdict": "PERDANTE"},
        "rsi_oversold": {"n": 38254, "r": -0.158, "bas": -0.191, "haut": -0.124, "brut": -0.039, "verdict": "PERDANTE"},
        "momentum": {"n": 32384, "r": -0.11, "bas": -0.144, "haut": -0.076, "brut": 0.007, "verdict": "PERDANTE"},
        "divergence_rsi": {"n": 29534, "r": -0.106, "bas": -0.138, "haut": -0.075, "brut": 0.004, "verdict": "PERDANTE"},
        "donchian_breakout": {"n": 6526, "r": -0.003, "bas": -0.072, "haut": 0.066, "brut": 0.087, "verdict": "pas de preuve"},
        "tsmom": {"n": 2756, "r": -0.128, "bas": -0.223, "haut": -0.032, "brut": -0.027, "verdict": "PERDANTE"},
        "tendance_multi": {"n": 1805, "r": -0.009, "bas": -0.122, "haut": 0.104, "brut": 0.092, "verdict": "pas de preuve"},
        "technique": {"n": 597, "r": -0.18, "bas": -0.29, "haut": -0.069, "brut": -0.076, "verdict": "PERDANTE"},
    },
}

ANCIEN_REGISTRE = '''def droits_supplementaires():
    try:
        return set(_charger().get("droits", []))
    except Exception:
        return set()
'''

NOUVEAU_REGISTRE = '''# ---------------------------------------------------------------- preuve longue (10/12/2026)
# Le rejeu sur huit ans (bougies Kraken 1 h en euros, 37 cryptos, 2018 -> 2026, frais deduits) mesure chaque
# strategie sur des dizaines de milliers de trades virtuels. Jusqu'au 10/12 ce resultat n'etait lu par personne : une
# strategie perdante 9 annees sur 9 pouvait recevoir le droit d'ouvrir (remise en service, ou 60 trades virtuels recents
# au laboratoire), perdre ses 15 a 30 trades de probation, etre retiree, puis revenir. Bilan des 508 trades du bot au
# 06/12 : environ +21 EUR avant frais, -109 EUR apres : les frais (0,2 % par aller-retour) mangent tout.
# Regle : une strategie dont la borne HAUTE de l'intervalle a 95 % du R net est sous zero sur >= PREUVE_N_MIN trades
# virtuels n'ouvre pas, meme si un droit lui a ete accorde. Elle reste observee (laboratoire, professeurs) et nourrit
# l'IA. Le droit accorde n'est pas efface : il rejoue des qu'un nouveau rejeu ne la donne plus perdante (nouveau
# preuve_longue.json) ou si PREUVE_LONGUE=0 dans .env. Les vehicules (ia_autonome...) ne sont jamais concernes.
PREUVE_FICHIER = os.path.join(DOSSIER, "preuve_longue.json")
PREUVE_N_MIN = 300
_PREUVE = {"cle": None, "d": {}}


def _preuve_active():
    v = None
    try:
        from config_env import lire
        v = lire("PREUVE_LONGUE", None)
    except Exception:
        v = None
    if v in (None, ""):
        v = os.environ.get("PREUVE_LONGUE", "1")
    return str(v).strip().lower() not in ("0", "non", "off", "false")


def preuve_longue():
    """{strategie en minuscules: fiche} du rejeu sur huit ans. Vide si preuve_longue.json manque ou est illisible."""
    try:
        cle = os.path.getmtime(PREUVE_FICHIER)
    except OSError:
        return {}
    if _PREUVE["cle"] != cle:
        try:
            with open(PREUVE_FICHIER, encoding="utf-8") as f:
                brut = json.load(f).get("strategies") or {}
            _PREUVE["d"] = {str(k).lower(): v for k, v in brut.items() if isinstance(v, dict)}
        except Exception:
            _PREUVE["d"] = {}
        _PREUVE["cle"] = cle
    return _PREUVE["d"]


def perdantes_longues():
    """Strategies (en minuscules) mesurees perdantes sur des annees : >= PREUVE_N_MIN trades et borne haute < 0."""
    if not _preuve_active():
        return set()
    out = set()
    for k, v in preuve_longue().items():
        try:
            if int(v.get("n", 0)) >= PREUVE_N_MIN and float(v["haut"]) < 0 and not any(x in k for x in VEHICULES):
                out.add(k)
        except Exception:
            continue
    return out


def droits_accordes():
    """Droits d'ouverture inscrits au registre (par l'utilisateur ou le laboratoire), sans la preuve longue."""
    try:
        return set(_charger().get("droits", []))
    except Exception:
        return set()


def droits_supplementaires():
    """Droits accordes MOINS les strategies mesurees perdantes sur des annees (preuve longue)."""
    droits = droits_accordes()
    if not droits:
        return droits
    try:
        longues = perdantes_longues()
    except Exception:
        longues = set()
    return {x for x in droits if str(x).lower() not in longues}


def rapport_preuve():
    """Texte : les verdicts du rejeu sur huit ans et ce qu'ils changent aux droits d'ouverture."""
    p, longues, droits = preuve_longue(), perdantes_longues(), droits_accordes()
    l = ["=== PREUVE LONGUE (rejeu sur huit ans, frais deduits) ==="]
    if not p:
        return "\\n".join(l + ["  preuve_longue.json absent ou illisible : la regle ne joue pas."])
    if not _preuve_active():
        l.append("  PREUVE_LONGUE=0 : la regle est coupee, les droits accordes jouent tous.")
    for k, v in sorted(p.items(), key=lambda kv: -int(kv[1].get("n", 0))):
        try:
            mesure = "%6d trades  R net %+.3f [%+.3f ; %+.3f]" % (int(v["n"]), float(v["r"]), float(v["bas"]), float(v["haut"]))
        except Exception:
            mesure = "fiche illisible"
        l.append("  %-18s %s  %s" % (k[:18], mesure, "n'ouvre pas" if k in longues else "pas de preuve contre elle"))
    bloques = sorted(x for x in droits if str(x).lower() in longues)
    jouent = sorted(x for x in droits if str(x).lower() not in longues)
    l.append("  Droits accordes mais suspendus par la preuve : " + (", ".join(bloques) or "aucun"))
    l.append("  Droits accordes qui jouent : " + (", ".join(jouent) or "aucun"))
    l.append("  Ouvrent toujours : ia_autonome et le chat (vehicules, juges sur leurs vrais trades).")
    return "\\n".join(l)
'''

ANCIEN_LABO = '''    noms = {str(e.get("strategie")) for e in _juges()}
    out = []
    for k in sorted(noms):
        if k in forces or int((promos.get(k) or {}).get("n", 0)) >= PROMOS_MAX:
            continue
'''

NOUVEAU_LABO = '''    noms = {str(e.get("strategie")) for e in _juges()}
    try:
        longues = rs.perdantes_longues()    # 10/12/2026 : perdante sur huit ans, 60 trades virtuels recents ne suffisent pas
    except Exception:
        longues = set()
    out = []
    for k in sorted(noms):
        if k in forces or k.lower() in longues or int((promos.get(k) or {}).get("n", 0)) >= PROMOS_MAX:
            continue
'''

ESSAI = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
json.dump({"strategies": {}, "historique_statuts": [], "forces": {}, "droits": ["pattern_reversal", "donchian_breakout", "Volume_Spike"]},
          open("registre_strategies.json", "w"))
import registre_strategies as rs
assert rs.droits_accordes() == {"pattern_reversal", "donchian_breakout", "Volume_Spike"}, rs.droits_accordes()
assert rs.droits_supplementaires() == {"donchian_breakout"}, rs.droits_supplementaires()
assert rs.a_le_droit("ia_autonome") and rs.a_le_droit("donchian_breakout")
assert not rs.a_le_droit("pattern_reversal") and not rs.a_le_droit("volume_spike") and not rs.a_le_droit("macd_cross")
assert "ia_autonome" not in rs.perdantes_longues() and "tendance_multi" not in rs.perdantes_longues()
assert "suspendus par la preuve : Volume_Spike, pattern_reversal" in rs.rapport_preuve()
os.environ["PREUVE_LONGUE"] = "0"
assert rs.droits_supplementaires() == {"pattern_reversal", "donchian_breakout", "Volume_Spike"} and rs.a_le_droit("pattern_reversal")
del os.environ["PREUVE_LONGUE"]
os.remove("preuve_longue.json")
assert rs.droits_supplementaires() == {"pattern_reversal", "donchian_breakout", "Volume_Spike"}
print("ESSAI_OK")
'''


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def _corriger(texte, ancien, nouveau, fonction):
    """(nouveau_texte, etat). etat : 'pose', 'deja', ou un message d'arret (le texte rendu est alors inchange)."""
    if texte.count(nouveau) == 1 and texte.count(ancien) == 0:
        return texte, "deja"
    n = texte.count(ancien)
    if n != 1:
        return texte, "le bloc attendu est present %d fois au lieu d'une" % n
    if fonction:
        debut = texte.rfind("\ndef ", 0, texte.index(ancien))
        if not texte[debut:].startswith("\ndef " + fonction + "("):
            return texte, "le bloc attendu n'est pas dans la fonction " + fonction
    return texte.replace(ancien, nouveau), "pose"


def corriger_registre(texte):
    if "def perdantes_longues(" in texte and NOUVEAU_REGISTRE not in texte:
        return texte, "une autre version de la preuve longue est deja dans le fichier"
    return _corriger(texte, ANCIEN_REGISTRE, NOUVEAU_REGISTRE, None)


def corriger_labo(texte):
    return _corriger(texte, ANCIEN_LABO, NOUVEAU_LABO, "candidats")


def texte_preuve():
    return json.dumps(VERDICTS, indent=1, ensure_ascii=False) + "\n"


def _lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def _ecrire(chemin, texte):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def _compile(chemin):
    try:
        compile(_lire(chemin), chemin, "exec")   # controle de syntaxe seul, aucun fichier ecrit
        return True
    except Exception as e:
        print("  compilation refusee : " + str(e)[:200])
        return False


def _essai(registre_corrige):
    """None si la regle repond juste dans un dossier a part, sinon le message d'erreur."""
    d = tempfile.mkdtemp(prefix="essai_preuve_")
    try:
        _ecrire(os.path.join(d, "registre_strategies.py"), registre_corrige)
        _ecrire(os.path.join(d, "preuve_longue.json"), texte_preuve())
        env = {k: v for k, v in os.environ.items() if k not in ("PREUVE_LONGUE", "PYTHONPATH")}
        r = subprocess.run([sys.executable, "-B", "-c", ESSAI], cwd=d, capture_output=True, text=True, timeout=120, env=env)
        if r.returncode == 0 and "ESSAI_OK" in (r.stdout or ""):
            return None
        return "l'essai de la regle a echoue : " + ((r.stderr or r.stdout or "").strip().splitlines() or ["sans message"])[-1][:200]
    except Exception as e:
        return "l'essai de la regle n'a pas pu tourner : " + str(e)[:200]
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
    """(etat, services arretes). etat : 'arrete', 'inactif' (rien ne tournait), 'saute' (SANS_REDEMARRAGE=1) ou 'refus' (sudo)."""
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


def _lire_fiche():
    try:
        return json.loads(_lire(FICHE))
    except Exception:
        return {}


def _ecrire_fiche(fiche):
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    _ecrire(FICHE, json.dumps(fiche, indent=1))


def _garder_code():
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    for chemin in (REGISTRE, LABO):
        cible = os.path.join(DOSSIER_SAUVEGARDE, os.path.basename(chemin))
        if os.path.isfile(cible):
            shutil.copy2(cible, cible + time.strftime(".%Y%m%d_%H%M%S"))
        shutil.copy2(chemin, cible)


def _garder_etat(nom):
    """Copie les fichiers d'etat presents dans sauvegardes/preuve_longue/<nom>/. Rend (dossier, fichiers copies)."""
    d = os.path.join(DOSSIER_SAUVEGARDE, nom)
    k = 1
    while os.path.exists(d):
        k += 1
        d = os.path.join(DOSSIER_SAUVEGARDE, "%s_%d" % (nom, k))
    os.makedirs(d)
    copies = []
    for f in ETAT:
        if os.path.isfile(os.path.join(RACINE, f)):
            shutil.copy2(os.path.join(RACINE, f), os.path.join(d, f))
            copies.append(f)
    return d, copies


def _remettre_etat(dossier):
    """Remet les fichiers d'etat gardes dans `dossier`. Un fichier qui n'existait pas avant est retire (il reste dans la copie « apres »)."""
    n = 0
    for f in ETAT:
        source, cible = os.path.join(dossier, f), os.path.join(RACINE, f)
        if os.path.isfile(source):
            shutil.copy2(source, cible)
            n += 1
        elif os.path.isfile(cible) and f == "trades_archive.json":
            os.remove(cible)
    return n


def _resume_portefeuille():
    try:
        pf = json.loads(_lire(os.path.join(RACINE, "paper_trading.json")))
        net = sum(float(t.get("gain_eur", 0) or 0) for t in pf.get("trades_fermes", []) or [])
        return "liquidites %.2f EUR, %d position(s), %d trade(s) ferme(s), net %+.2f EUR" % (
            float(pf.get("liquidites", 0) or 0), len(pf.get("positions", []) or []), len(pf.get("trades_fermes", []) or []), net)
    except Exception:
        return "illisible"


def _python(code, delai=180):
    """(code de retour, sortie) d'un petit programme lance dans le dossier du bot, sans ecrire de .pyc."""
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def etat():
    rc, sortie = _python("import registre_strategies as rs; print(rs.rapport_preuve())")
    if rc != 0 or "PREUVE LONGUE" not in sortie:
        print("La regle de la preuve longue n'est pas en place dans registre_strategies.py.")
        return 1
    print(sortie.strip())
    print("Portefeuille : " + _resume_portefeuille())
    return 0


def annuler():
    if not all(os.path.isfile(os.path.join(DOSSIER_SAUVEGARDE, os.path.basename(c))) for c in (REGISTRE, LABO)):
        print("Rien a annuler : aucune sauvegarde du code dans " + DOSSIER_SAUVEGARDE + ".")
        return 0
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    for chemin in (REGISTRE, LABO):
        shutil.copy2(os.path.join(DOSSIER_SAUVEGARDE, os.path.basename(chemin)), chemin)
    print("registre_strategies.py et laboratoire.py remis comme avant (preuve_longue.json reste, l'ancien code ne le lit pas).")
    print("Le portefeuille n'est pas touche par « annuler ». Pour le remettre aussi : python3 installer_preuve_longue.py annuler-depart")
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    if bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que l'annulation joue : sudo systemctl restart " + " ".join(SERVICES))
    print("PREUVE_LONGUE_ANNULEE : l'ancien code est de retour.")
    return 0


def annuler_depart():
    fiche = _lire_fiche()
    avant = fiche.get("etat_avant")
    if not avant or not os.path.isdir(avant):
        print("Rien a remettre : aucun etat d'avant garde dans " + DOSSIER_SAUVEGARDE + ".")
        return 0
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    if bot == "saute" and _actif(BOT):
        print("ARRET : le bot tourne et SANS_REDEMARRAGE=1 : il reecrirait le portefeuille. Rien n'a ete change.")
        return 1
    apres, _ = _garder_etat("etat_remplace_" + time.strftime("%Y%m%d_%H%M%S"))
    n = _remettre_etat(avant)
    print("Etat d'avant remis (%d fichiers). Ce qui s'est passe depuis est garde dans %s (rien n'est efface)." % (n, os.path.relpath(apres, RACINE)))
    print("Portefeuille : " + _resume_portefeuille())
    fiche["etat_avant"] = None
    _ecrire_fiche(fiche)
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    print("DEPART_ANNULE : le portefeuille d'avant est de retour.")
    return 0


def installer():
    for chemin in (REGISTRE, LABO):
        if not os.path.isfile(chemin):
            print("ARRET : " + chemin + " introuvable. Rien n'a ete change.")
            return 1
    textes = {REGISTRE: _lire(REGISTRE), LABO: _lire(LABO)}
    nouveaux, etats = {}, {}
    for chemin, fonction in ((REGISTRE, corriger_registre), (LABO, corriger_labo)):
        nouveaux[chemin], etats[chemin] = fonction(textes[chemin])
        if etats[chemin] not in ("pose", "deja"):
            print("ARRET : %s : %s. Ce n'est pas une version connue." % (os.path.basename(chemin), etats[chemin]))
            print("Empreinte sha256 du fichier trouve : " + empreinte(textes[chemin]))
            print("Rien n'a ete change.")
            return 1
    depart = os.environ.get("SANS_DEPART") != "1"
    if depart and not os.path.isfile(DEPART):
        print("ARRET : nouveau_depart.py introuvable. Rien n'a ete change. (Sans remise a 1000 EUR : SANS_DEPART=1 python3 installer_preuve_longue.py)")
        return 1
    a_poser = [c for c in (REGISTRE, LABO) if etats[c] == "pose"]
    preuve_a_jour = os.path.isfile(PREUVE) and _lire(PREUVE) == texte_preuve()
    if not a_poser and preuve_a_jour and not depart:
        print("La regle de la preuve longue est deja en place : rien a faire.")
        print("PREUVE_LONGUE_POSEE : deja en place.")
        return 0

    essais = {}
    for chemin in a_poser:
        essais[chemin] = chemin + ".essai_preuve.py"
        _ecrire(essais[chemin], nouveaux[chemin])
    erreur = None
    for chemin in a_poser:
        if not _compile(essais[chemin]):
            erreur = os.path.basename(chemin) + " corrige ne se compile pas"
    erreur = erreur or _essai(nouveaux[REGISTRE])
    if erreur:
        for e in essais.values():
            os.remove(e)
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    print("Code corrige pret : il se compile et la regle repond juste sur l'essai (dans un dossier a part).")

    bot, arretes = _arreter()
    if bot == "refus":
        for e in essais.values():
            os.remove(e)
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    if bot == "saute" and _actif(BOT) and depart:
        depart = False
        print("SANS_REDEMARRAGE=1 et le bot tourne : la remise a 1000 EUR est sautee (le bot reecrirait le portefeuille).")

    avant, copies = _garder_etat("etat_avant_" + time.strftime("%Y%m%d_%H%M%S"))
    print("Etat d'avant garde dans %s : %s" % (os.path.relpath(avant, RACINE), ", ".join(copies) or "aucun fichier"))
    print("Portefeuille avant : " + _resume_portefeuille())
    if a_poser:
        _garder_code()
        for chemin in a_poser:
            shutil.copymode(chemin, essais[chemin])
            os.replace(essais[chemin], chemin)
        print("Code pose : " + ", ".join(os.path.basename(c) for c in a_poser) + " (anciennes versions dans sauvegardes/preuve_longue/).")
    preuve_avant = _lire(PREUVE) if os.path.isfile(PREUVE) else None
    if not preuve_a_jour:
        if preuve_avant is not None:
            shutil.copy2(PREUVE, os.path.join(avant, "preuve_longue.json"))
        _ecrire(PREUVE, texte_preuve())
        print("preuve_longue.json pose : %d strategies jugees sur huit ans." % len(VERDICTS["strategies"]))
    fiche = _lire_fiche()
    fiche.update({"date": time.strftime("%Y-%m-%d %H:%M:%S"), "empreintes_avant": {os.path.basename(c): empreinte(textes[c]) for c in textes}})
    _ecrire_fiche(fiche)

    def retour_arriere(motif):
        for s in arretes:
            _sudo("systemctl", "stop", s)
        for chemin in a_poser:
            shutil.copy2(os.path.join(DOSSIER_SAUVEGARDE, os.path.basename(chemin)), chemin)
        if not preuve_a_jour:
            if preuve_avant is None:
                os.remove(PREUVE)
            else:
                _ecrire(PREUVE, preuve_avant)
        _remettre_etat(avant)
        en_panne = _demarrer(arretes)
        print("RETOUR ARRIERE : " + motif + ". L'ancien code et l'etat d'avant ont ete remis"
              + (" et le bot tourne." if not en_panne else ". ATTENTION : ne tourne pas : " + ", ".join(en_panne) + " (sudo systemctl status " + BOT + ")."))
        return 1

    rc, sortie = _python("import registre_strategies as rs, laboratoire; rs.mettre_a_jour(); laboratoire.candidats(); print('IMPORT_OK')")
    if rc != 0 or "IMPORT_OK" not in sortie:
        return retour_arriere("le code corrige ne se charge pas dans le dossier du bot (" + (sortie.strip().splitlines() or ["sans message"])[-1][:160] + ")")

    fait = False
    if depart:
        try:
            r = subprocess.run([sys.executable, "-B", DEPART, "--oui"], cwd=RACINE, capture_output=True, text=True, timeout=300)
            rc, sortie = r.returncode, (r.stdout or "") + (r.stderr or "")
        except Exception as e:
            rc, sortie = 1, str(e)
        if rc != 0 or "NOUVEAU DEPART OK" not in sortie:
            return retour_arriere("le nouveau depart a echoue (" + (sortie.strip().splitlines() or ["sans message"])[-1][:160] + ")")
        for ligne in sortie.strip().splitlines():
            if ligne.startswith(("Portefeuille actuel", "NOUVEAU DEPART OK", "Registre recalcule")):
                print("  " + ligne.strip())
        fait = True
        fiche["etat_avant"] = avant
        _ecrire_fiche(fiche)

    en_panne = _demarrer(arretes)
    if BOT in en_panne:
        return retour_arriere("le bot ne repartait pas")
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
    if arretes:
        print("Services redemarres et en marche : " + ", ".join(s for s in arretes if s not in en_panne))
    elif bot == "inactif":
        print("Aucun service ne tournait : rien a redemarrer, la regle jouera au prochain demarrage du bot.")
    elif bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que la regle joue : sudo systemctl restart " + " ".join(SERVICES))

    rc, sortie = _python("import registre_strategies as rs; print(rs.rapport_preuve())")
    if rc == 0:
        print(sortie.strip())
    print("Portefeuille apres : " + _resume_portefeuille())
    print("PREUVE_LONGUE_POSEE : une strategie perdante sur huit ans n'ouvre plus ; elle reste observee et nourrit l'IA.")
    if fait:
        print("NOUVEAU_DEPART_FAIT : 1000 EUR, 0 position ; les anciens trades sont dans trades_archive.json, rien n'est efface.")
    print("Pour revenir en arriere : python3 installer_preuve_longue.py annuler   (code)   |   annuler-depart   (portefeuille)")
    return 0


if __name__ == "__main__":
    commande = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit({"annuler": annuler, "annuler-depart": annuler_depart, "etat": etat}.get(commande, installer)())
