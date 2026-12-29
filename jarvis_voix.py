#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
jarvis_voix.py — Jarvis parle : le resume du matin et ses reponses Telegram arrivent aussi en message vocal.

LA DEMANDE (29/12/2026) : « C'est possible que Jarvis reponde en vocal », puis « Oui, construis les deux niveaux de voix ».

COMMENT CA MARCHE
  La voix se fabrique sur le VPS : aucun service payant, aucune cle, rien ne sort de la machine avant l'envoi a Telegram.
  Deux moteurs, chacun dans son propre Python (~/.jarvis_voix) : celui du bot n'est pas touche.
    - Estelle (Pocket TTS, de Kyutai) : la voix choisie le 29/12/2026 (« Je choisis la lettre B »), plus naturelle, plus lourde ;
    - Siwis (Piper) : la premiere voix, legere, gardee EN SECOURS. Elle parle des qu'Estelle ne peut pas (memoire, panne).
  Quand le service de fabrication est pose (jarvis_voix_moteur.py), tout le calcul se fait chez lui, sous son propre plafond
  de memoire : ni OpenJarvis ni le service de lecture ne portent ce poids. Sans lui, Piper est lance directement, comme avant.
  1. Resume du matin  : apres le message ecrit, jarvis_metiers envoie une version courte lue a voix haute.
  2. Reponses du chat : un petit bloc pose dans OpenJarvis lance ce fichier apres chaque reponse ecrite (commande
                        « repondre »), sans attendre : la reponse ecrite n'est jamais retardee, et une panne de la voix
                        ne se voit pas dans le chat.
  Le message ECRIT reste toujours : c'est lui qui fait foi pour les chiffres. La voix lit le texte tel quel ; elle ne
  corrige rien et n'ajoute rien.

CE QUE CE FICHIER NE FAIT PAS
  Il n'ecoute pas (pas de reconnaissance vocale), ne lit aucun message Telegram (un seul lecteur par jeton : c'est
  OpenJarvis), ne touche ni au bot ni a ses fichiers. Le jeton est lu dans ~/.openjarvis/service.env au moment d'envoyer,
  jamais affiche. Un vocal ne part que vers les conversations autorisees dans le reglage de Jarvis.

Interrupteurs (.env du bot) : JARVIS_VOIX=0 coupe tout ; JARVIS_VOIX_CHAT=0 ou JARVIS_VOIX_MATIN=0 coupe un niveau.

Usage :
  python3 jarvis_voix.py etat                 ou en est la voix
  python3 jarvis_voix.py dire « texte »       fabrique un vocal et l'envoie sur le Telegram de Jarvis
  python3 jarvis_voix.py repondre <chat>      (appele par OpenJarvis) lit le texte sur l'entree et l'envoie en vocal
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.request
import uuid

DOSSIER = os.path.dirname(os.path.abspath(__file__))
ETAT = os.path.join(DOSSIER, "jarvis_voix.json")
VOIX_DEFAUT = "fr_FR-siwis-medium"
MAX_CHAT = 900             # caracteres lus pour une reponse du chat (environ une minute)
MAX_MATIN = 1700           # caracteres lus pour le resume du matin (moins de deux minutes)
DELAI_SYNTHESE_S = 240
ATTENTE_VERROU_S = 180
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
SUITE = " La suite est dans le message écrit."
PORT_MOTEUR = 8019         # le service de fabrication n'ecoute que sur 127.0.0.1
DELAI_MOTEUR_S = 420
SERVICE_ABSENT = ("ConnectionRefusedError", "ConnectionResetError")
PLAFOND_MIN_MO = 600       # sans le service : aucune fabrication dans un groupe systemd plus petit que ca
DERNIER_MOTEUR = [""]      # le moteur qui a fabrique le dernier vocal de ce processus ("pocket", "piper" ou "")

# Mots que chaque moteur dit mal, ecrits comme ils se prononcent. Piper lit « bot » comme « beau » (ecoute du 29/12/2026).
PRONONCIATION = {
    "piper": {"bot": "botte", "bots": "bottes"},
    "pocket": {},
}
FEMININS = ("heure", "minute", "seconde", "position", "place", "fois", "crypto", "semaine", "journée", "action", "vente", "ouverture",
            "perte", "hausse", "baisse", "alerte", "annonce", "leçon", "erreur", "bougie", "fiche", "ligne", "note", "conversation")


# ------------------------------------------------------------------ reglages
def maison():
    return os.path.join(os.path.expanduser("~"), ".jarvis_voix")


def python_voix():
    return os.path.join(maison(), "venv", "bin", "python")


def _jm():
    import jarvis_metiers
    return jarvis_metiers


def etat():
    try:
        with open(ETAT, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _sauver(d):
    tmp = ETAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ETAT)


def _oui(cle):
    try:
        return _jm()._oui(cle)
    except Exception:
        return os.environ.get(cle, "1").strip() != "0"


def nom_voix():
    return str(etat().get("voix") or VOIX_DEFAUT)


def chemin_voix():
    return os.path.join(maison(), nom_voix() + ".onnx")


def moteur_choisi():
    """'pocket' (Estelle) ou 'piper' (Siwis) : le moteur demande en premier."""
    return "pocket" if str(etat().get("moteur") or "") == "pocket" else "piper"


def python_pocket():
    return os.path.join(maison(), "venv_pocket", "bin", "python")


def port_moteur():
    try:
        return int(os.environ.get("JARVIS_VOIX_PORT") or etat().get("port") or PORT_MOTEUR)
    except (TypeError, ValueError):
        return PORT_MOTEUR


def service_pose():
    """True si la fabrication passe par le service (jarvis_voix_moteur.py)."""
    return bool(etat().get("service"))


def actif(niveau=None):
    """True si la voix est posee (essai de fabrication reussi) et pas coupee. niveau : 'CHAT' ou 'MATIN'."""
    d = etat()
    if not d.get("pose") or d.get("coupe") or not _oui("JARVIS_VOIX"):
        return False
    return niveau is None or _oui("JARVIS_VOIX_" + niveau)


# ------------------------------------------------------------------ du texte ecrit au texte a dire
def _masquer(texte):
    try:
        return _jm().masquer(texte)
    except Exception:      # module absent : on retire au moins tout ce qui ressemble a une longue suite de signes
        return re.sub(r"[A-Za-z0-9_\-:]{28,}", " ", str(texte))


def _heure(m):
    h, mn = int(m.group(1)), m.group(2)
    return "%d heure%s%s" % (h, "s" if h > 1 else "", "" if mn in (None, "00") else " " + str(int(mn)))


def _date(m):
    j, mo = int(m.group(1)), int(m.group(2))
    if not (1 <= j <= 31 and 1 <= mo <= 12):
        return m.group(0)
    return "%s %s" % ("1er" if j == 1 else j, MOIS[mo - 1])


def _montant(m):
    entier, dec, unite = m.group(1), m.group(2), "euro" if m.group(3).upper() in ("EUR", "€", "EUROS", "EURO") else "dollar"
    pluriel = "s" if int(entier) >= 2 else ""
    if not dec or not dec.strip("0"):
        return "%s %s%s" % (entier, unite, pluriel)
    return "%s %s%s %s" % (entier, unite, pluriel, dec[:2].ljust(2, "0"))          # 1.02 EUR -> « 1 euro 02 »


def parler(texte, maxi=MAX_CHAT):
    """Le texte tel qu'il sera lu : sans mise en forme, sans adresse, sans jeton, nombres et unites ecrits pour l'oreille,
    coupe a une fin de phrase. Rend "" s'il ne reste rien a dire."""
    t = _masquer(str(texte or ""))
    t = re.sub(r"<think>.*?</think>", " ", t, flags=re.S | re.I)
    t = re.sub(r"```.*?```", " ", t, flags=re.S)                         # blocs de code : jamais lus
    t = re.sub(r"`([^`\n]*)`", r"\1", t)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)                     # liens : on garde le texte
    t = re.sub(r"\b(?:https?://|www\.)\S+", " ", t)
    t = re.sub(r"<[^>\n]{1,30}>", " ", t)
    t = re.sub(r"(?m)^\s*(?:[-*•]+|\d+[.)])\s+", "", t)                  # puces et numeros de liste
    t = re.sub(r"(?m)^\s*#+\s*", "", t)
    t = re.sub(r"(?m)([^\s.!?:;,])\s*$", r"\1.", t)                      # une ligne = une phrase
    t = t.replace("\n", " ")
    t = re.sub(r"[*#`~|\\<>{}\[\]^=]", " ", t).replace("_", " ")
    t = re.sub(r"[«»\"“”]", " ", t).replace("’", "'")
    t = re.sub(r"\s[—–]\s", ", ", t).replace("—", ", ").replace("–", ", ")
    t = re.sub(r"(\d)[\u202f\u00a0 ](\d{3})\b", r"\1\2", t)             # 1 000 -> 1000
    t = re.sub(r"\b(\d{1,2})/(\d{1,2})(?:/\d{2,4})?\b", _date, t)
    t = re.sub(r"\b(\d{1,2})[:hH](\d{2})\b", _heure, t)
    t = re.sub(r"\b(\d{1,2}) h (\d{2})\b", _heure, t)
    t = re.sub(r"\b(\d{1,3}) ?h\b(?! ?\d)", lambda m: "%s heure%s" % (m.group(1), "s" if int(m.group(1)) > 1 else ""), t)
    t = re.sub(r"\b(\d+) ?min\b", r"\1 minutes", t)
    t = re.sub(r"(?<![\w.,])\+ ?(?=\d)", "plus ", t)
    t = re.sub(r"(?<![\w.,])[-−] ?(?=\d)", "moins ", t)
    t = re.sub(r"(\d+)(?:[.,](\d+))? ?(EUR|€|euros?|USD|\$)(?![A-Za-z])", _montant, t, flags=re.I)
    t = re.sub(r"(\d+)[.,](\d+)", lambda m: "%s virgule %s" % (m.group(1), m.group(2).rstrip("0") or "0")
               if m.group(2).strip("0") else m.group(1), t)
    t = re.sub(r"(\d) ?%", r"\1 pour cent", t).replace("%", " pour cent")
    t = re.sub(r"\b[Nn]° ?(\d)", r"numéro \1", t).replace("&", " et ").replace("/", " ")
    t = "".join(c if (c.isalnum() or c in " .,;:!?'()-" or unicodedata.category(c).startswith("M")) else " " for c in t)
    t = re.sub(r"\(\s*\)", " ", t)
    t = re.sub(r"\s+([.,;:!?])", r"\1", t)
    t = re.sub(r"([.!?])(?:\s*[.,;:!?])+", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip(" ,;:-")
    if sum(1 for c in t if c.isalpha()) < 2:
        return ""
    if len(t) > maxi:
        coupe = max(t.rfind(". ", 0, maxi), t.rfind("! ", 0, maxi), t.rfind("? ", 0, maxi))
        t = (t[:coupe + 1] if coupe > maxi // 3 else t[:maxi].rsplit(" ", 1)[0] + ".") + SUITE
    return t


# ------------------------------------------------------------------ nombres en lettres et prononciation
_U = ("zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize")
_D = {20: "vingt", 30: "trente", 40: "quarante", 50: "cinquante", 60: "soixante"}


def _sous_cent(n, feminin=False):
    if n < 17:
        return "une" if (n == 1 and feminin) else _U[n]
    if n < 20:
        return "dix-" + _U[n - 10]
    if n < 70:
        d, u = n // 10 * 10, n % 10
        if u == 0:
            return _D[d]
        return _D[d] + (" et " + ("une" if feminin else "un") if u == 1 else "-" + _U[u])
    if n < 80:
        return "soixante et onze" if n == 71 else "soixante-" + _sous_cent(n - 60)
    return "quatre-vingts" if n == 80 else "quatre-vingt-" + _sous_cent(n - 80, feminin)


def _sous_mille(n, feminin=False):
    c, r = divmod(n, 100)
    if c == 0:
        return _sous_cent(r, feminin)
    tete = "cent" if c == 1 else _U[c] + " cent"
    return tete + ("s" if c > 1 else "") if r == 0 else tete + " " + _sous_cent(r, feminin)


def nombre_en_lettres(n, feminin=False):
    """Un entier ecrit en toutes lettres (« 1071 » -> « mille soixante et onze »). Au-dela de 999 milliards : chiffre par chiffre."""
    n = int(n)
    if n < 0:
        return "moins " + nombre_en_lettres(-n, feminin)
    if n >= 10 ** 12:
        return " ".join(_U[int(c)] for c in str(n))
    if n == 0:
        return "zéro"
    morceaux = []
    for valeur, nom in ((10 ** 9, "milliard"), (10 ** 6, "million")):
        q, n = divmod(n, valeur)
        if q:
            morceaux.append(_sous_mille(q) + " " + nom + ("s" if q > 1 else ""))
    q, n = divmod(n, 1000)
    if q:
        morceaux.append("mille" if q == 1 else re.sub(r"(cent|vingt)s$", r"\1", _sous_mille(q)) + " mille")
    if n:
        morceaux.append(_sous_mille(n, feminin))
    return " ".join(morceaux)


def _ordinal(n):
    if n == 1:
        return "premier"
    mot = nombre_en_lettres(n)
    mot = mot[:-1] if mot.endswith("e") else mot + "u" if mot.endswith("cinq") else mot[:-1] + "v" if mot.endswith("neuf") else mot
    return re.sub(r"s$", "", mot) + "ième" if not mot.endswith(("u", "v")) else mot + "ième"


def chiffres_en_lettres(texte):
    """Tous les nombres du texte en toutes lettres : certains moteurs (Pocket TTS) lisent mal les chiffres."""
    t = str(texte or "")
    t = re.sub(r"\b1(?:ère|ere|re)\b", "première", t)
    t = re.sub(r"\b(\d{1,4})(?:er|ème|eme|e)\b", lambda m: _ordinal(int(m.group(1))), t)

    def un(m):
        chiffres = m.group(0)
        if (len(chiffres) > 1 and chiffres[0] == "0") or len(chiffres) > 12:      # « 02 », numeros longs : chiffre par chiffre
            return " " + " ".join(_U[int(c)] for c in chiffres) + " "
        suite = t[m.end():m.end() + 16].lstrip().lower()
        return " " + nombre_en_lettres(int(chiffres), suite.startswith(FEMININS)) + " "

    t = re.sub(r"\d+", un, t)
    t = re.sub(r"\s+([.,;:!?)])", r"\1", t)
    t = re.sub(r"\(\s+", "(", t)
    return re.sub(r"\s+", " ", t).strip()


def pour_moteur(texte, moteur):
    """Le texte tel qu'il est donne a un moteur : mots ecrits comme ils se prononcent, nombres en lettres pour Pocket TTS."""
    t = str(texte or "")
    for mot, dit in (PRONONCIATION.get(moteur) or {}).items():
        t = re.sub(r"(?<![\w'-])%s(?![\w-])" % re.escape(mot), dit, t, flags=re.I)
    return chiffres_en_lettres(t) if moteur == "pocket" else t


def _rubrique(ligne):
    """True pour un titre de rubrique du resume (ecrit en capitales, avec ou sans precision entre parentheses)."""
    tete = ligne.split("(")[0].strip()
    return any(c.isalpha() for c in tete) and tete == tete.upper()


def resume_parle(texte_matin, maxi=MAX_MATIN):
    """Version courte du resume du matin pour l'oreille : la phrase de chaque rubrique et ses deux premieres lignes."""
    morceaux = []
    for k, bloc in enumerate(str(texte_matin or "").split("\n\n")):
        lignes = [x.strip() for x in bloc.splitlines() if x.strip()]
        if not lignes:
            continue
        if lignes[0].startswith("Bonjour"):             # la phrase d'accueil, sans l'explication technique qui la suit
            morceaux.append(lignes[0].split(" Les chiffres sont calcul")[0])
            continue
        if lignes[0].startswith("ESSAI DE POSE"):
            morceaux.append("Ceci est un essai.")
            continue
        titre, reste = lignes[0], lignes[1:]
        if titre.startswith("À FAIRE"):
            morceaux.append("Attention, une action est à faire : elle est dans le message écrit.")
            continue
        if titre.startswith("LE MOT DE JARVIS"):
            morceaux.append("Le mot de Jarvis. " + " ".join(reste))
            continue
        if not _rubrique(titre):                        # pas une rubrique : lu tel quel
            reste = lignes
        puces = 0
        for ligne in reste:
            if ligne.startswith("-"):
                puces += 1
                if puces > 2:
                    continue
            elif ligne.startswith("lecture de Jarvis"):
                continue
            morceaux.append(ligne)
    return parler("\n".join(morceaux), maxi)


# ------------------------------------------------------------------ fabrication du son
def _lancer(commande, entree=None, delai=DELAI_SYNTHESE_S):
    try:
        r = subprocess.run(commande, input=entree, capture_output=True, timeout=delai)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _encoder(wav, ogg):
    """WAV -> OGG/Opus (le format des messages vocaux de Telegram). ffmpeg s'il est la, sinon la bibliotheque du Python de la voix."""
    if shutil.which("ffmpeg") and _lancer(["ffmpeg", "-loglevel", "error", "-y", "-i", wav, "-c:a", "libopus", "-b:a", "32k", "-ac", "1", ogg], delai=120):
        return True
    return _lancer([python_voix(), os.path.abspath(__file__), "encoder", wav, ogg], delai=120)


def _encoder_ici(wav, ogg):
    """Execute par le Python de la voix : reechantillonne a 24 000 Hz (Opus n'accepte pas 22 050) et ecrit l'OGG/Opus."""
    import numpy as np
    import soundfile as sf
    d, sr = sf.read(wav, dtype="float32")
    if getattr(d, "ndim", 1) > 1:
        d = d.mean(axis=1)
    if sr != 24000:
        d = np.interp(np.arange(0, len(d), sr / 24000.0), np.arange(len(d)), d).astype("float32")
    sf.write(ogg, d, 24000, format="OGG", subtype="OPUS")
    return 0


def fabriquer_piper(texte, dossier=None):
    """Chemin d'un fichier OGG/Opus qui dit `texte` avec Piper, ou None. L'appelant efface le fichier (et son dossier s'il est temporaire)."""
    if not texte or not os.path.exists(python_voix()) or not os.path.exists(chemin_voix()):
        return None
    cree = dossier is None
    dossier = dossier or tempfile.mkdtemp(prefix="jarvis_voix_")
    wav, ogg = os.path.join(dossier, "voix.wav"), os.path.join(dossier, "voix.ogg")
    ok = False
    dit = pour_moteur(texte, "piper")
    for module in ("piper", "piper_tts"):            # le paquet a change de nom d'une version a l'autre
        if _lancer([python_voix(), "-W", "ignore", "-m", module, "-m", chemin_voix(), "-f", wav], entree=dit.encode("utf-8")):
            ok = os.path.exists(wav) and os.path.getsize(wav) > 2000
            if ok:
                break
    ok = ok and _encoder(wav, ogg) and os.path.exists(ogg) and os.path.getsize(ogg) >= 500
    try:
        os.remove(wav)
    except OSError:
        pass
    if not ok:
        if cree:
            shutil.rmtree(dossier, ignore_errors=True)
        return None
    return ogg


def demander_au_service(texte, delai=DELAI_MOTEUR_S, ouvrir=None):
    """(octets OGG/Opus, moteur) fabriques par le service local, ou (None, raison). Ne leve jamais."""
    try:
        req = urllib.request.Request("http://127.0.0.1:%d/dire" % port_moteur(), data=json.dumps({"texte": texte}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with (ouvrir or urllib.request.urlopen)(req, timeout=delai) as r:
            son = r.read()
            moteur = str(r.headers.get("X-Moteur") or "")
        if son[:4] != b"OggS" or len(son) < 500:
            return None, "reponse inattendue du service"
        return son, moteur
    except Exception as e:
        cause = getattr(e, "reason", None)           # urllib enveloppe le refus de connexion dans URLError
        return None, type(cause).__name__ if isinstance(cause, Exception) else type(e).__name__


def plafond_memoire_mo(lire=None):
    """Plafond de memoire (Mo) du groupe systemd dans lequel tourne ce processus, ou None s'il n'y en a pas."""
    def _lire(chemin):
        with open(chemin, encoding="utf-8") as f:
            return f.read()
    lire = lire or _lire
    try:
        groupe = [x.split("::", 1)[1].strip() for x in lire("/proc/self/cgroup").splitlines() if x.startswith("0::")][0]
    except Exception:
        return None
    plus_bas = None
    while groupe and groupe != "/":
        try:
            v = lire("/sys/fs/cgroup" + groupe + "/memory.max").strip()
            if v.isdigit():
                plus_bas = int(v) // 1048576 if plus_bas is None else min(plus_bas, int(v) // 1048576)
        except Exception:
            pass
        groupe = groupe.rsplit("/", 1)[0]
    return plus_bas


def _piper_sur_place(texte, dossier):
    """Piper dans ce processus, sauf si son groupe systemd est trop petit pour lui (ex. le service de lecture, 300 Mo)."""
    plafond = plafond_memoire_mo()
    if plafond is not None and plafond < PLAFOND_MIN_MO:
        DERNIER_MOTEUR[0] = "plafond"
        return None
    ogg = fabriquer_piper(texte, dossier)
    DERNIER_MOTEUR[0] = "piper" if ogg else ""
    return ogg


def fabriquer(texte, dossier=None):
    """Chemin d'un fichier OGG/Opus qui dit `texte`, ou None. L'appelant efface le fichier (et son dossier s'il est temporaire).
    Avec le service de fabrication : c'est lui qui calcule (Estelle, sinon Piper). Sans lui, ou s'il ne repond pas du tout :
    Piper, ici meme, quand la memoire accordee a ce processus le permet."""
    DERNIER_MOTEUR[0] = ""
    if not texte:
        return None
    if not service_pose():
        return _piper_sur_place(texte, dossier)
    son, moteur = demander_au_service(texte)
    if not son:
        if moteur in SERVICE_ABSENT:                 # personne sur le port : le service est arrete. Un refus (503) ou une lenteur ne passent pas ici.
            return _piper_sur_place(texte, dossier)
        return None
    cree = dossier is None
    dossier = dossier or tempfile.mkdtemp(prefix="jarvis_voix_")
    ogg = os.path.join(dossier, "voix.ogg")
    try:
        with open(ogg, "wb") as f:
            f.write(son)
    except OSError:
        if cree:
            shutil.rmtree(dossier, ignore_errors=True)
        return None
    DERNIER_MOTEUR[0] = moteur
    return ogg


# ------------------------------------------------------------------ envoi a Telegram
def corps_multipart(champs, nom_fichier, contenu):
    """(corps, en-tete Content-Type) d'un envoi de fichier."""
    borne = "----jarvisvoix" + uuid.uuid4().hex
    b = b""
    for cle, valeur in champs.items():
        b += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (borne, cle, valeur)).encode("utf-8")
    b += ("--%s\r\nContent-Disposition: form-data; name=\"voice\"; filename=\"%s\"\r\nContent-Type: audio/ogg\r\n\r\n" % (borne, nom_fichier)).encode("utf-8")
    b += contenu + ("\r\n--%s--\r\n" % borne).encode("utf-8")
    return b, "multipart/form-data; boundary=" + borne


def _poster_fichier(url, corps, type_contenu, delai=60):
    req = urllib.request.Request(url, data=corps, headers={"Content-Type": type_contenu})
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _cibles(chats=None):
    """(jeton, conversations) : seulement des conversations autorisees dans le reglage de Jarvis."""
    jeton, autorises = _jm()._telegram()
    return jeton, [str(c) for c in (autorises if chats is None else chats) if str(c) in autorises]


def envoyer_vocal(ogg, chats=None, poster=None):
    """True si le vocal est parti vers toutes les conversations demandees (toujours parmi les conversations autorisees)."""
    jeton, cibles = _cibles(chats)
    if not jeton or not cibles:
        return False
    try:
        with open(ogg, "rb") as f:
            son = f.read()
    except OSError:
        return False
    import jarvis_lecteur as jl
    base = str(jl._reglage_env("JARVIS_TELEGRAM_API", "https://api.telegram.org")).rstrip("/")
    ok = True
    for chat in cibles:
        try:
            corps, type_contenu = corps_multipart({"chat_id": chat}, "jarvis.ogg", son)
            d = (poster or _poster_fichier)(base + "/bot" + jeton + "/sendVoice", corps, type_contenu)
            ok = ok and bool(d.get("ok"))
        except Exception:
            ok = False
    return ok


class _Verrou:
    """Une seule fabrication a la fois (le processeur est partage avec le modele local). Abandon apres ATTENTE_VERROU_S."""

    def __init__(self, attente=ATTENTE_VERROU_S):
        self.attente, self.f = attente, None

    def __enter__(self):
        try:
            import fcntl
            os.makedirs(maison(), exist_ok=True)
            self.f = open(os.path.join(maison(), "verrou"), "w")
            fin = time.time() + self.attente
            while True:
                try:
                    fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return True
                except OSError:
                    if time.time() >= fin:
                        self.f.close()
                        self.f = None
                        return False
                    time.sleep(1)
        except Exception:
            return True

    def __exit__(self, *a):
        try:
            if self.f:
                self.f.close()
        except Exception:
            pass


def dire(texte_a_dire, chats=None, poster=None, fabrique=None, attente=ATTENTE_VERROU_S):
    """Fabrique et envoie un vocal. Rend 'envoye', 'rien a dire', 'refuse' (conversation non autorisee ou Telegram pas
    branche), 'occupe', 'fabrication ratee' ou 'envoi rate'. Ne leve jamais."""
    try:
        if not texte_a_dire:
            return "rien a dire"
        if not all(_cibles(chats)):                     # controle avant de fabriquer : rien n'est calcule pour un inconnu
            return "refuse"
        with _Verrou(attente) as libre:
            if not libre:
                return "occupe"
            ogg = (fabrique or fabriquer)(texte_a_dire)
        if not ogg:
            return "fabrication ratee"
        try:
            return "envoye" if envoyer_vocal(ogg, chats, poster) else "envoi rate"
        finally:
            if os.path.basename(os.path.dirname(ogg)).startswith("jarvis_voix_"):     # dossier temporaire cree par fabriquer()
                shutil.rmtree(os.path.dirname(ogg), ignore_errors=True)
    except Exception:
        return "erreur"


def _noter(quoi, resultat):
    try:
        d = etat()
        d["dernier"] = {"quoi": quoi, "resultat": resultat, "t": time.time(), "moteur": DERNIER_MOTEUR[0] if resultat == "envoye" or DERNIER_MOTEUR[0] == "plafond" else ""}
        d["compte"] = dict(d.get("compte") or {}, **{resultat: int((d.get("compte") or {}).get(resultat) or 0) + 1})
        _sauver(d)
    except Exception:
        pass


def repondre(chat, contenu, **kw):
    """Appele par OpenJarvis apres chaque reponse ecrite. Rend le resultat ; ne leve jamais."""
    try:
        if not actif("CHAT"):
            return "coupe"
        r = dire(parler(contenu, MAX_CHAT), [str(chat)], **kw)
    except Exception:
        r = "erreur"
    _noter("chat", r)
    return r


def dire_matin(texte_matin, **kw):
    """Appele par jarvis_metiers apres l'envoi du resume ecrit. Rend le resultat ; ne leve jamais."""
    try:
        if not actif("MATIN"):
            return "coupe"
        r = dire(resume_parle(texte_matin), None, **kw)
    except Exception:
        r = "erreur"
    _noter("matin", r)
    return r


# ------------------------------------------------------------------ commandes
def texte_etat(maintenant=None):
    maintenant = time.time() if maintenant is None else maintenant
    d = etat()
    der = d.get("dernier") or {}
    try:
        branche = all(_jm()._telegram())
    except Exception:
        branche = False
    return "\n".join([
        "Voix de Jarvis : " + ("posee" if d.get("pose") else "PAS posee") + (", COUPEE" if d.get("coupe") or not _oui("JARVIS_VOIX") else "") + ".",
        "Voix demandee : " + ("Estelle (Pocket TTS), Piper en secours" if moteur_choisi() == "pocket" else "Siwis (Piper)") + ".",
        "Estelle : " + ("installee" if os.path.exists(python_pocket()) else "pas installee") + ". Piper : %s (%s), Python %s." % (
            nom_voix(), "fichier present" if os.path.exists(chemin_voix()) else "FICHIER ABSENT", "present" if os.path.exists(python_voix()) else "ABSENT"),
        "Fabrication : " + ("par le service jarvis_voix_moteur (port %d)" % port_moteur() if service_pose() else "directe, sans service (Piper seulement)") + ".",
        "Resume du matin en vocal : " + ("oui" if actif("MATIN") else "non") + ". Reponses du chat en vocal : " + ("oui" if actif("CHAT") else "non") + ".",
        "Telegram de Jarvis : " + ("branche" if branche else "pas branche, aucun vocal ne peut partir") + ".",
        "Dernier vocal : " + (("%s, %s%s, il y a %d min" % (der.get("quoi"), der.get("resultat"), {"pocket": " par Estelle", "piper": " par Piper", "plafond": " (memoire du service appelant trop petite, service de fabrication absent)"}.get(der.get("moteur"), ""),
                                                           max(0, int(maintenant - float(der.get("t") or 0)) // 60))) if der else "aucun") + ".",
        "Compte : " + (", ".join("%s %d" % kv for kv in sorted((d.get("compte") or {}).items())) or "rien") + "."])


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "etat"
    if cmd == "encoder" and len(argv) == 4:
        return _encoder_ici(argv[2], argv[3])
    if cmd == "repondre" and len(argv) == 3:
        contenu = sys.stdin.buffer.read(200_000).decode("utf-8", "replace")
        repondre(argv[2], contenu)
        return 0
    if cmd == "dire":
        texte = " ".join(argv[2:]) or sys.stdin.read()
        r = dire(parler(texte, MAX_MATIN)) if etat().get("pose") else "voix pas posee"
        _noter("essai", r)
        print("JARVIS_VOIX : " + r + ".")
        return 0 if r == "envoye" else 1
    if cmd == "etat":
        print(texte_etat())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
