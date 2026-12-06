#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""installer_juge_devise.py — corrige le juge des refus du bot (entonnoir.juger) : meme devise pour le prix de depart (6/12/2026).

Le defaut : 8 h apres chaque refus, le bot regarde si le signal refuse aurait gagne ou perdu. Il partait du prix qu'il
avait note (en euros) et le comparait a des bougies le plus souvent en dollars. L'ecart de change (environ 8 %)
depassait l'objectif : presque tous les refus etaient juges « aurait gagne », et des couches ont ete desarmees a tort.

Ce que fait ce script, et rien d'autre :
  1. controle que entonnoir.py contient UNE fois l'ancien bloc du juge, dans la fonction juger ; sinon il s'arrete,
     affiche l'empreinte du fichier trouve et ne change rien ;
  2. garde l'ancienne version dans sauvegardes/juge_devise/ ;
  3. remplace ce seul bloc : le prix de depart est la cloture de la bougie qui contient l'instant du refus, le jugement
     porte sur les bougies suivantes, et chaque jugement ecrit porte « juge: 2 » et sa reference ;
  4. verifie que le fichier se compile et que le nouveau juge repond juste sur un cas d'essai (dans un dossier a part) ;
  5. arrete paper_trading.service, pose le fichier, met de cote l'ancien fichier de jugements (entonnoir_eval.jsonl,
     qui est faux) dans sauvegardes/juge_devise/, redemarre le service et verifie qu'il tourne ;
  6. si le service ne repart pas : remet l'ancien code ET l'ancien fichier de jugements, redemarre, et le dit.
Aucun seuil n'est change. Aucun autre fichier du bot n'est touche. Le journal des refus (entonnoir_log.jsonl) reste en place.

A savoir : sans leurs anciens jugements, les couches desarmees redeviennent ARMEES au redemarrage (etat par defaut de
l'entonnoir tant qu'une couche a moins de 30 jugements). Le bot peut donc ouvrir moins de trades pendant la nouvelle mesure.

Lancer (depuis ~/agent-ia) : python3 installer_juge_devise.py
Revenir en arriere        : python3 installer_juge_devise.py annuler
Sans redemarrage          : SANS_REDEMARRAGE=1 python3 installer_juge_devise.py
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
FICHIER = os.path.join(RACINE, "entonnoir.py")
JUGEMENTS = os.path.join(RACINE, "entonnoir_eval.jsonl")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "juge_devise")
SAUVEGARDE = os.path.join(DOSSIER_SAUVEGARDE, "entonnoir.py")
FICHE = os.path.join(DOSSIER_SAUVEGARDE, "fiche.json")
SERVICE = "paper_trading.service"

ANCIEN = '''        res, var_fin = "expire", None
        if age_h <= 72:
            try:
                bs = ind.historique_ohlcv(rec["sym"], "1h", min(72, int(age_h) + 4))
                t0 = float(rec["ts"])
                apres = [b for b in (bs or []) if float(b.get("temps", 0)) >= t0 - 3600]
                if not apres:
                    continue
                ref = float(rec["prix"]) or float(apres[0]["ouverture"])
                sl = float(rec["sl_pct"]); tp = float(rec.get("tp_pct") or sl * TP_RATIO)
                res = "neutre"
                for b in apres[:HEURES + 1]:
                    t_sl = float(b["bas"]) <= ref * (1 - sl / 100)
                    t_tp = float(b["haut"]) >= ref * (1 + tp / 100)
                    if t_sl and t_tp: res = "sl"; break
                    if t_sl: res = "sl"; break
                    if t_tp: res = "tp"; break
                var_fin = round((float(apres[min(len(apres) - 1, HEURES)]["cloture"]) - ref) / ref * 100, 2)
            except Exception:
                continue
        r = (TP_RATIO if res == "tp" else -1.0 if res == "sl" else
             (round(max(-1.0, min(TP_RATIO, var_fin / float(rec["sl_pct"]))), 2) if var_fin is not None else 0.0))
        e = {"cle": cle, "couche": rec.get("couche"), "sym": rec.get("sym"), "strategie": rec.get("strategie"),
             "date": rec.get("date"), "armee": rec.get("armee", True), "sl_pct": rec.get("sl_pct"), "tp_pct": rec.get("tp_pct"),
             "resultat": res, "var_fin": var_fin, "r": r}
'''

NOUVEAU = '''        res, var_fin, ref = "expire", None, None
        if age_h <= 72:
            try:
                # Juge n° 2 (6/12/2026) : le prix de depart est pris dans la serie de bougies elle-meme, donc dans la
                # meme devise que les bougies qui servent a juger. Avant, il venait du prix note par le bot (en euros)
                # alors que les bougies sont le plus souvent en dollars : l'ecart de change depassait l'objectif et
                # presque tout etait juge « tp ». Le temps des bougies est en secondes ou en millisecondes selon la source.
                bs = []
                for b in (ind.historique_ohlcv(rec["sym"], "1h", min(72, int(age_h) + 4)) or []):
                    t = float(b.get("temps", 0))
                    bs.append((t / 1000.0 if t > 1e11 else t, b))
                bs.sort(key=lambda x: x[0])
                t0 = float(rec["ts"])
                depart = [x for x in bs if x[0] <= t0 < x[0] + 3600]
                if not depart:
                    continue                     # bougie de l'instant du refus introuvable : on ne juge pas maintenant
                t_ref = depart[-1][0]
                ref = float(depart[-1][1]["cloture"])
                if ref <= 0:
                    continue
                apres = [x[1] for x in bs if t_ref < x[0] <= t_ref + HEURES * 3600]
                sl = float(rec["sl_pct"]); tp = float(rec.get("tp_pct") or sl * TP_RATIO)
                res = "neutre"
                for b in apres:
                    t_sl = float(b["bas"]) <= ref * (1 - sl / 100)
                    t_tp = float(b["haut"]) >= ref * (1 + tp / 100)
                    if t_sl and t_tp: res = "sl"; break
                    if t_sl: res = "sl"; break
                    if t_tp: res = "tp"; break
                if res == "neutre" and not (apres and bs[-1][0] >= t_ref + HEURES * 3600):
                    continue                     # les HEURES bougies suivantes ne sont pas encore toutes la
                var_fin = round((float(apres[-1]["cloture"]) - ref) / ref * 100, 2)
            except Exception:
                continue
        r = (TP_RATIO if res == "tp" else -1.0 if res == "sl" else
             (round(max(-1.0, min(TP_RATIO, var_fin / float(rec["sl_pct"]))), 2) if var_fin is not None else 0.0))
        e = {"cle": cle, "couche": rec.get("couche"), "sym": rec.get("sym"), "strategie": rec.get("strategie"),
             "date": rec.get("date"), "armee": rec.get("armee", True), "sl_pct": rec.get("sl_pct"), "tp_pct": rec.get("tp_pct"),
             "resultat": res, "var_fin": var_fin, "r": r, "juge": 2, "ref": ref}
'''


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def corriger(texte):
    """(nouveau_texte, etat). etat : 'pose', 'deja', ou un message d'arret (le texte rendu est alors inchange)."""
    if texte.count(NOUVEAU) == 1 and ANCIEN not in texte:
        return texte, "deja"
    n = texte.count(ANCIEN)
    if n != 1:
        return texte, f"l'ancien bloc du juge est present {n} fois au lieu d'une"
    debut = texte.rfind("\ndef ", 0, texte.index(ANCIEN))
    if not texte[debut:].startswith("\ndef juger("):
        return texte, "l'ancien bloc n'est pas dans la fonction juger"
    return texte.replace(ANCIEN, NOUVEAU), "pose"


def _compile(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            compile(f.read(), chemin, "exec")   # controle de syntaxe seul, aucun fichier ecrit
        return True
    except Exception as e:
        print(f"  compilation refusee : {str(e)[:200]}")
        return False


_FAUSSES_BOUGIES = """import time
def historique_ohlcv(sym, itv, n):
    h = int(time.time()) // 3600 * 3600
    return [{'temps': (h - i * 3600) * 1000, 'ouverture': 1.63, 'haut': 1.64 if i >= 8 else 1.56,
             'bas': 1.62 if i >= 8 else 1.54, 'cloture': 1.63 if i >= 8 else 1.55, 'volume': 1.0} for i in range(79, -1, -1)]
"""


def _essai_du_juge(chemin):
    """Dans un dossier a part : un refus note 1,50 (euros) avec des bougies a 1,63 (dollars, temps en millisecondes) qui
    baissent de 5 %. L'ancien juge disait « tp » ; le nouveau doit dire « sl », avec « juge: 2 ». None ou le message."""
    d = tempfile.mkdtemp(prefix="juge_devise_")
    try:
        shutil.copyfile(chemin, os.path.join(d, "entonnoir.py"))
        with open(os.path.join(d, "indicateurs.py"), "w", encoding="utf-8") as f:
            f.write(_FAUSSES_BOUGIES)
        with open(os.path.join(d, "entonnoir_log.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"ts": round(time.time() - 9.5 * 3600), "date": "essai", "couche": "essai", "sym": "ICPUSDT",
                                "strategie": "essai", "prix": 1.50, "sl_pct": 1.5, "tp_pct": 3.0, "armee": False}) + "\n")
        env = dict(os.environ, ENTONNOIR_HEURES="8", TP_RATIO="2.0", PYTHONDONTWRITEBYTECODE="1")
        code = "import entonnoir; entonnoir.juger(); print(open(entonnoir.LOG_EVAL).read().strip())"
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=d, env=env, capture_output=True, text=True, timeout=120)
        lignes = [x for x in (r.stdout or "").strip().splitlines() if x.startswith("{")]
        if r.returncode != 0 or not lignes:
            return "le nouveau juge ne repond pas sur le cas d'essai (" + ((r.stderr or r.stdout or "").strip()[-160:] or "aucune reponse") + ")"
        e = json.loads(lignes[-1])
        if e.get("resultat") != "sl" or e.get("juge") != 2 or abs(float(e.get("ref") or 0) - 1.63) > 0.001:
            return f"le nouveau juge se trompe sur le cas d'essai ({lignes[-1][:160]})"
        return None
    except Exception as e:
        return f"l'essai du nouveau juge a echoue ({str(e)[:160]})"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _actif():
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", SERVICE], timeout=20).returncode == 0
    except Exception:
        return False


def _sudo(*cmd, delai=120):
    """True si la commande, lancee par sudo sans mot de passe (ou directement si on est deja root), a reussi."""
    try:
        prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
        return subprocess.run(prefixe + list(cmd), timeout=delai, capture_output=True).returncode == 0
    except Exception:
        return False


def _attendre_actif():
    time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    return _actif()


def _desarmees():
    """Les couches desarmees selon l'entonnoir en place (lecture seule), ou None s'il ne repond pas."""
    code = "import entonnoir; print('DESARMEES=' + ','.join(entonnoir.desarmees()))"
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=180)
        for ligne in reversed((r.stdout or "").strip().splitlines()):
            if ligne.startswith("DESARMEES="):
                return [c for c in ligne[len("DESARMEES="):].split(",") if c]
    except Exception:
        pass
    return None


def _compter(chemin):
    """(lignes, lignes de l'ancien juge) d'un fichier de jugements."""
    total = anciens = 0
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            for ligne in f:
                if ligne.strip():
                    total += 1
                    if '"juge"' not in ligne:
                        anciens += 1
    except Exception:
        pass
    return total, anciens


def _lire_fiche():
    try:
        with open(FICHE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _ecrire_fiche(fiche):
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    with open(FICHE, "w", encoding="utf-8") as f:
        json.dump(fiche, f)


def _mettre_de_cote():
    """Range l'ancien fichier de jugements dans sauvegardes/juge_devise/. Rend son nouveau chemin, ou None s'il n'y avait rien."""
    if not os.path.isfile(JUGEMENTS):
        return None
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    cote = os.path.join(DOSSIER_SAUVEGARDE, "entonnoir_eval.jsonl" + time.strftime(".%Y%m%d_%H%M%S"))
    k = 1
    while os.path.exists(cote):
        k += 1
        cote = cote.split("#")[0] + f"#{k}"
    shutil.move(JUGEMENTS, cote)
    return cote


def _remettre_jugements(cote, suffixe):
    """Remet l'ancien fichier de jugements a sa place ; ce qui a ete ecrit depuis est range, jamais efface."""
    if os.path.isfile(JUGEMENTS):
        shutil.move(JUGEMENTS, os.path.join(DOSSIER_SAUVEGARDE, f"entonnoir_eval_{suffixe}.jsonl" + time.strftime(".%Y%m%d_%H%M%S")))
    if cote and os.path.isfile(cote):
        shutil.move(cote, JUGEMENTS)


def _arreter_le_bot():
    """'arrete' (il tournait, il est arrete), 'inactif' (il ne tournait pas), 'saute' (SANS_REDEMARRAGE=1) ou 'refus' (sudo)."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return "saute"
    if not _actif():
        return "inactif"
    if not _sudo("true", delai=20) or not _sudo("systemctl", "stop", SERVICE):
        return "refus"
    return "arrete"


def annuler():
    fiche = _lire_fiche()
    if not os.path.isfile(SAUVEGARDE):
        print(f"Rien a annuler : aucune sauvegarde dans {DOSSIER_SAUVEGARDE}.")
        return 0
    bot = _arreter_le_bot()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    shutil.copy2(SAUVEGARDE, FICHIER)
    cote = fiche.get("jugements_cote")
    if cote and os.path.isfile(cote):
        _remettre_jugements(cote, "juge2")
        print("entonnoir.py et l'ancien fichier de jugements remis comme avant (les jugements du nouveau juge sont ranges dans sauvegardes/juge_devise/).")
    else:
        print("entonnoir.py remis comme avant.")
    fiche["jugements_cote"] = None
    _ecrire_fiche(fiche)
    if bot == "arrete":
        _sudo("systemctl", "start", SERVICE)
        if not _attendre_actif():
            print(f"ATTENTION : {SERVICE} n'a pas redemarre. A lancer : sudo systemctl restart {SERVICE}")
            return 1
        print(f"{SERVICE} redemarre et en marche.")
    elif bot == "saute" and _actif():
        print(f"Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que l'annulation joue : sudo systemctl restart {SERVICE}")
    print("JUGE_DEVISE_ANNULE : l'ancien juge est de retour (avec son defaut de devise).")
    return 0


def installer():
    if not os.path.isfile(FICHIER):
        print(f"ARRET : {FICHIER} introuvable. Rien n'a ete change.")
        return 1
    with open(FICHIER, encoding="utf-8") as f:
        texte = f.read()
    nouveau, etat = corriger(texte)
    if etat not in ("pose", "deja"):
        print(f"ARRET : {etat}. Ce entonnoir.py n'est pas une version connue.")
        print(f"Empreinte sha256 du fichier trouve : {empreinte(texte)}")
        print("Rien n'a ete change.")
        return 1
    total, anciens = _compter(JUGEMENTS)
    if etat == "deja" and anciens == 0:
        print("Le juge corrige est deja en place et aucun ancien jugement ne reste : rien a faire.")
        print("JUGE_DEVISE_POSE : deja en place.")
        return 0

    essai = FICHIER + ".essai_juge.py"
    if etat == "pose":
        with open(essai, "w", encoding="utf-8") as f:
            f.write(nouveau)
        erreur = None if _compile(essai) else "la version corrigee ne se compile pas"
        erreur = erreur or _essai_du_juge(essai)
        if erreur:
            os.remove(essai)
            print(f"ARRET : {erreur}. Rien n'a ete change.")
            return 1
        print("Version corrigee prete : elle se compile et juge juste le cas d'essai (refus en euros, bougies en dollars).")
    avant = _desarmees()

    bot = _arreter_le_bot()
    if bot == "refus":
        if os.path.isfile(essai):
            os.remove(essai)
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        print("Sans redemarrage (a vos risques, voir la notice) : SANS_REDEMARRAGE=1 python3 installer_juge_devise.py")
        return 1

    fiche = _lire_fiche()
    if etat == "pose":
        os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
        if os.path.isfile(SAUVEGARDE):
            shutil.copy2(SAUVEGARDE, SAUVEGARDE + time.strftime(".%Y%m%d_%H%M%S"))
        shutil.copy2(FICHIER, SAUVEGARDE)
        shutil.copymode(FICHIER, essai)
        os.replace(essai, FICHIER)
        print("entonnoir.py : le bloc du juge est remplace (ancienne version gardee dans sauvegardes/juge_devise/).")
    cote = None
    if bot == "saute" and _actif():
        print("Redemarrage saute (SANS_REDEMARRAGE=1) et le bot tourne : il garde l'ancien juge en memoire.")
        print("L'ancien fichier de jugements n'est donc PAS mis de cote maintenant (le bot le reecrirait avec l'ancien juge).")
        print(f"A faire ensuite : relancer ce script sans SANS_REDEMARRAGE (il rangera les anciens jugements et redemarrera {SERVICE}).")
    else:
        cote = _mettre_de_cote()
        if cote:
            print(f"Anciens jugements mis de cote (pas effaces) : {total} lignes dans {os.path.relpath(cote, RACINE)}")
    fiche.update({"date": time.strftime("%Y-%m-%d %H:%M:%S"), "empreinte_avant": empreinte(texte)})
    if cote:
        fiche["jugements_cote"] = fiche.get("jugements_cote") or cote     # « annuler » remet le fichier d'origine
    _ecrire_fiche(fiche)

    if bot == "arrete":
        _sudo("systemctl", "start", SERVICE)
        if not _attendre_actif():
            _sudo("systemctl", "stop", SERVICE)
            if etat == "pose":
                shutil.copy2(SAUVEGARDE, FICHIER)
            if cote:
                _remettre_jugements(cote, "pendant_echec")
                if fiche.get("jugements_cote") == cote:
                    fiche["jugements_cote"] = None
                    _ecrire_fiche(fiche)
            _sudo("systemctl", "start", SERVICE)
            time.sleep(5)
            print("RETOUR ARRIERE : le bot ne repartait pas avec la correction ; l'ancien code et l'ancien fichier de jugements ont ete remis"
                  + (" et il tourne." if _actif() else f". ATTENTION : il ne tourne pas (sudo systemctl status {SERVICE})."))
            return 1
        print(f"{SERVICE} redemarre et en marche.")
    elif bot == "inactif":
        print(f"{SERVICE} ne tournait pas : rien a redemarrer, la correction jouera a son prochain demarrage.")

    print("JUGE_DEVISE_POSE : le juge des refus prend son prix de depart dans les bougies elles-memes (meme devise).")
    if cote or bot != "saute":
        if avant:
            print("Couches qui etaient desarmees sur les anciens jugements (faux) : " + ", ".join(avant) + ".")
        print("IMPORTANT : ces couches sont de nouveau ARMEES (elles bloquent a nouveau). Le bot peut donc ouvrir moins de trades,")
        print("le temps que le juge corrige les remesure : une couche ne peut etre desarmee qu'apres 30 jugements justes.")
        print("Les refus des 72 dernieres heures sont rejuges d'eux-memes, 15 par cycle du bot.")
    return 0


if __name__ == "__main__":
    sys.exit(annuler() if (len(sys.argv) > 1 and sys.argv[1] == "annuler") else installer())
