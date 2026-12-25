#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
banc_essai.py — le banc d'entrainement : une position VIRTUELLE toutes les 2 minutes, dans un carnet a part.

Pourquoi (13/12/2026) : demande « que le bot ouvre toutes les 2 minutes une position pour accelerer son apprentissage ».
Sur le vrai portefeuille a blanc c'est impossible et deja essaye : l'essai du 13 au 16/10/2026 (1 trade / 2 min, 200 EUR,
securites suspendues) a donne 71 trades, 35 % de gagnants et -32,8 EUR, et a ete arrete. Avec 1 000 EUR, 200 EUR de
reserve et des positions gardees des heures, il n'y a de toute facon pas de quoi ouvrir 720 positions par jour.

Le banc fait donc la meme chose SANS ARGENT et sans toucher a rien :
  - il ne lit ni n'ecrit le portefeuille, ne desarme aucun filtre, n'ouvre aucun ordre, n'appelle aucun modele ;
  - toutes les BANC_INTERVALLE_MIN minutes (2) il ouvre UNE position virtuelle au prix que le bot vient de lire :
      * « signal » : le meilleur signal brut du cycle (avant tout filtre, comme le laboratoire) qui n'a pas deja une
        position ouverte au banc pour la meme strategie et la meme crypto ;
      * « temoin » : s'il n'y en a pas, un achat sans aucune raison, sur la crypto suivante de la liste (chacune a son
        tour). C'est la reference : une strategie ne vaut quelque chose que si elle fait mieux que le temoin ;
  - stop = celui du signal ou 2 x ATR (le meme calcul que l'entonnoir), objectif = TP_RATIO x stop, duree maximale
    BANC_HEURES (24) ; un signal qui apporte sa propre sortie la garde (hausse_hebdo : stop large, 7 jours, pas
    d'objectif). donchian_breakout et tsmom sont juges ici sur 24 h, pas avec leur sortie propre ;
  - a chaque cycle du bot il regarde les positions ouvertes et solde celles qui ont touche leur stop, leur objectif ou
    leur duree, AU PRIX LU (si le prix a saute le stop entre deux cycles, la perte comptee est la vraie, plus grande) ;
  - chaque position soldee est ecrite dans banc_essai_eval.jsonl avec trois resultats : brut, net des frais du bot a
    blanc (0,2 % aller-retour) et net des frais Kraken au marche (1,6 % aller-retour).

Limites a connaitre : le prix n'est lu qu'une fois par cycle (une meche entre deux cycles n'est pas vue) ; 720
positions par jour ne sont pas 720 preuves, celles d'une meme journee montent et tombent ensemble : le bilan donne donc
sa marge PAR JOUR. C'est un terrain d'observation, pas une preuve, et il ne donne aucun droit d'ouvrir.

Variables (.env) : BANC (1 ; 0 = coupe), BANC_INTERVALLE_MIN (2), BANC_HEURES (24), BANC_MAX_OUVERTES (800).
CLI : python3 banc_essai.py [etat|bilan]
"""
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone

DOSSIER = os.path.dirname(os.path.abspath(__file__))
ETAT = os.path.join(DOSSIER, "banc_essai_etat.json")
EVAL = os.path.join(DOSSIER, "banc_essai_eval.jsonl")
_LOCK = threading.Lock()
MAX_LIGNES = 60000
FRAIS_PAPIER = 0.2            # aller-retour du bot a blanc (stop_atr.FRAIS_AR_PCT)
FRAIS_KRAKEN = 1.6            # aller-retour Kraken au marche (agents_mille_calculs.FRAIS_K_MARCHE)
_DERNIER_HORS = [0.0]         # dernier appel de prix pour les cryptos sorties de la liste du bot
_DERNIER_TIC = [0.0]          # heure du dernier passage (en memoire) : sert au rattrapage des cycles sans prix
JOURS_MIN = 5                 # en dessous, pas de marge : « trop tot »
Z = 2.0


def _env(nom, defaut):
    try:
        from config_env import lire
        v = lire(nom, None)
        if v not in (None, ""):
            return v
    except Exception:
        pass
    return os.getenv(nom, defaut)


def _nombre(nom, defaut):
    try:
        return float(_env(nom, str(defaut)))
    except Exception:
        return float(defaut)


def actif():
    return str(_env("BANC", "1")).strip() != "0"


def intervalle_s():
    return max(30.0, _nombre("BANC_INTERVALLE_MIN", 2) * 60.0)


def heures():
    return max(1.0, _nombre("BANC_HEURES", 24))


def max_ouvertes():
    return int(max(1, _nombre("BANC_MAX_OUVERTES", 800)))


try:
    import stop_atr as _sa
    TP_RATIO = float(_sa.TP_RATIO)
except Exception:
    TP_RATIO = 2.0


# ------------------------------------------------------------------ fichiers
def _charger(dossier=None):
    try:
        with open(os.path.join(dossier, os.path.basename(ETAT)) if dossier else ETAT, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("ouvertes"), list):
            return d
    except Exception:
        pass
    return {"ouvertes": [], "dernier": 0, "prochaine": 0, "rang": 0, "total_ouvertes": 0, "total_fermees": 0}


def _sauver(d):
    tmp = ETAT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, ETAT)


def _ecrire_eval(recs):
    if not recs:
        return
    with open(EVAL, "a", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def _raccourcir():
    """Garde les MAX_LIGNES dernieres lignes du journal (appele de temps en temps)."""
    try:
        with open(EVAL, encoding="utf-8") as f:
            lignes = f.readlines()
        if len(lignes) > MAX_LIGNES * 1.2:
            tmp = EVAL + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.writelines(lignes[-MAX_LIGNES:])
            os.replace(tmp, EVAL)
    except Exception:
        pass


def lire_eval(n=MAX_LIGNES, dossier=None):
    try:
        with open(os.path.join(dossier, os.path.basename(EVAL)) if dossier else EVAL, encoding="utf-8") as f:
            lignes = f.readlines()[-n:]
    except Exception:
        return []
    out = []
    for ligne in lignes:
        try:
            r = json.loads(ligne)
            if isinstance(r, dict):
                out.append(r)
        except Exception:
            continue
    return out


# ------------------------------------------------------------------ une position
def _strat(signal):
    return str(signal.get("strategie") or signal.get("source") or "inconnu")


def _sl(sym, signal):
    """Le stop en % : celui du signal, sinon 2 x ATR (meme calcul que l'entonnoir et le laboratoire)."""
    try:
        import entonnoir as _en
        v = float(_en._sl_estime(sym, signal))
        if 0.3 <= v <= 10:
            return v
    except Exception:
        pass
    return 1.0


def _sortie_propre(signal):
    """(stop %, duree en heures) quand le signal apporte sa propre sortie : la hausse hebdomadaire a un stop large et
    une tenue de 7 jours, sans objectif. La juger sur 24 h avec un stop court ne dirait rien d'elle. Sinon None."""
    try:
        large = float(signal.get("sl_large") or 0)
        if not 0.3 <= large <= 50:
            return None
        try:
            import strategies_tendance as st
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


def _prix(prix, sym):
    try:
        v = float((prix or {}).get(sym) or 0)
        return v if v > 0 else None
    except Exception:
        return None


def _prix_hors_liste(syms):
    """Les prix des cryptos que le bot ne suit plus (une etoile filante sort de sa liste apres 3 h) : sans eux, les
    positions du banc ouvertes dessus ne seraient jamais soldees. Un seul appel groupe, au plus toutes les 2 minutes."""
    if not syms or time.time() - _DERNIER_HORS[0] < 120:
        return {}
    _DERNIER_HORS[0] = time.time()
    try:
        import prix_revolut as pr
        return {k: v for k, v in (pr.get_prix_kucoin_batch(sorted(syms)[:40]) or {}).items() if k in syms}
    except Exception:
        return {}


def _solder(p, px, now, limite_s):
    """La position soldee (dict) si elle doit l'etre a ce prix, sinon None."""
    age = now - float(p.get("ts") or now)
    if px is None:
        if age < (float(p["heures"]) * 3600 if p.get("heures") else limite_s) + 72 * 3600:
            return None
        return dict(p, ts_fin=round(now), sortie="expire", prix_fin=None, brut=None, net_papier=None, net_kraken=None, r=None)
    brut = (px / float(p["prix"]) - 1.0) * 100.0
    if p.get("heures"):
        limite_s = float(p["heures"]) * 3600
    if brut <= -float(p["sl_pct"]):
        sortie = "sl"
    elif p.get("tp_pct") is not None and brut >= float(p["tp_pct"]):
        sortie = "tp"
    elif age >= limite_s:
        sortie = "temps"
    else:
        return None
    net = brut - FRAIS_PAPIER
    return dict(p, ts_fin=round(now), date_fin=datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d %H:%M"),
                sortie=sortie, prix_fin=px, brut=round(brut, 4), net_papier=round(net, 4),
                net_kraken=round(brut - FRAIS_KRAKEN, 4), r=round(net / float(p["sl_pct"]), 4))


def _choisir(signaux, prix, d):
    """(genre, strategie, crypto, signal) de la prochaine position, ou None."""
    prises = {(p.get("strategie"), p.get("sym")) for p in d["ouvertes"] if p.get("genre") == "signal"}
    deja = {}
    for p in d["ouvertes"]:
        if p.get("genre") == "signal":
            deja[p.get("strategie")] = deja.get(p.get("strategie"), 0) + 1
    meilleur = None
    for s in signaux or []:
        try:
            sym = str(s.get("symbole") or "")
            if not sym or _prix(prix, sym) is None or (_strat(s), sym) in prises:
                continue
            try:
                score = float(s.get("score") or 0)
            except Exception:
                score = 0.0
            rang = (-deja.get(_strat(s), 0), score)      # d'abord la strategie la moins representee au banc, puis le score
            if meilleur is None or rang > meilleur[0]:
                meilleur = (rang, s, sym)
        except Exception:
            continue
    if meilleur:
        return "signal", _strat(meilleur[1]), meilleur[2], meilleur[1]
    cryptos = sorted(k for k in (prix or {}) if str(k).endswith("USDT") and _prix(prix, k) is not None)
    if not cryptos:
        return None
    sym = cryptos[int(d.get("rang") or 0) % len(cryptos)]
    d["rang"] = (int(d.get("rang") or 0) + 1) % (len(cryptos) * 1000)
    return "temoin", "temoin", sym, {}


def tic(signaux, prix, maintenant=None, dire=print):
    """A appeler a chaque cycle du bot, avec ses signaux bruts et les prix qu'il vient de lire. Solde ce qui doit l'etre,
    puis ouvre au plus une position virtuelle si l'intervalle est ecoule. Ne leve jamais. Rend un petit bilan (ou None)."""
    try:
        if not actif() or not isinstance(prix, dict) or not prix:
            return None
        now = time.time() if maintenant is None else float(maintenant)
        _DERNIER_TIC[0] = time.time()
        with _LOCK:
            d = _charger()
            limite = heures() * 3600
            restent, soldees = [], []
            hors = _prix_hors_liste({p.get("sym") for p in d["ouvertes"] if _prix(prix, p.get("sym")) is None})
            for p in d["ouvertes"]:
                px = None
                try:
                    px = _prix(prix, p.get("sym")) or _prix(hors, p.get("sym"))
                    s = _solder(p, px, now, limite)
                except Exception:
                    s = None
                if s is None:
                    if px:
                        p["vu"] = px             # dernier prix lu : la page du telephone montre ou en est la position
                    restent.append(p)
                else:
                    s.pop("vu", None)
                    soldees.append(s)
            d["ouvertes"] = restent
            d["passage"] = round(now)            # dernier passage du bot au banc (la page dit s'il ne passe plus)
            d["total_fermees"] = int(d.get("total_fermees") or 0) + len(soldees)
            ouverte = None
            # Les echeances sont sur une grille (toutes les BANC_INTERVALLE_MIN minutes) : un cycle du bot ne dure jamais
            # exactement une minute, la grille garde la moyenne juste. Apres un arret, pas de rattrapage en rafale.
            if now >= float(d.get("prochaine") or 0) and len(d["ouvertes"]) < max_ouvertes():
                pas = intervalle_s()
                suivante = float(d.get("prochaine") or 0) + pas
                d["prochaine"] = suivante if suivante > now else now + pas
                choix = _choisir(signaux, prix, d)
                if choix:
                    genre, strat, sym, signal = choix
                    propre = _sortie_propre(signal)
                    sl = round(propre[0] if propre else _sl(sym, signal), 2)
                    ouverte = {"ts": round(now), "date": datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d %H:%M"),
                               "genre": genre, "strategie": strat, "sym": sym, "prix": _prix(prix, sym), "sl_pct": sl,
                               "tp_pct": None if propre else round(sl * TP_RATIO, 2), "score": signal.get("score")}
                    if propre:
                        ouverte["heures"] = propre[1]
                    if strat == "hausse_hebdo":
                        ouverte["btc"] = _regime_btc()
                    d["ouvertes"].append(ouverte)
                    d["dernier"] = now
                    d["total_ouvertes"] = int(d.get("total_ouvertes") or 0) + 1
            _sauver(d)
            _ecrire_eval(soldees)
            if soldees and int(d["total_fermees"]) % 500 < len(soldees):
                _raccourcir()
        if dire and (ouverte or soldees):
            texte = []
            if ouverte:
                texte.append(f"ouverte {ouverte['genre']} {ouverte['strategie']} {ouverte['sym']} stop {ouverte['sl_pct']} % " + _fin(ouverte))
            if soldees:
                texte.append(f"{len(soldees)} soldee(s) (" + ", ".join(f"{s['sym']} {s['sortie']}" for s in soldees[:3]) + ("…" if len(soldees) > 3 else "") + ")")
            dire(f"  [BANC] virtuel, sans argent : {' ; '.join(texte)} | {len(d['ouvertes'])} ouverte(s)")
        return {"ouverte": ouverte, "soldees": len(soldees), "ouvertes": len(d["ouvertes"])}
    except Exception:
        return None


def rattrapage(lire_prix, dire=print):
    """Pour les cycles ou le bot s'arrete avant de lire les prix (pause de risque, fenetre interdite...) : si le banc
    n'a pas ete servi depuis 45 s, il lit les prix lui-meme (lire_prix()) et ouvre un temoin. Ne leve jamais."""
    try:
        if not actif() or time.time() - _DERNIER_TIC[0] < 45:
            return None
        return tic([], lire_prix() or {}, dire=dire)
    except Exception:
        return None


def _fin(p):
    return f"objectif {p['tp_pct']} %" if p.get("tp_pct") is not None else f"sans objectif, tenue {float(p.get('heures') or 0) / 24:g} j"


# ------------------------------------------------------------------ bilan
def _stats(evs):
    """n, part de gagnants, moyennes, et la marge calculee PAR JOUR sur le net du bot a blanc."""
    evs = [e for e in evs if e.get("net_papier") is not None]
    n = len(evs)
    if not n:
        return None
    jours = {}
    for e in evs:
        jours.setdefault(int(float(e.get("ts") or 0) // 86400), []).append(float(e["net_papier"]))
    moy_j = [sum(v) / len(v) for v in jours.values()]
    k = len(moy_j)
    bas = haut = None
    if k >= JOURS_MIN:
        m = sum(moy_j) / k
        ecart = (sum((x - m) ** 2 for x in moy_j) / (k - 1)) ** 0.5 / k ** 0.5
        bas, haut = m - Z * ecart, m + Z * ecart
    return {"n": n, "jours": k, "gagnants": sum(1 for e in evs if e["net_papier"] > 0) / n * 100.0,
            "brut": sum(float(e["brut"]) for e in evs) / n, "net_papier": sum(float(e["net_papier"]) for e in evs) / n,
            "net_kraken": sum(float(e["net_kraken"]) for e in evs) / n, "r": sum(float(e["r"]) for e in evs) / n,
            "bas": bas, "haut": haut,
            "sorties": {s: sum(1 for e in evs if e.get("sortie") == s) for s in ("tp", "sl", "temps")}}


def _avis(st):
    if st["bas"] is None:
        return f"trop tot ({st['jours']} jour(s), il en faut {JOURS_MIN})"
    if st["bas"] > 0:
        return "gagne, marge comprise"
    if st["haut"] < 0:
        return "perd, marge comprise"
    return "ne se distingue pas de zero"


def comparaison(evs):
    """Les signaux font-ils mieux que le temoin ? Ecart moyen (signal - temoin, net du bot a blanc) sur les jours ou
    les deux existent, avec sa marge par jour. None s'il n'y a aucun jour commun."""
    jours = {}
    for e in evs:
        if e.get("net_papier") is None or e.get("genre") not in ("signal", "temoin"):
            continue
        jours.setdefault(int(float(e.get("ts") or 0) // 86400), {"signal": [], "temoin": []})[e["genre"]].append(float(e["net_papier"]))
    ecarts = [sum(j["signal"]) / len(j["signal"]) - sum(j["temoin"]) / len(j["temoin"]) for j in jours.values() if j["signal"] and j["temoin"]]
    k = len(ecarts)
    if not k:
        return None
    m = sum(ecarts) / k
    bas = haut = None
    if k >= JOURS_MIN:
        marge = Z * (sum((x - m) ** 2 for x in ecarts) / (k - 1)) ** 0.5 / k ** 0.5
        bas, haut = m - marge, m + marge
    if bas is None:
        avis = f"trop tot pour le dire ({k} jour(s), il en faut {JOURS_MIN})"
    elif bas > 0:
        avis = "les signaux font mieux que le temoin, marge comprise"
    elif haut < 0:
        avis = "les signaux font moins bien que le temoin, marge comprise"
    else:
        avis = "les signaux ne se distinguent pas du temoin"
    return {"jours": k, "ecart": m, "bas": bas, "haut": haut, "avis": avis}


def bilan(maintenant=None, dossier=None):
    """{'ouvertes', 'total_ouvertes', 'fermees', 'h24', 'genres': {genre: stats}, 'strategies': {strategie: stats},
    'comparaison'}. dossier : ou lire les fichiers du banc (par defaut, a cote de ce module)."""
    now = time.time() if maintenant is None else float(maintenant)
    d = _charger(dossier)
    evs = lire_eval(dossier=dossier)
    out = {"ouvertes": len(d["ouvertes"]), "total_ouvertes": int(d.get("total_ouvertes") or 0), "fermees": len(evs),
           "sans_prix": sum(1 for e in evs if e.get("net_papier") is None),
           "h24": sum(1 for e in evs if now - float(e.get("ts_fin") or 0) < 86400), "dernier": float(d.get("dernier") or 0),
           "genres": {}, "strategies": {}, "comparaison": comparaison(evs)}
    for cle, champ in (("genres", "genre"), ("strategies", "strategie")):
        for nom in sorted({str(e.get(champ)) for e in evs}):
            st = _stats([e for e in evs if str(e.get(champ)) == nom])
            if st:
                out[cle][nom] = st
    out["hebdo_btc"] = {}                        # 25/12/2026 : hausse_hebdo selon le regime du bitcoin a l'ouverture
    for nom in ("haut", "bas", "non_note"):
        st = _stats([e for e in evs if str(e.get("strategie")) == "hausse_hebdo"
                     and (e.get("btc") if e.get("btc") in ("haut", "bas") else "non_note") == nom])
        if st:
            out["hebdo_btc"][nom] = st
    return out


def _fr(x, signe=True):
    return (f"{x:+.2f}" if signe else f"{x:.2f}").replace(".", ",").replace("-", "−")


def _ligne(nom, st):
    return (f"  {nom[:22]:22s} {st['n']:5d} cas sur {st['jours']:2d} j | {st['gagnants']:3.0f} % gagnants | brut {_fr(st['brut'])} % | "
            f"net bot {_fr(st['net_papier'])} % | net Kraken {_fr(st['net_kraken'])} % | {_avis(st)}")


def rapport(maintenant=None):
    b = bilan(maintenant)
    now = time.time() if maintenant is None else float(maintenant)
    l = ["BANC D'ENTRAINEMENT — positions virtuelles, sans argent, hors portefeuille",
         f"Etat : {'en marche' if actif() else 'COUPE (BANC=0)'} ; une ouverture toutes les {intervalle_s() / 60:g} min ; duree maximale {heures():g} h.",
         f"Ouvertes en ce moment : {b['ouvertes']} ; ouvertes depuis le debut : {b['total_ouvertes']} ; soldees gardees : {b['fermees']} (dont {b['h24']} en 24 h)."]
    if b["sans_prix"]:
        l.append(f"Non comptees : {b['sans_prix']} position(s) dont la crypto n'a plus eu de prix (sorties sans resultat).")
    if b["dernier"]:
        l.append(f"Derniere ouverture : il y a {max(0, now - b['dernier']) / 60:.0f} min.")
    if not b["fermees"] - b["sans_prix"]:
        l.append("Aucune position soldee pour l'instant : les premieres arrivent quand un stop, un objectif ou la duree est atteint.")
        return "\n".join(l) + "\n"
    l.append("")
    l.append("Par genre (le temoin est un achat sans raison : c'est la reference)")
    for nom, st in b["genres"].items():
        l.append(_ligne(nom, st))
    autres = {k: v for k, v in b["strategies"].items() if k != "temoin"}
    if autres:
        l.append("")
        l.append("Par strategie (signaux bruts, avant tout filtre)")
        for nom, st in sorted(autres.items(), key=lambda x: -x[1]["n"]):
            l.append(_ligne(nom, st))
    hb = b.get("hebdo_btc") or {}
    if hb:
        l.append("")
        l.append("hausse_hebdo selon le bitcoin a l'ouverture (au-dessus ou sous sa moyenne de 84 jours, bougie journaliere terminee)")
        for cle, nom in (("haut", "bitcoin au-dessus"), ("bas", "bitcoin en dessous"), ("non_note", "regime non note")):
            if cle in hb:
                l.append(_ligne(nom, hb[cle]))
        if "non_note" in hb:
            l.append("  « regime non note » : les cas ouverts avant la pose de cette note.")
    c = b.get("comparaison")
    if c:
        l.append("")
        l.append(f"Signaux contre temoin : ecart moyen {_fr(c['ecart'])} % par position sur {c['jours']} jour(s) communs ; {c['avis']}.")
    l.append("")
    l.append("hausse_hebdo garde sa vraie sortie (stop large, 7 jours) ; donchian_breakout et tsmom sont juges ici sur 24 h.")
    l.append("La marge est calculee par jour : les positions d'une meme journee montent et tombent ensemble.")
    l.append("Ces chiffres decrivent des positions virtuelles. Ils ne promettent aucun gain et ne donnent aucun droit d'ouvrir.")
    return "\n".join(l) + "\n"


def etat():
    d = _charger()
    b = bilan()
    l = [f"Banc d'entrainement : {'en marche' if actif() else 'COUPE (BANC=0)'} ; {b['ouvertes']} ouverte(s), {b['fermees']} soldee(s) gardee(s), dont {b['h24']} en 24 h."]
    for p in d["ouvertes"][-5:]:
        l.append(f"  ouverte {p.get('date')} UTC  {p.get('genre'):7s} {str(p.get('strategie'))[:18]:18s} {p.get('sym'):12s} stop {p.get('sl_pct')} % {_fin(p)}")
    for e in lire_eval(5):
        if e.get("net_papier") is not None:
            l.append(f"  soldee  {e.get('date_fin')} UTC  {e.get('genre'):7s} {str(e.get('strategie'))[:18]:18s} {e.get('sym'):12s} {e.get('sortie'):5s} net bot {_fr(e['net_papier'])} %")
    return "\n".join(l) + "\n"


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cmd = sys.argv[1] if len(sys.argv) > 1 else "bilan"
    print(etat() if cmd == "etat" else rapport(), end="")
