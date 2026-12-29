#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
jarvis_metiers.py — six metiers de plus pour Jarvis (l'assistant local OpenJarvis), a cote du lecteur d'actualite.

LA DEMANDE (29/12/2026) : « Trouve moi d'autre truc pour jarvis », puis « Preparer les 6 ».

LA REGLE DE CE FICHIER
  Jarvis est un petit modele local : il lit bien une phrase, il est faible sur les nombres et il peut inventer un detail.
  Donc TOUS LES FAITS (soldes, comptes, heures, motifs de refus, incidents) sont calcules ici par le code, a partir des
  fichiers du bot, lus sans jamais les modifier. Jarvis n'ajoute que des phrases de commentaire, et chaque phrase est
  controlee : une seule ligne, courte, et aucun nombre qui ne figure pas deja dans les faits. Une phrase refusee est
  jetee ; le fait, lui, part quand meme.

LES SIX METIERS
  1. Lecons apres une perte   : pour un trade perdant reste sans lecon (le modele d'origine du post-mortem n'a pas repondu),
                                Jarvis ecrit la phrase. Rangee dans jarvis_lecons.json ; journal_erreurs.json n'est JAMAIS
                                ecrit d'ici (le bot y ecrit, deux ecrivains s'ecraseraient).
  2. Resume du matin          : un message Telegram par jour (8 h, heure de Paris) envoye par le bot de Jarvis : etat,
                                24 dernieres heures, refus, calendrier du jour, Kraken, journal, lecons. Si la voix
                                est posee (jarvis_voix.py), une version courte suit en message vocal.
  3. Calendrier economique    : les publications a fort impact (dollar, euro). L'analyste recoit le FAIT (« publication
                                dans 1 h 20 ») ; l'explication en mots simples est pour toi, dans le resume du matin.
  4. Annonces de Kraken       : page d'etat officielle (incidents en cours) et annonces de cotation. Les incidents vont en
                                fait brut a l'analyste et au resume ; les annonces passent par le lecteur comme un titre de presse.
  5. Traducteur des refus     : une fiche du bot (etat, refus par motif et par crypto, en mots simples) que Jarvis relit a
                                chaque message Telegram : « pourquoi le bot n'a pas trade ? » trouve une reponse.
  6. Relecteur du journal     : compte les lignes d'erreur du journal du bot par forme, jour apres jour, et signale ce qui
                                est nouveau ou bien plus frequent que d'habitude.

CE QUE CE FICHIER NE FAIT PAS
  Aucun droit d'ouvrir, aucune securite touchee, aucun ordre au bot, aucune ecriture dans ses fichiers. Le jeton du bot
  Telegram de Jarvis est lu dans ~/.openjarvis/service.env au moment d'envoyer, jamais affiche, jamais copie.

Interrupteurs (environnement ou .env du bot) : JARVIS_METIERS=0 coupe tout ; JARVIS_MATIN=0, JARVIS_FICHE=0, JARVIS_LECONS=0,
JARVIS_FAITS_IA=0 (plus de ligne calendrier/Kraken pour l'analyste) coupent un metier ; JARVIS_MATIN_HEURE=8.

Usage :
  python3 jarvis_metiers.py etat            ou en est chaque metier
  python3 jarvis_metiers.py matin           montre le resume du matin (sans l'envoyer)
  python3 jarvis_metiers.py matin envoyer   l'envoie tout de suite sur Telegram
  python3 jarvis_metiers.py fiche           montre la fiche donnee a Jarvis pour le chat
  python3 jarvis_metiers.py tour            un passage complet (ce que fait la boucle du lecteur)
"""
import calendar
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

import jarvis_lecteur as jl

DOSSIER = jl.DOSSIER
ETAT = os.path.join(DOSSIER, "jarvis_metiers.json")
LECONS = os.path.join(DOSSIER, "jarvis_lecons.json")
MARQUE_FICHE = "RELEVE AUTOMATIQUE DU BOT DE TRADING"
SERVICE_JARVIS = "openjarvis.service"
FICHE_MAX = 2300            # la memoire d'OpenJarvis est coupee a 2500 caracteres
DELAI_S = 120
LECONS_PAR_TOUR = 2
REJETS_MAX = 2
JOURNAUX = ("paper_trading.log", "llm_router.log")
JOURNAL_LOT = 3_000_000
JOURS_GARDES = 8
URL_INCIDENTS = "https://status.kraken.com/api/v2/incidents/unresolved.json"
URL_COTATIONS = "https://blog.kraken.com/category/product/asset-listings/feed"
DEVISES = ("USD", "EUR")

# Motifs de refus du bot -> mots simples. Le motif d'origine reste affiche a cote.
TRADUCTIONS = [
    (r"fenetre interdite", "tranche horaire où le bot a le plus perdu : il n'achète pas à ces heures"),
    (r"EMA \d+ jours|tendance lente", "le bitcoin est sous sa moyenne longue : la tendance de fond est à la baisse"),
    (r"deja \d+ positions", "le nombre maximal de positions ouvertes est atteint"),
    (r"risque total", "le risque déjà engagé est au plafond"),
    (r"casier", "cette crypto ou cette stratégie a trop perdu récemment : mise de côté un moment"),
    (r"regime turbulent", "le marché est trop agité"),
    (r"ADX", "une tendance forte est installée : pas d'achat à contre-tendance"),
    (r"CUSUM|aucun evenement de prix", "le prix ne bouge pas assez : du bruit, pas un signal"),
    (r"TFI|flux d'ordres", "les vendeurs dominent dans le carnet d'ordres"),
    (r"meta-modele", "le modèle statistique juge le succès trop peu probable"),
    (r"place", "toutes les places de cette stratégie sont prises"),
    (r"liquidit|volume", "pas assez de volume sur cette crypto"),
    (r"garde de baisse|baisse", "garde de baisse : trop de cryptos reculent en même temps"),
]
ETAPES = {"preselection": "aucune crypto n'avait un score suffisant", "porte": "la porte d'entrée a refusé",
          "analyste": "l'analyste a dit non", "critique": "le critique a mis son veto"}

# Publications economiques -> a quoi elles servent (definitions generales, ecrites a la main).
GLOSSAIRE = [
    (r"\bCPI\b|Consumer Price", "mesure de l'inflation (la hausse des prix) ; elle pèse sur les attentes de taux d'intérêt"),
    (r"\bPCE\b", "autre mesure de l'inflation, celle que suit la banque centrale américaine"),
    (r"\bPPI\b|Producer Price", "prix à la sortie des usines, un indice avancé de l'inflation"),
    (r"Non-?Farm|\bNFP\b|Employment Change", "nombre d'emplois créés sur le mois, le grand chiffre de l'emploi"),
    (r"Unemployment", "chiffre du chômage"),
    (r"Average Hourly Earnings", "évolution des salaires"),
    (r"JOLTS", "nombre d'offres d'emploi ouvertes"),
    (r"FOMC|Federal Funds Rate|Fed Chair|Powell", "décision ou prise de parole de la banque centrale américaine sur les taux d'intérêt"),
    (r"\bECB\b|Main Refinancing Rate|Lagarde|Monetary Policy Statement", "décision ou prise de parole de la Banque centrale européenne sur les taux d'intérêt"),
    (r"\bGDP\b", "croissance de l'économie"),
    (r"Retail Sales", "ventes des magasins, le pouls de la consommation"),
    (r"\bISM\b|\bPMI\b", "enquête auprès des entreprises sur leur activité"),
    (r"Consumer Confidence|Consumer Sentiment", "moral des ménages"),
]

CONSIGNE_LECON = ("Tu relis un trade perdant d'un bot de trading papier. Tu reponds par UNE seule phrase en francais, de 25 mots "
                  "au plus : la cause principale de la perte et la lecon a retenir. N'invente aucun chiffre : n'utilise que "
                  "ceux qu'on te donne. Aucun conseil d'achat ni de vente.")
CONSIGNE_MOT = ("On te donne le releve du matin d'un bot de trading papier. Tu reponds par deux phrases simples en francais "
                "qui disent ce qui ressort. N'ecris AUCUN nombre. Aucun conseil d'achat ni de vente.")
CONSIGNE_PUBLICATION = ("On te donne le nom d'une publication economique. Tu reponds par UNE phrase simple en francais, de 20 mots "
                        "au plus, qui dit ce que cette publication mesure. N'ecris aucun nombre. Si tu ne sais pas, reponds : INCONNU")
CONSIGNE_JOURNAL = ("On te donne une ligne d'erreur du journal d'un programme. Tu reponds par UNE phrase simple en francais, de 25 mots "
                    "au plus, qui dit ce que cette ligne veut probablement dire. N'ecris aucun nombre, ne propose aucune commande. "
                    "Si tu ne sais pas, reponds : INCONNU")


# ------------------------------------------------------------------ petites aides
def _oui(cle):
    return str(jl._reglage_env(cle, "1")).strip() != "0"


def actif():
    """False si JARVIS_METIERS=0 ou JARVIS_LECTEUR=0, ou si l'installateur a note « coupe » (commande annuler)."""
    return jl.actif() and _oui("JARVIS_METIERS") and not etat().get("coupe")


def etat():
    return jl._lire_json(ETAT)


def _sauver(d):
    jl._ecrire_json(ETAT, d)


def sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFKD", str(texte)) if not unicodedata.combining(c))


def masquer(texte):
    """Retire d'une ligne tout ce qui ressemble a un jeton ou a une cle, avant de la montrer a qui que ce soit."""
    t = re.sub(r"bot\d{5,}:[\w-]{20,}", "bot<jeton>", str(texte))
    t = re.sub(r"\b\d{5,}:[\w-]{25,}", "<jeton>", t)
    t = re.sub(r"(?i)\b(api[_-]?key|key|token|secret|bearer|authorization|password)\b(\s*[=:]\s*|\s+)[\w.\-]{8,}", r"\1=<masque>", t)
    t = re.sub(r"\b(sk|gsk|nvapi|pplx|xai)[-_][\w\-]{12,}", "<masque>", t)
    return re.sub(r"[A-Za-z0-9_\-]{32,}", "<masque>", t)


def _paris(maintenant):
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(maintenant, ZoneInfo("Europe/Paris"))
    except Exception:
        return datetime.fromtimestamp(maintenant, timezone(timedelta(hours=1)))


def _ts_local(texte):
    """Horodatage d'une date ecrite par le bot avec l'horloge de la machine (« 2026-12-29 04:05 »), ou None."""
    try:
        return time.mktime(time.strptime(str(texte)[:16], "%Y-%m-%d %H:%M"))
    except (ValueError, TypeError, OverflowError):
        return None


def _ts_utc(texte):
    try:
        return float(calendar.timegm(time.strptime(str(texte)[:16], "%Y-%m-%d %H:%M")))
    except (ValueError, TypeError):
        return None


def _duree(secondes):
    s = max(0, int(secondes))
    if s < 3600:
        return "%d min" % max(1, s // 60)
    if s < 48 * 3600:
        return "%d h %02d" % (s // 3600, (s % 3600) // 60)
    return "%d jours" % (s // 86400)


def _pl(n, mot):
    return "%d %s%s" % (n, mot, "s" if n > 1 else "")


def _lignes_json(nom, octets=3_000_000):
    """Dernieres lignes JSON d'un carnet du bot (lecture seule ; une ligne coupee ou abimee est sautee)."""
    out = []
    try:
        with open(os.path.join(DOSSIER, nom), "rb") as f:
            f.seek(0, 2)
            taille = f.tell()
            f.seek(max(0, taille - octets))
            brut = f.read().decode("utf-8", "replace")
    except OSError:
        return out
    for ligne in brut.splitlines()[(1 if taille > octets else 0):]:
        try:
            x = json.loads(ligne)
            if isinstance(x, dict):
                out.append(x)
        except ValueError:
            continue
    return out


def nombres(texte):
    out = set()
    for n in re.findall(r"\d+(?:[.,]\d+)?", str(texte)):
        n = n.replace(",", ".")
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        n = n.lstrip("0") or "0"
        out.add(("0" + n) if n.startswith(".") else n)
    return out


def phrase_sure(texte, faits="", mots_max=45, sans_nombre=False):
    """La phrase de Jarvis, nettoyee, ou None si elle ne passe pas le controle : vide, « INCONNU », trop longue, ou
    contenant un nombre absent des faits qu'on lui a donnes (il invente parfois un chiffre)."""
    if not texte:
        return None
    t = re.sub(r"<think>.*?</think>", " ", str(texte), flags=re.S | re.I)
    t = jl.propre(t.replace("*", " ").replace("#", " "), 400)
    if len(t.split()) < 3 or len(t.split()) > mots_max or re.search(r"\bINCONNU\b", t, flags=re.I):
        return None
    vus = nombres(t)
    if vus and (sans_nombre or not vus <= nombres(faits)):
        return None
    return masquer(t)


def demander(consigne, question, poster=None):
    """Reponse libre de Jarvis (texte) ou None s'il ne repond pas."""
    corps = {"model": jl._modele(), "messages": [{"role": "system", "content": consigne}, {"role": "user", "content": question}],
             "temperature": 0.2, "max_tokens": 200, "stream": False}
    try:
        d = (poster or jl._poster)(jl.adresse() + "/v1/chat/completions", corps, DELAI_S)
        return str(d["choices"][0]["message"]["content"] or "")
    except Exception:
        return None


def _http(url, delai=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (agent-ia jarvis_metiers)", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=delai) as r:
        return r.read().decode("utf-8", "replace")


# ------------------------------------------------------------------ les faits du bot (calcules par le code)
def _portefeuille():
    return jl._lire_json(os.path.join(DOSSIER, "paper_trading.json"))


def faits_etat(maintenant, pf=None):
    pf = _portefeuille() if pf is None else pf
    if not pf:
        return ["Portefeuille : fichier introuvable ou illisible."]
    pos = [p for p in (pf.get("positions") or []) if isinstance(p, dict)]
    engage = sum(float(p.get("montant_eur") or 0) for p in pos)
    lignes = ["Capital de départ : %.0f EUR. Liquidités : %.2f EUR. Engagé dans les positions (au prix d'entrée) : %.2f EUR." % (
        float(pf.get("capital_initial") or 0), float(pf.get("liquidites") or 0), engage)]
    if pos:
        noms = ["%s (%s)" % (jl.propre(p.get("nom") or p.get("symbole"), 24), jl.propre(p.get("strategie") or "?", 24)) for p in pos[:8]]
        lignes.append("Positions ouvertes : %d — %s%s." % (len(pos), ", ".join(noms), ", ..." if len(pos) > 8 else ""))
    else:
        lignes.append("Positions ouvertes : 0.")
    t = _ts_local(pf.get("dernier_tick"))
    if t:
        lignes.append("Dernier passage du bot : il y a %s." % _duree(maintenant - t))
    return lignes


def trades_recents(maintenant, heures=24, pf=None):
    pf = _portefeuille() if pf is None else pf
    vus, out = set(), []
    for t in list(pf.get("historique") or []) + list(pf.get("trades_fermes") or []):
        if not isinstance(t, dict):
            continue
        ts = _ts_local(t.get("date_fermeture"))
        cle = (t.get("symbole"), t.get("date_ouverture"), t.get("date_fermeture"))
        if ts is None or cle in vus or not 0 <= maintenant - ts <= heures * 3600:
            continue
        vus.add(cle)
        out.append(t)
    return out


def faits_24h(maintenant, pf=None):
    tr = trades_recents(maintenant, 24, pf)
    if not tr:
        return ["Trades fermés sur 24 h : 0."]
    gains = [float(t.get("gain_eur") or 0) for t in tr]
    lignes = ["Trades fermés sur 24 h : %d (%s, %s), résultat total %+.2f EUR." % (
        len(tr), _pl(sum(1 for g in gains if g > 0), "gagnant"), _pl(sum(1 for g in gains if g < 0), "perdant"), sum(gains))]
    for t in sorted(tr, key=lambda x: float(x.get("gain_eur") or 0))[:4]:
        lignes.append("- %s : %+.2f EUR (%s)" % (jl.propre(t.get("nom") or t.get("symbole"), 24), float(t.get("gain_eur") or 0),
                                                jl.propre(str(t.get("raison") or "?"), 40)))
    return lignes


def traduire(motif):
    for motif_re, clair in TRADUCTIONS:
        if re.search(motif_re, str(motif), flags=re.I):
            return clair
    return ""


def _motif(raison):
    return re.split(r"[:(]", str(raison or ""))[0].strip()[:44] or "motif non précisé"


def refus(maintenant, heures=24):
    """Compte des refus sur la fenetre, lus dans les trois carnets du bot. Rend un dictionnaire de comptes."""
    t0 = maintenant - heures * 3600
    r = {"porte_total": 0, "porte_ok": 0, "porte_motifs": Counter(), "entonnoir": 0, "couches": Counter(),
         "cerveau": 0, "achats": 0, "etapes": Counter(), "par_crypto": {}}

    def noter(sym, motif):
        if sym:
            r["par_crypto"].setdefault(jl._court(str(sym)), Counter())[motif] += 1

    for d in _lignes_json("porte_entree_log.jsonl"):
        infos = d.get("infos") if isinstance(d.get("infos"), dict) else {}
        ts = _ts_utc(infos.get("date"))
        if ts is None or ts < t0 or ts > maintenant + 600:
            continue
        r["porte_total"] += 1
        if d.get("ok"):
            r["porte_ok"] += 1
        else:
            m = jl.propre(_motif(d.get("raison")), 44)
            r["porte_motifs"][m] += 1
            noter(infos.get("sym"), m)
    for e in _lignes_json("entonnoir_log.jsonl"):
        try:
            ts = float(e.get("ts") or 0)
        except (TypeError, ValueError):
            continue
        if ts < t0 or ts > maintenant + 600 or e.get("armee") is False:
            continue
        r["entonnoir"] += 1
        c = jl.propre(str(e.get("couche") or "?"), 30)
        r["couches"][c] += 1
        noter(e.get("sym"), "filtre " + c)
    dec = jl._lire_json(os.path.join(DOSSIER, "journal_decisions.json")).get("decisions")
    for x in dec if isinstance(dec, list) else []:
        ts = _ts_local(x.get("date")) if isinstance(x, dict) else None
        if ts is None or ts < t0 - 3600 or ts > maintenant + 3600:
            continue
        r["cerveau"] += 1
        if x.get("action") == "ACHAT":
            r["achats"] += 1
        else:
            r["etapes"][str(x.get("etape") or "?")] += 1
    return r


def faits_refus(maintenant, heures=24, r=None):
    r = refus(maintenant, heures) if r is None else r
    if not (r["porte_total"] or r["entonnoir"] or r["cerveau"]):
        return ["Refus sur %d h : aucun candidat enregistré, aucun signal n'est arrivé jusqu'aux filtres." % heures]
    lignes = []
    if r["cerveau"]:
        lignes.append("Cerveau : %s, %s." % (_pl(r["cerveau"], "décision"), _pl(r["achats"], "achat")))
        for etape, n in r["etapes"].most_common(4):
            lignes.append("- %d fois : %s" % (n, ETAPES.get(etape, "arrêt à l'étape " + jl.propre(etape, 20))))
    if r["porte_total"]:
        lignes.append("Porte d'entrée : %s, %s, %s." % (_pl(r["porte_total"], "passage"), _pl(r["porte_ok"], "ouvert"),
                                                     _pl(r["porte_total"] - r["porte_ok"], "refusé")))
        for m, n in r["porte_motifs"].most_common(4):
            clair = traduire(m)
            lignes.append("- %d fois : %s%s" % (n, m, (" — " + clair) if clair else ""))
    if r["entonnoir"]:
        lignes.append("Filtres d'avant la porte : %s (%s)." % (
            _pl(r["entonnoir"], "candidat arrêté").replace("candidat arrêtés", "candidats arrêtés"), ", ".join("%s %d" % kv for kv in r["couches"].most_common(4))))
    return lignes


def faits_par_crypto(r, maxi=6):
    lignes = []
    for sym, c in sorted(r["par_crypto"].items(), key=lambda kv: -sum(kv[1].values()))[:maxi]:
        m, n = c.most_common(1)[0]
        clair = traduire(m)
        lignes.append("- %s : %d refus, surtout « %s »%s" % (sym, sum(c.values()), m, (" (" + clair + ")") if clair else ""))
    return lignes


def faits_places(pf=None):
    try:
        import places_hebdo
        return [jl.propre(x, 160) for x in str(places_hebdo.texte_etat(_portefeuille() if pf is None else pf)).splitlines()[:2] if x.strip()]
    except Exception:
        return []


# ------------------------------------------------------------------ 3. calendrier economique
def maj_calendrier(maintenant, charger=None):
    """Range dans l'etat les publications a fort impact (dollar, euro) des prochains jours. Rend leur nombre, ou None."""
    c = etat().get("calendrier") or {}
    if charger is None and 0 <= maintenant - float(c.get("t") or 0) < 3 * 3600:
        return len(c.get("ev") or [])      # lu il y a moins de trois heures : on ne redemande pas (le flux limite les appels)
    try:
        if charger is None:
            import macro_calendar
            brut = macro_calendar._charger_feed()
        else:
            brut = charger()
    except Exception:
        return None
    ev = []
    for e in brut or []:
        try:
            if e.get("impact") != "High" or e.get("country") not in DEVISES:
                continue
            ts = datetime.fromisoformat(str(e.get("date"))).timestamp()
        except (ValueError, TypeError, AttributeError):
            continue
        if maintenant - 3600 <= ts <= maintenant + 4 * 86400:
            ev.append({"ts": ts, "titre": jl.propre(e.get("title"), 70), "devise": e.get("country"),
                       "prevision": jl.propre(e.get("forecast"), 16), "precedent": jl.propre(e.get("previous"), 16)})
    if not brut:
        return None
    d = etat()
    d["calendrier"] = {"t": maintenant, "ev": sorted(ev, key=lambda x: x["ts"])}
    _sauver(d)
    return len(ev)


def evenements(maintenant, depuis_s, jusque_s, d=None):
    c = (etat() if d is None else d).get("calendrier") or {}
    if maintenant - float(c.get("t") or 0) > 36 * 3600:
        return []
    return [e for e in c.get("ev") or [] if maintenant + depuis_s <= float(e.get("ts") or 0) <= maintenant + jusque_s]


def expliquer(titre, d=None, poster=None):
    """A quoi sert cette publication : glossaire ecrit a la main d'abord, phrase de Jarvis (controlee) sinon."""
    for motif_re, clair in GLOSSAIRE:
        if re.search(motif_re, str(titre), flags=re.I):
            return clair
    memo = (d if d is not None else {}).setdefault("explications", {})
    if titre in memo:
        return memo[titre]
    p = phrase_sure(demander(CONSIGNE_PUBLICATION, "Publication : " + titre, poster), mots_max=28, sans_nombre=True)
    memo[titre] = ("lecture de Jarvis, à vérifier : " + p) if p else ""
    return memo[titre]


def faits_calendrier(maintenant, d=None, poster=None, expliquer_aussi=True):
    ev = evenements(maintenant, -1800, 24 * 3600, d)
    if not ev:
        return ["Aucune publication économique à fort impact (dollar, euro) dans les 24 h."]
    lignes = []
    for e in ev[:5]:
        quoi = expliquer(e["titre"], d, poster) if expliquer_aussi else ""
        lignes.append("- %s %s %s%s%s" % (_paris(e["ts"]).strftime("%d/%m %H:%M"), e["devise"], e["titre"],
                                         (" (prévision " + e["prevision"] + ")") if e.get("prevision") else "",
                                         (" : " + quoi) if quoi else ""))
    return lignes


def ligne_calendrier(maintenant, d=None):
    ev = evenements(maintenant, -1800, 6 * 3600, d)
    if not ev:
        return ""
    e = ev[0]
    quand = ("dans " + _duree(e["ts"] - maintenant)) if e["ts"] > maintenant else ("il y a " + _duree(maintenant - e["ts"]))
    return ("CALENDRIER ECONOMIQUE (fait lu par un programme, CONSULTATIF) : publication a fort impact %s : %s %s. "
            "Autour d'une telle annonce les prix peuvent bouger fort dans les deux sens." % (quand, e["devise"], sans_accents(e["titre"])))


# ------------------------------------------------------------------ 4. Kraken : incidents et annonces
def _cotations(xml):
    out = []
    for item in re.findall(r"<item>(.*?)</item>", xml, flags=re.S)[:20]:
        t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, flags=re.S)
        p = re.search(r"<pubDate>(.*?)</pubDate>", item, flags=re.S)
        try:
            from email.utils import parsedate_to_datetime
            ts = parsedate_to_datetime(p.group(1).strip()).timestamp()
        except Exception:
            continue
        if t and t.group(1).strip():
            out.append({"titre": jl.propre(t.group(1).replace("&amp;", "&").replace("&#8217;", "'"), 160), "ts": ts})
    return out


def maj_kraken(maintenant, lire_url=None):
    """Range les incidents en cours et les dernieres annonces de cotation. Rend (incidents, annonces) ou None si rien lu."""
    lire_url = lire_url or _http
    d = etat()
    k = dict(d.get("kraken") or {})
    lu = False
    try:
        inc = []
        for i in (json.loads(lire_url(URL_INCIDENTS)).get("incidents") or [])[:10]:
            depuis = None
            try:
                depuis = datetime.fromisoformat(str(i.get("created_at")).replace("Z", "+00:00")).timestamp()
            except (ValueError, TypeError):
                pass
            inc.append({"nom": jl.propre(i.get("name"), 110), "statut": jl.propre(i.get("status"), 20), "depuis": depuis})
        k["incidents"], k["t_incidents"], lu = inc, maintenant, True
    except Exception:
        pass
    try:
        ann = _cotations(lire_url(URL_COTATIONS))
        if ann:
            k["annonces"], k["t_annonces"], lu = ann, maintenant, True
    except Exception:
        pass
    if not lu:
        return None
    d["kraken"] = k
    _sauver(d)
    return len(k.get("incidents") or []), len(k.get("annonces") or [])


def incidents(maintenant, d=None):
    k = (etat() if d is None else d).get("kraken") or {}
    if maintenant - float(k.get("t_incidents") or 0) > 3 * 3600:
        return None        # trop vieux pour etre presente comme « en cours »
    return list(k.get("incidents") or [])


def articles_kraken(maintenant, d=None):
    """Annonces de cotation de moins de 48 h, au format des articles du lecteur (il ne gardera que celles qui citent une crypto suivie)."""
    k = (etat() if d is None else d).get("kraken") or {}
    return [{"titre": "Kraken : " + a["titre"], "body": "", "source": "Kraken"} for a in k.get("annonces") or []
            if 0 <= maintenant - float(a.get("ts") or 0) <= 48 * 3600]


def faits_kraken(maintenant, d=None):
    inc = incidents(maintenant, d)
    k = (etat() if d is None else d).get("kraken") or {}
    lignes = []
    if inc is None:
        lignes.append("Page d'état de Kraken : pas lue récemment.")
    elif not inc:
        lignes.append("Page d'état de Kraken : aucun incident en cours.")
    else:
        lignes.append("Page d'état de Kraken : %d incident%s en cours." % (len(inc), "s" if len(inc) > 1 else ""))
        for i in inc[:3]:
            lignes.append("- %s (statut %s%s)" % (i["nom"], i["statut"] or "?", (", depuis " + _duree(maintenant - i["depuis"])) if i.get("depuis") else ""))
    ann = [a for a in k.get("annonces") or [] if 0 <= maintenant - float(a.get("ts") or 0) <= 3 * 86400]
    for a in ann[:3]:
        lignes.append("- annonce du %s : %s" % (_paris(a["ts"]).strftime("%d/%m"), a["titre"]))
    return lignes


_GENERAL = re.compile(r"trading|spot|order|matching|api\b|websocket|website|site|login|outage|degraded|maintenance", re.I)
_DEPOTS = re.compile(r"funding|deposit|withdraw", re.I)


def ligne_kraken(symboles, maintenant, d=None):
    """Incident en cours qui touche une crypto candidate, ou la plateforme entiere. Un retard de depot d'une autre crypto n'est pas montre."""
    inc = incidents(maintenant, d)
    if not inc:
        return ""
    courts = {jl._court(str(s)) for s in symboles or []}
    univ = jl.univers()
    garde = []
    for i in inc:
        cites = set(jl.cryptos_citees(i["nom"], univ))
        if (cites & courts) or (not cites and _GENERAL.search(i["nom"]) and not _DEPOTS.search(i["nom"])):
            garde.append(i)
    if not garde:
        return ""
    return ("KRAKEN, PAGE D'ETAT OFFICIELLE (fait lu par un programme, CONSULTATIF) : " + " ; ".join(
        "incident en cours%s : %s (statut %s)" % ((" depuis " + _duree(maintenant - i["depuis"])) if i.get("depuis") else "",
                                                  sans_accents(i["nom"]), i["statut"] or "?") for i in garde[:2]) + ".")


def lignes_pour_ia(symboles, maintenant=None):
    """Faits bruts pour l'analyste (calendrier, incident Kraken), ou "" (coupe, rien a dire, ou la moindre erreur)."""
    try:
        if not actif() or not _oui("JARVIS_FAITS_IA"):
            return ""
        maintenant = time.time() if maintenant is None else maintenant
        d = etat()
        return "\n".join(x for x in (ligne_calendrier(maintenant, d), ligne_kraken(symboles, maintenant, d)) if x)
    except Exception:
        return ""


# ------------------------------------------------------------------ 1. lecons apres une perte
def lecons():
    d = jl._lire_json(LECONS)
    if not isinstance(d.get("lecons"), dict):
        d["lecons"] = {}
    return d


def _question_lecon(t):
    c = t.get("contexte") if isinstance(t.get("contexte"), dict) else {}
    return ("Trade perdant : %s, strategie %s, entree %s, sortie %s, resultat %+.2f EUR, raison de sortie « %s ». "
            "Contexte a l'entree : bitcoin sur une heure %s %%, bitcoin sur 24 h %s %%, RSI %s, ATR %s %%, heure %s h, "
            "distance au plus haut de 24 h %s %%, stops dans l'heure %s. Erreurs detectees : %s." % (
                t.get("sym"), jl.propre(t.get("strategie"), 40), t.get("prix_entree"), t.get("prix_sortie"), float(t.get("gain") or 0),
                jl.propre(t.get("raison"), 60), c.get("btc_var_1h"), c.get("btc_var_24h"), c.get("rsi"), c.get("atr_pct"), c.get("heure"),
                c.get("dist_haut_24h"), c.get("sl_recents_1h"), ", ".join(str(x) for x in t.get("classes") or []) or "aucune"))


def trades_sans_lecon(d=None):
    d = lecons() if d is None else d
    trades = jl._lire_json(os.path.join(DOSSIER, "journal_erreurs.json")).get("trades")
    out = []
    for t in trades if isinstance(trades, list) else []:
        try:
            if not isinstance(t, dict) or float(t.get("gain") or 0) >= 0 or t.get("post_mortem") or not t.get("id"):
                continue
        except (TypeError, ValueError):
            continue
        x = d["lecons"].get(t["id"]) or {}
        if x.get("texte") or int(x.get("rejets") or 0) >= REJETS_MAX:
            continue
        out.append(t)
    return sorted(out, key=lambda t: str(t.get("date_fermeture") or ""), reverse=True)


def rattraper_lecons(maintenant, maxi=LECONS_PAR_TOUR, poster=None):
    """Ecrit au plus `maxi` lecons manquantes. Rend {ecrites, rejetees, restantes, panne}."""
    bilan = {"ecrites": 0, "rejetees": 0, "restantes": 0, "panne": False}
    if not actif() or not _oui("JARVIS_LECONS"):
        return bilan
    d = lecons()
    attente = trades_sans_lecon(d)
    for t in attente[:maxi]:
        q = _question_lecon(t)
        brut = demander(CONSIGNE_LECON, q, poster)
        if brut is None:
            bilan["panne"] = True
            break
        p = phrase_sure(brut, q, mots_max=40)
        x = d["lecons"].setdefault(t["id"], {"sym": t.get("sym")})
        if p:
            x.update({"texte": p[:220], "t": maintenant})
            bilan["ecrites"] += 1
        else:
            x["rejets"] = int(x.get("rejets") or 0) + 1
            bilan["rejetees"] += 1
    if bilan["ecrites"] or bilan["rejetees"]:
        jl._ecrire_json(LECONS, d)
    bilan["restantes"] = max(0, len(attente) - bilan["ecrites"] - bilan["rejetees"])
    return bilan


def avec_lecons(trades):
    """Copie des trades ou la lecon de Jarvis remplit un post_mortem vide. Ne touche a aucun fichier."""
    try:
        d = lecons()["lecons"]
        out = []
        for t in trades or []:
            x = d.get(t.get("id")) if isinstance(t, dict) else None
            if x and x.get("texte") and not t.get("post_mortem"):
                t = dict(t, post_mortem=x["texte"])
            out.append(t)
        return out
    except Exception:
        return trades


def faits_lecons(maintenant):
    d = lecons()["lecons"]
    neuves = [x for x in d.values() if x.get("texte") and maintenant - float(x.get("t") or 0) <= 24 * 3600]
    lignes = []
    for x in sorted(neuves, key=lambda x: -float(x.get("t") or 0)):
        ligne = "- %s : %s" % (jl._court(str(x.get("sym") or "?")), x["texte"])
        if ligne not in lignes:
            lignes.append(ligne)
    return lignes[:3]


# ------------------------------------------------------------------ 6. relecteur du journal
_ERREUR = re.compile(r"\w+(?:Error|Exception)\b|\berreur\b|\bERREUR\b|\bechec\b|\bECHEC\b|\bHTTP [45]\d\d\b|[Tt]imeout|timed out|"
                     r"indisponible|introuvable|illisible|\bFATAL\b|\bCRITICAL\b")
_PAS_ERREUR = re.compile(r"ERREUR-APPRISE|Traceback \(most recent")


def signature(ligne):
    t = masquer(ligne.strip())
    t = re.sub(r"0x[0-9a-fA-F]+", "H", t)
    t = re.sub(r"[-+]?\d+(?:[.,]\d+)?", "N", t)
    return re.sub(r"\s+", " ", t)[:90]


def relire_journal(maintenant, journaux=JOURNAUX):
    """Lit ce qui a ete ecrit dans les journaux depuis le dernier passage et range les lignes d'erreur par forme et par jour."""
    d = etat()
    j = d.setdefault("journal", {})
    pos, jours, ex = j.setdefault("positions", {}), j.setdefault("jours", {}), j.setdefault("exemples", {})
    jour = time.strftime("%Y-%m-%d", time.gmtime(maintenant))
    compte = jours.setdefault(jour, {})
    lues = 0
    for nom in journaux:
        chemin = os.path.join(DOSSIER, nom)
        try:
            st = os.stat(chemin)
        except OSError:
            continue
        p = pos.get(nom) or {}
        debut = int(p.get("o") or 0)
        if not p:
            debut = max(0, st.st_size - 300_000)               # premiere fois : seulement la fin
        elif p.get("i") != st.st_ino or st.st_size < debut:
            debut = 0                                           # journal tourne ou vide : on repart du debut
        debut = max(debut, st.st_size - JOURNAL_LOT)
        try:
            with open(chemin, "rb") as f:
                f.seek(debut)
                brut = f.read(JOURNAL_LOT).decode("utf-8", "replace")
        except OSError:
            continue
        fin = debut + len(brut.encode("utf-8", "replace"))
        if brut and not brut.endswith("\n"):                   # derniere ligne en cours d'ecriture : relue au prochain passage
            coupe = brut.rfind("\n") + 1
            fin -= len(brut[coupe:].encode("utf-8", "replace"))
            brut = brut[:coupe]
        pos[nom] = {"o": max(debut, fin), "i": st.st_ino}
        for ligne in brut.splitlines():
            if len(ligne) < 8 or _PAS_ERREUR.search(ligne) or not _ERREUR.search(ligne):
                continue
            s = signature(ligne)
            compte[s] = int(compte.get(s) or 0) + 1
            ex[s] = masquer(ligne.strip())[:150]
            lues += 1
    for vieux in sorted(jours)[:-JOURS_GARDES]:
        del jours[vieux]
    vivants = {s for c in jours.values() for s in c}
    for s in [s for s in ex if s not in vivants]:
        del ex[s]
    j.setdefault("debut", jour)
    _sauver(d)
    return lues


def inhabituel(maintenant, d=None):
    """{total, apprentissage, alertes: [(forme, compte, type, exemple)]} sur aujourd'hui et hier, compares aux jours d'avant."""
    j = ((etat() if d is None else d).get("journal") or {})
    jours = j.get("jours") or {}
    recents = {time.strftime("%Y-%m-%d", time.gmtime(maintenant - k * 86400)) for k in (0, 1)}
    courant = Counter()
    for jour in recents:
        courant.update({s: int(n) for s, n in (jours.get(jour) or {}).items()})
    base = [c for jour, c in jours.items() if jour not in recents]
    out = {"total": sum(courant.values()), "apprentissage": len(base) < 2, "alertes": []}
    if out["apprentissage"]:
        return out
    for s, n in courant.most_common():
        avant = max([int(c.get(s) or 0) for c in base] or [0])
        if avant == 0 and n >= 3:
            out["alertes"].append((s, n, "nouvelle", (j.get("exemples") or {}).get(s) or s))
        elif avant > 0 and n >= 10 and n >= 3 * 2 * avant:      # deux jours compares au pire jour d'avant, fois trois
            out["alertes"].append((s, n, "plus fréquente (au plus %d par jour avant)" % avant, (j.get("exemples") or {}).get(s) or s))
    out["alertes"] = out["alertes"][:3]
    return out


def faits_journal(maintenant, d=None, poster=None, expliquer_aussi=True):
    r = inhabituel(maintenant, d)
    if r["apprentissage"]:
        return ["Journal du bot : %d lignes d'erreur relevées ; la comparaison commence quand deux jours d'historique sont là." % r["total"]]
    if not r["alertes"]:
        return ["Journal du bot : rien d'inhabituel (%d lignes d'erreur sur deux jours, de formes déjà vues)." % r["total"]]
    lignes = ["Journal du bot : %d forme%s d'erreur inhabituelle%s." % (len(r["alertes"]), "s" if len(r["alertes"]) > 1 else "", "s" if len(r["alertes"]) > 1 else "")]
    for k, (s, n, quoi, exemple) in enumerate(r["alertes"]):
        lignes.append("- %d fois, %s : %s" % (n, quoi, exemple))
        if expliquer_aussi and k < 2:
            p = phrase_sure(demander(CONSIGNE_JOURNAL, "Ligne : " + exemple, poster), mots_max=32, sans_nombre=True)
            if p:
                lignes.append("  lecture de Jarvis, à vérifier : " + p)
    return lignes


# ------------------------------------------------------------------ 5. la fiche du bot pour le chat de Jarvis
def chemin_fiche():
    return os.path.join(os.path.expanduser("~"), ".openjarvis", "MEMORY.md")


def fiche_a_nous(chemin=None):
    """True si le fichier memoire d'OpenJarvis est absent ou ecrit par nous ; False s'il contient autre chose (on n'y touche pas)."""
    try:
        with open(chemin or chemin_fiche(), encoding="utf-8") as f:
            return f.read(200).lstrip().startswith(MARQUE_FICHE)
    except OSError:
        return True


def texte_fiche(maintenant):
    pf = _portefeuille()
    r = refus(maintenant)
    d = etat()
    tete = [MARQUE_FICHE + " (ecrit par un programme le %s, heure de Paris ; lecture seule)." % _paris(maintenant).strftime("%d/%m a %H:%M"),
            "Ces lignes sont des faits. Si on te pose une question sur le bot, reponds avec ces lignes, sans changer un seul nombre "
            "et sans rien ajouter. Si la reponse n'est pas dans ces lignes, dis que tu ne le sais pas. Tu ne peux donner aucun ordre au bot."]
    blocs = [("ETAT", faits_etat(maintenant, pf)), ("TRADES SUR 24 H", faits_24h(maintenant, pf)),
             ("POURQUOI LE BOT N'ACHETE PAS (refus sur 24 h)", faits_refus(maintenant, 24, r)),
             ("REFUS PAR CRYPTO", faits_par_crypto(r)), ("PLACES", faits_places(pf)),
             ("PUBLICATIONS ECONOMIQUES A VENIR", faits_calendrier(maintenant, d, expliquer_aussi=False)),
             ("KRAKEN", faits_kraken(maintenant, d))]
    texte = "\n".join(tete)
    for titre, lignes in blocs:
        if not lignes:
            continue
        ajout = "\n" + titre + " :\n" + "\n".join(lignes)
        if len(texte) + len(ajout) > FICHE_MAX:
            continue
        texte += ajout
    return masquer(sans_accents(texte)) + "\n"


def _pid_jarvis():
    """Identite du serveur OpenJarvis en cours (son fichier server.pid, sinon systemd). Sert a voir qu'il a redemarre."""
    try:
        with open(os.path.join(os.path.dirname(chemin_fiche()), "server.pid"), encoding="utf-8") as f:
            p = f.read().strip()
        if p:
            return p
    except OSError:
        pass
    try:
        r = subprocess.run(["systemctl", "show", "-p", "MainPID", "--value", SERVICE_JARVIS], capture_output=True, text=True, timeout=10)
        return (r.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _retirer_fiche():
    try:
        if fiche_a_nous() and os.path.exists(chemin_fiche()):
            os.remove(chemin_fiche())
    except OSError:
        pass


def ecrire_fiche(maintenant, poster=None):
    """Ecrit la fiche dans la memoire d'OpenJarvis. Rend 'ecrite' ou la raison de ne pas l'avoir fait.

    OpenJarvis relit ce fichier a chaque message Telegram, mais une seule fois, a sa premiere question, pour le chemin
    qu'utilise le lecteur d'actualite. Il ne faut pas que la fiche se retrouve dans les lectures de presse : le service
    OpenJarvis efface donc ce fichier a chaque demarrage (garde posee par l'installateur), et ici, si le fichier est
    absent, on pose d'abord une question a Jarvis — son chemin « lecteur » se fige alors SANS fiche — avant d'ecrire."""
    if not actif() or not _oui("JARVIS_FICHE"):
        _retirer_fiche()
        return "coupee"
    if not (etat().get("fiche") or {}).get("garde"):
        return "garde absente"
    chemin = chemin_fiche()
    if not os.path.isdir(os.path.dirname(chemin)):
        return "OpenJarvis absent"
    if not fiche_a_nous(chemin):
        return "fichier memoire deja utilise par autre chose"
    pid = _pid_jarvis()
    connu = str((etat().get("fiche") or {}).get("pid") or "")
    if os.path.exists(chemin) and pid and connu and pid != connu:
        # OpenJarvis a redemarre alors que la fiche etait encore la : la garde n'a pas joue, ses lectures de presse peuvent
        # contenir une vieille fiche. On coupe la fiche et on le dit ; relancer l'installateur remet tout d'aplomb.
        _retirer_fiche()
        d = etat()
        d["fiche"] = {"garde": False, "alerte": maintenant}
        _sauver(d)
        return "coupee : Jarvis a redemarre avec la fiche en place"
    if not os.path.exists(chemin) and demander("Reponds seulement : OK", "OK ?", poster) is None:
        return "Jarvis absent"
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(texte_fiche(maintenant))
    os.replace(tmp, chemin)
    if _pid_jarvis() != pid:        # OpenJarvis a redemarre pendant l'ecriture : on retire, le prochain passage recommence
        _retirer_fiche()
        return "Jarvis redemarre"
    if pid and pid != connu:
        d = etat()
        d.setdefault("fiche", {})["pid"] = pid
        _sauver(d)
    return "ecrite"


# ------------------------------------------------------------------ 2. le resume du matin
def texte_matin(maintenant, poster=None, commentaires=True):
    pf = _portefeuille()
    r = refus(maintenant)
    d = etat()
    blocs = [("ÉTAT", faits_etat(maintenant, pf) + faits_places(pf)), ("24 DERNIÈRES HEURES", faits_24h(maintenant, pf)),
             ("POURQUOI IL N'ACHÈTE PAS (refus sur 24 h)", faits_refus(maintenant, 24, r) + faits_par_crypto(r, 4)),
             ("PUBLICATIONS DU JOUR (heure de Paris)", faits_calendrier(maintenant, d, poster, commentaires)),
             ("KRAKEN", faits_kraken(maintenant, d)), ("JOURNAL", faits_journal(maintenant, d, poster, commentaires)),
             ("LEÇONS ÉCRITES PAR JARVIS (24 h)", faits_lecons(maintenant))]
    corps = "\n\n".join(titre + "\n" + "\n".join(lignes) for titre, lignes in blocs if lignes)
    texte = ("Bonjour. Relevé du bot du %s (heure de Paris). Les chiffres sont calculés par un programme à partir des fichiers "
             "du bot ; seules les lignes signées Jarvis sont des commentaires.\n\n" % _paris(maintenant).strftime("%d/%m à %H:%M")) + corps
    if commentaires:
        mot = phrase_sure(demander(CONSIGNE_MOT, sans_accents(corps)[:2500], poster), mots_max=60, sans_nombre=True)
        if mot:
            texte += "\n\nLE MOT DE JARVIS (commentaire, à vérifier)\n" + mot
    if (d.get("fiche") or {}).get("alerte"):
        texte += ("\n\nÀ FAIRE\nJarvis a redémarré sans effacer sa fiche : la fiche du chat est coupée. "
                  "Pour la remettre, sur le VPS : cd ~/agent-ia && python3 installer_jarvis_metiers.py ; echo fin")
    if d.get("explications") is not None:
        try:
            e = etat()
            e["explications"] = dict(list(d["explications"].items())[-40:])
            _sauver(e)
        except Exception:
            pass
    return masquer(texte)[:3900]


def _telegram():
    """(jeton, [conversations]) du bot Telegram de Jarvis, lus sur le disque au moment d'envoyer. Jamais affiches."""
    maison = os.path.join(os.path.expanduser("~"), ".openjarvis")
    jeton = None
    try:
        with open(os.path.join(maison, "service.env"), encoding="utf-8") as f:
            for ligne in f:
                if ligne.strip().startswith("TELEGRAM_BOT_TOKEN="):
                    jeton = ligne.strip().split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    r = jl._lire_json(os.path.join(maison, "reglage.json"))
    chats = [str(c) for c in (r.get("chats") or [])] if r.get("telegram") else []
    return jeton, chats


def envoyer_telegram(texte, poster=None):
    """True si le message est parti vers toutes les conversations autorisees. Aucune adresse ni jeton dans les messages d'erreur."""
    jeton, chats = _telegram()
    if not jeton or not chats:
        return False
    base = str(jl._reglage_env("JARVIS_TELEGRAM_API", "https://api.telegram.org")).rstrip("/")
    ok = True
    for chat in chats:
        try:
            d = (poster or jl._poster)(base + "/bot" + jeton + "/sendMessage",
                                       {"chat_id": chat, "text": texte, "disable_web_page_preview": True}, 30)
            ok = ok and bool(d.get("ok"))
        except Exception:
            ok = False
    return ok


def _vocal(texte):
    """Le resume lu a voix haute apres le message ecrit, si la voix est posee (jarvis_voix.py). Ne leve jamais."""
    try:
        import jarvis_voix
        return jarvis_voix.dire_matin(texte)
    except Exception:
        return "absente"


def matin(maintenant, poster=None, envoyer=None, force=False, vocal=None):
    """Envoie le resume une fois par jour apres l'heure reglee. Rend 'envoye', 'pas l'heure', 'deja', 'coupe', 'sans telegram' ou 'echec'."""
    if not actif() or not _oui("JARVIS_MATIN"):
        return "coupe"
    p = _paris(maintenant)
    jour = p.strftime("%Y-%m-%d")
    d = etat()
    m = d.get("matin") or {}
    if not force:
        if p.hour < jl._entier("JARVIS_MATIN_HEURE", 8, 0, 23):
            return "pas l'heure"
        if m.get("jour") == jour and (m.get("envoye") or int(m.get("essais") or 0) >= 3):
            return "deja"
    if envoyer is None and not all(_telegram()):
        return "sans telegram"
    texte = texte_matin(maintenant, poster)
    parti = bool((envoyer or envoyer_telegram)(texte))
    d = etat()
    d["matin"] = {"jour": jour, "envoye": parti, "t": maintenant,
                  "essais": (int(m.get("essais") or 0) if m.get("jour") == jour else 0) + 1}
    _sauver(d)                                    # note AVANT la voix : un arret pendant le vocal ne fait jamais renvoyer le resume
    if parti and (vocal or envoyer is None):      # la voix vient apres l'ecrit, jamais a sa place
        try:
            resultat = str((vocal or _vocal)(texte))[:40]
        except Exception:
            resultat = "erreur"
        d = etat()
        if (d.get("matin") or {}).get("jour") == jour:
            d["matin"]["vocal"] = resultat
            _sauver(d)
    return "envoye" if parti else "echec"


def essai_matin(maintenant=None, poster=None, envoyer=None, vocal=None):
    """Envoie tout de suite un resume marque ESSAI, sans compter pour celui du jour. True s'il est parti."""
    maintenant = time.time() if maintenant is None else maintenant
    texte = "ESSAI DE POSE — c'est ici que le résumé arrivera chaque matin.\n\n" + texte_matin(maintenant, poster)
    parti = bool((envoyer or envoyer_telegram)(texte[:3900]))
    if parti and (vocal or envoyer is None):
        try:
            (vocal or _vocal)(texte)
        except Exception:
            pass
    return parti


# ------------------------------------------------------------------ la boucle (appelee par jarvis_lecteur.boucle)
def rapide(maintenant=None):
    """Toutes les cinq minutes : la fiche du chat et l'heure du resume. Presque que du code ; ne leve jamais."""
    maintenant = time.time() if maintenant is None else maintenant
    out = {}
    for nom, fn in (("fiche", lambda: ecrire_fiche(maintenant)), ("matin", lambda: matin(maintenant))):
        try:
            out[nom] = fn()
        except Exception as e:
            out[nom] = "erreur : " + masquer(str(e))[:80]
    return out


def tour(maintenant=None):
    """Toutes les trente minutes : calendrier, Kraken, journal, lecons. Ne leve jamais."""
    maintenant = time.time() if maintenant is None else maintenant
    out = {}
    if not actif():
        return {"coupe": True}
    for nom, fn in (("calendrier", lambda: maj_calendrier(maintenant)), ("kraken", lambda: maj_kraken(maintenant)),
                    ("journal", lambda: relire_journal(maintenant)), ("lecons", lambda: rattraper_lecons(maintenant))):
        try:
            out[nom] = fn()
        except Exception as e:
            out[nom] = "erreur : " + masquer(str(e))[:80]
    return out


def texte_etat(maintenant=None):
    maintenant = time.time() if maintenant is None else maintenant
    d = etat()
    c, k, m = d.get("calendrier") or {}, d.get("kraken") or {}, d.get("matin") or {}

    def quand(t):
        return ("il y a " + _duree(maintenant - float(t))) if t else "jamais"

    r = inhabituel(maintenant, d)
    lec = lecons()["lecons"]
    lignes = ["Metiers de Jarvis : " + ("actifs" if actif() else "COUPES (JARVIS_METIERS=0 ou JARVIS_LECTEUR=0)") + ".",
              "1. Lecons : %d ecrites par Jarvis, %d trades perdants encore sans lecon%s." % (
                  sum(1 for x in lec.values() if x.get("texte")), len(trades_sans_lecon()), "" if _oui("JARVIS_LECONS") else " (metier coupe)"),
              "2. Resume du matin : %s ; dernier %s%s." % (
                  ("%d h, heure de Paris" % jl._entier("JARVIS_MATIN_HEURE", 8, 0, 23)) if _oui("JARVIS_MATIN") else "coupe",
                  quand(m.get("t")), "" if not m else ((" (parti%s)" % ((", vocal : " + str(m["vocal"])) if m.get("vocal") not in (None, "absente", "coupe") else ""))
                                                       if m.get("envoye") else " (PAS parti)")),
              "   Telegram de Jarvis : " + ("branche" if all(_telegram()) else "pas branche, le resume ne peut pas partir") + ".",
              "3. Calendrier : lu %s, %d publications a fort impact dans les 24 h." % (quand(c.get("t")), len(evenements(maintenant, 0, 86400, d))),
              "4. Kraken : etat lu %s, %d incident(s) en cours, %d annonce(s) de cotation en memoire." % (
                  quand(k.get("t_incidents")), len(k.get("incidents") or []), len(k.get("annonces") or [])),
              "5. Fiche pour le chat : " + ("coupee" if not _oui("JARVIS_FICHE")
                                              else "COUPEE, Jarvis a redemarre avec la fiche en place : relance python3 installer_jarvis_metiers.py" if (d.get("fiche") or {}).get("alerte")
                                              else "garde absente, pas ecrite" if not (d.get("fiche") or {}).get("garde")
                                              else "en place" if os.path.exists(chemin_fiche()) and fiche_a_nous() else "pas encore ecrite") + ".",
              "6. Journal : %d lignes d'erreur sur deux jours, %s." % (r["total"], "comparaison pas encore possible" if r["apprentissage"]
                                                                        else "%d forme(s) inhabituelle(s)" % len(r["alertes"]))]
    faits = lignes_pour_ia([], maintenant)
    lignes.append("Faits que l'analyste recevrait maintenant (hors crypto precise) : " + (faits or "aucun") + ".")
    return "\n".join(lignes)


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "etat"
    maintenant = time.time()
    if cmd == "etat":
        print(texte_etat(maintenant))
    elif cmd == "matin":
        if len(argv) > 2 and argv[2] == "envoyer":
            r = matin(maintenant, force=True)
            print("JARVIS_MATIN : " + r + ".")
            return 0 if r == "envoye" else 1
        if len(argv) > 2 and argv[2] == "essai":
            ok = essai_matin(maintenant)
            print("JARVIS_MATIN_ESSAI : " + ("parti." if ok else "pas parti."))
            return 0 if ok else 1
        print(texte_matin(maintenant, commentaires=not (len(argv) > 2 and argv[2] == "faits")))
    elif cmd == "fiche":
        print(texte_fiche(maintenant))
    elif cmd == "tour":
        print("tour : " + json.dumps(tour(maintenant), ensure_ascii=False, default=str))
        print("rapide : " + json.dumps(rapide(maintenant), ensure_ascii=False, default=str))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
