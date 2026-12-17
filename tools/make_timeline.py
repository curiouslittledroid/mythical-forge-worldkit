#!/usr/bin/env python3
"""Build the timeline datasets from the codex.


    python3 tools/make_timeline.py            # build both datasets into build/timeline/
    python3 tools/make_timeline.py --check    # validate only; exit 1 on any problem
    python3 tools/make_timeline.py --list     # print parsed events (id, date, title)

The authority chain:

    the eras note the config names  ->  this parser
    + author-docs/timeline-supplement.yaml (authored metadata only; the kit ships a skeleton)
    ->  timeline-open.json (player) and timeline-full.json (author)

Dates are parsed from the notes, never restated in the supplement. The supplement carries the
world's lanes (each an id, a label and a colour), its disclosure overrides, player_text, era bands,
its T0 epoch and any extra events.
Generated files are never hand-edited. Stdlib only; imports the kit's lint/disclosure/yaml_subset.

Date grammar (the forms timeline.md already uses):
    T0                          an exact point at the world's year zero
    ~T0 - 6,300                 circa point (Unicode minus and commas accepted)
    T0 - 45 to T0 - 25          span
    T0 - 5,100 to - 4,600       span, short second bound
    T0 + 700 onward             open-ended span
    At T0: ...                  bullet prefix, "At " stripped
    ..., unresolved             trailing qualifier, kept as a flag
    T0 + 900, day 194           sub-year point (day-of-year per calendar.md); schema-ready,
                                no v1 event uses it yet
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # tools
ROOT = HERE.parent                              # the vault root
sys.path.insert(0, str(HERE))

import disclosure                               # noqa: E402
import kit_config                               # noqa: E402
import lint                                     # noqa: E402
import yaml_subset                              # noqa: E402

SUPPLEMENT = ROOT / "author-docs" / "timeline-supplement.yaml"   # this world's authored metadata
SKELETON = {"schema": 1, "lanes": [], "eras": [], "events": [], "extras": [],
            "author_only_lanes": [], "present_t0_offset": 0}
OUT_DIR = ROOT / "build" / "timeline"

LANES: list = []                # the supplement's `lanes:` -- a world names its own
AUTHOR_ONLY_LANES: list = []    # the supplement's `author_only_lanes:` -- earned by default
CONCORD_T0 = 0                  # the supplement's `present_t0` minus the calendar's year

MINUS = "\u2212"


# --- Date grammar ---------------------------------------------------------------------

ATOM = r"~?\s*T0(?:\s*[+-]\s*\d+)?(?:\s*,\s*day\s*\d+)?"
SHORT = r"~?\s*[+-]\s*\d+(?:\s*,\s*day\s*\d+)?"


def _normalise(text: str) -> str:
    s = text.replace(MINUS, "-").replace("\u2013", "-")
    s = re.sub(r"(?<=\d),(?=\d)", "", s)          # thousands commas
    s = re.sub(r"\([^)]*\)", "", s)               # parenthetical asides: (~6,000 years ago)
    s = re.sub(r"^\s*At\s+", "", s, flags=re.I)
    return s.strip()


def _atom(text: str) -> dict:
    s = text.strip().lstrip("~").strip()
    m = re.fullmatch(r"T0\s*(?:([+-])\s*(\d+))?\s*(?:,\s*day\s*(\d+))?", s)
    if not m:                                   # short bound: - 4,600 / +150, day 3
        m = re.fullmatch(r"([+-])\s*(\d+)\s*(?:,\s*day\s*(\d+))?", s)
    if not m:
        raise ValueError(f"not a date atom: {text!r}")
    year = int(m.group(2)) if m.group(2) else 0
    if m.group(1) == "-":
        year = -year
    day = int(m.group(3)) if m.group(3) else None
    if day is not None and not 0 <= day <= 364:
        raise ValueError(f"day-of-year out of range: {day}")
    return {"year": year, "day": day}


def parse_date(text: str) -> dict:
    """Parse one date expression into {kind, start, end, precision, unresolved}."""
    s = _normalise(text)
    unresolved = False
    if re.search(r",?\s*unresolved\s*$", s):
        unresolved = True
        s = re.sub(r",?\s*unresolved\s*$", "", s).strip()
    circa = s.startswith("~")
    s = s.lstrip("~").strip()
    precision = "circa" if circa else "exact"

    m = re.fullmatch(rf"({ATOM})\s+to\s+({ATOM}|{SHORT})", s)
    if m:
        start, end = _atom(m.group(1)), _atom(m.group(2))
        circa = circa or "~" in m.group(1) or "~" in m.group(2)
        precision = "circa" if circa else "exact"
        if end["year"] < start["year"]:
            raise ValueError(f"span ends before it starts: {text!r}")
        return {"kind": "span", "start": start, "end": end,
                "precision": precision, "unresolved": unresolved}
    m = re.fullmatch(rf"({ATOM})\s+onward", s)
    if m:
        return {"kind": "onward", "start": _atom(m.group(1)), "end": None,
                "precision": precision, "unresolved": unresolved}
    m = re.fullmatch(ATOM, s)
    if m:
        return {"kind": "point", "start": _atom(s), "end": None,
                "precision": precision, "unresolved": unresolved}
    raise ValueError(f"unparseable date: {text!r}")


def date_label(d: dict) -> str:
    """A compact human label, for --list and reports."""
    def atom(a):
        s = "T0" if a["year"] == 0 else f"T0 {'+' if a['year'] > 0 else MINUS} {abs(a['year']):,}"
        if a["day"] is not None:
            s += f", day {a['day']}"
        return s
    pre = "~" if d["precision"] == "circa" else ""
    if d["kind"] == "point":
        return pre + atom(d["start"])
    if d["kind"] == "onward":
        return pre + atom(d["start"]) + " onward"
    return f"{pre}{atom(d['start'])} to {atom(d['end'])}"


# --- Text helpers ---------------------------------------------------------------------

WIKILINK = re.compile(r"\[\[([^\]|]+)(?:\\?\|([^\]]+))?\]\]")


def link_targets(text: str) -> list[str]:
    return [m.group(1).strip() for m in WIKILINK.finditer(text)]


def flatten(text: str) -> str:
    """Wikilinks to display text; emphasis markers gone. Plain prose for the viewer."""
    def sub(m):
        if m.group(2):
            return m.group(2).strip()
        return m.group(1).strip().replace("-", " ")
    s = WIKILINK.sub(sub, text)
    s = s.replace("**", "").replace("*", "")
    return re.sub(r"\s+", " ", s).strip()


def slug(text: str) -> str:
    s = re.sub(r"\s*\([^)]*\)\s*$", "", text)     # trailing parentheticals don't make ids
    s = flatten(s).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def split_row(line: str) -> list[str]:
    cells = re.split(r"(?<!\\)\|", line.strip())
    return [c.replace("\\|", "|").strip() for c in cells[1:-1]]


# --- Note parsing ---------------------------------------------------------------------

def make_note(path: Path) -> lint.Note:
    text = path.read_text(encoding="utf-8")
    fm, raw, start = lint.parse_frontmatter(text)
    n = lint.Note(path=path, rel=path.relative_to(ROOT).as_posix(), text=text,
                  fm=fm, fm_raw=raw, body_start=start, has_fm=bool(fm))
    n.blocks = list(lint.fenced_blocks(text.split("\n")))
    return n


def section_spans(note: lint.Note):
    """[(first_line, last_line, heading, class)] — disclosure imported, never re-derived."""
    spans = []
    for heading, start, lines in disclosure.sections(note):
        _, cls = disclosure.classify(note, heading, lines)
        spans.append((start, start + len(lines), heading, cls))
    return spans


def section_at(spans, lineno: int):
    for start, end, heading, cls in spans:
        if start <= lineno < end:
            return heading, cls
    return "Summary", "earned"


def tables(lines: list[str]):
    """Yield (header_cells, rows, first_line_number) for each markdown table."""
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("|"):
            block = []
            start = i
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                block.append(lines[i])
                i += 1
            if len(block) >= 2 and re.fullmatch(r"[\s|:-]+", block[1]):
                yield split_row(block[0]), [split_row(b) for b in block[2:]], start + 1
        else:
            i += 1


BULLET = re.compile(r"^-\s+\*\*(.+?)\*\*(.*)$")


def parse_timeline(note: lint.Note, problems: list, conflicts: list):
    """Anchors/conflicts tables and dated bullets -> event dicts."""
    events = {}
    lines = note.text.split("\n")
    spans = section_spans(note)

    def add(ev):
        old = events.get(ev["id"])
        if old is None:
            events[ev["id"]] = ev
            return
        if old["disclosure"] != ev["disclosure"]:
            problems.append(f"disclosure conflict for '{ev['id']}': "
                            f"{old['disclosure']} vs {ev['disclosure']} — "
                            f"one id cannot carry two audiences; rename or move one")
            return
        if date_key(old, precision=False) == date_key(ev, precision=False):
            # Same bounds, different ~ marking: merge, circa wins.
            if ev["date"]["precision"] == "circa":
                old["date"]["precision"] = "circa"
        elif date_key(old) != date_key(ev):
            old.setdefault("variants", {})[old["src_kind"]] = old["date"]
            old["variants"][ev["src_kind"]] = ev["date"]
            conflicts.append((ev["id"],
                              f"date conflict for '{ev['id']}': "
                              f"{date_label(old['date'])} ({old['src_kind']}) vs "
                              f"{date_label(ev['date'])} ({ev['src_kind']}); "
                              f"resolve with date_source in the supplement"))
        # Merge: keep the richer prose, union the links and sources.
        if len(ev.get("text", "")) > len(old.get("text", "")):
            old["text"] = ev["text"]
            old["raw"] = ev.get("raw", "")
        old["links"] = sorted(set(old["links"]) | set(ev["links"]))
        old["sources"].extend(ev["sources"])

    for header, rows, tline in tables(lines):
        if "Relative to T0" not in header:
            continue
        di = header.index("Relative to T0")
        for r, row in enumerate(rows):
            if len(row) <= di:
                continue
            heading, cls = section_at(spans, tline + r + 2)
            if cls == "-":
                continue
            title = flatten(row[0])
            try:
                d = parse_date(flatten(row[di]))
            except ValueError as e:
                problems.append(f"{note.rel}:{tline + r + 2}: {e}")
                continue
            add({"id": slug(title), "title": title, "date": d, "text": "",
                 "links": link_targets(row[0]), "disclosure": cls, "src_kind": "table",
                 "sources": [{"note": note.rel, "section": heading, "line": tline + r + 2}]})

    h3 = ""
    for i, ln in enumerate(lines[note.body_start:], note.body_start + 1):
        if ln.startswith("### "):
            h3 = ln[4:].strip()
        m = BULLET.match(ln)
        if not m:
            continue
        heading, cls = section_at(spans, i)
        if cls == "-":
            continue
        bold, rest = m.group(1), m.group(2)
        if ":" not in bold:
            continue
        datepart, titlepart = bold.split(":", 1)
        if not re.match(r"^\s*~?\s*(?:At\s+)?T0\b", datepart.replace(MINUS, "-")):
            continue                                # not a date-first bullet (prose, or a
                                                    # title-first sealed note); not an event
        try:
            d = parse_date(datepart)
        except ValueError as e:
            problems.append(f"{note.rel}:{i}: {e}")
            continue
        title = flatten(titlepart).rstrip(".,")
        rest = rest.lstrip(".; ").strip()
        rest = re.sub(r"^[\u2014\u2013-]\s*", "", rest)
        text = f"{title}. {flatten(rest)}" if rest else title
        raw = f"{titlepart.rstrip('.,')}. {rest}" if rest else titlepart.rstrip(".,")
        add({"id": slug(title), "title": title, "date": d, "text": text, "raw": raw,
             "links": link_targets(bold + rest), "disclosure": cls, "group": h3,
             "src_kind": "bullet",
             "sources": [{"note": note.rel, "section": heading, "line": i}]})
    return events


def date_key(ev: dict, precision: bool = True):
    d = ev["date"]
    key = (d["kind"], d["start"]["year"], d["start"]["day"],
           d["end"]["year"] if d["end"] else None,
           d["end"]["day"] if d["end"] else None)
    return key + (d["precision"],) if precision else key


# --- Supplement -----------------------------------------------------------------------

def load_supplement(problems: list, warnings: list) -> dict:
    """The world's authored metadata. A missing or thin file is a WARNING, never a failure:
    the kit ships a skeleton, and a world that has not filled it in still builds."""
    rel = SUPPLEMENT.relative_to(ROOT).as_posix()
    if not SUPPLEMENT.exists():
        warnings.append(f"no {rel}: the timeline carries no lanes, era bands, extras or epoch -- "
                        f"copy the kit's skeleton from `author-docs/timeline-supplement.yaml` "
                        f"in the template and fill it in")
        return dict(SKELETON)
    data = yaml_subset.load(str(SUPPLEMENT))
    if data.get("schema") != 1:
        problems.append(f"{rel}: schema must be 1")
    for key, why in (("lanes", "the chart's lane ids, labels and colours"),
                     ("eras", "the era bands and their display bounds")):
        if not data.get(key):
            warnings.append(f"{rel}: `{key}:` is empty -- fill in {why}")
    if "present_t0_offset" not in data:
        warnings.append(f"{rel}: `present_t0_offset:` is unset (the calendar's present year plus "
                        f"this offset is T0); 0 is a valid answer")
    return data


def era_for(year: int, eras: list) -> str | None:
    hit = None
    for band in eras:
        if band["start"] <= year and (band.get("end") is None or year < band["end"]):
            hit = band["id"]
    return hit


# --- Build ----------------------------------------------------------------------------

def build(problems: list, warnings: list | None = None):
    warnings = [] if warnings is None else warnings
    cfg = kit_config.load_optional(str(ROOT / "world.config.yaml"))
    if cfg is None:
        problems.append("no world.config.yaml: the timeline builder needs the world's config")
        return {}, {}
    global LANES, AUTHOR_ONLY_LANES, CONCORD_T0
    supp = load_supplement(problems, warnings)
    LANES, LANE_META = [], {}
    for lane in supp.get("lanes") or []:
        if isinstance(lane, str):
            lane = {"id": lane}
        lid = lane.get("id")
        if not lid:
            continue
        LANES.append(lid)
        LANE_META[lid] = {"label": lane.get("label", lid), "color": lane.get("color", "#6b6b6b")}
    AUTHOR_ONLY_LANES = list(supp.get("author_only_lanes") or [])
    conflicts: list = []

    eras_path = cfg.path_of("eras")
    timeline = make_note(eras_path)
    events = parse_timeline(timeline, problems, conflicts)

    # Extra events: authored in the supplement, dates through the same grammar.
    for x in supp.get("extras") or []:
        try:
            d = parse_date(x["date"])
        except (ValueError, KeyError) as e:
            problems.append(f"supplement extra '{x.get('id', '?')}': {e}")
            continue
        eid = x.get("id") or slug(x["title"])
        events[eid] = {"id": eid, "title": x["title"], "date": d,
                       "text": x.get("text", ""), "links": [],
                       "disclosure": x.get("disclosure", "open"),
                       "sources": [{"note": "author-docs/timeline-supplement.yaml",
                                    "section": "extras", "line": 0}]}

    # Era order is the timeline note's eras block; bounds are the supplement's (cited).
    era_order = []
    for kind, _, text in timeline.blocks:
        if kind == "eras":
            era_order = yaml_subset.load_text(text).get("order", [])
    eras = supp.get("eras") or []
    supp_ids = [b["id"] for b in eras]
    if era_order and supp_ids != era_order:
        problems.append(f"supplement eras {supp_ids} != the timeline's eras block {era_order}")

    # Apply the supplement: lanes, disclosure overrides, player_text, exclusions.
    by_id = {e["id"]: e for e in supp.get("events") or []}
    known = set(events)
    for eid in by_id:
        if eid not in known:
            problems.append(f"supplement event '{eid}' matches no parsed event (title drift?)")
    for eid, ev in events.items():
        s = by_id.get(eid, {})
        if s.get("exclude"):
            ev["excluded"] = True
        if s.get("date_source"):
            variants = ev.get("variants", {})
            if s["date_source"] in variants:
                ev["date"] = variants[s["date_source"]]
                conflicts = [(i, m) for i, m in conflicts if i != eid]
            else:
                problems.append(f"event '{eid}': date_source '{s['date_source']}' "
                                f"has no variant {sorted(variants)}")
        ev["lane"] = s.get("lane")
        if ev["lane"] not in LANES and ev["lane"] is not None:
            problems.append(f"event '{eid}': unknown lane {ev['lane']!r}")
        if ev["lane"] is None and not ev.get("excluded"):
            problems.append(f"event '{eid}': no lane in the supplement")
        cls = s.get("disclosure") or ev["disclosure"]
        if ev["lane"] in AUTHOR_ONLY_LANES and "disclosure" not in s and cls == "open":
            cls = "earned"                          # an author-only lane is earned by default
        ev["disclosure"] = cls
        if s.get("player_text"):
            ev["player_text"] = s["player_text"]
        if s.get("gm_text"):
            ev["gm_text"] = s["gm_text"]
        ev["era"] = era_for(ev["date"]["start"]["year"], eras)
        ev.setdefault("group", "")
        ev.setdefault("text", "")
    problems.extend(m for _, m in conflicts)

    # Present year: the calendar's chronology block (CY) over the Concord epoch.
    present_cy = None
    if cfg:
        cal_path = cfg.path_of("calendar")
        if cal_path:
            cal = make_note(cal_path)
            for kind, _, text in cal.blocks:
                if kind == "chronology":
                    present_cy = yaml_subset.load_text(text).get("present")
    CONCORD_T0 = supp.get("present_t0_offset", CONCORD_T0)
    present_t0 = (present_cy + CONCORD_T0) if present_cy is not None else 900

    # Which notes a player may link to: any open section, publishable kind.
    publishable = set()
    note_info = {}
    deferred = set(cfg.site.deferred_kinds) if cfg and cfg.site else set()
    for n in lint.load_notes():
        kind = lint.unquote(n.fm.get("kind", ""))
        title = lint.unquote(n.fm.get("title", "")) or n.path.stem
        note_info[n.path.stem.lower()] = {"title": title, "rel": n.rel, "kind": kind}
        if kind in deferred:
            continue
        if any(disclosure.classify(n, h, ls)[1] == "open"
               for h, _, ls in disclosure.sections(n)):
            publishable.add(n.path.stem.lower())
            publishable.add(n.rel[:-3].lower())

    def resolve_links(targets, player):
        out, seen = [], set()
        for t in targets:
            info = note_info.get(t.lower())
            if player:
                if not info or t.lower() not in publishable:
                    continue
                section = cfg.site.section_of_kind(info["kind"]) if cfg and cfg.site else None
                if not section:
                    continue
                href = f"/{section}/{t.lower()}/"
                if href not in seen:
                    seen.add(href)
                    out.append({"title": info["title"], "href": href})
            else:
                key = info["rel"] if info else t
                if key not in seen:
                    seen.add(key)
                    out.append({"title": info["title"] if info else t,
                                "path": info["rel"] if info else t})
        return out

    def record(ev, player):
        if player:
            if ev.get("player_text"):
                text = ev["player_text"]
            else:
                # Player prose drops author citations: parenthetical wikilink groups
                # and "See ..." sentences are pointers for the GM, not player copy.
                raw = ev.get("raw") or ev["text"]
                raw = re.sub(r"\s*\((?:\[\[[^\]]+\]\](?:,\s*)?)+\)", "", raw)
                raw = re.sub(r"(?:^|(?<=[.!?])\s*)See [^.]+\.", "", raw)
                text = flatten(raw)
        else:
            text = ev["text"]
        links = resolve_links(ev["links"], player)
        out = {"id": ev["id"], "title": ev["title"], "date": ev["date"],
               "date_label": date_label(ev["date"]), "era": ev["era"],
               "lane": ev["lane"], "group": ev.get("group", ""),
               "disclosure": ev["disclosure"], "text": text, "links": links,
               "sources": ev["sources"]}
        if not player and ev.get("gm_text"):
            out["gm_text"] = ev["gm_text"]
        if ev["date"].get("unresolved"):
            out["unresolved"] = True
        return out

    alive = [ev for ev in events.values() if not ev.get("excluded")]
    alive.sort(key=lambda e: (e["date"]["start"]["year"],
                              e["date"]["start"]["day"] or 0, e["title"]))
    meta = {"schema": 1, "generated_by": "tools/make_timeline.py",
            "t0_prefix": (cfg.site.t0_prefix if cfg and cfg.site else "T0"),
            "t0_epoch": (cfg.site.t0_epoch if cfg and cfg.site else ""),
            "present": {"t0": present_t0, "cy": present_cy},
            "eras": eras, "lanes": LANES, "lane_meta": LANE_META}
    # The author view marks the author-only lanes; the player dataset never names them.
    # A deep copy: `dict(v)` would share the lane_meta dicts, so the " (GM)" suffix
    # appended below would leak into the player dataset's lane_meta.
    full_meta = {k: (copy.deepcopy(v) if k == "lane_meta" else v) for k, v in meta.items()}
    for lid in AUTHOR_ONLY_LANES:
        if lid in full_meta["lane_meta"]:
            full_meta["lane_meta"][lid]["label"] += " (GM)"
    full = dict(full_meta, events=[record(ev, False) for ev in alive])
    open_events = [record(ev, True) for ev in alive if ev["disclosure"] == "open"]
    # The player lane list carries only lanes with open events: no empty GM lane,
    # no hint of withheld material (decision 7).
    open_lanes = [l for l in LANES if any(e["lane"] == l for e in open_events)]
    opened = dict(meta, lanes=open_lanes,
                  lane_meta={lid: meta["lane_meta"][lid] for lid in open_lanes},
                  events=open_events)
    return full, opened


def write_viewer(out: Path, full: dict, opened: dict):
    """Embed each dataset in the viewer template.

    The template is a fragment scoped under #tl-app. Two outputs per version:
      * a standalone HTML (data embedded, opens from file://) in the build dir;
      * the player fragment also goes to site/src/generated/timeline-viewer.html,
        which site/src/pages/timeline.astro imports raw at build time.
    """
    template = (HERE / "timeline_viewer.html").read_text(encoding="utf-8")
    wrap = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>{title}</title>\n<style>html,body{{margin:0;height:100%}}</style>\n'
            '</head>\n<body>\n{fragment}\n</body>\n</html>\n')
    world = (kit_config.load_optional(str(ROOT / "world.config.yaml")).title
             if (ROOT / "world.config.yaml").exists() else "Timeline")
    for mode, data, title in (("full", full, f"{world} — Timeline (author view)"),
                              ("open", opened, f"{world} — Timeline")):
        payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
        fragment = (template.replace("__DATA_JSON__", payload)
                            .replace("__MODE__", mode)
                            .replace("__WORLD__", world))
        (out / f"timeline-{mode}.html").write_text(
            wrap.format(title=title, fragment=fragment), encoding="utf-8")
        if mode == "open":
            gen = ROOT / "site" / "src" / "generated"
            gen.mkdir(parents=True, exist_ok=True)
            (gen / "timeline-viewer.html").write_text(fragment, encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="validate only, write nothing")
    ap.add_argument("--list", action="store_true", help="print parsed events")
    ap.add_argument("--out", default=str(OUT_DIR), help="output directory")
    args = ap.parse_args(argv)

    problems: list[str] = []
    warnings: list[str] = []
    full, opened = build(problems, warnings)
    for p in problems:
        print(f"PROBLEM: {p}")
    for w in warnings:
        print(f"WARN: {w}")
    if args.list:
        for ev in full["events"]:
            print(f"{ev['id']}\t{ev['date_label']}\t{ev['disclosure']}\t{ev['lane'] or '-'}\t{ev['title']}")
    if args.check:
        print(f"{len(full['events'])} events ({len(opened['events'])} open), "
              f"{len(problems)} problem(s), {len(warnings)} warning(s)")
        return 1 if problems else 0
    if problems:
        print("refusing to write with problems; fix them or run --list to see the parse")
        return 1
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "timeline-full.json").write_text(json.dumps(full, indent=1, ensure_ascii=False) + "\n",
                                            encoding="utf-8")
    (out / "timeline-open.json").write_text(json.dumps(opened, indent=1, ensure_ascii=False) + "\n",
                                            encoding="utf-8")
    write_viewer(out, full, opened)
    print(f"wrote {out / 'timeline-full.json'} ({len(full['events'])} events)")
    print(f"wrote {out / 'timeline-open.json'} ({len(opened['events'])} events)")
    print(f"wrote {out / 'timeline-full.html'} and {out / 'timeline-open.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())