#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agents_mille.py — 1000 agents d'observation pour le bot de trading (6/12/2026).

Ce que c'est : 1000 agents virtuels, chacun avec UN metier et UNE question (« acheter apres un marteau rapporte-t-il,
frais deduits ? », « le stop a 1 fois l'ecart habituel est-il touche plus d'une fois sur deux ? »...). Chaque agent
est un calcul sur les bougies publiques de Kraken ; aucun n'appelle de modele d'IA, rien ne coute.

Ce que ca ne fait pas : aucun agent ne peut ouvrir une position, poser un veto, ni ecrire dans un fichier du bot.
Le journal du bot (paper_trading.json, entonnoir_eval.jsonl) est lu, jamais ecrit. Tout ce que ce module ecrit va
dans son dossier a lui : agents_mille_etat/.

Verdict de chaque agent : « oui », « non » ou « pas assez de preuves », avec le nombre de cas et l'effet mesure.
Garde-fou contre la chance (1000 questions = des dizaines de « reussites » par pur hasard si on ne fait rien) :
  1. les cas sont coupes en deux periodes : decouverte (les 60 % les plus anciens) et validation (les 40 % recents) ;
  2. il faut un minimum de cas et de jours differents dans chaque periode, sinon « pas assez de preuves » ;
  3. correction de Benjamini-Hochberg sur toutes les questions en decouverte, puis confirmation en validation ;
  4. les frais de Kraken (kraken_paper.py : 0,80 % a l'achat, 0,80 % a la vente au marche) sont retires de chaque cas.
Reunions : une par famille toutes les 4 heures, une generale par jour. Dix contradicteurs et dix auditeurs de la
chance y refont leurs propres calculs et font tomber les propositions qui ne tiennent pas.
Les propositions qui tiennent sont notees dans agents_mille_etat/propositions_labo.jsonl et suivies sur les cas
nouveaux, avec les seuils du laboratoire (60 cas, 10 jours). Elles ne donnent AUCUN droit d'ouvrir.

Commandes (depuis ~/agent-ia) :
  python3 agents_mille.py etat              ou en est le module
  python3 agents_mille.py liste [famille]   les metiers (liste tout : les 1000)
  python3 agents_mille.py agent 123         la fiche et le verdict d'un agent
  python3 agents_mille.py tour              un passage de calcul (met a jour les bougies, rend les 1000 verdicts)
  python3 agents_mille.py reunion           les reunions de famille
  python3 agents_mille.py generale          la reunion generale et le compte rendu
  python3 agents_mille.py rapport           le dernier compte rendu
  python3 agents_mille.py boucle            le service (tour chaque heure, reunions, compte rendu quotidien)
  python3 agents_mille.py veille            un releve des 70 veilleurs (agents n° 1001 a 1070) et leur compte rendu
  python3 agents_mille.py liste veilleurs   leurs 70 metiers ;  agent 1019 : la fiche d'un veilleur
  python3 agents_mille.py vu 1019           « j'ai vu » : ce point n'est plus mis en avant tant qu'il dure
  python3 agents_mille.py carnets [tout|fermes]   les carnets virtuels des « oui » et des « presque oui »
  python3 agents_mille.py essai 920         note une demande d'essai (le bot a blanc ne l'execute pas encore)
Reglages (variables d'environnement) : AGENTS_TELEGRAM=1 (envoi du compte rendu par Telegram, coupe par defaut),
AGENTS_TOUR_MIN (60), AGENTS_REUNION_H (4), AGENTS_GENERALE_HEURE_UTC (6), AGENTS_PAUSE_S (2 : pause entre deux
demandes a Kraken), AGENTS_ETAT (dossier d'etat), LABO_N_MIN (60), LABO_JOURS_MIN (10), AGENTS_CACHE=0 (tout recalculer a
chaque tour), AGENTS_RELEVES=0 (pas de releve d'ecart, de contrats a terme ni d'univers large), AGENTS_TELEGRAM_CARNETS=1
(message quand un carnet devient confirme ou contredit, coupe par defaut).
"""
import hashlib
import json
import os
import re
import sys
import textwrap
import time

sys.dont_write_bytecode = True     # aucun fichier .pyc ecrit dans le dossier du bot : tout reste dans agents_mille_etat/

import agents_mille_calculs as K
import agents_mille_metiers as MT

try:                                # les 70 veilleurs (agents n° 1001 a 1070) : s'ils manquent, les 1000 tournent quand meme
    import agents_veille as AV
except Exception:                   # pragma: no cover
    AV = None

RACINE = os.environ.get("AGENTS_RACINE") or os.path.dirname(os.path.abspath(__file__))
ETAT = os.environ.get("AGENTS_ETAT") or os.path.join(RACINE, "agents_mille_etat")

TOUR_MIN = float(os.environ.get("AGENTS_TOUR_MIN", "60"))
REUNION_H = float(os.environ.get("AGENTS_REUNION_H", "4"))
GENERALE_HEURE_UTC = int(os.environ.get("AGENTS_GENERALE_HEURE_UTC", "6"))
PAUSE_S = float(os.environ.get("AGENTS_PAUSE_S", "2"))
LABO_N_MIN = int(os.environ.get("LABO_N_MIN", "60"))
LABO_JOURS_MIN = int(os.environ.get("LABO_JOURS_MIN", "10"))

# Garde-fou contre la chance
PART_DECOUVERTE = 0.60
N_MIN_DECOUVERTE, N_MIN_VALIDATION = 30, 20
JOURS_MIN_DECOUVERTE, JOURS_MIN_VALIDATION = 8, 5
Q_DECOUVERTE, Q_VALIDATION = 0.10, 0.05
JOURS_PERSISTANCE, JOURS_PERSISTANCE_LIMITE = 2, 3
PAR_FAMILLE_MAX, PAR_JOUR_MAX = 3, 5
JUMEAUX = 30

# Bougies gardees sur disque par crypto (Kraken n'en rend que 720 par demande : le cache allonge l'historique)
# 13/12/2026 : l'historique long de l'archive Kraken (agents_mille_archive.py) est garde : un an en 1 heure, huit ans
# en 4 heures et en 1 jour. Mesure avant de choisir : deux ans en 1 heure doublent le temps d'un tour sans rien changer
# aux bougies de 4 heures et de 1 jour, qui portent deja les huit ans.
MAX_BOUGIES = {60: 8760, 240: 17600, 1440: 3000}
AGE_MAX_S = {60: 50 * 60, 240: 3.5 * 3600, 1440: 20 * 3600}
PANNES_MAX = 3

OUI, NON, PAS_ASSEZ = "oui", "non", "pas assez de preuves"
LARGEUR = 58


# ------------------------------------------------------------------ fichiers (uniquement dans le dossier d'etat)
def _dans_etat(chemin):
    reel, base = os.path.realpath(chemin), os.path.realpath(ETAT)
    if not (reel == base or reel.startswith(base + os.sep)):
        raise RuntimeError(f"ecriture refusee hors du dossier d'etat : {chemin}")
    return chemin


def _chemin(*parts):
    return os.path.join(ETAT, *parts)


def _ecrire(chemin, texte):
    _dans_etat(chemin)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = f"{chemin}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(tmp, chemin)


def _ecrire_json(chemin, objet):
    _ecrire(chemin, json.dumps(objet, ensure_ascii=False, separators=(",", ":")))


def _ajouter(chemin, objet, garder=4000):
    _dans_etat(chemin)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    lignes = []
    try:
        with open(chemin, encoding="utf-8") as f:
            lignes = f.readlines()
    except Exception:
        pass
    lignes.append(json.dumps(objet, ensure_ascii=False, separators=(",", ":")) + "\n")
    _ecrire(chemin, "".join(lignes[-garder:]))


def _lire_json(chemin, defaut=None):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def _lire_lignes(chemin):
    out = []
    try:
        with open(chemin, encoding="utf-8") as f:
            for ligne in f:
                try:
                    out.append(json.loads(ligne))
                except Exception:
                    continue
    except Exception:
        pass
    return out


def _date(t=None, fmt="%d/%m %H:%M"):
    return time.strftime(fmt, time.gmtime(time.time() if t is None else t))


def _jour(t=None):
    return _date(t, "%Y-%m-%d")


# ------------------------------------------------------------------ bougies : Kraken public + cache sur disque
def _fichier_bougies(sym, itv):
    return _chemin("bougies", f"{sym}_{MT.INTERVALLES[itv]}.json")


def lire_bougies(sym, itv):
    d = _lire_json(_fichier_bougies(sym, itv), None)
    if not isinstance(d, dict) or not isinstance(d.get("b"), list):
        return [], 0.0
    return d["b"], float(d.get("maj") or 0)


def _source():
    """Le module du depot qui parle a Kraken (et a personne d autre). None s'il est absent."""
    try:
        import source_kraken
        return source_kraken
    except Exception:
        return None


def maj_bougies(dire=None, maintenant=None, source=None, dormir=time.sleep):
    """Met a jour le cache. Une demande a la fois, une pause entre deux, arret apres 3 pannes de suite (reprise au
    tour suivant). Ne leve jamais. Rend {'requetes', 'mises_a_jour', 'pannes', 'a_jour', 'arret'}."""
    bilan = {"requetes": 0, "mises_a_jour": 0, "pannes": 0, "a_jour": 0, "arret": None}
    sk = source or _source()
    if sk is None:
        bilan["arret"] = "source_kraken.py introuvable : les agents travaillent sur les bougies deja gardees"
        return bilan
    compteur = {"n": 0}
    ancien = getattr(sk, "_transport", None)
    if ancien is not None:
        def _compte(url, *a, **k):
            compteur["n"] += 1
            return ancien(url, *a, **k)
        sk._transport = _compte
    suite = 0
    try:
        for itv in (60, 240, 1440):
            for sym, _ in MT.PAIRES:
                now = time.time() if maintenant is None else maintenant
                lignes, maj = lire_bougies(sym, itv)
                if lignes and now - maj < AGE_MAX_S[itv]:
                    bilan["a_jour"] += 1
                    continue
                avant = compteur["n"]
                try:
                    brut = sk.klines(sym, MT.INTERVALLES[itv], 720)
                except Exception:
                    brut = []
                if compteur["n"] > avant or ancien is None:
                    dormir(PAUSE_S)
                frais = []
                for b in brut or []:
                    try:
                        t = int(b[0]) // 1000
                        if t + itv * 60 <= now:                      # bougies fermees seulement
                            frais.append([t, float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])])
                    except Exception:
                        continue
                if not frais:
                    bilan["pannes"] += 1
                    suite += 1
                    if suite >= PANNES_MAX:
                        bilan["arret"] = "Kraken ne répond pas : mise à jour reportée au prochain tour"
                        return bilan
                    continue
                suite = 0
                fusion = {x[0]: x for x in lignes}
                fusion.update({x[0]: x for x in frais})
                garde = [fusion[t] for t in sorted(fusion)][-MAX_BOUGIES[itv]:]
                _ecrire_json(_fichier_bougies(sym, itv), {"maj": now, "b": garde})
                bilan["mises_a_jour"] += 1
                if dire:
                    dire(f"  bougies {sym} {MT.INTERVALLES[itv]} : {len(garde)}")
    finally:
        bilan["requetes"] = compteur["n"]
        if ancien is not None:
            sk._transport = ancien
        try:
            sk._cache_bougies.clear()            # memoire de ce processus seulement : les bougies sont sur le disque
        except Exception:
            pass
    return bilan


def _donnees():
    """Le module des releves (ecart achat-vente, contrats a terme, univers large). None s'il est absent : les agents
    qui en ont besoin repondent alors « pas assez de preuves », les autres tournent comme avant."""
    try:
        import agents_mille_donnees
        return agents_mille_donnees
    except Exception:
        return None


def charger_marche():
    series = {}
    for sym, _ in MT.PAIRES:
        for itv in MT.INTERVALLES:
            lignes, _maj = lire_bougies(sym, itv)
            if lignes:
                series[(sym, itv)] = K.Serie(sym, itv, lignes)
    D = _donnees()
    M = MT.Marche(series, large=D.charger_univers if D else None, externes=D.lire_externes if D else None)
    if D:                                # empreintes lues sur le disque : l'univers large n'est charge que s'il a change
        M.empreinte_large, M.empreinte_ext = D.empreinte_univers, D.empreinte_externes
    return M


def fraicheur(M, maintenant=None):
    """{intervalle: nombre de cryptos dont la derniere bougie fermee est recente}."""
    now = time.time() if maintenant is None else maintenant
    out = {}
    for itv in MT.INTERVALLES:
        ok = 0
        for sym, _ in MT.PAIRES:
            S = M.s.get((sym, itv))
            if S is not None and len(S) >= 60 and now - (S.t[-1] + itv * 60) <= 2 * itv * 60 + 7200:
                ok += 1
        out[itv] = ok
    return out


# ------------------------------------------------------------------ jugement d'une mesure
def _nets(m, niveau):
    """[(instant, valeur nette, etiquette)] : frais du niveau retires, base retiree."""
    cas, base = m["cas"], m.get("base") or 0.0
    if m.get("frais_cas"):
        k = 0 if niveau == "kraken" else 1
        return [(c[0], c[1] - f[k] - base, c[2]) for c, f in zip(cas, m["frais_cas"])]
    frais = (m["fk"] if niveau == "kraken" else m["fp"]) + base
    return [(c[0], c[1] - frais, c[2]) for c in cas] if frais else cas


def _coupe(periode):
    return periode[0] + PART_DECOUVERTE * (periode[1] - periode[0])


def juger(m):
    """Statistiques d'une mesure, aux frais de Kraken et aux frais du bot a blanc."""
    r = {"n": len(m["cas"]), "suffisant": False, "manque": None, "unite": m["unite"], "detail": m.get("detail"),
         "actif": m.get("actif"), "avec_frais": bool(m.get("frais_cas") or m["fk"]), "base": m.get("base") or 0.0}
    if not m["cas"] or not m["periode"]:
        r["manque"] = "cas"
        return r
    bloc, purge = m["bloc_s"], m.get("horizon_s") or 0
    try:                                               # 25/12/2026 : cas par jour dans l'historique (pour les carnets)
        duree_j = (m["periode"][1] - m["periode"][0]) / 86400.0
        r["rythme_j"] = round(len(m["cas"]) / duree_j, 4) if duree_j >= 30 else None
    except Exception:
        r["rythme_j"] = None
    coupe = _coupe(m["periode"])
    tem = m.get("temoins")
    tem_dec = tem_val = None
    if tem is not None:
        coupe_t = _coupe(m.get("periode_temoins") or m["periode"])
        tem_dec = [(x[1], x[0] // bloc) for x in tem if x[0] < coupe_t - purge]
        tem_val = [(x[1], x[0] // bloc) for x in tem if x[0] >= coupe_t]
    for niveau, suf in (("kraken", ""), ("papier", "_p")):
        nets = _nets(m, niveau)
        dec = [(x[1], x[0] // bloc) for x in nets if x[0] < coupe - purge]
        val = [(x[1], x[0] // bloc) for x in nets if x[0] >= coupe]
        td, tv = K.tester(dec, tem_dec), K.tester(val, tem_val)
        tout = K.tester([(x[1], x[0] // bloc) for x in nets], None if tem is None else [(x[1], x[0] // bloc) for x in tem])
        r["effet" + suf] = tout["effet"]
        r["eff_dec" + suf], r["p_dec" + suf] = td["effet"], td["p"]
        r["eff_val" + suf], r["p_val" + suf] = tv["effet"], tv["p"]
        if not suf:
            r.update({"n_dec": td["n"], "n_val": tv["n"], "j_dec": td["grappes"], "j_val": tv["grappes"]})
            assez_cas = td["n"] >= N_MIN_DECOUVERTE and tv["n"] >= N_MIN_VALIDATION
            if tem is not None:
                assez_cas = assez_cas and td["n_temoins"] >= N_MIN_DECOUVERTE and tv["n_temoins"] >= N_MIN_VALIDATION
            assez_jours = td["grappes"] >= JOURS_MIN_DECOUVERTE and tv["grappes"] >= JOURS_MIN_VALIDATION
            if not assez_cas:
                r["manque"] = "cas"
            elif not assez_jours:
                r["manque"] = "jours"
            elif td["p"] is None or tv["p"] is None:
                r["manque"] = "calcul"
            else:
                r["suffisant"] = True
        if not r["avec_frais"]:
            break
    if m.get("reserve"):
        # la regle fait-elle mieux, en validation, qu'un achat fait n'importe quand sur les memes cryptos ?
        r["ecart_temoin"] = K.tester([(x[1], x[0] // bloc) for x in m["cas"] if x[0] >= coupe],
                                     [(x[1], x[0] // bloc) for x in m["reserve"] if x[0] >= coupe])["effet"]
    r["brut"] = sum(c[1] for c in m["cas"]) / len(m["cas"]) - r["base"] if tem is None else None
    return r


def decider(stats):
    """Applique le garde-fou a toutes les questions a la fois. stats : {code: resultat de juger()}.
    Rend ({code: (verdict, raison, oui_papier)}, audit)."""
    out = {}
    audit = {"agents": len(stats), "manque_cas": 0, "manque_jours": 0, "manque_calcul": 0, "testables": 0}
    passes = {}
    for suf in ("", "_p"):
        testables = {c: s for c, s in stats.items() if s.get("suffisant") and s.get("p_dec" + suf) is not None}
        dec = K.benjamini_hochberg({c: (s["p_dec" + suf] if s["eff_dec" + suf] > 0 else 1.0) for c, s in testables.items()}, Q_DECOUVERTE)
        val = K.benjamini_hochberg({c: (testables[c]["p_val" + suf] if testables[c]["eff_val" + suf] > 0 else 1.0) for c in dec}, Q_VALIDATION)
        passes[suf] = (testables, dec, val)
    testables, dec, val = passes[""]
    # une idee d'achat qui gagne, mais pas plus qu'un achat fait n'importe quand, ne doit rien a sa regle
    maree = {c for c in val if stats[c].get("ecart_temoin") is not None and stats[c]["ecart_temoin"] <= 0}
    val = val - maree
    audit.update({"testables": len(testables), "decouverte": len(dec), "validation": len(val),
                  "validation_papier": len(passes["_p"][2] - val - maree), "sans_avantage": len(maree),
                  "p_seuil_bonferroni": (0.05 / len(testables)) if testables else None})
    for c, s in stats.items():
        papier = c in passes["_p"][2]
        if not s.get("suffisant"):
            m = s.get("manque") or "cas"
            audit["manque_" + m] += 1
            raison = {"cas": f"trop peu de cas ({s.get('n', 0)} ; il en faut {N_MIN_DECOUVERTE} puis {N_MIN_VALIDATION})",
                      "jours": f"cas étalés sur trop peu de jours ({s.get('j_dec', 0)} puis {s.get('j_val', 0)} ; il en faut {JOURS_MIN_DECOUVERTE} puis {JOURS_MIN_VALIDATION})",
                      "calcul": "valeurs sans variation : aucun test possible"}[m]
            if s.get("detail") and not s.get("n"):
                raison = s["detail"]
            if s.get("erreur"):
                raison = "erreur de calcul : " + s["erreur"]
            out[c] = (PAS_ASSEZ, raison, False)
        elif c in val:
            out[c] = (OUI, "tient en découverte (après correction) et en validation", papier)
        elif c in maree:
            out[c] = (NON, "gagne, mais pas plus qu'un achat fait n'importe quand", False)
        elif c in dec:
            out[c] = (NON, "trouvé en découverte, pas confirmé en validation", papier)
        elif (s.get("effet") or 0) <= 0:
            out[c] = (NON, "effet nul ou négatif", papier)
        else:
            out[c] = (NON, "ne se distingue pas du hasard après correction", papier)
    return out, audit


# ------------------------------------------------------------------ tour : les 1000 verdicts
def _fmt_effet(s):
    e, u = s.get("effet"), s.get("unite")
    if e is None:
        return "—"
    if u == "part":
        return f"{100 * (e + (s.get('base') or 0)):.0f} % des cas" if s.get("base") else f"{100 * e:+.0f} points"
    if u == "R":         # controleurs de filtres : e = ce que le refus a evite, en R, par signal refuse
        if e > 0:
            return f"les signaux refusés auraient perdu {e:.2f} R chacun en moyenne, selon le juge du bot"
        if e < 0:
            return f"les signaux refusés auraient gagné {-e:.2f} R chacun en moyenne, selon le juge du bot"
        return "les signaux refusés n'auraient ni gagné ni perdu en moyenne, selon le juge du bot"
    if u == "pt":
        return f"{e:+.2f} point par cas"
    return f"{e:+.2f} % par cas"


def _oublier(M):
    """Entre deux familles : rend la memoire des calculs intermediaires (13/12/2026, historique long)."""
    try:
        M.oublier()
    except Exception:
        pass


# ------------------------------------------------------------------ carnets virtuels des « oui » (13/12/2026)
# Un « oui » est une preuve sur le passe. Des qu'un agent dit « oui », un carnet est ouvert a cette date : seuls les cas
# commences APRES l'ouverture y entrent (achat virtuel a l'ouverture de la bougie qui suit le signal, revente a
# l'horizon de la regle, frais Kraken retires : exactement le calcul de l'agent). Le carnet dit donc ce que la regle a
# donne depuis qu'elle a ete reperee. Observation seule : aucun ordre, aucun droit d'ouvrir. Memes seuils que le suivi
# des propositions transmises.
CARNET_N_MIN = 20          # cas nouveaux avant que le carnet puisse dire quoi que ce soit
CARNET_JOURS_MIN = 5       # ... etales sur au moins tant de jours
CARNET_JEUNE, CARNET_COURS, CARNET_CONFIRME, CARNET_CONTREDIT = "trop jeune", "en cours", "confirmé", "contredit"
# 13/12/2026 (soir) : un carnet est relu a chaque tour. Avec une marge fixe de 2 erreurs types, un carnet SANS effet reel
# finissait « contredit » 85 fois sur 100 et « confirme » 13 fois sur 100 en un an de lectures (simulation). La marge
# est maintenant celle de K.marge_valable : elle reste juste quel que soit le nombre de lectures (moins de 3 %).
CARNET_MUET_J = 14         # 25/12/2026 : un « presque oui » sans aucun cas 14 jours apres sa premiere tenue possible est range
CARNET_LENT_J = 365        # ... comme celui a qui il faudrait plus d'un an pour ses 20 premiers cas, au rythme de son historique
CARNET_GRACE_J = 3         # « contredit » ne fait tomber une proposition, ou fermer un carnet, qu'apres 3 jours
PRESQUE_MAX = 20           # carnets « presque oui » ouverts en meme temps
PRESQUE_ALPHA = K.MARGE_ALPHA / PRESQUE_MAX      # vingt carnets lus en parallele : marge resserree d'autant
PRESQUE_REPOS_J = 90       # un « presque oui » ferme n'est pas rouvert avant 90 jours
FERMES_GARDES = 400


def lire_carnets():
    c = _lire_json(_chemin("carnets.json"), None)
    return c if isinstance(c, dict) else None


def lire_carnets_fermes():
    f = _lire_json(_chemin("carnets_fermes.json"), None)
    return f if isinstance(f, list) else []


def _carnet_neuf(ag, t, promis=None, unite="%", base=0.0, genre="oui"):
    return {"id": ag["id"], "t": t, "date": _date(t, "%Y-%m-%d %H:%M"), "promis": promis, "unite": unite, "base": base,
            "n": 0, "jours": 0, "effet": None, "bas": None, "haut": None, "gagnants": 0, "statut": CARNET_JEUNE,
            "depuis": t, "derniers": [], "oui": genre == "oui", "genre": genre}


def _premiers_carnets(par_code):
    """Au tout premier passage : un carnet pour chaque agent deja vu « oui » dans l'historique des tours, date de son
    premier « oui » — y compris ceux qui ne le sont plus (sinon seuls les survivants auraient un carnet)."""
    carnets = {}
    for h in _lire_lignes(_chemin("historique.jsonl")):
        try:
            t = float(h["t"])
        except Exception:
            continue
        for code in h.get("oui") or []:
            if code in par_code and par_code[code]["type"] != "bureau" and (code not in carnets or t < carnets[code]["t"]):
                carnets[code] = _carnet_neuf(par_code[code], t)
    return carnets


def _statut_carnet(cas, bloc_s, alpha=None):
    """Ce que disent les cas arrives depuis l'ouverture : {n, jours, grappes, effet, bas, haut, statut}.
    Les grappes sont celles de la mesure (une regle tenue 28 jours ne donne pas 28 preuves par mois) ; les bornes sont
    celles de K.bornes_valables. « contredit » : la borne haute est sous zero. « confirme » : assez de cas, assez de
    grappes, et la borne basse est au-dessus de zero. Une moyenne negative ne suffit plus a contredire."""
    pas = max(86400, int(bloc_s or 86400))
    moy, bas, haut, g = K.bornes_valables([x[1] for x in cas], [x[0] // pas for x in cas], K.MARGE_ALPHA if alpha is None else alpha)
    n, jours = len(cas), len({x[0] // 86400 for x in cas})
    if n < CARNET_N_MIN or jours < CARNET_JOURS_MIN:
        statut = CARNET_JEUNE
    elif haut is not None and haut < 0:
        statut = CARNET_CONTREDIT
    elif n >= LABO_N_MIN and g >= LABO_JOURS_MIN and bas is not None and bas > 0:
        statut = CARNET_CONFIRME
    else:
        statut = CARNET_COURS
    return {"n": n, "jours": jours, "grappes": g, "effet": moy, "bas": bas, "haut": haut, "statut": statut}


def _avancer_carnet(c, m, stats, now):
    """Met le carnet a jour avec les cas commences apres son ouverture. `m` : la mesure de l'agent ; `stats` : juger(m).
    Rend (ancien statut, nouveau statut) si le statut a change, None sinon."""
    nets = _centre(m)
    c["unite"], c["base"] = stats.get("unite") or "%", stats.get("base") or 0.0
    if c.get("promis") is None:                      # carnet repris de l'historique : la promesse = les cas d'avant
        c["promis"] = _moy([x[1] for x in nets if x[0] <= c["t"]])
    apres = [x for x in nets if x[0] > c["t"]]
    r = _statut_carnet(apres, m.get("bloc_s"), PRESQUE_ALPHA if c.get("genre") == "presque" else None)
    ancien = c.get("statut")
    if r["statut"] != ancien or c.get("depuis") is None:
        c["depuis"] = now
    c.update(r)
    c["tenue_s"] = int(m.get("horizon_s") or m.get("bloc_s") or 0)       # 25/12/2026 : un cas ne compte qu'une fois termine
    c["rythme_j"] = stats.get("rythme_j")                                # cas par jour dans l'historique
    c.update({"gagnants": sum(1 for x in apres if x[1] > 0), "maj": _date(now),
              "derniers": [[int(x[0]), round(x[1], 3), str(x[2])[:12]] for x in apres[-5:]]})
    return (ancien, r["statut"]) if r["statut"] != ancien else None


def _contredit_durable(c, now):
    """Vrai si le carnet est « contredit » depuis au moins CARNET_GRACE_J jours."""
    return bool(c and c.get("statut") == CARNET_CONTREDIT and now - float(c.get("depuis") or now) >= CARNET_GRACE_J * 86400)


def _fin_tenue(c):
    """Instant avant lequel le carnet ne peut avoir aucun cas (un cas ne compte qu'une fois termine) ; None si la
    duree de tenue de la regle n'est pas encore notee dans le carnet."""
    try:
        tenue = float(c.get("tenue_s") or 0)
        return float(c["t"]) + tenue if tenue > 0 else None
    except Exception:
        return None


def _carnet_muet(c, now):
    """Raison de ranger un carnet « presque oui » qui ne peut rien apprendre, ou None (25/12/2026).
    1. aucun cas nouveau CARNET_MUET_J jours apres la fin de sa premiere tenue possible ;
    2. au rythme de son historique, il lui faudrait plus de CARNET_LENT_J jours pour ses CARNET_N_MIN premiers cas.
    Un carnet dont la tenue n'est pas notee n'est jamais range par cette regle."""
    if c.get("genre") != "presque" or c.get("oui") or c.get("n"):
        return None
    fin = _fin_tenue(c)
    if fin is None:
        return None
    rythme = c.get("rythme_j")
    if isinstance(rythme, (int, float)) and rythme > 0 and CARNET_N_MIN / rythme > CARNET_LENT_J:
        return "trop lent pour apprendre : %d cas demanderaient environ %d jours au rythme de son historique" % (CARNET_N_MIN, round(CARNET_N_MIN / rythme))
    if now - fin >= CARNET_MUET_J * 86400:
        return "aucun cas nouveau en %d jours (tenue de %d jours comprise)" % (round((now - float(c["t"])) / 86400), round(float(c["tenue_s"]) / 86400))
    return None


def _ranger_carnets(carnets, par_code, now):
    """Sort du carnet ouvert ce qui n'a plus a y etre : les carnets dont le metier a ete remplace, les « presque
    oui » contredits depuis plus de CARNET_GRACE_J jours, et les « presque oui » qui ne peuvent rien apprendre
    (voir _carnet_muet). Rien n'est jete : tout va dans carnets_fermes.json.
    Rend la liste des carnets fermes pendant cet appel."""
    sortis = []
    for code in list(carnets):
        c = carnets[code]
        if code not in par_code:
            raison = "métier remplacé"
        elif c.get("genre") == "presque" and not c.get("oui") and _contredit_durable(c, now):
            raison = "contredit depuis plus de %d jours" % CARNET_GRACE_J
        elif _carnet_muet(c, now):
            raison = _carnet_muet(c, now)
        else:
            continue
        sortis.append(dict(c, code=code, ferme=now, date_fermeture=_date(now, "%Y-%m-%d %H:%M"), raison=raison))
        del carnets[code]
    if sortis:
        _ecrire_json(_chemin("carnets_fermes.json"), (lire_carnets_fermes() + sortis)[-FERMES_GARDES:])
    return sortis


def _ouvrir_presque(carnets, verdicts, stats, par_code, now):
    """Ouvre un carnet pour les regles d'achat qui gagnent frais deduits dans les deux periodes mais que le garde-fou
    refuse (« presque oui »), les mieux confirmees en validation d'abord, dans la limite de PRESQUE_MAX carnets.
    Leur marge est plus severe (PRESQUE_ALPHA). Aucun droit d'ouvrir, comme les autres. Rend les codes ouverts."""
    libres = PRESQUE_MAX - sum(1 for c in carnets.values() if c.get("genre") == "presque")
    if libres <= 0:
        return []
    repos = {f.get("code") for f in lire_carnets_fermes() if now - float(f.get("ferme") or 0) < PRESQUE_REPOS_J * 86400}
    candidats = []
    for code, v in verdicts.items():
        ag = par_code.get(code)
        if not ag or ag.get("nature") != "entree" or v["verdict"] != NON or code in carnets or code in repos:
            continue
        if not v.get("avec_frais") or v.get("p_val") is None or v.get("unite") != "%":
            continue
        if (v.get("effet") or 0) <= 0 or (v.get("eff_dec") or 0) <= 0 or (v.get("eff_val") or 0) <= 0:
            continue
        if v.get("ecart_temoin") is not None and v["ecart_temoin"] <= 0:
            continue                                   # gagne, mais pas plus qu'un achat fait n'importe quand
        rythme = stats[code].get("rythme_j")
        if isinstance(rythme, (int, float)) and rythme > 0 and CARNET_N_MIN / rythme > CARNET_LENT_J:
            continue                                   # 25/12/2026 : ce carnet mettrait plus d'un an a pouvoir parler
        candidats.append((v["p_val"], ag["id"], code))
    ouverts = []
    for _p, _i, code in sorted(candidats)[:libres]:
        carnets[code] = _carnet_neuf(par_code[code], now, verdicts[code].get("effet"), "%", stats[code].get("base") or 0.0, genre="presque")
        ouverts.append(code)
    return ouverts


def _essayable(ag):
    """Vrai si la regle de ce regleur de hausse_hebdo peut etre essayee dans le bot a blanc par essai_papier.py (qui
    reste seul juge, et que seul l'utilisateur lance) : un reglage que le bot sait lire, ou une condition qui refuse."""
    p = ag.get("p") or {}
    v, f = p.get("v") or {}, p.get("filtre") or {}
    if ag.get("type") != "hebdo" or p.get("mode") == "touche" or "apres_stop" in f or not (v or f):
        return False
    return all(k in ("h", "k", "sl_min", "sl_max", "atr_n", "L") and x is not None for k, x in v.items())


def _annoncer_carnets(changes, par_code):
    """Message court quand un carnet devient « confirme » ou « contredit », ou cesse de l'etre. Coupe par defaut :
    AGENTS_TELEGRAM_CARNETS=1 l'active. Rend le texte (envoye ou non), ou None s'il n'y a rien a dire."""
    forts = (CARNET_CONFIRME, CARNET_CONTREDIT)
    parlants = [(code, a, n, c) for code, a, n, c in changes if (a in forts or n in forts) and code in par_code]
    if not parlants:
        return None
    l = ["Les 1000 agents — carnets virtuels (observation seule, aucun ordre)"]
    for code, ancien, nouveau, c in parlants[:8]:
        ag = par_code[code]
        l.append(f"n° {ag['id']} {ag['intitule']} : {ancien or CARNET_JEUNE} → {nouveau}")
        l.append("  " + _texte_carnet(c))
        if nouveau == CARNET_CONFIRME and _essayable(ag):
            l.append(f"  Pour l'essayer dans le bot à blanc (toi seul le décides) : python3 essai_papier.py lancer {ag['id']}")
    if len(parlants) > 8:
        l.append(f"… et {len(parlants) - 8} autre(s) : python3 agents_mille.py carnets")
    texte = "\n".join(l)
    if os.environ.get("AGENTS_TELEGRAM_CARNETS") == "1":
        _telegram(texte)
    return texte


# ------------------------------------------------------------------ memoire des calculs (13/12/2026)
# Un agent qui ne lit que des bougies d'un jour n'a rien de nouveau a dire avant la bougie suivante. Chaque agent note
# donc les sources qu'il a lues ; au tour suivant il n'est recalcule que si l'une d'elles a change. Le fichier est jete
# des qu'un fichier de calcul change. AGENTS_CACHE=0 coupe cette memoire (tout est recalcule a chaque tour).
def _version_calcul():
    h = hashlib.sha1()
    ici = os.path.dirname(os.path.abspath(__file__))
    for nom in ("agents_mille.py", "agents_mille_calculs.py", "agents_mille_metiers.py"):
        try:
            with open(os.path.join(ici, nom), "rb") as f:
                h.update(f.read())
        except Exception:
            h.update(nom.encode())
    h.update(repr((N_MIN_DECOUVERTE, N_MIN_VALIDATION, JOURS_MIN_DECOUVERTE, JOURS_MIN_VALIDATION, PART_DECOUVERTE)).encode())
    return h.hexdigest()[:16]


def _signe(objet):
    return hashlib.sha1(repr(objet).encode("utf-8", "replace")).hexdigest()[:16]


def _empreintes(M, J):
    """Fonction source -> empreinte de ce que cette source contient aujourd'hui (None si elle est vide ou illisible :
    l'agent n'est alors jamais repris de la memoire)."""
    faites = {}

    def calcul(source):
        if source in ("60", "240", "1440"):
            itv = int(source)
            x = sorted((sym, len(S), S.t[-1]) for (sym, i), S in M.s.items() if i == itv and len(S))
            return _signe(x) if x else None
        if source == "journal":
            return _signe((J.trades, J.vetos, getattr(J, "anciens", 0))) if J is not None else None
        if source == "large":
            f = getattr(M, "empreinte_large", None)
            if f is not None:
                x = f()
                return _signe(x) if x and x[0] else None
            x = sorted((k, len(F), F.t[-1]) for k, F in M.large().items() if len(F))
            return _signe(x) if x else None
        if source == "ext":
            f = getattr(M, "empreinte_ext", None)
            if f is not None:
                x = f()
                return _signe(x) if x and any(x) else None
            E = M.externes()
            x = [(k, len(E[k]), E[k][-1][0] // 86400) for k in sorted(E) if E[k]]
            return _signe(x) if x else None
        return None

    def empreinte(source):
        if source not in faites:
            try:
                faites[source] = calcul(source)
            except Exception:
                faites[source] = None
        return faites[source]
    return empreinte


def _lire_cache():
    if os.environ.get("AGENTS_CACHE", "1") == "0":
        return {}
    d = _lire_json(_chemin("cache_stats.json"), None)
    if not isinstance(d, dict) or d.get("version") != _version_calcul() or not isinstance(d.get("agents"), dict):
        return {}
    return d["agents"]


def _texte_carnet(c, maintenant=None):
    """Une ligne lisible : ce que l'historique donnait a l'ouverture, ce que le carnet a donne depuis."""
    jour = "%s/%s" % (c["date"][8:10], c["date"][5:7])
    promis = _fmt_effet({"effet": c.get("promis"), "unite": c.get("unite"), "base": c.get("base")})
    if not c.get("n"):
        fin = _fin_tenue(c)
        if fin is not None and (maintenant if maintenant is not None else time.time()) < fin + 86400:
            return (f"ouvert le {jour} ; l'historique donnait {promis} ; aucun cas possible avant le {_date(fin + 86400, '%d/%m')} "
                    f"(la règle tient {round(float(c['tenue_s']) / 86400)} jours, un cas ne compte qu'une fois terminé)")
        return f"ouvert le {jour} ; l'historique donnait {promis} ; aucun cas nouveau depuis"
    obtenu = _fmt_effet({"effet": c.get("effet"), "unite": c.get("unite"), "base": c.get("base")})
    n, j = c["n"], c.get("jours", 0)
    return (f"ouvert le {jour} ; l'historique donnait {promis} ; depuis : {obtenu} sur {n} cas {'nouveaux' if n > 1 else 'nouveau'} "
            f"({j} {'jours' if j > 1 else 'jour'}) — {c.get('statut', CARNET_JEUNE)}")


def tour(M=None, J=None, dire=None, maintenant=None):
    """Un passage de calcul : chaque agent mesure, le garde-fou tranche, les 1000 verdicts sont ecrits."""
    t0 = time.time()
    now = t0 if maintenant is None else maintenant
    if M is None:
        M = charger_marche()
    if J is None:
        J = MT.Journal.charger(RACINE)
    stats, erreurs, famille = {}, {}, None
    par_code = {a["code"]: a for a in MT.catalogue()}
    carnets = lire_carnets()
    if carnets is None:
        carnets = _premiers_carnets(par_code)
    fermes_tour = _ranger_carnets(carnets, par_code, now)          # metiers remplaces : leur carnet est range
    cache, empreinte, memoire, repris, changes = _lire_cache(), _empreintes(M, J), {}, 0, []
    for ag in MT.catalogue():
        if ag["type"] == "bureau":
            continue
        if ag["famille"] != famille:
            if famille is not None:
                _oublier(M)
            famille = ag["famille"]
        code = ag["code"]
        c, e = carnets.get(code), cache.get(code)
        if (e and e.get("sources") and isinstance(e.get("s"), dict) and not (c is not None and (c.get("promis") is None or not c.get("maj")))
                and all(empreinte(x) is not None and empreinte(x) == h for x, h in e["sources"].items())):
            stats[code], memoire[code] = e["s"], e           # rien de neuf dans ce que cet agent lit : meme reponse
            repris += 1
            continue
        try:
            M.vus = set()
            m = MT.mesurer(ag, M, J)
            s = json.loads(json.dumps(juger(m)))               # meme forme que ce qui sera relu de la memoire
            sources = {str(x): empreinte(str(x)) for x in M.vus}
            if sources and all(h is not None for h in sources.values()):
                memoire[code] = {"sources": sources, "s": s}
            if c is not None:
                try:
                    change = _avancer_carnet(c, m, s, now)
                    if change:
                        changes.append((code, change[0], change[1], c))
                except Exception:
                    pass                               # un carnet illisible ne doit jamais empecher un verdict
            m = None
        except Exception as e:
            s = {"n": 0, "suffisant": False, "manque": "cas", "erreur": f"{type(e).__name__}: {e}"[:160], "unite": "%"}
            erreurs[ag["famille"]] = erreurs.get(ag["famille"], 0) + 1
        stats[code] = s
    decisions, audit = decider(stats)
    audit["erreurs"] = erreurs
    audit["fraicheur"] = fraicheur(M, now)
    audit["journal_bot"] = {"trades": len(J.trades), "vetos": len(J.vetos), "vetos_anciens": getattr(J, "anciens", 0)}
    audit["memoire"] = {"repris": repris, "calcules": len(stats) - repris}
    verdicts = {}
    for ag in MT.catalogue():
        if ag["type"] == "bureau":
            continue
        s = stats[ag["code"]]
        v, raison, papier = decisions[ag["code"]]
        verdicts[ag["code"]] = {
            "id": ag["id"], "verdict": v, "raison": raison, "n": s.get("n", 0),
            "jours": (s.get("j_dec") or 0) + (s.get("j_val") or 0), "effet": s.get("effet"), "effet_txt": _fmt_effet(s),
            "brut": s.get("brut"), "effet_papier": s.get("effet_p"), "oui_papier": bool(papier and v != OUI),
            "p_dec": s.get("p_dec"), "p_val": s.get("p_val"), "eff_dec": s.get("eff_dec"), "eff_val": s.get("eff_val"),
            "ecart_temoin": s.get("ecart_temoin"), "unite": s.get("unite"), "avec_frais": s.get("avec_frais", False), "detail": s.get("detail"),
            "actif": s.get("actif"), "erreur": s.get("erreur")}
    for ag in MT.catalogue():                          # un carnet par nouveau « oui », ouvert maintenant
        v = verdicts.get(ag["code"])
        if not v:
            continue
        if v["verdict"] == OUI and ag["code"] not in carnets:
            carnets[ag["code"]] = _carnet_neuf(ag, now, v.get("effet"), v.get("unite") or "%", stats[ag["code"]].get("base") or 0.0)
        if ag["code"] in carnets:
            carnets[ag["code"]]["oui"] = v["verdict"] == OUI
    presque = _ouvrir_presque(carnets, verdicts, stats, par_code, now)
    fermes_tour += _ranger_carnets(carnets, par_code, now)         # « presque oui » contredits depuis plus de 3 jours
    _ecrire_json(_chemin("carnets.json"), carnets)
    if os.environ.get("AGENTS_CACHE", "1") != "0":
        _ecrire_json(_chemin("cache_stats.json"), {"version": _version_calcul(), "agents": memoire})
    audit["carnets"] = {"ouverts": len(carnets), "presque_ouverts_ce_tour": len(presque), "fermes_ce_tour": len(fermes_tour)}
    try:
        _annoncer_carnets(changes, par_code)
    except Exception:
        pass
    etat = {"t": now, "date": _date(now), "duree_s": round(time.time() - t0, 1), "audit": audit, "verdicts": verdicts}
    _ajouter_bureau(etat)
    _ecrire_json(_chemin("verdicts.json"), etat)
    _ajouter(_chemin("historique.jsonl"), {"t": now, "jour": _jour(now),
                                           "oui": sorted(c for c, v in verdicts.items() if v["verdict"] == OUI),
                                           "oui_papier": sorted(c for c, v in verdicts.items() if v["oui_papier"]),
                                           "compte": compter(etat["verdicts"])})
    if dire:
        c = compter(etat["verdicts"])
        dire(f"Tour fait en {etat['duree_s']:.0f} s : {c[OUI]} oui, {c[NON]} non, {c[PAS_ASSEZ]} pas assez de preuves "
             f"({audit['testables']} questions testables).")
    try:                                               # 25/12/2026 : le classement du jour des candidats hausse_hebdo
        H = _hebdo()
        if H is not None and os.environ.get("AGENTS_CLASSEMENT", "1") != "0":
            _oublier(M)
            n = H.noter(M, now)
            if n and dire:
                dire(f"Classement des candidats « hausse_hebdo » : {n} jour(s) noté(s) (aucun droit d'ouvrir).")
    except Exception:
        pass                                           # le classement ne doit jamais gener le tour
    return etat


def compter(verdicts):
    c = {OUI: 0, NON: 0, PAS_ASSEZ: 0}
    for v in verdicts.values():
        c[v["verdict"]] += 1
    return c


def lire_verdicts():
    return _lire_json(_chemin("verdicts.json"), None)


# ------------------------------------------------------------------ outils des reunions
def _centre(m):
    """Cas nets (frais Kraken) et, s'il y a des temoins, ramenes a l'ecart avec leur moyenne : une valeur positive
    veut toujours dire « va dans le sens de la proposition »."""
    nets = _nets(m, "kraken")
    if m.get("temoins"):
        moy = sum(x[1] for x in m["temoins"]) / len(m["temoins"])
        nets = [(t, v - moy, e) for t, v, e in nets]
    return nets


def _moy(x):
    return sum(x) / len(x) if x else None


def _volumes(M):
    def calcul():
        out = {}
        for sym in M.paires:
            S = M.serie(sym, 1440)
            if S:
                out[sym] = sum(v * c for v, c in zip(S.v[-60:], S.c[-60:]))
        return out
    return M.memo("volumes", calcul)


def _ecarts(M):
    """{crypto: ecart achat-vente median en % sur 7 jours}, releve par agents_mille_donnees ({} s'il n'y a rien)."""
    def calcul():
        try:
            D = _donnees()
            return (D.ecarts_habituels() if D else None) or {}
        except Exception:
            return {}
    try:
        return M.memo("ecarts", calcul) if M is not None else calcul()
    except Exception:
        return {}


def contredire(ag, m, M, J):
    """Les neuf objections qui se calculent proposition par proposition. Rend [(controle, decision, chiffre)] ;
    decision : 'tient', 'tombe' ou 'sans objet'."""
    out = []
    nets = _centre(m)
    n = len(nets)
    avec_frais = bool(m.get("frais_cas") or m["fk"])
    bloc = m["bloc_s"]

    def note(code, decision, texte):
        out.append((code, decision, texte))

    def juge(code, valeurs, quoi, mini=1):
        if len(valeurs) < mini:
            note(code, "sans objet", "trop peu de cas pour ce contrôle")
            return
        v = _moy(valeurs)
        note(code, "tient" if v > 0 else "tombe", f"{quoi} : {v:+.2f}")
    # 1. frais majores
    if avec_frais:
        ecarts = _ecarts(M)

        def glissement(etiquette):               # deux ordres ; par ordre : la moitie de l'ecart mesure, au moins 0,1 %
            return 2.0 * max(0.1, ecarts.get(etiquette, 0.0) / 2.0)
        if m.get("frais_cas"):
            v = [c[1] - 1.25 * f[0] - glissement(c[2]) for c, f in zip(m["cas"], m["frais_cas"])]
        else:
            v = [c[1] - 1.25 * m["fk"] - glissement(c[2]) for c in m["cas"]]
        juge("frais", v, "avec frais majorés d'un quart et 0,1 % de glissement par ordre" if not ecarts else
             "avec frais majorés d'un quart et le glissement mesuré (demi-écart achat-vente, au moins 0,1 % par ordre)")
    else:
        note("frais", "sans objet", "question sans achat ni vente : pas de frais en jeu")
    # 2. sans la crypto qui rapporte le plus
    par = {}
    for t, v, e in nets:
        par[e] = par.get(e, 0.0) + v
    if len(par) >= 3:
        meilleure = max(par, key=par.get)
        juge("concentration", [v for t, v, e in nets if e != meilleure], f"sans {MT.NOMS.get(meilleure, meilleure)}")
    else:
        note("concentration", "sans objet", "la question porte sur une seule crypto")
    # 3. sans la meilleure journee
    par = {}
    for t, v, e in nets:
        par[t // bloc] = par.get(t // bloc, 0.0) + v
    if len(par) >= 3:
        meilleur = max(par, key=par.get)
        juge("meilleur_jour", [v for t, v, e in nets if t // bloc != meilleur], f"sans la période du {_date(meilleur * bloc, '%d/%m/%Y')}")
    else:
        note("meilleur_jour", "sans objet", "trop peu de journées")
    # 4. sans les 5 % de meilleurs cas
    tri = sorted(v for t, v, e in nets)
    juge("extremes", tri[:n - max(1, n // 20)], "sans les 5 % de meilleurs cas", mini=19)
    # 5. dernier tiers de la periode
    chrono = sorted(nets)
    juge("recent", [v for t, v, e in chrono[-(n // 3):]] if n >= 15 else [], "sur le dernier tiers des cas", mini=5)
    # 6. temoin : mieux qu'un achat fait n'importe quand ?
    reserve = m.get("reserve")
    if reserve:
        r = K.tester([(c[1], c[0] // bloc) for c in m["cas"]], [(c[1], c[0] // bloc) for c in reserve])
        if r["effet"] is None or r["p"] is None:
            note("temoin", "sans objet", "témoin incalculable")
        else:
            ok = r["effet"] > 0 and r["p"] <= 0.10
            note("temoin", "tient" if ok else "tombe", f"écart avec un achat fait n'importe quand : {r['effet']:+.2f} % (hasard possible : {100 * r['p']:.0f} %)")
    else:
        note("temoin", "sans objet", "la question compare déjà à un témoin")
    # 7. maree : sans le mouvement de Bitcoin
    B = M.serie(MT.BTC, m["itv"]) if (M is not None and m.get("itv") and m.get("horizon_s") and avec_frais) else None
    if B is not None and any(c[2] != MT.BTC for c in m["cas"]):
        ib, h = M.index(MT.BTC, m["itv"]), int(m["horizon_s"] // (m["itv"] * 60))
        v = []
        for c in m["cas"]:
            j = ib.get(c[0])
            if j is not None and j + h - 1 < len(B) and B.o[j] > 0:
                v.append(c[1] - (B.c[j + h - 1] / B.o[j] - 1.0) * 100.0)
        juge("maree", v, "écart avec Bitcoin sur la même période, avant frais", mini=10)
    else:
        note("maree", "sans objet", "pas de comparaison possible avec Bitcoin")
    # 8. achat une bougie plus tard
    if m.get("retardable") and avec_frais:
        m2 = MT.mesurer(ag, M, J, retard=1)
        juge("retard", [x[1] for x in _centre(m2)], "avec un achat une bougie plus tard", mini=10)
    else:
        note("retard", "sans objet", "pas d'ordre d'achat à retarder")
    # 10. moitie des cryptos les plus echangees
    etiquettes = {e for t, v, e in nets}
    vol = _volumes(M) if M is not None else {}
    if len(etiquettes) >= 6 and all(e in vol for e in etiquettes):
        tri = sorted(etiquettes, key=lambda e: -vol[e])
        grosses = set(tri[:len(tri) // 2])
        juge("liquidite", [v for t, v, e in nets if e in grosses], "sur la moitié des cryptos les plus échangées", mini=10)
    else:
        note("liquidite", "sans objet", "trop peu de cryptos concernées")
    return out


def _empreinte(m):
    return {(c[0] // 3600, c[2]) for c in m["cas"]}


def reunion_familles(M=None, J=None, dire=None, maintenant=None):
    """Une reunion par famille : chaque « oui » devient une proposition, les contradicteurs la mettent a l'epreuve,
    le president garde au plus trois propositions. Rend et ecrit le proces-verbal."""
    etat = lire_verdicts()
    if not etat:
        if dire:
            dire("Aucun verdict pour l'instant : lancer d'abord « tour ».")
        return None
    now = time.time() if maintenant is None else maintenant
    if M is None:
        M = charger_marche()
    if J is None:
        J = MT.Journal.charger(RACINE)
    par_code = {a["code"]: a for a in MT.catalogue()}
    pv = {"t": now, "date": _date(now), "tour": etat["t"], "familles": {}}
    for f in MT.FAMILLES_REUNIES:
        props = []
        _oublier(M)
        for code, v in etat["verdicts"].items():
            ag = par_code.get(code)
            if not ag or ag["famille"] != f or v["verdict"] != OUI:
                continue
            try:
                m = MT.mesurer(ag, M, J)
                objections = contredire(ag, m, M, J)
                empreinte = _empreinte(m)
            except Exception as e:
                objections, empreinte = [("calcul", "tombe", f"erreur de calcul en réunion : {type(e).__name__}")], set()
            props.append({"code": code, "id": ag["id"], "intitule": ag["intitule"], "nature": ag["nature"],
                          "effet_txt": v["effet_txt"], "n": v["n"], "jours": v["jours"], "p_val": v["p_val"],
                          "objections": objections, "_e": empreinte})
        # contradicteur des doublons : deux propositions faites des memes cas n'en font qu'une
        debout = sorted((p for p in props if not any(o[1] == "tombe" for o in p["objections"])), key=lambda p: p["p_val"] or 1.0)
        gardees = []
        for p in debout:
            jumelle = next((g for g in gardees if p["_e"] and len(p["_e"] & g["_e"]) / float(len(p["_e"] | g["_e"])) > 0.7), None)
            if jumelle:
                p["objections"].append(("doublon", "tombe", f"mêmes cas que l'agent n° {jumelle['id']} (plus de 70 % en commun)"))
            else:
                p["objections"].append(("doublon", "tient", "pas de doublon"))
                gardees.append(p)
        for p in props:
            p.pop("_e", None)
            tombe = [o for o in p["objections"] if o[1] == "tombe"]
            p["etat"] = "tombée" if tombe else "debout"
        for i, p in enumerate(gardees):
            p["etat"] = "retenue" if i < PAR_FAMILLE_MAX else "en file d'attente"
        pv["familles"][f] = {"propositions": props, "retenues": [p["code"] for p in gardees[:PAR_FAMILLE_MAX]],
                             "tombees": sum(p["etat"] == "tombée" for p in props)}
        _ecrire(_chemin("reunions", f"famille_{f}.txt"), _texte_famille(f, pv["familles"][f], etat, pv["date"]))
    _ecrire_json(_chemin("reunions.json"), pv)
    _rafraichir_bureau()
    if dire:
        n = sum(len(x["propositions"]) for x in pv["familles"].values())
        t = sum(x["tombees"] for x in pv["familles"].values())
        r = sum(len(x["retenues"]) for x in pv["familles"].values())
        dire(f"Réunions de famille faites : {n} proposition(s) examinée(s), {t} tombée(s), {r} retenue(s) pour la réunion générale.")
    return pv


def _nom_controle(code):
    if code == "carnet":
        return "teneur des carnets virtuels"
    for c, nom, _ in MT.CONTRADICTEURS + MT.AUDITEURS:
        if c == code:
            return nom[0].lower() + nom[1:]
    return code


def _texte_famille(f, r, etat, date):
    c = compter({k: v for k, v in etat["verdicts"].items() if k.startswith(f + "-")})
    l = [f"RÉUNION « {MT.NOM_FAMILLE[f]} » — {date} UTC",
         f"{MT.EFFECTIFS[f]} agents : {c[OUI]} oui, {c[NON]} non, {c[PAS_ASSEZ]} pas assez de preuves.", ""]
    if not r["propositions"]:
        l.append("Aucune proposition : aucun agent de la famille n'a rendu de « oui ».")
    for p in r["propositions"]:
        l.append(f"n° {p['id']} {p['intitule']}")
        l.append(f"  mesure : {p['effet_txt']}, {p['n']} cas, {p['jours']} jours — {p['etat']}")
        for code, decision, texte in p["objections"]:
            if decision != "sans objet":
                l.append(f"  - {_nom_controle(code)} : {decision} ({texte})")
    return "\n".join(_plier(x) for x in l) + "\n"


# ------------------------------------------------------------------ reunion generale
def _jours_de_oui(code):
    return len({h.get("jour") for h in _lire_lignes(_chemin("historique.jsonl")) if code in (h.get("oui") or [])})


def auditer(ag, m, v, etat, M, J):
    """Les controles des auditeurs de la chance en reunion generale. Rend [(controle, decision, chiffre)] ;
    decision : 'tient', 'tombe', 'attend', 'prudence' (exigence renforcee, non bloquante) ou 'sans objet'."""
    out = []
    bloc = m["bloc_s"]
    nets = _centre(m)
    coupe = _coupe(m["periode"])
    val = [x for x in nets if x[0] >= coupe]
    p = K.p_permutation([x[1] for x in val], [x[0] // bloc for x in val], 2000, graine=ag["id"])
    if p is None:
        out.append(("permutations", "sans objet", "trop peu de journées"))
    else:
        out.append(("permutations", "tient" if p <= 0.05 else "tombe", f"{100 * p:.1f} % des tirages au sort font aussi bien"))
    seuil = etat["audit"].get("p_seuil_bonferroni")
    solide = seuil is not None and v.get("p_dec") is not None and v["p_dec"] <= seuil
    # Ne pas passer la correction la plus severe ne bloque pas : cela porte seulement la persistance exigee a
    # JOURS_PERSISTANCE_LIMITE jours (decision « prudence »), et c'est l'auditeur de la persistance qui tranche.
    out.append(("bonferroni", "tient" if solide else "prudence",
                "passe la correction la plus sévère" if solide else f"ne la passe pas : {JOURS_PERSISTANCE_LIMITE} jours de confirmation exigés au lieu de {JOURS_PERSISTANCE}"))
    besoin = JOURS_PERSISTANCE if solide else JOURS_PERSISTANCE_LIMITE
    vus = _jours_de_oui(ag["code"])
    out.append(("persistance", "tient" if vus >= besoin else "attend", f"« oui » vu sur {vus} jour(s) ; il en faut {besoin}"))
    if m.get("hasard"):
        reel = _moy([x[1] for x in nets])
        mieux, faits = 0, 0
        alea = MT.generateur(1000 + ag["id"])
        for _ in range(JUMEAUX):
            mj = MT.mesurer(ag, M, J, hasard=alea)
            vj = _moy([x[1] for x in _centre(mj)])
            if vj is not None:
                faits += 1
                mieux += vj >= reel
        pj = (mieux + 1.0) / (faits + 1.0)
        out.append(("jumeau_aleatoire", "tient" if pj <= 0.10 else "tombe", f"{mieux} jumeau(x) aléatoire(s) sur {faits} font aussi bien"))
    else:
        out.append(("jumeau_aleatoire", "sans objet", "pas d'achat à placer au hasard"))
    c = (lire_carnets() or {}).get(ag["code"])
    if not c or c.get("statut") in (None, CARNET_JEUNE):
        out.append(("carnet", "sans objet", f"carnet virtuel trop jeune ({(c or {}).get('n', 0)} cas nouveaux ; il en faut {CARNET_N_MIN} sur {CARNET_JOURS_MIN} jours)"))
    else:
        if c["statut"] != CARNET_CONTREDIT:
            out.append(("carnet", "tient", "carnet virtuel " + _texte_carnet(c)))
        elif _contredit_durable(c, etat.get("t") or time.time()):
            out.append(("carnet", "tombe", "carnet virtuel " + _texte_carnet(c)))
        else:
            out.append(("carnet", "attend", f"carnet virtuel contredit depuis moins de {CARNET_GRACE_J} jours : " + _texte_carnet(c)))
    itv = m.get("itv")
    if itv:
        ok = etat["audit"]["fraicheur"].get(str(itv), etat["audit"]["fraicheur"].get(itv, 0))
        frais = ok >= 0.8 * len(MT.PAIRES)
        out.append(("fraicheur", "tient" if frais else "attend", f"{ok} cryptos sur {len(MT.PAIRES)} ont des bougies à jour"))
    else:
        out.append(("fraicheur", "sans objet", "question sans bougies"))
    return out


def _suivre(par_code, M, J, now):
    """Auditeur du suivi : les propositions deja transmises sont rejugees sur les seuls cas arrives depuis."""
    suivi = _lire_json(_chemin("propositions_etat.json"), {}) or {}
    for code, s in suivi.items():
        ag = par_code.get(code)
        if not ag or s.get("statut") == "retirée":
            continue
        try:
            m = MT.mesurer(ag, M, J)
        except Exception:
            continue
        nouveaux = [x for x in _centre(m) if x[0] > s["t"]]
        r = _statut_carnet(nouveaux, m.get("bloc_s"))             # meme marge que les carnets (valable a chaque lecture)
        s.update({"n": r["n"], "jours": r["jours"], "effet": r["effet"], "maj": _date(now)})
        if r["statut"] == CARNET_CONTREDIT:
            s["statut"] = "retirée"
        elif r["statut"] == CARNET_CONFIRME:
            s["statut"] = "prouvée en observation"
        else:
            s["statut"] = "en observation"
    _ecrire_json(_chemin("propositions_etat.json"), suivi)
    return suivi


def reunion_generale(M=None, J=None, dire=None, maintenant=None):
    """La reunion generale : les propositions retenues par les familles passent devant les auditeurs de la chance ;
    le president en transmet au plus cinq par jour ; le secretaire ecrit le compte rendu."""
    etat = lire_verdicts()
    if not etat:
        if dire:
            dire("Aucun verdict pour l'instant : lancer d'abord « tour ».")
        return None
    now = time.time() if maintenant is None else maintenant
    if M is None:
        M = charger_marche()
    if J is None:
        J = MT.Journal.charger(RACINE)
    pv = _lire_json(_chemin("reunions.json"), None)
    if not pv or pv.get("tour") != etat["t"]:
        pv = reunion_familles(M, J, None, now)
    par_code = {a["code"]: a for a in MT.catalogue()}
    suivi = _suivre(par_code, M, J, now)
    examinees = []
    for f in MT.FAMILLES_REUNIES:
        for p in pv["familles"][f]["propositions"]:
            if p["etat"] != "retenue":
                continue
            ag, v = par_code[p["code"]], etat["verdicts"][p["code"]]
            try:
                controles = auditer(ag, MT.mesurer(ag, M, J), v, etat, M, J)
            except Exception as e:
                controles = [("calcul", "tombe", f"erreur de calcul en réunion : {type(e).__name__}")]
            if any(c[1] == "tombe" for c in controles):
                issue = "tombée"
            elif any(c[1] == "attend" for c in controles):
                issue = "en attente"
            else:
                issue = "retenue"
            examinees.append({"code": p["code"], "id": p["id"], "intitule": p["intitule"], "question": ag["question"],
                              "nature": p["nature"], "famille": f, "effet_txt": p["effet_txt"], "n": p["n"],
                              "jours": p["jours"], "p_val": p["p_val"], "controles": controles, "issue": issue})
    # le president : au plus PAR_JOUR_MAX transmissions nouvelles par jour, les plus solides d'abord
    nouvelles = 0
    for p in sorted((x for x in examinees if x["issue"] == "retenue"), key=lambda x: x["p_val"] or 1.0):
        if p["code"] in suivi:
            p["issue"] = "déjà transmise"
            continue
        if nouvelles >= PAR_JOUR_MAX:
            p["issue"] = "retenue, transmise un autre jour (plafond du jour atteint)"
            continue
        nouvelles += 1
        ag = par_code[p["code"]]
        fiche = {"ts": round(now), "date": _date(now, "%Y-%m-%d %H:%M"), "strategie": "agent_%04d" % ag["id"], "code": ag["code"],
                 "intitule": ag["intitule"], "question": ag["question"], "regle": ag["p"], "nature": ag["nature"],
                 "mesure": p["effet_txt"], "n": p["n"], "jours": p["jours"],
                 "droit_ouverture": False, "statut": "en observation — aucun droit d'ouvrir"}
        _ajouter(_chemin("propositions_labo.jsonl" if ag["nature"] == "entree" else "constats.jsonl"), fiche)
        suivi[p["code"]] = {"t": now, "date": fiche["date"], "id": ag["id"], "intitule": ag["intitule"], "nature": ag["nature"],
                            "statut": "en observation", "n": 0, "jours": 0, "effet": None}
        p["issue"] = "retenue et transmise"
    _ecrire_json(_chemin("propositions_etat.json"), suivi)
    generale = {"t": now, "date": _date(now), "tour": etat["t"], "examinees": examinees, "suivi": suivi,
                "retenues": [p["code"] for p in examinees if p["issue"].startswith(("retenue", "déjà"))]}
    _ecrire_json(_chemin("generale.json"), generale)
    _rafraichir_bureau()
    texte = rapport(ecrire=True, maintenant=now)
    if dire:
        dire(f"Réunion générale faite : {len(examinees)} proposition(s) examinée(s), {len(generale['retenues'])} retenue(s). Compte rendu écrit.")
    if os.environ.get("AGENTS_TELEGRAM") == "1":
        _telegram(texte)
    return generale


def _telegram(texte):
    """Envoi facultatif, par le module du bot. Une panne d'envoi ne gene rien."""
    try:
        from telegram_alerte import envoyer
        return bool(envoyer(texte[:3800]))
    except Exception:
        return False


# ------------------------------------------------------------------ bureau : les 40 verdicts des reunions
def _ajouter_bureau(etat):
    pv = _lire_json(_chemin("reunions.json"), None)
    generale = _lire_json(_chemin("generale.json"), None)
    etat["verdicts"].update(verdicts_bureau(etat, pv, generale))


def _rafraichir_bureau():
    etat = lire_verdicts()
    if etat:
        _ajouter_bureau(etat)
        _ecrire_json(_chemin("verdicts.json"), etat)


def verdicts_bureau(etat, pv, generale):
    """Chaque membre du bureau rend lui aussi un verdict, tire de son propre travail en reunion."""
    out = {}
    audit = etat["audit"]
    autres = {c: v for c, v in etat["verdicts"].items() if not c.startswith("bureau-")}
    objections = [(o, p) for f in (pv or {}).get("familles", {}).values() for p in f["propositions"] for o in p["objections"]]
    controles = [(c, p) for p in (generale or {}).get("examinees", []) for c in p["controles"]]

    def pose(ag, verdict, raison, n=0, effet_txt="—"):
        out[ag["code"]] = {"id": ag["id"], "verdict": verdict, "raison": raison, "n": n, "jours": 0, "effet": None,
                           "effet_txt": effet_txt, "brut": None, "effet_papier": None, "oui_papier": False, "p_dec": None,
                           "p_val": None, "eff_dec": None, "eff_val": None, "ecart_temoin": None, "unite": "", "avec_frais": False,
                           "detail": None, "actif": None, "erreur": None}

    def par_controle(ag, lignes, attente=False):
        vus = [x for x in lignes if x[0][0] == ag["p"]["controle"] and x[0][1] != "sans objet"]
        tombes = [x for x in vus if x[0][1] in ("tombe", "attend", "prudence")]
        if not vus:
            pose(ag, PAS_ASSEZ, "aucune proposition à examiner pour ce contrôle")
        elif tombes:
            pose(ag, NON, f"{len(tombes)} proposition(s) sur {len(vus)} {'en attente' if attente else 'tombée(s)'} sur ce contrôle", len(vus))
        else:
            pose(ag, OUI, f"les {len(vus)} proposition(s) examinée(s) ont tenu", len(vus))
    for ag in MT.catalogue():
        if ag["type"] != "bureau":
            continue
        role = ag["p"]["role"]
        if role == "president_general":
            if not generale:
                pose(ag, PAS_ASSEZ, "réunion générale pas encore tenue")
            else:
                n = len(generale["retenues"])
                pose(ag, OUI if n else NON, f"{n} proposition(s) retenue(s) sur {len(generale['examinees'])} examinée(s)", len(generale["examinees"]))
        elif role == "secretaire_general":
            if not generale:
                pose(ag, PAS_ASSEZ, "réunion générale pas encore tenue")
            else:
                complet = len(autres) == 1000 - MT.EFFECTIFS["bureau"] and pv and len(pv["familles"]) == len(MT.FAMILLES_REUNIES)
                pose(ag, OUI if complet else NON, f"{len(autres) + MT.EFFECTIFS['bureau']} verdicts, {len((pv or {}).get('familles', {}))} réunions de famille", len(autres))
        elif role == "president":
            f = (pv or {}).get("familles", {}).get(ag["p"]["reunion"])
            if f is None:
                pose(ag, PAS_ASSEZ, "réunion de famille pas encore tenue")
            else:
                pose(ag, OUI if f["retenues"] else NON, f"{len(f['propositions'])} proposition(s), {f['tombees']} tombée(s), {len(f['retenues'])} retenue(s)", len(f["propositions"]))
        elif role == "secretaire":
            f = ag["p"]["reunion"]
            rendus = sum(1 for c in autres if c.startswith(f + "-"))
            err = (audit.get("erreurs") or {}).get(f, 0)
            ok = rendus == MT.EFFECTIFS[f] and not err
            pose(ag, OUI if ok else NON, f"{rendus} verdicts rendus sur {MT.EFFECTIFS[f]}, {err} erreur(s) de calcul", rendus)
        elif role == "contradicteur":
            par_controle(ag, objections)
        else:
            c = ag["p"]["controle"]
            if c == "nombre_de_cas":
                k = audit["manque_cas"]
                pose(ag, NON if k else OUI, f"{k} agent(s) sur {audit['agents']} n'ont pas assez de cas : verdict « pas assez de preuves »", audit["agents"])
            elif c == "jours_distincts":
                k = audit["manque_jours"]
                pose(ag, NON if k else OUI, f"{k} agent(s) ont assez de cas mais sur trop peu de jours : verdict « pas assez de preuves »", audit["agents"])
            elif c == "benjamini_hochberg":
                if audit["testables"] < 20:
                    pose(ag, PAS_ASSEZ, f"seulement {audit['testables']} questions testables")
                else:
                    pose(ag, OUI if audit["decouverte"] else NON,
                         f"{audit['decouverte']} question(s) sur {audit['testables']} passent la correction en découverte", audit["testables"])
            elif c == "validation":
                if not audit["decouverte"]:
                    pose(ag, PAS_ASSEZ, "aucun résultat en découverte à confirmer")
                else:
                    ok = audit["validation"] * 2 >= audit["decouverte"]
                    pose(ag, OUI if ok else NON, f"{audit['validation']} résultat(s) confirmé(s) sur {audit['decouverte']} trouvé(s) en découverte", audit["decouverte"])
            elif c == "fraicheur":
                fr = audit.get("fraicheur") or {}
                total = sum(fr.values())
                if not total:
                    pose(ag, PAS_ASSEZ, "aucune bougie à jour")
                else:
                    plein = len(MT.PAIRES) * len(MT.INTERVALLES)
                    pose(ag, OUI if total == plein else NON, f"{total} séries de bougies à jour sur {plein}", plein)
            elif c == "suivi":
                s = [x for x in ((generale or {}).get("suivi") or {}).values() if (x.get("n") or 0) >= 20]
                if not s:
                    pose(ag, PAS_ASSEZ, "aucune proposition transmise n'a encore 20 cas nouveaux")
                else:
                    mal = [x for x in s if x.get("statut") == "retirée" or (x.get("effet") or 0) <= 0]
                    pose(ag, NON if mal else OUI, f"{len(mal)} proposition(s) suivie(s) sur {len(s)} ne tiennent pas sur les cas nouveaux", len(s))
            else:
                par_controle(ag, controles, attente=c in ("bonferroni", "persistance"))
    return out


# ------------------------------------------------------------------ compte rendu
# ------------------------------------------------------------------ les 70 veilleurs (agents n° 1001 a 1070)
def _veilleurs():
    """Le module des veilleurs, regle sur le meme dossier que les 1000 agents ; None s'il n'est pas installe."""
    if AV is None:
        return None
    AV.RACINE, AV.ETAT, AV.DOSSIER = RACINE, ETAT, os.path.join(ETAT, "veilleurs")
    return AV


def veille(dire=None, maintenant=None):
    """Un releve des veilleurs. Une panne de leur cote est notee et ne gene jamais les 1000 agents."""
    try:
        v = _veilleurs()
        return v.passage(dire=dire, maintenant=maintenant) if v else None
    except Exception as e:
        if dire:
            dire(f"Veilleurs : relevé impossible ({type(e).__name__}), les 1000 agents continuent.")
        return None


# ------------------------------------------------------------------ le classement quotidien de hausse_hebdo
def _hebdo():
    """Le module du classement quotidien (agents_mille_hebdo.py) ; None s'il n'est pas installe."""
    try:
        import agents_mille_hebdo
        return agents_mille_hebdo
    except Exception:
        return None


def _lignes_classement():
    try:
        H = _hebdo()
        return H.lignes_du_jour() if H is not None else []
    except Exception:
        return []


# ------------------------------------------------------------------ l'agent n° 1071 : l'argent du monde
def _argent():
    """Le module de l'agent n° 1071, regle sur le meme dossier que les 1000 agents ; None s'il n'est pas installe.
    C'est lui, et lui seul, qui lit ses sources publiques : rien de tout cela n'entre dans ce fichier."""
    try:
        import argent_monde
    except Exception:
        return None
    argent_monde.RACINE, argent_monde.ETAT, argent_monde.DOSSIER = RACINE, ETAT, os.path.join(ETAT, "argent_monde")
    return argent_monde


def argent(dire=None, maintenant=None):
    """Un releve de l'agent n° 1071. Une panne de son cote est notee et ne gene jamais les 1000 agents.
    AGENTS_ARGENT=0 le coupe."""
    if os.environ.get("AGENTS_ARGENT", "1") == "0":
        return None
    try:
        m = _argent()
        return m.passage(dire=dire, maintenant=maintenant) if m else None
    except Exception as e:
        if dire:
            dire(f"Agent n° 1071 (l'argent du monde) : relevé impossible ({type(e).__name__}), les 1000 agents continuent.")
        return None


def _lignes_argent(maintenant=None):
    try:
        m = _argent()
        return m.resume(maintenant) if m else []
    except Exception:
        return ["- Le relevé de l'agent n° 1071 ne se lit pas pour l'instant."]


def _lignes_veilleurs(maintenant=None):
    try:
        v = _veilleurs()
        return v.resume(maintenant) if v else []
    except Exception:
        return ["- Le relevé des veilleurs ne se lit pas pour l'instant."]


def _fr(texte):
    """Virgule francaise dans les nombres (1.60 devient 1,60)."""
    return re.sub(r"(?<=\d)\.(?=\d)", ",", texte)


def _plier(ligne, largeur=LARGEUR):
    ligne = _fr(ligne)
    if len(ligne) <= largeur:
        return ligne
    retrait = len(ligne) - len(ligne.lstrip(" "))
    suite = " " * (retrait + (2 if ligne.lstrip().startswith(("-", "n°")) else 0))
    return "\n".join(textwrap.wrap(ligne, largeur, subsequent_indent=suite, break_long_words=False))


def rapport(ecrire=False, maintenant=None):
    """Le compte rendu en francais simple, pour un ecran de telephone."""
    etat = lire_verdicts()
    if not etat:
        return "Pas encore de compte rendu : aucun tour n'a été fait (python3 agents_mille.py tour)."
    now = time.time() if maintenant is None else maintenant
    pv = _lire_json(_chemin("reunions.json"), None)
    generale = _lire_json(_chemin("generale.json"), None)
    par_code = {a["code"]: a for a in MT.catalogue()}
    V, audit = etat["verdicts"], etat["audit"]
    c = compter(V)
    fr = audit.get("fraicheur") or {}
    l = [f"LES 1000 AGENTS — compte rendu du {_date(now)} UTC",
         "Observation seule : aucun agent ne peut ouvrir de position ni bloquer le bot.", "",
         "EN BREF",
         f"- {len(V)} agents, un métier chacun. Dernier tour : {etat['date']} UTC.",
         f"- Oui : {c[OUI]}   Non : {c[NON]}   Pas assez de preuves : {c[PAS_ASSEZ]}",
         f"- Bougies Kraken à jour : {fr.get('60', fr.get(60, 0))} cryptos sur {len(MT.PAIRES)} (1 h), "
         f"{fr.get('240', fr.get(240, 0))} (4 h), {fr.get('1440', fr.get(1440, 0))} (1 jour).",
         f"- Frais retirés de chaque achat testé : {K.FRAIS_K_MARCHE:.2f} % aller-retour (tarif Kraken)."]
    jb = audit.get("journal_bot") or {}
    l.append(f"- Journal du bot lu (sans y toucher) : {jb.get('trades', 0)} trades fermés, {jb.get('vetos', 0)} refus jugés par le juge corrigé"
             + (f" ; {jb['vetos_anciens']} anciens jugements ignorés (faussés par la devise)." if jb.get("vetos_anciens") else "."))
    l += ["", "GARDE-FOU CONTRE LA CHANCE",
          f"- {audit['testables']} questions avaient assez de cas pour être jugées.",
          f"- {audit['decouverte']} ont passé la période de découverte après correction (Benjamini-Hochberg).",
          f"- {audit['validation']} ont été confirmées sur la période de validation : ce sont les « oui ».",
          f"- {audit['manque_cas'] + audit['manque_jours'] + audit['manque_calcul']} agents n'ont pas assez de cas ou de jours : ils ne se prononcent pas."]
    if audit.get("sans_avantage"):
        l.append(f"- {audit['sans_avantage']} idée(s) d'achat écartée(s) : elles gagnent, mais pas plus qu'un achat fait n'importe quand.")
    if audit.get("validation_papier"):
        l.append(f"- {audit['validation_papier']} idée(s) d'achat ne tiennent qu'avec les frais du bot à blanc ({K.FRAIS_PAPIER:.2f} %), pas avec ceux de Kraken : comptées « non ».")
    l += ["", "CE QUE LA RÉUNION GÉNÉRALE A RETENU"]
    if not generale:
        l.append("- Réunion générale pas encore tenue.")
    else:
        l.append(f"(réunion du {generale['date']} UTC)")
        ret = [p for p in generale["examinees"] if p["issue"].startswith(("retenue", "déjà"))]
        if not ret:
            l.append("- Rien pour l'instant : aucune proposition n'a traversé toutes les objections.")
        for p in ret:
            l.append(f"- n° {p['id']} {p['intitule']}")
            l.append(f"    {p['effet_txt']}, {p['n']} cas, {p['jours']} jours. {p['issue'].capitalize()}.")
            if V.get(p["code"], {}).get("detail"):
                l.append(f"    ({V[p['code']]['detail']})")
        att = [p for p in generale["examinees"] if p["issue"] == "en attente"]
        if att:
            l += ["", "EN ATTENTE DE CONFIRMATION"]
            for p in att[:5]:
                pourquoi = "; ".join(_nom_controle(k[0]) + " : " + k[2] for k in p["controles"] if k[1] == "attend")
                l.append(f"- n° {p['id']} {p['intitule']} ({p['effet_txt']}, {p['n']} cas)")
                l.append(f"    {pourquoi}")
            if len(att) > 5:
                l.append(f"- … et {len(att) - 5} autre(s).")
    tombees = []
    for f in MT.FAMILLES_REUNIES:
        for p in ((pv or {}).get("familles", {}).get(f, {}).get("propositions") or []):
            for o in p["objections"]:
                if o[1] == "tombe":
                    tombees.append((p, o))
                    break
    for p in (generale or {}).get("examinees", []):
        for o in p["controles"]:
            if o[1] == "tombe":
                tombees.append((p, o))
                break
    l += ["", "CE QUI EST TOMBÉ EN RÉUNION"]
    if not tombees:
        l.append("- Rien n'est tombé (ou aucune proposition n'a été faite).")
    for p, o in tombees[:6]:
        l.append(f"- n° {p['id']} {p['intitule']}")
        l.append(f"    {_nom_controle(o[0])} : {o[2]}")
    if len(tombees) > 6:
        l.append(f"- … et {len(tombees) - 6} autre(s) (détail : agents_mille_etat/reunions/).")
    l += ["", "PAR FAMILLE (oui / non / pas assez de preuves)"]
    for f, nom in MT.FAMILLES:
        cf = compter({k: v for k, v in V.items() if k.startswith(f + "-")})
        l.append(f"- {nom} ({MT.EFFECTIFS[f]}) : {cf[OUI]} / {cf[NON]} / {cf[PAS_ASSEZ]}")
    l += ["", "POINT SUIVI : LES STOPS DU BOT"]
    for quoi in ("part_stops", "distance_stops", "stops_serres", "stop_vs_autres"):
        ag = next(a for a in MT.catalogue() if a["type"] == "bot" and a["p"]["quoi"] == quoi)
        v = V[ag["code"]]
        l.append(f"- {ag['question']}")
        l.append(f"    {v['verdict'].upper()} — {v['detail'] or v['raison']}" + (f" ({v['n']} cas)" if v["n"] else ""))
    freq = [(a, V[a["code"]]) for a in MT.catalogue() if a["type"] == "hebdo" and a["p"].get("mode") == "touche" and a["code"] in V]
    if any(v["n"] for _, v in freq):
        l.append("- Sur les bougies Kraken, part des achats « hausse_hebdo » dont le stop large est touché avant la revente à "
                 "7 jours, selon sa distance (en fois l'écart habituel du prix sur un jour ; le bot en met 2) :")
        l.append("    " + " ; ".join(f"à {MT._pct(a['p']['v']['k'])} fois : {v['effet_txt'].replace(' des cas', '')}" for a, v in freq if v["n"]))
    actifs = [par_code[k]["intitule"].replace("Météo : ", "") for k, v in V.items() if k.startswith("meteo-") and v.get("actif")]
    l += ["", "MÉTÉO DU MARCHÉ AUJOURD'HUI", "- " + ("; ".join(actifs) if actifs else "aucun régime particulier relevé (ou bougies journalières absentes)") + "."]
    suivi = (generale or {}).get("suivi") or {}
    l += ["", "SUIVI DES PROPOSITIONS TRANSMISES",
          f"(seuils du laboratoire : {LABO_N_MIN} cas nouveaux sur {LABO_JOURS_MIN} jours ; aucune ne donne le droit d'ouvrir)"]
    if not suivi:
        l.append("- Aucune proposition transmise pour l'instant.")
    for code, s in list(suivi.items())[-10:]:
        eff = "—" if s.get("effet") is None else f"{s['effet']:+.2f}"
        l.append(f"- n° {s['id']} {s['intitule']} : {s['statut']} ; {s.get('n', 0)}/{LABO_N_MIN} cas nouveaux, {s.get('jours', 0)}/{LABO_JOURS_MIN} jours, effet {eff}")
    l += _lignes_carnets(par_code)
    l += _lignes_classement()
    l += _lignes_donnees(etat, now)
    l += _lignes_banc(now)
    veilleurs = _lignes_veilleurs(now)
    if veilleurs:
        l += ["", "CE QUE LES VEILLEURS SIGNALENT"] + veilleurs
    monde = _lignes_argent(now)
    if monde:
        l += ["", "L'ARGENT DU MONDE (agent n° 1071)"] + monde
    l += ["", "POUR ALLER PLUS LOIN",
          "- python3 agents_mille.py carnets : tous les carnets virtuels",
          "- python3 agents_mille.py classement : les candidats « hausse_hebdo » du jour, et ce que le bot a pris",
          "- python3 essai_papier.py : essayer dans le bot à blanc la règle d'un régleur de hausse_hebdo (toi seul le lances)",
          "- python3 agents_mille.py essai 920 : noter une demande d'essai (une simple note, le bot ne la lit pas)",
          "- python3 agents_mille.py liste : les familles et leurs métiers",
          "- python3 agents_mille.py agent 123 : la fiche d'un agent",
          "Rappel : ces mesures décrivent le passé. Elles ne promettent aucun gain."]
    texte = "\n".join(_plier(x) for x in l) + "\n"
    if ecrire:
        _ecrire(_chemin("rapport.txt"), texte)
        _ecrire(_chemin("rapports", f"rapport_{_jour(now)}.txt"), texte)
    return texte


# ------------------------------------------------------------------ commandes
def cmd_liste(args):
    cat = MT.catalogue()
    etat = lire_verdicts() or {"verdicts": {}}
    choix = (args[0].lower() if args else "")
    if choix in ("veilleurs", "veilleur") and _veilleurs():
        return _veilleurs().cmd_liste(args[1:])
    if not choix:
        print(f"{len(cat)} agents, un métier chacun, rangés en {len(MT.FAMILLES)} familles :")
        for f, nom in MT.FAMILLES:
            print(f"  {f:10s} {MT.EFFECTIFS[f]:4d}  {nom}")
        if _veilleurs():
            print("  veilleurs    70  Veilleurs du bot (n° 1001 à 1070)")
        print("Voir une famille : python3 agents_mille.py liste crypto")
        print("Voir les 1000    : python3 agents_mille.py liste tout")
        return 0
    if choix != "tout" and choix not in MT.NOM_FAMILLE:
        print("Famille inconnue. Familles : " + ", ".join(f for f, _ in MT.FAMILLES))
        return 1
    for a in cat:
        if choix in ("tout", a["famille"]):
            v = etat["verdicts"].get(a["code"])
            print(f"{a['id']:4d} {a['intitule']}" + (f" — {v['verdict']}" if v else ""))
    return 0


def _tri_carnets(carnets):
    """Les carnets qui ont le plus a dire d'abord : contredits, confirmes, en cours, puis les plus fournis."""
    ordre = {CARNET_CONTREDIT: 0, CARNET_CONFIRME: 1, CARNET_COURS: 2, CARNET_JEUNE: 3}
    return sorted(carnets.items(), key=lambda kv: (ordre.get(kv[1].get("statut"), 3), -(kv[1].get("n") or 0), kv[1].get("id") or 0))


def _nom_carnet(code, c, par_code):
    ag = par_code.get(code)
    return f"n° {ag['id']} {ag['intitule']}" if ag else f"n° {c.get('id', '?')} (métier remplacé)"


def _lignes_carnets(par_code, maximum=8):
    tous = lire_carnets()
    l = ["", "CARNETS VIRTUELS DES « OUI »",
         f"(chaque « oui » est rejoué sur les seuls cas arrivés après lui ; il en faut {CARNET_N_MIN} sur {CARNET_JOURS_MIN} jours pour parler ; "
         "la marge tient compte d'une lecture à chaque tour ; aucun ordre n'est passé)"]
    if not tous:
        return l + ["- Aucun carnet ouvert pour l'instant."]
    for titre, carnets in ((None, {k: c for k, c in tous.items() if c.get("genre") != "presque"}),
                           ("CARNETS DES « PRESQUE OUI »", {k: c for k, c in tous.items() if c.get("genre") == "presque"})):
        if titre:
            l += ["", titre,
                  f"(règles d'achat qui gagnent frais déduits sur les deux périodes mais que le garde-fou refuse ; au plus {PRESQUE_MAX} à la fois, "
                  f"marge plus sévère, fermés s'ils sont contredits plus de {CARNET_GRACE_J} jours)"]
            if not carnets:
                l.append("- Aucun pour l'instant.")
                continue
        par = {}
        for c in carnets.values():
            par[c.get("statut", CARNET_JEUNE)] = par.get(c.get("statut", CARNET_JEUNE), 0) + 1
        l.append(f"- {len(carnets)} carnets ouverts : {par.get(CARNET_CONFIRME, 0)} confirmé(s), {par.get(CARNET_COURS, 0)} en cours, "
                 f"{par.get(CARNET_CONTREDIT, 0)} contredit(s), {par.get(CARNET_JEUNE, 0)} trop jeune(s)."
                 + ("" if titre else f" {sum(1 for c in carnets.values() if not c.get('oui'))} ne sont plus « oui » aujourd'hui."))
        parlants = [(k, c) for k, c in _tri_carnets(carnets) if c.get("statut") != CARNET_JEUNE]
        for code, c in parlants[:maximum]:
            l.append("- " + _nom_carnet(code, c, par_code))
            l.append("    " + _texte_carnet(c))
        if len(parlants) > maximum:
            l.append(f"- … et {len(parlants) - maximum} autre(s) : python3 agents_mille.py carnets")
    fermes = lire_carnets_fermes()
    if fermes:
        l.append(f"- {len(fermes)} carnet(s) rangé(s) (métier remplacé ou « presque oui » contredit) : python3 agents_mille.py carnets fermes")
    return l


BANC_JOURS_MIN = 5            # en dessous, pas de marge sur le banc d'entrainement : « trop tôt »


def _lignes_banc(now):
    """Le banc d'entrainement du bot (une position virtuelle toutes les 2 minutes, sans argent, ecrite par le bot dans
    banc_essai_eval.jsonl) juge avec les calculs des agents : moyenne et marge PAR JOUR, signaux bruts contre temoin
    (achat sans raison). Lecture seule de deux fichiers du dossier du bot ; aucune ligne si le banc n'a jamais tourne."""
    d = _lire_json(os.path.join(RACINE, "banc_essai_etat.json"), None)
    if not isinstance(d, dict):
        return []
    evs = []
    try:
        with open(os.path.join(RACINE, "banc_essai_eval.jsonl"), encoding="utf-8") as f:
            for ligne in f.readlines()[-60000:]:
                try:
                    e = json.loads(ligne)
                    if isinstance(e, dict) and e.get("net_papier") is not None:
                        evs.append((float(e["ts"]), float(e["ts_fin"]), str(e.get("genre")), str(e.get("strategie")),
                                    float(e["net_papier"]), float(e["net_kraken"])))
                except Exception:
                    continue
    except Exception:
        pass
    ouvertes = len(d.get("ouvertes") or [])
    l = ["", "BANC D'ENTRAÎNEMENT DU BOT (positions virtuelles, sans argent)",
         f"- {ouvertes} ouverte(s) en ce moment, {int(d.get('total_ouvertes') or 0)} depuis le début, {len(evs)} soldée(s) gardée(s) "
         f"dont {sum(1 for e in evs if now - e[1] < 86400)} en 24 h."]
    if not evs:
        return l + ["- Aucune position soldée pour l'instant."]

    def ligne(nom, cas):
        net = [e[4] for e in cas]
        m, se, k = K.moyenne_grappes(net, [int(e[0] // 86400) for e in cas])
        if se is None or k < BANC_JOURS_MIN:
            avis = f"trop tôt ({k} jour(s), il en faut {BANC_JOURS_MIN})"
        elif m - 2 * se > 0:
            avis = "gagne, marge comprise"
        elif m + 2 * se < 0:
            avis = "perd, marge comprise"
        else:
            avis = "ne se distingue pas de zéro"
        return (f"- {nom} : {len(cas)} cas sur {k} j, {sum(1 for x in net if x > 0) / len(net) * 100:.0f} % gagnants, "
                f"net bot à blanc {m:+.2f} %, net Kraken {sum(e[5] for e in cas) / len(cas):+.2f} % ; {avis}")

    temoins = [e for e in evs if e[2] == "temoin"]
    signaux = [e for e in evs if e[2] == "signal"]
    if temoins:
        l.append(ligne("témoin (achat sans raison)", temoins))
    if signaux:
        l.append(ligne("signaux bruts (avant tout filtre)", signaux))
    par = {}
    for e in signaux:
        par.setdefault(e[3], []).append(e)
    for nom, cas in sorted(par.items(), key=lambda x: -len(x[1]))[:6]:
        l.append(ligne("  " + nom, cas))
    jours = {}
    for e in temoins + signaux:
        jours.setdefault(int(e[0] // 86400), {"temoin": [], "signal": []})[e[2]].append(e[4])
    ecarts = [sum(j["signal"]) / len(j["signal"]) - sum(j["temoin"]) / len(j["temoin"]) for j in jours.values() if j["signal"] and j["temoin"]]
    if ecarts:
        k = len(ecarts)
        m = sum(ecarts) / k
        if k < BANC_JOURS_MIN:
            avis = f"trop tôt pour le dire ({k} jour(s), il en faut {BANC_JOURS_MIN})"
        else:
            marge = 2 * (sum((x - m) ** 2 for x in ecarts) / (k - 1)) ** 0.5 / k ** 0.5
            avis = ("les signaux font mieux que le témoin, marge comprise" if m - marge > 0 else
                    "les signaux font moins bien que le témoin, marge comprise" if m + marge < 0 else
                    "les signaux ne se distinguent pas du témoin")
        l.append(f"- Signaux contre témoin : écart moyen {m:+.2f} % par position sur {k} jour(s) communs ; {avis}.")
    l.append("- Ces positions sont virtuelles : elles ne donnent aucun droit d'ouvrir et ne promettent aucun gain.")
    return l


def _lignes_donnees(etat, now):
    """Ce que les releves du 13/12 ont rapporte : ecart achat-vente, contrats a terme, univers large, memoire."""
    D = _donnees()
    l = ["", "DONNÉES RELEVÉES EN PLUS DES BOUGIES"]
    if D is None:
        return l + ["- Module des relevés absent : les agents qui en dépendent ne se prononcent pas."]
    try:
        e = D.ecarts_habituels(maintenant=now)
        if e:
            tri = sorted(e.items(), key=lambda x: -x[1])
            med = sorted(e.values())[len(e) // 2]
            l.append(f"- Écart achat-vente (médiane sur 7 jours, {len(e)} cryptos) : {med:.2f} % au milieu ; les plus larges : "
                     + ", ".join(f"{MT.NOMS.get(k, k)} {x:.2f} %" for k, x in tri[:3]) + ". Le contradicteur des frais le retire.")
        else:
            l.append("- Écart achat-vente : pas encore assez de relevés (il en faut 6 par crypto).")
        E = D.lire_externes()
        l.append("- Contrat à terme Bitcoin (Kraken Futures) : "
                 + (f"positions ouvertes sur {len(E['oi'])} jours" if E["oi"] else "positions ouvertes pas encore relevées")
                 + " ; " + (f"financement sur {len(E['fin']) // 24} jours." if E["fin"] else "financement pas encore relevé."))
        index = D.lire_index()
        if index:
            vivantes = sum(1 for x in index.values() if now - int(x.get("t") or 0) <= 3 * 86400)
            l.append(f"- Univers large : {len(index)} cryptos de Kraken gardées (dont les retirées de la cote), {vivantes} avec une bougie de moins de 3 jours.")
        else:
            l.append("- Univers large : pas encore posé (python3 agents_mille_donnees.py poser).")
    except Exception:
        l.append("- Relevés illisibles pour l'instant.")
    m = (etat.get("audit") or {}).get("memoire")
    if m:
        l.append(f"- Dernier tour : {m.get('calcules', 0)} agents recalculés, {m.get('repris', 0)} repris tels quels (rien de neuf dans ce qu'ils lisent).")
    essais = _lire_lignes(_chemin("essais_demandes.jsonl"))
    if essais:
        l.append("- Essais demandés (notés, pas encore exécutés par le bot à blanc) : " + ", ".join(f"n° {x.get('id')}" for x in essais[-8:]) + ".")
    return l


def cmd_carnets(args=()):
    carnets = lire_carnets()
    par_code = {a["code"]: a for a in MT.catalogue()}
    if "fermes" in args:
        fermes = lire_carnets_fermes()
        l = [f"CARNETS RANGÉS — {len(fermes)}"]
        for c in fermes[-40:]:
            l.append(_nom_carnet(c.get("code"), c, par_code) + f" — rangé le {str(c.get('date_fermeture'))[:10]} : {c.get('raison')}")
            l.append("    " + _texte_carnet(c))
        print("\n".join(_plier(x) for x in l))
        return 0
    if not carnets:
        print("Aucun carnet virtuel pour l'instant : ils sont ouverts au premier tour qui suit la mise à jour.")
        return 0
    tout = "tout" in args
    presque = sum(1 for c in carnets.values() if c.get("genre") == "presque")
    l = [f"CARNETS VIRTUELS — {len(carnets) - presque} carnets de « oui », {presque} de « presque oui »",
         "Chaque carnet ne compte que les cas commencés après son ouverture, frais Kraken retirés. Aucun ordre n'est passé. "
         "« confirmé » et « contredit » tiennent compte du fait que le carnet est relu à chaque tour.", ""]
    montres = 0
    for genre, titre in (("oui", "« OUI »"), ("presque", "« PRESQUE OUI » (gagnent frais déduits, refusés par le garde-fou)")):
        lot = {k: c for k, c in carnets.items() if (c.get("genre") == "presque") == (genre == "presque")}
        if not lot:
            continue
        l.append(titre)
        for code, c in _tri_carnets(lot):
            if not tout and not c.get("n"):
                continue
            montres += 1
            l.append(_nom_carnet(code, c, par_code) + ("" if c.get("oui") or genre == "presque" else " (n'est plus « oui »)"))
            l.append("    " + _texte_carnet(c))
    if not tout and montres < len(carnets):
        l.append(f"{len(carnets) - montres} carnet(s) sans cas nouveau ne sont pas montrés (python3 agents_mille.py carnets tout).")
    if lire_carnets_fermes():
        l.append(f"{len(lire_carnets_fermes())} carnet(s) rangé(s) : python3 agents_mille.py carnets fermes")
    l.append("Rappel : un carnet décrit ce qui est arrivé depuis son ouverture. Il ne promet aucun gain.")
    print("\n".join(_plier(x) for x in l))
    return 0


def cmd_essai(args):
    """Note une demande d'essai d'une regle par le bot a blanc. Rien d'autre : le bot ne lit pas ce fichier."""
    try:
        ag = MT.catalogue()[int(args[0]) - 1]
        if int(args[0]) < 1 or ag["type"] == "bureau":
            raise ValueError
    except Exception:
        print("Donner le numéro d'un agent : python3 agents_mille.py essai 920")
        return 1
    v = (lire_verdicts() or {"verdicts": {}})["verdicts"].get(ag["code"]) or {}
    c = (lire_carnets() or {}).get(ag["code"])
    now = time.time()
    _ajouter(_chemin("essais_demandes.jsonl"), {"ts": round(now), "date": _date(now, "%Y-%m-%d %H:%M"), "id": ag["id"], "code": ag["code"],
                                                "intitule": ag["intitule"], "question": ag["question"], "regle": ag["p"],
                                                "verdict": v.get("verdict"), "carnet": (c or {}).get("statut"), "droit_ouverture": False})
    l = [f"Essai demandé pour l'agent n° {ag['id']} — {ag['intitule']}", f"Question : {ag['question']}",
         f"Verdict du dernier tour : {(v.get('verdict') or 'pas encore de tour').upper()}" + (f" ({v['raison']})" if v.get("raison") else ""),
         "Carnet virtuel : " + (_texte_carnet(c) if c else "aucun (il s'ouvre quand l'agent dit « oui » ou « presque oui »)"),
         "La demande est notée dans agents_mille_etat/essais_demandes.jsonl et rappelée dans le compte rendu.",
         "À savoir : c'est une simple note, le bot à blanc ne lit pas ce fichier. Aucune position n'est ouverte, aucune sécurité "
         "n'est contournée."]
    if _essayable(ag):
        l.append(f"Pour un vrai essai de cette règle dans le bot à blanc : python3 essai_papier.py lancer {ag['id']}")
    elif ag["type"] == "hebdo":
        l.append("Cette règle-ci ne peut pas être essayée dans le bot à blanc ; la raison : python3 essai_papier.py lancer "
                 f"{ag['id']} (rien n'est lancé)")
    print("\n".join(_plier(x) for x in l))
    return 0


def cmd_agent(args):
    if args and str(args[0]).isdigit() and int(args[0]) > 1000 and _veilleurs():
        return _veilleurs().cmd_agent(args)
    try:
        if int(args[0]) < 1:
            raise ValueError
        ag = MT.catalogue()[int(args[0]) - 1]
    except Exception:
        print("Donner un numéro d'agent entre 1 et 1000 : python3 agents_mille.py agent 123")
        return 1
    v = (lire_verdicts() or {"verdicts": {}})["verdicts"].get(ag["code"])
    l = [f"Agent n° {ag['id']} — {ag['intitule']}", f"Famille : {MT.NOM_FAMILLE[ag['famille']]}", f"Question : {ag['question']}"]
    if not v:
        l.append("Verdict : pas encore de tour.")
    else:
        l.append(f"Verdict : {v['verdict'].upper()} ({v['raison']})")
        filtre = ag["type"] == "bot" and ag["p"].get("quoi") == "filtre"
        if v["n"]:
            mesure = _fmt_effet(v) if filtre and v.get("unite") == "R" else v["effet_txt"]
            l.append(f"Mesure : {mesure}, {v['n']} cas, {v['jours']} jours différents.")
        if filtre:
            l.append("Lecture : OUI = ce filtre a évité des pertes ; NON = ce n'est pas prouvé, ou ses refus auraient gagné. "
                     "1 R = la somme risquée sur un trade (la distance du stop). "
                     "Seuls les jugements du juge corrigé le 6/12/2026 sont comptés.")
        if v.get("avec_frais") and v.get("effet_papier") is not None and v.get("brut") is not None:
            l.append(f"  avant frais {v['brut']:+.2f} % ; avec les frais du bot à blanc {v['effet_papier']:+.2f} % ; avec ceux de Kraken {v['effet']:+.2f} %")
        if v.get("oui_papier"):
            l.append("  tient avec les frais du bot à blanc, pas avec ceux de Kraken.")
        if v.get("detail") and v["n"]:
            l.append(f"  {v['detail']}")
        if v.get("actif") is not None:
            l.append(f"  régime présent aujourd'hui : {'oui' if v['actif'] else 'non'}")
    c = (lire_carnets() or {}).get(ag["code"])
    if c:
        l.append("Carnet virtuel : " + _texte_carnet(c))
        for t, x, quoi in c.get("derniers") or []:
            l.append(f"  {_date(t)} UTC {quoi} : {x:+.2f}")
    print("\n".join(_plier(x) for x in l))
    return 0


def cmd_etat():
    etat = lire_verdicts()
    b = _lire_json(_chemin("boucle.json"), {}) or {}
    print("LES 1000 AGENTS — état")
    print(f"Dossier : {ETAT}")
    if not etat:
        print("Aucun tour fait pour l'instant (python3 agents_mille.py tour).")
        return 0
    c = compter(etat["verdicts"])
    print(f"Dernier tour : {etat['date']} UTC, {etat['duree_s']:.0f} s de calcul.")
    print(f"Verdicts : {c[OUI]} oui, {c[NON]} non, {c[PAS_ASSEZ]} pas assez de preuves ({len(etat['verdicts'])} agents).")
    for nom, f in (("Réunions de famille", "reunions.json"), ("Réunion générale", "generale.json")):
        d = _lire_json(_chemin(f), None)
        print(f"{nom} : {d['date'] + ' UTC' if d else 'pas encore tenues'}")
    if b:
        print(f"Service : dernier passage {b.get('date', '?')} UTC ; {b.get('requetes', 0)} demandes à Kraken au dernier tour"
              + (f" ; note : {b['note']}" if b.get("note") else ""))
    try:
        if _veilleurs():
            print(_veilleurs().ligne_etat())
    except Exception:
        print("Veilleurs : état illisible pour l'instant.")
    try:
        if _argent():
            print(_fr(_argent().ligne_etat()))
    except Exception:
        print("Agent n° 1071 : état illisible pour l'instant.")
    taille = 0
    for base, _, fichiers in os.walk(ETAT):
        taille += sum(os.path.getsize(os.path.join(base, f)) for f in fichiers)
    print(_fr(f"Place prise sur le disque : {taille / 1e6:.1f} Mo.") + f" Telegram : {'activé' if os.environ.get('AGENTS_TELEGRAM') == '1' else 'coupé'}.")
    return 0


def cmd_tour(dire=print):
    b = maj_bougies()
    dire(f"Bougies : {b['mises_a_jour']} séries mises à jour, {b['a_jour']} déjà à jour, {b['requetes']} demandes à Kraken"
         + (f". {b['arret']}" if b["arret"] else "."))
    D = _donnees()
    if D is not None and os.environ.get("AGENTS_RELEVES", "1") != "0":
        try:
            D.relever(dire=dire)                 # ecart achat-vente, contrats a terme, 40 cryptos de l'univers large
        except Exception as e:
            dire(f"Relevés reportés ({type(e).__name__}).")
    etat = tour(dire=dire)
    return etat, b


def boucle():
    """Le service : un tour par heure, les reunions de famille toutes les 4 heures, la generale une fois par jour.
    Une erreur est notee et la boucle continue ; une seule boucle a la fois."""
    import fcntl
    os.makedirs(ETAT, exist_ok=True)
    verrou = open(_dans_etat(_chemin("verrou")), "w")
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Une autre boucle des 1000 agents tourne déjà : arrêt.")
        return 1
    try:
        os.nice(19)
    except Exception:
        pass
    print(f"Les 1000 agents : service démarré (tour toutes les {TOUR_MIN:.0f} min, observation seule).", flush=True)
    b = _lire_json(_chemin("boucle.json"), {}) or {}
    while True:
        now = time.time()
        try:
            if now - float(b.get("tour") or 0) >= TOUR_MIN * 60:
                _, maj = cmd_tour(dire=lambda x: print(x, flush=True))
                b.update({"tour": now, "date": _date(now), "requetes": maj["requetes"], "note": maj["arret"]})
                _ecrire_json(_chemin("boucle.json"), b)
                veille(dire=lambda x: print(x, flush=True))
                argent(dire=lambda x: print(x, flush=True))
                if now - float(b.get("reunion") or 0) >= REUNION_H * 3600:
                    reunion_familles(dire=lambda x: print(x, flush=True))
                    b["reunion"] = now
                jour = _jour(now)
                if b.get("generale") != jour and time.gmtime(now).tm_hour >= GENERALE_HEURE_UTC:
                    reunion_generale(dire=lambda x: print(x, flush=True))
                    b["generale"] = jour
                _ecrire_json(_chemin("boucle.json"), b)
        except Exception as e:
            print(f"Erreur pendant le passage ({type(e).__name__}: {e}) : nouvel essai dans 10 minutes.", flush=True)
            b["tour"] = now - TOUR_MIN * 60 + 600
        time.sleep(30)


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cmd = argv[1] if len(argv) > 1 else "etat"
    if cmd == "liste":
        return cmd_liste(argv[2:])
    if cmd == "agent":
        return cmd_agent(argv[2:])
    if cmd == "etat":
        return cmd_etat()
    if cmd == "tour":
        cmd_tour()
        return 0
    if cmd == "reunion":
        reunion_familles(dire=print)
        return 0
    if cmd == "generale":
        reunion_generale(dire=print)
        return 0
    if cmd == "carnets":
        return cmd_carnets(argv[2:])
    if cmd == "essai":
        return cmd_essai(argv[2:])
    if cmd == "classement":
        H = _hebdo()
        if not H:
            print("Le classement n'est pas installé ici (agents_mille_hebdo.py manque).")
            return 1
        return H.cmd()
    if cmd == "rapport":
        chemin = _chemin("rapport.txt")
        if os.path.isfile(chemin) and "--frais" not in argv:
            with open(chemin, encoding="utf-8") as f:
                print(f.read(), end="")
        else:
            print(rapport(), end="")
        return 0
    if cmd == "boucle":
        return boucle()
    if cmd in ("veille", "vu"):
        v = _veilleurs()
        if not v:
            print("Les veilleurs ne sont pas installés ici (agents_veille.py manque).")
            return 1
        return v.cmd_veille() if cmd == "veille" else v.cmd_vu(argv[2:])
    if cmd == "argent":
        m = _argent()
        if not m:
            print("L'agent n° 1071 n'est pas installé ici (argent_monde.py manque).")
            return 1
        return m.main(["argent_monde.py"] + (argv[2:] or ["rapport"]))
    print("Commandes : etat, liste [famille|tout|veilleurs], agent N, carnets [tout|fermes], essai N, classement, tour, reunion, generale, rapport, boucle, veille, vu N, argent [passage|etat]")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
