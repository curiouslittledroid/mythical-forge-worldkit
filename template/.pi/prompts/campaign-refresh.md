---
description: Rebuild a campaign's dataset and ladder, and read its gaps as a work queue
argument-hint: "[campaign-slug]"
---
Refresh this world's campaign workbench from the canon. Campaign: ${1:-every campaign}.

You are the campaign compiler for this codex. The chain of authority is:

```
campaigns/<id>/<campaign>.md          canon; the CAMPAIGN block: modules, unlocks, opening_module
campaigns/<id>/overlay-<id>.md        canon; the CAMPAIGN_OVERLAY block: the events that arm threads
campaigns/<id>/mod-*.md               canon; MODULE and QUEST blocks
campaigns/<id>/campaign-structure.yaml  authored; the acts (the notes cannot say this)
campaigns/<id>/scenarios/*.yaml       canon; the quest-gates sidecar and the regression tests
world/npcs/, world/plot-web/          canon; Wants and World Events, attributed by `_thread:`
world/plot-web/<thread>.md            canon; a card's `interface:` -- the thread side of every flag
world/flags.md                        canon; the `flags` block
      ↓  deterministic parser (tools/make_campaign.py)
build/campaign/<id>/campaign.json + campaign.html     generated; never hand-edit
```

**Nothing is authored in the picture.** Every node is a note, every edge is read from a Condition,
and every gap is derived from the engine blocks. The design is in `meta/campaign-workbench.md`;
read it before changing anything.

## 0. Read first

1. `meta/campaign-workbench.md` — the decisions, the lenses, the gap codes, the commands.
2. `ROADMAP.md` Step 18a — the task list and what is left.
3. The campaign note you are about to work on, and the act notes.
4. `worldkit-docs/campaign-authoring-guide.md` — if a Module or Quest needs writing.

Finding facts is your job; changing canon is not. **If the picture and a note disagree, the note
wins**: fix the parser or the codex, never the picture.

## 1. Read the gaps as a work queue

```bash
python3 tools/make_campaign.py --list                 # acts, Modules, Quests, threads
python3 tools/make_campaign.py --check                # every gap, grouped by code; exit 1 on an ERROR
python3 tools/make_campaign.py --check --verbose      # all of them, not the first 12
```

`ERROR` (`CW011`) means the content cannot be parsed. Everything else is a gap, and a gap is a
decision the campaign has not made yet. In this world the codes mean:

- **`CW001` / `CW016`** a gate reads a flag nothing can set — or whose only setters are themselves
  blocked. `CW016` is the root cause; fix it before the flags downstream of it. A read inside an
  `any` is `INFO`, not a warning: the gate has another way open.
- **`CW002` / `CW003`** a Module nothing unlocks, or a Quest that cannot open.
- **`CW004`** a milestone chain that cannot finish. The guide's rule: one chain, every step naming
  the next, the last saying `COMPLETED`.
- **`CW005`** a Quest with no availability gate in the quest-gates sidecar (`worldkit-docs/campaign-authoring-guide.md` §7.2).
- **`CW006` / `CW007`** a thread this campaign never arms, or an act whose exit flag opens nothing.
  `CW007` reads two hops: the exit flag may open the next act through an event it fires.
- **`CW008`** a live Want whose Quests are all unreachable — only its deadline can settle it.
- **`CW009`** no scenario. **`CW010`** a scenario or sidecar names something that does not exist.
- **`CW012`** a flag **crossing the layer boundary** that no thread card's `interface:` names. This
  is the plot web's business too: the fix is usually the card, not the campaign.
- **`CW013`** no act sidecar. **`CW014`** a level band that does not continue.
- **`CW015`** a Quest missing from its Want's `resolution_paths`.
- **`CW017`** a flag only an `engine-example` block sets: a draft waiting to be promoted.

## 2. Answer one question at a time

```bash
python3 tools/make_campaign.py --campaign <slug> --brief
python3 tools/make_campaign.py --campaign <slug> --what-if flag:<name>=<count>
python3 tools/make_campaign.py --campaign <slug> --what-if event:<id>
```

- **`--brief`** diffs the fresh dataset against the last build, names the entities whose content
  changed, and prints the gaps that touched them. It writes the new build, so the next `--brief`
  compares against this one. Run it after every edit; it is the answer to "what did I just break?".
- **`--what-if flag:x=N`** asks what opens if `x` were set `N` times. **`=` a count above one is how
  a counter is probed. `flag:x=0` is the subtractive question — "what stays shut if `x` never
  happens?" It writes nothing and never mutates the dataset.

Neither command changes a note. If the answer is wrong, the Condition is wrong.

## 3. Make the change in the campaign, then prove it

For each gap the user agrees to close:

- **A dead gate** → widen the `unlocks:` entry, or add the Quest or event that sets the flag.
- **A Module with no unlock** → `unlocks:` in the CAMPAIGN block, or make it the `opening_module`.
- **A Quest nobody can reach** → its availability gate in `scenarios/<id>-quest-gates.yaml`, or move
  it to a reachable Module. The sidecar is the availability authority; the block's milestone `when`
  is completion, not availability.
- **A missing scenario** → a scenario beside the others, named like them, with `expect:` flags,
  modules or `fired_between` so it asserts something.
- **A layer crossing** (`CW012`) → the thread card's `interface: sets:` / `reads:`. That is world
  content: ask before writing it, and prefer a separate pass over the cards.
- **Acts** → `campaign-structure.yaml`. Never infer an act from a title.

Then:

```bash
python3 tools/make_campaign.py                       # rebuild the dataset and the viewer
python3 tools/test_make_campaign.py                  # 49 tests, incl. both real campaigns
python3 tools/test_flowyaml.py                       # 18 tests, incl. every engine block
python3 tools/lint.py
```

## 4. Prove it by looking

Open `build/campaign/<slug>/campaign.html` and walk all three levels:

1. **The ladder** — each act's Modules sit in their act; every gate edge comes from something that
   sets the flag; nothing that cannot open is drawn as if it can.
2. **A Module** — its Quests' gates are the ones the sidecar gives, its coverage is honest, and a
   scenario list that is empty reads as a gap rather than an omission.
3. **An entity** — a flag's join, a Quest's milestone chain, a Want's paths. The chain reads in
   order and ends at `COMPLETED`.

## 5. Record

Commit the campaign edits and, if a decision changed, `meta/campaign-workbench.md` and the ROADMAP
status row for Step 18a. `build/` is ignored and never committed. Gaps you are not closing belong in
`meta/open-questions.md` with a recommendation — never left as `[OPEN]` prose inside a note the tool
cannot read.
