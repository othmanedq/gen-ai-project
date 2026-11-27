"""Mesure la recherche seule, sans modèle de langage (pattern du cours : « recall avant faithfulness »).

Usage :
    uv run python eval/eval_retrieval.py                 # questions de réglage (split dev)
    uv run python eval/eval_retrieval.py --split holdout # à ne lancer qu'à l'évaluation finale

Pour chaque variante de chunks (simple, contexte) et chaque mode (bm25, dense, hybrid,
hybrid_rerank), on calcule au niveau des documents :
    Recall@5   part des documents de référence présents dans les 5 premiers documents
    MRR        1 / rang du premier document de référence (0 s'il est absent)
    nDCG@5     comme le recall, mais un bon document placé haut compte plus
Seules les questions qui ont des gold_docs sont utilisées (les questions « table seule » et
« hors corpus » n'ont pas de document à retrouver).

La comparaison de deux variantes se fait par bootstrap apparié : si l'intervalle de confiance
à 95 % de la différence contient 0, on ne conclut pas.
"""
from __future__ import annotations

import argparse
import json
import math
import time

import numpy as np
import pandas as pd

import sys
from pathlib import Path

# Rend le paquet f1rag importable même si l'installation « éditable » de l'environnement est ignorée
# (macOS marque parfois les fichiers .pth comme cachés, et Python les saute alors).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1rag import config
from f1rag.retrieval import Retriever

ROOT = Path(__file__).resolve().parents[1]
MODES = ("bm25", "dense", "hybrid", "hybrid_rerank")
K = 5
CHUNKS_FETCHED = 30          # on récupère 30 chunks pour en tirer au moins 5 documents distincts


def ranked_docs(hits) -> list[str]:
    """Documents dans l'ordre de leur première apparition parmi les chunks retrouvés."""
    seen: list[str] = []
    for hit in hits:
        if hit.doc_id not in seen:
            seen.append(hit.doc_id)
    return seen


def metrics(docs: list[str], gold: list[str]) -> dict[str, float]:
    """Recall@5, MRR et nDCG@5 pour une question."""
    top = docs[:K]
    recall = len(set(top) & set(gold)) / len(gold)
    first = next((rank for rank, doc in enumerate(docs, start=1) if doc in gold), None)
    dcg = sum(1 / math.log2(rank + 1) for rank, doc in enumerate(top, start=1) if doc in gold)
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(len(gold), K) + 1))
    return {"recall@5": recall, "mrr": 1 / first if first else 0.0, "ndcg@5": dcg / ideal}


def bootstrap_diff(a: np.ndarray, b: np.ndarray, n: int = 10_000) -> tuple[float, float, float]:
    """Différence moyenne a − b et son intervalle de confiance à 95 % (bootstrap apparié)."""
    rng = np.random.default_rng(config.SEED)
    idx = rng.integers(0, len(a), size=(n, len(a)))
    diffs = (a[idx] - b[idx]).mean(axis=1)
    return float((a - b).mean()), float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--questions", default=str(ROOT / "eval" / "golden.jsonl"))
    parser.add_argument("--split", default="dev", choices=["dev", "holdout", "all"])
    args = parser.parse_args()
    questions = [json.loads(line) for line in Path(args.questions).read_text(encoding="utf-8").splitlines()]
    # "table" n'est pas un document de l'index : seules les questions avec de vrais documents de référence comptent.
    for q in questions:
        q["gold_docs"] = [doc for doc in q["gold_docs"] if doc != "table"]
    questions = [q for q in questions if q["gold_docs"] and args.split in ("all", q["split"])]
    print(f"{len(questions)} questions avec documents de référence (split : {args.split})")

    rows = []
    for variant in config.VARIANTS:
        retriever = Retriever(variant)
        retriever.search("tour de chauffe", mode="hybrid_rerank")          # charge les modèles avant de chronométrer
        for q in questions:
            for mode in MODES:
                start = time.perf_counter()
                hits = retriever.search(q["question"], k=CHUNKS_FETCHED, mode=mode)
                latency = time.perf_counter() - start
                docs = ranked_docs(hits)
                rows.append({"variant": variant, "mode": mode, "id": q["id"], "type": q["type"],
                             "latency_s": latency, "retrieved": docs[:K], **metrics(docs, q["gold_docs"])})
        retriever.qdrant.close()
    results = pd.DataFrame(rows)

    summary = results.groupby(["variant", "mode"])[["recall@5", "mrr", "ndcg@5", "latency_s"]].mean().round(3)
    print("\n=== Moyennes par variante et par mode ===")
    print(summary.loc[[(v, m) for v in config.VARIANTS for m in MODES]].to_string())
    print("\n=== Recall@5 par type de question (chunks « contexte ») ===")
    by_type = results[results.variant == "contexte"].pivot_table(index="type", columns="mode", values="recall@5")
    print(by_type[list(MODES)].round(2).to_string())

    def series(variant: str, mode: str, metric: str) -> np.ndarray:
        part = results[(results.variant == variant) & (results["mode"] == mode)].set_index("id")
        return part.loc[[q["id"] for q in questions], metric].to_numpy()

    comparisons = [("contexte", "hybrid_rerank", "contexte", "bm25"), ("contexte", "hybrid_rerank", "contexte", "dense"),
                   ("contexte", "hybrid_rerank", "contexte", "hybrid"), ("contexte", "hybrid", "contexte", "bm25"),
                   ("contexte", "hybrid_rerank", "simple", "hybrid_rerank")]
    print("\n=== Différences de nDCG@5 (bootstrap apparié, IC à 95 %) ===")
    tests = []
    for va, ma, vb, mb in comparisons:
        diff, low, high = bootstrap_diff(series(va, ma, "ndcg@5"), series(vb, mb, "ndcg@5"))
        verdict = "différence significative" if low > 0 or high < 0 else "on ne conclut pas (0 dans l'intervalle)"
        tests.append({"a": f"{va}/{ma}", "b": f"{vb}/{mb}", "diff": diff, "ci_low": low, "ci_high": high, "verdict": verdict})
        print(f"{va}/{ma} − {vb}/{mb} : {diff:+.3f}  [{low:+.3f} ; {high:+.3f}]  → {verdict}")

    misses = results[(results.variant == "contexte") & (results["mode"] == "hybrid_rerank") & (results["recall@5"] < 1)]
    print("\n=== Questions où il manque un document de référence (contexte / hybrid_rerank) ===")
    print(misses[["id", "type", "recall@5", "retrieved"]].to_string(index=False) if len(misses) else "aucune")

    out = ROOT / "eval" / f"retrieval_{args.split}"
    results.to_json(f"{out}_details.jsonl", orient="records", lines=True, force_ascii=False)
    Path(f"{out}_summary.json").write_text(json.dumps(
        {"n_questions": len(questions), "split": args.split, "means": summary.reset_index().to_dict("records"),
         "bootstrap": tests}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nRésultats écrits dans {out.name}_details.jsonl et {out.name}_summary.json")


if __name__ == "__main__":
    main()
