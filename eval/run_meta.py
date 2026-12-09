"""
Pure helpers for a run's settings ("meta"): reading run files and
describing their settings. No database access, no agent calls -- like
score.py, that keeps them unit-testable.
"""

import json
from pathlib import Path


def load_run(path: Path) -> tuple[dict, list[dict]]:
    """
    Read a run file. Runs saved before settings were recorded are a bare
    list of answers, so they come back with empty settings.
    """
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return {}, data
    return data["meta"], data["results"]


def describe_settings(meta: dict) -> str:
    """One line with the model settings of a run, for the summary."""
    if not meta:
        return "Model: unknown (run saved before settings were recorded)"

    effort = meta.get("reasoning_effort")
    if effort is None:
        thinking = "model default"
    elif effort == "none":
        thinking = "off (reasoning_effort=none)"
    else:
        thinking = f"reasoning_effort={effort}"

    return f"Model: {meta.get('model_id', 'unknown')}   Thinking: {thinking}"