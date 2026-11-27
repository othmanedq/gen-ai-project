"""Lance l'agent sur le golden set, écrit les traces complètes et calcule les mesures de l'agent.

Usage :
    uv run python eval/eval_agent.py                     # questions de réglage, garde-fous actifs
    uv run python eval/eval_agent.py --no-guardrails     # mêmes questions sans garde-fous

Mesures : raisons d'arrêt, nombre d'étapes, taux d'erreurs d'outil, latence, tokens, coût théorique,
et deux contrôles exacts faits par du code :
    abstention     la réponse est la phrase d'abstention (attendu pour les questions hors corpus)
    chiffres_ok    pour les questions dont la preuve est une requête SQL, les valeurs attendues
                   (nom, nombre) figurent dans la réponse
La justesse des réponses rédigées sera notée par le juge local à l'étape d'évaluation.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1rag import config
from f1rag.agent import Agent
from f1rag.assistant import Assistant

ROOT = Path(__file__).resolve().parents[1]


def digits(text: str) -> str:
    """Retire les séparateurs de milliers pour comparer « 4 403 » et « 4403 »."""
    return re.sub(r"(?<=\d)[\s  .](?=\d{3}\b)", "", text)


def expected_values_found(question: dict, answer: str) -> bool | None:
    """Vrai si les valeurs de la première ligne attendue figurent dans la réponse ; None si non applicable."""
    expected = question["check"].get("expected")
    if not expected:
        return None
    haystack = digits(answer).lower()
    values = [v for v in expected[0] if not (isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}|GP-", v))]
    return all((str(int(v)) if isinstance(v, float) and v == int(v) else str(v)).lower() in haystack for v in values)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--split", default="dev", choices=["dev", "holdout", "all"])
    parser.add_argument("--no-guardrails", action="store_true")
    parser.add_argument("--tag", default="")
    parser.add_argument("--mode", default="assistant", choices=["assistant", "agent"],
                        help="assistant = aiguilleur + RAG + agent (système retenu) ; agent = agent seul")
    args = parser.parse_args()
    lines = (ROOT / "eval" / "golden.jsonl").read_text(encoding="utf-8").splitlines()
    questions = [q for q in map(json.loads, lines) if args.split in ("all", q["split"])]
    runner = (Assistant if args.mode == "assistant" else Agent)(use_guardrails=not args.no_guardrails)
    name = f"{args.mode}_{args.split}{'_sans_gardefous' if args.no_guardrails else ''}{args.tag}"
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    with (ROOT / "eval" / f"{name}.jsonl").open("w", encoding="utf-8") as out, \
            (config.LOG_DIR / f"{name}_traces.jsonl").open("w", encoding="utf-8") as traces:
        for q in questions:
            result = runner.run(q["question"])
            steps = result.steps
            row = {"id": q["id"], "type": q["type"], "source": q["source"], "question": q["question"],
                   "reference": q["answer"], "gold_docs": q["gold_docs"], "answer": result.answer,
                   "sources": result.sources, "confidence": result.confidence, "stop_reason": result.stop_reason,
                   "route": result.route, "iterations": result.iterations, "forced_final": result.forced_final, "tool_calls": [s.tool for s in steps],
                   "tool_errors": sum(s.is_error for s in steps), "guardrail_events": result.guardrail_events,
                   "tokens_in": result.tokens_in, "tokens_out": result.tokens_out, "latency_s": round(result.latency_s, 1),
                   "theoretical_cost_usd": result.theoretical_cost_usd,
                   "abstention": config.ABSTENTION.rstrip(".") in result.answer,
                   "chiffres_ok": expected_values_found(q, result.answer)}
            rows.append(row)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            traces.write(json.dumps({"id": q["id"], **result.to_dict()}, ensure_ascii=False) + "\n")
            traces.flush()
            print(f"{q['id']} [{q['type']}] {result.route} {result.latency_s:.0f}s {result.iterations} étapes, arrêt={result.stop_reason}, "
                  f"chiffres_ok={row['chiffres_ok']} → {result.answer[:170]}", flush=True)
    df = pd.DataFrame(rows)
    n_calls = sum(len(r) for r in df.tool_calls)
    print("\n=== Raisons d'arrêt ===")
    print(df.stop_reason.value_counts().to_string())
    print("\n=== Chemin choisi par type de question ===")
    print(pd.crosstab(df["type"], df["route"]).to_string())
    print("\n=== Par type de question ===")
    print(df.groupby("type").agg(n=("id", "size"), termine=("stop_reason", lambda s: (s == "final_answer").mean()),
                                 abstention=("abstention", "mean"), chiffres_ok=("chiffres_ok", lambda s: s.dropna().mean()),
                                 etapes=("iterations", "mean"), latence_s=("latency_s", "mean"),
                                 tokens=("tokens_in", "mean")).round(2).to_string())
    print(f"\nTotal : {len(df)} questions | terminées {(df.stop_reason == 'final_answer').mean():.0%} | étapes moyennes "
          f"{df.iterations.mean():.1f} | conclusions forcées {int(df.forced_final.sum())} | appels d'outil {n_calls}, dont en erreur {df.tool_errors.sum()} "
          f"({df.tool_errors.sum() / max(n_calls, 1):.0%}) | latence médiane {df.latency_s.median():.0f} s | tokens "
          f"{int(df.tokens_in.sum())}+{int(df.tokens_out.sum())} | coût réel 0 €, théorique {df.theoretical_cost_usd.sum():.3f} $")


if __name__ == "__main__":
    main()
