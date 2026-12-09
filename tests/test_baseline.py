import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from baseline import format_comparison, load_baseline, save_baseline  # noqa: E402

SUMMARY = {
    "questions": 18,
    "mean_correctness": 0.9,
    "citation_match_pct": 100.0,
    "groundedness_pass_pct": 100.0,
    "errors": 0,
    "total_latency_s": 311.0,
}
BASELINE = {
    "run_id": "20261207T094903Z",
    "meta": {"model_id": "qwen3.8", "reasoning_effort": None},
    "summary": {**SUMMARY, "mean_correctness": 0.89, "total_latency_s": 654.0},
}


def test_load_baseline_returns_none_when_not_set(tmp_path):
    assert load_baseline(tmp_path / "baseline.json") is None


def test_save_then_load_baseline(tmp_path):
    path = tmp_path / "baseline.json"
    save_baseline("20261207T094903Z", BASELINE["meta"], BASELINE["summary"], path)
    assert load_baseline(path) == BASELINE


def test_format_comparison_shows_changes():
    lines = format_comparison(SUMMARY, BASELINE)
    assert "Mean correctness (non-abstain): 0.90 vs 0.89 (+0.01)" in lines
    assert "Total time: 311s vs 654s (-52%)" in lines


def test_format_comparison_skips_partial_runs():
    lines = format_comparison({**SUMMARY, "questions": 1}, BASELINE)
    assert len(lines) == 1
    assert lines[0].startswith("Not compared with the baseline")

def test_format_comparison_handles_missing_metric():
    summary = {**SUMMARY, "groundedness_pass_pct": None}
    lines = format_comparison(summary, BASELINE)
    assert "Groundedness pass rate %: n/a" in lines

