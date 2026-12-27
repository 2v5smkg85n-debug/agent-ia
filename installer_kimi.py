#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
installer_kimi.py — branche Kimi K3.1 Pro comme analyste du cerveau du bot a blanc (27/12/2026).

LA DEMANDE (27/12/2026) : « Kimi K3.1 Pro je le veux trouve moi une solution ».
  Kimi K3.1 Pro est le plus fort des modeles dont les poids sont publies, mais ces poids pesent 1,56 To : il ne tient
  pas sur le VPS. La solution retenue : NVIDIA le sert par une adresse compatible OpenAI, sans paiement, avec une cle de
  compte (verifie le 27/12/2026 : l'adresse liste bien moonshotai/kimi-k3.1-pro et refuse un appel sans cle).

CE QUE POSE CE SCRIPT
  llm_router.py : un fournisseur de plus, « nvidia », essaye en premier pour le role « decision » (l'analyste du
                  cerveau) et pour lui seul. Sans cle NVIDIA_KEY dans .env, il est saute : rien ne change.
  .env          : rien a la pose. La commande « cle » y range NVIDIA_KEY, saisie masquee, jamais affichee.

CE QUI NE CHANGE PAS
  L'avocat du diable garde un autre modele (il n'utilise jamais NVIDIA). Le chat garde ses fournisseurs. La presélection
  chiffree, la porte, le seuil de confiance, la garde de baisse et tous les filtres restent ceux d'avant : seul change
  le modele qui redige l'analyse. Limite atteinte, panne ou cle refusee -> le routeur passe au fournisseur suivant
  (Groq, OpenRouter...), comme avant.

Usage :
  python3 installer_kimi.py            pose (ne fait rien si c'est deja pose)
  python3 installer_kimi.py cle        demande la cle NVIDIA (saisie masquee), la range dans .env, puis lance l'essai
  python3 installer_kimi.py essai      un appel reel a Kimi K3.1 Pro, pour voir s'il repond (75 s au plus)
  python3 installer_kimi.py essai long le meme essai en attendant jusqu'a 5 minutes (file d'attente gratuite de NVIDIA)
  python3 installer_kimi.py source openrouter   Kimi par OpenRouter (payant, credit du compte) ; source gratuit = retour
  python3 installer_kimi.py modele glm  remplace Kimi par GLM 5.3 (gratuit, par OpenRouter) ; modele kimi = retour a Kimi
  python3 installer_kimi.py etat       ce qui est pose, si la cle est la, les appels du jour, les derniers analystes
  python3 installer_kimi.py partout    Kimi passe aussi en premier pour le chat Telegram (analyste + chat)
  python3 installer_kimi.py analyste   retour au reglage de depart : l'analyste seulement
  python3 installer_kimi.py roles X    X = aucun (coupe sans rien retirer) ou une liste parmi decision,critique,leger,chat
  python3 installer_kimi.py carnet     ce que Kimi a repondu, garde sur le disque du bot (kimi_carnet.jsonl)
  python3 installer_kimi.py annuler    retire les blocs (la ligne NVIDIA_KEY reste dans .env, sans effet)
Options : SANS_REDEMARRAGE=1, CIBLE=<dossier du bot>, ATTENTE_S=<secondes apres relance>.

LE CARNET (demande du 27/12/2026 : « cloner le maximum de ce que Kimi propose sur mon VPS »)
  Le modele ne peut pas etre copie (la plus petite version complete demande pres de 600 Go de memoire). Ce qui peut
  rester sur le VPS, c'est ce qu'il produit : chaque question posee a Kimi et sa reponse sont recopiees dans
  kimi_carnet.jsonl (20 Mo au plus, un ancien fichier garde). Rien n'y est relu par le bot : c'est une archive.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
ROUTEUR_PY = os.path.join(RACINE, "llm_router.py")
ENV = os.path.join(RACINE, ".env")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "kimi")
SERVICES = ("paper_trading.service", "chat_naturel.service")
BOT = SERVICES[0]
CLE_ENV = "NVIDIA_KEY"

# ------------------------------------------------------------------ llm_router.py
K1_ANCIEN = r'''def cle_gemini():
    return _cle("GEMINI_KEY", "GEMINI_API_KEY")
'''
K1_NOUVEAU = K1_ANCIEN + r'''

# ------------------------------------------------------------------ NVIDIA : Kimi K3.1 Pro (27/12/2026)
# Demande du 27/12/2026 : « Kimi K3.1 Pro je le veux ». Ses poids pesent 1,56 To : il ne tient pas sur le VPS. NVIDIA le
# sert par une adresse compatible OpenAI, sans paiement, avec une cle de compte (NVIDIA_KEY dans .env). Sans cle, ce
# fournisseur est saute et rien ne change. Il ne passe en premier que pour le role « decision » (l'analyste du cerveau) :
# l'avocat du diable garde un autre modele, le chat ses fournisseurs. Limite, panne ou cle refusee -> fournisseur suivant.
#   NVIDIA_MODEL             modele demande (defaut moonshotai/kimi-k3.1-pro)
#   NVIDIA_ROLES             roles ou il passe en premier (defaut decision ; « aucun » = coupe sans rien retirer)
#   NVIDIA_CARNET            1 (defaut) : chaque question posee a Kimi et sa reponse sont recopiees sur le disque du bot
#                            (kimi_carnet.jsonl) ; 0 = coupe. NVIDIA_CARNET_MO : taille maximale en Mo (defaut 20)
#   NVIDIA_REASONING_EFFORT  reflexion demandee : low (defaut) | none | high | max ; « sans » = ne pas envoyer ce reglage
#   NVIDIA_MARGE_REFLEXION   tokens ajoutes pour la reflexion (defaut 1500) ; NVIDIA_TIMEOUT en secondes (defaut 75)
#   NVIDIA_RPM / NVIDIA_RPD  appels par minute / par jour que le routeur s'autorise (defaut 30 / 1000)
def _entier_env(nom, defaut):
    try:
        return int(str(_lire_env(nom, str(defaut))).strip())
    except Exception:
        return defaut


NVIDIA_URL = (_lire_env("NVIDIA_URL", "") or "https://integrate.api.nvidia.com/v1/chat/completions").strip()
NVIDIA_MODELE = (_lire_env("NVIDIA_MODEL", "") or "moonshotai/kimi-k3.1-pro").strip()
NVIDIA_EFFORT = (_lire_env("NVIDIA_REASONING_EFFORT", "low") or "low").strip().lower()
NVIDIA_MARGE = _entier_env("NVIDIA_MARGE_REFLEXION", 1500)
NVIDIA_DELAI = _entier_env("NVIDIA_TIMEOUT", 75)
NVIDIA_ROLES = [r.strip() for r in (_lire_env("NVIDIA_ROLES", "decision") or "decision").split(",") if r.strip() in ORDRE]
LIMITES["nvidia"] = (_entier_env("NVIDIA_RPM", 30), _entier_env("NVIDIA_RPD", 1000), None)
for _r in NVIDIA_ROLES:
    ORDRE[_r] = ["nvidia"] + [x for x in ORDRE[_r] if x != "nvidia"]


NVIDIA_CARNET = (_lire_env("NVIDIA_CARNET", "1") or "1").strip() != "0"
NVIDIA_CARNET_MO = _entier_env("NVIDIA_CARNET_MO", 20)


def cle_nvidia():
    return _cle("NVIDIA_KEY", "NVIDIA_API_KEY")


def _carnet_kimi(role, prompt, reponse, tokens):
    """Recopie sur le disque du bot la question posee a Kimi et sa reponse : ce que Kimi a dit reste sur le VPS meme si
    l'acces de NVIDIA s'arrete. Le fichier tourne quand il depasse NVIDIA_CARNET_MO (un seul ancien garde). Ne leve jamais."""
    if not NVIDIA_CARNET:
        return
    try:
        chemin = os.path.join(DOSSIER, "kimi_carnet.jsonl")
        if os.path.isfile(chemin) and os.path.getsize(chemin) > NVIDIA_CARNET_MO * 1000000:
            os.replace(chemin, chemin + ".1")
        with open(chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": int(time.time()), "modele": NVIDIA_MODELE, "role": role, "question": prompt,
                                "reponse": reponse, "tokens": tokens}, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _sans_reflexion_ecrite(texte):
    """Retire un bloc <think>...</think> que certains points d'acces laissent au debut de la reponse."""
    return re.sub(r"<think>.*?</think>", "", texte or "", flags=re.DOTALL).strip()


def _nvidia(prompt, json_mode, temperature, max_tokens, role=None):
    cle = cle_nvidia()
    if not cle:
        raise RuntimeError("pas de cle NVIDIA_KEY")
    mt = max_tokens + NVIDIA_MARGE
    extra = {"reasoning_effort": NVIDIA_EFFORT} if NVIDIA_EFFORT and NVIDIA_EFFORT != "sans" else None
    essais = [(json_mode, extra)]
    if extra:
        essais.append((json_mode, None))
    if json_mode:
        essais.append((False, None))
    derniere = None
    for jm, ex in essais:
        try:
            texte, tokens = _openai_compatible(NVIDIA_URL, cle, NVIDIA_MODELE, prompt, jm, temperature, mt, NVIDIA_DELAI, None, ex)
        except ErreurHTTP as e:
            if e.code not in (400, 422):
                raise
            derniere = e          # reglage refuse (reflexion ou format JSON) : la meme demande, avec un reglage de moins
            continue
        texte = _sans_reflexion_ecrite(texte)
        if not texte:
            raise RuntimeError("reponse vide (reflexion trop longue ?)")
        _carnet_kimi(role, prompt, texte, tokens)
        return (texte, tokens), NVIDIA_MODELE
    raise derniere
'''

K2_ANCIEN = r'''    return {"groq": cle_groq, "openrouter": cle_openrouter, "gemini": cle_gemini}.get(nom, lambda: True)()
'''
K2_NOUVEAU = r'''    return {"groq": cle_groq, "openrouter": cle_openrouter, "gemini": cle_gemini, "nvidia": cle_nvidia}.get(nom, lambda: True)()
'''

K3_ANCIEN = r'''        if base in ("groq", "openrouter", "gemini") and not {"groq": cle_groq, "openrouter": cle_openrouter, "gemini": cle_gemini}[base]():
'''
K3_NOUVEAU = r'''        if base in ("groq", "openrouter", "gemini", "nvidia") and not {"groq": cle_groq, "openrouter": cle_openrouter, "gemini": cle_gemini, "nvidia": cle_nvidia}[base]():
'''

K4_ANCIEN = r'''            elif f in LIBRES:
                (texte, tokens), modele = _libre(f, prompt, json_mode, temperature, max_tokens)
'''
K4_NOUVEAU = r'''            elif f == "nvidia":
                (texte, tokens), modele = _nvidia(prompt, json_mode, temperature, max_tokens, role)
''' + K4_ANCIEN

K5_ANCIEN = r'''                pause = 180 if base in LIBRES else 1800
'''
K5_NOUVEAU = r'''                pause = 180 if base in LIBRES else (300 if base == "nvidia" else 1800)
'''

K6_ANCIEN = r'''    if modele.startswith("gemini"):
        return "gemini"
'''
K6_NOUVEAU = r'''    if modele == NVIDIA_MODELE:
        return "nvidia"
''' + K6_ANCIEN

K7_ANCIEN = r'''    for f in ["groq", "openrouter", "gemini"] + list(LIBRES) + ["local"]:
        t0 = time.time()
        try:
            if f == "groq":
                (t, n), m = _groq(prompt, True, 0, 60)
'''
K7_NOUVEAU = r'''    for f in ["nvidia", "groq", "openrouter", "gemini"] + list(LIBRES) + ["local"]:
        t0 = time.time()
        try:
            if f == "nvidia":
                (t, n), m = _nvidia(prompt, True, 0, 60, "essai")
            elif f == "groq":
                (t, n), m = _groq(prompt, True, 0, 60)
'''

# 27/12/2026, 2 h : premier essai reel sur le VPS, cle acceptee mais aucune reponse en 75 s. L'acces gratuit de NVIDIA a
# une file d'attente partagee, souvent pleine pour ce modele. Sans garde, chaque analyse du cerveau attendrait 75 s avant
# de passer au modele suivant. K8 : apres un echec de NVIDIA (delai depasse, file pleine, cle refusee), il est laisse
# de cote 30 minutes (NVIDIA_PAUSE_PANNE, en secondes). Le cerveau perd donc au plus 75 s par demi-heure.
K8_ANCIEN = K5_NOUVEAU
K8_NOUVEAU = K5_NOUVEAU + r'''            elif base == "nvidia" and not any(k in msg for k in ("reponse vide", "HTTP 400", "HTTP 422")):
                pause = _entier_env("NVIDIA_PAUSE_PANNE", 1800)   # 27/12/2026 : delai depasse, file pleine, cle refusee -> 30 min sans NVIDIA
'''

BLOCS_V1 = ((K1_ANCIEN, K1_NOUVEAU), (K2_ANCIEN, K2_NOUVEAU), (K3_ANCIEN, K3_NOUVEAU), (K4_ANCIEN, K4_NOUVEAU),
            (K5_ANCIEN, K5_NOUVEAU), (K6_ANCIEN, K6_NOUVEAU), (K7_ANCIEN, K7_NOUVEAU))      # publies le 27/12 a 1 h 50
BLOCS_V2 = ((K8_ANCIEN, K8_NOUVEAU),)                                                       # ajout du 27/12 a 2 h
BLOCS = BLOCS_V1 + BLOCS_V2

QUESTION_ESSAI = ("Tu es l'analyste d'un desk de trading crypto. Ceci est un essai de branchement, sans marche reel. "
                  "Reponds uniquement en JSON : {\"action\": \"RIEN\", \"confiance\": <entier de 0 a 100>, "
                  "\"calcul\": <resultat de 17*23>}")


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def poser(texte):
    """(nouveau texte, etat). etat : 'pose', 'deja' ou un message d'arret (le texte rendu est alors inchange).
    Pose les blocs du 27/12 puis l'ajout de la pause ; un fichier qui a deja les premiers ne recoit que l'ajout."""
    t1, e1 = _poser_blocs(texte, BLOCS_V1)
    if e1 not in ("pose", "deja"):
        return texte, e1
    t2, e2 = _poser_blocs(t1, BLOCS_V2)
    if e2 not in ("pose", "deja"):
        return texte, e2
    return t2, ("deja" if e1 == e2 == "deja" else "pose")


def retirer(texte):
    """Chemin inverse de poser : (texte d'avant, 'retire' | 'absent' | message d'arret)."""
    t2, e2 = _retirer_blocs(texte, BLOCS_V2)
    if e2 not in ("retire", "absent"):
        return texte, e2
    t1, e1 = _retirer_blocs(t2, BLOCS_V1)
    if e1 not in ("retire", "absent"):
        return texte, e1
    return t1, ("retire" if "retire" in (e1, e2) else "absent")


def _poser_blocs(texte, blocs):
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


def _retirer_blocs(texte, blocs):
    faits = [texte.count(nouveau) for _ancien, nouveau in blocs]
    if not any(faits):
        return texte, "absent"
    if any(n != 1 for n in faits):
        return texte, "les blocs poses ne sont pas tous presents une fois (%s)" % ", ".join(str(n) for n in faits)
    sortie = texte
    for ancien, nouveau in reversed(blocs):
        sortie = sortie.replace(nouveau, ancien)
    return sortie, "retire"


def _lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def _ecrire(chemin, texte):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def _compile(texte, nom):
    try:
        compile(texte, nom, "exec")   # controle de syntaxe seul, aucun fichier ecrit
        return None
    except Exception as e:
        return os.path.basename(nom) + " corrige ne se compile pas : " + str(e)[:160]


# ------------------------------------------------------------------ .env : seule la ligne NVIDIA_KEY est touchee
def _motif(cle):
    return re.compile(r"^\s*(?:export\s+)?" + re.escape(cle) + r"\s*=")


def valeur_env(texte, cle):
    v = None
    for ligne in texte.splitlines():
        if _motif(cle).match(ligne):
            v = ligne.split("=", 1)[1].strip().strip('"').strip("'")
    return v


def poser_env(texte, cle, val):
    """Texte du .env avec une seule ligne `cle=val`. Les autres lignes ne bougent pas."""
    out, fait = [], False
    for ligne in texte.splitlines(keepends=True):
        if _motif(cle).match(ligne):
            if not fait:
                out.append("%s=%s\n" % (cle, val))
                fait = True
            continue
        out.append(ligne)
    if not fait:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append("%s=%s\n" % (cle, val))
    return "".join(out)


def _lire_env():
    return _lire(ENV) if os.path.isfile(ENV) else ""


def _ecrire_env(texte):
    tmp = ENV + ".kimi.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texte)
    try:
        os.chmod(tmp, os.stat(ENV).st_mode & 0o777)
    except Exception:
        pass
    os.replace(tmp, ENV)


def cle_presente():
    env = _lire_env()
    return bool(valeur_env(env, "NVIDIA_KEY") or valeur_env(env, "NVIDIA_API_KEY")
                or os.environ.get("NVIDIA_KEY") or os.environ.get("NVIDIA_API_KEY"))


def controle_cle(valeur):
    """(cle nettoyee, None) ou (None, motif du refus). La cle n'est jamais mise dans le motif."""
    v = (valeur or "").strip().strip('"').strip("'").strip()
    if v.lower().startswith("bearer "):
        v = v[7:].strip()
    if not v:
        return None, "rien n'a ete saisi"
    if any(c.isspace() for c in v) or "=" in v:
        return None, "la saisie contient un espace ou un signe egal : ce n'est pas une cle seule"
    if len(v) < 20:
        return None, "la saisie est trop courte pour etre une cle (%d caracteres)" % len(v)
    return v, None


def ranger_cle(valeur):
    """Range la cle dans .env (ligne NVIDIA_KEY). Rend (True, message) ou (False, motif). N'affiche jamais la cle."""
    v, refus = controle_cle(valeur)
    if refus:
        return False, refus
    _ecrire_env(poser_env(_lire_env(), CLE_ENV, v))
    message = "Cle rangee dans .env, ligne %s (%d caracteres, non affichee)." % (CLE_ENV, len(v))
    if not v.startswith("nvapi-"):
        message += " Remarque : les cles NVIDIA commencent d'habitude par nvapi- ; l'essai dira si celle-ci est acceptee."
    return True, message


# ------------------------------------------------------------------ services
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


def _python(code, delai=180, env=None):
    """(code de retour, sortie) d'un petit programme lance dans le dossier du bot, sans ecrire de .pyc."""
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai,
                           env=dict(os.environ, **env) if env else None)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _derniere_ligne(sortie):
    return ((sortie or "").strip().splitlines() or ["sans message"])[-1][:180]


def _garder():
    """Copie llm_router.py dans sauvegardes/kimi/<date>/ et rend ce dossier (.env n'est jamais copie)."""
    d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S"))
    k = 1
    while os.path.exists(d):
        k += 1
        d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S") + "_%d" % k)
    os.makedirs(d)
    shutil.copy2(ROUTEUR_PY, os.path.join(d, os.path.basename(ROUTEUR_PY)))
    return d


def _pose():
    """'pose', 'absent' ou 'partiel' selon ce que contient llm_router.py."""
    if not os.path.isfile(ROUTEUR_PY):
        return "absent"
    texte = _lire(ROUTEUR_PY)
    faits = [nouveau in texte for _ancien, nouveau in BLOCS_V1]
    return "pose" if all(faits) else ("partiel" if any(faits) else "absent")


def _a_jour():
    """Vrai si llm_router.py a aussi l'ajout de la pause apres une panne."""
    return os.path.isfile(ROUTEUR_PY) and all(nouveau in _lire(ROUTEUR_PY) for _ancien, nouveau in BLOCS_V2)


# ------------------------------------------------------------------ essai : un appel reel
CODE_ESSAI = (
    "import json, time\n"
    "import llm_router as r\n"
    "t0 = time.time()\n"
    "try:\n"
    "    (t, n), m = r._nvidia(%r, True, 0.2, 200, 'essai')\n"
    "    j = r.extraire_json(t)\n"
    "    print('ESSAI_OK|%%s|%%d|%%d|%%s' %% (m, int((time.time() - t0) * 1000), n, json.dumps(j, ensure_ascii=False)[:200] if j else 'TEXTE ' + ' '.join(t.split())[:160]))\n"
    "except Exception as e:\n"
    "    print('ESSAI_ECHEC|%%d|%%s' %% (int((time.time() - t0) * 1000), ' '.join(str(e).split())[:220]))\n"
) % QUESTION_ESSAI


def lecture_echec(message, source="nvidia", long=False):
    """Une phrase simple pour un echec de l'essai."""
    m = message or ""
    if source == "openrouter":
        if "pas de cle" in m:
            return "aucune cle rangee pour OpenRouter. A relancer : python3 installer_kimi.py source openrouter"
        if "HTTP 402" in m:
            return "OpenRouter demande du credit : ce modele est payant et le compte n'a pas (ou plus) de credit"
        if "HTTP 401" in m or "HTTP 403" in m:
            return "OpenRouter refuse la cle, ou le compte n'a pas le droit d'appeler ce modele"
        if "HTTP 404" in m:
            return ("OpenRouter ne sert pas ce modele a ce compte : il a ete retire, ou les reglages de confidentialite du compte "
                    "bloquent les modeles gratuits (openrouter.ai, Settings, Privacy)")
        if "HTTP 429" in m:
            return "limite d'appels atteinte chez OpenRouter (gratuit : 20 par minute, 50 par jour) : reessayer plus tard"
        if "HTTP 5" in m:
            return "le service d'OpenRouter est en panne ou surcharge : reessayer plus tard"
        if "timed out" in m.lower() or "timeout" in m.lower():
            return "pas de reponse d'OpenRouter dans le delai : reessayer"
    if "pas de cle" in m:
        return "aucune cle NVIDIA dans .env. A lancer : python3 installer_kimi.py cle"
    if "HTTP 401" in m or "HTTP 403" in m:
        return "NVIDIA refuse la cle (elle est fausse, incomplete ou expiree). A refaire : python3 installer_kimi.py cle"
    if "HTTP 404" in m:
        return "NVIDIA ne connait pas ce modele sous ce nom (reglage NVIDIA_MODEL)"
    if "HTTP 429" in m:
        return "limite d'appels atteinte chez NVIDIA : reessayer dans quelques minutes"
    if "HTTP 402" in m:
        return "NVIDIA demande un paiement pour ce modele : l'acces gratuit n'est plus ouvert sur ce compte"
    if "HTTP 5" in m:
        return "la file d'attente gratuite de NVIDIA est pleine ou le service est en panne : reessayer plus tard"
    if ("timed out" in m.lower() or "timeout" in m.lower()) and long:
        return ("aucune reponse, meme en 5 minutes : la cle est acceptee, mais l'acces gratuit de NVIDIA ne sert plus ce modele "
                "en ce moment. Pour le remplacer par une IA gratuite qui repond : python3 installer_kimi.py modele glm")
    if "timed out" in m.lower() or "timeout" in m.lower():
        return ("pas de reponse dans le delai : la cle est acceptee, mais la file d'attente gratuite de NVIDIA est saturee "
                "pour ce modele. A essayer : python3 installer_kimi.py essai long (attend jusqu'a 5 minutes)")
    if "reponse vide" in m:
        return "le modele a reflechi sans rien ecrire : monter NVIDIA_MARGE_REFLEXION ou mettre NVIDIA_REASONING_EFFORT=none"
    return "echec non reconnu"


def essai(long=False):
    if _pose() != "pose":
        print("ARRET : le branchement n'est pas pose. A lancer d'abord : python3 installer_kimi.py")
        return 1
    source = source_actuelle(_lire_env())
    if long:
        print("Essai long : attente jusqu'a 5 minutes (le bot, lui, n'attend jamais plus que son delai habituel)...")
        sys.stdout.flush()
    rc, sortie = _python(CODE_ESSAI, delai=400, env={"NVIDIA_TIMEOUT": "300"} if long else None)
    ligne = next((x for x in reversed((sortie or "").strip().splitlines()) if x.startswith("ESSAI_")), "")
    if ligne.startswith("ESSAI_OK|"):
        _ok, modele, ms, tokens, reponse = ligne.split("|", 4)
        print("Reponse recue de %s en %.1f s (%s tokens)." % (modele, int(ms) / 1000.0, tokens))
        print("Sa reponse : " + reponse)
        if '"calcul": 391' in reponse:
            print("Le calcul demande (17 x 23 = 391) est juste et la reponse est au format attendu.")
        else:
            print("Remarque : la reponse n'a pas le calcul attendu (391) au format demande ; le cerveau sait lire un JSON noye dans du texte, a surveiller dans « etat ».")
        if int(ms) > 75000:
            print("Attention : cette reponse a mis plus de 75 s. Le bot n'attend que 75 s : a cette vitesse, il passerait au modele suivant.")
        elif _lever_pause():
            print(nom_ia() + " repond : sa mise de cote est levee, le cerveau le consulte de nouveau des la prochaine analyse.")
        print("KIMI_ESSAI : il repond.")
        return 0
    if ligne.startswith("ESSAI_ECHEC|"):
        _e, ms, message = ligne.split("|", 2)
        print("Pas de reponse (%.1f s) : %s." % (int(ms) / 1000.0, lecture_echec(message, source, long)))
        print("Message recu : " + message)
    else:
        print("L'essai n'a pas pu etre lance : " + _derniere_ligne(sortie))
    print("Le bot n'est pas gene : sans reponse de " + nom_ia() + ", le cerveau passe au modele suivant, comme avant.")
    print("KIMI_ESSAI : pas de reponse.")
    return 1


def saisir_cle():
    if _pose() != "pose":
        print("ARRET : le branchement n'est pas pose. A lancer d'abord : python3 installer_kimi.py")
        return 1
    if source_actuelle(_lire_env()) == "openrouter":
        print("ARRET : l'analyste passe en ce moment par OpenRouter. Pour ranger une cle NVIDIA, revenir d'abord a l'acces gratuit de NVIDIA : "
              "python3 installer_kimi.py source gratuit. Rien n'a ete change.")
        return 1
    import getpass
    try:
        valeur = getpass.getpass("Colle ta cle NVIDIA puis appuie sur Entree (elle ne s'affiche pas) : ")
    except (EOFError, KeyboardInterrupt):
        print("\nSaisie abandonnee. Rien n'a ete change.")
        return 1
    ok, message = ranger_cle(valeur)
    if not ok:
        print("ARRET : " + message + ". Rien n'a ete change.")
        return 1
    print(message)
    print("Aucune relance n'est necessaire : le routeur relit la cle a chaque appel.")
    return essai()


# ------------------------------------------------------------------ etat
def _quota_nvidia():
    try:
        with open(os.path.join(RACINE, "llm_quota.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d.get("jour"), (d.get("fournisseurs") or {}).get("nvidia") or {}
    except Exception:
        return None, {}


def _derniers_analystes(n=30):
    """Compte, par modele, les n dernieres decisions du cerveau ou un modele a ete consulte."""
    try:
        with open(os.path.join(RACINE, "journal_decisions.json"), encoding="utf-8") as f:
            decisions = (json.load(f) or {}).get("decisions") or []
    except Exception:
        return None
    vus = {}
    for x in [x for x in decisions if isinstance(x, dict) and x.get("modele")][-n:]:
        vus[str(x["modele"])] = vus.get(str(x["modele"]), 0) + 1
    return vus


def etat():
    pose = _pose()
    print("Branchement de l'analyste (Kimi, GLM 5.3) dans llm_router.py : "
          + {"pose": "pose", "absent": "pas pose", "partiel": "pose en partie (anormal)"}[pose] + ".")
    if pose == "pose" and not _a_jour():
        print("Mise a niveau a faire (pause de 30 min apres une panne) : python3 installer_kimi.py")
    env = _lire_env()
    source = source_actuelle(env)
    ia = nom_ia(env)
    print(ia + " passe par : " + {"nvidia": "l'acces gratuit de NVIDIA",
                                  "openrouter": ("OpenRouter (gratuit, 50 appels par jour au plus pour tout le compte)" if modele_gratuit(env)
                                                 else "OpenRouter (payant, sur le credit du compte)"),
                                  "autre": "une autre adresse (" + str(valeur_env(env, "NVIDIA_URL")) + ")"}[source] + ".")
    print(("Cle utilisee pour " + ia if source != "nvidia" else "Cle NVIDIA dans .env") + " : "
          + ("presente (non affichee)." if cle_presente() else "absente -> le fournisseur est saute, rien ne change."))
    roles = valeur_env(env, "NVIDIA_ROLES") or "decision"
    print(ia + " passe en premier pour : " + ("personne (coupe)" if roles == "aucun" else
          ", ".join(NOMS_ROLES.get(r.strip(), r.strip()) for r in roles.split(",") if r.strip())) + ".")
    n_carnet = len(_lignes_carnet())
    print("Carnet de " + ia + " sur ce VPS : %d reponses gardees%s." % (n_carnet, " (voir : python3 installer_kimi.py carnet)" if n_carnet else ""))
    jour, f = _quota_nvidia()
    if f:
        lat = f.get("latence_ms") or []
        pause = max(0, int((f.get("pause_jusqua", 0) - time.time()) / 60))
        print("Appels a cette IA le %s (UTC) : %d, dont %d reussis et %d echecs%s%s." % (
            jour, f.get("jour", 0), f.get("ok", 0), f.get("echecs", 0),
            (", reponse moyenne en %.1f s" % (sum(lat) / len(lat) / 1000.0)) if lat else "",
            (", laisse de cote encore %d min apres un echec" % pause) if pause else ""))
    else:
        print("Appels a cette IA aujourd'hui : aucun pour l'instant.")
    vus = _derniers_analystes()
    if vus is None:
        print("Journal des decisions du cerveau : pas trouve dans ce dossier.")
    elif not vus:
        print("Journal du cerveau : aucune decision recente ou un modele a ete consulte (le cerveau s'arrete avant, a la preselection ou a la porte).")
    else:
        print("Modeles consultes sur les dernieres decisions du cerveau : "
              + ", ".join("%s x%d" % (m, k) for m, k in sorted(vus.items(), key=lambda kv: -kv[1])) + ".")
    print("Rappel : " + ia + " n'est consulte que si le cerveau arrive jusqu'a l'analyse ; la garde de baisse et la porte passent avant.")
    return 0


# ------------------------------------------------------------------ ou Kimi travaille
ROLES_CONNUS = ("decision", "critique", "leger", "chat")
NOMS_ROLES = {"decision": "l'analyste du cerveau", "critique": "l'avocat du diable", "leger": "les petites taches", "chat": "le chat Telegram"}
RACCOURCIS = {"analyste": "decision", "partout": "decision,chat", "aucun": "aucun"}


def lire_roles(saisie):
    """(valeur de NVIDIA_ROLES, None) ou (None, motif). Accepte analyste | partout | aucun | une liste de roles."""
    v = RACCOURCIS.get((saisie or "").strip().lower(), (saisie or "").strip().lower())
    if v == "aucun":
        return v, None
    roles = [r.strip() for r in v.replace(";", ",").split(",") if r.strip()]
    inconnus = [r for r in roles if r not in ROLES_CONNUS]
    if not roles or inconnus:
        return None, "choix non reconnu (%s). Choix possibles : analyste, partout, aucun, ou une liste parmi %s" % (
            ", ".join(inconnus) or "vide", ", ".join(ROLES_CONNUS))
    return ",".join([r for r in ROLES_CONNUS if r in roles]), None


def regler_roles(saisie):
    if _pose() != "pose":
        print("ARRET : le branchement n'est pas pose. A lancer d'abord : python3 installer_kimi.py")
        return 1
    v, refus = lire_roles(saisie)
    if refus:
        print("ARRET : " + refus + ". Rien n'a ete change.")
        return 2
    avant = _lire_env()
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    _ecrire_env(poser_env(avant, "NVIDIA_ROLES", v))
    attendu = [] if v == "aucun" else v.split(",")
    rc, sortie = _python("import llm_router as r; assert sorted(r.NVIDIA_ROLES) == sorted(%r); "
                         "assert all(('nvidia' in r.ORDRE[x]) == (x in r.NVIDIA_ROLES) for x in r.ORDRE); print('ROLES_OK')" % (attendu,))
    if rc != 0 or "ROLES_OK" not in sortie:
        _ecrire_env(avant)
        en_panne = _demarrer(arretes)
        print("RETOUR ARRIERE : le reglage n'a pas ete pris par le routeur (" + _derniere_ligne(sortie) + "). .env a ete remis"
              + ("." if not en_panne else ". ATTENTION : ne tourne pas : " + ", ".join(en_panne) + "."))
        return 1
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    if bot == "arrete":
        print("Services relances et actifs : " + ", ".join(arretes) + ".")
    elif bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que le reglage joue : sudo systemctl restart " + " ".join(SERVICES))
    if not attendu:
        print(nom_ia() + " n'est plus consulte nulle part. Le code et la cle restent en place.")
    else:
        print(nom_ia() + " passe maintenant en premier pour : " + ", ".join(NOMS_ROLES[r] for r in attendu) + ".")
        if "chat" in attendu and modele_gratuit(_lire_env()):
            print("Attention : " + nom_ia() + " est en acces gratuit, limite a quelques dizaines d'appels par jour ; le chat peut vider ce quota, "
                  "et l'analyste repasse alors a ses modeles d'avant jusqu'au lendemain. Retour : python3 installer_kimi.py analyste")
        if "decision" in attendu and "critique" in attendu:
            print("Remarque : quand " + nom_ia() + " a fait l'analyse, l'avocat du diable prend toujours un autre modele (regle du cerveau).")
        elif "critique" not in attendu:
            print("L'avocat du diable garde un autre modele : deux avis independants.")
    if not cle_presente():
        print("Cle NVIDIA : absente. Tant qu'elle manque, rien ne change. A lancer : python3 installer_kimi.py cle")
    print("KIMI_ROLES : " + v + ".")
    return 0


# ------------------------------------------------------------------ par ou passe Kimi : NVIDIA (gratuit) ou OpenRouter (payant)
# 27/12/2026 : l'acces gratuit de NVIDIA ne repond pas toujours (file d'attente pleine). OpenRouter sert le meme modele,
# « moonshotai/kimi-k3.1-pro », au prix affiche le 27/12 de 0,30 $ par million de tokens lus et 8 $ par million ecrits.
# C'est un service paye d'avance : sans credit sur le compte, il refuse (402) et le cerveau garde ses modeles d'avant.
# Rien ne change dans llm_router.py : seuls NVIDIA_URL, NVIDIA_MODEL, NVIDIA_RPD et la cle utilisee changent dans .env.
URL_OPENROUTER = os.environ.get("KIMI_URL_OPENROUTER") or "https://openrouter.ai/api/v1/chat/completions"   # variable : tests seulement
MODELE_KIMI = "moonshotai/kimi-k3.1-pro"
APPELS_JOUR_PAYANT = "100"          # plafond d'appels par jour que le routeur s'autorise sur la voie payante
CHOIX_SOURCE = {"gratuit": "nvidia", "nvidia": "nvidia", "openrouter": "openrouter", "payant": "openrouter"}

# 27/12/2026, 2 h 30 : « desinstaller et trouver une autre IA ». L'acces gratuit de NVIDIA ne repond plus pour Kimi
# (aucune reponse en 5 minutes sur le VPS, 0 reponse sur 48 essais en 24 h selon une sonde publique). Le remplacant :
# GLM 5.3 de Z.ai, servi gratuitement par OpenRouter (« z-ai/glm-5.3:free »), avec la cle OpenRouter deja dans .env.
# Limite du gratuit chez OpenRouter : 20 appels par minute et 50 par jour pour tout le compte ; le routeur s'arrete a 30
# par jour pour l'analyste. Le chat Telegram garde ses modeles d'avant (il viderait ce quota en quelques messages).
IAS = {"glm": {"nom": "GLM 5.3", "modele": "z-ai/glm-5.3:free", "appels_jour": "30"}}
NOMS_IA = {MODELE_KIMI: "Kimi", "z-ai/glm-5.3:free": "GLM 5.3"}


def nom_ia(env=None):
    """Nom lisible du modele branche en ce moment (« Kimi », « GLM 5.3 », sinon son identifiant)."""
    modele = valeur_env(_lire_env() if env is None else env, "NVIDIA_MODEL") or MODELE_KIMI
    return NOMS_IA.get(modele, modele)


def modele_gratuit(env):
    return (valeur_env(env, "NVIDIA_MODEL") or "").endswith(":free")


def source_actuelle(env):
    """'nvidia' (acces gratuit), 'openrouter' (payant) ou 'autre' selon NVIDIA_URL dans .env."""
    url = (valeur_env(env, "NVIDIA_URL") or "").lower()
    if not url or "nvidia.com" in url:
        return "nvidia"
    return "openrouter" if ("openrouter.ai" in url or url == URL_OPENROUTER.lower()) else "autre"


def retirer_env(texte, cle):
    """Texte du .env sans les lignes `cle=...`. Les autres lignes ne bougent pas."""
    return "".join(ligne for ligne in texte.splitlines(keepends=True) if not _motif(cle).match(ligne))


def env_pour_source(env, cible, modele=MODELE_KIMI, appels_jour=APPELS_JOUR_PAYANT):
    """(.env pour la source demandee, None) ou (None, motif). Les cles ne sont jamais affichees."""
    actuelle = source_actuelle(env)
    if cible == "openrouter":
        cle_or = valeur_env(env, "OPENROUTER_KEY") or valeur_env(env, "OPENROUTER_API_KEY")
        if not cle_or:
            return None, "aucune cle OpenRouter dans .env (ligne OPENROUTER_KEY)"
        if actuelle == "nvidia" and valeur_env(env, "NVIDIA_KEY"):
            env = poser_env(env, "NVIDIA_KEY_GRATUITE", valeur_env(env, "NVIDIA_KEY"))   # gardee pour le retour
        for cle, val in (("NVIDIA_KEY", cle_or), ("NVIDIA_URL", URL_OPENROUTER), ("NVIDIA_MODEL", modele),
                         ("NVIDIA_RPD", appels_jour)):
            env = poser_env(env, cle, val)
        return env, None
    gardee = valeur_env(env, "NVIDIA_KEY_GRATUITE")
    if actuelle != "nvidia":                     # la cle d'un autre service ne doit jamais partir chez NVIDIA
        env = poser_env(env, "NVIDIA_KEY", gardee) if gardee else retirer_env(env, "NVIDIA_KEY")
    for cle in ("NVIDIA_URL", "NVIDIA_MODEL", "NVIDIA_RPD", "NVIDIA_KEY_GRATUITE"):
        env = retirer_env(env, cle)
    return env, None


def _lever_pause():
    """Leve la mise de cote de NVIDIA dans llm_quota.json (essai reussi, changement de source). Vrai si une pause a ete
    levee. Ne leve jamais d'erreur : le routeur relit ce fichier a chaque appel, les services n'ont pas a redemarrer."""
    try:
        chemin = os.path.join(RACINE, "llm_quota.json")
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        f_nv = (d.get("fournisseurs") or {}).get("nvidia")
        if not f_nv or not (f_nv.get("pause_jusqua", 0) > time.time() or f_nv.get("erreurs", 0)):
            return False
        f_nv["pause_jusqua"] = 0
        f_nv["erreurs"] = 0
        with open(chemin + ".kimi.tmp", "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        os.replace(chemin + ".kimi.tmp", chemin)
        return True
    except Exception:
        return False


def regler_modele(saisie):
    """« modele glm » : l'analyste du cerveau devient GLM 5.3 (gratuit, par OpenRouter). « modele kimi » : retour a Kimi."""
    choix = (saisie or "").strip().lower()
    if choix == "kimi":
        return regler_source("gratuit")
    if choix not in IAS:
        print("ARRET : IA non reconnue. Choix possibles : " + ", ".join(sorted(IAS)) + ", kimi. Rien n'a ete change.")
        return 2
    return regler_source("openrouter", IAS[choix])


def regler_source(saisie, ia=None):
    if _pose() != "pose":
        print("ARRET : le branchement n'est pas pose. A lancer d'abord : python3 installer_kimi.py")
        return 1
    cible = CHOIX_SOURCE.get((saisie or "").strip().lower())
    if not cible:
        print("ARRET : choix non reconnu. Choix possibles : gratuit (NVIDIA) ou openrouter (payant). Rien n'a ete change.")
        return 2
    avant = _lire_env()
    modele = ia["modele"] if ia else MODELE_KIMI
    apres, refus = env_pour_source(avant, cible, modele, ia["appels_jour"] if ia else APPELS_JOUR_PAYANT)
    if ia and not refus:
        apres = poser_env(apres, "NVIDIA_ROLES", "decision")        # l'analyste seulement : le quota gratuit est petit
    if refus:
        print("ARRET : " + refus + ". Rien n'a ete change.")
        return 1
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    _ecrire_env(apres)
    attendue = URL_OPENROUTER if cible == "openrouter" else "https://integrate.api.nvidia.com/v1/chat/completions"
    rc, sortie = _python("import llm_router as r; assert r.NVIDIA_URL == %r and r.NVIDIA_MODELE == %r; print('SOURCE_OK')" % (attendue, modele if cible == "openrouter" else MODELE_KIMI))
    if rc != 0 or "SOURCE_OK" not in sortie:
        _ecrire_env(avant)
        en_panne = _demarrer(arretes)
        print("RETOUR ARRIERE : le reglage n'a pas ete pris par le routeur (" + _derniere_ligne(sortie) + "). .env a ete remis"
              + ("." if not en_panne else ". ATTENTION : ne tourne pas : " + ", ".join(en_panne) + "."))
        return 1
    _lever_pause()
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    if bot == "arrete":
        print("Services relances et actifs : " + ", ".join(arretes) + ".")
    elif bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que le reglage joue : sudo systemctl restart " + " ".join(SERVICES))
    if ia:
        print("Kimi n'est plus consulte. L'analyste du cerveau est maintenant " + ia["nom"] + " (" + ia["modele"] + "), par OpenRouter,")
        print("avec la cle OpenRouter deja presente dans .env (non affichee). C'est gratuit : aucun credit n'est demande.")
        print("Limite du gratuit chez OpenRouter : 50 appels par jour pour tout le compte ; le routeur s'arrete a " + ia["appels_jour"]
              + " par jour pour l'analyste, puis le cerveau reprend ses modeles d'avant jusqu'au lendemain.")
        print("L'avocat du diable garde un modele d'une autre maison, et le chat Telegram ses modeles d'avant.")
        if valeur_env(avant, "NVIDIA_KEY_GRATUITE") or (source_actuelle(avant) == "nvidia" and valeur_env(avant, "NVIDIA_KEY")):
            print("La cle NVIDIA est gardee de cote dans .env, sans etre utilisee. Retour a Kimi : python3 installer_kimi.py modele kimi")
        print("IA_MODELE : " + ia["nom"] + ".")
        return essai()
    if cible == "openrouter":
        print("Kimi K3.1 Pro passe maintenant par OpenRouter, avec la cle OpenRouter deja presente dans .env (non affichee).")
        print("C'est payant, sur le credit du compte OpenRouter. Le routeur s'autorise au plus " + APPELS_JOUR_PAYANT + " appels par jour.")
        print("Sans credit, OpenRouter refuse et le cerveau garde ses modeles d'avant. Retour : python3 installer_kimi.py source gratuit")
    else:
        print("Kimi K3.1 Pro repasse par l'acces gratuit de NVIDIA.")
        if not cle_presente():
            print("Aucune cle NVIDIA gardee : a lancer : python3 installer_kimi.py cle")
    print("KIMI_SOURCE : " + cible + ".")
    return essai() if cle_presente() else 0


# ------------------------------------------------------------------ le carnet de Kimi
def _lignes_carnet():
    lignes = []
    for nom in ("kimi_carnet.jsonl.1", "kimi_carnet.jsonl"):
        try:
            with open(os.path.join(RACINE, nom), encoding="utf-8") as f:
                for brut in f:
                    try:
                        x = json.loads(brut)
                    except Exception:
                        continue
                    if isinstance(x, dict):
                        lignes.append(x)
        except Exception:
            continue
    return lignes


def _court(texte, n):
    t = " ".join(str(texte or "").split())
    return t if len(t) <= n else t[:n - 3] + "..."


def carnet(n=3):
    lignes = _lignes_carnet()
    if not lignes:
        print("Carnet de " + nom_ia() + " : vide pour l'instant. Il se remplit a chaque reponse de " + nom_ia() + " (fichier kimi_carnet.jsonl).")
        return 0
    taille = sum(os.path.getsize(os.path.join(RACINE, x)) for x in ("kimi_carnet.jsonl", "kimi_carnet.jsonl.1")
                 if os.path.isfile(os.path.join(RACINE, x)))
    par_role = {}
    for x in lignes:
        par_role[str(x.get("role") or "?")] = par_role.get(str(x.get("role") or "?"), 0) + 1
    fmt = lambda ts: time.strftime("%d/%m %H:%M", time.gmtime(int(ts or 0)))   # noqa: E731
    print("Carnet de l'analyste (Kimi, GLM 5.3) : %d reponses gardees sur ce VPS (%.1f Mo), du %s au %s (UTC)." % (
        len(lignes), taille / 1000000.0, fmt(lignes[0].get("ts")), fmt(lignes[-1].get("ts"))))
    print("Par travail : " + ", ".join("%s x%d" % (NOMS_ROLES.get(r, r), k) for r, k in sorted(par_role.items(), key=lambda kv: -kv[1])) + ".")
    for x in lignes[-n:]:
        print("- %s | %s | question : %s" % (fmt(x.get("ts")), NOMS_ROLES.get(str(x.get("role")), str(x.get("role"))), _court(x.get("question"), 90)))
        print("  reponse : " + _court(x.get("reponse"), 260))
    return 0


# ------------------------------------------------------------------ pose / annulation
def annuler():
    if not os.path.isfile(ROUTEUR_PY):
        print("ARRET : " + ROUTEUR_PY + " introuvable. Rien n'a ete change.")
        return 1
    texte = _lire(ROUTEUR_PY)
    avant, e = retirer(texte)
    if e == "absent":
        print("Rien a annuler : le branchement de Kimi n'est pas pose.")
        return 0
    if e != "retire":
        print("ARRET : llm_router.py : %s. Rien n'a ete change." % e)
        return 1
    erreur = _compile(avant, ROUTEUR_PY)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    d = _garder()
    print("Etat d'avant l'annulation garde dans " + os.path.relpath(d, RACINE) + ".")
    _ecrire(ROUTEUR_PY, avant)
    print("Blocs retires de llm_router.py.")
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    if bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que l'annulation joue : sudo systemctl restart " + " ".join(SERVICES))
    if cle_presente():
        print("La ligne de la cle NVIDIA reste dans .env : elle n'a plus aucun effet.")
    print("KIMI_ANNULE : le cerveau reprend ses modeles d'avant.")
    return 0


def installer():
    if not os.path.isfile(ROUTEUR_PY):
        print("ARRET : " + ROUTEUR_PY + " introuvable. Rien n'a ete change.")
        return 1
    texte = _lire(ROUTEUR_PY)
    mise_a_niveau = _pose() == "pose"
    nouveau, e = poser(texte)
    if e == "deja":
        print("Le branchement est deja pose : rien a faire. IA branchee : " + nom_ia() + ".")
        print("Cle : " + ("presente." if cle_presente() else "absente. A lancer : python3 installer_kimi.py cle"))
        print("KIMI_POSE : deja en place.")
        return 0
    if e != "pose":
        print("ARRET : llm_router.py : %s. Ce n'est pas une version connue." % e)
        print("Empreinte sha256 du fichier trouve : " + empreinte(texte))
        print("Rien n'a ete change.")
        return 1
    erreur = _compile(nouveau, ROUTEUR_PY)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    print("Code pret : llm_router.py corrige se compile.")
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    d = _garder()
    print("Etat d'avant garde dans " + os.path.relpath(d, RACINE) + ".")

    def retour_arriere(motif):
        _ecrire(ROUTEUR_PY, texte)
        en_panne = _demarrer(arretes)
        print("RETOUR ARRIERE : " + motif + ". Le fichier d'avant a ete remis"
              + (" et le bot tourne." if not en_panne else ". ATTENTION : ne tourne pas : " + ", ".join(en_panne) + " (sudo systemctl status " + BOT + ")."))
        return 1

    _ecrire(ROUTEUR_PY, nouveau)
    print("Code pose : llm_router.py." if not mise_a_niveau else
          "Mise a niveau posee : apres un echec de NVIDIA, le cerveau le laisse de cote 30 minutes au lieu d'attendre a chaque analyse.")
    rc, sortie = _python("import llm_router as r; assert 'nvidia' in r.LIMITES and callable(r._nvidia); "
                         "assert all(('nvidia' in r.ORDRE[x]) == (x in r.NVIDIA_ROLES) for x in r.ORDRE); "
                         "assert r.fournisseur_de(r.NVIDIA_MODELE) == 'nvidia'; print('IMPORT_OK')")
    if rc != 0 or "IMPORT_OK" not in sortie:
        return retour_arriere("le code pose ne se charge pas dans le dossier du bot (" + _derniere_ligne(sortie) + ")")
    en_panne = _demarrer(arretes)
    if en_panne:
        for s in arretes:
            _sudo("systemctl", "stop", s)
        return retour_arriere("apres relance, ne tourne pas : " + ", ".join(en_panne))
    if bot == "arrete":
        print("Services relances et actifs : " + ", ".join(arretes) + ".")
    elif bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que le bot charge le code : sudo systemctl restart " + " ".join(SERVICES))
    if cle_presente():
        print("Cle NVIDIA : presente. Essai : python3 installer_kimi.py essai")
    else:
        print("Cle NVIDIA : absente. Tant qu'elle manque, rien ne change pour le cerveau. A lancer : python3 installer_kimi.py cle")
    print("Rappel : seul le modele de l'analyste change ; la porte, la garde de baisse et tous les filtres restent en place.")
    print("Kimi aussi dans le chat Telegram : python3 installer_kimi.py partout | Ses reponses gardees ici : python3 installer_kimi.py carnet")
    print("Voir : python3 installer_kimi.py etat | Retirer : python3 installer_kimi.py annuler")
    print("KIMI_POSE : en place.")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "etat":
        sys.exit(etat())
    if mode == "annuler":
        sys.exit(annuler())
    if mode == "cle":
        sys.exit(saisir_cle())
    if mode == "essai":
        sys.exit(essai(long=len(sys.argv) > 2 and sys.argv[2] == "long"))
    if mode == "source" and len(sys.argv) > 2:
        sys.exit(regler_source(sys.argv[2]))
    if mode == "modele" and len(sys.argv) > 2:
        sys.exit(regler_modele(sys.argv[2]))
    if mode == "carnet":
        sys.exit(carnet())
    if mode == "roles" and len(sys.argv) > 2:
        sys.exit(regler_roles(sys.argv[2]))
    if mode in ("analyste", "partout"):
        sys.exit(regler_roles(mode))
    if mode:
        print("Usage : python3 installer_kimi.py [cle|essai|essai long|etat|carnet|partout|analyste|roles <liste>|source gratuit|source openrouter|modele glm|modele kimi|annuler]")
        sys.exit(2)
    sys.exit(installer())
