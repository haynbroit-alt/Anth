#!/usr/bin/env python3
"""Opportunités invisibles (docs/data/opportunities.json).

Transforme les signaux précoces en pistes classées, puis exige pour chacune un test de revenu :
une piste n'est « réelle » qu'à partir du premier euro ENCAISSÉ, jamais à partir d'un signal.

Séparation stricte :
  PROUVÉ     chiffres calculés sur des données publiques (signals.json, landscape.json)
  HYPOTHÈSE  acheteur, offre, prix, probabilité (jugement éditorial, à tester par la vente)
Ce module ne prétend rien savoir des projets internes des entreprises : il mesure des écarts
entre ce qu'elles montrent (site) et ce qu'elles font ailleurs (articles, emploi, dépôts).
"""
import datetime as dt, json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "docs", "data")
sys.path.insert(0, HERE)
import landscape as L  # noqa: E402

REV = {  # HYPOTHÈSES éditoriales : qui paie, pour quoi, combien, comment tester
    "robotique": ("intégrateurs et PME industrielles/logistiques", "diagnostic « robot généraliste : que déployer en 12 mois »", 1500, "audit"),
    "interprétabilité": ("organisations qui préparent un usage haut risque au sens de l'AI Act (ex. notation de crédit, tarification d'assurance vie ou santé), et non des secteurs entiers ; obligations d'explicabilité de l'annexe III à partir du 2 décembre 2027", "audit d'explicabilité d'un modèle en production", 4000, "audit"),
    "agents": ("PME de services (compta, achats, conformité)", "agent métier supervisé, installé et réglé", 900, "mois"),
    "sécurité-ia": ("éditeurs et DSI qui déploient des agents", "test d'intrusion d'agents (injection, permissions)", 3500, "audit"),
    "évaluation": ("acheteurs réglementés qui choisissent un modèle", "évaluation indépendante sur leurs propres données", 2500, "audit"),
    "infra-calcul": ("startups avec facture d'inférence > 3 000 €/mois", "audit de coûts d'inférence + routage de modèles", 1200, "audit"),
    "multimodal": ("centres de formation et services clients", "voix/vidéo IA dans une langue peu servie", 800, "mois"),
    "code": ("équipes avec du code legacy", "migration/tests assistés, forfait par module", 3000, "projet"),
    "raisonnement": ("cabinets (juridique, finance) à dossiers complexes", "assistant de revue de dossiers avec preuves citées", 1500, "mois"),
    "entraînement": ("PME avec données propriétaires", "adaptation d'un modèle ouvert sur leurs données", 6000, "projet"),
}
P_CONTACT = (0.01, 0.03)  # HYPOTHÈSE : part des acheteurs froids contactés qui prépaient. À remplacer par ta mesure.
N_CONTACTS = 20


def pcum(p, n):
    return 1 - (1 - p) ** n


def main():
    S = json.load(open(os.path.join(DATA, "signals.json"), encoding="utf-8"))
    Ld = json.load(open(os.path.join(DATA, "landscape.json"), encoding="utf-8"))
    ns = {o["id"]: o["pages_en"] for o in Ld["orgs"]}
    big = [o["id"] for o in Ld["orgs"] if o["pages_en"] >= 80]
    themes = sorted({s["tag"] for s in S["signaux"]})
    ops = []
    for t in themes:
        sg = [s for s in S["signaux"] if s["tag"] == t]
        hidden = [s for s in sg if s["kind"] == "PRÉCOCE"]
        conf = [s for s in sg if s["kind"] == "CONFIRMÉ"]
        comm = [s for s in sg if s["kind"] == "COMMUNICATION"]
        cover = [i for i in big if Ld["matrix"].get(i, {}).get(t, 0) / max(ns[i], 1) >= .03]
        if not (hidden or conf):
            continue
        attention = len(cover) / len(big)
        score = 3 * len(hidden) + 2 * len(conf) - 1 * len(comm) + 4 * (1 - attention)
        rev = REV.get(t)
        o = {"tag": t, "score": round(score, 1),
             "prouvé": {"précoces": [s["name"] for s in hidden], "confirmés": [s["name"] for s in conf],
                        "communication_seule": [s["name"] for s in comm],
                        "orgs_qui_en_parlent_au_moins_3_pct": len(cover), "orgs_comparées": len(big)},
             "invisibilité": "forte" if attention < .35 else ("moyenne" if attention < .6 else "faible")}
        if rev:
            buyer, offer, price, unit = rev
            lo, hi = pcum(P_CONTACT[0], N_CONTACTS), pcum(P_CONTACT[1], N_CONTACTS)
            o["hypothèse_revenu"] = {
                "statut": "HYPOTHÈSE", "acheteur": buyer, "offre": offer, "prix_eur": price, "unité": unit,
                "test": f"Contacter {N_CONTACTS} acheteurs ciblés ; proposer l'offre à {price} € avec prépaiement ; durée 21 jours.",
                "succès": "au moins 1 prépaiement ENCAISSÉ (pas une promesse)", "échec": "0 prépaiement : piste ÉCARTÉE au cimetière",
                "p_au_moins_1_prépaiement": [round(lo, 2), round(hi, 2)],
                "calcul": f"1-(1-p)^{N_CONTACTS} avec p entre {P_CONTACT[0]} et {P_CONTACT[1]} par contact ; p est une hypothèse de prospection à froid, pas une mesure."}
        else:
            o["hypothèse_revenu"] = {"statut": "INCONNU", "test": "Aucune offre définie : décrire l'acheteur et le problème avant tout test."}
        ops.append(o)
    ops.sort(key=lambda o: -o["score"])

    has_other = {s["org"] for s in S["signaux"] if any(c != "site" for c in s["canaux"])}
    prec_orgs = {s["org"] for s in S["signaux"] if s["kind"] == "PRÉCOCE"}
    out = {"generated": dt.date.today().isoformat(), "opportunités": ops[:10],
           "hypothèse_retard": {
               "énoncé": "Certaines entreprises retardent volontairement la révélation de leurs innovations.",
               "mesuré": f"{len(prec_orgs)} organisations sur {len(has_other) or 1} montrent un thème qui bouge dans les articles/emplois/dépôts sans hausse du site (PRÉCOCE).",
               "verdict": "INCONNU : un décalage est mesurable, une intention ne l'est pas. Explications concurrentes : délai normal de publication, canaux différents (articles vs blog), équipes sans communication, bruit de classement par mots-clés.",
               "test_possible": "Suivre les signaux PRÉCOCE : si le site suit sous 180 jours dans la majorité des cas, c'est un délai d'annonce ; si le thème ne paraît jamais, c'est du bruit ou du secret. Le registre le mesure."},
           "cimetière": [
               {"idée": "Vendre des alertes fondées sur la seule hausse du site", "cause": "Test rétrospectif : 18 % de réussite contre 48 % pour les autres thèmes ; la hausse retombe.", "reviendrait_si": "un canal indépendant la confirme durablement"},
               {"idée": "Annoncer des produits secrets d'une entreprise", "cause": "Les données ne montrent pas les projets internes ; toute affirmation serait de la spéculation.", "reviendrait_si": "jamais comme affirmation ; seulement comme « écart observé »"}],
           "canaux": S["canaux"],
           "règle": "Une piste ne passe en « RÉELLE » qu'au premier prépaiement encaissé. Sans encaissement, elle reste HYPOTHÈSE.",
           "registre_revenu": "docs/data/signals/revenue.json (à remplir à la main : date, piste, action, euros encaissés)"}
    json.dump(out, open(os.path.join(DATA, "opportunities.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    rp = os.path.join(DATA, "signals", "revenue.json")
    if not os.path.exists(rp):
        json.dump({"entries": [], "format": {"date": "AAAA-MM-JJ", "piste": "thème", "action": "ce qui a été tenté", "encaissé_eur": 0}}, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps([(o["tag"], o["score"], o["invisibilité"]) for o in out["opportunités"]], ensure_ascii=False))


if __name__ == "__main__":
    main()
