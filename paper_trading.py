#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PAPER TRADING MULTI-MARCHES - Simulation en direct sur tous les marches.
Crypto + Forex + Actions + Matieres premieres + Indices.

Capital virtuel: 1000 EUR
Sources de prix:
  - Crypto: Binance (gratuit, temps reel)
  - Actions/Indices/Forex: Yahoo Finance (gratuit)
  - Fallback: Perplexity

Usage:
    python paper_trading.py init          # initialise le portefeuille (1000 EUR)
    python paper_trading.py tick          # 1 cycle: verifie prix + signaux
    python paper_trading.py solde         # portefeuille + performance
    python paper_trading.py positions     # positions ouvertes
    python paper_trading.py historique    # trades fermes
    python paper_trading.py boucle        # tourne en continu (30 min)
    python paper_trading.py reset         # reinitialise
"""
import os
import sys
import json
import time
import re
import signal
import requests
from datetime import datetime, timedelta, timezone

from agent import disponible, appeler_ia, notify_ifft, ajouter
from backtest import charger_backtests
try:
    from indicateurs import analyser_actif
    INDICATEURS_DISPONIBLES = True
except ImportError:
    INDICATEURS_DISPONIBLES = False

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FICHIER_PAPER = os.path.join(DOSSIER, "paper_trading.json")

# ============================================
# CONFIGURATION
# ============================================
CAPITAL_INITIAL = 1000.0
FRAIS_TRANSACTION = 0.001       # 0.1% par cote (aller = 0.1%, retour = 0.1% => 0.2% aller-retour)
MAX_POSITIONS = 5              # 5 positions max (200 EUR x 5 = 1000 EUR)



def _places_hebdo(signal=None):
    # PLACES HAUSSE_HEBDO (25/12/2026) : hausse_hebdo a ses propres places (places_hebdo.py, HEBDO_PLACES dans .env).
    # Sans signal : la regle est-elle active ? Avec un signal : est-il de cette strategie ? Toute erreur -> False,
    # donc le plafond MAX_POSITIONS joue comme avant.
    try:
        import places_hebdo as _ph
        return bool(_ph.actif()) if signal is None else bool(_ph.concerne((signal or {}).get("strategie")))
    except Exception:
        return False


MAX_NOUVELLES_PAR_CYCLE = 1    # max 1 nouvelle position par cycle (stagger strict anti-crash)
LIQUIDITE_MIN = 200.0          # garde au moins 200 EUR de liquidites (user request)
FENETRE_CORRELATION_MIN = 10    # anti-double-exposition: 10min entre entrees meme actif (multi-entrees)
MAX_POS_PAR_ACTIF = 1          # 1 position max par actif (FINI multi-entrees = moins de risque)
RISK_PAR_TRADE = 0.20         # 20% fixe (~200 EUR par position) -> 5 positions x 200 = 1000 EUR max
RISK_MAX_TRADE = 0.20         # 20% max TOUTES positions (plus de haute conviction = plus de grosses pertes)
RISK_HAUTE_CONVICTION = 0.20  # 20% fixe (plus de sizing variable = pertes controlees)
INTERVALLE_BOUCLE = 60         # 1 min (scan opportunités plus reactif)
# RISK MANAGEMENT AVANCE
# === MODE ESSAI 7 JOURS (demande utilisateur 13/10/2026) ===
# Jusqu'a la date de fin: 1 trade toutes les 2 min sur le meilleur signal bougies,
# 200 EUR par trade. Securites suspendues SAUF reserve 200 EUR + perte max 3%/jour.
# Apres la date: retour automatique aux reglages normaux (rien a faire).
ESSAI_FIN_UTC = datetime(2026, 10, 16, 15, 30, tzinfo=timezone.utc)  # ARRETE le 16/10 (71 trades, 35% WR, -32.8 EUR) — decision user
ESSAI_INTERVALLE_MIN = 2
ESSAI_MONTANT = 200.0
ESSAI_BIAIS_MIN = 0.4   # biais bougies fort uniquement (v2 du 16/10)
MAX_TRADES_PAR_JOUR = 5        # max 5 trades/jour (anti-surtrading: avant 20 trades/6h = -9EUR)
PERTE_JOUR_MAX_PCT = 3.0      # stop trading si -3% en une journee (30 EUR sur 1000)
CIRCUIT_BREAKER_CONSECUTIF = 3 # pause apres 3 pertes consecutives (plus de room)
DRAWDOWN_REDUCTION_SEUIL = 0.97 # si capital < 97% du initial (-30EUR), reduit positions de 50%
COMPOUND_AUTOMATIQUE = True
# Heures : UNE seule source de verite = la porte d'entree (porte_entree.fenetre_interdite, PORTE_FENETRES_UTC, defaut 13h-15h)
# + les regles mesurees du journal. Les anciennes listes (14h/3h/11h bloquees, bonus 12-13h et 16-17h) dataient d'un bilan
# de 211 trades et se contredisaient (16-17h est la pire heure en triple barriere). Vides = aucun veto/bonus horaire ici.
HEURES_FAIBLE_LIQUIDITE = []
# DIVERSIFICATION TEMPORELLE: boost le score pendant les heures a fort volume
# Ouverture Europe (8h-11h UTC) et ouverture US (13h-17h UTC) = plus de liquidité
HEURES_FORT_VOLUME = []
HEURES_FORT_BOOST = 1  # +1 au score pendant ces heures
# Seuils pro: TP plus large pour laisser courir, SL serré pour couper vite
# === STOP ADAPTE A LA VOLATILITE + RISQUE FIXE (decision user 16/10) ===
# SL = 1.2 x ATR(14, 1h) en %, borne entre SL_RISQUE_MIN et SL_RISQUE_MAX.
# Montant = RISQUE_EUR_PAR_TRADE / SL%  -> meme perte max par trade (1 EUR), moins de stops touches par le bruit.
RISQUE_EUR_PAR_TRADE = 1.0
SL_RISQUE_MIN = 0.5
SL_RISQUE_MAX = 1.0
ATR_MULT = 1.2
TAKE_PROFIT_PCT = 1.5          # +1.5% (break-even WR 27% au lieu de 36% avec SL 0.5%)
STOP_LOSS_PCT = 0.5            # -0.5% (SL serre = petites pertes, ratio TP:SL = 0.9:0.5 = positif)
# EXTEND_TP (backtest +13.35% sur crypto): monte le TP quand la position crypto
# est en profit, pour laisser courir les gagnants. SL fixe (pas de breakeven).
# Idee utilisateur + valide par backtest elargi (9 marches, 30 trades, plateau a tp_ext=4).
EXTEND_CRYPTOS = {"BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "LDOUSDT", "AAVEUSDT", "UNIUSDT", "PENDLEUSDT", "ARBUSDT", "DOGEUSDT", "AVAXUSDT", "LINKUSDT", "OPUSDT", "INJUSDT", "NEARUSDT"}
EXTEND_SEUIL = 999        # desactive (TP 0.9% = jamais atteint 1.5%)
EXTEND_TP_PCT = 999       # desactive
EXTEND_DUREE_MAX = 999    # desactive
SORTIE_DUREE_MIN = 360          # ferme apres 6h max (avant 24h = trop long)
STALE_DUREE_MAX = 180           # position stale apres 3h (avant 6h = trop long)
# Seuil de gain minimum pour fermer par duree : doit couvrir les frais (0.2% AR) + une marge.
# Fermer a +0.05% = perte nette (frais 0.2%). Donc on n'accepte que gain >= 0.30%.
SEUIL_BENEFICE_MIN = 0.9        # 0.9% : aligne avec TP 0.9% (sortie precoce au TP)
DUREE_PETIT_GAIN = 60         # gain 0.3-0.5%: respire 1h pour viser TP
DUREE_GAIN_PROGRESS = 90     # gain 0.5-0.7%: respire 1.5h
DUREE_GAGNANT_MAX = 120         # gagnant: respire 2h max pour atteindre TP
DUREE_BONUS_STRATEGIE = 60    # stratégie prouvée (live_n>=3, wr>=60%, pnl>0): +1h de respiration
BREAKEVEN_SEUIL = 999      # desactive (TP 0.9% = jamais atteint 2%)
TRAIL_ACTIF = 999          # desactive
TRAIL_PCT = 999            # desactive
PARTIAL_TP_SEUIL = 999     # desactive
PARTIAL_FRACTION = 999      # desactive
# FERMETURE INTELLIGENTE: ferme les positions perdantes qui stagnent
STAGNATION_PERTE_SEUIL = -0.4   # desactive: laisse le SL faire son travail (seuil plus bas que SL 0.5%)
STAGNATION_PERTE_DUREE = 999    # desactive (999 min = jamais)
STAGNATION_PLAFOND = -1.0       # desactive
STAGNATION_SL_PROCHE = -0.4    # desactive
# TP DYNAMIQUE ATR: adapte le TP selon la volatilité
ATR_LOOKBACK = 14               # périodes pour le calcul ATR
ATR_TP_MULT = 2.0               # TP = prix_entree + ATR * mult
ATR_TP_MIN = 0.9                # TP minimum 0.9% (aligne avec TAKE_PROFIT_PCT)
ATR_TP_MAX = 4.0                # TP maximum 4% (200 x 4% = 8 EUR)

# ============================================
# MODE SCALPING (SCALPING=1): boucle 5 min, TP 3%, SL 1%, timeframe 1h
# Utilise les strategies backtestees (72% WR) au lieu d'indicateurs generiques (12% WR)
if os.getenv('SCALPING', '0') == '1':
    INTERVALLE_BOUCLE = 300      # 5 min — evite le spam Telegram de signaux dupliques
    TAKE_PROFIT_PCT = 0.8      # +0.8% — aligne avec le mode normal
    STOP_LOSS_PCT = 1.0        # -1.0% — perte limitee
    FENETRE_CORRELATION_MIN = 10
    EXTEND_SEUIL = 999
    BREAKEVEN_SEUIL = 3.0      # +3.0% -> SL monte au breakeven (laisse les gagnants courir)
    TRAIL_ACTIF = 3.5          # +3.5% -> trailing (plus tard = plus de gains)
    TRAIL_PCT = 0.7            # trail 0.7% sous le pic (plus de marge)
    PARTIAL_TP_SEUIL = 999     # DESACTIVE — coupait les gains trop tot
    SCALPING_TIMEFRAME = '1h'  # 1h au lieu de 15m — matche les backtests
else:
    SCALPING_TIMEFRAME = '1h'

# ============================================
# TOUS LES MARCHES (symboles pour Yahoo Finance / Binance)
# ============================================
MARCHES_PAPER = {
    # Crypto (Binance)
    "BTCUSDT": {"nom": "Bitcoin", "marche": "crypto", "source": "binance"},
    "ETHUSDT": {"nom": "Ethereum", "marche": "crypto", "source": "binance"},
    "SOLUSDT": {"nom": "Solana", "marche": "crypto", "source": "binance"},
    "BNBUSDT": {"nom": "BNB", "marche": "crypto", "source": "binance"},
    "XRPUSDT": {"nom": "XRP", "marche": "crypto", "source": "binance"},
    "LDOUSDT": {"nom": "Lido DAO", "marche": "crypto", "source": "binance"},
    "AAVEUSDT": {"nom": "Aave", "marche": "crypto", "source": "binance"},
    "UNIUSDT": {"nom": "Uniswap", "marche": "crypto", "source": "binance"},
    "PENDLEUSDT": {"nom": "Pendle", "marche": "crypto", "source": "binance"},
    "ARBUSDT": {"nom": "Arbitrum", "marche": "crypto", "source": "binance"},
    "DOGEUSDT": {"nom": "Dogecoin", "marche": "crypto", "source": "binance"},
    "AVAXUSDT": {"nom": "Avalanche", "marche": "crypto", "source": "binance"},
    "LINKUSDT": {"nom": "Chainlink", "marche": "crypto", "source": "binance"},
    "OPUSDT": {"nom": "Optimism", "marche": "crypto", "source": "binance"},
    "INJUSDT": {"nom": "Injective", "marche": "crypto", "source": "binance"},
    "NEARUSDT": {"nom": "NEAR Protocol", "marche": "crypto", "source": "binance"},
    # === Nouvelles cryptos haute volatilité (bénéfices énormes) ===
    # AI tokens
    "FETUSDT": {"nom": "Fetch.ai", "marche": "crypto", "source": "binance"},
    "RNDRUSDT": {"nom": "Render", "marche": "crypto", "source": "binance"},
    "OCEANUSDT": {"nom": "Ocean Protocol", "marche": "crypto", "source": "binance"},
    # Layer 1 haute volatilité
    "SUIUSDT": {"nom": "Sui", "marche": "crypto", "source": "binance"},
    "APTUSDT": {"nom": "Aptos", "marche": "crypto", "source": "binance"},
    "SEIUSDT": {"nom": "Sei", "marche": "crypto", "source": "binance"},
    "TIAUSDT": {"nom": "Celestia", "marche": "crypto", "source": "binance"},
    # SUIAUSDT retire (faux symbole, n'existe pas sur Binance)
    # Meme coins (gains énormes possibles)
    # PEPEUSDT retire (prix trop petit 0.000003€, spread 16% sur Revolut X)
    # FLOKIUSDT retire (prix = 0.0000 sur Revolut X)
    "WIFUSDT": {"nom": "dogwifhat", "marche": "crypto", "source": "binance"},
    # DeFi tokens
    "CRVUSDT": {"nom": "Curve DAO", "marche": "crypto", "source": "binance"},
    "COMPUSDT": {"nom": "Compound", "marche": "crypto", "source": "binance"},
    "CAKEUSDT": {"nom": "PancakeSwap", "marche": "crypto", "source": "binance"},
    # Gaming / Metaverse
    "IMXUSDT": {"nom": "Immutable X", "marche": "crypto", "source": "binance"},
    "SANDUSDT": {"nom": "The Sandbox", "marche": "crypto", "source": "binance"},
    "AXSUSDT": {"nom": "Axie Infinity", "marche": "crypto", "source": "binance"},
    # Autres haute volatilité
    "FILUSDT": {"nom": "Filecoin", "marche": "crypto", "source": "binance"},
    "ATOMUSDT": {"nom": "Cosmos", "marche": "crypto", "source": "binance"},
    "DOTUSDT": {"nom": "Polkadot", "marche": "crypto", "source": "binance"},
    # === Nouvelles cryptos haute liquidite (plus de trades possibles) ===
    "ADAUSDT": {"nom": "Cardano", "marche": "crypto", "source": "binance"},
    "TRXUSDT": {"nom": "TRON", "marche": "crypto", "source": "binance"},
    "LTCUSDT": {"nom": "Litecoin", "marche": "crypto", "source": "binance"},
    "SHIBUSDT": {"nom": "Shiba Inu", "marche": "crypto", "source": "binance"},
    "ALGOUSDT": {"nom": "Algorand", "marche": "crypto", "source": "binance"},
    "GRTUSDT": {"nom": "The Graph", "marche": "crypto", "source": "binance"},
    "ICPUSDT": {"nom": "Internet Computer", "marche": "crypto", "source": "binance"},
    "ETCUSDT": {"nom": "Ethereum Classic", "marche": "crypto", "source": "binance"},
    "XLMUSDT": {"nom": "Stellar", "marche": "crypto", "source": "binance"},
    "RUNEUSDT": {"nom": "THORChain", "marche": "crypto", "source": "binance"},
    # MATICUSDT retire (HTTP 400 sur Revolut X, renomme POL sur Revolut)
    # CRYPTO UNIQUEMENT — actions/forex/matieres/indices desactives
}

# === MARCHES "METATRADER" (paper, prix Yahoo) — ajoutes seulement pendant l'essai ===
# TP/SL adaptes a chaque marche: l'or et les indices bougent 3 a 5x moins que la crypto,
# le forex 10x moins. Memes criteres d'entree (biais bougies >= 0.4).
MARCHES_MT_ESSAI = {
    "GC=F":     {"nom": "Or (XAU/USD)",  "marche": "matiere", "source": "yahoo", "tp": 0.8, "sl": 0.3},
    "EURUSD=X": {"nom": "EUR/USD",       "marche": "forex",   "source": "yahoo", "tp": 0.3, "sl": 0.12},
    "GBPUSD=X": {"nom": "GBP/USD",       "marche": "forex",   "source": "yahoo", "tp": 0.35, "sl": 0.15},
    "^GSPC":    {"nom": "S&P 500",       "marche": "indice",  "source": "yahoo", "tp": 0.6, "sl": 0.25},
    "^IXIC":    {"nom": "Nasdaq",        "marche": "indice",  "source": "yahoo", "tp": 0.8, "sl": 0.3},
    "^GDAXI":   {"nom": "DAX",           "marche": "indice",  "source": "yahoo", "tp": 0.6, "sl": 0.25},
}

# ============================================
# STOCKAGE PORTEFEUILLE
# ============================================
# Etat du fichier tel que ce processus l'a lu/ecrit pour la derniere fois. Sert a detecter ce qu'un AUTRE processus
# (chat_naturel : ouvertures auto par l'IA, fermetures manuelles) a ecrit entre notre chargement et notre sauvegarde.
_ETAT_DISQUE = {"liquidites": None}

def _cle_position(p):
    """Identite stable d'une position (meme apres une fermeture partielle qui change montant_eur)."""
    try:
        return (str(p.get("symbole")), round(float(p.get("prix_entree", 0) or 0), 4))
    except Exception:
        return (str(p.get("symbole")), 0.0)

def charger_portefeuille():
    if os.path.exists(FICHIER_PAPER):
        try:
            try:
                import json_sur as _js
                pf = _js.lire(FICHIER_PAPER)  # 31/10 : repare un fichier tronque au lieu de rendre le bot muet
                if not isinstance(pf, dict):
                    raise ValueError("pas un dict")
            except ImportError:
                with open(FICHIER_PAPER, "r") as f:
                    pf = json.load(f)
            # Migration Phase 2: ajoute les champs manquants sur les anciens portefeuilles
            if "pic_capital" not in pf:
                pf["pic_capital"] = pf.get("capital_initial", CAPITAL_INITIAL)
            if "trades_fermes" not in pf:
                pf["trades_fermes"] = []
            # 31/10 : apres une reparation de fichier tronque, les cles de fin peuvent manquer -> valeurs neutres
            for _k, _v in (("total_frais", 0.0), ("historique", []), ("pertes_consecutives", 0), ("dernier_tick", None),
                           ("date_creation", datetime.now().strftime("%Y-%m-%d %H:%M"))):
                if _k not in pf:
                    pf[_k] = _v
                    print(f"  [PORTEFEUILLE] cle '{_k}' absente -> valeur par defaut")
            _ETAT_DISQUE["liquidites"] = float(pf.get("liquidites", 0) or 0)
            return pf
        except Exception as _e:
            print(f"  [PORTEFEUILLE] lecture impossible : {_e}")
    return None

def _fusionner_avec_disque(pf):
    """Reconcilie l'etat en memoire avec ce que chat_naturel a ecrit dans le fichier pendant le tick.

    Sans cette fusion, le tick (charge au debut, sauvegarde a la fin, plusieurs minutes entre les deux) et le check SL
    toutes les 3 s re-ecrivaient leur copie et effacaient toute position ouverte entre-temps par l'IA : le capital
    revenait a 1000 EUR comme si l'ouverture n'avait jamais existe (constate le 19/10 sur ETHUSDT et BTCUSDT)."""
    try:
        with open(FICHIER_PAPER, "r") as f:
            disque = json.load(f)
    except Exception:
        return pf
    if not isinstance(disque, dict):
        return pf
    # 1) Liquidites : on applique le delta cree par les autres processus, quelle que soit leur comptabilite.
    try:
        liq_disque = float(disque.get("liquidites", 0) or 0)
        if _ETAT_DISQUE["liquidites"] is not None:
            delta = liq_disque - _ETAT_DISQUE["liquidites"]
            if abs(delta) >= 0.01:
                pf["liquidites"] = float(pf.get("liquidites", 0) or 0) + delta
                print(f"  [FUSION] liquidites ajustees de {delta:+.2f} EUR (ecriture externe)")
    except Exception:
        pass
    pos_mem = pf.get("positions", []) or []
    pos_disque = disque.get("positions", []) or []
    fermes_mem = (pf.get("trades_fermes") or [])[-100:]
    fermes_disque = (disque.get("trades_fermes") or [])[-100:]
    cles_mem = {_cle_position(p) for p in pos_mem}
    cles_disque = {_cle_position(p) for p in pos_disque}
    cles_fermes_mem = {_cle_position(t) for t in fermes_mem}
    cles_fermes_disque = {_cle_position(t) for t in fermes_disque}
    # 2) Positions ouvertes par un autre processus pendant ce tick -> adoptees (sauf si ce tick vient de les fermer).
    for p in pos_disque:
        k = _cle_position(p)
        if k not in cles_mem and k not in cles_fermes_mem:
            pos_mem.append(p)
            cles_mem.add(k)
            print(f"  [FUSION] position externe adoptee: {p.get('symbole')} {float(p.get('montant_eur', 0) or 0):.0f} EUR ({p.get('source', '?')})")
    # 3) Positions fermees par un autre processus (fermeture manuelle via le chat) -> retirees, trade conserve.
    restantes = []
    for p in pos_mem:
        k = _cle_position(p)
        if k not in cles_disque and k in cles_fermes_disque and k not in cles_fermes_mem:
            for t in fermes_disque:
                if _cle_position(t) == k:
                    pf.setdefault("trades_fermes", []).append(t)
                    break
            print(f"  [FUSION] fermeture externe prise en compte: {p.get('symbole')}")
        else:
            restantes.append(p)
    pf["positions"] = restantes
    return pf

def sauver_portefeuille(pf):
    try:
        pf = _fusionner_avec_disque(pf)
    except Exception as e:
        print(f"  [FUSION] Erreur fusion (sauvegarde directe): {e}")
    try:
        import json_sur as _js
        _js.ecrire(FICHIER_PAPER, pf)  # 31/10 : atomique (tmp + replace), jamais de fichier a moitie ecrit
    except ImportError:
        with open(FICHIER_PAPER, "w") as f:
            json.dump(pf, f, ensure_ascii=False, indent=2)
    _ETAT_DISQUE["liquidites"] = float(pf.get("liquidites", 0) or 0)

def initialiser():
    pf = {
        "capital_initial": CAPITAL_INITIAL,
        "liquidites": CAPITAL_INITIAL,
        "positions": [],
        "historique": [],
        "date_creation": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "dernier_tick": None,
        "total_frais": 0.0,
        "pic_capital": CAPITAL_INITIAL,
        "trades_fermes": []
    }
    sauver_portefeuille(pf)
    print(f"Portefeuille paper trading initialise.")
    print(f"  Capital initial: {CAPITAL_INITIAL} EUR (virtuel)")
    print(f"  Frais par transaction: {FRAIS_TRANSACTION*100}% (aller-retour 0.2%)")
    print(f"  Max positions: {MAX_POSITIONS}")
    print(f"  Intervalle boucle: {INTERVALLE_BOUCLE//60} min (anti-churn)")
    print(f"  Take-profit: +{TAKE_PROFIT_PCT}% | Stop-loss: -{STOP_LOSS_PCT}%")
    print(f"  Sortie par duree: {SORTIE_DUREE_MIN} min SEULEMENT si gain >= {SEUIL_BENEFICE_MIN}%")
    print(f"  Risk par trade: dynamique (Kelly fractionnaire, voir gestion_risque.py)")
    marches = set(m["marche"] for m in MARCHES_PAPER.values())
    print(f"  Marches: {', '.join(marches)}")
    print(f"  Symboles suivis: {len(MARCHES_PAPER)}")

# ============================================
# RECUPERATION PRIX MULTI-SOURCES
# ============================================
def prix_binance(symbole):
    """Prix via Revolut X (API publique, EUR). Remplace Binance."""
    try:
        import prix_revolut as pr
        p = pr.get_prix_revolut(symbole)
        return p if p > 0 else None
    except:
        return None

def prix_yahoo(symbole):
    """Recupere le prix via Yahoo Finance (gratuit, sans cle)."""
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbole}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        data = r.json()
        prix = data["chart"]["result"][0]["meta"]["regularMarketPrice"]
        return float(prix)
    except:
        return None

def prix_perplexity_fallback(symboles_noms):
    """Fallback: demande les prix a Perplexity."""
    if not disponible("perplexity"):
        return {}
    liste = ", ".join(symboles_noms.values())
    prompt = (f"Donne les prix actuels pour: {liste}. "
              f"Format: NOM: prix. Sois precis et concis.")
    try:
        rep, _ = appeler_ia("perplexity", prompt)
        resultats = {}
        for sym, nom in symboles_noms.items():
            # Cherche le prix dans la reponse
            for ligne in rep.split("\n"):
                if nom.lower() in ligne.lower() or sym.lower() in ligne.lower():
                    nombres = re.findall(r"\d+[.,]?\d*", ligne.replace(",", "."))
                    for n in nombres:
                        try:
                            val = float(n)
                            if val > 0:
                                resultats[sym] = val
                                break
                        except:
                            pass
                    if sym in resultats:
                        break
        return resultats
    except:
        return {}

def tous_les_prix():
    """Recupere tous les prix depuis toutes les sources.
    Utilise Binance batch (1 appel pour TOUTES les cryptos) + Revolut X pour les top assets."""
    prix = {}
    prix_par_source = {"binance": [], "yahoo": []}
    for sym, config in MARCHES_PAPER.items():
        prix_par_source[config["source"]].append(sym)

    syms_crypto = prix_par_source["binance"]

    # 1. BATCH COINGECKO: toutes les cryptos en un seul appel (pas de geo-blocage)
    try:
        import prix_revolut as pr
        # KuCoin EN PRIORITE (pas de 429, pas de geo-blocage, EUR direct)
        prix_batch = pr.get_prix_kucoin_batch(syms_crypto, force_fresh=True)
        if prix_batch:
            prix.update(prix_batch)
            print(f"  [KUCOIN-BATCH] {len(prix_batch)}/{len(syms_crypto)} cryptos recuperees")
        else:
            print(f"  [KUCOIN-BATCH] 0 prix - fallback CoinGecko")
            prix_batch = pr.get_prix_coingecko_batch(syms_crypto)
            if prix_batch:
                prix.update(prix_batch)
                print(f"  [COINGECKO-BATCH] {len(prix_batch)} cryptos (fallback)")
            else:
                # Dernier recours: Kraken (remplace Binance depuis le 01/12/2026)
                prix_batch = pr.get_prix_kraken_batch(syms_crypto)
                if prix_batch:
                    prix.update(prix_batch)
                    print(f"  [KRAKEN-BATCH] {len(prix_batch)} cryptos (fallback final)")
    except Exception as e:
        print(f"  [BATCH] Erreur: {e}")

    # 2. REVOLUT X pour les top assets non blacklistes (prix d'entree plus precis)
    top_revolut = ["BTCUSDT", "ETHUSDT"]
    for sym in top_revolut:
        try:
            p = prix_binance(sym)  # = Revolut X
            if p and p > 0:
                prix[sym] = p  # ecrase le prix Binance avec le prix Revolut X
        except Exception:
            pass
        time.sleep(0.3)

    # 3. Yahoo pour les non-crypto (si activé)
    for sym in prix_par_source["yahoo"]:
        p = prix_yahoo(sym)
        if p:
            prix[sym] = p
        time.sleep(0.3)

    manquants = [s for s in MARCHES_PAPER if s not in prix]
    if manquants:
        print(f"  [Info] {len(manquants)} symboles sans prix")

    return prix

# ============================================
# STRATEGIES GAGNANTES (tous marches)
# ============================================
def strategies_gagnantes():
    backtests = charger_backtests()
    return [b for b in backtests if "GAGNANTE" in b.get("verdict","").upper()]

# ============================================
# ANALYSE DES SIGNAUX
# ============================================
def _strategies_detectees(signaux_txt):
    """Liste des strategies dont la condition est VRAIMENT presente dans les lignes d'indicateurs.
    Correctif 27/10 : avant, la premiere regle etait `"MACD" in s`, et comme indicateurs.py ecrit toujours une
    ligne MACD (y compris "MACD: neutre"), TOUT signal technique etait baptise macd_cross (strategie retiree)
    -> tout etait bloque par la liste noire, et rsi_oversold / pattern_reversal / volume_spike n'avaient plus
    jamais la parole (dernier trade 28/09). Ici on ne retient que les conditions reelles, dans l'ordre des
    strategies prouvees en premier."""
    sig = [str(s) for s in (signaux_txt or [])]
    low = [s.lower() for s in sig]
    found = []
    if any("survente" in s and s.startswith("rsi") for s in low):
        found.append("rsi_oversold")
    if any(s.startswith("bougie") for s in low):
        found.append("pattern_reversal")
    if any(s.startswith("volume") for s in low):
        found.append("volume_spike")
    if any("bande basse" in s or "sous bande" in s for s in low):
        found.append("bollinger_bounce")
    if any(s.startswith("divergence") for s in low):
        found.append("divergence_rsi")
    if any(s.startswith("macd") and "croisement haussier" in s for s in low):
        found.append("macd_cross")
    if any(s.startswith("vwap") and "bullish" in s for s in low):
        found.append("vwap_bounce")
    if any(s.startswith("momentum:") for s in low):
        found.append("momentum")
    if any(s.startswith("breakout") or s.startswith("squeeze") for s in low):
        found.append("breakout")
    if any(s.startswith("sma") and "haussiere" in s for s in low):
        found.append("sma_trend")
    return found or ["technique"]


def _nommer_strategie_technique(signaux_txt):
    """Nom de strategie d'un signal technique : la premiere strategie detectee QUI A LE DROIT d'ouvrir
    (registre), sinon la premiere detectee. Le registre juge ensuite cette strategie sur ses propres trades."""
    found = _strategies_detectees(signaux_txt)
    try:
        import registre_strategies as _rs
        for s in found:
            if _rs.a_le_droit(s) and _rs.autorisee(s)[0]:
                return s
    except Exception:
        pass
    return found[0]


def analyser_signaux_techniques(prix_actuels):
    """Analyse TOUS les marches avec les VRAIS indicateurs techniques (pas l'IA).
    Crypto (Binance) + Forex/Actions/Indices/Matieres (Yahoo Finance)."""
    if not INDICATEURS_DISPONIBLES:
        return []
    signaux = []
    # Top cryptos: ne trader que les 10 meilleurs selon l'apprentissage
    _top_cryptos = None
    try:
        _tc = json.load(open(os.path.join(DOSSIER, "top_cryptos.json")))
        _top_cryptos = set(_tc.get("top", []))
    except Exception:
        pass  # pas de fichier -> trade tous les actifs
    # Analyse tous les marches disposes dans MARCHES_PAPER (crypto ET non-crypto)
    for sym, config in MARCHES_PAPER.items():
        if sym not in prix_actuels:
            continue
        if config.get("univers") == "kraken":
            continue  # univers Kraken (11/12/2026) : regardee par hausse_hebdo seulement, pas par ce balayage
        # Filtre top cryptos: skip les cryptos hors top 10
        if _top_cryptos and config.get("marche") == "crypto" and sym not in _top_cryptos:
            continue
        print(f"    Indicateurs {config['nom']}...", end=" ", flush=True)
        try:
            analyse = analyser_actif(sym, SCALPING_TIMEFRAME)
            if not analyse:
                # Etoiles filantes: si les indicateurs echouent, utiliser le score du scanner
                if config.get("etoile", False):
                    _etoile_score = config.get("score_conviction", 5)
                    _etoile_change = config.get("change_24h", 0)
                    print(f"ETOILE (score scanner {_etoile_score}/10, +{_etoile_change:.1f}% 24h)")
                    signaux.append({
                        "symbole": sym,
                        "prix_entree": prix_actuels[sym],
                        "nom": config["nom"],
                        "marche": config["marche"],
                        "etoile": True,
                        "source": "scanner_etoile",
                        "strategie": "momentum",
                        "score": max(1, _etoile_score),
                        "raison": f"etoile filante +{_etoile_change:.1f}% 24h (score scanner {_etoile_score}/10)",
                    })
                    continue
                print("echec")
                continue
            verdict = analyse["verdict"]
            score = analyse["score"]
            print(f"{verdict} (score {score:+d})")
            # Signal d'achat si score >= 1 (seuil bas pour plus de trades)
            # Les 14 couches d'intelligence filtrent ensuite la qualite
            if score >= 1:
                signaux.append({
                    "symbole": sym,
                    "prix_entree": prix_actuels[sym],
                    "nom": config["nom"],
                    "marche": config["marche"],
                    "etoile": config.get("etoile", False),
                    "source": "indicateurs",
                    "strategie": _nommer_strategie_technique(analyse.get("signaux", [])),
                    "score": score,
                    "raison": "; ".join(analyse["signaux"][:2])
                })
        except Exception as e:
            print(f"erreur: {e}")
        time.sleep(0.3)
    return signaux

def analyser_signaux_tendance(prix_actuels):
    """STRATEGIES DE TENDANCE (07/11/2026, droit d'ouvrir accorde par l'utilisateur) : cassure Donchian 20 (bougies 4 h,
    volume, EMA 84 j) et momentum 20/90 j au-dessus de la SMA 200 (TSMOM). Evaluees a CHAQUE cycle, independamment des
    indicateurs 1 h ; elles sautent les couches concues pour le retour a la moyenne (trader_pro, maitres, TradingView,
    news), comme le professeur virtuel, puis passent le registre (probation : 1 position max chacune), le stop ATR,
    la porte (chaleur, cadence, casier, regime, liquidite, flux, meta ; fenetres et CUSUM mesures sans bloquer) et la
    protection du capital. TENDANCE=0 dans .env pour couper. Voir strategies_tendance.py."""
    signaux = []
    try:
        import strategies_tendance as _st
        if not _st.actif():
            return []
    except Exception as e:
        print(f"    Strategies de tendance indisponibles: {e}")
        return []
    _top_cryptos = None
    try:
        _tc = json.load(open(os.path.join(DOSSIER, "top_cryptos.json")))
        _top_cryptos = set(_tc.get("top", []))
    except Exception:
        pass
    for sym, config in MARCHES_PAPER.items():
        if sym not in prix_actuels or config.get("marche", "crypto") != "crypto":
            continue
        if _top_cryptos and sym not in _top_cryptos:
            continue
        try:
            for _sig_t in _st.signaux(sym, prix_actuels[sym], nom=config.get("nom"), marche="crypto"):
                _sig_t["etoile"] = config.get("etoile", False)
                print(f"    [TENDANCE] {config.get('nom', sym)}: {_sig_t['strategie']} — {_sig_t['raison'][:110]}")
                signaux.append(_sig_t)
        except Exception as _e_t:
            print(f"    [TENDANCE] {sym}: erreur {str(_e_t)[:80]}")
        time.sleep(0.2)
    if not signaux:
        print("    [TENDANCE] aucune cassure Donchian ni retournement de momentum")
    return signaux

def _saute_couches(sig):
    """Signaux qui sautent les couches de retour a la moyenne (apprentissage, trader_pro, maitres, intel, TradingView,
    news) : le professeur virtuel (strategies deja backtestees) et les strategies de tendance (cassure/momentum : un RSI
    « surachat » y est normal, ces couches les refuseraient systematiquement). Le registre, la porte et la protection
    du capital s'appliquent a tous."""
    return (sig.get("source") or "") in ("professeur_virtuel", "tendance")

def analyser_signaux_ia(prix_actuels):
    """Fallback: analyse via IA pour les marches non-crypto (actions, forex, etc.)."""
    gagnantes = strategies_gagnantes()
    if not gagnantes:
        return []
    # Garde seulement les marches non-crypto (crypto = indicateurs)
    prix_non_crypto = {s: p for s, p in prix_actuels.items()
                       if MARCHES_PAPER.get(s, {}).get("marche") != "crypto"}
    if not prix_non_crypto:
        return []
    prix_texte = "\n".join(f"- {MARCHES_PAPER.get(s,{}).get('nom',s)} ({s}): {p:.2f}"
                          for s,p in prix_non_crypto.items())
    strat_texte = "\n".join(f"--- Strategie {i+1} [{g.get('marche','?')}] ---\n{g.get('strategie_contenu','')[:300]}"
                            for i,g in enumerate(gagnantes[:4]))
    prompt = (
        f"Tu es un moteur de trading. Analyse les prix avec les strategies gagnantes.\n\n"
        f"PRIX ACTUELS:\n{prix_texte}\n\n"
        f"STRATEGIES GAGNANTES:\n{strat_texte}\n\n"
        f"Pour chaque actif, dis si un signal d'ACHAT se declenche maintenant.\n"
        f"Format: ACHAT: [nom] | RAISON: [10 mots]\n"
        f"Si aucun signal: AUCUN SIGNAL\n"
        f"Sois precis, ne force pas un trade."
    )
    # mots-cles communs aux 2 chemins (mono-modele et consensus)
    mots_cles = {}
    for sym, config in MARCHES_PAPER.items():
        mots = [config["nom"].lower()]
        if "Apple" in config["nom"]: mots += ["aapl", "apple"]
        if "Tesla" in config["nom"]: mots += ["tsla", "tesla"]
        if "Nvidia" in config["nom"]: mots += ["nvda", "nvidia"]
        if "Microsoft" in config["nom"]: mots += ["msft", "microsoft"]
        if "Or" in config["nom"]: mots += ["or", "gold", "xau"]
        if "Petrole" in config["nom"]: mots += ["petrole", "brent", "oil"]
        if "S&P" in config["nom"]: mots += ["s&p", "sp500"]
        if "Nasdaq" in config["nom"]: mots += ["nasdaq"]
        if "DAX" in config["nom"]: mots += ["dax"]
        if "CAC" in config["nom"]: mots += ["cac 40", "cac40"]
        mots_cles[sym] = mots

    def _vers_signaux(achat_names, raison="signal IA (consensus)"):
        signaux = []
        for nom in achat_names:
            nom_lower = (nom or "").lower()
            symbole_trouve = None
            for sym, mots in mots_cles.items():
                if any(mot in nom_lower for mot in mots):
                    symbole_trouve = sym
                    break
            if not symbole_trouve or symbole_trouve not in prix_actuels:
                continue
            signaux.append({
                "symbole": symbole_trouve,
                "prix_entree": prix_actuels[symbole_trouve],
                "nom": MARCHES_PAPER[symbole_trouve]["nom"],
                "marche": MARCHES_PAPER[symbole_trouve]["marche"],
                "source": "ia",
                "strategie": "ia",
                "score": 0,
                "raison": raison
            })
        return signaux

    def _mono():
        # Chemin mono-modele d'origine (CONSENSUS_IA=0) — inchangé
        ia = "claude" if disponible("claude") else ("gemini" if disponible("gemini") else None)
        if not ia:
            return []
        rep, _ = appeler_ia(ia, prompt)
        if rep.startswith("[Erreur") or "AUCUN SIGNAL" in rep.upper()[:30]:
            return []
        signaux = []
        for ligne in rep.split("\n"):
            if "ACHAT" not in ligne.upper():
                continue
            ligne_lower = ligne.lower()
            symbole_trouve = None
            for sym, mots in mots_cles.items():
                if any(mot in ligne_lower for mot in mots):
                    symbole_trouve = sym
                    break
            if not symbole_trouve or symbole_trouve not in prix_actuels:
                continue
            signaux.append({
                "symbole": symbole_trouve,
                "prix_entree": prix_actuels[symbole_trouve],
                "nom": MARCHES_PAPER[symbole_trouve]["nom"],
                "marche": MARCHES_PAPER[symbole_trouve]["marche"],
                "source": "ia",
                "strategie": "ia",
                "score": 0,
                "raison": "signal IA"
            })
        return signaux

    try:
        if os.getenv("CONSENSUS_IA", "0") == "1":
            # Consensus multi-modeles: actif retenu si >= quorum modeles l'ont flague ACHAT.
            # Fail-open: si < quorum modeles repondent (achats is None) -> chemin mono.
            try:
                from consensus_ia import consensus_achats
                achats, _meta = consensus_achats(prompt)
                signaux = _vers_signaux(achats) if achats is not None else _mono()
            except Exception:
                signaux = _mono()
        else:
            signaux = _mono()
        # Dedoublonne
        vus = set()
        uniques = []
        for s in signaux:
            if s["symbole"] not in vus:
                uniques.append(s)
                vus.add(s["symbole"])
        return uniques
    except:
        return []

# ============================================
# EXECUTION DES TRADES
# ============================================
# ============================================
# PLUGINS (méta-évolution autonome): modules auto-chargés depuis plugins/
# L'agent dépose des modules validés -> intégration automatique sans toucher
# au code core. Hooks: hook_entree (veto) + hook_sizing (ajuste taille).
# Toggle: PLUGINS_ACTIVE=0. Hooks wrappés try/except (safe).
_plugins_charges = []
_plugins_sig = None
def _charger_plugins():
    """Charge les modules de plugins/. Recharge si le set change (actif SANS restart)."""
    global _plugins_charges, _plugins_sig
    if os.getenv("PLUGINS_ACTIVE", "1") == "0":  # désactivé
        return
    pdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plugins")
    if not os.path.isdir(pdir):
        return
    import importlib.util
    _parent = os.path.dirname(pdir)
    if _parent not in sys.path:
        sys.path.insert(0, _parent)
    try:
        fichiers = sorted(f for f in os.listdir(pdir) if f.endswith(".py") and not f.startswith("_"))
        sig = tuple((f, os.path.getmtime(os.path.join(pdir, f))) for f in fichiers)
    except Exception:
        return
    if _plugins_sig == sig and _plugins_charges:
        return  # inchangé
    _plugins_sig = sig
    _plugins_charges = []
    for fn in fichiers:
        try:
            spec = importlib.util.spec_from_file_location("plugin_" + fn[:-3],
                                                          os.path.join(pdir, fn))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _plugins_charges.append((fn, mod))
            print(f"  [PLUGIN] {fn} chargé")
        except Exception as _e:
            print(f"  [PLUGIN] {fn} erreur chargement: {_e}")


def _niveau_performance(pf):
    """Niveau de confiance global basé sur la performance RÉALISÉE du portefeuille.
    Chaque palier de +5% de PnL ajoute +0.5 aux multiplicateurs de conviction.
    Auto-protectif: si le PnL redescend sous un palier, le bonus est retiré."""
    try:
        cap = pf.get("capital_initial", 1000)
        liq = pf.get("liquidites", 0)
        pos = pf.get("positions", [])
        val = liq + sum(p.get("quantite", 0) * p.get("prix_actuel", p.get("prix_entree", 0)) for p in pos)
        pnl_pct = (val / cap - 1) * 100 if cap else 0
        niveau = max(0, int(round(pnl_pct, 4) // 5))   # 0-4.99%->0, 5-9.99%->1, 10-14.99%->2...
        bonus = niveau * 0.5
        return niveau, bonus, pnl_pct
    except Exception:
        return 0, 0.0, 0.0


def _conviction_mult(signal, cs):
    """Multiplicateur de conviction basé sur la performance LIVE de la stratégie.
    x1.5 éprouvé (>=5t, >=70% win, pnl>0) | x1.25 solide (>=3t, >=60%, pnl>0)
    x0.5 faible (>=3t, pnl<0) | x1.0 neuf/neutre."""
    _sym = signal.get("symbole", "")
    _nom = signal.get("nom", signal.get("strategie", ""))
    _entry = cs.get(_sym) or cs.get(_sym.upper()) or cs.get(_sym.lower()) or {}
    for _s in _entry.get("strategies", []):
        if _s.get("strategie", "") == _nom:
            _n = _s.get("live_n", 0); _wr = _s.get("live_wr", 0); _pnl = _s.get("live_pnl", 0)
            if _n >= 8 and _wr >= 75 and _pnl > 0:
                return 3.0, f"élite ({_n}t {_wr:.0f}% +{_pnl:.2f}€)"
            if _n >= 5 and _wr >= 70 and _pnl > 0:
                return 2.5, f"éprouvé ({_n}t {_wr:.0f}% +{_pnl:.2f}€)"
            if _n >= 3 and _wr >= 60 and _pnl > 0:
                return 1.75, f"solide ({_n}t {_wr:.0f}% +{_pnl:.2f}€)"
            if _n >= 3 and _pnl < 0:
                return 0.5, f"faible ({_n}t {_wr:.0f}% {_pnl:+.2f}€)"
            return 1.0, f"neutre (n={_n})"
    return 1.0, "nouveau"


def _entree_bloquee_weekend(signal, maintenant=None):
    """True si lentree est bloquee pour eviter le gap week-end (non-crypto, ven->week-end).
    Le forex/indices/matieres ferment le week-end -> gap possible a la reouverture
    qui peut overshooter le SL (cf. Or tenu 68h, -1.92EUR). Crypto 24/7 = non concerne."""
    if signal.get("marche") == "crypto":
        return False
    maintenant = maintenant or datetime.now()
    _jour = maintenant.weekday()  # 0=lun ... 4=ven, 5=sam, 6=dim
    return _jour == 4 or _jour >= 5

# ============================================
# SOUS-AGENTS DE TRADING (validation pre-ouverture)
# ============================================
# Chaque sous-agent verifie un aspect different avant l'ouverture d'un trade.
# Un VETO d'un seul agent bloque le trade. Les WARN reduisent le score.

SOUS_AGENTS_TRADE = {
    "risque": {"emoji": "🛡️", "nom": "Agent Risque"},
    "sentiment": {"emoji": "🎭", "nom": "Agent Sentiment"},
    "volatilite": {"emoji": "📊", "nom": "Agent Volatilite"},
    "timing": {"emoji": "⏰", "nom": "Agent Timing"},
    "correlation": {"emoji": "🔗", "nom": "Agent Correlation"},
}

def _sous_agent_risque(pf, signal, prix_actuel):
    """Agent Risque: verifie drawdown, exposition, liquidite, max trades.
    Returns: (ok, score_mod, raison)
    """
    capital = pf.get("liquidites", 0) + sum(p.get("montant_eur", 0) for p in pf.get("positions", []))
    capital_initial = pf.get("capital_initial", 1000)
    drawdown_pct = (capital_initial - capital) / capital_initial * 100 if capital_initial > 0 else 0
    # VETO: drawdown > 5%
    if drawdown_pct > 5:
        return False, 0, f"Drawdown {drawdown_pct:.1f}% > 5% — stop trading"
    # VETO: liquidite insuffisante
    if pf.get("liquidites", 0) < LIQUIDITE_MIN:
        return False, 0, f"Liquidite {pf['liquidites']:.0f}EUR < {LIQUIDITE_MIN:.0f}EUR minimum"
    # WARN: drawdown > 3% (mode defensif)
    if drawdown_pct > 3:
        return True, -1, f"Drawdown {drawdown_pct:.1f}% — mode defensif (-1 score)"
    # WARN: beaucoup de positions ouvertes
    nb_pos = len(pf.get("positions", []))
    if nb_pos >= MAX_POSITIONS - 1:
        return True, -0.5, f"{nb_pos} positions ouvertes — exposition elevee (-0.5)"
    # WARN: max trades par jour atteint
    trades_aujourdhui = [t for t in pf.get("trades_fermes", []) if t.get("date", "").startswith(datetime.now().strftime("%Y-%m-%d"))]
    if len(trades_aujourdhui) >= MAX_TRADES_PAR_JOUR - 2:
        return True, -0.5, f"{len(trades_aujourdhui)} trades aujourd'hui — proche limite (-0.5)"
    # APPROVE
    return True, 0, f"Risque OK (drawdown {drawdown_pct:.1f}%, liquidite {pf['liquidites']:.0f}EUR)"

def _sous_agent_sentiment(pf, signal, prix_actuel):
    """Agent Sentiment: verifie le Fear & Greed et le regime de marche.
    Returns: (ok, score_mod, raison)
    """
    try:
        from sentiment_marche import get_fear_greed
        fg = get_fear_greed()
    except Exception:
        return True, 0, "Sentiment indisponible — approve par defaut"
    # VETO: Extreme Greed + score faible = bulle, ne pas acheter
    score = signal.get("score", 0)
    if fg > 80 and score < 2:
        return False, 0, f"Extreme Greed ({fg}/100) + score faible — bulle, veto"
    # WARN: Greed fort
    if fg > 70:
        return True, -1, f"Greed ({fg}/100) — euphorie, prudence (-1)"
    # WARN: Extreme Greed meme avec bon score
    if fg > 75:
        return True, -1.5, f"Extreme Greed ({fg}/100) — tres euphorique (-1.5)"
    # APPROVE: Fear = bonne opportunite d'achat
    if fg < 35:
        return True, 0.5, f"Fear ({fg}/100) — bonne opportunite d'achat (+0.5)"
    # APPROVE
    return True, 0, f"Sentiment neutre ({fg}/100)"

def _sous_agent_volatilite(pf, signal, prix_actuel):
    """Agent Volatilite: verifie l'ATR et la volatilite de la crypto.
    Returns: (ok, score_mod, raison)
    """
    symbole = signal.get("symbole", "")
    try:
        from indicateurs import historique_ohlcv
        bougies = historique_ohlcv(symbole, "1h", 24)
        if not bougies or len(bougies) < 20:
            return True, 0, "Volatilite: donnees insuffisantes — approve"
        # Calcule l'ATR simple (amplitude moyenne des 20 dernieres bougies)
        amplitudes = []
        for b in bougies[-20:]:
            if b.get("haut") and b.get("bas") and b.get("cloture", 0) > 0:
                amp = (b["haut"] - b["bas"]) / b["cloture"] * 100
                amplitudes.append(amp)
        if not amplitudes:
            return True, 0, "Volatilite: pas d'amplitude — approve"
        atr_pct = sum(amplitudes) / len(amplitudes)
        # VETO: volatilite extreme (> 8% par bougie 1h) = trop risque
        if atr_pct > 8:
            return False, 0, f"ATR {atr_pct:.1f}% > 8% — volatilite extreme, veto"
        # WARN: volatilite elevee (> 5%)
        if atr_pct > 5:
            return True, -0.5, f"ATR {atr_pct:.1f}% — volatilite elevee (-0.5)"
        # APPROVE: volatilite saine (1-5%)
        if 1 <= atr_pct <= 5:
            return True, 0, f"ATR {atr_pct:.1f}% — volatilite saine"
        # WARN: volatilite tres faible (< 1%) = pas de mouvement
        if atr_pct < 1:
            return True, -0.3, f"ATR {atr_pct:.1f}% — volatilite faible, peu de mouvement (-0.3)"
        return True, 0, f"ATR {atr_pct:.1f}%"
    except Exception:
        return True, 0, "Volatilite: erreur — approve par defaut"

def _sous_agent_timing(pf, signal, prix_actuel):
    """Agent Timing: verifie l'heure, le jour, les sessions de marche.
    Returns: (ok, score_mod, raison)
    """
    maintenant = datetime.utcnow()
    heure_utc = maintenant.hour
    jour = maintenant.weekday()  # 0=lun ... 6=dim
    # VETO: heures bloquees (0% WR historique)
    for h_debut, h_fin in HEURES_FAIBLE_LIQUIDITE:
        if h_debut <= heure_utc < h_fin:
            return False, 0, f"Heure faible liquidite ({heure_utc}h UTC) — bloque"
    # VETO: dimanche (marche crypto le moins liquide)
    if jour == 6 and heure_utc < 8:
        return False, 0, "Dimanche matin UTC — marche le moins liquide"
    # WARN: weekend
    if jour >= 5:
        return True, -0.5, "Weekend — liquidite reduite (-0.5)"
    # APPROVE: heures de fort volume
    for h_debut, h_fin in HEURES_FORT_VOLUME:
        if h_debut <= heure_utc < h_fin:
            return True, 0.5, f"Heure fort volume ({heure_utc}h UTC) (+0.5)"
    # APPROVE
    return True, 0, f"Timing neutre ({heure_utc}h UTC)"

def _sous_agent_correlation(pf, signal, prix_actuel):
    """Agent Correlation: verifie la correlation avec les positions existantes.
    Returns: (ok, score_mod, raison)
    """
    symbole = signal.get("symbole", "")
    positions = pf.get("positions", [])
    if not positions:
        return True, 0, "Aucune position ouverte — pas de correlation"
    # VETO: deja une position sur le meme actif
    for p in positions:
        if p.get("symbole") == symbole:
            return False, 0, f"Position deja ouverte sur {symbole} — veto"
    # WARN: plus de 3 positions sur des cryptos similaires
    nb_crypto = sum(1 for p in positions if p.get("marche") == "crypto")
    if nb_crypto >= 3 and signal.get("marche") == "crypto":
        return True, -0.5, f"{nb_crypto} positions crypto — concentration elevee (-0.5)"
    # WARN: 2 positions sur le meme actif (multi-entree)
    nb_meme = sum(1 for p in positions if p.get("symbole") == symbole)
    if nb_meme >= 1:
        return True, -1, f"Multi-entree sur {symbole} — risque concentration (-1)"
    # APPROVE
    return True, 0, f"Correlation OK ({len(positions)} positions ouvertes)"

def _valider_sous_agents_trade(pf, signal, prix_actuel):
    """Appelle tous les sous-agents de trading pour valider un signal.

    Returns: (ok, score_mod_total, raisons)
        - ok=False si un seul agent met un VETO
        - score_mod_total: somme des modifications de score
        - raisons: liste des verdicts de chaque agent
    """
    agents = [
        ("risque", _sous_agent_risque),
        ("sentiment", _sous_agent_sentiment),
        ("volatilite", _sous_agent_volatilite),
        ("timing", _sous_agent_timing),
        ("correlation", _sous_agent_correlation),
    ]
    score_mod_total = 0
    raisons = []
    vetos = []
    warns = []
    for nom_agent, func in agents:
        try:
            ok, score_mod, raison = func(pf, signal, prix_actuel)
        except Exception as e:
            ok, score_mod, raison = True, 0, f"Erreur {nom_agent}: {e} — approve"
        info = SOUS_AGENTS_TRADE.get(nom_agent, {})
        emoji = info.get("emoji", "")
        nom_complet = info.get("nom", nom_agent)
        if not ok:
            vetos.append(f"{emoji} {nom_complet}: VETO — {raison}")
            raisons.append(f"{emoji} {nom_complet}: VETO — {raison}")
        elif score_mod < 0:
            warns.append(f"{emoji} {nom_complet}: {raison}")
            raisons.append(f"{emoji} {nom_complet}: WARN — {raison}")
            score_mod_total += score_mod
        else:
            raisons.append(f"{emoji} {nom_complet}: OK — {raison}")
            score_mod_total += score_mod
    if vetos:
        for v in vetos:
            print(f"  {v}")
        return False, 0, raisons
    if warns:
        for w in warns:
            print(f"  {w}")
    return True, score_mod_total, raisons

def _entonnoir_appliquer(couche, avant, apres, prix):
    """Couche qui filtre une liste de signaux : les signaux tues sont enregistres (entonnoir.py) ; si la couche est
    desarmee (mesuree nuisible), ils continuent."""
    try:
        import entonnoir as _en
        return _en.appliquer(couche, avant, apres, prix)
    except Exception:
        return apres


def _veto(couche, signal, prix_actuel, msg):
    """Veto mesure (entonnoir.py, 11/11/2026) : affiche msg, enregistre le candidat tue pour le juger 8 h apres, et renvoie
    True s'il faut vraiment bloquer (couche armee) ou False si la couche est desarmee car mesuree nuisible."""
    try:
        import entonnoir as _en
        return _en.veto(couche, signal, prix_actuel, msg=msg)
    except Exception:
        print(msg)
        return True


def ouvrir_position(pf, signal, prix_actuel):
    # PROTECTION: bloquer si prix invalide (0 ou None)
    if not prix_actuel or prix_actuel <= 0:
        print(f"  [BLOCAGE] Prix invalide ({prix_actuel}) pour {signal.get('symbole','?')} - trade bloque")
        return False
    # COOLDOWN APRES TOUTE FERMETURE: ne pas rouvrir une crypto qui vient d'etre fermee
    try:
        _sym = signal.get('symbole','')
        _trades = pf.get('trades_fermes', [])
        _maint = datetime.now()
        for _t in reversed(_trades[-10:]):
            if _t.get('symbole') != _sym:
                continue
            _date_str = _t.get('date_fermeture', '') or _t.get('date', '')
            if not _date_str:
                continue
            for _fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
                try:
                    _dt = datetime.strptime(_date_str[:19] if len(_date_str) >= 19 else _date_str, _fmt)
                    break
                except ValueError:
                    _dt = None
            if _dt is None:
                continue
            _min_ecoule = (_maint - _dt).total_seconds() / 60
            _gain = _t.get('gain_eur', 0)
            _raison = _t.get('raison', '')
            # Cooldown apres perte (SL): 90 min
            if _gain < 0 and 'SL' in _raison and _min_ecoule < 90:
                if _veto("cooldown_sl", signal, prix_actuel, f"  [COOLDOWN-SL] {signal.get('nom',_sym)}: SL il y a {_min_ecoule:.0f}min — cooldown 90min"):
                    return False
            # Cooldown apres TOUTE fermeture (gain ou perte): 30 min minimum
            elif _min_ecoule < 30:
                if _veto("cooldown", signal, prix_actuel, f"  [COOLDOWN] {signal.get('nom',_sym)}: ferme il y a {_min_ecoule:.0f}min — cooldown 30min"):
                    return False
            break
    except Exception:
        pass
    # FILTRE VOLATILITE: si ATR trop élevé, ne pas entrer (anti-crash)
    try:
        from indicateurs import historique_ohlcv
        _bougies_vol = historique_ohlcv(signal.get('symbole',''), '1hour', 20)
        if _bougies_vol and len(_bougies_vol) >= 15:
            _trs = []
            for i in range(1, len(_bougies_vol)):
                _h = _bougies_vol[i]['haut']
                _l = _bougies_vol[i]['bas']
                _c_prev = _bougies_vol[i-1]['cloture']
                _tr = max(_h - _l, abs(_h - _c_prev), abs(_l - _c_prev))
                _trs.append(_tr)
            if _trs:
                _atr = sum(_trs) / len(_trs)
                _atr_pct = (_atr / prix_actuel) * 100
                # Si ATR > 3%, la volatilité est trop élevée — risque de SL immédiat
                if _atr_pct > 2.5:
                    if _veto("volatilite", signal, prix_actuel, f"  [VOLATILITE] {signal.get('nom', signal.get('symbole','?'))}: ATR {_atr_pct:.1f}% > 2.5% — trop volatile, skip"):
                        return False
    except Exception:
        pass
    # ANTI FLASH-CRASH: bloquer les nouveaux trades si circuit breaker actif
    try:
        import flash_crash as fc
        if fc.circuit_breaker_actif():
            _niveau = fc.get_niveau_protection()
            print(f"  [FLASH] Circuit breaker actif (niveau {_niveau}) - trade bloque")
            return False
    except Exception:
        pass
    if len(pf["positions"]) >= MAX_POSITIONS and not _places_hebdo(signal):
        return False  # places hausse_hebdo (25/12/2026) : cette strategie est limitee par ses places (registre et porte)
    # PLANCHER LIQUIDITE: garde au moins 200 EUR de liquidites
    if pf["liquidites"] < LIQUIDITE_MIN:
        print(f"  [LIQUIDITE] {pf['liquidites']:.2f} EUR < {LIQUIDITE_MIN} EUR minimum -> skip nouveau trade")
        return False
    # BLACKLIST: SEULE ia_autonome autorisee (86.8% WR, +21.66EUR historique).
    # Toutes les strategies professeurs perdent de l'argent (-32EUR combine).
    _strat_blacklist = ["momentum", "pattern_reversal", "vwap_bounce", "breakout", "sma_trend", "consensus_patterns", "consensus_tendance", "rsi_oversold", "macd_cross", "bollinger_bounce", "volume_spike", "divergence_rsi", "peak_fader", "consensus_reversion", "technique", "professeur_virtuel", "scanner_etoile"]
    _strat_signal = (signal.get("strategie", "") or "").lower()
    _source_signal = (signal.get("source", "") or "").lower()
    # Droits d'ouverture: ia_autonome par defaut + strategies auxquelles l'utilisateur a rendu le droit
    # (python3 registre_strategies.py droit <strategie> on). Le registre peut toujours la retirer si elle redevient perdante.
    _droit_registre = False
    try:
        import registre_strategies as _rs0
        _droit_registre = _strat_signal in {x.lower() for x in _rs0.droits_supplementaires()}
    except Exception:
        pass
    if not _droit_registre:
        for _bl in _strat_blacklist:
            if _bl in _strat_signal:
                print(f"  [BLACKLIST] {signal.get('nom', signal.get('symbole','?'))}: strategie '{_bl}' bloquee (ia_autonome seulement)")
                return False
        if _strat_signal and _strat_signal != "ia_autonome" and "ia_chat" not in _source_signal and "autonome" not in _strat_signal:
            print(f"  [BLACKLIST] {signal.get('nom', signal.get('symbole','?'))}: strategie '{_strat_signal}' bloquee (ia_autonome seulement)")
            return False
    else:
        print(f"  [REGISTRE] {signal.get('nom', signal.get('symbole','?'))}: strategie '{_strat_signal}' autorisee a ouvrir (droit accorde)")
    # CASIER MESURE (remplace les listes noires fixes LDO/ADA/DOT/PEPE/AVAX/BNB et "lundi interdit" de septembre) :
    # une crypto ou un jour n'est interdit que s'il est perdant AVEC CONFIANCE (>= 15 trades, borne haute 90 % < 0),
    # et il ressort du casier des que ce n'est plus le cas. Voir `python3 registre_strategies.py casier`.
    try:
        import registre_strategies as _rs_casier
        _sym_signal = signal.get("symbole", "").upper()
        _ban, _why = _rs_casier.crypto_interdite(_sym_signal)
        if _ban:
            print(f"  [CASIER] {_sym_signal}: crypto perdante avec confiance -> bloquee ({_why})")
            return False
        _ban, _why = _rs_casier.jour_interdit()
        if _ban:
            print(f"  [CASIER] jour perdant avec confiance -> skip ({_why})")
            return False
    except Exception as _e:
        print(f"  [CASIER] indisponible ({_e}) -> pas de blocage")
    # MULTI-ENTREES: autorise plusieurs positions sur le meme actif SI en hausse
    # Si la position existante est en perte, on bloque (on n'average pas down)
    # Si la position existante est en gain, on autorise (on pyramide sur la hausse)
    if os.getenv("ANTI_CORR", "1") != "0":
        try:
            _sym = signal["symbole"]
            _sig_strat = signal.get("strategie") or signal.get("source") or ""
            _maint = datetime.now()
            _FEN_MEME_STRAT = 120  # meme strategie sur meme actif: bloque 2h (anti-pyramiding correle)
            for _p in pf["positions"]:
                if _p["symbole"] != _sym:
                    continue
                try:
                    _dt = datetime.strptime(_p.get("date_ouverture",""), "%Y-%m-%d %H:%M")
                    _age = (_maint - _dt).total_seconds() / 60
                    _meme_strat = bool(_sig_strat) and _p.get("strategie","") == _sig_strat
                    _fen = _FEN_MEME_STRAT if _meme_strat else FENETRE_CORRELATION_MIN
                    # Si la position existante est en GAIN: autorise le rachat (pyramiding sur hausse)
                    _var_existante = ((prix_actuel - _p["prix_entree"]) / _p["prix_entree"] * 100) if _p["prix_entree"] > 0 else 0
                    if _var_existante > 0.3:
                        # Position en gain > 0.3%: autorise multi-entree
                        print(f"  [MULTI] {signal.get('nom',_sym)}: position existante +{_var_existante:.1f}% -> multi-entree autorisee")
                        continue
                    # Position en perte ou plate: bloque si fenetre pas ecoulee
                    if _age <= _fen:
                        if _veto("anti_corr", signal, prix_actuel, f"  [ANTI-CORR] {signal.get('nom',_sym)}: actif en perte ({_var_existante:+.1f}%) -> entree bloquee"):
                            return False
                except Exception:
                    pass
        except Exception:
            pass
    # ANTI-GAP WEEK-END: bloque les entrees non-crypto le vendredi + week-end.
    # Ces marches ferment le week-end -> un gap a la reouverture peut overshooter
    # le SL (cf. Or tenu 68h, -1.92EUR). L exit stack (stale 3h) ferme les positions
    # lun-jeudi avant le week-end, mais une entree vendredi n a pas le temps.
    if os.getenv("ANTI_GAP_WEEKEND", "1") != "0":
        try:
            if _entree_bloquee_weekend(signal):
                print(f"  [ANTI-GAP] {signal.get('nom',signal.get('symbole','?'))} ({signal.get('marche','?')}): entree bloquee (week-end, risque de gap)")
                return False
        except Exception:
            pass
    # CIRCUIT BREAKER (protection capital): suspend les entrées en cas de drawdown
    # profond (>=12%) ou de pertes consecutives (>=5). Leçon #1: "survis aux bears".
    # Toggle: PROTECTION_CAPITAL=0 pour désactiver (en paper par défaut actif).
    if os.getenv("PROTECTION_CAPITAL", "1") != "0":
        try:
            from protection_capital import verifier_pause
            _pause, _raison = verifier_pause(pf)
            if _pause:
                print(f"  [CIRCUIT BREAKER] entrées suspendues — {_raison}")
                return False
        except ImportError:
            pass  # module absent -> pas de protection (paper)
        except Exception:
            pass
    # FILTRE POIDS STRATEGIES (anti-surapprentissage): bloque les stratégies
    # qui ont été ajustées à 0 (perdantes) par l'auto-ajustement. Le moteur de
    # trading ne peut pas ouvrir de position avec une stratégie qui a échoué
    # en backtest walk-forward. Toggle: POIDS_STRAT_FILTER=0.
    if os.getenv("POIDS_STRAT_FILTER", "1") != "0":
        try:
            _strat_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "poids_strategies.json")
            if os.path.exists(_strat_file):
                with open(_strat_file, 'r') as _f:
                    _poids = json.load(_f)
                _strats = _poids.get("strategies", {})
                _sym_key = signal["symbole"]
                _strat_name = signal.get("strategie", "") or signal.get("source", "")
                # Normaliser le nom de stratégie (momentum, mean_reversion, breakout, rsi_extreme, macd)
                _strat_lower = _strat_name.lower()
                _strat_key = None
                for _s in ["momentum", "mean_reversion", "breakout", "rsi_extreme", "macd"]:
                    if _s in _strat_lower or _s.replace("_", "") in _strat_lower.replace(" ", ""):
                        _strat_key = _s
                        break
                if _strat_key:
                    _poids_val = _strats.get(f"{_sym_key}_{_strat_key}", 0.20)
                    if _poids_val <= 0.06:  # MIN_POIDS = 0.05, donc 0.06 = strat perdante
                        if _veto("poids_strat", signal, prix_actuel, f"  [POIDS STRAT] {signal.get('nom', _sym_key)}: stratégie '{_strat_key}' poids={_poids_val:.2f} (perdante) -> entrée bloquée"):
                            return False
                    # Ajuster la taille selon le poids (stratégie faible = position réduite)
                    if _poids_val < 0.20:
                        signal["poids_strat"] = _poids_val
                        print(f"  [POIDS STRAT] {signal.get('nom', _sym_key)}: stratégie '{_strat_key}' poids={_poids_val:.2f} (position réduite)")
                    elif _poids_val > 0.40:
                        signal["poids_strat"] = _poids_val
                        print(f"  [POIDS STRAT] {signal.get('nom', _sym_key)}: stratégie '{_strat_key}' poids={_poids_val:.2f} (stratégie forte)")
        except Exception as _e:
            print(f"  [POIDS STRAT erreur {_e}] entrée autorisée (fail-open)")
    # FILTRE SENTIMENT (gate d'entrée — Feature 2): bloque les achats en euphorie
    # (Extreme Greed F&G >= 80) ou quand l'actu crypto est fortement baissière.
    # Crypto uniquement (le F&G est le Crypto Fear & Greed Index). Complète le sizing
    # contrarian (plus bas dans cette fonction) par un VETO d'entrée. Off par défaut.
    if os.getenv("SENTIMENT_GATE", "0") == "1" and signal.get("marche") == "crypto":
        try:
            from sentiment_gate import gate_achat
            _allow, _raison = gate_achat(signal["symbole"])
            if not _allow:
                if _veto("sentiment_gate", signal, prix_actuel, f"  [SENTIMENT GATE] {signal.get('nom', signal['symbole'])}: entrée bloquée — {_raison}"):
                    return False
        except ImportError:
            pass  # module absent -> pas de gate
        except Exception as _e:
            print(f"  [SENTIMENT GATE erreur {_e}] entrée autorisée (fail-open)")
    # COUCHE MESUREE « PROFESSEURS » (11/11/2026) — sans droit d'ouvrir. Quand les meilleurs d'Hyperliquid sont vendeurs
    # (sur la crypto ou partout) et/ou que la garde BTC du professeur virtuel dit STOP, veto sur l'achat. L'entonnoir juge
    # chaque blocage 8 h apres et desarme la couche toute seule si elle coute des R. Voir professeurs_veto.py.
    try:
        import professeurs_veto as _pv
        _ok_p, _why_p = _pv.avis(signal["symbole"])
        if not _ok_p:
            if _veto("professeurs", signal, prix_actuel, f"  [PROFESSEURS] {signal.get('nom', signal['symbole'])}: {_why_p}"):
                return False
    except Exception as _e_p:
        print(f"  [PROFESSEURS erreur {str(_e_p)[:60]}] entrée autorisée (fail-open)")
    # FILTRE MACRO CALENDAR (gate d'entrée): bloque les achats avant un event High impact
    # (CPI, NFP, FOMC, ECB...) dans les 2 prochaines heures. Off par défaut.
    if os.getenv("MACRO_GATE", "0") == "1":
        try:
            from macro_calendar import gate_achat as _macro_gate
            _allow, _raison = _macro_gate(signal["symbole"])
            if not _allow:
                if _veto("macro_gate", signal, prix_actuel, f"  [MACRO GATE] {signal.get('nom', signal['symbole'])}: entrée bloquée — {_raison}"):
                    return False
        except ImportError:
            pass  # module absent -> pas de gate
        except Exception as _e:
            print(f"  [MACRO GATE erreur {_e}] entrée autorisée (fail-open)")
    # FILTRE SOCIAL CONSENSUS (gate d'entrée): bloque les achats si les 8 traders
    # X/Twitter sont majoritairement bearish sur l'actif. Off par défaut.
    if os.getenv("SOCIAL_GATE", "0") == "1":
        try:
            from social_consensus import gate_achat as _social_gate
            _allow, _raison = _social_gate(signal["symbole"])
            if not _allow:
                if _veto("social_gate", signal, prix_actuel, f"  [SOCIAL GATE] {signal.get('nom', signal['symbole'])}: entrée bloquée — {_raison}"):
                    return False
        except ImportError:
            pass  # module absent -> pas de gate
        except Exception as _e:
            print(f"  [SOCIAL GATE erreur {_e}] entrée autorisée (fail-open)")
    # FILTRE BOUGIES (apprentissage): détecte les patterns de bougies japonaises
    # et bloque l'entrée si le pattern a un win rate < 40% sur cet actif (après 5+ trades).
    # L'agent apprend quels patterns marchent sur quelles cryptos. Toggle: BOUGIE_GATE=1.
    _pattern_info = None
    if os.getenv("BOUGIE_GATE", "1") == "1" and signal.get("marche") == "crypto":
        try:
            from candlestick_learning import analyser_avec_apprentissage
            _pa = analyser_avec_apprentissage(signal["symbole"])
            _pattern_info = _pa
            if _pa["score_apprentissage"] <= -0.5:
                _pats = ", ".join(p["pattern"] for p in _pa.get("patterns", [])) or "aucun"
                if _veto("bougies", signal, prix_actuel, f"  [BOUGIES] {signal.get('nom', signal['symbole'])}: {_pats} score={_pa['score_apprentissage']:.2f} — entrée bloquée (pattern perdant)"):
                    return False
            if _pa["patterns"]:
                _pats = ", ".join(p["pattern"] for p in _pa["patterns"])
                print(f"  [BOUGIES] {signal.get('nom', signal['symbole'])}: {_pats} score={_pa['score_apprentissage']:.2f}")
        except ImportError:
            pass
        except Exception as _e:
            print(f"  [BOUGIES erreur {_e}] entrée autorisée (fail-open)")
    # META-INTELLIGENCE: backtest instantane + correlation + confidence sizing
    # L'agent verifie si ce signal a gagne historiquement avant d'ouvrir.
    if os.getenv("META_IA", "1") == "1" and signal.get("marche") == "crypto":
        try:
            from meta_intelligence import meta_analyse, positions_correlees, taille_position_optimale
            _ma = meta_analyse(signal["symbole"])
            if _ma["recommendation"] == "SKIP":
                if _veto("meta_ia", signal, prix_actuel, f"  [META-IA] {signal.get('nom', signal['symbole'])}: SKIP (confiance {_ma['confiance']:.2f}, backtest win {_ma.get('backtest_win_rate',0)*100:.0f}%)"):
                    return False
            if _ma.get("correlation_bloquee"):
                if _veto("meta_ia_correlation", signal, prix_actuel, f"  [META-IA] {signal.get('nom', signal['symbole'])}: bloque (correlation avec position existante)"):
                    return False
            # Ajuster la taille de position selon la confiance
            _tp = taille_position_optimale(_ma["confiance"], pf["liquidites"], risk_base=RISK_PAR_TRADE)
            if _tp["montant"] < 10:
                if _veto("meta_ia_confiance", signal, prix_actuel, f"  [META-IA] {signal.get('nom', signal['symbole'])}: skip (confiance trop basse)"):
                    return False
            signal["meta_confiance"] = _ma["confiance"]
            signal["meta_taille"] = _tp["taille"]
            print(f"  [META-IA] {signal.get('nom', signal['symbole'])}: {_ma['recommendation']} confiance={_ma['confiance']:.2f} taille={_tp['taille']} ({_tp['montant']:.0f}€)")
        except ImportError:
            pass
        except Exception as _e:
            print(f"  [META-IA erreur {_e}] entree autorisee (fail-open)")
    # PLUGINS (méta-évolution): hooks d'entrée (veto). Toggle: PLUGINS_ACTIVE=0.
    if os.getenv("PLUGINS_ACTIVE", "1") != "0":
        try:
            _charger_plugins()
            for _fn, _mod in _plugins_charges:
                if hasattr(_mod, "hook_entree"):
                    try:
                        _allow, _raison = _mod.hook_entree(pf, signal)
                        try:
                            from plugin_sante import record as _ps_rec
                            _ps_rec(_fn, "veto" if not _allow else "allow")
                        except Exception:
                            pass
                        if not _allow:
                            if _veto(getattr(_mod, "COUCHE", "plugin"), signal, prix_actuel, f"  [PLUGIN {_fn}] entrée bloquée: {_raison}"):
                                return False
                    except Exception as _e:
                        print(f"  [PLUGIN {_fn}] hook_entree erreur: {_e}")
                        try:
                            from plugin_sante import record as _ps_rec
                            _ps_rec(_fn, "error")
                        except Exception:
                            pass
        except Exception:
            pass
    # FILTRE CONFLUENCE MULTI-TF: bloque les entrees contre-tendance (HTF opposee).
    # Ameliore le win rate en n acceptant que les trades alignes avec la tendance
    # de la timeframe superieure. Fail-open sur erreur API. Toggle: CONF_MULTI_TF=0.
    if os.getenv("CONF_MULTI_TF", "1") != "0":
        try:
            from filtre_confluence_htf import _entree_bloquee_confluence
            _blk_conf, _raison_conf = _entree_bloquee_confluence(signal)
            if _blk_conf:
                if _veto("confluence_htf", signal, prix_actuel, "  [CONFLUENCE] " + str(signal.get("nom", signal.get("strategie", signal.get("symbole", "?")))) + ": entree bloquee (" + str(_raison_conf) + ")"):
                    return False
        except Exception:
            pass
    # UNIVERS KRAKEN (11/12/2026) : une crypto ajoutee par univers_kraken.py ne s'ouvre que par hausse_hebdo. Elle n'est
    # pas forcement sur Revolut X : elle saute ce seul filtre ; les portes de liquidite de Kraken restent devant elle.
    _univers_k = MARCHES_PAPER.get(signal.get("symbole", ""), {}).get("univers") == "kraken"
    if _univers_k and str(signal.get("strategie") or "").lower() != "hausse_hebdo":
        print(f"  [UNIVERS KRAKEN] {signal.get('nom', signal.get('symbole', '?'))}: reservee a hausse_hebdo ({signal.get('strategie')} refusee) -> SKIP")
        return False
    # FILTRE REVOLUT X: ne trade que les cryptos reellement disponibles sur Revolut X
    try:
        from prix_revolut import negociable as _negociable
        if signal.get("marche") == "crypto" and not _univers_k and not _negociable(signal["symbole"]):
            print(f"  [REVOLUT-X] {signal.get('nom',signal['symbole'])}: pas negociable sur Revolut X (absente, prix micro ou spread > 10 %) -> SKIP")
            return False
    except Exception:
        pass
    # FILTRE VOLUME: verifie que le volume confirme le signal d'achat
    try:
        from indicateurs import historique_ohlcv, detecter_support_resistance
        # Filtre volume: le volume actuel doit etre >= 70% de la moyenne
        # Skip le filtre si Revolut X ne fournit pas le volume (volume=0 = indisponible)
        _vol_bougies = historique_ohlcv(signal["symbole"], "1h", 20)
        if _vol_bougies and len(_vol_bougies) >= 10:
            # Utilise l'avant-derniere bougie (derniere COMPLETE) comme volume actuel
            _vols = [b.get("volume", 0) for b in _vol_bougies[:-2]]
            _vol_actuel = _vol_bougies[-2].get("volume", 0) if len(_vol_bougies) >= 2 else 0
            _vol_moyen = sum(_vols) / len(_vols) if _vols else 0
            # Volume faible = penalite score (pas blocage dur)
            if _vol_moyen > 10 and _vol_actuel > 0:
                _ratio_vol = _vol_actuel / _vol_moyen
                if _ratio_vol < 0.3:
                    # Volume tres faible: -1 score (forte penalite)
                    signal["score"] = signal.get("score", 5) - 1
                    print(f"  [VOLUME] {signal.get('nom',signal['symbole'])}: volume tres faible ({_vol_actuel:.0f} vs moy {_vol_moyen:.0f}) -> -1 score")
                elif _ratio_vol < 0.5:
                    # Volume faible: -0.5 score
                    signal["score"] = signal.get("score", 5) - 0.5
                    print(f"  [VOLUME] {signal.get('nom',signal['symbole'])}: volume faible ({_vol_actuel:.0f} vs moy {_vol_moyen:.0f}) -> -0.5 score")
        # Filtre support/resistance: n'achete pas juste sous une resistance
        _sup, _res = detecter_support_resistance(signal["symbole"], "1h")
        if _res and prix_actuel > 0:
            _dist_res = ((_res - prix_actuel) / prix_actuel) * 100
            if _dist_res > 0 and _dist_res < 0.5:
                if _veto("resistance", signal, prix_actuel, f"  [S/R] {signal.get('nom',signal['symbole'])}: prix trop proche resistance ({_dist_res:.1f}%) -> SKIP"):
                    return False
            _dist_sup = ((prix_actuel - _sup) / prix_actuel) * 100 if _sup and _sup < prix_actuel else 999
            if _dist_sup >= 0 and _dist_sup < 1.0:
                print(f"  [S/R] {signal.get('nom',signal['symbole'])}: proche support {_dist_sup:.1f}% -> BONUS (+1 score)")
                signal["score"] = signal.get("score", 0) + 1
    except Exception:
        pass
    # === AMELIORATION WIN RATE: 3 FILTRES SUPPLEMENTAIRES ===
    # FILTRE 1: CONFIRMATION MULTI-TIMEFRAME STRICTE (1h + 4h + 1d alignes)
    # Bloque les entrees si la tendance 4h ou 1d contredit le signal 1h
    try:
        from indicateurs import historique_ohlcv, rsi as _calc_rsi
        _sym = signal["symbole"]
        _conf_htf = 0
        _htf_details = []
        _data_ok = True  # detecte si les donnees HTF sont fiables
        for _tf, _label in [("4h", "4h"), ("1d", "1j")]:
            try:
                _bougies = historique_ohlcv(_sym, _tf, 20)
                if _bougies and len(_bougies) >= 5:
                    _closes = [b.get("cloture", b.get("close", 0)) for b in _bougies]
                    # Detecte donnees defectueuses: tous les prix identiques ou quasi
                    _range_h = max(_closes) - min(_closes)
                    _mean_h = sum(_closes) / len(_closes)
                    if _mean_h > 0 and (_range_h / _mean_h) < 0.0001:
                        _data_ok = False
                        _htf_details.append(f"{_label} donnees indisponibles")
                        continue
                    _sma20 = sum(_closes[-20:]) / len(_closes[-20:]) if len(_closes) >= 20 else sum(_closes) / len(_closes)
                    _prix_now = _closes[-1]
                    _rsi_tf = _calc_rsi(_closes) if len(_closes) >= 16 else 50
                    if _rsi_tf is None:
                        _rsi_tf = 50
                    # Detecte donnees low-quality: RSI ~50 ET prix = SMA = donnees inutilisables
                    _ecart_sma_tf = abs((_prix_now - _sma20) / _sma20) * 100 if _sma20 > 0 else 0
                    if 48 <= _rsi_tf <= 52 and _ecart_sma_tf < 0.05:
                        _data_ok = False
                        _htf_details.append(f"{_label} donnees low-quality")
                        continue
                    if _prix_now > _sma20 and _rsi_tf > 45:
                        _conf_htf += 1
                        _htf_details.append(f"{_label} haussier (RSI {_rsi_tf:.0f})")
                    else:
                        _htf_details.append(f"{_label} baissier/neutre (RSI {_rsi_tf:.0f})")
            except Exception:
                _htf_details.append(f"{_label} indisponible")
        if not _data_ok:
            # Fallback: utilise l'historique stocke des prix batch
            try:
                import historique_prix as hp
                _conf_htf2 = 0
                _htf2_ok = True
                for _tf, _label in [("4h", "4h"), ("1d", "1j")]:
                    _closes_hist = hp.get_historique(_sym, _tf)
                    if len(_closes_hist) >= 16:
                        _sma_h = hp.sma_simple(_closes_hist, 20) or sum(_closes_hist) / len(_closes_hist)
                        _rsi_h = hp.rsi_simple(_closes_hist)
                        if _rsi_h is None:
                            _rsi_h = 50
                        _prix_h = _closes_hist[-1]
                        if _prix_h > _sma_h and _rsi_h > 45:
                            _conf_htf2 += 1
                            _htf_details.append(f"{_label} haussier (hist RSI {_rsi_h:.0f})")
                        else:
                            _htf_details.append(f"{_label} baissier (hist RSI {_rsi_h:.0f})")
                    else:
                        _htf2_ok = False
                        _htf_details.append(f"{_label} hist insuffisant ({len(_closes_hist)})")
                if _htf2_ok and _conf_htf2 == 2:
                    signal["score"] = signal.get("score", 0) + 1
                    print(f"  [MTF-65] {signal.get('nom',_sym)}: 2/2 HTF confirment (historique) -> +1 score")
                elif _htf2_ok and _conf_htf2 == 1:
                    signal["score"] = signal.get("score", 0) - 0.5
                    print(f"  [MTF-65] {signal.get('nom',_sym)}: 1/2 HTF confirme (historique) -> -0.5 score")
                elif _htf2_ok and _conf_htf2 == 0:
                    signal["score"] = signal.get("score", 0) - 2
                    print(f"  [MTF-65] {signal.get('nom',_sym)}: 0/2 HTF confirme (historique) -> -2 score")
                else:
                    print(f"  [MTF-65] {signal.get('nom',_sym)}: donnees HTF indisponibles ({', '.join(_htf_details)}) -> neutre (0)")
            except Exception:
                print(f"  [MTF-65] {signal.get('nom',_sym)}: donnees HTF indisponibles ({', '.join(_htf_details)}) -> neutre (0)")
        elif _conf_htf == 0:
            # Aucune HTF confirme -> forte penalite mais pas SKIP (assoupli)
            signal["score"] = signal.get("score", 0) - 2
            print(f"  [MTF-65] {signal.get('nom',_sym)}: 0/2 HTF confirme ({', '.join(_htf_details)}) -> -2 score")
        elif _conf_htf == 1:
            # 1 seule HTF confirme -> petite penalite
            signal["score"] = signal.get("score", 0) - 0.5
            print(f"  [MTF-65] {signal.get('nom',_sym)}: 1/2 HTF confirme ({', '.join(_htf_details)}) -> -0.5 score")
        else:
            # 2/2 HTF confirment -> bonus score
            signal["score"] = signal.get("score", 0) + 1
            print(f"  [MTF-65] {signal.get('nom',_sym)}: 2/2 HTF confirment -> +1 score")
    except Exception as _e:
        print(f"  [MTF-65] indisponible: {_e}")
    # FILTRE 2: ATTENDRE UN PULLBACK (pas acheter au sommet)
    # Si le prix est trop etendu au-dessus de la SMA20 ou RSI > 65, penalite
    try:
        from indicateurs import historique_ohlcv as _hist_1h, rsi as _rsi_fn
        _bougies_1h = _hist_1h(signal["symbole"], "1h", 20)
        if _bougies_1h and len(_bougies_1h) >= 14:
            _closes_1h = [b.get("cloture", b.get("close", 0)) for b in _bougies_1h]
            # Detecte donnees defectueuses: range < 0.01% du prix moyen = prix identiques
            _range_1h = max(_closes_1h) - min(_closes_1h)
            _mean_1h = sum(_closes_1h) / len(_closes_1h)
            _defectueux = _mean_1h > 0 and (_range_1h / _mean_1h) < 0.0001
            # Aussi detecte: SMA = prix actuel (donnees low-quality Revolut X)
            _sma20_test = sum(_closes_1h[-20:]) / len(_closes_1h[-20:]) if len(_closes_1h) >= 20 else sum(_closes_1h) / len(_closes_1h)
            _ecart_test = abs((prix_actuel - _sma20_test) / _sma20_test) * 100 if _sma20_test > 0 else 0
            if _ecart_test < 0.01:
                _defectueux = True
            if _defectueux:
                # Fallback: utilise l'historique stocke
                try:
                    import historique_prix as hp
                    _closes_hist = hp.get_historique(signal["symbole"], "1h")
                    if len(_closes_hist) >= 16:
                        _sma20_1h = hp.sma_simple(_closes_hist, 20) or sum(_closes_hist) / len(_closes_hist)
                        _ecart_sma = ((prix_actuel - _sma20_1h) / _sma20_1h) * 100 if _sma20_1h > 0 else 0
                        _rsi_1h = hp.rsi_simple(_closes_hist) or 50
                        if _ecart_sma > 3.5:
                            signal["score"] = signal.get("score", 0) - 1
                            print(f"  [PULLBACK] {signal.get('nom',signal['symbole'])}: prix +{_ecart_sma:.1f}% au-dessus SMA20 (hist) -> -1 score")
                        if _rsi_1h > 72:
                            signal["score"] = signal.get("score", 0) - 1
                            print(f"  [PULLBACK] {signal.get('nom',signal['symbole'])}: RSI {_rsi_1h:.0f} > 72 (hist) -> -1 score")
                        if abs(_ecart_sma) <= 1.5:
                            signal["score"] = signal.get("score", 0) + 1
                            print(f"  [PULLBACK] {signal.get('nom',signal['symbole'])}: prix proche SMA20 ({_ecart_sma:+.1f}%) (hist) -> +1 score")
                    else:
                        print(f"  [PULLBACK] {signal.get('nom',signal['symbole'])}: donnees 1h indisponibles -> skip filtre")
                except Exception:
                    print(f"  [PULLBACK] {signal.get('nom',signal['symbole'])}: donnees 1h indisponibles -> skip filtre")
            else:
                _sma20_1h = sum(_closes_1h[-20:]) / len(_closes_1h[-20:]) if len(_closes_1h) >= 20 else sum(_closes_1h) / len(_closes_1h)
                _ecart_sma = ((prix_actuel - _sma20_1h) / _sma20_1h) * 100 if _sma20_1h > 0 else 0
                _rsi_1h = _rsi_fn(_closes_1h) if len(_closes_1h) >= 16 else 50
                if _rsi_1h is None:
                    _rsi_1h = 50
                # Prix trop etendu au-dessus de la SMA20 (> 3.5%) = risque de pullback
                if _ecart_sma > 3.5:
                    signal["score"] = signal.get("score", 0) - 1
                    print(f"  [PULLBACK] {signal.get('nom',signal['symbole'])}: prix +{_ecart_sma:.1f}% au-dessus SMA20 -> -1 score (risque pullback)")
                # RSI en surachat extreme (> 72) = attendre un repli
                if _rsi_1h > 72:
                    signal["score"] = signal.get("score", 0) - 1
                    print(f"  [PULLBACK] {signal.get('nom',signal['symbole'])}: RSI {_rsi_1h:.0f} > 72 (surachat) -> -1 score (attendre repli)")
                # Prix proche de la SMA20 (dans +/- 1.5%) = bon point d'entree
                if abs(_ecart_sma) <= 1.5:
                    signal["score"] = signal.get("score", 0) + 1
                    print(f"  [PULLBACK] {signal.get('nom',signal['symbole'])}: prix proche SMA20 ({_ecart_sma:+.1f}%) -> +1 score (bon entree)")
    except Exception:
        pass
    # FILTRE 3: HEURES DE FAIBLE LIQUIDITE ETENDU (weekend + heures creuses)
    # Penalise les trades en dehors des heures de fort volume (pas de bonus)
    try:
        _heure_utc = datetime.now(timezone.utc).hour
        _jour = datetime.now(timezone.utc).weekday()  # 0=Lundi, 6=Dimanche
        _est_weekend = _jour >= 5  # Samedi=5, Dimanche=6
        _est_heure_faible = bool(HEURES_FORT_VOLUME)   # sans table horaire, aucune heure n'est "creuse"
        for _h_deb, _h_fin in HEURES_FORT_VOLUME:
            if _h_deb <= _heure_utc < _h_fin:
                _est_heure_faible = False
                break
        if _est_weekend:
            signal["score"] = signal.get("score", 0) - 0.5
            print(f"  [LIQUIDITE] Weekend -> -0.5 score (liquidite faible)")
        elif _est_heure_faible and not (HEURES_FAIBLE_LIQUIDITE and any(h <= _heure_utc < f for h, f in HEURES_FAIBLE_LIQUIDITE)):
            # Heure creuse mais pas bloque: petite penalite (assoupli)
            signal["score"] = signal.get("score", 0) - 0.3
            print(f"  [LIQUIDITE] Heure creuse ({_heure_utc}h UTC) -> -0.3 score")
    except Exception:
        pass
    # FILTRE SCORE MINIMUM: seuil 2 (ouvre plus de positions)
    _score_min = signal.get("score", 0)
    if _score_min < 2:
        if _veto("score_min", signal, prix_actuel, f"  [SKIP] {signal.get('nom',signal['symbole'])} -> score {_score_min} < 2 (trop faible)"):
            return False
    # SIZING DYNAMIQUE BASE SUR LE SENTIMENT ET LE SCORE
    # Le bot ajuste la taille de position selon le sentiment du marche:
    # - Score eleve + sentiment haussier = grosse position (jusqu'a 50%)
    # - Score faible + sentiment baissier = petite position (minimum 8%)
    # - Toujours avec SL/TP/trailing stop actifs
    _kelly_montant = None
    try:
        from gestion_risque import calculer_taille
        _kelly_montant, raison = calculer_taille(pf, signal, prix_actuel, signal.get("backtest_stats"))
        if _kelly_montant <= 0:
            print(f"  [SKIP] {signal.get('nom',signal['symbole'])} -> pas de trade ({raison})")
            return False
        print(f"  [SIZING] {signal.get('nom',signal['symbole'])}: {raison}")
    except ImportError:
        _meta_taille = signal.get("meta_taille")
        _meta_conf = signal.get("meta_confiance", 0.5)
        if _meta_taille == "grande":
            montant = pf["liquidites"] * min(RISK_PAR_TRADE * 1.5, 0.30)
        elif _meta_taille == "petite":
            montant = pf["liquidites"] * RISK_PAR_TRADE * 0.5
        else:
            montant = pf["liquidites"] * RISK_PAR_TRADE
    except Exception as e:
        print(f"  [SIZING erreur {e}] fallback 8% fixe")
        montant = pf["liquidites"] * RISK_PAR_TRADE
    # SIZING ADAPTATIF SENTIMENT + SCORE
    # Base: Kelly (si disponible) ou 8% minimum, jusqu'a 50% maximum
    _base_size = _kelly_montant if _kelly_montant else pf["liquidites"] * RISK_PAR_TRADE
    _max_size = pf["liquidites"] * RISK_MAX_TRADE   # 50% plafond
    # Recupere le score du signal (1-10)
    _score = signal.get("score", 5)
    # HAUTE CONVICTION: score >= 8 + TradingView STRONG_BUY = 500 EUR
    _haute_conviction = False
    try:
        from tradingview_signals import get_tv_rating
        _tv = get_tv_rating(signal["symbole"])
        if _score >= 8 and _tv and "STRONG_BUY" in str(_tv).upper():
            _haute_conviction = True
            print(f"  [HAUTE-CONVICTION] {signal.get('nom',signal['symbole'])}: score {_score} + TV STRONG_BUY -> 500 EUR")
    except Exception:
        pass
    # Recupere le sentiment Fear & Greed
    _fg = 50  # defaut neutre
    try:
        from sentiment_marche import get_fear_greed
        _fg = get_fear_greed()
    except Exception:
        pass
    # Calcul du multiplicateur sentiment CONTRARIEN (comme Joe007)
    # Extreme Fear (0-25): x1.5 (achat opportuniste — prix bas)
    # Fear (25-45): x1.2 (legere prudence)
    # Neutral (45-55): x1.0
    # Greed (55-75): x0.8 (prudence — euphorie = risque de correction)
    # Extreme Greed (75-100): x0.5 (tres prudent — bulle)
    if _fg < 25:
        _sent_mult = 1.5
        _sent_label = "Extreme Fear"
    elif _fg < 45:
        _sent_mult = 1.2
        _sent_label = "Fear"
    elif _fg < 55:
        _sent_mult = 1.0
        _sent_label = "Neutral"
    elif _fg < 75:
        _sent_mult = 0.8
        _sent_label = "Greed"
    else:
        _sent_mult = 0.5
        _sent_label = "Extreme Greed"
    # Multiplicateur score (0.7x a 1.5x) — plus prudent
    # Score 1-3: x0.7 (signal faible)
    # Score 4-6: x1.0 (signal moyen)
    # Score 7-8: x1.2 (signal fort)
    # Score 9-10: x1.5 (signal tres fort)
    if _score <= 3:
        _score_mult = 0.7
    elif _score <= 6:
        _score_mult = 1.0
    elif _score <= 8:
        _score_mult = 1.2
    else:
        _score_mult = 1.5
    # Montant dynamique = base x sentiment x score
    _montant_dyn = _base_size * _sent_mult * _score_mult
    _montant_dyn = min(_montant_dyn, _max_size)  # plafond 50%
    _montant_dyn = max(_montant_dyn, _base_size)  # plancher 8%
    # HAUTE CONVICTION: force 500 EUR si score >= 8 + TV STRONG_BUY
    if _haute_conviction:
        _montant_dyn = pf["liquidites"] * RISK_HAUTE_CONVICTION
        _montant_dyn = min(_montant_dyn, pf["liquidites"] - LIQUIDITE_MIN)  # garde 200 EUR min
    print(f"  [DYN-SIZE] {signal.get('nom',signal['symbole'])}: sentiment={_sent_label}({_fg:.0f}) x{_sent_mult} | score={_score} x{_score_mult} | {_base_size:.0f} -> {_montant_dyn:.0f}EUR")
    montant = _montant_dyn
    # FLASH-CRASH: reduire la taille si niveau de protection eleve
    try:
        import flash_crash as fc
        _niveau_fc = fc.get_niveau_protection()
        if _niveau_fc == 1:
            montant = montant * 0.7  # Vigilance: -30%
            print(f"  [FLASH] Niveau vigilance - taille reduite 30%")
        elif _niveau_fc >= 2:
            montant = 0  # Circuit breaker: pas de trade
            print(f"  [FLASH] Circuit breaker niveau {_niveau_fc} - trade bloque")
            return False
    except Exception:
        pass
    # FILTRE RÉGIME (méta-évolution): ajuste la taille selon le régime de marché.
    # En contagion baissière (crash), réduit la taille (floor ×0.10). Désactivable: REGIME_FILTER=0.
    if os.getenv("REGIME_FILTER", "1") != "0":
        try:
            from filtre_regime_vol_corr import ajuster_exposition
            from indicateurs import historique_ohlcv
            _sym = signal["symbole"]
            _is_crypto = signal.get("marche") == "crypto"
            _peer = "BTCUSDT" if _is_crypto and _sym != "BTCUSDT" else None
            _prices = [b["cloture"] for b in historique_ohlcv(_sym, "1h", 30) if b.get("cloture")]
            _peer_prices = None
            if _peer:
                _peer_prices = [b["cloture"] for b in historique_ohlcv(_peer, "1h", 30) if b.get("cloture")]
            if len(_prices) >= 5:
                _avant = montant
                montant, _meta = ajuster_exposition(montant, _prices, prices_peer=_peer_prices, window=20)
                if montant < _avant:
                    print(f"  [RÉGIME] {signal.get('nom', _sym)}: {_meta['regime']} risk={_meta['risk_score']:.2f} -> x{_meta['multiplier']:.2f} ({_avant:.0f}->{montant:.0f}EUR)")
        except ImportError:
            pass  # module filtre_regime absent -> sizing inchangé
        except Exception as _e:
            print(f"  [RÉGIME erreur {_e}] taille inchangée")
    # FILTRE SENTIMENT (Fear & Greed): sizing contrarian, crypto uniquement.
    # Achète plein en Extreme Fear (zone achat), réduit en Greed (euphorie = risque).
    # Compose avec le filtre régime: montant = base × régime × sentiment.
    # Désactivable: SENTIMENT_FILTER=0.
    if os.getenv("SENTIMENT_FILTER", "1") != "0" and signal.get("marche") == "crypto":
        try:
            from sentiment_marche import sentiment_multiplier
            _smult, _sclass = sentiment_multiplier()
            if _smult < 1.0:
                _avant = montant
                montant = montant * _smult
                print(f"  [SENTIMENT] {_sclass} -> x{_smult:.2f} ({_avant:.0f}->{montant:.0f}EUR)")
        except ImportError:
            pass  # module sentiment absent -> sizing inchangé
        except Exception as _e:
            print(f"  [SENTIMENT erreur {_e}] taille inchangée")
    # CONVICTION SIZING: amplifie les stratégies gagnantes éprouvées en live
    # (plus de bénéfices/trade sur ce qui marche déjà). Désactivable: CONVICTION_SIZING=0.
    _mult = 1.0  # default
    if os.getenv("CONVICTION_SIZING", "1") != "0":
        try:
            _cs = json.load(open("classement_strategies.json"))
            _mult, _craison = _conviction_mult(signal, _cs)
            # PALIER PROGRESSIF: +0.5 par palier de +5% de PnL (auto-protectif, seulement sur gagnants prouvés)
            _niv, _bonus, _pnl_pct = _niveau_performance(pf)
            if _mult > 1.0 and _bonus > 0:
                _mult = _mult + _bonus
                _craison += f" +palier{_niv}(PnL {_pnl_pct:+.1f}%)"
            if _mult != 1.0:
                _avant = montant
                montant = montant * _mult
                print(f"  [CONVICTION] {signal.get('nom', signal['symbole'])}: x{_mult:.2f} {_craison} ({_avant:.0f}->{montant:.0f}EUR)")
        except FileNotFoundError:
            pass  # classement pas encore créé -> sizing par défaut
        except Exception as _e:
            print(f"  [CONVICTION erreur {_e}] taille inchangée")
    # PLUGINS (méta-évolution): hooks de sizing (ajustent la taille).
    if os.getenv("PLUGINS_ACTIVE", "1") != "0":
        try:
            for _fn, _mod in _plugins_charges:
                if hasattr(_mod, "hook_sizing"):
                    try:
                        _avant = montant
                        montant = _mod.hook_sizing(pf, signal, montant, prix_actuel)
                        if montant != _avant:
                            print(f"  [PLUGIN {_fn}] sizing {_avant:.0f}->{montant:.0f}EUR")
                    except Exception as _e:
                        print(f"  [PLUGIN {_fn}] hook_sizing erreur: {_e}")
                        try:
                            from plugin_sante import record as _ps_rec
                            _ps_rec(_fn, "error")
                        except Exception:
                            pass
        except Exception:
            pass
    # ANTI-CORRELATION: si on a deja une position sur un actif correle, on reduit
    try:
        from gestion_risque import GROUPES_CORRELES
    except ImportError:
        GROUPES_CORRELES = []
    sym = signal["symbole"]
    _nb_correl = 0
    for p in pf.get("positions", []):
        for groupe in GROUPES_CORRELES:
            if sym in groupe and p["symbole"] in groupe and sym != p["symbole"]:
                _nb_correl += 1
                break
    if _nb_correl >= 2:
        if _veto("correlation", signal, prix_actuel, f"  [CORREL] {signal.get('nom',sym)}: deja {_nb_correl} positions correlees -> skip"):
            return False
    elif _nb_correl == 1:
        montant = montant * 0.5  # reduit de 50% si 1 position correlee
        print(f"  [CORREL] {signal.get('nom',sym)}: 1 position correlee -> x0.5 ({montant:.0f}EUR)")
    # DRAWDOWN REDUCTION: si capital < 95% du initial, reduit les positions de 50%
    capital_actuel = pf["liquidites"] + sum(p.get("montant_eur", 0) for p in pf.get("positions", []))
    if capital_actuel < pf.get("capital_initial", 1000) * DRAWDOWN_REDUCTION_SEUIL:
        montant = montant * 0.5
        print(f"  [DRAWDOWN] Capital {capital_actuel:.0f}EUR < {DRAWDOWN_REDUCTION_SEUIL*100:.0f}% initial -> x0.5 ({montant:.0f}EUR)")
    # CONFLUENCE SIZING: si 2+ strategies signalent ACHAT, position plus grosse
    nb_conf = signal.get("confluence", 1)
    if nb_conf >= 2:
        montant = montant * min(nb_conf, 3)  # 2 strats=x2, 3 strats=x3, 4+=x3
        print(f"  [CONFLUENCE] {signal.get('nom',signal['symbole'])}: {nb_conf} strategies -> x{min(nb_conf,3)} sizing ({montant:.0f}EUR)")
    # (Sizing deja calcule ci-dessus via DYN-SIZE + filtres)
    # POIDS STRATEGIES (anti-surapprentissage): ajuste la taille selon le poids
    # de la stratégie. Une stratégie forte (poids > 0.40) obtient +50% de taille,
    # une stratégie faible (poids < 0.20) obtient -50% de taille.
    _poids_strat = signal.get("poids_strat", 0.20)
    if _poids_strat > 0.40:
        montant = montant * 1.5
        print(f"  [POIDS STRAT SIZE] stratégie forte (poids {_poids_strat:.2f}) -> x1.5 ({montant:.0f}EUR)")
    elif _poids_strat < 0.20:
        montant = montant * 0.5
        print(f"  [POIDS STRAT SIZE] stratégie faible (poids {_poids_strat:.2f}) -> x0.5 ({montant:.0f}EUR)")
    # SIZING ADAPTATIF SELON LE SPREAD Revolut X
    # Plus le spread est large, plus la position est reduite (mais JAMAIS bloque)
    # Le bot utilise CoinGecko pour les prix, le spread Revolut X indique juste la liquidite
    if montant > 0 and signal.get("marche") == "crypto":
        try:
            import prix_revolut as pr
            _spread = pr.get_spread_pct(signal["symbole"])
            if _spread >= 50:
                _facteur = 0.3  # position reduite a 30% (liquidite faible)
                print(f"  [SPREAD] {signal['symbole']}: spread {_spread:.1f}% -> position x{_facteur} ({montant*_facteur:.0f}EUR)")
                montant = montant * _facteur
            elif _spread >= 10:
                _facteur = 0.5  # position reduite a 50%
                print(f"  [SPREAD] {signal['symbole']}: spread {_spread:.1f}% -> position x{_facteur} ({montant*_facteur:.0f}EUR)")
                montant = montant * _facteur
            elif _spread >= 5:
                _facteur = 0.75  # position reduite a 75%
                print(f"  [SPREAD] {signal['symbole']}: spread {_spread:.1f}% -> position x{_facteur} ({montant*_facteur:.0f}EUR)")
                montant = montant * _facteur
            else:
                print(f"  [SPREAD] {signal['symbole']}: spread {_spread:.1f}% -> position pleine ({montant:.0f}EUR)")
        except Exception:
            pass
    # Clamp de securite: ne pas depasser le liquide dispo, ne pas aller negatif
    # Plancher a RISK_PAR_TRADE (10% = ~100 EUR) pour viser 100 EUR par position
    # Les filtres (regime, sentiment, spread) peuvent reduire mais le plancher remonte
    if montant > 0 and pf["liquidites"] >= 80:
        _min_absolu = pf["liquidites"] * RISK_PAR_TRADE  # 10% = ~100 EUR minimum
        montant = max(_min_absolu, min(montant, pf["liquidites"]))
    if montant <= 0:
        return False
    if pf["liquidites"] < 80:
        return False
    # === REGISTRE DES STRATEGIES (casier a vie) ===
    try:
        import registre_strategies as _rs
        _ok_rs, _why_rs = _rs.autorisee(signal.get("strategie") or signal.get("source") or "inconnu", pf)
        if not _ok_rs:
            print(f"  [REGISTRE] {signal.get('nom', signal.get('symbole','?'))}: {_why_rs}")
            return False
    except Exception:
        pass
    # === JOURNAL DES ERREURS: regles apprises + stop ATR + risque fixe 1 EUR ===
    _sl_risque, _ctx_entree, _tp_risque, _barriere_h = None, None, None, None
    try:
        import journal_erreurs as _je
        _prep = _je.preparer_entree(signal["symbole"], prix_actuel, montant, pf["liquidites"], LIQUIDITE_MIN,
                                    strategie=signal.get("strategie") or signal.get("source"))
        if not _prep["ok"]:
            print(f"  [REGLE] {signal.get('nom', signal.get('symbole','?'))}: {_prep['raison']}")
            return False
        montant = _prep["montant"]
        _sl_risque = _prep["sl_pct"]
        _tp_risque = _prep.get("tp_pct")
        _barriere_h = _prep.get("barriere_h")
        _ctx_entree = _prep["ctx"]
        print(f"  [RISQUE] {signal.get('symbole','?')}: {_prep['raison']}")
    except Exception as _e:
        print(f"  [RISQUE] indisponible ({_e}) -> montant/SL classiques")
    frais = montant * FRAIS_TRANSACTION
    quantite = (montant - frais) / prix_actuel
    pf["liquidites"] -= montant
    pf["total_frais"] += frais
    # Etoiles filantes: TP plus eleve (5-10%) pour capturer les +20%
    _is_etoile = MARCHES_PAPER.get(signal.get("symbole", ""), {}).get("etoile", False)
    if _is_etoile:
        _tp_etoile = min(10.0, max(5.0, signal.get("score", 5) * 1.5))
        _sl_etoile = 3.0
        print(f"  [ETOILE] TP={_tp_etoile:.1f}% SL={_sl_etoile:.1f}% pour cette etoile filante")
    elif signal.get("source") == "professeur_virtuel":
        # Professeur Virtuel: ratio gain/perte 2.5:1 (TP 2.5% / SL 1.0%)
        _tp_etoile = signal.get("prof_tp", 2.5)
        _sl_etoile = signal.get("prof_sl", 1.0)  # SL 1.0%
        print(f"  [PROF] TP={_tp_etoile:.1f}% SL={_sl_etoile:.1f}% ratio {_tp_etoile/_sl_etoile:.1f}:1")
    else:
        _tp_etoile = signal.get("tp_learning") or 2.0
        _sl_etoile = signal.get("sl_learning") or 1.0  # SL defaut 1.0%
        # TP dynamique pour macd_cross: utilise la resistance la plus proche
        if signal.get("strategie") == "macd_cross":
            try:
                import indicateurs as _ind
                _sup, _res = _ind.detecter_support_resistance(signal["symbole"], "1h", 50)
                if _res and prix_actuel > 0:
                    _tp_resistance = ((_res - prix_actuel) / prix_actuel * 100)
                    # TP = distance a la resistance, cale entre 1.5% et 4%
                    if 2.0 <= _tp_resistance <= 5.0:
                        _tp_etoile = _tp_resistance
                        print(f"  [MACD] TP dynamique: {_tp_etoile:.1f}% (resistance a {_res:.4f})")
                    elif _tp_resistance > 5.0:
                        _tp_etoile = 5.0
                        print(f"  [MACD] TP cale a 5.0% (resistance loin a {_res:.4f})")
                    elif _tp_resistance < 2.0 and _tp_resistance > 0.5:
                        _tp_etoile = 2.0
                        print(f"  [MACD] TP cale a 2.0% (resistance proche a {_res:.4f})")
            except Exception:
                pass
    position = {
        "symbole": signal["symbole"],
        "nom": signal.get("nom", signal["symbole"]),
        "marche": signal.get("marche", "?"),
        "prix_entree": prix_actuel,
        "quantite": quantite,
        "montant_eur": montant,
        "frais_entree": frais,
        "date_ouverture": datetime.now().strftime("%Y-%m-%d %H:%M"),
        # Phase 6 (journal audite) : conserve la raison d'OUVERTURE (strategie)
        # separement de la raison de fermeture (TAKE-PROFIT, STOP-LOSS, TEMPS...)
        "signal_raison": signal.get("raison", ""),
        "source": signal.get("source", ""),
        "strategie": signal.get("strategie") or signal.get("source") or "inconnu",
        "haute_conviction": _haute_conviction if '_haute_conviction' in dir() else False,
        "pattern_bougie": _pattern_info,
        # Intelligence pro
        # 11/12/2026 : l'objectif et le stop AFFICHES (tableau de bord, Telegram, chat) sont ceux que le bot applique
        # vraiment (tp_risque / sl_risque). Avant, une position a stop large s'affichait « TP 2 % / SL 1 % ».
        "tp_adaptatif": _tp_risque or _tp_etoile,
        "sl_adaptatif": _sl_risque or _sl_etoile,
        "sl_risque": _sl_risque,
        "tp_risque": _tp_risque,          # objectif 2:1 fixe a l'ouverture (stop_atr) — prioritaire sur les caps
        "barriere_h": _barriere_h,        # barriere de temps (triple barriere)
        "contexte": _ctx_entree,
        "intel_score": signal.get("intel_score"),
        "intel_fg": signal.get("intel_fg"),
        "intel_regime": signal.get("intel_regime"),
        "mtf_confirmation": signal.get("mtf_confirmation"),
        "prof_partial_tp": signal.get("prof_partial_tp", 1.5),
    }
    pf["positions"].append(position)
    print(f"  [ACHAT] {signal.get('nom',signal['symbole'])} ({signal.get('marche','?')}) @ {prix_actuel:.2f} | {montant:.2f} EUR | qty {quantite:.6f}" + (f" | SL {_sl_risque}%" if _sl_risque else ""))
    if position.get("marche", "crypto") in ("crypto", "?"):
        try:
            import kraken_paper as _kp
            _kp.ouvrir_shadow(position)
        except Exception as _e:
            print(f"  [KRAKEN-VIRTUEL] indisponible: {_e}")
    # Notif Telegram: prévient qu'une stratégie a ouvert une position
    try:
        from telegram_alerte import envoyer as _tg_envoyer
        _conv = ""
        try:
            if _mult and _mult != 1.0:
                _conv = f" (conviction x{_mult:.2f})"
        except Exception:
            pass
        _tg_envoyer(f"📈 Position ouverte{_conv}\n"
                    f"Stratégie: {position.get('strategie', '?')}\n"
                    f"Actif: {position['nom']} ({position.get('marche','?')})\n"
                    f"Prix: {prix_actuel:.2f} | Montant: {montant:.2f} EUR\n"
                    f"Raison: {signal.get('raison', '')}")
    except Exception:
        pass
    notify_ifft("Paper Trade ACHAT", f"Achat {signal.get('nom','?')} @ {prix_actuel:.2f} EUR")
    return True

def verifier_sorties(pf, prix_actuels):
    positions_a_fermer = []
    maintenant = datetime.now()
    # Stratégies prouvées (pour bonus de durée): chargé une fois par cycle
    _strats_prouvees = set()
    try:
        _cs = json.load(open("classement_strategies.json"))
        for _symc, _datac in _cs.items():
            for _sc in _datac.get("strategies", []):
                if _sc.get("live_n", 0) >= 3 and _sc.get("live_wr", 0) >= 60 and _sc.get("live_pnl", 0) > 0:
                    _strats_prouvees.add((_symc, _sc.get("strategie", "")))
    except Exception:
        pass
    for _idx_pos, pos in enumerate(pf["positions"]):
        sym = pos["symbole"]
        if sym not in prix_actuels:
            print(f"  [ATTENTION] {sym}: prix introuvable — position sans protection SL!")
            continue
        # Petite pause entre positions pour ne pas saturer d'un coup les APIs
        # de donnees (CoinGecko/Binance/Revolut) et declencher des rate-limits
        # en cascade sur plusieurs symboles verifies dans le meme cycle.
        if _idx_pos > 0:
            time.sleep(0.4)
        prix_actuel = prix_actuels[sym]
        prix_entree = pos["prix_entree"]
        # Sanity check: si prix invalide (0 ou negative), skip pour éviter fermeture erronee
        # MAIS on ferme quand meme si la perte est enorme (> -SL% = le SL aurait du etre touche depuis longtemps)
        if not prix_actuel or prix_actuel <= 0:
            print(f"  [PRIX INVALIDE] {sym}: prix={prix_actuel} — position preservee")
            continue
        if prix_entree <= 0:
            print(f"  [PRIX ENTREE INVALIDE] {sym}: prix_entree={prix_entree} — skip")
            continue
        variation = (prix_actuel - prix_entree) / prix_entree * 100
        # Recupere le TP/SL applicable
        # Priorite: meta_tuning > constantes globales (TP 0.9%, SL 0.5%)
        # tp_adaptatif (intelligence_pro) est IGNORE — il poussait le TP a 5%
        _tp_adapt = pos.get("tp_adaptatif")
        _sl_adapt = pos.get("sl_adaptatif")
        if os.getenv('SCALPING', '0') == '1':
            _tp_check, _sl_check = TAKE_PROFIT_PCT, STOP_LOSS_PCT
        else:
            try:
                from meta_tuning import tp_sl_actif
                _tp_check, _sl_check = tp_sl_actif(sym)
            except Exception:
                _tp_check, _sl_check = TAKE_PROFIT_PCT, STOP_LOSS_PCT
        # CAPS DURS: TP max 1.5%, SL max 0.8% (jamais laisser le meta-tuning monter plus)
        _tp_check = min(_tp_check, 1.5)
        _sl_check = min(_sl_check, 0.8)
        # STOP ADAPTE (ATR) fixe a l'ouverture: prioritaire sur meta-tuning
        if pos.get("sl_risque"):
            _sl_check = float(pos["sl_risque"])
        # OBJECTIF 2:1 fixe a l'ouverture (stop_atr): prioritaire sur le cap 1.5%
        if pos.get("tp_risque"):
            _tp_check = float(pos["tp_risque"])
            _urg_seuil = float(pos["sl_risque"] or 1.0) + 0.3
        else:
            _urg_seuil = min(1.3, float(pos["sl_risque"]) + 0.3) if pos.get("sl_risque") else 0.8
        # BARRIERE DE TEMPS (triple barriere): ni TP ni SL touches apres barriere_h heures -> on sort
        try:
            if pos.get("barriere_h"):
                _age_h = (maintenant - datetime.strptime(pos.get("date_ouverture", ""), "%Y-%m-%d %H:%M")).total_seconds() / 3600
                if _age_h >= float(pos["barriere_h"]):
                    positions_a_fermer.append((pos, prix_actuel, f"BARRIERE-TEMPS ({variation:+.2f}% apres {_age_h:.0f}h)", variation))
                    continue
        except Exception:
            pass
        # STRATEGIES DE TENDANCE (donchian_breakout, tsmom ; 07/11/2026) : stop 2 x ATR fixe a l'ouverture, objectif 3:1 puis
        # stop suiveur, sortie PROPRE de la strategie (cloture 4 h sous le plus bas 10 bougies / rendement 20 j negatif),
        # barriere 7 jours (ci-dessus). Les sorties « 24 h » (live-exit, pattern, stale) ne s'appliquent pas a elles.
        try:
            import strategies_tendance as _st_s
            _est_tend = _st_s.est_tendance(pos.get("strategie"))
        except Exception:
            _est_tend = False
        if _est_tend:
            _sl_t = float(pos.get("sl_risque") or _sl_check)
            _tp_t = float(pos.get("tp_risque") or round(_sl_t * 3, 2))
            if variation <= -_sl_t:
                _sl_price = prix_entree * (1 - _sl_t / 100.0) * (1 - 0.05 / 100.0)
                _sl_var = (_sl_price - prix_entree) / prix_entree * 100
                positions_a_fermer.append((pos, _sl_price, f"SL-EXEC (perte {_sl_var:+.1f}%, SL={_sl_t}%) [tendance]", _sl_var))
                continue
            if variation >= _tp_t or pos.get("pic_pct"):
                _pic = max(float(pos.get("pic_pct", 0.0) or 0.0), variation)
                pos["pic_pct"] = _pic
                _plancher = max(_tp_t * 0.9, _pic - max(0.5 * _sl_t, 0.4))
                if variation <= _plancher:
                    positions_a_fermer.append((pos, prix_actuel, f"TP-SUIVI (objectif {_tp_t:.2f}% atteint, pic {_pic:+.2f}%, ferme a {variation:+.2f}%) [tendance]", variation))
                    continue
                print(f"  [TENDANCE] {sym}: objectif {_tp_t:.2f}% atteint, pic {_pic:+.2f}%, on laisse courir (plancher {_plancher:+.2f}%)")
                continue
            try:
                _fin_t, _why_t = _st_s.sortie(pos)
            except Exception as _e_s:
                _fin_t, _why_t = False, f"erreur {str(_e_s)[:60]}"
            if _fin_t:
                positions_a_fermer.append((pos, prix_actuel, f"SORTIE-TENDANCE ({variation:+.2f}%: {_why_t})", variation))
                continue
            print(f"  [TENDANCE] {sym} ({pos.get('strategie')}): {variation:+.2f}% | stop -{_sl_t}% objectif +{_tp_t}% | {_why_t}")
            continue
        if _essai_actif() and pos.get('strategie') == 'essai_bougies':
            _tp_check, _sl_check = pos.get("essai_tp", TAKE_PROFIT_PCT), pos.get("essai_sl", STOP_LOSS_PCT)  # essai: TP/SL fixes par marche
        # SL D'URGENCE ABSOLU: ferme a -0.8% quoi qu'il arrive (empeche les SL-RETARD)
        # SL normal a 0.5% est verifie en premier, celui-ci est le filet de securite
        if variation <= -_urg_seuil:
            # Simuler un ordre stop: fermer au seuil d'urgence avec 0.1% slippage
            _urg_price = prix_entree * (1 - _urg_seuil / 100.0) * (1 - 0.1 / 100.0)
            _urg_var = (_urg_price - prix_entree) / prix_entree * 100
            positions_a_fermer.append((pos, _urg_price, f"SL-URGENCE-ABSOLU (perte {_urg_var:+.1f}%, seuil -{_urg_seuil}%)", _urg_var))
            continue
        # TP RAPIDE HAUTE CONVICTION: ferme a +1.0% pour les positions 500 EUR
        # Ces positions sont des signaux tres forts -> encaisse vite le gain garanti
        if pos.get("haute_conviction") and variation >= 1.0:
            positions_a_fermer.append((pos, prix_actuel, f"TP-HAUTE-CONVICTION (+{variation:.1f}% >= 1.0%)", variation))
            continue
        # DETECTION POSITION PIEGEE: si la perte depasse le SL, le SL aurait du etre touche
        # Simuler un ordre stop-loss: fermer au prix du SL (avec 0.05% slippage)
        # Au lieu de fermer au prix en retard qui peut etre bien plus bas
        # SL ADAPTATIF PAR EVOLUTION: si la strategie est en declin, SL plus serre
        _sl_effectif = _sl_check
        try:
            import apprentissage_trader as ap
            _evo = ap.charger_learning().get("evolution_strategies", {}).get(pos.get("strategie", ""), {})
            if _evo.get("tendance", 0) == -1:  # strategie en declin
                _sl_effectif = _sl_check  # SL fixe, pas d'adaptatif (0.3% trop serre = bruit)
        except Exception:
            pass
        if variation <= -_sl_effectif:
            _sl_price = prix_entree * (1 - _sl_effectif / 100.0) * (1 - 0.05 / 100.0)
            _sl_var = (_sl_price - prix_entree) / prix_entree * 100
            _type_ferm = "perte" if _sl_var < 0 else "gain"
            positions_a_fermer.append((pos, _sl_price, f"SL-EXEC ({_type_ferm} {_sl_var:+.1f}%, SL={_sl_effectif}%)", _sl_var))
            continue
        # TP/SL: meta_tuning > constantes globales (tp_adaptatif IGNORE — poussait TP a 5%)
        if os.getenv('SCALPING', '0') == '1':
            _tp, _sl = TAKE_PROFIT_PCT, STOP_LOSS_PCT
        else:
            try:
                from meta_tuning import tp_sl_actif
                _tp, _sl = tp_sl_actif(sym)
            except Exception:
                _tp, _sl = TAKE_PROFIT_PCT, STOP_LOSS_PCT
        # CAPS DURS: TP max 1.5%, SL max 0.5% (jamais laisser monter plus)
        _tp = min(_tp, 1.5)
        _sl = min(_sl, 0.5)
        if pos.get("sl_risque"):
            _sl = float(pos["sl_risque"])
        if pos.get("tp_risque"):
            _tp = float(pos["tp_risque"])
        if _essai_actif() and pos.get('strategie') == 'essai_bougies':
            _tp, _sl = pos.get("essai_tp", TAKE_PROFIT_PCT), pos.get("essai_sl", STOP_LOSS_PCT)  # essai: TP/SL fixes par marche
        # TP DYNAMIQUE ATR: DESACTIVE — l'ATR poussait le TP a 4% (contre le TP 0.9% user)
        # Le TP vient de meta-tuning (0.9-1.5%) ou des constantes globales (0.9%)
        # === TP: ENCAISSE LES GAINS AU TAKE-PROFIT ===
        # Ferme la position des que le TP est atteint (au lieu d'etendre le TP)
        # BUG CRITIQUE CORRIGE: avant, le TP etait etendu (0.9->1.9->2.9...) au lieu de fermer
        # 26/10 : STOP SUIVEUR APRES L'OBJECTIF. Les meilleures journees (18/09 : +35 EUR sur 9 trades, 9 gagnants) venaient
        # de gains laisses courir a +3..+7 % derriere un stop suiveur. Ici il ne s'arme QU'UNE FOIS L'OBJECTIF ATTEINT :
        # on garantit au moins 90 % de l'objectif et on suit le pic a 0,5 x stop (mini 0,4 %). Il ne peut donc qu'ajouter
        # par rapport a une fermeture seche au TP. TRAILING_APRES_TP=0 dans .env pour revenir au TP sec.
        if (variation >= _tp or pos.get("pic_pct")) and pos.get("tp_risque") and _trailing_apres_tp():
            _pic = max(float(pos.get("pic_pct", 0.0) or 0.0), variation)
            pos["pic_pct"] = _pic
            _plancher = max(_tp * 0.9, _pic - max(0.5 * _sl, 0.4))
            if variation <= _plancher:
                positions_a_fermer.append((pos, prix_actuel, f"TP-SUIVI (objectif {_tp:.2f}% atteint, pic {_pic:+.2f}%, ferme a {variation:+.2f}%)", variation))
                continue
            print(f"  [TP-SUIVI] {sym}: objectif {_tp:.2f}% atteint, pic {_pic:+.2f}%, on laisse courir (plancher {_plancher:+.2f}%)")
            continue
        if variation >= _tp:
            positions_a_fermer.append((pos, prix_actuel, f"TP ({variation:+.2f}%, TP={_tp}%)", variation))
            continue
        # EXTEND_TP: desactive (EXTEND_SEUIL=999, jamais atteint)
        extend_actif = False
        # === SL FIXE (trailing/breakeven/tp-dynamique DESACTIVES — user request) ===
        # Le SL reste fixe a 0.5% (ou meta-tuning). Pas de trailing, pas de breakeven,
        # pas de TP dynamique. Simple: TP encaisse, SL coupe.
        _sl_price = prix_entree * (1 - _sl / 100.0)
        _sl_regle = "fixe"
        _var_pic = 0.0
        # Partial take-profit: DESACTIVE (PARTIAL_TP_SEUIL=999)
        # HARD STOP D'URGENCE: si la perte depasse 2x le SL, ferme immédiatement
        # (le SL-URGENCE-ABSOLU a -1.5% est deja verifie plus haut, celui-ci est le filet de securite final)
        if variation <= -(_sl * 2.0):
            _urg_sl = _sl * 2.0
            _urg_price = prix_entree * (1 - _urg_sl / 100.0) * (1 - 0.1 / 100.0)
            _urg_var = (_urg_price - prix_entree) / prix_entree * 100
            positions_a_fermer.append((pos, _urg_price, f"SL-URGENCE ({_urg_var:+.2f}%, SL={_sl}%)", _urg_var))
            continue
        # GESTION POSITION LIVE: analyse adaptative en temps réel
        try:
            from gestion_position_live import analyser_position_live
            _action, _raison = analyser_position_live(pos, prix_actuel)
            if _action == "FERMER":
                positions_a_fermer.append((pos, prix_actuel, f"LIVE-EXIT: {_raison}", variation))
                continue
            elif _action == "PARTIAL_TP" and not pos.get("partiellement_clote"):
                fermer_position_partielle(pf, pos, prix_actuel, 0.5, f"LIVE-PARTIAL: {_raison}", variation)
                print(f"  [LIVE] {sym}: {_raison}")
            elif _action == "TIGHTEN_SL":
                # Serrer le SL au breakeven ou plus proche du prix actuel
                _new_sl_pct = max(0.3, variation - (0.25 * float(pos["sl_risque"]) if pos.get("sl_risque") else 0.5))
                _new_sl_price = prix_actuel * (1 - _new_sl_pct / 100.0)
                if _new_sl_price > _sl_price:
                    _sl_price = _new_sl_price
                    _sl_regle = "live-tight"
                    print(f"  [LIVE] {sym}: SL resserré → {_new_sl_pct:.1f}% sous le prix actuel")
            elif _action == "HOLD":
                print(f"  [LIVE] {sym}: HOLD - {_raison}")
        except ImportError:
            pass
        except Exception as _e:
            print(f"  [LIVE] {sym}: erreur analyse ({_e})")
        # Fermeture au SL suiveur (1% sous le pic) — le seul point de sortie
        if prix_actuel <= _sl_price:
            positions_a_fermer.append((pos, prix_actuel, f"STOP-SUIVEUR (pic {_var_pic:+.1f}%, ferme a {variation:+.1f}%)", variation))
            continue
        # SORTIE PATTERN BOUGIE: ferme si un pattern baissier fort est detecte, mais seulement a partir de 75 % de
        # l'objectif de la position (avant : 0,8 % en dur -> coupait les gagnants a +1 % alors que l'objectif est 2:1)
        _seuil_pattern = 0.75 * float(pos["tp_risque"]) if pos.get("tp_risque") else 0.8
        if variation > _seuil_pattern:
            try:
                from indicateurs import detecter_patterns_bougies, historique_ohlcv
                _bougies_pos = historique_ohlcv(sym, "1h", 10)
                if _bougies_pos and len(_bougies_pos) >= 3:
                    _pats, _score_pats = detecter_patterns_bougies(_bougies_pos, nb=5)
                    if _score_pats <= -2:
                        _pats_str = ", ".join(_pats)
                        positions_a_fermer.append((pos, prix_actuel, f"PATTERN-SORTIE ({_pats_str}, gain {variation:+.1f}%)", variation))
                        continue
            except Exception:
                pass
        # Sortie intelligente: fermer si pattern baissier detecte (en profit)
        elif variation > 0 and os.getenv("SMART_EXIT", "0") == "1":
            try:
                from candlestick_learning import analyser_avec_apprentissage
                _se = analyser_avec_apprentissage(sym)
                if _se["direction"] == "bearish" and _se["score_apprentissage"] <= -0.3:
                    _pats = ", ".join(p["pattern"] for p in _se.get("patterns", []))
                    positions_a_fermer.append((pos, prix_actuel, f"SMART-EXIT ({_pats})", variation))
            except Exception:
                pass
        else:
            # FERMETURE INTELLIGENTE: position perdante qui stagne
            try:
                dt_ouv = datetime.strptime(pos.get("date_ouverture", ""), "%Y-%m-%d %H:%M")
                age_min = (maintenant - dt_ouv).total_seconds() / 60
                tp_pos = pos.get("tp", 2.0)
                sl_pos = pos.get("sl", -1.0)
                # Ne coupe que si: en perte leger + sous le plafond + pas proche du SL
                if (variation <= STAGNATION_PERTE_SEUIL 
                    and variation < STAGNATION_PLAFOND
                    and variation > STAGNATION_SL_PROCHE
                    and age_min >= STAGNATION_PERTE_DUREE):
                    # Check momentum: ne coupe pas si le momentum devient positif
                    _couper = True
                    try:
                        from gestion_position_live import _get_indicateurs
                        _indic_stag = _get_indicateurs(sym)
                        if _indic_stag:
                            _macd_l = _indic_stag.get("macd_line")
                            _sig_l = _indic_stag.get("signal_line")
                            _rsi_stag = _indic_stag.get("rsi")
                            # Momentum positif: MACD > signal → ne pas couper (rebond probable)
                            if _macd_l is not None and _sig_l is not None and _macd_l > _sig_l:
                                _couper = False
                            # RSI survente: rebond probable → ne pas couper
                            if _rsi_stag is not None and _rsi_stag < _indic_stag.get("seuil_survente", 35):
                                _couper = False
                    except Exception:
                        pass
                    if _couper:
                        raison = f"CUT-STAGNATION ({variation:+.2f}% apres {age_min:.0f}min, TP={tp_pos:+.1f}% SL={sl_pos:+.1f}%)"
                        positions_a_fermer.append((pos, prix_actuel, raison, variation))
                        continue
            except Exception:
                pass
            # Sortie par duree: UNIQUEMENT si la position est en gain SUFFISANT.
            # Anti-churn : on ne ferme pas a +0.05% car les frais (0.2% AR) =>
            # perte nette. On attend gain >= SEUIL_BENEFICE_MIN (0.30%).
            # Si en perte, on garde (elle attend TP/SL) -> evite de fermer a perte.
            try:
                dt_ouv = datetime.strptime(pos.get("date_ouverture", ""), "%Y-%m-%d %H:%M")
                age_min = (maintenant - dt_ouv).total_seconds() / 60
                # EXTEND: cap duree plus long (8h) pour laisser le TP etendu se realiser
                duree_min = EXTEND_DUREE_MAX if extend_actif else SORTIE_DUREE_MIN
                seuil_min = EXTEND_SEUIL if extend_actif else SEUIL_BENEFICE_MIN
                _stale_max = STALE_DUREE_MAX
                if pos.get("tp_risque"):
                    # position "triple barriere": on lui laisse le temps d'atteindre 2x le stop
                    _stale_max = int(os.getenv("STALE_H_ATR", "12")) * 60
                    duree_min = max(duree_min, int(float(pos.get("barriere_h") or 24) * 60))
                # RESPIRATION ADAPTATIVE: plus c'est gagnant, plus ça respire
                # (pour laisser le temps d'atteindre partial TP +1% / trailing / TP)
                if os.getenv("EXIT_AVANCE", "1") != "0":
                    if variation >= BREAKEVEN_SEUIL:        # >= 0.60% : protégé, respire 4h
                        duree_min = max(duree_min, DUREE_GAGNANT_MAX)
                    elif variation >= 0.45:                 # bon gain non protégé: respire 3h
                        duree_min = max(duree_min, DUREE_GAIN_PROGRESS)
                    elif variation >= SEUIL_BENEFICE_MIN:   # petit gain: respire 2h
                        duree_min = max(duree_min, DUREE_PETIT_GAIN)
                    # Bonus stratégie prouvée: +1h (laisse plus de temps aux stratégies qui gagnent)
                    if (sym, pos.get("strategie", "")) in _strats_prouvees:
                        duree_min += DUREE_BONUS_STRATEGIE
                # TIME-STOP STALE: position sous seuil depuis trop longtemps -> libère le capital
                # (fixe les positions bloquées plates, ex EURUSD à 0% qui n atteint jamais +0.30%)
                # ANTI-FRAIS: ne ferme pas si le gain net apres frais est negatif
                # (frais 0.2% AR). Ferme seulement si variation > 0.2% ou perte > -1%
                if age_min >= _stale_max and variation < seuil_min:
                    # 11/11/2026 : une position « triple barriere » a un stop 2 x ATR et une barriere de temps ; la couper a -1 %
                    # apres 12 h etait un second stop cache plus serre que le vrai (sorties « Temps » a -1 % alors que les sorties
                    # a la barriere 24 h sont en moyenne positives, +0,81 %). On ne coupe plus un perdant avant son stop/barriere.
                    if variation >= 0.2 or (variation <= -1.0 and not pos.get("tp_risque")):
                        positions_a_fermer.append((pos, prix_actuel, f"TEMPS-stale ({variation:+.2f}%)", variation))
                    else:
                        print(f"  [ANTI-FRAIS] {sym}: garde position ({variation:+.2f}%) - gain net apres frais negatif")
                elif age_min >= duree_min and variation >= seuil_min:
                    positions_a_fermer.append((pos, prix_actuel, f"TEMPS+benefice ({variation:+.2f}%)", variation))
            except Exception:
                pass
    for pos, prix, raison, var in positions_a_fermer:
        fermer_position(pf, pos, prix, raison, var)
    return len(positions_a_fermer) > 0

def fermer_position_partielle(pf, position, prix_actuel, fraction, raison, variation):
    """Clôture une FRACTION de la position (partial take-profit).
    Réalise le gain sur la partie vendue, réduit quantité + cost-basis,
    garde la position OUVERTE (le reste ride le trailing stop)."""
    if fraction <= 0 or fraction >= 1.0:
        return
    quantite_vendue = position.get("quantite", position.get("montant_eur", 0) / position.get("prix_entree", 1)) * fraction
    if quantite_vendue <= 0:
        return
    montant_recu = quantite_vendue * prix_actuel
    frais = montant_recu * FRAIS_TRANSACTION
    pf["liquidites"] += montant_recu - frais
    pf["total_frais"] += frais
    cout_partie = position["montant_eur"] * fraction   # cost-basis de la partie vendue
    gain = (montant_recu - frais) - cout_partie
    # réduit la position (le reste reste ouvert)
    position["quantite"] -= quantite_vendue
    position["montant_eur"] -= cout_partie
    position["partiellement_clote"] = True
    trade = {
        "symbole": position["symbole"],
        "nom": position.get("nom", position["symbole"]),
        "marche": position.get("marche", "?"),
        "prix_entree": position["prix_entree"],
        "prix_sortie": prix_actuel,
        "quantite": quantite_vendue,
        "montant_eur": cout_partie,
        "gain_eur": gain,
        "variation_pct": variation,
        "raison": raison,
        "signal_raison": position.get("signal_raison", ""),
        "strategie": position.get("strategie", position.get("source", "")),
        "source": position.get("source", "") + "_PARTIAL",
        "frais_total": position.get("frais_entree", position.get("montant_eur", 0) * 0.002) * fraction + frais,
        "date_ouverture": position["date_ouverture"],
        "date_fermeture": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    pf["trades_fermes"].append(trade)
    print(f"  [PARTIAL-TP] {position['symbole']}: {fraction*100:.0f}% @ {variation:+.2f}% (gain {gain:+.2f}€) | reste {position['quantite']:.6f} en position")


def fermer_position(pf, position, prix_actuel, raison, variation):
    # KRAKEN VIRTUEL: rejoue la vente aux conditions reelles Kraken (toute position crypto)
    if position.get("marche", "crypto") in ("crypto", "?"):
        try:
            import kraken_paper as _kp
            _kp.fermer_shadow(position, raison)
        except Exception as _e:
            print(f"  [KRAKEN-VIRTUEL] indisponible: {_e}")
    montant_recu = position.get("quantite", position.get("montant_eur", 0) / position.get("prix_entree", 1)) * prix_actuel
    frais = montant_recu * FRAIS_TRANSACTION
    pf["liquidites"] += montant_recu - frais
    pf["total_frais"] += frais
    gain = (montant_recu - frais) - position["montant_eur"]
    # JOURNAL DES ERREURS + REGISTRE (jamais remis a zero)
    try:
        import journal_erreurs as _je
        _je.enregistrer_fermeture(position, prix_actuel, raison, gain)
    except Exception as _e:
        print(f"  [JOURNAL] erreur: {_e}")
    trade = {
        "symbole": position["symbole"],
        "nom": position.get("nom", position["symbole"]),
        "marche": position.get("marche", "?"),
        "prix_entree": position["prix_entree"],
        "prix_sortie": prix_actuel,
        "quantite": position.get("quantite", position.get("montant_eur", 0) / position.get("prix_entree", 1)),
        "montant_eur": position["montant_eur"],
        "gain_eur": gain,
        "variation_pct": variation,
        "raison": raison,
        # Phase 6 (journal audite) : raison d'ouverture (strategie utilisee)
        "signal_raison": position.get("signal_raison", ""),
        "strategie": position.get("strategie", position.get("source", "")),
        "source": position.get("source", ""),
        "frais_total": position.get("frais_entree", position.get("montant_eur", 0) * 0.002) + frais,
        "date_ouverture": position["date_ouverture"],
        "date_fermeture": datetime.now().strftime("%Y-%m-%d %H:%M"),
        # contexte d'entree + stop/objectif conserves dans le trade ferme (apprentissage, meta-modele, registre par regime)
        "contexte": position.get("contexte"),
        "sl_risque": position.get("sl_risque"),
        "tp_risque": position.get("tp_risque"),
    }
    pf["historique"].append(trade)
    # Phase 2: suit les trades fermes pour le circuit breaker (perte journaliere)
    pf.setdefault("trades_fermes", []).append(trade)
    try:
        import registre_strategies as _rs
        _rs.mettre_a_jour(pf["trades_fermes"], verbose=True)
    except Exception as _e:
        print(f"  [REGISTRE] erreur: {_e}")
    # Copie durable dans SQLite (jamais bloquant, jamais efface)
    try:
        import etat_sqlite as _es
        _es.sync_trade(trade, "live")
    except Exception as _e:
        print(f"  [SQLITE] erreur: {_e}")
    pf["positions"].remove(position)
    # Circuit breaker: track pertes consecutives
    if gain < 0:
        pf["pertes_consecutives"] = pf.get("pertes_consecutives", 0) + 1
    else:
        pf["pertes_consecutives"] = 0
    # Phase 2: met a jour le pic de capital pour le drawdown scaler
    _cap_total = pf["liquidites"] + sum(p.get("montant_eur", 0) for p in pf.get("positions", []))
    pf["pic_capital"] = max(pf.get("pic_capital", pf.get("capital_initial", 1000.0)), _cap_total)
    print(f"  [{raison}] {position.get('nom',position['symbole'])} @ {prix_actuel:.2f} | var {variation:+.2f}% | gain {gain:+.2f} EUR")
    notify_ifft("Paper Trade fermeture", f"{raison} {position.get('nom','?')} var {variation:+.2f}%")
    # Apprentissage bougies: enregistre le résultat du pattern pour apprendre
    try:
        _pi = position.get("pattern_bougie")
        if _pi and _pi.get("patterns"):
            from candlestick_learning import enregistrer_resultat
            for _pat in _pi["patterns"]:
                enregistrer_resultat(_pat["pattern"], position["symbole"], variation, _pat["direction"])
            print(f"  [BOUGIES] Apprentissage enregistré pour {position['symbole']}")
    except Exception:
        pass
    # === APPRENTISSAGE TRADER: analyser le trade ferme pour apprendre ===
    try:
        import apprentissage_trader as ap
        trades = pf.get("trades_fermes", [])
        if trades and len(trades) % 5 == 0:
            ap.analyser_trades(trades)
            print(f"  [LEARNING] Apprentissage mis a jour ({len(trades)} trades analyses)")
    except Exception as e:
        print(f"  [LEARNING] Erreur: {e}")
    # === PROFESSEUR VIRTUEL: enregistrer le trade pour apprentissage ===
    try:
        if position.get("source") == "professeur_virtuel":
            import professeur_virtuel as prof
            prof.enregistrer_trade_prof(
                position["symbole"],
                position.get("strategie", "inconnu"),
                gain,
                variation
            )
            print(f"  [PROF] Apprentissage professeur: {position['symbole']} {position.get('strategie','?')} = {gain:+.2f}EUR")
    except Exception as e:
        print(f"  [PROF] Erreur apprentissage: {e}")
    # === TRADER PRO: apprendre du resultat du trade ===
    try:
        import trader_pro as tp_module
        score_pro = position.get("score_pro", 0)
        if score_pro != 0:
            tp_module.apprendre_erreur(position["symbole"], score_pro, gain, position.get("facteurs_pro", {}))
            print(f"  [PRO] Apprentissage: {position['symbole']} resultat={gain:+.2f}€ (score initial {score_pro:+.1f})")
    except Exception as e:
        print(f"  [PRO] Erreur apprentissage: {e}")
    # === MASTER TRADERS: apprendre du resultat du trade ===
    try:
        import master_traders as mt
        score_mt = position.get("score_maitres", 0)
        if score_mt != 0:
            votes = {k: v for k, v in position.items() if k.startswith("vote_")}
            mt.apprendre_trade(position["symbole"], score_mt, gain, votes or None)
            print(f"  [MAITRES] Apprentissage: {position['symbole']} resultat={gain:+.2f}€ (consensus {score_mt:+.2f})")
    except Exception as e:
        print(f"  [MAITRES] Erreur apprentissage: {e}")
    # === MASTER TRADERS: ameliorer les parametres des strategies ===
    try:
        import master_traders as mt
        _, ameliorations = mt.ameliorer_strategies()
        if ameliorations and ameliorations != "Aucune amelioration necessaire":
            print(f"  [MAITRES] Strategies ameliorees: {ameliorations}")
    except Exception as e:
        print(f"  [MAITRES] Erreur amelioration: {e}")
    # === AUTO-EVOLUTION: memoriser le trade dans la memoire profonde ===
    try:
        import auto_evolution as ae
        conditions = {
            "score_maitres": position.get("score_maitres", 0),
            "intel_score": position.get("intel_score", 0),
            "mtf_confirmation": 1 if position.get("mtf_confirmation") == "CONFIRME_ACHAT" else 0,
            "fear_greed": position.get("intel_fg", 50),
        }
        ae.memoriser_trade(
            symbole=position["symbole"],
            strategie=position.get("strategie", ""),
            gain=gain,
            gain_pct=variation,
            conditions=conditions,
            pattern_bougie=position.get("pattern_bougie", ""),
            regime=position.get("intel_regime", ""),
            fear_greed=position.get("intel_fg", 50),
        )
        # Mettre a jour le fitness de la strategie dans le genome
        genome = ae.charger_genome()
        strat_nom = position.get("strategie", "")
        for s in genome.get("strategies", []):
            if s.get("nom", "") in strat_nom or strat_nom in s.get("nom", ""):
                s["trades"] += 1
                if gain > 0:
                    s["gagnants"] += 1
                s["pnl"] += gain
                break
        ae.sauver_genome(genome)
    except Exception as e:
        print(f"  [EVOL] Erreur memoire: {e}")

# ============================================
# CYCLE PRINCIPAL
# ============================================
def _trailing_apres_tp():
    try:
        from config_env import lire
        return str(lire("TRAILING_APRES_TP", "1")).strip().lower() not in ("0", "false", "non", "off")
    except Exception:
        return os.getenv("TRAILING_APRES_TP", "1") not in ("0", "false", "non", "off")


def _essai_actif():
    return datetime.now(timezone.utc) < ESSAI_FIN_UTC


def _marche_mt_ouvert(sym):
    """True si le marche MetaTrader est ouvert (UTC). Ferme le week-end.
    Forex/or: dim 22h -> ven 21h. Indices: seances cash (S&P/Nasdaq 13h30-20h, DAX 7h-15h30)."""
    now = datetime.now(timezone.utc)
    j, h, m = now.weekday(), now.hour, now.minute
    hm = h + m / 60
    cfg = MARCHES_MT_ESSAI.get(sym, {})
    if cfg.get("marche") in ("forex", "matiere"):
        if j == 5: return False
        if j == 6 and hm < 22: return False
        if j == 4 and hm >= 21: return False
        return True
    if cfg.get("marche") == "indice":
        if j >= 5: return False
        if sym == "^GDAXI": return 7 <= hm < 15.5
        return 13.5 <= hm < 20
    return False


def _essai_mt_ok(sym):
    """Entree MT autorisee: marche ouvert ET pas le vendredi apres 18h UTC (anti-gap week-end).
    Les positions MT de l'essai ne doivent pas passer le week-end."""
    if not _marche_mt_ouvert(sym):
        return False
    now = datetime.now(timezone.utc)
    if now.weekday() == 4 and now.hour >= 18:
        return False
    return True


# Pendant l'essai, les marches MetaTrader rejoignent la liste des actifs suivis
if _essai_actif():
    for _s, _c in MARCHES_MT_ESSAI.items():
        MARCHES_PAPER.setdefault(_s, {"nom": _c["nom"], "marche": _c["marche"], "source": _c["source"]})

# Univers Kraken (11/12/2026) : au demarrage, les candidates d'hier et les positions ouvertes sur ces cryptos
# retrouvent leur place dans la liste, sans appel reseau (sinon le controle rapide des stops ne les verrait pas).
try:
    import univers_kraken as _uk_demarrage
    _uk_demarrage.rafraichir(MARCHES_PAPER, None, reseau=False)
except Exception as _e_uk:
    print(f"  [UNIVERS KRAKEN] Erreur au demarrage: {_e_uk}")


def _tick_essai(pf):
    """Mode essai: verifie les sorties puis ouvre 1 trade toutes les 2 min
    sur la crypto qui a le meilleur biais bougies (> 0)."""
    _reste = ESSAI_FIN_UTC - datetime.now(timezone.utc)
    print(f"  [ESSAI] Mode essai actif (fin dans {_reste.days}j {_reste.seconds//3600}h) - 1 trade / {ESSAI_INTERVALLE_MIN} min")
    prix = tous_les_prix()
    if not prix:
        print("Impossible de recuperer les prix.")
        return
    verifier_sorties(pf, prix)
    # Positions MT: fermeture forcee avant la cloture du marche (jamais de week-end/nuit)
    try:
        _now = datetime.now(timezone.utc); _hm = _now.hour + _now.minute / 60
        for _p in list(pf["positions"]):
            _s = _p["symbole"]
            if _s not in MARCHES_MT_ESSAI or _s not in prix:
                continue
            _m = MARCHES_MT_ESSAI[_s]["marche"]
            _fermer = False
            if _m == "indice":
                _fermer = (_hm >= 15.25) if _s == "^GDAXI" else (_hm >= 19.75)
                _fermer = _fermer or not _marche_mt_ouvert(_s)
            else:  # forex / or: avant la fermeture du vendredi 21h UTC
                _fermer = (_now.weekday() == 4 and _hm >= 20.5) or _now.weekday() == 5
            if _fermer:
                _px = prix[_s]
                _var = (_px - _p["prix_entree"]) / _p["prix_entree"] * 100
                fermer_position(pf, _p, _px, f"MT-CLOTURE-MARCHE ({_var:+.2f}%)", _var)
    except Exception as _e:
        print(f"  [ESSAI] cloture MT erreur: {_e}")
    try:
        _ouvrir_trade_essai(pf, prix)
    except Exception as e:
        print(f"  [ESSAI] erreur: {e}")
    pf["dernier_tick"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    sauver_portefeuille(pf)
    afficher_solde(pf, prix)


def _ouvrir_trade_essai(pf, prix):
    _dernier = pf.get("essai_dernier_achat")
    if _dernier:
        try:
            _ecoule = (datetime.now() - datetime.strptime(_dernier, "%Y-%m-%d %H:%M:%S")).total_seconds() / 60
            if _ecoule < ESSAI_INTERVALLE_MIN:
                print(f"  [ESSAI] Prochain trade dans {ESSAI_INTERVALLE_MIN - _ecoule:.1f} min")
                return False
        except Exception:
            pass
    if len(pf["positions"]) >= MAX_POSITIONS:
        print(f"  [ESSAI] {len(pf['positions'])} positions ouvertes (max {MAX_POSITIONS}) -> attente d'une fermeture")
        return False
    if pf["liquidites"] - ESSAI_MONTANT < LIQUIDITE_MIN:
        print(f"  [ESSAI] Liquidites {pf['liquidites']:.0f}EUR: pas assez pour {ESSAI_MONTANT:.0f}EUR en gardant {LIQUIDITE_MIN:.0f}EUR -> attente")
        return False
    import indicateurs as _ind
    import bougies_patterns as _bp
    # Garde BTC: pas d'achat si BTC baisse sur l'heure (un jour de chute, tout tombe)
    try:
        _bb = _ind.historique_ohlcv('BTCUSDT', '1h', 3)
        if _bb and len(_bb) >= 2:
            _var_btc = (_bb[-1]['cloture'] - _bb[-2]['cloture']) / _bb[-2]['cloture'] * 100
            _var_bougie = (_bb[-1]['cloture'] - _bb[-1]['ouverture']) / _bb[-1]['ouverture'] * 100
            if _var_btc < -0.3 or _var_bougie < -0.3:
                print(f"  [ESSAI] BTC baisse sur l'heure ({_var_btc:+.2f}% / bougie {_var_bougie:+.2f}%) -> pas d'achat ce cycle")
                return False
    except Exception:
        pass
    _detenus = {p["symbole"] for p in pf["positions"]}
    _meilleur = None
    for sym, px in prix.items():
        cfg = MARCHES_PAPER.get(sym, {})
        if sym in _detenus or not px or px <= 0:
            continue
        if cfg.get("marche") != "crypto" and not (sym in MARCHES_MT_ESSAI and _essai_mt_ok(sym)):
            continue
        try:
            _b = _ind.historique_ohlcv(sym, "1h", 30)
            if not _b or len(_b) < 10:
                continue
            _r = _bp.analyser_patterns(_b)
        except Exception:
            continue
        _biais = _r.get("biais", 0)
        if _biais >= ESSAI_BIAIS_MIN and (_meilleur is None or _biais > _meilleur[1]):
            _meilleur = (sym, _biais, _r.get("patterns", []), px)
    if not _meilleur:
        _mt_ouverts = [s for s in MARCHES_MT_ESSAI if _essai_mt_ok(s)]
        print(f"  [ESSAI] Aucun actif avec un biais bougies >= {ESSAI_BIAIS_MIN} (crypto + {len(_mt_ouverts)} marches MT ouverts) -> pas de trade ce cycle")
        return False
    sym, biais, pats, px = _meilleur
    montant = ESSAI_MONTANT
    frais = montant * FRAIS_TRANSACTION
    quantite = (montant - frais) / px
    pf["liquidites"] -= montant
    pf["total_frais"] = pf.get("total_frais", 0) + frais
    nom = MARCHES_PAPER.get(sym, {}).get("nom", sym)
    _mt = MARCHES_MT_ESSAI.get(sym)
    _tp_e = _mt["tp"] if _mt else TAKE_PROFIT_PCT
    _sl_e = _mt["sl"] if _mt else STOP_LOSS_PCT
    _marche_e = _mt["marche"] if _mt else "crypto"
    raison = f"essai bougies{' MT' if _mt else ''}: biais {biais:+.2f} ({', '.join(pats) or 'aucun pattern nomme'}) TP {_tp_e}% SL {_sl_e}%"
    pf["positions"].append({
        "symbole": sym, "nom": nom, "marche": _marche_e,
        "essai_tp": _tp_e, "essai_sl": _sl_e,
        "prix_entree": px, "quantite": quantite, "montant_eur": montant,
        "frais_entree": frais,
        "date_ouverture": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "signal_raison": raison, "source": "essai_bougies", "strategie": "essai_bougies",
        "pattern_bougie": {"biais": biais, "patterns": pats},
        "tp_adaptatif": _tp_e, "sl_adaptatif": _sl_e,
    })
    pf["essai_dernier_achat"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"  [ACHAT] [ESSAI] {nom} @ {px:.4f} | {montant:.0f} EUR | {raison}")
    # KRAKEN VIRTUEL: rejoue l'achat aux conditions reelles Kraken (0 ordre reel, 0 cle API)
    if _marche_e == "crypto":
        try:
            import kraken_paper as _kp
            _kp.ouvrir_shadow(pf["positions"][-1])
        except Exception as _e:
            print(f"  [KRAKEN-VIRTUEL] indisponible: {_e}")
    try:
        from telegram_alerte import envoyer as _tg
        _tg(f"🧪 Essai: position ouverte\nActif: {nom}\nPrix: {px:.4f} | {montant:.0f} EUR\n{raison}")
    except Exception:
        pass
    return True


def _labo_observer_sans_ouvrir():
    """Pendant une fenetre interdite le bot n'ouvre rien, mais il continue de regarder : toutes les LABO_FENETRE_MIN
    minutes il calcule les signaux et les confie au laboratoire comme trades virtuels (contexte 'fenetre_interdite').
    C'est ce qui permettra de mesurer si la fenetre protege vraiment. N'ouvre, ne ferme et ne modifie rien."""
    try:
        import laboratoire as _lab
        if not _lab.doit_observer_hors_ouverture():
            return
        prix = tous_les_prix()
        if not prix:
            return
        signaux = []
        try:
            import signaux_gagnants as sg
            signaux += list(sg.generer_signaux_gagnants(prix, MARCHES_PAPER) or [])
        except Exception:
            pass
        try:
            import professeur_virtuel as prof
            signaux += list(prof.generer_signaux_professeur(prix, MARCHES_PAPER) or [])
        except Exception:
            pass
        try:
            signaux += list(analyser_signaux_tendance(prix) or [])
        except Exception:
            pass
        if not signaux:                 # meme repli que le cycle normal : les indicateurs techniques (pas l'IA)
            try:
                signaux = list(analyser_signaux_techniques(prix) or [])
            except Exception:
                pass
        n = _lab.observer(signaux, prix, contexte="fenetre_interdite")
        print(f"  [LABO] fenetre interdite : {len(signaux)} signal(aux) regarde(s), {n} nouveau(x) trade(s) virtuel(s), aucune ouverture")
    except Exception as _e:
        print(f"  [LABO] observation: {_e}")


def tick():
    pf = charger_portefeuille()
    if not pf:
        print("Portefeuille non initialise. Lance 'python paper_trading.py init' d'abord.")
        return
    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Verification des prix...")
    # === SCANNER D'ETOILES FILANTES ===
    # Scanne les top gainers et ajoute les meilleures cryptos au bot
    try:
        import scanner_etoiles as se
        se.nettoyer_etoiles(MARCHES_PAPER, max_age_minutes=180)
        se.scanner_et_ajouter(MARCHES_PAPER, max_ajout=3)
    except Exception as e:
        print(f"  [SCANNER] Erreur: {e}")
    # === UNIVERS KRAKEN (11/12/2026) : les autres cryptos de Kraken en hausse sur 28 jours, pour hausse_hebdo ===
    # Un seul passage reseau par jour ; le reste du temps, aucun appel. Coupure : UNIVERS_KRAKEN=0 dans .env.
    try:
        import univers_kraken as _uk
        _uk.rafraichir(MARCHES_PAPER, [_p.get("symbole") for _p in pf.get("positions", [])])
    except Exception as e:
        print(f"  [UNIVERS KRAKEN] Erreur: {e}")
    # === APPRENTISSAGE DES ERREURS: seed unique + verification des stops 2h apres ===
    try:
        import journal_erreurs as _je
        _je.initialiser_depuis_historique()
        _je.verifier_stops_serres()
    except Exception as _e:
        print(f"  [JOURNAL] erreur: {_e}")
    # === CERVEAU: evalue ses propres decisions 4h apres (calibration de la confiance) ===
    try:
        import cerveau as _cv
        _cv.evaluer_decisions()
    except Exception as _e:
        print(f"  [CERVEAU] evaluation: {_e}")
    # === PORTE: juge 8h apres chaque passage (ouvert ou bloque) -> ce que chaque filtre a evite / coute ===
    try:
        import porte_entree as _pe
        _pe.evaluer_contrefactuel()
    except Exception as _e:
        print(f"  [PORTE] evaluation: {_e}")
    # === ENTONNOIR: juge 8h apres chaque veto des couches en amont de la porte -> desarme celles qui coutent (11/11) ===
    try:
        import entonnoir as _en
        _en.juger()
        _des = _en.desarmees()
        if _des:
            print(f"  [ENTONNOIR] couches desarmees (mesurees nuisibles) : {', '.join(_des)}")
    except Exception as _e:
        print(f"  [ENTONNOIR] evaluation: {_e}")
    # === LABORATOIRE (22/11) : juge les trades virtuels arrives a terme, puis donne le droit d'ouvrir (probation) aux
    # strategies prouvees en observation. LABO=0 coupe tout, LABO_AUTO=0 garde l'observation sans promotion. ===
    try:
        import laboratoire as _lab
        _lab.juger()
        _lab.promouvoir()
    except Exception as _e:
        print(f"  [LABO] evaluation: {_e}")
    # === FIN D'ESSAI: ferme les positions MetaTrader restantes (plus de prix hors essai) ===
    if not _essai_actif():
        for _p in list(pf.get("positions", [])):
            if _p.get("symbole") in MARCHES_MT_ESSAI:
                try:
                    _px = prix_yahoo(_p["symbole"])
                    if _px:
                        _v = (_px - _p["prix_entree"]) / _p["prix_entree"] * 100
                        fermer_position(pf, _p, _px, f"ESSAI-FIN (marche MT, {_v:+.2f}%)", _v)
                        sauver_portefeuille(pf)
                except Exception as _e:
                    print(f"  [ESSAI-FIN] {_p.get('symbole')}: {_e}")

    # === RISK MANAGEMENT AVANCE ===
    # 1. Perte journaliere max
    trades_aujourdhui = [t for t in pf.get("trades_fermes", []) if t.get("date_fermeture", "").startswith(datetime.now().strftime("%Y-%m-%d"))]
    pnl_jour = sum(t.get("gain_eur", 0) for t in trades_aujourdhui)
    capital_actuel = pf["liquidites"] + sum(p.get("montant_eur", 0) for p in pf.get("positions", []))
    if capital_actuel > 0 and pnl_jour < -(capital_actuel * PERTE_JOUR_MAX_PCT / 100):
        print(f"  [RISK] Perte journaliere {pnl_jour:.2f}EUR > -{PERTE_JOUR_MAX_PCT}% -> STOP TRADING")
        return
    # MODE ESSAI: court-circuite toutes les autres securites et le pipeline normal
    if _essai_actif():
        _tick_essai(pf)
        return
    # 2. Circuit breaker 3 pertes consecutives
    _cb = pf.get("circuit_breaker", {})
    if not isinstance(_cb, dict):
        _cb = {}
    pertes_consec = _cb.get("consecutive_losses", pf.get("pertes_consecutives", 0))
    if pertes_consec >= CIRCUIT_BREAKER_CONSECUTIF:
        print(f"  [RISK] Circuit breaker: {pertes_consec} pertes consecutives -> PAUSE")
        return
    # 2b. ANTI-CASCADE: si 3+ SL dans la derniere heure, pause 2h
    sl_derniere_heure = [t for t in trades_aujourdhui if 'SL' in t.get('raison', '') and _minutes_depuis(t.get('date_fermeture', '')) < 60]
    if len(sl_derniere_heure) >= 3:
        print(f"  [RISK] ANTI-CASCADE: {len(sl_derniere_heure)} SL dans la derniere heure -> PAUSE 2h")
        return
    # 3. Fenetres horaires interdites : source unique = porte d'entree (PORTE_FENETRES_UTC)
    try:
        import porte_entree as _pe_h
        _b, _why = _pe_h.fenetre_interdite()
        if _b:
            print(f"  [RISK] fenetre interdite ({_why}) -> skip nouveaux trades")
            _labo_observer_sans_ouvrir()
            return
    except Exception:
        pass
    # 4. Limite trades par jour
    if len(trades_aujourdhui) >= MAX_TRADES_PAR_JOUR:
        print(f"  [RISK] Max {MAX_TRADES_PAR_JOUR} trades/jour atteint -> skip")
        return
    prix = tous_les_prix()
    if not prix:
        print("Impossible de recuperer les prix.")
        return
    # Stocke l'historique des prix pour les filtres MTF/PULLBACK
    try:
        import historique_prix as hp
        hp.stocker_prix(prix)
    except Exception:
        pass
    print(f"Prix recuperes ({len(prix)} actifs):")
    # Groupe par marche pour l'affichage
    par_marche = {}
    for s, p in prix.items():
        m = MARCHES_PAPER.get(s, {}).get("marche", "?")
        if m not in par_marche:
            par_marche[m] = []
        par_marche[m].append((s, p))
    for marche, items in par_marche.items():
        print(f"  [{marche}]")
        for s, p in items:
            nom = MARCHES_PAPER.get(s, {}).get("nom", s)
            print(f"    {nom}: {p:.2f}")

    print("\nVerification des positions ouvertes...")
    verifier_sorties(pf, prix)

    if len(pf["positions"]) < MAX_POSITIONS or _places_hebdo():
        from collections import Counter
        nb_par_actif = Counter(pos["symbole"] for pos in pf["positions"])
        nb_positions_avant = len(pf["positions"])  # pour le stagger
        # === PROFESSEUR VIRTUEL: strategies des meilleurs traders du monde ===
        print("\nProfesseur Virtuel (Joe007, Cyclop, Downshift Rider)...")
        signaux_prof = []
        try:
            import professeur_virtuel as prof
            signaux_prof = prof.generer_signaux_professeur(prix, MARCHES_PAPER)
        except Exception as e:
            print(f"    Professeur indisponible: {e}")
        print("\nStrategies de tendance (Donchian 20 / TSMOM 20-90 j)...")
        signaux_tendance = []
        try:
            signaux_tendance = analyser_signaux_tendance(prix)
        except Exception as e:
            print(f"    Tendance indisponible: {e}")
        # Professeur Hyperliquid (10/11/2026) : les meilleurs traders verifies sur chaine. Il n'ouvre rien : il rafraichit
        # ses lectures en arriere-plan (positions 15 min, cohorte 6 h), vote, et le cerveau le lit. PROF_HYPERLIQUID=0 coupe.
        try:
            import professeur_hyperliquid as _hl
            if _hl._actif():
                _hl.rafraichir_si_besoin([s for s in prix if MARCHES_PAPER.get(s, {}).get("marche", "crypto") == "crypto"])
                print("\n    " + _hl.resume_court(list(prix.keys())))
        except Exception as e:
            print(f"    Hyperliquid indisponible: {e}")
        print("\nAnalyse strategies gagnantes (backtest reel)...")
        signaux_gagnants = []
        try:
            import signaux_gagnants as sg
            signaux_gagnants = sg.generer_signaux_gagnants(prix, MARCHES_PAPER)
        except Exception as e:
            print(f"    Module signaux_gagnants indisponible: {e}")
        tous_signaux = list(signaux_gagnants)
        # Ajouter les signaux du Professeur Virtuel (priorite: les 2 sources coexistent)
        if signaux_prof:
            tous_signaux = list(signaux_prof) + tous_signaux
        if signaux_tendance:
            tous_signaux = list(signaux_tendance) + tous_signaux
        # Fallback: si aucune strategie gagnante ne signale, on utilise les indicateurs techniques
        if not tous_signaux:
            print("\nAucun signal gagnant -> indicateurs techniques...")
            signaux_techniques = analyser_signaux_techniques(prix)
            tous_signaux = signaux_techniques
        # En dernier recours: l'IA (rare)
        if not tous_signaux:
            print("\nAucun signal technique -> analyse IA (fallback)...")
            signaux_ia = analyser_signaux_ia(prix)
            tous_signaux = signaux_ia
        # LABORATOIRE : chaque signal brut, avant tout filtre et quel que soit son droit d'ouverture, devient un trade
        # virtuel juge plus tard (laboratoire.py). Aucune influence sur la suite du cycle.
        try:
            import laboratoire as _lab_o
            _lab_o.observer(tous_signaux, prix)
        except Exception:
            pass
        # BANC D'ENTRAINEMENT (13/12/2026) : une position VIRTUELLE toutes les 2 minutes, dans un carnet a part
        # (banc_essai.py). Ne lit ni n'ecrit le portefeuille, n'ouvre aucun ordre. Coupure : BANC=0 dans .env.
        try:
            import banc_essai as _banc
            _banc.tic(tous_signaux, prix)
        except Exception:
            pass
        if tous_signaux:
            # Les signaux du Professeur Virtuel bypassent l'apprentissage (strategies nouvelles)
            _signaux_prof_avant = [s for s in tous_signaux if _saute_couches(s)]
            _signaux_autres_avant = [s for s in tous_signaux if not _saute_couches(s)]
            # === APPRENTISSAGE: filtrer les signaux avec l'apprentissage ===
            try:
                import apprentissage_trader as ap
                signaux_avant_app = len(_signaux_autres_avant)
                _avant_app = list(_signaux_autres_avant)
                _signaux_autres_avant = ap.filtrer_signaux_avec_apprentissage(_signaux_autres_avant)
                if len(_signaux_autres_avant) < signaux_avant_app:
                    print(f"  [APPRENTISSAGE] {signaux_avant_app - len(_signaux_autres_avant)} signaux filtres")
                _signaux_autres_avant = _entonnoir_appliquer("apprentissage", _avant_app, _signaux_autres_avant, prix)
            except Exception as e:
                print(f"    Apprentissage indisponible: {e}")
            tous_signaux = _signaux_autres_avant + _signaux_prof_avant
            # FALLBACK: si tous les signaux non-prof sont bloques par l'apprentissage,
            # utiliser les indicateurs techniques (pattern_reversal, etc.)
            if not tous_signaux:
                print("  Tous bloques -> indicateurs techniques (fallback)...")
                signaux_techniques = analyser_signaux_techniques(prix)
                if signaux_techniques:
                    try:
                        import apprentissage_trader as ap
                        signaux_techniques = ap.filtrer_signaux_avec_apprentissage(signaux_techniques)
                    except Exception:
                        pass
                    tous_signaux = signaux_techniques
            # === TRADER PRO: score multi-facteurs comme un pro ===
            # Les signaux du Professeur Virtuel bypassent les filtres en aval
            # (strategies backtestees, score deja calcule par le professeur)
            _signaux_prof_passe = [s for s in tous_signaux if _saute_couches(s)]
            _signaux_non_prof = [s for s in tous_signaux if not _saute_couches(s)]
            tous_signaux = _signaux_non_prof  # les signaux du prof sont mis de cote
            try:
                import trader_pro as tp_module
                signaux_pro = []
                for sig in tous_signaux:
                    sym = sig.get("symbole", "")
                    prix_sig = sig.get("prix_entree", 0)
                    if not sym or not prix_sig:
                        signaux_pro.append(sig)
                        continue
                    score_pro, details_pro, reco_pro, params_pro = tp_module.score_opportunite(sym, prix_sig)
                    sig["score_pro"] = score_pro
                    sig["score_pro_details"] = details_pro
                    sig["reco_pro"] = reco_pro
                    if params_pro.get("tp"):
                        sig["tp_optimal_pro"] = params_pro["tp"]
                    if params_pro.get("sl"):
                        sig["sl_optimal_pro"] = params_pro["sl"]
                    if reco_pro in ["ACHAT", "ACHAT_FORT", "ATTENDRE"]:
                        if reco_pro == "ACHAT_FORT":
                            sig["score"] = sig.get("score", 0) + 3
                            print(f"  [PRO] {sym}: ACHAT_FORT (score {score_pro:+.1f})")
                        elif reco_pro == "ACHAT":
                            sig["score"] = sig.get("score", 0) + 1
                            print(f"  [PRO] {sym}: ACHAT (score {score_pro:+.1f})")
                        else:
                            print(f"  [PRO] {sym}: NEUTRE - laisse passer (score {score_pro:+.1f})")
                        signaux_pro.append(sig)
                    else:
                        print(f"  [PRO] {sym}: SKIP - {reco_pro} (score {score_pro:+.1f})")
                tous_signaux = _entonnoir_appliquer("trader_pro", tous_signaux, signaux_pro, prix)
            except Exception as e:
                print(f"    Trader pro indisponible: {e}")
            # === MULTI-AGENTS IA: 4 agents débattent et ajustent le score ===
            try:
                import agents_consensus as ac
                signaux_avant_agents = len(tous_signaux)
                _avant_agents = list(tous_signaux)
                tous_signaux = ac.enrichir_signaux(tous_signaux, prix, pf.get("positions", []))
                if len(tous_signaux) < signaux_avant_agents:
                    print(f"  [AGENTS] {signaux_avant_agents - len(tous_signaux)} signal(aux) filtré(s) par le consensus IA")
                tous_signaux = _entonnoir_appliquer("agents_consensus", _avant_agents, tous_signaux, prix)
            except Exception as e:
                print(f"    Multi-agents indisponible: {e}")
            # === MASTER TRADERS: consensus des 10 plus grands traders ===
            try:
                import master_traders as mt
                signaux_maitres = []
                for sig in tous_signaux:
                    sym = sig.get("symbole", "")
                    if not sym:
                        signaux_maitres.append(sig)
                        continue
                    score_mt, details_mt, reco_mt, extra_mt = mt.consensus_maitres(sym)
                    sig["score_maitres"] = score_mt
                    sig["reco_maitres"] = reco_mt
                    sig["patterns_bougies"] = extra_mt.get("patterns", "")
                    # Le consensus des maitres ajuste le score
                    if reco_mt == "ACHAT_FORT":
                        sig["score"] = sig.get("score", 0) + 4
                        print(f"  [MAITRES] {sym}: ACHAT_FORT (consensus {score_mt:+.2f}) - {extra_mt.get('patterns','')}")
                    elif reco_mt == "ACHAT":
                        sig["score"] = sig.get("score", 0) + 2
                        print(f"  [MAITRES] {sym}: ACHAT (consensus {score_mt:+.2f})")
                    elif reco_mt == "ATTENDRE":
                        print(f"  [MAITRES] {sym}: NEUTRE (consensus {score_mt:+.2f})")
                    elif reco_mt == "NE_PAS_ACHETER":
                        print(f"  [MAITRES] {sym}: SKIP - {reco_mt} (consensus {score_mt:+.2f})")
                        continue
                    elif reco_mt == "VENTE":
                        print(f"  [MAITRES] {sym}: SKIP - VENTE (consensus {score_mt:+.2f})")
                        continue
                    else:  # Donnees insuffisantes ou erreur API - laisser passer
                        print(f"  [MAITRES] {sym}: passe-temps (donnees insuffisantes)")
                    signaux_maitres.append(sig)
                tous_signaux = _entonnoir_appliquer("maitres", tous_signaux, signaux_maitres, prix)
            except Exception as e:
                print(f"    Master traders indisponible: {e}")
            # === FIN DES FILTRES EN AVAL ===
            # Remettre les signaux du professeur (qui ont bypass les filtres)
            tous_signaux = tous_signaux + _signaux_prof_passe
            # === INTELLIGENCE PRO: Fear&Greed, regime, multi-timeframe, correlation, TP/SL adaptatifs ===
            try:
                import intelligence_pro as ip
                signaux_intel = []
                fg = ip.get_fear_greed()
                regime, regime_detail, regime_score = ip.regime_global()
                ajustements_regime = ip.strategie_par_regime(regime)
                print(f"  [INTEL] Fear&Greed: {fg.get('value',50)} ({fg.get('classification','')}) | Regime: {regime}")
                for sig in tous_signaux:
                    sym = sig.get("symbole", "")
                    if not sym:
                        signaux_intel.append(sig)
                        continue
                    # Les signaux du professeur gardent leur TP/SL (2.5%/1.0%)
                    if _saute_couches(sig):
                        signaux_intel.append(sig)
                        continue
                    # Multi-timeframe
                    mtf_score, mtf_conf, mtf_scores, mtf_details = ip.analyse_multi_timeframe(sym)
                    sig["mtf_score"] = mtf_score
                    sig["mtf_confirmation"] = mtf_conf
                    # Fear & Greed
                    fg_score, fg_detail = ip.fear_greed_score()
                    # TP/SL adaptatifs
                    tp_adapt, sl_adapt = ip.tp_sl_adaptatifs(sig.get("score_maitres", 0), regime, fg.get("value", 50))
                    sig["tp_adaptatif"] = tp_adapt
                    sig["sl_adaptatif"] = sl_adapt
                    # Diversification (correlation)
                    div_ok, div_detail = ip.verifier_diversification(sym, pf.get("positions", []))
                    if not div_ok:
                        print(f"  [INTEL] {sym}: SKIP - {div_detail}")
                        continue
                    # Score intelligence
                    bonus_intel = fg_score * 0.5 + regime_score * 1.0 + mtf_score * 1.5
                    sig["score"] = sig.get("score", 0) + bonus_intel
                    sig["intel_score"] = bonus_intel
                    sig["intel_fg"] = fg.get("value", 50)
                    sig["intel_regime"] = regime
                    if mtf_conf == "CONFIRME_ACHAT":
                        print(f"  [INTEL] {sym}: MTF confirme achat ({mtf_score:+.1f}), TP={tp_adapt}% SL={sl_adapt}%")
                    elif mtf_conf == "CONFIRME_VENTE":
                        print(f"  [INTEL] {sym}: MTF contredit (vente) - score reduit")
                    signaux_intel.append(sig)
                tous_signaux = _entonnoir_appliquer("intel_diversification", tous_signaux, signaux_intel, prix)
            except Exception as e:
                print(f"    Intelligence pro indisponible: {e}")
            # === SUPER INTELLIGENCE: DESACTIVE (erreurs 429/401/403 sur toutes les sources API) ===
            # TODO: reactiver quand API keys validees
            # === WEB GLOBAL: DESACTIVE (meme problemes d'API) ===
            # === CONSENSUS MULTI-IA: DESACTIVE (429 sur Gemini + Perplexity) ===
            # === SENTIMENT SOCIAL: DESACTIVE (Reddit 403, Fear&Greed OK mais pas critique) ===
            # === MULTI-TIMEFRAME: DESACTIVE (429 sur OHLC Revolut X) ===
            # === TRADINGVIEW: rating technique independant (23+ indicateurs agreges) ===
            # Les signaux du professeur bypassent TradingView (strategies deja validees)
            try:
                import tradingview_signals as tv
                _tv_input = [s for s in tous_signaux if not _saute_couches(s)]
                _tv_prof = [s for s in tous_signaux if _saute_couches(s)]
                _avant_tv = list(_tv_input)
                _tv_input = tv.enrichir_signaux(_tv_input, intervalle="1h")
                _tv_input = _entonnoir_appliquer("tradingview", _avant_tv, _tv_input, prix)
                tous_signaux = _tv_input + _tv_prof
            except ImportError:
                print("  (tradingview-ta non installe: pip3 install tradingview-ta)")
            except Exception as e:
                print(f"  (tradingview indisponible: {e})")
            # === NEWS CRYPTO: sentiment des news + trending CoinGecko ===
            # Les signaux du professeur bypassent les news (strategies backtestees)
            try:
                from news_crypto import score_news_sentiment
                for sig in tous_signaux:
                    if _saute_couches(sig):
                        continue
                    _news_score, _news_details = score_news_sentiment(sig["symbole"])
                    if _news_score != 0:
                        sig["score"] = sig.get("score", 0) + _news_score
                        for d in _news_details:
                            print(f"  [NEWS] {sig.get('nom', sig['symbole'])}: {d}")
            except Exception as _e:
                print(f"  (news crypto indisponible: {_e})")
            # === DIVERSIFICATION TEMPORELLE: boost le score pendant les heures a fort volume ===
            _heure_utc_now = datetime.now(timezone.utc).hour
            _boost_heure = False
            for _h_deb, _h_fin in HEURES_FORT_VOLUME:
                if _h_deb <= _heure_utc_now < _h_fin:
                    _boost_heure = True
                    break
            if _boost_heure:
                for sig in tous_signaux:
                    sig["score"] = sig.get("score", 0) + HEURES_FORT_BOOST
                print(f"  [TEMPS] Heure fort volume ({_heure_utc_now}h UTC) -> +{HEURES_FORT_BOOST} score")
            print(f"\n{len(tous_signaux)} signal(s) d'achat detecte(s)")
            # Phase 3: filtre ML - confirme les signaux via le modele predictif
            # Seuls les signaux confirmes par le ML (sur les actifs avec edge) sont gardes
            try:
                from ml_filtre import confirmer_signaux_ml
                signaux_avant = len(tous_signaux)
                _avant_ml = list(tous_signaux)
                tous_signaux = confirmer_signaux_ml(tous_signaux)
                if len(tous_signaux) < signaux_avant:
                    print(f"  -> filtre ML: {signaux_avant} -> {len(tous_signaux)} signaux confirmes")
                tous_signaux = _entonnoir_appliquer("ml_filtre", _avant_ml, tous_signaux, prix)
            except Exception as e:
                print(f"  (filtre ML indisponible: {e})")
            for signal in tous_signaux:
                if len(pf["positions"]) >= MAX_POSITIONS and not _places_hebdo(signal):
                    if _places_hebdo():
                        continue  # places hausse_hebdo (25/12/2026) : un signal hausse_hebdo peut encore suivre
                    break  # plus de slots disponibles
                # STAGGER: max 2 nouvelles positions par cycle (anti-crash)
                nb_ouvertes_ce_cycle = len(pf["positions"]) - nb_positions_avant
                if nb_ouvertes_ce_cycle >= MAX_NOUVELLES_PAR_CYCLE:
                    print(f"  [STAGGER] {MAX_NOUVELLES_PAR_CYCLE} nouvelles positions ce cycle — attente prochain cycle")
                    break
                if nb_par_actif[signal["symbole"]] < MAX_POS_PAR_ACTIF:
                    # === SOUS-AGENTS DE TRADING: validation pre-ouverture ===
                    sa_ok, sa_score_mod, sa_raisons = _valider_sous_agents_trade(pf, signal, prix[signal["symbole"]])
                    if not sa_ok:
                        if _veto("sous_agents", signal, prix[signal["symbole"]], f"  [SOUS-AGENTS] {signal.get('nom',signal['symbole'])} BLOQUE par sous-agent(s)"):
                            continue
                    if sa_score_mod != 0:
                        signal["score"] = signal.get("score", 0) + sa_score_mod
                        print(f"  [SOUS-AGENTS] {signal.get('nom',signal['symbole'])}: score ajuste {sa_score_mod:+.1f} -> {signal['score']:.1f}")
                    if ouvrir_position(pf, signal, prix[signal["symbole"]]):
                        nb_par_actif[signal["symbole"]] += 1
        else:
            print("\nAucun signal d'achat.")
    pf["dernier_tick"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    sauver_portefeuille(pf)
    afficher_solde(pf, prix)
    # === AUTO-EVOLUTION: toutes les 6h, lancer l'evolution complete ===
    try:
        evol_data = json.load(open(os.path.join(DOSSIER, "auto_evolution.json")))
        derniere = evol_data.get("derniere_evolution", "")
        if derniere:
            dt_derniere = datetime.strptime(derniere, "%Y-%m-%d %H:%M")
            if (datetime.now() - dt_derniere).total_seconds() >= 6 * 3600:  # 6h
                import auto_evolution as ae
                rapport = ae.evolution_complete()
                print(f"\n  [EVOL] Evolution complete lancee:")
                for line in rapport.split("\n")[:5]:
                    print(f"    {line}")
        else:
            # Premiere evolution
            import auto_evolution as ae
            ae.evolution_complete()
            print("\n  [EVOL] Premiere evolution lancee")
    except FileNotFoundError:
        try:
            import auto_evolution as ae
            ae.evolution_complete()
            print("\n  [EVOL] Premiere evolution lancee")
        except Exception as e:
            print(f"\n  [EVOL] Erreur: {e}")
    except Exception as e:
        print(f"\n  [EVOL] Erreur evolution: {e}")

# ============================================
# AFFICHAGE
# ============================================
def valeur_totale(pf, prix=None):
    if not prix:
        prix = tous_les_prix()
    valeur_positions = sum(p.get("quantite", p.get("montant_eur", 0) / p.get("prix_entree", 1)) * prix.get(p["symbole"], p.get("prix_entree", 0)) for p in pf["positions"])
    return pf["liquidites"] + valeur_positions

def afficher_solde(pf=None, prix=None):
    if not pf:
        pf = charger_portefeuille()
    if not pf:
        print("Portefeuille non initialise.")
        return
    if not prix:
        prix = tous_les_prix()
    valeur = valeur_totale(pf, prix)
    gain = valeur - pf["capital_initial"]
    pct = gain / pf["capital_initial"] * 100
    print("\n" + "="*55)
    print("PORTEFEUILLE PAPER TRADING MULTI-MARCHES")
    print("="*55)
    print(f"Capital initial: {pf['capital_initial']:.2f} EUR")
    print(f" Liquidites:     {pf['liquidites']:.2f} EUR")
    print(f" Positions:      {len(pf['positions'])}")
    print(f" Valeur totale:  {valeur:.2f} EUR")
    print(f" Gain/perte:     {gain:+.2f} EUR ({pct:+.2f}%)")
    print(f" Frais payes:    {pf['total_frais']:.2f} EUR")
    print(f"Dernier tick: {pf.get('dernier_tick','jamais')}")
    if pf["positions"]:
        print(f"\nPositions ouvertes:")
        for p in pf["positions"]:
            prix_actuel = prix.get(p["symbole"], p["prix_entree"])
            var = (prix_actuel - p["prix_entree"]) / p["prix_entree"] * 100
            print(f"  [{p.get('marche','?')}] {p.get('nom','?')}: {p['quantite']:.6f} @ {p['prix_entree']:.2f} | actuel {prix_actuel:.2f} ({var:+.2f}%)")
    print("="*55)

def afficher_positions():
    pf = charger_portefeuille()
    if not pf:
        print("Portefeuille non initialise.")
        return
    if not pf["positions"]:
        print("Aucune position ouverte.")
        return
    prix = tous_les_prix()
    print(f"\nPositions ouvertes ({len(pf['positions'])}):")
    for p in pf["positions"]:
        prix_actuel = prix.get(p["symbole"], p["prix_entree"])
        var = (prix_actuel - p["prix_entree"]) / p["prix_entree"] * 100
        print(f"\n  [{p.get('marche','?')}] {p.get('nom','?')} ({p['symbole']})")
        print(f"    Quantite: {p['quantite']:.6f}")
        print(f"    Prix entree: {p['prix_entree']:.2f}")
        print(f"    Prix actuel: {prix_actuel:.2f} ({var:+.2f}%)")
        print(f"    Montant: {p['montant_eur']:.2f} EUR")
        print(f"    Ouvert le: {p['date_ouverture']}")

def afficher_historique():
    pf = charger_portefeuille()
    if not pf or not pf["historique"]:
        print("Aucun trade dans l'historique.")
        return
    print(f"\nHISTORIQUE DES TRADES ({len(pf['historique'])} fermes):")
    print("="*60)
    gains = 0
    gagnes = 0
    for t in pf["historique"]:
        print(f"\n[{t['date_fermeture']}] [{t.get('marche','?')}] {t.get('nom','?')} - {t['raison']}")
        print(f"  Entree: {t['prix_entree']:.2f} -> Sortie: {t['prix_sortie']:.2f} ({t['variation_pct']:+.2f}%)")
        print(f"  Gain: {t['gain_eur']:+.2f} EUR")
        gains += t["gain_eur"]
        if t["gain_eur"] > 0:
            gagnes += 1
    print("="*60)
    print(f"Total: {len(pf['historique'])} trades | {gagnes} gagnes | {len(pf['historique'])-gagnes} perdus")
    print(f"Gain/perte cumule: {gains:+.2f} EUR")
    if pf["historique"]:
        print(f"Win rate: {gagnes/len(pf['historique'])*100:.0f}%")

class TickTimeout(Exception):
    pass

def _minutes_depuis(date_str):
    """Retourne le nombre de minutes depuis une date string."""
    if not date_str:
        return 9999
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try:
            dt = datetime.strptime(date_str[:19] if len(date_str) >= 19 else date_str, fmt)
            return (datetime.now() - dt).total_seconds() / 60
        except ValueError:
            continue
    return 9999

def _timeout_handler(signum, frame):
    raise TickTimeout("Tick interrompu: depasse le temps maximum (un actif ne repondait pas)")

TEMPS_MAX_TICK = 120

def _check_crypto_sl_rapide():
    """Check crypto mi-boucle (10s): rattrape les SL crypto instantanement.
    Utilise CoinGecko batch en PRIORITE (Binance geo-bloque depuis le VPS)."""
    pf = charger_portefeuille()
    if not pf or not pf.get("positions"):
        return
    _crypto_syms = []
    _seen = set()
    for _p in pf["positions"]:
        _s = _p["symbole"]
        if _s in _seen:
            continue
        if MARCHES_PAPER.get(_s, {}).get("marche") == "crypto":
            _crypto_syms.append(_s)
            _seen.add(_s)
    if not _crypto_syms:
        return
    import prix_revolut as pr
    # 1. KuCoin en PRIORITE pour le SL check (pas de 429, pas de geo-blocage, EUR direct)
    #    force_fresh=True: ignore le cache -> chaque SL check a un prix frais (evite SL-RETARD)
    prix = pr.get_prix_kucoin_batch(_crypto_syms, force_fresh=True)
    # 2. Fallback CoinGecko si KuCoin indisponible
    _missing = [s for s in _crypto_syms if s not in prix or prix[s] <= 0]
    if _missing:
        _cg = pr.get_prix_coingecko_batch(_missing)
        for _s, _p in _cg.items():
            if _p > 0:
                prix[_s] = _p
        _missing = [s for s in _crypto_syms if s not in prix or prix[s] <= 0]
    # 3. Fallback Kraken batch si CoinGecko aussi rate-limite (remplace Binance depuis le 01/12/2026)
    if _missing:
        _bn = pr.get_prix_kraken_batch(_missing)
        for _s, _p in _bn.items():
            if _p > 0:
                prix[_s] = _p
        _missing = [s for s in _crypto_syms if s not in prix or prix[s] <= 0]
    # 4. Fallback Revolut X pour les restants
    for _s in _missing:
        _p = pr.get_prix_revolut(_s)
        if _p and _p > 0:
            prix[_s] = _p
    # 5. Fallback CoinGecko individuel pour les restants (evite les positions sans SL)
    _missing2 = [s for s in _crypto_syms if s not in prix or prix[s] <= 0]
    for _s in _missing2:
        try:
            _p = pr._prix_coingecko(_s.replace("USDT", "").replace("EUR", "").replace("USD", "").upper())
            if _p and _p > 0:
                prix[_s] = _p
                print(f"  [CRYPTO-CHECK] Fallback CoinGecko individuel pour {_s}: {_p} EUR")
        except Exception:
            pass
    if not prix:
        print(f"[crypto-check] ATTENTION: aucune source de prix disponible ({len(_crypto_syms)} positions)")
        return
    verifier_sorties(pf, prix)
    sauver_portefeuille(pf)
    print(f"[crypto-check] {len(prix)} actif(s) crypto verifie(s) (mi-boucle SL rapide)")

def boucle():
    pf = charger_portefeuille()
    if not pf:
        print("Portefeuille non initialise. Lance 'python paper_trading.py init' d'abord.")
        return
    # Rotation automatique des logs au démarrage
    try:
        from rotation_logs import rotation
        rotation()
    except Exception:
        pass
    print(f"MODE PAPER TRADING MULTI-MARCHES CONTINU - toutes les {INTERVALLE_BOUCLE//60} min")
    print(f"Watchdog actif: un tick bloque au-dela de {TEMPS_MAX_TICK}s est interrompu.")
    print("Pour arreter: Ctrl+C")
    print("="*55)
    ancien_handler = signal.signal(signal.SIGALRM, _timeout_handler)
    _derniere_gen_revenus = ""
    _dernier_meta_tuning = ""
    while True:
        try:
            signal.alarm(TEMPS_MAX_TICK)
            tick()
            try:        # banc d'entrainement : sert aussi les cycles ou le bot s'arrete avant de lire les prix
                import banc_essai as _banc_r
                _banc_r.rattrapage(tous_les_prix)
            except TickTimeout:
                raise
            except Exception:
                pass
        except TickTimeout as e:
            print(f"\n[WATCHDOG] {e}")
            print("    Sauvegarde de l'etat et passage au prochain tick.")
            try:
                pf_courant = charger_portefeuille()
                if pf_courant:
                    pf_courant["dernier_tick"] = datetime.now().strftime("%Y-%m-%d %H:%M") + " (interrompu)"
                    sauver_portefeuille(pf_courant)
            except Exception:
                pass
        except Exception as e:
            print(f"Erreur: {e}")
        finally:
            signal.alarm(0)
        # === REVENUS PARALLELES === (hors du timeout du tick — Ollama a besoin de temps)
        _aujourdhui = datetime.now().strftime("%Y-%m-%d")
        # Une seule tentative par jour, dans un thread: ne bloque plus la surveillance des stops.
        # Desactivable avec REVENUS_PARALLELES=0 dans .env
        if _aujourdhui != _derniere_gen_revenus:
            _derniere_gen_revenus = _aujourdhui
            try:
                from config_env import lire as _lire_env
            except Exception:
                _lire_env = lambda n, d=None: os.getenv(n, d)
            if _lire_env("REVENUS_PARALLELES", "1") != "0":
                def _gen_revenus_bg():
                    try:
                        import revenus_paralleles as rp
                        contenus = rp.generer_revenus_paralleles()
                        if contenus:
                            print(f"  [REVENUS] {len(contenus)} contenu(s) genere(s) par les sous-agents")
                    except Exception as _e:
                        print(f"  [REVENUS] Erreur generation: {_e}")
                import threading as _th
                _th.Thread(target=_gen_revenus_bg, daemon=True, name="revenus").start()
        # === META-TUNING === (ajuste TP/SL par crypto une fois par jour)
        if _aujourdhui != _dernier_meta_tuning:
            try:
                from meta_tuning import tuner as _mt_tuner
                _changements, _stats, _data = _mt_tuner()
                _dernier_meta_tuning = _aujourdhui
                if _changements:
                    print(f"  [META-TUNING] {len(_changements)} ajustement(s) TP/SL")
            except Exception as _e:
                print(f"  [META-TUNING] Erreur: {_e}")
                _dernier_meta_tuning = _aujourdhui
        prochaine = datetime.now() + timedelta(seconds=INTERVALLE_BOUCLE)
        print(f"\nProchaine verification: {prochaine.strftime('%H:%M')} (crypto SL check toutes les 5s)")
        # SL check toutes les 5s (plus reactif = moins de SL-RETARD)
        _nb_checks = INTERVALLE_BOUCLE // 5
        _check_interval = 3
        for _ in range(_nb_checks):
            time.sleep(_check_interval)
            try:
                _check_crypto_sl_rapide()
            except Exception as _e:
                print(f"[crypto-check] erreur: {_e}")
    signal.signal(signal.SIGALRM, ancien_handler)

def acheter_manuel(symbole_requete):
    """Ouvre manuellement une position virtuelle sur un actif (Or, BTC, etc.).
    Accepte le symbole Yahoo/Binance (GC=F, AAPL, BTCUSDT) ou un nom (or, apple, bitcoin)."""
    pf = charger_portefeuille()
    if not pf:
        print("Portefeuille non initialise. Lance 'python paper_trading.py init' d'abord.")
        return
    # Normalise la requete utilisateur -> symbole officiel dans MARCHES_PAPER
    symbole = _resoudre_symbole(symbole_requete)
    if not symbole or symbole not in MARCHES_PAPER:
        print(f"Actif inconnu: {symbole_requete}")
        print(f"Actifs disponibles: {', '.join(MARCHES_PAPER.keys())}")
        print(f"Ou par nom: or, bitcoin, btc, ethereum, apple, tesla, petrole, cac 40, nasdaq...")
        return
    if len(pf["positions"]) >= MAX_POSITIONS:
        print(f"Nombre max de positions atteint ({MAX_POSITIONS}). Ferme-en une d'abord.")
        return
    symboles_ouverts = {p["symbole"] for p in pf["positions"]}
    if symbole in symboles_ouverts:
        print(f"Tu as deja une position ouverte sur {MARCHES_PAPER[symbole]['nom']}.")
        return
    config = MARCHES_PAPER[symbole]
    print(f"Recuperation du prix de {config['nom']} ({config['source']})...")
    if config["source"] == "binance":
        prix = prix_binance(symbole)
    else:
        prix = prix_yahoo(symbole)
    if not prix:
        print(f"Impossible de recuperer le prix de {config['nom']}. Reessaie.")
        return
    signal = {
        "symbole": symbole,
        "nom": config["nom"],
        "marche": config["marche"],
        "source": "manuel",
        "score": 0,
        "raison": "achat manuel utilisateur",
    }
    if ouvrir_position(pf, signal, prix):
        sauver_portefeuille(pf)
        print(f"Position virtuelle ouverte sur {config['nom']} @ {prix:.2f}")
    else:
        print("Echec de l'ouverture (capital insuffisant ?)")

# Correspondance nom -> symbole officiel (pour l'achat manuel)
_NOMS_VERS_SYMBOLE = {
    "or": "GC=F", "gold": "GC=F", "xauusd": "GC=F", "xau": "GC=F",
    "bitcoin": "BTCUSDT", "btc": "BTCUSDT",
    "ethereum": "ETHUSDT", "eth": "ETHUSDT", "ether": "ETHUSDT",
    "solana": "SOLUSDT", "sol": "SOLUSDT",
    "bnb": "BNBUSDT",
    "xrp": "XRPUSDT", "ripple": "XRPUSDT",
    "eur/usd": "EURUSD=X", "eurusd": "EURUSD=X", "euro dollar": "EURUSD=X",
    "gbp/usd": "GBPUSD=X", "gbpusd": "GBPUSD=X",
    "usd/jpy": "JPY=X", "usdjpy": "JPY=X",
    "apple": "AAPL", "aapl": "AAPL",
    "tesla": "TSLA", "tsla": "TSLA",
    "nvidia": "NVDA", "nvda": "NVDA",
    "microsoft": "MSFT", "msft": "MSFT",
    "petrole": "BZ=F", "brent": "BZ=F", "baril": "BZ=F",
    "gaz": "NG=F",
    "cuivre": "HG=F",
    "ble": "ZW=F",
    "s&p 500": "^GSPC", "sp500": "^GSPC", "s&p500": "^GSPC",
    "nasdaq": "^IXIC",
    "dax": "^GDAXI",
    "cac 40": "^FCHI", "cac40": "^FCHI", "cac": "^FCHI",
}

def _resoudre_symbole(requete):
    q = requete.strip().lower()
    if q in MARCHES_PAPER:
        return q
    if q in _NOMS_VERS_SYMBOLE:
        return _NOMS_VERS_SYMBOLE[q]
    # Symbole officiel avec majuscules (GC=F, ^GSPC, AAPL...) tape tel quel
    if requete.strip() in MARCHES_PAPER:
        return requete.strip()
    return None

def aide():
    print("""
PAPER TRADING MULTI-MARCHES (1000 EUR virtuel)
===========================================
Marches: crypto, forex, actions, matieres, indices
Commandes:
  python paper_trading.py init          Initialise (1000 EUR)
  python paper_trading.py tick          1 cycle
  python paper_trading.py solde         Portefeuille + perf
  python paper_trading.py positions     Positions ouvertes
  python paper_trading.py historique    Trades fermes
  python paper_trading.py boucle        Continu (30 min)
  python paper_trading.py achat OR      Ouvre une position virtuelle (or, btc, apple...)
  python paper_trading.py reset         Reinitialise
""")

if __name__ == "__main__":
    args = sys.argv[1:]
    cmd = args[0].lower() if args else "solde"
    print("="*55)
    print(f"PAPER TRADING MULTI-MARCHES - {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    print("="*55)
    if cmd == "init":
        initialiser()
    elif cmd == "tick":
        tick()
    elif cmd == "solde":
        afficher_solde()
    elif cmd == "positions":
        afficher_positions()
    elif cmd == "historique":
        afficher_historique()
    elif cmd == "boucle":
        boucle()
    elif cmd == "achat":
        if len(args) < 2:
            print("Usage: python paper_trading.py achat <actif>")
            print("Exemples: achat or | achat btc | achat apple | achat cac 40")
        else:
            acheter_manuel(" ".join(args[1:]))
    elif cmd == "reset":
        if os.path.exists(FICHIER_PAPER):
            os.remove(FICHIER_PAPER)
        print("Portefeuille reinitialise.")
    else:
        aide()
