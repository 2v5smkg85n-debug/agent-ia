#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
univers_kraken.py — les autres cryptos de Kraken, pour la strategie hausse_hebdo du bot a blanc (11/12/2026).

Pourquoi : la liste du bot est fixe (43 cryptos). Le 11/12/2026, 42 d'entre elles baissaient sur 28 jours : la
strategie hausse_hebdo n'avait donc qu'une seule candidate. Demande de l'utilisateur : « Il faut trouver d'autre
crypto sur kraken et autoriser l'ouverture ».

Ce que fait ce fichier, une fois par jour (les criteres ne bougent qu'a la cloture journaliere, 00:00 UTC) :
  1. lit les paires en euros de Kraken (API publique, sans cle) ;
  2. garde celles qui sont en ligne, qui ont aussi une paire en dollars (les bougies du bot sont lues en dollars),
     qui ne sont ni une monnaie a cours fixe, ni une copie d'une autre monnaie, ni de l'or, ni deja dans le bot ;
  3. garde celles dont le volume sur 24 h depasse UNIVERS_KRAKEN_VOL_MIN euros (100 000 par defaut) ;
  4. garde celles qui montent sur 28 jours (bougie journaliere terminee), avec du volume 6 jours sur 7.
Seules ces dernieres entrent dans la liste du bot, avec la marque "univers": "kraken". Elles en sortent des qu'elles
ne montent plus, sauf si une position est ouverte dessus (elle reste suivie jusqu'a sa fermeture).

Ce que ce fichier ne fait pas : il n'ouvre rien. C'est hausse_hebdo qui decide, puis toutes les portes du bot
(ecart achat/vente, profondeur du carnet, nombre de positions, liquidites, un essai par crypto par 7 jours).

Homonymes : un meme sigle peut designer une autre monnaie chez KuCoin, CoinGecko ou Revolut X. Pour ces cryptos, le
prix et les bougies viennent donc de Kraken seulement (voir est_univers, prix_eur, ecart_pct).

Coupure : UNIVERS_KRAKEN=0 dans .env -> plus aucune nouvelle crypto ; les positions ouvertes restent suivies.
Bibliotheque standard seule. Ne passe aucun ordre, ne lit aucune cle.
"""
import json
import os
import sys
import time

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(DOSSIER, "univers_kraken.json")
PORTEFEUILLE = os.path.join(DOSSIER, "paper_trading.json")


def _env(nom, defaut):
    try:
        from config_env import lire
        v = lire(nom, None)
        if v is not None and str(v) != "":
            return v
    except Exception:
        pass
    return os.getenv(nom, defaut)


JOURS = 28                    # meme fenetre que hausse_hebdo
AMPLITUDE_MIN_PCT = 3.0       # sous 3 % d'ecart haut/bas en 28 jours : monnaie collee a un cours fixe, ecartee
MAX_CANDIDATES = 40           # bougies lues au plus par passage (le passage tient dans un cycle du bot)
REESSAI_S = 600.0             # apres une panne de Kraken, nouvel essai dix minutes plus tard
TTL_PRIX_S = 10.0
MARQUE = "kraken"

# Monnaies a cours fixe, copies d'une autre monnaie, or. Tout sigle contenant USD ou EUR est ecarte aussi.
EXCLUES = frozenset("""
DAI TUSD GUSD BUSD UST USTC LUSD FRAX USDD USDE USDS USDP USDQ USDR USDG USD1 PYUSD RLUSD FDUSD AUSD USDT USDC
EURT EURC EURQ EURR EUROP EURCV GBP CAD AUD CHF JPY ZGBP ZCAD ZAUD ZJPY TGBP
WBTC TBTC CBBTC KBTC LBTC SOLVBTC WETH STETH WSTETH CBETH RETH METH LSETH WEETH MSOL JITOSOL BNSOL LSSOL WAXL
PAXG XAUT
""".split())

_memo = {"mtime": None, "etat": {}}
_dernier = {"t": 0.0}
_cache_prix = {}
_horloge = time.time


def actif():
    return str(_env("UNIVERS_KRAKEN", "1")).strip() != "0"


def volume_min():
    try:
        return max(0.0, float(_env("UNIVERS_KRAKEN_VOL_MIN", "100000")))
    except Exception:
        return 100000.0


def _kraken():
    import source_kraken
    return source_kraken


# ------------------------------------------------------------------ etat garde sur disque
def etat():
    """Dernier passage enregistre (dict vide si aucun). Relu seulement quand le fichier change."""
    try:
        m = os.path.getmtime(FICHIER)
    except OSError:
        _memo.update({"mtime": None, "etat": {}})
        return {}
    if _memo["mtime"] != m:
        try:
            with open(FICHIER, encoding="utf-8") as f:
                e = json.load(f)
            _memo.update({"mtime": m, "etat": e if isinstance(e, dict) else {}})
        except Exception:
            return _memo["etat"] or {}
    return _memo["etat"] or {}


def _sauver(e):
    tmp = FICHIER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(e, f, indent=1, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, FICHIER)
    _memo["mtime"] = None


def est_univers(symbole):
    """True si cette crypto est entree un jour dans le bot par ce fichier : son prix ne se lit que chez Kraken."""
    return str(symbole or "").upper() in (etat().get("connues") or {})


def _positions_ouvertes():
    try:
        with open(PORTEFEUILLE, encoding="utf-8") as f:
            return [str(p.get("symbole") or "").upper() for p in (json.load(f).get("positions") or [])]
    except Exception:
        return []


# ------------------------------------------------------------------ prix (Kraken seulement)
def _tickers_eur(symboles):
    """{symbole: ticker Kraken de sa paire en euros}. Un appel par lot de 30."""
    sk = _kraken()
    connues = etat().get("connues") or {}
    par, alts = {}, []
    for s in symboles:
        f = connues.get(s) or {}
        if f.get("paire_eur"):
            alts.append(f["paire_eur"])
            par[f["paire_eur"]] = s
            par[f.get("nom_paire") or f["paire_eur"]] = s     # Kraken repond sous le nom long de la paire
    out, alts = {}, sorted(set(alts))
    for i in range(0, len(alts), 30):
        r = sk._public("Ticker", pair=",".join(alts[i:i + 30]))
        if not isinstance(r, dict):
            continue
        for nom, t in r.items():
            if nom in par:
                out[par[nom]] = t
    return out


def _milieu(t):
    try:
        a, b = float(t["a"][0]), float(t["b"][0])
        if a > 0 and b > 0 and a >= b:
            return (a + b) / 2.0
        c = float(t["c"][0])
        return c if c > 0 else None
    except Exception:
        return None


def prix_eur(symboles):
    """{symbole: prix en euros} lu sur la paire en euros de Kraken (milieu achat/vente). Absent si Kraken ne repond pas."""
    out, demandes = {}, []
    maintenant = _horloge()
    for s in symboles or []:
        s = str(s).upper()
        if not est_univers(s):
            continue
        garde = _cache_prix.get(s)
        if garde and maintenant - garde[0] < TTL_PRIX_S:
            out[s] = garde[1]
        else:
            demandes.append(s)
    if demandes:
        try:
            for s, t in _tickers_eur(demandes).items():
                p = _milieu(t)
                if p:
                    out[s] = p
                    _cache_prix[s] = (_horloge(), p)
        except Exception:
            pass
    return out


def ecart_pct(symbole):
    """Ecart achat/vente en % sur la paire en euros de Kraken. 100.0 si illisible (le bot reduit alors la taille)."""
    s = str(symbole or "").upper()
    try:
        t = _tickers_eur([s]).get(s)
        a, b = float(t["a"][0]), float(t["b"][0])
        if b > 0 and a >= b:
            return (a - b) / b * 100.0
    except Exception:
        pass
    return 100.0


# ------------------------------------------------------------------ passage journalier
def _mesure(lignes, maintenant):
    """(hausse en % sur 28 jours, raison du refus ou None) sur les bougies journalieres de source_kraken.klines."""
    if not lignes:
        return None, "bougies absentes"
    i = len(lignes) - 1
    if maintenant - lignes[i][0] / 1000.0 < 86400:           # la derniere bougie est en cours : on decide sur la precedente
        i -= 1
    if i < JOURS:
        return None, "moins de %d jours de bougies" % (JOURS + 1)
    if maintenant - lignes[i][0] / 1000.0 > 3 * 86400:
        return None, "bougies trop anciennes"
    try:
        c = [float(x[4]) for x in lignes]
        h = [float(x[2]) for x in lignes]
        b = [float(x[3]) for x in lignes]
        v = [float(x[5]) for x in lignes]
    except Exception:
        return None, "bougies illisibles"
    if c[i] <= 0 or c[i - JOURS] <= 0:
        return None, "prix nul"
    r = (c[i] / c[i - JOURS] - 1.0) * 100.0
    bas = min(b[i - JOURS + 1:i + 1])
    if bas <= 0 or (max(h[i - JOURS + 1:i + 1]) / bas - 1.0) * 100.0 < AMPLITUDE_MIN_PCT:
        return round(r, 2), "prix presque fixe"
    if sum(1 for x in v[i - 6:i + 1] if x > 0) < 6:
        return round(r, 2), "volume absent sur la derniere semaine"
    if r <= 0:
        return round(r, 2), "en baisse sur %d jours" % JOURS
    return round(r, 2), None


def _base_admise(base):
    return bool(base) and base.isalnum() and base not in EXCLUES and "USD" not in base and "EUR" not in base


def scanner(marches, ancien=None):
    """Lit Kraken et rend le nouvel etat (dict), ou None si Kraken ne repond pas. N'ecrit rien."""
    sk = _kraken()
    maintenant = _horloge()
    paires = sk._public("AssetPairs")
    if not isinstance(paires, dict) or not paires:
        return None
    du_bot = set()
    for s, c in (marches or {}).items():
        if (c or {}).get("univers") != MARQUE:
            b = sk.base_de(s)
            if b:
                du_bot.add(b)
    eur, usd = {}, set()
    for nom, v in paires.items():
        try:
            if nom.endswith(".d") or v.get("status", "online") != "online" or v.get("aclass_base", "currency") != "currency":
                continue
            base = (v.get("wsname") or "").split("/")[0]
            base = sk._ALIAS_KRAKEN.get(base, base)
            if not _base_admise(base):
                continue
            if v.get("quote") in ("ZEUR", "EUR"):
                eur.setdefault(base, {"nom_paire": nom, "paire_eur": v.get("altname") or nom})
            elif v.get("quote") in ("ZUSD", "USD"):
                usd.add(base)
        except Exception:
            continue
    tickers = sk._public("Ticker")
    if not isinstance(tickers, dict) or not tickers:
        return None
    seuil = volume_min()
    liquides = []
    for base, p in eur.items():
        if base in du_bot or base not in usd:
            continue
        t = tickers.get(p["nom_paire"]) or tickers.get(p["paire_eur"])
        try:
            vol = float(t["v"][1]) * float(t["p"][1])
            ecart = (float(t["a"][0]) - float(t["b"][0])) / float(t["b"][0]) * 100.0
        except Exception:
            continue
        if vol >= seuil:
            liquides.append((vol, base, ecart, p))
    liquides.sort(reverse=True)
    regardees, eligibles = {}, {}
    for vol, base, ecart, p in liquides[:MAX_CANDIDATES]:
        sym = base + "USDT"
        r, refus = _mesure(sk.klines(sym, "1d", JOURS + 32), maintenant)
        fiche = {"nom": base, "vol_eur": round(vol), "ecart_pct": round(ecart, 3), "r28": r,
                 "paire_eur": p["paire_eur"], "nom_paire": p["nom_paire"]}
        if refus:
            fiche["refus"] = refus
        else:
            eligibles[sym] = fiche
        regardees[sym] = fiche
    if liquides and all(f.get("refus") == "bougies absentes" for f in regardees.values()):
        return None                                           # Kraken a coupe en plein passage : on garde l'ancien etat
    connues = dict((ancien or {}).get("connues") or {})
    for sym, f in eligibles.items():
        connues[sym] = {"nom": f["nom"], "paire_eur": f["paire_eur"], "nom_paire": f["nom_paire"]}
    return {"jour": time.strftime("%Y-%m-%d", time.gmtime(maintenant)),
            "maj": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(maintenant)),
            "seuil_volume_eur": seuil, "paires_eur": len(eur), "liquides_hors_bot": len(liquides),
            "regardees": regardees, "eligibles": eligibles, "connues": connues}


def appliquer(marches, e, ouverts):
    """Met la liste du bot d'accord avec l'etat : ajoute les eligibles, retire celles qui ne le sont plus, garde
    toujours celles qui ont une position ouverte. Rend (ajoutees, retirees)."""
    eligibles = (e.get("eligibles") or {}) if actif() else {}
    connues = e.get("connues") or {}
    ouverts = {str(s or "").upper() for s in (ouverts or [])}
    ajoutees, retirees = [], []
    for sym in list(eligibles) + [s for s in ouverts if s in connues]:
        if sym not in marches:
            nom = (eligibles.get(sym) or connues.get(sym) or {}).get("nom") or sym[:-4]
            marches[sym] = {"nom": nom, "marche": "crypto", "source": "binance", "univers": MARQUE}
            ajoutees.append(sym)
    for sym in [s for s, c in marches.items() if (c or {}).get("univers") == MARQUE]:
        if sym not in eligibles and sym not in ouverts:
            del marches[sym]
            retirees.append(sym)
    return ajoutees, retirees


def rafraichir(marches, ouverts=None, reseau=True):
    """A appeler au debut de chaque cycle du bot. Un seul passage reseau par jour ; le reste du temps, aucun appel.
    ouverts : symboles des positions ouvertes (lus dans paper_trading.json si absent)."""
    if ouverts is None:
        ouverts = _positions_ouvertes()
    e = etat()
    jour = time.strftime("%Y-%m-%d", time.gmtime(_horloge()))
    if reseau and actif() and e.get("jour") != jour and _horloge() - _dernier["t"] >= REESSAI_S:
        _dernier["t"] = _horloge()
        nouveau = None
        try:
            nouveau = scanner(marches, e)
        except Exception as ex:
            print("  [UNIVERS KRAKEN] passage interrompu : " + str(ex)[:90])
        if nouveau:
            _sauver(nouveau)
            e = nouveau
            noms = ", ".join("%s %+.0f %%" % (f["nom"], f["r28"]) for f in sorted(e["eligibles"].values(), key=lambda f: -f["vol_eur"]))
            print("  [UNIVERS KRAKEN] %d paires en euros, %d liquides hors bot (>= %.0f EUR/24 h), %d en hausse sur %d j : %s"
                  % (e["paires_eur"], e["liquides_hors_bot"], e["seuil_volume_eur"], len(e["eligibles"]), JOURS, noms or "aucune"))
        else:
            print("  [UNIVERS KRAKEN] Kraken ne repond pas : liste d'hier gardee, nouvel essai dans 10 minutes")
    return appliquer(marches, e, ouverts)


# ------------------------------------------------------------------ ecran
def texte_etat(e=None):
    e = etat() if e is None else e
    if not e:
        return "Univers Kraken : aucun passage enregistre pour l'instant (le bot en fait un au premier cycle)."
    lignes = ["Univers Kraken — passage du %s%s" % (e.get("maj", "?"), "" if actif() else "  [COUPE : UNIVERS_KRAKEN=0]"),
              "%s paires en euros ; %s liquides hors bot (volume 24 h >= %.0f EUR) ; %d en hausse sur %d jours."
              % (e.get("paires_eur", "?"), e.get("liquides_hors_bot", "?"), float(e.get("seuil_volume_eur") or 0), len(e.get("eligibles") or {}), JOURS)]
    ouverts = set(_positions_ouvertes())
    for sym, f in sorted((e.get("regardees") or {}).items(), key=lambda kv: -(kv[1].get("vol_eur") or 0)):
        r = "%+7.1f %%" % f["r28"] if f.get("r28") is not None else "      ?  "
        suite = "CANDIDATE" if sym in (e.get("eligibles") or {}) else f.get("refus", "plus candidate")
        lignes.append("  %-10s %s sur 28 j | volume %9d EUR | ecart %.2f %% | %s%s"
                      % (f.get("nom", sym), r, f.get("vol_eur") or 0, f.get("ecart_pct") or 0, suite, " | POSITION OUVERTE" if sym in ouverts else ""))
    return "\n".join(lignes)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "apercu":         # lit Kraken et montre, sans rien ecrire ni toucher au bot
        try:
            import paper_trading as _pt
            _marches = dict(_pt.MARCHES_PAPER)
        except Exception:
            _marches = {}
        _apercu = scanner(_marches, etat())
        print(texte_etat(_apercu) if _apercu else "Kraken ne repond pas.")
    else:
        print(texte_etat())
