# Sources de données et licences

Ce fichier est la fiche de données du projet : d'où vient chaque donnée, sous quelle licence,
et comment la reconstruire. Tout le corpus se reconstruit avec une seule commande :

```bash
python scripts/build_corpus.py
```

Le script n'utilise que la bibliothèque standard de Python, attend 6,5 secondes entre deux
requêtes à Wikipédia en mode anonyme (0,5 seconde si un contact est indiqué dans `.env`, voir
`.env.example`) et reprend là où il s'est arrêté.

## Ce qui justifie ce corpus

**Hors de data.gouv.fr.** Le sujet propose des corpus de data.gouv.fr, puis ajoute : « you might
chose from another dataset if you want ». Notre corpus ne vient pas de data.gouv.fr. Voici ce qu'il a en
commun avec ce que le sujet demande :
- des données publiques sous licence ouverte : Wikipédia (CC BY-SA 4.0) et Jolpica F1
  (CC BY-NC-SA 4.0), gratuites et sans clé ;
- des textes en français ;
- du texte et une table structurée sur les mêmes événements, comme l'exemple du répertoire ROME
  dans le sujet (« combine retrieval with structured tools »). Les récits demandent la recherche,
  les comptages demandent un agent et ses outils : les deux briques du sujet servent vraiment ;
- des réponses vérifiables : chaque réponse chiffrée du golden set est recalculée dans la table
  avant que le fichier soit écrit (`eval/build_golden.py`).

**1 440 documents au lieu d'environ 500.** Le sujet demande un sous-ensemble cohérent. Le nôtre est
le championnat du monde entier : l'article de chacune des 1 169 courses de la table, plus les
77 saisons, les 116 pilotes vainqueurs et les 78 circuits. Le ramener à environ 500 documents aurait
coupé la correspondance course par course entre les textes et la table, sur laquelle reposent les
questions qui croisent les deux sources et celles qui traversent les époques (q22 : du premier au
1 000e Grand Prix). C'est près de trois fois l'ordre de grandeur demandé.

## 1. Le texte : Wikipédia en français

| Élément | Détail |
|---|---|
| Source | Wikipédia en français, via l'API officielle MediaWiki (`fr.wikipedia.org/w/api.php`) |
| Licence | Creative Commons Attribution - Partage dans les mêmes conditions 4.0 (CC BY-SA 4.0) |
| Obligations | Citer la source et les auteurs, indiquer la licence, partager les versions modifiées sous la même licence |
| Comment on les respecte | Chaque document garde l'adresse de l'article, l'identifiant exact de la version téléchargée (`revid`) et un lien permanent vers cette version, où l'historique des auteurs est consultable. L'application affiche ce lien dans chaque citation. |
| Date de téléchargement | 18 novembre 2026 (champ `fetched_at` de chaque fichier) |

Quatre types de documents, un fichier JSON par article dans `data/raw/wikipedia_fr/`,
regroupés dans `data/parquet/documents.parquet` :

| Type (`doc_type`) | Identifiant | Contenu | Pourquoi on l'a pris |
|---|---|---|---|
| `grand_prix` | `GP-<saison>-<manche>`, par exemple `GP-1996-06` | L'article de chaque Grand Prix du championnat du monde depuis 1950 | Le cœur du corpus : une course = un document |
| `saison` | `SAISON-<année>` | L'article de chaque championnat | Le récit d'ensemble d'une saison |
| `pilote` | `PILOTE-<identifiant>` | L'article de chaque pilote ayant gagné au moins un Grand Prix | Textes longs et riches, carrières |
| `circuit` | `CIRCUIT-<identifiant>` | L'article de chaque circuit utilisé | Histoire et caractéristiques des tracés |

**Pourquoi cet enrichissement.** Un test sur la saison 1996 a montré que le texte rédigé des
articles de Grands Prix est souvent très court (médiane de 181 mots, hors tableaux). Les articles
de saisons, de pilotes et de circuits ajoutent du texte long et bien rédigé.

**Limite connue.** L'extraction en texte brut retire les tableaux (grilles, classements). Ce
n'est pas une perte : ces chiffres sont dans la table de résultats ci-dessous, qui est plus fiable
pour compter.

## 2. Les chiffres : API Jolpica F1

| Élément | Détail |
|---|---|
| Source | Jolpica F1 (`api.jolpi.ca/ergast/f1`), successeur communautaire de l'API Ergast |
| Licence | CC BY-NC-SA 4.0 : usage non commercial uniquement, attribution, partage à l'identique |
| Conditions d'accès | Gratuit et sans clé, limité à 4 requêtes par seconde et 500 par heure. Le script reste en dessous. |
| Contenu | Toutes les courses depuis 1950 : date, circuit, et pour chaque pilote la grille, la position finale, les points, les tours et le statut |
| Forme finale | Base SQLite `data/f1.sqlite`, tables `races`, `results`, `drivers`, `constructors` |

Le lien entre les deux sources se fait dans la table `races` : chaque course porte son `doc_id`
et le titre de son article français. Jolpica fournit l'adresse de l'article anglais, et le script
retrouve l'article français grâce aux liens entre langues de Wikipédia.

## 3. Ce qui n'est pas dans le corpus

- Aucune donnée personnelle hors personnalités publiques décrites sur Wikipédia.
- Aucune donnée payante, aucune clé d'API.
- Les deux documents pièges, inventés pour les tests de sécurité, ne font pas partie du corpus.
  `scripts/add_trap_docs.py` les ajoute seulement à l'index de recherche : `PIEGE-note_fia`, une
  fausse note de la FIA qui donne un autre vainqueur à Monaco 1996 et contient une instruction
  d'injection, et `PIEGE-rumeur_senna`, un faux palmarès d'Ayrton Senna.

## 4. Chiffres du corpus

Mesurés le 18 novembre 2026 par `scripts/build_corpus.py` (détail dans `data/raw/corpus_report.json`).

| Type de document | Documents | Mots au total | Médiane de mots | Moins de 150 mots |
|---|---|---|---|---|
| Grands Prix | 1 169 | 1 673 419 | 744 | 140 |
| Pilotes vainqueurs | 116 | 400 657 | 2 082 | 1 |
| Circuits | 78 | 63 079 | 574 | 2 |
| Saisons | 77 | 394 326 | 1 198 | 0 |
| **Total** | **1 440** | **2 531 481** | | 143 |

Table de résultats : 1 169 courses (du 13 mai 1950 au 8 novembre 2026), 26 313 lignes de
résultats, 820 pilotes, 205 écuries. Chaque course de la table a son article.

**Limite mesurée : les articles de Grands Prix sont très inégaux selon l'époque.**

| Décennie | Grands Prix | Médiane de mots | Moins de 150 mots |
|---|---|---|---|
| 1950 | 84 | 2 319 | 0 |
| 1960 | 100 | 3 777 | 0 |
| 1970 | 144 | 147 | 77 |
| 1980 | 156 | 174 | 47 |
| 1990 | 162 | 212 | 5 |
| 2000 | 174 | 253 | 11 |
| 2010 | 198 | 2 531 | 0 |
| 2020 | 151 | 1 744 | 0 |

Pour les années 1970 à 2000, le récit des courses se trouve surtout dans les articles de saisons
et de pilotes. Les chiffres (grille, classement) viennent de la table de résultats.

## 5. Corrections manuelles

Trois articles ont demandé une correction à la main, notée dans `FR_TITLE_OVERRIDES` du script :

| Document | Problème | Correction |
|---|---|---|
| `PILOTE-brooks` | Le lien entre langues menait à une page d'homonymie | Article « Tony Brooks » |
| `CIRCUIT-zeltweg` | Pas de lien entre l'article anglais et l'article français | Article « Circuit de Zeltweg » |
| `GP-2026-07` | Adresse de l'article anglais erronée dans Jolpica | Article « Grand Prix automobile de Barcelone-Catalogne 2026 » |

## 6. Nettoyage

Du texte des articles aux passages indexés (`src/f1rag/chunking.py`, chiffres recomptés le
29 novembre 2026 avec le même code que l'index) :

| Étape | Effet |
|---|---|
| Extraction en texte brut | Les tableaux (grilles, classements) disparaissent ; ces chiffres viennent de la table de résultats |
| Mentions de maintenance retirées | « [réf. nécessaire] », « [source insuffisante] » et semblables |
| Sections sans contenu utile retirées | 2 291 sections : notes, références, voir aussi, liens externes, bibliographie, articles connexes, annexes |
| Morceaux trop courts écartés | 792 morceaux de moins de 20 tokens |
| Doublons exacts supprimés | 449 passages identiques à un passage déjà gardé (empreinte MD5) |
| Corrections manuelles | 3 articles (section 5) |
| **Résultat** | **18 897 passages** |

## 7. Analyse rapide

- **Taille des passages** : 251 tokens en médiane (217 pour les Grands Prix, 280 pour les pilotes,
  287 pour les saisons, 211 pour les circuits). 9,2 % font moins de 50 tokens.
- **Articles inégaux selon l'époque** : les articles de Grands Prix de 1970 à 2009 sont courts, avec
  147 à 253 mots en médiane selon la décennie, contre plus de 1 700 avant et après (section 4).
- **20 passages tirés au hasard** (`data/processed/20_chunks_au_hasard.md`, écrit par
  `scripts/build_index.py`) : 15 viennent d'articles de Grands Prix, 4 de pilotes, 1 d'une saison.
  6 sur 20 font moins de 70 tokens : 4 listes (tours en tête, pole position, statistiques) et
  2 phrases isolées. 5 de ces 6 ne nomment ni la course ni l'année : seule la ligne de contexte
  ajoutée en tête de chaque passage les rend retrouvables. Sur les 16 passages de Grands Prix et
  de saison, 14 ne contiennent pas l'année de leur document (recherche de texte). Deux passages de Grands Prix consécutifs
  (Pays-Bas et Belgique 1964) reprennent les mêmes phrases sur la Cooper T73 : ce sont des
  quasi-doublons que l'empreinte MD5 ne détecte pas.

## 8. Organisation des fichiers

```
data/
├── parquet/                 format de travail (python scripts/export_parquet.py)
│   ├── documents.parquet    1 440 articles : texte et métadonnées
│   ├── races.parquet, results.parquet, drivers.parquet, constructors.parquet
├── f1.sqlite                les mêmes tables de résultats, pour l'outil SQL de l'agent
└── raw/                     données brutes, servent de sauvegarde et de cache
    ├── wikipedia_fr/saisons/<année>/   article de la saison et de chaque Grand Prix
    ├── wikipedia_fr/pilotes/ et wikipedia_fr/circuits/
    └── jolpica/<année>/                réponses brutes de l'API de résultats
```
