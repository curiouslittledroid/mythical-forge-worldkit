---
description: Refresh the timeline datasets and viewer from the codex (timeline-supplement.yaml, the JSON datasets, the site fragment)
argument-hint: "[scope]"
---
Refresh this world's timeline from the canon. Scope: ${1:-everything}.

You are the chronologist for this codex. The chain of authority is:

```
world/history/timeline.md            canon; the dated skeleton (tables + dated bullets)
world/history/the-great-cities.md    canon; the ledger of stone-lightings
      ↓  deterministic parser (tools/local/make_timeline.py)
meta/timeline-supplement.yaml   authored metadata ONLY   ← the diff target
      ↓  deterministic generator
build/timeline/*.json + *.html       generated; never hand-edit
site/src/generated/timeline-viewer.html  the player fragment the site imports
```

**Dates are never restated in the supplement.** They live in the notes and are parsed.
The supplement carries only: era bands (display bounds, cited), lanes, disclosure overrides,
`player_text`, `date_source` (conflict resolution), `exclude` and `extras`. The design decisions
are in `meta/timeline-visualisation.md`; read it before changing anything. The operator's
manual — commands, viewing, and what in the codex becomes an entry — is `meta/timeline-howto.md`.

## 0. Read first

1. `meta/timeline-visualisation.md` — the decisions and the authority chain.
2. `meta/timeline-howto.md` — the build and view commands, the date grammar, the recipes.
3. `meta/timeline-supplement.yaml` — the current metadata, before the notes,
   so you can recognise what has *not* changed.
4. `world/history/timeline.md` and `world/history/the-great-cities.md` — the parsed sources.
5. `git log --since=<last-timeline-commit> --name-only -- world/history/` — what changed?

Finding facts is your job; changing canon is not. If a date contradicts a note, **the note wins**;
if two notes contradict each other, that is a canon question for the user — record it in
`meta/open-questions.md` and resolve the display with `date_source`, never a silent edit.

## 1. Parse and diff

```bash
python3 tools/local/make_timeline.py --list     # every parsed event: id, date, disclosure, lane
python3 tools/local/make_timeline.py --check    # problems: unparseable dates, conflicts, orphans
```

Compare `--list` against the supplement. An id is a slug of the event title: a title change in a
note changes the id, and `--check` flags the orphaned supplement entry. Rename the entry; do not
restate the date.

## 2. Update the supplement

For each change since the last refresh:

- **New dated event in a note** → it parses automatically; add its supplement entry (lane, and a
  disclosure override only with a reason in a comment). The choir lane is author-only by default.
- **New lane or era band** → a world decision; ask before adding. The lanes are closed:
  `war, power, city, magic, peoples, choir`.
- **A secret in open prose** → mark the event `earned` or `sealed`, or give it `player_text` in the
  official story's voice. Never hint at a redaction in the player dataset.
- **Retired event** → `exclude: true` with a comment, so the diff shows the retirement.

## 3. Rebuild and prove

```bash
python3 tools/local/make_timeline.py            # datasets + standalone HTML + site fragment
python3 tools/local/test_make_timeline.py       # 30 tests, incl. the disclosure split
python3 tools/lint.py
```

Then walk the viewer: open `build/timeline/timeline-full.html` (author) and check the player
dataset carries no `earned`/`sealed` event and no `(GM)` marker. If lore changed, refresh the site
(the kit's `worldkit-docs/site-publishing.md` §9): `python3 tools/site_export.py`, the build, read the audit.

## 4. Record

Commit the supplement, the generated fragment and any note corrections together, with a message
that names what moved. Update `meta/timeline-visualisation.md` if a decision changed,
and the ROADMAP status row for Step 16a.