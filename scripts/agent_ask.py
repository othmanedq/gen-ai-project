"""Pose une question à l'agent et affiche sa trace complète.

Usage :
    uv run python scripts/agent_ask.py "Quel pilote a le plus de victoires à Monaco ?"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1rag.agent import Agent


def main() -> None:
    result = Agent().run(" ".join(sys.argv[1:]))
    for step in result.steps:
        print(f"\n--- étape {step.iteration} ({step.latency_s:.0f} s, {step.tokens_in}+{step.tokens_out} tokens)")
        if step.thought:
            print("pensée      :", step.thought[:300])
        print("action      :", step.tool, step.arguments)
        print("observation :", ("ERREUR " if step.is_error else "") + step.observation[:400].replace("\n", " "))
    print(f"\nRÉPONSE : {result.answer}\nsources : {result.sources} | confiance : {result.confidence}")
    print(f"arrêt : {result.stop_reason} | {result.iterations} étapes | {result.latency_s:.0f} s | "
          f"{result.tokens_in}+{result.tokens_out} tokens | garde-fous : {result.guardrail_events}")


if __name__ == "__main__":
    main()
