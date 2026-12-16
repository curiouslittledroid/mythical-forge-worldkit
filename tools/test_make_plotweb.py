#!/usr/bin/env python3
"""Tests for make_plotweb.py. Run: python3 tools/test_make_plotweb.py

Hermetic fixtures for the flow-mapping reader, the state-graph table and the coupling rules,
plus one integration pass against the real vault (read-only).
"""

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import lint                      # noqa: E402
import make_plotweb as mp        # noqa: E402


def fixture_note(text: str) -> lint.Note:
    fm, raw, start = lint.parse_frontmatter(text)
    n = lint.Note(path=Path("fixture.md"), rel="fixture.md", text=text,
                  fm=fm, fm_raw=raw, body_start=start, has_fm=bool(fm))
    n.blocks = []
    return n


def card(interface: str, body: str = "") -> lint.Note:
    return fixture_note("---\nid: thread_x\nkind: THREAD\ntitle: X\n" + interface + "\n---\n\n"
                        "# X\n\n**Summary:** a thread.\n\n" + body)


STATE_GRAPH = """## The state graph

| State | Entered when (event) | What changes | Exits |
|---|---|---|---|
| **S0 Watched** | the Campaign sets `x_armed` | a Want starts | S1, or Fell removed |
| **S1 Waking** | `evt_x_wakes` | rumour | S2 |
| **S2 Snatch** | `evt_x_snatch`: the deadline passes | the agent arrives | Taken, Hidden, or Dead |
| **Taken** | `evt_x_taken` | `x_taken` | S3 |
| **Reprieve 1** *(`x` output)* | `quest_x_move` | the hunt restarts | Hunted 1 or Reprieve 1 |
| **Hunted 1** | `evt_x_hunt` | it closes | Cornered |
| **Cornered** *terminal* | `evt_x_cornered` | the guard ends | *terminal for this candidate* |
| **Hop** | `evt_x_hop`: pressure | he moves | the next hop, a terminal |
| **Programme ended** *(resolvable)* | `evt_x_ended` | the Fact is revealed | *terminal for the programme* |
"""


class FlowMap(unittest.TestCase):
    def test_inline_mapping_kept_as_string(self):
        """`yaml_subset` refuses flow mappings, so the parser must handle the raw string."""
        n = card("thread: x\ninterface: { class: managed, arms: [x_armed], reads: [], "
                 "sets: [x_a, x_b], inputs_from: [thread_y], outputs_to: [] }")
        iface = mp.parse_flow_map(n.fm["interface"])
        self.assertEqual(iface["class"], ["managed"])
        self.assertEqual(iface["arms"], ["x_armed"])
        self.assertEqual(iface["sets"], ["x_a", "x_b"])
        self.assertEqual(iface["inputs_from"], ["thread_y"])

    def test_block_mapping_passes_through(self):
        self.assertEqual(mp.parse_flow_map({"class": "ratchet", "arms": ["a"]}),
                         {"class": ["ratchet"], "arms": ["a"]})

    def test_absent_interface_is_empty(self):
        self.assertEqual(mp.parse_flow_map(""), {})
        self.assertFalse(card("thread: x").fm.get("interface"))


class TableReading(unittest.TestCase):
    def test_rows_skip_header_and_separator(self):
        rows = mp.table_rows(mp.section_lines(fixture_note(STATE_GRAPH), "The state graph"))
        self.assertEqual(len(rows), 9)
        self.assertEqual(rows[0][0], "**S0 Watched**")

    def test_plain_cell(self):
        self.assertEqual(mp.plain("**S0 Watched**"), "S0 Watched")
        self.assertEqual(mp.plain("Bloom-bound *(output)*"), "Bloom-bound")
        self.assertEqual(mp.plain("`lin_armed`"), "lin_armed")

    def test_missing_section_is_empty(self):
        self.assertEqual(mp.section_lines(fixture_note("# X\n\n## Other\n\ntext"), "The state graph"), [])


class StateGraph(unittest.TestCase):
    def build(self):
        graph = mp.Graph()
        thread = {"slug": "x", "title": "X", "id": "thread_x"}
        mp.parse_state_graph(fixture_note(STATE_GRAPH), thread, graph)
        return thread, graph

    def test_states_parsed_with_sources_and_flags(self):
        thread, _ = self.build()
        self.assertEqual(len(thread["states"]), 9)
        by = {s["label"]: s for s in thread["states"]}
        self.assertEqual(by["S0 Watched"]["sources"], ["x_armed"])
        self.assertIn("output", by["Reprieve 1"]["flags"])
        self.assertTrue(by["Cornered"]["terminal"])
        self.assertIn("resolvable", by["Programme ended"]["flags"])

    def test_exits_resolve_to_states(self):
        thread, _ = self.build()
        by = {s["label"]: s for s in thread["states"]}
        self.assertEqual(by["S0 Watched"]["exits"], ["S1 Waking"])
        self.assertIn("Taken", by["S2 Snatch"]["exits"])

    def test_a_terminal_row_has_no_exit_edges(self):
        """`*terminal for this candidate*` is commentary: the node ends, nothing is drawn from it."""
        thread, _ = self.build()
        by = {s["label"]: s for s in thread["states"]}
        self.assertTrue(by["Cornered"]["terminal"])
        self.assertEqual(by["Cornered"]["exits"], ["the thread closes"])
        self.assertEqual([e for e in thread["state_edges"] if e["from"] == by["Cornered"]["sid"]],
                         [])

    def test_naming_a_terminal_among_other_exits_is_not_being_one(self):
        """`Hop N` exits to `the next hop, a terminal` — it is a hop, not an ending."""
        thread, _ = self.build()
        losing = [s for s in thread["states"] if s["label"] == "Hop"][0]
        self.assertFalse(losing["terminal"])
        self.assertEqual(losing["exits"], [], "both words are prose or a bare marker")

    def test_a_cycle_is_drawn_not_dropped(self):
        """`Hunted 1 -> Cornered` and `Cornered -> ...` — a reprieve that loops must survive."""
        thread, _ = self.build()
        edges = thread["state_edges"]
        targets = {e["to"] for e in edges if e["to"]}
        sources = {e["from"] for e in edges}
        self.assertTrue(targets & sources, "the graph has at least one reachable cycle")

    def test_unresolved_exit_becomes_external_not_an_edge(self):
        thread, _ = self.build()
        externals = [e["external"] for e in thread["state_edges"] if e["external"]]
        self.assertIn("Dead", externals)          # `S2 Snatch` exits to `Taken, Hidden, or Dead`
        self.assertTrue(all(e["to"] is None for e in thread["state_edges"]
                            if e["external"] is not None))

    def test_a_marker_word_outside_parentheses_is_not_part_of_the_name(self):
        thread, _ = self.build()
        self.assertIn("Cornered", [s["label"] for s in thread["states"]])
        self.assertIn("Reprieve 1", [s["label"] for s in thread["states"]])

    def test_engine_thread_without_a_table_is_a_warning(self):
        graph = mp.Graph()
        note = fixture_note("---\nid: thread_x\nkind: THREAD\ntitle: X\nengine: true\n---\n\n# X\n")
        mp.parse_state_graph(note, {"slug": "x", "id": "thread_x"}, graph)
        self.assertEqual([i["code"] for i in graph.issues], ["PW010"])


class Couplings(unittest.TestCase):
    def test_flags_that_cross(self):
        a = {"sets": ["f1", "f2"], "reads": []}
        b = {"sets": [], "reads": ["f2", "f3"]}
        self.assertEqual(mp.coupling_flags(a, b), ["f2"])

    def test_edges_from_outputs_to_and_inputs_from(self):
        graph = mp.Graph()
        a = {"slug": "a", "id": "thread_a", "sets": ["f"], "reads": [], "outputs_to": ["thread_b"],
             "inputs_from": [], "kind": "declared", "has_interface": True}
        b = {"slug": "b", "id": "thread_b", "sets": [], "reads": ["f"], "outputs_to": [],
             "inputs_from": ["thread_a"], "has_interface": True}
        graph.threads = [a, b]
        mp.build_edges(graph, {"thread_a": a, "thread_b": b}, {"a": a, "b": b})
        declared = [e for e in graph.edges if e["kind"] == "declared"]
        self.assertEqual(len(declared), 1, "both declarations are one edge")
        self.assertEqual(declared[0]["flags"], ["f"])
        self.assertEqual(sorted(declared[0]["declared_by"]), ["inputs_from", "outputs_to"])

    def test_a_dangling_thread_reference_warns(self):
        graph = mp.Graph()
        a = {"slug": "a", "id": "thread_a", "sets": [], "reads": [], "outputs_to": ["thread_nope"],
             "inputs_from": [], "has_interface": True, "actors": []}
        graph.threads = [a]
        mp.build_edges(graph, {"thread_a": a}, {"a": a})
        self.assertIn("PW003", [i["code"] for i in graph.issues])

    def test_shared_actors_make_a_provisional_edge(self):
        graph = mp.Graph()
        actors = [{"target": t, "kind": "FACTION", "section": "Details"}
                  for t in ("a1", "a2", "a3")]
        a = {"slug": "a", "id": "thread_a", "sets": [], "reads": [], "outputs_to": [],
             "inputs_from": [], "has_interface": True, "actors": list(actors)}
        b = {"slug": "b", "id": "thread_b", "sets": [], "reads": [], "outputs_to": [],
             "inputs_from": [], "has_interface": True, "actors": list(actors)}
        graph.threads = [a, b]
        mp.build_edges(graph, {"thread_a": a, "thread_b": b}, {"a": a, "b": b})
        prov = [e for e in graph.edges if e["kind"] == "provisional"]
        self.assertEqual(len(prov), 1)
        self.assertEqual(prov[0]["weight"], 3)


class Canvas(unittest.TestCase):
    def data(self):
        return {"threads": [
            {"slug": "a", "rel": "world/plot-web/a.md"},
            {"slug": "b", "rel": "world/plot-web/b.md"}],
            "clusters": [{"id": "c", "label": "C", "blurb": "", "threads": ["a", "b"]}],
            "edges": [{"from": "a", "to": "b", "kind": "declared", "flags": ["f"], "weight": 0},
                      {"from": "a", "to": "b", "kind": "mention", "flags": [], "weight": 1}]}

    def test_positions_are_deterministic(self):
        first = mp.canvas_nodes(self.data(), ["a", "b"], 4)
        second = mp.canvas_nodes(self.data(), ["a", "b"], 4)
        self.assertEqual(first, second)

    def test_a_canvas_is_file_nodes_plus_one_edge_per_coupling(self):
        c = mp.canvas_nodes(self.data(), ["a", "b"], 4)
        self.assertEqual([n["type"] for n in c["nodes"]], ["text", "file", "file"])
        self.assertEqual(c["nodes"][1]["file"], "world/plot-web/a.md")
        self.assertEqual(len(c["edges"]), 1, "a mention is not drawn")
        self.assertEqual(c["edges"][0]["label"], "f")


VAULT = (HERE.parent / "world.config.yaml").exists()


@unittest.skipUnless(VAULT, "a world vault (the tool is tested where it runs)")
class VaultIntegration(unittest.TestCase):
    """One read-only pass over the vault this tool is run in: buildable and self-consistent."""

    @classmethod
    def setUpClass(cls):
        cls.graph = mp.build()
        cls.data = mp.dataset(cls.graph)

    def test_every_thread_card_is_found(self):
        cards = list((mp.PLOT_WEB).glob("*.md"))
        cards = [c for c in cards if c.name not in ("_index.md", "interaction-grid.md")]
        self.assertEqual(len(self.data["threads"]), len(cards))

    def test_no_errors(self):
        errors = [i for i in self.data["issues"] if i["level"] == "ERROR"]
        self.assertEqual(errors, [], "the vault is storable")

    def test_every_thread_is_clustered(self):
        self.assertEqual([i for i in self.data["issues"] if i["code"] == "PW008"], [])

    def test_edges_point_at_threads_that_exist(self):
        slugs = {t["slug"] for t in self.data["threads"]}
        for e in self.data["edges"]:
            self.assertIn(e["from"], slugs)
            self.assertIn(e["to"], slugs)

    def test_a_flagless_declaration_between_two_interfaces_is_reported(self):
        """The vault may hold this gap; what must not happen is the tool staying quiet about it."""
        by = {t["slug"]: t for t in self.data["threads"]}
        reported = {i["where"] for i in self.data["issues"] if i["code"] == "PW005"}
        for e in self.data["edges"]:
            if e["kind"] != "declared" or e["flags"]:
                continue
            if by[e["from"]]["has_interface"] and by[e["to"]]["has_interface"]:
                self.assertIn(e["from"], reported,
                              f"{e['from']} -> {e['to']} claims a coupling with no flag, silently")

    def test_state_edges_stay_inside_their_thread(self):
        for t in self.data["threads"]:
            sids = {s["sid"] for s in t["states"]}
            for e in t["state_edges"]:
                self.assertIn(e["from"], sids)
                self.assertTrue(e["to"] is None or e["to"] in sids)

    def test_the_dataset_is_json_serialisable(self):
        json.dumps(self.data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
