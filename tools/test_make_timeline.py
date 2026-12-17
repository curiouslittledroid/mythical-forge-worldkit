#!/usr/bin/env python3
"""Tests for make_timeline.py (Step 16a). Run: python3 tools/test_make_timeline.py

Hermetic fixtures for the date grammar, the note parsers and the disclosure split,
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
import make_timeline as mt       # noqa: E402


def fixture_note(text: str) -> lint.Note:
    fm, raw, start = lint.parse_frontmatter(text)
    n = lint.Note(path=Path("fixture.md"), rel="fixture.md", text=text,
                  fm=fm, fm_raw=raw, body_start=start, has_fm=bool(fm))
    n.blocks = []
    return n


class DateGrammar(unittest.TestCase):
    def test_point_at_t0(self):
        d = mt.parse_date("T0")
        self.assertEqual(d["kind"], "point")
        self.assertEqual(d["start"], {"year": 0, "day": None})
        self.assertEqual(d["precision"], "exact")

    def test_circa_unicode_minus_and_commas(self):
        d = mt.parse_date("~T0 \u2212 6,300")
        self.assertEqual(d["start"]["year"], -6300)
        self.assertEqual(d["precision"], "circa")

    def test_span(self):
        d = mt.parse_date("T0 \u2212 45 to T0 \u2212 25")
        self.assertEqual(d["kind"], "span")
        self.assertEqual((d["start"]["year"], d["end"]["year"]), (-45, -25))

    def test_span_short_second_bound(self):
        d = mt.parse_date("T0 \u2212 5,100 to \u2212 4,600")
        self.assertEqual((d["start"]["year"], d["end"]["year"]), (-5100, -4600))
        d = mt.parse_date("~T0 + 40 to + 150")
        self.assertEqual(d["end"]["year"], 150)
        self.assertEqual(d["precision"], "circa")

    def test_circa_second_bound(self):
        d = mt.parse_date("T0 \u2212 5,100 to ~T0 \u2212 1,100")
        self.assertEqual(d["precision"], "circa")
        self.assertEqual(d["end"]["year"], -1100)

    def test_onward_unresolved(self):
        d = mt.parse_date("T0 + 700 onward, unresolved")
        self.assertEqual(d["kind"], "onward")
        self.assertIsNone(d["end"])
        self.assertTrue(d["unresolved"])

    def test_at_prefix_and_parenthetical(self):
        self.assertEqual(mt.parse_date("At T0")["start"]["year"], 0)
        d = mt.parse_date("T0 \u2212 5,100 (~6,000 years ago)")
        self.assertEqual(d["start"]["year"], -5100)

    def test_sub_year_day(self):
        d = mt.parse_date("T0 + 900, day 194")
        self.assertEqual(d["start"], {"year": 900, "day": 194})
        d = mt.parse_date("T0 + 900, day 194 to + 900, day 200")
        self.assertEqual(d["end"]["day"], 200)

    def test_refusals(self):
        for bad in ["T0 + 5 to T0 + 3", "T0 + 900, day 400", "yesterday", "T0 to"]:
            with self.assertRaises(ValueError, msg=bad):
                mt.parse_date(bad)

    def test_label_roundtrip(self):
        for s in ["T0", "~T0 \u2212 6,300", "T0 + 40 to + 150", "T0 + 700 onward"]:
            self.assertEqual(mt.parse_date(mt.date_label(mt.parse_date(s))), mt.parse_date(s))


class TextHelpers(unittest.TestCase):
    def test_flatten_wikilinks(self):
        self.assertEqual(mt.flatten("[[the-breach|Breach]]"), "Breach")
        self.assertEqual(mt.flatten(r"[[the-breach\|Breach]]"), "Breach")
        self.assertEqual(mt.flatten("[[some-note]]"), "some note")
        self.assertEqual(mt.flatten("**bold** and *italic*"), "bold and italic")

    def test_slug_strips_parenthetical(self):
        self.assertEqual(mt.slug("The Uncovering (the present)"), "the-uncovering")
        self.assertEqual(mt.slug("The Scattering (after the revolt)"), "the-scattering")


FIXTURE = """---
id: topic_fixture
kind: TOPIC
disclosure: open
---
# Fixture

**Summary:** a fixture.

## Anchors

| Event | Relative to T0 | Years before present |
|---|---|---|
| The Testing | T0 \u2212 10 to T0 \u2212 5 | ~10 |
| **The Severing-like** | **T0** | **~900** |

## Detailed events

- **~T0 \u2212 10 to \u2212 5: the Testing.** Prose here.
- **The undated bullet:** no date at all.
- **T0 \u2212 3: a [[some-note|linked event]].** More prose.
- **T0 + 700 onward, unresolved: an open-ended thing.** Still going.

## Secrets

- **T0 + 5: a hidden thing.** Secret prose.
"""


class NoteParsing(unittest.TestCase):
    def setUp(self):
        self.problems, self.conflicts = [], []
        self.events = mt.parse_timeline(fixture_note(FIXTURE), self.problems, self.conflicts)

    def test_no_problems(self):
        self.assertEqual(self.problems, [])
        self.assertEqual(self.conflicts, [])

    def test_anchor_bullet_merge_circa_wins(self):
        ev = self.events["the-testing"]
        self.assertEqual(ev["date"]["kind"], "span")
        self.assertEqual(ev["date"]["precision"], "circa")   # bullet's ~ wins
        self.assertEqual(ev["text"], "the Testing. Prose here.")
        self.assertEqual(len(ev["sources"]), 2)

    def test_bold_date_cell(self):
        self.assertEqual(self.events["the-severing-like"]["date"]["start"]["year"], 0)

    def test_undated_bullet_skipped(self):
        self.assertNotIn("the-undated-bullet", self.events)

    def test_wikilink_title_and_links(self):
        ev = self.events["a-linked-event"]
        self.assertEqual(ev["title"], "a linked event")
        self.assertEqual(ev["links"], ["some-note"])

    def test_onward(self):
        self.assertEqual(self.events["an-open-ended-thing"]["date"]["kind"], "onward")

    def test_secrets_section_earned(self):
        self.assertEqual(self.events["a-hidden-thing"]["disclosure"], "earned")

    def test_date_conflict_recorded(self):
        text = FIXTURE.replace("| The Testing | T0 \u2212 10 to T0 \u2212 5 |",
                               "| The Testing | T0 \u2212 10 to T0 \u2212 6 |")
        problems, conflicts = [], []
        mt.parse_timeline(fixture_note(text), problems, conflicts)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0][0], "the-testing")


VAULT = (HERE.parent / "world.config.yaml").exists()


@unittest.skipUnless(VAULT, "a world vault (the tool is tested where it runs)")
class VaultIntegration(unittest.TestCase):
    """One pass against the world this tool is run in, read-only."""

    @classmethod
    def setUpClass(cls):
        cls.problems = []
        cls.full, cls.open = mt.build(cls.problems)

    def test_clean_parse(self):
        self.assertEqual(self.problems, [])

    def test_counts_and_split(self):
        self.assertGreaterEqual(len(self.full["events"]), 55)
        self.assertTrue(all(e["disclosure"] == "open" for e in self.open["events"]))
        open_ids = {e["id"] for e in self.open["events"]}
        full_ids = {e["id"] for e in self.full["events"]}
        self.assertTrue(open_ids <= full_ids)

    def test_sealed_and_earned_absent_from_player(self):
        open_ids = {e["id"] for e in self.open["events"]}
        for eid in ["vaeloreth-is-taken-quietly", "the-choir-stirs",
                    "the-first-cantor-fruits", "the-choir-is-dormant"]:
            self.assertNotIn(eid, open_ids)
        by_id = {e["id"]: e for e in self.full["events"]}
        self.assertEqual(by_id["vaeloreth-is-taken-quietly"]["disclosure"], "sealed")

    def test_official_framing_publishes(self):
        # The mechanisms moved to timeline.md's sealed section; the open bullets
        # carry the truth ledger's official story, so the events publish.
        by_id = {e["id"]: e for e in self.open["events"]}
        hushed = by_id["the-first-hushed"]["text"]
        self.assertIn("Wrights' Sacrifice", hushed)
        self.assertNotIn("archmage", hushed)
        fever = by_id["the-quiet-fever"]["text"]
        self.assertNotIn("Whisper", fever)
        self.assertNotIn("mass-hosting", fever)
        full = {e["id"]: e for e in self.full["events"]}
        self.assertIn("Whisper", full["the-quiet-fever"]["gm_text"])
        self.assertNotIn("gm_text", by_id["the-quiet-fever"])

    def test_player_text_override(self):
        sev = next(e for e in self.open["events"] if e["id"] == "the-severing")
        self.assertNotIn("archmage", sev["text"])
        full_sev = next(e for e in self.full["events"] if e["id"] == "the-severing")
        self.assertIn("archmage", full_sev["text"])

    def test_vendetta_onward(self):
        ven = next(e for e in self.full["events"] if e["id"] == "the-vendetta-of-the-wells")
        self.assertEqual(ven["date"]["kind"], "onward")
        self.assertTrue(ven.get("unresolved"))

    def test_peoples_deep_history(self):
        # Round 4: elves and dwarves have a peoples-lane presence in deep history.
        by_id = {e["id"]: e for e in self.open["events"]}
        for eid in ["elves-and-dwarves-remain-untouched", "the-departure",
                    "the-closing-of-the-door", "the-delvers-are-born",
                    "dwarven-contract-law-is-written", "the-elven-founding-claim",
                    "the-elves-cut-the-wardstones-at-ondrelith"]:
            self.assertIn(eid, by_id)
            self.assertEqual(by_id[eid]["lane"], "peoples")
        self.assertEqual(by_id["the-departure"]["era"], "deep-history")
        self.assertNotIn("inherited", by_id["the-elven-founding-claim"]["text"])
        full = {e["id"]: e for e in self.full["events"]}
        self.assertIn("inherited", full["the-elven-founding-claim"]["gm_text"])

    def test_present_and_eras(self):
        self.assertEqual(self.full["present"], {"t0": 900, "cy": 650})
        self.assertEqual([b["id"] for b in self.full["eras"]],
                         ["deep-history", "pre-fall", "the-fall", "aftermath", "present"])
        self.assertTrue(all(e["era"] for e in self.full["events"]))

    def test_lanes_closed(self):
        self.assertTrue(all(e["lane"] in mt.LANES for e in self.full["events"]))

    def test_player_dataset_names_no_gm_lane(self):
        # The author view marks the author-only lanes; the player dataset never names
        # them (decision 7). A shallow copy would leak the " (GM)" suffix here.
        labels = " ".join(l["label"] for l in self.open["lane_meta"].values())
        self.assertNotIn("(GM)", labels)
        for lid in self.open["lanes"]:
            self.assertNotIn("(GM)", self.open["lane_meta"][lid]["label"])

    def test_deterministic(self):
        problems = []
        full2, open2 = mt.build(problems)
        self.assertEqual(json.dumps(full2, sort_keys=True), json.dumps(self.full, sort_keys=True))
        self.assertEqual(json.dumps(open2, sort_keys=True), json.dumps(self.open, sort_keys=True))


@unittest.skipUnless(VAULT, "a world vault (the tool is tested where it runs)")
class ViewerOutput(unittest.TestCase):
    """The generator embeds each dataset in a self-contained HTML per version."""

    def test_html_written_and_split(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            rc = mt.main(["--out", tmp])
            self.assertEqual(rc, 0)
            full = (Path(tmp) / "timeline-full.html").read_text(encoding="utf-8")
            opened = (Path(tmp) / "timeline-open.html").read_text(encoding="utf-8")
        for html in (full, opened):
            self.assertNotIn("__DATA_JSON__", html)
            self.assertNotIn("__MODE__", html)
            self.assertNotIn("__TITLE__", html)
            self.assertNotIn("__WORLD__", html)
            self.assertIn('"events"', html)
        self.assertIn("vaeloreth-is-taken-quietly", full)
        self.assertNotIn("vaeloreth-is-taken-quietly", opened)
        self.assertIn("AUTHOR VIEW", full)
        self.assertIn("(GM)", full)
        self.assertNotIn("(GM)", opened)          # no hint of withheld material
        self.assertNotIn('"choir"', opened.split('"events"')[0])  # lane list filtered


if __name__ == "__main__":
    unittest.main(verbosity=2)