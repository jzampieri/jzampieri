#!/usr/bin/env python3
"""
Builds the animated SVGs that README.md shows.

    pip install fonttools brotli uharfbuzz
    python scripts/build.py

Every section is drawn twice, for GitHub's light and dark themes, into assets/.
All the copy lives in the CONTENT block below: change a fact there and rebuild.
Type is Geist and Geist Mono (SIL OFL, see scripts/fonts/OFL.txt), subset and
embedded in each SVG, because an SVG shown through <img> cannot load web fonts.
Motion is CSS only and stops under prefers-reduced-motion; every element's
resting state is its final state, so a still frame reads complete.
"""
from __future__ import annotations

import base64
import io
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import uharfbuzz as hb
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "scripts"
OUT = ROOT / "assets"
W = 840  # the README column on github.com, desktop

# =============================================================== CONTENT

EMAIL = "contact.zampieri@gmail.com"

HERO_LEAD = "I write the back-end behind"
HERO_OBJECTS = ["delivery orders.", "debt renegotiation.", "telecom carriers.", "payroll."]
HERO_SUB = ["C#/.NET and Java, microservices", "and AWS. Now at Amdocs, on carrier", "systems in Chile and the Dominican", "Republic."]
HERO_META = ("Back-end Software Engineer", "Now at Amdocs", "São Paulo, BR")
NAME = "Julio Zampieri"

STATEMENT = [
    ("I started on the back-end of a payroll system, where one wrong cent is already a problem. "
     "Then came debt, delivery and telecom. The domain changed, the rule did not:", "ink"),
    ("the data arrives whole on the other side.", "accent"),
]

# keys match the pins in world-map.json (the portfolio's dotted map, Robinson projection)
PLACES = {
    "saoPaulo": ("São Paulo", "Base"),
    "beijing": ("Beijing", "Keeta · Meituan"),
    "santiago": ("Santiago", "Amdocs"),
    "santoDomingo": ("Santo Domingo", "Amdocs"),
}

METRICS = [
    dict(prefix="", value="3.6", suffix="%", was="8%", label="default rate",
         note="Flexible payment rules on a debt negotiation platform.", company="Rede Decisão", domain="Debt"),
    dict(prefix="", value="100", suffix="%", label="connection stability",
         note="OpenDelivery REST/SOAP integrations after the move to microservices.", company="Keeta", domain="Delivery"),
    dict(prefix="−", value="27", suffix="%", label="technical onboarding time",
         note="Standardised data flows and API docs for partners.", company="Keeta", domain="Delivery"),
]

# Oldest first. Deliberately no dates anywhere: the page is about domains and outcomes, not tenure.
JOBS = [
    dict(company="CG Contadores", role="Junior Software Engineer", domain="Payroll",
         summary="A workforce ERP handling sensitive HR and payroll data.",
         stack=["Python", "Django", "React", "PostgreSQL", "CI/CD", "C# / .NET", "React Native"]),
    dict(company="Rede Decisão", role="Software Engineer", domain="Debt negotiation",
         summary="The debt negotiation platform and the system that centralised every unit in the network.",
         stack=["Laravel", "Vue.js", "Python", "MySQL", "Docker", "AWS", "AI agents"]),
    dict(company="Keeta", role="Senior API Integration Analyst", domain="Delivery",
         summary="Technical Integration Manager for OpenDelivery during Keeta's (Meituan) launch in Brazil.",
         stack=["C# / .NET", "AWS", "REST", "SOAP", "OpenDelivery", "Microservices"]),
    dict(company="Amdocs", role="Software Engineer", domain="Telecom", current=True,
         summary="Core engineering on critical carrier systems in Chile and the Dominican Republic.",
         stack=["Java", "Data Vault", "OpenShift", "Scrum"]),
]
STUDY_STACK = ["Node.js", "NestJS", "TypeScript", "Kafka", "SQL Server", "n8n", "Flask"]

EDUCATION = dict(
    degree="Bachelor of Software Engineering",
    school="FIAP",
    status="Graduated",
    languages=[
        ("Português", "Native", None),
        ("English", "C1", "Negotiated integrations in English with Meituan's team in China."),
    ],
    certs=[
        (".NET Development", "FIAP"),
        ("C#: building your first application", "FIAP"),
        ("Big Data", "FIAP"),
        ("Data Driven Decision", "FIAP"),
        ("Data Visualization", "FIAP"),
        ("Python", "FIAP"),
        ("Generative AI Fundamentals", "Universia"),
        ("Python for Data Science", "Alura"),
        ("Django: templates and best practices", "Alura"),
        ("C Language", "Alura"),
    ],
)

CONTACT_FACTS = [  # the address is the longest value, so it takes the last column
    ("Base", "São Paulo, BR"),
    ("LinkedIn", "julio-cesar-zampieri"),
    ("Portfolio", "zampieridev.vercel.app"),
    ("Email", EMAIL),
]

PILLS = [  # file name, label, icon, primary
    ("pill-email", "Email me", "arrow", True),
    ("pill-linkedin", "LinkedIn", "arrow", False),
    ("pill-portfolio", "Portfolio", "arrow", False),
    ("pill-resume", "Résumé", "down", False),
]


# =============================================================== THEMES


@dataclass(frozen=True)
class Palette:
    name: str
    ink: str
    muted: str
    line: str
    strong: str
    accent: str  # marks and text in the accent
    accent_fill: str  # filled surfaces that carry text
    on_accent: str
    on_ink: str
    dot: str
    bg: str  # GitHub's page colour, only for label halos on the map


LIGHT = Palette("light", "#0f0f0f", "#5d5d5a", "rgba(15,15,15,0.13)", "rgba(15,15,15,0.3)",
                "#3443e0", "#3443e0", "#f7f7f5", "#f7f7f5", "rgba(15,15,15,0.26)", "#ffffff")
DARK = Palette("dark", "#ededeb", "#a3a39f", "rgba(237,237,235,0.15)", "rgba(237,237,235,0.34)",
               "#8f99ff", "#3443e0", "#f7f7f5", "#0f0f0f", "rgba(237,237,235,0.22)", "#0d1117")

EASE_OUT = "cubic-bezier(.23,1,.32,1)"
EASE_IN_OUT = "cubic-bezier(.77,0,.175,1)"

# =============================================================== TYPE


class Face:
    def __init__(self, path: Path):
        tt = TTFont(path)
        tt.flavor = None
        buf = io.BytesIO()
        tt.save(buf)
        self.ttf = buf.getvalue()
        self.upem = tt["head"].unitsPerEm
        self.cmap = tt.getBestCmap()
        self.hb = hb.Face(self.ttf)
        glyf = tt["glyf"]
        self.ascent = glyf[self.cmap[ord("l")]].yMax / self.upem  # ascender of l, above cap height
        self.cap = tt["OS/2"].sCapHeight / self.upem
        self.descent = -glyf[self.cmap[ord("p")]].yMin / self.upem

    def shape(self, text: str, size: float, weight: float, tracking: float = 0.0, tnum: bool = False):
        """Glyph x positions in px, kerning and tracking (em) applied. Returns ([(x, advance)], width)."""
        missing = {c for c in text if ord(c) not in self.cmap}
        if missing:
            raise SystemExit(f"glyphs missing from font: {''.join(sorted(missing))!r} in {text!r}")
        font = hb.Font(self.hb)
        font.set_variations({"wght": weight})
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf, {"kern": True, "tnum": tnum})
        k = size / self.upem
        out, x = [], 0.0
        for pos in buf.glyph_positions:
            out.append((x, pos.x_advance * k))
            x += pos.x_advance * k + tracking * size
        return out, (x - tracking * size if out else 0.0)

    def width(self, text, size, weight, tracking=0.0, tnum=False):
        return self.shape(text, size, weight, tracking, tnum)[1]

    def embed(self, chars: set[str], weights: tuple[float, float]) -> str:
        tt = TTFont(io.BytesIO(self.ttf))
        lo, hi = weights
        if lo == hi:
            tt = instancer.instantiateVariableFont(tt, {"wght": lo})
        else:
            tt = instancer.instantiateVariableFont(tt, {"wght": (lo, hi)})
        opts = subset.Options()
        opts.layout_features = ["kern", "tnum"]
        opts.name_IDs = [1, 2]
        opts.flavor = "woff2"
        sub = subset.Subsetter(opts)
        sub.populate(text="".join(sorted(chars)) + " ")
        sub.subset(tt)
        buf = io.BytesIO()
        tt.flavor = "woff2"
        tt.save(buf)
        return base64.b64encode(buf.getvalue()).decode()


SANS = Face(HERE / "fonts" / "Geist.woff2")
MONO = Face(HERE / "fonts" / "GeistMono.woff2")


def fmt(n: float) -> str:
    s = f"{n:.2f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# =============================================================== DOCUMENT


class Doc:
    """One SVG. Tracks which characters each font instance needs so it can embed a subset."""

    def __init__(self, P: Palette):
        self.P = P
        self.body: list[str] = []
        self.defs: list[str] = []
        self.css: list[str] = []
        self.uses: dict[tuple[str, int], set[str]] = defaultdict(set)
        self.var_uses: set[str] = set()
        self.var_range = (460, 460)
        self.n = 0

    def uid(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}{self.n}"

    def add(self, *parts: str):
        self.body.extend(parts)

    # ---- text

    def text(self, s, x, y, size, *, w=460, mono=False, fill=None, tracking=0.0, cls=None,
             style=None, extra="", upper=False, variable=False):
        if upper:
            s = s.upper()
        if variable:
            fam = "gv"
            self.var_uses.update(s)
        else:
            fam = f"{'m' if mono else 'g'}{w}"
            self.uses[("m" if mono else "g", w)].update(s)
        attrs = [f'x="{fmt(x)}"', f'y="{fmt(y)}"', f'font-family="{fam}"', f'font-size="{fmt(size)}"',
                 f'font-weight="{w}"', f'fill="{fill or self.P.ink}"']
        if tracking:
            attrs.append(f'letter-spacing="{fmt(tracking * size)}"')
        if cls:
            attrs.append(f'class="{cls}"')
        if style:
            attrs.append(f'style="{style}"')
        if extra:
            attrs.append(extra)
        return f"<text {' '.join(attrs)}>{esc(s)}</text>"

    def t(self, *a, **kw):
        self.add(self.text(*a, **kw))

    def measure(self, s, size, *, w=460, mono=False, tracking=0.0, upper=False, tnum=False):
        if upper:
            s = s.upper()
        return (MONO if mono else SANS).width(s, size, w, tracking, tnum)

    def label(self, s, x, y, *, fill=None, anchor="start", size=11.5, cls=None, style=None):
        """Mono uppercase label. Right-aligned by measuring, so tracking never shifts it."""
        tr = 0.06
        if anchor == "end":
            x -= self.measure(s, size, mono=True, w=400, tracking=tr, upper=True)
        elif anchor == "middle":
            x -= self.measure(s, size, mono=True, w=400, tracking=tr, upper=True) / 2
        return self.text(s, x, y, size, mono=True, w=400, fill=fill or self.P.muted, tracking=tr,
                         upper=True, cls=cls, style=style)

    def wrap(self, s, size, maxw, *, w=460, tracking=0.0):
        lines, cur = [], ""
        for word in s.split():
            trial = f"{cur} {word}".strip()
            if cur and self.measure(trial, size, w=w, tracking=tracking) > maxw:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        if cur:
            lines.append(cur)
        return lines

    # ---- shapes

    def line(self, x1, y1, x2, y2, stroke, width=1, cls=None, style=None):
        c = f' class="{cls}"' if cls else ""
        st = f' style="{style}"' if style else ""
        return (f'<line x1="{fmt(x1)}" y1="{fmt(y1)}" x2="{fmt(x2)}" y2="{fmt(y2)}" stroke="{stroke}" '
                f'stroke-width="{fmt(width)}"{c}{st}/>')

    def clip(self, x, y, w, h) -> str:
        cid = self.uid("c")
        self.defs.append(f'<clipPath id="{cid}"><rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}"/></clipPath>')
        return cid

    # ---- output

    def render(self, height: float, title: str, desc: str) -> str:
        faces = []
        for (kind, w), chars in sorted(self.uses.items()):
            face = MONO if kind == "m" else SANS
            data = face.embed(chars, (w, w))
            faces.append(f"@font-face{{font-family:{kind}{w};font-weight:{w};"
                         f"src:url(data:font/woff2;base64,{data}) format('woff2')}}")
        if self.var_uses:
            lo, hi = self.var_range
            data = SANS.embed(self.var_uses, (lo, hi))
            faces.append(f"@font-face{{font-family:gv;font-weight:{lo} {hi};"
                         f"src:url(data:font/woff2;base64,{data}) format('woff2')}}")
        css = "\n".join(faces + [
            "text{font-kerning:normal;white-space:pre}",
            ".tnum{font-feature-settings:'tnum'}",
            *dict.fromkeys(self.css),  # sections share helpers; keep each rule once
            "@media (prefers-reduced-motion:reduce){*{animation:none!important}}",
        ])
        h = math.ceil(height)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
            f'role="img" aria-labelledby="t d" fill="none">'
            f'<title id="t">{esc(title)}</title><desc id="d">{esc(desc)}</desc>'
            f"<style>{css}</style>"
            f"<defs>{''.join(self.defs)}</defs>"
            f"{''.join(self.body)}</svg>"
        )


def header(d: Doc, n: int, label: str, note: str | None = None, title: str | None = None) -> float:
    """Hairline, numbered mono label, optional right note and title. Returns the y where content can start."""
    P = d.P
    d.add(d.line(0, 0.5, W, 0.5, P.strong, cls="rule"))
    d.add(d.label(f"{n:02d}", 0, 26, fill=P.muted), d.label(label, 34, 26, fill=P.ink))
    if note:
        d.add(d.label(note, W, 26, anchor="end"))
    d.css.append(f".rule{{transform-box:fill-box;transform-origin:left;animation:grow 1.4s {EASE_OUT} both}}"
                 "@keyframes grow{from{transform:scaleX(0)}}"
                 f".fade{{animation:fade 1s {EASE_OUT} both}}"
                 "@keyframes fade{from{opacity:0;transform:translateY(14px)}}")
    if title:
        d.t(title, -2, 92, 42, w=500, tracking=-0.045, cls="fade", style="animation-delay:.15s")
        return 128
    return 58


# =============================================================== SECTIONS


def hero(P: Palette) -> tuple[str, str]:
    d = Doc(P)
    size, tr = 42, -0.04
    y1 = 46
    y2 = y1 + round(size * 1.12)

    # right column: what and where, flush to the right edge, left-aligned
    sub_size, sub_lh = 15, 22
    sub_w = max(d.measure(s, sub_size, w=420) for s in HERO_SUB)
    sub_x = W - sub_w
    lead_w = d.measure(HERO_LEAD, size, tracking=tr)
    obj_w = max(d.measure(o, size, tracking=tr) for o in HERO_OBJECTS)
    assert max(lead_w, obj_w) + 40 < sub_x, "hero lead runs into the right column"

    d.t(HERO_LEAD, -1, y1, size, tracking=tr, cls="lead")
    cid = d.clip(-4, y2 - size, sub_x - 20, size * 1.32)
    rot = "".join(d.text(o, -1, y2, size, tracking=tr, fill=P.accent, cls=f"rot r{i}",
                         style=f"animation-delay:{fmt(0.5 + i * 3.3)}s")
                  for i, o in enumerate(HERO_OBJECTS))
    d.add(f'<g clip-path="url(#{cid})">{rot}</g>')
    sub_top = 14 + sub_size * 0.75
    for i, s in enumerate(HERO_SUB):
        d.t(s, sub_x, sub_top + i * sub_lh, sub_size, w=420, fill=P.muted, cls="sub",
            style=f"animation-delay:{fmt(0.6 + i * 0.06)}s")

    n = len(HERO_OBJECTS)
    cycle = n * 3.3
    a, b, c = 0.9 / cycle * 100, 3.3 / cycle * 100, 4.2 / cycle * 100
    d.css.append(
        f".lead{{animation:lift 1.2s {EASE_OUT} .15s both}}"
        "@keyframes lift{from{opacity:0;transform:translateY(24px)}}"
        f".sub{{animation:lift 1s {EASE_OUT} both}}"
        f".rot{{transform:translateY({size * 1.3}px);animation:rot {fmt(cycle)}s infinite both;"
        f"animation-timing-function:{EASE_IN_OUT}}}"
        ".r0{transform:none}"
        f"@keyframes rot{{0%{{transform:translateY({size * 1.3}px)}}{fmt(a)}%,{fmt(b)}%{{transform:translateY(0)}}"
        f"{fmt(c)}%{{transform:translateY(-{size * 1.3}px)}}{fmt(c + 0.01)}%,100%{{transform:translateY({size * 1.3}px)}}}}"
    )

    # meta row
    rule_y = y2 + 46
    meta_y = rule_y + 27
    d.add(d.line(0, rule_y + 0.5, W, rule_y + 0.5, P.line, cls="rule"))
    role, now, place = HERO_META
    d.t(role, 0, meta_y, 15, w=500, cls="meta", style="animation-delay:.7s")
    now_w = d.measure(now, 15, w=500)
    nx = W / 2 - now_w / 2 + 9
    d.add(f'<circle cx="{fmt(nx - 16)}" cy="{fmt(meta_y - 5)}" r="4" fill="{P.accent}"/>'
          f'<circle cx="{fmt(nx - 16)}" cy="{fmt(meta_y - 5)}" r="4" fill="{P.accent}" class="ping"/>')
    d.t(now, nx, meta_y, 15, w=500, cls="meta", style="animation-delay:.76s")
    d.t(place, W - d.measure(place, 15, w=500), meta_y, 15, w=500, cls="meta", style="animation-delay:.82s")
    d.css.append(
        f".meta{{animation:lift 1s {EASE_OUT} both}}"
        ".ping{transform-box:fill-box;transform-origin:center;animation:ping 2.4s cubic-bezier(0,0,.2,1) infinite}"
        "@keyframes ping{0%{opacity:.55;transform:scale(1)}70%,100%{opacity:0;transform:scale(3.2)}}"
    )

    # the name, edge to edge
    ntr, rest = -0.05, 460
    probe = 100
    _, w100 = SANS.shape(NAME, probe, rest, ntr)
    nsize = probe * (W + 6) / w100
    glyphs, _ = SANS.shape(NAME, nsize, rest, ntr)
    base = meta_y + 34 + SANS.ascent * nsize
    top, bottom = base - SANS.ascent * nsize - 6, base + SANS.descent * nsize + 8
    cid = d.clip(-20, top, W + 40, bottom - top)
    d.var_range = (440, 640)
    letters = []
    visible = 0
    for ch, (x, adv) in zip(NAME, glyphs):
        if ch == " ":
            continue
        cx = x + adv / 2 - 4
        delay_in = 0.25 + visible * 0.04
        delay_wave = 2.6 + visible * 0.065
        letters.append(d.text(ch, cx, base, nsize, w=rest, variable=True, cls="nm",
                              extra='text-anchor="middle"',
                              style=f"animation-delay:{fmt(delay_in)}s,{fmt(delay_wave)}s"))
        visible += 1
    d.add(f'<g clip-path="url(#{cid})">{"".join(letters)}</g>')
    d.css.append(
        f".nm{{animation:rise 1.5s {EASE_OUT} both,wave 7s ease-in-out infinite}}"
        f"@keyframes rise{{from{{transform:translateY({fmt(nsize * 1.05)}px)}}}}"
        "@keyframes wave{0%,24%,100%{font-weight:460}11%{font-weight:610}}"
    )

    height = bottom
    title = "Julio Zampieri, back-end software engineer"
    desc = (f"{HERO_LEAD} {', '.join(o.rstrip('.') for o in HERO_OBJECTS)}. "
            f"{' '.join(HERO_SUB)} {role}. {now}. {place}.")
    return d.render(height, title, desc), desc


def statement(P: Palette) -> tuple[str, str]:
    d = Doc(P)
    y0 = header(d, 1, "About", note="Payroll · debt · delivery · telecom")
    size, tr, lh = 33, -0.03, 1.22
    words: list[tuple[str, str]] = []
    for chunk, tone in STATEMENT:
        words += [(wd, tone) for wd in chunk.split()]
    lines, cur = [], []
    for wd in words:
        trial = " ".join(x for x, _ in cur + [wd])
        if cur and d.measure(trial, size, tracking=tr) > W - 4:
            lines.append(cur)
            cur = [wd]
        else:
            cur.append(wd)
    lines.append(cur)
    y = y0 + 12 + size * 0.75
    for i, line in enumerate(lines):
        x = 0.0
        runs = []
        # group consecutive words of the same tone into one <text>, positioned by measurement
        groups: list[list] = []
        for wd, tone in line:
            if groups and groups[-1][1] == tone:
                groups[-1][0].append(wd)
            else:
                groups.append([[wd], tone])
        for gi, (ws, tone) in enumerate(groups):
            s = " ".join(ws) + (" " if gi < len(groups) - 1 else "")
            fill = P.accent if tone == "accent" else P.ink
            runs.append(d.text(s, x, y, size, tracking=tr, fill=fill))
            x += d.measure(s, size, tracking=tr) + tr * size
        d.add(f'<g class="ln" style="animation-delay:{fmt(0.2 + i * 0.09)}s">{"".join(runs)}</g>')
        y += size * lh
    d.css.append(f".ln{{animation:lift 1.1s {EASE_OUT} both}}"
                 "@keyframes lift{from{opacity:0;transform:translateY(20px)}}")
    text = " ".join(c for c, _ in STATEMENT)
    return d.render(y - size * lh + size * 0.3 + 6, "About", text), text


def reach(P: Palette) -> tuple[str, str]:
    d = Doc(P)
    y0 = header(d, 2, "Reach", note="4 countries · 2 languages", title="How far the data travels")
    data = json.loads((HERE / "world-map.json").read_text())
    k = W / data["width"]
    top = y0 + 6
    crop = 66.5  # drop Antarctica, nothing travels there
    pts = [p for p in data["points"] if p[1] <= crop]
    path = "".join(f"M{fmt(x)} {fmt(y)}h0" for x, y in pts)
    d.add(f'<g transform="translate(0 {fmt(top)}) scale({fmt(k)})"><path class="map" d="{path}" stroke="{P.dot}" '
          f'stroke-width="0.5" stroke-linecap="round"/></g>')
    d.css.append(f".map{{animation:fade 1.6s {EASE_OUT} .2s both}}")

    pins = {key: (v["x"] * k, top + v["y"] * k) for key, v in data["pins"].items()}
    home = pins["saoPaulo"]
    routes = [  # destination, bend (positive bulges to the left of travel), packet period
        ("santiago", 0.42, 3.6),
        ("santoDomingo", 0.28, 4.4),
        ("beijing", 0.3, 5.2),
    ]
    arcs, packets, rings = [], [], []
    for i, (key, bend, period) in enumerate(routes):
        ax, ay = home
        bx, by = pins[key]
        mx, my = (ax + bx) / 2, (ay + by) / 2
        dx, dy = bx - ax, by - ay
        dist = math.hypot(dx, dy)
        nx, ny = dy / dist, -dx / dist  # left normal in screen space
        if ny > 0:
            nx, ny = -nx, -ny  # always bulge upward
        cx, cy = mx + nx * dist * bend, my + ny * dist * bend
        if key == "santoDomingo":  # bow west over the continent, leave the Atlantic for the label
            cx, cy = mx - abs(dy) * bend, my
        dpath = f"M{fmt(ax)} {fmt(ay)}Q{fmt(cx)} {fmt(cy)} {fmt(bx)} {fmt(by)}"
        length = 0.0
        px, py = ax, ay
        for s in range(1, 201):
            t = s / 200
            qx = (1 - t) ** 2 * ax + 2 * (1 - t) * t * cx + t * t * bx
            qy = (1 - t) ** 2 * ay + 2 * (1 - t) * t * cy + t * t * by
            length += math.hypot(qx - px, qy - py)
            px, py = qx, qy
        seg = 34
        delay = 2.0 + i * 0.9
        travel = 62  # % of the period spent travelling
        arrive = travel * length / (length + seg)
        arcs.append(f'<path d="{dpath}" stroke="{P.strong}" stroke-width="1.1" class="arc a{i}"/>')
        packets.append(f'<path d="{dpath}" stroke="{P.accent}" stroke-width="2.6" stroke-linecap="round" '
                       f'class="pk p{i}"/>')
        rings.append(f'<circle cx="{fmt(bx)}" cy="{fmt(by)}" r="5" stroke="{P.accent}" stroke-width="1.4" '
                     f'class="rg g{i}"/>')
        d.css.append(
            f".a{i}{{stroke-dasharray:{fmt(length)};animation:d{i} 1.8s {EASE_IN_OUT} {fmt(0.5 + i * 0.3)}s both}}"
            f"@keyframes d{i}{{from{{stroke-dashoffset:{fmt(length)}}}}}"
            f".p{i}{{stroke-dasharray:{seg} {fmt(length + seg)};stroke-dashoffset:{seg};"
            f"animation:t{i} {period}s {fmt(delay)}s infinite both}}"
            f"@keyframes t{i}{{0%{{stroke-dashoffset:{seg};animation-timing-function:cubic-bezier(.6,0,.3,1)}}"
            f"{travel}%,100%{{stroke-dashoffset:-{fmt(length)}}}}}"
            f".g{i}{{opacity:0;animation:r{i} {period}s {fmt(delay)}s infinite}}"
            f"@keyframes r{i}{{0%,{fmt(arrive - 0.5)}%{{opacity:0;transform:scale(1)}}{fmt(arrive)}%{{opacity:.9;transform:scale(1)}}"
            f"{fmt(min(arrive + 26, 99))}%,100%{{opacity:0;transform:scale(3.6)}}}}"
        )
    d.add(*arcs, *packets, *rings)
    d.css.append(".rg,.home{transform-box:fill-box;transform-origin:center}"
                 ".home{animation:ping 2.8s cubic-bezier(0,0,.2,1) infinite}"
                 "@keyframes ping{0%{opacity:.5;transform:scale(1)}70%,100%{opacity:0;transform:scale(3.4)}}")

    # pins and labels
    hx, hy = home
    d.add(f'<circle cx="{fmt(hx)}" cy="{fmt(hy)}" r="5.5" fill="{P.ink}" class="home"/>'
          f'<circle cx="{fmt(hx)}" cy="{fmt(hy)}" r="5.5" fill="{P.ink}"/>')
    halo = f'stroke="{P.bg}" stroke-width="5" stroke-linejoin="round" paint-order="stroke"'
    sides = {"saoPaulo": "right", "beijing": "right", "santiago": "left", "santoDomingo": "right"}
    for key, (name, tag) in PLACES.items():
        x, y = pins[key]
        if key != "saoPaulo":
            d.add(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="4.5" fill="{P.accent}"/>')
        side = sides[key]
        nw = d.measure(name, 15, w=500)
        tw = d.measure(tag, 11, mono=True, w=400, tracking=0.06, upper=True)
        lx = x + 13 if side == "right" else x - 13 - max(nw, tw)
        if side == "left":
            nlx, tlx = x - 13 - nw, x - 13 - tw
        else:
            nlx = tlx = lx
        d.add(f'<g class="pl" style="animation-delay:{fmt(1.2 + list(PLACES).index(key) * 0.12)}s">'
              + d.text(name, nlx, y + 1, 15, w=500, extra=halo)
              + d.text(tag.upper(), tlx, y + 17, 11, mono=True, w=400, fill=P.muted, tracking=0.06, extra=halo)
              + "</g>")
    d.css.append(f".pl{{animation:lift .9s {EASE_OUT} both}}"
                 "@keyframes lift{from{opacity:0;transform:translateY(10px)}}")

    height = top + crop * k + 8
    desc = ("A dotted world map. Data travels from São Paulo, my base, to Santiago and Santo Domingo "
            "(Amdocs, telecom carriers in Chile and the Dominican Republic) and to Beijing "
            "(Keeta and Meituan's team in China).")
    return d.render(height, "How far the data travels", desc), desc


def results(P: Palette) -> tuple[str, str]:
    d = Doc(P)
    y0 = header(d, 3, "Results", note="Measured in production", title="What could be measured")
    gap = 24
    cw = (W - 2 * gap) / 3
    size, tr = 100, -0.05
    step = size * 1.1
    descs = []
    for mi, m in enumerate(METRICS):
        x0 = mi * (cw + gap)
        ytop = y0 + 8
        d.add(d.line(x0, ytop + 0.5, x0 + cw, ytop + 0.5, P.ink, 1.2, cls="rule",
                     style=f"animation-delay:{fmt(0.2 + mi * 0.12)}s"))
        d.add(d.label(m["company"], x0, ytop + 24, fill=P.ink),
              d.label(m["domain"], x0 + cw, ytop + 24, anchor="end"))
        base = ytop + 40 + size * SANS.cap + 6
        s = m["prefix"] + m["value"] + m["suffix"]
        glyphs, total = SANS.shape(s, size, 460, tr, tnum=True)
        cid = d.clip(x0 - 6, base - size * 0.86, cw + 12, size * 1.02)
        parts = []
        digit_i = 0
        for ch, (gx, adv) in zip(s, glyphs):
            x = x0 + gx - 3
            if ch.isdigit():
                dg = int(ch)
                spins = 10 + dg
                strip = "".join(d.text(str(j % 10), x, base + j * step, size, tracking=tr, cls="tnum")
                                for j in range(spins + 1))
                dur = 1.7 + digit_i * 0.35
                # rests on the final digit; the animation starts the strip at 0 and spins it into place
                parts.append(f'<g style="transform:translateY(-{fmt(spins * step)}px);'
                             f'animation:roll {fmt(dur)}s {EASE_OUT} {fmt(0.35 + mi * 0.15)}s both">{strip}</g>')
                d.css.append("@keyframes roll{from{transform:translateY(0)}}")
                digit_i += 1
            else:
                parts.append(d.text(ch, x, base, size, tracking=tr, cls="tnum fade",
                                    style=f"animation-delay:{fmt(0.5 + mi * 0.15)}s"))
        d.add(f'<g clip-path="url(#{cid})">{"".join(parts)}</g>')
        if m.get("was"):
            wx = x0 + total + 16
            ws = 30
            d.t(m["was"], wx, base, ws, fill=P.muted, tracking=-0.03, cls="fade", style="animation-delay:.6s")
            ww = d.measure(m["was"], ws, tracking=-0.03)
            d.add(d.line(wx - 2, base - ws * 0.34, wx + ww + 2, base - ws * 0.34, P.muted, 2, cls="strike"))
        d.t(m["label"], x0, base + 42, 17, w=500)
        for li, ln in enumerate(d.wrap(m["note"], 14, cw - 8, w=420)):
            d.t(ln, x0, base + 66 + li * 20, 14, w=420, fill=P.muted)
        prefix = "minus " if m["prefix"] else ""
        was = f", down from {m['was']}" if m.get("was") else ""
        descs.append(f"{prefix}{m['value']}{m['suffix']} {m['label']}{was} at {m['company']}: {m['note']}")
    d.css.append(".strike{transform-box:fill-box;transform-origin:left;"
                 f"animation:grow .7s {EASE_OUT} 2.4s both}}")
    height = y0 + 8 + 40 + size * SANS.cap + 6 + 66 + 2 * 20 + 6
    desc = " ".join(descs)
    return d.render(height, "What could be measured", desc), desc


def work(P: Palette) -> tuple[str, str]:
    d = Doc(P)
    y0 = header(d, 4, "Work", note="Newest first", title="Four companies, four domains")
    row_h = 100
    col_b = 300  # what the job was
    col_c = 150  # the domain, flush right
    sum_w = W - col_b - col_c - 24
    top = y0 + 8
    descs = []
    for ri, job in enumerate(reversed(JOBS)):  # newest on top, like the résumé
        y = top + ri * row_h
        current = job.get("current", False)
        delay = 0.25 + ri * 0.12
        parts = [d.line(0, y + 0.5, W, y + 0.5, P.ink if ri == 0 else P.line, 1.2 if ri == 0 else 1)]
        parts.append(d.text(job["company"], -1, y + 44, 28, w=500, tracking=-0.035))
        parts.append(d.text(job["role"], 0, y + 68, 14, w=420, fill=P.muted))
        for li, ln in enumerate(d.wrap(job["summary"], 16, sum_w, w=420)):
            parts.append(d.text(ln, col_b, y + 38 + li * 23, 16, w=420))
        parts.append(d.label(job["domain"], W, y + 38, fill=P.accent if current else P.ink, anchor="end"))
        if current:
            nw = d.measure("Now", 11.5, mono=True, w=400, tracking=0.06, upper=True)
            cx = W - nw - 12
            parts.append(f'<circle cx="{fmt(cx)}" cy="{fmt(y + 54)}" r="3.5" fill="{P.accent}"/>'
                         f'<circle cx="{fmt(cx)}" cy="{fmt(y + 54)}" r="3.5" fill="{P.accent}" class="ping"/>')
            parts.append(d.label("Now", W, y + 58, fill=P.accent, anchor="end"))
        d.add(f'<g class="row" style="animation-delay:{fmt(delay)}s">{"".join(parts)}</g>')
        now = ", current role" if current else ""
        descs.append(f"{job['company']}, {job['role']}{now}. {job['domain']}: {job['summary']}")
    bottom = top + row_h * len(JOBS)
    d.add(d.line(0, bottom - 8.5, W, bottom - 8.5, P.line))
    d.css.append(f".row{{animation:lift 1s {EASE_OUT} both}}"
                 "@keyframes lift{from{opacity:0;transform:translateY(18px)}}"
                 ".ping{transform-box:fill-box;transform-origin:center;animation:ping 2.4s cubic-bezier(0,0,.2,1) infinite}"
                 "@keyframes ping{0%{opacity:.6;transform:scale(1)}70%,100%{opacity:0;transform:scale(3)}}")
    desc = " ".join(descs)
    return d.render(bottom - 6, "Four companies, four domains", desc), desc


def toolbox(P: Palette) -> tuple[str, str]:
    d = Doc(P)
    y0 = header(d, 5, "Toolbox", note="Production first, study last", title="Where each tool has run")
    cols = [(j["company"], j["domain"] + (" · now" if j.get("current") else ""), j["stack"], j.get("current", False))
            for j in JOBS]
    cols.append(("Outside work", "Study", STUDY_STACK, False))
    gap = 20
    cw = (W - gap * (len(cols) - 1)) / len(cols)
    top = y0 + 8
    lh = 27
    descs = []
    for ci, (name, when, tools, current) in enumerate(cols):
        x = ci * (cw + gap)
        side = ci == len(cols) - 1
        color = P.accent if current else P.ink
        d.add(f'<g class="col" style="animation-delay:{fmt(0.2 + ci * 0.1)}s">'
              + d.line(x, top + 0.5, x + cw, top + 0.5, color if not side else P.strong, 1.2)
              + d.text(name, x, top + 27, 16, w=500, fill=color, tracking=-0.01)
              + d.label(when, x, top + 46)
              + "</g>")
        for ti, tool in enumerate(tools):
            d.t(tool, x, top + 84 + ti * lh, 15, w=420, fill=P.muted if side else P.ink, cls="col",
                style=f"animation-delay:{fmt(0.45 + ci * 0.1 + ti * 0.04)}s")
        descs.append(f"{name} ({when}): {', '.join(tools)}.")
    d.css.append(f".col{{animation:lift .9s {EASE_OUT} both}}"
                 "@keyframes lift{from{opacity:0;transform:translateY(12px)}}")
    height = top + 84 + (max(len(c[2]) for c in cols) - 1) * lh + 10
    desc = " ".join(descs)
    return d.render(height, "Where each tool has run", desc), desc


def contact(P: Palette) -> tuple[str, str]:
    d = Doc(P)
    y0 = header(d, 7, "Contact", note="Replies in Portuguese or English")
    size, tr = 68, -0.045
    b1 = y0 + 24 + size * SANS.cap
    b2 = b1 + size * 1.04
    d.t("Got a", -3, b1, size, tracking=tr, cls="fade", style="animation-delay:.15s")
    d.t("hard integration?", -3, b2, size, tracking=tr, fill=P.accent, cls="fade", style="animation-delay:.25s")
    d.t("Tell me about it. I reply in Portuguese or English.", 0, b2 + 44, 16, w=420, fill=P.muted,
        cls="fade", style="animation-delay:.35s")

    # the button: a circle with the address running around it
    r = 62
    cx, cy = W - r - 26, (y0 + b2 + 44) / 2 + 6
    ring_r = r + 18
    ring_id = d.uid("ring")
    d.defs.append(f'<path id="{ring_id}" d="M{fmt(cx - ring_r)} {fmt(cy)}a{ring_r} {ring_r} 0 1 1 {2 * ring_r} 0'
                  f'a{ring_r} {ring_r} 0 1 1 -{2 * ring_r} 0"/>')
    circ = 2 * math.pi * ring_r
    unit = f"{EMAIL} · "
    reps = 2
    tsize = 11
    one = d.measure(unit, tsize, mono=True, w=400, tracking=0.08, upper=True)
    tracking = 0.08 + (circ / reps - one) / (len(unit) * tsize)  # stretch so the loop closes exactly
    d.uses[("m", 400)].update((unit * reps).upper())
    d.add(f'<g class="spin" style="transform-origin:{fmt(cx)}px {fmt(cy)}px">'
          f'<text font-family="m400" font-size="{tsize}" font-weight="400" fill="{P.muted}" '
          f'letter-spacing="{fmt(tracking * tsize)}"><textPath href="#{ring_id}">{esc((unit * reps).upper())}</textPath></text></g>')
    tw = d.measure("Email me", 15, w=500)
    d.add(f'<g class="pop"><circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{r}" fill="{P.accent_fill}"/>'
          + d.text("Email me", cx - tw / 2, cy + 5, 15, w=500, fill=P.on_accent)
          + "</g>")
    d.css.append(".spin{transform-box:view-box;animation:spin 28s linear infinite}"
                 "@keyframes spin{to{transform:rotate(360deg)}}"
                 f".pop{{transform-box:fill-box;transform-origin:center;animation:pop 1.2s {EASE_OUT} .5s both}}"
                 "@keyframes pop{from{transform:scale(.4);opacity:0}}")

    # facts row
    fy = b2 + 92
    d.add(d.line(0, fy + 0.5, W, fy + 0.5, P.line))
    fw = W / len(CONTACT_FACTS)
    for i, (k, v) in enumerate(CONTACT_FACTS):
        x = i * fw
        d.add(d.label(k, x, fy + 28), d.text(v, x, fy + 52, 14.5, w=420))
    desc = ("Got a hard integration? Tell me about it. I reply in Portuguese or English. "
            + " ".join(f"{k}: {v}." for k, v in CONTACT_FACTS))
    return d.render(fy + 62, "Contact", desc), desc


def education(P: Palette) -> tuple[str, str]:
    d = Doc(P)
    E = EDUCATION
    y0 = header(d, 6, "Education", note="Graduated · bilingual", title="Education and languages")
    gap = 40
    cw = (W - gap) / 2
    top = y0 + 8

    # degree
    parts = [d.line(0, top + 0.5, cw, top + 0.5, P.ink, 1.2), d.label("Degree", 0, top + 24)]
    lines = d.wrap(E["degree"], 30, cw, tracking=-0.035)
    for i, ln in enumerate(lines):
        parts.append(d.text(ln, -1, top + 70 + i * 36, 30, tracking=-0.035))
    sy = top + 70 + (len(lines) - 1) * 36 + 44
    parts.append(d.text(E["school"], 0, sy, 17, w=500))
    px = d.measure(E["school"], 17, w=500) + 14
    lw = d.measure(E["status"], 11, mono=True, w=400, tracking=0.06, upper=True)
    pw, ph = 12 + 12 + 7 + lw + 12, 26
    parts.append(f'<rect x="{fmt(px + .5)}" y="{fmt(sy - 18.5)}" width="{fmt(pw)}" height="{ph}" rx="{ph / 2}" '
                 f'stroke="{P.strong}"/>'
                 f'<path d="M{fmt(px + 12)} {fmt(sy - 5.5)}l3.5 3.5 6.5 -7" stroke="{P.accent}" stroke-width="1.6" '
                 f'stroke-linecap="round" stroke-linejoin="round"/>')
    parts.append(d.text(E["status"].upper(), px + 31, sy - 1.5, 11, mono=True, w=400, fill=P.ink, tracking=0.06))
    d.add(f'<g class="blk" style="animation-delay:.2s">{"".join(parts)}</g>')
    left_bottom = sy

    # languages
    x = cw + gap
    parts = [d.line(x, top + 0.5, W, top + 0.5, P.ink, 1.2), d.label("Languages", x, top + 24)]
    y = top + 70
    notes = []
    for i, (name, level, note) in enumerate(E["languages"]):
        if i:
            parts.append(d.line(x, y - 34.5, W, y - 34.5, P.line))
        parts.append(d.text(name, x - 1, y, 30, tracking=-0.035))
        strong = level != "Native"
        parts.append(d.label(level, W, y - 8, fill=P.accent if strong else P.muted, anchor="end"))
        if note:
            for li, ln in enumerate(d.wrap(note, 14, cw, w=420)):
                parts.append(d.text(ln, x, y + 26 + li * 20, 14, w=420, fill=P.muted))
                last = y + 26 + li * 20
            y = last
            notes.append(note)
        y += 52
    d.add(f'<g class="blk" style="animation-delay:.32s">{"".join(parts)}</g>')
    right_bottom = y - 52

    # certifications
    ct = max(left_bottom, right_bottom) + 50
    d.add(d.line(0, ct + 0.5, W, ct + 0.5, P.ink, 1.2, cls="rule", style="animation-delay:.4s"),
          d.label("Certifications", 0, ct + 24), d.label(f"{len(E['certs']):02d}", W, ct + 24, anchor="end"))
    per_row, cgap = 5, 20
    ccw = (W - cgap * (per_row - 1)) / per_row
    y = ct + 62
    for r0 in range(0, len(E["certs"]), per_row):
        row = E["certs"][r0:r0 + per_row]
        wrapped = [d.wrap(name, 14, ccw - 6, w=460) for name, _ in row]
        depth = max(len(wl) for wl in wrapped)
        for ci, ((name, issuer), wl) in enumerate(zip(row, wrapped)):
            cx = ci * (ccw + cgap)
            parts = [d.text(ln, cx, y + li * 19, 14, w=460) for li, ln in enumerate(wl)]
            parts.append(d.label(issuer, cx, y + (depth - 1) * 19 + 22))
            d.add(f'<g class="blk" style="animation-delay:{fmt(.5 + (r0 + ci) * .05)}s">{"".join(parts)}</g>')
        y += (depth - 1) * 19 + 22 + 44
    d.css.append(f".blk{{animation:lift 1s {EASE_OUT} both}}"
                 "@keyframes lift{from{opacity:0;transform:translateY(16px)}}")
    langs = ", ".join(f"{n} ({l})" for n, l, _ in E["languages"])
    desc = (f"{E['degree']}, {E['school']}, {E['status'].lower()}. Languages: {langs}. {' '.join(notes)} "
            f"Certifications: {'; '.join(f'{n} ({i})' for n, i in E['certs'])}.")
    return d.render(y - 44 + 6, "Education and languages", desc), desc


def pill(P: Palette, label: str, icon: str, primary: bool) -> str:
    d = Doc(P)
    h, size = 40, 15
    tw = d.measure(label, size, w=500)
    pad, gap, iw = 20, 9, 9
    w = pad + tw + gap + iw + pad
    fg = P.on_accent if primary else P.ink
    shape = (f'<rect x="0.5" y="0.5" width="{fmt(w - 1)}" height="{h - 1}" rx="{(h - 1) / 2}" '
             + (f'fill="{P.accent_fill}"/>' if primary else f'stroke="{P.strong}"/>'))
    ix, iy = pad + tw + gap, h / 2
    if icon == "arrow":
        glyph = (f'<path d="M{fmt(ix)} {fmt(iy + 4.5)}l8 -8M{fmt(ix + 1.5)} {fmt(iy - 3.5)}h6.5v6.5" '
                 f'stroke="{fg}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>')
    else:
        glyph = (f'<path d="M{fmt(ix + 4)} {fmt(iy - 5.5)}v10.5M{fmt(ix)} {fmt(iy + 1)}l4 4 4 -4" '
                 f'stroke="{fg}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>')
    d.add(shape, d.text(label, pad, h / 2 + 5.2, size, w=500, fill=fg), glyph)
    svg = d.render(h, label, label)
    return svg.replace(f'width="{W}"', f'width="{math.ceil(w)}"').replace(f'viewBox="0 0 {W} ', f'viewBox="0 0 {math.ceil(w)} ')


# =============================================================== BUILD

SECTIONS = {
    "hero": hero,
    "about": statement,
    "reach": reach,
    "results": results,
    "work": work,
    "toolbox": toolbox,
    "education": education,
    "contact": contact,
}


def main():
    OUT.mkdir(exist_ok=True)
    for P in (LIGHT, DARK):
        for name, fn in SECTIONS.items():
            svg, _alt = fn(P)  # the alt text in README.md is written from the same copy
            (OUT / f"{name}-{P.name}.svg").write_text(svg, encoding="utf-8")
        for name, label, icon, primary in PILLS:
            (OUT / f"{name}-{P.name}.svg").write_text(pill(P, label, icon, primary), encoding="utf-8")
    for f in sorted(OUT.glob("*-light.svg")):
        print(f"{f.name:28s} {f.stat().st_size / 1024:6.1f} KB")


if __name__ == "__main__":
    main()
