"""Story 9B.6c — the weekly Issue and email on the 9B.1 gate-1 design system.

The app owns the role set (``web/src/styles/tokens.css``); the engine is public and the app consumes
it by tag, so the shared values are pinned here instead of read from a shared file. A change on either
side has to change :data:`SHARED` on purpose.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from commishdesk.facts.schema import WeeklyFacts
from commishdesk.narrate.weekly_template import render_weekly_issue
from commishdesk.render import render_weekly_email
from commishdesk.render import style as style_mod
from commishdesk.render import weekly_email as we
from commishdesk.render.weekly_web import render_weekly_web
from tests.conftest import REPO_ROOT
from tests.test_render_weekly_web import _contrast, _over

FACTS_DIR = REPO_ROOT / "tests" / "fixtures" / "facts"
_STAMP = "2026-09-07T00:00:00Z"
_THEMES = {"light": style_mod.WEEKLY_LIGHT_TOKENS, "dark": style_mod.WEEKLY_DARK_TOKENS}

#: engine role -> (app token, light value, dark value), copied from the app's ``tokens.css``.
#: The names cross over: engine ``--good`` / ``--bad`` are the app's ``*-fill`` and engine
#: ``*-text`` the app's ``--good`` / ``--bad``. Engine ``--good-fill`` (a fill that carries text) is
#: engine-only and is NOT the app's ``--good-fill``.
SHARED: dict[str, tuple[str, str, str]] = {
    "--paper": ("--bg", "#FAFAFA", "#141527"),
    "--paper-2": ("--surface-2", "#F1F1F4", "#191A30"),
    "--card": ("--surface", "#FFFFFF", "#1D1F38"),
    "--ink": ("--ink", "#1F2140", "#F0EEF8"),
    "--ink-2": ("--ink-2", "#5A5D7A", "#B2B4CE"),
    "--ink-3": ("--ink-3", "#9A9CB2", "#7F819F"),
    "--line": ("--line", "#E6E6EB", "#2C2E4C"),
    "--control": ("--control", "#7478A6", "#7C81B8"),
    "--emph": ("--emph", "#4C5BD4", "#8C98FF"),
    "--on-emph": ("--on-emph", "#FFFFFF", "#141527"),
    "--good": ("--good-fill", "#1E9E6A", "#4CC38D"),
    "--good-text": ("--good", "#157F55", "#4CC38D"),
    "--bad": ("--bad-fill", "#E5484D", "#FF7A7F"),
    "--bad-text": ("--bad", "#B5333A", "#FF7A7F"),
    "--notable": ("--notable", "#F2B632", "#F5C65A"),
    "--good-wash": ("--good-wash", "#157F551A", "#4CC38D1F"),
    "--bad-wash": ("--bad-wash", "#B5333A14", "#FF7A7F1A"),
    "--emph-wash": ("--emph-wash", "#4C5BD41A", "#8C98FF24"),
    "--notable-wash": ("--notable-wash", "#F2B63226", "#F5C65A24"),
    "--mast": ("--mast", "#1F2140", "#0E0F1E"),
    "--on-mast": ("--on-mast", "#F0EEF8", "#F0EEF8"),
}

#: Shared roles that keep an engine value because the app's fails an AA test:
#: (theme, engine role) -> (engine value, the text role that fails on the app's wash).
EXCEPTIONS: dict[tuple[str, str], tuple[str, str]] = {
    ("light", "--good-wash"): ("#1E9E6A16", "--good-text"),
}

#: The retired warm-paper palette and the old light bad text.
OLD_VALUES = ("#FBF7EF", "#F4EEE0", "#ECE4D4", "#F0EADB", "#C93338")


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("role", sorted(SHARED))
def test_shared_roles_equal_the_app_tokens(theme: str, role: str) -> None:
    app_token, light, dark = SHARED[role]
    expected = light if theme == "light" else dark
    if (theme, role) in EXCEPTIONS:
        expected = EXCEPTIONS[(theme, role)][0]
    assert _THEMES[theme][role] == expected, f"{theme} {role} drifted from the app's {app_token}"


@pytest.mark.parametrize(("theme", "role"), sorted(EXCEPTIONS))
def test_each_exception_is_still_needed(theme: str, role: str) -> None:
    """The app's value really does fail AA; once it passes, drop the exception."""
    tokens = _THEMES[theme]
    app_value = SHARED[role][1 if theme == "light" else 2]
    engine_value, text_role = EXCEPTIONS[(theme, role)]
    assert _contrast(tokens[text_role], _over(app_value, tokens["--card"])) < 4.5
    assert _contrast(tokens[text_role], _over(engine_value, tokens["--card"])) >= 4.5


def test_the_light_bar_track_is_surface_2() -> None:
    assert style_mod.WEEKLY_LIGHT_TOKENS["--hi"] == SHARED["--paper-2"][1]


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("surface", ["--card", "--paper"])
def test_control_borders_reach_three_to_one(theme: str, surface: str) -> None:
    assert _contrast(_THEMES[theme]["--control"], _THEMES[theme][surface]) >= 3.0


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_masthead_text_is_aa(theme: str) -> None:
    assert _contrast(_THEMES[theme]["--on-mast"], _THEMES[theme]["--mast"]) >= 4.5


def test_the_disabled_trade_button_takes_the_quiet_line_border() -> None:
    """As the app's disabled secondary button does: only live controls take ``--control``."""
    assert "border: 1px solid var(--line);" in _body_of(".tg-btn")


# --------------------------------------------------------------------------- #
# Rendered output
# --------------------------------------------------------------------------- #


def _facts(name: str) -> WeeklyFacts:
    raw: dict[str, Any] = json.loads((FACTS_DIR / f"expected-weekly-facts-{name}.json").read_text(encoding="utf-8"))
    return WeeklyFacts.model_validate(raw)


@pytest.mark.parametrize("name", ["week01", "week10", "week10-published"])
def test_no_old_palette_value_reaches_the_web_page_or_the_email(name: str) -> None:
    facts = _facts(name)
    issue = render_weekly_issue(facts.narration)
    page = render_weekly_web(facts, issue, output_id="x", generated_at=_STAMP)
    email = render_weekly_email(facts, issue, generated_at=_STAMP)
    for surface, text in (("web", page), ("email", email.html)):
        for old in OLD_VALUES:
            assert old.lower() not in text.lower(), (surface, old)


# --------------------------------------------------------------------------- #
# The email derives from the same tokens
# --------------------------------------------------------------------------- #


def test_the_email_masthead_comes_from_the_tokens_in_both_schemes() -> None:
    light, dark = style_mod.WEEKLY_LIGHT_TOKENS, style_mod.WEEKLY_DARK_TOKENS
    assert (we.MAST, we.ON_MAST) == (light["--mast"], light["--on-mast"])
    assert (we.D_MAST, we.D_ON_MAST) == (dark["--mast"], dark["--on-mast"])


@pytest.mark.parametrize("prefix", ["", "D_"])
@pytest.mark.parametrize("role", ["emph", "good", "bad", "notable"])
@pytest.mark.parametrize("surface", ["card", "paper"])
def test_email_washes_are_the_wash_tokens_made_opaque(prefix: str, role: str, surface: str) -> None:
    tokens = _THEMES["dark" if prefix else "light"]
    value = getattr(we, f"{prefix}{role.upper()}_WASH_{surface.upper()}")
    assert value == _over(tokens[f"--{role}-wash"], tokens[f"--{surface}"])


_DARK_PAIRS = {
    "text": (
        "INK", "INK2", "EMPH_TEXT", "GOOD_TEXT", "GOOD_LAB", "BAD_TEXT", "BAD_LAB", "ON_MAST", "MAST_SUB",
    ),
    "background": (
        "PAPER", "CARD", "MAST", "EMPH", "GOOD", "BAD", "NOTABLE", "BAR", "BARLO", "TRACK",
        "EMPH_WASH_CARD", "GOOD_WASH_CARD", "BAD_WASH_CARD", "NOTABLE_WASH_CARD", "EMPH_WASH_PAPER",
        "GOOD_WASH_PAPER", "BAD_WASH_PAPER", "NOTABLE_WASH_PAPER", "MONO_BG", "WIN_TINT",
    ),
    "border": ("LINE", "CUT", "EMPH", "GOOD", "BAD", "NOTABLE"),
}  # fmt: skip


@pytest.mark.parametrize("kind", sorted(_DARK_PAIRS))
def test_the_dark_map_is_unambiguous(kind: str) -> None:
    """The maps are keyed by light hex, so two roles sharing a light value would silently keep only one
    dark value: roles that share a light value must share the dark one."""
    seen: dict[str, tuple[str, str]] = {}
    for name in _DARK_PAIRS[kind]:
        light, dark = getattr(we, name), getattr(we, f"D_{name}")
        first = seen.setdefault(light, (name, dark))
        assert first[1] == dark, (kind, name, first[0], light)
    if kind == "text":  # ON_CHIP has no ``D_`` twin: it maps to the dark paper ink
        assert we.ON_CHIP not in seen
        seen[we.ON_CHIP] = ("ON_CHIP", we.D_PAPER)
    built = getattr(we, f"_{kind}_map")()
    # both directions: a role added to a map but not listed here is never checked for a collision
    assert set(seen) == set(built)


# --------------------------------------------------------------------------- #
# The stylesheet: type, tracking, radius, shadow, focus, controls, narrow odds
# --------------------------------------------------------------------------- #

#: The app's ``--fs-*`` scale in px (rem at a 16px root).
_SCALE = {
    11, 11.5, 12, 12.5, 13, 14.5, 15, 16, 17, 18, 19, 20, 22, 24, 26, 32, 34, 38, 40, 50, 52, 56, 84,
}  # fmt: skip


def _css() -> str:
    """The weekly rules (history included) without the embedded faces, comments removed."""
    css = style_mod.build_weekly_style(history=True)[len(style_mod.weekly_font_faces()) :]
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _rules() -> list[tuple[str, str]]:
    """``(selector, body)`` for every innermost rule."""
    return [(sel.strip(), body.strip()) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", _css())]


def _body_of(selector: str) -> str:
    return " ".join(body for sel, body in _rules() if sel == selector)


def _is_svg_text(selector: str) -> bool:
    """SVG chart text is sized in each chart's own coordinate space, off the page scale."""
    return selector.startswith("svg ") or "bump-endlabel" in selector or ".bump-rank" in selector


def test_every_font_size_is_on_the_app_type_scale() -> None:
    checked = 0
    for selector, body in _rules():
        if _is_svg_text(selector):
            continue
        for value in re.findall(r"(?:font-size|font):\s*([^;]+)", body):
            if selector == ".nameplate":
                assert value == "clamp(38px, 7vw, 64px)"
                continue
            for size in re.findall(r"(\d+(?:\.\d+)?)px", value):
                assert float(size) in _SCALE, (selector, value)
                checked += 1
    assert checked > 60


def test_letter_spacing_is_the_label_or_chip_token_apart_from_tight_display_type() -> None:
    chips = {".chip", ".oor", ".po-pill"}
    for selector, body in _rules():
        for value in re.findall(r"letter-spacing:\s*([^;]+)", body):
            if value.startswith("-") or value == "0":
                continue
            assert value == (".06em" if selector in chips else ".08em"), (selector, value)


def test_radii_are_on_the_scale_cards_16_and_no_card_has_a_shadow() -> None:
    for selector, body in _rules():
        for value in re.findall(r"border-radius:\s*([^;]+)", body):
            assert value in {"4px", "8px", "12px", "16px", "999px", "50%"}, (selector, value)
    for selector in (".card", ".keynum", ".award", ".game", ".nw", ".notice"):
        assert "border-radius: 16px;" in _body_of(selector), selector
    for selector in (".tile", ".bump-detail", ".bump-callout", ".hit", ".side.win"):
        assert "border-radius: 12px;" in _body_of(selector), selector
    css = _css()
    assert "--shadow" not in css and "box-shadow" not in _body_of(".card")
    # the one box-shadow left is the active chart-legend button's state ring
    assert [sel for sel, body in _rules() if "box-shadow" in body] == [".hit.is-active"]


def test_every_focus_ring_is_two_px_emph_offset_two() -> None:
    rings = [(sel, body) for sel, body in _rules() if "outline" in body]
    assert rings
    for selector, body in rings:
        assert "outline: 2px solid var(--emph);" in body and "outline-offset: 2px;" in body, selector


@pytest.mark.parametrize("selector", [".toc a", ".detail-all", ".toggle-btn", ".hit"])
def test_interactive_control_borders_use_the_control_token(selector: str) -> None:
    assert "border: 1px solid var(--control);" in _body_of(selector)


def test_narrow_odds_rows_drop_the_bar_and_keep_rank_name_and_percent_on_one_row() -> None:
    narrow = _css().split("@media (max-width: 560px)", 1)[1]
    # the bye / division line sits tight under its own name (no row gap), apart from the next team
    assert ".po-row { grid-template-columns: 20px minmax(0, 1fr) auto; gap: 0 8px; padding: 6px 0; }" in narrow
    assert ".po-row .mg, .po-row .po-bar { display: none; }" in narrow
    assert ".po-main { grid-template-columns: auto; justify-content: end; justify-items: end; }" in narrow
    assert ".po-pill { justify-self: end; }" in narrow
    hidden = {
        part.strip()
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", narrow)
        if "display: none" in body
        for part in selectors.split(",")
    }
    essential = (".rk", ".tn", ".po-main", ".po-pct", ".po-pill")
    assert not [part for part in hidden if part.endswith(essential)]
    # a long team name wraps inside its own column instead of widening the page
    assert "overflow-wrap: anywhere;" in _body_of(".po-row .tn")


def test_the_clinched_pill_inverts_in_the_email_dark_scheme() -> None:
    pill = f"background-color:{we.INK};color:{we.ON_MAST};border:2px solid {we.INK}"
    dark = we._dark_overrides()
    override = (
        f'[style*="{pill}"]{{background-color:{we.D_INK}!important;'
        f"color:{we.D_PAPER}!important;border-color:{we.D_INK}!important;}}"
    )
    # after the generic masthead fill rule, which matches the same light hex
    assert dark.index(override) > dark.index(f'[style*="background-color:{we.MAST}"]')
    assert _contrast(we.D_PAPER, we.D_INK) >= 4.5


def test_history_rules_stay_out_of_a_page_with_no_history() -> None:
    assert ".game-hist" not in style_mod.build_weekly_style()
    assert ".game-hist" in style_mod.build_weekly_style(history=True)
