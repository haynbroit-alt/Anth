#!/usr/bin/env python3
"""Résumé quotidien : ce qui a changé, ce qui compte, ce qu'il faut décider. Lecture seule, rien n'est envoyé."""
import datetime as dt
import json
import os
import re

import landscape as L

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "data")
NOTABLE = re.compile(r"pricing|price|deprecat|sunset|retire|end-of-life|rate-limit|terms|policy|release-notes|changelog|model-card|system-card|launch|introducing|announc", re.I)


def last_run(pid):
    try:
        ch = json.load(open(os.path.join(DATA, pid, "changelog.json")))
        return ch[-1] if ch else None
    except Exception:  # noqa: BLE001
        return None


def main():
    orgs = L.load_orgs()
    today = dt.date.today().isoformat()
    changes, quiet = [], []
    for pid, o in orgs.items():
        r = last_run(pid)
        if not r or r["date"] != today and len(json.load(open(os.path.join(DATA, pid, "changelog.json")))) < 2:
            continue
        urls = r.get("new_urls", [])
        nb = [u for u in urls if NOTABLE.search(u)]
        if r.get("new", 0) and len(json.load(open(os.path.join(DATA, pid, "changelog.json")))) >= 2:
            changes.append({"org": o["name"], "nouvelles": r["new"], "disparues": r.get("gone", 0), "notables": nb[:5]})
        elif len(json.load(open(os.path.join(DATA, pid, "changelog.json")))) >= 2:
            quiet.append(o["name"])
    sig = json.load(open(os.path.join(DATA, "signals.json")))
    top = [s for s in sig["signaux"] if s["kind"] in ("CONFIRMÉ", "PRÉCOCE")][:8]
    audit = json.load(open(os.path.join(DATA, "signals", "tag_audit.json")))
    bt = sig["backtest"]
    out = {"date": today, "changements": changes, "silencieuses": quiet,
           "signaux_à_suivre": [{"org": s["name"], "thème": s["tag"], "type": s["kind"], "canaux": s["canaux"]} for s in top],
           "fiabilité": {"précision_thèmes": audit.get("precision", audit.get("cumul", {}).get("precision")), "test_passé": {"signal": bt["taux_signal"], "témoin": bt["taux_controle"], "n": bt["n_signal"]}},
           "décisions_pour_le_fondateur": ["Aucune décision automatique n'est prise. Tout envoi à un tiers attend un « oui »."]}
    md = ["# Résumé du %s" % today, ""]
    md.append("## Ce qui a changé")
    md += (["- **%s** : %d nouvelles pages%s" % (c["org"], c["nouvelles"], (" ; notables : " + ", ".join(u.split("//")[-1][:60] for u in c["notables"])) if c["notables"] else "") for c in changes[:15]]
           or ["- Pas encore de comparaison possible (il faut au moins 2 passages)."])
    md += ["", "## Signaux à suivre (HYPOTHÈSES)"] + ["- %s / %s : %s (%s)" % (s["name"], s["tag"], s["kind"], ", ".join(s["canaux"])) for s in top]
    md += ["", "## Fiabilité", "- Thèmes : %s %% de précision mesurée." % round(100 * (out["fiabilité"]["précision_thèmes"] or 0)),
           "- Test sur le passé (site seul) : signal %s %% contre témoin %s %% (n=%s)." % (round(100 * (bt["taux_signal"] or 0)), round(100 * (bt["taux_controle"] or 0)), bt["n_signal"]),
           "", "Mon erreur la plus probable : lire un changement de pages comme un changement de stratégie."]
    json.dump(out, open(os.path.join(DATA, "digest.json"), "w"), ensure_ascii=False, indent=1)
    open(os.path.join(DATA, "digest.md"), "w").write("\n".join(md) + "\n")
    print(json.dumps({"changements": len(changes), "silencieuses": len(quiet), "signaux": len(top)}))


if __name__ == "__main__":
    main()
