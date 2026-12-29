#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OpenJarvis (Stanford) pose A COTE du bot : un assistant personnel local, sans toucher au bot.

  python3 installer_openjarvis.py            pose OpenJarvis dans ~/.openjarvis, le regle, lance son service, fait un essai
  python3 installer_openjarvis.py essai      pose une vraie question a l'assistant et mesure le temps de reponse
  python3 installer_openjarvis.py etat       ce qui est pose, ce qui tourne, la memoire prise, Telegram branche ou non
  python3 installer_openjarvis.py jeton      branche un DEUXIEME bot Telegram (jeton saisi masque, jamais affiche)
  python3 installer_openjarvis.py telegram off   debranche Telegram, garde l'assistant
  python3 installer_openjarvis.py retirer    arrete le service et efface ~/.openjarvis (le bot et Ollama restent intacts)

Ce que la pose fait, et rien d'autre :
  - telecharge OpenJarvis a une version figee (COMMIT), dans ~/.openjarvis/src ;
  - cree son propre Python 3.11 dans ~/.openjarvis/.venv (le VPS est en 3.10 : rien n'y est change) ;
  - ecrit ~/.openjarvis/config.toml : modele local d'Ollama deja present, agent « simple » SANS outil
    (ni commande systeme, ni lecture de fichier, ni web), envoi de statistiques d'usage COUPE ;
  - cree le service openjarvis.service, qui n'ecoute que sur 127.0.0.1 (rien d'ouvert sur Internet).

Ce que la pose ne fait PAS :
  - elle ne touche a aucun fichier du bot, ni a son .env, ni a ses services ;
  - elle ne coupe pas le chat Telegram du bot (chat_naturel.service) ;
  - elle ne branche rien dans les decisions du cerveau du bot ;
  - l'assistant ne voit ni les positions, ni les soldes, ni les cles.

Options d'essai (hors VPS) : CIBLE=<dossier du bot>, SANS_REDEMARRAGE=1 (pas de systemd),
OJ_OLLAMA=<adresse>, OJ_PORT=<port>, OJ_MODELE=<modele>, OJ_TELEGRAM_API=<adresse>, OJ_JETON_STDIN=1.
"""
import getpass
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request

COMMIT = "5e15339ef6ff509e560296f92c62a61881e71bf5"
ARCHIVE = "https://github.com/open-jarvis/OpenJarvis/archive/" + COMMIT + ".tar.gz"
PREFIXE = "OpenJarvis-" + COMMIT + "/"
# seuls ces morceaux de l'archive sont gardes (le reste : tests, interface, Rust, n'est pas utile ici)
GARDES = ("src/", "scripts/", "configs/", "deploy/", "pyproject.toml", "README.md", "LICENSE")
SERVICE = "openjarvis.service"
UNITE = "/etc/systemd/system/" + SERVICE
MODELE_PREFERE = "qwen3.5:4b"
DISQUE_MINI_GO = 2.0
CONTEXTE = 8192  # fenetre de contexte demandee a Ollama : la MEME que le cerveau du bot (LLM_NUM_CTX), pour qu'Ollama
#                  ne recharge pas le modele a chaque alternance ; OpenJarvis demanderait 16384 par defaut

RACINE_BOT = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
SANS_SYSTEMD = os.environ.get("SANS_REDEMARRAGE") == "1"

CONSIGNE = (
    "Tu es l'assistant personnel de ton utilisateur. Tu reponds en francais, en peu de phrases, clairement. "
    "Tu tournes sur son propre serveur, avec un petit modele local. "
    "Tu n'as la main ni sur son bot de trading, ni sur ses comptes, et tu ne connais pas les cours des marches. "
    "Sur le bot, tu ne sais que ce qui est ecrit dans le RELEVE AUTOMATIQUE DU BOT DE TRADING place plus bas, "
    "s'il y en a un : cite ses lignes sans changer un seul nombre. Pour tout ce qui n'y figure pas (prix, solde, "
    "position ou resultat), dis que tu ne le sais pas et renvoie vers le chat Telegram du bot. "
    "Tu ne donnes jamais de conseil d'achat ou de vente. Si tu n'es pas sur d'un fait, dis-le."
)


# ------------------------------------------------------------------ chemins et reglages
def maison():
    return os.path.join(os.path.expanduser("~"), ".openjarvis")


def port():
    try:
        return int(os.environ.get("OJ_PORT") or 8017)
    except ValueError:
        return 8017


def adresse_ollama():
    return (os.environ.get("OJ_OLLAMA") or "http://127.0.0.1:11434").rstrip("/")


def adresse_telegram():
    return (os.environ.get("OJ_TELEGRAM_API") or "https://api.telegram.org").rstrip("/")


def chemin(*morceaux):
    return os.path.join(maison(), *morceaux)


def lire_reglage():
    try:
        with open(chemin("reglage.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire_reglage(d):
    os.makedirs(maison(), exist_ok=True)
    tmp = chemin("reglage.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, chemin("reglage.json"))


def lire_env(fichier):
    """Lit un fichier NOM=valeur. Ne leve jamais ; ne garde ni commentaire ni ligne vide."""
    d = {}
    try:
        with open(fichier, encoding="utf-8", errors="replace") as f:
            for ligne in f:
                ligne = ligne.strip()
                if not ligne or ligne.startswith("#") or "=" not in ligne:
                    continue
                nom, _, valeur = ligne.partition("=")
                nom = nom.strip()
                if nom.startswith("export "):
                    nom = nom[7:].strip()
                d[nom] = valeur.strip().strip('"').strip("'")
    except OSError:
        pass
    return d


def ecrire_env_service(d):
    """Fichier lu par le service seulement : droits 600, jamais affiche."""
    os.makedirs(maison(), exist_ok=True)
    tmp = chemin("service.env.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        for nom in sorted(d):
            f.write("%s=%s\n" % (nom, d[nom]))
    os.replace(tmp, chemin("service.env"))
    os.chmod(chemin("service.env"), 0o600)


def contexte_du_bot():
    """La fenetre de contexte que le cerveau du bot demande a Ollama (LLM_NUM_CTX de son .env, 8192 sinon)."""
    brut = lire_env(os.path.join(RACINE_BOT, ".env")).get("LLM_NUM_CTX") or ""
    return int(brut) if brut.isdigit() and 1024 <= int(brut) <= 32768 else CONTEXTE


def env_service_de_base(existant=None):
    d = dict(existant or {})
    d["JARVIS_NUM_CTX"] = str(contexte_du_bot())
    d["OPENJARVIS_NO_UPDATE_CHECK"] = "1"
    d["OPENJARVIS_HOME"] = maison()
    return d


# ------------------------------------------------------------------ le fichier de reglage d'OpenJarvis
def _toml(texte):
    return '"' + str(texte).replace("\\", "\\\\").replace('"', '\\"') + '"'


def texte_config(modele, ollama, port_ecoute, chats=None):
    """Le config.toml complet. chats = liste d'identifiants Telegram autorises (vide = Telegram coupe).
    Jamais de jeton ici : il reste dans service.env (droits 600)."""
    chats = [str(c).strip() for c in (chats or []) if str(c).strip()]
    lignes = [
        "# OpenJarvis pose a cote du bot par installer_openjarvis.py — ne pas editer a la main,",
        "# relancer plutot : python3 installer_openjarvis.py",
        "",
        "[engine]",
        'default = "ollama"',
        "",
        "[engine.ollama]",
        "host = " + _toml(ollama),
        "",
        "[intelligence]",
        "default_model = " + _toml(modele),
        "",
        "[agent]",
        'default_agent = "simple"',
        "default_system_prompt = " + _toml(CONSIGNE),
        "context_from_memory = false",
        "",
        "[tools]",
        'enabled = "think"',
        "",
        "[server]",
        'host = "127.0.0.1"',
        "port = %d" % int(port_ecoute),
        'agent = "simple"',
        "model = " + _toml(modele),
        "",
        "[analytics]",
        "enabled = false",
        "choice_recorded = true",
        "",
        "[channel]",
        "enabled = " + ("true" if chats else "false"),
        "default_channel = " + _toml("telegram" if chats else ""),
        'default_agent = "simple"',
    ]
    if chats:
        lignes += ["", "[channel.telegram]", "allowed_chat_ids = " + _toml(",".join(chats)), 'parse_mode = "Markdown"']
    return "\n".join(lignes) + "\n"


def ecrire_config(modele, chats=None):
    os.makedirs(maison(), exist_ok=True)
    cible = chemin("config.toml")
    texte = texte_config(modele, adresse_ollama(), port(), chats)
    if os.path.exists(cible):
        with open(cible, encoding="utf-8", errors="replace") as f:
            ancien = f.read()
        if ancien == texte:
            return False
        shutil.copy2(cible, cible + ".avant")
    with open(cible + ".tmp", "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(cible + ".tmp", cible)
    return True


def texte_unite(utilisateur, dossier_maison, home, port_ecoute):
    jarvis = os.path.join(dossier_maison, ".venv", "bin", "jarvis")
    return "\n".join([
        "[Unit]",
        "Description=OpenJarvis - assistant personnel local, pose a cote du bot",
        "After=network.target ollama.service",
        "",
        "[Service]",
        "Type=simple",
        "User=" + utilisateur,
        "Environment=HOME=" + home,
        "EnvironmentFile=-" + os.path.join(dossier_maison, "service.env"),
        "WorkingDirectory=" + dossier_maison,
        "ExecStart=%s serve --host 127.0.0.1 --port %d" % (jarvis, int(port_ecoute)),
        "Restart=on-failure",
        "RestartSec=20",
        "Nice=10",
        "MemoryMax=1500M",
        "",
        "[Install]",
        "WantedBy=multi-user.target",
        "",
    ])


# ------------------------------------------------------------------ petites aides
def _http_json(url, corps=None, delai=10):
    donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(url, data=donnees, headers={"Content-Type": "application/json"} if donnees else {})
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _go_libres(dossier):
    d = dossier
    while d and not os.path.exists(d):
        d = os.path.dirname(d)
    return shutil.disk_usage(d or "/").free / 1e9


def _memoire_disponible_go():
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for ligne in f:
                if ligne.startswith("MemAvailable:"):
                    return int(ligne.split()[1]) / 1048576.0
    except (OSError, ValueError, IndexError):
        pass
    return None


def _taille_mo(dossier):
    total = 0
    for racine, _, fichiers in os.walk(dossier):
        for nom in fichiers:
            try:
                total += os.lstat(os.path.join(racine, nom)).st_size
            except OSError:
                pass
    return total / 1048576.0


def port_occupe(numero):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.5)
    try:
        return s.connect_ex(("127.0.0.1", int(numero))) == 0
    finally:
        s.close()


def modeles_ollama():
    """Liste des modeles presents dans Ollama ; None si Ollama ne repond pas."""
    try:
        d = _http_json(adresse_ollama() + "/api/tags", delai=6)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    return [m.get("name") or m.get("model") for m in (d.get("models") or []) if (m.get("name") or m.get("model"))]


def choisir_modele(presents, voulu=None):
    """Le modele demande s'il est la, sinon le prefere, sinon le premier present, sinon None."""
    presents = [p for p in (presents or []) if p]
    if voulu and voulu in presents:
        return voulu
    if MODELE_PREFERE in presents:
        return MODELE_PREFERE
    return presents[0] if presents else None


def _sudo(*commande):
    if SANS_SYSTEMD:
        return True
    prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
    try:
        return subprocess.run(prefixe + list(commande), timeout=90, capture_output=True).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def service_actif():
    if SANS_SYSTEMD:
        return port_occupe(port())
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", SERVICE], timeout=20, capture_output=True).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def relancer_service():
    if SANS_SYSTEMD:
        print("Service non relance (SANS_REDEMARRAGE=1).")
        return True
    ok = _sudo("systemctl", "restart", SERVICE)
    if not ok:
        print("ATTENTION : le service n'a pas pu etre relance. A lancer : sudo systemctl restart " + SERVICE)
    return ok


def attendre_serveur(secondes=90):
    fin = time.time() + secondes
    while time.time() < fin:
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/health" % port(), timeout=3) as r:
                if r.status == 200:
                    return True
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(2)
    return False


# ------------------------------------------------------------------ la pose
def trouver_uv():
    for candidat in (shutil.which("uv"), os.path.expanduser("~/.local/bin/uv"), os.path.expanduser("~/.cargo/bin/uv")):
        if candidat and os.path.exists(candidat):
            return candidat
    return None


def installer_uv():
    print("Outil uv absent : installation dans ~/.local/bin (rien n'est change au Python du VPS)...")
    try:
        r = subprocess.run("curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh", shell=True, timeout=300, capture_output=True, text=True)
    except (OSError, subprocess.SubprocessError) as e:
        print("Installation de uv impossible : %s" % e)
        return None
    if r.returncode != 0:
        print("Installation de uv refusee : " + (r.stderr or r.stdout or "")[-300:])
        return None
    return trouver_uv()


def membres_a_garder(noms):
    """Filtre les chemins de l'archive : seulement ceux de GARDES, jamais un chemin qui sort du dossier."""
    bons = []
    for nom in noms:
        if not nom.startswith(PREFIXE):
            continue
        relatif = nom[len(PREFIXE):]
        if not relatif or relatif.startswith("/") or ".." in relatif.split("/"):
            continue
        if any(relatif == g or (g.endswith("/") and relatif.startswith(g)) for g in GARDES):
            bons.append(nom)
    return bons


def telecharger_sources():
    os.makedirs(maison(), exist_ok=True)
    paquet = chemin("openjarvis.tar.gz")
    print("Telechargement d'OpenJarvis (version figee %s)..." % COMMIT[:10])
    try:
        with urllib.request.urlopen(ARCHIVE, timeout=180) as r, open(paquet, "wb") as f:
            shutil.copyfileobj(r, f)
    except (OSError, urllib.error.URLError) as e:
        print("Telechargement impossible : %s" % e)
        return False
    neuf = chemin("src.neuf")
    shutil.rmtree(neuf, ignore_errors=True)
    os.makedirs(neuf)
    try:
        with tarfile.open(paquet, "r:gz") as tar:
            gardes = set(membres_a_garder(tar.getnames()))
            for membre in tar.getmembers():
                if membre.name not in gardes or not (membre.isfile() or membre.isdir()):
                    continue
                membre.name = membre.name[len(PREFIXE):]
                tar.extract(membre, neuf)
    except (OSError, tarfile.TarError) as e:
        print("Archive illisible : %s" % e)
        return False
    finally:
        try:
            os.remove(paquet)
        except OSError:
            pass
    if not os.path.exists(os.path.join(neuf, "pyproject.toml")):
        print("Archive incomplete : pyproject.toml manquant.")
        return False
    shutil.rmtree(chemin("src"), ignore_errors=True)
    os.replace(neuf, chemin("src"))
    return True


def installer_paquet(uv):
    venv = chemin(".venv")
    python = os.path.join(venv, "bin", "python")
    etapes = []
    if not os.path.exists(python):
        etapes.append([uv, "venv", "-q", "--python", "3.11", venv])
    etapes.append([uv, "pip", "install", "-q", "--python", python, chemin("src") + "[server]"])
    for commande in etapes:
        print("  " + " ".join(commande[1:4]) + " ...")
        try:
            r = subprocess.run(commande, timeout=1500, capture_output=True, text=True)
        except (OSError, subprocess.SubprocessError) as e:
            print("Echec : %s" % e)
            return False
        if r.returncode != 0:
            print("Echec : " + (r.stderr or r.stdout or "")[-600:])
            return False
    return os.path.exists(os.path.join(venv, "bin", "jarvis"))


def poser_service():
    texte = texte_unite(getpass.getuser(), maison(), os.path.expanduser("~"), port())
    local = chemin(SERVICE)
    with open(local, "w", encoding="utf-8") as f:
        f.write(texte)
    if SANS_SYSTEMD:
        print("Service ecrit dans %s, non installe (SANS_REDEMARRAGE=1)." % local)
        return True
    if not _sudo("cp", local, UNITE):
        print("ATTENTION : le service n'a pas pu etre installe (sudo refuse). A lancer : sudo cp %s %s" % (local, UNITE))
        return False
    _sudo("systemctl", "daemon-reload")
    _sudo("systemctl", "enable", SERVICE)
    return _sudo("systemctl", "restart", SERVICE)


def poser():
    print("OpenJarvis a cote du bot : verification avant de poser quoi que ce soit.")
    libres = _go_libres(maison())
    memoire = _memoire_disponible_go()
    print("Disque libre : %.1f Go. Memoire disponible : %s." % (libres, ("%.1f Go" % memoire) if memoire is not None else "non lue"))
    if libres < DISQUE_MINI_GO:
        print("Pas assez de place : il faut %.0f Go libres (la pose en prend environ 0,6). Rien n'a ete pose." % DISQUE_MINI_GO)
        print("OPENJARVIS_POSE : refuse.")
        return 1
    presents = modeles_ollama()
    if presents is None:
        print("Ollama ne repond pas sur %s : l'assistant n'aurait aucun modele. Rien n'a ete pose." % adresse_ollama())
        print("OPENJARVIS_POSE : refuse.")
        return 1
    modele = choisir_modele(presents, os.environ.get("OJ_MODELE"))
    if not modele:
        print("Ollama repond mais n'a aucun modele. Rien n'a ete pose.")
        print("OPENJARVIS_POSE : refuse.")
        return 1
    print("Modele local retenu : %s (deja dans Ollama, rien a telecharger)." % modele)
    if port_occupe(port()) and not (os.path.exists(chemin(".venv")) and service_actif()):
        print("Le port %d est deja pris par un autre programme. Rien n'a ete pose." % port())
        print("OPENJARVIS_POSE : refuse.")
        return 1
    uv = trouver_uv() or installer_uv()
    if not uv:
        print("OPENJARVIS_POSE : refuse.")
        return 1
    if not telecharger_sources():
        print("OPENJARVIS_POSE : refuse.")
        return 1
    print("Installation dans son propre Python 3.11 (une a trois minutes la premiere fois)...")
    if not installer_paquet(uv):
        print("OPENJARVIS_POSE : refuse.")
        return 1
    reglage = lire_reglage()
    reglage.update({"modele": modele, "commit": COMMIT, "pose_le": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())})
    ecrire_reglage(reglage)
    ecrire_config(modele, reglage.get("chats") if reglage.get("telegram") else None)
    ecrire_env_service(env_service_de_base(lire_env(chemin("service.env"))))
    print("Reglage ecrit : agent simple sans outil, ecoute sur 127.0.0.1:%d seulement, statistiques d'usage coupees." % port())
    print("Place prise sur le disque : %.0f Mo." % _taille_mo(maison()))
    if not poser_service():
        print("OPENJARVIS_POSE : pose, service non lance.")
        return 1
    if SANS_SYSTEMD:
        print("OPENJARVIS_POSE : en place (service non lance, mode essai).")
        return 0
    if not attendre_serveur():
        print("Le service ne repond pas encore. Voir : sudo journalctl -u %s -n 30 --no-pager" % SERVICE)
        print("OPENJARVIS_POSE : pose, service muet.")
        return 1
    print("OPENJARVIS_POSE : en place.")
    print("Le bot, son chat Telegram et ses services n'ont pas ete touches.")
    return essai()


# ------------------------------------------------------------------ l'essai
def essai():
    reglage = lire_reglage()
    modele = reglage.get("modele") or MODELE_PREFERE
    try:
        delai = int(os.environ.get("OJ_ESSAI_S") or 600)
    except ValueError:
        delai = 600
    if not port_occupe(port()):
        print("L'assistant ne tourne pas (rien sur le port %d). A lancer : sudo systemctl restart %s" % (port(), SERVICE))
        print("OPENJARVIS_ESSAI : pas de reponse.")
        return 1
    print("Question posee a l'assistant (%s), attente %d s au plus..." % (modele, delai))
    debut = time.time()
    try:
        d = _http_json("http://127.0.0.1:%d/v1/chat/completions" % port(),
                       {"model": modele, "messages": [{"role": "user", "content": "Reponds en une phrase courte : combien font 17 x 23 ?"}]}, delai=delai)
        texte = (((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    except (OSError, ValueError, urllib.error.URLError) as e:
        print("Pas de reponse apres %.0f s : %s" % (time.time() - debut, str(e)[:200]))
        print("OPENJARVIS_ESSAI : pas de reponse.")
        return 1
    duree = time.time() - debut
    if not texte:
        print("Reponse vide apres %.0f s." % duree)
        print("OPENJARVIS_ESSAI : pas de reponse.")
        return 1
    print("Reponse en %.0f s : %s" % (duree, texte[:300]))
    print("Le calcul (17 x 23 = 391) est %s." % ("juste" if "391" in texte.replace(" ", "") else "FAUX ou absent"))
    if duree > 60:
        print("C'est lent : plus d'une minute pour une phrase. Sur Telegram, chaque message attendra autant.")
    print("OPENJARVIS_ESSAI : il repond.")
    return 0


# ------------------------------------------------------------------ Telegram : un deuxieme bot
FORME_JETON = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,}$")


def jeton_valide(jeton):
    return bool(FORME_JETON.match(jeton or ""))


def jetons_du_bot(env_bot):
    return {v for n, v in env_bot.items() if n in ("TELEGRAM_TOKEN", "TELEGRAM_BOT_TOKEN") and v}


def chats_du_bot(env_bot):
    """Les conversations autorisees = celles deja autorisees pour le chat du bot. Jamais « tout le monde »."""
    chats = []
    for nom in ("TELEGRAM_CHAT", "TELEGRAM_CHAT_ID"):
        for morceau in (env_bot.get(nom) or "").replace(";", ",").split(","):
            morceau = morceau.strip()
            if re.match(r"^-?\d+$", morceau) and morceau not in chats:
                chats.append(morceau)
    return chats


def refus_jeton(jeton, env_bot):
    """Raison du refus, ou None si le jeton peut etre pose."""
    if not jeton_valide(jeton):
        return "ce n'est pas la forme d'un jeton Telegram (des chiffres, deux-points, puis une longue suite de lettres)."
    if jeton in jetons_du_bot(env_bot):
        return ("c'est le jeton du bot de trading. Deux programmes ne peuvent pas ecouter le meme bot Telegram : "
                "le chat du bot se couperait. Il faut un DEUXIEME bot, cree dans BotFather.")
    if not chats_du_bot(env_bot):
        return ("aucun identifiant de conversation trouve dans le .env du bot (TELEGRAM_CHAT). Sans lui, "
                "n'importe qui pourrait parler a l'assistant : je ne le branche pas.")
    return None


def brancher_telegram():
    if not os.path.exists(os.path.join(chemin(".venv"), "bin", "jarvis")):
        print("OpenJarvis n'est pas pose. A lancer d'abord : python3 installer_openjarvis.py")
        return 1
    env_bot = lire_env(os.path.join(RACINE_BOT, ".env"))
    print("Il faut le jeton d'un DEUXIEME bot Telegram (BotFather > /newbot). La saisie est masquee : rien ne s'affiche.")
    if os.environ.get("OJ_JETON_STDIN") == "1":
        jeton = sys.stdin.readline().strip()
    else:
        try:
            jeton = getpass.getpass("Jeton du deuxieme bot : ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSaisie abandonnee. Rien n'a ete change.")
            return 1
    raison = refus_jeton(jeton, env_bot)
    if raison:
        print("Refuse : " + raison)
        print("OPENJARVIS_TELEGRAM : refuse.")
        return 1
    try:
        d = _http_json(adresse_telegram() + "/bot" + jeton + "/getMe", delai=15)
        nom = "@" + str((d.get("result") or {}).get("username") or "?") if d.get("ok") else None
    except (OSError, ValueError, urllib.error.URLError):
        nom = None
    if not nom:
        print("Refuse : Telegram ne reconnait pas ce jeton. Rien n'a ete change.")
        print("OPENJARVIS_TELEGRAM : refuse.")
        return 1
    chats = chats_du_bot(env_bot)
    env = env_service_de_base(lire_env(chemin("service.env")))
    env["TELEGRAM_BOT_TOKEN"] = jeton
    ecrire_env_service(env)
    reglage = lire_reglage()
    reglage.update({"telegram": True, "chats": chats, "bot": nom})
    ecrire_reglage(reglage)
    ecrire_config(reglage.get("modele") or MODELE_PREFERE, chats)
    print("Deuxieme bot reconnu par Telegram : %s. Jeton range dans ~/.openjarvis/service.env (droits 600), jamais affiche." % nom)
    print("Seule ta conversation habituelle est autorisee (%d identifiant) ; les autres sont ignorees." % len(chats))
    relancer_service()
    print("Le chat Telegram du bot (chat_naturel.service) n'a pas ete touche : il continue comme avant.")
    print("Ouvre %s dans Telegram, appuie sur Demarrer, puis ecris-lui." % nom)
    print("OPENJARVIS_TELEGRAM : branche.")
    return 0


def debrancher_telegram():
    reglage = lire_reglage()
    env = lire_env(chemin("service.env"))
    env.pop("TELEGRAM_BOT_TOKEN", None)
    ecrire_env_service(env_service_de_base(env))
    reglage.update({"telegram": False})
    reglage.pop("bot", None)
    ecrire_reglage(reglage)
    ecrire_config(reglage.get("modele") or MODELE_PREFERE, None)
    relancer_service()
    print("Telegram debranche de l'assistant, jeton efface du VPS. L'assistant reste pose.")
    print("OPENJARVIS_TELEGRAM : debranche.")
    return 0


# ------------------------------------------------------------------ etat et retrait
def _memoire_service_mo():
    if SANS_SYSTEMD:
        return None
    try:
        r = subprocess.run(["systemctl", "show", SERVICE, "-p", "MemoryCurrent", "--value"], timeout=20, capture_output=True, text=True)
        return int(r.stdout.strip()) / 1048576.0
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def etat():
    pose = os.path.exists(os.path.join(chemin(".venv"), "bin", "jarvis"))
    if not pose:
        print("OpenJarvis n'est pas pose sur cette machine.")
        print("OPENJARVIS_ETAT : absent.")
        return 0
    reglage = lire_reglage()
    print("OpenJarvis pose dans %s (version figee %s, le %s)." % (maison(), str(reglage.get("commit") or "?")[:10], reglage.get("pose_le") or "?"))
    print("Place sur le disque : %.0f Mo. Modele : %s." % (_taille_mo(maison()), reglage.get("modele") or "?"))
    actif = service_actif()
    memoire = _memoire_service_mo()
    print("Service %s : %s%s." % (SERVICE, "actif" if actif else "ARRETE", (", %.0f Mo de memoire" % memoire) if (actif and memoire) else ""))
    print("Ecoute : 127.0.0.1:%d seulement (%s)." % (port(), "repond" if port_occupe(port()) else "ne repond pas"))
    if reglage.get("telegram") and lire_env(chemin("service.env")).get("TELEGRAM_BOT_TOKEN"):
        print("Telegram : branche sur %s, %d conversation autorisee." % (reglage.get("bot") or "?", len(reglage.get("chats") or [])))
    else:
        print("Telegram : non branche (python3 installer_openjarvis.py jeton).")
    print("Outils de l'assistant : aucun. Statistiques d'usage : coupees. Bot de trading : non relie.")
    print("OPENJARVIS_ETAT : %s." % ("actif" if actif else "arrete"))
    return 0


def retirer():
    if not SANS_SYSTEMD:
        _sudo("systemctl", "stop", SERVICE)
        _sudo("systemctl", "disable", SERVICE)
        _sudo("rm", "-f", UNITE)
        _sudo("systemctl", "daemon-reload")
    if os.path.isdir(maison()):
        shutil.rmtree(maison(), ignore_errors=True)
    reste = os.path.exists(maison())
    print("OpenJarvis retire : service arrete et efface, dossier %s %s." % (maison(), "PAS entierement efface" if reste else "efface (jeton compris)"))
    print("Le bot, son chat Telegram, Ollama et son modele n'ont pas ete touches.")
    print("OPENJARVIS_RETRAIT : %s." % ("incomplet" if reste else "fait"))
    return 1 if reste else 0


def main(argv):
    mode = " ".join(argv[1:]).strip().lower()
    if mode in ("", "poser"):
        return poser()
    if mode == "essai":
        return essai()
    if mode == "etat":
        return etat()
    if mode == "jeton":
        return brancher_telegram()
    if mode == "telegram off":
        return debrancher_telegram()
    if mode == "retirer":
        return retirer()
    print("Usage : python3 installer_openjarvis.py [essai|etat|jeton|telegram off|retirer]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
