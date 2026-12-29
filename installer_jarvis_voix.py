#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
installer_jarvis_voix.py — pose la voix de Jarvis (jarvis_voix.py) : resume du matin et reponses Telegram en message vocal.

Ce que fait la pose, dans l'ordre :
  1. controle : les fichiers sont la et se compilent, OpenJarvis est pose avec son Telegram, il reste de la place ;
     si les six metiers de Jarvis ne sont pas encore poses, installer_jarvis_metiers.py est lance d'abord ;
  2. un Python a part pour la voix dans ~/.jarvis_voix/venv (Piper et de quoi ecrire le format vocal de Telegram).
     Le Python du VPS et celui du bot ne sont pas touches ;
  3. telechargement de la voix francaise (63 Mo environ) dans ~/.jarvis_voix ;
  4. ESSAI REEL de fabrication d'un vocal. S'il rate : ARRET, rien n'est change ailleurs ;
  5. un bloc de onze lignes dans le canal Telegram d'OpenJarvis (channels/telegram.py, sauvegarde gardee) : apres chaque
     reponse ecrite, il lance jarvis_voix.py sans l'attendre. Controle de compilation, relance d'OpenJarvis ; s'il ne
     repond plus, le fichier d'avant est remis et il est relance ;
  6. relance du service de lecture (il charge le resume du matin parle) ;
  7. un vocal d'essai part sur le Telegram de Jarvis.

Ce que la pose ne fait pas : rien au bot de trading (ni code, ni service, ni .env), aucune cle demandee, jeton jamais affiche.

Usage :
  python3 installer_jarvis_voix.py            pose
  python3 installer_jarvis_voix.py etat       ou on en est
  python3 installer_jarvis_voix.py essai      renvoie un vocal d'essai
  python3 installer_jarvis_voix.py annuler    retire le bloc d'OpenJarvis et coupe la voix

Options : VOIX=<nom d'une voix Piper> (defaut fr_FR-siwis-medium ; fr_FR-tom-medium est une voix d'homme),
          CIBLE=<dossier du bot>, SANS_REDEMARRAGE=1 (aucun appel a systemd), SANS_TELEGRAM=1.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

import installer_jarvis_lecteur as il

RACINE = il.RACINE
MODULE = os.path.join(RACINE, "jarvis_voix.py")
METIERS = os.path.join(RACINE, "jarvis_metiers.py")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "jarvis_voix")
SANS_SYSTEMD = il.SANS_SYSTEMD
JARVIS = "openjarvis.service"
PAQUETS = ["piper-tts==1.9.3", "onnxruntime==1.32.0", "soundfile==0.14.0", "numpy"]
PLACE_MIN_GO = 1.0
PHRASE_ESSAI = ("Bonjour, ici Jarvis. Ma voix est posée. Chaque matin, je lirai le résumé à voix haute, et mes réponses "
                "arriveront aussi en message vocal. Le message écrit reste la référence pour les chiffres.")

ANCRE = "            self._publish_sent(channel, content, conversation_id)\n"
DEBUT = "            # --- voix de Jarvis (jarvis_voix.py) : debut ---\n"
FIN = "            # --- voix de Jarvis : fin ---\n"


def maison_voix():
    return os.path.join(os.path.expanduser("~"), ".jarvis_voix")


def maison_jarvis():
    return os.path.join(os.path.expanduser("~"), ".openjarvis")


def bloc(python=None, script=None, racine=None):
    """Le bloc pose dans le canal Telegram d'OpenJarvis : lance la voix sans l'attendre, n'arrete jamais l'envoi ecrit."""
    return (DEBUT
            + "            try:  # la reponse ecrite est deja partie ; la voix se fabrique a cote, sans rien retarder\n"
            + "                import subprocess as _sp\n"
            + "                _v = _sp.Popen([%r, %r, \"repondre\", str(chat_id)], stdin=_sp.PIPE, stdout=_sp.DEVNULL,\n" % (python or sys.executable, script or MODULE)
            + "                               stderr=_sp.DEVNULL, start_new_session=True, cwd=%r)\n" % (racine or RACINE)
            + "                _v.stdin.write(str(content).encode(\"utf-8\", \"replace\")[:20000])\n"
            + "                _v.stdin.close()\n"
            + "                threading.Thread(target=_v.wait, daemon=True).start()\n"
            + "            except Exception:\n"
            + "                pass\n"
            + FIN)


def poser_bloc(texte, nouveau_bloc):
    """(texte, etat) ; etat : 'pose', 'deja', 'rafraichi' (un ancien bloc remplace) ou un message d'arret (texte inchange)."""
    if nouveau_bloc + ANCRE in texte:
        return texte, "deja"
    base, e = retirer_bloc(texte)
    if e not in ("retire", "absent"):
        return texte, e
    if base.count(ANCRE) != 1:
        return texte, "la ligne attendue est presente %d fois au lieu d'une" % base.count(ANCRE)
    if "import threading\n" not in base or "chat_id = channel or conversation_id" not in base:
        return texte, "le fichier n'a pas la forme attendue (threading ou chat_id absent)"
    return base.replace(ANCRE, nouveau_bloc + ANCRE), ("rafraichi" if e == "retire" else "pose")


def retirer_bloc(texte):
    """(texte sans le bloc, 'retire' | 'absent' | message d'arret)."""
    n1, n2 = texte.count(DEBUT), texte.count(FIN)
    if n1 == 0 and n2 == 0:
        return texte, "absent"
    if n1 != 1 or n2 != 1 or texte.index(DEBUT) > texte.index(FIN):
        return texte, "les reperes du bloc ne sont pas presents une fois chacun (%d, %d)" % (n1, n2)
    a, b = texte.index(DEBUT), texte.index(FIN) + len(FIN)
    if len(texte[a:b].splitlines()) > 20:
        return texte, "le bloc trouve est plus long que prevu"
    return texte[:a] + texte[b:], "retire"


def fichier_telegram():
    """Chemin de channels/telegram.py dans l'OpenJarvis installe, ou None."""
    py = os.path.join(maison_jarvis(), ".venv", "bin", "python")
    if not os.path.exists(py):
        return None
    try:
        r = subprocess.run([py, "-c", "import importlib.util as u; print(u.find_spec('openjarvis.channels.telegram').origin)"],
                           capture_output=True, text=True, timeout=120, cwd=maison_jarvis())
        c = (r.stdout or "").strip().splitlines()[-1] if r.returncode == 0 and (r.stdout or "").strip() else ""
        return c if c.endswith("telegram.py") and os.path.isfile(c) else None
    except (OSError, subprocess.SubprocessError):
        return None


def _garder(chemins):
    d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S"))
    k = 1
    while os.path.exists(d):
        k += 1
        d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S") + "_%d" % k)
    os.makedirs(d)
    for c in chemins:
        if c and os.path.isfile(c):
            shutil.copy2(c, os.path.join(d, os.path.basename(c)))
    return d


def _noter(**champs):
    """Ecrit des reglages dans jarvis_voix.json par le module lui-meme."""
    code = "import json, sys, jarvis_voix as v; d = v.etat(); d.update(json.loads(sys.argv[1])); v._sauver(d); print('NOTE_OK')"
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code, json.dumps(champs)], cwd=RACINE, capture_output=True, text=True, timeout=60)
        return "NOTE_OK" in (r.stdout or "")
    except Exception:
        return False


def _module(*commande, delai=600):
    try:
        sys.stdout.flush()
        return subprocess.run([sys.executable, "-B", MODULE] + list(commande), cwd=RACINE, timeout=delai).returncode
    except Exception as e:
        print("Commande %s interrompue : %s" % (" ".join(commande[:1]), str(e)[:120]))
        return 1


def _metiers_poses():
    try:
        import installer_jarvis_metiers as im
        return il.retirer(il._lire(im.JOURNAL_PY), im.BLOCS)[1] == "retire"
    except Exception:
        return False


def _relancer_jarvis():
    import installer_jarvis_metiers as im
    return im._relancer_jarvis()


def _etape(commande, delai=1500):
    try:
        r = subprocess.run(commande, timeout=delai, capture_output=True, text=True)
    except (OSError, subprocess.SubprocessError) as e:
        print("Echec : %s" % str(e)[:200])
        return False
    if r.returncode != 0:
        print("Echec : " + (r.stderr or r.stdout or "")[-500:])
        return False
    return True


def poser_python(voix):
    """True si le Python de la voix et le fichier de la voix sont en place."""
    import installer_openjarvis as io
    py = os.path.join(maison_voix(), "venv", "bin", "python")
    modele = os.path.join(maison_voix(), voix + ".onnx")
    os.makedirs(maison_voix(), exist_ok=True)
    pret = os.path.exists(py) and subprocess.run([py, "-W", "ignore", "-c", "import piper, soundfile, numpy"], capture_output=True).returncode == 0
    if pret:
        print("Python de la voix : deja en place.")
    else:
        uv = io.trouver_uv() or io.installer_uv()
        if not uv:
            print("ARRET : l'outil uv est introuvable et n'a pas pu etre installe.")
            return False
        print("Python de la voix : installation dans ~/.jarvis_voix/venv (une a trois minutes)...")
        sys.stdout.flush()
        if not os.path.exists(py) and not _etape([uv, "venv", "-q", "--python", "3.11", os.path.join(maison_voix(), "venv")]):
            return False
        if not _etape([uv, "pip", "install", "-q", "--python", py] + PAQUETS):
            return False
    if os.path.isfile(modele) and os.path.getsize(modele) > 5_000_000 and os.path.isfile(modele + ".json"):
        print("Voix %s : deja telechargee." % voix)
        return True
    print("Voix %s : telechargement (63 Mo environ)..." % voix)
    sys.stdout.flush()
    if not _etape([py, "-W", "ignore", "-m", "piper.download_voices", voix, "--data-dir", maison_voix()], delai=1200):
        return False
    if not (os.path.isfile(modele) and os.path.getsize(modele) > 5_000_000 and os.path.isfile(modele + ".json")):
        print("ARRET : le fichier de la voix n'est pas arrive entier.")
        return False
    return True


def essai_fabrication():
    """(ok, texte) : fabrique un vrai vocal avec le module, controle le format, l'efface."""
    code = ("import os, shutil, time, jarvis_voix as v; t = time.time(); o = v.fabriquer(v.parler(%r)); "
            "assert o, 'aucun fichier fabrique'; b = open(o, 'rb').read(); assert b[:4] == b'OggS' and len(b) > 3000, 'format inattendu'; "
            "shutil.rmtree(os.path.dirname(o), ignore_errors=True); print('VOCAL_OK %%d octets en %%.1f s' %% (len(b), time.time() - t))" % PHRASE_ESSAI)
    rc, sortie = il._python(code, delai=420)
    ligne = [x for x in (sortie or "").splitlines() if x.startswith("VOCAL_OK")]
    return (True, ligne[-1][9:]) if rc == 0 and ligne else (False, il._derniere_ligne(sortie))


def _telegram_branche():
    rc, sortie = il._python("import jarvis_metiers as m; j, c = m._telegram(); print('TG_OUI' if j and c else 'TG_NON')", delai=30)
    return "TG_OUI" in sortie


def envoyer_essai():
    if os.environ.get("SANS_TELEGRAM") == "1":
        print("Vocal d'essai saute (SANS_TELEGRAM=1).")
        return True
    if not _telegram_branche():
        print("Telegram de Jarvis pas branche : aucun vocal ne peut partir.")
        return False
    print("Envoi d'un vocal d'essai sur le Telegram de Jarvis...")
    ok = _module("dire", PHRASE_ESSAI) == 0
    if not ok:
        print("ATTENTION : le vocal d'essai n'est pas parti.")
    return ok


# ------------------------------------------------------------------ commandes
def etat():
    f = fichier_telegram()
    if not f:
        print("Canal Telegram d'OpenJarvis : introuvable (OpenJarvis pas pose ?).")
        e = "absent"
    else:
        e = retirer_bloc(il._lire(f))[1]
        print("Canal Telegram d'OpenJarvis : " + ("bloc pose (reponses en vocal)" if e == "retire" else "bloc absent" if e == "absent" else e) + ".")
    print("Metiers de Jarvis (resume du matin) : " + ("poses" if _metiers_poses() else "PAS poses") + ".")
    if not SANS_SYSTEMD:
        print("Service %s : %s." % (JARVIS, "actif" if il._actif(JARVIS) else "arrete"))
    if os.path.isfile(MODULE):
        _module("etat", delai=60)
    print("JARVIS_VOIX_ETAT : " + ("pose." if e == "retire" else "pas pose."))
    return 0


def annuler():
    f = fichier_telegram()
    if os.path.isfile(MODULE):
        print("Voix : " + ("notee « coupee »." if _noter(coupe=True) else "ATTENTION, la coupure n'a pas pu etre notee (ajoute JARVIS_VOIX=0 au .env)."))
    if f:
        texte = il._lire(f)
        avant, e = retirer_bloc(texte)
        if e == "retire":
            erreur = il._compile(avant, f)
            if erreur:
                print("ARRET : " + erreur + ". Le fichier d'OpenJarvis n'a pas ete change.")
                return 1
            d = _garder([f])
            print("Etat d'avant l'annulation garde dans " + os.path.relpath(d, RACINE) + ".")
            il._ecrire(f, avant)
            r = _relancer_jarvis()
            print("Bloc retire du canal Telegram. OpenJarvis : " + {"ok": "relance, il repond", "inactif": "il ne tournait pas", "saute": "relance sautee (SANS_REDEMARRAGE=1)",
                                                                   "panne": "ATTENTION, il ne repond pas (sudo systemctl restart %s)" % JARVIS}[r] + ".")
        elif e == "absent":
            print("Canal Telegram d'OpenJarvis : aucun bloc a retirer.")
        else:
            print("ARRET : canal Telegram : %s. Rien n'a ete change dans ce fichier." % e)
            return 1
    print("Le Python de la voix et la voix restent sur le disque. Pour liberer la place : rm -rf ~/.jarvis_voix")
    print("JARVIS_VOIX_RETRAIT : fait.")
    return 0


def installer():
    import installer_openjarvis as io
    voix = os.environ.get("VOIX") or "fr_FR-siwis-medium"
    if not re.fullmatch(r"[a-z]{2}_[A-Z]{2}-[a-z0-9_]+-(x_low|low|medium|high)", voix):
        print("ARRET : nom de voix inattendu (%s). Exemple : fr_FR-siwis-medium. Rien n'a ete change." % voix[:40])
        return 1
    for c in (MODULE, METIERS, il.MODULE):
        if not os.path.isfile(c):
            print("ARRET : " + c + " introuvable. Rien n'a ete change.")
            return 1
    erreur = il._compile(il._lire(MODULE), MODULE) or il._compile(il._lire(METIERS), METIERS)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    if "jarvis_voix.dire_matin" not in il._lire(METIERS):
        print("ARRET : jarvis_metiers.py n'est pas la version qui sait parler. Rien n'a ete change.")
        return 1
    f = fichier_telegram()
    if not f:
        print("ARRET : OpenJarvis n'est pas pose (canal Telegram introuvable). A lancer d'abord : python3 installer_openjarvis.py")
        print("Rien n'a ete change.")
        return 1
    texte = il._lire(f)
    nouveau, e = poser_bloc(texte, bloc())
    if e not in ("pose", "deja", "rafraichi"):
        print("ARRET : canal Telegram d'OpenJarvis : %s. Ce n'est pas une version connue." % e)
        print("Empreinte sha256 du fichier trouve : " + il.empreinte(texte))
        print("Rien n'a ete change.")
        return 1
    erreur = il._compile(nouveau, f)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    if not os.path.exists(os.path.join(maison_voix(), "venv", "bin", "python")):
        libre = io._go_libres(maison_voix())
        if libre < PLACE_MIN_GO:
            print("ARRET : il reste %.1f Go de libre, il en faut %.1f pour la voix. Rien n'a ete change." % (libre, PLACE_MIN_GO))
            return 1
    memoire = io._memoire_disponible_go()
    if memoire is not None and memoire < 0.4:
        print("ATTENTION : il reste %.1f Go de memoire disponible ; la fabrication d'un vocal en demande environ 0,3." % memoire)

    # 1. les metiers d'abord, s'ils manquent (le resume du matin en depend)
    if not _metiers_poses():
        print("Les six metiers de Jarvis ne sont pas poses : pose en cours (compter quelques minutes)...")
        sys.stdout.flush()
        try:
            rc = subprocess.run([sys.executable, "-B", os.path.join(RACINE, "installer_jarvis_metiers.py")], cwd=RACINE, timeout=3600,
                                env=dict(os.environ, SANS_TELEGRAM="1")).returncode
        except Exception as ex:
            print("Pose des metiers interrompue : %s" % str(ex)[:120])
            rc = 1
        if rc != 0 or not _metiers_poses():
            print("ATTENTION : les metiers ne sont pas poses. La voix des reponses sera posee ; le resume du matin n'existera pas tant qu'ils manquent.")

    # 2, 3. Python de la voix et voix
    if not poser_python(voix):
        print("Rien n'a ete change dans OpenJarvis ni dans le bot.")
        return 1
    if not _noter(voix=voix):
        print("ARRET : le reglage de la voix n'a pas pu etre ecrit. Rien n'a ete change dans OpenJarvis.")
        return 1

    # 4. essai reel
    print("Essai de fabrication d'un vocal...")
    sys.stdout.flush()
    ok, detail = essai_fabrication()
    if not ok:
        print("ARRET : la fabrication d'un vocal a rate (" + detail + "). Rien n'a ete change dans OpenJarvis ni dans le bot.")
        return 1
    print("Vocal fabrique : " + detail + ".")
    _noter(pose=True, coupe=False, voix=voix, pose_le=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))

    # 5. le bloc dans le canal Telegram d'OpenJarvis
    chat = True
    if e == "deja":
        print("Canal Telegram d'OpenJarvis : bloc deja pose.")
    else:
        d = _garder([f])
        print("Fichier d'OpenJarvis d'avant garde dans " + os.path.relpath(d, RACINE) + ".")
        il._ecrire(f, nouveau)
        r = _relancer_jarvis()
        if r == "panne":
            il._ecrire(f, texte)
            r2 = _relancer_jarvis()
            chat = False
            print("RETOUR ARRIERE : Jarvis ne repondait plus avec le bloc. Le fichier d'avant a ete remis"
                  + (" et il repond." if r2 in ("ok", "saute", "inactif") else ". ATTENTION : il ne repond pas (sudo systemctl restart " + JARVIS + ")."))
            print("Les reponses restent ecrites seulement ; le resume du matin sera lu a voix haute.")
        else:
            print("Canal Telegram d'OpenJarvis : bloc %s. OpenJarvis : %s." % ("remis a jour" if e == "rafraichi" else "pose",
                  {"ok": "relance, il repond", "inactif": "il ne tournait pas", "saute": "relance sautee (SANS_REDEMARRAGE=1)"}[r]))

    # 6. le service de lecture charge le nouveau jarvis_metiers.py
    if not SANS_SYSTEMD and il._actif(il.SERVICE):
        il._sudo("systemctl", "restart", il.SERVICE)
        time.sleep(3)
        print("Service %s : %s." % (il.SERVICE, "relance et actif" if il._actif(il.SERVICE) else "PAS actif (sudo journalctl -u %s -n 20 --no-pager)" % il.SERVICE))

    # 7. vocal d'essai
    envoyer_essai()
    _module("etat", delai=60)
    print("Couper : JARVIS_VOIX=0 dans le .env | Voir : python3 installer_jarvis_voix.py etat | Retirer : python3 installer_jarvis_voix.py annuler")
    print("JARVIS_VOIX_POSE : en place" + ("." if chat else " pour le resume du matin seulement."))
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "etat":
        sys.exit(etat())
    if mode == "annuler":
        sys.exit(annuler())
    if mode == "essai":
        sys.exit(0 if envoyer_essai() else 1)
    if mode:
        print("Usage : python3 installer_jarvis_voix.py [etat|essai|annuler]")
        sys.exit(2)
    sys.exit(installer())
