#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
installer_jarvis_metiers.py — pose les six metiers de Jarvis (jarvis_metiers.py) a cote du lecteur d'actualite.

Ce que fait la pose, dans l'ordre, chaque etape avec sa sauvegarde et son retour arriere :
  1. controle : le lecteur d'actualite est pose (installer_jarvis_lecteur.py), les fichiers se compilent ;
  2. journal_erreurs.py : un bloc de LECTURE (la lecon ecrite par Jarvis complete un trade perdant qui n'en a pas) ;
     controle de chargement, sinon le fichier d'avant est remis ;
  3. garde de la fiche : le service OpenJarvis efface son fichier memoire a chaque demarrage (un petit fichier dans
     /etc/systemd/system/openjarvis.service.d/). Sans cette garde, la fiche n'est jamais ecrite ;
  4. consigne de Jarvis : une phrase changee dans ~/.openjarvis/config.toml (il peut citer le releve du bot), puis relance
     d'OpenJarvis. Si la consigne trouvee n'est pas celle d'origine, elle est laissee telle quelle ;
  5. relance du bot papier (s'il tournait) et du service de lecture ;
  6. premier passage (calendrier, Kraken, journal, lecons, fiche) ; essai etiquete du lecteur refait si la consigne a change ;
  7. un resume d'essai est envoye sur le Telegram de Jarvis, s'il est branche.

Ce que la pose ne fait pas : aucune securite du bot touchee, aucun droit d'ouvrir, .env intact, jeton jamais affiche.

Usage :
  python3 installer_jarvis_metiers.py            pose
  python3 installer_jarvis_metiers.py etat       ou on en est
  python3 installer_jarvis_metiers.py annuler    retire tout (le lecteur d'actualite reste)

Options : CIBLE=<dossier du bot>, SANS_REDEMARRAGE=1 (aucun appel a systemd), ATTENTE_S, SANS_ESSAI=1, SANS_TELEGRAM=1.
"""
import os
import shutil
import sys
import time

import installer_jarvis_lecteur as il

RACINE = il.RACINE
JOURNAL_PY = os.path.join(RACINE, "journal_erreurs.py")
MODULE = os.path.join(RACINE, "jarvis_metiers.py")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "jarvis_metiers")
JARVIS = "openjarvis.service"
GARDE_DOSSIER = "/etc/systemd/system/" + JARVIS + ".d"
GARDE = GARDE_DOSSIER + "/10-fiche-jarvis.conf"
SANS_SYSTEMD = il.SANS_SYSTEMD

J_ANCIEN = "def resume_pour_ia(symboles=None, ctx_par_sym=None):\n"
J_NOUVEAU = '''# 29/12/2026 : la lecon ecrite par Jarvis (jarvis_lecons.json) complete un trade perdant reste sans post-mortem.
# Lecture seule : rien n'est ecrit dans journal_erreurs.json. Module absent ou erreur = comportement d'avant.
_similaires_sans_jarvis = similaires


def similaires(sym, ctx=None, n=4):
    res = _similaires_sans_jarvis(sym, ctx, n)
    try:
        import jarvis_metiers as _jm
        return _jm.avec_lecons(res)
    except Exception:
        return res


''' + J_ANCIEN
BLOCS = [(J_ANCIEN, J_NOUVEAU)]

CONSIGNE_ANCIENNE = ("Tu n'as acces ni a son bot de trading, ni a ses comptes, ni aux cours des marches : si on te demande un prix, "
                     "un solde, une position ou un resultat, dis que tu ne le sais pas et renvoie vers le chat Telegram du bot.")
CONSIGNE_NOUVELLE = ("Tu n'as la main ni sur son bot de trading, ni sur ses comptes, et tu ne connais pas les cours des marches. "
                     "Sur le bot, tu ne sais que ce qui est ecrit dans le RELEVE AUTOMATIQUE DU BOT DE TRADING place plus bas, "
                     "s'il y en a un : cite ses lignes sans changer un seul nombre. Pour tout ce qui n'y figure pas (prix, solde, "
                     "position ou resultat), dis que tu ne le sais pas et renvoie vers le chat Telegram du bot.")


def maison():
    return os.path.join(os.path.expanduser("~"), ".openjarvis")


def changer_consigne(texte, vers_nouvelle=True):
    """(texte de config.toml, etat) ; etat : 'change', 'deja' ou 'autre' (consigne inconnue : laissee telle quelle)."""
    de, vers = (CONSIGNE_ANCIENNE, CONSIGNE_NOUVELLE) if vers_nouvelle else (CONSIGNE_NOUVELLE, CONSIGNE_ANCIENNE)
    if vers in texte:
        return texte, "deja"
    if texte.count(de) != 1:
        return texte, "autre"
    return texte.replace(de, vers), "change"


def texte_garde():
    return "[Service]\nExecStartPre=/bin/rm -f %s\n" % os.path.join(maison(), "MEMORY.md")


def _garder(chemins):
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


def _noter(**champs):
    """Ecrit des reglages dans jarvis_metiers.json par le module lui-meme (meme format, meme dossier)."""
    code = ("import json, sys, jarvis_metiers as m; d = m.etat(); c = json.loads(sys.argv[1]); "
            "print('ALERTE_OUI' if (d.get('fiche') or {}).get('alerte') else 'ALERTE_NON'); "
            "d['coupe'] = c['coupe']; d['fiche'] = dict({k: v for k, v in (d.get('fiche') or {}).items() if k == 'pid'}, garde=c['garde']); "
            "m._sauver(d); print('NOTE_OK')")
    import json
    import subprocess
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code, json.dumps(champs)], cwd=RACINE, capture_output=True, text=True, timeout=60)
        return ("ALERTE" if "ALERTE_OUI" in (r.stdout or "") else True) if "NOTE_OK" in (r.stdout or "") else False
    except Exception:
        return False


def poser_garde():
    """True si le service OpenJarvis efface desormais son fichier memoire a chaque demarrage."""
    local = os.path.join(RACINE, "10-fiche-jarvis.conf")
    with open(local, "w", encoding="utf-8") as f:
        f.write(texte_garde())
    if SANS_SYSTEMD:
        return True
    ok = il._sudo("mkdir", "-p", GARDE_DOSSIER) and il._sudo("cp", local, GARDE) and il._sudo("systemctl", "daemon-reload")
    return bool(ok) and os.path.isfile(GARDE)


def _attendre_jarvis(secondes=120):
    fin = time.time() + secondes
    while time.time() < fin:
        if il._jarvis_repond():
            return True
        time.sleep(4)
    return False


def _relancer_jarvis():
    """'saute', 'inactif', 'ok' ou 'panne'. Le fichier memoire est retire avant : Jarvis repart sans fiche."""
    try:
        os.remove(os.path.join(maison(), "MEMORY.md.tmp"))
    except OSError:
        pass
    if SANS_SYSTEMD:
        return "saute"
    if not il._actif(JARVIS):
        return "inactif"
    if not il._sudo("systemctl", "restart", JARVIS):
        return "panne"
    return "ok" if _attendre_jarvis() else "panne"


def _module(*commande, delai=900):
    import subprocess
    try:
        sys.stdout.flush()
        return subprocess.run([sys.executable, "-B", MODULE] + list(commande), cwd=RACINE, timeout=delai).returncode
    except Exception as e:
        print("Commande %s interrompue : %s" % (" ".join(commande), str(e)[:120]))
        return 1


def _lecteur_pose():
    try:
        return il.retirer(il._lire(il.CERVEAU_PY))[1] == "retire"
    except OSError:
        return False


# ------------------------------------------------------------------ commandes
def etat():
    if not os.path.isfile(JOURNAL_PY):
        print("ARRET : journal_erreurs.py introuvable dans " + RACINE)
        return 1
    e = il.retirer(il._lire(JOURNAL_PY), BLOCS)[1]
    print("journal_erreurs.py : " + ("bloc pose" if e == "retire" else "bloc absent" if e == "absent" else e) + ".")
    print("Lecteur d'actualite : " + ("pose" if _lecteur_pose() else "PAS pose") + ".")
    print("Garde de la fiche (effacement au demarrage d'OpenJarvis) : " + ("non verifiee (SANS_REDEMARRAGE=1)" if SANS_SYSTEMD
                                                                           else "en place" if os.path.isfile(GARDE) else "absente") + ".")
    try:
        c = changer_consigne(il._lire(os.path.join(maison(), "config.toml")))[1]
        print("Consigne de Jarvis : " + {"deja": "nouvelle (il peut citer le releve du bot)", "change": "d'origine", "autre": "autre texte, pas touchee"}[c] + ".")
    except OSError:
        print("Consigne de Jarvis : config.toml introuvable (OpenJarvis pas pose ?).")
    if not SANS_SYSTEMD:
        print("Service %s : %s." % (il.SERVICE, "actif" if il._actif(il.SERVICE) else "arrete"))
    if os.path.isfile(MODULE):
        _module("etat", delai=120)
    print("JARVIS_METIERS_ETAT : " + ("pose." if e == "retire" else "pas pose."))
    return 0


def annuler():
    if not os.path.isfile(JOURNAL_PY):
        print("ARRET : journal_erreurs.py introuvable dans " + RACINE)
        return 1
    texte = il._lire(JOURNAL_PY)
    avant, e = il.retirer(texte, BLOCS)
    if e not in ("retire", "absent"):
        print("ARRET : journal_erreurs.py : %s. Rien n'a ete change." % e)
        return 1
    cfg = os.path.join(maison(), "config.toml")
    d = _garder([JOURNAL_PY, cfg])
    print("Etat d'avant l'annulation garde dans " + os.path.relpath(d, RACINE) + ".")
    if e == "retire":
        erreur = il._compile(avant, JOURNAL_PY)
        if erreur:
            print("ARRET : " + erreur + ". Rien n'a ete change.")
            return 1
        il._ecrire(JOURNAL_PY, avant)
        print("Bloc retire de journal_erreurs.py.")
    if os.path.isfile(MODULE):
        print("Metiers : " + ("notes « coupes »." if _noter(coupe=True, garde=False) else "ATTENTION, la coupure n'a pas pu etre notee (ajoute JARVIS_METIERS=0 au .env)."))
    fiche = os.path.join(maison(), "MEMORY.md")
    try:
        with open(fiche, encoding="utf-8") as f:
            a_nous = f.read(200).lstrip().startswith("RELEVE AUTOMATIQUE DU BOT")
        if a_nous:
            os.remove(fiche)
            print("Fiche retiree de la memoire de Jarvis.")
    except OSError:
        pass
    consigne = "absente"
    try:
        nouveau, consigne = changer_consigne(il._lire(cfg), vers_nouvelle=False)
        if consigne == "change":
            il._ecrire(cfg, nouveau)
            print("Consigne d'origine remise dans config.toml.")
    except OSError:
        pass
    if not SANS_SYSTEMD:
        il._sudo("rm", "-f", GARDE)
        il._sudo("rmdir", GARDE_DOSSIER)
        il._sudo("systemctl", "daemon-reload")
        if consigne == "change":
            r = _relancer_jarvis()
            print("OpenJarvis : " + {"ok": "relance, il repond", "inactif": "il ne tournait pas", "panne": "ATTENTION, il ne repond pas (sudo systemctl restart %s)" % JARVIS}[r] + ".")
        if il._actif(il.SERVICE):
            il._sudo("systemctl", "restart", il.SERVICE)
    try:
        os.remove(os.path.join(RACINE, "10-fiche-jarvis.conf"))
    except OSError:
        pass
    if e == "retire":
        r = il._relancer_bot()
        if r == "panne":
            print("ATTENTION : le bot n'a pas redemarre. A lancer : sudo systemctl restart " + il.BOT)
            return 1
        print("Bot : " + {"ok": "relance et actif", "inactif": "il ne tournait pas, pas relance", "saute": "relance sautee (SANS_REDEMARRAGE=1)"}[r] + ".")
    print("Les carnets (jarvis_metiers.json, jarvis_lecons.json) restent sur le disque. Le lecteur d'actualite reste pose.")
    print("JARVIS_METIERS_RETRAIT : fait.")
    return 0


def installer():
    for chemin in (JOURNAL_PY, MODULE, il.MODULE, il.CERVEAU_PY):
        if not os.path.isfile(chemin):
            print("ARRET : " + chemin + " introuvable. Rien n'a ete change.")
            return 1
    if not _lecteur_pose():
        print("ARRET : le lecteur d'actualite n'est pas pose. A lancer d'abord : python3 installer_jarvis_lecteur.py")
        print("Rien n'a ete change.")
        return 1
    if "_metiers(" not in il._lire(il.MODULE):
        print("ARRET : jarvis_lecteur.py n'est pas la version qui appelle les metiers. Rien n'a ete change.")
        return 1
    texte = il._lire(JOURNAL_PY)
    nouveau, e = il.poser(texte, BLOCS)
    if e not in ("pose", "deja"):
        print("ARRET : journal_erreurs.py : %s. Ce n'est pas une version connue." % e)
        print("Empreinte sha256 du fichier trouve : " + il.empreinte(texte))
        print("Rien n'a ete change.")
        return 1
    erreur = il._compile(il._lire(MODULE), MODULE) or il._compile(il._lire(il.MODULE), il.MODULE) or (il._compile(nouveau, JOURNAL_PY) if e == "pose" else None)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    cfg = os.path.join(maison(), "config.toml")
    d = _garder([JOURNAL_PY, cfg])
    print("Etat d'avant garde dans " + os.path.relpath(d, RACINE) + ".")

    # 2. journal_erreurs.py
    if e == "deja":
        print("journal_erreurs.py : bloc deja pose.")
    else:
        il._ecrire(JOURNAL_PY, nouveau)
    rc, sortie = il._python("import inspect, journal_erreurs as je, jarvis_metiers as m, jarvis_lecteur as j; "
                            "assert '_jm.avec_lecons' in inspect.getsource(je.similaires); "
                            "assert isinstance(j.contexte_pour_ia(['BTCUSDT']), str); assert isinstance(m.texte_fiche(1798500000.0), str); "
                            "assert isinstance(je.similaires('BTCUSDT', {}), list); print('IMPORT_OK')", delai=180)
    if rc != 0 or "IMPORT_OK" not in sortie:
        if e == "pose":
            il._ecrire(JOURNAL_PY, texte)
        print("RETOUR ARRIERE : le code pose ne se charge pas dans le dossier du bot (" + il._derniere_ligne(sortie) + "). journal_erreurs.py d'avant a ete remis.")
        return 1
    if e == "pose":
        r = il._relancer_bot()
        if r == "panne":
            il._ecrire(JOURNAL_PY, texte)
            r2 = il._relancer_bot()
            print("RETOUR ARRIERE : apres relance, le bot ne tourne pas. journal_erreurs.py d'avant a ete remis"
                  + (" et le bot tourne." if r2 in ("ok", "saute", "inactif") else ". ATTENTION : le bot ne tourne pas (sudo systemctl status " + il.BOT + ")."))
            return 1
        print("journal_erreurs.py : bloc pose. Bot : " + {"ok": "relance et actif", "inactif": "il ne tournait pas, pas relance",
                                                          "saute": "relance sautee (SANS_REDEMARRAGE=1)"}[r] + ".")

    # 3. garde de la fiche
    etranger = False
    try:   # un fichier memoire qui n'est pas le notre (notes personnelles) : on ne pose pas la garde, elle l'effacerait
        with open(os.path.join(maison(), "MEMORY.md"), encoding="utf-8") as f:
            etranger = not f.read(200).lstrip().startswith("RELEVE AUTOMATIQUE DU BOT")
    except OSError:
        pass
    if etranger:
        print("Le fichier memoire de Jarvis (MEMORY.md) contient autre chose que la fiche : il n'est pas touche.")
    garde = os.path.isdir(maison()) and not etranger and poser_garde()
    print("Garde de la fiche : " + ("en place (OpenJarvis efface son fichier memoire a chaque demarrage)." if garde
                                    else "PAS posee : la fiche du chat ne sera pas ecrite (les cinq autres metiers marchent)."))
    note = _noter(coupe=False, garde=bool(garde))
    if not note:
        print("ATTENTION : le reglage des metiers n'a pas pu etre ecrit.")
    alerte = note == "ALERTE"

    # 4. consigne de Jarvis
    consigne = "absente"
    if garde and os.path.isfile(cfg):
        nouveau_cfg, consigne = changer_consigne(il._lire(cfg))
        if consigne == "change":
            il._ecrire(cfg, nouveau_cfg)
            r = _relancer_jarvis()
            if r == "panne":
                il._ecrire(cfg, changer_consigne(nouveau_cfg, vers_nouvelle=False)[0])
                r2 = _relancer_jarvis()
                _noter(coupe=False, garde=False)
                consigne = "remise"
                print("RETOUR ARRIERE : Jarvis ne repondait plus avec la nouvelle consigne. L'ancienne a ete remise"
                      + (" et il repond." if r2 in ("ok", "saute", "inactif") else ". ATTENTION : il ne repond pas (sudo systemctl restart " + JARVIS + ")."))
                print("La fiche du chat reste coupee ; les cinq autres metiers marchent.")
            else:
                print("Consigne de Jarvis : changee (il peut citer le releve du bot). OpenJarvis : " + {"ok": "relance, il repond", "inactif": "il ne tournait pas",
                                                                                                      "saute": "relance sautee (SANS_REDEMARRAGE=1)"}[r] + ".")
        else:
            print("Consigne de Jarvis : " + ("deja la nouvelle." if consigne == "deja" else "texte inconnu, laissee telle quelle (la fiche sera ecrite quand meme)."))
            if alerte:   # Jarvis avait redemarre avec la fiche en place : on le relance proprement, la garde efface le fichier
                r = _relancer_jarvis()
                print("OpenJarvis relance pour repartir sans fiche : " + {"ok": "il repond", "inactif": "il ne tournait pas", "panne": "ATTENTION, il ne repond pas",
                                                                         "saute": "relance sautee (SANS_REDEMARRAGE=1)"}[r] + ".")

    # 5. service de lecture, 6. premier passage, essai
    if not il.poser_service():
        print("ATTENTION : la boucle de lecture n'est pas relancee. A lancer : sudo systemctl restart " + il.SERVICE)
    elif not SANS_SYSTEMD:
        time.sleep(3)
        print("Service %s : %s." % (il.SERVICE, "relance et actif" if il._actif(il.SERVICE) else "PAS actif (sudo journalctl -u %s -n 20 --no-pager)" % il.SERVICE))
    if il._jarvis_repond():
        print("Premier passage (calendrier, Kraken, journal, lecons, fiche)...")
        _module("tour", delai=600)
        if consigne == "change" and os.environ.get("SANS_ESSAI") != "1":
            print("La consigne a change : essai etiquete du lecteur refait (14 titres lus deux fois, compter 3 a 6 minutes)...")
            sys.stdout.flush()
            il._module("essai")
            print("Lecteur : " + ("ARME." if il._arme() else "pas arme : il continue de noter dans son carnet, l'analyste ne recoit plus ses notes."))
    else:
        print("Jarvis ne repond pas sur son port : premier passage pas fait, la boucle le fera toute seule.")
    _module("etat", delai=120)

    # 7. resume d'essai
    if os.environ.get("SANS_TELEGRAM") == "1":
        print("Resume d'essai saute (SANS_TELEGRAM=1).")
    else:
        print("Envoi d'un resume d'essai sur le Telegram de Jarvis (une a deux minutes)...")
        _module("matin", "essai", delai=900)
    print("Voir : python3 installer_jarvis_metiers.py etat | Retirer : python3 installer_jarvis_metiers.py annuler")
    print("JARVIS_METIERS_POSE : en place.")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "etat":
        sys.exit(etat())
    if mode == "annuler":
        sys.exit(annuler())
    if mode:
        print("Usage : python3 installer_jarvis_metiers.py [etat|annuler]")
        sys.exit(2)
    sys.exit(installer())
