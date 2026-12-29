#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
installer_jarvis_lecteur.py — branche Jarvis (OpenJarvis, modele local) comme LECTEUR D'ACTUALITE du cerveau du bot (29/12/2026).

LA DEMANDE : « je voudrais que il nourri mon IA avec des infos qui pourrait aider ».

CE QUE POSE CE SCRIPT (jarvis_lecteur.py doit etre dans le dossier)
  cerveau.py                : deux petits blocs dans decider(). L'analyste recoit, apres le texte des professeurs, le bloc
                              « ACTUALITE LUE PAR JARVIS ». Quand il n'y a rien a dire, le prompt est celui d'avant, au
                              caractere pres. Tout est dans un try/except : une panne du lecteur ne touche pas le cerveau.
  jarvis_lecteur.service    : la boucle de lecture (un passage toutes les 30 minutes, priorite basse, 300 Mo au plus).
                              Elle ne lit pas le .env du bot (seulement ses propres lignes JARVIS_*).
  l'essai etiquete          : 14 titres d'essai lus par Jarvis. Le lecteur n'est ARME (= l'analyste recoit les notes) que si
                              Jarvis en lit juste au moins 75 %, sans inversion, et au moins aussi bien que le comptage de
                              mots. Sinon tout reste pose, mais les notes restent dans le carnet. Refait tous les 7 jours.

CE QUI NE CHANGE PAS
  Aucun droit d'ouvrir, aucune porte, aucun plafond, aucun score. Le chat Telegram, OpenJarvis et son reglage ne sont pas touches.

Usage :
  python3 installer_jarvis_lecteur.py            pose (ne refait rien si c'est deja pose), puis essai
  python3 installer_jarvis_lecteur.py etat       ce qui est pose, arme ou non, dernieres notes
  python3 installer_jarvis_lecteur.py essai      refait l'essai etiquete
  python3 installer_jarvis_lecteur.py annuler    retire les blocs de cerveau.py et le service (les carnets restent)
Options : CIBLE=<dossier du bot>, SANS_REDEMARRAGE=1 (essais), ATTENTE_S=<secondes apres relance>, SANS_ESSAI=1.
Coupure sans rien retirer : JARVIS_LECTEUR=0 dans .env, puis sudo systemctl restart paper_trading.service jarvis_lecteur.service
"""
import getpass
import hashlib
import os
import shutil
import subprocess
import sys
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
CERVEAU_PY = os.path.join(RACINE, "cerveau.py")
MODULE = os.path.join(RACINE, "jarvis_lecteur.py")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "jarvis_lecteur")
BOT = "paper_trading.service"
SERVICE = "jarvis_lecteur.service"
UNITE = "/etc/systemd/system/" + SERVICE
SANS_SYSTEMD = os.environ.get("SANS_REDEMARRAGE") == "1"

# ------------------------------------------------------------------ cerveau.py : deux blocs
C1_ANCIEN = r'''    prompt_analyste = f"""Tu es l'analyste d'un desk de trading crypto.'''
C1_NOUVEAU = r'''    # 29/12/2026 : actualite lue par Jarvis (modele local). Consultatif, sans droit d'ouvrir. Texte vide tant que l'essai
    # etiquete n'a pas arme le lecteur, s'il n'y a pas de note, ou a la moindre erreur : le prompt est alors celui d'avant.
    _jarvis_txt = ""
    try:
        import jarvis_lecteur as _jl
        _t = _jl.contexte_pour_ia([x["sym"] for x in dossiers])
        if _t:
            _jarvis_txt = "\n" + _t
    except Exception:
        _jarvis_txt = ""
''' + C1_ANCIEN
C2_ANCIEN = "{prof_txt}\n\nCADRE:"
C2_NOUVEAU = "{prof_txt}{_jarvis_txt}\n\nCADRE:"
BLOCS = [(C1_ANCIEN, C1_NOUVEAU), (C2_ANCIEN, C2_NOUVEAU)]


def poser(texte, blocs=BLOCS):
    """(nouveau texte, etat). etat : 'pose', 'deja' ou un message d'arret (le texte rendu est alors inchange)."""
    faits = [nouveau in texte for _ancien, nouveau in blocs]
    if all(faits):
        return texte, "deja"
    if any(faits):
        return texte, "une partie seulement des blocs est deja posee (%d sur %d)" % (sum(faits), len(blocs))
    sortie = texte
    for k, (ancien, nouveau) in enumerate(blocs, 1):
        n = sortie.count(ancien)
        if n != 1:
            return texte, "le bloc attendu numero %d est present %d fois au lieu d'une" % (k, n)
        sortie = sortie.replace(ancien, nouveau)
    return sortie, "pose"


def retirer(texte, blocs=BLOCS):
    """Chemin inverse de poser : (texte d'avant, 'retire' | 'absent' | message d'arret)."""
    faits = [texte.count(nouveau) for _ancien, nouveau in blocs]
    if not any(faits):
        return texte, "absent"
    if any(n != 1 for n in faits):
        return texte, "les blocs poses ne sont pas tous presents une fois (%s)" % ", ".join(str(n) for n in faits)
    sortie = texte
    for ancien, nouveau in reversed(blocs):
        sortie = sortie.replace(nouveau, ancien)
    return sortie, "retire"


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()[:16]


def _lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def _ecrire(chemin, texte):
    tmp = chemin + ".jarvis_lecteur.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    try:
        os.chmod(tmp, os.stat(chemin).st_mode & 0o777)
    except OSError:
        pass
    os.replace(tmp, chemin)


def _compile(texte, nom):
    try:
        compile(texte, nom, "exec")   # controle de syntaxe seul, aucun fichier ecrit
        return None
    except Exception as e:
        return os.path.basename(nom) + " ne se compile pas : " + str(e)[:160]


# ------------------------------------------------------------------ services
def texte_unite(utilisateur, home):
    return "\n".join([
        "[Unit]",
        "Description=Jarvis lecteur d'actualite - notes consultatives pour le cerveau du bot",
        "After=network.target openjarvis.service",
        "",
        "[Service]",
        "Type=simple",
        "User=" + utilisateur,
        "Environment=HOME=" + home,
        "Environment=PYTHONUNBUFFERED=1",
        "WorkingDirectory=" + RACINE,
        "ExecStart=%s -B %s boucle" % (sys.executable, MODULE),
        "Restart=on-failure",
        "RestartSec=60",
        "Nice=15",
        "MemoryMax=300M",
        "",
        "[Install]",
        "WantedBy=multi-user.target",
        "",
    ])


def _actif(service):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", service], timeout=20, capture_output=True).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _sudo(*cmd, delai=120):
    if SANS_SYSTEMD:
        return True
    try:
        prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
        return subprocess.run(prefixe + list(cmd), timeout=delai, capture_output=True).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _relancer_bot():
    """'saute', 'inactif' (le bot ne tournait pas : on ne le lance pas), 'ok' ou 'panne'."""
    if SANS_SYSTEMD:
        return "saute"
    if not _actif(BOT):
        return "inactif"
    if not _sudo("systemctl", "restart", BOT):
        return "panne"
    time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    return "ok" if _actif(BOT) else "panne"


def _python(code, delai=900):
    """(code de retour, sortie) d'un petit programme lance dans le dossier du bot, sans ecrire de .pyc."""
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _derniere_ligne(sortie):
    return ((sortie or "").strip().splitlines() or ["sans message"])[-1][:180]


def _garder(chemins):
    d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S"))
    k = 1
    while os.path.exists(d):
        k += 1
        d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S") + "_%d" % k)
    os.makedirs(d)
    for c in chemins:
        if os.path.isfile(c):
            shutil.copy2(c, os.path.join(d, os.path.basename(c)))
    return d


def poser_service():
    local = os.path.join(RACINE, SERVICE)
    with open(local, "w", encoding="utf-8") as f:
        f.write(texte_unite(getpass.getuser(), os.path.expanduser("~")))
    if SANS_SYSTEMD:
        print("Service ecrit dans %s, non installe (SANS_REDEMARRAGE=1)." % local)
        return True
    if not _sudo("cp", local, UNITE):
        print("ATTENTION : le service n'a pas pu etre installe (sudo refuse). A lancer : sudo cp %s %s" % (local, UNITE))
        return False
    _sudo("systemctl", "daemon-reload")
    _sudo("systemctl", "enable", SERVICE)
    return _sudo("systemctl", "restart", SERVICE)


def _module(commande, delai=900):
    """Lance `jarvis_lecteur.py <commande>` dans le dossier du bot en laissant voir sa sortie ; rend le code de retour."""
    try:
        sys.stdout.flush()
        return subprocess.run([sys.executable, "-B", MODULE, commande], cwd=RACINE, timeout=delai).returncode
    except Exception as e:
        print("Commande %s interrompue : %s" % (commande, str(e)[:120]))
        return 1


def _jarvis_repond():
    rc, sortie = _python("import urllib.request, jarvis_lecteur as j; "
                         "urllib.request.urlopen(j.adresse() + '/health', timeout=8).read(); print('JARVIS_OK')", delai=30)
    return rc == 0 and "JARVIS_OK" in sortie


def _essai_recent():
    rc, sortie = _python("import time, jarvis_lecteur as j; e = j.reglage().get('essai') or {}; "
                         "print('RECENT_OUI' if e.get('pannes') == 0 and time.time() - float(e.get('t') or 0) < j.REESSAI_S else 'RECENT_NON')", delai=30)
    return "RECENT_OUI" in sortie


def _arme():
    rc, sortie = _python("import jarvis_lecteur as j; print('ARME_OUI' if j.arme() else 'ARME_NON')", delai=30)
    return "ARME_OUI" in sortie


# ------------------------------------------------------------------ commandes
def essai():
    if not os.path.isfile(MODULE):
        print("ARRET : jarvis_lecteur.py introuvable.")
        return 1
    if not _jarvis_repond():
        print("Jarvis ne repond pas sur son port. A lancer : sudo systemctl restart openjarvis.service")
        print("JARVIS_LECTEUR_ESSAI : pas fait.")
        return 1
    print("Essai etiquete : 14 titres, chacun lu deux fois par Jarvis (compter 3 a 6 minutes)...")
    sys.stdout.flush()
    return _module("essai")


def etat():
    if not os.path.isfile(CERVEAU_PY):
        print("ARRET : cerveau.py introuvable dans " + RACINE)
        return 1
    _t, e = retirer(_lire(CERVEAU_PY))
    print("cerveau.py : " + ("blocs poses" if e == "retire" else "blocs absents" if e == "absent" else e) + ".")
    print("Service %s : %s." % (SERVICE, "non verifie (SANS_REDEMARRAGE=1)" if SANS_SYSTEMD else "actif" if _actif(SERVICE) else "arrete"))
    print("Jarvis (OpenJarvis) : " + ("repond" if os.path.isfile(MODULE) and _jarvis_repond() else "ne repond pas") + ".")
    if os.path.isfile(MODULE):
        _module("etat", delai=60)
        print("Dernieres notes :")
        _module("notes", delai=60)
    print("JARVIS_LECTEUR_ETAT : " + ("pose." if e == "retire" else "pas pose."))
    return 0


def annuler():
    if not os.path.isfile(CERVEAU_PY):
        print("ARRET : cerveau.py introuvable dans " + RACINE)
        return 1
    texte = _lire(CERVEAU_PY)
    avant, e = retirer(texte)
    if e not in ("retire", "absent"):
        print("ARRET : cerveau.py : %s. Rien n'a ete change." % e)
        return 1
    if e == "retire":
        erreur = _compile(avant, CERVEAU_PY)
        if erreur:
            print("ARRET : " + erreur + ". Rien n'a ete change.")
            return 1
        d = _garder([CERVEAU_PY])
        print("Etat d'avant l'annulation garde dans " + os.path.relpath(d, RACINE) + ".")
        _ecrire(CERVEAU_PY, avant)
        print("Blocs retires de cerveau.py.")
    if not SANS_SYSTEMD:
        _sudo("systemctl", "stop", SERVICE)
        _sudo("systemctl", "disable", SERVICE)
        _sudo("rm", "-f", UNITE)
        _sudo("systemctl", "daemon-reload")
    for nom in (SERVICE, "jarvis_lecteur_reglage.json"):   # le reglage part : une nouvelle pose refera l'essai avant d'armer
        try:
            os.remove(os.path.join(RACINE, nom))
        except OSError:
            pass
    print("Service de lecture retire, lecteur desarme. Les carnets (jarvis_notes.json, jarvis_carnet.jsonl) restent sur le disque.")
    if e == "retire":
        r = _relancer_bot()
        if r == "panne":
            print("ATTENTION : le bot n'a pas redemarre. A lancer : sudo systemctl restart " + BOT)
            return 1
        print("Bot : " + {"ok": "relance et actif", "inactif": "il ne tournait pas, pas relance", "saute": "relance sautee (SANS_REDEMARRAGE=1)"}[r] + ".")
    print("JARVIS_LECTEUR_RETRAIT : fait.")
    return 0


def installer():
    for chemin in (CERVEAU_PY, MODULE):
        if not os.path.isfile(chemin):
            print("ARRET : " + chemin + " introuvable. Rien n'a ete change.")
            return 1
    texte = _lire(CERVEAU_PY)
    nouveau, e = poser(texte)
    if e not in ("pose", "deja"):
        print("ARRET : cerveau.py : %s. Ce n'est pas une version connue." % e)
        print("Empreinte sha256 du fichier trouve : " + empreinte(texte))
        print("Rien n'a ete change.")
        return 1
    erreur = _compile(_lire(MODULE), MODULE) or (_compile(nouveau, CERVEAU_PY) if e == "pose" else None)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    if e == "deja":
        print("cerveau.py : blocs deja poses.")
    else:
        d = _garder([CERVEAU_PY])
        print("Etat d'avant garde dans " + os.path.relpath(d, RACINE) + ".")
        _ecrire(CERVEAU_PY, nouveau)

        def retour_arriere(motif):
            _ecrire(CERVEAU_PY, texte)
            r = _relancer_bot()
            print("RETOUR ARRIERE : " + motif + ". cerveau.py d'avant a ete remis"
                  + (" et le bot tourne." if r in ("ok", "saute", "inactif") else ". ATTENTION : le bot ne tourne pas (sudo systemctl status " + BOT + ")."))
            return 1

        rc, sortie = _python("import jarvis_lecteur as j, cerveau, inspect; "
                             "assert '_jarvis_txt' in inspect.getsource(cerveau.decider); "
                             "assert isinstance(j.contexte_pour_ia(['BTCUSDT']), str); print('IMPORT_OK')", delai=180)
        if rc != 0 or "IMPORT_OK" not in sortie:
            return retour_arriere("le code pose ne se charge pas dans le dossier du bot (" + _derniere_ligne(sortie) + ")")
        r = _relancer_bot()
        if r == "panne":
            return retour_arriere("apres relance, le bot ne tourne pas")
        print("cerveau.py : blocs poses. Bot : " + {"ok": "relance et actif", "inactif": "il ne tournait pas, pas relance",
                                                    "saute": "relance sautee (SANS_REDEMARRAGE=1)"}[r] + ".")

    if os.environ.get("SANS_ESSAI") == "1":
        print("Essai saute (SANS_ESSAI=1).")
    elif e == "deja" and _essai_recent():
        print("Essai deja fait il y a moins de 7 jours : pas refait (pour le refaire : python3 installer_jarvis_lecteur.py essai).")
    elif not _jarvis_repond():
        print("Jarvis ne repond pas sur son port : essai pas fait. La boucle le fera toute seule des que Jarvis repondra.")
        print("A lancer plus tard : sudo systemctl restart openjarvis.service ; python3 installer_jarvis_lecteur.py essai")
    else:
        print("Essai etiquete : 14 titres, chacun lu deux fois par Jarvis (compter 3 a 6 minutes)...")
        sys.stdout.flush()
        _module("essai")
    if not poser_service():
        print("ATTENTION : la boucle de lecture n'est pas lancee. A lancer : sudo systemctl restart " + SERVICE)
    elif not SANS_SYSTEMD:
        time.sleep(3)
        print("Service %s : %s." % (SERVICE, "actif" if _actif(SERVICE) else "PAS actif (sudo journalctl -u %s -n 20 --no-pager)" % SERVICE))
    print("Lecteur : " + ("ARME, l'analyste recoit les notes de Jarvis." if _arme()
                          else "pas arme : Jarvis lit et note dans son carnet, l'analyste ne recoit rien."))
    print("Voir : python3 installer_jarvis_lecteur.py etat | Retirer : python3 installer_jarvis_lecteur.py annuler")
    print("JARVIS_LECTEUR_POSE : en place.")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "etat":
        sys.exit(etat())
    if mode == "essai":
        sys.exit(essai())
    if mode == "annuler":
        sys.exit(annuler())
    if mode:
        print("Usage : python3 installer_jarvis_lecteur.py [etat|essai|annuler]")
        sys.exit(2)
    sys.exit(installer())
