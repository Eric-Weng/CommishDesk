"""Story 4.1 — the shared visual system: palette, type stacks, number/label
formatters, and the ``<style>`` builder (AR-14 / AD-16).

One source of truth for every render surface. :mod:`commishdesk.render.web`
imports it for the self-contained web page; a future
``commishdesk.render.charts_static`` (Story 4.2) imports the same palette +
formatters for the static-PNG helper — no import cycle, no shared mutable state.

Story 5.14a adds the weekly Issue's separate token set and
:func:`build_weekly_style`, which inlines the embedded WOFF2 faces shipped in
``render/fonts/`` (read through :mod:`importlib.resources`). Story 5B.3 adds
the power-rank bump chart rules (grid, model / published strokes, hover + pin
hit-list, responsive stacking) to the weekly stylesheet. Story 5B.4 adds the
luck row's focus / tap preview and grow-from-zero bars, and the standings
actual-vs-all-play toggle with its cross-fading record, bar and legend values.
Story 5B.5 adds the expandable matchup and next-week cards: an in-card
CSS-revealed detail panel (a pinned card holds it open; a bare card only
reveals it while hovered), with the same reduced-motion zeroing applying to
its states.

Story 6.0c (AD-40) moves every motion and script-gated rule — the keyframes,
the ``html.js-reveal`` rules, the luck row's control styling and the
reduced-motion block — out of the weekly stylesheet into the app-supplied
:class:`~commishdesk.render.enhancer.WebEnhancer`. What stays here is the
complete static page: the bump chart's team buttons and hover detail panel are
hidden and its layout is one column until an enhancer reveals them.

Story 8.16b adds the team identity palette (:data:`TEAM_PALETTE_LIGHT` /
:data:`TEAM_PALETTE_DARK`, 16 colors each, contrast-tested), circular avatars with a real
border ring, the lead / results / next-week / power / luck layout of the redesign, and
the in-flow (never overlaid) card details.

Standard library only, credential-free. Numerals only: ``render`` emits digits in
data contexts, so this module carries **no** copy of
``commishdesk.facts.leads._spell`` (spec 4.1 boundary).
"""

from __future__ import annotations

import base64
import functools
from importlib import resources

__all__ = [
    "FONT_MONO",
    "FONT_SANS",
    "FONT_SERIF",
    "LIGHT_HEX",
    "POSITIONS",
    "POSITION_VAR",
    "REACH_HEX",
    "TEAM_PALETTE_DARK",
    "TEAM_PALETTE_LIGHT",
    "VALUE_HEX",
    "WEEKLY_DARK_TOKENS",
    "WEEKLY_FONT_BODY",
    "WEEKLY_FONT_DISPLAY",
    "WEEKLY_FONT_FILES",
    "WEEKLY_LIGHT_TOKENS",
    "build_style",
    "build_weekly_style",
    "weekly_font_faces",
    "fmt_signed",
    "ordinal",
    "pct",
    "position_label",
    "position_plural",
]

#: The real minus sign (U+2212), never the hyphen-minus, for signed numerals.
_MINUS = "−"

# System-font fallback stacks. 4.1 ships these instead of ~6 bundled woff2 faces
# (~500 KB per Issue); bundling the real families in ``render/assets/`` is a
# ``deferred-work.md`` follow-up. Order mirrors the reference stylesheet.
FONT_SANS = '"Archivo", "Helvetica Neue", Arial, system-ui, sans-serif'
FONT_SERIF = '"Newsreader", Georgia, "Times New Roman", serif'
FONT_MONO = '"IBM Plex Mono", ui-monospace, "SFMono-Regular", Menlo, monospace'

#: The four skill positions the draft recap charts, in board order.
POSITIONS = ("QB", "RB", "WR", "TE")

#: Position -> the CSS custom property carrying its hue (light + dark defined in
#: :func:`build_style`). Deliberately not red/green — those encode reach/value.
POSITION_VAR = {
    "QB": "var(--pos-qb)",
    "RB": "var(--pos-rb)",
    "WR": "var(--pos-wr)",
    "TE": "var(--pos-te)",
}

_POSITION_PLURAL = {
    "QB": "quarterbacks",
    "RB": "running backs",
    "WR": "wide receivers",
    "TE": "tight ends",
    "K": "kickers",
    "DEF": "defenses",
    "DST": "defenses",
}

_ORDINAL_ONES = {1: "st", 2: "nd", 3: "rd"}


# --------------------------------------------------------------------------- #
# Formatters — numerals + position labels only
# --------------------------------------------------------------------------- #


def fmt_signed(n: int) -> str:
    """A signed integer with an explicit sign and a real minus (U+2212):
    ``fmt_signed(36) == "+36"``, ``fmt_signed(-57) == "−57"``,
    ``fmt_signed(0) == "0"``."""
    if n > 0:
        return f"+{n}"
    if n < 0:
        return f"{_MINUS}{-n}"
    return "0"


def ordinal(n: int) -> str:
    """``1 -> "1st"``, ``2 -> "2nd"``, ``3 -> "3rd"``, ``11 -> "11th"``,
    ``23 -> "23rd"``."""
    n = int(n)
    if 10 <= abs(n) % 100 <= 20:
        suffix = "th"
    else:
        suffix = _ORDINAL_ONES.get(abs(n) % 10, "th")
    return f"{n}{suffix}"


def pct(part: float, whole: float) -> str:
    """``part`` as a whole-number percentage of ``whole`` (``pct(3, 4) == "75%"``);
    ``"0%"`` when ``whole`` is falsy."""
    if not whole:
        return "0%"
    return f"{round(100 * part / whole)}%"


def position_label(position: str | None) -> str:
    """The bare position code, upper-cased; ``None`` and the ``"UNK"`` sentinel
    render as an em dash (never shown raw)."""
    if not position or position.upper() == "UNK":
        return "—"
    return position.upper()


def position_plural(position: str | None) -> str:
    """``"QB" -> "quarterbacks"``; an unknown / missing position -> ``"picks"``."""
    if not position or position.upper() == "UNK":
        return "picks"
    key = position.upper()
    return _POSITION_PLURAL.get(key, f"{key.lower()}s")


# --------------------------------------------------------------------------- #
# Palette — light on bare :root, dark echoed into the media query AND the
# [data-theme="dark"] block (mirrors the reference stylesheet's three-way
# structure verbatim in spirit).
# --------------------------------------------------------------------------- #

_LIGHT_TOKENS: dict[str, str] = {
    "--paper": "#ECEEE9",
    "--paper-2": "#E3E5DE",
    "--ink": "#1E2A31",
    "--ink-2": "#46524E",
    "--ink-3": "#6C766F",
    "--line": "#CDCFC5",
    "--rule": "#1E2A31",
    "--card": "#F3F4EF",
    "--reach": "#B23A2B",
    "--value": "#2E6A48",
    "--reach-wash": "#b23a2b1f",
    "--value-wash": "#2e6a481f",
    "--pos-qb": "#4A7BA6",
    "--pos-rb": "#C58A3D",
    "--pos-wr": "#7A5EA8",
    "--pos-te": "#9A8A6B",
    "--shadow": "0 1px 0 #ffffff inset, 0 1px 2px #1e2a3114",
}

_DARK_TOKENS: dict[str, str] = {
    "--paper": "#14181A",
    "--paper-2": "#191E20",
    "--ink": "#E7E9E3",
    "--ink-2": "#AEB6B0",
    "--ink-3": "#808A83",
    "--line": "#2B3133",
    "--rule": "#6E7A73",
    "--card": "#1B2123",
    "--reach": "#E0664F",
    "--value": "#5BA97C",
    "--reach-wash": "#e0664f24",
    "--value-wash": "#5ba97c24",
    "--pos-qb": "#7BA6C8",
    "--pos-rb": "#D6A662",
    "--pos-wr": "#A78FCE",
    "--pos-te": "#BCAD8C",
    "--shadow": "0 1px 0 #ffffff0a inset, 0 1px 2px #00000040",
}


#: The **light-theme** palette as literal hex, keyed without the ``--`` prefix
#: (``LIGHT_HEX["ink-2"]``). Email cannot use ``var(--*)`` — every colour has to be
#: an inline literal — so the email render reads its palette from here rather than
#: re-typing the values. One source of truth with :data:`_LIGHT_TOKENS`.
LIGHT_HEX: dict[str, str] = {
    name.removeprefix("--"): value for name, value in _LIGHT_TOKENS.items()
}

#: Reach (red) and value (green) as literal hex, for the email verdict chips /
#: bars where ``var(--reach)`` / ``var(--value)`` cannot resolve.
REACH_HEX: str = _LIGHT_TOKENS["--reach"]
VALUE_HEX: str = _LIGHT_TOKENS["--value"]


def _emit_tokens(tokens: dict[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{name}: {value};" for name, value in tokens.items())


_BASE_CSS = f"""
*, *::before, *::after {{ box-sizing: border-box; }}
html {{ -webkit-text-size-adjust: 100%; }}
html, body {{ max-width: 100%; overflow-x: hidden; }}
body {{
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: {FONT_SERIF};
  font-size: 18px;
  line-height: 1.6;
  text-rendering: optimizeLegibility;
  -webkit-font-smoothing: antialiased;
}}

.paper {{
  max-width: 820px;
  margin: 0 auto;
  padding: clamp(20px, 4vw, 56px) clamp(16px, 5vw, 56px) 72px;
  background: var(--paper);
  overflow-x: hidden;
}}

a {{ color: inherit; }}

.masthead {{ text-align: center; padding-top: 4px; }}
.masthead .kicker {{
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .24em;
  text-transform: uppercase;
  color: var(--ink-3);
  margin: 0 0 12px;
}}
.nameplate {{
  font-family: {FONT_SANS};
  font-weight: 800;
  font-size: clamp(30px, 8vw, 60px);
  line-height: .98;
  letter-spacing: -0.02em;
  text-transform: uppercase;
  margin: 0;
  text-wrap: balance;
}}
.dateline {{
  margin: 16px 0 0;
  font-family: {FONT_MONO};
  font-size: 11.5px;
  letter-spacing: .06em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.rule-heavy {{ border: 0; border-top: 3px solid var(--rule); margin: 20px 0 0; }}
.rule-hair {{ border: 0; border-top: 1px solid var(--line); margin: 3px 0 0; }}

.ataglance {{
  list-style: none;
  margin: 16px 0 0;
  padding: 0;
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 6px 10px;
  font-family: {FONT_MONO};
  font-size: 11.5px;
  letter-spacing: .03em;
  color: var(--ink-2);
}}
.ataglance li {{
  padding: 4px 10px;
  background: var(--card);
  border: 1px solid var(--line);
  border-radius: 3px;
  white-space: nowrap;
}}

section {{ margin-top: 44px; }}
h2 {{
  font-family: {FONT_SANS};
  font-weight: 700;
  font-size: clamp(22px, 5vw, 30px);
  line-height: 1.1;
  letter-spacing: -0.015em;
  margin: 0 0 14px;
  text-wrap: balance;
}}
p {{ margin: 0 0 16px; max-width: 66ch; overflow-wrap: break-word; }}
p:last-child {{ margin-bottom: 0; }}
.prose p:first-of-type {{ margin-top: 0; }}

figure.figure {{
  margin: 40px 0 0;
  padding: 18px;
  background: var(--card);
  border: 1px solid var(--line);
  border-top: 3px solid var(--rule);
  box-shadow: var(--shadow);
}}
.fig-title {{
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .2em;
  text-transform: uppercase;
  color: var(--ink-3);
  margin: 0 0 6px;
}}
.fig-note {{
  font-size: 14.5px;
  line-height: 1.5;
  color: var(--ink-2);
  margin: 0 0 14px;
  max-width: 62ch;
}}
.figwrap {{
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
  padding-bottom: 4px;
}}
.figwrap svg {{ display: block; height: auto; }}

svg .svg-col {{ font-family: {FONT_MONO}; font-size: 10px; fill: var(--ink-3); text-anchor: middle; }}
svg .svg-round {{ font-family: {FONT_MONO}; font-size: 10px; fill: var(--ink-3); }}
svg .svg-name {{ font-family: {FONT_SANS}; font-weight: 700; font-size: 13px; fill: var(--ink); }}
svg .svg-meta {{ font-family: {FONT_MONO}; font-size: 10px; fill: var(--ink-3); }}
svg .svg-barname {{ font-family: {FONT_SANS}; font-weight: 600; font-size: 12px; fill: var(--ink); text-anchor: end; }}
svg .svg-barnum {{ font-family: {FONT_MONO}; font-size: 12px; fill: var(--ink-2); }}
svg .svg-tlpos {{ font-family: {FONT_SANS}; font-weight: 800; font-size: 12px; fill: var(--ink-2); }}
svg .svg-tlnote {{ font-family: {FONT_MONO}; font-size: 10px; fill: var(--ink-3); }}

.chart-legend {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin: 12px 0 0;
  font-family: {FONT_MONO};
  font-size: 10.5px;
  letter-spacing: .04em;
  text-transform: uppercase;
  color: var(--ink-3);
}}
.chart-legend span {{ display: inline-flex; align-items: center; gap: 6px; }}
.chart-legend i {{ width: 12px; height: 8px; border-radius: 2px; display: inline-block; }}
.chart-legend .sw-qb {{ background: var(--pos-qb); }}
.chart-legend .sw-rb {{ background: var(--pos-rb); }}
.chart-legend .sw-wr {{ background: var(--pos-wr); }}
.chart-legend .sw-te {{ background: var(--pos-te); }}
.chart-legend .sw-fair {{ background: var(--ink-3); }}
.chart-legend .sw-value {{ background: var(--value); }}
.chart-legend .sw-reach {{ background: var(--reach); }}

footer {{
  margin-top: 56px;
  padding-top: 18px;
  border-top: 1px solid var(--line);
  font-family: {FONT_MONO};
  font-size: 11px;
  line-height: 1.7;
  color: var(--ink-3);
}}
footer .prov {{ max-width: 64ch; margin: 0 0 8px; }}
footer .stamp {{ margin: 0; color: var(--ink-2); }}

@media (max-width: 520px) {{
  body {{ font-size: 17px; }}
  .paper {{ padding-left: 14px; padding-right: 14px; }}
}}
""".strip()


def _themed_tokens(light: dict[str, str], dark: dict[str, str]) -> str:
    """The three-block light / dark token pattern every stylesheet here shares:
    light on bare ``:root``, dark inside ``@media (prefers-color-scheme: dark)``
    (unless ``[data-theme="light"]`` pins light), and dark again on
    ``:root[data-theme="dark"]``."""
    return "\n".join(
        [
            ":root {",
            "  color-scheme: light dark;",
            _emit_tokens(light),
            "}",
            "@media (prefers-color-scheme: dark) {",
            '  :root:not([data-theme="light"]) {',
            _emit_tokens(dark, indent="    "),
            "  }",
            "}",
            ':root[data-theme="dark"] {',
            _emit_tokens(dark),
            "}",
        ]
    )


def build_style() -> str:
    """The full inline stylesheet (CSS text, no ``<style>`` tags) shared by every
    render surface — light on bare ``:root``, an
    ``@media (prefers-color-scheme: dark)`` block, and a ``[data-theme="dark"]``
    block, with ``[data-theme="light"]`` winning back by never being overridden."""
    return "\n".join([_themed_tokens(_LIGHT_TOKENS, _DARK_TOKENS), _BASE_CSS])


# --------------------------------------------------------------------------- #
# Story 5.14a — the weekly Issue's theme (values only) and its embedded type.
# A separate token set: the draft-recap tokens above are untouched.
# --------------------------------------------------------------------------- #

#: Display / body stacks for the weekly page. The named family is the embedded
#: WOFF2 face (:func:`weekly_font_faces`); system fallbacks follow.
WEEKLY_FONT_DISPLAY = '"Bricolage Grotesque", "Helvetica Neue", Arial, system-ui, sans-serif'
WEEKLY_FONT_BODY = '"DM Sans", "Helvetica Neue", Arial, system-ui, sans-serif'

#: The weekly Issue, light (Story 9B.6c). Shared roles take the values of the app's
#: ``web/src/styles/tokens.css`` (9B.1 gate 1); ``tests/test_issue_tokens.py`` pins the
#: mapping and lists the exceptions. ``--good-text`` / ``--bad-text`` are the WCAG-AA
#: text colours (``--good`` ``#1E9E6A`` and ``--bad`` ``#E5484D`` are 3.41 and 3.91 on
#: card, so they stay as fills and bars only). ``--good-fill`` is the status fill that
#: carries text (a stat tile, a solid chip); ``--control`` borders interactive controls;
#: ``--mast`` / ``--on-mast`` are the email masthead (the web masthead stays light).
WEEKLY_LIGHT_TOKENS: dict[str, str] = {
    "--paper": "#FAFAFA",
    "--paper-2": "#F1F1F4",
    "--card": "#FFFFFF",
    "--ink": "#1F2140",
    "--ink-2": "#5A5D7A",
    "--ink-3": "#9A9CB2",
    "--line": "#E6E6EB",
    "--rule": "#1F2140",
    "--control": "#7478A6",
    "--emph": "#4C5BD4",
    "--on-emph": "#FFFFFF",
    "--emph-wash": "#4C5BD41A",
    "--good": "#1E9E6A",
    "--good-text": "#157F55",
    "--good-fill": "#157F55",
    "--on-good": "#FFFFFF",
    "--good-wash": "#1E9E6A16",  # named exception: the app's #157F551A leaves --good-text below AA
    "--bad": "#E5484D",
    "--bad-text": "#B5333A",
    "--bad-wash": "#B5333A14",
    "--notable": "#F2B632",
    "--on-notable": "#1F2140",
    "--notable-wash": "#F2B63226",
    "--bar": "#4C5BD4",
    "--barlo": "#C9CBE0",
    "--cut": "#5A5D7A",
    "--hi": "#F1F1F4",
    "--d1": "#3F6FD8",
    "--d2": "#8E52D0",
    "--d3": "#A08558",
    "--mono-bg": "#5a5d7a1c",
    "--mono-fg": "#5A5D7A",
    "--win-tint": "#F4EFFC",
    "--mast": "#1F2140",
    "--on-mast": "#F0EEF8",
}

#: The weekly Issue, dark (the ``prefers-color-scheme`` variant). Shared roles take the
#: app's dark values; the rest are the Power / Transactions boards' dark tokens.
WEEKLY_DARK_TOKENS: dict[str, str] = {
    "--paper": "#141527",
    "--paper-2": "#191A30",
    "--card": "#1D1F38",
    "--ink": "#F0EEF8",
    "--ink-2": "#B2B4CE",
    "--ink-3": "#7F819F",
    "--line": "#2C2E4C",
    "--rule": "#B2B4CE",
    "--control": "#7C81B8",
    "--emph": "#8C98FF",
    "--on-emph": "#141527",
    "--emph-wash": "#8C98FF24",
    "--good": "#4CC38D",
    "--good-text": "#4CC38D",
    "--good-fill": "#4CC38D",
    "--on-good": "#141527",
    "--good-wash": "#4CC38D1F",
    "--bad": "#FF7A7F",
    "--bad-text": "#FF7A7F",
    "--bad-wash": "#FF7A7F1A",
    "--notable": "#F5C65A",
    "--on-notable": "#141527",
    "--notable-wash": "#F5C65A24",
    "--bar": "#8C98FF",
    "--barlo": "#3D4066",
    "--cut": "#B2B4CE",
    "--hi": "#24264A",
    "--d1": "#7C9BEA",
    "--d2": "#B98CE8",
    "--d3": "#C2A97A",
    "--mono-bg": "#b2b4ce24",
    "--mono-fg": "#B2B4CE",
    "--win-tint": "#26284A",
    "--mast": "#0E0F1E",
    "--on-mast": "#F0EEF8",
}

#: Story 8.16b -- the team identity palette: 16 solid colors (the twelve approved
#: in the redesign brief, in order, then four more, none of them gold: gold is
#: the Game of the week border). Each is a thin accent (an underline, a chart
#: line, an avatar ring), never a fill behind text, and never the only cue: the
#: name and the monogram are printed. Light values meet 4.5:1 on the card;
#: the dark values are the same hues lifted to 4.5:1 on the dark card (a test
#: pins both). Teams 17 to 32 reuse the colors with the dotted second style.
TEAM_PALETTE_LIGHT: tuple[str, ...] = (
    "#C2410C",  # 0  orange (Bobcats)
    "#1D4ED8",  # 1  blue (Terriers)
    "#0E7490",  # 2  cyan (Seagulls)
    "#15803D",  # 3  green (Herons)
    "#7C3AED",  # 4  violet (Otters)
    "#B91C1C",  # 5  red (Hail Mary)
    "#52525B",  # 6  grey (Neutral Zone)
    "#4D7C0F",  # 7  olive (Mallards)
    "#A16207",  # 8  amber-brown (Turtles)
    "#A21CAF",  # 9  magenta (Roadrunners)
    "#1E3A8A",  # 10 navy (Stags)
    "#BE185D",  # 11 pink (Magpies)
    "#0F766E",  # 12 teal
    "#4F46E5",  # 13 indigo
    "#7C4A21",  # 14 brown
    "#BE123C",  # 15 crimson
)
TEAM_PALETTE_DARK: tuple[str, ...] = (
    "#D16F46",
    "#6587E4",
    "#4895AB",
    "#489C68",
    "#A171F2",
    "#D26E6E",
    "#89898F",
    "#71963F",
    "#B48139",
    "#C269CA",
    "#7889B9",
    "#D46794",
    "#499791",
    "#847EED",
    "#A68468",
    "#D56782",
)
WEEKLY_LIGHT_TOKENS.update({f"--tm{n}": hex_ for n, hex_ in enumerate(TEAM_PALETTE_LIGHT)})
WEEKLY_LIGHT_TOKENS["--gold"] = "#C9971C"
WEEKLY_DARK_TOKENS.update({f"--tm{n}": hex_ for n, hex_ in enumerate(TEAM_PALETTE_DARK)})
WEEKLY_DARK_TOKENS["--gold"] = "#E0B23C"

#: ``.tc0`` .. ``.tc15`` put a palette color on ``--c`` for whatever carries the class.
_TEAM_COLOR_CSS = "\n".join(f".tc{n} {{ --c: var(--tm{n}); }}" for n in range(len(TEAM_PALETTE_LIGHT)))

#: The embedded faces: ``(family, weight, file under render/fonts/)``. Latin
#: subsets of the OFL families (licences beside them in ``render/fonts/``).
WEEKLY_FONT_FILES: tuple[tuple[str, int, str], ...] = (
    ("Bricolage Grotesque", 700, "BricolageGrotesque-Bold.woff2"),
    ("Bricolage Grotesque", 800, "BricolageGrotesque-ExtraBold.woff2"),
    ("DM Sans", 400, "DMSans-Regular.woff2"),
    ("DM Sans", 500, "DMSans-Medium.woff2"),
    ("DM Sans", 700, "DMSans-Bold.woff2"),
    ("IBM Plex Mono", 400, "IBMPlexMono-Regular.woff2"),
    ("IBM Plex Mono", 500, "IBMPlexMono-Medium.woff2"),
)


def _font_bytes(filename: str) -> bytes:
    """One embedded face's bytes, read from the installed package."""
    return resources.files("commishdesk.render").joinpath("fonts", filename).read_bytes()


@functools.cache
def weekly_font_faces() -> str:
    """``@font-face`` rules for every embedded face, each an inline base64
    ``data:font/woff2`` URI — the only ``url(`` the weekly page carries."""
    rules = []
    for family, weight, filename in WEEKLY_FONT_FILES:
        encoded = base64.b64encode(_font_bytes(filename)).decode("ascii")
        rules.append(
            "@font-face {"
            f' font-family: "{family}"; font-style: normal; font-weight: {weight};'
            " font-display: swap;"
            f" src: url(data:font/woff2;base64,{encoded}) format(\"woff2\"); }}"
        )
    return "\n".join(rules)


_WEEKLY_CSS = f"""
*, *::before, *::after {{ box-sizing: border-box; }}
html {{ -webkit-text-size-adjust: 100%; }}
html, body {{ max-width: 100%; overflow-x: hidden; }}
body {{
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: {WEEKLY_FONT_BODY};
  font-size: 17px;
  line-height: 1.55;
  text-rendering: optimizeLegibility;
  -webkit-font-smoothing: antialiased;
}}
.paper {{
  max-width: 1180px;
  margin: 0 auto;
  padding: clamp(20px, 4vw, 48px) clamp(16px, 4vw, 48px) 64px;
  display: flex;
  flex-direction: column;
  gap: 30px;
}}
.mono {{ font-family: {FONT_MONO}; }}
.num {{ font-variant-numeric: tabular-nums; }}

/* Story 8.16c -- "Jump to": plain anchors under the masthead, no script, not sticky */
.toc {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
  margin-top: -6px;
}}
.toc-k {{
  margin: 0;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.toc ul {{ list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px; min-width: 0; }}
.toc li {{ min-width: 0; }}
.toc a {{
  display: inline-block;
  max-width: 100%;
  min-height: 24px;
  padding: 7px 14px;
  border: 1px solid var(--control);
  border-radius: 999px;
  background: var(--card);
  color: var(--ink);
  font-size: 14.5px;
  line-height: 1.3;
  text-decoration: underline;
  text-underline-offset: 3px;
  overflow-wrap: anywhere;
}}
.toc a:hover {{ border-color: var(--emph); }}
.toc a:focus-visible {{ outline: 2px solid var(--emph); outline-offset: 2px; }}
.weekly_issue [id] {{ scroll-margin-top: 20px; }}

/* masthead */
.masthead {{
  border-bottom: 3px solid var(--rule);
  padding: 8px 0 28px;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 24px 30px;
}}
.weekline {{
  margin: 0;
  font-family: {FONT_MONO};
  font-size: 12px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.nameplate {{
  margin: 14px 0 0;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: clamp(38px, 7vw, 64px);
  line-height: .95;
  letter-spacing: -.025em;
  overflow-wrap: anywhere;
}}
.tiles {{ list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 10px; }}
.tile {{ border-radius: 12px; padding: 10px 16px; min-width: 96px; }}
.tile .k {{
  display: block;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
}}
.tile .v {{
  display: block;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: 26px;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
}}
.t-good {{ background: var(--good-fill); color: var(--on-good); }}
.t-notable {{ background: var(--notable); color: var(--on-notable); }}
.t-ink {{ background: var(--ink); color: var(--paper); }}
.t-emph {{ background: var(--emph); color: var(--on-emph); }}

/* notices: unverified dateline, correction */
.notice {{
  margin: 0;
  padding: 16px 20px;
  border-radius: 16px;
  border: 2px solid var(--bad);
  background: var(--bad-wash);
}}
.notice h2 {{
  margin: 0 0 4px;
  font-family: {FONT_MONO};
  font-size: 12px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--bad-text);
}}
.notice p {{ margin: 0; }}

/* section heads */
.eyebrow {{
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  font-family: {FONT_MONO};
  font-size: 11.5px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.eyebrow::before {{
  content: "";
  flex: none;
  width: 28px;
  height: 6px;
  border-radius: 4px;
  background: var(--dash, var(--emph));
}}
.dash-good {{ --dash: var(--good); }}
.dash-bad {{ --dash: var(--bad); }}
.dash-notable {{ --dash: var(--notable); }}
.dash-emph {{ --dash: var(--emph); }}
.title {{
  margin: 6px 0 12px;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: 26px;
  line-height: 1.05;
  letter-spacing: -.01em;
  text-wrap: balance;
}}
.card {{ background: var(--card); border: 1px solid var(--line); border-radius: 16px; }}
{_TEAM_COLOR_CSS}
/* a team name in running text or a card: bold, ink, a thin underline in the team color
   (dotted from the 17th team on, so the style tells the two sets apart) */
.tm {{
  font-weight: 700;
  color: inherit;
  text-decoration: underline;
  text-decoration-thickness: 1.5px;
  text-underline-offset: 3px;
  text-decoration-color: var(--c, currentColor);
}}
.tm.td {{ text-decoration-style: dotted; text-decoration-thickness: 2px; }}
.prose {{ margin-top: 18px; color: var(--ink-2); font-size: 16px; }}
.prose p {{ margin: 0 0 10px; max-width: 70ch; overflow-wrap: break-word; break-inside: avoid; }}
/* section blurbs under the tables and card grids span their whole section */
section > .prose p, .luck-grid > .prose p {{ max-width: none; }}
.prose.cols {{ columns: 2 24rem; column-gap: 32px; }}
.chip {{
  display: inline-block;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .06em;
  text-transform: uppercase;
  padding: 3px 10px;
  border-radius: 999px;
  white-space: nowrap;
  line-height: 1.4;
}}
.chip-emph {{ background: var(--emph); color: var(--on-emph); }}
.chip-notable {{ background: var(--notable); color: var(--on-notable); }}
.chip-ink {{ background: var(--ink); color: var(--paper); }}
.chip-good {{ background: var(--good-fill); color: var(--on-good); }}
.chip-up {{ background: var(--good-wash); color: var(--good-text); }}
.chip-down {{ background: var(--bad-wash); color: var(--bad-text); }}
.chip-plain {{ border: 1px solid var(--line); color: var(--ink-2); }}
/* team avatars: circles, the ring a real border in the team color (a box-shadow ring can land
   a device pixel off at fractional zoom); sizes 24, 30, 36, 64 with 2, 2, 3, 4px borders */
.mg {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  box-sizing: border-box;
  width: 30px;
  height: 30px;
  padding: 0;
  border: 2px solid var(--c, var(--line));
  border-radius: 50%;
  background: var(--mono-bg);
  color: var(--mono-fg);
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: 12px;
  letter-spacing: 0;
  line-height: 1;
}}
.mg-l {{ width: 36px; height: 36px; border-width: 3px; font-size: 13px; }}
.mg-xxl {{ width: 64px; height: 64px; border-width: 4px; font-size: 24px; }}
svg.chart {{ display: block; max-width: 100%; height: auto; }}
:focus-visible {{
  outline: 2px solid var(--emph);
  outline-offset: 2px;
}}
svg .lbl {{ font-family: {FONT_MONO}; font-size: 15px; fill: var(--ink); }}
svg .lbl-2 {{ font-family: {FONT_MONO}; font-size: 14px; fill: var(--ink-2); }}
svg .lbl-b {{ font-family: {FONT_MONO}; font-size: 18px; font-weight: 500; }}
svg .lbl-big {{ font-family: {FONT_MONO}; font-size: 26px; font-weight: 500; fill: var(--ink); }}
svg .name {{ font-family: {WEEKLY_FONT_BODY}; font-size: 14px; font-weight: 700; fill: var(--ink); }}

/* Story 5B.4 -- luck row preview + bar geometry (the row's button role, its
   focus ring and the grow-from-zero motion come with the interaction layer) */
.luck-row rect.luck-hit {{ fill: transparent; pointer-events: fill; }}
.luck-preview {{ margin: 14px 0 0; font-size: 15px; color: var(--ink-2); }}
.luck-preview[hidden] {{ display: none; }}
.luck-bar {{
  transform-box: fill-box;
  transform-origin: var(--luck-origin, left center);
}}

/* lead: the lead on the left; the key number and the award cards in one right-hand column */
.lead {{ display: grid; grid-template-columns: minmax(0, 1fr) 360px; gap: 24px; align-items: stretch; }}
.lead.lead-solo {{ grid-template-columns: minmax(0, 1fr); }}
.lead-main {{ padding: 34px 38px; }}
.lead-main .title {{ font-size: clamp(24px, 3vw, 32px); }}
.lead-main .prose {{ margin: 0 0 18px; font-size: 18px; line-height: 1.5; }}
.lead-side {{ display: flex; flex-direction: column; gap: 12px; min-width: 0; }}
.keynum {{
  flex: 1.5 1 0;
  border-radius: 16px;
  padding: 22px 26px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  background: var(--card);
  border: 1px solid var(--line);
  color: var(--ink);
}}
.keynum .k {{
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.keynum .v {{
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: clamp(56px, 6.4vw, 84px);
  line-height: .95;
  margin-top: 6px;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}}
.keynum .s {{ font-size: 15px; margin-top: 6px; color: var(--ink-2); }}
.keynum .k::before, .award .k::before {{
  content: "";
  display: inline-block;
  vertical-align: middle;
  width: 22px;
  height: 6px;
  border-radius: 4px;
  margin-right: 10px;
  background: var(--emph);
}}
.kn-bad .k::before, .aw-bad .k::before {{ background: var(--bad-text); }}
.kn-notable .k::before, .aw-notable .k::before {{ background: var(--notable); }}
.aw-good .k::before {{ background: var(--good-text); }}
.lead-type {{ display: flex; flex-wrap: wrap; align-items: baseline; gap: 12px 28px; margin-bottom: 18px; }}
.lead-type .hook {{
  flex: 1 1 24rem;
  margin: 8px 0 0;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 800;
  font-size: clamp(26px, 4vw, 40px);
  line-height: 1.05;
  letter-spacing: -.015em;
}}
.lead-type .key {{
  margin: 0;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: clamp(40px, 6vw, 56px);
  line-height: 1;
  color: var(--emph);
  font-variant-numeric: tabular-nums;
}}
.chart-note {{ margin: 6px 0 0; font-family: {FONT_MONO}; font-size: 11.5px; color: var(--ink-2); }}

/* awards: equal cards, title top left, then the team's avatar, name and one line, the stat on the right */
.awards {{
  flex: 3 1 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  grid-auto-rows: 1fr;
  gap: 12px;
  margin: 0;
}}
.award {{
  min-height: 0;
  border-radius: 16px;
  padding: 14px 20px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
  background: var(--card);
  border: 1px solid var(--line);
  color: var(--ink);
}}
.award .k {{
  align-self: flex-start;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.aw-body {{ display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 12px; }}
.aw-who {{ min-width: 0; }}
.award .v {{
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: 32px;
  line-height: 1;
  text-align: right;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}}
.awards.awards-wide {{ flex: none; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); grid-auto-rows: auto; }}
.award .n {{ font-weight: 700; font-size: 14.5px; margin: 0; color: var(--ink); overflow-wrap: anywhere; }}
.award .s {{ font-size: 11.5px; color: var(--ink-2); overflow-wrap: anywhere; }}

/* game and next-week cards: every card in a row is as tall as its tallest, and so is every row */
.grid3 {{
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  grid-auto-rows: 1fr;
  gap: 12px;
  align-items: stretch;
}}
.game {{
  min-height: 168px;
  padding: 14px 20px;
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  gap: 8px;
  border-radius: 16px;
}}
.game-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; min-height: 28px; }}
.game-top .by {{
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
/* one grid for every row: 36px avatar, a name clamped to two lines, a fixed 96px score column */
.side {{
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr) 96px;
  column-gap: 12px;
  align-items: center;
  min-height: 60px;
  padding: 6px 10px;
}}
.side .tn {{
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
  line-height: 1.25;
  font-size: 15px;
  font-weight: 500;
  color: var(--ink-2);
}}
.side .sc {{
  justify-self: end;
  text-align: right;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: 22px;
  color: var(--ink-2);
  font-variant-numeric: tabular-nums;
}}
.side.win {{ background: var(--win-tint); border-radius: 12px; }}
.side.win .tn {{ font-weight: 700; font-size: 16px; color: var(--ink); }}
.side.win .sc {{ font-size: 26px; color: var(--ink); }}
.sec-head {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; margin: 0 0 12px; }}
.sec-head .title {{ margin-bottom: 0; }}
/* one Show details control for the whole Results section. It does nothing without the
   interaction layer, so it stays hidden until that layer reveals it; with it off every
   card's box score is already open below the card. */
.detail-all {{
  display: none;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 40px;
  padding: 8px 16px;
  border: 1px solid var(--control);
  border-radius: 999px;
  background: var(--emph-wash);
  color: var(--emph);
  font-family: {FONT_MONO};
  font-size: 11px;
  font-weight: 700;
  letter-spacing: .08em;
  text-transform: uppercase;
  cursor: pointer;
}}
.detail-all::after {{
  content: "";
  width: 6px;
  height: 6px;
  border-right: 2px solid currentColor;
  border-bottom: 2px solid currentColor;
  transform: translateY(-2px) rotate(45deg);
}}
.detail-all[aria-expanded="true"] {{ background: var(--emph); border-color: var(--emph); color: var(--on-emph); }}
.detail-all[aria-expanded="true"]::after {{ transform: translateY(2px) rotate(-135deg); }}
.detail-all:hover {{ background: var(--emph); border-color: var(--emph); color: var(--on-emph); }}
.detail-all:focus-visible {{ outline: 2px solid var(--emph); outline-offset: 2px; }}

/* Story 5B.5 -- expandable matchup and next-week cards */
.game,
.nw {{ position: relative; }}

/* details open in the flow below the card and make it taller, never an overlay; the page
   shows them all, and the interaction layer may fold them away behind a toggle */
.game-detail,
.nw-detail {{
  display: block;
  padding: 10px 0 0;
  border-top: 1px solid var(--line);
  color: var(--ink-2);
  font-size: 14.5px;
  line-height: 1.45;
}}
.game-side-detail + .game-side-detail {{
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}}
.d-team {{
  margin: 0 0 6px;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: 15px;
  color: var(--ink);
  overflow-wrap: anywhere;
}}
.d-line {{ margin: 2px 0; }}
.d-k {{
  display: inline-block;
  margin-right: 8px;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-3);
}}

/* standings and power */
.table-card {{ padding: 30px; }}
/* Story 5B.4 -- segmented all-play toggle and cross-fading row values */
.standings-toggle {{
  display: none;
  gap: 8px;
  margin: 0 0 16px;
}}
.toggle-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 40px;
  padding: 8px 16px;
  border: 1px solid var(--control);
  border-radius: 999px;
  background: var(--card);
  color: var(--ink-2);
  font-family: {FONT_MONO};
  font-size: 12px;
  letter-spacing: .08em;
  text-transform: uppercase;
  cursor: pointer;
}}
.toggle-btn:hover,
.toggle-btn:focus-visible {{ border-color: var(--emph); }}
.toggle-btn:focus-visible {{ outline: 2px solid var(--emph); outline-offset: 2px; }}
.toggle-btn.is-active {{
  background: var(--emph);
  border-color: var(--emph);
  color: var(--on-emph);
}}
.rec-swap {{ display: grid; }}
.rec-swap > span {{
  grid-row-start: 1;
  grid-column-start: 1;
  transition: opacity 160ms linear;
}}
.rec-swap .rec-ap {{ opacity: 0; }}
.table-card.is-allplay .rec-swap .rec-act {{ opacity: 0; }}
.table-card.is-allplay .rec-swap .rec-ap {{ opacity: 1; }}
.bar-swap {{ display: block; position: relative; overflow: hidden; }}
.bar-swap > i {{
  position: absolute;
  left: 0;
  top: 0;
  height: 100%;
  border-radius: 999px;
  transition: opacity 160ms linear;
}}
.bar-swap .fill-allplay {{
  opacity: 0;
  background: var(--good);
}}
.table-card.is-allplay .bar-swap .fill-actual {{ opacity: 0; }}
.table-card.is-allplay .bar-swap .fill-allplay {{ opacity: 1; }}
.legend-swap {{ display: inline-grid; }}
.legend-swap > span {{
  grid-row-start: 1;
  grid-column-start: 1;
  transition: opacity 160ms linear;
}}
.legend-swap .legend-ap {{ opacity: 0; }}
.table-card.is-allplay .legend-swap .legend-act {{ opacity: 0; }}
.table-card.is-allplay .legend-swap .legend-ap {{ opacity: 1; }}
.st-row {{
  display: grid;
  grid-template-columns: 26px 30px minmax(0, 190px) 46px minmax(48px, 1fr) 50px 64px;
  align-items: center;
  gap: 12px;
  min-height: 42px;
}}
.st-row .rk {{ font-family: {WEEKLY_FONT_DISPLAY}; font-weight: 700; font-size: 20px; text-align: right; }}
.st-row .tn {{ font-weight: 700; font-size: 15px; overflow-wrap: anywhere; }}
.st-row .rec, .st-row .pf {{ font-family: {FONT_MONO}; font-size: 13px; color: var(--ink-2); }}
.st-row .pf {{ text-align: right; font-size: 12.5px; }}
.st-row .tag {{ text-align: right; }}
.st-row.below .rk {{ color: var(--ink-2); }}
.st-row.below .tn {{ font-weight: 500; color: var(--ink-2); }}
.bar {{ display: block; height: 12px; background: var(--hi); border-radius: 999px; overflow: hidden; }}
.bar > i {{ display: block; height: 100%; border-radius: 999px; background: var(--bar); }}
.below .bar > i {{ background: var(--barlo); }}
.bar.thin {{ height: 8px; border-radius: 4px; }}
.cutline {{
  display: flex;
  align-items: center;
  gap: 10px;
  height: 30px;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.cutline::before, .cutline::after {{ content: ""; flex: 1; border-top: 2px dashed var(--cut); }}
.dot {{
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 8px;
  vertical-align: middle;
}}
.dot-d1 {{ background: var(--d1); }}
.dot-d2 {{ background: var(--d2); }}
.dot-d3 {{ background: var(--d3); }}
.legend {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px 18px;
  margin: 14px 0 0;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  color: var(--ink-2);
}}
.pw-head, .pw-row {{
  display: grid;
  grid-template-columns: 32px minmax(0, 200px) 46px 56px minmax(48px, 1fr) 34px;
  align-items: center;
  gap: 12px;
}}
.pw-head {{
  margin-top: 4px;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.pw-item {{ padding: 8px 0 4px; border-top: 1px solid var(--line); }}
.pw-row {{ min-height: 30px; }}
.pw-row .rk {{ font-family: {WEEKLY_FONT_DISPLAY}; font-weight: 800; font-size: 18px; text-align: right; }}
.pw-row .tn {{ font-family: {WEEKLY_FONT_DISPLAY}; font-weight: 700; font-size: 15px; overflow-wrap: anywhere; }}
.pw-row .rec, .pw-row .avg, .pw-row .wk {{ font-family: {FONT_MONO}; font-size: 12.5px; color: var(--ink-2); }}
.pw-row .ps {{ display: flex; align-items: center; gap: 10px; }}
.pw-row .ps .bar {{ flex: 1; }}
.pw-row .ps b {{ width: 40px; text-align: right; font: 500 12.5px {FONT_MONO}; color: var(--ink-2); }}
.pw-why {{ margin: 0 0 8px 44px; max-width: 70ch; font-size: 13px; line-height: 1.45; color: var(--ink-2); }}
.pw-row .avg, .pw-row .wk {{ text-align: right; }}
.up {{ color: var(--good-text); }}
.down {{ color: var(--bad-text); }}
.nudge {{ margin: 4px 0 2px 44px; font-size: 13px; color: var(--ink-2); }}
.nudge .why {{ margin-left: 6px; }}

/* power-rank bump chart (Story 5B.3) */
.bump-layout {{
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 22px;
  align-items: start;
}}
.bump-main {{ min-width: 0; }}
.bump-side {{
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.bump-detail {{
  display: none;
  height: 140px;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 14px 16px;
  background: var(--paper-2);
  color: var(--ink-2);
  font-size: 13px;
}}
.bump-detail p {{ margin: 0; }}
.bump-detail .bd-team {{
  font-family: {WEEKLY_FONT_DISPLAY};
  font-size: 16px;
  font-weight: 700;
  color: var(--ink);
  margin-bottom: 6px;
}}
.bump-detail .bd-list {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}}
.bump-detail .bd-list li {{
  font-family: {WEEKLY_FONT_BODY};
  font-size: 12.5px;
  line-height: 1.35;
}}
.bump-detail .bd-now {{ font-weight: 700; color: var(--ink); }}
.bump-detail .bd-diff {{ color: var(--emph); }}
.bump-callout {{
  border-left: 3px solid var(--emph);
  background: var(--emph-wash);
  border-radius: 12px;
  padding: 12px 14px;
  font-size: 13px;
}}
.bump-callout p {{ margin: 0; }}
.bump-callout p + p {{ margin-top: 6px; }}
.bump-callout .bd-title {{
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--emph);
  margin-bottom: 6px;
}}
.pw-hits {{
  display: none;
  flex-direction: column;
  gap: 8px;
}}
.hit {{
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 44px;
  padding: 8px 12px;
  border: 1px solid var(--control);
  border-radius: 12px;
  background: var(--card);
  color: var(--ink);
  font: inherit;
  text-align: left;
  cursor: pointer;
}}
.hit-mg.mg {{ width: 24px; height: 24px; font-size: 11px; }}
.hit .hit-tn {{
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
  font-weight: 500;
}}
.hit .hit-state {{
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--emph);
}}
.hit:hover,
.hit:focus-visible {{
  border-color: var(--emph);
}}
.hit.is-active {{
  border-color: var(--emph);
  box-shadow: 0 0 0 2px var(--emph-wash);
}}
.hit.is-pinned {{
  background: var(--emph-wash);
}}
.hit.is-dim {{
  opacity: .45;
}}
.bump-team .bump-model {{
  fill: none;
  stroke: var(--c, var(--ink-3));
  stroke-width: 3.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}}
.bump-team .bump-model-dot {{
  fill: var(--c, var(--ink-3));
}}
.bump-team .bump-pub-line {{
  fill: none;
  stroke: var(--c, var(--ink-2));
  stroke-width: 1.6;
  stroke-dasharray: 4 4;
  stroke-linecap: round;
  stroke-linejoin: round;
}}
.bump-team .bump-pub {{
  fill: var(--c, var(--bar));
  stroke: var(--card);
  stroke-width: 1.5;
}}
.bump-endlabel {{
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: 13px;
  fill: var(--c, var(--ink-2));
}}
/* the second style (teams 17 to 32): the same colors, dotted */
.bump-team.td .bump-model {{ stroke-dasharray: 0.1 7; stroke-width: 4.5; }}
.bump-team.td .bump-pub-line {{ stroke-dasharray: 1 5; }}
/* Story 5B.3 -- generous invisible hit targets layered under the thin
   marks (interaction-decisions.md): a wide transparent stroke under each
   line, a larger transparent circle under each dot/diamond. */
.bump-team polyline.bump-hit {{
  fill: none;
  stroke: transparent;
  stroke-width: 14;
  pointer-events: stroke;
}}
.bump-team circle.bump-hit {{
  fill: transparent;
  pointer-events: fill;
}}
/* Story 5B.3 -- per-mark draw-in: each line's dash length is its own traced
   path length (the ``--len`` custom property, computed in Python from the
   line's real points -- never a shared constant), staggered ~25ms per team
   via the same ``--draw-i`` the reveal/draw-in script already sets on every
   ``[data-draw]`` chart's direct children (Story 5B.2). The draw-in itself
   lives in the interaction layer (Story 6.0c), so the static page and a
   not-yet-revealed mark both default to a fully drawn, fully visible mark. */
.bump-team:not(.td) .bump-model {{
  stroke-dasharray: var(--len, 0);
}}
/* hovering a team (or its line) thickens that line and fades the rest almost to nothing */
.bump-team.is-active .bump-model {{ stroke-width: 7; }}
.bump-team.td.is-active .bump-model {{ stroke-width: 8; }}
.bump-team.is-active .bump-pub-line {{ stroke-width: 2.5; }}
.bump-team.is-active .bump-endlabel {{ font-size: 15px; }}
.bump-team.is-active {{ filter: drop-shadow(0 0 3px rgba(0, 0, 0, .35)); }}
.bump-team {{
  transition: opacity 160ms linear;
}}
.bump-team.is-dim {{
  opacity: .14;
}}
.bump-key {{ margin: 8px 0 0; max-width: none; font-size: 12.5px; color: var(--ink-2); }}
.key-dmd {{ margin: 0 2px 0 8px; color: var(--emph); }}
.bump-grid {{
  stroke: var(--line);
  stroke-width: 1;
}}
.bump-rank,
.bump-week {{
  font-family: {FONT_MONO};
  font-size: 11px;
  fill: var(--ink-3);
}}
.r {{ text-align: right; }}

/* luck: the graphic on the left, the words on the right; stacked on a phone */
.luck-card {{ padding: 30px; }}
.luck-grid {{
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  column-gap: 28px;
  align-items: start;
}}
.luck-grid > .luck-fig {{ min-width: 0; }}
.luck-grid > .prose {{ margin-top: 0; }}

/* next week */
.stakes-shared {{
  margin: 0 0 16px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 15px;
  color: var(--ink-2);
}}
.byes-next {{ margin: -6px 0 16px; font-family: {FONT_MONO}; font-size: 12px; color: var(--ink-2); }}
.nw {{
  min-height: 176px;
  padding: 12px 20px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  border-radius: 16px;
}}
/* the Game of the week: a 2px gold border only (no tint, no glow, no badge) */
.nw.gotw {{ border: 2px solid var(--gold); }}
/* the header row is always there, so a card with no chips keeps the height of one with */
.nw-chips {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px; min-height: 36px; }}
.nw-vs {{
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: start;
  gap: 8px;
  flex: 1;
}}
.nw-side {{ display: flex; flex-direction: column; align-items: center; text-align: center; }}
.nw-side .tn {{
  font-weight: 700;
  font-size: 15px;
  margin-top: 10px;
  line-height: 1.25;
  min-height: 2.5em;
  overflow-wrap: anywhere;
}}
.nw-side .meta {{ font-family: {FONT_MONO}; font-size: 12px; color: var(--ink-2); margin-top: 2px; }}
/* an eliminated team wears the tag under its record (the card itself carries none) */
.oor {{
  display: inline-block;
  margin-top: 6px;
  padding: 3px 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--paper-2);
  color: var(--ink-2);
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .06em;
  text-transform: uppercase;
}}
.nw-vs .vs {{
  align-self: start;
  margin-top: 16px;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: 26px;
  color: var(--ink-2);
}}

/* transactions */
.tx {{ padding: 18px 20px; }}
.tx-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
.lab {{
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.tx .tn {{
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 700;
  font-size: 17px;
  margin-top: 8px;
  overflow-wrap: anywhere;
}}
.tx ul {{ list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }}
.tx li.mono {{ font-size: 12.5px; }}
.tx .pos {{ font-family: {FONT_MONO}; font-size: 12px; color: var(--ink-2); }}
/* a trade takes a whole row of the grid, so its two team columns sit side by side at one
   width instead of wrapping beside the waiver cards; both columns start on the same line */
.tx-trade {{ grid-column: 1 / -1; }}
.trade {{
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  gap: 20px;
  margin-top: 10px;
  align-items: start;
}}
.trade > div {{ min-width: 0; }}
.trade .tn {{ font-size: 15px; margin-top: 0; }}
.trade .swap {{ align-self: center; font-family: {FONT_MONO}; color: var(--ink-2); }}
.trade ul, .trade-multi ul {{ margin-top: 2px; }}
.trade-multi {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 16px;
  margin-top: 10px;
}}
.trade-multi .tn {{ font-size: 15px; margin-top: 0; }}

/* Story 9.7 -- the trade-grade card. The letter and the word are text; the chip style
   (filled = ahead, outlined = behind or even, dashed = mostly estimates, dotted = not graded)
   is a second cue, never the only one. */
.tg {{ display: flex; flex-direction: column; gap: 12px; }}
.tg .tx-top {{ flex-wrap: wrap; }}
.tg-chips {{ display: inline-flex; flex-wrap: wrap; gap: 6px; }}
.tg-sides {{ display: grid; gap: 20px; }}
.tg-two {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
.tg-multi {{ grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); }}
.tg-side {{ min-width: 0; }}
.tg-side .tn {{ font-size: 15px; margin-top: 0; }}
.tg-tag {{
  display: inline-block;
  font-family: {FONT_MONO};
  font-size: 11px;
  line-height: 1.4;
  padding: 0 6px;
  border: 1px dashed var(--ink-2);
  border-radius: 4px;
  color: var(--ink-2);
  vertical-align: baseline;
}}
.tg-verdicts {{ margin-top: 12px !important; gap: 8px !important; }}
.tg-v {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; }}
.tg-h {{
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.tg-w {{ font-weight: 700; }}
.vchip {{
  display: inline-block;
  min-width: 34px;
  padding: 1px 9px;
  border: 2px solid var(--ink);
  border-radius: 999px;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 800;
  font-size: 15px;
  line-height: 1.3;
  text-align: center;
  color: var(--ink);
  background: transparent;
}}
.vc-ahead {{ background: var(--emph); border-color: var(--emph); color: var(--on-emph); }}
.vc-behind {{ border-style: solid; }}
.vc-even {{ border-color: var(--ink-2); color: var(--ink); }}
.vc-est {{ border-style: dashed; }}
.vc-none {{ border-style: dotted; border-color: var(--ink-2); color: var(--ink-2); }}
.tg-lineup {{ margin: 8px 0 0; font-family: {FONT_MONO}; font-size: 12.5px; color: var(--ink-2); }}
.tg-without {{ margin: 6px 0 0; font-size: 13px; color: var(--ink-2); }}
.tg-banner, .tg-note, .tg-context, .tg-ungraded {{ margin: 0; font-size: 14.5px; color: var(--ink); }}
.tg-banner {{
  padding: 8px 12px;
  border: 1px dashed var(--ink-2);
  border-radius: 8px;
  background: var(--notable-wash);
}}
.tg-note {{ color: var(--ink-2); }}
.tg-ungraded {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
.tg-context {{ padding-top: 10px; border-top: 1px solid var(--line); }}
.tg-details summary {{
  cursor: pointer;
  font-family: {FONT_MONO};
  font-size: 12px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.tg-details ul {{ list-style: none; margin: 4px 0 8px; padding: 0; font-size: 13px; color: var(--ink-2); }}
.tg-d-note, .tg-d-side .d-team {{ margin: 6px 0 0; font-size: 13px; color: var(--ink-2); }}
.tg-source {{
  margin: 0;
  font-family: {FONT_MONO};
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--ink-2);
  overflow-wrap: anywhere;
}}
.tg-source a {{ color: var(--emph); text-decoration: underline; }}
.tg-none {{ margin: 12px 0 0; font-size: 14.5px; color: var(--ink-2); }}
.tg-locked {{ grid-column: 1 / -1; display: flex; flex-direction: column; gap: 12px; }}
.tg-q {{
  margin: 0;
  font-family: {WEEKLY_FONT_DISPLAY};
  font-weight: 800;
  font-size: 20px;
  line-height: 1.25;
  overflow-wrap: anywhere;
}}
.tg-ghost {{
  display: flex;
  flex-wrap: wrap;
  gap: 16px 32px;
  filter: blur(7px);
  user-select: none;
  pointer-events: none;
}}
.tg-ghost-side {{ display: flex; flex-direction: column; }}
.tg-ghost-name {{ font-weight: 700; font-size: 15px; }}
.tg-ghost-num {{ font-family: {FONT_MONO}; font-size: 22px; }}
.tg-btn {{
  align-self: flex-start;
  padding: 8px 16px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: transparent;
  color: var(--ink-2);
  font: inherit;
  font-size: 14.5px;
  cursor: not-allowed;
}}

/* Story 9.5 -- the playoff odds block inside the standings card. Clinched / Eliminated are words in a
   pill (solid / outlined), never a percent or a bar; the row's accessible name carries the numbers. */
.po {{ margin-top: 22px; padding-top: 16px; border-top: 1px solid var(--line); }}
.po-title {{ margin: 0 0 6px; }}
.po-head {{ margin: 0 0 4px; font-size: 14.5px; color: var(--ink); overflow-wrap: anywhere; }}
.po-legend {{
  margin: 0 0 8px;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--ink-2);
}}
.po-list {{ list-style: none; margin: 0; padding: 0; }}
.po-row {{
  display: grid;
  grid-template-columns: 26px 30px minmax(0, 190px) minmax(120px, 1fr) auto;
  align-items: center;
  gap: 12px;
  min-height: 40px;
}}
.po-row .rk {{ font-family: {WEEKLY_FONT_DISPLAY}; font-weight: 700; font-size: 18px; text-align: right; }}
.po-row .tn {{ font-weight: 700; font-size: 15px; overflow-wrap: anywhere; }}
.po-main {{ display: grid; grid-template-columns: minmax(48px, 1fr) 52px; align-items: center; gap: 10px; }}
.po-bar {{ display: block; height: 10px; background: var(--hi); border-radius: 999px; overflow: hidden; }}
.po-bar > i {{ display: block; height: 100%; border-radius: 999px; background: var(--emph); }}
.po-pct {{ font-family: {FONT_MONO}; font-size: 13px; color: var(--ink); text-align: right; }}
.po-pill {{
  grid-column: 1 / -1;
  justify-self: start;
  display: inline-block;
  padding: 1px 10px;
  border: 2px solid var(--ink);
  border-radius: 999px;
  font-family: {FONT_MONO};
  font-size: 11px;
  letter-spacing: .06em;
  text-transform: uppercase;
  font-weight: 500;
}}
.po-clinched {{ background: var(--ink); color: var(--paper); }}
.po-eliminated {{ background: transparent; color: var(--ink-2); border-color: var(--ink-2); }}
.po-extra {{
  display: inline-flex;
  gap: 12px;
  justify-content: flex-end;
  font-family: {FONT_MONO};
  font-size: 12.5px;
  color: var(--ink-2);
  white-space: nowrap;
}}
.po-chg {{ min-width: 26px; text-align: right; }}
.po-details {{ display: none; margin-top: 8px; font-size: 13px; color: var(--ink-2); }}
.po-details summary {{
  cursor: pointer;
  font-family: {FONT_MONO};
  font-size: 12px;
  letter-spacing: .08em;
  text-transform: uppercase;
}}
.po-details ul {{ list-style: none; margin: 4px 0 0; padding: 0; }}
.po-src {{ margin: 10px 0 0; font-family: {FONT_MONO}; font-size: 11.5px; color: var(--ink-2); }}
.po-src a {{ color: var(--emph); text-decoration: underline; }}

footer {{
  padding-top: 18px;
  border-top: 1px solid var(--line);
  font-family: {FONT_MONO};
  font-size: 11px;
  line-height: 1.7;
  color: var(--ink-2);
}}
footer p {{ margin: 0; }}

@media (max-width: 900px) {{
  .lead {{ grid-template-columns: minmax(0, 1fr); }}
  .awards {{ grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-rows: auto; }}
  .luck-grid {{ grid-template-columns: minmax(0, 1fr); }}
  .luck-grid > .prose {{ margin-top: 18px; }}
  .pw-why {{ margin-left: 0; }}
}}
@media (max-width: 560px) {{
  body {{ font-size: 16px; }}
  .lead-main, .table-card, .luck-card {{ padding: 22px 18px; }}
  .awards {{ grid-template-columns: minmax(0, 1fr); }}
  .grid3 {{ grid-template-columns: minmax(0, 1fr); grid-auto-rows: auto; }}
  .trade {{ grid-template-columns: minmax(0, 1fr); gap: 12px; }}
  .trade .swap {{ justify-self: center; transform: rotate(90deg); }}
  .tg-two {{ grid-template-columns: minmax(0, 1fr); gap: 16px; }}
  .sec-head {{ flex-wrap: wrap; }}
  .st-row {{ grid-template-columns: 22px minmax(0, 1fr) 36px 42px auto; gap: 8px; }}
  .st-row .bar, .st-row .mg {{ display: none; }}
  .po-row {{ grid-template-columns: 20px minmax(0, 1fr) auto; gap: 0 8px; padding: 6px 0; }}
  .po-row .mg, .po-row .po-bar {{ display: none; }}
  .po-main {{ grid-template-columns: auto; justify-content: end; justify-items: end; }}
  .po-pill {{ justify-self: end; }}
  .po-chg {{ display: none; }}
  .po-details {{ display: block; }}
  .po-extra {{ grid-column: 2 / -1; justify-content: flex-start; gap: 12px; }}
  .po-extra:empty {{ display: none; }}
  .pw-head, .pw-row {{ grid-template-columns: 26px minmax(0, 1fr) 40px 48px 30px; }}
  .pw-head .ms, .pw-row .ps {{ display: none; }}
  .nudge {{ margin-left: 0; }}
}}
""".strip()


#: Story 9B.4: the history lines under each game card and the league-history block. Added to the page
#: only when it prints a history line, so a page with no history is byte-identical to before.
WEEKLY_HISTORY_CSS = """
.game-hist {
  margin: 0;
  padding-top: 8px;
  border-top: 1px solid var(--line);
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.game-hist .hk {
  display: block;
  margin-bottom: 2px;
  font-family: ui-monospace, Menlo, monospace;
  font-size: 11px;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--emph);
}
.hist-league { margin-top: 18px; }
.hist-league h3 { margin: 0 0 6px; font-size: 20px; line-height: 1.2; }
.hist-league ul { margin: 0; padding-left: 18px; display: grid; gap: 4px; color: var(--ink-2); font-size: 15px; }
.hist-note { margin: 6px 0 0; color: var(--ink-2); font-size: 12px; }
""".strip()


def build_weekly_style(*, history: bool = False) -> str:
    """The weekly Issue's inline stylesheet (CSS text, no ``<style>`` tags):
    the embedded ``@font-face`` rules, the weekly tokens in the same
    three-block light / dark pattern as :func:`build_style`, then the page CSS.
    Themes are values only — every rule reads a ``var(--…)`` token. ``history`` (Story 9B.4)
    appends the history-line rules, and only then."""
    return "\n".join(
        [
            weekly_font_faces(),
            _themed_tokens(WEEKLY_LIGHT_TOKENS, WEEKLY_DARK_TOKENS),
            _WEEKLY_CSS,
            *([WEEKLY_HISTORY_CSS] if history else []),
        ]
    )
