"""The card's summary says exactly what Eco's Description says, markup stripped (COI-5330).

The oracle below reads the markup on its own rather than through law_text, so a parser
bug cannot agree with itself. Every Description here is made up in Eco's grammar.
"""

from __future__ import annotations

import re

import pytest

from eco_mcp_app import law_card, law_text

_TAG = re.compile(r"<(/?)([A-Za-z]+)([^>]*)>")

ICON_GLUED = (
    '<style="Header">Hourly levy</style>\n'
    'On event <style="InfoLight"><link="view:1:-1"><icon name="CitizenTimer" type="">'
    '<color=#60FFFFFF>Citizen Timer</color></icon></link> every <style="InfoLight">1 hour'
    '</style> on each person in <link="view:2:3"><icon name="Demographic" type="">'
    '<style="Government">Everyone</style></icon></link></style>if all of '
    '<style="InfoLight"><link="view:4:0">Citizen</link></style>\'s <foldout><linktext>'
    "<u>wealth</u></linktext><title>Hidden title</title>Hidden body.\n\nMore hidden."
    '</foldout> is greater than <style="InfoLight"><style="Positive">500</style></style>\n'
    ' then <style="InfoLight">Tax <style="Positive">2</style> percent into '
    '<style="InfoLight"><link="view:5:6"><icon name="BankAccount" type="">'
    '<style="Government">Made Up Fund</style></icon></link></style> </style>\n'
)
UNRESOLVED_ACCOUNT = (
    '<style="Header">Toll</style>\n'
    "<color=#FFFFFFFF><i>An invented note</i></color>\n"
    'On event <style="InfoLight">Enter District</style> if true\n'
    ' then <style="InfoLight">Tax <style="Positive">3</style> into '
    '<style="InfoLight"></style> </style>\n'
)
LONG_CLAUSE = (
    "then "
    + " ".join(f'<style="InfoLight">word{n}</style>' for n in range(60))
    + ' <icon name="Coin" type="nobg"><style="Currency">Made Coin</style></icon>.'
)
TWO_SECTIONS_NO_TITLE = 'if a\n then b\n<style="Header">Second</style>\nelse <i>x</i> y\n'


def _game_lines(description: str) -> list[str]:
    """What the game's paragraph reads: tags gone, Header text gone, a foldout shows only
    its linktext, each line trimmed and blank lines dropped."""
    out: list[str] = []
    fold = link = head = 0
    styles: list[str] = []
    cursor = 0
    for found in [*_TAG.finditer(description), None]:
        end = found.start() if found else len(description)
        if not head and (not fold or link):
            out.append(description[cursor:end])
        if found is None:
            break
        cursor = found.end()
        closing, name, attrs = found.group(1) == "/", found.group(2).lower(), found.group(3)
        if name == "foldout":
            fold += -1 if closing else 1
        elif name == "linktext":
            link += -1 if closing else 1
        elif name == "style" and closing:
            if styles and styles.pop() == "Header":
                head -= 1
                out.append("\n")
        elif name == "style":
            styles.append(attrs.strip().lstrip("=").strip('"'))
            if styles[-1] == "Header":
                head += 1
                out.append("\n")
    return [line.strip() for line in "".join(out).splitlines() if line.strip()]


def _card_lines(description: str, width: int) -> list[str]:
    """The text the card lays out: each section's note, then its clauses, with a wrapped
    clause joined back into the line it was wrapped from."""
    ink = law_card._Ink("no-such-assets")
    spec = (law_card.REGULAR, 17)
    out: list[str] = []
    for section in law_text.parse(description):
        if section.note:
            out.append(section.note)
        for line in section.lines:
            placed, _ = law_card._lay(ink, spec, [line], width)
            out.append("".join(text for _, _, text, run in placed if run is not None).strip())
    return out


@pytest.mark.parametrize(
    "description",
    [ICON_GLUED, UNRESOLVED_ACCOUNT, LONG_CLAUSE, TWO_SECTIONS_NO_TITLE],
    ids=["icon-glued", "unresolved-account", "long-clause", "two-sections"],
)
@pytest.mark.parametrize("width", [law_card.WIDTH - 2 * law_card.MARGIN, 160])
def test_the_summary_text_is_the_descriptions_text(description: str, width: int) -> None:
    assert _card_lines(description, width) == _game_lines(description)


def test_the_card_adds_no_space_the_game_did_not_write() -> None:
    """Eco writes `Everyone</style>...if` with no space, and the card shows what Eco wrote."""
    assert (
        "Everyoneif all of Citizen's wealth is greater than 500" in _card_lines(ICON_GLUED, 2000)[0]
    )


def test_an_account_eco_left_blank_stays_blank() -> None:
    assert _card_lines(UNRESOLVED_ACCOUNT, 2000)[-1] == "then Tax 3 into"
    assert law_text.MAX_CHARS > len(LONG_CLAUSE)
