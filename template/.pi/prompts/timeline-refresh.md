---
description: Refresh the timeline datasets and viewer from the codex (timeline-supplement.yaml, the JSON datasets, the site fragment)
argument-hint: "[scope]"
---
Refresh this world's timeline from the canon. Scope: ${1:-everything}.

You are the chronologist for this codex. The chain of authority is:

```
the note `vault.notes.eras` names        canon; the dated skeleton (tables + dated bullets)
the note `vault.notes.calendar` names    canon; the present year
      ↓  deterministic parser (tools/make_timeline.py)
author-docs/timeline-supplement.yaml     authored metadata ONLY   ← the diff target
      ↓  deterministic generator
build/timeline/*.json + *.html           generated; never hand-edit
site/src/generated/timeline-viewer.html  the player fragment the site imports
```

**Dates are never restated in the supplement.** They live in the notes and are parsed. The
supplement carries only: the lanes, the era bands (display bounds, cited), disclosure overrides,
`player_text`, `date_source` (conflict resolution), `exclude` and `extras`.

**The mechanism is the kit's `worldkit-docs/timeline.md`** — the supplement's keys, the date
grammar, the two datasets and the viewer. Read it before changing anything. The lanes, the eras
and the disclosure choices are this world's; if it keeps a design note for the timeline, read that
too.

## 0. Read first

1. the kit's `worldkit-docs/timeline.md` — the mechanism, the date grammar, the outputs.
2. this world's own timeline design note, if it has one — the decisions behind the lanes and eras.
3. `author-docs/timeline-supplement.yaml` — the current metadata, before the notes, so you can
   recognise what has *not* changed.
4. the eras note (`vault.notes.eras`) and the calendar note (`vault.notes.calendar`) — the parsed
   sources. Run `python3 tools/kit_config.py` if you need to see which notes those ids resolve to.
5. `git log --since=<last-timeline-commit> --name-only -- world/` — what changed?

Finding facts is your job; changing canon is not. If a date contradicts a note, **the note wins**;
if two notes contradict each other, that is a canon question for the user — record it in the
world's open-questions note and resolve the display with `date_source`, never a silent edit.

## 1. Parse and diff

```bash
python3 tools/make_timeline.py --list     # every parsed event: id, date, disclosure, lane
python3 tools/make_timeline.py --check    # problems: unparseable dates, conflicts, orphans
```

Compare `--list` against the supplement. An id is a slug of the event title: a title change in a
note changes the id, and `--check` flags the orphaned supplement entry. Rename the entry; do not
restate the date.

## 2. Update the supplement

For each change since the last refresh:

- **A new dated event in a note** → it parses automatically; add its supplement entry (a lane, and a
  disclosure override only with a reason in a comment).
- **A new lane or era band** → a world decision; ask before adding. The lanes are the world's, and
  once the chart is live the set is closed.
- **A secret in open prose** → mark the event `earned` or `sealed`, or give it `player_text` in the
  official story's voice. Never hint at a redaction in the player dataset.
- **A retired event** → `exclude: true` with a comment, so the diff shows the retirement.

## 3. Rebuild and prove

```bash
python3 tools/make_timeline.py            # datasets + standalone HTML + site fragment
python3 tools/lint.py
```

Then walk the viewer: open `build/timeline/timeline-full.html` (the author view) and check the
player dataset carries no `earned`/`sealed` event and no `(GM)` marker. If lore changed, refresh
the site (the kit's `worldkit-docs/site-publishing.md`).

## 4. Record

Commit the supplement, the generated site fragment and any note corrections together, with a
message that names what moved. Update the world's own timeline design note if a decision changed,
and the ROADMAP status row for the step the timeline belongs to.
