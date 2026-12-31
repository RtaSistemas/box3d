"""The documents describe every option, and their links and pictures exist."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pytest

from cli.main import build_parser
from core.registry import parse_profile
from core.setups import Setups

ROOT  = Path(__file__).parent.parent
PAGES = [ROOT / name for name in ("README.md", "ARCHITECTURE.md", "CONTRIBUTING.md")] + sorted((ROOT / "docs").glob("*.md"))
GUIDE = (ROOT / "docs" / "user-guide.md").read_text(encoding="utf-8")


def _options() -> list[tuple[str, str]]:
    """``(command, option)`` for every option of the CLI."""
    parser   = build_parser()
    commands = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction)).choices
    return [(name, option) for name, sub in {"box3d": parser, **commands}.items()
            for action in sub._actions for option in action.option_strings if option not in ("-h", "--help")]


@pytest.mark.parametrize("command, option", _options())
def test_every_option_is_described(command, option):
    table = GUIDE.split("## 7.")[1].split("## 8.")[0]
    if command != "box3d":
        table = table.split(f"### `box3d {command}`")[1].split("###")[0]
    assert re.search(rf"`{option}[ `]", table)
    text = (ROOT / "cli" / "instructions_template.txt").read_text(encoding="utf-8")
    assert re.search(rf"^ .*{option}[ ,]", text, re.M)


def _anchor(heading: str) -> str:
    """The name that GitHub gives to a heading."""
    return re.sub(r"[^\w\- ]", "", re.sub(r"[`*]", "", heading).strip().lower()).replace(" ", "-")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_links_and_pictures_exist(page):
    text  = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
    links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'src="([^"]+)"', text)
    for link in links:
        if link.startswith("http"):
            continue
        path, _, anchor = link.partition("#")
        target = (page.parent / path).resolve() if path else page
        assert target.exists(), link
        if anchor:
            headings = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.M)
            assert anchor in map(_anchor, headings), link


def test_no_picture_is_left_over():
    text = "".join(p.read_text(encoding="utf-8") for p in PAGES)
    assert [p.name for p in (ROOT / "docs" / "images").iterdir() if f"images/{p.name}" not in text] == []


def test_the_profile_example_is_correct():
    text    = (ROOT / "docs" / "profiles.md").read_text(encoding="utf-8")
    example = json.loads(re.search(r"```json\n(.*?)```", text, re.S)[1])
    assert parse_profile(example, ROOT / "profiles" / "my-box").name == "my-box"


def test_the_index_of_the_decisions_is_complete():
    text = (ROOT / "docs" / "adr_log.md").read_text(encoding="utf-8")
    assert re.findall(r"^\| \[(\d+)\]", text, re.M) == re.findall(r"^## ADR-(\d+)", text, re.M)


@pytest.mark.parametrize("name", ["setups-arcade.csv", "setups-arcade-modern.csv"])
def test_the_finished_setups_are_correct(name):
    text   = (ROOT / "docs" / "setups" / name).read_text(encoding="utf-8")
    setups = Setups(text)
    named  = re.search(r"The systems are (.*?)\. Use", GUIDE)[1]
    assert set(setups.systems) == set(re.findall(r"`(.+?)`", named))
    rows = [tuple(line.split(",")[:2]) for line in text.splitlines()[1:]]
    assert len(rows) == len(set(rows))                           # no game is there two times
    assert all(setups.own(system, game) for system, game in rows)
    assert all((system, "") in rows for system in setups.systems)
