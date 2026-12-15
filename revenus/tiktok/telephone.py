"""Écran de téléphone : les histoires racontées par messages (« Numéro inconnu »).

Une série qui porte "animation": {"telephone": true} dans bible.json est montée sur un écran de conversation dessiné ici,
image par image, sans aucune image extérieure :
- chaque phrase « Il écrit : … » devient une bulle à gauche ; les mots de la bulle arrivent quand la voix les dit ;
- chaque « J'écris : … » (« je réponds », « je tape », « j'envoie ») se tape d'abord dans la barre de saisie, en bas,
  puis part en bulle à droite ; « Je lis : … » montre un message déjà là (ou un brouillon resté dans la barre) ;
- trois petits points avant chaque message reçu, l'écran vibre et s'éclaire quand il arrive ;
- une heure dite dans le récit (« 22 h 50 ») montre l'écran verrouillé avec cette heure et le dernier message reçu ;
- les messages reçus sont datés avec l'avance de l'inconnu (dix minutes par défaut) ;
- la fissure de l'écran apparaît à l'épisode indiqué par « fissure », puis reste.

Réglages de la série (bible.json, « animation ») : contact (nom en tête de conversation), expediteurs ({mot du récit: nom}
pour une autre personne qui écrit), avance (minutes), fissure (numéro d'épisode), brouillon (numéro de l'épisode où
« Je lis : … » est un message pas encore envoyé). STUDIO_TELEPHONE=0 coupe ce montage.
"""
import math
import os
import re

LARGEUR, HAUTEUR = 1080, 1920
GAUCHE, DROITE = 120, 960  # zone utile : hors boutons de TikTok
HAUT_FIL, BAS_FIL = 436, 985  # les bulles vivent au-dessus des gros sous-titres du récit
HAUT_SAISIE, BAS_SAISIE = 1330, 1434  # la barre où le narrateur tape, sous les sous-titres, au-dessus de la légende de TikTok
VERBES_LIRE = {"lis", "lit", "recois"}
VERBES_ECRIRE = {"ecrit", "ecris", "tape", "tapes", "envoie", "envoies", "repond", "reponds", "lis", "lit", "recois"}
RE_HEURE = re.compile(r"\b(\d{1,2}) ?h(?: ?(\d{2}))?\b")
PREFIXE = "tel:"


def actif(serie):
    """Vrai si la série se raconte sur un écran de téléphone."""
    return bool((serie.get("animation") or {}).get("telephone")) and os.environ.get("STUDIO_TELEPHONE", "1") != "0"


def _net(s):
    import scenes
    return scenes.sans_accent(str(s).replace("œ", "oe").replace("Œ", "Oe")).lower()


def _doux(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _hasard(*v):
    x = math.sin(sum((i + 1) * 12.9898 * float(a) for i, a in enumerate(v))) * 43758.5453
    return x - math.floor(x)


class Fil:
    """La conversation d'un épisode : messages minutés, heures dites, instant de la fissure."""

    def __init__(self, messages, heures, contact, fissure, numero):
        self.messages = messages
        self.heures = heures  # [(t, h, mn)] : les heures dites par le récit
        self.contact = contact
        self.fissure = fissure  # None, ou l'instant (s) à partir duquel l'écran est fissuré
        self.numero = numero
        self._mise = None

    def muet(self, t):
        """Vrai pendant qu'un message est dit : la bulle le montre, les gros sous-titres se taisent."""
        return any(m["t0"] - 0.06 <= t < max(m["t1"] + 0.12, m.get("suite", 0.0) - 0.03) for m in self.messages)

    def recus(self):
        return [m["t0"] for m in self.messages if m["cote"] == "g"]

    def envoyes(self):
        """L'instant où chaque message tapé part (juste après son dernier mot)."""
        return [m["t1"] + 0.15 for m in self.messages if m["mode"] == "tape"]

    def touches(self):
        """Une frappe par mot tapé dans la barre de saisie."""
        return [a for m in self.messages if m["mode"] in ("tape", "brouillon") for _, a, _ in m["mots"]]

    def entre(self, t0, t1):
        return [m for m in self.messages if m["t0"] < t1 and m["t1"] > t0]

    def heure(self, t):
        """La dernière heure dite avant t, ou None."""
        h = None
        for th, hh, mn in self.heures:
            if th <= t + 0.05:
                h = (hh, mn)
        return h


def fil(texte, mots, serie, numero):
    """Lit le texte : → Fil, ou None si le texte et le minutage ne se recouvrent pas (le montage habituel reprend)."""
    import voix
    regl = serie.get("animation") or {}
    prises = voix.decouper(texte, serie.get("voix_personnages"))
    if sum(len(p["mots"]) for p in prises) != len(mots):
        return None
    avance = int(regl.get("avance", 10))
    expediteurs = {_net(k): v for k, v in (regl.get("expediteurs") or {}).items()}
    messages, heures, k, fin_avant, points = [], [], 0, 0.0, None
    t_fissure = None
    for p in prises:
        seg = mots[k:k + len(p["mots"])]
        k += len(p["mots"])
        if not seg:
            continue
        contexte = set(re.findall(r"[a-z]+", _net(p.get("contexte") or "")))
        if p.get("cite") and contexte & VERBES_ECRIRE:
            cote = "d" if p.get("moi") else "g"
            nom = next((v for cle, v in expediteurs.items() if cle in contexte), None) if cote == "g" else None
            t0 = seg[0][1]
            saisie = None
            if cote == "g":
                saisie = max(fin_avant, t0 - 1.1) if points is None else max(points, t0 - 4.0)
                if t0 - saisie < 0.25:
                    saisie = None
            # « recu » : bulle à gauche ; « tape » : écrit dans la barre puis envoyé ; « lu » : déjà dans la conversation ;
            # « brouillon » : reste dans la barre, pas encore envoyé
            mode = "recu" if cote == "g" else "tape"
            if cote == "d" and contexte & VERBES_LIRE:
                mode = "brouillon" if regl.get("brouillon") == numero else "lu"
            messages.append({"cote": cote, "nom": nom, "mots": [(m, a, b) for m, a, b in seg], "t0": t0, "t1": seg[-1][2],
                             "saisie": saisie, "heure": None, "mode": mode,
                             "suite": mots[k][1] if k < len(mots) else 1e9})  # le mot dit juste après le message
            fin_avant, points = seg[-1][2], None
            continue
        # le récit : heures dites, petits points, fissure
        phrase, pos, debuts = "", 0, []
        for m, a, _ in seg:
            debuts.append((pos, a))
            phrase += m + " "
            pos = len(phrase)
        for mh in ([] if "message" in _net(phrase) else RE_HEURE.finditer(phrase)):  # « son message affiche 8 h 40 » n'est pas l'heure
            hh, mn = int(mh.group(1)), int(mh.group(2) or 0)
            if hh < 24 and mn < 60:
                heures.append((max(a for d, a in debuts if d <= mh.start()), hh, mn))
        net = _net(phrase)
        if "points" in net and not p.get("cite"):
            points = seg[0][1]
        if t_fissure is None and re.search(r"\bfissure\b", net):
            t_fissure = seg[0][1]
    heures.sort()
    res = Fil(messages, heures, str(regl.get("contact") or "Numéro inconnu"), None, numero)
    for m in messages:  # l'heure sous la bulle : celle du récit, avec l'avance de l'inconnu pour les messages reçus
        h = res.heure(m["t0"])
        if h:
            total = h[0] * 60 + h[1] + (avance if m["cote"] == "g" and not m["nom"] else 0)
            m["heure"] = f"{(total // 60) % 24:02d}:{total % 60:02d}"
    ep_fissure = regl.get("fissure")
    if isinstance(ep_fissure, int):
        if numero > ep_fissure:
            res.fissure = -1.0
        elif numero == ep_fissure and t_fissure is not None:
            res.fissure = t_fissure
    return res


def habiller(plans, ecran, garder_photos=False):
    """Donne à chaque plan sa vue du téléphone : la conversation, ou l'écran verrouillé quand le récit dit une heure.
    garder_photos : la série a aussi des images, elles gardent les plans où personne n'écrit."""
    for i, p in enumerate(plans):
        dits = ecran.entre(p["t0"], p["t1"])
        heure = bool(RE_HEURE.search(p.get("texte") or ""))
        vue = "fil" if dits else ("verrou" if i == 0 or heure else "fil")
        if garder_photos and not dits and vue == "fil" and str(p.get("scene", "")).startswith("photo:"):
            continue
        p.pop("clip", None)
        p["scene"] = f"{PREFIXE}{vue}:{i}"
        p["ecran"] = ecran
        p["fil_t0"], p["fil_t1"] = p["t0"], p["t1"]
        p["ouverture_tel"] = i == 0
    return plans


def _couper(mots, f, maxi):
    """Range les mots en lignes de largeur maxi : [[(k, mot, x)]] et la largeur occupée."""
    lignes, cour, x, large = [], [], 0.0, 0.0
    esp = f.getlength(" ")
    for k, m in enumerate(mots):
        w = f.getlength(m)
        if cour and x + w > maxi:
            lignes.append(cour)
            cour, x = [], 0.0
        cour.append((k, m, x))
        x += w + esp
        large = max(large, x - esp)
    if cour:
        lignes.append(cour)
    return lignes, large


def _mise_en_page(ecran):
    """Taille de chaque bulle, calculée une fois par épisode."""
    import scenes
    if ecran._mise is None:
        f = scenes.police(54)
        res = []
        for m in ecran.messages:
            lignes, large = _couper([x[0] for x in m["mots"]], f, 620)
            res.append({"lignes": lignes, "w": max(150.0, large + 68), "h": len(lignes) * 70 + 44,
                        "pied": 38 if m["heure"] else 0, "tete": 40 if m["nom"] else 0})
        ecran._mise = res
    return ecran._mise


def fabriquer(plan, palette):
    """Le plan « téléphone » : un objet appelable avec .plein(...) → image 1080×1920, comme les plans photographiques."""
    from PIL import Image, ImageDraw, ImageFilter
    import numpy as np
    import scenes
    ecran = plan["ecran"]
    vue = plan["scene"][len(PREFIXE):].split(":")[0]
    fond, milieu, accent = palette
    mise = _mise_en_page(ecran)
    f_txt, f_nom, f_petit, f_mini = scenes.police(54), scenes.police(40), scenes.police(30), scenes.police(26)
    f_moyen = scenes.police(46)
    try:
        import viral
        f_heure = viral.police(250)
    except Exception:
        f_heure = scenes.police(230)
    # --- le fond : deux versions (calme, éclairée) entre lesquelles l'écran respire
    yy, xx = np.mgrid[0:HAUTEUR // 4, 0:LARGEUR // 4].astype("float32")
    yy, xx = yy / (HAUTEUR // 4), xx / (LARGEUR // 4)
    base = np.zeros((HAUTEUR // 4, LARGEUR // 4, 3), dtype="float32")
    lueur = np.exp(-(((xx - 0.5) / 0.75) ** 2 + ((yy - 0.36) / 0.42) ** 2))
    for c in range(3):
        base[..., c] = fond[c] * (1.25 - 0.5 * yy) + milieu[c] * 0.55 * lueur
    calme = Image.fromarray(np.clip(base, 0, 255).astype("uint8")).resize((LARGEUR, HAUTEUR), Image.BILINEAR)
    for c in range(3):
        base[..., c] += (accent[c] * 0.16 + milieu[c] * 0.35) * lueur
    vif = Image.fromarray(np.clip(base, 0, 255).astype("uint8")).resize((LARGEUR, HAUTEUR), Image.BILINEAR)
    vign = np.clip(1.0 - 0.9 * (((xx - 0.5) / 0.62) ** 2 + ((yy - 0.45) / 0.62) ** 2), 0, 1)
    serre = Image.fromarray(((1 - vign) * 255).astype("uint8")).resize((LARGEUR, HAUTEUR), Image.BILINEAR).filter(
        ImageFilter.GaussianBlur(12))
    noir = Image.new("RGB", (LARGEUR, HAUTEUR), (0, 0, 0))
    gris_bulle = scenes.melange(milieu, (255, 255, 255), 0.16)
    sombre = tuple(int(c * 0.22) for c in accent)
    eclair = bool(plan.get("eclair"))
    # une image éclair montre un moment de la suite (fil_t0, fil_t1) ; un plan normal suit son propre temps
    t0_plan, t1_plan = ((float(plan.get("fil_t0", plan["t0"])), float(plan.get("fil_t1", plan["t1"]))) if eclair
                        else (float(plan["t0"]), float(plan["t1"])))
    bas = 800 if eclair else BAS_FIL  # en ouverture, la phrase choc occupe le milieu de l'écran : la conversation remonte
    recus = ecran.recus()
    graine = float(plan.get("graine", 0)) % 977
    # la fissure : une grande diagonale et ses branches, toujours la même
    traits = []
    x, y = 610.0, 250.0
    for k in range(13):
        nx, ny = x - 34 - 30 * _hasard(k, 1), y + 92 + 46 * _hasard(k, 2)
        traits.append((x, y, nx, ny, 5))
        if k % 3 == 1:
            sens = 1 if _hasard(k, 3) > 0.5 else -1
            traits.append((x, y, x + sens * (70 + 120 * _hasard(k, 4)), y + 30 + 110 * _hasard(k, 5), 3))
        x, y = nx, ny

    def bulle(d, m, mp, x0, y0, tg, alpha):
        """Une bulle et ses mots déjà dits ; le mot en cours ressort."""
        g = m["cote"] == "g"
        a = int(255 * alpha)
        if m["nom"]:
            d.text((x0 + 8, y0 + 4), m["nom"], font=f_petit, fill=accent + (a,))
        yb = y0 + mp["tete"]
        d.rounded_rectangle([x0, yb, x0 + mp["w"], yb + mp["h"]], radius=40,
                            fill=(gris_bulle if g else accent) + (a,))
        for n_l, ligne in enumerate(mp["lignes"]):
            for k, mot, dx in ligne:
                _, a0, a1 = m["mots"][k]
                if tg < a0 - 0.04:
                    continue
                en_cours = tg < a1
                if g:
                    coul = (255, 255, 255) if not en_cours else scenes.melange(accent, (255, 255, 255), 0.35)
                else:
                    coul = sombre if not en_cours else (0, 0, 0)
                d.text((x0 + 34 + dx, yb + 22 + n_l * 70), mot, font=f_txt, fill=coul + (a,))
        if m["heure"]:
            d.text((x0 + (10 if g else mp["w"] - 10), yb + mp["h"] + 8), m["heure"], font=f_mini,
                   fill=(170, 178, 190, int(a * 0.9)), anchor="la" if g else "ra")

    def points(d, x0, y0, tg, alpha):
        """Les trois petits points : quelqu'un écrit."""
        a = int(255 * alpha)
        d.rounded_rectangle([x0, y0, x0 + 150, y0 + 92], radius=40, fill=gris_bulle + (a,))
        for k in range(3):
            s = 0.5 + 0.5 * math.sin(tg * 7.5 - k * 0.9)
            r = 9 + 3 * s
            cx, cy = x0 + 44 + k * 31, y0 + 46 - 7 * s
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, int(a * (0.45 + 0.55 * s))))

    def conversation(im, tg):
        d = ImageDraw.Draw(im, "RGBA")
        # en-tête de la conversation
        ecrit = any(m["saisie"] is not None and m["saisie"] <= tg < m["t0"] for m in ecran.messages)
        d.ellipse([124, 290, 220, 386], fill=gris_bulle + (255,), outline=accent + (200,), width=3)
        d.text((172, 338), "?", font=f_nom, fill=(255, 255, 255, 255), anchor="mm")
        d.text((246, 318), ecran.contact, font=f_nom, fill=(255, 255, 255, 255), anchor="lm")
        d.text((246, 366), "écrit…" if ecrit else "en ligne", font=f_petit,
               fill=(accent if ecrit else (150, 160, 175)) + (255,), anchor="lm")
        d.rounded_rectangle([GAUCHE, 410, DROITE, 413], radius=2, fill=(255, 255, 255, 40))
        # la barre de saisie : ce que le narrateur tape s'y écrit mot à mot, puis part
        tape = next((m for m in ecran.messages if (m["mode"] == "tape" and m["t0"] - 0.05 <= tg < m["t1"] + 0.15)
                     or (m["mode"] == "brouillon" and tg >= m["t0"] - 0.05)), None)
        if not eclair:  # (en image éclair, la phrase choc occupe cette place)
            d.rounded_rectangle([GAUCHE, HAUT_SAISIE, DROITE - 124, BAS_SAISIE], radius=52,
                                fill=(255, 255, 255, 46 if tape else 22), outline=(255, 255, 255, 120 if tape else 46), width=3)
            r = 52 + (5 * math.sin(tg * 9.0) if tape else 0)
            cx, cy = DROITE - 52, (HAUT_SAISIE + BAS_SAISIE) / 2
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(accent if tape else gris_bulle) + (255,))
            d.polygon([(cx - 17, cy + 15), (cx, cy - 21), (cx + 17, cy + 15), (cx, cy + 5)], fill=(sombre if tape else (150, 160, 175)) + (255,))
            if tape:
                dits = []  # lettre à lettre : chaque mot se tape pendant qu'il est dit
                for mot, a0, a1 in tape["mots"]:
                    if tg >= a0 - 0.04:
                        part = (tg - a0 + 0.04) / max(0.12, (a1 - a0) * 0.8)
                        dits.append(mot[:max(1, int(math.ceil(len(mot) * min(1.0, part))))])
                place = DROITE - 124 - GAUCHE - 100
                entier = " ".join(x[0] for x in tape["mots"])
                f_s = next((f for f in (f_txt, f_moyen, f_nom) if f.getlength(entier) <= place), f_nom)  # le message tient entier
                while len(dits) > 1 and f_s.getlength(" ".join(dits)) > place:
                    dits.pop(0)  # encore trop long : on suit la fin, comme sur un vrai téléphone
                texte_s = " ".join(dits)
                d.text((GAUCHE + 40, cy), texte_s, font=f_s, fill=(255, 255, 255, 255), anchor="lm")
                if math.sin(tg * 10.0) > -0.2:  # le curseur
                    xc = GAUCHE + 40 + f_s.getlength(texte_s) + 8
                    d.rectangle([xc, cy - 30, xc + 5, cy + 30], fill=accent + (255,))
            else:
                d.text((GAUCHE + 40, cy), "Message", font=f_nom, fill=(150, 160, 175, 150), anchor="lm")
        # les bulles, de la plus récente (en bas) à la plus ancienne
        y = float(bas)
        for m, mp in reversed(list(zip(ecran.messages, mise))):
            if m["mode"] == "brouillon":
                continue
            debut = m["saisie"] if m["saisie"] is not None else (m["t1"] + 0.15 if m["mode"] == "tape" else m["t0"])
            if tg < debut:
                continue
            arrive = _doux((tg - debut) / 0.22)
            if tg < m["t0"] and m["cote"] == "g":  # on n'en voit encore que les petits points
                h = 92.0
                y -= (h + 24) * arrive
                if y + h > HAUT_FIL - 40:
                    points(d, GAUCHE, y, tg, arrive)
                continue
            pousse = _doux((tg - m["t0"]) / 0.18)
            plein_h = mp["tete"] + mp["h"] + mp["pied"]
            h = plein_h if m["saisie"] is None else 92 + (plein_h - 92) * pousse
            y -= (h + 24) * (arrive if m["saisie"] is None else 1.0)
            if y + plein_h < HAUT_FIL - 60:
                break
            alpha = max(0.0, min(1.0, (y - (HAUT_FIL - 70)) / 70.0)) * (arrive if m["saisie"] is None else 1.0)
            if alpha <= 0.02:
                continue
            x0 = GAUCHE if m["cote"] == "g" else DROITE - mp["w"]
            bulle(d, m, mp, x0, y, tg, alpha)

    def verrou(im, tg):
        """Écran verrouillé : l'heure du récit en grand, le dernier message reçu en notification."""
        d = ImageDraw.Draw(im, "RGBA")
        h = ecran.heure(tg)
        if h is None:  # l'heure à venir dans ce plan, sinon la première de l'épisode
            suite = [x for x in ecran.heures if x[0] >= t0_plan - 0.05] or ecran.heures
            h = (suite[0][1], suite[0][2]) if suite else None
        y_carte = 700
        if h:
            deux = ":" if math.sin(tg * 6.283) > -0.3 else " "
            d.text((LARGEUR / 2, 520), f"{h[0]:02d}{deux}{h[1]:02d}", font=f_heure, fill=(255, 255, 255, 255), anchor="mm")
        else:
            y_carte = 520
        # la notification : le message qui arrive pendant ce plan ; en ouverture, le premier de l'épisode (l'accroche) ;
        # « Nouveau message » si quelqu'un écrit dans les secondes qui suivent ; sinon l'heure seule
        g = [m for m in ecran.messages if m["cote"] == "g"]
        apercu = next((m for m in reversed(g) if t0_plan - 0.05 <= m["t0"] <= tg), None)
        if apercu is None and plan.get("ouverture_tel"):
            apercu = g[0] if g else None
        if apercu is None and not any(t0_plan <= m["t0"] < t0_plan + 6.0 for m in g):
            return
        texte = " ".join(x[0] for x in apercu["mots"]) if apercu else "Nouveau message"
        lignes, _ = _couper(texte.split(), f_nom, 640)
        lignes = lignes[:2]
        haut = 96 + len(lignes) * 54 + 26
        age = tg - (apercu["t0"] if apercu and apercu["t0"] <= tg else t0_plan)
        saut = 1.0 - _doux(age / 0.25) if not eclair else 0.0
        y0 = y_carte - 46 * saut
        d.rounded_rectangle([GAUCHE - 10, y0, DROITE + 10, y0 + haut], radius=44, fill=(255, 255, 255, 34),
                            outline=accent + (int(200 * (0.5 + 0.5 * math.sin(tg * 5.0))),), width=4)
        d.ellipse([GAUCHE + 16, y0 + 22, GAUCHE + 80, y0 + 86], fill=gris_bulle + (255,))
        d.text((GAUCHE + 48, y0 + 54), "?", font=f_petit, fill=(255, 255, 255, 255), anchor="mm")
        d.text((GAUCHE + 100, y0 + 54), ecran.contact, font=f_petit, fill=(255, 255, 255, 255), anchor="lm")
        d.text((DROITE - 16, y0 + 54), "maintenant", font=f_mini, fill=(170, 178, 190, 255), anchor="rm")
        for n_l, ligne in enumerate(lignes):
            d.text((GAUCHE + 24, y0 + 98 + n_l * 54), " ".join(x[1] for x in ligne), font=f_nom, fill=(255, 255, 255, 255))

    def plein(tl, p, v, i, zoom, glisse=0.0, tremble=(0.0, 0.0), noirceur=0.0):
        """L'écran à l'instant tl du plan, en 1080×1920."""
        tg = t0_plan + tl
        if eclair:  # image éclair de l'ouverture : la suite, mais jamais le dernier message (c'est le suspens)
            tg = t0_plan + 0.85 * (t1_plan - t0_plan)
            if ecran.messages and vue != "verrou":
                tg = min(tg, ecran.messages[-1]["t0"] - 0.1)
        dernier = max([r for r in recus if r <= tg + 0.02], default=None)
        depuis = tg - dernier if dernier is not None else 9.0
        eclat = max(0.0, 1.0 - depuis / 0.45) if depuis >= 0 else 0.0
        im = Image.blend(calme, vif, min(1.0, 0.25 + 0.2 * math.sin(tg * 1.3) + 0.3 * v + 0.6 * eclat))
        (verrou if vue == "verrou" else conversation)(im, tg)
        if ecran.fissure is not None and tg >= ecran.fissure:
            d = ImageDraw.Draw(im, "RGBA")
            neuf = max(0.0, 1.0 - (tg - ecran.fissure) / 0.5) if ecran.fissure >= 0 else 0.0
            for x0, y0, x1, y1, ep in traits:
                d.line([x0 + 3, y0 + 3, x1 + 3, y1 + 3], fill=(0, 0, 0, 120), width=ep)
                d.line([x0, y0, x1, y1], fill=(235, 242, 255, int(150 + 105 * neuf)), width=ep)
        # caméra : léger zoom sur la conversation, secousses, vibration à l'arrivée d'un message
        z = max(1.0, 1.0 + (zoom - 1.05) * 0.55)
        bx, by = tremble
        if 0.0 <= depuis < 0.42:
            bx += 9.0 * (1 - depuis / 0.42) * math.sin(depuis * 82.0)
        cx, cy = LARGEUR / 2 + 26 * glisse, 700.0
        w, h = LARGEUR / z, HAUTEUR / z
        x0 = min(max(cx - w / 2 + bx * 2.0, 0.0), LARGEUR - w)
        y0 = min(max(cy - h * (cy / HAUTEUR) + by * 2.0, 0.0), HAUTEUR - h)
        if z > 1.001 or bx or by:
            im = im.transform((LARGEUR, HAUTEUR), Image.AFFINE, (1 / z, 0, x0, 0, 1 / z, y0), Image.BILINEAR)
        if noirceur > 0.02:
            im.paste(noir, (0, 0), serre.point(lambda s: int(s * min(1.0, noirceur * 1.4))))
        return im

    def dessine(t, p, v):
        return plein(t, p, v, 0, 1.08).resize((540, 960), Image.BILINEAR)

    dessine.photo = True
    dessine.plein = plein
    dessine.foyer = (270.0, 350.0)
    dessine.nom = vue
    _ = graine
    return dessine
