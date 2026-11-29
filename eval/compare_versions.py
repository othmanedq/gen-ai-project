"""Compare deux versions du système à l'aveugle, sur les mêmes questions.

Étape 1, préparer la fiche :
    uv run python eval/compare_versions.py fiche --questions eval/nouvelles_questions.jsonl \
        --a eval/runs/nouv_v1/results.jsonl --b eval/runs/nouv_v2/results.jsonl --out eval/runs/comparaison/

    Écrit fiche_aveugle.csv : pour chaque question, les deux réponses sous les noms « réponse 1 » et
    « réponse 2 », dans un ordre tiré au hasard question par question, sans dire quelle version a
    produit laquelle. La correspondance est écrite à part dans cle.json : ne pas l'ouvrir avant que
    la fiche soit remplie.

Étape 2, une fois la fiche remplie (correct / partiel / incorrect pour chaque réponse) :
    uv run python eval/compare_versions.py score --out eval/runs/comparaison/

    Score de chaque version (exactitude et intervalle de Wilson), différence par bootstrap apparié,
    et les questions où les verdicts diffèrent.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from eval_retrieval import bootstrap_diff  # noqa: E402
from judge import VERDICTS, wilson  # noqa: E402

SEED = 2026


def load_jsonl(path: Path) -> dict[str, dict]:
    return {r["id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r}


def fiche(args: argparse.Namespace) -> None:
    questions = load_jsonl(args.questions)
    runs = {"A": load_jsonl(args.a), "B": load_jsonl(args.b)}
    missing = [q for q in questions if q not in runs["A"] or q not in runs["B"]]
    if missing:
        raise SystemExit(f"Réponses manquantes pour : {missing}")
    args.out.mkdir(parents=True, exist_ok=True)
    sheet, key = args.out / "fiche_aveugle.csv", args.out / "cle.json"
    if sheet.exists():
        raise SystemExit(f"{sheet} existe déjà : non écrasée (elle contient peut-être des verdicts).")
    rng = random.Random(SEED)
    cle = {}
    with sheet.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "question", "reference", "reponse_1", "verdict_1 (correct/partiel/incorrect)",
                         "reponse_2", "verdict_2 (correct/partiel/incorrect)", "commentaire"])
        for qid in sorted(questions):
            ordre = ["A", "B"]
            rng.shuffle(ordre)
            cle[qid] = {"reponse_1": ordre[0], "reponse_2": ordre[1]}
            q = questions[qid]
            writer.writerow([qid, q["question"], q["answer"], runs[ordre[0]][qid]["answer"], "",
                             runs[ordre[1]][qid]["answer"], "", ""])
    key.write_text(json.dumps({"A": str(args.a), "B": str(args.b), "ordre": cle}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"Fiche à l'aveugle : {sheet} ({len(cle)} questions). Correspondance : {key} (ne pas l'ouvrir avant la fin).")


def score(args: argparse.Namespace) -> None:
    key = json.loads((args.out / "cle.json").read_text(encoding="utf-8"))
    with (args.out / "fiche_aveugle.csv").open(encoding="utf-8-sig", newline="") as handle:
        header = handle.readline()
        handle.seek(0)
        rows = list(csv.DictReader(handle, delimiter=max(",;\t", key=header.count)))
    col = {n: next(c for c in rows[0] if c.startswith(f"verdict_{n}")) for n in (1, 2)}
    verdicts = {"A": {}, "B": {}}
    for row in rows:
        for n in (1, 2):
            v = row[col[n]].strip().lower()
            if v not in VERDICTS:
                raise SystemExit(f"{row['id']} : verdict {n} manquant ou invalide (« {row[col[n]]} »)")
            verdicts[key["ordre"][row["id"]][f"reponse_{n}"]][row["id"]] = v
    ids = sorted(verdicts["A"])
    resume = {"n": len(ids), "A": key["A"], "B": key["B"]}
    for version in ("A", "B"):
        correct = sum(verdicts[version][i] == "correct" for i in ids)
        partiel = sum(verdicts[version][i] == "partiel" for i in ids)
        resume[f"score_{version}"] = {"correct": correct, "partiel": partiel, "exactitude": round(correct / len(ids), 3),
                                      "ic95": wilson(correct, len(ids))}
    a = np.array([verdicts["A"][i] == "correct" for i in ids], dtype=float)
    b = np.array([verdicts["B"][i] == "correct" for i in ids], dtype=float)
    diff, low, high = bootstrap_diff(b, a)
    resume["difference_B_moins_A"] = {"diff": round(diff, 3), "ic95": [round(low, 3), round(high, 3)],
                                      "conclusion": "différence significative" if low > 0 or high < 0
                                      else "on ne conclut pas (0 dans l'intervalle)"}
    resume["questions_differentes"] = [{"id": i, "A": verdicts["A"][i], "B": verdicts["B"][i]}
                                       for i in ids if verdicts["A"][i] != verdicts["B"][i]]
    (args.out / "score.json").write_text(json.dumps(resume, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(resume, ensure_ascii=False, indent=1))


def main() -> None:
    parser = argparse.ArgumentParser(description="Comparaison à l'aveugle de deux versions du système.")
    sub = parser.add_subparsers(dest="etape", required=True)
    p = sub.add_parser("fiche")
    p.add_argument("--questions", type=Path, required=True)
    p.add_argument("--a", type=Path, required=True, help="results.jsonl de la version A (ex. v1)")
    p.add_argument("--b", type=Path, required=True, help="results.jsonl de la version B (ex. v2)")
    p.add_argument("--out", type=Path, required=True)
    s = sub.add_parser("score")
    s.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    fiche(args) if args.etape == "fiche" else score(args)


if __name__ == "__main__":
    main()
