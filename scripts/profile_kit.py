"""Shared design system for every SVG on the profile: palette, fonts, film texture, helpers.

The profile reads like an AI product page: a particle hero, a grounded-answer demo,
a model card, a system diagram, a radar, live metrics. GitHub shows README images through <img>, so an SVG can't load web fonts
or run JavaScript. Every SVG here embeds the few glyphs it actually uses, subset from
the fonts in scripts/fonts/ and inlined as base64 WOFF. If a viewer's browser refuses
the embedded font, the CSS stacks below fall back to close system fonts.

Faces (class name -> font):
    h   heading  Inter Display SemiBold   section titles, names
    hb  heading  Inter Display Bold       the hero name, big numbers
    d   display  Cardo Italic             taglines and loglines
    s   sans     Inter Regular            body copy
    sb  sans     Inter SemiBold           small headings, chips
    m   mono     DejaVu Sans Mono         code, logs, timecodes
    mb  mono     DejaVu Sans Mono Bold    letter-spaced labels
    nb  numbers  Roboto Condensed Medium  numbers inside the tree artwork
"""
from __future__ import annotations

import base64
import io
import random
import struct
import zlib
from collections import defaultdict
from functools import lru_cache
from html import escape
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

FONT_DIR = Path(__file__).resolve().parent / "fonts"

# ---- Palette: night, with teal and violet light ---------------------------------------
BLACK, INK, INK2, INK3 = "#04060b", "#080c16", "#0d1322", "#121a2e"
PANEL, BORDER, BORDER_HI = "#0b1120", "#1f2a42", "#33415f"
IVORY, FG, MUTED, DIM = "#f4ead6", "#e6ebf5", "#9aa5bf", "#5f6a85"
TEAL, ICE, AMBER, RED = "#5fe3d3", "#d6fffa", "#ffb547", "#ff5a5f"
BLUE, VIOLET = "#7aa2f7", "#a78bfa"

LANG_COLOR = {
    "TypeScript": "#5b8def", "JavaScript": "#f1e05a", "Python": "#4fd1a5", "CSS": "#a78bfa",
    "HTML": "#f0764a", "Jupyter Notebook": "#f0a35e", "PLpgSQL": "#7aa2f7", "Shell": "#89e051",
    "Dockerfile": "#6f8fa0",
}

_INTER = "Inter,-apple-system,'Segoe UI','Helvetica Neue',Arial,sans-serif"
_MONO = "'SFMono-Regular',Menlo,Consolas,'Liberation Mono',monospace"
_COND = "'Roboto Condensed','Arial Narrow','Helvetica Neue',Arial,sans-serif"
FACES = {  # class: (file, css family, weight, style, fallback stack)
    "h": ("InterDisplay-SemiBold.woff", "PA Heading", 600, "normal", "'Inter Display',Inter,-apple-system,'Segoe UI',Arial,sans-serif"),
    "hb": ("InterDisplay-Bold.woff", "PA Heading", 700, "normal", "'Inter Display',Inter,-apple-system,'Segoe UI',Arial,sans-serif"),
    "d": ("Cardo-Italic.woff", "PA Display", 400, "italic", "'Iowan Old Style','Palatino Linotype',Palatino,Georgia,serif"),
    "s": ("Inter-Regular.woff", "PA Sans", 400, "normal", _INTER),
    "sb": ("Inter-SemiBold.woff", "PA Sans", 600, "normal", _INTER),
    "m": ("DejaVuSansMono.woff", "PA Mono", 400, "normal", _MONO),
    "mb": ("DejaVuSansMono-Bold.woff", "PA Mono", 700, "normal", _MONO),
    "nb": ("RobotoCondensed-Medium.woff", "PA Credits", 500, "normal", _COND),
}


MIN_FONT = 9.5  # smallest text on any image: README images are shown at ~0.8x on desktop, so 8px text turns to dust


def legible(size: float) -> float:
    return max(size, MIN_FONT)


def esc(value) -> str:
    return escape(str(value), quote=True)


# ---- Fonts: measuring and embedding ----------------------------------------------


@lru_cache(maxsize=None)
def _advances(face: str) -> tuple[dict[int, int], int]:
    font = TTFont(FONT_DIR / FACES[face][0])
    cmap, hmtx = font.getBestCmap(), font["hmtx"]
    return {cp: hmtx[name][0] for cp, name in cmap.items()}, font["head"].unitsPerEm


def measure(text: str, face: str, size: float, ls: float = 0.0) -> float:
    """Advance width of a string in px (letter-spacing counted after every glyph)."""
    adv, upm = _advances(face)
    size = legible(size)
    fallback = adv.get(ord("n"), upm // 2)
    return sum(adv.get(ord(c), fallback) for c in text) * size / upm + ls * len(text)


def fit_size(text: str, face: str, max_width: float, start: float, ls: float = 0.0, floor: float = 6) -> float:
    """Largest font size (<= start) at which the text fits the width."""
    size = start
    while size > floor and measure(text, face, size, ls) > max_width:
        size -= 0.5
    return size


def wrap(text: str, face: str, size: float, max_width: float, max_lines: int = 99, ls: float = 0.0) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and measure(trial, face, size, ls) > max_width:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    if len(lines) > max_lines:
        raise ValueError(f"needs {len(lines)} lines (max {max_lines}): {text!r}")
    return lines


def _subset_b64(face: str, chars: set[str]) -> str:
    opts = subset.Options()
    opts.flavor = "woff"
    opts.layout_features = ["kern", "liga", "lnum", "tnum"]
    opts.hinting = False
    opts.notdef_outline = True
    font = subset.load_font(str(FONT_DIR / FACES[face][0]), opts)
    sub = subset.Subsetter(opts)
    sub.populate(text="".join(sorted(chars)) + " ")
    sub.subset(font)
    buf = io.BytesIO()
    subset.save_font(font, buf, opts)
    return base64.b64encode(buf.getvalue()).decode()


def font_css(used: dict[str, set[str]]) -> str:
    rules = []
    for face, chars in sorted(used.items()):
        if not chars:
            continue
        _, family, weight, style, _ = FACES[face]
        rules.append(
            f"@font-face{{font-family:'{family}';font-weight:{weight};font-style:{style};"
            f"src:url(data:font/woff;base64,{_subset_b64(face, chars)}) format('woff')}}"
        )
    for face, (_, family, weight, style, stack) in FACES.items():
        if used.get(face):
            rules.append(f".{face}{{font-family:'{family}',{stack};font-weight:{weight};font-style:{style}}}")
    return "".join(rules)


# ---- Document builder ------------------------------------------------------------------


class Doc:
    """Collects body, CSS and defs for one SVG, and remembers which glyphs it used."""

    def __init__(self, prefix: str, w: int, h: int, title: str, desc: str):
        self.p, self.w, self.h, self.title, self.desc = prefix, w, h, title, desc
        self.used: dict[str, set[str]] = defaultdict(set)
        self.body: list[str] = []
        self.css: list[str] = []
        self.defs: list[str] = []

    def text(self, x, y, s, face="s", size=14, fill=FG, anchor="start", ls=0.0, opacity=None,
             cls="", style="", extra="", art=False) -> str:
        """art=True is for text used as pixels (the glyph portrait), which must keep its exact size."""
        self.used[face].update(str(s))
        size = size if art else legible(size)
        attrs = f'x="{x:.1f}" y="{y:.1f}" class="{face}{" " + cls if cls else ""}" font-size="{size}" fill="{fill}"'
        if anchor != "start":
            attrs += f' text-anchor="{anchor}"'
        if ls:
            attrs += f' letter-spacing="{ls}"'
        if opacity is not None:
            attrs += f' opacity="{opacity}"'
        if style:
            attrs += f' style="{style}"'
        return f"<text {attrs}{extra}>{esc(s)}</text>"

    def use_glyphs(self, face: str, s: str) -> None:
        self.used[face].update(s)

    def render(self, background: str = "", border: str = "", clip_radius: float | None = 18) -> str:
        p = self.p
        clip = (f'<clipPath id="{p}-clip"><rect width="{self.w}" height="{self.h}" rx="{clip_radius}"/></clipPath>'
                if clip_radius is not None else "")
        open_g = f'<g clip-path="url(#{p}-clip)">' if clip_radius is not None else "<g>"
        reduced = "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" '
            f'role="img" aria-labelledby="{p}-t {p}-d">'
            f'<title id="{p}-t">{esc(self.title)}</title><desc id="{p}-d">{esc(self.desc)}</desc>'
            f'<defs>{clip}{"".join(self.defs)}</defs>'
            f'<style>{font_css(self.used)}{"".join(self.css)}{reduced}</style>'
            f'{open_g}{background}{"".join(self.body)}</g>{border}</svg>\n'
        )


# ---- Film texture ------------------------------------------------------------------------


def _png(width: int, height: int, rows: list[bytes], color_type: int) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


@lru_cache(maxsize=None)
def grain_tile_b64(size: int = 96, seed: int = 35) -> str:
    """A small tile of film grain: random light and dark specks with soft alpha (grey + alpha PNG)."""
    rng = random.Random(seed)
    rows = []
    for _ in range(size):
        row = bytearray()
        for _ in range(size):
            v = rng.random()
            if v < 0.5:
                row += bytes((255, int(rng.random() ** 2 * 70)))
            else:
                row += bytes((0, int(rng.random() ** 2 * 90)))
        rows.append(bytes(row))
    return base64.b64encode(_png(size, size, rows, 4)).decode()


def grain(doc: Doc, opacity: float = 0.08, jitter: bool = True) -> str:
    """A full-size grain overlay. With jitter it jumps a few px a dozen times a second, like projected film."""
    p, w, h = doc.p, doc.w, doc.h
    doc.defs.append(f'<pattern id="{p}-grain" width="96" height="96" patternUnits="userSpaceOnUse">'
                    f'<image href="data:image/png;base64,{grain_tile_b64()}" width="96" height="96"/></pattern>')
    if jitter:
        doc.css.append(f"@keyframes {p}-gj{{0%{{transform:translate(0,0)}}25%{{transform:translate(-31px,17px)}}"
                       f"50%{{transform:translate(23px,-41px)}}75%{{transform:translate(-13px,-27px)}}}}"
                       f".{p}-gj{{animation:{p}-gj .5s steps(1) infinite}}")
    return (f'<rect x="-96" y="-96" width="{w + 192}" height="{h + 192}" fill="url(#{p}-grain)" opacity="{opacity}"'
            f'{f" class={chr(34)}{p}-gj{chr(34)}" if jitter else ""}/>')


def vignette(doc: Doc, strength: float = 0.75) -> str:
    p, w, h = doc.p, doc.w, doc.h
    doc.defs.append(f'<radialGradient id="{p}-vig" cx=".5" cy=".5" r=".75"><stop offset=".55" stop-color="#000" stop-opacity="0"/>'
                    f'<stop offset="1" stop-color="#000" stop-opacity="{strength}"/></radialGradient>')
    return f'<rect width="{w}" height="{h}" fill="url(#{p}-vig)"/>'


def cinema_background(doc: Doc, glow: tuple[float, float, str] | None = None, grain_opacity: float = 0.06) -> tuple[str, str, str]:
    """Near-black panel with a soft light, vignette and grain. Returns (background, overlay, border)."""
    p, w, h = doc.p, doc.w, doc.h
    doc.defs.append(f'<linearGradient id="{p}-bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{INK2}"/>'
                    f'<stop offset="1" stop-color="{BLACK}"/></linearGradient>')
    bg = [f'<rect width="{w}" height="{h}" fill="url(#{p}-bg)"/>']
    if glow:
        gx, gy, color = glow
        doc.defs.append(f'<radialGradient id="{p}-gl"><stop offset="0" stop-color="{color}" stop-opacity=".16"/>'
                        f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></radialGradient>')
        bg.append(f'<ellipse cx="{gx}" cy="{gy}" rx="{w * .55:.0f}" ry="{h * .9:.0f}" fill="url(#{p}-gl)"/>')
    bg.append(vignette(doc, 0.5))  # under the content, so text near the corners stays crisp
    overlay = grain(doc, grain_opacity)
    border = f'<rect x=".75" y=".75" width="{w - 1.5}" height="{h - 1.5}" rx="17.5" fill="none" stroke="{BORDER}" stroke-width="1.5"/>'
    return "".join(bg), overlay, border


def panel(x, y, w, h, r=14, fill=PANEL, opacity=.75, stroke=BORDER) -> str:
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{fill}" '
            f'fill-opacity="{opacity}" stroke="{stroke}"/>')


def dot_grid(doc: Doc, spacing: int = 22, opacity: float = 0.07) -> str:
    p = doc.p
    doc.defs.append(f'<pattern id="{p}-grid" width="{spacing}" height="{spacing}" patternUnits="userSpaceOnUse">'
                    f'<circle cx="1.5" cy="1.5" r="1" fill="#cfe3ff"/></pattern>')
    return f'<rect width="{doc.w}" height="{doc.h}" fill="url(#{p}-grid)" opacity="{opacity}"/>'


def check_mark(x: float, y: float, s: float, color: str, width: float = 1.8, cls: str = "") -> str:
    """A drawn check mark (fonts here carry no check glyph); (x, y) is the top-left of an s-by-s box."""
    c = f' class="{cls}"' if cls else ""
    return (f'<path d="M{x + s * .16:.1f},{y + s * .55:.1f} L{x + s * .42:.1f},{y + s * .8:.1f} L{x + s * .86:.1f},{y + s * .24:.1f}" '
            f'fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"{c}/>')


def cross_mark(x: float, y: float, s: float, color: str, width: float = 1.8, cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return (f'<path d="M{x + s * .22:.1f},{y + s * .22:.1f} L{x + s * .78:.1f},{y + s * .78:.1f} M{x + s * .78:.1f},{y + s * .22:.1f} '
            f'L{x + s * .22:.1f},{y + s * .78:.1f}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round"{c}/>')
