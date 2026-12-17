#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""argent_monde.py — l'agent n° 1071 : l'argent du monde (17/12/2026, elargi le meme jour).

UN SEUL AGENT, OBSERVATION SEULE. Il lit des compteurs publics sur les grands reservoirs d'argent de la planete, et
il ecrit un compte rendu en francais simple : ce qui grossit, ce qui fond, ou l'argent semble aller. Il n'ouvre rien,
ne propose aucun ordre, n'importe aucun module du bot, ne lit ni ne touche aucun fichier du bot, et n'ecrit que dans
agents_mille_etat/argent_monde/. Bibliotheque standard seulement.

Ce qu'il regarde, et chez qui (chaque source peut tomber sans gener les autres) :
  ROBINETS      bilans de six grandes banques centrales, taux directeurs de toutes celles que suit la Banque des
                reglements internationaux (BRI), avec le compte de celles qui baissent ou montent leur taux
  LIQUIDITE AMERICAINE   argent gare chaque soir a la Reserve federale et taux au jour le jour (Reserve federale de
                New York), compte courant du Tresor americain, fonds monetaires (Bureau de la recherche financiere)
  MONNAIE       M2 des Etats-Unis (Reserve federale), M3 de la zone euro (Banque centrale europeenne), monnaie et
                production du monde (Banque mondiale, une fois par an)
  DETTES        tout le credit aux Etats, aux menages et aux entreprises, monde et grandes zones (BRI)
  ACTIONS       quatorze places et onze secteurs (cours de Yahoo Finance), valeur de toutes les entreprises cotees
                et actions echangees en un an (Banque mondiale)
  OBLIGATIONS   dette des Etats-Unis au jour le jour (Tresor americain), taux de 3 mois a 30 ans, obligations du
                monde, credit aux entreprises risquees et aux pays emergents
  MATIERES      or (jeton PAXG chez Kraken), argent metal, cuivre, petrole, gaz, ble
  MONNAIES      dollar et euro contre toutes les monnaies (BRI), grandes paires
  IMMOBILIER    prix des logements (BRI), immobilier cote
  FRONTIERES    credit en dollars et en euros hors de leur zone, prets des banques d'un pays a l'autre (BRI),
                investissements entre pays et argent envoye par les migrants (Banque mondiale)
  PARIS FINANCIERS   produits derives de gre a gre (BRI, deux fois par an)
  GROS ACTEURS  positions des fonds sur les marches a terme americains (autorite americaine des marches a terme)
  PEUR          indice de peur des actions, indice de peur et d'avidite des cryptos
  CRYPTOS       valeur totale, part du bitcoin et de l'ether, largeur du marche, bitcoins des entreprises cotees
                (CoinGecko), bitcoin, ether et contrats sans echeance (Kraken), monnaies stables, finance
                decentralisee et echanges decentralises (DefiLlama), volume deplace sur le reseau bitcoin, echanges
                du jour sur les cryptos, les monnaies stables et leurs produits derives (CoinMarketCap)

LES CLES, TOUTES FACULTATIVES. Une cle ne sert qu'a lire, elle ne part que vers la maison qui l'a donnee, et elle
n'est jamais ecrite dans un compte rendu :
  fred            la seule qui ouvre des compteurs de plus (source eteinte tant qu'elle n'est pas posee) : Reserve
                  federale de Saint-Louis, bilan et reserves de la Reserve federale, liquidite nette, supplement de
                  taux du credit risque, tension financiere, banques et menages americains
  coingecko       cle de demonstration : moins de refus « trop de demandes »
  coinmarketcap   rien de plus aujourd'hui : les volumes se lisent deja par la porte sans cle de la maison

Ce qu'il ne peut pas voir est ecrit dans son compte rendu : personne ne mesure « tout » l'argent en direct. Certains
compteurs sont du jour, d'autres du mois, du trimestre ou de l'annee : chaque ligne porte sa date.

  python3 argent_monde.py passage     # lit les sources dont c'est l'heure, affiche l'essentiel
  python3 argent_monde.py resume      # l'essentiel du dernier releve, sans rien demander a personne
  python3 argent_monde.py rapport     # le compte rendu complet ; « rapport cryptos » : une seule partie
  python3 argent_monde.py etat        # les sources une par une : lue quand, en panne, eteinte
  python3 argent_monde.py cles        # quelles cles sont posees (jamais leur valeur)
  python3 argent_monde.py cle fred    # poser une cle, saisie cachee ; « cle fred --retirer » pour l'enlever
  python3 argent_monde.py passage --tout   # relit toutes les sources, meme celles qui ne sont pas dues

Reglages : ARGENT_MONDE_PAUSE_S (1 seconde entre deux demandes), ARGENT_MONDE_DELAI_S (20 secondes d'attente au
plus), ARGENT_MONDE_ATTENTE_S (8 secondes avant l'unique nouvelle tentative quand une maison repond « trop de
demandes »), ARGENT_MONDE_BUDGET_S (300 secondes par passage, le reste attend le passage suivant). Cles : ARGENT_CLE_FRED,
ARGENT_CLE_COINGECKO, ARGENT_CLE_COINMARKETCAP, ou le fichier cles.json du dossier de l'agent (lisible par toi seul).
"""
import calendar
import csv
import getpass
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
ATTENTE_S = float(os.environ.get("ARGENT_MONDE_ATTENTE_S", "8"))    # attente avant de reessayer apres un « trop de demandes »
BUDGET_S = float(os.environ.get("ARGENT_MONDE_BUDGET_S", "300"))   # au-dela, les sources restantes attendent le passage suivant
OCTETS_MAX = 12 * 1024 * 1024
LARGEUR = 58
HEURE, JOUR = 3600, 86400
REESSAI_S = 3 * HEURE              # une source en panne n'est pas redemandee avant trois heures
JOURNAL_JOURS = 400
LOT_YAHOO = 20                     # Yahoo refuse plus de vingt cours dans une meme demande

# Les seules maisons auxquelles cet agent a le droit de parler. Toute autre adresse est refusee, meme sur renvoi.
HOTES = ("stats.bis.org", "data-api.ecb.europa.eu", "www.federalreserve.gov", "api.fiscaldata.treasury.gov",
         "api.worldbank.org", "query1.finance.yahoo.com", "api.kraken.com", "api.coingecko.com",
         "stablecoins.llama.fi", "api.llama.fi", "markets.newyorkfed.org", "data.financialresearch.gov",
         "api.alternative.me", "futures.kraken.com", "publicreporting.cftc.gov", "api.blockchain.info",
         "api.stlouisfed.org", "pro-api.coinmarketcap.com")

# Les cles : nom -> (variable d'environnement, ce qu'elle ajoute, ou la creer). Une cle ne part que vers sa maison.
CLES = {
    "fred": ("ARGENT_CLE_FRED", "Réserve fédérale de Saint-Louis (FRED) : bilan de la Réserve fédérale, liquidité "
             "nette, crédit risqué, tension financière, banques et ménages américains",
             "https://fred.stlouisfed.org/docs/api/api_key.html"),
    "coingecko": ("ARGENT_CLE_COINGECKO", "CoinGecko, clé de démonstration : moins de refus « trop de demandes »",
                  "https://www.coingecko.com/en/api/pricing"),
    "coinmarketcap": ("ARGENT_CLE_COINMARKETCAP", "CoinMarketCap : rien de plus aujourd'hui, les volumes se lisent "
                      "déjà sans clé ; utile seulement si la porte sans clé se ferme",
                      "https://coinmarketcap.com/api/pricing/"),
}
HOTE_CLE = {"fred": "api.stlouisfed.org", "coingecko": "api.coingecko.com", "coinmarketcap": "pro-api.coinmarketcap.com"}

BRI = "https://stats.bis.org/api/v2/data/dataflow/BIS/"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1y&interval=1d"
YAHOO_LOT = "https://query1.finance.yahoo.com/v8/finance/spark?symbols=%s&range=1y&interval=1d"
KRAKEN = "https://api.kraken.com/0/public/OHLC?pair=%s&interval=1440"
BANQUE_MONDIALE = "https://api.worldbank.org/v2/country/WLD/indicator/%s?format=json&mrnev=3"
FRED = "https://api.stlouisfed.org/fred/series/observations?series_id=%s&file_type=json&sort_order=desc&limit=%d"
CFTC = "https://publicreporting.cftc.gov/resource/%s.json?$select=report_date_as_yyyy_mm_dd,cftc_contract_market_code," \
       "%s&$where=cftc_contract_market_code%%20in(%s)&$order=report_date_as_yyyy_mm_dd%%20DESC&$limit=%d"
COINGECKO = "https://api.coingecko.com/api/v3/"
URLS = {
    "credit": BRI + "WS_TC/2.0/Q.5A+US+CN+XM+JP.C+G+H+N.A.M+N.USD.A?lastNObservations=6&format=csv",
    "bilans": BRI + "WS_CBTA/1.0/M.US+XM+JP+CN+GB+CH.B.USD+XDC.USD+_Z.B?lastNObservations=14&format=csv",
    "taux": BRI + "WS_CBPOL/1.0/M.*?lastNObservations=14&format=csv",
    "dollar": BRI + "WS_EER/1.0/D.N.B.US+XM?lastNObservations=270&format=csv",
    "immobilier": BRI + "WS_SPP/1.0/Q.XW+5R+4T.R.628?lastNObservations=6&format=csv",
    "dollars_dehors": BRI + "WS_GLI/1.0/Q.USD+EUR.3P.N.A.I.B.USD+EUR?lastNObservations=6&format=csv",
    "banques_monde": BRI + "WS_GLI/1.0/Q.TO1.5J.A.B.I.A.USD?lastNObservations=6&format=csv",
    "derives": BRI + "WS_OTC_DERIV2/1.0/H.A+D.A.A.5J.A.5J.A.TO1.TO1.A.A.3.C?lastNObservations=4&format=csv",
    "m3_euro": "https://data-api.ecb.europa.eu/service/data/BSI/M.U2.Y.V.M30.X.1.U2.2300.Z01.E"
               "?format=csvdata&lastNObservations=14",
    "m2_usa": "https://www.federalreserve.gov/datadownload/Output.aspx?rel=H6&series=798e2796917702a5f8423426ba7e6b42"
              "&lastobs=14&from=&to=&filetype=csv&label=include&layout=seriescolumn",
    "dette_usa": "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny"
                 "?sort=-record_date&page%5Bsize%5D=300&fields=record_date,tot_pub_debt_out_amt",
    "compte_tresor": "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/"
                     "operating_cash_balance?sort=-record_date&page%5Bsize%5D=300&fields=record_date,account_type,"
                     "open_today_bal,close_today_bal&filter=account_type:eq:Treasury%20General%20Account%20(TGA)"
                     "%20Closing%20Balance",
    "pension": "https://markets.newyorkfed.org/api/rp/reverserepo/propositions/search.json?startDate=%s",
    "jour_le_jour": "https://markets.newyorkfed.org/api/rates/secured/sofr/last/270.json",
    "fonds_monetaires": "https://data.financialresearch.gov/v1/series/timeseries?mnemonic=MMF-MMF_TOT-M&start_date=%s",
    "cryptos": COINGECKO + "global",
    "largeur": COINGECKO + "coins/markets?vs_currency=usd&order=market_cap_desc&per_page=100&page=1"
                           "&price_change_percentage=7d,30d",
    "tresoreries": COINGECKO + "companies/public_treasury/bitcoin",
    "essai_coingecko": COINGECKO + "ping",
    "stables": "https://stablecoins.llama.fi/stablecoincharts/all",
    "stables_detail": "https://stablecoins.llama.fi/stablecoins?includePrices=false",
    "stables_chaines": "https://stablecoins.llama.fi/stablecoinchains",
    "defi": "https://api.llama.fi/v2/historicalChainTvl",
    "chaines": "https://api.llama.fi/v2/chains",
    "echanges": "https://api.llama.fi/overview/dexs?excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true",
    "peur": "https://api.alternative.me/fng/?limit=400",
    "contrats": "https://futures.kraken.com/derivatives/api/v3/tickers",
    "reseau_bitcoin": "https://api.blockchain.info/charts/estimated-transaction-volume-usd"
                      "?timespan=1year&format=json&sampled=true",
    "coinmarketcap": "https://pro-api.coinmarketcap.com/v1/global-metrics/quotes/latest",
    "coinmarketcap_libre": "https://pro-api.coinmarketcap.com/public-api/v1/global-metrics/quotes/latest",
}

HORIZONS = {"jour": (("1 sem.", 7), ("1 mois", 30), ("3 mois", 91), ("1 an", 365)),
            "mois": (("1 mois", 30), ("3 mois", 91), ("1 an", 365)),
            "trimestre": (("3 mois", 91), ("1 an", 365)),
            "semestre": (("6 mois", 182), ("1 an", 365)),
            "an": (("1 an", 365),)}
ECARTS_EN_POINTS = ("taux", "solde")       # pour ces genres, l'ecart est une difference, pas un pourcentage
MOIS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
ZONES = {"US": "États-Unis", "XM": "zone euro", "JP": "Japon", "CN": "Chine", "GB": "Royaume-Uni", "CH": "Suisse",
         "XW": "monde", "5R": "pays riches", "4T": "pays émergents"}

NE_VOIT_PAS = (
    "l'argent placé hors des marchés (entreprises non cotées, prêts privés, objets d'art)",
    "la valeur totale des logements et des terres : seuls les prix sont suivis",
    "les billets gardés chez soi et l'argent caché",
    "les paris financiers passés sur les marchés organisés, et les fonds de placement à court terme hors des "
    "États-Unis",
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


def _ecrire(chemin, texte, prive=False):
    """Ecrit d'un seul geste (fichier provisoire puis remplacement). prive : lisible par son proprietaire seulement."""
    os.makedirs(_dans_dossier(DOSSIER), exist_ok=True)
    provisoire = _dans_dossier(chemin + ".tmp")
    if prive:
        descripteur = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.fchmod(descripteur, 0o600)               # meme si un vieux fichier provisoire trainait avec d'autres droits
        f = os.fdopen(descripteur, "w", encoding="utf-8")
    else:
        f = open(provisoire, "w", encoding="utf-8")
    with f:
        f.write(texte)
    os.replace(provisoire, _dans_dossier(chemin))


def _ecrire_json(chemin, donnees):
    _ecrire(chemin, json.dumps(donnees, ensure_ascii=False, separators=(",", ":")))


# ------------------------------------------------------------------ les cles (facultatives, jamais affichees)
class CleAbsente(Exception):
    pass


def cle_de(nom):
    """La cle posee pour une maison : variable d'environnement d'abord, sinon le fichier de l'agent. '' si absente.
    L'agent ne lit jamais le fichier de reglages du bot."""
    valeur = (os.environ.get(CLES[nom][0]) or "").strip()
    if not valeur:
        valeur = str((_lire_json(_chemin("cles.json"), {}) or {}).get(nom) or "").strip()
    return valeur


def origine_cle(nom):
    if (os.environ.get(CLES[nom][0]) or "").strip():
        return "variable d'environnement"
    if str((_lire_json(_chemin("cles.json"), {}) or {}).get(nom) or "").strip():
        return "fichier de l'agent"
    return ""


def poser_cle(nom, valeur):
    """Range (ou retire, si valeur vide) une cle dans cles.json, lisible par son proprietaire seulement."""
    if nom not in CLES:
        raise ValueError("clé inconnue : " + str(nom))
    cles = _lire_json(_chemin("cles.json"), {}) or {}
    if valeur:
        cles[nom] = str(valeur).strip()
    else:
        cles.pop(nom, None)
    _ecrire(_chemin("cles.json"), json.dumps(cles), prive=True)


def _masquer(texte):
    """Retire toute cle d'un texte avant qu'il soit ecrit ou affiche."""
    t = str(texte)
    for nom in CLES:
        valeur = cle_de(nom)
        if valeur:
            t = t.replace(valeur, "***").replace(urllib.parse.quote(valeur, safe=""), "***")
    return re.sub(r"(?i)(api_key|x_cg_demo_api_key)=[^&\s]+", r"\1=***", t)


def _avec_cle(url, nom):
    """L'adresse et les en-tetes munis de la cle. La cle ne part que vers la maison qui l'a donnee."""
    valeur = cle_de(nom)
    if not valeur:
        raise CleAbsente(nom)
    if (urllib.parse.urlsplit(url).hostname or "") != HOTE_CLE[nom]:
        raise PermissionError("clé refusée pour cette adresse")
    if nom == "fred":
        return url + "&api_key=" + urllib.parse.quote(valeur, safe=""), None
    if nom == "coingecko":
        return url, {"x-cg-demo-api-key": valeur}
    return url, {"X-CMC_PRO_API_KEY": valeur, "Accept": "application/json"}


# ------------------------------------------------------------------ transport (lecture seule, maisons permises)
def hote_permis(url):
    p = urllib.parse.urlsplit(url)
    return p.scheme == "https" and (p.hostname or "") in HOTES


class _Renvois(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not hote_permis(newurl):
            raise urllib.error.URLError("renvoi refusé vers une adresse non permise")
        depart = urllib.parse.urlsplit(req.full_url).hostname or ""
        if depart in HOTE_CLE.values() and (urllib.parse.urlsplit(newurl).hostname or "") != depart:
            raise urllib.error.URLError("renvoi refusé : une clé ne quitte pas sa maison")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _transport(url, delai=None, entetes=None):
    """Une lecture simple (GET). Le seul endroit du module qui parle au reseau."""
    if not hote_permis(url):
        raise PermissionError("adresse non permise : " + _masquer(url))
    tetes = {"User-Agent": "Mozilla/5.0 (compatible; agent-ia/1.0; lecture seule)", "Accept": "*/*"}
    tetes.update(entetes or {})
    demande = urllib.request.Request(url, headers=tetes)
    with urllib.request.build_opener(_Renvois).open(demande, timeout=delai or DELAI_S) as r:
        return r.read(OCTETS_MAX).decode("utf-8", errors="replace")


class _Lecteur:
    """Compte les demandes et laisse une pause entre deux : l'agent ne presse personne."""

    def __init__(self, maintenant=None):
        self.demandes = 0
        self.maintenant = float(maintenant or time.time())
        self.detail = ""

    def __call__(self, url, pour=None):
        entetes = None
        if pour:
            url, entetes = _avec_cle(url, pour)
        elif (urllib.parse.urlsplit(url).hostname or "") == HOTE_CLE["coingecko"] and cle_de("coingecko"):
            pour = "coingecko"
            url, entetes = _avec_cle(url, pour)
        for essai in (1, 2):
            if self.demandes and PAUSE_S > 0:
                time.sleep(PAUSE_S)
            self.demandes += 1
            try:
                return _transport(url, entetes=entetes) if entetes else _transport(url)
            except urllib.error.HTTPError as ex:
                if ex.code == 429 and essai == 1:           # « trop de demandes » : attendre, puis une seule nouvelle tentative
                    time.sleep(ATTENTE_S)
                    continue
                if pour and ex.code in (400, 401, 403):
                    raise ValueError(f"refus de la maison (code {ex.code}) : clé à vérifier") from None
                raise


# ------------------------------------------------------------------ dates et variations
def _jour_de(periode):
    """Le jour (compte depuis 1970) d'une periode : 2026, 2026-10, 2026-Q2, 2026-S1, 2026-12-15."""
    p = str(periode).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", p)
    if m:
        a, mo, j = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"^(\d{4})-Q([1-4])$", p)
        if m:
            a, mo, j = int(m.group(1)), int(m.group(2)) * 3, 28
        else:
            m = re.match(r"^(\d{4})-S([12])$", p)
            if m:
                a, mo, j = int(m.group(1)), int(m.group(2)) * 6, 28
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
    m = re.match(r"^(\d{4})-S([12])$", p)
    if m:
        return ("1er", "2e")[int(m.group(2)) - 1] + " sem. " + m.group(1)
    m = re.match(r"^(\d{4})-(\d{2})$", p)
    if m:
        return MOIS[int(m.group(2)) - 1] + " " + m.group(1)
    return p


def _periode_du(horodatage):
    return time.strftime("%Y-%m-%d", time.gmtime(float(horodatage)))


def variations(serie, rythme, genre="quantite"):
    """Ecart entre le dernier point et le point d'il y a une semaine, un mois, trois mois, un an. En pour cent, sauf
    pour un taux ou un solde (en points). None quand la serie ne remonte pas assez loin ou qu'aucun point n'est
    assez proche."""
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
        if genre in ECARTS_EN_POINTS:
            sortie[nom] = round(dernier - avant, 3)
        else:
            sortie[nom] = round((dernier / avant - 1) * 100, 3) if avant else None
    return sortie


def compteur(cle, reservoir, nom, serie, rythme, genre, seuil, source, unite="", taille_md=None, pour_verdict=None,
             note=""):
    """Une ligne du compte rendu. `serie` : liste de (periode, valeur), dans n'importe quel ordre.
    genre : quantite (une somme qui grossit ou fond), prix (un cours), taux (en pour cent), indice, solde (une
    position nette, qui peut etre negative).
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
            "genre": genre, "seuil": seuil, "source": source, "unite": unite, "note": note,
            "taille_md": valeur if taille_md is True else taille_md, "verdict": pour_verdict,
            "var": variations(propre, rythme, genre)}


def fait(cle, reservoir, texte, date, source, pour_verdict=None, valeur=None):
    """Une ligne en toutes lettres (un decompte, une repartition), sans tendance chiffree."""
    return {"cle": cle, "reservoir": reservoir, "nom": texte, "valeur": valeur, "date": str(date), "rythme": "jour",
            "genre": "fait", "seuil": 0, "source": source, "unite": "", "note": "", "taille_md": None,
            "verdict": pour_verdict, "var": {}}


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


def _yahoo_lot(texte):
    """Plusieurs cours dans une seule reponse : {symbole: [(jour, cours)]}."""
    d = json.loads(texte)
    if not isinstance(d, dict):
        raise ValueError("réponse inattendue")
    series = {}
    for symbole, r in d.items():
        if isinstance(r, dict) and r.get("timestamp") and r.get("close"):
            points = [(_periode_du(t), c) for t, c in zip(r["timestamp"], r["close"]) if c is not None]
            if points:
                series[symbole] = points
    if not series:
        raise ValueError("aucun cours")
    return series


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


def _aujourdhui(lire):
    return _periode_du(getattr(lire, "maintenant", None) or time.time())


def _il_y_a(lire, jours):
    return _periode_du((getattr(lire, "maintenant", None) or time.time()) - jours * JOUR)


def _au_carnet(compteurs):
    """Ces compteurs n'ont pas d'historique chez leur source : l'agent tient son propre carnet, un point par jour."""
    for c in compteurs:
        c["journal"] = True
    return compteurs


def _parts(paires, combien=4):
    """« Ethereum 49 %, Tron 34 % » a partir de (nom, somme)."""
    total = sum(v for _, v in paires)
    if total <= 0:
        raise ValueError("total nul")
    tete = sorted(paires, key=lambda x: -x[1])[:combien]
    return ", ".join(f"{n}{INSECABLE}{v / total * 100:.0f}{INSECABLE}%" for n, v in tete)


# ------------------------------------------------------------------ les sources, une fonction chacune
BRI_ = "Banque des règlements internationaux"


def src_credit(lire):
    s = _series_bri(lire(URLS["credit"]), ("BORROWERS_CTY", "TC_BORROWERS", "VALUATION"))
    plan = ((("5A", "C", "M"), "credit_total", "Tout le crédit aux États, ménages et entreprises", "total"),
            (("5A", "G", "N"), "credit_etats", "dont dette des États", None),
            (("5A", "H", "M"), "credit_menages", "dont crédit aux ménages", None),
            (("5A", "N", "M"), "credit_entreprises", "dont crédit aux entreprises", None),
            (("US", "C", "M"), "credit_US", "dont États-Unis (tous emprunteurs)", None),
            (("CN", "C", "M"), "credit_CN", "dont Chine (tous emprunteurs)", None),
            (("XM", "C", "M"), "credit_XM", "dont zone euro (tous emprunteurs)", None),
            (("JP", "C", "M"), "credit_JP", "dont Japon (tous emprunteurs)", None))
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
    c = [compteur("taux_" + z, "robinets", "Taux directeur, " + ZONES[z], s[(z,)], "mois", "taux", 0.1, BRI_, "%")
         for z in ("US", "XM", "JP", "GB", "CN") if (z,) in s]
    # Toutes les banques centrales suivies : combien ont bouge leur taux en trois mois. Les series arretees depuis
    # longtemps (pays passes a l'euro) sont laissees de cote.
    triees = {z: sorted(serie, key=lambda x: _jour_de(x[0])) for (z,), serie in s.items()}
    recent = max(_jour_de(serie[-1][0]) for serie in triees.values())
    baisses = hausses = total = 0
    for serie in triees.values():
        if _jour_de(serie[-1][0]) < recent - 100 or len(serie) < 4:
            continue
        total += 1
        ecart = serie[-1][1] - serie[-4][1]
        baisses += ecart < -0.001
        hausses += ecart > 0.001
    if total >= 3:
        dernier = max((serie[-1][0] for serie in triees.values()), key=_jour_de)
        c.append(fait("taux_monde", "robinets",
                      f"Sur {total} banques centrales, en trois mois : {baisses} ont baissé leur taux, {hausses} "
                      f"l'ont monté, {total - baisses - hausses} n'ont pas bougé", dernier, BRI_, "taux_monde",
                      baisses - hausses))
    return c


def src_dollar(lire):
    s = _series_bri(lire(URLS["dollar"]), ("REF_AREA",))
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
                     s[(z,)], "trimestre", "indice", 0.5, BRI_, "pts", None, "immobilier" if z == "XW" else None)
            for z in ("XW", "5R", "4T") if (z,) in s]


def src_dollars_dehors(lire):
    s = _series_bri(lire(URLS["dollars_dehors"]), ("CURR_DENOM", "UNIT_MEASURE"))
    c = []
    if ("USD", "USD") in s:                                  # millions -> milliards
        c.append(compteur("dollars_dehors", "dehors", "Crédit en dollars hors des États-Unis",
                          [(p, v / 1000.0) for p, v in s[("USD", "USD")]], "trimestre", "quantite", 1.0, BRI_, "Md$",
                          True))
    if ("EUR", "EUR") in s:
        c.append(compteur("euros_dehors", "dehors", "Crédit en euros hors de la zone euro",
                          [(p, v / 1000.0) for p, v in s[("EUR", "EUR")]], "trimestre", "quantite", 1.0, BRI_, "Md€"))
    return c


def src_banques_monde(lire):
    s = _series_bri(lire(URLS["banques_monde"]), ("CURR_DENOM",))
    serie = [(p, v / 1000.0) for p, v in next(iter(s.values()))]
    return [compteur("banques_monde", "dehors", "Prêts des banques d'un pays à l'autre, monde entier", serie,
                     "trimestre", "quantite", 1.0, BRI_, "Md$", True)]


def src_derives(lire):
    s = _series_bri(lire(URLS["derives"]), ("DER_TYPE",))
    c = []
    if ("D",) in s:
        c.append(compteur("derives_valeur", "derives", "Produits dérivés de gré à gré, ce qu'ils valent sur le marché",
                          [(p, v / 1000.0) for p, v in s[("D",)]], "semestre", "quantite", 3.0, BRI_, "Md$", True))
    if ("A",) in s:
        c.append(compteur("derives_engages", "derives", "Sommes sur lesquelles portent ces contrats (rien n'est "
                          "versé à cette hauteur)", [(p, v / 1000.0) for p, v in s[("A",)]], "semestre", "quantite",
                          3.0, BRI_, "Md$"))
    return c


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
                     "Banque mondiale", "Md$", True),
            compteur("production_monde", "monnaie", "Pour comparer : tout ce que le monde produit en un an",
                     [(a, v / 1e9) for a, v in production.items()], "an", "quantite", 2.0, "Banque mondiale", "Md$",
                     True)]


def _src_banque_mondiale(cle, reservoir, nom, indicateur, seuil, taille=None):
    def lire_un(lire):
        serie = [(a, v / 1e9) for a, v in _banque_mondiale(lire(BANQUE_MONDIALE % indicateur))]
        return [compteur(cle, reservoir, nom, serie, "an", "quantite", seuil, "Banque mondiale", "Md$", taille)]
    return lire_un


# cle, reservoir, nom, symbole, genre, seuil, unite, verdict
GROUPES_YAHOO = {
    "bourses": (
        ("actions_monde", "actions", "Actions du monde", "ACWI", "prix", 2.0, "$", "actions"),
        ("actions_usa", "actions", "Actions des États-Unis", "^GSPC", "prix", 2.0, "pts", None),
        ("actions_techno", "actions", "Valeurs technologiques américaines", "^IXIC", "prix", 2.5, "pts", None),
        ("actions_petites", "actions", "Petites entreprises américaines", "^RUT", "prix", 2.5, "pts", None),
        ("actions_europe", "actions", "Actions d'Europe", "^STOXX50E", "prix", 2.0, "pts", None),
        ("actions_allemagne", "actions", "Actions d'Allemagne", "^GDAXI", "prix", 2.0, "pts", None),
        ("actions_france", "actions", "Actions de France", "^FCHI", "prix", 2.0, "pts", None),
        ("actions_royaume_uni", "actions", "Actions du Royaume-Uni", "^FTSE", "prix", 2.0, "pts", None),
        ("actions_japon", "actions", "Actions du Japon", "^N225", "prix", 2.0, "pts", None),
        ("actions_hong_kong", "actions", "Actions de Hong Kong", "^HSI", "prix", 2.5, "pts", None),
        ("actions_chine", "actions", "Actions de Chine (Shanghai)", "000001.SS", "prix", 2.5, "pts", None),
        ("actions_inde", "actions", "Actions d'Inde", "^NSEI", "prix", 2.0, "pts", None),
        ("actions_bresil", "actions", "Actions du Brésil", "^BVSP", "prix", 2.5, "pts", None),
        ("actions_emergents", "actions", "Actions des pays émergents", "EEM", "prix", 2.0, "$", None)),
    "secteurs": (
        ("secteur_techno", "secteurs", "Technologie", "XLK", "prix", 2.0, "$", None),
        ("secteur_finance", "secteurs", "Finance", "XLF", "prix", 2.0, "$", None),
        ("secteur_energie", "secteurs", "Énergie", "XLE", "prix", 2.0, "$", None),
        ("secteur_sante", "secteurs", "Santé", "XLV", "prix", 2.0, "$", None),
        ("secteur_industrie", "secteurs", "Industrie", "XLI", "prix", 2.0, "$", None),
        ("secteur_loisir", "secteurs", "Consommation de loisir", "XLY", "prix", 2.0, "$", None),
        ("secteur_courant", "secteurs", "Consommation courante", "XLP", "prix", 2.0, "$", None),
        ("secteur_eau", "secteurs", "Eau, gaz, électricité", "XLU", "prix", 2.0, "$", None),
        ("secteur_materiaux", "secteurs", "Matériaux", "XLB", "prix", 2.0, "$", None),
        ("secteur_immobilier", "secteurs", "Immobilier", "XLRE", "prix", 2.0, "$", None),
        ("secteur_communication", "secteurs", "Communication", "XLC", "prix", 2.0, "$", None)),
    "obligations": (
        ("obligations_monde", "obligations", "Obligations du monde", "BNDW", "prix", 1.0, "$", "obligations"),
        ("dette_longue", "obligations", "Dette américaine à plus de 20 ans", "TLT", "prix", 2.0, "$", None),
        ("taux_3_mois", "obligations", "Taux à 3 mois des États-Unis", "^IRX", "taux", 0.15, "%", None),
        ("taux_5_ans", "obligations", "Taux à 5 ans des États-Unis", "^FVX", "taux", 0.15, "%", None),
        ("taux_10_ans", "obligations", "Taux à 10 ans des États-Unis", "^TNX", "taux", 0.15, "%", None),
        ("taux_30_ans", "obligations", "Taux à 30 ans des États-Unis", "^TYX", "taux", 0.15, "%", None),
        ("credit_solide", "credit", "Obligations d'entreprises solides", "LQD", "prix", 1.0, "$", None),
        ("credit_risque", "credit", "Obligations d'entreprises risquées", "HYG", "prix", 1.0, "$", "credit_risque"),
        ("credit_emergents", "credit", "Obligations des pays émergents", "EMB", "prix", 1.0, "$", None)),
    "matieres": (
        ("petrole", "matieres", "Pétrole (le baril)", "CL=F", "prix", 4.0, "$", "petrole"),
        ("gaz", "matieres", "Gaz naturel", "NG=F", "prix", 6.0, "$", None),
        ("argent_metal", "matieres", "Argent métal (l'once)", "SI=F", "prix", 3.0, "$", None),
        ("cuivre", "matieres", "Cuivre (la livre)", "HG=F", "prix", 3.0, "$", None),
        ("ble", "matieres", "Blé (le boisseau)", "ZW=F", "prix", 4.0, "cents", None)),
    "devises": (
        ("dollar_six", "dollar", "Le dollar contre six grandes monnaies", "DX-Y.NYB", "indice", 1.0, "pts", None),
        ("euro_dollar", "dollar", "Un euro en dollars", "EURUSD=X", "prix", 1.0, "$", None),
        ("livre_dollar", "dollar", "Une livre sterling en dollars", "GBPUSD=X", "prix", 1.0, "$", None),
        ("dollar_yen", "dollar", "Un dollar en yens", "JPY=X", "prix", 1.0, "yens", None),
        ("dollar_yuan", "dollar", "Un dollar en yuans", "CNY=X", "prix", 0.5, "yuans", None),
        ("dollar_franc", "dollar", "Un dollar en francs suisses", "CHF=X", "prix", 1.0, "francs", None)),
    "divers": (
        ("vix", "humeur", "Peur sur les actions américaines (indice VIX)", "^VIX", "taux", 3.0, "pts", "vix"),
        ("immobilier_cote", "immobilier", "Immobilier coté du monde", "REET", "prix", 2.0, "$", None),
        ("immobilier_cote_usa", "immobilier", "Immobilier coté des États-Unis", "VNQ", "prix", 2.0, "$", None),
        ("non_cote", "actions", "Sociétés qui placent dans le non coté", "PSP", "prix", 2.0, "$", None),
        ("fonds_bitcoin", "cryptos", "Fonds bitcoin coté à New York (IBIT)", "IBIT", "prix", 5.0, "$", None)),
}
assert all(len(g) <= LOT_YAHOO for g in GROUPES_YAHOO.values())


def _src_yahoo(groupe):
    """Un groupe de cours en une seule demande. Si elle echoue, les seules lignes du verdict sont relues une a une."""
    def lire_groupe(lire):
        lignes = GROUPES_YAHOO[groupe]
        try:
            series = _yahoo_lot(lire(YAHOO_LOT % ",".join(urllib.parse.quote(l[3], safe="") for l in lignes)))
        except Exception:
            series = {}
            for l in lignes:
                if l[7]:
                    series[l[3]] = _yahoo(lire(YAHOO % urllib.parse.quote(l[3], safe="")))
            if not series:
                raise
        return [compteur(cle, reservoir, nom, series[symbole], "jour", genre, seuil, "Yahoo Finance", unite, None,
                         verdict)
                for cle, reservoir, nom, symbole, genre, seuil, unite, verdict in lignes if series.get(symbole)]
    return lire_groupe


def _src_kraken(cle, reservoir, nom, paire, seuil, verdict=None):
    def lire_un(lire):
        return [compteur(cle, reservoir, nom, _kraken(lire(KRAKEN % paire)), "jour", "prix", seuil, "Kraken", "$", None,
                         verdict)]
    return lire_un


def src_ether(lire):
    return [compteur("ether", "cryptos", "Ether", _kraken(lire(KRAKEN % "ETHUSD")), "jour", "prix", 5.0, "Kraken", "$"),
            compteur("ether_bitcoin", "cryptos", "Un ether en bitcoins", _kraken(lire(KRAKEN % "ETHXBT")), "jour", "prix",
                     4.0, "Kraken", "BTC")]


def src_dette_usa(lire):
    d = json.loads(lire(URLS["dette_usa"]))["data"]
    serie = [(x["record_date"], float(x["tot_pub_debt_out_amt"]) / 1e9) for x in d]
    return [compteur("dette_usa", "obligations", "Dette de l'État américain", serie, "jour", "quantite", 0.5,
                     "Trésor américain", "Md$", True)]


def src_compte_tresor(lire):
    d = json.loads(lire(URLS["compte_tresor"]))["data"]
    serie = [(x["record_date"], float(x["open_today_bal"]) / 1000.0) for x in d
             if str(x.get("open_today_bal") or "null") != "null"]          # millions -> milliards
    return [compteur("compte_tresor", "liquidite", "Compte courant du Trésor américain (ce qu'il garde en caisse)",
                     serie, "jour", "quantite", 8.0, "Trésor américain", "Md$")]


def src_pension(lire):
    d = json.loads(lire(URLS["pension"] % _il_y_a(lire, 400)))["repo"]["operations"]
    par_jour = {}
    for x in d:
        if x.get("operationType") == "Reverse Repo" and x.get("totalAmtAccepted") is not None:
            par_jour[x["operationDate"]] = par_jour.get(x["operationDate"], 0.0) + float(x["totalAmtAccepted"]) / 1e9
    return [compteur("pension", "liquidite", "Argent garé chaque soir à la Réserve fédérale", list(par_jour.items()),
                     "jour", "quantite", 15.0, "Réserve fédérale de New York", "Md$")]


def src_jour_le_jour(lire):
    d = json.loads(lire(URLS["jour_le_jour"]))["refRates"]
    NY = "Réserve fédérale de New York"
    return [compteur("taux_jour", "liquidite", "Taux des prêts d'un jour garantis (SOFR)",
                     [(x["effectiveDate"], x["percentRate"]) for x in d], "jour", "taux", 0.1, NY, "%"),
            compteur("volume_jour", "liquidite", "Sommes prêtées pour un jour sur ce marché",
                     [(x["effectiveDate"], x["volumeInBillions"]) for x in d if x.get("volumeInBillions") is not None],
                     "jour", "quantite", 5.0, NY, "Md$")]


def src_fonds_monetaires(lire):
    d = json.loads(lire(URLS["fonds_monetaires"] % _il_y_a(lire, 500)))
    serie = [(str(p)[:7], float(v) / 1e9) for p, v in d if v is not None]
    return [compteur("fonds_monetaires", "liquidite", "Fonds monétaires des États-Unis (argent placé à très court "
                     "terme)", serie, "mois", "quantite", 1.0, "Bureau de la recherche financière (États-Unis)", "Md$",
                     True)]


def _positions(texte, long_, court):
    d = json.loads(texte)
    if not isinstance(d, list) or not d:
        raise ValueError("réponse inattendue")
    series = {}
    for x in d:
        try:
            solde = float(x[long_]) - float(x[court])
        except (KeyError, TypeError, ValueError):
            continue
        series.setdefault(x["cftc_contract_market_code"], []).append((x["report_date_as_yyyy_mm_dd"][:10], solde))
    if not series:
        raise ValueError("aucune position")
    return series


AUTORITE = "autorité américaine des marchés à terme (CFTC)"
MARCHES_FINANCE = (("133741", "bitcoin", "le bitcoin"), ("13874A", "actions", "les actions américaines"),
                   ("043602", "dette", "la dette américaine à 10 ans"), ("099741", "euro", "l'euro"))
MARCHES_MATIERES = (("088691", "or", "l'or"), ("084691", "argent", "l'argent métal"), ("085692", "cuivre", "le cuivre"),
                    ("067651", "petrole", "le pétrole"))


def _codes(marches):
    return ",".join("%27" + code + "%27" for code, _, _ in marches)


def src_positions_finance(lire):
    champs = "lev_money_positions_long,lev_money_positions_short,asset_mgr_positions_long,asset_mgr_positions_short"
    texte = lire(CFTC % ("gpe5-46if", champs, _codes(MARCHES_FINANCE), 60 * len(MARCHES_FINANCE)))
    fonds = _positions(texte, "lev_money_positions_long", "lev_money_positions_short")
    gerants = _positions(texte, "asset_mgr_positions_long", "asset_mgr_positions_short")
    c = []
    for code, cle, nom in MARCHES_FINANCE:
        if code in fonds:
            c.append(compteur("speculateurs_" + cle, "acteurs", "Fonds spéculatifs sur " + nom, fonds[code], "jour",
                              "solde", 1e12, AUTORITE, "contrats", None, "speculateurs_" + cle))
        if code in gerants:
            c.append(compteur("gerants_" + cle, "acteurs", "Gérants de fonds sur " + nom, gerants[code], "jour", "solde",
                              1e12, AUTORITE, "contrats"))
    return c


def src_positions_matieres(lire):
    texte = lire(CFTC % ("72hh-3qpy", "m_money_positions_long_all,m_money_positions_short_all", _codes(MARCHES_MATIERES),
                         60 * len(MARCHES_MATIERES)))
    fonds = _positions(texte, "m_money_positions_long_all", "m_money_positions_short_all")
    return [compteur("speculateurs_" + cle, "acteurs", "Fonds spéculatifs sur " + nom, fonds[code], "jour", "solde", 1e12,
                     AUTORITE, "contrats") for code, cle, nom in MARCHES_MATIERES if code in fonds]


def src_cryptos(lire):
    d = json.loads(lire(URLS["cryptos"]))["data"]
    jour = _periode_du(d.get("updated_at") or time.time())
    total = float(d["total_market_cap"]["usd"]) / 1e9
    c = [compteur("cryptos_total", "cryptos", "Valeur de toutes les cryptos", [(jour, total)], "jour", "quantite", 5.0,
                  "CoinGecko", "Md$", True, "cryptos_total"),
         compteur("part_bitcoin", "cryptos", "Part du bitcoin dans les cryptos", [(jour, d["market_cap_percentage"]["btc"])],
                  "jour", "taux", 1.0, "CoinGecko", "%")]
    if d["market_cap_percentage"].get("eth") is not None:
        c.append(compteur("part_ether", "cryptos", "Part de l'ether dans les cryptos",
                          [(jour, d["market_cap_percentage"]["eth"])], "jour", "taux", 1.0, "CoinGecko", "%"))
    return _au_carnet(c)


def _est_stable(x):
    symbole = str(x.get("symbol") or "").lower()
    return "usd" in symbole or symbole in ("dai", "eurc", "eurs", "frax") or "dollar" in str(x.get("name") or "").lower()


def src_largeur(lire):
    d = json.loads(lire(URLS["largeur"]))
    if not isinstance(d, list):
        raise ValueError("réponse inattendue")
    pieces = [x for x in d if not _est_stable(x) and x.get("price_change_percentage_30d_in_currency") is not None
              and x.get("price_change_percentage_7d_in_currency") is not None]
    if len(pieces) < 20:
        raise ValueError("trop peu de cryptos")
    n = len(pieces)
    n30 = sum(1 for x in pieces if x["price_change_percentage_30d_in_currency"] > 0)
    n7 = sum(1 for x in pieces if x["price_change_percentage_7d_in_currency"] > 0)
    return _au_carnet([compteur("largeur", "cryptos", "Grosses cryptos en hausse sur 30 jours (hors monnaies stables)",
                                [(_aujourdhui(lire), n30 / n * 100)], "jour", "taux", 10.0, "CoinGecko", "%", None,
                                "largeur", f"{n30} sur {n} ; sur 7 jours : {n7} sur {n}")])


def src_tresoreries(lire):
    d = json.loads(lire(URLS["tresoreries"]))
    note = f"{float(d['market_cap_dominance']):.1f}{INSECABLE}% de tous les bitcoins" \
        if d.get("market_cap_dominance") is not None else ""
    return _au_carnet([compteur("tresoreries", "cryptos", "Bitcoins détenus par des entreprises cotées",
                                [(_aujourdhui(lire), float(d["total_holdings"]))], "jour", "quantite", 1.0, "CoinGecko",
                                "BTC", None, None, note)])


def src_stables(lire):
    d = json.loads(lire(URLS["stables"]))
    serie = [(_periode_du(x["date"]), sum(float(v) for v in x["totalCirculatingUSD"].values()) / 1e9) for x in d[-420:]]
    return [compteur("stables", "cryptos", "Monnaies stables en circulation", serie, "jour", "quantite", 0.5,
                     "DefiLlama", "Md$", True, "stables")]


def src_stables_detail(lire):
    d = json.loads(lire(URLS["stables_detail"]))["peggedAssets"]
    c = []
    for symbole, nom in (("USDT", "dont USDT (Tether)"), ("USDC", "dont USDC (Circle)")):
        x = next((a for a in d if a.get("symbol") == symbole and a.get("pegType") == "peggedUSD"), None)
        if not x:
            continue
        points = [(_aujourdhui(lire), x.get("circulating")), (_il_y_a(lire, 7), x.get("circulatingPrevWeek")),
                  (_il_y_a(lire, 30), x.get("circulatingPrevMonth"))]
        serie = [(p, float(v["peggedUSD"]) / 1e9) for p, v in points if v and v.get("peggedUSD")]
        c.append(compteur("stable_" + symbole, "cryptos", nom, serie, "jour", "quantite", 0.5, "DefiLlama", "Md$"))
    return c


def src_stables_chaines(lire):
    d = json.loads(lire(URLS["stables_chaines"]))
    paires = [(x["name"], sum(float(v) for v in (x.get("totalCirculatingUSD") or {}).values())) for x in d]
    return [fait("stables_chaines", "cryptos", "Où sont les monnaies stables : " + _parts(paires), _aujourdhui(lire),
                 "DefiLlama")]


def src_defi(lire):
    d = json.loads(lire(URLS["defi"]))
    serie = [(_periode_du(x["date"]), float(x["tvl"]) / 1e9) for x in d[-420:]]
    return [compteur("defi", "cryptos", "Argent déposé dans la finance décentralisée", serie, "jour", "quantite", 4.0,
                     "DefiLlama", "Md$", True)]


def src_chaines(lire):
    d = json.loads(lire(URLS["chaines"]))
    paires = [(x["name"], float(x.get("tvl") or 0)) for x in d]
    return [fait("chaines", "cryptos", "Où est l'argent de la finance décentralisée : " + _parts(paires),
                 _aujourdhui(lire), "DefiLlama")]


def src_echanges(lire):
    d = json.loads(lire(URLS["echanges"]))
    c = []
    for cle, nom, total, avant, horizon in (
            ("echanges_7j", "Échanges sur les marchés décentralisés, 7 derniers jours", "total7d", "total14dto7d", "1 sem."),
            ("echanges_30j", "Échanges sur les marchés décentralisés, 30 derniers jours", "total30d", "total60dto30d",
             "1 mois")):
        if d.get(total) is None:
            continue
        x = compteur(cle, "cryptos", nom, [(_aujourdhui(lire), float(d[total]) / 1e9)], "jour", "quantite", 10.0,
                     "DefiLlama", "Md$")
        if d.get(avant):
            x["var"][horizon] = round((float(d[total]) / float(d[avant]) - 1) * 100, 3)     # contre la periode d'avant
        c.append(x)
    if not c:
        raise ValueError("aucun volume")
    return c


def src_peur(lire):
    d = json.loads(lire(URLS["peur"]))["data"]
    mots = {"extreme fear": "peur extrême", "fear": "peur", "neutral": "ni peur ni avidité", "greed": "avidité",
            "extreme greed": "avidité extrême"}
    serie = [(_periode_du(x["timestamp"]), float(x["value"])) for x in d]
    recent = max(d, key=lambda x: float(x["timestamp"]))
    return [compteur("peur_cryptos", "humeur", "Peur et avidité des cryptos (0 : peur, 100 : avidité)", serie, "jour",
                     "taux", 10.0, "alternative.me", "/100", None, "peur_cryptos",
                     mots.get(str(recent.get("value_classification") or "").lower(), ""))]


def src_contrats(lire):
    d = json.loads(lire(URLS["contrats"]))["tickers"]
    total = sum(float(x["openInterest"]) * float(x["markPrice"]) for x in d
                if x.get("tag") == "perpetual" and not x.get("suspended") and x.get("openInterest") and x.get("markPrice"))
    if total <= 0:
        raise ValueError("aucun contrat")
    return _au_carnet([compteur("contrats_kraken", "cryptos", "Paris ouverts sur les contrats sans échéance de Kraken",
                                [(_aujourdhui(lire), total / 1e9)], "jour", "quantite", 10.0, "Kraken", "Md$")])


def src_reseau_bitcoin(lire):
    d = json.loads(lire(URLS["reseau_bitcoin"]))["values"]
    points = sorted((float(x["x"]), float(x["y"])) for x in d if x.get("y") is not None)
    serie = [(_periode_du(points[i][0]), sum(v for _, v in points[i - 6:i + 1]) / 7 / 1e9) for i in range(6, len(points))]
    return [compteur("reseau_bitcoin", "cryptos", "Sommes déplacées chaque jour sur le réseau bitcoin (moyenne de "
                     "7 jours)", serie, "jour", "quantite", 15.0, "blockchain.info", "Md$")]


# ------------------------------------------------------------------ la source a cle (eteinte sans cle)
# cle, reservoir, nom, serie, rythme de la source, diviseur, genre, seuil, unite, taille, verdict
SERIES_FRED = (
    ("fed_bilan", "liquidite", "Bilan de la Réserve fédérale", "WALCL", "semaine", 1000, "quantite", 0.5, "Md$", None,
     None),
    ("fed_reserves", "liquidite", "Réserves des banques à la Réserve fédérale", "WRESBAL", "semaine", 1000, "quantite",
     2.0, "Md$", None, None),
    ("ecart_risque", "credit", "Supplément de taux exigé des entreprises risquées", "BAMLH0A0HYM2", "jour", 1, "taux",
     0.3, "%", None, "ecart_risque"),
    ("ecart_solide", "credit", "Supplément de taux exigé des entreprises solides", "BAMLC0A0CM", "jour", 1, "taux", 0.1,
     "%", None, None),
    ("courbe", "obligations", "Taux à 10 ans moins taux à 2 ans (États-Unis)", "T10Y2Y", "jour", 1, "taux", 0.15, "pt",
     None, None),
    ("taux_reel", "obligations", "Taux à 10 ans, hausse des prix retirée", "DFII10", "jour", 1, "taux", 0.15, "%", None,
     None),
    ("tension_chicago", "humeur", "Tension financière aux États-Unis, indice de Chicago (au-dessus de 0 : tendu)",
     "NFCI", "semaine", 1, "taux", 0.1, "indice", None, "tension"),
    ("tension_saint_louis", "humeur", "Tension des marchés, indice de Saint-Louis (au-dessus de 0 : tendu)", "STLFSI4",
     "semaine", 1, "taux", 0.3, "indice", None, None),
    ("banques_credit", "banques", "Crédit accordé par les banques américaines", "TOTBKCR", "semaine", 1, "quantite", 0.5,
     "Md$", True, None),
    ("banques_depots", "banques", "Dépôts dans les banques américaines", "DPSACBW027SBOG", "semaine", 1, "quantite", 0.5,
     "Md$", True, None),
    ("menages_fortune", "menages", "Fortune nette des ménages américains", "TNWBSHNO", "trimestre", 1000, "quantite",
     1.0, "Md$", True, None),
    ("menages_credit", "menages", "Crédit à la consommation des ménages américains", "TOTALSL", "mois", 1000, "quantite",
     0.5, "Md$", True, None),
)
POINTS_FRED = {"jour": 400, "semaine": 60, "mois": 14, "trimestre": 6}
SAINT_LOUIS = "Réserve fédérale de Saint-Louis"


def _fred(lire, serie, rythme, diviseur=1):
    """Les observations d'une serie. Une valeur manquante (un point) est laissee de cote."""
    d = json.loads(lire(FRED % (serie, POINTS_FRED[rythme]), pour="fred"))["observations"]
    points = []
    for x in d:
        try:
            v = float(x["value"]) / diviseur
        except (TypeError, ValueError):
            continue
        p = str(x["date"])
        if rythme == "trimestre":                           # date de debut du trimestre -> 2026-Q3
            p = f"{p[:4]}-Q{(int(p[5:7]) - 1) // 3 + 1}"
        elif rythme == "mois":
            p = p[:7]
        points.append((p, v))
    if not points:
        raise ValueError("aucune valeur pour " + serie)
    return points


def src_fred(lire):
    """Une serie qui echoue ne fait pas tomber les autres ; si toutes echouent, la source est en panne."""
    c, manques, derniere = [], 0, None
    for cle, reservoir, nom, serie, rythme, diviseur, genre, seuil, unite, taille, verdict in SERIES_FRED:
        try:
            c.append(compteur(cle, reservoir, nom, _fred(lire, serie, rythme, diviseur),
                              "jour" if rythme == "semaine" else rythme, genre, seuil, SAINT_LOUIS, unite, taille, verdict))
        except Exception as ex:
            manques, derniere = manques + 1, ex
    try:                                                    # liquidite nette = bilan - compte du Tresor - argent gare le soir
        bilan = _fred(lire, "WALCL", "semaine", 1000)
        tresor = sorted(_fred(lire, "WTREGEN", "semaine", 1000), key=lambda x: x[0])
        soir = sorted(_fred(lire, "RRPONTSYD", "jour", 1), key=lambda x: x[0])

        def avant(serie, jour):
            passes = [v for p, v in serie if p <= jour]
            return passes[-1] if passes else None
        nette = [(p, v - avant(tresor, p) - avant(soir, p)) for p, v in bilan
                 if avant(tresor, p) is not None and avant(soir, p) is not None]
        c.append(compteur("liquidite_nette", "liquidite", "Liquidité nette (bilan de la Réserve fédérale, moins le "
                          "compte du Trésor, moins l'argent garé le soir)", nette, "jour", "quantite", 1.0, SAINT_LOUIS,
                          "Md$", None, "liquidite_nette"))
    except Exception as ex:
        manques, derniere = manques + 1, ex
    if not c:
        raise derniere
    lire.detail = f"{len(c)} séries sur {len(c) + manques}"
    return c


def src_coinmarketcap(lire):
    """Les volumes du jour. Sans cle, la porte publique de la maison ; avec une cle, sa porte officielle."""
    d = None
    if cle_de("coinmarketcap"):
        try:
            d = json.loads(lire(URLS["coinmarketcap"], pour="coinmarketcap"))["data"]
        except Exception:                # cle refusee ou porte officielle en panne : la porte sans cle prend le relais
            d = None
    if d is None:
        d = json.loads(lire(URLS["coinmarketcap_libre"]))["data"]
    dollars = (d.get("quote") or {}).get("USD") or {}
    jour = str(d.get("last_updated") or dollars.get("last_updated") or "")[:10] or _aujourdhui(lire)
    plan = (("cmc_volume", "Échanges de cryptos en 24 heures", "total_volume_24h"),
            ("cmc_volume_stables", "Échanges de monnaies stables en 24 heures", "stablecoin_volume_24h"),
            ("cmc_volume_derives", "Échanges de produits dérivés de cryptos en 24 heures", "derivatives_volume_24h"),
            ("cmc_volume_defi", "Échanges dans la finance décentralisée en 24 heures", "defi_volume_24h"),
            ("cmc_hors_bitcoin", "Valeur des cryptos hors bitcoin", "altcoin_market_cap"))
    c = []
    for cle, nom, champ in plan:
        v = dollars.get(champ) if dollars.get(champ) is not None else d.get(champ)
        if v:
            c.append(compteur(cle, "cryptos", nom, [(jour, float(v) / 1e9)], "jour", "quantite", 10.0, "CoinMarketCap",
                              "Md$"))
    return _au_carnet(c)


# cle, nom lisible, age minimal entre deux lectures, fonction, cle necessaire (ou rien)
SOURCES = tuple(s if len(s) == 5 else s + (None,) for s in (
    ("credit", "Crédit mondial", 7 * JOUR, src_credit),
    ("bilans", "Bilans des banques centrales", JOUR, src_bilans),
    ("taux", "Taux directeurs", JOUR, src_taux),
    ("pension", "Argent garé à la Réserve fédérale", 6 * HEURE, src_pension),
    ("jour_le_jour", "Prêts d'un jour aux États-Unis", 6 * HEURE, src_jour_le_jour),
    ("compte_tresor", "Compte du Trésor américain", 6 * HEURE, src_compte_tresor),
    ("fonds_monetaires", "Fonds monétaires des États-Unis", JOUR, src_fonds_monetaires),
    ("m2_usa", "Monnaie des États-Unis", JOUR, src_m2_usa),
    ("m3_euro", "Monnaie de la zone euro", JOUR, src_m3_euro),
    ("monnaie_monde", "Monnaie du monde", 7 * JOUR, src_monnaie_monde),
    ("bourse_monde", "Valeur des bourses du monde", 7 * JOUR,
     _src_banque_mondiale("bourse_monde", "actions", "Valeur de toutes les entreprises cotées du monde", "CM.MKT.LCAP.CD",
                          5.0, True)),
    ("actions_echangees", "Actions échangées dans le monde", 7 * JOUR,
     _src_banque_mondiale("actions_echangees", "actions", "Actions échangées en un an dans le monde", "CM.MKT.TRAD.CD",
                          5.0)),
    ("bourses", "Actions du monde", HEURE, _src_yahoo("bourses")),
    ("secteurs", "Secteurs des actions américaines", HEURE, _src_yahoo("secteurs")),
    ("dette_usa", "Dette de l'État américain", 6 * HEURE, src_dette_usa),
    ("obligations", "Obligations et taux", HEURE, _src_yahoo("obligations")),
    ("or", "Or", HEURE, _src_kraken("or", "matieres", "Or (l'once)", "PAXGUSD", 2.0, "or")),
    ("matieres", "Matières premières", HEURE, _src_yahoo("matieres")),
    ("dollar", "Dollar et euro", 6 * HEURE, src_dollar),
    ("devises", "Grandes monnaies", HEURE, _src_yahoo("devises")),
    ("immobilier", "Prix des logements", 7 * JOUR, src_immobilier),
    ("divers", "Peur des actions, immobilier coté", HEURE, _src_yahoo("divers")),
    ("dollars_dehors", "Dollars et euros hors de leur zone", 7 * JOUR, src_dollars_dehors),
    ("banques_monde", "Prêts des banques entre pays", 7 * JOUR, src_banques_monde),
    ("investissements", "Investissements entre pays", 7 * JOUR,
     _src_banque_mondiale("investissements", "dehors", "Investissements d'un pays dans un autre, en un an",
                          "BX.KLT.DINV.CD.WD", 5.0)),
    ("transferts", "Argent envoyé par les migrants", 7 * JOUR,
     _src_banque_mondiale("transferts", "dehors", "Argent envoyé au pays par les migrants, en un an", "BX.TRF.PWKR.CD.DT",
                          3.0)),
    ("derives", "Produits dérivés de gré à gré", 7 * JOUR, src_derives),
    ("positions_finance", "Positions des fonds (finance)", JOUR, src_positions_finance),
    ("positions_matieres", "Positions des fonds (matières)", JOUR, src_positions_matieres),
    ("peur", "Peur et avidité des cryptos", 6 * HEURE, src_peur),
    ("cryptos", "Cryptos (total)", HEURE, src_cryptos),
    ("bitcoin", "Bitcoin", HEURE, _src_kraken("bitcoin", "cryptos", "Bitcoin", "XBTUSD", 5.0, "bitcoin")),
    ("ether", "Ether", HEURE, src_ether),
    ("largeur", "Largeur du marché des cryptos", 6 * HEURE, src_largeur),
    ("tresoreries", "Bitcoins des entreprises cotées", JOUR, src_tresoreries),
    ("contrats", "Contrats sans échéance de Kraken", 6 * HEURE, src_contrats),
    ("stables", "Monnaies stables", 6 * HEURE, src_stables),
    ("stables_detail", "Monnaies stables, une par une", 6 * HEURE, src_stables_detail),
    ("stables_chaines", "Monnaies stables, par réseau", JOUR, src_stables_chaines),
    ("defi", "Finance décentralisée", 6 * HEURE, src_defi),
    ("chaines", "Finance décentralisée, par réseau", JOUR, src_chaines),
    ("echanges", "Échanges décentralisés", 6 * HEURE, src_echanges),
    ("reseau_bitcoin", "Réseau bitcoin", JOUR, src_reseau_bitcoin),
    ("fred", "Réserve fédérale de Saint-Louis", JOUR, src_fred, "fred"),
    ("coinmarketcap", "Volumes de CoinMarketCap", 6 * HEURE, src_coinmarketcap),
))

RESERVOIRS = (("robinets", "LES ROBINETS (banques centrales)"), ("liquidite", "LA LIQUIDITÉ AMÉRICAINE"),
              ("monnaie", "LA MONNAIE"), ("dettes", "LES DETTES"),
              ("credit", "LE CRÉDIT AUX ENTREPRISES ET AUX PAYS ÉMERGENTS"), ("banques", "LES BANQUES AMÉRICAINES"),
              ("menages", "LES MÉNAGES AMÉRICAINS"), ("actions", "LES ACTIONS"),
              ("secteurs", "LES SECTEURS (actions américaines)"), ("obligations", "LES OBLIGATIONS ET LES TAUX"),
              ("matieres", "L'OR ET LES MATIÈRES PREMIÈRES"), ("dollar", "LE DOLLAR ET LES MONNAIES"),
              ("immobilier", "LES LOGEMENTS ET L'IMMOBILIER"), ("dehors", "L'ARGENT QUI PASSE LES FRONTIÈRES"),
              ("derives", "LES PARIS FINANCIERS (produits dérivés)"),
              ("acteurs", "LES GROS ACTEURS (marchés à terme américains)"), ("humeur", "LA PEUR ET LA TENSION"),
              ("cryptos", "LES CRYPTOS"))


def _allumees():
    """Les sources en service : toutes celles qui n'ont pas besoin de cle, et celles dont la cle est posee."""
    return [s for s in SOURCES if not s[4] or cle_de(s[4])]


def _eteintes():
    return [s for s in SOURCES if s[4] and not cle_de(s[4])]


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
    lire = _Lecteur(now)
    allumees = _allumees()
    debut = time.monotonic()
    lues = pannes = remises = 0
    for cle, nom, age, fonction, _besoin in allumees:
        e = etat.get(cle) or {}
        attente = age if e.get("ok") else min(age, REESSAI_S)
        if not tout and e.get("essai") and now - float(e["essai"]) < attente:
            continue
        if time.monotonic() - debut > BUDGET_S:
            remises += 1
            continue
        lire.detail = ""
        try:
            compteurs = fonction(lire)
            if not compteurs:
                raise ValueError("réponse vide")
            _journal(compteurs, journal, now)
            etat[cle] = {"essai": now, "lu": now, "ok": True, "erreur": "", "compteurs": compteurs, "detail": lire.detail}
            lues += 1
        except Exception as ex:
            pannes += 1
            etat[cle] = {"essai": now, "lu": e.get("lu"), "ok": False, "compteurs": e.get("compteurs") or [],
                         "erreur": _masquer(type(ex).__name__ + " : " + str(ex))[:120]}
    _ecrire_json(_chemin("sources.json"), etat)
    _ecrire_json(_chemin("journal.json"), journal)
    texte = rapport(etat, now)
    _ecrire(_chemin("rapport.txt"), texte)
    ok = sum(1 for s in allumees if (etat.get(s[0]) or {}).get("ok"))
    bilan = {"date": _date(now), "heure": now, "lues": lues, "pannes": pannes, "demandes": lire.demandes, "a_jour": ok,
             "sources": len(allumees), "eteintes": len(SOURCES) - len(allumees), "remises": remises}
    _ecrire_json(_chemin("passage.json"), bilan)
    if dire:
        suite = (f", {bilan['eteintes']} {'éteinte' if bilan['eteintes'] == 1 else 'éteintes'} faute de clé" if bilan["eteintes"] else "") + (
            f", {remises} remises au prochain passage" if remises else "")
        dire(f"Agent n° {NUMERO}, {NOM} : {lues} sources lues, {pannes} en panne, {ok} sur {len(allumees)} à jour, "
             f"{lire.demandes} demandes{suite}.")
    return bilan


def _date(horodatage):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(float(horodatage)))


def _compteurs(etat):
    """Tous les compteurs gardes, par cle, avec la date de lecture de leur source."""
    tous = {}
    for cle, _nom, _age, _f, _besoin in _allumees():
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
    # un point-virgule ou un deux-points ne commence jamais une ligne : il reste colle au mot d'avant
    ligne = ligne.replace(" ; ", INSECABLE + "; ").replace(" : ", INSECABLE + ": ")
    retrait = len(ligne) - len(ligne.lstrip(" "))
    suite = " " * (retrait + (2 if ligne.lstrip().startswith("-") else 0))
    return "\n".join(textwrap.wrap(ligne, largeur, subsequent_indent=suite, break_long_words=False))


INSECABLE = "\u00a0"                # espace qui ne se coupe pas : un nombre et son unite restent sur la meme ligne


def _nombre(v, decimales=0):
    return f"{v:,.{decimales}f}".replace(",", INSECABLE).replace("-", "−")


def _valeur(c):
    v, u = c["valeur"], c.get("unite") or ""
    if u in ("Md$", "Md€"):
        return _nombre(v, 0 if abs(v) >= 100 else 1 if abs(v) >= 10 else 2) + INSECABLE + u
    if u in ("%", "pt"):
        return _nombre(v, 2) + INSECABLE + u
    if u == "indice":
        return _nombre(v, 2)
    if u == "/100":
        return _nombre(v) + INSECABLE + "sur" + INSECABLE + "100"
    if u == "contrats":
        return ("acheteurs nets de " if v >= 0 else "vendeurs nets de ") + _nombre(abs(v)) + INSECABLE + u
    if u == "pts":
        return _nombre(v, 1 if abs(v) < 1000 else 0)
    decimales = 0 if abs(v) >= 1000 else 2 if abs(v) >= 10 else 3 if abs(v) >= 1 else 4
    return _nombre(v, decimales) + (INSECABLE + u if u else "")


def _ecart(c, horizon):
    v = (c.get("var") or {}).get(horizon)
    if v is None:
        return None
    if c["genre"] == "solde":
        decimales, suite = 0, ""
    elif c["genre"] == "taux":
        decimales, suite = (0 if c.get("unite") == "/100" else 2), INSECABLE + "pt"
    else:
        decimales, suite = (1 if abs(v) < 1000 else 0), INSECABLE + "%"
    texte = _nombre(abs(v), decimales)
    nul = not texte.strip("0,." + INSECABLE)                # un ecart arrondi a zero ne porte pas de signe
    return ("" if nul else "+" if v > 0 else "−") + texte + suite


def _ligne(c):
    if c.get("genre") == "fait":
        morceaux = [f"- {c['nom']} ({_date_fr(c['date'])})"]
    else:
        note = f", {c['note']}" if c.get("note") else ""
        morceaux = [f"- {c['nom']} : {_valeur(c)}{note} ({_date_fr(c['date'])})"]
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


def _lignes_signaux(compteurs):
    """Les autres signaux, chacun en une ligne : peur, taux, liquidite, credit, gros acteurs, largeur, secteurs."""
    v = _par_verdict(compteurs)
    l = []
    c = v.get("vix")
    if c:
        mot = "calme" if c["valeur"] < 15 else "ordinaire" if c["valeur"] < 25 else "nervosité" if c["valeur"] < 35 \
            else "peur"
        l.append(f"- Peur sur les actions (indice VIX) : {_valeur(c)}, {mot}.")
    c = v.get("peur_cryptos")
    if c:
        l.append(f"- Humeur des cryptos : {_valeur(c)}" + (f", {c['note']}" if c.get("note") else "") + ".")
    c = v.get("taux_monde")
    if c:
        l.append("- " + c["nom"] + ".")
    c = v.get("liquidite_nette")
    if c and sens(c, "1 mois"):
        mot = {"entre": "monte", "sort": "baisse", "stable": "ne bouge presque pas"}[sens(c, "1 mois")]
        l.append(f"- Liquidité nette des États-Unis : {_valeur(c)}, elle {mot} sur un mois ({_ecart(c, '1 mois')}).")
    c = v.get("ecart_risque")
    if c and sens(c, "1 mois"):
        mot = {"entre": "les prêteurs se méfient davantage", "sort": "les prêteurs se détendent",
               "stable": "l'humeur des prêteurs ne change pas"}[sens(c, "1 mois")]
        l.append(f"- Crédit risqué : supplément de taux de {_valeur(c)} ({_ecart(c, '1 mois')} sur un mois), {mot}.")
    c = v.get("tension")
    if c:
        mot = "tendu" if c["valeur"] > 0 else "détendu"
        l.append(f"- Tension financière aux États-Unis : {_valeur(c)}, {mot}.")
    c = v.get("speculateurs_bitcoin")
    if c:
        l.append(f"- Gros acteurs : sur le bitcoin de Chicago, les fonds spéculatifs sont {_valeur(c)}.")
    c = v.get("largeur")
    if c and c.get("note"):
        l.append("- Largeur des cryptos : en hausse sur 30 jours, " + c["note"] + ".")
    secteurs = [(x["var"]["1 mois"], x) for x in compteurs.values()
                if x.get("reservoir") == "secteurs" and (x.get("var") or {}).get("1 mois") is not None]
    if len(secteurs) >= 3:
        secteurs.sort(key=lambda x: x[0])
        tete, queue = secteurs[-1][1], secteurs[0][1]
        l.append(f"- Secteurs américains sur un mois : en tête {tete['nom'].lower()} ({_ecart(tete, '1 mois')}), en "
                 f"queue {queue['nom'].lower()} ({_ecart(queue, '1 mois')}).")
    return l


def _entete(etat, now):
    allumees = _allumees()
    a_jour = sum(1 for s in allumees if (etat.get(s[0]) or {}).get("ok"))
    eteintes = len(SOURCES) - len(allumees)
    return [f"L'ARGENT DU MONDE — agent n° {NUMERO}",
            f"Relevé du {_date_fr(_periode_du(now))} à {time.strftime('%H:%M', time.gmtime(now))} UTC.",
            f"Sources à jour : {a_jour} sur {len(allumees)}" + (f" ; {eteintes} {'éteinte' if eteintes == 1 else 'éteintes'} faute de clé" if eteintes else "")
            + ". Observation seule : cet agent n'ouvre rien."]


def _essentiel(etat, now):
    compteurs = _compteurs(etat)
    l = _entete(etat, now) + ["", "OÙ VA L'ARGENT (sur un mois)"] + _lignes_verdict(compteurs)
    signaux = _lignes_signaux(compteurs)
    if signaux:
        l += ["", "LES SIGNAUX"] + signaux
    return l


def rapport(etat=None, maintenant=None):
    """Le compte rendu complet, plie pour un ecran de telephone. Ne demande rien a personne."""
    now = float(maintenant or time.time())
    if etat is None:
        etat = _lire_json(_chemin("sources.json"), {}) or {}
    compteurs = _compteurs(etat)
    l = _essentiel(etat, now)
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
    pannes = [(nom, etat.get(cle) or {}) for cle, nom, _a, _f, _b in _allumees() if not (etat.get(cle) or {}).get("ok")]
    if pannes:
        l += ["", "SOURCES EN PANNE OU PAS ENCORE LUES"]
        for nom, e in pannes:
            if not e:
                l.append(f"- {nom} : pas encore lue")
            else:
                garde = f"dernier relevé du {_date_fr(_periode_du(e['lu']))}" if e.get("lu") else "donnée introuvable"
                l.append(f"- {nom} : {garde} ({e.get('erreur') or 'sans réponse'})")
    eteintes = _eteintes()
    if eteintes:
        l += ["", "SOURCES ÉTEINTES (une clé gratuite les allume)"]
        l += [f"- {nom} : python3 argent_monde.py cle {besoin}" for _c, nom, _a, _f, besoin in eteintes]
    l += ["", "CE QUE JE NE VOIS PAS"] + ["- " + x for x in NE_VOIT_PAS]
    l += ["", "Personne ne mesure tout l'argent du monde en direct : ces compteurs en donnent les grandes masses, "
              "chacun à sa date. Ils décrivent le passé et ne promettent aucun gain."]
    return "\n".join(_plier(x) for x in l) + "\n"


def court(etat=None, maintenant=None):
    """L'essentiel seulement : ou va l'argent et les signaux. Ne demande rien a personne."""
    if etat is None:
        etat = _lire_json(_chemin("sources.json"), {}) or {}
    b = _lire_json(_chemin("passage.json"), {}) or {}
    l = _essentiel(etat, float(maintenant or b.get("heure") or time.time()))
    l += ["", "Le détail : python3 argent_monde.py rapport"]
    return "\n".join(_plier(x) for x in l) + "\n"


def resume(maintenant=None):
    """Quelques lignes pour le compte rendu des 1000 agents. Ne lit que les fichiers de l'agent."""
    etat = _lire_json(_chemin("sources.json"), None)
    if not etat:
        return []
    l = _lignes_verdict(_compteurs(etat))
    b = _lire_json(_chemin("passage.json"), {}) or {}
    allumees = _allumees()
    a_jour = sum(1 for s in allumees if (etat.get(s[0]) or {}).get("ok"))
    l.append(f"- {a_jour} sources à jour sur {len(allumees)}, relevé du {b.get('date', '?')} UTC ; "
             "détail : python3 argent_monde.py rapport")
    return l


def ligne_etat():
    b = _lire_json(_chemin("passage.json"), None)
    if not b:
        return f"Agent n° {NUMERO} ({NOM}) : pas encore de relevé."
    return (f"Agent n° {NUMERO} ({NOM}) : dernier relevé {b['date']} UTC, {b.get('a_jour', 0)} sources à jour "
            f"sur {b.get('sources', len(_allumees()))}.")


def cmd_etat():
    etat = _lire_json(_chemin("sources.json"), {}) or {}
    print(_fr(ligne_etat()))
    for cle, nom, age, _f, besoin in SOURCES:
        e = etat.get(cle) or {}
        rythme = "toutes les heures" if age <= HEURE else f"toutes les {age // HEURE} h" if age < JOUR else \
            "une fois par jour" if age == JOUR else "une fois par semaine"
        if besoin and not cle_de(besoin):
            suite = f"ÉTEINTE, clé absente (python3 argent_monde.py cle {besoin})"
        elif not e:
            suite = "pas encore lue"
        elif e.get("ok"):
            suite = f"lue le {_date(e['lu'])} UTC" + (f" ({e['detail']})" if e.get("detail") else "")
        else:
            suite = "EN PANNE (" + (e.get("erreur") or "sans réponse") + ")" + (
                f", dernier relevé gardé du {_date(e['lu'])} UTC" if e.get("lu") else "")
        print(_plier(f"- {nom} ({rythme}) : {suite}"))
    return 0


# ------------------------------------------------------------------ commandes des cles
ESSAIS = {"fred": lambda lire: json.loads(lire(FRED % ("WALCL", 2), pour="fred"))["observations"],
          "coingecko": lambda lire: json.loads(lire(URLS["essai_coingecko"], pour="coingecko")),
          "coinmarketcap": lambda lire: json.loads(lire(URLS["coinmarketcap"], pour="coinmarketcap"))["data"]}


def essayer_cle(nom):
    """Une seule demande a la maison de la cle. Renvoie (True, '') ou (False, raison), sans jamais montrer la cle."""
    try:
        ESSAIS[nom](_Lecteur())
        return True, ""
    except Exception as ex:
        return False, _masquer(type(ex).__name__ + " : " + str(ex))[:120]


def cmd_cles():
    print("Les clés de l'agent n° 1071 (aucune valeur n'est affichée)")
    for nom, (variable, usage, lien) in CLES.items():
        origine = origine_cle(nom)
        print(_plier(f"- {nom} : " + (f"posée ({origine})" if origine else "absente")))
        print(_plier(f"  Ce qu'elle ajoute : {usage}."))
        if not origine:
            print(f"  Où la créer : {lien}")
            print(f"  La poser : python3 argent_monde.py cle {nom}")
    return 0


def cmd_cle(argv, saisir=None):
    nom = (argv[2] if len(argv) > 2 else "").lower()
    if nom not in CLES:
        print("Clés possibles : " + ", ".join(CLES) + ". Exemple : python3 argent_monde.py cle fred")
        return 1
    if "--retirer" in argv:
        poser_cle(nom, "")
        print(f"Clé {nom} retirée du fichier de l'agent.")
        return 0
    print(_plier(f"Clé {nom}. {CLES[nom][1]}."))
    print("Où la créer : " + CLES[nom][2])
    valeur = (saisir or getpass.getpass)("Colle la clé puis Entrée (rien ne s'affiche, c'est normal) : ").strip()
    if not valeur:
        print("Rien reçu, rien changé.")
        return 1
    if any(x.isspace() for x in valeur) or not 8 <= len(valeur) <= 200:
        print("Cette saisie ne ressemble pas à une clé (espace, ou longueur inattendue). Rien changé.")
        return 1
    if nom == "fred" and not re.fullmatch(r"[0-9a-z]{32}", valeur):
        print("Une clé FRED fait 32 caractères, lettres minuscules et chiffres. Rien changé.")
        return 1
    poser_cle(nom, valeur)
    print(_plier("Clé rangée dans le dossier de l'agent, lisible par toi seul. Elle n'est écrite nulle part ailleurs."))
    bon, raison = essayer_cle(nom)
    if bon:
        print("Essai : la clé répond.")
    else:
        print(_plier("Essai : la maison ne répond pas comme prévu (" + raison + "). La clé reste rangée ; pour "
                     f"l'enlever : python3 argent_monde.py cle {nom} --retirer"))
    print("Ensuite : python3 argent_monde.py passage")
    return 0 if bon else 2


def cmd_rapport(argv):
    chemin = _chemin("rapport.txt")
    if not os.path.isfile(chemin):
        print("Pas encore de relevé. Lance : python3 argent_monde.py passage")
        return 1
    with open(chemin, encoding="utf-8") as f:
        texte = f.read()
    mot = (argv[2] if len(argv) > 2 else "").lower()
    if mot:                                                 # « rapport cryptos » : seulement les parties dont le titre contient le mot
        parties = [p for p in texte.strip().split("\n\n") if mot in p.split("\n")[0].lower()]
        if not parties:
            print("Aucune partie ne porte ce mot. Parties : " + ", ".join(t.lower() for _c, t in RESERVOIRS))
            return 1
        texte = "\n\n".join(parties) + "\n"
    print(texte, end="")
    return 0


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cmd = argv[1] if len(argv) > 1 else "resume"
    if cmd == "passage":
        passage(dire=print, tout="--tout" in argv)
        print()
        print(court(), end="")
        return 0
    if cmd == "resume":
        if not os.path.isfile(_chemin("sources.json")):
            print("Pas encore de relevé. Lance : python3 argent_monde.py passage")
            return 1
        print(court(), end="")
        return 0
    if cmd == "rapport":
        return cmd_rapport(argv)
    if cmd == "etat":
        return cmd_etat()
    if cmd == "cles":
        return cmd_cles()
    if cmd == "cle":
        return cmd_cle(argv)
    print("Commandes : passage [--tout], resume, rapport [mot], etat, cles, cle <nom> [--retirer]")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
