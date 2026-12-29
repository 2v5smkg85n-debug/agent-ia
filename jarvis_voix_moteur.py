#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
jarvis_voix_moteur.py — le service qui fabrique les messages vocaux de Jarvis, a l'ecart du reste.

LA DEMANDE (29/12/2026) : « On peut la rendre plus naturel la voix ? », puis, apres ecoute de six essais :
« Je choisis la lettre B, Pocket TTS Estelle, et prepare le changement ».

POURQUOI UN SERVICE A PART
  Estelle (Pocket TTS, de Kyutai) est plus naturelle que Piper mais bien plus lourde : environ 1,2 Go de memoire quand elle
  parle. La fabriquer dans OpenJarvis (plafond 1 500 Mo) ou dans le service de lecture (plafond 300 Mo) ferait couper l'un
  ou l'autre. Ici, tout le calcul se fait dans un service qui a son propre plafond : s'il deborde, lui seul est arrete.

COMMENT CA MARCHE
  - Le service ecoute sur 127.0.0.1 seulement (personne d'autre que le VPS ne peut lui parler). Au repos il pese quelques
    dizaines de Mo : la voix n'est PAS chargee.
  - A la premiere demande, il lance un ouvrier (le Python d'Estelle) qui charge la voix, puis le garde pret tant qu'on lui
    parle. Apres REPOS_S secondes sans demande, l'ouvrier est arrete et la memoire est rendue.
  - Avant de lancer l'ouvrier, il regarde la memoire disponible du VPS : s'il en reste moins que MEMOIRE_MIN_MO, il ne
    charge PAS Estelle (le bot passe avant) et c'est Piper, la voix legere, qui parle.
  - Estelle en panne, trop lente ou absente : Piper parle a sa place. Les deux en panne : pas de vocal, le message ecrit reste.
  - Une seule fabrication a la fois.

CE QUE CE FICHIER NE FAIT PAS
  Il n'envoie rien a Telegram, ne lit aucun jeton, ne touche ni au bot ni a ses fichiers. Il rend seulement un son.

Reglages (.env du bot, tous facultatifs) : JARVIS_VOIX_PORT (8019), JARVIS_VOIX_REPOS_S (300), JARVIS_VOIX_MEMOIRE_MIN_MO (1400),
JARVIS_VOIX_FILS (nombre de coeurs donnes a Estelle, 4 au plus par defaut).

Usage :
  python3 jarvis_voix_moteur.py servir          (lance par systemd) le service
  python3 jarvis_voix_moteur.py etat            ce que dit le service
  python3 jarvis_voix_moteur.py essai           fabrique une phrase avec Estelle, sans le service : temps et memoire
  <Python d'Estelle> jarvis_voix_moteur.py ouvrier   (lance par le service) charge la voix et attend les textes
"""
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import jarvis_voix as jv

LANGUE = "french"
VOIX_POCKET = "estelle"
MAX_TEXTE = 4000
DELAI_PRET_S = 300          # premier chargement sur un disque froid
DELAI_PHRASE_S = 420
PHRASE_ESSAI = "Bonjour, ici Jarvis. Ceci est un essai de la voix Estelle, avec le nombre 1071 et 3 virgule 2 pour cent."


def _reglage(cle, defaut):
    try:
        import jarvis_lecteur as jl
        v = jl._reglage_env(cle, None)
    except Exception:
        v = os.environ.get(cle)
    try:
        return int(float(v)) if v not in (None, "") else defaut
    except (TypeError, ValueError):
        return defaut


def repos_s():
    return max(20, _reglage("JARVIS_VOIX_REPOS_S", 300))


def memoire_min_mo():
    return max(0, _reglage("JARVIS_VOIX_MEMOIRE_MIN_MO", 1400))


def fils():
    return max(1, min(_reglage("JARVIS_VOIX_FILS", 4), os.cpu_count() or 1))


def memoire_disponible_mo():
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for ligne in f:
                if ligne.startswith("MemAvailable:"):
                    return int(ligne.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def dossier_modeles():
    return os.path.join(jv.maison(), "modeles")


def env_ouvrier():
    e = dict(os.environ, HF_HOME=dossier_modeles(), HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false",
             OMP_NUM_THREADS=str(fils()), PYTHONUNBUFFERED="1")
    if jv.etat().get("pocket_telecharge"):          # voix deja sur le disque : plus aucun appel au reseau
        e["HF_HUB_OFFLINE"] = "1"
    return e


# ------------------------------------------------------------------ l'ouvrier (execute par le Python d'Estelle)
def ouvrier():
    """Charge Estelle puis lit des lignes JSON {"texte", "wav"} sur l'entree ; repond une ligne JSON par demande."""
    sortie = os.fdopen(os.dup(1), "w", encoding="utf-8")       # le canal de reponse ; tout autre affichage part ailleurs
    os.dup2(2, 1)
    sys.stdout = sys.stderr

    def dire(d):
        sortie.write(json.dumps(d) + "\n")
        sortie.flush()

    t0 = time.time()
    try:
        import numpy as np
        import torch
        from pocket_tts import TTSModel
        from scipy.io import wavfile
        torch.set_num_threads(fils())
        modele = TTSModel.load_model(language=LANGUE)
        etat_voix = modele.get_state_for_audio_prompt(VOIX_POCKET)
    except Exception as e:
        dire({"pret": False, "raison": (type(e).__name__ + " : " + str(e))[:200]})
        return 1
    dire({"pret": True, "t": round(time.time() - t0, 1)})
    for ligne in sys.stdin:
        try:
            d = json.loads(ligne)
            t = time.time()
            with torch.no_grad():
                son = modele.generate_audio(etat_voix, str(d["texte"]))
            a = np.clip(son.detach().cpu().numpy().reshape(-1), -1.0, 1.0)
            if a.size < modele.sample_rate // 4:
                raise ValueError("son trop court")
            wavfile.write(d["wav"], int(modele.sample_rate), (a * 32767.0).astype("int16"))
            dire({"ok": True, "son_s": round(a.size / float(modele.sample_rate), 1), "t": round(time.time() - t, 1)})
        except Exception as e:
            dire({"ok": False, "raison": (type(e).__name__ + " : " + str(e))[:200]})
    return 0


# ------------------------------------------------------------------ le service
class Moteur:
    """Tient l'ouvrier d'Estelle (au plus un), le lance a la demande, l'arrete au repos, et se rabat sur Piper."""

    def __init__(self, lancer=None, memoire=None, piper=None, encoder=None, horloge=None):
        self.verrou = threading.Lock()
        self.proc, self.file = None, None
        self.dernier_usage = 0.0
        self.lancer = lancer or self._lancer_ouvrier
        self.memoire = memoire or memoire_disponible_mo
        self.piper = piper or jv.fabriquer_piper
        self.encoder = encoder or jv._encoder
        self.horloge = horloge or time.time
        self.compte = {}
        self.dernier = {}
        self.depuis = self.horloge()

    # --- l'ouvrier
    def _lancer_ouvrier(self):
        journal = open(os.path.join(jv.maison(), "ouvrier.log"), "w")
        return subprocess.Popen([jv.python_pocket(), "-B", "-W", "ignore", os.path.abspath(__file__), "ouvrier"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=journal, env=env_ouvrier(), cwd=jv.DOSSIER, text=True, bufsize=1)

    def _lire(self, delai):
        try:
            return self.file.get(timeout=delai)
        except queue.Empty:
            return None

    def vivant(self):
        return self.proc is not None and self.proc.poll() is None

    def arreter(self):
        p, self.proc, self.file = self.proc, None, None
        if p is None:
            return
        try:
            p.stdin.close()
        except Exception:
            pass
        try:
            p.wait(timeout=5)
        except Exception:
            try:
                p.kill()
                p.wait(timeout=10)
            except Exception:
                pass

    def _pret(self):
        """(True, "") si l'ouvrier est charge, sinon (False, raison). Ne lance rien si la memoire manque."""
        if self.vivant():
            return True, ""
        self.arreter()
        if not os.path.exists(jv.python_pocket()):
            return False, "Estelle n'est pas installee"
        libre = self.memoire()
        if libre is not None and libre < memoire_min_mo():
            return False, "memoire disponible %d Mo, il en faut %d" % (libre, memoire_min_mo())
        try:
            self.proc = self.lancer()
        except Exception as e:
            self.proc = None
            return False, "ouvrier impossible a lancer (%s)" % type(e).__name__
        self.file = queue.Queue()
        threading.Thread(target=_pomper, args=(self.proc, self.file), daemon=True).start()
        d = self._lire(DELAI_PRET_S)
        if not d or not d.get("pret"):
            raison = (d or {}).get("raison") or ("arrete pendant le chargement" if d is not None else "chargement trop long")
            self.arreter()
            return False, raison
        return True, ""

    def pocket(self, texte, wav):
        ok, raison = self._pret()
        if not ok:
            return False, raison
        try:
            self.proc.stdin.write(json.dumps({"texte": texte, "wav": wav}) + "\n")
            self.proc.stdin.flush()
        except Exception:
            self.arreter()
            return False, "ouvrier arrete"
        d = self._lire(DELAI_PHRASE_S)
        if not d:                                   # None : trop long ; {} : l'ouvrier est mort (memoire ?)
            self.arreter()
            return False, "ouvrier arrete en cours de phrase" if d is not None else "fabrication trop longue"
        if not d.get("ok") or not os.path.exists(wav) or os.path.getsize(wav) < 2000:
            return False, str(d.get("raison") or "aucun son")[:160]
        return True, ""

    # --- une demande
    def fabriquer(self, texte):
        """(octets OGG/Opus ou None, moteur, detail). Estelle d'abord si elle est demandee, sinon ou a defaut Piper."""
        texte = str(texte or "").strip()[:MAX_TEXTE]
        if not texte:
            return None, "", "rien a dire"
        with self.verrou:
            dossier = tempfile.mkdtemp(prefix="jarvis_moteur_")
            try:
                detail = ""
                if jv.moteur_choisi() == "pocket":
                    wav, ogg = os.path.join(dossier, "voix.wav"), os.path.join(dossier, "voix.ogg")
                    ok, detail = self.pocket(jv.pour_moteur(texte, "pocket"), wav)
                    self.dernier_usage = self.horloge()
                    if ok and self.encoder(wav, ogg) and os.path.exists(ogg) and os.path.getsize(ogg) >= 500:
                        return self._rendre(ogg, "pocket", "")
                    detail = detail or "encodage rate"
                ogg = self.piper(texte, dossier)
                if ogg:
                    return self._rendre(ogg, "piper", detail)
                self._noter("", detail or "Piper n'a rien fabrique")
                return None, "", detail or "Piper n'a rien fabrique"
            finally:
                shutil.rmtree(dossier, ignore_errors=True)

    def _rendre(self, ogg, moteur, detail):
        with open(ogg, "rb") as f:
            son = f.read()
        self._noter(moteur, detail)
        return son, moteur, detail

    def _noter(self, moteur, detail):
        cle = moteur or "rate"
        self.compte[cle] = self.compte.get(cle, 0) + 1
        self.dernier = {"moteur": moteur, "detail": detail, "t": self.horloge()}

    def veiller(self):
        """Arrete l'ouvrier s'il n'a rien eu a dire depuis REPOS_S. Rend True s'il vient d'etre arrete."""
        if not self.vivant() or self.horloge() - self.dernier_usage < repos_s():
            return False
        if not self.verrou.acquire(blocking=False):
            return False
        try:
            self.arreter()
            return True
        finally:
            self.verrou.release()

    def etat(self):
        return {"service": "jarvis_voix_moteur", "moteur": jv.moteur_choisi(), "estelle_installee": os.path.exists(jv.python_pocket()),
                "estelle_chargee": self.vivant(), "memoire_disponible_mo": self.memoire(), "memoire_min_mo": memoire_min_mo(),
                "repos_s": repos_s(), "compte": self.compte, "dernier": self.dernier, "depuis_s": int(self.horloge() - self.depuis)}


def _pomper(proc, file):
    """Lit les reponses de l'ouvrier ; pose {} dans la file quand il s'arrete."""
    try:
        for ligne in proc.stdout:
            try:
                file.put(json.loads(ligne))
            except ValueError:
                continue
    except Exception:
        pass
    file.put({})


def _gestionnaire(moteur):
    class G(BaseHTTPRequestHandler):
        def log_message(self, *a):              # rien dans le journal a chaque demande : aucun texte n'y est ecrit
            pass

        def _json(self, code, d):
            b = json.dumps(d, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path == "/etat":
                return self._json(200, moteur.etat())
            self._json(404, {"erreur": "inconnu"})

        def do_POST(self):
            if self.path != "/dire":
                return self._json(404, {"erreur": "inconnu"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= 200_000:
                    return self._json(400, {"erreur": "taille"})
                texte = str(json.loads(self.rfile.read(n).decode("utf-8", "replace")).get("texte") or "")
            except Exception:
                return self._json(400, {"erreur": "demande illisible"})
            try:
                son, nom, detail = moteur.fabriquer(texte)
            except Exception as e:
                son, nom, detail = None, "", type(e).__name__
            if not son:
                return self._json(503, {"erreur": detail})
            self.send_response(200)
            self.send_header("Content-Type", "audio/ogg")
            self.send_header("Content-Length", str(len(son)))
            self.send_header("X-Moteur", nom)
            self.end_headers()
            self.wfile.write(son)
    return G


def servir(port=None, moteur=None, pret=None):
    moteur = moteur or Moteur()
    serveur = ThreadingHTTPServer(("127.0.0.1", int(jv.port_moteur() if port is None else port)), _gestionnaire(moteur))
    serveur.daemon_threads = True

    def ronde():
        while True:
            time.sleep(15)
            try:
                if moteur.veiller():
                    print("Estelle au repos : memoire rendue.", flush=True)
            except Exception:
                pass

    threading.Thread(target=ronde, daemon=True).start()
    print("jarvis_voix_moteur : a l'ecoute sur 127.0.0.1:%d (voix demandee : %s)." % (serveur.server_address[1], jv.moteur_choisi()), flush=True)
    if pret:
        pret(serveur)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        moteur.arreter()
        serveur.server_close()
    return 0


# ------------------------------------------------------------------ commandes
def demander_etat(delai=10):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/etat" % jv.port_moteur(), timeout=delai) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return d if isinstance(d, dict) and d.get("service") == "jarvis_voix_moteur" else None
    except Exception:
        return None


def texte_etat():
    d = demander_etat()
    if not d:
        return "Service de fabrication : ne repond pas sur le port %d." % jv.port_moteur()
    der = d.get("dernier") or {}
    return "\n".join([
        "Service de fabrication : repond (port %d, en marche depuis %d min)." % (jv.port_moteur(), int(d.get("depuis_s") or 0) // 60),
        "Voix demandee : " + ("Estelle, Piper en secours" if d.get("moteur") == "pocket" else "Piper") + ". Estelle : "
        + ("installee" if d.get("estelle_installee") else "pas installee") + (", chargee en memoire" if d.get("estelle_chargee") else ", au repos") + ".",
        "Memoire disponible du VPS : %s Mo (Estelle n'est chargee qu'au-dessus de %s Mo)." % (d.get("memoire_disponible_mo"), d.get("memoire_min_mo")),
        "Vocaux fabriques depuis le demarrage : " + (", ".join("%s %d" % ({"pocket": "Estelle", "piper": "Piper", "rate": "rates"}.get(k, k), v)
                                                              for k, v in sorted((d.get("compte") or {}).items())) or "aucun") + ".",
        "Dernier : " + (({"pocket": "Estelle", "piper": "Piper"}.get(der.get("moteur"), "rate")
                         + (" (Estelle n'a pas pu : %s)" % der.get("detail") if der.get("detail") else "")) if der else "aucun") + "."])


def essai():
    """Fabrique une phrase avec Estelle sans passer par le service. Affiche ESTELLE_OK ... ou ESTELLE_KO ..."""
    import resource
    m = Moteur(memoire=lambda: None)                # l'essai de pose ne s'arrete pas a la memoire : il la mesure
    dossier = tempfile.mkdtemp(prefix="jarvis_moteur_")
    wav, ogg = os.path.join(dossier, "voix.wav"), os.path.join(dossier, "voix.ogg")
    try:
        t0 = time.time()
        ok, raison = m._pret()
        t1 = time.time()
        if ok:
            ok, raison = m.pocket(jv.pour_moteur(jv.parler(PHRASE_ESSAI), "pocket"), wav)
        t2 = time.time()
        if ok and not (jv._encoder(wav, ogg) and os.path.exists(ogg) and open(ogg, "rb").read(4) == b"OggS"):
            ok, raison = False, "encodage rate"
        m.arreter()
        pic = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024
        if not ok:
            print("ESTELLE_KO " + str(raison)[:200])
            return 1
        print("ESTELLE_OK chargement %.0f s, phrase %.1f s, memoire au pic %d Mo" % (t1 - t0, t2 - t1, pic))
        return 0
    finally:
        m.arreter()
        shutil.rmtree(dossier, ignore_errors=True)


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "etat"
    if cmd == "ouvrier":
        return ouvrier()
    if cmd == "servir":
        return servir()
    if cmd == "essai":
        return essai()
    if cmd == "etat":
        print(texte_etat())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
