"""The plugin's skills are instructions, so check that what they point at is real."""

import json
import re
import shlex
import tomllib
from pathlib import Path

import pytest

from evalharness.cli import build_parser

ROOT = Path(__file__).parent.parent
SKILLS = sorted((ROOT / "skills").glob("*/SKILL.md"))
each_skill = pytest.mark.parametrize("path", SKILLS, ids=lambda p: p.parent.name)


def test_plugin_and_package_have_the_same_version() -> None:
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert plugin["version"] == package["project"]["version"]


@each_skill
def test_frontmatter_names_the_folder_and_says_when_to_use_it(path: Path) -> None:
    _, frontmatter, _ = path.read_text(encoding="utf-8").split("---\n", 2)
    fields = dict(line.split(": ", 1) for line in frontmatter.splitlines())
    assert fields.keys() == {"name", "description"}
    assert fields["name"] == path.parent.name
    assert "Use " in fields["description"]


@each_skill
def test_plugin_files_named_in_the_skill_exist(path: Path) -> None:
    named = re.findall(r"<plugin root>/([\w./-]+)", path.read_text(encoding="utf-8"))
    assert named
    assert [name for name in named if not (ROOT / name).is_file()] == []


@each_skill
def test_commands_in_the_skill_parse(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EVALHARNESS_APP", raising=False)
    fences = re.findall(r"```bash\n(.*?)```", path.read_text(encoding="utf-8"), re.DOTALL)
    lines = [line for fence in fences for line in fence.splitlines()]
    commands = [shlex.split(line)[1:] for line in lines if line.startswith("evalharness ")]
    assert commands
    for command in commands:
        assert build_parser().parse_args(command).app == "evals.app:APP"
