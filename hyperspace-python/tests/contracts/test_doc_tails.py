"""The doc tails merge by union (`.gitattributes`): two PRs that each add a row merge clean,
so two that took one number merge clean too. These fail on that, since git no longer will.
And `tools/sort_register.py`: the register's answer sheet and its numbered sections sorted, no
text changed; an unnumbered `### ` and a tail after the last section neither break it nor
travel."""

import re
import runpy
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "hyperspace-python" / "docs"
REGISTER = DOCS / "DECISION-REGISTER.md"
CHECKS = DOCS / "plans" / "11-hand-checks.md"
TAILS = {REGISTER, DOCS / "DECISIONS.md", CHECKS, DOCS / "plans" / "README.md"}
TOOL = Path(__file__).resolve().parents[2] / "tools" / "sort_register.py"

ROW = re.compile(r"\| (\d+) \|")
GROUP = re.compile(r"## ([A-Z]{1,2})\. ")
# Steps under a check are plain "1. ", so a plain check needs its three digits and its bold.
CHECK = re.compile(r"\*\*(\d+)\. |(\d+) — covered by|(\d{3})\. \*\*")
SPAN = re.compile(r"### (\d+)(?:[–-](\d+))?\.")   # `### 544–553.` is one section for ten rows


def found(pattern: re.Pattern, text: str) -> list[str]:
    """What `pattern` names at the start of each line."""
    return [next(g for g in m.groups() if g) for line in text.split("\n") if (m := pattern.match(line))]


def twice(names: list[str]) -> list[str]:
    return [name for name, n in Counter(names).items() if n > 1]


def heading_numbers(line: str) -> list[int]:
    """Every row a `### ` heading covers."""
    return list(range(int(m[1]), int(m[2] or m[1]) + 1)) if (m := SPAN.match(line)) else []


def section_numbers(text: str) -> list[str]:
    return [str(n) for line in text.split("\n") for n in heading_numbers(line)]


def row_numbers(text: str) -> list[str]:
    return found(ROW, text)


def group_letters(text: str) -> list[str]:
    return found(GROUP, text)


def check_numbers(text: str) -> list[str]:
    return found(CHECK, text)


# A merge can leave every number unique and still lose a section or move one's text under
# another heading: a merge can delete a section's text and leave the next one's under the
# wrong number. These hold what can be read without a person.
HEADING = re.compile(r"#{1,6} ")
NO_SECTION = {560, 563, 564}                    # rows that never had one
HEADERS = {"| Decision", "| Not built"}
JUDGE = re.compile(r"(?:- )?\*\*Judge it\.\*\*(.*)")


def cells(line: str) -> int:
    """A row's cells: GitHub splits on a pipe even in a code span, so only an escaped one is text."""
    return line.replace("\\|", "").count("|") - 1


def sections(text: str) -> dict[int, list[str]]:
    """Each row a `### <n>.` heading covers, to the lines under it, up to the next heading."""
    lines, held, under = text.split("\n"), {}, None
    for line in lines:
        if HEADING.match(line):
            under = None
            if numbers := heading_numbers(line):
                under = []
                for n in numbers:
                    held[n] = under
        elif under is not None:
            under.append(line)
    return held


def rows(text: str) -> dict[int, str]:
    return {int(m[1]): line for line in text.split("\n") if (m := ROW.match(line))}


def lost_text(text: str) -> list[int]:
    return sorted(n for n, under in sections(text).items() if not any(line.strip() for line in under))


def two_verdicts(text: str) -> list[int]:
    """A second "Judge it." is another section's text, come in by a merge."""
    return sorted(n for n, under in sections(text).items() if sum(bool(JUDGE.match(x)) for x in under) > 1)


def outside_groups(text: str) -> list[str]:
    """Checks not under a lettered `## ` group, or a group with no check in it."""
    group, bad, held = None, [], {}
    for line in text.split("\n"):
        if line.startswith("## "):
            group = line[3:] if GROUP.match(line) else None
            if group:
                held[group] = 0
        elif m := CHECK.match(line):
            name = next(g for g in m.groups() if g)
            if group is None:
                bad.append(name)
            else:
                held[group] += 1
    return bad + [g for g, n in held.items() if not n]


def decision_names(text: str) -> list[str]:
    """Each `DECISIONS.md` row's first cell, tables' headers and rules left out."""
    return [c for line in text.split("\n") if line.startswith("| ") and (c := line.split(" | ")[0]) not in HEADERS]


def test_gitattributes_merges_the_four_tails_by_union():
    """A moved doc would quietly go back to conflicting: the attribute is by path."""
    named = {ROOT / line.split()[0] for line in (ROOT / ".gitattributes").read_text().splitlines()
             if line.endswith(" merge=union")}
    assert named == TAILS
    assert all(path.is_file() for path in named)


@pytest.mark.parametrize(("path", "names_in", "at_least"), [
    (REGISTER, row_numbers, 600),           # the answer sheet
    (REGISTER, section_numbers, 600),       # its `### <n>.` sections, a range's every row
    (CHECKS, group_letters, 80),
    (CHECKS, check_numbers, 500),
    (DOCS / "DECISIONS.md", decision_names, 1),     # a row kept twice by a union
], ids=["row", "section", "group", "check", "decision"])
def test_the_real_docs_take_no_number_twice(path, names_in, at_least):
    names = names_in(path.read_text())
    assert len(names) >= at_least, "the pattern has stopped finding them, so this proves nothing"
    assert not twice(names), f"{path.name}: taken twice: {twice(names)}"


def test_every_row_has_a_section_and_every_section_its_text():
    text = REGISTER.read_text()
    assert len(sections(text)) >= 600, "the pattern has stopped finding them, so this proves nothing"
    assert not lost_text(text), f"a heading with nothing under it: {lost_text(text)}"
    assert not two_verdicts(text), f"two sections' text under one heading: {two_verdicts(text)}"
    held, table = sections(text), rows(text)
    assert not sorted(set(table) - set(held) - NO_SECTION), "rows with no `### <n>.` section"
    assert not sorted(set(held) - set(table)), "sections with no row"


def test_every_table_row_has_its_tables_cells():
    table = rows(REGISTER.read_text())
    short = {n: cells(line) for n, line in table.items() if cells(line) != 4}
    assert not short, f"# | Decision | Check | Keep / overturn: {short}"
    wide, bad = 0, []
    for line in (DOCS / "DECISIONS.md").read_text().split("\n"):
        if not line.startswith("|"):
            wide = 0
        elif not wide:
            wide = cells(line)
        elif cells(line) != wide:
            bad.append(line[:60])
    assert not bad, f"a row's cells aren't its table's: {bad}"


def test_every_check_sits_in_a_lettered_group():
    bad = outside_groups(CHECKS.read_text())
    assert not bad, f"a check outside a lettered group, or a group with no check: {bad}"


@pytest.mark.parametrize(("find", "text", "named"), [
    (lambda t: twice(row_numbers(t)),
     "| 757 | one |\n| 758 | two |\n| 757 | the other PR's |\n", ["757"]),
    (lambda t: twice(section_numbers(t)),
     "### 757. One\n\n### 757. The other PR's\n", ["757"]),
    (lambda t: twice(section_numbers(t)),
     "### 756–758. Three\n\n### 757. The other PR's\n", ["757"]),
    (lambda t: twice(group_letters(t)), "## CT. One\n## CT. The other PR's\n", ["CT"]),
    (lambda t: twice(check_numbers(t)),
     "**582. One.**\n1. a step\n1. a step\n**582. The other PR's.**\n", ["582"]),
    (lambda t: twice(check_numbers(t)), "**318. One.**\n318. **The other's, plain.**\n", ["318"]),
    (lambda t: twice(check_numbers(t)), "**32. One.**\n32 — covered by check 41.\n", ["32"]),
    (lambda t: twice(decision_names(t)),
     ("| Decision | Where | Who |\n|---|---|---|\n| **A** | x | y |\n\n"
      "| Decision | Who |\n|---|---|\n| **A** | z |\n"), ["| **A**"]),
    (two_verdicts, "### 710. Node\n\n**Judge it.** 541.\n- **Judge it.** 542.\n", [710]),
    (lost_text, "### 787. GRAPH\n### 785. Proof\n\n- text\n", [787]),     # what a bad merge leaves
    (lost_text, "### 787. GRAPH\n\n\n## A part\n", [787]),
    (two_verdicts, "### 789. Audit\n\n- **Judge it.** None.\n- **Judge it.** 612.\n", [789]),
    (outside_groups, "## What no test covers\n**582. One.**\n", ["582"]),
    (outside_groups, "## DL. Moves\n\n623. In a sentence, no bold.\n", ["DL. Moves"]),  # how 623 sat
], ids=["row", "section", "range", "group", "check", "plain", "covered", "doubled-decision",
        "plain-verdict", "heading-on-heading", "heading-on-part", "two-verdicts", "no-group",
        "empty-group"])
def test_the_checks_name_what_a_clean_union_can_hide(find, text, named):
    assert find(text) == named


# ---- sort_register ----

SAMPLE = """# Register

| # | Decision |
|---|---|
| 3 | three |
| 1 | one |
| 2 | two |

## Old
### 1. One
one's text

## Plan B
### Background
an unnumbered heading under the plan's
### 3. Three
three's text
### Notes on three
an unnumbered heading in three's section

## Plan A
### 2. Two
two's text

## What no row covers
the tail
"""


def _sort(tmp_path, text, first="1"):
    path = tmp_path / "REGISTER.md"
    path.write_text(text)
    subprocess.run([sys.executable, str(TOOL), first, str(path)], check=True)
    return path.read_text()


def test_sort_register_orders_rows_and_sections_and_changes_no_text(tmp_path):
    out = _sort(tmp_path, SAMPLE)
    assert sorted(out.split("\n")) == sorted(SAMPLE.split("\n"))         # no text changed
    assert out.index("| 1 |") < out.index("| 2 |") < out.index("| 3 |")
    order = [out.index(s) for s in ("### 1.", "## Plan A", "### 2.", "## Plan B",
                                    "### Background", "### 3.", "### Notes on three",
                                    "## What no row covers", "the tail")]
    assert order == sorted(order), out
    assert out.endswith("the tail\n")


def test_importing_sort_register_sorts_nothing(tmp_path, monkeypatch):
    """Aimed at a scratch file, so if the guard ever goes this fails there and not on the
    real one."""
    path = tmp_path / "REGISTER.md"
    path.write_text(SAMPLE)
    monkeypatch.setattr(sys, "argv", ["sort_register.py", "1", str(path)])
    runpy.run_path(str(TOOL), run_name="sort_register")
    assert path.read_text() == SAMPLE


def test_a_second_sort_changes_nothing_and_older_sections_stay(tmp_path):
    once = _sort(tmp_path, SAMPLE)
    assert _sort(tmp_path, once) == once
    older = ("| 1 | one |\n\n### 2. Two\nx\n\n### 1. One\ny\n\n"
             "### 4. Four\nz\n\n### 3. Three\nw\n")
    kept = _sort(tmp_path, older, first="3")
    # the sections before the first numbered 3 or more keep their order
    assert kept.index("### 2.") < kept.index("### 1.") < kept.index("### 3.") < kept.index("### 4.")
