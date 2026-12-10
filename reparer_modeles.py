#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reparer_modeles.py — le cerveau retrouve des modeles qui repondent (10/12/2026).

Constat du diagnostic lance sur le VPS le 10/12 a 17:06 UTC (diagnostic_modeles.py) : a chaque decision, les quatre
modeles echouaient, donc le cerveau ne pouvait rien decider.
  - Groq (HTTP 400 json_validate_failed) : gpt-oss-120b « reflechit » avant de repondre et cette reflexion est prise
    sur les 500 tokens accordes ; il ne lui restait plus de place pour ecrire sa reponse, que Groq refusait.
  - OpenRouter : un des trois modeles n'est plus gratuit (HTTP 404), un autre etait limite (HTTP 429) ; la raison de
    l'echec du premier n'etait pas gardee (une reponse vide passait sans laisser de trace).
  - Gemini (HTTP 400 « User location is not supported ») : Google refuse l'adresse du serveur. Ce script n'y peut rien.
  - Modele local : la question fait environ 16 000 caracteres, il depasse ses 180 secondes. Ce script n'y touche pas.

Ce que fait ce script, et rien d'autre :
  - controle que llm_router.py contient une fois chacun des blocs attendus ; sinon il s'arrete, affiche l'empreinte du
    fichier trouve et ne change rien ;
  - prepare le fichier corrige a part, verifie qu'il se compile et qu'il repond juste sur un essai sans reseau ;
  - garde l'ancien llm_router.py dans sauvegardes/reparer_modeles/ ;
  - pose le fichier, redemarre paper_trading.service et chat_naturel.service (ceux qui tournent) et verifie ; si le
    bot ne repart pas, il remet l'ancien fichier ;
  - pose une vraie question longue (environ 15 000 caracteres, sur des cryptos inventees) a Groq et a OpenRouter, pour
    voir si la reparation tient dans les conditions reelles. Aucune cle n'est affichee.

Ce qui change dans llm_router.py :
  - Groq : reflexion « low » (GROQ_REASONING_EFFORT), 700 tokens de place en plus (LLM_MARGE_REFLEXION) ; si Groq
    refuse encore la reponse, le routeur prend l'objet JSON complet qui s'y trouve, sinon repose la question une fois
    sans le mode JSON strict ;
    si Groq trouve la demande trop grosse pour sa limite par minute (HTTP 413), elle est refaite sans la place en plus ;
  - OpenRouter : meme place en plus ; le modele devenu payant est remplace par nvidia/nemotron-3.5-super-vl:free ; le
    journal garde la raison de l'echec de chaque modele ;
  - OpenRouter, deuxieme reparation (10/12 soir) : mesure sur le VPS, les deux modeles Nemotron depensaient toute la
    place en reflexion et ne redigeaient rien. La reflexion est coupee chez OpenRouter (OPENROUTER_REASONING=off, que
    ces modeles acceptent) et un 4e modele gratuit est ajoute (google/gemma-4-26b-a4b-it:free). Si la premiere
    reparation est deja en place, seule la deuxieme est posee ; « annuler » revient alors a la premiere ;
  - Gemini : pause de 6 heures quand Google refuse l'adresse du serveur (au lieu d'un essai perdu a chaque question).
Aucune regle de trading, aucun filtre, aucun seuil, aucune securite n'est touche. LLM_LIBRE n'est pas modifie.

Lancer (depuis ~/agent-ia)     : python3 reparer_modeles.py
Voir l'etat                    : python3 reparer_modeles.py etat
Revenir en arriere             : python3 reparer_modeles.py annuler
Sans la vraie question         : SANS_ESSAI=1 python3 reparer_modeles.py
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time

RACINE = os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(RACINE, "llm_router.py")
DOSSIER_SAUVEGARDE = os.path.join(RACINE, "sauvegardes", "reparer_modeles")
SERVICES = ("paper_trading.service", "chat_naturel.service")
BOT = SERVICES[0]
MARQUE = "def _ecrit_par_le_modele("

BLOCS = [
    # 1. la liste OpenRouter (le modele devenu payant est remplace) et les reglages de reflexion
    (r'''    "nvidia/nemotron-3-ultra-550b-a55b:free,google/gemma-4-31b-it:free,nvidia/nemotron-3-super-120b-a12b:free").split(",") if m.strip()]
''', r'''    "nvidia/nemotron-3-ultra-550b-a55b:free,nvidia/nemotron-3.5-super-vl:free,google/gemma-4-31b-it:free").split(",") if m.strip()]
# 10/12/2026 : nemotron-3-super-120b-a12b:free n'est plus gratuit (HTTP 404) -> remplace par nemotron-3.5-super-vl:free.
# Modeles "raisonneurs" : la reflexion est prise sur max_tokens. Avec 500 tokens, gpt-oss-120b (Groq) reflechissait
# jusqu'a ne plus avoir de place pour ecrire sa reponse -> HTTP 400 json_validate_failed a chaque decision.
GROQ_EFFORT = os.getenv("GROQ_REASONING_EFFORT", "low")          # low | medium | high ; vide = ne rien envoyer
MARGE_REFLEXION = int(os.getenv("LLM_MARGE_REFLEXION", "700"))   # tokens ajoutes pour la reflexion (Groq, OpenRouter)
PAUSE_LIEU_S = 6 * 3600   # Gemini "User location is not supported" : refus lie a l'adresse du serveur, inutile d'insister
'''),
    # 2. les refus gardent leur texte complet ; outils de lecture d'une reponse JSON
    (r'''def _openai_compatible(url, cle, modele, prompt, json_mode, temperature, max_tokens, timeout, extra_headers=None):
''', r'''class ErreurHTTP(RuntimeError):
    """Refus d'un fournisseur : le message reste court, le corps complet est garde a part (jamais journalise entier)."""
    def __init__(self, code, corps):
        RuntimeError.__init__(self, f"HTTP {code}: {(corps or '')[:200]}")
        self.code = code
        self.corps = corps or ""


class ErreurDetail(RuntimeError):
    """Echec dont le journal garde un detail en plus du message (le message seul decide des pauses)."""
    def __init__(self, message, detail=""):
        RuntimeError.__init__(self, message)
        self.detail = detail


def _raisonneur(modele):
    m = (modele or "").lower()
    return any(k in m for k in ("gpt-oss", "qwen", "deepseek", "nemotron", "gemma-4", "muse", "flint", "reason", "think"))


def _json_lisible(texte):
    """Le premier objet JSON complet contenu dans `texte`, ou None."""
    if not isinstance(texte, str):
        return None
    m = re.search(r"\{.*\}", texte, re.DOTALL)
    if not m:
        return None
    try:
        return m.group() if isinstance(json.loads(m.group()), dict) else None
    except Exception:
        return None


def _ecrit_par_le_modele(corps):
    """Groq joint a un refus json_validate_failed ce que le modele avait ecrit (champ failed_generation)."""
    try:
        fg = (json.loads(corps).get("error") or {}).get("failed_generation")
    except Exception:
        return ""
    return fg if isinstance(fg, str) else (json.dumps(fg) if fg else "")


def _openai_compatible(url, cle, modele, prompt, json_mode, temperature, max_tokens, timeout, extra_headers=None, extra_payload=None):
'''),
    # 3. des champs en plus dans la demande ; refus avec son corps
    (r'''    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    j = r.json()
    texte = (j["choices"][0]["message"].get("content") or "").strip()
''', r'''    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if extra_payload:
        payload.update(extra_payload)
    r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    if r.status_code != 200:
        raise ErreurHTTP(r.status_code, r.text)
    j = r.json()
    texte = (j["choices"][0]["message"].get("content") or "").strip()
'''),
    # 4. Groq : moins de reflexion, plus de place, et deux rattrapages si la reponse n'est pas un JSON valide
    (r'''    return _openai_compatible(GROQ_URL, cle, GROQ_MODELE, prompt, json_mode, temperature, max_tokens, 40), GROQ_MODELE
''', r'''    mt = max_tokens + (MARGE_REFLEXION if _raisonneur(GROQ_MODELE) else 0)
    extra = {"reasoning_effort": GROQ_EFFORT} if (GROQ_EFFORT and "gpt-oss" in GROQ_MODELE.lower()) else None
    try:
        try:
            return _openai_compatible(GROQ_URL, cle, GROQ_MODELE, prompt, json_mode, temperature, mt, 40, extra_payload=extra), GROQ_MODELE
        except ErreurHTTP as e:
            if e.code != 413 or mt == max_tokens:
                raise
            mt = max_tokens              # question + place demandee au-dessus de la limite par minute : on redemande sans la place en plus
            return _openai_compatible(GROQ_URL, cle, GROQ_MODELE, prompt, json_mode, temperature, mt, 40, extra_payload=extra), GROQ_MODELE
    except ErreurHTTP as e:
        if not (json_mode and e.code == 400 and "json_validate_failed" in e.corps):
            raise
        # Groq a refuse la reponse parce qu'elle n'etait pas un JSON valide.
        ecrit = _ecrit_par_le_modele(e.corps)
        lisible = _json_lisible(ecrit)
        if lisible:                      # 1. un objet JSON complet s'y trouve (texte autour, balises...) : on le prend
            return (lisible, len(prompt) // 4 + len(ecrit) // 4), GROQ_MODELE
        try:                             # 2. une seule nouvelle tentative, sans le mode JSON strict
            res = _openai_compatible(GROQ_URL, cle, GROQ_MODELE, prompt, False, temperature, mt, 40, extra_payload=extra)
            if res[0]:
                return res, GROQ_MODELE
        except Exception:
            pass
        apercu = " ".join(ecrit.split())[:120]
        raise ErreurDetail(f"HTTP 400 json_validate_failed (reflexion {GROQ_EFFORT or 'par defaut'}, max_tokens {mt})",
                           f"ecrit par le modele : {len(ecrit)} car. {apercu}")
'''),
    # 5. OpenRouter : plus de place, et la raison de l'echec de CHAQUE modele est gardee
    (r'''    derniere = None
    for modele in OPENROUTER_MODELES:
        try:
            res = _openai_compatible(OPENROUTER_URL, cle, modele, prompt, json_mode, temperature, max_tokens, 60,
                                     {"HTTP-Referer": "https://github.com/2v5smkg85n-debug/agent-ia", "X-Title": "agent-ia"})
            if res[0]:
                return res, modele
        except Exception as e:  # modele retire / 429 / 404 -> on essaie le suivant
            derniere = e
            continue
    raise RuntimeError(f"aucun modele OpenRouter n'a repondu ({derniere})")
''', r'''    derniere = None
    detail = []
    for modele in OPENROUTER_MODELES:
        mt = max_tokens + (MARGE_REFLEXION if _raisonneur(modele) else 0)
        try:
            res = _openai_compatible(OPENROUTER_URL, cle, modele, prompt, json_mode, temperature, mt, 60,
                                     {"HTTP-Referer": "https://github.com/2v5smkg85n-debug/agent-ia", "X-Title": "agent-ia"})
            if res[0]:
                return res, modele
            derniere = RuntimeError("reponse vide (reflexion trop longue ?)")   # avant le 10/12 : passait sans laisser de trace
        except Exception as e:  # modele retire / 429 / 404 -> on essaie le suivant
            derniere = e
        detail.append(f"{modele} : {' '.join(str(derniere).split())[:90]}")
    raise ErreurDetail(f"aucun modele OpenRouter n'a repondu ({derniere})", " | ".join(detail))
'''),
    # 6. le compte des tokens de Groq tient compte de la place ajoutee
    (r'''        if not _quota_ok(base, tokens_est):
            continue
''', r'''        if not _quota_ok(base, tokens_est + (MARGE_REFLEXION if base == "groq" and _raisonneur(GROQ_MODELE) else 0)):
            continue
'''),
    # 7. Gemini : pause de 6 h quand Google refuse l'adresse du serveur ; le detail va au journal
    (r'''            else:
                pause = 0
            _noter(base, False, pause_s=pause)
            _log(f"{f} echec ({role}, {len(prompt)} car.): {msg[:200]}")
''', r'''            elif base == "gemini" and "User location is not supported" in msg:
                pause = PAUSE_LIEU_S
            else:
                pause = 0
            _noter(base, False, pause_s=pause)
            detail = getattr(e, "detail", "")
            _log(f"{f} echec ({role}, {len(prompt)} car.): {msg[:200]}" + (f" | {detail[:400]}" if detail else ""))
'''),
]

# Deuxieme reparation (10/12 soir) : appliquee apres la premiere, ou seule si la premiere est deja en place.
BLOCS2 = [
    # 1. OpenRouter : un 4e modele, et le reglage qui coupe la reflexion
    (r'''    "nvidia/nemotron-3-ultra-550b-a55b:free,nvidia/nemotron-3.5-super-vl:free,google/gemma-4-31b-it:free").split(",") if m.strip()]
''', r'''    "nvidia/nemotron-3-ultra-550b-a55b:free,nvidia/nemotron-3.5-super-vl:free,google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free").split(",") if m.strip()]
# 10/12/2026 soir, mesure sur le VPS avec une question longue : les deux modeles Nemotron depensaient les 1 200 tokens
# accordes en reflexion (arret « length », reponse vide) et gemma-4-31b etait limite (HTTP 429). La reflexion est donc
# coupee chez OpenRouter (reglage « reasoning », accepte par ces modeles : elle n'y est pas obligatoire) et un 4e modele
# est ajoute. OPENROUTER_REASONING : off (defaut) | minimal | low | medium | high | vide = ne rien envoyer.
OPENROUTER_REFLEXION = os.getenv("OPENROUTER_REASONING", "off").strip().lower()
'''),
    # 2. le champ « reasoning » joint aux demandes OpenRouter
    (r'''def _openai_compatible(url, cle, modele, prompt, json_mode, temperature, max_tokens, timeout, extra_headers=None, extra_payload=None):
''', r'''def _reflexion_openrouter():
    """Le champ a joindre a une demande OpenRouter pour regler la reflexion du modele, ou None."""
    if not OPENROUTER_REFLEXION:
        return None
    if OPENROUTER_REFLEXION in ("off", "none", "non", "0"):
        return {"reasoning": {"enabled": False}}
    return {"reasoning": {"effort": OPENROUTER_REFLEXION}}


def _openai_compatible(url, cle, modele, prompt, json_mode, temperature, max_tokens, timeout, extra_headers=None, extra_payload=None):
'''),
    # 3. OpenRouter : demande sans reflexion ; si le modele refuse ce reglage, la meme demande sans lui
    (r'''    derniere = None
    detail = []
    for modele in OPENROUTER_MODELES:
        mt = max_tokens + (MARGE_REFLEXION if _raisonneur(modele) else 0)
        try:
            res = _openai_compatible(OPENROUTER_URL, cle, modele, prompt, json_mode, temperature, mt, 60,
                                     {"HTTP-Referer": "https://github.com/2v5smkg85n-debug/agent-ia", "X-Title": "agent-ia"})
            if res[0]:
''', r'''    derniere = None
    detail = []
    extra = _reflexion_openrouter()
    entetes = {"HTTP-Referer": "https://github.com/2v5smkg85n-debug/agent-ia", "X-Title": "agent-ia"}
    for modele in OPENROUTER_MODELES:
        mt = max_tokens + (MARGE_REFLEXION if _raisonneur(modele) else 0)
        try:
            try:
                res = _openai_compatible(OPENROUTER_URL, cle, modele, prompt, json_mode, temperature, mt, 60, entetes, extra)
            except ErreurHTTP as e:
                if e.code != 400 or not extra:
                    raise
                # le modele refuse ce reglage de reflexion : la meme demande, sans lui
                res = _openai_compatible(OPENROUTER_URL, cle, modele, prompt, json_mode, temperature, mt, 60, entetes)
            if res[0]:
'''),
]
MARQUE2 = "def _reflexion_openrouter("


# Essai sans reseau, lance dans un dossier a part : le routeur corrige doit envoyer la bonne demande et rattraper un refus.
ESSAI = r"""
import json, os
os.environ["GROQ_KEY"] = "valeur-d-essai"
os.environ["OPENROUTER_KEY"] = "valeur-d-essai"
import llm_router as lr

class Rep:
    def __init__(self, code, corps):
        self.status_code = code
        self.text = corps if isinstance(corps, str) else json.dumps(corps)
    def json(self):
        return json.loads(self.text)

def bon(texte):
    return Rep(200, {"choices": [{"message": {"content": texte}}], "usage": {"total_tokens": 10}})

vus = []
file = []
def post(url, headers=None, json=None, timeout=None):
    vus.append(json)
    return file.pop(0)
lr.requests.post = post

# 1. Groq : moins de reflexion, plus de place
file[:] = [bon('{"action": "RIEN"}')]
(t, n), m = lr._groq("q", True, 0.2, 500)
assert t == '{"action": "RIEN"}' and vus[-1]["max_tokens"] == 1200 and vus[-1]["reasoning_effort"] == "low", vus[-1]
# 2. Groq refuse, mais un objet JSON complet se trouve dans ce que le modele a ecrit
refus = {"error": {"message": "Failed to validate JSON", "code": "json_validate_failed", "failed_generation": 'Voici : {"action": "RIEN"} fin'}}
file[:] = [Rep(400, refus)]
(t, n), m = lr._groq("q", True, 0.2, 500)
assert t == '{"action": "RIEN"}', t
# 3. Groq refuse sans rien de lisible : une seule nouvelle tentative, sans le mode JSON strict
refus["error"]["failed_generation"] = '{"action": "RI'
file[:] = [Rep(400, refus), bon('{"action": "ACHAT"}')]
(t, n), m = lr._groq("q", True, 0.2, 500)
assert t == '{"action": "ACHAT"}' and "response_format" not in vus[-1] and "response_format" in vus[-2], vus[-1]
# 4. les deux echouent : l'erreur reste un 400 (pas de pause), avec le detail
file[:] = [Rep(400, refus), Rep(429, "trop")]
try:
    lr._groq("q", True, 0.2, 500)
    raise SystemExit("le double echec devait lever une erreur")
except lr.ErreurDetail as e:
    assert "429" not in str(e) and "json_validate_failed" in str(e) and "ecrit par le modele" in e.detail, str(e)
# 5. OpenRouter : une reponse vide n'est plus muette, le modele suivant repond ; la reflexion est coupee
file[:] = [bon(""), bon('{"action": "RIEN"}')]
(t, n), m = lr._openrouter("q", True, 0.2, 500)
assert t == '{"action": "RIEN"}' and m == lr.OPENROUTER_MODELES[1], m
assert vus[-1]["reasoning"] == {"enabled": False} and vus[-2]["reasoning"] == {"enabled": False}, vus[-1]
assert len(lr.OPENROUTER_MODELES) == 4 and not any("nemotron-3-super-120b" in x for x in lr.OPENROUTER_MODELES), lr.OPENROUTER_MODELES
# 5 bis. OpenRouter : le modele refuse le reglage de reflexion (400) -> la meme demande sans lui
file[:] = [Rep(400, "reasoning non accepte"), bon('{"action": "RIEN"}')]
(t, n), m = lr._openrouter("q", True, 0.2, 500)
assert t == '{"action": "RIEN"}' and m == lr.OPENROUTER_MODELES[0] and "reasoning" not in vus[-1] and "reasoning" in vus[-2], vus[-1]
# 6. OpenRouter : tout echoue -> le detail nomme chaque modele, le message garde la derniere erreur
file[:] = [Rep(429, "limite"), bon(""), Rep(503, "panne"), Rep(404, "absent")]
try:
    lr._openrouter("q", True, 0.2, 500)
    raise SystemExit("l'echec general devait lever une erreur")
except lr.ErreurDetail as e:
    assert "HTTP 404" in str(e) and "429" not in str(e) and all(x in e.detail for x in lr.OPENROUTER_MODELES), (str(e), e.detail)
# 7. Groq : question + place au-dessus de la limite par minute (413) -> une nouvelle demande sans la place en plus
file[:] = [Rep(413, "Request too large"), bon('{"action": "RIEN"}')]
(t, n), m = lr._groq("q", True, 0.2, 500)
assert t == '{"action": "RIEN"}' and vus[-2]["max_tokens"] == 1200 and vus[-1]["max_tokens"] == 500, vus[-1]
print("ESSAI_OK")
"""

# Vraie question longue, posee par le routeur installe (sans passer par ses compteurs de quotas).
VRAIE_QUESTION = r"""
import json, re, sys, time
import llm_router as lr
try:
    import diagnostic_modeles as dm
    masque = dm.secrets(dm.lire_env())
    propre = lambda m: dm.propre(m, masque, 640)
except Exception:
    propre = lambda m: " ".join(re.findall(r"HTTP \d+|json_validate_failed|timed out|reponse vide", str(m))) or "erreur (message non affiche)"
lignes = ["%s%dUSDT | prix %.4f | RSI %d | ADX %d | volume x%.1f | tendance 4h %s | ecart moyenne 84j %+.1f %% | score %d"
          % ("ABCDEFGH"[i % 8], i, 0.5 + i * 0.37, 20 + (i * 7) % 60, 10 + (i * 5) % 40, 0.5 + (i % 9) * 0.3, ("hausse", "baisse", "plate")[i % 3], -30 + (i * 3) % 45, (i * 11) % 100)
          for i in range(128)]
prompt = ("Tu es l'analyste d'un portefeuille VIRTUEL d'essai. Voici 128 cryptos inventees et leurs indicateurs.\n" + "\n".join(lignes)
          + '\nChoisis au plus une crypto a acheter, ou aucune. Reponds uniquement en JSON : {"action": "ACHAT" ou "RIEN", "symbole": "...", "confiance": 0 a 100, "raison": "une phrase"}')
print("  question d'essai : %d caracteres, mode JSON, 500 tokens de reponse (comme le cerveau)" % len(prompt))
for nom, fn in (("groq", lr._groq), ("openrouter", lr._openrouter)):
    if not {"groq": lr.cle_groq, "openrouter": lr.cle_openrouter}[nom]():
        print("  %-11s pas de cle : saute" % nom)
        continue
    t0 = time.time()
    try:
        (texte, tokens), modele = fn(prompt, True, 0.2, 500)
        m = re.search(r"\{.*\}", texte or "", re.DOTALL)
        try:
            ok = isinstance(json.loads(m.group()), dict)
        except Exception:
            ok = False
        print("  %-11s %s en %.1f s (%s, %d tokens)" % (nom, "REPOND, JSON lisible" if ok else "repond, mais JSON ILLISIBLE", time.time() - t0, modele, tokens))
    except Exception as e:
        print("  %-11s ECHEC en %.1f s : %s" % (nom, time.time() - t0, propre(getattr(e, "detail", "") or str(e))))
print("VRAIE_QUESTION_FAITE")
"""


def empreinte(texte):
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def corriger(texte):
    """(nouveau_texte, etat). etat : 'pose', 'deja', ou un message d'arret (le texte rendu est alors inchange).
    Trois fichiers connus : celui d'avant (les deux reparations sont posees), celui de la premiere reparation (seule
    la deuxieme est posee), celui des deux reparations (rien a faire)."""
    if MARQUE2 in texte:
        if MARQUE in texte and all(texte.count(nouveau) == 1 for _, nouveau in BLOCS2):
            return texte, "deja"
        return texte, "une autre version de la reparation est deja dans le fichier"
    etapes = [("2-%d" % i, b) for i, b in enumerate(BLOCS2, 1)]
    if MARQUE not in texte:
        etapes = [("1-%d" % i, b) for i, b in enumerate(BLOCS, 1)] + etapes
    out = texte
    for nom, (ancien, nouveau) in etapes:
        n = out.count(ancien)
        if n != 1:
            return texte, "le bloc attendu n° %s est present %d fois au lieu d'une" % (nom, n)
        out = out.replace(ancien, nouveau)
    return out, "pose"


def _lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def _ecrire(chemin, texte):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def _essai(module_corrige):
    """None si le routeur corrige se compile et repond juste dans un dossier a part (sans reseau), sinon le message."""
    try:
        compile(module_corrige, "llm_router.py", "exec")
    except Exception as e:
        return "le fichier corrige ne se compile pas : " + str(e)[:160]
    d = tempfile.mkdtemp(prefix="essai_routeur_")
    try:
        _ecrire(os.path.join(d, "llm_router.py"), module_corrige)
        garder = ("PATH", "HOME", "LANG", "LC_ALL", "VIRTUAL_ENV", "PYTHONHOME")
        env = {k: v for k, v in os.environ.items() if k in garder}
        r = subprocess.run([sys.executable, "-B", "-c", ESSAI], cwd=d, capture_output=True, text=True, timeout=120, env=env)
        if r.returncode == 0 and "ESSAI_OK" in (r.stdout or ""):
            return None
        return "l'essai a echoue : " + ((r.stderr or r.stdout or "").strip().splitlines() or ["sans message"])[-1][:200]
    except Exception as e:
        return "l'essai n'a pas pu tourner : " + str(e)[:200]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _actif(service):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", service], timeout=20).returncode == 0
    except Exception:
        return False


def _sudo(*cmd, delai=120):
    """True si la commande, lancee par sudo sans mot de passe (ou directement si on est deja root), a reussi."""
    try:
        prefixe = [] if os.geteuid() == 0 else ["sudo", "-n"]
        return subprocess.run(prefixe + list(cmd), timeout=delai, capture_output=True).returncode == 0
    except Exception:
        return False


def _relancer():
    """(etat, services relances, services en panne). etat : 'relance', 'inactif', 'saute' (SANS_REDEMARRAGE=1), 'refus' (sudo)."""
    if os.environ.get("SANS_REDEMARRAGE") == "1":
        return "saute", [], []
    actifs = [s for s in SERVICES if _actif(s)]
    if not actifs:
        return "inactif", [], []
    if not _sudo("true", delai=20):
        return "refus", [], []
    for s in actifs:
        _sudo("systemctl", "restart", s)
    time.sleep(int(os.environ.get("ATTENTE_S", "10")))
    return "relance", actifs, [s for s in actifs if not _actif(s)]


def _python(code, delai=300):
    """(code de retour, sortie) d'un petit programme lance dans le dossier du bot, sans ecrire de .pyc."""
    try:
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=RACINE, capture_output=True, text=True, timeout=delai)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _garder(chemin):
    """Copie `chemin` dans le dossier de sauvegarde ; une copie deja presente est gardee sous un nom date."""
    os.makedirs(DOSSIER_SAUVEGARDE, exist_ok=True)
    cible = os.path.join(DOSSIER_SAUVEGARDE, os.path.basename(chemin))
    if os.path.isfile(cible):
        shutil.copy2(cible, cible + time.strftime(".%Y%m%d_%H%M%S"))
    shutil.copy2(chemin, cible)
    return cible


def _dire_relance(etat_services, relances, en_panne, quoi):
    if etat_services == "refus":
        print("ATTENTION : sudo demande un mot de passe, les services n'ont pas ete redemarres. A lancer pour que " + quoi
              + " joue : sudo systemctl restart " + " ".join(SERVICES))
    elif etat_services == "saute":
        print("Redemarrage saute (SANS_REDEMARRAGE=1) : a lancer pour que " + quoi + " joue : sudo systemctl restart " + " ".join(SERVICES))
    elif etat_services == "inactif":
        print("Aucun service ne tournait : rien a redemarrer, " + quoi + " jouera au prochain demarrage du bot.")
    else:
        ok = [s for s in relances if s not in en_panne]
        if ok:
            print("Services redemarres et en marche : " + ", ".join(ok))
        if en_panne:
            print("ATTENTION : pas redemarre : " + ", ".join(en_panne) + ". A lancer : sudo systemctl restart " + " ".join(en_panne))


def etat():
    if not os.path.isfile(MODULE):
        print("llm_router.py introuvable dans " + RACINE + ".")
        return 1
    _, e = corriger(_lire(MODULE))
    if e == "deja":
        print("La reparation des modeles est en place dans llm_router.py.")
    elif e == "pose":
        print("La reparation des modeles n'est PAS complete (llm_router.py est " + ("celui de la premiere reparation" if MARQUE in _lire(MODULE) else "la version d'avant") + ", connu).")
    else:
        print("llm_router.py n'est pas une version connue : " + e + ".")
    print("Sauvegarde de l'ancien fichier : " + ("presente" if os.path.isfile(os.path.join(DOSSIER_SAUVEGARDE, "llm_router.py")) else "absente"))
    return 0 if e == "deja" else 1


def annuler():
    garde = os.path.join(DOSSIER_SAUVEGARDE, "llm_router.py")
    if not os.path.isfile(garde):
        print("Rien a annuler : aucune sauvegarde dans " + DOSSIER_SAUVEGARDE + ".")
        return 0
    shutil.copy2(garde, MODULE)
    print("llm_router.py remis comme avant.")
    e, relances, en_panne = _relancer()
    _dire_relance(e, relances, en_panne, "l'annulation")
    print("REPARER_MODELES_ANNULE : l'ancien routeur est de retour.")
    return 1 if en_panne else 0


def vraie_question():
    if os.environ.get("SANS_ESSAI") == "1":
        print("Vraie question sautee (SANS_ESSAI=1).")
        return
    print("Vraie question longue posee a Groq et a OpenRouter (jusqu'a 4 minutes) :")
    rc, sortie = _python(VRAIE_QUESTION, delai=280)
    lignes = [x for x in sortie.splitlines() if x.startswith("  ")]
    print("\n".join(lignes) if lignes else "  l'essai n'a rien rendu.")
    if "VRAIE_QUESTION_FAITE" not in sortie:
        print("  (l'essai ne s'est pas termine normalement ; la reparation reste en place)")


def installer():
    if not os.path.isfile(MODULE):
        print("ARRET : " + MODULE + " introuvable. Rien n'a ete change.")
        return 1
    ancien = _lire(MODULE)
    nouveau, etat_code = corriger(ancien)
    if etat_code == "deja":
        print("La reparation des modeles est deja en place : rien a poser.")
        vraie_question()
        print("REPARER_MODELES_POSE : deja en place.")
        return 0
    if etat_code != "pose":
        print("ARRET : llm_router.py : %s. Ce n'est pas une version connue." % etat_code)
        print("Empreinte sha256 du fichier trouve : " + empreinte(ancien))
        print("Rien n'a ete change.")
        return 1
    erreur = _essai(nouveau)
    if erreur:
        print("ARRET : " + erreur + ". Rien n'a ete change.")
        return 1
    print("Routeur corrige pret : il se compile et il repond juste sur l'essai sans reseau (dans un dossier a part).")
    _garder(MODULE)
    print("Sauvegarde dans sauvegardes/reparer_modeles/ : llm_router.py")
    essai = MODULE + ".essai_reparer_modeles.py"
    _ecrire(essai, nouveau)
    shutil.copymode(MODULE, essai)
    os.replace(essai, MODULE)

    def retour_arriere(motif):
        shutil.copy2(os.path.join(DOSSIER_SAUVEGARDE, "llm_router.py"), MODULE)
        e, relances, en_panne = _relancer()
        print("RETOUR ARRIERE : " + motif + ". L'ancien llm_router.py a ete remis"
              + (" et le bot tourne." if _actif(BOT) or e in ("saute", "inactif") else ". ATTENTION : le bot ne tourne pas (sudo systemctl status " + BOT + ")."))
        return 1

    rc, sortie = _python("import llm_router as lr, cerveau; assert callable(lr.appeler) and lr.quotas(); print('IMPORT_OK')")
    if rc != 0 or "IMPORT_OK" not in sortie:
        return retour_arriere("le routeur corrige ne se charge pas dans le dossier du bot (" + (sortie.strip().splitlines() or ["sans message"])[-1][:160] + ")")
    e, relances, en_panne = _relancer()
    if BOT in en_panne:
        return retour_arriere("le bot ne repartait pas")
    _dire_relance(e, relances, en_panne, "la reparation")
    vraie_question()
    print("Reste en panne, hors de portee de ce script : Gemini (Google refuse l'adresse du serveur) et le modele local (trop lent sur une question de 16 000 caracteres).")
    print("REPARER_MODELES_POSE : Groq a plus de place pour repondre, OpenRouter repond sans reflexion, le journal garde la raison de chaque echec.")
    print("Pour revenir en arriere : python3 reparer_modeles.py annuler")
    return 0


if __name__ == "__main__":
    commande = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit({"annuler": annuler, "etat": etat}.get(commande, installer)())
