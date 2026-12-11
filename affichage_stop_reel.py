#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
affichage_stop_reel.py — le tableau de bord, Telegram et le chat affichent le stop et l'objectif que le bot APPLIQUE (11/12/2026).

LE CONSTAT (11/12/2026, message de l'utilisateur : « mon TP etait deja touche, le trade est redescendu en negatif, et
ensuite remonte, aucun des deux n'a ete ferme »)
  A l'ouverture, le bot ecrit dans chaque position DEUX couples de valeurs :
    - tp_risque / sl_risque : l'objectif et le stop qu'il applique vraiment (calcules par le journal des erreurs) ;
    - tp_adaptatif / sl_adaptatif : d'anciennes valeurs generiques (2 % / 1 % le plus souvent), que le bot n'applique
      plus mais que le tableau de bord, la notification Telegram et le chat AFFICHENT.
  Pour la strategie hausse_hebdo (stop large, tenue 7 jours), l'ecart est enorme : affiche « TP +2 % / SL 1 % »,
  applique « stop 28,72 %, objectif 86,16 %, sortie au bout de 7 jours ». La position n'a donc pas ete fermee a +2 %
  ni a -1 % : c'est la regle de la strategie, pas une panne. Mais l'affichage etait faux.

CE QUE FAIT CE SCRIPT
  1. controle que paper_trading.py contient UNE fois le bloc attendu ; sinon il s'arrete et ne change rien ;
  2. arrete paper_trading.service et chat_naturel.service (ils ecrivent tous deux le portefeuille), garde
     paper_trading.py et paper_trading.json dans sauvegardes/affichage_stop_reel/ ;
  3. corrige l'ouverture : les valeurs affichees sont desormais celles appliquees (tp_risque / sl_risque) ;
  4. corrige les positions DEJA ouvertes dans paper_trading.json (valeurs affichees seulement) ;
  5. relance les services et verifie que le bot tourne ; sinon il remet tout comme avant.
  Aucune regle de sortie, aucun stop applique, aucun filtre ne change : seul l'affichage change.

Usage :
  python3 affichage_stop_reel.py            pose la correction (ne fait rien si elle est deja posee)
  python3 affichage_stop_reel.py etat       liste les positions ouvertes avec leur VRAI stop, objectif et date limite
  python3 affichage_stop_reel.py annuler    remet l'ancien affichage
Options : SANS_REDEMARRAGE=1 (ne touche pas aux services), CIBLE=<dossier du bot>, ATTENTE_S=<secondes apres relance>.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(RACINE, "paper_trading.py")
PORTEFEUILLE = os.path.join(RACINE, "paper_trading.json")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "affichage_stop_reel")
FICHE = os.path.join(DOSSIER_SAUVEGARDE, "fiche.json")
SERVICES = ("paper_trading.service", "chat_naturel.service")
BOT = SERVICES[0]

ANCIEN = r'''        "tp_adaptatif": _tp_etoile,
        "sl_adaptatif": _sl_etoile,
'''
NOUVEAU = r'''        # 11/12/2026 : l'objectif et le stop AFFICHES (tableau de bord, Telegram, chat) sont ceux que le bot applique
        # vraiment (tp_risque / sl_risque). Avant, une position a stop large s'affichait « TP 2 % / SL 1 % ».
        "tp_adaptatif": _tp_risque or _tp_etoile,
        "sl_adaptatif": _sl_risque or _sl_etoile,
'''


def poser(texte):
    """(nouveau texte, 'pose' | 'deja' | message d'arret)."""
    if NOUVEAU in texte:
        return texte, "deja"
    n = texte.count(ANCIEN)
    if n != 1:
        return texte, "le bloc attendu est present %d fois au lieu d'une" % n
    return texte.replace(ANCIEN, NOUVEAU), "pose"


def retirer(texte):
    n = texte.count(NOUVEAU)
    if n == 0:
        return texte, "absent"
    if n != 1:
        return texte, "le bloc pose est present %d fois au lieu d'une" % n
    return texte.replace(NOUVEAU, ANCIEN), "retire"


def corriger_positions(pf):
    """Aligne les valeurs AFFICHEES des positions ouvertes sur celles appliquees. Rend la liste de ce qui a change
    (symbole, date d'ouverture, anciennes valeurs) ; ne touche a rien d'autre."""
    changes = []
    for p in pf.get("positions") or []:
        avant = {}
        for affiche, applique in (("tp_adaptatif", "tp_risque"), ("sl_adaptatif", "sl_risque")):
            if p.get(applique) and p.get(affiche) != p.get(applique):
                avant[affiche] = p.get(affiche)
                p[affiche] = p[applique]
        if avant:
            changes.append(dict(avant, symbole=p.get("symbole"), date_ouverture=p.get("date_ouverture")))
    return changes


def remettre_positions(pf, changes):
    """Chemin inverse de corriger_positions, pour les positions encore ouvertes. Rend le nombre de positions remises."""
    remises = set()
    for c in changes or []:
        for i, p in enumerate(pf.get("positions") or []):
            if i not in remises and p.get("symbole") == c.get("symbole") and p.get("date_ouverture") == c.get("date_ouverture"):
                for k in ("tp_adaptatif", "sl_adaptatif"):
                    if k in c:
                        p[k] = c[k]
                remises.add(i)
    return len(remises)


def _lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def _ecrire(chemin, texte):
    tmp = chemin + ".tmp_affichage"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    if os.path.isfile(chemin):
        shutil.copymode(chemin, tmp)
    os.replace(tmp, chemin)


def _lire_pf():
    return json.loads(_lire(PORTEFEUILLE))


def _ecrire_pf(pf):
    _ecrire(PORTEFEUILLE, json.dumps(pf, ensure_ascii=False, indent=2))


def _actif(service):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", service], timeout=20, capture_output=True).returncode == 0
    except Exception:
        return False


def _sudo(*cmd, delai=120):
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


def _garder():
    d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S"))
    k = 1
    while os.path.exists(d):
        k += 1
        d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S") + "_%d" % k)
    os.makedirs(d)
    for c in (CODE, PORTEFEUILLE):
        if os.path.isfile(c):
            shutil.copy2(c, os.path.join(d, os.path.basename(c)))
    return d


def _lire_fiche():
    try:
        return json.loads(_lire(FICHE))
    except Exception:
        return {}


def ligne_position(p, maintenant=None):
    """Une ligne lisible : ce que le bot APPLIQUE a cette position."""
    maintenant = maintenant or datetime.now()
    sl, tp, h = p.get("sl_risque"), p.get("tp_risque"), p.get("barriere_h")
    limite = ""
    try:
        if h:
            fin = datetime.strptime(str(p.get("date_ouverture")), "%Y-%m-%d %H:%M") + timedelta(hours=float(h))
            reste = (fin - maintenant).total_seconds() / 3600.0
            limite = " | sortie au plus tard le %s UTC (%s)" % (fin.strftime("%d/%m a %H:%M"),
                                                               "dans %.0f h" % reste if reste > 0 else "au prochain cycle")
    except Exception:
        pass
    ecart = ""
    if (sl and p.get("sl_adaptatif") != sl) or (tp and p.get("tp_adaptatif") != tp):
        ecart = " | AFFICHE A TORT : TP %s %% / SL %s %%" % (p.get("tp_adaptatif"), p.get("sl_adaptatif"))
    return "%s (%s) ouverte le %s, %.2f EUR | stop applique %s | objectif applique %s%s%s" % (
        p.get("symbole"), p.get("strategie") or p.get("source") or "?", p.get("date_ouverture"), float(p.get("montant_eur") or 0),
        ("-%s %%" % sl) if sl else "celui du bot par defaut", ("+%s %%" % tp) if tp else "celui du bot par defaut", limite, ecart)


def etat():
    try:
        e = poser(_lire(CODE))[1]
    except Exception as ex:
        print("paper_trading.py illisible : " + str(ex)[:160])
        return 1
    print("Correction de l'affichage : " + ("posee" if e == "deja" else "PAS posee" if e == "pose" else "version inconnue (" + e + ")"))
    try:
        positions = _lire_pf().get("positions") or []
    except Exception as ex:
        print("Portefeuille illisible : " + str(ex)[:160])
        return 1
    print("Positions ouvertes : %d" % len(positions))
    for p in positions:
        print("  " + ligne_position(p))
    return 0 if e == "deja" else 1


def annuler():
    texte = _lire(CODE)
    avant, e = retirer(texte)
    if e not in ("retire", "absent"):
        print("ARRET : paper_trading.py : " + e + ". Rien n'a ete change.")
        return 1
    fiche = _lire_fiche()
    if e == "absent" and not fiche.get("positions"):
        print("Rien a annuler : la correction de l'affichage n'est pas posee.")
        return 0
    try:
        compile(avant, CODE, "exec")
    except Exception as ex:
        print("ARRET : l'ancien code ne se compile pas (" + str(ex)[:120] + "). Rien n'a ete change.")
        return 1
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    d = _garder()
    print("Etat d'avant l'annulation garde dans " + os.path.relpath(d, RACINE) + ".")
    if e == "retire":
        _ecrire(CODE, avant)
    n = 0
    try:
        pf = _lire_pf()
        n = remettre_positions(pf, fiche.get("positions"))
        if n:
            _ecrire_pf(pf)
    except Exception as ex:
        print("ATTENTION : portefeuille non remis (" + str(ex)[:120] + ").")
    fiche["positions"] = []
    _ecrire(FICHE, json.dumps(fiche, indent=1))
    print("Ancien affichage remis (code%s)." % (", %d position(s)" % n if n else ""))
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    print("AFFICHAGE_ANNULE : l'ancien affichage est de retour.")
    return 0


def installer():
    if not os.path.isfile(CODE):
        print("ARRET : " + CODE + " introuvable. Rien n'a ete change.")
        return 1
    texte = _lire(CODE)
    nouveau, e = poser(texte)
    if e not in ("pose", "deja"):
        print("ARRET : paper_trading.py : " + e + ". Ce n'est pas une version connue. Rien n'a ete change.")
        return 1
    try:
        a_corriger = corriger_positions(_lire_pf()) if os.path.isfile(PORTEFEUILLE) else []
    except Exception as ex:
        print("ARRET : portefeuille illisible (" + str(ex)[:120] + "). Rien n'a ete change.")
        return 1
    if e == "deja" and not a_corriger:
        print("La correction de l'affichage est deja posee : rien a faire.")
        print("AFFICHAGE_POSE : deja en place.")
        return 0
    try:
        compile(nouveau, CODE, "exec")
    except Exception as ex:
        print("ARRET : le code corrige ne se compile pas (" + str(ex)[:120] + "). Rien n'a ete change.")
        return 1
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    if bot == "saute" and _actif(BOT) and a_corriger:
        print("ARRET : SANS_REDEMARRAGE=1 alors que le bot tourne : il reecrirait le portefeuille. Rien n'a ete change.")
        return 1
    d = _garder()
    pf_avant = _lire(PORTEFEUILLE) if os.path.isfile(PORTEFEUILLE) else None
    print("Etat d'avant garde dans " + os.path.relpath(d, RACINE) + ".")
    if e == "pose":
        _ecrire(CODE, nouveau)
        print("Code corrige : les prochaines positions afficheront le stop et l'objectif appliques.")
    changes = []
    if pf_avant is not None:
        pf = json.loads(pf_avant)                 # relu APRES l'arret du bot
        changes = corriger_positions(pf)
        if changes:
            _ecrire_pf(pf)
        for p in pf.get("positions") or []:
            print("  " + ligne_position(p))
    print("Positions ouvertes corrigees (affichage seulement) : %d" % len(changes))
    fiche_avant = _lire(FICHE) if os.path.isfile(FICHE) else None
    fiche = _lire_fiche()
    fiche["date"] = time.strftime("%Y-%m-%d %H:%M:%S")
    connues = {(c.get("symbole"), c.get("date_ouverture")) for c in fiche.get("positions") or []}
    fiche["positions"] = (fiche.get("positions") or []) + [c for c in changes if (c["symbole"], c["date_ouverture"]) not in connues]
    _ecrire(FICHE, json.dumps(fiche, indent=1))
    en_panne = _demarrer(arretes)
    if en_panne:
        for s in arretes:
            _sudo("systemctl", "stop", s)
        _ecrire(CODE, texte)
        if pf_avant is not None:
            _ecrire(PORTEFEUILLE, pf_avant)
        if fiche_avant is None:
            os.remove(FICHE)
        else:
            _ecrire(FICHE, fiche_avant)
        encore = _demarrer(arretes)
        print("RETOUR ARRIERE : apres relance, ne tournait pas : " + ", ".join(en_panne) + ". L'ancien code et l'ancien portefeuille ont ete remis"
              + (" et le bot tourne." if not encore else ". ATTENTION : ne tourne toujours pas : " + ", ".join(encore) + "."))
        return 1
    if bot == "arrete":
        print("Services relances et actifs : " + ", ".join(arretes) + ".")
    print("Aucune regle de sortie n'a change : seul l'affichage est corrige.")
    print("AFFICHAGE_POSE : le stop et l'objectif affiches sont ceux que le bot applique.")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "etat":
        sys.exit(etat())
    if mode == "annuler":
        sys.exit(annuler())
    if mode:
        print("Usage : python3 affichage_stop_reel.py [etat|annuler]")
        sys.exit(2)
    sys.exit(installer())
