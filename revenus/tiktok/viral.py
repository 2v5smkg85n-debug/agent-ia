"""Le « mode viral » du studio : ce qui rend un épisode plus nerveux à l'écran et à l'oreille.

- sous-titres en un à trois gros mots qui claquent, mot en cours en jaune, mot fort seul à l'écran ;
- aperçu éclair : trois images de la suite passent en une demi-seconde, avant l'image d'ouverture ;
- coups de zoom et secousses plus francs sur les mots forts, plans plus courts ;
- bruitages fabriqués ici (souffle à chaque coupe, impact, montée, battements de cœur, coup final) : aucun son extérieur ;
- carte de fin en dilemme : la question de l'épisode et deux réponses à choisir en commentaire.

`STUDIO_STYLE=classique` dans le `.env` remet le montage d'avant, à l'identique. Aucun appel réseau, aucune dépendance de plus.
"""
import math
import os
import re
import unicodedata

ICI = os.path.dirname(os.path.abspath(__file__))
POLICE = os.path.join(ICI, "polices", "Montserrat-Black.ttf")
JAUNE = (255, 222, 40)   # le mot en cours
ROUGE = (255, 72, 60)    # le mot fort
BLANC = (255, 255, 255)
INTERROGATIFS = ("qui", "que", "qu", "quoi", "ou", "quand", "comment", "pourquoi", "combien", "quel", "quelle", "quels",
                 "quelles", "lequel", "laquelle", "a", "de", "dans", "sur", "avec", "pour")
_POLICES = {}


def _env(nom, defaut):
    return os.environ.get(nom, defaut)


def actif():
    """Le mode viral est le montage par défaut ; STUDIO_STYLE=classique revient à l'ancien."""
    return str(_env("STUDIO_STYLE", "viral")).strip().lower() not in ("classique", "ancien", "0")


def reglage(nom, defaut):
    """Un réglage chiffré du .env, borné par l'appelant ; la valeur par défaut si la saisie n'est pas un nombre."""
    try:
        return float(_env(nom, "") or defaut)
    except ValueError:
        return float(defaut)


def police(taille):
    """La police grasse des sous-titres (fournie avec le studio) ; à défaut, celle des décors."""
    taille = max(8, int(taille))
    if taille not in _POLICES:
        try:
            from PIL import ImageFont
            _POLICES[taille] = ImageFont.truetype(POLICE, taille)
        except Exception:
            import scenes
            _POLICES[taille] = scenes.police(taille)
    return _POLICES[taille]


def _net(mot):
    net = unicodedata.normalize("NFD", str(mot).lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in net if unicodedata.category(c) != "Mn"))


def afficher(mot):
    """Le mot tel qu'il s'affiche : en capitales, sans virgule ni point final (le « ? » et le « ! » restent)."""
    m = str(mot).strip("«»\"“” ").upper()
    m = re.sub(r"[\s.,;:…]+$", "", m)
    return m or str(mot).strip().upper()


# ----------------------------------------------------------------------------- sous-titres
def groupes(minutes, fort):
    """Regroupe les mots minutés [(mot, t0, t1)] par un à trois : un mot fort (fort(mot) vrai) ferme toujours son groupe et
    ne garde devant lui qu'un petit mot (« un secret ») ; une ponctuation ferme le groupe ; jamais plus de trois mots."""
    g, cour = [], []
    for m in minutes:
        f = bool(fort(m[0]))
        if f and cour and not (len(cour) == 1 and len(_net(cour[0][0])) <= 3):
            g.append(cour)
            cour = []
        cour.append(m)
        fin = m[0].rstrip("»\") ").endswith((".", "!", "?", "…", ",", ";", ":"))
        lettres = sum(len(_net(x[0])) for x in cour)
        if f or fin or len(cour) >= 3 or (len(cour) >= 2 and lettres >= 9):
            # un groupe ne finit pas sur un petit mot (« ce que la ») : il passe en tête du groupe suivant
            report = [cour.pop()] if not (f or fin) and len(cour) >= 2 and len(_net(m[0])) <= 3 else []
            g.append(cour)
            cour = report
    if cour:
        g.append(cour)
    return g


def mise_en_page(g, fort, maxi, largeur, y):
    """Place un groupe : [(texte, t0, t1, x, y, corps, fort)] ; une ligne, deux si elle déborde, le corps diminue s'il le faut."""
    seul_fort = len(g) == 1 and fort(g[0][0])
    base = 150 if seul_fort else 124
    while True:
        f = police(base)
        esp = base * 0.36
        ws = [f.getlength(afficher(m[0])) for m in g]

        def large(a, b):
            return sum(ws[a:b]) + esp * max(0, b - a - 1)
        if large(0, len(g)) <= maxi:
            lignes = [(0, len(g))]
        elif len(g) >= 2:
            k = min(range(1, len(g)), key=lambda i: max(large(0, i), large(i, len(g))))
            lignes = [(0, k), (k, len(g))]
        else:
            lignes = [(0, 1)]
        pire = max(large(a, b) for a, b in lignes)
        if pire <= maxi or base <= 30:
            break
        base = base - 6 if base > 62 else max(30, min(base - 2, int(base * maxi / pire)))  # mot interminable : au plus juste
    pas = base * 1.14
    places, yl = [], y - pas * (len(lignes) - 1) / 2
    for a, b in lignes:
        x = (largeur - large(a, b)) / 2
        for k in range(a, b):
            m, t0, t1 = g[k][:3]
            places.append((afficher(m), t0, t1, x + ws[k] / 2, yl, base, bool(fort(m))))
            x += ws[k] + esp
        yl += pas
    return places


def dessiner_groupe(d, places, t, rebond, largeur):
    """Dessine le groupe à l'instant t : il arrive d'un bloc avec un rebond, le mot en cours passe au jaune,
    le mot fort est rouge et tremble un court instant."""
    t0_g = places[0][1]
    age = t - t0_g + 0.05
    ech = 0.72 + 0.28 * rebond(age / 0.15)
    cx = largeur / 2
    cy = sum(p[4] for p in places) / len(places)
    fin = places[-1][2]
    for m, t0, t1, x, y, corps, f_ in places:
        en_cours = t0 - 0.05 <= t < (t1 if t1 == fin else t1 - 0.05)
        dit = t >= t0 - 0.05
        couleur = ROUGE if f_ else (JAUNE if en_cours else BLANC)
        k = ech * (1.07 if en_cours and len(places) > 1 else 1.0)
        dx = dy = 0.0
        if f_ and 0 <= t - t0 < 0.32:
            force = (1 - (t - t0) / 0.32) ** 2
            dx, dy = 9 * force * math.sin((t - t0) * 90), 7 * force * math.cos((t - t0) * 70)
        f = police(corps * k)
        xx, yy = cx + (x - cx) * ech + dx, cy + (y - cy) * ech + dy
        contour = max(6, int(corps * k * 0.085))
        alpha = 255 if dit or len(places) == 1 else 215
        d.text((xx + 2, yy + 9), m, font=f, fill=(0, 0, 0, 150), anchor="mm", stroke_width=contour, stroke_fill=(0, 0, 0, 150))
        d.text((xx, yy), m, font=f, fill=couleur + (alpha,), anchor="mm", stroke_width=contour, stroke_fill=(0, 0, 0, 255))


# ----------------------------------------------------------------------------- montage
def apercu(plans, n=3, pas=0.21):
    """Aperçu éclair : n images de la suite passent au tout début (la dernière est celle du suspens), puis l'image
    d'ouverture reprend. Retourne la nouvelle liste de plans ; inchangée si l'épisode est trop court pour ça."""
    if _env("STUDIO_APERCU", "1") == "0" or len(plans) < 5 or plans[0]["t1"] - plans[0]["t0"] < n * pas + 1.2:
        return plans
    vues, choix = {plans[0]["scene"]}, []
    dernier = len(plans) - 1
    for k in [dernier] + [int(round(dernier * r)) for r in (0.62, 0.38, 0.8, 0.5, 0.25)]:
        if 0 < k <= dernier and plans[k]["scene"] not in vues and len(choix) < n:
            vues.add(plans[k]["scene"])
            choix.append(plans[k])
    if len(choix) < 2:
        return plans
    choix = choix[1:] + choix[:1]  # l'image du suspens passe en dernier : c'est elle qui reste dans l'œil
    eclairs, t = [], plans[0]["t0"]
    for j, p in enumerate(choix):
        e = dict(p)
        e.pop("clip", None)
        e["info"] = dict(p.get("info") or {})
        e["info"]["suspens"] = False
        e.update({"t0": t, "t1": t + pas, "suspens": False, "eclair": True, "camera": "avant",
                  "transition": "aucune" if j == 0 else "glitch", "graine": int(p.get("graine", 0)) + 101 + j})
        eclairs.append(e)
        t += pas
    premier = dict(plans[0])
    premier.update({"t0": t, "transition": "zoom"})
    return eclairs + [premier] + list(plans[1:])


def instants_forts(mots, fort, ecart=1.0, depuis=1.6):
    """Les instants où la caméra donne un coup : chaque mot fort, à une seconde d'écart au moins."""
    chocs = []
    for m, t0, _ in mots:
        if fort(m) and t0 > depuis and (not chocs or t0 - chocs[-1] > ecart):
            chocs.append(t0)
    return chocs


# ----------------------------------------------------------------------------- bruitages
def _bruit_filtre(n, sr, bas, haut, rng):
    """Bruit blanc limité à la bande [bas, haut] Hz (par transformée de Fourier : court, donc rapide)."""
    import numpy as np
    if n <= 8:
        return np.zeros(max(0, n), dtype="float32")
    spectre = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1.0 / sr)
    spectre[(f < bas) | (f > haut)] = 0
    x = np.fft.irfft(spectre, n)
    return (x / (np.abs(x).max() + 1e-9)).astype("float32")


def _poser(piste, son, t, sr, gain):
    i = int(t * sr)
    if i < 0:
        son, i = son[-i:], 0
    son = son[:max(0, len(piste) - i)]
    if len(son):
        piste[i:i + len(son)] += son * gain


def bruitages(duree, sr, coupes=(), eclairs=(), chocs=(), t_suspens=None, fin_voix=None, t_carte=None, graine=0,
              recus=(), envoyes=(), touches=()):
    """La piste des bruitages (float32, même longueur que l'épisode), fabriquée ici :
    souffle à chaque coupe, claquement sur les images éclair, impact sur les mots forts, montée avant le suspens,
    battements de cœur pendant le suspens, coup grave à l'arrivée de la carte de fin."""
    import numpy as np
    rng = np.random.default_rng(1000 + int(graine))
    piste = np.zeros(int(duree * sr), dtype="float32")

    def temps(d):
        return np.arange(int(d * sr), dtype="float32") / sr

    # souffle : bruit qui gonfle puis retombe, centré sur la coupe
    t = temps(0.30)
    env_s = np.sin(np.pi * t / 0.30) ** 2
    for k, c in enumerate(coupes):
        aigu = 1400 + 500 * ((k * 7) % 3)
        _poser(piste, _bruit_filtre(len(t), sr, 500, aigu + 1800, rng) * env_s, c - 0.16, sr, 0.085)
    # claquement des images éclair : parasite très court
    t = temps(0.07)
    for c in eclairs:
        _poser(piste, _bruit_filtre(len(t), sr, 1800, 7000, rng) * np.exp(-t * 55), c, sr, 0.14)
    # impact : coup grave qui descend + claquement
    t = temps(0.55)
    coup = np.sin(2 * np.pi * (46 * t + 60 * (1 - np.exp(-t * 9)) / 9)) * np.exp(-t * 7.5)
    coup = (coup + 0.45 * np.sin(2 * np.pi * 2 * (46 * t + 60 * (1 - np.exp(-t * 9)) / 9)) * np.exp(-t * 11)).astype("float32")
    coup = coup + (0.28 * np.sin(2 * np.pi * 3 * (46 * t + 60 * (1 - np.exp(-t * 9)) / 9)) * np.exp(-t * 14)).astype("float32")
    clac = _bruit_filtre(len(t), sr, 700, 4200, rng) * np.exp(-t * 42)  # les harmoniques : un téléphone ne rend pas le grave
    for c in chocs:
        _poser(piste, coup + 0.30 * clac, c - 0.02, sr, 0.20)
    # montée : souffle et note qui grimpent pendant 1,6 s, coupés net au début du suspens
    if t_suspens is not None and t_suspens > 2.2:
        t = temps(1.6)
        p = t / 1.6
        monte = _bruit_filtre(len(t), sr, 900, 6500, rng) * p ** 2.2
        monte = monte + 0.5 * np.sin(2 * np.pi * (180 * t + 260 * t ** 2 / 1.6)) * p ** 2
        _poser(piste, monte.astype("float32"), t_suspens - 1.6, sr, 0.075)
    # cœur : deux coups sourds, au rythme du zoom du suspens (1,15 par seconde)
    if t_suspens is not None and fin_voix is not None and fin_voix > t_suspens:
        t = temps(0.24)
        bat = (np.sin(2 * np.pi * 62 * t) + 0.5 * np.sin(2 * np.pi * 124 * t) + 0.3 * np.sin(2 * np.pi * 186 * t)) * np.exp(-t * 17)
        tb = t_suspens + 0.25 / 1.15
        while tb < fin_voix + 0.25:
            _poser(piste, bat.astype("float32"), tb, sr, 0.20)
            _poser(piste, bat.astype("float32"), tb + 0.19, sr, 0.13)
            tb += 1.0 / 1.15
    # histoires par messages : deux notes brèves quand un message arrive, un petit souffle montant quand on en envoie un
    t = temps(0.30)
    note = (np.sin(2 * np.pi * 1175 * t) * np.exp(-t * 26)
            + np.where(t > 0.09, np.sin(2 * np.pi * 1568 * (t - 0.09)) * np.exp(-(t - 0.09) * 20), 0.0)).astype("float32")
    for c in recus:
        _poser(piste, note, c - 0.20, sr, 0.15)
    t = temps(0.12)
    envoi = (np.sin(2 * np.pi * (520 * t + 2600 * t ** 2)) * np.sin(np.pi * t / 0.12) ** 2).astype("float32")
    for c in envoyes:
        _poser(piste, envoi, c - 0.13, sr, 0.11)
    t = temps(0.03)  # frappe du clavier : un tic très court par mot tapé
    for k, c in enumerate(touches):
        _poser(piste, _bruit_filtre(len(t), sr, 1500 + 300 * (k % 3), 5200, rng) * np.exp(-t * 160), c, sr, 0.10)
    # coup final : grave long + souffle qui s'éteint
    if t_carte is not None:
        t = temps(1.9)
        final = (np.sin(2 * np.pi * (40 * t + 50 * (1 - np.exp(-t * 6)) / 6)) * np.exp(-t * 2.6)
                 + 0.4 * np.sin(2 * np.pi * 81 * t) * np.exp(-t * 4.0) + 0.22 * np.sin(2 * np.pi * 162 * t) * np.exp(-t * 5.0))
        final = final + 0.35 * _bruit_filtre(len(t), sr, 300, 3000, rng) * np.exp(-t * 5.5)
        _poser(piste, final.astype("float32"), t_carte - 0.02, sr, 0.30)
    return piste


def ajouter_bruitages(audio_wav, sortie, lire_wav, ecrire_wav, **quoi):
    """Mélange les bruitages à la piste (voix + nappe) et écrit `sortie`. Volume : STUDIO_BRUITAGES (1 par défaut, 0 = aucun).
    Retourne True si le fichier a été écrit."""
    import numpy as np
    volume = max(0.0, min(3.0, reglage("STUDIO_BRUITAGES", 1.0)))
    if volume <= 0:
        return False
    a, sr = lire_wav(audio_wav)
    fx = bruitages(len(a) / sr, sr, **quoi)
    n = min(len(a), len(fx))
    m = a[:n] + fx[:n] * volume
    crete = float(np.abs(m).max()) if n else 0.0
    if crete > 0.98:
        m = m * (0.98 / crete)
    ecrire_wav(sortie, m.astype("float32"), sr)
    return True


# ----------------------------------------------------------------------------- carte de fin
def choix_de_fin(question, donnes=None):
    """Les deux réponses proposées sur la carte de fin : celles de bible.json (« choix »), sinon « La rame ou la lanterne ? »
    → (LA RAME, LA LANTERNE), sinon OUI / NON pour une question fermée ; None pour une question ouverte."""
    if isinstance(donnes, (list, tuple)) and len(donnes) == 2 and all(str(x).strip() for x in donnes):
        return tuple(str(x).strip().upper() for x in donnes)
    q = str(question or "").strip()
    if not q.endswith("?"):
        return None
    corps = q.rstrip("? ").strip()
    m = re.match(r"^(.{2,24}?)\s+ou\s+(.{2,24})$", corps, flags=re.I)
    if m and "," not in corps:
        return m.group(1).strip().upper(), m.group(2).strip().upper()
    premier = _net(re.split(r"[\s'’-]", corps)[0]) if corps else ""
    if not premier or premier in INTERROGATIFS:
        return None
    return "OUI", "NON"


def mots_de_question(question):
    """Les mots de la question, en capitales ; un signe seul (« ? », « ! », « : ») reste collé au mot qui le précède :
    il ne part jamais seul à la ligne."""
    mots = []
    for m in str(question or "").upper().split():
        if mots and not any(c.isalnum() for c in m):
            mots[-1] += " " + m
        else:
            mots.append(m)
    return mots


def carte_de_fin(plein, d, carte, t, question, choix, numero, suivant, accent, sombre, rebond, doux, largeur, hauteur, maxi,
                 duree_restante, rdv="DEMAIN À 20 H"):
    """Dessine la carte de fin du mode viral : la question en grand, deux réponses à choisir, puis le rendez-vous."""
    cx = largeur / 2
    y = hauteur * 0.30
    # la question, en grand
    f_q = police(92)
    mots = mots_de_question(question)
    while True:
        lignes, cour = [], []
        for m in mots:
            if cour and f_q.getlength(" ".join(cour + [m])) > maxi:
                lignes.append(cour)
                cour = []
            cour.append(m)
        lignes.append(cour)
        if len(lignes) <= 2 or f_q.size <= 56:
            break
        f_q = police(f_q.size - 6)
    a_q = min(1.0, carte / 0.10)
    k_q = 0.8 + 0.2 * rebond(carte / 0.28)
    f_k = police(f_q.size * k_q)
    for n_l, li in enumerate(lignes):
        yl = y + (n_l - (len(lignes) - 1) / 2) * f_q.size * 1.16
        d.text((cx + 2, yl + 8), " ".join(li), font=f_k, fill=(0, 0, 0, int(150 * a_q)), anchor="mm", stroke_width=8,
               stroke_fill=(0, 0, 0, int(150 * a_q)))
        d.text((cx, yl), " ".join(li), font=f_k, fill=BLANC + (int(255 * a_q),), anchor="mm", stroke_width=8,
               stroke_fill=(0, 0, 0, int(255 * a_q)))
    y += len(lignes) * f_q.size * 0.58 + 120
    # les deux réponses : deux pastilles qui arrivent l'une après l'autre, puis battent à tour de rôle
    if choix:
        larg, haut, ecart = maxi - 60, 132, 34  # l'une sous l'autre : le texte reste gros, même pour une réponse longue
        f_c = police(66)
        while max(f_c.getlength(c) for c in choix) > larg - 190 and f_c.size > 30:
            f_c = police(f_c.size - 4)
        y += haut / 2 - 40
        for k, (texte, fond, lettre) in enumerate(((choix[0], JAUNE, "A"), (choix[1], BLANC, "B"))):
            c = carte - 0.35 - 0.22 * k
            if c <= 0:
                continue
            bat = 0.035 * max(0.0, math.sin(2 * math.pi * 0.9 * (carte - 0.9) + math.pi * k)) ** 4 if carte > 0.9 else 0.0
            e = (0.6 + 0.4 * rebond(c / 0.30)) * (1 + bat)
            xc, yk = cx, y + k * (haut + ecart)
            w2, h2 = larg * e / 2, haut * e / 2
            d.rounded_rectangle([xc - w2 + 4, yk - h2 + 10, xc + w2 + 4, yk + h2 + 10], radius=int(h2), fill=(0, 0, 0, 140))
            d.rounded_rectangle([xc - w2, yk - h2, xc + w2, yk + h2], radius=int(h2), fill=fond + (255,))
            r = h2 * 0.70
            xl = xc - w2 + h2
            d.ellipse([xl - r, yk - r, xl + r, yk + r], fill=(12, 12, 16, 255))
            d.text((xl, yk), lettre, font=police(56 * e), fill=fond + (255,), anchor="mm")
            d.text((xc + h2 * 0.45, yk), texte, font=police(f_c.size * e), fill=(12, 12, 16, 255), anchor="mm")
        c_ou = carte - 0.75
        if c_ou > 0:
            r, y_ou = 38 * rebond(c_ou / 0.25), y + (haut + ecart) / 2
            d.ellipse([cx - r, y_ou - r, cx + r, y_ou + r], fill=ROUGE + (255,), outline=(0, 0, 0, 255), width=5)
            d.text((cx, y_ou), "OU", font=police(28 * rebond(c_ou / 0.25)), fill=BLANC + (255,), anchor="mm")
        y += haut + ecart + haut / 2 + 72
    c4 = min(1.0, max(0.0, (carte - 1.0) / 0.35))
    if c4 > 0:
        appel = "ÉCRIS A OU B EN COMMENTAIRE" if choix else "RÉPONDS EN COMMENTAIRE"
        f_a = police(46)
        if f_a.getlength(appel) > maxi:
            f_a = police(int(46 * maxi / f_a.getlength(appel)))
        d.text((cx, y + 12 * (1 - c4)), appel, font=f_a, fill=JAUNE + (int(255 * c4),), anchor="mm", stroke_width=5,
               stroke_fill=(0, 0, 0, int(240 * c4)))
    y += 118
    # le rendez-vous : « LA SUITE DEMAIN À 20 H » et l'épisode suivant dans un cercle qui se remplit
    c5 = carte - 1.3
    if c5 > 0:
        a5 = min(1.0, c5 / 0.25)
        l1 = f"LA SUITE {rdv}" if suivant else "FIN DE LA SAISON"
        f_s = police(58)
        if f_s.getlength(l1) > maxi:
            f_s = police(int(58 * maxi / f_s.getlength(l1)))
        d.text((cx, y), l1, font=f_s, fill=tuple(accent) + (int(255 * a5),), anchor="mm", stroke_width=6,
               stroke_fill=(0, 0, 0, int(240 * a5)))
        if suivant:
            r = 84 * (0.5 + 0.5 * rebond(c5 / 0.35)) + 3 * math.sin(t * 6)
            yr = y + 150
            reste = max(0.0, min(1.0, c5 / max(0.4, duree_restante - 1.45)))
            d.ellipse([cx - r, yr - r, cx + r, yr + r], fill=(0, 0, 0, 160), outline=(255, 255, 255, 70), width=8)
            d.arc([cx - r, yr - r, cx + r, yr + r], -90, -90 + 360 * reste, fill=tuple(accent) + (255,), width=8)
            d.text((cx, yr - 40), "ÉPISODE", font=police(22), fill=(230, 230, 230, 255), anchor="mm")
            d.text((cx, yr + 14), str(numero + 1), font=police(76), fill=tuple(accent) + (255,), anchor="mm")
