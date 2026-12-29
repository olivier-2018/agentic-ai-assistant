"""Reading a settings file: only plain YAML, safely, with problems that echo nothing.

Why: ADR 0004, section 2. A settings file is input. These tests write files to a
temporary folder and check that the reader refuses every YAML feature it does
not allow, reads only ordinary files within the size limit, and never puts a
value from the file into a problem description.

The unsafe-tag sample would run a harmless ``echo`` if it were ever executed;
the test checks it is refused before anything is built.
"""

import os
from pathlib import Path

import pytest
import yaml

from assistant_api.config.reader import MAX_SETTINGS_BYTES, SettingsError, read_settings
from config_samples import valid_document

EXAMPLE_FILE = Path(__file__).resolve().parents[3] / "assistants" / "example.yaml"


def _write(folder: Path, text: str, name: str = "example.yaml") -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def _valid_yaml() -> str:
    return yaml.safe_dump(valid_document(), sort_keys=False, allow_unicode=True)


def _problems(path: Path) -> list[str]:
    with pytest.raises(SettingsError) as caught:
        read_settings(path)
    return list(caught.value.problems)


def test_reads_a_valid_file(tmp_path: Path) -> None:
    settings = read_settings(_write(tmp_path, _valid_yaml()))
    assert settings.id == "example"
    assert settings.active_profile().profile == "gemma4-e2b"


def test_reads_the_public_example() -> None:
    settings = read_settings(EXAMPLE_FILE)
    assert settings.id == "example"
    assert settings.active_profile().context_tokens == 4096


def test_the_id_must_equal_the_file_name(tmp_path: Path) -> None:
    problems = _problems(_write(tmp_path, _valid_yaml(), name="other.yaml"))
    assert problems == ["id: must equal the file name without .yaml"]


@pytest.mark.parametrize("name", ["example.yml", "example.json", "example"])
def test_the_file_name_must_end_in_yaml(tmp_path: Path, name: str) -> None:
    assert ".yaml" in _problems(_write(tmp_path, _valid_yaml(), name=name))[0]


# --- Size and kind of file ------------------------------------------------------


def test_accepts_a_file_of_exactly_the_size_limit(tmp_path: Path) -> None:
    text = _valid_yaml()
    padding = MAX_SETTINGS_BYTES - len(text.encode("utf-8")) - 2
    path = _write(tmp_path, text + "#" + "x" * padding + "\n")
    assert path.stat().st_size == MAX_SETTINGS_BYTES
    read_settings(path)


def test_refuses_a_file_over_the_size_limit_before_parsing(tmp_path: Path) -> None:
    path = _write(tmp_path, "{ not yaml at all " * (MAX_SETTINGS_BYTES // 10))
    assert _problems(path) == ["the file is larger than 32 KiB"]


def test_refuses_a_symbolic_link(tmp_path: Path) -> None:
    target = _write(tmp_path, _valid_yaml(), name="real.yaml")
    link = tmp_path / "example.yaml"
    link.symlink_to(target)
    assert "a link" in _problems(link)[0]


def test_refuses_a_file_with_a_second_name(tmp_path: Path) -> None:
    path = _write(tmp_path, _valid_yaml())
    os.link(path, tmp_path / "copy.yaml")
    assert "single name" in _problems(path)[0]


def test_refuses_a_folder_and_a_missing_file(tmp_path: Path) -> None:
    (tmp_path / "example.yaml").mkdir()
    assert "ordinary file" in _problems(tmp_path / "example.yaml")[0]
    assert "cannot be opened" in _problems(tmp_path / "missing" / "example.yaml")[0]


def test_refuses_text_that_is_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "example.yaml"
    path.write_bytes("display_name: Café".encode("latin-1"))
    assert _problems(path) == ["the file is not valid UTF-8 text"]


# --- YAML features ---------------------------------------------------------------


@pytest.mark.parametrize("text", ["", "# only a comment\n", "\n\n"])
def test_refuses_an_empty_file(tmp_path: Path, text: str) -> None:
    assert _problems(_write(tmp_path, text)) == ["the file is empty"]


@pytest.mark.parametrize("text", ["- id: example\n", "just text\n", "42\n"])
def test_the_top_must_be_name_value_entries(tmp_path: Path, text: str) -> None:
    assert _problems(_write(tmp_path, text)) == ["the top of the file must be name: value entries"]


def test_refuses_two_documents(tmp_path: Path) -> None:
    problems = _problems(_write(tmp_path, _valid_yaml() + "---\nid: other\n"))
    assert "exactly one document" in problems[0]


@pytest.mark.parametrize(
    "text",
    [
        "a: &shared hello\nb: *shared\n",
        "a: &anchor-only hello\n",
        "base: &b {x: 1}\nother:\n  <<: *b\n",
    ],
)
def test_refuses_anchors_and_aliases(tmp_path: Path, text: str) -> None:
    assert "anchors and aliases" in _problems(_write(tmp_path, text))[0]


def test_refuses_a_billion_laughs_file_at_once(tmp_path: Path) -> None:
    lines = ['a: &a ["lol","lol","lol","lol","lol","lol","lol","lol","lol"]']
    lines += [
        f"{chr(98 + n)}: &{chr(98 + n)} [*{chr(97 + n)},*{chr(97 + n)},*{chr(97 + n)}]"
        for n in range(8)
    ]
    assert "anchors and aliases" in _problems(_write(tmp_path, "\n".join(lines) + "\n"))[0]


def test_refuses_merge_keys(tmp_path: Path) -> None:
    assert "merge keys" in _problems(_write(tmp_path, "other:\n  <<: {x: 1}\n"))[0]


@pytest.mark.parametrize(
    ("text", "key"),
    [("id: a\nid: b\n", "id"), ("notice:\n  version: '1'\n  version: '2'\n", "version")],
)
def test_refuses_repeated_keys_and_names_them(tmp_path: Path, text: str, key: str) -> None:
    problem = _problems(_write(tmp_path, text))[0]
    assert f"repeated key {key}" in problem
    assert "line" in problem


def test_refuses_a_list_or_mapping_used_as_a_name(tmp_path: Path) -> None:
    problem = _problems(_write(tmp_path, "? [a, b]\n: 1\n"))[0]
    assert "keys must be plain names" in problem


def test_reports_rules_across_entries_one_per_line(tmp_path: Path) -> None:
    text = _valid_yaml().replace("profile: qwen35-2b", "profile: gemma4-e2b")
    text = text.replace("display_name: Corner Bakery assistant", "display_name: Hello {name}")
    problems = _problems(_write(tmp_path, text))
    assert "models: profile names must be unique" in problems
    assert "display_name: placeholders such as {name} are not allowed here" in problems


def test_reads_a_file_delivered_in_small_pieces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # os.read may return less than asked for; the reader must keep reading.
    real_read = os.read
    monkeypatch.setattr(os, "read", lambda fd, size: real_read(fd, min(size, 100)))
    assert read_settings(_write(tmp_path, _valid_yaml())).id == "example"


def test_refuses_unsafe_tags_without_running_anything(tmp_path: Path) -> None:
    text = "id: !!python/object/apply:os.system ['echo CANARY']\n"
    problem = _problems(_write(tmp_path, text))[0]
    assert problem.startswith("YAML: line 1")


def test_reports_a_syntax_error_with_its_line(tmp_path: Path) -> None:
    problem = _problems(_write(tmp_path, "id: example\nnotice: [unclosed\n"))[0]
    assert problem.startswith("YAML: line ")


# --- Problems name entries, never values ---------------------------------------


def test_yaml_guessed_types_get_a_hint(tmp_path: Path) -> None:
    text = _valid_yaml().replace("version: 2026-12-29.1", "version: 1.10")
    assert "version: must be text: put the value in quotes" in _problems(_write(tmp_path, text))


def test_reports_every_entry_problem_at_once(tmp_path: Path) -> None:
    text = _valid_yaml().replace("locale: en", "locale: fr").replace("turns: 6", "turns: 99")
    problems = _problems(_write(tmp_path, text))
    assert any(p.startswith("locale:") for p in problems)
    assert any(p.startswith("history.turns:") for p in problems)


def test_names_a_missing_and_an_unknown_entry(tmp_path: Path) -> None:
    text = _valid_yaml().replace("graph: chat\n", "grahp: chat\n")
    problems = _problems(_write(tmp_path, text))
    assert "graph: missing; every entry is required" in problems
    assert any(p.startswith("grahp: unknown entry") for p in problems)


def test_shows_only_plain_entry_names(tmp_path: Path) -> None:
    # Strange names (control characters, very long, secret-looking, numbers)
    # are described, never repeated; plain typos are shown to help fix them.
    secret_like = "sk" + "-" + "CANARY" + "a1b2c3d4" * 3
    text = (
        _valid_yaml()
        + '"bad\\u001bname": 1\n'
        + '"'
        + "y" * 200
        + '": 1\n'
        + f"{secret_like}: 1\n"
        + "12345678901234567890: 1\n"
        + "typo_entry: 1\n"
    )
    problems = _problems(_write(tmp_path, text))
    joined = " ".join(problems)
    assert "\x1b" not in joined
    assert "bad" not in joined
    assert "y" * 10 not in joined
    assert "CANARY" not in joined
    assert "1234567890" not in joined
    assert "typo_entry: unknown entry; check its spelling against the schema" in problems
    assert joined.count("(an entry whose name is not shown)") == 4


def test_a_repeated_secret_looking_key_is_not_repeated(tmp_path: Path) -> None:
    secret_like = "sk" + "-" + "CANARY" + "a1b2c3d4" * 3
    problem = _problems(_write(tmp_path, f"{secret_like}: 1\n{secret_like}: 2\n"))[0]
    assert "repeated key (an entry whose name is not shown)" in problem
    assert "CANARY" not in problem


@pytest.mark.parametrize(
    "text",
    [
        "x: !!int CANARYabc\n",
        "x: !!float CANARYabc\n",
        "x: !!bool CANARYabc\n",
        "x: !!int ''\n",
        "version: 2026-02-30\n",
        "version: 2026-13-01\n",
        "x: " + "9" * 5000 + "\n",
        "x: " + "[" * 3000 + "]" * 3000 + "\n",
    ],
)
def test_a_value_yaml_cannot_build_is_a_clean_problem(tmp_path: Path, text: str) -> None:
    # PyYAML raises plain Python errors for these, and some quote the value.
    problems = _problems(_write(tmp_path, text))
    assert problems == [
        "YAML: a value could not be read; check tags such as !!int, dates, very long "
        "numbers and deep nesting"
    ]


@pytest.mark.parametrize(
    "text",
    ["? !!set {a: null}\n: 1\n", "? !!binary aGVsbG8=\n: 1\n", "? 2026-12-29\n: 1\n"],
)
def test_refuses_sets_binary_data_and_dates_as_names(tmp_path: Path, text: str) -> None:
    assert "keys must be plain names" in _problems(_write(tmp_path, text))[0]


@pytest.mark.parametrize("tag", ["!CANARYtag", "!!python/name:os.system", "!<tag:CANARY,2026:x>"])
def test_an_unknown_tag_is_described_without_quoting_it(tmp_path: Path, tag: str) -> None:
    problem = _problems(_write(tmp_path, f"x: {tag} 1\n"))[0]
    assert problem == "YAML: line 1, column 4: this tag (!name) or value is not allowed"


def test_yaml_syntax_errors_do_not_quote_the_file(tmp_path: Path) -> None:
    problem = _problems(_write(tmp_path, "x: 'CANARY unclosed\n"))[0]
    assert problem.startswith("YAML: line ")
    assert "CANARY" not in problem


def test_refuses_a_named_pipe_at_once(tmp_path: Path) -> None:
    # Without O_NONBLOCK, opening a pipe would wait for a writer forever.
    pipe = tmp_path / "example.yaml"
    os.mkfifo(pipe)
    assert "ordinary file" in _problems(pipe)[0]


def test_problems_across_entries_are_whole_sentences(tmp_path: Path) -> None:
    text = _valid_yaml().replace(
        "display_name: Corner Bakery assistant", 'display_name: "Corner\\u0007Bakery"'
    )
    problems = _problems(_write(tmp_path, text))
    assert problems == [
        "display_name: contains an invisible control or text-direction character; remove it"
    ]


def test_never_repeats_a_value_from_the_file(tmp_path: Path) -> None:
    canary = "CANARY-value-not-to-repeat"
    text = (
        _valid_yaml()
        .replace("locale: en", f"locale: {canary}")
        .replace("turns: 6", f"turns: {canary}")
    )
    problems = " ".join(_problems(_write(tmp_path, text)))
    assert canary not in problems
