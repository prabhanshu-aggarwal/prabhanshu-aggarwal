#!/usr/bin/env python3
"""Cut the hero portrait out of assets/photo.jpg and grade it for the poster.

Run this only when you change the photo; the daily build just embeds its output.

    python3 -m pip install opencv-contrib-python-headless pillow numpy
    python3 scripts/make_portrait.py                 # writes assets/portrait.json + 2 images

Steps (all classical computer vision, no model download):
  1. GrabCut separates the person from a plain wall. It is seeded with a colour model of
     the wall (sampled from the corners) and a few boxes that are certainly the person.
  2. A guided filter refines the mask edge at full resolution, so hair keeps its shape.
  3. Edge colours are decontaminated: the wall colour that bleeds into soft edge pixels is
     subtracted, so no beige halo shows on the dark poster.
  4. A poster grade: a spotlight on the face, the body falling into shadow, teal shadows
     and warm highlights, and a two-colour rim light (city teal on one side, amber on the other).
  5. The two sunglass lenses are found by colour (mirrored lenses are cooler than skin), so
     the poster can sweep a glint across them.

The seed boxes below are tuned for the current photo. If you swap photos, adjust SEEDS
(they are in the photo's own pixel coordinates) and check assets/portrait-check.jpg.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SOURCE = ASSETS / "photo.jpg"

# --- seeds for GrabCut, in source-photo pixels -------------------------------------
WALL_SAMPLES = [(0, 0, 180, 220), (1120, 0, 1290, 300), (0, 800, 80, 1200)]  # x0, y0, x1, y1
PERSON_ELLIPSE = ((680, 940), (300, 420))  # centre, half-axes: face and beard
PERSON_BOXES = [(360, 480, 880, 600), (400, 1640, 1290, 2291), (240, 1800, 1290, 2291)]
CROP = (0, 230, 1290, 2140)  # x0, y0, x1, y1 of the part used on the poster
OUT_WIDTH = 720  # px; the poster shows it at about 450 px, so this is sharp on 1.5x screens
PARTICLE_PITCH = 9.5  # px between halftone dots, in portrait.jpg pixels
VISIBLE_HEIGHT = 860  # the poster crops the portrait about here (portrait.jpg pixels)


def segment(img: np.ndarray) -> np.ndarray:
    """Alpha matte (0..1 float) of the person."""
    h0, w0 = img.shape[:2]
    s = 0.5
    small = cv2.resize(img, (int(w0 * s), int(h0 * s)), interpolation=cv2.INTER_AREA)
    h, w = small.shape[:2]
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
    samples = np.concatenate([lab[int(y0 * s):int(y1 * s), int(x0 * s):int(x1 * s)].reshape(-1, 3)
                              for x0, y0, x1, y1 in WALL_SAMPLES])
    mu, sd = samples.mean(0), samples.std(0) + 1e-3
    d = np.sqrt((((lab - mu) / (sd * 3.0)) ** 2).sum(-1))
    mask = np.full((h, w), cv2.GC_PR_BGD, np.uint8)
    mask[d > 2.2] = cv2.GC_PR_FGD
    mask[d < 0.9] = cv2.GC_BGD
    (cx, cy), (ax, ay) = PERSON_ELLIPSE
    cv2.ellipse(mask, (int(cx * s), int(cy * s)), (int(ax * s), int(ay * s)), 0, 0, 360, cv2.GC_FGD, -1)
    for x0, y0, x1, y1 in PERSON_BOXES:
        cv2.rectangle(mask, (int(x0 * s), int(y0 * s)), (int(x1 * s), int(y1 * s)), cv2.GC_FGD, -1)
    mask[0:int(240 * s), :] = cv2.GC_BGD
    edge = mask[:, 0:14]
    mask[:, 0:14] = np.where(edge == cv2.GC_FGD, cv2.GC_FGD, cv2.GC_BGD)
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(small, mask, None, bgd, fgd, 8, cv2.GC_INIT_WITH_MASK)
    fg = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    n, lbl, stats, _ = cv2.connectedComponentsWithStats(fg, 8)
    fg = np.where(lbl == 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA]), 255, 0).astype(np.uint8)
    holes = cv2.bitwise_not(fg)
    n2, lbl2, stats2, _ = cv2.connectedComponentsWithStats(holes, 4)
    for i in range(1, n2):
        x, y, ww, hh, _ = stats2[i]
        if x > 0 and y > 0 and x + ww < w and y + hh < h:
            fg[lbl2 == i] = 255
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    big = cv2.resize(fg, (w0, h0), interpolation=cv2.INTER_LINEAR)
    alpha = cv2.ximgproc.guidedFilter(guide=img, src=big, radius=8, eps=200)
    return np.clip(alpha.astype(np.float32) / 255, 0, 1)


def decontaminate(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Remove the wall colour mixed into soft edge pixels: F = (I - (1 - a) B) / a."""
    hard_bg = (alpha < 0.05).astype(np.float32)
    k = (61, 61)
    wall = cv2.blur(rgb * hard_bg[..., None], k) / np.maximum(cv2.blur(hard_bg, k), 1e-3)[..., None]
    a = np.maximum(alpha, 0.18)[..., None]
    fg = np.clip((rgb - (1 - a) * wall) / a, 0, 1)
    soft = ((alpha > 0.02) & (alpha < 0.97))[..., None]
    return np.where(soft, fg, rgb)


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def grade(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    h, w = alpha.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # spotlight on the face; the jacket falls into shadow towards the bottom
    face = np.hypot((xx - 690) / 1.15, yy - 900)
    light = (1 - 0.30 * smoothstep(420, 1250, face)) * (1 - 0.58 * smoothstep(1250, 2050, yy))
    out = rgb * light[..., None]
    lum = (0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2])[..., None]
    # gentle S-curve for punch
    out = np.clip(out + (out - lum) * 0.08, 0, 1)
    curve = lambda v: np.clip(0.5 + (v - 0.5) * 1.12, 0, 1)
    out = curve(out)
    lum = (0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2])[..., None]
    t = np.clip(lum, 0, 1) ** 0.85
    shadow, highlight = np.array([0.60, 0.86, 0.94]), np.array([1.05, 0.99, 0.92])
    tint = shadow * (1 - t) + highlight * t
    out = np.clip(out * (1 - 0.55) + out * tint * 0.55, 0, 1)
    # rim light: teal on the left of the silhouette, amber on the right
    hard = (alpha > 0.5).astype(np.uint8)
    dist = cv2.distanceTransform(hard, cv2.DIST_L2, 5)
    band = np.exp(-dist / 7.0) * alpha * (yy < 1500)
    side = smoothstep(560, 860, xx)
    teal, amber = np.array([0.43, 0.91, 0.85]), np.array([1.0, 0.71, 0.29])
    rim = (teal * (1 - side[..., None]) + amber * side[..., None]) * band[..., None] * 0.75
    out = 1 - (1 - out) * (1 - rim)  # screen blend
    return np.clip(out, 0, 1)


def find_lenses(img: np.ndarray, alpha: np.ndarray) -> list[np.ndarray]:
    """Mirrored lenses are cooler (bluer) than skin; take the two largest cool blobs near the eyes."""
    b, g, r = [img[..., i].astype(np.int32) for i in range(3)]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    zone = np.zeros(img.shape[:2], np.uint8)
    zone[610:980, 250:760] = 255
    strict = ((((b - r) > 18) & (hsv[..., 1] > 30)) | ((hsv[..., 2] < 90) & ((b - r) > -5))) & (zone > 0)
    strict = cv2.morphologyEx(strict.astype(np.uint8) * 255, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    strict = cv2.morphologyEx(strict, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    n, lbl, stats, _ = cv2.connectedComponentsWithStats(strict, 8)
    lenses = []
    for i in (np.argsort(-stats[1:, cv2.CC_STAT_AREA])[:2] + 1):
        seed = np.zeros_like(strict)
        cv2.fillPoly(seed, [cv2.convexHull(np.column_stack(np.where(lbl == i))[:, ::-1].astype(np.int32))], 255)
        near = cv2.dilate(seed, np.ones((45, 45), np.uint8))
        cool = (((b - r) > -4) & (hsv[..., 2] > 60) & (near > 0)).astype(np.uint8) * 255
        cool = cv2.morphologyEx(cool, cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8))
        cool = cv2.morphologyEx(cool, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
        m, lbl2, stats2, _ = cv2.connectedComponentsWithStats(cool, 8)
        blob = np.zeros_like(cool)
        cv2.fillPoly(blob, [cv2.convexHull(np.column_stack(np.where(lbl2 == 1 + np.argmax(stats2[1:, cv2.CC_STAT_AREA])))[:, ::-1].astype(np.int32))], 255)
        blob = cv2.erode(blob, np.ones((7, 7), np.uint8)) & (alpha > 0.6).astype(np.uint8) * 255
        contours, _ = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        lenses.append(cv2.approxPolyDP(max(contours, key=cv2.contourArea), 2.5, True).reshape(-1, 2))
    return sorted(lenses, key=lambda p: p[:, 0].mean())


def particles(photo: np.ndarray, matte: np.ndarray, pitch: float, box: tuple[int, int, int, int] | None = None,
              gamma: float = 1.35) -> list[list[float]]:
    """Halftone dots on a hexagonal grid: [x, y, radius, brightness], in portrait.jpg pixels.
    Brightness is stretched inside the person so the face keeps its modelling; a soft rim
    light along the silhouette keeps dark hair readable against the night."""
    h, w = matte.shape
    x0, y0, x1, y1 = box or (0, 0, w, h)
    gray = cv2.cvtColor((photo * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    gray = cv2.GaussianBlur(gray, (0, 0), pitch * 0.35)
    inside = gray[y0:y1, x0:x1][matte[y0:y1, x0:x1] > 0.6]
    lo, hi = np.percentile(inside, (3, 98.5))
    level = np.clip((gray - lo) / max(hi - lo, 1e-3), 0, 1) ** gamma
    hard = (matte > 0.5).astype(np.uint8)
    rim = np.exp(-cv2.distanceTransform(hard, cv2.DIST_L2, 5) / (pitch * 0.9)) * hard
    dots = []
    row_h = pitch * np.sqrt(3) / 2
    yy, row = y0 + pitch / 2, 0
    while yy < y1:
        xx = x0 + pitch / 2 + (pitch / 2 if row % 2 else 0)
        while xx < x1:
            a = matte[int(yy), int(xx)]
            if a > 0.35:
                b = float(min(1.0, max(0.07, level[int(yy), int(xx)]) + 0.9 * rim[int(yy), int(xx)]))
                if box is None or box[3] > 700:  # the body fades so the face leads
                    b *= 1.0 - 0.62 * float(np.clip((yy - 560) / 300, 0, 1))
                r = pitch * 0.5 * (0.18 + 0.82 * b) * min(1.0, a * 1.4)
                if r > pitch * 0.09:
                    dots.append([round(float(xx), 1), round(float(yy), 1), round(float(r), 2), round(b, 3)])
            xx += pitch
        yy += row_h
        row += 1
    return dots


def main() -> None:
    img = cv2.imread(str(SOURCE))
    if img is None:
        raise SystemExit(f"missing {SOURCE}")
    alpha = segment(img)
    rgb = img[..., ::-1].astype(np.float32) / 255
    rgb = grade(decontaminate(rgb, alpha), alpha)
    lenses = find_lenses(img, alpha)

    x0, y0, x1, y1 = CROP
    scale = OUT_WIDTH / (x1 - x0)
    size = (OUT_WIDTH, round((y1 - y0) * scale))
    photo = cv2.resize(rgb[y0:y1, x0:x1], size, interpolation=cv2.INTER_AREA)
    matte = cv2.resize(alpha[y0:y1, x0:x1], size, interpolation=cv2.INTER_AREA)
    ink = np.array([0.03, 0.04, 0.07])
    photo = np.where((matte > 0.01)[..., None], photo, ink)  # keep JPEG edges clean
    cv2.imwrite(str(ASSETS / "portrait.jpg"), (photo[..., ::-1] * 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 86])
    cv2.imwrite(str(ASSETS / "portrait-mask.png"), (matte * 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 9])
    # silhouette outline (for the face-detection poster) and a character grid of the head
    # (for the glyphroom poster), stored so the daily build needs no image libraries
    hard = (matte > 0.5).astype(np.uint8) * 255
    contours, _ = cv2.findContours(hard, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    outline = cv2.approxPolyDP(max(contours, key=cv2.contourArea), 3.0, True).reshape(-1, 2)
    head = (110, 0, 640, 760)  # region of portrait.jpg with the head, x0 y0 x1 y1
    cols, rows = 40, 30
    gray = cv2.cvtColor((photo * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    hx0, hy0, hx1, hy1 = head
    cell = cv2.resize(gray[hy0:hy1, hx0:hx1], (cols, rows), interpolation=cv2.INTER_AREA)
    cover = cv2.resize(matte[hy0:hy1, hx0:hx1], (cols, rows), interpolation=cv2.INTER_AREA)
    lo, hi = np.percentile(cell[cover > 0.6], (4, 98))
    levels = np.clip((cell - lo) / max(hi - lo, 1e-3), 0, 1)
    glyph_rows = ["".join(" " if cover[r, c] < 0.5 else str(min(9, int(levels[r, c] * 9.99))) for c in range(cols)) for r in range(rows)]
    meta = {
        "width": size[0], "height": size[1],
        "lenses": [[[round((x - x0) * scale, 1), round((y - y0) * scale, 1)] for x, y in lens] for lens in lenses],
        "silhouette": outline.tolist(),
        "head_box": list(head),
        "glyph_levels": glyph_rows,  # 0 dark .. 9 bright, space = background
        # halftone particles for the hero (rows below VISIBLE_HEIGHT never reach the poster)
        "particles": particles(photo, matte, PARTICLE_PITCH, (0, 0, size[0], min(size[1], VISIBLE_HEIGHT))),
        "particle_pitch": PARTICLE_PITCH,
        # a smaller, denser set of the head for the model card's avatar
        "avatar_particles": particles(photo, matte, 15.0, (40, 0, 620, 620)),
    }
    (ASSETS / "portrait.json").write_text(json.dumps(meta, indent=1) + "\n")
    check = photo * matte[..., None] + ink * (1 - matte[..., None])
    for lens in meta["lenses"]:
        cv2.polylines(check, [np.array(lens, np.int32)], True, (0.4, 1.0, 1.0), 2)
    cv2.imwrite(str(ASSETS / "portrait-check.jpg"), (check[..., ::-1] * 255).astype(np.uint8))
    print(f"wrote portrait.jpg, portrait-mask.png, portrait.json ({size[0]}x{size[1]}, {len(lenses)} lenses)")


if __name__ == "__main__":
    main()
