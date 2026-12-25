#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
essai_papier.py — essayer dans le bot a blanc la regle d'un regleur de « hausse_hebdo » (25/12/2026).

POURQUOI. Les agents mesurent, ils n'ont aucun droit d'ouvrir et ils n'en gagnent aucun ici. Quand le carnet d'un
regleur de hausse_hebdo passe a « confirme », il manquait un chemin pour que l'utilisateur, et lui seul, fasse essayer
cette regle par le bot a blanc. C'est ce fichier. Rien ne se lance tout seul : il faut taper la commande.

DEUX SORTES D'ESSAI (un seul essai a la fois)
  reglage    quelques lignes HAUSSE_HEBDO_* dans .env (tenue, stop, longueur de la hausse regardee), avec sauvegarde
             des valeurs d'avant, puis relance du bot. Les positions deja ouvertes gardent leur stop et leur duree.
  condition  une condition de plus avant un achat hausse_hebdo (bitcoin, largeur du marche, force de la hausse...).
             Elle ne peut que REFUSER une entree que le bot aurait prise ; elle n'en ajoute jamais, ne change ni la
             taille, ni le stop, ni aucun filtre. Si elle ne peut pas etre calculee, le bot fait comme aujourd'hui.
Ne sont PAS essayables (dits a la commande) : aucun stop, stop juge a la cloture, stop remonte, stop suiveur, vente a
un objectif, « apres un stop touche » — le bot ne sait pas les faire, et aucune securite n'est retiree pour un essai.

  python3 essai_papier.py                      l'essai en cours, ou les regleurs essayables
  python3 essai_papier.py lancer 534           lance l'essai de l'agent n° 534 (son carnet doit etre « confirme »)
  python3 essai_papier.py lancer 534 sans-preuve   le lance sans attendre le carnet (c'est dit en clair)
  python3 essai_papier.py bilan                ce que le bot a fait avant et depuis, les refus comptes
  python3 essai_papier.py arreter              remet les reglages d'avant et retire la condition
Options : SANS_REDEMARRAGE=1, CIBLE=<dossier du bot>, ATTENTE_S=<secondes apres relance>.
"""
import calendar
import json
import os
import re
import subprocess
import sys
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(RACINE, "essai_papier.json")
COMPTE = os.path.join(RACINE, "essai_papier_compte.json")
ANCIENS = os.path.join(RACINE, "essai_papier_anciens.jsonl")
ENV = os.path.join(RACINE, ".env")
PORTEFEUILLE = os.path.join(RACINE, "paper_trading.json")
SERVICES = ("paper_trading.service", "chat_naturel.service")
JOUR = 86400
EMA_J = 84
UNIVERS_MIN = 10               # cryptos lisibles en dessous desquelles la largeur du marche est dite inconnue
COMPTE_MAX = 3000

# reglage du regleur -> ligne de .env lue par strategies_tendance.py au demarrage du bot
REGLAGES = {"h": ("HAUSSE_HEBDO_BARRIERE_H", lambda x: str(int(round(float(x) * 24)))),
            "k": ("HAUSSE_HEBDO_ATR_MULT", lambda x: ("%g" % float(x))),
            "sl_min": ("HAUSSE_HEBDO_SL_MIN", lambda x: ("%g" % float(x))),
            "sl_max": ("HAUSSE_HEBDO_SL_MAX", lambda x: ("%g" % float(x))),
            "atr_n": ("HAUSSE_HEBDO_ATR_J", lambda x: str(int(x))),
            "L": ("HAUSSE_HEBDO_JOURS", lambda x: str(int(x)))}
BORNES = {"h": (1, 60), "k": (0.5, 6), "sl_min": (1, 15), "sl_max": (10, 30), "atr_n": (5, 60), "L": (7, 120)}
NON_ESSAYABLE = {"objectif": "une vente à un objectif de gain", "be": "un stop remonté au prix d'achat",
                 "suiveur": "un stop suiveur", "cloture": "un stop jugé à la clôture du jour"}
CONDITIONS = ("btc", "btc_var", "largeur", "force", "rang", "court", "stop", "volume", "propre")

_MEM = {"essai": (0.0, None, None), "btc": (0.0, None), "univers": {}}


# ------------------------------------------------------------------ fichiers
def _lire_json(chemin, defaut=None):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def _ecrire_json(chemin, objet):
    tmp = "%s.%d.tmp" % (chemin, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(objet, f, ensure_ascii=False, indent=1)
    os.replace(tmp, chemin)


def lire():
    """L'essai en cours (dict) ou None. Relu au plus toutes les 30 secondes (le bot l'appelle a chaque crypto)."""
    now = time.time()
    t, mtime, e = _MEM["essai"]
    if now - t < 30:
        return e
    try:
        m = os.stat(FICHIER).st_mtime
    except OSError:
        _MEM["essai"] = (now, None, None)
        return None
    if m != mtime:
        e = _lire_json(FICHIER, None)
        e = e if isinstance(e, dict) and e.get("actif") else None
    _MEM["essai"] = (now, m, e)
    return e


def _oublier():
    _MEM["essai"] = (0.0, None, None)
    _MEM["btc"] = (0.0, None)
    _MEM["univers"].clear()


# ------------------------------------------------------------------ ce que le bot calcule lui-meme (bougies fermees)
def _st():
    import strategies_tendance as st
    return st


def _jour_bougie(b):
    try:
        t = float(b.get("temps"))
        return int((t / 1000.0 if t > 1e11 else t) // JOUR) * JOUR
    except Exception:
        return None


def marche_btc(st=None):
    """{'btc': 'haut'|'bas'|None, 'btc_var': 'hausse'|'baisse'|None} sur la derniere bougie journaliere FERMEE du
    bitcoin : au-dessus ou sous sa moyenne de 84 jours ; en hausse ou en baisse sur 28 jours. Garde 10 minutes."""
    now = time.time()
    if now - _MEM["btc"][0] < 600 and _MEM["btc"][1] is not None:
        return _MEM["btc"][1]
    out = {"btc": None, "btc_var": None}
    try:
        st = st or _st()
        b = st._bougies("BTCUSDT", "1d", 260)
        c = st._series(b)[0]
        i = st._indice_termine(b)
        cl = [x for x in c[:i + 1] if x]
        if len(cl) >= EMA_J + 5:
            e = st._ema(cl, EMA_J)
            if e:
                out["btc"] = "haut" if cl[-1] > e else "bas"
        if i >= 28 and c[i] and c[i - 28]:
            out["btc_var"] = "hausse" if c[i] > c[i - 28] else "baisse"
    except Exception:
        pass
    _MEM["btc"] = (now, out)
    return out


def univers(st, syms, jour):
    """(largeur en %, {crypto: hausse sur 28 jours en %}) sur la bougie journaliere fermee `jour`, pour les cryptos de
    `syms` que le bot sait lire. (None, {}) si moins de UNIVERS_MIN repondent. Calcule une fois par jour."""
    mem = _MEM["univers"]
    if jour in mem and (mem[jour][0] is not None or time.time() - mem[jour][2] < 600):
        return mem[jour][0], mem[jour][1]
    hausses = {}
    for sym in syms or ():
        try:
            b = st._bougies(sym, "1d", 260)
            c = st._series(b)[0]
            i = st._indice_termine(b)
            if i >= 28 and _jour_bougie(b[i]) == jour and c[i] and c[i - 28]:
                hausses[sym] = (c[i] / c[i - 28] - 1.0) * 100.0
        except Exception:
            continue
    largeur = None
    if len(hausses) >= UNIVERS_MIN:
        largeur = 100.0 * sum(1 for x in hausses.values() if x > 0) / len(hausses)
    else:
        hausses = {}
    mem.clear()
    mem[jour] = (largeur, hausses, time.time())
    return largeur, hausses


def _dans(x, bornes):
    return x is not None and x >= bornes[0] and (bornes[1] is None or x < bornes[1])


def condition(f, sym, b1d, r_pct, sl_pct, univers_syms=(), st=None):
    """True si toutes les conditions de f sont vraies, False si l'une est fausse, None si l'une ne peut pas etre
    calculee (le bot fait alors comme aujourd'hui). Seules des bougies journalieres fermees sont lues."""
    st = st or _st()
    c, _h, _l, v = st._series(b1d)
    i = st._indice_termine(b1d)
    if i < 28 or not c[i]:
        return None
    inconnu = False
    if "btc" in f or "btc_var" in f:
        m = marche_btc(st)
        for k in ("btc", "btc_var"):
            if k in f:
                if m.get(k) is None:
                    inconnu = True
                elif m[k] != f[k]:
                    return False
    if "force" in f:
        if r_pct is None:
            inconnu = True
        elif not _dans(float(r_pct), f["force"]):
            return False
    if "stop" in f:
        if sl_pct is None:
            inconnu = True
        elif not _dans(float(sl_pct), f["stop"]):
            return False
    if "court" in f:
        if not c[i - 7]:
            inconnu = True
        elif (c[i] > c[i - 7]) != (f["court"] == "hausse"):
            return False
    if "volume" in f:
        court, long_ = sum(v[i - 6:i + 1]) / 7.0, sum(v[i - 27:i + 1]) / 28.0
        if long_ <= 0:
            inconnu = True
        elif (court > long_) != (f["volume"] == "fort"):
            return False
    if "propre" in f:
        cl = [x for x in c[:i + 1] if x]
        e = st._ema(cl, EMA_J) if len(cl) >= EMA_J + 5 else None
        if not e:
            inconnu = True
        elif (cl[-1] > e) != (f["propre"] == "haut"):
            return False
    if "largeur" in f or "rang" in f:
        largeur, hausses = univers(st, univers_syms, _jour_bougie(b1d[i]))
        if largeur is None:
            inconnu = True
        else:
            if "largeur" in f and not _dans(largeur, f["largeur"]):
                return False
            if "rang" in f:
                if r_pct is None:
                    inconnu = True
                elif 1 + sum(1 for s, x in hausses.items() if s != sym and x > float(r_pct)) > int(f["rang"]):
                    return False
    return None if inconnu else True


def _phrase(f, inverse=False):
    p = []
    if "btc" in f:
        p.append("bitcoin %s sa moyenne de %d jours" % ("au-dessus de" if f["btc"] == "haut" else "sous", EMA_J))
    if "btc_var" in f:
        p.append("bitcoin en %s sur 28 jours" % f["btc_var"])
    if "largeur" in f:
        a, b = f["largeur"]
        p.append("part des cryptos en hausse sur 28 jours " + ("d'au moins %.0f %%" % a if b is None else "entre %.0f et %.0f %%" % (a, b)))
    if "force" in f:
        a, b = f["force"]
        p.append("hausse sur 28 jours " + ("d'au moins %.0f %%" % a if b is None else "entre %.0f et %.0f %%" % (a, b)))
    if "rang" in f:
        p.append("parmi les %d plus fortes hausses des cryptos suivies" % int(f["rang"]))
    if "court" in f:
        p.append("crypto en %s sur 7 jours" % ("hausse" if f["court"] == "hausse" else "recul"))
    if "stop" in f:
        a, b = f["stop"]
        p.append("stop calculé " + ("d'au moins %.0f %%" % a if b is None else "sous %.0f %%" % b if not a else "entre %.0f et %.0f %%" % (a, b)))
    if "volume" in f:
        p.append("volume de la semaine %s de l'habitude" % ("au-dessus" if f["volume"] == "fort" else "en dessous"))
    if "propre" in f:
        p.append("crypto %s sa propre moyenne de %d jours" % ("au-dessus de" if f["propre"] == "haut" else "sous", EMA_J))
    texte = " et ".join(p)
    return ("pas d'achat quand : " + texte) if inverse else ("achat seulement si : " + texte)


# ------------------------------------------------------------------ le crochet appele par strategies_tendance.hausse_hebdo
def refus(sym, b1d, r_pct, sl_pct):
    """Raison de refuser cette entree hausse_hebdo a cause de l'essai en cours, ou None. Ne peut que refuser.
    Sans essai, sans condition, ou si la condition est incalculable : None (le bot fait comme aujourd'hui).
    Ne leve jamais."""
    try:
        e = lire()
        f = (e or {}).get("filtre")
        if not f:
            return None
        st = _st()
        r = condition(f, sym, b1d, r_pct, sl_pct, e.get("univers") or (), st)
        i = st._indice_termine(b1d)
        jour = time.strftime("%Y-%m-%d", time.gmtime(_jour_bougie(b1d[i]) or 0))
        if r is None:
            _compter(e, "inconnus", sym, jour, r_pct)
            return None
        if bool(r) == bool(e.get("inverse")):
            _compter(e, "refus", sym, jour, r_pct)
            return "essai papier n° %s : %s" % (e.get("id"), _phrase(f, bool(e.get("inverse"))))
        _compter(e, "passes", sym, jour, r_pct)
        return None
    except Exception:
        return None


def _compter(e, genre, sym, jour, r_pct):
    """Note une fois par crypto et par jour ce que l'essai a decide (refus, passes, inconnus). Ne leve jamais."""
    try:
        cle = "%s|%s" % (sym, jour)
        mem = _MEM.setdefault("compte", {})
        if mem.get(cle) == genre:
            return
        d = _lire_json(COMPTE, None)
        if not isinstance(d, dict) or d.get("lance") != e.get("lance"):
            d = {"id": e.get("id"), "lance": e.get("lance"), "refus": {}, "passes": {}, "inconnus": {}}
        for g in ("refus", "passes", "inconnus"):
            d.setdefault(g, {}).pop(cle, None)
        d[genre][cle] = None if r_pct is None else round(float(r_pct), 2)
        for g in ("refus", "passes", "inconnus"):
            if len(d[g]) > COMPTE_MAX:
                d[g] = dict(sorted(d[g].items(), key=lambda kv: kv[0].split("|")[1])[-COMPTE_MAX:])
        _ecrire_json(COMPTE, d)
        mem[cle] = genre
        if len(mem) > 4 * COMPTE_MAX:
            mem.clear()
    except Exception:
        pass


# ------------------------------------------------------------------ du regleur a l'essai
def plan(ag):
    """Ce qu'un regleur de hausse_hebdo donnerait comme essai : {'env': {cle: valeur}, 'filtre': {...}, 'inverse': bool}
    ou {'impossible': raison}."""
    if ag.get("type") != "hebdo":
        return {"impossible": "ce n'est pas un régleur de hausse_hebdo (seuls eux sont essayables ici)"}
    p = ag.get("p") or {}
    mode, v, f = p.get("mode"), dict(p.get("v") or {}), dict(p.get("filtre") or {})
    if mode == "touche":
        return {"impossible": "ce régleur compte la fréquence d'un stop : c'est un constat, il n'y a rien à essayer"}
    for k, quoi in NON_ESSAYABLE.items():
        if k in v:
            return {"impossible": "le bot à blanc ne sait pas faire %s" % quoi}
    if "k" in v and v["k"] is None:
        return {"impossible": "un essai sans aucun stop retirerait une sécurité : refusé"}
    inverse = False
    if mode == "compare":
        if "apres_stop" in f:
            return {"impossible": "« après un stop touché » n'est pas une condition que le bot sait lire"}
        inverse = int(p.get("sens") or 1) < 0          # le groupe mesure fait moins bien : on essaie de l'eviter
    if "apres_stop" in f:
        return {"impossible": "« après un stop touché » n'est pas une condition que le bot sait lire"}
    inconnues = [k for k in f if k not in CONDITIONS]
    if inconnues:
        return {"impossible": "condition inconnue du bot : %s" % ", ".join(inconnues)}
    env = {}
    for k, x in v.items():
        if k not in REGLAGES:
            return {"impossible": "réglage inconnu du bot : %s" % k}
        a, b = BORNES[k]
        if not a <= float(x) <= b:
            return {"impossible": "réglage hors des bornes permises (%s = %s)" % (k, x)}
        cle, forme = REGLAGES[k]
        env[cle] = forme(x)
    if not env and not f:
        return {"impossible": "c'est la règle exacte du bot : il n'y a rien à changer"}
    return {"env": env, "filtre": f, "inverse": inverse}


def _phrase_env(env):
    noms = {"HAUSSE_HEBDO_BARRIERE_H": lambda x: "revente après %g jours" % (float(x) / 24.0),
            "HAUSSE_HEBDO_ATR_MULT": lambda x: "stop à %s fois l'écart habituel" % x.replace(".", ","),
            "HAUSSE_HEBDO_SL_MIN": lambda x: "stop jamais plus près que %s %%" % x.replace(".", ","),
            "HAUSSE_HEBDO_SL_MAX": lambda x: "stop jamais plus loin que %s %%" % x.replace(".", ","),
            "HAUSSE_HEBDO_ATR_J": lambda x: "écart habituel mesuré sur %s jours" % x,
            "HAUSSE_HEBDO_JOURS": lambda x: "hausse regardée sur %s jours" % x}
    return " ; ".join(noms[k](str(val)) for k, val in env.items())


def decrire(pl):
    parts = []
    if pl.get("env"):
        parts.append("réglage : " + _phrase_env(pl["env"]))
    if pl.get("filtre"):
        parts.append("condition : " + _phrase(pl["filtre"], bool(pl.get("inverse"))))
    return " | ".join(parts)


# ------------------------------------------------------------------ .env (seules les lignes HAUSSE_HEBDO_* de l'essai)
def _motif(cle):
    return re.compile(r"^\s*(?:export\s+)?" + re.escape(cle) + r"\s*=")


def valeur_env(texte, cle):
    val = None
    for ligne in texte.splitlines():
        if _motif(cle).match(ligne):
            val = ligne.split("=", 1)[1].strip().strip('"').strip("'")
    return val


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
    try:
        with open(ENV, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _ecrire_env(texte):
    tmp = ENV + ".essai_papier.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texte)
    try:
        os.chmod(tmp, os.stat(ENV).st_mode & 0o777)
    except Exception:
        pass
    os.replace(tmp, ENV)


# ------------------------------------------------------------------ relance du bot (seulement pour un reglage)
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


def relancer():
    """'saute' (SANS_REDEMARRAGE=1), 'inactif' (aucun service ne tourne), 'refus' (sudo), 'relance' ou 'echec : ...'."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return "saute"
    actifs = [s for s in SERVICES if _actif(s)]
    if not actifs:
        return "inactif"
    if not _sudo("true", delai=20):
        return "refus"
    for s in actifs:
        if not _sudo("systemctl", "restart", s):
            return "echec : %s ne s'est pas relancé" % s
    time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    morts = [s for s in actifs if not _actif(s)]
    return ("echec : %s ne tourne pas après la relance" % ", ".join(morts)) if morts else "relance"


# ------------------------------------------------------------------ agents (lecture seule, a la commande seulement)
def _agents():
    """(catalogue, carnets, verdicts, 32 cryptos) lus dans le dossier des agents. Les agents n'ecrivent rien ici."""
    if RACINE not in sys.path:
        sys.path.insert(0, RACINE)
    import agents_mille_metiers as MT
    etat = os.environ.get("AGENTS_ETAT") or os.path.join(RACINE, "agents_mille_etat")
    carnets = _lire_json(os.path.join(etat, "carnets.json"), None) or {}
    verdicts = (_lire_json(os.path.join(etat, "verdicts.json"), None) or {}).get("verdicts") or {}
    return MT.catalogue(), carnets, verdicts, [s for s, _ in MT.PAIRES]


def _date(t):
    return time.strftime("%d/%m/%Y %H:%M", time.gmtime(t)) + " UTC"


# ------------------------------------------------------------------ commandes
def cmd_etat(dire=print):
    e = _lire_json(FICHIER, None)
    if isinstance(e, dict) and e.get("actif"):
        dire("ESSAI PAPIER EN COURS — agent n° %s : %s" % (e.get("id"), e.get("intitule")))
        dire("  lancé le %s (il y a %.1f jours)%s" % (_date(e["lance"]), (time.time() - e["lance"]) / JOUR,
                                                      "" if e.get("carnet") == "confirmé" else " — SANS PREUVE du carnet (%s)" % (e.get("carnet") or "aucun carnet")))
        dire("  " + decrire(e))
        dire("  bilan : python3 essai_papier.py bilan   |   arrêt : python3 essai_papier.py arreter")
        return 0
    dire("Aucun essai papier en cours. Le bot à blanc applique sa règle hausse_hebdo habituelle.")
    try:
        catalogue, carnets, verdicts, _syms = _agents()
    except Exception as x:
        dire("Les agents ne sont pas lisibles ici (%s)." % type(x).__name__)
        return 0
    prets, possibles = [], 0
    for ag in catalogue:
        if ag.get("type") != "hebdo" or "impossible" in plan(ag):
            continue
        possibles += 1
        c = carnets.get(ag["code"])
        if c and c.get("statut") == "confirmé":
            prets.append(ag)
    dire("%d régleurs de hausse_hebdo sont essayables ; %d ont un carnet « confirmé »." % (possibles, len(prets)))
    for ag in prets:
        dire("  n° %d %s  ->  python3 essai_papier.py lancer %d" % (ag["id"], ag["intitule"], ag["id"]))
    if not prets:
        dire("  Aucun carnet confirmé pour l'instant : un carnet ne compte que les cas terminés après son ouverture,")
        dire("  il lui faut 60 cas sur 10 périodes de tenue. Liste des régleurs : python3 agents_mille.py liste risque")
        dire("  Lancer quand même (c'est dit en clair dans le bilan) : python3 essai_papier.py lancer N sans-preuve")
    return 0


def cmd_lancer(args, dire=print):
    try:
        numero = int(args[0])
    except Exception:
        dire("Donner le numéro d'un régleur de hausse_hebdo : python3 essai_papier.py lancer 534")
        return 1
    sans_preuve = "sans-preuve" in args[1:]
    en_cours = _lire_json(FICHIER, None)
    if isinstance(en_cours, dict) and en_cours.get("actif"):
        dire("Un essai est déjà en cours (agent n° %s). Un seul à la fois : python3 essai_papier.py arreter" % en_cours.get("id"))
        return 1
    try:
        catalogue, carnets, verdicts, syms = _agents()
        ag = next(a for a in catalogue if a["id"] == numero)
    except StopIteration:
        dire("Il n'y a pas d'agent n° %d." % numero)
        return 1
    except Exception as x:
        dire("Les agents ne sont pas lisibles ici (%s) : rien n'est lancé." % type(x).__name__)
        return 1
    pl = plan(ag)
    dire("Agent n° %d — %s" % (ag["id"], ag["intitule"]))
    dire("Question : %s" % ag["question"])
    if "impossible" in pl:
        dire("Pas d'essai possible : %s." % pl["impossible"])
        return 1
    c = carnets.get(ag["code"]) or {}
    v = verdicts.get(ag["code"]) or {}
    statut = c.get("statut")
    dire("Verdict du dernier tour : %s ; carnet : %s" % ((v.get("verdict") or "pas encore de tour").upper(),
                                                         ("%s (%s cas nouveaux)" % (statut, c.get("n", 0))) if c else "aucun"))
    if statut != "confirmé" and not sans_preuve:
        dire("Le carnet de cet agent n'est pas « confirmé » : rien n'est lancé.")
        dire("Pour l'essayer quand même, en sachant que rien ne le prouve : python3 essai_papier.py lancer %d sans-preuve" % numero)
        return 1
    env_texte = _lire_env()
    avant = {cle: valeur_env(env_texte, cle) for cle in pl["env"]}
    if pl["env"]:
        if not os.path.isfile(ENV):
            dire("Le fichier .env est absent : rien n'est lancé.")
            return 1
        nouveau = env_texte
        for cle, val in pl["env"].items():
            nouveau = poser_env(nouveau, cle, val)
        _ecrire_env(nouveau)
    now = time.time()
    essai = {"actif": True, "id": ag["id"], "code": ag["code"], "intitule": ag["intitule"], "question": ag["question"],
             "lance": round(now), "date": _date(now), "carnet": statut, "verdict": v.get("verdict"), "sans_preuve": statut != "confirmé",
             "env": pl["env"], "env_avant": avant, "filtre": pl["filtre"], "inverse": pl["inverse"],
             "univers": syms if ("largeur" in pl["filtre"] or "rang" in pl["filtre"]) else [],
             "lance_par": "utilisateur (commande essai_papier.py lancer)"}
    _ecrire_json(FICHIER, essai)
    try:
        os.remove(COMPTE)
    except OSError:
        pass
    _oublier()
    dire("")
    dire("ESSAI LANCÉ dans le bot à blanc : " + decrire(essai))
    if pl["env"]:
        r = relancer()
        dire({"relance": "Le bot a été relancé : le réglage vaut pour les prochaines positions (les positions ouvertes gardent le leur).",
              "saute": "Bot non relancé (SANS_REDEMARRAGE=1) : le réglage vaudra à sa prochaine relance.",
              "inactif": "Aucun service du bot ne tourne ici : le réglage vaudra à son prochain démarrage.",
              "refus": "Le bot n'a pas pu être relancé (sudo demande un mot de passe) : sudo systemctl restart paper_trading.service"}
             .get(r, "Relance : " + r))
    else:
        dire("Aucune relance : la condition est lue par le bot dans la minute.")
    dire("Elle ne peut que refuser un achat hausse_hebdo ; aucun filtre, aucun stop, aucune taille ne change." if pl["filtre"] and not pl["env"]
         else "Aucun filtre ni aucune sécurité n'est retiré.")
    dire("Bilan : python3 essai_papier.py bilan   |   arrêt et retour aux réglages d'avant : python3 essai_papier.py arreter")
    dire("Rappel : un essai à blanc décrit ce qui arrive, il ne promet aucun gain.")
    return 0


def cmd_arreter(dire=print):
    e = _lire_json(FICHIER, None)
    if not isinstance(e, dict) or not e.get("actif"):
        dire("Aucun essai papier en cours : rien à arrêter.")
        return 0
    if e.get("env"):
        texte = _lire_env()
        for cle in e["env"]:
            texte = poser_env(texte, cle, (e.get("env_avant") or {}).get(cle))
        _ecrire_env(texte)
    fin = time.time()
    e.update({"actif": False, "arrete": round(fin), "date_arret": _date(fin), "compte": _resume_compte(e)})
    try:
        with open(ANCIENS, "a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
    except Exception:
        pass
    _ecrire_json(FICHIER, e)
    _oublier()
    dire("Essai de l'agent n° %s arrêté après %.1f jours." % (e.get("id"), (fin - e["lance"]) / JOUR))
    if e.get("env"):
        r = relancer()
        dire("Les lignes de .env sont revenues à leur valeur d'avant. "
             + {"relance": "Le bot a été relancé.", "saute": "Bot non relancé (SANS_REDEMARRAGE=1).",
                "inactif": "Aucun service du bot ne tourne ici.",
                "refus": "Le bot n'a pas pu être relancé : sudo systemctl restart paper_trading.service"}.get(r, "Relance : " + r))
    else:
        dire("La condition est retirée : le bot reprend sa règle habituelle dans la minute.")
    dire("Le dernier bilan reste lisible : python3 essai_papier.py bilan")
    return 0


def _resume_compte(e):
    d = _lire_json(COMPTE, None)
    if not isinstance(d, dict) or d.get("lance") != e.get("lance"):
        return {"refus": 0, "passes": 0, "inconnus": 0}
    return {g: len(d.get(g) or {}) for g in ("refus", "passes", "inconnus")}


def _trades(pf):
    """[(date d'ouverture, crypto, gain total en EUR ou None si encore ouverte)] des essais hausse_hebdo du bot."""
    def hebdo(x):
        return isinstance(x, dict) and str(x.get("strategie") or "").strip().lower() == "hausse_hebdo"

    def nombre(x):
        try:
            return float(x or 0)
        except Exception:
            return 0.0
    out = {}
    for x in pf.get("positions") or []:
        if hebdo(x):
            out[(str(x.get("date_ouverture")), x.get("symbole"))] = None
    partiels = {}
    for x in pf.get("trades_fermes") or []:
        if hebdo(x):
            cle = (str(x.get("date_ouverture")), x.get("symbole"))
            partiels[cle] = partiels.get(cle, 0.0) + nombre(x.get("gain_eur"))
    for x in pf.get("historique") or []:
        if hebdo(x):
            cle = (str(x.get("date_ouverture")), x.get("symbole"))
            out[cle] = partiels.get(cle, nombre(x.get("gain_eur")))
    return sorted((d, s, g) for (d, s), g in out.items())


def _ligne_trades(nom, lot):
    fermes = [g for _d, _s, g in lot if g is not None]
    texte = "  %-22s %3d ouverture(s)" % (nom, len(lot))
    if fermes:
        texte += " ; %d fermée(s) : %d gagnante(s), total %s EUR" % (len(fermes), sum(1 for g in fermes if g > 0),
                                                                    ("%+.2f" % sum(fermes)).replace(".", ","))
    if len(lot) - len(fermes):
        texte += " ; %d encore ouverte(s)" % (len(lot) - len(fermes))
    return texte


def cmd_bilan(dire=print):
    e = _lire_json(FICHIER, None)
    if not isinstance(e, dict):
        dire("Aucun essai papier n'a encore été lancé.")
        return 0
    fin = e.get("arrete") or time.time()
    dire("BILAN DE L'ESSAI PAPIER — agent n° %s : %s" % (e.get("id"), e.get("intitule")))
    dire("  %s" % decrire(e))
    dire("  du %s %s (%.1f jours)%s" % (_date(e["lance"]), ("au " + _date(fin)) if e.get("arrete") else "à maintenant",
                                       (fin - e["lance"]) / JOUR, " — lancé SANS PREUVE du carnet" if e.get("sans_preuve") else ""))
    pf = _lire_json(PORTEFEUILLE, None) or {}
    debut = time.strftime("%Y-%m-%d %H:%M", time.localtime(e["lance"]))
    terme = time.strftime("%Y-%m-%d %H:%M", time.localtime(fin))
    tous = _trades(pf)
    dire("")
    dire("Ce que le bot à blanc a fait avec hausse_hebdo")
    dire(_ligne_trades("avant l'essai", [t for t in tous if t[0] < debut]))
    dire(_ligne_trades("pendant l'essai", [t for t in tous if debut <= t[0] <= terme]))
    if e.get("filtre"):
        d = _lire_json(COMPTE, None)
        d = d if isinstance(d, dict) and d.get("lance") == e.get("lance") else {"refus": {}, "passes": {}, "inconnus": {}}
        dire("")
        dire("Ce que la condition a décidé (une fois par crypto et par jour)")
        dire("  %d refus ; %d laissée(s) passer ; %d fois la condition n'a pas pu être calculée (le bot a fait comme d'habitude)."
             % (len(d.get("refus") or {}), len(d.get("passes") or {}), len(d.get("inconnus") or {})))
        derniers = sorted((d.get("refus") or {}).items(), key=lambda kv: kv[0].split("|")[1])[-8:]
        if derniers:
            dire("  Derniers refus : " + ", ".join("%s le %s" % (k.split("|")[0].replace("USDT", ""), k.split("|")[1][5:]) for k, _ in derniers))
        for ligne in _refus_juges(d.get("refus") or {}):
            dire(ligne)
    dire("")
    dire("À lire avec prudence : quelques trades sur quelques jours ne prouvent rien, dans un sens comme dans l'autre.")
    dire("Un essai à blanc ne promet aucun gain.")
    return 0


def _refus_juges(refus):
    """Ce que les achats refuses auraient donne avec la regle exacte du bot, pour ceux dont les 7 jours sont ecoules
    et dont la crypto est suivie par les agents. Lecture seule des bougies des agents ; [] si rien n'est mesurable."""
    if not refus:
        return []
    try:
        if RACINE not in sys.path:
            sys.path.insert(0, RACINE)
        import agents_mille as A
        import agents_mille_metiers as MT
        M = A.charger_marche()
        ref, nets = MT._hebdo_reglage(None), []
        for cle in refus:
            sym, jour = cle.split("|")
            S = M.serie(sym, 1440)
            t = calendar.timegm(time.strptime(jour, "%Y-%m-%d"))
            i = M.index(sym, 1440).get(t) if S else None
            r = MT._hebdo_jouer(S, i, ref) if i is not None else None
            if r is not None:
                nets.append(r[0] - MT.K.FRAIS_PAPIER)
        if not nets:
            return ["  Aucun refus n'est encore mesurable (il faut 7 jours de bougies après le refus)."]
        return ["  Ce que %d achat(s) refusé(s) auraient donné (règle habituelle, 7 jours, frais du bot à blanc déduits) : "
                "%s %% en moyenne, %d gagnant(s)." % (len(nets), ("%+.2f" % (sum(nets) / len(nets))).replace(".", ","),
                                                      sum(1 for x in nets if x > 0))]
    except Exception:
        return []


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cmd = argv[1] if len(argv) > 1 else "etat"
    if cmd == "etat":
        return cmd_etat()
    if cmd == "lancer":
        return cmd_lancer(argv[2:])
    if cmd == "arreter":
        return cmd_arreter()
    if cmd == "bilan":
        return cmd_bilan()
    print("Commandes : (rien) | lancer N [sans-preuve] | bilan | arreter")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
