#!/usr/bin/env python3
"""Build the animated profile sections in assets/ (pure SVG + CSS keyframes).

GitHub READMEs run no JavaScript, so each section is a 1000px-wide SVG shown with
<img>. The SVGs use CSS @keyframes only: no <script>, no SMIL, no external URLs.
Every number on the stats card comes from the GitHub API and is saved to
assets/profile-data.json, so the cards can be rebuilt offline and are easy to audit.

Privacy: only aggregate counts are written. Private repository names, descriptions
and commit messages are never read into the output. Set PROFILE_PUBLIC_ONLY=1 to
count public repositories only.

Usage:
    python3 scripts/build_profile.py                  # fetch fresh data, rebuild
    python3 scripts/build_profile.py --offline        # rebuild from the saved data
    python3 scripts/build_profile.py --refresh-avatar # re-crop assets/avatar.jpg too

Needs Pillow only for --refresh-avatar:  python3 -m pip install pillow
Data comes from $STATS_TOKEN / $GITHUB_TOKEN, or from `gh auth token` locally.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import urllib.request
from collections import Counter
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
DATA_FILE = ASSETS / "profile-data.json"
USER = os.environ.get("PROFILE_USER", "prabhanshu-aggarwal")
PUBLIC_ONLY = os.environ.get("PROFILE_PUBLIC_ONLY") == "1"

# ---- Content (facts from the brief only) ------------------------------------
NAME = "Prabhanshu Aggarwal"
ROLE = "Senior AI Developer"
PLACE = "Toronto, Canada"
PHRASES = [
    "retrieval-augmented generation",
    "Python APIs with FastAPI",
    "streaming data with Kafka and PySpark",
    "Delta Lake on Databricks",
    "test automation, applied to AI",
]
STACK = [  # (group, accent, chips)
    ("AI & BACKEND", "teal", ["Retrieval-augmented generation", "Python", "FastAPI"]),
    ("DATA ENGINEERING", "blue", ["Kafka", "PySpark", "Delta Lake", "Databricks"]),
    ("HOW I WORK", "amber", ["Test automation", "Wrong-source retrieval", "Duplicate events", "Teaching Python"]),
]
FEATURED = [  # public repos only; text is written from what each repo contains
    ("glyphroom", "Turns a selfie into a living portrait made of text characters. Runs fully in the browser.", "Live demo"),
    ("OpenCV", "Computer-vision experiments: face recognition, camera capture, and video read and write.", ""),
    ("Automated_Dino_game", "A Python script that plays Chrome's Dino game on its own.", ""),
    ("Data_Structure_and_Algo", "Data structures and algorithms in Python: trees, graphs, sorting, recursion and threading.", ""),
]

# ---- Palette (Toronto after dark) -------------------------------------------
INK, INK2, BORDER = "#0b1022", "#121a33", "#2a3a5e"
FG, MUTED, DIM = "#d6e2ff", "#8a9bc4", "#5d6d96"
TEAL, BLUE, AMBER, PURPLE = "#70e8de", "#7aa2f7", "#ffb24a", "#bb9af7"
ACCENT = {"teal": TEAL, "blue": BLUE, "amber": AMBER}
CHART = [TEAL, AMBER, BLUE, PURPLE, "#9fb3d9"]
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif"
MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', monospace"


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
            print(f"warning: a repository has more than 100 commits this year; heatmap is truncated", file=sys.stderr)
        for n in recent.get("nodes", []):
            days[n["committedDate"][:10]] += 1
    public = [
        {"name": r["name"], "language": (r["primaryLanguage"] or {}).get("name", ""), "stars": r["stargazerCount"],
         "forks": r["forkCount"], "url": r["url"]}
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
# SVG helpers
# ============================================================================


def esc(value) -> str:
    return escape(str(value), quote=True)


def lerp_hex(c1: str, c2: str, t: float) -> str:
    a, b = [tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (c1, c2)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def frame(prefix: str, w: int, h: int, title: str, desc: str, body: str, css: str = "", defs: str = "") -> str:
    """Shared look: ink gradient, faint dot grid, two drifting aurora blobs, rounded border."""
    p = prefix
    base_css = f"""
    text{{font-family:{FONT}}} .mono{{font-family:{MONO}}}
    @keyframes {p}-up{{from{{opacity:0;transform:translateY(12px)}}}}
    @keyframes {p}-fade{{from{{opacity:0}}}}
    @keyframes {p}-drift-a{{to{{transform:translate(90px,26px)}}}}
    @keyframes {p}-drift-b{{to{{transform:translate(-80px,-22px)}}}}
    @keyframes {p}-pulse{{0%,100%{{opacity:.25}}50%{{opacity:1}}}}
    .{p}-up{{animation:{p}-up .7s cubic-bezier(.2,.7,.2,1) both}}
    .{p}-fade{{animation:{p}-fade .8s ease-out both}}
    .{p}-blob-a{{animation:{p}-drift-a 14s ease-in-out infinite alternate}}
    .{p}-blob-b{{animation:{p}-drift-b 16s ease-in-out infinite alternate}}
    @media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
    """
    defs_all = f"""
    <linearGradient id="{p}-bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{INK2}"/><stop offset="1" stop-color="{INK}"/></linearGradient>
    <radialGradient id="{p}-ba"><stop offset="0" stop-color="{TEAL}" stop-opacity=".16"/><stop offset="1" stop-color="{TEAL}" stop-opacity="0"/></radialGradient>
    <radialGradient id="{p}-bb"><stop offset="0" stop-color="{PURPLE}" stop-opacity=".16"/><stop offset="1" stop-color="{PURPLE}" stop-opacity="0"/></radialGradient>
    <pattern id="{p}-dots" width="26" height="26" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="#fff" opacity=".07"/></pattern>
    <clipPath id="{p}-clip"><rect width="{w}" height="{h}" rx="16"/></clipPath>
    {defs}"""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="{p}-t {p}-d">'
        f'<title id="{p}-t">{esc(title)}</title><desc id="{p}-d">{esc(desc)}</desc>'
        f"<defs>{defs_all}</defs><style>{base_css}{css}</style>"
        f'<g clip-path="url(#{p}-clip)"><rect width="{w}" height="{h}" fill="url(#{p}-bg)"/><rect width="{w}" height="{h}" fill="url(#{p}-dots)"/>'
        f'<circle class="{p}-blob-a" cx="{w*0.2:.0f}" cy="{h*0.25:.0f}" r="300" fill="url(#{p}-ba)"/>'
        f'<circle class="{p}-blob-b" cx="{w*0.85:.0f}" cy="{h*0.8:.0f}" r="320" fill="url(#{p}-bb)"/>'
        f"{body}</g>"
        f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="16" stroke="{BORDER}" fill="none"/></svg>\n'
    )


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


def wrap(text: str, width: int, max_lines: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + len(word) + 1 > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    lines.append(line)
    if len(lines) > max_lines:
        raise ValueError(f"text needs more than {max_lines} lines: {text!r}")
    return lines


# ============================================================================
# Section 1: typing strip
# ============================================================================


def build_typing() -> str:
    w, h, cw, x0, y = 1000, 88, 13.4, 78, 54
    slot, reveal_gap = 3.7, 0.055
    total = slot * len(PHRASES)
    css, body = [], []
    for i, phrase in enumerate(PHRASES):
        start, hide = i * slot + 0.4, i * slot + slot - 0.35
        hide_pct = hide / total * 100
        tspans = []
        for j, ch in enumerate(phrase):
            if ch == " ":
                continue
            reveal_pct = (start + j * reveal_gap) / total * 100
            css.append(f"@keyframes ty-{i}-{j}{{0%,{reveal_pct:.3f}%{{opacity:0}}{reveal_pct + .01:.3f}%,{hide_pct:.3f}%{{opacity:1}}{hide_pct + .01:.3f}%,100%{{opacity:0}}}}")
            tspans.append(f'<tspan x="{x0 + j * cw:.1f}" style="animation-name:ty-{i}-{j}">{esc(ch)}</tspan>')
        body.append(f'<text y="{y}" class="mono ty-char ty-p{i}" font-size="22" fill="{FG}">{"".join(tspans)}</text>')
        n, s_pct = len(phrase), start / total * 100
        e_pct = (start + n * reveal_gap) / total * 100
        css.append(
            f"@keyframes ty-cur-{i}{{0%,{s_pct - .01:.3f}%{{opacity:0;transform:translateX(0)}}{s_pct:.3f}%{{opacity:1;transform:translateX(0);animation-timing-function:steps({n},start)}}"
            f"{e_pct:.3f}%{{transform:translateX({n * cw:.1f}px)}}{hide_pct:.3f}%{{opacity:1}}{hide_pct + .01:.3f}%,100%{{opacity:0}}}}"
        )
        body.append(f'<g class="ty-cur" style="animation-name:ty-cur-{i}"><rect x="{x0:.1f}" y="{y - 21}" width="9" height="26" rx="1.5" fill="{AMBER}" class="ty-blink"/></g>')
    css.append(
        f".ty-char{{animation:none}} .ty-char tspan{{opacity:0;animation-duration:{total}s;animation-iteration-count:infinite;animation-timing-function:linear}}"
        f".ty-cur{{opacity:0;animation-duration:{total}s;animation-iteration-count:infinite;animation-timing-function:linear}}"
        "@keyframes ty-blink{50%{opacity:.25}} .ty-blink{animation:ty-blink 1s steps(1) infinite}"
        "@keyframes ty-dot{0%,100%{opacity:.35}50%{opacity:1}} .ty-dot{animation:ty-dot 2.4s ease-in-out infinite}"
        "@media (prefers-reduced-motion:reduce){.ty-p0 tspan{opacity:1!important}}"
    )
    chrome = (
        f'<text x="40" y="54" class="mono" font-size="22" fill="{TEAL}">$</text>'
        f'<circle class="ty-dot" cx="{w-188}" cy="50" r="4" fill="{TEAL}"/>'
        f'<text x="{w-40}" y="55" text-anchor="end" font-size="14" fill="{MUTED}">{esc(PLACE)}</text>'
    )
    return frame("ty", w, h, "What I work on", "Phrases typing in one after another: " + "; ".join(PHRASES) + ".", chrome + "".join(body), "".join(css))


# ============================================================================
# Section 2: about (ID card on a lanyard + repository cards)
# ============================================================================


def build_about(data: dict, avatar_b64: str | None) -> str:
    w, h = 1000, 500
    barcode, seed = [], hashlib.sha256(USER.encode()).digest()
    x = 104.0
    for i in range(46):
        bar = 1 + seed[i % len(seed)] % 3
        if i % 2 == 0:
            barcode.append(f'<rect x="{x:.1f}" y="396" width="{bar}" height="32" fill="{FG}" opacity=".85"/>')
        x += bar + 1.6
    photo = (
        f'<image href="data:image/jpeg;base64,{avatar_b64}" x="144" y="116" width="112" height="112" clip-path="url(#ab-photo)" preserveAspectRatio="xMidYMid slice"/>'
        if avatar_b64
        else f'<text x="200" y="190" text-anchor="middle" font-size="40" font-weight="700" fill="{TEAL}">PA</text>'
    )
    card = f"""
    <g class="ab-swing">
      <path d="M138,-4 L156,-4 L206,78 L192,78 Z" fill="url(#ab-strap)"/><path d="M244,-4 L262,-4 L208,78 L194,78 Z" fill="url(#ab-strap2)"/>
      <rect x="187" y="70" width="26" height="18" rx="4" fill="#6b7fa8"/><rect x="193" y="76" width="14" height="7" rx="2" fill="{INK}"/>
      <rect x="75" y="86" width="250" height="372" rx="20" fill="url(#ab-card)" stroke="{BORDER}" stroke-width="1.5"/>
      <rect x="75" y="86" width="250" height="40" rx="20" fill="url(#ab-head)"/><rect x="75" y="106" width="250" height="20" fill="url(#ab-head)"/>
      <rect x="170" y="98" width="60" height="9" rx="4.5" fill="{INK}" opacity=".8"/>
      <circle cx="200" cy="172" r="62" fill="none" stroke="{TEAL}" stroke-width="2" opacity=".55"/>
      {photo}
      <text x="200" y="268" text-anchor="middle" font-size="22" font-weight="700" fill="{FG}">Prabhanshu</text>
      <text x="200" y="294" text-anchor="middle" font-size="22" font-weight="700" fill="{FG}">Aggarwal</text>
      <text x="200" y="320" text-anchor="middle" font-size="14" font-weight="600" fill="{TEAL}">{esc(ROLE)}</text>
      <text x="200" y="340" text-anchor="middle" font-size="12.5" fill="{MUTED}">{esc(PLACE)}</text>
      <line x1="110" y1="356" x2="290" y2="356" stroke="{BORDER}"/>
      <text x="200" y="376" text-anchor="middle" font-size="12" fill="{MUTED}">MSc Computer Science · Western University</text>
      {"".join(barcode)}
      <text x="200" y="448" text-anchor="middle" class="mono" font-size="10.5" fill="{DIM}">{esc(USER)}</text>
    </g>"""
    by_name = {r["name"]: r for r in data["public_repos"]}
    cards = []
    for i, (repo, desc, badge) in enumerate(FEATURED):
        info = by_name.get(repo)
        if not info:
            raise SystemExit(f"{repo} is not a public repo of {USER}")
        cx, cy = 395 + (i % 2) * 280, 70 + (i // 2) * 168
        lines = wrap(desc, 34, 3)
        text = "".join(f'<text x="20" y="{66 + k * 19}" font-size="12.5" fill="{MUTED}">{esc(line)}</text>' for k, line in enumerate(lines))
        lang = info["language"]
        foot = f'<circle cx="25" cy="131" r="5" fill="{TEAL}"/><text x="36" y="135" font-size="12" fill="{FG}">{esc(lang)}</text>' if lang else ""
        sx = 36 + (7.2 * len(lang) + 22 if lang else 0)
        tag = (
            f'<rect x="168" y="14" width="84" height="22" rx="11" fill="{TEAL}" fill-opacity=".12" stroke="{TEAL}" stroke-opacity=".5"/>'
            f'<circle class="ab-live" cx="182" cy="25" r="3" fill="{TEAL}"/><text x="192" y="29" font-size="11" font-weight="600" fill="{TEAL}">{esc(badge)}</text>'
            if badge else ""
        )
        cards.append(
            f'<g transform="translate({cx},{cy})"><g class="ab-up" style="animation-delay:{0.25 + i * 0.14:.2f}s">'
            f'<rect width="270" height="150" rx="14" fill="{INK}" fill-opacity=".72" stroke="{BORDER}"/>'
            f'<path d="M20,20 h7 l2,3 h9 v13 h-18 z" fill="none" stroke="{BLUE}" stroke-width="1.6" stroke-linejoin="round"/>'
            f'<text x="46" y="34" font-size="15" font-weight="700" fill="{BLUE}">{esc(repo)}</text>{tag}{text}{foot}'
            f'<text x="{sx:.0f}" y="135" font-size="12" fill="{MUTED}">★ {info["stars"]}   ⑂ {info["forks"]}</text></g></g>'
        )
    facts = []
    for k, (title, line, color) in enumerate((
        ("MSc, Computer Science", "Western University", BLUE),
        ("Python teaching assistant", "Supported 100+ students", AMBER),
    )):
        facts.append(
            f'<g transform="translate({395 + k * 280},414)"><g class="ab-up" style="animation-delay:{0.9 + k * 0.14:.2f}s">'
            f'<rect width="270" height="58" rx="14" fill="{color}" fill-opacity=".08" stroke="{color}" stroke-opacity=".5"/>'
            f'<circle cx="26" cy="29" r="6" fill="{color}"/>'
            f'<text x="44" y="26" font-size="14" font-weight="700" fill="{FG}">{esc(title)}</text>'
            f'<text x="44" y="44" font-size="12.5" fill="{MUTED}">{esc(line)}</text></g></g>'
        )
    head = (
        f'<text x="395" y="46" font-size="12" font-weight="700" letter-spacing="3" fill="{DIM}">PUBLIC PROJECTS</text>'
        f'<text x="945" y="46" text-anchor="end" font-size="12" fill="{DIM}">{len(FEATURED)} of {data["repos_public"]} public repositories</text>'
    )
    defs = f"""
    <linearGradient id="ab-card" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#18264a"/><stop offset="1" stop-color="#0e1730"/></linearGradient>
    <linearGradient id="ab-head" x1="0" x2="1"><stop offset="0" stop-color="#2c6f86"/><stop offset="1" stop-color="#4b4f9a"/></linearGradient>
    <linearGradient id="ab-strap" x1="0" x2="1"><stop offset="0" stop-color="#2a4a78"/><stop offset="1" stop-color="#3a6aa0"/></linearGradient>
    <linearGradient id="ab-strap2" x1="1" x2="0"><stop offset="0" stop-color="#2a4a78"/><stop offset="1" stop-color="#4a7ab8"/></linearGradient>
    <clipPath id="ab-photo"><circle cx="200" cy="172" r="56"/></clipPath>"""
    css = """
    @keyframes ab-swing{0%{transform:rotate(-3.2deg)}100%{transform:rotate(3.2deg)}}
    .ab-swing{transform-box:view-box;transform-origin:200px -4px;animation:ab-swing 3.6s ease-in-out infinite alternate}
    @keyframes ab-live{0%,100%{opacity:1}50%{opacity:.25}} .ab-live{animation:ab-live 1.8s ease-in-out infinite}
    """
    desc = (f"An ID card for {NAME}, {ROLE} in {PLACE}, swinging on a lanyard, next to cards for four public repositories: "
            + ", ".join(r for r, _, _ in FEATURED) + ".")
    return frame("ab", w, h, f"About {NAME}", desc, card + head + "".join(cards) + "".join(facts), css, defs)


# ============================================================================
# Section 3: stack
# ============================================================================


def build_stack() -> str:
    w, h = 1000, 292
    rng = random.Random(11)
    nodes = [(rng.uniform(20, w - 20), rng.uniform(16, h - 16)) for _ in range(34)]
    net = [f'<line x1="{a[0]:.0f}" y1="{a[1]:.0f}" x2="{b[0]:.0f}" y2="{b[1]:.0f}" stroke="{BLUE}" stroke-opacity=".10"/>'
           for i, a in enumerate(nodes) for b in nodes[i + 1:] if math.dist(a, b) < 150]
    net += [f'<circle class="st-node" cx="{x:.0f}" cy="{y:.0f}" r="2.4" fill="{[TEAL, BLUE, PURPLE][i % 3]}" style="animation-delay:{rng.uniform(0, 4):.1f}s"/>'
            for i, (x, y) in enumerate(nodes)]
    rows, n = [], 0
    for r, (label, accent, chips) in enumerate(STACK):
        y, color, x = 40 + r * 82, ACCENT[accent], 250.0
        rows.append(f'<text x="40" y="{y + 25}" font-size="12" font-weight="700" letter-spacing="2.6" fill="{color}">{esc(label)}</text>')
        for chip in chips:
            cw = 40 + 8.1 * len(chip)
            rows.append(
                f'<g transform="translate({x:.0f},{y})"><g class="st-up" style="animation-delay:{0.2 + n * 0.1:.2f}s">'
                f'<rect width="{cw:.0f}" height="38" rx="19" fill="{color}" fill-opacity=".10" stroke="{color}" stroke-opacity=".55"/>'
                f'<circle cx="18" cy="19" r="4" fill="{color}"/><text x="30" y="24.5" font-size="14.5" font-weight="600" fill="{FG}">{esc(chip)}</text></g></g>'
            )
            x += cw + 14
            n += 1
    css = "@keyframes st-node{0%,100%{opacity:.25}50%{opacity:1}} .st-node{animation:st-node 4s ease-in-out infinite}"
    css = css.replace("st-node", "st-node")
    css += ".st-up{animation:st-up .7s cubic-bezier(.2,.7,.2,1) both}@keyframes st-up{from{opacity:0;transform:translateY(12px)}}"
    chips_text = "; ".join(f"{g.title()}: {', '.join(c)}" for g, _, c in STACK)
    return frame("st", w, h, "Engineering stack", chips_text + ".", "".join(net) + "".join(rows), css)


# ============================================================================
# Section 4: activity dashboard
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


def build_stats(data: dict) -> str:
    w, h = 1000, 690
    today = dt.date.fromisoformat(data["generated"])
    years = max(1, today.year - int(data["created"][:4]))
    scope = "public repositories" if data["public_only"] else "all repositories"
    tiles = [
        ("Commits", f'{data["commits"]:,}', f"across {scope}", TEAL),
        ("Repositories", str(data["repos_total"]), f'{data["repos_public"]} public', BLUE),
        ("Pull requests", str(data["pull_requests"]), "opened", PURPLE),
        ("Stars", str(data["stars"]), "on public repositories", AMBER),
        ("On GitHub", f"{years} yrs", f'since {data["created"][:4]}', TEAL),
    ]
    tw = (w - 48 - 4 * 14) / 5
    body = []
    for i, (label, value, sub, color) in enumerate(tiles):
        x = 24 + i * (tw + 14)
        body.append(
            f'<g transform="translate({x:.0f},24)"><g class="sx-up" style="animation-delay:{i * 0.09:.2f}s">'
            f'<rect width="{tw:.0f}" height="104" rx="14" fill="{INK}" fill-opacity=".7" stroke="{BORDER}"/>'
            f'<rect x="18" y="0" width="34" height="3" rx="1.5" fill="{color}"/>'
            f'<text x="18" y="56" font-size="34" font-weight="800" fill="{color}">{esc(value)}</text>'
            f'<text x="18" y="78" font-size="13" font-weight="600" fill="{FG}">{esc(label)}</text>'
            f'<text x="18" y="94" font-size="11.5" fill="{DIM}">{esc(sub)}</text></g></g>'
        )
    # --- commits per month (line chart that draws itself)
    cx0, cy0, cw, ch = 24, 150, 590, 262
    body.append(f'<g class="sx-fade"><rect x="{cx0}" y="{cy0}" width="{cw}" height="{ch}" rx="14" fill="{INK}" fill-opacity=".7" stroke="{BORDER}"/>'
                f'<text x="{cx0 + 22}" y="{cy0 + 32}" font-size="14" font-weight="700" fill="{BLUE}">Commits per month</text></g>')
    months = month_totals(data["days"], today)
    peak = max(max(v for _, v in months), 1)
    left, right, top, bottom = cx0 + 36, cx0 + cw - 28, cy0 + 70, cy0 + ch - 44
    pts = [(left + i * (right - left) / 11, bottom - (bottom - top) * v / peak) for i, (_, v) in enumerate(months)]
    for frac in (0.0, 0.5, 1.0):
        gy = bottom - (bottom - top) * frac
        body.append(f'<line x1="{left - 10}" y1="{gy:.0f}" x2="{right + 10}" y2="{gy:.0f}" stroke="{BORDER}" stroke-dasharray="3 5"/>'
                    f'<text x="{left - 16}" y="{gy + 4:.0f}" text-anchor="end" font-size="10.5" fill="{DIM}">{round(peak * frac)}</text>')
    line = smooth_path(pts)
    body.append(f'<path d="{line} L{pts[-1][0]:.1f},{bottom} L{pts[0][0]:.1f},{bottom} Z" fill="url(#sx-area)" class="sx-fade" style="animation-delay:.9s"/>')
    body.append(f'<path d="{line}" pathLength="1" fill="none" stroke="{TEAL}" stroke-width="3" stroke-linecap="round" class="sx-draw"/>')
    for i, ((label, v), (px, py)) in enumerate(zip(months, pts)):
        body.append(f'<g class="sx-fade" style="animation-delay:{0.5 + i * 0.07:.2f}s"><circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{INK}" stroke="{TEAL}" stroke-width="2"/>'
                    + (f'<text x="{px:.1f}" y="{py - 11:.1f}" text-anchor="middle" font-size="10.5" font-weight="600" fill="{FG}">{v}</text>' if v else "")
                    + f'<text x="{px:.1f}" y="{bottom + 22}" text-anchor="middle" font-size="10.5" fill="{DIM}">{label}</text></g>')
    # --- languages donut
    dx0, dw = 632, 344
    body.append(f'<g class="sx-fade"><rect x="{dx0}" y="{cy0}" width="{dw}" height="{ch}" rx="14" fill="{INK}" fill-opacity=".7" stroke="{BORDER}"/>'
                f'<text x="{dx0 + 22}" y="{cy0 + 32}" font-size="14" font-weight="700" fill="{BLUE}">Languages by code volume</text></g>')
    langs = data["languages"]
    total = sum(b for _, b in langs) or 1
    top5 = langs[:4]
    shares = [(n, 100 * b / total) for n, b in top5]
    shares.append(("Other", 100 - sum(s for _, s in shares)))
    ccx, ccy, rr = dx0 + 92, cy0 + 150, 58
    offset = 0.0
    for i, (name, share) in enumerate(shares):
        body.append(f'<circle cx="{ccx}" cy="{ccy}" r="{rr}" pathLength="100" fill="none" stroke="{CHART[i]}" stroke-width="22" stroke-dasharray="{max(share - 0.8, 0.1):.2f} {100 - max(share - 0.8, 0.1):.2f}" '
                    f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {ccx} {ccy})" class="sx-arc" style="animation-delay:{0.3 + i * 0.18:.2f}s"/>')
        offset += share
    body.append(f'<text x="{ccx}" y="{ccy - 2}" text-anchor="middle" font-size="22" font-weight="800" fill="{FG}">{len(langs)}</text>'
                f'<text x="{ccx}" y="{ccy + 16}" text-anchor="middle" font-size="11" fill="{DIM}">languages</text>')
    for i, (name, share) in enumerate(shares):
        ly = cy0 + 100 + i * 28
        body.append(f'<g class="sx-fade" style="animation-delay:{0.5 + i * 0.1:.2f}s"><rect x="{dx0 + 176}" y="{ly - 10}" width="12" height="12" rx="3" fill="{CHART[i]}"/>'
                    f'<text x="{dx0 + 196}" y="{ly}" font-size="12.5" font-weight="600" fill="{FG}">{esc(name)}</text>'
                    f'<text x="{dx0 + dw - 20}" y="{ly}" text-anchor="end" font-size="12" fill="{MUTED}" class="mono">{share:.1f}%</text></g>')
    # --- one-year commit heatmap
    hy = 432
    body.append(f'<g class="sx-fade"><rect x="24" y="{hy}" width="{w - 48}" height="234" rx="14" fill="{INK}" fill-opacity=".7" stroke="{BORDER}"/>'
                f'<text x="46" y="{hy + 32}" font-size="14" font-weight="700" fill="{BLUE}">Commit activity, last 12 months</text></g>')
    first = dt.date.fromisoformat(data["first_day"])
    days = {dt.date.fromisoformat(k): v for k, v in data["days"].items()}
    peak_day = max(list(days.values()) + [1])
    cell, gap, gx0, gy0 = 14, 3.2, 46, hy + 66
    last_month = None
    for col in range(52):
        for row in range(7):
            day = first + dt.timedelta(days=col * 7 + row)
            if day > today:
                continue
            n = days.get(day, 0)
            level = 0 if n == 0 else min(4, 1 + int(3 * (n - 1) / max(peak_day - 1, 1) + 0.0001))
            fill = ["#18233f", "#1f5f6b", "#2a9a9c", "#4fd3cb", "#a9fff4"][level]
            x, y = gx0 + col * (cell + gap), gy0 + row * (cell + gap)
            body.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="3" fill="{fill}" class="sx-cell" style="animation-delay:{col * 0.022:.2f}s"/>')
        month = (first + dt.timedelta(days=col * 7)).strftime("%b")
        if month != last_month:
            body.append(f'<text x="{gx0 + col * (cell + gap):.1f}" y="{hy + 56}" font-size="10.5" fill="{DIM}">{month}</text>')
            last_month = month
    ly = hy + 214
    body.append(f'<text x="{w - 214}" y="{ly}" text-anchor="end" font-size="11" fill="{DIM}">Less</text>')
    for i, c in enumerate(["#18233f", "#1f5f6b", "#2a9a9c", "#4fd3cb", "#a9fff4"]):
        body.append(f'<rect x="{w - 204 + i * 18}" y="{ly - 11}" width="13" height="13" rx="3" fill="{c}"/>')
    body.append(f'<text x="{w - 104}" y="{ly}" font-size="11" fill="{DIM}">More</text>')
    body.append(f'<text x="46" y="{ly}" font-size="11" fill="{DIM}">Counts only. Private repositories are included as numbers; names and code are never shown.' + ('' if not data["public_only"] else ' (Public only.)') + "</text>")
    defs = f'<linearGradient id="sx-area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{TEAL}" stop-opacity=".30"/><stop offset="1" stop-color="{TEAL}" stop-opacity="0"/></linearGradient>'
    css = """
    .sx-up{animation:sx-up .7s cubic-bezier(.2,.7,.2,1) both}@keyframes sx-up{from{opacity:0;transform:translateY(12px)}}
    .sx-fade{animation:sx-fade .8s ease-out both}@keyframes sx-fade{from{opacity:0}}
    @keyframes sx-draw{from{stroke-dasharray:1;stroke-dashoffset:1}to{stroke-dasharray:1;stroke-dashoffset:0}} .sx-draw{animation:sx-draw 1.8s .3s ease-out both}
    @keyframes sx-arc{from{stroke-dasharray:0 100}} .sx-arc{animation:sx-arc 1s ease-out both}
    @keyframes sx-cell{from{opacity:0;transform:scale(.4)}} .sx-cell{transform-box:fill-box;transform-origin:center;animation:sx-cell .5s ease-out both}
    """
    desc = (f'{data["commits"]:,} commits across {scope}, {data["repos_total"]} repositories, {data["pull_requests"]} pull requests, '
            f'{data["stars"]} stars, a monthly commit chart, a language breakdown and a 12-month commit heatmap.')
    return frame("sx", w, h, "GitHub activity", desc, "".join(body), css, defs)


# ============================================================================
# Divider
# ============================================================================


def build_divider() -> str:
    w, h = 1000, 14
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="divider">'
        f'<defs><linearGradient id="dv-g" x1="0" x2="1"><stop offset="0" stop-color="{BLUE}" stop-opacity="0"/><stop offset=".5" stop-color="{TEAL}"/><stop offset="1" stop-color="{PURPLE}" stop-opacity="0"/></linearGradient>'
        f'<linearGradient id="dv-s" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>'
        "<style>@keyframes dv-slide{from{transform:translateX(-260px)}to{transform:translateX(1000px)}} .dv-s{animation:dv-slide 4.5s ease-in-out infinite}"
        "@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>"
        f'<rect x="60" y="6" width="880" height="2" rx="1" fill="url(#dv-g)" opacity=".8"/><rect class="dv-s" x="0" y="5" width="260" height="4" rx="2" fill="url(#dv-s)" opacity=".55"/></svg>\n'
    )


# ============================================================================
# Avatar + main
# ============================================================================


def refresh_avatar() -> None:
    from PIL import Image  # only needed here

    url = f"https://github.com/{USER}.png?size=400"
    raw = ASSETS / "avatar-source.tmp"
    subprocess.check_call(["curl", "-sL", url, "-o", str(raw)])
    img = Image.open(raw).convert("RGB")
    w, h = img.size
    side = round(min(w, h) * 0.58)
    left, top = round(w * 0.5 - side / 2), round(h * 0.04)
    img.crop((left, top, left + side, top + side)).resize((168, 168), Image.Resampling.LANCZOS).save(ASSETS / "avatar.jpg", quality=86, optimize=True)
    raw.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="rebuild from assets/profile-data.json")
    parser.add_argument("--refresh-avatar", action="store_true", help="re-download and crop the GitHub avatar")
    args = parser.parse_args()
    ASSETS.mkdir(exist_ok=True)
    if args.refresh_avatar:
        refresh_avatar()
    if args.offline:
        data = json.loads(DATA_FILE.read_text())
    else:
        data = fetch()
        DATA_FILE.write_text(json.dumps(data, indent=2) + "\n")
    avatar = ASSETS / "avatar.jpg"
    avatar_b64 = base64.b64encode(avatar.read_bytes()).decode() if avatar.exists() else None
    files = {
        "typing.svg": build_typing(),
        "about.svg": build_about(data, avatar_b64),
        "stack.svg": build_stack(),
        "stats.svg": build_stats(data),
        "divider.svg": build_divider(),
    }
    for name, content in files.items():
        (ASSETS / name).write_text(content, encoding="utf-8")
        print(f"wrote assets/{name} ({len(content) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
