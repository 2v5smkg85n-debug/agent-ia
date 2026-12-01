#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""protection_capital.py — Circuit breaker: protège le capital en suspendant
les nouvelles entrées en cas de drawdown profond ou de pertes consécutives.

LEÇON #1 de la mémoire du marché: "survis aux bears" (BTC -83%, ETH -94%).
Avant le vrai argent, il faut un filet de sécurité automatique.

Déclencheurs:
  - drawdown >= 12% depuis le peak du portefeuille -> pause
  - >= 5 pertes consécutives (trades fermés) -> pause
  - reprise auto apres RESUME_DELAI (30 min), puis RESUME_GRACE (1 h) sans re-pause pour pertes consecutives
    (le message Telegram annoncait a tort une reprise « quand les conditions s'ameliorent » : corrige le 25/11/2026)

État persisté dans protection_capital.json (peak, paused, raison, last_alert).
Alerte Telegram throttlée (1x/h max) sur transition pause.

Intégration: ouvrir_position appelle verifier_pause(pf) au tout début;
si True, skip l'entrée. Toggle: PROTECTION_CAPITAL=0 pour désactiver.

Option du 01/12/2026, ETEINTE par defaut : COUPE_CIRCUIT_PROGRESSIF=1 dans .env allonge la pause quand les pertes
s'enchainent (30 min a partir de 5 pertes consecutives, 2 h a partir de 7, 6 h a partir de 9). La pause reste
toujours temporaire : le bot reprend seul. Sans cette variable, rien ne change (30 min dans tous les cas).
La pause pour drawdown reste a 30 min dans les deux cas."""
import os
import json
import time
from datetime import datetime

DOSSIER = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(DOSSIER, "protection_capital.json")
PAPER_FILE = os.path.join(DOSSIER, "paper_trading.json")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT = os.getenv("TELEGRAM_CHAT_ID", "")

MAX_DRAWDOWN = 0.12      # 12% drawdown -> pause
MAX_PERTES = 5           # 5 pertes consecutives -> pause
RESUME_DRAWDOWN = 0.06   # auto-resume si drawdown < 6%
RESUME_DELAI = 1800      # auto-resume apres 30 min de pause (evite le deadlock)
RESUME_GRACE = 3600      # 1h de grace apres reprise (pas de re-pause pour pertes)
PALIERS_PROGRESSIFS = ((9, 6 * 3600), (7, 2 * 3600), (5, 1800))   # pertes consecutives -> duree de la pause


def _env(nom, defaut):
    """Lit .env (config_env) puis l'environnement : un service systemd ne charge pas toujours .env."""
    try:
        from config_env import lire
        v = lire(nom, None)
        if v not in (None, ""):
            return v
    except Exception:
        pass
    return os.getenv(nom, defaut)


def progressif():
    return str(_env("COUPE_CIRCUIT_PROGRESSIF", "0")).strip() == "1"


def duree_pause(pertes, pour_pertes=True):
    """Duree de la pause qui commence. Hors option, ou pour un drawdown : RESUME_DELAI (30 min), comme avant."""
    if not pour_pertes or not progressif():
        return RESUME_DELAI
    for seuil, duree in PALIERS_PROGRESSIFS:
        if pertes >= seuil:
            return duree
    return RESUME_DELAI


def regler_progressif(valeur):
    """Ecrit COUPE_CIRCUIT_PROGRESSIF=0 ou 1 dans .env (les autres lignes ne sont pas touchees). Rend le texte a afficher."""
    if str(valeur) not in ("0", "1"):
        return "Valeur refusee : 1 pour allumer la pause progressive, 0 pour l'eteindre. Rien n'a ete change."
    chemin = os.path.join(DOSSIER, ".env")
    try:
        with open(chemin, encoding="utf-8") as f:
            lignes = f.read().splitlines()
    except FileNotFoundError:
        lignes = []
    lignes = [x for x in lignes if not x.strip().startswith("COUPE_CIRCUIT_PROGRESSIF=")]
    lignes.append("COUPE_CIRCUIT_PROGRESSIF=" + str(valeur))
    with open(chemin, "a+", encoding="utf-8") as f:      # sur place : les droits du fichier sont conserves
        f.seek(0)
        f.truncate()
        f.write("\n".join(lignes) + "\n")
    try:
        import config_env
        config_env._CACHE["t"] = 0.0
    except Exception:
        pass
    if str(valeur) == "1":
        return ("Pause progressive ALLUMEE : 30 min a partir de 5 pertes consecutives, 2 h a partir de 7, 6 h a partir de 9. "
                "Le bot reprend toujours seul. Prise en compte dans la minute. Eteindre : python3 protection_capital.py progressif 0")
    return "Pause progressive ETEINTE : 30 min dans tous les cas, comme avant."


def _texte_duree(secondes):
    return f"{secondes // 3600} h" if secondes >= 3600 and secondes % 3600 == 0 else f"{secondes // 60} min"


def _load():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"peak": 0, "paused": False, "raison": "", "last_alert": 0,
                "consecutive_losses": 0}


def _save(s):
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(s, f, indent=2)
    except Exception:
        pass


def _valeur_portefeuille(pf):
    return pf.get("liquidites", 0) + sum(p.get("montant_eur", 0) for p in pf.get("positions", []))


def _pertes_consecutives(pf):
    """Compte les pertes consécutives en partant du dernier trade fermé."""
    fermes = pf.get("trades_fermes", [])
    n = 0
    for t in reversed(fermes):
        try:
            gain = t.get("gain_eur", 0)
            if gain is None:
                gain = t.get("variation_pct", 0)
            if gain < 0:
                n += 1
            else:
                break
        except Exception:
            break
    return n


def _alerter(raison, duree=RESUME_DELAI):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        return
    try:
        import requests
        msg = (f"🛑 CIRCUIT BREAKER ACTIVÉ\n\n"
               f"Entrées suspendues: {raison}\n\n"
               f"Le système protège le capital. Reprise automatique dans {_texte_duree(duree)}, puis "
               f"{RESUME_GRACE // 60} min sans compter les pertes consécutives. En marché baissier, la garde "
               f"de baisse de la porte limite en plus les achats (python3 porte_entree.py baisse).")
        requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                      json={"chat_id": TELEGRAM_CHAT, "text": msg}, timeout=10)
    except Exception:
        pass


def verifier_pause(pf):
    """Vérifie si le trading doit être suspendu. Retourne (pause_bool, raison_str).
    Met à jour l'état persisté + alerte Telegram (throttlée)."""
    s = _load()
    val = _valeur_portefeuille(pf)
    cap = pf.get("capital_initial", 1000)
    # Maj du peak
    if val > s.get("peak", 0):
        s["peak"] = val
    peak = max(s.get("peak", 0), cap)
    dd = (peak - val) / peak if peak > 0 else 0
    pertes = _pertes_consecutives(pf)
    s["consecutive_losses"] = pertes
    was_paused = s.get("paused", False)
    nouveau_pause = False
    raison = ""
    # 1. Auto-resume: verifier EN PREMIER (avant les checks de pause)
    #    Sinon pertes>=5 repause immediatement -> deadlock
    grace_active = time.time() < s.get("grace_until", 0)
    duree = int(s.get("pause_duree") or RESUME_DELAI)
    if was_paused and time.time() - s.get("pause_start", 0) > duree:
        s["paused"] = False
        s["raison"] = ""
        s["pause_start"] = 0
        s["pause_duree"] = 0
        s["grace_until"] = time.time() + RESUME_GRACE
        grace_active = True
        _save(s)
        print(f"  [CIRCUIT BREAKER] reprise auto apres {_texte_duree(duree)} (grace {RESUME_GRACE//60}min)")
        return False, ""
    # 2. Check pause: drawdown toujours actif, pertes ignore pendant grace
    if dd >= MAX_DRAWDOWN:
        raison = f"drawdown {dd*100:.1f}% (seuil {MAX_DRAWDOWN*100:.0f}%)"
        if not was_paused:
            nouveau_pause = True
        s["paused"] = True
        s["raison"] = raison
    elif pertes >= MAX_PERTES and not grace_active:
        raison = f"{pertes} pertes consecutives (seuil {MAX_PERTES})"
        if not was_paused:
            nouveau_pause = True
        s["paused"] = True
        s["raison"] = raison
    _save(s)
    # Alerte Telegram (throttlée 1/h)
    if s.get("paused") and nouveau_pause:
        s["pause_start"] = time.time()
        s["pause_duree"] = duree_pause(pertes, pour_pertes=dd < MAX_DRAWDOWN)
        _save(s)
    if s.get("paused") and (nouveau_pause or time.time() - s.get("last_alert", 0) > 3600):
        _alerter(s.get("raison", ""), int(s.get("pause_duree") or RESUME_DELAI))
        s["last_alert"] = time.time()
        _save(s)
    return s.get("paused", False), s.get("raison", "")


def etat_display():
    """Retourne un résumé lisible de l'état de protection (pour digests)."""
    s = _load()
    try:
        pf = json.load(open(PAPER_FILE))
        val = _valeur_portefeuille(pf)
        cap = pf.get("capital_initial", 1000)
        peak = max(s.get("peak", 0), cap)
        dd = (peak - val) / peak * 100 if peak > 0 else 0
        pertes = _pertes_consecutives(pf)
    except Exception:
        val = dd = pertes = 0
    statut = "🛑 PAUSE" if s.get("paused") else "✅ ACTIF"
    return (f"Protection capital: {statut} | valeur {val:.2f}€ | drawdown {dd:.1f}% "
            f"(seuil {MAX_DRAWDOWN*100:.0f}%) | pertes consecutives {pertes}/{MAX_PERTES}")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "progressif":
        print(regler_progressif(sys.argv[2].strip() if len(sys.argv) > 2 else ""))
        sys.exit(0)
    print("=" * 60)
    print("PROTECTION DU CAPITAL (circuit breaker)")
    print("=" * 60)
    try:
        pf = json.load(open(PAPER_FILE))
        pause, raison = verifier_pause(pf)
        print(f"Valeur portefeuille: {_valeur_portefeuille(pf):.2f}€")
        print(f"Peak enregistré: {_load().get('peak', 0):.2f}€")
        print(f"Pertes consecutives: {_pertes_consecutives(pf)}")
        print(f"Statut: {'🛑 PAUSE — ' + raison if pause else '✅ ACTIF (entrées autorisées)'}")
        print("Pause progressive (COUPE_CIRCUIT_PROGRESSIF) : " + ("OUI : 30 min a 5 pertes, 2 h a 7, 6 h a 9" if progressif()
                                                                 else "NON : 30 min dans tous les cas"))
        print()
        print(etat_display())
    except Exception as e:
        print(f"Erreur: {e}")
