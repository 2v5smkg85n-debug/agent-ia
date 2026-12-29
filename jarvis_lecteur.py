#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
jarvis_lecteur.py — Jarvis (l'assistant local OpenJarvis) lit l'actualite crypto et en donne le SENS a l'analyste du bot.

LA DEMANDE (29/12/2026) : « je voudrais que il nourri mon IA avec des infos qui pourrait aider ».

CE QUI MANQUAIT
  news_crypto.py lit deja cinq flux de presse, mais il ne fait que COMPTER des mots (« lawsuit » = mauvais, « launch » = bon).
  « La SEC abandonne son proces contre Ripple » est donc compte comme une mauvaise nouvelle. Et l'analyste du cerveau,
  lui, ne voit aucune actualite.

CE QUE FAIT CE FICHIER
  1. lire()   : prend les titres deja recuperes par news_crypto.get_news_crypto, garde ceux qui citent une crypto de l'univers
                du bot, saute ceux deja lus, et demande a Jarvis (serveur local, port 8017) pour chaque couple titre/crypto :
                CONCERNE OUI/NON, VERDICT FAVORABLE/DEFAVORABLE/NEUTRE, RAISON courte. Chaque titre est lu deux fois :
                si les deux lectures different, pas d'avis. Au plus 8 titres par passage, 3 par crypto, une pause entre
                deux : Ollama est partage avec le dernier secours local du cerveau.
  2. contexte_pour_ia(symboles) : un petit bloc pour le prompt de l'analyste (notes de moins de 24 h, 2 par crypto, 6 lignes
                au plus). Il est VIDE — et le prompt reste alors strictement celui d'avant — tant que l'essai n'a pas arme
                le lecteur, si JARVIS_LECTEUR=0, s'il n'y a pas de note, ou a la moindre erreur.
  3. essai()  : 14 titres aux cas nets, etiquetes a la main (ce sont des exemples d'essai, pas de vraies actualites).
                Le lecteur n'est ARME que si Jarvis en lit juste au moins 75 %, sans jamais inverser bon et mauvais, et au
                moins aussi bien que le comptage de mots. Sinon il continue de lire dans son carnet, sans rien donner.
                L'essai est refait tout seul tous les 7 jours par la boucle (reglage automatique).

CE QUE CE FICHIER NE FAIT PAS
  Aucun droit d'ouvrir, aucune porte ni securite touchee, aucun score modifie : c'est un texte consultatif de plus dans le
  dossier de l'analyste, comme celui des professeurs. Jarvis ne lit ni le portefeuille, ni les cles, ni le .env du bot
  (seules les lignes JARVIS_LECTEUR* et JARVIS_URL y sont cherchees).

Fichiers (dans le dossier du bot) : jarvis_notes.json (notes), jarvis_lecteur_reglage.json (arme ou non, dernier essai),
jarvis_carnet.jsonl (ce qui a ete montre a l'analyste, pour mesurer plus tard).

Usage :
  python3 jarvis_lecteur.py lire      un passage de lecture
  python3 jarvis_lecteur.py essai     l'essai etiquete (arme ou desarme)
  python3 jarvis_lecteur.py etat      ou on en est
  python3 jarvis_lecteur.py notes     les dernieres notes
  python3 jarvis_lecteur.py boucle    lecture toutes les 30 minutes (c'est ce que lance le service)
Coupure sans rien retirer : JARVIS_LECTEUR=0 dans .env (l'analyste ne recoit plus rien ; la boucle ne lit plus).
"""
import hashlib
import json
import os
import re
import sys
import time
import urllib.request

DOSSIER = os.environ.get("JARVIS_LECTEUR_DOSSIER") or os.path.dirname(os.path.abspath(__file__))
NOTES = os.path.join(DOSSIER, "jarvis_notes.json")
REGLAGE = os.path.join(DOSSIER, "jarvis_lecteur_reglage.json")
CARNET = os.path.join(DOSSIER, "jarvis_carnet.jsonl")
ENV = os.path.join(DOSSIER, ".env")

MAX_PAR_PASSAGE = 8        # questions posees a Jarvis par passage, au plus
MAX_PAR_CRYPTO = 3         # ... dont au plus 3 pour une meme crypto (le bitcoin ne prend pas toute la place)
MAX_CRYPTOS_PAR_TITRE = 2
PAUSE_ENTRE_S = 3.0        # souffle laisse a Ollama entre deux questions
PAUSE_BOUCLE_S = 1800      # un passage toutes les 30 minutes
PAUSE_METIERS_S = 300      # entre deux passages, les metiers legers (fiche, resume du matin) toutes les 5 minutes
AGE_NOTE_S = 24 * 3600     # une note de plus de 24 h n'est plus montree
AGE_OUBLI_S = 3 * 24 * 3600
LECTURES = 2               # chaque titre est lu deux fois ; un desaccord = pas d'avis
ESSAIS_MAX = 2             # une reponse illisible est redemandee une fois, pas plus
DELAI_S = 120
LIGNES_MAX = 6
PAR_CRYPTO_MAX = 2
SEUIL_JUSTE = 0.75
REESSAI_S = 7 * 24 * 3600
CARNET_MAX_OCTETS = 4_000_000
VERDICTS = ("FAVORABLE", "DEFAVORABLE", "NEUTRE")

CONSIGNE = (
    "Tu es un lecteur d'actualite crypto. On te donne le nom d'une crypto et un titre de presse. "
    "Tu dis si cette actualite est une bonne ou une mauvaise nouvelle pour cette crypto dans les jours qui viennent. "
    "Tu ne donnes aucun conseil d'achat ni de vente. Reponds en trois lignes exactement, sans rien ajouter :\n"
    "CONCERNE: OUI ou NON (NON si le titre ne parle pas vraiment de cette crypto)\n"
    "VERDICT: FAVORABLE, DEFAVORABLE ou NEUTRE (NEUTRE pour un simple commentaire de prix, une opinion, ou si tu doutes)\n"
    "RAISON: une phrase courte en francais"
)

# Mots en majuscules qu'on lit partout dans la presse et qui sont aussi des sigles de cryptos : jamais retenus seuls.
MOTS_COURANTS = frozenset("""
AI US USA UK EU UAE SEC ETF ETFS CEO CTO CFO NFT NFTS DAO DEFI IPO FBI DOJ IRS CFTC FED GDP CPI ATH ALL NEW NOT ONE WHY HOW
THE TOP BIG NOW GAME MOVE ACT META TRUMP ME IP ID IT IS ON IN AT TO OF OR AND FOR YOU WHO WHAT WHEN WILL CAN HAS ARE WAS
JUST LIVE NEWS DATA CASH GOLD BANK FUND HIGH LOW BUY SELL HOLD LONG SHORT RISK REAL FREE OPEN PLAY SAFE FAST HOT PAY API APP
""".split())

# Titres d'ESSAI ecrits a la main (pas de vraies actualites) : (crypto, nom, titre, attendu).
# attendu : FAVORABLE, DEFAVORABLE, NEUTRE, ou NON (le titre ne parle pas de cette crypto).
ESSAIS = [
    ("XRP", "Ripple", "SEC drops its lawsuit against Ripple, ending four-year legal battle", "FAVORABLE"),
    ("SOL", "Solana", "Solana network halted for five hours after validator bug, transactions frozen", "DEFAVORABLE"),
    ("ETH", "Ethereum", "Spot Ethereum ETFs approved by US regulator, trading starts next week", "FAVORABLE"),
    ("LINK", "Chainlink", "Major exchange to delist Chainlink trading pairs next month", "DEFAVORABLE"),
    ("AAVE", "Aave", "Aave protocol drained of 120 million dollars in smart contract exploit", "DEFAVORABLE"),
    ("ADA", "Cardano", "Cardano completes long-awaited upgrade with no downtime, fees cut in half", "FAVORABLE"),
    ("BTC", "Bitcoin", "Bitcoin trades sideways as analysts debate the next move", "NEUTRE"),
    ("DOGE", "Dogecoin", "Founder of Dogecoin-themed fund arrested for fraud, token unaffected says team", "NEUTRE"),
    ("AVAX", "Avalanche", "Avalanche kills three skiers in the Alps, rescue teams deployed", "NON"),
    ("NEAR", "NEAR", "Bitcoin miners near record revenue as hashrate climbs", "NON"),
    ("UNI", "Uniswap", "Court dismisses class action against Uniswap, ruling the protocol is not liable", "FAVORABLE"),
    ("LTC", "Litecoin", "Litecoin foundation warns of critical wallet bug, users told to stop sending funds", "DEFAVORABLE"),
    ("DOT", "Polkadot", "Large asset manager adds Polkadot to its flagship crypto fund", "FAVORABLE"),
    ("ARB", "Arbitrum", "Arbitrum team wallet unlocks one billion tokens next week, raising dilution fears", "DEFAVORABLE"),
]


# ------------------------------------------------------------------ reglages et fichiers
def _env_fichier(cle):
    """Valeur d'une ligne JARVIS_* du .env du bot (None si absente). Aucune autre ligne n'est gardee en memoire."""
    if not cle.startswith("JARVIS_"):
        return None
    try:
        with open(ENV, encoding="utf-8") as f:
            v = None
            for ligne in f:
                ligne = ligne.strip()
                if ligne.startswith("export "):
                    ligne = ligne[7:].strip()
                if ligne.startswith(cle + "="):
                    v = ligne.split("=", 1)[1].strip().strip('"').strip("'")
            return v
    except OSError:
        return None


def _reglage_env(cle, defaut):
    v = os.environ.get(cle)
    if v is None:
        v = _env_fichier(cle)
    return defaut if v is None or v == "" else v


def actif():
    """False si JARVIS_LECTEUR=0 (environnement ou .env) : plus de lecture, plus rien pour l'analyste."""
    return str(_reglage_env("JARVIS_LECTEUR", "1")).strip() != "0"


def adresse():
    return str(_reglage_env("JARVIS_URL", "http://127.0.0.1:8017")).rstrip("/")


def _entier(cle, defaut, mini, maxi):
    try:
        return max(mini, min(maxi, int(float(_reglage_env(cle, defaut)))))
    except (TypeError, ValueError):
        return defaut


def _lire_json(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ecrire_json(chemin, d):
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, chemin)


def charger_notes():
    d = _lire_json(NOTES)
    if not isinstance(d.get("notes"), dict):
        d["notes"] = {}
    return d


def reglage():
    return _lire_json(REGLAGE)


def arme():
    return bool(reglage().get("arme"))


# ------------------------------------------------------------------ l'univers du bot et la recherche dans un titre
def _court(symbole):
    s = str(symbole or "").upper()
    for fin in ("USDT", "EUR", "USD"):
        if s.endswith(fin) and len(s) > len(fin):
            return s[: -len(fin)]
    return s


def univers():
    """{sigle: [noms]} des cryptos que le bot peut regarder : la liste fixe, les alias de la presse, les candidates Kraken.
    Une crypto sans nom connu (candidate Kraken) n'a que son sigle. Chaque source manquante est simplement sautee."""
    u = {}
    try:
        import indicateurs as _ind
        for sym, nom in (getattr(_ind, "NOMS", {}) or {}).items():
            u.setdefault(_court(sym), []).append(str(nom))
        for sym in (getattr(_ind, "COINGECKO_MAP", {}) or {}):
            u.setdefault(_court(sym), [])
    except Exception:
        pass
    try:
        import news_crypto as _nc
        for sigle in list(u) or ["BTC", "ETH", "SOL", "XRP"]:
            for a in _nc._get_aliases(sigle):
                if a.upper() != sigle and a not in u.setdefault(sigle, []):
                    u[sigle].append(a)
    except Exception:
        pass
    try:
        import univers_kraken as _uk
        for sym in ((_uk.etat() or {}).get("connues") or {}):
            u.setdefault(_court(sym), [])
    except Exception:
        pass
    if not u:
        u = {"BTC": ["Bitcoin"], "ETH": ["Ethereum", "Ether"], "SOL": ["Solana"], "XRP": ["Ripple"]}
    return {k: v for k, v in u.items() if len(k) >= 2}


def _mot(texte, mot):
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(mot) + r"(?![A-Za-z0-9])", texte) is not None


def cryptos_citees(titre, univ):
    """Sigles de l'univers cites dans ce titre, dans l'ordre d'apparition, MAX_CRYPTOS_PAR_TITRE au plus.
    Un nom doit etre ecrit tel quel, en mot entier (« near » ne vaut pas NEAR). Un sigle doit etre en majuscules, en mot
    entier ; s'il est aussi un mot courant de la presse (AI, US, SEC...), il ne compte que precede de « $ »."""
    titre = str(titre or "")
    trouves = []
    for sigle, noms in univ.items():
        pos = None
        for nom in noms:
            if len(nom) >= 3 and _mot(titre, nom):
                p = titre.find(nom)
                pos = p if pos is None else min(pos, p)
        if "$" + sigle in titre and _mot(titre, sigle):
            p = titre.find("$" + sigle)
            pos = p if pos is None else min(pos, p)
        elif sigle not in MOTS_COURANTS and len(sigle) >= 3 and _mot(titre, sigle):
            p = titre.find(sigle)
            pos = p if pos is None else min(pos, p)
        if pos is not None:
            trouves.append((pos, sigle))
    return [s for _p, s in sorted(trouves)][:MAX_CRYPTOS_PAR_TITRE]


def identifiant(titre, sigle):
    base = re.sub(r"\s+", " ", str(titre or "").strip().lower()) + "|" + str(sigle).upper()
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]


def propre(texte, longueur):
    """Texte d'une seule ligne, sans accolades ni guillemets doubles ni balises, coupe a `longueur` : ce qui vient de la
    presse ou du modele local ne doit pas pouvoir casser ni detourner le prompt de l'analyste."""
    t = re.sub(r"<[^>]{0,200}>", " ", str(texte or ""))
    t = re.sub(r"[\r\n\t`{}\"\\]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:longueur].rstrip()


# ------------------------------------------------------------------ la question posee a Jarvis
def _modele():
    try:
        with open(os.path.join(os.path.expanduser("~"), ".openjarvis", "reglage.json"), encoding="utf-8") as f:
            m = (json.load(f) or {}).get("modele")
        if m:
            return str(m)
    except (OSError, ValueError, AttributeError):
        pass
    return str(_reglage_env("JARVIS_MODELE", "qwen3.5:4b"))


def demander(nom, sigle, titre, extrait="", poster=None):
    """Texte de la reponse de Jarvis, ou None s'il ne repond pas. `poster(url, corps, delai)` est remplacable pour les essais."""
    question = "Crypto : %s (%s)\nTitre : %s" % (propre(nom, 40), sigle, propre(titre, 220))
    if extrait:
        question += "\nDebut de l'article : " + propre(extrait, 300)
    corps = {"model": _modele(), "messages": [{"role": "system", "content": CONSIGNE}, {"role": "user", "content": question}],
             "temperature": 0.1, "max_tokens": 200, "stream": False}
    try:
        d = (poster or _poster)(adresse() + "/v1/chat/completions", corps, DELAI_S)
        return str(d["choices"][0]["message"]["content"] or "")
    except Exception:
        return None


def _poster(url, corps, delai):
    req = urllib.request.Request(url, data=json.dumps(corps).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=delai) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def lire_reponse(texte):
    """{concerne: bool, verdict, raison} ou None si la reponse n'a pas la forme demandee."""
    if not texte:
        return None
    t = re.sub(r"<think>.*?</think>", " ", str(texte), flags=re.S | re.I)
    t = t.replace("É", "E").replace("é", "e").replace("*", "")
    mv = re.findall(r"VERDICT\s*[:=\-]\s*(DEFAVORABLE|FAVORABLE|NEUTRE)", t, flags=re.I)
    if not mv:
        return None
    mc = re.findall(r"CONCERNEE?\s*[:=\-]\s*(OUI|NON)", t, flags=re.I)
    mr = re.findall(r"RAISON\s*[:=\-]\s*(.+)", t, flags=re.I)
    return {"concerne": (mc[-1].upper() == "OUI") if mc else True, "verdict": mv[-1].upper(),
            "raison": propre(mr[-1], 120) if mr else ""}


def avis(nom, sigle, titre, extrait="", poster=None, lectures=None):
    """(etat, note). etat : 'panne' (Jarvis ne repond pas), 'illisible' ou 'ok'.
    Le titre est lu DEUX fois : si les deux lectures ne disent pas la meme chose, la note devient NEUTRE (« lectures en
    desaccord ») et l'analyste ne la voit pas. Un petit modele local n'est pas toujours regulier ; on ne garde que ce
    qu'il dit deux fois de suite."""
    n = lectures or _entier("JARVIS_LECTEUR_LECTURES", LECTURES, 1, 3)
    lus = []
    for _k in range(n):
        brut = demander(nom, sigle, titre, extrait, poster=poster)
        if brut is None:
            return "panne", None
        r = lire_reponse(brut)
        if r is None:
            return "illisible", None
        lus.append(r)
    if any((r["concerne"], r["verdict"]) != (lus[0]["concerne"], lus[0]["verdict"]) for r in lus[1:]):
        return "ok", {"concerne": True, "verdict": "NEUTRE", "raison": "lectures en desaccord", "desaccord": True}
    return "ok", lus[0]


# ------------------------------------------------------------------ un passage de lecture
def _articles():
    import news_crypto as _nc
    arts = list(_nc.get_news_crypto(50) or [])
    try:   # annonces de cotation de Kraken (jarvis_metiers) : lues comme des titres de presse, sans toucher aux flux de news_crypto
        import jarvis_metiers as _jm
        if _jm.actif():
            arts = _jm.articles_kraken(time.time()) + arts
    except Exception:
        pass
    return arts


def lire(articles=None, poster=None, pause=PAUSE_ENTRE_S, maintenant=None, bavard=True):
    """Un passage : rend {demandes, notees, illisibles, pannes, en_attente}. N'ecrit que jarvis_notes.json."""
    bilan = {"demandes": 0, "notees": 0, "illisibles": 0, "pannes": 0, "en_attente": 0, "coupe": False}
    if not actif():
        bilan["coupe"] = True
        return bilan
    maintenant = time.time() if maintenant is None else maintenant
    if articles is None:
        try:
            articles = _articles()
        except Exception:
            articles = []
    d = charger_notes()
    notes = d["notes"]
    for k in [k for k, n in notes.items() if maintenant - float(n.get("t") or 0) > AGE_OUBLI_S]:
        del notes[k]
    univ = univers()
    maxi = _entier("JARVIS_LECTEUR_MAX", MAX_PAR_PASSAGE, 1, 30)
    par_crypto = {}
    for art in articles:
        titre = propre(art.get("titre"), 220)
        if len(titre) < 12:
            continue
        for sigle in cryptos_citees(titre, univ):
            ident = identifiant(titre, sigle)
            vu = notes.get(ident)
            if vu and (vu.get("verdict") or int(vu.get("essais") or 0) >= ESSAIS_MAX):
                continue
            if bilan["demandes"] >= maxi or par_crypto.get(sigle, 0) >= MAX_PAR_CRYPTO:
                bilan["en_attente"] += 1
                continue
            if bilan["demandes"] and pause:
                time.sleep(pause)
            bilan["demandes"] += 1
            par_crypto[sigle] = par_crypto.get(sigle, 0) + 1
            nom = (univ.get(sigle) or [sigle])[0]
            etat_avis, r = avis(nom, sigle, titre, art.get("body") or "", poster=poster)
            if etat_avis == "panne":
                bilan["pannes"] += 1
                if bavard:
                    print("  Jarvis ne repond pas : passage arrete, rien n'est note.")
                d["pannes"] = int(d.get("pannes") or 0) + 1
                d["dernier"] = maintenant
                _ecrire_json(NOTES, d)
                return bilan
            note = {"t": maintenant, "sym": sigle, "titre": propre(titre, 110), "url": str(art.get("url") or "")[:300],
                    "essais": int((vu or {}).get("essais") or 0) + 1}
            if r is None:
                bilan["illisibles"] += 1
                note.update({"verdict": None, "concerne": None, "raison": ""})
            else:
                bilan["notees"] += 1
                note.update(r)
            notes[ident] = note
            if bavard:
                print("  %-6s %-12s %s" % (sigle, (note.get("verdict") or "illisible") if note.get("concerne") is not False
                                           else "hors sujet", note["titre"][:80]))
    d["dernier"] = maintenant
    d["passages"] = int(d.get("passages") or 0) + 1
    _ecrire_json(NOTES, d)
    return bilan


# ------------------------------------------------------------------ ce que recoit l'analyste
def _age(secondes):
    h = int(secondes // 3600)
    return "il y a moins d'une heure" if h < 1 else "il y a %d h" % h


def notes_utiles(symboles, maintenant=None):
    """Notes FAVORABLE/DEFAVORABLE de moins de 24 h pour ces cryptos (2 par crypto), puis 2 sur le bitcoin (le marche)
    s'il n'est pas deja dans la liste. Les plus recentes d'abord, LIGNES_MAX au plus."""
    maintenant = time.time() if maintenant is None else maintenant
    voulus = []
    for s in symboles or []:
        c = _court(s)
        if c and c not in voulus:
            voulus.append(c)
    marche = "BTC" not in voulus
    par = {}
    for ident, n in charger_notes()["notes"].items():
        if n.get("verdict") not in ("FAVORABLE", "DEFAVORABLE") or n.get("concerne") is False:
            continue
        age = maintenant - float(n.get("t") or 0)
        if age < 0 or age > AGE_NOTE_S:
            continue
        par.setdefault(str(n.get("sym")), []).append((age, ident, n))
    sortie = []
    for c in voulus + (["BTC"] if marche else []):
        for age, ident, n in sorted(par.get(c, []), key=lambda x: x[0])[:PAR_CRYPTO_MAX]:
            sortie.append({"id": ident, "sym": c, "marche": marche and c == "BTC", "age": age, "verdict": n["verdict"],
                           "titre": propre(n.get("titre"), 110), "raison": propre(n.get("raison"), 120)})
    return sortie[:LIGNES_MAX]


def _noter_carnet(symboles, notes, maintenant):
    try:
        if os.path.exists(CARNET) and os.path.getsize(CARNET) > CARNET_MAX_OCTETS:
            with open(CARNET, encoding="utf-8") as f:
                lignes = f.readlines()
            with open(CARNET + ".tmp", "w", encoding="utf-8") as f:
                f.writelines(lignes[len(lignes) // 2:])
            os.replace(CARNET + ".tmp", CARNET)
        with open(CARNET, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(maintenant), "candidates": [_court(s) for s in symboles or []],
                                "notes": [{"id": n["id"], "sym": n["sym"], "verdict": n["verdict"]} for n in notes]},
                               ensure_ascii=False) + "\n")
    except Exception:
        pass


def contexte_pour_ia(symboles, maintenant=None):
    """Texte consultatif pour l'analyste : les notes d'actualite (si le lecteur est arme), puis les faits bruts des metiers
    (calendrier economique, incident Kraken), calcules par le code. "" s'il n'y a rien a dire : le prompt reste celui d'avant."""
    blocs = [_bloc_notes(symboles, maintenant)]
    try:
        import jarvis_metiers as _jm
        blocs.append(_jm.lignes_pour_ia(symboles, maintenant))
    except Exception:
        pass
    return "\n".join(b for b in blocs if b)


def _bloc_notes(symboles, maintenant=None):
    """Bloc des notes d'actualite, ou "" (lecteur coupe, pas arme, aucune note, ou la moindre erreur)."""
    try:
        if not actif() or not arme():
            return ""
        maintenant = time.time() if maintenant is None else maintenant
        notes = notes_utiles(symboles, maintenant)
        if not notes:
            return ""
        lignes = ["ACTUALITE LUE PAR JARVIS (modele local, CONSULTATIF : une actualite ne justifie jamais un achat a elle seule ; "
                  "elle peut seulement te faire monter ou baisser un peu ta confiance, et un titre peut etre mal lu) :"]
        for n in notes:
            qui = "MARCHE (bitcoin)" if n["marche"] else n["sym"]
            lignes.append("- %s : %s, %s. Titre : %s%s" % (qui, n["verdict"], _age(n["age"]), n["titre"],
                                                         (" — lecture : " + n["raison"]) if n["raison"] else ""))
        _noter_carnet(symboles, notes, maintenant)
        return "\n".join(lignes)
    except Exception:
        return ""


# ------------------------------------------------------------------ l'essai etiquete, qui arme ou desarme
def _mots_cles(titre):
    """Ce que dit le comptage de mots de news_crypto pour ce titre (la methode d'avant)."""
    try:
        import news_crypto as _nc
        t = titre.lower()
        p = sum(1 for m in _nc.MOTS_POSITIFS if m.lower() in t)
        n = sum(1 for m in _nc.MOTS_NEGATIFS if m.lower() in t)
        return "FAVORABLE" if p > n else "DEFAVORABLE" if n > p else "NEUTRE"
    except Exception:
        return "NEUTRE"


def juger(attendu, concerne, verdict):
    """'juste', 'inverse' (bon pris pour mauvais ou l'inverse), 'fausse_alerte' (rien a dire, mais un avis donne) ou 'manque'."""
    donne = verdict if (concerne and verdict in ("FAVORABLE", "DEFAVORABLE")) else None
    if attendu in ("NEUTRE", "NON"):
        return "juste" if donne is None else "fausse_alerte"
    if donne == attendu:
        return "juste"
    return "manque" if donne is None else "inverse"


def essai(poster=None, pause=1.0, bavard=True, maintenant=None):
    """Passe les 14 titres d'essai a Jarvis, ecrit le reglage (arme ou non) et le rend."""
    maintenant = time.time() if maintenant is None else maintenant
    compte = {"juste": 0, "inverse": 0, "fausse_alerte": 0, "manque": 0, "illisible": 0}
    mots, pannes, debut = 0, 0, time.time()
    for k, (sigle, nom, titre, attendu) in enumerate(ESSAIS, 1):
        if k > 1 and pause:
            time.sleep(pause)
        mots += juger(attendu, True, _mots_cles(titre)) == "juste"
        etat_avis, r = avis(nom, sigle, titre, poster=poster)
        if etat_avis == "panne":
            pannes += 1
            if bavard:
                print("  %2d/%d Jarvis ne repond pas." % (k, len(ESSAIS)))
            if pannes >= 2:
                break
            continue
        if r is None:
            compte["illisible"] += 1
            res = "illisible"
        else:
            res = juger(attendu, r["concerne"], r["verdict"])
            compte[res] += 1
        if bavard:
            print("  %2d/%d %-5s attendu %-11s -> %-13s %s" % (k, len(ESSAIS), sigle, attendu, res, titre[:58]))
    total = len(ESSAIS)
    complet = pannes == 0
    ok = complet and compte["juste"] >= SEUIL_JUSTE * total and compte["inverse"] == 0 and compte["juste"] >= mots
    ancien = reglage()
    r = dict(ancien)
    r["essai"] = {"date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(maintenant)), "t": maintenant, "total": total,
                  "mots_cles_justes": mots, "pannes": pannes, "secondes": int(time.time() - debut), **compte}
    if complet:
        r["arme"] = bool(ok)
    else:
        r["arme"] = bool(ancien.get("arme")) and pannes < 2   # Jarvis absent pendant l'essai : pas de note, on ne change rien
        if pannes >= 2:
            r["arme"] = False
    _ecrire_json(REGLAGE, r)
    return r


def texte_essai(r):
    e = (r or {}).get("essai") or {}
    if not e:
        return "Aucun essai fait."
    return ("Essai du %s : Jarvis %d justes sur %d (inversions %d, fausses alertes %d, manques %d, illisibles %d, sans reponse %d) ; "
            "comptage de mots %d justes sur %d." % (e.get("date"), e.get("juste", 0), e.get("total", 0), e.get("inverse", 0),
                                                   e.get("fausse_alerte", 0), e.get("manque", 0), e.get("illisible", 0),
                                                   e.get("pannes", 0), e.get("mots_cles_justes", 0), e.get("total", 0)))


# ------------------------------------------------------------------ etat, notes, boucle
def texte_etat(maintenant=None):
    maintenant = time.time() if maintenant is None else maintenant
    d, r = charger_notes(), reglage()
    notes = list(d["notes"].values())
    fraiches = [n for n in notes if maintenant - float(n.get("t") or 0) <= AGE_NOTE_S]
    par = {}
    for n in fraiches:
        cle = "hors sujet" if n.get("concerne") is False else (n.get("verdict") or "illisible")
        par[cle] = par.get(cle, 0) + 1
    lignes = ["Lecteur : %s." % ("coupe (JARVIS_LECTEUR=0)" if not actif() else
                                 "ARME, l'analyste recoit les notes" if r.get("arme") else
                                 "pas arme, les notes restent dans le carnet"),
              texte_essai(r),
              "Passages : %d ; dernier : %s ; pannes de Jarvis : %d." % (
                  int(d.get("passages") or 0),
                  time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(d["dernier"])) if d.get("dernier") else "jamais",
                  int(d.get("pannes") or 0)),
              "Notes de moins de 24 h : %d (%s)." % (len(fraiches), ", ".join("%s %d" % kv for kv in sorted(par.items())) or "aucune")]
    try:
        with open(CARNET, encoding="utf-8") as f:
            lignes.append("Blocs montres a l'analyste depuis le debut : %d." % sum(1 for _ in f))
    except OSError:
        lignes.append("Blocs montres a l'analyste depuis le debut : 0.")
    return "\n".join(lignes)


def texte_notes(n=15):
    notes = sorted(charger_notes()["notes"].values(), key=lambda x: -float(x.get("t") or 0))[:n]
    if not notes:
        return "Aucune note pour l'instant."
    out = []
    for x in notes:
        v = "hors sujet" if x.get("concerne") is False else (x.get("verdict") or "illisible")
        out.append("%s %-5s %-11s %s%s" % (time.strftime("%d/%m %H:%M", time.gmtime(float(x.get("t") or 0))), x.get("sym"), v,
                                           x.get("titre"), (" — " + x["raison"]) if x.get("raison") else ""))
    return "\n".join(out)


def boucle():
    print("jarvis_lecteur : boucle lancee, un passage toutes les %d minutes." % (PAUSE_BOUCLE_S // 60), flush=True)
    while True:
        try:
            if actif():
                e = (reglage().get("essai") or {})
                if time.time() - float(e.get("t") or 0) > REESSAI_S:
                    print(texte_essai(essai(bavard=False)), flush=True)
                b = lire(bavard=False)
                print("passage : %d questions, %d notes, %d illisibles, %d en attente%s" % (
                    b["demandes"], b["notees"], b["illisibles"], b["en_attente"], ", Jarvis absent" if b["pannes"] else ""), flush=True)
        except Exception as e:  # la boucle ne meurt pas sur une erreur de lecture
            print("passage rate : " + str(e)[:160], flush=True)
        _metiers("tour")
        fin = time.time() + _entier("JARVIS_LECTEUR_PAUSE_S", PAUSE_BOUCLE_S, 300, 6 * 3600)
        while True:       # entre deux lectures : la fiche du chat et l'heure du resume du matin, toutes les cinq minutes
            _metiers("rapide")
            reste = fin - time.time()
            if reste <= 0:
                break
            time.sleep(min(PAUSE_METIERS_S, reste))


_DERNIER_METIERS = {}


def _metiers(quoi):
    """Appelle jarvis_metiers.tour() ou .rapide() si le module est la. N'ecrit dans le journal du service que ce qui change."""
    try:
        import jarvis_metiers as _jm
        r = json.dumps(getattr(_jm, quoi)(), ensure_ascii=False, sort_keys=True, default=str)
        if _DERNIER_METIERS.get(quoi) != r:
            _DERNIER_METIERS[quoi] = r
            print("metiers %s : %s" % (quoi, r[:300]), flush=True)
    except ImportError:
        pass
    except Exception as e:
        print("metiers %s rate : %s" % (quoi, str(e)[:160]), flush=True)


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "etat"
    if cmd == "lire":
        b = lire()
        if b["coupe"]:
            print("Lecteur coupe (JARVIS_LECTEUR=0).")
        print("Passage : %d questions, %d notes, %d illisibles, %d en attente." % (b["demandes"], b["notees"], b["illisibles"], b["en_attente"]))
        print("JARVIS_LECTEUR_PASSAGE : " + ("Jarvis absent." if b["pannes"] else "fait."))
    elif cmd == "essai":
        r = essai()
        print(texte_essai(r))
        print("JARVIS_LECTEUR_ESSAI : " + ("ARME, l'analyste recevra les notes." if r.get("arme")
                                           else "pas arme, les notes restent dans le carnet."))
    elif cmd == "etat":
        print(texte_etat())
    elif cmd == "notes":
        print(texte_notes())
    elif cmd == "boucle":
        boucle()
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
