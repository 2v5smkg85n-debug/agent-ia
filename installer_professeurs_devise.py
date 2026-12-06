#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""installer_professeurs_devise.py — corrige le jugement des professeurs externes (professeurs_externes.py) : meme devise
pour le prix de depart (6/12/2026). Meme defaut, meme remede que pour le juge des refus (installer_juge_devise.py).

Le defaut : 1 a 24 h apres chaque vote d'un professeur (NASOS, E0V1E, NFI), le bot regarde si le vote aurait touche
l'objectif ou le stop. Il partait du prix qu'il avait note (en euros) et le comparait a des bougies le plus souvent en
dollars. L'ecart de change (environ 8 %) depassait l'objectif : presque tous les votes sortaient « objectif », et un
professeur pouvait etre declare FIABLE a tort (bonus de preselection +0,5).

Ce que fait ce script, et rien d'autre :
  1. controle que professeurs_externes.py contient UNE fois chacun des trois anciens blocs (jugement et fiabilite,
     dossier de l'analyste, rapport) ; sinon il s'arrete, affiche l'empreinte du fichier trouve et ne change rien ;
  2. verifie que la version corrigee se compile et juge juste un cas d'essai, dans un dossier a part (vote note en
     euros, bougies en dollars et en millisecondes) ;
  3. arrete paper_trading.service, garde l'ancien code ET professeurs_externes.json dans sauvegardes/professeurs_devise/,
     pose le code corrige, redemarre le service et verifie qu'il tourne ;
  4. si le service ne repart pas : remet l'ancien code et l'ancien fichier, redemarre, et le dit ;
  5. dit quels autres programmes du dossier, en marche, ont encore l'ancien code en memoire, avec la commande d'une
     ligne pour les redemarrer. Il ne les redemarre pas lui-meme.
Aucun seuil n'est change (20 votes tranches, 45 % d'objectifs, barriere 24 h, bonus +0,5). Aucun autre fichier du bot
n'est touche. professeurs_externes.json n'est pas reecrit par ce script : c'est le code corrige qui, a son premier
passage, rejuge les votes recents et marque les plus vieux comme anciens.

A savoir : les compteurs justes sont tenus a part (cle « stats_juge2 »). Un professeur declare « fiable » sur l'ancien
jugement repasse « en observation » et perd son bonus jusqu'a 20 votes juges justes avec 45 % d'objectifs.

Lancer (depuis ~/agent-ia) : python3 installer_professeurs_devise.py
Revenir en arriere        : python3 installer_professeurs_devise.py annuler
Sans redemarrage          : SANS_REDEMARRAGE=1 python3 installer_professeurs_devise.py
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

RACINE = os.path.realpath(os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__)))
MODULE = "professeurs_externes"
FICHIER = os.path.join(RACINE, MODULE + ".py")
DONNEES = os.path.join(RACINE, MODULE + ".json")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "professeurs_devise")
SAUVEGARDE = os.path.join(DOSSIER_SAUVEGARDE, MODULE + ".py")
SAUVEGARDE_DONNEES = os.path.join(DOSSIER_SAUVEGARDE, MODULE + ".json")
FICHE = os.path.join(DOSSIER_SAUVEGARDE, "fiche.json")
SERVICE = "paper_trading.service"
PROC = os.environ.get("PROC_RACINE") or "/proc"
CHAT = "chat_naturel.py"                 # le programme qui note et juge les votes (contexte_pour_cerveau)

# Les trois blocs : (ancien, nouveau). 1 = jugement et fiabilite, 2 = dossier de l'analyste, 3 = rapport.
A1 = '''def evaluer_votes():
    """Juge les votes en attente sur les bougies 1h : stop touche -> sl, objectif touche -> tp (les deux dans la meme
    bougie -> sl, prudence), 24 h sans rien -> neutre avec le rendement."""
    d = _charger()
    now = time.time()
    attente = [v for v in d["votes"] if v.get("resultat") is None and now - v["ts"] >= 3600]
    if not attente:
        return 0
    try:
        import indicateurs as ind
    except Exception:
        return 0
    n_eval = 0
    cache = {}
    for v in attente:
        sym = v["sym"]
        if sym not in cache:
            try:
                cache[sym] = ind.historique_ohlcv(sym, "1h", 60) or []
            except Exception:
                cache[sym] = []
        b1 = [b for b in cache[sym] if b.get("temps", 0) > v["ts"]]
        if not b1:
            continue
        p0 = v["prix"]
        stop, obj = p0 * (1 - v["sl_pct"] / 100), p0 * (1 + v["tp_pct"] / 100)
        res, rend = None, None
        for b in b1:
            if b["bas"] <= stop:
                res, rend = "sl", -v["sl_pct"]; break
            if b["haut"] >= obj:
                res, rend = "tp", v["tp_pct"]; break
        if res is None and now - v["ts"] >= BARRIERE_H * 3600:
            res, rend = "neutre", round((b1[-1]["cloture"] / p0 - 1) * 100, 2)
        if res is None:
            continue
        v["resultat"], v["rendement"], v["evalue_le"] = res, rend, datetime.now().strftime("%Y-%m-%d %H:%M")
        st = d["stats"][v["prof"]]
        st["n"] += 1; st[res] += 1; st["rendement_cumule"] = round(st["rendement_cumule"] + rend, 2)
        n_eval += 1
    _sauver(d)
    return n_eval


def fiabilite(prof, d=None):
    """-> (n_tranche, pct_objectifs, fiable) sur les votes tranches (tp/sl)."""
    d = d or _charger()
    st = d["stats"].get(prof, {})
    n = st.get("tp", 0) + st.get("sl", 0)
    pct = st["tp"] / n * 100 if n else None
    return n, pct, bool(n >= N_FIABLE and pct is not None and pct >= WR_FIABLE)
'''
N1 = '''# Juge corrige (6/12/2026). L'ancien jugement partait du prix note par le bot (en euros) et le comparait a des bougies le
# plus souvent en dollars : l'ecart de change (environ 8 %) depassait l'objectif et presque tous les votes sortaient « tp ».
# Desormais le prix de depart est pris dans les bougies elles-memes. Un vote ne compte que s'il porte "juge": 2 ; les
# compteurs justes sont sous la cle "stats_juge2". Les anciens compteurs ("stats") sont gardes mais ne servent plus a rien :
# un processus reste sur l'ancien code peut encore y ecrire sans fausser la nouvelle mesure.
JUGE = 2
CLE_STATS = "stats_juge2"
EXPIRE_H = 72                            # vote jamais juge dont la bougie de depart est introuvable : classe « expire »


def _secondes(t):
    """Temps d'une bougie en secondes (certaines sources comptent en millisecondes)."""
    try:
        t = float(t or 0)
    except Exception:
        return 0.0
    return t / 1000.0 if t > 1e11 else t


def _stats2(d):
    """Compteurs du juge corrige : les seuls qui servent a la fiabilite, au bonus, au dossier de l'analyste et au rapport."""
    s = d.get(CLE_STATS)
    if not isinstance(s, dict):
        s = d[CLE_STATS] = {}
    for p in PROFESSEURS:
        s.setdefault(p, {"n": 0, "tp": 0, "sl": 0, "neutre": 0, "rendement_cumule": 0.0})
    return s


def _juger_vote(v, bs, now):
    """Juge un vote sur des bougies 1h deja triees [(temps en secondes, bougie)], sans se servir du prix note par le bot.
    Rend (resultat, rendement, ref) ; resultat : tp, sl, neutre, expire, ou None s'il faut attendre.
    'introuvable' : la bougie du vote n'est pas (ou plus) dans la serie."""
    ts = float(v["ts"])
    depart = next(((t, b) for t, b in bs if t <= ts < t + 3600), None)
    if depart is None:
        if (bs and ts < bs[0][0]) or now - ts > EXPIRE_H * 3600:
            return "introuvable", None, None            # trop vieux : la bougie du vote ne reviendra plus
        return None, None, None                         # trou ou serie vide : nouvel essai au prochain passage
    t_ref, ref = depart[0], float(depart[1]["cloture"])
    if ref <= 0:
        return None, None, None
    fin = t_ref + BARRIERE_H * 3600
    apres = [b for t, b in bs if t_ref < t <= fin]
    stop, obj = ref * (1 - v["sl_pct"] / 100), ref * (1 + v["tp_pct"] / 100)
    for b in apres:
        if float(b["bas"]) <= stop:                     # stop et objectif dans la meme bougie -> sl (prudence)
            return "sl", -v["sl_pct"], ref
        if float(b["haut"]) >= obj:
            return "tp", v["tp_pct"], ref
    if bs[-1][0] >= fin:                                # la fenetre de BARRIERE_H heures est complete
        fin_cours = float(apres[-1]["cloture"]) if apres else ref
        return "neutre", round((fin_cours / ref - 1) * 100, 2), ref
    return None, None, None


def evaluer_votes():
    """Juge les votes en attente sur les bougies 1h. Depart = cloture de la bougie qui contient l'instant du vote (meme
    devise que la suite) ; puis, sur les bougies suivantes : stop touche -> sl, objectif touche -> tp (les deux dans la
    meme bougie -> sl, prudence), 24 h sans rien -> neutre avec le rendement. Un vote juge par l'ancien juge est rejuge
    si sa bougie est encore la, sinon il garde son ancien resultat, marque « ancien », et ne compte pas."""
    d = _charger()
    now = time.time()

    def a_voir(v):
        if v.get("resultat") is None:
            return now - v["ts"] >= 3600
        return v.get("juge") != JUGE and not v.get("ancien")        # juge par l'ancien juge, pas encore classe
    attente = [v for v in d["votes"] if a_voir(v)]
    if not attente:
        return 0
    try:
        import indicateurs as ind
    except Exception:
        return 0
    st2 = _stats2(d)
    n_eval, change = 0, False
    cache = {}
    for v in attente:
        sym = v["sym"]
        if sym not in cache:
            try:
                brutes = ind.historique_ohlcv(sym, "1h", 60) or []
            except Exception:
                brutes = []
            cache[sym] = sorted(((_secondes(b.get("temps")), b) for b in brutes), key=lambda x: x[0])
        try:
            res, rend, ref = _juger_vote(v, cache[sym], now)
        except Exception:
            continue
        vieux = v.get("resultat") is not None                       # resultat ecrit par l'ancien juge
        if res == "introuvable":
            if vieux:
                v["ancien"] = True                                  # garde son ancien resultat, ne compte pas
            else:
                v["resultat"], v["rendement"], v["evalue_le"] = "expire", None, datetime.now().strftime("%Y-%m-%d %H:%M")
                v["juge"], v["ref"] = JUGE, None
            change = True
            continue
        if vieux and (res is not None or any(t <= float(v["ts"]) < t + 3600 for t, _ in cache[sym])):
            v["ancien_resultat"] = v.get("resultat")                # rouvert : sa bougie est encore dans la serie
            v["resultat"], v["rendement"] = None, None
            v.pop("evalue_le", None)
            change = True
        if res is None:
            continue
        v["resultat"], v["rendement"], v["evalue_le"] = res, rend, datetime.now().strftime("%Y-%m-%d %H:%M")
        v["juge"], v["ref"] = JUGE, ref
        st = st2.setdefault(v["prof"], {"n": 0, "tp": 0, "sl": 0, "neutre": 0, "rendement_cumule": 0.0})
        st["n"] += 1; st[res] += 1; st["rendement_cumule"] = round(st["rendement_cumule"] + rend, 2)
        n_eval += 1
        change = True
    if change:
        _sauver(d)
    return n_eval


def fiabilite(prof, d=None):
    """-> (n_tranche, pct_objectifs, fiable) sur les votes tranches (tp/sl) par le juge corrige seulement."""
    d = d or _charger()
    st = _stats2(d).get(prof, {})
    n = st.get("tp", 0) + st.get("sl", 0)
    pct = st["tp"] / n * 100 if n else None
    return n, pct, bool(n >= N_FIABLE and pct is not None and pct >= WR_FIABLE)
'''
A2 = '''    fiab = []
    for p in PROFESSEURS:
        st = d["stats"][p]
        n, pct, ok = fiabilite(p, d)
'''
N2 = '''    fiab = []
    for p in PROFESSEURS:
        st = _stats2(d)[p]
        n, pct, ok = fiabilite(p, d)
'''
A3 = '''    for p in PROFESSEURS:
        st = d["stats"][p]
        n, pct, ok = fiabilite(p, d)
        attente = sum(1 for v in d["votes"] if v["prof"] == p and v.get("resultat") is None)
        L.append(f"  {p:6s} {st['n']:3d} evalues | {st['tp']} objectifs / {st['sl']} stops / {st['neutre']} neutres"
                 + (f" | {pct:.0f}% sur les tranches" if pct is not None else "")
                 + f" | rendement cumule {st['rendement_cumule']:+.1f}% | {attente} en attente | {'FIABLE' if ok else 'en observation'}")
    recents = d["votes"][-12:]
    if recents:
        L.append("Derniers votes :")
        for v in reversed(recents):
            r = v.get("resultat")
            if r:
                issue = "-> " + r + ("" if v.get("rendement") is None else " %+.1f%%" % v["rendement"])
            else:
                issue = "(en attente)"
'''
N3 = '''    L.append("Jugement corrige le 6/12/2026 : depart pris dans les bougies (meme devise). Seuls les votes juges ainsi comptent.")
    for p in PROFESSEURS:
        st = _stats2(d)[p]
        n, pct, ok = fiabilite(p, d)
        attente = sum(1 for v in d["votes"] if v["prof"] == p and v.get("resultat") is None)
        L.append(f"  {p:6s} {st['n']:3d} evalues | {st['tp']} objectifs / {st['sl']} stops / {st['neutre']} neutres"
                 + (f" | {pct:.0f}% sur les tranches" if pct is not None else "")
                 + f" | rendement cumule {st['rendement_cumule']:+.1f}% | {attente} en attente | {'FIABLE' if ok else 'en observation'}")
    for p in PROFESSEURS:
        vieux = d["stats"].get(p) or {}
        if vieux.get("n"):
            L.append(f"  {p:6s} ancien jugement, fausse par la devise, ignore : {vieux.get('n', 0)} evalues | {vieux.get('tp', 0)} objectifs / "
                     f"{vieux.get('sl', 0)} stops / {vieux.get('neutre', 0)} neutres")
    recents = d["votes"][-12:]
    if recents:
        L.append("Derniers votes :")
        for v in reversed(recents):
            r = v.get("resultat")
            if r:
                issue = "-> " + r + ("" if v.get("rendement") is None else " %+.1f%%" % v["rendement"])
                if v.get("juge") != JUGE:
                    issue += " (ancien jugement, ignore)"
            else:
                issue = "(en attente)"
'''
BLOCS = [(A1, N1), (A2, N2), (A3, N3)]


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def corriger(texte):
    """(nouveau_texte, etat). etat : 'pose', 'deja', ou un message d'arret (le texte rendu est alors inchange)."""
    anciens = [texte.count(a) for a, _ in BLOCS]
    nouveaux = [texte.count(n) for _, n in BLOCS]
    if nouveaux == [1, 1, 1] and anciens == [0, 0, 0]:
        return texte, "deja"
    if anciens != [1, 1, 1] or nouveaux != [0, 0, 0]:
        return texte, f"les anciens blocs sont presents {anciens} fois et les nouveaux {nouveaux} fois (attendu : une fois chacun, pas de melange)"
    for a, fonction in ((A1, "evaluer_votes"), (A2, "contexte_pour_cerveau"), (A3, "rapport")):
        debut = texte.rfind("\ndef ", 0, texte.index(a) + 5)
        if not texte[debut:].startswith("\ndef " + fonction + "("):
            return texte, f"un ancien bloc n'est pas dans la fonction {fonction}"
    nouveau = texte
    for a, n in BLOCS:
        nouveau = nouveau.replace(a, n)
    return nouveau, "pose"


def _compile(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            compile(f.read(), chemin, "exec")   # controle de syntaxe seul, aucun fichier ecrit
        return True
    except Exception as e:
        print(f"  compilation refusee : {str(e)[:200]}")
        return False


_FAUSSES_BOUGIES = """import time
def historique_ohlcv(sym, itv, n):
    h = int(time.time()) // 3600 * 3600
    return [{'temps': (h - i * 3600) * 1000, 'ouverture': 1.63, 'haut': 1.64 if i >= 5 else 1.56,
             'bas': 1.62 if i >= 5 else 1.54, 'cloture': 1.63 if i >= 5 else 1.55, 'volume': 1.0} for i in range(59, -1, -1)]
"""


def _essai_du_juge(chemin):
    """Dans un dossier a part : deux votes notes 1,50 (euros) avec des bougies a 1,63 (dollars, temps en millisecondes)
    qui baissent de 5 %. L'ancien juge disait « tp » (l'un des deux votes porte deja ce faux resultat, avec de faux
    compteurs « fiable ») ; le nouveau doit dire « sl » deux fois, « juge: 2 », sans professeur fiable. None ou le message."""
    d = tempfile.mkdtemp(prefix="professeurs_devise_")
    try:
        shutil.copyfile(chemin, os.path.join(d, MODULE + ".py"))
        with open(os.path.join(d, "indicateurs.py"), "w", encoding="utf-8") as f:
            f.write(_FAUSSES_BOUGIES)
        t = time.time()
        vote = {"date": "essai", "sym": "ICPUSDT", "prof": "NASOS", "tag": "essai", "detail": "essai", "prix": 1.50,
                "sl_pct": 1.5, "tp_pct": 3.0, "resultat": None, "rendement": None, "heure_utc": 0}
        faux = {"n": 40, "tp": 39, "sl": 1, "neutre": 0, "rendement_cumule": 115.5}
        with open(os.path.join(d, MODULE + ".json"), "w", encoding="utf-8") as f:
            json.dump({"votes": [dict(vote, ts=t - 5 * 3600), dict(vote, ts=t - 5 * 3600 + 60, resultat="tp", rendement=3.0)],
                       "stats": {"NASOS": faux}}, f)
        code = ("import json, professeurs_externes as p; n = p.evaluer_votes(); d = p._charger(); "
                "print(json.dumps({'n': n, 'votes': d['votes'], 'fiab': p.fiabilite('NASOS'), 'stats': d['stats']['NASOS']}))")
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=d, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                           capture_output=True, text=True, timeout=120)
        lignes = [x for x in (r.stdout or "").strip().splitlines() if x.startswith("{")]
        if r.returncode != 0 or not lignes:
            return "le nouveau jugement ne repond pas sur le cas d'essai (" + ((r.stderr or r.stdout or "").strip()[-160:] or "aucune reponse") + ")"
        e = json.loads(lignes[-1])
        juste = (e.get("n") == 2 and e.get("fiab") == [2, 0.0, False] and e.get("stats") == faux
                 and all(v.get("resultat") == "sl" and v.get("juge") == 2 and abs(float(v.get("ref") or 0) - 1.63) < 0.001
                         for v in e.get("votes") or [{}]))
        return None if juste else f"le nouveau jugement se trompe sur le cas d'essai ({lignes[-1][:200]})"
    except Exception as e:
        return f"l'essai du nouveau jugement a echoue ({str(e)[:160]})"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _actif():
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", SERVICE], timeout=20).returncode == 0
    except Exception:
        return False


def _sudo(*cmd, delai=120):
    """True si la commande, lancee par sudo sans mot de passe (ou directement si on est deja root), a reussi."""
    try:
        prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
        return subprocess.run(prefixe + list(cmd), timeout=delai, capture_output=True).returncode == 0
    except Exception:
        return False


def _attendre_actif():
    time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    return _actif()


def _arreter_le_bot():
    """'arrete' (il tournait, il est arrete), 'inactif' (il ne tournait pas), 'saute' (SANS_REDEMARRAGE=1) ou 'refus' (sudo)."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return "saute"
    if not _actif():
        return "inactif"
    if not _sudo("true", delai=20) or not _sudo("systemctl", "stop", SERVICE):
        return "refus"
    return "arrete"


def _lire_fiche():
    try:
        with open(FICHE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _ecrire_fiche(fiche):
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    with open(FICHE, "w", encoding="utf-8") as f:
        json.dump(fiche, f)


def _date():
    return time.strftime(".%Y%m%d_%H%M%S")


def _libre(chemin):
    """Un nom de fichier qui n'existe pas encore (rien n'est jamais ecrase dans le dossier de sauvegarde)."""
    k, nom = 1, chemin
    while os.path.exists(nom):
        k += 1
        nom = f"{chemin}#{k}"
    return nom


def _sauvegarder():
    """Garde le code et le fichier des votes tels qu'ils sont. Rend True si un fichier des votes existait."""
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    for chemin in (SAUVEGARDE, SAUVEGARDE_DONNEES):
        if os.path.isfile(chemin):
            shutil.move(chemin, _libre(chemin + _date()))
    shutil.copy2(FICHIER, SAUVEGARDE)
    if os.path.isfile(DONNEES):
        shutil.copy2(DONNEES, SAUVEGARDE_DONNEES)
        return True
    return False


def _meme_contenu(a, b):
    try:
        with open(a, "rb") as fa, open(b, "rb") as fb:
            return fa.read() == fb.read()
    except Exception:
        return False


def _remettre_donnees(fiche, suffixe):
    """Remet professeurs_externes.json comme a l'installation ; ce qui a ete ecrit depuis est range, jamais efface.
    Rend le chemin du fichier range, ou None si rien n'avait change."""
    if not fiche.get("donnees_gardees"):
        return None
    avait = fiche.get("donnees_existaient")
    if avait and _meme_contenu(DONNEES, SAUVEGARDE_DONNEES):
        return None
    range_ = None
    if os.path.isfile(DONNEES):
        range_ = _libre(os.path.join(DOSSIER_SAUVEGARDE, f"{MODULE}_{suffixe}.json" + _date()))
        shutil.move(DONNEES, range_)
    if avait and os.path.isfile(SAUVEGARDE_DONNEES):
        shutil.copy2(SAUVEGARDE_DONNEES, DONNEES)
    return range_


# ------------------------------------------------------------------ qui a encore l'ancien code en memoire ?
def _modules_qui_chargent():
    """Noms des fichiers .py du dossier qui chargent professeurs_externes, directement ou par un autre fichier du dossier."""
    liens = {}
    try:
        noms = [n for n in os.listdir(RACINE) if n.endswith(".py")]
    except Exception:
        noms = []
    for nom in noms:
        try:
            with open(os.path.join(RACINE, nom), encoding="utf-8", errors="replace") as f:
                texte = f.read()
        except Exception:
            continue
        deps = set(re.findall(r"^[ \t]*from[ \t]+([A-Za-z_]\w*)[ \t]+import", texte, re.M))
        for ligne in re.findall(r"^[ \t]*import[ \t]+([^\n#]+)", texte, re.M):
            deps.update(m.strip().split(" ")[0].split(".")[0] for m in ligne.split(","))
        liens[nom[:-3]] = deps
    touche = {MODULE}
    while True:
        plus = {m for m, deps in liens.items() if m not in touche and deps & touche}
        if not plus:
            break
        touche |= plus
    return {m + ".py" for m in touche if m != MODULE}


def _demarrage(pid, allumage, tic):
    with open(os.path.join(PROC, pid, "stat"), encoding="utf-8", errors="replace") as f:
        champs = f.read().rsplit(")", 1)[1].split()
    return allumage + int(champs[19]) / tic


def _programmes(reference):
    """Programmes Python en marche lances depuis ce dossier et qui chargent professeurs_externes :
    [{pid, script, unite, session, ancien}] ; ancien = demarre avant `reference`, donc avec le code d'avant en memoire."""
    chargent = _modules_qui_chargent()
    try:
        with open(os.path.join(PROC, "stat"), encoding="utf-8") as f:
            allumage = next(float(x.split()[1]) for x in f if x.startswith("btime"))
        tic = os.sysconf("SC_CLK_TCK")
        pids = [p for p in os.listdir(PROC) if p.isdigit() and int(p) != os.getpid()]
    except Exception:
        return []
    trouves = []
    for pid in sorted(pids, key=int):
        try:
            with open(os.path.join(PROC, pid, "cmdline"), "rb") as f:
                args = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            script = next((a for a in args[1:4] if a.endswith(".py")), None)
            if not script or "python" not in os.path.basename(args[0]):
                continue
            if not os.path.isabs(script):
                script = os.path.join(os.readlink(os.path.join(PROC, pid, "cwd")), script)
            script = os.path.realpath(script)
            if os.path.dirname(script) != RACINE or os.path.basename(script) not in chargent:
                continue
            unite, session = None, False
            try:
                with open(os.path.join(PROC, pid, "cgroup"), encoding="utf-8") as f:
                    for ligne in f:
                        chemin = ligne.strip().split(":", 2)[-1]
                        dernier = chemin.rstrip("/").split("/")[-1]
                        if dernier.endswith(".service") and not dernier.startswith("user@"):
                            unite, session = dernier, "/user@" in chemin
            except Exception:
                pass
            trouves.append({"pid": int(pid), "script": os.path.basename(script), "unite": unite, "session": session,
                            "ancien": _demarrage(pid, allumage, tic) < reference})
        except Exception:
            continue
    return trouves


def _dire_les_autres(reference, quoi="l'ancien code"):
    """Dit en clair quels programmes du dossier ont encore `quoi` en memoire, et la commande pour les redemarrer."""
    tous = _programmes(reference)
    vieux = [p for p in tous if p["ancien"]]
    if not vieux:
        print(f"Aucun autre programme en marche de ce dossier n'a ete trouve avec {quoi} en memoire.")
    else:
        print(f"Programmes de ce dossier en marche qui chargent professeurs_externes et ont encore {quoi} en memoire :")
        for p in vieux:
            print(f"  - {p['script']} (numero {p['pid']}) : " + (f"service {p['unite']}" if p["unite"] else "aucun service reconnu, a relancer a la main"))
        systeme = sorted({p["unite"] for p in vieux if p["unite"] and not p["session"]})
        session = sorted({p["unite"] for p in vieux if p["unite"] and p["session"]})
        if systeme:
            print("  Pour les redemarrer : sudo -n systemctl restart " + " ".join(systeme) + " ; echo fin")
        if session:
            print("  Pour les redemarrer : systemctl --user restart " + " ".join(session) + " ; echo fin")
    return tous, vieux


def _fiables_avant():
    """Professeurs que l'ancien jugement declarait fiables (au moins 20 votes tranches et 45 % d'objectifs), en clair."""
    try:
        with open(DONNEES, encoding="utf-8") as f:
            stats = json.load(f).get("stats") or {}
    except Exception:
        return []
    sortie = []
    for prof, st in stats.items():
        try:
            tp, n = int(st.get("tp", 0)), int(st.get("tp", 0)) + int(st.get("sl", 0))
        except Exception:
            continue
        if n >= 20 and tp / n * 100 >= 45.0:
            sortie.append(f"{prof} ({tp} objectifs sur {n} votes tranches)")
    return sortie


def annuler():
    fiche = _lire_fiche()
    if not os.path.isfile(SAUVEGARDE):
        print(f"Rien a annuler : aucune sauvegarde dans {DOSSIER_SAUVEGARDE}.")
        return 0
    bot = _arreter_le_bot()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    shutil.copy2(SAUVEGARDE, FICHIER)
    os.utime(FICHIER, None)
    range_ = _remettre_donnees(fiche, "juge2")
    if range_:
        print("professeurs_externes.py et professeurs_externes.json remis comme avant (ce qui a ete ecrit depuis est range dans "
              + os.path.relpath(range_, RACINE) + ").")
    else:
        print("professeurs_externes.py remis comme avant" + (" (professeurs_externes.json n'avait pas change)." if fiche.get("donnees_gardees") else "."))
    fiche["donnees_gardees"] = False
    _ecrire_fiche(fiche)
    reference = time.time()
    code = 0
    if bot == "arrete":
        _sudo("systemctl", "start", SERVICE)
        if not _attendre_actif():
            print(f"ATTENTION : {SERVICE} n'a pas redemarre. A lancer : sudo systemctl restart {SERVICE}")
            code = 1
        else:
            print(f"{SERVICE} redemarre et en marche.")
    _, vieux = _dire_les_autres(reference, "le code corrige")
    if vieux:
        print("Tant qu'ils ne sont pas redemarres, ils continuent d'ecrire le fichier a la maniere du code corrige.")
    print("PROFESSEURS_DEVISE_ANNULE : l'ancien jugement des professeurs est de retour (avec son defaut de devise).")
    return code


def installer():
    if not os.path.isfile(FICHIER):
        print(f"ARRET : {FICHIER} introuvable. Rien n'a ete change.")
        return 1
    with open(FICHIER, encoding="utf-8") as f:
        texte = f.read()
    nouveau, etat = corriger(texte)
    if etat not in ("pose", "deja"):
        print(f"ARRET : {etat}. Ce professeurs_externes.py n'est pas une version connue.")
        print(f"Empreinte sha256 du fichier trouve : {empreinte(texte)}")
        print("Rien n'a ete change.")
        return 1
    if etat == "deja":
        print("Le jugement corrige des professeurs est deja en place : rien a changer.")
        tous, vieux = _dire_les_autres(os.path.getmtime(FICHIER))
        _dire_le_chat(tous, vieux)
        print("PROFESSEURS_DEVISE_POSE : deja en place.")
        return 0

    essai = FICHIER + ".essai_professeurs.py"
    with open(essai, "w", encoding="utf-8") as f:
        f.write(nouveau)
    erreur = None if _compile(essai) else "la version corrigee ne se compile pas"
    erreur = erreur or _essai_du_juge(essai)
    if erreur:
        os.remove(essai)
        print(f"ARRET : {erreur}. Rien n'a ete change.")
        return 1
    print("Version corrigee prete : elle se compile et juge juste le cas d'essai (vote en euros, bougies en dollars et en millisecondes).")
    fiables = _fiables_avant()

    bot = _arreter_le_bot()
    if bot == "refus":
        os.remove(essai)
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        print("Sans redemarrage (le bot garde alors l'ancien code jusqu'a son prochain redemarrage) : SANS_REDEMARRAGE=1 python3 installer_professeurs_devise.py")
        return 1

    fiche = _lire_fiche()
    existaient = _sauvegarder()
    shutil.copymode(FICHIER, essai)
    os.replace(essai, FICHIER)
    os.utime(FICHIER, None)                  # l'heure du fichier = l'heure de la pose : tout programme demarre avant a l'ancien code
    reference = os.path.getmtime(FICHIER)
    fiche.update({"date": time.strftime("%Y-%m-%d %H:%M:%S"), "empreinte_avant": empreinte(texte), "donnees_gardees": True,
                  "donnees_existaient": existaient})
    _ecrire_fiche(fiche)
    print("professeurs_externes.py : les trois blocs sont remplaces (ancien code et professeurs_externes.json gardes dans sauvegardes/professeurs_devise/).")

    if bot == "arrete":
        _sudo("systemctl", "start", SERVICE)
        if not _attendre_actif():
            _sudo("systemctl", "stop", SERVICE)
            shutil.copy2(SAUVEGARDE, FICHIER)
            os.utime(FICHIER, None)
            _remettre_donnees(fiche, "pendant_echec")
            fiche["donnees_gardees"] = False
            _ecrire_fiche(fiche)
            _sudo("systemctl", "start", SERVICE)
            time.sleep(min(5, int(os.environ.get("ATTENTE_S", "10"))))
            print("RETOUR ARRIERE : le bot ne repartait pas avec la correction ; l'ancien code et l'ancien fichier des votes ont ete remis"
                  + (" et il tourne." if _actif() else f". ATTENTION : il ne tourne pas (sudo systemctl status {SERVICE})."))
            return 1
        print(f"{SERVICE} redemarre et en marche.")
    elif bot == "inactif":
        print(f"{SERVICE} ne tournait pas : rien a redemarrer, la correction jouera a son prochain demarrage.")
    else:
        print(f"Redemarrage saute (SANS_REDEMARRAGE=1) : {SERVICE}, s'il tourne, garde l'ancien code jusqu'a son prochain redemarrage.")

    tous, vieux = _dire_les_autres(reference)
    _dire_le_chat(tous, vieux)
    print("PROFESSEURS_DEVISE_POSE : le jugement des professeurs prend son prix de depart dans les bougies elles-memes (meme devise).")
    if fiables:
        print("Declares fiables par l'ancien jugement (fausse par la devise) : " + ", ".join(fiables) + ".")
    print("IMPORTANT : un professeur declare « fiable » sur l'ancien jugement repasse « en observation » et perd son bonus de")
    print("preselection, jusqu'a 20 votes juges justes (objectif ou stop) avec au moins 45 % d'objectifs.")
    print("Les anciens compteurs sont gardes et affiches a part (« ancien jugement, fausse par la devise, ignore »).")
    print("Lire sans rien ecrire : python3 -B professeurs_externes.py")
    return 0


def _dire_le_chat(tous, vieux):
    """Le jugement des votes tourne dans le programme du chat : le dire, selon ce qui a ete vu en marche."""
    if any(p["script"] == CHAT for p in vieux):
        print(f"A savoir : c'est {CHAT} qui note et juge les votes. Tant qu'il n'est pas redemarre, il juge encore a l'ancienne :")
        print("ses jugements ne comptent pas (ils sont ignores, puis refaits par le code corrige), donc rien n'est fausse,")
        print("mais la nouvelle mesure n'avance pas et les anciens compteurs continuent de gonfler pour rien.")
    elif not any(p["script"] == CHAT for p in tous):
        print(f"A savoir : c'est {CHAT} qui note et juge les votes, et il n'a pas ete vu en marche depuis ce dossier.")
        print("S'il tourne ailleurs ou sous un autre nom, il faut le redemarrer pour que la nouvelle mesure avance.")


if __name__ == "__main__":
    sys.exit(annuler() if (len(sys.argv) > 1 and sys.argv[1] == "annuler") else installer())
