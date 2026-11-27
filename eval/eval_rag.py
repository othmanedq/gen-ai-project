"""Lance le RAG sur le golden set et calcule des contrôles automatiques (sans juge).

Usage :
    uv run python eval/eval_rag.py                  # questions de réglage (split dev)

Contrôles calculés par du code, donc exacts :
    valide          la sortie respecte le schéma et toutes les citations existent
    abstention      l'assistant s'est abstenu (attendu pour les questions hors corpus)
    cite_gold       au moins un document de référence est cité
La justesse des réponses sera notée par le juge local à l'étape d'évaluation.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1rag.rag import RagPipeline

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--split", default="dev", choices=["dev", "holdout", "all"])
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    lines = (ROOT / "eval" / "golden.jsonl").read_text(encoding="utf-8").splitlines()
    questions = [q for q in map(json.loads, lines) if args.split in ("all", q["split"])][:args.limit]
    pipeline = RagPipeline()
    out = ROOT / "eval" / f"rag_{args.split}.jsonl"
    rows = []
    with out.open("w", encoding="utf-8") as handle:
        for q in questions:
            result = pipeline.answer(q["question"])
            row = {"id": q["id"], "type": q["type"], "source": q["source"], "reference": q["answer"],
                   "gold_docs": q["gold_docs"], **result.to_dict(),
                   "cite_gold": bool(set(result.cited_docs) & set(q["gold_docs"]))}
            row.pop("sources")
            rows.append(row)
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            print(f"{q['id']} [{q['type']}] {result.generation_s:.0f}s valide={result.valid} → {result.answer[:150]}", flush=True)
    df = pd.DataFrame(rows)
    df["latence_s"] = df["retrieval_s"] + df["generation_s"]
    print("\n=== Par type de question ===")
    print(df.groupby("type").agg(n=("id", "size"), valide=("valid", "mean"), abstention=("abstained", "mean"),
                                 cite_gold=("cite_gold", "mean"), latence_s=("latence_s", "mean"),
                                 tokens_in=("tokens_in", "mean"), tokens_out=("tokens_out", "mean")).round(2).to_string())
    print(f"\nTotal : {len(df)} questions | valides {df.valid.mean():.0%} | 2e essai nécessaire {(df.attempts > 1).mean():.0%} | "
          f"latence médiane {df.latence_s.median():.1f} s | tokens {int(df.tokens_in.sum())} entrée, {int(df.tokens_out.sum())} sortie | "
          f"coût réel 0 €, coût théorique {df.theoretical_cost_usd.sum():.4f} $")


if __name__ == "__main__":
    main()
