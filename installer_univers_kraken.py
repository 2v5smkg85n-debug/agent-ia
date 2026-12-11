#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
installer_univers_kraken.py — ouvre le bot a blanc aux autres cryptos de Kraken, pour la strategie hausse_hebdo (11/12/2026).

LA DEMANDE (11/12/2026) : « Il faut trouver d'autre crypto sur kraken et autoriser l'ouverture ».
  La liste du bot est fixe (43 cryptos) et 42 baissaient sur 28 jours ce jour-la : hausse_hebdo n'avait qu'une candidate.

CE QUE POSE CE SCRIPT (quatre fichiers, chacun par blocs controles ; univers_kraken.py doit etre dans le dossier)
  paper_trading.py
    - au debut de chaque cycle, univers_kraken.rafraichir() ajoute a la liste du bot les cryptos de Kraken liquides
      (volume 24 h >= 100 000 EUR, reglable) qui montent sur 28 jours, et retire celles qui ne montent plus ;
    - ces cryptos ne s'ouvrent QUE par hausse_hebdo ; elles sautent alors le filtre « negociable sur Revolut X »
      (elles n'y sont pas forcement) ; toutes les autres portes restent : ecart achat/vente, profondeur du carnet,
      nombre de positions, 200 EUR de liquidites, un essai par crypto par 7 jours ;
    - elles sont ignorees par le balayage des autres strategies ;
    - au demarrage, une position ouverte sur une de ces cryptos retrouve sa place dans la liste.
  prix_revolut.py   : pour ces cryptos, le prix et l'ecart achat/vente viennent de Kraken seulement (homonymes).
  indicateurs.py    : pour ces cryptos, les bougies viennent de Kraken seulement.
  registre_strategies.py : reglage HAUSSE_HEBDO_MAX_POSITIONS (1 par defaut : RIEN NE CHANGE tant que l'utilisateur
    ne l'ecrit pas dans .env ; borne a 4). Il ne concerne que hausse_hebdo.

Usage :
  python3 installer_univers_kraken.py            pose (ne fait rien si c'est deja pose)
  python3 installer_univers_kraken.py etat       montre ce qui est pose, les cryptos regardees et les candidates
  python3 installer_univers_kraken.py annuler    retire les blocs (refuse si une position est ouverte sur une de ces cryptos)
Options : SANS_REDEMARRAGE=1 (ne touche pas aux services), CIBLE=<dossier du bot>, ATTENTE_S=<secondes apres relance>.
Coupure sans rien retirer : UNIVERS_KRAKEN=0 dans .env (plus de nouvelle crypto ; les positions ouvertes restent suivies).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
BOT_PY = os.path.join(RACINE, "paper_trading.py")
PRIX_PY = os.path.join(RACINE, "prix_revolut.py")
IND_PY = os.path.join(RACINE, "indicateurs.py")
REG_PY = os.path.join(RACINE, "registre_strategies.py")
MODULE = os.path.join(RACINE, "univers_kraken.py")
PORTEFEUILLE = os.path.join(RACINE, "paper_trading.json")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "univers_kraken")
SERVICES = ("paper_trading.service", "chat_naturel.service")
BOT = SERVICES[0]

# ------------------------------------------------------------------ paper_trading.py
P1_ANCIEN = r"""        se.scanner_et_ajouter(MARCHES_PAPER, max_ajout=3)
    except Exception as e:
        print(f"  [SCANNER] Erreur: {e}")
"""
P1_NOUVEAU = P1_ANCIEN + r"""    # === UNIVERS KRAKEN (11/12/2026) : les autres cryptos de Kraken en hausse sur 28 jours, pour hausse_hebdo ===
    # Un seul passage reseau par jour ; le reste du temps, aucun appel. Coupure : UNIVERS_KRAKEN=0 dans .env.
    try:
        import univers_kraken as _uk
        _uk.rafraichir(MARCHES_PAPER, [_p.get("symbole") for _p in pf.get("positions", [])])
    except Exception as e:
        print(f"  [UNIVERS KRAKEN] Erreur: {e}")
"""
P2_ANCIEN = r"""    for sym, config in MARCHES_PAPER.items():
        if sym not in prix_actuels:
            continue
        # Filtre top cryptos: skip les cryptos hors top 10
"""
P2_NOUVEAU = r"""    for sym, config in MARCHES_PAPER.items():
        if sym not in prix_actuels:
            continue
        if config.get("univers") == "kraken":
            continue  # univers Kraken (11/12/2026) : regardee par hausse_hebdo seulement, pas par ce balayage
        # Filtre top cryptos: skip les cryptos hors top 10
"""
P3_ANCIEN = r"""    # FILTRE REVOLUT X: ne trade que les cryptos reellement disponibles sur Revolut X
    try:
        from prix_revolut import negociable as _negociable
        if signal.get("marche") == "crypto" and not _negociable(signal["symbole"]):
"""
P3_NOUVEAU = r"""    # UNIVERS KRAKEN (11/12/2026) : une crypto ajoutee par univers_kraken.py ne s'ouvre que par hausse_hebdo. Elle n'est
    # pas forcement sur Revolut X : elle saute ce seul filtre ; les portes de liquidite de Kraken restent devant elle.
    _univers_k = MARCHES_PAPER.get(signal.get("symbole", ""), {}).get("univers") == "kraken"
    if _univers_k and str(signal.get("strategie") or "").lower() != "hausse_hebdo":
        print(f"  [UNIVERS KRAKEN] {signal.get('nom', signal.get('symbole', '?'))}: reservee a hausse_hebdo ({signal.get('strategie')} refusee) -> SKIP")
        return False
    # FILTRE REVOLUT X: ne trade que les cryptos reellement disponibles sur Revolut X
    try:
        from prix_revolut import negociable as _negociable
        if signal.get("marche") == "crypto" and not _univers_k and not _negociable(signal["symbole"]):
"""
P4_ANCIEN = r"""if _essai_actif():
    for _s, _c in MARCHES_MT_ESSAI.items():
        MARCHES_PAPER.setdefault(_s, {"nom": _c["nom"], "marche": _c["marche"], "source": _c["source"]})
"""
P4_NOUVEAU = P4_ANCIEN + r"""
# Univers Kraken (11/12/2026) : au demarrage, les candidates d'hier et les positions ouvertes sur ces cryptos
# retrouvent leur place dans la liste, sans appel reseau (sinon le controle rapide des stops ne les verrait pas).
try:
    import univers_kraken as _uk_demarrage
    _uk_demarrage.rafraichir(MARCHES_PAPER, None, reseau=False)
except Exception as _e_uk:
    print(f"  [UNIVERS KRAKEN] Erreur au demarrage: {_e_uk}")
"""
BLOCS_BOT = ((P1_ANCIEN, P1_NOUVEAU), (P2_ANCIEN, P2_NOUVEAU), (P3_ANCIEN, P3_NOUVEAU), (P4_ANCIEN, P4_NOUVEAU))

# ------------------------------------------------------------------ prix_revolut.py
R1_ANCIEN = r"""if __name__ == "__main__":
    # Test
    print("Test prix Revolut X:")
"""
R1_NOUVEAU = r"""# --- Univers Kraken (11/12/2026) ---------------------------------------------------------------------------------
# Les cryptos ajoutees par univers_kraken.py ne sont connues que de Kraken. Leur prix ne doit jamais venir de KuCoin,
# CoinGecko ou Revolut X : un meme sigle peut y designer une autre monnaie. Les fonctions de prix sont enveloppees :
# pour ces cryptos seulement, la reponse vient de Kraken ; pour toutes les autres, rien ne change.
_UNIVERS_KRAKEN_BRANCHE = False


def _univers_kraken_brancher():
    global _UNIVERS_KRAKEN_BRANCHE
    if _UNIVERS_KRAKEN_BRANCHE:
        return True
    try:
        import univers_kraken as _uk
    except Exception:
        return False
    _g = globals()
    _lot_kraken = _g["get_prix_kraken_batch"]

    def _prix(symboles):
        out = dict(_uk.prix_eur(symboles) or {})                       # paire en euros de Kraken
        manquants = [s for s in symboles if not out.get(s)]
        if manquants:                                                  # repli : paire en dollars x taux, toujours Kraken
            out.update({s: p for s, p in (_lot_kraken(manquants) or {}).items() if p and p > 0})
        return out

    def _lot(nom):
        origine = _g[nom]

        def lot(symboles, *a, **k):
            symboles = list(symboles or [])
            u = [s for s in symboles if _uk.est_univers(s)]
            if not u:
                return origine(symboles, *a, **k)
            reste = [s for s in symboles if s not in u]
            out = dict((origine(reste, *a, **k) if reste else {}) or {})
            if reste and not out:
                return out                 # source en panne : l'appelant passe a la suivante, comme avant
            for s in u:
                out.pop(s, None)
            out.update(_prix([str(s).upper() for s in u]))
            return out
        lot.__name__, lot.__doc__ = nom, origine.__doc__
        _g[nom] = lot

    def _un(nom):
        origine = _g[nom]

        def un(symbole, *a, **k):
            if _uk.est_univers(symbole):
                s = str(symbole).upper()
                return _prix([s]).get(s) or 0
            return origine(symbole, *a, **k)
        un.__name__, un.__doc__ = nom, origine.__doc__
        _g[nom] = un

    for _nom in ("get_prix_kucoin_batch", "get_prix_coingecko_batch", "get_prix_batch"):
        _lot(_nom)
    for _nom in ("get_prix_revolut", "get_prix_secours"):
        _un(_nom)
    _ecart_revolut = _g["get_spread_pct"]

    def get_spread_pct(symbole):
        if _uk.est_univers(symbole):
            return _uk.ecart_pct(symbole)  # ecart achat/vente de la paire en euros de Kraken
        return _ecart_revolut(symbole)
    get_spread_pct.__doc__ = _ecart_revolut.__doc__
    _g["get_spread_pct"] = get_spread_pct
    _UNIVERS_KRAKEN_BRANCHE = True
    return True


_univers_kraken_brancher()


""" + R1_ANCIEN
BLOCS_PRIX = ((R1_ANCIEN, R1_NOUVEAU),)

# ------------------------------------------------------------------ indicateurs.py
I1_ANCIEN = r"""    # Crypto -> KuCoin d'abord, puis CoinGecko, puis Kraken, puis Revolut X
    # Cache pour eviter le rate limit CoinGecko (40+ appels par cycle sinon)
"""
I1_NOUVEAU = r"""    # Univers Kraken (11/12/2026) : ces cryptos ne sont connues que de Kraken ; leurs bougies ne viennent jamais de
    # KuCoin, CoinGecko ou Revolut X (un meme sigle peut y designer une autre monnaie).
    try:
        import univers_kraken as _uk
        if _uk.est_univers(symbole):
            return _historique_kraken(symbole, intervalle, min(int(limite), 720))
    except Exception:
        pass
""" + I1_ANCIEN
BLOCS_IND = ((I1_ANCIEN, I1_NOUVEAU),)

# ------------------------------------------------------------------ registre_strategies.py
G1_ANCIEN = r"""

def autorisee(strat, pf=None):
"""
G1_NOUVEAU = r"""

def _max_probation(strat):
    # Positions ouvertes a la fois pour une strategie en probation ou candidate : 1. Seule exception, sur reglage
    # explicite de l'utilisateur dans .env (11/12/2026) : HAUSSE_HEBDO_MAX_POSITIONS=2 a 4, pour hausse_hebdo seulement.
    if str(strat or "").lower() != "hausse_hebdo":
        return 1
    try:
        from config_env import lire
        return max(1, min(4, int(str(lire("HAUSSE_HEBDO_MAX_POSITIONS", "1")).strip())))
    except Exception:
        return 1


def autorisee(strat, pf=None):
"""
G2_ANCIEN = r"""        if n_ouv >= 1:
            return False, f"strategie '{strat}' en probation: 1 position max (deja {n_ouv})"
"""
G2_NOUVEAU = r"""        _max = _max_probation(strat)
        if n_ouv >= _max:
            return False, f"strategie '{strat}' en probation: {_max} position{'s' if _max > 1 else ''} max (deja {n_ouv})"
"""
BLOCS_REG = ((G1_ANCIEN, G1_NOUVEAU), (G2_ANCIEN, G2_NOUVEAU))

FICHIERS = ((BOT_PY, BLOCS_BOT), (PRIX_PY, BLOCS_PRIX), (IND_PY, BLOCS_IND), (REG_PY, BLOCS_REG))


def _services():
    """Les deux services qui ecrivent le portefeuille, plus le tableau de bord s'il tourne (il lit les prix)."""
    noms = list(SERVICES)
    try:
        r = subprocess.run(["systemctl", "list-units", "--type=service", "--state=active", "--no-legend", "--plain"],
                           timeout=20, capture_output=True, text=True)
        for ligne in (r.stdout or "").splitlines():
            nom = (ligne.split() or [""])[0]
            if "dashboard" in nom.lower() and nom.endswith(".service") and nom not in noms:
                noms.append(nom)
    except Exception:
        pass
    return noms


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def poser(texte, blocs):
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


def retirer(texte, blocs):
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


def _actif(service):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", service], timeout=20, capture_output=True).returncode == 0
    except Exception:
        return False


def _sudo(*cmd, delai=120):
    """True si la commande, lancee par sudo sans mot de passe (ou directement si on est deja root), a reussi."""
    try:
        prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
        return subprocess.run(prefixe + list(cmd), timeout=delai, capture_output=True).returncode == 0
    except Exception:
        return False


def _arreter():
    """(etat, services arretes). etat : 'arrete', 'inactif' (rien ne tournait), 'saute' (SANS_REDEMARRAGE=1) ou 'refus' (sudo)."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return "saute", []
    actifs = [s for s in _services() if _actif(s)]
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


def _garder(chemins):
    """Copie les fichiers presents dans sauvegardes/univers_kraken/<date>/ et rend ce dossier."""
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


def _positions_univers():
    """Positions ouvertes sur une crypto de l'univers Kraken (liste de symboles)."""
    try:
        with open(PORTEFEUILLE, encoding="utf-8") as f:
            pos = json.load(f).get("positions") or []
    except Exception:
        return []
    connues = {}
    try:
        with open(os.path.join(RACINE, "univers_kraken.json"), encoding="utf-8") as f:
            connues = json.load(f).get("connues") or {}
    except Exception:
        pass
    return [str(p.get("symbole")) for p in pos if str(p.get("symbole") or "").upper() in connues]


def _max_positions():
    rc, sortie = _python("import registre_strategies as r; print('MAX', r._max_probation('hausse_hebdo'))")
    return _derniere_ligne(sortie).replace("MAX ", "") if rc == 0 and "MAX" in sortie else "1"


def etat():
    poses = []
    for chemin, blocs in FICHIERS:
        if not os.path.isfile(chemin):
            print("ARRET : " + chemin + " introuvable.")
            return 1
        _t, e = poser(_lire(chemin), blocs)
        poses.append(e == "deja")
        print("%-24s : %s" % (os.path.basename(chemin), "pose" if e == "deja" else "pas pose" if e == "pose" else e))
    if not os.path.isfile(MODULE):
        print("univers_kraken.py        : ABSENT du dossier")
        return 1
    if all(poses):
        print("Positions hausse_hebdo a la fois : " + _max_positions() + " (reglage HAUSSE_HEBDO_MAX_POSITIONS dans .env, 1 si absent).")
    rc, sortie = _python("import univers_kraken as u; print(u.texte_etat())")
    print(sortie.strip() if rc == 0 else "Etat illisible : " + _derniere_ligne(sortie))
    return 0


def annuler():
    textes, avant, etats = {}, {}, {}
    for chemin, blocs in FICHIERS:
        textes[chemin] = _lire(chemin)
        avant[chemin], etats[chemin] = retirer(textes[chemin], blocs)
        if etats[chemin] not in ("retire", "absent"):
            print("ARRET : %s : %s. Rien n'a ete change." % (os.path.basename(chemin), etats[chemin]))
            return 1
    if all(e == "absent" for e in etats.values()):
        print("Rien a annuler : l'univers Kraken n'est pas pose.")
        return 0
    pos = _positions_univers()
    if pos:
        print("ARRET : une position est ouverte sur une crypto de l'univers Kraken (%s)." % ", ".join(pos))
        print("Sans ce code, le bot ne saurait plus lire son prix ni tenir son stop. Rien n'a ete change.")
        print("Pour ne plus ajouter de crypto en attendant sa fermeture : ecrire UNIVERS_KRAKEN=0 dans .env, puis relancer annuler apres.")
        return 1
    for chemin in avant:
        erreur = _compile(avant[chemin], chemin)
        if erreur:
            print("ARRET : " + erreur + ". Rien n'a ete change.")
            return 1
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    d = _garder([c for c, _b in FICHIERS])
    print("Etat d'avant l'annulation garde dans " + os.path.relpath(d, RACINE) + ".")
    for chemin in avant:
        if etats[chemin] == "retire":
            _ecrire(chemin, avant[chemin])
    print("Blocs retires de : " + ", ".join(os.path.basename(c) for c in avant if etats[c] == "retire") + ".")
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    if bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que l'annulation joue : sudo systemctl restart " + " ".join(SERVICES))
    print("UNIVERS_KRAKEN_ANNULE : le bot revient a sa liste fixe.")
    return 0


def installer():
    for chemin in [c for c, _b in FICHIERS] + [MODULE]:
        if not os.path.isfile(chemin):
            print("ARRET : " + chemin + " introuvable. Rien n'a ete change.")
            return 1
    textes, nouveaux, etats = {}, {}, {}
    for chemin, blocs in FICHIERS:
        textes[chemin] = _lire(chemin)
        nouveaux[chemin], etats[chemin] = poser(textes[chemin], blocs)
        if etats[chemin] not in ("pose", "deja"):
            print("ARRET : %s : %s. Ce n'est pas une version connue." % (os.path.basename(chemin), etats[chemin]))
            print("Empreinte sha256 du fichier trouve : " + empreinte(textes[chemin]))
            print("Rien n'a ete change.")
            return 1
    a_poser = [c for c, _b in FICHIERS if etats[c] == "pose"]
    if not a_poser:
        print("L'univers Kraken est deja pose : rien a faire.")
        print("UNIVERS_KRAKEN_POSE : deja en place.")
        return 0
    erreur = _compile(_lire(MODULE), MODULE)
    for chemin in a_poser:
        erreur = erreur or _compile(nouveaux[chemin], chemin)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    print("Code pret : les quatre fichiers corriges se compilent.")

    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    d = _garder([c for c, _b in FICHIERS])
    print("Etat d'avant garde dans " + os.path.relpath(d, RACINE) + ".")

    def retour_arriere(motif):
        for chemin in a_poser:
            _ecrire(chemin, textes[chemin])
        en_panne = _demarrer(arretes)
        print("RETOUR ARRIERE : " + motif + ". Les fichiers d'avant ont ete remis"
              + (" et le bot tourne." if not en_panne else ". ATTENTION : ne tourne pas : " + ", ".join(en_panne) + " (sudo systemctl status " + BOT + ")."))
        return 1

    for chemin in a_poser:
        _ecrire(chemin, nouveaux[chemin])
    print("Code pose : " + ", ".join(os.path.basename(c) for c in a_poser) + ".")
    rc, sortie = _python("import univers_kraken as u, prix_revolut as p, indicateurs, registre_strategies as r; "
                         "assert p._UNIVERS_KRAKEN_BRANCHE; assert r._max_probation('ia_autonome') == 1; "
                         "assert u.est_univers('BTCUSDT') is False; print('IMPORT_OK')")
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
    print("Le bot lira Kraken a son prochain cycle, puis une fois par jour. Positions hausse_hebdo a la fois : " + _max_positions() + ".")
    print("Rappel : ces cryptos ne sont pas forcement sur Revolut X ; taille au minimum du bot ; aucun gain garanti.")
    print("Voir : python3 installer_univers_kraken.py etat | Retirer : python3 installer_univers_kraken.py annuler")
    print("UNIVERS_KRAKEN_POSE : le code est en place.")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "etat":
        sys.exit(etat())
    if mode == "annuler":
        sys.exit(annuler())
    if mode:
        print("Usage : python3 installer_univers_kraken.py [etat|annuler]")
        sys.exit(2)
    sys.exit(installer())
