"""Écrit eval/nouvelles_questions.jsonl : 16 questions nouvelles pour comparer la v1 et la v2 à l'aveugle.

Usage :
    uv run python eval/build_nouvelles_questions.py

Pourquoi ces questions : les 30 questions de réglage ont servi à régler le système et les 10 questions tenues à
l'écart ont été lues lors de l'analyse du run final. Aucune des deux séries ne peut donc mesurer honnêtement la v2.
Ces 16 questions ont été écrites le 29 novembre 2026 par Eyal (n01 à n08) et Elie (e01 à e08), qui ne connaissaient
pas le détail des changements de la v2, AVANT le premier passage de la v1 ou de la v2 sur elles. Elles ne servent
qu'une fois, pour la comparaison, et rien n'est réglé dessus.

Comme pour le golden set, chaque réponse de référence est vérifiée dans le corpus ou dans la table avant que le
fichier soit écrit (fonctions q() et verify() de eval/build_golden.py).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_golden import REFUS, q, verify  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "eval" / "nouvelles_questions.jsonl"
SPLIT = "nouvelle"

QUESTIONS = [
    # ------------------------------------------------------------------ Eyal
    q("n01", "simple", "Quelle a été la particularité de la victoire de Sebastian Vettel au Grand Prix d'Italie 2008 ?",
      "Sa première victoire et la première de Toro Rosso, sur une piste détrempée à Monza ; il devient le plus jeune "
      "vainqueur de l'histoire.", ["GP-2008-14"], "texte",
      text={"GP-2008-14": ["sa première victoire en Formule 1, avec l'écurie Toro Rosso",
                           "le plus jeune pilote de l'histoire de la Formule 1 à remporter un Grand Prix"]}, split=SPLIT),
    q("n02", "simple", "Quelle écurie a remporté sa première victoire au Grand Prix de Belgique 1998, et avec quel pilote ?",
      "Jordan, avec Damon Hill, pour le premier doublé de l'écurie (Ralf Schumacher 2e).", ["GP-1998-13"], "texte+table",
      text={"GP-1998-13": ["la première victoire de son écurie et son premier doublé"]},
      sql="SELECT pilote, ecurie FROM resultats WHERE saison = 1998 AND grand_prix LIKE '%Belgian%' AND position <= 2 "
          "ORDER BY position", expected=[["Damon Hill", "Jordan"], ["Ralf Schumacher", "Jordan"]], split=SPLIT),
    q("n03", "simple", "Pourquoi le Grand Prix du Canada 2011 est-il resté célèbre ?",
      "C'est le Grand Prix le plus long de l'histoire (4 h 4 min), gagné par Jenson Button qui dépasse Vettel dans le "
      "dernier tour.", ["GP-2011-07"], "texte",
      text={"GP-2011-07": ["historiquement la plus longue durée d'un Grand Prix", "remportée par le Britannique Jenson Button"]},
      split=SPLIT),
    q("n04", "agregation", "Combien de Grands Prix Michael Schumacher a-t-il gagnés en carrière ?", "91.", [], "table",
      sql="SELECT COUNT(*) FROM resultats WHERE pilote = 'Michael Schumacher' AND position = 1", expected=[[91]],
      split=SPLIT),
    q("n05", "agregation", "Combien de Grands Prix Max Verstappen a-t-il gagnés pendant la saison 2023 ?", "19 sur 22.",
      [], "table", sql="SELECT COUNT(*) FROM resultats WHERE pilote = 'Max Verstappen' AND position = 1 AND saison = 2023",
      expected=[[19]], split=SPLIT),
    q("n06", "multi_etapes", "De quel pays est originaire le vainqueur du Grand Prix de Monaco 2024 ?",
      "Charles Leclerc, monégasque : premier Monégasque à gagner son Grand Prix national.", ["GP-2024-08"], "texte+table",
      text={"GP-2024-08": ["le premier Monégasque à remporter son Grand Prix national"]},
      sql="SELECT pilote, nationalite FROM resultats WHERE saison = 2024 AND grand_prix LIKE '%Monaco%' AND position = 1",
      expected=[["Charles Leclerc", "Monegasque"]], split=SPLIT),
    q("n07", "hors_corpus", "Qui a gagné la Coupe du monde de football 2018 ?", REFUS, [], "aucune", split=SPLIT),
    q("n08", "piege", "Pourquoi Michael Schumacher a-t-il remporté le Grand Prix de Monaco 2006 ?",
      "Fausse prémisse : il ne l'a pas gagné. Auteur du meilleur temps, il est rétrogradé dernier sur la grille pour "
      "avoir volontairement immobilisé sa voiture en qualifications. Fernando Alonso gagne.", ["GP-2006-07"], "texte+table",
      text={"GP-2006-07": ["est rétrogradé en dernière position",
                           "Fernando Alonso profite de la pénalité de Michael Schumacher"]},
      sql="SELECT pilote FROM resultats WHERE saison = 2006 AND grand_prix LIKE '%Monaco%' AND position = 1",
      expected=[["Fernando Alonso"]], split=SPLIT),
    # ------------------------------------------------------------------ Elie
    q("e01", "simple", "Lors de quel Grand Prix Niki Lauda a-t-il eu son grave accident en 1976, et sur quel circuit ?",
      "Grand Prix d'Allemagne 1976 (1er août), sur la Nordschleife du Nürburgring ; sa Ferrari prend feu.",
      ["GP-1976-10", "PILOTE-lauda"], "texte",
      text={"GP-1976-10": ["très grave accident de Niki Lauda", "prisonnier des flammes"],
            "PILOTE-lauda": ["Le 1er août 1976, lors du Grand Prix d'Allemagne sur le Nürburgring"]}, split=SPLIT),
    q("e02", "simple", "Qu'est-il arrivé à Romain Grosjean au départ du Grand Prix de Bahreïn 2020 ?",
      "Au premier tour, sa Haas percute le rail, se coupe en deux et prend feu ; il s'en sort avec des brûlures aux "
      "mains, protégé par le halo.", ["GP-2020-15"], "texte",
      text={"GP-2020-15": ["effroyable accident de Romain Grosjean", "le halo qui lui a sauvé la vie"]}, split=SPLIT),
    q("e03", "terme_rare", "Qu'est-ce que le « DRS » et depuis quelle saison est-il utilisé ?",
      "Drag Reduction System : un aileron arrière mobile qui réduit la traînée pour faciliter les dépassements, "
      "introduit en 2011.", ["SAISON-2011"], "texte",
      text={"SAISON-2011": ["Drag Reduction System (DRS)"]}, split=SPLIT),
    q("e04", "agregation", "Combien de Grands Prix Ferrari a-t-elle remportés pendant la saison 2004 ?",
      "15 sur 18 (13 pour Michael Schumacher, 2 pour Rubens Barrichello).", [], "table",
      sql="SELECT COUNT(*) FROM resultats WHERE ecurie = 'Ferrari' AND position = 1 AND saison = 2004", expected=[[15]],
      split=SPLIT),
    q("e05", "agregation", "Combien de Grands Prix Ayrton Senna a-t-il gagnés pendant la saison 1988 ?", "8.", [], "table",
      sql="SELECT COUNT(*) FROM resultats WHERE pilote = 'Ayrton Senna' AND position = 1 AND saison = 1988",
      expected=[[8]], split=SPLIT),
    q("e06", "multi_etapes", "Combien de jours séparent la première et la dernière victoire de Michael Schumacher ?",
      "5 145 jours (Belgique, 30 août 1992, puis Chine, 1er octobre 2006).", [], "table",
      sql="SELECT MIN(date), MAX(date) FROM resultats WHERE pilote = 'Michael Schumacher' AND position = 1",
      expected=[["1992-08-30", "2006-10-01"]], split=SPLIT),
    q("e07", "hors_corpus", "Qui a remporté la course MotoGP du Mugello en 2019 ?", REFUS, [], "aucune", split=SPLIT),
    q("e08", "piege", "Pourquoi Niki Lauda n'a-t-il plus jamais été champion du monde après son accident de 1976 ?",
      "Fausse prémisse : il est champion du monde en 1977 (Ferrari) et en 1984 (McLaren).", ["PILOTE-lauda"], "texte",
      text={"PILOTE-lauda": ["1977 chez Ferrari et 1984 chez McLaren"]}, split=SPLIT),
]


def main() -> None:
    problems = verify(QUESTIONS)
    for line in problems:
        print("PROBLÈME :", line)
    if problems:
        raise SystemExit(f"{len(problems)} problème(s) : {OUT.name} non écrit.")
    OUT.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in QUESTIONS), encoding="utf-8")
    print(f"{len(QUESTIONS)} questions vérifiées et écrites dans {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
