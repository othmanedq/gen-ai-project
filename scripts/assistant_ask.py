"""Pose une question à l'assistant complet (aiguilleur, puis RAG ou agent) et affiche sa trace.

C'est le chemin que suit l'évaluation (eval/run_eval.py) : à utiliser pour une question posée en
direct pendant la démo.

Usage :
    uv run python scripts/assistant_ask.py "Combien de Grands Prix Michael Schumacher a-t-il gagnés en carrière ?"
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1rag.assistant import Assistant


def main() -> None:
    question = " ".join(sys.argv[1:]).strip()
    if not question:
        raise SystemExit(__doc__)
    result = Assistant().run(question)
    print(f"\nchemin : {result.route}")
    for event in result.guardrail_events:
        print("garde-fou   :", event)
    for step in result.steps:
        print(f"\n--- étape {step.iteration} ({step.latency_s:.0f} s, {step.tokens_in}+{step.tokens_out} tokens)")
        print("action      :", step.tool, step.arguments)
        print("observation :", ("ERREUR " if step.is_error else "") + step.observation[:400].replace("\n", " "))
    print(f"\nRÉPONSE : {result.answer}\nsources : {result.sources}")
    print(f"arrêt : {result.stop_reason} | {result.iterations} étapes | {result.latency_s:.0f} s | "
          f"{result.tokens_in}+{result.tokens_out} tokens | coût réel 0 €, théorique {result.theoretical_cost_usd:.4f} $")


if __name__ == "__main__":
    main()
