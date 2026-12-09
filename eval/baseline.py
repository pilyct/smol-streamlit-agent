"""
The baseline: the reference run every new eval run is compared against.
Stored in eval/baseline.json, which is tracked in git (eval/results/ is
not), so the comparison works on any clone. Pure helpers, no agent calls.
"""

import json
from pathlib import Path

from run_meta import describe_settings

BASELINE_PATH = Path(__file__).parent / "baseline.json"


def load_baseline(path: Path = BASELINE_PATH) -> dict | None:
    """The saved baseline, or None if none has been set yet."""
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def save_baseline(run_id: str, meta: dict, summary: dict, path: Path = BASELINE_PATH) -> None:
    data = {"run_id": run_id, "meta": meta, "summary": summary}
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def format_comparison(summary: dict, baseline: dict) -> list[str]:
    """Lines comparing this run's summary with the baseline's."""
    base = baseline["summary"]

    # A partial run (--only) can't be compared fairly with a full one.
    if summary["questions"] != base["questions"]:
        return [
            f"Not compared with the baseline: this run has {summary['questions']} "
            f"questions, the baseline has {base['questions']}."
        ]

    def diff(key: str, digits: int) -> str:
        if summary[key] is None or base[key] is None:
            return "n/a"
        change = summary[key] - base[key]
        return f"{summary[key]:.{digits}f} vs {base[key]:.{digits}f} ({change:+.{digits}f})"

    time_change_pct = (
        (summary["total_latency_s"] - base["total_latency_s"]) / base["total_latency_s"] * 100
        if base["total_latency_s"]
        else 0.0
    )

    return [
        f"--- Compared with the baseline (run {baseline['run_id']}) ---",
        f"Baseline {describe_settings(baseline.get('meta', {}))}",
        f"Mean correctness (non-abstain): {diff('mean_correctness', 2)}",
        f"Citation match rate %: {diff('citation_match_pct', 0)}",
        f"Groundedness pass rate %: {diff('groundedness_pass_pct', 0)}",
        f"Errors: {summary['errors']} vs {base['errors']}",
        f"Total time: {summary['total_latency_s']:.0f}s vs {base['total_latency_s']:.0f}s "
        f"({time_change_pct:+.0f}%)",
    ]
