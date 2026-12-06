#!/usr/bin/env python3
"""Atlas Anthropic — moteur de collecte + fusion automatique.

Ce que ça fait (sans aucune dépendance, Python 3.9+ seulement) :
  1. COLLECTE  : lit les sitemaps officiels + les pages "hub" (conférences,
                 alignement, red team, transformer-circuits, pied de page…).
  2. FUSION    : fusionne avec la base existante (docs/atlas.json) :
                 conserve la date de première vue, détecte nouveau / modifié /
                 disparu, ne marque jamais "disparu" une source en panne.
  3. ENRICHIT  : récupère le vrai titre / la description / la date des
                 conférences par lots (--enrich N) — la base s'améliore à
                 chaque exécution.
  4. EXPORTE   : docs/atlas.json, docs/changelog.json, docs/llms.txt.

Usage :  python3 crawler/atlas.py run --enrich 400
"""
import argparse, concurrent.futures as cf, datetime as dt, gzip, html, json, os, re, sys, time
import urllib.parse as up
import urllib.request as ur

UA = "OrgAtlas/1.0 (index public, crawler poli)"
TODAY = dt.date.today().isoformat()
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs")

# ----------------------------------------------------------------- profil
# Tout ce qui est propre à une organisation vit dans crawler/profiles/<id>.json
PROFILE = {}
SITEMAPS, HUBS, OWN, EXTERNAL_KW, PRIORITY, LABELS = {}, {}, (), (), [], {}
INCLUDE = {}
EXTERNAL_HOSTS = {"github.com", "x.com", "twitter.com", "linkedin.com", "www.linkedin.com",
                  "youtube.com", "www.youtube.com", "status.claude.com", "discord.gg",
                  "bsky.app", "instagram.com", "www.instagram.com", "facebook.com", "www.facebook.com"}

def load_profile(pid):
    global PROFILE, SITEMAPS, HUBS, OWN, EXTERNAL_KW, PRIORITY, LABELS, INCLUDE, UA
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "profiles", pid + ".json")
    PROFILE = json.load(open(path, encoding="utf-8"))
    SITEMAPS, INCLUDE = {}, {}
    for k, v in PROFILE["sitemaps"].items():
        if isinstance(v, dict):
            SITEMAPS[k] = v["url"]
            INCLUDE[k] = re.compile(v["include"])
        else:
            SITEMAPS[k] = v
    HUBS = {k: tuple(v) for k, v in PROFILE["hubs"].items()}
    OWN = tuple(PROFILE["own"])
    EXTERNAL_KW = tuple(PROFILE["external_kw"])
    PRIORITY = PROFILE["priority"]
    LABELS = PROFILE["labels"]
    UA = "OrgAtlas/1.0 (index public, crawler poli)"

ASSET = re.compile(r"\.(css|js|mjs|png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|mp4|webm|map|xml|json|txt)$", re.I)
LANGS = {"de", "fr", "es", "it", "ja", "ko", "pt", "pt-br", "id", "zh-cn", "zh-tw", "ru", "hi",
         "nl", "pl", "tr", "ar", "sv", "th", "vi", "uk", "he", "fr-ca", "es-419", "es-es", "en-gb",
         "en-us", "en-au", "en-in", "pt-pt", "da", "fi", "no", "nb", "cs", "el", "hu", "ro", "bn", "en", "kn", "ta", "te", "ml", "mr", "gu", "pa", "ur", "fa", "sw", "af", "ca", "hr", "sk", "sl", "bg", "sr", "lt", "lv", "et", "ms", "fil", "tl", "is", "ga", "mt", "sq", "hy", "ka", "kk", "uz", "az", "mk", "bs", "eu", "gl", "cy", "ne", "si", "km", "lo", "my", "mn", "am", "zu", "yue", "zh", "zh-hk", "iw", "ar-sa", "es-mx", "es-ar", "fr-be", "fr-ch", "de-at", "de-ch", "nl-be", "it-ch", "pt-br", "en-ca", "en-nz", "en-ie", "en-sg", "en-za", "sv-se", "da-dk", "nb-no", "fi-fi", "pl-pl", "tr-tr", "ru-ru", "ja-jp", "ko-kr", "th-th", "vi-vn", "id-id", "uk-ua", "cs-cz", "el-gr", "hu-hu", "ro-ro"}

# ------------------------------------------------------------------- réseau
def fetch(url, maxbytes=None, timeout=40, retries=2):
    err = None
    for i in range(retries + 1):
        try:
            req = ur.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip",
                                           "Accept-Language": "en"})
            with ur.urlopen(req, timeout=timeout) as r:
                data = r.read(maxbytes) if maxbytes else r.read()
                if data[:2] == b"\x1f\x8b":
                    try:
                        data = gzip.decompress(data)
                    except Exception:
                        pass  # lecture partielle d'un flux gzip : on garde tel quel
                return r.status, data.decode("utf-8", "ignore")
        except Exception as e:  # noqa
            err = e
            time.sleep(1 + i)
    return 0, f"ERR {err}"

# ---------------------------------------------------------- classification
def norm(u):
    p = up.urlsplit(u.strip())
    path = p.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    return up.urlunsplit(("https", p.netloc.lower(), path, "", ""))

def classify(url):
    p = up.urlsplit(url)
    host, segs = p.netloc, [s for s in p.path.split("/") if s]
    lang = "en"
    if segs and segs[0].lower() in LANGS:
        lang, segs = segs[0].lower(), segs[1:]
    elif len(segs) > 1 and segs[0] == "docs" and segs[1].lower() in LANGS:
        lang = segs[1].lower()
        segs = ["docs"] + segs[2:]
    seg0 = segs[0] if segs else ""
    seg1 = segs[1] if len(segs) > 1 else ""
    sec = seg0 or "(accueil)"
    kind = seg0 or "home"
    if host == "www.anthropic.com":
        kind = {"news": "news", "research": "research", "events": "event", "legal": "legal",
                "careers": "careers", "claude": "model", "engineering": "engineering",
                "features": "feature", "institute": "institute", "economic-futures": "economy",
                "responsible-scaling-policy": "policy", "system-cards": "system-card"}.get(seg0, "page")
        if seg0.startswith("claude-"):
            kind, sec = "model", "claude (modèles)"
    elif host == "platform.claude.com":
        sec = "docs/" + seg1 if seg0 == "docs" and seg1 else sec
        kind = "api-ref" if "/api/" in p.path or seg1 == "api" else "docs"
    elif host == "support.claude.com":
        kind = {"articles": "support-article", "collections": "support-collection"}.get(seg0, seg0 or "support")
    elif host == "academy.claude.com":
        kind = {"courses": "course", "lessons": "lesson", "tutorials": "tutorial",
                "use-cases": "use-case"}.get(seg0, seg0 or "academy")
    elif host == "code.claude.com":
        kind = "docs"
    elif host == "modelcontextprotocol.io":
        kind = "mcp-" + (seg0 or "home")
    elif host == "claude.com":
        kind = seg0 or "home"
    elif host in ("alignment.anthropic.com", "red.anthropic.com", "transformer-circuits.pub"):
        kind = "research-blog"
        sec = segs[0] if segs and re.fullmatch(r"20\d\d", segs[0]) else (seg0 or "(accueil)")
        if host == "transformer-circuits.pub":
            sec = segs[0] if segs and re.fullmatch(r"20\d\d", segs[0]) else "(accueil)"
    elif host in EXTERNAL_HOSTS:
        kind, sec = "externe", host
    if seg0 in ("events", "event", "conferences"):
        kind = "event"
    elif re.fullmatch(r"20\d\d|19\d\d", seg0):  # blogs datés /2016/05/titre
        kind, sec = "post", "archives " + seg0
    elif seg0 == "index":  # openai.com/index/<article>
        kind, sec = "post", "index"
    return host, sec, kind, lang

TAGS = [
    ("claude-code", r"claude-code|code\.claude\.com|claude_code"),
    ("agents", r"\bagents?\b(?<!sleeper agent)(?<!sleeper agents)(?<!user agent)(?<!user-agent)|\bagentic|multi-agent|subagent"),
    ("mcp", r"\bmcp\b|model-context-protocol|modelcontextprotocol|connector"),
    ("api", r"/api\b|/api/|sdk|tool-use|tool_use|messages-api|prompt-caching|batch"),
    ("sécurité-ia", r"safety|responsible-scaling|\brsp\b|(?:ai|model|value)[- ]alignment|alignment[- ](?:research|science|faking|team|audit)|red-team|jailbreak|misuse|\basl|constitution|guard|sabotage|sycophan"),
    ("interprétabilité", r"interpretability|explainab|transformer-circuits|circuits\.|/circuits|attribution[- ]graph|mech-interp|mechanistic|monosemantic|dictionary-learning|sparse[- ]autoencoder|introspect"),
    ("politique", r"polic|regulat|government|national-security|public-sector|election|legislat|export-control"),
    ("économie", r"econom|labor|jobs|workforce|future-of-work|\bwork\b"),
    ("cybersécurité", r"cyber|vulnerab|threat|exploit|malware|security|red\.anthropic"),
    ("science", r"science|biolog|\bbio\b|drug|health|life-sciences|genom|\bmars\b|ebola|climate"),
    ("éducation", r"education|academy|course|student|teach|university|lesson|tutorial"),
    ("entreprise", r"enterprise|customer|finance|financial|bank|insurance|retail|legal-|healthcare"),
    ("modèles", r"opus|sonnet|haiku|fable|mythos|claude-[0-9]|gpt|gemini|gemma|llama|chatgpt|sora|codex|veo|imagen|system-card|model-card|\bmodels?\b"),
    ("conférence", r"/events/|summit|conference|keynote|code-with-claude|builder-summit|re-invent|ignite|cloud-next|the-briefing"),
    ("juridique", r"/legal/|terms|privacy|usage-polic|dpa|cookie"),
    ("carrières", r"/careers|fellows|jobs|hiring|program"),
    ("produit", r"claude-for-|artifacts|projects|computer-use|memory|skills|plugins|extended-thinking|research-feature|claude-app|desktop|mobile"),
    ("raisonnement", r"(?<!case-based )(?<!case based )(?<!automated )\breasoning|\breasoner|\bthinking\b|chain-of-thought|\bo[134]\b|\br1\b|deep-?think|test-time"),
    ("multimodal", r"multimodal|\bvision\b|\bimages?\b|\bvideos?\b|\baudio\b|\bvoice\b|\bspeech\b|\bsora\b|\bveo\b|imagen|diffusion|\btts\b|whisper|realtime"),
    ("open-source", r"open-source|open-weight|opensource|open weights|apache-?2|mit-license|gemma|llama-?[0-9]"),
    ("code", r"\bcode\b(?<!code of conduct)|\bcoding\b|codex|claude-code|copilot|swe-bench|devin\b|devtools|developer tools|\bsdk\b"),
    ("recherche-web", r"\bsearch\b|deep-research|browse|web-search|retrieval|\brag\b|embedding|rerank"),
    ("mémoire-contexte", r"memory|long-context|context-window|caching|\bcontext\b"),
    ("robotique", r"robot|embodied|physical-ai|humanoid|autonomous-driving"),
    ("entraînement", r"fine-?tun|distill|\blora\b|rlhf|reinforcement|post-training|pre-training"),
    ("infra-calcul", r"\bgpus?\b|\btpus?\b|(?:llm|model|gpu|ai|serving|batch|fast|faster)\w*[- ]+inference|inference[- ]+(?:engine|server|serving|api|cost|latency|speed|optimi|stack|time|acceleration|chip)|\bvllm\b|data-?center|\bcompute\b|supercomput|\bchips?\b|latency|throughput|quantiz"),
    ("prix-quotas", r"pricing|\bprice|rate-limit|billing|\bquota|\btiers?\b"),
    ("évaluation", r"\beval|benchmark|leaderboard|\barena\b"),
]
TAGRX = [(n, re.compile(r, re.I)) for n, r in TAGS]

def slug_title(url):
    seg = [s for s in up.urlsplit(url).path.split("/") if s]
    if not seg:
        return up.urlsplit(url).netloc
    s = re.sub(r"^\d{3,}-", "", seg[-1])
    s = re.sub(r"\.(html?|md)$", "", s)
    if s in ("index", "") and len(seg) > 1:
        s = seg[-2]
    s = up.unquote(s).replace("-", " ").replace("_", " ").strip()
    return s[:1].upper() + s[1:] if s else seg[-1]

def tags_for(url, title):
    # le nom de domaine ne sert que pour claude-code : « developer.nvidia.com » ne dit rien du thème « code »
    parts = up.urlsplit(url)
    hay = parts.path + " " + title
    full = parts.netloc + " " + hay
    return sorted(n for n, rx in TAGRX if rx.search(full if n == "claude-code" else hay))

# ----------------------------------------------------------------- collecte
def parse_sitemap(xml, seen=None):
    out = []
    for blk in re.split(r"<url>", xml)[1:]:
        m = re.search(r"<loc>\s*(.*?)\s*</loc>", blk, re.S)
        if not m:
            continue
        lm = re.search(r"<lastmod>\s*(.*?)\s*</lastmod>", blk, re.S)
        out.append((html.unescape(m.group(1)), (lm.group(1)[:10] if lm else "")))
    subs = [html.unescape(x) for x in re.findall(r"<sitemap>\s*<loc>\s*(.*?)\s*</loc>", xml, re.S)]
    return out, subs

def crawl_sitemap(sid, url, depth=0):
    st, xml = fetch(url, timeout=90)
    if st != 200:
        return None
    urls, subs = parse_sitemap(xml)
    if depth < 2:
        for s in subs:
            r = crawl_sitemap(sid, s, depth + 1)
            if r:
                urls += r
    return urls

def hub_links(base, text):
    out = set()
    for h in re.findall(r'href="([^"#]+)"', text):
        h = html.unescape(h)
        if h.startswith(("mailto:", "tel:", "javascript:")):
            continue
        a = up.urljoin(base, h)
        p = up.urlsplit(a)
        if p.scheme not in ("http", "https") or "_next" in p.path or "cdn-cgi" in p.path:
            continue
        if ASSET.search(p.path):
            continue
        host = p.netloc.lower()
        if any(host == o or host.endswith("." + o) for o in OWN):
            out.add(norm(a))
        elif host in EXTERNAL_HOSTS and (
            any(k in a.lower() for k in EXTERNAL_KW)
        ):
            out.add(norm(a))
    return out

def crawl_hub(hid, url, pager):
    st, txt = fetch(url)
    if st != 200:
        return None
    links = hub_links(url, txt)
    if pager:
        for n in range(2, 12):
            s2, t2 = fetch(url + pager.format(n=n))
            if s2 != 200:
                break
            new = hub_links(url, t2) - links
            if not new:
                break
            links |= hub_links(url, t2)
    return sorted(links)

# ------------------------------------------------------------------- fusion
def save(path, meta, items):
    order = sorted(items, key=lambda u: (u.split("/")[2], u))
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"meta":' + json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + ',\n"items":{\n')
        lines = ['"%s":%s' % (u, json.dumps(items[u], ensure_ascii=False, separators=(",", ":"), sort_keys=True))
                 for u in order]
        f.write(",\n".join(lines))
        f.write("\n}}\n")

def load_full(path):
    """Charge atlas.json (format 1 item / ligne) -> (meta, items)."""
    if not os.path.exists(path):
        return {}, {}
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    return d.get("meta", {}), d.get("items", {})

def merge(items, found, ok_sources):
    """found: {url: {src, d}} issu du crawl du jour. Retourne stats."""
    stats = {"new": [], "updated": 0, "gone": 0, "seen": 0}
    for url, f in found.items():
        host, sec, kind, lang = classify(url)
        it = items.get(url)
        if it is None:
            title = slug_title(url)
            it = {"t": title, "h": host, "s": sec, "k": kind, "l": lang, "d": f.get("d", ""),
                  "f": TODAY, "v": TODAY, "src": f["src"], "g": tags_for(url, title), "e": 0}
            items[url] = it
            stats["new"].append(url)
        else:
            if f.get("d") and f["d"] != it.get("d"):
                it["d"] = f["d"]
                it["e"] = 0  # contenu modifié -> à ré-enrichir
                stats["updated"] += 1
            it["v"] = TODAY
            it.pop("m", None)
            it.pop("gone", None)
            keep = it.get("k") == "session"
            it["h"], it["s"], it["l"] = host, sec, lang
            if not keep:
                it["k"] = kind
        stats["seen"] += 1
    # disparus : seulement pour les sources lues avec succès
    for url, it in items.items():
        if it.get("src") in ok_sources and it["v"] != TODAY and not it.get("gone"):
            it["m"] = it.get("m", 0) + 1
            if it["m"] >= 3:  # absent 3 exécutions de suite
                it["gone"] = TODAY
                stats["gone"] += 1
    return stats

# --------------------------------------------------------------- enrichir
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}

def clean_title(t):
    t = html.unescape(re.sub(r"\s+", " ", t)).strip()
    t = re.sub(r"\s*[\\|\-–—]\s*(Anthropic|Claude(?: API)?(?: Docs| Docs| Help Center| Academy| Code Docs)?|Claude Code Docs)\s*$", "", t)
    return t.strip()

def meta_of(text, key):
    for pat in (r'<meta[^>]+(?:property|name)="%s"[^>]*content="([^"]*)"' % key,
                r'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="%s"' % key):
        m = re.search(pat, text, re.I)
        if m:
            return html.unescape(m.group(1)).strip()
    return ""

def enrich_one(url, it):
    full = it["k"] == "event"
    st, txt = fetch(url, maxbytes=None if full else 70000, timeout=25, retries=1)
    if st != 200:
        return url, {"e": -1} if st in (404, 410) else None
    m = re.search(r"<title[^>]*>(.*?)</title>", txt, re.S | re.I)
    title = clean_title(meta_of(txt, "og:title") or (m.group(1) if m else ""))
    desc = meta_of(txt, "og:description") or meta_of(txt, "description")
    upd = {"e": 1}
    ms = re.match(r"^(.*?)\s*\|\s*Session\s*\|\s*(.+)$", title)
    if ms:  # session d'une conférence (ex. Code w/ Claude 2026)
        title = ms.group(1)
        upd["k"], upd["cf"] = "session", ms.group(2).strip()
    if title and len(title) > 2:
        upd["t"] = title[:160]
    if desc:
        upd["x"] = desc[:240]
    if full:
        body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", txt, flags=re.S)
        body = html.unescape(re.sub(r"<[^>]+>", " ", body))
        d = re.search(r"\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* (20\d\d)\b", body)
        if d:
            upd["ev"] = "%s-%02d-%02d" % (d.group(3), MONTHS[d.group(2)], int(d.group(1)))
    return url, upd

def enrich(items, n):
    if n <= 0:
        return 0
    todo = [u for u, it in items.items()
            if it.get("e", 0) == 0 and not it.get("gone") and it["l"] == "en" and it["k"] != "externe"]
    todo.sort(key=lambda u: (items[u]["k"] != "event",
                             PRIORITY.index(items[u]["h"]) if items[u]["h"] in PRIORITY else 99,
                             "" if not items[u].get("d") else "".join(chr(255 - ord(c)) for c in items[u]["d"])))
    todo = todo[:n]
    done = 0
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for url, upd in ex.map(lambda u: enrich_one(u, items[u]), todo):
            if upd:
                items[url].update(upd)
                if "t" in upd:
                    g = tags_for(url, upd["t"] + " " + items[url].get("x", ""))
                    if upd.get("k") == "session" and "conférence" not in g:
                        g.append("conférence")
                    items[url]["g"] = sorted(g)
                done += 1
    return done

# ------------------------------------------------------------------- export
def export_llms(meta, items, out):
    live = {u: i for u, i in items.items() if not i.get("gone")}
    en = {u: i for u, i in live.items() if i["l"] == "en"}
    L = [f"# Atlas {meta['name']} — index machine-lisible de tout ce qui existe publiquement chez {meta['name']}",
         "", f"> Généré le {meta['generated']} — {len(live)} URL (dont {len(en)} en anglais) sur "
         f"{len({i['h'] for i in live.values()})} sites. Source : sitemaps officiels + pages hub. Index non officiel.", ""]
    ev = sorted([(i.get("ev", ""), u, i) for u, i in live.items() if i["k"] == "event" and u.count("/") > 3],
                key=lambda x: x[0], reverse=True)
    L += ["## Conférences et événements", ""]
    for d, u, i in ev:
        L.append(f"- [{i['t']}]({u}) — {d or 'date inconnue'}" + (f" — {i['x']}" if i.get("x") else ""))
    by = {}
    for u, i in en.items():
        by.setdefault(i["h"], []).append((u, i))
    for h in sorted(by, key=lambda h: PRIORITY.index(h) if h in PRIORITY else 99):
        L += ["", f"## {h} ({len(by[h])} pages en anglais)", ""]
        top = sorted(by[h], key=lambda x: x[1].get("d", ""), reverse=True)[:60 if h != "www.anthropic.com" else 150]
        for u, i in top:
            L.append(f"- [{i['t']}]({u})" + (f" — {i['x']}" if i.get("x") else ""))
    with open(os.path.join(out, "llms.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

def export_view(meta, items, out):
    """Fichier compact pour le visualiseur (anglais seul) : ~10x plus léger."""
    live = {u: i for u, i in items.items() if not i.get("gone")}
    hosts = sorted({i["h"] for i in live.values()}, key=lambda h: (PRIORITY.index(h) if h in PRIORITY else 99, h))
    hx = {h: n for n, h in enumerate(hosts)}
    langs, per_host = {}, {}
    for i in live.values():
        langs[i["l"]] = langs.get(i["l"], 0) + 1
        per_host[i["h"]] = per_host.get(i["h"], 0) + 1
    rows = []
    for u, i in sorted(live.items(), key=lambda kv: (hx[kv[1]["h"]], kv[0])):
        if i["l"] != "en":
            continue
        path = u.split("//", 1)[1][len(i["h"]):] or "/"
        rows.append([path, hx[i["h"]], i["k"], i["s"], i["t"], i.get("x", ""), i.get("d", ""),
                     i.get("ev", ""), ",".join(i.get("g", [])), i.get("f", ""), i.get("cf", ""), i.get("src", "")])
    view = {"meta": {"generated": meta["generated"], "run": meta["run"], "total": meta["total"],
                     "live": meta["live"], "hosts": hosts, "profile": meta["profile"], "name": meta["name"], "root": meta["root"], "labels": meta["labels"], "per_host_all_langs": per_host, "langs": langs,
                     "sources": meta["sources"], "enriched": meta["enriched"]},
            "cols": ["p", "h", "k", "s", "t", "x", "d", "ev", "g", "f", "cf", "src"]}
    with open(os.path.join(out, "atlas.view.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(view, ensure_ascii=False, separators=(",", ":"))[:-1] + ',"rows":[\n')
        f.write(",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows))
        f.write("\n]}\n")

def write_profiles(datadir):
    """Liste des organisations disponibles (celles dont la carte existe)."""
    pdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "profiles")
    lst = []
    for f in sorted(os.listdir(pdir)):
        pid = f[:-5]
        if f.endswith(".json") and os.path.exists(os.path.join(datadir, pid, "atlas.view.json")):
            lst.append({"id": pid, "name": json.load(open(os.path.join(pdir, f), encoding="utf-8"))["name"]})
    json.dump(lst, open(os.path.join(datadir, "profiles.json"), "w", encoding="utf-8"), ensure_ascii=False)

# --------------------------------------------------------------------- main
def retag(items):
    """Ré-étiquetage : les règles de thèmes évoluent, la base suit."""
    from collections import Counter
    dcount = Counter((it["h"], it.get("x", "")) for it in items.values() if it.get("x"))
    for u, it in items.items():
        x = it.get("x", "")
        if dcount[(it["h"], x)] > 5:  # description répétée sur le site = boilerplate, pas un signal
            x = ""
        if "/customers/" in u or "/customer-stories" in u:
            x = ""  # pages clients : le sujet est le client, pas le thème
        g = tags_for(u, it.get("t", "") + " " + x)
        if it.get("k") == "session" and "conférence" not in g:
            g.append("conférence")
        it["g"] = sorted(g)


def retag_only(args):
    load_profile(args.profile)
    out = os.path.abspath(os.path.join(OUT, "data", args.profile))
    path = os.path.join(out, "atlas.json")
    meta, items = load_full(path)
    retag(items)
    save(path, meta, items)
    export_llms(meta, items, out)
    export_view(meta, items, out)


def run(args):
    load_profile(args.profile)
    out = os.path.abspath(args.out or os.path.join(OUT, "data", args.profile))
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "atlas.json")
    old_meta, items = load_full(path)
    only = set(args.sources.split(",")) if args.sources else None
    found, ok, report = {}, set(), {}

    def do_sitemap(sid):
        return sid, crawl_sitemap(sid, SITEMAPS[sid])
    sm = [s for s in SITEMAPS if not only or s in only]
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        for sid, urls in ex.map(do_sitemap, sm):
            if urls is None:
                report[sid] = "ÉCHEC"
                continue
            ok.add(sid)
            report[sid] = len(urls)
            for u, lm in urls:
                u = norm(u)
                if ASSET.search(up.urlsplit(u).path):
                    continue
                if sid in INCLUDE and not INCLUDE[sid].search(u):
                    continue
                found.setdefault(u, {"src": sid, "d": lm})
    for hid, (url, pager) in HUBS.items():
        if only and hid not in only:
            continue
        links = crawl_hub(hid, url, pager)
        if links is None:
            report[hid] = "ÉCHEC"
            continue
        ok.add(hid)
        report[hid] = len(links)
        for u in links:
            found.setdefault(u, {"src": hid, "d": ""})
        found.setdefault(norm(url), {"src": hid, "d": ""})
    # on ne doit jamais perdre une URL déjà connue venant d'une source en échec
    stats = merge(items, found, ok)
    n_enr = enrich(items, args.enrich)
    retag(items)

    meta = {"version": 1, "profile": args.profile, "name": PROFILE["name"], "root": PROFILE["root"], "labels": LABELS, "generated": TODAY, "run": old_meta.get("run", 0) + 1,
            "total": len(items), "live": sum(1 for i in items.values() if not i.get("gone")),
            "sources": {**old_meta.get("sources", {}), **report}, "enriched": sum(1 for i in items.values() if i.get("e") == 1)}
    save(path, meta, items)
    # journal des changements (fusion dans le temps)
    cl_path = os.path.join(out, "changelog.json")
    cl = json.load(open(cl_path, encoding="utf-8")) if os.path.exists(cl_path) else []
    prev = next((c for c in cl if c["date"] == TODAY), None)  # plusieurs collectes le même jour : on cumule
    cl = [c for c in cl if c["date"] != TODAY]
    new = sorted(stats["new"], key=lambda u: (PRIORITY.index(items[u]["h"]) if items[u]["h"] in PRIORITY else 99, u))
    entry = {"date": TODAY, "new": len(stats["new"]), "updated": stats["updated"], "gone": stats["gone"],
             "enriched": n_enr, "sources": report,
             "new_urls": [u for u in new if items[u]["l"] == "en"][:300]}
    if prev:
        for k in ("new", "updated", "gone", "enriched"):
            entry[k] += prev.get(k, 0)
        entry["new_urls"] = (prev.get("new_urls", []) + entry["new_urls"])[:300]
    cl.insert(0, entry)
    json.dump(cl[:90], open(cl_path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    export_llms(meta, items, out)
    export_view(meta, items, out)
    write_profiles(os.path.dirname(out))
    print(json.dumps({"sources": report, "total": len(items), "new": len(stats["new"]),
                      "updated": stats["updated"], "gone": stats["gone"], "enriched_now": n_enr}, ensure_ascii=False))
    # échec complet = code d'erreur (pour que l'automatisation le signale)
    if not ok:
        sys.exit(2)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--profile", default="anthropic")
    r.add_argument("--out", default="")
    r.add_argument("--enrich", type=int, default=400)
    r.add_argument("--sources", default="")
    r.set_defaults(fn=run)
    t = sub.add_parser("retag")
    t.add_argument("--profile", default="anthropic")
    t.set_defaults(fn=retag_only)
    a = ap.parse_args()
    a.fn(a)
