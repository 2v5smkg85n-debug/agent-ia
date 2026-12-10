#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
installer_hausse_hebdo.py — le momentum hebdomadaire entre dans le bot papier, SANS condition sur le bitcoin (10/12/2026).

LA DEMANDE (10/12/2026, 20 h 11) : « Ajoute le momentum hebdomadaire sans condition bitcoin au bot papier ».

LA STRATEGIE (nom dans le bot : hausse_hebdo — le mot « momentum » designe deja une ancienne strategie du bot, mesuree
perdante et sur la liste noire ; un autre nom evite de les confondre dans les comptes)
  - Achat : la derniere bougie journaliere TERMINEE cloture plus haut que celle d'il y a 28 jours. Rien d'autre :
    aucune condition sur le bitcoin (choix de l'utilisateur).
  - Tenue : 7 jours (la barriere de temps des strategies de tendance, 168 h), puis sortie au prix du moment.
  - Stop LARGE : 2 x l'amplitude moyenne des 14 derniers jours (ATR 14 j), borne entre 3 % et 30 %. C'est le stop de la
    mesure. Le stop habituel du bot (2 x ATR 1 h, 3 % au plus) serait touche presque chaque semaine par le simple bruit.
  - Un essai par crypto par 7 jours : apres un stop, la meme crypto n'est pas rachetee avant la fin de sa semaine.
  - Elle passe par le chemin des strategies de tendance deja en place : registre (candidate, donc 1 position a la fois),
    regles du journal des erreurs, porte d'entree, protection du capital. AUCUN filtre n'est retire ni assoupli.

LA TAILLE (a savoir)
  Le bot risque environ 1 EUR par trade : taille = risque / (stop + frais). Avec un stop de 15 %, cela donne 6 a 7 EUR,
  sous le minimum du bot (10 EUR) : toutes les entrees seraient refusees. La taille est donc portee au minimum de
  10 EUR, et la perte au stop devient 1,5 EUR environ (3 EUR au pire, stop de 30 %), toujours sous le plafond de 1 % du
  capital. Le vrai risque est celui annonce a la porte.

CE QUE DIT LA MESURE (rejeu_candidates.py, bougies Kraken en euros, 37 cryptos, 2018 -> 09/2026, frais 0,2 %)
  +1,88 % net par trade [+0,27 ; +3,48], 4 395 trades ; avec ce stop large +0,107 R [-0,010 ; +0,224] : la borne basse
  touche zero. Quand le bitcoin est sous sa moyenne de 84 jours (c'est le cas le 10/12) : -0,85 % [-3,27 ; +1,57], sans
  preuve dans un sens ni dans l'autre. Aucun gain n'est garanti. Ecarts avec la mesure : le bot entre n'importe quel
  jour (les 7 jours de depart mesures donnent +1,88 a +2,33 %), garde un objectif a 3 x le stop avec stop suiveur
  (presque jamais atteint en une semaine), ne tient qu'UNE position a la fois, et ses filtres restent en place.

CE QUE FAIT CE SCRIPT
  1. controle que strategies_tendance.py et journal_erreurs.py contiennent chacun UNE fois les blocs attendus ; sinon
     il s'arrete, affiche l'empreinte du fichier trouve et ne change rien ;
  2. prepare les deux fichiers a part, verifie qu'ils se compilent et que la strategie repond juste sur un essai ;
  3. arrete paper_trading.service et chat_naturel.service (ceux qui tournent) ;
  4. garde les anciens fichiers et registre_strategies.json dans sauvegardes/hausse_hebdo/ ;
  5. pose le code, puis donne a hausse_hebdo le droit d'ouvrir dans le registre ;
  6. relance les services et verifie que le bot tourne ; sinon il remet tout comme avant, et le dit.

Usage :
  python3 installer_hausse_hebdo.py            pose la strategie (ne fait rien si elle est deja posee)
  python3 installer_hausse_hebdo.py etat       dit si elle est posee, son droit, et les cryptos en hausse sur 28 jours
  python3 installer_hausse_hebdo.py annuler    retire le droit et le code (les autres changements des fichiers restent)
Couper sans desinstaller : HAUSSE_HEBDO=0 dans .env, ou python3 registre_strategies.py droit hausse_hebdo off
Options : SANS_REDEMARRAGE=1 (ne touche pas aux services), SANS_DROIT=1 (pose le code sans le droit d'ouvrir),
          CIBLE=<dossier du bot>, ATTENTE_S=<secondes apres relance>.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
TENDANCE = os.path.join(RACINE, "strategies_tendance.py")
JOURNAL = os.path.join(RACINE, "journal_erreurs.py")
REGISTRE_JSON = os.path.join(RACINE, "registre_strategies.json")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "hausse_hebdo")
SERVICES = ("paper_trading.service", "chat_naturel.service")
BOT = SERVICES[0]
NOM = "hausse_hebdo"
MOTIF = "demande de l'utilisateur du 10/12/2026 : momentum hebdomadaire sans condition bitcoin (mesure sur huit ans : rejeu_candidates.py)"

# ---------------------------------------------------------------------------------------------- strategies_tendance.py
T1_ANCIEN = r'''TENDANCE = ("donchian_breakout", "tsmom")
'''
T1_NOUVEAU = r'''TENDANCE = ("donchian_breakout", "tsmom", "hausse_hebdo")
'''

T2_ANCIEN = r'''HORIZONS_SCORE = (5, 10, 20, 30, 60, 90, 150, 250, 360)
'''
T2_NOUVEAU = r'''HORIZONS_SCORE = (5, 10, 20, 30, 60, 90, 150, 250, 360)
# Hausse hebdomadaire (10/12/2026, demande de l'utilisateur : « le momentum hebdomadaire sans condition bitcoin »).
HEBDO_JOURS = int(_env("HAUSSE_HEBDO_JOURS", "28"))            # hausse mesuree sur 4 semaines de bougies journalieres terminees
HEBDO_ATR_J = int(_env("HAUSSE_HEBDO_ATR_J", "14"))            # stop large : HEBDO_ATR_MULT x ATR sur 14 jours
HEBDO_ATR_MULT = float(_env("HAUSSE_HEBDO_ATR_MULT", "2.0"))
HEBDO_SL_MIN = float(_env("HAUSSE_HEBDO_SL_MIN", "3.0"))       # bornes du stop large, en %
HEBDO_SL_MAX = float(_env("HAUSSE_HEBDO_SL_MAX", "30.0"))
HEBDO_PAUSE_J = int(_env("HAUSSE_HEBDO_PAUSE_J", "7"))         # un essai par crypto par 7 jours
'''

T3_ANCIEN = r'''# ------------------------------------------------------------------ interface pour paper_trading
'''
T3_NOUVEAU = r'''# ------------------------------------------------------------------ hausse hebdomadaire (10/12/2026)
# Mesure sur huit ans (rejeu_candidates.py, 37 cryptos, bougies Kraken en euros, frais 0,2 %) : acheter une crypto en
# hausse sur 4 semaines closes et la tenir 7 jours rend +1,88 % net par trade [+0,27 ; +3,48] (n = 4 395) ; avec un stop
# large de 2 x ATR 14 jours : +0,107 R [-0,010 ; +0,224]. Quand le bitcoin est sous sa moyenne de 84 jours, la meme
# regle donne -0,85 % [-3,27 ; +1,57] : l'utilisateur a choisi de NE PAS mettre de condition sur le bitcoin.
# Regle : derniere bougie journaliere TERMINEE au-dessus de la cloture d'il y a HEBDO_JOURS jours. Tenue 7 jours (barriere
# de temps des strategies de tendance), stop large, pas de sortie propre. Un essai par crypto par HEBDO_PAUSE_J jours.
# HAUSSE_HEBDO=0 dans .env coupe cette strategie seule ; TENDANCE=0 coupe les trois.
def hausse_hebdo_active():
    return actif() and str(_env("HAUSSE_HEBDO", "1")).strip().lower() not in ("0", "false", "non", "off")


def _indice_termine(b1d):
    return len(b1d) - 2 if _bougie_en_cours(b1d, "1d") else len(b1d) - 1


def _stop_large_pct(c, h, l, i):
    """Stop large en % : HEBDO_ATR_MULT x moyenne des amplitudes vraies des HEBDO_ATR_J derniers jours termines,
    rapportee a la derniere cloture, bornee entre HEBDO_SL_MIN et HEBDO_SL_MAX. None si une bougie manque."""
    if i < HEBDO_ATR_J or not c[i]:
        return None
    tr = []
    for k in range(i - HEBDO_ATR_J + 1, i + 1):
        if h[k] is None or l[k] is None or c[k - 1] is None:
            return None
        tr.append(max(h[k] - l[k], abs(h[k] - c[k - 1]), abs(l[k] - c[k - 1])))
    pct = HEBDO_ATR_MULT * (sum(tr) / len(tr)) / c[i] * 100.0
    return round(min(HEBDO_SL_MAX, max(HEBDO_SL_MIN, pct)), 2)


def stop_large(sym, b1d=None):
    """Stop large (en %) d'une position hausse_hebdo sur cette crypto, ou None si les bougies journalieres manquent."""
    b1d = b1d or _bougies(sym, "1d", HEBDO_JOURS + HEBDO_ATR_J + 20)
    c, h, l, _v = _series(b1d)
    i = _indice_termine(b1d)
    return _stop_large_pct(c, h, l, i) if i >= 0 else None


def _essai_recent(sym, maintenant=None):
    """Date d'ouverture du dernier essai hausse_hebdo sur cette crypto s'il a moins de HEBDO_PAUSE_J jours (position
    ouverte ou trade ferme), sinon None. Portefeuille illisible : 'portefeuille illisible' (pas d'achat ce cycle)."""
    import json
    from datetime import datetime, timedelta
    chemin = os.path.join(DOSSIER, "paper_trading.json")
    if not os.path.isfile(chemin):
        return None
    try:
        with open(chemin) as f:
            pf = json.load(f)
    except Exception:
        return "portefeuille illisible"
    limite = (maintenant or datetime.now()) - timedelta(days=HEBDO_PAUSE_J)
    dernier = None
    for t in list(pf.get("positions") or []) + list(pf.get("historique") or []):
        if str(t.get("strategie") or "").lower() != "hausse_hebdo" or t.get("symbole") != sym:
            continue
        try:
            d = datetime.strptime(str(t.get("date_ouverture")), "%Y-%m-%d %H:%M")
        except Exception:
            continue
        if d > limite and (dernier is None or d > dernier):
            dernier = d
    return dernier.strftime("%Y-%m-%d %H:%M") if dernier else None


def hausse_hebdo(sym, b1d=None):
    """dict signal/raison/r_pct/sl_pct. Aucune condition sur le bitcoin (choix de l'utilisateur, 10/12/2026)."""
    out = {"signal": False, "raison": "", "r_pct": None, "sl_pct": None}
    b1d = b1d or _bougies(sym, "1d", HEBDO_JOURS + HEBDO_ATR_J + 20)
    c, h, l, v = _series(b1d)
    i = _indice_termine(b1d)
    if i < max(HEBDO_JOURS, HEBDO_ATR_J) or not c[i] or not c[i - HEBDO_JOURS]:
        out["raison"] = "bougies journalieres insuffisantes"
        return out
    t = _f(b1d[i], "temps")
    if t:
        t = t / 1000.0 if t > 1e11 else t
        if time.time() - t > 3 * 86400:
            out["raison"] = "bougies journalieres trop anciennes"
            return out
    r = c[i] / c[i - HEBDO_JOURS] - 1.0
    out["r_pct"] = round(r * 100, 2)
    out["sl_pct"] = _stop_large_pct(c, h, l, i)
    if r <= 0:
        out["raison"] = f"rendement {HEBDO_JOURS} j {r * 100:+.1f} % <= 0"
        return out
    if any(x > 0 for x in v) and sum(1 for x in v[i - 6:i + 1] if x > 0) < 6:
        out["raison"] = "volume absent sur la derniere semaine"
        return out
    if out["sl_pct"] is None:
        out["raison"] = "stop large incalculable"
        return out
    essai = _essai_recent(sym)
    if essai:
        out["raison"] = f"deja essayee ({essai}) : un essai par crypto par {HEBDO_PAUSE_J} jours"
        return out
    out["signal"] = True
    out["raison"] = (f"hausse de {r * 100:+.1f} % sur {HEBDO_JOURS} jours (bougie journaliere terminee) ; tenue 7 jours, "
                     f"stop large {out['sl_pct']} % ({HEBDO_ATR_MULT:g} x ATR {HEBDO_ATR_J} j)")
    return out


# ------------------------------------------------------------------ interface pour paper_trading
'''

T4_ANCIEN = r'''                        "strategie": "tsmom", "score": 2, "raison": t["raison"]})
'''
T4_NOUVEAU = r'''                        "strategie": "tsmom", "score": 2, "raison": t["raison"]})
        if hausse_hebdo_active():
            hh = hausse_hebdo(sym, b1d=b1d)
            if hh.get("signal"):
                out.append({"symbole": sym, "prix_entree": prix, "nom": nom or sym, "marche": marche, "source": "tendance",
                            "strategie": "hausse_hebdo", "score": 2, "raison": hh["raison"], "sl_large": hh.get("sl_pct")})
'''

T5_ANCIEN = r'''    if s == "tsmom":
        return sortie_tsmom(sym)
    return False, "pas une strategie de tendance"
'''
T5_NOUVEAU = r'''    if s == "tsmom":
        return sortie_tsmom(sym)
    if s == "hausse_hebdo":
        return False, "tenue 7 jours : stop large ou barriere de temps, pas de sortie propre"
    return False, "pas une strategie de tendance"
'''

BLOCS_TENDANCE = ((T1_ANCIEN, T1_NOUVEAU), (T2_ANCIEN, T2_NOUVEAU), (T3_ANCIEN, T3_NOUVEAU), (T4_ANCIEN, T4_NOUVEAU), (T5_ANCIEN, T5_NOUVEAU))

# ---------------------------------------------------------------------------------------------- journal_erreurs.py
J1_ANCIEN = r'''    # Taille minimale : avec 1 EUR de risque, montant = 1 / (stop + frais) -> 100 EUR a 0.8 % de stop mais 31 EUR a 3 %.
'''
J1_NOUVEAU = r'''    # --- hausse hebdomadaire (10/12/2026) : la mesure sur huit ans tient 7 jours avec un stop LARGE (2 x ATR 14 jours,
    # 15 % en moyenne), pas le stop 2 x ATR 1 h plafonne a 3 % des autres strategies (le bruit d'une semaine le toucherait
    # presque a chaque fois). La taille reste risque / (stop + frais) ; si elle tombe sous le minimum du bot, elle est
    # portee au minimum et c'est le risque REEL (un peu plus grand) qui est annonce a la porte. Le plafond de risque
    # (RISQUE_MAX_PCT) est verifie ici. Aucun filtre n'est saute.
    if _tendance and str(strategie or "").lower() == "hausse_hebdo":
        _refus_h = {"ok": False, "ctx": ctx, "montant": 0, "sl_pct": None, "tp_pct": None, "barriere_h": None}
        try:
            _sl_large = _st.stop_large(sym)
        except Exception:
            _sl_large = None
        if not _sl_large:
            return dict(_refus_h, raison="hausse_hebdo: stop large incalculable (bougies journalieres manquantes)")
        try:
            import stop_atr as _sa_h
            _frais_h = float(_sa_h.FRAIS_AR_PCT)
            _plafond_h = max(float(_sa_h.RISQUE_EUR), float(liquidites) * float(_sa_h.RISQUE_MAX_PCT) / 100.0)
        except Exception:
            _frais_h, _plafond_h = 0.2, max(float(RISQUE_EUR), float(liquidites) * 0.01)
        sl = float(_sl_large)
        tp = round(sl * float(_st.TP_RATIO), 2)
        barriere = int(_st.BARRIERE_H)
        montant = float(risque_eur) / ((sl + _frais_h) / 100.0)
        try:
            import registre_strategies as _rs_h
            montant = montant * float(_rs_h.facteur_taille(strategie, regime) or 1.0)
        except Exception:
            pass
        _note_h = ""
        if montant < MONTANT_MIN:
            montant, _note_h = float(MONTANT_MIN), f" (taille portee au minimum de {MONTANT_MIN:.0f} EUR)"
        montant = round(min(montant, max(0.0, liquidites - liquidite_min)), 2)
        risque_eur = round(montant * (sl + _frais_h) / 100.0, 2)
        if risque_eur > _plafond_h:
            return dict(_refus_h, raison=f"hausse_hebdo: perte au stop {risque_eur:.2f} EUR > plafond {_plafond_h:.2f} EUR", sl_pct=sl, tp_pct=tp, barriere_h=barriere)
        raison_sl = (f"hausse_hebdo: stop large {sl}% (2 x ATR 14 j) | objectif {tp}% | barriere {barriere} h | montant {montant:.2f} EUR"
                     f"{_note_h} = perte au stop {risque_eur:.2f} EUR frais compris | regime {regime}")
    # Taille minimale : avec 1 EUR de risque, montant = 1 / (stop + frais) -> 100 EUR a 0.8 % de stop mais 31 EUR a 3 %.
'''

BLOCS_JOURNAL = ((J1_ANCIEN, J1_NOUVEAU),)

# Essai dans un dossier a part : le fichier corrige, de fausses bougies, aucun reseau.
ESSAI = r'''
import time
import strategies_tendance as st

def bougies(clotures):
    n, fin = len(clotures), time.time() - 2 * 86400
    return [{"temps": fin - (n - 1 - k) * 86400, "ouverture": x, "haut": x * 1.03, "bas": x * 0.97, "cloture": x, "volume": 10.0}
            for k, x in enumerate(clotures)]

hausse = bougies([100.0 + k for k in range(60)])
baisse = bougies([200.0 - k for k in range(60)])
st._bougies = lambda sym, intervalle, n: hausse if sym == "HAUT" else baisse
st._essai_recent = lambda sym, maintenant=None: None
a, b = st.hausse_hebdo("HAUT"), st.hausse_hebdo("BAS")
assert a["signal"] is True and b["signal"] is False, (a, b)
assert st.HEBDO_SL_MIN <= a["sl_pct"] <= st.HEBDO_SL_MAX and st.stop_large("HAUT") == a["sl_pct"], a
assert st.est_tendance("hausse_hebdo") and st.est_tendance("tsmom") and not st.est_tendance("momentum")
assert st.sortie({"strategie": "hausse_hebdo", "symbole": "HAUT"})[0] is False
assert st.hausse_hebdo_active()
print("ESSAI_OK")
'''


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def poser(texte, blocs):
    """(nouveau texte, etat). etat : 'pose', 'deja' ou un message d'arret (le texte rendu est alors inchange)."""
    faits = [nouveau in texte for _ancien, nouveau in blocs]
    if all(faits):
        return texte, "deja"
    if any(faits):
        return texte, "une partie seulement des blocs est deja posee (%d sur %d)" % (sum(faits), len(blocs))
    sortie = texte
    for k, (ancien, nouveau) in enumerate(blocs, 1):
        n = sortie.count(ancien)
        if n != 1:
            return texte, "le bloc attendu numero %d est present %d fois au lieu d'une" % (k, n)
        sortie = sortie.replace(ancien, nouveau)
    return sortie, "pose"


def retirer(texte, blocs):
    """Chemin inverse de poser : (texte d'avant, 'retire' | 'absent' | message d'arret)."""
    faits = [texte.count(nouveau) for _ancien, nouveau in blocs]
    if not any(faits):
        return texte, "absent"
    if any(n != 1 for n in faits):
        return texte, "les blocs poses ne sont pas tous presents une fois (%s)" % ", ".join(str(n) for n in faits)
    sortie = texte
    for ancien, nouveau in reversed(blocs):
        sortie = sortie.replace(nouveau, ancien)
    return sortie, "retire"


def _lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def _ecrire(chemin, texte):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def _compile(texte, nom):
    try:
        compile(texte, nom, "exec")   # controle de syntaxe seul, aucun fichier ecrit
        return None
    except Exception as e:
        return os.path.basename(nom) + " corrige ne se compile pas : " + str(e)[:160]


def _essai(tendance_corrige):
    """None si la strategie repond juste dans un dossier a part, sinon le message d'erreur."""
    d = tempfile.mkdtemp(prefix="essai_hausse_hebdo_")
    try:
        _ecrire(os.path.join(d, "strategies_tendance.py"), tendance_corrige)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "TENDANCE", "HAUSSE_HEBDO") and not k.startswith("HAUSSE_HEBDO_")}
        r = subprocess.run([sys.executable, "-B", "-c", ESSAI], cwd=d, capture_output=True, text=True, timeout=120, env=env)
        if r.returncode == 0 and "ESSAI_OK" in (r.stdout or ""):
            return None
        return "l'essai de la strategie a echoue : " + ((r.stderr or r.stdout or "").strip().splitlines() or ["sans message"])[-1][:200]
    except Exception as e:
        return "l'essai de la strategie n'a pas pu tourner : " + str(e)[:200]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _actif(service):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", service], timeout=20, capture_output=True).returncode == 0
    except Exception:
        return False


def _sudo(*cmd, delai=120):
    """True si la commande, lancee par sudo sans mot de passe (ou directement si on est deja root), a reussi."""
    try:
        prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
        return subprocess.run(prefixe + list(cmd), timeout=delai, capture_output=True).returncode == 0
    except Exception:
        return False


def _arreter():
    """(etat, services arretes). etat : 'arrete', 'inactif' (rien ne tournait), 'saute' (SANS_REDEMARRAGE=1) ou 'refus' (sudo)."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return "saute", []
    actifs = [s for s in SERVICES if _actif(s)]
    if not actifs:
        return "inactif", []
    if not _sudo("true", delai=20):
        return "refus", []
    arretes = []
    for s in actifs:
        if not _sudo("systemctl", "stop", s):
            for a in arretes:
                _sudo("systemctl", "start", a)
            return "refus", []
        arretes.append(s)
    return "arrete", arretes


def _demarrer(services):
    for s in services:
        _sudo("systemctl", "start", s)
    if services:
        time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    return [s for s in services if not _actif(s)]


def _python(code, delai=180):
    """(code de retour, sortie) d'un petit programme lance dans le dossier du bot, sans ecrire de .pyc."""
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _derniere_ligne(sortie):
    return ((sortie or "").strip().splitlines() or ["sans message"])[-1][:180]


def _garder(chemins):
    """Copie les fichiers presents dans sauvegardes/hausse_hebdo/<date>/ et rend ce dossier."""
    d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S"))
    k = 1
    while os.path.exists(d):
        k += 1
        d = os.path.join(DOSSIER_SAUVEGARDE, time.strftime("%Y%m%d_%H%M%S") + "_%d" % k)
    os.makedirs(d)
    for c in chemins:
        if os.path.isfile(c):
            shutil.copy2(c, os.path.join(d, os.path.basename(c)))
    return d


def _droit(actif):
    """None si le droit d'ouvrir a ete ecrit dans le registre (et relu), sinon le message d'erreur."""
    code = ("import registre_strategies as rs; rs.donner_droit(%r, %s, %r); print('DROIT_' + str(rs.a_le_droit(%r)))"
            % (NOM, "True" if actif else "False", MOTIF if actif else "retrait par installer_hausse_hebdo.py annuler", NOM))
    rc, sortie = _python(code)
    attendu = "DROIT_True" if actif else "DROIT_False"
    return None if rc == 0 and attendu in sortie else _derniere_ligne(sortie)


def _a_le_droit():
    rc, sortie = _python("import registre_strategies as rs; print('DROIT_' + str(rs.a_le_droit(%r)) + ' STATUT_' + str(rs.statut(%r)))" % (NOM, NOM))
    if rc != 0 or "DROIT_" not in sortie:
        return None, None
    ligne = [x for x in sortie.splitlines() if x.startswith("DROIT_")][-1]
    return "DROIT_True" in ligne, ligne.split("STATUT_")[-1].strip()


def _positions():
    try:
        pf = json.loads(_lire(os.path.join(RACINE, "paper_trading.json")))
        return [p for p in pf.get("positions") or [] if str(p.get("strategie") or "").lower() == NOM]
    except Exception:
        return []


ETAT_MARCHE = r'''
import json, os
import strategies_tendance as st
syms = []
try:
    syms = list(json.load(open("top_cryptos.json")).get("top", []))[:40]
except Exception:
    pass
syms = syms or ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "ADAUSDT", "ALGOUSDT"]
print("Reglages : hausse sur %d jours, stop %g x ATR %d j borne %g-%g %%, pause %d jours, active=%s" % (
    st.HEBDO_JOURS, st.HEBDO_ATR_MULT, st.HEBDO_ATR_J, st.HEBDO_SL_MIN, st.HEBDO_SL_MAX, st.HEBDO_PAUSE_J, st.hausse_hebdo_active()))
haut, bas, vide = [], 0, 0
for s in syms:
    try:
        r = st.hausse_hebdo(s)
    except Exception:
        r = {}
    if r.get("r_pct") is None:
        vide += 1
    elif r["r_pct"] > 0:
        haut.append("%s %+.1f %% (stop large %s %%)%s" % (s, r["r_pct"], r.get("sl_pct"), "" if r.get("signal") else " [" + str(r.get("raison"))[:40] + "]"))
    else:
        bas += 1
print("Cryptos suivies : %d | en hausse sur %d jours : %d | en baisse : %d | sans bougies : %d" % (len(syms), st.HEBDO_JOURS, len(haut), bas, vide))
for x in haut:
    print("  " + x)
'''


def etat():
    try:
        e_t = poser(_lire(TENDANCE), BLOCS_TENDANCE)[1]
        e_j = poser(_lire(JOURNAL), BLOCS_JOURNAL)[1]
    except Exception as e:
        print("Fichiers du bot illisibles : " + str(e)[:160])
        return 1
    if e_t != "deja" or e_j != "deja":
        print("La strategie hausse_hebdo n'est pas posee (strategies_tendance.py : %s ; journal_erreurs.py : %s)."
              % ("posee" if e_t == "deja" else "non", "pose" if e_j == "deja" else "non"))
        return 1
    droit, statut = _a_le_droit()
    print("Code pose dans strategies_tendance.py et journal_erreurs.py.")
    print("Droit d'ouvrir : %s | statut au registre : %s (candidate ou probation = 1 position a la fois)"
          % ("oui" if droit else ("non" if droit is not None else "registre illisible"), statut or "?"))
    pos = _positions()
    print("Positions hausse_hebdo ouvertes : %d%s" % (len(pos), "".join(
        " | %s depuis %s, %.2f EUR, stop %s %%" % (p.get("symbole"), p.get("date_ouverture"), float(p.get("montant_eur") or 0), p.get("sl_risque")) for p in pos)))
    rc, sortie = _python(ETAT_MARCHE, delai=240)
    print(sortie.strip() if rc == 0 else "Lecture du marche impossible : " + _derniere_ligne(sortie))
    return 0


def annuler():
    textes = {TENDANCE: _lire(TENDANCE), JOURNAL: _lire(JOURNAL)}
    avant, etats = {}, {}
    for chemin, blocs in ((TENDANCE, BLOCS_TENDANCE), (JOURNAL, BLOCS_JOURNAL)):
        avant[chemin], etats[chemin] = retirer(textes[chemin], blocs)
        if etats[chemin] not in ("retire", "absent"):
            print("ARRET : %s : %s. Rien n'a ete change." % (os.path.basename(chemin), etats[chemin]))
            return 1
    droit, _statut = _a_le_droit()
    if all(e == "absent" for e in etats.values()) and not droit:
        print("Rien a annuler : la strategie hausse_hebdo n'est pas posee et n'a pas de droit d'ouvrir.")
        return 0
    for chemin in avant:
        erreur = _compile(avant[chemin], chemin)
        if erreur:
            print("ARRET : " + erreur + ". Rien n'a ete change.")
            return 1
    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    d = _garder([TENDANCE, JOURNAL, REGISTRE_JSON])
    print("Etat d'avant l'annulation garde dans " + os.path.relpath(d, RACINE) + ".")
    if droit is not False:
        erreur = _droit(False)
        print("Droit d'ouvrir retire du registre." if not erreur else "ATTENTION : le droit n'a pas pu etre retire (" + erreur + ").")
    for chemin in avant:
        if etats[chemin] == "retire":
            _ecrire(chemin, avant[chemin])
    print("Code retire de strategies_tendance.py et journal_erreurs.py (le reste de ces fichiers n'a pas bouge).")
    pos = _positions()
    if pos:
        print("A SAVOIR : %d position hausse_hebdo reste ouverte (%s). Sans ce code, le bot la gere comme une position ordinaire :"
              % (len(pos), ", ".join(str(p.get("symbole")) for p in pos)))
        print("  son stop et sa barriere de 7 jours restent, mais les sorties rapides du bot peuvent la fermer plus tot.")
    en_panne = _demarrer(arretes)
    if en_panne:
        print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))
        return 1
    if bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que l'annulation joue : sudo systemctl restart " + " ".join(SERVICES))
    print("HAUSSE_HEBDO_ANNULEE : la strategie est retiree.")
    return 0


def installer():
    for chemin in (TENDANCE, JOURNAL):
        if not os.path.isfile(chemin):
            print("ARRET : " + chemin + " introuvable. Rien n'a ete change.")
            return 1
    textes = {TENDANCE: _lire(TENDANCE), JOURNAL: _lire(JOURNAL)}
    nouveaux, etats = {}, {}
    for chemin, blocs in ((TENDANCE, BLOCS_TENDANCE), (JOURNAL, BLOCS_JOURNAL)):
        nouveaux[chemin], etats[chemin] = poser(textes[chemin], blocs)
        if etats[chemin] not in ("pose", "deja"):
            print("ARRET : %s : %s. Ce n'est pas une version connue." % (os.path.basename(chemin), etats[chemin]))
            print("Empreinte sha256 du fichier trouve : " + empreinte(textes[chemin]))
            print("Rien n'a ete change.")
            return 1
    avec_droit = os.environ.get("SANS_DROIT") != "1"
    a_poser = [c for c in (TENDANCE, JOURNAL) if etats[c] == "pose"]
    droit, _statut = _a_le_droit() if avec_droit else (None, None)
    if not a_poser and (droit or not avec_droit):
        print("La strategie hausse_hebdo est deja posee%s : rien a faire." % (" et a le droit d'ouvrir" if droit else ""))
        print("HAUSSE_HEBDO_POSEE : deja en place.")
        return 0

    erreur = None
    for chemin in a_poser:
        erreur = erreur or _compile(nouveaux[chemin], chemin)
    erreur = erreur or _essai(nouveaux[TENDANCE])
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    print("Code pret : il se compile et la strategie repond juste sur l'essai (dans un dossier a part, sans reseau).")

    bot, arretes = _arreter()
    if bot == "refus":
        print("ARRET : sudo demande un mot de passe, le bot n'a pas pu etre arrete. Rien n'a ete change.")
        return 1
    d = _garder([TENDANCE, JOURNAL, REGISTRE_JSON])
    registre_avant = _lire(REGISTRE_JSON) if os.path.isfile(REGISTRE_JSON) else None
    print("Etat d'avant garde dans " + os.path.relpath(d, RACINE) + ".")

    def retour_arriere(motif):
        for chemin in a_poser:
            _ecrire(chemin, textes[chemin])
        if avec_droit:
            if registre_avant is not None:
                _ecrire(REGISTRE_JSON, registre_avant)
            elif os.path.isfile(REGISTRE_JSON):
                os.remove(REGISTRE_JSON)
        en_panne = _demarrer(arretes)
        print("RETOUR ARRIERE : " + motif + ". Les fichiers d'avant ont ete remis"
              + (" et le bot tourne." if not en_panne else ". ATTENTION : ne tourne pas : " + ", ".join(en_panne) + " (sudo systemctl status " + BOT + ")."))
        return 1

    for chemin in a_poser:
        _ecrire(chemin, nouveaux[chemin])
    if a_poser:
        print("Code pose : " + ", ".join(os.path.basename(c) for c in a_poser) + ".")
    rc, sortie = _python("import strategies_tendance as st, journal_erreurs; assert st.est_tendance(%r); print('IMPORT_OK')" % NOM)
    if rc != 0 or "IMPORT_OK" not in sortie:
        return retour_arriere("le code pose ne se charge pas dans le dossier du bot (" + _derniere_ligne(sortie) + ")")
    if avec_droit and not droit:
        erreur = _droit(True)
        if erreur:
            return retour_arriere("le droit d'ouvrir n'a pas pu etre ecrit au registre (" + erreur + ")")
        print("Droit d'ouvrir donne a hausse_hebdo dans le registre (candidate : 1 position a la fois).")
    elif not avec_droit:
        print("SANS_DROIT=1 : le code est pose, la strategie signale mais n'ouvre pas.")

    en_panne = _demarrer(arretes)
    if en_panne:
        for s in arretes:
            _sudo("systemctl", "stop", s)
        return retour_arriere("apres relance, ne tourne pas : " + ", ".join(en_panne))
    if bot == "arrete":
        print("Services relances et actifs : " + ", ".join(arretes) + ".")
    elif bot == "saute" and _actif(BOT):
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que le bot charge la strategie : sudo systemctl restart " + " ".join(SERVICES))
    print("Rappel : taille au minimum du bot (10 EUR le plus souvent), perte au stop 1,5 EUR environ, 3 EUR au pire ; aucun gain garanti.")
    print("Voir : python3 installer_hausse_hebdo.py etat | Retirer : python3 installer_hausse_hebdo.py annuler")
    print("HAUSSE_HEBDO_POSEE : la strategie est en place.")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "etat":
        sys.exit(etat())
    if mode == "annuler":
        sys.exit(annuler())
    if mode:
        print("Usage : python3 installer_hausse_hebdo.py [etat|annuler]")
        sys.exit(2)
    sys.exit(installer())
