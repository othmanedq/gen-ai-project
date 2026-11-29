# Recherche

Partie d'Eyal. Code : `src/f1rag/chunking.py`, `src/f1rag/retrieval.py`, `scripts/build_index.py`,
paramètres dans `src/f1rag/config.py`, évaluation dans `eval/eval_retrieval.py`.

## 1. Rôle dans le système

La recherche choisit les 5 passages que le modèle de langage lira avant de répondre. Si le bon
passage n'est pas dans ces 5, le meilleur générateur du monde ne peut pas répondre juste. C'est
pourquoi on la mesure seule, sans modèle de langage, avant de juger les réponses (« recall avant
faithfulness »).

## 2. Découpage du corpus (chunking)

| Paramètre | Valeur | Pourquoi |
|---|---|---|
| Découpage | D'abord par sections de l'article, puis par longueur | Un chunk ne mélange pas deux sujets |
| Taille cible | 320 tokens | Le modèle d'embedding lit 512 tokens au maximum : on garde de la place pour la ligne de contexte et le préfixe |
| Chevauchement | 48 tokens (15 %) | Une phrase coupée en fin de chunk se retrouve au début du suivant |
| Taille minimale | 20 tokens | En dessous, le morceau est trop pauvre pour être retrouvé |
| Sections retirées | Notes, références, liens externes, bibliographie, voir aussi | Aucun contenu utile pour répondre |
| Doublons | Supprimés (empreinte MD5 du texte) | Évite d'occuper deux places du top 5 avec le même texte |

Résultat : **1 440 documents donnent 18 897 chunks**, 251 tokens en médiane (13 465 chunks de
Grands Prix, 2 570 de pilotes, 2 402 de saisons, 460 de circuits).

Deux variantes sont indexées pour être comparées :
- **simple** : le texte du chunk seul ;
- **contexte** : le texte précédé d'une ligne qui dit d'où il vient, par exemple
  `Grand Prix : Grand Prix automobile de Monaco 1996 | saison 1996 | section : Course`.
  Un passage qui dit « il prend la tête au 40e tour » devient retrouvable par la question
  « Monaco 1996 », alors que ni le nom de la course ni l'année ne sont dans le passage lui-même.

## 3. Les quatre modes de recherche

| Mode | Principe | Réglages |
|---|---|---|
| **BM25** | Mots exacts, pondérés par leur rareté dans le corpus (`rank_bm25`, BM25Okapi) | Minuscules sans accents (« Räikkönen » = « raikkonen »), mots vides français retirés, nombres gardés (années, numéros). 50 meilleurs |
| **Dense** | Sens de la phrase : la question et les chunks deviennent des vecteurs, on prend les plus proches | `intfloat/multilingual-e5-small` (384 dimensions, multilingue), préfixes `query:` et `passage:` exigés par ce modèle, vecteurs normalisés donc produit scalaire = cosinus, base Qdrant en local. 50 meilleurs |
| **Hybride** | Fusion des deux listes par **Reciprocal Rank Fusion** | Score d'un chunk = somme de 1 / (60 + rang) sur les deux listes |
| **Hybride + rerank** | Les 50 meilleurs de l'hybride sont relus par un **cross-encoder**, qui lit la question et le passage ensemble, puis reclassés | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (multilingue), 512 tokens maximum. On garde les 5 meilleurs |

**Pourquoi l'hybride.** BM25 est imbattable sur les noms propres, les années et les termes rares
(« Crashgate », « Multi 21 »), mais ne comprend pas les reformulations. Le dense comprend le sens
mais confond facilement deux pilotes ou deux saisons proches. Les deux se complètent.

**Pourquoi RRF.** Les scores BM25 (sans borne) et les scores cosinus (entre -1 et 1) ne sont pas
comparables. RRF n'utilise que les **rangs**, donc pas besoin de les normaliser. Avec k = 60, un
chunk classé 1er dans les deux listes obtient 2/61 = 0,033 ; un chunk 1er dans une seule liste
obtient 1/61 = 0,016. Un document bien placé par les deux méthodes passe donc devant. k = 60 est
la valeur de l'article d'origine (Cormack et al., 2009) : elle évite qu'un seul 1er rang écrase tout.

**Pourquoi le rerank.** BM25 et le dense encodent la question et le passage séparément (rapide,
mais approximatif). Le cross-encoder les lit ensemble : plus précis, mais trop lent pour 18 897
chunks. On ne l'applique donc qu'aux 50 meilleurs candidats.

**Filtres.** Saison et type de document (`grand_prix`, `pilote`, `saison`, `circuit`) sont
appliqués avant le classement, dans BM25 comme dans Qdrant.

## 4. Protocole d'évaluation

- Questions du golden set qui ont un document de référence : **18 de réglage (dev)** et **7 tenues
  à l'écart (holdout)**. Les questions d'agrégation et hors corpus n'ont pas de document à retrouver.
- Mesure au niveau des **documents** : on récupère 30 chunks et on garde les 5 premiers documents
  distincts.
- Trois métriques :
  - **Recall@5** : part des documents de référence présents dans les 5 premiers ;
  - **MRR** : 1 / rang du premier bon document (1 s'il est premier, 0,5 s'il est deuxième...) ;
  - **nDCG@5** : comme le recall, mais un bon document placé haut compte plus.
- Comparaisons par **bootstrap apparié** (10 000 tirages, intervalle de confiance à 95 %) :
  si l'intervalle de la différence contient 0, on ne conclut pas.

## 5. Résultats sur les 18 questions de réglage

Ces chiffres viennent de `eval/retrieval_dev_summary.json`, mesurés sur l'index **sans** les deux
documents pièges, ajoutés plus tard pour tester les garde-fous. Sur l'index déployé, avec les
pièges (`eval/retrieval_dev_avec_pieges_summary.json`, repris dans `eval/EVALUATION.md`,
section 2), le Recall@5 ne change dans aucun mode. Le MRR du mode retenu passe de 0,745 à 0,708,
et le rerank prend 1,7 s par question au lieu de 3,3 s.

| Chunks | Mode | Recall@5 | MRR | nDCG@5 | Temps |
|---|---|---|---|---|---|
| Simple | BM25 | 0,833 | 0,627 | 0,651 | 0,04 s |
| Simple | Dense | 0,583 | 0,576 | 0,552 | 0,04 s |
| Simple | Hybride | 0,806 | 0,786 | 0,764 | 0,05 s |
| Simple | Hybride + rerank | 0,861 | 0,658 | 0,686 | 1,8 s |
| Contexte | BM25 | 0,889 | 0,715 | 0,738 | 0,11 s |
| Contexte | Dense | 0,639 | 0,632 | 0,617 | 0,25 s |
| Contexte | Hybride | 0,833 | 0,725 | 0,726 | 0,08 s |
| **Contexte** | **Hybride + rerank** | **0,889** | **0,745** | **0,753** | 3,3 s |

Recall@5 par type de question (variante contexte) :

| Type | BM25 | Dense | Hybride | Hybride + rerank |
|---|---|---|---|---|
| Simple | 1,00 | 0,75 | 1,00 | 1,00 |
| Termes rares | 0,83 | 0,50 | 0,83 | 0,83 |
| Multi-étapes | 0,83 | 0,33 | 0,50 | 0,83 |
| Texte et table | 0,50 | 0,50 | 0,50 | 0,50 |
| Pièges | 1,00 | 1,00 | 1,00 | 1,00 |

Ce qu'on en retient :
- **La ligne de contexte aide** dans 3 modes sur 4 (BM25 passe de 0,651 à 0,738 de nDCG@5, le
  rerank de 0,686 à 0,753) ; seul l'hybride sans rerank fait un peu mieux sans elle.
- **Le dense seul est le plus faible** (Recall@5 de 0,639), surtout sur les termes rares et les
  questions multi-étapes : un petit modèle de 384 dimensions distingue mal « Grand Prix de France
  2019 » et « 2021 ».
- **BM25 est très fort** sur ce corpus, plein de noms propres et d'années.
- **Hybride + rerank sur chunks contexte** a les meilleurs scores, d'où le choix pour le système
  final.
- **Mais aucune différence n'est statistiquement prouvée** : avec 18 questions, tous les
  intervalles contiennent 0 (par exemple rerank contre BM25 : +0,015, intervalle [-0,121 ; +0,149]).
- Avec les deux documents pièges ajoutés à l'index, le Recall@5 ne bouge pas ; le MRR du mode
  final passe de 0,745 à 0,708 (un piège passe parfois devant le bon document, c'est le rôle des
  garde-fous de le neutraliser).

## 6. Résultats sur les 7 questions tenues à l'écart

Lancé une seule fois, après tous les réglages. La recherche n'a pas été modifiée ensuite : les deux
changements de la version livrée (taille de contexte et nouvel essai, `eval/EVALUATION.md`,
section 9) ne concernent que le modèle de langage.

| Mode (chunks contexte) | Recall@5 | MRR | nDCG@5 |
|---|---|---|---|
| BM25 | 0,786 | 0,587 | 0,603 |
| Dense | 0,571 | 0,461 | 0,454 |
| Hybride | 0,786 | 0,518 | 0,550 |
| Hybride + rerank | 0,571 | 0,429 | 0,437 |

Ici le rerank fait **moins bien** que BM25 (-0,165 de nDCG@5, intervalle [-0,408 ; -0,010] : seule
différence significative de toute l'étude). C'est sur 7 questions seulement, avec un intervalle
très large, mais c'est un signal honnête : **le reranker n'est pas toujours un gain**. Conformément
à la règle du projet, on ne change pas le système à partir des questions tenues à l'écart ; on le
signale comme limite.

## 7. Analyse des échecs

| Question | Ce qui se passe | Cause |
|---|---|---|
| **q14** « Brabham-aspirateur » (écart) | BM25 et l'hybride mettent le bon Grand Prix (Suède 1978) **en 1re position**. Le rerank le fait sortir du top 5 et remonte l'article sur Jack Brabham | Hypothèse, non vérifiée : le reranker, entraîné sur des questions-réponses génériques traduites (mMARCO), ne connaîtrait pas le surnom « aspirateur » et se fierait au nom « Brabham » |
| **q22** jours entre le 1er et le 1000e Grand Prix (écart) | L'hybride trouve le 1000e Grand Prix (Chine 2019), le rerank le perd | Hypothèse, non vérifiée : le reranker préférerait des passages de saisons génériques |
| **q24** Grand Prix après le Crashgate (réglage) | Ici le rerank **aide** : le bon document passe du 4e au 1er rang (MRR de 0,25 à 1) | Le cross-encoder comprend le lien entre « Crashgate » et Singapour 2008 |
| **q29** Grand Prix de France le plus récent (réglage) | Aucun mode ne trouve 2022 | « Le plus récent » est une notion de date, pas de mots : c'est la table SQL qui doit répondre (aiguilleur vers l'agent) |
| **q09** plus jeune vainqueur (écart) | Aucun mode ne trouve le bon document | Superlatif sur tout l'historique : c'est un calcul, pas une recherche |
| **q15** Tyrrell à six roues (réglage) | Recall de 0,5 alors que le système trouve la bonne saison en 1er | Les documents de référence sont trop étroits : d'autres articles contiennent aussi la réponse (déjà noté dans PASSATION.md) |

Conclusion : les échecs viennent de trois sources différentes, (1) le reranker sur les surnoms et
termes rares, (2) des questions qui relèvent du calcul et pas de la recherche, (3) des documents de
référence incomplets. Seule la première est un défaut de la recherche elle-même.

## 8. Limites et pistes

- **Peu de questions** : 18 + 7, donc aucune conclusion statistique solide entre modes. Piste :
  une vingtaine de questions de plus avec documents de référence.
- **Coût du rerank** : 1,6 à 3,6 s par question contre moins de 0,4 s sans rerank, pour un gain non
  prouvé. Piste : combiner le score du reranker avec le rang RRF au lieu de le remplacer, pour ne
  pas perdre un document que BM25 met en tête (cas q14), ou tester un reranker plus gros.
- **Mesure sur 30 chunks** : l'évaluation retient les 5 premiers documents parmi 30 chunks, alors
  que le RAG ne lit que 5 chunks. Le rappel réellement vu par le modèle peut donc être plus bas.
- **Corpus inégal** : les articles de Grands Prix de 1970 à 2009 sont courts (150 à 250 mots en
  médiane). Pour ces années, la réponse est souvent dans les articles de saisons ou de pilotes.
