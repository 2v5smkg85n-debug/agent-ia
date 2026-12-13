#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""page_banc.py — page /banc du tableau de bord : le banc d'entrainement et les agents, en direct, pour le telephone.

Lecture seule : lit le carnet du banc (banc_essai_etat.json, banc_essai_eval.jsonl) et quatre fichiers des agents
(agents_mille_etat : verdicts, reunion generale, passage du service, compte rendu). Aucun appel de prix : le prix
montre pour chaque position est le dernier que le bot a lu. La page se recharge toutes les 20 secondes. Elle est
derriere le jeton du tableau de bord, comme les autres pages.

  python3 page_banc.py lien     envoie l'adresse de la page sur Telegram (elle contient le jeton : jamais affichee ici)
"""
import html
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import banc_essai as B

RECHARGE = 20
DOSSIER = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.join(DOSSIER, "agents_mille_etat")
NOMS_SORTIE = {"sl": "stop", "tp": "objectif", "temps": "durée"}
NOMS_GENRE = {"temoin": "témoin", "signal": "signal"}
AVIS = {"gagne, marge comprise": "gagne, marge comprise", "perd, marge comprise": "perd, marge comprise",
        "ne se distingue pas de zero": "ne se distingue pas de zéro"}
_memoire = {"t": 0.0, "v": None}


def _paris(ts, fmt="%H:%M"):
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(float(ts), ZoneInfo("Europe/Paris")).strftime(fmt)
    except Exception:
        return (datetime.fromtimestamp(float(ts), timezone.utc) + timedelta(hours=1)).strftime(fmt)


def _json(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _utc(texte):
    """« 2026-12-13 19:53 » (UTC, ecrit par les agents) -> heure de Paris lisible, ou le texte tel quel."""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return _paris(datetime.strptime(str(texte)[:19], fmt).replace(tzinfo=timezone.utc).timestamp(), "%d/%m à %H:%M")
        except Exception:
            continue
    return str(texte or "?")


def _duree(s):
    s = max(0, int(s))
    if s < 90:
        return f"{s} s"
    if s < 5400:
        return f"{s // 60} min"
    if s < 172800:
        return f"{s / 3600:.1f} h".replace(".", ",")
    return f"{s // 86400} j"


def _avis(st):
    if st["bas"] is None:
        return f"trop tôt ({st['jours']} jour{'s' if st['jours'] > 1 else ''} sur {B.JOURS_MIN})"
    a = B._avis(st)
    return AVIS.get(a, a)


def _agents():
    """Ou en sont les agents, d'apres leurs fichiers. {} s'ils ne sont pas poses."""
    v = _json(os.path.join(AGENTS, "verdicts.json"))
    if not isinstance(v, dict) or not isinstance(v.get("verdicts"), dict):
        return {}
    c = {"oui": 0, "non": 0, "pas assez de preuves": 0}
    for x in v["verdicts"].values():
        try:
            c[x["verdict"]] = c.get(x["verdict"], 0) + 1
        except Exception:
            continue
    g = _json(os.path.join(AGENTS, "generale.json")) or {}
    b = _json(os.path.join(AGENTS, "boucle.json")) or {}
    rapport = ""
    try:
        with open(os.path.join(AGENTS, "rapport.txt"), encoding="utf-8") as f:
            rapport = f.read()[:60000]
    except Exception:
        pass
    section = ""
    if "BANC D'ENTRAÎNEMENT DU BOT" in rapport:
        section = rapport.split("BANC D'ENTRAÎNEMENT DU BOT", 1)[1].split("\n\n", 1)[0].strip()
        section = section.split("\n", 1)[1] if "\n" in section else ""
    return {"tour": _utc(v.get("date")), "duree_s": float(v.get("duree_s") or 0), "n": len(v["verdicts"]), "oui": c["oui"],
            "non": c["non"], "pas_assez": c["pas assez de preuves"], "generale": _utc(g.get("date")) if g.get("date") else None,
            "passage": _utc(b.get("date")) if b.get("date") else None, "rapport": rapport, "section": section}


def etat(horloge=time.time):
    """Tout ce que la page montre, en un dict (aussi servi par /api/banc)."""
    now = horloge()
    if _memoire["v"] is not None and 0 <= now - _memoire["t"] < 8:
        return _memoire["v"]                    # plusieurs telephones ou rechargements rapproches : un seul calcul
    d = B._charger()
    b = B.bilan(now)
    ouvertes = []
    for p in d["ouvertes"]:
        try:
            var = (float(p["vu"]) / float(p["prix"]) - 1.0) * 100.0 if p.get("vu") else None
            ouvertes.append({"heure": _paris(p["ts"]), "ts": p["ts"], "genre": p.get("genre"), "strategie": p.get("strategie"),
                             "sym": str(p.get("sym") or "").replace("USDT", ""), "var": var, "sl": float(p["sl_pct"]),
                             "tp": p.get("tp_pct"), "jours": float(p["heures"]) / 24 if p.get("heures") else None})
        except Exception:
            continue
    suivies = [x["var"] for x in ouvertes if x["var"] is not None]
    soldees = []
    for e in B.lire_eval(40)[::-1]:
        if e.get("net_papier") is None:
            continue
        soldees.append({"heure": _paris(e.get("ts_fin") or 0), "genre": e.get("genre"), "strategie": e.get("strategie"),
                        "sym": str(e.get("sym") or "").replace("USDT", ""), "sortie": NOMS_SORTIE.get(e.get("sortie"), e.get("sortie")),
                        "net": float(e["net_papier"]), "duree": _duree(float(e.get("ts_fin") or 0) - float(e.get("ts") or 0))})
        if len(soldees) >= 15:
            break
    passage = float(d.get("passage") or 0)
    v = {"heure": _paris(now, "%H:%M:%S"), "installe": bool(d.get("total_ouvertes") or d["ouvertes"] or b["fermees"]),
         "actif": B.actif(), "intervalle_min": B.intervalle_s() / 60.0, "heures": B.heures(),
         "ouvertes": b["ouvertes"], "total": b["total_ouvertes"], "fermees": b["fermees"] - b["sans_prix"], "h24": b["h24"],
         "sans_prix": b["sans_prix"], "depuis_passage": now - passage if passage else None,
         "depuis_ouverture": now - b["dernier"] if b["dernier"] else None,
         "avant_prochaine": float(d.get("prochaine") or 0) - now if d.get("prochaine") else None,
         "en_gain": sum(1 for x in suivies if x > 0), "en_perte": sum(1 for x in suivies if x < 0),
         "var_moyenne": sum(suivies) / len(suivies) if suivies else None,
         "genres": b["genres"], "strategies": {k: s for k, s in b["strategies"].items() if k != "temoin"},
         "comparaison": b["comparaison"], "positions": sorted(ouvertes, key=lambda x: -x["ts"])[:12], "soldees": soldees,
         "agents": _agents()}
    _memoire.update(t=now, v=v)
    return v


def json_etat(**kw):
    v = dict(etat(**kw))
    v["agents"] = {k: x for k, x in v["agents"].items() if k != "rapport"}
    return json.dumps(v, ensure_ascii=False, default=str, indent=1)


CSS = """
*{box-sizing:border-box}
body{margin:0;background:#0d1117;color:#e6edf3;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
 font-size:16px;line-height:1.35;-webkit-text-size-adjust:100%}
.page{max-width:560px;margin:0 auto;padding:14px 14px 40px}
.haut{display:flex;justify-content:space-between;align-items:baseline;color:#8b949e;font-size:13px}
.haut a{color:#58a6ff;text-decoration:none}
h1{font-size:17px;margin:10px 0 2px;font-weight:600}
.virtuel{color:#8b949e;font-size:13px;margin-bottom:12px}
.carte{background:#161b22;border:1px solid #30363d;border-radius:12px;padding:14px;margin-bottom:10px}
.grand{font-size:38px;font-weight:700;letter-spacing:-0.5px;font-variant-numeric:tabular-nums}
.plus{color:#3fb950}.moins{color:#f85149}.gris{color:#8b949e}
.ligne{display:flex;justify-content:space-between;gap:10px;font-variant-numeric:tabular-nums}
.petit{font-size:13px;color:#8b949e}
.nom{font-weight:600}
.etat{border-radius:10px;padding:10px 12px;margin-bottom:10px;font-weight:600}
.etat.ok{background:#12301c;color:#3fb950}.etat.ko{background:#3d1418;color:#f85149}.etat.pause{background:#2d2a12;color:#d29922}
h2{font-size:13px;color:#8b949e;font-weight:600;text-transform:uppercase;letter-spacing:.5px;margin:18px 2px 8px}
.bloc{padding:8px 0;border-bottom:1px solid #21262d}.bloc:last-child{border-bottom:0;padding-bottom:0}.bloc:first-child{padding-top:0}
.mvt{display:flex;gap:8px;padding:7px 0;border-bottom:1px solid #21262d;font-size:14px;font-variant-numeric:tabular-nums;align-items:baseline}
.mvt:last-child{border-bottom:0}.mvt .h{color:#8b949e;flex:0 0 42px}.mvt .c{flex:0 0 58px;font-weight:600}
.mvt .s{flex:1 1 auto;color:#8b949e;min-width:0;overflow-wrap:anywhere}.mvt .r{flex:0 0 auto;text-align:right}
details{margin-top:10px}summary{color:#58a6ff;font-size:14px;cursor:pointer}
pre{white-space:pre-wrap;word-break:break-word;font-size:12px;line-height:1.4;color:#c9d1d9;margin:10px 0 0;font-family:ui-monospace,Menlo,monospace}
.pied{color:#8b949e;font-size:12px;margin-top:16px;text-align:center}
"""


def _signe(x):
    return "gris" if x is None else "plus" if x > 0 else "moins" if x < 0 else "gris"


def _pct(x, d=2):
    return "—" if x is None else f"{x:+.{d}f} %".replace(".", ",").replace("-", "−")


def _bloc(H, nom, st):
    return ("<div class='bloc'>"
            f"<div class='ligne'><span class='nom'>{H(nom)}</span><span class='nom {_signe(st['net_papier'])}'>{_pct(st['net_papier'])}</span></div>"
            f"<div class='ligne petit'><span>{st['n']} cas sur {st['jours']} j · {st['gagnants']:.0f} % gagnants</span>"
            f"<span>frais Kraken : {_pct(st['net_kraken'])}</span></div>"
            f"<div class='petit'>{H(_avis(st))}</div></div>")


def build_page(**kw):
    H = html.escape
    v = etat(**kw)
    tok = ""
    try:
        import dashboard_premium
        tok = dashboard_premium.TOKEN
    except Exception:
        pass
    o = ["<!doctype html><html lang='fr'><head><meta charset='utf-8'>",
         "<meta name='viewport' content='width=device-width, initial-scale=1, viewport-fit=cover'>",
         f"<meta http-equiv='refresh' content='{RECHARGE}'>",
         "<meta name='apple-mobile-web-app-capable' content='yes'>",
         "<meta name='apple-mobile-web-app-status-bar-style' content='black-translucent'>",
         "<meta name='apple-mobile-web-app-title' content='Banc'>",
         f"<title>Banc d'entraînement</title><style>{CSS}</style></head><body><div class='page'>",
         f"<div class='haut'><a href='/?token={H(tok)}'>← Tableau de bord</a><span>{H(v['heure'])} Paris</span></div>",
         "<h1>Banc d'entraînement</h1><div class='virtuel'>Virtuel : sans argent, hors portefeuille, aucun ordre.</div>"]
    if not v["installe"]:
        o.append("<div class='carte'>Le banc n'a encore ouvert aucune position. Après l'installation, la première arrive au cycle suivant du bot.</div>")
    elif not v["actif"]:
        o.append("<div class='etat pause'>Banc coupé (BANC=0). Les positions ouvertes ne sont plus suivies.</div>")
    elif v["depuis_passage"] is not None and v["depuis_passage"] > 600:
        o.append(f"<div class='etat ko'>Le bot n'est pas passé au banc depuis {_duree(v['depuis_passage'])}.</div>")
    else:
        o.append(f"<div class='etat ok'>En marche : une position toutes les {v['intervalle_min']:g} minutes.</div>")
    if v["installe"]:
        prochaine = "—" if v["avant_prochaine"] is None else ("au prochain cycle du bot" if v["avant_prochaine"] <= 0 else "dans " + _duree(v["avant_prochaine"]))
        o.append("<div class='carte'><div class='petit'>Positions ouvertes depuis le début</div>"
                 f"<div class='grand'>{v['total']}</div>"
                 f"<div class='ligne' style='margin-top:8px'><span class='gris'>Ouvertes en ce moment</span><span>{v['ouvertes']}</span></div>"
                 f"<div class='ligne'><span class='gris'>Soldées en 24 h</span><span>{v['h24']}</span></div>"
                 f"<div class='ligne'><span class='gris'>Soldées gardées</span><span>{v['fermees']}</span></div>"
                 f"<div class='ligne'><span class='gris'>Dernière ouverture</span><span>{'—' if v['depuis_ouverture'] is None else 'il y a ' + _duree(v['depuis_ouverture'])}</span></div>"
                 f"<div class='ligne'><span class='gris'>Prochaine</span><span>{H(prochaine)}</span></div></div>")
        o.append("<h2>Résultats des positions soldées</h2>")
        if not v["fermees"]:
            o.append("<div class='carte gris'>Aucune position soldée pour l'instant. Les premières arrivent quand un stop, un objectif "
                     f"ou la durée de {v['heures']:g} h est atteint.</div>")
        else:
            o.append("<div class='carte'>")
            if "temoin" in v["genres"]:
                o.append(_bloc(H, "Témoin (achat sans raison)", v["genres"]["temoin"]))
            if "signal" in v["genres"]:
                o.append(_bloc(H, "Signaux bruts (avant filtres)", v["genres"]["signal"]))
            for nom, st in sorted(v["strategies"].items(), key=lambda x: -x[1]["n"])[:6]:
                o.append(_bloc(H, "· " + nom, st))
            o.append("</div>")
            c = v["comparaison"]
            if c:
                avis = c["avis"].replace("temoin", "témoin").replace("trop tot", "trop tôt")
                o.append(f"<div class='carte'><div class='ligne'><span class='nom'>Signaux contre témoin</span>"
                         f"<span class='nom {_signe(c['ecart'])}'>{_pct(c['ecart'])}</span></div>"
                         f"<div class='petit'>Écart moyen par position sur {c['jours']} jour{'s' if c['jours'] > 1 else ''} communs. {H(avis[:1].upper() + avis[1:])}.</div></div>")
            o.append("<div class='petit' style='margin:0 2px'>Résultat moyen par position, frais du bot à blanc déduits (0,2 %). "
                     "La marge est calculée par jour : il faut des jours, pas des minutes.</div>")
        o.append(f"<h2>Positions ouvertes ({v['ouvertes']})</h2>")
        if v["positions"]:
            o.append("<div class='carte'>")
            if v["var_moyenne"] is not None:
                o.append(f"<div class='ligne petit' style='padding-bottom:8px;border-bottom:1px solid #21262d'><span>{v['en_gain']} en hausse · {v['en_perte']} en baisse</span>"
                         f"<span>moyenne <span class='{_signe(v['var_moyenne'])}'>{_pct(v['var_moyenne'])}</span></span></div>")
            for x in v["positions"]:
                quoi = NOMS_GENRE.get(x["genre"], str(x["genre"])) if x["genre"] == "temoin" else str(x["strategie"])
                borne = f"stop −{x['sl']:g} %" + (f" · {x['jours']:g} j" if x["jours"] else "")
                o.append(f"<div class='mvt'><span class='h'>{H(x['heure'])}</span><span class='c'>{H(x['sym'])}</span>"
                         f"<span class='s'>{H(quoi)} · {H(borne.replace('.', ','))}</span>"
                         f"<span class='r {_signe(x['var'])}'>{_pct(x['var'])}</span></div>")
            o.append("</div>")
            if v["ouvertes"] > len(v["positions"]):
                o.append(f"<div class='petit' style='margin:0 2px'>Les {len(v['positions'])} dernières sur {v['ouvertes']}. Variation depuis l'ouverture, au dernier prix lu par le bot.</div>")
        else:
            o.append("<div class='carte gris'>Aucune position ouverte.</div>")
        if v["soldees"]:
            o.append("<h2>Dernières positions soldées</h2><div class='carte'>")
            for x in v["soldees"]:
                quoi = "témoin" if x["genre"] == "temoin" else str(x["strategie"])
                o.append(f"<div class='mvt'><span class='h'>{H(x['heure'])}</span><span class='c'>{H(x['sym'])}</span>"
                         f"<span class='s'>{H(quoi)} · {H(str(x['sortie']))} · {H(x['duree'])}</span>"
                         f"<span class='r {_signe(x['net'])}'>{_pct(x['net'])}</span></div>")
            o.append("</div>")
    a = v["agents"]
    o.append("<h2>Les 1000 agents</h2>")
    if not a:
        o.append("<div class='carte gris'>Les agents n'ont pas encore fait de tour sur ce serveur.</div>")
    else:
        o.append("<div class='carte'>"
                 f"<div class='ligne'><span class='gris'>Dernier tour</span><span>{H(a['tour'])} · {_duree(a['duree_s'])}</span></div>"
                 f"<div class='ligne'><span class='gris'>Oui</span><span class='plus'>{a['oui']}</span></div>"
                 f"<div class='ligne'><span class='gris'>Non</span><span>{a['non']}</span></div>"
                 f"<div class='ligne'><span class='gris'>Pas assez de preuves</span><span>{a['pas_assez']}</span></div>"
                 f"<div class='ligne'><span class='gris'>Réunion générale</span><span>{H(a['generale'] or 'pas encore tenue')}</span></div>"
                 + (f"<div class='ligne'><span class='gris'>Dernier passage du service</span><span>{H(a['passage'])}</span></div>" if a["passage"] else ""))
        if a["section"]:
            o.append(f"<details open><summary>Ce que les agents disent du banc</summary><pre>{H(a['section'])}</pre></details>")
        else:
            o.append("<div class='petit' style='margin-top:8px'>Les agents jugent le banc dans leur compte rendu, écrit une fois par jour après la réunion générale.</div>")
        if a["rapport"]:
            o.append(f"<details><summary>Lire leur compte rendu complet</summary><pre>{H(a['rapport'])}</pre></details>")
        o.append("</div>")
    passage = "—" if v["depuis_passage"] is None else "il y a " + _duree(v["depuis_passage"])
    o.append(f"<div class='pied'>Dernier passage du bot au banc : {passage}.<br>La page se recharge toutes les {RECHARGE} secondes."
             "<br>Ces chiffres décrivent des positions virtuelles. Ils ne promettent aucun gain.</div>")
    o.append("</div></body></html>")
    return "".join(o).replace(" %", "\u00a0%")      # un chiffre et son signe % ne se separent pas a la ligne


# ------------------------------------------------------------------ lien sur Telegram
def _env():
    env = {}
    try:
        with open(os.path.join(DOSSIER, ".env"), encoding="utf-8") as f:
            for ligne in f:
                if "=" in ligne and not ligne.lstrip().startswith("#"):
                    a, b = ligne.strip().split("=", 1)
                    env[a.strip()] = b.strip().strip('"').strip("'")
    except Exception:
        pass
    return env


def _repond(url, delai=8):
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "agent-ia-banc/1"}), timeout=delai) as r:
        return json.loads(r.read().decode("utf-8"))


def _telegram(texte):
    import telegram_alerte
    return bool(telegram_alerte.envoyer(texte))


def cmd_lien(repond=_repond, alerter=_telegram, ecrire=print, adresse=None, dormir=time.sleep, env=None):
    """Envoie sur Telegram l'adresse de la page /banc (elle contient le jeton du tableau de bord : jamais affichee ici)."""
    import urllib.parse
    env = _env() if env is None else env
    port = env.get("DASHBOARD_PORT", "8765")
    jeton = env.get("DASHBOARD_TOKEN", "changeme")
    erreur = None
    for _ in range(6):                        # le tableau de bord met quelques secondes a repondre apres une relance
        try:
            repond(f"http://127.0.0.1:{port}/api/banc?token={urllib.parse.quote(jeton)}")
            erreur = None
            break
        except Exception as e:
            erreur = e
            dormir(3)
    if erreur is not None:
        ecrire(f"La page du banc ne répond pas sur le port {port} ({type(erreur).__name__}).")
        ecrire("Relancer le tableau de bord puis refaire : python3 page_banc.py lien")
        return 1
    adresse = adresse or env.get("DASHBOARD_HOTE")
    if not adresse:
        try:
            import socket
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
                so.connect(("1.1.1.1", 80))          # aucun paquet envoye : sert a lire l'adresse de la machine
                adresse = so.getsockname()[0]
        except Exception:
            adresse = "ADRESSE-DU-VPS"
    lien = f"http://{adresse}:{port}/banc?token={urllib.parse.quote(jeton)}"
    envoye = False
    try:
        envoye = alerter("Le banc d'entraînement et les agents en direct (à ouvrir dans Safari, puis « Sur l'écran d'accueil » "
                         "pour le garder) :\n" + lien)
    except Exception as e:
        ecrire(f"Telegram n'a pas pris le message ({type(e).__name__}).")
    try:
        import ipaddress
        if ipaddress.ip_address(adresse).is_private:
            ecrire(f"Attention : {adresse} est une adresse interne au serveur. Si la page ne s'ouvre pas sur le téléphone, mettre "
                   "l'adresse publique du VPS (celle de Termius) dans .env : DASHBOARD_HOTE=…, puis refaire : python3 page_banc.py lien")
    except Exception:
        pass
    if envoye:
        ecrire("Lien envoyé sur Telegram : ouvre-le depuis ton téléphone. Il contient le jeton du tableau de bord : ne le partage pas.")
        return 0
    ecrire(f"Telegram n'est pas réglé. L'adresse est http://{adresse}:{port}/banc?token=JETON, où JETON est la valeur de "
           "DASHBOARD_TOKEN dans le fichier .env.")
    return 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["lien"]:
        sys.exit(cmd_lien())
    print(json_etat())
