#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tampon_telegram.py — recevoir un fichier envoye au bot Telegram et lui poser un tampon de date.

Branche dans chat_naturel.py par un seul appel : traiter(message, envoyer, jeton_du_bot). Renvoie True quand le
message concernait le tampon (le chat ne s'en occupe alors pas), False sinon.

Regles :
  - seul un FICHIER (document Telegram) est accepte : une photo ou une video envoyee normalement est recompressee par
    Telegram, son empreinte ne serait plus celle de l'original ;
  - rien n'est depense sans le mot "tampon" (en legende du fichier, ou en reponse apres l'envoi) : chaque tampon
    detruit definitivement 1 jeton ;
  - "verifier" ne depense jamais rien ; "tampons" liste les tampons poses ;
  - au plus TAMPON_MAX_JOUR tampons par 24 heures (10 par defaut), 20 Mo par fichier (limite de Telegram pour les bots).

La depense elle-meme passe par crypto_perso/creer_jeton.sh (qui ne montre jamais la cle). Bibliotheque standard seule.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(ICI, "creer_jeton.sh")
TAILLE_MAX = 20 * 1024 * 1024         # limite de telechargement de Telegram pour les bots
DELAI_ATTENTE = 3600                  # un fichier recu attend "tampon" ou "verifier" pendant une heure
DISQUE_MINIMUM_MO = 200
MOTS_TAMPON = ("tampon", "tamponner", "tamponne")
MOTS_VERIFIER = ("verifier", "verifie")
AUTRES_MEDIAS = ("photo", "video", "animation", "audio", "voice", "video_note")
_verrou = threading.Lock()

AIDE = ("Tampon de date : envoie-moi un fichier (trombone, puis Fichier, puis Photo ou video), pas une photo normale : Telegram "
        "recompresse les photos et l'empreinte ne serait plus celle de ton original.\n\n"
        "Ensuite reponds :\n"
        "tampon  -> pose le tampon (1 jeton detruit definitivement)\n"
        "tampon Mon titre  -> pareil, avec un titre sur le certificat\n"
        "verifier  -> verifie un tampon existant, sans rien depenser\n"
        "tampons  -> liste les tampons poses\n"
        "guichet  -> bilan des ventes et de l'objectif")


def donnees():
    return os.environ.get("JETON_DOSSIER") or os.path.join(ICI, "donnees")


def reseau():
    return "essai" if os.environ.get("TAMPON_RESEAU") == "essai" else "reel"


def symbole():
    """Le jeton qui sert de tampon : TAMPON_SYMBOLE, sinon le dernier jeton cree sur ce reseau."""
    choisi = os.environ.get("TAMPON_SYMBOLE")
    if choisi:
        return choisi
    dernier = None
    for ligne in _lire_lignes(os.path.join(donnees(), "jetons.jsonl")):
        if ligne.get("reseau") == reseau() and ligne.get("symbole"):
            dernier = ligne["symbole"]
    return dernier


def _lire_lignes(chemin):
    lignes = []
    try:
        with open(chemin, encoding="utf-8") as f:
            for ligne in f:
                try:
                    lignes.append(json.loads(ligne))
                except ValueError:
                    continue
    except OSError:
        pass
    return lignes


def tampons_du_jour(maintenant=None):
    """Nombre de tampons poses sur ce reseau depuis 24 heures."""
    maintenant = maintenant or time.time()
    return sum(1 for t in _lire_lignes(os.path.join(donnees(), "tampons.jsonl"))
               if t.get("reseau") == reseau() and (t.get("date") or maintenant) > maintenant - 86400)


def maximum_par_jour():
    try:
        return max(0, int(os.environ.get("TAMPON_MAX_JOUR", "10")))
    except ValueError:
        return 10


def lire_demande(texte):
    """Le premier mot dit quoi faire : ("tamponner", titre), ("verifier", reference), ("tampons", ""), ou (None, "")."""
    texte = (texte or "").strip()
    if not texte:
        return None, ""
    mots = texte.split(None, 1)
    premier = "".join(c for c in unicodedata.normalize("NFD", mots[0].lower()) if unicodedata.category(c) != "Mn")
    premier = premier.strip(".,;:!?")
    reste = mots[1].strip() if len(mots) > 1 else ""
    if premier in MOTS_TAMPON:
        return "tamponner", reste
    if premier in MOTS_VERIFIER and (not reste or re.match(r"^[1-9A-HJ-NP-Za-km-z]{80,90}$", reste)):
        return "verifier", reste
    if premier == "tampons" and not reste:
        return "tampons", ""
    if premier == "guichet" and not reste:
        return "guichet", ""
    return None, ""


def nom_propre(nom):
    """Un nom de fichier sans chemin ni caractere dangereux."""
    nom = os.path.basename((nom or "").replace("\\", "/")).strip()
    nom = re.sub(r"[^\w.\- ()]", "_", nom).lstrip(".")[:80]
    return nom or "fichier"


def telecharger_telegram(jeton_bot, identifiant, destination, maximum=TAILLE_MAX):
    """Telecharge un fichier recu par le bot. Renvoie (empreinte, taille). Ne met jamais le jeton du bot dans une erreur."""
    try:
        with urllib.request.urlopen("https://api.telegram.org/bot%s/getFile?%s"
                                    % (jeton_bot, urllib.parse.urlencode({"file_id": identifiant})), timeout=20) as r:
            chemin = (json.loads(r.read().decode()).get("result") or {}).get("file_path")
        if not chemin:
            raise ValueError("chemin absent")
        h, taille = hashlib.sha256(), 0
        with urllib.request.urlopen("https://api.telegram.org/file/bot%s/%s" % (jeton_bot, urllib.parse.quote(chemin)),
                                    timeout=120) as r, open(destination, "wb") as f:
            for bloc in iter(lambda: r.read(1024 * 1024), b""):
                taille += len(bloc)
                if taille > maximum:
                    raise ValueError("trop gros")
                h.update(bloc)
                f.write(bloc)
        return h.hexdigest(), taille
    except Exception as ex:
        try:
            os.remove(destination)
        except OSError:
            pass
        raise RuntimeError("telechargement impossible (%s)" % type(ex).__name__)


def _attente():
    return os.path.join(donnees(), "tampon_attente.json")


def lire_attente(maintenant=None):
    """Le dernier fichier recu qui attend une decision (moins d'une heure), ou None."""
    try:
        with open(_attente(), encoding="utf-8") as f:
            a = json.load(f)
    except (OSError, ValueError):
        return None
    if (maintenant or time.time()) - a.get("quand", 0) > DELAI_ATTENTE or not os.path.isfile(a.get("chemin", "")):
        return None
    return a


def _oublier_attente():
    try:
        os.remove(_attente())
    except OSError:
        pass


def _script(*arguments, delai=240):
    """Lance creer_jeton.sh. Renvoie (code, sortie) ; code None si le delai est depasse."""
    env = dict(os.environ, TAMPON_TELEGRAM="non")
    try:
        r = subprocess.run(["bash", SCRIPT] + list(arguments), capture_output=True, text=True, timeout=delai, env=env)
        return r.returncode, (r.stdout or "").strip() or (r.stderr or "").strip()[-300:]
    except subprocess.TimeoutExpired:
        return None, ""
    except Exception as ex:
        return 1, "ARRET : %s" % type(ex).__name__


def _en_fond(travail, fond):
    if fond:
        threading.Thread(target=travail, daemon=True).start()
    else:
        travail()


def poser(chemin, titre, envoyer, fond=True):
    """Pose le tampon sur un fichier deja recu. Un seul a la fois. Renvoie False si rien n'a ete lance."""
    jeton = symbole()
    if not jeton:
        envoyer("Aucun jeton n'est cree sur le reseau %s : pas de tampon possible." % reseau())
        return False
    if tampons_du_jour() >= maximum_par_jour():
        envoyer("Limite atteinte : %d tampons en 24 heures. Rien n'est depense. Reessaie demain." % maximum_par_jour())
        return False
    envoyer("Je m'occupe du tampon : 1 %s sera depense, sauf si ce fichier a deja le sien. Reponse dans une minute "
            "au plus." % jeton)

    def travail():
        with _verrou:
            code, sortie = _script("tamponner", reseau(), jeton, chemin, titre or "")
        if code is None:
            envoyer("Le reseau n'a pas repondu a temps. Attends deux minutes, puis renvoie le fichier avec la legende "
                    "tampon : si le tampon est deja passe, je le retrouve sur le reseau et rien n'est paye deux fois.")
        else:
            envoyer(sortie[:3900] or "Pas de reponse du tampon.")
    _en_fond(travail, fond)
    return True


def controler(chemin, reference, envoyer, fond=True):
    """Verifie un tampon : lecture seule, rien n'est depense."""
    def travail():
        code, sortie = _script("verifier", reseau(), chemin, *([reference] if reference else []), delai=90)
        if code is None:
            envoyer("Le reseau n'a pas repondu a temps. Reessaie dans une minute.")
        else:
            if "AUCUN_TAMPON_CONNU" in sortie:                       # la derniere ligne du script parle de "commande"
                sortie = "\n".join(sortie.splitlines()[:2]) + ("\nReponds tampon pour lui en poser un, ou verifier suivi "
                                                               "de la reference d'un certificat.")
            envoyer(sortie[:3900] or "Pas de reponse de la verification.")
    _en_fond(travail, fond)


def bilan_guichet():
    """Le bilan des ventes du guichet (crypto_perso/guichet.py) : lecture seule, rien n'est depense."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("guichet", os.path.join(ICI, "guichet.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.bilan_ventes()
    except Exception as ex:
        return "Guichet indisponible (%s)." % type(ex).__name__


def recevoir(document, legende, envoyer, jeton_bot, telecharger=None, fond=True):
    """Un fichier arrive : on le range, puis on tamponne, on verifie, ou on attend la decision."""
    taille_annoncee = int(document.get("file_size") or 0)
    if taille_annoncee > TAILLE_MAX:
        envoyer("Fichier trop gros pour Telegram : %.1f Mo, la limite des bots est de 20 Mo. Rien n'est depense."
                % (taille_annoncee / 1e6))
        return
    dossier = os.path.join(donnees(), "recus")
    os.makedirs(dossier, exist_ok=True)
    if shutil.disk_usage(dossier).free < DISQUE_MINIMUM_MO * 1024 * 1024:
        envoyer("Le disque du VPS est presque plein : fichier refuse, rien n'est depense.")
        return
    provisoire = os.path.join(dossier, "arrivee_%d_%d.tmp" % (os.getpid(), threading.get_ident()))
    try:
        empreinte, taille = (telecharger or telecharger_telegram)(jeton_bot, document.get("file_id", ""), provisoire)
    except Exception:
        envoyer("Fichier recu mais telechargement impossible. Rien n'est depense. Renvoie-le dans un instant.")
        return
    if taille == 0:
        os.remove(provisoire)
        envoyer("Ce fichier est vide : rien a tamponner.")
        return
    nom = nom_propre(document.get("file_name"))
    rangement = os.path.join(dossier, empreinte[:16])
    os.makedirs(rangement, exist_ok=True)
    chemin = os.path.join(rangement, nom)
    os.replace(provisoire, chemin)
    with open(_attente(), "w", encoding="utf-8") as f:
        json.dump({"chemin": chemin, "nom": nom, "taille": taille, "empreinte": empreinte, "quand": time.time()}, f)
    demande, reste = lire_demande(legende)
    connu = any(t.get("reseau") == reseau() and t.get("empreinte") == empreinte
                for t in _lire_lignes(os.path.join(donnees(), "tampons.jsonl")))
    if demande == "verifier" or (connu and demande != "tamponner"):
        controler(chemin, reste if demande == "verifier" else "", envoyer, fond)
        return
    if demande == "tamponner":
        if poser(chemin, reste, envoyer, fond):
            _oublier_attente()
        return
    envoyer("Fichier recu : %s (%d octets)\nEmpreinte : %s\n\nRien n'est depense pour l'instant. Reponds :\n"
            "tampon  -> pose le tampon de date (1 %s detruit definitivement)\n"
            "tampon Mon titre  -> pareil, avec un titre\n"
            "verifier  -> cherche un tampon existant, sans rien depenser\n\n"
            "Sans reponse d'ici une heure, je l'oublie." % (nom, taille, empreinte, symbole() or "jeton"))


def traiter(message, envoyer, jeton_bot, telecharger=None, fond=True):
    """Point d'entree appele par le chat pour chaque message. True = le message concernait le tampon."""
    if not isinstance(message, dict):
        return False
    legende = message.get("caption") or ""
    if isinstance(message.get("document"), dict) and not message.get("animation"):
        recevoir(message["document"], legende, envoyer, jeton_bot, telecharger, fond)
        return True
    if any(m in message for m in AUTRES_MEDIAS):
        if lire_demande(legende)[0] in ("tamponner", "verifier"):
            envoyer("Je ne tamponne pas une photo ou une video envoyee normalement : Telegram la recompresse, "
                    "l'empreinte ne serait plus celle de ton original. Renvoie-la en tant que fichier "
                    "(trombone, puis Fichier, puis Photo ou video). Rien n'est depense.")
            return True
        return False
    demande, reste = lire_demande(message.get("text"))
    if demande == "tampons":
        code, sortie = _script("tampons", delai=30)
        envoyer(sortie[:3900] or "Aucun tampon pose pour l'instant.")
        return True
    if demande == "guichet":
        envoyer(bilan_guichet())
        return True
    if demande is None:
        return False
    attente = lire_attente()
    if not attente:
        envoyer(AIDE)
        return True
    if demande == "tamponner":
        if poser(attente["chemin"], reste, envoyer, fond):
            _oublier_attente()
    else:
        controler(attente["chemin"], reste, envoyer, fond)
    return True
