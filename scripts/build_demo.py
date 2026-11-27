"""Injecte les données de la démo dans demo/index.html : exemples enregistrés, liens des sources, modèles.

Usage :
    uv run python scripts/build_demo.py

Lecture seule sur src/, eval/ et data/. Le script réécrit seulement le bloc de données de demo/index.html,
entre les marqueurs DONNEES-DEBUT et DONNEES-FIN. Les modèles et les paramètres viennent de config.py,
les quatre exemples de la trace enregistrée (une ligne = {"id", ...AgentResult.to_dict()}), tels quels.
À relancer si config.py, le corpus ou les exemples changent.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1rag import config

PAGE = config.ROOT / "demo" / "index.html"
RUN = config.ROOT / "eval" / "runs" / "dev_apres"
TRACES = RUN / "logs" / "results_traces.jsonl"
GOLDEN = config.ROOT / "eval" / "golden.jsonl"
EXEMPLES = ["q11", "q21", "q36", "q16"]      # récit (RAG), calcul (agent), injection bloquée, échec analysé
DEBUT, FIN = "<!-- DONNEES-DEBUT", "<!-- DONNEES-FIN -->"


def lire_jsonl(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8") as f:
        return {record["id"]: record for record in map(json.loads, f)}


def collecter() -> dict:
    golden = lire_jsonl(GOLDEN)
    holdout = [qid for qid in EXEMPLES if golden[qid]["split"] == "holdout"]
    if holdout:                                              # la démo ne doit jamais montrer le holdout
        raise SystemExit(f"Questions du holdout dans la démo : {holdout}")
    traces = lire_jsonl(TRACES)
    docs = pd.read_parquet(config.DOCS_PATH, columns=["doc_id", "title", "permalink", "rev_timestamp"])
    with closing(sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)) as con:
        n_resultats, saison_min, saison_max = con.execute(
            "SELECT COUNT(*), MIN(saison), MAX(saison) FROM resultats").fetchone()
    return {
        "systeme": {
            "generateur": config.GENERATOR_MODEL,
            "embeddings": config.EMBED_MODEL,
            "reranking": config.RERANK_MODEL,
            "bm25_top": config.BM25_TOP,
            "dense_top": config.DENSE_TOP,
            "rrf_k": config.RRF_K,
            "rerank_candidats": config.RERANK_CANDIDATES,
            "top_k": config.FINAL_TOP_K,
            "tarif_mtok": config.REFERENCE_PRICE_PER_MTOK,
            "n_articles": len(docs),
            "n_resultats": n_resultats,
            "saison_min": saison_min,
            "saison_max": saison_max,
            "enregistrement": str(RUN.relative_to(config.ROOT)),
        },
        # doc_id -> [titre, permalien de la version exacte, date de cette version]
        "documents": {row.doc_id: [row.title, row.permalink, str(row.rev_timestamp)[:10]] for row in docs.itertuples()},
        "exemples": [traces[qid] for qid in EXEMPLES],
    }


def main() -> None:
    donnees = json.dumps(collecter(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = PAGE.read_text(encoding="utf-8")
    avant, reste = page.split(DEBUT, 1)
    _, apres = reste.split(FIN, 1)
    bloc = (f"{DEBUT} : généré par scripts/build_demo.py, ne pas modifier à la main -->\n"
            f'<script type="application/json" id="donnees-demo">{donnees}</script>\n{FIN}')
    PAGE.write_text(avant + bloc + apres, encoding="utf-8")
    print(f"{PAGE.relative_to(config.ROOT)} : {len(donnees) // 1024} Ko de données injectées")


if __name__ == "__main__":
    main()
