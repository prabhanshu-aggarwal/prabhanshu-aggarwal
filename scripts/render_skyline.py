#!/usr/bin/env python3
"""Render assets/toronto-stream.gif, the animated skyline at the top of the README.

The picture is a small, honest model of an idempotent event consumer. Each event
has an ID, an arrival time and a destination window. The first time an ID arrives
it is accepted and its window lights up. If the same ID arrives again it is
recorded as a duplicate and the lit windows do not change. The drawing code only
reads the outcome of that logic, so the animation cannot disagree with the code.

Install:
    python3 -m pip install pillow

Render (writes assets/toronto-stream.gif):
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
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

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

WIDTH, HEIGHT = 1080, 260
WATERLINE = 198  # y of the shore; Lake Ontario fills everything below
SUPERSAMPLE = 2  # draw at 2x, then shrink for smooth edges
SEED = 20261206  # fixed seed for every decorative random choice

FPS = 20
TRAVEL_SECONDS = 1.1  # how long a signal takes to cross the waterfront
TRAIL_STEPS, TRAIL_STEP_SECONDS = 30, 0.012
TRAIL_FADE_SECONDS = 0.34
END_SECONDS = max(e.arrives_at for e in EVENT_STREAM) + 1.1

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


def _s(value: float) -> float:
    return value * SUPERSAMPLE


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _mix(c1: tuple[int, ...], c2: tuple[int, ...], t: float) -> tuple[int, ...]:
    return tuple(round(_lerp(a, b, t)) for a, b in zip(c1, c2))


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _poly(draw: ImageDraw.ImageDraw, points, fill) -> None:
    draw.polygon([(_s(x), _s(y)) for x, y in points], fill=fill)


def _rect(draw: ImageDraw.ImageDraw, x0, y0, x1, y1, fill) -> None:
    draw.rectangle([_s(x0), _s(y0), _s(x1), _s(y1)], fill=fill)


def _circle(draw: ImageDraw.ImageDraw, x, y, r, fill=None, outline=None, width=1) -> None:
    draw.ellipse([_s(x - r), _s(y - r), _s(x + r), _s(y + r)], fill=fill, outline=outline, width=width)


def _glow(frame: Image.Image, x: float, y: float, radius: float, color, strength: float) -> None:
    """Soft light: a blurred disc blended onto the frame."""
    if strength <= 0.01:
        return
    r = _s(radius)
    size = int(r * 3)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse(
        [size / 2 - r * 0.5, size / 2 - r * 0.5, size / 2 + r * 0.5, size / 2 + r * 0.5],
        fill=int(255 * min(1.0, strength)),
    )
    mask = mask.filter(ImageFilter.GaussianBlur(r * 0.42))
    frame.paste(Image.new("RGB", (size, size), color), (int(_s(x) - size / 2), int(_s(y) - size / 2)), mask)


# ---- static scene -----------------------------------------------------------


def _paint_sky(frame: Image.Image, draw: ImageDraw.ImageDraw, rng: random.Random) -> None:
    for row in range(int(_s(WATERLINE))):
        y = row / SUPERSAMPLE
        for (y0, c0), (y1, c1) in zip(SKY_STOPS, SKY_STOPS[1:]):
            if y0 <= y <= y1:
                color = _mix(c0, c1, (y - y0) / (y1 - y0))
                break
        draw.line([(0, row), (_s(WIDTH), row)], fill=color)
    # A teal haze where the lake meets the city, strongest behind the downtown cluster.
    haze = Image.radial_gradient("L").resize((int(_s(900)), int(_s(150))))
    haze = haze.point(lambda v: int(max(0, 255 - v) * 0.42))
    frame.paste(Image.new("RGB", haze.size, (34, 104, 124)), (int(_s(560)), int(_s(WATERLINE - 112))), haze)
    # Sparse stars, kept off the far-right skyline so the silhouette reads cleanly.
    for _ in range(46):
        x, y = rng.uniform(0, 1000), rng.uniform(4, 96)
        alpha = rng.randint(70, 190)
        size = 1.0 if rng.random() < 0.8 else 1.6
        draw.rectangle([_s(x), _s(y), _s(x + size), _s(y + size)], fill=(190, 215, 240, alpha))


def _top_of(building, x: float) -> float:
    bx, bw, bh, style = building
    if style == "slant":
        return WATERLINE - bh + 14 * (1 - (x - bx) / bw)
    return WATERLINE - bh


def _paint_far_layer(draw: ImageDraw.ImageDraw) -> None:
    for x, w, h in FAR_BUILDINGS:
        _rect(draw, x, WATERLINE - h, x + w, WATERLINE, FAR_COLOR)
        _rect(draw, x, WATERLINE - h, x + w, WATERLINE - h + 0.8, (70, 125, 150, 110))


def _paint_building_shape(draw: ImageDraw.ImageDraw, building) -> None:
    x, w, h, style = building
    top = WATERLINE - h
    if style == "slant":
        _poly(draw, [(x, WATERLINE), (x, top + 14), (x + w, top), (x + w, WATERLINE)], NEAR_COLOR)
        draw.line([(_s(x), _s(top + 14)), (_s(x + w), _s(top))], fill=(80, 140, 165, 150), width=2)
        return
    _rect(draw, x, top, x + w, WATERLINE, NEAR_COLOR)
    _rect(draw, x, top, x + w, top + 0.8, (80, 140, 165, 130))
    if style == "step":
        _rect(draw, x + w * 0.22, top - 14, x + w * 0.78, top, NEAR_COLOR)
        _rect(draw, x + w * 0.22, top - 14, x + w * 0.78, top - 13.2, (80, 140, 165, 130))
        _rect(draw, x + w * 0.46, top - 24, x + w * 0.54, top - 14, NEAR_COLOR)
    elif style == "crown":  # three stepped tiers, like a classic downtown office tower
        _rect(draw, x + w * 0.12, top - 7, x + w * 0.88, top, NEAR_COLOR)
        _rect(draw, x + w * 0.26, top - 13, x + w * 0.74, top - 7, NEAR_COLOR)
        _rect(draw, x + w * 0.40, top - 19, x + w * 0.60, top - 13, NEAR_COLOR)
        draw.line([(_s(x + w * 0.12), _s(top - 6.6)), (_s(x + w * 0.26), _s(top - 6.6))], fill=(80, 140, 165, 110), width=1)
    elif style == "spire":
        _rect(draw, x + w * 0.46, top - 18, x + w * 0.54, top, NEAR_COLOR)
        _rect(draw, x + w * 0.485, top - 28, x + w * 0.515, top - 18, NEAR_COLOR)


def _paint_near_layer(draw: ImageDraw.ImageDraw, rng: random.Random) -> list[tuple[float, float]]:
    """Paint buildings and their windows. Returns centres of the warm lit windows."""
    sockets = [Window(w.x - 3, w.y - 3, w.w + 6, w.h + 6) for w in WINDOWS.values()]
    warm: list[tuple[float, float]] = []
    for building in NEAR_BUILDINGS:
        _paint_building_shape(draw, building)
        x, w, h, _ = building
        col = x + 4
        while col < x + w - 5:
            row = WATERLINE - h + 9
            while row < WATERLINE - 7:
                free = all(not (s.x < col + 2.4 and col < s.x + s.w and s.y < row + 3.6 and row < s.y + s.h) for s in sockets)
                if free and row > _top_of(building, col) + 6:
                    if rng.random() < 0.075:
                        _rect(draw, col, row, col + 2.6, row + 3.8, (*AMBER, 235))
                        warm.append((col + 1.3, row + 1.9))
                    elif rng.random() < 0.55:
                        _rect(draw, col, row, col + 2.4, row + 3.6, (95, 135, 175, 26))
                row += 8
            col += 6
    return warm


def _paint_dome(draw: ImageDraw.ImageDraw) -> None:
    x0, x1, h = DOME
    cx, half = (x0 + x1) / 2, (x1 - x0) / 2
    draw.ellipse([_s(x0), _s(WATERLINE - h), _s(x1), _s(WATERLINE + h)], fill=(15, 27, 54))
    draw.arc([_s(x0), _s(WATERLINE - h), _s(x1), _s(WATERLINE + h)], 180, 360, fill=(100, 165, 190, 150), width=2)
    for k in (-0.5, 0.0, 0.5):  # roof ribs
        draw.line([(_s(cx + k * half), _s(WATERLINE - h * math.sqrt(1 - k * k) + 1)), (_s(cx + k * half * 1.25), _s(WATERLINE))],
                  fill=(60, 100, 135, 90), width=1)
    _rect(draw, x0 - 6, WATERLINE - 7, x1 + 6, WATERLINE, (12, 22, 46))


def _paint_tower(frame: Image.Image, draw: ImageDraw.ImageDraw) -> None:
    tx, base = TOWER_X, WATERLINE
    body, rim = TOWER_COLOR, TOWER_RIM
    # Concrete shaft: broad legs at the shore, slimming towards the main pod.
    shaft = [(tx - 18, base), (tx - 9, 165), (tx - 5.2, 130), (tx - 3.8, 102), (tx + 3.8, 102), (tx + 5.2, 130), (tx + 9, 165), (tx + 18, base)]
    _poly(draw, shaft, body)
    draw.line([(_s(tx - 18), _s(base)), (_s(tx - 9), _s(165)), (_s(tx - 5.2), _s(130)), (_s(tx - 3.8), _s(102))], fill=(*rim, 200), width=2)
    # Main observation pod: flared underside, wide deck, glazed cap.
    _poly(draw, [(tx - 9, 103), (tx - 25, 92), (tx + 25, 92), (tx + 9, 103)], (36, 56, 94))
    _poly(draw, [(tx - 28, 92), (tx - 28, 81), (tx + 28, 81), (tx + 28, 92)], body)
    _poly(draw, [(tx - 24, 81), (tx - 15, 73), (tx + 15, 73), (tx + 24, 81)], (70, 102, 148))
    _rect(draw, tx - 6, 67, tx + 6, 73, body)
    draw.line([(_s(tx - 28), _s(81)), (_s(tx - 24), _s(81)), (_s(tx - 15), _s(73)), (_s(tx - 6), _s(73))], fill=(*rim, 185), width=2)
    draw.line([(_s(tx - 9), _s(103)), (_s(tx - 25), _s(92))], fill=(*rim, 120), width=2)
    for k in range(-22, 23, 4):  # a ring of warm deck windows
        _rect(draw, tx + k - 0.8, 85.2, tx + k + 1.2, 88.4, (*AMBER, 250))
    _glow(frame, tx, 86, 32, AMBER, 0.26)
    # Slim mast, secondary SkyPod, and the long antenna with a warm beacon.
    _poly(draw, [(tx - 3.2, 67), (tx - 2.2, 54), (tx + 2.2, 54), (tx + 3.2, 67)], body)
    draw.ellipse([_s(tx - 7), _s(44.5), _s(tx + 7), _s(53.5)], fill=(72, 104, 150))
    draw.line([(_s(tx - 6.5), _s(47.5)), (_s(tx - 3), _s(44.8))], fill=(*rim, 170), width=2)
    _poly(draw, [(tx - 1.7, 46), (tx - 0.6, 12), (tx + 0.6, 12), (tx + 1.7, 46)], (122, 162, 200))
    _circle(draw, tx, 12.5, 2.0, fill=(*AMBER, 255))
    _glow(frame, tx, 12.5, 8, AMBER, 0.6)


def _paint_water(frame: Image.Image, draw: ImageDraw.ImageDraw, rng: random.Random, warm: list[tuple[float, float]]) -> None:
    top = int(_s(WATERLINE))
    for row in range(top, int(_s(HEIGHT))):
        t = (row - top) / (_s(HEIGHT) - top)
        draw.line([(0, row), (_s(WIDTH), row)], fill=_mix(WATER_TOP, WATER_BOTTOM, t))
    _rect(draw, 0, WATERLINE - 1.5, WIDTH, WATERLINE + 1.5, (36, 58, 90))  # quay edge
    for x in range(18, WIDTH, 38):  # quay lamps and their reflections
        _circle(draw, x, WATERLINE - 1.2, 1.1, fill=(*AMBER, 230))
        for dy, ln in ((6, 4), (11, 3)):
            draw.line([(_s(x - ln / 2), _s(WATERLINE + dy)), (_s(x + ln / 2), _s(WATERLINE + dy))], fill=(*AMBER, 90), width=2)
    for _ in range(46):  # faint ripples
        x, y, ln = rng.uniform(0, WIDTH), rng.uniform(WATERLINE + 6, HEIGHT - 4), rng.uniform(8, 30)
        draw.line([(_s(x), _s(y)), (_s(x + ln), _s(y))], fill=(80, 125, 165, 34), width=1)
    for x, w, h, _ in NEAR_BUILDINGS:  # broken silhouette reflections
        for _ in range(max(2, int(w / 7))):
            px, py, ln = x + rng.uniform(0, w), WATERLINE + rng.uniform(4, 6 + h * 0.34), rng.uniform(5, 15)
            draw.line([(_s(px), _s(py)), (_s(px + ln), _s(py))], fill=(34, 56, 92, 120), width=2)
    for px, _ in warm[::2]:  # reflections of the warm windows
        for k, (dy, ln, alpha) in enumerate(((10, 7, 120), (17, 5, 80), (25, 3, 45))):
            ox = rng.uniform(-2, 2)
            draw.line([(_s(px - ln / 2 + ox), _s(WATERLINE + dy)), (_s(px + ln / 2 + ox), _s(WATERLINE + dy))], fill=(*AMBER, alpha), width=2)
    for k, (dy, ln, alpha) in enumerate(((6, 22, 130), (13, 18, 110), (21, 14, 90), (30, 10, 70), (41, 7, 50), (53, 4, 35))):
        ox = (-3, 4, -2, 3, -1, 2)[k]  # tower reflection, broken into dashes
        draw.line([(_s(TOWER_X - ln / 2 + ox), _s(WATERLINE + dy)), (_s(TOWER_X + ln / 2 + ox), _s(WATERLINE + dy))],
                  fill=(*AMBER, alpha), width=2)
        draw.line([(_s(TOWER_X - 2 + ox), _s(WATERLINE + dy + 2)), (_s(TOWER_X + 2 + ox), _s(WATERLINE + dy + 2))], fill=(110, 150, 195, alpha // 2), width=2)


def build_static_scene() -> Image.Image:
    rng = random.Random(SEED)
    frame = Image.new("RGB", (int(_s(WIDTH)), int(_s(HEIGHT))))
    draw = ImageDraw.Draw(frame, "RGBA")
    _paint_sky(frame, draw, rng)
    _paint_far_layer(draw)
    warm = _paint_near_layer(draw, rng)
    _paint_dome(draw)
    _paint_tower(frame, draw)
    _paint_water(frame, draw, rng, warm)
    for window in WINDOWS.values():  # dark sockets: the destinations are findable before they light
        x0, y0 = _s(window.x), _s(window.y)
        draw.rounded_rectangle([x0, y0, x0 + _s(window.w), y0 + _s(window.h)], radius=_s(1.5), fill=(22, 37, 68), outline=(58, 96, 132), width=2)
    return frame


# ---- moving parts -----------------------------------------------------------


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


def _draw_lit_window(frame: Image.Image, draw: ImageDraw.ImageDraw, window: Window, age: float) -> None:
    ignite = _clamp01(age / 0.16)
    flash = max(0.0, 1 - age / 0.55)
    color = _mix(_mix((40, 78, 100), TEAL, ignite), (255, 255, 255), flash * 0.55)
    cx, cy = window.center
    _glow(frame, cx, cy, 30, TEAL, 0.56 * ignite + 0.35 * flash)
    x0, y0 = _s(window.x), _s(window.y)
    draw.rounded_rectangle([x0, y0, x0 + _s(window.w), y0 + _s(window.h)], radius=_s(2), fill=color)
    draw.line([(_s(cx), y0 + 3), (_s(cx), y0 + _s(window.h) - 3)], fill=(40, 120, 128, 120), width=1)
    draw.line([(x0 + 3, _s(cy)), (x0 + _s(window.w) - 3, _s(cy))], fill=(40, 120, 128, 90), width=1)
    # Arrival beat: a teal ring spreads from the window the moment it lights.
    pulse = _clamp01(age / 0.55)
    if pulse < 1:
        grow = 2 + 13 * pulse
        draw.rounded_rectangle([_s(window.x - grow), _s(window.y - grow), _s(window.x + window.w + grow), _s(window.y + window.h + grow)],
                               radius=_s(3 + 7 * pulse), outline=(*TEAL, int(210 * (1 - pulse))), width=int(_s(1.5)))
    # A short, broken reflection on the lake that fades in just after the window.
    fade_in = _clamp01((age - 0.12) / 0.40)
    for dy, ln, alpha, ox in ((9, 20, 235, 0), (17, 15, 180, -4), (26, 11, 130, 3), (36, 7, 85, -2), (47, 4, 50, 1)):
        draw.line([(_s(cx - ln / 2 + ox), _s(WATERLINE + dy)), (_s(cx + ln / 2 + ox), _s(WATERLINE + dy))], fill=(*TEAL, int(alpha * fade_in)), width=4)


def _draw_signal(frame: Image.Image, draw: ImageDraw.ImageDraw, event: Event, is_duplicate: bool, seconds: float) -> None:
    route = ROUTE_PATHS[event.destination]
    depart = event.arrives_at - TRAVEL_SECONDS
    since_arrival = seconds - event.arrives_at
    if seconds < depart or since_arrival > TRAIL_FADE_SECONDS:
        return

    def position(at: float) -> tuple[float, float]:
        progress = _clamp01((at - depart) / TRAVEL_SECONDS)
        return route.point_at(math.sin(progress * math.pi / 2))  # fast entry, soft landing

    fade = 1 - max(0.0, since_arrival) / TRAIL_FADE_SECONDS
    if is_duplicate:  # a dotted guide shows that the repeat takes the very same route
        for i in range(0, 41):
            gx, gy = route.point_at(i / 40)
            _circle(draw, gx, gy, 1.5, fill=(*AMBER, int(95 * fade)))
    for k in range(TRAIL_STEPS, 0, -1):
        at = seconds - k * TRAIL_STEP_SECONDS
        if at < depart:
            continue
        x, y = position(at)
        strength = 1 - k / (TRAIL_STEPS + 1)
        _circle(draw, x, y, 1.6 + 4.4 * strength, fill=(*TEAL, int(120 * strength * fade)))
    collapse = 1 - max(0.0, since_arrival) / 0.12
    if collapse <= 0:
        return
    x, y = position(seconds)
    _glow(frame, x, y, 20, TEAL, 0.70 * collapse)
    _circle(draw, x, y, 6.0 * collapse, fill=(*TEAL_BRIGHT, 255))
    if is_duplicate:  # the amber outline that marks a repeat
        _circle(draw, x, y, 10.6 * collapse, outline=(*AMBER, 255), width=int(_s(2.6)))


def _draw_duplicate_marker(frame: Image.Image, draw: ImageDraw.ImageDraw, event: Event, seconds: float) -> None:
    """Amber outline on a window that is already lit. The window itself does not change."""
    age = seconds - event.arrives_at
    if age < 0 or age > 1.15:
        return
    visible = _clamp01(age / 0.08) * (1 - _clamp01((age - 0.70) / 0.45))
    window = WINDOWS[event.destination]
    cx, cy = window.center
    _glow(frame, cx, cy, 36, AMBER, 0.34 * visible)
    pad = 4.2
    x0, y0 = _s(window.x - pad), _s(window.y - pad)
    draw.rounded_rectangle([x0, y0, x0 + _s(window.w + 2 * pad), y0 + _s(window.h + 2 * pad)], radius=_s(3.5), outline=(*AMBER, int(255 * visible)), width=int(_s(2.6)))
    pulse = _clamp01(age / 0.75)  # one amber ring spreads outward and fades
    if pulse < 1:
        grow = pad + 17 * pulse
        draw.rounded_rectangle([_s(window.x - grow), _s(window.y - grow), _s(window.x + window.w + grow), _s(window.y + window.h + grow)],
                               radius=_s(4 + 8 * pulse), outline=(*AMBER, int(220 * (1 - pulse))), width=int(_s(1.8)))


def render_frame(seconds: float, outcome: StreamOutcome, static_scene: Image.Image) -> Image.Image:
    frame = static_scene.copy()
    draw = ImageDraw.Draw(frame, "RGBA")
    arrival_of = {e.destination: e.arrives_at for e in outcome.accepted}
    for destination in lit_windows_at(outcome.accepted, seconds):
        _draw_lit_window(frame, draw, WINDOWS[destination], seconds - arrival_of[destination])
    for event in outcome.accepted:
        _draw_signal(frame, draw, event, False, seconds)
    for event in outcome.duplicates:
        _draw_signal(frame, draw, event, True, seconds)
        _draw_duplicate_marker(frame, draw, event, seconds)
    return frame.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


# ---- GIF encoding -----------------------------------------------------------


def frame_times() -> list[float]:
    return [i / FPS for i in range(int(END_SECONDS * FPS) + 1)]


def build_palette(frames: list[Image.Image]) -> Image.Image:
    """Two-part 256-colour palette. Part one covers the big, static areas (sky, water,
    buildings). Part two is built only from pixels that change during the animation, with
    every distinct colour weighted equally, so faint trails and glows keep their hue."""
    sheet = Image.new("RGB", (WIDTH, HEIGHT * 2))
    sheet.paste(frames[0], (0, 0))
    sheet.paste(frames[-1], (0, HEIGHT))
    scene_palette = sheet.quantize(colors=156, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).getpalette()[: 156 * 3]

    black = Image.new("RGB", frames[0].size)
    moving: set[tuple[int, int, int]] = set()
    for frame in frames[1:]:
        changed = ImageChops.difference(frame, frames[0]).convert("L").point(lambda v: 255 if v else 0)
        moving.update(color for _, color in (Image.composite(frame, black, changed).getcolors(WIDTH * HEIGHT) or []))
    moving.discard((0, 0, 0))
    swatch = Image.new("RGB", (len(moving), 1))
    swatch.putdata(sorted(moving))
    moving_palette = swatch.quantize(colors=84, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).getpalette()[: 84 * 3]

    accents = [*TEAL, *TEAL_BRIGHT, *AMBER, 255, 255, 255, 255, 214, 140, 90, 190, 168]  # five exact brand colours
    flat = scene_palette + moving_palette + accents
    palette = Image.new("P", (1, 1))
    palette.putpalette(flat + [0] * (768 - len(flat)))
    return palette


def encode_gif(frames: list[Image.Image], path: Path) -> None:
    """One shared palette and no dithering, so unchanged pixels stay identical from frame
    to frame and Pillow stores only the small region that moved. The GIF carries no loop
    extension, so it plays once and holds on the last frame."""
    palette = build_palette(frames)
    indexed = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    durations = [round(1000 / FPS)] * len(indexed)
    durations[-1] = 2000
    indexed[0].save(path, save_all=True, append_images=indexed[1:], duration=durations, disposal=1, optimize=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent.parent / "assets" / "toronto-stream.gif")
    args = parser.parse_args()

    outcome = handle_events(EVENT_STREAM)
    for event in outcome.accepted:
        print(f"accepted   {event.event_id} -> {event.destination} at {event.arrives_at:.1f}s")
    for event in outcome.duplicates:
        print(f"duplicate  {event.event_id} -> {event.destination} at {event.arrives_at:.1f}s (ignored)")

    scene = build_static_scene()
    frames = [render_frame(t, outcome, scene) for t in frame_times()]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    encode_gif(frames, args.output)
    print(f"wrote {args.output} ({args.output.stat().st_size / 1024:.0f} KB, {len(frames)} frames)")


if __name__ == "__main__":
    main()
