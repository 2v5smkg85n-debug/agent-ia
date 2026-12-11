#!/usr/bin/env python3
"""
Prix Revolut X — Recupere les prix crypto depuis l'API publique de Revolut X.

API publique (sans authentification):
  GET https://revx.revolut.com/api/2.0/public/order-book/{SYMBOL}-EUR

Retourne le mid-price (moyenne bid/ask) en EUR pour chaque crypto.
Cache de 300 secondes (5 minutes) pour eviter le spam API.
"""
import json
import os
import time
import urllib.request

CACHE_TTL = 300  # 5 minutes (matche l'intervalle du bot)
_cache = {}
# Multiplicateur au-dela duquel un prix en cache n'est plus servi en secours
# quand Revolut X echoue (429 ou erreur reseau) - 4x300s = 20 min max
STALE_MAX_TTL_MULT = 4


def _prix_stale_fallback(cache_key):
    """Renvoie le dernier prix connu (meme perime) si Revolut X echoue,
    plutot que de renvoyer 0 et faire croire a un prix reellement indisponible.
    Renvoie 0 si aucun cache ou si le cache est trop vieux pour etre fiable."""
    entry = _cache.get(cache_key)
    if not entry:
        return 0
    age = time.time() - entry["timestamp"]
    if age < CACHE_TTL * STALE_MAX_TTL_MULT:
        print(f"  [REVOLUT] {cache_key}: prix perime utilise ({age/60:.1f} min, source HS)")
        return entry["prix"]
    return 0

# Symboles qui n'existent PAS sur Revolut X (teste le 06/09/2026)
BLACKLIST = {"COMP", "IMX", "AXS", "CAKE", "SAND", "MATIC", "OCEAN", "GRT", "RUNE"}
# Toutes les cryptos disponibles sur Revolut X en paires EUR (teste le 06/09/2026)
# 39 paires disponibles, spreads variables (0.7% a 91M%) mais toutes ont un order book
REVOLUT_X_CRYPTO = {
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "ADAUSDT", "DOGEUSDT",
    "AVAXUSDT", "DOTUSDT", "LTCUSDT", "TRXUSDT", "ARBUSDT", "NEARUSDT",
    "AAVEUSDT", "PENDLEUSDT", "SHIBUSDT", "ALGOUSDT", "ICPUSDT", "XLMUSDT",
    "INJUSDT", "SEIUSDT", "TIAUSDT", "CRVUSDT", "WIFUSDT", "FETUSDT",
    "LDOUSDT", "FILUSDT", "ETCUSDT", "OPUSDT", "SUIUSDT", "APTUSDT",
    "PEPEUSDT", "BNBUSDT", "LINKUSDT", "UNIUSDT", "ATOMUSDT",
    "FLOKIUSDT", "RNDRUSDT",
}
# SPREAD_BLACKLIST vide: on utilise REVOLUT_X_CRYPTO pour filtrer
SPREAD_BLACKLIST = set()
# 11/11/2026 : cryptos listees sur Revolut X mais PAS negociables pour le bot — prix micro (0,000003 EUR, affiche 0,0000),
# spread 16 % ou plus : impossible a executer au prix du paper. PEPE etait « retire » dans paper_trading.py et prix_revolut
# mais revenait par le scanner d'etoiles filantes (qui lit REVOLUT_X_CRYPTO) -> trade Donchian perdant le 10/11.
NON_NEGOCIABLES = {"PEPEUSDT", "FLOKIUSDT", "SHIBUSDT"}


def negociable(symbole):
    """True si la crypto est tradable sur Revolut X pour le bot : listee, avec un symbole Revolut connu (prix EUR
    recuperable) et hors NON_NEGOCIABLES."""
    s = str(symbole or "").upper()
    if not s.endswith("USDT"):
        s += "USDT"
    return s in REVOLUT_X_CRYPTO and s in SYMBOLES_REVOLUT and s not in NON_NEGOCIABLES

# Mapping symbole bot -> symbole Revolut X
SYMBOLES_REVOLUT = {
    "BTCUSDT": "BTC",
    "ETHUSDT": "ETH",
    "SOLUSDT": "SOL",
    "BNBUSDT": "BNB",
    "XRPUSDT": "XRP",
    "DOGEUSDT": "DOGE",
    "AVAXUSDT": "AVAX",
    "LINKUSDT": "LINK",
    "ARBUSDT": "ARB",
    "NEARUSDT": "NEAR",
    "LDOUSDT": "LDO",
    "AAVEUSDT": "AAVE",
    "PENDLEUSDT": "PENDLE",
    "FETUSDT": "FET",
    "RNDRUSDT": "RENDER",
    "OCEANUSDT": "OCEAN",
    "APTUSDT": "APT",
    # MATICUSDT, PEPEUSDT, FLOKIUSDT retirés (blacklist Revolut X)
    "UNIUSDT": "UNI",
    "ADAUSDT": "ADA",
    "DOTUSDT": "DOT",
    "TRXUSDT": "TRX",
    "SHIBUSDT": "SHIB",
    "LTCUSDT": "LTC",
    "ATOMUSDT": "ATOM",
    "SUIUSDT": "SUI",
    "SEIUSDT": "SEI",
    "TIAUSDT": "TIA",
    "WIFUSDT": "WIF",
    # FLOKIUSDT retiré (blacklist Revolut X)
    "OPUSDT": "OP",
    "INJUSDT": "INJ",
    "ALGOUSDT": "ALGO",
    "GRTUSDT": "GRT",
    "ICPUSDT": "ICP",
    "ETCUSDT": "ETC",
    "XLMUSDT": "XLM",
    "RUNEUSDT": "RUNE",
}

# Mapping inverse (symbole court -> symbole bot)
SYMBOLES_BOT = {v: k for k, v in SYMBOLES_REVOLUT.items()}


def _symbole_court_revolut(symbole):
    """Convertit un symbole bot (ex: RNDRUSDT) vers le ticker EXACT utilise par
    Revolut X. Priorite a SYMBOLES_REVOLUT car certains tickers Revolut different
    du symbole Binance/bot (ex: RNDRUSDT -> RENDER, pas RNDR -> 'Couldn't find
    currency pair RNDR/EUR'). Sans entree dans la table, on repli sur le strip
    generique (BTCUSDT -> BTC) qui fonctionne pour la plupart des symboles."""
    s = symbole.upper()
    if s in SYMBOLES_REVOLUT:
        return SYMBOLES_REVOLUT[s]
    return s.replace("USDT", "").replace("EUR", "").replace("USD", "")


def get_spread_pct(symbole):
    """Retourne le spread (%) entre bid et ask sur Revolut X.
    0 si erreur ou symbole indisponible."""
    symbole_court = _symbole_court_revolut(symbole)
    if symbole_court in BLACKLIST:
        return 100.0  # trop risque
    try:
        url = "https://revx.revolut.com/api/2.0/public/order-book/" + symbole_court + "-EUR"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json"
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        bids = data.get("data", {}).get("bids", [])
        asks = data.get("data", {}).get("asks", [])
        if not bids or not asks:
            return 100.0
        best_bid = float(bids[0]["price"])
        best_ask = float(asks[0]["price"])
        if best_bid <= 0:
            return 100.0
        spread = abs(best_ask - best_bid) / best_bid * 100
        return spread
    except Exception:
        return 100.0


def get_prix_revolut(symbole, force_refresh=False):
    """
    Recupere le mid-price d'un symbole depuis Revolut X.
    
    Args:
        symbole: symbole bot (ex: "BTCUSDT") ou court (ex: "BTC")
        force_refresh: bypass le cache (pour les check SL)
    
    Returns:
        prix (float) en EUR, ou 0 si erreur
    """
    # Normaliser le symbole vers le ticker exact Revolut X (voir _symbole_court_revolut)
    symbole_court = _symbole_court_revolut(symbole)

    # Skip si dans la blacklist (n'existe pas sur Revolut X)
    if symbole_court in BLACKLIST:
        return 0

    # Verifier le cache (sauf si force_refresh)
    cache_key = symbole_court
    if not force_refresh and cache_key in _cache:
        if time.time() - _cache[cache_key]["timestamp"] < CACHE_TTL:
            return _cache[cache_key]["prix"]

    try:
        url = "https://revx.revolut.com/api/2.0/public/order-book/" + symbole_court + "-EUR"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json"
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())

        bids = data.get("data", {}).get("bids", [])
        asks = data.get("data", {}).get("asks", [])

        if not bids or not asks:
            return _prix_stale_fallback(cache_key)

        best_bid = float(bids[0]["price"])
        best_ask = float(asks[0]["price"])
        mid_price = (best_bid + best_ask) / 2

        # Si le spread est trop large (>5%), le carnet est desequilibre
        # On utilise le cote avec le plus de volume (generallement le bid)
        spread_pct = abs(best_ask - best_bid) / best_bid if best_bid > 0 else 1
        if spread_pct > 0.05:
            # Carno anormal - utiliser le bid (prix realiste)
            mid_price = best_bid
            print("  [REVOLUT] Spread anormal pour " + symbole_court + ": bid=" + str(best_bid) + " ask=" + str(best_ask) + " -> utilise bid")

        # Mettre en cache
        _cache[cache_key] = {"prix": mid_price, "timestamp": time.time()}

        return mid_price

    except Exception as e:
        _err = str(e)
        if "429" in _err:
            # Rate limit: attend 2s et réessaie une fois
            time.sleep(2.0)
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read())
                bids = data.get("data", {}).get("bids", [])
                asks = data.get("data", {}).get("asks", [])
                if bids and asks:
                    best_bid = float(bids[0]["price"])
                    best_ask = float(asks[0]["price"])
                    mid_price = (best_bid + best_ask) / 2
                    spread_pct = abs(best_ask - best_bid) / best_bid if best_bid > 0 else 1
                    if spread_pct > 0.05:
                        mid_price = best_bid
                    _cache[cache_key] = {"prix": mid_price, "timestamp": time.time()}
                    return mid_price
            except Exception:
                pass
        print("  [REVOLUT] Erreur prix " + symbole_court + ": " + _err)
        return _prix_stale_fallback(cache_key)


# Mapping symbole -> id CoinGecko (partagé)
_COINGECKO_MAP = {
    "BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana",
    "BNB": "binancecoin", "XRP": "ripple", "DOGE": "dogecoin",
    "AVAX": "avalanche-2", "LINK": "chainlink", "ARB": "arbitrum",
    "NEAR": "near", "LDO": "lido-dao", "AAVE": "aave",
    "PENDLE": "pendle", "FET": "fetch-ai", "RENDER": "render-token",
    "RNDR": "render-token", "APT": "aptos", "UNI": "uniswap",
    "PEPE": "pepe", "DOT": "polkadot", "ATOM": "cosmos",
    "SUI": "sui", "SEI": "sei-network", "TIA": "celestia",
    "WIF": "dogwifcoin", "FLOKI": "floki", "OP": "optimism",
    "INJ": "injective-protocol", "ADA": "cardano", "TRX": "tron",
    "LTC": "litecoin", "SHIB": "shiba-inu", "ALGO": "algorand",
    "GRT": "the-graph", "ICP": "internet-computer", "ETC": "ethereum-classic",
    "XLM": "stellar", "RUNE": "thorchain", "CRV": "curve-dao-token",
    "COMP": "compound-governance-token", "IMX": "immutable-x",
    "AXS": "axie-infinity", "CAKE": "pancakeswap-token",
    "SAND": "the-sandbox", "MATIC": "matic-network", "OCEAN": "ocean-protocol",
    "FIL": "filecoin",
}

_CG_BATCH_CACHE = {"prix": {}, "ts": 0}
_CG_BATCH_TTL = 120  # cache 120s (evite le rate limit 429 du SL check 10s)

def get_prix_coingecko_batch(symboles_bot):
    """Recupere les prix de plusieurs cryptos en UN appel CoinGecko batch.
    Retourne les prix en EUR directement (pas de conversion USDT necessaire).
    Pas de geo-blocage, API publique gratuite.
    Cache de 60s pour eviter le rate limit 429 (SL check appelle toutes les 10s)."""
    if not symboles_bot:
        return {}
    # Cache: si on a des prix recents (< 60s), on les reutilise
    _now = time.time()
    if _CG_BATCH_CACHE["prix"] and (_now - _CG_BATCH_CACHE["ts"]) < _CG_BATCH_TTL:
        _cached = {}
        _manquants = []
        for sym in symboles_bot:
            if sym in _CG_BATCH_CACHE["prix"]:
                _cached[sym] = _CG_BATCH_CACHE["prix"][sym]
            else:
                _manquants.append(sym)
        # Si tous les symboles sont en cache, on retourne
        if _cached and not _manquants:
            return _cached
        # Si des manquants, on continue vers le fetch complet (ignore le cache)
    # Map symboles bot -> ids CoinGecko
    id_to_sym = {}
    ids = []
    for sym in symboles_bot:
        court = sym.replace("USDT", "").replace("EUR", "").replace("USD", "").upper()
        coin_id = _COINGECKO_MAP.get(court, "")
        if coin_id and coin_id not in id_to_sym:
            id_to_sym[coin_id] = sym
            ids.append(coin_id)
    if not ids:
        return {}
    try:
        ids_str = ",".join(ids)
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={ids_str}&vs_currencies=eur"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json"
        })
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
        except Exception as _retry_e:
            if "429" in str(_retry_e):
                time.sleep(5)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read())
            else:
                raise
        resultats = {}
        for coin_id, sym_bot in id_to_sym.items():
            prix = data.get(coin_id, {}).get("eur", 0)
            if prix > 0:
                resultats[sym_bot] = prix
        # Mettre a jour le cache
        if resultats:
            _CG_BATCH_CACHE["prix"].update(resultats)
            _CG_BATCH_CACHE["ts"] = _now
        return resultats
    except Exception as e:
        print(f"  [COINGECKO-BATCH] Erreur: {e}")
        # En cas d'erreur, retourner le cache meme s'il est vieux
        if _CG_BATCH_CACHE["prix"]:
            _cached = {}
            for sym in symboles_bot:
                if sym in _CG_BATCH_CACHE["prix"]:
                    _cached[sym] = _CG_BATCH_CACHE["prix"][sym]
            return _cached
        return {}

def _prix_coingecko(symbole_court):
    """Fallback: recupere le prix via CoinGecko (API publique gratuite)."""
    try:
        coin_id = _COINGECKO_MAP.get(symbole_court, "")
        if not coin_id:
            return 0
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies=eur"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json"
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        prix = data.get(coin_id, {}).get("eur", 0)
        if prix > 0:
            print(f"  [COINGECKO] Fallback {symbole_court}: {prix} EUR")
        return prix
    except Exception as e:
        if "429" in str(e):
            time.sleep(3.0)
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read())
                prix = data.get(coin_id, {}).get("eur", 0)
                if prix > 0:
                    print(f"  [COINGECKO] Fallback {symbole_court}: {prix} EUR")
                return prix
            except Exception:
                pass
        return 0


def get_prix_secours(symbole):
    """Prix avec fallback: Revolut X (force refresh) puis CoinGecko."""
    symbole_court = symbole.replace("USDT", "").replace("EUR", "").replace("USD", "").upper()
    # 1. Revolut X sans cache
    prix = get_prix_revolut(symbole, force_refresh=True)
    if prix and prix > 0:
        return prix
    # 2. Fallback CoinGecko
    prix = _prix_coingecko(symbole_court)
    return prix


def get_prix_batch(symboles):
    """
    Recupere les prix de plusieurs symboles en batch.
    
    Args:
        symboles: liste de symboles bot (ex: ["BTCUSDT", "ETHUSDT"])
    
    Returns:
        dict {symbole_bot: prix_eur}
    """
    resultats = {}
    for i, sym in enumerate(symboles):
        if not sym:
            continue
        if i > 0:
            time.sleep(1.0)  # Delai anti rate-limit Revolut X
        prix = get_prix_revolut(sym)
        resultats[sym] = prix
    return resultats


# Cache du taux EUR/USDT (mis a jour depuis Revolut X BTC)
_eur_usdt_rate = 0
_eur_usdt_ts = 0

def _get_eur_usdt_rate():
    """Recupere le taux EUR/USDT depuis Revolut X BTC (cache 5 min)."""
    global _eur_usdt_rate, _eur_usdt_ts
    if _eur_usdt_rate > 0 and (time.time() - _eur_usdt_ts) < 300:
        return _eur_usdt_rate
    # BTC en EUR depuis Revolut (utilise cache, pas force_refresh)
    btc_eur = get_prix_revolut("BTCUSDT")
    if btc_eur > 0:
        try:
            import source_kraken
            btc_usdt = float(source_kraken.prix("BTCUSDT") or 0)   # BTC en dollars chez Kraken (remplace Binance)
            if btc_usdt > 0:
                _eur_usdt_rate = btc_eur / btc_usdt
                _eur_usdt_ts = time.time()
                return _eur_usdt_rate
        except Exception:
            pass
    # Fallback: taux fixe approximatif
    if _eur_usdt_rate == 0:
        _eur_usdt_rate = 0.92  # ~1 USD = 0.92 EUR
    return _eur_usdt_rate

# KuCoin: API gratuite, pas de cle, pas de geo-blocage, EUR direct
_KUCOIN_CACHE = {"prix": {}, "ts": 0}
_KUCOIN_TTL = 30  # cache 30s pour le SL check (prix frais, pas de 429 sur KuCoin)

def get_prix_kucoin_batch(symboles_bot, force_fresh=False):
    """Recupere les prix via KuCoin (API gratuite alternative).
    https://api.kucoin.com/api/v1/prices?currencies=BTC,ETH,...&base=EUR
    Pas de cle, pas de geo-blocage, retourne EUR directement.
    force_fresh=True: ignore le cache (pour le SL check qui veut des prix frais).
    """
    if not symboles_bot:
        return {}
    _now = time.time()
    # 0. Flux WebSocket Kraken (ws_kraken.py) : prix en EUR frais a la seconde, s'il tourne et si les prix ont < 15 s
    try:
        import os as _os
        _ws_path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "prix_ws.json")
        if _os.path.exists(_ws_path) and _now - _os.path.getmtime(_ws_path) < 15:
            _ws = json.load(open(_ws_path))
            _px = {s: float(_ws["prix"][s]) for s in symboles_bot if s in _ws.get("prix", {}) and _ws["prix"][s]}
            if len(_px) >= max(1, int(len(symboles_bot) * 0.8)):
                for s, v in _px.items():
                    _KUCOIN_CACHE["prix"][s] = v
                if len(_px) == len(symboles_bot):
                    return _px
    except Exception:
        pass
    if not force_fresh and _KUCOIN_CACHE["prix"] and (_now - _KUCOIN_CACHE["ts"]) < _KUCOIN_TTL:
        _cached = {}
        for sym in symboles_bot:
            if sym in _KUCOIN_CACHE["prix"]:
                _cached[sym] = _KUCOIN_CACHE["prix"][sym]
        if _cached:
            return _cached
    try:
        courts = []
        for sym in symboles_bot:
            c = sym.replace("USDT", "").replace("EUR", "").replace("USD", "").upper()
            courts.append(c)
        currencies = ",".join(courts)
        url = f"https://api.kucoin.com/api/v1/prices?currencies={currencies}&base=EUR"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
        resultats = {}
        for sym_bot in symboles_bot:
            court = sym_bot.replace("USDT", "").replace("EUR", "").replace("USD", "").upper()
            prix = float(data.get("data", {}).get(court, 0) or 0)
            if prix > 0:
                resultats[sym_bot] = prix
        if resultats:
            _KUCOIN_CACHE["prix"].update(resultats)
            _KUCOIN_CACHE["ts"] = _now
        return resultats
    except Exception as e:
        if _KUCOIN_CACHE["prix"]:
            _cached = {}
            for sym in symboles_bot:
                if sym in _KUCOIN_CACHE["prix"]:
                    _cached[sym] = _KUCOIN_CACHE["prix"][sym]
            return _cached
        return {}


def get_prix_kraken_batch(symboles):
    """Prix de plusieurs cryptos chez Kraken (API publique, un appel par lot de 30), a la place de Binance.
    Retourne les prix en EUR (conversion dollars -> EUR via le taux en cache).
    Les monnaies que Kraken ne cote pas sont absentes du resultat."""
    if not symboles:
        return {}
    resultats = {}
    try:
        import source_kraken
        prix_usd = source_kraken.prix_lot(list(symboles))
        if prix_usd:
            _rate = _get_eur_usdt_rate()
            for sym, p in prix_usd.items():
                resultats[sym] = float(p) * _rate
    except Exception:
        pass
    return resultats


# Ancien nom, garde pour les copies de paper_trading.py deja installees : il n'appelle plus Binance.
get_prix_binance_batch = get_prix_kraken_batch


def get_prix_avec_variation(symbole):
    """
    Recupere le prix + variation 24h (si disponible).
    
    Returns:
        {"prix": float, "var_24h": float}
    """
    prix = get_prix_revolut(symbole)

    # Pour la variation 24h, on utilise le cache historique
    cache_key = symbole.replace("USDT", "").replace("EUR", "").replace("USD", "").upper() + "_hist"
    if cache_key in _cache:
        old = _cache[cache_key]
        if prix > 0 and old.get("prix", 0) > 0:
            var_24h = ((prix - old["prix"]) / old["prix"]) * 100
        else:
            var_24h = 0
    else:
        var_24h = 0

    # Sauvegarder pour le prochain calcul
    _cache[cache_key] = {"prix": prix, "timestamp": time.time()}

    return {"prix": prix, "var_24h": var_24h}


def get_candles_revolut(symbole, intervalle=15, nombre=20):
    """
    Recupere les bougies OHLC depuis Revolut X.
    
    Args:
        symbole: symbole bot (ex: "BTCUSDT") ou court (ex: "BTC")
        intervalle: intervalle en minutes (15 par defaut)
        nombre: nombre de bougies a recuperer
    
    Returns:
        liste de dict {"time", "open", "high", "low", "close"}
    """
    symbole_court = symbole.replace("USDT", "").replace("EUR", "").replace("USD", "")
    symbole_court = symbole_court.upper()
    if symbole_court in BLACKLIST:
        return []
    try:
        now_ms = int(time.time() * 1000)
        since_ms = now_ms - nombre * intervalle * 60 * 1000
        url = f"https://revx.revolut.com/api/1.0/public/candles/{symbole_court}-EUR?interval={intervalle}&since={since_ms}&until={now_ms}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
        candles_raw = data.get("data", [])
        candles = []
        for c in candles_raw:
            candles.append({
                "time": int(c.get("start", 0)) // 1000,
                "open": float(c.get("open", 0)),
                "high": float(c.get("high", 0)),
                "low": float(c.get("low", 0)),
                "close": float(c.get("close", 0))
            })
        return candles[-nombre:]
    except Exception as e:
        return []


def lister_symboles_disponibles():
    """Retourne la liste des symboles supportes."""
    return sorted(SYMBOLES_REVOLUT.keys())


# --- Univers Kraken (11/12/2026) ---------------------------------------------------------------------------------
# Les cryptos ajoutees par univers_kraken.py ne sont connues que de Kraken. Leur prix ne doit jamais venir de KuCoin,
# CoinGecko ou Revolut X : un meme sigle peut y designer une autre monnaie. Les fonctions de prix sont enveloppees :
# pour ces cryptos seulement, la reponse vient de Kraken ; pour toutes les autres, rien ne change.
_UNIVERS_KRAKEN_BRANCHE = False


def _univers_kraken_brancher():
    global _UNIVERS_KRAKEN_BRANCHE
    if _UNIVERS_KRAKEN_BRANCHE:
        return True
    try:
        import univers_kraken as _uk
    except Exception:
        return False
    _g = globals()
    _lot_kraken = _g["get_prix_kraken_batch"]

    def _prix(symboles):
        out = dict(_uk.prix_eur(symboles) or {})                       # paire en euros de Kraken
        manquants = [s for s in symboles if not out.get(s)]
        if manquants:                                                  # repli : paire en dollars x taux, toujours Kraken
            out.update({s: p for s, p in (_lot_kraken(manquants) or {}).items() if p and p > 0})
        return out

    def _lot(nom):
        origine = _g[nom]

        def lot(symboles, *a, **k):
            symboles = list(symboles or [])
            u = [s for s in symboles if _uk.est_univers(s)]
            if not u:
                return origine(symboles, *a, **k)
            reste = [s for s in symboles if s not in u]
            out = dict((origine(reste, *a, **k) if reste else {}) or {})
            if reste and not out:
                return out                 # source en panne : l'appelant passe a la suivante, comme avant
            for s in u:
                out.pop(s, None)
            out.update(_prix([str(s).upper() for s in u]))
            return out
        lot.__name__, lot.__doc__ = nom, origine.__doc__
        _g[nom] = lot

    def _un(nom):
        origine = _g[nom]

        def un(symbole, *a, **k):
            if _uk.est_univers(symbole):
                s = str(symbole).upper()
                return _prix([s]).get(s) or 0
            return origine(symbole, *a, **k)
        un.__name__, un.__doc__ = nom, origine.__doc__
        _g[nom] = un

    for _nom in ("get_prix_kucoin_batch", "get_prix_coingecko_batch", "get_prix_batch"):
        _lot(_nom)
    for _nom in ("get_prix_revolut", "get_prix_secours"):
        _un(_nom)
    _ecart_revolut = _g["get_spread_pct"]

    def get_spread_pct(symbole):
        if _uk.est_univers(symbole):
            return _uk.ecart_pct(symbole)  # ecart achat/vente de la paire en euros de Kraken
        return _ecart_revolut(symbole)
    get_spread_pct.__doc__ = _ecart_revolut.__doc__
    _g["get_spread_pct"] = get_spread_pct
    _UNIVERS_KRAKEN_BRANCHE = True
    return True


_univers_kraken_brancher()


if __name__ == "__main__":
    # Test
    print("Test prix Revolut X:")
    for sym in ["BTCUSDT", "ETHUSDT", "XRPUSDT", "SOLUSDT"]:
        prix = get_prix_revolut(sym)
        print("  " + sym + ": " + str(prix) + " EUR")
