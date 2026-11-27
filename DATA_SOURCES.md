# Sources de données et licences

Ce fichier est la fiche de données du projet : d'où vient chaque donnée, sous quelle licence,
et comment la reconstruire. Tout le corpus se reconstruit avec une seule commande :

```bash
python scripts/build_corpus.py
```

Le script n'utilise que la bibliothèque standard de Python, attend 6,5 secondes entre deux
requêtes à Wikipédia en mode anonyme (0,5 seconde si un contact est indiqué dans `.env`, voir
`.env.example`) et reprend là où il s'est arrêté.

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
- Le document piège (fausse information et instruction d'injection), qui sert aux tests de
  sécurité, sera ajouté à l'étape des garde-fous et signalé ici comme tel.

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

## 6. Organisation des fichiers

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
