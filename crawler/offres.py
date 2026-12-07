#!/usr/bin/env python3
"""Génère docs/offres/<slug>.html, docs/offres/index.html et docs/sitemap.xml (stdlib seule).
Lit docs/data/opportunities.json, docs/data/signals/revenue.json, docs/data/signals.json."""
import glob
import json
import os
import re
import unicodedata
from html import escape as e

VELYX_BASE = "https://velyx.org/"
SITE = "https://haynbroit-alt.github.io/Anth/"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
DATA = os.path.join(DOCS, "data")

CSS = """:root{--bg:#eef1f6;--panel:#fff;--panel2:#e6eaf2;--line:#cdd5e3;--ink:#141b2b;--mute:#5b6780;--blue:#2f63d4;--good:#1f8a55;--warn:#b4540a}
@media (prefers-color-scheme:dark){:root{--bg:#0b1019;--panel:#121a28;--panel2:#18223a;--line:#26324d;--ink:#e7ecf6;--mute:#8d9ab4;--blue:#78a6ff;--good:#4fd18f;--warn:#ff9a5c}}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 'IBM Plex Sans',system-ui,sans-serif}
nav{padding:10px 16px;border-bottom:1px solid var(--line);font-size:13px}
nav a,a{color:var(--blue)}
main{max-width:720px;margin:0 auto;padding:12px 16px 40px}
h1{font:700 22px 'Sora',system-ui,sans-serif;margin:12px 0}
h2{font-size:16px;margin:0 0 6px}
section,.note{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:10px 14px;margin:12px 0}
.note{background:var(--panel2);font-size:13px}
.badge{display:inline-block;font:600 11px ui-monospace,monospace;border:1px solid var(--warn);color:var(--warn);border-radius:4px;padding:1px 6px}
.badge.ok{border-color:var(--good);color:var(--good)}
.btn{display:inline-block;background:var(--blue);color:#fff;padding:8px 14px;border-radius:6px;text-decoration:none}
.mute{color:var(--mute);font-size:13px}
"""


def slug(tag):
    s = unicodedata.normalize("NFD", tag)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def load(path, default=None):
    try:
        with open(os.path.join(DATA, path), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def backtest_stats():
    b = (load("signals.json", {}) or {}).get("backtest", {})
    ds = b.get("dates", [])
    ns = sum(d.get("n_signal", 0) for d in ds)
    nc = sum(d.get("n_controle", 0) for d in ds)
    if not ns or not nc:
        return None
    hs = sum(d.get("hit_signal", 0) for d in ds)
    hc = sum(d.get("hit_controle", 0) for d in ds)
    return round(100 * hs / ns), round(100 * hc / nc), ns


def page(title, desc, path, body):
    url = SITE + path
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc, quote=True)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:title" content="{e(title, quote=True)}">
<meta property="og:description" content="{e(desc, quote=True)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{e(url)}">
<style>{CSS}</style>
</head>
<body>
<nav><a href="../index.html">← Accueil</a> · <a href="index.html">Index des offres</a></nav>
<main>
{body}
<p class="mute">Index non officiel, sans affiliation avec Anthropic.</p>
</main>
</body>
</html>
"""


def encaisse(revenue, tag):
    out = []
    for en in (revenue or {}).get("entries", []) or []:
        if en.get("piste") == tag and (en.get("encaissé_eur") or 0) > 0:
            out.append(en)
    return out


def offer_page(o, revenue, bt):
    tag = o["tag"]
    r = o.get("hypothèse_revenu", {}) or {}
    p = o.get("prouvé", {}) or {}
    cash = encaisse(revenue, tag)
    badge = '<span class="badge ok">RÉELLE</span>' if cash else '<span class="badge">HYPOTHÈSE</span>'
    obs = []
    if p.get("précoces"):
        obs.append("Signal précoce chez : " + ", ".join(e(x) for x in p["précoces"]) + ".")
    if p.get("confirmés"):
        obs.append("Signal confirmé chez : " + ", ".join(e(x) for x in p["confirmés"]) + ".")
    if p.get("communication_seule"):
        obs.append("Communication seule chez : " + ", ".join(e(x) for x in p["communication_seule"]) + ".")
    obs.append(f"{e(str(p.get('orgs_qui_en_parlent_au_moins_3_pct', 'n/d')))} organisations sur "
               f"{e(str(p.get('orgs_comparées', 'n/d')))} comparées en parlent sur leur site (au moins 3 % des pages).")
    obs.append(f"Invisibilité : {e(str(o.get('invisibilité', 'n/d')))} · score {e(str(o.get('score', 'n/d')))}.")
    obs_html = "".join(f"<p>{x}</p>" for x in obs)

    if r.get("acheteur"):
        sup = (f"<p><b>Acheteur :</b> {e(r['acheteur'])}</p><p><b>Offre :</b> {e(r.get('offre', ''))}</p>"
               f"<p><b>Prix de départ envisagé, jamais testé :</b> {e(str(r.get('prix_eur', 'n/d')))} € / {e(r.get('unité', ''))}</p>")
    else:
        sup = "<p>Aucune hypothèse commerciale détaillée.</p>"
    test = (f"<p><b>Test :</b> {e(r.get('test', 'n/d'))}</p><p><b>Succès :</b> {e(r.get('succès', 'n/d'))}</p>"
            f"<p><b>Échec :</b> {e(r.get('échec', 'n/d'))}</p>")
    if cash:
        total = sum(c.get("encaissé_eur", 0) for c in cash)
        enc = f"<p>{len(cash)} encaissement(s) enregistré(s), total {e(str(total))} €.</p>"
    else:
        enc = "<p>0 encaissement enregistré.</p>"
    if bt:
        x, y, n = bt
        nonpred = (f"<p>Ces signaux ne sont pas prédictifs : précision mesurée {x} % contre {y} % au hasard (n={n}). "
                   "Échantillon petit, dates qui se recouvrent.</p>")
    else:
        nonpred = "<p>Ces signaux ne sont pas prédictifs. Mesure indisponible.</p>"
    body = f"""<h1>{e(tag)} {badge}</h1>
<section id="observe"><h2>Ce qui est observé</h2>{obs_html}</section>
<section id="suppose"><h2>Ce qui est supposé</h2>{sup}</section>
<section id="test"><h2>Test à 21 jours</h2>{test}</section>
<section id="encaissement"><h2>Statut d'encaissement</h2>{enc}</section>
<section id="signaux"><h2>Signaux non prédictifs</h2>{nonpred}</section>
<p><a class="btn" href="{e(VELYX_BASE)}" rel="noopener">Découvrir cette offre sur Velyx</a></p>
<section id="paiement" data-slug="{e(slug(tag))}"><h2>Paiement</h2><p>Lien de paiement : non connecté</p></section>
"""
    cfg = load("offres_config.json", {}) or {}
    url = (cfg.get("paiement_url") or {}).get(slug(tag))
    if isinstance(url, str) and url.startswith("https://"):
        body = body.replace("<p>Lien de paiement : non connecté</p>",
                            f'<p><a href="{e(url, quote=True)}" rel="noopener">Lien de paiement</a></p>')
    desc = f"Offre à tester : {tag}. Hypothèse non validée, test à 21 jours, aucun encaissement garanti."
    return page(f"{tag} : hypothèse d'offre (Atlas des IA)", desc, f"offres/{slug(tag)}.html", body)


def main():
    opp = (load("opportunities.json", {}) or {}).get("opportunités", [])
    revenue = load("signals/revenue.json", {}) or {}
    bt = backtest_stats()
    outdir = os.path.join(DOCS, "offres")
    os.makedirs(outdir, exist_ok=True)
    items = []
    for o in opp:
        s = slug(o["tag"])
        with open(os.path.join(outdir, s + ".html"), "w", encoding="utf-8") as f:
            f.write(offer_page(o, revenue, bt))
        items.append(s)
    lis = "".join(f'<li><a href="{e(slug(o["tag"]))}.html">{e(o["tag"])}</a> '
                  f'<span class="badge">{"RÉELLE" if encaisse(revenue, o["tag"]) else "HYPOTHÈSE"}</span></li>' for o in opp)
    body = ("<h1>Index des offres</h1><div class=\"note\">Toutes ces offres sont des hypothèses à tester, "
            "sauf mention contraire (RÉELLE = encaissement enregistré).</div>"
            f"<ul>{lis}</ul>")
    with open(os.path.join(outdir, "index.html"), "w", encoding="utf-8") as f:
        f.write(page("Index des offres (Atlas des IA)", "Hypothèses d'offres à tester, avec test à 21 jours.",
                     "offres/index.html", body))
    urls = [SITE, SITE + "offres/index.html"] + [SITE + f"offres/{s}.html" for s in items]
    for p in sorted(glob.glob(os.path.join(DATA, "*", "llms.txt"))):
        urls.append(SITE + os.path.relpath(p, DOCS).replace(os.sep, "/"))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           + "".join(f"<url><loc>{e(u)}</loc></url>\n" for u in urls) + "</urlset>\n")
    with open(os.path.join(DOCS, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write(xml)
    print(f"offres: {len(items)} pages, index, sitemap ({len(urls)} URL)")


if __name__ == "__main__":
    main()
