#!/usr/bin/env python3
"""Canal « brevets » de l'Atlas : brevets US accordés par organisation (docs/data/brevets/).

Source : tables PatentsView officielles (USPTO), sans clé ni compte :
  g_patent, g_assignee_disambiguated, g_cpc_current  (.tsv ou .tsv.zip)
Depuis mars 2026 PatentsView est migré vers l'Open Data Portal (data.uspto.gov, compte USPTO.gov requis) ;
l'API PatentSearch (search.patentsview.org) est suspendue. Les fichiers utilisés ici sont des copies
publiques archivées (Wayback Machine) des fichiers officiels du 9 déc. 2025 : voir --fetch.

Usage :
  python crawler/brevets.py --fetch  --raw /chemin/raw     # télécharge les 3 tables (~1,3 Go)
  python crawler/brevets.py          --raw /chemin/raw     # reconstruit docs/data/brevets/*.json

Méthode : une organisation est reconnue par le NOM de l'assigné désambiguïsé (expressions ci-dessous,
auditables dans assignees_matched.json). Un brevet compte une fois par organisation. « IA » = au moins une
classe CPC parmi AI_CPC. Les thèmes sont une approximation par classes CPC (THEME_CPC), pas un jugement
sur le contenu. Les brevets sont publiés ~18 mois après le dépôt : les derniers mois sont incomplets.
"""
import argparse, csv, datetime as dt, gzip, io, json, os, re, sys, zipfile, urllib.request
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "docs", "data", "brevets")
FIRST_YEAR = 2010
N_TITLES = 25
WAYBACK = {  # (horodatage Wayback, fichier officiel PatentsView)
    "g_patent": "20260109004531", "g_assignee_disambiguated": "20260109004426",
    "g_cpc_current": "20260109065712"}

# slug (docs/data/<slug>) -> expression sur le nom d'assigné (minuscules). None = aucun dépôt propre connu.
ORGS = {
    "allenai": r"allen institute for (artificial intelligence|ai)",
    "amazon": r"^amazon technolog|^amazon\.com|^amazon europe holdings",
    "anthropic": r"^anthropic,? (pbc|inc)",
    "apple": r"^apple inc",
    "cohere": r"^cohere,? (inc|ai|labs)\b",
    "databricks": r"databricks",
    "deepseek": r"deepseek",
    "eleuther": r"eleuther",
    "google": r"^google (llc|inc|pllc|lcc|lllc)\b|deepmind|^alphabet inc",  # hors « Google Technology Holdings » (ex-Motorola),
    "huggingface": r"hugging ?face",
    "ibm": r"international business machines|^ibm\b",
    "langchain": r"langchain",
    "meta": r"^meta platforms|^facebook, inc|^facebook technologies",
    "microsoft": r"^microsoft\b(?! orthopedics)|^ms1 - microsoft",
    "mistral": r"mistral ai",
    "nvidia": r"^nvidia",
    "ollama": r"ollama",
    "openai": r"openai|open ai\b",
    "perplexity": r"perplexity",
    "pytorch": None,       # projet de la Linux Foundation : pas de brevets propres
    "qwen": r"^alibaba",    # Qwen = Alibaba Cloud : on compte le groupe Alibaba
    "stability": r"stability ai",
    "tensorflow": None,    # projet Google : voir « google »
    "together": r"^together ai|^together computer",
    "vllm": None,          # projet communautaire
    "xai": r"^x\.ai\b|^xai\b|x ai corp",
}
AI_CPC = ("G06N", "G06F40", "G06F18", "G06V", "G10L")
# thème de l'Atlas -> préfixes CPC (approximation)
THEME_CPC = {
    "entraînement": ("G06N3", "G06N20", "G06N7"),
    "raisonnement": ("G06N5",),
    "multimodal": ("G06V", "G10L", "G06F40", "G06T"),
    "robotique": ("B25J", "G05D", "G05B"),
    "code": ("G06F8", "G06F11", "G06F9/44"),
    "infra-calcul": ("G06F9", "G06F15", "G06N3/06", "G06N3/08", "G06F1/", "H04L67", "G06F13"),
    "agents": ("G06N5/04", "G06N3/00", "G06Q", "G06F3/01"),
}

def fetch(raw):
    os.makedirs(raw, exist_ok=True)
    for name, ts in WAYBACK.items():
        dest = os.path.join(raw, name + ".tsv.zip")
        if os.path.exists(dest): continue
        url = f"https://web.archive.org/web/{ts}id_/https://s3.amazonaws.com/data.patentsview.org/download/{name}.tsv.zip"
        print("téléchargement", name, file=sys.stderr)
        urllib.request.urlretrieve(url, dest)

def rows(raw, name):
    """Itère les lignes (dict) d'une table, zip ou tsv."""
    p = os.path.join(raw, name + ".tsv.zip")
    if os.path.exists(p):
        z = zipfile.ZipFile(p); f = io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8", newline="")
    else:
        f = open(os.path.join(raw, name + ".tsv"), encoding="utf-8", newline="")
    csv.field_size_limit(10**8)
    yield from csv.DictReader(f, delimiter="\t")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--raw", required=True); ap.add_argument("--fetch", action="store_true")
    a = ap.parse_args()
    if a.fetch: fetch(a.raw)
    rx = {s: re.compile(r, re.I) for s, r in ORGS.items() if r}
    cache = {}
    def match(name):
        if name not in cache: cache[name] = [s for s, r in rx.items() if r.search(name)]
        return cache[name]
    pat_orgs, names = defaultdict(set), defaultdict(Counter)
    for r in rows(a.raw, "g_assignee_disambiguated"):
        n = r.get("disambig_assignee_organization") or ""
        if not n: continue
        for s in match(n):
            pat_orgs[r["patent_id"]].add(s); names[s][n] += 1
    info = {}
    for r in rows(a.raw, "g_patent"):
        pid = r["patent_id"]
        if pid in pat_orgs and r["patent_type"] == "utility":
            info[pid] = (r["patent_date"], r["patent_title"])
    cpcs = defaultdict(set)
    for r in rows(a.raw, "g_cpc_current"):
        pid = r["patent_id"]
        if pid in info:
            cpcs[pid].add(r["cpc_group"])
    last = max(d for d, _ in info.values())
    os.makedirs(OUT, exist_ok=True)
    index = {"source": "PatentsView (USPTO), g_patent + g_assignee_disambiguated + g_cpc_current, fichiers du 2025-12-09",
             "dernier_brevet_accorde": last, "premiere_annee": FIRST_YEAR, "organisations": {}}
    for s in ORGS:
        ids = [p for p, o in pat_orgs.items() if s in o and p in info]
        per, ai, theme, sub, ai_sub = Counter(), Counter(), defaultdict(Counter), Counter(), Counter()
        for p in ids:
            d, _ = info[p]; y = int(d[:4])
            if y < FIRST_YEAR: continue
            per[y] += 1
            cl = cpcs.get(p, set())
            is_ai = any(c.startswith(AI_CPC) for c in cl)
            if is_ai: ai[y] += 1
            for sc in {c.split("/")[0] for c in cl}: sub[sc[:4]] += 1; ai_sub[sc[:4]] += is_ai
            for t, pref in THEME_CPC.items():
                if any(c.startswith(pref) for c in cl): theme[t][y] += 1
        rec = sorted(((info[p][0], p, info[p][1]) for p in ids), reverse=True)
        ai_rec = [x for x in rec if any(c.startswith(AI_CPC) for c in cpcs.get(x[1], set()))]
        years = sorted(per)
        out = {"org": s, "brevets_total": sum(per.values()), "brevets_ia_total": sum(ai.values()),
               "par_annee": {str(y): per[y] for y in years},
               "par_annee_ia": {str(y): ai[y] for y in years},
               "themes_par_annee": {t: {str(y): c[y] for y in sorted(c)} for t, c in theme.items()},
               "top_cpc_sous_classes": [[c, n] for c, n in sub.most_common(12)],
               "titres_recents_ia": [{"date": d, "numero": p, "titre": t} for d, p, t in ai_rec[:N_TITLES]],
               "dernier_brevet": rec[0][0] if rec else None,
               "note": None if ORGS[s] else "aucun assigné propre : canal vide par construction"}
        json.dump(out, open(os.path.join(OUT, s + ".json"), "w"), ensure_ascii=False, separators=(",", ":"))
        index["organisations"][s] = {"total": out["brevets_total"], "ia": out["brevets_ia_total"],
                                     "dernier": out["dernier_brevet"], "note": out["note"]}
    json.dump(index, open(os.path.join(OUT, "index.json"), "w"), ensure_ascii=False, indent=1)
    json.dump({s: dict(c.most_common(15)) for s, c in names.items()},
              open(os.path.join(OUT, "assignees_matched.json"), "w"), ensure_ascii=False, indent=1)
    print("ok", last, {s: v["total"] for s, v in index["organisations"].items()})

if __name__ == "__main__": main()
