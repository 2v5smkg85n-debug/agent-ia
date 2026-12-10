#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
nouveau_depart_cerveau.py — les notes du cerveau repartent de zero, son seuil de confiance aussi.

POURQUOI (10/12/2026, demande de l'utilisateur : « corrige le probleme pour que le bot puisse ouvrir des trades »)
  Le cerveau (strategie ia_autonome) n'achete que si la confiance de l'analyste atteint un seuil. Ce seuil est regle
  tout seul par les notes de ses anciennes propositions (cerveau.seuil_adaptatif) : il part de 60 et monte d'un cran
  chaque fois qu'une tranche de confiance atteint son objectif moins de 45 % du temps (8 cas au moins).
  Mesure sur le VPS le 10/12 a 18:15 UTC : tranche 60-69 = 21/100, tranche 70-79 = 45/160 -> seuil 80. Or l'analyste ne
  propose presque jamais 80 ou plus (4 propositions sur un millier) : le cerveau etait ferme pour de bon. Et ces notes
  sont CUMULEES depuis octobre, sans oubli, alors que les modeles qui repondent ont change le 10/12 (Gemini refuse
  l'adresse du serveur ; ce sont Groq et OpenRouter qui repondent depuis la reparation du routeur).

CE QUE FAIT CE SCRIPT (un seul fichier touche : journal_decisions.json)
  - arrete le bot papier et le chat le temps de l'ecriture (ils ecrivent tous les deux dans ce fichier), puis les relance ;
  - garde une copie du fichier dans sauvegardes/nouveau_depart_cerveau/ ;
  - range les notes actuelles dans « calibration_archives » (rien n'est efface) et repart d'une calibration vide :
    le seuil revient a sa base (60) et se regle ensuite tout seul, comme avant, sur les nouvelles propositions ;
  - ne change AUCUN code et AUCUNE securite : checklist de l'analyste, avocat du diable, porte, garde de baisse,
    protection du capital, registre (1 position a la fois pour ia_autonome en probation) restent en place.

CE QUE CA NE GARANTIT PAS
  Aucun achat n'est garanti, et rien ne dit que les nouveaux modeles jugeront mieux que les anciens : entre 60 et 79
  de confiance, les anciennes propositions touchaient leur objectif une fois sur quatre (66 sur 260), alors qu'il en
  faut environ 40 % pour ne pas perdre. Si les nouvelles propositions perdent aussi, le seuil remontera de lui-meme.

Usage :
  python3 nouveau_depart_cerveau.py            pose le nouveau depart (ne fait rien s'il est deja pose)
  python3 nouveau_depart_cerveau.py etat       montre les notes et le seuil, ne change rien
  python3 nouveau_depart_cerveau.py annuler    remet les anciennes notes (les nouvelles s'y ajoutent, rien n'est perdu)
Options : SANS_REDEMARRAGE=1 (ne touche pas aux services), CIBLE=<dossier du bot>, ATTENTE_S=<secondes apres relance>.
"""
import json
import os
import shutil
import subprocess
import sys
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(RACINE, "journal_decisions.json")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "nouveau_depart_cerveau")
SERVICES = ("paper_trading.service", "chat_naturel.service")
MARQUE = "nouveau_depart_calibration"
TRANCHES = ["<60", "60-69", "70-79", "80-89", "90+"]
RAISON = ("notes cumulees depuis octobre sans oubli, seuil monte a 80 que l'analyste n'atteint presque jamais ; "
          "les modeles qui repondent ont change le 10/12/2026 ; demande de l'utilisateur")


# ------------------------------------------------------------------ outils
def _lire():
    with open(FICHIER, encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d, dict) or not isinstance(d.get("decisions"), list) or not isinstance(d.get("calibration", {}), dict):
        raise ValueError("forme inattendue (il faut un objet avec « decisions » et « calibration »)")
    return d


def _ecrire(d):
    tmp = FICHIER + ".tmp_nouveau_depart"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    with open(tmp, encoding="utf-8") as f:
        json.load(f)                                   # relu avant de remplacer le vrai fichier
    shutil.copymode(FICHIER, tmp)
    os.replace(tmp, FICHIER)


def _garder():
    """Copie du fichier dans le dossier de sauvegarde ; une copie deja presente est gardee sous un nom date."""
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    cible = os.path.join(DOSSIER_SAUVEGARDE, os.path.basename(FICHIER))
    if os.path.isfile(cible):
        shutil.copy2(cible, cible + time.strftime(".%Y%m%d_%H%M%S"))
    shutil.copy2(FICHIER, cible)
    return cible


def _n(st):
    return int((st or {}).get("tp", 0) or 0) + int((st or {}).get("sl", 0) or 0)


def resume(cal):
    """Les notes en une ligne : par tranche de confiance, objectifs atteints sur cas tranches."""
    parts = []
    for b in TRANCHES:
        st = (cal or {}).get(b) or {}
        if _n(st):
            parts.append("%s : %d/%d (%.0f %%)" % (b, st.get("tp", 0), _n(st), st.get("tp", 0) * 100.0 / _n(st)))
    return " ; ".join(parts) if parts else "aucun cas tranche"


def seuil(d):
    """Le seuil que le cerveau appliquerait avec ces notes (calcule par cerveau.py lui-meme), ou None."""
    try:
        if RACINE not in sys.path:
            sys.path.insert(0, RACINE)
        import cerveau
        return int(cerveau.seuil_adaptatif(d))
    except Exception:
        return None


def par_modele(d):
    """{modele: [objectifs, stops]} des propositions tranchees encore au journal (il ne garde que les 2 000 dernieres decisions)."""
    out = {}
    for x in d.get("decisions", []):
        if x.get("resultat") not in ("tp", "sl") or not x.get("modele"):
            continue
        if not (x.get("action") == "ACHAT" or x.get("proposition")):
            continue
        c = out.setdefault(str(x["modele"])[:60], [0, 0])
        c[0 if x["resultat"] == "tp" else 1] += 1
    return out


def _additionner(a, b):
    out = {}
    for cal in (a or {}, b or {}):
        for k, st in cal.items():
            c = out.setdefault(k, {"tp": 0, "sl": 0, "neutre": 0})
            for champ in ("tp", "sl", "neutre"):
                c[champ] += int((st or {}).get(champ, 0) or 0)
    return out


# ------------------------------------------------------------------ services
def _actif(service):
    try:
        r = subprocess.run(["systemctl", "is-active", service], capture_output=True, text=True, timeout=15)
        return r.stdout.strip() == "active"
    except Exception:
        return False


def _sudo(*args, delai=90):
    try:
        return subprocess.run(["sudo", "-n"] + list(args), capture_output=True, text=True, timeout=delai).returncode == 0
    except Exception:
        return False


def _arreter():
    """(ok, services arretes). ok est faux si un service tourne et qu'on ne peut pas l'arreter : on ne touche alors a rien."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return True, []
    actifs = [s for s in SERVICES if _actif(s)]
    if not actifs:
        return True, []
    if not _sudo("true", delai=20):
        return False, []
    for s in actifs:
        _sudo("systemctl", "stop", s)
    encore = [s for s in actifs if _actif(s)]
    if encore:
        _demarrer(actifs)
        return False, []
    return True, actifs


def _demarrer(services):
    """Liste des services qui ne sont PAS repartis."""
    if not services:
        return []
    for s in services:
        _sudo("systemctl", "start", s)
    time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    return [s for s in services if not _actif(s)]


def _avec_services_arretes(travail):
    """Lance `travail()` bot et chat arretes, puis les relance quoi qu'il arrive. Rend (code, resultat de travail)."""
    ok, arretes = _arreter()
    if not ok:
        print("ARRET : le bot tourne et je ne peux pas l'arreter le temps de l'ecriture (sudo refuse). Rien n'a ete change.")
        return 1, None
    if arretes:
        print("Services arretes le temps de l'ecriture : " + ", ".join(arretes))
    res, erreur = None, None
    try:
        res = travail()
    except Exception as e:
        erreur = e
    finally:
        en_panne = _demarrer(arretes)
    if arretes and not en_panne:
        print("Services relances et en marche : " + ", ".join(arretes))
    if en_panne:
        print("ATTENTION : pas reparti : " + ", ".join(en_panne) + " -> sudo systemctl start " + " ".join(en_panne))
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        print("Services non touches (SANS_REDEMARRAGE=1).")
    if erreur is not None:
        print("ARRET : %s. Le fichier d'origine est intact ou sa copie est dans sauvegardes/nouveau_depart_cerveau/." % str(erreur)[:200])
        return 1, None
    return (1 if en_panne else 0), res


# ------------------------------------------------------------------ actions
def _charger_ou_dire():
    if not os.path.isfile(FICHIER):
        print("ARRET : journal_decisions.json introuvable dans %s. Rien n'a ete change." % RACINE)
        return None
    try:
        return _lire()
    except Exception as e:
        print("ARRET : journal_decisions.json illisible (%s). Rien n'a ete change." % str(e)[:160])
        return None


def etat():
    d = _charger_ou_dire()
    if d is None:
        return 1
    s = seuil(d)
    print("Notes du cerveau (objectifs atteints / cas tranches, par tranche de confiance) : " + resume(d.get("calibration")))
    print("Seuil de confiance applique : " + (str(s) if s is not None else "non calculable ici"))
    m = d.get(MARQUE)
    if m:
        arch = (d.get("calibration_archives") or [{}])[-1]
        print("Nouveau depart pose le %s (seuil d'avant : %s). Notes archivees : %s" % (m.get("date"), m.get("seuil_avant"), resume(arch.get("calibration"))))
    else:
        print("Nouveau depart : pas pose.")
    return 0 if m else 1


def installer():
    d = _charger_ou_dire()
    if d is None:
        return 1
    if d.get(MARQUE):
        print("Le nouveau depart est deja pose (le %s) : rien a faire." % d[MARQUE].get("date"))
        print("Notes depuis : " + resume(d.get("calibration")) + " | seuil " + str(seuil(d)))
        print("NOUVEAU_DEPART_CERVEAU_POSE : deja en place.")
        return 0
    avant = seuil(d)
    print("Notes actuelles (objectifs atteints / cas tranches) : " + resume(d.get("calibration")))
    print("Seuil de confiance actuel : " + (str(avant) if avant is not None else "non calculable ici"))
    pm = par_modele(d)
    if pm:
        print("Propositions tranchees encore au journal, par modele : " + " ; ".join(
            "%s %d objectif(s) / %d stop(s)" % (k, v[0], v[1]) for k, v in sorted(pm.items(), key=lambda kv: -(kv[1][0] + kv[1][1]))[:6]))

    def travail():
        frais = _lire()                                 # relu une fois le bot arrete : c'est lui qui a le dernier mot
        if frais.get(MARQUE):
            return frais
        _garder()
        frais.setdefault("calibration_archives", []).append({
            "date": time.strftime("%Y-%m-%d %H:%M"), "raison": RAISON, "calibration": frais.get("calibration") or {}, "seuil": seuil(frais)})
        frais[MARQUE] = {"date": time.strftime("%Y-%m-%d %H:%M"), "raison": RAISON, "seuil_avant": seuil(frais)}
        frais["calibration"] = {}
        s = seuil(frais)
        if s is not None:
            frais["seuil"] = s
        _ecrire(frais)
        return _lire()

    code, apres = _avec_services_arretes(travail)
    if apres is None:
        return 1
    print("Sauvegarde dans sauvegardes/nouveau_depart_cerveau/ : journal_decisions.json")
    s = seuil(apres)
    print("Nouveau depart pose : les anciennes notes sont archivees dans le fichier (rien n'est efface). Seuil : %s -> %s" % (avant, s))
    print("La suite est automatique : chaque proposition est notee 8 h plus tard ; une tranche qui atteint son objectif moins de 45 % du temps (8 cas) remonte le seuil.")
    print("Rien d'autre n'a change : checklist, avocat du diable, porte, garde de baisse, protection du capital et registre restent en place. Aucun achat n'est garanti.")
    print("NOUVEAU_DEPART_CERVEAU_POSE : le seuil de confiance du cerveau repart de sa base.")
    print("Pour revenir en arriere : python3 nouveau_depart_cerveau.py annuler")
    return code


def annuler():
    d = _charger_ou_dire()
    if d is None:
        return 1
    if not d.get(MARQUE) or not d.get("calibration_archives"):
        print("Le nouveau depart n'est pas pose : rien a annuler.")
        return 1

    def travail():
        frais = _lire()
        if not frais.get(MARQUE) or not frais.get("calibration_archives"):
            return frais
        _garder()
        arch = frais["calibration_archives"].pop()
        if not frais["calibration_archives"]:
            del frais["calibration_archives"]
        frais["calibration"] = _additionner(arch.get("calibration"), frais.get("calibration"))
        del frais[MARQUE]
        s = seuil(frais)
        if s is not None:
            frais["seuil"] = s
        _ecrire(frais)
        return _lire()

    code, apres = _avec_services_arretes(travail)
    if apres is None:
        return 1
    print("Anciennes notes remises, les nouvelles s'y ajoutent : " + resume(apres.get("calibration")) + " | seuil " + str(seuil(apres)))
    print("NOUVEAU_DEPART_CERVEAU_ANNULE : le cerveau a retrouve ses notes d'avant.")
    return code


def main(argv):
    mode = argv[1] if len(argv) > 1 else ""
    if mode == "etat":
        return etat()
    if mode == "annuler":
        return annuler()
    if mode:
        print("Usage : python3 nouveau_depart_cerveau.py [etat|annuler]")
        return 2
    return installer()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
