"""People and coding agents copy commands from the README, so check that they work as written."""

import re
import shlex
from pathlib import Path

import pytest

from evalharness.cli import build_parser, main

ROOT = Path(__file__).parent.parent
READMES = [ROOT / "README.md", ROOT / "README.ko.md"]
PAGES = [*READMES, *sorted((ROOT / "docs").glob("*.md"))]
each_page = pytest.mark.parametrize("path", PAGES, ids=lambda p: p.name)


def code_blocks(path: Path, *languages: str) -> list[str]:
    fences = re.findall(r"^```(\w+)\n(.*?)^```", path.read_text(encoding="utf-8"), re.M | re.S)
    return [body for language, body in fences if language in languages]


def commands(path: Path) -> list[tuple[list[str], str]]:
    """The arguments and the trailing comment of each evalharness command."""
    text = "\n".join(code_blocks(path, "bash")).replace("\\\n", " ")
    lines = re.findall(r"^(?:\.venv/bin/)?evalharness (.*?)(?:\s+# (.*))?$", text, re.M)
    return [(shlex.split(args), comment) for args, comment in lines]


def test_both_languages_show_the_same_code() -> None:
    english, korean = (code_blocks(path, "bash", "console") for path in READMES)
    assert english == korean


@each_page
def test_local_links_exist(path: Path) -> None:
    links = re.findall(r"\]\(([^)#]+)[^)]*\)", path.read_text(encoding="utf-8"))
    local = [link for link in links if not link.startswith("https://")]
    assert [link for link in local if not (path.parent / link).exists()] == []


@each_page
def test_commands_parse_and_name_their_app(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EVALHARNESS_APP", raising=False)
    for args, _ in commands(path):
        assert build_parser().parse_args(args).app


@pytest.mark.parametrize("path", READMES, ids=lambda p: p.name)
def test_readme_shows_every_skill(path: Path) -> None:
    shown = set(re.findall(r"^\| \[`([\w-]+)`\]", path.read_text(encoding="utf-8"), re.M))
    assert shown == {skill.parent.name for skill in ROOT.glob("skills/*/SKILL.md")}


def test_example_gives_the_exit_codes_and_output_it_promises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("EVALHARNESS_APP", raising=False)
    monkeypatch.chdir(tmp_path)
    shown = commands(READMES[0])
    assert shown
    output = ""
    for args, comment in shown:
        assert f"exit code {main(args)}" == comment
        output = capsys.readouterr().out
    [promised] = code_blocks(READMES[0], "console")
    assert [line for line in promised.splitlines() if line not in output.splitlines()] == []
