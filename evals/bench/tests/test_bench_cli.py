"""Behaviour tests for settings, prompts, result files and the command line."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from conftest import ROOT, FakeServer, env_example_values, unquote
from llm_bench.cli import main
from llm_bench.config import VARIABLES, ConfigError, load_config
from llm_bench.prompts import build_messages
from llm_bench.report import safe_label


def test_env_example_lists_every_setting_the_tool_reads() -> None:
    documented = env_example_values()
    missing = [v.name for v in VARIABLES if v.name not in documented]
    assert missing == []


def test_the_documented_defaults_are_valid() -> None:
    config = load_config(env_example_values())
    assert config.lengths == [300, 1000, 2000, 3000]
    assert config.marks.max_gap_max_s == config.stall_timeout_s


def test_the_documented_defaults_switch_thinking_off() -> None:
    # The default model thinks; without this switch every run ends without an answer.
    assert load_config(env_example_values()).extra_body == {"reasoning_effort": "none"}


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("""'{"reasoning_effort":"none"}'""", '{"reasoning_effort":"none"}'),
        ('"quiet"', "quiet"),
        ("quiet", "quiet"),
        ("", ""),
        ("'", "'"),
    ],
)
def test_env_values_lose_their_surrounding_quotes_like_uv_reads_them(raw: str, value: str) -> None:
    assert unquote(raw) == value


def test_code_reads_no_variable_that_is_not_documented() -> None:
    # Any os.environ / getenv use outside config.py would bypass .env.example.
    source = ROOT / "evals" / "bench" / "src" / "llm_bench"
    offenders = [
        p.name
        for p in source.glob("*.py")
        if p.name not in ("config.py", "cli.py") and re.search(r"os\.environ|getenv", p.read_text())
    ]
    assert offenders == []


def test_a_missing_setting_is_named_instead_of_guessed() -> None:
    values = env_example_values()
    del values["BENCH_RUNS"]
    with pytest.raises(ConfigError, match="BENCH_RUNS is not set"):
        load_config(values)


def test_every_invalid_setting_is_reported_at_once() -> None:
    values = env_example_values() | {"BENCH_RUNS": "many", "BENCH_CACHE_MODE": "sometimes"}
    with pytest.raises(ConfigError) as error:
        load_config(values)
    assert "BENCH_RUNS" in str(error.value)
    assert "BENCH_CACHE_MODE" in str(error.value)


def test_longer_targets_give_longer_prompts() -> None:
    sizes = [len(build_messages(n)[1]["content"]) for n in (300, 1000, 3000)]
    assert sizes == sorted(sizes)
    assert sizes[-1] > 3 * sizes[0]


def test_fresh_prompts_start_differently_and_repeated_ones_identically() -> None:
    assert build_messages(300, "a")[0] != build_messages(300, "b")[0]
    assert build_messages(300, "a") == build_messages(300, "a")


def test_repeated_mode_shares_the_opening_but_never_the_whole_prompt(
    fake_server: FakeServer, environ: dict[str, str]
) -> None:
    # Otherwise the server could reuse the entire prompt and report a near-zero wait.
    environ["LLM_BASE_URL"] = fake_server.base_url
    assert main(["--cache-mode", "repeated", "--runs", "3"], environ) == 0
    sent: list[list[dict[str, str]]] = []
    for body in fake_server.behaviour.requests:
        messages = body["messages"]
        assert isinstance(messages, list)
        sent.append(messages)
    assert all(m[0] == sent[0][0] for m in sent)  # identical system message
    assert len({m[1]["content"] for m in sent}) == len(sent)  # every user message unique


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LLM_STALL_TIMEOUT_SECONDS", "nan"),
        ("LATENCY_TTFT_P95_TARGET_SECONDS", "inf"),
        ("BENCH_TEMPERATURE", "nan"),
        ("BENCH_EXTRA_BODY", '{"top_p": NaN}'),
    ],
)
def test_rejects_values_that_are_not_real_numbers(name: str, value: str) -> None:
    with pytest.raises(ConfigError, match=name):
        load_config(env_example_values() | {name: value})


@pytest.mark.parametrize(
    "option", [["--runs", "1000"], ["--warmup", "50"], ["--max-tokens", "30000"]]
)
def test_values_above_the_safety_limits_stop_before_any_request(
    fake_server: FakeServer, environ: dict[str, str], option: list[str]
) -> None:
    environ["LLM_BASE_URL"] = fake_server.base_url
    with pytest.raises(SystemExit) as exit_info:
        main(option, environ)
    assert exit_info.value.code == 2
    assert fake_server.behaviour.requests == []


def test_an_unwritable_results_folder_stops_before_any_request(
    fake_server: FakeServer, environ: dict[str, str], tmp_path: Path
) -> None:
    blocker = tmp_path / "a-file"
    blocker.write_text("not a folder")
    environ["LLM_BASE_URL"] = fake_server.base_url
    environ["BENCH_OUTPUT_DIR"] = str(blocker / "results")
    with pytest.raises(SystemExit) as exit_info:
        main([], environ)
    assert exit_info.value.code == 2
    assert fake_server.behaviour.requests == []


@pytest.mark.parametrize("warmup", ["0", "1"])
def test_stops_after_the_first_request_when_a_model_only_thinks(
    fake_server: FakeServer,
    environ: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    warmup: str,
) -> None:
    # With unchanged settings every later request would end the same way.
    fake_server.behaviour.reasoning = ["hmm", " thinking"]
    fake_server.behaviour.tokens = []
    environ["LLM_BASE_URL"] = fake_server.base_url
    environ["BENCH_EXTRA_BODY"] = ""  # the switch not set: the hint must name it
    assert main(["--runs", "5", "--warmup", warmup], environ) == 1
    assert len(fake_server.behaviour.requests) == 1
    err = capsys.readouterr().err
    assert "stopped: the first request ended without a visible answer" in err
    assert """BENCH_EXTRA_BODY='{"reasoning_effort":"none"}'""" in err
    assert list(Path(environ["BENCH_OUTPUT_DIR"]).iterdir()) == []  # empty folder removed


def test_the_hint_differs_when_the_thinking_switch_was_already_sent(
    fake_server: FakeServer, environ: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    fake_server.behaviour.reasoning = ["hmm"]
    fake_server.behaviour.tokens = []
    environ["LLM_BASE_URL"] = fake_server.base_url
    assert main(["--extra-body", '{"reasoning_effort":"none"}'], environ) == 1
    assert "BENCH_EXTRA_BODY is set, but the model still only thought" in capsys.readouterr().err


def test_a_prompt_length_that_keeps_failing_is_cut_short(
    fake_server: FakeServer, environ: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    fake_server.behaviour.status = 500
    environ["LLM_BASE_URL"] = fake_server.base_url
    assert main(["--runs", "5", "--fail-fast-runs", "2"], environ) == 1
    assert len(fake_server.behaviour.requests) == 2
    assert "skipping the remaining 3 run(s), the first 2 all failed (http status 500)" in (
        capsys.readouterr().err
    )
    (folder,) = Path(environ["BENCH_OUTPUT_DIR"]).iterdir()
    scenario = json.loads((folder / "summary.json").read_text())["scenarios"][0]
    assert scenario["runs"] == 2  # failures are still recorded


def test_zero_fail_fast_runs_never_skips(fake_server: FakeServer, environ: dict[str, str]) -> None:
    fake_server.behaviour.status = 500
    environ["LLM_BASE_URL"] = fake_server.base_url
    assert main(["--runs", "3", "--fail-fast-runs", "0"], environ) == 1
    assert len(fake_server.behaviour.requests) == 3


def test_extra_json_stripped_of_its_quotes_gets_a_quoting_hint() -> None:
    # What `uv run --env-file` makes of an unquoted {"reasoning_effort":"none"}.
    values = env_example_values() | {"BENCH_EXTRA_BODY": "{reasoning_effort:none}"}
    with pytest.raises(ConfigError, match="wrap the JSON in single quotes"):
        load_config(values)


@pytest.mark.parametrize("label", ["../../etc", "/abs/path", "a/b\\c", "..", ""])
def test_a_label_can_never_leave_the_results_folder(label: str) -> None:
    cleaned = safe_label(label)
    assert "/" not in cleaned
    assert "\\" not in cleaned
    assert not cleaned.startswith(".")
    assert cleaned


def test_a_run_writes_results_without_the_server_address(
    fake_server: FakeServer, environ: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    environ["LLM_BASE_URL"] = fake_server.base_url
    assert main([], environ) == 0
    (folder,) = Path(environ["BENCH_OUTPUT_DIR"]).iterdir()
    summary = json.loads((folder / "summary.json").read_text())
    assert summary["scenarios"][0]["runs"] == 2
    assert summary["loaded_models"] == [{"model": "fake", "size_bytes": 10, "size_vram_bytes": 0}]
    assert len((folder / "runs.jsonl").read_text().splitlines()) == 2
    for name in ("summary.json", "summary.md", "runs.jsonl"):
        assert "127.0.0.1" not in (folder / name).read_text()
    output = capsys.readouterr()
    assert "Benchmark: quiet" in output.out
    assert "Thinking runs" in output.out
    assert "length ~300 run 2/2: first word" in output.err  # one log line per request
    assert "127.0.0.1" not in output.err


def test_a_command_line_option_overrides_its_setting(
    fake_server: FakeServer, environ: dict[str, str]
) -> None:
    environ["LLM_BASE_URL"] = fake_server.base_url
    assert main(["--runs", "1", "--concurrency", "2"], environ) == 0
    (folder,) = Path(environ["BENCH_OUTPUT_DIR"]).iterdir()
    assert len((folder / "runs.jsonl").read_text().splitlines()) == 2  # 1 run x 2 at once


def test_invalid_settings_stop_before_any_request(
    fake_server: FakeServer, environ: dict[str, str]
) -> None:
    environ["LLM_BASE_URL"] = "ftp://example.org/v1"
    with pytest.raises(SystemExit) as exit_info:
        main([], environ)
    assert exit_info.value.code == 2
    assert fake_server.behaviour.requests == []


def test_exits_with_failure_when_every_request_fails(environ: dict[str, str]) -> None:
    environ["LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
    assert main([], environ) == 1
