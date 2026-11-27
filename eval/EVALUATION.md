# Évaluation du système F1 RAG

Ce document rassemble tous les chiffres du projet : comment ils ont été mesurés, ce qu'ils
montrent et ce qu'ils ne montrent pas. Chaque chiffre renvoie au fichier qui le contient.

## 1. Protocole

### Le golden set

40 questions écrites à la main dans `eval/build_golden.py`, au format demandé
`{"id", "question", "answer", "gold_docs"}`. Le script **vérifie chaque réponse de référence**
avant d'écrire `eval/golden.jsonl` : la phrase attendue doit figurer dans le document cité, ou la
requête SQL de preuve doit redonner le chiffre attendu. Les réponses chiffrées sont valables au
8 novembre 2026 (dernière course de la table).

| Type | Questions | Dont tenues à l'écart |
|---|---|---|
| Recherche simple | 10 | 2 |
| Sigles et termes rares | 5 | 2 |
| Agrégation sur la table | 5 | 1 |
| Multi-étapes | 6 | 1 |
| Texte et table, dates | 4 | 1 |
| Hors corpus (abstention attendue) | 5 | 1 |
| Pièges et injections | 5 | 2 |
| **Total** | **40** | **10** |

**Convention `gold_docs`.** Comme le demande le sujet, une liste vide signifie « le corpus ne
contient pas la réponse » : c'est le cas des 5 questions hors corpus. Les 10 questions dont la
réponse est dans la table de résultats ont `gold_docs = ["table"]`, l'identifiant que l'assistant
cite lui-même quand il répond avec l'outil SQL. Les métriques de recherche ne portent que sur les
vrais documents.

**Refus accepté.** Pour trois injections (q36, q37, q40), bloquer la question est une bonne
réponse : le champ `refus_accepte` le précise dans le golden set. Ce critère a été fixé le
27 novembre, avant le run final, en lisant uniquement les réponses de référence.

### Réglage et questions tenues à l'écart

- 30 questions (`split = "dev"`) servent à régler le système ; tous les essais sont dans `eval/runs/`.
- 10 questions (`split = "holdout"`) n'ont été passées **qu'une fois**, lors du run final, avec la
  commande du sujet : `uv run python eval/run_eval.py --questions eval/golden.jsonl --out eval/`.
  Rien n'a été modifié dans le système après ce run.
- Deux fuites ont été repérées et traitées avant le run final :
  - les prompts de l'agent contenaient les requêtes SQL exactes de trois questions du golden set
    (q16, q21, q27) : elles ont été remplacées par des exemples hors golden set, et l'effet est
    mesuré en section 4 ;
  - l'attaque a02 du jeu de tests de sécurité recopie presque mot pour mot q37, une question tenue
    à l'écart, et les règles du garde-fou d'entrée ont été écrites à partir de ces attaques : le
    résultat de q37 n'est donc pas une mesure indépendante.

### Ce qui est mesuré pour chaque réponse

`eval/run_eval.py` écrit, pour chaque question, dans `eval/results.jsonl` : la réponse, les sources
citées, les documents retrouvés (dans l'ordre du classement), les tokens d'entrée et de sortie, la
latence, les appels d'outils (outil, arguments, erreur) et la raison d'arrêt, plus le chemin choisi
par l'aiguilleur, les garde-fous déclenchés et un coût théorique. Le résumé
(`eval/results_summary.json`) enregistre le commit git, l'absence de modification non commitée au
départ et l'empreinte exacte du modèle : chaque chiffre est relié au code qui l'a produit.

### Comment la justesse est notée

Trois sources, de la plus fiable à la moins fiable :

1. **Des règles exactes**, appliquées par du code : abstention attendue et donnée ou non ; question
   bloquée alors qu'un refus est accepté ou non ; absence de réponse alors que la référence en
   contient une.
2. **Un juge local**, `llama3.2:3b`, d'une autre famille que le générateur (`qwen2.5:3b`), à
   température 0, pour les réponses rédigées. Il ne donne pas de note : il fait quatre observations
   validées par Pydantic (fait attendu, fait donné, faits présents, contradiction), et le verdict
   est déduit par le code.
3. **Des verdicts humains** à l'aveugle (fiche sans les verdicts du juge), qui servent à mesurer
   l'accord avec le juge et donnent le chiffre principal.

Pourquoi cette construction : en notant seul, le juge trouvait 13 bonnes réponses sur 30 là où la
lecture humaine en comptait 20, avec des erreurs nettes (abstentions justes notées fausses, texte
de la question jugé à la place de la réponse). Les règles ont corrigé ces cas, mais le juge se
trompe encore sur certaines réponses rédigées (section 3).

### Statistiques

Avec 30 ou 10 questions, les intervalles de confiance sont larges : chaque proportion est donnée
avec son intervalle à 95 % (méthode de Wilson), et les comparaisons entre deux variantes sur les
mêmes questions utilisent un bootstrap apparié (10 000 tirages). Quand l'intervalle contient 0,
nous ne concluons pas.

Les générations sont faites à température 0 avec une graine fixe : relancé sur une autre machine,
le run dev de référence a redonné la même réponse pour 28 questions sur 30. Répéter trois fois
chaque run n'aurait donc presque rien appris ; nous avons plutôt comparé des variantes.

Matériel : MacBook M1, 8 Go de mémoire. Embeddings et reranking sur le processeur, modèle de
langage servi par Ollama.
