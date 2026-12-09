#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agents_veille.py — le passage, les reunions et le compte rendu des 70 veilleurs (agents n° 1001 a 1070), 9/12/2026.

Les 1000 premiers agents testent des idees de trade sur les bougies. Les 70 veilleurs, eux, surveillent le bot lui-meme :
chacun lit UNE chose (un fichier, un service, un filtre, un module) et rend l'un de trois verdicts,
« rien a signaler », « a regarder » ou « donnee introuvable », avec un chiffre (voir agents_veille_metiers.py).

A chaque passage (une fois par heure, lance par agents_mille.py) :
  1. chaque veilleur fait son releve ; une erreur de lecture ne casse rien, elle est notee ;
  2. reunion de chaque groupe : qui a quelque chose a dire, et les veilleurs qui disent la meme chose sont rapproches ;
  3. reunion generale : les sujets partages par plusieurs metiers, ce qui est nouveau, ce qui est rentre dans l'ordre ;
  4. un compte rendu en francais simple est ecrit pour l'ecran du telephone.

Regles : OBSERVATION SEULE. Ce module n'importe aucun fichier du bot, n'appelle aucun site, n'ecrit que dans
agents_mille_etat/veilleurs/, et n'affiche jamais la valeur d'une cle ou d'un jeton.

Commandes (depuis ~/agent-ia) :
  python3 agents_veille.py passage      faire un releve tout de suite et afficher le compte rendu
  python3 agents_veille.py rapport      relire le dernier compte rendu
  python3 agents_veille.py liste        les 70 metiers et leur dernier verdict
  python3 agents_veille.py agent 1056   la fiche d'un veilleur
  python3 agents_veille.py vu 1056      « j'ai vu » : ce point n'est plus mis en avant tant qu'il dure
  python3 agents_veille.py vu           la liste des points mis de cote ; « vu -1056 » pour le remettre en avant
"""
import json
import os
import re
import sys
import textwrap
import time

sys.dont_write_bytecode = True     # aucun fichier .pyc ecrit dans le dossier du bot

import agents_veille_metiers as VM  # noqa: E402

RAS, VOIR, ABSENT = VM.RAS, VM.VOIR, VM.ABSENT
RACINE = os.environ.get("AGENTS_RACINE") or os.path.dirname(os.path.abspath(__file__))
ETAT = os.environ.get("AGENTS_ETAT") or os.path.join(RACINE, "agents_mille_etat")
DOSSIER = os.path.join(ETAT, "veilleurs")
LARGEUR = 58
PHRASE_MAX = 600


# ------------------------------------------------------------------ fichiers (uniquement dans le dossier des veilleurs)
def _dans(chemin):
    reel, base = os.path.realpath(chemin), os.path.realpath(DOSSIER)
    if not (reel == base or reel.startswith(base + os.sep)):
        raise RuntimeError("ecriture refusee hors du dossier des veilleurs : " + str(chemin))
    return chemin


def _chemin(*parts):
    return os.path.join(DOSSIER, *parts)


def _ecrire(chemin, texte):
    _dans(chemin)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    tmp = f"{chemin}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(tmp, chemin)


def _ecrire_json(chemin, objet):
    _ecrire(chemin, json.dumps(objet, ensure_ascii=False, separators=(",", ":")))


def _ajouter(chemin, objet, garder=1500):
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


def _date(t=None, fmt="%d/%m %H:%M"):
    return time.strftime(fmt, time.gmtime(time.time() if t is None else t))


def _fr(texte):
    """Virgule francaise dans les nombres (1.60 devient 1,60)."""
    return re.sub(r"(?<=\d)\.(?=\d)", ",", texte)


_UNITE = re.compile(r"(?<=\d) (?=(?:j|h|min|s|%|€|R|Mo|Ko|Go|fois|BTC)(?![\w]))")


def _plier(ligne, largeur=LARGEUR):
    ligne = _UNITE.sub("\u00a0", _fr(ligne))      # un nombre et son unite ne sont jamais separes par un retour a la ligne
    if len(ligne) <= largeur:
        return ligne
    retrait = len(ligne) - len(ligne.lstrip(" "))
    suite = " " * (retrait + (2 if ligne.lstrip().startswith(("-", "n°")) else 0))
    return "\n".join(textwrap.wrap(ligne, largeur, subsequent_indent=suite, break_long_words=False))


def lire_verdicts():
    d = _lire_json(_chemin("verdicts.json"), None)
    return d if isinstance(d, dict) and isinstance(d.get("verdicts"), dict) else None


def _vus():
    d = _lire_json(_chemin("vus.json"), {})
    return d if isinstance(d, dict) else {}


# ------------------------------------------------------------------ le passage
def _releve(v, m):
    """Le verdict d'un veilleur, toujours sous la meme forme. Une erreur devient « donnee introuvable », et elle est notee."""
    erreur = None
    try:
        r = v["fn"](m)
        niveau, phrase = r[0], r[1]
        sujet = r[2] if len(r) > 2 else None
        if niveau not in (RAS, VOIR, ABSENT):
            raise ValueError("verdict inconnu")
    except Exception as e:
        ligne = getattr(getattr(e, "__traceback__", None), "tb_lineno", 0)
        tb = getattr(e, "__traceback__", None)
        while tb is not None:
            ligne, tb = tb.tb_lineno, tb.tb_next
        erreur = VM.propre(f"{type(e).__name__} ligne {ligne} : {e}")[:200]
        niveau, phrase, sujet = ABSENT, "lecture impossible : la donnée n'a pas la forme attendue", None
    phrase = VM.propre(" ".join(str(phrase).split()))
    if len(phrase) > PHRASE_MAX:
        phrase = phrase[:PHRASE_MAX - 1].rstrip() + "…"
    return {"id": v["id"], "groupe": v["groupe"], "metier": v["metier"], "question": v["question"], "niveau": niveau,
            "phrase": phrase, "sujet": sujet if sujet in VM.SUJETS else None, "erreur": erreur}


def passage(dire=None, maintenant=None, monde=None):
    """Un releve des 70 veilleurs, leurs reunions, et le compte rendu. Rend l'etat ecrit dans verdicts.json."""
    debut = time.time()
    now = maintenant if maintenant is not None else (monde.now if monde is not None else debut)
    memo = _lire_json(_chemin("memoire.json"), {})
    memo = memo if isinstance(memo, dict) else {}
    avant = (lire_verdicts() or {}).get("verdicts") or {}
    vus = _vus()
    m = monde if monde is not None else VM.Monde(RACINE, ETAT, maintenant=now, memo=memo)
    m.memo = memo
    depuis = memo.get("depuis") if isinstance(memo.get("depuis"), dict) else {}
    V = {}
    for v in VM.catalogue():
        r = _releve(v, m)
        cle = str(v["id"])
        if r["niveau"] == VOIR:
            depuis[cle] = depuis.get(cle) or now
            r["depuis"] = depuis[cle]
        else:
            depuis.pop(cle, None)
            r["depuis"] = None
        r["vu"] = bool(r["niveau"] == VOIR and cle in vus)
        m.resultats[v["id"]] = r
        V[cle] = r
    # un point mis de cote redevient visible des qu'il est rentre dans l'ordre puis revenu
    for cle in [k for k in vus if V.get(k, {}).get("niveau") != VOIR]:
        vus.pop(cle, None)
    nouveaux = sorted(int(k) for k, r in V.items() if r["niveau"] == VOIR and avant.get(k, {}).get("niveau") != VOIR) if avant else []
    resolus = sorted(int(k) for k, r in V.items() if r["niveau"] != VOIR and avant.get(k, {}).get("niveau") == VOIR)
    compte = {n: sum(1 for r in V.values() if r["niveau"] == n) for n in (RAS, VOIR, ABSENT)}
    memo["depuis"] = depuis
    memo["duree_s"] = round(time.time() - debut, 2)
    etat = {"t": now, "date": _date(now), "duree_s": memo["duree_s"], "compte": compte, "verdicts": V,
            "nouveaux": nouveaux, "resolus": resolus, "premier": not avant}
    etat["groupes"] = reunions_groupes(V)
    etat["generale"] = reunion_generale(V, nouveaux, resolus, now)
    _ecrire_json(_chemin("verdicts.json"), etat)
    _ecrire_json(_chemin("memoire.json"), memo)
    _ecrire_json(_chemin("vus.json"), vus)
    _ajouter(_chemin("historique.jsonl"), {"t": round(now), "jour": _date(now, "%Y-%m-%d"),
                                           "voir": sorted(int(k) for k, r in V.items() if r["niveau"] == VOIR),
                                           "absent": sorted(int(k) for k, r in V.items() if r["niveau"] == ABSENT)})
    _ecrire(_chemin("rapport.txt"), rapport(etat, now))
    if dire:
        dire(f"Veilleurs : {compte[VOIR]} à regarder, {compte[RAS]} rien à signaler, {compte[ABSENT]} donnée introuvable"
             + (f" ; nouveau : n° {VM.liste(nouveaux, 6)}" if nouveaux else "") + ".")
    return etat


# ------------------------------------------------------------------ reunions
def reunions_groupes(V):
    """Reunion de chaque groupe : son decompte, qui a quelque chose a dire, et qui dit la meme chose."""
    out = {}
    for g, nom in VM.GROUPES:
        membres = [r for r in V.values() if r["groupe"] == g]
        voir = sorted((r for r in membres if r["niveau"] == VOIR), key=lambda r: r["id"])
        memes = {}
        for r in voir:
            if r["sujet"]:
                memes.setdefault(r["sujet"], []).append(r["id"])
        out[g] = {"nom": nom, "n": len(membres), "voir": [r["id"] for r in voir],
                  "absent": sorted(r["id"] for r in membres if r["niveau"] == ABSENT),
                  "ras": sum(1 for r in membres if r["niveau"] == RAS),
                  "memes": {s: ids for s, ids in memes.items() if len(ids) >= 2}}
    return out


def reunion_generale(V, nouveaux, resolus, now):
    """Reunion generale : les sujets que plusieurs veilleurs signalent chacun de leur cote, du plus partage au moins partage."""
    sujets = {}
    for r in V.values():
        if r["niveau"] == VOIR and r["sujet"]:
            sujets.setdefault(r["sujet"], []).append(r)
    partages = []
    for s, rs in sujets.items():
        if len(rs) < 2:
            continue
        groupes = sorted({r["groupe"] for r in rs})
        anciens = [r["depuis"] for r in rs if r.get("depuis")]
        partages.append({"sujet": s, "titre": VM.SUJETS[s], "ids": sorted(r["id"] for r in rs), "groupes": groupes,
                         "depuis": min(anciens) if anciens else now})
    partages.sort(key=lambda p: (-len(p["groupes"]), -len(p["ids"]), p["sujet"]))
    return {"date": _date(now), "partages": partages, "nouveaux": nouveaux, "resolus": resolus}


# ------------------------------------------------------------------ compte rendu
def _depuis(r, now):
    if not r.get("depuis") or now - r["depuis"] < 5400:
        return ""
    return f" (depuis {VM.duree(now - r['depuis'])})"


def rapport(etat=None, maintenant=None):
    """Le compte rendu en francais simple, pour un ecran de telephone."""
    etat = etat or lire_verdicts()
    if not etat:
        return "Les veilleurs n'ont pas encore fait de relevé (python3 agents_mille.py veille).\n"
    now = etat["t"] if maintenant is None else maintenant
    V, c, gen = etat["verdicts"], etat["compte"], etat.get("generale") or {}
    voir = sorted((r for r in V.values() if r["niveau"] == VOIR and not r.get("vu")), key=lambda r: (r.get("depuis") or now, r["id"]))
    vus = sorted((r for r in V.values() if r["niveau"] == VOIR and r.get("vu")), key=lambda r: r["id"])
    absents = sorted((r for r in V.values() if r["niveau"] == ABSENT), key=lambda r: r["id"])
    l = [f"LES {len(V)} VEILLEURS — relevé du {etat['date']} UTC",
         "Observation seule : ils lisent, ne changent rien, et n'ouvrent ni ne bloquent aucun trade.", "",
         "EN BREF",
         f"- {len(V)} veilleurs, un métier chacun (agents n° {VM.PREMIER} à {VM.PREMIER + len(V) - 1}).",
         f"- À regarder : {c[VOIR]}   Rien à signaler : {c[RAS]}   Donnée introuvable : {c[ABSENT]}"]
    if etat.get("premier"):
        l.append("- Premier relevé : tout ce qui est « à regarder » apparaît d'un coup. Les suivants ne montreront que ce qui change.")
    else:
        if gen.get("nouveaux"):
            l.append("- Nouveau depuis le relevé précédent : n° " + VM.liste(gen["nouveaux"], 8) + ".")
        if gen.get("resolus"):
            l.append("- Rentré dans l'ordre : n° " + VM.liste(gen["resolus"], 8) + ".")
        if not gen.get("nouveaux") and not gen.get("resolus"):
            l.append("- Rien n'a changé depuis le relevé précédent.")
    l += ["", "RÉUNION GÉNÉRALE : SUJETS PARTAGÉS"]
    if not gen.get("partages"):
        l.append("- Aucun sujet n'est signalé par deux veilleurs à la fois.")
    for p in gen.get("partages") or []:
        noms = [VM.NOM_GROUPE[g].lower() for g in p["groupes"]]
        l.append(f"- {p['titre'].capitalize()} : {len(p['ids'])} veilleurs le signalent chacun de leur côté (n° {VM.liste(p['ids'], 6)}"
                 + (f" ; groupes : {', '.join(noms)})" if len(noms) > 1 else f" ; groupe : {noms[0]})"))
    l += ["", "À REGARDER (les plus anciens d'abord)"]
    if not voir:
        l.append("- Rien de nouveau à regarder.")
    for r in voir:
        l.append(f"- n° {r['id']} {r['metier']}{_depuis(r, now)}")
        l.append(f"    {r['phrase'][0].upper() + r['phrase'][1:]}.")
    if vus:
        l += ["", "DÉJÀ VUS (mis de côté tant qu'ils durent)"]
        for r in vus:
            l.append(f"- n° {r['id']} {r['metier']}{_depuis(r, now)}")
    l += ["", "PAR GROUPE (à regarder / rien / introuvable)"]
    for g, nom in VM.GROUPES:
        grp = (etat.get("groupes") or {}).get(g) or {}
        l.append(f"- {nom} ({grp.get('n', 0)}) : {len(grp.get('voir') or [])} / {grp.get('ras', 0)} / {len(grp.get('absent') or [])}")
    if absents:
        l += ["", "DONNÉES INTROUVABLES"]
        for r in absents:
            l.append(f"- n° {r['id']} {r['metier']} : {r['phrase']}.")
    l += ["", "POUR ALLER PLUS LOIN",
          "- python3 agents_mille.py agent 1019 : la fiche d'un veilleur",
          "- python3 agents_mille.py liste veilleurs : les 70 métiers",
          "- python3 agents_mille.py vu 1019 : « j'ai vu », ne plus mettre ce point en avant",
          "« À regarder » n'est pas une alarme : c'est un point à lire, rien n'a été changé."]
    return "\n".join(_plier(x) for x in l) + "\n"


def resume(maintenant=None):
    """Quelques lignes pour le compte rendu des 1000 agents."""
    etat = lire_verdicts()
    if not etat:
        return ["- Les veilleurs n'ont pas encore fait de relevé."]
    now = time.time() if maintenant is None else maintenant
    V, c = etat["verdicts"], etat["compte"]
    voir = sorted((r for r in V.values() if r["niveau"] == VOIR and not r.get("vu")), key=lambda r: (r.get("depuis") or now, r["id"]))
    l = [f"(relevé du {etat['date']} UTC ; {len(V)} veilleurs : {c[VOIR]} à regarder, {c[RAS]} rien à signaler, {c[ABSENT]} donnée introuvable)"]
    for p in (etat.get("generale") or {}).get("partages") or []:
        l.append(f"- Sujet partagé par {len(p['ids'])} veilleurs : {p['titre']} (n° {VM.liste(p['ids'], 6)}).")
    if voir:
        l.append("- À regarder, les plus anciens d'abord : " + ", ".join(f"n° {r['id']} {r['metier']}" for r in voir[:6])
                 + (f" et {len(voir) - 6} autre(s)" if len(voir) > 6 else "") + ".")
    else:
        l.append("- Aucun point nouveau à regarder.")
    l.append("- Le détail : python3 agents_mille.py veille")
    return l


def ligne_etat():
    etat = lire_verdicts()
    if not etat:
        return f"Veilleurs : {len(VM.catalogue())} métiers, pas encore de relevé."
    c = etat["compte"]
    return _fr(f"Veilleurs : relevé du {etat['date']} UTC en {etat.get('duree_s', 0):.1f} s ; {c[VOIR]} à regarder, {c[RAS]} rien à signaler, "
               f"{c[ABSENT]} donnée introuvable ({len(etat['verdicts'])} veilleurs).")


# ------------------------------------------------------------------ commandes
def _numero(texte):
    try:
        n = int(str(texte).lstrip("-"))
    except Exception:
        return None
    return n if any(v["id"] == n for v in VM.catalogue()) else None


def cmd_liste(args=()):
    V = (lire_verdicts() or {}).get("verdicts") or {}
    cat = VM.catalogue()
    print(f"{len(cat)} veilleurs, un métier chacun, rangés en {len(VM.GROUPES)} groupes :")
    for g, nom in VM.GROUPES:
        print(f"\n{nom.upper()}")
        for v in cat:
            if v["groupe"] == g:
                r = V.get(str(v["id"]))
                print(_plier(f"{v['id']} {v['metier']}" + (f" — {r['niveau']}" if r else "")))
    return 0


def cmd_agent(args):
    n = _numero(args[0]) if args else None
    if n is None:
        print(f"Donner un numéro de veilleur entre {VM.PREMIER} et {VM.PREMIER + len(VM.catalogue()) - 1} : python3 agents_mille.py agent 1019")
        return 1
    v = next(x for x in VM.catalogue() if x["id"] == n)
    etat = lire_verdicts()
    r = (etat or {}).get("verdicts", {}).get(str(n))
    l = [f"Veilleur n° {n} — {v['metier']}", f"Groupe : {VM.NOM_GROUPE[v['groupe']]}", f"Question : {v['question']}"]
    if not r:
        l.append("Verdict : pas encore de relevé.")
    else:
        l.append(f"Verdict : {r['niveau'].upper()}" + _depuis(r, etat["t"]) + (" — mis de côté (« vu »)" if r.get("vu") else ""))
        l.append(f"Ce qu'il a lu : {r['phrase']}.")
        if r.get("sujet"):
            autres = sorted(int(k) for k, x in etat["verdicts"].items() if x.get("sujet") == r["sujet"] and x["niveau"] == VOIR and int(k) != n)
            if autres:
                l.append(f"Même sujet ({VM.SUJETS[r['sujet']]}) : n° {VM.liste(autres, 6)}.")
        if r.get("erreur"):
            l.append(f"Note technique : {r['erreur']}")
        l.append(f"Relevé du {etat['date']} UTC. Ce veilleur lit seulement : il ne change rien.")
    print("\n".join(_plier(x) for x in l))
    return 0


def cmd_vu(args):
    vus = _vus()
    V = (lire_verdicts() or {}).get("verdicts") or {}
    if not args:
        if not vus:
            print("Aucun point n'est mis de côté.")
        for k in sorted(vus):
            print(_plier(f"- n° {k} {V.get(k, {}).get('metier', '')} (mis de côté le {_date(vus[k])} UTC)"))
        return 0
    n = _numero(args[0])
    if n is None:
        print("Numéro de veilleur inconnu : python3 agents_mille.py vu 1019")
        return 1
    cle = str(n)
    if str(args[0]).startswith("-"):
        vus.pop(cle, None)
        print(f"Le point n° {n} est remis en avant.")
    elif V.get(cle, {}).get("niveau") != VOIR:
        print(f"Le veilleur n° {n} n'a rien « à regarder » en ce moment : rien à mettre de côté.")
        return 0
    else:
        vus[cle] = time.time()
        print(_plier(f"Noté : le point n° {n} ne sera plus mis en avant tant qu'il dure. S'il rentre dans l'ordre puis revient, il réapparaîtra. Annuler : python3 agents_mille.py vu -{n}"))
    _ecrire_json(_chemin("vus.json"), vus)
    etat = lire_verdicts()
    if etat:
        for k, r in etat["verdicts"].items():
            r["vu"] = bool(r["niveau"] == VOIR and k in vus)
        _ecrire_json(_chemin("verdicts.json"), etat)
        _ecrire(_chemin("rapport.txt"), rapport(etat))
    return 0


def cmd_rapport():
    try:
        with open(_chemin("rapport.txt"), encoding="utf-8") as f:
            print(f.read(), end="")
    except Exception:
        print(rapport(), end="")
    return 0


def cmd_veille():
    passage()
    return cmd_rapport()


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cmd = argv[1] if len(argv) > 1 else "rapport"
    if cmd in ("passage", "veille"):
        return cmd_veille()
    if cmd == "rapport":
        return cmd_rapport()
    if cmd == "liste":
        return cmd_liste(argv[2:])
    if cmd == "agent":
        return cmd_agent(argv[2:])
    if cmd == "vu":
        return cmd_vu(argv[2:])
    print("Commandes : passage, rapport, liste, agent N, vu N")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
