#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agents_veille_metiers.py — les 70 veilleurs du bot (agents n° 1001 a 1070), un metier chacun (9/12/2026).

Un veilleur ne calcule pas une idee de trade : il surveille UNE chose du bot (un fichier, un service, un filtre, un
module) et dit ce qu'il voit, avec un chiffre. Trois verdicts possibles :
  « rien a signaler »     la chose est la et se comporte comme prevu ;
  « a regarder »          quelque chose merite un coup d'oeil (ce n'est pas une alarme, et rien n'est change) ;
  « donnee introuvable »  le fichier ou le service que ce veilleur doit lire n'existe pas ici.

Regles communes : LECTURE SEULE (aucun fichier du bot n'est ecrit, aucun module du bot n'est importe, rien n'est
redemarre), AUCUN appel a un site, AUCUNE valeur de cle ou de jeton lue ou affichee (pour .env : les noms seulement).
Les formes de fichiers viennent du releve fait sur le serveur le 9/12/2026 (inventaire_veilleurs.py).
"""
import calendar
import json
import os
import re
import shutil
import statistics
import subprocess
import time

RAS, VOIR, ABSENT = "rien à signaler", "à regarder", "donnée introuvable"
GROUPES = [("sante", "Santé technique"), ("entrees", "Entrées"), ("sorties", "Sorties"), ("ia", "IA et apprentissage"),
           ("reel", "Passage au réel"), ("signaux", "Signaux extérieurs"), ("agents", "Agents sur les agents")]
NOM_GROUPE = dict(GROUPES)
SUJETS = {"aucun_trade": "le bot n'ouvre plus", "modules_eteints": "des modules n'écrivent plus rien",
          "code_ancien": "des programmes tournent avec un ancien code", "stops": "les stops",
          "filtres": "des filtres à revoir", "argent": "l'argent peu employé", "reel": "le mode réel"}
PREMIER = 1001
VEILLEURS = []

FUITES = (re.compile(r"bot\d{5,}:[\w-]+"),
          re.compile(r"(?i)((?:token|key|secret|signature|sign|password|passwd|apikey|auth|authorization|bearer|chat_id)\w*['\"]?\s*[=:]\s*['\"]?)[^\s&'\",;)]+"),
          re.compile(r"[A-Za-z0-9+/_=-]{28,}"), re.compile(r"\b\d{9,}:[\w-]{20,}"), re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"))


def propre(texte):
    """Retire d'un texte libre (ligne de journal, message d'erreur) tout ce qui ressemble a une cle ou a un jeton."""
    texte = str(texte)
    texte = FUITES[0].sub("bot***", texte)
    texte = FUITES[1].sub(lambda x: x.group(1) + "***", texte)
    texte = FUITES[2].sub(lambda x: "***" if (re.search(r"\d", x.group()) and re.search(r"[A-Za-z]", x.group())
                                              and x.group().count("_") <= 2) else x.group(), texte)
    for motif in FUITES[3:]:
        texte = motif.sub("***", texte)
    return re.sub(r"[A-Za-z0-9_-]{20,}", lambda x: "***" if (re.search(r"[a-z]", x.group()) and re.search(r"[A-Z]", x.group())
                                                           and re.search(r"\d", x.group())) else x.group(), texte)


def veilleur(numero, groupe, metier, question):
    def pose(fn):
        VEILLEURS.append({"id": numero, "groupe": groupe, "metier": metier, "question": question, "fn": fn})
        return fn
    return pose


def catalogue():
    return sorted(VEILLEURS, key=lambda v: v["id"])


# ------------------------------------------------------------------ petits outils
def temps(x):
    """Une date du bot (nombre de secondes ou de millisecondes, « 2026-12-09 04:05 », ISO) en secondes UTC, ou None."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        if x <= 0:
            return None
        return float(x) / 1000.0 if x > 1e11 else float(x)
    s = str(x).strip().replace("T", " ")[:19]
    for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return float(calendar.timegm(time.strptime(s[:n], fmt)))
        except Exception:
            continue
    return None


def duree(s):
    if s is None:
        return "?"
    s = max(0.0, float(s))
    if s < 5400:
        return f"{s / 60:.0f} min"
    if s < 172800:
        return f"{s / 3600:.0f} h"
    return f"{s / 86400:.0f} j"


def jour(t):
    return time.strftime("%d/%m", time.gmtime(t)) if t else "?"


def eur(x, signe=True):
    return (f"{x:+.2f} €" if signe else f"{x:.2f} €")


def num(x, defaut=0.0):
    try:
        return float(x)
    except Exception:
        return defaut


def mediane(xs):
    return statistics.median(xs) if xs else None


def liste(xs, n=4):
    xs = [str(x) for x in xs]
    return ", ".join(xs[:n]) + (f" et {len(xs) - n} autre(s)" if len(xs) > n else "")


class Monde:
    """Tout ce qu'un veilleur peut lire, charge une seule fois par passage. Rien ici n'ecrit quoi que ce soit."""

    def __init__(self, racine, etat, maintenant=None, memo=None, services=None, processus=None, minuteurs=None, systeme=None):
        self.racine, self.etat = os.path.realpath(racine), etat
        self.now = time.time() if maintenant is None else maintenant
        self.memo = memo if isinstance(memo, dict) else {}
        self._json, self._lignes, self._texte, self._modules = {}, {}, {}, {}
        self._services, self._processus, self._minuteurs, self._systeme = services, processus, minuteurs, systeme
        self.resultats = {}

    # --- fichiers
    def chemin(self, nom):
        return nom if os.path.isabs(nom) else os.path.join(self.racine, nom)

    def existe(self, nom):
        return os.path.isfile(self.chemin(nom))

    def age(self, nom):
        try:
            return max(0.0, self.now - os.path.getmtime(self.chemin(nom)))
        except Exception:
            return None

    def taille(self, nom):
        try:
            return os.path.getsize(self.chemin(nom))
        except Exception:
            return None

    def json(self, nom, max_octets=30_000_000):
        if nom not in self._json:
            d = None
            try:
                if os.path.getsize(self.chemin(nom)) <= max_octets:
                    with open(self.chemin(nom), encoding="utf-8", errors="replace") as f:
                        d = json.load(f)
            except Exception:
                d = None
            self._json[nom] = d
        return self._json[nom]

    def _fin(self, nom, octets):
        chemin = self.chemin(nom)
        n = os.path.getsize(chemin)
        with open(chemin, "rb") as f:
            f.seek(max(0, n - octets))
            texte = f.read().decode("utf-8", "replace")
        lignes = texte.splitlines()
        return lignes[1:] if n > octets else lignes

    def lignes(self, nom, octets=4_000_000):
        """Les enregistrements de la fin d'un fichier .jsonl (jamais le fichier entier s'il est gros)."""
        if nom not in self._lignes:
            out = []
            try:
                for ligne in self._fin(nom, octets):
                    try:
                        o = json.loads(ligne)
                        if isinstance(o, dict):
                            out.append(o)
                    except Exception:
                        continue
            except Exception:
                out = None
            self._lignes[nom] = out
        return self._lignes[nom]

    def texte(self, nom="paper_trading.log", octets=3_000_000):
        """Les lignes de la fin d'un journal texte."""
        if nom not in self._texte:
            try:
                self._texte[nom] = self._fin(nom, octets)
            except Exception:
                self._texte[nom] = None
        return self._texte[nom]

    def journal(self, etiquette):
        """Les lignes de la fin de paper_trading.log qui portent une etiquette, par exemple [NEWS]."""
        return [l for l in (self.texte() or []) if etiquette in l]

    # --- portefeuille
    def pf(self):
        d = self.json("paper_trading.json")
        return d if isinstance(d, dict) else None

    def positions(self):
        p = (self.pf() or {}).get("positions") or []
        return list(p.values()) if isinstance(p, dict) else [x for x in p if isinstance(x, dict)]

    def trades(self, archive=True):
        """Trades fermes (anciens d'abord), avec leurs dates en secondes (_o ouverture, _f fermeture)."""
        out = []
        if archive:
            a = self.json("trades_archive.json")
            out += [t for t in ((a or {}).get("trades") or []) if isinstance(t, dict)] if isinstance(a, dict) else []
        out += [t for t in ((self.pf() or {}).get("trades_fermes") or []) if isinstance(t, dict)]
        res = []
        for t in out:
            t = dict(t)
            t["_o"], t["_f"] = temps(t.get("date_ouverture")), temps(t.get("date_fermeture"))
            res.append(t)
        return sorted(res, key=lambda t: t["_f"] or 0)

    def capital(self):
        pf = self.pf()
        if not pf:
            return None
        return num(pf.get("liquidites")) + sum(num(p.get("montant_eur")) for p in self.positions())

    def constante(self, nom, fichier="paper_trading.py"):
        """La valeur d'un reglage ecrit en dur au debut d'un fichier du bot (lu comme du texte)."""
        try:
            with open(self.chemin(fichier), encoding="utf-8", errors="replace") as f:
                x = re.search(r"^%s\s*=\s*([0-9.]+)" % re.escape(nom), f.read(400000), re.M)
            return float(x.group(1)) if x else None
        except Exception:
            return None

    def bougies(self, sym, itv="1h"):
        d = self.json(os.path.join(self.etat, "bougies", f"{sym}_{itv}.json"))
        return d["b"] if isinstance(d, dict) and isinstance(d.get("b"), list) else []

    # --- memoire des veilleurs (dans leur propre dossier)
    def evolution(self, cle, valeur, heures=24):
        """Note la valeur d'un compteur et rend sa variation sur `heures` (None tant qu'il n'y a pas de releve plus ancien)."""
        suivi = self.memo.setdefault("suivi", {}).setdefault(cle, [])
        anciens = [x for x in suivi if x[0] <= self.now - heures * 3600]
        ref = anciens[-1] if anciens else (suivi[0] if suivi and suivi[0][0] <= self.now - 3000 else None)
        if not suivi or self.now - suivi[-1][0] >= 1500:
            suivi.append([round(self.now), valeur])
        del suivi[:-400]
        self.memo["suivi"][cle] = [x for x in suivi if x[0] >= self.now - 8 * 86400]
        return None if ref is None else (valeur - ref[1], self.now - ref[0])

    # --- systeme (lecture seule)
    def _sh(self, *cmd):
        try:
            return subprocess.run(list(cmd), capture_output=True, text=True, timeout=20).stdout
        except Exception:
            return ""

    def _montre(self, noms, proprietes):
        out = {}
        if not noms:
            return out
        for bloc in self._sh("systemctl", "show", *noms, "-p", ",".join(proprietes), "--no-pager").strip().split("\n\n"):
            d = dict(l.split("=", 1) for l in bloc.splitlines() if "=" in l)
            if d.get("Id"):
                out[d["Id"]] = d
        return out

    def systeme(self):
        if self._systeme is None:
            s = {}
            try:
                d = shutil.disk_usage(self.racine)
                s["disque_pct"], s["disque_libre"] = d.used * 100.0 / d.total, d.free
            except Exception:
                pass
            try:
                with open("/proc/meminfo") as f:
                    mem = dict((l.split(":")[0], int(l.split()[1])) for l in f if ":" in l)
                s["mem_total"], s["mem_dispo"] = mem.get("MemTotal", 0) * 1024, mem.get("MemAvailable", 0) * 1024
                with open("/proc/loadavg") as f:
                    s["charge"] = float(f.read().split()[1])
                with open("/proc/uptime") as f:
                    s["allume"] = float(f.read().split()[0])
                s["coeurs"] = os.cpu_count() or 1
            except Exception:
                pass
            s["fuseau"], s["decalage"] = time.tzname[0], -time.timezone
            self._systeme = s
        return self._systeme

    def services(self):
        """Etat des services au nom parlant : {nom: {actif, relances, resultat}}. {} si systemd ne repond pas."""
        if self._services is None:
            noms = re.findall(r"^\s*(\S+\.service)", self._sh("systemctl", "list-units", "--type=service", "--all", "--no-legend", "--plain"), re.M)
            noms = [n for n in noms if re.search(r"agent|trading|chat|dashboard|kraken|journee|watchdog|ollama|guichet|revenus|pont|tabpfn", n)]
            out = {}
            for nom, d in self._montre(noms, ["Id", "ActiveState", "NRestarts", "Result"]).items():
                out[nom] = {"actif": d.get("ActiveState") == "active", "etat": d.get("ActiveState", "?"),
                            "relances": int(d["NRestarts"]) if str(d.get("NRestarts", "")).isdigit() else None, "resultat": d.get("Result", "")}
            self._services = out
        return self._services

    def minuteurs(self):
        """Taches planifiees du dossier : {minuteur: {service, resultat, depuis (s depuis le dernier lancement ou None)}}."""
        if self._minuteurs is None:
            noms = sorted(set(re.findall(r"(\S+\.timer)", self._sh("systemctl", "list-timers", "--all", "--no-legend", "--plain"))))
            noms = [n for n in noms if re.search(r"agent|trading|kraken|journee|tabpfn|revenus|guichet|veil", n)]
            mins = self._montre(noms, ["Id", "Unit", "LastTriggerUSecMonotonic"])
            svcs = self._montre(sorted({d.get("Unit") for d in mins.values() if d.get("Unit")}), ["Id", "Result", "ActiveState"])
            allume = self.systeme().get("allume")
            out = {}
            for nom, d in mins.items():
                mono = num(d.get("LastTriggerUSecMonotonic"), 0.0) / 1e6
                s = svcs.get(d.get("Unit"), {})
                out[nom] = {"service": d.get("Unit"), "resultat": s.get("Result", "?"),
                            "depuis": (allume - mono) if (allume and mono > 0) else None}
            self._minuteurs = out
        return self._minuteurs

    def processus(self):
        """Programmes Python du dossier en marche : [{script, service, depuis}]. [] si /proc ne se lit pas."""
        if self._processus is not None:
            return self._processus
        out = []
        try:
            with open("/proc/stat") as f:
                allumage = next(float(x.split()[1]) for x in f if x.startswith("btime"))
            tic = os.sysconf("SC_CLK_TCK")
            pids = sorted((p for p in os.listdir("/proc") if p.isdigit()), key=int)
        except Exception:
            pids = []
        for pid in pids:
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    args = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
                if not args or "python" not in os.path.basename(args[0]) or int(pid) == os.getpid():
                    continue
                script = next((a for a in args[1:5] if a.endswith(".py")), None)
                if not script:
                    continue
                if not os.path.isabs(script):
                    script = os.path.join(os.readlink(f"/proc/{pid}/cwd"), script)
                script = os.path.realpath(script)
                if not script.startswith(self.racine + os.sep):
                    continue
                unite = ""
                with open(f"/proc/{pid}/cgroup") as f:
                    for ligne in f:
                        dernier = ligne.strip().split(":", 2)[-1].rstrip("/").split("/")[-1]
                        if dernier.endswith(".service") and not dernier.startswith("user@"):
                            unite = dernier
                with open(f"/proc/{pid}/stat") as f:
                    champs = f.read().rsplit(")", 1)[1].split()
                out.append({"script": os.path.relpath(script, self.racine), "service": unite,
                            "depuis": time.time() - (allumage + int(champs[19]) / tic)})
            except Exception:
                continue
        self._processus = out
        return out

    _IMPORT = re.compile(r"^[ \t]*(?:from[ \t]+([A-Za-z_]\w*)|import[ \t]+([A-Za-z_][\w, \t]*))", re.M)

    def modules(self, script):
        """Les fichiers .py du dossier qu'un programme charge (lus comme du texte : rien n'est importe)."""
        if script in self._modules:
            return self._modules[script]
        vus, pile = set(), [script]
        while pile:
            rel = pile.pop()
            if rel in vus:
                continue
            vus.add(rel)
            try:
                with open(self.chemin(rel), encoding="utf-8", errors="replace") as f:
                    code = f.read(2_000_000)
            except Exception:
                continue
            base = os.path.dirname(rel)
            for a, b in self._IMPORT.findall(code):
                for nom in ([a] if a else [x.split()[0] for x in b.split(",") if x.split()]):
                    for cand in (os.path.join(base, nom + ".py"), nom + ".py"):
                        if cand not in vus and os.path.isfile(self.chemin(cand)):
                            pile.append(cand)
                            break
        if os.path.basename(script) == "paper_trading.py":
            try:
                vus |= {os.path.join("plugins", n) for n in os.listdir(self.chemin("plugins")) if n.endswith(".py")}
            except Exception:
                pass
        self._modules[script] = sorted(vus)
        return self._modules[script]

    def env(self):
        """.env : les NOMS des reglages seulement (jamais une valeur), ceux qui sont vides, ceux qui sont en double."""
        chemin = self.chemin(".env")
        try:
            noms, vides, doubles = [], [], []
            with open(chemin, encoding="utf-8", errors="replace") as f:
                for l in f:
                    l = l.strip()
                    if not l or l.startswith("#") or "=" not in l:
                        continue
                    k, v = l.split("=", 1)
                    k = k.replace("export ", "").strip()
                    (doubles if k in noms else noms).append(k)
                    if not v.strip().strip("'\""):
                        vides.append(k)
            return {"noms": noms, "vides": vides, "doubles": sorted(set(doubles)), "mode": os.stat(chemin).st_mode & 0o777, "age": self.age(".env")}
        except Exception:
            return None

    # --- mesures partagees par plusieurs veilleurs
    def refus_juges(self):
        """Refus de l'entonnoir juges par le juge corrige, avec le prix et le score notes au moment du refus."""
        if "refus" not in self._json:
            log = {f"{r.get('couche')}|{r.get('sym')}|{r.get('strategie')}|{r.get('ts')}": r for r in (self.lignes("entonnoir_log.jsonl") or [])}
            out = []
            for e in (self.lignes("entonnoir_eval.jsonl") or []):
                if e.get("juge") != 2 or e.get("resultat") not in ("tp", "sl", "neutre"):
                    continue
                r = log.get(e.get("cle")) or {}
                out.append({"couche": e.get("couche"), "sym": e.get("sym"), "resultat": e["resultat"], "r": num(e.get("r")),
                            "ref": num(e.get("ref"), None), "prix": num(r.get("prix"), None), "score": r.get("score"), "armee": e.get("armee", True)})
            self._json["refus"] = out
        return self._json["refus"]

    def couche(self, nom):
        c = [x for x in self.refus_juges() if x["couche"] == nom]
        return {"n": len(c), "tp": sum(1 for x in c if x["resultat"] == "tp"), "sl": sum(1 for x in c if x["resultat"] == "sl"),
                "r_evite": -sum(x["r"] for x in c)}

    def porte(self):
        """Le bilan de la porte d'entree, recalcule comme porte_entree.bilan_filtres (sans rien ecrire)."""
        if "porte" not in self._json:
            evs = {}
            for e in (self.lignes("porte_entree_eval.jsonl") or []):
                if e.get("resultat") in ("tp", "sl", "neutre") and e.get("cle"):
                    evs[e["cle"]] = e
            filtres = {}
            for e in evs.values():
                for f, v in (e.get("verdicts") or {}).items():
                    st = filtres.setdefault(f, {"n": 0, "tp": 0, "sl": 0, "r": 0.0})
                    if v is False:
                        st["n"] += 1
                        st[e["resultat"]] = st.get(e["resultat"], 0) + 1
                        st["r"] += num(e.get("r"))
            for st in filtres.values():
                st["r_evite"] = -st["r"]
            self._json["porte"] = {"n": len(evs), "filtres": filtres} if evs else None
        return self._json["porte"]


def solde(r_evite):
    """Ce que des refus ont evite (ou manque), en R : 1 R = la somme risquee sur un trade."""
    return f"{r_evite:.1f} R de pertes évitées" if r_evite >= 0 else f"{-r_evite:.1f} R de gains manqués"


def coute(n, r_evite):
    """Vrai si des refus auraient nettement gagne : au moins 30 cas, et plus de 0,15 R manque par refus en moyenne.
    Ce n'est pas une preuve : le test complet est fait par les controleurs de filtres des 1000 agents."""
    return n >= 30 and r_evite < -0.15 * n


def _texte_couche(m, nom, quoi):
    c = m.couche(nom)
    if m.lignes("entonnoir_eval.jsonl") is None:
        return ABSENT, "le journal des refus jugés (entonnoir_eval.jsonl) est introuvable"
    if not c["n"]:
        return RAS, f"aucun refus du filtre « {quoi} » n'a été jugé depuis la correction du juge : rien à mesurer"
    t = f"{c['n']} refus du filtre « {quoi} » jugés : {c['sl']} auraient fini au stop, {c['tp']} à l'objectif ; solde : {solde(c['r_evite'])}"
    if coute(c["n"], c["r_evite"]):
        return VOIR, t + " : ses refus auraient plutôt gagné", "filtres"
    return RAS, t


# =================================================================== SANTE TECHNIQUE
@veilleur(1001, "sante", "Contrôleur de devise", "Le prix noté par le bot et les bougies du juge parlent-ils de la même chose ?")
def v_devise(m):
    cas = [x for x in m.refus_juges() if x["prix"] and x["ref"]]
    if m.lignes("entonnoir_eval.jsonl") is None or m.lignes("entonnoir_log.jsonl") is None:
        return ABSENT, "les journaux de l'entonnoir sont introuvables"
    if len(cas) < 30:
        return RAS, f"seulement {len(cas)} refus jugés récents à comparer : pas assez pour conclure"
    med = mediane([x["prix"] / x["ref"] for x in cas])
    par = {}
    for x in cas:
        par.setdefault(x["sym"], []).append(x["prix"] / x["ref"])
    ecarts = sorted((abs(mediane(v) / med - 1), s) for s, v in par.items() if len(v) >= 5 and abs(mediane(v) / med - 1) > 0.03)
    base = f"sur {len(cas)} refus jugés, le prix noté par le bot vaut {med:.3f} fois celui des bougies du juge (l'écart euro/dollar)"
    if ecarts:
        return VOIR, base + " ; s'en écartent de plus de 3 % : " + liste([f"{s} ({e * 100:.0f} %)" for e, s in reversed(ecarts)])
    return RAS, base + f" ; aucune des {len(par)} cryptos ne s'en écarte de plus de 3 %"


SERVICES_BOT = ("paper_trading.service", "chat_naturel.service", "agents_mille.service", "dashboard.service", "ws_kraken.service", "watchdog.service")


@veilleur(1002, "sante", "Veilleur des services", "Les programmes en marche tournent-ils avec le code qui est sur le disque ?")
def v_services(m):
    procs, svc = m.processus(), m.services()
    if not procs and not svc:
        return ABSENT, "ni la liste des programmes ni l'état des services ne se lisent ici"
    arretes = [s for s in SERVICES_BOT if s in svc and not svc[s]["actif"]]
    vieux = []
    for p in procs:
        debut = m.now - p["depuis"]
        change = [f for f in m.modules(p["script"]) if (os.path.getmtime(m.chemin(f)) if os.path.isfile(m.chemin(f)) else 0) > debut + 5]
        if change:
            vieux.append(f"{p['script']} (lancé il y a {duree(p['depuis'])}, {os.path.basename(change[0])}"
                         + (f" et {len(change) - 1} autre(s) fichier(s)" if len(change) > 1 else "") + " modifié depuis)")
    if arretes:
        return VOIR, "service(s) à l'arrêt : " + liste(arretes) + ((" ; ancien code : " + liste(vieux, 2)) if vieux else "")
    if vieux:
        return VOIR, f"{len(vieux)} programme(s) sur {len(procs)} tournent avec un code plus ancien que le disque : " + liste(vieux, 3), "code_ancien"
    return RAS, f"{len(procs)} programme(s) en marche, tous lancés après la dernière modification de leur code"


@veilleur(1003, "sante", "Gardien des bougies", "Les bougies gardées par les agents sont-elles à jour ?")
def v_bougies(m):
    dossier = os.path.join(m.etat, "bougies")
    try:
        ages = {n: m.now - os.path.getmtime(os.path.join(dossier, n)) for n in os.listdir(dossier) if n.endswith(".json")}
    except Exception:
        return ABSENT, "le dossier des bougies des agents n'existe pas encore (aucun tour fait)"
    heure = {n: a for n, a in ages.items() if n.endswith("_1h.json")}
    if not heure:
        return ABSENT, "aucune série de bougies d'une heure sur le disque"
    vieilles = sorted(n[:-8] for n, a in heure.items() if a > 2.5 * 3600)
    t = f"{len(ages)} séries sur le disque ; bougies d'une heure : la plus ancienne mise à jour date de {duree(max(heure.values()))}"
    if len(vieilles) > max(2, len(heure) // 10):
        return VOIR, t + f" ; {len(vieilles)} cryptos en retard de plus de 2 h 30 : " + liste(vieilles)
    return RAS, t


@veilleur(1004, "sante", "Lecteur du journal d'erreurs", "Quelle erreur de trade coûte le plus, et le journal suit-il les trades ?")
def v_journal_erreurs(m):
    d = m.json("journal_erreurs.json")
    if not isinstance(d, dict):
        return ABSENT, "journal_erreurs.json est introuvable ou illisible"
    classes = sorted(((num(c.get("perte")), k, int(num(c.get("n")))) for k, c in (d.get("classes") or {}).items() if isinstance(c, dict)))
    actives = [k for k, r in (d.get("regles") or {}).items() if isinstance(r, dict) and r.get("active")]
    t = f"{len(d.get('trades') or [])} trades analysés"
    if classes:
        t += f" ; erreur la plus coûteuse : {classes[0][1]} ({classes[0][2]} cas, {eur(classes[0][0])})"
    t += f" ; {len(actives)} règle(s) apprise(s) active(s)" + (f" : {liste(actives, 3)}" if actives else "")
    tr = m.trades(archive=False)
    if tr and tr[-1]["_f"] and m.age("journal_erreurs.json") is not None and (m.now - tr[-1]["_f"]) + 3600 < m.age("journal_erreurs.json"):
        return VOIR, t + f" ; le journal n'a pas été écrit depuis {duree(m.age('journal_erreurs.json'))}, alors qu'un trade s'est fermé après"
    return RAS, t


ETATS = ("paper_trading.json", "registre_strategies.json", "protection_capital.json", "journal_decisions.json", "professeurs_externes.json",
         "professeur_hyperliquid.json", "kraken_paper.json", "kraken_reel_etat.json", "journee/etat.json", "llm_quota.json",
         "strategy_weights.json", "params_tuning.json", "prix_ws.json", "journal_erreurs.json", "plugin_sante.json")


@veilleur(1005, "sante", "Vérificateur des fichiers d'état", "Les fichiers où le bot garde sa mémoire sont-ils tous lisibles ?")
def v_etats(m):
    presents = [n for n in ETATS if m.existe(n)]
    if not presents:
        return ABSENT, "aucun des fichiers d'état du bot n'est dans ce dossier"
    casses = [n for n in presents if m.json(n) is None]
    rep = m.json("stats_reparation.json") or {}
    corrompus = int(num((rep.get("par_type") or {}).get("JSON corrompu")))
    ev = m.evolution("json_corrompu", corrompus) if rep else None
    t = f"{len(presents) - len(casses)} fichiers d'état sur {len(presents)} se lisent"
    if rep:
        t += f" ; le chien de garde a réparé {corrompus} fichier(s) abîmé(s) depuis le début"
        if ev:
            t += f", dont {ev[0]:.0f} sur les dernières {duree(ev[1])}"
    if casses:
        return VOIR, t + " ; illisible(s) en ce moment : " + liste(casses)
    if ev and ev[0] > 0:
        return VOIR, t
    return RAS, t


@veilleur(1006, "sante", "Surveillant du disque et de la mémoire", "Reste-t-il de la place, et un fichier grossit-il sans fin ?")
def v_disque(m):
    s = m.systeme()
    if "disque_pct" not in s:
        return ABSENT, "l'occupation du disque ne se lit pas"
    gros = []
    try:
        for e in os.scandir(m.racine):
            if e.is_file() and e.name.endswith((".jsonl", ".log", ".json")) and e.stat().st_size > 20e6:
                gros.append((e.stat().st_size, e.name))
    except Exception:
        pass
    gros.sort(reverse=True)
    t = f"disque plein à {s['disque_pct']:.0f} % ({s['disque_libre'] / 1e9:.0f} Go libres)"
    if s.get("mem_total"):
        t += f" ; mémoire disponible {s['mem_dispo'] / 1e6:.0f} Mo sur {s['mem_total'] / 1e6:.0f} Mo"
    grossit = []
    for taille, nom in gros[:3]:
        ev = m.evolution("taille:" + nom, taille)
        grossit.append(f"{nom} {taille / 1e6:.0f} Mo" + (f" ({ev[0] / 1e6:+.1f} Mo en {duree(ev[1])})" if ev else ""))
    if grossit:
        t += " ; plus gros fichiers de données : " + ", ".join(grossit)
    serre = s["disque_pct"] >= 85 or (s.get("mem_total") and s["mem_dispo"] < 0.1 * s["mem_total"])
    if serre or (gros and gros[0][0] > 50e6):
        return VOIR, t + ("" if serre else " ; le premier n'est jamais raccourci")
    return RAS, t


@veilleur(1007, "sante", "Inspecteur du chien de garde", "Le chien de garde tourne-t-il, et que répare-t-il ?")
def v_watchdog(m):
    rep, svc = m.json("stats_reparation.json"), m.services().get("watchdog.service")
    if not isinstance(rep, dict) and svc is None:
        return ABSENT, "ni le service du chien de garde ni son compteur de réparations ne se trouvent ici"
    t = ("service " + ("en marche" if svc["actif"] else "À L'ARRÊT")) if svc else "état du service illisible"
    pire = None
    if isinstance(rep, dict):
        t += f" ; {int(num(rep.get('total_reparations')))} réparations depuis le début"
        morceaux = []
        for k, v in sorted((rep.get("par_type") or {}).items(), key=lambda kv: -num(kv[1])):
            ev = m.evolution("reparation:" + k, num(v))
            morceaux.append(f"{k} {int(num(v))}" + (f" (+{ev[0]:.0f} en {duree(ev[1])})" if ev and ev[0] > 0 else ""))
            if ev and ev[0] > 0 and (pire is None or ev[0] > pire[0]):
                pire = (ev[0], k)
        t += " : " + ", ".join(morceaux[:4])
    if (svc and not svc["actif"]) or (pire and (pire[1] == "Service crash" or pire[0] >= 10)):
        return VOIR, t
    return RAS, t


@veilleur(1008, "sante", "Contrôleur des sources de prix", "Le bot reçoit-il bien le prix de toutes ses cryptos ?")
def v_sources_prix(m):
    if m.texte() is None:
        return ABSENT, "paper_trading.log est introuvable"
    releves = [(int(a), int(b)) for a, b in re.findall(r"\[KUCOIN-BATCH\] (\d+)/(\d+)", "\n".join(m.journal("[KUCOIN-BATCH]")))]
    replis = sum(1 for l in m.journal("[KUCOIN-BATCH]") if "fallback" in l)
    if not releves and not replis:
        return RAS, "aucun relevé de prix dans la fin du journal du bot : rien à mesurer"
    t = f"{len(releves)} relevés de prix dans la fin du journal"
    if releves:
        a, b = releves[-1]
        t += f" ; au dernier, {a} cryptos sur {b} ont eu leur prix ; au pire {min(x[0] for x in releves)} sur {b}"
    if replis:
        t += f" ; {replis} relevé(s) vide(s), passés par la source de secours"
    if (releves and releves[-1][0] < 0.9 * releves[-1][1]) or replis > max(2, len(releves) // 10):
        return VOIR, t
    return RAS, t


@veilleur(1009, "sante", "Gardien du flux Kraken", "Le fil de prix en direct de Kraken est-il vivant ?")
def v_flux_kraken(m):
    d = m.json("prix_ws.json")
    if not isinstance(d, dict):
        return ABSENT, "prix_ws.json est introuvable : le fil de prix en direct n'écrit rien ici"
    age = m.age("prix_ws.json")
    svc = m.services().get("ws_kraken.service")
    t = f"{len(d.get('prix') or {})} prix en direct, dernier reçu il y a {duree(age)}" + (f" ; service {'en marche' if svc['actif'] else 'À L ARRÊT'}" if svc else "")
    return (VOIR if (age or 0) > 600 or (svc and not svc["actif"]) else RAS), t


@veilleur(1010, "sante", "Gardien des sauvegardes", "Existe-t-il une copie récente du portefeuille ?")
def v_sauvegardes(m):
    copies, total = [], 0
    for dossier in ("sauvegardes", "archives"):
        for base, _, fichiers in os.walk(m.chemin(dossier)):
            for f in fichiers:
                total += 1
                if f.startswith("paper_trading") and f.endswith(".json"):
                    copies.append((os.path.getmtime(os.path.join(base, f)), os.path.relpath(os.path.join(base, f), m.racine)))
    if not total:
        return ABSENT, "aucun dossier de sauvegarde (sauvegardes/, archives/) dans ce dossier"
    base = m.age("agent_ia.sqlite")
    t = f"{total} fichiers gardés de côté"
    t += f" ; la base agent_ia.sqlite (copie des trades) date de {duree(base)}" if base is not None else ""
    if not copies:
        return VOIR, t + " ; aucune copie de paper_trading.json"
    quand, ou = max(copies)
    t += f" ; dernière copie de paper_trading.json : {ou}, il y a {duree(m.now - quand)}"
    return (VOIR if m.now - quand > 7 * 86400 else RAS), t


@veilleur(1011, "sante", "Vérificateur du fichier de réglages", "Le fichier .env est-il propre (sans doublon, sans ligne vide, bien fermé) ?")
def v_env(m):
    e = m.env()
    if not e:
        return ABSENT, ".env est introuvable ou illisible"
    t = f"{len(e['noms'])} réglages (noms lus, jamais les valeurs), modifié il y a {duree(e['age'])}, droits {e['mode']:o}"
    soucis = []
    if e["doubles"]:
        soucis.append("en double : " + liste(e["doubles"]))
    if e["vides"]:
        soucis.append("vides : " + liste(e["vides"]))
    if e["mode"] & 0o044:
        soucis.append("le fichier est lisible par les autres comptes du serveur")
    return (VOIR, t + " ; " + " ; ".join(soucis)) if soucis else (RAS, t + " ; ni doublon ni ligne vide")


MARQUES = (("entonnoir.py", '"juge": 2', "juge des refus corrigé"), ("professeurs_externes.py", "stats_juge2", "jugement des professeurs corrigé"),
           ("plugins/plafond_creux.py", "COUCHE", "plafond d'achats de creux"), ("agents_mille_metiers.py", "JUGE_MIN", "agents : anciens jugements ignorés"))


@veilleur(1012, "sante", "Registre des installations", "Les correctifs posés depuis le 6/12 sont-ils toujours en place ?")
def v_installations(m):
    la, manque = [], []
    for fichier, marque, quoi in MARQUES:
        try:
            with open(m.chemin(fichier), encoding="utf-8", errors="replace") as f:
                (la if marque in f.read() else manque).append(quoi)
        except Exception:
            manque.append(quoi)
    if not la and not m.existe("paper_trading.py"):
        return ABSENT, "ce dossier ne contient pas le code du bot"
    fiche = m.json(os.path.join(m.etat, "installation", "fiche.json")) or {}
    restes = []
    try:
        restes = [n for n in os.listdir(m.chemin("plugins")) if n.endswith((".avant", ".tmp", ".essai"))]
    except Exception:
        pass
    t = f"{len(la)} correctifs sur {len(MARQUES)} en place"
    if fiche.get("version"):
        t += f" ; agents installés à la version {str(fiche['version'])[:7]} le {str(fiche.get('date', '?'))[:10]}"
    if restes:
        t += f" ; {len(restes)} fichier(s) de côté dans plugins/ ({liste(restes, 2)})"
    return (VOIR, t + " ; absent(s) : " + liste(manque)) if manque else (RAS, t)


@veilleur(1013, "sante", "Horloger", "L'heure du serveur est-elle la bonne, et le bot bat-il encore ?")
def v_horloge(m):
    pf, s = m.pf(), m.systeme()
    if not pf:
        return ABSENT, "paper_trading.json est introuvable ou illisible"
    tic = temps(pf.get("dernier_tick"))
    futur = sum(1 for r in (m.lignes("entonnoir_log.jsonl") or [])[-2000:] if (temps(r.get("ts")) or 0) > m.now + 600)
    t = f"horloge du serveur en {s.get('fuseau', '?')}"
    t += f" ; dernier battement du bot il y a {duree(m.now - tic)}" if tic else " ; le bot n'a noté aucun battement"
    soucis = []
    if s.get("decalage"):
        soucis.append("le serveur n'est plus à l'heure UTC : les dates du bot et celles des veilleurs se décalent")
    if tic is None or m.now - tic > 1500:
        soucis.append("le bot n'a pas battu depuis plus de 25 min")
    if futur:
        soucis.append(f"{futur} refus portent une date dans le futur")
    return (VOIR, t + " ; " + " ; ".join(soucis)) if soucis else (RAS, t)


@veilleur(1014, "sante", "Veilleur des alertes Telegram", "Les messages Telegram peuvent-ils partir et arriver ?")
def v_telegram(m):
    e = m.env()
    if not e:
        return ABSENT, ".env est introuvable : impossible de savoir si Telegram est réglé"
    cles = [k for k in e["noms"] if k.startswith("TELEGRAM")]
    manque = [k for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") if k not in e["noms"] or k in e["vides"]]
    recu = m.age("chat_update_id.txt")
    alerte = temps((m.json("protection_capital.json") or {}).get("last_alert"))
    t = f"{len(cles)} réglage(s) Telegram dans .env"
    t += f" ; dernier message reçu par le chat il y a {duree(recu)}" if recu is not None else ""
    t += f" ; dernière alerte de protection du capital il y a {duree(m.now - alerte)}" if alerte else ""
    t += " ; compte rendu des agents par Telegram : " + ("activé" if os.environ.get("AGENTS_TELEGRAM") == "1" else "coupé")
    return (VOIR, t + " ; absent ou vide : " + liste(manque)) if manque else (RAS, t)


# =================================================================== ENTREES
@veilleur(1015, "entrees", "Arbitre des filtres", "Parmi les filtres de la porte, lesquels protègent et lesquels coûtent ?")
def v_arbitre(m):
    p = m.porte()
    if not p:
        return ABSENT, "le bilan de la porte (porte_entree_eval.jsonl) est introuvable ou vide"
    f = {k: v for k, v in p["filtres"].items() if v["n"] >= 10}
    utiles = sorted(((v["r_evite"], k) for k, v in f.items() if v["r_evite"] > 0), reverse=True)
    revoir = sorted((v["r_evite"], k, v["n"]) for k, v in f.items() if coute(v["n"], v["r_evite"]))
    t = f"{p['n']} passages à la porte jugés ; {len(utiles)} filtre(s) sur {len(f)} ont évité plus qu'ils n'ont coûté"
    t += f" (le premier : {utiles[0][1]}, {solde(utiles[0][0])})" if utiles else ""
    if revoir:
        t += " ; ont refusé des entrées qui auraient plutôt gagné : " + liste([f"{k} ({solde(r)} sur {n} refus)" for r, k, n in revoir])
        return VOIR, t, "filtres"
    return RAS, t + " ; aucun ne refuse nettement des entrées gagnantes"


@veilleur(1016, "entrees", "Chasseur de refus en double", "Le même refus est-il compté plusieurs fois ?")
def v_doublons(m):
    log = m.lignes("entonnoir_log.jsonl")
    if log is None:
        return ABSENT, "entonnoir_log.jsonl est introuvable"
    jour_ = [r for r in log if (temps(r.get("ts")) or 0) >= m.now - 86400]
    if len(jour_) < 20:
        return RAS, f"{len(jour_)} refus en 24 h : trop peu pour mesurer les répétitions"
    signaux = {(r.get("sym"), r.get("strategie")) for r in jour_}
    fois = len(jour_) / max(1, len(signaux))
    t = f"en 24 h, {len(jour_)} refus écrits pour {len(signaux)} signaux différents (crypto et stratégie) : chaque signal est refusé {fois:.0f} fois en moyenne"
    if fois >= 10:
        return VOIR, t + " ; la mesure des filtres pèse donc surtout quelques signaux répétés"
    return RAS, t


@veilleur(1017, "entrees", "Examinateur du filtre support et résistance", "Le filtre « trop près d'une résistance » refuse-t-il à raison ?")
def v_resistance(m):
    return _texte_couche(m, "resistance", "trop près d'une résistance")


@veilleur(1018, "entrees", "Examinateur du filtre « attendre un repli »", "Le filtre de repli a-t-il les données pour travailler ?")
def v_repli(m):
    if m.texte() is None:
        return ABSENT, "paper_trading.log est introuvable"
    l = m.journal("[PULLBACK]")
    if not l:
        return RAS, "aucun signal n'est arrivé jusqu'à ce filtre dans la fin du journal : rien à mesurer"
    aveugle, moins, plus = (sum(1 for x in l if k in x) for k in ("indisponibles", "-1 score", "+1 score"))
    t = f"{len(l)} passages : {moins} notes baissées (prix trop haut), {plus} notes relevées (bon point d'entrée), {aveugle} sans données d'une heure"
    return (VOIR if aveugle > len(l) / 2 else RAS), t


def _derniere_ouverture(m):
    dates = [t["_o"] for t in m.trades(archive=False) if t["_o"]] + [temps(p.get("date_ouverture")) or 0 for p in m.positions()]
    return max(dates) if dates else None


@veilleur(1019, "entrees", "Compteur des jours sans trade", "Depuis quand le bot n'a-t-il rien ouvert, et qui le retient ?")
def v_sans_trade(m):
    if not m.pf():
        return ABSENT, "paper_trading.json est introuvable ou illisible"
    quand = _derniere_ouverture(m)
    if not quand:
        return RAS, "aucun trade dans le portefeuille pour l'instant"
    porte = (m.lignes("porte_entree_log.jsonl") or [])[-200:]
    t = f"dernière ouverture il y a {duree(m.now - quand)} (le {jour(quand)})"
    if porte:
        refus = [r for r in porte if not r.get("ok")]
        t += f" ; la porte a refusé {len(refus)} des {len(porte)} derniers candidats"
        if refus:
            t += " ; dernière raison : « " + str(refus[-1].get("raison", "?"))[:70] + " »"
    return (VOIR, t, "aucun_trade") if m.now - quand > 2 * 86400 else (RAS, t)


@veilleur(1020, "entrees", "Compteur de l'argent dormant", "Quelle part du capital ne travaille pas ?")
def v_dormant(m):
    pf, cap = m.pf(), m.capital()
    if not pf or not cap:
        return ABSENT, "paper_trading.json est introuvable ou illisible"
    part = num(pf.get("liquidites")) / cap * 100
    quand = _derniere_ouverture(m)
    t = f"{part:.0f} % du capital est en liquidités ({eur(num(pf.get('liquidites')), False)} sur {eur(cap, False)}), {len(m.positions())} position(s) ouverte(s)"
    if part >= 95 and quand and m.now - quand > 2 * 86400:
        return VOIR, t + f" ; c'est le cas depuis {duree(m.now - quand)}", "aucun_trade"
    return RAS, t


@veilleur(1021, "entrees", "Gardien du plancher de 200 €", "Les liquidités restent-elles au-dessus des 200 € demandés ?")
def v_plancher(m):
    pf = m.pf()
    if not pf:
        return ABSENT, "paper_trading.json est introuvable ou illisible"
    plancher = m.constante("LIQUIDITE_MIN") or 200.0
    liq = num(pf.get("liquidites"))
    t = f"liquidités {eur(liq, False)} pour un plancher réglé à {plancher:.0f} € : {eur(liq - plancher, False)} peuvent encore être placés"
    if liq < plancher:
        return VOIR, f"liquidités {eur(liq, False)} : SOUS le plancher de {plancher:.0f} €"
    return (VOIR, t + " ; le plancher écrit dans le code n'est plus 200 €") if abs(plancher - 200) > 0.5 else (RAS, t)


@veilleur(1022, "entrees", "Mesureur de la taille des positions", "Les mises sont-elles à la mesure du capital disponible ?")
def v_tailles(m):
    cap = m.capital()
    mises = [num(t.get("montant_eur")) for t in m.trades(archive=False) if "_PARTIAL" not in str(t.get("source", "")) and num(t.get("montant_eur")) > 0][-30:]
    if not cap:
        return ABSENT, "paper_trading.json est introuvable ou illisible"
    if len(mises) < 5:
        return RAS, f"{len(mises)} trade(s) seulement : trop peu pour parler des mises"
    med, maxi = mediane(mises), m.constante("MAX_POSITIONS")
    plancher = m.constante("LIQUIDITE_MIN") or 200.0
    t = f"sur les {len(mises)} derniers trades, mise médiane {eur(med, False)} ({med / cap * 100:.1f} % du capital), de {min(mises):.0f} à {max(mises):.0f} €"
    if max(mises) > 0.25 * cap:
        return VOIR, t + " ; une mise a dépassé le quart du capital"
    if maxi and maxi * med < 0.5 * (cap - plancher):
        return VOIR, t + f" ; même avec {maxi:.0f} positions ouvertes, cela ne placerait que {maxi * med:.0f} € sur les {cap - plancher:.0f} € disponibles au-dessus du plancher", "argent"
    return RAS, t


@veilleur(1023, "entrees", "Gardien de la règle « pas de Binance »", "Le bot parle-t-il encore à Binance ?")
def v_binance(m):
    if not m.existe("paper_trading.py"):
        return ABSENT, "le code du bot (paper_trading.py) n'est pas dans ce dossier"
    adresses = []
    for f in m.modules("paper_trading.py"):
        try:
            with open(m.chemin(f), encoding="utf-8", errors="replace") as fh:
                n = sum(1 for l in fh if re.search(r"binance\.(com|vision|us)", l, re.I) and not l.lstrip().startswith("#"))
            if n:
                adresses.append(f"{f} ({n})")
        except Exception:
            continue
    lignes = [l for l in (m.texte() or []) if re.search(r"binance", l, re.I) and "[NEWS]" not in l and not re.search(r"binance coin|bnb", l, re.I)]
    t = f"{len(m.modules('paper_trading.py'))} fichiers chargés par le bot relus"
    if adresses:
        return VOIR, t + " ; une adresse de Binance est encore écrite dans : " + liste(adresses) + " (écrite ne veut pas dire appelée : à vérifier)"
    if lignes:
        return VOIR, t + f", aucune adresse de Binance ; mais {len(lignes)} ligne(s) du journal en parlent, par exemple : « {propre(lignes[-1].strip())[:90]} »"
    return RAS, t + " : aucune adresse de Binance, et le journal n'en parle pas (hors actualités et nom du BNB)"


@veilleur(1024, "entrees", "Guetteur des étoiles filantes", "Le scanner trouve-t-il des étoiles filantes, et fonctionne-t-il ?")
def v_etoiles(m):
    d = m.json("scanner_etoiles_cache.json")
    if not isinstance(d, dict):
        return ABSENT, "scanner_etoiles_cache.json est introuvable : le scanner n'a rien écrit ici"
    n = len(d.get("etoiles") or [])
    if n:
        m.memo["derniere_etoile"] = m.now
    vue = m.memo.get("derniere_etoile")
    erreurs = sum(1 for l in m.journal("[SCANNER]") if "Erreur" in l or "bloque" in l)
    age = m.age("scanner_etoiles_cache.json")
    t = f"{n} étoile(s) au dernier balayage, il y a {duree(age)}"
    t += f" ; la dernière vue par ce veilleur remonte à {duree(m.now - vue)}" if vue and not n else ""
    t += f" ; {erreurs} ligne(s) d'erreur ou de blocage du scanner dans la fin du journal" if erreurs else ""
    return (VOIR if erreurs > 5 or (age or 0) > 3 * 3600 else RAS), t


def _intel(m):
    x = [re.search(r"Fear&Greed: (\S+) \(([^)]*)\) \| Regime: (.+)", l) for l in m.journal("[INTEL] Fear&Greed")]
    return [(g.group(1), g.group(2).strip(), g.group(3).strip()) for g in x if g]


@veilleur(1025, "entrees", "Lecteur du régime de marché", "Quel régime le bot voit-il, et change-t-il souvent ?")
def v_regime(m):
    if m.texte() is None:
        return ABSENT, "paper_trading.log est introuvable"
    releves = _intel(m)
    p = m.porte()
    if not releves:
        return VOIR, "le bot n'écrit plus son régime de marché dans la fin du journal (aucune ligne « Regime »)"
    regimes = [r[2] for r in releves]
    bascules = sum(1 for a, b in zip(regimes, regimes[1:]) if a != b)
    t = f"régime vu par le bot : {regimes[-1]} ; {bascules} changement(s) sur {len(regimes)} relevés"
    if p and "regime" in p["filtres"]:
        f = p["filtres"]["regime"]
        t += f" ; le filtre de régime de la porte a refusé {f['n']} fois ({solde(f['r_evite'])})"
    return (VOIR if bascules > len(regimes) / 3 and len(regimes) >= 12 else RAS), t


@veilleur(1026, "entrees", "Juge du score", "Un score élevé annonce-t-il un meilleur résultat ?")
def v_score(m):
    cas = [(num(x["score"]), x["r"]) for x in m.refus_juges() if isinstance(x["score"], (int, float))]
    if m.lignes("entonnoir_eval.jsonl") is None:
        return ABSENT, "les journaux de l'entonnoir sont introuvables"
    if len(cas) < 100:
        return RAS, f"{len(cas)} refus jugés portent un score : trop peu pour comparer les scores hauts et bas"
    med = mediane([c[0] for c in cas])
    haut, bas = [r for s, r in cas if s > med], [r for s, r in cas if s <= med]
    if len(haut) < 30 or len(bas) < 30:
        return RAS, f"presque tous les refus ont le même score ({med:.0f}) : rien à comparer"
    mh, mb = sum(haut) / len(haut), sum(bas) / len(bas)
    t = f"refus au score au-dessus de {med:.0f} : {mh:+.2f} R en moyenne ({len(haut)} cas) ; score de {med:.0f} ou moins : {mb:+.2f} R ({len(bas)} cas)"
    return (VOIR, t + " ; le score élevé fait moins bien que le score bas") if mh < mb - 0.1 else (RAS, t)


@veilleur(1027, "entrees", "Greffier du consensus des IA", "Les modèles d'IA consultés répondent-ils ?")
def v_consensus(m):
    if m.texte() is None:
        return ABSENT, "paper_trading.log est introuvable"
    l = m.journal("[AGENTS]") + m.journal("[ROUTER]")
    if not l:
        return RAS, "aucune consultation des IA dans la fin du journal : rien à mesurer"
    echecs = sum(1 for x in l if "echec" in x or "timeout" in x)
    tous = sum(1 for x in l if "Tous les mod" in x)
    filtres = sum(int(g) for g in re.findall(r"\[AGENTS\] (\d+) signal", "\n".join(l)))
    tours = sum(1 for x in l if "[ROUTER]" in x)
    t = f"{tours} consultation(s) des IA ; {filtres} signal(aux) écarté(s) par leur avis ; {echecs} réponse(s) manquée(s)"
    if tous:
        return VOIR, t + f" ; {tous} fois, aucun modèle n'a répondu"
    return (VOIR if echecs > max(3, tours) else RAS), t


@veilleur(1028, "entrees", "Lecteur du calendrier économique", "Le filtre des annonces économiques fonctionne-t-il ?")
def v_macro(m):
    if m.texte() is None and m.lignes("entonnoir_eval.jsonl") is None:
        return ABSENT, "ni le journal du bot ni celui de l'entonnoir ne sont ici"
    erreurs = [l for l in (m.texte() or []) if "[MACRO GATE erreur" in l]
    bloques = len(m.journal("[MACRO GATE]"))
    c = m.couche("macro_gate")
    t = f"{bloques} entrée(s) retenue(s) pour cause d'annonce économique dans la fin du journal ; {c['n']} refus jugés ({solde(c['r_evite'])})"
    if erreurs:
        return VOIR, t + f" ; {len(erreurs)} panne(s) du calendrier (le bot laisse alors passer) : « {propre(erreurs[-1].strip())[:80]} »"
    return RAS, t


def _rendements(b, depuis):
    return {x[0]: x[4] / y[4] - 1 for y, x in zip(b, b[1:]) if x[0] >= depuis and y[4]}


@veilleur(1029, "entrees", "Mesureur de corrélation", "Les cryptos du bot bougent-elles toutes ensemble ?")
def v_correlation(m):
    syms = [str(p.get("symbole")) for p in m.positions()]
    if len(syms) < 2:
        syms = sorted((m.json("prix_ws.json") or {}).get("prix") or [])[:12]
    series = {s: _rendements(m.bougies(s), m.now - 7 * 86400) for s in syms}
    series = {s: r for s, r in series.items() if len(r) >= 48}
    if len(series) < 2:
        return ABSENT, "pas assez de bougies d'une heure gardées par les agents pour comparer les cryptos"
    cors, noms = [], sorted(series)
    for i, a in enumerate(noms):
        for b in noms[i + 1:]:
            t_ = sorted(set(series[a]) & set(series[b]))
            if len(t_) >= 48:
                try:
                    cors.append(statistics.correlation([series[a][k] for k in t_], [series[b][k] for k in t_]))
                except Exception:
                    continue
    if not cors:
        return ABSENT, "les bougies des cryptos ne se recouvrent pas assez pour être comparées"
    moy = sum(cors) / len(cors)
    quoi = "positions ouvertes" if len(m.positions()) >= 2 else "cryptos suivies en direct"
    t = f"sur 7 jours, les {len(series)} {quoi} bougent ensemble à {moy:.2f} en moyenne (1 = exactement pareil)"
    if moy >= 0.75 and len(m.positions()) >= 2:
        return VOIR, t + " : plusieurs positions reviennent presque à un seul pari"
    return RAS, t


# =================================================================== SORTIES
def _classe_sortie(raison):
    r = str(raison or "").upper()
    if "RESIST" in r:
        return "résistance"
    if r.startswith(("TP", "TAKE")) or "OBJECTIF" in r:
        return "objectif"
    if r.startswith(("SL", "STOP")) or "STOP" in r:
        return "stop"
    if "TEMPS" in r or "BARRIERE" in r or "TIME" in r:
        return "temps"
    return (re.split(r"[ (:\-]", r.strip() or "?")[0] or "?").lower()


@veilleur(1030, "sorties", "Compteur des sorties", "Par où sortent les trades, et qu'est-ce que chaque sortie rapporte ?")
def v_sorties(m):
    tr = [t for t in m.trades() if "_PARTIAL" not in str(t.get("source", ""))][-100:]
    if not m.pf():
        return ABSENT, "paper_trading.json est introuvable ou illisible"
    if len(tr) < 10:
        return RAS, f"{len(tr)} trade(s) fermé(s) : trop peu pour parler des sorties"
    par = {}
    for t in tr:
        c = par.setdefault(_classe_sortie(t.get("raison")), [0, 0.0])
        c[0] += 1
        c[1] += num(t.get("gain_eur"))
    ordre = sorted(par.items(), key=lambda kv: -kv[1][0])
    t = f"sur les {len(tr)} derniers trades : " + ", ".join(f"{k} {v[0]} ({eur(v[1])})" for k, v in ordre[:5])
    stops = par.get("stop", [0, 0.0])[0]
    if stops > 0.6 * len(tr):
        return VOIR, t + f" ; {stops * 100 // len(tr)} % des trades finissent au stop", "stops"
    return RAS, t


@veilleur(1031, "sorties", "Mesureur du glissement", "Quel écart entre le prix du bot et le prix auquel Kraken aurait vendu ou acheté ?")
def v_glissement(m):
    d = m.json("kraken_paper.json")
    if not isinstance(d, dict):
        return ABSENT, "kraken_paper.json est introuvable : le portefeuille Kraken virtuel n'écrit rien ici"
    cas = [(num(x.get("prix_entree")) / num(x.get("prix_bot")) - 1) * 100 for x in (d.get("trades_fermes") or []) + (d.get("positions") or [])
           if isinstance(x, dict) and num(x.get("prix_bot")) > 0 and num(x.get("prix_entree")) > 0]
    if len(cas) < 5:
        return RAS, f"{len(cas)} achat(s) comparables : trop peu pour mesurer le glissement"
    moy, med = sum(cas) / len(cas), mediane(cas)
    t = f"sur {len(cas)} achats, Kraken aurait fait payer {moy:+.2f} % de plus que le prix du bot en moyenne (médiane {med:+.2f} %)"
    return (VOIR if abs(med) > 0.5 else RAS), t


@veilleur(1032, "sorties", "Sentinelle des chutes brutales", "Le marché a-t-il chuté d'un coup, et le coupe-circuit a-t-il réagi ?")
def v_flash(m):
    b = [x for x in m.bougies("BTCUSDT") if x[0] >= m.now - 86400]
    flash = len(m.journal("[FLASH]"))
    if len(b) < 6 and m.texte() is None:
        return ABSENT, "ni bougies du bitcoin ni journal du bot pour juger"
    t = f"{flash} ligne(s) du coupe-circuit dans la fin du journal"
    pire = None
    if len(b) >= 6:
        pire = min((x[4] / x[1] - 1) * 100 for x in b if x[1])
        t += f" ; pire heure du bitcoin sur 24 h : {pire:+.1f} %"
    if not m.existe("flash_crash_state.json"):
        t += " ; le coupe-circuit ne tient pas de fichier d'état ici"
    # les lignes du journal ne portent pas de date : seule la chute mesuree sur les bougies fait lever la main
    return (VOIR if pire is not None and pire <= -3 else RAS), t


def _creux(m):
    """Plus grand recul du capital (en %) depuis la remise a zero, d'apres les trades fermes."""
    depart = num((m.pf() or {}).get("capital_initial"), 1000.0) or 1000.0
    cap, pic, creux = depart, depart, 0.0
    for t in m.trades(archive=False):
        cap += num(t.get("gain_eur"))
        pic = max(pic, cap)
        creux = max(creux, (pic - cap) / pic * 100)
    return creux


@veilleur(1033, "sorties", "Inspecteur de la protection du capital", "Le bot est-il en pause forcée, ou près de l'être ?")
def v_protection(m):
    d, cap = m.json("protection_capital.json"), m.capital()
    if not isinstance(d, dict):
        return ABSENT, "protection_capital.json est introuvable"
    pic = max(num(d.get("peak")), num((m.pf() or {}).get("pic_capital")))
    recul = (pic - cap) / pic * 100 if pic and cap else 0.0
    pertes = int(num(d.get("consecutive_losses")))
    t = f"capital {eur(cap or 0, False)} pour un sommet de {eur(pic, False)} : recul de {recul:.1f} % (pause à 12 %) ; {pertes} perte(s) de suite (pause à 5)"
    if d.get("paused"):
        return VOIR, "le bot est EN PAUSE forcée (" + propre(d.get("raison") or "raison non notée")[:80] + ") ; " + t
    return (VOIR if recul >= 8 or pertes >= 4 else RAS), t


@veilleur(1034, "sorties", "Chercheur de positions oubliées", "Une position traîne-t-elle quelque part sans que personne ne la suive ?")
def v_oubliees(m):
    if not m.pf():
        return ABSENT, "paper_trading.json est introuvable ou illisible"
    trouve = []
    vieilles = [p for p in m.positions() if temps(p.get("date_ouverture")) and m.now - temps(p["date_ouverture"]) > 72 * 3600]
    if vieilles:
        trouve.append(f"{len(vieilles)} position(s) du bot ouverte(s) depuis plus de 3 jours ({liste([p.get('symbole') for p in vieilles], 3)})")
    kp = m.json("kraken_paper.json")
    if isinstance(kp, dict):
        ici = {p.get("symbole") for p in m.positions()}
        orphelines = [p for p in (kp.get("positions") or []) if isinstance(p, dict) and p.get("symbole") not in ici]
        if orphelines:
            dates = [temps(str(p.get("id", "")).split("|")[0]) or temps(p.get("date_ouverture")) for p in orphelines]
            dates = [d for d in dates if d]
            trouve.append(f"{len(orphelines)} position(s) restent ouvertes dans le portefeuille Kraken virtuel alors que le bot ne les a plus"
                          + (f" (la plus ancienne date du {jour(min(dates))})" if dates else ""))
    je = m.json("journee/etat.json")
    if isinstance(je, dict):
        tard = [k for k, p in (je.get("positions") or {}).items() if isinstance(p, dict) and temps(p.get("t")) and m.now - temps(p["t"]) > 86400]
        if tard:
            trouve.append(f"{len(tard)} position(s) du mode journée ouverte(s) depuis plus d'un jour")
    if trouve:
        return VOIR, " ; ".join(trouve)
    return RAS, f"{len(m.positions())} position(s) au bot, aucune de plus de 3 jours ; rien ne traîne dans les portefeuilles virtuels"


# =================================================================== IA ET APPRENTISSAGE
def _bilan_votes(st):
    st = st if isinstance(st, dict) else {}
    return int(num(st.get("n"))), int(num(st.get("tp"))), int(num(st.get("sl")))


@veilleur(1035, "ia", "Suiveur des professeurs externes", "Les professeurs externes votent-ils encore, et avec quel résultat ?")
def v_profs(m):
    d = m.json("professeurs_externes.json")
    if not isinstance(d, dict):
        return ABSENT, "professeurs_externes.json est introuvable"
    votes = [v for v in (d.get("votes") or []) if isinstance(v, dict)]
    n, tp, sl = _bilan_votes(d.get("stats_juge2") or d.get("stats"))
    dernier = max([temps(v.get("ts")) or 0 for v in votes] or [0])
    t = f"{len(votes)} vote(s) gardé(s), {n} jugé(s) : {tp} à l'objectif, {sl} au stop"
    t += f" ; dernier vote il y a {duree(m.now - dernier)}" if dernier else " ; aucun vote daté"
    return (VOIR if not dernier or m.now - dernier > 3 * 86400 else RAS), t


@veilleur(1036, "ia", "Suiveur du professeur Hyperliquid", "Le professeur Hyperliquid est-il à jour, et ses avis se vérifient-ils ?")
def v_hyperliquid(m):
    d = m.json("professeur_hyperliquid.json")
    if not isinstance(d, dict):
        return ABSENT, "professeur_hyperliquid.json est introuvable"
    n, tp, sl = _bilan_votes(d.get("stats"))
    moment = [v for v in (d.get("votes_du_moment") or []) if isinstance(v, dict)]
    ventes, achats = sum(1 for v in moment if v.get("sens") == "vente"), sum(1 for v in moment if v.get("sens") == "achat")
    age = m.age("professeur_hyperliquid.json")
    cumul = num((d.get("stats") or {}).get("rendement_cumule"))
    t = f"mis à jour il y a {duree(age)} ; en ce moment {ventes} avis de vente et {achats} d'achat ; {n} avis jugés : {tp} à l'objectif, {sl} au stop, rendement cumulé {cumul:+.1f} %"
    if (age or 0) > 2 * 3600:
        return VOIR, t + " ; le fichier n'est plus rafraîchi"
    if n >= 100 and cumul < 0:
        return VOIR, t + " : suivre ses avis aurait perdu"
    return RAS, t


@veilleur(1037, "ia", "Suiveur du professeur TabPFN", "Le professeur TabPFN tourne-t-il chaque jour sans erreur ?")
def v_tabpfn(m):
    d = m.json("professeur_tabpfn.json")
    if not isinstance(d, dict):
        return ABSENT, "professeur_tabpfn.json est introuvable"
    age = m.now - (temps(d.get("date")) or (m.now - (m.age("professeur_tabpfn.json") or 0)))
    t = f"dernier passage il y a {duree(age)} : {int(num(d.get('candidats_juges')))} candidats jugés, {int(num((d.get('bilan') or {}).get('notes')))} notes ; son avis : « {propre(d.get('verdict') or '?')[:70]} »"
    if d.get("erreur"):
        return VOIR, t + " ; erreur notée : " + propre(d["erreur"])[:80]
    return (VOIR if age > 30 * 3600 else RAS), t


@veilleur(1038, "ia", "Suiveur du professeur virtuel", "Le professeur virtuel apprend-il encore de chaque trade ?")
def v_prof_virtuel(m):
    d = m.json("professeur_stats.json")
    if not isinstance(d, dict):
        return ABSENT, "professeur_stats.json est introuvable"
    age, tr = m.age("professeur_stats.json"), m.trades(archive=False)
    pires = sorted(((num(s.get("pnl")), k) for k, s in (d.get("par_strategie") or {}).items() if isinstance(s, dict)))
    t = f"{int(num(d.get('trades_total')))} trades appris, {int(num(d.get('gagnants')))} gagnants, résultat {eur(num(d.get('pnl_total')))}"
    t += f" ; stratégie la plus perdante : {pires[0][1]} ({eur(pires[0][0])})" if pires else ""
    if tr and tr[-1]["_f"] and age is not None and age > (m.now - tr[-1]["_f"]) + 3600:
        return VOIR, t + f" ; ses notes datent de {duree(age)}, alors qu'un trade s'est fermé il y a {duree(m.now - tr[-1]['_f'])} : il ne l'a pas appris"
    return RAS, t


@veilleur(1039, "ia", "Compteur des quotas d'IA", "Les fournisseurs d'IA répondent-ils, et les quotas tiennent-ils ?")
def v_quotas(m):
    d = m.json("llm_quota.json")
    if not isinstance(d, dict):
        return ABSENT, "llm_quota.json est introuvable"
    f = {k: v for k, v in (d.get("fournisseurs") or {}).items() if isinstance(v, dict)}
    mal = [f"{k} ({int(num(v.get('echecs')))} échec(s) pour {int(num(v.get('ok')))} réponse(s))" for k, v in f.items()
           if num(v.get("echecs")) > num(v.get("ok")) or num(v.get("erreurs")) >= 3]
    t = f"dernier jour d'appels : {d.get('jour', '?')} ; " + (", ".join(f"{k} {int(num(v.get('jour')))} appel(s)" for k, v in f.items()) or "aucun fournisseur appelé")
    age = m.age("llm_quota.json")
    t += f" ; plus aucun appel d'IA depuis {duree(age)}" if (age or 0) > 86400 else ""
    return (VOIR, t + " ; en difficulté : " + liste(mal)) if mal else (RAS, t)


@veilleur(1040, "ia", "Greffier du cerveau", "Le cerveau décide-t-il, et sa confiance veut-elle dire quelque chose ?")
def v_cerveau(m):
    d = m.json("journal_decisions.json")
    if not isinstance(d, dict):
        return ABSENT, "journal_decisions.json est introuvable"
    dec = [x for x in (d.get("decisions") or []) if isinstance(x, dict)]
    jour_ = [x for x in dec if (temps(x.get("date")) or 0) >= m.now - 86400]
    achats = sum(1 for x in jour_ if x.get("action") == "ACHAT")
    etapes = {}
    for x in jour_:
        etapes[x.get("etape") or "?"] = etapes.get(x.get("etape") or "?", 0) + 1
    t = f"{len(jour_)} décision(s) en 24 h, dont {achats} achat(s)"
    t += " ; arrêtées à : " + ", ".join(f"{k} {v}" for k, v in sorted(etapes.items(), key=lambda kv: -kv[1])[:3]) if etapes else ""
    taux = []
    for bande, st in sorted((d.get("calibration") or {}).items()):
        if isinstance(st, dict) and num(st.get("tp")) + num(st.get("sl")) >= 20:
            taux.append((bande, num(st.get("tp")) / (num(st.get("tp")) + num(st.get("sl"))) * 100))
    if taux:
        t += " ; réussite selon la confiance annoncée : " + ", ".join(f"{b} : {x:.0f} %" for b, x in taux)
    if len(taux) >= 2 and taux[-1][1] < taux[0][1] - 5:
        return VOIR, t + " ; la confiance la plus haute réussit moins que la plus basse"
    return (VOIR if not jour_ and dec else RAS), t + ("" if jour_ or not dec else " ; aucune décision depuis 24 h")


def _eteint(m, noms, jours=30):
    ages = [(m.age(n), n) for n in noms if m.age(n) is not None]
    return [(a, n) for a, n in ages if a > jours * 86400], ages


@veilleur(1041, "ia", "Lecteur des leçons", "Le bot écrit-il encore des leçons ?")
def v_lecons(m):
    morts, ages = _eteint(m, ("lecons.json", "lecons_apprises.jsonl", "reflection_log.jsonl"))
    if not ages:
        return ABSENT, "aucun fichier de leçons dans ce dossier"
    l = m.json("lecons.json")
    t = f"{len(l) if isinstance(l, list) else 0} leçons gardées ; dernière écriture il y a {duree(min(a for a, _ in ages))}"
    return (VOIR, t + " : plus aucune leçon n'est écrite", "modules_eteints") if len(morts) == len(ages) else (RAS, t)


@veilleur(1042, "ia", "Contrôleur du filtre appris", "Les modèles appris sont-ils récents, et font-ils mieux que pile ou face ?")
def v_ml(m):
    perf, meta = m.json("ml_performances.json"), m.json("meta_modele.json")
    if not isinstance(perf, dict) and not isinstance(meta, dict):
        return ABSENT, "ni ml_performances.json ni meta_modele.json ne sont ici"
    morceaux, vieux = [], False
    if isinstance(perf, dict):
        prec = [num(v.get("precision_walk_forward")) for v in perf.values() if isinstance(v, dict) and v.get("precision_walk_forward") is not None]
        if prec:
            morceaux.append(f"{len(prec)} modèles par actif, justesse moyenne {sum(prec) / len(prec):.1f} % (50 % = pile ou face), entraînés il y a {duree(m.age('ml_performances.json'))}")
            vieux = vieux or (m.age("ml_performances.json") or 0) > 30 * 86400
    if isinstance(meta, dict):
        age = m.now - (temps(meta.get("date")) or m.now)
        morceaux.append(f"modèle de tri des signaux entraîné il y a {duree(age)} sur {int(num(meta.get('n')))} trades (taux de réussite de base {num(meta.get('taux_base')) * 100:.0f} %)")
        vieux = vieux or age > 30 * 86400
    t = " ; ".join(morceaux) or "fichiers présents mais vides"
    return (VOIR, t + " ; ces modèles n'ont pas été réentraînés depuis plus d'un mois", "modules_eteints") if vieux else (RAS, t)


@veilleur(1043, "ia", "Inspecteur des modules ajoutés", "Les filtres ajoutés (plugins) travaillent-ils sans erreur ni excès ?")
def v_plugins(m):
    d = m.json("plugin_sante.json")
    if not isinstance(d, dict):
        return ABSENT, "plugin_sante.json est introuvable"
    soucis, morceaux = [], []
    for nom, s in d.items():
        if not isinstance(s, dict):
            continue
        vus, refus = num(s.get("seen")), num(s.get("vetoed"))
        court = re.sub(r"^meta_\d+_\d+_", "", nom).replace(".py", "")
        morceaux.append(f"{court} {refus / vus * 100:.0f} %" if vus else f"{court} jamais consulté")
        if s.get("disabled"):
            soucis.append(f"{court} est coupé ({propre(s.get('raison') or 'sans raison notée')[:40]})")
        elif num(s.get("errors")) > 0:
            soucis.append(f"{court} a fait {int(num(s.get('errors')))} erreur(s)")
        elif vus >= 500 and refus / vus > 0.95:
            soucis.append(f"{court} refuse {refus / vus * 100:.0f} % de ce qu'il voit")
    t = f"{len(morceaux)} filtre(s) ajouté(s), part des signaux refusés : " + ", ".join(morceaux)
    return (VOIR, t + " ; " + " ; ".join(soucis), "filtres") if soucis else (RAS, t)


@veilleur(1044, "ia", "Suiveur de l'auto-évolution", "Les stratégies inventées par le bot sont-elles un jour essayées ?")
def v_evolution(m):
    d, g = m.json("auto_evolution.json"), m.json("genome_strategies.json")
    if not isinstance(d, dict) and not isinstance(g, dict):
        return ABSENT, "ni auto_evolution.json ni genome_strategies.json ne sont ici"
    strat = [s for s in ((g or {}).get("strategies") or []) if isinstance(s, dict)]
    essayees = sum(1 for s in strat if num(s.get("trades")) > 0)
    gen = int(num((d or {}).get("generation") or (g or {}).get("generation_actuelle")))
    t = f"{gen} générations ; {len(strat)} stratégies inventées en mémoire, dont {essayees} essayée(s) sur au moins un trade"
    t += f" ; dernière évolution le {str((d or {}).get('derniere_evolution', '?'))[:10]}"
    if gen >= 20 and strat and not essayees:
        return VOIR, t + " : le module invente sans jamais essayer"
    return RAS, t


@veilleur(1045, "ia", "Greffier de l'élagage et du registre", "Quelles stratégies ont encore le droit d'ouvrir ?")
def v_registre(m):
    d = m.json("registre_strategies.json")
    if not isinstance(d, dict):
        return ABSENT, "registre_strategies.json est introuvable"
    par = {}
    for k, s in (d.get("strategies") or {}).items():
        if isinstance(s, dict):
            par.setdefault(str(s.get("statut") or "?"), []).append(k)
    droit = [k for k, s in (d.get("strategies") or {}).items() if isinstance(s, dict) and s.get("statut") != "retiree" and (s.get("droit_ouverture") or s.get("statut") in ("active", "probation"))]
    noms = {"retiree": "retirée(s)", "probation": "en probation", "active": "active(s)", "candidate": "candidate(s)", "suspendue": "suspendue(s)"}
    t = "registre : " + " ; ".join(f"{len(v)} {noms.get(k, k)}" + (f" ({liste(sorted(v), 4)})" if k != "retiree" else "") for k, v in sorted(par.items()))
    elag = m.age("pruning_log.jsonl")
    t += f" ; l'élagage automatique n'a rien écrit depuis {duree(elag)}" if elag is not None else ""
    if not droit:
        return VOIR, t + " ; plus aucune stratégie n'a le droit d'ouvrir", "aucun_trade"
    return RAS, t


@veilleur(1046, "ia", "Contrôleur des poids", "Les poids des stratégies suivent-ils le registre ?")
def v_poids(m):
    d = m.json("strategy_weights.json")
    if not isinstance(d, dict) or not isinstance(d.get("poids"), dict):
        return ABSENT, "strategy_weights.json est introuvable"
    reg = (m.json("registre_strategies.json") or {}).get("strategies") or {}
    retirees = sorted(k for k in d["poids"] if isinstance(reg.get(k), dict) and reg[k].get("statut") == "retiree")
    bas = sorted(f"{k} {num(v):.2f}" for k, v in d["poids"].items() if num(v, 1.0) < 0.8)
    age = m.now - (temps(d.get("mis_a_jour")) or m.now)
    t = f"{len(d['poids'])} poids, mis à jour il y a {duree(age)}" + (f" ; abaissés : {liste(bas)}" if bas else " ; aucun abaissé")
    if retirees:
        t += f" ; {len(retirees)} poids concernent des stratégies retirées du registre ({liste(retirees, 3)}) : ils ne servent plus"
    return (VOIR if age > 7 * 86400 else RAS), t


@veilleur(1047, "ia", "Contrôleur des réglages automatiques", "Les objectifs et stops réglés tout seuls restent-ils raisonnables ?")
def v_reglages(m):
    d = m.json("params_tuning.json")
    if not isinstance(d, dict) or not isinstance(d.get("params"), dict):
        return ABSENT, "params_tuning.json est introuvable"
    serres = sorted((num(p.get("sl")), k) for k, p in d["params"].items() if isinstance(p, dict) and 0 < num(p.get("sl")) < 0.5)
    inverses = sorted(k for k, p in d["params"].items() if isinstance(p, dict) and num(p.get("sl")) > 0 and num(p.get("tp")) < num(p.get("sl")))
    age = m.now - (temps(d.get("dernier_cycle")) or m.now)
    t = f"{len(d['params'])} cryptos réglées, dernier cycle il y a {duree(age)}"
    soucis = []
    if serres:
        soucis.append("stop réglé à moins de 0,5 % sur " + liste([f"{k} ({s:.1f} %)" for s, k in serres]) + " : un stop aussi près est touché presque à chaque fois")
    if inverses:
        soucis.append("objectif plus petit que le stop sur " + liste(inverses))
    return (VOIR, t + " ; " + " ; ".join(soucis), "stops") if soucis else (RAS, t + " ; aucun stop sous 0,5 %, aucun objectif plus petit que son stop")


@veilleur(1048, "ia", "Suiveur du laboratoire", "Le laboratoire juge-t-il encore ses trades virtuels ?")
def v_labo(m):
    ev = m.lignes("laboratoire_eval.jsonl")
    if ev is None:
        return ABSENT, "laboratoire_eval.jsonl est introuvable"
    juges = [e for e in ev if e.get("resultat") in ("tp", "sl", "neutre")]
    par = {}
    for e in juges:
        c = par.setdefault(str(e.get("strategie")), [0, 0.0])
        c[0] += 1
        c[1] += num(e.get("r"))
    age = m.age("laboratoire_eval.jsonl")
    t = f"{len(juges)} trades virtuels jugés, dernier jugement il y a {duree(age)}"
    if par:
        haut = max(par.items(), key=lambda kv: kv[1][1])
        basse = min(par.items(), key=lambda kv: kv[1][1])
        t += f" ; meilleure : {haut[0]} ({haut[1][1]:+.1f} R sur {haut[1][0]}) ; pire : {basse[0]} ({basse[1][1]:+.1f} R sur {basse[1][0]})"
    return (VOIR if (age or 0) > 24 * 3600 else RAS), t


@veilleur(1049, "ia", "Archiviste des mémoires", "Les mémoires du bot sont-elles tenues à jour et de taille raisonnable ?")
def v_memoires(m):
    noms = ("memoire_profonde.json", "memoire_ia.json", "memoire.json")
    la = [(n, m.taille(n), m.age(n)) for n in noms if m.existe(n)]
    if not la:
        return ABSENT, "aucun fichier de mémoire dans ce dossier"
    t = " ; ".join(f"{n} {taille / 1e3:.0f} Ko, écrit il y a {duree(age)}" for n, taille, age in la)
    gros = [n for n, taille, _ in la if taille > 5e6]
    if gros:
        return VOIR, t + " ; trop gros : " + liste(gros)
    return (VOIR, t + " ; la mémoire profonde n'est plus écrite") if any(n == "memoire_profonde.json" and age > 3 * 86400 for n, _, age in la) else (RAS, t)


@veilleur(1050, "ia", "Veilleur du chat", "Le chat est-il en marche et lui parle-t-on ?")
def v_chat(m):
    svc, mem = m.services().get("chat_naturel.service"), m.json("memoire_ia.json")
    if svc is None and not isinstance(mem, dict):
        return ABSENT, "ni le service du chat ni sa mémoire ne se trouvent ici"
    etat = (mem or {}).get("etat_emotionnel") or {}
    conv = temps(etat.get("derniere_conv_ts"))
    t = ("service " + ("en marche" if svc["actif"] else "À L'ARRÊT") + (f", {svc['relances']} relance(s)" if svc.get("relances") else "")) if svc else "état du service illisible"
    t += f" ; {int(num(etat.get('nb_conversations')))} conversations, la dernière il y a {duree(m.now - conv)}" if conv else ""
    return (VOIR if (svc and not svc["actif"]) or (svc and (svc.get("relances") or 0) >= 5) else RAS), t


# =================================================================== PASSAGE AU REEL
def _net_kraken(m):
    d = m.json("kraken_paper.json")
    if not isinstance(d, dict):
        return None
    tr = [t for t in (d.get("trades_fermes") or []) if isinstance(t, dict)]
    return {"net": sum(num(t.get("gain_eur")) for t in tr), "trades": tr, "positions": [p for p in (d.get("positions") or []) if isinstance(p, dict)],
            "capital": num(d.get("liquidites")) + sum(num(p.get("montant_eur")) for p in (d.get("positions") or []) if isinstance(p, dict)), "frais": num(d.get("total_frais"))}


@veilleur(1051, "reel", "Comparateur papier et Kraken virtuel", "Les mêmes trades rapportent-ils autant aux prix et frais de Kraken ?")
def v_papier_kraken(m):
    k = _net_kraken(m)
    if k is None or not m.pf():
        return ABSENT, "kraken_paper.json ou paper_trading.json est introuvable"
    papier = {(t.get("symbole"), str(t.get("date_ouverture"))[:16]): num(t.get("gain_eur")) for t in m.trades() if "_PARTIAL" not in str(t.get("source", ""))}
    paires = [(papier[c], num(t.get("gain_eur"))) for t in k["trades"] for c in [(t.get("symbole"), str(t.get("id", "")).split("|")[0][:16])] if c in papier]
    t = f"Kraken virtuel : capital {eur(k['capital'], False)}, {len(k['trades'])} trades, résultat {eur(k['net'])}"
    if len(paires) >= 5:
        a, b = sum(p[0] for p in paires), sum(p[1] for p in paires)
        t += f" ; sur les {len(paires)} trades faits des deux côtés : papier {eur(a)}, Kraken virtuel {eur(b)} (écart {eur(b - a)})"
        if a > 0 >= b:
            return VOIR, t + " : gagnant sur le papier, perdant aux conditions de Kraken", "reel"
    tr = m.trades(archive=False)
    age = m.age("kraken_paper.json")
    if tr and tr[-1]["_f"] and age is not None and age > (m.now - tr[-1]["_f"]) + 3600:
        return VOIR, t + " ; le portefeuille Kraken virtuel n'a pas suivi le dernier trade du bot"
    return RAS, t


@veilleur(1052, "reel", "Compteur des frais", "Combien les frais mangent-ils du résultat ?")
def v_frais(m):
    pf = m.pf()
    if not pf:
        return ABSENT, "paper_trading.json est introuvable ou illisible"
    tr = m.trades(archive=False)
    frais, net = num(pf.get("total_frais")), sum(num(t.get("gain_eur")) for t in tr)
    gains = sum(num(t.get("gain_eur")) for t in tr if num(t.get("gain_eur")) > 0)
    parts = [num(t.get("frais_total")) / num(t.get("montant_eur")) * 100 for t in tr if num(t.get("montant_eur")) > 0 and t.get("frais_total") is not None]
    t = f"{eur(frais, False)} de frais payés sur {len(tr)} trades, pour un résultat de {eur(net)}"
    t += f" ; en moyenne {sum(parts) / len(parts):.2f} % de la mise par aller-retour" if parts else ""
    k = _net_kraken(m)
    t += f" ; côté Kraken virtuel : {eur(k['frais'], False)} de frais" if k else ""
    if gains > 0 and frais > 0.5 * gains:
        return VOIR, t + f" ; les frais représentent {frais / gains * 100:.0f} % de la somme des trades gagnants"
    return RAS, t


@veilleur(1053, "reel", "Examinateur « prêt pour le réel »", "Les résultats virtuels justifient-ils de l'argent réel ?")
def v_pret(m):
    pf = m.pf()
    if not pf:
        return ABSENT, "paper_trading.json est introuvable ou illisible"
    tr = [t for t in m.trades(archive=False) if "_PARTIAL" not in str(t.get("source", ""))]
    net, k, creux = sum(num(t.get("gain_eur")) for t in tr), _net_kraken(m), _creux(m)
    reg = (m.json("registre_strategies.json") or {}).get("strategies") or {}
    confirmees = [n for n, s in reg.items() if isinstance(s, dict) and s.get("statut") == "active" and s.get("droit_ouverture")]
    conditions = [(len(tr) >= 100, f"au moins 100 trades ({len(tr)})"), (net > 0, f"résultat positif ({eur(net)})"),
                  (bool(k) and k["net"] > 0, "résultat positif aux conditions de Kraken" + (f" ({eur(k['net'])})" if k else " (non mesuré)")),
                  (creux <= 5, f"recul maximal de 5 % au plus ({creux:.1f} %)"), (bool(confirmees), f"au moins une stratégie « active » avec le droit d'ouvrir ({len(confirmees)})")]
    ok = sum(1 for c, _ in conditions if c)
    reel = bool((m.json("kraken_reel_reglages.json") or {}).get("reel"))
    t = f"{ok} condition(s) sur {len(conditions)} remplie(s)" + ("" if ok == len(conditions) else " ; manquent : " + ", ".join(x for c, x in conditions if not c))
    if reel and ok < len(conditions):
        return VOIR, "le mode réel est allumé, avec " + t, "reel"
    return RAS, ("mode réel allumé ; " if reel else "mode réel éteint ; ") + t


@veilleur(1054, "reel", "Gardien du mode réel", "Le module réel de Kraken passe-t-il à l'heure, sans échec ni arrêt ?")
def v_reel(m):
    e, r = m.json("kraken_reel_etat.json"), m.json("kraken_reel_reglages.json") or {}
    if not isinstance(e, dict):
        return ABSENT, "kraken_reel_etat.json est introuvable : le module réel n'a rien écrit ici"
    passage = temps(e.get("dernier_passage"))
    verif = m.json("kraken_reel_verif.json") or {}
    t = f"mode {e.get('mode', '?')} ; {len(e.get('positions') or {})} position(s) ; résultat réalisé {eur(num(e.get('pnl_realise')))} pour une perte maximale réglée à {num(r.get('perte_max')):.0f} €"
    t += f" ; dernier passage il y a {duree(m.now - passage)}" if passage else ""
    soucis = []
    if e.get("coupe"):
        soucis.append(f"ARRÊT DÉFINITIF déclenché le {jour(temps(e['coupe']))}")
    if num(e.get("echecs")) >= 3:
        soucis.append(f"{int(num(e['echecs']))} échecs de suite")
    if r.get("reel") and passage and m.now - passage > 2 * 3600:
        soucis.append("le module ne passe plus")
    if verif and not verif.get("ok"):
        soucis.append("la vérification de la clé a échoué")
    return (VOIR, t + " ; " + " ; ".join(soucis), "reel") if soucis else (RAS, t)


@veilleur(1055, "reel", "Comptable de la tirelire", "Où en est la tirelire bitcoin ?")
def v_tirelire(m):
    e, r = m.json("kraken_reel_etat.json"), m.json("kraken_reel_reglages.json") or {}
    if not isinstance(e, dict):
        return ABSENT, "kraken_reel_etat.json est introuvable"
    t_ = e.get("tirelire") if isinstance(e.get("tirelire"), dict) else {}
    allumee = num(r.get("tirelire")) > 0 or num(r.get("tirelire_part")) > 0
    achats = [a for a in (t_.get("achats") or []) if isinstance(a, dict)]
    t = ("tirelire allumée" + (f" ({num(r.get('tirelire')):g} € par jour)" if num(r.get("tirelire")) > 0 else "")) if allumee else "tirelire éteinte"
    t += f" ; cagnotte en attente {eur(num(t_.get('cagnotte')), False)} ; {len(achats)} achat(s), {eur(num(t_.get('depense')), False)} dépensés pour {num(t_.get('btc')):.8f} BTC"
    if t_.get("motif"):
        t += " ; dernière note : « " + propre(t_["motif"])[:70] + " »"
    return (VOIR, t + " ; un ordre de la tirelire est resté en attente") if t_.get("intention") else (RAS, t)


@veilleur(1056, "reel", "Suiveur du mode journée", "Le mode journée virtuel gagne-t-il ses 4 % par jour ?")
def v_journee(m):
    e = m.json("journee/etat.json")
    if not isinstance(e, dict):
        return ABSENT, "journee/etat.json est introuvable : le mode journée n'a rien écrit ici"
    depart = num(e.get("depart"), 1000.0) or 1000.0
    cap = num(e.get("liquidites")) + sum(num(p.get("cout")) for p in (e.get("positions") or {}).values() if isinstance(p, dict))
    jours = [j for j in (e.get("jours") or []) if isinstance(j, dict)]
    perdants, objectifs = sum(1 for j in jours if num(j.get("gain")) < 0), sum(1 for j in jours if j.get("fini") == "objectif")
    t = f"capital virtuel {eur(cap, False)} pour {eur(depart, False)} au départ ({(cap / depart - 1) * 100:+.1f} %)"
    t += f" ; {len(jours)} jours finis : {objectifs} objectif(s) atteint(s), {perdants} jour(s) perdant(s)" if jours else ""
    return (VOIR if cap < 0.9 * depart else RAS), t


@veilleur(1057, "sante", "Contrôleur des tâches planifiées", "Les tâches lancées à heure fixe se terminent-elles bien ?")
def v_taches(m):
    mins = m.minuteurs()
    if not mins:
        return ABSENT, "aucune tâche planifiée du bot n'est visible ici"
    rates = sorted(n.replace(".timer", "") for n, d in mins.items() if d["resultat"] not in ("success", "?", ""))
    jamais = sorted(n.replace(".timer", "") for n, d in mins.items() if d["depuis"] is None)
    dernier = min((d["depuis"] for d in mins.values() if d["depuis"] is not None), default=None)
    t = f"{len(mins)} tâches planifiées" + (f" ; la plus récente lancée il y a {duree(dernier)}" if dernier is not None else "")
    t += f" ; jamais lancées depuis l'allumage du serveur : {liste(jamais)}" if jamais else ""
    return (VOIR, t + " ; dernière fin en échec : " + liste(rates)) if rates else (RAS, t + " ; aucune en échec")


@veilleur(1058, "sante", "Vérificateur de la base de données", "La base agent_ia.sqlite suit-elle le portefeuille ?")
def v_base(m):
    chemin = m.chemin("agent_ia.sqlite")
    if not os.path.isfile(chemin):
        return ABSENT, "agent_ia.sqlite est introuvable"
    try:
        import sqlite3
        # « immutable » : SQLite n'ecrit alors aucun fichier a cote de la base (ni verrou, ni journal), meme en mode WAL.
        c = sqlite3.connect("file:" + chemin.replace("?", "%3f").replace("#", "%23") + "?mode=ro&immutable=1", uri=True, timeout=3)
        try:
            tables = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
            comptes = {t_: c.execute(f"select count(*) from [{t_}]").fetchone()[0] for t_ in tables[:20]}
        finally:
            c.close()
    except Exception as e:
        return VOIR, "la base ne s'ouvre pas en lecture : " + propre(e)[:80]
    age, attendu = m.age("agent_ia.sqlite"), len(m.trades())
    t = f"{len(comptes)} tables, mise à jour il y a {duree(age)} ; {comptes.get('trades', 0)} trades en base pour {attendu} dans les fichiers du bot"
    if (age or 0) > 6 * 3600:
        return VOIR, t + " ; la base n'est plus mise à jour"
    return (VOIR if "trades" in comptes and attendu and abs(comptes["trades"] - attendu) > max(3, 0.02 * attendu) else RAS), t


# =================================================================== SIGNAUX EXTERIEURS
@veilleur(1059, "signaux", "Lecteur du flux d'ordres", "Le filtre du flux d'ordres refuse-t-il à raison ?")
def v_flux(m):
    p = m.porte()
    if not p:
        return ABSENT, "le bilan de la porte (porte_entree_eval.jsonl) est introuvable ou vide"
    f = p["filtres"].get("flux")
    if not f:
        return ABSENT, "la porte ne note aucun verdict pour le flux d'ordres"
    t = f"le filtre du flux d'ordres a refusé {f['n']} candidats jugés : {f.get('sl', 0)} auraient fini au stop, {f.get('tp', 0)} à l'objectif ; solde : {solde(f['r_evite'])}"
    return (VOIR, t + " : ses refus auraient plutôt gagné", "filtres") if coute(f["n"], f["r_evite"]) else (RAS, t)


@veilleur(1060, "signaux", "Lecteur de TradingView", "Les avis de TradingView arrivent-ils ?")
def v_tradingview(m):
    if m.texte() is None:
        return ABSENT, "paper_trading.log est introuvable"
    l = m.journal("[TRADINGVIEW]")
    avis = re.findall(r"\[TRADINGVIEW\] [^:]+: ([A-Z_]+)", "\n".join(l))
    demandes = sum(1 for x in l if "Recuperation" in x)
    if not l:
        return RAS, "le bot n'a pas consulté TradingView dans la fin du journal : rien à mesurer"
    par = {}
    for a in avis:
        par[a] = par.get(a, 0) + 1
    t = f"{demandes} consultation(s), {len(avis)} avis reçus" + (" : " + ", ".join(f"{k} {v}" for k, v in sorted(par.items(), key=lambda kv: -kv[1])[:4]) if par else "")
    return (VOIR, t + " ; TradingView est interrogé mais ne répond rien") if demandes >= 3 and not avis else (RAS, t)


@veilleur(1061, "signaux", "Lecteur du consensus social", "Le filtre des réseaux sociaux fonctionne-t-il ?")
def v_social(m):
    if m.texte() is None and m.lignes("entonnoir_eval.jsonl") is None:
        return ABSENT, "ni le journal du bot ni celui de l'entonnoir ne sont ici"
    erreurs = [l for l in (m.texte() or []) if "[SOCIAL GATE erreur" in l]
    c, cache = m.couche("social_gate"), m.age("/tmp/social_cache.json")
    t = f"{len(m.journal('[SOCIAL GATE]'))} entrée(s) retenue(s) par l'avis des réseaux dans la fin du journal ; {c['n']} refus jugés ({solde(c['r_evite'])})"
    t += f" ; avis rafraîchis il y a {duree(cache)}" if cache is not None else " ; aucun avis gardé en mémoire sur ce serveur"
    if erreurs:
        return VOIR, t + f" ; {len(erreurs)} panne(s) (le bot laisse alors passer) : « {propre(erreurs[-1].strip())[:80]} »"
    return RAS, t


@veilleur(1062, "signaux", "Lecteur des maîtres traders", "Les maîtres traders ont-ils les données pour donner un avis ?")
def v_maitres(m):
    if m.texte() is None:
        return ABSENT, "paper_trading.log est introuvable"
    l = m.journal("[MAITRES]")
    if not l:
        return RAS, "aucun avis des maîtres traders dans la fin du journal : rien à mesurer"
    compte = {k: sum(1 for x in l if k in x) for k in ("ACHAT_FORT", ": ACHAT (", "NEUTRE", "SKIP", "passe-temps", "Erreur")}
    t = (f"{len(l)} avis : {compte['ACHAT_FORT']} achat fort, {compte[': ACHAT (']} achat, {compte['NEUTRE']} neutre, {compte['SKIP']} à éviter, "
         f"{compte['passe-temps']} sans données")
    if compte["Erreur"]:
        return VOIR, t + f" ; {compte['Erreur']} erreur(s)"
    return (VOIR, t + " ; plus de la moitié des avis manquent de données") if compte["passe-temps"] > len(l) / 2 else (RAS, t)


@veilleur(1063, "signaux", "Lecteur des actualités", "Les actualités arrivent-elles, et se renouvellent-elles ?")
def v_actualites(m):
    if m.texte() is None:
        return ABSENT, "paper_trading.log est introuvable"
    l = [x.split("[NEWS]", 1)[1].strip() for x in m.journal("[NEWS]")]
    if not l:
        return VOIR, "aucune actualité dans la fin du journal du bot"
    fin = l[-200:]
    t = f"{len(l)} lignes d'actualités dans la fin du journal, {len(set(l))} différentes ; sur les 200 dernières, {len(set(fin))} différentes"
    return (VOIR, t + " : ce sont toujours les mêmes") if len(fin) >= 100 and len(set(fin)) <= 3 else (RAS, t)


@veilleur(1064, "signaux", "Lecteur du sentiment de marché", "Que dit l'indice de peur et d'avidité, et son filtre marche-t-il ?")
def v_sentiment(m):
    if m.texte() is None:
        return ABSENT, "paper_trading.log est introuvable"
    releves, c = _intel(m), m.couche("sentiment_gate")
    erreurs = sum(1 for l in m.texte() if "[SENTIMENT GATE erreur" in l or "[INTEL] Erreur Fear" in l)
    if not releves:
        return VOIR, "le bot n'écrit plus l'indice de peur et d'avidité dans la fin du journal"
    t = f"indice de peur et d'avidité : {releves[-1][0]} ({releves[-1][1] or 'sans libellé'}) ; {c['n']} refus du filtre de sentiment jugés ({solde(c['r_evite'])})"
    return (VOIR, t + f" ; {erreurs} panne(s) de lecture de l'indice") if erreurs else (RAS, t)


@veilleur(1065, "entrees", "Greffier de l'entonnoir", "Quels filtres sont débranchés en ce moment, et cela change-t-il ?")
def v_greffier(m):
    log = m.lignes("entonnoir_log.jsonl")
    if log is None:
        return ABSENT, "entonnoir_log.jsonl est introuvable"
    etat = {}
    for r in log[-6000:]:
        if r.get("couche"):
            etat[r["couche"]] = bool(r.get("armee", True))
    if not etat:
        return RAS, "aucun refus récent : rien à lire"
    avant = m.memo.get("couches") or {}
    m.memo["couches"] = etat
    desarmees = sorted(k for k, v in etat.items() if not v)
    bascules = sorted(f"{k} {'rebranché' if etat[k] else 'débranché'}" for k in etat if k in avant and avant[k] != etat[k])
    if bascules:
        m.memo["bascule"] = [m.now, bascules]
    recent = m.memo.get("bascule") if m.memo.get("bascule") and m.now - m.memo["bascule"][0] < 86400 else None
    t = f"{len(etat)} filtres vus dans les refus récents ; débranchés par le réglage automatique : " + (liste(desarmees, 8) if desarmees else "aucun")
    return (VOIR, t + f" ; changement il y a {duree(m.now - recent[0])} : " + liste(recent[1])) if recent else (RAS, t)


MODULES = (("equity_history.jsonl", "courbe du capital"), ("regime_history.jsonl", "historique des régimes"), ("lecons_apprises.jsonl", "leçons apprises"),
           ("reflection_log.jsonl", "réflexions"), ("apprentissage_log.jsonl", "apprentissage"), ("pruning_log.jsonl", "élagage"),
           ("strategies_generated.jsonl", "stratégies générées"), ("meta_propositions.jsonl", "propositions de filtres"), ("kelly_state.json", "calcul de la mise (Kelly)"),
           ("revolut_catalogue.json", "catalogue Revolut"), ("ml_performances.json", "modèles par actif"), ("meta_modele.json", "modèle de tri des signaux"),
           ("dataset_meta.jsonl", "exemples d'entraînement"), ("dernier_scan.json", "dernier balayage"), ("journal_trades.json", "ancien journal des trades"),
           ("strat_params.json", "paramètres optimisés"), ("actions_executor_log.jsonl", "actions tirées des réflexions"), ("memoire.json", "mémoire du premier agent"),
           ("lecons.json", "leçons"), ("budget_survie.json", "budget de survie"))


@veilleur(1066, "sante", "Recenseur des modules éteints", "Quels modules du bot n'écrivent plus rien depuis longtemps ?")
def v_eteints(m):
    morts, ages = _eteint(m, [n for n, _ in MODULES])
    if not ages:
        return ABSENT, "aucun des fichiers suivis n'existe dans ce dossier"
    noms = dict(MODULES)
    if not morts:
        return RAS, f"{len(ages)} fichiers de modules suivis, tous écrits depuis moins de 30 jours"
    morts.sort(reverse=True)
    return (VOIR, f"{len(morts)} fichiers de modules sur {len(ages)} n'ont plus été écrits depuis plus de 30 jours ; les plus anciens : "
            + liste([f"{noms[n]} ({duree(a)})" for a, n in morts], 5), "modules_eteints")


# =================================================================== AGENTS SUR LES AGENTS
def _mille(m):
    return m.json(os.path.join(m.etat, "verdicts.json"))


@veilleur(1067, "agents", "Compteur de hasard", "Parmi les « oui » des 1000 agents, combien peuvent être dus à la chance ?")
def v_hasard(m):
    d = _mille(m)
    if not isinstance(d, dict) or not isinstance(d.get("verdicts"), dict):
        return ABSENT, "les 1000 agents n'ont pas encore rendu de verdicts (verdicts.json absent)"
    oui = [c for c, v in d["verdicts"].items() if isinstance(v, dict) and v.get("verdict") == "oui"]
    par = {}
    for c in oui:
        par[c.split("-")[0]] = par.get(c.split("-")[0], 0) + 1
    hors = len(oui) - par.get("bureau", 0)
    audit = d.get("audit") or {}
    t = f"{len(oui)} oui, dont {par.get('bureau', 0)} rôles du bureau ; les {hors} autres : " + (", ".join(f"{k} {v}" for k, v in sorted(par.items()) if k != "bureau") or "aucun")
    t += f" ; {int(num(audit.get('testables')))} questions testables, {int(num(audit.get('validation')))} confirmées : au seuil de 5 %, la chance seule en laisserait passer environ {0.05 * num(audit.get('validation')):.1f}"
    famille = max(((v, k) for k, v in par.items() if k != "bureau"), default=(0, ""))
    if hors >= 5 and famille[0] >= 0.8 * hors:
        return VOIR, t + f" ; presque tous viennent de la même famille ({famille[1]}) : ils disent sans doute la même chose"
    return RAS, t


@veilleur(1068, "agents", "Vérificateur des découvertes", "Les « oui » des 1000 agents tiennent-ils d'un jour à l'autre ?")
def v_decouvertes(m):
    h = m.lignes(os.path.join(m.etat, "historique.jsonl"))
    if not h:
        return ABSENT, "les 1000 agents n'ont pas encore d'historique (historique.jsonl absent)"
    par_jour = {}
    for r in h:
        if r.get("jour"):
            par_jour[r["jour"]] = set(c for c in (r.get("oui") or []) if not str(c).startswith("bureau-"))
    jours = sorted(par_jour)
    if len(jours) < 2:
        return RAS, f"un seul jour d'historique ({len(par_jour[jours[0]])} oui hors bureau) : il faut attendre pour juger leur tenue"
    hier, auj = par_jour[jours[-2]], par_jour[jours[-1]]
    stables = set.intersection(*[par_jour[j] for j in jours[-7:]])
    t = f"{len(auj)} oui hors bureau aujourd'hui ; {len(stables)} tiennent depuis {len(jours[-7:])} jours ; {len(auj - hier)} nouveau(x), {len(hier - auj)} disparu(s) depuis hier"
    return (VOIR if hier and len(hier - auj) > max(2, len(hier) // 3) else RAS), t


@veilleur(1069, "agents", "Chronométreur", "Les agents passent-ils à l'heure, sans peser sur le serveur ?")
def v_chrono(m):
    b, d = m.json(os.path.join(m.etat, "boucle.json")), _mille(m)
    if not isinstance(b, dict) and not isinstance(d, dict):
        return ABSENT, "le service des agents n'a encore rien noté"
    tour = temps((b or {}).get("tour")) or temps((d or {}).get("t"))
    svc = m.services().get("agents_mille.service")
    t = f"dernier tour des 1000 il y a {duree(m.now - tour) if tour else '?'}, {num((d or {}).get('duree_s')):.0f} s de calcul, {int(num((b or {}).get('requetes')))} demandes à Kraken"
    t += f" ; passage des veilleurs : {num(m.memo.get('duree_s')):.1f} s" if m.memo.get("duree_s") is not None else ""
    t += (f" ; service {'en marche' if svc['actif'] else 'À L ARRÊT'}" + (f", {svc['relances']} relance(s)" if svc.get("relances") else "")) if svc else ""
    s = m.systeme()
    t += f" ; charge du serveur {s['charge']:.1f} pour {s['coeurs']} cœur(s)" if "charge" in s else ""
    tard = not tour or m.now - tour > 2.5 * 3600
    return (VOIR if tard or (svc and not svc["actif"]) or (b or {}).get("note") else RAS), t + (f" ; note du dernier tour : {propre(b['note'])[:60]}" if (b or {}).get("note") else "")


@veilleur(1070, "agents", "Rédacteur des décisions", "Quels points attendent une décision depuis plusieurs jours ?")
def v_redacteur(m):
    ouverts = {i: r for i, r in m.resultats.items() if r["niveau"] == VOIR and i != 1070}
    vus = sum(1 for r in ouverts.values() if r.get("vu"))
    ouverts = {i: r for i, r in ouverts.items() if not r.get("vu")}
    durent = sorted(((m.now - r["depuis"], i) for i, r in ouverts.items() if r.get("depuis") and m.now - r["depuis"] >= 3 * 86400), reverse=True)
    nouveaux = [i for i, r in ouverts.items() if r.get("depuis") and m.now - r["depuis"] < 86400]
    if not ouverts:
        return RAS, "aucun point nouveau à regarder" + (f" ({vus} déjà vu(s) et mis de côté)" if vus else "") + " : rien à décider"
    t = f"{len(ouverts)} point(s) à regarder, dont {len(nouveaux)} apparu(s) depuis moins d'un jour" + (f" ; {vus} autre(s) déjà vu(s)" if vus else "")
    if durent:
        return VOIR, t + f" ; {len(durent)} durent depuis plus de 3 jours, les plus anciens : " + liste([f"n° {i} ({duree(a)})" for a, i in durent], 5)
    return RAS, t + " ; aucun ne dure depuis plus de 3 jours"
