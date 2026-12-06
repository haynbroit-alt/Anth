# Canal « brevets » : brevets US accordés par organisation

**Note pour Claude.** Ce dossier ajoute un quatrième canal indépendant à l'Atlas (après site, emploi, articles) : les brevets d'utilité accordés par l'USPTO aux organisations suivies. Il n'est pas encore branché dans `crawler/signals.py` ; il est prêt à l'être (voir « Comment l'utiliser »).

## Contenu
- `<org>.json` (un par dossier de `docs/data/`) : `brevets_total`, `brevets_ia_total`, `par_annee`, `par_annee_ia`, `themes_par_annee` (thèmes de l'Atlas, approximation par classes CPC), `top_cpc_sous_classes`, `titres_recents_ia` (25 derniers brevets IA : date, numéro, titre), `dernier_brevet`, `note`.
- `index.json` : résumé et couverture. `assignees_matched.json` : noms d'assignés retenus par organisation (pour audit).
- Reconstruction : `python crawler/brevets.py --fetch --raw <dossier>` (télécharge ~1,3 Go) puis `python crawler/brevets.py --raw <dossier>` (~2 min, Python standard, aucune dépendance).

## Source
Tables officielles PatentsView (USPTO) `g_patent`, `g_assignee_disambiguated`, `g_cpc_current`, version du 9 décembre 2025.
PatentsView a migré vers l'Open Data Portal le 20 mars 2026 : l'API PatentSearch (search.patentsview.org) est suspendue, et les téléchargements actuels exigent un compte USPTO.gov. Les fichiers utilisés ici sont des **copies publiques archivées** (Wayback Machine, 9 janv. 2026) des fichiers officiels, donc sans clé ni compte. Pour des données plus récentes : télécharger les mêmes tables sur https://data.uspto.gov/bulkdata/datasets/pvgpatdis avec un compte USPTO.gov, les poser dans un dossier et relancer le script avec `--raw`.

## Couverture [mesuré]
- Brevets d'utilité accordés du 2010-01-01 au **2025-09-30** (dernier brevet des fichiers). L'année 2025 est partielle (jusqu'au 30 sept.).
- Organisation reconnue par le **nom de l'assigné** (expressions dans `ORGS`). Total = brevets d'utilité depuis 2010 ; « IA » = au moins une classe CPC G06N, G06F40, G06F18, G06V ou G10L.

| Organisation | Brevets | dont IA | Dernier accordé |
|---|---|---|---|
| ibm | 105822 | 14897 | 2025-09-30 |
| microsoft | 38458 | 7507 | 2025-09-30 |
| apple | 32583 | 2894 | 2025-09-30 |
| google | 29192 | 8342 | 2025-09-30 |
| amazon | 21303 | 4305 | 2025-09-30 |
| meta | 9212 | 1911 | 2025-09-30 |
| nvidia | 4472 | 687 | 2025-09-30 |
| qwen | 2506 | 508 | 2025-09-30 |
| databricks | 92 | 8 | 2025-09-30 |
| openai | 22 | 20 | 2025-09-30 |
| allenai | 2 | 2 | 2022-09-13 |
| anthropic | 2 | 1 | 2025-09-30 |
| cohere | 0 | 0 | - |
| deepseek | 0 | 0 | - |
| eleuther | 0 | 0 | - |
| huggingface | 0 | 0 | - |
| langchain | 0 | 0 | - |
| mistral | 0 | 0 | - |
| ollama | 0 | 0 | - |
| perplexity | 0 | 0 | - |
| pytorch | 0 | 0 | - |
| stability | 0 | 0 | - |
| tensorflow | 0 | 0 | - |
| together | 0 | 0 | - |
| vllm | 0 | 0 | - |
| xai | 0 | 0 | - |

Organisations à 0 brevet (cohere, deepseek, eleuther, huggingface, langchain, mistral, ollama, perplexity, stability, together, xai) ou sans dépôt propre (pytorch, tensorflow = Google, vllm) : le canal est **vide**, ce n'est pas un signal « plat ». Il n'est utilisable que pour les ~8 organisations à gros volume (microsoft, ibm, google, amazon, apple, nvidia, meta, qwen) ; databricks (92), openai (22), anthropic (2) et allenai (2) sont trop petits pour des tendances.

## Limites
- **Retard de ~18 mois** entre dépôt et publication : un brevet accordé en 2025 reflète des choix de 2022-2023. Ce canal mesure une stratégie passée, pas un virage récent. Les derniers mois sont incomplets.
- Amazon, Apple, Microsoft, IBM, Google, Meta, Alibaba déposent sur toute leur activité : utiliser la part IA et les thèmes, pas le total.
- Les thèmes sont une approximation par classes CPC (`THEME_CPC`), pas un jugement sur le contenu ; ils se recoupent. `interprétabilité` et `sécurité-ia` n'ont pas de classe CPC fiable et sont absents.
- Google exclut « Google Technology Holdings » (anciens brevets Motorola). Alibaba est compté comme proxy de Qwen. Les filiales aux noms différents ne sont pas captées.
- Pas de brevets en attente de publication ni de demandes (pre-grant) ; pas de familles internationales.
- Mesure de précision de l'appariement : non faite au-delà de la relecture manuelle de `assignees_matched.json`.

## Comment l'utiliser comme canal « brevets »
1. Pour chaque organisation et thème, calculer la part annuelle `themes_par_annee[thème][année] / par_annee[année]`, comme pour le canal site.
2. Un mouvement n'est valable que sur une organisation à gros volume, avec une hausse de part sur 2 années consécutives ; le comparer à son propre historique, pas à d'autres organisations.
3. Dans `crawler/signals.py`, traiter ce canal comme **retardé** : il peut confirmer un signal « emploi/articles » mais ne doit pas en déclencher un seul. Enregistrer chaque prédiction dans le registre comme les autres.
4. Tant que le test rétrospectif du canal n'est pas fait, le présenter comme « non vérifié ».
