---
description: Rebuild the plot-web graph, the interaction grid and the canvases from the thread cards
argument-hint: "[scope]"
---
Refresh this world's plot web from the canon. Scope: ${1:-everything}.

You are the plot-web compiler for this codex. The chain of authority is:

```
world/plot-web/<thread>.md    canon; frontmatter `interface:`, `## The state graph`, engine blocks
world/flags.md                canon; the flag register
world/**/*.md engine blocks   canon; set_flag / flag_set, attributed by the `_thread:` directive
      ↓  deterministic parser (tools/local/make_plotweb.py)
build/plotweb/plotweb.json + plotweb.html + plot-web.canvas + clusters/*.canvas
world/plot-web/interaction-grid.md     generated; never hand-edit
```

**Nothing is authored in the graph.** Every node is a note and every edge is read from a card:
a **coupling** is a flag one thread writes that another reads; a **provisional** edge is two cards
sharing at least three actors and nothing else. The design is in `meta/plot-web-visualisation.md`;
read it before changing anything.

## 0. Read first

1. `meta/plot-web-visualisation.md` — the decisions, the levels, the checks, the commands.
2. `world/plot-web/_index.md` — the 18 threads and their clusters.
3. The cards you are about to touch — not all 18.
4. `worldkit-docs/campaign-authoring-guide.md` — how a card is written, if a card needs writing.

Finding facts is your job; changing canon is not. If the graph and a card disagree, **the card
wins**: fix the parser or the codex, never the picture.

## 1. Parse and diff

```bash
python3 tools/local/make_plotweb.py --list      # threads, couplings, every issue
python3 tools/local/make_plotweb.py --check     # exit 1 on an ERROR
```

Read the issues. They are the point of the tool:

- **`PW001`** a card has no `interface:` block. Step 12 writes it; until then the card cannot
  couple to anything. This is the frontier, not a bug.
- **`PW005`** a card *claims* a coupling (`inputs_from` / `outputs_to`) that shares no flag. Either
  the flag names are wrong or the claim is. Ask; do not guess.
- **`PW006` `PW007`** an output nothing reads, an input nothing writes: the open end of the web.
  One of these is a later thread that does not exist yet (legitimately `[OPEN]`); the rest are a
  `sets:`/`reads:` list one flag short.
- **`PW011`** a state graph exit names an `S`-state the table does not contain.
- **`PW013`** a card's Exits column is prose ("a hop", "volatile opening"), so the graph can show
  its stages but not their order. Normalise the column to state labels if the user wants the
  flow — do not let the parser guess what "the next attempt" means.
- **`PW012`** a flag declared in the register that no engine block sets or reads. Either the block
  is missing or the flag is dead — and dead flags are pruned when the web is finalised.

## 2. Fix the cards, then rebuild

For each gap the user agrees to close:

- **A missing interface** → frontmatter only: `class`, `arms`, `reads`, `sets`, `terminals`,
  `inputs_from`, `outputs_to`. Ids, never slugs-of-titles.
- **A missing state graph** → the `## The state graph` table with the four columns
  `State | Entered when (event) | What changes | Exits`; markers in parentheses
  (`*(output)*`, `*(LOCKED ratchet)*`, `*(resolvable)*`), source ids in backticks.
- **A missing flag declaration** → `world/flags.md`.

```bash
python3 tools/local/make_plotweb.py            # json + html + canvases + interaction-grid.md
python3 tools/local/test_make_plotweb.py       # 27 tests, incl. one pass over the vault
python3 tools/lint.py
```

## 3. Prove it by looking

Open `build/plotweb/plotweb.html` and walk all three levels:

1. **The web** — the couplings that exist are the ones you can defend from the cards; the
   provisional edges read as prompts, not facts.
2. **A thread** — its actors are the notes a GM would need, and no citation has crept in.
3. **State graph** — every terminal is closed, every external exit is prose you recognise.

Then open `build/plotweb/plot-web.canvas` in Obsidian and check a card opens its note.

## 4. Record

Commit `world/plot-web/interaction-grid.md` and the card edits together, with a message naming
which interfaces were written. The `build/` artefacts are ignored and are never committed.

Update `meta/plot-web-visualisation.md` if a decision changed (a new cluster, a new level, a new
check), and the ROADMAP status row for Step 12b. Open items go to `meta/open-questions.md`, not
into the cards as `[OPEN]` prose the tool cannot see.
