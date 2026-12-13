#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agents_mille_archive.py — l'historique long des 1000 agents (13/12/2026).

Pourquoi : les agents ne jugeaient que les bougies que Kraken rend en direct (720 par demande) : cinq semaines en
1 heure, quatre mois en 4 heures, deux ans en 1 jour. Trop court pour qu'une idee d'achat passe le garde-fou.

Ce que fait ce script, une fois, a la demande :
  1. lit dans l'archive publique de Kraken (un zip de 9,5 Go lu a distance, par morceaux : seuls les fichiers voulus
     sont telecharges, environ 35 Mo) les bougies en dollars des 32 cryptos du catalogue, en 1 heure, 4 heures, 1 jour ;
  2. ne garde, pour chaque crypto, que la partie continue la plus recente : les petits trous (heures sans echange,
     que Kraken n'ecrit pas) sont combles par une bougie plate de volume nul, tout ce qui precede un grand trou est
     ecarte, comme la premiere semaine de cotation (prix aberrants) ;
  3. colle cet historique devant les bougies en direct deja gardees dans agents_mille_etat/bougies/ (le direct gagne
     toujours la ou les deux existent) ;
  4. en 1 heure seulement : l'archive s'arrete a la fin d'un trimestre et le direct ne remonte qu'a 720 heures. Les
     semaines qui manquent entre les deux sont demandees a l'API publique de Coinbase (dollars aussi, sans cle). Si ce
     pont est incomplet pour une crypto, son historique d'une heure reste tel qu'il etait : jamais de serie trouee,
     les calculs des agents comptent en bougies et un trou fausserait les resultats.
Profondeur gardee : agents_mille.MAX_BOUGIES (un an en 1 heure, huit ans en 4 heures et en 1 jour).

Il n'ecrit que dans agents_mille_etat/ ; il ne lit ni ne touche aucun fichier du bot. Bibliotheque standard seulement.
Le service des agents doit etre arrete pendant la pose (le script le verifie par le verrou du service).

  python3 agents_mille_archive.py poser     # telecharge et colle l'historique (5 a 15 minutes)
  python3 agents_mille_archive.py etat      # ce qui est garde, crypto par crypto
"""
import csv
import io
import json
import os
import sys
import time
import zipfile

import agents_mille as A
import agents_mille_metiers as MT

AGENT = "curl/8.5.0"            # l'hebergeur de l'archive refuse les demandes sans cet en-tete
ARCHIVE_URLS = ["https://assets.kraken.com/marketing/institutions/Kraken_OHLCVT_Full.zip.part%02d" % i for i in range(5)]
COINBASE = "https://api.exchange.coinbase.com/products/%s-USD/candles?granularity=3600&start=%s&end=%s"
# Noms de l'archive Kraken : <BASE>USD_<minutes>.csv. Bitcoin et Dogecoin y portent leur ancien code ; Render a change
# de nom en 2024 (RNDR puis RENDER) : les deux fichiers se suivent.
ALIAS_KRAKEN = {"BTC": ["XBT"], "DOGE": ["XDG"], "RNDR": ["RNDR", "RENDER"]}
ALIAS_COINBASE = {"RNDR": "RENDER"}
TROU_MAX = {60: 24, 240: 12, 1440: 3}      # bougies manquantes de suite qu'on accepte de combler par des bougies plates
DEBUT_ECARTE = {60: 168, 240: 42, 1440: 7}  # premiere semaine de cotation ecartee : prix aberrants, presque sans echange
PONT_MAX_H = 24 * 120                      # pont Coinbase : jamais plus de 120 jours
PAUSE_PONT_S = 0.4
FICHE = "archive/etat.json"


def _base(sym):
    return sym[:-4] if sym.endswith("USDT") else sym


def noms_archive(sym, itv):
    b = _base(sym)
    return ["%sUSD_%d.csv" % (c, itv) for c in ALIAS_KRAKEN.get(b, [b])]


# ------------------------------------------------------------------ archive Kraken lue a distance
class ZipDistant(io.RawIOBase):
    """Fichier en lecture seule reparti sur plusieurs adresses, lu par morceaux (requetes Range)."""

    def __init__(self, urls, bloc=1 << 20):
        super().__init__()
        self.urls, self.bloc, self.pos, self.cache, self.octets, self.requetes = list(urls), bloc, 0, {}, 0, 0
        self.tailles = [self._taille(u) for u in self.urls]
        self.total = sum(self.tailles)

    def _ouvrir(self, requete, delai):
        import urllib.request
        derniere = None
        for essai in range(4):
            try:
                return urllib.request.urlopen(requete, timeout=delai)
            except Exception as e:
                derniere = e
                time.sleep(2 + 3 * essai)
        raise derniere

    def _taille(self, u):
        import urllib.request
        with self._ouvrir(urllib.request.Request(u, method="HEAD", headers={"User-Agent": AGENT}), 30) as r:
            return int(r.headers["Content-Length"])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.total + off
        return self.pos

    def _plage(self, deb, fin):
        import urllib.request
        out, base = b"", 0
        for u, t in zip(self.urls, self.tailles):
            a, b = max(deb, base), min(fin, base + t)
            if a < b:
                rq = urllib.request.Request(u, headers={"User-Agent": AGENT, "Range": "bytes=%d-%d" % (a - base, b - base - 1)})
                with self._ouvrir(rq, 120) as r:
                    d = r.read()
                if len(d) != b - a:
                    raise IOError("le serveur n'a pas respecte la plage demandee")
                out += d
                self.octets += len(d)
                self.requetes += 1
            base += t
        return out

    def _bloc(self, i):
        if i not in self.cache:
            if len(self.cache) > 12:
                self.cache.pop(next(iter(self.cache)))
            self.cache[i] = self._plage(i * self.bloc, min(self.total, (i + 1) * self.bloc))
        return self.cache[i]

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.total - self.pos
        n = max(0, min(n, self.total - self.pos))
        out = []
        while n > 0:
            i, o = divmod(self.pos, self.bloc)
            d = self._bloc(i)[o:o + n]
            if not d:
                break
            out.append(d)
            self.pos += len(d)
            n -= len(d)
        return b"".join(out)

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


def lignes_csv(texte, itv):
    """Lignes « instant, ouverture, haut, bas, cloture, volume, ... » -> {instant: [t, o, h, l, c, v]}.
    Les lignes illisibles, hors grille ou a prix nul sont ignorees."""
    out, pas = {}, itv * 60
    for r in csv.reader(io.StringIO(texte)):
        try:
            t = int(float(r[0]))
            o, h, l, c, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
        except Exception:
            continue
        if t % pas or min(o, h, l, c) <= 0 or v < 0 or h < l:
            continue
        out[t] = [t, o, h, l, c, v]
    return out


def ouvrir_archive():
    return zipfile.ZipFile(ZipDistant(ARCHIVE_URLS))


def lire_archive(z, sym, itv):
    """{instant: bougie} de cette crypto dans l'archive (vide si elle n'y est pas)."""
    out = {}
    presents = set(z.namelist())
    for nom in noms_archive(sym, itv):
        if nom in presents:
            out.update(lignes_csv(z.read(nom).decode("utf-8", "replace"), itv))
    return out


# ------------------------------------------------------------------ serie continue
def continu(bougies, itv):
    """Partie continue la plus recente d'une serie {instant: bougie}. Les trous d'au plus TROU_MAX[itv] bougies sont
    combles par des bougies plates (prix de la derniere cloture, volume nul) ; tout ce qui precede un trou plus grand
    est ecarte. Rend (liste triee sans trou, nombre de bougies plates ajoutees)."""
    pas, tol = itv * 60, TROU_MAX[itv]
    ts = sorted(bougies)
    if not ts:
        return [], 0
    debut = 0
    for i in range(1, len(ts)):
        if (ts[i] - ts[i - 1]) // pas - 1 > tol:
            debut = i
    out, plates = [], 0
    for i in range(debut, len(ts)):
        if out:
            c = out[-1][4]
            t = out[-1][0] + pas
            while t < ts[i]:
                out.append([t, c, c, c, c, 0.0])
                plates += 1
                t += pas
        out.append(list(bougies[ts[i]]))
    return out, plates


# ------------------------------------------------------------------ pont d'une heure (Coinbase)
def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _demander(url):
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def pont_coinbase(sym, debut, fin, demander=None, dormir=time.sleep):
    """Bougies d'une heure en dollars de `debut` (inclus) a `fin` (exclu), lues chez Coinbase par paquets de 300.
    Rend {instant: bougie} (vide si la crypto n'y est pas ou si Coinbase ne repond pas). Ne leve jamais."""
    demander = demander or _demander
    b = _base(sym)
    produit = ALIAS_COINBASE.get(b, b)
    out, t = {}, debut
    if fin - debut > PONT_MAX_H * 3600:
        return out
    while t < fin:
        f = min(fin, t + 300 * 3600)
        try:
            lignes = demander(COINBASE % (produit, _iso(t), _iso(f - 3600)))
        except Exception:
            return {}
        if not isinstance(lignes, list):
            return {}
        for r in lignes:                       # [instant, bas, haut, ouverture, cloture, volume]
            try:
                x = [int(r[0]), float(r[3]), float(r[2]), float(r[1]), float(r[4]), float(r[5])]
            except Exception:
                continue
            if debut <= x[0] < fin and x[0] % 3600 == 0 and min(x[1:5]) > 0:
                out[x[0]] = x
        t = f
        dormir(PAUSE_PONT_S)
    return out


def _mediane(x):
    x = sorted(x)
    return x[len(x) // 2] if x else 0.0


def ajuster_volumes(pont, reference):
    """Coinbase echange d'autres volumes que Kraken : les volumes du pont sont ramenes a l'echelle de Kraken (rapport
    des medianes), pour que les agents du volume ne voient pas un faux changement de regime."""
    mp, mr = _mediane([b[5] for b in pont.values() if b[5] > 0]), _mediane([b[5] for b in reference if b[5] > 0])
    if mp > 0 and mr > 0:
        k = mr / mp
        for b in pont.values():
            b[5] *= k
    return pont


# ------------------------------------------------------------------ fusion avec le direct
def fusionner(sym, itv, archive, direct, pont=None, maximum=None):
    """Colle l'archive devant le direct. Rend (bougies, note). `bougies` vaut None quand rien ne doit changer.
    archive : {instant: bougie} ; direct : liste du cache ; pont(sym, debut, fin) -> {instant: bougie} (1 heure)."""
    pas = itv * 60
    maximum = maximum or A.MAX_BOUGIES[itv]
    if not direct:
        return None, "aucune bougie en direct gardee pour l'instant : rien pose (le service en demandera au prochain tour)"
    if not archive:
        return None, "absente de l'archive Kraken en dollars"
    vif = {int(b[0]): list(b) for b in direct}
    d0 = min(vif)
    ancien = {t: b for t, b in archive.items() if t < d0}
    if not ancien:
        return None, "l'archive n'apporte rien de plus ancien que le direct"
    a1 = max(ancien)
    manque = (d0 - a1) // pas - 1
    source = ""
    if manque > TROU_MAX[itv]:
        if itv != 60 or pont is None:
            return None, "il manque %d bougies entre l'archive et le direct : rien pose" % manque
        p = pont(sym, a1 + pas, d0)
        reste = manque - len(p)
        if reste > TROU_MAX[itv] or not p:
            return None, "pont incomplet (%d bougies sur %d) : historique d'une heure laisse tel quel" % (len(p), manque)
        ajuster_volumes(p, [ancien[t] for t in sorted(ancien)[-720:]])
        ancien.update(p)
        source = ", dont %d bougies de pont lues chez Coinbase" % len(p)
    ancien.update(vif)
    serie, plates = continu(ancien, itv)
    if not serie or serie[0][0] >= d0:
        return None, "pas de partie continue plus longue que le direct"
    if len(serie) - DEBUT_ECARTE[itv] < maximum:           # la serie commence a la mise en cotation : semaine ecartee
        serie = serie[min(DEBUT_ECARTE[itv], sum(1 for b in serie if b[0] < d0)):]
    serie = serie[-maximum:]
    ajout = sum(1 for b in serie if b[0] < d0)
    if ajout <= 0:
        return None, "l'archive n'apporte rien de plus ancien que le direct"
    return serie, "%d bougies (%d de plus, depuis le %s%s%s)" % (
        len(serie), ajout, time.strftime("%d/%m/%Y", time.gmtime(serie[0][0])), source,
        ", %d bougies plates pour les heures sans echange" % plates if plates else "")


def _service_arrete():
    """Vrai si la boucle du service ne tient pas son verrou (elle reecrit les bougies a chaque tour)."""
    import fcntl
    try:
        os.makedirs(A.ETAT, exist_ok=True)
        with open(A._dans_etat(A._chemin("verrou")), "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
        return True
    except OSError:
        return False


def poser(dire=print, archive=None, pont=pont_coinbase, intervalles=(1440, 240, 60)):
    """Telecharge et colle l'historique. Rend 0 si au moins une serie a ete allongee, 1 sinon, 2 si le service tourne."""
    if not _service_arrete():
        dire("ARRET : le service des agents tourne. L'arreter d'abord (sudo systemctl stop agents_mille.service). Rien n'a ete change.")
        return 2
    t0 = time.time()
    try:
        z = archive or ouvrir_archive()
    except Exception as e:
        dire("ARRET : l'archive Kraken ne repond pas (%s). Rien n'a ete change." % str(e)[:120])
        return 1
    fiche = {"date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "series": {}}
    faits = 0
    for itv in intervalles:
        ok = 0
        for sym, _ in MT.PAIRES:
            cle = "%s_%s" % (sym, MT.INTERVALLES[itv])
            try:
                direct, maj = A.lire_bougies(sym, itv)
                serie, note = fusionner(sym, itv, lire_archive(z, sym, itv), direct, pont)
            except Exception as e:
                serie, note = None, "erreur (%s: %s)" % (type(e).__name__, str(e)[:80])
            if serie:
                A._ecrire_json(A._fichier_bougies(sym, itv), {"maj": maj, "b": serie})
                ok += 1
            fiche["series"][cle] = {"pose": bool(serie), "note": note}
            if not serie:
                dire("  %s : %s" % (cle, note))
        faits += ok
        dire("Bougies de %s : %d cryptos sur %d ont un historique allonge." % (MT.INTERVALLES[itv], ok, len(MT.PAIRES)))
    octets = getattr(getattr(z, "fp", None), "octets", 0)
    fiche.update({"duree_s": round(time.time() - t0), "octets": octets, "series_allongees": faits})
    A._ecrire_json(A._chemin(*FICHE.split("/")), fiche)
    dire("Historique pose en %d s (%d Mo lus dans l'archive)." % (fiche["duree_s"], octets >> 20))
    dire("ARCHIVE_POSEE : %d series allongees." % faits if faits else "ARCHIVE_NON_POSEE : aucune serie allongee.")
    return 0 if faits else 1


def etat(dire=print):
    fiche = A._lire_json(A._chemin(*FICHE.split("/")), None)
    dire("Historique long : " + ("pose le %s (%d series allongees)." % (fiche.get("date"), fiche.get("series_allongees", 0))
                                 if fiche else "jamais pose (python3 agents_mille_archive.py poser)."))
    for itv in (60, 240, 1440):
        n, debuts = [], []
        for sym, _ in MT.PAIRES:
            b, _maj = A.lire_bougies(sym, itv)
            if b:
                n.append(len(b))
                debuts.append(b[0][0])
        if n:
            dire("  %s : %d cryptos, de %d a %d bougies, la plus longue depuis le %s, la plus courte depuis le %s" % (
                MT.INTERVALLES[itv], len(n), min(n), max(n), time.strftime("%d/%m/%Y", time.gmtime(min(debuts))),
                time.strftime("%d/%m/%Y", time.gmtime(max(debuts)))))
        else:
            dire("  %s : aucune bougie gardee" % MT.INTERVALLES[itv])
    if fiche:
        for cle, s in sorted(fiche.get("series", {}).items()):
            if not s.get("pose"):
                dire("  non allongee : %s (%s)" % (cle, s.get("note")))
    return 0


if __name__ == "__main__":
    commande = sys.argv[1] if len(sys.argv) > 1 else "etat"
    if commande == "poser":
        sys.exit(poser())
    if commande == "etat":
        sys.exit(etat())
    print(__doc__)
    sys.exit(1)
