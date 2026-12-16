#!/usr/bin/env python3
"""Tests for make_atlas.py: the SVG renderer.

The renderer reads `maps/atlas-features.yaml` (the data, schema: atlas_yaml.py) and this world's
presentation in `author-docs/atlas-style.yaml`. What is asserted here is that the kit's side is
generic: a tiny atlas with a tiny style file renders, the style file's labels and glyphs are the
ones that appear, and a missing or thin style file is a WARNING rather than a failure.

Run: python3 tools/test_make_atlas.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


DATA = """\
schema: 1
default_frame: home
frames:
  home:
    x: [0, 500]
    y: [0, 300]
  world:
    x: [0, 1000]
    y: [0, 800]
plates:
  - id: A
    file: plate-a.svg
    title: The Home Plate
    paper: [420, 297]
    scale: 2000000
    frame: home
    grid: 250
  - id: D
    file: plate-d.svg
    title: The World
    paper: [420, 297]
    scale: 60000000
    frame: world
    grid: 2000
regions:
  - id: zone_woods
    name: The Woods
    frame: home
    bounds: [10, 20, 110, 120]
    type: forest
towns:
  - id: loc_north
    name: North Town
    x: 260
    y: 130
    frame: home
landmasses:
  - id: loc_isle
    name: The Isle
    global_x: [100, 400]
    global_y: [100, 500]
"""

STYLE = """\
schema: 1
master_plate: A
world_plate: D
zones:
  regions:
    forest: forest
symbols:
  towns:
    _: town
world_boxes: landmasses
labels:
  loc_north: [3.0, 1.0, start, 0]
zone_labels:
  zone_woods: [60, 70, 0]
legend:
  - glyph: town
    text: "town (a few hundred)"
"""


class RendererCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "tools").mkdir()
        (self.root / "maps").mkdir()
        (self.root / "author-docs").mkdir()
        for name in ("make_atlas.py", "atlas_yaml.py", "yaml_subset.py", "kit_config.py"):
            shutil.copy2(HERE / name, self.root / "tools" / name)
        (self.root / "maps" / "atlas-features.yaml").write_text(DATA, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_atlas(self, *args: str) -> tuple[int, str]:
        proc = subprocess.run([sys.executable, "tools/make_atlas.py", *args],
                              cwd=self.root, capture_output=True, text=True)
        return proc.returncode, proc.stdout + proc.stderr

    def test_a_tiny_atlas_renders_one_svg_per_plate(self):
        (self.root / "author-docs" / "atlas-style.yaml").write_text(STYLE, encoding="utf-8")
        code, out = self.run_atlas()
        self.assertEqual(0, code, out)
        self.assertNotIn("WARN", out)
        svg = self.root / "maps" / "svg" / "plate-a.svg"
        self.assertTrue(svg.exists())
        self.assertTrue((self.root / "maps" / "svg" / "plate-d.svg").exists())
        text = svg.read_text(encoding="utf-8")
        self.assertIn("North Town", text)             # the point's label
        self.assertIn("town (a few hundred)", text)   # the legend's text, from the style file

    def test_the_world_plate_gets_the_boxes_and_no_legend(self):
        (self.root / "author-docs" / "atlas-style.yaml").write_text(STYLE, encoding="utf-8")
        code, out = self.run_atlas()
        self.assertEqual(0, code, out)
        d = (self.root / "maps" / "svg" / "plate-d.svg").read_text(encoding="utf-8")
        a = (self.root / "maps" / "svg" / "plate-a.svg").read_text(encoding="utf-8")
        self.assertIn("The Isle", d)
        self.assertNotIn("The Isle", a)
        self.assertNotIn("town (a few hundred)", d)
        self.assertIn("town (a few hundred)", a)

    def test_a_missing_style_file_is_a_warning_not_a_failure(self):
        code, out = self.run_atlas("--check")
        self.assertEqual(0, code, out)
        self.assertIn("WARN", out)
        self.assertIn("atlas-style.yaml", out)

    def test_an_empty_style_file_warns_about_what_is_missing(self):
        (self.root / "author-docs" / "atlas-style.yaml").write_text("schema: 1\n", encoding="utf-8")
        code, out = self.run_atlas("--check")
        self.assertEqual(0, code, out)
        for key in ("labels", "zones", "symbols", "legend"):
            self.assertIn(key, out)

    def test_check_writes_nothing(self):
        (self.root / "author-docs" / "atlas-style.yaml").write_text(STYLE, encoding="utf-8")
        code, out = self.run_atlas("--check")
        self.assertEqual(0, code, out)
        self.assertFalse((self.root / "maps" / "svg").exists())


if __name__ == "__main__":
    unittest.main()
