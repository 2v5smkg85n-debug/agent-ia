#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kraken_reel — suivi de tendance journalier sur Kraken. A BLANC par defaut, REEL seulement sur decision de l'utilisateur.

Module autonome : il n'importe aucun module du bot paper et le bot paper ne l'importe pas. Bibliotheque standard seule.

La strategie (figee par la recherche du 29/11/2026 sur les 649 paires EUR de l'archive Kraken, frais 0,8 % + 0,8 %) :
  - entree : la cloture du jour depasse le plus haut des 20 jours precedents -> achat juste apres 00:00 UTC ;
  - stop : prix d'achat - 2 x ATR 20 jours, pose CHEZ Kraken des que l'achat est execute ;
  - sortie : la cloture du jour passe sous le plus bas des 10 jours precedents -> vente au marche ; pas d'objectif ;
  - filtres : BTC au-dessus de sa moyenne 100 jours (sinon aucune entree), seulement les 20 paires EUR les plus
    echangees (mediane 30 jours, au moins 100 000 EUR par jour), cotees depuis 120 jours, stop entre 1 % et 35 % ;
  - filtre facultatif « oi » (eteint par defaut, « regler oi 1 ») : aucune entree si les positions ouvertes du contrat
    BTC de Kraken Futures ont baisse sur 7 jours. Lecture publique sans cle ; mesure absente = filtre ignore. La mesure
    est lue et consignee avec chaque trade meme filtre eteint, pour pouvoir juger plus tard (API_01_12_2026.md).

Les securites, dans le code et pas dans un reglage :
  - a blanc tant que les TROIS conditions ne sont pas reunies : cle enregistree, cle verifiee (sans droit de retrait),
    interrupteur « reel » mis par l'utilisateur ;
  - risque par trade, nombre de positions, capital investi et perte maximale bornes (voir BORNES) ;
  - a la perte maximale : tout est vendu et un fichier d'arret est cree ; le module ne l'efface jamais ;
  - il ne vend que ce qu'il a achete lui-meme (volume de ses propres ordres d'achat), jamais un autre actif du compte ;
  - chaque ordre porte une reference ecrite sur le disque AVANT l'envoi : apres une panne, l'ordre est retrouve chez
    Kraken au lieu d'etre envoye une seconde fois.

La tirelire bitcoin (eteinte par defaut, « regler tirelire 1 ») : de l'epargne, pas du trading. Une cagnotte en euros
grossit d'un montant fixe par jour et/ou d'une part des gains realises ; des qu'elle couvre le plus petit ordre BTC de
Kraken, le module achete du bitcoin et le laisse sur le compte. Il ne le revend jamais, ne le protege par aucun stop et
ne le compte pas dans la perte maximale. Aucun achat si cela ferait passer les euros libres sous la reserve gardee pour
le trading, ni pendant un arret definitif. C'est un ACHAT : le bitcoin peut baisser.

Deux aides qui ne touchent jamais a l'argent :
  - « temoin » : une seconde copie de la regle, dans le sous-dossier temoin/, TOUJOURS a blanc (aucune cle lue, aucun
    ordre), avec ses propres reglages (8 positions, filtre « oi » eteint par defaut). Elle montre ce que la regle donne
    a l'echelle ou elle a ete rejouee, a cote du compte reel qui n'a de quoi ouvrir qu'une position ;
  - « veille » : lancee chaque heure par un minuteur a part. Previent sur Telegram si aucun passage n'a reussi depuis
    3 heures (minuteur arrete, panne durable) et envoie un resume chaque lundi.

Commandes : passage | etat | signaux | verifier | cle | reel | blanc | regler NOM VALEUR | liquider | essai | veille | tirelire [eteindre] | temoin [passage|etat|tirelire|regler NOM VALEUR]
"""
import base64
import fcntl
import getpass
import hashlib
import hmac
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request

DOSSIER = os.path.dirname(os.path.abspath(__file__))
API = "https://api.kraken.com"
FUTURES = "https://futures.kraken.com"   # lecture publique seulement, sans cle : aucun ordre n'y est jamais envoye
JOUR = 86400

# --- strategie : ces nombres sont ceux de la recherche ; les changer invalide les chiffres annonces -------------------
CANAL_ENTREE = 20
CANAL_SORTIE = 10
ATR_JOURS = 20
ATR_MULT = 2.0
MOYENNE_BTC = 100
VOLUME_JOURS = 30
TOP_VOLUME = 20
VOLUME_MIN_EUR = 100_000.0
AGE_MIN_JOURS = 120
STOP_MIN_PCT, STOP_MAX_PCT = 1.0, 35.0
PAIRE_BTC = "XXBTZEUR"
# --- execution -------------------------------------------------------------------------------------------------------
PRESELECTION = 60            # paires dont on lit les bougies : les 60 plus echangees sur 24 h (pour en classer 20)
FENETRE_ENTREE_H = 6         # un signal n'est achete que dans les 6 heures qui suivent 00:00 UTC
FRAIS_PCT = 0.80             # frais preneur Kraken Pro, premier palier (a blanc et pour les estimations)
GLISSEMENT_MAX_PCT = 0.5     # achat : ordre limite immediat, au plus 0,5 % au-dessus du prix demande
ECART_MAX_PCT = 1.0          # pas d'achat si l'ecart achat-vente depasse 1 %
GLISSEMENT_STOP_BLANC_PCT = 0.2
TOLERANCE_MINIMUM = 1.5      # si le minimum de Kraken impose plus gros : accepte jusqu'a 1,5 fois le risque regle
PIECE_ATTACHEE_PCT = 0.3     # ATR sous 0,3 % du prix : jeton adosse a une monnaie, ecarte du classement
OI_CONTRAT = "PF_XBTUSD"     # contrat perpetuel BTC de Kraken Futures dont on lit les positions ouvertes
OI_JOURS = 7                 # filtre facultatif « oi » : positions ouvertes de la veille contre 7 jours plus tot
RETARD_ALERTE_H = 3          # veille : passages toutes les 15 minutes, donc 3 h sans passage reussi = alerte
RAPPEL_ALERTE_H = 24         # veille : rappel une fois par jour tant que la panne dure
HEURE_RESUME = 7             # veille : resume hebdomadaire le lundi a partir de 7 h UTC

STABLES = {"USDT", "USDC", "DAI", "EURT", "EURC", "EUROP", "EURQ", "EURR", "TUSD", "PYUSD", "USDD", "USDE", "USDG",
           "USDQ", "USDR", "USDS", "USDUC", "UST", "PAXG", "WBTC", "TBTC", "LSETH", "LSSOL", "JITOSOL", "MSOL", "MIM",
           "GBP", "AUD", "CAD", "CHF", "JPY", "USD", "EUR", "AED", "ZUSD", "ZGBP", "ZJPY", "ZCAD", "XAUT", "USD1",
           "RLUSD", "FDUSD", "BUSD", "EURS", "AUSD", "USTC", "USDY", "USUAL", "STETH", "WETH", "CBETH", "RETH", "BSOL",
           "XSTSLA"}

REGLAGES_DEFAUT = {"reel": False, "risque": 1.0, "positions": 8, "plafond": 150.0, "perte_max": 60.0, "oi": 0,
                   "tirelire": 0.0, "tirelire_part": 0.0, "tirelire_reserve": 10.0}
BORNES = {"risque": (0.5, 10.0), "positions": (1, 12), "plafond": (10.0, 2000.0), "perte_max": (5.0, 500.0),
          "oi": (0, 1), "tirelire": (0.0, 20.0), "tirelire_part": (0.0, 100.0), "tirelire_reserve": (0.0, 2000.0)}
LIBELLES = {"risque": "risque par trade (EUR)", "positions": "positions en meme temps",
            "plafond": "capital investi au plus (EUR)", "perte_max": "perte maximale avant arret definitif (EUR)",
            "oi": "filtre des contrats BTC (0 = eteint, 1 = allume)",
            "tirelire": "tirelire bitcoin : euros mis de cote par jour (0 = rien)",
            "tirelire_part": "tirelire bitcoin : part des gains realises convertie (%)",
            "tirelire_reserve": "tirelire bitcoin : euros laisses libres pour le trading"}
ENTIERS = ("positions", "oi")
REGLAGES_TIRELIRE = ("tirelire", "tirelire_part", "tirelire_reserve")
TIRELIRE_RETARD_JOURS = 7       # le versement journalier s'arrete quand la cagnotte a une semaine d'avance
TIRELIRE_PAUSE = 3600           # entre deux regards sur le prix du bitcoin (secondes)
TIRELIRE_VIDE = {"cagnotte": 0.0, "jour": 0, "sommet": None, "btc": 0.0, "depense": 0.0, "frais": 0.0, "achats": [],
                 "intention": None, "motif": "", "vu": 0, "minimum": None}


# =====================================================================================================================
# Fichiers
# =====================================================================================================================
class Chemins:
    """Tous les fichiers du module. A blanc et reel ont chacun leur etat : rien ne se melange."""

    def __init__(self, dossier=None, cle=None, temoin=False):
        self.temoin = temoin          # portefeuille temoin : toujours a blanc, quoi que disent les fichiers
        self.dossier = dossier or os.environ.get("KRAKEN_REEL_DOSSIER") or DOSSIER
        self.cle = cle or os.environ.get("KRAKEN_REEL_CLE") or os.path.join(os.path.expanduser("~"), ".kraken_reel.cle")
        j = lambda nom: os.path.join(self.dossier, nom)
        self.reglages = j("kraken_reel_reglages.json")
        self.verif = j("kraken_reel_verif.json")
        self.nonce = j("kraken_reel_nonce")
        self.verrou = j("kraken_reel.verrou")
        self.journal = j("kraken_reel_journal.jsonl")
        self.veille = j("kraken_reel_veille.json")
        self.env = j(".env")

    def etat(self, mode):
        return os.path.join(self.dossier, "kraken_reel_etat.json" if mode == "reel" else "kraken_blanc_etat.json")

    def stop(self, mode):
        return os.path.join(self.dossier, "kraken_reel.STOP" if mode == "reel" else "kraken_blanc.STOP")


def lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def ecrire_json(chemin, objet, prive=False):
    tmp = chemin + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if prive else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(objet, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, chemin)


def charger_reglages(ch):
    brut = lire_json(ch.reglages, {})
    r = dict(REGLAGES_DEFAUT)
    r["reel"] = brut.get("reel") is True
    for nom, (bas, haut) in BORNES.items():
        try:
            v = float(brut.get(nom, REGLAGES_DEFAUT[nom]))
            if not math.isfinite(v):
                raise ValueError
        except Exception:
            v = float(REGLAGES_DEFAUT[nom])
        v = min(max(v, bas), haut)
        r[nom] = int(v) if nom in ENTIERS else v
    return r


def lire_cle(ch):
    d = lire_json(ch.cle, {})
    cle, secret = str(d.get("cle") or "").strip(), str(d.get("secret") or "").strip()
    return (cle, secret) if cle and secret else (None, None)


def tirelire_allumee(r):
    return r["tirelire"] > 0 or r["tirelire_part"] > 0


def texte_tirelire(r):
    if not tirelire_allumee(r):
        return "éteinte"
    morceaux = (["%g EUR par jour" % r["tirelire"]] if r["tirelire"] > 0 else []) + \
               (["%g %% des gains réalisés" % r["tirelire_part"]] if r["tirelire_part"] > 0 else [])
    return " + ".join(morceaux) + ", en laissant %g EUR libres pour le trading" % r["tirelire_reserve"]


def lire_tirelire(e):
    """La tirelire d'un fichier d'etat, completee (les anciens fichiers n'en ont pas)."""
    t = e.get("tirelire")
    if not isinstance(t, dict):
        t = {}
    e["tirelire"] = t
    for nom, v in TIRELIRE_VIDE.items():
        t.setdefault(nom, list(v) if isinstance(v, list) else v)
    return t


def empreinte(cle):
    return hashlib.sha256((cle or "").encode()).hexdigest()[:16]


def cle_verifiee(ch):
    cle, _ = lire_cle(ch)
    v = lire_json(ch.verif, {})
    return bool(cle) and v.get("ok") is True and v.get("empreinte") == empreinte(cle)


def etat_vide(mode, maintenant):
    return {"version": 1, "mode": mode, "cree": int(maintenant), "positions": {}, "clos": [], "intention": None,
            "pnl_realise": 0.0, "base_pnl": 0.0, "coupe": None, "jour_traite": 0, "ref": 0, "ordres_blancs": {},
            "dernier_passage": 0, "resume": {}, "echecs": 0, "essais": [], "tirelire": {}}


def charger_etat(ch, mode, maintenant):
    e = lire_json(ch.etat(mode), None)
    if not isinstance(e, dict) or e.get("mode") != mode:
        if os.path.exists(ch.etat(mode)):
            raise RuntimeError("fichier d'état illisible : " + ch.etat(mode) + " (rien n'a été fait)")
        e = etat_vide(mode, maintenant)
    for k, v in etat_vide(mode, maintenant).items():
        e.setdefault(k, v)
    return e


# =====================================================================================================================
# Kraken : transport, signature, appels
# =====================================================================================================================
class ErreurKraken(Exception):
    """Kraken a repondu par une erreur : la demande n'a PAS ete prise."""

    def __init__(self, erreurs):
        self.erreurs = [str(e) for e in erreurs]
        super().__init__(", ".join(self.erreurs))

    def contient(self, texte):
        return any(texte.lower() in e.lower() for e in self.erreurs)


class Incertain(Exception):
    """La demande est partie mais la reponse n'est pas arrivee : l'ordre a peut-etre ete pris."""


def transport_http(url, donnees=None, entetes=None, delai=20):
    req = urllib.request.Request(url, data=donnees, headers=dict(entetes or {}))
    req.add_header("User-Agent", "agent-ia-kraken-reel/1")
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.loads(r.read().decode("utf-8"))


def signer(chemin, donnees, nonce, secret):
    """API-Sign = base64(HMAC-SHA512(chemin + SHA256(nonce + donnees), cle privee decodee))."""
    condense = hashlib.sha256((str(nonce) + donnees).encode()).digest()
    return base64.b64encode(hmac.new(base64.b64decode(secret), chemin.encode() + condense, hashlib.sha512).digest()).decode()


class Kraken:
    def __init__(self, transport=transport_http, cle=None, secret=None, dormir=time.sleep, horloge=time.time,
                 fichier_nonce=None, pause=1.1):
        self.transport, self.cle, self.secret = transport, cle, secret
        self.dormir, self.horloge, self.fichier_nonce, self.pause = dormir, horloge, fichier_nonce, pause
        self._nonce = 0

    def public(self, methode, **params):
        url = API + "/0/public/" + methode + ("?" + urllib.parse.urlencode(params) if params else "")
        derniere = None
        for essai in range(3):
            self.dormir(self.pause if essai == 0 else 3.0 * essai)
            try:
                r = self.transport(url)
            except Exception as e:
                derniere = e
                continue
            if r.get("error"):
                derniere = ErreurKraken(r["error"])
                if derniere.contient("Unknown asset pair") or derniere.contient("Invalid arguments"):
                    break
                continue
            return r.get("result") or {}
        raise derniere

    def _prochain_nonce(self):
        dernier = self._nonce
        if self.fichier_nonce:
            try:
                with open(self.fichier_nonce) as f:
                    dernier = max(dernier, int(f.read().strip() or 0))
            except Exception:
                pass
        self._nonce = max(int(self.horloge() * 1000), dernier + 1)
        if self.fichier_nonce:
            try:
                with open(self.fichier_nonce, "w") as f:
                    f.write(str(self._nonce))
            except Exception:
                pass
        return self._nonce

    def prive(self, methode, params=None, relance=True):
        """Appel signe. relance=False pour tout ce qui cree un ordre : jamais renvoye a l'aveugle."""
        if not self.cle or not self.secret:
            raise RuntimeError("clé Kraken absente")
        chemin = "/0/private/" + methode
        derniere = None
        for essai in range(3 if relance else 1):
            self.dormir(1.5 if essai == 0 else 4.0 * essai)
            corps = dict(params or {})
            corps["nonce"] = self._prochain_nonce()
            donnees = urllib.parse.urlencode(corps)
            entetes = {"API-Key": self.cle, "API-Sign": signer(chemin, donnees, corps["nonce"], self.secret),
                       "Content-Type": "application/x-www-form-urlencoded; charset=utf-8"}
            try:
                r = self.transport(API + chemin, donnees.encode(), entetes)
            except Exception as e:
                if not relance:
                    raise Incertain(str(e))
                derniere = e
                continue
            if r.get("error"):
                derniere = ErreurKraken(r["error"])
                if relance and (derniere.contient("Invalid nonce") or derniere.contient("Rate limit")
                                or derniere.contient("EService")):
                    continue
                raise derniere
            return r.get("result") or {}
        raise derniere


# =====================================================================================================================
# Strategie : fonctions pures
# =====================================================================================================================
def bougies_closes(lignes, maintenant, combler_fin=True):
    """Bougies journalieres terminees (t, o, h, l, c, v). La bougie du jour en cours est ecartee ; un jour sans
    echange devient une bougie plate au dernier cours, comme dans la recherche."""
    debut_jour = int(maintenant) // JOUR * JOUR
    b = []
    for x in lignes:
        t = int(x[0])
        if t >= debut_jour or (b and t <= b[-1][0]):
            continue
        while b and t - b[-1][0] > JOUR:
            p = b[-1]
            b.append((p[0] + JOUR, p[4], p[4], p[4], p[4], 0.0))
        b.append((t, float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[6])))
    while combler_fin and b and b[-1][0] < debut_jour - JOUR:
        p = b[-1]
        b.append((p[0] + JOUR, p[4], p[4], p[4], p[4], 0.0))
    return b


def mesures(b):
    """Tout ce que la strategie regarde, calcule sur les bougies terminees (la derniere = le jour du signal)."""
    n = len(b)
    if n < max(CANAL_ENTREE, ATR_JOURS, VOLUME_JOURS) + 1:
        return None
    h, l, c = [x[2] for x in b], [x[3] for x in b], [x[4] for x in b]
    tr = [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(n - ATR_JOURS, n)]
    return {"jour": b[-1][0], "cloture": c[-1],
            "haut_canal": max(h[-1 - CANAL_ENTREE:-1]), "bas_canal": min(l[-1 - CANAL_SORTIE:-1]),
            "atr": sum(tr) / ATR_JOURS,
            "volume_eur": statistics.median(c[i] * b[i][5] for i in range(n - VOLUME_JOURS, n)),
            "age": n - 1,
            "moyenne": sum(c[-MOYENNE_BTC:]) / MOYENNE_BTC if n >= MOYENNE_BTC else None}


def signal_entree(m):
    return bool(m) and m["age"] >= AGE_MIN_JOURS and m["atr"] > 0 and m["cloture"] > m["haut_canal"]


def signal_sortie(m):
    return bool(m) and m["cloture"] < m["bas_canal"]


def classement(mes):
    """Les 20 paires les plus echangees (mediane 30 jours), hors jetons adosses, au moins 100 000 EUR par jour."""
    ok = [(m["volume_eur"], p) for p, m in mes.items()
          if m and m["cloture"] > 0 and m["atr"] / m["cloture"] * 100 >= PIECE_ATTACHEE_PCT]
    ok.sort(reverse=True)
    return [p for v, p in ok[:TOP_VOLUME] if v >= VOLUME_MIN_EUR]


def arrondi_bas(x, decimales):
    f = 10 ** decimales
    return math.floor(x * f + 1e-9) / f


def au_pas(x, info):
    pas = info.get("pas") or 10 ** -info["prix_dec"]
    return round(round(x / pas) * pas, info["prix_dec"])


def taille(info, prix, atr, risque):
    """Volume a acheter pour perdre « risque » euros si le stop est touche. Renvoie (volume, None) ou (None, raison)."""
    distance = ATR_MULT * atr
    if not (distance > 0 and prix > 0):
        return None, "ATR nul"
    stop_pct = distance / prix * 100
    if not STOP_MIN_PCT <= stop_pct <= STOP_MAX_PCT:
        return None, "stop de %.1f %% hors des bornes %g-%g %%" % (stop_pct, STOP_MIN_PCT, STOP_MAX_PCT)
    volume = arrondi_bas(risque / distance, info["lot_dec"])
    if volume < info["ordermin"]:
        if info["ordermin"] * distance > risque * TOLERANCE_MINIMUM:
            return None, "le minimum de Kraken ferait risquer %.2f EUR" % (info["ordermin"] * distance)
        volume = info["ordermin"]
    if volume * prix < info["costmin"]:
        return None, "sous le montant minimum de Kraken"
    return volume, None


# =====================================================================================================================
# Marche (donnees publiques)
# =====================================================================================================================
def paires_eur(k, paire=None):
    """Les paires EUR de Kraken (hors jetons adosses). paire=NOM : cette paire seulement (un appel plus leger)."""
    out = {}
    for nom, v in (k.public("AssetPairs", pair=paire) if paire else k.public("AssetPairs")).items():
        if v.get("quote") not in ("ZEUR", "EUR") or v.get("aclass_base", "currency") != "currency":
            continue
        alt = v.get("altname") or nom
        if (alt[:-3] if alt.endswith("EUR") else alt) in STABLES:
            continue
        try:
            out[nom] = {"paire": nom, "alt": alt, "base": v.get("base"), "ordermin": float(v["ordermin"]),
                        "costmin": float(v.get("costmin") or 0), "prix_dec": int(v["pair_decimals"]),
                        "lot_dec": int(v["lot_decimals"]), "pas": float(v.get("tick_size") or 0) or None,
                        "statut": v.get("status", "online")}
        except Exception:
            continue
    return out


def cours(k, paires=None):
    """Prix demande (ask), prix offert (bid) et volume 24 h en euros. paires=None : toutes les paires de Kraken."""
    if paires is not None and not paires:
        return {}
    r = k.public("Ticker") if paires is None else k.public("Ticker", pair=",".join(sorted(paires)))
    out = {}
    for p, t in r.items():
        try:
            out[p] = {"ask": float(t["a"][0]), "bid": float(t["b"][0]), "vol24": float(t["v"][1]) * float(t["p"][1])}
        except Exception:
            continue
    return out


def bougies_paire(k, paire, maintenant, combler_fin=True):
    r = k.public("OHLC", pair=paire, interval=1440)
    lignes = next((v for cle, v in r.items() if cle != "last"), [])
    return bougies_closes(lignes, maintenant, combler_fin)


def positions_ouvertes_btc(transport, jour_signal):
    """Positions ouvertes (« open interest ») du contrat perpetuel BTC de Kraken Futures : niveau a la fin du jour du
    signal, compare a celui de OI_JOURS jours plus tot. Lecture publique, sans cle. Renvoie None si la mesure manque
    ou est illisible : le filtre « oi » ne bloque alors rien (la regle de base reste seule juge)."""
    url = "%s/api/charts/v1/analytics/%s/open-interest?since=%d&interval=%d" % (
        FUTURES, OI_CONTRAT, jour_signal - (OI_JOURS + 3) * JOUR, JOUR)
    for essai in range(2):
        try:
            r = transport(url).get("result") or {}
            par_jour = {int(t): float(b[3]) for t, b in zip(r["timestamp"], r["data"])}
            fin, debut = par_jour[jour_signal], par_jour[jour_signal - OI_JOURS * JOUR]
            if not (math.isfinite(fin) and math.isfinite(debut) and fin > 0 and debut > 0):
                return None
            return {"jour": jour_signal, "fin": fin, "debut": debut, "variation": (fin / debut - 1) * 100,
                    "hausse": fin > debut}
        except Exception:
            continue
    return None


def texte_oi(oi):
    if not oi:
        return "positions ouvertes sur les contrats BTC : mesure indisponible"
    return "positions ouvertes sur les contrats BTC : %+.1f %% sur %d jours" % (oi["variation"], OI_JOURS)


def lire_marche(k, maintenant, a_suivre, complet, meme_si_btc_bas=False):
    """Photo du marche pour le passage journalier. Le classement des paires (une soixantaine d'appels publics) n'est
    lu que s'il peut servir : achats possibles et BTC au-dessus de sa moyenne. Sinon : BTC et les positions ouvertes."""
    jour_signal = int(maintenant) // JOUR * JOUR - JOUR
    m_btc = mesures(bougies_paire(k, PAIRE_BTC, maintenant, combler_fin=False))
    if not m_btc or m_btc["jour"] != jour_signal or m_btc["moyenne"] is None:
        raise RuntimeError("la bougie BTC de la veille n'est pas encore disponible chez Kraken")
    btc_ok = m_btc["cloture"] > m_btc["moyenne"]
    complet = complet and (btc_ok or meme_si_btc_bas)
    mes, infos, choisies = {PAIRE_BTC: m_btc}, {}, set(a_suivre)
    if complet:
        infos = paires_eur(k)
        tous = cours(k)
        par_volume = sorted((p for p in infos if p in tous), key=lambda p: -tous[p]["vol24"])
        choisies |= set(par_volume[:PRESELECTION])
    rates = 0
    for p in sorted(choisies - {PAIRE_BTC}):
        try:
            mes[p] = mesures(bougies_paire(k, p, maintenant))
        except Exception:
            mes[p] = None
            rates += 1
    if complet and rates > len(choisies) // 10:
        raise RuntimeError("%d paires illisibles chez Kraken : classement remis au prochain passage" % rates)
    return {"jour": jour_signal, "infos": infos, "mesures": mes, "btc_ok": btc_ok, "btc": m_btc, "complet": complet,
            "top": classement({p: m for p, m in mes.items() if p in infos}) if complet else []}


# =====================================================================================================================
# Bourses : la vraie (API privee) et celle a blanc (simulee aux prix publics, frais Kraken)
# =====================================================================================================================
def _ordre_normalise(txid, o):
    statut = {"pending": "ouvert", "open": "ouvert", "closed": "clos"}.get(o.get("status"), "annule")
    return {"txid": txid, "statut": statut, "vol": float(o.get("vol") or 0), "vol_exec": float(o.get("vol_exec") or 0),
            "cout": float(o.get("cost") or 0), "frais": float(o.get("fee") or 0),
            "sens": (o.get("descr") or {}).get("type"), "paire": (o.get("descr") or {}).get("pair")}


class BourseReelle:
    reelle = True

    def __init__(self, k):
        self.k = k

    def _ajouter(self, params, valider=False):
        if valider:                                   # Kraken controle la forme de l'ordre et ne le place pas
            self.k.prive("AddOrder", dict(params, validate="true"), relance=False)
            return None
        r = self.k.prive("AddOrder", params, relance=False)
        ids = r.get("txid") or []
        if not ids:
            raise Incertain("Kraken n'a pas renvoyé d'identifiant d'ordre")
        return ids[0]

    def acheter(self, info, volume, prix_limite, ref):
        return self._ajouter({"ordertype": "limit", "type": "buy", "pair": info["alt"], "timeinforce": "IOC",
                              "volume": "%.*f" % (info["lot_dec"], volume), "price": "%.*f" % (info["prix_dec"], prix_limite),
                              "oflags": "fciq", "userref": ref})

    def poser_stop(self, info, volume, prix, ref, valider=False):
        return self._ajouter({"ordertype": "stop-loss", "type": "sell", "pair": info["alt"],
                              "volume": "%.*f" % (info["lot_dec"], volume), "price": "%.*f" % (info["prix_dec"], prix),
                              "oflags": "fciq", "userref": ref}, valider)

    def vendre(self, info, volume, ref, valider=False):
        return self._ajouter({"ordertype": "market", "type": "sell", "pair": info["alt"],
                              "volume": "%.*f" % (info["lot_dec"], volume), "oflags": "fciq", "userref": ref}, valider)

    def ordre(self, txid):
        r = self.k.prive("QueryOrders", {"txid": txid})
        if txid not in r:
            raise RuntimeError("ordre %s introuvable chez Kraken" % txid)
        return _ordre_normalise(txid, r[txid])

    def attendre(self, txid, essais=12):
        """Attend qu'un ordre soit termine (une vingtaine de secondes au plus). Un ordre tout juste envoye peut ne
        pas etre encore visible : on reessaie au lieu d'abandonner."""
        o = None
        for i in range(essais + 1):
            try:
                o = self.ordre(txid)
            except (RuntimeError, ErreurKraken):
                if i == essais:
                    raise
                o = None
            if o and o["statut"] != "ouvert":
                break
            if i < essais:
                self.k.dormir(1.5)
        return o

    def annuler(self, txid):
        try:
            self.k.prive("CancelOrder", {"txid": txid})
        except ErreurKraken as e:
            if not e.contient("Unknown order"):
                raise

    def par_reference(self, ref):
        """Ordres portant cette reference, ouverts ou termines : sert a retrouver un ordre apres une panne."""
        trouves = {}
        trouves.update((self.k.prive("OpenOrders", {"userref": ref}).get("open") or {}))
        trouves.update((self.k.prive("ClosedOrders", {"userref": ref}).get("closed") or {}))
        return [_ordre_normalise(t, o) for t, o in trouves.items() if int(o.get("userref") or 0) == int(ref)]

    def solde_eur(self):
        return float(self.k.prive("Balance").get("ZEUR") or 0)


class BourseBlanche:
    """Meme interface, aucun ordre envoye : achat au prix demande, vente au prix offert, frais 0,8 % de chaque cote,
    stop controle sur les bougies d'une heure."""
    reelle = False

    def __init__(self, k, etat, horloge=time.time):
        self.k, self.etat, self.horloge = k, etat, horloge

    def _nouveau(self, ordre):
        txid = "BLANC-%d-%d" % (int(self.horloge()), len(self.etat["ordres_blancs"]) + 1)
        ordre.update(txid=txid)
        self.etat["ordres_blancs"][txid] = ordre
        return txid

    def _execution(self, sens, volume, prix):
        cout = volume * prix
        return {"statut": "clos", "vol": volume, "vol_exec": volume, "cout": cout, "frais": cout * FRAIS_PCT / 100, "sens": sens}

    def acheter(self, info, volume, prix_limite, ref):
        ask = cours(self.k, {info["paire"]})[info["paire"]]["ask"]
        o = self._execution("buy", volume, ask) if ask <= prix_limite else \
            {"statut": "annule", "vol": volume, "vol_exec": 0.0, "cout": 0.0, "frais": 0.0, "sens": "buy"}
        return self._nouveau(dict(o, paire=info["paire"]))

    def vendre(self, info, volume, ref):
        bid = cours(self.k, {info["paire"]})[info["paire"]]["bid"]
        return self._nouveau(dict(self._execution("sell", volume, bid), paire=info["paire"]))

    def poser_stop(self, info, volume, prix, ref):
        return self._nouveau({"statut": "ouvert", "vol": volume, "vol_exec": 0.0, "cout": 0.0, "frais": 0.0, "sens": "sell",
                              "paire": info["paire"], "stop": prix, "controle": int(self.horloge())})

    def ordre(self, txid):
        o = self.etat["ordres_blancs"][txid]
        if o["statut"] == "ouvert" and "stop" in o:
            maintenant = int(self.horloge())
            r = self.k.public("OHLC", pair=o["paire"], interval=60)
            for x in next((v for cle, v in r.items() if cle != "last"), []):
                if int(x[0]) + 3600 > o["controle"] and float(x[3]) <= o["stop"]:
                    prix = min(o["stop"], float(x[1])) * (1 - GLISSEMENT_STOP_BLANC_PCT / 100)
                    o.update(self._execution("sell", o["vol"], prix))
                    break
            o["controle"] = maintenant
        return dict(o)

    def attendre(self, txid, essais=0):
        return self.ordre(txid)

    def annuler(self, txid):
        o = self.etat["ordres_blancs"].get(txid)
        if o and o["statut"] == "ouvert":
            o["statut"] = "annule"

    def par_reference(self, ref):
        return []

    def solde_eur(self):
        return 1e12


# =====================================================================================================================
# Moteur
# =====================================================================================================================
class Moteur:
    def __init__(self, ch, k, mode, reglages, etat, bourse, horloge=time.time, alerter=None, achats=True):
        self.ch, self.k, self.mode, self.r, self.e, self.b = ch, k, mode, reglages, etat, bourse
        self.horloge, self.achats = horloge, achats
        self._alerter = alerter or (lambda texte: None)
        self.lignes = []

    # --- traces --------------------------------------------------------------------------------------------------
    def sauver(self):
        ecrire_json(self.ch.etat(self.mode), self.e)

    def note(self, genre, texte, alerte=False, **plus):
        self.lignes.append(texte)
        try:
            with open(self.ch.journal, "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(plus, quand=int(self.horloge()), mode=self.mode, genre=genre, texte=texte),
                                   ensure_ascii=False) + "\n")
        except Exception:
            pass
        if alerte:
            try:
                self._alerter(etiquette(self.ch, self.mode) + texte)
            except Exception:
                pass

    def reference(self):
        self.e["ref"] = max(int(self.e.get("ref") or 0) + 1, int(self.horloge()) - 1_700_000_000)
        return self.e["ref"]

    # --- comptes -------------------------------------------------------------------------------------------------
    def restant(self, pos):
        """Ce que le module a encore le droit de vendre sur cette position : son propre achat, moins ce qu'il a vendu."""
        return max(0.0, arrondi_bas(pos["volume"] - pos["vendu"], pos["info"]["lot_dec"]))

    def investi(self):
        return sum(p["cout"] + p["frais_entree"] for p in self.e["positions"].values())

    def latent(self, prix):
        total = 0.0
        for p in self.e["positions"].values():
            part = self.restant(p) / p["volume"] if p["volume"] else 0.0
            offre = (prix.get(p["paire"]) or {}).get("bid")
            valeur = self.restant(p) * offre * (1 - FRAIS_PCT / 100) if offre else p["cout"] * part
            total += valeur + p["recu"] - p["frais_sortie"] - p["cout"] - p["frais_entree"]
        return total

    def absorber(self, pos, o):
        """Ajoute a la position ce qu'un ordre de vente a reellement execute. Chaque ordre n'est compte qu'une fois."""
        if o["txid"] in pos["comptes"] or o["vol_exec"] <= 0:
            return
        if o["statut"] == "ouvert":
            return
        pos["comptes"].append(o["txid"])
        pos["vendu"] += o["vol_exec"]
        pos["recu"] += o["cout"]
        pos["frais_sortie"] += o["frais"]

    def cloturer(self, pos, motif):
        pnl = pos["recu"] - pos["frais_sortie"] - pos["cout"] - pos["frais_entree"]
        risque = pos["volume"] * pos["distance"]
        trade = {k: pos[k] for k in ("paire", "alt", "volume", "prix_entree", "cout", "frais_entree", "stop", "distance",
                                    "ouvert", "recu", "frais_sortie", "vendu")}
        trade.update(ferme=int(self.horloge()), motif=motif, pnl=round(pnl, 4), r=round(pnl / risque, 3) if risque else 0.0,
                     oi=pos.get("oi"))
        self.e["clos"].append(trade)
        self.e["pnl_realise"] = round(self.e["pnl_realise"] + pnl, 6)
        self.e["positions"].pop(pos["paire"], None)
        self.sauver()
        self.note("sortie", "Sortie %s (%s) : %+.2f EUR (%+.2f R). Total réalisé : %+.2f EUR."
                  % (pos["alt"], motif, pnl, trade["r"], self.e["pnl_realise"]), alerte=True, paire=pos["paire"], pnl=pnl)

    # --- protection et sortie ------------------------------------------------------------------------------------
    def proteger(self, pos, offre=None):
        """Pose le stop chez Kraken pour ce qui reste de la position. S'il ne peut pas etre pose : vente immediate."""
        if self.restant(pos) < pos["info"]["ordermin"]:
            return self.cloturer(pos, pos.get("sortie") or "reliquat trop petit pour être vendu")
        if offre is not None and offre <= pos["stop"]:
            return self.sortir(pos, "prix déjà sous le stop")
        if pos.get("stop_ref"):
            for o in self.b.par_reference(pos["stop_ref"]):
                if o["statut"] == "ouvert":
                    pos["stop_txid"], pos["stop_ref"] = o["txid"], None
                    self.sauver()
                    return self.note("reprise", "Stop %s retrouvé chez Kraken après une interruption." % pos["alt"])
                self.absorber(pos, o)
            pos["stop_ref"] = None
            if self.restant(pos) < pos["info"]["ordermin"]:
                return self.cloturer(pos, "stop")
        erreur = None
        for _ in range(3):
            pos["stop_ref"] = self.reference()
            self.sauver()
            try:
                pos["stop_txid"] = self.b.poser_stop(pos["info"], self.restant(pos), pos["stop"], pos["stop_ref"])
                pos["stop_ref"] = None
                self.sauver()
                return None
            except Incertain as e:
                self.note("incertain", "Stop %s : réponse de Kraken perdue (%s). Vérification au prochain passage."
                          % (pos["alt"], e), alerte=True)
                return None
            except ErreurKraken as e:
                erreur, pos["stop_ref"] = e, None
                self.sauver()
        self.note("alerte", "Stop %s impossible à poser (%s) : vente immédiate au marché." % (pos["alt"], erreur), alerte=True)
        return self.sortir(pos, "stop impossible à poser", reproteger=False)

    def sortir(self, pos, motif, reproteger=True):
        """Vend ce qui reste de la position au marche (apres avoir retire le stop). Ne vend jamais plus que l'achat."""
        pos["sortie"] = motif
        self.sauver()
        if pos.get("stop_txid"):
            self.b.annuler(pos["stop_txid"])
            o = self.b.ordre(pos["stop_txid"])
            if o["statut"] == "ouvert":
                return self.note("alerte", "Stop %s pas encore annulé : nouvelle tentative au prochain passage." % pos["alt"])
            self.absorber(pos, o)
            pos["stop_txid"] = None
            self.sauver()
        if pos.get("vente_ref"):
            trouves = self.b.par_reference(pos["vente_ref"])
            for o in trouves:
                if o["statut"] == "ouvert":
                    pos["vente_txid"], pos["vente_ref"] = o["txid"], None
                    self.sauver()
                    return None
                self.absorber(pos, o)
            pos["vente_ref"] = None
            self.sauver()
        if self.restant(pos) < pos["info"]["ordermin"]:
            return self.cloturer(pos, motif if pos["vendu"] > 0 else motif + " ; reliquat trop petit pour être vendu")
        pos["vente_ref"] = self.reference()
        self.sauver()
        try:
            txid = self.b.vendre(pos["info"], self.restant(pos), pos["vente_ref"])
        except Incertain as e:
            return self.note("incertain", "Vente %s : réponse de Kraken perdue (%s). Vérification au prochain passage."
                             % (pos["alt"], e), alerte=True)
        except ErreurKraken as e:
            pos["vente_ref"] = None
            pos["refus"] = int(pos.get("refus") or 0) + 1
            self.sauver()
            self.note("alerte", "Vente %s refusée par Kraken (%s). Nouvelle tentative au prochain passage."
                      % (pos["alt"], e), alerte=pos["refus"] in (1, 8, 96))
            if reproteger:
                pos_sortie, pos["sortie"] = pos["sortie"], None
                self.proteger_sans_vendre(pos)
                pos["sortie"] = pos_sortie
                self.sauver()
            return None
        pos["vente_txid"], pos["vente_ref"] = txid, None
        self.sauver()
        return self.suivre_vente(pos)

    def proteger_sans_vendre(self, pos):
        """Repose le stop apres une vente refusee, sans relancer une vente (pas de boucle)."""
        try:
            pos["stop_ref"] = self.reference()
            self.sauver()
            pos["stop_txid"] = self.b.poser_stop(pos["info"], self.restant(pos), pos["stop"], pos["stop_ref"])
            pos["stop_ref"] = None
        except Incertain:
            pass
        except ErreurKraken:
            pos["stop_ref"] = None
        self.sauver()

    def suivre_vente(self, pos):
        o = self.b.attendre(pos["vente_txid"])
        if o["statut"] == "ouvert":
            return None
        self.absorber(pos, o)
        pos["vente_txid"] = None
        self.sauver()
        if self.restant(pos) < pos["info"]["ordermin"]:
            return self.cloturer(pos, pos.get("sortie") or "vente")
        return None

    def surveiller(self, prix):
        """A chaque passage : ou en sont le stop et les ventes de chaque position."""
        for pos in list(self.e["positions"].values()):
            try:
                if pos.get("vente_txid"):
                    self.suivre_vente(pos)
                    if pos["paire"] not in self.e["positions"]:
                        continue
                if pos.get("stop_txid"):
                    o = self.b.ordre(pos["stop_txid"])
                    if o["statut"] == "ouvert":
                        if pos.get("sortie") and not pos.get("vente_txid"):
                            self.sortir(pos, pos["sortie"])
                        continue
                    self.absorber(pos, o)
                    pos["stop_txid"] = None
                    self.sauver()
                    if self.restant(pos) < pos["info"]["ordermin"]:
                        self.cloturer(pos, "stop")
                        continue
                    if o["statut"] == "annule" and not pos.get("sortie"):
                        self.note("alerte", "Le stop %s n'est plus chez Kraken (annulé hors du module) : il est reposé."
                                  % pos["alt"], alerte=True)
                if pos.get("vente_txid"):
                    continue
                offre = (prix.get(pos["paire"]) or {}).get("bid")
                if pos.get("sortie") or pos.get("vente_ref"):
                    self.sortir(pos, pos.get("sortie") or "vente")
                else:
                    self.proteger(pos, offre)
            except Exception as e:
                self.note("erreur", "Suivi %s : %s" % (pos["alt"], e))

    # --- achat ---------------------------------------------------------------------------------------------------
    def reprendre_intention(self):
        """Un achat etait en cours a l'arret precedent : on le retrouve chez Kraken, on ne le renvoie pas."""
        it = self.e.get("intention")
        if not it:
            return
        if not it.get("txid"):
            trouves = self.b.par_reference(it["ref"])
            if trouves:
                it["txid"] = trouves[0]["txid"]
                self.sauver()
            elif self.horloge() - it["quand"] < 600:
                return
            else:
                self.e["intention"] = None
                self.sauver()
                return self.note("reprise", "Achat %s : aucun ordre chez Kraken pour cette référence, rien n'a été acheté."
                                 % it["info"]["alt"])
        self.finir_achat()

    def finir_achat(self):
        it = self.e["intention"]
        info = it["info"]
        o = self.b.attendre(it["txid"])
        if o["statut"] == "ouvert":
            self.b.annuler(it["txid"])
            o = self.b.attendre(it["txid"])
            if o["statut"] == "ouvert":
                return None
        if o["vol_exec"] <= 0:
            self.e["intention"] = None
            self.sauver()
            return self.note("manque", "Achat %s non exécuté (le prix a bougé de plus de %g %%) : signal abandonné."
                             % (info["alt"], GLISSEMENT_MAX_PCT))
        prix = o["cout"] / o["vol_exec"]
        pos = {"paire": info["paire"], "alt": info["alt"], "info": info, "volume": o["vol_exec"], "prix_entree": prix,
               "cout": o["cout"], "frais_entree": o["frais"], "distance": it["distance"],
               "stop": au_pas(prix - it["distance"], info), "achat_txid": it["txid"], "ouvert": int(self.horloge()),
               "stop_txid": None, "stop_ref": None, "vente_txid": None, "vente_ref": None, "sortie": None,
               "vendu": 0.0, "recu": 0.0, "frais_sortie": 0.0, "comptes": [], "oi": it.get("oi")}
        self.e["positions"][info["paire"]] = pos
        self.e["intention"] = None
        self.sauver()
        self.note("achat", "Achat %s : %.8g à %.8g EUR (%.2f EUR, frais %.2f). Stop à %.8g (%.1f %% plus bas)."
                  % (info["alt"], pos["volume"], prix, pos["cout"], pos["frais_entree"], pos["stop"],
                     (prix - pos["stop"]) / prix * 100), alerte=True, paire=info["paire"])
        return self.proteger(pos)

    def ouvrir(self, info, m):
        c = cours(self.k, {info["paire"]}).get(info["paire"])
        if not c:
            return "cours indisponible"
        ecart = (c["ask"] - c["bid"]) / c["bid"] * 100 if c["bid"] > 0 else 999.0
        if ecart > ECART_MAX_PCT:
            return "écart achat-vente de %.2f %%" % ecart
        if info["statut"] != "online":
            return "paire en maintenance chez Kraken"
        volume, raison = taille(info, c["ask"], m["atr"], self.r["risque"])
        if volume is None:
            return raison
        limite = au_pas(c["ask"] * (1 + GLISSEMENT_MAX_PCT / 100), info)
        cout = volume * limite * (1 + FRAIS_PCT / 100)
        if self.investi() + cout > self.r["plafond"]:
            return "plafond de capital investi atteint (%.0f EUR)" % self.r["plafond"]
        if self.b.solde_eur() < cout:
            return "pas assez d'euros disponibles sur Kraken (il faut %.2f EUR)" % cout
        self.e["intention"] = {"ref": self.reference(), "quand": int(self.horloge()), "info": info, "volume": volume,
                               "distance": ATR_MULT * m["atr"], "txid": None, "oi": getattr(self, "oi_jour", None)}
        self.sauver()
        try:
            self.e["intention"]["txid"] = self.b.acheter(info, volume, limite, self.e["intention"]["ref"])
        except Incertain as e:
            self.note("incertain", "Achat %s : réponse de Kraken perdue (%s). Vérification au prochain passage, "
                      "aucun second envoi." % (info["alt"], e), alerte=True)
            return "réponse perdue"
        except ErreurKraken as e:
            self.e["intention"] = None
            self.sauver()
            return "refusé par Kraken (%s)" % e
        self.sauver()
        self.finir_achat()
        return None

    # --- coupe definitive ----------------------------------------------------------------------------------------
    def controler_perte(self, prix):
        stop = self.ch.stop(self.mode)
        if self.e.get("coupe") and not os.path.exists(stop):
            self.e["base_pnl"] = self.e["pnl_realise"]
            self.e["coupe"] = None
            self.sauver()
            self.note("reprise", "Fichier d'arrêt retiré par l'utilisateur : le compteur de perte repart de zéro.", alerte=True)
        if os.path.exists(stop):
            for pos in list(self.e["positions"].values()):
                if not pos.get("sortie"):
                    self.sortir(pos, "arrêt définitif")
            return True
        perte = self.e["pnl_realise"] - self.e["base_pnl"] + self.latent(prix)
        self.e["resume"]["resultat"] = round(perte, 2)
        if perte > -self.r["perte_max"]:
            return False
        texte = ("Perte de %.2f EUR : la limite de %.0f EUR est atteinte. Tout est vendu, plus aucun achat. "
                 "Le module ne se relance pas seul." % (-perte, self.r["perte_max"]))
        with open(stop, "w", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(self.horloge())) + " — " + texte + "\n")
        self.e["coupe"] = int(self.horloge())
        self.sauver()
        self.note("coupe", "ARRÊT DÉFINITIF. " + texte, alerte=True)
        for pos in list(self.e["positions"].values()):
            self.sortir(pos, "arrêt définitif")
        return True

    # --- passage journalier --------------------------------------------------------------------------------------
    def journee(self, arrete):
        maintenant = self.horloge()
        debut_jour = int(maintenant) // JOUR * JOUR
        if self.e["jour_traite"] >= debut_jour - JOUR:
            return
        heure = (maintenant - debut_jour) / 3600.0
        acheter = self.achats and not arrete and heure <= FENETRE_ENTREE_H and not self.e.get("intention")
        marche = lire_marche(self.k, maintenant, set(self.e["positions"]),
                             complet=acheter and len(self.e["positions"]) < self.r["positions"])
        if not marche["btc_ok"] or not marche["complet"]:
            acheter = False
        oi = positions_ouvertes_btc(self.k.transport, marche["jour"]) if acheter else None
        oi_bloque = bool(acheter and self.r["oi"] and oi and not oi["hausse"])
        if oi_bloque:
            acheter = False
        self.oi_jour = round(oi["variation"], 1) if oi else None     # consigne avec chaque trade ouvert ce jour
        btc = marche["btc"]
        resume = {"jour": time.strftime("%Y-%m-%d", time.gmtime(marche["jour"])), "btc": round(btc["cloture"], 1),
                  "moyenne_btc": round(btc["moyenne"], 1), "btc_ok": marche["btc_ok"], "signaux": [], "ecartes": [],
                  "oi": round(oi["variation"], 1) if oi else None, "oi_bloque": oi_bloque}
        for pos in list(self.e["positions"].values()):
            m = marche["mesures"].get(pos["paire"])
            if signal_sortie(m) and not pos.get("sortie"):
                self.note("signal", "%s clôture à %.8g, sous le plus bas des %d jours (%.8g) : sortie."
                          % (pos["alt"], m["cloture"], CANAL_SORTIE, m["bas_canal"]))
                try:
                    self.sortir(pos, "canal")
                except Exception as e:
                    pos["sortie"] = "canal"
                    self.note("erreur", "Sortie %s remise au prochain passage : %s" % (pos["alt"], e))
        if not self.achats:
            resume["entrees"] = "achats coupés (interrupteur réel retiré) : gestion des positions seulement"
        elif arrete:
            resume["entrees"] = "arrêt définitif en place : aucun achat"
        elif heure > FENETRE_ENTREE_H:
            resume["entrees"] = "passage trop tard dans la journée (après %d h UTC) : aucun achat aujourd'hui" % FENETRE_ENTREE_H
        elif not marche["btc_ok"]:
            resume["entrees"] = "BTC sous sa moyenne %d jours : aucun achat" % MOYENNE_BTC
        elif self.e.get("intention"):
            resume["entrees"] = "un achat précédent est encore en cours de vérification : aucun achat aujourd'hui"
        elif oi_bloque:
            resume["entrees"] = "filtre des contrats BTC : positions ouvertes en baisse sur %d jours (%+.1f %%), aucun achat" % (
                OI_JOURS, oi["variation"])
        elif not acheter:
            resume["entrees"] = "déjà %d positions ouvertes : aucun achat" % len(self.e["positions"])
        else:
            dernier = {t["paire"]: t["ferme"] for t in self.e["clos"]}
            for p in marche["top"]:
                m = marche["mesures"][p]
                if not signal_entree(m) or p in self.e["positions"]:
                    continue
                resume["signaux"].append(marche["infos"][p]["alt"])
                if len(self.e["positions"]) >= self.r["positions"]:
                    resume["ecartes"].append("%s : déjà %d positions" % (marche["infos"][p]["alt"], self.r["positions"]))
                    continue
                if dernier.get(p, 0) >= marche["jour"]:
                    resume["ecartes"].append("%s : sortie trop récente" % marche["infos"][p]["alt"])
                    continue
                refus = self.ouvrir(marche["infos"][p], m)
                if refus:
                    resume["ecartes"].append("%s : %s" % (marche["infos"][p]["alt"], refus))
                if self.e.get("intention"):
                    break
            resume["entrees"] = "%d signal(aux) parmi les %d paires les plus échangées" % (len(resume["signaux"]), len(marche["top"]))
            resume["entrees"] += " ; " + texte_oi(oi) + ("" if oi or not self.r["oi"] else " (filtre ignoré aujourd'hui)")
        self.e["jour_traite"] = marche["jour"]
        self.e["resume"].update(resume)
        self.sauver()
        self.note("jour", "Journée du %s : BTC %.0f EUR, moyenne %d jours %.0f EUR. %s.%s"
                  % (resume["jour"], btc["cloture"], MOYENNE_BTC, btc["moyenne"], resume["entrees"][0].upper() + resume["entrees"][1:],
                     (" Écartés : " + " ; ".join(resume["ecartes"]) + ".") if resume["ecartes"] else ""))

    # --- tirelire bitcoin ----------------------------------------------------------------------------------------
    def tirelire_finir(self):
        """L'ordre de la tirelire est chez Kraken : on lit ce qui a ete execute et on le compte une seule fois."""
        t = self.e["tirelire"]
        it = t["intention"]
        o = self.b.attendre(it["txid"])
        if o["statut"] == "ouvert":
            self.b.annuler(it["txid"])
            o = self.b.attendre(it["txid"])
            if o["statut"] == "ouvert":
                return None
        t["intention"] = None
        if o["vol_exec"] <= 0:
            t["motif"] = "achat non exécuté (le prix a bougé de plus de %g %%) : nouvel essai dans l'heure" % GLISSEMENT_MAX_PCT
            return self.sauver()
        prix = o["cout"] / o["vol_exec"]
        t["cagnotte"] = round(max(0.0, t["cagnotte"] - o["cout"] - o["frais"]), 4)
        t["btc"] = round(t["btc"] + o["vol_exec"], 8)
        t["depense"] = round(t["depense"] + o["cout"] + o["frais"], 4)
        t["frais"] = round(t["frais"] + o["frais"], 4)
        t["achats"].append({"quand": int(self.horloge()), "volume": o["vol_exec"], "prix": round(prix, 1),
                            "cout": round(o["cout"], 4), "frais": round(o["frais"], 4), "txid": it["txid"]})
        t["motif"] = "dernier achat le " + _date(self.horloge())
        self.sauver()
        return self.note("tirelire", "Tirelire bitcoin : achat de %.8f BTC à %.1f EUR (%.2f EUR, frais %.2f). "
                         "Total mis de côté : %.8f BTC pour %.2f EUR. Ce bitcoin reste sur le compte, le module ne le revend pas."
                         % (o["vol_exec"], prix, o["cout"], o["frais"], t["btc"], t["depense"]), alerte=True)

    def tirelire_reprendre(self):
        """Un achat de la tirelire etait en cours a l'arret precedent : on le retrouve chez Kraken, on ne le renvoie pas."""
        t = self.e["tirelire"]
        it = t.get("intention")
        if not it:
            return
        if not it.get("txid"):
            trouves = self.b.par_reference(it["ref"])
            if trouves:
                it["txid"] = trouves[0]["txid"]
                self.sauver()
            elif self.horloge() - it["quand"] < 600:
                return
            else:
                t["intention"] = None
                self.sauver()
                return self.note("reprise", "Tirelire bitcoin : aucun ordre chez Kraken pour cette référence, rien n'a été acheté.")
        self.tirelire_finir()

    def tirelire(self, arrete):
        """Epargne en bitcoin, a part du trading. Rien n'est lu ni envoye tant que les deux reglages sont a zero."""
        t = lire_tirelire(self.e)
        self.tirelire_reprendre()                     # un ordre deja parti est toujours compte, meme tirelire eteinte
        pnl = self.e["pnl_realise"]
        if t["sommet"] is None:
            t["sommet"] = max(0.0, pnl)
        if not tirelire_allumee(self.r):
            t["sommet"] = max(t["sommet"], pnl)       # les gains faits tirelire eteinte ne seront pas convertis apres coup
            t["cagnotte"], t["motif"] = 0.0, "éteinte"   # la cagnotte en attente est abandonnee, le bitcoin achete reste
            return
        maintenant = int(self.horloge())
        debut_jour = maintenant // JOUR * JOUR
        if pnl > t["sommet"]:                         # seulement les gains au-dessus du plus haut resultat deja atteint
            part = (pnl - t["sommet"]) * self.r["tirelire_part"] / 100
            t["sommet"] = pnl
            if part > 0:
                t["cagnotte"] = round(t["cagnotte"] + part, 4)
                self.note("tirelire", "Tirelire bitcoin : %.2f EUR des gains réalisés mis de côté (cagnotte %.2f EUR)."
                          % (part, t["cagnotte"]))
        if t["jour"] < debut_jour:                    # un seul versement par jour, meme apres plusieurs jours d'arret
            t["jour"] = debut_jour
            plafond = max(TIRELIRE_RETARD_JOURS * self.r["tirelire"], 2 * (t["minimum"] or 5.0))
            if self.r["tirelire"] > 0 and t["cagnotte"] < plafond:
                t["cagnotte"] = round(t["cagnotte"] + self.r["tirelire"], 4)
        self.sauver()
        if t.get("intention"):
            return
        if arrete:
            t["motif"] = "arrêt définitif en place : aucun achat"
            return
        if not self.achats:
            t["motif"] = "interrupteur réel retiré : aucun achat"
            return
        if maintenant - int(t["vu"] or 0) < TIRELIRE_PAUSE:
            return                                    # le prix du bitcoin n'est relu qu'une fois par heure
        info = paires_eur(self.k, PAIRE_BTC).get(PAIRE_BTC)
        c = cours(self.k, {PAIRE_BTC}).get(PAIRE_BTC)
        if not info or not c or c["ask"] <= 0:
            t["motif"] = "cours du bitcoin indisponible"
            return
        limite = au_pas(c["ask"] * (1 + GLISSEMENT_MAX_PCT / 100), info)
        unite = limite * (1 + FRAIS_PCT / 100)        # ce qu'un bitcoin peut couter au pire, frais compris
        t["vu"], t["minimum"] = maintenant, round(max(info["ordermin"] * unite, info["costmin"]) + 0.005, 2)
        volume = arrondi_bas(t["cagnotte"] / unite, info["lot_dec"])
        if volume < info["ordermin"] or volume * limite < info["costmin"]:
            t["motif"] = "cagnotte %.2f EUR : il faut %.2f EUR pour le plus petit achat de Kraken" % (t["cagnotte"], t["minimum"])
            return
        if info["statut"] != "online":
            t["motif"] = "paire BTC en maintenance chez Kraken"
            return
        ecart = (c["ask"] - c["bid"]) / c["bid"] * 100 if c["bid"] > 0 else 999.0
        if ecart > ECART_MAX_PCT:
            t["motif"] = "écart achat-vente de %.2f %% : achat remis" % ecart
            return
        cout = volume * unite
        solde = self.b.solde_eur()
        if solde - cout < self.r["tirelire_reserve"]:
            t["motif"] = ("pas assez d'euros libres : %.2f EUR sur Kraken, il en faut %.2f (achat %.2f + réserve %g)"
                          % (solde, cout + self.r["tirelire_reserve"], cout, self.r["tirelire_reserve"]))
            return
        t["intention"] = {"ref": self.reference(), "quand": maintenant, "volume": volume, "txid": None}
        self.sauver()
        try:
            t["intention"]["txid"] = self.b.acheter(info, volume, limite, t["intention"]["ref"])
        except Incertain as e:
            return self.note("incertain", "Tirelire bitcoin : réponse de Kraken perdue (%s). Vérification au prochain "
                             "passage, aucun second envoi." % e, alerte=True)
        except ErreurKraken as e:
            t["intention"], t["motif"] = None, "achat refusé par Kraken (%s)" % e
            self.sauver()
            return self.note("alerte", "Tirelire bitcoin : " + t["motif"] + ".")
        self.sauver()
        self.tirelire_finir()

    def passage(self):
        self.reprendre_intention()
        prix = cours(self.k, set(self.e["positions"])) if self.e["positions"] else {}
        self.surveiller(prix)
        arrete = self.controler_perte(prix)
        self.journee(arrete)
        try:
            self.tirelire(arrete)
        except Exception as e:                        # la tirelire ne doit jamais gener le trading
            self.note("erreur", "Tirelire bitcoin : %s (nouvel essai au prochain passage)." % e)
        self.e["dernier_passage"] = int(self.horloge())
        self.e["echecs"] = 0
        self.e["resume"]["cours"] = {p: (prix.get(p) or {}).get("bid") for p in self.e["positions"]}
        self.sauver()


# =====================================================================================================================
# Assemblage et commandes
# =====================================================================================================================
def alerter_telegram(ch):
    def envoyer(texte):
        env = {}
        try:
            with open(ch.env, encoding="utf-8") as f:
                for ligne in f:
                    if "=" in ligne and not ligne.lstrip().startswith("#"):
                        a, b = ligne.strip().split("=", 1)
                        env[a.strip()] = b.strip().strip('"').strip("'")
        except Exception:
            return
        jeton, salon = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
        if jeton and salon:
            transport_http("https://api.telegram.org/bot%s/sendMessage" % jeton,
                           urllib.parse.urlencode({"chat_id": salon, "text": texte}).encode(), delai=10)
    return envoyer


def etiquette(ch, mode):
    return "[Kraken témoin, aucun argent] " if ch.temoin else "[KRAKEN RÉEL] " if mode == "reel" else "[Kraken à blanc, aucun argent] "


def chemins_temoin(ch):
    """Les fichiers du portefeuille temoin : sous-dossier temoin/, et un chemin de cle qui n'existe pas."""
    dossier = os.path.join(ch.dossier, "temoin")
    os.makedirs(dossier, exist_ok=True)
    return Chemins(dossier, os.path.join(dossier, "aucune_cle"), temoin=True)


def choisir_mode(ch, maintenant):
    """Renvoie (mode, achats_autorises, explication). Le reel exige cle + verification + interrupteur ; des positions
    reelles deja ouvertes restent gerees meme si l'interrupteur est retire (sans nouvel achat)."""
    if ch.temoin:
        return "blanc", True, "à blanc — portefeuille témoin (aucune clé, aucun ordre réel)"
    r = charger_reglages(ch)
    cle, _ = lire_cle(ch)
    ouvertes = bool((lire_json(ch.etat("reel"), {}) or {}).get("positions"))
    if cle and cle_verifiee(ch):
        if r["reel"]:
            return "reel", True, "RÉEL"
        if ouvertes:
            return "reel", False, "RÉEL en gestion seule (interrupteur retiré, positions encore ouvertes)"
    if r["reel"]:
        return "blanc", True, "à blanc — le réel est demandé mais " + ("la clé n'est pas vérifiée" if cle else "aucune clé n'est enregistrée")
    return "blanc", True, "à blanc (aucun ordre réel)"


def construire(ch, transport=transport_http, dormir=time.sleep, horloge=time.time, alerter=None):
    mode, achats, texte = choisir_mode(ch, horloge())
    cle, secret = lire_cle(ch) if mode == "reel" else (None, None)
    k = Kraken(transport, cle, secret, dormir, horloge, ch.nonce if mode == "reel" else None)
    etat = charger_etat(ch, mode, horloge())
    bourse = BourseReelle(k) if mode == "reel" else BourseBlanche(k, etat, horloge)
    return Moteur(ch, k, mode, charger_reglages(ch), etat, bourse, horloge,
                  alerter if alerter is not None else alerter_telegram(ch), achats), texte


def verrou(ch):
    f = open(ch.verrou, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def cmd_passage(ch, **kw):
    v = verrou(ch)
    if v is None:
        print("Un passage est déjà en cours : rien n'a été fait.")
        return 0
    try:
        try:
            mot, texte = construire(ch, **kw)
        except Exception as e:
            print("ARRÊT : %s" % e)
            return 1
        try:
            mot.passage()
        except Exception as e:
            mot.e["echecs"] = int(mot.e.get("echecs") or 0) + 1
            mot.note("erreur", "Passage interrompu : %s" % e, alerte=mot.e["echecs"] in (4, 96))
            try:
                mot.sauver()
            except Exception:
                pass
            print("\n".join(mot.lignes))
            return 1
        horodatage = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(mot.horloge()))
        print("%s — mode %s — %d position(s)%s" % (horodatage, texte, len(mot.e["positions"]),
                                                   (" — " + " | ".join(mot.lignes)) if mot.lignes else ""))
        return 0
    finally:
        v.close()


def _date(t):
    return time.strftime("%d/%m %H:%M", time.gmtime(t)) if t else "jamais"


def cmd_etat(ch, horloge=time.time):
    mode, achats, texte = choisir_mode(ch, horloge())
    r = charger_reglages(ch)
    cle, _ = lire_cle(ch)
    print("MODE : " + texte)
    print("Clé Kraken : %s ; interrupteur réel : %s" % (
        ("enregistrée et vérifiée" if cle_verifiee(ch) else "enregistrée, PAS vérifiée") if cle else "aucune",
        "mis" if r["reel"] else "non mis"))
    print("Réglages : " + " ; ".join("%s = %g" % (LIBELLES[n], r[n]) for n in BORNES if n not in REGLAGES_TIRELIRE))
    for m in ("reel", "blanc"):
        if os.path.exists(ch.stop(m)):
            print("ARRÊT DÉFINITIF en place (%s) : %s" % (os.path.basename(ch.stop(m)), open(ch.stop(m), encoding="utf-8").read().strip()))
    essais = (lire_json(ch.etat("reel"), {}) or {}).get("essais") or []
    if essais:
        print("Essais réels faits : %d ; coût total %.2f EUR (comptés à part, pas dans les trades)." % (len(essais), -sum(t["pnl"] for t in essais)))
    if mode == "blanc" and (lire_json(ch.etat("reel"), {}) or {}).get("positions"):
        print("ATTENTION : des positions RÉELLES sont ouvertes mais la clé n'est plus valide : leurs stops restent chez "
              "Kraken, mais le module ne les gère plus. Refaites : python3 kraken_reel.py cle")
    e = lire_json(ch.etat(mode), None)
    if not e:
        print("Aucun passage encore enregistré dans ce mode.")
        return 0
    res = e.get("resume") or {}
    print("Dernier passage : %s UTC ; dernière journée traitée : %s" % (_date(e.get("dernier_passage")), res.get("jour", "aucune")))
    if "btc" in res:
        print("BTC %s EUR, moyenne %d jours %s EUR -> %s" % (res["btc"], MOYENNE_BTC, res["moyenne_btc"],
              "achats permis" if res.get("btc_ok") else "AUCUN ACHAT tant que BTC est sous sa moyenne"))
    if res.get("oi") is not None:
        print("Contrats BTC (Kraken Futures) : positions ouvertes %+.1f %% sur %d jours -> %s" % (
            res["oi"], OI_JOURS, "filtre éteint" if not r["oi"] else "AUCUN ACHAT ce jour-là" if res.get("oi_bloque") else "achats permis"))
    if res.get("entrees"):
        print("Dernière journée : " + res["entrees"] + ((" ; écartés : " + " ; ".join(res["ecartes"])) if res.get("ecartes") else ""))
    print("Positions ouvertes : %d sur %d" % (len(e["positions"]), r["positions"]))
    for p in e["positions"].values():
        offre = (res.get("cours") or {}).get(p["paire"])
        latent = (" ; maintenant %.8g (%+.2f EUR)" % (offre, p["volume"] * offre * (1 - FRAIS_PCT / 100) - p["cout"] - p["frais_entree"])) if offre else ""
        print("  %s : %.8g achetés à %.8g le %s (%.2f EUR) ; stop %.8g %s%s%s" % (
            p["alt"], p["volume"], p["prix_entree"], _date(p["ouvert"]), p["cout"], p["stop"],
            "posé chez Kraken" if p.get("stop_txid") else "PAS ENCORE POSÉ", latent,
            (" ; sortie en cours : " + p["sortie"]) if p.get("sortie") else ""))
    clos = e.get("clos") or []
    gagnants = sum(1 for t in clos if t["pnl"] > 0)
    print("Trades terminés : %d (%d gagnants) ; résultat réalisé : %+.2f EUR ; avec les positions ouvertes : %+.2f EUR" % (
        len(clos), gagnants, e.get("pnl_realise", 0.0), res.get("resultat", e.get("pnl_realise", 0.0))))
    for t in clos[-5:]:
        print("  %s %s -> %s : %+.2f EUR (%+.2f R), %s" % (t["alt"], _date(t["ouvert"]), _date(t["ferme"]), t["pnl"], t["r"], t["motif"]))
    print(_ligne_tirelire(r, e))
    return 0


def _ligne_tirelire(r, e):
    t = lire_tirelire(dict(e, tirelire=dict(e.get("tirelire") or {})))
    texte = "Tirelire bitcoin : " + texte_tirelire(r)
    if tirelire_allumee(r):
        texte += " ; cagnotte %.2f EUR" % t["cagnotte"]
    if t["btc"] > 0:
        texte += " ; %.8f BTC mis de côté en %d achat(s) pour %.2f EUR" % (t["btc"], len(t["achats"]), t["depense"])
    if tirelire_allumee(r) and t["motif"]:
        texte += " ; " + t["motif"]
    return texte + (" (détail : python3 kraken_reel.py tirelire)" if tirelire_allumee(r) or t["btc"] > 0 else
                    " (explications : python3 kraken_reel.py tirelire)")


def cmd_tirelire(ch, transport=transport_http, dormir=time.sleep, horloge=time.time):
    """Lecture seule : ou en est la tirelire bitcoin. Aucun ordre, aucun fichier modifie."""
    mode, _, texte = choisir_mode(ch, horloge())
    r = charger_reglages(ch)
    e = lire_json(ch.etat(mode), None) or {}
    t = lire_tirelire(dict(e, tirelire=dict(e.get("tirelire") or {})))
    print("Tirelire bitcoin — mode %s : %s." % (texte, texte_tirelire(r)))
    if tirelire_allumee(r):
        print("Cagnotte en attente : %.2f EUR%s." % (t["cagnotte"], (" (plus petit achat de Kraken : environ %.2f EUR)" % t["minimum"]) if t["minimum"] else ""))
        if t["motif"]:
            print("Dernier état : " + t["motif"] + ".")
        if t.get("intention"):
            print("Un achat est en cours de vérification chez Kraken.")
    if t["btc"] > 0:
        print("Bitcoin mis de côté : %.8f BTC en %d achat(s), pour %.2f EUR frais compris (dont %.2f EUR de frais) ; prix moyen %.0f EUR."
              % (t["btc"], len(t["achats"]), t["depense"], t["frais"], t["depense"] / t["btc"]))
        try:
            offre = cours(Kraken(transport, dormir=dormir, horloge=horloge), {PAIRE_BTC})[PAIRE_BTC]["bid"]
            print("Valeur aujourd'hui : %.2f EUR (%+.2f EUR) au cours de %.0f EUR." % (t["btc"] * offre, t["btc"] * offre - t["depense"], offre))
        except Exception:
            print("Valeur aujourd'hui : cours du bitcoin indisponible pour l'instant.")
        for a in t["achats"][-5:]:
            print("  %s : %.8f BTC à %.0f EUR (%.2f EUR, frais %.2f)" % (_date(a["quand"]), a["volume"], a["prix"], a["cout"], a["frais"]))
    else:
        print("Aucun bitcoin mis de côté pour l'instant.")
    print("Ce que c'est : de l'épargne en bitcoin, à part du trading. C'est un ACHAT avec vos euros : rien n'est gratuit et le "
          "bitcoin peut baisser. Le module ne revend jamais ce bitcoin, ne le protège par aucun stop et ne le compte pas dans "
          "la perte maximale. Il reste sur votre compte%s." % (" Kraken" if mode == "reel" else " (ici à blanc : aucun argent)"))
    print("Régler : python3 kraken_reel.py regler tirelire 1        (euros par jour, de 0 à 20)")
    print("         python3 kraken_reel.py regler tirelire_part 50   (part des gains réalisés, en %)")
    print("         python3 kraken_reel.py regler tirelire_reserve 10 (euros laissés libres pour le trading)")
    print("Éteindre : python3 kraken_reel.py tirelire eteindre")
    return 0


def cmd_tirelire_eteindre(ch):
    _regler(ch, "tirelire", 0.0)
    _regler(ch, "tirelire_part", 0.0)
    print("Tirelire bitcoin éteinte : plus aucun achat, la cagnotte en attente est abandonnée. Le bitcoin déjà acheté reste sur le compte.")
    return 0


def cmd_signaux(ch, transport=transport_http, dormir=time.sleep, horloge=time.time):
    """Lecture seule : ce que la strategie voit ce matin. Aucun ordre, aucun fichier modifie."""
    k = Kraken(transport, dormir=dormir, horloge=horloge)
    marche = lire_marche(k, horloge(), set(), complet=True, meme_si_btc_bas=True)
    b = marche["btc"]
    print("Journée du %s (bougies terminées)." % time.strftime("%d/%m/%Y", time.gmtime(marche["jour"])))
    print("BTC : %.0f EUR ; moyenne %d jours : %.0f EUR -> %s" % (b["cloture"], MOYENNE_BTC, b["moyenne"],
          "achats permis" if marche["btc_ok"] else "AUCUN ACHAT (BTC sous sa moyenne)"))
    oi, filtre = positions_ouvertes_btc(transport, marche["jour"]), charger_reglages(ch)["oi"]
    print("Contrats BTC (Kraken Futures) : %s -> %s" % (
        ("positions ouvertes %+.1f %% sur %d jours" % (oi["variation"], OI_JOURS)) if oi else "mesure indisponible",
        "filtre éteint" if not filtre else "filtre ignoré" if not oi else "achats permis" if oi["hausse"]
        else "AUCUN ACHAT (positions ouvertes en baisse)"))
    print("Les %d paires EUR les plus échangées (médiane 30 jours) :" % len(marche["top"]))
    for p in marche["top"]:
        m, info = marche["mesures"][p], marche["infos"][p]
        print("  %-10s %9.0f k EUR/jour  clôture %-12.8g plus haut 20 j %-12.8g  stop %4.1f %%  %s" % (
            info["alt"], m["volume_eur"] / 1000, m["cloture"], m["haut_canal"], ATR_MULT * m["atr"] / m["cloture"] * 100,
            "SIGNAL D'ACHAT" + ("" if marche["btc_ok"] else " (bloqué par le filtre BTC)") if signal_entree(m) else ""))
    return 0


def _resume_compte(ch, maintenant, depuis, marche=True):
    """Lignes de resume d'un compte (reel, a blanc ou temoin) a partir de son fichier d'etat. Lecture seule."""
    mode, _, texte = choisir_mode(ch, maintenant)
    e = lire_json(ch.etat(mode), None)
    if not e:
        return ["Mode %s : aucun passage enregistré." % texte]
    r, res, clos = charger_reglages(ch), e.get("resume") or {}, e.get("clos") or []
    lignes = ["Mode %s. Dernier passage : %s UTC." % (texte, _date(e.get("dernier_passage")))]
    if marche and "btc" in res:
        lignes.append("BTC %.0f EUR, moyenne %d jours %.0f EUR : %s." % (
            res["btc"], MOYENNE_BTC, res["moyenne_btc"], "achats permis" if res.get("btc_ok") else "aucun achat"))
    if marche and res.get("oi") is not None:
        lignes.append("Contrats BTC : positions ouvertes %+.1f %% sur %d jours (filtre %s)." % (
            res["oi"], OI_JOURS, "allumé" if r["oi"] else "éteint"))
    recents = [t for t in clos if t.get("ferme", 0) >= depuis]
    lignes.append("Positions ouvertes : %d sur %d%s." % (len(e.get("positions") or {}), r["positions"],
                  (" (" + ", ".join(p["alt"] for p in e["positions"].values()) + ")") if e.get("positions") else ""))
    lignes.append("Trades terminés : %d (%d gagnants), résultat %+.2f EUR ; sur 7 jours : %d, %+.2f EUR." % (
        len(clos), sum(1 for t in clos if t["pnl"] > 0), e.get("pnl_realise", 0.0), len(recents), sum(t["pnl"] for t in recents)))
    if os.path.exists(ch.stop(mode)):
        lignes.append("ARRÊT DÉFINITIF en place : plus aucun achat.")
    if tirelire_allumee(r) or (e.get("tirelire") or {}).get("btc"):
        lignes.append(_ligne_tirelire(r, e).split(" (détail")[0] + ".")
    return lignes


def cmd_veille(ch, horloge=time.time, alerter=None):
    """Lancee chaque heure par un minuteur A PART de celui des passages. Lecture seule des fichiers d'etat, aucun appel
    a Kraken, aucun ordre. Deux roles : prevenir si plus aucun passage ne reussit, et envoyer un resume le lundi."""
    envoyer = alerter if alerter is not None else alerter_telegram(ch)
    maintenant = int(horloge())
    v = lire_json(ch.veille, {}) or {}
    v.setdefault("premiere", maintenant)
    v.setdefault("retards", {})
    comptes = [("principal", ch)]
    if os.path.isdir(os.path.join(ch.dossier, "temoin")):
        comptes.append(("temoin", chemins_temoin(ch)))

    def dire(texte):
        print(texte)
        try:
            envoyer(texte)
            return True
        except Exception as e:
            print("Envoi Telegram impossible : %s" % e)
            return False

    for nom, c in comptes:
        mode, _, _ = choisir_mode(c, maintenant)
        e = lire_json(c.etat(mode), None) or {}
        dernier = int(e.get("dernier_passage") or 0) or v["premiere"]
        heures = (maintenant - dernier) / 3600.0
        deja = v["retards"].get(nom)
        if heures > RETARD_ALERTE_H:
            if not deja or maintenant - deja >= RAPPEL_ALERTE_H * 3600:
                ouvertes = len(e.get("positions") or {})
                if dire(etiquette(c, mode) + "Aucun passage réussi depuis %.0f h (dernier : %s UTC). Le minuteur est peut-être "
                        "arrêté ou Kraken injoignable.%s Voir : tail -5 ~/agent-ia/%s"
                        % (heures, _date(dernier), (" %d position(s) ouverte(s) : leurs stops restent posés chez Kraken."
                                                    % ouvertes) if ouvertes and mode == "reel" else "",
                           "kraken_temoin.log" if c.temoin else "kraken_reel.log")):
                    v["retards"][nom] = maintenant
        elif deja:
            if dire(etiquette(c, mode) + "Les passages ont repris (dernier : %s UTC)." % _date(dernier)):
                v["retards"].pop(nom, None)
    semaine = (maintenant - 4 * JOUR - HEURE_RESUME * 3600) // (7 * JOUR)      # change le lundi a 7 h UTC
    if v.get("semaine") != semaine:
        lignes = ["Kraken — résumé de la semaine"] + _resume_compte(ch, maintenant, maintenant - 7 * JOUR)
        if len(comptes) > 1:
            lignes += ["", "Portefeuille témoin (aucun argent) :"] + _resume_compte(comptes[1][1], maintenant, maintenant - 7 * JOUR, marche=False)[1:]
        if dire("\n".join(lignes)):
            v["semaine"] = semaine
    ecrire_json(ch.veille, v)
    return 0


def cmd_verifier(ch, transport=transport_http, dormir=time.sleep, horloge=time.time):
    """Controle la cle sans rien acheter ni vendre : lecture du solde, ordre d'essai « validate » (Kraken le verifie
    et ne le place pas), et refus si la cle a le droit de retirer des fonds."""
    cle, secret = lire_cle(ch)
    if not cle:
        print("Aucune clé enregistrée. Commande : python3 kraken_reel.py cle")
        return 1
    k = Kraken(transport, cle, secret, dormir, horloge, ch.nonce)
    ok, retrait, erreurs = True, None, {}
    print("Forme de la clé enregistrée : " + forme_cle(cle, secret) + ".")

    def refuser(texte):
        ecrire_json(ch.verif, {"ok": False, "empreinte": empreinte(cle), "quand": int(horloge())})
        print(texte)
        print("CLE_REFUSEE : les autres essais n'ont pas été faits.")
        return 1

    def essai(nom, f):
        nonlocal ok
        try:
            print("  OK    " + nom + " : " + str(f()))
        except Exception as e:
            ok = False
            erreurs[nom] = e
            print("  ÉCHEC " + nom + " : " + str(e))

    def solde():
        s = k.prive("Balance")
        autres = sum(1 for a, v in s.items() if a != "ZEUR" and float(v) > 0)
        return "%.2f EUR disponibles ; %d autre(s) actif(s) sur le compte, que le module ne touchera jamais" % (float(s.get("ZEUR") or 0), autres)

    def ordre_essai():
        info = paires_eur(k)[PAIRE_BTC]
        c = cours(k, {PAIRE_BTC})[PAIRE_BTC]
        try:
            k.prive("AddOrder", {"ordertype": "limit", "type": "buy", "pair": info["alt"], "timeinforce": "IOC",
                                 "volume": "%.*f" % (info["lot_dec"], info["ordermin"]),
                                 "price": "%.*f" % (info["prix_dec"], au_pas(c["bid"] * 0.5, info)),
                                 "oflags": "fciq", "userref": 1, "validate": "true"}, relance=False)
        except ErreurKraken as e:
            if not e.contient("Insufficient funds"):
                raise
            return "droit de créer des ordres présent, mais pas assez d'euros pour le plus petit ordre"
        return "Kraken accepte la forme des ordres (ordre d'essai non placé)"

    def annulation():
        try:
            k.prive("CancelOrder", {"txid": "OAAAAA-AAAAA-AAAAAA"}, relance=False)
        except ErreurKraken as e:
            if any(e.contient(x) for x in ("Permission denied", "EAPI", "lockout", "EService")):
                raise                                 # « ordre inconnu » prouve le droit ; ces erreurs-la, non
        return "droit présent"

    def retrait_interdit():
        nonlocal retrait
        try:
            k.prive("WithdrawMethods", {}, relance=False)
        except ErreurKraken as e:
            if e.contient("Permission denied"):
                retrait = False
                return "cette clé ne peut PAS retirer de fonds"
            raise
        retrait = True
        raise RuntimeError("cette clé PEUT retirer des fonds. Refusée : créez une clé sans le droit « Withdraw »")

    print("Vérification de la clé (aucun ordre n'est placé) :")
    essai("lecture du solde", solde)
    e = erreurs.get("lecture du solde")                 # inutile d'insister si Kraken ne reconnait pas la cle
    if isinstance(e, ErreurKraken) and e.contient("Invalid key"):
        return refuser(CAUSES_CLE_INCONNUE)
    if isinstance(e, ErreurKraken) and e.contient("Invalid signature"):
        return refuser("Kraken reconnaît la clé API mais pas la clé privée : le deuxième texte collé n'est pas le bon "
                       "ou est incomplet.\nRelancez : python3 kraken_reel.py cle")
    if isinstance(e, ErreurKraken) and e.contient("Temporary lockout"):
        return refuser("Kraken bloque ce serveur quelques minutes après plusieurs essais avec une clé refusée.\n"
                       "Attendez 15 minutes, puis : python3 kraken_reel.py verifier")
    essai("lecture des ordres ouverts", lambda: "%d ordre(s) ouvert(s) sur le compte" % len(k.prive("OpenOrders").get("open") or {}))
    essai("lecture des ordres terminés", lambda: (k.prive("ClosedOrders", {"start": int(horloge()) - 3600}), "droit présent")[1])
    essai("création d'ordre", ordre_essai)
    essai("annulation d'ordre", annulation)
    essai("droit de retrait", retrait_interdit)
    ecrire_json(ch.verif, {"ok": bool(ok and retrait is False), "empreinte": empreinte(cle), "quand": int(horloge())})
    print("CLE_VERIFIEE : la clé convient." if ok and retrait is False else
          "CLE_REFUSEE : corrigez les lignes ÉCHEC (droits de la clé sur Kraken), puis relancez la vérification.")
    return 0 if ok and retrait is False else 1


def _propre(texte):
    """Retire ce qu'un collage sur telephone peut ajouter : sequences du terminal, espaces, caracteres invisibles."""
    texte = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]", "", texte)
    return "".join(c for c in texte if 33 <= ord(c) <= 126)


def forme_cle(cle, secret):
    """Decrit la cle sans la montrer : longueurs seulement."""
    return ("clé API de %d caractères, clé privée de %d caractères (chez Kraken : d'habitude 56 et 88)"
            % (len(cle or ""), len(secret or "")))


CAUSES_CLE_INCONNUE = """Kraken ne reconnaît pas cette clé API. Causes possibles, de la plus fréquente à la plus rare :
  1. le texte collé n'est pas le bon ou est incomplet (comparez les longueurs ci-dessus à 56 et 88) ;
  2. la clé a été créée ailleurs que dans Kraken Pro > Settings > API (une clé « Futures » ne marche pas ici) ;
  3. la clé a une date d'expiration dépassée, ou a été supprimée ;
  4. la clé est limitée à une adresse IP qui n'est pas celle de ce serveur.
Le plus simple : supprimez cette clé sur Kraken, créez-en une neuve, puis relancez : python3 kraken_reel.py cle
N'insistez pas avec une clé refusée : au bout de plusieurs essais, Kraken bloque ce serveur quelques minutes."""


def cmd_cle(ch, lire=getpass.getpass, **kw):
    print("La saisie est masquée : rien ne s'affiche quand vous collez, c'est normal.")
    cle = _propre(lire("Collez la clé API (API Key) puis Entrée : "))
    secret = _propre(lire("Collez la clé privée (Private Key) puis Entrée : "))
    if cle and cle == secret:
        print("Le même texte a été collé deux fois : rien n'a été enregistré. Copiez « API key », collez, "
              "puis copiez « Private key », collez.")
        return 1
    if len(cle) >= 80 > len(secret) >= 40:
        cle, secret = secret, cle
        print("Les deux textes étaient dans l'ordre inverse (clé privée en premier) : ils ont été remis dans l'ordre.")
    try:
        if len(cle) < 20 or len(base64.b64decode(secret, validate=True)) < 32:
            raise ValueError
    except Exception:
        print("Ces deux textes ne ressemblent pas à une clé Kraken : rien n'a été enregistré.")
        return 1
    ecrire_json(ch.cle, {"cle": cle, "secret": secret}, prive=True)
    os.chmod(ch.cle, 0o600)
    print("Clé enregistrée dans %s (lisible par vous seul)." % ch.cle)
    return cmd_verifier(ch, **kw)


def _regler(ch, nom, valeur):
    brut = lire_json(ch.reglages, {})
    brut[nom] = valeur
    ecrire_json(ch.reglages, brut)


def cmd_reel(ch, lire=input, **kw):
    if not cle_verifiee(ch):
        print("Le réel exige une clé vérifiée. Commandes : python3 kraken_reel.py cle   puis   python3 kraken_reel.py verifier")
        return 1
    r = charger_reglages(ch)
    print("Passage en RÉEL avec de l'argent réel sur Kraken :")
    print("  " + "\n  ".join("%s : %g" % (LIBELLES[n], r[n]) for n in BORNES if n not in REGLAGES_TIRELIRE))
    print("  tirelire bitcoin : " + texte_tirelire(r) + (" (achats de bitcoin avec de l'argent réel)" if tirelire_allumee(r) else ""))
    print("  Aucun gain n'est garanti. Les années de baisse, cette stratégie perd.")
    if _propre(lire("Tapez REEL pour confirmer : ")).upper() != "REEL":
        print("Non confirmé : le module reste à blanc.")
        return 1
    _regler(ch, "reel", True)
    print("REEL_ACTIVE : le prochain passage (toutes les 15 minutes) utilisera le compte Kraken.")
    return 0


def cmd_blanc(ch):
    _regler(ch, "reel", False)
    print("Interrupteur réel retiré. Plus aucun achat réel ; les positions réelles déjà ouvertes restent gérées jusqu'à leur sortie.")
    return 0


def cmd_regler(ch, nom, valeur):
    if nom not in BORNES:
        print("Réglages possibles : " + ", ".join("%s (%s, de %g à %g)" % (n, LIBELLES[n], *BORNES[n]) for n in BORNES))
        return 1
    try:
        v = float(str(valeur).replace(",", "."))
    except ValueError:
        print("Valeur illisible : " + str(valeur))
        return 1
    bas, haut = BORNES[nom]
    if not bas <= v <= haut:
        print("Refusé : %s doit rester entre %g et %g." % (LIBELLES[nom], bas, haut))
        return 1
    if nom in ENTIERS and v != int(v):
        print("Refusé : %s demande un nombre entier." % LIBELLES[nom])
        return 1
    _regler(ch, nom, int(v) if nom in ENTIERS else v)
    print("Réglé : %s = %g" % (LIBELLES[nom], v))
    if nom in REGLAGES_TIRELIRE:
        r = charger_reglages(ch)
        mode = choisir_mode(ch, time.time())[0]
        print("Tirelire bitcoin : " + texte_tirelire(r) + ".")
        if tirelire_allumee(r):
            print(("ARGENT RÉEL : le module achètera du bitcoin sur votre compte Kraken dès que la cagnotte couvrira le plus "
                   "petit ordre (quelques euros)." if mode == "reel" else
                   "Ici à blanc : aucun argent, les achats sont simulés.") +
                  " Il ne le revend jamais. Éteindre : python3 kraken_reel.py tirelire eteindre")
    return 0


def cmd_liquider(ch, lire=input, **kw):
    v = verrou(ch)
    if v is None:
        print("Un passage est en cours : réessayez dans une minute.")
        return 1
    try:
        mot, texte = construire(ch, **kw)
        if not mot.e["positions"]:
            print("Aucune position ouverte (mode %s)." % texte)
            return 0
        print("Mode %s. Positions du module : %s" % (texte, ", ".join(p["alt"] for p in mot.e["positions"].values())))
        if _propre(lire("Tapez VENDRE pour tout vendre au marché : ")).upper() != "VENDRE":
            print("Non confirmé : rien n'a été vendu.")
            return 1
        for pos in list(mot.e["positions"].values()):
            mot.sortir(pos, "vente demandée par l'utilisateur")
        print("\n".join(mot.lignes))
        return 0
    finally:
        v.close()


def cmd_essai(ch, lire=input, transport=transport_http, dormir=time.sleep, horloge=time.time, alerter=None):
    """Essai REEL du circuit complet, une seule fois et au plus petit montant du module : achat de BTC, stop pose chez
    Kraken, controle du stop tel que Kraken l'a enregistre, retrait du stop, revente. Il passe par les memes fonctions
    que le module (ouvrir, proteger, sortir). Si l'essai est interrompu, la position reste une position normale du
    module : son stop est chez Kraken et les passages suivants la gerent."""
    if not cle_verifiee(ch):
        print("L'essai exige une clé vérifiée. Commande : python3 kraken_reel.py cle")
        return 1
    v = verrou(ch)
    if v is None:
        print("Un passage est en cours : réessayez dans une minute.")
        return 1
    try:
        cle, secret = lire_cle(ch)
        k = Kraken(transport, cle, secret, dormir, horloge, ch.nonce)
        etat = charger_etat(ch, "reel", horloge())
        mot = Moteur(ch, k, "reel", charger_reglages(ch), etat, BourseReelle(k), horloge,
                     alerter if alerter is not None else alerter_telegram(ch), True)
        if os.path.exists(ch.stop("reel")):
            print("Arrêt définitif en place (%s) : pas d'essai." % os.path.basename(ch.stop("reel")))
            return 1
        if PAIRE_BTC in etat["positions"] or etat.get("intention"):
            print("Le module a déjà une position BTC ou un achat en cours : pas d'essai maintenant.")
            return 1
        try:
            info = paires_eur(k)[PAIRE_BTC]
            m = mesures(bougies_paire(k, PAIRE_BTC, horloge(), combler_fin=False))
            c = cours(k, {PAIRE_BTC})[PAIRE_BTC]
            solde = mot.b.solde_eur()
        except Exception as e:
            print("Essai impossible : Kraken ne répond pas correctement (%s). Rien n'a été acheté." % e)
            return 1
        volume, raison = taille(info, c["ask"], m["atr"], mot.r["risque"]) if m else (None, "bougies BTC illisibles")
        if volume is None:
            print("Essai impossible : %s. Rien n'a été acheté." % raison)
            return 1
        cout, stop = volume * c["ask"], au_pas(c["ask"] - ATR_MULT * m["atr"], info)
        print("ESSAI RÉEL avec de l'argent réel, une seule fois :")
        print("  1. achat de %.8g BTC, soit environ %.2f EUR (vous avez %.2f EUR disponibles) ;" % (volume, cout, solde))
        print("  2. stop posé chez Kraken vers %.8g EUR (%.1f %% plus bas), puis relu chez Kraken ;"
              % (stop, (c["ask"] - stop) / c["ask"] * 100))
        print("  3. retrait du stop et revente immédiate au marché.")
        print("  Coût attendu : environ %.2f EUR (frais des deux ordres et écart achat-vente)."
              % (cout * (2 * FRAIS_PCT / 100 + (c["ask"] - c["bid"]) / c["ask"])))
        if solde < cout * (1 + GLISSEMENT_MAX_PCT / 100) * (1 + FRAIS_PCT / 100):
            print("Pas assez d'euros disponibles sur Kraken pour cet essai. Rien n'a été acheté.")
            return 1
        for nom, forme in (("stop", lambda: mot.b.poser_stop(info, volume, stop, 1, valider=True)),
                           ("vente au marché", lambda: mot.b.vendre(info, volume, 1, valider=True))):
            try:
                forme()
            except ErreurKraken as e:
                if not e.contient("Insufficient funds"):          # sans BTC sur le compte, ce refus-la est normal
                    print("Kraken refuse la forme de l'ordre de %s (%s). Rien n'a été acheté." % (nom, e))
                    return 1
            except Incertain as e:
                print("Kraken n'a pas répondu au contrôle de l'ordre de %s (%s). Rien n'a été acheté." % (nom, e))
                return 1
        if _propre(lire("Tapez ESSAI pour confirmer : ")).upper() != "ESSAI":
            print("Non confirmé : rien n'a été acheté.")
            return 1
        mot.note("essai", "Essai réel demandé par l'utilisateur : achat, stop, revente de BTC.", alerte=True)
        avant = etat["pnl_realise"]
        raison = mot.ouvrir(info, m)
        pos = etat["positions"].get(PAIRE_BTC)
        for ligne in mot.lignes:
            print("  " + ligne)
        del mot.lignes[:]
        if pos is None:
            if raison:
                print("Achat non fait : %s." % raison)
            reste = "un achat reste à vérifier au prochain passage" if etat.get("intention") else "il ne reste rien d'ouvert"
            print("ESSAI_ECHEC : %s. Envoyez cette sortie." % reste)
            return 1
        constats = []
        try:
            if not pos.get("stop_txid"):
                raise RuntimeError("le stop n'a pas d'identifiant (réponse de Kraken perdue)")
            brut = k.prive("QueryOrders", {"txid": pos["stop_txid"]})[pos["stop_txid"]]
            d = brut.get("descr") or {}
            constats = [("ordre ouvert chez Kraken", brut.get("status") in ("open", "pending")),
                        ("type stop-loss à la vente", d.get("ordertype") == "stop-loss" and d.get("type") == "sell"),
                        ("prix du stop %s = %.8g attendu" % (d.get("price"), pos["stop"]),
                         abs(float(d.get("price") or 0) - pos["stop"]) <= (info.get("pas") or 10 ** -info["prix_dec"]) * 1.01),
                        ("volume %s = %.8g acheté" % (brut.get("vol"), mot.restant(pos)),
                         abs(float(brut.get("vol") or 0) - mot.restant(pos)) < 10 ** -info["lot_dec"])]
        except Exception as e:
            constats = [("relecture du stop chez Kraken (%s)" % e, False)]
        print("Stop relu chez Kraken :")
        for texte, bon in constats:
            print("  %s %s" % ("OK   " if bon else "ÉCART", texte))
        stop_txid = pos.get("stop_txid")
        try:
            mot.sortir(pos, "essai")
        except Exception as e:
            mot.note("erreur", "Revente de l'essai interrompue : %s" % e, alerte=True)
        for ligne in mot.lignes:
            print("  " + ligne)
        if PAIRE_BTC in etat["positions"]:
            print("ESSAI_INCOMPLET : la revente n'est pas encore confirmée. La position reste gérée par le module : "
                  "son stop est chez Kraken et la revente est reprise au prochain passage (dans 15 minutes au plus).")
            print("Pour suivre : python3 kraken_reel.py etat")
            return 1
        trade = etat["clos"].pop()                    # un essai n'est pas un trade de la strategie : range a part
        etat["pnl_realise"] = avant
        etat["essais"].append(trade)
        mot.sauver()
        retire = True
        try:
            retire = not stop_txid or mot.b.ordre(stop_txid)["statut"] != "ouvert"
        except Exception:
            pass
        print("  %s stop retiré de chez Kraken après la revente" % ("OK   " if retire else "ÉCART"))
        print("Résultat de l'essai : %+.2f EUR (achat %.2f EUR, frais %.2f + %.2f EUR)."
              % (trade["pnl"], trade["cout"], trade["frais_entree"], trade["frais_sortie"]))
        if retire and all(bon for _, bon in constats):
            print("ESSAI_REUSSI : achat, stop chez Kraken et revente fonctionnent. Il ne reste rien d'ouvert.")
            return 0
        print("ESSAI_A_REVOIR : la position est revendue, mais un contrôle ci-dessus est en écart. Envoyez cette sortie.")
        return 1
    finally:
        v.close()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ch = Chemins()
    if argv and argv[0] == "temoin":
        ch, argv = chemins_temoin(ch), argv[1:]
        if argv and argv[0] not in ("passage", "etat", "regler", "tirelire"):
            print("Le portefeuille témoin est toujours à blanc. Commandes : temoin | temoin passage | temoin tirelire | temoin regler NOM VALEUR")
            return 1
    commande = argv[0] if argv else "etat"
    if commande == "passage":
        return cmd_passage(ch)
    if commande == "etat":
        return cmd_etat(ch)
    if commande == "signaux":
        return cmd_signaux(ch)
    if commande == "verifier":
        return cmd_verifier(ch)
    if commande == "cle":
        return cmd_cle(ch)
    if commande == "reel":
        return cmd_reel(ch)
    if commande == "blanc":
        return cmd_blanc(ch)
    if commande == "regler" and len(argv) == 3:
        return cmd_regler(ch, argv[1], argv[2])
    if commande == "liquider":
        return cmd_liquider(ch)
    if commande == "essai":
        return cmd_essai(ch)
    if commande == "veille":
        return cmd_veille(ch)
    if commande == "tirelire" and len(argv) == 1:
        return cmd_tirelire(ch)
    if commande == "tirelire" and argv[1:] == ["eteindre"]:
        return cmd_tirelire_eteindre(ch)
    print(__doc__.strip().splitlines()[-1])
    return 1


if __name__ == "__main__":
    sys.exit(main())
