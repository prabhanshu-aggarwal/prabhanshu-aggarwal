#!/usr/bin/env python3
"""Build every section of the profile README into assets/ (pure SVG + CSS keyframes).

GitHub READMEs run no JavaScript, so each section is a 1000px-wide SVG shown with
<img>. The SVGs use CSS @keyframes only: no <script>, no SMIL, no external URLs.
Fonts, the portrait and its particle field are embedded.

The demos are computed, not drawn by hand: the grounded answer comes from
scripts/grounded.py (retrieval scores and citation checks), the city scene from
scripts/render_skyline.py (an idempotent consumer), and every number from the GitHub
API, saved to assets/profile-data.json so the sections rebuild offline.

Privacy: only aggregate counts are written. Private repository names, descriptions
and commit messages are never read into the output. Set PROFILE_PUBLIC_ONLY=1 to
count public repositories only.

Usage:
    python3 scripts/build_profile.py              # fetch fresh data, rebuild
    python3 scripts/build_profile.py --offline    # rebuild from the saved data
    python3 scripts/make_portrait.py              # only after changing assets/photo.jpg

Needs:  python3 -m pip install -r requirements.txt   (fonttools)
Data comes from $STATS_TOKEN / $GITHUB_TOKEN, or from `gh auth token` locally.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import math
import os
import random
import subprocess
import sys
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grounded  # noqa: E402
from profile_kit import (  # noqa: E402
    AMBER, BLACK, BLUE, BORDER, BORDER_HI, DIM, FG, ICE, INK, IVORY, LANG_COLOR, MUTED, RED, TEAL,
    VIOLET, Doc, check_mark, cinema_background, cross_mark, dot_grid, esc, fit_size, grain, measure, panel, vignette,
    wrap,
)

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
DATA_FILE = ASSETS / "profile-data.json"
USER = os.environ.get("PROFILE_USER", "prabhanshu-aggarwal")
PUBLIC_ONLY = os.environ.get("PROFILE_PUBLIC_ONLY") == "1"

# ---- Content -----------------------------------------------------------------------------
# Facts come from the old README and GitHub. The AI radar below is a draft: keep only what
# you have really used, and move items between rings as that changes.
NAME = "Prabhanshu Aggarwal"
ROLE = "Senior AI Developer"
PLACE = "Toronto, Canada"
SCHOOL = "Western University"
DEGREE = "MSc Computer Science"
VALUE = "Grounded LLM apps, real-time data pipelines, and the tests that keep both honest."
PHRASES = [
    "building RAG that cites its sources",
    "shipping LLM apps with Python and FastAPI",
    "wiring agents to the right tools",
    "streaming data with Kafka and PySpark",
    "writing evals that catch the wrong source",
    "running lakehouses on Databricks",
]
CHIPS = ["LLMs", "RAG", "AI agents", "Evals", "Streaming data", "Lakehouse"]
RADAR_REVIEWED = "2026-12"  # change this when you review the radar, so its date stays honest
RINGS = ("SHIP", "BUILD", "EXPLORE", "WATCH")
RING_NOTES = {"SHIP": "in production", "BUILD": "building with", "EXPLORE": "hands-on, early", "WATCH": "tracking closely"}
QUADRANTS = ("MODELS", "RETRIEVAL & DATA", "AGENTS & TOOLING", "QUALITY & OPS")
RADAR = [  # (name, quadrant, ring)
    ("GPT (OpenAI)", "MODELS", "BUILD"), ("Claude (Anthropic)", "MODELS", "BUILD"), ("Gemini (Google)", "MODELS", "BUILD"),
    ("Llama (Meta)", "MODELS", "EXPLORE"), ("Mistral", "MODELS", "EXPLORE"), ("Open-weight models", "MODELS", "WATCH"),
    ("Reasoning models", "MODELS", "WATCH"), ("Multimodal models", "MODELS", "WATCH"),
    ("RAG", "RETRIEVAL & DATA", "SHIP"), ("Kafka", "RETRIEVAL & DATA", "SHIP"), ("PySpark", "RETRIEVAL & DATA", "SHIP"),
    ("Delta Lake", "RETRIEVAL & DATA", "SHIP"), ("Databricks", "AGENTS & TOOLING", "SHIP"),
    ("Embeddings & vector search", "RETRIEVAL & DATA", "BUILD"), ("Hybrid search & rerankers", "RETRIEVAL & DATA", "BUILD"),
    ("PostgreSQL & pgvector", "RETRIEVAL & DATA", "BUILD"), ("GraphRAG", "RETRIEVAL & DATA", "EXPLORE"),
    ("Python", "AGENTS & TOOLING", "SHIP"), ("FastAPI", "AGENTS & TOOLING", "SHIP"), ("LangChain", "AGENTS & TOOLING", "BUILD"),
    ("LlamaIndex", "AGENTS & TOOLING", "BUILD"), ("Hugging Face", "AGENTS & TOOLING", "BUILD"),
    ("Tool calling & JSON output", "AGENTS & TOOLING", "BUILD"), ("LangGraph", "AGENTS & TOOLING", "EXPLORE"),
    ("Model Context Protocol", "AGENTS & TOOLING", "EXPLORE"), ("Local inference (vLLM)", "AGENTS & TOOLING", "EXPLORE"),
    ("Test automation", "QUALITY & OPS", "SHIP"), ("Idempotent pipelines", "QUALITY & OPS", "SHIP"),
    ("LLM evals", "QUALITY & OPS", "BUILD"), ("Docker", "QUALITY & OPS", "BUILD"), ("MLflow", "QUALITY & OPS", "EXPLORE"),
    ("Fine-tuning (LoRA)", "QUALITY & OPS", "EXPLORE"), ("Guardrails", "QUALITY & OPS", "WATCH"),
    ("LLM observability", "QUALITY & OPS", "WATCH"),
]
TAGS = ["retrieval-augmented-generation", "llm", "python", "fastapi", "kafka", "pyspark", "delta-lake", "databricks",
        "evals", "toronto"]
FEATURED = [  # public repos only: (repo, title, tagline, art)
    ("glyphroom", "glyphroom", "Your selfie, rewritten in characters.", "glyph"),
    ("OpenCV", "OpenCV", "It knows a face when it sees one.", "face"),
    ("Automated_Dino_game", "Automated Dino Game", "It plays the game so you don't have to.", "dino"),
    ("Data_Structure_and_Algo", "Data Structure and Algo", "Trees, graphs and the order of things.", "tree"),
]
LIVE_DEMO = {"glyphroom": "glyphroom.vercel.app"}


# ============================================================================
# Data
# ============================================================================


def _gql(query: str, variables: dict) -> dict:
    token = next((os.environ[k] for k in ("STATS_TOKEN", "GITHUB_TOKEN", "GH_TOKEN") if os.environ.get(k)), None)
    if token:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": query, "variables": variables}).encode(),
            headers={"Authorization": f"bearer {token}", "Content-Type": "application/json", "User-Agent": "profile-readme"},
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
    else:  # local run: reuse the GitHub CLI login
        cmd = ["gh", "api", "graphql", "-f", f"query={query}"] + [x for k, v in variables.items() for x in ("-f", f"{k}={v}")]
        data = json.loads(subprocess.check_output(cmd, text=True))
    if "errors" in data:
        sys.exit(f"GraphQL error: {data['errors']}")
    return data["data"]


def week_start(day: dt.date) -> dt.date:
    return day - dt.timedelta(days=(day.weekday() + 1) % 7)  # weeks start on Sunday


def fetch() -> dict:
    uid = _gql("query($l:String!){user(login:$l){id}}", {"l": USER})["user"]["id"]
    today = dt.datetime.now(dt.timezone.utc).date()
    first_day = week_start(today) - dt.timedelta(weeks=51)
    query = """
    query($l:String!,$uid:ID!,$since:GitTimestamp!){
      user(login:$l){
        createdAt followers{totalCount} pullRequests{totalCount}
        repositories(ownerAffiliations:OWNER, isFork:false, first:100, orderBy:{field:PUSHED_AT,direction:DESC}){
          totalCount
          nodes{
            name isPrivate description stargazerCount forkCount url pushedAt
            primaryLanguage{name}
            languages(first:10, orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}
            defaultBranchRef{target{... on Commit{
              all:history(author:{id:$uid}){totalCount}
              recent:history(author:{id:$uid}, since:$since, first:100){totalCount nodes{committedDate}}
            }}}
          }
        }
      }
    }"""
    u = _gql(query, {"l": USER, "uid": uid, "since": f"{first_day.isoformat()}T00:00:00Z"})["user"]
    repos = [r for r in u["repositories"]["nodes"] if not (PUBLIC_ONLY and r["isPrivate"])]
    langs: Counter = Counter()
    days: Counter = Counter()
    commits = 0
    for r in repos:
        for e in r["languages"]["edges"]:
            langs[e["node"]["name"]] += e["size"]
        target = (r.get("defaultBranchRef") or {}).get("target") or {}
        commits += (target.get("all") or {}).get("totalCount", 0)
        recent = target.get("recent") or {}
        if recent.get("totalCount", 0) > len(recent.get("nodes", [])):
            print("warning: a repository has more than 100 commits this year; heatmap is truncated", file=sys.stderr)
        for n in recent.get("nodes", []):
            days[n["committedDate"][:10]] += 1
    public = [
        {"name": r["name"], "language": (r["primaryLanguage"] or {}).get("name", ""), "stars": r["stargazerCount"],
         "forks": r["forkCount"], "url": r["url"], "pushed": (r.get("pushedAt") or "")[:10]}
        for r in repos if not r["isPrivate"]
    ]
    return {
        "generated": today.isoformat(),
        "user": USER,
        "created": u["createdAt"][:10],
        "followers": u["followers"]["totalCount"],
        "pull_requests": u["pullRequests"]["totalCount"],
        "repos_total": len(repos) if PUBLIC_ONLY else u["repositories"]["totalCount"],
        "repos_public": len(public),
        "stars": sum(r["stargazerCount"] for r in repos if not r["isPrivate"]),
        "commits": commits,
        "first_day": first_day.isoformat(),
        "days": dict(sorted(days.items())),
        "languages": langs.most_common(),
        "public_repos": public,
        "public_only": PUBLIC_ONLY,
    }


# ============================================================================
# Small helpers
# ============================================================================


def lerp_hex(c1: str, c2: str, t: float) -> str:
    a, b = [tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (c1, c2)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def fmt_date(iso: str, fmt: str = "%b %-d") -> str:
    return dt.date.fromisoformat(iso).strftime(fmt).upper() if iso else ""


def years_on_github(data: dict) -> int:
    return max(1, dt.date.fromisoformat(data["generated"]).year - int(data["created"][:4]))


def smooth_path(points: list[tuple[float, float]]) -> str:
    """Catmull-Rom spline through the points, as cubic Beziers, kept inside the points' own y-range."""
    lo, hi = min(y for _, y in points), max(y for _, y in points)
    d = f"M{points[0][0]:.1f},{points[0][1]:.1f}"
    for i in range(len(points) - 1):
        p0, p1, p2, p3 = points[max(i - 1, 0)], points[i], points[i + 1], points[min(i + 2, len(points) - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, min(hi, max(lo, p1[1] + (p2[1] - p0[1]) / 6)))
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, min(hi, max(lo, p2[1] - (p3[1] - p1[1]) / 6)))
        d += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return d


def icon(kind: str, x: float, y: float, s: float = 16, color: str = TEAL, width: float = 1.5) -> str:
    """Small line icons drawn on a 16-unit grid, top-left at (x, y)."""
    k = s / 16
    sw = f'fill="none" stroke="{color}" stroke-width="{width / k:.2f}" stroke-linecap="round" stroke-linejoin="round"'
    paths = {
        "spark2": f'<path d="M5,2 L6,5 L9,6 L6,7 L5,10 L4,7 L1,6 L4,5Z M11.5,8 L12.3,10.2 L14.5,11 L12.3,11.8 L11.5,14 L10.7,11.8 L8.5,11 L10.7,10.2Z" {sw}/>',
        "code": f'<path d="M5.5,4 L1.5,8 L5.5,12 M10.5,4 L14.5,8 L10.5,12" {sw}/>',
        "bolt": f'<path d="M9,1.5 L3,9 H8 L7,14.5 L13,7 H8Z" {sw}/>',
        "stream": f'<path d="M1.5,5 C4,3 6,7 8.5,5 S13,3 14.5,5 M1.5,11 C4,9 6,13 8.5,11 S13,9 14.5,11" {sw}/>',
        "layers": f'<path d="M8,2 L14.5,5.5 L8,9 L1.5,5.5Z M1.5,8.5 L8,12 L14.5,8.5 M1.5,11.3 L8,14.8 L14.5,11.3" {sw}/>',
        "grid": f'<path d="M2,2 H6.5 V6.5 H2Z M9.5,2 H14 V6.5 H9.5Z M2,9.5 H6.5 V14 H2Z M9.5,9.5 H14 V14 H9.5Z" {sw}/>',
        "check": f'<circle cx="8" cy="8" r="6.5" {sw}/><path d="M5,8.2 L7.1,10.3 L11.2,5.9" {sw}/>',
        "search": f'<circle cx="7" cy="7" r="4.8" {sw}/><path d="M10.6,10.6 L14.5,14.5" {sw}/>',
        "repeat": f'<path d="M2,7 C2,4.2 4,3 6.5,3 H13 M10.5,0.8 L13,3 L10.5,5.2 M14,9 C14,11.8 12,13 9.5,13 H3 M5.5,15.2 L3,13 L5.5,10.8" {sw}/>',
        "cap": f'<path d="M8,2.5 L15,6 L8,9.5 L1,6Z M4,7.6 V11 C6,13 10,13 12,11 V7.6 M15,6 V10" {sw}/>',
        "star": f'<path d="M8,1.8 L9.9,5.9 L14.3,6.4 L11,9.4 L11.9,13.8 L8,11.6 L4.1,13.8 L5,9.4 L1.7,6.4 L6.1,5.9Z" {sw}/>',
        "fork": f'<circle cx="4" cy="3" r="1.6" {sw}/><circle cx="12" cy="3" r="1.6" {sw}/><circle cx="8" cy="13" r="1.6" {sw}/><path d="M4,4.6 V6 C4,7.5 5,8 8,8 C11,8 12,7.5 12,6 V4.6 M8,8 V11.4" {sw}/>',
    }
    return f'<g transform="translate({x:.1f},{y:.1f}) scale({k:.3f})">{paths[kind]}</g>'


def balanced(text: str, face: str, size: float, max_width: float) -> list[str]:
    """One line if it fits, otherwise two lines of similar length."""
    if measure(text, face, size) <= max_width:
        return [text]
    words = text.split()
    k = min(range(1, len(words)), key=lambda i: max(measure(" ".join(words[:i]), face, size), measure(" ".join(words[i:]), face, size)))
    return [" ".join(words[:k]), " ".join(words[k:])]




def ramp(stops: list[tuple[float, str]], t: float) -> str:
    t = max(0.0, min(1.0, t))
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            return lerp_hex(c0, c1, (t - t0) / (t1 - t0) if t1 > t0 else 0)
    return stops[-1][1]


HOLOGRAM = [(0.0, "#2c3f86"), (0.3, "#5b63d6"), (0.55, "#45b8d6"), (0.8, "#8ff0e3"), (1.0, "#f3fffd")]


def portrait_assets() -> tuple[str, str, dict]:
    meta = json.loads((ASSETS / "portrait.json").read_text())
    photo = base64.b64encode((ASSETS / "portrait.jpg").read_bytes()).decode()
    mask = base64.b64encode((ASSETS / "portrait-mask.png").read_bytes()).decode()
    return photo, mask, meta


def chips(doc: Doc, x: float, y: float, labels: list[str], color: str = TEAL, size: float = 12, h: float = 26,
          gap: float = 8, max_x: float = 10_000, cls: str = "") -> tuple[str, float]:
    """A row of glass chips; returns (svg, x after the last chip)."""
    out = []
    for i, label in enumerate(labels):
        wdt = measure(label, "sb", size) + 26
        if x + wdt > max_x:
            break
        out.append(f'<g class="{cls}" style="animation-delay:{0.9 + i * 0.07:.2f}s">'
                   f'<rect x="{x:.1f}" y="{y}" width="{wdt:.1f}" height="{h}" rx="{h / 2}" fill="{color}" fill-opacity=".09" '
                   f'stroke="{color}" stroke-opacity=".45"/>'
                   + doc.text(x + 13, y + h / 2 + size * .36, label, "sb", size, IVORY) + "</g>")
        x += wdt + gap
    return "".join(out), x


def neural_mesh(doc: Doc, rng: random.Random, region: tuple[float, float, float, float], n: int,
                avoid: tuple[float, float, float, float] | None = None, signals: int = 20, color: str = TEAL) -> str:
    """Nodes and edges like a small neural net, with activations travelling along some edges."""
    p = doc.p
    x0, y0, x1, y1 = region
    nodes: list[tuple[float, float]] = []
    tries = 0
    while len(nodes) < n and tries < 4000:
        tries += 1
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        if avoid and avoid[0] < x < avoid[2] and avoid[1] < y < avoid[3]:
            continue
        if all(math.dist((x, y), q) > 46 for q in nodes):
            nodes.append((x, y))
    edges = set()
    for i, a in enumerate(nodes):
        near = sorted(range(len(nodes)), key=lambda j: math.dist(a, nodes[j]))[1:4]
        for j in near:
            if math.dist(a, nodes[j]) < 150:
                edges.add((min(i, j), max(i, j)))
    edges = sorted(edges)
    out = [f'<path d="{"".join(f"M{nodes[i][0]:.0f},{nodes[i][1]:.0f}L{nodes[j][0]:.0f},{nodes[j][1]:.0f}" for i, j in edges)}" '
           f'stroke="{color}" stroke-opacity=".13" stroke-width=".8" fill="none"/>']
    for k, (x, y) in enumerate(nodes):
        r = rng.choice((1.4, 1.8, 2.2, 2.8))
        out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r}" fill="{color}" opacity=".45" class="{p}-nd" '
                   f'style="animation-delay:{rng.uniform(0, 5):.1f}s"/>')
    for s_i, (i, j) in enumerate(rng.sample(edges, min(signals, len(edges)))):
        (ax, ay), (bx, by) = nodes[i], nodes[j]
        if rng.random() < .5:
            ax, ay, bx, by = bx, by, ax, ay
        out.append(f'<path d="M{ax:.0f},{ay:.0f}L{bx:.0f},{by:.0f}" pathLength="1" stroke="{ICE}" stroke-width="3.2" '
                   f'stroke-linecap="round" stroke-dasharray="0.001 2" class="{p}-sig" style="animation-delay:{rng.uniform(0, 6):.2f}s"/>')
    doc.css.append(
        f"@keyframes {p}-nd{{0%,100%{{opacity:.25}}50%{{opacity:.85}}}}.{p}-nd{{animation:{p}-nd 5s ease-in-out infinite}}"
        f"@keyframes {p}-sig{{0%{{stroke-dashoffset:0;opacity:0}}4%{{opacity:1}}30%{{stroke-dashoffset:-1;opacity:1}}31%,100%{{stroke-dashoffset:-1;opacity:0}}}}"
        f".{p}-sig{{animation:{p}-sig 6s cubic-bezier(.4,0,.6,1) infinite both}}"
    )
    return "".join(out)


# ============================================================================
# Hero: particles swirl into a neon portrait, a scan line sweeps over it
# ============================================================================


def build_hero(data: dict) -> str:
    w, h = 1000, 430  # wide banner, not a square
    p = "hr"
    cycle = 20.0

    def at(t: float) -> str:
        return f"{100 * max(0.0, min(cycle, t)) / cycle:.3f}%"

    version = f"v{data['generated'][:4]}.{data['generated'][5:7]}"
    doc = Doc(p, w, h, f"{NAME}, {ROLE}",
              f"Hi, I'm {NAME}, {ROLE} in {PLACE}. My portrait assembles from a swirl of glowing particles, a scan line "
              "sweeps over the glowing particle portrait (mirrored aviator sunglasses), and a glint crosses the lenses. "
              "Behind me a faint neural network pulses with activations. A line types out what I work on: " + "; ".join(PHRASES)
              + f". {VALUE} Tags: " + ", ".join(CHIPS) + f". {data['commits']:,} commits, {data['repos_total']} repositories, "
              f"{data['pull_requests']} pull requests, on GitHub since {data['created'][:4]}. {DEGREE}, {SCHOOL}.")
    rng = random.Random(11)

    # --- backdrop ------------------------------------------------------------------------------
    doc.defs.append(
        f'<linearGradient id="{p}-bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0c1428"/>'
        f'<stop offset=".6" stop-color="#070b17"/><stop offset="1" stop-color="{BLACK}"/></linearGradient>'
        f'<radialGradient id="{p}-teal"><stop offset="0" stop-color="{TEAL}" stop-opacity=".30"/><stop offset=".5" stop-color="{TEAL}" stop-opacity=".08"/>'
        f'<stop offset="1" stop-color="{TEAL}" stop-opacity="0"/></radialGradient>'
        f'<radialGradient id="{p}-violet"><stop offset="0" stop-color="{VIOLET}" stop-opacity=".22"/><stop offset="1" stop-color="{VIOLET}" stop-opacity="0"/></radialGradient>'
        f'<radialGradient id="{p}-amber"><stop offset="0" stop-color="{AMBER}" stop-opacity=".18"/><stop offset="1" stop-color="{AMBER}" stop-opacity="0"/></radialGradient>'
    )
    back = [f'<rect width="{w}" height="{h}" fill="url(#{p}-bg)"/>', dot_grid(doc, 24, .05),
            f'<ellipse cx="170" cy="20" rx="430" ry="250" fill="url(#{p}-violet)"/>',
            f'<ellipse cx="760" cy="230" rx="380" ry="300" fill="url(#{p}-teal)" class="{p}-breathe"/>',
            f'<ellipse cx="990" cy="440" rx="320" ry="200" fill="url(#{p}-amber)"/>',
            neural_mesh(doc, rng, (440, 14, 994, h - 14), 40, avoid=(0, 50, 560, h), signals=18)]
    doc.css.append(f"@keyframes {p}-br{{0%,100%{{opacity:.8}}50%{{opacity:1}}}}.{p}-breathe{{animation:{p}-br 8s ease-in-out infinite}}")

    # --- the portrait -------------------------------------------------------------------------------
    photo, mask, meta = portrait_assets()
    sx, sy, sw = 512.0, 0.0, 482.0
    k = sw / meta["width"]
    sh = meta["height"] * k
    pcx, pcy = sx + sw * 0.5, 250.0
    # particles: grouped in horizontal bands so the scan line can hand each band to the photo
    bands = 14
    top, bottom = 20.0, float(h)
    scan_in, scan_in_end = 2.5, 3.8  # scan moves down: photo appears above it
    scan_out, scan_out_end = 16.4, 17.7  # scan moves up: photo disappears below it
    n_off, n_delay, n_col = 48, 8, 9
    doc.css.append("".join(f".{p}-pt .c{j}{{fill:{ramp(HOLOGRAM, j / (n_col - 1))}}}" for j in range(n_col)))
    for kk in range(n_off):
        ang = 2 * math.pi * kk / n_off + rng.uniform(-.1, .1)
        mag = rng.uniform(140, 330)
        dx, dy = math.cos(ang) * mag, math.sin(ang) * mag
        sw_ang = ang + math.radians(62)  # a swirl: the path bends on the way in
        mx, my = math.cos(sw_ang) * mag * .45, math.sin(sw_ang) * mag * .45
        ex, ey = dx * .6 + 160, dy * .6 - 120
        doc.css.append(
            f"@keyframes {p}o{kk}{{0%{{transform:translate({dx:.0f}px,{dy:.0f}px);opacity:0}}"
            f"{at(1.0)}{{transform:translate({mx:.0f}px,{my:.0f}px);opacity:.85}}"
            f"{at(2.3)},{at(17.9)}{{transform:translate(0,0);opacity:1}}"
            f"100%{{transform:translate({ex:.0f}px,{ey:.0f}px);opacity:0}}}}.{p}-pt .o{kk}{{animation-name:{p}o{kk}}}")
    doc.css.append(f".{p}-pt circle{{animation-duration:{cycle}s;animation-iteration-count:infinite;animation-fill-mode:both;"
                   f"animation-timing-function:cubic-bezier(.3,.6,.35,1)}}"
                   + "".join(f".{p}-pt .d{j}{{animation-delay:{j * 0.06:.2f}s}}" for j in range(n_delay)))
    band_svg: list[list[str]] = [[] for _ in range(bands)]
    for x, y, r, b in meta["particles"]:
        X, Y = sx + x * k, sy + y * k
        if Y > h + 4:
            continue
        band = min(bands - 1, max(0, int((Y - top) / (bottom - top) * bands)))
        outward = math.atan2(Y - pcy, X - pcx)
        kk = (round(outward / (2 * math.pi) * n_off) + rng.randint(-3, 3)) % n_off
        j = rng.randrange(n_delay)
        c = min(n_col - 1, int(b * (n_col - 1) + .5))
        band_svg[band].append(f'<circle cx="{X:.1f}" cy="{Y:.1f}" r="{r * k:.1f}" class="o{kk} d{j} c{c}"/>')
    particles = []
    for band in range(bands):
        mid = (band + .5) / bands
        t_out = scan_in + mid * (scan_in_end - scan_in)
        t_back = scan_out + (1 - mid) * (scan_out_end - scan_out)
        particles.append(f'<g class="{p}b{band}">{"".join(band_svg[band])}</g>')
    # the photo, revealed by a mask that grows downward and later shrinks back up
    doc.defs.append(f'<mask id="{p}-rv" maskUnits="userSpaceOnUse" x="{sx - 10}" y="0" width="{sw + 20}" height="{h}">'
                    f'<rect class="{p}-rv" x="{sx - 10}" y="{top}" width="{sw + 20}" height="{bottom - top}" fill="#fff"/>'
                    f'<rect x="{sx - 10}" y="0" width="{sw + 20}" height="{top}" fill="#fff" class="{p}-rvtop"/></mask>')
    doc.css.append(
        f".{p}-rv{{transform-box:fill-box;transform-origin:top;animation:{p}-rv {cycle}s linear infinite}}"
        f"@keyframes {p}-rv{{0%,{at(scan_in)}{{transform:scaleY(0)}}{at(scan_in_end)},{at(scan_out)}{{transform:scaleY(1)}}"
        f"{at(scan_out_end)},100%{{transform:scaleY(0)}}}}"
        f".{p}-rvtop{{animation:{p}-rvtop {cycle}s linear infinite}}"
        f"@keyframes {p}-rvtop{{0%,{at(scan_in)}{{opacity:0}}{at(scan_in + .05)},{at(scan_out_end - .05)}{{opacity:1}}{at(scan_out_end)},100%{{opacity:0}}}}"
    )
    lenses = [[(sx + x * k, sy + y * k) for x, y in lens] for lens in meta["lenses"]]
    doc.defs.append(f'<linearGradient id="{p}-glint" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                    f'<stop offset=".5" stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    glints, run = [], 0.0
    for i, lens in enumerate(lenses):
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in lens)
        doc.defs.append(f'<clipPath id="{p}-lens{i}"><polygon points="{pts}"/></clipPath>')
        x0, x1 = min(x for x, _ in lens), max(x for x, _ in lens)
        y0, y1 = min(y for _, y in lens), max(y for _, y in lens)
        cyl = (y0 + y1) / 2
        run = max(run, x1 - x0 + 200)
        glints.append(
            f'<g clip-path="url(#{p}-lens{i})"><g class="{p}-glint" style="animation-delay:{i * 0.16:.2f}s">'
            f'<rect x="{x0 - 72:.1f}" y="{y0 - 60:.1f}" width="36" height="{y1 - y0 + 120:.1f}" fill="url(#{p}-glint)" transform="rotate(24 {x0 - 54:.1f} {cyl:.1f})"/>'
            f'<rect x="{x0 - 100:.1f}" y="{y0 - 60:.1f}" width="10" height="{y1 - y0 + 120:.1f}" fill="url(#{p}-glint)" opacity=".7" transform="rotate(24 {x0 - 95:.1f} {cyl:.1f})"/></g></g>')
    doc.css.append(f"@keyframes {p}-glint{{0%,{at(6.0)}{{transform:translateX(0)}}{at(6.9)},{at(6.95)}{{transform:translateX({run:.0f}px)}}"
                   f"{at(7.0)},{at(12.0)}{{transform:translateX(0)}}{at(12.9)},100%{{transform:translateX({run:.0f}px)}}}}"
                   f".{p}-glint{{animation:{p}-glint {cycle}s cubic-bezier(.45,.05,.35,1) infinite}}")
    lx = sum(x for x, _ in lenses[-1]) / len(lenses[-1])
    ly = sum(y for _, y in lenses[-1]) / len(lenses[-1])
    doc.defs.append(f'<linearGradient id="{p}-flare" x1="0" x2="1"><stop offset="0" stop-color="{TEAL}" stop-opacity="0"/>'
                    f'<stop offset=".42" stop-color="{TEAL}" stop-opacity=".5"/><stop offset=".5" stop-color="#fff" stop-opacity=".95"/>'
                    f'<stop offset=".58" stop-color="{TEAL}" stop-opacity=".5"/><stop offset="1" stop-color="{TEAL}" stop-opacity="0"/></linearGradient>'
                    f'<radialGradient id="{p}-hot"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".3" stop-color="{ICE}" stop-opacity=".5"/>'
                    f'<stop offset="1" stop-color="{TEAL}" stop-opacity="0"/></radialGradient>')
    flare = (f'<g class="{p}-flare"><ellipse cx="{lx:.0f}" cy="{ly - 8:.0f}" rx="440" ry="2.4" fill="url(#{p}-flare)"/>'
             f'<ellipse cx="{lx:.0f}" cy="{ly - 8:.0f}" rx="170" ry="7" fill="url(#{p}-flare)" opacity=".35"/>'
             f'<circle cx="{lx:.0f}" cy="{ly - 8:.0f}" r="18" fill="url(#{p}-hot)"/></g>')
    doc.css.append(f"@keyframes {p}-flare{{0%,{at(6.4)}{{opacity:0}}{at(6.75)}{{opacity:1}}{at(7.3)},{at(12.4)}{{opacity:0}}"
                   f"{at(12.75)}{{opacity:1}}{at(13.3)},100%{{opacity:0}}}}.{p}-flare{{opacity:0;animation:{p}-flare {cycle}s ease-in-out infinite}}")
    # the neon particle portrait is the final look: the colour photo is never shown, only the lens glints ride on it
    photo_layer = f'<g mask="url(#{p}-rv)">{"".join(glints)}</g>'
    # the scan line rides the edge of the reveal
    doc.defs.append(f'<linearGradient id="{p}-scan" x1="0" x2="1"><stop offset="0" stop-color="{TEAL}" stop-opacity="0"/>'
                    f'<stop offset=".2" stop-color="{TEAL}" stop-opacity=".9"/><stop offset=".5" stop-color="#fff"/>'
                    f'<stop offset=".8" stop-color="{TEAL}" stop-opacity=".9"/><stop offset="1" stop-color="{TEAL}" stop-opacity="0"/></linearGradient>'
                    f'<linearGradient id="{p}-scang" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{TEAL}" stop-opacity="0"/>'
                    f'<stop offset="1" stop-color="{TEAL}" stop-opacity=".28"/></linearGradient>')
    scan = (f'<g class="{p}-scan"><rect x="{sx - 6}" y="{top - 36}" width="{sw + 12}" height="36" fill="url(#{p}-scang)"/>'
            f'<rect x="{sx - 6}" y="{top - 1.5}" width="{sw + 12}" height="3" fill="url(#{p}-scan)"/></g>')
    travel = bottom - top
    doc.css.append(
        f".{p}-scan{{opacity:0;animation:{p}-scan {cycle}s linear infinite}}"
        f"@keyframes {p}-scan{{0%,{at(scan_in - .01)}{{opacity:0;transform:translateY(0)}}{at(scan_in)}{{opacity:1;transform:translateY(0)}}"
        f"{at(scan_in_end)}{{opacity:1;transform:translateY({travel:.0f}px)}}{at(scan_in_end + .2)},{at(scan_out - .2)}{{opacity:0;transform:translateY({travel:.0f}px)}}"
        f"{at(scan_out)}{{opacity:1;transform:translateY({travel:.0f}px)}}{at(scan_out_end)}{{opacity:1;transform:translateY(0)}}"
        f"{at(scan_out_end + .15)},100%{{opacity:0;transform:translateY(0)}}}}"
    )
    # a little data dust drifting around the head while the photo holds
    dust = []
    for i in range(26):
        x, y = rng.uniform(sx + 30, sx + sw - 10), rng.uniform(30, h - 60)
        dust.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{rng.choice((1.1, 1.5, 2))}" fill="{ICE}" class="{p}-dust" '
                    f'style="animation-delay:{rng.uniform(0, 9):.1f}s"/>')
    doc.css.append(f"@keyframes {p}-dust{{0%{{transform:translateY(0);opacity:0}}20%{{opacity:.8}}100%{{transform:translateY(-70px);opacity:0}}}}"
                   f".{p}-dust{{opacity:0;animation:{p}-dust 9s ease-out infinite}}")
    portrait = (f'<g class="{p}-push"><g class="{p}-pt">{"".join(particles)}</g>{photo_layer}</g>{scan}{flare}'
                f'<g>{"".join(dust)}</g>')
    doc.css.append(f".{p}-push{{transform-box:view-box;transform-origin:{pcx:.0f}px 230px;animation:{p}-push 20s ease-in-out infinite alternate}}"
                   f"@keyframes {p}-push{{from{{transform:scale(1)}}to{{transform:scale(1.03)}}}}")

    # --- legibility shade ----------------------------------------------------------------------------
    doc.defs.append(f'<linearGradient id="{p}-left" x1="0" x2="1"><stop offset="0" stop-color="{BLACK}" stop-opacity=".82"/>'
                    f'<stop offset=".55" stop-color="{BLACK}" stop-opacity=".5"/><stop offset="1" stop-color="{BLACK}" stop-opacity="0"/></linearGradient>'
                    f'<linearGradient id="{p}-foot" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{BLACK}" stop-opacity="0"/>'
                    f'<stop offset="1" stop-color="{BLACK}" stop-opacity=".85"/></linearGradient>')
    shade = (f'<rect width="660" height="{h}" fill="url(#{p}-left)"/>'
             f'<rect y="{h - 70}" width="{w}" height="70" fill="url(#{p}-foot)"/>')

    # --- text ----------------------------------------------------------------------------------------
    x0 = 56
    text = []
    pill = f"{version}  ·  LATEST BUILD"
    pw = measure(pill, "mb", 9.5, 1.6) + 34
    text.append(f'<g class="{p}-in" style="animation-delay:.05s"><rect x="{x0}" y="30" width="{pw:.0f}" height="24" rx="12" fill="{TEAL}" '
                f'fill-opacity=".08" stroke="{TEAL}" stroke-opacity=".45"/><circle cx="{x0 + 14}" cy="42" r="3.6" fill="{TEAL}" class="{p}-live"/>'
                + doc.text(x0 + 25, 45.5, pill, "mb", 9.5, TEAL, ls=1.6) + "</g>")
    doc.css.append(f"@keyframes {p}-live{{0%,100%{{opacity:1}}50%{{opacity:.3}}}}.{p}-live{{animation:{p}-live 1.8s ease-in-out infinite}}")
    first, last = NAME.split(" ", 1)
    size = 66
    while measure(max(first, last, key=len), "hb", size) > 470:
        size -= 2
    doc.defs.append(f'<linearGradient id="{p}-n1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/>'
                    f'<stop offset="1" stop-color="#cfe6ff"/></linearGradient>'
                    f'<linearGradient id="{p}-n2" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{TEAL}"/>'
                    f'<stop offset=".55" stop-color="#8fb5ff"/><stop offset="1" stop-color="{VIOLET}"/></linearGradient>')
    for i, (word, base) in enumerate(((first, 114), (last, 178))):
        doc.defs.append(f'<clipPath id="{p}-nc{i}"><rect x="{x0 - 10}" y="{base - size * .86:.0f}" width="560" height="{size * 1.02:.0f}"/></clipPath>')
        t = doc.text(x0 - 3, base, word, "hb", size, f"url(#{p}-n{i + 1})", ls=-1.2)
        text.append(f'<g clip-path="url(#{p}-nc{i})"><g class="{p}-rise" style="animation-delay:{0.15 + i * 0.16:.2f}s">{t}</g></g>')
    doc.css.append(f"@keyframes {p}-rise{{from{{transform:translateY(105%)}}}}"
                   f".{p}-rise{{transform-box:fill-box;animation:{p}-rise 1.1s cubic-bezier(.2,.75,.15,1) both}}"
                   f"@keyframes {p}-in{{from{{opacity:0;transform:translateY(8px)}}}}.{p}-in{{animation:{p}-in .9s ease-out both}}")
    role_w = measure(ROLE, "d", 31)
    late = [doc.text(x0, 222, ROLE, "d", 31, IVORY),
            doc.text(x0 + role_w + 14, 221, PLACE.upper(), "mb", 10, MUTED, ls=2.2)]
    # typing line, one phrase at a time (per-letter reveal on a fixed monospace grid)
    ty, tsize = 264, 15.5
    cw = measure("M", "m", tsize)
    box_w = measure("> " + max(PHRASES, key=len), "m", tsize) + 40
    late.append(f'<rect x="{x0 - 12}" y="{ty - 24}" width="{box_w:.0f}" height="36" rx="10" fill="{BLACK}" fill-opacity=".55" stroke="{BORDER_HI}" stroke-opacity=".8"/>')
    late.append(doc.text(x0, ty, ">", "m", tsize, AMBER))
    tx = x0 + 2 * cw
    slot, gap = 3.8, 0.042
    total = slot * len(PHRASES)
    for i, phrase in enumerate(PHRASES):
        start, hide = i * slot + 0.3, i * slot + slot - 0.3
        hide_pct = hide / total * 100
        spans = []
        for j, ch in enumerate(phrase):
            if ch == " ":
                continue
            rp = (start + j * gap) / total * 100
            doc.css.append(f"@keyframes {p}t{i}-{j}{{0%,{rp:.3f}%{{opacity:0}}{rp + .01:.3f}%,{hide_pct:.3f}%{{opacity:1}}{hide_pct + .01:.3f}%,100%{{opacity:0}}}}")
            spans.append(f'<tspan x="{tx + j * cw:.1f}" style="animation-name:{p}t{i}-{j}">{esc(ch)}</tspan>')
            doc.use_glyphs("m", ch)
        late.append(f'<text y="{ty}" class="m {p}-ty {p}-tp{i}" font-size="{tsize}" fill="{ICE}">{"".join(spans)}</text>')
        s_pct, e_pct = start / total * 100, (start + len(phrase) * gap) / total * 100
        doc.css.append(
            f"@keyframes {p}c-{i}{{0%,{s_pct - .01:.3f}%{{opacity:0;transform:translateX(0)}}{s_pct:.3f}%{{opacity:1;transform:translateX(0);animation-timing-function:steps({len(phrase)},start)}}"
            f"{e_pct:.3f}%{{transform:translateX({len(phrase) * cw:.1f}px)}}{hide_pct:.3f}%{{opacity:1}}{hide_pct + .01:.3f}%,100%{{opacity:0}}}}")
        late.append(f'<g class="{p}-cur" style="animation-name:{p}c-{i}"><rect x="{tx:.1f}" y="{ty - 13}" width="2.4" height="17" fill="{AMBER}"/></g>')
    doc.css.append(
        f".{p}-ty tspan{{opacity:0;animation-duration:{total}s;animation-iteration-count:infinite;animation-timing-function:linear}}"
        f".{p}-cur{{opacity:0;animation-duration:{total}s;animation-iteration-count:infinite;animation-timing-function:linear}}"
        f"@media (prefers-reduced-motion:reduce){{.{p}-tp0 tspan{{opacity:1!important}}}}")
    for i, line in enumerate(wrap(VALUE, "s", 15.5, 470, 2)):
        late.append(doc.text(x0, 306 + i * 21, line, "s", 15.5, "#b9c3dc"))
    chip_svg, _ = chips(doc, x0, 344, CHIPS, TEAL, 12, 26, 8, 560, cls=f"{p}-in")
    late.append(chip_svg)
    stats = [(f"{data['commits']:,}", "commits"), (str(data["repos_total"]), "repos"), (str(data["pull_requests"]), "PRs"),
             (data["created"][:4], "on GitHub since")]
    sxp = x0
    for i, (num, label) in enumerate(stats):
        if label == "on GitHub since":
            item = doc.text(sxp, 398, label, "s", 12.5, MUTED) + doc.text(sxp + measure(label, "s", 12.5) + 6, 398, num, "sb", 12.5, IVORY)
            sxp += measure(label, "s", 12.5) + 6 + measure(num, "sb", 12.5)
        else:
            item = doc.text(sxp, 398, num, "sb", 12.5, IVORY) + doc.text(sxp + measure(num, "sb", 12.5) + 5, 398, label, "s", 12.5, MUTED)
            sxp += measure(num, "sb", 12.5) + 5 + measure(label, "s", 12.5)
        late.append(item)
        if i < len(stats) - 1:
            late.append(f'<circle cx="{sxp + 11:.1f}" cy="394" r="1.8" fill="{DIM}"/>')
            sxp += 22
    late.append(doc.text(x0, 418, f"{DEGREE.upper()} · {SCHOOL.upper()} · TAUGHT PYTHON TO 100+ STUDENTS", "mb", 9, DIM, ls=1.6))
    text.append(f'<g class="{p}-in" style="animation-delay:.6s">{"".join(late)}</g>')

    doc.body += back + [portrait, shade, vignette(doc, .55)] + text + [grain(doc, .06)]
    border = f'<rect x=".75" y=".75" width="{w - 1.5}" height="{h - 1.5}" rx="17.5" fill="none" stroke="{BORDER_HI}" stroke-opacity=".6" stroke-width="1.5"/>'
    return doc.render(border=border)


# ============================================================================
# 01 · Grounded answers (computed by scripts/grounded.py)
# ============================================================================


def build_answer(data: dict) -> str:
    w, h = 1000, 560
    p = "ga"
    cycle = 18.0

    def at(t: float) -> str:
        return f"{100 * max(0.0, min(cycle, t)) / cycle:.3f}%"

    ranked, verdicts = grounded.run(data)
    n_fixed = sum(v.status == "corrected" for v in verdicts)
    n_bad = sum(v.status == "unsupported" for v in verdicts)
    summary = (f"{len(verdicts)} claims · {len(verdicts) - n_bad} grounded · {n_fixed} wrong source caught and fixed"
               if not n_bad else f"{len(verdicts)} claims · {n_bad} unsupported")
    doc = Doc(p, w, h, "Grounded answers",
              f"A chat answer that cites its sources. Question: {grounded.QUESTION} Four sources are retrieved and ranked: "
              + "; ".join(f"[{s.id}] {s.title}, relevance {score:.2f}" for s, score in ranked)
              + ". The answer streams in word by word: " + " ".join(v.claim.text for v in verdicts)
              + " Then every citation is checked against its source. One claim cited the GitHub activity source for the "
              f"MSc; the checker flags it as the wrong source and corrects it to Education. Result: {summary}.")
    bg, over, border = cinema_background(doc, glow=(320, 40, VIOLET), grain_opacity=.05)
    doc.body.append(dot_grid(doc, 24, .045))
    fade_in, fade_out = 16.7, 17.3

    def window(name: str, t0: float, rise: float = .25, extra: str = "", rest: bool = True) -> None:
        """Visible from t0 until the loop fades. `rest` is what shows when nothing animates (the final frame)."""
        doc.css.append(f"@keyframes {name}{{0%,{at(t0)}{{opacity:0{extra and ';' + extra.split('|')[0]}}}"
                       f"{at(t0 + rise)},{at(fade_in)}{{opacity:1{extra and ';' + extra.split('|')[1]}}}{at(fade_out)},100%{{opacity:0}}}}"
                       f".{name}{{opacity:{1 if rest else 0};animation:{name} {cycle}s linear infinite}}")

    # --- chat panel ------------------------------------------------------------------------------
    cx0, cy0, cw, ch = 24, 22, 602, 516
    chat = [panel(cx0, cy0, cw, ch, 16, opacity=.8)]
    for i, color in enumerate((RED, AMBER, TEAL)):
        chat.append(f'<circle cx="{cx0 + 20 + i * 13}" cy="{cy0 + 19}" r="4" fill="{color}" opacity=".75"/>')
    chat.append(doc.text(cx0 + 66, cy0 + 23, "grounded-answer", "m", 11, MUTED))
    chat.append(doc.text(cx0 + cw - 18, cy0 + 23, "retrieve → generate → verify", "mb", 9, DIM, anchor="end", ls=1.2))
    chat.append(f'<line x1="{cx0}" y1="{cy0 + 38}" x2="{cx0 + cw}" y2="{cy0 + 38}" stroke="{BORDER}"/>')
    q = grounded.QUESTION
    qw = measure(q, "sb", 14.5) + 34
    qx = cx0 + cw - 18 - qw
    window(f"{p}-q", .2)
    chat.append(f'<g class="{p}-q"><rect x="{qx:.1f}" y="{cy0 + 54}" width="{qw:.1f}" height="38" rx="19" fill="{TEAL}" fill-opacity=".12" '
                f'stroke="{TEAL}" stroke-opacity=".45"/>' + doc.text(qx + 17, cy0 + 78, q, "sb", 14.5, IVORY) + "</g>")
    ay = cy0 + 124
    doc.defs.append(f'<linearGradient id="{p}-av" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{TEAL}"/>'
                    f'<stop offset="1" stop-color="{VIOLET}"/></linearGradient>')
    chat.append(f'<circle cx="{cx0 + 32}" cy="{ay}" r="13" fill="url(#{p}-av)"/>'
                f'<path d="M{cx0 + 32},{ay - 7} L{cx0 + 34},{ay - 2} L{cx0 + 39},{ay} L{cx0 + 34},{ay + 2} L{cx0 + 32},{ay + 7} '
                f'L{cx0 + 30},{ay + 2} L{cx0 + 25},{ay} L{cx0 + 30},{ay - 2}Z" fill="{BLACK}" opacity=".8"/>')
    chat.append(doc.text(cx0 + 54, ay + 4, "GROUNDED ANSWER", "mb", 9.5, MUTED, ls=2))
    # lay the answer out word by word, with a citation chip after each claim
    size, lh = 14.5, 25.5
    left, right_edge = cx0 + 24, cx0 + cw - 24
    x, y = left, ay + 40
    space = measure(" ", "s", size)
    t = 2.3
    per_word = 0.052
    items = []  # (kind, x, y, payload, time)
    claim_end = []
    for ci, v in enumerate(verdicts):
        for word in v.claim.text.split():
            ww = measure(word, "s", size)
            if x + ww > right_edge:
                x, y = left, y + lh
            items.append(("w", x, y, word, t))
            x += ww + space
            t += per_word
        chip_w = 34
        if x + chip_w > right_edge:
            x, y = left, y + lh
        items.append(("c", x, y, ci, t))
        claim_end.append(t)
        x += chip_w + space + 2
        t += per_word * 2
    gen_end = t
    check0 = gen_end + .5
    check_t = [check0 + i * .55 for i in range(len(verdicts))]
    for kind, x, y, payload, t0 in items:
        if kind == "w":
            n = f"{p}-w{len(doc.css)}"
            window(n, t0, .12)
            chat.append(doc.text(x, y, payload, "s", size, "#dfe6f5", cls=n))
            continue
        v = verdicts[payload]
        tc = check_t[payload]
        base = f"{p}-cb{payload}"
        window(base, t0, .15)
        chip = [f'<g class="{base}"><rect x="{x:.1f}" y="{y - 13}" width="34" height="18" rx="5" fill="#1a2440" stroke="#3b4a70"/>'
                + doc.text(x + 17, y + .5, str(v.claim.cited), "mb", 10, MUTED, anchor="middle") + "</g>"]
        ok_id = v.final if v.final is not None else v.claim.cited
        if v.status == "supported":
            n = f"{p}-ok{payload}"
            window(n, tc, .2)
            chip.append(f'<g class="{n}"><rect x="{x:.1f}" y="{y - 13}" width="34" height="18" rx="5" fill="#0e2a2c" stroke="{TEAL}"/>'
                        + doc.text(x + 11, y + .5, str(ok_id), "mb", 10, TEAL, anchor="middle") + check_mark(x + 18, y - 10, 12, TEAL, 1.7) + "</g>")
        else:
            bad = f"{p}-bad{payload}"
            doc.css.append(f"@keyframes {bad}{{0%,{at(tc)}{{opacity:0}}{at(tc + .15)},{at(tc + .9)}{{opacity:1}}{at(tc + 1.1)},100%{{opacity:0}}}}"
                           f".{bad}{{opacity:0;animation:{bad} {cycle}s linear infinite}}")
            chip.append(f'<g class="{bad}"><rect x="{x:.1f}" y="{y - 13}" width="34" height="18" rx="5" fill="#33240d" stroke="{AMBER}"/>'
                        + doc.text(x + 11, y + .5, str(v.claim.cited), "mb", 10, AMBER, anchor="middle") + cross_mark(x + 18, y - 10, 12, AMBER, 1.7) + "</g>")
            if v.status == "corrected":
                fix = f"{p}-fix{payload}"
                window(fix, tc + 1.0, .2)
                chip.append(f'<g class="{fix}"><rect x="{x:.1f}" y="{y - 13}" width="34" height="18" rx="5" fill="#0e2a2c" stroke="{TEAL}"/>'
                            + doc.text(x + 11, y + .5, str(v.final), "mb", 10, TEAL, anchor="middle") + check_mark(x + 18, y - 10, 12, TEAL, 1.7) + "</g>")
        chat.append("".join(chip))
    # the verification log: one line per claim, printed as each check runs
    by_src = {s.id: s for s, _ in ranked}
    log_y = y + 44
    chat.append(f'<line x1="{left}" y1="{log_y - 22}" x2="{right_edge}" y2="{log_y - 22}" stroke="{BORDER}" stroke-dasharray="2 4"/>')
    for i, v in enumerate(verdicts):
        n = f"{p}-log{i}"
        window(n, check_t[i] + (1.0 if v.status == "corrected" else .05), .15)
        ly = log_y + i * 19
        ok = v.status == "supported"
        mark = check_mark(left, ly - 10, 12, TEAL, 1.7) if v.status != "unsupported" else cross_mark(left, ly - 10, 12, AMBER, 1.7)
        if ok:
            line = f"claim {i + 1}  [{v.claim.cited}] {by_src[v.claim.cited].title.lower()}  support {v.support:.2f}"
            color = MUTED
        elif v.status == "corrected":
            fixed = grounded.support(v.claim.text, by_src[v.final])
            line = f"claim {i + 1}  [{v.claim.cited}] support {v.support:.2f} · wrong source → [{v.final}] {by_src[v.final].title.lower()} {fixed:.2f}"
            color = AMBER
        else:
            line = f"claim {i + 1}  no source supports it"
            color = AMBER
        chat.append(f'<g class="{n}">{mark}' + doc.text(left + 20, ly, line, "m", 10.5, color) + "</g>")
    # streaming indicator, then the verdict bar
    dots = "".join(f'<circle cx="{cx0 + 196 + i * 9}" cy="{ay}" r="2.6" fill="{TEAL}" class="{p}-dot" style="animation-delay:{i * .15:.2f}s"/>' for i in range(3))
    doc.css.append(f"@keyframes {p}-dot{{0%,100%{{opacity:.25}}50%{{opacity:1}}}}.{p}-dot{{animation:{p}-dot .9s ease-in-out infinite}}"
                   f"@keyframes {p}-gen{{0%,{at(2.1)}{{opacity:0}}{at(2.2)},{at(gen_end)}{{opacity:1}}{at(gen_end + .2)},100%{{opacity:0}}}}"
                   f".{p}-gen{{opacity:0;animation:{p}-gen {cycle}s linear infinite}}")
    chat.append(f'<g class="{p}-gen">{dots}</g>')
    sy = cy0 + ch - 50
    window(f"{p}-sum", check_t[-1] + .7, .3)
    chat.append(f'<g class="{p}-sum"><rect x="{cx0 + 16}" y="{sy}" width="{cw - 32}" height="34" rx="10" fill="#0e2a2c" stroke="{TEAL}" stroke-opacity=".6"/>'
                + check_mark(cx0 + 28, sy + 9, 16, TEAL, 2) + doc.text(cx0 + 52, sy + 22, summary, "sb", 12.5, IVORY)
                + doc.text(cx0 + cw - 30, sy + 22, f"SUPPORT ≥ {grounded.SUPPORT_THRESHOLD:.1f}", "mb", 9, TEAL, anchor="end", ls=1.4) + "</g>")
    doc.css.append(f"@keyframes {p}-chk{{0%,{at(check0 - .1)}{{opacity:0}}{at(check0 + .1)},{at(check_t[-1] + 1.1)}{{opacity:1}}{at(check_t[-1] + 1.3)},100%{{opacity:0}}}}"
                   f".{p}-chk{{opacity:0;animation:{p}-chk {cycle}s linear infinite}}")
    chat.append(f'<g class="{p}-chk">' + doc.text(cx0 + cw - 24, ay + 4, "VERIFYING CITATIONS…", "mb", 9, AMBER, anchor="end", ls=1.6) + "</g>")
    doc.body.append("".join(chat))

    # --- sources panel -----------------------------------------------------------------------------
    sx0, sw = 642, 334
    src = [panel(sx0, cy0, sw, ch, 16, opacity=.8)]
    src.append(doc.text(sx0 + 20, cy0 + 26, "RETRIEVED SOURCES", "mb", 10, TEAL, ls=2.4))
    src.append(doc.text(sx0 + sw - 20, cy0 + 26, f"TOP {len(ranked)}", "mb", 9, DIM, anchor="end", ls=1.6))
    window(f"{p}-qx", .6, .3)
    src.append(f'<g class="{p}-qx"><rect x="{sx0 + 16}" y="{cy0 + 40}" width="{sw - 32}" height="44" rx="9" fill="{BLACK}" fill-opacity=".5" stroke="{BORDER}"/>'
               + doc.text(sx0 + 28, cy0 + 58, "query expansion", "m", 9.5, DIM)
               + doc.text(sx0 + 28, cy0 + 75, '"rag" → "retrieval augmented generation"', "m", 10, AMBER) + "</g>")
    by_id = {s.id: (s, score) for s, score in ranked}
    top_score = max(score for _, score in ranked) or 1
    checked_against: dict[int, list[tuple[float, str]]] = {}
    for i, v in enumerate(verdicts):
        tc = check_t[i]
        if v.status == "corrected":
            checked_against.setdefault(v.claim.cited, []).append((tc, AMBER))
            checked_against.setdefault(v.final, []).append((tc + 1.0, TEAL))
        else:
            checked_against.setdefault(v.claim.cited, []).append((tc, TEAL if v.status == "supported" else AMBER))
    card_h, gap = 98, 9
    for i, (s, score) in enumerate(ranked):
        y = cy0 + 98 + i * (card_h + gap)
        n = f"{p}-sc{i}"
        window(n, 1.0 + i * .22, .3, "transform:translateY(8px)|transform:translateY(0)")
        g = [f'<rect x="{sx0 + 16}" y="{y}" width="{sw - 32}" height="{card_h}" rx="10" fill="#0c1426" stroke="{BORDER_HI}" stroke-opacity=".7"/>',
             f'<rect x="{sx0 + 28}" y="{y + 12}" width="26" height="18" rx="5" fill="{TEAL}" fill-opacity=".14" stroke="{TEAL}" stroke-opacity=".5"/>',
             doc.text(sx0 + 41, y + 25, str(s.id), "mb", 10, TEAL, anchor="middle"),
             doc.text(sx0 + 64, y + 25.5, s.title, "sb", 12.5, IVORY)]
        where = s.where if measure(s.where, "m", 9) < sw - 60 else s.where[:int((sw - 60) / measure("m", "m", 9)) - 1] + "…"
        g.append(doc.text(sx0 + 28, y + 44, where, "m", 9, DIM))
        lines = wrap(s.text, "s", 11, sw - 56)
        if len(lines) > 2:
            lines = lines[:2]
            while measure(lines[1] + "…", "s", 11) > sw - 56:
                lines[1] = lines[1].rsplit(" ", 1)[0]
            lines[1] += "…"
        for k2, line in enumerate(lines):
            g.append(doc.text(sx0 + 28, y + 62 + k2 * 14, line, "s", 11, MUTED))
        bw = (sw - 110) * score / top_score
        g.append(f'<rect x="{sx0 + 28}" y="{y + card_h - 12}" width="{sw - 110}" height="4" rx="2" fill="{BORDER}"/>')
        g.append(f'<rect x="{sx0 + 28}" y="{y + card_h - 12}" width="{max(bw, 2):.1f}" height="4" rx="2" fill="{TEAL}" class="{p}-bar" style="animation-delay:{1.1 + i * .22:.2f}s"/>')
        g.append(doc.text(sx0 + sw - 28, y + card_h - 7.5, f"{score:.2f}", "m", 9.5, MUTED, anchor="end"))
        # glow when a claim is checked against this source
        for j, (tc, color) in enumerate(checked_against.get(s.id, [])):
            gn = f"{p}-hl{s.id}-{j}"
            doc.css.append(f"@keyframes {gn}{{0%,{at(tc)}{{opacity:0}}{at(tc + .12)}{{opacity:1}}{at(tc + .6)},100%{{opacity:0}}}}"
                           f".{gn}{{opacity:0;animation:{gn} {cycle}s linear infinite}}")
            g.append(f'<rect x="{sx0 + 16}" y="{y}" width="{sw - 32}" height="{card_h}" rx="10" fill="{color}" fill-opacity=".08" stroke="{color}" stroke-width="1.6" class="{gn}"/>')
        src.append(f'<g class="{n}">{"".join(g)}</g>')
    doc.css.append(f"@keyframes {p}-bar{{from{{transform:scaleX(0)}}}}.{p}-bar{{transform-box:fill-box;transform-origin:left;animation:{p}-bar .8s cubic-bezier(.2,.7,.2,1) both}}")
    doc.body.append("".join(src))
    doc.body.append(over)
    return doc.render(bg, border)


# ============================================================================
# Project artwork (each drawn from what the project does)
# ============================================================================


def art_glyph(doc: Doc, meta: dict, x: float, y: float, w: float, h: float) -> str:
    """glyphroom turns a selfie into text characters, so its poster is my portrait in characters."""
    p = doc.p
    ramp = " .:-=+*%#@"
    rows = meta["glyph_levels"]
    cols = len(rows[0])
    pitch = w / cols
    size = pitch / 0.602
    lh = h / len(rows)
    doc.defs.append(f'<linearGradient id="{p}-gg" gradientUnits="userSpaceOnUse" x1="0" y1="{y}" x2="0" y2="{y + h}">'
                    f'<stop offset="0" stop-color="{TEAL}"/><stop offset=".55" stop-color="{ICE}"/><stop offset="1" stop-color="{AMBER}"/></linearGradient>')
    out = []
    for r, row in enumerate(rows):
        line = "".join(" " if c == " " else ramp[int(c)] for c in row)
        out.append(f'<g class="{p}-gr" style="animation-delay:{r * 0.07:.2f}s">'
                   + doc.text(x, y + (r + 0.85) * lh, line, "m", round(size, 2), f"url(#{p}-gg)", ls=0,
                              extra=' xml:space="preserve" style="white-space:pre"', art=True) + "</g>")
    doc.css.append(f"@keyframes {p}-gr{{0%,100%{{opacity:1}}50%{{opacity:.35}}}}.{p}-gr{{animation:{p}-gr 3.2s ease-in-out infinite}}")
    return "".join(out)


def art_face(doc: Doc, meta: dict, x: float, y: float, w: float, h: float) -> str:
    """OpenCV face recognition: my silhouette, a detection box that locks on, and landmarks."""
    p = doc.p
    hx0, hy0, hx1, hy1 = meta["head_box"]
    s = min(w / (hx1 - hx0), h / (hy1 - hy0)) * 1.0
    ox, oy = x + (w - (hx1 - hx0) * s) / 2 - hx0 * s, y + 6 - hy0 * s

    def T(px_, py_):
        return ox + px_ * s, oy + py_ * s

    sil = " ".join(f"{a:.1f},{b:.1f}" for a, b in (T(px_, py_) for px_, py_ in meta["silhouette"]))
    doc.defs.append(f'<linearGradient id="{p}-sil" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#16233f"/>'
                    f'<stop offset="1" stop-color="#0a1020"/></linearGradient>')
    out = [f'<polygon points="{sil}" fill="url(#{p}-sil)" stroke="{TEAL}" stroke-opacity=".55" stroke-width="1.2"/>']
    lens_c = [(sum(a for a, _ in L) / len(L), sum(b for _, b in L) / len(L)) for L in meta["lenses"]]
    (e1x, e1y), (e2x, e2y) = [T(a, b) for a, b in lens_c]
    nose = T((lens_c[0][0] + lens_c[1][0]) / 2 - 10, max(lens_c[0][1], lens_c[1][1]) + 95)
    mouth = T((lens_c[0][0] + lens_c[1][0]) / 2 - 4, max(lens_c[0][1], lens_c[1][1]) + 170)
    marks = [(e1x, e1y), (e2x, e2y), nose, (mouth[0] - 22, mouth[1]), (mouth[0] + 22, mouth[1] - 4)]
    for i, (mx, my) in enumerate(marks):
        out.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="2.6" fill="{AMBER}" class="{p}-lm" style="animation-delay:{1.0 + i * 0.12:.2f}s"/>')
    out.append(f'<path d="M{marks[0][0]:.1f},{marks[0][1]:.1f} L{marks[2][0]:.1f},{marks[2][1]:.1f} L{marks[1][0]:.1f},{marks[1][1]:.1f} '
               f'M{marks[2][0]:.1f},{marks[2][1]:.1f} L{marks[3][0]:.1f},{marks[3][1]:.1f} M{marks[2][0]:.1f},{marks[2][1]:.1f} L{marks[4][0]:.1f},{marks[4][1]:.1f}" '
               f'fill="none" stroke="{AMBER}" stroke-opacity=".5" stroke-width=".9" class="{p}-lm" style="animation-delay:1.6s"/>')
    face_box = meta.get("face_box") or [min(lens_c[0][0], lens_c[1][0]) - 20, min(lens_c[0][1], lens_c[1][1]) - 175,
                                         max(lens_c[0][0], lens_c[1][0]) + 215, max(lens_c[0][1], lens_c[1][1]) + 290]
    fx0, fy0 = T(face_box[0], face_box[1])
    fx1, fy1 = T(face_box[2], face_box[3])
    bwid, bhei = fx1 - fx0, fy1 - fy0
    c = 12
    brackets = (f"M{fx0},{fy0 + c} V{fy0} H{fx0 + c} M{fx1 - c},{fy0} H{fx1} V{fy0 + c} "
                f"M{fx1},{fy1 - c} V{fy1} H{fx1 - c} M{fx0 + c},{fy1} H{fx0} V{fy1 - c}")
    out.append(f'<g class="{p}-lock"><rect x="{fx0:.1f}" y="{fy0:.1f}" width="{bwid:.1f}" height="{bhei:.1f}" fill="none" '
               f'stroke="{TEAL}" stroke-opacity=".45"/><path d="{brackets}" fill="none" stroke="{TEAL}" stroke-width="2.2" stroke-linecap="round"/>'
               f'<rect x="{fx0:.1f}" y="{fy0 - 16:.1f}" width="96" height="14" rx="2" fill="{TEAL}"/>'
               + doc.text(fx0 + 5, fy0 - 5.5, "FACE DETECTED", "mb", 8, BLACK, ls=.6) + "</g>")
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="2" fill="{TEAL}" opacity=".5" class="{p}-scan"/>')
    doc.css.append(
        f".{p}-lock{{transform-box:fill-box;transform-origin:center;animation:{p}-lock 5s cubic-bezier(.2,.8,.2,1) infinite}}"
        f"@keyframes {p}-lock{{0%{{transform:scale(1.5);opacity:0}}18%{{opacity:.6}}30%,88%{{transform:scale(1);opacity:1}}100%{{transform:scale(1);opacity:0}}}}"
        f".{p}-lm{{animation:{p}-lm 5s ease-out infinite}}@keyframes {p}-lm{{0%,30%{{opacity:0}}40%,88%{{opacity:1}}100%{{opacity:0}}}}"
        f".{p}-scan{{animation:{p}-scan 2.5s linear infinite}}@keyframes {p}-scan{{from{{transform:translateY(0)}}to{{transform:translateY({h:.0f}px)}}}}"
    )
    return "".join(out)


DINO = [  # an original pixel sauropod, facing right (X = body)
    "..............XXX.",
    ".............XXXXX",
    ".............XX...",
    "............XX....",
    "...........XX.....",
    "..........XX......",
    "....XXXXXXXX......",
    "..XXXXXXXXXXX.....",
    "XXXXXXXXXXXXX.....",
    "...XXXXXXXXX......",
]
LEGS_A = ["...XX.....XX......", "...XX.....XX......"]
LEGS_B = ["....XX...XX.......", "...XX.....XX......"]
CACTUS = ["..X..", "..X.X", "X.X.X", "X.XXX", "XXX..", "..X..", "..X.."]


def _pixels(rows: list[str], x: float, y: float, px: float, color: str) -> str:
    d = "".join(f"M{x + c * px:.1f},{y + r * px:.1f}h{px}v{px}h{-px}z" for r, row in enumerate(rows) for c, ch in enumerate(row) if ch == "X")
    return f'<path d="{d}" fill="{color}"/>'


def art_dino(doc: Doc, x: float, y: float, w: float, h: float) -> str:
    """A script that plays the dino game on its own: it jumps every cactus, hands off the keyboard."""
    p = doc.p
    px = 5.0
    ground = y + h - 36
    dino_h = (len(DINO) + 2) * px
    dx = x + 26
    out = [f'<rect x="{x}" y="{ground}" width="{w}" height="1.4" fill="{TEAL}" opacity=".6"/>']
    pebbles = "".join(f'<rect x="{x + i * 23 + (i * 7) % 11:.0f}" y="{ground + 6 + (i * 5) % 9:.0f}" width="{2 + i % 3}" height="1.4" fill="{TEAL}" opacity=".35"/>' for i in range(22))
    out.append(f'<g class="{p}-gnd">{pebbles}</g>')
    stars = "".join(f'<rect x="{x + 18 + (i * 47) % (w - 30):.0f}" y="{y + 40 + (i * 29) % 70:.0f}" width="2" height="2" fill="{IVORY}" opacity="{.25 + (i % 3) * .15:.2f}"/>' for i in range(9))
    out.append(stars)
    body = _pixels(DINO, dx, ground - dino_h, px, IVORY)
    legs = (f'<g class="{p}-la">{_pixels(LEGS_A, dx, ground - 2 * px, px, IVORY)}</g>'
            f'<g class="{p}-lb">{_pixels(LEGS_B, dx, ground - 2 * px, px, IVORY)}</g>')
    out.append(f'<g class="{p}-jump">{body}{legs}<rect x="{dx + 15 * px}" y="{ground - dino_h + px}" width="{px * .8}" height="{px * .8}" fill="{BLACK}"/></g>')
    cactus = _pixels(CACTUS, x + w + 8, ground - len(CACTUS) * px, px, TEAL)
    out.append(f'<g class="{p}-cactus">{cactus}</g>')
    out.append(f'<circle cx="{x + 16}" cy="{y + 16}" r="3.5" fill="{RED}" class="{p}-rec"/>'
               + doc.text(x + 25, y + 19.5, "AUTOPILOT ON", "mb", 8.5, IVORY, ls=1.4, opacity=.8))
    run = w + 40
    doc.css.append(
        f".{p}-jump{{animation:{p}-jump 2.4s infinite}}@keyframes {p}-jump{{0%,38%{{transform:translateY(0);animation-timing-function:cubic-bezier(.2,.7,.4,1)}}"
        f"52%{{transform:translateY(-52px);animation-timing-function:cubic-bezier(.6,0,.8,.3)}}66%,100%{{transform:translateY(0)}}}}"
        f".{p}-cactus{{animation:{p}-cactus 2.4s linear infinite}}@keyframes {p}-cactus{{from{{transform:translateX(0)}}to{{transform:translateX(-{run:.0f}px)}}}}"
        f".{p}-gnd{{animation:{p}-gnd 1.2s linear infinite}}@keyframes {p}-gnd{{to{{transform:translateX(-23px)}}}}"
        f".{p}-la{{animation:{p}-step .3s steps(1) infinite}}.{p}-lb{{animation:{p}-step .3s steps(1) infinite reverse}}"
        f"@keyframes {p}-step{{0%{{opacity:1}}50%{{opacity:0}}}}"
        f".{p}-rec{{animation:{p}-rec 1.6s ease-in-out infinite}}@keyframes {p}-rec{{0%,100%{{opacity:1}}50%{{opacity:.25}}}}"
    )
    return "".join(out)


def art_tree(doc: Doc, x: float, y: float, w: float, h: float) -> str:
    """Data structures: a binary search tree visited breadth-first, then read back in order."""
    p = doc.p
    values = [8, 4, 12, 2, 6, 10, 14]
    pos = []
    for i in range(7):
        level = 0 if i == 0 else (1 if i < 3 else 2)
        idx = i - (0, 1, 3)[level]
        count = 2 ** level
        pos.append((x + w * (idx + 0.5) / count, y + 34 + level * 54))
    out = []
    for i in range(1, 7):
        parent = (i - 1) // 2
        (x1, y1), (x2, y2) = pos[parent], pos[i]
        out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{TEAL}" stroke-width="1.4" class="{p}-edge" style="animation-delay:{i * 0.42:.2f}s"/>')
    for i, ((nx, ny), v) in enumerate(zip(pos, values)):
        out.append(f'<g class="{p}-node" style="animation-delay:{i * 0.42:.2f}s"><circle cx="{nx:.1f}" cy="{ny:.1f}" r="13" fill="{INK}" stroke="{TEAL}" stroke-width="1.6"/>'
                   + doc.text(nx, ny + 4.5, str(v), "nb", 12.5, IVORY, anchor="middle") + "</g>")
    out.append(f'<g class="{p}-inorder">' + doc.text(x + w / 2, y + h - 10, "IN ORDER: 2 4 6 8 10 12 14", "mb", 8.5, AMBER, anchor="middle", ls=1.2) + "</g>")
    doc.css.append(
        f".{p}-node,.{p}-edge{{animation:{p}-visit 6s ease-out infinite both}}"
        f"@keyframes {p}-visit{{0%{{opacity:.18}}6%,86%{{opacity:1}}100%{{opacity:.18}}}}"
        f".{p}-inorder{{animation:{p}-io 6s ease-out infinite both}}@keyframes {p}-io{{0%,52%{{opacity:0}}58%,86%{{opacity:1}}100%{{opacity:0}}}}"
    )
    return "".join(out)



# ============================================================================
# Section titles (transparent; one file for dark mode, one for light)
# ============================================================================

TITLES = {  # file stem: (number, title, logline)
    "answer": ("01", "Grounded answers", "Ask a question, get an answer that cites its sources."),
    "card": ("02", "Model card", "The spec sheet, in the format AI people read."),
    "system": ("03", "How I build AI systems", "From raw events to a cited answer, end to end."),
    "radar": ("04", "The AI radar", "What I ship with, build with, explore and watch."),
    "stream": ("05", "Idempotent by design", "Every event lands once, even when it arrives twice."),
    "shipped": ("06", "Shipped in public", "Four projects you can open today."),
    "metrics": ("07", "Live metrics", "Refreshed daily from GitHub."),
    "hood": ("08", "Under the hood", "The code behind the demos on this page."),
}


def build_title(key: str, dark: bool) -> str:
    num, title, logline = TITLES[key]
    w, h = 1000, 140
    p = f"tt{key[:3]}{'d' if dark else 'l'}"
    doc = Doc(p, w, h, title, f"Section {num}: {title}. {logline}")
    ink, lab, soft, dot = (IVORY, TEAL, MUTED, TEAL) if dark else ("#121a2e", "#0d7d73", "#59637a", "#0d7d73")
    cx = w / 2
    tw = measure(title, "h", 40, -.4)
    doc.body.append(doc.text(cx, 34, f"// {num}", "mb", 11, lab, anchor="middle", ls=2))
    doc.body.append(doc.text(cx, 84, title, "h", 40, ink, anchor="middle", ls=-.4))
    doc.body.append(doc.text(cx, 118, logline, "d", 17.5, soft, anchor="middle"))
    # tokens on either side: a pulse runs outward along them, like attention spreading
    for side in (-1, 1):
        for i in range(8):
            x = cx + side * (tw / 2 + 34 + i * 15)
            r = 2.6 - i * .18
            doc.body.append(f'<circle cx="{x:.1f}" cy="70" r="{r:.2f}" fill="{dot}" class="{p}-tok" style="animation-delay:{i * .12:.2f}s"/>')
    doc.css.append(f"@keyframes {p}-tok{{0%,100%{{opacity:.18}}12%{{opacity:1}}30%{{opacity:.18}}}}.{p}-tok{{animation:{p}-tok 2.6s ease-out infinite}}")
    return doc.render(clip_radius=None)


# ============================================================================
# 02 · Model card (about)
# ============================================================================


def particle_avatar(doc: Doc, meta: dict, cx: float, cy: float, r: float) -> str:
    """The same particle portrait as the hero, as a small round avatar."""
    p = doc.p
    x0, y0, x1, y1 = 40, 0, 620, 620
    s = 2 * r / (x1 - x0)
    doc.defs.append(f'<clipPath id="{p}-av"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath>')
    dots = "".join(f'<circle cx="{cx - r + (x - x0) * s:.1f}" cy="{cy - r + (y - y0) * s:.1f}" r="{rr * s:.2f}" fill="{ramp(HOLOGRAM, b)}"/>'
                   for x, y, rr, b in meta["avatar_particles"])
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#070b17"/><g clip-path="url(#{p}-av)">{dots}</g>'
            f'<circle cx="{cx}" cy="{cy}" r="{r + 4}" fill="none" stroke="{TEAL}" stroke-opacity=".55" stroke-width="1.4" '
            f'stroke-dasharray="3 5" class="{p}-ring"/>')


def build_card(data: dict) -> str:
    w, h = 1000, 586
    p = "mc"
    updated = dt.date.fromisoformat(data["generated"]).strftime("%b %-d, %Y")
    doc = Doc(p, w, h, f"Model card: {NAME}",
              f"My profile written as an AI model card. Id: {USER} / senior-ai-developer. Tags: {', '.join(TAGS)}. "
              f"Live stats: {data['commits']} commits, {data['repos_total']} repositories, {data['pull_requests']} pull requests, "
              f"{data['stars']} stars. Description: a Senior AI Developer in Toronto who builds retrieval-augmented generation "
              "applications, Python APIs and streaming data pipelines, pre-trained on test automation. Intended uses, training "
              "(MSc Computer Science at Western University, Python teaching assistant to 100+ students), an evaluation table that "
              "points at the demos on this page, limitations, and a citation block.")
    bg, over, border = cinema_background(doc, glow=(160, 60, TEAL), grain_opacity=.05)
    doc.body.append(dot_grid(doc, 24, .04))
    _, _, meta = portrait_assets()
    doc.body.append(particle_avatar(doc, meta, 92, 84, 50))
    doc.css.append(f".{p}-ring{{transform-box:fill-box;transform-origin:center;animation:{p}-spin 30s linear infinite}}"
                   f"@keyframes {p}-spin{{to{{transform:rotate(360deg)}}}}")
    x = 166
    owner = f"{USER} / "
    doc.body.append(doc.text(x, 66, owner, "m", 17, MUTED) + doc.text(x + measure(owner, "m", 17), 66, "senior-ai-developer", "mb", 17, IVORY))
    stats = [("star", f"{data['stars']}", "stars"), ("code", f"{data['commits']:,}", "commits"), ("grid", str(data["repos_total"]), "repos"),
             ("fork", str(data["pull_requests"]), "pull requests")]
    sx = x
    for ico, num, label in stats:
        doc.body.append(icon(ico, sx, 80, 14, MUTED) + doc.text(sx + 20, 92, num, "sb", 12.5, IVORY)
                        + doc.text(sx + 24 + measure(num, "sb", 12.5), 92, label, "s", 12.5, MUTED))
        sx += 24 + measure(num, "sb", 12.5) + measure(label, "s", 12.5) + 22
    doc.body.append(doc.text(w - 40, 66, f"UPDATED {updated.upper()}", "mb", 9.5, TEAL, anchor="end", ls=1.6))
    tag_svg, _ = chips(doc, x, 106, TAGS, BLUE, 11, 22, 6, w - 40)
    doc.body.append(tag_svg)
    doc.body.append(f'<line x1="40" y1="150" x2="{w - 40}" y2="150" stroke="{BORDER}"/>')

    def heading(x, y, t):
        return doc.text(x, y, "#", "mb", 13, TEAL) + doc.text(x + 16, y, t, "h", 16, IVORY)

    # left column: what it is, what it's for, what it learned from
    lx, ly, lw = 40, 186, 450
    out = [heading(lx, ly, "Model description")]
    desc = ("A Senior AI Developer based in Toronto who builds retrieval-augmented generation applications, Python APIs and "
            "streaming data pipelines. Pre-trained on test automation, so it checks what happens when a model retrieves the "
            "wrong source, or a service receives the same event twice.")
    for i, line in enumerate(wrap(desc, "s", 13, lw)):
        out.append(doc.text(lx, ly + 26 + i * 19, line, "s", 13, "#c3cce2"))
    ly2 = ly + 26 + len(wrap(desc, "s", 13, lw)) * 19 + 20
    out.append(heading(lx, ly2, "Intended uses"))
    uses = ["Production RAG with grounded, cited answers", "LLM applications served with Python and FastAPI",
            "Real-time pipelines on Kafka, PySpark and Delta Lake", "Evals that catch the wrong source before users do"]
    for i, u in enumerate(uses):
        yy = ly2 + 26 + i * 21
        out.append(f'<circle cx="{lx + 5}" cy="{yy - 4}" r="2.4" fill="{TEAL}"/>' + doc.text(lx + 16, yy, u, "s", 13, "#c3cce2"))
    ly3 = ly2 + 26 + len(uses) * 21 + 18
    out.append(heading(lx, ly3, "Training"))
    out.append(doc.text(lx, ly3 + 26, f"{DEGREE}, {SCHOOL}", "s", 13, "#c3cce2"))
    out.append(doc.text(lx, ly3 + 46, "Python teaching assistant to 100+ students", "s", 13, "#c3cce2"))
    # right column: evaluation, limitations, how to cite
    rx, rw = 530, 430
    out.append(heading(rx, ly, "Evaluation"))
    rows = [("Grounding", "pass", "every claim cites a retrieved source", "see 01"),
            ("Wrong-source retrieval", "caught", "the checker fixes the citation", "see 01"),
            ("Duplicate events", "applied once", "the consumer skips the repeat", "see 05"),
            ("Teaching", "100+", "Python students at Western", "")]
    ty = ly + 22
    out.append(f'<rect x="{rx}" y="{ty}" width="{rw}" height="{24 + len(rows) * 30}" rx="10" fill="#0b1224" stroke="{BORDER}"/>')
    for j, (head, x_off) in enumerate((("BENCHMARK", 14), ("RESULT", 196), ("NOTE", 306))):
        out.append(doc.text(rx + x_off, ty + 16, head, "mb", 8.5, DIM, ls=1.6))
    for i, (name, result, note, ref) in enumerate(rows):
        yy = ty + 42 + i * 30
        out.append(f'<line x1="{rx + 10}" y1="{yy - 19}" x2="{rx + rw - 10}" y2="{yy - 19}" stroke="{BORDER}" stroke-opacity=".7"/>')
        out.append(doc.text(rx + 14, yy, name, "sb", 12, IVORY))
        out.append(check_mark(rx + 194, yy - 11, 13, TEAL, 1.8) + doc.text(rx + 212, yy, result, "mb", 10.5, TEAL))
        for k2, line in enumerate(wrap(note, "s", 10.5, rw - 316)[:2]):
            out.append(doc.text(rx + 306, yy - 4 + k2 * 12, line, "s", 10.5, MUTED))
    ly4 = ty + 24 + len(rows) * 30 + 34
    out.append(heading(rx, ly4, "Limitations"))
    out.append(doc.text(rx, ly4 + 28, "Will always ask what happens when it goes wrong.", "d", 16, IVORY))
    out.append(doc.text(rx, ly4 + 50, "Declines to apply the same event twice.", "d", 16, IVORY))
    cite = ["@engineer{aggarwal" + data["generated"][:4] + ",", "  role     = {Senior AI Developer},",
            "  location = {Toronto, Canada},", "  focus    = {RAG, LLM apps, streaming data}", "}"]
    cy = ly4 + 76
    out.append(f'<rect x="{rx}" y="{cy}" width="{rw}" height="{20 + len(cite) * 15}" rx="10" fill="{BLACK}" fill-opacity=".55" stroke="{BORDER}"/>')
    for i, line in enumerate(cite):
        out.append(doc.text(rx + 14, cy + 22 + i * 15, line, "m", 10.5, AMBER if i == 0 else "#aeb8d3",
                            extra=' xml:space="preserve" style="white-space:pre"'))
    doc.body.append(f'<g class="{p}-in">{"".join(out)}</g>')
    doc.css.append(f"@keyframes {p}-in{{from{{opacity:0;transform:translateY(8px)}}}}.{p}-in{{animation:{p}-in .8s ease-out both}}")
    doc.body.append(over)
    return doc.render(bg, border)


# ============================================================================
# 03 · How I build AI systems (an architecture that moves)
# ============================================================================


def build_system() -> str:
    w, h = 1000, 470
    p = "sy"
    online = [("Question", "user or agent", "", "search"), ("FastAPI", "auth · streaming", "", "bolt"),
              ("Hybrid retrieval", "vector + keyword", "", "layers"), ("Rerank", "cross-encoder", "", "spark2"),
              ("LLM", "GPT · Claude", "Gemini · Llama", "code"), ("Citation check", "evals · grounding", "", "check"),
              ("Answer", "cited · streamed", "", "stream")]
    offline = [("Events", "Kafka topics", "", "stream"), ("Dedupe", "idempotent consumer", "", "repeat"),
               ("PySpark", "stream processing", "", "spark2"), ("Delta Lake", "on Databricks", "", "grid"),
               ("Chunk + embed", "embeddings", "", "layers"), ("Vector store", "kept fresh", "", "search")]
    doc = Doc(p, w, h, "How I build AI systems",
              "An animated architecture in two lanes. Online, answering a question: " + " → ".join(n for n, *_ in online)
              + ". Offline, keeping knowledge fresh: " + " → ".join(n for n, *_ in offline)
              + ", which feeds hybrid retrieval. Requests flow as teal pulses and events as amber pulses; a duplicate event "
              "is dropped at the dedupe step.")
    bg, over, border = cinema_background(doc, glow=(500, 40, BLUE), grain_opacity=.05)
    doc.body.append(dot_grid(doc, 24, .05))
    nw, nh = 124, 78

    def node(x, y, name, cap1, cap2, ico, color):
        out = [f'<rect x="{x}" y="{y}" width="{nw}" height="{nh}" rx="12" fill="#0c1428" stroke="{color}" stroke-opacity=".55"/>',
               f'<rect x="{x + 12}" y="{y + 12}" width="26" height="26" rx="7" fill="{color}" fill-opacity=".12" stroke="{color}" stroke-opacity=".5"/>',
               icon(ico, x + 17, y + 17, 16, color, 1.5)]
        size = fit_size(name, "sb", nw - 52, 12.5)
        out.append(doc.text(x + 46, y + 30, name, "sb", size, IVORY))
        out.append(doc.text(x + 12, y + 56, cap1, "m", 9, MUTED))
        if cap2:
            out.append(doc.text(x + 12, y + 69, cap2, "m", 9, MUTED))
        return "".join(out)

    xs = [20 + i * 136 for i in range(7)]
    y_on, y_off = 112, 318
    doc.body.append(doc.text(24, y_on - 22, "ONLINE · ANSWERING A QUESTION", "mb", 10, TEAL, ls=2.4))
    doc.body.append(doc.text(24, y_off - 22, "OFFLINE · KEEPING KNOWLEDGE FRESH", "mb", 10, AMBER, ls=2.4))
    paths_on = "".join(f"M{xs[i] + nw:.0f},{y_on + nh / 2:.0f}H{xs[i + 1]:.0f}" for i in range(6))
    paths_off = "".join(f"M{xs[i] + nw:.0f},{y_off + nh / 2:.0f}H{xs[i + 1]:.0f}" for i in range(5))
    doc.body.append(f'<path d="{paths_on}" stroke="{TEAL}" stroke-opacity=".35" stroke-width="1.4"/>')
    doc.body.append(f'<path d="{paths_off}" stroke="{AMBER}" stroke-opacity=".35" stroke-width="1.4"/>')
    for i in range(6):
        ax = xs[i + 1]
        doc.body.append(f'<path d="M{ax - 6},{y_on + nh / 2 - 4} L{ax},{y_on + nh / 2} L{ax - 6},{y_on + nh / 2 + 4}" fill="none" stroke="{TEAL}" stroke-opacity=".7" stroke-width="1.4"/>')
    for i in range(5):
        ax = xs[i + 1]
        doc.body.append(f'<path d="M{ax - 6},{y_off + nh / 2 - 4} L{ax},{y_off + nh / 2} L{ax - 6},{y_off + nh / 2 + 4}" fill="none" stroke="{AMBER}" stroke-opacity=".7" stroke-width="1.4"/>')
    # the vector store feeds retrieval: an elbow connector up and left
    vx, rx_ = xs[5] + nw / 2, xs[2] + nw / 2
    feed = f"M{vx:.0f},{y_off} V{y_off - 40} Q{vx:.0f},{y_off - 52} {vx - 12:.0f},{y_off - 52} H{rx_ + 12:.0f} Q{rx_:.0f},{y_off - 52} {rx_:.0f},{y_off - 64} V{y_on + nh}"
    doc.body.append(f'<path d="{feed}" fill="none" stroke="{VIOLET}" stroke-opacity=".5" stroke-width="1.4" stroke-dasharray="4 4"/>')
    doc.body.append(doc.text((vx + rx_) / 2, y_off - 60, "fresh context for retrieval", "d", 13.5, VIOLET, anchor="middle"))
    # pulses
    lane_on = f"M{xs[0] + nw:.0f},{y_on + nh / 2:.0f}H{xs[6]:.0f}"
    lane_off = f"M{xs[0] + nw:.0f},{y_off + nh / 2:.0f}H{xs[5]:.0f}"
    pulses = []
    for i in range(3):
        pulses.append(f'<path d="{lane_on}" pathLength="1" stroke="{ICE}" stroke-width="5" stroke-linecap="round" stroke-dasharray="0.001 2" '
                      f'class="{p}-on" style="animation-delay:{-i * 1.6:.1f}s" fill="none"/>')
        pulses.append(f'<path d="{lane_off}" pathLength="1" stroke="#ffd08a" stroke-width="5" stroke-linecap="round" stroke-dasharray="0.001 2" '
                      f'class="{p}-off" style="animation-delay:{-i * 1.9:.1f}s" fill="none"/>')
    pulses.append(f'<path d="{feed}" pathLength="1" stroke="{VIOLET}" stroke-width="4.5" stroke-linecap="round" stroke-dasharray="0.001 2" class="{p}-feed" fill="none"/>')
    # a duplicate event that dies at the dedupe step
    dup_path = f"M{xs[0] + nw:.0f},{y_off + nh / 2 - 12:.0f}H{xs[1] + 30:.0f}"
    pulses.append(f'<path d="{dup_path}" pathLength="1" stroke="{RED}" stroke-width="5" stroke-linecap="round" stroke-dasharray="0.001 2" class="{p}-dup" fill="none"/>')
    pulses.append(f'<g class="{p}-x">' + cross_mark(xs[1] + 20, y_off + nh / 2 - 22, 20, RED, 2.2)
                  + doc.text(xs[1] + 30, y_off - 6, "duplicate skipped", "mb", 8.5, RED, anchor="middle", ls=.6) + "</g>")
    doc.css.append(
        f".{p}-on{{animation:{p}-run 4.8s linear infinite}}.{p}-off{{animation:{p}-run 5.7s linear infinite}}"
        f"@keyframes {p}-run{{from{{stroke-dashoffset:0}}to{{stroke-dashoffset:-1}}}}"
        f".{p}-feed{{animation:{p}-feed 4.2s ease-in-out infinite}}@keyframes {p}-feed{{0%{{stroke-dashoffset:0;opacity:0}}10%{{opacity:1}}70%{{stroke-dashoffset:-1;opacity:1}}71%,100%{{opacity:0;stroke-dashoffset:-1}}}}"
        f".{p}-dup{{animation:{p}-dup 6s ease-in infinite}}@keyframes {p}-dup{{0%{{stroke-dashoffset:0;opacity:0}}5%{{opacity:1}}40%{{stroke-dashoffset:-1;opacity:1}}44%,100%{{stroke-dashoffset:-1;opacity:0}}}}"
        f".{p}-x{{opacity:0;animation:{p}-x 6s ease-out infinite}}@keyframes {p}-x{{0%,39%{{opacity:0}}44%,70%{{opacity:1}}80%,100%{{opacity:0}}}}"
    )
    doc.body.append("".join(pulses))
    for i, (name, c1, c2, ico) in enumerate(online):
        doc.body.append(node(xs[i], y_on, name, c1, c2, ico, TEAL if i != 4 else VIOLET))
    for i, (name, c1, c2, ico) in enumerate(offline):
        doc.body.append(node(xs[i], y_off, name, c1, c2, ico, AMBER))
    doc.body.append(doc.text(w / 2, h - 28, "Every answer is grounded in retrieved sources. Every event is applied once.", "d", 17, IVORY, anchor="middle"))
    doc.body.append(over)
    return doc.render(bg, border)


# ============================================================================
# 04 · The AI radar
# ============================================================================

RING_COLOR = {"SHIP": TEAL, "BUILD": BLUE, "EXPLORE": VIOLET, "WATCH": AMBER}


def build_radar(data: dict) -> str:
    w, h = 1000, 640
    p = "rd"
    cx, cy, R = 298, 336, 264
    radii = [0, 112, 180, 226, 264]
    period = 10.0
    doc = Doc(p, w, h, "The AI radar",
              "A radar of the AI landscape I track, in four rings (ship: in production; build: building with; explore: hands-on, "
              "early; watch: tracking closely) and four quadrants (models; retrieval and data; agents and tooling; quality and ops). "
              + " ".join(f"{ring}: " + ", ".join(n for n, _, r in RADAR if r == ring) + "." for ring in RINGS)
              + f" A sweep rotates and lights each blip as it passes. Reviewed {fmt_date(RADAR_REVIEWED + '-01', '%B %Y').title()}.")
    bg, over, border = cinema_background(doc, glow=(cx, cy, TEAL), grain_opacity=.05)
    doc.body.append(dot_grid(doc, 24, .04))
    # rings and axes
    rings = []
    for i, r in enumerate(radii[1:]):
        rings.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{TEAL}" fill-opacity="{.035 - i * .006:.3f}" stroke="{TEAL}" stroke-opacity=".22"/>')
    rings.append(f'<path d="M{cx - R},{cy}H{cx + R}M{cx},{cy - R}V{cy + R}" stroke="{TEAL}" stroke-opacity=".22"/>')
    for i, ring in enumerate(RINGS):
        rr = (radii[i] + radii[i + 1]) / 2
        rings.append(doc.text(cx + 6, cy - rr + 3, ring, "mb", 8.5, RING_COLOR[ring], ls=1.6, opacity=.85))
    quad_pos = {"MODELS": (cx + R * .72, cy - R * .93, "start"), "RETRIEVAL & DATA": (cx + R * .72, cy + R * .99, "start"),
                "AGENTS & TOOLING": (26, cy + R * .99, "start"), "QUALITY & OPS": (26, cy - R * .93, "start")}
    for q, (qx, qy, anchor) in quad_pos.items():
        rings.append(doc.text(qx, qy, q, "mb", 10, IVORY, anchor=anchor, ls=2, opacity=.8))
    doc.body.append("".join(rings))
    # the sweep: a wedge that rotates once every `period` seconds, starting at twelve o'clock
    span = 46
    a0, a1 = math.radians(-90 - span), math.radians(-90)
    wedge = (f"M{cx},{cy} L{cx + R * math.cos(a0):.1f},{cy + R * math.sin(a0):.1f} "
             f"A{R},{R} 0 0 1 {cx + R * math.cos(a1):.1f},{cy + R * math.sin(a1):.1f} Z")
    doc.defs.append(f'<linearGradient id="{p}-sw" gradientUnits="userSpaceOnUse" x1="{cx + R * math.cos(a0):.0f}" y1="{cy + R * math.sin(a0):.0f}" '
                    f'x2="{cx + R * math.cos(a1):.0f}" y2="{cy + R * math.sin(a1):.0f}"><stop offset="0" stop-color="{TEAL}" stop-opacity="0"/>'
                    f'<stop offset="1" stop-color="{TEAL}" stop-opacity=".34"/></linearGradient>')
    doc.body.append(f'<g class="{p}-sweep"><path d="{wedge}" fill="url(#{p}-sw)"/>'
                    f'<line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy - R}" stroke="{ICE}" stroke-opacity=".75" stroke-width="1.4"/></g>')
    doc.css.append(f".{p}-sweep{{transform-box:view-box;transform-origin:{cx}px {cy}px;animation:{p}-spin {period}s linear infinite}}"
                   f"@keyframes {p}-spin{{to{{transform:rotate(360deg)}}}}"
                   f"@keyframes {p}-ping{{0%{{transform:scale(1.9);opacity:1}}18%{{transform:scale(1);opacity:.95}}100%{{transform:scale(1);opacity:.62}}}}"
                   f".{p}-blip{{transform-box:fill-box;transform-origin:center;animation:{p}-ping {period}s ease-out infinite both}}")
    # blips: spread evenly by angle inside each quadrant and ring
    quad_angle = {"MODELS": (-90, 0), "RETRIEVAL & DATA": (0, 90), "AGENTS & TOOLING": (90, 180), "QUALITY & OPS": (180, 270)}
    numbered = []
    n = 0
    for ring_i, ring in enumerate(RINGS):
        for q in QUADRANTS:
            items = [name for name, qq, rr in RADAR if qq == q and rr == ring]
            lo, hi = quad_angle[q]
            for j, name in enumerate(items):
                n += 1
                ang = lo + 9 + (hi - lo - 18) * (j + .5) / len(items)
                r0, r1 = radii[ring_i], radii[ring_i + 1]
                if ring_i == 0:  # the inner ring is wide: stagger two rows so blips never touch
                    rad = 46 if j % 2 == 0 else 88
                else:
                    rad = (r0 + r1) / 2 + ((r1 - r0) * .18 if j % 2 else -(r1 - r0) * .18)
                bx, by = cx + rad * math.cos(math.radians(ang)), cy + rad * math.sin(math.radians(ang))
                hit = ((ang + 90) % 360) / 360 * period
                delay = hit - period  # negative: already running, so each blip pings exactly as the sweep passes
                color = RING_COLOR[ring]
                doc.body.append(f'<g class="{p}-blip" style="animation-delay:{delay:.2f}s"><circle cx="{bx:.1f}" cy="{by:.1f}" r="9.5" fill="{color}"/>'
                                + doc.text(bx, by + 3.2, str(n), "mb", 8.5, BLACK, anchor="middle") + "</g>")
                numbered.append((n, name, ring))
    # the list, grouped by ring
    lx, ly = 600, 64
    doc.body.append(doc.text(w - 40, 40, f"REVIEWED {fmt_date(RADAR_REVIEWED + '-01', '%B %Y')}", "mb", 9.5, TEAL, anchor="end", ls=1.6))
    for ring in RINGS:
        items = [(num, name) for num, name, r in numbered if r == ring]
        color = RING_COLOR[ring]
        doc.body.append(f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{color}"/>' + doc.text(lx + 18, ly, ring, "mb", 11, color, ls=2.4)
                        + doc.text(lx + 18 + measure(ring, "mb", 11, 2.4) + 10, ly, RING_NOTES[ring], "d", 14, MUTED))
        ly += 22
        rows = math.ceil(len(items) / 2)
        for idx, (num, name) in enumerate(items):
            col, row = idx // rows, idx % rows
            ix, iy = lx + col * 190, ly + row * 18
            label = name if measure(name, "s", 11.5) < 160 else name[:24] + "…"
            doc.body.append(doc.text(ix + 16, iy, str(num), "mb", 9.5, color, anchor="end") + doc.text(ix + 22, iy, label, "s", 11.5, "#c9d2e8"))
        ly += rows * 18 + 22
    doc.body.append(over)
    return doc.render(bg, border)


# ============================================================================
# 06 · Shipped in public (a card per project, with artwork drawn from what it does)
# ============================================================================


def build_shipped(data: dict) -> str:
    w, h = 1000, 424
    p = "sp"
    by_name = {r["name"]: r for r in data["public_repos"]}
    for repo, *_ in FEATURED:
        if repo not in by_name:
            raise SystemExit(f"{repo} is not a public repo of {USER}")
    doc = Doc(p, w, h, "Shipped in public",
              "Four project cards. " + " ".join(f"{t}: {tag}" for _, t, tag, _ in FEATURED)
              + " The glyphroom card shows my portrait made of text characters and has a live demo. The OpenCV card shows a "
              "face-detection box locking onto my silhouette. The dino card shows a pixel dinosaur jumping cacti on autopilot. "
              "The data-structures card lights up a binary search tree breadth-first.")
    bg, over, border = cinema_background(doc, glow=(500, 0, TEAL), grain_opacity=.05)
    _, _, meta = portrait_assets()
    pw, ph, gap = 218, 360, 32  # columns centre on 12.5/37.5/62.5/87.5%, so the README buttons line up under the cards
    x0 = (w - 4 * pw - 3 * gap) / 2
    for i, (repo, title, tagline, art) in enumerate(FEATURED):
        info = by_name[repo]
        x, y = x0 + i * (pw + gap), 32
        cid = f"{p}-art{i}"
        doc.defs.append(f'<clipPath id="{cid}"><rect x="{x + 8}" y="{y + 8}" width="{pw - 16}" height="206" rx="8"/></clipPath>')
        card = [f'<rect x="{x}" y="{y}" width="{pw}" height="{ph}" rx="14" fill="#0b1224" stroke="{BORDER_HI}" stroke-opacity=".8"/>',
                f'<rect x="{x + 8}" y="{y + 8}" width="{pw - 16}" height="206" rx="8" fill="#060a14"/>']
        ax, ay, aw, ah = x + 8, y + 8, pw - 16, 206
        piece = {"glyph": lambda: art_glyph(doc, meta, ax + 6, ay + 4, aw - 12, ah - 8), "face": lambda: art_face(doc, meta, ax, ay, aw, ah),
                 "dino": lambda: art_dino(doc, ax, ay, aw, ah), "tree": lambda: art_tree(doc, ax, ay, aw, ah)}[art]()
        card.append(f'<g clip-path="url(#{cid})">{piece}</g>')
        if repo in LIVE_DEMO:
            card.append(f'<rect x="{x + 16}" y="{y + 16}" width="{measure("LIVE DEMO", "mb", 9.5, 1.2) + 34:.0f}" height="20" rx="10" fill="{BLACK}" fill-opacity=".7" stroke="{TEAL}"/>'
                        f'<circle cx="{x + 28}" cy="{y + 26}" r="3.5" fill="{TEAL}" class="{p}-live"/>'
                        + doc.text(x + 36, y + 29.5, "LIVE DEMO", "mb", 8.5, TEAL, ls=1.2))
        size = fit_size(title, "h", pw - 30, 22)
        card.append(doc.text(x + 16, y + 248, title, "h", size, IVORY, ls=-.2))
        for k2, line in enumerate(balanced(tagline, "d", 14, pw - 32)):
            card.append(doc.text(x + 16, y + 272 + k2 * 17, line, "d", 14, MUTED))
        lang = info["language"] or "—"
        card.append(f'<line x1="{x + 16}" y1="{y + ph - 40}" x2="{x + pw - 16}" y2="{y + ph - 40}" stroke="{BORDER}"/>')
        cx_ = x + 16
        card.append(f'<circle cx="{cx_ + 4}" cy="{y + ph - 19}" r="4" fill="{LANG_COLOR.get(lang, MUTED)}"/>' + doc.text(cx_ + 13, y + ph - 15, lang, "s", 11, MUTED))
        cx_ += 13 + measure(lang, "s", 11) + 12
        card.append(icon("star", cx_, y + ph - 26, 12, MUTED) + doc.text(cx_ + 16, y + ph - 15, str(info["stars"]), "s", 11, MUTED))
        cx_ += 16 + measure(str(info["stars"]), "s", 11) + 10
        card.append(icon("fork", cx_, y + ph - 26, 12, MUTED) + doc.text(cx_ + 16, y + ph - 15, str(info["forks"]), "s", 11, MUTED))
        doc.body.append(f'<g class="{p}-up" style="animation-delay:{0.1 + i * 0.12:.2f}s">{"".join(card)}</g>')
    doc.css.append(f"@keyframes {p}-up{{from{{opacity:0;transform:translateY(12px)}}}}.{p}-up{{animation:{p}-up .8s cubic-bezier(.2,.7,.2,1) both}}"
                   f"@keyframes {p}-live{{0%,100%{{opacity:1}}50%{{opacity:.3}}}}.{p}-live{{animation:{p}-live 1.6s ease-in-out infinite}}")
    doc.body.append(over)
    return doc.render(bg, border)


def build_button(key: str, label: str, primary: bool) -> str:
    """A 250x48 button image centred under one project card (wrapped in a link in the README)."""
    w, h = 250, 48
    p = f"bt{key[:6]}"
    doc = Doc(p, w, h, label, f"Button: {label}")
    color = TEAL if primary else BLUE
    bw = measure(label, "sb", 13) + 62
    x = (w - bw) / 2
    fill = (f'<linearGradient id="{p}-f" x1="0" x2="1"><stop offset="0" stop-color="{TEAL}" stop-opacity=".30"/>'
            f'<stop offset="1" stop-color="{VIOLET}" stop-opacity=".26"/></linearGradient>')
    doc.defs.append(fill)
    doc.body.append(f'<rect x="{x:.1f}" y="7" width="{bw:.1f}" height="34" rx="17" fill="{"url(#" + p + "-f)" if primary else "#0b1224"}" '
                    f'stroke="{color}" stroke-opacity="{.9 if primary else .55}"/>')
    doc.body.append(doc.text(x + 22, 29, label, "sb", 13, IVORY if primary else FG))
    ax = x + bw - 30  # a drawn arrow: the fonts carry no arrow glyph
    doc.body.append(f'<path d="M{ax + 1:.1f},29 L{ax + 11:.1f},19 M{ax + 3:.1f},19 H{ax + 11:.1f} V27" '
                    f'fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>')
    return doc.render(clip_radius=None)


# ============================================================================
# 07 · Live metrics (tiles, monthly commits, languages) and the attention map
# ============================================================================


def month_totals(days: dict[str, int], today: dt.date) -> list[tuple[str, int]]:
    months, y, m = [], today.year, today.month
    for _ in range(12):
        months.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    totals = Counter()
    for day, n in days.items():
        totals[day[:7]] += n
    return [(dt.date(y, m, 1).strftime("%b"), totals[f"{y}-{m:02d}"]) for y, m in reversed(months)]


def build_metrics(data: dict) -> str:
    w, h = 1000, 470
    p = "mt"
    today = dt.date.fromisoformat(data["generated"])
    years = years_on_github(data)
    scope = "public repositories" if data["public_only"] else "all repositories"
    doc = Doc(p, w, h, "Live metrics",
              f'Live from GitHub: {data["commits"]:,} commits across {scope}, {data["repos_total"]} repositories, '
              f'{data["pull_requests"]} pull requests, {data["stars"]} stars, {years} years on GitHub; commits per month for the '
              "last 12 months and languages by code volume. Private repositories are counted as numbers only.")
    bg, over, border = cinema_background(doc, glow=(500, 60, TEAL), grain_opacity=.05)
    doc.body.append(dot_grid(doc, 24, .04))
    tiles = [("COMMITS", f'{data["commits"]:,}', f"across {scope}", TEAL), ("REPOSITORIES", str(data["repos_total"]), f'{data["repos_public"]} public', BLUE),
             ("PULL REQUESTS", str(data["pull_requests"]), "opened", VIOLET), ("STARS", str(data["stars"]), "on public repositories", AMBER),
             ("YEARS ON GITHUB", str(years), f'since {data["created"][:4]}', TEAL)]
    tw = (w - 48 - 4 * 12) / 5
    for i, (label, value, sub, color) in enumerate(tiles):
        x = 24 + i * (tw + 12)
        doc.body.append(f'<g transform="translate({x:.1f},24)"><g class="{p}-up" style="animation-delay:{i * .08:.2f}s">'
                        f'<rect width="{tw:.1f}" height="112" rx="14" fill="#0b1224" stroke="{BORDER_HI}" stroke-opacity=".7"/>'
                        f'<rect x="18" y="-.5" width="34" height="2.5" rx="1.25" fill="{color}"/>'
                        + doc.text(18, 30, label, "mb", 9, color, ls=1.8) + doc.text(16, 78, value, "hb", 42, IVORY, ls=-1)
                        + doc.text(18, 98, sub, "s", 11, DIM) + "</g></g>")
    cx0, cy0, cw, ch = 24, 152, 592, 294
    doc.body.append(panel(cx0, cy0, cw, ch, 14, fill="#0b1224", opacity=.9, stroke=BORDER))
    doc.body.append(doc.text(cx0 + 22, cy0 + 30, "COMMITS PER MONTH · LAST 12 MONTHS", "mb", 9.5, DIM, ls=2))
    months = month_totals(data["days"], today)
    peak = max(max(v for _, v in months), 1)
    left, right, top, bottom = cx0 + 46, cx0 + cw - 26, cy0 + 64, cy0 + ch - 44
    pts = [(left + i * (right - left) / 11, bottom - (bottom - top) * v / peak) for i, (_, v) in enumerate(months)]
    for frac in (0.0, 0.5, 1.0):
        gy = bottom - (bottom - top) * frac
        doc.body.append(f'<line x1="{left - 12}" y1="{gy:.0f}" x2="{right + 12}" y2="{gy:.0f}" stroke="{BORDER}" stroke-dasharray="2 5"/>')
        doc.body.append(doc.text(left - 20, gy + 4, str(round(peak * frac)), "s", 10.5, DIM, anchor="end"))
    line = smooth_path(pts)
    doc.defs.append(f'<linearGradient id="{p}-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{TEAL}" stop-opacity=".30"/>'
                    f'<stop offset="1" stop-color="{TEAL}" stop-opacity="0"/></linearGradient>'
                    f'<linearGradient id="{p}-line" x1="0" x2="1"><stop offset="0" stop-color="{TEAL}"/><stop offset=".6" stop-color="{BLUE}"/>'
                    f'<stop offset="1" stop-color="{VIOLET}"/></linearGradient>')
    doc.body.append(f'<path d="{line} L{pts[-1][0]:.1f},{bottom} L{pts[0][0]:.1f},{bottom} Z" fill="url(#{p}-area)" class="{p}-fade" style="animation-delay:.9s"/>')
    doc.body.append(f'<path d="{line}" pathLength="1" fill="none" stroke="url(#{p}-line)" stroke-width="3" stroke-linecap="round" class="{p}-draw"/>')
    best = max(range(12), key=lambda i: months[i][1])
    for i, ((label, v), (x, y)) in enumerate(zip(months, pts)):
        dot = f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{5 if i == best else 3.6}" fill="{INK}" stroke="{TEAL}" stroke-width="2"/>'
        val = doc.text(x, y - 12, str(v), "sb", 11, IVORY if i == best else MUTED, anchor="middle") if v else ""
        doc.body.append(f'<g class="{p}-fade" style="animation-delay:{0.5 + i * 0.06:.2f}s">{dot}{val}'
                        + doc.text(x, bottom + 24, label.upper(), "mb", 9, DIM, anchor="middle", ls=1.2) + "</g>")
    lx0, lw = 632, 344
    doc.body.append(panel(lx0, cy0, lw, ch, 14, fill="#0b1224", opacity=.9, stroke=BORDER))
    doc.body.append(doc.text(lx0 + 22, cy0 + 30, "LANGUAGES · BY CODE VOLUME", "mb", 9.5, DIM, ls=2))
    langs = data["languages"]
    total = sum(b for _, b in langs) or 1
    shares = [(n, 100 * b / total) for n, b in langs[:5]]
    shares.append(("Other", max(0.0, 100 - sum(s for _, s in shares))))
    ccx, ccy, rr = lx0 + lw / 2, cy0 + 128, 58
    offset = 0.0
    for i, (name, share) in enumerate(shares):
        color = LANG_COLOR.get(name, "#6c7aa3")
        seg = max(share - 0.9, 0.15)
        doc.body.append(f'<circle cx="{ccx:.0f}" cy="{ccy}" r="{rr}" pathLength="100" fill="none" stroke="{color}" stroke-width="18" '
                        f'stroke-dasharray="{seg:.2f} {100 - seg:.2f}" stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {ccx:.0f} {ccy})" '
                        f'class="{p}-arc" style="animation-delay:{0.3 + i * 0.15:.2f}s"/>')
        offset += share
    doc.body.append(doc.text(ccx, ccy + 9, str(len(langs)), "hb", 30, IVORY, anchor="middle"))
    doc.body.append(doc.text(ccx, ccy + 26, "LANGUAGES", "mb", 8, DIM, anchor="middle", ls=1.8))
    for i, (name, share) in enumerate(shares):
        col, row = i % 2, i // 2
        tx, ty = lx0 + 24 + col * 154, cy0 + 222 + row * 22
        label = "Jupyter" if name == "Jupyter Notebook" else name
        doc.body.append(f'<rect x="{tx}" y="{ty - 9}" width="9" height="9" rx="2" fill="{LANG_COLOR.get(name, "#6c7aa3")}"/>'
                        + doc.text(tx + 16, ty, label, "s", 11.5, FG) + doc.text(tx + 138, ty, f"{share:.1f}%", "m", 10, MUTED, anchor="end"))
    note = "Counts include private repositories as numbers only" if not data["public_only"] else "Public repositories only"
    doc.body.append(doc.text(28, h - 10, note.upper(), "mb", 8, DIM, ls=1.6))
    doc.body.append(doc.text(w - 28, h - 10, f"LIVE FROM GITHUB · UPDATED {fmt_date(data['generated'])}", "mb", 8, DIM, anchor="end", ls=1.6))
    doc.css.append(
        f".{p}-up{{animation:{p}-up .7s cubic-bezier(.2,.7,.2,1) both}}@keyframes {p}-up{{from{{opacity:0;transform:translateY(10px)}}}}"
        f".{p}-fade{{animation:{p}-fade .8s ease-out both}}@keyframes {p}-fade{{from{{opacity:0}}}}"
        f"@keyframes {p}-draw{{from{{stroke-dasharray:1;stroke-dashoffset:1}}to{{stroke-dasharray:1;stroke-dashoffset:0}}}}.{p}-draw{{animation:{p}-draw 1.8s .3s ease-out both}}"
        f"@keyframes {p}-arc{{from{{stroke-dasharray:0 100}}}}.{p}-arc{{animation:{p}-arc 1s ease-out both}}"
    )
    doc.body.append(over)
    return doc.render(bg, border)


def build_attention(data: dict) -> str:
    """The commit heatmap drawn like an attention map, with an attention head scanning the weeks."""
    w, h = 1000, 272
    p = "at"
    today = dt.date.fromisoformat(data["generated"])
    first = dt.date.fromisoformat(data["first_day"])
    days = {dt.date.fromisoformat(k): v for k, v in data["days"].items()}
    active = sum(1 for v in days.values() if v)
    year_commits = sum(days.values())
    best = max(days, key=lambda d: days[d]) if days else None
    doc = Doc(p, w, h, "Attention over 52 weeks",
              f"My commit heatmap for the last 12 months drawn like an attention map: one column per week, one row per weekday, "
              f"brighter where I committed more. An attention head scans across the weeks. {active} active days, {year_commits} commits"
              + (f", busiest day {best.strftime('%B %-d')} with {days[best]} commits." if best else "."))
    bg, over, border = cinema_background(doc, glow=(500, 150, VIOLET), grain_opacity=.05)
    doc.body.append(doc.text(28, 38, "ATTENTION OVER 52 WEEKS", "mb", 10, TEAL, ls=2.4))
    doc.body.append(doc.text(w - 28, 38, f"{active} ACTIVE DAYS · {year_commits} COMMITS" + (f" · PEAK {best.strftime('%b %-d').upper()} ({days[best]})" if best else ""),
                             "mb", 9.5, MUTED, anchor="end", ls=1.6))
    cell, gap = 13.4, 3.6
    pitch = cell + gap
    gx0, gy0 = (w - 52 * pitch + gap) / 2 + 18, 70
    for r, label in enumerate(("SUN", "", "TUE", "", "THU", "", "SAT")):
        if label:
            doc.body.append(doc.text(gx0 - 10, gy0 + r * pitch + 10, label, "mb", 8, DIM, anchor="end", ls=1))
    peak = max(list(days.values()) + [1])
    cells, last_month = [], None
    stops = [(0.0, "#121a30"), (0.25, "#25406e"), (0.5, "#3a6fb0"), (0.75, "#5fb8d8"), (1.0, "#d6fffa")]
    for col in range(52):
        for row in range(7):
            day = first + dt.timedelta(days=col * 7 + row)
            if day > today:
                continue
            n = days.get(day, 0)
            t = 0 if n == 0 else 0.3 + 0.7 * (n / peak) ** 0.6
            cells.append(f'<rect x="{gx0 + col * pitch:.1f}" y="{gy0 + row * pitch:.1f}" width="{cell}" height="{cell}" rx="3" fill="{ramp(stops, t)}"/>')
        month = (first + dt.timedelta(days=col * 7)).strftime("%b")
        if month != last_month and col < 50:
            cells.append(doc.text(gx0 + col * pitch, gy0 + 7 * pitch + 16, month.upper(), "mb", 8.5, DIM, ls=1))
            last_month = month
    doc.body.append("".join(cells))
    # the attention head: a soft column that scans, with weights fanning out to the neighbours
    doc.defs.append(f'<linearGradient id="{p}-head" x1="0" x2="1"><stop offset="0" stop-color="{TEAL}" stop-opacity="0"/>'
                    f'<stop offset=".5" stop-color="{ICE}" stop-opacity=".5"/><stop offset="1" stop-color="{TEAL}" stop-opacity="0"/></linearGradient>')
    run = 51 * pitch
    doc.body.append(f'<g class="{p}-head"><rect x="{gx0 - pitch * 2.5:.1f}" y="{gy0 - 8}" width="{pitch * 5 + cell:.1f}" height="{7 * pitch + 12:.1f}" rx="6" fill="url(#{p}-head)"/>'
                    f'<rect x="{gx0 - 1:.1f}" y="{gy0 - 10}" width="{cell + 2}" height="{7 * pitch + 16:.1f}" rx="4" fill="none" stroke="{ICE}" stroke-opacity=".9" stroke-width="1.4"/></g>')
    doc.css.append(f".{p}-head{{animation:{p}-scan 9s cubic-bezier(.45,0,.55,1) infinite alternate}}@keyframes {p}-scan{{to{{transform:translateX({run:.1f}px)}}}}"
                   f"@media (prefers-reduced-motion:reduce){{.{p}-head{{opacity:0}}}}")
    lx = gx0
    doc.body.append(doc.text(lx, h - 26, "LESS", "mb", 8, DIM, ls=1))
    for i in range(5):
        doc.body.append(f'<rect x="{lx + 34 + i * 16}" y="{h - 36}" width="12" height="12" rx="3" fill="{ramp(stops, i / 4)}"/>')
    doc.body.append(doc.text(lx + 34 + 5 * 16 + 4, h - 26, "MORE", "mb", 8, DIM, ls=1))
    doc.body.append(doc.text(w - 28, h - 26, "one column per week · one row per weekday", "d", 13, DIM, anchor="end"))
    doc.body.append(over)
    return doc.render(bg, border)


# ============================================================================
# Footer: <|endoftext|>
# ============================================================================


def build_footer(data: dict) -> str:
    w, h = 1000, 230
    p = "ft"
    doc = Doc(p, w, h, "End of text",
              "A closing card: the end-of-text token, <|endoftext|>, with a blinking cursor, and the line: No events were applied "
              "twice in the making of this profile. Thanks for reading.")
    bg, over, border = cinema_background(doc, glow=(500, 230, TEAL), grain_opacity=.05)
    doc.body.append(dot_grid(doc, 24, .05))
    rng = random.Random(5)
    doc.body.append(neural_mesh(doc, rng, (20, 10, 980, 220), 34, avoid=(250, 40, 750, 200), signals=14))
    token = "<|endoftext|>"
    tw = measure(token, "mb", 40)
    doc.defs.append(f'<linearGradient id="{p}-tk" x1="0" x2="1"><stop offset="0" stop-color="{TEAL}"/><stop offset=".55" stop-color="#8fb5ff"/>'
                    f'<stop offset="1" stop-color="{VIOLET}"/></linearGradient>')
    doc.body.append(doc.text(w / 2 - 8, 104, token, "mb", 40, f"url(#{p}-tk)", anchor="middle"))
    doc.body.append(f'<rect x="{w / 2 + tw / 2 - 2:.1f}" y="72" width="14" height="38" fill="{ICE}" class="{p}-cur"/>')
    doc.css.append(f"@keyframes {p}-cur{{50%{{opacity:0}}}}.{p}-cur{{animation:{p}-cur 1.05s steps(1) infinite}}")
    doc.body.append(doc.text(w / 2, 146, "No events were applied twice in the making of this profile.", "d", 20, IVORY, anchor="middle"))
    doc.body.append(doc.text(w / 2, 178, f"THANKS FOR READING · {NAME.upper()} · TORONTO · {data['generated'][:4]}", "mb", 9.5, MUTED, anchor="middle", ls=2.6))
    doc.body.append(over)
    return doc.render(bg, border)


# ============================================================================
# main
# ============================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="rebuild from assets/profile-data.json")
    parser.add_argument("--only", nargs="*", help="build only these files (e.g. hero.svg)")
    args = parser.parse_args()
    ASSETS.mkdir(exist_ok=True)
    if args.offline:
        data = json.loads(DATA_FILE.read_text())
    else:
        data = fetch()
        DATA_FILE.write_text(json.dumps(data, indent=2) + "\n")
    builders = {
        "hero.svg": lambda: build_hero(data),
        "answer.svg": lambda: build_answer(data),
        "card.svg": lambda: build_card(data),
        "system.svg": build_system,
        "radar.svg": lambda: build_radar(data),
        "shipped.svg": lambda: build_shipped(data),
        "metrics.svg": lambda: build_metrics(data),
        "attention.svg": lambda: build_attention(data),
        "footer.svg": lambda: build_footer(data),
    }
    for repo, _, _, _ in FEATURED:
        label = "Live demo" if repo in LIVE_DEMO else "View on GitHub"
        builders[f"btn-{repo.lower().replace('_', '-')}.svg"] = lambda repo=repo, label=label: build_button(repo, label, repo in LIVE_DEMO)
    for key in TITLES:
        builders[f"title-{key}-dark.svg"] = lambda key=key: build_title(key, True)
        builders[f"title-{key}-light.svg"] = lambda key=key: build_title(key, False)
    for name, build in builders.items():
        if args.only and name not in args.only:
            continue
        content = build()
        (ASSETS / name).write_text(content, encoding="utf-8")
        print(f"wrote assets/{name} ({len(content) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
