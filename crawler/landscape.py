#!/usr/bin/env python3
"""Analyse comparée des organisations (docs/data/landscape.json).

Tout est CALCULÉ à partir des données collectées ; rien n'est deviné.
  - technologies communes : thèmes présents chez la majorité des organisations ;
  - délaissés            : thèmes dont la part de publication s'effondre ;
  - tendances            : thèmes dont la part de publication monte ;
  - stratégies           : thèmes sur-représentés chez chacune vs les autres ;
  - opportunités         : écarts (thème qui monte mais peu couvert) = HYPOTHÈSES.

Garde-fou : la date utilisée est le "lastmod" des sitemaps. Si une organisation
n'en publie pas, ou si presque toutes ses pages ont la même date (déploiement),
ses tendances sont déclarées INCONNUES au lieu d'être inventées.

Usage : python3 crawler/landscape.py
"""
import datetime as dt, json, math, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "docs", "data")
sys.path.insert(0, HERE)
import atlas  # noqa: E402

TODAY = dt.date.today()
TECH = ["raisonnement", "multimodal", "open-source", "code", "recherche-web", "mémoire-contexte",
        "robotique", "entraînement", "infra-calcul", "prix-quotas", "évaluation", "agents", "mcp", "api",
        "sécurité-ia", "interprétabilité", "cybersécurité", "science", "éducation", "entreprise",
        "modèles", "produit", "politique", "économie"]
GROUPS = {
    "Recherche": ["interprétabilité", "sécurité-ia", "science", "évaluation", "entraînement", "raisonnement"],
    "Développeurs": ["api", "code", "agents", "mcp", "prix-quotas", "mémoire-contexte"],
    "Entreprise": ["entreprise", "économie"],
    "Grand public": ["produit", "multimodal", "recherche-web"],
    "Ouvert": ["open-source"],
    "Cadre & confiance": ["politique", "cybersécurité", "juridique"],
}
# Pistes de marché associées à un thème : HYPOTHÈSES éditoriales, jamais des faits.
ANGLE = {
    "robotique": "couche logicielle et intégration pour robots généralistes (PME industrielles, logistique)",
    "mémoire-contexte": "mémoire persistante d'agent et gestion de contexte (support, juridique, santé)",
    "évaluation": "évaluation indépendante et certification de modèles/agents pour acheteurs réglementés",
    "interprétabilité": "audit et explicabilité de modèles pour banques, assurances, santé",
    "cybersécurité": "sécurité des agents (injection, permissions, traçabilité) et tests d'intrusion assistés",
    "infra-calcul": "optimisation du coût d'inférence, routage entre modèles, calcul local/souverain",
    "multimodal": "voix et vidéo temps réel pour service client et formation en langues peu servies",
    "open-source": "déploiement de modèles ouverts sur site pour données sensibles, avec support",
    "entraînement": "adaptation sur données propriétaires (fine-tuning/distillation) clé en main par secteur",
    "prix-quotas": "outils de maîtrise des coûts IA (budgets, alertes, FinOps des tokens)",
    "recherche-web": "recherche et veille sourcées sur corpus privés (RAG) pour métiers à fort volume documentaire",
    "agents": "agents métier supervisés (comptabilité, achats, conformité) avec validation humaine",
    "mcp": "connecteurs et passerelles sécurisées vers les outils d'entreprise",
    "code": "modernisation de code legacy et revue/test automatisés",
    "éducation": "tuteurs et parcours de formation continue sur l'IA par métier",
    "science": "assistants de recherche pour laboratoires et biotechs",
    "politique": "conformité réglementaire IA (AI Act) outillée pour PME",
    "économie": "mesure de la productivité réelle et du ROI de l'IA en entreprise",
}


def parse_date(s):
    try:
        return dt.date.fromisoformat(s[:10])
    except Exception:
        return None


def half(d):
    return "%d-H%d" % (d.year, 1 if d.month <= 6 else 2)


def halves(first_year=2023):
    out, y, h = [], first_year, 1
    while (y, h) <= (TODAY.year, 1 if TODAY.month <= 6 else 2):
        out.append("%d-H%d" % (y, h))
        y, h = (y + 1, 1) if h == 2 else (y, 2)
    return out


def load_orgs():
    orgs = {}
    pdir = os.path.join(HERE, "profiles")
    for f in sorted(os.listdir(pdir)):
        pid = f[:-5]
        path = os.path.join(DATA, pid, "atlas.json")
        if not (f.endswith(".json") and os.path.exists(path)):
            continue
        name = json.load(open(os.path.join(pdir, f), encoding="utf-8"))["name"]
        items = json.load(open(path, encoding="utf-8"))["items"]
        en = [i for i in items.values() if i["l"] == "en" and not i.get("gone") and i["k"] != "externe"]
        orgs[pid] = {"name": name, "items": en, "all": len(items)}
    return orgs


def main():
    orgs = load_orgs()
    H = halves()
    cut_recent = TODAY - dt.timedelta(days=365)
    cut_prior = TODAY - dt.timedelta(days=730)
    out = {"generated": TODAY.isoformat(), "halves": H, "tech": TECH, "orgs": [], "matrix": {}, "timeline": {},
           "common": [], "stale": [], "rising": [], "strategy": [], "opportunities": [], "caveats": []}
    stat = {}
    for pid, o in orgs.items():
        its = o["items"]
        n = len(its)
        dated = [(parse_date(i.get("d", "")), i) for i in its]
        dated = [(d, i) for d, i in dated if d]
        top = 0
        if dated:
            from collections import Counter
            top = Counter(d for d, _ in dated).most_common(1)[0][1] / len(dated)
        cov = len(dated) / n if n else 0
        ok = top < .5 and len(dated) >= 150
        why = "" if ok else ("plus de la moitié des pages ont la même date (date de déploiement, pas de publication)"
                             if top >= .5 else "moins de 150 pages datées")
        partial = ok and cov < .5
        cnt = {t: 0 for t in atlas_tags()}
        for i in its:
            for t in i.get("g", []):
                if t in cnt:
                    cnt[t] += 1
        stat[pid] = {"n": n, "ok": ok, "dated": dated, "cnt": cnt}
        out["orgs"].append({"id": pid, "name": o["name"], "pages_en": n, "pages_all": o["all"],
                            "dated_share": round(cov, 2), "dates_fiables": ok, "pourquoi": why,
                            "partiel": partial})
        out["matrix"][pid] = {t: cnt[t] for t in TECH}
        # chronologie par thème (si dates fiables)
        if ok:
            tl = {t: {h: 0 for h in H} for t in TECH}
            tot = {h: 0 for h in H}
            for d, i in dated:
                h = half(d)
                if h in tot:
                    tot[h] += 1
                    for t in i.get("g", []):
                        if t in tl:
                            tl[t][h] += 1
            out["timeline"][pid] = {"total": tot, "tags": tl}
        else:
            out["caveats"].append(f"{o['name']} : tendances INCONNUES, {why}.")
        if partial:
            out["caveats"].append(f"{o['name']} : tendances calculées sur les seules pages datées ({round(100*cov)} %), surtout des articles ; les pages de documentation n'en ont pas.")

    # ---- technologies communes
    names = {k: v["name"] for k, v in orgs.items()}
    big = [p for p in stat if stat[p]["n"] >= 80]
    need = math.ceil(.6 * len(big))
    for t in TECH:
        have = [p for p in big if stat[p]["cnt"][t] >= 8 and stat[p]["cnt"][t] / stat[p]["n"] >= .01]
        if len(have) >= need:
            out["common"].append({"tag": t, "orgs": [names[p] for p in have], "n": len(have), "sur": len(big),
                                  "parts": {p: round(100 * stat[p]["cnt"][t] / stat[p]["n"], 1) for p in big}})
    out["common"].sort(key=lambda x: -x["n"])

    # ---- tendances / délaissés (sur les organisations à dates fiables)
    rel = [p for p in stat if stat[p]["ok"]]
    for p in rel:
        pr_n = sum(1 for d, _ in stat[p]["dated"] if cut_prior <= d < cut_recent)
        rc_n = sum(1 for d, _ in stat[p]["dated"] if d >= cut_recent)
        if pr_n < 100 or rc_n < 100:
            continue
        for t in TECH:
            pr = sum(1 for d, i in stat[p]["dated"] if cut_prior <= d < cut_recent and t in i.get("g", []))
            rc = sum(1 for d, i in stat[p]["dated"] if d >= cut_recent and t in i.get("g", []))
            sp, sr = pr / pr_n, rc / rc_n
            last = max([d for d, i in stat[p]["dated"] if t in i.get("g", [])], default=None)
            row = {"org": names[p], "tag": t, "avant": pr, "récent": rc,
                   "part_avant": round(100 * sp, 1), "part_récente": round(100 * sr, 1),
                   "dernière": last.isoformat() if last else ""}
            if pr >= 15 and sr < .4 * sp:
                row["verdict"] = "délaissé" if rc <= 2 else "en recul"
                out["stale"].append(row)
            if rc >= 15 and sr > 1.8 * max(sp, .005):
                row["ratio"] = round(sr / max(sp, .005), 1)
                out["rising"].append(row)
    out["stale"].sort(key=lambda r: (r["récent"], -r["avant"]))
    out["rising"].sort(key=lambda r: -r["ratio"])
    # agrégé par thème
    agg = {}
    for r in out["rising"]:
        agg.setdefault(r["tag"], []).append(r["org"])
    out["rising_by_tag"] = sorted(({"tag": t, "orgs": v, "n": len(v)} for t, v in agg.items()), key=lambda x: -x["n"])

    # ---- stratégies : signature (sur-représentation) + mix
    for p in stat:
        n = stat[p]["n"]
        if n < 40:
            continue
        sig = []
        for t in TECH:
            share = stat[p]["cnt"][t] / n
            others = [stat[q]["cnt"][t] / stat[q]["n"] for q in stat if q != p and stat[q]["n"] >= 40]
            mean = sum(others) / len(others) if others else 0
            if stat[p]["cnt"][t] >= 8:
                sig.append({"tag": t, "part": round(100 * share, 1), "moyenne_autres": round(100 * mean, 1),
                            "lift": round(share / max(mean, .004), 1)})
        sig.sort(key=lambda x: -x["lift"])
        mix = {}
        for g, tags in GROUPS.items():
            mix[g] = round(100 * sum(stat[p]["cnt"].get(t, 0) for t in tags) / n, 1)
        out["strategy"].append({"id": p, "name": names[p], "pages": n, "signature": sig[:4],
                                "absents": [t for t in TECH if stat[p]["cnt"][t] < 3][:6], "mix": mix})

    # ---- opportunités (HYPOTHÈSES) : thèmes en hausse peu couverts, ou couverts par un seul acteur
    cover = {t: [p for p in big if stat[p]["cnt"][t] >= 8] for t in TECH}
    rising_tags = {r["tag"]: r for r in out["rising_by_tag"]}
    for t in TECH:
        if t not in ANGLE:
            continue
        c = len(cover[t])
        rise = rising_tags.get(t, {}).get("n", 0)
        if c <= len(big) // 3 or (rise >= 1 and c <= len(big) // 2):
            out["opportunities"].append({
                "tag": t, "couvert_par": [names[p] for p in cover[t]], "n_couverts": c, "sur": len(big),
                "en_hausse_chez": rise, "piste": ANGLE[t], "statut": "HYPOTHÈSE",
                "preuve": f"{c}/{len(big)} organisations publient sur ce thème" + (f", en hausse chez {rise}" if rise else "")})
    out["opportunities"].sort(key=lambda x: (x["n_couverts"], -x["en_hausse_chez"]))
    out["caveats"] += [
        "Les thèmes sont attribués par mots-clés sur le titre, la description et l'adresse : un thème absent du site peut exister dans le contenu.",
        "Ce que ce site publie n'est pas ce que l'organisation fait : un domaine peut être actif sans être documenté en public.",
        "Les opportunités sont des hypothèses à tester (une conversation client suffit), pas des prévisions."]
    json.dump(out, open(os.path.join(DATA, "landscape.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({"orgs": len(out["orgs"]), "common": len(out["common"]), "stale": len(out["stale"]),
                      "rising": len(out["rising"]), "opps": len(out["opportunities"]),
                      "reliable": [names[p] for p in rel], "unreliable": [names[p] for p in stat if p not in rel]},
                     ensure_ascii=False))


def atlas_tags():
    return [n for n, _ in atlas.TAGS]


if __name__ == "__main__":
    main()
