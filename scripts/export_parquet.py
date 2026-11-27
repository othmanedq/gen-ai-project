"""Regroupe le corpus brut en fichiers Parquet, plus simples à charger que 1 400 fichiers JSON.

Usage :
    python scripts/export_parquet.py

Sorties dans data/parquet/ :
    documents.parquet      une ligne par article Wikipédia (texte + métadonnées)
    races.parquet          une ligne par Grand Prix
    results.parquet        une ligne par pilote et par course
    drivers.parquet        une ligne par pilote
    constructors.parquet   une ligne par écurie

Pour lire un fichier :  pandas.read_parquet("data/parquet/documents.parquet")
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
WIKI_DIR = ROOT / "data" / "raw" / "wikipedia_fr"
DB_PATH = ROOT / "data" / "f1.sqlite"
OUT = ROOT / "data" / "parquet"

DOC_COLUMNS = ["doc_id", "doc_type", "title", "season", "round", "date", "race_name", "circuit", "country",
               "driver", "nationality", "text", "n_words", "lang", "url", "permalink", "revid",
               "rev_timestamp", "license", "source", "fetched_at"]


def load_documents() -> pd.DataFrame:
    """Lit tous les articles JSON et renvoie un tableau, une ligne par document."""
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(WIKI_DIR.rglob("*.json"))]
    df = pd.DataFrame(rows)
    df["n_words"] = df["text"].str.split().str.len()
    for col in ("season", "round"):
        df[col] = df[col].astype("Int64")          # entier qui accepte les valeurs manquantes
    return df.reindex(columns=DOC_COLUMNS).sort_values("doc_id").reset_index(drop=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    docs = load_documents()
    docs.to_parquet(OUT / "documents.parquet", index=False)
    print(f"documents.parquet : {len(docs)} lignes")
    with sqlite3.connect(DB_PATH) as con:
        for table in ("races", "results", "drivers", "constructors"):
            df = pd.read_sql_query(f"SELECT * FROM {table}", con)
            df.to_parquet(OUT / f"{table}.parquet", index=False)
            print(f"{table}.parquet : {len(df)} lignes")


if __name__ == "__main__":
    main()
