#!/usr/bin/env python3
"""Render the world's atlas SVG sheets from maps/atlas-features.yaml and the style file.

Reads the plotting data in `maps/atlas-features.yaml` and the world's presentation choices in
`author-docs/atlas-style.yaml` (label placement, the style maps, the palette, the legend and
any decorations), and writes line-art SVGs to `maps/svg/`. The output is a *plotting skeleton*
for hand drawing: grid, neatline, features, symbols and a legend -- no finished coastlines, no
texture, no colour wash beyond 10% tints.

    python3 tools/make_atlas.py            # write maps/svg/*.svg
    python3 tools/make_atlas.py --check    # validate only, write nothing
    python3 tools/make_atlas.py --out DIR  # write somewhere else

Requires: Python 3.8+, stdlib only (imports atlas_yaml and yaml_subset from tools/).
"""

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))   # tools/
ROOT = os.path.dirname(HERE)                        # the vault root
sys.path.insert(0, HERE)

OUT = os.path.join(ROOT, "maps", "svg")
DATA_PATH = os.path.join(ROOT, "maps", "atlas-features.yaml")
STYLE_PATH = os.path.join(ROOT, "author-docs", "atlas-style.yaml")

# The drawing vocabulary's defaults; a world may override any of them in `palette:`.
DEFAULT_PALETTE = {"ink": "#2a2521", "mid": "#6d6152", "faint": "#a89c8b",
                   "grid": "#cfc6b6", "water": "#3b5a68", "secret": "#8b1a1a"}
INK = MID = FAINT = GRID = WATER = SECRET = ""

WARNINGS = []


def load_style(problems):
    """This world's presentation, from `author-docs/atlas-style.yaml`. A missing or thin file is
    a WARNING, never a failure: the sheets still draw, with the default ink and no labels."""
    rel = "author-docs/atlas-style.yaml"
    if not os.path.exists(STYLE_PATH):
        WARNINGS.append(
            f"no {rel}: the sheets draw with default ink and no labels, style maps or "
            f"legend -- copy the kit's skeleton from template/author-docs/ and fill it in")
        return {}
    try:
        data = yaml_subset.load(STYLE_PATH)
    except yaml_subset.SchemaError as exc:
        problems.append(f"{rel}: {exc}")
        return {}
    if data.get("schema") != 1:
        problems.append(f"{rel}: schema must be 1")
    for key, why in (("labels", "where each feature's label sits"),
                     ("zones", "which section and type draws as which zone style"),
                     ("symbols", "which section and type draws as which glyph"),
                     ("legend", "the key to the glyphs")):
        if not data.get(key):
            WARNINGS.append(f"{rel}: `{key}:` is empty -- fill in {why}")
    return data


# ---------------------------------------------------------------------------
# plates
# ---------------------------------------------------------------------------
import atlas_yaml   # noqa: E402  (from the kit, via sys.path above)
import kit_config   # noqa: E402
import yaml_subset  # noqa: E402

PROBLEMS = []
STYLE = load_style(PROBLEMS)

PALETTE = dict(DEFAULT_PALETTE)
PALETTE.update(STYLE.get("palette") or {})
INK = PALETTE["ink"]
MID = PALETTE["mid"]
FAINT = PALETTE["faint"]
GRID = PALETTE["grid"]
WATER = PALETTE["water"]
SECRET = PALETTE["secret"]

if not os.path.exists(DATA_PATH):
    sys.exit("make_atlas: no maps/atlas-features.yaml here: this is not a world with an atlas "
             "(the schema and the commands are the kit's worldkit-docs/atlas-guide.md)")

DATA = atlas_yaml.load(DATA_PATH)
atlas_yaml.validate(DATA)

def plate_index(data):
    """Map each frame to its player plates and to its GM overlay, from the plate list."""
    player, gm = {}, {}
    for p in data["plates"]:
        if p.get("gm"):
            gm[p["frame"]] = p["id"]
        else:
            player.setdefault(p["frame"], []).append(p["id"])
    return player, gm


FRAME_PLATES, GM_PLATE_FOR = plate_index(DATA)

# Everything the world decides lives in `author-docs/atlas-style.yaml`: the label placement,
# which section and type draws as which style, the palette, the legend and any decorations.
# A lookup key of `_` in a style map is the entry's type when it has none.
def style_map(name):
    """section -> type -> value, from the style file, flattened to `(section, type)`."""
    out = {}
    for section, by_type in (STYLE.get(name) or {}).items():
        for typ, value in (by_type or {}).items():
            out[(section, None if typ == "_" else typ)] = value
    return out


def _tuple_map(name):
    """id -> tuple of numbers/words, from a style mapping; a null stays null."""
    out = {}
    for key, value in (STYLE.get(name) or {}).items():
        out[key] = None if value is None else tuple(value)
    return out


LABELS = _tuple_map("labels")
ZONE_LABELS = _tuple_map("zone_labels")
LINE_LABELS = {}
for _k, _v in (STYLE.get("line_labels") or {}).items():
    if _v is None:
        LINE_LABELS[_k] = None
    else:
        # [x, y, rotation]
        LINE_LABELS[_k] = ((_v[0], _v[1]), _v[2])

ZONE_FOR = style_map("zones")
ROUTE_FOR = dict((STYLE.get("routes") or {}))
SYMBOL_FOR = style_map("symbols")
RUIN_SYMBOL_FOR = dict((STYLE.get("origins") or {}))


def plates_from(data):
    out = {}
    for p in data["plates"]:
        fr = data["frames"][p["frame"]]
        if "window" in p:
            w = p["window"]
            x0, x1, y0, y1 = w
        else:
            x0, x1 = fr["x"]
            y0, y1 = fr["y"]
        latin = fr.get("latitude") or [-60, 80]
        lat0 = fr.get("lat0", latin[0])
        if latin[0] < 0 < latin[1]:
            hemi = "both"
        else:
            hemi = "S" if latin[0] < 0 else "N"
        out[p["id"]] = dict(
            file=p["file"], paper=tuple(p["paper"]), scale=p["scale"],
            frame=(x0, x1, y0, y1), grid=p["grid"],
            cols="ABCDEFGHIJKLMNOPQR" if (p["id"] == MASTER_PLATE) else None,
            lat=tuple(sorted(abs(v) for v in latin)), hemi=hemi, lat0=lat0,
            bar_km=p.get("bar_km", 500),
            title=f"Plate {p['id']}" if not p.get("gm") else f"GM Overlay {p['id'][-1]}",
            subtitle=p["title"], tint=not p.get("gm", False),
            gm=p.get("gm", False), fine=p.get("fine_refs", False),
            sparse=p["grid"] >= 250 and not p.get("fine_refs", False),
            fr_name=p["frame"],
        )
    return out


DEFAULT_FRAME = atlas_yaml.default_frame(DATA)
GM_SECTION = (STYLE.get("gm") or {}).get("section", "")
GM_SYMBOLS = dict((STYLE.get("gm") or {}).get("symbols") or {})
WORLD_BOXES_SECTION = STYLE.get("world_boxes") or ""
MASTER_PLATE = STYLE.get("master_plate") or ""
WORLD_PLATE = STYLE.get("world_plate") or ""

FRAME_NOTES = dict(STYLE.get("frame_notes") or {})
LEGEND = [(e.get("glyph"), e.get("text", "")) for e in (STYLE.get("legend") or [])]
GM_LEGEND = [(e.get("glyph"), e.get("text", "")) for e in (STYLE.get("gm_legend") or [])]
DECOR = dict(STYLE.get("decorations") or {})
RIDGE_TICKS = DECOR.get("ridge_ticks") or None
CLIFF_TICKS = DECOR.get("cliff_ticks") or ""
SEA_LANE = dict(STYLE.get("sea_lane") or {})
WORLD_LABELS = list(STYLE.get("world_labels") or [])
WORLD_NOTES = list(STYLE.get("world_notes") or [])


def _world_title() -> str:
    """The map's own name: the world's `title`, or the config's fallback."""
    try:
        cfg = kit_config.load_optional(os.path.join(ROOT, "world.config.yaml"))
        if cfg is not None and cfg.title:
            return cfg.title
    except Exception:  # noqa: BLE001 -- a missing config is not the renderer's problem
        pass
    return "Atlas"


WORLD_TITLE = _world_title()
FILLS = {"ink": INK, "mid": MID, "faint": FAINT, "grid": GRID, "water": WATER,
         "secret": SECRET}


def zones_from(data):
    out = []
    for section in (STYLE.get("zones") or {}):
        for e in data.get(section) or []:
            if e.get("status") == "retired" or e.get("map") is False:
                continue
            style = ZONE_FOR.get((section, e.get("type")))
            if not style:
                continue
            fr = e.get("frame") or DEFAULT_FRAME
            if e.get("gm"):
                plates = [GM_PLATE_FOR[fr]] if fr in GM_PLATE_FOR else []
            else:
                plates = FRAME_PLATES.get(fr, [])
            if style == "range" and "points" in e:
                # the range band: the crest, offset to its stated band
                pts = atlas_yaml.points(e["points"])
                band = e.get("y_band") or [min(y for _, y in pts), max(y for _, y in pts)]
                low = [(x, band[0]) for x, _ in pts]
                high = [(x, band[1]) for x, _ in pts][::-1]
                out.append((plates, e["name"], "range", ("poly", low + high),
                            ZONE_LABELS.get(e["id"])))
                continue
            if "bounds" in e:
                x0, y0, x1, y1 = e["bounds"]
                if style in ("wound", "eddyring", "basinring"):
                    geom = ("circle", (x0 + x1) / 2.0, (y0 + y1) / 2.0, (x1 - x0) / 2.0)
                else:
                    geom = ("rect", x0, y0, x1, y1)
            elif "points" in e:
                geom = ("poly", atlas_yaml.points(e["points"]))
            else:
                continue
            out.append((plates, e["name"], style, geom, ZONE_LABELS.get(e["id"])))
    return out


def _lines_of(data, section, by_type):
    out = []
    for e in data.get(section) or []:
        if e.get("status") == "retired" or "points" not in e:
            continue
        style = by_type.get(e.get("type") or "_")
        if not style:
            continue
        lab = LINE_LABELS.get(e["id"])
        out.append((FRAME_PLATES.get(e.get("frame") or DEFAULT_FRAME, []), e["name"], style,
                    atlas_yaml.points(e["points"]),
                    e["name"] if lab else None,
                    lab[0] if lab else None, lab[1] if lab else 0))
    return out


def lines_from(data):
    out = []
    for section in (STYLE.get("lines") or {}):
        out.extend(_lines_of(data, section, dict((STYLE.get("lines") or {}).get(section) or {})))
    for e in data.get("routes") or []:
        if e.get("status") == "retired" or "points" not in e:
            continue
        lab = LINE_LABELS.get(e["id"])
        out.append((FRAME_PLATES.get(e.get("frame") or DEFAULT_FRAME, []), e["name"],
                    ROUTE_FOR.get(e.get("type") or "_", ROUTE_FOR.get("_", "track")),
                    atlas_yaml.points(e["points"]),
                    e["name"] if lab else None, lab[0] if lab else None,
                    lab[1] if lab else 0))
    return out


def points_from(data):
    out = []
    for section in (STYLE.get("symbols") or {}):
        for e in data.get(section) or []:
            if e.get("status") == "retired" or "x" not in e:
                continue
            kind = SYMBOL_FOR.get((section, e.get("type")))
            if not kind:
                continue
            if kind == "by_origin":
                kind = RUIN_SYMBOL_FOR.get(e.get("origin") or "_", RUIN_SYMBOL_FOR.get("_"))
            if not kind:
                continue
            lab = LABELS.get(e["id"], (3.0, 1.0, "start", 0))
            plates = FRAME_PLATES.get(e.get("frame") or DEFAULT_FRAME, [])
            if lab is None:
                out.append((plates, None, kind, e["x"], e["y"], e.get("status", "canon"),
                            0, 0, "start", 0))
            else:
                out.append((plates, e["name"], kind, e["x"], e["y"],
                            e.get("status", "canon"), lab[0], lab[1], lab[2], lab[3]))
    return out


def world_boxes_from(data):
    out = []
    if not WORLD_BOXES_SECTION:
        return out
    for e in data.get(WORLD_BOXES_SECTION) or []:
        x0, x1 = e["global_x"]
        y0, y1 = e["global_y"]
        out.append((e["name"], x0, y0, x1, y1, 0))
    return out


def gm_points_from(data):
    out = []
    if not GM_SECTION:
        return out
    for e in data.get(GM_SECTION) or []:
        if e.get("status") == "retired":
            continue
        kind = GM_SYMBOLS.get(e.get("type"))
        fr = e.get("frame") or DEFAULT_FRAME
        plates = [GM_PLATE_FOR[fr]] if fr in GM_PLATE_FOR else []
        out.append((plates, e["name"], e["x"], e["y"], kind, e.get("note")))
    return out


PLATES = plates_from(DATA)
ZONES = zones_from(DATA)
LINES = lines_from(DATA)
POINTS = points_from(DATA)
WORLD_BOXES = world_boxes_from(DATA)
GM_POINTS = gm_points_from(DATA)

# ---------------------------------------------------------------------------
# drawing helpers
# ---------------------------------------------------------------------------
class Plate:
    def __init__(self, key, spec):
        self.key, self.s, self.out = key, spec, []
        self.pw, self.ph = spec["paper"]
        x0, x1, y0, y1 = spec["frame"]
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1
        self.k = spec["scale"] / 1_000_000.0          # km per mm
        self.w = (x1 - x0) / self.k
        self.h = (y1 - y0) / self.k
        self.ox = (self.pw - self.w) / 2.0
        self.oy = (self.ph - self.h) / 2.0
        self.gm = spec["gm"]
        self.tint = spec["tint"]
        self.sparse = spec.get("sparse", True)
        self.fine = spec.get("fine", False)

    # km -> mm
    def X(self, x):
        return self.ox + (x - self.x0) / self.k

    def Y(self, y):
        return self.oy + (self.y1 - y) / self.k

    def add(self, s):
        self.out.append(s)

    def line(self, x1, y1, x2, y2, stroke=INK, w=0.25, dash=None, cap="round", opacity=1.0):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                 f'stroke="{stroke}" stroke-width="{w}" stroke-linecap="{cap}"{d} '
                 f'opacity="{opacity}"/>')

    def polyline(self, pts, stroke=INK, w=0.25, dash=None, fill="none", opacity=1.0, close=False):
        d = " ".join(f"{self.X(x):.2f},{self.Y(y):.2f}" for x, y in pts)
        tag = "polygon" if close else "polyline"
        ds = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<{tag} points="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{w}" '
                 f'stroke-linejoin="round" stroke-linecap="round"{ds} opacity="{opacity}"/>')

    def curve(self, pts, stroke=INK, w=0.25, dash=None, opacity=1.0):
        if len(pts) < 2:
            return
        d = [f'M {self.X(pts[0][0]):.2f},{self.Y(pts[0][1]):.2f}']
        for i in range(len(pts) - 1):
            p0 = pts[i - 1] if i > 0 else pts[i]
            p1, p2 = pts[i], pts[i + 1]
            p3 = pts[i + 2] if i + 2 < len(pts) else p2
            c1 = (p1[0] + (p2[0] - p0[0]) / 8.0, p1[1] + (p2[1] - p0[1]) / 8.0)
            c2 = (p2[0] - (p3[0] - p1[0]) / 8.0, p2[1] - (p3[1] - p1[1]) / 8.0)
            d.append(f'C {self.X(c1[0]):.2f},{self.Y(c1[1]):.2f} '
                     f'{self.X(c2[0]):.2f},{self.Y(c2[1]):.2f} '
                     f'{self.X(p2[0]):.2f},{self.Y(p2[1]):.2f}')
        ds = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<path d="{" ".join(d)}" fill="none" stroke="{stroke}" stroke-width="{w}" '
                 f'stroke-linecap="round" stroke-linejoin="round"{ds} opacity="{opacity}"/>')

    def rect(self, x0, y0, x1, y1, stroke=INK, w=0.25, dash=None, fill="none", opacity=1.0):
        ds = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<rect x="{self.X(x0):.2f}" y="{self.Y(y1):.2f}" '
                 f'width="{(x1 - x0) / self.k:.2f}" height="{(y1 - y0) / self.k:.2f}" '
                 f'fill="{fill}" stroke="{stroke}" stroke-width="{w}"{ds} opacity="{opacity}"/>')

    def circle(self, cx, cy, r_mm, stroke=INK, w=0.25, fill="none", dash=None, opacity=1.0):
        ds = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r_mm:.2f}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="{w}"{ds} opacity="{opacity}"/>')

    def text(self, x, y, s, size=2.4, anchor="start", rot=0, fill=INK, weight="normal",
             spacing=0, style="normal", opacity=1.0):
        tr = ""
        if rot:
            tr = f' transform="rotate({rot} {x:.2f} {y:.2f})"'
        sp = f' letter-spacing="{spacing}"' if spacing else ""
        self.add(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" text-anchor="{anchor}" '
                 f'font-weight="{weight}" font-style="{style}" fill="{fill}"{sp}{tr} '
                 f'opacity="{opacity}">{esc(s)}</text>')

    def kmtext(self, x, y, s, **kw):
        self.text(self.X(x), self.Y(y), s, **kw)

# ---------------------------------------------------------------------------
# symbols
# ---------------------------------------------------------------------------
def symbol(p, kind, x, y, status, gm=False):
    """Draw one symbol at km x,y. Returns nothing."""
    X, Y = p.X(x), p.Y(y)
    ink = SECRET if gm else INK
    w = 0.35 if gm else 0.28
    if status == "proposed" and not gm:
        ink = MID

    if kind in ("city", "citysealed"):
        p.circle(X, Y, 2.0, ink, w, fill=(SECRET if status == "sealed" else "#ffffff"))
        p.circle(X, Y, 1.15, ink, w, fill=ink)
        if kind == "citysealed":
            p.line(X - 2.9, Y - 2.9, X + 2.9, Y + 2.9, ink, w * 0.8)
            p.line(X - 2.9, Y + 2.9, X + 2.9, Y - 2.9, ink, w * 0.8)
    elif kind == "town":
        p.circle(X, Y, 1.5, ink, w, fill="#ffffff")
        p.circle(X, Y, 0.7, ink, w, fill=ink)
    elif kind == "village":
        p.circle(X, Y, 1.0, ink, w, fill="#ffffff")
    elif kind == "hold":
        p.rect_mm(X - 1.5, Y - 1.5, 3.0, 3.0, ink, w)
        p.line(X - 0.6, Y + 1.5, X - 0.6, Y - 0.3, ink, w)
        p.line(X + 0.6, Y + 1.5, X + 0.6, Y - 0.3, ink, w)
        p.line(X - 0.6, Y - 0.3, X + 0.6, Y - 0.3, ink, w)
    elif kind == "ruin1":
        p.rect_mm(X - 1.4, Y - 1.4, 2.8, 2.8, ink, w, dash="0.5 0.5")
        p.line(X - 1.4, Y - 1.4, X + 1.4, Y + 1.4, ink, w * 0.7)
    elif kind == "ruin2":
        p.add(f'<polygon points="{X:.2f},{Y - 1.6:.2f} {X + 1.6:.2f},{Y + 1.2:.2f} '
              f'{X - 1.6:.2f},{Y + 1.2:.2f}" fill="none" stroke="{ink}" stroke-width="{w}"/>')
    elif kind == "ruin3":
        p.add(f'<polygon points="{X:.2f},{Y - 1.7:.2f} {X + 1.6:.2f},{Y:.2f} '
              f'{X:.2f},{Y + 1.7:.2f} {X - 1.6:.2f},{Y:.2f}" fill="none" '
              f'stroke="{ink}" stroke-width="{w}"/>')
    elif kind == "sentinel":
        for i in range(7):
            a = math.radians(i * 360 / 7 - 90)
            p.circle(X + 1.7 * math.cos(a), Y + 1.7 * math.sin(a), 0.38, ink, 0.18, fill=ink)
    elif kind == "well":
        p.circle(X, Y, 1.1, ink, w)
        for a in (0, 90, 180, 270):
            r = math.radians(a)
            p.line(X + 1.4 * math.cos(r), Y + 1.4 * math.sin(r),
                   X + 2.2 * math.cos(r), Y + 2.2 * math.sin(r), ink, w * 0.8)
    elif kind == "knot":
        p.circle(X, Y, 1.2, ink, w)
        p.line(X - 1.7, Y, X + 1.7, Y, ink, w * 0.8)
        p.line(X, Y - 1.7, X, Y + 1.7, ink, w * 0.8)
    elif kind == "holy":
        p.add(f'<polygon points="{X:.2f},{Y - 1.6:.2f} {X + 1.0:.2f},{Y:.2f} '
              f'{X:.2f},{Y + 1.6:.2f} {X - 1.0:.2f},{Y:.2f}" fill="#ffffff" '
              f'stroke="{ink}" stroke-width="{w}"/>')
        p.circle(X, Y, 0.3, ink, 0.15, fill=ink)
    elif kind == "pass":
        p.line(X - 1.6, Y + 1.0, X, Y - 1.2, ink, w)
        p.line(X, Y - 1.2, X + 1.6, Y + 1.0, ink, w)
        p.line(X - 0.8, Y - 0.1, X, Y - 1.2, ink, w * 0.7, dash="0.4 0.4")
        p.line(X + 0.8, Y - 0.1, X, Y - 1.2, ink, w * 0.7, dash="0.4 0.4")
    elif kind == "gate":
        p.circle(X, Y, 1.6, ink, w * 1.2, dash="1.0 0.8")
    elif kind == "pool":
        p.add(f'<ellipse cx="{X:.2f}" cy="{Y:.2f}" rx="4.2" ry="3.0" fill="{WATER}" '
              f'fill-opacity="0.18" stroke="{ink}" stroke-width="{w}"/>')
    elif kind == "wrecks":
        for dx, dy in ((0, 0), (3.2, 1.6), (-2.6, 2.0), (1.2, -2.4), (-3.4, -1.4)):
            p.line(X + dx - 0.7, Y + dy, X + dx + 0.7, Y + dy, ink, 0.3)
    elif kind == "hushed":
        p.circle(X, Y, 3.0, SECRET, 0.25, dash="0.4 0.6")
    elif kind == "hearth":
        for a in (90, 210, 330):
            r = math.radians(a)
            p.circle(X + 1.3 * math.cos(r), Y + 1.3 * math.sin(r), 0.8, SECRET, 0.3)
        p.circle(X, Y, 0.35, SECRET, 0.2, fill=SECRET)
    elif kind == "seed":
        p.add(f'<polygon points="{X:.2f},{Y - 2.2:.2f} {X + 2.2:.2f},{Y - 0.7:.2f} '
              f'{X + 1.4:.2f},{Y + 2.0:.2f} {X - 1.4:.2f},{Y + 2.0:.2f} '
              f'{X - 2.2:.2f},{Y - 0.7:.2f}" fill="none" stroke="{SECRET}" '
              f'stroke-width="0.45" stroke-dasharray="1.4 0.7"/>')
    elif kind == "stronghold":
        p.circle(X, Y, 5.0, SECRET, 0.3, dash="0.6 0.5")
        p.circle(X, Y, 3.4, SECRET, 0.3, dash="0.6 0.5")
    elif kind == "trade":
        p.rect_mm(X - 2.6, Y - 2.6, 5.2, 5.2, SECRET, 0.3, dash="0.8 0.8")
    elif kind == "monument":
        p.circle(X, Y, 2.0, ink, w * 1.2)
        p.rect_mm(X - 1.1, Y - 1.1, 2.2, 2.2, ink, w * 0.8)
    elif kind == "wyrm":
        p.circle(X, Y, 1.9, SECRET, 0.4, dash="0.9 0.5")
        p.add(f'<path d="M {X - 2.6:.2f},{Y + 1.4:.2f} Q {X:.2f},{Y - 3.0:.2f} '
              f'{X + 2.6:.2f},{Y + 1.4:.2f}" fill="none" stroke="{SECRET}" stroke-width="0.35"/>')
    elif kind == "cantor":
        pts = " ".join(f"{X + 1.5 * math.cos(math.radians(a)):.2f},"
                       f"{Y + 1.5 * math.sin(math.radians(a)):.2f}" for a in range(0, 361, 40))
        p.add(f'<polyline points="{pts}" fill="none" stroke="{SECRET}" stroke-width="0.4"/>')
    elif kind == "silentcity":
        p.circle(X, Y, 2.2, SECRET, 0.35, dash="1.2 0.6")
        p.line(X - 1.5, Y, X + 1.5, Y, SECRET, 0.3)
        p.line(X, Y - 1.5, X, Y + 1.5, SECRET, 0.3)
    elif kind == "nine":
        for i in range(9):
            a = math.radians(i * 40 - 90)
            p.circle(X + 3.4 * math.cos(a), Y + 3.4 * math.sin(a), 0.45, SECRET, 0.25, fill=SECRET)
    elif kind == "continent":
        pass


def rect_mm(self, x, y, w, h, stroke=INK, sw=0.25, dash=None, fill="none"):
    ds = f' stroke-dasharray="{dash}"' if dash else ""
    self.add(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" '
             f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{ds}/>')


Plate.rect_mm = rect_mm


FINE_COLS = [a + b for a in [""] + list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
             for b in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]


def fine_ref(x, y):
    """100 km grid reference, e.g. V17. Same origin as the master grid."""
    return f"{FINE_COLS[int(x // 100)]}{int(y // 100) + 1:02d}"


def esc(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# ---------------------------------------------------------------------------
# plate furniture
# ---------------------------------------------------------------------------
ZONE_STYLE = {
    "saltflat": dict(fill="#f2ede2", stroke=FAINT, dash="2 1.6", w=0.3),
    "drygulf": dict(fill="#e8e2d4", stroke=FAINT, dash="1.2 1.2", w=0.3),
    "forest": dict(fill="#e9ece0", stroke=FAINT, dash=None, w=0.25),
    "fae": dict(fill="#e4e7dd", stroke=FAINT, dash="0.6 1.4", w=0.3),
    "ash": dict(fill="#ece9e4", stroke=FAINT, dash=None, w=0.25),
    "storm": dict(fill="#e6eaec", stroke=FAINT, dash=None, w=0.25),
    "salt": dict(fill="#f2efe6", stroke=FAINT, dash=None, w=0.25),
    "scrub": dict(fill="#efe9da", stroke=FAINT, dash="3 2", w=0.3),
    "range": dict(fill="#f0ede6", stroke=FAINT, dash=None, w=0.3),
    "ice": dict(fill="#e8eef0", stroke=FAINT, dash="0.8 1.2", w=0.3),
    "sea": dict(fill="#eef2f4", stroke="none", dash=None, w=0.0),
    "label": dict(fill=None, stroke="none", dash=None, w=0.01),
    "plateau": dict(fill="#f4f1e9", stroke=FAINT, dash="3 2", w=0.3),
    "coastband": dict(fill="#f0ece3", stroke=FAINT, dash="2 2", w=0.3),
    "badlands": dict(fill="#efeade", stroke=FAINT, dash="1 1.6", w=0.3),
    "warm": dict(fill="#f0e8dc", stroke=FAINT, dash=None, w=0.25),
    "lee": dict(fill="#e9ece0", stroke=FAINT, dash=None, w=0.25),
    "wound": dict(fill="#e6e0d4", stroke=MID, dash=None, w=0.5),
    "eddyring": dict(fill=None, stroke=MID, dash="2 2", w=0.45),
    "basinring": dict(fill="#eae6dc", stroke=MID, dash="1 1", w=0.45),
    "tundra": dict(fill="#eeeee6", stroke=FAINT, dash="0.6 1.6", w=0.3),
    "jungle": dict(fill="#e6eade", stroke=FAINT, dash=None, w=0.25),
    "canopy": dict(fill="#dde3d6", stroke=FAINT, dash="0.6 1.2", w=0.3),
    "breach": dict(fill="#e2ddda", stroke=SECRET, dash="1.4 0.8", w=0.5),
    "seam": dict(fill="#e8e3d8", stroke=FAINT, dash="0.5 0.9", w=0.35),
    "steppe": dict(fill="#f1eee3", stroke=FAINT, dash="3 2", w=0.3),
}

LINE_STYLE = {
    "coast": dict(stroke=MID, w=0.5, dash="1.2 1.4"),
    "crest": dict(stroke=FAINT, w=0.35, dash=None),
    "lane": dict(stroke=MID, w=0.5, dash="4 2"),
    "river": dict(stroke=WATER, w=0.55),
    "ley": dict(stroke=MID, w=0.45, dash="0.2 1.6"),
    "leyfare": dict(stroke=MID, w=0.45, dash="0.2 2.4"),
    "road": dict(stroke=INK, w=0.3),
    "track": dict(stroke=INK, w=0.28, dash="2.4 1.4"),
    "deatroad": dict(stroke=MID, w=0.3, dash="0.4 0.8"),
    "deeproad": dict(stroke=INK, w=0.34, dash="0.8 1.4"),
}


def furniture(p):
    s = p.s
    # neatline
    inner = 3.0
    p.rect_mm(p.ox - inner, p.oy - inner, p.w + 2 * inner, p.h + 2 * inner, INK, 0.7)
    p.rect_mm(p.ox - inner + 0.9, p.oy - inner + 0.9, p.w + 2 * inner - 1.8,
              p.h + 2 * inner - 1.8, INK, 0.25)

    # grid
    g = s["grid"]
    gx = math.ceil(p.x0 / g) * g
    while gx <= p.x1:
        X = p.X(gx)
        p.line(X, p.oy, X, p.oy + p.h, GRID, 0.18)
        p.text(X, p.oy - 4.4, f"{gx:,}", 1.9, "middle", fill=FAINT)
        p.text(X, p.oy + p.h + 6.0, f"{gx:,}", 1.9, "middle", fill=FAINT)
        gx += g
    gy = math.ceil(p.y0 / g) * g
    while gy <= p.y1:
        Y = p.Y(gy)
        p.line(p.ox, Y, p.ox + p.w, Y, GRID, 0.18)
        p.text(p.ox - 3.2, Y + 0.7, f"{gy:,}", 1.9, "end", fill=FAINT)
        p.text(p.ox + p.w + 3.2, Y + 0.7, f"{gy:,}", 1.9, "start", fill=FAINT)
        gy += g

    # column letters (master grid only)
    if s.get("cols"):
        letters = s["cols"]
        n = min(len(letters), int((p.x1 - p.x0) // g))
        for i in range(n):
            X = p.X(p.x0 + (i + 0.5) * g)
            p.text(X, p.oy - 7.6, letters[i], 2.6, "middle", fill=MID, weight="bold")
            p.text(X, p.oy + p.h + 9.4, letters[i], 2.6, "middle", fill=MID, weight="bold")
        rows = int((p.y1 - p.y0) // g)
        for j in range(rows + (1 if (p.y1 - p.y0) % g else 0)):
            Y = p.Y(p.y0 + (j + 0.5) * g)
            p.text(p.ox - 7.0, Y + 0.8, f"{j + 1:02d}", 2.4, "end", fill=MID, weight="bold")
            p.text(p.ox + p.w + 7.0, Y + 0.8, f"{j + 1:02d}", 2.4, "start", fill=MID, weight="bold")

    p.add('</g>')

    # fine-grid letters in the margin (plates B, E1, F1, G1)
    if s.get("fine"):
        gx = math.ceil(p.x0 / 100.0) * 100
        while gx <= p.x1:
            X = p.X(gx)
            p.text(X + 0.6, p.oy - 8.2, FINE_COLS[int(gx // 100)], 2.2, "middle", fill=MID,
                   weight="bold")
            p.text(X + 0.6, p.oy + p.h + 9.8, FINE_COLS[int(gx // 100)], 2.2, "middle",
                   fill=MID, weight="bold")
            gx += 100

    # cliff ticks: a frame's own hatching down the west neatline
    if s["fr_name"] == CLIFF_TICKS and not s["gm"]:
        y = p.oy
        while y < p.oy + p.h:
            p.line(p.ox, y, p.ox + 3.2, y - 2.2, MID, 0.3)
            y += 4.0

    # latitude ruler: lat = lat0 + y/111.2 for every frame
    if s.get("lat"):
        lat0 = s.get("lat0", 0.0)
        lat_a = lat0 + p.y0 / 111.2
        lat_b = lat0 + p.y1 / 111.2
        step = 20 if p.key == WORLD_PLATE else 2
        L = math.ceil(min(lat_a, lat_b))
        while L <= max(lat_a, lat_b):
            Y = p.Y((L - lat0) * 111.2)
            if p.oy < Y < p.oy + p.h:
                p.line(p.ox - 14.6, Y, p.ox - 13.4, Y, MID, 0.3)
                if L % step == 0:
                    p.text(p.ox - 15.2, Y + 0.8, f"{abs(L)}°{'N' if L >= 0 else 'S'}", 1.9,
                           "end", fill=MID)
            L += 1

    # frame note: the world's own italic line at the foot of the frame
    note = FRAME_NOTES.get(s["fr_name"], "")
    if note and p.key != WORLD_PLATE:
        p.text(p.ox + 2.0, p.oy + p.h - 2.6, note, 2.0, "start", fill=FAINT, style="italic")

    # title block
    ty = p.oy - 19.0
    p.text(p.ox, ty, WORLD_TITLE.upper(), 6.2, "start", fill=INK, weight="bold", spacing=1.4)
    p.text(p.ox, ty + 5.2, f"{s['title']} — {s['subtitle']}", 3.4, "start", fill=INK)
    p.text(p.ox + p.w, ty, f"scale 1:{s['scale']:,}", 2.4, "end", fill=MID)
    p.text(p.ox + p.w, ty + 3.8,
           f"{p.k:g} km per mm · grid {s['grid']} km · frame x {p.x0:,} to {p.x1:,}, y {p.y0:,} to {p.y1:,}",
           1.9, "end", fill=MID)
    # Derived, so the credit cannot go stale if the script moves (it did, at T4).
    credit = "skeleton, not a finished map · draft 1 · " + os.path.relpath(
        os.path.abspath(__file__), ROOT)
    p.text(p.ox + p.w, ty + 7.0, credit,
           1.9, "end", fill=FAINT)

    # scale bar
    bar_km = s.get("bar_km", 500)
    seg = bar_km / 5.0
    bx, by = p.ox + 2, p.oy + p.h + 15.0
    for i in range(5):
        x = bx + i * seg / p.k
        p.add(f'<rect x="{x:.2f}" y="{by:.2f}" width="{seg / p.k:.2f}" height="1.9" '
              f'fill="{"#ffffff" if i % 2 else INK}" stroke="{INK}" stroke-width="0.2"/>')
    p.text(bx, by - 1.2, "0", 1.8, "middle", fill=MID)
    p.text(bx + 5 * seg / p.k, by - 1.2, f"{bar_km:g} km", 1.8, "middle", fill=MID)
    for i in range(1, 5):
        p.text(bx + i * seg / p.k, by + 5.2, f"{i * seg:g}", 1.5, "middle", fill=FAINT)

    # north arrow
    nx, ny = p.ox + p.w - 6, p.oy + p.h + 15.0
    p.add(f'<polygon points="{nx:.2f},{ny - 5:.2f} {nx + 1.8:.2f},{ny + 3:.2f} '
          f'{nx:.2f},{ny + 1.2:.2f} {nx - 1.8:.2f},{ny + 3:.2f}" fill="{INK}"/>')
    p.text(nx, ny - 4.6, "N", 2.6, "middle", fill=INK, weight="bold")


def legend(p, entries):
    """entries: list of (kind, text), fitted into the space under the frame."""
    top = p.oy + p.h + 22.0
    avail = p.ph - top - 3.0
    row_h = 4.7
    rows_fit = max(1, int(avail // row_h))
    cols = int(math.ceil(len(entries) / rows_fit))
    col_w = 88.0
    if cols * col_w > p.w:
        col_w = p.w / cols
    for i, (kind, label) in enumerate(entries):
        col, row = divmod(i, rows_fit)
        cx = p.ox + 1.5 + col * col_w
        cy = top + row * row_h
        old = (p.X, p.Y, p.k)
        p.X = lambda x, cx=cx + 2.6: cx
        p.Y = lambda y, cy=cy: cy
        p.k = 1
        symbol(p, kind, 0, 0, "canon")
        p.X, p.Y, p.k = old
        p.text(cx + 6.2, cy + 0.8, label, 1.95, "start", fill=INK)


def draw(p):
    s = p.s
    p.add(f'<?xml version="1.0" encoding="UTF-8"?>\n')
    p.add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{p.pw}mm" height="{p.ph}mm" '
          f'viewBox="0 0 {p.pw} {p.ph}" version="1.1">\n')
    p.add('<style>text{font-family:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif;}'
          '</style>\n')
    if not p.gm:
        p.add(f'<rect x="0" y="0" width="{p.pw}" height="{p.ph}" fill="#ffffff"/>')

    p.add(f'<defs><clipPath id="frame{p.key}"><rect x="{p.ox:.2f}" y="{p.oy:.2f}" '
          f'width="{p.w:.2f}" height="{p.h:.2f}"/></clipPath></defs>')
    p.add(f'<g clip-path="url(#frame{p.key})">')

    # zones: fills and outlines first, so no label is buried by a later fill
    for plates, name, style, geom, lab in ZONES:
        if p.key not in plates:
            continue
        st = ZONE_STYLE[style]
        if style == "sea":
            pts = geom[1]
            p.polyline(pts, fill=st["fill"], stroke="none", close=True)
            continue
        if geom[0] == "circle":
            _, cx, cy, r = geom
            if st["fill"] and p.tint:
                p.circle(p.X(cx), p.Y(cy), r / p.k, fill=st["fill"], stroke="none")
            p.circle(p.X(cx), p.Y(cy), r / p.k, stroke=st["stroke"], w=st["w"],
                     dash=st["dash"])
            continue
        if geom[0] == "rect":
            _, x0, y0, x1, y1 = geom
            if st["fill"] and p.tint:
                p.rect(x0, y0, x1, y1, fill=st["fill"], stroke="none")
            p.rect(x0, y0, x1, y1, st["stroke"], st["w"], st["dash"])
        else:
            pts = geom[1]
            if st["fill"] and p.tint:
                p.polyline(pts, fill=st["fill"], stroke="none", close=True)
            p.polyline(pts, st["stroke"], st["w"], st["dash"], close=True)

    # zone labels
    for plates, name, style, geom, lab in ZONES:
        if p.key not in plates or not lab:
            continue
        lx, ly, rot = lab
        if not (p.y0 - 60 <= ly <= p.y1 + 60):
            continue
        label = name.upper() if style not in ("warm", "lee", "label") else name
        p.kmtext(lx, ly, label, size=3.6, anchor="middle", rot=rot, fill=MID, spacing=0.6)

    # ridge ticks: a crest's slanting tick marks (a decoration the data cannot express)
    if RIDGE_TICKS and s["fr_name"] == RIDGE_TICKS.get("frame"):
        crest = atlas_yaml.points(RIDGE_TICKS.get("points", ""))
        for i in range(len(crest) - 1):
            (x1, y1), (x2, y2) = crest[i], crest[i + 1]
            L = math.hypot(x2 - x1, y2 - y1)
            n = max(1, int(L / 110))
            for j in range(n):
                t = (j + 0.5) / n
                x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
                p.line(p.X(x), p.Y(y), p.X(x) - 1.0, p.Y(y) - 1.8, FAINT, 0.28)
                p.line(p.X(x), p.Y(y), p.X(x) + 1.0, p.Y(y) - 1.8, FAINT, 0.28)

    # lines
    for plates, name, style, pts, lab, lpos, lrot in LINES:
        if p.key not in plates:
            continue
        st = LINE_STYLE[style]
        if style in ("river", "road", "track", "ley", "leyfare", "deatroad"):
            p.curve(pts, st["stroke"], st["w"], st.get("dash"))
        else:
            p.polyline(pts, st["stroke"], st["w"], st.get("dash"))
        if lab and lpos:
            p.kmtext(lpos[0], lpos[1], lab, size=2.1, anchor="middle", rot=lrot, fill=MID, style="italic")

    # points
    for plates, name, kind, x, y, status, ldx, ldy, anchor, rot in POINTS:
        if p.key not in plates:
            continue
        if not (p.x0 - 50 <= x <= p.x1 + 50 and p.y0 - 50 <= y <= p.y1 + 50):
            continue
        if p.gm:
            continue
        symbol(p, kind, x, y, status)
        minor = kind in ("holy", "gate", "well", "ruin3", "village", "sentinel", "wrecks",
                         "knot", "monument")
        if name and not (p.sparse and minor):
            size = 3.0 if kind in ("city", "citysealed") else (2.4 if kind in ("town", "hold") else 2.1)
            col = WATER if kind == "pool" else (MID if status == "proposed" else INK)
            weight = "bold" if kind in ("city", "citysealed") else "normal"
            spacing = 0.5 if kind in ("city", "citysealed") else 0
            shown = name.upper() if kind in ("city", "citysealed") else name
            shown = f"{shown} · {fine_ref(x, y)}" if s.get("fine") else shown
            p.text(p.X(x) + ldx, p.Y(y) + ldy, shown, size, anchor, rot=rot, fill=col,
                   weight=weight, spacing=spacing)

    # the world plate: the landmass boxes, the equator and the tropics, the sea lane
    draw_world_plate(p)

    # GM registration underlay: player-visible anchors in pale grey
    if p.gm:
        ghost = "#cfc8bb"
        for plates, name, kind, x, y, status, ldx, ldy, anchor, rot in POINTS:
            if p.key not in plates or kind not in ("city", "citysealed", "town"):
                continue
            if not (p.x0 <= x <= p.x1 and p.y0 <= y <= p.y1):
                continue
            p.circle(p.X(x), p.Y(y), 1.9, ghost, 0.3)
            if name:
                p.text(p.X(x) + ldx, p.Y(y) + ldy, name.split(" · ")[0], 2.6, anchor,
                       fill=ghost, weight="bold")
        for plates, name, style, pts, lab, lpos, lrot in LINES:
            if p.key not in plates or style != "river":
                continue
            p.curve(pts, ghost, 0.5)

    # GM overlay
    if p.gm:
        for plates, name, x, y, kind, note in GM_POINTS:
            if p.key not in plates:
                continue
            if not (p.x0 <= x <= p.x1 and p.y0 <= y <= p.y1):
                continue
            symbol(p, kind, x, y, "canon", gm=True)
            if name:
                lab = name if not note else f"{name} — {note}"
                nudge = {"well": (-4.4, 3.2, "end"), "seed": (4.4, -2.6, "start")}.get(
                    kind, (4.2, -1.0, "start"))
                p.text(p.X(x) + nudge[0], p.Y(y) + nudge[1], lab, 2.0, nudge[2], fill=SECRET)
        p.text(p.ox + 2, p.oy + p.h - 6.0,
               "GM ONLY. Trace from this sheet; do not show it. Red = truth, not player knowledge.",
               2.2, "start", fill=SECRET, style="italic")

    furniture(p)

    if WORLD_PLATE and p.key == WORLD_PLATE:
        y = p.oy + p.h + 22.0
        for note in WORLD_NOTES:
            p.text(p.ox, y, note, 2.0, "start", fill=MID, style="italic")
            y += 4.0
        p.add("</svg>\n")
        return "".join(p.out)
    if not p.gm:
        legend(p, LEGEND)
    else:
        legend(p, GM_LEGEND)
        p.text(p.ox, p.oy + p.h + 21.0, "dark red = GM truth; print on tracing paper and lay it over the plate",
               2.0, "start", fill=SECRET, style="italic")

    p.add("</svg>\n")
    return "".join(p.out)


def text_at(p, item):
    """One world-supplied text label: `at` in km, with the rest optional."""
    at = item.get("at") or [0, 0]
    p.kmtext(at[0], at[1], item.get("text", ""),
             size=item.get("size", 2.0),
             anchor=item.get("anchor", "start"),
             rot=item.get("rot", 0),
             fill=FILLS.get(item.get("fill"), INK),
             style="italic" if item.get("italic") else "normal")


def draw_world_plate(p):
    """What only the world plate draws: its landmass boxes, its equator, its sea lane."""
    if not WORLD_PLATE or p.key != WORLD_PLATE:
        return
    for name, x0, y0, x1, y1, rot in WORLD_BOXES:
        p.rect(x0, y0, x1, y1, fill="#f0ece3", stroke=INK, w=0.4)
        p.kmtext((x0 + x1) / 2, (y0 + y1) / 2 + 260, name, size=3.6, anchor="middle",
                 fill=INK, spacing=0.6)
    # equator and tropics
    p.line(p.ox, p.Y(0), p.ox + p.w, p.Y(0), MID, 0.4, dash="3 2")
    p.text(p.ox + 2.5, p.Y(0) - 1.4, "equator", 2.0, "start", fill=MID, style="italic")
    for lat, lab in ((23.4, "23.4°N"), (-23.4, "23.4°S"), (66.5, "66.5°N"), (-66.5, "66.5°S")):
        Y = p.Y(lat * 111.2)
        p.line(p.ox, Y, p.ox + p.w, Y, GRID, 0.3, dash="1 2")
        p.text(p.ox + p.w - 2.0, Y - 1.2, lab, 1.8, "end", fill=FAINT, style="italic")
    lane = atlas_yaml.points(SEA_LANE.get("points", ""))
    if lane:
        p.polyline(lane, MID, 0.5, dash="4 2")
    if SEA_LANE.get("label") and SEA_LANE.get("label_at"):
        lx, ly = SEA_LANE["label_at"]
        p.text(p.X(lx), p.Y(ly) - 2.0, SEA_LANE["label"], 2.0, "middle", fill=MID, style="italic")
    for item in WORLD_LABELS:
        text_at(p, item)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render the atlas SVG sheets from maps/atlas-features.yaml")
    ap.add_argument("--check", action="store_true", help="validate only, write nothing")
    ap.add_argument("--out", default=OUT, help="output directory")
    args = ap.parse_args(argv)

    for w in WARNINGS:
        print(f"WARN: {w}")
    for pr in PROBLEMS:
        print(f"PROBLEM: {pr}")
    if PROBLEMS:
        return 1
    if args.check:
        print(f"{len(PLATES)} plate(s), {len(ZONES)} zone(s), {len(LINES)} line(s), "
              f"{len(POINTS)} point(s), {len(WARNINGS)} warning(s)")
        return 0
    os.makedirs(args.out, exist_ok=True)
    for key, spec in PLATES.items():
        p = Plate(key, spec)
        svg = draw(p)
        path = os.path.join(args.out, spec["file"])
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print(f"wrote {os.path.relpath(path)}  {spec['paper'][0]}x{spec['paper'][1]} mm")
    return 0


if __name__ == "__main__":
    sys.exit(main())
