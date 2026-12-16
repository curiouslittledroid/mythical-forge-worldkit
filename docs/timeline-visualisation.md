---
id: topic_timeline_visualisation
kind: TOPIC
title: Timeline Visualisation
aliases: [Timeline viewer, Interactive timeline]
name_status: working
status: working
engine: false
era: present
tags: []
---

# Timeline Visualisation

**Summary:** The design for an interactive HTML/JavaScript timeline of the first world's history, in two versions (player and author), built from the codex by a script and refreshed like the atlas. Decisions from the design interview live here; the dated canon stays in [[timeline]] and the era notes. **How to build, view and feed it: [[timeline-howto]].**

## Details

### Decisions (round 1, agreed with the user)

| # | Decision |
|---|---|
| 1 | **Events are pulled from document text**, not hand-maintained as a parallel list. A script builds the event list from the codex (mechanism decided in round 2 below). The atlas pattern ([[atlas-howto]]) is the model for the authority chain, adapted: the dates already live in [[timeline]], so they are not duplicated into an authored YAML. |
| 2 | **Refresh:** a `/timeline-refresh` prompt (mirroring `/atlas-refresh`) plus a deterministic generator, `tools/make_timeline.py`. The generator is re-runnable any time; the site refresh workflow picks up the player artefact. |
| 3 | **Date model:** canonical unit is T0-relative years (fractional for sub-year events). Each date carries a precision (`exact`, `circa`, `span`); fine-grained events use year + day-of-year per [[calendar]]. Display toggles T0 / CY / years-ago labels. Fuzzy dates render as soft-edged bars, never false-precision points. |
| 4 | **Scope v1:** the [[timeline]] Anchors table, all its Detailed events, the five era bands, the four Wars of the Gap, and the fourteen great-city stone-lightings ([[the-great-cities]]). Recurring festivals, testimony-book events and campaign/thread events are deferred. |
| 5 | **Form:** a horizontal, zoomable SVG/Canvas timeline — era bands as background, events in category lanes, pan/zoom from ~7,200 years down to days, click for a detail card linking to the codex. Self-contained vanilla JS, no CDN dependencies, Dust Road visual direction ([[site]]). |
| 6 | **Two versions, one viewer:** the generator emits `timeline-open.json` (player) and `timeline-full.json` (author); one HTML viewer loads either. The player version ships in the site export; the author version is generated locally in the vault and never exported. |
| 7 | **Player truth policy:** the player dataset uses the official story / popular myth where the truth is sealed, and omits sealed-only events entirely. No hint that a redaction exists (the kit's `worldkit-docs/site-publishing.md` section 2). |
| 8 | **Ownership:** built in `tools/local/` with world data, like `make_atlas.py`. Promotion to the worldkit is a later, separate decision. |
| 9 | **Site placement:** a dedicated player page at `/timeline/` in the site navigation (`world.config.yaml`), linked from the [[timeline]] codex entry. |

### Decisions (round 2, agreed with the user)

| # | Decision |
|---|---|
| 1 | **Extraction: parser + small supplement.** `make_timeline.py` deterministically parses [[timeline]] (Anchors table, conflicts table, dated bullets) and [[the-great-cities]]' ledger table (`Settled` column). An authored supplement, `author-docs/timeline-supplement.yaml`, holds only what the notes don't carry: lane, disclosure overrides, `player_text`, and extra events. The parser reports dated lines it cannot parse; the `/timeline-refresh` agent fixes drift, then rebuilds. |
| 2 | **Date grammar:** `T0`, `~T0 − 6,300`, `T0 − 45 to T0 − 25`, `T0 + 40 to + 150` (short form), `T0 + 700 onward` (open-ended span). Sub-year extension `T0 + 900, day 194` (day-of-year per [[calendar]]); the schema supports it from day one even though v1 has no such events. |
| 3 | **Lanes (closed, v1):** era bands as background, plus six lanes — `war`, `power` (foundings, politics, the Concord), `city` (stone-lightings, deaths, the Staircase), `magic` (leylines, waygates, wardstones), `peoples` (Ketheri, gnomes, fae), `choir` (author-only by default). |
| 4 | **Per-event disclosure:** inherits the source note/section's disclosure by default; the supplement can override per event and supply `player_text` (official-story framing) where the truth is sealed. Sealed-only events are omitted from the player dataset entirely. |
| 5 | **Author viewer, v1:** lane filters, a disclosure filter (show/hide sealed), sealed events visually marked, click-through to the vault note. Who-knows-what tier colouring deferred. |
| 6 | **Site page ownership:** `/timeline/` is a **fourth world-owned page** alongside `index/about/follow` (amends ROADMAP decision 11); generated assets live in `site/public/timeline/`. The sync never touches it; the exporter audit covers the published dataset. |
| 7 | **Circa rendering:** no invented uncertainty windows. Spans are soft-edged bars, circa points are diamonds with a `~` label, exact points are solid marks; the approximation is always labelled at deep zoom. |

### Authority chain

Notes ([[timeline]], [[the-great-cities]]) → `tools/make_timeline.py` (parser) + `author-docs/timeline-supplement.yaml` (authored metadata) → generated `timeline-open.json`, `timeline-full.json` and the HTML viewer. Generated files are never hand-edited. Dates keep their single home in the notes; the supplement never restates a date that a note already carries.

**Home (decided with the user):** this note and the supplement live in `meta/`, not `world/` — `world/` is exclusively lore, and neither file is lore. This note is a decisions document (like [[site]]); the supplement is authored tooling metadata (like the atlas's `maps/atlas-features.yaml`, but with no subsystem folder of its own). A side effect worth naming: as an `open` TOPIC under `world/`, this note was briefly exported as a player page; in `meta/` it is design material and never publishes.

## Implementation

- **Task 1 done (parser + supplement + generator):** `tools/make_timeline.py` (stdlib only, imports the kit's `lint`/`disclosure`/`yaml_subset`), `author-docs/timeline-supplement.yaml`, `tools/test_make_timeline.py` (29 tests). Builds `build/timeline/timeline-full.json` (59 events) and `timeline-open.json` (40). `--check` validates, `--list` prints ids for the supplement. Output is deterministic (no timestamps), so a rebuild diffs cleanly.
- **Task 2 done (viewer):** `tools/timeline_viewer.html`, a fragment scoped under `#tl-app` — SVG pan/zoom, era bands, six lanes, detail cards, T0/CY/years-ago counts, author disclosure filters, Dust Road tokens. The generator embeds each dataset (file://-safe) and writes one standalone HTML per version. Verified by headless-Chrome screenshots at full-history and Fall zoom.
- **Task 3 done (site):** `site/src/pages/timeline.astro` (the fourth world-owned page) imports the generated player fragment (`site/src/generated/timeline-viewer.html`); a Timeline doorway card on the landing page. The player dataset's lane list is filtered at build time (no choir lane) and carries no `(GM)` marker; player prose drops author citations. **Lanes are fixed for the session** (user correction): they never collapse when a zoom or pan leaves one empty. Verified in the Astro build and screenshots of `/timeline/` and a deep-history zoom.
- **Task 4 done (refresh):** `.pi/prompts/timeline-refresh.md` (mirrors `/atlas-refresh`); `site.yml` runs the generator and its tests before the Astro build.
- **Kit request (nav hook):** the theme's header nav is kind-driven with no extra-links config, so `/timeline/` is discovered via the landing doorway and the codex entry for now. A kit hook for world-owned nav links would let it sit in the header; promotion of the whole viewer to the kit remains a separate decision.
- **Merge rules:** an anchor and a bullet with the same title-slug merge (circa wins on a precision-only difference); a genuine date conflict is a `--check` failure until the supplement sets `date_source`.
- **Ledger lightings inherit `## Secrets` (earned):** promoting any stone-lighting to the player dataset is a per-event decision, not yet made.

- **Round 4 (canon, decided with the user):** elves and dwarves had no deep-history presence on the timeline. Seven dated bullets added to [[timeline]], all from existing canon: the untouched peoples (span −6,300 to −5,100), the Departure and the Closing of the Door (~−5,100), the delvers born (Ruin-Years span), dwarven contract law (Rise proper span), the elven founding claim (~−2,000, official framing with the inheritance truth as `gm_text`), and the elves cutting the wardstones at Ondrelith (~−800). All in the `peoples` lane. The Ondrelith entry is built from the **open** `### The elves` section and the open Tithe bullet — the explicit "cut and priced" sentence sits in `## Secrets` and stays earned.

## Open questions

- **Resolved (user, round 3):** the Vendetta's bullet now reads `~T0 + 700 onward, unresolved`, matching the conflicts table and [[wars/_index]]; the `date_source` crutch is gone.
- **Resolved (user, round 3):** the Quiet Fever and first Hushed mechanisms moved to [[timeline]]'s sealed `## Keystone secrets`; the open bullets carry the truth ledger's official story (the tariffs-and-quarrels / Pale Lords curse; the Wrights' Sacrifice), so both events publish in official framing.

## Links

[[timeline]], [[calendar]], [[the-great-cities]], [[atlas-howto]], [[site]], [[truth-ledger/_index]], [[timeline-howto]]