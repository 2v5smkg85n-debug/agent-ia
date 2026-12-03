# -*- coding: utf-8 -*-
"""La page d'essai du dossier de photos (crypto_perso/page_dossier) : empreintes, liste, archive, lecture du tampon.

Le coeur de la page est du JavaScript (il tourne dans le navigateur du client). On le lance ici avec Node, sans reseau,
et on recoupe ses resultats avec Python : memes empreintes, archive lisible, meme texte de tampon que tampon.py.
Sans Node sur la machine, ces essais sont ignores (le VPS n'en a pas besoin : la page ne tourne pas sur le VPS)."""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import zipfile

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "crypto_perso", "page_dossier")
NODE = shutil.which("node")


def _lire(nom):
    with open(os.path.join(PAGE, nom), encoding="utf-8") as f:
        return f.read()


def _tampon():
    spec = importlib.util.spec_from_file_location("tampon", os.path.join(RACINE, "crypto_perso", "tampon.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def essai(tmp_path_factory):
    if not NODE:
        pytest.skip("Node absent : le coeur de la page n'est pas essaye ici")
    travail = tmp_path_factory.mktemp("page_dossier")
    fait = subprocess.run([NODE, os.path.join(RACINE, "tests", "page_dossier_essai.js"), str(travail)],
                          capture_output=True, text=True, timeout=120)
    assert fait.returncode == 0, fait.stderr[-2000:]
    with open(travail / "resultat.json", encoding="utf-8") as f:
        return travail, json.load(f)


def test_empreintes_identiques_a_la_reference(essai):
    _, r = essai
    assert r["limites"] is True and r["morceaux"] is True


def test_liste_stable_et_relue(essai):
    travail, r = essai
    assert r["deterministe"] is True
    lignes = r["texte"].split("\n")
    assert lignes[0] == "ELI7-DOSSIER:1"
    assert lignes[1] == "Titre: Etat des lieux 12 rue X"
    assert lignes[2].startswith("Préparé le: 2026-12-03T06:40:00Z")
    assert lignes[3] == "Fichiers: 5"
    # l'ordre des fichiers ne depend pas de l'ordre de choix, et 9 passe avant 10
    assert r["relue"]["noms"] == ["a 9.jpg", "a 10.jpg", "b.pdf", "été 1.jpg", "vide.dat"]
    assert r["relue"]["titre"] == "Etat des lieux 12 rue X"
    assert r["refus"] == [True, True, True]
    # l'empreinte du dossier est simplement celle du fichier liste : Python trouve la meme
    with open(travail / "dossier_eli7.txt", "rb") as f:
        assert hashlib.sha256(f.read()).hexdigest() == r["empreinte"]


def test_archive_lisible_et_fidele(essai):
    travail, r = essai
    with zipfile.ZipFile(travail / "dossier.zip") as z:
        assert z.testzip() is None
        noms = z.namelist()
        assert noms[-1] == "dossier_eli7.txt" and len(noms) == 6
        attendu = {}
        for ligne in z.read("dossier_eli7.txt").decode("utf-8").split("\n"):
            m = re.match(r"^([0-9a-f]{64})\t(\d+)\t(.+)$", ligne)
            if m:
                attendu[m.group(3)] = (m.group(1), int(m.group(2)))
        assert len(attendu) == 5
        for nom, (empreinte, taille) in attendu.items():
            contenu = z.read(nom)
            assert len(contenu) == taille and hashlib.sha256(contenu).hexdigest() == empreinte
    assert r["intact"] == {"compte": {"intact": 5, "modifie": 0, "absent": 0}, "complet": True, "enTrop": []}


def test_fichier_modifie_absent_ou_en_trop_est_signale(essai):
    _, r = essai
    assert r["abime"]["complet"] is False
    assert r["abime"]["compte"] == {"intact": 3, "modifie": 1, "absent": 1}
    assert r["abime"]["enTrop"] == ["intrus.png"]
    assert r["noms"] == ["a.jpg", "A (2).jpg", "a (3).jpg", "dir_x", "fichier", "fichier (2)"]


def test_meme_texte_de_tampon_que_le_script(essai):
    _, r = essai
    assert r["texteTampon"] == _tampon().texte_du_tampon("ELI7", "0" * 64)


def test_seul_un_tampon_complet_est_accepte(essai):
    _, r = essai
    reseau = r["reseau"]
    bon = reseau["bon"]["trouve"]
    assert bon["reference"] == "ANCIENNE"                      # deux tampons identiques : le plus ancien fait foi
    assert bon["date"] == 1796280000 and bon["lien"].endswith("/tx/ANCIENNE")
    assert reseau["bon"]["appels"] == ["getSignaturesForAddress", "getTransaction"]
    assert reseau["aucun"]["trouve"] is None and reseau["aucun"]["appels"] == ["getSignaturesForAddress"]
    for cas in ("echec", "fauxJeton", "fauxCompte", "fauxTexte", "opEchouee"):
        assert reseau[cas]["trouve"] is None, cas
    assert "ne répond pas" in r["panne"] and r["invalide"] is True
    assert r["date"].startswith("3 décembre 2026") and "07:07:52" in r["date"]


def test_la_page_ne_garde_rien_et_ne_promet_rien():
    code = _lire("app.js") + _lire("noyau.js")
    for interdit in ("sessionStorage", "indexedDB", "document.cookie", "innerHTML", "alert(", "confirm("):
        assert interdit not in code, interdit
    # seule chose gardee, et seulement quand un vrai paiement est branche : la liste du dossier paye, sur l'appareil du client
    assert code.count("localStorage") == 3 and "localStorage" not in _lire("noyau.js")
    assert "gardée sur cet appareil" in _lire("app.js")
    # un seul echange avec l'exterieur : la lecture du reseau, et jamais par le point d'acces qui refuse les navigateurs en premier
    assert re.findall(r"https://[^'\"\s]+", _lire("noyau.js")) == [
        "https://solana-rpc.publicnode.com", "https://api.mainnet-beta.solana.com", "https://explorer.solana.com/tx/"]
    assert "https://" not in _lire("app.js")
    page = _lire("index.html")
    texte = re.sub(r"<[^>]+>", " ", page).lower()
    for mot in ("certifié", "officiel", "irréfutable", "garanti", "incontestable"):
        assert mot not in texte, mot
    assert "ni un horodatage qualifié" in texte                 # le mot n'apparait que pour dire ce que le tampon n'est pas
    assert texte.count("qualifié") == 1
    assert "aucun paiement" in texte and "il ne le remplace pas" in texte
    assert page.count("<h1") == 1 and 'lang="fr"' in page
    assert "stripe" not in page.lower() and "stripe.com" not in code.lower()     # mode essai : aucun paiement reel branche


def test_exemple_embarque_est_le_fichier_deja_tamponne():
    m = re.search(r"var EXEMPLE = (.*?);\n", _lire("app.js"), re.S)
    morceaux = re.findall(r"'((?:[^'\\]|\\.)*)'", m.group(1))
    texte = "".join(morceaux).replace("\\n", "\n")
    assert hashlib.sha256(texte.encode("utf-8")).hexdigest() == "5ebf433c622ae2b1704ec26f0c05eedebc2e635df967a350a40181314ba38257"


def test_paiement_reel_eteint_par_defaut_et_lien_sur():
    """Sans lien regle, la page reste en paiement simule. Le lien de paiement n'accepte qu'une adresse https simple."""
    noyau, app = _lire("noyau.js"), _lire("app.js")
    assert "var PAIEMENT = { lien: '', vendeur: '', contact: '' };" in noyau                      # eteint dans le depot
    assert "client_reference_id=" in noyau and "D.lienPaiement(etat.empreinte)" in app
    if not NODE:
        pytest.skip("Node absent")
    code = ("const D=require(%s);const e='ab'.repeat(32);const r=[D.lienPaiement(e),"
            "D.lienPaiement(e,'https://buy.stripe.com/test_aB3-x'),D.lienPaiement(e,'http://buy.stripe.com/x'),"
            "D.lienPaiement(e,'javascript:alert(1)'),D.lienPaiement(e,'https://buy.stripe.com/x?a=b'),"
            "D.lienPaiement('abc','https://buy.stripe.com/x'),D.lienPaiement(e.toUpperCase(),'https://buy.stripe.com/x')];"
            "console.log(JSON.stringify(r))") % json.dumps(os.path.join(PAGE, "noyau.js"))
    fait = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
    assert fait.returncode == 0, fait.stderr[-500:]
    assert json.loads(fait.stdout) == ["", "https://buy.stripe.com/test_aB3-x?client_reference_id=" + "ab" * 32, "", "", "", "", ""]
