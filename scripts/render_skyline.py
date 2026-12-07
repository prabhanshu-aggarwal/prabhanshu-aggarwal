#!/usr/bin/env python3
"""Render assets/skyline.svg, the animated Toronto skyline near the top of the README.

The picture is a small, honest model of an idempotent event consumer. Each event
has an ID, an arrival time and a destination window. The first time an ID arrives
it is accepted and its window lights up. If the same ID arrives again it is
recorded as a duplicate and the lit windows do not change. The drawing code only
reads the outcome of that logic, so the animation cannot disagree with the code:
every keyframe, every subtitle and the "windows lit" counter are computed from
handle_events() and lit_windows_at().

The output is a vector SVG animated with CSS keyframes (no JavaScript), so it stays
sharp on any screen and loops for visitors who scroll down later.

Render (writes assets/skyline.svg):
    python3 scripts/render_skyline.py

Test:
    python3 -m unittest discover -s tests

Reading guide:
    1. EVENT_STREAM, handle_events() and lit_windows_at()  - the whole behaviour.
    2. Scene data (buildings, windows, routes)             - what the picture contains.
    3. Drawing                                             - how it is painted.
"""
from __future__ import annotations

import argparse
import bisect
import math
import random
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from profile_kit import Doc, measure  # noqa: E402

# ============================================================================
# 1. Event handling: no drawing happens in this section
# ============================================================================


@dataclass(frozen=True)
class Event:
    event_id: str
    arrives_at: float  # seconds after the animation starts
    destination: str  # key into WINDOWS


# A short, fictional stream. "evt-1042" is delivered twice, like an at-least-once
# message queue redelivering after a timeout.
EVENT_STREAM: tuple[Event, ...] = (
    Event("evt-1041", 1.7, "harbourfront"),
    Event("evt-1042", 2.4, "financial-district"),
    Event("evt-1043", 3.1, "entertainment-district"),
    Event("evt-1042", 4.2, "financial-district"),  # redelivery
)


@dataclass(frozen=True)
class StreamOutcome:
    accepted: tuple[Event, ...]
    duplicates: tuple[Event, ...]


def handle_events(events: Iterable[Event]) -> StreamOutcome:
    """Accept the first arrival of each event ID; set aside every repeat."""
    seen_ids: set[str] = set()
    accepted: list[Event] = []
    duplicates: list[Event] = []
    for event in sorted(events, key=lambda e: e.arrives_at):
        if event.event_id in seen_ids:
            duplicates.append(event)  # already applied: do not apply again
            continue
        seen_ids.add(event.event_id)
        accepted.append(event)
    return StreamOutcome(tuple(accepted), tuple(duplicates))


def lit_windows_at(
    accepted: tuple[Event, ...], seconds: float
) -> frozenset[str]:
    """Windows lit at a moment in time, derived only from accepted events."""
    return frozenset(e.destination for e in accepted if e.arrives_at <= seconds)


# ============================================================================
# 2. Scene data
# ============================================================================

WIDTH, HEIGHT = 1080, 260  # the scene; the SVG adds TOP px of sky above it
TOP = 22
BAR_TOP, BAR_BOTTOM = 40, 62  # letterbox bars: slugline and timecode on top, subtitles below
WATERLINE = 198  # y of the shore; Lake Ontario fills everything below
SEED = 20261206  # fixed seed for every decorative random choice

TRAVEL_SECONDS = 1.1  # how long a signal takes to cross the waterfront
TRAIL_DOTS, TRAIL_STEP_SECONDS = 22, 0.016
CYCLE_SECONDS = 9.6  # the whole loop
FADE_START, FADE_END = 8.6, 9.3  # everything dims, then the stream replays

# Palette: ink-blue sky, slate buildings, icy teal signals, warm amber lights.
SKY_STOPS = ((0, (5, 9, 26)), (95, (11, 21, 50)), (WATERLINE, (31, 63, 94)))
WATER_TOP, WATER_BOTTOM = (16, 35, 64), (5, 9, 24)
FAR_COLOR, NEAR_COLOR = (29, 50, 84), (9, 16, 37)
TOWER_COLOR, TOWER_RIM = (47, 72, 112), (150, 222, 230)
TEAL, TEAL_BRIGHT = (112, 232, 222), (214, 255, 250)
AMBER = (255, 178, 74)


@dataclass(frozen=True)
class Window:
    x: float
    y: float
    w: float = 17
    h: float = 22

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2


WINDOWS: dict[str, Window] = {
    "harbourfront": Window(424, 154),
    "financial-district": Window(592, 134),
    "entertainment-district": Window(884, 112),
}

# Cubic Bezier control points. Each route starts off-screen on the left, hugs the
# shore for a while, and then climbs to its window in its own way.
ROUTES: dict[str, tuple[tuple[float, float], ...]] = {
    "harbourfront": ((-14, 186), (160, 201), (330, 182), (432.5, 165)),
    "financial-district": ((-14, 172), (210, 118), (440, 204), (600.5, 145)),
    "entertainment-district": ((-14, 190), (420, 203), (800, 197), (892.5, 123)),
}

# (x, width, height, style) measured up from WATERLINE. Far layer is plain blocks.
FAR_BUILDINGS = (
    (120, 50, 34), (176, 60, 40), (236, 44, 50), (284, 56, 62), (344, 60, 78),
    (404, 46, 92), (452, 70, 70), (524, 52, 100), (580, 60, 82), (640, 40, 64),
    (686, 60, 84), (750, 50, 96), (840, 56, 104), (900, 60, 118), (962, 48, 90),
    (1008, 52, 112), (1060, 40, 80),
)
NEAR_BUILDINGS = (
    (0, 64, 20, "flat"), (66, 44, 28, "flat"), (112, 70, 22, "step"),
    (186, 52, 32, "flat"), (240, 60, 30, "slant"), (304, 50, 48, "crown"),
    (356, 44, 64, "step"), (402, 66, 60, "flat"), (470, 40, 80, "spire"),
    (512, 56, 64, "crown"), (570, 64, 96, "slant"), (750, 28, 50, "flat"),
    (826, 40, 72, "flat"), (868, 54, 124, "step"), (924, 46, 92, "crown"),
    (972, 44, 108, "slant"), (1018, 38, 70, "step"), (1058, 30, 50, "flat"),
)
TOWER_X = 800
DOME = (650, 746, 36)  # x0, x1, height of the stadium dome beside the tower


# ============================================================================
# 3. Drawing
# ============================================================================


def _hex(c: tuple[int, ...]) -> str:
    return "#%02x%02x%02x" % tuple(c[:3])


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _pct(seconds: float) -> str:
    return f"{100 * _clamp01(seconds / CYCLE_SECONDS):.3f}%"


def _rect(x, y, w, h, color, alpha=1.0, extra="") -> str:
    a = f' opacity="{alpha:.2f}"' if alpha < 1 else ""
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{_hex(color)}"{a}{extra}/>'


def _line(x1, y1, x2, y2, color, alpha=1.0, width=1.0) -> str:
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{_hex(color)}" '
            f'stroke-opacity="{alpha:.2f}" stroke-width="{width}"/>')


def _poly(points, color) -> str:
    return f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in points)}" fill="{_hex(color)}"/>'


def _box_path(boxes) -> str:
    """Many small rectangles as one path: far fewer elements than one <rect> each."""
    return "".join(f"M{x:.1f},{y:.1f}h{w:.1f}v{h:.1f}h{-w:.1f}z" for x, y, w, h in boxes)


def _glow(doc: Doc, color: tuple[int, ...]) -> str:
    gid = f"sk-glow-{_hex(color)[1:]}"
    if gid not in "".join(doc.defs):
        doc.defs.append(f'<radialGradient id="{gid}"><stop offset="0" stop-color="{_hex(color)}" stop-opacity="1"/>'
                        f'<stop offset=".45" stop-color="{_hex(color)}" stop-opacity=".35"/>'
                        f'<stop offset="1" stop-color="{_hex(color)}" stop-opacity="0"/></radialGradient>')
    return gid


# ---- static scene -----------------------------------------------------------


def _top_of(building, x: float) -> float:
    bx, bw, bh, style = building
    if style == "slant":
        return WATERLINE - bh + 14 * (1 - (x - bx) / bw)
    return WATERLINE - bh


def _paint_sky(doc: Doc, rng: random.Random) -> str:
    span = WATERLINE + TOP
    stops = "".join(f'<stop offset="{(y + TOP) / span:.3f}" stop-color="{_hex(c)}"/>' for y, c in SKY_STOPS)
    doc.defs.append(f'<linearGradient id="sk-sky" gradientUnits="userSpaceOnUse" x1="0" y1="{-TOP}" x2="0" y2="{WATERLINE}">'
                    f'<stop offset="0" stop-color="{_hex(SKY_STOPS[0][1])}"/>{stops}</linearGradient>'
                    '<radialGradient id="sk-haze"><stop offset="0" stop-color="#22687c" stop-opacity=".42"/>'
                    '<stop offset="1" stop-color="#22687c" stop-opacity="0"/></radialGradient>')
    out = [f'<rect x="0" y="{-TOP}" width="{WIDTH}" height="{WATERLINE + TOP}" fill="url(#sk-sky)"/>',
           f'<ellipse cx="1010" cy="{WATERLINE - 37}" rx="450" ry="75" fill="url(#sk-haze)"/>']
    # Sparse stars, kept off the far-right skyline so the silhouette reads cleanly; a few twinkle.
    for i in range(64):
        x, y = rng.uniform(0, 1000), rng.uniform(-TOP + 4, 96)
        alpha = rng.randint(70, 190) / 255
        size = 1.0 if rng.random() < 0.8 else 1.6
        cls = ' class="sk-tw" style="animation-delay:%.1fs"' % rng.uniform(0, 4) if i % 5 == 0 else ""
        out.append(_rect(x, y, size, size, (190, 215, 240), alpha, cls))
    return "".join(out)


def _paint_far_layer() -> str:
    out = []
    for x, w, h in FAR_BUILDINGS:
        out.append(_rect(x, WATERLINE - h, w, h, FAR_COLOR))
        out.append(_rect(x, WATERLINE - h, w, 0.8, (70, 125, 150), 110 / 255))
    return "".join(out)


def _paint_building_shape(building) -> str:
    x, w, h, style = building
    top = WATERLINE - h
    rim = (80, 140, 165)
    if style == "slant":
        return (_poly([(x, WATERLINE), (x, top + 14), (x + w, top), (x + w, WATERLINE)], NEAR_COLOR)
                + _line(x, top + 14, x + w, top, rim, 150 / 255))
    out = [_rect(x, top, w, h, NEAR_COLOR), _rect(x, top, w, 0.8, rim, 130 / 255)]
    if style == "step":
        out += [_rect(x + w * 0.22, top - 14, w * 0.56, 14, NEAR_COLOR), _rect(x + w * 0.22, top - 14, w * 0.56, 0.8, rim, 130 / 255),
                _rect(x + w * 0.46, top - 24, w * 0.08, 10, NEAR_COLOR)]
    elif style == "crown":  # three stepped tiers, like a classic downtown office tower
        out += [_rect(x + w * 0.12, top - 7, w * 0.76, 7, NEAR_COLOR), _rect(x + w * 0.26, top - 13, w * 0.48, 6, NEAR_COLOR),
                _rect(x + w * 0.40, top - 19, w * 0.20, 6, NEAR_COLOR), _line(x + w * 0.12, top - 6.6, x + w * 0.26, top - 6.6, rim, 110 / 255, .5)]
    elif style == "spire":
        out += [_rect(x + w * 0.46, top - 18, w * 0.08, 18, NEAR_COLOR), _rect(x + w * 0.485, top - 28, w * 0.03, 10, NEAR_COLOR)]
    return "".join(out)


def _paint_near_layer(rng: random.Random) -> tuple[str, list[tuple[float, float]]]:
    """Paint buildings and their windows. Returns the SVG and centres of the warm lit windows."""
    sockets = [Window(w.x - 3, w.y - 3, w.w + 6, w.h + 6) for w in WINDOWS.values()]
    warm: list[tuple[float, float]] = []
    shapes, dim, lit, flicker = [], [], [], []
    for building in NEAR_BUILDINGS:
        shapes.append(_paint_building_shape(building))
        x, w, h, _ = building
        col = x + 4
        while col < x + w - 5:
            row = WATERLINE - h + 9
            while row < WATERLINE - 7:
                free = all(not (s.x < col + 2.4 and col < s.x + s.w and s.y < row + 3.6 and row < s.y + s.h) for s in sockets)
                if free and row > _top_of(building, col) + 6:
                    if rng.random() < 0.075:
                        (flicker if rng.random() < 0.18 else lit).append((col, row, 2.6, 3.8))
                        warm.append((col + 1.3, row + 1.9))
                    elif rng.random() < 0.55:
                        dim.append((col, row, 2.4, 3.6))
                row += 8
            col += 6
    out = "".join(shapes)
    out += f'<path d="{_box_path(dim)}" fill="#5f87af" fill-opacity=".10"/>'
    out += f'<path d="{_box_path(lit)}" fill="{_hex(AMBER)}" fill-opacity=".92"/>'
    out += f'<path d="{_box_path(flicker)}" fill="{_hex(AMBER)}" class="sk-fl"/>'
    return out, warm


def _paint_dome() -> str:
    x0, x1, h = DOME
    cx, half = (x0 + x1) / 2, (x1 - x0) / 2
    out = [f'<ellipse cx="{cx}" cy="{WATERLINE}" rx="{half}" ry="{h}" fill="#0f1b36"/>',
           f'<path d="M{x0},{WATERLINE} A{half},{h} 0 0 1 {x1},{WATERLINE}" fill="none" stroke="#64a5be" stroke-opacity=".59"/>']
    for k in (-0.5, 0.0, 0.5):  # roof ribs
        out.append(_line(cx + k * half, WATERLINE - h * math.sqrt(1 - k * k) + 1, cx + k * half * 1.25, WATERLINE, (60, 100, 135), 90 / 255, .5))
    out.append(_rect(x0 - 6, WATERLINE - 7, x1 - x0 + 12, 7, (12, 22, 46)))
    return "".join(out)


def _paint_tower(doc: Doc) -> str:
    tx, base = TOWER_X, WATERLINE
    body, rim = TOWER_COLOR, TOWER_RIM
    amber_glow = _glow(doc, AMBER)
    out = []
    # Concrete shaft: broad legs at the shore, slimming towards the main pod.
    shaft = [(tx - 18, base), (tx - 9, 165), (tx - 5.2, 130), (tx - 3.8, 102), (tx + 3.8, 102), (tx + 5.2, 130), (tx + 9, 165), (tx + 18, base)]
    out.append(_poly(shaft, body))
    out.append(f'<polyline points="{tx - 18},{base} {tx - 9},165 {tx - 5.2},130 {tx - 3.8},102" fill="none" stroke="{_hex(rim)}" stroke-opacity=".78"/>')
    # Main observation pod: flared underside, wide deck, glazed cap.
    out.append(_poly([(tx - 9, 103), (tx - 25, 92), (tx + 25, 92), (tx + 9, 103)], (36, 56, 94)))
    out.append(_poly([(tx - 28, 92), (tx - 28, 81), (tx + 28, 81), (tx + 28, 92)], body))
    out.append(_poly([(tx - 24, 81), (tx - 15, 73), (tx + 15, 73), (tx + 24, 81)], (70, 102, 148)))
    out.append(_rect(tx - 6, 67, 12, 6, body))
    out.append(f'<polyline points="{tx - 28},81 {tx - 24},81 {tx - 15},73 {tx - 6},73" fill="none" stroke="{_hex(rim)}" stroke-opacity=".73"/>')
    out.append(_line(tx - 9, 103, tx - 25, 92, rim, 120 / 255))
    out.append(f'<path d="{_box_path([(tx + k - 0.8, 85.2, 2, 3.2) for k in range(-22, 23, 4)])}" fill="{_hex(AMBER)}"/>')
    out.append(f'<circle cx="{tx}" cy="86" r="34" fill="url(#{amber_glow})" opacity=".26"/>')
    # Slim mast, secondary SkyPod, and the long antenna with a warm beacon.
    out.append(_poly([(tx - 3.2, 67), (tx - 2.2, 54), (tx + 2.2, 54), (tx + 3.2, 67)], body))
    out.append(f'<ellipse cx="{tx}" cy="49" rx="7" ry="4.5" fill="#486896"/>')
    out.append(_line(tx - 6.5, 47.5, tx - 3, 44.8, rim, 170 / 255))
    out.append(_poly([(tx - 1.7, 46), (tx - 0.6, 12), (tx + 0.6, 12), (tx + 1.7, 46)], (122, 162, 200)))
    out.append(f'<g class="sk-beacon"><circle cx="{tx}" cy="12.5" r="9" fill="url(#{amber_glow})" opacity=".6"/>'
               f'<circle cx="{tx}" cy="12.5" r="2" fill="{_hex(AMBER)}"/></g>')
    return "".join(out)


def _paint_water(doc: Doc, rng: random.Random, warm: list[tuple[float, float]]) -> str:
    doc.defs.append(f'<linearGradient id="sk-water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{_hex(WATER_TOP)}"/>'
                    f'<stop offset="1" stop-color="{_hex(WATER_BOTTOM)}"/></linearGradient>')
    out = [f'<rect x="0" y="{WATERLINE}" width="{WIDTH}" height="{HEIGHT - WATERLINE}" fill="url(#sk-water)"/>',
           _rect(0, WATERLINE - 1.5, WIDTH, 3, (36, 58, 90))]  # quay edge
    lamps, lamp_refl = [], []
    for x in range(18, WIDTH, 38):  # quay lamps and their reflections
        lamps.append(f'<circle cx="{x}" cy="{WATERLINE - 1.2}" r="1.1" fill="{_hex(AMBER)}" opacity=".9"/>')
        for dy, ln in ((6, 4), (11, 3)):
            lamp_refl.append((x - ln / 2, WATERLINE + dy - .5, ln, 1))
    out += lamps
    out.append(f'<path d="{_box_path(lamp_refl)}" fill="{_hex(AMBER)}" fill-opacity=".35"/>')
    ripples = []
    for _ in range(46):  # faint ripples
        x, y, ln = rng.uniform(0, WIDTH), rng.uniform(WATERLINE + 6, HEIGHT - 4), rng.uniform(8, 30)
        ripples.append((x, y, ln, .6))
    out.append(f'<path d="{_box_path(ripples)}" fill="#507da5" fill-opacity=".14"/>')
    sil = []
    for x, w, h, _ in NEAR_BUILDINGS:  # broken silhouette reflections
        for _ in range(max(2, int(w / 7))):
            px, py, ln = x + rng.uniform(0, w), WATERLINE + rng.uniform(4, 6 + h * 0.34), rng.uniform(5, 15)
            sil.append((px, py - .5, ln, 1))
    out.append(f'<path d="{_box_path(sil)}" fill="#22385c" fill-opacity=".47"/>')
    refl = {120: [], 80: [], 45: []}
    for px, _ in warm[::2]:  # reflections of the warm windows
        for dy, ln, alpha in ((10, 7, 120), (17, 5, 80), (25, 3, 45)):
            ox = rng.uniform(-2, 2)
            refl[alpha].append((px - ln / 2 + ox, WATERLINE + dy - .5, ln, 1))
    for alpha, boxes in refl.items():
        out.append(f'<path d="{_box_path(boxes)}" fill="{_hex(AMBER)}" fill-opacity="{alpha / 255:.2f}"/>')
    for k, (dy, ln, alpha) in enumerate(((6, 22, 130), (13, 18, 110), (21, 14, 90), (30, 10, 70), (41, 7, 50), (53, 4, 35))):
        ox = (-3, 4, -2, 3, -1, 2)[k]  # tower reflection, broken into dashes
        out.append(_rect(TOWER_X - ln / 2 + ox, WATERLINE + dy - .5, ln, 1, AMBER, alpha / 255))
        out.append(_rect(TOWER_X - 2 + ox, WATERLINE + dy + 1.5, 4, 1, (110, 150, 195), alpha / 510))
    return "".join(out)


def _paint_sockets() -> str:
    # dark sockets: the destinations are findable before they light
    return "".join(f'<rect x="{w.x}" y="{w.y}" width="{w.w}" height="{w.h}" rx="1.5" fill="#162544" stroke="#3a6084"/>'
                   for w in WINDOWS.values())


# ---- moving parts -------------------------------------------------------------


class Route:
    """A cubic Bezier sampled by arc length, so signals move at an even pace."""

    def __init__(self, points) -> None:
        self.points = points
        samples = [self._bezier(i / 300) for i in range(301)]
        self.lengths = [0.0]
        for a, b in zip(samples, samples[1:]):
            self.lengths.append(self.lengths[-1] + math.dist(a, b))
        self.samples = samples

    def _bezier(self, u: float) -> tuple[float, float]:
        p0, p1, p2, p3 = self.points
        k = 1 - u
        return tuple(k**3 * a + 3 * k * k * u * b + 3 * k * u * u * c + u**3 * d for a, b, c, d in zip(p0, p1, p2, p3))

    def point_at(self, fraction: float) -> tuple[float, float]:
        target = _clamp01(fraction) * self.lengths[-1]
        i = min(bisect.bisect_left(self.lengths, target), len(self.samples) - 1)
        return self.samples[i]


ROUTE_PATHS = {name: Route(points) for name, points in ROUTES.items()}


def _hold(on_at: float, rise: float, value: float = 1.0) -> str:
    """Keyframes: hidden until on_at, fade in over `rise`, hold, then dim with the rest of the scene."""
    return (f"0%,{_pct(on_at)}{{opacity:0}}{_pct(on_at + rise)},{_pct(FADE_START)}{{opacity:{value}}}"
            f"{_pct(FADE_END)},100%{{opacity:0}}")


def _signal_keyframes(name: str, event: Event) -> str:
    """Motion of one signal along its route, sampled from the same easing the scene uses."""
    route = ROUTE_PATHS[event.destination]
    depart = event.arrives_at - TRAVEL_SECONDS
    frames = [f"0%,{_pct(depart - 0.001)}{{opacity:0;transform:translate({route.point_at(0)[0]:.1f}px,{route.point_at(0)[1]:.1f}px)}}"]
    steps = 26
    for i in range(steps + 1):
        progress = i / steps
        x, y = route.point_at(math.sin(progress * math.pi / 2))  # fast entry, soft landing
        frames.append(f"{_pct(depart + progress * TRAVEL_SECONDS)}{{opacity:1;transform:translate({x:.1f}px,{y:.1f}px)}}")
    x, y = route.point_at(1)
    frames.append(f"{_pct(event.arrives_at + 0.12)},100%{{opacity:0;transform:translate({x:.1f}px,{y:.1f}px)}}")
    return f"@keyframes {name}{{{''.join(frames)}}}"


def _draw_signal(doc: Doc, key: str, event: Event, is_duplicate: bool) -> str:
    name = f"sk-sig-{key}"
    doc.css.append(_signal_keyframes(name, event))
    doc.css.append(f".{name}{{animation:{name} {CYCLE_SECONDS}s linear infinite both}}")
    teal_glow = _glow(doc, TEAL)
    out = []
    if is_duplicate:  # a dotted guide shows that the repeat takes the very same route
        route = ROUTE_PATHS[event.destination]
        depart = event.arrives_at - TRAVEL_SECONDS
        guide = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="1.5"/>' for x, y in (route.point_at(i / 40) for i in range(41)))
        doc.css.append(f"@keyframes {name}-g{{0%,{_pct(depart)}{{opacity:0}}{_pct(depart + .15)},{_pct(event.arrives_at)}{{opacity:.37}}"
                       f"{_pct(event.arrives_at + .34)},100%{{opacity:0}}}}.{name}-g{{animation:{name}-g {CYCLE_SECONDS}s linear infinite both}}")
        out.append(f'<g class="{name}-g" fill="{_hex(AMBER)}">{guide}</g>')
    for k in range(TRAIL_DOTS, 0, -1):  # the trail: copies of the head, each a little later and fainter
        strength = 1 - k / (TRAIL_DOTS + 1)
        out.append(f'<g class="{name}" style="animation-delay:{k * TRAIL_STEP_SECONDS:.3f}s"><circle r="{1.6 + 4.4 * strength:.1f}" '
                   f'fill="{_hex(TEAL)}" fill-opacity="{0.47 * strength:.2f}"/></g>')
    head = [f'<circle r="20" fill="url(#{teal_glow})" opacity=".7"/>', f'<circle r="6" fill="{_hex(TEAL_BRIGHT)}"/>']
    if is_duplicate:  # the amber outline that marks a repeat
        head.append(f'<circle r="10.6" fill="none" stroke="{_hex(AMBER)}" stroke-width="2.6"/>')
    out.append(f'<g class="{name}">{"".join(head)}</g>')
    return "".join(out)


def _draw_lit_window(doc: Doc, key: str, window: Window, arrives_at: float) -> str:
    teal_glow = _glow(doc, TEAL)
    a = arrives_at
    cx, cy = window.center
    n = f"sk-win-{key}"
    css = [
        f"@keyframes {n}-on{{{_hold(a, 0.16)}}}",
        f"@keyframes {n}-flash{{0%,{_pct(a - .001)}{{opacity:0}}{_pct(a)}{{opacity:.55}}{_pct(a + .55)},100%{{opacity:0}}}}",
        f"@keyframes {n}-glow{{0%,{_pct(a - .001)}{{opacity:0}}{_pct(a)}{{opacity:.35}}{_pct(a + .16)}{{opacity:.81}}{_pct(a + .55)},{_pct(FADE_START)}{{opacity:.56}}{_pct(FADE_END)},100%{{opacity:0}}}}",
        f"@keyframes {n}-ring{{0%,{_pct(a - .001)}{{opacity:0;transform:scale(1)}}{_pct(a)}{{opacity:.82;transform:scale(1)}}"
        f"{_pct(a + .55)},100%{{opacity:0;transform:scale({(window.w + 30) / (window.w + 4):.3f},{(window.h + 30) / (window.h + 4):.3f})}}}}",
        f"@keyframes {n}-refl{{{_hold(a + .12, .40)}}}",
    ]
    for part in ("on", "flash", "glow", "ring", "refl"):
        css.append(f".{n}-{part}{{animation:{n}-{part} {CYCLE_SECONDS}s linear infinite both}}")
    css.append(f".{n}-ring{{transform-box:fill-box;transform-origin:center}}")
    doc.css.append("".join(css))
    refl = "".join(f'<rect x="{cx - ln / 2 + ox:.1f}" y="{WATERLINE + dy - 1:.1f}" width="{ln}" height="2" fill="{_hex(TEAL)}" fill-opacity="{alpha / 255:.2f}"/>'
                   for dy, ln, alpha, ox in ((9, 20, 235, 0), (17, 15, 180, -4), (26, 11, 130, 3), (36, 7, 85, -2), (47, 4, 50, 1)))
    return (
        f'<circle class="{n}-glow" cx="{cx}" cy="{cy}" r="32" fill="url(#{teal_glow})"/>'
        f'<g class="{n}-on"><rect x="{window.x}" y="{window.y}" width="{window.w}" height="{window.h}" rx="2" fill="{_hex(TEAL)}"/>'
        f'<path d="M{cx},{window.y + 1.5}V{window.y + window.h - 1.5}M{window.x + 1.5},{cy}H{window.x + window.w - 1.5}" stroke="#28787f" stroke-opacity=".45"/></g>'
        f'<rect class="{n}-flash" x="{window.x}" y="{window.y}" width="{window.w}" height="{window.h}" rx="2" fill="#fff"/>'
        f'<rect class="{n}-ring" x="{window.x - 2}" y="{window.y - 2}" width="{window.w + 4}" height="{window.h + 4}" rx="4" fill="none" '
        f'stroke="{_hex(TEAL)}" stroke-width="1.5" vector-effect="non-scaling-stroke"/>'
        f'<g class="{n}-refl">{refl}</g>'
    )


def _draw_duplicate_marker(doc: Doc, key: str, event: Event) -> str:
    """Amber outline on a window that is already lit. The window itself does not change."""
    amber_glow = _glow(doc, AMBER)
    a = event.arrives_at
    window = WINDOWS[event.destination]
    cx, cy = window.center
    pad = 4.2
    n = f"sk-dup-{key}"
    doc.css.append(
        f"@keyframes {n}{{0%,{_pct(a - .001)}{{opacity:0}}{_pct(a + .08)},{_pct(a + .70)}{{opacity:1}}{_pct(a + 1.15)},100%{{opacity:0}}}}"
        f"@keyframes {n}-ring{{0%,{_pct(a - .001)}{{opacity:0;transform:scale(1)}}{_pct(a)}{{opacity:.86;transform:scale(1)}}"
        f"{_pct(a + .75)},100%{{opacity:0;transform:scale({(window.w + 2 * pad + 34) / (window.w + 2 * pad):.3f},{(window.h + 2 * pad + 34) / (window.h + 2 * pad):.3f})}}}}"
        f".{n}{{animation:{n} {CYCLE_SECONDS}s linear infinite both}}.{n}-ring{{animation:{n}-ring {CYCLE_SECONDS}s linear infinite both;transform-box:fill-box;transform-origin:center}}"
    )
    box = f'x="{window.x - pad}" y="{window.y - pad}" width="{window.w + 2 * pad}" height="{window.h + 2 * pad}"'
    return (f'<g class="{n}"><circle cx="{cx}" cy="{cy}" r="38" fill="url(#{amber_glow})" opacity=".34"/>'
            f'<rect {box} rx="3.5" fill="none" stroke="{_hex(AMBER)}" stroke-width="2.6"/></g>'
            f'<rect class="{n}-ring" {box} rx="4" fill="none" stroke="{_hex(AMBER)}" stroke-width="1.8" vector-effect="non-scaling-stroke"/>')


NUMBER_WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def _say(n: int) -> str:
    return NUMBER_WORDS[n] if n < len(NUMBER_WORDS) else str(n)


def _plural(n: int, word: str) -> str:
    return f"{_say(n).capitalize()} {word}{'' if n == 1 else 's'}"


def subtitles(outcome: StreamOutcome) -> list[tuple[float, float, list[tuple[str, str]]]]:
    """What the subtitles say and when, derived from the consumer's own outcome.
    Each entry is (start, end, segments); a segment is (text, kind) with kind id/dup/plain."""
    events = sorted([(e, False) for e in outcome.accepted] + [(e, True) for e in outcome.duplicates], key=lambda t: t[0].arrives_at)
    lit = lit_windows_at(outcome.accepted, float("inf"))
    summary_at = events[-1][0].arrives_at + 1.6
    lines = [(0.0, events[0][0].arrives_at, [(f"{_plural(len(events), 'delivery').replace('ys', 'ies')} heading for the waterfront.", "plain")])]
    for i, (event, dup) in enumerate(events):
        end = events[i + 1][0].arrives_at if i + 1 < len(events) else summary_at
        place = event.destination.replace("-", " ")
        if dup:
            lines.append((event.arrives_at, end, [(event.event_id, "dup"), (" arrives again. Already applied, so it's skipped.", "plain")]))
        else:
            lines.append((event.arrives_at, end, [(event.event_id, "id"), (f" reaches the {place}. Applied.", "plain")]))
    summary = (f"{_plural(len(events), 'delivery').replace('ys', 'ies')}. {_plural(len(lit), 'window')} lit. "
               f"{_plural(len(outcome.duplicates), 'duplicate')} skipped.")
    lines.append((summary_at, FADE_END, [(summary, "plain")]))
    return lines


def _window_css(name: str, start: float, end: float, first: bool = False) -> str:
    if first:  # visible from the very start of the loop, and again after the scene dims
        return (f"@keyframes {name}{{0%,{_pct(end - .001)}{{opacity:1}}{_pct(end)},{_pct(FADE_END)}{{opacity:0}}"
                f"{_pct(FADE_END + .001)},100%{{opacity:1}}}}.{name}{{animation:{name} {CYCLE_SECONDS}s linear infinite both}}")
    return (f"@keyframes {name}{{0%,{_pct(start - .001)}{{opacity:0}}{_pct(start)},{_pct(end - .001)}{{opacity:1}}{_pct(end)},100%{{opacity:0}}}}"
            f".{name}{{animation:{name} {CYCLE_SECONDS}s linear infinite both}}")


def _draw_bars(doc: Doc, outcome: StreamOutcome, w: float, h: float) -> str:
    out = [f'<rect width="{w}" height="{BAR_TOP}" fill="#020306"/>', f'<rect y="{h - BAR_BOTTOM}" width="{w}" height="{BAR_BOTTOM}" fill="#020306"/>']
    # stream monitor: what is being consumed, and by what
    out.append(f'<circle cx="30" cy="20.5" r="4.5" fill="#ff5a5f" class="sk-live"/>')
    out.append(doc.text(42, 25, "LIVE", "mb", 11, "#ff5a5f", ls=2.5))
    label = "stream: city.windows"
    out.append(doc.text(92, 25.5, label, "m", 13, "#f4ead6"))
    out.append(doc.text(92 + measure(label, "m", 13) + 18, 25.5, "consumer: idempotent · Toronto waterfront", "m", 13, "#8f9bb8"))
    doc.css.append("@keyframes sk-live{0%,100%{opacity:1}50%{opacity:.25}}.sk-live{animation:sk-live 1.6s ease-in-out infinite}")
    # timecode: seconds change once a second, frames run at 24 per second
    tc_x = w - 24
    whole = int(CYCLE_SECONDS) + 1
    for sec in range(whole):
        n = f"sk-s{sec}"
        end = min(sec + 1, CYCLE_SECONDS)
        doc.css.append(f"@keyframes {n}{{0%,{_pct(sec - .0001) if sec else '0%'}{{opacity:{1 if sec == 0 else 0}}}{_pct(sec)},{_pct(end - .001)}{{opacity:1}}"
                       f"{_pct(end)},100%{{opacity:0}}}}.{n}{{animation:{n} {CYCLE_SECONDS}s linear infinite both}}")
    frames_w = measure("00", "m", 13)
    for sec in range(whole):
        out.append(doc.text(tc_x - frames_w, 25.5, f"00:00:{sec:02d}:", "m", 13, "#d6dbe8", anchor="end", cls=f"sk-s{sec}" + (" sk-rest-hidden" if sec else "")))
    for f in range(24):
        out.append(doc.text(tc_x, 25.5, f"{f:02d}", "m", 13, "#d6dbe8", anchor="end", cls="sk-fr" + (" sk-rest-hidden" if f else ""),
                            style=f"animation-delay:{-(1 - f / 24):.4f}s"))
    doc.css.append("@keyframes sk-fr{0%,4.1666%{opacity:1}4.1667%,100%{opacity:0}}.sk-fr{animation:sk-fr 1s linear infinite}")
    tc_w = measure("00:00:00:00", "m", 13)
    # the counter: computed from lit_windows_at() at every moment something arrives
    events = sorted(outcome.accepted + outcome.duplicates, key=lambda e: e.arrives_at)
    states = []
    for t in [0.0] + [e.arrives_at for e in events]:
        count = len(lit_windows_at(outcome.accepted, t))
        if not states or states[-1][1] != count:
            states.append((t, count))
    total = len(WINDOWS)
    cx = tc_x - tc_w - 26
    out.append(f'<line x1="{cx + 13}" y1="13" x2="{cx + 13}" y2="29" stroke="#2a3348"/>')
    for i, (t, count) in enumerate(states):
        end = states[i + 1][0] if i + 1 < len(states) else None
        n = f"sk-cnt{i}"
        if end is None:
            doc.css.append(f"@keyframes {n}{{0%,{_pct(t - .001)}{{opacity:0}}{_pct(t)},{_pct(FADE_END)}{{opacity:1}}{_pct(FADE_END + .001)},100%{{opacity:0}}}}"
                           f".{n}{{animation:{n} {CYCLE_SECONDS}s linear infinite both}}")
        else:
            doc.css.append(_window_css(n, t, end, first=(t == 0)))
        out.append(doc.text(cx, 25, f"WINDOWS LIT {count}/{total}", "mb", 10.5, "#ffb547" if count else "#5f6a85", anchor="end", ls=1.6,
                            cls=n if end is None else f"{n} sk-rest-hidden"))
    # subtitles
    lines = subtitles(outcome)
    for i, (start, end, segments) in enumerate(lines):
        n = f"sk-sub{i}"
        doc.css.append(_window_css(n, start, end, first=(i == 0)))
        # SVG drops leading spaces inside <text>, so the gap after an event ID is explicit
        space = measure(" ", "sb", 17)
        pieces = [(t.lstrip(), kind, space if t.startswith(" ") else 0.0) for t, kind in segments]
        widths = [lead + measure(t, "mb" if kind != "plain" else "sb", 17) for t, kind, lead in pieces]
        x = w / 2 - sum(widths) / 2
        parts = []
        for (t, kind, lead), wd in zip(pieces, widths):
            color = {"id": "#6ee7d8", "dup": "#ffb547"}.get(kind, "#f4ead6")
            parts.append(doc.text(x + lead, h - 25, t, "mb" if kind != "plain" else "sb", 17, color))
            x += wd
        last = i == len(lines) - 1
        out.append(f'<g class="{n}{"" if last else " sk-rest-hidden"}">{"".join(parts)}</g>')
    return "".join(out)


def build_svg(outcome: StreamOutcome) -> str:
    rng = random.Random(SEED)
    w, h = WIDTH, BAR_TOP + TOP + HEIGHT + BAR_BOTTOM
    accepted_ids = ", ".join(f"{e.event_id} to {e.destination}" for e in outcome.accepted)
    duplicate_ids = ", ".join(f"{e.event_id} again to {e.destination}" for e in outcome.duplicates)
    doc = Doc("sk", w, h, "An idempotent consumer, drawn as Toronto's skyline",
              "Animated Toronto skyline at dusk with the CN Tower, seen across Lake Ontario. Teal signals travel in from the left "
              f"along the waterfront and each lights a window ({accepted_ids}). A repeat delivery ({duplicate_ids}) arrives with an "
              "amber outline at a window that is already lit, and nothing changes. Framed like a live stream monitor: "
              "stream city.windows, idempotent consumer; a timecode runs; captions narrate each event as applied or skipped; "
              "and a windows-lit counter stays at the same number after the duplicate.")
    doc.css.append(
        # Without animation (reduced motion, static renderers) the picture rests on its final frame:
        # windows lit, log printed, counter at its last value, no signals in flight.
        "[class^=sk-sig],[class*=-flash],[class*=-ring],[class^=sk-dup],.sk-rest-hidden{opacity:0}"
        "@keyframes sk-tw{0%,100%{opacity:.2}50%{opacity:.95}}.sk-tw{animation:sk-tw 3.6s ease-in-out infinite}"
        "@keyframes sk-fl{0%,100%{fill-opacity:.95}40%{fill-opacity:.25}55%{fill-opacity:.95}}.sk-fl{animation:sk-fl 4.2s ease-in-out infinite}"
        "@keyframes sk-beacon{0%,100%{opacity:.35}50%{opacity:1}}.sk-beacon{animation:sk-beacon 2.2s ease-in-out infinite}"
    )
    scene = [_paint_sky(doc, rng), _paint_far_layer()]
    near, warm = _paint_near_layer(rng)
    scene += [near, _paint_dome(), _paint_tower(doc), _paint_water(doc, rng, warm), _paint_sockets()]
    arrival_of = {e.destination: e.arrives_at for e in outcome.accepted}
    for i, destination in enumerate(sorted(lit_windows_at(outcome.accepted, float("inf")), key=arrival_of.get)):
        scene.append(_draw_lit_window(doc, str(i), WINDOWS[destination], arrival_of[destination]))
    for i, event in enumerate(outcome.duplicates):
        scene.append(_draw_duplicate_marker(doc, str(i), event))
    for i, event in enumerate(outcome.accepted):
        scene.append(_draw_signal(doc, f"a{i}", event, False))
    for i, event in enumerate(outcome.duplicates):
        scene.append(_draw_signal(doc, f"d{i}", event, True))
    doc.body.append(f'<g transform="translate(0,{BAR_TOP + TOP})">{"".join(scene)}</g>')
    doc.body.append(_draw_bars(doc, outcome, w, h))
    border = (f'<rect x=".75" y=".75" width="{w - 1.5}" height="{h - 1.5}" rx="19" fill="none" stroke="#1f2a42" stroke-width="1.5"/>')
    return doc.render(border=border, clip_radius=19.5)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent.parent / "assets" / "skyline.svg")
    args = parser.parse_args()

    outcome = handle_events(EVENT_STREAM)
    for event in outcome.accepted:
        print(f"accepted   {event.event_id} -> {event.destination} at {event.arrives_at:.1f}s")
    for event in outcome.duplicates:
        print(f"duplicate  {event.event_id} -> {event.destination} at {event.arrives_at:.1f}s (ignored)")

    svg = build_svg(outcome)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(svg, encoding="utf-8")
    print(f"wrote {args.output} ({len(svg) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
