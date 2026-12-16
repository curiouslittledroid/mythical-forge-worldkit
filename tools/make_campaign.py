#!/usr/bin/env python3
"""Build a campaign's dataset and report its gaps.

    python3 tools/make_campaign.py                 # every campaign, into build/campaign/
    python3 tools/make_campaign.py --campaign <slug>
    python3 tools/make_campaign.py --check         # validate only; exit 1 on an ERROR
    python3 tools/make_campaign.py --list          # acts, Modules, Quests, flags, gaps

The authority chain:

    campaigns/<id>/<campaign>.md        the CAMPAIGN block: `modules:`, `unlocks:`, `opening_module`
    campaigns/<id>/overlay-<id>.md      the CAMPAIGN_OVERLAY block: `adds:` events that arm threads
    campaigns/<id>/mod-*.md             MODULE and QUEST blocks
    campaigns/<id>/campaign-structure.yaml   the acts (authored: the notes cannot say this)
    campaigns/<id>/scenarios/*.yaml     the availability gates and the regression tests
    world/npcs/, world/plot-web/        Wants and World Events, attributed by `_thread:`
    world/plot-web/<thread>.md          a card's `interface:` -- the thread side of every flag
    world/flags.md                      the `flags` block: what is declared
          |
          v  deterministic parser (this script)
    build/campaign/<id>/campaign.json   the dataset the viewer reads; never hand-edited

Two decisions shape everything here:

- **It reads the notes, never the generated repo.** The kit's node checks (`thread-check.mjs`,
  `simulate-world.mjs`) need a built Game Ready Repository and `npm install`; this runs on a clean
  checkout, so it computes the flag join, the ladder, Want coverage and scenario coverage itself.
- **Gaps are the product.** A half-built campaign still draws. Only `--check` exits non-zero, and
  only on an ERROR (content that cannot be parsed), never on a gap.

**Reachability is a may-analysis.** It asks "could this ever open?", never "does it open on day 40"
-- that is `simulate-world.mjs`'s job. Four approximations, all of them deliberately permissive so
the tool never invents a dead end:

| Predicate | Read as |
|---|---|
| `day_reached`, `in_location`, `npc_alive`, `edge_exists`, `fact_revealed`, `has_item` | possibly true (the world is not modelled) |
| `quest_complete` | true if that Quest is reachable |
| `not <flag>` | true unless the flag is *inevitable* (set by the campaign's day-0 genesis) |
| `flag_count_gte` | true if that many **reachable** sources set the flag |

Stdlib only; imports the kit's `lint` and this directory's `flowyaml`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent  # tools
ROOT = HERE.parent  # the vault root
sys.path.insert(0, str(HERE))

import flowyaml  # noqa: E402
import lint  # noqa: E402

OUT_DIR = ROOT / "build" / "campaign"
CAMPAIGNS_DIR = ROOT / "campaigns"

# --- Vocabularies (closed by the engine, read here, never invented) ----------------------

COND_GROUPS = ("all", "any", "not")
FLAG_CONDS = ("flag_set", "flag_not_set")
COUNT_CONDS = ("flag_count_gte",)
EVENT_CONDS = ("event_occurred", "event_not_occurred")

# Predicates this tool cannot decide: treated as possibly true, and counted in the report so the
# author knows what the analysis is standing on.
WORLD_CONDS = ("day_reached", "in_location", "npc_alive", "npc_dead", "edge_exists",
               "edge_not_exists", "fact_revealed", "fact_not_revealed", "has_item",
               "has_not_item", "milestone_complete", "disposition_gte", "faction_rank_gte",
               "in_region", "time_of_day", "quest_active")

SET_FLAGS = ("set_flag", "clear_flag")

LEVEL = {"ERROR": 0, "WARN": 1, "INFO": 2}

ACTION_FOR = {
    "CW001": "a gate reads a flag nothing can set before it: add the Quest or event that sets it, or widen the gate",
    "CW002": "add an `unlocks:` entry for the Module, or make it the `opening_module`",
    "CW003": "the Quest cannot open: widen its availability gate, or move it to a reachable Module",
    "CW004": "a milestone chain cannot finish: make every step lead to the next and the last say COMPLETED",
    "CW005": "add the Quest to the campaign's quest-gates sidecar (the guide's checklist: every Quest has an availability gate)",
    "CW006": "the thread is armed but nothing arms it: add the overlay event that sets its armed flag",
    "CW007": "an act's exit flag is not what opens the next act: gate the next act's Modules on it, or fix the exit flag",
    "CW008": "a Want in an armed thread has no Quest the party can reach: add one, or accept the deadline as the only outcome",
    "CW009": "add a scenario that exercises it",
    "CW010": "a scenario or sidecar names something that does not exist: fix the id, or write the note",
    "CW011": "content that cannot be parsed: fix the block or the sidecar",
    "CW012": "the campaign sets a flag no thread claims: add it to the thread card's `interface:`, or drop it",
    "CW013": "write campaign-structure.yaml so the acts are known",
    "CW014": "an act starts at a level the last act did not reach: adjust the level bands",
    "CW015": "the Quest is not listed in its Want's `resolution_paths`: add it, or fix `from_want`",
    "CW016": "an upstream setter is itself blocked: fix that first, then this flag and its gates",
    "CW017": "the flag is set only in a draft (`engine-example`) block: promote it to `engine`, or drop the read",
}


def relpath(path: Path) -> str:
    """A path as the report shows it: repo-relative when it can be, absolute otherwise (fixtures)."""
    try:
        return str(Path(path).relative_to(ROOT))
    except ValueError:
        return str(path)


def gap(code: str, message: str, *, entities=(), where: str = "", level: str | None = None) -> dict:
    return {
        "code": code,
        "level": level or ("ERROR" if code == "CW011" else "INFO" if code in
                           ("CW008", "CW009", "CW014") else "WARN"),
        "message": message,
        "entities": list(entities),
        "where": where,
        "action": ACTION_FOR.get(code, ""),
    }


# --- The vault, as entities ---------------------------------------------------------------


class Entity:
    __slots__ = ("kind", "id", "data", "rel", "line")

    def __init__(self, kind: str, id_: str, data: dict, rel: str, line: int):
        self.kind, self.id, self.data, self.rel, self.line = kind, id_, data, rel, line

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<{self.kind} {self.id}>"


class Vault:
    """Every engine block in the vault, plus the thread cards' frontmatter and the flag register."""

    def __init__(self, notes: list[lint.Note]):
        self.notes = notes
        self.entities: list[Entity] = []
        self.by_id: dict[str, Entity] = {}
        self.parse_errors: list[dict] = []
        self.flags_declared: dict[str, str] = {}
        self.threads: dict[str, dict] = {}  # short prefix (`lin`) -> card
        self.notes_by_rel = {n.rel: n for n in notes}
        self.draft_blocks = 0
        self.draft_entities: list[Entity] = []
        self._read_blocks()
        self._read_threads()
        # A note that is a thread's own card attributes its blocks to that thread: a card's
        # "22 events, 15 Wants, 9 Quests" carry no `_thread:` key, because the card says it once.
        self.thread_of_rel = {card["rel"]: card["short"] for card in self.threads.values()}

    def _read_blocks(self):
        for n in self.notes:
            if n.is_doc:
                continue
            for info, line, text in n.blocks:
                if info not in ("engine", "engine-example"):
                    continue
                try:
                    data = flowyaml.load(text, f"{n.rel}:{line}")
                except flowyaml.YamlError as exc:
                    self.parse_errors.append({"where": f"{n.rel}:{line}", "message": str(exc)})
                    continue
                if info == "flags":
                    # The register is a bare list of `- id: ...`, with no `kind:`. It is the one
                    # block in the vault that is not an entity.
                    for entry in data if isinstance(data, list) else []:
                        if isinstance(entry, dict) and entry.get("id"):
                            self.flags_declared[str(entry["id"])] = str(entry.get("description", ""))
                    continue
                if not isinstance(data, dict) or "kind" not in data:
                    continue
                if info == "engine-example":
                    # A draft: never structure for the analysis, but remembered, because a real
                    # `when:` that reads a flag only a draft sets is a promotion waiting to happen.
                    self.draft_blocks += 1
                    if isinstance(data, dict) and data.get("id") and data.get("kind"):
                        self.draft_entities.append(Entity(str(data["kind"]), str(data["id"]), data,
                                                          n.rel, line))
                    continue
                kind = str(data.get("kind", ""))
                eid = data.get("id")
                if not eid:
                    continue
                ent = Entity(kind, str(eid), data, n.rel, line)
                self.entities.append(ent)
                self.by_id[str(eid)] = ent

    def _read_threads(self):
        for n in self.notes:
            if n.is_doc or n.fm.get("kind") != "THREAD":
                continue
            short = lint.unquote(n.fm.get("thread", ""))
            if not short:
                continue
            try:
                iface = flowyaml.parse_flow(lint.unquote(n.fm.get("interface", "")))
                iface = iface if isinstance(iface, dict) else {}
            except flowyaml.YamlError:
                iface = {}
            lists = {}
            for key, value in iface.items():
                lists[key] = value if isinstance(value, list) else ([] if value in (None, "") else [value])
            self.threads[short] = {
                "id": lint.unquote(n.fm.get("id", "")),
                "title": lint.unquote(n.fm.get("title", "")),
                "rel": n.rel,
                "short": short,
                "class": lists.get("class", [""])[0] if lists.get("class") else "",
                "arms": [str(v) for v in lists.get("arms", [])],
                "sets": [str(v) for v in lists.get("sets", [])],
                "reads": [str(v) for v in lists.get("reads", [])],
                "terminals": [str(v) for v in lists.get("terminals", [])],
            }

    def of_kind(self, kind: str) -> list[Entity]:
        return [e for e in self.entities if e.kind == kind]

    def thread_of(self, ent: Entity) -> str:
        """The thread an entity belongs to: its `_thread:` key, else the card it lives in."""
        return str(ent.data.get("_thread", "") or "") or self.thread_of_rel.get(ent.rel, "")

    def get(self, eid: str) -> Entity | None:
        return self.by_id.get(eid)


# --- Conditions and Effects -------------------------------------------------------------


def cond_leaves(cond, _path=()):
    """Yield (predicate, args, path) for every leaf of a Condition tree."""
    if cond is None:
        return
    if isinstance(cond, list):
        for item in cond:
            yield from cond_leaves(item, _path)
        return
    if not isinstance(cond, dict):
        return
    for key, value in cond.items():
        if key in COND_GROUPS:
            if key == "not":
                yield from cond_leaves(value, _path + ("not",))
            elif isinstance(value, list):
                for item in value:
                    yield from cond_leaves(item, _path + (key,))
            else:
                yield from cond_leaves(value, _path + (key,))
        else:
            yield key, value, _path


def cond_flags(cond, negated=False) -> dict[str, list[str]]:
    """flag -> the contexts it is read in.

    `read` and `read-negated` are required; `count` is a counter; `alternative` means the read sits
    inside an `any`, so the gate has another way open. That distinction is what keeps the pilot's
    three dead `any` branches from reading like three dead gates.
    """
    out: dict[str, list[str]] = {}

    def note(flag, how):
        out.setdefault(flag, [])
        if how not in out[flag]:
            out[flag].append(how)

    for pred, args, path in cond_leaves(cond):
        neg = negated or ("not" in path)
        if pred in FLAG_CONDS or pred in COUNT_CONDS:
            flag = args.get("flag") if isinstance(args, dict) else args
            if flag:
                if pred in COUNT_CONDS:
                    note(str(flag), "count")
                elif "any" in path:
                    note(str(flag), "alternative")
                else:
                    note(str(flag), "read-negated" if neg else "read")
        elif pred in EVENT_CONDS:
            continue
    return out


def cond_events(cond) -> list[str]:
    out = []
    for pred, args, _path in cond_leaves(cond):
        if pred in EVENT_CONDS:
            event = args.get("event") if isinstance(args, dict) else args
            if event:
                out.append(str(event))
    return out


def cond_count_flags(cond) -> list[tuple[str, int]]:
    out = []
    for pred, args, _path in cond_leaves(cond):
        if pred in COUNT_CONDS and isinstance(args, dict):
            out.append((str(args.get("flag", "")), int(args.get("count", 1))))
    return out


def cond_world_preds(cond) -> list[str]:
    return [pred for pred, _a, _p in cond_leaves(cond) if pred in WORLD_CONDS]


def effect_flags(effects) -> list[str]:
    """Flags a `then:`/`on_complete:`/`on_deadline:` list sets."""
    out = []
    if not isinstance(effects, list):
        return out
    for eff in effects:
        if not isinstance(eff, dict):
            continue
        for key, value in eff.items():
            if key in SET_FLAGS and isinstance(value, dict) and value.get("flag"):
                out.append(str(value["flag"]))
    return out


def effect_wants(effects, action: str) -> list[str]:
    """`{ resolve_want: want_x }` and `{ resolve_want: { want: want_x } }` are both written in the
    vault, and both mean the same thing."""
    out = []
    if isinstance(effects, list):
        for eff in effects:
            if not isinstance(eff, dict) or action not in eff:
                continue
            value = eff[action]
            want = value.get("want") or value.get("id") if isinstance(value, dict) else value
            if want:
                out.append(str(want))
    return out


def effect_edges(effects) -> list[dict]:
    out = []
    if isinstance(effects, list):
        for eff in effects:
            for key in ("add_edge", "remove_edge"):
                if isinstance(eff, dict) and isinstance(eff.get(key), dict):
                    out.append({"action": key, **eff[key]})
    return out


# --- The may-analysis ---------------------------------------------------------------------


class State:
    def __init__(self):
        self.flags: set[str] = set()
        self.inevitable: set[str] = set()
        self.events: set[str] = set()
        self.quests: set[str] = set()
        self.modules: set[str] = set()
        self.sources: dict[str, set[str]] = {}
        self.assumed: set[str] = set()


def possible(cond, state: State, forbidden: set | frozenset = frozenset()) -> bool:
    """Could this Condition ever be true? Permissive by design (see the module docstring)."""
    if cond is None:
        return True
    if isinstance(cond, list):
        return all(possible(c, state, forbidden) for c in cond)
    if not isinstance(cond, dict):
        return True
    for key, value in cond.items():
        if key == "all":
            items = value if isinstance(value, list) else [value]
            if not all(possible(c, state, forbidden) for c in items):
                return False
        elif key == "any":
            items = value if isinstance(value, list) else [value]
            if not any(possible(c, state, forbidden) for c in items):
                return False
        elif key == "not":
            if not possible_not(value, state, forbidden):
                return False
        elif key in FLAG_CONDS:
            flag = value.get("flag") if isinstance(value, dict) else value
            if key == "flag_set" and str(flag) not in state.flags:
                return False
            if key == "flag_set" and str(flag) in forbidden:
                return False
            if key == "flag_not_set" and not possible_not({"flag_set": {"flag": flag}}, state, forbidden):
                return False
        elif key in COUNT_CONDS:
            flag = str(value.get("flag", "")) if isinstance(value, dict) else str(value)
            need = int(value.get("count", 1)) if isinstance(value, dict) else 1
            if len(state.sources.get(flag, set())) < need:
                return False
        elif key == "event_occurred":
            event = value.get("event") if isinstance(value, dict) else value
            if str(event) not in state.events:
                return False
        elif key == "event_not_occurred":
            event = value.get("event") if isinstance(value, dict) else value
            if str(event) in state.inevitable:
                return False
        elif key == "quest_complete":
            quest = value.get("quest") if isinstance(value, dict) else value
            if str(quest) not in state.quests:
                return False
        elif key in WORLD_CONDS:
            state.assumed.add(key)
        else:
            state.assumed.add(key)
    return True


def possible_not(cond, state: State, forbidden: set | frozenset = frozenset()) -> bool:
    """Could this Condition be false? Only an *inevitable* flag is treated as unavoidably set."""
    if isinstance(cond, dict):
        if set(cond) == {"flag_set"}:
            flag = cond["flag_set"]
            flag = flag.get("flag") if isinstance(flag, dict) else flag
            return str(flag) not in state.inevitable
        if set(cond) == {"event_occurred"}:
            event = cond["event_occurred"]
            event = event.get("event") if isinstance(event, dict) else event
            return str(event) not in state.inevitable
        if set(cond) == {"all"}:
            items = cond["all"] if isinstance(cond["all"], list) else [cond["all"]]
            return any(possible_not(c, state, forbidden) for c in items)
        if set(cond) == {"any"}:
            items = cond["any"] if isinstance(cond["any"], list) else [cond["any"]]
            return all(possible_not(c, state, forbidden) for c in items)
        if set(cond) == {"not"}:
            return possible(cond["not"], state, forbidden)
    return True


# --- Reading one campaign -----------------------------------------------------------------


class Campaign:
    def __init__(self, vault: Vault, folder: Path, campaign_ent: Entity, hypothesis: dict | None = None):
        self.vault = vault
        self.folder = folder
        self.slug = folder.name
        self.ent = campaign_ent
        self.data = campaign_ent.data
        self.id = campaign_ent.id
        self.title = str(self.data.get("title", self.id))
        self.modules: list[dict] = []
        self.quests: list[dict] = []
        self.events: list[dict] = []
        self.wants: list[dict] = []
        self.threads: list[dict] = []
        self.acts: list[dict] = []
        self.flags: dict[str, dict] = {}
        self.scenarios: list[dict] = []
        self.gates: dict[str, object] = {}
        self.gate_files: list[str] = []
        self.gaps: list[dict] = []
        self.state = State()
        self.unlock_conds: dict[str, object] = {}
        self.available_modules: list[str] = []
        # `--what-if`: flags (and counts) assumed set, and events assumed to have happened. The
        # analysis is the same one; the picture it produces is the answer to the question.
        self.hypothesis = hypothesis or {}
        counts = dict(self.hypothesis.get("flags", {}))
        # `flag:x=0` is the subtractive question -- "what stays shut if x never happens?" -- so a
        # zero forbids the flag instead of seeding it.
        self.forbidden = {flag for flag, count in counts.items() if int(count) == 0}
        self.seed_flags = {flag for flag, count in counts.items() if int(count) > 0}
        self.seed_counts = {flag: count for flag, count in counts.items() if int(count) > 0}
        self.seed_events = set(self.hypothesis.get("events", []))
        self.read()

    # -- reading ------------------------------------------------------------------------

    def read(self):
        self._read_acts()
        self._read_overlay()
        self._read_modules_and_quests()
        self._read_gates()
        self._read_events_and_wants()
        self._read_threads()
        self._read_scenarios()
        self._analyse()
        self._scenario_visits()
        self._collect_flags()
        self._find_gaps()

    def _read_acts(self):
        path = self.folder / "campaign-structure.yaml"
        if not path.exists():
            self.gaps.append(gap("CW013", f"campaigns/{self.slug}/campaign-structure.yaml is missing, "
                                          "so the acts are unknown", where=relpath(path)))
            return
        try:
            data = flowyaml.load_file(path)
        except flowyaml.YamlError as exc:
            self.gaps.append(gap("CW011", f"cannot parse the act sidecar: {exc}",
                                 where=relpath(path)))
            return
        acts = data.get("acts", []) if isinstance(data, dict) else []
        for act in acts if isinstance(acts, list) else []:
            if not isinstance(act, dict):
                continue
            self.acts.append({
                "act": str(act.get("act", "")),
                "title": str(act.get("title", "")),
                "ordinal": int(act.get("ordinal", 0)),
                "modules": [str(m) for m in act.get("modules", []) or []],
                "exit_flag": str(act.get("exit_flag", "") or ""),
                "scale": str(act.get("scale", "") or ""),
            })
        self.acts.sort(key=lambda a: a["ordinal"])

    def act_of_module(self, module_id: str) -> str:
        for act in self.acts:
            if module_id in act["modules"]:
                return act["act"]
        return ""

    def _read_overlay(self):
        self.overlay = None
        self.overlay_events: list[dict] = []
        for ent in self.vault.of_kind("CAMPAIGN_OVERLAY"):
            if str(ent.data.get("campaign_id", "")) != self.id:
                continue
            self.overlay = ent
            adds = ent.data.get("adds", []) or []
            for item in adds if isinstance(adds, list) else []:
                if not isinstance(item, dict):
                    continue
                if str(item.get("kind", "")) == "WORLD_EVENT":
                    self.overlay_events.append(item)
                elif str(item.get("kind", "")) == "WANT":
                    self.wants.append({"data": item, "rel": ent.rel, "campaign": True})

    def module_codes(self) -> dict[str, str]:
        """`1.1`, `2.7`: the act's ordinal and the Module's place in that act's list. The notes say
        "Module 2.7" in a title; this is the same fact, derived, so the viewer can use it."""
        codes: dict[str, str] = {}
        for act in self.acts:
            for index, module_id in enumerate(act["modules"]):
                codes[module_id] = f"{act['ordinal']}.{index + 1}"
        return codes

    def _read_modules_and_quests(self):
        unlocks = self.data.get("unlocks", {}) or {}
        self.quests_by_module: dict[str, list[str]] = {}
        for module_id in self.data.get("modules", []) or []:
            module_id = str(module_id)
            ent = self.vault.get(module_id)
            gate = unlocks.get(module_id) if isinstance(unlocks, dict) else None
            self.unlock_conds[module_id] = gate
            record = {
                "id": module_id,
                "code": "",
                "title": str(ent.data.get("title", module_id)) if ent else module_id,
                "rel": ent.rel if ent else "",
                "act": self.act_of_module(module_id),
                "min": int(ent.data.get("target_level_min", 0)) if ent and ent.data.get("target_level_min") is not None else None,
                "max": int(ent.data.get("target_level_max", 0)) if ent and ent.data.get("target_level_max") is not None else None,
                "locations": [str(v) for v in (ent.data.get("key_locations", []) or [])],
                "npcs": [str(v) for v in (ent.data.get("key_npcs", []) or [])],
                "gate": gate,
                "gate_flags": cond_flags(gate),
                "gate_events": cond_events(gate),
                "quests": [],
                "missing": ent is None,
            }
            self.modules.append(record)
            if ent is None:
                continue
            for quest_ent in self.vault.entities:
                if quest_ent.kind != "QUEST" or quest_ent.rel != ent.rel:
                    continue
                quest = self._quest_record(quest_ent, record)
                self.quests.append(quest)
                record["quests"].append(quest["id"])
                self.quests_by_module.setdefault(module_id, []).append(quest["id"])
        codes = self.module_codes()
        for module in self.modules:
            module["code"] = codes.get(module["id"], "")

    def _quest_record(self, ent: Entity, module: dict) -> dict:
        data = ent.data
        milestones = data.get("milestones", []) or []
        steps = []
        for step in milestones if isinstance(milestones, list) else []:
            if not isinstance(step, dict):
                continue
            when = step.get("when")
            steps.append({
                "id": str(step.get("milestone_id", "")),
                "type": str(step.get("type", "")),
                "description": str(step.get("description", "")),
                "next": str(step.get("next_milestone", "")),
                "when": when,
                "flags": cond_flags(when),
                "events": cond_events(when),
                "world": cond_world_preds(when),
            })
        on_complete = data.get("on_complete")
        return {
            "id": ent.id,
            "title": str(data.get("title", ent.id)),
            "rel": ent.rel,
            "module": module["id"],
            "act": module["act"],
            "thread": str(data.get("_thread", "")),
            "giver": str(data.get("giver_npc_id", "")),
            "from_want": str(data.get("from_want", "")),
            "level": data.get("level_recommendation"),
            "milestones": steps,
            "sets": effect_flags(on_complete),
            "resolves": effect_wants(on_complete, "resolve_want"),
            "fails": effect_wants(on_complete, "fail_want"),
            "edges": effect_edges(on_complete),
            "gate": None,
            "gate_flags": {},
            "gate_events": [],
            "reachable": False,
            "why_unreachable": "",
        }

    def _read_gates(self):
        """The availability sidecar: `scenarios/<id>-quest-gates.yaml` (one per campaign)."""
        sc_dir = self.folder / "scenarios"
        if not sc_dir.is_dir():
            return
        for path in sorted(sc_dir.glob("*quest-gates.yaml")):
            try:
                data = flowyaml.load_file(path)
            except flowyaml.YamlError as exc:
                self.gaps.append(gap("CW011", f"cannot parse the quest-gates sidecar: {exc}",
                                     where=relpath(path)))
                continue
            if isinstance(data, dict):
                self.gate_files.append(relpath(path))
                for quest_id, cond in data.items():
                    self.gates[str(quest_id)] = cond
        for quest in self.quests:
            if quest["id"] in self.gates:
                quest["gate"] = self.gates[quest["id"]]
                quest["gate_flags"] = cond_flags(quest["gate"])
                quest["gate_events"] = cond_events(quest["gate"])

    def _read_events_and_wants(self):
        for ent in self.vault.of_kind("WORLD_EVENT"):
            self.events.append({
                "id": ent.id,
                "scope": str(ent.data.get("scope", "")),
                "thread": self.vault.thread_of(ent),
                "rel": ent.rel,
                "when": ent.data.get("when"),
                "sets": effect_flags(ent.data.get("then")),
                "when_flags": cond_flags(ent.data.get("when")),
                "when_events": cond_events(ent.data.get("when")),
                "campaign": False,
                "act": "",
            })
        for data in self.overlay_events:
            self.events.append({
                "id": str(data.get("id", "")),
                "scope": str(data.get("scope", "")),
                "thread": str(data.get("_thread", "")),
                "rel": self.overlay.rel if self.overlay else "",
                "when": data.get("when"),
                "sets": effect_flags(data.get("then")),
                "when_flags": cond_flags(data.get("when")),
                "when_events": cond_events(data.get("when")),
                "campaign": True,
                "act": "",
            })
        for ent in self.vault.of_kind("WANT"):
            deadline = ent.data.get("on_deadline")
            self.wants.append({
                "id": ent.id,
                "npc": str(ent.data.get("npc_id", "")),
                "thread": self.vault.thread_of(ent),
                "rel": ent.rel,
                "urgent_when": ent.data.get("urgent_when"),
                "urgent_flags": cond_flags(ent.data.get("urgent_when")),
                "deadline_days": ent.data.get("deadline_days"),
                "resolution_paths": [str(v) for v in (ent.data.get("resolution_paths", []) or [])],
                "deadline_sets": effect_flags(deadline),
                "campaign": False,
            })

    def _read_threads(self):
        """A thread is armed by this campaign when one of its armed flags is set by the campaign's
        overlay **or by one of its own Quests**: the Tallyman's hunt goes live when the party names
        him, not at day 0. Both routes are legitimate, so both count."""
        armed_flags = set()
        for event in self.overlay_events:
            armed_flags.update(effect_flags(event.get("then")))
        quest_flags = {f for quest in self.quests for f in quest["sets"]}
        for short, card in sorted(self.vault.threads.items()):
            armed = [f for f in card["arms"] if f in armed_flags or f in quest_flags]
            if not armed:
                continue
            by = []
            for flag in armed:
                for event in self.overlay_events:
                    if flag in effect_flags(event.get("then")):
                        by.append({"kind": "WORLD_EVENT", "id": str(event.get("id", "")), "flag": flag})
                for quest in self.quests:
                    if flag in quest["sets"]:
                        by.append({"kind": "QUEST", "id": quest["id"], "flag": flag})
            self.threads.append({**card, "armed_by_flags": armed, "armed_by": by, "armed_in_acts": []})
        self.armed_flags = armed_flags
        self.thread_shorts = {t["short"] for t in self.threads}

    def _read_scenarios(self):
        """Every scenario and playthrough in the campaign: what it does, day by day, and what it
        asserts. A scenario is the campaign's proof, so it is read as content, not as a filename."""
        for sub in ("scenarios", "playthrough"):
            directory = self.folder / sub
            if not directory.is_dir():
                continue
            for path in sorted(directory.glob("*.yaml")):
                if path.name.endswith("quest-gates.yaml"):
                    continue
                try:
                    data = flowyaml.load_file(path)
                except flowyaml.YamlError as exc:
                    self.gaps.append(gap("CW011", f"cannot parse a scenario: {exc}",
                                         where=relpath(path)))
                    continue
                if not isinstance(data, dict) or "actions" not in data:
                    continue
                if str(data.get("campaign", "")) != self.id:
                    continue
                self.scenarios.append(self._scenario_record(path, data, sub))

    def _scenario_record(self, path: Path, data: dict, sub: str) -> dict:
        def list_of(value) -> list[str]:
            if isinstance(value, list):
                return [str(v) for v in value]
            return [] if value in (None, "") else [str(value)]

        def dict_of(value) -> dict:
            return value if isinstance(value, dict) else {}

        actions: list[dict] = []
        quests: list[str] = []
        flags: list[str] = []
        killed: list[str] = []
        places: list[str] = []
        for action in data.get("actions", []) or []:
            if not isinstance(action, dict):
                continue
            day = action.get("day")
            record = {"day": int(day) if isinstance(day, int) else None}
            for key in ("quest", "kill", "player_at", "effects"):
                if action.get(key):
                    record[key] = action[key]
            if action.get("moves"):
                record["moves"] = [m for m in action["moves"] if isinstance(m, dict)]
            actions.append(record)
            if action.get("quest"):
                quests.append(str(action["quest"]))
            if action.get("kill"):
                killed.append(str(action["kill"]))
            if action.get("player_at"):
                places.append(str(action["player_at"]))
            for key in ("flag", "sets"):
                flags.extend(list_of(action.get(key)))
        expect = dict_of(data.get("expect"))
        days = [a["day"] for a in actions if a["day"] is not None]
        return {
            "file": relpath(path),
            "slug": path.stem,
            "name": str(data.get("name", path.stem)),
            "description": str(data.get("description", "")),
            "playthrough": sub == "playthrough",
            "run_days": data.get("run_days"),
            "inputs": data.get("inputs") or {},
            "actions": actions,
            "max_action_day": max(days) if days else None,
            "quests": sorted(set(quests)),
            "kills": sorted(set(killed)),
            "places": sorted(set(places)),
            "flags": sorted(set(flags) | set(list_of(expect.get("flags")))),
            "expect": expect,
            "expect_modules": list_of(expect.get("modules")),
            "expect_flags": list_of(expect.get("flags")),
            "expect_not_flags": list_of(expect.get("not_flags")),
            "expect_events": list_of(expect.get("events")),
            "expect_not_events": list_of(expect.get("not_events")),
            "expect_wants": list_of(expect.get("wants")),
            "expect_edges": list_of(expect.get("edges")),
            "expect_not_edges": list_of(expect.get("not_edges")),
            "expect_rejected": list_of(expect.get("rejected")),
            "expect_fired_between": dict_of(expect.get("fired_between")),
        }

    def _scenario_visits(self):
        """The Modules each scenario walks, in the order it walks them. A quest played on day 3 in
        Module 1.2 is a visit; the same Module twice is one visit, first day kept."""
        module_of_quest = {q["id"]: q["module"] for q in self.quests}
        for scenario in self.scenarios:
            visits: list[dict] = []
            for action in scenario["actions"]:
                quest_id = action.get("quest")
                module_id = module_of_quest.get(str(quest_id)) if quest_id else None
                if not module_id:
                    continue
                if visits and visits[-1]["module"] == module_id:
                    visits[-1]["quests"].append(str(quest_id))
                    continue
                visits.append({"module": module_id, "day": action["day"], "quests": [str(quest_id)]})
            scenario["visits"] = visits
            scenario["visit_modules"] = [v["module"] for v in visits]

    # -- the may-analysis ---------------------------------------------------------------

    def _analyse(self):
        state = self.state
        state.flags.update(self.seed_flags)
        state.events.update(self.seed_events)
        opening = str(self.data.get("opening_module", ""))
        if opening:
            state.modules.add(opening)

        # Threads are armed by overlay events; record which act each arming event sits in.
        for event in self.events:
            if not event["campaign"]:
                continue
            reads = set(event["when_flags"])
            for act in self.acts:
                if act["exit_flag"] and act["exit_flag"] in reads:
                    event["act"] = act["act"]
        for thread in self.threads:
            acts = sorted({e["act"] for e in self.events
                           if e["campaign"] and set(thread["armed_by_flags"]) & set(e["sets"]) and e["act"]})
            thread["armed_in_acts"] = acts

        # Inevitable: a set flag whose source has no flag gate at all (a day-0 genesis).
        for event in self.events:
            if event["campaign"] and not event["when_flags"]:
                state.inevitable.update(event["sets"])

        # Wants in scope: an armed thread's own. Their deadlines may fire, so those flags count.
        for want in self.wants:
            want["in_scope"] = want["thread"] in self.thread_shorts
        for event in self.events:
            event["in_scope"] = event["campaign"] or (event["thread"] in self.thread_shorts)

        for _round in range(50):
            before = (len(state.flags), len(state.events), len(state.quests), len(state.modules))
            self._recompute_sources()
            for module in self.modules:
                if module["id"] in state.modules:
                    continue
                gate = self.unlock_conds.get(module["id"])
                if possible(gate, state, self.forbidden):
                    state.modules.add(module["id"])
            for quest in self.quests:
                if quest["id"] in state.quests or quest["module"] not in state.modules:
                    continue
                if possible(quest["gate"], state, self.forbidden):
                    state.quests.add(quest["id"])
                    state.flags.update(quest["sets"])
            for event in self.events:
                if event["id"] in state.events or not event["in_scope"]:
                    continue
                if possible(event["when"], state, self.forbidden):
                    state.events.add(event["id"])
                    state.flags.update(event["sets"])
            for want in self.wants:
                if want["in_scope"]:
                    state.flags.update(want["deadline_sets"])
            after = (len(state.flags), len(state.events), len(state.quests), len(state.modules))
            if after == before:
                break

        for module in self.modules:
            module["reachable"] = module["id"] in state.modules
        for quest in self.quests:
            quest["reachable"] = quest["id"] in state.quests
            if not quest["reachable"]:
                if quest["module"] not in state.modules:
                    quest["why_unreachable"] = f"its Module {quest['module']} never opens"
                else:
                    quest["why_unreachable"] = "its availability gate can never be true"
        quest_ids = {q["id"] for q in self.quests}
        for want in self.wants:
            named = {q["id"] for q in self.quests
                     if want["id"] in q["resolves"] or want["id"] == q["from_want"]}
            want["resolvable_by"] = sorted(named | (set(want["resolution_paths"]) & quest_ids))
            want["resolution_paths_missing"] = sorted(set(want["resolution_paths"]) - quest_ids)
            want["reachable_quests"] = [q["id"] for q in self.quests
                                        if q["id"] in want["resolvable_by"] and q["reachable"]]
            want["deadline_only"] = bool(want["in_scope"] and want["resolvable_by"]
                                         and not want["reachable_quests"])

    def _recompute_sources(self):
        sources: dict[str, set[str]] = {}
        state = self.state
        for quest in self.quests:
            if quest["id"] in state.quests:
                for flag in quest["sets"]:
                    sources.setdefault(flag, set()).add(quest["id"])
        for event in self.events:
            if event["id"] in state.events:
                for flag in event["sets"]:
                    sources.setdefault(flag, set()).add(event["id"])
        for want in self.wants:
            if want["in_scope"]:
                for flag in want["deadline_sets"]:
                    sources.setdefault(flag, set()).add(want["id"])
        # A hypothetical flag set N times: `flag:x=2` is "two more sources set it", which is the only
        # honest way to ask what a counter would take.
        for flag, count in self.seed_counts.items():
            for index in range(max(0, int(count) - 1)):
                sources.setdefault(flag, set()).add(f"hypothesis_{index + 1}")
        for flag in self.forbidden:
            sources.pop(flag, None)
            self.state.flags.discard(flag)
        self.state.sources = sources

    # -- the flag join ------------------------------------------------------------------

    def _draft_setters(self) -> dict[str, list[dict]]:
        """flag -> draft blocks that would set it. Used only to explain a CW001 honestly."""
        out: dict[str, list[dict]] = {}
        for ent in self.vault.draft_entities:
            if ent.kind == "WORLD_EVENT":
                found = effect_flags(ent.data.get("then"))
            elif ent.kind == "WANT":
                found = effect_flags(ent.data.get("on_deadline"))
            elif ent.kind == "QUEST":
                found = effect_flags(ent.data.get("on_complete"))
            else:
                continue
            for flag in found:
                out.setdefault(flag, []).append({"kind": ent.kind, "id": ent.id, "where": ent.rel})
        return out

    def _collect_flags(self):
        flags: dict[str, dict] = {}
        state = self.state

        def flag_record(name: str) -> dict:
            if name not in flags:
                flags[name] = {
                    "id": name,
                    "declared": name in self.vault.flags_declared,
                    "description": self.vault.flags_declared.get(name, ""),
                    "set_by": [], "read_by": [], "threads": [], "reachable": name in state.flags,
                    "inevitable": name in state.inevitable, "count_conds": [],
                }
            return flags[name]

        def threads_claiming(name: str) -> list[str]:
            out = []
            for short, card in self.vault.threads.items():
                if name in card["sets"] or name in card["reads"] or name in card["arms"]:
                    out.append(short)
            return out

        def add_set(name, kind, eid, act, where):
            rec = flag_record(name)
            if not any(s["id"] == eid for s in rec["set_by"]):
                rec["set_by"].append({"id": eid, "kind": kind, "act": act, "where": where})

        def add_read(name, kind, eid, context, act, where):
            rec = flag_record(name)
            key = (eid, context)
            if not any((r["id"], r["context"]) == key for r in rec["read_by"]):
                rec["read_by"].append({"id": eid, "kind": kind, "context": context,
                                       "act": act, "where": where, "hows": []})
            entry = next(r for r in rec["read_by"] if (r["id"], r["context"]) == key)
            for how in hows:
                if how not in entry["hows"]:
                    entry["hows"].append(how)

        for module in self.modules:
            for name, hows in module["gate_flags"].items():
                for how in hows:
                    add_read(name, "MODULE", module["id"],
                             "unlock gate" if how != "count" else "unlock count", module["act"], module["rel"])
        for quest in self.quests:
            for name, hows in quest["gate_flags"].items():
                for how in hows:
                    add_read(name, "QUEST", quest["id"],
                             "availability gate" if how != "count" else "availability count",
                             quest["act"], quest["rel"])
            for step in quest["milestones"]:
                for name, hows in step["flags"].items():
                    for how in hows:
                        add_read(name, "QUEST", quest["id"],
                                 f"milestone {step['id']}" + (" (count)" if how == "count" else ""),
                                 quest["act"], quest["rel"])
            for name in quest["sets"]:
                add_set(name, "QUEST", quest["id"], quest["act"], quest["rel"])
        for event in self.events:
            if not event["in_scope"]:
                continue
            for name, hows in event["when_flags"].items():
                for how in hows:
                    add_read(name, "WORLD_EVENT", event["id"],
                             "event guard" if how != "count" else "event count", event["act"], event["rel"])
            for name in event["sets"]:
                add_set(name, "WORLD_EVENT", event["id"], event["act"], event["rel"])
        for want in self.wants:
            if not want["in_scope"]:
                continue
            for name, hows in want["urgent_flags"].items():
                for how in hows:
                    add_read(name, "WANT", want["id"], "urgent when", "", want["rel"])
            for name in want["deadline_sets"]:
                add_set(name, "WANT", want["id"], "", want["rel"])

        for name in list(flags):
            rec = flags[name]
            rec["threads"] = threads_claiming(name)
            for pred, args, _path in []:
                pass
        # counters: how many each condition demands, and how many sources exist
        for holder, kind in ((self.modules, "MODULE"), (self.quests, "QUEST")):
            for item in holder:
                cond = item.get("gate")
                for flag, need in cond_count_flags(cond):
                    if flag in flags:
                        flags[flag]["count_conds"].append({"id": item["id"], "kind": kind, "need": need})
        for event in self.events:
            if event["in_scope"]:
                for flag, need in cond_count_flags(event["when"]):
                    if flag in flags:
                        flags[flag]["count_conds"].append({"id": event["id"], "kind": "WORLD_EVENT", "need": need})
        self.flags = flags

    # -- gaps ---------------------------------------------------------------------------

    @staticmethod
    def _alternative_only(rec: dict) -> bool:
        """True when every gate that reads the flag does so inside an `any` branch."""
        hows = [how for reader in rec["read_by"] for how in reader.get("hows", [])]
        return bool(hows) and all(how == "alternative" for how in hows)

    def _find_gaps(self):
        state = self.state
        self.drafts = self._draft_setters()

        # CW011: content that cannot be parsed
        for err in self.vault.parse_errors:
            self.gaps.append(gap("CW011", err["message"], where=err["where"]))

        # CW002: a Module with no unlock gate
        opening = str(self.data.get("opening_module", ""))
        for module in self.modules:
            if module["id"] == opening:
                continue
            if self.unlock_conds.get(module["id"]) is None:
                self.gaps.append(gap("CW002", f"{module['title']} ({module['id']}) has no `unlocks:` "
                                             "entry, so nothing opens it",
                                     entities=[module["id"]], where=module["rel"]))

        # CW001 / CW016: the flag-level diagnosis. Reported once per flag, not once per gate:
        # a single unset upstream flag can block twenty gates, and twenty messages hide the one
        # that matters. A flag has no sources at all -> CW001; it has sources and none is reachable
        # -> CW016 naming the setters, which is where the author has to look.
        for name, rec in sorted(self.flags.items()):
            if not rec["read_by"]:
                continue
            readers = len(rec["read_by"])
            if not rec["set_by"]:
                drafts = self.drafts.get(name, [])
                if drafts:
                    d = drafts[0]
                    more = "" if len(drafts) == 1 else f" (+{len(drafts) - 1} more)"
                    self.gaps.append(gap("CW017", f"`{name}` is read by {readers} gate(s), and only a draft "
                                                  f"sets it: {d['kind']} `{d['id']}`{more}",
                                         entities=[name, d["id"]], where=d["where"]))
                    continue
                kinds = sorted({r["kind"] for r in rec["read_by"]})
                where = rec["read_by"][0]["where"]
                soft = self._alternative_only(rec)
                self.gaps.append(gap("CW001", f"`{name}` is read by {readers} gate(s) ({', '.join(kinds)}) "
                                             "and nothing in this campaign sets it"
                                             + (" — but only as one branch of an `any`, so those gates "
                                                "have another way open" if soft else ""),
                                     entities=[name], where=where,
                                     level="INFO" if soft else None))
            elif not rec["reachable"]:
                setters = ", ".join(f"{s['kind']} `{s['id']}`" for s in rec["set_by"][:3])
                more = "" if len(rec["set_by"]) <= 3 else f" (+{len(rec['set_by']) - 3} more)"
                self.gaps.append(gap("CW016", f"`{name}` is read by {readers} gate(s) but nothing can set "
                                             f"it: its only setters ({setters}{more}) are themselves "
                                             "blocked",
                                     entities=[name], where=rec["set_by"][0]["where"]))

        # CW003: an unreachable Quest
        for quest in self.quests:
            if not quest["reachable"]:
                self.gaps.append(gap("CW003", f"{quest['title']} ({quest['id']}) cannot open: "
                                             f"{quest['why_unreachable']}",
                                     entities=[quest["id"], quest["module"]], where=quest["rel"]))

        # CW004: a milestone chain that cannot finish. The guide's rule (section 5.4): one chain,
        # each step naming the next, the last saying COMPLETED. A dangling `next_milestone` is a
        # Quest whose on_complete never fires.
        for quest in self.quests:
            ids = {step["id"] for step in quest["milestones"]}
            for step in quest["milestones"]:
                if step["next"] in ("", "COMPLETED") or step["next"] in ids:
                    continue
                self.gaps.append(gap("CW004", f"{quest['title']}, milestone {step['id']}, goes to "
                                             f"`{step['next']}`, which is not a milestone of this Quest",
                                     entities=[quest["id"]], where=quest["rel"]))
            ends = [step for step in quest["milestones"] if step["next"] in ("", "COMPLETED")]
            chain_from = {step["next"] for step in quest["milestones"] if step["next"] in ids}
            orphans = [step["id"] for step in quest["milestones"] if step["id"] not in chain_from]
            if len(orphans) > 1:
                self.gaps.append(gap("CW004", f"{quest['title']} has {len(orphans)} milestones that "
                                             f"nothing leads to ({', '.join(orphans[:3])}): a Quest is one "
                                             "chain, so only the first should stand alone",
                                     entities=[quest["id"]], where=quest["rel"]))
            if not ends:
                self.gaps.append(gap("CW004", f"{quest['title']}'s milestones never reach COMPLETED, so "
                                             "`on_complete` can never fire",
                                     entities=[quest["id"]], where=quest["rel"]))

        # CW005: a Quest with no availability gate, and gates that name nothing
        for quest in self.quests:
            if quest["id"] not in self.gates:
                self.gaps.append(gap("CW005", f"{quest['title']} ({quest['id']}) has no availability gate "
                                             "in the quest-gates sidecar",
                                     entities=[quest["id"]], where=quest["rel"]))
        quest_ids = {q["id"] for q in self.quests}
        for quest_id in self.gates:
            if quest_id not in quest_ids:
                self.gaps.append(gap("CW010", f"the quest-gates sidecar names `{quest_id}`, which is not a "
                                             "Quest in this campaign",
                                     entities=[quest_id], where=", ".join(self.gate_files)))

        # CW006: an armed thread with no arming event
        for thread in self.threads:
            if not thread["armed_by_flags"]:
                self.gaps.append(gap("CW006", f"thread `{thread['short']}` claims to be armed but this "
                                             "campaign's overlay sets none of its armed flags",
                                     entities=[thread["id"]], where=thread["rel"]))
        for short in self.thread_shorts:
            if short not in {t["short"] for t in self.threads}:
                self.gaps.append(gap("CW006", f"`_thread: {short}` content is used by this campaign, but "
                                             "no overlaid event arms it",
                                     entities=[short]))

        # CW007: an act's exit flag that does not open the next act. Two hops are legitimate and
        # are how this campaign is built: the exit flag fires an overlay event that arms the next
        # act's threads, and that act's Modules are gated on `<thread>_armed`. So the flag counts as
        # opening the act if it is read by a next-act Module's gate **or** by an event that sets a
        # flag a next-act Module (or its Quests) is gated on.
        next_act_flags: dict[str, set[str]] = {}
        for act in self.acts:
            flags: set[str] = set()
            for module_id in act["modules"]:
                flags.update(cond_flags(self.unlock_conds.get(module_id)).keys())
                for quest in self.quests:
                    if quest["module"] == module_id:
                        flags.update(quest["gate_flags"].keys())
            next_act_flags[act["act"]] = flags
        for previous, following in zip(self.acts, self.acts[1:]):
            exit_flag = previous["exit_flag"]
            if not exit_flag:
                continue
            target = next_act_flags.get(following["act"], set())
            if exit_flag in target:
                continue
            reached = False
            for event in self.events:
                if not event["in_scope"] or exit_flag not in event["when_flags"]:
                    continue
                if set(event["sets"]) & target:
                    reached = True
                    break
            if not reached:
                self.gaps.append(gap("CW007", f"act {previous['act']} ({previous['title']}) exits on "
                                             f"`{exit_flag}`, but nothing in act {following['act']} is "
                                             "gated on it: not directly, and not through an event it fires",
                                     entities=[previous["act"], following["act"], exit_flag]))

        # CW008: a Want with no reachable Quest
        for want in self.wants:
            if not want["in_scope"] or want.get("campaign"):
                continue
            if want["deadline_only"]:
                self.gaps.append(gap("CW008", f"Want `{want['id']}` ({want['npc']}) is live in an armed "
                                             "thread, and every Quest that resolves it is unreachable: "
                                             "only its deadline can settle it",
                                     entities=[want["id"]], where=want["rel"]))

        # CW009: no scenario
        covered = {q for s in self.scenarios for q in s["quests"]}
        for quest in self.quests:
            if quest["id"] not in covered:
                self.gaps.append(gap("CW009", f"{quest['title']} ({quest['id']}) has no scenario",
                                     entities=[quest["id"]], where=quest["rel"]))

        # CW010: a scenario naming something that does not exist
        for scenario in self.scenarios:
            for quest_id in scenario["quests"]:
                if quest_id not in quest_ids:
                    self.gaps.append(gap("CW010", f"scenario `{scenario['name']}` plays `{quest_id}`, "
                                                 "which is not a Quest in this campaign",
                                         entities=[quest_id], where=scenario["file"]))
            for flag in scenario["flags"]:
                if flag in self.vault.flags_declared or flag in self.flags:
                    continue
                if any(flag in card["sets"] or flag in card["reads"] or flag in card["arms"]
                       for card in self.vault.threads.values()):
                    continue
                self.gaps.append(gap("CW010", f"scenario `{scenario['name']}` expects flag `{flag}`, which "
                                             "nothing in the vault declares, sets or claims",
                                     entities=[flag], where=scenario["file"]))

        # CW012: a flag that crosses the layer boundary -- campaign content on one side, world
        # content on the other -- without the thread card's `interface:` naming it. A flag set and
        # read entirely inside the campaign (a Module's own outcome) needs no thread claim, so
        # demanding one for all 190 would be noise, and this is the check that finds the real ones.
        campaign_ids = {m["id"] for m in self.modules} | {q["id"] for q in self.quests}
        world_sets = {"WORLD_EVENT", "WANT"}
        world_reads = {"WORLD_EVENT", "WANT"}

        def layers(entries):
            sides = set()
            for entry in entries:
                if entry["kind"] == "QUEST" and entry["id"] in campaign_ids:
                    sides.add("campaign")
                elif entry["kind"] == "MODULE":
                    sides.add("campaign")
                elif entry["kind"] in world_sets or entry["kind"] in world_reads:
                    sides.add("world")
            return sides

        for name, rec in sorted(self.flags.items()):
            if rec["threads"]:
                continue
            set_sides, read_sides = layers(rec["set_by"]), layers(rec["read_by"])
            if not (("campaign" in set_sides and "world" in read_sides)
                    or ("world" in set_sides and "campaign" in read_sides)):
                continue
            setters = ", ".join(sorted({s["kind"] for s in rec["set_by"]}))
            readers = ", ".join(sorted({r["kind"] for r in rec["read_by"]}))
            self.gaps.append(gap("CW012", f"flag `{name}` crosses the layer boundary (set by {setters}, "
                                          f"read by {readers}) but no thread card's `interface:` names it",
                                     entities=[name], where=rec["set_by"][0]["where"] or
                                     rec["read_by"][0]["where"]))

        # CW014: level bands that do not continue
        for previous, following in zip(self.acts, self.acts[1:]):
            prev_max = max((m["max"] or 0) for m in self.modules if m["act"] == previous["act"]) if any(
                m["act"] == previous["act"] for m in self.modules) else 0
            next_min = min((m["min"] or 99) for m in self.modules if m["act"] == following["act"]) if any(
                m["act"] == following["act"] for m in self.modules) else 0
            if prev_max and next_min and next_min > prev_max + 1:
                self.gaps.append(gap("CW014", f"act {previous['act']} ends at level {prev_max} but act "
                                             f"{following['act']} starts at {next_min}",
                                     entities=[following["act"]]))

        # CW015: a Quest not listed in its Want's resolution_paths
        wants = {w["id"]: w for w in self.wants}
        for quest in self.quests:
            want = wants.get(quest["from_want"])
            if want is None:
                if quest["from_want"]:
                    self.gaps.append(gap("CW010", f"{quest['title']} names `from_want: {quest['from_want']}`, "
                                                 "which is not a Want this vault defines",
                                         entities=[quest["id"], quest["from_want"]], where=quest["rel"]))
                continue
            if want["resolution_paths"] and quest["id"] not in want["resolution_paths"]:
                self.gaps.append(gap("CW015", f"{quest['title']} ({quest['id']}) says it resolves "
                                             f"`{want['id']}`, but the Want's `resolution_paths` does not "
                                             "list it",
                                     entities=[quest["id"], want["id"]], where=quest["rel"]))

        self.gaps.sort(key=lambda g: (LEVEL[g["level"]], g["code"], g["message"]))

    # -- output -------------------------------------------------------------------------

    def dataset(self) -> dict:
        order = {act["act"]: act["ordinal"] for act in self.acts}

        def act_key(item):
            return (order.get(item.get("act", ""), 99), item.get("id", ""))

        data = {
            "campaign": {
                "id": self.id,
                "title": self.title,
                "slug": self.slug,
                "summary": str(self.data.get("summary", "")),
                "start_level": self.data.get("start_level"),
                "start_day": self.data.get("start_day"),
                "start_location": str(self.data.get("start_location", "")),
                "opening_module": str(self.data.get("opening_module", "")),
                "note": self.ent.rel,
                "overlay": self.overlay.rel if self.overlay else "",
                "gate_files": self.gate_files,
                "acts_known": bool(self.acts),
            },
            "acts": self.acts,
            "modules": sorted(self.modules, key=act_key),
            "quests": sorted(self.quests, key=act_key),
            "wants": [w for w in self.wants if w["in_scope"]],
            "events": [e for e in self.events if e["in_scope"]],
            "threads": self.threads,
            "flags": sorted(self.flags.values(), key=lambda f: f["id"]),
            "scenarios": self.scenarios,
            "assumed": sorted(self.state.assumed),
            "draft_blocks_skipped": self.vault.draft_blocks,
            "gaps": self.gaps,
            "counts": {
                "modules": len(self.modules),
                "quests": len(self.quests),
                "reachable_modules": sum(1 for m in self.modules if m["reachable"]),
                "reachable_quests": sum(1 for q in self.quests if q["reachable"]),
                "wants": len([w for w in self.wants if w["in_scope"]]),
                "deadline_only_wants": len([w for w in self.wants if w.get("deadline_only")]),
                "events": len([e for e in self.events if e["in_scope"]]),
                "threads": len(self.threads),
                "flags": len(self.flags),
                "scenarios": len(self.scenarios),
                "gaps": len(self.gaps),
                "errors": sum(1 for g in self.gaps if g["level"] == "ERROR"),
                "warns": sum(1 for g in self.gaps if g["level"] == "WARN"),
                "infos": sum(1 for g in self.gaps if g["level"] == "INFO"),
            },
        }
        data["index"] = build_index(data)
        data["layout"] = build_layout(data)
        return data


# --- Reading the campaigns ------------------------------------------------------------------


def find_campaigns(vault: Vault) -> list[tuple[Path, Entity]]:
    out = []
    for ent in vault.of_kind("CAMPAIGN"):
        path = ROOT / ent.rel
        out.append((path.parent, ent))
    out.sort(key=lambda pair: pair[1].rel)
    return out


def load_vault() -> Vault:
    return Vault(lint.load_notes())


def build_one(vault: Vault, folder: Path, ent: Entity) -> Campaign:
    return Campaign(vault, folder, ent)


# --- Reports -------------------------------------------------------------------------------


def report_list(ds: dict) -> None:
    c = ds["campaign"]
    print(f"\n{c['title']}  ({c['id']}, {c['slug']})")
    print(f"  opening Module {c['opening_module']}   start level {c['start_level']}   "
          f"{c['acts_known'] and len(ds['acts']) or 'no'} acts")
    counts = ds["counts"]
    print(f"  {counts['modules']} Modules ({counts['reachable_modules']} reachable), "
          f"{counts['quests']} Quests ({counts['reachable_quests']} reachable), "
          f"{counts['threads']} threads armed, {counts['wants']} Wants live "
          f"({counts['deadline_only_wants']} deadline-only), {counts['flags']} flags, "
          f"{counts['scenarios']} scenarios")

    acts = {a["act"]: a for a in ds["acts"]}
    for act in ds["acts"]:
        modules = [m for m in ds["modules"] if m["act"] == act["act"]]
        print(f"\n  {act['act'].upper()}. {act['title']}   exit `{act['exit_flag'] or '-'}`   "
              f"{len(modules)} Modules")
        for module in modules:
            mark = " " if module["reachable"] else "!"
            level = f"{module['min']}–{module['max']}" if module["min"] else "?"
            gate = ", ".join(sorted(module["gate_flags"])) or "ALWAYS"
            print(f"   {mark} {module['id']:<32} lvl {level:<6} {len(module['quests'])}q   gate: {gate}")
            for quest_id in module["quests"]:
                quest = next(q for q in ds["quests"] if q["id"] == quest_id)
                qmark = " " if quest["reachable"] else "!"
                sets = ", ".join(quest["sets"]) or "-"
                print(f"     {qmark} {quest['id']:<34} sets: {sets}")
    unassigned = [m for m in ds["modules"] if m["act"] not in acts]
    if unassigned:
        print(f"\n  UNASSIGNED act: {', '.join(m['id'] for m in unassigned)}")

    if ds["threads"]:
        print("\n  Threads armed:")
        for thread in ds["threads"]:
            acts_in = ", ".join(thread["armed_in_acts"]) or "campaign-wide"
            print(f"    {thread['short']:<6} {thread['id']:<34} {thread['class']:<10} armed in {acts_in}")


def report_check(ds: dict, verbose: bool) -> int:
    counts = ds["counts"]
    print(f"\n{ds['campaign']['title']}: {counts['gaps']} gap(s) — "
          f"{counts['errors']} error, {counts['warns']} warn, {counts['infos']} info")
    if ds["assumed"]:
        print(f"  assumed possibly-true (not modelled): {', '.join(ds['assumed'])}")
    by_code: dict[str, list[dict]] = {}
    for g in ds["gaps"]:
        by_code.setdefault(g["code"], []).append(g)
    for code in sorted(by_code):
        items = by_code[code]
        print(f"\n  {code}  {items[0]['level']}  ({len(items)})")
        print(f"       {items[0]['action']}")
        for g in items if verbose else items[:12]:
            where = f"  [{g['where']}]" if g["where"] else ""
            print(f"    - {g['message']}{where}")
        if not verbose and len(items) > 12:
            print(f"    … {len(items) - 12} more (use --verbose)")
    print()
    return 1 if counts["errors"] else 0


# --- The layout, and the indices the viewer reads ------------------------------------------
#
# Positions are computed here, not in the browser: a grid keyed to the acts and the campaign's own
# `modules:` order. No relaxation, no randomness, no timestamps -- so a diff in campaign.json, or a
# screenshot of the viewer, means the campaign changed and not that the layout ran again.

NODE_W, NODE_H = 214, 56
EVENT_W, EVENT_H = 214, 44
COL_GAP, ROW_GAP, EVENT_GAP = 78, 26, 20
TOP = 168


def build_layout(ds: dict) -> dict:
    """Acts as columns, Modules as nodes in declaration order, the overlay's arming events in a rail."""
    acts = ds["acts"]
    act_ids = [a["act"] for a in acts]
    known = set(act_ids)

    def column_of(module: dict) -> str:
        return module["act"] if module["act"] in known else "__none"

    # Which flags earn an event a rail node: the ones a **Module** gate reads, and the threads' armed
    # flags. Quest-level gates are left to the Module page -- drawing them here put 62 events in the
    # rail and made the ladder a scroll rather than a picture.
    gating: set[str] = set()
    for module in ds["modules"]:
        gating.update(module["gate_flags"])
    for thread in ds["threads"]:
        gating.update(thread.get("armed_by_flags") or [])
    # The rail holds every event that sets a flag a gate reads -- the campaign's own overlay events
    # and a thread's events alike. Leaving the world events out would drop the edge into a Module
    # that opens when the world moves (the pilot's `evt_lin_snatch`), and the edge *is* the answer to
    # "what opens this?".
    rail_events = [e for e in ds["events"] if set(e["sets"]) & gating]
    rail_events.sort(key=lambda e: (0 if e["campaign"] else 1,
                                    act_ids.index(e["act"]) if e["act"] in act_ids else 99, e["id"]))

    # The rail wraps into two columns: an act's arming events are usually fewer than its Modules, but
    # a long campaign has more of them, and one column of twenty would set the canvas height.
    RAIL_COLS = 2
    rail_w = EVENT_W * RAIL_COLS + 18 * (RAIL_COLS - 1)

    columns: list[dict] = []
    x = 44
    if rail_events:
        columns.append({"id": "__campaign", "title": "The Campaign",
                        "sub": "events that arm a thread or open a Module",
                        "x": x, "w": rail_w})
        x += rail_w + COL_GAP
    for act in acts:
        modules = [m for m in ds["modules"] if column_of(m) == act["act"]]
        if not modules:
            continue
        columns.append({"id": act["act"], "title": f"{act['act'].upper()}. {act['title']}",
                        "sub": act.get("scale", ""), "exit": act.get("exit_flag", ""),
                        "x": x, "w": NODE_W, "ordinal": act["ordinal"]})
        x += NODE_W + COL_GAP
    leftovers = [m for m in ds["modules"] if column_of(m) == "__none"]
    if leftovers:
        columns.append({"id": "__none",
                        "title": "Unassigned" if acts else "All Modules",
                        "sub": "not in any act" if acts else "no act sidecar yet",
                        "x": x, "w": NODE_W, "ordinal": 99})
        x += NODE_W + COL_GAP

    nodes: list[dict] = []
    by_column: dict[str, list[dict]] = {}
    y = TOP
    for index, event in enumerate(rail_events):
        row, col = divmod(index, RAIL_COLS)
        nodes.append({"id": f"evt:{event['id']}", "kind": "event", "ref": event["id"],
                      "label": event["id"], "sub": ", ".join(event["sets"])[:34],
                      "campaign": event["campaign"], "thread": event["thread"],
                      "x": 44 + col * (EVENT_W + 18), "y": TOP + row * (EVENT_H + EVENT_GAP),
                      "w": EVENT_W, "h": EVENT_H, "column": "__campaign"})
        y = max(y, TOP + row * (EVENT_H + EVENT_GAP) + EVENT_H + EVENT_GAP)
    if rail_events:
        by_column["__campaign"] = nodes
    for column in columns:
        if column["id"] == "__campaign":
            continue
        cy = TOP
        bucket = []
        for module in [m for m in ds["modules"] if column_of(m) == column["id"]]:
            node = {"id": f"mod:{module['id']}", "kind": "module", "ref": module["id"],
                    "label": module["title"], "code": module["id"], "position": module.get("code", ""),
                    "x": column["x"], "y": cy, "w": NODE_W, "h": NODE_H,
                    "column": column["id"], "level": [module["min"], module["max"]],
                    "quests": len(module["quests"]), "reachable": module["reachable"],
                    "gate": sorted(module["gate_flags"])}
            nodes.append(node)
            bucket.append(node)
            cy += NODE_H + ROW_GAP
        by_column[column["id"]] = bucket
        y = max(y, cy)

    # Edges: the setter of a Module's gate flag -> the Module. Grouped, because two gates that
    # share a source are one line with two labels, not two lines crossing each other.
    module_of_quest = {q["id"]: q["module"] for q in ds["quests"]}
    rail_ids = {f"evt:{e['id']}" for e in rail_events}
    grouped: dict[tuple[str, str], list[str]] = {}
    for module in ds["modules"]:
        target = f"mod:{module['id']}"
        for flag in sorted(module["gate_flags"]):
            rec = next((f for f in ds["flags"] if f["id"] == flag), None)
            if not rec:
                continue
            for setter in rec["set_by"]:
                source = None
                if setter["kind"] == "QUEST":
                    source = f"mod:{module_of_quest.get(setter['id'], '')}"
                    if source == "mod:":
                        source = None
                elif setter["kind"] == "WORLD_EVENT":
                    source = f"evt:{setter['id']}"
                    if source not in rail_ids:
                        source = None
                if not source or source == target:
                    continue
                grouped.setdefault((source, target), [])
                if flag not in grouped[(source, target)]:
                    grouped[(source, target)].append(flag)

    edges = [{"from": a, "to": b, "flags": sorted(flags)} for (a, b), flags in sorted(grouped.items())]

    bands = []
    for act in acts:
        modules = [m for m in ds["modules"] if m["act"] == act["act"] and m["min"]]
        if not modules:
            continue
        bands.append({"act": act["act"], "x": next(c["x"] for c in columns if c["id"] == act["act"]),
                      "w": NODE_W, "min": min(m["min"] for m in modules),
                      "max": max(m["max"] for m in modules)})

    return {"width": max((n["x"] + n["w"] for n in nodes), default=700) + 44,
            "height": max((n["y"] + n["h"] for n in nodes), default=400) + 80,
            "columns": [{k: v for k, v in c.items()} for c in columns],
            "nodes": nodes, "edges": edges, "bands": bands}


def build_index(ds: dict) -> dict:
    """Inverted indices the viewer would otherwise recompute on every click."""
    def push(mapping: dict, key: str, value) -> None:
        mapping.setdefault(key, [])
        if value not in mapping[key]:
            mapping[key].append(value)

    scenarios_by_quest: dict[str, list[str]] = {}
    scenarios_by_module: dict[str, list[str]] = {}
    quest_days: dict[str, list[dict]] = {}
    module_of_quest = {q["id"]: q["module"] for q in ds["quests"]}
    for scenario in ds["scenarios"]:
        for action in scenario.get("actions", []):
            quest_id = str(action.get("quest") or "")
            if not quest_id:
                continue
            push(scenarios_by_quest, quest_id, scenario["file"])
            push(quest_days, quest_id, {"scenario": scenario["file"], "day": action.get("day")})
            module_id = module_of_quest.get(quest_id)
            if module_id:
                push(scenarios_by_module, module_id, scenario["file"])
        for module_id in scenario.get("visit_modules", []):
            push(scenarios_by_module, module_id, scenario["file"])

    gaps_by_entity: dict[str, list[dict]] = {}
    for g in ds["gaps"]:
        for entity in g["entities"]:
            push(gaps_by_entity, entity, g)
        if not g["entities"]:
            push(gaps_by_entity, "", g)

    wants_by_module: dict[str, list[str]] = {}
    for quest in ds["quests"]:
        for want in quest["resolves"]:
            push(wants_by_module, quest["module"], want)

    threads_by_module: dict[str, list[str]] = {}
    for quest in ds["quests"]:
        if quest["thread"]:
            push(threads_by_module, quest["module"], quest["thread"])

    flags_by_module: dict[str, list[str]] = {}
    for module in ds["modules"]:
        for flag in module["gate_flags"]:
            push(flags_by_module, module["id"], flag)
        for quest in ds["quests"]:
            if quest["module"] != module["id"]:
                continue
            for flag in list(quest["sets"]) + list(quest["gate_flags"]):
                push(flags_by_module, module["id"], flag)

    by_module_coverage: dict[str, int] = {}
    for module in ds["modules"]:
        by_module_coverage[module["id"]] = len(scenarios_by_module.get(module["id"], []))
    return {
        "quest_days": quest_days,
        "scenario_coverage": by_module_coverage,
        "scenarios_by_quest": scenarios_by_quest,
        "scenarios_by_module": scenarios_by_module,
        "gaps_by_entity": gaps_by_entity,
        "wants_by_module": wants_by_module,
        "threads_by_module": threads_by_module,
        "flags_by_module": flags_by_module,
        "module_of_quest": module_of_quest,
    }


def write_dataset(ds: dict) -> Path:
    out = OUT_DIR / ds["campaign"]["slug"]
    out.mkdir(parents=True, exist_ok=True)
    path = out / "campaign.json"
    path.write_text(json.dumps(ds, indent=1, sort_keys=False, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


VIEWER = HERE / "campaign_viewer.html"

# --- --brief: what changed, and what it broke ----------------------------------------------

ENTITY_KEYS = {
    "modules": "id", "quests": "id", "flags": "id", "wants": "id", "events": "id",
    "threads": "short", "acts": "act", "scenarios": "file",
}


def fingerprint(value) -> str:
    return hashlib.sha1(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def dataset_fingerprints(ds: dict) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for kind, key in ENTITY_KEYS.items():
        out[kind] = {str(item.get(key, "")): fingerprint(item) for item in ds.get(kind, [])}
    return out


def diff_datasets(previous: dict, current: dict) -> dict:
    before, after = dataset_fingerprints(previous), dataset_fingerprints(current)
    added, removed, changed = [], [], []
    for kind in ENTITY_KEYS:
        old, new = before.get(kind, {}), after.get(kind, {})
        for key, print_ in new.items():
            if key not in old:
                added.append((kind, key))
            elif old[key] != print_:
                changed.append((kind, key))
        for key in old:
            if key not in new:
                removed.append((kind, key))
    return {"added": added, "removed": removed, "changed": changed,
            "before": before, "after": after}


def git_changed_files() -> list[str]:
    """Notes edited since the last commit. Used only to explain a *silent* edit: a file whose
    entities' fingerprints did not move was prose, and prose is not what the analysis reads."""
    try:
        result = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"],
                                capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    files = []
    for line in result.stdout.splitlines():
        path = line[3:].strip()
        if path.endswith(".md") or path.endswith(".yaml"):
            files.append(path)
    return files


def report_brief(ds: dict, previous: dict | None) -> int:
    title = ds["campaign"]["title"]
    counts = ds["counts"]
    if previous is None:
        print(f"\n{title}: no previous build to compare against, so this is the first one.")
        print(f"  {counts['gaps']} gap(s) — run --check for the list.")
        return 0

    delta = diff_datasets(previous, ds)
    added, removed, changed = delta["added"], delta["removed"], delta["changed"]
    print(f"\n{title} — since the last build: "
          f"{len(added)} added, {len(removed)} removed, {len(changed)} changed")

    labels = {"modules": "Module", "quests": "Quest", "flags": "flag", "wants": "Want",
              "events": "event", "threads": "thread", "acts": "act", "scenarios": "scenario"}
    for kind in ENTITY_KEYS:
        rows = [(sign, key) for sign, items in (("+", added), ("-", removed), ("~", changed))
                for k, key in items if k == kind]
        if not rows:
            continue
        print(f"  {kind:<9} " + ", ".join(f"{sign}{key}" for sign, key in sorted(rows)))

    touched = {key for _kind, key in added + removed + changed}
    before = {(g["code"], g["message"]) for g in previous.get("gaps", [])}
    after = {(g["code"], g["message"]) for g in ds["gaps"]}

    new_gaps = [g for g in ds["gaps"] if (g["code"], g["message"]) not in before]
    gone_gaps = [g for g in previous.get("gaps", []) if (g["code"], g["message"]) not in after]
    relevant = [g for g in new_gaps if touched & set(g["entities"])]

    if relevant:
        print("\n  New gaps on what you changed:")
        for g in relevant:
            print(f"    {g['code']}  {g['message']}")
            if g["action"]:
                print(f"           → {g['action']}")
    other_new = [g for g in new_gaps if g not in relevant]
    if other_new:
        print(f"\n  {len(other_new)} other new gap(s) — run --check to read them.")
    if gone_gaps:
        print(f"\n  Closed since the last build ({len(gone_gaps)}):")
        for g in gone_gaps[:12]:
            print(f"    {g['code']}  {g['message']}")
        if len(gone_gaps) > 12:
            print(f"    … {len(gone_gaps) - 12} more")
    if not added and not removed and not changed:
        print("  Nothing the analysis reads has changed.")

    files = git_changed_files()
    if files:
        rel_to_entities: dict[str, list[str]] = {}
        for kind, key in ENTITY_KEYS.items():
            for item in ds.get(kind, []):
                rel = item.get("rel") or item.get("where") or ""
                if rel:
                    rel_to_entities.setdefault(rel, []).append(str(item.get(key, "")))
        silent = [f for f in files if not (set(rel_to_entities.get(f, [])) & touched)]
        if silent:
            print(f"\n  Edited but unchanged to the analysis ({len(silent)}): prose only —")
            print("    " + ", ".join(silent[:8]) + (" …" if len(silent) > 8 else ""))
    print()
    return 1 if counts["errors"] else 0


# --- --what-if: a question about a Condition, answered by the same analysis ---------------


def parse_hypothesis(expressions: list[str]) -> dict:
    """`flag:x`, `flag:x=2`, `event:y`, or several of them. Raises ValueError with a readable note."""
    hypothesis: dict = {"flags": {}, "events": []}
    for expression in expressions:
        for part in expression.split(","):
            part = part.strip()
            if not part:
                continue
            kind, _, rest = part.partition(":")
            rest = rest.strip()
            if not rest:
                raise ValueError(f"{part!r} needs a name, e.g. flag:tl_rail_broken=2")
            if kind == "flag":
                name, _, count = rest.partition("=")
                hypothesis["flags"][name.strip()] = int(count) if count.strip() else 1
            elif kind == "event":
                hypothesis["events"].append(rest)
            else:
                raise ValueError(f"{part!r}: use flag:<name>[=<count>] or event:<id>")
    return hypothesis


def report_what_if(baseline: Campaign, hypothetical: Campaign, hypothesis: dict) -> int:
    assumed = []
    for flag, count in hypothesis.get("flags", {}).items():
        if int(count) == 0:
            assumed.append(f"flag {flag} never happens")
        else:
            assumed.append(f"flag {flag}" + (f" set {count}×" if int(count) > 1 else " set"))
    for event in hypothesis.get("events", []):
        assumed.append(f"event {event} occurred")
    print(f"\n{baseline.title} — if " + " and ".join(assumed) + ":")

    def delta(before: set, after: set) -> tuple[list[str], list[str]]:
        return sorted(after - before), sorted(before - after)

    opened_modules, closed_modules = delta(
        {m["id"] for m in baseline.modules if m["reachable"]},
        {m["id"] for m in hypothetical.modules if m["reachable"]})
    opened_quests, closed_quests = delta(
        {q["id"] for q in baseline.quests if q["reachable"]},
        {q["id"] for q in hypothetical.quests if q["reachable"]})
    fired, unfired = delta(
        {e["id"] for e in baseline.events if e["id"] in baseline.state.events},
        {e["id"] for e in hypothetical.events if e["id"] in hypothetical.state.events})

    interesting = bool(opened_modules or opened_quests or fired or closed_modules or closed_quests)
    if not interesting:
        print("  Nothing changes: no Module, Quest or event becomes reachable.")
        print("  (The flag may still be read by a gate that is blocked further upstream — run"
              " --check and look for CW016.)")
        return 0
    for label, items, kind in (("Modules that open", opened_modules, "module"),
                               ("Quests that open", opened_quests, "quest"),
                               ("Events that fire", fired, "event")):
        if not items:
            continue
        print(f"  {label} ({len(items)}):")
        for item in items:
            print(f"    + {item}" + (f"   [{kind}]" if kind != "module" else ""))
    for label, items in (("Modules that close", closed_modules), ("Quests that close", closed_quests),
                         ("Events that stop firing", unfired)):
        if items:
            print(f"  {label} ({len(items)}): " + ", ".join(f"- {x}" for x in items))
    return 0


def write_viewer(ds: dict) -> Path:
    """One self-contained page: the template with the dataset embedded, so it opens from file://."""
    template = VIEWER.read_text(encoding="utf-8")
    payload = json.dumps(ds, ensure_ascii=False, sort_keys=False).replace("</", "<\\/")
    world = lint.world_config().title if lint.world_config() else "Campaign"
    html = (template.replace("__DATA_JSON__", payload)
                     .replace("__WORLD__", world))
    out = OUT_DIR / ds["campaign"]["slug"]
    out.mkdir(parents=True, exist_ok=True)
    path = out / "campaign.html"
    path.write_text(html, encoding="utf-8")
    return path


# --- Main ----------------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Build a campaign's dataset and report its gaps.")
    parser.add_argument("--campaign", help="a campaign's slug (folder name) or id; default: all")
    parser.add_argument("--check", action="store_true", help="validate only, write nothing; exit 1 on an ERROR")
    parser.add_argument("--list", action="store_true", help="print acts, Modules, Quests and threads")
    parser.add_argument("--verbose", action="store_true", help="show every gap, not the first 12")
    parser.add_argument("--json", action="store_true", help="print the dataset to stdout")
    parser.add_argument("--brief", action="store_true",
                        help="report what changed since the last build, and what it broke")
    parser.add_argument("--what-if", metavar="EXPR", action="append", default=[],
                        help="flag:<name>[=<count>] or event:<id>; repeatable. Writes nothing.")
    args = parser.parse_args(argv)

    vault = load_vault()
    campaigns = find_campaigns(vault)
    if not campaigns:
        print("no CAMPAIGN block found under campaigns/", file=sys.stderr)
        return 1
    if args.campaign:
        chosen = [c for c in campaigns
                  if args.campaign in (c[0].name, c[1].id, str(c[1].data.get("title", "")))]
        if not chosen:
            print(f"no campaign matches {args.campaign!r}; known: "
                  + ", ".join(f"{f.name} ({e.id})" for f, e in campaigns), file=sys.stderr)
            return 1
        campaigns = chosen

    hypothesis: dict | None = None
    if args.what_if:
        try:
            hypothesis = parse_hypothesis(args.what_if)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if len(campaigns) > 1 and not args.campaign:
            print("--what-if answers a question about one campaign: name it with --campaign.",
                  file=sys.stderr)
            return 2

    status = 0
    for folder, ent in campaigns:
        if hypothesis is not None:
            baseline = build_one(vault, folder, ent)
            hypothetical = Campaign(vault, folder, ent, hypothesis=hypothesis)
            status = max(status, report_what_if(baseline, hypothetical, hypothesis))
            continue
        if args.brief:
            previous_path = OUT_DIR / folder.name / "campaign.json"
            previous = None
            if previous_path.exists():
                try:
                    previous = json.loads(previous_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    previous = None
            campaign = build_one(vault, folder, ent)
            ds = campaign.dataset()
            status = max(status, report_brief(ds, previous))
            write_dataset(ds)   # so the next --brief compares against this one
            write_viewer(ds)
            continue
        campaign = build_one(vault, folder, ent)
        ds = campaign.dataset()
        if args.json:
            print(json.dumps(ds, indent=1, ensure_ascii=False))
        elif args.list:
            report_list(ds)
        elif args.check:
            status = max(status, report_check(ds, args.verbose))
        else:
            path = write_dataset(ds)
            page = write_viewer(ds)
            print(f"{ds['campaign']['title']}: {ds['counts']['modules']} Modules, "
                  f"{ds['counts']['quests']} Quests, {ds['counts']['wants']} Wants, "
                  f"{ds['counts']['gaps']} gap(s)\n  -> {relpath(path)}\n  -> {relpath(page)}")
            status = max(status, 1 if ds["counts"]["errors"] else 0)
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
