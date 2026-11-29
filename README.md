# F1 RAG

Assistant de recherche sur la Formule 1 (1950-2026), en français, 100 % local et gratuit.
Il raconte une course en citant ses sources (RAG), il compte et compare grâce à une table de
résultats (agent avec outils), et il s'abstient quand la réponse n'est pas dans ses données.

Projet du cours Generative AI I (Albert School). Résultats chiffrés : [eval/EVALUATION.md](eval/EVALUATION.md).
Sources et licences des données : [DATA_SOURCES.md](DATA_SOURCES.md). Historique de reprise du projet : [PASSATION.md](PASSATION.md).

## En bref

| | |
|---|---|
| Corpus | 1 440 articles de Wikipédia en français (1 169 Grands Prix, 116 pilotes vainqueurs, 78 circuits, 77 saisons), 2,53 millions de mots, découpés en 18 897 chunks |
| Table | 1 169 courses du 13 mai 1950 au 8 novembre 2026, 26 313 résultats (API Jolpica F1), dans `data/f1.sqlite` |
| Recherche | BM25 + dense (Qdrant en local) fusionnés par RRF, puis reranking par cross-encoder ; filtres par saison et par type de document |
| Réponse | Un aiguilleur envoie les questions de récit vers le RAG (réponse JSON citée, validée par Pydantic) et les questions de calcul vers un agent ReAct (SQL en lecture seule, calcul de dates, calculatrice) |
| Sécurité | Garde-fous en 4 couches : entrée, passages retrouvés, sortie, actions en lecture seule |
| Mesures | Tokens, latence, appels d'outils, raison d'arrêt et coût théorique pour chaque réponse ; coût réel 0 € |

## Modèles (versions exactes)

| Rôle | Modèle | Version |
|---|---|---|
| Générateur, aiguilleur et agent | `qwen2.5:3b` (Ollama) | empreinte `357c53fb659c` |
| Juge de l'évaluation | `llama3.2:3b` (Ollama), d'une autre famille que le générateur | empreinte `a80c4f17acd5` |
| Comparaison petit modèle | `qwen2.5:1.5b` (Ollama) | empreinte `65ec06548149` |
| Embeddings (384 dimensions) | `intfloat/multilingual-e5-small` (Hugging Face) | révision `614241f622f53c4eeff9890bdc4f31cfecc418b3` |
| Reranking | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (Hugging Face) | révision `1427fd652930e4ba29e8149678df786c240d8825` |

Testé avec Ollama 0.40.18, Python 3.12.13, uv 0.11.7, torch 2.15.0, sentence-transformers 6.3.0,
qdrant-client 1.20.0, rank-bm25 0.2.2 et pydantic 2.14.3, sur un MacBook M1 à 8 Go de mémoire
(tout tourne sur le processeur). Les versions des paquets Python sont figées dans `uv.lock`.

## Installation

Prérequis : Python 3.11 ou 3.12, [uv](https://docs.astral.sh/uv/) et [Ollama](https://ollama.com/download).
Prévoir environ 7 Go de disque (modèles compris) et 8 Go de mémoire.

```bash
uv sync
ollama pull qwen2.5:3b          # générateur (obligatoire)
ollama pull llama3.2:3b         # juge (seulement pour eval/judge.py)
ollama pull qwen2.5:1.5b        # seulement pour la comparaison petit / grand modèle
```

L'index de recherche n'est pas dans le dépôt : il se reconstruit à partir du corpus fourni
(`data/parquet/documents.parquet`). Compter 17 à 25 minutes sur un portable, plus le premier
téléchargement des deux modèles Hugging Face (environ 470 Mo chacun).

```bash
uv run python scripts/build_index.py     # découpage, embeddings, index Qdrant (data/index/)
uv run python scripts/add_trap_docs.py   # ajoute les 2 documents pièges des tests de sécurité
```

Une fois les modèles téléchargés, `HF_HUB_OFFLINE=1` devant les commandes évite tout appel réseau
(utile sur une connexion instable). La base `data/f1.sqlite` et sa vue `resultats` sont fournies.

## Utilisation

```bash
uv run python scripts/assistant_ask.py "Combien de Grands Prix Michael Schumacher a-t-il gagnés en carrière ?"   # assistant complet
uv run python scripts/ask.py "Qu'est-ce que le Crashgate ?"                       # RAG seul
uv run python scripts/agent_ask.py "Combien de jours séparent la première et la dernière victoire d'Alain Prost ?"
```

`scripts/assistant_ask.py` suit le même chemin que l'évaluation : garde-fou d'entrée, aiguilleur,
puis RAG ou agent. Il affiche le chemin choisi, chaque étape et la réponse.

**Démo.** `demo/index.html` s'ouvre dans un navigateur, sans connexion : la page rejoue quatre
réponses enregistrées du système (`eval/runs/dev_apres`), avec leur trace, leurs sources et leur
coût. Les touches 1 à 4 lancent les exemples. Pour une question posée en direct, utiliser
`scripts/assistant_ask.py` ci-dessus.

## Évaluation

```bash
uv run python eval/run_eval.py --questions eval/golden.jsonl --out eval/
```

Écrit `eval/results.jsonl` (par question : réponse, sources citées, documents retrouvés, tokens
d'entrée et de sortie, latence, appels d'outils, raison d'arrêt), `eval/results_summary.json` et les
traces complètes dans `eval/logs/results_traces.jsonl`. Environ 15 minutes pour les 40 questions sur un portable de 8 Go (13 min 17 s pour le run de contrôle).
Avant de lancer quoi que ce soit, le script vérifie que l'index, les documents pièges et le modèle
sont présents, et indique la commande à lancer sinon.

Cette commande passe aussi les 10 questions tenues à l'écart (`split = "holdout"`). Pour régler le
système, utiliser `--split dev --out eval/runs/<nom>/`. `--model qwen2.5:1.5b` relance la même
évaluation avec un autre modèle.

```bash
uv run python eval/judge.py --results eval/results.jsonl --human-sheet    # verdicts + fiche humaine
uv run python eval/eval_retrieval.py --split dev                          # recherche seule, sans LLM
```

Le juge et l'évaluation ne doivent pas tourner en même temps (deux modèles de 3 milliards de
paramètres ne tiennent pas dans 8 Go), et l'index Qdrant local n'accepte qu'un processus à la fois.

## Organisation

```
src/f1rag/     config, chunking, retrieval, llm, rag, tools, agent, assistant, guardrails
scripts/       construction du corpus, de l'index et des documents pièges ; questions en ligne de commande
eval/          golden set (40 questions), run_eval.py, juge, évaluations de la recherche, du RAG, de l'agent et des attaques
data/          corpus (Parquet), table de résultats (SQLite) ; index et chunks reconstruits localement
```

## Équipe

| Partie | Responsable |
|---|---|
| Agent et évaluation finale | Othmane |
| Corpus, coût et modèles, README | Noa |
| Recherche | Eyal |
| Garde-fous et risques résiduels | Elie |
| Démo | Gabriel |

## Licences des données

Textes de Wikipédia sous CC BY-SA 4.0 (chaque citation renvoie à la version exacte de l'article) ;
résultats Jolpica F1 sous CC BY-NC-SA 4.0, usage non commercial uniquement. Détail dans
[DATA_SOURCES.md](DATA_SOURCES.md).
