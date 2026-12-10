#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""garde_bitcoin.py — couper (ou remettre) la regle « pas d'achat tant que le bitcoin est sous sa moyenne » (10/12/2026).

Demande de l'utilisateur du 10/12/2026 : « Enleve le bitcoin comme garde fou ». Bot papier seulement (argent virtuel).

Ce que la regle faisait : dans la porte d'entree (porte_entree.py, filtre « tendance_lente »), aucun achat ne passait
tant que le BTC etait sous son EMA 84 jours. Ce script ecrit PORTE_TENDANCE_LENTE=0 dans .env : le filtre ne bloque
plus, mais il reste mesure (chaque candidat est toujours note et juge 8 h apres).

Mesure du 10/12/2026 sur huit ans (459 113 trades virtuels) : les achats faits quand le BTC est en tendance baissiere
perdent en moyenne -0,133 R par trade apres frais, intervalle [-0,167 ; -0,094], 0 annee gagnante sur 9. La regle est
donc coupee par decision de l'utilisateur, pas parce qu'elle serait mesuree nuisible.

Ce qui ne bouge pas : la garde de baisse (au plus 2 positions crypto et pause apres 2 stops tant que le BTC est sous
sa moyenne), tous les autres filtres, les droits d'ouvrir, l'apprentissage, et le module d'argent reel Kraken (il a
sa propre regle et ne lit pas ce reglage).

Lancer (depuis ~/agent-ia)            : python3 garde_bitcoin.py
Couper aussi le veto des professeurs  : python3 garde_bitcoin.py professeurs   (ENTONNOIR_PROFESSEURS=0 : la couche
                                        laisse passer mais reste mesuree)
Voir l'etat                           : python3 garde_bitcoin.py etat
Tout remettre comme avant             : python3 garde_bitcoin.py remettre

Seules les lignes PORTE_TENDANCE_LENTE et ENTONNOIR_PROFESSEURS de .env sont touchees ; aucune autre ligne n'est lue
a l'ecran ni modifiee.
"""
import json
import os
import re
import subprocess
import sys
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
ENV = os.path.join(RACINE, ".env")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "garde_bitcoin")
AVANT = os.path.join(DOSSIER_SAUVEGARDE, "avant.json")
SERVICES = ("paper_trading.service", "chat_naturel.service")
BOT = SERVICES[0]
CLE_TENDANCE = "PORTE_TENDANCE_LENTE"
CLE_PROFESSEURS = "ENTONNOIR_PROFESSEURS"
CLES = (CLE_TENDANCE, CLE_PROFESSEURS)


def _motif(cle):
    return re.compile(r"^\s*(?:export\s+)?" + re.escape(cle) + r"\s*=")


def valeur(texte, cle):
    """Valeur de `cle` dans le texte d'un .env (la derniere ligne gagne), ou None si elle n'y est pas."""
    v = None
    for ligne in texte.splitlines():
        if _motif(cle).match(ligne):
            v = ligne.split("=", 1)[1].strip().strip('"').strip("'")
    return v


def poser(texte, cle, val):
    """Texte du .env avec une seule ligne `cle=val` ; val None retire la ligne. Les autres lignes ne bougent pas."""
    lignes = texte.splitlines(keepends=True)
    out, fait = [], False
    for ligne in lignes:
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
    with open(ENV, encoding="utf-8") as f:
        return f.read()


def _ecrire_env(texte):
    tmp = ENV + ".garde_bitcoin.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texte)
    try:
        st = os.stat(ENV)
        os.chmod(tmp, st.st_mode & 0o777)
    except Exception:
        pass
    os.replace(tmp, ENV)


def _memoire():
    try:
        with open(AVANT) as f:
            return json.load(f)
    except Exception:
        return {}


def _noter_avant(texte, cles):
    """Retient, une seule fois par cle, ce qu'il y avait avant (None = la ligne n'existait pas)."""
    m = _memoire()
    for cle in cles:
        if cle not in m:
            m[cle] = valeur(texte, cle)
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    with open(AVANT, "w") as f:
        json.dump(m, f)
    return m


def _actif(service):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", service], timeout=20).returncode == 0
    except Exception:
        return False


def _sudo(*cmd, delai=120):
    try:
        prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
        return subprocess.run(prefixe + list(cmd), timeout=delai, capture_output=True).returncode == 0
    except Exception:
        return False


def _services_a_relancer():
    """(etat, services). etat : 'ok', 'inactif', 'saute' (SANS_REDEMARRAGE=1) ou 'refus' (sudo demande un mot de passe)."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return "saute", []
    actifs = [s for s in SERVICES if _actif(s)]
    if not actifs:
        return "inactif", []
    if not _sudo("true", delai=20):
        return "refus", []
    return "ok", actifs


def _relancer(services):
    for s in services:
        _sudo("systemctl", "restart", s)
    if services:
        time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    return [s for s in services if not _actif(s)]


def _python(code, delai=180):
    env = {k: v for k, v in os.environ.items() if k not in CLES}
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai, env=env)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _mesure():
    """{'tendance': 'COUPE'|'ARME'|'?', 'professeurs': ..., 'baisse': ...} tel que le bot le lit dans son dossier."""
    code = ("import json\n"
            "d = {}\n"
            "try:\n"
            "    import porte_entree as pe\n"
            "    d['tendance'] = 'ARME' if pe._actif('TENDANCE_LENTE') else 'COUPE'\n"
            "    d['baisse'] = 'ARME' if pe._actif('BAISSE') else 'COUPE'\n"
            "except Exception:\n"
            "    pass\n"
            "try:\n"
            "    import entonnoir as en\n"
            "    d['professeurs'] = 'ARME' if en.armee('professeurs') else 'COUPE'\n"
            "except Exception:\n"
            "    pass\n"
            "print('MESURE' + json.dumps(d))\n")
    rc, sortie = _python(code)
    for ligne in sortie.splitlines():
        if ligne.startswith("MESURE"):
            try:
                return json.loads(ligne[6:])
            except Exception:
                break
    return {}


_MOTS = {"COUPE": "ne bloque plus", "ARME": "bloque", None: "etat illisible"}


def _afficher(m):
    print("  Regle du bitcoin (porte, tendance lente)  : " + _MOTS.get(m.get("tendance"), "etat illisible"))
    print("  Veto des professeurs                      : " + _MOTS.get(m.get("professeurs"), "etat illisible"))
    print("  Garde de baisse (2 positions, 2 stops)    : " + _MOTS.get(m.get("baisse"), "etat illisible") + " (jamais touchee par ce script)")


def etat():
    if not os.path.isfile(ENV):
        print("Pas de fichier .env dans " + RACINE + ".")
        return 1
    texte = _lire_env()
    for cle in CLES:
        v = valeur(texte, cle)
        print("  .env : %s %s" % (cle, "absent (valeur par defaut)" if v is None else "= " + v))
    _afficher(_mesure())
    return 0


def _appliquer(changements, message_ok):
    """changements : {cle: valeur ou None}. Ecrit, relance, verifie ; remet le .env d'avant si le bot ne repart pas."""
    if not os.path.isfile(ENV):
        print("ARRET : pas de fichier .env dans " + RACINE + ". Rien n'a ete change.")
        return 1
    ancien = _lire_env()
    nouveau = ancien
    for cle, val in changements.items():
        nouveau = poser(nouveau, cle, val)
    if nouveau == ancien:
        print("Le reglage est deja en place dans .env : rien a ecrire.")
    etat_services, services = _services_a_relancer()
    if etat_services == "refus":
        print("ARRET : sudo demande un mot de passe, le bot ne peut pas etre relance. Rien n'a ete change.")
        return 1
    if nouveau != ancien:
        _ecrire_env(nouveau)
        print(".env mis a jour : " + ", ".join("%s%s" % (c, "=" + v if v is not None else " retire") for c, v in changements.items()))
    en_panne = _relancer(services)
    if BOT in en_panne:
        _ecrire_env(ancien)
        encore = _relancer(services)
        print("RETOUR ARRIERE : le bot ne repartait pas. Le .env d'avant a ete remis"
              + (" et le bot tourne." if BOT not in encore else ". ATTENTION : le bot ne tourne pas (sudo systemctl status " + BOT + ")."))
        return 1
    if services:
        print("Services relances et en marche : " + ", ".join(s for s in services if s not in en_panne))
    if en_panne:
        print("ATTENTION : pas relance : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
    if etat_services == "inactif":
        print("Aucun service ne tournait : le reglage jouera au prochain demarrage du bot.")
    if etat_services == "saute":
        print("Relance sautee (SANS_REDEMARRAGE=1) : le bot relit .env tout seul en moins d'une minute.")
    _afficher(_mesure())
    print(message_ok)
    return 0


def couper(avec_professeurs=False):
    if not os.path.isfile(ENV):
        print("ARRET : pas de fichier .env dans " + RACINE + ". Rien n'a ete change.")
        return 1
    cles = (CLE_TENDANCE, CLE_PROFESSEURS) if avec_professeurs else (CLE_TENDANCE,)
    etat_services, _ = _services_a_relancer()
    if etat_services == "refus":
        print("ARRET : sudo demande un mot de passe, le bot ne peut pas etre relance. Rien n'a ete change.")
        return 1
    _noter_avant(_lire_env(), cles)
    rc = _appliquer({c: "0" for c in cles},
                    "GARDE_BITCOIN_COUPEE : la porte ne refuse plus les achats quand le bitcoin est sous sa moyenne."
                    + (" Le veto des professeurs laisse passer." if avec_professeurs else ""))
    if rc == 0:
        print("Rappel de la mesure sur huit ans : ces achats perdent en moyenne (-0,133 R par trade, 0 annee gagnante sur 9).")
        print("Pour tout remettre comme avant : python3 garde_bitcoin.py remettre")
    return rc


def remettre():
    m = _memoire()
    if not m:
        print("Rien a remettre : ce script n'a rien coupe ici.")
        return 0
    rc = _appliquer({c: m[c] for c in CLES if c in m}, "GARDE_BITCOIN_REMISE : les reglages d'avant sont de retour.")
    if rc == 0:
        try:
            os.replace(AVANT, AVANT + time.strftime(".%Y%m%d_%H%M%S"))
        except Exception:
            pass
    return rc


if __name__ == "__main__":
    commande = sys.argv[1] if len(sys.argv) > 1 else ""
    if commande == "etat":
        sys.exit(etat())
    if commande == "remettre":
        sys.exit(remettre())
    sys.exit(couper(avec_professeurs=(commande == "professeurs")))
