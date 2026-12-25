#!/usr/bin/env python3
"""
porte_entree.py — LA porte unique par laquelle passe toute ouverture de position.

Appelee par journal_erreurs.preparer_entree (donc par paper_trading.ouvrir_position) APRES les regles apprises
et AVANT le calcul du stop/taille. Chaque filtre est independant, desactivable par variable d'environnement
(PORTE_xxx=0) et "fail-open" : si une API ne repond pas, le filtre laisse passer et le note dans le log.

Filtres (dans l'ordre, du moins cher au plus cher) :
  1. PORTE_FENETRES       13h00-15h00 UTC par defaut (FENETRES_UTC=...) + annonce macro USD High dans l'heure
  2. PORTE_TENDANCE_LENTE BTC au-dessus de son EMA 12 semaines (journalier) et EMA en hausse
  3. PORTE_CHALEUR        max N positions crypto ouvertes (meme cluster BTC) et risque total ouvert <= RISQUE_TOTAL_PCT % du capital
  3a. PORTE_BAISSE        garde de baisse : BTC sous son EMA lente -> au plus BAISSE_MAX_POSITIONS positions crypto a la fois,
                          et plus d'achat apres BAISSE_STOPS_MAX stops en BAISSE_STOPS_H heures (limite de risque, jamais desarmee seule)
  4. PORTE_REGIME         pas d'entree en regime "turbulent" (ATR 1h au-dessus du 90e percentile sur 100 bougies)
  5. PORTE_CUSUM          un evenement de prix (CUSUM symetrique, seuil max(1 %, 2.5 x ATR 1h)) dans les 4 dernieres heures
  6. PORTE_LIQUIDITE      spread Kraken <= 0.15 % et profondeur a +/-0.5 % >= 10 x le montant
  7. PORTE_FLUX           flux d'ordres Kraken (30 min) pas franchement vendeur (TFI >= -0.3)
  8. PORTE_META           si un meta-modele entraine existe : probabilite de succes >= META_SEUIL

Toutes les decisions (passees ET bloquees) sont ecrites dans porte_entree_log.jsonl : c'est la matiere premiere
pour mesurer plus tard combien de pertes chaque filtre a evitees (et combien de gains il a coutes).
"""
import json
import math
import os
import threading
import time
from datetime import datetime, timezone

DOSSIER = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(DOSSIER, "porte_entree_log.jsonl")
_LOCK = threading.Lock()
_CACHE = {}

# 11/11/2026 : la chaleur suit le capital. Avant : 3 EUR de risque total et 2 positions, calibres pour 1 EUR de risque par
# trade ; avec le risque en % du capital (stop_atr.risque_courant) ces plafonds auraient bloque tout second trade.
RISQUE_TOTAL_PCT = float(os.getenv("RISQUE_TOTAL_PCT", "2.0"))        # risque total ouvert <= 2 % du capital (20 EUR sur 1 000)
RISQUE_TOTAL_MAX = float(os.getenv("RISQUE_TOTAL_MAX", "3.0"))        # plancher absolu (ancien plafond fixe)
MAX_POSITIONS_CRYPTO = int(os.getenv("MAX_POSITIONS_CRYPTO", "4"))    # 2 -> 4 (+1 si BTC haussier) ; MAX_POSITIONS=5 et le plancher de 200 EUR gardent la main


# 25/11/2026 : garde de baisse. Le 24/11, BTC sous son EMA lente et tout le marche en survente : 8 achats dans la journee
# (7 par rsi_oversold, 5 ouverts en meme temps, une crypto rachetee 1 h 31 apres son stop), 8 stops, -17,66 EUR. En baisse
# les cryptos tombent ensemble : 8 achats ne sont pas 8 paris, c'est le meme pari pris 8 fois. Les filtres qui auraient
# du limiter (tendance lente, chaleur, cadence) ne bloquaient plus. Deux corrections, mesurees et reversibles :
#   - les LIMITES DE RISQUE (chaleur, cadence, baisse) ne sont plus desarmees par PORTE_AUTO : le bilan contrefactuel juge
#     chaque candidat seul, il ne voit pas que cinq positions correlees perdent ensemble (PORTE_AUTO_LIMITES=1 pour revenir) ;
#   - tant que BTC est sous son EMA lente : BAISSE_MAX_POSITIONS positions crypto a la fois, et plus aucun achat apres
#     BAISSE_STOPS_MAX stops en BAISSE_STOPS_H heures (PORTE_BAISSE=0 pour couper).
# Rien ne change quand la tendance lente est haussiere ou inconnue.
LIMITES_DE_RISQUE = {"chaleur", "cadence", "baisse"}


def _reglage(nom, defaut):
    try:
        from config_env import lire
        return float(lire(nom, defaut) or defaut)
    except Exception:
        try:
            return float(os.getenv(nom, defaut))
        except Exception:
            return float(defaut)


def risque_total_max(pf=None):
    """Plafond de risque total ouvert, en EUR : max(RISQUE_TOTAL_MAX, RISQUE_TOTAL_PCT % du capital)."""
    try:
        cap = float((pf or {}).get("liquidites", 0) or 0) + sum(float(p.get("montant_eur", 0) or 0) for p in (pf or {}).get("positions", []))
    except Exception:
        cap = 0.0
    return round(max(RISQUE_TOTAL_MAX, cap * RISQUE_TOTAL_PCT / 100.0), 2)
EMA_LENTE_JOURS = int(os.getenv("EMA_LENTE_JOURS", "84"))           # 12 semaines
CUSUM_SEUIL_PCT = float(os.getenv("CUSUM_SEUIL_PCT", "1.0"))        # seuil minimum ; seuil reel = max(1 %, CUSUM_ATR_MULT x ATR 1h)
CUSUM_ATR_MULT = float(os.getenv("CUSUM_ATR_MULT", "2.0"))     # 2.5 -> 2.0 : un mouvement de 2 ATR est deja un evenement
CUSUM_FENETRE_BARRES = int(os.getenv("CUSUM_FENETRE_BARRES", "8"))  # 4 -> 8 h : un repli puis un pattern de retournement prend souvent plus de 4 h
SPREAD_MAX_PCT = float(os.getenv("SPREAD_MAX_PCT", "0.15"))
COOLDOWN_H = float(os.getenv("PORTE_COOLDOWN_H", "2"))              # pas de reouverture sur la meme crypto pendant 2 h apres une fermeture (Freqtrade CooldownPeriod)
MAX_OUVERTURES_JOUR = int(os.getenv("MAX_OUVERTURES_JOUR", "6"))     # plafond commun bot + IA (UTC)
TP_RATIO_CF = float(os.getenv("TP_RATIO", "2.0"))                    # objectif = 2 x stop (meme regle que stop_atr) pour juger un trade bloque
HEURES_CF = int(os.getenv("PORTE_HEURES_EVAL", "8"))                 # on juge un candidat 8 h apres (comme le cerveau)
LOG_EVAL = os.path.join(DOSSIER, "porte_entree_eval.jsonl")
PROFONDEUR_MULT = float(os.getenv("PROFONDEUR_MULT", "10"))
TFI_MIN = float(os.getenv("TFI_MIN", "-0.3"))
META_SEUIL = float(os.getenv("META_SEUIL", "0.5"))
# Fenetres interdites UTC, modifiables sans code : FENETRES_UTC="13:00-15:00,17:00-18:00"
def _fenetres():
    out = []
    for f in os.getenv("FENETRES_UTC", "13:00-15:00").split(","):
        try:
            a, b = f.strip().split("-")
            out.append((tuple(int(x) for x in a.split(":")), tuple(int(x) for x in b.split(":"))))
        except Exception:
            continue
    return out or [((13, 0), (15, 0))]
FENETRES = _fenetres()


_NOM_FILTRE = {"FENETRES": "fenetres", "TENDANCE_LENTE": "tendance_lente", "CHALEUR": "chaleur", "REGIME": "regime",
               "CUSUM": "cusum", "LIQUIDITE": "liquidite", "FLUX": "flux", "META": "meta",
               "CADENCE": "cadence", "CASIER": "casier", "ADX_RANGE": "adx_range", "BAISSE": "baisse"}
# ADX(14) 4 h de la crypto au-dela duquel on n'achete PAS a contre-tendance (strategies de retour a la moyenne seulement :
# rsi_oversold, consensus_reversion, pattern_reversal, bollinger_bounce...). Vantixs 2023-2025 : facteur de profit 1,11 sans
# ce filtre, 1,78 avec ; en tendance etablie (ADX > 30) la meme regle perd. Mesure par le bilan contrefactuel ; PORTE_ADX_RANGE=0 coupe.
try:
    from config_env import lire as _lire_adx
    ADX_RANGE_MAX = float(_lire_adx("ADX_RANGE_MAX", "25") or 25)
except Exception:
    ADX_RANGE_MAX = float(os.getenv("ADX_RANGE_MAX", "25"))
_DESARMES = {"t": 0.0, "noms": set()}


def filtres_desarmes():
    """PORTE_AUTO=1 : un filtre dont le bilan contrefactuel dit 'a revoir' (>= 10 cas bloques qui, rejoues 8 h apres,
    ont coute plus de R qu'ils n'en ont evite) ne bloque plus ; il reste juge et se rearme seul si son bilan redevient
    positif. Meme logique que le veto auto-calibre du critique. Defaut : PORTE_AUTO=1 depuis le 22/10 (PORTE_AUTO=0 pour revenir aux filtres toujours armes)."""
    try:
        from config_env import lire
        if lire("PORTE_AUTO", "1") != "1":
            return set()
    except Exception:
        return set()
    if time.time() - _DESARMES["t"] > 600:
        try:
            b = bilan_filtres()
            _DESARMES["noms"] = {f for f, st in b.get("filtres", {}).items() if st.get("verdict") == "a revoir"}
            try:
                from config_env import lire as _lire_lim
                _garder = _lire_lim("PORTE_AUTO_LIMITES", "0") != "1"
            except Exception:
                _garder = True
            if _garder:  # une limite de risque n'est pas un pronostic : elle ne se desarme pas sur un bilan trade par trade
                _DESARMES["noms"] -= LIMITES_DE_RISQUE
        except Exception:
            _DESARMES["noms"] = set()
        _DESARMES["t"] = time.time()
    return _DESARMES["noms"]


def _actif(nom, defaut="1"):
    if _NOM_FILTRE.get(nom) in filtres_desarmes():
        return False
    try:
        from config_env import lire
        return lire(f"PORTE_{nom}", defaut) == "1"
    except Exception:
        return os.getenv(f"PORTE_{nom}", defaut) == "1"


def _cache(cle, ttl, fn):
    e = _CACHE.get(cle)
    now = time.time()
    if e and now - e[0] < ttl:
        return e[1]
    v = fn()
    _CACHE[cle] = (now, v)
    return v


def _ema(vals, n):
    if len(vals) < n:
        return None
    k = 2 / (n + 1)
    e = sum(vals[:n]) / n
    for v in vals[n:]:
        e = v * k + e * (1 - k)
    return e


# ------------------------------------------------------------------ 1. fenetres interdites
def fenetre_interdite(maintenant=None):
    now = maintenant or datetime.now(timezone.utc)
    hm = (now.hour, now.minute)
    for deb, fin in FENETRES:
        if deb <= hm < fin:
            return True, f"fenetre {deb[0]:02d}h{deb[1]:02d}-{fin[0]:02d}h{fin[1]:02d} UTC (ouverture US / heures perdantes)"
    try:
        import macro_calendar as mc
        evs = mc.evenements_proches(heures=1, devise="USD", impact_min="High")
        if evs:
            ev = evs[0]
            return True, f"annonce macro USD {ev['impact']} a {ev['heure']}: {str(ev['titre'])[:40]}"
    except Exception:
        pass
    return False, ""


# ------------------------------------------------------------------ 2. tendance lente BTC
def tendance_lente_btc():
    """{'haussiere': bool|None, 'ecart_pct': float, 'pente_pct': float, 'ema_jours': 84}. None si donnees absentes."""
    def _calc():
        out = {"haussiere": None, "ecart_pct": None, "pente_pct": None, "ema_jours": EMA_LENTE_JOURS}
        try:
            import indicateurs as ind
            b = ind.historique_ohlcv("BTCUSDT", "1d", EMA_LENTE_JOURS + 40)
            if not b or len(b) < EMA_LENTE_JOURS + 6:
                return out
            cl = [x["cloture"] for x in b]
            e_now, e_prev = _ema(cl, EMA_LENTE_JOURS), _ema(cl[:-5], EMA_LENTE_JOURS)
            if not e_now or not e_prev:
                return out
            out["ecart_pct"] = round((cl[-1] - e_now) / e_now * 100, 2)
            out["pente_pct"] = round((e_now - e_prev) / e_prev * 100, 3)
            out["haussiere"] = cl[-1] > e_now and e_now >= e_prev
        except Exception:
            pass
        return out
    # Une panne de donnees ne doit pas rendre la tendance "inconnue" pendant une heure (la garde de baisse
    # et le filtre de tendance laissent alors tout passer) : on garde la derniere tendance connue (48 h au plus)
    # et on reessaie au bout de 5 minutes.
    e = _CACHE.get("tendance_lente")
    now = time.time()
    if e and now - e[0] < (3600 if e[1].get("haussiere") is not None else 300):
        v = e[1]
    else:
        v = _calc()
        _CACHE["tendance_lente"] = (now, v)
        if v.get("haussiere") is not None:
            _CACHE["tendance_lente_connue"] = (now, v)
    if v.get("haussiere") is None:
        c = _CACHE.get("tendance_lente_connue")
        if c and now - c[0] < 48 * 3600:
            return dict(c[1], ancienne=True)
    return v


# ------------------------------------------------------------------ 3. chaleur du portefeuille
def chaleur_portefeuille(pf, risque_nouveau=1.0, sl_defaut=1.0):
    positions = (pf or {}).get("positions", [])
    crypto = [p for p in positions if p.get("marche", "crypto") in ("crypto", "?")]
    risque = 0.0
    for p in positions:
        sl = p.get("sl_risque") or p.get("sl_adaptatif") or sl_defaut
        try:
            risque += float(p.get("montant_eur", 0)) * float(sl) / 100.0
        except Exception:
            risque += risque_nouveau
    return {"n_crypto": len(crypto), "risque_ouvert": round(risque, 2), "risque_apres": round(risque + risque_nouveau, 2)}


# ------------------------------------------------------------------ 3a. garde de baisse
def garde_baisse(pf, tl=None, maintenant=None):
    """Tant que BTC est sous son EMA lente : au plus BAISSE_MAX_POSITIONS positions crypto a la fois, et plus d'achat
    apres BAISSE_STOPS_MAX stops (trades fermes en perte sur un stop) dans les BAISSE_STOPS_H dernieres heures.
    -> {'baissier': bool|None, 'ok', 'raison', 'n_crypto', 'max_positions', 'stops', 'stops_max', 'reprise'}.
    Tendance inconnue ou haussiere : ok. Dates du portefeuille en heure locale du VPS (UTC), comme cadence()."""
    tl = tl if isinstance(tl, dict) and tl else tendance_lente_btc()
    haussiere = tl.get("haussiere")
    max_pos, stops_max, heures = int(_reglage("BAISSE_MAX_POSITIONS", "2")), int(_reglage("BAISSE_STOPS_MAX", "2")), _reglage("BAISSE_STOPS_H", "24")
    out = {"baissier": None if haussiere is None else not haussiere, "ok": True, "raison": "", "n_crypto": 0,
           "max_positions": max_pos, "stops": 0, "stops_max": stops_max, "reprise": None}
    if out["baissier"] is not True:
        return out
    out["n_crypto"] = len([p for p in (pf or {}).get("positions", []) or [] if p.get("marche", "crypto") in ("crypto", "?")])
    now = maintenant or datetime.now()
    dates = []
    for t in ((pf or {}).get("trades_fermes", []) or [])[-300:]:
        try:
            if float(t.get("gain_eur") or 0) >= 0 or "SL" not in str(t.get("raison", "")).upper():
                continue
            dt = datetime.strptime(str(t.get("date_fermeture", ""))[:16], "%Y-%m-%d %H:%M")
            if 0 <= (now - dt).total_seconds() < heures * 3600:
                dates.append(dt)
        except Exception:
            continue
    dates.sort()
    out["stops"] = len(dates)
    if stops_max > 0 and len(dates) >= stops_max:
        from datetime import timedelta
        out["reprise"] = (dates[len(dates) - stops_max] + timedelta(hours=heures)).strftime("%Y-%m-%d %H:%M")
        out["ok"] = False
        out["raison"] = (f"garde de baisse: {len(dates)} stops en {heures:g} h (max {stops_max}) avec BTC sous son EMA {EMA_LENTE_JOURS} jours : "
                         f"pas de nouvel achat avant le {out['reprise']} UTC")
    elif max_pos > 0 and out["n_crypto"] >= max_pos:
        out["ok"] = False
        out["raison"] = (f"garde de baisse: deja {out['n_crypto']} positions crypto ouvertes (max {max_pos} tant que BTC est sous son "
                         f"EMA {EMA_LENTE_JOURS} jours : en baisse elles tombent ensemble)")
    return out


# ------------------------------------------------------------------ 4. regime
def regime_actuel(sym="BTCUSDT"):
    """'tendance' | 'range' | 'turbulent' | 'inconnu' + details (ADX, ATR percentile)."""
    def _calc():
        out = {"mode": "inconnu", "adx": None, "atr_pct": None, "atr_percentile": None}
        try:
            import indicateurs as ind
            import regime as rg
            import stop_atr as sa
            b = ind.historique_ohlcv(sym, "1h", 130)
            if not b or len(b) < 60:
                return out
            out["adx"] = rg.adx(b)
            atrs = []
            for i in range(30, len(b) + 1):
                a = sa.atr_pct(b[:i])
                if a:
                    atrs.append(a)
            if atrs:
                out["atr_pct"] = atrs[-1]
                out["atr_percentile"] = round(sum(1 for a in atrs if a <= atrs[-1]) / len(atrs) * 100)
            if out["atr_percentile"] is not None and out["atr_percentile"] >= 90:
                out["mode"] = "turbulent"
            elif out["adx"] is not None and out["adx"] >= 25:
                out["mode"] = "tendance"
            elif out["adx"] is not None:
                out["mode"] = "range"
        except Exception:
            pass
        return out
    return _cache(f"regime_{sym}", 900, _calc)


# ------------------------------------------------------------------ 5. CUSUM (sans etat)
def cusum_evenement(clotures, seuil_pct=None, fenetre=None):
    """Filtre CUSUM symetrique (Lopez de Prado). Retourne (evenement_recent, barres_depuis, direction).
    On cumule les rendements ; des que la somme depasse +/-seuil on note un evenement et on repart de zero."""
    seuil = (seuil_pct or CUSUM_SEUIL_PCT) / 100.0
    fen = fenetre or CUSUM_FENETRE_BARRES
    if not clotures or len(clotures) < 5:
        return None, None, None
    s_pos = s_neg = 0.0
    dernier, direction = None, None
    for i in range(1, len(clotures)):
        if not clotures[i - 1]:
            continue
        r = math.log(clotures[i] / clotures[i - 1]) if clotures[i] > 0 else 0.0
        s_pos = max(0.0, s_pos + r)
        s_neg = min(0.0, s_neg + r)
        if s_pos > seuil:
            dernier, direction, s_pos = i, "hausse", 0.0
        elif s_neg < -seuil:
            dernier, direction, s_neg = i, "baisse", 0.0
    if dernier is None:
        return False, None, None
    depuis = len(clotures) - 1 - dernier
    return depuis < fen, depuis, direction


# ------------------------------------------------------------------ 6. liquidite (Kraken public)
def liquidite(sym, montant):
    """{'spread_pct', 'profondeur_eur', 'ok', 'raison'} — fail-open si Kraken ne repond pas."""
    def _calc():
        out = {"spread_pct": None, "profondeur_eur": None, "ok": True, "raison": ""}
        try:
            import requests
            import kraken_paper as kp
            paire = kp.paire_kraken(sym)
            if not paire:
                out["raison"] = "pas sur Kraken EUR (non verifie)"
                return out
            r = requests.get(f"{kp.API}/Depth", params={"pair": paire, "count": 100}, timeout=8).json()
            res = list(r["result"].values())[0]
            asks, bids = res["asks"], res["bids"]
            best_ask, best_bid = float(asks[0][0]), float(bids[0][0])
            mid = (best_ask + best_bid) / 2
            out["spread_pct"] = round((best_ask - best_bid) / mid * 100, 3)
            prof = sum(float(p) * float(q) for p, q, *_ in asks if float(p) <= mid * 1.005)
            prof += sum(float(p) * float(q) for p, q, *_ in bids if float(p) >= mid * 0.995)
            out["profondeur_eur"] = round(prof)
            if out["spread_pct"] > SPREAD_MAX_PCT:
                out["ok"], out["raison"] = False, f"spread Kraken {out['spread_pct']}% > {SPREAD_MAX_PCT}%"
            elif prof < PROFONDEUR_MULT * float(montant or 0):
                out["ok"], out["raison"] = False, f"profondeur +/-0.5% = {prof:.0f} EUR < {PROFONDEUR_MULT:.0f} x {float(montant or 0):.0f} EUR"
        except Exception as e:
            out["raison"] = f"liquidite non verifiee ({str(e)[:40]})"
        return out
    return _cache(f"liq_{sym}_{int(float(montant or 0) // 50)}", 60, _calc)


# ------------------------------------------------------------------ verdict
def verifier(sym, prix, ctx, pf, montant, sl_pct=None, strategie=None, risque_nouveau=1.0):
    """Retourne {'ok', 'raison', 'infos'}. infos contient regime/tendance/tfi/p_meta pour l'IA et le log."""
    infos = {"sym": sym, "strategie": strategie, "date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "filtres_sautes": []}
    bloque = None
    # Verdict de CHAQUE filtre (True = passe, False = bloquerait, None = saute), meme quand un filtre precedent a deja bloque :
    # c'est ce qui permet, 8 h plus tard, de mesurer ce que chaque filtre a evite ou coute (evaluer_contrefactuel / bilan_filtres).
    verdicts = {}
    infos["verdicts"] = verdicts
    # Strategies de tendance (donchian_breakout, tsmom ; 07/11/2026) : « fenetres » et « CUSUM » sont juges (bilan) mais ne
    # bloquent pas : une cassure Donchian EST un evenement de prix, et les fenetres ont ete apprises sur des trades de 24 h.
    try:
        import strategies_tendance as _st
        _tendance = _st.est_tendance(strategie)
        _reversion = _st.est_reversion(strategie)
    except Exception:
        _tendance, _reversion = False, False
    infos["famille"] = "tendance" if _tendance else ("reversion" if _reversion else "autre")

    # Chaque filtre est TOUJOURS juge (verdict enregistre pour le bilan contrefactuel) ; il ne BLOQUE que s'il est
    # actif (PORTE_<NOM>=1, defaut). Desactiver un filtre (PORTE_CUSUM=0) ne l'empeche donc pas d'etre mesure.
    # 1. fenetres
    try:
        b, why = fenetre_interdite()
        verdicts["fenetres"] = not b
        if b and _actif("FENETRES") and not _tendance:
            bloque = f"fenetre interdite: {why}"
    except Exception:
        verdicts["fenetres"] = None
    # 2. tendance lente
    tl = tendance_lente_btc()
    infos["tendance_lente"] = tl
    verdicts["tendance_lente"] = None if tl.get("haussiere") is None else bool(tl.get("haussiere"))
    if tl.get("haussiere") is False:
        if not bloque and _actif("TENDANCE_LENTE"):
            bloque = f"BTC sous son EMA {EMA_LENTE_JOURS} jours ({tl.get('ecart_pct')}%, pente {tl.get('pente_pct')}%): pas d'achat tant que la tendance lente est baissiere"
    elif tl.get("haussiere") is None:
        infos["filtres_sautes"].append("tendance_lente")
    # 3. chaleur
    try:
        ch = chaleur_portefeuille(pf, risque_nouveau=risque_nouveau)
        infos["chaleur"] = ch
        max_pos = MAX_POSITIONS_CRYPTO + (1 if tl.get("haussiere") else 0)
        _rtm = risque_total_max(pf)
        verdicts["chaleur"] = not (ch["n_crypto"] >= max_pos or ch["risque_apres"] > _rtm)
        # PLACES HAUSSE_HEBDO (25/12/2026, demande de l'utilisateur) : pour cette strategie seule, le nombre de positions
        # et le risque ouvert de la chaleur sont remplaces par ses places (places_hebdo.py). Toute erreur -> chaleur normale.
        _places = None
        try:
            import places_hebdo as _ph
            if _ph.concerne(strategie):
                _places = _ph.verdict(pf)
                infos["places_hebdo"] = {k: _places.get(k) for k in ("places", "ouvertes", "gagnants")}
        except Exception:
            _places = None
        if _places is not None:
            verdicts["chaleur"] = bool(_places["ok"])
            if _actif("CHALEUR") and not bloque and not _places["ok"]:
                bloque = _places["raison"]
        elif _actif("CHALEUR"):
            if not bloque and ch["n_crypto"] >= max_pos:
                bloque = f"deja {ch['n_crypto']} positions crypto ouvertes (max {max_pos}, toutes correlees a BTC)"
            elif not bloque and ch["risque_apres"] > _rtm:
                bloque = f"risque total ouvert {ch['risque_ouvert']:.2f} + {risque_nouveau:.2f} > {_rtm:.2f} EUR ({RISQUE_TOTAL_PCT:g}% du capital)"
    except Exception:
        verdicts["chaleur"] = None
        _places = None
    # 3a. garde de baisse (limite de risque : PORTE_AUTO ne la desarme pas ; PORTE_BAISSE=0 la coupe)
    try:
        gb = garde_baisse(pf, tl)
        infos["baisse"] = {k: gb.get(k) for k in ("baissier", "n_crypto", "stops", "reprise")}
        verdicts["baisse"] = None if gb["baissier"] is not True else bool(gb["ok"])
        # Places hausse_hebdo (25/12/2026) : la partie « nombre de positions » de la garde est remplacee par les places ;
        # la partie « stops recents » (reprise datee) bloque toujours, hausse_hebdo comprise.
        if not gb["ok"] and not bloque and _actif("BAISSE") and not (_places is not None and not gb.get("reprise")):
            bloque = gb["raison"]
    except Exception:
        verdicts["baisse"] = None
    # 3b. cadence (refroidissement par crypto + plafond du jour, commun bot/IA)
    try:
        cad = cadence(pf, sym)
        infos["cadence"] = {"depuis_h": cad.get("depuis_h"), "n_jour": cad.get("n_jour")}
        verdicts["cadence"] = bool(cad["ok"])
        if not cad["ok"] and not bloque and _actif("CADENCE"):
            bloque = cad["raison"]
    except Exception:
        verdicts["cadence"] = None
    # 3c. casier mesure (cryptos / jours perdants avec confiance, revise automatiquement)
    try:
        import registre_strategies as _rs
        ban_c, why_c = _rs.crypto_interdite(sym)
        ban_j, why_j = _rs.jour_interdit()
        verdicts["casier"] = not (ban_c or ban_j)
        if (ban_c or ban_j) and not bloque and _actif("CASIER"):
            bloque = f"casier: {why_c or why_j}"
    except Exception:
        verdicts["casier"] = None
    # 4. regime
    reg = regime_actuel("BTCUSDT")
    infos["regime"] = reg
    verdicts["regime"] = None if not reg.get("mode") else reg.get("mode") != "turbulent"
    if not bloque and _actif("REGIME") and reg.get("mode") == "turbulent":
        bloque = f"regime turbulent (ATR 1h BTC au {reg.get('atr_percentile')}e percentile, ADX {reg.get('adx')})"
    # 4b. ADX range (retour a la moyenne seulement) : pas d'achat a contre-tendance quand la crypto est en tendance etablie
    try:
        if _reversion:
            _adx4 = _st.adx_4h(sym)
            infos["adx_4h"] = None if _adx4 is None else round(float(_adx4), 1)
            verdicts["adx_range"] = None if _adx4 is None else bool(float(_adx4) <= ADX_RANGE_MAX)
            if _adx4 is not None and float(_adx4) > ADX_RANGE_MAX:
                if not bloque and _actif("ADX_RANGE"):
                    bloque = f"ADX 4h {float(_adx4):.0f} > {ADX_RANGE_MAX:.0f}: tendance etablie, pas d'achat a contre-tendance ({strategie})"
            elif _adx4 is None:
                infos["filtres_sautes"].append("adx_range")
        else:
            verdicts["adx_range"] = None
    except Exception:
        verdicts["adx_range"] = None
    # 5. CUSUM
    try:
        import indicateurs as ind
        b = ind.historique_ohlcv(sym, "1h", 72)
        _atr = (ctx or {}).get("atr_pct") or 0.4
        seuil = round(max(CUSUM_SEUIL_PCT, CUSUM_ATR_MULT * float(_atr)), 2)
        ev, depuis, direction = cusum_evenement([x["cloture"] for x in b], seuil_pct=seuil) if b else (None, None, None)
        infos["cusum"] = {"evenement": ev, "barres_depuis": depuis, "direction": direction, "seuil_pct": seuil}
        verdicts["cusum"] = None if ev is None else bool(ev)
        if ev is False or (ev is not None and not ev):
            if not bloque and _actif("CUSUM") and not _tendance:
                bloque = f"aucun evenement de prix (CUSUM {seuil}%) dans les {CUSUM_FENETRE_BARRES} dernieres heures (dernier il y a {depuis} h): c'est du bruit"
        elif ev is None:
            infos["filtres_sautes"].append("cusum")
    except Exception:
        verdicts["cusum"] = None
        infos["filtres_sautes"].append("cusum")
    # 6. liquidite
    try:
        liq = liquidite(sym, montant)
        infos["liquidite"] = liq
        verdicts["liquidite"] = None if liq.get("spread_pct") is None else bool(liq["ok"])
        if not liq["ok"]:
            if not bloque and _actif("LIQUIDITE"):
                bloque = liq["raison"]
        elif liq.get("spread_pct") is None:
            infos["filtres_sautes"].append("liquidite")
    except Exception:
        verdicts["liquidite"] = None
    # 7. flux d'ordres
    try:
        import flux_ordres as fo
        tfi = fo.tfi(sym, minutes=30)
        infos["tfi_30m"] = tfi
        verdicts["flux"] = None if tfi is None else bool(tfi >= TFI_MIN)
        if not bloque and _actif("FLUX") and tfi is not None and tfi < TFI_MIN:
            bloque = f"flux d'ordres vendeur (TFI 30 min {tfi:+.2f} < {TFI_MIN})"
        if tfi is None:
            infos["filtres_sautes"].append("flux")
    except Exception:
        verdicts["flux"] = None
        infos["filtres_sautes"].append("flux")
    # 8. meta-modele
    try:
        import meta_modele as mm
        p = mm.probabilite(mm.features_depuis_contexte(ctx or {}, regime=reg.get("mode"), tfi=infos.get("tfi_30m"), strategie=strategie))
        infos["p_meta"] = p
        verdicts["meta"] = None if p is None else bool(p >= META_SEUIL)
        if not bloque and _actif("META") and p is not None and p < META_SEUIL:
            bloque = f"meta-modele: probabilite de succes {p:.2f} < {META_SEUIL}"
    except Exception:
        verdicts["meta"] = None
        infos["filtres_sautes"].append("meta")
    infos["filtres_inactifs"] = [n for n in _NOM_FILTRE if not _actif(n)]
    infos["filtres_desarmes_auto"] = sorted(filtres_desarmes())

    rec = {"ok": bloque is None, "raison": bloque or "porte ouverte", "infos": infos, "prix": prix, "montant": montant, "sl_pct": sl_pct,
           "tp_pct": round(float(sl_pct) * TP_RATIO_CF, 3) if sl_pct else None}
    _journaliser(rec)
    return rec


def _journaliser(rec):
    try:
        with _LOCK:
            with open(LOG, "a") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass


def dernieres_decisions(n=30):
    try:
        with open(LOG) as f:
            lignes = f.readlines()[-n:]
        return [json.loads(l) for l in lignes if l.strip()]
    except Exception:
        return []


def _cle(rec):
    i = rec.get("infos", {})
    return f"{i.get('date')}|{i.get('sym')}|{i.get('strategie')}"


def _evaluations():
    out = {}
    try:
        with open(LOG_EVAL) as f:
            for l in f:
                if l.strip():
                    e = json.loads(l)
                    out[e["cle"]] = e
    except Exception:
        pass
    return out


def evaluer_contrefactuel(max_par_appel=12):
    """Juge, HEURES_CF heures apres, chaque passage a la porte (ouvert OU bloque) sur les bougies 1h en ratios :
    objectif TP_RATIO x stop touche d'abord -> 'tp', stop d'abord -> 'sl', ni l'un ni l'autre -> 'neutre'.
    Les resultats vont dans porte_entree_eval.jsonl ; bilan_filtres() en deduit ce que chaque filtre a evite / coute.
    A appeler regulierement (tick). Ne touche jamais au portefeuille."""
    try:
        import indicateurs as ind
    except Exception:
        return 0
    deja = _evaluations()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    n = 0
    for rec in dernieres_decisions(400):
        if n >= max_par_appel:
            break
        cle = _cle(rec)
        if cle in deja or not rec.get("sl_pct"):
            continue
        try:
            d0 = datetime.strptime(rec["infos"]["date"], "%Y-%m-%d %H:%M")
        except Exception:
            continue
        age_h = (now - d0).total_seconds() / 3600
        if age_h < HEURES_CF:
            continue
        res, var_fin = "expire", None
        if age_h <= 72:
            try:
                bs = ind.historique_ohlcv(rec["infos"]["sym"], "1h", min(72, int(age_h) + 4))
                t0 = d0.replace(tzinfo=timezone.utc).timestamp()
                apres = [b for b in (bs or []) if float(b.get("temps", 0)) >= t0 - 3600]
                if not apres:
                    continue
                ref = float(apres[0]["ouverture"])
                sl = float(rec["sl_pct"]); tp = float(rec.get("tp_pct") or sl * TP_RATIO_CF)
                res = "neutre"
                for b in apres[:HEURES_CF + 1]:
                    t_sl = float(b["bas"]) <= ref * (1 - sl / 100)
                    t_tp = float(b["haut"]) >= ref * (1 + tp / 100)
                    if t_sl and t_tp: res = "sl"; break      # ambigu -> prudent
                    if t_sl: res = "sl"; break
                    if t_tp: res = "tp"; break
                var_fin = round((float(apres[min(len(apres) - 1, HEURES_CF)]["cloture"]) - ref) / ref * 100, 2)
            except Exception:
                continue
        e = {"cle": cle, "sym": rec["infos"].get("sym"), "date": rec["infos"].get("date"), "ok": bool(rec.get("ok")),
             "verdicts": rec["infos"].get("verdicts", {}), "sl_pct": rec.get("sl_pct"), "tp_pct": rec.get("tp_pct"),
             "resultat": res, "var_fin": var_fin,
             "r": (TP_RATIO_CF if res == "tp" else -1.0 if res == "sl" else
                   (round(max(-1.0, min(TP_RATIO_CF, var_fin / float(rec["sl_pct"]))), 2) if var_fin is not None else 0.0))}
        try:
            with _LOCK:
                with open(LOG_EVAL, "a") as f:
                    f.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")
        except Exception:
            pass
        deja[cle] = e
        n += 1
    if n:
        print(f"  [PORTE] {n} passage(s) juge(s) 8 h apres (contrefactuel)")
    return n


def bilan_filtres():
    """Pour chaque filtre : parmi les candidats qu'il AURAIT bloques, combien auraient fini en stop (pertes evitees),
    en objectif (gains manques), neutres ; et le solde en R (1 R = le risque d'un trade). Idem pour la porte entiere.
    Un filtre qui evite plus de R qu'il n'en coute merite sa place ; sinon il est a revoir (jamais retire automatiquement)."""
    evs = [e for e in _evaluations().values() if e.get("resultat") in ("tp", "sl", "neutre")]
    out = {"n_juges": len(evs), "filtres": {}, "porte": {"ouverts": {"tp": 0, "sl": 0, "neutre": 0, "r": 0.0},
                                                         "bloques": {"tp": 0, "sl": 0, "neutre": 0, "r": 0.0}}}
    for e in evs:
        g = out["porte"]["ouverts" if e.get("ok") else "bloques"]
        g[e["resultat"]] += 1; g["r"] = round(g["r"] + float(e.get("r") or 0), 2)
        for f, v in (e.get("verdicts") or {}).items():
            st = out["filtres"].setdefault(f, {"bloquerait": {"tp": 0, "sl": 0, "neutre": 0, "r": 0.0}, "laisserait": {"tp": 0, "sl": 0, "neutre": 0, "r": 0.0}, "sautes": 0})
            if v is None:
                st["sautes"] += 1; continue
            grp = st["bloquerait" if v is False else "laisserait"]
            grp[e["resultat"]] += 1; grp["r"] = round(grp["r"] + float(e.get("r") or 0), 2)
    for f, st in out["filtres"].items():
        b = st["bloquerait"]; nb = b["tp"] + b["sl"] + b["neutre"]
        # R evite = -(R des trades qu'il aurait bloques) : positif = le filtre a protege, negatif = il a coute des gains
        st["r_evite"] = round(-b["r"], 2)
        st["verdict"] = ("trop peu de cas" if nb < 10 else "utile" if st["r_evite"] > 0 else "a revoir")
    return out


def cadence(pf, sym):
    """Refroidissement par crypto (COOLDOWN_H apres la derniere fermeture) + plafond d'ouvertures du jour, commun a
    tous les chemins (bot et IA). Dates du portefeuille en heure locale du VPS (UTC)."""
    now = datetime.now()
    s = str(sym or "").upper()
    derniere, n_jour = None, 0
    for t in (pf or {}).get("trades_fermes", []) or []:
        try:
            if str(t.get("symbole", "")).upper() == s:
                dt = datetime.strptime(str(t.get("date_fermeture", ""))[:16], "%Y-%m-%d %H:%M")
                if derniere is None or dt > derniere:
                    derniere = dt
            if str(t.get("date_ouverture", ""))[:10] == now.strftime("%Y-%m-%d") and "_PARTIAL" not in str(t.get("source", "")):
                n_jour += 1
        except Exception:
            continue
    for p in (pf or {}).get("positions", []) or []:
        if str(p.get("date_ouverture", ""))[:10] == now.strftime("%Y-%m-%d"):
            n_jour += 1
    depuis_h = round((now - derniere).total_seconds() / 3600, 2) if derniere else None
    if depuis_h is not None and depuis_h < COOLDOWN_H:
        return {"ok": False, "raison": f"refroidissement {s}: fermee il y a {depuis_h} h (< {COOLDOWN_H:g} h)", "depuis_h": depuis_h, "n_jour": n_jour}
    if n_jour >= MAX_OUVERTURES_JOUR:
        return {"ok": False, "raison": f"deja {n_jour} ouvertures aujourd'hui (max {MAX_OUVERTURES_JOUR})", "depuis_h": depuis_h, "n_jour": n_jour}
    return {"ok": True, "raison": "", "depuis_h": depuis_h, "n_jour": n_jour}


def blocage_global(pf, risque_nouveau=1.0):
    """Filtres de la porte qui ne dependent PAS du symbole (fenetres, tendance lente BTC, chaleur, regime).
    Retourne (raison_du_blocage ou None, infos). Sert au cerveau pour ne pas depenser un appel de modele
    quand la porte refuserait de toute facon l'ouverture."""
    infos = {}
    if _actif("FENETRES"):
        b, why = fenetre_interdite()
        if b:
            return f"fenetre interdite: {why}", infos
    tl = tendance_lente_btc() if _actif("TENDANCE_LENTE") else {}
    infos["tendance_lente"] = tl
    if _actif("TENDANCE_LENTE") and tl.get("haussiere") is False:
        return f"BTC sous son EMA {EMA_LENTE_JOURS} jours ({tl.get('ecart_pct')}%)", infos
    if _actif("CHALEUR"):
        ch = chaleur_portefeuille(pf, risque_nouveau=risque_nouveau)
        infos["chaleur"] = ch
        max_pos = MAX_POSITIONS_CRYPTO + (1 if tl.get("haussiere") else 0)
        if ch["n_crypto"] >= max_pos:
            return f"deja {ch['n_crypto']} positions crypto (max {max_pos})", infos
        if ch["risque_apres"] > risque_total_max(pf):
            return f"risque total ouvert {ch['risque_ouvert']:.2f} + {risque_nouveau:.2f} > {risque_total_max(pf):.2f} EUR", infos
    if _actif("BAISSE"):
        try:
            gb = garde_baisse(pf)
            infos["baisse"] = gb
            if not gb["ok"]:
                return gb["raison"], infos
        except Exception:
            pass
    if _actif("REGIME"):
        reg = regime_actuel("BTCUSDT")
        infos["regime"] = reg
        if reg.get("mode") == "turbulent":
            return f"regime turbulent (ATR 1h BTC {reg.get('atr_percentile')}e pct, ADX {reg.get('adx')})", infos
    return None, infos


def contexte_pour_ia():
    """Bloc texte pour le prompt du cerveau : tendance lente, regime, fenetres — en disant ce que la porte FAIT vraiment.
    11/11/2026 : avant, le texte annoncait « aucun achat ne passera la porte » quand BTC etait sous son EMA 84 j alors que ce
    filtre etait desarme (mesure nuisible : -212 R) ; l'analyste repondait RIEN pendant des jours."""
    parts = []
    try:
        des = filtres_desarmes()
        tl = tendance_lente_btc()
        if tl.get("haussiere") is not None:
            if tl["haussiere"]:
                suite = "HAUSSIERE"
            elif _actif("TENDANCE_LENTE"):
                suite = "BAISSIERE -> aucun achat ne passera la porte"
            else:
                suite = ("BAISSIERE mais ce filtre est DESARME (mesure nuisible : il bloquait plus d'objectifs que de stops) "
                         "-> ce n'est PAS une raison de repondre RIEN ; juge chaque crypto sur son setup")
            parts.append(f"TENDANCE LENTE BTC (EMA {EMA_LENTE_JOURS} j): {suite} (prix {tl['ecart_pct']:+.1f}% vs EMA, pente {tl['pente_pct']:+.2f}%/5j)")
        reg = regime_actuel("BTCUSDT")
        if reg.get("mode") != "inconnu":
            parts.append(f"REGIME 1h BTC: {reg['mode'].upper()} (ADX {reg.get('adx')}, ATR {reg.get('atr_pct')}% = {reg.get('atr_percentile')}e percentile)"
                         + (" -> objectif reduit a 1.5x le stop" if reg["mode"] == "range" else "")
                         + (" -> la porte bloque" if reg["mode"] == "turbulent" and _actif("REGIME") else ""))
        b, why = fenetre_interdite()
        if b and _actif("FENETRES"):
            parts.append(f"FENETRE INTERDITE EN CE MOMENT: {why}")
        if des:
            parts.append("FILTRES DE LA PORTE DESARMES (mesures nuisibles, n'en tiens pas compte) : " + ", ".join(sorted(des)))
        armes = [v for k, v in _NOM_FILTRE.items() if v not in des and _actif(k)]
        if armes:
            parts.append("FILTRES ENCORE ARMES : " + ", ".join(sorted(armes)))
    except Exception:
        pass
    return "\n".join(parts)


def statistiques(n=500):
    """Pour le dashboard : nombre de passages / blocages par filtre."""
    decs = dernieres_decisions(n)
    out = {"total": len(decs), "ouvertes": sum(1 for d in decs if d.get("ok")), "bloquees": {}}
    for d in decs:
        if not d.get("ok"):
            k = str(d.get("raison", ""))[:40].split(":")[0]
            out["bloquees"][k] = out["bloquees"].get(k, 0) + 1
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "bilan":
        evaluer_contrefactuel(max_par_appel=60)
        b = bilan_filtres()
        print(f"Passages juges 8 h apres : {b['n_juges']}")
        p = b["porte"]
        print(f"  porte OUVERTE : {p['ouverts']['tp']} objectif / {p['ouverts']['sl']} stop / {p['ouverts']['neutre']} neutre -> {p['ouverts']['r']:+.1f} R")
        print(f"  porte BLOQUEE : {p['bloques']['tp']} objectif / {p['bloques']['sl']} stop / {p['bloques']['neutre']} neutre -> {p['bloques']['r']:+.1f} R (positif = les blocages ont coute des gains ; negatif = ils ont protege)")
        if not b["filtres"]:
            print("  (detail par filtre : les verdicts par filtre ne sont enregistres que depuis le 21/10 ; le tableau se remplit sous 24 h)")
        for f, st in sorted(b["filtres"].items(), key=lambda kv: -kv[1]["r_evite"]):
            bb = st["bloquerait"]
            print(f"  {f:15s} aurait bloque {bb['tp']+bb['sl']+bb['neutre']:3d} (objectif {bb['tp']}, stop {bb['sl']}) -> R evite {st['r_evite']:+.1f} : {st['verdict']}")
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1].strip().strip("\u00a0") == "baisse":
        # lecture seule : l'etat de la garde de baisse et des limites de risque
        try:
            with open(os.path.join(DOSSIER, "paper_trading.json")) as f:
                _pf = json.load(f)
        except Exception as e:
            _pf = {}
            print("portefeuille illisible :", str(e)[:80])
        _tl = tendance_lente_btc()
        _gb = garde_baisse(_pf, _tl)
        _etat = {True: "BAISSIERE", False: "haussiere", None: "inconnue (la garde laisse passer)"}[_gb["baissier"]]
        print(f"Tendance lente BTC (EMA {EMA_LENTE_JOURS} j) : {_etat} | prix {_tl.get('ecart_pct')} % vs EMA")
        print(f"Garde de baisse : {'armee' if _actif('BAISSE') else 'COUPEE (PORTE_BAISSE=0)'} | positions crypto {_gb['n_crypto']}/{_gb['max_positions']} | "
              f"stops recents {_gb['stops']}/{_gb['stops_max']}")
        print("  => " + (_gb["raison"] if not _gb["ok"] else "achats autorises par la garde"))
        _d = filtres_desarmes()
        print("Filtres desarmes par le bilan : " + (", ".join(sorted(_d)) or "aucun") + " | limites de risque toujours armees : " + ", ".join(sorted(LIMITES_DE_RISQUE)))
        _c = cadence(_pf, "")
        print(f"Ouvertures aujourd'hui : {_c.get('n_jour')}/{MAX_OUVERTURES_JOUR} | positions crypto max hors baisse : {MAX_POSITIONS_CRYPTO}")
        sys.exit(0)
    sym = sys.argv[1] if len(sys.argv) > 1 else "ETHUSDT"
    print("Tendance lente BTC :", tendance_lente_btc())
    print("Regime BTC 1h     :", regime_actuel("BTCUSDT"))
    print("Fenetre interdite :", fenetre_interdite())
    print(f"Liquidite {sym}   :", liquidite(sym, 100))
    try:
        import indicateurs as ind
        b = ind.historique_ohlcv(sym, "1h", 48)
        print(f"CUSUM {sym}        :", cusum_evenement([x["cloture"] for x in b]))
    except Exception as e:
        print("CUSUM indisponible:", e)
    print("\nVerdict complet   :", json.dumps(verifier(sym, 0, {}, {"positions": []}, 100, 1.0, "test"), ensure_ascii=False, default=str)[:600])
    print("\nStatistiques      :", statistiques())
