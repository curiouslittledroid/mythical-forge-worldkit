#!/usr/bin/env python3
"""Build the plot-web graph from the codex.

    python3 tools/make_plotweb.py            # build every artefact
    python3 tools/make_plotweb.py --check    # validate only, write nothing; exit 1 on an ERROR
    python3 tools/make_plotweb.py --list     # print the parsed threads and couplings

The authority chain:

    world/plot-web/<thread>.md       the thread cards: frontmatter `interface:`, `## The state graph`
    world/flags.md                   the flag register
    world/**/ engine blocks          set_flag / flag_set, attributed by the `_thread:` directive
          |
          v  deterministic parser (this script)
    build/plotweb/plotweb.json       the dataset the viewer reads; never hand-edited
    build/plotweb/plotweb.html       the author viewer (one file, opens from file://)
    build/plotweb/plot-web.canvas    the whole web, as an Obsidian canvas
    build/plotweb/clusters/*.canvas  one canvas per cluster
    world/plot-web/interaction-grid.md   the compiled grid: who sets and reads each flag

Nothing here decides anything: every edge is read from a note. A coupling that exists only
because two threads share three actors is **provisional** and drawn dashed -- it is a prompt to
write the interface blocks, not a claim about the world.

Stdlib only; imports the kit's `lint` and `yaml_subset`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # tools
ROOT = HERE.parent                              # the vault root
sys.path.insert(0, str(HERE))

import lint          # noqa: E402
import yaml_subset   # noqa: E402

# The thread cards' folder is the world's: `vault.plot_web` in world.config.yaml, defaulting
# to `world/plot-web`. The interaction grid is generated into the same folder.
_cfg = lint.world_config()
PLOT_WEB = (_cfg.plot_web_dir if _cfg and _cfg.plot_web_dir else ROOT / "world" / "plot-web")
OUT_DIR = ROOT / "build" / "plotweb"
INTERACTION_GRID = PLOT_WEB / "interaction-grid.md"
VIEWER = HERE / "plotweb_viewer.html"

# The generated note is read back by `lint.load_notes`; it must never be parsed as a thread card.
GENERATED_NOTE = INTERACTION_GRID.relative_to(ROOT).as_posix()

# --- The world's own choices --------------------------------------------------------------

CLUSTER_FILE = ROOT / "author-docs" / "plotweb-clusters.yaml"
CLUSTERS: list = []       # (id, label, blurb), from the world file below
CLUSTER_OF: dict = {}     # thread id -> cluster id


def load_clusters(graph: Graph) -> None:
    """This world's clusters, from `author-docs/plotweb-clusters.yaml`. A missing or empty file
    is a WARN, never an error: the graph still draws, it just cannot group the threads."""
    global CLUSTERS, CLUSTER_OF
    rel = CLUSTER_FILE.relative_to(ROOT).as_posix()
    if not CLUSTER_FILE.exists():
        graph.issue("WARN", "PW013",
                    f"no {rel}: the chart cannot group the threads into clusters -- the kit "
                    f"ships a skeleton; copy it in and fill it in")
        return
    data = yaml_subset.load(str(CLUSTER_FILE))
    if data.get("schema") != 1:
        graph.issue("ERROR", "PW014", f"{rel}: schema must be 1")
    blocks = data.get("clusters") or []
    CLUSTERS = [(c["id"], c.get("label", c["id"]), c.get("blurb", "")) for c in blocks]
    CLUSTER_OF = {t: c["id"] for c in blocks for t in (c.get("threads") or [])}
    if not CLUSTERS:
        graph.issue("WARN", "PW015", f"{rel}: `clusters:` is empty -- fill in this world's clusters")


# Kinds that are an actor in a story, when the note lives in `world/`. Everything else a thread
# links to (`meta/`, `principles/`, a design note) is a citation, and is dropped from the graph.
ACTOR_KINDS = {"NPC", "FACTION", "PLACE", "SETTLEMENT", "REGION", "GOD", "RACE", "CREATURE",
               "ITEM", "HISTORY_EVENT", "FIGURE", "TOPIC"}
DESIGN_PREFIXES = ("meta/", "worldkit-docs/", "author-docs/", "principles/", "campaigns/",
                   "maps/", "tools/", "site/")

SECTIONS_THAT_ARE_NOT_ACTORS = {"engine", "author notes"}

# A provisional edge needs this many shared actors in a thread card before it is worth drawing,
# and a thread keeps at most PROVISIONAL_PER_THREAD of them (the strongest).
MIN_SHARED = 3
PROVISIONAL_PER_THREAD = 3

RESOLUTION_CLASSES = {"resolvable", "managed", "ratchet", "mixed"}

LINK_RE = re.compile(r"\[\[([^\[\]]+?)\]\]")
FLAG_SET_RE = re.compile(r"set_flag:\s*\{\s*flag:\s*([a-z][a-z0-9_]*)")
FLAG_READ_RE = re.compile(r"(?:flag_set|flag_count_gte):\s*\{\s*flag:\s*([a-z][a-z0-9_]*)")
FLAG_COUNT_RE = re.compile(r"flag_count_gte:\s*\{\s*flag:\s*([a-z][a-z0-9_]*)")
ID_IN_BACKTICKS_RE = re.compile(r"`([a-z][a-z0-9]*(?:_[a-z0-9]+)+)`")
EDGE_TEXT_RE = re.compile(r"\b([A-Z][A-Z_]{2,})\b")          # CONTROLS, GUARDS, OWES, ...
DIRECTIVE_RE = re.compile(r"^_thread:\s*([a-z0-9_-]+)\s*$", re.M)


class Graph:
    """Everything the parser found, plus the problems it found on the way."""

    def __init__(self):
        self.threads: list[dict] = []
        self.actors: dict[str, dict] = {}
        self.links: list[dict] = []
        self.edges: list[dict] = []
        self.issues: list[dict] = []
        self.flags: list[dict] = []
        self.flag_users: dict[str, dict] = {}

    def issue(self, level: str, code: str, message: str, where: str = ""):
        self.issues.append({"level": level, "code": code, "message": message, "where": where})


# --- Small readers ------------------------------------------------------------------------

def plain(cell: str) -> str:
    """A table cell as a person reads it: no emphasis, no trailing parenthetical."""
    s = cell.strip()
    s = s.replace("**", "").replace("*", "").replace("`", "")
    s = re.sub(r"\s*\([^)]*\)\s*$", "", s)
    return s.strip()


def split_flow(text: str) -> list[str]:
    """Split a flow mapping or list body on commas that are not inside brackets."""
    parts, depth, buf = [], 0, []
    for ch in text:
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def parse_flow_map(text: str) -> dict:
    """Parse the frontmatter's inline `interface: { class: managed, arms: [lin_armed] }` form.

    `yaml_subset` refuses flow mappings (world.config.yaml is written to avoid them), so the
    thread card's one-line interface arrives here as a string. A note that writes it as a block
    mapping instead arrives as a dict, and is passed through unchanged.
    """
    if isinstance(text, dict):
        return {k: (v if isinstance(v, list) else [v] if v not in (None, "") else [])
                for k, v in text.items()}
    if not isinstance(text, str):
        return {}
    s = text.strip()
    if s.startswith("{"):
        s = s[1:]
    if s.endswith("}"):
        s = s[:-1]
    out: dict = {}
    for part in split_flow(s):
        if ":" not in part:
            continue
        key, _, value = part.partition(":")
        key, value = key.strip(), value.strip()
        if value.startswith("[") and value.endswith("]"):
            out[key] = [v.strip().strip("'\"") for v in split_flow(value[1:-1])]
        else:
            out[key] = [value.strip("'\"")] if value else []
    return out


def scalar_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    if value in (None, ""):
        return []
    return [str(value)]


# --- Notes, links and sections ------------------------------------------------------------

def note_index(notes: list[lint.Note]) -> dict[str, lint.Note]:
    """Resolve a wikilink target to a note by filename stem, then by frontmatter alias."""
    by_key: dict[str, lint.Note] = {}
    for n in notes:
        by_key.setdefault(n.path.stem.lower(), n)
    for n in notes:
        for alias in scalar_list(n.fm.get("aliases")):
            by_key.setdefault(alias.strip().lower(), n)
    return by_key


def link_target(raw: str) -> str:
    """`[[target#heading|alias]]` -> `target`."""
    return raw.split("|")[0].split("#")[0].strip()


def section_links(note: lint.Note) -> list[tuple[str, str]]:
    """Yield (heading, target) for every wikilink in the note body, engine blocks excluded."""
    text = lint.strip_code(note.text, inline=False)
    heading, out = "Summary", []
    for i, line in enumerate(text.split("\n"), 1):
        if i <= note.body_start:
            continue
        if line.startswith("## "):
            heading = line[3:].strip()
            continue
        for raw in LINK_RE.findall(line):
            target = link_target(raw)
            if target:
                out.append((heading, target))
    return out


def section_lines(note: lint.Note, title: str) -> list[str]:
    """The lines under `## <title>`, up to the next H2 (empty when the heading is absent)."""
    text = lint.strip_code(note.text, inline=False).split("\n")
    out, inside = [], False
    for i, line in enumerate(text, 1):
        if i <= note.body_start:
            continue
        if line.startswith("## "):
            inside = line[3:].strip().lower() == title.lower()
            continue
        if inside:
            out.append(line)
    return out


def table_rows(lines: list[str]) -> list[list[str]]:
    """The data rows of the first markdown table in `lines` (header and separator dropped)."""
    rows, seen_table = [], False
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            if seen_table and not s:
                continue
            if seen_table:
                break
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            seen_table = True
            continue
        if not seen_table:
            continue                      # the header row
        rows.append(cells)
    return rows


# --- The thread card ----------------------------------------------------------------------

def _is_terminal(raw_state: str, exits: str) -> bool:
    if "terminal" in raw_state.lower():
        return True
    text = exits.strip()
    italic = text.startswith("*") and text.endswith("*") and not text.startswith("**")
    return italic and ("terminal" in text.lower() or "closes" in text.lower())


def parse_state_graph(note: lint.Note, thread: dict, graph: Graph):
    """Build the state graph from the card's `## The state graph` table.

    The table is a machine format as well as a readable one (agreed in the design interview):
    `State | Entered when (event) | What changes | Exits`. The state cell may carry
    `*(output)*`, `*(LOCKED ratchet)*` or `*(resolvable)*`; the entered cell names its source
    ids in backticks; the exits cell is a comma/`or` list of other state labels, or the word
    *terminal*.
    """
    rows = table_rows(section_lines(note, "The state graph"))
    if not rows:
        if note.fm.get("engine") in ("true", True):
            graph.issue("WARN", "PW010",
                        "no `## The state graph` table, so the thread cannot show a state graph",
                        thread["slug"])
        return
    states = []
    for i, cells in enumerate(rows):
        cells = cells + [""] * (4 - len(cells))
        raw_state, entered, changes, exits = cells[0], cells[1], cells[2], cells[3]
        label = plain(raw_state)
        # `Cornered *terminal*` marks the row without parentheses; the marker is not the name.
        label = re.sub(r"\s+(terminal|output|locked|ratchet|resolvable)\s*$", "", label,
                       flags=re.I)
        if not label:
            continue
        low = raw_state.lower()
        states.append({
            "sid": f"{thread['slug']}:{i}",
            "label": label,
            "flags": [f for f in ("output", "locked", "ratchet", "resolvable", "terminal")
                      if f in low],
            "entered": plain(entered),
            "sources": ID_IN_BACKTICKS_RE.findall(entered),
            "changes": plain(changes),
            "raw_exits": exits,
            # A row is terminal when its STATE cell says so (`*(terminal)*`, `*terminal*`), or
            # when its exits cell is one italic phrase describing the end (`*the thread closes*`,
            # `*terminal for this candidate*`). Merely naming "a terminal" among other exits is
            # an exit, not a claim that this row is one.
            "terminal": _is_terminal(raw_state, exits),
            "exits": [],
        })
    thread["states"] = states

    # Resolve the exits cell against the other rows' labels.
    by_label = {s["label"].lower(): s for s in states}
    by_code = {}
    for s in states:
        m = re.match(r"^(S\d+)\b", s["label"])
        if m:
            by_code.setdefault(m.group(1).lower(), s)
    edges = []
    prose = 0
    for s in states:
        # A terminal row's exits are commentary (`*the thread closes*`), not edges: the node
        # already says the thread stops, and a dashed box beside it says nothing new.
        if s["terminal"]:
            s["exits"] = ["the thread closes"]
            continue
        for part in re.split(r",|\bor\b", plain(s["raw_exits"])):
            part = part.strip(" .")
            if not part or "terminal" in part.lower():
                continue
            target = by_label.get(part.lower())
            if target is None:
                m = re.match(r"^(S\d+)\b", part)
                target = by_code.get(m.group(1).lower()) if m else None
            if target is None:
                matches = [t for lab, t in by_label.items()
                           if lab.startswith(part.lower()) or part.lower().startswith(lab)]
                # Unrolled cycles read `Hunted`, and the rows are `Hunted 1` / `Hunted 2`: the
                # first cycle is the target when the card names the family and not the cycle.
                numbered = [t for t in matches if t["label"].lower() == part.lower() + " 1"]
                target = numbered[0] if numbered else (matches[0] if len(matches) == 1 else None)
            if target is None:
                if re.match(r"^S\d+$", part):
                    graph.issue("WARN", "PW011",
                                f"state graph exit `{part}` names no state in the table",
                                thread["slug"])
                prose += 1
                edges.append({"from": s["sid"], "to": None, "external": part})
                continue
            if target is s:
                continue                  # a reprieve that returns to itself is drawn as a loop
            edges.append({"from": s["sid"], "to": target["sid"], "external": None})
            s["exits"].append(target["label"])
    thread["state_edges"] = edges
    thread["prose_exits"] = prose
    if prose:
        graph.issue("INFO", "PW013",
                    f"{prose} exit(s) in the state graph are prose, not state labels: the graph "
                    f"draws them as dashed boxes beside their state", thread["slug"])


def parse_thread(note: lint.Note, index: dict[str, lint.Note], graph: Graph) -> dict:
    iface = parse_flow_map(note.fm.get("interface", ""))
    thread = {
        "id": lint.unquote(note.fm.get("id", "")),
        "slug": note.path.stem,
        "rel": note.rel,
        "title": lint.unquote(note.fm.get("title", note.path.stem)),
        "cls": (iface.get("class") or [""])[0] or "",
        "status": lint.unquote(note.fm.get("status", "")),
        "engine": lint.unquote(str(note.fm.get("engine", ""))).lower() == "true",
        "era": lint.unquote(str(note.fm.get("era", ""))),
        "tags": scalar_list(note.fm.get("tags")),
        "label": (scalar_list(note.fm.get("thread")) or [""])[0],
        "cluster": CLUSTER_OF.get(lint.unquote(note.fm.get("id", "")), ""),
        "has_interface": bool(iface),
        "arms": iface.get("arms", []),
        "reads": iface.get("reads", []),
        "sets": iface.get("sets", []),
        "terminals": iface.get("terminals", []),
        "inputs_from": iface.get("inputs_from", []),
        "outputs_to": iface.get("outputs_to", []),
        "states": [],
        "state_edges": [],
        "actors": [],
    }
    if not thread["has_interface"]:
        graph.issue("WARN", "PW001",
                    "no `interface:` block, so this thread's couplings cannot be read",
                    thread["slug"])
    elif thread["cls"] not in RESOLUTION_CLASSES:
        graph.issue("WARN", "PW002",
                    f"interface class `{thread['cls']}` is not one of "
                    f"{sorted(RESOLUTION_CLASSES)}", thread["slug"])
    parse_state_graph(note, thread, graph)

    for heading, target in section_links(note):
        if heading.lower() in SECTIONS_THAT_ARE_NOT_ACTORS:
            continue
        other = index.get(target.lower())
        if other is None:
            continue                      # a broken link is `lint.py`'s business, not the graph's
        table = {"self": thread["slug"], "target": other.path.stem,
                 "kind": lint.unquote(other.fm.get("kind", "")), "section": heading}
        thread["actors"].append(table)
    return thread


# --- Edges --------------------------------------------------------------------------------

def coupling_flags(a: dict, b: dict) -> list[str]:
    """The flags thread `a` writes that thread `b` reads: the payload of a declared coupling."""
    return sorted(set(a["sets"]) & set(b["reads"]))


def build_edges(graph: Graph, by_id: dict[str, dict], by_slug: dict[str, dict]):
    edges: dict[tuple[str, str], dict] = {}

    def add(a: dict, b: dict, kind: str, declared_by: str = ""):
        key = (a["slug"], b["slug"])
        e = edges.get(key)
        if e is None:
            e = edges[key] = {"from": a["slug"], "to": b["slug"], "kind": kind,
                              "flags": coupling_flags(a, b), "declared_by": [], "weight": 0}
        if kind == "declared":
            e["kind"] = "declared"
        if declared_by and declared_by not in e["declared_by"]:
            e["declared_by"].append(declared_by)
        return e

    for t in graph.threads:
        for target_id in t["outputs_to"]:
            other = by_id.get(target_id)
            if other is None:
                graph.issue("WARN", "PW003",
                            f"`outputs_to` names {target_id}, which is no thread card", t["slug"])
                continue
            add(t, other, "declared", "outputs_to")
        for source_id in t["inputs_from"]:
            other = by_id.get(source_id)
            if other is None:
                graph.issue("WARN", "PW004",
                            f"`inputs_from` names {source_id}, which is no thread card", t["slug"])
                continue
            add(other, t, "declared", "inputs_from")

    # A declared coupling with no shared flag is a claim the flags do not support. Skip it when
    # the far end has no interface at all: PW001 already says so, and the flag is simply unknown.
    for e in edges.values():
        if e["kind"] == "declared" and not e["flags"]:
            a, b = by_slug[e["from"]], by_slug[e["to"]]
            if not (a["has_interface"] and b["has_interface"]):
                continue
            graph.issue("WARN", "PW005",
                        f"declared coupling {a['slug']} -> {b['slug']} shares no flag: "
                        f"nothing in `sets` is in the other's `reads`", a["slug"])

        # An output no thread reads, and an input no thread writes: the open end of the web.
    for t in graph.threads:
        for flag in t["sets"]:
            if not any(flag in o["reads"] for o in graph.threads if o is not t):
                graph.issue("INFO", "PW006",
                            f"output `{flag}` is read by no other thread's interface", t["slug"])
        for flag in t["reads"]:
            if not any(flag in o["sets"] for o in graph.threads if o is not t):
                graph.issue("INFO", "PW007",
                            f"input `{flag}` is written by no other thread's interface", t["slug"])

    # Provisional edges: two cards that share actors are probably one story. Drawn dashed, and
    # never over a declared coupling.
    declared = {frozenset(k) for k in edges}
    candidates = []
    for i, a in enumerate(graph.threads):
        for b in graph.threads[i + 1:]:
            if frozenset((a["slug"], b["slug"])) in declared:
                continue
            shared = sorted({x["target"] for x in a["actors"]} & {x["target"] for x in b["actors"]})
            if len(shared) >= MIN_SHARED:
                candidates.append((len(shared), a, b, shared))
    candidates.sort(key=lambda c: (-c[0], c[1]["slug"], c[2]["slug"]))
    taken: dict[str, int] = {}
    for weight, a, b, shared in candidates:
        if taken.get(a["slug"], 0) >= PROVISIONAL_PER_THREAD or \
                taken.get(b["slug"], 0) >= PROVISIONAL_PER_THREAD:
            continue
        taken[a["slug"]] = taken.get(a["slug"], 0) + 1
        taken[b["slug"]] = taken.get(b["slug"], 0) + 1
        edges[(a["slug"], b["slug"])] = {
            "from": a["slug"], "to": b["slug"], "kind": "provisional", "flags": [],
            "declared_by": [], "weight": weight, "shared": shared[:6]}

    # A link from one card to another is a mention, not a coupling: useful at the whole-web
    # scale, never a claim about flags.
    slugs = {t["slug"] for t in graph.threads}
    for t in graph.threads:
        for link in t.get("actors", []):
            if link["kind"] == "THREAD" and link["target"] in slugs \
                    and link["target"] != t["slug"]:
                key = (t["slug"], link["target"])
                if key not in edges and (link["target"], t["slug"]) not in edges:
                    edges[key] = {"from": t["slug"], "to": link["target"], "kind": "mention",
                                  "flags": [], "declared_by": [], "weight": 1}

    graph.edges = sorted(edges.values(), key=lambda e: (e["kind"], e["from"], e["to"]))


def infrastructure_rels() -> set[str]:
    """The codex notes that are machinery, not actors: the flag register above all.

    A thread's `## Links` cites `[[flags|World Flags]]` because an author needs it, not because the
    register is part of the story. The exporter has the same idea (`INFRASTRUCTURE_FILES`).
    """
    cfg = lint.world_config()
    out = set()
    if cfg is None:
        return out
    for key in ("flags", "calendar", "eras"):
        try:
            path = cfg.path_of(key)
        except (KeyError, AttributeError):
            path = None
        if path is not None:
            out.add(path.relative_to(cfg.root).as_posix())
    return out


def build_actors(graph: Graph, index: dict[str, lint.Note], threads: list[dict]):
    """Turn every thread's resolved links into actor nodes and thread -> actor links."""
    infra = infrastructure_rels()
    keep = set()
    for t in threads:
        for link in t["actors"]:
            note = index[link["target"]]
            if link["kind"] not in ACTOR_KINDS:
                continue
            if note.rel.startswith(DESIGN_PREFIXES) or note.rel in infra:
                continue
            keep.add(link["target"])
    for slug in sorted(keep):
        note = index[slug]
        graph.actors[slug] = {"slug": slug, "id": lint.unquote(note.fm.get("id", "")),
                              "title": lint.unquote(note.fm.get("title", slug)),
                              "kind": lint.unquote(note.fm.get("kind", "")), "rel": note.rel}
    for t in threads:
        seen: dict[str, list[str]] = {}
        for link in t["actors"]:
            if link["target"] in graph.actors and link["kind"] != "THREAD":
                seen.setdefault(link["target"], [])
                if link["section"] not in seen[link["target"]]:
                    seen[link["target"]].append(link["section"])
        for target, sections in sorted(seen.items()):
            graph.links.append({"thread": t["slug"], "actor": target, "sections": sections})


# --- Flags --------------------------------------------------------------------------------

def parse_flag_register(graph: Graph, notes: list[lint.Note]) -> list[dict]:
    """The declared effect-only flags, from the world's flags note (`vault.notes.flags`)."""
    cfg = lint.world_config()
    path = cfg.path_of("flags") if cfg else None
    if path is None:
        return []
    note = next((n for n in notes if n.path == path), None)
    if note is None:
        return []
    rows = table_rows(section_lines(note, "The world's flags") or
                      table_rows(section_lines(note, "Thread flags (Step 12a pilot)")))
    out = []
    for cells in rows:
        cells = cells + [""] * (3 - len(cells))
        name = plain(cells[0])
        if not name:
            continue
        out.append({"flag": name, "set_by": plain(cells[1]), "meaning": plain(cells[2])})
    return out


def attribute_engine_blocks(graph: Graph, notes: list[lint.Note], by_label: dict[str, dict]):
    """Every flag set or read inside an `engine` block, attributed to a thread where possible."""
    users: dict[str, dict] = {}

    def bucket(flag: str) -> dict:
        return users.setdefault(flag, {"sets": [], "reads": [], "counts": []})

    for n in notes:
        kind = lint.unquote(n.fm.get("kind", ""))
        if kind == "THREAD":
            thread = by_label.get(n.path.stem, {})
            slug = thread.get("slug", n.path.stem)
            owner = slug
        else:
            directive = DIRECTIVE_RE.search(n.text)
            owner = by_label[directive.group(1)]["slug"] if directive and \
                directive.group(1) in by_label else ""
        for info, _line, text in n.blocks:
            if info not in ("engine", "engine-example"):
                continue
            if owner:
                for flag in FLAG_SET_RE.findall(text):
                    if owner not in bucket(flag)["sets"]:
                        bucket(flag)["sets"].append(owner)
                for flag in FLAG_READ_RE.findall(text):
                    if owner not in bucket(flag)["reads"]:
                        bucket(flag)["reads"].append(owner)
                for flag in FLAG_COUNT_RE.findall(text):
                    if owner not in bucket(flag)["counts"]:
                        bucket(flag)["counts"].append(owner)
    graph.flag_users = users
    return users


# --- Building -----------------------------------------------------------------------------

def vault_notes() -> list[lint.Note]:
    return [n for n in lint.load_notes() if n.rel != GENERATED_NOTE]


def build(level: str = "all") -> Graph:
    graph = Graph()
    load_clusters(graph)
    notes = vault_notes()
    index = note_index(notes)
    cards = [n for n in notes
             if lint.unquote(n.fm.get("kind", "")) == "THREAD"
             and n.rel.startswith(PLOT_WEB.relative_to(ROOT).as_posix() + "/")]
    if not cards:
        graph.issue("ERROR", "PW000", "no THREAD notes found in world/plot-web/")
        return graph
    cards.sort(key=lambda n: n.rel)
    for note in cards:
        graph.threads.append(parse_thread(note, index, graph))

    by_id = {t["id"]: t for t in graph.threads}
    by_slug = {t["slug"]: t for t in graph.threads}

    build_edges(graph, by_id, by_slug)
    build_actors(graph, index, graph.threads)
    graph.flags = parse_flag_register(graph, notes)
    attribute_engine_blocks(graph, notes, {t["label"]: t for t in graph.threads if t["label"]})

    for t in graph.threads:
        if not t["cluster"]:
            graph.issue("WARN", "PW008",
                        "no cluster in `author-docs/plotweb-clusters.yaml`, so the graph cannot group it",
                        t["slug"])
        if not t["states"]:
            graph.issue("INFO", "PW009", "no state graph rows yet (Step 12)", t["slug"])
    for flag in graph.flags:
        used = graph.flag_users.get(flag["flag"], {})
        if not used.get("sets") and not used.get("reads"):
            graph.issue("INFO", "PW012",
                        f"flag `{flag['flag']}` is declared and no engine block sets or reads it",
                        "world/flags.md")
    return graph


def dataset(graph: Graph) -> dict:
    clusters = [{"id": cid, "label": label, "blurb": blurb,
                 "threads": [t["slug"] for t in graph.threads if t["cluster"] == cid]}
                for cid, label, blurb in CLUSTERS]
    unclustered = [t["slug"] for t in graph.threads if not t["cluster"]]
    if unclustered:
        clusters.append({"id": "", "label": "Unclustered", "blurb": "", "threads": unclustered})
    threads = []
    for t in graph.threads:
        threads.append({k: v for k, v in t.items() if k != "actors"})
    couplings = [e for e in graph.edges if e["kind"] in ("declared", "provisional")]
    return {
        "meta": {
            "schema": 1,
            "generated_by": "tools/make_plotweb.py",
            "vault_hash": vault_hash(),
            "counts": {
                "threads": len(threads),
                "declared_couplings": sum(1 for e in couplings if e["kind"] == "declared"),
                "provisional_couplings": sum(1 for e in couplings if e["kind"] == "provisional"),
                "mentions": sum(1 for e in graph.edges if e["kind"] == "mention"),
                "actors": len(graph.actors),
                "actor_links": len(graph.links),
                "states": sum(len(t["states"]) for t in threads),
                "errors": sum(1 for i in graph.issues if i["level"] == "ERROR"),
                "warnings": sum(1 for i in graph.issues if i["level"] == "WARN"),
            },
        },
        "clusters": clusters,
        "threads": threads,
        "edges": graph.edges,
        "actors": sorted(graph.actors.values(), key=lambda a: (a["kind"], a["title"])),
        "links": graph.links,
        "flags": graph.flags,
        "flag_users": graph.flag_users,
        "issues": graph.issues,
    }


def vault_hash() -> str:
    """A digest of the notes the graph is built from, so a change is visible without a timestamp."""
    h = hashlib.sha256()
    for note in sorted(PLOT_WEB.glob("*.md")):
        if note.name == INTERACTION_GRID.name:
            continue
        h.update(note.name.encode())
        h.update(note.read_bytes())
    return h.hexdigest()[:16]


# --- Writers ------------------------------------------------------------------------------

def write_viewer(out: Path, data: dict):
    template = VIEWER.read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    world = lint.world_config().title if lint.world_config() else "The Plot Web"
    html = (template.replace("__DATA_JSON__", payload)
                     .replace("__WORLD__", world))
    (out / "plotweb.html").write_text(html, encoding="utf-8")


def canvas_nodes(data: dict, slugs: list[str], columns: int) -> dict:
    """A deterministic grid: one row per cluster, threads left to right. No force simulation,
    so the file is stable between runs and a diff means the web changed."""
    by_slug = {t["slug"]: t for t in data["threads"]}
    nodes, edges = [], []
    rows: list[tuple[str, list[str]]] = []
    for cluster in data["clusters"]:
        keep = [s for s in cluster["threads"] if s in slugs]
        if keep:
            rows.append((cluster["label"], keep))
    present = {s for _label, keep in rows for s in keep}
    orphans = [s for s in slugs if s not in present]
    if orphans:
        rows.append(("Unclustered", orphans))

    x0, y0, w, h, gapx, gapy = 0, 0, 260, 130, 40, 90
    pos = {}
    for r, (label, keep) in enumerate(rows):
        y = y0 + r * (h + gapy)
        nodes.append({"id": f"group-{r}", "type": "text", "text": f"## {label}",
                      "x": x0, "y": y - 46, "width": 260, "height": 40, "color": "6"})
        for c, slug in enumerate(keep):
            x = x0 + c * (w + gapx)
            pos[slug] = (x, y)
            nodes.append({"id": slug, "type": "file", "file": by_slug[slug]["rel"],
                          "x": x, "y": y, "width": w, "height": h})
    for e in data["edges"]:
        if e["kind"] == "mention" or e["from"] not in pos or e["to"] not in pos:
            continue
        if e["from"] not in slugs and e["to"] not in slugs:
            continue
        declared = e["kind"] == "declared"
        label = (", ".join(e["flags"][:3]) or "coupling, no shared flag") if declared else \
            f"{e['weight']} shared actors"
        edges.append({"id": f"{e['from']}->{e['to']}", "fromNode": e["from"],
                      "toNode": e["to"], "fromSide": "right", "toSide": "left",
                      "label": label, "color": "5" if declared else "2"})
    return {"nodes": nodes, "edges": edges}


def write_canvases(out: Path, data: dict):
    out.mkdir(parents=True, exist_ok=True)
    every = [t["slug"] for t in data["threads"]]
    (out / "plot-web.canvas").write_text(
        json.dumps(canvas_nodes(data, every, 4), indent="\t", ensure_ascii=False) + "\n",
        encoding="utf-8")
    cdir = out / "clusters"
    cdir.mkdir(exist_ok=True)
    for cluster in data["clusters"]:
        keep = list(cluster["threads"])
        if not keep:
            continue
        # A cluster's canvas also carries the threads it couples with, so an edge has two ends.
        for e in data["edges"]:
            if e["kind"] == "mention":
                continue
            if e["from"] in keep and e["to"] not in keep:
                keep.append(e["to"])
            if e["to"] in keep and e["from"] not in keep:
                keep.append(e["from"])
        name = (cluster["id"] or "unclustered")
        (cdir / f"{name}.canvas").write_text(
            json.dumps(canvas_nodes(data, keep, 4), indent="\t", ensure_ascii=False) + "\n",
            encoding="utf-8")


def md_table(headers: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        cells = [(c or "").replace("|", "\\|") for c in row]
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def write_interaction_grid(graph: Graph, data: dict):
    """The compiled grid (Step 12's deliverable): who sets and what reads each flag."""
    by_slug = {t["slug"]: t for t in data["threads"]}
    counts = data["meta"]["counts"]
    lines = [
        "---",
        "id: topic_plot_interaction_grid",
        "kind: INDEX",
        "title: The Plot Web Interaction Grid",
        "name_status: working",
        "status: working",
        "engine: false",
        "tags: []",
        "---",
        "",
        "# The Plot Web Interaction Grid",
        "",
        f"**Purpose:** the compiled coupling grid of the plot web — who sets and reads every "
        f"flag — generated by `tools/make_plotweb.py` from the thread cards' `interface:` "
        f"blocks, their `## The state graph` tables and the engine blocks. "
        f"**Do not edit this file by hand**: edit the thread card and rebuild. "
        f"Design and commands: the kit's `worldkit-docs/plot-web.md`.",
        "",
        f"**At a glance:** {counts['threads']} threads · "
        f"{counts['declared_couplings']} declared couplings · "
        f"{counts['provisional_couplings']} provisional (shared actors) · "
        f"{counts['states']} states · {counts['actor_links']} actor links · "
        f"{counts['errors']} error(s), {counts['warnings']} warning(s).",
        "",
        "## The threads",
        "",
    ]
    rows = []
    for t in data["threads"]:
        # Terminals: the interface block's own list, else the states the card marks `terminal`.
        terminals = t["terminals"] or [s["label"] for s in t["states"] if s["terminal"]]
        rows.append([
            f"[[{t['slug']}|{t['title']}]]",
            t["cls"] or "—",
            f"`{', '.join(t['arms'])}`" if t["arms"] else "—",
            ", ".join(terminals) or "—",
            str(len(t["states"])),
            t["cluster"] or "—",
        ])
    lines.append(md_table(["Thread", "Class", "Armed by", "Terminals", "States", "Cluster"], rows))
    lines += ["", "## Declared couplings", ""]
    declared = [e for e in data["edges"] if e["kind"] == "declared"]
    if not declared:
        lines.append("*None yet: no two thread cards declare that one feeds the other. "
                     "Step 12 writes these.*")
    else:
        lines.append(md_table(
            ["From", "To", "Flags that cross", "Declared by"],
            [[f"[[{e['from']}]]", f"[[{e['to']}]]",
              ", ".join(f"`{f}`" for f in e["flags"]) or "— nothing",
              ", ".join(e["declared_by"])] for e in declared]))
    lines += ["", "## Provisional couplings", "",
              f"Two cards sharing at least {MIN_SHARED} actors are probably one story. These are "
              "**not** couplings: no flag crosses, so nothing joins them in play. They are prompts "
              "to write an interface block.", ""]
    provisional = [e for e in data["edges"] if e["kind"] == "provisional"]
    if not provisional:
        lines.append("*None.*")
    else:
        lines.append(md_table(
            ["Thread", "Thread", "Shared actors"],
            [[f"[[{e['from']}]]", f"[[{e['to']}]]",
              ", ".join(f"[[{s}]]" for s in e.get("shared", []))] for e in provisional]))
    lines += ["", "## The flags", "",
              "Where a flag is used twice, the sources are named: `interface` is the card's own "
              "`reads:` / `sets:` list, `block` an `engine` block that sets or tests it.", ""]

    def entry(store: dict, flag: str) -> dict:
        return store.setdefault(flag, {"sets": {}, "reads": {}})

    def cite(users: dict, flag: str, side: str, slug: str, source: str):
        entry(users, flag)[side].setdefault(slug, set()).add(source)

    by_flag: dict[str, dict] = {}
    for t in graph.threads:
        for f in t["sets"]:
            cite(by_flag, f, "sets", t["slug"], "interface")
        for f in t["reads"]:
            cite(by_flag, f, "reads", t["slug"], "interface")
    for flag, users in graph.flag_users.items():
        for slug in users["sets"]:
            cite(by_flag, flag, "sets", slug, "block")
        for slug in users["reads"]:
            cite(by_flag, flag, "reads", slug, "block")
    for f in graph.flags:
        entry(by_flag, f["flag"])

    def who(side: dict) -> str:
        if not side:
            return "**nothing**"
        out = []
        for slug in sorted(side):
            how = ", ".join(sorted(side[slug]))
            out.append(f"[[{slug}]] ({how})")
        return " · ".join(out)

    if not by_flag:
        lines.append("*No flags are declared or named by any thread yet.*")
    else:
        rows = [[f"`{flag}`", who(entry(by_flag, flag)["sets"]),
                 who(entry(by_flag, flag)["reads"])] for flag in sorted(by_flag)]
        lines.append(md_table(["Flag", "Set by", "Read by"], rows))
    lines += ["", "## The state graphs", ""]
    any_states = False
    for t in data["threads"]:
        if not t["states"]:
            continue
        any_states = True
        lines.append(f"### [[{t['slug']}|{t['title']}]]")
        lines.append("")
        lines.append(md_table(
            ["State", "Entered when", "What changes", "Exits"],
            [[f"**{s['label']}**", s["entered"], s["changes"],
              ", ".join(s["exits"]) or "—"] for s in t["states"]]))
        lines.append("")
    if not any_states:
        lines.append("*No card has a state graph table yet.*")
        lines.append("")
    lines += ["## Gaps and warnings", ""]
    if not data["issues"]:
        lines.append("*None: every card has an interface and a state graph.*")
    else:
        lines.append(md_table(
            ["Level", "Code", "Where", "What"],
            [[i["level"], i["code"], i["where"] or "—", i["message"]] for i in data["issues"]]))
    lines += [
        "",
        "## Author Notes",
        "",
        "Generated by `tools/make_plotweb.py` (Step 12b). Never hand-edited: the same data "
        "produces `build/plotweb/plotweb.json`, `plotweb.html` and the canvases. The parser reads "
        "`interface:` in a card's frontmatter, the `## The state graph` table "
        "(`State | Entered when (event) | What changes | Exits`) and every `engine` block, "
        "attributed to a thread by the note's kind or its `_thread:` directive.",
        "",
        "## Links",
        "",
        "[[plot-web/_index|The Plot Web]], [[world-events-design]], [[flags|World Flags]]",
        "",
    ]
    INTERACTION_GRID.write_text("\n".join(lines), encoding="utf-8")


# --- Entry point --------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="validate only, write nothing")
    ap.add_argument("--list", action="store_true", help="print the parsed threads and couplings")
    ap.add_argument("--out", default=str(OUT_DIR), help="output directory")
    args = ap.parse_args(argv)

    graph = build()
    data = dataset(graph)

    if args.list:
        for t in data["threads"]:
            print(f"{t['id']:28s} {t['cls'] or '-':10s} {len(t['states']):2d} states  "
                  f"{t['cluster'] or 'UNCLUSTERED':35s} {t['title']}")
        for e in data["edges"]:
            print(f"  {e['kind']:12s} {e['from']} -> {e['to']:40s} "
                  f"{', '.join(e['flags']) or '-'}")

    errors = [i for i in graph.issues if i["level"] == "ERROR"]
    warnings = [i for i in graph.issues if i["level"] == "WARN"]
    if args.check or args.list:
        for i in graph.issues:
            print(f"{i['level']:5s} {i['code']} {i['where'] or '-':34s} {i['message']}")
        c = data["meta"]["counts"]
        print(f"{c['threads']} threads, {c['states']} states, "
              f"{c['declared_couplings']} declared + {c['provisional_couplings']} provisional "
              f"couplings, {c['actor_links']} actor links; "
              f"{len(errors)} error(s), {len(warnings)} warning(s)")
        if args.check:
            return 1 if errors else 0
        return 0

    if errors:
        for i in errors:
            print(f"ERROR {i['code']} {i['where']}: {i['message']}", file=sys.stderr)
        print("refusing to write with errors; run --check for the whole picture", file=sys.stderr)
        return 1

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "plotweb.json").write_text(
        json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    write_viewer(out, data)
    write_canvases(out, data)
    write_interaction_grid(graph, data)
    c = data["meta"]["counts"]
    print(f"wrote {out / 'plotweb.json'} — {c['threads']} threads, {c['states']} states, "
          f"{c['declared_couplings']} declared + {c['provisional_couplings']} provisional "
          f"couplings, {c['actor_links']} actor links")
    print(f"wrote {out / 'plotweb.html'} and {out / 'plot-web.canvas'}, "
          f"{len(list((out / 'clusters').glob('*.canvas')))} cluster canvas(es)")
    print(f"wrote {INTERACTION_GRID.relative_to(ROOT)}")
    for i in warnings:
        print(f"WARN {i['code']} {i['where'] or '-':34s} {i['message']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
