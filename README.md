# Atlas des IA

Un seul moteur qui cartographie **tout ce qui existe publiquement** chez 26 organisations : Anthropic, OpenAI, Google IA, Meta IA, xAI / Grok, DeepSeek, Mistral, Hugging Face, Qwen, Cohere, Perplexity ; grandes entreprises (Microsoft, NVIDIA, Amazon, Apple, IBM, Databricks) ; open source (PyTorch, TensorFlow, AI2, Ollama, Stability AI, Together AI, LangChain, EleutherAI, vLLM) (une organisation = un fichier dans `crawler/profiles/`). Pour Anthropic : site, recherche, conférences, documentation API, Claude Code, MCP, centre d'aide, académie, blogs d'alignement / red team / circuits, pages légales, carrières, liens externes (GitHub, réseaux).

> Index **non officiel**, construit uniquement sur des données publiques (sitemaps + pages hub). Aucune affiliation avec Anthropic.

## Ce qu'il y a dedans

| Fichier | Rôle |
|---|---|
| `crawler/atlas.py` | Moteur : collecte, **fusion**, enrichissement, export. Python seul, zéro dépendance. |
| `crawler/profiles/*.json` | Une organisation = un profil (sitemaps, pages hub, libellés). Ajouter un fichier = ajouter une carte. |
| `docs/data/<id>/atlas.json` | Base complète, toutes langues, 1 URL par ligne (diff Git lisible). |
| `docs/data/<id>/atlas.view.json` | Version compacte (anglais) pour le téléphone. |
| `docs/data/<id>/changelog.json` | Journal de chaque collecte : nouvelles / modifiées / disparues pages. |
| `docs/data/<id>/llms.txt` | Index lisible par une IA (conférences + pages par site). |
| `docs/index.html` | La carte interactive (constellation, conférences, recherche, nouveautés). |
| `.github/workflows/atlas.yml` | **Mise à jour automatique** chaque jour. |

## Analyse comparée (`crawler/landscape.py`)

Produit `docs/data/landscape.json` à partir des données collectées : technologies communes, thèmes délaissés ou en recul, tendances, différences de stratégie, pistes de marché (**hypothèses**). Garde-fous : une organisation dont les pages n'ont pas de vraie date de publication voit ses tendances déclarées *inconnues* ; les descriptions répétées sur toutes les pages d'un site sont ignorées ; les limites sont affichées dans l'onglet Analyse.

## Signaux précoces (`crawler/signals.py`)

Détecte les virages stratégiques en croisant des canaux indépendants : pages du site (communication), offres d'emploi (Greenhouse/Ashby), publications (OpenAlex). Classement CONFIRMÉ / PRÉCOCE / COMMUNICATION / NON VÉRIFIÉ ; **registre de prédictions** (`docs/data/signals/ledger.json`, jamais modifié sauf résolution à 180 jours) ; **test rétrospectif** de la règle « le site monte ». Non réalisés : brevets (clé requise), dépôts GitHub (à tester dans Actions).

## Opportunités (`crawler/opportunities.py`)

Classe les thèmes où un signal précoce existe alors que peu d'acteurs en parlent, puis associe à chacun un **test de revenu** : prépaiement encaissé sous 21 jours, sinon la piste est écartée. Prouvé (données) et hypothèse (acheteur, prix, probabilité) sont séparés. Le registre d'encaissements est `docs/data/signals/revenue.json`. Le canal GitHub est codé mais non testé hors GitHub Actions ; brevets non réalisés (clé d'API requise).

## Fusion + mise à jour automatique

Chaque exécution :
1. relit les sitemaps officiels et les pages hub (conférences paginées, alignement, red team, circuits…) ;
2. **fusionne** avec la base : garde la date de première vue, détecte nouveau / modifié ;
3. ne marque une page « disparue » qu'après 3 absences consécutives, et **jamais** si sa source était en panne ;
4. enrichit par lots (vrais titres, descriptions, dates des conférences) : la base s'améliore à chaque passage ;
5. enregistre le tout dans `docs/` (commit automatique uniquement s'il y a un changement).

## Utiliser

```bash
python3 crawler/atlas.py run --profile openai --enrich 1500   # (anthropic, openai, google, meta)
# collecte + fusion + enrichissement
python3 -m http.server -d docs 8000           # puis ouvrir http://localhost:8000
```

Sur GitHub : fusionner la branche dans `main`, puis *Settings → Pages → Branch `main`, dossier `/docs`* pour obtenir une URL ouvrable sur téléphone. L'action planifiée ne tourne que sur la branche par défaut.

## Limites connues

- Microsoft : seules les rubriques IA de news/blogs sont suivies (filtre par mots du lien) ; `microsoft.com/research` et `aws.amazon.com` ne sont pas couverts. IBM : les 82 000 fiches de publications sont exclues ; Amazon Science : pages auteurs/tags exclues.

- `x.ai` : son `robots.txt` autorise `Allow: /`. Un HTTP 403 peut apparaître pour certains agents à cause d'un filtrage anti-bot, ce n'est pas une interdiction robots.txt. Le domaine redirige vers spacexsi.com (rachat de xAI par SpaceX le 2 février 2026). Couverture actuelle : `docs.x.ai` et `grok.com`. Hugging Face : modèles/datasets/spaces exclus (millions de pages).
- Thèmes attribués par mots-clés : indicatifs, pas des mesures exactes.
- `ai.meta.com` : son `robots.txt` autorise `User-agent: *` (avec quelques `Disallow` de chemins). L'accueil a répondu HTTP 200 le 7 décembre 2026 ; l'ancienne mention d'un refus robots en 403 était inexacte. `chatgpt.com` ne renvoie aucun lien.
- Google : `research.google` (publications) pèse ~21 000 pages et domine la carte ; le blog Google est filtré sur les rubriques IA.
- Les pages rendues côté navigateur (JavaScript) sans sitemap ne sont vues que via les liens des pages hub.
- Les titres des pages non anglaises viennent du nom d'URL tant qu'elles ne sont pas enrichies (enrichissement limité à l'anglais).
- Les liens vers `github.com/anthropics` ne sont pris que s'ils figurent dans les pages hub ; les dépôts ne sont pas listés un à un.

## Mise à jour : canaux, test sur le passé, résumé
- **Test sur le passé** : 4 dates d'émission décalées de 90 jours (fenêtres recouvrantes). Résultat actuel : le site seul ne prédit rien de mesurable (signal 29 % contre témoin 30 %).
- **Canal modèles Hugging Face** : modèles publiés sur 90 jours contre 90 jours précédents, pour 19 organisations.
- **Précision des thèmes** : audit manuel de 80 étiquettes (54 correctes, 67,5 %), voir `docs/data/signals/tag_audit.json`.
- **Résumé quotidien** : `crawler/digest.py` écrit `docs/data/digest.md` et `digest.json` (lecture seule, rien n'est envoyé).

## Référencement
URL de base : https://haynbroit-alt.github.io/Anth/ . `docs/robots.txt` et `docs/sitemap.xml` (généré par `crawler/offres.py`) restent sous `/Anth/`. Un `robots.txt` et un index de sitemaps à la racine de `haynbroit-alt.github.io` pointent vers ce sitemap, pour que les robots le découvrent. Pages d'offres : `docs/offres/`, générées par `python3 crawler/offres.py`.
