#!/usr/bin/env python3
"""Plans photographiques du studio TikTok : de vraies images, mises en mouvement.

Quand une série possède des images dans medias/<serie>/ (avec plans.json), ses épisodes sont montés
avec elles plutôt qu'avec les décors dessinés de scenes.py. Chaque image vit :

- relief : une carte de profondeur (<nom>_prof.png, calculée une fois, blanc = proche) fait bouger
  le premier plan plus que le fond quand la caméra avance ou glisse, comme une vraie prise de vue ;
- défilement : derrière les vitres, le tunnel avance vers la caméra (boucle de zoom autour du point de fuite,
  limitée aux zones lointaines de la carte de profondeur), et la cabine vibre au passage des joints de rail ;
- lumière : les néons froids vacillent, les lampes chaudes respirent ou suivent la voix,
  les lumières du tunnel passent sur la cabine, la poussière flotte dans les faisceaux ;
- jeu des personnages : là où plans.json déclare des « acteurs », ils respirent, clignent des yeux, parlent quand la
  voix parle et réagissent (jeu.py) ; le décor derrière eux ne bouge pas ;
- pellicule : vignettage et grain refaits à chaque image.

Clips : quand une image possède un vrai clip vidéo (medias/<serie>/clips/<nom>_01.mp4, tourné à partir d'elle),
le plan montre le clip à la place de la photo animée : les personnages bougent vraiment. Chaque apparition
prend le passage suivant du clip ; quand il est épuisé, ou s'il est illisible, la photo animée revient.
Série en « boucle » (bible.json, "animation": {"clips": "boucle"}) : un clip épuisé repart de son début autant de fois
qu'il le faut, l'image ne redevient jamais fixe (clips courts faits pour tourner en rond, aller puis retour).

Rien n'est téléchargé ni généré au rendu : pillow + numpy suffisent, comme pour les décors dessinés (ffmpeg lit les clips).
STUDIO_PHOTOS=0 force les décors dessinés ; STUDIO_CLIPS=0 garde les photos animées partout ;
STUDIO_DEFILE=0 fige le tunnel ; STUDIO_VIBRATION=0 coupe les vibrations ; STUDIO_JEU=0 fige les personnages.
"""
import json
import math
import os
import re
import subprocess
import unicodedata

import numpy as np
from PIL import Image, ImageChops, ImageFilter

ICI = os.path.dirname(os.path.abspath(__file__))
MEDIAS = os.path.join(ICI, "medias")
PREFIXE = "photo:"
LARGEUR, HAUTEUR = 1080, 1920
NX, NY = 36, 64  # maillage de la déformation de relief (cases de 30 px)
MESH = getattr(getattr(Image, "Transform", Image), "MESH")
AFFINE = getattr(getattr(Image, "Transform", Image), "AFFINE")
_BANQUES = {}
_OUTILS = {}
_LUTS = {}


def _lut(k, canaux=3):
    """Table d'atténuation (0 → 1) par pas de 1/64, pour une image en couleurs (3) ou un masque (1)."""
    n = max(0, min(64, int(round(k * 64))))
    if (n, canaux) not in _LUTS:
        _LUTS[(n, canaux)] = [int(v * n / 64) for v in range(256)] * canaux
    return _LUTS[(n, canaux)]


def _hasard(*v):
    x = math.sin(sum((i + 1) * 12.9898 * float(a) for i, a in enumerate(v))) * 43758.5453
    return x - math.floor(x)


def _doux(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


RE_CLIP = re.compile(r"^(.+)_(\d+)\.mp4$")
CLIP_MINI = 1.5  # en dessous (en secondes de clip restant), le plan garde la photo animée
CLIP_RALENTI = 0.8  # un clip un peu court est ralenti, jamais plus que cela : au-delà, la dernière image tient
CLIP_DECALAGE = 2.9  # secondes de décalage du départ d'un clip par numéro d'épisode
CLIP_PLAN_MAXI = 4.95  # durée maximale d'un plan tenu par un clip, en secondes (aucun plan ne traîne 5 s)
CLIP_L, CLIP_H = 720, 1280  # taille de lecture des clips, agrandie ensuite comme une photo


def clips_actifs():
    return os.environ.get("STUDIO_CLIPS", "1") != "0"


def duree_clip(chemin):
    """Durée d'un clip en secondes (lue par ffmpeg), 0 s'il est illisible."""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-i", chemin], capture_output=True, text=True, timeout=20)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    except Exception:
        return 0.0


def _net(texte):
    """Les mots d'un texte, en minuscules et sans accent."""
    t = unicodedata.normalize("NFD", str(texte).lower())
    return re.findall(r"[a-z0-9]+", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def _a_un_clip(b, scene):
    try:
        return bool(b.clips(str(scene)))
    except Exception:
        return False


def attribuer_clips(plans, b, numero=0, boucle=False):
    """Donne aux plans qui le peuvent un passage de vrai clip vidéo : plan["clip"] = {fichier, debut, vitesse, duree}.
    Chaque apparition d'une image prend la suite de son clip (jamais deux fois le même passage) ; un passage un peu
    court est légèrement ralenti ; quand il ne reste plus assez de clip, le plan garde sa photo animée.
    Un clip n'a pas besoin d'être haché comme une photo : le plan qui en reçoit un absorbe les plans suivants tant
    que la phrase n'est pas finie, ou tant qu'ils parlent de la même image (dans la limite de CLIP_PLAN_MAXI).
    Il n'absorbe pas un plan qui a son propre clip à montrer (sauf l'accroche, qui reste entière sur son image) :
    plus il y a de clips, plus le montage est vif.
    D'un épisode à l'autre, un clip ne commence pas au même endroit (décalage selon le numéro), sauf celui de
    l'image d'ouverture, qui part toujours de son début : celui qui suit la série ne revoit pas chaque soir les mêmes secondes.
    boucle=True : un clip arrivé au bout (ou trop entamé pour tenir le plan) repart de son début, autant de fois qu'il
    le faut ; chaque apparition de l'image est alors un vrai clip, quitte à remontrer un passage. Quand l'image a
    plusieurs clips (_01, _02, _03… : d'autres angles de la même scène), ils tournent : chaque apparition prend le
    clip le moins montré de l'épisode, jamais celui du plan précédent, et l'ordre change d'un épisode à l'autre ;
    le plan ne s'allonge plus sur la phrase suivante, qui reçoit son propre angle (champ, contrechamp)."""
    if not b or not clips_actifs():
        return 0
    etats, n, i = {}, 0, 0  # chemin → [position, départ, tour bouclé, secondes déjà prises]
    fois, dernier = {}, None  # en boucle : chemin → nombre de plans déjà tenus ; clip du plan précédent
    ouverture = str(plans[0].get("scene")) if plans else ""
    while i < len(plans):
        plan = plans[i]
        i += 1
        scene = str(plan.get("scene"))
        if not scene.startswith(PREFIXE):
            continue
        try:
            dispo = b.clips(scene)
        except Exception:
            dispo = []
        if not dispo:
            continue
        for chemin, total in dispo:
            if chemin not in etats:
                propre = (sum(ord(c) for c in os.path.basename(chemin)) % 7) * 0.9  # chaque clip a son propre décalage
                depart = 0.0 if scene == ouverture or not numero else round(
                    (int(numero) * CLIP_DECALAGE + propre) % max(1.0, total - CLIP_MINI), 2)
                etats[chemin] = [depart, depart, False, 0.0]
        # le clip qui a le plus de réserve ; à égalité, le premier
        chemin, total = max(dispo, key=lambda c: c[1] - etats[c[0]][3])
        tournant = boucle and len(dispo) > 1
        if tournant:  # plusieurs angles : le moins montré, pas celui d'avant, ordre décalé par le numéro d'épisode
            rang = {c[0]: (k - int(numero or 0)) % len(dispo) for k, c in enumerate(dispo)}
            chemin, total = min(dispo, key=lambda c: (fois.get(c[0], 0), c[0] == dernier, rang[c[0]]))
        e = etats[chemin]
        d = max(0.5, float(plan["t1"]) - float(plan["t0"]))
        reste = (e[1] if e[2] else total) - e[0] - 0.05
        if boucle:
            reste = total - e[0] - 0.05
            if reste < min(total - 0.05, d * CLIP_RALENTI):  # pas de quoi tenir le plan : le clip repart de son début
                e[0], reste = 0.0, total - 0.05
        elif reste < min(CLIP_MINI, d) and not e[2] and e[1] > 0:  # fin du clip : on reprend à son début, jusqu'au départ
            e[3] += max(0.0, total - e[0])
            e[0], e[2] = 0.0, True
            reste = e[1] - 0.05
        if reste < min(CLIP_MINI, d) and not boucle:
            continue
        debut = e[0]
        cles = b.mots(scene)
        while i < len(plans):  # le plan s'allonge : la suite de la phrase, puis les phrases qui montrent la même image
            q = plans[i]
            if bool(q.get("suspens")) != bool(plan.get("suspens")):
                break
            if q.get("parole") and str(q.get("scene")) != scene:
                break  # le plan suivant montre celui qui parle (jeu.py) : il garde son image
            finie = str(plan.get("texte", "")).rstrip().endswith((".", "!", "?", "…", "»"))
            appelle = str(q.get("scene")) == scene or any(
                w == c or (len(c) >= 5 and w.startswith(c)) for w in _net(q.get("texte", "")) for c in cles)
            if finie and not appelle:
                break
            if tournant and appelle and float(q["t1"]) - float(q["t0"]) >= CLIP_MINI:
                q["scene"] = plan["scene"]  # la phrase parle encore de cette scène : elle la garde à l'image…
                break  # … et un autre angle la montre
            if (plan is not plans[0] and not appelle and float(q["t1"]) - float(q["t0"]) >= CLIP_MINI
                    and _a_un_clip(b, q.get("scene"))):
                break  # le plan suivant a son propre clip : on le laisse le montrer (sauf l'accroche, qui reste entière)
            if float(q["t1"]) - float(plan["t0"]) > min(CLIP_PLAN_MAXI, reste / CLIP_RALENTI):
                break
            plan["t1"] = q["t1"]
            plan["texte"] = (str(plan.get("texte", "")) + " " + str(q.get("texte", ""))).strip()
            del plans[i]
        d = max(0.5, float(plan["t1"]) - float(plan["t0"]))
        vitesse = max(CLIP_RALENTI, min(1.0, reste / d))
        pris = min(reste, d * vitesse)
        plan["clip"] = {"fichier": chemin, "debut": round(debut, 3), "vitesse": round(vitesse, 3), "duree": round(pris, 3)}
        e[0] = debut + pris
        e[3] += pris
        fois[chemin] = fois.get(chemin, 0) + 1
        dernier = chemin
        n += 1
    return n


class LecteurClip:
    """Lit un passage de clip image par image, à la cadence du montage, par un tube ffmpeg (rien n'est gardé en mémoire)."""

    def __init__(self, fichier, debut, duree, vitesse, fps):
        self.taille = CLIP_L * CLIP_H * 3
        filtre = (f"setpts=PTS/{max(0.25, float(vitesse)):.4f},fps={int(fps)},"
                  f"scale={CLIP_L}:{CLIP_H}:force_original_aspect_ratio=increase,crop={CLIP_L}:{CLIP_H}")
        self.proc = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-ss", f"{max(0.0, float(debut)):.3f}", "-t", f"{max(0.2, float(duree)):.3f}",
             "-i", fichier, "-an", "-vf", filtre, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.k = -1
        self.image = None
        if self.lire(0) is None:
            self.fermer()
            raise OSError(f"clip illisible : {fichier}")

    def lire(self, k):
        """L'image numéro k du passage ; après la fin du passage, la dernière image tient."""
        while self.k < k and self.proc is not None:
            brut = self.proc.stdout.read(self.taille)
            if len(brut) < self.taille:
                self.fermer()
                break
            self.image = Image.frombuffer("RGB", (CLIP_L, CLIP_H), brut, "raw", "RGB", 0, 1)
            self.k += 1
        return self.image

    def fermer(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                proc.kill()
                proc.stdout.close()
                proc.wait(timeout=5)
            except Exception:
                pass

    def __del__(self):
        self.fermer()


def _fabriquer_clip(plan, fiche, nom):
    """Le plan en vrai clip vidéo : même interface que le plan photographique (.plein → image 1080×1920 finie)."""
    c = plan["clip"]
    try:
        fps = max(12, min(30, int(os.environ.get("STUDIO_FPS", "24"))))
    except ValueError:
        fps = 24
    lecteur = LecteurClip(c["fichier"], c.get("debut", 0.0), c.get("duree", 8.0), c.get("vitesse", 1.0), fps)
    o = _outils()
    cadrages = fiche.get("cadrages") or [[0.5, 0.4, 1.0]]
    fx, fy = (list(cadrages[0][:2]) + [0.4])[:2]
    m = RE_CLIP.match(os.path.basename(str(c["fichier"])))
    if m and int(m.group(2)) > 1:  # un autre angle que l'image de la fiche : son sujet est au centre, dans la moitié haute
        fx, fy = 0.5, 0.36

    def plein(tl, p, v, i, zoom, glisse=0.0, tremble=(0.0, 0.0), noirceur=0.0):
        """L'image du clip à l'instant tl : le clip a déjà sa caméra, le montage n'ajoute qu'un léger zoom,
        les secousses, puis la même pellicule que les photos (vignettage, grain)."""
        im = lecteur.lire(int(tl * fps + 0.5))
        z = 1.0 + max(0.0, zoom - 1.0) * 0.45  # zoom du montage adouci : le mouvement vient du clip
        w, h = CLIP_L / z, CLIP_H / z
        bx, by = tremble
        x0 = min(max(fx * CLIP_L - w / 2 + bx * CLIP_L / 540, 0.0), CLIP_L - w)
        y0 = min(max(fy * CLIP_H - h * 0.41 + by * CLIP_H / 960, 0.0), CLIP_H - h)
        vue = im.resize((LARGEUR, HAUTEUR), Image.BICUBIC, box=(x0, y0, x0 + w, y0 + h))
        vue = ImageChops.multiply(vue, o["vign"])
        if noirceur > 0.02:
            vue.paste(o["noir"], (0, 0), o["serre"].point(_lut(noirceur, 1)))
        return ImageChops.add(vue, o["grains"][i % 4], 1, -9)

    def dessine(t, p, v):
        return plein(t, p, v, 0, 1.08).resize((540, 960), Image.BILINEAR)

    dessine.photo = True
    dessine.clip = True
    dessine.plein = plein
    dessine.foyer = (fx * 540, fy * 960)
    dessine.nom = nom
    dessine.lecteur = lecteur
    return dessine


class Banque:
    """Les images d'une série : nom → fiche (fichier, mots, cadrages, effets…)."""

    def __init__(self, dossier, fiches):
        self.dossier = dossier
        self.fiches = {f["nom"]: f for f in fiches}
        self.noms = [f["nom"] for f in fiches]
        self._clips = None  # nom → [(chemin, durée)], lu au premier besoin

    def scenes(self, numero=None):
        """Les plans utilisables ; « depuis » réserve une image aux épisodes qui ont le droit de la montrer
        (la femme du quai n'apparaît pas avant que l'histoire la révèle) ; « jusqua » la retire ensuite (le carnet « Jour 1 »)."""
        return [PREFIXE + n for n in self.noms if numero is None
                or int(self.fiches[n].get("depuis", 1) or 1) <= int(numero) <= int(self.fiches[n].get("jusqua") or 10 ** 6)]

    def mots(self, scene):
        return str(self.fiches[scene[len(PREFIXE):]].get("mots", "")).split()

    def replis(self):
        return [PREFIXE + n for n in self.noms if self.fiches[n].get("repli")]

    def pour_heure(self, h, m):
        """Le plan qui montre cette heure à l'écran (l'horloge de la cabine affiche 02:14)."""
        for n in self.noms:
            if list(self.fiches[n].get("heure") or []) == [h, m]:
                return PREFIXE + n
        return None

    def appele(self, scene, mots_phrase):
        """Le cadrage que la phrase réclame par un mot précis (« le voyant » → la lampe de la radio), ou None."""
        for k, c in enumerate(self.fiches[scene[len(PREFIXE):]].get("cadrages") or []):
            if len(c) > 3 and set(str(c[3]).split()) & set(mots_phrase):
                return k
        return None

    def cadrage(self, scene, mots_phrase, deja_vue):
        """Le cadrage d'une apparition : celui que la phrase appelle (« mes mains » → la main sur le levier),
        sinon le suivant dans l'ordre, pour qu'une image déjà vue revienne cadrée autrement."""
        cadrages = self.fiches[scene[len(PREFIXE):]].get("cadrages") or []
        for k, c in enumerate(cadrages):
            if len(c) > 3 and set(str(c[3]).split()) & set(mots_phrase):
                return k
        return deja_vue % max(1, len(cadrages))

    def chemin(self, nom):
        return os.path.join(self.dossier, self.fiches[nom]["fichier"])

    def clips(self, scene):
        """Les clips vidéo de cette image : [(chemin, durée en s)], dans l'ordre des noms (clips/<nom>_01.mp4, _02…)."""
        if self._clips is None:
            self._clips = {}
            try:
                fichiers = sorted(os.listdir(os.path.join(self.dossier, "clips")))
            except OSError:
                fichiers = []
            for f in fichiers:
                m = RE_CLIP.match(f)
                if m and m.group(1) in self.fiches:
                    chemin = os.path.join(self.dossier, "clips", f)
                    d = duree_clip(chemin)
                    if d >= CLIP_MINI:
                        self._clips.setdefault(m.group(1), []).append((chemin, d))
        return self._clips.get(scene[len(PREFIXE):], [])


def banque(serie_id):
    """La banque d'images de la série, ou None (pas d'images, fichier illisible, STUDIO_PHOTOS=0)."""
    if os.environ.get("STUDIO_PHOTOS", "1") == "0" or not serie_id:
        return None
    dossier = os.path.join(os.environ.get("STUDIO_MEDIAS", MEDIAS), str(serie_id))
    if dossier not in _BANQUES:
        res = None
        try:
            with open(os.path.join(dossier, "plans.json"), encoding="utf-8") as f:
                fiches = [x for x in json.load(f).get("plans", [])
                          if x.get("nom") and x.get("fichier") and os.path.exists(os.path.join(dossier, x["fichier"]))]
            if len(fiches) >= 3:  # en dessous, le montage tournerait en rond : on garde les décors dessinés
                res = Banque(dossier, fiches)
        except (OSError, ValueError, AttributeError):
            res = None
        _BANQUES[dossier] = res
    return _BANQUES[dossier]


def _outils():
    """Vignettage, grain, bande de lumière et grille du maillage : préparés une fois."""
    if _OUTILS:
        return _OUTILS
    yy, xx = np.mgrid[0:HAUTEUR // 4, 0:LARGEUR // 4].astype("float32")
    r = ((xx / (LARGEUR // 4) - 0.5) ** 2) * 1.3 + ((yy / (HAUTEUR // 4) - 0.5) ** 2) * 0.9
    vign = Image.fromarray((np.clip(1.0 - 0.62 * r, 0.3, 1.0) * 255).astype("uint8"))
    _OUTILS["vign"] = vign.resize((LARGEUR, HAUTEUR), Image.BILINEAR).convert("RGB")
    _OUTILS["serre"] = Image.fromarray((np.clip(r * 2.3, 0, 1) * 255).astype("uint8")).resize((LARGEUR, HAUTEUR), Image.BILINEAR)
    _OUTILS["noir"] = Image.new("RGB", (LARGEUR, HAUTEUR))
    rng = np.random.default_rng(11)
    grains = []
    for _ in range(4):  # grain de pellicule : même valeur sur les trois couleurs
        g = np.clip(rng.normal(9, 4.2, (HAUTEUR, LARGEUR, 1)), 0, 30).astype("uint8")
        grains.append(Image.fromarray(np.repeat(g, 3, axis=2)))
    _OUTILS["grains"] = grains
    lb = 760
    x = np.linspace(-1, 1, lb, dtype="float32")[None, :]
    y = np.linspace(0, 1, HAUTEUR // 4, dtype="float32")[:, None]
    bande = np.exp(-(x * 2.4) ** 2) * (0.55 + 0.45 * np.exp(-((y - 0.35) * 2.2) ** 2))
    _OUTILS["bande"] = Image.fromarray((bande * 255).astype("uint8")).resize((lb, HAUTEUR), Image.BILINEAR)
    _OUTILS["bande_coul"] = Image.new("RGB", (lb, HAUTEUR), (196, 218, 255))
    gu, gv = np.meshgrid(np.linspace(0, 1, NX + 1, dtype="float32"), np.linspace(0, 1, NY + 1, dtype="float32"))
    _OUTILS["gu"], _OUTILS["gv"] = gu, gv
    cw, ch = LARGEUR // NX, HAUTEUR // NY
    _OUTILS["cases"] = [(i * cw, j * ch, (i + 1) * cw, (j + 1) * ch) for j in range(NY) for i in range(NX)]
    return _OUTILS


def _relief(prof, x, y):
    """Profondeur (0 loin → 1 proche) aux points (x, y) donnés en fraction de l'image, interpolée."""
    ph, pw = prof.shape
    fx = np.clip(x, 0, 1) * (pw - 1)
    fy = np.clip(y, 0, 1) * (ph - 1)
    x0 = np.minimum(fx.astype("int32"), pw - 2)
    y0 = np.minimum(fy.astype("int32"), ph - 2)
    ax, ay = fx - x0, fy - y0
    haut = prof[y0, x0] * (1 - ax) + prof[y0, x0 + 1] * ax
    bas = prof[y0 + 1, x0] * (1 - ax) + prof[y0 + 1, x0 + 1] * ax
    return haut * (1 - ay) + bas * ay


def _preparer_defile(im, prof, df):
    """Prépare le tunnel qui défile : zone lointaine (carte de profondeur) + point de fuite. None si rien à animer."""
    ws, hs = im.size
    ph, pw = prof.shape
    seuil = float(df.get("seuil", 0.18))
    m = np.clip((seuil - prof) / max(0.02, seuil * 0.4), 0, 1)
    zx0, zy0, zx1, zy1 = (list(df.get("zone") or []) + [0, 0, 1, 1])[:4] if df.get("zone") else (0, 0, 1, 1)
    yy, xx = np.mgrid[0:ph, 0:pw]
    m = m * (((xx + 0.5) / pw >= zx0) & ((xx + 0.5) / pw <= zx1) & ((yy + 0.5) / ph >= zy0) & ((yy + 0.5) / ph <= zy1))
    if pw >= 24:  # la zone est rentrée d'un cran : le défilement ne doit pas mordre sur les montants des vitres
        m = np.asarray(Image.fromarray((m * 255).astype("uint8")).filter(ImageFilter.MinFilter(3)), dtype="float32") / 255.0
    if m.max() < 0.5:
        return None
    ys, xs = np.where(m > 0.04)
    x0, x1 = int(xs.min() / pw * ws) // 4 * 4, min(ws, -(-int((xs.max() + 1) / pw * ws) // 4) * 4)
    y0, y1 = int(ys.min() / ph * hs) // 4 * 4, min(hs, -(-int((ys.max() + 1) / ph * hs) // 4) * 4)
    if x1 - x0 < 64 or y1 - y0 < 64:
        return None
    masque = Image.fromarray((m * 255).astype("uint8")).resize((ws, hs), Image.BICUBIC).crop((x0, y0, x1, y1))
    r = 2  # le tunnel en mouvement est calculé à demi-résolution : plus rapide, et le flou de vitesse est naturel
    petit = im.crop((x0, y0, x1, y1)).resize(((x1 - x0) // r, (y1 - y0) // r), Image.BILINEAR)
    px, py = (list(df.get("point") or [0.5, 0.4]) + [0.4])[:2]
    return {"boite": (x0, y0, x1, y1), "masque": masque, "petit": petit, "masque_petit": masque.resize(petit.size, Image.BILINEAR),
            "vx": (px * ws - x0) / r, "vy": (py * hs - y0) / r,
            "ampleur": max(1.2, float(df.get("ampleur", 1.8))), "periode": max(0.4, float(df.get("periode", 1.5)))}


def fabriquer(plan):
    """Construit le plan photographique : un objet appelable, avec .plein(...) → image 1080×1920 finie."""
    b = banque(plan.get("serie"))
    nom = plan["scene"][len(PREFIXE):]
    fiche = b.fiches[nom]
    if plan.get("clip") and clips_actifs():
        try:
            return _fabriquer_clip(plan, fiche, nom)
        except Exception:
            plan.pop("clip", None)  # clip absent ou illisible : la photo animée reprend sa place
    im = Image.open(b.chemin(nom)).convert("RGB")
    if abs(im.width / im.height - LARGEUR / HAUTEUR) > 0.01:  # image d'un autre format : on recadre au centre en 9:16
        w = min(im.width, int(im.height * LARGEUR / HAUTEUR))
        h = min(im.height, int(w * HAUTEUR / LARGEUR))
        x0, y0 = (im.width - w) // 2, (im.height - h) // 2
        im = im.crop((x0, y0, x0 + w, y0 + h))
    ws, hs = im.size
    o = _outils()
    effets = set(fiche.get("effets") or [])
    cadrages = fiche.get("cadrages") or [[0.5, 0.4, 1.0]]
    fx, fy, serrage = (list(cadrages[int(plan.get("cadrage", 0)) % len(cadrages)][:3]) + [1.0])[:3]
    fxs, fys = fx * ws, fy * hs
    # --- le relief : carte de profondeur, 0.5 partout si elle manque (l'image reste plane mais vivante)
    try:
        chemin_prof = os.path.splitext(b.chemin(nom))[0] + "_prof.png"
        prof = np.asarray(Image.open(chemin_prof).convert("L"), dtype="float32") / 255.0
    except (OSError, ValueError):
        prof = np.full((16, 9), 0.5, dtype="float32")
    d0 = float(_relief(prof, np.array([fx]), np.array([fy]))[0])  # le sujet reste fixe, le reste bouge autour
    # --- les lumières : halos des zones claires, froides (néons, écrans) et chaudes (voyants, lampes)
    petit = im.resize((ws // 4, hs // 4), Image.BILINEAR)
    a = np.asarray(petit, dtype="float32")
    clair = np.clip((a.max(axis=2) - 150) / 80, 0, 1)[..., None]
    chaud = (a[..., 0] > a[..., 2] * 1.15)[..., None]
    halo_c = Image.fromarray((a * clair * ~chaud * 0.55).astype("uint8")).filter(ImageFilter.GaussianBlur(7))
    halo_w = Image.fromarray((a * clair * chaud * 0.75).astype("uint8")).filter(ImageFilter.GaussianBlur(7))
    # --- le défilement : le tunnel avance derrière les vitres ; la cabine vibre quand la rame roule
    defile = None
    if fiche.get("defile") and os.environ.get("STUDIO_DEFILE", "1") != "0":
        try:
            defile = _preparer_defile(im, prof, fiche["defile"])
        except Exception:
            defile = None
    roule = "roule" in effets and os.environ.get("STUDIO_VIBRATION", "1") != "0"
    t0_plan = float(plan.get("t0", 0.0))
    graine = float(plan.get("graine", 0)) % 977
    phase = _hasard(graine, 3) * 6.28
    cote = 1 if _hasard(graine, 5) > 0.5 else -1
    camera = plan.get("camera", "avant")
    # --- la poussière : des grains lents, visibles surtout dans la lumière
    grains_p = [(_hasard(graine, k, 1), _hasard(graine, k, 2), 0.004 + 0.012 * _hasard(graine, k, 3),
                 1.0 + 2.2 * _hasard(graine, k, 4), _hasard(graine, k, 6) * 6.28) for k in range(34)] if "poussiere" in effets else []
    couleur_p = Image.new("RGB", (LARGEUR, HAUTEUR), (255, 232, 190))
    # --- le jeu : les personnages de l'image respirent, clignent des yeux, parlent (jeu.py)
    acteurs = None
    try:
        import jeu
        acteurs = jeu.preparer(fiche, plan, (ws, hs), prof)
    except Exception:
        acteurs = None

    def relief_px(x, y):
        return _relief(prof, x / ws, y / hs)

    def plein(tl, p, v, i, zoom, glisse=0.0, tremble=(0.0, 0.0), noirceur=0.0):
        """L'image du plan à l'instant tl (s) : caméra + relief + lumières + pellicule, en 1080×1920."""
        e = _doux(p)
        z = max(1.0, zoom * serrage)
        w, h = ws / z, hs / z
        # caméra : le sujet vise le tiers haut de l'écran ; le glissement reste dans l'image
        pan = min(0.042 * ws, (ws - w) / 2) if camera in ("droite", "gauche") else 0.0
        tt = t0_plan + tl  # temps de l'épisode : vibrations et défilement continuent d'un plan à l'autre
        bx, by = tremble
        if roule:  # la rame roule : vibration fine + double à-coup à chaque joint de rail
            bx += 0.7 * math.sin(tt * 38.0 + phase) + 0.5 * math.sin(tt * 61.0)
            by += 0.9 * math.sin(tt * 44.0) + 0.6 * math.sin(tt * 71.0 + 1.0)
            c = tt % 1.24
            for retard in (0.0, 0.17):
                dj = c - retard
                if 0.0 <= dj < 0.2:
                    by += 4.0 * (1 - dj / 0.2) ** 2 * math.cos(dj * 55)
        mx, my = min(14.0, (ws - w) / 2), min(14.0, (hs - h) / 2)  # un peu de marge pour que l'image puisse vibrer
        cx = min(max(fxs, w / 2 + pan + mx), ws - w / 2 - pan - mx) + glisse * pan
        cy = min(max(fys + 0.09 * h, h / 2 + my), hs - h / 2 - my)
        x0 = min(max(cx - w / 2 + bx * ws / 540, 0.0), ws - w)
        y0 = min(max(cy - h / 2 + by * hs / 960, 0.0), hs - h)
        sx = x0 + o["gu"] * w
        sy = y0 + o["gv"] * h
        # relief : chaque point se décale selon sa profondeur (le proche bouge plus que le lointain)
        dp = _relief(prof, sx / ws, sy / hs) - d0
        if camera in ("droite", "gauche"):
            lat, fuite = glisse * 20.0, 0.012
        else:
            lat = 13.0 * math.sin(tl * 0.85 + phase) * cote
            fuite = 0.052 * (e if camera == "avant" else 1 - e)
        haut = 6.0 * math.sin(tl * 0.6 + phase * 1.7) + 2.0 * math.sin(tl * 1.4)
        qx = sx - dp * (lat + (sx - fxs) * fuite)
        qy = sy - dp * (haut + (sy - fys) * fuite)
        if acteurs:  # les corps bougent dans le maillage : le décor derrière eux reste en place
            jx, jy = acteurs.deformer(sx, sy, relief_px, tt, tl, p, v)
            qx, qy = qx - jx, qy - jy
        qx = np.clip(qx, 0, ws - 1)
        qy = np.clip(qy, 0, hs - 1)
        quads = np.stack([qx[:-1, :-1], qy[:-1, :-1], qx[1:, :-1], qy[1:, :-1],
                          qx[1:, 1:], qy[1:, 1:], qx[:-1, 1:], qy[:-1, 1:]], axis=-1).reshape(-1, 8).tolist()
        source = im
        if defile:  # deux copies du tunnel grossissent en boucle autour du point de fuite et se relaient
            q0 = (tt / defile["periode"] + phase / 6.28) % 1.0
            couches = []
            for q in (q0, (q0 + 0.5) % 1.0):
                k = 1.0 / defile["ampleur"] ** q
                mat = (k, 0, defile["vx"] * (1 - k), 0, k, defile["vy"] * (1 - k))
                couche = defile["petit"].transform(defile["petit"].size, AFFINE, mat, Image.BILINEAR)
                # là où la copie agrandie viendrait d'un objet proche (une tête, un bras), on garde le tunnel d'origine
                couches.append(Image.composite(couche, defile["petit"],
                                               defile["masque_petit"].transform(defile["petit"].size, AFFINE, mat, Image.BILINEAR)))
            melange = Image.blend(couches[0], couches[1], math.sin(math.pi * ((q0 + 0.5) % 1.0)) ** 2)
            bx0, by0, bx1, by1 = defile["boite"]
            source = im.copy()
            source.paste(melange.resize((bx1 - bx0, by1 - by0), Image.BILINEAR), (bx0, by0), defile["masque"])
        if acteurs:  # les visages : paupières et bouches
            source = acteurs.retoucher(source, source is not im, tt, v)
        vue = source.transform((LARGEUR, HAUTEUR), MESH, list(zip(o["cases"], quads)), Image.BILINEAR)
        # lumières : les néons vacillent (avec de rares creux), les lampes chaudes respirent ou suivent la voix
        kc = kw = 0.0
        if "neons" in effets:
            kc = 0.30 + 0.16 * math.sin(tl * 2.3 + phase) + 0.10 * math.sin(tl * 7.1)
            if _hasard(graine, math.floor(tl * 9)) < 0.04:
                kc = -0.55
        if "voix" in effets:
            kw = 0.12 + 0.88 * min(1.0, v * 1.5)
        elif "voyants" in effets:
            kw = 0.34 + 0.22 * math.sin(tl * 1.1 + phase) + 0.25 * v
        if kc > 0.03 or kw > 0.03:
            g = ImageChops.add(halo_c.point(_lut(max(0.0, kc))), halo_w.point(_lut(max(0.0, kw))))
            vue = ImageChops.add(vue, g.resize((LARGEUR, HAUTEUR), Image.BILINEAR, box=(x0 / 4, y0 / 4, (x0 + w) / 4, (y0 + h) / 4)))
        if kc < -0.03:
            g = halo_c.point(_lut(-kc))
            vue = ImageChops.subtract(vue, g.resize((LARGEUR, HAUTEUR), Image.BILINEAR, box=(x0 / 4, y0 / 4, (x0 + w) / 4, (y0 + h) / 4)))
        # les lumières du tunnel passent sur la cabine
        if "passage" in effets:
            cycle = 1.24
            n = math.floor((tt + phase) / cycle)
            q = ((tt + phase) % cycle) / 0.5
            force = 0.35 + 0.65 * _hasard(graine, n, 9)
            if q < 1.0 and force > 0.42:
                lb = o["bande"].width
                xb = int((LARGEUR + lb) * (1 - q) - lb) if cote > 0 else int((LARGEUR + lb) * q - lb)
                vue.paste(o["bande_coul"], (xb, 0), o["bande"].point(_lut(0.20 * force, 1)))
        if grains_p:
            calque = np.zeros((HAUTEUR // 4, LARGEUR // 4), dtype="float32")
            for gx, gy, vit, taille_g, ph_g in grains_p:
                px = (gx + 0.02 * math.sin(tl * 0.5 + ph_g) + tl * vit * 0.6) % 1.0
                py = (gy * 0.72 - tl * vit) % 0.72
                ix, iy = int(px * (LARGEUR // 4 - 3)), int(py * (HAUTEUR // 4 - 3))
                calque[iy:iy + 2, ix:ix + 2] += (0.25 + 0.75 * (0.5 + 0.5 * math.sin(tl * 1.3 + ph_g))) * taille_g * 44
            masque = Image.fromarray(np.clip(calque, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.9))
            vue.paste(couleur_p, (0, 0), masque.resize((LARGEUR, HAUTEUR), Image.BILINEAR))
        # pellicule
        vue = ImageChops.multiply(vue, o["vign"])
        if noirceur > 0.02:
            vue.paste(o["noir"], (0, 0), o["serre"].point(_lut(noirceur, 1)))
        return ImageChops.add(vue, o["grains"][i % 4], 1, -9)

    def dessine(t, p, v):
        """Aperçu au format des décors dessinés (540×960), pour les outils qui n'attendent que cela."""
        return plein(t, p, v, 0, 1.08).resize((540, 960), Image.BILINEAR)

    dessine.photo = True
    dessine.plein = plein
    dessine.foyer = (fx * 540, fy * 960)
    dessine.nom = nom
    return dessine
