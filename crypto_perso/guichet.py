#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""guichet.py — poser le tampon de date tout seul quand un client a paye.

Principe : le client prepare son dossier sur la page ; la page calcule l'empreinte du dossier sur son appareil et
l'attache au paiement (reference du lien de paiement Stripe). Ce guichet REGARDE les paiements termines chez Stripe
(lecture seule, aucun port ouvert sur le VPS), et pour chaque paiement regle pose le tampon de cette empreinte en
passant par crypto_perso/creer_jeton.sh. Aucun fichier du client n'arrive jamais sur le VPS, aucune donnee
personnelle n'est gardee : seulement la reference du paiement, le montant et l'empreinte.

Le guichet est ETEINT tant que le fichier .env ne contient pas GUICHET_ACTIF=oui et STRIPE_CLE=... :
  GUICHET_ACTIF=oui            allume le guichet
  STRIPE_CLE=rk_...            cle Stripe (de preference une cle restreinte, lecture seule des sessions de paiement)
  GUICHET_LIEN=plink_...       facultatif : ne regarder que ce lien de paiement
  GUICHET_PRIX_CENTIMES=300    montant minimum attendu, en centimes d'euro (300 par defaut)
  GUICHET_MAX_JOUR=50          tampons au plus par 24 heures (50 par defaut)
  GUICHET_ESSAI=tamponner      facultatif : avec une cle Stripe d'essai, poser quand meme un vrai tampon

Securites : un paiement n'est servi qu'une fois ; un paiement d'essai ne depense rien (sauf GUICHET_ESSAI=tamponner) ;
seuls les paiements regles, en euros, du bon montant et posterieurs a l'allumage sont servis ; plafond par 24 heures ;
un paiement sans empreinte valable n'est jamais servi : le proprietaire est prevenu pour le rembourser.

Commandes :  python3 crypto_perso/guichet.py etat | passe | boucle | essai | reprendre
Bibliotheque standard seule (Python 3.10). La cle Stripe n'est jamais affichee ni ecrite ailleurs que dans .env.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(ICI, "creer_jeton.sh")
STRIPE = "https://api.stripe.com/v1/checkout/sessions"
EMPREINTE = re.compile(r"^[0-9a-f]{64}$")
PAUSE = 30                    # secondes entre deux regards quand le guichet est allume
PAUSE_ETEINT = 60             # secondes entre deux lectures de .env quand il est eteint
PAGES_MAX = 10                # au plus 1000 paiements relus par passage
ESSAIS_MAX = 5                # apres 5 echecs de tampon pour un meme paiement : on previent et on arrete d'insister
RECUL_MAX = 30 * 86400        # on ne remonte jamais a plus de 30 jours


class Arret(Exception):
    pass


def dire(*lignes):
    for ligne in lignes:
        print(ligne, flush=True)


# ---------------------------------------------------------------- reglages et memoire

def donnees():
    return os.environ.get("JETON_DOSSIER") or os.path.join(ICI, "donnees")


def lire_env(chemin=None):
    """Les reglages du fichier .env (a la racine du depot). Fichier absent : aucun reglage."""
    chemin = chemin or os.environ.get("GUICHET_ENV") or os.path.join(os.path.dirname(ICI), ".env")
    reglages = {}
    try:
        with open(chemin, encoding="utf-8") as f:
            for ligne in f:
                if "=" in ligne and not ligne.lstrip().startswith("#"):
                    cle, valeur = ligne.split("=", 1)
                    reglages[cle.strip()] = valeur.strip().strip("'\"")
    except OSError:
        pass
    return reglages


def _entier(valeur, defaut, minimum=0):
    try:
        return max(minimum, int(str(valeur).strip()))
    except (TypeError, ValueError):
        return defaut


def reglages(env=None):
    """Les reglages utiles, deja controles. La cle n'en sort que pour l'appel a Stripe."""
    env = lire_env() if env is None else env
    cle = env.get("STRIPE_CLE", "")
    return {
        "actif": env.get("GUICHET_ACTIF", "").lower() == "oui" and bool(cle),
        "cle": cle,
        "cle_essai": "_test_" in cle,
        "lien": env.get("GUICHET_LIEN", "") if re.match(r"^plink_[A-Za-z0-9]+$", env.get("GUICHET_LIEN", "")) else "",
        "prix": _entier(env.get("GUICHET_PRIX_CENTIMES"), 300, 50),
        "max_jour": _entier(env.get("GUICHET_MAX_JOUR"), 50),
        "essai_tamponne": env.get("GUICHET_ESSAI", "").lower() == "tamponner",
        "symbole": env.get("TAMPON_SYMBOLE", ""),
    }


def _chemin(nom):
    return os.path.join(donnees(), nom)


def lire_etat():
    try:
        with open(_chemin("guichet_etat.json"), encoding="utf-8") as f:
            etat = json.load(f)
            return etat if isinstance(etat, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire_etat(etat):
    os.makedirs(donnees(), exist_ok=True)
    provisoire = _chemin("guichet_etat.json.tmp")
    with open(provisoire, "w", encoding="utf-8") as f:
        json.dump(etat, f)
    os.replace(provisoire, _chemin("guichet_etat.json"))


def lire_ventes():
    lignes = []
    try:
        with open(_chemin("guichet.jsonl"), encoding="utf-8") as f:
            for ligne in f:
                try:
                    lignes.append(json.loads(ligne))
                except ValueError:
                    continue
    except OSError:
        pass
    return lignes


def noter(vente):
    os.makedirs(donnees(), exist_ok=True)
    with open(_chemin("guichet.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(vente, ensure_ascii=False) + "\n")


def symbole(regl):
    """Le jeton depense : TAMPON_SYMBOLE, sinon le dernier jeton cree sur le reseau principal."""
    if regl.get("symbole"):
        return regl["symbole"]
    dernier = None
    try:
        with open(_chemin("jetons.jsonl"), encoding="utf-8") as f:
            for ligne in f:
                try:
                    j = json.loads(ligne)
                except ValueError:
                    continue
                if j.get("reseau") == "reel" and j.get("symbole"):
                    dernier = j["symbole"]
    except OSError:
        pass
    return dernier


# ---------------------------------------------------------------- Stripe (lecture seule)

def appel_stripe(cle, parametres, transport=None):
    """Une page de paiements termines. Leve Arret avec un message qui ne contient jamais la cle."""
    url = STRIPE + "?" + urllib.parse.urlencode(parametres)
    if transport is not None:
        return transport(url)
    requete = urllib.request.Request(url, headers={"Authorization": "Bearer " + cle})
    try:
        with urllib.request.urlopen(requete, timeout=20) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as ex:
        if ex.code in (401, 403):
            raise Arret("CLE_REFUSEE : Stripe refuse la cle (code %d)" % ex.code)
        raise Arret("Stripe a repondu par le code %d" % ex.code)
    except Exception as ex:
        raise Arret("Stripe injoignable (%s)" % type(ex).__name__)


def paiements_termines(regl, depuis, transport=None):
    """Les paiements termines depuis la date donnee, du plus ancien au plus recent."""
    trouves, curseur = [], None
    for _ in range(PAGES_MAX):
        parametres = {"status": "complete", "limit": 100, "created[gte]": int(depuis)}
        if regl.get("lien"):
            parametres["payment_link"] = regl["lien"]
        if curseur:
            parametres["starting_after"] = curseur
        page = appel_stripe(regl["cle"], parametres, transport)
        lot = [s for s in (page.get("data") or []) if isinstance(s, dict) and s.get("id")]
        trouves.extend(lot)
        if not page.get("has_more") or not lot:
            break
        curseur = lot[-1]["id"]
    return sorted(trouves, key=lambda s: s.get("created") or 0)


def juger(session, regl):
    """Que faire d'un paiement ? Renvoie (decision, empreinte, raison). Fonction pure.

    decisions : "tamponner", "essai" (paiement d'essai : rien n'est depense), "attendre" (pas encore regle),
    "refuser" (regle mais inutilisable : le proprietaire doit rembourser).
    """
    if session.get("status") != "complete" or session.get("payment_status") != "paid":
        return "attendre", "", "paiement pas encore regle"
    reference = str(session.get("client_reference_id") or "").strip().lower()
    if not EMPREINTE.match(reference):
        return "refuser", "", "paiement sans empreinte de dossier"
    if str(session.get("currency") or "").lower() != "eur":
        return "refuser", reference, "paiement dans une autre monnaie que l'euro"
    if int(session.get("amount_total") or 0) < regl["prix"]:
        return "refuser", reference, "montant inferieur au prix"
    if not session.get("livemode"):
        if regl.get("essai_tamponne"):
            return "tamponner", reference, "paiement d'essai, tampon demande"
        return "essai", reference, "paiement d'essai : rien n'est depense"
    return "tamponner", reference, ""


# ---------------------------------------------------------------- le tampon

def poser(empreinte, jeton, lancer=None):
    """Pose le tampon d'une empreinte. Renvoie (etat, sortie) : etat = "pose", "deja", ou "echec"."""
    env = dict(os.environ, TAMPON_TELEGRAM="non")
    commande = ["bash", SCRIPT, "tamponner", "reel", jeton, "sha256:" + empreinte, "Dossier date"]
    try:
        if lancer is not None:
            code, sortie = lancer(commande)
        else:
            r = subprocess.run(commande, capture_output=True, text=True, timeout=300, env=env)
            code, sortie = r.returncode, (r.stdout or "").strip() or (r.stderr or "").strip()[-300:]
    except subprocess.TimeoutExpired:
        return "echec", "le reseau n'a pas repondu a temps"
    except Exception as ex:
        return "echec", type(ex).__name__
    if code == 0 and "TAMPON_POSE" in sortie:
        return "pose", sortie
    if code == 0 and "DEJA_TAMPONNE" in sortie:
        return "deja", sortie
    return "echec", (sortie.splitlines() or ["sans reponse"])[0][:200]


def _reference(sortie):
    m = re.search(r"^Reference\s*:\s*([1-9A-HJ-NP-Za-km-z]{80,90})\s*$", sortie or "", re.M)
    return m.group(1) if m else ""


def euros(centimes):
    return ("%.2f" % (int(centimes or 0) / 100.0)).replace(".", ",") + " €"


def prevenir(texte, envoyer=None):
    """Previent le proprietaire sur Telegram (jeton et salon du bot lus dans .env). Sans Telegram : ne fait rien."""
    if envoyer is not None:
        return envoyer(texte)
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("tampon", os.path.join(ICI, "tampon.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.envoyer_telegram(texte, env=os.environ.get("GUICHET_ENV"))
    except Exception:
        return False


# ---------------------------------------------------------------- un passage

def passer(regl=None, transport=None, lancer=None, envoyer=None, maintenant=None):
    """Un regard sur les paiements. Renvoie un bilan : {"etat", "servis", "refuses", "attente", "message"}."""
    regl = reglages() if regl is None else regl
    maintenant = maintenant or time.time()
    bilan = {"etat": "eteint", "servis": 0, "refuses": 0, "attente": 0, "message": ""}
    if not regl["actif"]:
        bilan["message"] = "guichet eteint (GUICHET_ACTIF=oui et STRIPE_CLE absents de .env)"
        return bilan
    jeton = symbole(regl)
    if not jeton:
        bilan.update(etat="arret", message="aucun jeton cree sur le reseau principal : pas de tampon possible")
        return bilan
    etat = lire_etat()
    if not etat.get("depuis"):
        etat["depuis"] = int(maintenant)                       # les paiements d'avant l'allumage ne sont jamais servis
        ecrire_etat(etat)
    depuis = max(int(etat["depuis"]), int(maintenant) - RECUL_MAX)
    try:
        sessions = paiements_termines(regl, depuis, transport)
    except Arret as ex:
        bilan.update(etat="arret", message=str(ex))
        if str(ex).startswith("CLE_REFUSEE") and (not etat.get("alerte_cle") or maintenant - etat["alerte_cle"] > 86400):
            etat["alerte_cle"] = int(maintenant)
            ecrire_etat(etat)
            prevenir("Guichet du tampon : Stripe refuse la cle. Aucun paiement n'est servi tant qu'elle n'est pas "
                     "corrigee dans .env.", envoyer)
        return bilan
    bilan["etat"] = "allume"
    ventes = lire_ventes()
    connus = {v.get("session") for v in ventes}
    poses_24h = sum(1 for v in ventes if v.get("etat") in ("pose",) and v.get("quand", 0) > maintenant - 86400)
    echecs = etat.setdefault("echecs", {})
    for s in sessions:
        if s["id"] in connus:
            continue
        decision, empreinte, raison = juger(s, regl)
        if decision == "attendre":
            bilan["attente"] += 1
            continue
        vente = {"session": s["id"], "quand": int(maintenant), "paye": s.get("created"),
                 "centimes": int(s.get("amount_total") or 0), "empreinte": empreinte, "reel": bool(s.get("livemode"))}
        if decision == "refuser":
            vente.update(etat="refuse", raison=raison)
            noter(vente)
            connus.add(s["id"])
            bilan["refuses"] += 1
            prevenir("Guichet du tampon : paiement de %s recu mais non servi (%s). A rembourser dans Stripe : %s"
                     % (euros(vente["centimes"]), raison, s["id"]), envoyer)
            continue
        if decision == "essai":
            vente.update(etat="essai", raison=raison)
            noter(vente)
            connus.add(s["id"])
            prevenir("Guichet du tampon : paiement d'essai reconnu (%s). Rien n'est depense, aucun tampon pose."
                     % euros(vente["centimes"]), envoyer)
            continue
        if poses_24h >= regl["max_jour"]:
            bilan["attente"] += 1
            if (not etat.get("alerte_plafond") or maintenant - etat["alerte_plafond"] > 86400):
                etat["alerte_plafond"] = int(maintenant)
                prevenir("Guichet du tampon : plafond de %d tampons en 24 heures atteint. Les paiements suivants "
                         "attendent ; ils seront servis des que le plafond se libere." % regl["max_jour"], envoyer)
            continue
        if echecs.get(s["id"], 0) >= ESSAIS_MAX:
            bilan["attente"] += 1
            continue
        resultat, sortie = poser(empreinte, jeton, lancer)
        if resultat == "echec":
            echecs[s["id"]] = echecs.get(s["id"], 0) + 1
            bilan["attente"] += 1
            if echecs[s["id"]] == ESSAIS_MAX:
                prevenir("Guichet du tampon : %d essais sans reussir a poser le tampon d'un paiement de %s (%s). "
                         "Je n'insiste plus sur celui-ci. Corriger la cause puis lancer : python3 crypto_perso/guichet.py "
                         "reprendre — ou rembourser dans Stripe : %s"
                         % (ESSAIS_MAX, euros(vente["centimes"]), sortie, s["id"]), envoyer)
            continue
        echecs.pop(s["id"], None)
        double = any(v.get("empreinte") == empreinte and v.get("etat") in ("pose", "deja") for v in ventes)
        double = double and resultat == "deja"
        vente.update(etat="double" if double else resultat, reference=_reference(sortie))
        ventes.append(vente)
        noter(vente)
        connus.add(s["id"])
        bilan["servis"] += 1
        if resultat == "pose":
            poses_24h += 1
        prevenir("Vente : %s%s. %s\nEmpreinte : %s%s"
                 % (euros(vente["centimes"]), "" if vente["reel"] else " (paiement d'essai)",
                    "Tampon pose." if resultat == "pose" else
                    ("Ce dossier a ete paye deux fois : rien n'est depense, second paiement a rembourser dans Stripe : %s"
                     % s["id"]) if double else "Ce dossier avait deja son tampon : rien n'est depense.",
                    empreinte, ("\nhttps://explorer.solana.com/tx/" + vente["reference"]) if vente["reference"] else ""),
                 envoyer)
    ecrire_etat(etat)
    return bilan


# ---------------------------------------------------------------- bilan

def bilan_ventes(maintenant=None, objectif=2000.0):
    """Le texte du bilan : ventes servies, recettes, et ou on en est de l'objectif mensuel."""
    maintenant = maintenant or time.time()
    regl = reglages()
    ventes = lire_ventes()
    reelles = [v for v in ventes if v.get("reel") and v.get("etat") in ("pose", "deja")]
    mois = [v for v in reelles if v.get("quand", 0) > maintenant - 30 * 86400]
    brut_mois = sum(v.get("centimes", 0) for v in mois) / 100.0
    lignes = ["GUICHET DU TAMPON",
              "Etat : %s" % ("allume" + (" (cle Stripe d'essai)" if regl["cle_essai"] else "") if regl["actif"]
                             else "eteint (aucun paiement n'est regarde)"),
              "Ventes servies depuis le debut : %d" % len(reelles),
              "Sur 30 jours : %d vente(s), %s encaisses avant frais et cotisations" % (len(mois), euros(brut_mois * 100)),
              "Objectif : %s par mois. Atteint a %.1f %% (avant frais et cotisations)."
              % (euros(objectif * 100), 100.0 * brut_mois / objectif if objectif else 0.0)]
    autres = {}
    for v in ventes:
        if v.get("etat") in ("refuse", "essai", "double"):
            autres[v["etat"]] = autres.get(v["etat"], 0) + 1
    if autres.get("refuse") or autres.get("double"):
        lignes.append("Paiements non servis ou en double, a rembourser : %d" % (autres.get("refuse", 0) + autres.get("double", 0)))
    if autres.get("essai"):
        lignes.append("Paiements d'essai reconnus : %d" % autres["essai"])
    en_panne = sum(1 for n in (lire_etat().get("echecs") or {}).values() if n >= ESSAIS_MAX)
    if en_panne:
        lignes.append("Paiements en panne de tampon : %d (python3 crypto_perso/guichet.py reprendre)" % en_panne)
    return "\n".join(lignes)


# ---------------------------------------------------------------- commandes

def commande_essai():
    """Essai a blanc, sans Stripe et sans rien depenser : quatre faux paiements, un seul doit etre servi."""
    faux = {"data": [
        {"id": "cs_essai_bon", "status": "complete", "payment_status": "paid", "currency": "eur", "amount_total": 300,
         "livemode": True, "created": 1000, "client_reference_id": "ab" * 32},
        {"id": "cs_essai_sans_empreinte", "status": "complete", "payment_status": "paid", "currency": "eur",
         "amount_total": 300, "livemode": True, "created": 1001, "client_reference_id": None},
        {"id": "cs_essai_trop_peu", "status": "complete", "payment_status": "paid", "currency": "eur", "amount_total": 100,
         "livemode": True, "created": 1002, "client_reference_id": "cd" * 32},
        {"id": "cs_essai_carte_de_test", "status": "complete", "payment_status": "paid", "currency": "eur",
         "amount_total": 300, "livemode": False, "created": 1003, "client_reference_id": "ef" * 32}], "has_more": False}
    regl = {"actif": True, "cle": "", "cle_essai": False, "lien": "", "prix": 300, "max_jour": 50,
            "essai_tamponne": False, "symbole": "ELI7"}
    attendu = {"cs_essai_bon": "tamponner", "cs_essai_sans_empreinte": "refuser", "cs_essai_trop_peu": "refuser",
               "cs_essai_carte_de_test": "essai"}
    bon = True
    for s in faux["data"]:
        decision, _, raison = juger(s, regl)
        juste = decision == attendu[s["id"]]
        bon = bon and juste
        dire("%-26s -> %-9s %s %s" % (s["id"], decision, "(%s)" % raison if raison else "", "" if juste else " INATTENDU"))
    dire("GUICHET_ESSAI_OK : rien n'a ete depense, Stripe n'a pas ete appele." if bon else "GUICHET_ESSAI_ECHEC")
    return 0 if bon else 1


def commande_reprendre():
    etat = lire_etat()
    combien = len(etat.get("echecs") or {})
    etat["echecs"] = {}
    ecrire_etat(etat)
    dire("%d paiement(s) en panne seront reessayes au prochain passage." % combien)
    return 0


def commande_boucle():
    dire("Guichet du tampon demarre. Eteint tant que .env ne contient pas GUICHET_ACTIF=oui et STRIPE_CLE.")
    dernier = None
    while True:
        try:
            b = passer()
        except Exception as ex:                                # le guichet ne meurt pas sur une erreur imprevue
            b = {"etat": "arret", "servis": 0, "refuses": 0, "attente": 0, "message": "erreur %s" % type(ex).__name__}
        resume = (b["etat"], b["message"], b["attente"])
        if b["servis"] or b["refuses"] or resume != dernier:
            dire("%s  etat=%s servis=%d refuses=%d attente=%d %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), b["etat"],
                                                                 b["servis"], b["refuses"], b["attente"], b["message"]))
            dernier = resume
        time.sleep(PAUSE if b["etat"] == "allume" else PAUSE_ETEINT)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    commande = argv[0] if argv else "etat"
    if commande == "etat":
        dire(bilan_ventes())
        return 0
    if commande == "passe":
        b = passer()
        dire("etat=%s servis=%d refuses=%d attente=%d %s" % (b["etat"], b["servis"], b["refuses"], b["attente"], b["message"]))
        return 0 if b["etat"] != "arret" else 1
    if commande == "essai":
        return commande_essai()
    if commande == "reprendre":
        return commande_reprendre()
    if commande == "boucle":
        return commande_boucle()
    dire("Commandes : etat | passe | boucle | essai | reprendre")
    return 1


if __name__ == "__main__":
    sys.exit(main())
