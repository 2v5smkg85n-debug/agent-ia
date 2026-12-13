#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""installer_agents_mille.py — installe les 1000 agents d'observation a cote du bot (6/12/2026)
et, depuis le 9/12/2026, les 70 veilleurs (agents n° 1001 a 1070) qui tournent dans le meme service.

Ce que fait ce script, et rien d'autre :
  1. controle le dossier du bot (paper_trading.py et source_kraken.py presents, Python assez recent) ;
  2. telecharge les six fichiers du module (agents_mille.py, agents_mille_calculs.py, agents_mille_metiers.py,
     agents_veille.py, agents_veille_metiers.py, agents_mille_archive.py) depuis GitHub, a la version exacte donnee en argument, dans un
     dossier d'essai ;
  3. verifie qu'ils se compilent, que le catalogue compte bien 1000 metiers differents et qu'il y a bien
     70 veilleurs differents ;
  4. les pose dans le dossier du bot (une version precedente est gardee de cote) ;
  5. cree un service a part, agents_mille.service, en priorite basse (Nice=19, disque en « idle », 30 % d'un coeur au
     plus, memoire plafonnee), le demarre et verifie qu'il tourne ;
  6. si quelque chose echoue, remet tout comme avant et le dit.
Il ne touche ni a paper_trading.py, ni a paper_trading.service, ni a .env, ni a aucun fichier du bot.
Sans droit « sudo » sans mot de passe : les fichiers sont poses, le service n'est pas cree, et le script le dit.

Installer (depuis ~/agent-ia) : python3 installer_agents_mille.py <version : 40 caracteres>
Version d'avant               : python3 installer_agents_mille.py precedent      (remet les fichiers d'avant la
                                derniere installation et relance le service ; garde les comptes rendus)
Revenir en arriere            : python3 installer_agents_mille.py annuler        (garde les comptes rendus)
Tout enlever                  : python3 installer_agents_mille.py annuler tout
Sans service                  : SANS_SERVICE=1 python3 installer_agents_mille.py <version>
"""
import getpass
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
DEPOT = "https://raw.githubusercontent.com/2v5smkg85n-debug/agent-ia"
FICHIERS = ["agents_mille.py", "agents_mille_calculs.py", "agents_mille_metiers.py",
            "agents_veille.py", "agents_veille_metiers.py", "agents_mille_archive.py",
            "agents_mille_donnees.py"]           # 13/12/2026 (soir) : ecart achat-vente, contrats a terme, univers large
REQUIS = ["paper_trading.py", "source_kraken.py"]
ETAT = os.path.join(RACINE, "agents_mille_etat")
POSE = os.path.join(ETAT, "installation")
ESSAI = os.path.join(POSE, "essai")
AVANT = os.path.join(POSE, "avant")              # ce qu'il y avait avant la toute premiere installation
PRECEDENT = os.path.join(POSE, "precedent")      # ce qu'il y avait avant cette installation-ci
FICHE = os.path.join(POSE, "fiche.json")
SERVICE = "agents_mille.service"
SERVICE_BOT = "paper_trading.service"
DOSSIER_UNITES = os.environ.get("DOSSIER_UNITES") or "/etc/systemd/system"
UNITE = os.path.join(DOSSIER_UNITES, SERVICE)


def unite():
    """Le texte du service : priorite basse, ressources plafonnees, relance douce."""
    return "\n".join([
        "[Unit]",
        "Description=Les 1000 agents d'observation du bot (aucun droit d'ouvrir une position)",
        "After=network-online.target",
        "Wants=network-online.target",
        "",
        "[Service]",
        "Type=simple",
        f"User={getpass.getuser()}",
        f"WorkingDirectory={RACINE}",
        f"ExecStart={sys.executable} {os.path.join(RACINE, 'agents_mille.py')} boucle",
        f"EnvironmentFile=-{os.path.join(ETAT, 'reglages.env')}",
        "Environment=PYTHONUNBUFFERED=1",
        "Nice=19",
        "IOSchedulingClass=idle",
        "CPUQuota=30%",
        "MemoryMax=1500M",                      # 13/12/2026 : historique long (un tour mesure a 0,4 Go, 500M avant)
        "Restart=always",
        "RestartSec=120",
        "",
        "[Install]",
        "WantedBy=multi-user.target",
        ""])


def _sudo(*cmd, delai=120):
    """True si la commande, lancee par sudo sans mot de passe (ou directement si on est deja root), a reussi."""
    try:
        prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
        return subprocess.run(prefixe + list(cmd), timeout=delai, capture_output=True).returncode == 0
    except Exception:
        return False


def _actif(service=SERVICE):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", service], timeout=20).returncode == 0
    except Exception:
        return False


def _lire_fiche():
    try:
        with open(FICHE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _telecharger(version):
    """Met les fichiers du module dans le dossier d'essai. Rend None, ou le message d'erreur."""
    shutil.rmtree(ESSAI, ignore_errors=True)
    os.makedirs(ESSAI)
    source = os.environ.get("SOURCE")            # essais : un dossier local a la place de GitHub
    for nom in FICHIERS:
        cible = os.path.join(ESSAI, nom)
        try:
            if source:
                shutil.copyfile(os.path.join(source, nom), cible)
            else:
                req = urllib.request.Request(f"{DEPOT}/{version}/{nom}", headers={"User-Agent": "agent-ia/1.0"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    contenu = r.read()
                with open(cible, "wb") as f:
                    f.write(contenu)
        except Exception as e:
            return f"{nom} n'a pas pu etre telecharge ({str(e)[:120]})"
        if os.path.getsize(cible) < 2000:
            return f"{nom} est trop court pour etre le bon fichier"
    return None


def _controler(dossier):
    """Les fichiers se compilent-ils, y a-t-il 1000 metiers et 70 veilleurs differents ? None ou le message."""
    for nom in FICHIERS:
        try:
            with open(os.path.join(dossier, nom), encoding="utf-8") as f:
                compile(f.read(), nom, "exec")   # controle de syntaxe seul, aucun fichier ecrit
        except Exception as e:
            return f"{nom} ne se compile pas ({str(e)[:120]})"
    code = ("import agents_mille_metiers as m; c = m.catalogue(); "
            "print('CATALOGUE', len(c), len({a['intitule'] for a in c}), len({a['question'] for a in c}))")
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=dossier, capture_output=True, text=True, timeout=180)
    except Exception as e:
        return f"le catalogue ne repond pas ({str(e)[:120]})"
    lignes = (r.stdout or "").strip().splitlines()
    if r.returncode != 0 or not lignes or lignes[-1] != "CATALOGUE 1000 1000 1000":
        return "le catalogue ne compte pas 1000 metiers differents (" + ((r.stderr or r.stdout or "").strip()[-160:] or "aucune reponse") + ")"
    code = ("import agents_veille, agents_veille_metiers as m; c = m.catalogue(); "
            "print('VEILLEURS', len(c), len({v['id'] for v in c}), len({v['metier'] for v in c}), "
            "len({v['question'] for v in c}), min(v['id'] for v in c), max(v['id'] for v in c))")
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=dossier, capture_output=True, text=True, timeout=180)
    except Exception as e:
        return f"la liste des veilleurs ne repond pas ({str(e)[:120]})"
    lignes = (r.stdout or "").strip().splitlines()
    if r.returncode != 0 or not lignes or lignes[-1] != "VEILLEURS 70 70 70 70 1001 1070":
        return "il n'y a pas 70 veilleurs differents (" + ((r.stderr or r.stdout or "").strip()[-160:] or "aucune reponse") + ")"
    return None


def _garder(dossier):
    """Copie dans `dossier` les fichiers du module deja presents. Rend la liste de ceux qui existaient."""
    shutil.rmtree(dossier, ignore_errors=True)
    os.makedirs(dossier)
    presents = []
    for nom in FICHIERS:
        chemin = os.path.join(RACINE, nom)
        if os.path.isfile(chemin):
            shutil.copy2(chemin, os.path.join(dossier, nom))
            presents.append(nom)
    return presents


def _remettre(dossier, presents):
    """Remet les fichiers gardes dans `dossier` ; ceux qui n'existaient pas sont enleves."""
    for nom in FICHIERS:
        chemin = os.path.join(RACINE, nom)
        if nom in presents and os.path.isfile(os.path.join(dossier, nom)):
            shutil.copy2(os.path.join(dossier, nom), chemin)
        elif os.path.isfile(chemin):
            os.remove(chemin)


def _essai_a_blanc(veilleurs=True):
    """Le module pose repond-il ? (commande « liste », sans reseau ; et « liste veilleurs » s'ils sont poses)"""
    try:
        r = subprocess.run([sys.executable, "-B", os.path.join(RACINE, "agents_mille.py"), "liste"], cwd=RACINE,
                           capture_output=True, text=True, timeout=180)
        if r.returncode != 0 or "1000 agents" not in (r.stdout or ""):
            return False
        if not veilleurs:
            return True
        r = subprocess.run([sys.executable, "-B", os.path.join(RACINE, "agents_mille.py"), "liste", "veilleurs"], cwd=RACINE,
                           capture_output=True, text=True, timeout=180)
        return r.returncode == 0 and "70 veilleurs" in (r.stdout or "")
    except Exception:
        return False


def _enlever_service():
    """Arrete et enleve le service. True si plus rien ne reste (ou s'il n'y avait rien)."""
    if not os.path.isfile(UNITE) and not _actif():
        return True
    _sudo("systemctl", "disable", "--now", SERVICE)
    _sudo("rm", "-f", UNITE)
    _sudo("systemctl", "daemon-reload")
    return not os.path.isfile(UNITE) and not _actif()


def _poser_service(existait):
    """Cree (ou met a jour) et demarre le service. Rend 'marche', 'sans_sudo' ou 'echec'."""
    if os.environ.get("SANS_SERVICE") == "1":
        return "sans_sudo"
    if not _sudo("true", delai=20):
        return "sans_sudo"
    brouillon = os.path.join(POSE, SERVICE)
    with open(brouillon, "w", encoding="utf-8") as f:
        f.write(unite())
    if existait:
        shutil.copy2(UNITE, os.path.join(PRECEDENT, SERVICE))
    if not _sudo("cp", brouillon, UNITE) or not _sudo("chmod", "644", UNITE) or not _sudo("systemctl", "daemon-reload"):
        return "echec"
    if not _sudo("systemctl", "enable", SERVICE) or not _sudo("systemctl", "restart", SERVICE):
        return "echec"
    time.sleep(int(os.environ.get("ATTENTE_S", "15")))
    return "marche" if _actif() else "echec"


def _oter_caches():
    cache = os.path.join(RACINE, "__pycache__")
    for nom in (os.listdir(cache) if os.path.isdir(cache) else []):
        if nom.startswith(("agents_mille", "agents_veille")) and nom.endswith(".pyc"):
            os.remove(os.path.join(cache, nom))


def precedent():
    """Remet les fichiers d'avant la derniere installation et relance le service. Les comptes rendus restent."""
    fiche = _lire_fiche()
    gardes = (fiche or {}).get("precedent")
    if not fiche or not gardes or not all(os.path.isfile(os.path.join(PRECEDENT, nom)) for nom in gardes):
        print("Rien a remettre : aucune version precedente n'est gardee de cote. Rien n'a ete change.")
        return 1
    actuels = _garder(ESSAI)                           # de quoi revenir si la version d'avant ne repond pas
    _remettre(PRECEDENT, gardes)
    _oter_caches()
    if not _essai_a_blanc(veilleurs="agents_veille.py" in gardes):
        _remettre(ESSAI, actuels)
        shutil.rmtree(ESSAI, ignore_errors=True)
        print("ARRET : la version precedente ne repond pas ; la version actuelle a ete laissee en place. Rien n'a ete change.")
        return 1
    shutil.rmtree(ESSAI, ignore_errors=True)
    fiche.update({"version": fiche.get("version_precedente") or "precedente", "date": time.strftime("%Y-%m-%d %H:%M:%S")})
    with open(FICHE, "w", encoding="utf-8") as f:
        json.dump(fiche, f)
    print("Fichiers de la version precedente remis : " + ", ".join(gardes) + ".")
    if "agents_veille.py" not in gardes:
        print("Les 70 veilleurs sont enleves ; leurs comptes rendus restent dans agents_mille_etat/veilleurs/.")
    if os.path.isfile(UNITE):
        if not _sudo("systemctl", "restart", SERVICE):
            print(f"ATTENTION : le service n'a pas pu etre relance (sudo demande un mot de passe). A lancer : sudo systemctl restart {SERVICE}")
            return 1
        time.sleep(int(os.environ.get("ATTENTE_S", "15")))
        if not _actif():
            print(f"ATTENTION : le service ne tourne pas apres la relance (sudo systemctl status {SERVICE}).")
            return 1
        print(f"{SERVICE} relance et en marche.")
    else:
        print("Aucun service a relancer.")
    print(f"Le bot n'a pas ete touche ({SERVICE_BOT} : {'en marche' if _actif(SERVICE_BOT) else 'pas en marche'}).")
    print("AGENTS_MILLE_VERSION_PRECEDENTE : la version d'avant est en place.")
    return 0


def annuler(tout=False):
    fiche = _lire_fiche()
    restes = [nom for nom in FICHIERS if os.path.isfile(os.path.join(RACINE, nom))]
    if not fiche and not restes and not os.path.isfile(UNITE) and not (tout and os.path.isdir(ETAT)):
        print("Rien a annuler : les 1000 agents ne sont pas installes ici.")
        return 0
    if not _enlever_service():
        print("ATTENTION : le service n'a pas pu etre enleve (sudo demande un mot de passe). Rien d'autre n'a ete change.")
        print(f"A lancer : sudo systemctl disable --now {SERVICE} ; sudo rm -f {UNITE} ; sudo systemctl daemon-reload")
        print("Puis relancer : python3 installer_agents_mille.py annuler")
        return 1
    _remettre(AVANT, (fiche or {}).get("avant") or [])
    _oter_caches()
    if tout:
        shutil.rmtree(ETAT, ignore_errors=True)
        print("Dossier agents_mille_etat/ enleve (bougies gardees, comptes rendus, propositions).")
    else:
        shutil.rmtree(POSE, ignore_errors=True)
        print("Les comptes rendus restent dans agents_mille_etat/ (pour tout enlever : python3 installer_agents_mille.py annuler tout).")
    print(f"Le bot n'a pas ete touche ({SERVICE_BOT} : {'en marche' if _actif(SERVICE_BOT) else 'pas en marche'}).")
    print("AGENTS_MILLE_ANNULES : service arrete et enleve, fichiers du module enleves.")
    return 0


def installer(version):
    if sys.version_info < (3, 8):
        print("ARRET : il faut Python 3.8 ou plus recent. Rien n'a ete change.")
        return 1
    local = bool(os.environ.get("SOURCE"))
    if not local and (len(version) != 40 or any(c not in "0123456789abcdef" for c in version)):
        print("ARRET : il faut donner la version exacte (40 caracteres) : python3 installer_agents_mille.py <version>. Rien n'a ete change.")
        return 1
    for nom in REQUIS:
        if not os.path.isfile(os.path.join(RACINE, nom)):
            print(f"ARRET : {nom} introuvable dans {RACINE}. Ce n'est pas le dossier du bot, ou le bot n'est pas a jour. Rien n'a ete change.")
            return 1
    bot_avant = _actif(SERVICE_BOT)
    os.makedirs(POSE, exist_ok=True)

    erreur = _telecharger(version) or _controler(ESSAI)
    if erreur:
        shutil.rmtree(ESSAI, ignore_errors=True)
        print(f"ARRET : {erreur}. Rien n'a ete change.")
        return 1
    print("Fichiers telecharges et controles : 1000 metiers differents, 70 veilleurs differents.")

    fiche = _lire_fiche()
    premiere = fiche is None
    presents = _garder(PRECEDENT)
    service_existait = os.path.isfile(UNITE)
    if premiere:
        _garder(AVANT)
        fiche = {"avant": presents, "service_avant": service_existait}
    fiche_precedente = dict(fiche)
    fiche.update({"version": version or "locale", "date": time.strftime("%Y-%m-%d %H:%M:%S"),
                  "precedent": presents, "version_precedente": fiche_precedente.get("version")})
    with open(FICHE, "w", encoding="utf-8") as f:
        json.dump(fiche, f)

    def retour(raison):
        _remettre(PRECEDENT, presents)
        if service_existait and os.path.isfile(os.path.join(PRECEDENT, SERVICE)):
            _sudo("cp", os.path.join(PRECEDENT, SERVICE), UNITE)
            _sudo("systemctl", "daemon-reload")
            _sudo("systemctl", "restart", SERVICE)
            time.sleep(5)
            suite = "la version precedente a ete remise" + (" et son service tourne." if _actif() else f". ATTENTION : son service ne tourne pas (sudo systemctl status {SERVICE}).")
        else:
            propre = _enlever_service()
            fait = "les fichiers d'avant ont ete remis, le service nouveau a ete enleve." if presents else "tout a ete enleve."
            suite = fait if propre else f"les fichiers ont ete remis comme avant. ATTENTION : le service reste a enlever (sudo systemctl disable --now {SERVICE})."
        if premiere:
            shutil.rmtree(POSE, ignore_errors=True)
        else:
            if os.path.isfile(os.path.join(POSE, SERVICE)):
                os.remove(os.path.join(POSE, SERVICE))
            with open(FICHE, "w", encoding="utf-8") as f:
                json.dump(fiche_precedente, f)       # la fiche redit la version qui est reellement en place
        print(f"RETOUR ARRIERE : {raison} ; {suite}")
        print(f"Le bot n'a pas ete touche ({SERVICE_BOT} : {'en marche' if _actif(SERVICE_BOT) else 'pas en marche'}).")
        return 1

    for nom in FICHIERS:
        shutil.copyfile(os.path.join(ESSAI, nom), os.path.join(RACINE, nom))
    shutil.rmtree(ESSAI, ignore_errors=True)
    if not _essai_a_blanc():
        return retour("le module pose ne repond pas")
    print("Module pose dans le dossier du bot : agents_mille.py repond, les 70 veilleurs aussi.")

    etat = _poser_service(service_existait)
    if etat == "echec":
        return retour("le service ne demarre pas")
    if bot_avant and not _actif(SERVICE_BOT):
        print(f"ATTENTION : {SERVICE_BOT} tournait avant et ne tourne plus. Ce script n'y a pas touche ; a verifier : sudo systemctl status {SERVICE_BOT}")
    else:
        print(f"Le bot n'a pas ete touche ({SERVICE_BOT} : {'en marche' if bot_avant else 'pas en marche'}, comme avant).")
    if etat == "sans_sudo":
        print("SERVICE NON CREE : sudo demande un mot de passe (ou SANS_SERVICE=1). Les agents ne tournent donc pas tout seuls.")
        print("A la main, sans service : python3 agents_mille.py tour ; python3 agents_mille.py generale ; python3 agents_mille.py rapport")
        print("Les veilleurs, a la main : python3 agents_mille.py veille")
        print("AGENTS_MILLE_POSES_SANS_SERVICE : fichiers en place, aucun service.")
        return 0
    print(f"{SERVICE} cree et en marche (priorite basse : Nice=19, disque idle, 30 % d'un coeur au plus).")
    print("Premier passage : environ 4 a 10 minutes (une centaine de demandes a Kraken, espacees). Ensuite un passage par heure.")
    print("Lire le compte rendu : python3 agents_mille.py rapport")
    print("Les 70 veilleurs (n° 1001 a 1070) font un releve apres chaque passage ; en demander un tout de suite : python3 agents_mille.py veille")
    print("Revenir a la version d'avant : python3 installer_agents_mille.py precedent")
    print("AGENTS_MILLE_INSTALLES : 1000 agents et 70 veilleurs en observation. Aucun ne peut ouvrir de position.")
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "precedent":
        sys.exit(precedent())
    if args and args[0] == "annuler":
        sys.exit(annuler(tout=(len(args) > 1 and args[1] == "tout")))
    sys.exit(installer(args[0].strip().lower() if args else ""))
