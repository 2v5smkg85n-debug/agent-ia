#!/usr/bin/env python3
"""Le jeu des personnages : sur une image fixe, ils respirent, changent de pose, regardent, clignent des yeux et parlent.

Rien n'est généré ni téléchargé : tout se calcule au rendu, avec pillow + numpy, à partir de l'image de la série.
Chaque image de medias/<série>/plans.json peut déclarer ses « acteurs » :

    {"nom": "marcel", "boite": [x0, y0, x1, y1], "yeux": [[cx, cy, rx, ry], …],
     "bouche": {"c": [cx, cy, rx, ry], "type": "ouverte" | "fermee", "angle": degrés}, "geste": "…"}

(fractions de l'image). Le moteur fait trois choses :

- le corps : le maillage qui sert déjà au relief est déformé à l'intérieur de la boîte de l'acteur, là où la carte
  de profondeur dit qu'il se trouve (le décor derrière lui ne bouge pas). Respiration, et des attitudes tenues :
  une pose gardée trois à cinq secondes (tête tournée, inclinée, menton levé ou baissé), puis une autre — un vivant
  ne se balance pas sans arrêt. La tête tourne par la profondeur (le nez avance plus que les joues), le haut du
  corps suit avec retard ; celui qui parle fait face et hoche sur les syllabes, les autres se tournent vers lui ;
- le visage : le regard se pose puis saute (l'iris glisse dans l'œil), les paupières se ferment comme on les dessine
  (une paupière couleur de peau descend, soulignée d'un trait de cils) et la bouche suit la voix
  (une bouche ouverte se resserre et s'élargit ; une bouche fermée s'ouvre, la mâchoire descend) ;
- les gestes : « descend » (la Main), « tremble » (la peur), « marche », « agite » (une main devant un visage),
  « trace » (la craie), « guette », « dort », « fige » (ne bouge jamais).

Qui parle quand : paroles() lit le texte comme la voix (voix.decouper) et le minutage des mots. Le narrateur
(« moi » dans les réglages de la série) parle pendant le récit ; « Marcel dit : … » fait parler Marcel.

Deux styles : « dessin » (personnages de film d'animation : ampleur franche, bouches animées) et « photo »
(visages réalistes : mouvements retenus, regard, paupières et gestes — une bouche déformée sur un tel visage sonne faux).
STUDIO_JEU=0 coupe tout : les images redeviennent de simples photos animées.
"""
import math
import os
import re
import unicodedata

import numpy as np
from PIL import Image

NARRATEUR = "@moi"
GESTES = ("respire", "descend", "tremble", "marche", "agite", "trace", "guette", "dort", "fige")


def actif():
    return os.environ.get("STUDIO_JEU", "1") != "0"


def _net(texte):
    t = unicodedata.normalize("NFD", str(texte or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _hasard(*v):
    x = math.sin(sum((k + 1) * 12.9898 * float(a) for k, a in enumerate(v)) + 4.1) * 43758.5453
    return x - math.floor(x)


def _graine_nom(nom):
    return sum((k + 1) * ord(c) for k, c in enumerate(str(nom))) % 997


def _doux(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _poses(g, tt, cycle, fondu, canal, centre=0.0, horloge=None):
    """Une pose tenue, puis une autre : valeur dans [-1, 1] qui reste en place pendant « cycle » secondes et passe
    à la suivante en « fondu » secondes (un vivant ne se balance pas sans arrêt : il tient une attitude, puis en
    change). centre : part des poses qui reviennent droit (0). horloge : canal dont on suit les instants de
    changement (les deux axes du regard sautent ensemble)."""
    tt = tt + cycle * _hasard(g, canal if horloge is None else horloge)
    n = math.floor(tt / cycle)

    def cible(m):
        if centre and _hasard(g, m, canal + 0.5) < centre:
            return 0.0
        return 2.0 * _hasard(g, m, canal) - 1.0
    return cible(n - 1) + (cible(n) - cible(n - 1)) * _doux((tt - n * cycle) / max(1e-3, fondu))


def _glisser(a, cx, cy, rx, ry, dx, dy):
    """Fait glisser de (dx, dy) px ce qui se trouve dans l'ellipse (l'iris dans l'œil) ; le bord de l'ellipse ne
    bouge pas, la matière s'étire d'un côté et se tasse de l'autre. a : tableau (h, l, 3)."""
    h, l = a.shape[:2]
    xs = np.arange(l, dtype="float32")[None, :]
    ys = np.arange(h, dtype="float32")[:, None]
    w = np.clip(1.0 - ((xs - cx) / max(1.0, rx)) ** 2 - ((ys - cy) / max(1.0, ry)) ** 2, 0, 1) ** 1.5
    sx = np.clip(xs - w * dx, 0, l - 1.001)
    sy = np.clip(ys - w * dy, 0, h - 1.001)
    x0, y0 = sx.astype("int32"), sy.astype("int32")
    fx, fy = (sx - x0)[..., None], (sy - y0)[..., None]
    haut = a[y0, x0] * (1 - fx) + a[y0, x0 + 1] * fx
    bas = a[y0 + 1, x0] * (1 - fx) + a[y0 + 1, x0 + 1] * fx
    res = haut * (1 - fy) + bas * fy
    return np.where((w > 0)[..., None], res + 0.5, a).astype("uint8")   # hors de l'ellipse : l'image, au pixel près


def _paupiere(a, cx, cy, rx, ry, c, haut=1.3):
    """Ferme l'œil comme on le dessine : la paupière (couleur de la peau autour de l'œil) descend du haut de l'œil
    jusqu'à son bord inférieur, soulignée d'un trait de cils. c : 0 (ouvert) → 1 (fermé). a : tableau (h, l, 3).
    haut : la paupière part d'un peu plus haut que l'œil (× ry) pour emporter les cils du dessus."""
    h, l = a.shape[:2]
    xs = np.arange(l, dtype="float32")[None, :]
    ys = np.arange(h, dtype="float32")[:, None]
    ryh = ry * haut
    u = (xs - cx) / max(1.0, rx)
    w = (ys - cy) / np.where(ys < cy, max(1.0, ryh), max(1.0, ry))
    r = np.sqrt(u * u + w * w)
    autour = a[(r > 1.22) & (r < 1.7)]
    dedans = a[r < 1.0]
    if len(autour) < 12 or len(dedans) < 12:
        return a.astype("uint8")
    # la couleur de la peau : la teinte la plus fréquente autour de l'œil (un aplat, en dessin), pas une moyenne
    # qui mélangerait la peau, les cils, le sourcil et le blanc de l'œil voisin
    cases = (autour // 24).astype("int32")
    cle = cases[:, 0] * 144 + cases[:, 1] * 12 + cases[:, 2]
    vals, nb = np.unique(cle, return_counts=True)
    peau = autour[cle == vals[np.argmax(nb)]].mean(axis=0)
    trait = dedans[np.argsort(dedans.mean(axis=1))[:max(1, len(dedans) // 25)]].mean(axis=0)   # la couleur du contour
    arc = np.sqrt(np.clip(1.0 - u * u, 0, 1))
    bord = (cy - ryh * arc) + c * ((ryh + 0.86 * ry) * arc)  # le bord de la paupière, du haut de l'œil vers le bas
    oeil = np.clip((1.0 - r) * min(rx, ry) / 1.5 + 0.5, 0, 1)
    couvre = oeil * np.clip(bord - ys + 0.5, 0, 1)
    if c > 0.8:                                             # fermé : plus rien ne dépasse sous les cils
        couvre = np.maximum(couvre, oeil * (c - 0.8) / 0.2)
    res = a * (1 - couvre[..., None]) + peau[None, None, :] * couvre[..., None]
    epais = min(7.0, max(2.0, 0.045 * rx + 1.5))
    cils = (np.clip(1.0 - np.abs(ys - bord) / epais, 0, 1) * np.clip((0.99 - np.abs(u)) * rx / 2.0, 0, 1)
            * min(1.0, c / 0.2))
    res = res * (1 - cils[..., None]) + trait[None, None, :] * cils[..., None]
    return np.clip(res + 0.5, 0, 255).astype("uint8")


def paroles(texte, mots, serie):
    """Qui parle quand : [(début, fin, qui, cité)] ; qui = NARRATEUR (le récit et ses propres paroles) ou les mots de
    la phrase qui annonce la parole (« marcel dit »), sans accent ; cité = parole dite à voix haute dans l'histoire.
    [] si le texte et le minutage ne se recouvrent pas."""
    import voix
    prises = voix.decouper(texte, serie.get("voix_personnages"))
    if sum(len(p["mots"]) for p in prises) != len(mots):
        return []
    res, k = [], 0
    for p in prises:
        seg = mots[k:k + len(p["mots"])]
        k += len(p["mots"])
        if not seg:
            continue
        qui = NARRATEUR
        if p.get("cite") and not p.get("moi"):
            qui = " ".join(re.findall(r"[a-z]+", _net(p.get("contexte"))))
        cite = bool(p.get("cite"))
        if res and res[-1][2] == qui and res[-1][3] == cite and seg[0][1] - res[-1][1] < 0.35:
            res[-1] = (res[-1][0], seg[-1][2], qui, cite)
        else:
            res.append((seg[0][1], seg[-1][2], qui, cite))
    return res


def montrer_qui_parle(plans, banque, numero, regl):
    """Quand un personnage parle à voix haute, l'image le montre : on le voit dire sa phrase.
    Seul le premier plan de chaque parole est concerné (les suivants illustrent ce qui est dit). Il garde son image
    si l'orateur y est bien visible ; sinon il reprend celle du plan d'avant si l'orateur y est, sinon l'image où
    il est le plus grand (de préférence avec une bouche qui s'anime). Retourne le nombre de plans changés."""
    if not banque or not regl or regl.get("style") != "dessin":
        return 0
    prefixe = "photo:"

    def taille(nom, qui):
        """Surface du personnage qui parle sur cette image (0 s'il n'y est pas) ; sans bouche animée, elle compte moins."""
        for a in banque.fiches.get(nom, {}).get("acteurs") or []:
            n = _net(a.get("nom"))
            if n == regl.get("moi") if qui == NARRATEUR else n in qui.split():
                x0, y0, x1, y1 = a["boite"][:4]
                return (x1 - x0) * (y1 - y0) * (1.0 if a.get("bouche") else 0.35)
        return 0.0

    permis = [sc[len(prefixe):] for sc in banque.scenes(numero)]
    change, pris = 0, set()
    for t0, t1, qui, cite in regl.get("paroles") or []:
        if not cite:
            continue
        for i, p in enumerate(plans):
            if i in pris or not str(p.get("scene", "")).startswith(prefixe) or p.get("clip") or p.get("eclair"):
                continue
            # le plan porte la parole dès qu'on en entend un vrai morceau : l'annonce (« Marcel dit : ») et la pause
            # de la voix peuvent occuper plus de la moitié du plan, et le dernier plan dure jusqu'à la carte de fin
            commun = min(t1, p["t1"]) - max(t0, p["t0"])
            if commun < 0.4 or commun < 0.25 * min(p["t1"] - p["t0"], t1 - t0):
                continue
            pris.add(i)
            p["parole"] = qui  # ce plan montre celui qui parle : un clip voisin ne l'avale pas (photos.attribuer_clips)
            mieux = max(permis, key=lambda n: taille(n, qui), default=None)
            assez = 0.4 * taille(mieux, qui) if mieux else 0.0  # perdu dans un plan large, on ne le voit pas parler
            if assez <= 0 or taille(p["scene"][len(prefixe):], qui) >= assez:
                break
            avant = str(plans[i - 1].get("scene", ""))[len(prefixe):] if i else ""
            choix = avant if avant in permis and taille(avant, qui) >= assez else mieux
            if choix:
                p["scene"] = prefixe + choix
                p["cadrage"] = (int(p.get("cadrage", 0)) + (1 if choix == avant else 0))
                change += 1
            break
    return change


def reglages(serie, texte, mots):
    """Ce que chaque plan emporte pour jouer : style, narrateur, paroles. None si la série ne joue pas."""
    regl = serie.get("animation") or {}
    if not actif() or regl.get("jeu") not in ("dessin", "photo"):
        return None
    return {"style": regl["jeu"], "moi": _net(regl.get("moi") or ""), "paroles": paroles(texte, mots, serie)}


def _pincer(a, lx, ly, haut, bas, k0, angle=0.0, raide=1.5):
    """Resserre (k0 < 1) ou élargit (k0 > 1) verticalement la zone qui va de « haut » px au-dessus de la ligne ly
    à « bas » px en dessous ; la peau autour s'étire pour suivre, les bords du morceau ne bougent pas.
    a : tableau (h, l, 3) ; lx : colonne du centre (l'effet s'éteint vers les bords gauche et droit)."""
    h, l = a.shape[:2]
    xs = np.arange(l, dtype="float32")[None, :]
    ys = np.arange(h, dtype="float32")[:, None]
    ligne = ly + math.tan(math.radians(angle)) * (xs - lx)
    bosse = np.clip(1.0 - np.abs((xs - lx) / max(1.0, min(lx, l - 1 - lx))) ** (2 * raide / 1.5), 0, 1) ** 1.5
    d = ys - ligne
    ad = np.abs(d)
    r = np.where(d < 0, float(haut), float(bas))
    marge = np.maximum(np.where(d < 0, ligne, h - 1 - ligne), r + 1.0)  # place jusqu'au bord du morceau
    dedans = np.minimum((1.0 + (k0 - 1.0) * bosse) * r, marge * 0.9)
    k = np.maximum(dedans / np.maximum(r, 1e-3), 0.02)
    src = np.where(ad <= dedans, ad / k, r + (ad - dedans) * (marge - r) / np.maximum(marge - dedans, 1e-3))
    src = np.where(ad >= marge, ad, src)
    sy = np.clip(ligne + np.sign(d) * src, 0, h - 1.001)
    y0 = sy.astype("int32")
    f = (sy - y0)[..., None]
    cols = np.broadcast_to(np.arange(l)[None, :], y0.shape)
    return (a[y0, cols] * (1 - f) + a[y0 + 1, cols] * f).astype("uint8")


def _machoire(a, lx, ly, rx, ouverture, angle, teinte):
    """Ouvre une bouche fermée : sous la ligne des lèvres, une ouverture sombre en amande ; le menton descend."""
    h, l = a.shape[:2]
    xs = np.arange(l, dtype="float32")[None, :]
    ys = np.arange(h, dtype="float32")[:, None]
    ligne = ly + math.tan(math.radians(angle)) * (xs - lx)
    o = ouverture * np.clip(1.0 - ((xs - lx) / rx) ** 2, 0, 1) ** 0.75
    d = ys - ligne
    marge = max(8.0, h - 1 - ly - ouverture)
    recul = o * np.clip(1.0 - (d - o) / marge, 0, 1)
    sy = np.clip(np.where(d > 0, ys - recul, ys), 0, h - 1.001)
    y0 = sy.astype("int32")
    f = (sy - y0)[..., None]
    cols = np.broadcast_to(np.arange(l)[None, :], y0.shape)
    res = a[y0, cols] * (1 - f) + a[y0 + 1, cols] * f
    trou = (np.clip(d + 0.5, 0, 1) * np.clip(o - d + 0.5, 0, 1) * np.clip(o, 0, 1))[..., None]  # bords adoucis
    fond = np.asarray(teinte, dtype="float32")[None, None, :] * (0.55 + 0.45 * np.clip(d / max(1.0, ouverture), 0, 1))[..., None]
    return (res * (1 - trou) + fond * trou).astype("uint8")


class Acteur:
    def __init__(self, fiche, taille, prof):
        ws, hs = taille
        self.nom = _net(fiche.get("nom") or "")
        x0, y0, x1, y1 = [float(v) for v in fiche["boite"][:4]]
        self.boite = (x0 * ws, y0 * hs, x1 * ws, y1 * hs)
        self.larg, self.haut = max(8.0, (x1 - x0) * ws), max(8.0, (y1 - y0) * hs)
        self.ax = (x0 + x1) / 2 * ws
        self.geste = fiche.get("geste") if fiche.get("geste") in GESTES else "respire"
        self.ay = self.boite[1] if self.geste == "descend" else self.boite[3]  # la Main pend du haut, les autres tiennent debout
        self.ampleur = float(fiche.get("ampleur", 1.0))
        self.raconte = bool(fiche.get("raconte", True))
        self.g = _graine_nom(self.nom) + 31 * round(x0 * 100)
        self.yeux = [[e[0] * ws, e[1] * hs, e[2] * ws, e[3] * hs] for e in (fiche.get("yeux") or []) if len(e) >= 4]
        b = fiche.get("bouche") or None
        self.bouche = None
        if isinstance(b, dict) and len(b.get("c") or []) >= 4:
            c = b["c"]
            self.bouche = {"c": [c[0] * ws, c[1] * hs, c[2] * ws, c[3] * hs], "type": b.get("type", "ouverte"),
                           "angle": float(b.get("angle", 0.0)), "repos": float(b.get("repos", 0.62))}
        # où se trouve l'acteur dans sa boîte : la carte de profondeur le détache du décor (il est plus proche)
        ph, pw = prof.shape
        i0, i1 = int(x0 * pw), max(int(x0 * pw) + 2, int(math.ceil(x1 * pw)))
        j0, j1 = int(y0 * ph), max(int(y0 * ph) + 2, int(math.ceil(y1 * ph)))
        zone = prof[j0:j1, i0:i1]
        self.seuils = None
        self.volume = None   # (profondeur du bord de l'acteur, écart jusqu'à son point le plus proche)
        if zone.size >= 12:
            zh, zw = zone.shape
            coeur = zone[zh // 4:max(zh // 4 + 1, zh - zh // 4), zw // 4:max(zw // 4 + 1, zw - zw // 4)]
            devant, fond = float(np.median(coeur)), float(np.percentile(zone, 8))
            if devant - fond > 0.07:
                self.seuils = (fond + 0.40 * (devant - fond), fond + 0.78 * (devant - fond))
                nez = float(np.percentile(coeur, 96))
                bord = fond + 0.78 * (devant - fond)
                if nez - bord > 0.015:
                    self.volume = (bord, nez - bord)
        # la tête : autour des yeux quand ils sont repérés (elle tourne plus que le corps)
        self.tete = None
        if len(self.yeux) >= 2:
            ex = sum(e[0] for e in self.yeux) / len(self.yeux)
            ey = sum(e[1] for e in self.yeux) / len(self.yeux)
            ecart = max(e[0] for e in self.yeux) - min(e[0] for e in self.yeux)
            self.tete = (ex, ey, max(24.0, 2.6 * ecart))

    def poids(self, sx, sy, relief):
        """Part de l'acteur en chaque point : 1 sur lui, 0 sur le décor et hors de sa boîte.
        relief(x, y) → profondeur de l'image d'origine en ces points (px)."""
        x0, y0, x1, y1 = self.boite
        mx, my = self.larg * 0.14, self.haut * 0.12
        w = (np.clip((sx - x0) / mx, 0, 1) * np.clip((x1 - sx) / mx, 0, 1)
             * np.clip((sy - y0) / my, 0, 1) * np.clip((y1 - sy) / my, 0, 1))
        w = w * w * (3 - 2 * w)
        if self.seuils:
            bas, haut = self.seuils
            d = np.clip((relief(sx, sy) - bas) / max(1e-3, haut - bas), 0, 1)
            w = w * d * d * (3 - 2 * d)
        return w

    def regard(self, tt):
        """Où regardent les yeux : (gx, gy) dans [-1, 1]. Le regard se pose, tient deux à quatre secondes, puis saute
        ailleurs en un dixième de seconde ; il revient souvent droit devant."""
        cycle = 2.2 + 1.6 * _hasard(self.g, 11)
        return _poses(self.g, tt, cycle, 0.10, 21, 0.4), 0.55 * _poses(self.g, tt, cycle, 0.10, 21.25, 0.4, 21)

    def pose(self, tt):
        """L'attitude du moment : (tourne, hoche, incline) dans [-1, 1], tenue trois à cinq secondes."""
        return (_poses(self.g, tt, 3.4 + 1.8 * _hasard(self.g, 12), 0.55, 31, 0.25),
                _poses(self.g, tt, 4.1 + 1.6 * _hasard(self.g, 13), 0.60, 32, 0.35),
                _poses(self.g, tt, 3.8 + 1.4 * _hasard(self.g, 14), 0.70, 33, 0.30))

    def clignement(self, tt):
        """0 (œil ouvert) → 1 (fermé) : un battement toutes les trois secondes environ, parfois double, et souvent
        un battement au moment où le regard change de direction."""
        res = 0.0
        cr = 2.2 + 1.6 * _hasard(self.g, 11)
        tr = tt + cr * _hasard(self.g, 21)
        nr = math.floor(tr / cr)
        if _hasard(self.g, nr, 5) < 0.55:
            dt = tr - nr * cr
            if 0.0 <= dt < 0.26:
                res = dt / 0.07 if dt < 0.07 else (1.0 if dt < 0.11 else 1.0 - (dt - 0.11) / 0.15)
        cycle = 2.9 + 1.3 * _hasard(self.g, 2)
        n = math.floor(tt / cycle)
        for m in (n - 1, n):
            t0 = (m + 0.15 + 0.7 * _hasard(self.g, m, 7)) * cycle
            for retard in ((0.0, 0.34) if _hasard(self.g, m, 9) < 0.22 else (0.0,)):
                dt = tt - t0 - retard
                if 0.0 <= dt < 0.30:
                    res = max(res, dt / 0.08 if dt < 0.08 else (1.0 if dt < 0.13 else 1.0 - (dt - 0.13) / 0.17))
        return res


class Jeu:
    """Le jeu d'un plan : .deformer() bouge les corps dans le maillage, .retoucher() anime les visages."""

    def __init__(self, fiches, regl, taille, prof, graine=0.0):
        self.taille = taille
        self.style = regl.get("style", "dessin")
        self.moi = regl.get("moi") or ""
        self.paroles = list(regl.get("paroles") or [])
        self.acteurs = []
        for f in fiches or []:
            try:
                self.acteurs.append(Acteur(f, taille, prof))
            except (KeyError, TypeError, ValueError, IndexError):
                continue
        self.graine = float(graine)
        self.force = 1.0 if self.style == "dessin" else 0.6

    def __bool__(self):
        return bool(self.acteurs)

    def prise(self, tt):
        """(qui, début) de la parole en cours, ou (None, 0)."""
        for t0, t1, qui, _ in self.paroles:
            if t0 - 0.04 <= tt <= t1 + 0.12:
                return qui, t0
        return None, 0.0

    def _parle(self, a, qui):
        if qui is None or a.geste == "fige":
            return False
        if qui == NARRATEUR:
            return bool(self.moi) and a.nom == self.moi and a.raconte and self.style == "dessin"
        return a.nom in qui.split()

    def deformer(self, sx, sy, relief, tt, tl, p, v):
        """Le déplacement des acteurs aux points (sx, sy) du maillage → (dx, dy) en px de l'image d'origine :
        le maillage ira chercher l'image en (sx - dx, sy - dy). relief(x, y) → profondeur en ces points."""
        ddx = np.zeros_like(sx)
        ddy = np.zeros_like(sy)
        qui, debut = self.prise(tt)
        orateurs = [a for a in self.acteurs if self._parle(a, qui)]
        cible = orateurs[0].ax if orateurs else None
        vv = min(1.0, v * 1.25)
        for a in self.acteurs:
            if a.geste == "fige":
                continue
            k = self.force * a.ampleur
            ph = a.g * 0.37
            u = sx - a.ax                      # écart au centre (px)
            hh = (a.ay - sy)                   # hauteur au-dessus des pieds (px), négative pour la Main
            lent = 4.4 if a.geste == "dort" else 3.1
            souffle = (0.020 if a.geste == "dort" else 0.011) * k * math.sin(2 * math.pi * tt / lent + ph)
            # une attitude tenue puis une autre, plutôt qu'un balancement sans fin ; il reste un souffle de vie
            tourne, hoche, incline = a.pose(tt)
            penche = 0.004 * k * math.sin(tt * 1.15 + ph * 1.7) + 0.011 * k * incline
            retard = 0.011 * k * (a.pose(tt - 0.20)[2] - incline)   # le haut (feuilles, cheveux) suit avec retard
            if a.geste in ("dort", "descend"):
                tourne = hoche = retard = 0.0
            tx = ty = 0.0
            parle = a in orateurs
            if parle:   # il parle : petit saut sur les syllabes, il s'étire, il hoche
                souffle += 0.013 * k * vv
                ty -= 0.008 * a.haut * k * vv
                penche += 0.010 * k * math.sin(tt * 6.1 + ph) * vv
                tourne *= 0.4                  # il fait face à ceux à qui il parle
                hoche = 0.35 * hoche + 0.85 * (vv - 0.35)   # la tête accompagne chaque syllabe
                ds = tt - debut
                if 0.0 <= ds < 0.45:           # sursaut à la première syllabe
                    souffle += 0.045 * k * math.exp(-ds * 7.0) * math.cos(ds * 21.0)
            elif cible is not None and self.style == "dessin":  # il écoute : il se penche vers celui qui parle
                sens = 1.0 if cible > a.ax else -1.0
                vers = _doux((tt - debut) / 0.5)
                penche += 0.024 * k * sens * vers
                tourne = tourne * (1 - 0.75 * vers) + 0.9 * sens * vers   # et il tourne la tête vers lui
            if self.style == "dessin" and tl < 0.6:  # il se pose en entrant dans le plan
                souffle += 0.035 * k * math.exp(-tl * 6.0) * math.cos(tl * 17.0)
            if a.geste == "tremble":
                tx += 2.6 * k * math.sin(tt * 41.0 + ph) + 1.4 * k * math.sin(tt * 67.0)
                ty += 1.6 * k * math.sin(tt * 53.0 + ph)
                souffle -= 0.012 * k * (0.5 + 0.5 * math.sin(tt * 2.2 + ph))  # il se tasse
            elif a.geste == "descend":
                ty += a.haut * (0.16 * _doux(p) * k - 0.05) + 3.0 * math.sin(tt * 2.1)
                tx += a.larg * 0.03 * math.sin(tt * 0.9 + ph)
                penche *= 0.3
                souffle = 0.012 * k * math.sin(tt * 2.6)  # les doigts se referment un peu
            elif a.geste == "marche":
                pas = tt * 2 * math.pi * 1.7
                ty -= a.haut * 0.022 * k * abs(math.sin(pas / 2)) * 2
                penche += 0.035 * k * math.sin(pas / 2)
                tx += a.larg * 0.10 * k * (p - 0.5)
            elif a.geste == "agite":
                tx += a.larg * 0.11 * k * math.sin(tt * 2.5 + ph)
                ty += a.haut * 0.015 * k * math.sin(tt * 5.0 + ph)
            elif a.geste == "trace":
                tx += a.larg * 0.10 * k * math.sin(tt * 2.9 + ph)
                ty += a.haut * 0.012 * k * math.sin(tt * 5.8)
            elif a.geste == "guette":
                tx += a.larg * 0.05 * k * math.sin(tt * 0.8 + ph)
            hn = np.clip(hh / a.haut, 0.0, 1.0)
            dx = -u * souffle * 0.55 + hh * (penche + retard * hn) + tx   # il grandit → il s'affine : la matière se conserve
            dy = -hh * souffle + ty
            if a.volume and (tourne or hoche):
                # la tête tourne : ce qui est près de l'œil du spectateur (le nez, le ventre) glisse dans le sens du
                # regard, le bord de la silhouette part un peu à l'opposé — le relief donne le volume
                z = np.clip((relief(sx, sy) - a.volume[0]) / a.volume[1], -0.4, 1.3) - 0.35
                if a.tete:
                    ex, ey, rt = a.tete
                    z = z * (0.35 + 0.65 * np.exp(-((sx - ex) ** 2 + (sy - ey) ** 2) / (2 * rt * rt)))
                    ampl_x, ampl_y = 2.3 * rt * 0.060, 2.3 * rt * 0.034
                else:
                    ampl_x, ampl_y = a.larg * 0.045, a.haut * 0.018
                dx = dx + ampl_x * k * tourne * z
                dy = dy + ampl_y * k * hoche * z
            # le point d'arrivée montre l'acteur s'il vient de l'acteur : le poids se lit au point de départ,
            # que l'on approche en trois passes (sinon la silhouette resterait sur place et seule sa peau glisserait)
            w0 = a.poids(sx - dx, sy - dy, relief)
            w1 = a.poids(sx - w0 * dx, sy - w0 * dy, relief)
            w2 = a.poids(sx - w1 * dx, sy - w1 * dy, relief)
            w = (w1 + w2) / 2
            ddx += w * dx
            ddy += w * dy
        return ddx, ddy

    def retoucher(self, image, neuve, tt, v):
        """Les visages : paupières et bouches, peints sur une copie de l'image (rendue telle quelle si rien ne bouge)."""
        qui, debut = self.prise(tt)
        vv = min(1.0, v * 1.3)
        gestes = []
        orateurs = [a for a in self.acteurs if self._parle(a, qui)]
        for a in self.acteurs:
            if a.geste == "fige":
                continue
            if a.yeux and a.geste != "dort":
                gx, gy = a.regard(tt)
                if a in orateurs:               # il parle : il regarde ceux à qui il parle (droit devant)
                    gx, gy = 0.35 * gx, 0.35 * gy
                elif orateurs and self.style == "dessin":   # il écoute : ses yeux vont vers celui qui parle
                    vers = _doux((tt - debut) / 0.25)
                    gx = gx * (1 - vers) + (0.9 if orateurs[0].ax > a.ax else -0.9) * vers
                    gy = gy * (1 - 0.6 * vers)
                if abs(gx) + abs(gy) > 0.04:
                    for e in a.yeux:
                        gestes.append(("regard", e, (gx * self.force, gy * self.force), a))
            c = a.clignement(tt)
            if c > 0.03:
                for e in a.yeux:
                    gestes.append(("oeil", e, c, a))
            if a.bouche and self.style == "dessin":
                parle = self._parle(a, qui)
                if a.bouche["type"] == "fermee":
                    if parle and vv > 0.06:
                        gestes.append(("machoire", a.bouche, vv, a))
                else:
                    k = (0.50 + 0.72 * vv) if parle else a.bouche["repos"]  # au repos, la bouche reste entrouverte
                    gestes.append(("bouche", a.bouche, k, a))
        if not gestes:
            return image
        if not neuve:
            image = image.copy()
        ws, hs = image.size
        for sorte, z, val, a in gestes:
            if sorte == "regard":
                cx, cy, rx, ry = z
                x0, y0 = int(max(0, cx - rx - 2)), int(max(0, cy - ry - 2))
                x1, y1 = int(min(ws, cx + rx + 3)), int(min(hs, cy + ry + 3))
                if x1 - x0 < 6 or y1 - y0 < 4:
                    continue
                m = np.asarray(image.crop((x0, y0, x1, y1)), dtype="float32")
                m = _glisser(m, cx - x0, cy - y0, rx, ry, val[0] * rx * 0.24, val[1] * ry * 0.20)
            elif sorte == "oeil":
                cx, cy, rx, ry = z
                ex, ey = rx * 1.12, ry * 1.08 + 1.0      # un peu plus large que l'œil : ses cils sont recouverts
                x0, y0 = int(max(0, cx - ex * 1.75)), int(max(0, cy - ey * 1.3 * 1.75))
                x1, y1 = int(min(ws, cx + ex * 1.75)), int(min(hs, cy + ey * 1.75))
                if x1 - x0 < 6 or y1 - y0 < 6:
                    continue
                m = np.asarray(image.crop((x0, y0, x1, y1)), dtype="float32")
                m = _paupiere(m, cx - x0, cy - y0, ex, ey, val)   # la paupière descend, soulignée de cils
            else:
                cx, cy, rx, ry = z["c"]
                if sorte == "bouche":
                    bx, by = rx * 1.45, ry * 2.6 + 6
                else:
                    bx, by = rx * 1.25, max(ry * 3.0, rx * 0.9) + 6
                x0, y0 = int(max(0, cx - bx)), int(max(0, cy - by))
                x1, y1 = int(min(ws, cx + bx)), int(min(hs, cy + by))
                if x1 - x0 < 6 or y1 - y0 < 6:
                    continue
                m = np.asarray(image.crop((x0, y0, x1, y1)), dtype="float32")
                if sorte == "bouche":
                    m = _pincer(m, cx - x0, cy - y0, ry * 1.1, ry * 1.1, val, z["angle"])
                else:
                    peau = m[max(0, int(cy - y0 - by * 0.7)):max(1, int(cy - y0 - by * 0.3)), :].reshape(-1, 3).mean(axis=0)
                    teinte = peau * 0.16 + np.array([52.0, 10.0, 14.0])
                    m = _machoire(m, cx - x0, cy - y0, rx, val * max(ry * 3.0, rx * 0.42), z["angle"], teinte)
            image.paste(Image.fromarray(m), (x0, y0))
        return image


def preparer(fiche, plan, taille, prof):
    """Le jeu du plan, ou None : pas d'acteur sur cette image, série qui ne joue pas, STUDIO_JEU=0."""
    regl = plan.get("jeu")
    if not actif() or not regl or not fiche.get("acteurs"):
        return None
    j = Jeu(fiche["acteurs"], regl, taille, prof, float(plan.get("graine", 0)))
    return j if j else None
