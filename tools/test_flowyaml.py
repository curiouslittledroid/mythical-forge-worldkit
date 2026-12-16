#!/usr/bin/env python3
"""Tests for flowyaml.py (Step 18a). Run: python3 tools/test_flowyaml.py

Two halves: fixtures for the grammar (block mappings and sequences, flow mappings and lists,
scalars, comments, errors), and one pass over every `engine` block in the vault, which is the
check that matters -- a reader that cannot read the notes is not a reader.
"""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import flowyaml  # noqa: E402
import lint  # noqa: E402


class Scalars(unittest.TestCase):
    def test_int_float_bool_null(self):
        self.assertEqual(flowyaml.scalar("3"), 3)
        self.assertEqual(flowyaml.scalar("2.5"), 2.5)
        self.assertIs(flowyaml.scalar("true"), True)
        self.assertIs(flowyaml.scalar("false"), False)
        self.assertIsNone(flowyaml.scalar("null"))
        self.assertIsNone(flowyaml.scalar("~"))
        self.assertIsNone(flowyaml.scalar(""))

    def test_strings_keep_their_colons(self):
        self.assertEqual(flowyaml.scalar("lin_armed"), "lin_armed")
        self.assertEqual(flowyaml.scalar("Take the boy: to Saltmarch"), "Take the boy: to Saltmarch")

    def test_quotes_are_data(self):
        self.assertEqual(flowyaml.scalar('"1"'), "1")
        self.assertEqual(flowyaml.scalar('"a: b, c"'), "a: b, c")
        self.assertEqual(flowyaml.scalar("'it''s'"), "it's")


class Flow(unittest.TestCase):
    def test_nested_flow_map(self):
        self.assertEqual(flowyaml.load("when: { flag_set: { flag: lin_armed } }"),
                         {"when": {"flag_set": {"flag": "lin_armed"}}})

    def test_flow_map_types(self):
        got = flowyaml.load("x: { a: 1, b: true, c: [d, e], d: { f: g } }")
        self.assertEqual(got, {"x": {"a": 1, "b": True, "c": ["d", "e"], "d": {"f": "g"}}})

    def test_flow_list_of_maps(self):
        got = flowyaml.load("then:\n  - { set_flag: { flag: a } }\n  - { set_flag: { flag: b } }")
        self.assertEqual(got, {"then": [{"set_flag": {"flag": "a"}}, {"set_flag": {"flag": "b"}}]})

    def test_list_of_maps_with_scalars(self):
        got = flowyaml.load('list: [a, "b c", 3, {k: v}]')
        self.assertEqual(got, {"list": ["a", "b c", 3, {"k": "v"}]})

    def test_scalar_predicate_shape(self):
        # `event_occurred: evt_x` is a scalar argument, not a mapping
        got = flowyaml.load("when:\n  any:\n    - { event_occurred: evt_a }\n    - { event_occurred: evt_b }")
        self.assertEqual(got["when"]["any"], [{"event_occurred": "evt_a"}, {"event_occurred": "evt_b"}])

    def test_unclosed_brace_is_an_error(self):
        with self.assertRaises(flowyaml.YamlError):
            flowyaml.load("when: { flag_set: { flag: x }")


class Blocks(unittest.TestCase):
    def test_nested_mapping(self):
        got = flowyaml.load("a:\n  b:\n    c: 1\n  d: 2\n")
        self.assertEqual(got, {"a": {"b": {"c": 1}, "d": 2}})

    def test_sequence_of_mappings_with_children(self):
        text = ("milestones:\n"
                "  - milestone_id: ms_ask\n"
                "    type: DIALOGUE\n"
                "    when: { flag_set: { flag: x } }\n"
                "    next_milestone: COMPLETED\n"
                "  - milestone_id: ms_two\n"
                "    when:\n"
                "      all:\n"
                "        - { flag_set: { flag: y } }\n"
                "        - { not: { flag_set: { flag: z } } }\n")
        got = flowyaml.load(text)
        self.assertEqual(len(got["milestones"]), 2)
        self.assertEqual(got["milestones"][0]["next_milestone"], "COMPLETED")
        self.assertEqual(got["milestones"][1]["when"]["all"][1], {"not": {"flag_set": {"flag": "z"}}})

    def test_dash_key_with_nested_list(self):
        text = ("unlocks:\n"
                "  m1:\n"
                "    any:\n"
                "      - all:\n"
                "          - { flag_set: { flag: a } }\n"
                "          - { flag_set: { flag: b } }\n"
                "      - { flag_set: { flag: c } }\n")
        got = flowyaml.load(text)["unlocks"]["m1"]["any"]
        self.assertEqual(len(got), 2)
        self.assertEqual([x["flag_set"]["flag"] for x in got[0]["all"]], ["a", "b"])
        self.assertEqual(got[1], {"flag_set": {"flag": "c"}})

    def test_empty_containers(self):
        self.assertEqual(flowyaml.load("forbidden: []\nknown_by: []\n"), {"forbidden": [], "known_by": []})
        self.assertEqual(flowyaml.load("[]"), [])

    def test_comments_and_blank_lines(self):
        text = "# a header\n\na: 1   # trailing\nb: 'x # not a comment'\n"
        self.assertEqual(flowyaml.load(text), {"a": 1, "b": "x # not a comment"})

    def test_tab_is_refused(self):
        with self.assertRaises(flowyaml.YamlError):
            flowyaml.load("a:\n\tb: 1\n")

    def test_bad_indent_is_refused(self):
        with self.assertRaises(flowyaml.YamlError):
            flowyaml.load("a: 1\n  b: 2\n")

    def test_missing_key_value_is_refused(self):
        with self.assertRaises(flowyaml.YamlError):
            flowyaml.load("a:\n  just some words\n")


VAULT = (HERE.parent / "world.config.yaml").exists()


@unittest.skipUnless(VAULT, "a world vault (the tool is tested where it runs)")
class TheVault(unittest.TestCase):
    def test_every_engine_block_parses(self):
        notes = lint.load_notes()
        blocks = 0
        for note in notes:
            for info, line, text in note.blocks:
                if info not in ("engine", "engine-example"):
                    continue
                blocks += 1
                try:
                    data = flowyaml.load(text, f"{note.rel}:{line}")
                except flowyaml.YamlError as exc:
                    self.fail(f"cannot parse {note.rel}:{line}: {exc}")
                self.assertIsInstance(data, dict, f"{note.rel}:{line} is not a mapping")
        self.assertGreater(blocks, 100, "expected the vault's engine blocks to be found")


if __name__ == "__main__":
    unittest.main(verbosity=2)
