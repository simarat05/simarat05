#!/usr/bin/env python3
"""Pixel-art GitHub profile generator.

Builds a pixel room scene plus about / stats / projects / activity cards as
animated SVGs from your live GitHub data, then writes README.md.

Runs in GitHub Actions with GITHUB_TOKEN. Use `--sample` to preview offline.
Standard library only.
"""
import datetime as dt
import hashlib
import json
import os
import sys
import urllib.request
from xml.sax.saxutils import escape

LOGIN = os.environ.get("PROFILE_USER", "simarat05")
BIO = os.environ.get("PROFILE_BIO", "")  # overrides your GitHub bio if set
TZ_OFFSET = float(os.environ.get("PROFILE_TZ_OFFSET", "5.5"))  # hours from UTC
OUT = os.environ.get("PROFILE_OUT", ".")
ASSETS = os.path.join(OUT, "assets")

# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------
QUERY = """
query($login: String!) {
  user(login: $login) {
    login name bio
    followers { totalCount }
    pinnedItems(first: 6, types: REPOSITORY) {
      nodes { ... on Repository { name description url stargazerCount primaryLanguage { name color } } }
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      totalCount
      nodes { name description url stargazerCount primaryLanguage { name color } }
    }
    recent: repositories(first: 8, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false,
                         orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes {
        name
        defaultBranchRef { target { ... on Commit {
          history(first: 15) { nodes { messageHeadline committedDate author { user { login } } } }
        } } }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def fetch(login, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "pixel-profile"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        payload = json.load(r)
    if "errors" in payload:
        raise SystemExit(f"GraphQL error: {payload['errors']}")
    u = payload["data"]["user"]

    repos = [r for r in u["repositories"]["nodes"] if r["name"].lower() != login.lower()]
    pinned = [r for r in u["pinnedItems"]["nodes"] if r]
    projects = pinned or sorted(repos, key=lambda r: -r["stargazerCount"])[:4]

    commits = []
    for r in u["recent"]["nodes"]:
        if r["name"].lower() == login.lower():
            continue  # skip the profile repo and its bot rebuild commits
        ref = r.get("defaultBranchRef")
        if not ref or not ref.get("target"):
            continue
        for c in ref["target"]["history"]["nodes"]:
            who = ((c.get("author") or {}).get("user") or {}).get("login", "")
            if who.lower() != login.lower():
                continue  # only your own commits
            commits.append((c["committedDate"], r["name"], c["messageHeadline"]))
    commits.sort(reverse=True)

    langs = {}
    for r in repos:
        if r["primaryLanguage"]:
            n = r["primaryLanguage"]["name"]
            langs.setdefault(n, [r["primaryLanguage"]["color"] or "#8b949e", 0])
            langs[n][1] += 1

    cc = u["contributionsCollection"]
    days = [(d["date"], d["contributionCount"])
            for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    return {
        "login": u["login"],
        "name": u["name"] or u["login"],
        "bio": BIO or u["bio"] or "Building things, one commit at a time.",
        "followers": u["followers"]["totalCount"],
        "repo_count": u["repositories"]["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos),
        "commits_total": cc["totalCommitContributions"],
        "prs": cc["totalPullRequestContributions"],
        "contribs": cc["contributionCalendar"]["totalContributions"],
        "projects": projects,
        "commits": [(repo, msg) for _, repo, msg in commits[:16]],
        "langs": sorted(langs.items(), key=lambda kv: -kv[1][1]),
        "days": days,
    }


def sample():
    import random
    random.seed(5)
    today = dt.date(2026, 12, 5)
    days = []
    for i in range(364, -1, -1):
        d = today - dt.timedelta(days=i)
        c = 0
        if i < 7:
            c = random.randint(2, 9)
        elif i < 90 and random.random() < 0.13:
            c = random.randint(1, 6)
        days.append((d.isoformat(), c))
    msgs = ["docs: add git attribution guide", "retrieval: cache the built graph index",
            "docs: explain the ollama setup", "feat: hybrid graph + vector search",
            "fix: handle empty community summaries", "test: cover entity extraction",
            "chore: bump langchain to latest", "refactor: split ingest pipeline"]
    return {
        "login": "simarat05", "name": "simarat05",
        "bio": BIO or "Python developer. Working on graphmind-rag right now.",
        "followers": 0, "repo_count": 5, "stars": 0, "commits_total": 92, "prs": 1,
        "contribs": 100,
        "projects": [
            {"name": "llm-guardrails", "description": "Safety rails and output validation for LLM apps.",
             "url": "https://github.com/simarat05/llm-guardrails", "stargazerCount": 0,
             "primaryLanguage": {"name": "Python", "color": "#3572A5"}},
            {"name": "LLMOps", "description": "Tooling to ship, monitor and evaluate LLM systems.",
             "url": "https://github.com/simarat05/LLMOps", "stargazerCount": 0,
             "primaryLanguage": {"name": "Python", "color": "#3572A5"}},
            {"name": "graphmind-rag", "description": "Graph-powered retrieval-augmented generation.",
             "url": "https://github.com/simarat05/graphmind-rag", "stargazerCount": 0,
             "primaryLanguage": {"name": "Python", "color": "#3572A5"}},
        ],
        "commits": [("graphmind-rag", m) for m in msgs],
        "langs": [("Python", ["#3572A5", 4]), ("Jupyter Notebook", ["#DA5B0B", 1]),
                  ("Shell", ["#89e051", 1])],
        "days": days,
    }


def streaks(days):
    best = run = 0
    for _, c in days:
        run = run + 1 if c else 0
        best = max(best, run)
    cur, seq = 0, list(days)
    if seq and seq[-1][1] == 0:  # today not committed yet: keep yesterday's streak alive
        seq = seq[:-1]
    for _, c in reversed(seq):
        if not c:
            break
        cur += 1
    return cur, best


# --------------------------------------------------------------------------
# Pixel helpers
# --------------------------------------------------------------------------
FONT = {
    "A": [" ### ", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"],
    "B": ["#### ", "#   #", "#   #", "#### ", "#   #", "#   #", "#### "],
    "C": [" ### ", "#   #", "#    ", "#    ", "#    ", "#   #", " ### "],
    "D": ["#### ", "#   #", "#   #", "#   #", "#   #", "#   #", "#### "],
    "E": ["#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#####"],
    "F": ["#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#    "],
    "G": [" ### ", "#   #", "#    ", "# ###", "#   #", "#   #", " ####"],
    "H": ["#   #", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"],
    "I": [" ### ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],
    "J": ["  ###", "   # ", "   # ", "   # ", "   # ", "#  # ", " ##  "],
    "K": ["#   #", "#  # ", "# #  ", "##   ", "# #  ", "#  # ", "#   #"],
    "L": ["#    ", "#    ", "#    ", "#    ", "#    ", "#    ", "#####"],
    "M": ["#   #", "## ##", "# # #", "# # #", "#   #", "#   #", "#   #"],
    "N": ["#   #", "#   #", "##  #", "# # #", "#  ##", "#   #", "#   #"],
    "O": [" ### ", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "],
    "P": ["#### ", "#   #", "#   #", "#### ", "#    ", "#    ", "#    "],
    "Q": [" ### ", "#   #", "#   #", "#   #", "# # #", "#  # ", " ## #"],
    "R": ["#### ", "#   #", "#   #", "#### ", "# #  ", "#  # ", "#   #"],
    "S": [" ####", "#    ", "#    ", " ### ", "    #", "    #", "#### "],
    "T": ["#####", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  "],
    "U": ["#   #", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "],
    "V": ["#   #", "#   #", "#   #", "#   #", "#   #", " # # ", "  #  "],
    "W": ["#   #", "#   #", "#   #", "# # #", "# # #", "# # #", " # # "],
    "X": ["#   #", "#   #", " # # ", "  #  ", " # # ", "#   #", "#   #"],
    "Y": ["#   #", "#   #", " # # ", "  #  ", "  #  ", "  #  ", "  #  "],
    "Z": ["#####", "    #", "   # ", "  #  ", " #   ", "#    ", "#####"],
    "0": [" ### ", "#   #", "#  ##", "# # #", "##  #", "#   #", " ### "],
    "1": ["  #  ", " ##  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],
    "2": [" ### ", "#   #", "    #", "   # ", "  #  ", " #   ", "#####"],
    "3": ["#####", "   # ", "  #  ", "   # ", "    #", "#   #", " ### "],
    "4": ["   # ", "  ## ", " # # ", "#  # ", "#####", "   # ", "   # "],
    "5": ["#####", "#    ", "#### ", "    #", "    #", "#   #", " ### "],
    "6": ["  ## ", " #   ", "#    ", "#### ", "#   #", "#   #", " ### "],
    "7": ["#####", "    #", "   # ", "  #  ", " #   ", " #   ", " #   "],
    "8": [" ### ", "#   #", "#   #", " ### ", "#   #", "#   #", " ### "],
    "9": [" ### ", "#   #", "#   #", " ####", "    #", "   # ", " ##  "],
    ">": ["#    ", " #   ", "  #  ", "   # ", "  #  ", " #   ", "#    "],
    "-": ["     ", "     ", "     ", "#####", "     ", "     ", "     "],
    "_": ["     ", "     ", "     ", "     ", "     ", "     ", "#####"],
    ".": ["     ", "     ", "     ", "     ", "     ", "     ", "  #  "],
    ":": ["     ", "  #  ", "     ", "     ", "     ", "  #  ", "     "],
    "/": ["    #", "    #", "   # ", "  #  ", " #   ", "#    ", "#    "],
    "*": ["     ", "# # #", " ### ", "#####", " ### ", "# # #", "     "],
    "+": ["     ", "  #  ", "  #  ", "#####", "  #  ", "  #  ", "     "],
    " ": ["     "] * 7,
}


def text_width(s, scale=1):
    return len(s) * 6 * scale - scale


def px_text(s, x, y, scale, fill, extra=""):
    """Render text with the 5x7 bitmap font as a single path."""
    d = []
    for i, ch in enumerate(s.upper()):
        g = FONT.get(ch, FONT[" "])
        for r, row in enumerate(g):
            c = 0
            while c < 5:
                if row[c] == "#":
                    start = c
                    while c < 5 and row[c] == "#":
                        c += 1
                    w = c - start
                    d.append(f"M{x + (i * 6 + start) * scale} {y + r * scale}h{w * scale}v{scale}h{-w * scale}z")
                else:
                    c += 1
    return f'<path d="{"".join(d)}" fill="{fill}" {extra}/>'


def rect(x, y, w, h, fill, extra=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" {extra}/>'


def sprite(rows, x, y, pal, s=1, extra=""):
    out = []
    for r, row in enumerate(rows):
        c = 0
        while c < len(row):
            ch = row[c]
            if ch in pal:
                start = c
                while c < len(row) and row[c] == ch:
                    c += 1
                out.append(rect(x + start * s, y + r * s, (c - start) * s, s, pal[ch]))
            else:
                c += 1
    return f'<g {extra}>{"".join(out)}</g>'


def disc(cx, cy, rad, fill):
    out = []
    for yy in range(-rad, rad + 1):
        half = int((rad * rad - yy * yy) ** 0.5 + 0.3)
        out.append(rect(cx - half, cy + yy, half * 2 + 1, 1, fill))
    return "".join(out)


def shade(hexc, f):
    hexc = hexc.lstrip("#")
    v = [int(hexc[i:i + 2], 16) for i in (0, 2, 4)]
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c * f))) for c in v)


def seeded(name):
    return hashlib.md5(name.encode()).digest()


def invader(name, x, y, s, color):
    """Symmetric 9x9 pixel creature, unique per name."""
    h = seeded(name)
    bits = int.from_bytes(h, "big")
    out = []
    for r in range(9):
        for c in range(5):
            on = (bits >> (r * 5 + c)) & 1
            if r in (0, 8) and c < 2:
                on = 0
            if on:
                tone = color if (bits >> (60 + r)) & 1 else shade(color, 0.7)
                out.append(rect(x + c * s, y + r * s, s, s, tone))
                if c != 4:
                    out.append(rect(x + (8 - c) * s, y + r * s, s, s, tone))
    # eyes
    out.append(rect(x + 2 * s, y + 3 * s, s, s, "#0d1117"))
    out.append(rect(x + 6 * s, y + 3 * s, s, s, "#0d1117"))
    return "".join(out)


FONT_UI = "font-family=\"'Segoe UI',-apple-system,Helvetica,Arial,sans-serif\""
FONT_MONO = "font-family=\"ui-monospace,'SFMono-Regular',Consolas,'Liberation Mono',monospace\""

CARD_BG, CARD_BORDER, GREEN, MUTED, WHITE = "#151b26", "#262f3f", "#3fd26b", "#8b949e", "#f0f6fc"


def card_open(w, h, extra_style=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'shape-rendering="crispEdges"><style>{BASE_CSS}{extra_style}</style>'
            f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="14" fill="{CARD_BG}" '
            f'stroke="{CARD_BORDER}" stroke-width="2" shape-rendering="geometricPrecision"/>')


GLOW_ATTR = 'filter="url(#glow)" opacity=".9"'

BASE_CSS = """
.in{opacity:0;animation:in .6s ease forwards}
@keyframes in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.blink{animation:blink 1s steps(1) infinite}
@keyframes blink{50%{opacity:0}}
"""


# --------------------------------------------------------------------------
# Room scene
# --------------------------------------------------------------------------
def build_room(d, now):
    W, H, S = 220, 112, 4
    hour = now.hour
    night = not (6 <= hour < 18)
    o = []
    a = o.append
    a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W * S}" height="{H * S}" viewBox="0 0 {W} {H}" '
      f'shape-rendering="crispEdges">')
    a("""<style>
.tw{animation:tw 2.4s steps(2) infinite}
@keyframes tw{50%{opacity:.15}}
.cloud{animation:drift 26s linear infinite}
@keyframes drift{from{transform:translateX(-30px)}to{transform:translateX(60px)}}
.scroll{animation:scroll var(--dur) linear infinite}
@keyframes scroll{to{transform:translateY(var(--dist))}}
.neon{animation:neon 5s infinite}
@keyframes neon{0%,18%,22%,60%,100%{opacity:1}20%,61%{opacity:.35}}
.steam{animation:steam 2.6s ease-out infinite;opacity:0}
@keyframes steam{0%{opacity:0;transform:translateY(0)}30%{opacity:.8}100%{opacity:0;transform:translateY(-8px)}}
.z{animation:zz 3s ease-out infinite;opacity:0}
@keyframes zz{0%{opacity:0;transform:translate(0,0)}30%{opacity:1}100%{opacity:0;transform:translate(4px,-10px)}}
.tailA{animation:tailA 1.6s steps(1) infinite}
.tailB{animation:tailB 1.6s steps(1) infinite}
@keyframes tailA{50%{opacity:0}}
@keyframes tailB{0%{opacity:0}50%{opacity:1}}
.led{animation:led .9s steps(1) infinite}
@keyframes led{50%{fill:#1f6f3a}}
.lit{animation:lit 7s steps(1) infinite}
@keyframes lit{40%{opacity:0}}
.leaf{animation:sway 4s ease-in-out infinite;transform-origin:50% 100%;transform-box:fill-box}
@keyframes sway{50%{transform:rotate(4deg)}}
.cur{animation:blink 1s steps(1) infinite}
@keyframes blink{50%{opacity:0}}
</style>""")
    # wall
    a(rect(0, 0, W, H, "#1c2038"))
    for yy in range(4, 88, 8):
        for xx in range(4 + (yy // 8 % 2) * 4, W, 8):
            a(rect(xx, yy, 1, 1, "#262b4a"))
    a(rect(0, 84, W, 4, "#151829"))  # skirting
    # floor
    a(rect(0, 88, W, 24, "#4a3426"))
    for i, yy in enumerate(range(92, 112, 5)):
        a(rect(0, yy, W, 1, "#3a281d"))
        for xx in range(((i * 17) % 30), W, 30):
            a(rect(xx, yy - 4, 1, 4, "#3a281d"))
    # rug
    a(rect(70, 96, 96, 10, "#5b2d4a"))
    a(rect(72, 98, 92, 6, "#7a3b62"))
    for xx in range(74, 162, 6):
        a(rect(xx, 100, 3, 2, "#a85a87"))

    # window
    wx, wy, ww, wh = 12, 14, 52, 40
    a(rect(wx - 2, wy - 2, ww + 4, wh + 4, "#0d0f1c"))
    a(f'<clipPath id="win"><rect x="{wx}" y="{wy}" width="{ww}" height="{wh}"/></clipPath>')
    a('<g clip-path="url(#win)">')
    if night:
        a(rect(wx, wy, ww, wh, "#0e1433"))
        a(rect(wx, wy + 22, ww, 18, "#141c45"))
        a(disc(wx + 40, wy + 9, 5, "#f4ecc2"))
        a(disc(wx + 42, wy + 8, 4, "#0e1433"))
        import random
        rnd = random.Random(3)
        for i in range(14):
            sx, sy = wx + rnd.randint(1, ww - 2), wy + rnd.randint(1, 22)
            a(rect(sx, sy, 1, 1, "#ffffff", f'class="tw" style="animation-delay:{rnd.random() * 2.4:.2f}s"'))
        # skyline
        bx = wx
        for bw, bh in [(7, 12), (9, 18), (6, 9), (10, 15), (8, 21), (7, 11), (9, 16)]:
            a(rect(bx, wy + wh - bh, bw, bh, "#080b1d"))
            for ly in range(wy + wh - bh + 2, wy + wh - 1, 3):
                for lx in range(bx + 1, bx + bw - 1, 2):
                    if rnd.random() < 0.3:
                        cls = 'class="lit"' if rnd.random() < 0.3 else ""
                        a(rect(lx, ly, 1, 1, "#f9d65c", f'{cls} style="animation-delay:{rnd.random() * 7:.1f}s"'))
            bx += bw
    else:
        a(rect(wx, wy, ww, wh, "#7cc4ff"))
        a(rect(wx, wy + 26, ww, 14, "#a6d8ff"))
        a(disc(wx + 38, wy + 10, 5, "#ffd447"))
        a(sprite(["..##....", ".######.", "########"], wx + 4, wy + 6, {"#": "#ffffff"}, 1, 'class="cloud"'))
        a(sprite(["...##...", ".######."], wx + 14, wy + 16, {"#": "#f1f8ff"}, 1,
                 'class="cloud" style="animation-delay:-11s"'))
        a(rect(wx, wy + wh - 6, ww, 6, "#5fae5a"))
        a(rect(wx, wy + wh - 6, ww, 1, "#79c96f"))
    a("</g>")
    a(rect(wx + ww // 2 - 1, wy, 2, wh, "#0d0f1c"))
    a(rect(wx, wy + wh // 2 - 1, ww, 2, "#0d0f1c"))
    a(rect(wx - 4, wy + wh + 2, ww + 8, 3, "#6b4a33"))
    a(rect(wx - 4, wy + wh + 5, ww + 8, 1, "#4a3323"))

    # plant on floor
    a(sprite([
        "..g...g...",
        ".gg.g.gg..",
        "..gggggg.g",
        "g..gggg.gg",
        ".gg.gg.gg.",
        "...gggg...",
        "....gg....",
    ], 28, 66, {"g": "#2fa84f"}, 1, 'class="leaf"'))
    a(rect(30, 73, 6, 1, "#1f7a38"))
    a(rect(28, 74, 12, 2, "#b35f3b"))
    a(rect(29, 76, 10, 12, "#9a4f30"))
    a(rect(29, 76, 2, 12, "#b35f3b"))

    # neon username sign
    name = d["login"].upper()[:14]
    tw_ = text_width(name, 1)
    sx = 116 - tw_ // 2
    a(rect(sx - 5, 6, tw_ + 10, 15, "#0f1222"))
    a(rect(sx - 5, 6, tw_ + 10, 1, "#2b3157"))
    a('<filter id="glow" x="-30%" y="-80%" width="160%" height="260%"><feGaussianBlur stdDeviation="1.4"/></filter>')
    a(f'<g class="neon">{px_text(name, sx, 10, 1, "#ff4fa3", GLOW_ATTR)}'
      f'{px_text(name, sx, 10, 1, "#ffd1ea")}</g>')

    # wall calendar showing today
    cx0 = 186
    a(rect(cx0, 6, 16, 18, "#efe6d2"))
    a(rect(cx0, 6, 16, 5, "#e5484d"))
    a(rect(cx0 + 4, 5, 1, 2, "#2b2b2b"))
    a(rect(cx0 + 11, 5, 1, 2, "#2b2b2b"))
    day = f"{now.day:02d}"
    a(px_text(day, cx0 + 2, 13, 1, "#2b2b2b"))
    mon = now.strftime("%b").upper()
    a(f'<text x="{cx0 + 8}" y="10" font-size="3" text-anchor="middle" fill="#fff" {FONT_MONO} '
      f'font-weight="700" shape-rendering="auto">{mon}</text>')


    # shelves with one book per language
    shx = 172
    for sy in (40, 62):
        a(rect(shx, sy, 38, 2, "#7a5235"))
        a(rect(shx, sy + 2, 38, 1, "#4d3322"))
        a(rect(shx + 3, sy + 3, 1, 3, "#4d3322"))
        a(rect(shx + 34, sy + 3, 1, 3, "#4d3322"))
    bx = shx + 2
    langs = d["langs"][:7] or [("Code", ["#3572A5", 1])]
    maxn = max(v[1] for _, v in langs)
    for i, (lang, (color, n)) in enumerate(langs):
        bh = 9 + int(6 * n / maxn)
        bw = 4 if i % 3 else 5
        a(f'<g><title>{escape(lang)}</title>')
        a(rect(bx, 40 - bh, bw, bh, color))
        a(rect(bx, 40 - bh + 2, bw, 1, shade(color, 0.6)))
        a(rect(bx, 40 - 3, bw, 1, shade(color, 0.6)))
        a(rect(bx + bw - 1, 40 - bh, 1, bh, shade(color, 0.75)))
        a("</g>")
        bx += bw + 1
    # leaning book
    a(f'<polygon points="{bx + 1},40 {bx + 4},40 {bx + 10},29 {bx + 7},28" fill="#c9b37c" '
      f'shape-rendering="auto"/>')
    # trophy with star count on lower shelf
    a(sprite([
        "y.yyyyy.y",
        "y.yyyyy.y",
        ".yyyyyyy.",
        "..yyyyy..",
        "...yyy...",
        "....y....",
        "...yyy...",
        "..bbbbb..",
    ], shx + 4, 54, {"y": "#f5c542", "b": "#6b4a33"}))
    a(px_text(str(d["stars"]), shx + 15, 55, 1, "#f5c542"))
    a(px_text("*", shx + 15 + text_width(str(d["stars"])) + 2, 55, 1, "#f5c542"))
    # small cactus pot
    a(sprite(["..c..", ".ccc.", "cccc.", ".ccc.", ".ppp.", ".ppp."], shx + 30, 56,
             {"c": "#4caf50", "p": "#d0724a"}))

    # desk
    a(rect(70, 66, 100, 4, "#9a6a3e"))
    a(rect(70, 70, 100, 2, "#6e4527"))
    a(rect(73, 72, 3, 16, "#5e3b22"))
    a(rect(164, 72, 3, 16, "#5e3b22"))
    a(rect(76, 72, 22, 10, "#7a4e2d"))  # drawer
    a(rect(85, 76, 4, 1, "#c9a26b"))
    # pc tower
    a(rect(138, 73, 13, 15, "#2a2f45"))
    a(rect(140, 75, 9, 1, "#3a4160"))
    a(rect(140, 77, 9, 1, "#3a4160"))
    a(rect(147, 84, 2, 1, "#3fd26b", 'class="led"'))

    # desk lamp + light cone
    a('<polygon points="80,44 88,44 98,66 70,66" fill="#ffe9a6" opacity=".10" shape-rendering="auto"/>')
    a(rect(78, 40, 12, 4, "#f2c94c"))
    a(rect(80, 39, 8, 1, "#d9a92f"))
    a(rect(83, 44, 2, 20, "#3b3f55"))
    a(rect(80, 64, 8, 2, "#3b3f55"))

    # monitor
    mx, my, mw, mh = 100, 26, 56, 36
    a(rect(mx - 2, my - 2, mw + 4, mh + 4, "#3a4160"))
    a(rect(mx, my, mw, mh, "#0b0f14"))
    a(rect(mx + mw // 2 - 3, my + mh + 2, 6, 4, "#3a4160"))
    a(rect(mx + mw // 2 - 9, my + mh + 6, 18, 2, "#2a2f45"))
    # terminal header
    a(rect(mx, my, mw, 4, "#1b2230"))
    for i, c in enumerate(("#ff5f56", "#ffbd2e", "#27c93f")):
        a(rect(mx + 2 + i * 3, my + 1, 2, 2, c))
    a(f'<text x="{mx + 13}" y="{my + 3.1}" font-size="2.6" fill="{MUTED}" {FONT_MONO} '
      f'shape-rendering="auto">~/{escape(d["login"])} $ git log</text>')
    a(f'<clipPath id="scr"><rect x="{mx + 1}" y="{my + 5}" width="{mw - 2}" height="{mh - 6}"/></clipPath>')
    lines = d["commits"] or [(d["login"], "first commit")]
    step, maxc = 4.2, 38
    txt = []
    for k in range(2):
        for i, (repo, msg) in enumerate(lines):
            yy = my + 9 + (k * len(lines) + i) * step
            s_repo = escape(repo[:16])
            rest = msg[: max(8, maxc - len(repo[:16]) - 2)]
            if len(msg) > len(rest):
                rest = rest[:-1] + "…"
            txt.append(f'<text x="{mx + 2}" y="{yy:.1f}" font-size="2.6" {FONT_MONO}>'
                       f'<tspan fill="#f2c94c">{s_repo}: </tspan>'
                       f'<tspan fill="#56d364">{escape(rest)}</tspan></text>')
    dist = -len(lines) * step
    a(f'<g clip-path="url(#scr)" shape-rendering="auto"><g class="scroll" '
      f'style="--dur:{len(lines) * 1.6:.1f}s;--dist:{dist:.1f}px">{"".join(txt)}</g></g>')
    a(rect(mx + mw - 6, my + mh - 4, 2, 1, "#56d364", 'class="cur"'))
    # keyboard + mouse
    a(rect(111, 64, 34, 2, "#c7ccd8"))
    a(rect(111, 63, 34, 1, "#e6e9f0"))
    a(rect(148, 63, 4, 3, "#c7ccd8"))
    # mug with steam
    a(rect(158, 58, 6, 8, "#e9e2d0"))
    a(rect(164, 60, 2, 1, "#e9e2d0"))
    a(rect(165, 60, 1, 4, "#e9e2d0"))
    a(rect(164, 63, 2, 1, "#e9e2d0"))
    a(rect(159, 59, 4, 1, "#6b3f22"))
    for i, xx in enumerate((159, 161, 163)):
        a(rect(xx, 54, 1, 2, "#cfd6e4", f'class="steam" style="animation-delay:{i * 0.8:.1f}s"'))

    # sleeping cat on the rug
    pal = {"o": "#e8963c", "s": "#c4722a", "d": "#3b2516", "p": "#f2b7a0", "w": "#f6d9b8"}
    a(sprite([
        ".............o...o..",
        ".............oo.oo..",
        "......osoosoooooooo.",
        "....ooosoosooodooodo",
        "...ooooooooooooopoo.",
        "..oooooooooooowwww..",
        "..ooooooooooowwwww..",
        "...ww..ww..ww.......",
    ], 172, 80, pal))
    a(sprite(["oo", ".oo", "..o"], 170, 84, {"o": "#e8963c"}, 1, 'class="tailA"'))
    a(sprite(["..o", ".oo", "oo."], 169, 82, {"o": "#e8963c"}, 1, 'class="tailB"'))
    for i in range(2):
        a(f'<g class="z" style="animation-delay:{i * 1.5}s">{px_text("Z", 192, 72, 0.5, "#cfd6e4")}</g>')

    # vignette + caption tag
    a(f'<rect x="0" y="0" width="{W}" height="{H}" fill="none" stroke="#0b0d18" stroke-width="2"/>')
    a(f'<text x="{W - 3}" y="{H - 2.5}" font-size="2.8" text-anchor="end" fill="#c9b9a8" {FONT_MONO} '
      f'shape-rendering="auto" opacity=".7">built {now:%d %b %Y}</text>')
    a("</svg>")
    return "".join(o)


# --------------------------------------------------------------------------
# Cards
# --------------------------------------------------------------------------
def header(label, x, y):
    return (px_text(">", x, y, 2, GREEN) + px_text(label, x + 20, y, 2, GREEN))


def wrap(s, n):
    words, lines, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    lines.append(cur)
    return lines


def build_about(d):
    W, H = 880, 210
    o = [card_open(W, H)]
    o.append(header("ABOUT", 36, 34))
    o.append(f'<text x="36" y="96" font-size="30" font-weight="800" fill="{WHITE}" {FONT_UI} class="in">'
             f'{escape(d["name"])}</text>')
    for i, line in enumerate(wrap(d["bio"], 70)[:2]):
        o.append(f'<text x="36" y="{128 + i * 22}" font-size="16" fill="#c9d1d9" {FONT_UI} class="in" '
                 f'style="animation-delay:.2s">{escape(line)}</text>')
    meta = (f'{d["followers"]} followers  ·  {d["repo_count"]} repositories  ·  '
            f'★ {d["stars"]} stars  ·  {len(d["langs"])} languages')
    o.append(f'<text x="36" y="182" font-size="12.5" fill="{MUTED}" {FONT_MONO} class="in" '
             f'style="animation-delay:.4s">{escape(meta)}</text>')
    # framed identicon avatar
    hue = seeded(d["login"])[0] * 360 // 255
    col = f"hsl({hue},65%,62%)"
    o.append(rect(712, 40, 132, 132, WHITE))
    o.append(rect(718, 46, 120, 120, "#0d1117"))
    o.append(rect(724, 52, 108, 108, "#e9e4d4"))
    h = seeded(d["login"] + "#avatar")
    for r in range(6):
        for c in range(3):
            if (h[r] >> c) & 1:
                for cc in (c, 5 - c):
                    o.append(rect(724 + 9 + cc * 15, 52 + 9 + r * 15, 15, 15, col))
    o.append("</svg>")
    return "".join(o)


def build_stats(d, best):
    W, H = 880, 104
    o = [card_open(W, H)]
    items = [(d["commits_total"], "COMMITS"), (d["prs"], "PULL REQS"),
             (d["stars"], "STARS"), (f"{best}D", "BEST STREAK")]
    for i, (val, label) in enumerate(items):
        x = 36 + i * 212
        delay = f'style="animation-delay:{i * 0.12:.2f}s"'
        o.append(f'<g class="in" {delay}>{px_text(str(val), x, 24, 4, WHITE)}'
                 f'{px_text(label, x, 64, 2, MUTED)}</g>')
        if i:
            o.append(rect(x - 22, 26, 2, 52, CARD_BORDER))
    o.append("</svg>")
    return "".join(o)


def build_section(label, w=880):
    H = 44
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{H}" viewBox="0 0 {w} {H}" '
         f'shape-rendering="crispEdges">']
    o.append(px_text(">", 4, 12, 3, GREEN))
    o.append(px_text(label, 34, 12, 3, GREEN))
    start = 34 + text_width(label, 3) + 20
    for x in range(start, w - 4, 10):
        o.append(rect(x, 22, 5, 2, "#2c3a33"))
    o.append("</svg>")
    return "".join(o)


def build_project(p):
    W, H = 430, 168
    o = [card_open(W, H, ".bob{animation:bob 2.4s ease-in-out infinite}"
                         "@keyframes bob{50%{transform:translateY(-4px)}}")]
    lang = p.get("primaryLanguage") or {"name": "Code", "color": "#58a6ff"}
    color = lang.get("color") or "#58a6ff"
    o.append(rect(22, 34, 100, 100, shade(color, 0.35), 'rx="8" shape-rendering="geometricPrecision"'))
    o.append(f'<g class="bob">{invader(p["name"], 36, 48, 8, shade(color, 1.25))}</g>')
    o.append(f'<text x="142" y="52" font-size="15" font-weight="700" fill="{WHITE}" {FONT_MONO}>'
             f'{escape(p["name"][:28])}</text>')
    desc = p.get("description") or "A project in progress."
    for i, line in enumerate(wrap(desc, 36)[:3]):
        o.append(f'<text x="142" y="{80 + i * 19}" font-size="13" fill="{MUTED}" {FONT_UI}>'
                 f'{escape(line)}</text>')
    o.append(px_text("*", 142, 134, 2, GREEN) + px_text(str(p["stargazerCount"]), 160, 134, 2, GREEN))
    o.append(f'<circle cx="{W - 26 - len(lang["name"]) * 7.3}" cy="141" r="5" fill="{color}" '
             f'shape-rendering="geometricPrecision"/>')
    o.append(f'<text x="{W - 20}" y="145" font-size="12" text-anchor="end" fill="{MUTED}" {FONT_MONO}>'
             f'{escape(lang["name"])}</text>')
    o.append("</svg>")
    return "".join(o)


def build_activity(d, cur, best):
    W, H = 880, 230
    o = [card_open(W, H, ".cell{opacity:0;animation:pop .25s ease forwards}"
                         "@keyframes pop{to{opacity:1}}"
                         ".today{animation:pop .25s ease forwards,pulse 1.6s ease-in-out 3s infinite}"
                         "@keyframes pulse{50%{opacity:.45}}"
                         ".runner{animation:run 9s linear infinite}"
                         "@keyframes run{from{transform:translateX(0)}to{transform:translateX(470px)}}"
                         ".legs{animation:legs .3s steps(1) infinite}@keyframes legs{50%{opacity:0}}"
                         ".legs2{animation:legs2 .3s steps(1) infinite}@keyframes legs2{0%{opacity:0}50%{opacity:1}}")]
    o.append(header("ACTIVITY", 36, 34))
    days = d["days"][-26 * 7:]
    # align to weeks (Sunday start)
    first = dt.date.fromisoformat(days[0][0])
    pad = (first.weekday() + 1) % 7
    cells = [None] * pad + days
    levels = ["#1f2633", "#0e4429", "#006d32", "#26a641", "#39d353"]
    mx = max([c for _, c in days] + [1])
    size, gap, x0, y0 = 14, 4, 36, 78
    ncols = (len(cells) + 6) // 7
    for i, cell in enumerate(cells):
        if cell is None:
            continue
        col, row = divmod(i, 7)
        c = cell[1]
        lvl = 0 if c == 0 else min(4, 1 + int(3 * c / mx + 0.5))
        cls = "today" if i == len(cells) - 1 else "cell"
        o.append(f'<rect class="{cls}" x="{x0 + col * (size + gap)}" y="{y0 + row * (size + gap)}" '
                 f'width="{size}" height="{size}" rx="2" fill="{levels[lvl]}" '
                 f'style="animation-delay:{col * 0.035:.2f}s"><title>{cell[0]}: {c}</title></rect>')
    # tiny runner across the top of the grid
    o.append('<g class="runner">')
    o.append(sprite(["..ww.", ".wwww", "..ww.", ".www."], x0, 60, {"w": GREEN}, 3))
    o.append(sprite(["w...w"], x0, 72, {"w": GREEN}, 3, 'class="legs"'))
    o.append(sprite([".w.w."], x0, 72, {"w": GREEN}, 3, 'class="legs2"'))
    o.append("</g>")
    sx = x0 + ncols * (size + gap) + 50
    for i, (lab, val) in enumerate([("CURRENT STREAK", f"{cur} days"), ("BEST STREAK", f"{best} days"),
                                    ("PAST YEAR", f'{d["contribs"]} contributions')]):
        y = 84 + i * 48
        o.append(f'<text x="{sx}" y="{y}" font-size="11" letter-spacing="1.5" fill="{MUTED}" {FONT_MONO}>'
                 f'{lab}</text>')
        o.append(f'<text x="{sx}" y="{y + 24}" font-size="21" font-weight="800" fill="{WHITE}" {FONT_UI} '
                 f'class="in" style="animation-delay:{0.9 + i * 0.15:.2f}s">{escape(val)}</text>')
    o.append("</svg>")
    return "".join(o)


# --------------------------------------------------------------------------
# README
# --------------------------------------------------------------------------
def build_readme(d, projects):
    login = d["login"]
    cards = []
    for i, p in enumerate(projects):
        cards.append(f'<a href="{p["url"]}"><img src="assets/project-{i}.svg" width="49%" '
                     f'alt="{escape(p["name"])}"/></a>')
    rows = "\n".join(" ".join(cards[i:i + 2]) + "<br/>" for i in range(0, len(cards), 2))
    return f"""<!-- Generated by scripts/build_profile.py. Edit the script, not this file. -->
<p align="center">
  <img src="assets/room.svg" width="100%" alt="Pixel room: the monitor scrolls my latest commits"/>
</p>

<p align="center"><sub>The monitor scrolls my latest commits, the shelf holds a book for every language I write, and the window follows my local time.</sub></p>

<p align="center">
  <img src="assets/about.svg" width="100%" alt="About {escape(login)}"/>
  <img src="assets/stats.svg" width="100%" alt="Stats"/>
</p>

<img src="assets/section-projects.svg" width="100%" alt="Projects"/>

<p align="center">
{rows}
</p>

<p align="center">
  <img src="assets/activity.svg" width="100%" alt="Activity"/>
</p>

<p align="center"><sub>Pixel room · rebuilt twice a day by GitHub Actions</sub></p>
"""


def main():
    if "--sample" in sys.argv:
        d = sample()
        now = dt.datetime(2026, 12, 5, 21, 30)
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            raise SystemExit("Set GITHUB_TOKEN (or run with --sample).")
        d = fetch(LOGIN, token)
        now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(hours=TZ_OFFSET)
    if "--night" in sys.argv:
        now = now.replace(hour=22)
    if "--day" in sys.argv:
        now = now.replace(hour=11)
    cur, best = streaks(d["days"])
    os.makedirs(ASSETS, exist_ok=True)
    for old in os.listdir(ASSETS):  # drop cards for projects you've unpinned
        if old.startswith("project-") and old.endswith(".svg"):
            os.remove(os.path.join(ASSETS, old))
    projects = d["projects"][:6]
    files = {
        "room.svg": build_room(d, now),
        "about.svg": build_about(d),
        "stats.svg": build_stats(d, best),
        "section-projects.svg": build_section("PROJECTS"),
        "activity.svg": build_activity(d, cur, best),
    }
    for i, p in enumerate(projects):
        files[f"project-{i}.svg"] = build_project(p)
    for name, svg in files.items():
        with open(os.path.join(ASSETS, name), "w", encoding="utf-8") as f:
            f.write(svg)
    with open(os.path.join(OUT, "README.md"), "w", encoding="utf-8") as f:
        f.write(build_readme(d, projects))
    print(f"Wrote {len(files)} SVGs and README.md")


if __name__ == "__main__":
    main()
