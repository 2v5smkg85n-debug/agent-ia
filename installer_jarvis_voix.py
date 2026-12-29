#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
installer_jarvis_voix.py — pose la voix de Jarvis (jarvis_voix.py) : resume du matin et reponses Telegram en message vocal.

Deux voix : Estelle (Pocket TTS, de Kyutai), choisie le 29/12/2026, plus naturelle et plus lourde ; Siwis (Piper), legere,
gardee en secours. Estelle n'est posee que si le VPS a la place et la memoire ; sinon Piper reste seule et la pose le dit.

Ce que fait la pose, dans l'ordre :
  1. controle : les fichiers sont la et se compilent, OpenJarvis est pose avec son Telegram, il reste de la place ;
     si les six metiers de Jarvis ne sont pas encore poses, installer_jarvis_metiers.py est lance d'abord ;
  2. un Python a part pour Piper dans ~/.jarvis_voix/venv (et de quoi ecrire le format vocal de Telegram).
     Le Python du VPS et celui du bot ne sont pas touches ;
  3. telechargement de la voix Piper (63 Mo environ) dans ~/.jarvis_voix ;
  4. ESSAI REEL de fabrication d'un vocal avec Piper. S'il rate : ARRET, rien n'est change ailleurs ;
  5. Estelle : un second Python a part (~/.jarvis_voix/venv_pocket, 1,1 Go environ), sa voix (220 Mo environ), puis un
     ESSAI REEL qui mesure le temps et la memoire. Place ou memoire insuffisante, ou essai rate : Estelle n'est pas
     retenue, Piper reste la voix, et la pose continue ;
  6. le service jarvis_voix_moteur.service : c'est lui qui fabrique tous les vocaux, sous son propre plafond de memoire
     (1 800 Mo), pour qu'OpenJarvis (1 500 Mo) et le service de lecture (300 Mo) ne portent jamais ce poids. Essai reel
     a travers lui ;
  7. un bloc de onze lignes dans le canal Telegram d'OpenJarvis (channels/telegram.py, sauvegarde gardee) : apres chaque
     reponse ecrite, il lance jarvis_voix.py sans l'attendre. Controle de compilation, relance d'OpenJarvis ; s'il ne
     repond plus, le fichier d'avant est remis et il est relance ;
  8. relance du service de lecture (il charge le resume du matin parle) ;
  9. un vocal d'essai part sur le Telegram de Jarvis.

Ce que la pose ne fait pas : rien au bot de trading (ni code, ni service, ni .env), aucune cle demandee, jeton jamais affiche.

Usage :
  python3 installer_jarvis_voix.py            pose
  python3 installer_jarvis_voix.py etat       ou on en est
  python3 installer_jarvis_voix.py essai      renvoie un vocal d'essai
  python3 installer_jarvis_voix.py piper      revient a la voix Piper (Estelle reste sur le disque, au repos)
  python3 installer_jarvis_voix.py estelle    reprend la voix Estelle (si elle est installee)
  python3 installer_jarvis_voix.py annuler    retire le bloc d'OpenJarvis, arrete le service de fabrication et coupe la voix

Options : MOTEUR=piper (ne pose pas Estelle), VOIX=<nom d'une voix Piper> (defaut fr_FR-siwis-medium ; fr_FR-tom-medium est une voix d'homme),
          CIBLE=<dossier du bot>, SANS_REDEMARRAGE=1 (aucun appel a systemd), SANS_TELEGRAM=1.
"""
import getpass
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
MOTEUR_PY = os.path.join(RACINE, "jarvis_voix_moteur.py")
SERVICE_MOTEUR = "jarvis_voix_moteur.service"
UNITE_MOTEUR = "/etc/systemd/system/" + SERVICE_MOTEUR
PAQUETS_POCKET = ["pocket-tts==4.0.1", "torch==2.16.0+cpu", "tokenizers==0.23.3", "numpy==2.4.6", "scipy==1.17.1", "safetensors==0.8.0",
                  "sentencepiece==0.2.3", "huggingface-hub==2.8.0"]     # tokenizers 1.x casse pocket-tts 4.0.1 (essai du 29/12/2026)
INDEX_TORCH = "https://download.pytorch.org/whl/cpu"                                   # la version sans carte graphique : dix fois plus petite
PLACE_POCKET_GO = 2.5
MEMOIRE_POCKET_MO = 1400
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


def _moteur(*commande, delai=120):
    try:
        sys.stdout.flush()
        return subprocess.run([sys.executable, "-B", MOTEUR_PY] + list(commande), cwd=RACINE, timeout=delai).returncode
    except Exception as e:
        print("Commande %s interrompue : %s" % (" ".join(commande[:1]), str(e)[:120]))
        return 1


def choisir(moteur):
    """Change la voix demandee sans rien reinstaller : 'piper' ou 'pocket' (Estelle). Le service lit ce reglage a chaque vocal."""
    if not os.path.isfile(MODULE):
        print("ARRET : jarvis_voix.py introuvable.")
        return 1
    if moteur == "pocket" and not os.path.exists(os.path.join(maison_voix(), "venv_pocket", "bin", "python")):
        print("ARRET : Estelle n'est pas installee. A lancer : python3 installer_jarvis_voix.py")
        return 1
    if not _noter(moteur=moteur):
        print("ARRET : le reglage n'a pas pu etre ecrit.")
        return 1
    print("Voix demandee : " + ("Estelle, Piper en secours." if moteur == "pocket" else "Piper. Estelle reste sur le disque, au repos."))
    print("JARVIS_VOIX_CHOIX : fait.")
    return 0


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


def _memoire_totale():
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for ligne in f:
                if ligne.startswith("MemTotal:"):
                    return "%.1f Go" % (int(ligne.split()[1]) / 1048576.0)
    except (OSError, ValueError, IndexError):
        pass
    return "inconnue"


def interrupteurs_coupes():
    """Les interrupteurs de la voix trouves a 0 dans le .env du bot (rappel affiche a la pose : ils restent respectes)."""
    try:
        lignes = il._lire(os.path.join(RACINE, ".env")).splitlines()
    except Exception:
        return []
    trouves = {}
    for ligne in lignes:
        m = re.match(r"\s*(JARVIS_VOIX(?:_CHAT|_MATIN)?)\s*=\s*[\"']?([^\"'#\s]*)", ligne)
        if m:
            trouves[m.group(1)] = m.group(2).strip().lower()
    return sorted(k for k, v in trouves.items() if v in ("0", "non", "false", "off", "no"))


def texte_unite_moteur(utilisateur, home):
    return "\n".join([
        "[Unit]",
        "Description=Jarvis voix - fabrication des messages vocaux (Estelle, Piper en secours)",
        "After=network.target",
        "",
        "[Service]",
        "Type=simple",
        "User=" + utilisateur,
        "Environment=HOME=" + home,
        "Environment=PYTHONUNBUFFERED=1",
        "WorkingDirectory=" + RACINE,
        "ExecStart=%s -B %s servir" % (sys.executable, MOTEUR_PY),
        "Restart=on-failure",
        "RestartSec=30",
        "Nice=15",
        "MemoryMax=1800M",
        "OOMPolicy=continue",
        "",
        "[Install]",
        "WantedBy=multi-user.target",
        "",
    ])


def _service_repond(attente=0):
    """True si le service de fabrication repond sur son port (attend jusqu'a `attente` secondes)."""
    fin = time.time() + attente
    while True:
        rc, sortie = il._python("import jarvis_voix_moteur as m; print('MOTEUR_OUI' if m.demander_etat(5) else 'MOTEUR_NON')", delai=60)
        if "MOTEUR_OUI" in sortie:
            return True
        if time.time() >= fin:
            return False
        time.sleep(2)


def poser_pocket():
    """(True, mesure) si Estelle est installee et a parle pendant un essai reel ; sinon (False, raison). Ne touche a rien d'autre."""
    import installer_openjarvis as io
    py = os.path.join(maison_voix(), "venv_pocket", "bin", "python")
    pret = os.path.exists(py) and subprocess.run([py, "-W", "ignore", "-c", "import pocket_tts, scipy"], capture_output=True).returncode == 0
    memoire = io._memoire_disponible_go()
    if memoire is not None and memoire * 1024 < MEMOIRE_POCKET_MO:
        return False, "il reste %d Mo de memoire disponible, Estelle en demande %d pour etre chargee" % (memoire * 1024, MEMOIRE_POCKET_MO)
    if pret:
        print("Python d'Estelle : deja en place.")
    else:
        libre = io._go_libres(maison_voix())
        if libre < PLACE_POCKET_GO:
            return False, "il reste %.1f Go de libre, il en faut %.1f pour Estelle" % (libre, PLACE_POCKET_GO)
        uv = io.trouver_uv() or io.installer_uv()
        if not uv:
            return False, "l'outil uv est introuvable"
        print("Python d'Estelle : installation dans ~/.jarvis_voix/venv_pocket (1,1 Go environ, deux a six minutes)...")
        sys.stdout.flush()
        if not os.path.exists(py) and not _etape([uv, "venv", "-q", "--python", "3.11", os.path.join(maison_voix(), "venv_pocket")]):
            return False, "le Python d'Estelle n'a pas pu etre cree"
        if not _etape([uv, "pip", "install", "-q", "--python", py, "--extra-index-url", INDEX_TORCH, "--index-strategy", "unsafe-best-match"] + PAQUETS_POCKET, delai=2400):
            return False, "les paquets d'Estelle n'ont pas pu etre installes"
    if not _deja_note("pocket_telecharge"):
        print("Voix Estelle : telechargement (220 Mo environ)...")
        sys.stdout.flush()
        code = "from pocket_tts import TTSModel; m = TTSModel.load_model(language='french'); m.get_state_for_audio_prompt('estelle'); print('VOIX_OK')"
        try:
            r = subprocess.run([py, "-W", "ignore", "-c", code], capture_output=True, text=True, timeout=2400,
                               env=dict(os.environ, HF_HOME=os.path.join(maison_voix(), "modeles"), HF_HUB_DISABLE_TELEMETRY="1"))
        except (OSError, subprocess.SubprocessError) as e:
            return False, "telechargement interrompu (%s)" % type(e).__name__
        if "VOIX_OK" not in (r.stdout or ""):
            return False, "la voix Estelle n'est pas arrivee (" + il._derniere_ligne(r.stderr or r.stdout) + ")"
        _noter(pocket_telecharge=True)
    print("Essai d'Estelle (elle charge sa voix puis dit une phrase)...")
    sys.stdout.flush()
    try:
        r = subprocess.run([sys.executable, "-B", MOTEUR_PY, "essai"], cwd=RACINE, capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as e:
        return False, "essai interrompu (%s)" % type(e).__name__
    ligne = [x for x in (r.stdout or "").splitlines() if x.startswith("ESTELLE_")]
    if r.returncode != 0 or not ligne or not ligne[-1].startswith("ESTELLE_OK"):
        return False, "l'essai a rate (" + (ligne[-1][11:] if ligne else il._derniere_ligne((r.stdout or "") + (r.stderr or ""))) + ")"
    return True, ligne[-1][11:]


def _deja_note(cle):
    rc, sortie = il._python("import jarvis_voix as v; print('NOTE_OUI' if v.etat().get(%r) else 'NOTE_NON')" % cle, delai=30)
    return "NOTE_OUI" in sortie


def poser_service_moteur():
    """True si le service de fabrication repond a la fin. Sans systemd : ecrit l'unite a cote et regarde si un service repond deja."""
    local = os.path.join(RACINE, SERVICE_MOTEUR)
    with open(local, "w", encoding="utf-8") as f:
        f.write(texte_unite_moteur(getpass.getuser(), os.path.expanduser("~")))
    if SANS_SYSTEMD:
        print("Service de fabrication ecrit dans %s, non installe (SANS_REDEMARRAGE=1)." % local)
        return _service_repond()
    if not il._sudo("cp", local, UNITE_MOTEUR):
        print("ATTENTION : le service de fabrication n'a pas pu etre installe (sudo refuse).")
        return False
    il._sudo("systemctl", "daemon-reload")
    il._sudo("systemctl", "enable", SERVICE_MOTEUR)
    if not il._sudo("systemctl", "restart", SERVICE_MOTEUR):
        return False
    return _service_repond(attente=30)


def moteur_servi():
    """Fabrique un vocal a travers le service et dit quel moteur a parle : (True, 'pocket'|'piper', mesure) ou (False, '', raison)."""
    code = ("import os, shutil, time, jarvis_voix as v; t = time.time(); o = v.fabriquer(v.parler(%r)); "
            "assert o, 'aucun fichier fabrique'; b = open(o, 'rb').read(); assert b[:4] == b'OggS' and len(b) > 3000, 'format inattendu'; "
            "shutil.rmtree(os.path.dirname(o), ignore_errors=True); print('SERVI_OK %%s %%d octets en %%.1f s' %% (v.DERNIER_MOTEUR[0], len(b), time.time() - t))" % PHRASE_ESSAI)
    rc, sortie = il._python(code, delai=900)
    ligne = [x for x in (sortie or "").splitlines() if x.startswith("SERVI_OK")]
    if rc != 0 or not ligne:
        return False, "", il._derniere_ligne(sortie)
    morceaux = ligne[-1].split(" ", 2)
    return True, morceaux[1], morceaux[2]


def essai_fabrication():
    """(ok, texte) : fabrique un vrai vocal avec Piper, sur place, controle le format, l'efface."""
    code = ("import os, shutil, time, jarvis_voix as v; t = time.time(); o = v.fabriquer_piper(v.parler(%r)); "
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
    if os.path.isfile(MOTEUR_PY):
        _moteur("etat")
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
    if os.path.isfile(MODULE):
        _noter(service=False)
    if not SANS_SYSTEMD and os.path.exists(UNITE_MOTEUR):
        il._sudo("systemctl", "disable", "--now", SERVICE_MOTEUR)
        print("Service %s : %s." % (SERVICE_MOTEUR, "ATTENTION, encore actif (sudo systemctl stop %s)" % SERVICE_MOTEUR if il._actif(SERVICE_MOTEUR) else "arrete et retire du demarrage"))
    print("Les Python des voix et les voix restent sur le disque. Pour liberer la place (2 Go environ avec Estelle) : rm -rf ~/.jarvis_voix")
    print("JARVIS_VOIX_RETRAIT : fait.")
    return 0


def installer():
    import installer_openjarvis as io
    voix = os.environ.get("VOIX") or "fr_FR-siwis-medium"
    if not re.fullmatch(r"[a-z]{2}_[A-Z]{2}-[a-z0-9_]+-(x_low|low|medium|high)", voix):
        print("ARRET : nom de voix inattendu (%s). Exemple : fr_FR-siwis-medium. Rien n'a ete change." % voix[:40])
        return 1
    for c in (MODULE, METIERS, il.MODULE, MOTEUR_PY):
        if not os.path.isfile(c):
            print("ARRET : " + c + " introuvable. Rien n'a ete change.")
            return 1
    erreur = il._compile(il._lire(MODULE), MODULE) or il._compile(il._lire(METIERS), METIERS) or il._compile(il._lire(MOTEUR_PY), MOTEUR_PY)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    if "jarvis_voix.dire_matin" not in il._lire(METIERS):
        print("ARRET : jarvis_metiers.py n'est pas la version qui sait parler. Rien n'a ete change.")
        return 1
    if "def demander_au_service" not in il._lire(MODULE) or "note AVANT la voix" not in il._lire(METIERS):
        print("ARRET : jarvis_voix.py ou jarvis_metiers.py n'est pas la version qui va avec le service de fabrication. Rien n'a ete change.")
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
    print("VPS : memoire %s, disponible %s ; disque libre %.1f Go." % (_memoire_totale(), "%.1f Go" % memoire if memoire is not None else "inconnue",
                                                                       io._go_libres(os.path.expanduser("~"))))
    if memoire is not None and memoire < 0.4:
        print("ATTENTION : il reste %.1f Go de memoire disponible ; la fabrication d'un vocal par Piper en demande environ 0,3." % memoire)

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
    print("Vocal fabrique par Piper : " + detail + ".")
    _noter(pose=True, coupe=False, voix=voix, pose_le=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))

    # 5. Estelle, si le VPS peut la porter
    moteur = "piper"
    if (os.environ.get("MOTEUR") or "pocket").strip().lower() == "piper":
        print("Estelle : non demandee (MOTEUR=piper). La voix est Piper.")
    else:
        ok, detail = poser_pocket()
        if ok:
            moteur = "pocket"
            print("Estelle : essai reussi (" + detail + ").")
        else:
            print("ESTELLE NON RETENUE : " + detail + ".")
            print("La voix reste Piper. Rien d'autre n'est change ; relancer cette commande plus tard refait l'essai.")
    _noter(moteur=moteur)

    # 6. le service de fabrication : tout le calcul se fait chez lui
    service = poser_service_moteur()
    _noter(service=bool(service))
    if service:
        ok, servi, detail = moteur_servi()
        if not ok:
            _noter(service=False)
            service = False
            print("ATTENTION : le service de fabrication repond mais n'a rien fabrique (" + detail + ").")
        else:
            print("Service de fabrication : en marche. Vocal fabrique par %s : %s." % ("Estelle" if servi == "pocket" else "Piper", detail))
            if moteur == "pocket" and servi != "pocket":
                print("ATTENTION : Estelle n'a pas parle a travers le service, Piper a pris le relais. Detail : python3 jarvis_voix_moteur.py etat")
    if not service:
        print("ATTENTION : sans le service de fabrication, la voix est Piper, fabriquee sur place pour les reponses du chat ;")
        print("le resume du matin ne sera PAS lu a voix haute (le service de lecture n'a que 300 Mo de memoire).")

    # 7. le bloc dans le canal Telegram d'OpenJarvis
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

    # 8. le service de lecture charge le nouveau jarvis_metiers.py
    if not SANS_SYSTEMD and il._actif(il.SERVICE):
        il._sudo("systemctl", "restart", il.SERVICE)
        time.sleep(3)
        print("Service %s : %s." % (il.SERVICE, "relance et actif" if il._actif(il.SERVICE) else "PAS actif (sudo journalctl -u %s -n 20 --no-pager)" % il.SERVICE))

    # 9. vocal d'essai
    envoyer_essai()
    _module("etat", delai=60)
    print("Couper : JARVIS_VOIX=0 dans le .env | Voir : python3 installer_jarvis_voix.py etat | Retirer : python3 installer_jarvis_voix.py annuler")
    print("Revenir a Piper : python3 installer_jarvis_voix.py piper | Reprendre Estelle : python3 installer_jarvis_voix.py estelle")
    for cle in interrupteurs_coupes():
        print("RAPPEL : %s=0 est dans le .env du bot : cette partie de la voix reste coupee tant que la ligne est la." % cle)
    print("JARVIS_VOIX_MOTEUR : " + ("Estelle, Piper en secours." if moteur == "pocket" else "Piper."))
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
    if mode in ("piper", "estelle"):
        sys.exit(choisir("pocket" if mode == "estelle" else "piper"))
    if mode:
        print("Usage : python3 installer_jarvis_voix.py [etat|essai|piper|estelle|annuler]")
        sys.exit(2)
    sys.exit(installer())
