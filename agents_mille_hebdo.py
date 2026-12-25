#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agents_mille_hebdo.py — le classement quotidien des candidats de la regle « hausse_hebdo » (25/12/2026).

Chaque jour, quand la bougie journaliere est fermee, les cryptos que la regle « hausse_hebdo » accepterait sont rangees
de la plus forte a la plus faible (hausse sur 28 jours). Le classement est NOTE, rien d'autre : il ne passe aucun ordre,
ne donne aucun droit d'ouvrir et n'ecrit que dans le dossier des agents (agents_mille_etat/).
Apres coup, il est compare a ce que le bot a blanc a pris (lecture seule de paper_trading.json) et a ce que chaque tiers
du classement a donne sept jours plus tard, avec la regle exacte du bot.

Fichiers ecrits :
  agents_mille_etat/classement_hebdo.jsonl   une ligne par jour (400 jours gardes)
  agents_mille_etat/classement_hebdo.json    le dernier classement (lu, sur demande de l'utilisateur seulement, par un
                                             essai du bot a blanc : essai_papier.py)

  python3 agents_mille.py classement         le classement du jour et la comparaison
"""
import json
import os
import time

import agents_mille as A
import agents_mille_metiers as MT

JOUR = 86400
GARDES = 400            # jours de classement gardes
RECUL_J = 35            # au premier passage : les 35 derniers jours sont reconstitues avec les bougies fermees
FRAIS_J_MAX_H = 36      # un classement ecrit plus de 36 h apres la cloture de sa bougie est dit « reconstitue »
TIERS_MIN = 6           # il faut au moins 6 candidats parmi les 32 cryptos pour parler de tiers


def _fichier():
    return A._chemin("classement_hebdo.jsonl")


def _fichier_dernier():
    return A._chemin("classement_hebdo.json")


def lire():
    """Les classements notes, du plus ancien au plus recent."""
    out = []
    for x in A._lire_lignes(_fichier()):
        if isinstance(x, dict) and isinstance(x.get("t"), (int, float)) and isinstance(x.get("candidats"), list):
            out.append(x)
    return sorted(out, key=lambda x: x["t"])


def lire_dernier():
    d = A._lire_json(_fichier_dernier(), None)
    return d if isinstance(d, dict) and isinstance(d.get("candidats"), list) else None


# ------------------------------------------------------------------ le classement d'un jour
def classer(M, t=None):
    """Le classement du jour t (debut de la bougie journaliere fermee ; par defaut la derniere du bitcoin).
    Seules les bougies fermees jusqu'a ce jour sont lues. None si les bougies manquent."""
    B = M.serie(MT.BTC, 1440)
    if not B:
        return None
    if t is None:
        t = B.t[-1]
    ref = MT._hebdo_reglage(None)
    L = ref["L"]
    candidats, suivies = [], 0
    for sym in M.paires:
        S = M.serie(sym, 1440)
        i = M.index(sym, 1440).get(t) if S else None
        if i is None:
            continue
        suivies += 1
        if i not in _ensemble(S, L):
            continue
        stop = MT._hebdo_stop(S, i, ref)
        if stop is None:
            continue
        e = S.ind("ema", MT.HEBDO_EMA_J)[i]
        v7 = S.ind("var", 7)[i]
        volume = None
        if i >= 28:
            court, long_ = sum(S.v[i - 6:i + 1]) / 7.0, sum(S.v[i - 27:i + 1]) / 28.0
            volume = None if long_ <= 0 else ("fort" if court > long_ else "faible")
        candidats.append({"sym": sym, "hausse": round(S.ind("var", L)[i], 2), "stop": stop, "h7": None if v7 is None else round(v7, 2),
                          "propre": None if e is None else ("haut" if S.c[i] > e else "bas"), "volume": volume, "source": "32"})
    try:
        large = M.large() or {}
    except Exception:
        large = {}
    deja = set(M.paires)
    for base, F in large.items():
        sym = str(base) + "USDT"
        if sym in deja or not len(F) or F.t[-1] < t:
            continue
        idx = F._m.get("hebdo_idx")
        if idx is None:
            idx = F._m["hebdo_idx"] = {x: k for k, x in enumerate(F.t)}
        i, j = idx.get(t), idx.get(t - L * JOUR)
        if i is None or j is None or F.c[j] <= 0 or F.c[i] <= F.c[j]:
            continue
        if sum(1 for k in range(7) if (idx.get(t - k * JOUR) is not None and F.v[idx[t - k * JOUR]] > 0)) < 6:
            continue
        candidats.append({"sym": sym, "hausse": round((F.c[i] / F.c[j] - 1.0) * 100.0, 2), "stop": None, "h7": None, "propre": None,
                          "volume": None, "source": "large"})
    candidats.sort(key=lambda c: (-c["hausse"], c["sym"]))
    r32 = 0
    for rang, c in enumerate(candidats, 1):
        c["rang"] = rang
        if c["source"] == "32":
            r32 += 1
            c["rang32"] = r32
    jb = M.index(MT.BTC, 1440).get(t)
    vb = B.ind("var", 28)[jb] if jb is not None else None
    largeur = MT.hebdo_largeur(M, L).get(t)
    return {"t": int(t), "jour": time.strftime("%Y-%m-%d", time.gmtime(t)), "btc": MT.hebdo_btc(M, t),
            "btc_var": None if vb is None else ("hausse" if vb > 0 else "baisse"),
            "largeur": None if largeur is None else round(largeur, 1), "suivies": suivies, "candidats": candidats}


def _ensemble(S, L):
    cle = ("hebdo_signaux_ensemble", L)
    r = S._m.get(cle)
    if r is None:
        r = S._m[cle] = set(MT._hebdo_signaux(S, L))
    return r


def noter(M, maintenant=None):
    """Ajoute au fichier les jours fermes qui n'y sont pas encore (au premier passage : les RECUL_J derniers).
    Rend le nombre de jours ajoutes. Ne leve jamais."""
    try:
        now = time.time() if maintenant is None else float(maintenant)
        B = M.serie(MT.BTC, 1440)
        if not B:
            return 0
        lignes = lire()
        faits = {int(x["t"]) for x in lignes}
        dernier = B.t[-1]
        debut = max(faits) + JOUR if faits else dernier - (RECUL_J - 1) * JOUR
        debut = max(debut, dernier - (RECUL_J - 1) * JOUR)
        ajoutes = 0
        for t in range(int(debut), int(dernier) + 1, JOUR):
            if t in faits:
                continue
            c = classer(M, t)
            if c is None or not c["suivies"]:
                continue
            c["note"] = round(now)
            c["reconstitue"] = now - (t + JOUR) > FRAIS_J_MAX_H * 3600
            lignes.append(c)
            ajoutes += 1
        if ajoutes:
            lignes = sorted(lignes, key=lambda x: x["t"])[-GARDES:]
            chemin = _fichier()
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            tmp = chemin + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                for x in lignes:
                    f.write(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n")
            os.replace(tmp, chemin)
            A._ecrire_json(_fichier_dernier(), dict(lignes[-1], ecrit=round(now), droit_ouverture=False))
        return ajoutes
    except Exception:
        return 0


# ------------------------------------------------------------------ apres coup : ce que le classement a donne
def resultats(M, ligne):
    """{crypto: net du bot a blanc en %} pour les candidats du jour parmi les 32 cryptos, avec la regle exacte du bot
    (achat a l'ouverture suivante, stop large, revente apres 7 jours). Vide tant que les 7 jours ne sont pas ecoules."""
    ref, out = MT._hebdo_reglage(None), {}
    for c in ligne.get("candidats") or []:
        if c.get("source") != "32":
            continue
        S = M.serie(c["sym"], 1440)
        i = M.index(c["sym"], 1440).get(ligne["t"]) if S else None
        r = MT._hebdo_jouer(S, i, ref) if i is not None else None
        if r is not None:
            out[c["sym"]] = r[0] - MT.K.FRAIS_PAPIER
    return out


def tiers(M, lignes=None):
    """Par tiers du classement (les plus fortes, le milieu, les plus faibles) : moyenne, sur les jours, du resultat
    moyen du tiers. Rend {'jours': n, 'haut': x, 'milieu': x, 'bas': x} ou None s'il n'y a encore aucun jour juge."""
    sommes, jours = {"haut": 0.0, "milieu": 0.0, "bas": 0.0}, 0
    for ligne in (lire() if lignes is None else lignes):
        res = resultats(M, ligne)
        ordre = [c["sym"] for c in ligne["candidats"] if c.get("source") == "32" and c["sym"] in res]
        if len(ordre) < TIERS_MIN:
            continue
        k = len(ordre) // 3
        parts = {"haut": ordre[:k], "milieu": ordre[k:len(ordre) - k], "bas": ordre[len(ordre) - k:]}
        for nom, syms in parts.items():
            sommes[nom] += sum(res[s] for s in syms) / len(syms)
        jours += 1
    if not jours:
        return None
    return dict({k: v / jours for k, v in sommes.items()}, jours=jours)


def _instant(texte):
    """Instant d'une date « AAAA-MM-JJ HH:MM » ecrite par le bot (heure du serveur, UTC sur le VPS)."""
    try:
        return float(time.mktime(time.strptime(str(texte)[:16], "%Y-%m-%d %H:%M")))
    except Exception:
        return None


def trades_bot(racine=None):
    """Les essais « hausse_hebdo » du bot a blanc, lus dans paper_trading.json (lecture seule) :
    [{sym, ouverture, t, ouverte, gain_eur, variation}], un par position (les ventes partielles sont regroupees)."""
    chemin = os.path.join(racine or A.RACINE, "paper_trading.json")
    try:
        with open(chemin, encoding="utf-8") as f:
            pf = json.load(f)
    except Exception:
        return []
    def hebdo(x):
        return isinstance(x, dict) and str(x.get("strategie") or "").strip().lower() == "hausse_hebdo"

    def nombre(x):
        try:
            return float(x or 0)
        except Exception:
            return 0.0

    par = {}
    for x in pf.get("positions") or []:
        if hebdo(x):
            par[(x.get("symbole"), x.get("date_ouverture"))] = {"sym": x.get("symbole"), "ouverture": x.get("date_ouverture"),
                                                                 "t": _instant(x.get("date_ouverture")), "ouverte": True,
                                                                 "gain_eur": 0.0, "variation": None}
    # « historique » : les fermetures completes ; « trades_fermes » : les memes, plus les ventes partielles (comme places_hebdo.py)
    partiels = {}
    for x in pf.get("trades_fermes") or []:
        if hebdo(x):
            cle = (x.get("symbole"), x.get("date_ouverture"))
            partiels[cle] = partiels.get(cle, 0.0) + nombre(x.get("gain_eur"))
    for x in pf.get("historique") or []:
        if hebdo(x):
            cle = (x.get("symbole"), x.get("date_ouverture"))
            par[cle] = {"sym": x.get("symbole"), "ouverture": x.get("date_ouverture"), "t": _instant(x.get("date_ouverture")),
                        "ouverte": False, "gain_eur": partiels.get(cle, nombre(x.get("gain_eur"))),
                        "variation": nombre(x.get("variation_pct"))}
    return sorted((e for e in par.values() if e["t"] is not None), key=lambda e: e["t"])


def comparer(racine=None, lignes=None):
    """Chaque essai du bot avec le rang que la crypto avait dans le classement connu a ce moment-la (celui de la
    derniere bougie journaliere fermee). rang None : la crypto n'etait pas classee (ou le jour n'est pas note)."""
    par_jour = {int(x["t"]): x for x in (lire() if lignes is None else lignes)}
    out = []
    for e in trades_bot(racine):
        t = int(e["t"] // JOUR) * JOUR - JOUR
        ligne = par_jour.get(t)
        c = next((c for c in ligne["candidats"] if c["sym"] == e["sym"]), None) if ligne else None
        out.append(dict(e, jour=time.strftime("%Y-%m-%d", time.gmtime(t)), note=ligne is not None, rang=c["rang"] if c else None,
                        sur=len(ligne["candidats"]) if ligne else None, hausse=c["hausse"] if c else None))
    return out


# ------------------------------------------------------------------ textes
def _fr(x, signe=True):
    return (f"{x:+.2f}" if signe else f"{x:.1f}").replace(".", ",").replace("-", "−")


def _nom(sym):
    return MT.NOMS.get(sym) or str(sym).replace("USDT", "")


def lignes_du_jour(maximum=10):
    """Quelques lignes pour le compte rendu : le classement du jour, sans rien calculer."""
    d = lire_dernier()
    if not d:
        return []
    c = d["candidats"]
    etat = {"haut": "au-dessus de", "bas": "sous"}.get(d.get("btc"))
    l = ["", "CLASSEMENT DU JOUR — CANDIDATS « hausse_hebdo » (noté, sans aucun droit d'ouvrir)",
         f"- Bougie du {d['jour']} : {len(c)} candidat(s)"
         + (f" ; bitcoin {etat} sa moyenne de {MT.HEBDO_EMA_J} jours" if etat else "")
         + (f" ; {d['largeur']:.0f} % des 32 cryptos en hausse sur 28 jours" if d.get("largeur") is not None else "") + "."]
    if c:
        l.append("- Les plus fortes : " + ", ".join(f"{_nom(x['sym'])} {_fr(x['hausse'])} %" for x in c[:maximum])
                 + (f" … ({len(c) - maximum} autres)" if len(c) > maximum else "") + ".")
    l.append("- Détail et comparaison avec ce que le bot a pris : python3 agents_mille.py classement")
    return l


def rapport(M=None, racine=None):
    lignes = lire()
    if not lignes:
        return ("CLASSEMENT « hausse_hebdo » : rien n'est encore noté. Le premier classement est écrit au prochain tour des agents "
                "(dans l'heure).\n")
    d = lignes[-1]
    c = d["candidats"]
    etat = {"haut": "au-dessus de", "bas": "sous"}.get(d.get("btc"))
    l = ["CLASSEMENT QUOTIDIEN DES CANDIDATS « hausse_hebdo » — noté, sans aucun droit d'ouvrir",
         f"Bougie journalière du {d['jour']} (fermée) : {len(c)} candidat(s) sur {d['suivies']} cryptos du bot suivies par les agents"
         + (", plus les autres cryptos de Kraken relevées" if any(x.get("source") == "large" for x in c) else "") + ".",
         (f"Bitcoin {etat} sa moyenne de {MT.HEBDO_EMA_J} jours" if etat else "Bitcoin : moyenne inconnue")
         + (f" ; {d['largeur']:.0f} % des 32 cryptos en hausse sur 28 jours." if d.get("largeur") is not None else "."), ""]
    for x in c[:20]:
        plus = [] if x.get("stop") is None else [f"stop large {x['stop']:g} %".replace(".", ",")]
        if x.get("h7") is not None:
            plus.append(f"7 jours {_fr(x['h7'])} %")
        if x.get("source") == "large":
            plus.append("hors des 32 cryptos des agents")
        l.append(f"  {x['rang']:2d}. {_nom(x['sym'])[:14]:14s} {_fr(x['hausse']):>8s} % sur 28 jours" + (" ; " + " ; ".join(plus) if plus else ""))
    if len(c) > 20:
        l.append(f"  … et {len(c) - 20} autres (agents_mille_etat/classement_hebdo.json).")
    if not c:
        l.append("  Aucune crypto n'est au-dessus de sa clôture d'il y a 28 jours.")
    notes = sum(1 for x in lignes if not x.get("reconstitue"))
    l += ["", f"Jours notés : {len(lignes)} (dont {len(lignes) - notes} reconstitué(s) après coup avec les bougies fermées de ces jours-là)."]
    essais = comparer(racine, lignes)
    l += ["", "CE QUE LE BOT A PRIS (lecture seule de son portefeuille)"]
    if not essais:
        l.append("  Aucun essai « hausse_hebdo » dans le portefeuille du bot à blanc.")
    for e in essais[-15:]:
        if e["rang"] is not None:
            rang = f"rang {e['rang']} sur {e['sur']} ({_fr(e['hausse'])} % sur 28 jours)"
        elif e["note"]:
            rang = "pas dans le classement de ce jour-là"
        else:
            rang = "jour non noté"
        fin = "encore ouverte" if e["ouverte"] else f"fermée : {_fr(e['gain_eur'])} EUR"
        l.append(f"  {str(e['ouverture'])[5:16]} {_nom(e['sym'])[:12]:12s} {rang} — {fin}")
    if len(essais) > 15:
        l.append(f"  ({len(essais) - 15} essai(s) plus ancien(s) non montré(s).)")
    classes = [e for e in essais if e["rang"] is not None]
    if classes:
        haut = sum(1 for e in classes if e["rang"] * 3 <= e["sur"] + 2)
        l.append(f"  Sur {len(classes)} essai(s) classé(s), {haut} étai(en)t dans le tiers le plus fort du classement.")
    if M is not None:
        t = tiers(M, lignes)
        l += ["", "CE QUE CHAQUE TIERS DU CLASSEMENT A DONNÉ (règle exacte du bot, 7 jours, frais du bot à blanc déduits)"]
        if not t:
            l.append("  Pas encore de jour jugé : il faut 7 jours de bougies après un classement d'au moins 6 candidats.")
        else:
            l.append(f"  Sur {t['jours']} jour(s) : tiers le plus fort {_fr(t['haut'])} % par achat ; milieu {_fr(t['milieu'])} % ; "
                     f"tiers le plus faible {_fr(t['bas'])} %.")
            l.append("  Lecture prudente : les jours se recouvrent (un achat dure 7 jours), ce relevé décrit, il ne prouve rien. "
                     "La question est posée sur huit ans aux agents n° 559 à 561.")
    l += ["", "Rappel : ce classement n'ouvre rien. Il ne promet aucun gain."]
    return "\n".join(A._plier(x) for x in l) + "\n"


def cmd():
    try:
        M = A.charger_marche()
    except Exception:
        M = None
    if M is not None and not lire():
        noter(M)
    print(rapport(M), end="")
    return 0
