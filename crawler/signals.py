#!/usr/bin/env python3
"""Détection de virages stratégiques (docs/data/signals.json + signals/ledger.json).

Principe : un virage n'est « réel » que si plusieurs canaux INDÉPENDANTS bougent dans le même sens.
  canal site     : part des pages datées consacrées au thème (communication)
  canal emploi   : part des offres d'emploi ouvertes (Greenhouse / Ashby, API publiques)
  canal articles : part des publications scientifiques (OpenAlex, API publique)
Classement :
  CONFIRMÉ       ≥ 2 canaux concordants
  PRÉCOCE        emploi ou articles bougent, le site ne suit pas encore (le cas « peu visible »)
  COMMUNICATION  seul le site bouge alors qu'un autre canal est disponible et reste plat
  NON VÉRIFIÉ    seul le site bouge et aucun autre canal n'existe pour cette organisation
Registre : chaque signal émis est enregistré avec une prédiction testable (le site publiera-t-il 30 % de
plus sur ce thème d'ici 180 jours ?) ; il n'est jamais modifié, seulement résolu à l'échéance.
Test rétrospectif : la règle « le site monte » est rejouée sur le passé pour mesurer sa fiabilité réelle.
Non réalisés : brevets (clé API requise), dépôts GitHub (API fermée dans cet environnement).
"""
import datetime as dt, gzip, json, os, re, sys, time
import urllib.request as ur, urllib.parse as up
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "docs", "data")
SIG = os.path.join(DATA, "signals")
sys.path.insert(0, HERE)
import landscape as L  # noqa: E402

TODAY = dt.date.today()
UA = {"User-Agent": "OrgAtlas/1.0 (index public, crawler poli)", "Accept-Encoding": "gzip"}
THEMES = ["agents", "robotique", "interprétabilité", "sécurité-ia", "multimodal", "infra-calcul",
          "code", "raisonnement", "évaluation", "entraînement"]
HORIZON = 180
LIFT_MIN = 1.3

JOBS = {"anthropic": ("gh", "anthropic"), "openai": ("ashby", "openai"), "cohere": ("ashby", "cohere"),
        "databricks": ("gh", "databricks"), "perplexity": ("ashby", "perplexity"),
        "together": ("gh", "togetherai"), "langchain": ("ashby", "langchain")}
INST = {"anthropic": ["I4387930290"], "openai": ["I4210161460"], "google": ["I4210090411", "I1291425158"],
        "microsoft": ["I4210113369", "I4210164937", "I4210124949"], "nvidia": ["I4210127875"],
        "apple": ["I4210153776"], "ibm": ["I4210114115", "I4210085935", "I4210126328"],
        "allenai": ["I4210156221"], "amazon": ["I1311688040"], "mistral": ["I4390039361"],
        "cohere": ["I4401726847"], "huggingface": ["I4387154989"], "deepseek": ["I4405257960"],
        "xai": ["I4401726768"], "databricks": ["I4401726825"]}
GH = {"anthropic": ["anthropics"], "openai": ["openai"], "google": ["google-deepmind", "google-research"],
      "meta": ["facebookresearch", "meta-llama"], "microsoft": ["microsoft"], "nvidia": ["NVIDIA"],
      "huggingface": ["huggingface"], "mistral": ["mistralai"], "cohere": ["cohere-ai"], "xai": ["xai-org"],
      "deepseek": ["deepseek-ai"], "qwen": ["QwenLM"], "allenai": ["allenai"], "apple": ["apple"], "ibm": ["IBM"],
      "databricks": ["databricks"], "together": ["togethercomputer"], "langchain": ["langchain-ai"],
      "ollama": ["ollama"], "vllm": ["vllm-project"], "pytorch": ["pytorch"], "stability": ["Stability-AI"],
      "eleuther": ["EleutherAI"], "amazon": ["aws-samples", "amazon-science"]}
JOB_RE = {
    "agents": r"\bagents?\b|agentic",
    "robotique": r"robot|embodied|manipulation",
    "interprétabilité": r"interpretab",
    "sécurité-ia": r"safeguard|safety|alignment|red team|trust & safety|responsible ai",
    "multimodal": r"multimodal|vision|image|video|audio|speech|voice",
    "infra-calcul": r"inference|infrastructure|compute|gpu|kernel|cluster|data ?cent|accelerat|capacity",
    "code": r"\bcode\b|developer|\bsdk\b|devtools|coding",
    "raisonnement": r"reasoning|reinforcement|\brl\b|post-?training",
    "évaluation": r"\bevals?\b|evaluation|benchmark",
    "entraînement": r"pre-?training|fine-?tun|modeling|model training",
}
PAPER_Q = {"agents": "LLM agents", "raisonnement": "reasoning language models", "robotique": "robot learning",
           "interprétabilité": "mechanistic interpretability", "multimodal": "multimodal vision-language model",
           "sécurité-ia": "AI safety alignment", "évaluation": "LLM evaluation benchmark",
           "code": "code generation language model", "infra-calcul": "efficient LLM inference serving",
           "entraînement": "language model pretraining"}


def get(url, timeout=40, tries=3):
    err = None
    for i in range(tries):
        try:
            with ur.urlopen(ur.Request(url, headers=UA), timeout=timeout) as r:
                b = r.read()
            if b[:2] == b"\x1f\x8b":
                b = gzip.decompress(b)
            return json.loads(b)
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(str(err))


def jload(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def jsave(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))


# ------------------------------------------------------------------ canal emploi
def fetch_jobs():
    res = {}
    for pid, (kind, tok) in JOBS.items():
        try:
            if kind == "gh":
                js = get(f"https://boards-api.greenhouse.io/v1/boards/{tok}/jobs")["jobs"]
                texts = [(j.get("title", "") + " " + " ".join(d.get("name", "") for d in j.get("departments", []))) for j in js]
            else:
                js = get(f"https://api.ashbyhq.com/posting-api/job-board/{tok}")["jobs"]
                texts = [" ".join(str(j.get(k) or "") for k in ("title", "department", "team")) for j in js]
        except Exception as e:  # noqa: BLE001
            res[pid] = {"erreur": str(e)[:80]}
            continue
        th = Counter()
        for t in texts:
            tl = t.lower()
            for k, rx in JOB_RE.items():
                if re.search(rx, tl):
                    th[k] += 1
        res[pid] = {"total": len(texts), "themes": dict(th)}
    return res


def update_history(jobs):
    path = os.path.join(SIG, "history.json")
    h = jload(path, {})
    h[TODAY.isoformat()] = {p: v for p, v in jobs.items() if "total" in v}
    for d in sorted(h)[:-120]:
        del h[d]
    jsave(path, h)
    return h


# ---------------------------------------------------------------- canal articles
def papers_count(ids, a, b, q=None):
    f = "authorships.institutions.id:%s,from_publication_date:%s,to_publication_date:%s" % ("|".join(ids), a, b)
    url = "https://api.openalex.org/works?filter=" + up.quote(f, safe=":,|") + "&per-page=1"
    if q:
        url += "&search=" + up.quote(q)
    return get(url)["meta"]["count"]


def fetch_papers():
    path = os.path.join(SIG, "papers.json")
    old = jload(path, {})
    if old.get("fetched") and (TODAY - dt.date.fromisoformat(old["fetched"])).days < 7:
        return old
    r0, r1 = (TODAY - dt.timedelta(days=365)).isoformat(), TODAY.isoformat()
    p0, p1 = (TODAY - dt.timedelta(days=730)).isoformat(), (TODAY - dt.timedelta(days=366)).isoformat()
    out = {"fetched": TODAY.isoformat(), "orgs": {}}
    for pid, ids in INST.items():
        try:
            e = {"total": {"recent": papers_count(ids, r0, r1), "prior": papers_count(ids, p0, p1)}, "themes": {}}
            for t, q in PAPER_Q.items():
                e["themes"][t] = {"recent": papers_count(ids, r0, r1, q), "prior": papers_count(ids, p0, p1, q)}
                time.sleep(0.12)
            out["orgs"][pid] = e
        except Exception as ex:  # noqa: BLE001
            out["orgs"][pid] = {"erreur": str(ex)[:80]}
    jsave(path, out)
    return out


# ------------------------------------------------------------------ canal GitHub

def jread(r):
    """Lit une réponse HTTP, décompresse le gzip si besoin, renvoie le JSON."""
    raw = r.read()
    if raw[:2] == b"\x1f\x8b":
        import gzip
        raw = gzip.decompress(raw)
    return json.loads(raw)


ERR = []


def fetch_github():
    """Dépôts créés sur 90 jours vs 90 jours précédents, par thème. Nécessite l'accès à api.github.com
    (jeton GITHUB_TOKEN dans Actions). Renvoie None si l'API est fermée."""
    tok = os.environ.get("GITHUB_TOKEN", "")
    hdr = dict(UA, Accept="application/vnd.github+json")
    if tok:
        hdr["Authorization"] = "Bearer " + tok
    c1, c0 = TODAY - dt.timedelta(days=90), TODAY - dt.timedelta(days=180)
    out, ok = {}, 0
    ERR.clear()
    for pid, names in GH.items():
        e = {"recent": 0, "prior": 0, "themes": {t: {"recent": 0, "prior": 0} for t in THEMES}}
        try:
            for n in names:
                req = ur.Request("https://api.github.com/orgs/%s/repos?sort=created&direction=desc&per_page=100&type=public" % n, headers=hdr)
                with ur.urlopen(req, timeout=30) as r:
                    repos = jread(r)
                for rp in repos:
                    d = L.parse_date(rp.get("created_at", ""))
                    if not d or d <= c0 or rp.get("fork"):
                        continue
                    w = "recent" if d > c1 else "prior"
                    e[w] += 1
                    txt = " ".join([rp.get("name", ""), rp.get("description") or "", " ".join(rp.get("topics", []))]).lower()
                    for k, rx in JOB_RE.items():
                        if re.search(rx, txt):
                            e["themes"][k][w] += 1
            out[pid] = e
            ok += 1
        except Exception as ex:  # noqa: BLE001
            ERR.append("%s: %s" % (pid, str(ex)[:80]))
            continue
    return out if ok else None


HF = {"openai": ["openai"], "google": ["google"], "meta": ["facebook", "meta-llama"], "microsoft": ["microsoft"],
      "mistral": ["mistralai"], "nvidia": ["nvidia"], "qwen": ["Qwen"], "deepseek": ["deepseek-ai"], "allenai": ["allenai"],
      "huggingface": ["HuggingFaceTB", "HuggingFaceM4"], "stability": ["stabilityai"], "cohere": ["CohereLabs"],
      "ibm": ["ibm-granite"], "apple": ["apple"], "together": ["togethercomputer"], "eleuther": ["EleutherAI"],
      "databricks": ["databricks"], "xai": ["xai-org"], "amazon": ["amazon"]}
HF_PIPE = {"multimodal": r"image|video|audio|speech|text-to-|any-to-any|vision|visual",
           "robotique": r"robot"}


def fetch_hf():
    """Modèles publiés sur Hugging Face : 90 derniers jours contre 90 jours précédents, par thème (canal avancé sur le site)."""
    c1, c0 = TODAY - dt.timedelta(days=90), TODAY - dt.timedelta(days=180)
    out = {}
    for pid, authors in HF.items():
        e = {"recent": 0, "prior": 0, "themes": {t: {"recent": 0, "prior": 0} for t in THEMES}}
        try:
            for a in authors:
                req = ur.Request("https://huggingface.co/api/models?author=%s&sort=createdAt&direction=-1&limit=1000" % a, headers=UA)
                with ur.urlopen(req, timeout=40) as r:
                    models = jread(r)
                for m in models:
                    d = L.parse_date(m.get("createdAt", ""))
                    if not d or d <= c0:
                        continue
                    w = "recent" if d > c1 else "prior"
                    e[w] += 1
                    txt = " ".join([m.get("id", ""), m.get("pipeline_tag") or "", " ".join(m.get("tags", [])[:30])]).lower()
                    for k, rx in JOB_RE.items():
                        if re.search(rx, txt) or (k in HF_PIPE and re.search(HF_PIPE[k], m.get("pipeline_tag") or "")):
                            e["themes"][k][w] += 1
            out[pid] = e
        except Exception as ex:  # noqa: BLE001
            ERR.append("hf-%s: %s" % (pid, str(ex)[:60]))
    return out or None


# ------------------------------------------------------------------- canal site
def site_window(dated, tag, a, b):
    """(pages du thème, pages datées) dans ]a, b]"""
    n = tot = 0
    for d, i in dated:
        if a < d <= b:
            tot += 1
            if tag in i.get("g", []):
                n += 1
    return n, tot


def main():
    orgs = L.load_orgs()
    names = {p: o["name"] for p, o in orgs.items()}
    dated, reliable = {}, {}
    for p, o in orgs.items():
        ds = [(L.parse_date(i.get("d", "")), i) for i in o["items"]]
        ds = [(d, i) for d, i in ds if d]
        top = Counter(d for d, _ in ds).most_common(1)[0][1] / len(ds) if ds else 1
        dated[p] = ds
        reliable[p] = len(ds) >= 150 and top < .5

    jobs = fetch_jobs()
    hist = update_history(jobs)
    papers = fetch_papers()
    gh = fetch_github()
    hf = fetch_hf()
    status = {"site": "OK", "emploi": "%d organisations" % sum(1 for v in jobs.values() if "total" in v),
              "articles": "%d organisations" % sum(1 for v in papers["orgs"].values() if "total" in v),
              "brevets": "NON RÉALISÉ (clé d'API requise)", "modèles_hf": ("%d organisations" % len(hf)) if hf else "NON DISPONIBLE", "github": ("%d organisations" % len(gh)) if gh else ("NON DISPONIBLE. Erreurs : " + (" | ".join(ERR[:4]) or "aucune organisation configurée") + (" (+%d)" % (len(ERR) - 4) if len(ERR) > 4 else ""))}

    # part moyenne des offres par thème (pairs)
    peers = {p: v for p, v in jobs.items() if v.get("total", 0) >= 50}
    mean_share = {t: (sum(v["themes"].get(t, 0) / v["total"] for v in peers.values()) / len(peers)) if peers else 0 for t in THEMES}

    d365, d730 = TODAY - dt.timedelta(days=365), TODAY - dt.timedelta(days=730)
    signals = []
    for p in orgs:
        for t in THEMES:
            ch, det = [], {}
            # site
            if reliable[p]:
                nr, tr = site_window(dated[p], t, d365, TODAY)
                npr, tp = site_window(dated[p], t, d730, d365)
                sr, sp = nr / tr if tr else 0, npr / tp if tp else 0
                ratio = sr / max(sp, .005)
                det["site"] = {"recent": nr, "avant": npr, "part_récente": round(100 * sr, 1), "part_avant": round(100 * sp, 1), "ratio": round(ratio, 1)}
                if nr >= 15 and ratio >= 1.8:
                    ch.append("site")
            # emploi
            jv = jobs.get(p, {})
            if jv.get("total", 0) >= 50:
                n = jv["themes"].get(t, 0)
                sh = n / jv["total"]
                lift = sh / mean_share[t] if mean_share[t] else 0
                det["emploi"] = {"offres": n, "sur": jv["total"], "part": round(100 * sh, 1), "lift": round(lift, 1)}
                if n >= 8 and sh >= .03 and lift >= 2:
                    ch.append("emploi")
            # articles
            pv = papers["orgs"].get(p, {})
            if "total" in pv and pv["total"]["recent"] >= 50 and pv["total"]["prior"] >= 50:
                th = pv["themes"][t]
                sr, sp = th["recent"] / pv["total"]["recent"], th["prior"] / pv["total"]["prior"]
                ratio = sr / max(sp, 1e-4)
                det["articles"] = {"recent": th["recent"], "avant": th["prior"], "ratio": round(ratio, 1)}
                if th["recent"] >= 15 and ratio >= 1.5:
                    ch.append("articles")
            gv = (gh or {}).get(p)
            if gv and gv["recent"] + gv["prior"] >= 10:
                th = gv["themes"][t]
                det["github"] = {"recent": th["recent"], "avant": th["prior"]}
                if th["recent"] >= 4 and th["recent"] >= 2 * max(th["prior"], 1):
                    ch.append("github")
            hv = (hf or {}).get(p)
            if hv and hv["recent"] + hv["prior"] >= 10:
                th = hv["themes"][t]
                det["modèles_hf"] = {"recent": th["recent"], "avant": th["prior"]}
                if th["recent"] >= 4 and th["recent"] >= 2 * max(th["prior"], 1):
                    ch.append("modèles_hf")
            if not ch:
                continue
            other_available = any(k in det for k in ("emploi", "articles", "github", "modèles_hf"))
            if len(ch) >= 2:
                kind = "CONFIRMÉ"
            elif ch == ["site"]:
                kind = "COMMUNICATION" if other_available else "NON VÉRIFIÉ"
            else:
                kind = "PRÉCOCE"
            signals.append({"org": p, "name": names[p], "tag": t, "kind": kind, "canaux": ch, "détail": det})

    # trajectoire des offres (si ≥ 28 jours d'historique)
    dates = sorted(hist)
    if len(dates) >= 2 and (dt.date.fromisoformat(dates[-1]) - dt.date.fromisoformat(dates[0])).days >= 28:
        d0 = hist[dates[0]]
        for s in signals:
            a, b = d0.get(s["org"]), hist[dates[-1]].get(s["org"])
            if a and b and a["total"] >= 50:
                s["détail"].setdefault("emploi_trajectoire", {"jours": (dt.date.fromisoformat(dates[-1]) - dt.date.fromisoformat(dates[0])).days,
                                                              "avant": round(100 * a["themes"].get(s["tag"], 0) / a["total"], 1),
                                                              "après": round(100 * b["themes"].get(s["tag"], 0) / b["total"], 1)})

    bt = backtest(orgs, dated, reliable)
    ledger = update_ledger(signals, dated, reliable, bt)
    for s in signals:
        s["action"] = action_for(s)
    order = {"CONFIRMÉ": 0, "PRÉCOCE": 1, "COMMUNICATION": 2, "NON VÉRIFIÉ": 3}
    signals.sort(key=lambda s: (order[s["kind"]], -len(s["canaux"])))
    out = {"generated": TODAY.isoformat(), "canaux": status, "signaux": signals, "backtest": bt,
           "registre": ledger["summary"], "emploi": {p: {"total": v["total"]} for p, v in jobs.items() if "total" in v},
           "limites": [
               "Les offres d'emploi ne couvrent que %d organisations (celles dont le tableau d'offres est public et accessible)." % len(peers),
               "Les articles viennent d'OpenAlex ; l'attribution à une organisation dépend des affiliations déclarées.",
               "Un seul instantané des offres : la trajectoire apparaît après 28 jours d'historique.",
               "Brevets : non réalisés (clé requise). GitHub : dépend de l'accès à l'API (voir canaux). Modèles Hugging Face : comptés par organisation, thèmes déduits des noms et étiquettes.",
               "Les probabilités du registre viennent du test rétrospectif sur le site seul ; elles ne valent pas pour les autres canaux tant que le registre n'a pas de résultats."]}
    jsave(os.path.join(DATA, "signals.json"), out)
    c = Counter(s["kind"] for s in signals)
    print(json.dumps({"signaux": dict(c), "backtest": {k: bt[k] for k in ("n_signal", "taux_signal", "n_controle", "taux_controle")}, "registre": ledger["summary"]}, ensure_ascii=False))


# ------------------------------------------------------------- test rétrospectif
def backtest_at(orgs, dated, reliable, shift):
    """Rejoue la règle 'le site monte' à la date TODAY-shift ; le résultat est mesuré sur les 180 jours suivants."""
    ti = TODAY - dt.timedelta(days=shift)
    a, b, c = ti - dt.timedelta(days=HORIZON), ti - dt.timedelta(days=2 * HORIZON), ti + dt.timedelta(days=HORIZON)
    sig = ctl = sig_hit = ctl_hit = 0
    for p in orgs:
        if not reliable[p]:
            continue
        for t in THEMES:
            nr, tr = site_window(dated[p], t, a, ti)
            npr, tp = site_window(dated[p], t, b, a)
            no, to = site_window(dated[p], t, ti, c)
            if tr < 40 or tp < 40 or to < 40:
                continue
            sr, sp, so = nr / tr, npr / tp, no / to
            hit = no >= 5 and so >= LIFT_MIN * sr
            if nr >= 8 and sr / max(sp, .005) >= 1.8:
                sig += 1
                sig_hit += hit
            elif nr >= 8 and sr >= .01:
                ctl += 1
                ctl_hit += hit
    return {"date_émission": ti.isoformat(), "n_signal": sig, "hit_signal": sig_hit, "n_controle": ctl, "hit_controle": ctl_hit}


def backtest(orgs, dated, reliable):
    rows = [backtest_at(orgs, dated, reliable, k) for k in (180, 270, 360, 450)]
    ns, hs = sum(r["n_signal"] for r in rows), sum(r["hit_signal"] for r in rows)
    nc, hc = sum(r["n_controle"] for r in rows), sum(r["hit_controle"] for r in rows)
    return {"règle": "part du thème sur le site ×1,8 en 6 mois", "épreuve": "part ≥ ×1,3 sur les 6 mois suivants",
            "dates": rows, "n_signal": ns, "taux_signal": round(hs / ns, 2) if ns else None,
            "n_controle": nc, "taux_controle": round(hc / nc, 2) if nc else None,
            "limite": "4 dates d'émission décalées de 90 jours : les fenêtres se recouvrent, les cas ne sont pas indépendants ; le nombre réel d'observations indépendantes est plus faible que n."}


# ---------------------------------------------------------------------- registre
def update_ledger(signals, dated, reliable, bt):
    path = os.path.join(SIG, "ledger.json")
    led = jload(path, {"entries": []})
    ents = led["entries"]
    for e in ents:  # résolution à l'échéance
        if e["status"] != "ouvert" or dt.date.fromisoformat(e["horizon"]) > TODAY:
            continue
        ds = dated.get(e["org"], [])
        a, b = dt.date.fromisoformat(e["issued"]), dt.date.fromisoformat(e["horizon"])
        n, tot = site_window(ds, e["tag"], a, b)
        e["resolved"] = TODAY.isoformat()
        e["outcome"] = {"pages_thème": n, "pages_datées": tot, "part": round(100 * n / tot, 2) if tot else None}
        if tot < 30:
            e["status"] = "non concluant"
        else:
            e["status"] = "réalisé" if (n >= 5 and n / tot >= LIFT_MIN * e["baseline"]["part"] / 100) else "manqué"
    openkeys = {(e["org"], e["tag"]) for e in ents if e["status"] == "ouvert"}
    for s in signals:
        if (s["org"], s["tag"]) in openkeys or not reliable.get(s["org"]):
            continue
        nr, tr = site_window(dated[s["org"]], s["tag"], TODAY - dt.timedelta(days=HORIZON), TODAY)
        if tr < 40:
            continue
        p = bt["taux_signal"] if (bt["n_signal"] or 0) >= 10 else None
        ents.append({"id": "%s-%s-%s" % (TODAY.isoformat(), s["org"], s["tag"]), "org": s["org"], "tag": s["tag"], "kind": s["kind"],
                     "canaux": s["canaux"], "issued": TODAY.isoformat(),
                     "horizon": (TODAY + dt.timedelta(days=HORIZON)).isoformat(),
                     "baseline": {"pages_thème": nr, "pages_datées": tr, "part": round(100 * nr / tr, 2)},
                     "claim": "La part du thème parmi les nouvelles pages datées du site sera au moins ×1,3 sa valeur actuelle dans 180 jours.",
                     "p": p, "status": "ouvert"})
    jsave(path, led)
    res = Counter(e["status"] for e in ents)
    by = {}
    for k in ("CONFIRMÉ", "PRÉCOCE", "COMMUNICATION", "NON VÉRIFIÉ"):
        r = [e for e in ents if e["kind"] == k and e["status"] in ("réalisé", "manqué")]
        by[k] = {"résolus": len(r), "réalisés": sum(1 for e in r if e["status"] == "réalisé")}
    return {"entries": ents, "summary": {"total": len(ents), "ouverts": res.get("ouvert", 0), "réalisés": res.get("réalisé", 0),
                                          "manqués": res.get("manqué", 0), "non_concluants": res.get("non concluant", 0), "par_type": by}}


# ---------------------------------------------------------------------- décision
def action_for(s):
    t = L.ANGLE.get(s["tag"], "")
    org, th = s["name"], s["tag"]
    if s["kind"] == "CONFIRMÉ":
        return {"statut": "HYPOTHÈSE", "surveiller": f"{org} sur « {th} » : {len(s['canaux'])} canaux concordants ({', '.join(s['canaux'])}).",
                "faire": "Traiter comme un virage probable : décider d'un test (offre, partenariat ou veille renforcée)" + (f" — piste : {t}" if t else "") + ". Revoir à 180 jours."}
    if s["kind"] == "PRÉCOCE":
        return {"statut": "HYPOTHÈSE", "surveiller": f"{org} sur « {th} » : le signal vient de {', '.join(s['canaux'])} mais le site n'en parle pas encore.",
                "faire": "Ne pas réagir encore : poser une alerte et vérifier dans 180 jours si le site suit (le registre le mesure)."}
    if s["kind"] == "COMMUNICATION":
        return {"statut": "HYPOTHÈSE", "surveiller": f"{org} sur « {th} » : seul le site monte, ni embauches ni publications ne suivent.",
                "faire": "Probable effet de communication : ne pas réorienter une décision sur ce seul indice."}
    return {"statut": "HYPOTHÈSE", "surveiller": f"{org} sur « {th} » : le site monte, aucun autre canal n'est disponible pour vérifier.",
            "faire": "Indice non vérifiable : à noter, pas à agir."}


if __name__ == "__main__":
    main()
