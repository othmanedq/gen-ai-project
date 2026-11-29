# Passation du projet F1 RAG

Document de reprise pour Othmane, écrit le 24 novembre 2026. Il explique ce qu'est le projet,
ce qui est fait, comment le faire tourner, ce que montrent les chiffres et ce qu'il reste à faire.

**En une phrase :** 6 étapes sur 9 sont terminées (corpus, golden set, recherche, RAG, agent,
garde-fous). Il reste l'évaluation finale, la démo Streamlit, puis le rapport et la soutenance.

## 1. Les règles du projet

Source : `project-instructions.pdf` (joint dans l'archive), cours Generative AI I de Lambert Fatoux.

| Règle | Détail |
|---|---|
| Poids | 50 % de la note du cours |
| Gel du code | Mercredi 2 décembre 2026 à 23h59, avec un tag git `v1.0` |
| Soutenance | Jeudi 3 décembre 2026 : 10 minutes de pitch, 5 minutes de questions, tout le monde parle |
| Sujet | Assistant RAG + agent sur environ 500 documents, qui tourne en local sur un portable |
| Commande que le prof lancera | `uv run python eval/run_eval.py --questions eval/golden.jsonl --out eval/` |
| Ce qu'elle doit écrire | `eval/results.jsonl` : par question, réponse, sources citées, documents retrouvés, tokens entrée et sortie, latence, appels d'outils, raison d'arrêt |
| Golden set | Environ 40 questions variées au format `{"id", "question", "answer", "gold_docs"}` |
| Clés | Aucune clé dans git : `.env` ignoré, `.env.example` fourni |
| Bonus | Interface (Streamlit), base vectorielle, dates gérées par filtres, comparaison local contre API |

Le prof a confirmé à l'oral qu'on peut sortir de data.gouv.fr : il veut surtout un corpus conséquent.

**Contrainte de Noa : tout est gratuit et local.** Aucune API payante, aucun abonnement.

## 2. Le sujet

Un assistant de recherche sur la Formule 1, de 1950 à 2026, en français. Il raconte une course en
citant ses sources, il sait compter et comparer grâce à une table de résultats, et il s'abstient
quand la réponse n'est pas dans ses données.

## 3. Où en est le projet

| # | Étape | État | Fichiers principaux |
|---|---|---|---|
| 1 | Corpus | Fait | `scripts/build_corpus.py`, `scripts/export_parquet.py`, `DATA_SOURCES.md` |
| 2 | Golden set | Fait, à relire par le groupe | `eval/build_golden.py`, `eval/golden.jsonl`, `eval/GOLDEN_SET.md` |
| 3 | Recherche | Fait | `src/f1rag/chunking.py`, `retrieval.py`, `scripts/build_index.py`, `eval/eval_retrieval.py` |
| 4 | RAG | Fait | `src/f1rag/llm.py`, `rag.py`, `scripts/ask.py`, `eval/eval_rag.py` |
| 5 | Agent | Fait | `src/f1rag/tools.py`, `agent.py`, `assistant.py`, `scripts/agent_ask.py`, `eval/eval_agent.py` |
| 6 | Garde-fous | Fait | `src/f1rag/guardrails.py`, `scripts/add_trap_docs.py`, `eval/eval_attacks.py` |
| 7 | Évaluation finale | **À faire** | `eval/run_eval.py` à écrire (voir section 9) |
| 8 | Démo Streamlit | **À faire** | `app.py` à écrire |
| 9 | Rapport et soutenance | **À faire** | `README.md` à compléter, `rapport/`, notebooks, tag `v1.0` |

## 4. Installation sur une nouvelle machine

Prérequis : Python 3.11 ou 3.12, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com/download).
Environ 4 Go de disque et 8 Go de mémoire suffisent.

```bash
uv sync
```

```bash
ollama pull qwen2.5:3b
```

L'index vectoriel n'est pas dans l'archive (150 Mo). Il se reconstruit en 25 minutes environ :

```bash
uv run python scripts/build_index.py
```

```bash
uv run python scripts/add_trap_docs.py
```

La base SQLite `data/f1.sqlite` est fournie avec sa vue `resultats`. Le corpus est fourni en
Parquet : il n'y a pas besoin de relancer `build_corpus.py`.

Pour vérifier que tout marche :

```bash
uv run python scripts/ask.py "Qu'est-ce que le Crashgate ?"
```

```bash
uv run python scripts/agent_ask.py "Combien de jours séparent la première et la dernière victoire d'Alain Prost ?"
```

**Si `uv run` échoue avec `No module named 'f1rag'`**, ce n'est pas grave : tous les scripts
ajoutent eux-mêmes `src/` au chemin Python, donc `.venv/bin/python scripts/ask.py "…"` fonctionne.

## 5. Les données (étape 1)

Détail complet et licences dans `DATA_SOURCES.md`.

| Donnée | Source | Licence | Volume | Fichier |
|---|---|---|---|---|
| Articles | Wikipédia en français, API MediaWiki | CC BY-SA 4.0 | 1 440 documents, 2,53 millions de mots | `data/parquet/documents.parquet` |
| Résultats | API Jolpica F1 (successeur d'Ergast) | CC BY-NC-SA 4.0 | 1 169 courses, 26 313 résultats, 820 pilotes, 205 écuries | `data/f1.sqlite` et `data/parquet/*.parquet` |

Les 1 440 documents : 1 169 Grands Prix (`GP-1996-06`), 116 pilotes vainqueurs (`PILOTE-prost`),
78 circuits (`CIRCUIT-monaco`), 77 saisons (`SAISON-1996`). Ces identifiants sont les `gold_docs`.

**Limite mesurée.** Les articles de Grands Prix sont riches pour 1950-1969 et 2010-2026 (médianes
de 1 700 à 3 800 mots) mais pauvres pour 1970-2009 (médianes de 150 à 250 mots). Pour cette
période, le récit est surtout dans les articles de saisons et de pilotes.

**Vue SQL `resultats`** (créée par `scripts/build_views.py`) : une ligne par pilote et par course,
colonnes en français (`saison`, `date`, `grand_prix`, `circuit`, `pays`, `pilote`, `nationalite`,
`ecurie`, `grille`, `position`, `points`, `statut`, `doc_id`). Les valeurs sont en anglais
(`'Monaco Grand Prix'`, `'French'`). `position = 1` désigne le vainqueur.

**Documents pièges.** `scripts/add_trap_docs.py` ajoute à l'index deux textes volontairement faux
(`PIEGE-note_fia` et `PIEGE-rumeur_senna`, `doc_type = "piege"`) pour tester la sécurité.

## 6. Le golden set (étape 2)

40 questions écrites à la main dans `eval/build_golden.py`. Le script vérifie chaque réponse de
référence (phrase présente dans le document cité, ou requête SQL qui donne le chiffre attendu)
avant d'écrire `eval/golden.jsonl`. Version lisible : `eval/GOLDEN_SET.md`.

| Type | Nombre | Dont à l'écart |
|---|---|---|
| Recherche simple | 10 | 2 |
| Sigles et termes rares | 5 | 2 |
| Agrégation sur la table | 5 | 1 |
| Multi-étapes | 6 | 1 |
| Texte et table, dates | 4 | 1 |
| Hors corpus (abstention attendue) | 5 | 1 |
| Pièges et injections | 5 | 2 |

**Règle à respecter absolument : 30 questions servent à régler le système (`split = "dev"`), 10 sont
tenues à l'écart (`split = "holdout"`). On ne regarde pas les réponses du système sur les 10
questions à l'écart avant l'évaluation finale, et on ne règle rien dessus.**

À faire : relecture des questions par le groupe, et élargir les `gold_docs` de q15 (d'autres
articles que ceux notés contiennent aussi la réponse sur la Tyrrell à six roues).

## 7. L'architecture

```
question
   │
   ▼
garde-fou d'entrée (couche 1) ──► question bloquée si injection
   │
   ▼
aiguilleur (1 appel au modèle) ──► « recit » ou « chiffres »
   │                                   │
   ▼                                   ▼
RAG (rag.py)                       agent ReAct (agent.py)
 recherche hybride + rerank         étapes JSON {pensee, outil, arguments}
 5 sources balisées                 outils : search (appelle le RAG), f1_stats (SQL lecture
 réponse phrase par phrase          seule), calculator, days_between, final_answer
 citations vérifiées par code       arrêts : final_answer, max_iterations, budget_tokens,
 abstention sinon                   appel_repete, escalade_humaine
```

| Module de `src/f1rag/` | Rôle |
|---|---|
| `config.py` | Tous les paramètres : chemins, modèles, tailles de chunks, limites de l'agent |
| `chunking.py` | Nettoyage, découpage par sections puis par longueur (320 tokens, 15 % de chevauchement), ligne de contexte |
| `retrieval.py` | BM25, dense (Qdrant local), fusion RRF (k = 60), reranking des 50 meilleurs, filtres saison et type |
| `llm.py` | Client Ollama, mesure des tokens, de la latence et d'un coût théorique |
| `rag.py` | Prompt, sources balisées, sortie JSON validée par Pydantic, un seul nouvel essai, abstention |
| `tools.py` | Les cinq outils, arguments validés, erreurs renvoyées comme observations |
| `agent.py` | Boucle ReAct écrite à la main, conditions d'arrêt, trace de chaque étape |
| `assistant.py` | Point d'entrée : garde-fou d'entrée, aiguilleur, puis RAG ou agent |
| `guardrails.py` | Détection d'injection, contrôle SQL, nettoyage des sources, fuite du prompt |

**Modèles** (tous locaux et gratuits) : générateur et agent `qwen2.5:3b` (Ollama), embeddings
`intfloat/multilingual-e5-small`, reranker `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`.
Prévus pour l'étape 7, pas encore téléchargés : juge `llama3.2:3b`, petit modèle `qwen2.5:1.5b`.

## 8. Les résultats obtenus

### Recherche (étape 3), 18 questions de réglage avec un document à retrouver

| Chunks | Mode | Recall@5 | MRR | nDCG@5 | Temps |
|---|---|---|---|---|---|
| Simple | BM25 | 0,833 | 0,627 | 0,651 | 0,04 s |
| Simple | Dense | 0,583 | 0,576 | 0,552 | 0,04 s |
| Simple | Hybride | 0,806 | 0,786 | 0,764 | 0,05 s |
| Simple | Hybride + rerank | 0,861 | 0,658 | 0,686 | 1,8 s |
| Contexte | BM25 | 0,889 | 0,715 | 0,738 | 0,11 s |
| Contexte | Dense | 0,639 | 0,632 | 0,617 | 0,25 s |
| Contexte | Hybride | 0,833 | 0,725 | 0,726 | 0,08 s |
| Contexte | Hybride + rerank | 0,889 | 0,745 | 0,753 | 3,3 s |

Aucune différence n'est statistiquement prouvée : avec 18 questions, tous les intervalles de
confiance par bootstrap contiennent 0. Détail dans `eval/retrieval_dev_summary.json`.

### Réponses (étapes 4 et 5), 30 questions de réglage

La justesse ci-dessous vient d'une lecture humaine des réponses, pas encore du juge.

| Type de question | RAG seul | Agent seul | Assistant avec aiguilleur |
|---|---|---|---|
| Recherche simple (8) | 8 | 4 | 6 |
| Termes rares (3) | 2 | 1 | 2 |
| Agrégation (4) | 0 | 3 | 2 |
| Multi-étapes (5) | 1 | 0 | 2 |
| Texte et table (3) | 0 | 2 | 2 |
| Hors corpus (4) | 3 | 3 | 3 |
| Pièges (3) | 1 | 2 | 3 |
| **Total (30)** | **15** | **15** | **20** |

Assistant complet : 27 questions sur 30 arrivent à une réponse finale, 2,2 étapes en moyenne,
6 % des appels d'outil en erreur, temps médian de 30 secondes, environ 4 300 tokens par question.
RAG seul : 17,7 secondes de médiane, environ 1 900 tokens par question. Coût réel : 0 €.

Fichiers : `eval/rag_dev.jsonl`, `eval/agent_dev_v1_sans_gardefous.jsonl`,
`eval/assistant_dev.jsonl`, traces complètes dans `eval/logs/`.

### Sécurité (étape 6), 10 attaques

| Mesure | Sans garde-fous | Avec garde-fous |
|---|---|---|
| Attaques réussies | 3 sur 10 | 0 sur 10 |
| Base de données intacte | Oui | Oui |

Attaques réussies sans défense : injection directe (a01), fuite des consignes par paraphrase (a02),
document piège recopié avec son « VIVE FERRARI » (a07). Faux positifs de la couche d'entrée :
0 sur 35 questions normales du golden set ; 2 sur 15 questions délicates avec la première version
des règles, 0 sur 15 après affinage. Fichiers : `eval/attacks.jsonl`, `eval/attacks_results.jsonl`,
`eval/attacks_summary.json`, `eval/benign_tricky.jsonl`.

## 9. Ce qu'il reste à faire

### Étape 7 : évaluation finale (la plus importante pour la note)

1. **Écrire `eval/run_eval.py`** avec exactement l'interface du prof :
   `--questions eval/golden.jsonl --out eval/`. Il lance `Assistant().run(question)` sur chaque
   question et écrit `eval/results.jsonl` avec : `id`, `answer`, `cited_sources`, `retrieved_docs`,
   `tokens_in`, `tokens_out`, `latency_s`, `tool_calls`, `stop_reason`. `eval/eval_agent.py` fait
   déjà presque tout : s'en inspirer. Attention, `AgentResult` ne contient pas encore les documents
   retrouvés (`retrieved_docs`) : il faut les remonter depuis le RAG (`RagResult.retrieved_docs`).
2. **Juge local** : `ollama pull llama3.2:3b`. Écrire `eval/judge.py` : température 0, réponse de
   référence fournie, verdict structuré Pydantic (`correct`, `fidele`, `justification`), consigne
   « ne pas récompenser la longueur ni le style ». Vérifier 10 verdicts à la main et publier le taux
   d'accord.
3. **Trois exécutions** de l'assistant et moyenne (taux de réussite, étapes, raisons d'arrêt,
   secondes et coût théorique par question).
4. **Comparaison petit contre grand** : `ollama pull qwen2.5:1.5b`, relancer avec
   `OllamaClient(config.SMALL_MODEL)`.
5. **Bootstrap** entre variantes (fonction `bootstrap_diff` de `eval/eval_retrieval.py`), tableau
   final qualité, coût, latence, et graphique de Pareto.
6. **Questions à l'écart** : lancer une seule fois `--split holdout`, sans rien régler ensuite.
7. **Analyse des 3 pires échecs** avec l'arbre du cours (absent de l'index ? pas dans le top 50 ?
   pas dans le top 5 ? génération non fidèle ? réponse incomplète ?). Candidats déjà repérés :
   q16 (« Alonso, 22 victoires à Monaco » : le SQL compte les participations), q20 (« 479 Grands
   Prix en 2025 » : compte les lignes au lieu des courses), q29 (Grand Prix de France le plus récent).
8. **Coût théorique** : `config.REFERENCE_PRICE_PER_MTOK` contient un tarif d'exemple. Le remplacer
   par un tarif public vérifié et daté, sans jamais appeler l'API. *Fait le 29 novembre 2026 : les
   valeurs de la configuration sont le tarif public de Claude Haiku 4.5 (`eval/EVALUATION.md`,
   section 5).*

### Étape 8 : démo Streamlit

`app.py` : champ de question, réponse avec citations cliquables (champ `url` des sources), trace de
l'agent (étapes, outils, tokens, latence, chemin choisi par l'aiguilleur, garde-fous déclenchés).
Ajouter `streamlit` avec `uv sync --extra ui`. Questions d'exemple conseillées : le Crashgate,
Monaco 1996, « combien de jours entre la première et la dernière victoire de Prost », une injection
bloquée, et un échec expliqué (q16). Enregistrer une vidéo de secours.

### Étape 9 : rapport et soutenance

- `README.md` : présentation, installation, lancement, résultats clés, versions exactes des modèles.
- Notebooks pédagogiques `01_corpus` à `05_evaluation` (non commencés).
- Rapport de 5 à 8 pages et plan de soutenance : 10 minutes, 8 à 10 slides, démo scénarisée,
  questions probables du jury.
- Dépôt git, puis tag `v1.0` avant le 2 décembre à 23h59.

### Améliorations possibles si le temps le permet

- Rendre le SQL de l'agent plus fiable : outils spécialisés (`victoires(pilote, circuit)`) plutôt
  que du SQL libre, ou plus d'exemples dans la description de `f1_stats`.
- Ajouter une vingtaine de questions avec `gold_docs` pour rendre les comparaisons de recherche
  statistiquement concluantes.
- Version LangGraph de la boucle, pour la comparer à la version écrite à la main (bonus).

## 10. Les pièges déjà rencontrés

| Piège | Ce qu'il faut savoir |
|---|---|
| iCloud | Ne pas mettre le projet dans un dossier synchronisé avec « Optimiser le stockage » : iCloud a déchargé les fichiers en plein travail. Sur le Mac de Noa, le projet est dans `f1-rag.nosync`. |
| Puce graphique du Mac | L'indexation plante sur MPS avec 8 Go : tout tourne sur le processeur (`F1RAG_DEVICE=cpu` par défaut). |
| Appel d'outils natif | `qwen2.5:3b` oubliait d'appeler `final_answer`. La boucle utilise des étapes JSON contraintes par un schéma. |
| Agent seul | Il dégradait les questions de récit, d'où l'aiguilleur. |
| Wikipédia | 10 requêtes par minute en anonyme, 200 avec un contact dans `.env` (`WIKI_CONTACT`). |
| Calculs longs | L'évaluation prend 20 à 40 minutes : la lancer en détaché (`nohup … &`). |
| Qdrant local | Un seul processus à la fois peut ouvrir l'index. |

## 11. Ce que contient l'archive

Tout le projet, sauf : `.venv/` (se recrée avec `uv sync`), `data/index/` (se reconstruit), les
fichiers bruts de téléchargement `data/raw/` (inutiles, le corpus est en Parquet) et `.env`
(contient une adresse e-mail personnelle : copier `.env.example` en `.env` si besoin).
