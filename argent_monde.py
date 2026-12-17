#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""argent_monde.py — l'agent n° 1071 : l'argent du monde (17/12/2026).

UN SEUL AGENT, OBSERVATION SEULE. Il lit des compteurs publics, sans cle et sans compte, sur les grands reservoirs
d'argent de la planete, et il ecrit un compte rendu en francais simple : ce qui grossit, ce qui fond, ou l'argent
semble aller. Il n'ouvre rien, ne propose aucun ordre, n'importe aucun module du bot, ne lit ni ne touche aucun
fichier du bot, et n'ecrit que dans agents_mille_etat/argent_monde/. Bibliotheque standard seulement.

Ce qu'il regarde, et chez qui (chaque source peut tomber sans gener les autres) :
  DETTES        tout le credit aux Etats, aux menages et aux entreprises (Banque des reglements internationaux)
  ROBINETS      bilans et taux des grandes banques centrales (Banque des reglements internationaux)
  MONNAIE       M2 des Etats-Unis (Reserve federale), M3 de la zone euro (Banque centrale europeenne),
                monnaie au sens large du monde (Banque mondiale, une fois par an)
  ACTIONS       monde, Etats-Unis, Europe, Japon, pays emergents (cours de Yahoo Finance) ; valeur de toutes les
                entreprises cotees (Banque mondiale, une fois par an)
  OBLIGATIONS   dette des Etats-Unis au jour le jour (Tresor americain), taux a 10 ans, obligations du monde
  OR, PETROLE   or (jeton PAXG chez Kraken), petrole (Yahoo Finance)
  DOLLAR        valeur du dollar et de l'euro contre toutes les monnaies (Banque des reglements internationaux)
  IMMOBILIER    prix des logements, monde, pays riches, pays emergents (Banque des reglements internationaux)
  DOLLARS HORS DES ETATS-UNIS   credit en dollars a l'etranger (Banque des reglements internationaux)
  CRYPTOS       valeur totale et part du bitcoin (CoinGecko), bitcoin (Kraken), monnaies stables et finance
                decentralisee (DefiLlama)

Ce qu'il ne peut pas voir est ecrit dans son compte rendu : personne ne mesure « tout » l'argent en direct. Certains
compteurs sont du jour, d'autres du mois, du trimestre ou de l'annee : chaque ligne porte sa date.

  python3 argent_monde.py passage     # lit les sources dont c'est l'heure, ecrit le compte rendu, l'affiche
  python3 argent_monde.py rapport     # affiche le dernier compte rendu, sans rien demander a personne
  python3 argent_monde.py etat        # les sources une par une : lue quand, en panne ou non
  python3 argent_monde.py passage --tout   # relit toutes les sources, meme celles qui ne sont pas dues

Reglages : ARGENT_MONDE_PAUSE_S (1 seconde entre deux demandes), ARGENT_MONDE_DELAI_S (20 secondes d'attente au plus).
"""
import calendar
import csv
import io
import json
import math
import os
import re
import sys
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request

sys.dont_write_bytecode = True

NUMERO = 1071
NOM = "l'argent du monde"
RACINE = os.environ.get("AGENTS_RACINE") or os.path.dirname(os.path.abspath(__file__))
ETAT = os.environ.get("AGENTS_ETAT") or os.path.join(RACINE, "agents_mille_etat")
DOSSIER = os.path.join(ETAT, "argent_monde")

PAUSE_S = float(os.environ.get("ARGENT_MONDE_PAUSE_S", "1"))
DELAI_S = float(os.environ.get("ARGENT_MONDE_DELAI_S", "20"))
OCTETS_MAX = 12 * 1024 * 1024
LARGEUR = 58
HEURE, JOUR = 3600, 86400
REESSAI_S = 3 * HEURE              # une source en panne n'est pas redemandee avant trois heures
JOURNAL_JOURS = 400

# Les seules maisons auxquelles cet agent a le droit de parler. Toute autre adresse est refusee, meme sur renvoi.
HOTES = ("stats.bis.org", "data-api.ecb.europa.eu", "www.federalreserve.gov", "api.fiscaldata.treasury.gov",
         "api.worldbank.org", "query1.finance.yahoo.com", "api.kraken.com", "api.coingecko.com",
         "stablecoins.llama.fi", "api.llama.fi")

BRI = "https://stats.bis.org/api/v2/data/dataflow/BIS/"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1y&interval=1d"
KRAKEN = "https://api.kraken.com/0/public/OHLC?pair=%s&interval=1440"
BANQUE_MONDIALE = "https://api.worldbank.org/v2/country/WLD/indicator/%s?format=json&mrnev=3"
URLS = {
    "credit": BRI + "WS_TC/2.0/Q.5A.C+G+H+N.A.M+N.USD.A?lastNObservations=6&format=csv",
    "bilans": BRI + "WS_CBTA/1.0/M.US+XM+JP+CN+GB+CH.B.USD+XDC.USD+_Z.B?lastNObservations=14&format=csv",
    "taux": BRI + "WS_CBPOL/1.0/M.US+XM+JP+GB+CN?lastNObservations=14&format=csv",
    "dollar": BRI + "WS_EER/1.0/D.N.B.US+XM?lastNObservations=270&format=csv",
    "immobilier": BRI + "WS_SPP/1.0/Q.XW+5R+4T.R.628?lastNObservations=6&format=csv",
    "dollars_dehors": BRI + "WS_GLI/1.0/Q.USD.3P.N.A.I.B.USD?lastNObservations=6&format=csv",
    "m3_euro": "https://data-api.ecb.europa.eu/service/data/BSI/M.U2.Y.V.M30.X.1.U2.2300.Z01.E"
               "?format=csvdata&lastNObservations=14",
    "m2_usa": "https://www.federalreserve.gov/datadownload/Output.aspx?rel=H6&series=798e2796917702a5f8423426ba7e6b42"
              "&lastobs=14&from=&to=&filetype=csv&label=include&layout=seriescolumn",
    "dette_usa": "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny"
                 "?sort=-record_date&page%5Bsize%5D=300&fields=record_date,tot_pub_debt_out_amt",
    "cryptos": "https://api.coingecko.com/api/v3/global",
    "stables": "https://stablecoins.llama.fi/stablecoincharts/all",
    "defi": "https://api.llama.fi/v2/historicalChainTvl",
}

HORIZONS = {"jour": (("1 sem.", 7), ("1 mois", 30), ("3 mois", 91), ("1 an", 365)),
            "mois": (("1 mois", 30), ("3 mois", 91), ("1 an", 365)),
            "trimestre": (("3 mois", 91), ("1 an", 365)),
            "an": (("1 an", 365),)}
MOIS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
ZONES = {"US": "États-Unis", "XM": "zone euro", "JP": "Japon", "CN": "Chine", "GB": "Royaume-Uni", "CH": "Suisse",
         "XW": "monde", "5R": "pays riches", "4T": "pays émergents"}

NE_VOIT_PAS = (
    "l'argent placé hors des marchés (entreprises non cotées, prêts privés, objets d'art)",
    "la valeur totale des logements et des terres : seuls les prix sont suivis",
    "les billets gardés chez soi et l'argent caché",
    "les paris financiers (produits dérivés) et les fonds de placement à court terme",
    "les sommes qui passent d'un réservoir à l'autre : un prix qui monte ne dit pas combien d'argent est entré",
)


# ------------------------------------------------------------------ fichiers (seulement dans son dossier)
def _chemin(nom):
    return os.path.join(DOSSIER, nom)


def _dans_dossier(chemin):
    """Refuse toute ecriture hors de agents_mille_etat/argent_monde/."""
    vrai = os.path.realpath(chemin)
    base = os.path.realpath(DOSSIER)
    if not (vrai == base or vrai.startswith(base + os.sep)):
        raise PermissionError("écriture refusée hors du dossier de l'agent : " + chemin)
    return chemin


def _lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def _ecrire(chemin, texte):
    os.makedirs(_dans_dossier(DOSSIER), exist_ok=True)
    provisoire = _dans_dossier(chemin + ".tmp")
    with open(provisoire, "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(provisoire, _dans_dossier(chemin))


def _ecrire_json(chemin, donnees):
    _ecrire(chemin, json.dumps(donnees, ensure_ascii=False, separators=(",", ":")))


# ------------------------------------------------------------------ transport (lecture seule, maisons permises)
def hote_permis(url):
    p = urllib.parse.urlsplit(url)
    return p.scheme == "https" and (p.hostname or "") in HOTES


class _Renvois(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not hote_permis(newurl):
            raise urllib.error.URLError("renvoi refusé vers une adresse non permise")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _transport(url, delai=None):
    """Une lecture simple (GET), sans cle, sans compte. Le seul endroit du module qui parle au reseau."""
    if not hote_permis(url):
        raise PermissionError("adresse non permise : " + url)
    demande = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; agent-ia/1.0; lecture seule)",
                                                   "Accept": "*/*"})
    with urllib.request.build_opener(_Renvois).open(demande, timeout=delai or DELAI_S) as r:
        return r.read(OCTETS_MAX).decode("utf-8", errors="replace")


class _Lecteur:
    """Compte les demandes et laisse une pause entre deux : l'agent ne presse personne."""

    def __init__(self):
        self.demandes = 0

    def __call__(self, url):
        if self.demandes and PAUSE_S > 0:
            time.sleep(PAUSE_S)
        self.demandes += 1
        return _transport(url)


# ------------------------------------------------------------------ dates et variations
def _jour_de(periode):
    """Le jour (compte depuis 1970) d'une periode : 2026, 2026-10, 2026-Q2, 2026-12-15."""
    p = str(periode).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", p)
    if m:
        a, mo, j = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"^(\d{4})-Q([1-4])$", p)
        if m:
            a, mo, j = int(m.group(1)), int(m.group(2)) * 3, 28
        else:
            m = re.match(r"^(\d{4})-(\d{2})$", p)
            if m:
                a, mo, j = int(m.group(1)), int(m.group(2)), 28
            else:
                m = re.match(r"^(\d{4})$", p)
                if not m:
                    raise ValueError("date illisible : " + p)
                a, mo, j = int(m.group(1)), 12, 28
    return calendar.timegm((a, mo, j, 0, 0, 0)) // JOUR


def _date_fr(periode):
    p = str(periode).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", p)
    if m:
        return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
    m = re.match(r"^(\d{4})-Q([1-4])$", p)
    if m:
        return ("1er", "2e", "3e", "4e")[int(m.group(2)) - 1] + " trim. " + m.group(1)
    m = re.match(r"^(\d{4})-(\d{2})$", p)
    if m:
        return MOIS[int(m.group(2)) - 1] + " " + m.group(1)
    return p


def _periode_du(horodatage):
    return time.strftime("%Y-%m-%d", time.gmtime(float(horodatage)))


def variations(serie, rythme, genre="quantite"):
    """Ecart entre le dernier point et le point d'il y a une semaine, un mois, trois mois, un an. En pour cent, sauf
    pour un taux (en points). None quand la serie ne remonte pas assez loin ou qu'aucun point n'est assez proche."""
    points = sorted((_jour_de(p), float(v)) for p, v in serie)
    sortie = {}
    if not points:
        return sortie
    dernier_jour, dernier = points[-1]
    for nom, jours in HORIZONS[rythme]:
        cible = dernier_jour - jours
        tolerance = max(2, jours * 0.2)             # une semaine : a 2 jours pres ; un mois : 6 ; trois mois : 18 ; un an : 73
        proches = [(abs(j - cible), v) for j, v in points[:-1] if abs(j - cible) <= tolerance]
        if not proches:
            sortie[nom] = None
            continue
        avant = min(proches)[1]
        if genre == "taux":
            sortie[nom] = round(dernier - avant, 3)
        else:
            sortie[nom] = round((dernier / avant - 1) * 100, 3) if avant else None
    return sortie


def compteur(cle, reservoir, nom, serie, rythme, genre, seuil, source, unite="", taille_md=None, pour_verdict=None):
    """Une ligne du compte rendu. `serie` : liste de (periode, valeur), dans n'importe quel ordre.
    genre : quantite (une somme qui grossit ou fond), prix (un cours), taux (en pour cent), indice.
    seuil : le mouvement d'un mois, en pour cent (ou en points), en dessous duquel on dit « stable »."""
    propre = []
    for p, v in serie:
        try:
            v = float(v)
            _jour_de(p)
        except (TypeError, ValueError):
            continue
        if not math.isnan(v):
            propre.append((str(p), v))
    if not propre:
        raise ValueError("aucune valeur lisible pour " + cle)
    propre.sort(key=lambda x: _jour_de(x[0]))
    periode, valeur = propre[-1]
    return {"cle": cle, "reservoir": reservoir, "nom": nom, "valeur": valeur, "date": periode, "rythme": rythme,
            "genre": genre, "seuil": seuil, "source": source, "unite": unite,
            "taille_md": valeur if taille_md is True else taille_md, "verdict": pour_verdict,
            "var": variations(propre, rythme, genre)}


def sens(c, horizon):
    """entre / sort / stable sur un horizon donne (None si la variation manque)."""
    v = (c.get("var") or {}).get(horizon)
    if v is None:
        return None
    jours = dict(HORIZONS[c["rythme"]]).get(horizon, 30)
    limite = c["seuil"] * math.sqrt(jours / 30.0)
    return "entre" if v > limite else "sort" if v < -limite else "stable"


# ------------------------------------------------------------------ lecture des reponses
def _csv(texte):
    lignes = list(csv.DictReader(io.StringIO(texte)))
    if not lignes or "TIME_PERIOD" not in lignes[0] or "OBS_VALUE" not in lignes[0]:
        raise ValueError("tableau inattendu")
    return lignes


def _series_bri(texte, colonnes):
    """Regroupe un tableau de la BRI par les colonnes donnees : {cle: [(periode, valeur)]}."""
    series = {}
    for l in _csv(texte):
        if l["OBS_VALUE"] in ("", "NaN", None):
            continue
        series.setdefault(tuple(l[c] for c in colonnes), []).append((l["TIME_PERIOD"], float(l["OBS_VALUE"])))
    if not series:
        raise ValueError("aucune série")
    return series


def _yahoo(texte):
    r = json.loads(texte)["chart"]["result"][0]
    cours = r["indicators"]["quote"][0]["close"]
    return [(_periode_du(t), c) for t, c in zip(r["timestamp"], cours) if c is not None]


def _kraken(texte):
    d = json.loads(texte)
    if d.get("error"):
        raise ValueError("Kraken : " + str(d["error"])[:60])
    bougies = next(v for k, v in d["result"].items() if k != "last")
    return [(_periode_du(b[0]), float(b[4])) for b in bougies]


def _banque_mondiale(texte):
    d = json.loads(texte)
    points = [(str(x["date"]), float(x["value"])) for x in d[1] if x.get("value") is not None]
    if not points:
        raise ValueError("aucune valeur")
    return points


# ------------------------------------------------------------------ les sources, une fonction chacune
def src_credit(lire):
    s = _series_bri(lire(URLS["credit"]), ("TC_BORROWERS", "VALUATION"))
    BRI_ = "Banque des règlements internationaux"
    plan = ((("C", "M"), "credit_total", "Tout le crédit aux États, ménages et entreprises", "total"),
            (("G", "N"), "credit_etats", "dont dette des États", None),
            (("H", "M"), "credit_menages", "dont crédit aux ménages", None),
            (("N", "M"), "credit_entreprises", "dont crédit aux entreprises", None))
    return [compteur(cle, "dettes", nom, s[k], "trimestre", "quantite", 1.0, BRI_, "Md$", True, v)
            for k, cle, nom, v in plan if k in s]


def src_bilans(lire):
    s = _series_bri(lire(URLS["bilans"]), ("REF_AREA", "UNIT_MEASURE"))
    par_zone = {}
    for (zone, unite), serie in s.items():
        if (zone == "US") == (unite == "XDC"):          # les Etats-Unis sont deja en dollars ; les autres : serie en dollars
            par_zone[zone] = dict(serie)
    if len(par_zone) < 4:
        raise ValueError("trop peu de banques centrales")
    communs = sorted(set.intersection(*(set(d) for d in par_zone.values())), key=_jour_de)
    BRI_ = "Banque des règlements internationaux"
    noms = ", ".join(ZONES.get(z, z) for z in ("US", "XM", "JP", "CN", "GB", "CH") if z in par_zone)
    c = [compteur("bilans_total", "robinets", f"Bilans de {len(par_zone)} grandes banques centrales ({noms})",
                  [(p, sum(d[p] for d in par_zone.values())) for p in communs], "mois", "quantite", 0.5, BRI_, "Md$",
                  True, "bilans")]
    for z in ("US", "XM", "JP", "CN"):
        if z in par_zone:
            c.append(compteur("bilan_" + z, "robinets", "dont " + ZONES[z], list(par_zone[z].items()), "mois",
                              "quantite", 0.5, BRI_, "Md$", True))
    return c


def src_taux(lire):
    s = _series_bri(lire(URLS["taux"]), ("REF_AREA",))
    return [compteur("taux_" + z, "robinets", "Taux directeur, " + ZONES[z], s[(z,)], "mois", "taux", 0.1,
                     "Banque des règlements internationaux", "%")
            for z in ("US", "XM", "JP", "GB", "CN") if (z,) in s]


def src_dollar(lire):
    s = _series_bri(lire(URLS["dollar"]), ("REF_AREA",))
    BRI_ = "Banque des règlements internationaux"
    c = []
    if ("US",) in s:
        c.append(compteur("dollar", "dollar", "Le dollar contre 64 monnaies", s[("US",)], "jour", "indice", 1.0, BRI_,
                          "pts", None, "dollar"))
    if ("XM",) in s:
        c.append(compteur("euro", "dollar", "L'euro contre 64 monnaies", s[("XM",)], "jour", "indice", 1.0, BRI_, "pts"))
    return c


def src_immobilier(lire):
    s = _series_bri(lire(URLS["immobilier"]), ("REF_AREA",))
    return [compteur("logements_" + z, "immobilier", "Prix des logements, " + ZONES[z] + " (hausse des prix retirée)",
                     s[(z,)], "trimestre", "indice", 0.5, "Banque des règlements internationaux", "pts", None,
                     "immobilier" if z == "XW" else None)
            for z in ("XW", "5R", "4T") if (z,) in s]


def src_dollars_dehors(lire):
    s = _series_bri(lire(URLS["dollars_dehors"]), ("CURR_DENOM",))
    serie = [(p, v / 1000.0) for p, v in s[("USD",)]]       # millions de dollars -> milliards
    return [compteur("dollars_dehors", "dehors", "Crédit en dollars hors des États-Unis", serie, "trimestre",
                     "quantite", 1.0, "Banque des règlements internationaux", "Md$", True)]


def src_m3_euro(lire):
    serie = [(l["TIME_PERIOD"], float(l["OBS_VALUE"]) / 1000.0) for l in _csv(lire(URLS["m3_euro"])) if l["OBS_VALUE"]]
    return [compteur("m3_euro", "monnaie", "Monnaie de la zone euro (M3)", serie, "mois", "quantite", 0.3,
                     "Banque centrale européenne", "Md€", None, "monnaie_euro")]


def src_m2_usa(lire):
    lignes = list(csv.reader(io.StringIO(lire(URLS["m2_usa"]))))
    tete = next(i for i, l in enumerate(lignes) if l and l[0].strip() == "Time Period")
    col = lignes[tete].index("M2.M")
    serie = [(l[0], l[col]) for l in lignes[tete + 1:] if len(l) > col and l[col].strip()]
    return [compteur("m2_usa", "monnaie", "Monnaie des États-Unis (M2)", serie, "mois", "quantite", 0.3,
                     "Réserve fédérale", "Md$", True, "monnaie_usa")]


def src_monnaie_monde(lire):
    part = dict(_banque_mondiale(lire(BANQUE_MONDIALE % "FM.LBL.BMNY.GD.ZS")))     # monnaie au sens large, en % de la production
    production = dict(_banque_mondiale(lire(BANQUE_MONDIALE % "NY.GDP.MKTP.CD")))
    serie = [(a, part[a] / 100.0 * production[a] / 1e9) for a in part if a in production]
    return [compteur("monnaie_monde", "monnaie", "Monnaie du monde au sens large", serie, "an", "quantite", 2.0,
                     "Banque mondiale", "Md$", True)]


def src_bourse_monde(lire):
    serie = [(a, v / 1e9) for a, v in _banque_mondiale(lire(BANQUE_MONDIALE % "CM.MKT.LCAP.CD"))]
    return [compteur("bourse_monde", "actions", "Valeur de toutes les entreprises cotées du monde", serie, "an",
                     "quantite", 5.0, "Banque mondiale", "Md$", True)]


def _src_yahoo(cle, reservoir, nom, symbole, genre, seuil, unite, verdict=None):
    def lire_un(lire):
        serie = _yahoo(lire(YAHOO % urllib.parse.quote(symbole, safe="")))
        return [compteur(cle, reservoir, nom, serie, "jour", genre, seuil, "Yahoo Finance", unite, None, verdict)]
    return lire_un


def _src_kraken(cle, reservoir, nom, paire, seuil, verdict=None):
    def lire_un(lire):
        return [compteur(cle, reservoir, nom, _kraken(lire(KRAKEN % paire)), "jour", "prix", seuil, "Kraken", "$", None,
                         verdict)]
    return lire_un


def src_dette_usa(lire):
    d = json.loads(lire(URLS["dette_usa"]))["data"]
    serie = [(x["record_date"], float(x["tot_pub_debt_out_amt"]) / 1e9) for x in d]
    return [compteur("dette_usa", "obligations", "Dette de l'État américain", serie, "jour", "quantite", 0.5,
                     "Trésor américain", "Md$", True)]


def src_cryptos(lire):
    d = json.loads(lire(URLS["cryptos"]))["data"]
    jour = _periode_du(d.get("updated_at") or time.time())
    total = float(d["total_market_cap"]["usd"]) / 1e9
    c = [compteur("cryptos_total", "cryptos", "Valeur de toutes les cryptos", [(jour, total)], "jour", "quantite", 5.0,
                  "CoinGecko", "Md$", True, "cryptos_total"),
         compteur("part_bitcoin", "cryptos", "Part du bitcoin dans les cryptos", [(jour, d["market_cap_percentage"]["btc"])],
                  "jour", "taux", 1.0, "CoinGecko", "%")]
    for x in c:
        x["journal"] = True                 # CoinGecko ne donne que le jour : l'agent tient son propre carnet, un point par jour
    return c


def src_stables(lire):
    d = json.loads(lire(URLS["stables"]))
    serie = [(_periode_du(x["date"]), sum(float(v) for v in x["totalCirculatingUSD"].values()) / 1e9) for x in d[-420:]]
    return [compteur("stables", "cryptos", "Monnaies stables en circulation", serie, "jour", "quantite", 0.5,
                     "DefiLlama", "Md$", True, "stables")]


def src_defi(lire):
    d = json.loads(lire(URLS["defi"]))
    serie = [(_periode_du(x["date"]), float(x["tvl"]) / 1e9) for x in d[-420:]]
    return [compteur("defi", "cryptos", "Argent déposé dans la finance décentralisée", serie, "jour", "quantite", 4.0,
                     "DefiLlama", "Md$", True)]


# cle, nom lisible, age minimal entre deux lectures, fonction
SOURCES = (
    ("credit", "Crédit mondial", 7 * JOUR, src_credit),
    ("bilans", "Bilans des banques centrales", JOUR, src_bilans),
    ("taux", "Taux directeurs", JOUR, src_taux),
    ("m2_usa", "Monnaie des États-Unis", JOUR, src_m2_usa),
    ("m3_euro", "Monnaie de la zone euro", JOUR, src_m3_euro),
    ("monnaie_monde", "Monnaie du monde", 7 * JOUR, src_monnaie_monde),
    ("bourse_monde", "Valeur des bourses du monde", 7 * JOUR, src_bourse_monde),
    ("actions_monde", "Actions du monde", HEURE,
     _src_yahoo("actions_monde", "actions", "Actions du monde", "ACWI", "prix", 2.0, "$", "actions")),
    ("actions_usa", "Actions des États-Unis", HEURE,
     _src_yahoo("actions_usa", "actions", "Actions des États-Unis", "^GSPC", "prix", 2.0, "pts")),
    ("actions_europe", "Actions d'Europe", HEURE,
     _src_yahoo("actions_europe", "actions", "Actions d'Europe", "^STOXX50E", "prix", 2.0, "pts")),
    ("actions_japon", "Actions du Japon", HEURE,
     _src_yahoo("actions_japon", "actions", "Actions du Japon", "^N225", "prix", 2.0, "pts")),
    ("actions_emergents", "Actions des pays émergents", HEURE,
     _src_yahoo("actions_emergents", "actions", "Actions des pays émergents", "EEM", "prix", 2.0, "$")),
    ("dette_usa", "Dette de l'État américain", 6 * HEURE, src_dette_usa),
    ("taux_10_ans", "Taux à 10 ans des États-Unis", HEURE,
     _src_yahoo("taux_10_ans", "obligations", "Taux à 10 ans des États-Unis", "^TNX", "taux", 0.15, "%")),
    ("obligations_monde", "Obligations du monde", HEURE,
     _src_yahoo("obligations_monde", "obligations", "Obligations du monde", "BNDW", "prix", 1.0, "$", "obligations")),
    ("or", "Or", HEURE, _src_kraken("or", "matieres", "Or (l'once)", "PAXGUSD", 2.0, "or")),
    ("petrole", "Pétrole", HEURE, _src_yahoo("petrole", "matieres", "Pétrole (le baril)", "CL=F", "prix", 4.0, "$",
                                             "petrole")),
    ("dollar", "Dollar et euro", 6 * HEURE, src_dollar),
    ("immobilier", "Prix des logements", 7 * JOUR, src_immobilier),
    ("dollars_dehors", "Dollars hors des États-Unis", 7 * JOUR, src_dollars_dehors),
    ("cryptos", "Cryptos (total)", HEURE, src_cryptos),
    ("bitcoin", "Bitcoin", HEURE, _src_kraken("bitcoin", "cryptos", "Bitcoin", "XBTUSD", 5.0, "bitcoin")),
    ("stables", "Monnaies stables", 6 * HEURE, src_stables),
    ("defi", "Finance décentralisée", 6 * HEURE, src_defi),
)

RESERVOIRS = (("robinets", "LES ROBINETS (banques centrales)"), ("monnaie", "LA MONNAIE"), ("dettes", "LES DETTES"),
              ("actions", "LES ACTIONS"), ("obligations", "LES OBLIGATIONS"), ("matieres", "L'OR ET LE PÉTROLE"),
              ("dollar", "LE DOLLAR ET L'EURO"), ("immobilier", "LES LOGEMENTS"),
              ("dehors", "LES DOLLARS HORS DES ÉTATS-UNIS"), ("cryptos", "LES CRYPTOS"))


# ------------------------------------------------------------------ passage
def _journal(compteurs, journal, maintenant):
    """Carnet de l'agent : un point par jour pour les compteurs dont la source ne donne pas d'historique."""
    for c in compteurs:
        if not c.get("journal"):
            continue
        points = journal.setdefault(c["cle"], {})
        points[c["date"]] = c["valeur"]
        limite = _jour_de(_periode_du(maintenant)) - JOURNAL_JOURS
        for p in [p for p in points if _jour_de(p) < limite]:
            del points[p]
        c["var"] = variations(list(points.items()), c["rythme"], c["genre"])
    return journal


def passage(dire=None, maintenant=None, tout=False):
    """Lit les sources dont c'est l'heure, garde le dernier releve des autres, ecrit le compte rendu.
    Une source en panne garde son dernier releve (avec sa date) et ne gene jamais les autres."""
    now = float(maintenant or time.time())
    etat = _lire_json(_chemin("sources.json"), {}) or {}
    journal = _lire_json(_chemin("journal.json"), {}) or {}
    lire = _Lecteur()
    lues = pannes = 0
    for cle, nom, age, fonction in SOURCES:
        e = etat.get(cle) or {}
        attente = age if e.get("ok") else min(age, REESSAI_S)
        if not tout and e.get("essai") and now - float(e["essai"]) < attente:
            continue
        try:
            compteurs = fonction(lire)
            if not compteurs:
                raise ValueError("réponse vide")
            _journal(compteurs, journal, now)
            etat[cle] = {"essai": now, "lu": now, "ok": True, "erreur": "", "compteurs": compteurs}
            lues += 1
        except Exception as ex:
            pannes += 1
            etat[cle] = {"essai": now, "lu": e.get("lu"), "ok": False, "compteurs": e.get("compteurs") or [],
                         "erreur": (type(ex).__name__ + " : " + str(ex))[:120]}
    _ecrire_json(_chemin("sources.json"), etat)
    _ecrire_json(_chemin("journal.json"), journal)
    texte = rapport(etat, now)
    _ecrire(_chemin("rapport.txt"), texte)
    ok = sum(1 for cle, *_ in SOURCES if (etat.get(cle) or {}).get("ok"))
    bilan = {"date": _date(now), "heure": now, "lues": lues, "pannes": pannes, "demandes": lire.demandes, "a_jour": ok,
             "sources": len(SOURCES)}
    _ecrire_json(_chemin("passage.json"), bilan)
    if dire:
        dire(f"Agent n° {NUMERO}, {NOM} : {lues} sources lues, {pannes} en panne, {ok} sur {len(SOURCES)} à jour, "
             f"{lire.demandes} demandes.")
    return bilan


def _date(horodatage):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(float(horodatage)))


def _compteurs(etat):
    """Tous les compteurs gardes, par cle, avec la date de lecture de leur source."""
    tous = {}
    for cle, _nom, _age, _f in SOURCES:
        e = etat.get(cle) or {}
        for c in e.get("compteurs") or []:
            c = dict(c)
            c["lu"], c["a_jour"] = e.get("lu"), bool(e.get("ok"))
            tous[c["cle"]] = c
    return tous


# ------------------------------------------------------------------ mise en mots
def _fr(texte):
    return re.sub(r"(?<=\d)\.(?=\d)", ",", texte)


def _plier(ligne, largeur=LARGEUR):
    ligne = _fr(ligne)
    if len(ligne) <= largeur:
        return ligne
    retrait = len(ligne) - len(ligne.lstrip(" "))
    suite = " " * (retrait + (2 if ligne.lstrip().startswith("-") else 0))
    return "\n".join(textwrap.wrap(ligne, largeur, subsequent_indent=suite, break_long_words=False))


INSECABLE = "\u00a0"                # espace qui ne se coupe pas : un nombre et son unite restent sur la meme ligne


def _nombre(v, decimales=0):
    return f"{v:,.{decimales}f}".replace(",", INSECABLE)


def _valeur(c):
    v, u = c["valeur"], c.get("unite") or ""
    if u in ("Md$", "Md€"):
        return _nombre(v) + INSECABLE + u
    if u == "%":
        return f"{v:.2f}{INSECABLE}%"
    if u == "pts":
        return _nombre(v, 1 if v < 1000 else 0)
    return _nombre(v, 2 if v < 1000 else 0) + (INSECABLE + u if u else "")


def _ecart(c, horizon):
    v = (c.get("var") or {}).get(horizon)
    if v is None:
        return None
    signe = "+" if v > 0 else "−" if v < 0 else ""
    if c["genre"] == "taux":
        return f"{signe}{abs(v):.2f}{INSECABLE}pt"
    return f"{signe}{abs(v):.1f}{INSECABLE}%"


def _ligne(c):
    morceaux = [f"- {c['nom']} : {_valeur(c)} ({_date_fr(c['date'])})"]
    horizons = [h for h, _ in HORIZONS[c["rythme"]]][:3]
    ecarts = [f"{h.replace(' ', INSECABLE)}{INSECABLE}{_ecart(c, h)}" for h in horizons if _ecart(c, h) is not None]
    if ecarts:
        morceaux.append(" ; ".join(ecarts))
    elif c.get("journal"):
        morceaux.append("premier relevé, la tendance viendra avec les jours")
    if not c.get("a_jour", True):
        morceaux.append("source en panne, dernier relevé gardé")
    return " ; ".join(morceaux)


ETIQUETTES = (("actions", "actions du monde"), ("obligations", "obligations"), ("or", "or"), ("petrole", "pétrole"),
              ("dollar", "dollar"), ("bitcoin", "bitcoin"), ("stables", "monnaies stables"))


def _par_verdict(compteurs):
    return {c["verdict"]: c for c in compteurs.values() if c.get("verdict")}


def _lignes_verdict(compteurs):
    """Le verdict : ou l'argent semble aller sur un mois, puis une lecture prudente."""
    v = _par_verdict(compteurs)
    groupes = {"entre": [], "sort": [], "stable": []}
    for cle, nom in ETIQUETTES:
        c = v.get(cle)
        s = sens(c, "1 mois") if c else None
        if s:
            groupes[s].append(f"{nom}{INSECABLE}{_ecart(c, '1 mois')}")
    if not any(groupes.values()):
        return ["- Pas encore assez de relevés pour dire où va l'argent."]
    l = []
    if groupes["entre"]:
        l.append("- Monte ou grossit : " + " ; ".join(groupes["entre"]))
    if groupes["sort"]:
        l.append("- Baisse ou fond : " + " ; ".join(groupes["sort"]))
    if groupes["stable"]:
        l.append("- Stable : " + " ; ".join(groupes["stable"]))
    s = {cle: (sens(v[cle], "1 mois") if cle in v else None) for cle, _ in ETIQUETTES}
    if s["actions"] == "entre" and s["bitcoin"] == "entre":
        l.append("- Lecture : l'argent va vers le risque, actions et bitcoin montent ensemble.")
    elif s["actions"] == "sort" and "entre" in (s["or"], s["dollar"], s["obligations"]):
        abris = [n for cle, n in ETIQUETTES if cle in ("or", "dollar", "obligations") and s[cle] == "entre"]
        l.append("- Lecture : l'argent cherche un abri, les actions baissent pendant que montent : " + ", ".join(abris) + ".")
    elif s["actions"] == "sort" and s["bitcoin"] == "sort":
        l.append("- Lecture : l'argent quitte le risque, actions et bitcoin baissent ensemble.")
    else:
        l.append("- Lecture : pas de direction nette, les réservoirs ne racontent pas la même histoire.")
    if s["stables"] == "entre":
        l.append("- Côté cryptos : les monnaies stables grossissent, de l'argent frais arrive dans les cryptos.")
    elif s["stables"] == "sort":
        l.append("- Côté cryptos : les monnaies stables fondent, de l'argent quitte les cryptos.")
    elif s["stables"] == "stable":
        l.append("- Côté cryptos : les monnaies stables ne bougent presque pas, pas d'argent frais visible.")
    b = v.get("bilans")
    sb = sens(b, "3 mois") if b else None
    if sb:
        mot = {"entre": "ajoutent de la monnaie", "sort": "retirent de la monnaie", "stable": "ne bougent presque pas"}[sb]
        l.append(f"- Robinets : les grandes banques centrales {mot} ({_ecart(b, '3 mois')} sur 3 mois).")
    return l


def rapport(etat=None, maintenant=None):
    """Le compte rendu complet, plie pour un ecran de telephone. Ne demande rien a personne."""
    now = float(maintenant or time.time())
    if etat is None:
        etat = _lire_json(_chemin("sources.json"), {}) or {}
    compteurs = _compteurs(etat)
    a_jour = sum(1 for cle, *_ in SOURCES if (etat.get(cle) or {}).get("ok"))
    l = [f"L'ARGENT DU MONDE — agent n° {NUMERO}",
         f"Relevé du {_date_fr(_periode_du(now))} à {time.strftime('%H:%M', time.gmtime(now))} UTC.",
         f"Sources à jour : {a_jour} sur {len(SOURCES)}. Observation seule : cet agent n'ouvre rien.",
         "", "OÙ VA L'ARGENT (sur un mois)"] + _lignes_verdict(compteurs)
    for cle, titre in RESERVOIRS:
        lignes = [_ligne(c) for c in compteurs.values() if c["reservoir"] == cle]
        if lignes:
            l += ["", titre] + lignes
    tailles = sorted((c for c in compteurs.values() if c.get("taille_md") and not c["nom"].startswith("dont ")),
                     key=lambda c: -c["taille_md"])
    if tailles:
        l += ["", "LES ORDRES DE GRANDEUR (en milliards de dollars)"]
        l += [f"- {_nombre(c['taille_md'])} : {c['nom'][0].lower() + c['nom'][1:]} ({_date_fr(c['date'])})" for c in tailles]
        l.append("Ces sommes se recoupent (une dette pour l'un est un placement pour l'autre) : ne pas les additionner.")
    pannes = [(nom, etat.get(cle) or {}) for cle, nom, _a, _f in SOURCES if not (etat.get(cle) or {}).get("ok")]
    if pannes:
        l += ["", "SOURCES EN PANNE OU PAS ENCORE LUES"]
        for nom, e in pannes:
            if not e:
                l.append(f"- {nom} : pas encore lue")
            else:
                garde = f"dernier relevé du {_date_fr(_periode_du(e['lu']))}" if e.get("lu") else "donnée introuvable"
                l.append(f"- {nom} : {garde} ({e.get('erreur') or 'sans réponse'})")
    l += ["", "CE QUE JE NE VOIS PAS"] + ["- " + x for x in NE_VOIT_PAS]
    l += ["", "Personne ne mesure tout l'argent du monde en direct : ces compteurs en donnent les grandes masses, "
              "chacun à sa date. Ils décrivent le passé et ne promettent aucun gain."]
    return "\n".join(_plier(x) for x in l) + "\n"


def resume(maintenant=None):
    """Quelques lignes pour le compte rendu des 1000 agents. Ne lit que les fichiers de l'agent."""
    etat = _lire_json(_chemin("sources.json"), None)
    if not etat:
        return []
    l = _lignes_verdict(_compteurs(etat))
    b = _lire_json(_chemin("passage.json"), {}) or {}
    a_jour = sum(1 for cle, *_ in SOURCES if (etat.get(cle) or {}).get("ok"))
    l.append(f"- {a_jour} sources à jour sur {len(SOURCES)}, relevé du {b.get('date', '?')} UTC ; "
             "détail : python3 argent_monde.py rapport")
    return l


def ligne_etat():
    b = _lire_json(_chemin("passage.json"), None)
    if not b:
        return f"Agent n° {NUMERO} ({NOM}) : pas encore de relevé."
    return (f"Agent n° {NUMERO} ({NOM}) : dernier relevé {b['date']} UTC, {b.get('a_jour', 0)} sources à jour "
            f"sur {b.get('sources', len(SOURCES))}.")


def cmd_etat():
    etat = _lire_json(_chemin("sources.json"), {}) or {}
    print(_fr(ligne_etat()))
    for cle, nom, age, _f in SOURCES:
        e = etat.get(cle) or {}
        rythme = "toutes les heures" if age <= HEURE else f"toutes les {age // HEURE} h" if age < JOUR else \
            "une fois par jour" if age == JOUR else "une fois par semaine"
        if not e:
            suite = "pas encore lue"
        elif e.get("ok"):
            suite = f"lue le {_date(e['lu'])} UTC"
        else:
            suite = "EN PANNE (" + (e.get("erreur") or "sans réponse") + ")" + (
                f", dernier relevé gardé du {_date(e['lu'])} UTC" if e.get("lu") else "")
        print(_plier(f"- {nom} ({rythme}) : {suite}"))
    return 0


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cmd = argv[1] if len(argv) > 1 else "rapport"
    if cmd == "passage":
        passage(dire=print, tout="--tout" in argv)
        print()
        print(rapport(), end="")
        return 0
    if cmd == "rapport":
        chemin = _chemin("rapport.txt")
        if not os.path.isfile(chemin):
            print("Pas encore de relevé. Lance : python3 argent_monde.py passage")
            return 1
        with open(chemin, encoding="utf-8") as f:
            print(f.read(), end="")
        return 0
    if cmd == "etat":
        return cmd_etat()
    print("Commandes : passage [--tout], rapport, etat")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
