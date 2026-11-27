"""Pose une question au RAG depuis le terminal.

Usage :
    uv run python scripts/ask.py "Qu'est-ce que le Crashgate ?"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1rag.rag import RagPipeline


def main() -> None:
    result = RagPipeline().answer(" ".join(sys.argv[1:]))
    print("\n" + result.answer + "\n")
    for source in result.sources:
        print(f"[{source['n']}] {source['title']} — {source['section'] or 'introduction'} ({source['url']})")
    print(f"\ntokens : {result.tokens_in} entrée, {result.tokens_out} sortie | recherche {result.retrieval_s:.1f} s, "
          f"génération {result.generation_s:.1f} s | essais : {result.attempts} | valide : {result.valid} | "
          f"coût réel 0 €, coût théorique {result.theoretical_cost_usd:.5f} $")


if __name__ == "__main__":
    main()
