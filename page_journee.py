#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""page_journee.py — page /journee du tableau de bord : le mode journee (virtuel) en direct, pour le telephone.

Lecture seule : lit journee/etat.json et journee/journal.jsonl, demande a Kraken le prix du moment des positions
ouvertes (lecture publique, un appel toutes les 8 secondes au plus), et n'ecrit rien. La page se recharge toutes les
10 secondes. Elle est derriere le jeton du tableau de bord, comme les autres pages.
"""
import html
import json
import time

import journee as jn

RECHARGE = 10
_cache = {"t": 0.0, "essai": 0.0, "cours": {}}


def _lecture(url, donnees=None, entetes=None, delai=20):
    return jn.transport_http(url, delai=5)        # la page ne doit pas rester bloquee si Kraken ne repond pas


def etat(transport=None, horloge=time.time):
    ch = jn.Chemins()
    e = jn.lire_json(ch.etat, None) or {}
    maintenant = horloge()
    if not e.get("positions"):
        _cache.update(t=0.0, essai=0.0, cours={})
    elif maintenant - _cache["essai"] > 8 or set(e["positions"]) - set(_cache["cours"]):
        _cache["essai"] = maintenant
        try:
            k = jn.Kraken(transport=transport or _lecture, dormir=lambda s: None, pause=0.0)
            _cache.update(t=maintenant, cours=jn.cours_positions(k, e))
        except Exception:
            pass                       # prix illisibles : on garde les derniers lus
    v = jn.vue_direct(ch, _cache["cours"], maintenant)
    v["prix_age"] = int(maintenant - _cache["t"]) if _cache["t"] else None
    return v


def json_etat(**kw):
    return json.dumps(etat(**kw), ensure_ascii=False, default=str, indent=1)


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
.barre{height:10px;background:#21262d;border-radius:5px;overflow:hidden;margin:10px 0 6px}
.barre i{display:block;height:100%;background:#3fb950;border-radius:5px}
.piste{position:relative;height:8px;border-radius:4px;margin:12px 0 6px;
 background:linear-gradient(90deg,#f85149 0,#30363d 33.3%,#30363d 66%,#3fb950 100%)}
.piste b{position:absolute;top:-4px;width:4px;height:16px;margin-left:-2px;background:#e6edf3;border-radius:2px}
.piste u{position:absolute;top:-2px;left:33.33%;width:1px;height:12px;background:#8b949e}
.nom{font-weight:600;font-size:17px}
.etat{border-radius:10px;padding:10px 12px;margin-bottom:10px;font-weight:600}
.etat.ok{background:#12301c;color:#3fb950}.etat.ko{background:#3d1418;color:#f85149}.etat.pause{background:#2d2a12;color:#d29922}
h2{font-size:13px;color:#8b949e;font-weight:600;text-transform:uppercase;letter-spacing:.5px;margin:18px 2px 8px}
.mvt{display:flex;gap:10px;padding:6px 0;border-bottom:1px solid #21262d;font-size:14px;font-variant-numeric:tabular-nums}
.mvt:last-child{border-bottom:0}.mvt span:first-child{color:#8b949e;flex:0 0 44px}
.pied{color:#8b949e;font-size:12px;margin-top:16px;text-align:center}
"""


def _signe(x):
    return "plus" if x > 0 else "moins" if x < 0 else "gris"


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
         "<meta name='apple-mobile-web-app-title' content='Journée'>",
         f"<title>Journée virtuelle</title><style>{CSS}</style></head><body><div class='page'>",
         f"<div class='haut'><a href='/?token={H(tok)}'>← Tableau de bord</a><span>{H(v['heure'])} Paris</span></div>",
         "<h1>Mode journée</h1><div class='virtuel'>Virtuel : capital fictif, vrais prix Kraken, aucun ordre réel.</div>"]
    if not v["installe"]:
        o.append("<div class='carte'>Aucun passage pour l'instant. Installer sur le VPS : <code>bash installer_journee.sh</code></div>")
        o.append("</div></body></html>")
        return "".join(o)
    if v["fini"] == "objectif":
        o.append("<div class='etat ok'>Objectif du jour atteint. Arrêté jusqu'à demain.</div>")
    elif v["fini"] == "perte":
        o.append("<div class='etat ko'>Limite de perte du jour atteinte. Plus d'achat jusqu'à demain.</div>")
    if v["arrete"]:
        o.append("<div class='etat pause'>Ouvertures arrêtées à la main.</div>")
    if v["age"] > 1800:
        o.append(f"<div class='etat ko'>Le bot n'est pas passé depuis {v['age'] / 3600:.1f} h.</div>")
    o.append("<div class='carte'><div class='petit'>Aujourd'hui</div>"
             f"<div class='grand {_signe(v['jour'])}'>{v['jour']:+.2f} €</div>"
             f"<div class='barre'><i style='width:{100.0 * v['avancement']:.1f}%'></i></div>"
             f"<div class='ligne petit'><span>{100.0 * v['avancement']:.0f} % de l'objectif</span>"
             f"<span>objectif {v['objectif']:+.0f} € · limite {v['limite']:+.0f} €</span></div>"
             f"<div class='ligne' style='margin-top:10px'><span class='gris'>Trades fermés</span><span class='{_signe(v['realise'])}'>{v['realise']:+.2f} €</span></div>"
             f"<div class='ligne'><span class='gris'>Positions en cours</span><span class='{_signe(v['latent'])}'>{v['latent']:+.2f} €</span></div>"
             f"<div class='ligne'><span class='gris'>Achats du jour</span><span>{v['achats']}</span></div>"
             f"<div class='ligne'><span class='gris'>Capital fictif</span><span>{v['capital']:.2f} € "
             f"<span class='{_signe(v['capital'] - v['depart'])}'>({v['capital'] - v['depart']:+.2f})</span></span></div></div>")
    o.append(f"<h2>Positions ouvertes ({len(v['positions'])})</h2>")
    for x in v["positions"]:
        if not x.get("prix"):
            o.append(f"<div class='carte'><div class='ligne'><span class='nom'>{H(x['nom'])}</span><span class='gris'>prix illisible</span></div></div>")
            continue
        o.append("<div class='carte'>"
                 f"<div class='ligne'><span class='nom'>{H(x['nom'])}</span><span class='nom {_signe(x['gain'])}'>{x['gain']:+.2f} €</span></div>"
                 f"<div class='ligne petit'><span>achetée {x['achat']:g} à {H(x['depuis'])} · {x['mise']:.0f} €</span>"
                 f"<span class='{_signe(x['variation'])}'>{x['variation']:+.2f} %</span></div>"
                 f"<div class='piste'><u></u><b style='left:{100.0 * x['place']:.1f}%'></b></div>"
                 f"<div class='ligne petit'><span>stop à {x['vers_stop']:+.1f} %</span><span>prix {x['prix']:g}</span>"
                 f"<span>objectif à {x['vers_objectif']:+.1f} %</span></div></div>")
    if not v["positions"]:
        o.append("<div class='carte gris'>Aucune position ouverte.</div>")
    if v["mouvements"]:
        o.append("<h2>Derniers mouvements</h2><div class='carte'>")
        for m in reversed(v["mouvements"]):
            classe = _signe(m["gain"]) if "gain" in m else ""
            o.append(f"<div class='mvt'><span>{H(m['heure'])}</span><span class='{classe}'>{H(m['texte'])} {'€' if 'gain' in m else ''}</span></div>")
        o.append("</div>")
    if v["jours"]:
        o.append("<h2>Jours précédents</h2><div class='carte'>")
        for j in reversed(v["jours"]):
            o.append(f"<div class='mvt'><span>{H(j['jour'])}</span><span class='{_signe(j['gain'])}'>{j['gain']:+.2f} €</span>"
                     f"<span class='gris'>{j['achats']} achat(s){' · objectif atteint' if j['objectif'] else ''}</span></div>")
        o.append("</div>")
    age_prix = f"prix lus il y a {v['prix_age']} s" if v.get("prix_age") is not None else "aucun prix à lire"
    o.append(f"<div class='pied'>{H(v['rythme'])}<br>Dernier passage du bot il y a {int(v['age'] // 60)} min · {age_prix}"
             f"<br>La page se recharge toutes les {RECHARGE} secondes. Frais payés : {v['frais']:.2f} €.</div>")
    o.append("</div></body></html>")
    return "".join(o)
