# Atlas Anthropic

Un seul objet qui relie **tout ce qui existe publiquement chez Anthropic** : site, recherche, conférences, documentation API, Claude Code, MCP, centre d'aide, académie, blogs d'alignement / red team / circuits, pages légales, carrières, liens externes (GitHub, réseaux).

> Index **non officiel**, construit uniquement sur des données publiques (sitemaps + pages hub). Aucune affiliation avec Anthropic.

## Ce qu'il y a dedans

| Fichier | Rôle |
|---|---|
| `crawler/atlas.py` | Moteur : collecte, **fusion**, enrichissement, export. Python seul, zéro dépendance. |
| `docs/atlas.json` | Base complète, toutes langues, 1 URL par ligne (diff Git lisible). |
| `docs/atlas.view.json` | Version compacte (anglais) pour le téléphone. |
| `docs/changelog.json` | Journal de chaque collecte : nouvelles / modifiées / disparues pages. |
| `docs/llms.txt` | Index lisible par une IA (conférences + pages par site). |
| `docs/index.html` | La carte interactive (constellation, conférences, recherche, nouveautés). |
| `.github/workflows/atlas.yml` | **Mise à jour automatique** chaque jour. |

## Fusion + mise à jour automatique

Chaque exécution :
1. relit les sitemaps officiels et les pages hub (conférences paginées, alignement, red team, circuits…) ;
2. **fusionne** avec la base : garde la date de première vue, détecte nouveau / modifié ;
3. ne marque une page « disparue » qu'après 3 absences consécutives, et **jamais** si sa source était en panne ;
4. enrichit par lots (vrais titres, descriptions, dates des conférences) : la base s'améliore à chaque passage ;
5. enregistre le tout dans `docs/` (commit automatique uniquement s'il y a un changement).

## Utiliser

```bash
python3 crawler/atlas.py run --enrich 1500   # collecte + fusion + enrichissement
python3 -m http.server -d docs 8000           # puis ouvrir http://localhost:8000
```

Sur GitHub : fusionner la branche dans `main`, puis *Settings → Pages → Branch `main`, dossier `/docs`* pour obtenir une URL ouvrable sur téléphone. L'action planifiée ne tourne que sur la branche par défaut.

## Limites connues

- Les pages rendues côté navigateur (JavaScript) sans sitemap ne sont vues que via les liens des pages hub.
- Les titres des pages non anglaises viennent du nom d'URL tant qu'elles ne sont pas enrichies (enrichissement limité à l'anglais).
- Les liens vers `github.com/anthropics` ne sont pris que s'ils figurent dans les pages hub ; les dépôts ne sont pas listés un à un.
