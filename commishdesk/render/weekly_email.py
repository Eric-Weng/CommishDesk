"""Story 5.14c — the weekly Issue as the reduced web form email.

The renderer follows the approved Email v2 board: a dark masthead over a
rounded paper sheet, four tinted stat tiles, a lead card with a cell-width bench
bar and 2x2 award cards, tinted winner rows, BYE/BUBBLE cells on the standings
table, an emphasized section dash, a model-score power list, a diverging luck
index built from table cells, tinted next-week cards, and two short transaction
cards. It keeps the same content selectors and ``text/plain`` content as the
earlier Story 5.14b render.

A ``prefers-color-scheme: dark`` override in the head style block rewrites the
literal inline colours via ``[style*=...]`` selectors — no CSS custom property
is emitted, and the light values stay inline as the fallback.

Story 6-11 (Gmail clips a message over ~102 KB): repeated font and spacing rules
are hoisted into generated head classes (:func:`_hoist_styles`) while colours,
fills, borders, padding and widths stay inline; the model score, the per-row prose
under the tables and (outside the last weeks before the playoffs) the bye/bubble
chips are cut from this email.

Story 5.15 adds an unconfirmed-seeding note above the standings table when the
Facts playoff picture carries ``seeding_unconfirmed`` — one line in each part.

**Deterministic and escaped.** ``generated_at`` is the only time value. Every
interpolated HTML value goes through :func:`~commishdesk.render._body._esc`; the
text part is bidi-stripped through :func:`~commishdesk.render._body._plain`.

**Pipeline fence (AD-1).** Imports the standard library, ``commishdesk.facts``
schema types, the weekly narrator's output types, and ``commishdesk.render``
helpers only.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import NamedTuple

from commishdesk.facts.accuracy_line import ACCURACY_LINE, ACCURACY_LINK_TEXT, DOCS_INDEX
from commishdesk.facts.schema import LeadCandidate, WeeklyFacts, WeeklyMove, WeeklyNarrationGame, WeeklyTrade
from commishdesk.narrate.weekly_template import (
    WeeklyIssue,
    is_game_rollup,
    section_headings_for_has_prior_week,
)
from commishdesk.render import _weekly_model as wm
from commishdesk.render._body import _esc, _plain
from commishdesk.render.email import EmailParts, _document
from commishdesk.render.style import WEEKLY_DARK_TOKENS, WEEKLY_LIGHT_TOKENS
from commishdesk.sections import heading_for

__all__ = ["ISSUE_URL_MARKER", "SITE_URL_MARKER", "TOP_LINKS_MARKER", "render_weekly_email"]

#: Story 6-11: an HTML comment right under the masthead. The per-Reader links (signed
#: unsubscribe / report links) are built by the app after render, so the engine only
#: reserves the spot; unused it is an inert comment. The app swaps it for a table row.
TOP_LINKS_MARKER = "<!--commishdesk:top-links-->"

#: Story 8.16c: the base of every "In this issue" link, ``{ISSUE_URL_MARKER}#<section id>``.
#: The app replaces every occurrence at send time (before link tracking) with the web Issue
#: URL (the app uses ``{base}/l/{slug}/w/{NN}``); the stored render keeps the marker. Free of ``<``, ``>``, quotes and
#: ``&`` so it sits in an ``href`` and in plain text untouched by escaping.
ISSUE_URL_MARKER = "{{commishdesk:issue-url}}"

#: Story 9.7: the base of the two docs links in a trade card's source line,
#: ``{SITE_URL_MARKER}/docs/trade-grades/``. Same shape and rules as :data:`ISSUE_URL_MARKER`;
#: the app replaces it with the site origin at send time (Story 9.8). Plain text never carries it.
SITE_URL_MARKER = "{{commishdesk:site-url}}"

# --------------------------------------------------------------------------- #
# Palette — literal hex from the weekly light tokens, with a dark enhancement
# --------------------------------------------------------------------------- #

_T = WEEKLY_LIGHT_TOKENS
_D = WEEKLY_DARK_TOKENS

PAPER = _T["--paper"]
CARD = _T["--card"]
INK = _T["--ink"]
INK2 = _T["--ink-2"]
LINE = _T["--line"]
RULE = _T["--rule"]
EMPH = _T["--emph"]
GOOD = _T["--good"]
GOOD_TEXT = _T["--good-text"]
BAD = _T["--bad"]
BAD_TEXT = _T["--bad-text"]
NOTABLE = _T["--notable"]
BAR = _T["--bar"]
BARLO = _T["--barlo"]
TRACK = _T["--hi"]
CUT = _T["--cut"]

#: The masthead is dark in both schemes (the web page's masthead stays light).
MAST = _T["--mast"]
ON_MAST = _T["--on-mast"]

# Roles the shared token set doesn't carry — email-only text-safe variants and the
# masthead's secondary text (the approved Email v2 values).
EMPH_TEXT = "#3E4CC2"
GOOD_LAB = "#0E6B45"
BAD_LAB = "#A9282D"
MAST_SUB = "#C9CBE0"

D_PAPER = _D["--paper"]
D_CARD = _D["--card"]
D_INK = _D["--ink"]
D_INK2 = _D["--ink-2"]
D_LINE = _D["--line"]
D_EMPH = _D["--emph"]
D_GOOD = _D["--good"]
D_GOOD_TEXT = _D["--good-text"]
D_BAD = _D["--bad"]
D_BAD_TEXT = _D["--bad-text"]
D_NOTABLE = _D["--notable"]
D_BAR = _D["--bar"]
D_BARLO = _D["--barlo"]
D_TRACK = _D["--hi"]
D_CUT = _D["--cut"]
D_MAST = _D["--mast"]
D_ON_MAST = _D["--on-mast"]
D_MAST_SUB = "#B2B4CE"
D_EMPH_TEXT = "#A9B2FF"
D_GOOD_LAB = "#4CC38D"
D_BAD_LAB = "#FF7A7F"


#: Text colour on a filled chip. It differs from plain white on purpose: the dark-mode map turns
#: this one literal into the dark paper ink, so a filled chip keeps its contrast on the lightened
#: dark fill.
ON_CHIP = "#FEFEFE"


def _blend(fg: str, alpha: float, bg: str) -> str:
    """An ``#rrggbb`` wash: *fg* over *bg* at *alpha* opacity, composited to an
    opaque literal hex (email cannot resolve a ``color-mix``)."""
    f = tuple(int(fg[i : i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(bg[i : i + 2], 16) for i in (1, 3, 5))
    merged = tuple(round(f[i] * alpha + b[i] * (1 - alpha)) for i in range(3))
    return "#{:02X}{:02X}{:02X}".format(*merged)


def _wash(tokens: dict[str, str], role: str, bg: str) -> str:
    """The ``--<role>-wash`` token (``#rrggbbaa``: its own colour and alpha) made opaque over *bg*."""
    value = tokens[f"--{role}-wash"]
    return _blend(value[:7], int(value[7:9], 16) / 255, bg)


EMPH_WASH_CARD = _wash(_T, "emph", CARD)
GOOD_WASH_CARD = _wash(_T, "good", CARD)
BAD_WASH_CARD = _wash(_T, "bad", CARD)
NOTABLE_WASH_CARD = _wash(_T, "notable", CARD)
EMPH_WASH_PAPER = _wash(_T, "emph", PAPER)
GOOD_WASH_PAPER = _wash(_T, "good", PAPER)
BAD_WASH_PAPER = _wash(_T, "bad", PAPER)
NOTABLE_WASH_PAPER = _wash(_T, "notable", PAPER)
MONO_BG = _blend(INK2, 0.14, CARD)
WIN_TINT = _blend(EMPH, 0.07, CARD)

D_EMPH_WASH_CARD = _wash(_D, "emph", D_CARD)
D_GOOD_WASH_CARD = _wash(_D, "good", D_CARD)
D_BAD_WASH_CARD = _wash(_D, "bad", D_CARD)
D_NOTABLE_WASH_CARD = _wash(_D, "notable", D_CARD)
D_EMPH_WASH_PAPER = _wash(_D, "emph", D_PAPER)
D_GOOD_WASH_PAPER = _wash(_D, "good", D_PAPER)
D_BAD_WASH_PAPER = _wash(_D, "bad", D_PAPER)
D_NOTABLE_WASH_PAPER = _wash(_D, "notable", D_PAPER)
D_MONO_BG = _blend(D_INK2, 0.14, D_CARD)
D_WIN_TINT = _blend(D_EMPH, 0.07, D_CARD)

_WIDTH = 640
#: Luck bars: at most this many ``█`` in the text/plain part.
LUCK_BAR_MAX = 11

#: Story 6-11 (Gmail ~102 KB clip): the stacks are written compactly. Multi-word
#: family names are unquoted (valid CSS); ``Helvetica`` and ``Courier`` are dropped, so
#: each stack is the webfont name, then ``Arial`` or the generic ``monospace``. The
#: webfonts are never loaded in email, so only the system fallbacks ever render.
_DISPLAY = "Bricolage Grotesque,Arial,sans-serif"
_SANS = "DM Sans,Arial,sans-serif"
_MONO = "IBM Plex Mono,monospace"

_STYLE_ATTR = re.compile(r'style="([^"]*)"')


def _dedupe_declarations(html: str) -> str:
    """Drop a CSS declaration repeated verbatim inside one ``style`` attribute.

    The LAST copy is kept: with ``a;b;a`` the final ``a`` wins over ``b`` (a
    shorthand such as ``margin:0`` after ``margin-top:4px`` resets it), so dropping
    the later copy would change rendering while dropping the earlier one cannot.
    Relative order of the survivors is untouched. Styles containing ``(`` (``url(``
    / ``;`` inside a function) are left alone, as a plain ``;`` split is unsafe."""

    def _fix(match: re.Match[str]) -> str:
        style = match.group(1)
        if "(" in style:
            return match.group(0)
        decls = style.split(";")
        last = {decl: i for i, decl in enumerate(decls) if decl}
        kept = [d for i, d in enumerate(decls) if not d or last[d] == i]
        return 'style="' + ";".join(kept) + '"'

    return _STYLE_ATTR.sub(_fix, html)


#: Story 6-11: properties moved out of inline ``style`` into head classes. Everything a
#: client needs to stay legible without head styles stays inline: ``color`` (text),
#: ``background-color`` / ``bgcolor`` (fills), borders, padding, and every width.
_HOIST_PROPS = frozenset(
    {
        "font-family",
        "font-size",
        "font-weight",
        "letter-spacing",
        "text-transform",
        "line-height",
        "margin-top",
        "white-space",
        "border-radius",
    }
)
_COLLAPSED_CELL = frozenset({"font-size:0", "font-size:1px"})
_OPEN_TAG = re.compile(r'<[a-z]+\s[^>]*?style="[^"]*"[^>]*>')
_CLASS_ATTR = re.compile(r'\sclass="([^"]*)"')
_STYLE_IN_TAG = re.compile(r'\sstyle="[^"]*"')


def _hoist_styles(html: str) -> tuple[str, str]:
    """Move repeated font / spacing declarations into head classes.

    For each element the hoistable declarations (``_HOIST_PROPS``) form one group; a
    group seen on two or more elements becomes a class ``tN`` (numbered in order of
    first appearance, so the output is deterministic) and leaves the inline style,
    which keeps its remaining declarations in their original order. A group used once
    stays inline (a class would cost more than it saves). Returns the rewritten HTML
    and the CSS rules for the head."""
    groups: dict[str, int] = {}

    def split(tag: str) -> tuple[str, str] | None:
        style = re.search(r'style="([^"]*)"', tag)
        if style is None or "(" in style.group(1):
            return None
        decls = [d for d in style.group(1).split(";") if d]
        if _COLLAPSED_CELL & set(decls):
            return None  # bar / spacer cells: their zero font size must survive without head styles
        hoisted = [d for d in decls if d.split(":", 1)[0] in _HOIST_PROPS]
        if not hoisted:
            return None
        kept = [d for d in decls if d.split(":", 1)[0] not in _HOIST_PROPS]
        return ";".join(hoisted), ";".join(kept)

    for tag in _OPEN_TAG.findall(html):
        parts = split(tag)
        if parts is not None:
            groups[parts[0]] = groups.get(parts[0], 0) + 1

    names: dict[str, str] = {}

    def rewrite(match: re.Match[str]) -> str:
        tag = match.group(0)
        parts = split(tag)
        if parts is None or groups[parts[0]] < 2:
            return tag
        group, kept = parts
        name = names.setdefault(group, f"t{len(names)}")
        style_attr = f' style="{kept};"' if kept else ""
        cls = _CLASS_ATTR.search(tag)
        if cls is not None:  # a layout class already there (px, stack, lname ...): extend it
            tag = tag.replace(cls.group(0), f' class="{cls.group(1)} {name}"', 1)
            return _STYLE_IN_TAG.sub(lambda _m: style_attr, tag, count=1)
        # no class yet: the new one follows the style attribute, so every attribute
        # before it keeps its position
        return _STYLE_IN_TAG.sub(lambda _m: f'{style_attr} class="{name}"', tag, count=1)

    out = _OPEN_TAG.sub(rewrite, html)
    css = "".join(f".{name}{{{group};}}" for group, name in names.items())
    return out, css


def _text_map() -> dict[str, str]:
    """Light -> dark for the ``color:`` (text) property only."""
    return {
        INK: D_INK,
        INK2: D_INK2,
        EMPH_TEXT: D_EMPH_TEXT,
        GOOD_TEXT: D_GOOD_TEXT,
        GOOD_LAB: D_GOOD_LAB,
        BAD_TEXT: D_BAD_TEXT,
        BAD_LAB: D_BAD_LAB,
        ON_MAST: D_ON_MAST,
        MAST_SUB: D_MAST_SUB,
        ON_CHIP: D_PAPER,
    }


def _background_map() -> dict[str, str]:
    """Light -> dark for ``background-color`` / ``bgcolor`` fills only."""
    return {
        PAPER: D_PAPER,
        CARD: D_CARD,
        MAST: D_MAST,
        EMPH: D_EMPH,
        GOOD: D_GOOD,
        BAD: D_BAD,
        NOTABLE: D_NOTABLE,
        BAR: D_BAR,
        BARLO: D_BARLO,
        TRACK: D_TRACK,
        EMPH_WASH_CARD: D_EMPH_WASH_CARD,
        GOOD_WASH_CARD: D_GOOD_WASH_CARD,
        BAD_WASH_CARD: D_BAD_WASH_CARD,
        NOTABLE_WASH_CARD: D_NOTABLE_WASH_CARD,
        EMPH_WASH_PAPER: D_EMPH_WASH_PAPER,
        GOOD_WASH_PAPER: D_GOOD_WASH_PAPER,
        BAD_WASH_PAPER: D_BAD_WASH_PAPER,
        NOTABLE_WASH_PAPER: D_NOTABLE_WASH_PAPER,
        MONO_BG: D_MONO_BG,
        WIN_TINT: D_WIN_TINT,
    }


def _border_map() -> dict[str, str]:
    """Light -> dark for border colours (``solid`` / ``dashed`` declarations)."""
    return {
        LINE: D_LINE,
        CUT: D_CUT,
        EMPH: D_EMPH,
        GOOD: D_GOOD,
        BAD: D_BAD,
        NOTABLE: D_NOTABLE,
    }


def _dark_overrides() -> str:
    """``prefers-color-scheme: dark`` overrides for the email-safe palette.

    Inline light styles are the unconditional fallback. The same light hex plays
    different roles (ink is both a text colour and, as the masthead, a fill), so
    text, fill and border are mapped separately: ``;color:X`` matches a text
    declaration only (never ``background-color:X``), ``background-color:X`` and
    ``bgcolor="X"`` match fills, and ``solid X`` / ``dashed X`` match borders.
    No CSS custom property is emitted (email clients don't resolve them)."""
    rules: list[str] = []
    for light, dark in _text_map().items():
        rules.append(f'[style*=";color:{light}"],[style^="color:{light}"]{{color:{dark}!important;}}')
    for light, dark in _background_map().items():
        rules.append(
            f'[style*="background-color:{light}"]{{background-color:{dark}!important;}}'
        )
    for light, dark in _border_map().items():
        rules.append(
            f'[style*="solid {light}"],[style*="dashed {light}"],[style*="dotted {light}"]'
            f"{{border-color:{dark}!important;}}"
        )
    # Dark text on the amber game-of-the-week header keeps the board's on-emphasis ink.
    rules.append(
        f'[style*="background-color:{NOTABLE};color:{INK}"]{{color:{D_PAPER}!important;}}'
    )
    # The solid Clinched pill is an ink fill, not the masthead (which shares its light hex):
    # it inverts to a light fill and edge with dark text, as on the web page.
    rules.append(
        f'[style*="background-color:{INK};color:{ON_MAST};border:2px solid {INK}"]'
        f"{{background-color:{D_INK}!important;color:{D_PAPER}!important;border-color:{D_INK}!important;}}"
    )
    return "@media (prefers-color-scheme: dark){\n" + "\n".join(rules) + "\n}"


_STYLE_BLOCK = (
    "body{margin:0;padding:0;width:100%;"
    "-webkit-text-size-adjust:100%;-ms-text-size-adjust:100%;}"
    "table{mso-table-lspace:0pt;mso-table-rspace:0pt;}"
    "@media only screen and (max-width:660px){"
    ".container{width:100%!important;}"
    ".px{padding-left:20px!important;padding-right:20px!important;}"
    ".fw{width:100%!important;table-layout:auto!important;}"
    ".stack{display:block!important;width:100%!important;box-sizing:border-box;margin-bottom:12px;}"
    ".gap,.hide{display:none!important;}"
    ".lname{width:104px!important;}"
    "}"
    # Story 9.5: at phone width the odds block keeps four ranked rows (plus the mover).
    "@media only screen and (max-width:360px){.po-r5{display:none!important;}}"
)


def _build_style_block(class_css: str = "") -> str:
    return class_css + _STYLE_BLOCK + "\n" + _dark_overrides()


class _Section(NamedTuple):
    """One rendered section: its label, its HTML table rows, its text lines."""

    label: str
    html: str
    text: list[str]
    section_id: str = ""  # the permanent SECTION_IDS id; empty for a notice (never listed)


# --------------------------------------------------------------------------- #
# HTML atoms
# --------------------------------------------------------------------------- #


def _tr(inner: str, pad: str = "0 28px") -> str:
    return f'<tr><td class="px" style="padding:{pad};">{inner}</td></tr>'


#: The 12px gutter between tile / award columns; hidden when the columns stack.
_GAP_CELL = (
    '<td class="gap" width="12" '
    'style="width:12px;min-width:12px;font-size:1px;line-height:1px;">&nbsp;</td>'
)


def _table(style: str = "", cls: str = "") -> str:
    attr = f' class="{cls}"' if cls else ""
    if style:
        return f'<table role="presentation"{attr} width="100%" cellpadding="0" cellspacing="0" style="{style}">'
    return f'<table role="presentation"{attr} width="100%" cellpadding="0" cellspacing="0">'


def _para(text: str, colour: str = INK2, size: int = 15, top: int = 12) -> str:
    return (
        f'<p style="margin:{top}px 0 0;font-family:{_SANS};font-size:{size}px;line-height:1.55;'
        f'color:{colour};">{_esc(text)}</p>'
    )


def _small(text: str, colour: str = INK2, top: int = 6) -> str:
    return (
        f'<div style="font-family:{_MONO};font-size:12px;line-height:1.5;color:{colour};'
        f'padding-top:{top}px;">{_esc(text)}</div>'
    )


def _b(text: str) -> str:
    return f'<b style="color:{INK};">{_esc(text)}</b>'


def _mono(text: str, colour: str = INK) -> str:
    return f'<span style="font-family:{_MONO};color:{colour};">{_esc(text)}</span>'


def _chip(text: str, fg: str, bg: str) -> str:
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" align="left"><tr>'
        f'<td bgcolor="{bg}" style="background-color:{bg};color:{fg};font-family:{_MONO};'
        f'font-size:10px;font-weight:bold;letter-spacing:.08em;text-transform:uppercase;'
        f'padding:3px 8px;border-radius:999px;white-space:nowrap;">{_esc(text)}</td></tr></table>'
    )


def _code(codes: dict[str, str], name: str) -> str:
    return codes.get(name) or wm.monogram(name)


def _mono_cell(code: str, w: int = 26) -> str:
    outer_w = w + 8
    return (
        f'<td width="{outer_w}" valign="middle" style="width:{outer_w}px;padding:0 8px 0 0;">'
        '<table role="presentation" cellpadding="0" cellspacing="0"><tr>'
        f'<td width="{w}" height="{w}" align="center" bgcolor="{MONO_BG}" '
        f'style="width:{w}px;height:{w}px;background-color:{MONO_BG};border-radius:8px;'
        f'font-family:{_MONO};font-size:11px;font-weight:bold;color:{INK2};">'
        f'{_esc(code)}</td></tr></table></td>'
    )


def _prose(
    blocks: Sequence[str], colour: str = INK2, size: int = 15, first_top: int = 16
) -> tuple[str, list[str]]:
    """Narrator prose as tidy body paragraphs (the board draws none; kept from 5.14b)."""
    kept = [block for block in blocks if block]
    html = "".join(
        _para(block, colour, size, first_top if index == 0 else 12)
        for index, block in enumerate(kept)
    )
    return html, kept


def _add_prose(text: list[str], prose: list[str]) -> None:
    if prose:
        if text:
            text.append("")
        text.extend(prose)


def _dash_cell() -> str:
    return (
        '<td width="26" valign="middle" style="width:26px;">'
        '<table role="presentation" cellpadding="0" cellspacing="0"><tr>'
        f'<td bgcolor="{EMPH}" style="width:20px;height:4px;line-height:4px;font-size:0;'
        f'background-color:{EMPH};border-radius:2px;">&nbsp;</td></tr></table></td>'
    )


def _section_header(label: str, title: str | None = None, sub: str | None = None) -> str:
    inner = (
        _table()
        + "<tr>"
        + _dash_cell()
        + f'<td valign="middle" style="font-family:{_MONO};font-size:11px;'
        f'letter-spacing:.16em;text-transform:uppercase;color:{EMPH_TEXT};font-weight:bold;">'
        f'{_esc(label)}</td></tr></table>'
    )
    if title:
        inner += (
            f'<div style="font-family:{_DISPLAY};font-weight:800;font-size:26px;'
            f'line-height:1.15;letter-spacing:-.01em;color:{INK};margin-top:12px;">'
            f'{_esc(title)}</div>'
        )
    if sub:
        inner += (
            f'<div style="font-family:{_SANS};font-size:14px;line-height:1.45;'
            f'color:{INK2};margin-top:8px;">{_esc(sub)}</div>'
        )
    return _tr(inner, "44px 28px 18px 28px")


def _toc(entries: list[tuple[str, str]]) -> str:
    """The "In this issue" row: one inline-styled link per rendered section, each to the
    web Issue at that section (an in-email ``#`` anchor is dropped by the Gmail app and
    Outlook). ``entries`` is ``(section id, heading)`` in page order."""
    if not entries:
        return ""
    links = "".join(
        f'<div style="font-family:{_SANS};font-size:15px;line-height:1.4;margin-top:6px;">'
        f'<a href="{ISSUE_URL_MARKER}#{section_id}" style="color:{EMPH_TEXT};text-decoration:underline;">'
        f"{_esc(heading)}</a></div>"
        for section_id, heading in entries
    )
    inner = (
        f'<div style="font-family:{_MONO};font-size:11px;letter-spacing:.16em;'
        f'text-transform:uppercase;color:{INK2};font-weight:bold;">In this issue</div>{links}'
    )
    return _tr(
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        f'<td bgcolor="{CARD}" style="background-color:{CARD};border:1px solid {LINE};'
        f'border-radius:8px;padding:14px 16px;">{inner}</td></tr></table>',
        "24px 28px 0 28px",
    )


def _week_line(facts: WeeklyFacts) -> str:
    parts = [f"Week {facts.week}", f"Season {facts.league.season}"]
    if facts.period.type and facts.period.type != "regular":
        parts.append(facts.period.type.capitalize())
    parts.append(f"{facts.league.format.team_count} teams")
    return " · ".join(parts)


# --------------------------------------------------------------------------- #
# Masthead + stat tiles
# --------------------------------------------------------------------------- #


def _masthead(facts: WeeklyFacts) -> str:
    return (
        f'<tr><td class="px" bgcolor="{MAST}" align="center" style="padding:34px 28px 30px;'
        f'background-color:{MAST};color:{ON_MAST};text-align:center;border-radius:14px 14px 0 0;">'
        f'<div style="font-family:{_MONO};font-size:11px;letter-spacing:.24em;'
        f'text-transform:uppercase;color:{MAST_SUB};">Commishdesk</div>'
        f'<div style="font-family:{_DISPLAY};font-weight:800;font-size:44px;line-height:1;'
        f'letter-spacing:-.02em;text-transform:uppercase;color:{ON_MAST};margin-top:12px;">'
        f'{_esc(facts.league.name)}</div>'
        f'<div style="font-family:{_MONO};font-size:12px;letter-spacing:.1em;'
        f'text-transform:uppercase;color:{MAST_SUB};margin-top:12px;">{_esc(_week_line(facts))}</div>'
        f"</td></tr>"
    )


def _tiles(facts: WeeklyFacts) -> str:
    summary = facts.period.summary
    games = facts.matchups.this_week
    high = wm.pts(summary.high.points) if summary.high is not None else "–"
    closest = "–"
    if summary.closest is not None:
        matchup = wm.find_matchup(facts, summary.closest.roster_ids)
        if matchup is not None:
            closest = wm.pts(abs(matchup.margin))
    blowouts = str(sum(1 for matchup in games if matchup.is_blowout))
    points = wm.whole(sum(m.home_points + m.away_points for m in games))
    tiles = [("High", high), ("Closest", closest), ("Blowouts", blowouts), ("Pts scored", points)]

    cells: list[str] = []
    for index, (label, value) in enumerate(tiles):
        cells.append(
            f'<td class="stack" width="109" valign="top" bgcolor="{EMPH_WASH_CARD}" '
            f'style="width:109px;background-color:{EMPH_WASH_CARD};border-top:3px solid {EMPH};'
            f'border-radius:8px;padding:14px;">'
            f'<div style="font-family:{_MONO};font-size:10px;letter-spacing:.14em;'
            f'text-transform:uppercase;color:{INK2};">{_esc(label)}</div>'
            f'<div style="font-family:{_DISPLAY};font-weight:800;font-size:26px;'
            f'line-height:1.1;color:{INK};margin-top:8px;">{_esc(value)}</div></td>'
        )
        if index < 3:
            cells.append(_GAP_CELL)

    return (
        _tr(
            _table("table-layout:fixed;width:584px;", "fw") + "<tr>" + "".join(cells) + "</tr></table>",
            "28px 28px 0 28px",
        )
    )


def _notices(issue: WeeklyIssue, headings: tuple[str, ...]) -> list[_Section]:
    out: list[_Section] = []
    if issue.dateline.startswith("UNVERIFIED"):
        body = _para(issue.dateline)
        out.append(
            _Section(
                "Unverified",
                _section_header("Unverified") + _tr(body, "0 28px 18px 28px"),
                [issue.dateline],
            )
        )
    for section in issue.sections:
        if section.heading in headings:
            continue
        body, lines = _prose(section.blocks)
        out.append(
            _Section(
                section.heading,
                _section_header(section.heading) + _tr(body, "0 28px 18px 28px"),
                lines,
            )
        )
    return out


# --------------------------------------------------------------------------- #
# Lead + awards
# --------------------------------------------------------------------------- #


def _lead_numbers(facts: WeeklyFacts, lead: LeadCandidate) -> str:
    """The key numbers of a lead with no bench bar, as one text line."""
    label = wm.labeller(facts)
    if lead.kind in ("biggest_blowout", "closest_game"):
        matchup = wm.find_matchup(facts, lead.roster_ids)
        if matchup is not None:
            win_id, win_pts, lose_id, lose_pts = wm.winner_loser(matchup)
            return (
                f"{label(win_id)} {wm.pts(win_pts)} · {label(lose_id)} {wm.pts(lose_pts)} · "
                f"margin {wm.pts(abs(matchup.margin))}"
            )
    summary = facts.period.summary
    if lead.kind == "week_high_score" and summary.high is not None:
        return (
            f"{label(summary.high.roster_id)} {wm.pts(summary.high.points)} · "
            f"league average {wm.pts(summary.avg_team_score)}"
        )
    key = wm.key_number(facts, lead)
    if lead.kind == "lineup_loss" and key:
        return f"{wm.PERFECT_LINEUP.lower()} {key}"
    return key


def _award_line(award: wm.Award) -> str:
    if award.sub.startswith("of "):
        return f"{award.key}: {award.name}, {award.value} {award.sub}"
    tail = f" ({award.sub})" if award.sub else ""
    return f"{award.key}: {award.name}, {award.value}{tail}"


def _bench_bar_html(split: wm.BenchSplit) -> str:
    """The bench bar: started fill / gap / a fixed opponent marker on a track.

    Cell widths come from the started / opponent split (each at least 1% so the
    bar never collapses), with a set 3px marker cell between the two."""

    total = split.started + split.bench
    started_pct = 1
    opp_pct = 1
    if total > 0:
        started_pct = min(99, max(1, round(split.started / total * 100)))
        opp_pct = min(99, max(1, round(split.opponent / total * 100)))
    gap_pct = max(1, opp_pct - started_pct)

    bar = (
        "<div>"
        + _table("margin-top:22px;")
        + "<tr>"
        + f'<td width="{started_pct}%" height="18" bgcolor="{BAR}" '
        f'style="background-color:{BAR};height:18px;font-size:0;'
        f'line-height:18px;border-radius:9px 0 0 9px;">&nbsp;</td>'
        + f'<td width="{gap_pct}%" height="18" bgcolor="{BARLO}" '
        f'style="background-color:{BARLO};height:18px;font-size:0;'
        f'line-height:18px;">&nbsp;</td>'
        + f'<td width="3" height="18" bgcolor="{BAD}" '
        f'style="background-color:{BAD};height:18px;font-size:0;'
        f'line-height:18px;">&nbsp;</td>'
        + f'<td height="18" bgcolor="{BARLO}" '
        f'style="background-color:{BARLO};height:18px;font-size:0;'
        f'line-height:18px;border-radius:0 9px 9px 0;">&nbsp;</td>'
        + "</tr></table></div>"
    )

    labels = [
        ("Started", wm.pts(split.started), EMPH_TEXT, "33%", "left"),
        (wm.PERFECT_LINEUP, wm.pts(split.bench), INK, "34%", "left"),
        ("Opponent", wm.pts(split.opponent), BAD_TEXT, "33%", "right"),
    ]
    stats = _table("margin-top:6px;") + "<tr>"
    for label, value, colour, width, align in labels:
        stats += (
            f'<td width="{width}" valign="top" align="{align}" '
            f'style="width:{width};padding:8px 0 0;text-align:{align};">'
            f'<div style="font-family:{_MONO};font-size:10px;letter-spacing:.12em;'
            f'text-transform:uppercase;color:{INK2};">{_esc(label)}</div>'
            f'<div style="font-family:{_DISPLAY};font-weight:800;font-size:20px;'
            f'color:{colour};margin-top:4px;">{value}</div></td>'
        )
    stats += "</tr></table>"
    return bar + stats


def _award_card(award: wm.Award, last_col: bool) -> str:
    kind = award.kind
    if kind == "coach":
        bg, label_colour, edge = GOOD_WASH_PAPER, GOOD_LAB, GOOD
    elif kind == "player":
        bg, label_colour, edge = EMPH_WASH_PAPER, EMPH_TEXT, EMPH
    elif kind == "bust":
        bg, label_colour, edge = BAD_WASH_PAPER, BAD_LAB, BAD
    else:
        bg, label_colour, edge = NOTABLE_WASH_PAPER, INK, NOTABLE

    if award.sub.startswith("of "):
        sub = f"{award.value} {award.sub}"
    else:
        sub = " · ".join(part for part in (award.value, award.sub) if part)

    cell = (
        f'<td class="stack" width="250" valign="top" bgcolor="{bg}" style="width:250px;background-color:{bg};'
        f'border-left:4px solid {edge};border-radius:10px;padding:16px;">'
        f'<div style="font-family:{_MONO};font-size:10px;letter-spacing:.12em;'
        f'text-transform:uppercase;font-weight:bold;color:{label_colour};">{_esc(award.key)}</div>'
        f'<div style="font-family:{_DISPLAY};font-weight:800;font-size:17px;line-height:1.2;'
        f'color:{INK};margin-top:8px;">{_esc(award.name)}</div>'
        f'<div style="font-family:{_SANS};font-size:13px;line-height:1.35;color:{INK2};'
        f'margin-top:5px;">{_esc(sub)}</div></td>'
    )
    if not last_col:
        cell += _GAP_CELL
    return cell


def _awards_html(awards: Sequence[wm.Award]) -> str:
    if not awards:
        return ""
    html = _table("table-layout:fixed;width:584px;", "fw")
    for index in range(0, len(awards), 2):
        pair: list[wm.Award | None] = list(awards[index : index + 2])
        if len(pair) == 1:
            pair.append(None)
        html += "<tr>"
        for j, award in enumerate(pair):
            if award is None:
                html += '<td class="gap" width="250" style="width:250px;">&nbsp;</td>'
                continue
            html += _award_card(award, j == len(pair) - 1)
        html += "</tr>"
        if index + 2 < len(awards):
            html += (
                '<tr class="gap"><td colspan="3" height="12" '
                'style="height:12px;font-size:0;line-height:12px;">&nbsp;</td></tr>'
            )
    html += "</table>"
    return html


def _lead(facts: WeeklyFacts, blocks: list[str]) -> _Section | None:
    lead = wm.choose_lead(facts)
    award_lines = [_award_line(award) for award in wm.awards(facts)]

    if lead is not None and lead.hook:
        hook = lead.hook
        prose = [block for block in blocks if block != hook]
    elif blocks:
        hook, prose = blocks[0], blocks[1:]
    elif award_lines:
        hook, prose = "", []
    else:
        return None

    text: list[str] = []
    if hook:
        text.append(hook)

    card_parts: list[str] = []
    if hook:
        card_parts.append(
            f'<div style="font-family:{_DISPLAY};font-weight:800;font-size:22px;'
            f'line-height:1.22;color:{INK};">{_esc(hook)}</div>'
        )

    split = wm.bench_split(facts, lead) if lead is not None else None
    if split is not None:
        card_parts.append(_bench_bar_html(split))
        caption = (
            f"started {wm.pts(split.started)} · {wm.PERFECT_LINEUP.lower()} {wm.pts(split.bench)} · "
            f"opponent {wm.pts(split.opponent)}"
        )
        text.append(caption)  # text/plain only: the HTML's labelled figures replace it
    elif lead is not None:
        numbers = _lead_numbers(facts, lead)
        if numbers:
            card_parts.append(_small(numbers))
            text.append(numbers)

    prose_html, prose_lines = _prose(prose, INK, 16, 20)
    card_parts.append(prose_html)
    _add_prose(text, prose_lines)

    if award_lines:
        if text:
            text.append("")
        text.extend(award_lines)

    html = _section_header("The lead")
    if any(card_parts):
        card = (
            _table()
            + f'<tr><td bgcolor="{CARD}" style="background-color:{CARD};border:1px solid {LINE};'
            f'border-radius:12px;padding:24px;">'
            + "".join(card_parts)
            + "</td></tr></table>"
        )
        html += _tr(card, "0 28px")
    awards_html = _awards_html(wm.awards(facts))
    if awards_html:
        html += _tr(awards_html, "18px 28px 0")
    return _Section("The lead", html, text)


# --------------------------------------------------------------------------- #
# Results
# --------------------------------------------------------------------------- #

_TAG_WORDS = {
    "week_high": ("Week high", INK, NOTABLE_WASH_CARD),
    "closest": ("Nail-biter", EMPH_TEXT, EMPH_WASH_CARD),
    "blowout": ("Blowout", BAD_TEXT, BAD_WASH_CARD),
}


def _names_both_sides(block: str, game: WeeklyNarrationGame) -> bool:
    """Whether *block* is a sentence about *game*: it names the loser side and, unless
    the game was a tie, the winner too."""
    return bool(game.loser and game.loser in block and (game.winner is None or game.winner in block))


def _results_title(games: Sequence[object]) -> str:
    n = len(games)
    title = f"{wm.spell(n).capitalize()} game{'s' if n != 1 else ''}"
    blowouts = sum(1 for game in games if getattr(game, "is_blowout", False))
    if blowouts:
        title += f", {wm.spell(blowouts)} that {'wasn’t' if blowouts == 1 else 'weren’t'} close"
    return title


def _game_side(name: str, code: str, points: str, *, winner: bool, tie: bool) -> str:
    indicator = "T" if tie else ("W" if winner else "L")
    indicator_colour = GOOD_TEXT if winner and not tie else INK2
    return (
        _table()
        + f'<tr>{_mono_cell(code)}'
        f'<td style="font-family:{_SANS};font-weight:{"800" if winner and not tie else "500"};'
        f'font-size:15px;color:{INK if winner and not tie else INK2};">{_esc(name)}</td>'
        f'<td width="70" align="right" style="width:70px;font-family:{_MONO};font-size:15px;'
        f'font-weight:bold;color:{INK if winner and not tie else INK2};">{points}</td>'
        f'<td width="24" align="right" style="width:24px;font-family:{_MONO};font-size:11px;'
        f'font-weight:bold;color:{indicator_colour};">{indicator}</td></tr></table>'
    )


def _results(facts: WeeklyFacts, blocks: list[str]) -> _Section | None:
    games = facts.matchups.this_week
    if not games:
        return None
    label = wm.labeller(facts)
    history = wm.history_view(facts)
    # The same unique two-letter codes the web page prints (8.16b).
    codes = wm.monogram_codes([wm.team_label(team) for team in facts.teams])
    text: list[str] = []
    cards: list[str] = []

    for matchup in games:
        win_id, win_pts, lose_id, lose_pts = wm.winner_loser(matchup)
        tie = matchup.winner_roster_id is None
        tag = _TAG_WORDS.get(wm.game_tag(facts, matchup) or "")

        winner_name = label(win_id)
        loser_name = label(lose_id)
        winner_bg = CARD if tie else WIN_TINT

        top = (
            f'<tr><td bgcolor="{winner_bg}" style="background-color:{winner_bg};'
            f'border-radius:11px 11px 0 0;padding:12px 16px;">'
            + _game_side(winner_name, _code(codes, winner_name), wm.pts(win_pts), winner=True, tie=tie)
            + "</td></tr>"
        )

        tag_html = ""
        if tag:
            tag_html = (
                '<div style="margin-top:10px;padding-left:38px;">'
                + _chip(tag[0], tag[1], tag[2])
                + '<div style="clear:both;font-size:0;height:0;">&nbsp;</div></div>'
            )
        bottom = (
            '<tr><td style="padding:12px 16px;">'
            + _game_side(loser_name, _code(codes, loser_name), wm.pts(lose_pts), winner=False, tie=tie)
            + tag_html
            + "</td></tr>"
        )
        game_line = history.for_game(win_id, lose_id) if history is not None else None
        history_row = (
            f'<tr><td style="padding:10px 16px 12px;border-top:1px solid {LINE};'
            f'font-family:{_SANS};font-size:13px;line-height:1.45;color:{INK2};">'
            f'<span style="font-family:{_MONO};font-size:10px;letter-spacing:1px;text-transform:uppercase;'
            f'color:{EMPH_TEXT};">History</span><br>{_esc(game_line)}</td></tr>'
            if game_line
            else ""
        )
        cards.append(
            f'<tr><td bgcolor="{CARD}" style="background-color:{CARD};border:1px solid {LINE};'
            f'border-radius:12px;padding:0;"><table role="presentation" width="100%" '
            f'cellpadding="0" cellspacing="0">{top}{bottom}{history_row}</table></td></tr>'
            '<tr><td height="12" style="height:12px;font-size:0;line-height:12px;">&nbsp;</td></tr>'
        )

        if tie:
            text.append(
                f"{winner_name} {wm.pts(win_pts)} tied {loser_name} {wm.pts(lose_pts)}"
                + (f" [{tag[0]}]" if tag else "")
            )
        else:
            text.append(
                f"{winner_name} {wm.pts(win_pts)} over {loser_name} {wm.pts(lose_pts)}"
                + (f" [{tag[0]}]" if tag else "")
            )
        if game_line:
            text.append(f"  {game_line}")

    # Story 6-11: the per-game sentences (the leading blocks that name both teams of a
    # game, plus the template's "The other N ..." roll-up of the games it did not narrate)
    # repeat the cards; only the trend lines that follow them stay.
    narrated = facts.narration.games
    leading = 0
    for block in blocks:
        if not (is_game_rollup(block) or any(_names_both_sides(block, game) for game in narrated)):
            break
        leading += 1
    prose_html, prose_lines = _prose(blocks[leading:])
    if history is not None and history.league:
        text.extend(["", wm.HISTORY_HEADING, *(f"- {line}" for line in history.league)])
    if history is not None and history.note:
        text.append(history.note)
    _add_prose(text, prose_lines)

    html = _section_header("Around the league", _results_title(games))
    html += _tr(_table() + "".join(cards) + "</table>", "0 28px 0")
    if history is not None and (history.league or history.note):
        league_html = ""
        if history.league:
            league_html += (
                f'<div style="font-family:{_SANS};font-size:18px;font-weight:bold;line-height:1.2;'
                f'color:{INK};padding-top:4px;">{_esc(wm.HISTORY_HEADING)}</div>'
            )
            league_html += "".join(_para(line, INK2, 14, 6) for line in history.league)
        if history.note:
            league_html += _small(history.note)
        html += _tr(league_html, "8px 28px 0")
    if prose_html:
        html += _tr(prose_html, "0 28px")
    return _Section("Around the league", html, text)


# --------------------------------------------------------------------------- #
# Standings
# --------------------------------------------------------------------------- #


#: Story 6-11: the bye/bubble chips, the "who makes it" subtitle and the bracket
#: summary only earn their bytes close to the playoffs.
PLAYOFF_WINDOW_WEEKS = 4


def _in_playoff_window(facts: WeeklyFacts) -> bool:
    """True from ``PLAYOFF_WINDOW_WEEKS`` weeks before the playoffs start (and
    through them). A league that declares no playoff shape, or Week 1, is outside."""
    playoff = facts.league.format.playoff
    if playoff is None or not facts.period.has_prior_week:
        return False
    return playoff.start_week - facts.week <= PLAYOFF_WINDOW_WEEKS


def _standings_title(facts: WeeklyFacts) -> str:
    if not facts.period.has_prior_week:
        return "Standings by points"
    playoff = facts.league.format.playoff
    if _in_playoff_window(facts) and facts.standings.playoff_picture is not None and playoff is not None:
        title = f"{wm.spell(playoff.bracket_teams).capitalize()} make it"
        if playoff.byes:
            title += f", {wm.spell(playoff.byes)} get {'a bye' if playoff.byes == 1 else 'byes'}"
        return title
    return "The table"


def _odds_row_html(row: wm.OddsRow, view: wm.OddsView, codes: dict[str, str], *, phone_hidden: bool) -> str:
    cls = ' class="po-r5"' if phone_hidden else ""
    cell = f"padding:9px 4px;border-top:1px solid {LINE};vertical-align:middle;"
    if row.status == "in_race":
        filled = max(1, min(100, round(row.make * 100)))
        bar = _table() + "<tr>"
        bar += (
            f'<td width="{filled}%" height="8" bgcolor="{BAR}" style="background-color:{BAR};height:8px;'
            f'font-size:0;line-height:8px;border-radius:4px;">&nbsp;</td>'
        )
        if filled < 100:
            bar += '<td style="font-size:0;">&nbsp;</td>'
        bar += "</tr></table>"
        main = (
            f'<td width="70" style="width:70px;{cell}">{bar}</td>'
            f'<td width="44" align="right" style="width:44px;{cell}font-family:{_MONO};font-size:13px;'
            f'color:{INK};">{_esc(row.pct or "")}</td>'
        )
    else:
        if row.status == "clinched":
            pill_style = f"background-color:{INK};color:{ON_MAST};border:2px solid {INK};"
            word = "Clinched"
        else:
            pill_style = f"color:{INK2};border:2px solid {CUT};"
            word = "Eliminated"
        main = (
            f'<td colspan="2" align="right" style="{cell}"><span style="display:inline-block;{pill_style}'
            f'font-family:{_MONO};font-size:10px;font-weight:bold;letter-spacing:.08em;text-transform:uppercase;'
            f'padding:1px 8px;border-radius:999px;">{word}</span></td>'
        )
    extra = []
    if row.bye is not None:
        extra.append(f"Bye {row.bye}")
    if row.division is not None:
        extra.append(f"Div. {row.division}")
    sub = (
        f'<div style="font-family:{_MONO};font-size:11px;color:{INK2};padding-top:2px;">{_esc(" · ".join(extra))}</div>'
        if extra
        else ""
    )
    return (
        f'<tr{cls}>{_mono_cell(_code(codes, row.label), 24)}'
        f'<td aria-label="{_esc(row.name)}" '
        f'style="{cell}font-family:{_SANS};font-size:14px;font-weight:700;color:{INK};">'
        f"{_esc(row.label)}{sub}</td>{main}</tr>"
    )


def _odds_section(facts: WeeklyFacts) -> tuple[str, list[str]]:
    """The compact odds block for the standings section: ``(html rows, text lines)``, or two
    empties when the Facts carry no block. HTML shows the top six (four at 320 px) plus the
    biggest mover and links to the full list; the text part shows every row up to 12 teams, else
    the top eight and a count."""
    view = wm.odds_view(facts)
    if view is None:
        return "", []
    codes = wm.monogram_codes([wm.team_label(team) for team in facts.teams])
    shown = wm.odds_email_rows(view)
    rows = "".join(
        _odds_row_html(row, view, codes, phone_hidden=index >= wm.ODDS_EMAIL_PHONE_ROWS and row is not view.mover)
        for index, row in enumerate(shown)
    )
    link = f"color:{EMPH_TEXT};text-decoration:underline;"
    more = ""
    if view.total > len(shown):
        more = (
            f'<a href="{ISSUE_URL_MARKER}#standings" style="{link}">All {view.total} teams in the web Issue</a> · '
        )
    docs = f'<a href="{SITE_URL_MARKER}{wm.DOCS_PLAYOFF_ODDS}" style="{link}">{wm.ODDS_LINK_TEXT}</a>'
    html = _tr(
        f'<div style="font-family:{_MONO};font-size:10px;letter-spacing:.1em;text-transform:uppercase;'
        f'color:{INK2};padding-top:18px;">Playoff odds</div>'
        + (_para(view.header, INK, 14, 6) if view.header else "")
        + _table("border-collapse:separate;border-spacing:0;margin-top:8px;")
        + rows
        + "</table>"
        + f'<div style="font-family:{_MONO};font-size:11px;line-height:1.6;color:{INK2};padding-top:8px;">'
        f"{more}{docs}</div>",
        "0 28px",
    )
    text_rows, left_out = wm.odds_text_rows(view)
    text = ["", "Playoff odds"]
    if view.header:
        text.append(view.header)
    text.extend(f"{row.rank:>2}. {wm.odds_row_line(row)}" for row in text_rows)
    if left_out:
        text.append(f"and {left_out} more")
    text.append(f"{wm.ODDS_LINK_TEXT}: {wm.DOCS_PLAYOFF_ODDS}")
    return html, text


def _standings(facts: WeeklyFacts, blocks: list[str]) -> _Section | None:
    cold_start = not facts.period.has_prior_week
    order = wm.standings_order(facts)
    if not order:
        return None
    picture = None if cold_start else facts.standings.playoff_picture
    window = _in_playoff_window(facts)
    byes = set(picture.byes) if picture and window else set()
    bubble = set(picture.bubble) if picture and window else set()
    cut = picture.cut_line_after_rank if picture else None
    max_pf = max(team.season.points_for for team in order)
    text: list[str] = [_standings_title(facts)]
    unconfirmed_note = "seeding unconfirmed — derived from the standings"
    if picture is not None and picture.seeding_unconfirmed:
        text.append(unconfirmed_note)

    cell = f"padding:12px 6px;border-top:1px solid {LINE};"
    rows: list[str] = []
    rows.append(
        f'<tr><td style="font-family:{_MONO};font-size:10px;letter-spacing:.1em;'
        f'text-transform:uppercase;color:{INK2};padding:0 0 10px 10px;">#</td>'
        f'<td style="font-family:{_MONO};font-size:10px;letter-spacing:.1em;'
        f'text-transform:uppercase;color:{INK2};padding-bottom:10px;">Team</td>'
        f'<td align="right" style="font-family:{_MONO};font-size:10px;letter-spacing:.1em;'
        f'text-transform:uppercase;color:{INK2};padding-bottom:10px;">W-L</td>'
        f'<td class="hide" style="font-family:{_MONO};font-size:10px;letter-spacing:.1em;'
        f'text-transform:uppercase;color:{INK2};padding:0 0 10px 12px;">Points for</td>'
        f'<td align="right" style="font-family:{_MONO};font-size:10px;letter-spacing:.1em;'
        f'text-transform:uppercase;color:{INK2};padding-bottom:10px;"></td>'
        f'<td style="font-family:{_MONO};font-size:10px;letter-spacing:.1em;'
        f'text-transform:uppercase;color:{INK2};padding-bottom:10px;"></td></tr>'
    )

    for index, team in enumerate(order, start=1):
        season = team.season
        name = wm.team_label(team)
        rec = wm.record(season.record.w, season.record.l, season.record.t)
        below = cut is not None and index > cut
        filled = round(season.points_for / max_pf * 100) if max_pf > 0 else 0
        marker = ""
        marker_text = ""
        if team.roster_id in byes:
            marker = _chip("Bye", GOOD_TEXT, GOOD_WASH_CARD)
            marker_text = " [BYE]"
        elif team.roster_id in bubble:
            marker = _chip("Bubble", INK, NOTABLE_WASH_CARD)
            marker_text = " [BUBBLE]"

        bar = _table() + "<tr>"
        if filled > 0:
            bar += (
                f'<td width="{filled}%" height="8" bgcolor="{BAR}" '
                f'style="background-color:{BAR};height:8px;font-size:0;line-height:8px;'
                f'border-radius:4px;">&nbsp;</td>'
            )
        if filled < 100:
            bar += '<td style="font-size:0;">&nbsp;</td>'
        bar += "</tr></table>"

        bg = WIN_TINT if marker_text == " [BYE]" else CARD
        weight = "800" if not below else "500"
        rows.append(
            "<tr>"
            f'<td bgcolor="{bg}" width="30" style="background-color:{bg};width:30px;'
            f'padding:12px 4px 12px 10px;'
            f'border-top:1px solid {LINE};border-radius:8px 0 0 8px;font-family:{_MONO};'
            f'font-size:13px;color:{INK2};">{index}</td>'
            f'<td bgcolor="{bg}" style="background-color:{bg};border-top:1px solid {LINE};{cell}'
            f'font-family:{_SANS};font-size:15px;font-weight:{weight};color:{INK};">{_esc(name)}</td>'
            f'<td bgcolor="{bg}" width="44" align="right" style="background-color:{bg};width:44px;'
            f'padding:12px 6px;border-top:1px solid {LINE};font-family:{_MONO};font-size:13px;'
            f'color:{INK};">{_esc(rec)}</td>'
            f'<td class="hide" bgcolor="{bg}" width="96" style="background-color:{bg};width:96px;'
            f'border-top:1px solid {LINE};padding:12px 6px 12px 12px;">{bar}</td>'
            f'<td bgcolor="{bg}" width="46" align="right" style="background-color:{bg};width:46px;'
            f'padding:12px 6px;border-top:1px solid {LINE};font-family:{_MONO};font-size:12px;color:{INK2};">'
            f'{_esc(wm.whole(season.points_for))}</td>'
            f'<td bgcolor="{bg}" width="66" style="background-color:{bg};width:66px;'
            f'border-top:1px solid {LINE};border-radius:0 8px 8px 0;padding:10px 8px 10px 4px;'
            f'vertical-align:middle;">{marker or "&nbsp;"}</td></tr>'
        )
        rank = index if cold_start else season.rank
        text.append(f"{rank:>2}. {name} — {rec}, {wm.whole(season.points_for)} PF{marker_text}")
        if cut is not None and index == cut and index < len(order):
            rows.append(
                f'<tr><td colspan="6" style="padding:10px 0;">'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
                f'<td style="border-top:2px dashed {CUT};font-family:{_MONO};font-size:10px;'
                f'letter-spacing:.14em;text-transform:uppercase;color:{INK2};padding-top:8px;'
                f'font-weight:bold;">Playoff line</td></tr></table></td></tr>'
            )
            text.append("--- playoff line ---")

    table = _table("border-collapse:separate;border-spacing:0;") + "".join(rows) + "</table>"
    # Story 6-11: the per-row sentences repeat the table. Inside the playoff window the
    # last block (the bracket summary) stays; at cold start there is none.
    kept = blocks[-1:] if window and picture is not None else []
    prose_html, prose_lines = _prose(kept)
    odds_html, odds_text = _odds_section(facts)
    text.extend(odds_text)
    _add_prose(text, prose_lines)
    html = _section_header("Standings", _standings_title(facts))
    if picture is not None and picture.seeding_unconfirmed:
        html += _tr(_para(unconfirmed_note), "0 28px")
    html += _tr(table, "2px 28px 0")
    html += odds_html
    if prose_html:
        html += _tr(prose_html, "0 28px")
    return _Section("Standings", html, text)


# --------------------------------------------------------------------------- #
# Power
# --------------------------------------------------------------------------- #


def _power(facts: WeeklyFacts, blocks: list[str]) -> _Section | None:
    rows = wm.power_rows(facts)
    if not rows:
        return None
    text: list[str] = []
    table_rows: list[str] = []

    for row in rows:
        team = row.team
        power = team.season.power
        rec = wm.record(team.season.record.w, team.season.record.l, team.season.record.t)
        rank = str(row.published) if row.published is not None else "–"
        delta = power.week_delta
        arrow_html = ""
        arrow_text = ""
        if delta:
            arrow_text = f"▲{delta}" if delta > 0 else f"▼{-delta}"
            arrow_html = " " + _mono(arrow_text, GOOD_TEXT if delta > 0 else BAD_TEXT)
        name = wm.team_label(team)
        text.append(f"{rank:>2}. {name} — {rec}{' ' + arrow_text if arrow_text else ''}")

        table_rows.append(
            "<tr>"
            f'<td bgcolor="{CARD}" width="34" style="background-color:{CARD};width:34px;'
            f'border-top:1px solid {LINE};padding:14px 4px 14px 14px;'
            f'font-family:{_SANS};font-weight:800;font-size:18px;color:{INK};">{_esc(rank)}</td>'
            f'<td bgcolor="{CARD}" style="background-color:{CARD};border-top:1px solid {LINE};'
            f'padding:14px 6px;"><div style="font-family:{_SANS};font-weight:bold;font-size:15px;'
            f'color:{INK};">{_esc(name)}</div><div style="font-family:{_MONO};font-size:11px;'
            f'color:{INK2};margin-top:4px;">{_esc(rec)}</div></td>'
            f'<td bgcolor="{CARD}" width="44" align="right" style="background-color:{CARD};width:44px;'
            f'border-top:1px solid {LINE};padding:14px 14px 14px 6px;font-family:{_MONO};'
            f'font-size:12px;">{arrow_html}</td></tr>'
        )

        if row.published is not None and row.model is not None and row.published != row.model:
            up = row.published < row.model
            fg = GOOD_TEXT if up else BAD_TEXT
            bg = GOOD_WASH_CARD if up else BAD_WASH_CARD
            chip = f"{'▲ Nudged up' if up else '▼ Nudged down'} · model #{row.model}"
            reason = row.reason
            table_rows.append(
                f'<tr><td bgcolor="{bg}" colspan="3" style="background-color:{bg};'
                f'padding:12px 16px 14px 52px;">'
                f'<div style="font-family:{_MONO};font-size:10px;letter-spacing:.1em;'
                f'text-transform:uppercase;font-weight:bold;color:{fg};">{_esc(chip)}</div>'
                f'<div style="font-family:{_SANS};font-size:13px;line-height:1.4;'
                f'color:{INK};margin-top:6px;">{_esc(reason) if reason else ""}</div></td></tr>'
            )
            text.append(f"    {chip}" + (f" — {reason}" if reason else ""))

    # Story 6-11: the per-team power sentences repeat the table; nothing is kept.
    prose_html, prose_lines = _prose([])
    _add_prose(text, prose_lines)

    table = (
        _table("border:1px solid " + LINE + ";border-radius:12px;border-collapse:separate;")
        + "".join(table_rows)
        + "</table>"
    )
    html = _section_header("Power rankings", "Who’s actually good")
    html += _tr(table, "2px 28px 0")
    if prose_html:
        html += _tr(prose_html, "0 28px")
    return _Section("Power rankings", html, text)


# --------------------------------------------------------------------------- #
# Luck — diverging cell-width bars
# --------------------------------------------------------------------------- #


def luck_bar(value: float, peak: float) -> str:
    """``█`` × a length scaled to at most :data:`LUCK_BAR_MAX`, never fewer than one."""
    scaled = round(abs(value) / peak * LUCK_BAR_MAX) if peak > 0 else 0
    return "█" * max(1, min(LUCK_BAR_MAX, scaled))


def _luck(facts: WeeklyFacts, blocks: list[str]) -> _Section | None:
    rows = wm.luck_rows(facts)
    if not rows:
        return None
    peak = max(abs(value) for value, _team in rows)
    width = max(len(wm.team_label(team)) for _value, team in rows)
    text: list[str] = []
    html_rows: list[str] = []

    header = (
        "<tr>"
        f'<td colspan="3" style="padding:0 0 12px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        f'<td style="font-family:{_MONO};font-size:10px;letter-spacing:.12em;'
        f'color:{BAD_TEXT};font-weight:bold;">◀ ROBBED</td>'
        f'<td align="right" style="font-family:{_MONO};font-size:10px;letter-spacing:.12em;'
        f'color:{GOOD_TEXT};font-weight:bold;">BLESSED ▶</td></tr></table></td></tr>'
    )
    html_rows.append(header)

    for value, team in rows:
        name = wm.team_label(team)
        block_bar = luck_bar(value, peak)
        text.append(f"{name:<{width}}  {wm.signed(value):>5}  {block_bar}")

        wd = max(2, round(abs(value) / peak * 100)) if peak > 0 else 0
        sign = ("−" if value < 0 else "+") + f"{abs(value):.1f}"
        colour = BAD_TEXT if value < 0 else GOOD_TEXT if value > 0 else INK2
        if value >= 0:
            bar = (
                f'<td width="50%" style="width:50%;">&nbsp;</td>'
                f'<td width="50%" style="width:50%;border-left:1px solid {CUT};">'
                f'<table role="presentation" cellpadding="0" cellspacing="0" width="{wd}%"><tr>'
                f'<td height="14" bgcolor="{GOOD}" style="background-color:{GOOD};height:14px;'
                f'font-size:0;line-height:14px;border-radius:0 7px 7px 0;">&nbsp;</td></tr></table></td>'
            )
        else:
            bar = (
                f'<td width="50%" align="right" style="width:50%;">'
                f'<table role="presentation" align="right" cellpadding="0" cellspacing="0" '
                f'width="{wd}%"><tr><td height="14" bgcolor="{BAD}" style="background-color:{BAD};'
                f'height:14px;font-size:0;line-height:14px;border-radius:7px 0 0 7px;">&nbsp;</td></tr></table></td>'
                f'<td width="50%" style="width:50%;border-left:1px solid {CUT};">&nbsp;</td>'
            )
        html_rows.append(
            "<tr>"
            f'<td class="lname" width="150" style="width:150px;padding:9px 0;border-top:1px solid {LINE};'
            f'font-family:{_SANS};font-size:14px;color:{INK};">{_esc(name)}</td>'
            f'<td width="44" align="right" style="width:44px;padding:9px 10px 9px 0;'
            f'border-top:1px solid {LINE};font-family:{_MONO};font-size:13px;font-weight:bold;'
            f'color:{colour};">{sign}</td>'
            f'<td style="border-top:1px solid {LINE};padding:9px 0;">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'{bar}</tr></table></td></tr>'
        )

    # Story 6-11: the per-team luck sentences repeat the bars; nothing is kept.
    prose_html, prose_lines = _prose([])
    _add_prose(text, prose_lines)
    table = _table() + "".join(html_rows) + "</table>"
    html = _section_header("The luck index", "Who the schedule favoured", "Wins minus expected wins.")
    html += _tr(table, "6px 28px 0")
    if prose_html:
        html += _tr(prose_html, "0 28px")
    return _Section("The luck index", html, text)


# --------------------------------------------------------------------------- #
# Next week
# --------------------------------------------------------------------------- #


def _next_week(facts: WeeklyFacts, blocks: list[str]) -> _Section | None:
    cards = facts.matchups.next_week
    if not cards:
        return None
    label = wm.labeller(facts)
    shared = wm.shared_stakes(cards)
    text: list[str] = []
    cards_html: list[str] = []
    stakes_row = ""

    shared_line = ""
    if shared:
        shared_line = "On the line in every game: " + ", ".join(wm.stake_label(tag) for tag in shared)
        text.append(shared_line)

    byes_line = ""
    if facts.period.nfl_byes_next_week:
        byes_line = "NFL teams on bye: " + ", ".join(sorted(facts.period.nfl_byes_next_week))
        text.append(byes_line)

    if shared_line or byes_line:
        block_inner = ""
        if shared_line:
            head, rest = shared_line.split(": ", 1)
            block_inner += f'<b style="color:{EMPH_TEXT};">{_esc(head)}:</b> {_esc(rest.replace(", ", " · "))}'
        if byes_line:
            if block_inner:
                block_inner += "<br>"
            block_inner += f'<span style="color:{INK2};">{_esc(byes_line)}</span>'
        stakes_row = (
            _tr(
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
                f'<td bgcolor="{EMPH_WASH_CARD}" style="background-color:{EMPH_WASH_CARD};'
                f'border-radius:10px;padding:14px 16px;font-family:{_SANS};font-size:14px;'
                f'line-height:1.5;color:{INK};">{block_inner}</td></tr></table>',
                "0 28px 18px 28px",
            )
        )

    power_rank = {row.team.roster_id: row.published for row in wm.power_rows(facts)}

    for card in cards:
        a, b = label(card.a_roster_id), label(card.b_roster_id)
        gotw = card.game_of_week
        edge = f"2px solid {NOTABLE}" if gotw else f"1px solid {LINE}"
        head = ""
        if gotw:
            head = (
                f'<tr><td colspan="3" bgcolor="{NOTABLE}" style="background-color:{NOTABLE};'
                f'color:{INK};padding:4px 14px;border-radius:9px 9px 0 0;font-family:{_MONO};'
                f'font-size:10px;letter-spacing:.14em;text-transform:uppercase;font-weight:bold;">'
                f'★ Game of the week</td></tr>'
            )
        a_rank = power_rank.get(card.a_roster_id)
        b_rank = power_rank.get(card.b_roster_id)
        a_power = f" · power #{a_rank}" if a_rank is not None else ""
        b_power = f" · power #{b_rank}" if b_rank is not None else ""
        bye = ""
        own = [wm.stake_label(tag) for tag in wm.own_stakes(card, shared)]
        line = (
            f"{a} ({wm.display_record(card.a_record)}) vs {b} ({wm.display_record(card.b_record)})"
            + (" [Game of the week]" if gotw else "")
            + "".join(f" [{stake}]" for stake in own)
        )
        if card.bye_impact:
            names = ", ".join(
                f"{player.name} ({' '.join(p for p in (player.pos, player.nfl_team) if p)})"
                if (player.pos or player.nfl_team)
                else player.name
                for player in card.bye_impact
            )
            bye = "On bye: " + ", ".join(player.name for player in card.bye_impact)
            text.append(line)
            text.append(f"    On bye: {names}")
        else:
            text.append(line)

        cards_html.append(
            f'<tr><td style="padding-bottom:14px;">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{CARD}" '
            f'style="background-color:{CARD};border:{edge};border-radius:12px;border-collapse:separate;">'
            f"{head}"
            f'<tr><td width="46%" valign="top" style="padding:16px 4px 16px 16px;">'
            f'<div style="font-family:{_SANS};font-weight:bold;font-size:15px;color:{INK};">{_esc(a)}</div>'
            f'<div style="font-family:{_MONO};font-size:11px;color:{INK2};margin-top:5px;">'
            f'{_esc(wm.display_record(card.a_record))}{a_power}</div></td>'
            f'<td width="8%" align="center" valign="middle" style="font-family:{_MONO};font-size:11px;'
            f'letter-spacing:.1em;color:{INK2};">VS</td>'
            f'<td width="46%" valign="top" align="right" style="padding:16px 16px 16px 4px;">'
            f'<div style="font-family:{_SANS};font-weight:bold;font-size:15px;color:{INK};">{_esc(b)}</div>'
            f'<div style="font-family:{_MONO};font-size:11px;color:{INK2};margin-top:5px;">'
            f'{_esc(wm.display_record(card.b_record))}{b_power}</div></td></tr>'
            + (
                f'<tr><td colspan="3" style="padding:0 16px 10px;font-family:{_MONO};font-size:11px;'
                f'letter-spacing:.08em;text-transform:uppercase;color:{INK2};">'
                f'{_esc(" · ".join(own))}</td></tr>'
                if own
                else ""
            )
            + (
                f'<tr><td colspan="3" style="padding:0 16px 14px;font-family:{_SANS};font-size:12px;'
                f'color:{INK2};">{_esc(bye)}</td></tr>'
                if bye
                else ""
            )
            + "</table></td></tr>"
        )

    # Story 6-11: the per-card sentences repeat the cards; the shared "On the line"
    # row and the NFL-bye row above are the only prose.
    prose_html, prose_lines = _prose([])
    _add_prose(text, prose_lines)
    html = _section_header("Next week", "Byes, wildcards and a division race")
    if shared_line or byes_line:
        html += stakes_row
    html += _tr(_table() + "".join(cards_html) + "</table>", "0 28px")
    if prose_html:
        html += _tr(prose_html, "0 28px")
    return _Section("Next week", html, text)


# --------------------------------------------------------------------------- #
# Transactions
# --------------------------------------------------------------------------- #


def _who(name: str, pos: str | None) -> str:
    return f"{name} {pos}" if pos else name


def _moves_table(facts: WeeklyFacts, moves: list[WeeklyMove]) -> tuple[str, list[str]]:
    label = wm.labeller(facts)
    body_rows: list[str] = []
    text = ["This week:"]
    for move in moves:
        kind = {"waiver": "Waiver", "free_agent": "Free agent"}.get(
            move.type, move.type.replace("_", " ").capitalize()
        )
        team = label(move.roster_ids[0]) if move.roster_ids else ""
        players_add = [f"Add {_who(p.name, p.pos)}" for p in move.adds]
        players_drop = [f"Drop {_who(p.name, p.pos)}" for p in move.drops]
        faab = f"${move.faab}" if move.faab is not None else "–"

        def _row(chip: str, player: object, trailing: str) -> str:
            pos = getattr(player, "pos", None)
            return (
                f'<tr><td width="54" style="width:54px;padding:5px 0;">{chip}</td>'
                f'<td style="font-family:{_SANS};font-size:14px;color:{INK};">'
                f'<b>{_esc(getattr(player, "name", ""))}</b>{" " + _esc(pos) if pos else ""}</td>'
                f'<td align="right" style="font-family:{_MONO};font-size:12px;color:{INK2};">'
                f"{trailing}</td></tr>"
            )

        add_chip = _chip("Add", GOOD_TEXT, GOOD_WASH_CARD)
        drop_chip = _chip("Drop", BAD_TEXT, BAD_WASH_CARD)
        faab_html = _esc(f"FAAB {faab}") if move.faab is not None else ""
        for index, player in enumerate(move.adds):
            body_rows.append(_row(add_chip, player, faab_html if index == 0 else ""))
        for player in move.drops:
            body_rows.append(_row(drop_chip, player, ""))
        body_rows.append(
            f'<tr><td colspan="3" style="font-family:{_SANS};font-size:13px;color:{INK2};padding-top:6px;">'
            f'{_esc(team)} · {_esc(kind)}</td></tr>'
        )
        joined = "; ".join(players_add + players_drop)
        text.append(f"  {team} · {kind} · {joined} · FAAB {faab}")

    table = _table("margin-top:12px;") + "".join(body_rows) + "</table>"
    return table, text


def _trades_table(facts: WeeklyFacts, trades: list[WeeklyTrade]) -> tuple[str, list[str], str]:
    label = wm.labeller(facts)
    ago = facts.week - trades[0].week
    when = "this week" if ago <= 0 else ("1 week ago" if ago == 1 else f"{ago} weeks ago")
    heading = f"Latest trade · week {trades[0].week} · {when}"
    rows: list[str] = []
    text = [f"{heading}:"]
    for trade in trades:
        for side in trade.sides:
            items = [_who(p.name, p.pos) for p in side.players]
            items += [f"{pick.season} round {pick.round} pick" for pick in side.picks]
            if side.faab:
                items.append(f"FAAB ${side.faab}")
            row_text = ", ".join(items) or "nothing listed"
            rows.append(
                f'<tr><td style="font-family:{_SANS};font-size:14px;color:{INK};padding:4px 0;">'
                f'<b>{_esc(label(side.roster_id))}</b> receives {_esc(row_text)}</td></tr>'
            )
            text.append(f"  {label(side.roster_id)} receives {row_text}")

    table = _table("margin-top:12px;") + "".join(rows) + "</table>"
    return table, text, heading


def _vchip(letter: str, kind: str) -> str:
    """The letter chip: filled = ahead, solid outline = behind or Even, dashed = estimates,
    dotted = not graded. The letter is text; the style is a second cue."""
    if kind == "ahead":
        style = f"background-color:{EMPH};color:{ON_CHIP};border:2px solid {EMPH};"
    elif kind == "est":
        style = f"color:{INK};border:2px dashed {CUT};"
    elif kind == "none":
        style = f"color:{INK2};border:2px dotted {CUT};"
    else:
        style = f"color:{INK};border:2px solid {CUT};"
    return (
        f'<span style="display:inline-block;{style}font-family:{_DISPLAY};font-size:14px;'
        f'font-weight:bold;line-height:1.3;padding:0 8px;border-radius:999px;">{_esc(letter)}</span>'
    )


def _tag_text(tags: Sequence[str]) -> str:
    return "".join(f" [{tag}]" for tag in tags)


def _tag_html(tags: Sequence[str]) -> str:
    return "".join(
        f' <span style="font-family:{_MONO};font-size:11px;color:{INK2};">[{_esc(tag)}]</span>' for tag in tags
    )


def _card_links(card: wm.TradeCard) -> str:
    link = f"color:{EMPH_TEXT};text-decoration:underline;"
    league_value = f'<a href="{SITE_URL_MARKER}{wm.DOCS_LEAGUE_VALUE}" style="{link}">League Value</a>'
    nflverse = f'<a href="{wm.NFLVERSE_URL}" style="{link}">nflverse</a>'
    text = f"{league_value}, week {card.grade.week} · stats: {nflverse}, CC BY 4.0"
    if card.sleeper_only:
        text += f" · Sleeper data only ({_esc(f'Even is a wider band, +/-{card.band_pct or 10}%')})"
    how = f'<a href="{SITE_URL_MARKER}{wm.DOCS_TRADE_GRADES}" style="{link}">How trade grades work</a>'
    return (
        f'<div style="font-family:{_MONO};font-size:11px;line-height:1.6;color:{INK2};padding-top:10px;">'
        f"{text} · {how}</div>"
    )


def _graded_trade(card: wm.TradeCard) -> tuple[str, list[str], str]:
    """One compact trade-grade card: ``(body html, text lines, card title)``."""
    title = f"Trade · week {card.trade.week} · {card.kind_label}"
    rows: list[str] = []
    text: list[str] = [f"{title}:"]
    if card.mostly_est:
        rows.append(
            f'<div style="font-family:{_SANS};font-size:13px;line-height:1.5;color:{INK};padding:8px 10px;'
            f'margin-top:10px;border:1px dashed {CUT};border-radius:8px;">'
            f"<b>{_esc(wm.MOSTLY_ESTIMATES)}.</b> {_esc(wm.MOSTLY_ESTIMATES_NOTE)}</div>"
        )
        text.append(f"  {wm.MOSTLY_ESTIMATES}. {wm.MOSTLY_ESTIMATES_NOTE}")
    for side in card.sides:
        items_html = ", ".join(
            f"{_esc(_who(item.text, item.pos))}{_tag_html(item.tags)}" for item in side.items
        ) or "nothing listed"
        items_text = ", ".join(f"{_who(item.text, item.pos)}{_tag_text(item.tags)}" for item in side.items)
        block = (
            f'<div style="font-family:{_SANS};font-size:14px;line-height:1.5;color:{INK};">'
            f"<b>{_esc(side.label)}</b> receives {items_html}</div>"
        )
        text.append(f"  {side.label} receives {items_text or 'nothing listed'}")
        if card.graded:
            for verdict in side.verdicts:
                if verdict.est:
                    kind = "est"
                elif verdict.ahead is None:
                    kind = "even"
                else:
                    kind = "ahead" if verdict.ahead else "behind"
                est = _tag_html([wm.EST_TAG]) if verdict.est else ""
                block += (
                    f'<div style="font-family:{_SANS};font-size:13px;color:{INK2};padding-top:6px;">'
                    f"{_esc(verdict.horizon_label)} {_vchip(verdict.letter, kind)} "
                    f'<b style="color:{INK};">{_esc(verdict.word)}</b>{est}</div>'
                )
                text.append(f"    {verdict.horizon_label}: {verdict.text}")
            if side.lineup:
                block += _small(side.lineup, top=4)
                text.append(f"    {side.lineup}")
            if side.graded_without:
                without = f"Graded without {wm.join_labels(side.graded_without)}."
                block += _small(without, top=2)
                text.append(f"    {without}")
        rows.append(f'<div style="padding-top:12px;">{block}</div>')
    if not card.graded:
        reason = f"Not graded. {card.ungraded_reason or ''}".strip()
        rows.append(
            f'<div style="font-family:{_SANS};font-size:13px;color:{INK};padding-top:12px;">'
            f"{_vchip(chr(8211) + ' ' + chr(8211), 'none')} {_esc(reason)}</div>"
        )
        text.append(f"  {reason}")
    if card.picks_note:
        rows.append(_small(wm.PICKS_NOT_COUNTED, top=10))
        text.append(f"  {wm.PICKS_NOT_COUNTED}")
    if card.context_line:
        rows.append(_para(card.context_line, INK, 13, 10))
        text.append(f"  {card.context_line}")
    rows.append(_card_links(card))
    source = wm.source_line(card)
    text.append(f"  {source}")
    text.append(
        f"  League Value: {wm.DOCS_LEAGUE_VALUE} · nflverse: {wm.NFLVERSE_URL} · "
        f"How trade grades work: {wm.DOCS_TRADE_GRADES}"
    )
    return "".join(rows), text, title


def _tcard(title: str, body: str) -> str:
    return (
        f'<tr><td style="padding-bottom:14px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{CARD}" '
        f'style="background-color:{CARD};border:1px solid {LINE};border-radius:12px;border-collapse:separate;">'
        f'<tr><td style="padding:16px 18px;">'
        f'<div style="font-family:{_MONO};font-size:10px;letter-spacing:.12em;text-transform:uppercase;'
        f'color:{INK2};font-weight:bold;">{_esc(title)}</div>{body}</td></tr></table></td></tr>'
    )


def _transactions(facts: WeeklyFacts, blocks: list[str]) -> _Section | None:
    moves = wm.week_moves(facts)
    entries = wm.trade_entries(facts)
    none_line = wm.no_trades_line(facts)
    if not moves and not entries and not facts.transactions.recent_trades:
        return None
    text: list[str] = []
    cards: list[str] = []
    if moves:
        body, lines = _moves_table(facts, moves)
        cards.append(_tcard("This week", body))
        text.extend(lines)
    for trade, card in entries:
        if card is not None:
            body, lines, heading = _graded_trade(card)
        else:
            body, lines, heading = _trades_table(facts, [trade])
        cards.append(_tcard(heading, body))
        text.extend(lines)
    if none_line is not None:
        cards.append(f'<tr><td style="padding-bottom:14px;">{_small(none_line, top=0)}</td></tr>')
        text.append(none_line)

    # Story 6-11: the trailing sentences are replaced by the counts in the subtitle.
    desk = facts.narration.transactions
    counts = (
        f"{desk.this_week_count} {'move' if desk.this_week_count == 1 else 'moves'} · "
        f"{desk.recent_trade_count} {'trade' if desk.recent_trade_count == 1 else 'trades'}"
    )
    text.insert(0, counts)
    prose_html, prose_lines = _prose([])
    _add_prose(text, prose_lines)
    html = _section_header("The transaction desk", "The wire", counts)
    html += _tr(_table() + "".join(cards) + "</table>", "0 28px")
    if prose_html:
        html += _tr(prose_html, "0 28px")
    return _Section("The transaction desk", html, text)


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #


def render_weekly_email(facts: WeeklyFacts, issue: WeeklyIssue, *, generated_at: str) -> EmailParts:
    """Render the weekly Issue as an :class:`EmailParts` ``(html, text)`` pair.

    ``facts`` supplies every number; ``issue`` supplies the narrated prose
    (matched by :func:`~commishdesk.narrate.weekly_template.section_headings_for_has_prior_week`),
    the title, and any stamp the run added (an ``UNVERIFIED`` dateline, a
    Correction section). ``generated_at`` is the only time value; identical
    arguments give byte-identical output.

    Story 5.16: at Week 1 (``facts.period.has_prior_week`` false) the power,
    luck and transaction desk sections are omitted entirely, the standings table
    stands down its playoff picture and uses the "Standings by points" title,
    and the narrated prose is read from the four-section cold-start heading set.
    """
    headings = section_headings_for_has_prior_week(facts.period.has_prior_week)
    cold_start = not facts.period.has_prior_week
    prose = {
        section.heading: list(section.blocks)
        for section in issue.sections
        if section.heading in headings
    }

    def blocks(heading: str) -> list[str]:
        return prose.get(heading, [])

    notices = _notices(issue, headings)
    built: list[tuple[str, _Section | None]] = [
        ("lead", _lead(facts, blocks(heading_for("lead")))),
        ("around_league", _results(facts, blocks(heading_for("around_league")))),
        ("standings", _standings(facts, blocks(heading_for("standings", cold_start=cold_start)))),
        ("power", _power(facts, blocks(heading_for("power"))) if not cold_start else None),
        ("luck", _luck(facts, blocks(heading_for("luck"))) if not cold_start else None),
        ("next_week", _next_week(facts, blocks(heading_for("next_week")))),
        ("transactions", _transactions(facts, blocks(heading_for("transactions"))) if not cold_start else None),
    ]
    listed = [
        section._replace(section_id=section_id) for section_id, section in built if section is not None
    ]
    sections = [*notices, *listed]
    toc_entries = [
        (section.section_id, heading_for(section.section_id, cold_start=cold_start)) for section in listed
    ]

    league = facts.league
    footer_stamp = f"{league.name} · {league.season} · Week {facts.week} · generated {generated_at}"
    footer = _tr(
        f'<div style="border-top:1px solid {LINE};padding-top:12px;font-family:{_MONO};'
        f'font-size:11px;line-height:1.5;color:{INK2};">'
        "The prose is the narrator&rsquo;s.<br>Also as plain text."
        f'<div style="color:{INK2};padding-top:6px;">{_esc(footer_stamp)}</div>'
        f'<div style="color:{INK2};padding-top:6px;">{ACCURACY_LINE} '
        f'<a href="{SITE_URL_MARKER}{DOCS_INDEX}" style="color:{EMPH_TEXT};text-decoration:underline;">'
        f"{ACCURACY_LINK_TEXT}</a></div></div>",
        "24px 28px 30px 28px",
    )

    lead = wm.choose_lead(facts)
    preheader = lead.hook if lead is not None and lead.hook else _week_line(facts)

    rows = (
        _masthead(facts)
        + TOP_LINKS_MARKER
        + _tiles(facts)
        + _toc(toc_entries)
        + "".join(section.html for section in sections)
        + footer
    )
    rows = _dedupe_declarations(rows)
    rows, class_css = _hoist_styles(rows)
    html_doc = _document(
        _esc(issue.title),
        _esc(preheader),
        rows,
        body_bg=PAPER,
        sheet_bg=PAPER,
        width=_WIDTH,
        style_block=_build_style_block(class_css),
        container_extra="border-radius:14px;table-layout:fixed;",
    )

    parts = [f"{league.name}\n{_week_line(facts)}\ngenerated {generated_at}"]
    if toc_entries:
        toc_lines = [f"{heading}: {ISSUE_URL_MARKER}#{section_id}" for section_id, heading in toc_entries]
        parts.append("\n".join(["IN THIS ISSUE", *toc_lines]))
    for section in sections:
        parts.append("\n".join([section.label.upper(), *section.text]))
    parts.append("The prose is the narrator's.")
    parts.append(ACCURACY_LINE)
    return EmailParts(html_doc, _plain("\n\n".join(parts) + "\n"))
