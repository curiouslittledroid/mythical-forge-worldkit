---
description: Rebuild a campaign's dataset and ladder, and read its gaps as a work queue
argument-hint: "[campaign-slug]"
---
Refresh this world's campaign workbench from the canon. Campaign: ${1:-every campaign}.

You are the campaign compiler for this codex. The chain of authority is:

```
campaigns/<id>/<campaign>.md            canon; the CAMPAIGN block: modules, unlocks, opening_module
campaigns/<id>/overlay-<id>.md          canon; the CAMPAIGN_OVERLAY block: the events that arm threads
campaigns/<id>/mod-*.md                 canon; MODULE and QUEST blocks
campaigns/<id>/campaign-structure.yaml  authored; the acts (the notes cannot say this)
campaigns/<id>/scenarios/*.yaml         canon; the quest-gates sidecar and the regression tests
the thread cards and the flag register  canon; Wants and World Events, via `_thread:` and `interface:`
      ↓  deterministic parser (tools/make_campaign.py)
build/campaign/<id>/campaign.json + campaign.html     generated; never hand-edit
```

**Nothing is authored in the picture.** Every node is a note, every edge is read from a Condition,
and every gap is derived from the engine blocks.

**The mechanism is the kit's `worldkit-docs/campaign-workbench.md`** — the ladder, the report half,
and every `CW` gap code with the action that closes it. Read it before changing anything. This
world's campaigns and their design note are its own.

## 0. Read first

1. the kit's `worldkit-docs/campaign-workbench.md` — the mechanism, the codes, the commands.
2. this world's own campaign design note, if it has one.
3. the campaign note you are about to work on, and its act notes.
4. the kit's `worldkit-docs/campaign-authoring-guide.md` — if a Module or Quest needs writing.

Finding facts is your job; changing canon is not. **If the picture and a note disagree, the note
wins**: fix the parser or the codex, never the picture.

## 1. Read the gaps as a work queue

```bash
python3 tools/make_campaign.py --list                 # acts, Modules, Quests, threads
python3 tools/make_campaign.py --check                # every gap, grouped by code; exit 1 on an ERROR
python3 tools/make_campaign.py --check --verbose      # all of them, not the first 12
```

`ERROR` (`CW011`) means the content cannot be parsed. Everything else is a gap, and a gap is a
decision the campaign has not made yet. `worldkit-docs/campaign-workbench.md` lists every code and
its action; the ones that matter most:

- **`CW001` / `CW016`** a gate reads a flag nothing can set — or whose only setters are themselves
  blocked. `CW016` is the root cause; fix it before the flags downstream of it. A read inside an
  `any` is `INFO`, not a warning: the gate has another way open.
- **`CW007`** an act whose exit flag opens nothing — read two hops, because the exit flag may open
  the next act through an event it fires.
- **`CW012`** a flag **crossing the layer boundary** that no thread card's `interface:` names. That
  is the plot web's business too, and the fix is usually the card, not the campaign.
- **`CW017`** a flag only an `engine-example` block sets: a draft waiting to be promoted.
- **`CW013`** no `campaign-structure.yaml`, so the acts are unknown. **Never infer an act from a title.**

## 2. Answer one question at a time

```bash
python3 tools/make_campaign.py --campaign <slug> --brief
python3 tools/make_campaign.py --campaign <slug> --what-if flag:<name>=<count>
python3 tools/make_campaign.py --campaign <slug> --what-if event:<id>
```

- **`--brief`** diffs the fresh dataset against the last build, names the entities whose content
  changed, and prints the gaps that touched them. It writes the new build, so the next `--brief`
  compares against this one. Run it after every edit; it is the answer to "what did I just break?".
- **`--what-if flag:x=N`** asks what opens if `x` were set `N` times — a count above one is how a
  counter is probed. **`flag:x=0`** is the subtractive question: "what stays shut if `x` never
  happens?"

Neither command changes a note. If the answer is wrong, the Condition is wrong.

## 3. Make the change in the campaign, then prove it

For each gap the user agrees to close:

- **A dead gate** → widen the `unlocks:` entry, or add the Quest or event that sets the flag.
- **A Module with no unlock** → `unlocks:` in the CAMPAIGN block, or make it the `opening_module`.
- **A Quest nobody can reach** → its availability gate in the quest-gates sidecar, or move it to a
  reachable Module. The sidecar is the availability authority; a block's milestone `when` is
  completion, not availability.
- **A missing scenario** → a scenario beside the others, named like them, with `expect:` flags,
  modules or `fired_between` so it asserts something.
- **A layer crossing** (`CW012`) → the thread card's `interface: sets:` / `reads:`. That is world
  content: ask before writing it, and prefer a separate pass over the cards.
- **Acts** → `campaign-structure.yaml`. Never infer an act from a title.

Then:

```bash
python3 tools/make_campaign.py           # rebuild the dataset and the viewer
python3 tools/lint.py
```

## 4. Prove it by looking

Open `build/campaign/<slug>/campaign.html` and walk all three levels:

1. **The ladder** — each act's Modules sit in their act; every gate edge comes from something that
   sets the flag; nothing that cannot open is drawn as if it can.
2. **A Module** — its Quests' gates are the ones the sidecar gives, its coverage is honest, and an
   empty scenario list reads as a gap rather than an omission.
3. **An entity** — a flag's join, a Quest's milestone chain, a Want's paths. The chain reads in
   order and ends at `COMPLETED`.

## 5. Record

Commit the campaign edits and, if a decision changed, the world's own campaign design note and the
ROADMAP status row for the step the campaign workbench belongs to. `build/` is ignored and never
committed. Gaps you are not closing belong in the world's open-questions note with a
recommendation — never left as `[OPEN]` prose inside a note the tool cannot read.
