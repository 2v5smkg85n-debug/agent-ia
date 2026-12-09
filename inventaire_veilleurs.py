#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""inventaire_veilleurs.py — releve de ce que le bot ecrit vraiment sur ce serveur (9/12/2026).

A quoi ca sert : avant de construire les 70 veilleurs du bot (agents n° 1001 a 1070), il faut savoir quels fichiers
existent ici et quelle forme ils ont, pour qu'aucun agent ne lise une donnee qui n'existe pas.

LECTURE SEULE : ce script n'ecrit aucun fichier, ne redemarre rien, n'appelle aucun site, n'importe aucun module du bot.
Il n'affiche JAMAIS la valeur d'une cle ou d'un mot de passe : pour .env il ne montre que le NOM des lignes (et la
valeur de quelques reglages sans secret : ENTONNOIR_, PORTE_, PLAFOND_, AGENTS_...). Dans les fichiers de donnees, toute
valeur dont le nom ressemble a une cle, un jeton ou un identifiant est remplacee par ***.

Lancer (depuis ~/agent-ia) : python3 -B inventaire_veilleurs.py
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True
RACINE = os.path.realpath(os.environ.get("CIBLE") or os.path.dirname(os.path.abspath(__file__)))
LARGEUR = 280
SECRET = re.compile(r"key|cle_|_cle|token|jeton|secret|passw|passphrase|mot_de_passe|pwd|auth|chat_id|webhook|signature|bearer|mail|iban|wallet|adresse", re.I)
# Dans un texte libre (ligne de journal, message d'erreur) : adresses de Telegram, parametres token=..., longues suites de signes.
FUITES = (re.compile(r"bot\d{5,}:[\w-]+"), re.compile(r"(?i)((?:token|key|secret|signature|sign|password|passwd|apikey|auth|authorization|bearer|chat_id)\w*['\"]?\s*[=:]\s*['\"]?)[^\s&'\",;)]+"),
          re.compile(r"[A-Za-z0-9+/_=-]{28,}"), re.compile(r"\b\d{9,}:[\w-]{20,}"), re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"))
REGLAGES_SANS_SECRET = ("ENTONNOIR_", "PORTE_", "PLAFOND_", "AGENTS_", "LABO_", "EMA_", "MAX_", "TP_", "RISQUE_",
                        "PROFESSEURS_", "LIQUIDITE_", "PLANCHER_", "CAPITAL_", "JOURNEE_", "KRAKEN_PAPER", "TZ")

# Fichiers que les veilleurs voudraient lire (d'apres le code du bot). Les autres sont juste comptes.
DETAIL = """paper_trading.json trades_archive.json entonnoir_log.jsonl entonnoir_eval.jsonl porte_entree_log.jsonl
porte_entree_eval.jsonl professeurs_externes.json professeur_stats.json professeur_hyperliquid.json professeur_tabpfn.json
professeur_tabpfn_notes.jsonl journal_erreurs.json journal_decisions.json journal_trades.json prix_ws.json prix_cache.json
scanner_etoiles_cache.json top_cryptos.json dernier_scan.json regime_history.jsonl flash_crash_state.json
protection_capital.json registre_strategies.json classement_strategies.json strategies_desactivees.json strat_params.json
strategy_weights.json poids_strategies.json correlation_strategies.json genome_strategies.json auto_evolution.json
pruning_log.jsonl meta_tuning_log.jsonl params_tuning.json meta_intelligence_log.jsonl meta_modele.json
meta_modele_historique.jsonl dataset_meta.jsonl meta_propositions.jsonl propositions_etat.json propositions_labo.jsonl
ml_performances.json learning_trader.json pattern_learning.json trader_pro_scores.json intelligence_pro.json
super_intelligence.json llm_quota.json lecons.json lecons_apprises.jsonl reflection_log.jsonl apprentissage_log.jsonl
memoire.json memoire_ia.json memoire_profonde.json laboratoire_etat.json laboratoire_eval.jsonl laboratoire_log.jsonl
kraken_paper.json kraken_reel_etat.json kraken_reel_journal.jsonl kraken_reel_reglages.json kraken_reel_veille.json
kraken_reel_verif.json kraken_blanc_etat.json journee/etat.json journee/journal.jsonl journee/reglages.json
revolut_mirror.json staking_revolut_ledger.jsonl master_traders.json consensus_cache.json sentiment_cache.json
ff_calendar_thisweek.json equity_history.jsonl plugin_sante.json actions_executor_log.jsonl stats_reparation.json
budget_survie.json objectifs_survie.json kelly_state.json revolut_catalogue.json strategies_generated.jsonl
/tmp/social_cache.json /tmp/ohlc_cache.json /tmp/pattern_learning.json""".split()


def propre(texte):
    """Retire d'un texte libre tout ce qui ressemble a une cle, un jeton ou une adresse de courriel."""
    texte = str(texte)
    texte = FUITES[0].sub("bot***", texte)
    texte = FUITES[1].sub(lambda m: m.group(1) + "***", texte)
    # longue suite de signes melant lettres et chiffres (un nom de fichier a_mots_separes n'en est pas une)
    texte = FUITES[2].sub(lambda m: "***" if (re.search(r"\d", m.group()) and re.search(r"[A-Za-z]", m.group())
                                              and m.group().count("_") <= 2) else m.group(), texte)
    for motif in FUITES[3:]:
        texte = motif.sub("***", texte)
    # suite de 20 signes ou plus melant minuscules, majuscules et chiffres : sans doute un jeton
    return re.sub(r"[A-Za-z0-9_-]{20,}", lambda m: "***" if (re.search(r"[a-z]", m.group()) and re.search(r"[A-Z]", m.group())
                                                           and re.search(r"\d", m.group())) else m.group(), texte)


def coupe(texte, n=LARGEUR):
    texte = propre(texte).replace("\n", " ")
    return texte if len(texte) <= n else texte[:n - 1] + "…"


def taille(n):
    for unite in ("o", "Ko", "Mo", "Go"):
        if n < 1024 or unite == "Go":
            return f"{n:.0f} {unite}" if unite == "o" else f"{n:.1f} {unite}"
        n /= 1024.0


def age(chemin):
    try:
        s = time.time() - os.path.getmtime(chemin)
    except Exception:
        return "?"
    if s < 5400:
        return f"{s / 60:.0f} min"
    if s < 172800:
        return f"{s / 3600:.0f} h"
    return f"{s / 86400:.0f} j"


def resume(o, profondeur=3, nom=""):
    """Forme d'une donnee en une ligne : cles, longueurs, un exemple court. Les valeurs sensibles sont masquees."""
    if nom and SECRET.search(str(nom)):
        return "***"
    if isinstance(o, dict):
        if profondeur <= 0:
            return "{%d cles}" % len(o)
        cles = list(o.keys())
        if len(cles) > 6 and all(isinstance(v, dict) for v in list(o.values())[:6]):
            k = cles[-1]                     # dictionnaire de fiches (une par crypto, par strategie...) : une seule est montree
            return "{%d fiches, ex. %s: %s}" % (len(cles), coupe(k, 22), resume(o[k], profondeur - 1, k))
        parts = [f"{coupe(k, 24)}: {resume(o[k], profondeur - 1, k)}" for k in cles[:12]]
        return "{" + ", ".join(parts) + (f", +{len(cles) - 12} cles" if len(cles) > 12 else "") + "}"
    if isinstance(o, list):
        if not o:
            return "[0]"
        return "[%d] dernier: %s" % (len(o), resume(o[-1], profondeur - 1, nom))
    if isinstance(o, str):
        return "'" + coupe(o, 20) + "'"
    if isinstance(o, float):
        return repr(round(o, 4))
    return repr(o)


def dates(rec):
    if not isinstance(rec, dict):
        return ""
    for k in ("date", "ts", "t", "time", "quand", "heure", "jour", "date_fermeture"):
        if k in rec and not isinstance(rec[k], (dict, list)):
            v = rec[k]
            if isinstance(v, (int, float)) and v > 1e9:
                v = time.strftime("%d/%m %H:%M", time.gmtime(v / 1000.0 if v > 1e11 else v))
            return str(v)[:16]
    return ""


def voir_json(chemin):
    if os.path.getsize(chemin) > 60 * 1024 * 1024:
        return "trop gros pour etre lu ici"
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            return resume(json.load(f))
    except Exception as e:
        return f"ILLISIBLE ({type(e).__name__}: {str(e)[:60]})"


def voir_jsonl(chemin):
    n = os.path.getsize(chemin)
    try:
        with open(chemin, "rb") as f:
            debut = f.readline(200000).decode("utf-8", "replace")
            f.seek(max(0, n - 400000))
            fin = f.read().decode("utf-8", "replace").splitlines()
        if n <= 40 * 1024 * 1024:
            with open(chemin, "rb") as f:
                lignes = sum(bloc.count(b"\n") for bloc in iter(lambda: f.read(1 << 20), b""))
        else:
            lignes = None
        dernier = None
        for ligne in reversed(fin):
            try:
                dernier = json.loads(ligne)
                break
            except Exception:
                continue
        try:
            premier = json.loads(debut)
        except Exception:
            premier = None
        if dernier is None:
            return f"{lignes} lignes, derniere ligne ILLISIBLE"
        return (f"{lignes if lignes is not None else 'beaucoup de'} lignes, du {dates(premier) or '?'} au {dates(dernier) or '?'} ; "
                f"derniere: {resume(dernier)}")
    except Exception as e:
        return f"ILLISIBLE ({type(e).__name__}: {str(e)[:60]})"


def titre(t):
    print("\n== " + t)


def sh(*cmd):
    try:
        return subprocess.run(list(cmd), capture_output=True, text=True, timeout=15).stdout.strip()
    except Exception:
        return ""


def section_systeme():
    titre("SYSTEME")
    d = shutil.disk_usage(RACINE)
    print(f"dossier {RACINE} | python {sys.version.split()[0]} | heure locale {time.strftime('%d/%m %H:%M')} | "
          f"UTC {time.strftime('%d/%m %H:%M', time.gmtime())} | fuseau {time.tzname[0]} | disque {d.used * 100 // d.total} % plein, {taille(d.free)} libres")
    try:
        with open("/proc/meminfo") as f:
            m = dict((l.split(":")[0], int(l.split()[1])) for l in f if ":" in l)
        print(f"memoire : {m.get('MemAvailable', 0) // 1024} Mo disponibles sur {m.get('MemTotal', 0) // 1024} Mo")
    except Exception:
        pass


def section_processus():
    titre("PROGRAMMES PYTHON DE CE DOSSIER EN MARCHE (numero, fichier, service, demarre depuis, relances)")
    try:
        with open("/proc/stat") as f:
            allumage = next(float(x.split()[1]) for x in f if x.startswith("btime"))
        tic = os.sysconf("SC_CLK_TCK")
    except Exception:
        print("  /proc illisible")
        return
    vus = 0
    for pid in sorted((p for p in os.listdir("/proc") if p.isdigit()), key=int):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                args = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            if not args or "python" not in os.path.basename(args[0]):
                continue
            script = next((a for a in args[1:5] if a.endswith(".py")), None)
            if not script:
                continue
            if not os.path.isabs(script):
                script = os.path.join(os.readlink(f"/proc/{pid}/cwd"), script)
            script = os.path.realpath(script)
            if not script.startswith(RACINE + os.sep) or int(pid) == os.getpid():
                continue
            unite = ""
            with open(f"/proc/{pid}/cgroup") as f:
                for ligne in f:
                    dernier = ligne.strip().split(":", 2)[-1].rstrip("/").split("/")[-1]
                    if dernier.endswith(".service") and not dernier.startswith("user@"):
                        unite = dernier
            with open(f"/proc/{pid}/stat") as f:
                champs = f.read().rsplit(")", 1)[1].split()
            depuis = time.time() - (allumage + int(champs[19]) / tic)
            relances = sh("systemctl", "show", unite, "-p", "NRestarts", "--value") if unite else ""
            plus_recent = os.path.getmtime(script) > time.time() - depuis
            print(f"  {pid} {os.path.relpath(script, RACINE)} | {unite or 'aucun service'} | depuis {depuis / 3600:.1f} h | relances {relances or '?'}"
                  + (" | LE FICHIER A CHANGE DEPUIS" if plus_recent else "") + " | args: " + coupe(" ".join(args[2:5]), 50))
            vus += 1
        except Exception:
            continue
    if not vus:
        print("  aucun")
    unites = sh("systemctl", "list-units", "--type=service", "--all", "--no-legend", "--plain")
    autres = [l.split()[0] + ":" + (l.split()[2] if len(l.split()) > 2 else "?") for l in unites.splitlines()
              if re.search(r"agent|trading|chat|dashboard|kraken|journee|watchdog|bot|ollama|tampon|veill", l, re.I)]
    print("  services au nom parlant : " + coupe(", ".join(autres) or "aucun", 600))
    minuteurs = sh("systemctl", "list-timers", "--all", "--no-legend", "--plain")
    noms = sorted(set(re.findall(r"(\S+\.timer)", minuteurs)))
    print("  minuteurs : " + coupe(", ".join(n for n in noms if not re.match(r"(apt|dpkg|systemd|logrotate|man-db|fstrim|motd|e2scrub|ua-|update|fwupd|snapd|plocate|sysstat|anacron)", n)) or "aucun", 400))
    cron = sh("crontab", "-l")
    print("  cron : " + (coupe(", ".join(sorted(set(re.findall(r"([\w/.-]+\.(?:py|sh))", cron)))), 400) or "rien"))


def section_env():
    titre(".env (NOMS seulement ; ∅ = ligne vide ; valeur montree pour quelques reglages sans secret)")
    chemin = os.path.join(RACINE, ".env")
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            lignes = [l.strip() for l in f if l.strip() and not l.strip().startswith("#") and "=" in l]
    except Exception:
        print("  .env introuvable ou illisible")
        return
    vus, sortie, doubles = {}, [], []
    for l in lignes:
        k, v = l.split("=", 1)
        k, v = k.replace("export ", "").strip(), v.strip().strip("'\"")
        if k in vus:
            doubles.append(k + (" (valeurs differentes)" if vus[k] != v else " (meme valeur)"))
        vus[k] = v
    for k, v in vus.items():
        if not v:
            sortie.append(k + "=∅")
        elif k.startswith(REGLAGES_SANS_SECRET) and not SECRET.search(k) and re.fullmatch(r"[-0-9.,]{1,16}|[A-Za-z_,]{1,40}", v):
            sortie.append(f"{k}={v}")
        else:
            sortie.append(k)
    print(f"  {len(vus)} reglages, fichier modifie il y a {age(chemin)}")
    for i in range(0, len(sortie), 9):
        print("  " + " ".join(sortie[i:i + 9]))
    print("  lignes en double : " + (", ".join(doubles) or "aucune"))


def section_donnees():
    titre("FICHIERS QUE LES VEILLEURS VEULENT LIRE (nom | taille | derniere ecriture | forme)")
    absents = []
    for nom in DETAIL:
        chemin = os.path.join(RACINE, nom)
        if not os.path.isfile(chemin):
            absents.append(nom)
            continue
        forme = voir_jsonl(chemin) if nom.endswith(".jsonl") else voir_json(chemin)
        print(coupe(f"{nom} | {taille(os.path.getsize(chemin))} | {age(chemin)} | {forme}"))
    print("ABSENTS : " + (" ".join(absents) or "aucun"))

    titre("AUTRES FICHIERS DE DONNEES DU DOSSIER (nom taille age)")
    autres = []
    for chemin in sorted(glob.glob(os.path.join(RACINE, "*.json")) + glob.glob(os.path.join(RACINE, "*.jsonl"))
                         + glob.glob(os.path.join(RACINE, "*.sqlite")) + glob.glob(os.path.join(RACINE, "*.db"))
                         + glob.glob(os.path.join(RACINE, "*.csv")) + glob.glob(os.path.join(RACINE, "*.txt"))):
        nom = os.path.basename(chemin)
        if nom in DETAIL or nom.startswith(("backtest", "strategies_backup", "rejeu_")):
            continue
        autres.append(f"{nom} {taille(os.path.getsize(chemin))} {age(chemin)}")
    for i in range(0, len(autres), 5):
        print("  " + " ; ".join(autres[i:i + 5]))
    restes = glob.glob(os.path.join(RACINE, "*.tmp")) + glob.glob(os.path.join(RACINE, "*.essai*"))
    print("  fichiers temporaires oublies : " + (coupe(", ".join(os.path.basename(x) for x in restes), 300) or "aucun"))


def section_journaux():
    titre("JOURNAUX (.log) : nom | taille | derniere ecriture | derniere ligne")
    chemins = sorted(glob.glob(os.path.join(RACINE, "*.log")) + glob.glob(os.path.join(RACINE, "logs", "*.log"))
                     + glob.glob(os.path.join(RACINE, "*.log.*")))
    for chemin in chemins[:40]:
        derniere = ""
        try:
            with open(chemin, "rb") as f:
                f.seek(max(0, os.path.getsize(chemin) - 3000))
                lignes = [l for l in f.read().decode("utf-8", "replace").splitlines() if l.strip()]
            derniere = lignes[-1] if lignes else ""
        except Exception:
            pass
        print(coupe(f"{os.path.relpath(chemin, RACINE)} | {taille(os.path.getsize(chemin))} | {age(chemin)} | {derniere}", 230))
    journal = os.path.join(RACINE, "paper_trading.log")
    if os.path.isfile(journal):
        try:
            with open(journal, "rb") as f:
                f.seek(max(0, os.path.getsize(journal) - 3000000))
                texte = f.read().decode("utf-8", "replace")
            lignes = texte.splitlines()[1:]
            compte = {}
            exemple = {}
            for l in lignes:
                for etiquette in re.findall(r"\[([A-Z][A-Z0-9_ /-]{2,24})\]", l)[:2]:
                    compte[etiquette] = compte.get(etiquette, 0) + 1
                    exemple[etiquette] = l
            ordre = sorted(compte.items(), key=lambda kv: -kv[1])
            print(f"paper_trading.log, fin du journal ({len(lignes)} lignes) : etiquettes les plus frequentes")
            print("  " + coupe(", ".join(f"{k}:{v}" for k, v in ordre[:60]), 900))
            for k, _ in ordre:
                if re.search(r"PRIX|SOURCE|TELEGRAM|WS|ERREUR|ERROR|REVOLUT|KRAKEN|KUCOIN|COINGECKO|BINANCE|QUOTA|IA|LLM|STOP|SORTIE|VENTE|ACHAT|ETOILE|REGIME|FLASH|PROTECTION|CREUX|REPLI|RESIST", k):
                    print("  ex. " + coupe(exemple[k].strip(), 190))
            for motif in ("Traceback", "binance", "Binance", "resistance", "repli", "telegram", "Telegram", "429", "quota"):
                print(f"  lignes contenant « {motif} » : {sum(1 for l in lignes if motif in l)}", end=" ;")
            print()
        except Exception as e:
            print(f"  paper_trading.log illisible : {e}")


def section_dossiers():
    titre("DOSSIERS")
    for nom in ("sauvegardes", "agents_mille_etat", "plugins", "modeles_ml", "archives", "journee", "logs", "propositions_meta",
                "kraken", "donnees", "cache", "revenus"):
        chemin = os.path.join(RACINE, nom)
        if not os.path.isdir(chemin):
            print(f"  {nom}/ : absent")
            continue
        entrees = sorted(os.listdir(chemin))
        poids, recents = 0, 0.0
        for base, _, fichiers in os.walk(chemin):
            for fic in fichiers:
                try:
                    p = os.path.join(base, fic)
                    poids += os.path.getsize(p)
                    recents = max(recents, os.path.getmtime(p))
                except Exception:
                    pass
        montre = []
        for e in entrees[:40]:
            p = os.path.join(chemin, e)
            montre.append(e + ("/(%d)" % len(os.listdir(p)) if os.path.isdir(p) else ""))
        quand = f"derniere ecriture il y a {(time.time() - recents) / 3600:.0f} h" if recents else "vide"
        print(coupe(f"  {nom}/ : {len(entrees)} entrees, {taille(poids)}, {quand} | " + " ".join(montre), 520))
    base = os.path.join(RACINE, "agent_ia.sqlite")
    if os.path.isfile(base):
        try:
            import sqlite3
            c = sqlite3.connect(f"file:{base}?mode=ro", uri=True, timeout=3)
            tables = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
            print("  agent_ia.sqlite : " + coupe(", ".join(f"{t}({c.execute(f'select count(*) from [{t}]').fetchone()[0]})" for t in tables[:20]), 400))
            c.close()
        except Exception as e:
            print(f"  agent_ia.sqlite illisible : {str(e)[:80]}")


def section_code():
    titre("CODE")
    marques = (("entonnoir.py", '"juge": 2', "juge des refus corrige"), ("professeurs_externes.py", "stats_juge2", "jugement des professeurs corrige"),
               (os.path.join("plugins", "plafond_creux.py"), "COUCHE", "plafond d'achats de creux"),
               ("agents_mille_metiers.py", "JUGE_MIN", "agents : anciens jugements ignores"), ("indicateurs.py", "binance", "le mot binance dans indicateurs.py"),
               ("paper_trading.py", "binance", "le mot binance dans paper_trading.py"))
    for fic, marque, quoi in marques:
        chemin = os.path.join(RACINE, fic)
        try:
            with open(chemin, encoding="utf-8", errors="replace") as f:
                n = f.read().lower().count(marque.lower())
            print(f"  {quoi} : {n} fois dans {fic} (modifie il y a {age(chemin)})")
        except Exception:
            print(f"  {quoi} : {fic} absent")
    py = sorted(os.path.basename(p) for p in glob.glob(os.path.join(RACINE, "*.py")))
    print(f"  {len(py)} fichiers .py dans le dossier ; les 12 modifies le plus recemment : "
          + coupe(", ".join(f"{n} ({age(os.path.join(RACINE, n))})" for n in sorted(py, key=lambda n: -os.path.getmtime(os.path.join(RACINE, n)))[:12]), 500))
    print("  dossier .git : " + ("present" if os.path.isdir(os.path.join(RACINE, ".git")) else "absent"))


if __name__ == "__main__":
    print(f"INVENTAIRE POUR LES VEILLEURS — {time.strftime('%Y-%m-%d %H:%M')} — lecture seule, aucune cle affichee")
    for section in (section_systeme, section_processus, section_env, section_donnees, section_journaux, section_dossiers, section_code):
        try:
            section()
        except Exception as e:
            print(f"  (section interrompue : {type(e).__name__}: {str(e)[:120]})")
    print("\nINVENTAIRE_FAIT")
