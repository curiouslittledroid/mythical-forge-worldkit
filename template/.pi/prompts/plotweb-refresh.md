---
description: Rebuild the plot-web graph, the interaction grid and the canvases from the thread cards
argument-hint: "[scope]"
---
Refresh this world's plot web from the canon. Scope: ${1:-everything}.

You are the plot-web compiler for this codex. The chain of authority is:

```
<the plot-web folder>/*.md          canon; frontmatter `interface:`, `## The state graph`, engine blocks
the note `vault.notes.flags` names  canon; the flag register
world/**/*.md engine blocks         canon; set_flag / flag_set, attributed by the `_thread:` directive
      ↓  deterministic parser (tools/make_plotweb.py)
build/plotweb/*.json + *.html + *.canvas
<the plot-web folder>/interaction-grid.md   generated; never hand-edit
```

The plot-web folder is `vault.plot_web` in `world.config.yaml` (default `world/plot-web`).

**Nothing is authored in the graph.** Every node is a note and every edge is read from a card: a
**coupling** is a flag one thread writes that another reads; a **provisional** edge is two cards
sharing at least three actors and nothing else, and it is drawn dashed on purpose.

**The mechanism is the kit's `worldkit-docs/plot-web.md`** — the clusters, every `PW` code, the
outputs and the three levels of the viewer. Read it before changing anything. The clusters and the
graph's shape are this world's; if it keeps a design note for the plot web, read that too.

## 0. Read first

1. the kit's `worldkit-docs/plot-web.md` — the mechanism, the checks, the outputs.
2. this world's own plot-web design note, if it has one.
3. `author-docs/plotweb-clusters.yaml` — the clusters, before the cards.
4. the cards you are about to touch — not all of them.
5. the kit's `worldkit-docs/campaign-authoring-guide.md` — how a card is written, if a card needs
   writing.

Finding facts is your job; changing canon is not. If the graph and a card disagree, **the card
wins**: fix the parser or the codex, never the picture.

## 1. Parse and diff

```bash
python3 tools/make_plotweb.py --list      # threads, couplings, every issue
python3 tools/make_plotweb.py --check     # exit 1 on an ERROR
```

Read the issues: they are the point of the tool, and `worldkit-docs/plot-web.md` explains every
code. The ones that come up most:

- **`PW001`** a card has no `interface:` block, so it cannot couple to anything. This is the
  frontier, not a bug.
- **`PW005`** a card *claims* a coupling (`inputs_from` / `outputs_to`) that shares no flag: either
  the flag names are wrong or the claim is. Ask; do not guess.
- **`PW006` / `PW007`** an output nothing reads, an input nothing writes: the open end of the web.
  One of these is a later thread that does not exist yet (legitimately open); the rest are a
  `sets:`/`reads:` list one flag short.
- **`PW008` / `PW015`** a thread with no cluster, or no clusters at all: `author-docs/plotweb-clusters.yaml`.
- **`PW011`** a state-graph exit names a state the table does not contain.
- **`PW012`** a declared flag no engine block sets or reads: the block is missing, or the flag is dead.
- **`PW013`** a card's Exits column is prose ("a hop", "a volatile opening"), so the graph can show
  its stages but not their order. Normalise the column only if the user wants the flow — do not let
  the parser guess what "the next attempt" means.

## 2. Fix the cards, then rebuild

For each gap the user agrees to close:

- **A missing interface** → frontmatter only: `class`, `arms`, `reads`, `sets`, `terminals`,
  `inputs_from`, `outputs_to`. Ids, never slugs of titles.
- **A missing state graph** → the `## The state graph` table: one row per state, the exit column
  naming other states (or `-` for a terminal), source ids in backticks.
- **A missing flag declaration** → the flag register.
- **A missing cluster** → `author-docs/plotweb-clusters.yaml`.

```bash
python3 tools/make_plotweb.py            # json + html + canvases + interaction-grid.md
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

Commit the interaction grid and the card edits together, with a message naming which interfaces
were written. The `build/` artefacts are ignored and are never committed.

Update the world's own plot-web design note if a decision changed (a new cluster, a new level, a
new check), and the ROADMAP status row for the step the plot web belongs to. Open items go to the
world's open-questions note, not into the cards as `[OPEN]` prose the tool cannot see.
