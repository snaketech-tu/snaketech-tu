"""
Draws the pictures of this profile README: the header banner and one card per project,
each in a light and a dark version. Every word is turned into outlines, so the pictures
look the same on every computer, with or without the fonts.

The fonts (SIL Open Font License) and project icons sit next to this script. Release and
download numbers come from the GitHub API; when it cannot be reached, the last numbers in
assets/stats.json stay. A workflow runs this once a day (.github/workflows/refresh.yml).

    pip install fonttools brotli uharfbuzz
    python3 tools/make_assets.py
"""

import base64
import io
import json
import os
import urllib.request
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "assets"
FONTS = HERE / "fonts"
ICONS = HERE / "icons"
BRANDS = json.loads((ICONS / "brands.json").read_text())
OWNER = "snaketech-tu"

AZURE = "#2fa8ff"

THEMES = {
    "light": {
        "bg_a": "#f7f8fa", "bg_b": "#eceef1", "fg": "#0b0c10", "muted": "#4d525c",
        "card": "#ffffff", "line": "rgba(0,0,0,.18)", "faint": "rgba(0,0,0,.075)", "ghost": "rgba(0,0,0,.06)",
        "dot": "rgba(0,0,0,.2)", "chip": "rgba(0,0,0,.065)", "chip_fg": "#3a3e47",
        "plate": "#0b0c10", "plate_fg": "#ffffff", "pedestal": "#ffffff", "shadow": "rgba(0,0,0,.22)",
    },
    "dark": {
        "bg_a": "#101216", "bg_b": "#0a0b0e", "fg": "#f4f5f7", "muted": "#a3a8b3",
        "card": "#121419", "line": "rgba(255,255,255,.2)", "faint": "rgba(255,255,255,.08)", "ghost": "rgba(255,255,255,.07)",
        "dot": "rgba(255,255,255,.2)", "chip": "rgba(255,255,255,.09)", "chip_fg": "#d2d5db",
        "plate": "#f4f5f7", "plate_fg": "#0b0c10", "pedestal": "#f4f5f7", "shadow": "rgba(0,0,0,.5)",
    },
}


def num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


# --- text as outlines ------------------------------------------------------------------


class Face:
    """One font at one weight: shapes a line with HarfBuzz and returns it as an SVG path."""

    def __init__(self, path: Path, axes: dict | None = None):
        font = TTFont(path)
        if axes:
            font = instancer.instantiateVariableFont(font, axes)
        font.flavor = None
        data = io.BytesIO()
        font.save(data)
        self.tt = TTFont(io.BytesIO(data.getvalue()))
        self.glyphs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.upem = self.tt["head"].unitsPerEm
        self.hb = hb.Font(hb.Face(hb.Blob(data.getvalue())))

    def _shape(self, text: str):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hb, buf, {"kern": True, "liga": True})
        return buf.glyph_infos, buf.glyph_positions

    def width(self, text: str, size: float, spacing: float = 0) -> float:
        _, pos = self._shape(text)
        return sum(p.x_advance for p in pos) * size / self.upem + spacing * size * max(len(pos) - 1, 0)

    def glyph_paths(self, text: str, x: float, y: float, size: float, spacing: float = 0, anchor: str = "start") -> list[str]:
        """The line as one path per glyph, so single letters can get their own colour."""
        if anchor != "start":
            w = self.width(text, size, spacing)
            x -= w if anchor == "end" else w / 2
        infos, pos = self._shape(text)
        s = size / self.upem
        paths, cx = [], 0.0
        for info, p in zip(infos, pos):
            pen = SVGPathPen(self.glyphs, ntos=num)
            gx = x + (cx + p.x_offset) * s
            gy = y - p.y_offset * s
            self.glyphs[self.order[info.codepoint]].draw(TransformPen(pen, (s, 0, 0, -s, gx, gy)))
            paths.append(pen.getCommands())
            cx += p.x_advance + spacing * self.upem
        return paths

    def path(self, text: str, x: float, y: float, size: float, spacing: float = 0, anchor: str = "start") -> str:
        return "".join(self.glyph_paths(text, x, y, size, spacing, anchor))

    def wrap(self, text: str, size: float, max_width: float) -> list[str]:
        lines, line = [], ""
        for word in text.split():
            test = f"{line} {word}".strip()
            if line and self.width(test, size) > max_width:
                lines.append(line)
                line = word
            else:
                line = test
        return lines + [line]


WORDMARK = Face(FONTS / "wordmark.woff2")
DISPLAY = Face(FONTS / "saira-latin-wght-normal.woff2", {"wght": 700})
TEXT = Face(FONTS / "inter-latin-wght-normal.woff2", {"wght": 450})
LABEL = Face(FONTS / "saira-condensed-latin-600-normal.woff2")

LABEL_SPACING = 0.22  # letter spacing of small labels, in em, like on the site


def label(text: str, x: float, y: float, size: float, fill: str, anchor: str = "start") -> str:
    d = LABEL.path(text.upper(), x, y, size, LABEL_SPACING, anchor)
    return f'<path d="{d}" fill="{fill}"/>'


# --- logo, from the site's favicon -----------------------------------------------------

S_PATH = (ICONS / "logo.svg").read_text().split('d="')[1].split('"')[0]


def logo(x: float, y: float, size: float, t: dict) -> str:
    return (
        f'<g transform="translate({num(x)} {num(y)}) scale({num(size / 64)})">'
        f'<path d="M4 4H48L60 16V60H16L4 48Z" fill="{t["plate_fg"]}"/>'
        f'<path fill="{t["plate"]}" fill-rule="evenodd" d="{S_PATH}"/>'
        f'<path d="M48 37L53 42L48 47L43 42Z" fill="{AZURE}"/></g>'
    )


# --- the cat, from the site's sprite (src/app/shared/pixel-cat.ts) ----------------------

CAT_COLORS = {
    "K": "#262b3b", "G": "#9aa1b0", "D": "#5f6778", "W": "#f5f7fb", "P": "#ff9fb8",
    "B": "#e89bb0", "A": AZURE, "N": "#0c7fe0", "T": "#16181f", "L": "#4a5062",
    "S": "#b9bfcc", "E": "#7fe3a0",
}
HALF = [
    "...KK.........", "..KGGK........", "..KGPGK.......", "..KGPPGKKKKKKK", "..KGPPGGGGDGGD",
    ".KGGGGGGGGDGGD", ".KGGGGGGGGGGGD", "KGGDGGGGGGGGGG", "KGGGGGGGGGGGGG", "KDDGGGGGGGGGGG",
    "KGGGGGGGGGGGGG", "KDDGGGGGGGGGGG", "KGGGGGGGGGGWWW", ".KGBBGGGGGWWWP", ".KGBBGGGGGWWKW",
    "..KGGGGGGGWWWK", "...KKGGGGGGWWW", ".....KTTTWWAAW", "....KTTTTLWAAN", "...KTTTTTLWAAW",
    "...KTTKTTTLWWW", "...KTTKTTTLWWS", "...KTTKTTTTLWW", "...KTTKTTTTLWS", "...KTTKTTTTTLW",
    "...KGGKTTTTTTT", "...KWWKTTTTTTT", "....KKKTTTTTTT", "......KTTTTTTK", "......KTTTTTK.",
    "......KTTTTTK.", ".....KGGGGGGK.", ".....KWWWWWWK.", ".....KKKKKKKK.",
]
ROWS = [row + row[::-1] for row in HALF]
EYE_OPEN = [".KK.", "KWKK", "KKKK", "KEEK", ".KK."]
EYE_SHUT = ["....", "....", "KKKK", "....", "...."]
TAIL = [
    [(23, 27), (25, 27), (27, 26), (28, 24), (28, 22), (27, 20)],
    [(23, 27), (25, 27), (27, 26), (28, 24), (29, 22), (29, 20)],
    [(23, 27), (25, 27), (27, 26), (29, 24), (30, 22), (31, 20)],
]


def pixels_to_paths(pixels: dict[tuple[int, int], str]) -> str:
    """One path per colour, with runs of pixels in a row merged into one rectangle."""
    by_color: dict[str, list[str]] = {}
    for (x, y), c in sorted(pixels.items(), key=lambda p: (p[0][1], p[0][0])):
        by_color.setdefault(c, []).append((x, y))
    out = []
    for c, cells in by_color.items():
        cells.sort(key=lambda p: (p[1], p[0]))
        d, i = [], 0
        while i < len(cells):
            x, y = cells[i]
            w = 1
            while i + w < len(cells) and cells[i + w] == (x + w, y):
                w += 1
            d.append(f"M{x} {y}h{w}v1h-{w}z")
            i += w
        out.append(f'<path fill="{CAT_COLORS.get(c, c)}" d="{"".join(d)}"/>')
    return "".join(out)


def tail_pixels(points) -> dict:
    px = {}
    for x, y in points:
        for dx in range(4):
            for dy in range(4):
                px[(x - 1 + dx, y - 1 + dy)] = "K"
    for i, (x, y) in enumerate(points):
        for dx in range(2):
            for dy in range(2):
                px[(x + dx, y + dy)] = "D" if i % 2 else "G"
    return px


def eyes_pixels(rows) -> dict:
    return {
        (ex + i, 8 + j): c
        for ex in (6, 18)
        for j, row in enumerate(rows)
        for i, c in enumerate(row)
        if c != "."
    }


def frames(count: int, shown: list[int], dur: float) -> str:
    """A discrete opacity animation that shows a layer in the listed frames of a loop."""
    values = ";".join("1" if i in shown else "0" for i in range(count))
    times = ";".join(num(i / count) for i in range(count))
    return (
        f'<animate attributeName="opacity" values="{values}" keyTimes="{times}" '
        f'calcMode="discrete" dur="{dur}s" repeatCount="indefinite"/>'
    )


def cat(x: float, y: float, scale: float) -> str:
    """The cat with its feet's top-left art pixel at (x, y). It wags its tail and blinks, slowly."""
    body = {(cx, cy): c for cy, row in enumerate(ROWS) for cx, c in enumerate(row) if c != "."}
    tails = "".join(
        f'<g opacity="{1 if i == 0 else 0}">{pixels_to_paths(tail_pixels(TAIL[i]))}{frames(4, shown, 2.4)}</g>'
        for i, shown in ((0, [0]), (1, [1, 3]), (2, [2]))
    )
    blink = '<animate attributeName="opacity" values="{}" keyTimes="0;0.94;0.97" calcMode="discrete" dur="7s" repeatCount="indefinite"/>'
    return (
        f'<g transform="translate({num(x)} {num(y)}) scale({num(scale)})" shape-rendering="crispEdges">'
        f'<rect x="6" y="34" width="16" height="1" fill="rgba(0,0,0,.3)"/>'
        f"{tails}{pixels_to_paths(body)}"
        f'<g>{pixels_to_paths(eyes_pixels(EYE_OPEN))}{blink.format("1;0;1")}</g>'
        f'<g opacity="0">{pixels_to_paths(eyes_pixels(EYE_SHUT))}{blink.format("0;1;0")}</g>'
        f"</g>"
    )


# --- shapes shared with the site's share cards -------------------------------------------


def cross(x: float, y: float, t: dict, s: float = 8) -> str:
    return f'<path d="M{x - s} {y}H{x + s}M{x} {y - s}V{y + s}" stroke="{t["line"]}" stroke-width="1.2"/>'


def pedestal(cx: float, cy: float, r: float, t: dict) -> str:
    """The diamond stand of the operator select, seen from above and squashed."""
    def diamond(k):
        return f"M{num(cx)} {num(cy - r * k * 0.42)}L{num(cx + r * k)} {num(cy)}L{num(cx)} {num(cy + r * k * 0.42)}L{num(cx - r * k)} {num(cy)}Z"
    return (
        f'<ellipse cx="{cx}" cy="{cy}" rx="{num(r * 1.45)}" ry="{num(r * 0.62)}" fill="none" stroke="{t["dot"]}" stroke-width="1.4" stroke-dasharray="1 8" stroke-linecap="round"/>'
        f'<path d="{diamond(1.2)}" fill="none" stroke="{t["line"]}" stroke-width="1.2"/>'
        f'<path d="{diamond(1.02)}" fill="{AZURE}" transform="translate(4 3)"/>'
        f'<path d="{diamond(1)}" fill="{t["pedestal"]}" stroke="{t["line"]}" stroke-width="1"/>'
        f'<path d="M{num(cx - r * 1.45 - 14)} {cy}l14 -7v14Z M{num(cx + r * 1.45 + 14)} {cy}l-14 -7v14Z" fill="{AZURE}"/>'
    )


def svg(w: int, h: int, title: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{title}">'
        f"<title>{title}</title>{body}</svg>\n"
    )


# --- banner ------------------------------------------------------------------------------


def banner(t: dict) -> str:
    W, H = 1280, 320
    wm_size = 86
    wm_x, wm_y = 196, 178
    wm = WORDMARK.glyph_paths("snake.tech", wm_x, wm_y, wm_size, -0.03)
    tagline = "Senior software engineer"
    tag2 = "Software that helps people"
    lx = 60
    t1w = LABEL.width(tagline.upper(), 15, LABEL_SPACING)
    return svg(W, H, "snake.tech: senior software engineer building software that helps people", f"""
<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["bg_a"]}"/><stop offset="1" stop-color="{t["bg_b"]}"/></linearGradient>
  <pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.2" fill="{t["dot"]}"/></pattern>
  <pattern id="hatch" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(-62)"><rect width="2" height="9" fill="{t["line"]}"/></pattern>
  <linearGradient id="fade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#fff"/></linearGradient>
  <mask id="dotfade"><rect width="{W}" height="{H}" fill="url(#fade)"/></mask>
  <clipPath id="frame"><path d="M0 0H{W - 28}L{W} 28V{H}H0Z"/></clipPath>
</defs>
<g clip-path="url(#frame)">
  <rect width="{W}" height="{H}" fill="url(#bg)"/>
  <rect x="640" y="0" width="{W - 640}" height="150" fill="url(#dots)" mask="url(#dotfade)" opacity=".7"/>
  <path d="{WORDMARK.path("SNAKE.TECH", W + 20, 112, 104, -0.03, "end")}" fill="none" stroke="{t["ghost"]}" stroke-width="1.6"/>
  <path d="M968 -10H984L834 {H + 10}H818Z" fill="{AZURE}"/>
  <path d="M1004 -10H1060L910 {H + 10}H854Z" fill="url(#hatch)" opacity=".7"/>
  {cross(600, 64, t)}{cross(760, 270, t)}{cross(1236, 210, t)}
  <path d="M640 104V82H662" fill="none" stroke="{t["line"]}" stroke-width="1.4"/>
  <path d="M1196 300H1240V256" fill="none" stroke="{t["line"]}" stroke-width="1.4"/>
  {label("snaketech.eu // github", lx, 52, 12, t["muted"])}
  {logo(lx - 6, 96, 112, t)}
  <path d="{"".join(wm[:5] + wm[6:])}" fill="{t["fg"]}"/>
  <path d="{wm[5]}" fill="{AZURE}"/>
  {label(tagline, lx, 262, 15, t["fg"])}
  <rect x="{num(lx + t1w + 18)}" y="256" width="40" height="2" fill="{AZURE}"/>
  {label(tag2, lx + t1w + 76, 262, 15, t["muted"])}
  {pedestal(1092, 276, 54, t)}
  {cat(1092 - 14 * 6, 276 - 33 * 6 - 2, 6)}
  <path d="M{W - 48} {H}H{W}V{H - 48}Z" fill="{AZURE}"/>
</g>
<path d="M0.5 0.5H{W - 28.2}L{W - 0.5} 28.2V{H - 0.5}H0.5Z" fill="none" stroke="{t["line"]}"/>
""")


# --- project cards -----------------------------------------------------------------------

PROJECTS = [
    ("chronos", "Chronos", "Commission management for artists and freelancers", ["Web app"], "Private", "chronos"),
    ("hdrshot", "hdrshot", "HDR screenshots that look right everywhere", ["Rust"], "Open source", "hdrshot"),
    ("kubri", "Kubri", "A fast, pretty and simple Kubernetes GUI for desktop and browser", ["Rust", "Tauri", "Svelte"], "Open source", "kubri"),
    ("immersive-chat", "Immersive Chat", "Your stream chat right on top of your game, only for you", ["Rust", "Tauri"], "Open source", "immersive-chat"),
    ("stackline", "Stackline", "Dashboard for Docker Swarm and Compose, read-only until you say so", ["Rust", "Tauri", "Svelte"], "Open source", "stackline"),
    ("faktur4j", "faktur4j", "E-invoices for Java: ZUGFeRD, Factur-X and XRechnung", ["Java"], "Open source", "faktur4j"),
    ("vrr-deflicker", "VRR De-Flickerer", "Stops the VRR flicker of G-SYNC and FreeSync monitors", ["C++", "NVAPI", "ADLX"], "Open source", "vrr-deflicker"),
    ("custom-software", "Custom Software", "My day job: custom software solutions at scale", ["Spring", "Kubernetes", "Docker"], "Day job", None),
]


def icon(path: str | None, name: str, x: float, y: float, size: float, t: dict) -> str:
    if path is None:
        letter = DISPLAY.path(name[0], x + size / 2, y + size * 0.69, size * 0.56, 0, "middle")
        return (
            f'<path d="M{x} {y}H{x + size - 16}L{x + size} {y + 16}V{y + size}H{x}Z" fill="{t["plate"]}"/>'
            f'<path d="{letter}" fill="{t["plate_fg"]}"/>'
            f'<path d="M{x + size - 22} {y + size - 12}l6 -6l6 6l-6 6Z" fill="{AZURE}"/>'
        )
    file = next(ICONS.glob(f"{path}.*"))
    mime = "image/svg+xml" if file.suffix == ".svg" else "image/webp"
    data = base64.b64encode(file.read_bytes()).decode()
    return f'<image x="{x}" y="{y}" width="{size}" height="{size}" href="data:{mime};base64,{data}"/>'


def card(project, t: dict, stats: dict) -> str:
    pid, name, tagline, stack, status, icon_path = project
    locked = status != "Open source"
    if not locked and pid in stats:
        release, downloads = stats[pid]["release"], stats[pid]["downloads"]
        status = f"{release}  ·  {downloads:,} downloads"
    W, H = 560, 200
    tx = 146
    lines = TEXT.wrap(tagline, 19, W - tx - 34)[:2]
    text = "".join(
        f'<path d="{TEXT.path(line, tx, 108 + i * 25, 19)}" fill="{t["muted"]}"/>' for i, line in enumerate(lines)
    )
    chips, cx = [], tx
    for item in stack:
        w = LABEL.width(item.upper(), 13, LABEL_SPACING) + 22
        chips.append(f'<rect x="{num(cx)}" y="154" width="{num(w)}" height="26" fill="{t["chip"]}"/>')
        chips.append(label(item, cx + 11, 172, 13, t["chip_fg"]))
        cx += w + 6
    status_w = LABEL.width(status.upper(), 13, LABEL_SPACING)
    return svg(W, H, f"{name}: {tagline}", f"""
<defs>
  <clipPath id="c"><path d="M0 0H{W - 26}L{W} 26V{H}H0Z"/></clipPath>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{t["bg_a"]}"/><stop offset="1" stop-color="{t["bg_b"]}"/></linearGradient>
</defs>
<g clip-path="url(#c)">
  <rect width="{W}" height="{H}" fill="url(#bg)"/>
  <path d="{DISPLAY.path(name.upper(), W - 70, H + 22, 84, 0.02, "end")}" fill="none" stroke="{t["ghost"]}" stroke-width="1.4"/>
  <rect x="0" y="34" width="4" height="44" fill="{AZURE}"/>
  {icon(icon_path, name, 28, 44, 96, t)}
  <path d="{DISPLAY.path(name, tx, 76, 36)}" fill="{t["fg"]}"/>
  {text}
  {"".join(chips)}
  <circle cx="{num(W - 36 - status_w - 12)}" cy="31.5" r="3.5" fill="{t["muted"] if locked else AZURE}"/>
  {label(status, W - 36, 36, 13, t["muted"] if locked else t["fg"], "end")}
  <path d="M{W - 56} {H - 48}h16v16M{W - 40} {H - 48}l-16 16" fill="none" stroke="{t["fg"]}" stroke-width="2" stroke-linecap="square"/>
</g>
<path d="M0.5 0.5H{W - 26.2}L{W - 0.5} 26.2V{H - 0.5}H0.5Z" fill="none" stroke="{t["line"]}"/>
""")


def fetch(url: str):
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    if os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def load_stats() -> dict:
    """Latest release and all-time downloads per public project, from the GitHub API."""
    path = OUT / "stats.json"
    stats = json.loads(path.read_text()) if path.exists() else {}
    for pid, *_rest, status, _icon in PROJECTS:
        if status != "Open source":
            continue
        try:
            releases, page = [], 1
            while batch := fetch(f"https://api.github.com/repos/{OWNER}/{pid}/releases?per_page=100&page={page}"):
                releases += batch
                page += 1
            published = [r for r in releases if not r["draft"] and not r["prerelease"]]
            stats[pid] = {
                "release": published[0]["tag_name"] if published else "",
                "downloads": sum(a["download_count"] for r in releases for a in r["assets"]),
            }
        except Exception as error:  # keep the last numbers
            print(f"{pid}: {error}, keeping the last numbers")
    path.write_text(json.dumps(stats, indent=2) + "\n")
    return stats


# --- link buttons and the stack strip ------------------------------------------------------


def brand(name: str, x: float, y: float, size: float, fill: str) -> str:
    return f'<path transform="translate({num(x)} {num(y)}) scale({num(size / 24)})" fill="{fill}" d="{BRANDS[name]}"/>'


def glyph_mail(x, y, size, fill):
    k = size / 24
    return (f'<g transform="translate({num(x)} {num(y)}) scale({num(k)})" fill="none" stroke="{fill}" stroke-width="2.2">'
            '<path d="M2 5h20v14H2z"/><path d="M2 6l10 7 10-7"/></g>')


def glyph_web(x, y, size, fill):
    return f'<g transform="translate({num(x)} {num(y)}) scale({num(size / 64)})"><path fill="{fill}" fill-rule="evenodd" d="{S_PATH}"/><path d="M48 37L53 42L48 47L43 42Z" fill="{AZURE}"/></g>'


BUTTONS = [
    ("website", "snaketech.eu", lambda x, y, s, f: glyph_web(x, y - 1, s + 2, f)),
    ("kofi", "Support me on Ko-fi", lambda x, y, s, f: brand("kofi", x, y, s, f)),
    ("discord", "Discord: snake.tech", lambda x, y, s, f: brand("discord", x, y, s, f)),
    ("mail", "info@snaketech.eu", glyph_mail),
]


def button(text: str, draw_icon, t: dict) -> str:
    H, pad, icon_size = 44, 16, 20
    w = pad + icon_size + 12 + LABEL.width(text.upper(), 14, LABEL_SPACING) + pad + 6
    W = round(w)
    return svg(W, H, text, f"""
<path d="M0 0H{W - 12}L{W} 12V{H}H0Z" fill="{t["plate"]}"/>
{draw_icon(pad, (H - icon_size) / 2, icon_size, t["plate_fg"])}
{label(text, pad + icon_size + 12, 27, 14, t["plate_fg"])}
<path d="M{W - 12} {H}H{W}V{H - 12}Z" fill="{AZURE}"/>
""")


STACK = [
    ("java", "Java"), ("spring-boot", "Spring Boot"), ("docker", "Docker"), ("kubernetes", "Kubernetes"),
    ("rust", "Rust"), ("tauri", "Tauri"), ("svelte", "Svelte"), ("angular", "Angular"),
    ("typescript", "TypeScript"), ("cplusplus", "C++"),
]


def stack_strip(t: dict) -> str:
    W, gap, h, row_gap = 900, 8, 36, 8
    chips, x, y = [], 0, 0
    for icon_name, text in STACK:
        w = 12 + 18 + 10 + LABEL.width(text.upper(), 13, LABEL_SPACING) + 14
        if x + w > W:
            x, y = 0, y + h + row_gap
        chips.append(
            f'<rect x="{num(x)}" y="{y}" width="{num(w)}" height="{h}" fill="{t["chip"]}"/>'
            f'<rect x="{num(x)}" y="{y}" width="3" height="{h}" fill="{AZURE}"/>'
            + brand(icon_name, x + 12, y + 9, 18, t["fg"])
            + label(text, x + 40, y + 23, 13, t["fg"])
        )
        x += w + gap
    return svg(W, y + h, "Java, Spring Boot, Docker, Kubernetes, Rust, Tauri, Svelte, Angular, TypeScript, C++", "".join(chips))


def main() -> None:
    (OUT / "cards").mkdir(parents=True, exist_ok=True)
    (OUT / "buttons").mkdir(parents=True, exist_ok=True)
    stats = load_stats()
    for theme, t in THEMES.items():
        (OUT / f"banner-{theme}.svg").write_text(banner(t))
        (OUT / f"stack-{theme}.svg").write_text(stack_strip(t))
        for project in PROJECTS:
            (OUT / "cards" / f"{project[0]}-{theme}.svg").write_text(card(project, t, stats))
        for name, text, draw in BUTTONS:
            (OUT / "buttons" / f"{name}-{theme}.svg").write_text(button(text, draw, t))
    print("written to", OUT)


if __name__ == "__main__":
    main()
