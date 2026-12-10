#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""diagnostic_modeles.py — pourquoi les modeles d'IA du cerveau ne repondent plus (10/12/2026). LECTURE SEULE.

Constat du 10/12/2026 : une fois la regle du bitcoin coupee, le cerveau a enfin demande une decision a un modele, et
les quatre fournisseurs (Groq, OpenRouter, Gemini, modele local) ont echoue deux fois sur deux. Sans modele, le
cerveau ne peut rien acheter. Ce script dit pourquoi, sans rien modifier et sans jamais afficher une cle.

Ce qu'il fait :
  1. relit llm_router.log et affiche, pour chaque echec, le fournisseur, l'heure, le code HTTP et le message NETTOYE
     (toute valeur de cle du .env, tout « key=... », « Bearer ... » et toute longue suite opaque sont masques) ;
  2. affiche les reglages utiles (noms des modeles, delais, fournisseurs sans cle actifs ou non ; cle : oui / non) ;
  3. cherche la derniere decision du cerveau qui a obtenu une reponse d'un modele ;
  4. fait un PETIT essai reel de chaque fournisseur (une question de 20 mots) : s'il reussit alors que la vraie
     question du cerveau echoue, c'est la taille de la question qui est en cause, pas la cle ni le modele.

Lancer (depuis ~/agent-ia)        : python3 diagnostic_modeles.py
Sans aucun appel vers l'exterieur : python3 diagnostic_modeles.py journal
Question LONGUE, modele par modele : python3 diagnostic_modeles.py long
  (ajoute le 10/12 au soir : apres la reparation, Groq repond a une question longue mais aucun modele OpenRouter.
   Ce mode pose une question d'environ 15 000 caracteres, sur des cryptos inventees, a Groq et a CHAQUE modele
   OpenRouter, et dit pour chacun : reponse lisible, reponse vide, raison de l'arret, tokens partis en reflexion.)

Il n'ecrit dans aucun fichier, ne relance aucun service et ne compte rien dans les quotas du routeur.
"""
import json
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
JOURNAL = os.path.join(RACINE, "llm_router.log")
DECISIONS = os.path.join(RACINE, "journal_decisions.json")
ENV = os.path.join(RACINE, ".env")
NOM_SECRET = re.compile(r"KEY|TOKEN|SECRET|PASS|JETON|CLE|PRIVATE|AUTH|MDP", re.I)
REGLAGES = ("GROQ_MODEL", "OPENROUTER_MODELS", "OPENROUTER_PAID", "GEMINI_MODEL", "GEMINI_RPD", "OLLAMA_URL", "LLM_MODELE_LOCAL",
            "LLM_MODELE_LOCAL_CRITIQUE", "LLM_TIMEOUT_LOCAL", "LLM_NUM_CTX", "LLM_LIBRE", "OVH_MODEL_1", "OVH_MODEL_2",
            "LLM7_MODEL", "POLLINATIONS_MODEL", "OLLAMA_KEEP_ALIVE")
DEBUT = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) (.*)$")
ECHEC = re.compile(r"^(\S+) echec \((\w+), (\d+) car\.\): ?(.*)$", re.S)
QUESTION = 'Reponds uniquement en JSON: {"ok": true, "calcul": <resultat de 17*23>}'


# ------------------------------------------------------------------ nettoyage (aucune cle a l'ecran)
def lire_env(chemin=None):
    """{nom: valeur} du .env (derniere ligne gagne). Jamais affiche tel quel."""
    out = {}
    try:
        with open(chemin or ENV, encoding="utf-8", errors="replace") as f:
            for ligne in f:
                s = ligne.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                if s.startswith("export "):
                    s = s[7:].strip()
                k, v = s.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def secrets(env=None):
    """Valeurs a masquer : tout reglage dont le NOM evoque une cle, dans le .env et dans l'environnement."""
    vals = set()
    for source in (env if env is not None else lire_env(), dict(os.environ)):
        for k, v in source.items():
            if v and len(v) >= 6 and NOM_SECRET.search(k):
                vals.add(v)
    return sorted(vals, key=len, reverse=True)


def propre(texte, a_masquer=(), longueur=260):
    """Message d'erreur montrable : valeurs de cles, « key=... », « Bearer ... », prefixes de cles connus et longues
    suites opaques remplaces par ***, puis mis sur une ligne et coupe."""
    t = str(texte or "")
    for s in a_masquer:
        t = t.replace(s, "***")
    t = re.sub(r"(?i)bearer\s+[^\s\"',}]+", "Bearer ***", t)
    t = re.sub(r"(?i)\b(api[_-]?key|key|token|access_token|authorization|x-goog-api-key)([\"']?\s*[=:]\s*[\"']?)[^\s&\"',}]+", r"\1\2***", t)
    t = re.sub(r"\b(?:sk-or-|sk-|gsk_|AIza|hf_|xai-)[A-Za-z0-9_\-]{6,}", "***", t)
    t = re.sub(r"[A-Za-z0-9_\-]{28,}", "***", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= longueur else t[:longueur] + "…"


def code_http(msg):
    m = re.search(r"HTTP (\d{3})", msg or "")
    if m:
        return m.group(1)
    if re.search(r"(?i)timed out|timeout", msg or ""):
        return "delai"
    if re.search(r"(?i)connection|resolve|refused", msg or ""):
        return "reseau"
    return "autre"


# ------------------------------------------------------------------ 1. le journal du routeur
def lire_journal(chemin=None, octets=600_000):
    """Liste des echecs : {date, fournisseur, role, taille, message brut}. Un message peut tenir sur plusieurs lignes."""
    chemin = chemin or JOURNAL
    try:
        with open(chemin, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - octets))
            texte = f.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    entrees, courant = [], None
    for ligne in texte.splitlines():
        m = DEBUT.match(ligne)
        if m:
            courant = [m.group(1), m.group(2)]
            entrees.append(courant)
        elif courant is not None:
            courant[1] += "\n" + ligne
    out = []
    for date, reste in entrees:
        m = ECHEC.match(reste)
        if m:
            out.append({"date": date, "fournisseur": m.group(1), "role": m.group(2), "taille": int(m.group(3)), "message": m.group(4)})
    return out


def section_journal(masque):
    print("1. Les echecs notes par le routeur (messages nettoyes)")
    print("------------------------------------------------------")
    echecs = lire_journal()
    if echecs is None:
        print("  llm_router.log introuvable : le routeur n'a encore note aucun echec ici.")
        return []
    if not echecs:
        print("  aucun echec dans la fin du journal.")
        return []
    print(f"  {len(echecs)} echec(s), du {echecs[0]['date']} au {echecs[-1]['date']} (heure du VPS)")
    par = Counter((e["fournisseur"], code_http(e["message"])) for e in echecs)
    for (f, c), n in sorted(par.items(), key=lambda x: (-x[1], x[0])):
        print(f"     {n:4d} x  {f:14s} {c}")
    tailles = sorted({e["taille"] for e in echecs[-12:]})
    print(f"  taille des questions qui ont echoue : {', '.join(str(t) for t in tailles)} caracteres (environ {tailles[-1] // 3} a {tailles[-1] // 2} tokens pour la plus longue)")
    print("  les derniers :")
    for e in echecs[-12:]:
        print(f"     {e['date'][5:16]} {e['fournisseur']:11s} [{e['role']}] {propre(e['message'], masque, 620)}")
    return echecs


# ------------------------------------------------------------------ 2. les reglages
def section_reglages(env):
    print("\n2. Les reglages du routeur")
    print("--------------------------")
    for nom in REGLAGES:                      # memes reglages que le service, s'ils sont dans le .env (noms de modeles, pas de cle)
        if nom in env and nom not in os.environ:
            os.environ[nom] = env[nom]
    poses = [n for n in REGLAGES if n in env]
    print(f"  reglages presents dans .env : {', '.join(poses) if poses else 'aucun (valeurs par defaut du code)'}")
    try:
        sys.path.insert(0, RACINE)
        import llm_router as lr
    except Exception as e:
        print(f"  llm_router.py ne se charge pas : {propre(e)}")
        return None
    cle = {"groq": bool(lr.cle_groq()), "openrouter": bool(lr.cle_openrouter()), "gemini": bool(lr.cle_gemini())}
    print(f"  groq        cle={'oui' if cle['groq'] else 'NON'}  modele {lr.GROQ_MODELE}")
    print(f"  openrouter  cle={'oui' if cle['openrouter'] else 'NON'}  modeles {', '.join(lr.OPENROUTER_MODELES)}")
    print(f"  gemini      cle={'oui' if cle['gemini'] else 'NON'}  modele {lr.GEMINI_MODELE}")
    print(f"  sans cle    {'ACTIFS' if lr.LIBRE_ACTIF else 'COUPES (LLM_LIBRE different de 1)'} : " + ", ".join(f"{n} ({m})" for n, (_, m, _) in lr.LIBRES.items()))
    print(f"  local       {lr.MODELE_LOCAL} | delai {lr.TIMEOUT_LOCAL_MIN} s | contexte {lr.NUM_CTX_LOCAL} tokens | question coupee au-dela de {lr.MAX_CHARS_PROMPT} caracteres")
    try:
        q = lr.quotas()
        en_pause = [f"{n} ({v['pause_min']} min)" for n, v in q["fournisseurs"].items() if v.get("pause_min")]
        print(f"  en pause en ce moment : {', '.join(en_pause) if en_pause else 'aucun'}")
    except Exception:
        pass
    return lr


# ------------------------------------------------------------------ 3. la derniere reponse d'un modele
def derniere_reponse(chemin=None):
    """(derniere decision du cerveau ayant un modele, nombre de decisions, date de la plus ancienne) ou (None, 0, None)."""
    try:
        with open(chemin or DECISIONS, encoding="utf-8") as f:
            d = json.load(f).get("decisions", [])
    except (OSError, ValueError, AttributeError):
        return None, 0, None
    avec = [x for x in d if isinstance(x, dict) and (x.get("modele") or x.get("modele_analyste"))]
    return (avec[-1] if avec else None), len(d), (d[0].get("date") if d and isinstance(d[0], dict) else None)


def section_derniere_reponse():
    print("\n3. La derniere fois qu'un modele a repondu au cerveau")
    print("----------------------------------------------------")
    x, n, debut = derniere_reponse()
    if not n:
        print("  journal_decisions.json introuvable ou vide.")
    elif x is None:
        print(f"  aucune des {n} decisions gardees (depuis {debut}) n'a obtenu de reponse d'un modele.")
    else:
        print(f"  {x.get('date')} : {x.get('action')} {x.get('sym') or ''} (etape {x.get('etape')}), modele {x.get('modele') or x.get('modele_analyste')}")
        print(f"  ({n} decisions gardees, depuis {debut})")


# ------------------------------------------------------------------ 4. petit essai reel
def _essai(nom, fn, masque):
    t0 = time.time()
    try:
        texte = fn()
        ms = int((time.time() - t0) * 1000)
        m = re.search(r"\{.*\}", texte or "", re.S)
        try:
            calcul = json.loads(m.group()).get("calcul") if m else None
        except ValueError:
            calcul = None
        if str(calcul) == "391":
            return nom, True, f"OK   {ms} ms"
        return nom, False, f"REPONSE INATTENDUE  {ms} ms : {propre(texte, masque, 120) or 'vide'}"
    except Exception as e:
        return nom, False, f"ECHEC {int((time.time() - t0) * 1000)} ms : {propre(e, masque)}"


def essais(lr, masque, delai=25, delai_local=90):
    """Liste (nom, reussi, texte). Fournisseurs distants en parallele, modele local ensuite. Rien n'est compte dans les quotas."""
    taches = []
    if lr.cle_groq():
        taches.append(("groq " + lr.GROQ_MODELE, lambda: lr._openai_compatible(lr.GROQ_URL, lr.cle_groq(), lr.GROQ_MODELE, QUESTION, True, 0, 200, delai)[0]))
    for m in lr.OPENROUTER_MODELES if lr.cle_openrouter() else []:
        taches.append(("openrouter " + m, (lambda m=m: lr._openai_compatible(
            lr.OPENROUTER_URL, lr.cle_openrouter(), m, QUESTION, True, 0, 200, delai,
            {"HTTP-Referer": "https://github.com/2v5smkg85n-debug/agent-ia", "X-Title": "agent-ia"})[0])))
    if lr.cle_gemini():
        taches.append(("gemini " + lr.GEMINI_MODELE, lambda: lr._gemini(QUESTION, True, 0, 200)[0][0]))
    for nom, (url, modele, raisonneur) in lr.LIBRES.items():
        taches.append((f"{nom} {modele}", (lambda url=url, modele=modele, r=raisonneur: lr._openai_compatible(
            url, None, modele, QUESTION, True, 0, 200 + (700 if r else 0), delai)[0])))
    with ThreadPoolExecutor(max_workers=max(1, len(taches))) as ex:
        res = list(ex.map(lambda t: _essai(t[0], t[1], masque), taches))
    res.append(_essai("local " + lr.MODELE_LOCAL, lambda: lr._local(QUESTION, True, 0, 60, lr.MODELE_LOCAL, delai_local)[0][0], masque))
    return res


def modeles_locaux(lr, masque):
    """Noms des modeles installes dans Ollama, ou un message d'erreur nettoye."""
    try:
        import requests
        base = lr.OLLAMA_URL.split("/api/")[0]
        r = requests.get(base + "/api/tags", timeout=8)
        return sorted(m.get("name", "?") for m in r.json().get("models", []))
    except Exception as e:
        return propre(e, masque, 120)


def section_essais(lr, masque):
    print("\n4. Petit essai reel de chaque fournisseur (question de 20 mots, patiente jusqu'a 2 minutes)")
    print("--------------------------------------------------------------------------------------------")
    sys.stdout.flush()
    res = essais(lr, masque)
    for nom, _, texte in res:
        print(f"  {nom:52s} {texte}")
    inst = modeles_locaux(lr, masque)
    print(f"  modeles installes dans Ollama : {', '.join(inst) if isinstance(inst, list) else 'liste illisible (' + inst + ')'}")
    return res


# ------------------------------------------------------------------ 5. lecture
def lecture(echecs, res):
    print("\n5. Lecture")
    print("----------")
    derniers = {}
    for e in echecs:
        derniers[e["fournisseur"]] = e
    for nom, reussi, _ in res or []:
        f = nom.split(" ")[0]
        e = derniers.get(f)
        if reussi and e:
            print(f"  {f} : le petit essai PASSE alors que la vraie question ({e['taille']} caracteres) echoue ({code_http(e['message'])}) -> la taille ou la forme de la question est en cause.")
        elif not reussi and e:
            print(f"  {f} : le petit essai echoue aussi -> cle, modele ou service en cause (voir le message ci-dessus).")
        elif reussi:
            print(f"  {f} : repond au petit essai, et n'a pas d'echec note (il n'est pas appele, ou il marche).")
        else:
            print(f"  {f} : le petit essai echoue, sans echec note dans le journal (le routeur ne l'appelle pas, ou le saute).")
    if not res:
        print("  essais reels non faits (mode journal).")
    print("  Rien n'a ete modifie. Aucune cle n'est affichee : colle cette sortie telle quelle.")


def question_longue():
    """Une question de la taille de celle du cerveau (environ 15 000 caracteres), sur des cryptos inventees."""
    lignes = ["%s%dUSDT | prix %.4f | RSI %d | ADX %d | volume x%.1f | tendance 4h %s | ecart moyenne 84j %+.1f %% | score %d"
              % ("ABCDEFGH"[i % 8], i, 0.5 + i * 0.37, 20 + (i * 7) % 60, 10 + (i * 5) % 40, 0.5 + (i % 9) * 0.3,
                 ("hausse", "baisse", "plate")[i % 3], -30 + (i * 3) % 45, (i * 11) % 100) for i in range(128)]
    return ("Tu es l'analyste d'un portefeuille VIRTUEL d'essai. Voici 128 cryptos inventees et leurs indicateurs.\n" + "\n".join(lignes)
            + '\nChoisis au plus une crypto a acheter, ou aucune. Reponds uniquement en JSON : '
              '{"action": "ACHAT" ou "RIEN", "symbole": "...", "confiance": 0 a 100, "raison": "une phrase"}')


def demande_longue(url, cle, modele, prompt, max_tokens, masque, delai=75, extra=None, entetes=None):
    """(reussi, texte) : la meme demande que le routeur (mode JSON), en gardant la raison de l'arret et les tokens."""
    import requests
    t0 = time.time()
    try:
        payload = {"model": modele, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2,
                   "max_tokens": max_tokens, "response_format": {"type": "json_object"}}
        payload.update(extra or {})
        h = {"Content-Type": "application/json", "Authorization": "Bearer " + cle}
        h.update(entetes or {})
        r = requests.post(url, headers=h, json=payload, timeout=delai)
        duree = time.time() - t0
        if r.status_code != 200:
            return False, f"ECHEC en {duree:.1f} s : HTTP {r.status_code}: {propre(r.text, masque, 230)}"
        j = r.json()
        choix = (j.get("choices") or [{}])[0]
        texte = ((choix.get("message") or {}).get("content") or "").strip()
        u = j.get("usage") or {}
        reflexion = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
        suite = (f"arret : {choix.get('finish_reason')} | question {u.get('prompt_tokens', '?')} tokens, reponse {u.get('completion_tokens', '?')} tokens"
                 + (f" dont {reflexion} de reflexion" if reflexion is not None else "") + f" (place accordee : {max_tokens})")
        m = re.search(r"\{.*\}", texte, re.S)
        try:
            lisible = bool(m) and isinstance(json.loads(m.group()), dict)
        except ValueError:
            lisible = False
        if lisible:
            return True, f"REPOND, JSON lisible en {duree:.1f} s | {suite}"
        if not texte:
            return False, f"REPONSE VIDE en {duree:.1f} s | {suite}"
        return False, f"JSON ILLISIBLE en {duree:.1f} s | {suite} | debut : {propre(texte, masque, 80)}"
    except Exception as e:
        return False, f"ECHEC en {time.time() - t0:.1f} s : {propre(e, masque, 230)}"


def section_longue(lr, masque):
    """Liste (nom, reussi, texte). Groq et chaque modele OpenRouter, en parallele. Rien n'est compte dans les quotas du routeur."""
    prompt = question_longue()
    marge = getattr(lr, "MARGE_REFLEXION", 0)
    print(f"\n4. Question LONGUE ({len(prompt)} caracteres, mode JSON, 500 tokens de reponse + {marge} de place), modele par modele")
    print("-----------------------------------------------------------------------------------------------------------")
    sys.stdout.flush()
    taches = []
    if lr.cle_groq():
        effort = getattr(lr, "GROQ_EFFORT", "")
        extra = {"reasoning_effort": effort} if effort and "gpt-oss" in lr.GROQ_MODELE.lower() else None
        taches.append(("groq " + lr.GROQ_MODELE, lambda: demande_longue(lr.GROQ_URL, lr.cle_groq(), lr.GROQ_MODELE, prompt, 500 + marge, masque, 45, extra)))
    reflexion = lr._reflexion_openrouter() if hasattr(lr, "_reflexion_openrouter") else None   # le meme reglage que le routeur
    for m in lr.OPENROUTER_MODELES if lr.cle_openrouter() else []:
        taches.append(("openrouter " + m, (lambda m=m: demande_longue(
            lr.OPENROUTER_URL, lr.cle_openrouter(), m, prompt, 500 + marge, masque, 75, reflexion,
            {"HTTP-Referer": "https://github.com/2v5smkg85n-debug/agent-ia", "X-Title": "agent-ia"}))))
    if not taches:
        print("  aucune cle Groq ni OpenRouter : rien a essayer.")
        return []
    with ThreadPoolExecutor(max_workers=len(taches)) as ex:
        res = [(nom, ok, texte) for (nom, _), (ok, texte) in zip(taches, ex.map(lambda t: t[1](), taches))]
    for nom, _, texte in res:
        print(f"  {nom:48s} {texte}")
    return res


def main(argv):
    env = lire_env()
    masque = secrets(env)
    print(f"DIAGNOSTIC DES MODELES D'IA — {time.strftime('%Y-%m-%d %H:%M')} (lecture seule)\n")
    echecs = section_journal(masque)
    lr = section_reglages(env)
    section_derniere_reponse()
    res = None
    mode = argv[1] if len(argv) > 1 else ""
    if mode == "long":
        if lr is not None:
            section_longue(lr, masque)
        print("\n  Rien n'a ete modifie. Aucune cle n'est affichee : colle cette sortie telle quelle.")
        return 0
    if lr is not None and mode != "journal" and os.environ.get("SANS_ESSAI") != "1":
        res = section_essais(lr, masque)
    lecture(echecs, res)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
