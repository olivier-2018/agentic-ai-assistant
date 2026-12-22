"""Write benchmark results to disk.

Purpose: one folder per benchmark run, holding the raw records (``runs.jsonl``),
the aggregated numbers (``summary.json``) and a readable table (``summary.md``).

Must not: write outside the chosen results folder, or record the server's
address. Summaries may be quoted in an ADR, and tracked files hold no server
details; the operator names the situation with ``--label`` instead.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from llm_bench.metrics import PassMarks, RunMetrics, pass_marks, summarize
from llm_bench.runner import RunRecord

#: Labels become part of a folder name: letters, digits, dot, dash, underscore.
_LABEL_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_label(label: str) -> str:
    """Reduce a free-text label to a safe folder-name fragment.

    Path separators and ``..`` cannot survive, so a label can never move the
    output outside the results folder.
    """
    cleaned = _LABEL_UNSAFE.sub("-", label).strip("-.")[:40]
    return cleaned or "run"


def summarize_records(records: Sequence[RunRecord], marks: PassMarks) -> list[dict[str, Any]]:
    """One summary per prompt length, with its pass marks."""
    by_length: dict[int, list[RunMetrics]] = {}
    for record in records:
        by_length.setdefault(record.target_tokens, []).append(record.metrics)
    summaries = []
    for length in sorted(by_length):
        summary = summarize(by_length[length])
        summaries.append({"target_tokens": length, **summary, "pass": pass_marks(summary, marks)})
    return summaries


def create_results_folder(base_dir: Path, label: str, now: datetime | None = None) -> Path:
    """Create the new, empty folder for one benchmark run and return its path.

    Called *before* any request: a folder that cannot be created stops the tool
    at once, instead of losing a long run's measurements at the end. The short
    random suffix keeps two runs with the same label in the same second apart.

    Raises:
        OSError: if the folder cannot be created (never overwrites results).
    """
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    folder = base_dir / f"{stamp}_{safe_label(label)}_{secrets.token_hex(2)}"
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def write_results(
    folder: Path,
    label: str,
    settings: dict[str, Any],
    summaries: list[dict[str, Any]],
    records: Sequence[RunRecord],
    loaded_models: list[dict[str, Any]],
) -> None:
    """Write the three result files into ``folder`` (from create_results_folder)."""
    with (folder / "runs.jsonl").open("w", encoding="utf-8") as out:
        for record in records:
            out.write(json.dumps(record.to_dict()) + "\n")
    document = {"settings": settings, "loaded_models": loaded_models, "scenarios": summaries}
    (folder / "summary.json").write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    (folder / "summary.md").write_text(
        render_markdown(label, settings, summaries), encoding="utf-8"
    )


def _fmt(value: Any, digits: int = 2) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    # A "|" in a value (a model name, extra JSON) would break the table.
    return str(value).replace("|", "\\|")


def render_markdown(label: str, settings: dict[str, Any], summaries: list[dict[str, Any]]) -> str:
    """A readable table of the scenarios and whether each meets the pass marks."""
    lines = [
        f"# Benchmark: {safe_label(label)}",
        "",
        "| Setting | Value |",
        "| --- | --- |",
        *(f"| {key} | {_fmt(value)} |" for key, value in settings.items()),
        "",
        "| Prompt (target / measured tokens) | Runs | Errors | Thinking runs "
        "| TTFT p50 / p95 / max (s) | tok/s median / min | Longest pause (s) "
        "| Total p95 (s) | Passes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in summaries:
        marks = s["pass"]
        verdict = (
            "yes"
            if all(marks.values())
            else "no: " + ", ".join(k for k, ok in marks.items() if not ok)
        )
        lines.append(
            f"| {s['target_tokens']} / {_fmt(s['prompt_tokens_median'], 0)} | {s['runs']} "
            f"| {s['errors']} | {s['reasoning_runs']} "
            f"| {_fmt(s['ttft_p50_s'])} / {_fmt(s['ttft_p95_s'])} / "
            f"{_fmt(s['ttft_max_s'])} | {_fmt(s['tok_s_median'], 1)} / {_fmt(s['tok_s_min'], 1)} "
            f"| {_fmt(s['max_gap_s'])} | {_fmt(s['total_p95_s'])} | {verdict} |"
        )
    lines.append("")
    return "\n".join(lines)
