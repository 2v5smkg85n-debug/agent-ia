#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""journee — mode « journee » : viser un gain par jour, s'arreter quand il est atteint. TOUJOURS VIRTUEL.

Demande du 2/12/2026 : gagner 4 % par jour sur le capital, s'arreter pour la journee une fois l'objectif atteint, limiter
la perte d'un trade a 2 %, ne plus dependre du bitcoin mais d'un scan libre des cryptos qui peuvent faire 4 % dans la
journee.

Ce module fait exactement cela, avec un capital FICTIF et les vrais prix de Kraken. Il ne lit aucune cle, n'envoie aucun
ordre, ne touche ni au bot papier ni au module reel, qu'il n'importe pas, et ecrit seulement dans le dossier journee/.
Il n'existe pas de commande pour le passer en reel : ce serait une autre decision, a prendre sur ses resultats.

La regle :
  - scan de toutes les paires EUR de Kraken assez echangees (aucun filtre bitcoin) : volume 24 h >= 100 000 EUR, ecart
    achat-vente <= 1 % (51 cryptos le 2/12/2026). Sont « capables de faire l'objectif » celles dont l'amplitude
    journaliere moyenne sur 14 jours atteint 6 % ;
  - ordre d'achat : d'abord celles qui partent (derniere heure close au-dessus du plus haut des 24 heures precedentes,
    volume au moins double), les plus amples en tete ; ensuite toutes les autres, de la plus forte hausse sur 6 heures
    a la plus faible ;
  - rythme 2 (reglage par defaut depuis les demandes du 2/12 au soir) : il trade tout de suite, des le premier
    passage, sans attendre un depart ni une hausse, et des qu'une place se libere (stop, objectif) il rachete au
    passage suivant, toutes les 5 minutes, jusqu'a l'objectif ou la limite du jour. Une crypto n'est achetee qu'une
    fois par heure. Rythme 1 : seulement les departs et les cryptos en hausse. Rythme 0 : seulement les departs, une
    fois par heure. Changer : python3 journee.py regler non_stop 0 (ou 1, ou 2) ;
  - achat au prix demande ; stop a -2 % ; objectif du trade a +4 % ; vente au bout de 24 h sinon ;
  - mise = (capital - reserve de 200 EUR) / 4 positions ;
  - objectif du jour : des que le gain de la journee (trades fermes + positions ouvertes) atteint 4 % du capital du
    matin, tout est vendu et plus rien n'est ouvert jusqu'au lendemain (jours UTC) ;
  - limite du jour : a -3 % du capital du matin, plus aucune ouverture jusqu'au lendemain.
Frais comptes : ceux de Kraken Pro au premier palier, 0,80 % a l'achat et aux ventes au marche, 0,40 % a l'objectif.

Ce que dit le rejeu de cette regle sur les bougies horaires de Kraken (38 cryptos, 2018 a septembre 2026) : environ
31 % des trades gagnent, quel que soit le rythme ; chaque trade coute en moyenne 1,5 % de sa mise en frais. Rythme 0 :
3 trades par jour, -9 EUR par jour. Rythme 2 : 8 trades par jour, objectif du jour atteint 0,9 % des jours, limite de
perte atteinte plus d'un jour sur deux, -25 EUR par jour en moyenne. Le refaire soi-meme : python3 journee.py rejeu
Ce module sert a le voir en direct, sans argent. Un bon jour ne prouve rien, un mois commence a parler.

Voir en direct : python3 journee.py direct (prix du moment toutes les 10 secondes, Ctrl+C pour quitter), et un message
Telegram a chaque achat et vente (couper : python3 journee.py regler messages 0).

Suivre hors du VPS : la page /journee du tableau de bord (python3 journee.py lien envoie l'adresse sur Telegram) et un
point Telegram toutes les 60 minutes (python3 journee.py regler point 30 pour le rapprocher, 0 pour le couper).

Commandes : passage | etat | direct | lien | scan | regler NOM VALEUR | arreter | reprendre | rejeu [DOSSIER]
"""
import datetime
import fcntl
import glob
import json
import os
import socket
import statistics
import sys
import time
import urllib.parse
import urllib.request

try:
    from zoneinfo import ZoneInfo
except ImportError:          # Python 3.8 : heures affichees en UTC
    ZoneInfo = None


HEURE, JOUR = 3600, 86400
DOSSIER = os.path.dirname(os.path.abspath(__file__))

# --- la regle (les nombres du rejeu ; « regler » permet d'en changer certains, le rejeu ne vaut alors plus) -----------
AMPLITUDE_JOURS = 14
CANAL_HEURES = 24
VOLUME_MULT = 2.0
HAUSSE_HEURES = 6            # non stop : a defaut de depart, une crypto ample qui monte depuis 6 heures
PRESELECTION = 80            # garde-fou de duree : au plus 80 cryptos lues par scan (51 passent les seuils le 2/12/2026)
SCAN_BUDGET = 100            # secondes : un scan ne deborde jamais sur le passage du module reel
ECART_MAX_PCT = 1.0
FRAIS_MARCHE_PCT = 0.80      # Kraken Pro, premier palier, ordre au marche (achat, stop, vente a la duree)
FRAIS_LIMITE_PCT = 0.40      # Kraken Pro, premier palier, ordre limite en attente (vente a l'objectif)
GLISSEMENT_STOP_PCT = 0.2
SCAN_ATTENTE = 5 * 60        # le scan attend xx:05 : jamais en meme temps que le module reel (xx:03, argent reel)
SCAN_RETARD_MAX = 25 * 60    # un signal n'est achete que dans les 25 minutes qui suivent la cloture de l'heure

REGLAGES_DEFAUT = {"capital": 1000.0, "objectif_jour": 4.0, "perte_jour": 3.0, "cible": 4.0, "stop": 2.0,
                   "positions": 4, "reserve": 200.0, "duree": 24, "amplitude": 6.0, "volume": 100_000.0, "non_stop": 2,
                   "messages": 1, "point": 60}
BORNES = {"capital": (50.0, 100_000.0), "objectif_jour": (0.5, 20.0), "perte_jour": (0.5, 20.0), "cible": (0.5, 30.0),
          "stop": (0.5, 10.0), "positions": (1, 10), "reserve": (0.0, 50_000.0), "duree": (1, 168),
          "amplitude": (1.0, 50.0), "volume": (10_000.0, 100_000_000.0), "non_stop": (0, 2), "messages": (0, 1),
          "point": (0, 720)}
LIBELLES = {"capital": "capital fictif de depart (EUR)", "objectif_jour": "objectif du jour (% du capital du matin)",
            "perte_jour": "limite de perte du jour (%)", "cible": "objectif d'un trade (%)", "stop": "stop d'un trade (%)",
            "positions": "positions en meme temps", "reserve": "reserve laissee libre (EUR)",
            "duree": "duree maximale d'un trade (heures)", "amplitude": "amplitude journaliere minimale (%)",
            "volume": "volume 24 h minimal (EUR)",
            "non_stop": "rythme (2 : trade tout de suite et sans arret ; 1 : departs et hausses ; 0 : departs seuls)",
            "messages": "message Telegram a chaque achat et vente (1 : oui ; 0 : non)",
            "point": "point Telegram toutes les N minutes (0 : jamais)"}
ENTIERS = ("positions", "duree", "non_stop", "messages", "point")
MOTS_SORTIE = {"stop": "stop", "objectif": "objectif touché", "duree": "24 h écoulées", "objectif_jour": "objectif du jour"}
MOTS_RAISON = {"elan": "départ", "hausse": "en hausse", "ample": "mobile"}
RYTHMES = {0: "seulement les départs, une fois par heure",
           1: "non stop — départs puis cryptos en hausse ; dès qu'une place est libre, il rachète",
           2: "non stop, tout de suite — toujours en position, jusqu'à l'objectif ou la limite du jour"}


# =====================================================================================================================
# Kraken : lectures PUBLIQUES seulement (prix, paires, bougies). Pas de cle, pas de signature, aucun appel prive :
# ce fichier ne contient pas de quoi passer un ordre. Il est autonome et n'importe aucun autre module du depot.
# =====================================================================================================================
API = "https://api.kraken.com"
STABLES = {"USDT", "USDC", "DAI", "EURT", "EURC", "EUROP", "EURQ", "EURR", "TUSD", "PYUSD", "USDD", "USDE", "USDG",
           "USDQ", "USDR", "USDS", "USDUC", "UST", "PAXG", "WBTC", "TBTC", "LSETH", "LSSOL", "JITOSOL", "MSOL", "MIM",
           "GBP", "AUD", "CAD", "CHF", "JPY", "USD", "EUR", "AED", "ZUSD", "ZGBP", "ZJPY", "ZCAD", "XAUT", "USD1",
           "RLUSD", "FDUSD", "BUSD", "EURS", "AUSD", "USTC", "USDY", "USUAL", "STETH", "WETH", "CBETH", "RETH", "BSOL",
           "XSTSLA"}


class ErreurKraken(Exception):
    def __init__(self, erreurs):
        self.erreurs = [str(e) for e in erreurs]
        super().__init__(", ".join(self.erreurs))

    def contient(self, texte):
        return any(texte.lower() in e.lower() for e in self.erreurs)


def transport_http(url, donnees=None, entetes=None, delai=20):
    req = urllib.request.Request(url, data=donnees, headers=dict(entetes or {}))
    req.add_header("User-Agent", "agent-ia-journee/1")
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.loads(r.read().decode("utf-8"))


class Kraken:
    """Les donnees publiques de Kraken, un appel toutes les 1,1 seconde, trois essais."""

    def __init__(self, transport=transport_http, dormir=time.sleep, pause=1.1):
        self.transport, self.dormir, self.pause = transport, dormir, pause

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


def paires_eur(k):
    """Les paires EUR de Kraken, hors jetons adosses a une monnaie, a l'or ou a une autre crypto."""
    out = {}
    for nom, v in k.public("AssetPairs").items():
        if v.get("quote") not in ("ZEUR", "EUR") or v.get("aclass_base", "currency") != "currency":
            continue
        alt = v.get("altname") or nom
        if (alt[:-3] if alt.endswith("EUR") else alt) in STABLES:
            continue
        out[nom] = {"paire": nom, "alt": alt, "statut": v.get("status", "online")}
    return out


def cours_kraken(k):
    """Prix demande (ask), prix offert (bid) et volume 24 h en euros de toutes les paires."""
    out = {}
    for p, t in k.public("Ticker").items():
        try:
            out[p] = {"ask": float(t["a"][0]), "bid": float(t["b"][0]), "vol24": float(t["v"][1]) * float(t["p"][1])}
        except Exception:
            continue
    return out


def heure_paris(t, secondes=True):
    """L'heure de Paris (ou UTC si le fuseau n'est pas disponible sur la machine)."""
    forme = "%H:%M:%S" if secondes else "%H:%M"
    try:
        return datetime.datetime.fromtimestamp(t, ZoneInfo("Europe/Paris")).strftime(forme)
    except Exception:
        return time.strftime(forme, time.gmtime(t)) + " UTC"


def lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defaut


def ecrire_json(chemin, objet):
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(objet, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, chemin)


def verrou(ch):
    f = open(ch.verrou, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def lire_env(ch):
    env = {}
    try:
        with open(ch.env, encoding="utf-8") as f:
            for ligne in f:
                if "=" in ligne and not ligne.lstrip().startswith("#"):
                    a, b = ligne.strip().split("=", 1)
                    env[a.strip()] = b.strip().strip('"').strip("'")
    except Exception:
        pass
    return env


def alerter_telegram(ch):
    """Envoie sur le Telegram du bot (jeton et salon lus dans .env). Sans .env : ne fait rien. Renvoie True si envoye."""
    def envoyer(texte):
        env = lire_env(ch)
        jeton, salon = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
        if not (jeton and salon):
            return False
        transport_http("https://api.telegram.org/bot%s/sendMessage" % jeton,
                       urllib.parse.urlencode({"chat_id": salon, "text": texte}).encode(), delai=10)
        return True
    return envoyer


class Chemins:
    def __init__(self, dossier=None):
        self.racine = dossier or os.environ.get("JOURNEE_DOSSIER") or os.path.join(DOSSIER, "journee")
        j = lambda nom: os.path.join(self.racine, nom)
        self.etat, self.reglages, self.journal = j("etat.json"), j("reglages.json"), j("journal.jsonl")
        self.stop, self.verrou = j("journee.STOP"), j("journee.verrou")
        self.env = os.environ.get("JOURNEE_ENV") or os.path.join(DOSSIER, ".env")

    def preparer(self):
        os.makedirs(self.racine, exist_ok=True)


def charger_reglages(ch):
    r = dict(REGLAGES_DEFAUT)
    for nom, v in (lire_json(ch.reglages, {}) or {}).items():
        if nom in BORNES:
            try:
                bas, haut = BORNES[nom]
                v = min(haut, max(bas, float(v)))
                r[nom] = int(v) if nom in ENTIERS else v
            except Exception:
                pass
    return r


def etat_vide(r, maintenant):
    return {"version": 1, "cree": int(maintenant), "liquidites": float(r["capital"]), "depart": float(r["capital"]),
            "positions": {}, "jour": int(maintenant) // JOUR, "capital_matin": float(r["capital"]), "realise_jour": 0.0,
            "trades_jour": 0, "fini": None, "scan_heure": 0, "file": [], "jours": [], "motifs": {}, "frais": 0.0,
            "passage": 0, "point_t": int(maintenant)}


# =====================================================================================================================
# La regle : fonctions pures, utilisees a l'identique en direct et dans le rejeu
# =====================================================================================================================
def bougies_heures(lignes, maintenant):
    """Bougies d'une heure terminees (t, o, h, l, c, v) a partir de la reponse OHLC de Kraken. La bougie en cours est
    ecartee ; une heure sans echange devient une bougie plate au dernier cours."""
    limite = int(maintenant) // HEURE * HEURE
    b = []
    for x in lignes:
        t = int(x[0])
        if t >= limite or (b and t <= b[-1][0]):
            continue
        while b and t - b[-1][0] > HEURE:
            p = b[-1]
            b.append((p[0] + HEURE, p[4], p[4], p[4], p[4], 0.0))
        b.append((t, float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[6])))
    while b and b[-1][0] < limite - HEURE:
        p = b[-1]
        b.append((p[0] + HEURE, p[4], p[4], p[4], p[4], 0.0))
    return b


def jours_complets(b, avant):
    """Amplitude (%) et volume en euros de chaque jour UTC complet (24 bougies) qui precede le jour « avant »."""
    par_jour = {}
    for x in b:
        par_jour.setdefault(x[0] // JOUR, []).append(x)
    out = []
    for j in sorted(par_jour):
        g = par_jour[j]
        if j >= avant or len(g) < 24 or g[0][1] <= 0:
            continue
        out.append(((max(x[2] for x in g) - min(x[3] for x in g)) / g[0][1] * 100.0, sum(x[5] * x[4] for x in g)))
    return out


def amplitude(b, avant):
    """Amplitude journaliere moyenne (%) des 14 derniers jours complets ; None s'il en manque."""
    j = jours_complets(b, avant)
    if len(j) < AMPLITUDE_JOURS:
        return None
    return sum(a for a, _ in j[-AMPLITUDE_JOURS:]) / AMPLITUDE_JOURS


def elan(b):
    """La derniere heure close au-dessus du plus haut des 24 heures precedentes, avec un volume au moins double."""
    if len(b) < CANAL_HEURES + 1:
        return False
    avant, x = b[-CANAL_HEURES - 1:-1], b[-1]
    moyenne = sum(y[5] for y in avant) / CANAL_HEURES
    return x[4] > max(y[2] for y in avant) and x[5] >= VOLUME_MULT * moyenne and x[5] > 0


def hausse(b):
    """Rendement (%) des 6 dernieres heures closes ; None s'il manque des bougies."""
    if len(b) < HAUSSE_HEURES + 1 or b[-HAUSSE_HEURES - 1][4] <= 0:
        return None
    return (b[-1][4] / b[-HAUSSE_HEURES - 1][4] - 1) * 100.0


def signal(b, non_stop):
    """("elan", None) si la crypto part. Sinon, selon le rythme : 1 -> ("hausse", rendement 6 h) si elle monte ;
    2 -> en plus ("ample", rendement 6 h) meme si elle ne monte pas (toujours quelque chose a acheter). Sinon None."""
    if elan(b):
        return ("elan", None)
    if non_stop:
        h = hausse(b)
        if h is not None and h > 0:
            return ("hausse", h)
        if h is not None and non_stop >= 2:
            return ("ample", h)
    return None


def juger(b, i, cible, stop, duree):
    """Rejeu : achat a l'ouverture de la bougie i+1. Renvoie (rendement brut en %, indice de sortie, motif).
    Stop et objectif dans la meme bougie = stop, comme dans le laboratoire du bot."""
    e = b[i + 1][1]
    haut, bas = e * (1 + cible / 100.0), e * (1 - stop / 100.0)
    j = i + 1
    for j in range(i + 1, min(len(b), i + 1 + duree)):
        if j > i + 1 and b[j][1] <= bas:
            return (b[j][1] / e - 1) * 100.0, j, "stop"
        if b[j][3] <= bas:
            return -stop, j, "stop"
        if b[j][2] >= haut:
            return cible, j, "objectif"
    return (b[j][4] / e - 1) * 100.0, j, "duree"


# =====================================================================================================================
# Le portefeuille fictif
# =====================================================================================================================
class Moteur:
    def __init__(self, ch, k, horloge=time.time, alerter=None, journal=print):
        self.ch, self.k, self.horloge, self.alerter, self.dire = ch, k, horloge, alerter, journal
        ch.preparer()
        self.r = charger_reglages(ch)
        self.e = lire_json(ch.etat, None) or etat_vide(self.r, horloge())
        self.e.setdefault("file", [])
        self.e.setdefault("point_t", int(horloge()))
        self.mouvements = []     # achats et ventes du passage, envoyes en un seul message Telegram

    # --- comptes ---
    def valeur(self, p, prix):
        """Ce que rapporterait la vente de la position a ce prix, frais de marche retires."""
        return p["qte"] * prix * (1 - FRAIS_MARCHE_PCT / 100.0)

    def capital(self, cours):
        return self.e["liquidites"] + sum(self.valeur(p, (cours.get(n) or {}).get("bid") or p["prix"])
                                          for n, p in self.e["positions"].items())

    def latent(self, cours):
        return sum(self.valeur(p, (cours.get(n) or {}).get("bid") or p["prix"]) - p["cout"]
                   for n, p in self.e["positions"].items())

    def noter(self, **ligne):
        ligne["t"] = int(self.horloge())
        with open(self.ch.journal, "a", encoding="utf-8") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")

    def prevenir(self, texte):
        self.dire(texte)
        if self.alerter:
            try:
                self.alerter("[Journée virtuelle] " + texte)
            except Exception:
                pass

    # --- ordres fictifs ---
    def acheter(self, info, prix, mise, ampl, raison="elan"):
        frais = mise * FRAIS_MARCHE_PCT / 100.0
        p = {"alt": info["alt"], "qte": (mise - frais) / prix, "prix": prix, "cout": mise, "t": int(self.horloge()),
             "stop": prix * (1 - self.r["stop"] / 100.0), "cible": prix * (1 + self.r["cible"] / 100.0),
             "vu": int(self.horloge()), "amplitude": round(ampl, 2)}
        self.e["positions"][info["paire"]] = p
        self.e["liquidites"] -= mise
        self.e["frais"] += frais
        self.e["trades_jour"] += 1
        self.noter(action="achat", paire=info["alt"], prix=prix, mise=round(mise, 2), amplitude=p["amplitude"],
                   raison=raison)
        self.mouvements.append(f"Achat {info['alt'][:-3]} à {prix:g} ({mise:.0f} EUR, {MOTS_RAISON.get(raison, raison)})")
        self.dire(f"  achat {info['alt']} à {prix:g} pour {mise:.2f} EUR ({MOTS_RAISON.get(raison, raison)}, "
                  f"amplitude {ampl:.1f} % par jour), "
                  f"stop {p['stop']:g}, objectif {p['cible']:g}")

    def vendre(self, paire, prix, motif):
        p = self.e["positions"].pop(paire)
        taux = FRAIS_LIMITE_PCT if motif == "objectif" else FRAIS_MARCHE_PCT
        brut = p["qte"] * prix
        frais = brut * taux / 100.0
        gain = brut - frais - p["cout"]
        self.e["liquidites"] += brut - frais
        self.e["frais"] += frais
        self.e["realise_jour"] += gain
        self.e["motifs"][motif] = int(self.e["motifs"].get(motif, 0)) + 1
        self.noter(action="vente", paire=p["alt"], prix=prix, motif=motif, gain=round(gain, 2))
        self.mouvements.append(f"Vente {p['alt'][:-3]} à {prix:g} ({MOTS_SORTIE.get(motif, motif)}) : {gain:+.2f} EUR")
        self.dire(f"  vente {p['alt']} à {prix:g} ({motif}) : {gain:+.2f} EUR")
        return gain

    # --- le passage ---
    def nouveau_jour(self, cours, maintenant):
        e = self.e
        jour = int(maintenant) // JOUR
        if jour == e["jour"]:
            return
        if e["trades_jour"] or e["realise_jour"]:
            e["jours"].append({"jour": e["jour"], "gain": round(e["realise_jour"], 2), "trades": e["trades_jour"],
                               "fini": e["fini"], "capital": round(self.capital(cours), 2)})
            e["jours"] = e["jours"][-400:]
            pct = 100.0 * e["realise_jour"] / max(1.0, e["capital_matin"])
            self.prevenir(f"Bilan d'hier : {e['realise_jour']:+.2f} EUR ({pct:+.2f} %), {e['trades_jour']} achat(s)"
                          + (", objectif atteint" if e["fini"] == "objectif" else "")
                          + f". Capital fictif : {self.capital(cours):.2f} EUR.")
        e.update(jour=jour, capital_matin=self.capital(cours), realise_jour=0.0, trades_jour=0, fini=None)

    def surveiller(self, cours, maintenant):
        e = self.e
        for paire in list(e["positions"]):
            p = e["positions"][paire]
            bid = (cours.get(paire) or {}).get("bid")
            bas, haut = bid, bid
            try:   # ce qui s'est passe entre deux passages : bougies de 5 minutes commencees apres le dernier regard
                r = self.k.public("OHLC", pair=paire, interval=5)
                for x in next((v for c, v in r.items() if c != "last"), []):
                    if int(x[0]) >= max(p["t"], p["vu"] - 300):
                        bas = min(float(x[3]), bas) if bas else float(x[3])
                        haut = max(float(x[2]), haut) if haut else float(x[2])
            except Exception as ex:
                self.dire(f"  bougies de {p['alt']} illisibles ({ex}) : prix du moment seulement")
            p["vu"] = int(maintenant)
            if bas is None:
                continue
            if bas <= p["stop"]:
                self.vendre(paire, p["stop"] * (1 - GLISSEMENT_STOP_PCT / 100.0), "stop")
            elif haut >= p["cible"]:
                self.vendre(paire, p["cible"], "objectif")
            elif maintenant - p["t"] >= self.r["duree"] * HEURE and bid:
                self.vendre(paire, bid, "duree")

    def objectif_du_jour(self, cours):
        e = self.e
        if e["fini"]:
            return
        gain = e["realise_jour"] + self.latent(cours)
        if gain >= e["capital_matin"] * self.r["objectif_jour"] / 100.0:
            for paire in list(e["positions"]):
                bid = (cours.get(paire) or {}).get("bid")
                if bid:
                    self.vendre(paire, bid, "objectif_jour")
            e["fini"] = "objectif"
            self.prevenir(f"Objectif du jour atteint : {e['realise_jour']:+.2f} EUR "
                          f"({100.0 * e['realise_jour'] / max(1.0, e['capital_matin']):+.2f} %). Plus aucun trade "
                          "jusqu'à demain (00:00 UTC).")
        elif e["realise_jour"] <= -e["capital_matin"] * self.r["perte_jour"] / 100.0:
            e["fini"] = "perte"
            self.prevenir(f"Limite de perte du jour atteinte : {e['realise_jour']:+.2f} EUR. Plus aucune ouverture "
                          "jusqu'à demain (00:00 UTC) ; les positions ouvertes gardent leur stop.")

    def candidats(self, cours, maintenant, infos=None, journal=None):
        """Le scan : [(amplitude, info, cours, raison, repere)] de toutes les cryptos capables de faire l'objectif
        (amplitude journaliere suffisante). D'abord celles qui partent, les plus amples en tete ; en non stop, ensuite
        les autres, de la plus forte hausse sur 6 heures a la plus faible. Le repere est le cours d'il y a 6 heures."""
        debut = time.monotonic()
        infos = infos or paires_eur(self.k)
        liste = []
        for paire, c in cours.items():
            info = infos.get(paire)
            if not info or info.get("statut") != "online" or c["ask"] <= 0 or c["bid"] <= 0:
                continue
            if c["vol24"] < self.r["volume"] or (c["ask"] - c["bid"]) / c["ask"] * 100.0 > ECART_MAX_PCT:
                continue
            liste.append((c["vol24"], paire))
        out = []
        for _, paire in sorted(liste, reverse=True)[:PRESELECTION]:
            if time.monotonic() - debut > SCAN_BUDGET:
                self.dire("  scan arrêté au bout de 100 secondes : les cryptos les moins échangées attendront l'heure suivante")
                break
            try:
                r = self.k.public("OHLC", pair=paire, interval=60)
            except Exception:
                continue
            b = bougies_heures(next((v for c, v in r.items() if c != "last"), []), maintenant)
            a = amplitude(b, int(maintenant) // JOUR)
            sg = signal(b, self.r["non_stop"])
            if journal is not None and a is not None:
                journal.append((a, infos[paire]["alt"], sg[0] if sg else None))
            if a is not None and a >= self.r["amplitude"] and sg:
                rang = (0, -a) if sg[0] == "elan" else (1, -sg[1])
                out.append((rang, a, infos[paire], cours[paire], sg[0], b[-HAUSSE_HEURES - 1][4]))
        out.sort(key=lambda x: x[0])
        return [x[1:] for x in out]

    def ouvrir(self, cours, maintenant):
        """En non stop : des qu'une place est libre, a chaque passage et sans attendre, on prend la suivante de la
        liste de l'heure (liste refaite une fois par heure, une crypto n'est achetee qu'une fois par liste).
        Rythme 0 : seulement les departs, au scan de l'heure (vers xx:06)."""
        e, r = self.e, self.r
        heure = int(maintenant) // HEURE
        if e["fini"] or os.path.exists(self.ch.stop) or len(e["positions"]) >= r["positions"]:
            return
        retard = maintenant - heure * HEURE
        if e["scan_heure"] != heure:
            if not r["non_stop"] and (retard < SCAN_ATTENTE or retard > SCAN_RETARD_MAX):
                return
            e["scan_heure"] = heure
            e["file"] = [{"paire": info["paire"], "alt": info["alt"], "amplitude": round(a, 2), "raison": raison,
                          "repere": repere} for a, info, _, raison, repere in self.candidats(cours, maintenant)]
        elif not r["non_stop"]:
            return
        file = list(e.get("file") or [])
        base = (self.capital(cours) - r["reserve"]) / r["positions"]   # une meme mise pour tous les achats du passage
        while file and len(e["positions"]) < r["positions"]:
            c = file.pop(0)
            px = cours.get(c["paire"])
            if c["paire"] in e["positions"] or not px or px["ask"] <= 0:
                continue
            if c["raison"] == "hausse" and r["non_stop"] == 1 and px["ask"] <= c["repere"]:
                continue                                               # rythme 1 : elle ne monte plus, a la suivante
            mise = min(base, e["liquidites"] - r["reserve"])
            if mise < 10.0:
                self.dire("  plus assez de liquidités au-dessus de la réserve : aucune ouverture")
                break
            self.acheter(c, px["ask"], mise, c["amplitude"], c["raison"])
        e["file"] = file if r["non_stop"] else []

    def passage(self):
        maintenant = self.horloge()
        cours = cours_kraken(self.k)
        self.nouveau_jour(cours, maintenant)
        self.surveiller(cours, maintenant)
        self.objectif_du_jour(cours)
        self.ouvrir(cours, maintenant)
        self.objectif_du_jour(cours)
        self.e["passage"] = int(maintenant)
        self.e["capital"] = round(self.capital(cours), 2)
        self.e["latent"] = round(self.latent(cours), 2)
        point = bool(self.r["point"] and maintenant - self.e["point_t"] >= self.r["point"] * 60
                     and (self.e["positions"] or self.e["trades_jour"]))
        if point:
            self.e["point_t"] = int(maintenant)
        ecrire_json(self.ch.etat, self.e)
        if point and self.alerter:
            try:
                self.alerter(ecran_direct(self.ch, cours, maintenant))
            except Exception:
                pass
        if self.mouvements and self.r["messages"] and self.alerter:
            e = self.e
            texte = "\n".join(self.mouvements) + (f"\nJour : {e['realise_jour'] + e['latent']:+.2f} EUR sur un objectif de "
                                                  f"{e['capital_matin'] * self.r['objectif_jour'] / 100.0:+.2f} EUR, "
                                                  f"{len(e['positions'])} position(s) ouverte(s).")
            try:
                self.alerter("[Journée virtuelle] " + texte)
            except Exception:
                pass
        self.mouvements = []


# =====================================================================================================================
# Commandes
# =====================================================================================================================
def _alerter(ch):
    return alerter_telegram(ch)


def construire(ch, transport=transport_http, dormir=time.sleep, horloge=time.time, alerter=None):
    k = Kraken(transport=transport, dormir=dormir)
    return Moteur(ch, k, horloge=horloge, alerter=alerter if alerter is not None else _alerter(ch))


def cmd_passage(ch, **kw):
    ch.preparer()
    v = verrou(ch)
    if v is None:
        print("Un autre passage est en cours : celui-ci s'arrête.")
        return 0
    try:
        m = construire(ch, **kw)
        m.passage()
        e = m.e
        print(f"{time.strftime('%Y-%m-%d %H:%M', time.gmtime(e['passage']))} UTC  virtuel  capital {e['capital']:.2f} EUR  "
              f"jour {e['realise_jour'] + e['latent']:+.2f} EUR  positions {len(e['positions'])}"
              + (f"  arrêté pour aujourd'hui ({e['fini']})" if e["fini"] else ""))
        return 0
    finally:
        v.close()


def cmd_etat(ch, horloge=time.time):
    r = charger_reglages(ch)
    e = lire_json(ch.etat, None)
    print("MODE JOURNÉE — VIRTUEL : capital fictif, vrais prix Kraken, aucun ordre, aucune clé.")
    if not e:
        print("Aucun passage pour l'instant. Installer : bash installer_journee.sh")
        return 0
    capital = e.get("capital", e["liquidites"])
    print(f"Capital fictif : {capital:.2f} EUR (départ {e['depart']:.2f}, soit {capital - e['depart']:+.2f} EUR), "
          f"dont {e['liquidites']:.2f} EUR libres. Frais payés : {e['frais']:.2f} EUR.")
    cible = e["capital_matin"] * r["objectif_jour"] / 100.0
    gain = e["realise_jour"] + e.get("latent", 0.0)
    print(f"Aujourd'hui : {gain:+.2f} EUR sur un objectif de {cible:.2f} EUR ({r['objectif_jour']:g} %), "
          f"{e['trades_jour']} achat(s)" + {"objectif": " — objectif atteint, arrêté jusqu'à demain",
                                             "perte": " — limite de perte atteinte, arrêté jusqu'à demain"}.get(e["fini"], ""))
    for p in e["positions"].values():
        print(f"  {p['alt']:10s} achetée {p['prix']:g}  stop {p['stop']:g}  objectif {p['cible']:g}  mise {p['cout']:.2f} EUR")
    if not e["positions"]:
        print("  aucune position ouverte")
    jours = e["jours"]
    if jours:
        atteints = sum(1 for j in jours if j["fini"] == "objectif")
        perdants = sum(1 for j in jours if j["gain"] < 0)
        print(f"Jours avec trades : {len(jours)} — objectif atteint {atteints} fois, {perdants} jour(s) en perte, "
              f"total {sum(j['gain'] for j in jours):+.2f} EUR.")
        for j in jours[-7:]:
            print(f"  {time.strftime('%d/%m', time.gmtime(j['jour'] * JOUR))} : {j['gain']:+8.2f} EUR, {j['trades']} achat(s)"
                  + (", objectif atteint" if j["fini"] == "objectif" else ""))
    m = e["motifs"]
    if m:
        print("Sorties : " + ", ".join(f"{k} {v}" for k, v in sorted(m.items())))
    print("Rythme : " + RYTHMES[r["non_stop"]])
    if os.path.exists(ch.stop):
        print("ARRÊTÉ à la main (python3 journee.py reprendre pour relancer les ouvertures).")
    age = horloge() - e.get("passage", 0)
    if age > 1800:
        print(f"Attention : dernier passage il y a {age / 3600:.1f} h.")
    print("Réglages : " + ", ".join(f"{n} {r[n]:g}" for n in REGLAGES_DEFAUT))
    return 0


def cours_positions(k, e):
    """Prix du moment des positions ouvertes : un seul appel public."""
    cours = {}
    if e and e.get("positions"):
        for paire, t in k.public("Ticker", pair=",".join(sorted(e["positions"]))).items():
            cours[paire] = {"ask": float(t["a"][0]), "bid": float(t["b"][0])}
    return cours


def vue_direct(ch, cours, maintenant):
    """Les nombres de l'ecran « direct » aux prix du moment (lecture seule) : pour le terminal, Telegram et la page web."""
    r, e = charger_reglages(ch), lire_json(ch.etat, None)
    v = {"heure": heure_paris(maintenant), "installe": bool(e), "positions": [], "mouvements": []}
    if not e:
        return v
    fm = FRAIS_MARCHE_PCT / 100.0
    latent = 0.0
    for paire, p in e["positions"].items():
        bid = (cours.get(paire) or {}).get("bid")
        x = {"nom": p["alt"][:-3] if p["alt"].endswith("EUR") else p["alt"], "achat": p["prix"], "mise": p["cout"],
             "prix": bid, "depuis": heure_paris(p["t"], False)}
        if bid:
            x["gain"] = p["qte"] * bid * (1 - fm) - p["cout"]
            x["variation"] = (bid / p["prix"] - 1) * 100.0
            x["vers_stop"] = (p["stop"] / bid - 1) * 100.0
            x["vers_objectif"] = (p["cible"] / bid - 1) * 100.0
            x["place"] = max(0.0, min(1.0, (bid - p["stop"]) / (p["cible"] - p["stop"])))
            latent += x["gain"]
        v["positions"].append(x)
    try:
        with open(ch.journal, encoding="utf-8") as f:
            derniers = [json.loads(x) for x in f.readlines()[-8:]]
    except Exception:
        derniers = []
    for x in derniers:
        nom = str(x.get("paire", ""))
        nom = nom[:-3] if nom.endswith("EUR") else nom
        if x.get("action") == "achat":
            v["mouvements"].append({"heure": heure_paris(x["t"], False), "texte": f"achat {nom} à {x['prix']:g}"})
        elif x.get("action") == "vente":
            v["mouvements"].append({"heure": heure_paris(x["t"], False), "gain": x.get("gain", 0),
                                    "texte": f"vente {nom} ({MOTS_SORTIE.get(x.get('motif'), x.get('motif'))}) {x.get('gain', 0):+.2f}"})
    objectif = e["capital_matin"] * r["objectif_jour"] / 100.0
    jour = e["realise_jour"] + latent
    v.update(jour=jour, objectif=objectif, limite=-e["capital_matin"] * r["perte_jour"] / 100.0, realise=e["realise_jour"],
             latent=latent, capital=e["liquidites"] + sum(p["cout"] for p in e["positions"].values()) + latent,
             depart=e["depart"], achats=e["trades_jour"], fini=e["fini"], arrete=os.path.exists(ch.stop),
             avancement=max(0.0, min(1.0, jour / objectif)) if objectif > 0 else 0.0,
             age=maintenant - e.get("passage", 0), rythme=RYTHMES[r["non_stop"]], frais=e["frais"],
             jours=[{"jour": time.strftime("%d/%m", time.gmtime(j["jour"] * JOUR)), "gain": j["gain"], "achats": j["trades"],
                     "objectif": j["fini"] == "objectif"} for j in e["jours"][-7:]])
    return v


FINS = {"objectif": "OBJECTIF DU JOUR ATTEINT : arrêté jusqu'à demain", "perte": "LIMITE DE PERTE ATTEINTE : arrêté jusqu'à demain"}


def ecran_direct(ch, cours, maintenant):
    """Le texte de l'ecran « direct » : positions aux prix du moment. Lecture seule, 46 colonnes au plus (iPhone)."""
    v = vue_direct(ch, cours, maintenant)
    lignes = [f"JOURNÉE VIRTUELLE   {v['heure']} Paris"]
    if not v["installe"]:
        return "\n".join(lignes + ["Aucun passage pour l'instant.", "Installer : bash installer_journee.sh"])
    lignes.append(f"Jour : {v['jour']:+.2f} EUR  (objectif {v['objectif']:+.0f}, limite {v['limite']:+.0f})")
    plein = int(round(20 * v["avancement"]))
    lignes.append("[" + "#" * plein + "." * (20 - plein) + f"] {100.0 * v['avancement']:.0f} % de l'objectif")
    lignes.append(f"Fermés : {v['realise']:+.2f}   En cours : {v['latent']:+.2f}")
    lignes.append(f"Capital : {v['capital']:.2f} EUR   Achats : {v['achats']}")
    if v["fini"]:
        lignes.append(FINS[v["fini"]])
    if v["arrete"]:
        lignes.append("ARRÊTÉ à la main (journee.py reprendre)")
    lignes.append("")
    for x in v["positions"]:
        if x["prix"]:
            lignes.append(f"{x['nom']:9s} {x['variation']:+6.2f} %   {x['gain']:+7.2f} EUR")
            lignes.append(f"  stop à {x['vers_stop']:+.1f} %   objectif à {x['vers_objectif']:+.1f} %")
        else:
            lignes.append(f"{x['nom']:9s} prix illisible")
    if not v["positions"]:
        lignes.append("aucune position ouverte")
    lignes.append("")
    lignes += [f"{m['heure']} {m['texte']}" for m in v["mouvements"][-6:]]
    lignes.append(f"Dernier passage du bot : il y a {int(v['age'] // 60)} min" if v["age"] < 7200
                  else "Le bot ne passe plus : relancer l'installation")
    return "\n".join(lignes)


def cmd_lien(ch, transport=transport_http, alerter=None, ecrire=print, adresse=None, dormir=time.sleep):
    """Envoie sur Telegram l'adresse de la page /journee du tableau de bord (elle contient le jeton du tableau de bord :
    elle n'est jamais affichee dans le terminal)."""
    env = lire_env(ch)
    port = env.get("DASHBOARD_PORT", "8765")
    jeton = env.get("DASHBOARD_TOKEN", "changeme")
    ex = None
    for essai in range(5):                    # le tableau de bord met quelques secondes a repondre apres un redemarrage
        try:
            transport(f"http://127.0.0.1:{port}/api/journee?token={urllib.parse.quote(jeton)}", delai=8)
            ex = None
            break
        except Exception as erreur:
            ex = erreur
            dormir(2)
    if ex is not None:
        ecrire(f"Le tableau de bord ne répond pas sur le port {port} ({ex}).")
        ecrire("Le relancer : sudo systemctl restart dashboard.service   puis refaire : python3 journee.py lien")
        return 1
    if not adresse:
        adresse = env.get("DASHBOARD_HOTE")
    if not adresse:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
                so.connect(("1.1.1.1", 80))          # aucun paquet envoye : sert a lire l'adresse publique de la machine
                adresse = so.getsockname()[0]
        except Exception:
            adresse = "ADRESSE-DU-VPS"
    lien = f"http://{adresse}:{port}/journee?token={urllib.parse.quote(jeton)}"
    envoye = False
    try:
        envoye = bool((alerter or alerter_telegram(ch))("Suivre le mode journée en direct (à ouvrir dans Safari, puis "
                                                       "« Sur l'écran d'accueil » pour le garder) :\n" + lien))
    except Exception as ex:
        ecrire(f"Telegram n'a pas pris le message ({ex}).")
    if envoye:
        ecrire("Lien envoyé sur Telegram : ouvre-le depuis ton téléphone. Il contient le jeton du tableau de bord : ne le partage pas.")
        return 0
    ecrire(f"Telegram n'est pas réglé. L'adresse est http://{adresse}:{port}/journee?token=JETON, où JETON est la valeur de "
           "DASHBOARD_TOKEN dans le fichier .env.")
    return 1


def cmd_direct(ch, transport=transport_http, dormir=time.sleep, horloge=time.time, intervalle=10, tours=None,
               ecrire=print):
    """L'ecran en direct : les positions aux prix du moment, toutes les 10 secondes. Lecture seule : ne change rien
    au portefeuille (achats et ventes restent faits par le passage, toutes les 5 minutes). S'arrete seul au bout
    d'une heure."""
    k = Kraken(transport=transport, dormir=dormir, pause=0.0)
    n = 0
    try:
        while tours is None or n < tours:
            e = lire_json(ch.etat, None) or {}
            cours = {}
            try:
                cours = cours_positions(k, e)
            except Exception as ex:
                ecrire(f"Prix illisibles pour l'instant ({ex}).")
            ecrire("\033[2J\033[H" + ecran_direct(ch, cours, horloge()) + "\nCtrl+C pour quitter")
            n += 1
            if tours is None and n * intervalle >= 3600:
                ecrire("Arrêt automatique au bout d'une heure. Relancer : python3 journee.py direct")
                break
            if tours is None or n < tours:
                dormir(intervalle)
    except KeyboardInterrupt:
        ecrire("")
    return 0


def cmd_scan(ch, **kw):
    m = construire(ch, alerter=lambda t: None, **kw)
    maintenant = m.horloge()
    vus = []
    retenus = m.candidats(cours_kraken(m.k), maintenant, journal=vus)
    print(f"Scan de {len(vus)} cryptos : toutes celles de Kraken en euros assez échangées, sans regarder le bitcoin.")
    print(f"Amplitude journalière moyenne sur 14 jours (il faut {m.r['amplitude']:g} % pour viser {m.r['cible']:g} %) :")
    mots = {"elan": "   part maintenant", "hausse": "   monte depuis 6 h", "ample": ""}
    for a, alt, sg in sorted(vus, key=lambda x: -x[0])[:20]:
        print(f"  {alt:10s} {a:5.1f} %" + mots.get(sg, ""))
    print("Rythme : " + RYTHMES[m.r["non_stop"]])
    print(f"Capables de faire l'objectif : {len(retenus)}. Dans l'ordre d'achat : "
          + (", ".join(f"{i['alt']} ({MOTS_RAISON[rs]})" for _, i, _, rs, _ in retenus[:12]) or "aucune")
          + (" ..." if len(retenus) > 12 else ""))
    return 0


def cmd_regler(ch, nom, valeur):
    if nom not in BORNES:
        print("Réglages possibles : " + ", ".join(f"{n} ({LIBELLES[n]})" for n in BORNES))
        return 1
    try:
        v = float(str(valeur).replace(",", "."))
    except ValueError:
        print("Valeur illisible.")
        return 1
    bas, haut = BORNES[nom]
    if not bas <= v <= haut:
        print(f"{LIBELLES[nom]} : entre {bas:g} et {haut:g}.")
        return 1
    ch.preparer()
    r = lire_json(ch.reglages, {}) or {}
    r[nom] = int(v) if nom in ENTIERS else v
    ecrire_json(ch.reglages, r)
    print(f"{LIBELLES[nom]} : {r[nom]:g}. Le capital de départ ne s'applique qu'à un portefeuille neuf "
          "(effacer journee/etat.json pour repartir)." if nom == "capital" else f"{LIBELLES[nom]} : {r[nom]:g}.")
    return 0


def charger_archive(dossier):
    """nom -> (bougies d'une heure, amplitude par jour, volume median par jour) pour chaque fichier *EUR_60.csv."""
    series = {}
    for f in sorted(glob.glob(os.path.join(dossier, "*EUR_60.csv"))):
        brut = []
        with open(f) as fh:
            for ligne in fh:
                x = ligne.split(",")
                if len(x) >= 6 and int(x[0]) >= 1514764800:
                    brut.append((int(x[0]), x[1], x[2], x[3], x[4], 0, x[5]))
        if len(brut) < 24 * 200:
            continue
        b = bougies_heures(brut, brut[-1][0] + HEURE)
        ampl, vol = {}, {}
        j = jours_complets(b, b[-1][0] // JOUR + 1)
        premier = next(x[0] // JOUR for x in b if x[0] % JOUR == 0)
        for k in range(30, len(j)):
            ampl[premier + k] = sum(a for a, _ in j[k - AMPLITUDE_JOURS:k]) / AMPLITUDE_JOURS
            vol[premier + k] = statistics.median(v for _, v in j[k - 30:k])
        series[os.path.basename(f)[:-len("EUR_60.csv")]] = (b, ampl, vol)
    return series


def simuler(series, r, non_stop):
    """Le portefeuille heure par heure, comme en direct : mise fixe, places limitees, stop avec glissement, objectif du
    jour sur trades fermes + positions ouvertes (tout est alors vendu), limite de perte du jour. Achat a l'ouverture de
    l'heure qui suit le signal ; une place liberee est reprise a l'heure suivante. Capital non reinvesti."""
    mise = (r["capital"] - r["reserve"]) / r["positions"]
    objectif, limite = r["capital"] * r["objectif_jour"] / 100.0, r["capital"] * r["perte_jour"] / 100.0
    fm, fl, gl = FRAIS_MARCHE_PCT / 100.0, FRAIS_LIMITE_PCT / 100.0, GLISSEMENT_STOP_PCT / 100.0
    depart = 31 * 24
    debut = min(b[depart][0] for b, _, _ in series.values() if len(b) > depart)
    fin = max(b[-1][0] for b, _, _ in series.values())
    pos, jours, motifs = {}, {}, {}
    etat = {"realise": 0.0, "gagnants": 0, "trades": 0}

    def vendre(nom, prix, motif, taux):
        g = pos.pop(nom)["qte"] * prix * (1 - taux) - mise
        etat["realise"] += g
        etat["gagnants"] += g > 0
        motifs[motif] = motifs.get(motif, 0) + 1

    jour, fini, achats = None, None, 0
    for t in range(debut, fin + HEURE, HEURE):
        if t // JOUR != jour:
            if jour is not None and (achats or etat["realise"]):
                jours[jour] = (etat["realise"], fini)
            jour, fini, achats = t // JOUR, None, 0
            etat["realise"] = 0.0
        if not fini and len(pos) < r["positions"]:                 # ouvertures : signaux de l'heure qui vient de finir
            cands = []
            for nom, (b, ampl, vol) in series.items():
                i = (t - b[0][0]) // HEURE
                if nom in pos or i < depart or i >= len(b) or b[i][1] <= 0:
                    continue
                a = ampl.get(jour, 0)
                if a < r["amplitude"] or vol.get(jour, 0) < r["volume"]:
                    continue
                sg = signal(b[i - CANAL_HEURES - 1:i], non_stop)
                if sg:
                    cands.append(((0, -a) if sg[0] == "elan" else (1, -sg[1]), nom, b[i][1]))
            cands.sort()
            for _, nom, e in cands[:r["positions"] - len(pos)]:
                pos[nom] = {"qte": mise * (1 - fm) / e, "t": t, "stop": e * (1 - r["stop"] / 100.0),
                            "cible": e * (1 + r["cible"] / 100.0)}
                achats += 1
                etat["trades"] += 1
        cloture = {}
        for nom in list(pos):                                      # l'heure qui commence a t
            b, p = series[nom][0], pos[nom]
            i = (t - b[0][0]) // HEURE
            if i >= len(b):
                vendre(nom, b[-1][4], "duree", fm)
                continue
            x = b[i]
            if x[1] <= p["stop"] and t > p["t"]:
                vendre(nom, x[1] * (1 - gl), "stop", fm)
            elif x[3] <= p["stop"]:
                vendre(nom, p["stop"] * (1 - gl), "stop", fm)
            elif x[2] >= p["cible"]:
                vendre(nom, p["cible"], "objectif", fl)
            elif t + HEURE - p["t"] >= r["duree"] * HEURE:
                vendre(nom, x[4], "duree", fm)
            else:
                cloture[nom] = x[4]
        if not fini:                                               # fin de l'heure : objectif et limite du jour
            latent = sum(pos[n]["qte"] * c * (1 - fm) - mise for n, c in cloture.items())
            if etat["realise"] + latent >= objectif:
                for nom, c in cloture.items():
                    vendre(nom, c, "objectif_jour", fm)
                fini = "objectif"
            elif etat["realise"] <= -limite:
                fini = "perte"
    if jour is not None and (achats or etat["realise"]):
        jours[jour] = (etat["realise"], fini)
    duree = (fin - debut) // JOUR + 1
    return {"jours": duree, "trades": etat["trades"], "gagnants": etat["gagnants"], "motifs": motifs, "mise": mise,
            "total": sum(g for g, _ in jours.values()),
            "atteints": sum(1 for _, f in jours.values() if f == "objectif"),
            "limites": sum(1 for _, f in jours.values() if f == "perte"),
            "perdants": sum(1 for g, _ in jours.values() if g < 0),
            "gagnes": sum(1 for g, _ in jours.values() if g > 0)}


def cmd_rejeu(dossier=None, journal=print, reglages=None):
    """Rejoue la regle sur les bougies horaires de l'archive Kraken (rejeu_data/brut/*EUR_60.csv, celles que
    l'outil de rejeu du depot telecharge). Memes fonctions qu'en direct, reglages par defaut."""
    dossier = dossier or os.path.join(DOSSIER, "rejeu_data", "brut")
    series = charger_archive(dossier)
    if not series:
        journal(f"Aucune bougie horaire dans {dossier}. Les télécharger : python3 rejeu_" + "historique.py tout")
        return 1
    r = dict(REGLAGES_DEFAUT)
    r.update(reglages or {})
    trades = []
    for nom, (b, ampl, vol) in series.items():                     # chaque depart, sans limite de places
        libre = 0
        for i in range(31 * 24, len(b) - r["duree"] - 2):
            jour = b[i + 1][0] // JOUR
            if i < libre or ampl.get(jour, 0) < r["amplitude"] or vol.get(jour, 0) < r["volume"]:
                continue
            if elan(b[i - CANAL_HEURES:i + 1]):
                rendement, s, motif = juger(b, i, r["cible"], r["stop"], r["duree"])
                libre = s + 1
                trades.append((b[i + 1][0], nom, rendement, motif, b[s][0]))
    trades.sort()
    n = len(trades)
    if not n:
        journal("Aucun trade dans le rejeu.")
        return 1
    part = lambda m: 100.0 * sum(1 for t in trades if t[3] == m) / n
    brut = sum(t[2] for t in trades) / n
    net = sum(t[2] - (FRAIS_MARCHE_PCT + (FRAIS_LIMITE_PCT if t[3] == "objectif" else FRAIS_MARCHE_PCT)) for t in trades) / n
    journal(f"Rejeu du mode journée : {len(series)} cryptos, {time.strftime('%Y-%m', time.gmtime(trades[0][0]))} à "
            f"{time.strftime('%Y-%m', time.gmtime(trades[-1][0]))}, objectif +{r['cible']:g} %, stop -{r['stop']:g} %.")
    journal(f"Chaque départ pris à part : {n} trades — objectif touché {part('objectif'):.1f} %, stop {part('stop'):.1f} %, "
            f"fin de durée {part('duree'):.1f} %.")
    journal(f"Résultat moyen par trade : {brut:+.3f} % avant frais, {net:+.3f} % après les frais de Kraken.")
    for titre, ns in (("Rythme 0, seulement les départs", 0), ("Rythme 1, départs et hausses", 1),
                      ("Rythme 2, toujours en position", 2)):
        x = simuler(series, r, ns)
        m = x["motifs"]
        journal(f"{titre} — portefeuille de {r['capital']:g} EUR, {r['positions']} positions de {x['mise']:g} EUR, "
                f"{x['jours']} jours : {x['trades']} trades ({x['trades'] / x['jours']:.1f} par jour), "
                f"{100.0 * x['gagnants'] / max(1, x['trades']):.1f} % gagnants.")
        journal(f"  objectif du jour atteint {x['atteints']} fois ({100.0 * x['atteints'] / x['jours']:.1f} % des jours), "
                f"limite de perte atteinte {x['limites']} fois ({100.0 * x['limites'] / x['jours']:.1f} %), "
                f"{x['perdants']} jours en perte ({100.0 * x['perdants'] / x['jours']:.1f} %), {x['gagnes']} en gain.")
        journal("  sorties : " + ", ".join(f"{k} {v}" for k, v in sorted(m.items()))
                + f". Résultat total après frais : {x['total']:+.0f} EUR, soit {x['total'] / x['jours']:+.2f} EUR par jour.")
    journal("Limites : bougies d'une heure sans carnet d'ordres ; une place libérée n'est reprise qu'à l'heure suivante "
            "(en direct : dans les 5 minutes) ; gains non réinvestis.")
    return 0


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    ch = Chemins()
    commande = a[0] if a else "etat"
    if commande == "passage":
        return cmd_passage(ch)
    if commande == "etat":
        return cmd_etat(ch)
    if commande == "direct":
        return cmd_direct(ch)
    if commande == "lien":
        return cmd_lien(ch)
    if commande == "scan":
        return cmd_scan(ch)
    if commande == "regler" and len(a) == 3:
        return cmd_regler(ch, a[1], a[2])
    if commande == "arreter":
        ch.preparer()
        open(ch.stop, "w").close()
        print("Ouvertures arrêtées. Les positions ouvertes gardent leur stop et leur objectif. Relancer : python3 journee.py reprendre")
        return 0
    if commande == "reprendre":
        if os.path.exists(ch.stop):
            os.remove(ch.stop)
        print("Ouvertures relancées.")
        return 0
    if commande == "rejeu":
        return cmd_rejeu(a[1] if len(a) > 1 else None)
    print(__doc__.strip().splitlines()[-1])
    return 1


if __name__ == "__main__":
    sys.exit(main())
