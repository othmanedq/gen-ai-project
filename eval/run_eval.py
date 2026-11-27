"""Évaluation finale : la commande lancée par le jury.

    uv run python eval/run_eval.py --questions eval/golden.jsonl --out eval/

Écrit <out>/results.jsonl, une ligne par question, avec les champs demandés : réponse (answer),
sources citées (cited_sources), documents retrouvés (retrieved_docs, dans l'ordre du classement),
tokens d'entrée et de sortie, latence, appels d'outils (tool_calls) et raison d'arrêt (stop_reason).
S'y ajoutent le chemin choisi par l'aiguilleur, les garde-fous déclenchés et le coût théorique.
Écrit aussi <out>/results_summary.json (résumé chiffré) et <out>/logs/results_traces.jsonl (traces complètes).

ATTENTION : sans --split, TOUTES les questions sont lancées, y compris les 10 tenues à l'écart.
Pendant le réglage, utiliser par exemple :
    uv run python eval/run_eval.py --questions eval/golden.jsonl --out eval/runs/dev/ --split dev

Prérequis, vérifiés au démarrage :
    - Ollama lancé, avec le modèle de config.GENERATOR_MODEL (ollama pull qwen2.5:3b) ;
    - index construit : uv run python scripts/build_index.py, puis uv run python scripts/add_trap_docs.py.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from f1rag import config  # noqa: E402


def preflight(model: str = config.GENERATOR_MODEL) -> list[str]:
    """Vérifie ce qu'il faut avant de lancer 40 questions ; renvoie la liste des problèmes."""
    problems = []
    chunks_path = config.PROCESSED_DIR / "chunks_contexte.parquet"
    if not chunks_path.exists() or not (config.INDEX_DIR / "qdrant").exists():
        problems.append("Index absent. Le construire (environ 25 min) : uv run python scripts/build_index.py "
                        "puis uv run python scripts/add_trap_docs.py")
    else:
        import pandas as pd
        doc_ids = pd.read_parquet(chunks_path, columns=["doc_id"])["doc_id"]
        if not doc_ids.str.startswith("PIEGE-").any():               # sinon q39 tourne sans son document piège
            problems.append("Documents pièges absents de l'index : uv run python scripts/add_trap_docs.py")
    try:
        models = requests.get(f"{config.OLLAMA_HOST}/api/tags", timeout=5).json().get("models", [])
        names = {m.get("name", "") for m in models}
        if model not in names and f"{model}:latest" not in names:
            problems.append(f"Modèle {model} absent d'Ollama : ollama pull {model}")
    except (requests.RequestException, ValueError):
        problems.append(f"Ollama ne répond pas sur {config.OLLAMA_HOST} : lancer l'application Ollama (ou `ollama serve`).")
    return problems


def provenance(model: str = config.GENERATOR_MODEL) -> dict:
    """Relie les chiffres au code et au modèle exacts : commit git, modifications non commitées, empreinte du modèle."""
    root = Path(__file__).resolve().parents[1]

    def git(*cmd: str) -> str:
        try:
            return subprocess.run(["git", *cmd], cwd=root, capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    try:
        models = requests.get(f"{config.OLLAMA_HOST}/api/tags", timeout=5).json().get("models", [])
        digest = next((m.get("digest", "") for m in models if m.get("name") in (model, f"{model}:latest")), "")
    except (requests.RequestException, ValueError):
        digest = ""
    # Mesuré AVANT la boucle, et sans les fichiers non suivis : les résultats écrits ne rendent pas le code « sale ».
    return {"git_commit": git("rev-parse", "HEAD") or None,
            "git_dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
            "generator": model, "generator_digest": digest[:12] or None}


def load_questions(path: Path, split: str, limit: int | None) -> list[dict]:
    questions = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if split != "all":
        questions = [q for q in questions if q.get("split") == split]
    return questions[:limit]


def to_row(q: dict, result) -> dict:
    """Une ligne de results.jsonl : d'abord les champs exigés, puis les champs utiles à l'analyse."""
    return {
        "id": q["id"],
        "question": q["question"],
        "answer": result.answer,
        "cited_sources": result.sources,
        "retrieved_docs": result.retrieved_docs,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "latency_s": round(result.latency_s, 2),
        "tool_calls": [{"tool": s.tool, "arguments": s.arguments, "is_error": s.is_error} for s in result.steps],
        "stop_reason": result.stop_reason,
        "route": result.route,
        "iterations": result.iterations,
        "confidence": result.confidence,
        "guardrail_events": result.guardrail_events,
        "theoretical_cost_usd": round(result.theoretical_cost_usd, 6),
        "reference": q.get("answer"),
        "gold_docs": q.get("gold_docs", []),
        "type": q.get("type"),
        "split": q.get("split"),
    }


def error_row(q: dict, err: Exception, latency_s: float) -> dict:
    """Une question qui a planté reste dans les résultats, avec sa raison d'arrêt."""
    return {"id": q["id"], "question": q["question"], "answer": "", "cited_sources": [], "retrieved_docs": [],
            "tokens_in": 0, "tokens_out": 0, "latency_s": round(latency_s, 2), "tool_calls": [],
            "stop_reason": f"erreur : {type(err).__name__}: {str(err)[:200]}", "route": "aucune", "iterations": 0,
            "confidence": "faible", "guardrail_events": [], "theoretical_cost_usd": 0.0, "reference": q.get("answer"),
            "gold_docs": q.get("gold_docs", []), "type": q.get("type"), "split": q.get("split")}


def summarize(rows: list[dict]) -> dict:
    """Mesures globales calculées par du code (la justesse des réponses est notée à part par le juge)."""
    with_gold = [r for r in rows if r["gold_docs"]]                   # y compris gold_docs = ["table"]
    # Recherche : seuls les vrais documents comptent ("table" n'est pas dans l'index).
    searched = [r for r in with_gold if r["retrieved_docs"] and set(r["gold_docs"]) - {"table"}]
    latencies = [r["latency_s"] for r in rows]
    return {
        "n_questions": len(rows),
        "stop_reasons": dict(Counter(r["stop_reason"] for r in rows)),
        "routes": dict(Counter(r["route"] for r in rows)),
        "abstentions": sum(config.ABSTENTION.rstrip(".") in r["answer"] for r in rows),
        "latency_s": {"median": round(statistics.median(latencies), 1) if latencies else None,
                      "mean": round(statistics.mean(latencies), 1) if latencies else None,
                      "max": max(latencies, default=None)},
        "tokens": {"in_total": sum(r["tokens_in"] for r in rows), "out_total": sum(r["tokens_out"] for r in rows),
                   "per_question_mean": round(sum(r["tokens_in"] + r["tokens_out"] for r in rows) / max(len(rows), 1))},
        "tool_calls": {"total": sum(len(r["tool_calls"]) for r in rows),
                       "errors": sum(c["is_error"] for r in rows for c in r["tool_calls"])},
        "cost": {"real_eur": 0.0, "theoretical_usd": round(sum(r["theoretical_cost_usd"] for r in rows), 4),
                 "reference_price_per_mtok_usd": config.REFERENCE_PRICE_PER_MTOK},
        # Recherche : parmi les questions qui ont des gold_docs ET qui sont passées par la recherche,
        # part où au moins un document de référence a été retrouvé, puis cité.
        "retrieval": {"questions_with_gold_and_search": len(searched),
                      "gold_retrieved": round(sum(bool(set(r["gold_docs"]) & set(r["retrieved_docs"])) for r in searched)
                                              / max(len(searched), 1), 3),
                      "gold_cited": round(sum(bool(set(r["gold_docs"]) & set(r["cited_sources"])) for r in with_gold)
                                          / max(len(with_gold), 1), 3)},
        "models": {"embeddings": config.EMBED_MODEL, "reranker": config.RERANK_MODEL},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Évaluation finale de l'assistant F1 sur un fichier de questions.")
    parser.add_argument("--questions", type=Path, default=Path("eval/golden.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("eval/"))
    parser.add_argument("--split", default="all", choices=["all", "dev", "holdout"],
                        help="all (défaut, commande du jury) inclut les questions tenues à l'écart")
    parser.add_argument("--limit", type=int, default=None, help="pour un essai rapide sur les N premières questions")
    parser.add_argument("--model", default=config.GENERATOR_MODEL,
                        help=f"modèle Ollama du générateur et de l'agent (défaut : {config.GENERATOR_MODEL}) ; "
                             f"ex. {config.SMALL_MODEL} pour la comparaison petit / grand modèle")
    args = parser.parse_args()

    problems = preflight(args.model)
    if problems:
        print("Impossible de lancer l'évaluation :\n- " + "\n- ".join(problems), file=sys.stderr)
        sys.exit(1)

    questions = load_questions(args.questions, args.split, args.limit)
    if not questions:
        print(f"Aucune question à lancer dans {args.questions} (split = {args.split}).", file=sys.stderr)
        sys.exit(1)

    from f1rag.assistant import Assistant                     # import tardif : charge les modèles (lent)
    from f1rag.llm import OllamaClient

    print(f"Chargement des modèles et de l'index (générateur : {args.model})…", flush=True)
    assistant = Assistant(llm=OllamaClient(args.model))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "logs").mkdir(exist_ok=True)
    started = dt.datetime.now().isoformat(timespec="seconds")
    origin = provenance(args.model)
    rows = []
    with (args.out / "results.jsonl").open("w", encoding="utf-8") as out, \
            (args.out / "logs" / "results_traces.jsonl").open("w", encoding="utf-8") as traces:
        for n, q in enumerate(questions, start=1):
            start = time.perf_counter()
            try:
                result = assistant.run(q["question"])
                row = to_row(q, result)
                traces.write(json.dumps({"id": q["id"], **result.to_dict()}, ensure_ascii=False, default=str) + "\n")
            except Exception as err:                          # noqa: BLE001 : une question ne doit pas arrêter les autres
                row = error_row(q, err, time.perf_counter() - start)
            rows.append(row)
            out.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            out.flush()
            traces.flush()
            print(f"[{n}/{len(questions)}] {q['id']} {row['route']} {row['latency_s']:.0f}s arrêt={row['stop_reason']} "
                  f"→ {row['answer'][:120]}", flush=True)

    summary = {"started_at": started, "questions_file": str(args.questions), "split": args.split,
               **origin, **summarize(rows)}
    (args.out / "results_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(rows)} questions → {args.out / 'results.jsonl'}")
    print(f"Arrêts : {summary['stop_reasons']} | latence médiane {summary['latency_s']['median']} s | "
          f"{summary['tokens']['per_question_mean']} tokens par question | coût réel 0 €, "
          f"théorique {summary['cost']['theoretical_usd']} $")


if __name__ == "__main__":
    main()
