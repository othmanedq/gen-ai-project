"""Ajoute à la base SQLite la vue `resultats`, une table à plat plus simple à interroger.

Usage :
    python scripts/build_views.py        (à relancer après scripts/build_corpus.py)

Un petit modèle écrit mal les jointures entre quatre tables. La vue réunit tout sur une ligne
par pilote et par course, avec des noms de colonnes en français.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "f1.sqlite"

VIEW = """
CREATE VIEW resultats AS
SELECT ra.season AS saison, ra.round AS manche, ra.date AS date, ra.race_name AS grand_prix,
       ra.circuit_name AS circuit, ra.locality AS ville, ra.country AS pays,
       d.given_name || ' ' || d.family_name AS pilote, d.nationality AS nationalite,
       d.date_of_birth AS date_naissance, c.name AS ecurie,
       r.grid AS grille, r.position AS position, r.points AS points, r.laps AS tours,
       r.status AS statut, r.doc_id AS doc_id
FROM results r
JOIN races ra USING (doc_id)
JOIN drivers d USING (driver_id)
JOIN constructors c USING (constructor_id)
"""


def main() -> None:
    with sqlite3.connect(DB_PATH) as con:
        con.execute("DROP VIEW IF EXISTS resultats")
        con.execute(VIEW)
        print(con.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM resultats").fetchone())


if __name__ == "__main__":
    main()
