#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""installer_ameliorations_13_12.py — tout ce qui a ete demande le 13/12/2026, en une seule commande.

Huit etapes independantes : si l'une echoue, elle est annulee et dite, les autres continuent.
  1. AGENTS      met a jour les 1000 agents et les 70 veilleurs (installer_agents_mille.py, a la version exacte) :
                 la strategie « hausse_hebdo » a ses 33 agents et son controleur, une proposition ne reste plus
                 « en attente » pour toujours, la memoire du service passe de 500 Mo a 1 500 Mo.
  2. HISTORIQUE  arrete le service des agents, colle huit ans de bougies Kraken devant celles deja gardees
                 (agents_mille_archive.py poser), relance le service.
  3. KRAKEN      ajoute a kraken_paper.py la remise en ordre des positions que le bot n'a plus, la fait une fois
                 (bot arrete quelques secondes), relance le bot.
  4. PROGRAMMES  relance les services du dossier qui tournent avec un code plus ancien que celui du disque
                 (apres controle que le code se compile).
  5. REGLAGES    ferme le fichier .env aux autres comptes du serveur (droits 600), si tout ce qui tourne dans le
                 dossier tourne bien sous le compte proprietaire.
  6. DONNEES     (13/12 au soir) arrete le service des agents, pose l'univers large (bougies d'un jour de toutes les
                 cryptos en dollars de Kraken, retirees de la cote comprises : agents_mille_donnees.py poser), fait un
                 premier releve (ecart achat-vente, contrat a terme Bitcoin), active le message Telegram des carnets
                 dans agents_mille_etat/reglages.env, relance le service.
  7. BANC        (13/12, nuit) pose le banc d'entrainement (banc_essai.py : une position VIRTUELLE toutes les 2 minutes,
                 dans un carnet a part, sans argent), l'appelle depuis le cycle du bot (deux ajouts dans
                 paper_trading.py), corrige le plafond de risque du cerveau (cerveau.py oubliait les liquidites),
                 relance le bot. N'est PAS dans les etapes par defaut : ETAPES=1,7.
  8. PAGE        (13/12, nuit) pose la page /banc du tableau de bord (page_banc.py : le banc et les agents en direct, pour
                 le telephone), l'ajoute a dashboard_premium.py, relance le tableau de bord et envoie l'adresse de la
                 page sur Telegram. Demande l'etape 7. N'est PAS dans les etapes par defaut : ETAPES=1,7,8.
Ce script ne lit jamais le contenu de .env, ne touche a aucun filtre, a aucun reglage de trading, ni au mode reel.

  python3 installer_ameliorations_13_12.py <version : 40 caracteres>
  python3 installer_ameliorations_13_12.py etat
  python3 installer_ameliorations_13_12.py annuler       (agents d'avant, kraken_paper.py d'avant, droits d'avant)
  python3 installer_ameliorations_13_12.py retirer_banc  (seulement les etapes 7 et 8 : les fichiers du bot et du
                                                          tableau de bord d'avant)
Options : SANS_REDEMARRAGE=1 (ne relance aucun service), ETAPES=1,3 (seulement ces etapes).
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import urllib.request

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
DEPOT = "https://raw.githubusercontent.com/2v5smkg85n-debug/agent-ia"
GARDE = os.path.join(RACINE, "sauvegardes_13_12")
FICHE = os.path.join(GARDE, "fiche.json")
SERVICE_AGENTS = "agents_mille.service"
SERVICE_BOT = "paper_trading.service"
SANS_REDEMARRAGE = os.environ.get("SANS_REDEMARRAGE") == "1"
MARQUE_DEBUT = "# ---------------------------------------------------------------- reconciliation (13/12/2026)\n"
MARQUE_FIN = "# ---------------------------------------------------------------- bilan\n"
ANCRE_ACHAT = r"""        _sauver(d)
        ecart = (ask - float(position.get("prix_entree") or ask)) / ask * 100
"""
POSE_ACHAT = r"""        _sauver(d)
        _reconcilier_sans_bruit()                       # 13/12/2026 : solde les positions que le bot n'a plus
        ecart = (ask - float(position.get("prix_entree") or ask)) / ask * 100
"""
ANCRE_MAIN = r"""if __name__ == "__main__":
    print(bilan())
"""
DEBUT_MAIN = 'if __name__ == "__main__":\n'


def dire(texte=""):
    print(texte, flush=True)


# ------------------------------------------------------------------ outils
def _lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def _ecrire(chemin, texte):
    tmp = chemin + ".tmp_13_12"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    try:
        shutil.copymode(chemin, tmp)
    except Exception:
        pass
    os.replace(tmp, chemin)


def _fiche():
    try:
        with open(FICHE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _noter(**maj):
    os.makedirs(GARDE, exist_ok=True)
    d = _fiche()
    d.update(maj)
    with open(FICHE, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)


def _telecharger(version, nom):
    """Le texte du fichier a la version exacte (ou depuis le dossier SOURCE pour les essais)."""
    source = os.environ.get("SOURCE")
    if source:
        return _lire(os.path.join(source, nom))
    req = urllib.request.Request(f"{DEPOT}/{version}/{nom}", headers={"User-Agent": "agent-ia/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def _sudo(*cmd, delai=120):
    if SANS_REDEMARRAGE:
        return False
    try:
        return subprocess.run(["sudo", "-n"] + list(cmd), capture_output=True, text=True, timeout=delai).returncode == 0
    except Exception:
        return False


def _actif(service):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", service], timeout=20).returncode == 0
    except Exception:
        return False


def _montre(service, cle):
    try:
        r = subprocess.run(["systemctl", "show", service, "-p", cle, "--value"], capture_output=True, text=True, timeout=20)
        return (r.stdout or "").strip()
    except Exception:
        return ""


def _attendre_actif(service, secondes=20):
    fin = time.time() + secondes
    while time.time() < fin:
        time.sleep(2)
        if _actif(service):
            time.sleep(3)                       # un service qui tombe tout de suite ne compte pas
            return _actif(service)
    return _actif(service)


def _lancer(args, delai, prefixe="  "):
    """Lance un programme du dossier, recopie sa sortie, rend son code de retour (ou 99)."""
    try:
        p = subprocess.Popen([sys.executable, "-B"] + args, cwd=RACINE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except Exception as e:
        dire(f"{prefixe}impossible a lancer ({str(e)[:100]})")
        return 99
    debut = time.time()
    try:
        for ligne in p.stdout:
            dire(prefixe + ligne.rstrip()[:300])
            if time.time() - debut > delai:
                p.kill()
                dire(f"{prefixe}arrete : trop long (plus de {delai // 60} minutes)")
                return 99
        return p.wait(timeout=60)
    except Exception as e:
        p.kill()
        dire(f"{prefixe}interrompu ({str(e)[:100]})")
        return 99


def _compile(chemin):
    try:
        compile(_lire(chemin), chemin, "exec")
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ 1. agents
def etape_agents(version):
    try:
        texte = _telecharger(version, "installer_agents_mille.py")
        compile(texte, "installer_agents_mille.py", "exec")
    except Exception as e:
        return False, f"installer_agents_mille.py n'a pas pu etre telecharge ({str(e)[:100]}) ; rien n'a ete change"
    _ecrire(os.path.join(RACINE, "installer_agents_mille.py"), texte)
    if SANS_REDEMARRAGE:
        os.environ["SANS_SERVICE"] = "1"
    rc = _lancer(["installer_agents_mille.py", version], 900)
    if rc != 0:
        return False, "l'installateur des agents a remis la version d'avant (voir ses lignes ci-dessus)"
    return True, "1000 agents et 70 veilleurs a jour"


# ------------------------------------------------------------------ 2. historique long
def etape_historique():
    if not os.path.isfile(os.path.join(RACINE, "agents_mille_archive.py")):
        return False, "agents_mille_archive.py absent (l'etape 1 n'a pas abouti) ; rien n'a ete change"
    tournait = _actif(SERVICE_AGENTS)
    if tournait and not _sudo("systemctl", "stop", SERVICE_AGENTS):
        return False, "le service des agents n'a pas pu etre arrete (sudo) ; rien n'a ete change"
    try:
        rc = _lancer(["agents_mille_archive.py", "poser"], 2400)
    finally:
        if tournait:
            _sudo("systemctl", "start", SERVICE_AGENTS)
    if tournait and not _attendre_actif(SERVICE_AGENTS):
        return False, f"ATTENTION : {SERVICE_AGENTS} ne tourne pas apres la pose (sudo systemctl status {SERVICE_AGENTS})"
    if rc != 0:
        return False, "aucun historique colle (voir les lignes ci-dessus) ; les agents continuent comme avant"
    return True, "huit ans de bougies colles ; le premier tour qui suit dure environ dix minutes"


# ------------------------------------------------------------------ 6. donnees des agents (13/12 au soir)
REGLAGE_CARNETS = "AGENTS_TELEGRAM_CARNETS"


def regler_message_carnets():
    """Ajoute AGENTS_TELEGRAM_CARNETS=1 a agents_mille_etat/reglages.env si la ligne n'y est pas. Un choix deja ecrit
    (0 ou 1) n'est jamais change. Rend 'ajoute', 'deja' ou 'echec'."""
    chemin = os.path.join(RACINE, "agents_mille_etat", "reglages.env")
    try:
        lignes = _lire(chemin).splitlines() if os.path.isfile(chemin) else []
        if any(x.strip().startswith(REGLAGE_CARNETS + "=") for x in lignes):
            return "deja"
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        _ecrire(chemin, "\n".join(lignes + [REGLAGE_CARNETS + "=1"]) + "\n")
        _noter(message_carnets_pose=True)
        return "ajoute"
    except Exception:
        return "echec"


def etape_donnees():
    if not os.path.isfile(os.path.join(RACINE, "agents_mille_donnees.py")):
        return False, "agents_mille_donnees.py absent (l'etape 1 n'a pas abouti) ; rien n'a ete change"
    tournait = _actif(SERVICE_AGENTS)
    if tournait and not _sudo("systemctl", "stop", SERVICE_AGENTS):
        return False, "le service des agents n'a pas pu etre arrete (sudo) ; rien n'a ete change"
    try:
        rc = _lancer(["agents_mille_donnees.py", "poser"], 1800)
        releve = _lancer(["agents_mille_donnees.py", "releve"], 600)
        message = regler_message_carnets()
    finally:
        if tournait:
            _sudo("systemctl", "start", SERVICE_AGENTS)
    if tournait and not _attendre_actif(SERVICE_AGENTS):
        return False, f"ATTENTION : {SERVICE_AGENTS} ne tourne pas apres la pose (sudo systemctl status {SERVICE_AGENTS})"
    notes = ["univers large pose" if rc == 0 else "univers large NON pose (les agents du classement large attendent)",
             "premier releve fait" if releve == 0 else "premier releve reporte au prochain tour",
             {"ajoute": "message Telegram des carnets active", "deja": "reglage Telegram des carnets deja ecrit, laisse tel quel",
              "echec": "reglage Telegram des carnets non ecrit"}[message]]
    return rc == 0, " ; ".join(notes)


# ------------------------------------------------------------------ 3. portefeuille Kraken virtuel
def corriger_kraken_paper(ancien, nouveau):
    """Le texte de kraken_paper.py avec la reconciliation, a partir du fichier du serveur et de celui du depot.
    Rend (texte, etat) ; etat : 'deja', 'pose' ou le message d'arret."""
    try:
        bloc = nouveau[nouveau.index(MARQUE_DEBUT):nouveau.index(MARQUE_FIN)]
        fin = nouveau[nouveau.rindex(DEBUT_MAIN):]
    except ValueError:
        return ancien, "le fichier du depot n'a pas la forme attendue"
    if "def reconcilier(" in ancien and "_reconcilier_sans_bruit()" in ancien:
        # deja pose : le bloc et la fin du fichier sont remplaces par ceux du depot s'ils ont change (recalcul, 13/12)
        if ancien.count(MARQUE_DEBUT) != 1 or ancien.count(MARQUE_FIN) != 1 or DEBUT_MAIN not in ancien:
            return ancien, "deja"
        a, b = ancien.index(MARQUE_DEBUT), ancien.index(MARQUE_FIN)
        texte = ancien[:a] + bloc + ancien[b:]
        texte = texte[:texte.rindex(DEBUT_MAIN)] + fin
        if texte == ancien:
            return ancien, "deja"
        try:
            compile(texte, "kraken_paper.py", "exec")
        except Exception as e:
            return ancien, f"le fichier mis a jour ne se compile pas ({str(e)[:80]})"
        return texte, "pose"
    for nom, ancre in (("le titre du bilan", MARQUE_FIN), ("l'achat rejoue", ANCRE_ACHAT), ("la fin du fichier", ANCRE_MAIN)):
        if ancien.count(ancre) != 1:
            return ancien, f"le fichier du serveur n'a pas la forme attendue ({nom})"
    if not ancien.endswith(ANCRE_MAIN) or "def reconcilier(" not in bloc or "reconcilier" not in fin:
        return ancien, "le fichier du serveur n'a pas la forme attendue (fin du fichier)"
    texte = ancien.replace(MARQUE_FIN, bloc + MARQUE_FIN).replace(ANCRE_ACHAT, POSE_ACHAT)
    texte = texte[:-len(ANCRE_MAIN)] + fin
    try:
        compile(texte, "kraken_paper.py", "exec")
    except Exception as e:
        return ancien, f"le fichier corrige ne se compile pas ({str(e)[:80]})"
    return texte, "pose"


def etape_kraken(version):
    cible = os.path.join(RACINE, "kraken_paper.py")
    if not os.path.isfile(cible):
        return False, "kraken_paper.py introuvable ; rien n'a ete change"
    try:
        nouveau = _telecharger(version, "kraken_paper.py")
    except Exception as e:
        return False, f"kraken_paper.py n'a pas pu etre telecharge ({str(e)[:100]}) ; rien n'a ete change"
    ancien = _lire(cible)
    texte, etat = corriger_kraken_paper(ancien, nouveau)
    if etat not in ("deja", "pose"):
        return False, etat + " ; rien n'a ete change"
    os.makedirs(GARDE, exist_ok=True)
    if etat == "pose":
        if not os.path.isfile(os.path.join(GARDE, "kraken_paper.py")):
            shutil.copy2(cible, os.path.join(GARDE, "kraken_paper.py"))
        _ecrire(cible, texte)
    journal = os.path.join(RACINE, "kraken_paper.json")
    if os.path.isfile(journal):
        shutil.copy2(journal, os.path.join(GARDE, "kraken_paper.json." + time.strftime("%Y%m%d_%H%M%S")))
    bot = _actif(SERVICE_BOT)
    arrete = bot and _sudo("systemctl", "stop", SERVICE_BOT)
    try:
        rc = _lancer(["kraken_paper.py", "reconcilier"], 180)
        if rc == 0 and "def recalculer(" in _lire(cible):
            rc = _lancer(["kraken_paper.py", "recalculer"], 180)
    finally:
        if arrete:
            _sudo("systemctl", "start", SERVICE_BOT)
    if arrete and not _attendre_actif(SERVICE_BOT):
        if etat == "pose":
            _ecrire(cible, ancien)
        _sudo("systemctl", "restart", SERVICE_BOT)
        ok = _attendre_actif(SERVICE_BOT)
        return False, ("RETOUR ARRIERE : le bot ne repartait pas, kraken_paper.py d'avant a ete remis, "
                       + ("le bot tourne." if ok else f"ATTENTION : le bot ne tourne pas (sudo systemctl status {SERVICE_BOT})."))
    if rc != 0:
        return False, "la remise en ordre n'a pas abouti (voir ci-dessus) ; kraken_paper.py corrige reste en place"
    suite = "le bot a ete relance et soldera seul les prochaines" if arrete else \
        "le bot n'a pas ete relance : il soldera seul les prochaines apres sa prochaine relance"
    return True, "positions oubliees soldees ; " + suite


# ------------------------------------------------------------------ 7. banc d'entrainement
ANCRE_BANC_TIC = """            _lab_o.observer(tous_signaux, prix)
        except Exception:
            pass
"""
POSE_BANC_TIC = """        # BANC D'ENTRAINEMENT (13/12/2026) : une position VIRTUELLE toutes les 2 minutes, dans un carnet a part
        # (banc_essai.py). Ne lit ni n'ecrit le portefeuille, n'ouvre aucun ordre. Coupure : BANC=0 dans .env.
        try:
            import banc_essai as _banc
            _banc.tic(tous_signaux, prix)
        except Exception:
            pass
"""
ANCRE_BANC_BOUCLE = """            signal.alarm(TEMPS_MAX_TICK)
            tick()
"""
POSE_BANC_BOUCLE = """            try:        # banc d'entrainement : sert aussi les cycles ou le bot s'arrete avant de lire les prix
                import banc_essai as _banc_r
                _banc_r.rattrapage(tous_les_prix)
            except TickTimeout:
                raise
            except Exception:
                pass
"""
ANCRE_CERVEAU = '_pe0.blocage_global({"positions": positions})'
POSE_CERVEAU = '_pe0.blocage_global({"positions": positions, "liquidites": liquidites})'
GARDE_BANC = {"paper_trading.py": "paper_trading.py.avant_banc", "cerveau.py": "cerveau.py.avant_banc"}


def poser_banc(ancien):
    """Le texte de paper_trading.py avec les deux appels du banc. Rend (texte, etat) : 'deja', 'pose' ou le message d'arret."""
    if "banc_essai" in ancien:
        return ancien, "deja"
    for nom, ancre in (("l'appel du laboratoire", ANCRE_BANC_TIC), ("la boucle", ANCRE_BANC_BOUCLE)):
        if ancien.count(ancre) != 1:
            return ancien, f"paper_trading.py du serveur n'a pas la forme attendue ({nom})"
    if "class TickTimeout" not in ancien or "def tous_les_prix(" not in ancien:
        return ancien, "paper_trading.py du serveur n'a pas la forme attendue (noms absents)"
    texte = ancien.replace(ANCRE_BANC_TIC, ANCRE_BANC_TIC + POSE_BANC_TIC).replace(ANCRE_BANC_BOUCLE, ANCRE_BANC_BOUCLE + POSE_BANC_BOUCLE)
    try:
        compile(texte, "paper_trading.py", "exec")
    except Exception as e:
        return ancien, f"paper_trading.py avec le banc ne se compile pas ({str(e)[:80]})"
    return texte, "pose"


def corriger_cerveau(ancien):
    """Le texte de cerveau.py ou le plafond de risque compte les liquidites. Rend (texte, etat) : 'deja', 'pose' ou le message."""
    if POSE_CERVEAU in ancien:
        return ancien, "deja"
    if ancien.count(ANCRE_CERVEAU) != 1 or "liquidites" not in ancien.split(ANCRE_CERVEAU)[0].rsplit("def decider(", 1)[-1].split(")", 1)[0]:
        return ancien, "cerveau.py du serveur n'a pas la forme attendue"
    texte = ancien.replace(ANCRE_CERVEAU, POSE_CERVEAU)
    try:
        compile(texte, "cerveau.py", "exec")
    except Exception as e:
        return ancien, f"cerveau.py corrige ne se compile pas ({str(e)[:80]})"
    return texte, "pose"


def etape_banc(version):
    bot_py, cerveau_py = os.path.join(RACINE, "paper_trading.py"), os.path.join(RACINE, "cerveau.py")
    try:
        module = _telecharger(version, "banc_essai.py")
        compile(module, "banc_essai.py", "exec")
    except Exception as e:
        return False, f"banc_essai.py n'a pas pu etre telecharge ({str(e)[:100]}) ; rien n'a ete change"
    avant_bot = _lire(bot_py)
    texte_bot, etat_bot = poser_banc(avant_bot)
    if etat_bot not in ("deja", "pose"):
        return False, etat_bot + " ; rien n'a ete change"
    avant_cerveau, texte_cerveau, etat_cerveau = None, None, "absent"
    if os.path.isfile(cerveau_py):
        avant_cerveau = _lire(cerveau_py)
        texte_cerveau, etat_cerveau = corriger_cerveau(avant_cerveau)
    os.makedirs(GARDE, exist_ok=True)
    module_avant = _lire(os.path.join(RACINE, "banc_essai.py")) if os.path.isfile(os.path.join(RACINE, "banc_essai.py")) else None
    _ecrire(os.path.join(RACINE, "banc_essai.py"), module)
    if etat_bot == "pose":
        if not os.path.isfile(os.path.join(GARDE, GARDE_BANC["paper_trading.py"])):
            shutil.copy2(bot_py, os.path.join(GARDE, GARDE_BANC["paper_trading.py"]))
        _ecrire(bot_py, texte_bot)
    if etat_cerveau == "pose":
        if not os.path.isfile(os.path.join(GARDE, GARDE_BANC["cerveau.py"])):
            shutil.copy2(cerveau_py, os.path.join(GARDE, GARDE_BANC["cerveau.py"]))
        _ecrire(cerveau_py, texte_cerveau)
    _noter(banc_pose=True)
    note_cerveau = {"pose": "plafond de risque du cerveau corrige", "deja": "cerveau deja corrige",
                    "absent": "cerveau.py absent (non corrige)"}.get(etat_cerveau, "cerveau NON corrige (" + etat_cerveau + ")")
    change = etat_bot == "pose" or etat_cerveau == "pose" or module != module_avant
    if not change:
        return True, "banc deja pose, " + note_cerveau + " ; rien a relancer"
    if not _actif(SERVICE_BOT):
        return True, "banc pose, " + note_cerveau + " ; le bot ne tournait pas : il les prendra a son prochain lancement"
    if not _sudo("systemctl", "restart", SERVICE_BOT):
        return True, "banc pose, " + note_cerveau + f" ; bot NON relance (sudo indisponible ou relances coupees) : sudo systemctl restart {SERVICE_BOT}"
    if _attendre_actif(SERVICE_BOT):
        return True, "banc pose, " + note_cerveau + " ; bot relance, premiere position virtuelle au prochain cycle"
    if etat_bot == "pose":
        _ecrire(bot_py, avant_bot)
    if etat_cerveau == "pose":
        _ecrire(cerveau_py, avant_cerveau)
    _sudo("systemctl", "restart", SERVICE_BOT)
    ok = _attendre_actif(SERVICE_BOT)
    return False, ("RETOUR ARRIERE : le bot ne repartait pas, paper_trading.py et cerveau.py d'avant ont ete remis, "
                   + ("le bot tourne." if ok else f"ATTENTION : le bot ne tourne pas (sudo systemctl status {SERVICE_BOT})."))


# ------------------------------------------------------------------ 8. page du banc pour le telephone
ANCRE_PAGE_ROUTE = """            self.wfile.write(b"Forbidden")
            return
"""
POSE_PAGE_ROUTE = """        # Route /banc : le banc d'entrainement et les agents en direct, pour le telephone (page generee par page_banc.py)
        if parsed.path in ('/banc', '/api/banc'):
            try:
                import page_banc
                out = page_banc.json_etat() if parsed.path == '/api/banc' else page_banc.build_page()
            except Exception as e:
                out = f"<html><body style='background:#0d1117;color:#e6edf3;font-family:sans-serif;padding:20px'><h2>Erreur</h2><pre>{html.escape(str(e))}</pre></body></html>"
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8' if parsed.path == '/api/banc' else 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(out.encode())
            return
"""
ANCRE_PAGE_LIEN = """ · <a href="/cerveau?token={TOKEN}" style="color:#58a6ff;text-decoration:none">🧠 Cerveau</a>"""
POSE_PAGE_LIEN = """ · <a href="/banc?token={TOKEN}" style="color:#58a6ff;text-decoration:none">Banc 2 min</a>"""
GARDE_PAGE = "dashboard_premium.py.avant_banc"


def poser_page(ancien):
    """Le texte de dashboard_premium.py avec la page /banc. Rend (texte, etat) : 'deja', 'pose' ou le message d'arret.
    Le lien en bas de l'accueil est pose seulement si la ligne attendue s'y trouve (sinon la page marche sans lui)."""
    if "page_banc" in ancien:
        return ancien, "deja"
    if ancien.count(ANCRE_PAGE_ROUTE) != 1 or "parsed = urlparse(self.path)" not in ancien or "import html" not in ancien:
        return ancien, "dashboard_premium.py du serveur n'a pas la forme attendue"
    texte = ancien.replace(ANCRE_PAGE_ROUTE, ANCRE_PAGE_ROUTE + POSE_PAGE_ROUTE)
    if texte.count(ANCRE_PAGE_LIEN) == 1:
        texte = texte.replace(ANCRE_PAGE_LIEN, POSE_PAGE_LIEN + ANCRE_PAGE_LIEN)
    try:
        compile(texte, "dashboard_premium.py", "exec")
    except Exception as e:
        return ancien, f"dashboard_premium.py avec la page ne se compile pas ({str(e)[:80]})"
    return texte, "pose"


def service_tableau():
    """Le service qui fait tourner dashboard_premium.py, ou None."""
    try:
        r = subprocess.run(["systemctl", "list-units", "--type=service", "--state=active", "--no-legend", "--plain"],
                           timeout=20, capture_output=True, text=True)
        noms = [(x.split() or [""])[0] for x in (r.stdout or "").splitlines()]
    except Exception:
        return None
    for nom in noms:
        if "dashboard" in nom.lower() and nom.endswith(".service") and "dashboard_premium.py" in _montre(nom, "ExecStart"):
            return nom
    for nom in noms:
        if "dashboard" in nom.lower() and nom.endswith(".service"):
            return nom
    return None


def etape_page(version):
    tableau = os.path.join(RACINE, "dashboard_premium.py")
    if not os.path.isfile(os.path.join(RACINE, "banc_essai.py")):
        return False, "le banc n'est pas pose (etape 7) ; rien n'a ete change"
    if not os.path.isfile(tableau):
        return False, "dashboard_premium.py introuvable ; rien n'a ete change"
    try:
        banc = _telecharger(version, "banc_essai.py")
        page = _telecharger(version, "page_banc.py")
        compile(banc, "banc_essai.py", "exec")
        compile(page, "page_banc.py", "exec")
    except Exception as e:
        return False, f"page_banc.py n'a pas pu etre telecharge ({str(e)[:100]}) ; rien n'a ete change"
    avant = _lire(tableau)
    texte, etat_page = poser_page(avant)
    if etat_page not in ("deja", "pose"):
        return False, etat_page + " ; rien n'a ete change"
    os.makedirs(GARDE, exist_ok=True)
    banc_avant = _lire(os.path.join(RACINE, "banc_essai.py"))
    page_avant = _lire(os.path.join(RACINE, "page_banc.py")) if os.path.isfile(os.path.join(RACINE, "page_banc.py")) else None
    if banc != banc_avant:                    # la page a besoin du banc de la meme version (dernier prix lu, passage du bot)
        _ecrire(os.path.join(RACINE, "banc_essai.py"), banc)
        if _actif(SERVICE_BOT) and _sudo("systemctl", "restart", SERVICE_BOT) and not _attendre_actif(SERVICE_BOT):
            _ecrire(os.path.join(RACINE, "banc_essai.py"), banc_avant)
            _sudo("systemctl", "restart", SERVICE_BOT)
            return False, "RETOUR ARRIERE : le bot ne repartait pas avec le banc mis a jour, celui d'avant a ete remis ; page non posee"
    _ecrire(os.path.join(RACINE, "page_banc.py"), page)
    if etat_page == "pose":
        if not os.path.isfile(os.path.join(GARDE, GARDE_PAGE)):
            shutil.copy2(tableau, os.path.join(GARDE, GARDE_PAGE))
        _ecrire(tableau, texte)
    _noter(page_banc_posee=True)
    lien = " ; accueil : lien « Banc 2 min » ajoute en bas" if POSE_PAGE_LIEN in _lire(tableau) else " ; pas de lien sur l'accueil (ligne attendue absente)"
    service = service_tableau()
    if not service:
        return True, "page /banc posee" + lien + " ; aucun service de tableau de bord en marche : la page sera la a son prochain lancement"
    if etat_page == "pose" or page != page_avant:
        if not _sudo("systemctl", "restart", service):
            return True, "page /banc posee" + lien + f" ; tableau de bord NON relance (sudo indisponible ou relances coupees) : sudo systemctl restart {service}"
        if not _attendre_actif(service):
            if etat_page == "pose":
                _ecrire(tableau, avant)
            _sudo("systemctl", "restart", service)
            ok = _attendre_actif(service)
            return False, ("RETOUR ARRIERE : le tableau de bord ne repartait pas, dashboard_premium.py d'avant a ete remis, "
                           + ("il tourne." if ok else f"ATTENTION : il ne tourne pas (sudo systemctl status {service})."))
    rc = _lancer(["page_banc.py", "lien"], 90)
    return True, "page /banc posee" + lien + f" ; {service} relance ; " + ("adresse envoyee sur Telegram" if rc == 0 else "adresse NON envoyee sur Telegram (voir ci-dessus) : python3 page_banc.py lien")


# ------------------------------------------------------------------ 4. programmes au code ancien
def programmes_anciens():
    """[(script, service, fichiers modifies depuis le lancement)] d'apres les veilleurs. None s'ils sont absents."""
    try:
        if RACINE not in sys.path:
            sys.path.insert(0, RACINE)
        import agents_veille_metiers as VM
        m = VM.Monde(RACINE, os.path.join(RACINE, "agents_mille_etat"))
        out = []
        for p in m.processus():
            debut = m.now - p["depuis"]
            change = [f for f in m.modules(p["script"]) if os.path.isfile(m.chemin(f)) and os.path.getmtime(m.chemin(f)) > debut + 5]
            if change:
                out.append((p["script"], p.get("service") or "", change))
        return out
    except Exception:
        return None


def etape_programmes(deja=()):
    liste = programmes_anciens()
    if liste is None:
        return False, "la liste des programmes ne se lit pas ici (veilleurs absents) ; rien n'a ete relance"
    if not liste:
        return True, "tous les programmes tournent deja avec le code du disque"
    faits, restes = [], []
    for service in sorted({s for _, s, _ in liste}):
        scripts = [x for x in liste if x[1] == service]
        noms = ", ".join(os.path.basename(x[0]) for x in scripts)
        if not service:
            restes.append(f"{noms} (lance a la main, sans service : a relancer a la main)")
            continue
        if service in deja:
            continue
        if any("reel" in os.path.basename(x[0]) for x in scripts):
            restes.append(f"{noms} ({service} touche au mode reel : laisse tel quel, a relancer par toi si tu le veux)")
            continue
        if _montre(service, "Type") == "oneshot":
            restes.append(f"{noms} ({service} est une tache ponctuelle : elle prendra le nouveau code a son prochain lancement)")
            continue
        fichiers = sorted({os.path.join(RACINE, f) for x in scripts for f in [x[0]] + x[2]})
        casses = [os.path.basename(f) for f in fichiers if not _compile(f)]
        if casses:
            restes.append(f"{noms} ({service} NON relance : {', '.join(casses[:3])} ne se compile pas)")
            continue
        if not _sudo("systemctl", "restart", service):
            restes.append(f"{noms} ({service} non relance : sudo indisponible ou relances coupees)")
            continue
        if _attendre_actif(service):
            faits.append(f"{service} ({noms})")
        else:
            restes.append(f"{noms} (ATTENTION : {service} ne tourne pas apres la relance ; sudo systemctl status {service})")
    for r in restes:
        dire("  reste : " + r)
    texte = (f"{len(faits)} service(s) relance(s) : " + ", ".join(faits)) if faits else "aucun service relance"
    return not any("ATTENTION" in r or "NON relance" in r for r in restes), texte + (f" ; {len(restes)} a regarder" if restes else "")


# ------------------------------------------------------------------ 5. droits du fichier de reglages
def autres_comptes(proprietaire):
    """Programmes qui travaillent dans le dossier sous un autre compte que le proprietaire de .env (et que root)."""
    out = []
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except Exception:
        return None
    for pid in pids:
        try:
            ici = os.path.realpath(os.readlink(f"/proc/{pid}/cwd"))
            if ici != RACINE and not ici.startswith(RACINE + os.sep):
                continue
            uid = os.stat(f"/proc/{pid}").st_uid
            if uid not in (0, proprietaire):
                with open(f"/proc/{pid}/comm") as f:
                    out.append(f"{f.read().strip()} (compte n° {uid})")
        except Exception:
            continue
    return out


def etape_reglages():
    env = os.path.join(RACINE, ".env")
    try:
        st = os.stat(env)
    except Exception:
        return False, ".env introuvable ; rien n'a ete change"
    mode = stat.S_IMODE(st.st_mode)
    if not mode & 0o077:
        return True, f".env etait deja ferme aux autres comptes (droits {mode:o})"
    if st.st_uid != os.getuid():
        return False, ".env appartient a un autre compte que celui qui lance ce script ; rien n'a ete change"
    autres = autres_comptes(st.st_uid)
    if autres is None:
        return False, "la liste des programmes ne se lit pas ici ; rien n'a ete change"
    if autres:
        return False, "des programmes du dossier tournent sous un autre compte (" + ", ".join(sorted(set(autres))[:3]) + ") ; rien n'a ete change"
    if "env_mode" not in _fiche():
        _noter(env_mode=mode)
    os.chmod(env, 0o600)
    return True, f".env ferme aux autres comptes du serveur (droits {mode:o} -> 600 ; aucun contenu lu)"


# ------------------------------------------------------------------ commandes
def installer(version):
    if len(version) != 40 or any(c not in "0123456789abcdef" for c in version):
        if not os.environ.get("SOURCE"):
            dire("ARRET : il faut la version exacte (40 caracteres). Rien n'a ete change.")
            return 1
    if not os.path.isfile(os.path.join(RACINE, "paper_trading.py")):
        dire(f"ARRET : paper_trading.py introuvable dans {RACINE}. Ce n'est pas le dossier du bot. Rien n'a ete change.")
        return 1
    choix = {int(x) for x in os.environ.get("ETAPES", "1,2,3,4,5,6").split(",") if x.strip().isdigit()}
    bot_avant = _actif(SERVICE_BOT)
    etapes = [(1, "AGENTS", lambda: etape_agents(version)), (2, "HISTORIQUE", etape_historique),
              (3, "KRAKEN VIRTUEL", lambda: etape_kraken(version)),
              (4, "PROGRAMMES", lambda: etape_programmes(deja=(SERVICE_AGENTS,))), (5, "REGLAGES", etape_reglages),
              (6, "DONNEES DES AGENTS", etape_donnees), (7, "BANC D'ENTRAINEMENT", lambda: etape_banc(version)),
              (8, "PAGE DU BANC SUR LE TELEPHONE", lambda: etape_page(version))]
    bilan = []
    for n, nom, faire in etapes:
        if n not in choix:
            continue
        dire(f"--- {n}. {nom}")
        try:
            ok, texte = faire()
        except Exception as e:
            ok, texte = False, f"erreur inattendue ({type(e).__name__}: {str(e)[:120]})"
        bilan.append((n, nom, ok, texte))
        dire(("  FAIT : " if ok else "  NON FAIT : ") + texte)
    faites = {b[0] for b in bilan}                          # une relance partielle garde les lignes des autres etapes
    garde = [x for x in _fiche().get("bilan", []) if isinstance(x, list) and x and x[0] not in faites]
    _noter(version=version, date=time.strftime("%Y-%m-%d %H:%M:%S"),
           bilan=sorted(garde + [[n, nom, ok, t] for n, nom, ok, t in bilan], key=lambda x: x[0]))
    dire("--- BILAN")
    for n, nom, ok, texte in bilan:
        dire(f"  {n}. {nom} : {'fait' if ok else 'NON FAIT'}")
    if bot_avant and not SANS_REDEMARRAGE and not _actif(SERVICE_BOT):
        dire(f"ATTENTION : {SERVICE_BOT} tournait avant et ne tourne plus (sudo systemctl status {SERVICE_BOT}).")
    faits = sum(1 for b in bilan if b[2])
    dire(f"AMELIORATIONS_13_12 : {faits} etape(s) faite(s) sur {len(bilan)}.")
    return 0 if faits == len(bilan) else 2


def etat():
    f = _fiche()
    if not f:
        dire("Ameliorations du 13/12 : jamais posees.")
    else:
        dire(f"Ameliorations du 13/12 : posees le {f.get('date')} (version {str(f.get('version'))[:7]}).")
        for n, nom, ok, texte in f.get("bilan", []):
            dire(f"  {n}. {nom} : {'fait' if ok else 'NON FAIT'} — {texte}")
    for service in (SERVICE_BOT, SERVICE_AGENTS):
        dire(f"  {service} : {'en marche' if _actif(service) else 'pas en marche'}")
    try:
        dire(f"  droits de .env : {stat.S_IMODE(os.stat(os.path.join(RACINE, '.env')).st_mode):o}")
    except Exception:
        pass
    if os.path.isfile(os.path.join(RACINE, "agents_mille_archive.py")):
        _lancer(["agents_mille_archive.py", "etat"], 120)
    if os.path.isfile(os.path.join(RACINE, "agents_mille_donnees.py")):
        _lancer(["agents_mille_donnees.py", "etat"], 120)
    if os.path.isfile(os.path.join(RACINE, "banc_essai.py")):
        _lancer(["banc_essai.py", "etat"], 60)
    if os.path.isfile(os.path.join(RACINE, "kraken_paper.py")) and "def orphelines(" in _lire(os.path.join(RACINE, "kraken_paper.py")):
        _lancer(["kraken_paper.py", "orphelines"], 60)
    return 0


def retirer_banc():
    """Remet paper_trading.py et cerveau.py d'avant le banc (etape 7) et relance le bot. Ne touche a rien d'autre."""
    remis = []
    for nom, copie in GARDE_BANC.items():
        garde = os.path.join(GARDE, copie)
        if os.path.isfile(garde):
            shutil.copy2(garde, os.path.join(RACINE, nom))
            os.remove(garde)
            remis.append(nom)
    garde = os.path.join(GARDE, GARDE_PAGE)
    if os.path.isfile(garde):
        shutil.copy2(garde, os.path.join(RACINE, "dashboard_premium.py"))
        os.remove(garde)
        service = service_tableau()
        relance = bool(service) and _sudo("systemctl", "restart", service) and _attendre_actif(service)
        dire("--- page /banc retiree : dashboard_premium.py d'avant remis" + (" ; tableau de bord relance." if relance else " ; tableau de bord non relance."))
        if not remis:
            return 1
    if not remis:
        return 0
    relance = _sudo("systemctl", "restart", SERVICE_BOT) and _attendre_actif(SERVICE_BOT)
    dire("--- banc d'entrainement retire : " + ", ".join(remis) + " d'avant remis" + (" ; bot relance." if relance else " ; bot non relance (il gardera le banc en memoire jusqu'a sa prochaine relance)."))
    dire("    Le carnet du banc reste sur le disque (banc_essai_etat.json, banc_essai_eval.jsonl) : plus rien ne l'ecrit.")
    try:
        _noter(banc_pose=False)
    except Exception:
        pass
    return len(remis)


def annuler():
    f = _fiche()
    if not f:
        dire("Rien a annuler : les ameliorations du 13/12 n'ont pas ete posees.")
        return 0
    if os.path.isfile(os.path.join(RACINE, "installer_agents_mille.py")):
        dire("--- agents : retour a la version d'avant")
        _lancer(["installer_agents_mille.py", "precedent"], 600)
    garde = os.path.join(GARDE, "kraken_paper.py")
    if os.path.isfile(garde):
        shutil.copy2(garde, os.path.join(RACINE, "kraken_paper.py"))
        os.remove(garde)
        relance = _sudo("systemctl", "restart", SERVICE_BOT) and _attendre_actif(SERVICE_BOT)
        dire("--- kraken_paper.py d'avant remis" + (" ; bot relance." if relance else " ; bot non relance (il gardera l'ancien code en memoire jusqu'a sa prochaine relance)."))
        dire(f"    Les positions soldees le restent ; le portefeuille virtuel d'avant est garde dans {GARDE}.")
    retirer_banc()
    if "env_mode" in f:
        try:
            os.chmod(os.path.join(RACINE, ".env"), int(f["env_mode"]))
            dire(f"--- droits de .env remis a {int(f['env_mode']):o}")
        except Exception as e:
            dire(f"--- droits de .env non remis ({str(e)[:80]})")
    if f.get("message_carnets_pose"):
        chemin = os.path.join(RACINE, "agents_mille_etat", "reglages.env")
        try:
            gardees = [x for x in _lire(chemin).splitlines() if not x.strip().startswith(REGLAGE_CARNETS + "=")]
            _ecrire(chemin, "\n".join(gardees) + ("\n" if gardees else ""))
            dire("--- message Telegram des carnets : reglage retire")
        except Exception as e:
            dire(f"--- reglage Telegram des carnets non retire ({str(e)[:80]})")
    dire("    L'univers large et les releves restent sur le disque (agents_mille_etat/univers, externes, ecarts.json) : la version d'avant ne les lit pas.")
    dire("    Les bougies anciennes restent sur le disque : la version d'avant des agents n'en garde que les plus recentes a son prochain tour.")
    dire("    Les services relances a l'etape 4 restent relances (rien a defaire).")
    try:
        os.remove(FICHE)
    except Exception:
        pass
    dire("AMELIORATIONS_13_12_ANNULEES")
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "etat":
        sys.exit(etat())
    if args and args[0] == "annuler":
        sys.exit(annuler())
    if args and args[0] == "retirer_banc":
        if not retirer_banc():
            dire("Rien a retirer : le banc d'entrainement n'a pas ete pose par ce script.")
        sys.exit(0)
    sys.exit(installer(args[0].strip().lower() if args else ""))
