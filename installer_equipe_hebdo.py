#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
installer_equipe_hebdo.py — les quatre chantiers du 25/12/2026 autour de « hausse_hebdo », en une commande.

LA DEMANDE (25/12/2026) : « Fais tout, construis les quatre chantiers et teste ici avant de me donner la commande ».

CE QUE POSE CE SCRIPT
  1. EQUIPE      agents_mille_metiers.py : 55 agents de la famille « risque » (n° 520 a 571 et 589 a 591) quittent un
                 travail fini et deviennent les regleurs de hausse_hebdo. Toujours 1 000 metiers differents, les 945
                 autres gardent numero et metier. Les carnets des metiers remplaces sont ranges, pas jetes.
  2. CLASSEMENT  agents_mille_hebdo.py : chaque jour, les candidats de hausse_hebdo sont classes et notes dans
                 agents_mille_etat/ ; python3 agents_mille.py classement les compare a ce que le bot a pris.
  3. ESSAI       essai_papier.py : quand un carnet est « confirme », un message Telegram donne la commande pour
                 essayer la regle dans le bot a blanc. Seul l'utilisateur la lance. Trois retouches du bot :
                 strategies_tendance.py (une condition d'essai ne peut que REFUSER une entree ; duree de tenue propre a
                 hausse_hebdo), journal_erreurs.py (cette duree a l'ouverture), banc_essai.py (voir 4).
                 agents_mille_etat/reglages.env : AGENTS_TELEGRAM_CARNETS=1 si la ligne est absente (un choix deja
                 ecrit n'est pas change).
  4. CARNETS     agents_mille.py : un carnet « presque oui » qui ne peut rien apprendre est range (aucun cas 14 jours
                 apres sa premiere tenue possible, ou plus d'un an pour ses 20 premiers cas) ; banc_essai.py note le
                 regime du bitcoin a l'ouverture de chaque cas hausse_hebdo.

CE QUI NE CHANGE PAS
  Les agents n'ont aucun droit d'ouvrir et n'en gagnent aucun. Aucun filtre, aucun stop, aucune taille, aucun plafond
  du bot ne change a la pose. Aucune ligne de .env n'est lue ni ecrite a la pose. Aucun essai n'est lance.

Usage (les fichiers neufs sont a cote de ce script) :
  python3 pose_equipe_hebdo/installer_equipe_hebdo.py      pose (ne fait rien si c'est deja pose)
  python3 installer_equipe_hebdo.py etat                   ce qui est pose
  python3 installer_equipe_hebdo.py annuler                remet les fichiers d'avant (arrete d'abord un essai en cours)
Options : SANS_REDEMARRAGE=1, CIBLE=<dossier du bot>, ATTENTE_S=<secondes apres relance>.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

SOURCE = os.path.dirname(os.path.abspath(__file__))
RACINE = os.environ.get("CIBLE") or (os.path.dirname(SOURCE) if os.path.basename(SOURCE) == "pose_equipe_hebdo" else SOURCE)
GARDE = os.path.join(RACINE, "sauvegardes", "equipe_hebdo")
FICHE = os.path.join(GARDE, "fiche.json")
SERVICE_AGENTS = "agents_mille.service"
SERVICES_BOT = ("paper_trading.service", "chat_naturel.service")
REGLAGES_AGENTS = os.path.join(RACINE, "agents_mille_etat", "reglages.env")
REGLAGE_CARNETS = "AGENTS_TELEGRAM_CARNETS"
ENTIERS = ("agents_mille.py", "agents_mille_metiers.py")          # remplaces en entier (version d'avant gardee)
NEUFS = ("agents_mille_hebdo.py", "essai_papier.py")              # fichiers nouveaux
MOI = "installer_equipe_hebdo.py"

# ------------------------------------------------------------------ strategies_tendance.py
S1_ANCIEN = r'''HEBDO_PAUSE_J = int(_env("HAUSSE_HEBDO_PAUSE_J", "7"))         # un essai par crypto par 7 jours
'''
S1_NOUVEAU = S1_ANCIEN + r'''# 25/12/2026 : duree de tenue propre a hausse_hebdo (par defaut celle des strategies de tendance, 168 h). Un essai
# papier lance par l'utilisateur (essai_papier.py) peut la changer ; les positions deja ouvertes gardent la leur.
HEBDO_BARRIERE_H = int(_env("HAUSSE_HEBDO_BARRIERE_H", str(BARRIERE_H)))
'''
S2_ANCIEN = r'''def _essai_recent(sym, maintenant=None):
'''
S2_NOUVEAU = r'''def regime_btc():
    """'haut' si la derniere bougie journaliere TERMINEE du bitcoin cloture au-dessus de sa moyenne de EMA_JOURS jours,
    'bas' si elle cloture en dessous, None si on ne sait pas. Une note pour le banc d'entrainement (25/12/2026) :
    aucune decision d'achat n'en depend."""
    try:
        b = _bougies("BTCUSDT", "1d", max(TSMOM_SMA + 10, 260))
        cl = [x for x in _series(b)[0][:_indice_termine(b) + 1] if x]
        if len(cl) < EMA_JOURS + 5:
            return None
        e = _ema(cl, EMA_JOURS)
        return None if not e else ("haut" if cl[-1] > e else "bas")
    except Exception:
        return None


''' + S2_ANCIEN
S3_ANCIEN = r'''        out["raison"] = f"deja essayee ({essai}) : un essai par crypto par {HEBDO_PAUSE_J} jours"
        return out
    out["signal"] = True
    out["raison"] = (f"hausse de {r * 100:+.1f} % sur {HEBDO_JOURS} jours (bougie journaliere terminee) ; tenue 7 jours, "
'''
S3_NOUVEAU = r'''        out["raison"] = f"deja essayee ({essai}) : un essai par crypto par {HEBDO_PAUSE_J} jours"
        return out
    # 25/12/2026 : essai papier lance par l'utilisateur (essai_papier.py lancer N). Il ne peut que REFUSER cette entree ;
    # sans essai en cours, ou si sa condition est incalculable, rien ne change.
    try:
        import essai_papier as _ep
        _refus_essai = _ep.refus(sym, b1d, out["r_pct"], out["sl_pct"])
    except Exception:
        _refus_essai = None
    if _refus_essai:
        out["raison"] = str(_refus_essai)
        return out
    out["signal"] = True
    out["raison"] = (f"hausse de {r * 100:+.1f} % sur {HEBDO_JOURS} jours (bougie journaliere terminee) ; tenue {HEBDO_BARRIERE_H / 24:g} jours, "
'''
S4_ANCIEN = r'''        return False, "tenue 7 jours : stop large ou barriere de temps, pas de sortie propre"
'''
S4_NOUVEAU = r'''        return False, f"tenue {HEBDO_BARRIERE_H / 24:g} jours : stop large ou barriere de temps, pas de sortie propre"
'''
BLOCS_ST = ((S1_ANCIEN, S1_NOUVEAU), (S2_ANCIEN, S2_NOUVEAU), (S3_ANCIEN, S3_NOUVEAU), (S4_ANCIEN, S4_NOUVEAU))

# ------------------------------------------------------------------ journal_erreurs.py (preparer_entree)
J1_ANCIEN = r'''        sl = float(_sl_large)
        tp = round(sl * float(_st.TP_RATIO), 2)
        barriere = int(_st.BARRIERE_H)
'''
J1_NOUVEAU = r'''        sl = float(_sl_large)
        tp = round(sl * float(_st.TP_RATIO), 2)
        barriere = int(getattr(_st, "HEBDO_BARRIERE_H", _st.BARRIERE_H))   # 25/12/2026 : duree propre a hausse_hebdo
'''
J2_ANCIEN = r'''        raison_sl = (f"hausse_hebdo: stop large {sl}% (2 x ATR 14 j) | objectif {tp}% | barriere {barriere} h | montant {montant:.2f} EUR"
'''
J2_NOUVEAU = r'''        raison_sl = (f"hausse_hebdo: stop large {sl}% ({_st.HEBDO_ATR_MULT:g} x ATR {_st.HEBDO_ATR_J} j) | objectif {tp}% | barriere {barriere} h | montant {montant:.2f} EUR"
'''
BLOCS_JE = ((J1_ANCIEN, J1_NOUVEAU), (J2_ANCIEN, J2_NOUVEAU))

# ------------------------------------------------------------------ banc_essai.py
B1_ANCIEN = r'''            import strategies_tendance as st
            duree = float(st.BARRIERE_H)
        except Exception:
            duree = 168.0
        return large, duree
    except Exception:
        return None
'''
B1_NOUVEAU = r'''            import strategies_tendance as st
            duree = float(getattr(st, "HEBDO_BARRIERE_H", st.BARRIERE_H))
        except Exception:
            duree = 168.0
        return large, duree
    except Exception:
        return None


def _regime_btc():
    """'haut' / 'bas' / None : le bitcoin au-dessus ou sous sa moyenne de 84 jours (bougie journaliere terminee).
    25/12/2026 : note a l'ouverture de chaque cas hausse_hebdo, pour comparer les deux regimes. Ne leve jamais."""
    try:
        import strategies_tendance as st
        r = st.regime_btc()
        return r if r in ("haut", "bas") else None
    except Exception:
        return None
'''
B2_ANCIEN = r'''                    if propre:
                        ouverte["heures"] = propre[1]
'''
B2_NOUVEAU = B2_ANCIEN + r'''                    if strat == "hausse_hebdo":
                        ouverte["btc"] = _regime_btc()
'''
B3_ANCIEN = r'''            if st:
                out[cle][nom] = st
    return out
'''
B3_NOUVEAU = r'''            if st:
                out[cle][nom] = st
    out["hebdo_btc"] = {}                        # 25/12/2026 : hausse_hebdo selon le regime du bitcoin a l'ouverture
    for nom in ("haut", "bas", "non_note"):
        st = _stats([e for e in evs if str(e.get("strategie")) == "hausse_hebdo"
                     and (e.get("btc") if e.get("btc") in ("haut", "bas") else "non_note") == nom])
        if st:
            out["hebdo_btc"][nom] = st
    return out
'''
B4_ANCIEN = r'''    c = b.get("comparaison")
    if c:
        l.append("")
        l.append(f"Signaux contre temoin : ecart moyen {_fr(c['ecart'])} % par position sur {c['jours']} jour(s) communs ; {c['avis']}.")
'''
B4_NOUVEAU = r'''    hb = b.get("hebdo_btc") or {}
    if hb:
        l.append("")
        l.append("hausse_hebdo selon le bitcoin a l'ouverture (au-dessus ou sous sa moyenne de 84 jours, bougie journaliere terminee)")
        for cle, nom in (("haut", "bitcoin au-dessus"), ("bas", "bitcoin en dessous"), ("non_note", "regime non note")):
            if cle in hb:
                l.append(_ligne(nom, hb[cle]))
        if "non_note" in hb:
            l.append("  « regime non note » : les cas ouverts avant la pose de cette note.")
''' + B4_ANCIEN
BLOCS_BANC = ((B1_ANCIEN, B1_NOUVEAU), (B2_ANCIEN, B2_NOUVEAU), (B3_ANCIEN, B3_NOUVEAU), (B4_ANCIEN, B4_NOUVEAU))

RETOUCHES = (("strategies_tendance.py", BLOCS_ST), ("journal_erreurs.py", BLOCS_JE), ("banc_essai.py", BLOCS_BANC))


# ------------------------------------------------------------------ outils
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
    tmp = chemin + ".equipe_hebdo.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    try:
        os.chmod(tmp, os.stat(chemin).st_mode & 0o777)
    except Exception:
        pass
    os.replace(tmp, chemin)


def _compile(texte, nom):
    try:
        compile(texte, nom, "exec")   # controle de syntaxe seul, aucun fichier ecrit
        return None
    except Exception as e:
        return os.path.basename(nom) + " ne se compile pas : " + str(e)[:160]


def _fiche():
    try:
        with open(FICHE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _noter(**maj):
    d = _fiche()
    d.update(maj)
    os.makedirs(GARDE, exist_ok=True)
    with open(FICHE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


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


def _arreter(services):
    """(etat, services arretes). etat : 'arrete', 'inactif', 'saute' (SANS_REDEMARRAGE=1) ou 'refus' (sudo)."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return "saute", []
    actifs = [s for s in services if _actif(s)]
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


def _python(code, delai=300):
    """(code de retour, sortie) d'un petit programme lance dans le dossier du bot, sans ecrire de .pyc."""
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _derniere_ligne(sortie):
    return ((sortie or "").strip().splitlines() or ["sans message"])[-1][:200]


def regler_message_carnets():
    """Ajoute AGENTS_TELEGRAM_CARNETS=1 a agents_mille_etat/reglages.env si la ligne n'y est pas. Un choix deja ecrit
    (0 ou 1) n'est jamais change. Rend 'ajoute', 'deja a 1', 'laisse a <valeur>' ou 'echec'."""
    try:
        lignes = _lire(REGLAGES_AGENTS).splitlines() if os.path.isfile(REGLAGES_AGENTS) else []
        for x in lignes:
            if x.strip().startswith(REGLAGE_CARNETS + "="):
                v = x.split("=", 1)[1].strip()
                return "deja a 1" if v == "1" else "laisse a " + v
        os.makedirs(os.path.dirname(REGLAGES_AGENTS), exist_ok=True)
        with open(REGLAGES_AGENTS, "w", encoding="utf-8") as f:
            f.write("\n".join(lignes + [REGLAGE_CARNETS + "=1"]) + "\n")
        return "ajoute"
    except Exception:
        return "echec"


CONTROLE_AGENTS = (
    "import agents_mille_metiers as MT, agents_mille as A, agents_mille_hebdo as H, essai_papier as E; "
    "c = MT.catalogue(); assert len(c) == 1000, len(c); "
    "assert len({a['code'] for a in c}) == 1000; assert len({a['question'] for a in c}) == 1000; "
    "assert len({a['intitule'] for a in c}) == 1000; assert [a['id'] for a in c] == list(range(1, 1001)); "
    "h = [a for a in c if a['type'] == 'hebdo']; assert len(h) == 55, len(h); "
    "assert callable(A.tour) and callable(H.noter) and callable(E.refus); "
    "print('EQUIPE_OK', len(h), sum(1 for a in h if 'impossible' not in E.plan(a)))")
CONTROLE_BOT = (
    "import strategies_tendance as st, banc_essai as b, journal_erreurs, essai_papier as E; "
    "assert st.HEBDO_BARRIERE_H == st.BARRIERE_H or st._env('HAUSSE_HEBDO_BARRIERE_H', None); "
    "assert callable(st.regime_btc) and callable(b._regime_btc); "
    "assert E.refus('XXXUSDT', [], None, None) is None; "
    "print('BOT_OK', st.HEBDO_BARRIERE_H)")


# ------------------------------------------------------------------ commandes
def etat():
    f = _fiche()
    print("Dossier : " + RACINE)
    for nom in ENTIERS + NEUFS:
        chemin = os.path.join(RACINE, nom)
        if not os.path.isfile(chemin):
            print("%-26s : absent" % nom)
            continue
        e = empreinte(_lire(chemin))
        print("%-26s : %s" % (nom, "pose" if e == (f.get("poses") or {}).get(nom) else "present, pas la version posee par ce script"))
    for nom, blocs in RETOUCHES:
        chemin = os.path.join(RACINE, nom)
        if not os.path.isfile(chemin):
            print("%-26s : absent" % nom)
            continue
        _t, e = poser(_lire(chemin), blocs)
        print("%-26s : %s" % (nom, "pose" if e == "deja" else "pas pose" if e == "pose" else e))
    print("Message Telegram des carnets : " + ("actif" if regler_message_carnets_lire() == "1" else "coupe ou absent"))
    rc, sortie = _python(CONTROLE_AGENTS)
    print("Agents : " + (_derniere_ligne(sortie) if rc == 0 else "controle en echec : " + _derniere_ligne(sortie)))
    rc, sortie = _python("import essai_papier as E; E.cmd_etat()")
    print(sortie.strip() if rc == 0 else "Essai papier : illisible (" + _derniere_ligne(sortie) + ")")
    return 0


def regler_message_carnets_lire():
    try:
        for x in _lire(REGLAGES_AGENTS).splitlines():
            if x.strip().startswith(REGLAGE_CARNETS + "="):
                return x.split("=", 1)[1].strip()
    except Exception:
        pass
    return None


def installer():
    if os.path.abspath(SOURCE) == os.path.abspath(RACINE) and not _fiche().get("poses"):
        print("ARRET : ce script se lance depuis le dossier pose_equipe_hebdo/ (les fichiers neufs sont a cote de lui).")
        return 1
    for nom in ENTIERS + NEUFS:
        if not os.path.isfile(os.path.join(SOURCE, nom)):
            print("ARRET : " + nom + " manque a cote de ce script. Rien n'a ete change.")
            return 1
    for nom in ENTIERS + tuple(n for n, _b in RETOUCHES):
        if not os.path.isfile(os.path.join(RACINE, nom)):
            print("ARRET : " + nom + " introuvable dans " + RACINE + ". Rien n'a ete change.")
            return 1
    neufs = {nom: _lire(os.path.join(SOURCE, nom)) for nom in ENTIERS + NEUFS}
    avant = {nom: _lire(os.path.join(RACINE, nom)) for nom in ENTIERS + NEUFS if os.path.isfile(os.path.join(RACINE, nom))}
    textes, nouveaux, etats = {}, {}, {}
    for nom, blocs in RETOUCHES:
        textes[nom] = _lire(os.path.join(RACINE, nom))
        nouveaux[nom], etats[nom] = poser(textes[nom], blocs)
        if etats[nom] not in ("pose", "deja"):
            print("ARRET : %s : %s. Ce n'est pas une version connue." % (nom, etats[nom]))
            print("Empreinte sha256 du fichier trouve : " + empreinte(textes[nom]))
            print("Rien n'a ete change.")
            return 1
    a_copier = [nom for nom in ENTIERS + NEUFS if avant.get(nom) != neufs[nom]]
    a_retoucher = [nom for nom, _b in RETOUCHES if etats[nom] == "pose"]
    if not a_copier and not a_retoucher:
        print("Tout est deja pose : rien a faire.")
        print("Message Telegram des carnets : " + regler_message_carnets() + ".")
        print("EQUIPE_HEBDO_POSE : deja en place.")
        return 0
    erreur = None
    for nom in a_copier:
        erreur = erreur or _compile(neufs[nom], nom)
    for nom in a_retoucher:
        erreur = erreur or _compile(nouveaux[nom], nom)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    print("Code pret : les %d fichiers se compilent." % (len(a_copier) + len(a_retoucher)))

    ag, ag_arretes = _arreter([SERVICE_AGENTS])
    bot, bot_arretes = ("inactif", []) if not a_retoucher else _arreter(SERVICES_BOT)
    if ag == "refus" or bot == "refus":
        _demarrer(ag_arretes + bot_arretes)
        print("ARRET : sudo demande un mot de passe, les services n'ont pas pu etre arretes. Rien n'a ete change.")
        return 1
    d = os.path.join(GARDE, time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(d, exist_ok=True)
    for nom in list(avant) + [n for n, _b in RETOUCHES]:
        shutil.copy2(os.path.join(RACINE, nom), os.path.join(d, nom))
    absents = [nom for nom in NEUFS if nom not in avant]
    print("Etat d'avant garde dans " + os.path.relpath(d, RACINE) + ".")

    def retour_arriere(motif):
        for nom in a_copier:
            if nom in avant:
                _ecrire(os.path.join(RACINE, nom), avant[nom])
            else:
                try:
                    os.remove(os.path.join(RACINE, nom))
                except OSError:
                    pass
        for nom in a_retoucher:
            _ecrire(os.path.join(RACINE, nom), textes[nom])
        en_panne = _demarrer(ag_arretes + bot_arretes)
        print("RETOUR ARRIERE : " + motif + ". Les fichiers d'avant ont ete remis"
              + (" et les services tournent." if not en_panne else ". ATTENTION : ne tourne pas : " + ", ".join(en_panne) + "."))
        return 1

    for nom in a_copier:
        _ecrire(os.path.join(RACINE, nom), neufs[nom])
    for nom in a_retoucher:
        _ecrire(os.path.join(RACINE, nom), nouveaux[nom])
    rc, sortie = _python(CONTROLE_AGENTS)
    if rc != 0 or "EQUIPE_OK" not in sortie:
        return retour_arriere("le controle des agents a echoue (" + _derniere_ligne(sortie) + ")")
    print("Agents : 1 000 metiers differents, dont 55 regleurs de hausse_hebdo (%s essayables dans le bot a blanc)."
          % _derniere_ligne(sortie).split()[-1])
    rc, sortie = _python(CONTROLE_BOT)
    if rc != 0 or "BOT_OK" not in sortie:
        return retour_arriere("le controle du bot a echoue (" + _derniere_ligne(sortie) + ")")
    print("Bot : les trois retouches se chargent ; tenue de hausse_hebdo inchangee (%s h) ; aucun essai en cours."
          % _derniere_ligne(sortie).split()[-1])
    if os.path.abspath(SOURCE) != os.path.abspath(RACINE):
        shutil.copy2(os.path.join(SOURCE, MOI), os.path.join(RACINE, MOI))
    premier = _fiche().get("premier") or os.path.relpath(d, RACINE)
    _noter(premier=premier, dernier=os.path.relpath(d, RACINE), absents=sorted(set((_fiche().get("absents") or []) + absents)),
           poses={nom: empreinte(neufs[nom]) for nom in ENTIERS + NEUFS}, date=time.strftime("%Y-%m-%d %H:%M"))
    msg = regler_message_carnets()
    print("Message Telegram des carnets : " + msg + ("" if msg in ("ajoute", "deja a 1") else
                                                     " (pour l'activer : mettre AGENTS_TELEGRAM_CARNETS=1 dans agents_mille_etat/reglages.env)") + ".")
    en_panne = _demarrer(bot_arretes)
    if en_panne:
        return retour_arriere("le bot ne redemarre pas avec le nouveau code (" + ", ".join(en_panne) + ")")
    en_panne = _demarrer(ag_arretes)
    if en_panne:
        print("ATTENTION : le service des agents ne tourne pas : sudo systemctl restart " + SERVICE_AGENTS)
    if "saute" in (ag, bot):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer : sudo systemctl restart " + " ".join((SERVICE_AGENTS,) + SERVICES_BOT))
    elif ag == "inactif":
        print("Le service des agents ne tournait pas : il n'a pas ete lance.")
    print("")
    print("Au prochain tour des agents (dans l'heure) : les 55 regleurs repondent, les carnets des metiers remplaces sont")
    print("ranges (python3 agents_mille.py carnets fermes) et le premier classement est note.")
    print("  python3 agents_mille.py liste risque      les regleurs et leurs questions")
    print("  python3 agents_mille.py classement        les candidats du jour, et ce que le bot a pris")
    print("  python3 essai_papier.py                   les regles essayables (aucune ne se lance toute seule)")
    print("Retour arriere : python3 installer_equipe_hebdo.py annuler")
    print("EQUIPE_HEBDO_POSE : en place.")
    return 0


def annuler():
    f = _fiche()
    if not f.get("premier"):
        print("Rien a annuler : l'equipe de hausse_hebdo n'a pas ete posee par ce script.")
        return 0
    d = os.path.join(RACINE, f["premier"])
    for nom in ENTIERS:
        if not os.path.isfile(os.path.join(d, nom)):
            print("ARRET : la sauvegarde de %s manque dans %s. Rien n'a ete change." % (nom, f["premier"]))
            return 1
    avant, etats = {}, {}
    for nom, blocs in RETOUCHES:
        avant[nom], etats[nom] = retirer(_lire(os.path.join(RACINE, nom)), blocs)
        if etats[nom] not in ("retire", "absent"):
            print("ARRET : %s : %s. Rien n'a ete change." % (nom, etats[nom]))
            return 1
        erreur = _compile(avant[nom], nom)
        if erreur:
            print("ARRET : " + erreur + ". Rien n'a ete change.")
            return 1
    if os.path.isfile(os.path.join(RACINE, "essai_papier.py")):
        rc, sortie = _python("import essai_papier as E; E.cmd_arreter()")
        print(sortie.strip() if rc == 0 else "ATTENTION : l'essai papier n'a pas pu etre arrete (" + _derniere_ligne(sortie) + ")")
        if rc != 0:
            print("ARRET : rien n'a ete change. A faire d'abord : python3 essai_papier.py arreter")
            return 1
    ag, ag_arretes = _arreter([SERVICE_AGENTS])
    bot, bot_arretes = _arreter(SERVICES_BOT)
    if ag == "refus" or bot == "refus":
        _demarrer(ag_arretes + bot_arretes)
        print("ARRET : sudo demande un mot de passe, les services n'ont pas pu etre arretes. Rien n'a ete change.")
        return 1
    g = os.path.join(GARDE, "avant_annulation_" + time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(g, exist_ok=True)
    for nom in ENTIERS + NEUFS + tuple(n for n, _b in RETOUCHES):
        if os.path.isfile(os.path.join(RACINE, nom)):
            shutil.copy2(os.path.join(RACINE, nom), os.path.join(g, nom))
    for nom in ENTIERS:
        shutil.copy2(os.path.join(d, nom), os.path.join(RACINE, nom))
    for nom in NEUFS:
        if nom in (f.get("absents") or []):
            try:
                os.remove(os.path.join(RACINE, nom))
            except OSError:
                pass
        elif os.path.isfile(os.path.join(d, nom)):
            shutil.copy2(os.path.join(d, nom), os.path.join(RACINE, nom))
    for nom in avant:
        if etats[nom] == "retire":
            _ecrire(os.path.join(RACINE, nom), avant[nom])
    _noter(premier=None, poses={}, annule=time.strftime("%Y-%m-%d %H:%M"))
    en_panne = _demarrer(bot_arretes + ag_arretes)
    print("Fichiers d'avant remis (etat d'avant l'annulation garde dans " + os.path.relpath(g, RACINE) + ").")
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    if "saute" in (ag, bot):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer : sudo systemctl restart " + " ".join((SERVICE_AGENTS,) + SERVICES_BOT))
    print("A savoir : les carnets ranges avec la raison « metier remplace » restent dans carnets_fermes.json ; les anciens")
    print("metiers rouvrent un carnet s'ils redisent « oui ». Le reglage du message Telegram n'est pas touche.")
    print("EQUIPE_HEBDO_ANNULE : les fichiers d'avant rejouent.")
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "installer"
    if cmd == "etat":
        return etat()
    if cmd == "annuler":
        return annuler()
    if cmd == "installer":
        return installer()
    print("Usage : python3 installer_equipe_hebdo.py [etat|annuler]")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
