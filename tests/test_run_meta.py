import json
import sys
from pathlib import Path

# eval/ isn't a package, so make its contents importable (same as test_eval_scoring.py).
EVAL_DIR = Path(__file__).resolve().parents[1] / "eval"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from run_meta import describe_settings, load_run  # noqa: E402


def test_describe_settings_thinking_off():
    meta = {"model_id": "ornith:9b", "reasoning_effort": "none"}
    assert describe_settings(meta) == "Model: ornith:9b   Thinking: off (reasoning_effort=none)"


def test_describe_settings_model_default():
    meta = {"model_id": "qwen3.8", "reasoning_effort": None}
    assert describe_settings(meta) == "Model: qwen3.8   Thinking: model default"


def test_describe_settings_old_run_without_settings():
    assert describe_settings({}).startswith("Model: unknown")


def test_load_run_reads_old_list_format(tmp_path):
    path = tmp_path / "run_old.json"
    path.write_text(json.dumps([{"id": "hw-01"}]), encoding="utf-8")
    assert load_run(path) == ({}, [{"id": "hw-01"}])


def test_load_run_reads_new_format(tmp_path):
    meta = {"model_id": "ornith:9b", "reasoning_effort": "none"}
    results = [{"id": "hw-01"}]
    path = tmp_path / "run_new.json"
    path.write_text(json.dumps({"meta": meta, "results": results}), encoding="utf-8")
    assert load_run(path) == (meta, results)