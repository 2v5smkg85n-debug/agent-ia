#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
installer_places_hebdo.py — donne ses propres places a la strategie hausse_hebdo du bot a blanc (25/12/2026).

LA DEMANDE (25/12/2026) : « On pourrait faire 20 places pour hausse_hebdo, je valide la garde de baisse et a chaque trade
gagne ouvre encore 10 places en plus il faut 5 trade gagnant pour ouvrir les places ».
  Lecture retenue : 20 places au depart ; 10 places de plus a chaque serie de 5 trades hausse_hebdo gagnants ; 80 au plus
  (au-dela, les 200 EUR de liquidites ne seraient plus gardes avec des mises de 10 EUR).

CE QUE POSE CE SCRIPT (places_hebdo.py doit etre dans le dossier)
  .env                   : HEBDO_PLACES=20, HEBDO_PLACES_PAS=10, HEBDO_PLACES_GAGNANTS=5, HEBDO_PLACES_DEPUIS=<maintenant>
                           (une ligne deja presente n'est pas changee ; aucune autre ligne n'est lue ni touchee).
  registre_strategies.py : hausse_hebdo -> le nombre de places au lieu de 1 a 4 positions en probation.
  paper_trading.py       : « 5 positions au plus » ne s'applique plus a un signal hausse_hebdo (les autres strategies
                           restent a 5, positions hausse_hebdo comprises).
  porte_entree.py        : pour hausse_hebdo, la chaleur (4 positions, risque ouvert <= 2 % du capital) et la partie
                           « 2 positions » de la garde de baisse sont remplacees par le nombre de places.
  pourquoi_pas_de_trade.py : une ligne de plus, l'etat des places.

CE QUI NE CHANGE PAS, POUR hausse_hebdo AUSSI
  garde de baisse « plus d'achat apres 2 stops en 24 h » ; 200 EUR de liquidites ; 6 ouvertures par jour ; une ouverture
  par cycle ; un essai par crypto par 7 jours ; perte au stop d'un trade <= 1 % du capital ; protection du capital ;
  coupe-circuit ; tous les autres filtres de la porte. Les autres strategies gardent tous leurs plafonds.

Usage :
  python3 installer_places_hebdo.py            pose (ne fait rien si c'est deja pose)
  python3 installer_places_hebdo.py etat       montre ce qui est pose et l'etat des places
  python3 installer_places_hebdo.py annuler    retire les blocs et les quatre lignes de .env
Options : PLACES=20 PAS=10 GAGNANTS=5 DEPUIS=AAAA-MM-JJTHH:MM (valeurs ecrites a la pose), SANS_REDEMARRAGE=1,
CIBLE=<dossier du bot>, ATTENTE_S=<secondes apres relance>.
Coupure sans rien retirer : HEBDO_PLACES=0 dans .env (les anciens plafonds rejouent ; les positions ouvertes restent suivies).
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
BOT_PY = os.path.join(RACINE, "paper_trading.py")
REG_PY = os.path.join(RACINE, "registre_strategies.py")
PORTE_PY = os.path.join(RACINE, "porte_entree.py")
DIAG_PY = os.path.join(RACINE, "pourquoi_pas_de_trade.py")
MODULE = os.path.join(RACINE, "places_hebdo.py")
ENV = os.path.join(RACINE, ".env")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "places_hebdo")
SERVICES = ("paper_trading.service", "chat_naturel.service")
BOT = SERVICES[0]
CLES = ("HEBDO_PLACES", "HEBDO_PLACES_PAS", "HEBDO_PLACES_GAGNANTS", "HEBDO_PLACES_DEPUIS")

# ------------------------------------------------------------------ paper_trading.py
P1_ANCIEN = r"""MAX_POSITIONS = 5              # 5 positions max (200 EUR x 5 = 1000 EUR)
"""
P1_NOUVEAU = P1_ANCIEN + r"""


def _places_hebdo(signal=None):
    # PLACES HAUSSE_HEBDO (25/12/2026) : hausse_hebdo a ses propres places (places_hebdo.py, HEBDO_PLACES dans .env).
    # Sans signal : la regle est-elle active ? Avec un signal : est-il de cette strategie ? Toute erreur -> False,
    # donc le plafond MAX_POSITIONS joue comme avant.
    try:
        import places_hebdo as _ph
        return bool(_ph.actif()) if signal is None else bool(_ph.concerne((signal or {}).get("strategie")))
    except Exception:
        return False


"""
P2_ANCIEN = r"""    if len(pf["positions"]) >= MAX_POSITIONS:
        return False
    # PLANCHER LIQUIDITE: garde au moins 200 EUR de liquidites
"""
P2_NOUVEAU = r"""    if len(pf["positions"]) >= MAX_POSITIONS and not _places_hebdo(signal):
        return False  # places hausse_hebdo (25/12/2026) : cette strategie est limitee par ses places (registre et porte)
    # PLANCHER LIQUIDITE: garde au moins 200 EUR de liquidites
"""
P3_ANCIEN = r"""    if len(pf["positions"]) < MAX_POSITIONS:
        from collections import Counter
"""
P3_NOUVEAU = r"""    if len(pf["positions"]) < MAX_POSITIONS or _places_hebdo():
        from collections import Counter
"""
P4_ANCIEN = r"""            for signal in tous_signaux:
                if len(pf["positions"]) >= MAX_POSITIONS:
                    break  # plus de slots disponibles
"""
P4_NOUVEAU = r"""            for signal in tous_signaux:
                if len(pf["positions"]) >= MAX_POSITIONS and not _places_hebdo(signal):
                    if _places_hebdo():
                        continue  # places hausse_hebdo (25/12/2026) : un signal hausse_hebdo peut encore suivre
                    break  # plus de slots disponibles
"""
BLOCS_BOT = ((P1_ANCIEN, P1_NOUVEAU), (P2_ANCIEN, P2_NOUVEAU), (P3_ANCIEN, P3_NOUVEAU), (P4_ANCIEN, P4_NOUVEAU))

# ------------------------------------------------------------------ registre_strategies.py
G1_ANCIEN = r"""    if st in ("probation", "candidate") and pf is not None:
        n_ouv = sum(1 for p in pf.get("positions", []) if _nom_strat(p) == str(strat))
"""
G1_NOUVEAU = r"""    # Places hausse_hebdo (25/12/2026, demande de l'utilisateur) : avec HEBDO_PLACES dans .env, ses places remplacent,
    # quel que soit son statut, la limite « 1 a 4 positions en probation ». Regle coupee ou erreur : la limite d'avant joue.
    if pf is not None and str(strat or "").lower() == "hausse_hebdo":
        try:
            import places_hebdo as _ph
            _v_h = _ph.verdict(pf) if _ph.actif() else None
        except Exception:
            _v_h = None
        if _v_h is not None:
            return (True, st) if _v_h["ok"] else (False, _v_h["raison"])
""" + G1_ANCIEN
BLOCS_REG = ((G1_ANCIEN, G1_NOUVEAU),)

# ------------------------------------------------------------------ porte_entree.py
E1_ANCIEN = r"""        if _actif("CHALEUR"):
            if not bloque and ch["n_crypto"] >= max_pos:
                bloque = f"deja {ch['n_crypto']} positions crypto ouvertes (max {max_pos}, toutes correlees a BTC)"
            elif not bloque and ch["risque_apres"] > _rtm:
                bloque = f"risque total ouvert {ch['risque_ouvert']:.2f} + {risque_nouveau:.2f} > {_rtm:.2f} EUR ({RISQUE_TOTAL_PCT:g}% du capital)"
    except Exception:
        verdicts["chaleur"] = None
"""
E1_NOUVEAU = r"""        # PLACES HAUSSE_HEBDO (25/12/2026, demande de l'utilisateur) : pour cette strategie seule, le nombre de positions
        # et le risque ouvert de la chaleur sont remplaces par ses places (places_hebdo.py). Toute erreur -> chaleur normale.
        _places = None
        try:
            import places_hebdo as _ph
            if _ph.concerne(strategie):
                _places = _ph.verdict(pf)
                infos["places_hebdo"] = {k: _places.get(k) for k in ("places", "ouvertes", "gagnants")}
        except Exception:
            _places = None
        if _places is not None:
            verdicts["chaleur"] = bool(_places["ok"])
            if _actif("CHALEUR") and not bloque and not _places["ok"]:
                bloque = _places["raison"]
        elif _actif("CHALEUR"):
            if not bloque and ch["n_crypto"] >= max_pos:
                bloque = f"deja {ch['n_crypto']} positions crypto ouvertes (max {max_pos}, toutes correlees a BTC)"
            elif not bloque and ch["risque_apres"] > _rtm:
                bloque = f"risque total ouvert {ch['risque_ouvert']:.2f} + {risque_nouveau:.2f} > {_rtm:.2f} EUR ({RISQUE_TOTAL_PCT:g}% du capital)"
    except Exception:
        verdicts["chaleur"] = None
        _places = None
"""
E2_ANCIEN = r"""        if not gb["ok"] and not bloque and _actif("BAISSE"):
            bloque = gb["raison"]
"""
E2_NOUVEAU = r"""        # Places hausse_hebdo (25/12/2026) : la partie « nombre de positions » de la garde est remplacee par les places ;
        # la partie « stops recents » (reprise datee) bloque toujours, hausse_hebdo comprise.
        if not gb["ok"] and not bloque and _actif("BAISSE") and not (_places is not None and not gb.get("reprise")):
            bloque = gb["raison"]
"""
BLOCS_PORTE = ((E1_ANCIEN, E1_NOUVEAU), (E2_ANCIEN, E2_NOUVEAU))

# ------------------------------------------------------------------ pourquoi_pas_de_trade.py
D1_ANCIEN = r"""        print("  => la porte bloque TOUT en ce moment : " + ", ".join(bloque_tout) if bloque_tout else "  => la porte ne bloque rien de global en ce moment")
"""
D1_NOUVEAU = D1_ANCIEN + r"""        try:  # places hausse_hebdo (25/12/2026) : cette strategie a ses propres places
            import places_hebdo as _ph
            if _ph.actif():
                _v = _ph.verdict(pf_)
                print(f"  places hausse_hebdo : {_v['ouvertes']} ouverte(s) sur {_v['places']} ({_v['gagnants']} trade(s) gagnant(s) compte(s))")
                _stops = False
                try:
                    _stops = bool(pe.garde_baisse(pf_, tl if isinstance(tl, dict) else None).get("reprise"))
                except Exception:
                    pass
                if _v["ok"] and not _stops and bloque_tout and all(_b in ("chaleur", "garde de baisse") for _b in bloque_tout):
                    print("  => pour hausse_hebdo seulement, ces plafonds sont remplaces par ses places : elle peut encore ouvrir")
        except Exception:
            pass
"""
BLOCS_DIAG = ((D1_ANCIEN, D1_NOUVEAU),)

FICHIERS = ((BOT_PY, BLOCS_BOT), (REG_PY, BLOCS_REG), (PORTE_PY, BLOCS_PORTE), (DIAG_PY, BLOCS_DIAG))


def _services():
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


# ------------------------------------------------------------------ .env : seules les lignes HEBDO_PLACES* sont touchees
def _motif(cle):
    return re.compile(r"^\s*(?:export\s+)?" + re.escape(cle) + r"\s*=")


def valeur_env(texte, cle):
    v = None
    for ligne in texte.splitlines():
        if _motif(cle).match(ligne):
            v = ligne.split("=", 1)[1].strip().strip('"').strip("'")
    return v


def poser_env(texte, cle, val):
    """Texte du .env avec une seule ligne `cle=val` ; val None retire la ligne. Les autres lignes ne bougent pas."""
    out, fait = [], False
    for ligne in texte.splitlines(keepends=True):
        if _motif(cle).match(ligne):
            if val is not None and not fait:
                out.append("%s=%s\n" % (cle, val))
                fait = True
            continue
        out.append(ligne)
    if val is not None and not fait:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append("%s=%s\n" % (cle, val))
    return "".join(out)


def _lire_env():
    return _lire(ENV) if os.path.isfile(ENV) else ""


def _ecrire_env(texte):
    tmp = ENV + ".places_hebdo.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texte)
    try:
        os.chmod(tmp, os.stat(ENV).st_mode & 0o777)
    except Exception:
        pass
    os.replace(tmp, ENV)


def _entier(nom, defaut, mini, maxi):
    try:
        return max(mini, min(maxi, int(os.environ.get(nom, defaut))))
    except Exception:
        return defaut


def reglages_voulus():
    """Les quatre lignes a ecrire dans .env a la pose."""
    depuis = (os.environ.get("DEPUIS") or time.strftime("%Y-%m-%dT%H:%M")).strip().replace(" ", "T")[:16]
    return {"HEBDO_PLACES": str(_entier("PLACES", 20, 1, 80)), "HEBDO_PLACES_PAS": str(_entier("PAS", 10, 0, 80)),
            "HEBDO_PLACES_GAGNANTS": str(_entier("GAGNANTS", 5, 1, 1000)), "HEBDO_PLACES_DEPUIS": depuis}


def env_avec_reglages(texte, voulus):
    """(nouveau texte, cles ajoutees). Une ligne deja presente n'est pas changee."""
    ajoutees = []
    for cle in CLES:
        if valeur_env(texte, cle) is None:
            texte = poser_env(texte, cle, voulus[cle])
            ajoutees.append(cle)
    return texte, ajoutees


def env_sans_reglages(texte):
    for cle in CLES:
        texte = poser_env(texte, cle, None)
    return texte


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
        env = {k: v for k, v in os.environ.items() if k not in CLES}
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai, env=env)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _derniere_ligne(sortie):
    return ((sortie or "").strip().splitlines() or ["sans message"])[-1][:180]


def _garder(chemins):
    """Copie les fichiers de code presents dans sauvegardes/places_hebdo/<date>/ et rend ce dossier (.env n'est pas copie)."""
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


def _texte_places():
    rc, sortie = _python("import places_hebdo as p; print(p.texte_etat())")
    return sortie.strip() if rc == 0 else "Etat des places illisible : " + _derniere_ligne(sortie)


# ------------------------------------------------------------------ commandes
def etat():
    poses = []
    for chemin, blocs in FICHIERS:
        if not os.path.isfile(chemin):
            print("ARRET : " + chemin + " introuvable.")
            return 1
        _t, e = poser(_lire(chemin), blocs)
        poses.append(e == "deja")
        print("%-26s : %s" % (os.path.basename(chemin), "pose" if e == "deja" else "pas pose" if e == "pose" else e))
    if not os.path.isfile(MODULE):
        print("places_hebdo.py            : ABSENT du dossier")
        return 1
    env = _lire_env()
    for cle in CLES:
        v = valeur_env(env, cle)
        print("  .env : %s %s" % (cle, "absent" if v is None else "= " + v))
    if not all(poses):
        print("Le code n'est pas (entierement) pose : les anciens plafonds jouent.")
    print(_texte_places())
    return 0


def annuler():
    textes, avant, etats = {}, {}, {}
    for chemin, blocs in FICHIERS:
        textes[chemin] = _lire(chemin)
        avant[chemin], etats[chemin] = retirer(textes[chemin], blocs)
        if etats[chemin] not in ("retire", "absent"):
            print("ARRET : %s : %s. Rien n'a ete change." % (os.path.basename(chemin), etats[chemin]))
            return 1
    env = _lire_env()
    env_apres = env_sans_reglages(env)
    if all(e == "absent" for e in etats.values()) and env_apres == env:
        print("Rien a annuler : les places de hausse_hebdo ne sont pas posees.")
        return 0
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
    if env_apres != env:
        _ecrire_env(env_apres)
        print("Lignes HEBDO_PLACES* retirees de .env.")
    retires = [os.path.basename(c) for c in avant if etats[c] == "retire"]
    if retires:
        print("Blocs retires de : " + ", ".join(retires) + ".")
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    if bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que l'annulation joue : sudo systemctl restart " + " ".join(SERVICES))
    print("Les positions hausse_hebdo deja ouvertes restent suivies jusqu'a leur sortie ; aucune nouvelle tant que les anciens plafonds sont depasses.")
    print("PLACES_HEBDO_ANNULE : les anciens plafonds rejouent.")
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
    env = _lire_env()
    env_apres, ajoutees = env_avec_reglages(env, reglages_voulus())
    if not a_poser and not ajoutees:
        print("Les places de hausse_hebdo sont deja posees : rien a faire.")
        print(_texte_places())
        print("PLACES_HEBDO_POSE : deja en place.")
        return 0
    erreur = _compile(_lire(MODULE), MODULE)
    for chemin in a_poser:
        erreur = erreur or _compile(nouveaux[chemin], chemin)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    print("Code pret : les fichiers corriges se compilent.")

    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    d = _garder([c for c, _b in FICHIERS])
    print("Etat d'avant garde dans " + os.path.relpath(d, RACINE) + ".")

    def retour_arriere(motif):
        for chemin in a_poser:
            _ecrire(chemin, textes[chemin])
        if ajoutees:
            _ecrire_env(env)
        en_panne = _demarrer(arretes)
        print("RETOUR ARRIERE : " + motif + ". Les fichiers d'avant ont ete remis"
              + (" et le bot tourne." if not en_panne else ". ATTENTION : ne tourne pas : " + ", ".join(en_panne) + " (sudo systemctl status " + BOT + ")."))
        return 1

    for chemin in a_poser:
        _ecrire(chemin, nouveaux[chemin])
    if ajoutees:
        _ecrire_env(env_apres)
    if a_poser:
        print("Code pose : " + ", ".join(os.path.basename(c) for c in a_poser) + ".")
    if ajoutees:
        print("Lignes ajoutees a .env : " + ", ".join("%s=%s" % (c, valeur_env(env_apres, c)) for c in ajoutees) + ".")
    rc, sortie = _python("import places_hebdo as p, registre_strategies as r, porte_entree; "
                         "assert r._max_probation('ia_autonome') == 1; assert p.actif(); "
                         "assert r.autorisee('hausse_hebdo', {'positions': []})[0]; "
                         "compile(open('paper_trading.py', encoding='utf-8').read(), 'paper_trading.py', 'exec'); print('IMPORT_OK')")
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
    print(_texte_places())
    print("Rappel : la garde « 2 stops en 24 h », les 200 EUR de liquidites et les 6 ouvertures par jour restent en place.")
    print("Voir : python3 installer_places_hebdo.py etat | Retirer : python3 installer_places_hebdo.py annuler")
    print("PLACES_HEBDO_POSE : le code est en place.")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "etat":
        sys.exit(etat())
    if mode == "annuler":
        sys.exit(annuler())
    if mode:
        print("Usage : python3 installer_places_hebdo.py [etat|annuler]")
        sys.exit(2)
    sys.exit(installer())
