import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

import yaml

EVAL_DIR = Path(__file__).parent
sys.path.insert(0, str(EVAL_DIR.parent))
sys.path.insert(0, str(EVAL_DIR))

os.environ.setdefault("DOC_AGENT_DB", str(EVAL_DIR / "eval.db"))

from doc_agent.agent import build_agent, MODEL_ID, MODEL_REASONING_EFFORT
from doc_agent.citations import extract_cited_chunks
from doc_agent.storage import (
    init_db,
    list_documents,
    upsert_document,
    chunk_text,
    insert_chunks,
)
from score import score_correctness, score_citation, score_groundedness
from run_meta import describe_settings, load_run
from baseline import BASELINE_PATH, format_comparison, load_baseline, save_baseline

FIXTURES_DIR = EVAL_DIR / "fixtures"
QUESTIONS_PATH = EVAL_DIR / "questions.yaml"
RESULTS_DIR = EVAL_DIR / "results"

CSV_FIELDS = [
    "id",
    "doc",
    "question",
    "correctness_score",
    "correctness_label",
    "citation_score",
    "groundedness",
    "cited_chunks",
    "expected_chunks",
    "latency_s",
    "answer_excerpt",
]

ANSWER_EXCERPT_LIMIT = 200

FIXTURES = {
    "Home_Workout_Routine": "home_workout_routine.txt",
    "Life_Story": "life_story.txt",
    "LinkedIn_Profile": "linkedin_profile.txt",
}


def seed_fixtures() -> None:
    init_db()
    existing = {name for name, _created_at in list_documents()}

    for doc_name, filename in FIXTURES.items():
        if doc_name in existing:
            continue

        text = (FIXTURES_DIR / filename).read_text(encoding="utf-8")
        created_at_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

        doc_id = upsert_document(doc_name, created_at_iso)
        chunks = chunk_text(text)
        insert_chunks(doc_id, chunks)


def load_questions() -> list[dict]:
    with QUESTIONS_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_run_meta(agent, run_id: str) -> dict:
    """The settings that produced a run, saved next to its answers."""
    return {
        "run_id": run_id,
        "model_id": MODEL_ID,
        # None means the model's own default, which may or may not think.
        "reasoning_effort": MODEL_REASONING_EFFORT,
        "max_steps": agent.max_steps,
    }


def run_questions(questions: list[dict], run_id: str) -> tuple[Path, dict, list[dict]]:
    """
    Ask every question to a single, real agent instance and record what it
    returns. Nothing is scored here -- this only captures raw answers.
    """
    agent = build_agent(verbose=0)
    meta = build_run_meta(agent, run_id)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    results_path = RESULTS_DIR / f"run_{run_id}.json"

    results: list[dict] = []

    for q in questions:
        prompt = (
            f"Document name: {q['doc']}\n"
            f"User question: {q['question']}\n"
            "Answer the question about this document."
        )

        started = time.monotonic()
        row = {"id": q["id"], "doc": q["doc"], "question": q["question"]}

        try:
            # final_answer() can return any value (a number, a list...), so
            # normalize to text the same way the UI does in ui/common.py.
            answer = str(agent.run(prompt))
            row["answer"] = answer
            row["cited_chunks"] = extract_cited_chunks(answer)
            row["error"] = None
        except Exception as e:
            row["answer"] = None
            row["cited_chunks"] = []
            row["error"] = str(e)

        row["latency_seconds"] = round(time.monotonic() - started, 3)
        results.append(row)
        print(
            f"[{len(results)}/{len(questions)}] {q['id']}: {row['latency_seconds']:.0f}s"
            f"{' ERROR' if row['error'] else ''}",
            flush=True,
        )

        # Write after every question so a crash mid-run doesn't lose earlier
        # answers -- the file is always valid, complete JSON up to this point.
        with results_path.open("w", encoding="utf-8") as f:
            json.dump({"meta": meta, "results": results}, f, indent=2, ensure_ascii=False)

    return results_path, meta, results


def _excerpt(text: str | None, limit: int = ANSWER_EXCERPT_LIMIT) -> str:
    text = text or ""
    return text[:limit] + ("..." if len(text) > limit else "")


def build_report_rows(questions: list[dict], results: list[dict]) -> list[dict]:
    """
    Score every question/result pair and flatten it into one CSV-ready row.
    Columns that don't apply to a question (e.g. correctness for an
    abstention question) are left blank rather than filled with a fake 0.
    """
    results_by_id = {r["id"]: r for r in results}
    rows: list[dict] = []

    for q in questions:
        r = results_by_id.get(q["id"], {})
        answer = r.get("answer")
        error = r.get("error")
        # Re-extracted from the answer rather than read from the capture, so
        # --replay picks up changes to the citation parser.
        cited_chunks = extract_cited_chunks(answer)

        row = {
            "id": q["id"],
            "doc": q["doc"],
            "question": q["question"],
            "correctness_score": "",
            "correctness_label": "",
            "citation_score": "",
            "groundedness": "",
            "cited_chunks": ";".join(str(c) for c in cited_chunks),
            "expected_chunks": ";".join(str(c) for c in q["expected_chunks"]),
            "latency_s": r.get("latency_seconds", ""),
            "answer_excerpt": _excerpt(f"ERROR: {error}" if error else answer),
        }

        if q.get("expects_abstain"):
            row["groundedness"] = score_groundedness(answer)
        else:
            score, label = score_correctness(answer, q["expected_keywords"])
            row["correctness_score"] = round(score, 3)
            row["correctness_label"] = label
            row["citation_score"] = score_citation(cited_chunks, q["expected_chunks"])

        rows.append(row)

    return rows


def write_report_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def compute_summary(rows: list[dict]) -> dict:
    """The run's headline numbers; also what gets saved as the baseline."""
    non_abstain = [r for r in rows if r["correctness_score"] != ""]
    abstain = [r for r in rows if r["groundedness"] != ""]
    errored = [r for r in rows if r["answer_excerpt"].startswith("ERROR:")]
    latencies = [r["latency_s"] for r in rows if r["latency_s"] != ""]

    return {
        "questions": len(rows),
        "mean_correctness": (
            round(mean(r["correctness_score"] for r in non_abstain), 3) if non_abstain else None
        ),
        "citation_match_pct": (
            round(mean(r["citation_score"] for r in non_abstain) * 100, 1) if non_abstain else None
        ),
        "groundedness_pass_pct": (
            round(mean(1.0 if r["groundedness"] else 0.0 for r in abstain) * 100, 1)
            if abstain
            else None
        ),
        "errors": len(errored),
        "total_latency_s": round(sum(latencies), 1),
    }


def print_summary(rows: list[dict], meta: dict, baseline: dict | None) -> None:
    summary = compute_summary(rows)

    def show(value: float | None, fmt: str, suffix: str = "") -> str:
        return "n/a" if value is None else f"{value:{fmt}}{suffix}"

    def worst_key(r: dict) -> float:
        if r["groundedness"] != "":
            return 1.0 if r["groundedness"] else 0.0
        return r["correctness_score"]

    worst = sorted(rows, key=worst_key)[:3]

    print("\n=== Eval summary ===")
    print(describe_settings(meta))
    print(f"Mean correctness (non-abstain): {show(summary['mean_correctness'], '.2f')}")
    print(f"Citation match rate: {show(summary['citation_match_pct'], '.0f', '%')}")
    print(f"Groundedness pass rate (abstain): {show(summary['groundedness_pass_pct'], '.0f', '%')}")
    print(f"Errors: {summary['errors']}/{summary['questions']}")
    print(f"Total time: {summary['total_latency_s']:.0f}s")
    print("Worst-scoring questions:")
    for r in worst:
        print(f"  {r['id']} ({r['doc']}): {worst_key(r):.2f}")

    if baseline:
        print()
        for line in format_comparison(summary, baseline):
            print(line)


def _run_id_from_results_path(path: Path) -> str:
    stem = path.stem  # e.g. "run_20260826T134209Z"
    if stem.startswith("run_"):
        return stem[len("run_"):]
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed fixtures, ask the agent every eval question, score the answers, and report."
    )
    parser.add_argument(
        "--replay",
        type=Path,
        default=None,
        metavar="RUN_JSON",
        help=(
            "Path to a previous eval/results/run_<timestamp>.json. "
            "Re-scores that capture instead of seeding the DB and calling the agent again."
        ),
    )
    parser.add_argument(
        "--only",
        default=None,
        metavar="IDS",
        help="Comma-separated question ids to run, e.g. --only li-01,ls-03. Defaults to all questions.",
    )
    parser.add_argument(
        "--set-baseline",
        action="store_true",
        help="Save this run's settings and scores to eval/baseline.json as the reference for later runs.",
    )
    args = parser.parse_args()
    if args.set_baseline and args.only:
        parser.error("--set-baseline needs a full run: don't combine it with --only")

    questions = load_questions()
    if args.only:
        wanted = {qid.strip() for qid in args.only.split(",") if qid.strip()}
        unknown = wanted - {q["id"] for q in questions}
        if unknown:
            parser.error(f"--only has unknown question ids: {', '.join(sorted(unknown))}")
        questions = [q for q in questions if q["id"] in wanted]

    if args.replay:
        results_path = args.replay.resolve()
        try:
            results_path.relative_to(RESULTS_DIR.resolve())
        except ValueError:
            parser.error(f"--replay must point to a file inside {RESULTS_DIR}")
        if not results_path.is_file():
            parser.error(f"--replay path does not exist: {results_path}")
        meta, results = load_run(results_path)
        # A partial run (made with --only) holds fewer answers: score only those,
        # instead of counting every missing answer as wrong.
        answered = {r["id"] for r in results}
        questions = [q for q in questions if q["id"] in answered]
        run_id = _run_id_from_results_path(results_path)
    else:
        seed_fixtures()
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        results_path, meta, results = run_questions(questions, run_id)

    rows = build_report_rows(questions, results)
    is_full_run = len(questions) == len(load_questions())
    if args.set_baseline and not is_full_run:
        parser.error("--set-baseline needs a full run with every question in questions.yaml")
    # A partial run gets its own report name, so replaying a full run with
    # --only never overwrites that run's full report.
    suffix = "" if is_full_run else "_partial"
    report_path = RESULTS_DIR / f"report_{run_id}{suffix}.csv"
    write_report_csv(rows, report_path)

    print(f"Using results from {results_path}")
    print(f"Wrote report to {report_path}")
    print_summary(rows, meta, load_baseline())

    if args.set_baseline:
        save_baseline(run_id, meta, compute_summary(rows))
        print(f"\nSaved this run as the baseline in {BASELINE_PATH}")


if __name__ == "__main__":
    main()
