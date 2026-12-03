# -*- coding: utf-8 -*-
"""Le guichet du tampon (crypto_perso/guichet.py) : un paiement regle = un tampon, jamais deux, rien sans paiement."""
import importlib.util
import json
import os
import urllib.parse

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
E1, E2, E3 = "ab" * 32, "cd" * 32, "ef" * 32
SIG = "5" * 88


def _module(nom):
    spec = importlib.util.spec_from_file_location(nom, os.path.join(RACINE, "crypto_perso", nom + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _session(identifiant, empreinte=E1, **champs):
    s = {"id": identifiant, "status": "complete", "payment_status": "paid", "currency": "eur", "amount_total": 300,
         "livemode": True, "created": 2000, "client_reference_id": empreinte}
    s.update(champs)
    return s


class Banc:
    """Un faux Stripe, un faux script de tampon, un faux Telegram : tout est note, rien ne sort de la machine."""

    def __init__(self, tmp_path, monkeypatch, **reglages):
        self.g = _module("guichet")
        self.dossier = tmp_path / "donnees"
        self.dossier.mkdir()
        monkeypatch.setenv("JETON_DOSSIER", str(self.dossier))
        monkeypatch.setenv("GUICHET_ENV", str(tmp_path / "absent.env"))
        (self.dossier / "jetons.jsonl").write_text(json.dumps({"reseau": "essai", "symbole": "TEST"}) + "\n"
                                                   + json.dumps({"reseau": "reel", "symbole": "ELI7"}) + "\n")
        self.regl = {"actif": True, "cle": "rk_live_SECRET", "cle_essai": False, "lien": "", "prix": 300, "max_jour": 50,
                     "essai_tamponne": False, "symbole": ""}
        self.regl.update(reglages)
        self.sessions, self.urls, self.commandes, self.messages = [], [], [], []
        self.reponse = (0, "TAMPON_POSE  1 ELI7 depense\n\nReference  : %s\n" % SIG)
        self.panne = None

    def transport(self, url):
        self.urls.append(url)
        if self.panne:
            raise self.g.Arret(self.panne)
        return {"data": list(reversed(self.sessions)), "has_more": False}        # Stripe : du plus recent au plus ancien

    def lancer(self, commande):
        self.commandes.append(commande)
        return self.reponse

    def envoyer(self, texte):
        self.messages.append(texte)
        return True

    def passer(self, maintenant=5000):
        return self.g.passer(self.regl, self.transport, self.lancer, self.envoyer, maintenant)

    def ventes(self):
        return self.g.lire_ventes()


def test_reglages_eteint_par_defaut():
    g = _module("guichet")
    assert g.reglages({})["actif"] is False
    assert g.reglages({"GUICHET_ACTIF": "oui"})["actif"] is False                     # sans cle : eteint
    assert g.reglages({"STRIPE_CLE": "rk_live_x"})["actif"] is False                  # sans accord : eteint
    r = g.reglages({"GUICHET_ACTIF": "oui", "STRIPE_CLE": "rk_test_x", "GUICHET_LIEN": "plink_1AbC",
                    "GUICHET_PRIX_CENTIMES": "500", "GUICHET_MAX_JOUR": "abc"})
    assert r["actif"] and r["cle_essai"] and r["lien"] == "plink_1AbC" and r["prix"] == 500 and r["max_jour"] == 50
    assert g.reglages({"GUICHET_ACTIF": "oui", "STRIPE_CLE": "rk_live_x", "GUICHET_LIEN": "x&status=open"})["lien"] == ""
    assert g.reglages({"GUICHET_ACTIF": "oui", "STRIPE_CLE": "rk_live_x", "GUICHET_PRIX_CENTIMES": "0"})["prix"] == 50


def test_juger_un_paiement():
    g = _module("guichet")
    regl = {"prix": 300, "essai_tamponne": False}
    assert g.juger(_session("a"), regl) == ("tamponner", E1, "")
    assert g.juger(_session("a", E1.upper()), regl)[:2] == ("tamponner", E1)
    assert g.juger(_session("a", payment_status="unpaid"), regl)[0] == "attendre"
    assert g.juger(_session("a", status="open"), regl)[0] == "attendre"
    for mauvaise in (None, "", "abc", E1 + "0", "g" * 64, "../../etc/passwd", E1 + " ; rm -rf /"):
        assert g.juger(_session("a", mauvaise), regl)[0] == "refuser"
    assert g.juger(_session("a", amount_total=299), regl)[0] == "refuser"
    assert g.juger(_session("a", currency="usd"), regl)[0] == "refuser"
    assert g.juger(_session("a", livemode=False), regl)[0] == "essai"               # carte de test : rien n'est depense
    assert g.juger(_session("a", livemode=False), {"prix": 300, "essai_tamponne": True})[0] == "tamponner"


def test_eteint_ne_regarde_rien(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch, actif=False)
    b.sessions = [_session("cs_1")]
    assert b.passer()["etat"] == "eteint"
    assert b.urls == [] and b.commandes == [] and b.messages == [] and b.ventes() == []


def test_un_paiement_un_tampon_jamais_deux(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch, lien="plink_1AbC")
    b.sessions = [_session("cs_1", E1), _session("cs_2", E2, created=2001)]
    bilan = b.passer()
    assert bilan["etat"] == "allume" and bilan["servis"] == 2
    assert [c[1:] for c in b.commandes] == [
        [os.path.join(RACINE, "crypto_perso", "creer_jeton.sh"), "tamponner", "reel", "ELI7", "sha256:" + E1, "Dossier date"],
        [os.path.join(RACINE, "crypto_perso", "creer_jeton.sh"), "tamponner", "reel", "ELI7", "sha256:" + E2, "Dossier date"]]
    requete = urllib.parse.parse_qs(urllib.parse.urlparse(b.urls[0]).query)
    assert requete["status"] == ["complete"] and requete["payment_link"] == ["plink_1AbC"] and requete["created[gte]"] == ["5000"]
    assert "rk_live_SECRET" not in b.urls[0]                                         # la cle ne voyage jamais dans l'adresse
    ventes = b.ventes()
    assert [(v["session"], v["etat"], v["empreinte"], v["centimes"], v["reference"]) for v in ventes] == [
        ("cs_1", "pose", E1, 300, SIG), ("cs_2", "pose", E2, 300, SIG)]
    assert all(set(v) <= {"session", "quand", "paye", "centimes", "empreinte", "reel", "etat", "reference"} for v in ventes)
    assert len(b.messages) == 2 and "3,00 €" in b.messages[0] and "Tampon pose" in b.messages[0] and SIG in b.messages[0]
    assert b.passer(5030)["servis"] == 0 and len(b.commandes) == 2                   # second regard : rien de plus
    assert "rk_live_SECRET" not in json.dumps(ventes) + " ".join(b.messages)


def test_les_paiements_d_avant_l_allumage_ne_sont_pas_demandes(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    b.passer(5000)
    b.passer(9000)
    depuis = [urllib.parse.parse_qs(urllib.parse.urlparse(u).query)["created[gte]"][0] for u in b.urls]
    assert depuis == ["5000", "5000"]                                               # la date d'allumage, jamais avant
    b.passer(5000 + 40 * 86400)
    assert urllib.parse.parse_qs(urllib.parse.urlparse(b.urls[-1]).query)["created[gte]"] == [str(5000 + 10 * 86400)]


def test_paiement_inutilisable_previent_sans_rien_depenser(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    b.sessions = [_session("cs_sans", None), _session("cs_peu", E2, amount_total=100), _session("cs_test", E3, livemode=False),
                  _session("cs_ouvert", E1, payment_status="unpaid")]
    bilan = b.passer()
    assert bilan["refuses"] == 2 and bilan["servis"] == 0 and bilan["attente"] == 1 and b.commandes == []
    assert {v["session"]: v["etat"] for v in b.ventes()} == {"cs_sans": "refuse", "cs_peu": "refuse", "cs_test": "essai"}
    assert sum("A rembourser dans Stripe" in m for m in b.messages) == 2 and sum("essai" in m for m in b.messages) == 1
    b.messages.clear()
    assert b.passer(5030)["refuses"] == 0 and b.messages == []                        # prevenu une seule fois
    b.sessions[3]["payment_status"] = "paid"                                          # le paiement en attente finit par etre regle
    assert b.passer(5060)["servis"] == 1 and len(b.commandes) == 1


def test_paiement_d_essai_tamponne_seulement_sur_demande(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch, essai_tamponne=True)
    b.sessions = [_session("cs_test", E1, livemode=False)]
    assert b.passer()["servis"] == 1 and len(b.commandes) == 1
    assert b.ventes()[0]["reel"] is False and "paiement d'essai" in b.messages[0]
    assert "Ventes servies depuis le debut : 0" in b.g.bilan_ventes(5100)             # un essai n'est pas une vente


def test_dossier_deja_tamponne_ne_depense_rien(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    b.reponse = (0, "DEJA_TAMPONNE : ce fichier a deja son tampon, aucun ELI7 depense.\n\nReference  : %s\n" % SIG)
    b.sessions = [_session("cs_1")]
    assert b.passer()["servis"] == 1
    assert b.ventes()[0]["etat"] == "deja" and "deja son tampon" in b.messages[0]


def test_meme_dossier_paye_deux_fois(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    b.sessions = [_session("cs_1", E1)]
    assert b.passer()["servis"] == 1
    b.reponse = (0, "DEJA_TAMPONNE : ...\nReference  : %s\n" % SIG)
    b.sessions.append(_session("cs_2", E1, created=2005))
    assert b.passer(5030)["servis"] == 1
    assert "paye deux fois" in b.messages[-1] and "cs_2" in b.messages[-1] and "paye deux fois" not in b.messages[0]
    assert [v["etat"] for v in b.ventes()] == ["pose", "double"]
    bilan = b.g.bilan_ventes(5100)
    assert "depuis le debut : 1" in bilan and "a rembourser : 1" in bilan            # le double n'est pas compte comme une vente


def test_plafond_par_24_heures(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch, max_jour=2)
    b.sessions = [_session("cs_%d" % n, "%064x" % n, created=2000 + n) for n in range(4)]
    bilan = b.passer()
    assert bilan["servis"] == 2 and bilan["attente"] == 2 and len(b.commandes) == 2
    assert sum("plafond" in m for m in b.messages) == 1
    assert b.passer(5030)["servis"] == 0 and sum("plafond" in m for m in b.messages) == 1    # une seule alerte
    assert b.passer(5000 + 86401)["servis"] == 2 and len(b.commandes) == 4            # le lendemain, les suivants sont servis


def test_tampon_en_panne_on_previent_puis_on_n_insiste_plus(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    b.reponse = (1, "ARRET : il faut au moins 0.0001 SOL pour les frais de reseau (solde : 0.000000)")
    b.sessions = [_session("cs_1")]
    for n in range(7):
        assert b.passer(5000 + 30 * n)["servis"] == 0
    assert len(b.commandes) == b.g.ESSAIS_MAX and b.ventes() == []
    assert len(b.messages) == 1 and "il faut au moins 0.0001 SOL" in b.messages[0] and "cs_1" in b.messages[0]
    assert "en panne de tampon : 1" in b.g.bilan_ventes(6000)
    b.reponse = (0, "TAMPON_POSE\nReference  : %s\n" % SIG)
    assert b.g.commande_reprendre() == 0
    assert b.passer(6000)["servis"] == 1 and b.ventes()[0]["etat"] == "pose"


def test_stripe_en_panne_ou_cle_refusee(tmp_path, monkeypatch):
    b = Banc(tmp_path, monkeypatch)
    b.sessions = [_session("cs_1")]
    b.panne = "Stripe injoignable (URLError)"
    bilan = b.passer()
    assert bilan["etat"] == "arret" and b.commandes == [] and b.messages == []
    b.panne = "CLE_REFUSEE : Stripe refuse la cle (code 401)"
    b.passer(5030)
    b.passer(5060)
    assert len(b.messages) == 1 and "refuse la cle" in b.messages[0]                 # une alerte par jour, pas une par passage
    b.panne = None
    assert b.passer(5090)["servis"] == 1


def test_pagination_et_ordre(tmp_path, monkeypatch):
    g = _module("guichet")
    pages = {None: {"data": [_session("cs_3", created=3), _session("cs_2", created=2)], "has_more": True},
             "cs_2": {"data": [_session("cs_1", created=1)], "has_more": False}}
    vus = []

    def transport(url):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        vus.append(q.get("starting_after", [None])[0])
        return pages[vus[-1]]

    trouves = g.paiements_termines({"cle": "k", "lien": ""}, 0, transport)
    assert [s["id"] for s in trouves] == ["cs_1", "cs_2", "cs_3"] and vus == [None, "cs_2"]


def test_poser_lit_la_reponse_du_script():
    g = _module("guichet")
    assert g.poser(E1, "ELI7", lambda c: (0, "TAMPON_POSE  1 ELI7"))[0] == "pose"
    assert g.poser(E1, "ELI7", lambda c: (0, "DEJA_TAMPONNE : ..."))[0] == "deja"
    assert g.poser(E1, "ELI7", lambda c: (1, "ARRET : reseau injoignable\nsuite")) == ("echec", "ARRET : reseau injoignable")
    assert g.poser(E1, "ELI7", lambda c: (0, ""))[0] == "echec"                       # une reponse vide n'est pas un tampon


def test_bilan_et_essai_a_blanc(tmp_path, monkeypatch, capsys):
    b = Banc(tmp_path, monkeypatch)
    b.sessions = [_session("cs_%d" % n, "%064x" % n) for n in range(3)]
    b.passer()
    texte = b.g.bilan_ventes(5100)
    assert "Ventes servies depuis le debut : 3" in texte and "3 vente(s), 9,00 €" in texte and "Atteint a 0.5 %" in texte
    assert "eteint" in texte                                                          # ici .env est absent : etat affiche eteint
    assert b.g.commande_essai() == 0 and "GUICHET_ESSAI_OK" in capsys.readouterr().out
    assert b.commandes and len(b.commandes) == 3                                      # l'essai a blanc ne lance aucun tampon


def test_tampon_accepte_une_empreinte_seule(tmp_path, monkeypatch, capsys):
    t = _module("tampon")
    assert t.empreinte_source("sha256:" + E1) == (E1, None, "empreinte seule (fichier non transmis)")
    for mauvaise in ("sha256:" + E1.upper(), "sha256:abc", "sha256:" + E1 + "0"):
        try:
            t.empreinte_source(mauvaise)
            assert False, "aurait du refuser"
        except t.Arret:
            pass
    depenses = []

    def faux_appel(url, methode, parametres, delai=20, transport=None):
        if methode == "getTokenAccountsByOwner":
            return {"value": [{"pubkey": "COMPTE", "account": {"data": {"parsed": {"info": {"tokenAmount": {"uiAmountString": "20999998"}}}}}}]}
        if methode == "getBalance":
            return {"value": 46000000}
        if methode == "getSignaturesForAddress":
            return []
        return {"blockTime": 1796275722, "meta": {"err": None, "innerInstructions": []}, "transaction": {"message": {"instructions": [
            {"parsed": t.texte_du_tampon("ELI7", E1), "program": "spl-memo"},
            {"parsed": {"type": "burnChecked", "info": {"mint": "JETON", "authority": "MOI", "tokenAmount": {"uiAmountString": "1"}}}}]}}}

    def faux_depenser(config, compte, texte):
        depenses.append(texte)
        return SIG

    monkeypatch.setattr(t, "appel", faux_appel)
    monkeypatch.setattr(t, "depenser", faux_depenser)
    args = ["tamponner", "--donnees", str(tmp_path / "d"), "--reseau", "reel", "--url", "http://x", "--config", "c.yml",
            "--adresse", "MOI", "--jeton", "JETON", "--symbole", "ELI7", "--source", "sha256:" + E1, "--titre", "Dossier date"]
    assert t.main(args) == 0
    sortie = capsys.readouterr().out
    assert "TAMPON_POSE" in sortie and E1 in sortie and "Reference  : " + SIG in sortie and "Taille" not in sortie
    assert depenses == ["ELI7-TAMPON:1:sha256:" + E1]                                 # le meme texte que pour un fichier
    assert t.main(args) == 0 and "DEJA_TAMPONNE" in capsys.readouterr().out and len(depenses) == 1
    assert t.main(["verifier", "--donnees", str(tmp_path / "d"), "--reseau", "reel", "--url", "http://x", "--source", "sha256:" + E1]) == 0
    assert "TAMPON_VALIDE" in capsys.readouterr().out
    g = _module("guichet")
    assert g._reference(sortie) == SIG


def test_telegram_mot_guichet(tmp_path, monkeypatch):
    tg = _module("tampon_telegram")
    monkeypatch.setenv("JETON_DOSSIER", str(tmp_path))
    monkeypatch.setenv("GUICHET_ENV", str(tmp_path / "absent.env"))
    assert tg.lire_demande("guichet") == ("guichet", "")
    assert tg.lire_demande("Guichet !") == (None, "") and tg.lire_demande("guichet de la gare") == (None, "")
    messages = []
    assert tg.traiter({"text": "guichet"}, messages.append, "JETON_BOT") is True
    assert len(messages) == 1 and "GUICHET DU TAMPON" in messages[0] and "eteint" in messages[0]


def test_script_accepte_une_empreinte_et_service_pret():
    with open(os.path.join(RACINE, "crypto_perso", "creer_jeton.sh"), encoding="utf-8") as f:
        script = f.read()
    assert script.count("https://*|sha256:*) ;;") == 2
    with open(os.path.join(RACINE, "crypto_perso", "guichet.service"), encoding="utf-8") as f:
        service = f.read()
    assert "crypto_perso/guichet.py boucle" in service and "Restart=always" in service and "User=ubuntu" in service
