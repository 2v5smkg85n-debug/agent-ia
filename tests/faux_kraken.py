"""Faux Kraken pour les tests du mode reel : memes points d'entree que la vraie API (publics et prives), carnet
d'ordres simule, signature et nonce controles a chaque appel prive. Aucun appel reseau."""
import base64
import bisect
import json
import urllib.parse

import kraken_reel as kr

JOUR = 86400
SECRET = base64.b64encode(bytes(range(64))).decode()
CLE = "CLE-PUBLIQUE-DE-TEST-0123456789abcdefghijklmnopqrstuvwxyz"


class Panne(Exception):
    pass


class FauxKraken:
    def __init__(self, maintenant):
        self.t = float(maintenant)
        self.paires, self.jours, self._temps = {}, {}, {}
        self.heures = {}            # paire -> bougies d'une heure ajoutees a la main [t, o, h, l, c]
        self.prix = {}              # paire -> prix force (sinon : ouverture du jour en cours, ou derniere cloture)
        self.ecart = 0.001
        self.ordres, self.soldes = {}, {"ZEUR": "1000.0000"}
        self.appels, self.pannes = [], {}
        self.droit_retrait = False
        self.partiel = 1.0          # part executee des achats
        self.frais = 0.008
        self.dernier_nonce = 0
        self.compteur = 0
        self.glissement_stop = 0.002
        self.oi = None              # Kraken Futures : {debut du jour: positions ouvertes en fin de jour} ; None = pas de donnee
        self.oi_panne = False       # True : l'API des contrats ne repond pas

    # --- reglage du marche ---------------------------------------------------------------------------------------
    def ajouter(self, nom, bougies, alt=None, base=None, ordermin=0.0001, prix_dec=4, lot_dec=8, statut="online"):
        self.paires[nom] = {"altname": alt or nom, "base": base or nom[:-3], "quote": "ZEUR", "aclass_base": "currency",
                            "ordermin": str(ordermin), "costmin": "0.45", "pair_decimals": prix_dec,
                            "lot_decimals": lot_dec, "tick_size": str(10 ** -prix_dec), "status": statut}
        self.jours[nom] = [list(b) for b in bougies]
        self._temps[nom] = [b[0] for b in bougies]

    def jour_suivant(self, **bougies):
        """Ajoute a chaque paire la bougie du jour qui vient de finir (plate par defaut, ou o/h/l/c donnes) et avance
        l'horloge d'un jour. Les stops poses chez le faux Kraken sont executes si le plus bas du jour les touche."""
        for nom, serie in self.jours.items():
            d = serie[-1]
            o, h, l, c = bougies.get(nom, (d[4], d[4] * 1.002, d[4] * 0.998, d[4]))
            serie.append([d[0] + JOUR, o, h, l, c, d[5]])
            self._temps[nom].append(d[0] + JOUR)
        self.avancer_au(self.t + JOUR)

    def horloge(self):
        return self.t

    def dormir(self, secondes):
        self.t += 0.001

    def _nom(self, texte):
        if texte in self.paires:
            return texte
        return next(n for n, p in self.paires.items() if p["altname"] == texte)

    def cours(self, nom):
        if nom in self.prix:
            return self.prix[nom]
        i = bisect.bisect_right(self._temps[nom], self.t) - 1
        b = self.jours[nom][max(i, 0)]
        return b[1] if b[0] + JOUR > self.t else b[4]

    def avancer_au(self, t):
        """Avance l'horloge ; les stops poses chez le faux Kraken sont executes si une bougie journaliere terminee
        entre-temps est passee dessous (au pire de l'ouverture et du stop, moins le glissement)."""
        ancien, self.t = self.t, float(t)
        for o in list(self.ordres.values()):
            if o["status"] != "open" or o["descr"]["ordertype"] != "stop-loss":
                continue
            nom = self._nom(o["descr"]["pair"])
            stop = float(o["descr"]["price"])
            for b in self.jours[nom]:
                if b[0] + JOUR > ancien and b[0] + JOUR <= self.t and b[3] <= stop and b[0] + JOUR > o["opentm"]:
                    self._executer(o, min(stop, b[1]) * (1 - self.glissement_stop))
                    break

    def declencher(self, nom, prix):
        """Le prix touche les stops de cette paire : ils sont executes a ce prix."""
        for o in self.ordres.values():
            if o["status"] == "open" and o["descr"]["ordertype"] == "stop-loss" and self._nom(o["descr"]["pair"]) == nom:
                self._executer(o, prix)

    def _executer(self, o, prix, part=1.0):
        nom = self._nom(o["descr"]["pair"])
        base = self.paires[nom]["base"]
        vol = float(o["vol"]) * part
        cout = vol * prix
        frais = cout * self.frais
        signe = 1 if o["descr"]["type"] == "buy" else -1
        self.soldes[base] = "%.10f" % (float(self.soldes.get(base, 0)) + signe * vol)
        self.soldes["ZEUR"] = "%.4f" % (float(self.soldes["ZEUR"]) - signe * cout - frais)
        assert float(self.soldes[base]) > -1e-9, "le faux Kraken a vendu plus que le solde"
        o.update(status="closed" if part >= 1.0 else "canceled", vol_exec="%.8f" % vol, cost="%.5f" % cout,
                 fee="%.5f" % frais, price="%.8f" % prix, closetm=self.t)

    # --- transport -----------------------------------------------------------------------------------------------
    def transport(self, url, donnees=None, entetes=None, delai=20):
        """Pannes programmables par methode : "coupure" (rien n'arrive chez Kraken), "reponse_perdue" (Kraken execute
        mais la reponse n'arrive pas), ("erreur", "EOrder:...") (Kraken refuse)."""
        morceaux = urllib.parse.urlsplit(url)
        methode = morceaux.path.rsplit("/", 1)[1]
        if morceaux.path.endswith("/open-interest"):
            self.appels.append(("contrats", morceaux.path, dict(urllib.parse.parse_qsl(morceaux.query))))
            if self.oi_panne:
                raise Panne("contrats injoignables")
            jours = sorted(self.oi or {})
            return {"result": {"timestamp": jours, "data": [[self.oi[j]] * 4 for j in jours], "more": False}}
        if "/public/" not in morceaux.path and "/private/" not in morceaux.path:
            self.appels.append(("autre", url, None))
            return {"ok": True}
        prive = "/private/" in morceaux.path
        if prive:
            corps = donnees.decode()
            params = dict(urllib.parse.parse_qsl(corps))
            assert entetes["API-Key"] == CLE
            assert entetes["API-Sign"] == kr.signer(morceaux.path, corps, params["nonce"], SECRET), "signature fausse"
            assert int(params["nonce"]) > self.dernier_nonce, "nonce non croissant"
            self.dernier_nonce = int(params["nonce"])
        else:
            params = dict(urllib.parse.parse_qsl(morceaux.query))
        self.appels.append(("prive" if prive else "public", methode, params))
        file = self.pannes.get(methode) or []
        panne = file.pop(0) if file else None
        if panne == "coupure":
            raise Panne("connexion coupee")
        if isinstance(panne, tuple):
            return {"error": [panne[1]]}
        try:
            resultat = getattr(self, ("priv_" if prive else "pub_") + methode)(params)
        except kr.ErreurKraken as e:
            return {"error": e.erreurs}
        if panne == "reponse_perdue":
            raise Panne("delai depasse")
        return {"error": [], "result": resultat}

    def actives(self):
        return [n for n in self.paires if self._temps[n][0] <= self.t and self._temps[n][-1] + 2 * JOUR > self.t]

    # --- public --------------------------------------------------------------------------------------------------
    def pub_AssetPairs(self, p):
        if p.get("pair"):                             # comme la vraie API : seulement les paires demandees
            return {self._nom(x): dict(self.paires[self._nom(x)]) for x in p["pair"].split(",")}
        return {n: dict(self.paires[n]) for n in self.actives()}

    def pub_Ticker(self, p):
        noms = [self._nom(x) for x in p["pair"].split(",")] if p.get("pair") else self.actives()
        out = {}
        for nom in noms:
            c = self.cours(nom)
            i = bisect.bisect_right(self._temps[nom], self.t - JOUR) - 1
            hier = self.jours[nom][max(i, 0)]
            out[nom] = {"a": ["%.10f" % (c * (1 + self.ecart)), "1", "1"], "b": ["%.10f" % (c * (1 - self.ecart)), "1", "1"],
                        "c": ["%.10f" % c, "1"], "v": ["0", "%.8f" % hier[5]], "p": ["0", "%.10f" % hier[4]]}
        return out

    def pub_OHLC(self, p):
        nom = self._nom(p["pair"])
        if int(p.get("interval", 1)) == 1440:
            i = bisect.bisect_right(self._temps[nom], self.t)
            lignes = [[b[0], b[1], b[2], b[3], b[4], b[4], b[5], 1] for b in self.jours[nom][max(0, i - 720):i]]
            if lignes and lignes[-1][0] + JOUR > self.t:           # la bougie du jour est en cours : pas encore de vrai plus bas
                c = self.cours(nom)
                lignes[-1] = [lignes[-1][0], lignes[-1][1], max(lignes[-1][1], c), min(lignes[-1][1], c), c, c, 0.0, 1]
            return {nom: lignes, "last": int(self.t)}
        i = bisect.bisect_right(self._temps[nom], self.t - JOUR)
        lignes = [[b[0], b[1], b[2], b[3], b[4], b[4], b[5], 1] for b in self.jours[nom][max(0, i - 3):i]]
        lignes += [[h[0], h[1], h[2], h[3], h[4], h[4], 1.0, 1] for h in self.heures.get(nom, []) if h[0] <= self.t]
        return {nom: sorted(lignes), "last": int(self.t)}

    # --- prive ---------------------------------------------------------------------------------------------------
    def priv_Balance(self, p):
        return dict(self.soldes)

    def priv_AddOrder(self, p):
        nom = self._nom(p["pair"])
        info = self.paires[nom]
        assert len(p["volume"].split(".")[-1]) <= info["lot_decimals"] and len(p.get("price", "0.0").split(".")[-1]) <= info["pair_decimals"]
        if float(p["volume"]) < float(info["ordermin"]):
            raise kr.ErreurKraken(["EGeneral:Invalid arguments:volume minimum not met"])
        if p.get("validate") == "true":
            return {"descr": {"order": "validation seule"}}
        self.compteur += 1
        txid = "OFAUX%d-AAAAA-%06d" % (self.compteur, self.compteur)
        o = {"status": "open", "userref": int(p.get("userref") or 0), "vol": p["volume"], "vol_exec": "0.00000000",
             "cost": "0.00000", "fee": "0.00000", "price": "0", "opentm": self.t, "oflags": p.get("oflags", ""),
             "descr": {"pair": info["altname"], "type": p["type"], "ordertype": p["ordertype"], "price": p.get("price", "0")}}
        c = self.cours(nom)
        if p["type"] == "buy":
            assert p["ordertype"] == "limit" and p.get("timeinforce") == "IOC", "achat hors ordre limite immediat"
            demande = c * (1 + self.ecart)
            if demande * float(p["volume"]) * (1 + self.frais) > float(self.soldes["ZEUR"]):
                raise kr.ErreurKraken(["EOrder:Insufficient funds"])
            self.ordres[txid] = o
            if demande <= float(p["price"]) and self.partiel > 0:
                self._executer(o, demande, self.partiel)
            else:
                o.update(status="canceled")
        else:
            libre = float(self.soldes.get(info["base"], 0)) - sum(
                float(x["vol"]) for x in self.ordres.values()
                if x["status"] == "open" and x["descr"]["type"] == "sell" and self._nom(x["descr"]["pair"]) == nom)
            if float(p["volume"]) > libre + 1e-9:
                raise kr.ErreurKraken(["EOrder:Insufficient funds"])
            self.ordres[txid] = o
            if p["ordertype"] == "market":
                self._executer(o, c * (1 - self.ecart))
            else:
                assert p["ordertype"] == "stop-loss"
        return {"txid": [txid], "descr": {"order": "ordre de test"}}

    def priv_QueryOrders(self, p):
        if p["txid"] not in self.ordres:
            raise kr.ErreurKraken(["EOrder:Invalid order"])
        return {p["txid"]: json.loads(json.dumps(self.ordres[p["txid"]]))}

    def _filtre(self, p, ouverts):
        return {t: json.loads(json.dumps(o)) for t, o in self.ordres.items()
                if (o["status"] == "open") == ouverts and ("userref" not in p or o["userref"] == int(p["userref"]))}

    def priv_OpenOrders(self, p):
        return {"open": self._filtre(p, True)}

    def priv_ClosedOrders(self, p):
        return {"closed": self._filtre(p, False), "count": 0}

    def priv_CancelOrder(self, p):
        o = self.ordres.get(p["txid"])
        if not o or o["status"] != "open":
            raise kr.ErreurKraken(["EOrder:Unknown order"])
        o.update(status="canceled", closetm=self.t)
        return {"count": 1}

    def priv_WithdrawMethods(self, p):
        if not self.droit_retrait:
            raise kr.ErreurKraken(["EGeneral:Permission denied"])
        return [{"asset": "ZEUR", "method": "SEPA"}]

    # --- lecture pour les tests ----------------------------------------------------------------------------------
    def ordres_envoyes(self, sens=None, sorte=None):
        return [p for g, m, p in self.appels if g == "prive" and m == "AddOrder" and p.get("validate") != "true"
                and (sens is None or p["type"] == sens) and (sorte is None or p["ordertype"] == sorte)]
