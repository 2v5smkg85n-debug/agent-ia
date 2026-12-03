#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tampon.py — le tampon de date : prouver qu'un fichier existait a une date donnee.

Principe : on calcule l'empreinte du fichier (SHA-256), on l'inscrit sur le reseau Solana dans une operation
qui DEPENSE (detruit) un jeton, et on garde la reference de cette operation. Le reseau date l'operation ; personne
ne peut la modifier apres coup. Le fichier lui-meme n'est jamais publie ni conserve : seule son empreinte l'est.

Ce module n'est pas appele directement : passer par crypto_perso/creer_jeton.sh (modes tamponner, verifier, tampons),
qui prepare le portefeuille. Il n'utilise que la bibliotheque standard (Python 3.10) et ne lit jamais la cle.

Limites a connaitre : le tampon prouve que CE fichier existait a CETTE date, pas qui en est l'auteur ; ce n'est ni un
depot legal ni un titre de propriete ; sa valeur de preuve est appreciee par le juge. Garder le fichier d'origine
sans le modifier : un seul octet change et l'empreinte ne correspond plus.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

VERSION = "1"
PROGRAMMES_MEMO = ("Memo4c2pN8afCj432Lb7RMVKi9PbQnnW7ewFFaV3oAH", "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr",
                   "Memo1UhkJRfHyvLMcVucJwxXeuD728EGGaEGkCSEGz")
TAILLE_MAX = 2 * 1024 ** 3            # 2 Go : au-dela on refuse plutot que de remplir le disque du VPS
SOL_MINIMUM = 0.0001                  # un tampon coute 0,000005 SOL de frais de reseau
ATTENTES_APRES_ECHEC = 4              # apres une depense sans reponse : 4 regards sur le reseau, a 5 secondes d'ecart
PAUSE_APRES_ECHEC = 5.0
ICI = os.path.dirname(os.path.abspath(__file__))


def dire(*lignes):
    for ligne in lignes:
        print(ligne)


class Arret(Exception):
    pass


# ---------------------------------------------------------------- empreinte

def empreinte_fichier(chemin):
    """Empreinte SHA-256 et taille d'un fichier local, lu par morceaux."""
    h, taille = hashlib.sha256(), 0
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloc)
            taille += len(bloc)
    return h.hexdigest(), taille


def empreinte_lien(lien, ouvrir=None):
    """Empreinte SHA-256 et taille d'un fichier en ligne (https), lu au vol : rien n'est ecrit sur le disque."""
    ouvrir = ouvrir or (lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "tampon/1"}), timeout=60))
    h, taille = hashlib.sha256(), 0
    with ouvrir(lien) as r:
        for bloc in iter(lambda: r.read(1024 * 1024), b""):
            h.update(bloc)
            taille += len(bloc)
            if taille > TAILLE_MAX:
                raise Arret("fichier en ligne trop gros (plus de 2 Go)")
    return h.hexdigest(), taille


def empreinte_source(source, ouvrir=None):
    """Renvoie (empreinte, taille, nom) pour un chemin local, un lien https, ou une empreinte deja calculee.

    "sha256:<64 caracteres>" : l'empreinte a ete calculee ailleurs (sur l'appareil du client) ; le fichier n'est jamais
    transmis au VPS. La taille est alors inconnue (None).
    """
    deja = re.match(r"^sha256:([0-9a-f]{64})$", source or "")
    if deja:
        return deja.group(1), None, "empreinte seule (fichier non transmis)"
    if re.match(r"^https://", source):
        try:
            e, t = empreinte_lien(source, ouvrir)
        except Arret:
            raise
        except Exception as ex:
            raise Arret("lien illisible : %s" % str(ex)[:120])
        nom = os.path.basename(urllib.parse.urlparse(source).path) or "fichier"
    else:
        if not os.path.isfile(source):
            raise Arret("fichier introuvable : %s" % source)
        if os.path.getsize(source) > TAILLE_MAX:
            raise Arret("fichier trop gros (plus de 2 Go)")
        e, t = empreinte_fichier(source)
        nom = os.path.basename(source)
    if t == 0:
        raise Arret("le fichier est vide : rien a tamponner")
    return e, t, nom


def texte_du_tampon(symbole, empreinte):
    """Le texte inscrit sur le reseau. Il ne contient que l'empreinte : ni nom, ni titre, ni auteur."""
    return "%s-TAMPON:%s:sha256:%s" % (symbole, VERSION, empreinte)


# ---------------------------------------------------------------- reseau (lecture seule)

def appel(url, methode, parametres, delai=20, transport=None):
    """Un appel de lecture au reseau Solana. Renvoie le champ result, ou leve Arret."""
    corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": parametres}).encode()
    if transport is not None:
        reponse = transport(url, corps)
    else:
        requete = urllib.request.Request(url, data=corps, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(requete, timeout=delai) as r:
                reponse = json.loads(r.read().decode())
        except Exception as ex:
            raise Arret("reseau injoignable : %s" % str(ex)[:120])
    if reponse.get("error"):
        raise Arret("reseau : %s" % str(reponse["error"].get("message", reponse["error"]))[:120])
    return reponse.get("result")


def lire_operation(url, signature, essais=1, pause=2.0, transport=None):
    """Lit une operation par sa reference. Renvoie None si le reseau ne la connait pas (encore)."""
    for n in range(max(1, essais)):
        try:
            op = appel(url, "getTransaction", [signature, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0,
                                                           "commitment": "confirmed"}], transport=transport)
        except Arret:
            op = None
            if n == essais - 1:
                raise
        if op:
            return op
        if n < essais - 1:
            time.sleep(pause)
    return None


def controler(operation, empreinte, symbole=None, jeton=None):
    """Controle qu'une operation du reseau porte bien le tampon de cette empreinte.

    Renvoie un dictionnaire : valide (bool), raison (str), date (secondes Unix ou None), jeton, signataire, unites.
    Fonction pure : aucun appel au reseau.
    """
    bilan = {"valide": False, "raison": "", "date": None, "jeton": None, "signataire": None, "unites": None}
    if not operation:
        bilan["raison"] = "operation inconnue du reseau"
        return bilan
    meta = operation.get("meta") or {}
    if meta.get("err") is not None:
        bilan["raison"] = "l'operation a echoue sur le reseau : elle ne prouve rien"
        return bilan
    message = (operation.get("transaction") or {}).get("message") or {}
    instructions = list(message.get("instructions") or [])
    for interne in meta.get("innerInstructions") or []:
        instructions.extend(interne.get("instructions") or [])
    memos = [i.get("parsed") for i in instructions
             if isinstance(i.get("parsed"), str) and (i.get("program") == "spl-memo" or i.get("programId") in PROGRAMMES_MEMO)]
    attendu = re.compile(r"^([A-Z0-9]{2,10})-TAMPON:%s:sha256:([0-9a-f]{64})$" % re.escape(VERSION))
    trouve = None
    for memo in memos:
        m = attendu.match(memo.strip())
        if m:
            trouve = m
            break
    if not trouve:
        bilan["raison"] = "cette operation ne contient aucun tampon"
        return bilan
    if symbole and trouve.group(1) != symbole:
        bilan["raison"] = "tampon d'un autre jeton (%s)" % trouve.group(1)
        return bilan
    if trouve.group(2) != empreinte:
        bilan["raison"] = "FICHIER_DIFFERENT : l'empreinte inscrite n'est pas celle de ce fichier"
        return bilan
    for i in instructions:
        p = i.get("parsed")
        if isinstance(p, dict) and p.get("type") in ("burnChecked", "burn"):
            info = p.get("info") or {}
            bilan["jeton"] = info.get("mint")
            bilan["signataire"] = info.get("authority")
            bilan["unites"] = ((info.get("tokenAmount") or {}).get("uiAmountString")) or info.get("amount")
    if jeton and bilan["jeton"] != jeton:
        bilan["raison"] = "le tampon n'a pas depense le jeton attendu"
        return bilan
    bilan["date"] = operation.get("blockTime")
    bilan["valide"] = True
    return bilan


# ---------------------------------------------------------------- dates, registre, certificat

def dates(secondes):
    """Date UTC et heure de Paris, lisibles. Sans base de fuseaux sur la machine : UTC seulement."""
    if not secondes:
        return "date non encore confirmee par le reseau", ""
    utc = datetime.datetime.fromtimestamp(int(secondes), tz=datetime.timezone.utc)
    paris = ""
    try:
        from zoneinfo import ZoneInfo
        paris = utc.astimezone(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y a %H:%M:%S (heure de Paris)")
    except Exception:
        pass
    return utc.strftime("%Y-%m-%d %H:%M:%S UTC"), paris


def lire_registre(chemin):
    lignes = []
    if os.path.isfile(chemin):
        with open(chemin, encoding="utf-8") as f:
            for ligne in f:
                try:
                    lignes.append(json.loads(ligne))
                except ValueError:
                    continue
    return lignes


def deja_tamponne(registre, reseau, empreinte):
    for t in reversed(lire_registre(registre)):
        if t.get("reseau") == reseau and t.get("empreinte") == empreinte:
            return t
    return None


def lien_operation(signature, reseau):
    return "https://explorer.solana.com/tx/%s%s" % (signature, "?cluster=devnet" if reseau == "essai" else "")


def certificat(t):
    """Le texte du certificat. Tout ce qu'il affirme peut etre reverifie par n'importe qui, sans ce logiciel."""
    utc, paris = dates(t.get("date"))
    lignes = [
        "CERTIFICAT DE TAMPON DE DATE" + ("  (ESSAI SANS VALEUR)" if t.get("reseau") == "essai" else ""),
        "",
        "Fichier    : %s" % t.get("nom", ""),
    ]
    if t.get("titre"):
        lignes.append("Titre      : %s" % t["titre"])
    if t.get("taille") is not None:
        lignes.append("Taille     : %s octets" % t.get("taille", ""))
    lignes += [
        "Empreinte  : %s  (SHA-256)" % t.get("empreinte", ""),
        "Date       : %s" % utc,
    ]
    if paris:
        lignes.append("             %s" % paris)
    lignes += [
        "Reseau     : Solana, %s" % ("reseau d'essai (devnet)" if t.get("reseau") == "essai" else "reseau principal"),
        "Tampon     : 1 %s depense, jeton %s" % (t.get("symbole", ""), t.get("jeton", "")),
        "Reference  : %s" % t.get("signature", ""),
        "Voir       : %s" % lien_operation(t.get("signature", ""), t.get("reseau")),
        "",
        "Verifier sans ce logiciel : calculer le SHA-256 du fichier, ouvrir le lien ci-dessus, et comparer",
        "l'empreinte avec le texte inscrit dans l'operation (%s)." % texte_du_tampon(t.get("symbole", ""), "<empreinte>"),
        "",
        "Ce que ce tampon prouve : ce fichier, a l'octet pres, existait a cette date.",
        "Ce qu'il ne prouve pas : qui en est l'auteur. Ce n'est ni un depot legal ni un titre de propriete ;",
        "sa valeur de preuve est appreciee par le juge. Garder le fichier d'origine sans le modifier.",
    ]
    return "\n".join(lignes) + "\n"


def envoyer_telegram(texte, env=None, transport=None):
    """Envoie le certificat sur le Telegram du bot (jeton et salon lus dans .env). Sans .env : ne fait rien."""
    env = env if env is not None else os.path.join(os.path.dirname(ICI), ".env")
    reglages = {}
    try:
        with open(env, encoding="utf-8") as f:
            for ligne in f:
                if "=" in ligne and not ligne.lstrip().startswith("#"):
                    cle, valeur = ligne.split("=", 1)
                    reglages[cle.strip()] = valeur.strip().strip("'\"")
    except OSError:
        return False
    jeton, salon = reglages.get("TELEGRAM_BOT_TOKEN"), reglages.get("TELEGRAM_CHAT_ID")
    if not (jeton and salon):
        return False
    corps = urllib.parse.urlencode({"chat_id": salon, "text": texte[:4000], "disable_web_page_preview": "true"}).encode()
    try:
        if transport is not None:
            transport("https://api.telegram.org/bot%s/sendMessage" % jeton, corps)
        else:
            urllib.request.urlopen("https://api.telegram.org/bot%s/sendMessage" % jeton, data=corps, timeout=15).read()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- commandes

def compte_du_jeton(url, adresse, jeton, transport=None):
    """Le compte qui porte les jetons du portefeuille, et combien il en reste (lecture seule)."""
    r = appel(url, "getTokenAccountsByOwner", [adresse, {"mint": jeton}, {"encoding": "jsonParsed", "commitment": "confirmed"}], transport=transport)
    meilleur = (None, 0.0)
    for c in (r or {}).get("value") or []:
        montant = (((c.get("account") or {}).get("data") or {}).get("parsed") or {}).get("info", {}).get("tokenAmount", {})
        avoir = float(montant.get("uiAmountString") or 0)
        if avoir >= meilleur[1]:
            meilleur = (c.get("pubkey"), avoir)
    return meilleur


def retrouver_sur_reseau(url, compte, texte, transport=None):
    """Cherche, dans les 1000 dernieres operations du compte, un tampon deja inscrit avec ce texte (lecture seule).

    Sert a ne jamais payer deux fois : si le registre du VPS est perdu, ou si une depense est partie sans que la
    reponse revienne, le reseau fait foi. Renvoie {"signature", "date"} du plus ancien tampon trouve, ou None.
    """
    r = appel(url, "getSignaturesForAddress", [compte, {"limit": 1000, "commitment": "confirmed"}], transport=transport)
    trouve = None
    for op in r or []:                                                   # du plus recent au plus ancien
        if op.get("err") is not None or not op.get("signature"):
            continue
        memos = [m.split("] ", 1)[-1].strip() for m in str(op.get("memo") or "").split("; ")]
        if texte in memos:
            trouve = {"signature": op["signature"], "date": op.get("blockTime")}
    return trouve


def depenser(config, compte, texte, lancer=None):
    """Depense 1 jeton en inscrivant le texte du tampon. Renvoie la reference de l'operation."""
    lancer = lancer or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=120))
    try:
        r = lancer(["spl-token", "--config", config, "--program-2022", "burn", compte, "1", "--with-memo", texte,
                    "--output", "json"])
    except subprocess.TimeoutExpired:
        raise Arret("le reseau n'a pas repondu a temps")
    if r.returncode != 0:
        raise Arret("tampon refuse par le reseau : %s" % ((r.stderr or r.stdout or "").strip().splitlines() or ["?"])[-1][:160])
    try:
        return json.loads(r.stdout)["signature"]
    except (ValueError, KeyError):
        m = re.search(r"[1-9A-HJ-NP-Za-km-z]{80,90}", r.stdout or "")
        if not m:
            raise Arret("tampon envoye mais reference illisible : %s" % (r.stdout or "")[:120])
        return m.group(0)


def _garder(a, t, entete):
    """Inscrit le tampon au registre, ecrit le certificat, l'affiche (et l'envoie sur Telegram si demande)."""
    os.makedirs(os.path.join(a.donnees, "certificats"), exist_ok=True)
    with open(os.path.join(a.donnees, "tampons.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(t, ensure_ascii=False) + "\n")
    texte = certificat(t)
    chemin = os.path.join(a.donnees, "certificats", "%s_%s.txt" % (a.reseau, t["empreinte"][:16]))
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    dire(entete, "", texte)
    if t["date"] is None:
        dire("Le reseau n'a pas encore confirme la date : relancer la verification dans une minute.")
    if a.telegram and envoyer_telegram(texte):
        dire("Certificat envoye sur Telegram.")
    dire("Certificat garde dans crypto_perso/donnees/certificats/%s" % os.path.basename(chemin))
    return 0


def _un_seul_a_la_fois(donnees):
    """Verrou de fichier : deux tampons ne partent jamais en meme temps (Telegram, guichet, ligne de commande)."""
    try:
        import fcntl
        import tempfile
        dossier = donnees if os.path.isdir(donnees) else tempfile.gettempdir()     # un refus ne cree jamais le dossier
        verrou = open(os.path.join(dossier, "tampon.verrou"), "a")
        fcntl.flock(verrou, fcntl.LOCK_EX)
        return verrou
    except Exception:
        return None


def commande_tamponner(a):
    verrou = _un_seul_a_la_fois(a.donnees)
    try:
        return _tamponner(a)
    finally:
        if verrou is not None:
            verrou.close()


def _tamponner(a):
    registre = os.path.join(a.donnees, "tampons.jsonl")
    empreinte, taille, nom = empreinte_source(a.source)
    ancien = deja_tamponne(registre, a.reseau, empreinte)
    if ancien:
        dire("DEJA_TAMPONNE : ce fichier a deja son tampon, aucun %s depense." % a.symbole, "", certificat(ancien))
        return 0
    compte, avoir = compte_du_jeton(a.url, a.adresse, a.jeton)
    if not compte:
        raise Arret("ce portefeuille n'a plus de %s a depenser" % a.symbole)
    inscrit = texte_du_tampon(a.symbole, empreinte)
    t = {"reseau": a.reseau, "symbole": a.symbole, "jeton": a.jeton, "nom": nom, "titre": (a.titre or "")[:120],
         "taille": taille, "empreinte": empreinte, "signature": None, "date": None}
    retrouve = retrouver_sur_reseau(a.url, compte, inscrit)                # le registre peut manquer : le reseau fait foi
    if retrouve:
        t.update(retrouve)
        return _garder(a, t, "DEJA_TAMPONNE : tampon retrouve sur le reseau, aucun %s depense." % a.symbole)
    if avoir < 1:
        raise Arret("ce portefeuille n'a plus de %s a depenser" % a.symbole)
    sol = (appel(a.url, "getBalance", [a.adresse, {"commitment": "confirmed"}]) or {}).get("value", 0) / 1e9
    if sol < SOL_MINIMUM:
        raise Arret("il faut au moins %s SOL pour les frais de reseau (solde : %.6f)" % (SOL_MINIMUM, sol))
    try:
        t["signature"] = depenser(a.config, compte, inscrit)
    except Arret as ex:                                                    # reponse perdue ? on regarde si le tampon est parti
        for _ in range(ATTENTES_APRES_ECHEC):
            time.sleep(PAUSE_APRES_ECHEC)
            try:
                retrouve = retrouver_sur_reseau(a.url, compte, inscrit)
            except Arret:
                retrouve = None
            if retrouve:
                break
        if not retrouve:
            raise Arret("%s. Aucun tampon trouve sur le reseau apres %d secondes : a priori rien n'a ete depense. "
                        "Attendre deux minutes avant de recommencer : un tampon deja inscrit est alors retrouve "
                        "et n'est jamais paye deux fois." % (ex, int(ATTENTES_APRES_ECHEC * PAUSE_APRES_ECHEC)))
        t.update(retrouve)
        return _garder(a, t, "TAMPON_POSE  1 %s depense (reponse du reseau perdue, tampon retrouve)" % a.symbole)
    try:
        op = lire_operation(a.url, t["signature"], essais=15)
        bilan = controler(op, empreinte, a.symbole, a.jeton)
        if bilan["valide"]:
            t["date"] = bilan["date"]
    except Arret:
        pass
    return _garder(a, t, "TAMPON_POSE  1 %s depense, reste %s" % (a.symbole, ("%f" % (avoir - 1)).rstrip("0").rstrip(".")))


def commande_verifier(a):
    empreinte, taille, nom = empreinte_source(a.source)
    registre = os.path.join(a.donnees, "tampons.jsonl")
    signature, connu = a.signature, None
    if not signature:
        connu = deja_tamponne(registre, a.reseau, empreinte)
        if not connu:
            dire("AUCUN_TAMPON_CONNU pour ce fichier sur le reseau %s." % a.reseau,
                 "Empreinte : %s" % empreinte,
                 "S'il a ete tamponne ailleurs, ajouter la reference du certificat a la fin de la commande.")
            return 1
        signature = connu["signature"]
    if not re.match(r"^[1-9A-HJ-NP-Za-km-z]{80,90}$", signature):
        raise Arret("la reference n'a pas la forme d'une reference Solana")
    bilan = controler(lire_operation(a.url, signature, essais=3), empreinte, None, a.jeton or None)
    if not bilan["valide"]:
        dire("TAMPON_REFUSE : %s" % bilan["raison"], "Fichier   : %s" % nom, "Empreinte : %s" % empreinte)
        return 1
    utc, paris = dates(bilan["date"])
    dire("TAMPON_VALIDE : ce fichier existait le %s" % utc)
    if paris:
        dire("               soit le %s" % paris)
    dire("Fichier   : %s" % nom if taille is None else "Fichier   : %s (%s octets)" % (nom, taille), "Empreinte : %s" % empreinte,
         "Jeton     : %s (%s depense)" % (bilan["jeton"], bilan["unites"]),
         "Voir      : %s" % lien_operation(signature, a.reseau))
    if connu and not connu.get("date") and bilan["date"]:            # la date manquait au moment du tampon : on la complete
        lignes = lire_registre(registre)
        for t in lignes:
            if t.get("signature") == signature:
                t["date"] = bilan["date"]
                with open(os.path.join(a.donnees, "certificats", "%s_%s.txt" % (a.reseau, empreinte[:16])), "w", encoding="utf-8") as f:
                    f.write(certificat(t))
        with open(registre, "w", encoding="utf-8") as f:
            for t in lignes:
                f.write(json.dumps(t, ensure_ascii=False) + "\n")
    return 0


def commande_tampons(a):
    lignes = lire_registre(os.path.join(a.donnees, "tampons.jsonl"))
    if not lignes:
        dire("Aucun tampon pose pour l'instant.")
        return 0
    for t in lignes:
        dire("%s  %-5s  %s  %s  %s" % (dates(t.get("date"))[0], t.get("reseau", ""), t.get("empreinte", "")[:16], t.get("nom", ""),
                                       t.get("titre", "")))
    dire("%d tampon(s). Les certificats sont dans crypto_perso/donnees/certificats/" % len(lignes))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Tampon de date sur Solana")
    p.add_argument("commande", choices=("tamponner", "verifier", "tampons"))
    p.add_argument("--donnees", default=os.environ.get("JETON_DOSSIER") or os.path.join(ICI, "donnees"))
    p.add_argument("--reseau", default="essai")
    p.add_argument("--url", default="")
    p.add_argument("--config", default="")
    p.add_argument("--adresse", default="")
    p.add_argument("--jeton", default="")
    p.add_argument("--symbole", default="")
    p.add_argument("--source", default="")
    p.add_argument("--titre", default="")
    p.add_argument("--signature", default="")
    p.add_argument("--telegram", action="store_true")
    a = p.parse_args(argv)
    try:
        return {"tamponner": commande_tamponner, "verifier": commande_verifier, "tampons": commande_tampons}[a.commande](a)
    except Arret as ex:
        dire("ARRET : %s" % ex)
        return 1


if __name__ == "__main__":
    sys.exit(main())
