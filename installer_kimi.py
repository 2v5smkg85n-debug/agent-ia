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
  python3 installer_kimi.py essai      un appel reel a Kimi K3.1 Pro, pour voir s'il repond
  python3 installer_kimi.py etat       ce qui est pose, si la cle est la, les appels du jour, les derniers analystes
  python3 installer_kimi.py annuler    retire les blocs (la ligne NVIDIA_KEY reste dans .env, sans effet)
Options : SANS_REDEMARRAGE=1, CIBLE=<dossier du bot>, ATTENTE_S=<secondes apres relance>.
Coupure sans rien retirer : NVIDIA_ROLES=aucun dans .env, puis relancer les services.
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


def cle_nvidia():
    return _cle("NVIDIA_KEY", "NVIDIA_API_KEY")


def _sans_reflexion_ecrite(texte):
    """Retire un bloc <think>...</think> que certains points d'acces laissent au debut de la reponse."""
    return re.sub(r"<think>.*?</think>", "", texte or "", flags=re.DOTALL).strip()


def _nvidia(prompt, json_mode, temperature, max_tokens):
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
                (texte, tokens), modele = _nvidia(prompt, json_mode, temperature, max_tokens)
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
                (t, n), m = _nvidia(prompt, True, 0, 60)
            elif f == "groq":
                (t, n), m = _groq(prompt, True, 0, 60)
'''

BLOCS = ((K1_ANCIEN, K1_NOUVEAU), (K2_ANCIEN, K2_NOUVEAU), (K3_ANCIEN, K3_NOUVEAU), (K4_ANCIEN, K4_NOUVEAU),
         (K5_ANCIEN, K5_NOUVEAU), (K6_ANCIEN, K6_NOUVEAU), (K7_ANCIEN, K7_NOUVEAU))

QUESTION_ESSAI = ("Tu es l'analyste d'un desk de trading crypto. Ceci est un essai de branchement, sans marche reel. "
                  "Reponds uniquement en JSON : {\"action\": \"RIEN\", \"confiance\": <entier de 0 a 100>, "
                  "\"calcul\": <resultat de 17*23>}")


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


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


def _python(code, delai=180):
    """(code de retour, sortie) d'un petit programme lance dans le dossier du bot, sans ecrire de .pyc."""
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai)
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
    faits = [nouveau in texte for _ancien, nouveau in BLOCS]
    return "pose" if all(faits) else ("partiel" if any(faits) else "absent")


# ------------------------------------------------------------------ essai : un appel reel
CODE_ESSAI = (
    "import json, time\n"
    "import llm_router as r\n"
    "t0 = time.time()\n"
    "try:\n"
    "    (t, n), m = r._nvidia(%r, True, 0.2, 200)\n"
    "    j = r.extraire_json(t)\n"
    "    print('ESSAI_OK|%%s|%%d|%%d|%%s' %% (m, int((time.time() - t0) * 1000), n, json.dumps(j, ensure_ascii=False)[:200] if j else 'TEXTE ' + ' '.join(t.split())[:160]))\n"
    "except Exception as e:\n"
    "    print('ESSAI_ECHEC|%%d|%%s' %% (int((time.time() - t0) * 1000), ' '.join(str(e).split())[:220]))\n"
) % QUESTION_ESSAI


def lecture_echec(message):
    """Une phrase simple pour un echec de l'essai."""
    m = message or ""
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
        return "le service de NVIDIA est en panne ou surcharge : reessayer plus tard"
    if "timed out" in m.lower() or "timeout" in m.lower():
        return "pas de reponse dans le delai : reessayer, ou baisser la reflexion (NVIDIA_REASONING_EFFORT=none)"
    if "reponse vide" in m:
        return "le modele a reflechi sans rien ecrire : monter NVIDIA_MARGE_REFLEXION ou mettre NVIDIA_REASONING_EFFORT=none"
    return "echec non reconnu"


def essai():
    if _pose() != "pose":
        print("ARRET : le branchement n'est pas pose. A lancer d'abord : python3 installer_kimi.py")
        return 1
    rc, sortie = _python(CODE_ESSAI, delai=400)
    ligne = next((x for x in reversed((sortie or "").strip().splitlines()) if x.startswith("ESSAI_")), "")
    if ligne.startswith("ESSAI_OK|"):
        _ok, modele, ms, tokens, reponse = ligne.split("|", 4)
        print("Reponse recue de %s en %.1f s (%s tokens)." % (modele, int(ms) / 1000.0, tokens))
        print("Sa reponse : " + reponse)
        if '"calcul": 391' in reponse:
            print("Le calcul demande (17 x 23 = 391) est juste et la reponse est au format attendu.")
        else:
            print("Remarque : la reponse n'a pas le calcul attendu (391) au format demande ; le cerveau sait lire un JSON noye dans du texte, a surveiller dans « etat ».")
        print("KIMI_ESSAI : il repond.")
        return 0
    if ligne.startswith("ESSAI_ECHEC|"):
        _e, ms, message = ligne.split("|", 2)
        print("Pas de reponse (%.1f s) : %s." % (int(ms) / 1000.0, lecture_echec(message)))
        print("Message recu : " + message)
    else:
        print("L'essai n'a pas pu etre lance : " + _derniere_ligne(sortie))
    print("Le bot n'est pas gene : sans reponse de Kimi, le cerveau passe au modele suivant, comme avant.")
    print("KIMI_ESSAI : pas de reponse.")
    return 1


def saisir_cle():
    if _pose() != "pose":
        print("ARRET : le branchement n'est pas pose. A lancer d'abord : python3 installer_kimi.py")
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
    print("Branchement de Kimi K3.1 Pro dans llm_router.py : "
          + {"pose": "pose", "absent": "pas pose", "partiel": "pose en partie (anormal)"}[pose] + ".")
    print("Cle NVIDIA dans .env : " + ("presente (non affichee)." if cle_presente() else "absente -> le fournisseur est saute, rien ne change."))
    env = _lire_env()
    roles = valeur_env(env, "NVIDIA_ROLES")
    if roles is not None:
        print("Reglage NVIDIA_ROLES dans .env : " + roles + ".")
    jour, f = _quota_nvidia()
    if f:
        lat = f.get("latence_ms") or []
        pause = max(0, int((f.get("pause_jusqua", 0) - time.time()) / 60))
        print("Appels a NVIDIA le %s (UTC) : %d, dont %d reussis et %d echecs%s%s." % (
            jour, f.get("jour", 0), f.get("ok", 0), f.get("echecs", 0),
            (", reponse moyenne en %.1f s" % (sum(lat) / len(lat) / 1000.0)) if lat else "",
            (", en pause encore %d min" % pause) if pause else ""))
    else:
        print("Appels a NVIDIA aujourd'hui : aucun pour l'instant.")
    vus = _derniers_analystes()
    if vus is None:
        print("Journal des decisions du cerveau : pas trouve dans ce dossier.")
    elif not vus:
        print("Journal du cerveau : aucune decision recente ou un modele a ete consulte (le cerveau s'arrete avant, a la preselection ou a la porte).")
    else:
        print("Modeles consultes sur les dernieres decisions du cerveau : "
              + ", ".join("%s x%d" % (m, k) for m, k in sorted(vus.items(), key=lambda kv: -kv[1])) + ".")
    print("Rappel : Kimi n'est consulte que si le cerveau arrive jusqu'a l'analyse ; la garde de baisse et la porte passent avant.")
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
    nouveau, e = poser(texte)
    if e == "deja":
        print("Le branchement de Kimi K3.1 Pro est deja pose : rien a faire.")
        print("Cle NVIDIA : " + ("presente." if cle_presente() else "absente. A lancer : python3 installer_kimi.py cle"))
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
    print("Code pose : llm_router.py.")
    rc, sortie = _python("import llm_router as r; assert 'nvidia' in r.LIMITES and callable(r._nvidia); "
                         "assert 'nvidia' not in r.ORDRE['critique'] and 'nvidia' not in r.ORDRE['chat']; "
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
        sys.exit(essai())
    if mode:
        print("Usage : python3 installer_kimi.py [cle|essai|etat|annuler]")
        sys.exit(2)
    sys.exit(installer())
