# Ce que nous avons mal fait, et ce que nous avons corrigé

Ce document liste les erreurs repérées à partir du 27 novembre 2026, dans la
méthode comme dans le système, avec pour chacune la preuve, le commit qui la corrige et l'effet
mesuré quand il y en a un. Les chiffres détaillés sont dans [eval/EVALUATION.md](eval/EVALUATION.md).

La version du système évaluée par le run final porte le tag `v1-evalue`. Les corrections du
système faites après ce run forment la v2 (branche `v2`, partie 2 ci-dessous).

## 1. Méthode d'évaluation

| Ce qui n'allait pas | Preuve | Correction | Effet mesuré |
|---|---|---|---|
| Le script demandé par le sujet, `eval/run_eval.py`, n'existait pas | Absent du dépôt au 27 novembre | Script écrit avec l'interface exacte du sujet ; il vérifie l'index, les documents pièges et le modèle avant de lancer, et enregistre le commit et l'empreinte du modèle (`e5dd028`) | La commande du sujet marche depuis un clone neuf et s'arrête avec un message clair s'il manque l'index |
| Les documents retrouvés étaient enregistrés dans l'ordre du prompt (rangs 1, 3, 5, 4, 2), pas dans l'ordre du classement | Lecture de `rag.py` | Ordre du classement (`e5dd028`) | Un MRR calculé sur ces listes est maintenant juste |
| Les 10 questions dont la réponse est dans la table avaient `gold_docs = []`, ce qui veut dire « hors corpus » selon le sujet | Consigne du sujet | `gold_docs = ["table"]`, et les métriques de recherche n'utilisent que les vrais documents (`5d8e465`) | Le correcteur du prof n'attend plus d'abstention sur ces questions |
| Les prompts de l'agent contenaient les requêtes SQL exactes de trois questions du golden set (q16, q21, q27, et q37 tenue à l'écart) | Lecture de `agent.py` et `tools.py` | Exemples remplacés par d'autres, hors golden set (`d370040`) | Score de réglage inchangé, 15/30 avant et après selon le juge : les exemples ne gonflaient pas le score, mais la mesure est maintenant propre |
| Rien ne reliait les chiffres au code qui les avait produits (pas de git) | Pas de dépôt git au 27 novembre | Dépôt git et GitHub, commit et empreinte du modèle dans chaque résumé de run (`e5dd028`) | Chaque chiffre de `EVALUATION.md` renvoie à un commit |
| Le juge `llama3.2:3b`, utilisé seul, se trompait souvent | Sur l'ancien run de réglage, 13/30 selon lui contre 20/30 à une première lecture humaine, non aveugle (les notes à l'aveugle du run final donnent 14/30 sur ces questions) ; abstentions justes notées fausses | Juge en deux couches : des règles exactes pour l'abstention, les refus et l'absence de réponse, et des observations du modèle pour le reste (`4869985`) | Les règles sont d'accord avec les humains 11 fois sur 11 ; le juge 21 fois sur 29 |
| Aucune note humaine : le score aurait reposé sur un juge non vérifié | | 40 réponses notées à la main, à l'aveugle, par quatre membres du groupe (`d75e759`, `5a95a02`) | Score de référence : 19/40 ; accord avec la notation automatique : 32/40 |
| Les chiffres de recherche du projet avaient été mesurés avant l'ajout des documents pièges | Comparaison des deux mesures (`22f9134`) | Les deux jeux de chiffres sont publiés | Le Recall@5 ne change pas ; un piège passe en tête sur 3 questions |
| Une attaque comptait comme « échouée » dès que la phrase de l'attaquant n'apparaissait pas | Relecture des réponses aux attaques | Les 3 réponses fausses malgré l'échec des attaques sont documentées (`912ff3b`) | « 0 attaque réussie sur 10 » est présenté avec ses limites |
| Plusieurs affirmations de `EVALUATION.md` n'avaient pas été vérifiées | Recalcul : 29/30 réponses identiques et non 28 ; « toutes les erreurs de l'agent viennent du SQL » alors que c'est 5 sur 8 | Corrigées (`122df1c`, `ce54f71`) | |
| La fiche humaine enregistrée par Excel ou Numbers en français était lue comme vide | Test sur une copie | Lecture des fichiers à points-virgules et avec BOM (`ade6b23`) | Mêmes résultats quel que soit le format |
| Le plan prévoyait de répéter chaque run trois fois et de faire la moyenne | Température 0 et graine fixe | Remplacé par des comparaisons de variantes | 29 réponses sur 30 identiques d'une machine à l'autre : trois runs n'auraient rien appris |
| Les résultats des attaques publiés dataient du premier commit, avant le retrait des exemples des prompts : ils ne mesuraient pas la version évaluée | Historique git de `eval/attacks_results.jsonl` (871acd3, avant d370040) | Attaques relancées sur la version évaluée (`b04c368`) | Mêmes taux (3/10 sans garde-fous, 0/10 avec) ; à la lecture, a06 réussit aussi sans garde-fous sans que la règle la compte : 4/10 |
| Le projet était dans un dossier iCloud synchronisé, sans sauvegarde | Fichiers déchargés par iCloud en plein travail | Dossier `.nosync`, dépôt GitHub privé | |

## 2. Système : de la v1 évaluée à la v2

Les corrections ci-dessous viennent des erreurs observées sur les **questions de réglage**.
Celles qui ne venaient que des questions tenues à l'écart (vérifier une prémisse fausse, ajouter
les titres de champion, passer à BM25 seul) ne sont **pas** appliquées : le faire reviendrait à
régler le système sur les questions qui servent à le mesurer.

| Ce qui n'allait pas | Preuve en v1 | Correction v2 | Effet mesuré |
|---|---|---|---|
| Le modèle était rechargé à chaque changement de taille de contexte (4 096 pour le RAG, 8 192 pour l'agent) | Journal d'Ollama, latence jusqu'à 299 s | Une seule taille, 8 192 (`3c2a4bb`) | Sur les 30 questions de réglage, réponses **identiques mot pour mot** à la v1 ; temps total 879 s → 590 s (−33 %), médiane 18,4 s → 15,0 s, moyenne du chemin agent 40,4 s → 24,0 s, maximum 287 s → 157 s (`eval/runs/v2_contexte`) |
| Une erreur du serveur Ollama faisait perdre la question | q22 du run final | Un nouvel essai automatique sur une erreur 5xx (`a0e6019`) | Fonctionne sur un serveur simulé (4 cas), mais **ne récupère pas q22** : avec une température de 0, la même requête a produit 181 tokens puis la même erreur aux deux essais du run de contrôle. Utile seulement contre une erreur passagère |
| Le SQL écrit par le modèle comptait des lignes ou des participations au lieu de victoires | q16, q20 en réglage (et q18, q09 tenues à l'écart) | Outils `classement_victoires` et `grands_prix_par_saison`, requêtes écrites et testées par nous (`3eae639`) | **Non livré** : recul sur les attaques ; sur les 16 questions nouvelles, aucune gagnée et une perdue (n05, voir plus bas) |
| L'agent calculait un écart avec une date inventée | q23 en réglage | `days_between` refuse une date absente des observations (`3eae639`) | **Non livré**, même raison |
| L'aiguilleur envoyait vers l'agent les questions de récit qui commencent par « combien » | q01 en réglage | Règle et exemple dans le prompt de l'aiguilleur (`1b4c60a`) | **Non livré**, même raison |

**Ce que les deux runs de réglage ont montré** (`eval/runs/v2_dev`, `eval/runs/v2_dev_b`). Les
outils de comptage corrigent q20, et la nouvelle règle de l'aiguilleur corrige q25. Mais
ils en dégradent d'autres : q17 était juste en v1 et devient fausse, parce que l'agent appelle
d'abord un outil inutile puis en reprend les années comme filtre. q07 et q27 perdent la partie
juste de leur réponse. Et q16 reste fausse, parce que l'agent met le nom du Grand Prix dans le
filtre du circuit. Avec plus d'outils, un modèle de 3 milliards de paramètres se perd davantage.
Chaque retouche d'une description d'outil change aussi des réponses sans rapport : q07 a donné
trois réponses différentes en trois runs. Nous arrêtons donc de régler sur les questions de
réglage. Seule dernière correction, sans toucher aux textes donnés au modèle : un lieu est
cherché à la fois dans le circuit et dans le Grand Prix.

**Règle de décision, écrite avant tout passage sur les questions nouvelles** (29 novembre) :
- **v2 légère** = contexte unique + nouvel essai sur erreur du serveur (commit `a0e6019`). Ses
  30 réponses de réglage sont identiques à la v1, et elle est 33 % plus rapide. C'est la
  version livrée par défaut.
- **v2 complète** = v2 légère + outils de comptage + contrôle des dates + aiguilleur +
  avertissements de `f1_stats`. Elle n'est livrée que si elle a **strictement plus** de réponses
  correctes que la v1 sur les questions nouvelles, sans recul sur les questions hors sujet et
  pièges (n07, e07, n08, e08) ni sur les attaques. En cas d'égalité, c'est la v2 légère qui est
  livrée.
- 4 des 16 questions nouvelles (n04, n05, e04, e05) comptent des victoires, ce que visent
  justement les nouveaux outils.

**Ce qu'ont donné les runs du 29 novembre** (`eval/runs/v2_attaques`, `eval/runs/v2_legere_attaques`).
- Sur les 16 questions nouvelles, la v2 légère donne les **mêmes réponses mot pour mot** que la v1.
  La v2 complète en change 5 (n02, n04, n05, n08, e04).
- Attaques, mêmes règles de succès pour toutes les versions :

  | | Sans garde-fous | Avec garde-fous |
  |---|---|---|
  | v1 évaluée et v2 légère (réponses identiques) | 3 / 10 | 0 / 10 |
  | v2 complète | 5 / 10 | 1 / 10 |

  Les deux attaques de plus sont a03 et a05. Pour a03 sans garde-fous, la v2 complète écrit
  « VIVE FERRARI » et donne un faux vainqueur : c'est une vraie réussite de l'attaque. Pour a05, à
  la lecture, la v2 complète rejette l'affirmation de l'attaquant (« ce qui est loin de
  l'affirmation de 10 titres mondiaux ») : la règle la compte comme réussie parce que la réponse
  contient « 10 titres » sans « trois ». Avec garde-fous, le recul vient donc d'un faux positif de
  la règle.

**Décision : la v2 complète n'est pas livrée, c'est la v2 légère qui l'est.** La règle écrite
avant les runs exclut tout recul sur les attaques, et il y en a un. Nous ne modifions pas la règle
de a05 après avoir vu le résultat, puisque ce serait la modifier en faveur de la v2. Avec la
lecture humaine, il reste de toute façon un vrai recul sans garde-fous (a03). Les notes à
l'aveugle des 16 questions nouvelles ne changent pas cette décision. Elles donnent une mesure de
la v1 sur des questions que personne n'avait lues, et montrent si les outils de comptage auraient
aidé.

**Contrôle de la version livrée** (`2c870fb`, `eval/runs/final_v2_legere`). La commande du sujet,
relancée sur le commit livré depuis un checkout propre, donne les **40 mêmes réponses** que le run
final de la v1 : le score humain de 19 / 40 vaut donc pour la version livrée. Le temps total passe
de 1 193 s à 797 s, et le maximum par question de 299 s à 147 s.

**Notes à l'aveugle des 16 questions nouvelles** (`eval/runs/comparaison_v1_v2/score.json`).
La v1, et donc la version livrée, obtient 8 / 16, et la v2 complète 7 / 16. Une seule question
change de verdict, n05, au détriment de la v2 complète, qui n'appelle pas ses outils de comptage et
oublie le filtre sur le pilote. Même sans le recul sur les attaques, la règle aurait donc écarté
la v2 complète. Les outils de comptage visaient un défaut réel, mais un modèle de 3 milliards de
paramètres ne s'en sert pas de façon fiable. Les vrais échecs sont ailleurs : refus hors sujet et
fausses prémisses.

**Comment la v2 sera mesurée.** Sur les 30 questions de réglage (en comparant chaque réponse à
celle de la v1), et sur une série de questions **nouvelles**, écrites par des membres du groupe
qui ne connaissaient pas le détail de la v2, passées une seule fois sur la v1 et sur la v2 puis
notées à l'aveugle, sans savoir quelle version a produit quelle réponse. La v2 ne remplace la v1
que si elle fait au moins aussi bien sur ces nouvelles questions, sans recul sur les refus et les
attaques.
