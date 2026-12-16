#!/usr/bin/env python3
"""Tests for make_campaign.py (Step 18a). Run: python3 tools/test_make_campaign.py

Hermetic fixtures for the parser, the may-analysis and every gap code, plus one integration pass
over the real vault: both campaigns must build, with no ERROR and no unknown gap code.

The fixtures are written as notes rather than as objects, because what is under test is the reading
of notes. `Fixture.note()` builds a `lint.Note` without touching the filesystem; the acts sidecar
and the scenarios do need a directory, so `Fixture.build()` takes a tmp path.
"""

import atexit
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import lint  # noqa: E402
import make_campaign as mc  # noqa: E402


# --- Fixture plumbing -------------------------------------------------------------------


_TEMPS: list[tempfile.TemporaryDirectory] = []
atexit.register(lambda: [t.cleanup() for t in _TEMPS])


def note(rel: str, text: str) -> lint.Note:
    fm, raw, start = lint.parse_frontmatter(text)
    n = lint.Note(path=Path(rel), rel=rel, text=text, fm=fm, fm_raw=raw, body_start=start,
                  has_fm=bool(fm))
    n.blocks = list(lint.fenced_blocks(text.split("\n")))
    return n


def prose(rel: str, *blocks: str, frontmatter: str = "") -> lint.Note:
    lines = ["---", frontmatter.strip() or "id: note_x\nkind: TOPIC\ntitle: X", "---", "", "# X", ""]
    for block in blocks:
        lines += ["```engine", block.strip("\n"), "```", ""]
    return note(rel, "\n".join(lines))


def campaign_block(cid="camp_fixture", modules=("mod_a",), unlocks=None, opening="mod_a") -> str:
    unlocks = unlocks if unlocks is not None else {}
    lines = ["kind: CAMPAIGN", f"id: {cid}", "world_id: world_x", 'title: "Fixture"',
             f"opening_module: {opening}", "start_level: 1", "start_day: 0",
             "start_location: loc_x", "modules: [" + ", ".join(modules) + "]"]
    if unlocks:
        lines.append("unlocks:")
        for key, value in unlocks.items():
            lines.append(f"  {key}: {value}")
    return "\n".join(lines)


def overlay_block(cid="camp_fixture", arms="armed") -> str:
    return "\n".join([
        "kind: CAMPAIGN_OVERLAY", "id: overlay_fixture", f"campaign_id: {cid}", "adds:",
        "  - kind: WORLD_EVENT", "    id: evt_genesis", "    when: { day_reached: 0 }",
        "    then:", f"      - {{ set_flag: {{ flag: {arms} }} }}",
        "    truth: \"The thread is live.\"",
    ])


def module_block(mid="mod_a", title="A", min_level=1, max_level=3) -> str:
    return "\n".join(["kind: MODULE", f"id: {mid}", f'title: "{title}"',
                      f"target_level_min: {min_level}", f"target_level_max: {max_level}",
                      "key_locations: [loc_x]", "key_npcs: []"])


def quest_block(qid="quest_one", title="One", from_want="want_one", gate=None,
                sets=(), resolves=(), milestones=None) -> str:
    lines = ["kind: QUEST", f"id: {qid}", f'title: "{title}"', "_thread: t",
             "giver_npc_id: npc_x", f"from_want: {from_want}", "level_recommendation: 1"]
    if milestones is None:
        milestones = [("ms_go", gate or "{ flag_set: { flag: armed } }", "COMPLETED")]
    lines.append("milestones:")
    for step_id, when, nxt in milestones:
        lines += [f"  - milestone_id: {step_id}", "    type: DIALOGUE",
                  '    description: "Do the thing."', f"    when: {when}",
                  f"    next_milestone: {nxt}"]
    effects = [f"  - {{ set_flag: {{ flag: {flag} }} }}" for flag in sets]
    effects += [f"  - {{ resolve_want: {{ want: {want} }} }}" for want in resolves]
    if effects:
        lines.append("on_complete:")
        lines += effects
    return "\n".join(lines)


def want_block(wid="want_one", thread="t", deadline_sets=(), paths=(), urgent=None) -> str:
    lines = ["kind: WANT", f"id: {wid}", "_thread: t" if thread else "", "_thread: " + thread,
             "npc_id: npc_x", "priority: 1", 'desire: "A thing."', 'stakes: "A cost."',
             f"urgent_when: {urgent or '{ flag_set: { flag: armed } }'}",
             "methods: [PERSUADE]", "forbidden: []"]
    if deadline_sets:
        lines.append("on_deadline:")
        lines += [f"  - {{ set_flag: {{ flag: {flag} }} }}" for flag in deadline_sets]
    if paths:
        lines.append("resolution_paths: [" + ", ".join(paths) + "]")
    return "\n".join(line for line in lines if line.strip())


def event_block(eid="evt_one", thread="t", when="{ flag_set: { flag: armed } }", sets=()) -> str:
    lines = ["kind: WORLD_EVENT", f"id: {eid}", f"_thread: {thread}", "scope: REGIONAL",
             "origin: loc_x", f"when: {when}"]
    if sets:
        lines.append("then:")
        lines += [f"  - {{ set_flag: {{ flag: {flag} }} }}" for flag in sets]
    lines.append('truth: "It happens."')
    return "\n".join(lines)


def thread_card(short="t", tid="thread_x", arms=("armed",), sets=(), reads=()) -> lint.Note:
    iface = "{ class: resolvable, arms: [" + ", ".join(arms) + "], sets: [" + ", ".join(sets) + \
            "], reads: [" + ", ".join(reads) + "] }"
    return note(f"world/plot-web/{short}.md",
                "---\nid: " + tid + "\nkind: THREAD\ntitle: X\nthread: " + short +
                "\ninterface: " + iface + "\n---\n\n# X\n")


class Fixture:
    """Assembles a small campaign out of notes, then builds the dataset for it."""

    def __init__(self):
        self.notes: list[lint.Note] = []
        self.acts: list[str] = []
        self.gates: dict[str, str] = {}
        self.scenarios: list[dict] = []

    def add(self, *notes: lint.Note) -> "Fixture":
        self.notes.extend(notes)
        return self

    def replace(self, rel, *notes) -> "Fixture":
        """Swap the note at `rel` for new ones, keeping the fixture order stable."""
        self.notes = [n for n in self.notes if n.rel != rel]
        return self.add(*notes)

    def act(self, act, title, ordinal, modules, exit_flag="", scale="") -> "Fixture":
        lines = [f"  - act: {act}", f'    title: "{title}"', f"    ordinal: {ordinal}",
                 "    modules: [" + ", ".join(modules) + "]"]
        if exit_flag:
            lines.append(f"    exit_flag: {exit_flag}")
        if scale:
            lines.append(f'    scale: "{scale}"')
        self.acts.extend(lines)
        return self

    def scenario_file(self, name, text) -> "Fixture":
        self.scenarios.append({"raw": text, "filename": name})
        return self

    def gate(self, quest_id, cond) -> "Fixture":
        self.gates[quest_id] = cond
        return self

    def scenario(self, name, quests=(), flags=(), expect_flags=()) -> "Fixture":
        self.scenarios.append({"name": name, "quests": list(quests), "flags": list(flags),
                               "expect_flags": list(expect_flags)})
        return self

    def build(self) -> mc.Campaign:
        vault = mc.Vault(self.notes)
        self.tmp = tempfile.TemporaryDirectory()
        _TEMPS.append(self.tmp)
        folder = Path(self.tmp.name) / "fixture-campaign"
        folder.mkdir()
        if self.acts:
            (folder / "campaign-structure.yaml").write_text(
                "campaign: camp_fixture\nacts:\n" + "\n".join(self.acts) + "\n", encoding="utf-8")
        if self.gates:
            (folder / "scenarios").mkdir()
            (folder / "scenarios" / "fixture-quest-gates.yaml").write_text(
                "".join(f"{q}: {cond}\n" for q, cond in self.gates.items()), encoding="utf-8")
        if self.scenarios:
            (folder / "scenarios").mkdir(exist_ok=True)
            for i, scenario in enumerate(self.scenarios):
                if "raw" in scenario:
                    (folder / "scenarios" / scenario["filename"]).write_text(scenario["raw"],
                                                                            encoding="utf-8")
                    continue
                lines = [f'name: "{scenario["name"]}"', "campaign: camp_fixture", "run_days: 10",
                         "actions:"]
                for quest in scenario["quests"]:
                    lines.append(f"  - {{ day: 1, quest: {quest} }}")
                for flag in scenario["flags"]:
                    lines.append(f"  - {{ day: 1, flag: {flag} }}")
                if scenario["expect_flags"]:
                    lines.append("expect:")
                    lines.append("  flags: [" + ", ".join(scenario["expect_flags"]) + "]")
                (folder / "scenarios" / f"{i:02d}.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
        ent = next(e for e in vault.entities if e.kind == "CAMPAIGN")
        return mc.Campaign(vault, folder, ent)


def base(**kwargs) -> Fixture:
    """A campaign with one Module, one Quest and one armed thread. Every test starts from here."""
    fixture = Fixture()
    fixture.add(
        prose("campaigns/x/camp.md", campaign_block(**kwargs)),
        prose("campaigns/x/overlay.md", overlay_block()),
        prose("campaigns/x/mod-a.md", module_block(),
              quest_block(qid="quest_one", sets=["outcome_a"], resolves=["want_one"])),
        prose("world/npcs/npc.md", want_block(deadline_sets=["want_one_due"])),
        thread_card(),
    )
    return fixture


def codes(campaign: mc.Campaign) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for g in campaign.gaps:
        out.setdefault(g["code"], []).append(g)
    return out


def layers_codes(campaign) -> set[str]:
    return set(codes(campaign))


# --- Reading -----------------------------------------------------------------------------


class Reading(unittest.TestCase):
    def test_minimal_campaign_parses(self):
        c = base().build()
        self.assertEqual([m["id"] for m in c.modules], ["mod_a"])
        self.assertEqual([q["id"] for q in c.quests], ["quest_one"])
        self.assertEqual(c.quests[0]["module"], "mod_a")
        self.assertIn("outcome_a", c.flags)
        self.assertTrue(c.quests[0]["reachable"])

    def test_thread_armed_by_overlay_event(self):
        c = base().build()
        self.assertEqual([t["short"] for t in c.threads], ["t"])
        self.assertEqual(c.threads[0]["armed_by"][0]["kind"], "WORLD_EVENT")

    def test_thread_armed_by_its_own_quest(self):
        # The Tallyman's hunt goes live when the party names him, not at day 0.
        fixture = Fixture()
        fixture.add(
            prose("campaigns/x/camp.md", campaign_block()),
            prose("campaigns/x/mod-a.md", module_block(),
                  quest_block(qid="quest_one", sets=["armed"], gate="{ day_reached: 0 }")),
            thread_card(),
        )
        c = fixture.build()
        self.assertEqual([t["short"] for t in c.threads], ["t"])
        self.assertEqual(c.threads[0]["armed_by"][0]["kind"], "QUEST")

    def test_blocks_in_a_thread_card_belong_to_that_thread(self):
        fixture = Fixture()
        fixture.add(
            prose("campaigns/x/camp.md", campaign_block()),
            prose("campaigns/x/mod-a.md", module_block(), quest_block()),
            prose("world/plot-web/t.md", event_block(eid="evt_armed", sets=[]),
                  event_block(eid="evt_stage", when="{ flag_set: { flag: armed } }",
                              sets=["stage_one"])),
            thread_card(),
        )
        c = fixture.build()
        self.assertTrue(any(e["id"] == "evt_stage" and e["thread"] == "t" for e in c.events))

    def test_draft_blocks_are_not_structure(self):
        fixture = Fixture()
        fixture.add(
            prose("campaigns/x/camp.md", campaign_block()),
            prose("campaigns/x/mod-a.md", module_block(), quest_block()),
            note("world/npcs/draft.md",
                 "---\nid: npc_x\nkind: NPC\ntitle: X\n---\n\n# X\n\n```engine-example\n"
                 "kind: WANT\nid: want_draft\nnpc_id: npc_x\n```\n"),
            thread_card(),
        )
        c = fixture.build()
        self.assertEqual(c.vault.draft_blocks, 1)
        self.assertFalse(any(w["id"] == "want_draft" for w in c.wants))


# --- Acts --------------------------------------------------------------------------------


class Acts(unittest.TestCase):
    def test_sidecar_assigns_acts_and_orders(self):
        c = base().act("a1", "One", 1, ["mod_a"], exit_flag="done_a").build()
        self.assertEqual(c.acts[0]["title"], "One")
        self.assertEqual(c.modules[0]["act"], "a1")
        self.assertEqual(c.quests[0]["act"], "a1")

    def test_missing_sidecar_warns_once_and_still_builds(self):
        c = base().build()
        self.assertIn("CW013", layers_codes(c))
        self.assertEqual(len(codes(c)["CW013"]), 1)
        self.assertEqual(c.acts, [])
        self.assertEqual(c.modules[0]["act"], "")

    def test_exit_flag_not_read_by_the_next_act(self):
        fixture = base(modules=("mod_a", "mod_b"),
                       unlocks={"mod_b": "{ flag_set: { flag: something_else } }"})
        fixture.add(prose("campaigns/x/mod-b.md", module_block("mod_b", "B")))
        fixture.act("a1", "One", 1, ["mod_a"], exit_flag="done_a")
        fixture.act("a2", "Two", 2, ["mod_b"])
        c = fixture.build()
        self.assertIn("done_a", codes(c)["CW007"][0]["message"])

    def test_level_band_gap(self):
        fixture = base(modules=("mod_a", "mod_b"), unlocks={"mod_b": "{ flag_set: { flag: armed } }"})
        fixture.add(prose("campaigns/x/mod-b.md", module_block("mod_b", "B", min_level=9, max_level=12)))
        fixture.act("a1", "One", 1, ["mod_a"])
        fixture.act("a2", "Two", 2, ["mod_b"])
        c = fixture.build()
        self.assertIn("CW014", layers_codes(c))


# --- The may-analysis --------------------------------------------------------------------


class Analysis(unittest.TestCase):
    def test_ladder_opens_through_a_flag_set_by_a_quest(self):
        fixture = base(modules=("mod_a", "mod_b"),
                       unlocks={"mod_b": "{ flag_set: { flag: outcome_a } }"})
        fixture.add(prose("campaigns/x/mod-b.md", module_block("mod_b", "B"),
                          quest_block("quest_two", "Two", gate="{ flag_set: { flag: outcome_a } }")))
        c = fixture.build()
        self.assertTrue(all(m["reachable"] for m in c.modules))
        self.assertTrue(all(q["reachable"] for q in c.quests))

    def test_module_unreachable_when_its_gate_flag_is_never_set(self):
        fixture = base(modules=("mod_a", "mod_b"),
                       unlocks={"mod_b": "{ flag_set: { flag: never_set } }"})
        fixture.add(prose("campaigns/x/mod-b.md", module_block("mod_b", "B"),
                          quest_block("quest_two", "Two")))
        c = fixture.build()
        self.assertFalse([m for m in c.modules if m["id"] == "mod_b"][0]["reachable"])
        self.assertIn("CW001", layers_codes(c))
        self.assertIn("never_set", codes(c)["CW001"][0]["message"])

    def test_flag_set_only_by_an_unreachable_quest_is_cw016_not_cw001(self):
        fixture = base(modules=("mod_a", "mod_b", "mod_c"),
                       unlocks={"mod_b": "{ flag_set: { flag: never_set } }",
                                "mod_c": "{ flag_set: { flag: deep_flag } }"})
        fixture.add(
            prose("campaigns/x/mod-b.md", module_block("mod_b", "B"),
                  quest_block("quest_two", "Two", sets=["deep_flag"])),
            prose("campaigns/x/mod-c.md", module_block("mod_c", "C")),
        )
        c = fixture.build()
        found = codes(c)
        # deep_flag has a setter (an unreachable Quest) -> CW016, naming the upstream break;
        # never_set has none at all -> CW001. Two different jobs, two different messages.
        self.assertIn("deep_flag", found["CW016"][0]["message"])
        self.assertIn("never_set", found["CW001"][0]["message"])

    def test_flag_count_needs_enough_sources(self):
        fixture = base(modules=("mod_a", "mod_b"),
                       unlocks={"mod_b": "{ flag_count_gte: { flag: counted, count: 2 } }"})
        fixture.add(
            prose("campaigns/x/mod-b.md", module_block("mod_b", "B")),
            prose("world/npcs/npc2.md", want_block("want_two", deadline_sets=["counted"])),
            prose("world/npcs/npc3.md", want_block("want_three", deadline_sets=["counted"])),
        )
        c = fixture.build()
        self.assertTrue([m for m in c.modules if m["id"] == "mod_b"][0]["reachable"])

        one = Fixture()
        one.add(
            prose("campaigns/x/camp.md", campaign_block(modules=("mod_a", "mod_b"),
                                                        unlocks={"mod_b": "{ flag_count_gte: { flag: counted, count: 3 } }"})),
            prose("campaigns/x/mod-a.md", module_block(), quest_block()),
            prose("campaigns/x/mod-b.md", module_block("mod_b", "B")),
            prose("world/npcs/npc2.md", want_block("want_two", deadline_sets=["counted"])),
            thread_card(),
        )
        c2 = one.build()
        self.assertFalse([m for m in c2.modules if m["id"] == "mod_b"][0]["reachable"])

    def test_quest_gate_uses_the_sidecar_when_present(self):
        fixture = base().gate("quest_one", "{ flag_set: { flag: armed } }")
        c = fixture.build()
        self.assertTrue(c.quests[0]["reachable"])

        blocked = Fixture()
        blocked.add(
            prose("campaigns/x/camp.md", campaign_block()),
            prose("campaigns/x/mod-a.md", module_block(), quest_block()),
            thread_card(),
        ).gate("quest_one", "{ flag_set: { flag: never_set } }")
        c2 = blocked.build()
        self.assertFalse(c2.quests[0]["reachable"])
        self.assertIn("CW003", layers_codes(c2))

    def test_not_of_an_inevitable_flag_is_impossible(self):
        fixture = Fixture()
        fixture.add(
            prose("campaigns/x/camp.md", campaign_block(modules=("mod_a", "mod_b"),
                                                       unlocks={"mod_b": "{ not: { flag_set: { flag: genesis } } }"})),
            prose("campaigns/x/overlay.md",
                  "kind: CAMPAIGN_OVERLAY\nid: overlay_x\ncampaign_id: camp_fixture\nadds:\n"
                  "  - kind: WORLD_EVENT\n    id: evt_genesis\n    when: { day_reached: 0 }\n"
                  "    then:\n      - { set_flag: { flag: genesis } }\n    truth: 'x'"),
            prose("campaigns/x/mod-a.md", module_block(), quest_block()),
            prose("campaigns/x/mod-b.md", module_block("mod_b", "B")),
            thread_card(),
        )
        c = fixture.build()
        self.assertFalse([m for m in c.modules if m["id"] == "mod_b"][0]["reachable"])


# --- Coverage ---------------------------------------------------------------------------


class Coverage(unittest.TestCase):
    def test_deadline_only_want(self):
        fixture = Fixture()
        fixture.add(
            prose("campaigns/x/camp.md", campaign_block()),
            prose("campaigns/x/mod-a.md", module_block(),
                  quest_block(qid="quest_one", from_want="want_other", resolves=["want_other"])),
            prose("world/npcs/npc.md", want_block("want_one", deadline_sets=["due"])),
            thread_card(),
        )
        c = fixture.build()
        want = next(w for w in c.wants if w["id"] == "want_one")
        self.assertFalse(want["resolvable_by"])
        self.assertFalse(want["deadline_only"])

        lonely = Fixture()
        lonely.add(
            prose("campaigns/x/camp.md", campaign_block()),
            prose("campaigns/x/overlay.md", overlay_block()),
            prose("campaigns/x/mod-a.md", module_block(),
                  quest_block(qid="quest_one", from_want="want_one", resolves=["want_one"],
                              gate="{ flag_set: { flag: armed } }")),
            prose("world/npcs/npc.md", want_block("want_one", deadline_sets=["due"])),
            thread_card(),
        ).gate("quest_one", "{ flag_set: { flag: never } }")
        c2 = lonely.build()
        want2 = next(w for w in c2.wants if w["id"] == "want_one")
        self.assertTrue(want2["deadline_only"])
        self.assertIn("CW008", layers_codes(c2))

    def test_scenario_coverage_and_unknown_ids(self):
        fixture = base().scenario("one", quests=["quest_one"], expect_flags=["noddy"])
        c = fixture.build()
        found = codes(c)
        self.assertNotIn("CW009", found)
        messages = " ".join(g["message"] for g in found.get("CW010", []))
        self.assertIn("noddy", messages)

    def test_quest_without_a_scenario(self):
        c = base().build()
        self.assertIn("CW009", layers_codes(c))

    def test_quest_without_an_availability_gate(self):
        c = base().build()
        self.assertIn("CW005", layers_codes(c))

    def test_quest_not_in_its_wants_resolution_paths(self):
        fixture = Fixture()
        fixture.add(
            prose("campaigns/x/camp.md", campaign_block()),
            prose("campaigns/x/mod-a.md", module_block(),
                  quest_block(qid="quest_one", from_want="want_one", resolves=["want_one"])),
            prose("world/npcs/npc.md", want_block("want_one", paths=["quest_somewhere_else"])),
            thread_card(),
        )
        c = fixture.build()
        self.assertIn("CW015", layers_codes(c))


# --- Structure checks -------------------------------------------------------------------


class Structure(unittest.TestCase):
    def test_module_without_an_unlock(self):
        c = base(modules=("mod_a", "mod_b")).add(
            prose("campaigns/x/mod-b.md", module_block("mod_b", "B"))).build()
        self.assertIn("CW002", layers_codes(c))

    def test_orphan_milestone_and_missing_completion(self):
        fixture = base()
        fixture.replace("campaigns/x/mod-a.md", prose("campaigns/x/mod-a.md", module_block(),
                                 quest_block(qid="quest_one", milestones=[
                                     ("ms_a", "{ flag_set: { flag: armed } }", "ms_nowhere"),
                                     ("ms_b", "{ flag_set: { flag: armed } }", "ms_c"),
                                     ("ms_c", "{ flag_set: { flag: armed } }", "ms_b"),
                                 ])))
        c = fixture.build()
        messages = " ".join(g["message"] for g in codes(c)["CW004"])
        self.assertIn("ms_nowhere", messages)
        self.assertIn("COMPLETED", messages)

    def test_flag_only_a_draft_sets_is_cw017(self):
        fixture = Fixture()
        fixture.add(
            prose("campaigns/x/camp.md", campaign_block(modules=("mod_a", "mod_b"),
                                                       unlocks={"mod_b": "{ flag_set: { flag: drafted } }"})),
            prose("campaigns/x/mod-a.md", module_block(), quest_block(gate="{ day_reached: 0 }")),
            prose("campaigns/x/mod-b.md", module_block("mod_b", "B")),
            note("world/npcs/draft.md",
                 "---\nid: npc_x\nkind: NPC\ntitle: X\n---\n\n# X\n\n```engine-example\n"
                 "kind: WANT\nid: want_draft\nnpc_id: npc_x\non_deadline:\n"
                 "  - { set_flag: { flag: drafted } }\n```\n"),
        )
        c = fixture.build()
        found = codes(c)
        self.assertIn("CW017", found)
        self.assertNotIn("CW001", found)

    def test_layer_crossing_without_a_thread_claim(self):
        fixture = base()
        fixture.add(prose("world/plot-web/t.md", event_block(eid="evt_uses", sets=[],
                                                             when="{ flag_set: { flag: outcome_a } }")))
        c = fixture.build()
        self.assertIn("outcome_a", [g["entities"][0] for g in codes(c)["CW012"]])

    def test_layer_crossing_claimed_by_the_card_is_clean(self):
        fixture = base()
        fixture.add(prose("world/plot-web/t.md",
                          event_block(eid="evt_uses", sets=[], when="{ flag_set: { flag: outcome_a } }")),
                    thread_card(reads=["outcome_a"]))
        c = fixture.build()
        self.assertNotIn("outcome_a", [g["entities"][0] for g in codes(c).get("CW012", [])])

    def test_campaign_internal_flag_needs_no_thread_claim(self):
        # outcome_a is set by a Quest and read by a Quest: no thread interface is involved.
        c = base(modules=("mod_a", "mod_b"),
                 unlocks={"mod_b": "{ flag_set: { flag: outcome_a } }"}).add(
            prose("campaigns/x/mod-b.md", module_block("mod_b", "B"),
                  quest_block("quest_two", "Two", gate="{ flag_set: { flag: outcome_a } }"))).build()
        self.assertNotIn("CW012", layers_codes(c))


# --- The viewer's data --------------------------------------------------------------------


class ViewerData(unittest.TestCase):
    def two_act_fixture(self):
        fixture = base(modules=("mod_a", "mod_b"),
                       unlocks={"mod_b": "{ flag_set: { flag: outcome_a } }"})
        fixture.add(prose("campaigns/x/mod-b.md", module_block("mod_b", "B"),
                          quest_block("quest_two", "Two", gate="{ flag_set: { flag: outcome_a } }")))
        fixture.act("a1", "One", 1, ["mod_a"], exit_flag="done_a")
        fixture.act("a2", "Two", 2, ["mod_b"])
        return fixture

    def test_layout_puts_each_module_in_its_act_column(self):
        ds = self.two_act_fixture().build().dataset()
        layout = ds["layout"]
        columns = {c["id"]: c for c in layout["columns"]}
        self.assertIn("a1", columns)
        self.assertIn("a2", columns)
        node_a = next(n for n in layout["nodes"] if n["ref"] == "mod_a")
        node_b = next(n for n in layout["nodes"] if n["ref"] == "mod_b")
        self.assertEqual(node_a["column"], "a1")
        self.assertEqual(node_b["column"], "a2")
        self.assertLess(node_a["x"], node_b["x"])

    def test_layout_edges_run_from_the_flag_setter(self):
        ds = self.two_act_fixture().build().dataset()
        edges = ds["layout"]["edges"]
        self.assertTrue(edges, "the gate on outcome_a should draw an edge")
        edge = edges[0]
        self.assertEqual(edge["from"], "mod:mod_a")   # the Quest that sets it lives here
        self.assertEqual(edge["to"], "mod:mod_b")
        self.assertEqual(edge["flags"], ["outcome_a"])

    def test_layout_is_deterministic(self):
        first = json.dumps(self.two_act_fixture().build().dataset()["layout"], sort_keys=True)
        second = json.dumps(self.two_act_fixture().build().dataset()["layout"], sort_keys=True)
        self.assertEqual(first, second)

    def test_layout_has_a_level_band_per_act(self):
        bands = self.two_act_fixture().build().dataset()["layout"]["bands"]
        self.assertEqual([b["act"] for b in bands], ["a1", "a2"])

    def test_a_campaign_with_no_acts_still_lays_out(self):
        ds = base().build().dataset()
        columns = [c["id"] for c in ds["layout"]["columns"]]
        self.assertEqual(columns[-1], "__none", "with no sidecar the Modules fall into one column")
        self.assertIn("__campaign", columns, "the arming event still gets its rail")
        self.assertTrue(ds["layout"]["nodes"])

    def test_index_links_scenarios_gaps_and_wants(self):
        ds = base().scenario("one", quests=["quest_one"]).build().dataset()
        index = ds["index"]
        self.assertEqual(len(index["scenarios_by_quest"]["quest_one"]), 1)
        self.assertIn("mod_a", index["scenarios_by_module"])
        self.assertIn("want_one", index["wants_by_module"]["mod_a"])
        codes = [g["code"] for g in index["gaps_by_entity"].get("quest_one", [])]
        self.assertIn("CW005", codes)

    def test_viewer_does_not_capture_the_pointer(self):
        """A regression guard with a name: `svg.setPointerCapture` on pointerdown retargets the
        pointer events to the <svg>, so the click never reached a Module node and the ladder could
        not be opened. Panning listens on the window instead."""
        template = mc.VIEWER.read_text(encoding="utf-8")
        self.assertNotIn(".setPointerCapture(", template)
        self.assertIn("view.suppressClick", template)

    def test_viewer_routes_scenarios_and_types_its_breadcrumbs(self):
        template = mc.VIEWER.read_text(encoding="utf-8")
        for needle in ('kind === "scenario"', 'hash === "scenarios"', 'function renderScenario(',
                       'function pathBox(', 'function crumb(', 'class: "cb cb-'):
            self.assertIn(needle, template)
        # the old untyped breadcrumb helper must not come back
        self.assertNotIn("function crumbs(", template)

    def test_viewer_carries_the_referrer_in_the_route(self):
        """A scenario has no data-derived parent, so the route says where you came from:
        `#scenario:<slug>?from=quest:<id>`, and the trail is built from it."""
        template = mc.VIEWER.read_text(encoding="utf-8")
        for needle in ("?from=", "function ref(", "function pageTrail(", "function parentChain(",
                       "currentRef"):
            self.assertIn(needle, template)
        # every entity page sets currentRef, or its links cannot carry it
        for render in ("renderModule", "renderQuest", "renderFlag", "renderWant", "renderEvent",
                       "renderThread", "renderAct", "renderScenario"):
            body = template[template.index("function " + render + "("):]
            body = body[:body.index("\n  }\n")]
            self.assertIn("currentRef", body, render + " does not set currentRef")

    def test_scenario_path_numbers_visits_not_modules(self):
        """A Module can be reached twice (the playthrough returns to the Quay-boy on day 10), so the
        markers are per visit; numbering per Module would have stacked two numbers on one point."""
        template = mc.VIEWER.read_text(encoding="utf-8")
        self.assertIn("visitsByModule", template)
        self.assertIn('class: "path-hint"', template)
        self.assertIn("the order the scenario reaches each Module", template)

    def test_viewer_legend_is_one_item_per_line(self):
        template = mc.VIEWER.read_text(encoding="utf-8")
        legend = template[template.index('document.getElementById("legend").innerHTML'):]
        legend = legend[:legend.index(".join(")]
        self.assertEqual(legend.count("<div>"), 7)

    def test_viewer_embeds_the_dataset_and_the_template(self):
        ds = base().build().dataset()
        with tempfile.TemporaryDirectory() as tmp:
            old = mc.OUT_DIR
            mc.OUT_DIR = Path(tmp)
            try:
                path = mc.write_viewer(ds)
            finally:
                mc.OUT_DIR = old
            html = path.read_text(encoding="utf-8")
        self.assertIn('id="data"', html)
        self.assertIn(ds["campaign"]["id"], html)
        self.assertNotIn("__DATA_JSON__", html)
        self.assertIn('"#flag:"', html)  # the routing the pages rely on


# --- Scenarios ----------------------------------------------------------------------------


class Scenarios(unittest.TestCase):
    def rich(self):
        fixture = base()
        fixture.scenario_file("01-one.yaml", "\n".join([
            'name: "Walk it"',
            "campaign: camp_fixture",
            "run_days: 30",
            "inputs:",
            "  - { day: 0, set_flag: armed }",
            "actions:",
            "  - { day: 3, quest: quest_one }",
            "  - { day: 5, kill: npc_x }",
            "  - { day: 9, quest: quest_one, moves: [{ npc: npc_x, to: loc_y }] }",
            "expect:",
            "  flags: [outcome_a]",
            "  modules: [mod_a]",
            "  fired_between:",
            "    evt_x: [3, 5]",
            "  not_flags: [outcome_b]",
            "  rejected: [quest_never]",
        ]))
        return fixture.build()

    def test_actions_and_days(self):
        c = self.rich()
        scenario = c.scenarios[0]
        self.assertEqual(len(scenario["actions"]), 3)
        self.assertEqual([a["day"] for a in scenario["actions"]], [3, 5, 9])
        self.assertEqual(scenario["kills"], ["npc_x"])
        self.assertEqual(scenario["max_action_day"], 9)

    def test_expect_is_read(self):
        scenario = self.rich().scenarios[0]
        self.assertEqual(scenario["expect_flags"], ["outcome_a"])
        self.assertEqual(scenario["expect_modules"], ["mod_a"])
        self.assertEqual(scenario["expect_not_flags"], ["outcome_b"])
        self.assertEqual(scenario["expect_rejected"], ["quest_never"])
        self.assertEqual(scenario["expect_fired_between"], {"evt_x": [3, 5]})

    def test_visits_are_the_modules_in_the_order_walked(self):
        scenario = self.rich().scenarios[0]
        self.assertEqual([v["module"] for v in scenario["visits"]], ["mod_a"])
        self.assertEqual(scenario["visits"][0]["day"], 3)
        self.assertEqual(scenario["visits"][0]["quests"], ["quest_one", "quest_one"])

    def test_inputs_are_kept(self):
        self.assertTrue(self.rich().scenarios[0]["inputs"])

    def test_a_scenario_is_not_a_victim_of_the_quest_gates_file(self):
        # the sidecar is skipped by name, and never becomes a scenario
        fixture = base().gate("quest_one", "{ flag_set: { flag: armed } }")
        c = fixture.build()
        self.assertEqual(c.scenarios, [])

    def test_index_carries_quest_days_and_coverage(self):
        ds = self.rich().dataset()
        index = ds["index"]
        self.assertEqual(index["quest_days"]["quest_one"][0]["day"], 3)
        self.assertIn("mod_a", index["scenarios_by_module"])
        self.assertEqual(index["scenario_coverage"]["mod_a"], 1)

    def test_module_code_is_the_ladder_position(self):
        fixture = base(modules=("mod_a", "mod_b"), unlocks={"mod_b": "{ flag_set: { flag: armed } }"})
        fixture.add(prose("campaigns/x/mod-b.md", module_block("mod_b", "B")))
        fixture.act("a1", "One", 1, ["mod_a"])
        fixture.act("a2", "Two", 2, ["mod_b"])
        ds = fixture.build().dataset()
        codes = {m["id"]: m["code"] for m in ds["modules"]}
        self.assertEqual(codes, {"mod_a": "1.1", "mod_b": "2.1"})


# --- --brief and --what-if ----------------------------------------------------------------


class BriefAndWhatIf(unittest.TestCase):
    def brief(self, previous, current) -> str:
        import contextlib
        import io
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            mc.report_brief(current, previous)
        return buffer.getvalue()

    def test_first_build_says_so(self):
        text = self.brief(None, base().build().dataset())
        self.assertIn("no previous build", text)

    def test_unchanged_campaign_says_nothing_changed(self):
        ds = base().build().dataset()
        text = self.brief(ds, base().build().dataset())
        self.assertIn("Nothing the analysis reads has changed", text)

    def test_a_changed_quest_is_named_with_its_new_gap(self):
        before = base().build().dataset()
        after = base().gate("quest_one", "{ flag_set: { flag: never_set } }").build().dataset()
        text = self.brief(before, after)
        self.assertIn("changed", text)
        self.assertIn("~quest_one", text)
        self.assertIn("New gaps on what you changed", text)
        self.assertIn("CW003", text)

    def test_a_closed_gap_is_reported(self):
        before = base().build().dataset()
        after = base().scenario("one", quests=["quest_one"]).gate(
            "quest_one", "{ flag_set: { flag: armed } }").build().dataset()
        text = self.brief(before, after)
        self.assertIn("Closed since the last build", text)
        self.assertIn("CW005", text)

    def test_added_and_removed_entities_are_named(self):
        before = base().build().dataset()
        fixture = base(modules=("mod_a", "mod_b"), unlocks={"mod_b": "{ flag_set: { flag: armed } }"})
        fixture.add(prose("campaigns/x/mod-b.md", module_block("mod_b", "B")))
        after = fixture.build().dataset()
        text = self.brief(before, after)
        self.assertIn("+mod_b", text)

    def test_what_if_opens_a_module(self):
        import contextlib
        import io
        fixture = base(modules=("mod_a", "mod_b"),
                       unlocks={"mod_b": "{ flag_set: { flag: never_set } }"})
        fixture.add(prose("campaigns/x/mod-b.md", module_block("mod_b", "B"),
                          quest_block("quest_two", "Two")))
        vault = mc.Vault(fixture.notes)
        folder = Path("campaigns/fixture")
        ent = next(e for e in vault.entities if e.kind == "CAMPAIGN")
        # the fixture's sidecar/scenario dirs are only needed by `build`, not by the analysis
        baseline = mc.Campaign(vault, folder, ent)
        hypothetical = mc.Campaign(vault, folder, ent, hypothesis={"flags": {"never_set": 1}})
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            mc.report_what_if(baseline, hypothetical, {"flags": {"never_set": 1}})
        text = buffer.getvalue()
        self.assertIn("Modules that open", text)
        self.assertIn("mod_b", text)

    def test_what_if_with_nothing_to_say(self):
        import contextlib
        import io
        vault = mc.Vault(base().notes)
        ent = next(e for e in vault.entities if e.kind == "CAMPAIGN")
        baseline = mc.Campaign(vault, Path("campaigns/fixture"), ent)
        hypothetical = mc.Campaign(vault, Path("campaigns/fixture"), ent,
                                   hypothesis={"flags": {"unrelated": 1}})
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            mc.report_what_if(baseline, hypothetical, {"flags": {"unrelated": 1}})
        self.assertIn("Nothing changes", buffer.getvalue())

    def test_parse_hypothesis(self):
        self.assertEqual(mc.parse_hypothesis(["flag:a", "flag:b=3", "event:evt_x"]),
                         {"flags": {"a": 1, "b": 3}, "events": ["evt_x"]})
        self.assertEqual(mc.parse_hypothesis(["flag:a, flag:b"]),
                         {"flags": {"a": 1, "b": 1}, "events": []})
        with self.assertRaises(ValueError):
            mc.parse_hypothesis(["flag:"])
        with self.assertRaises(ValueError):
            mc.parse_hypothesis(["nonsense:x"])


# --- The real vault ---------------------------------------------------------------------


VAULT = (HERE.parent / "world.config.yaml").exists()


@unittest.skipUnless(VAULT, "a world vault (the tool is tested where it runs)")
class RealVault(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vault = mc.load_vault()
        cls.campaigns = [mc.build_one(cls.vault, folder, ent)
                         for folder, ent in mc.find_campaigns(cls.vault)]

    def test_both_campaigns_build_without_an_error(self):
        self.assertGreaterEqual(len(self.campaigns), 2)
        for campaign in self.campaigns:
            ds = campaign.dataset()
            self.assertEqual(ds["counts"]["errors"], 0, f"{ds['campaign']['slug']} has an ERROR gap")
            self.assertGreater(ds["counts"]["modules"], 0)
            self.assertGreater(ds["counts"]["reachable_quests"], 0)

    def test_every_drawn_entity_has_a_note(self):
        for campaign in self.campaigns:
            ds = campaign.dataset()
            rels = {n.rel for n in self.vault.notes}
            for key in ("modules", "quests"):
                for item in ds[key]:
                    self.assertIn(item["rel"], rels, f"{item['id']} has no note")

    def test_every_gap_code_has_an_action(self):
        seen = set()
        for campaign in self.campaigns:
            seen.update(g["code"] for g in campaign.gaps)
        for code in seen:
            self.assertIn(code, mc.ACTION_FOR, f"{code} has no action sentence")
        self.assertTrue(seen, "expected the real vault to produce some gaps")

    def test_dataset_is_deterministic(self):
        first = [json.dumps(c.dataset(), sort_keys=True) for c in self.campaigns]
        second = [json.dumps(mc.build_one(self.vault, folder, ent).dataset(), sort_keys=True)
                  for folder, ent in mc.find_campaigns(self.vault)]
        self.assertEqual(first, second)

    def test_the_ledger_reads_its_five_acts(self):
        ledger = next(c for c in self.campaigns if c.id == "camp_the_tallymans_ledger")
        ds = ledger.dataset()
        self.assertEqual([a["act"] for a in ds["acts"]], ["a1", "a2", "a3", "a4", "a5"])
        self.assertEqual(len(ds["acts"]), 5)
        assigned = [m for m in ds["modules"] if m["act"]]
        self.assertEqual(len(assigned), len(ds["modules"]), "every Module belongs to an act")
        columns = {c["id"] for c in ds["layout"]["columns"]}
        self.assertNotIn("__none", columns)

    def test_the_ledger_reads_its_ladder(self):
        ledger = next(c for c in self.campaigns if c.id == "camp_the_tallymans_ledger")
        ds = ledger.dataset()
        self.assertEqual(ds["counts"]["modules"], 24)
        self.assertEqual(ds["counts"]["quests"], 48)
        self.assertGreaterEqual(ds["counts"]["reachable_quests"], 44)


if __name__ == "__main__":
    unittest.main(verbosity=2)
