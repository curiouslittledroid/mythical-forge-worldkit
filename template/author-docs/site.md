---
id: topic_site
kind: TOPIC
title: The Public Site
name_status: working
status: working
engine: false
---

# The Public Site

**Summary:** What this world's public, player-facing site is — its audience, its landing copy, its
look, and how far it has got — and the `site-vocabulary` block the exporter reads. **The mechanism —
the publish axis, the redaction rules, the audit, the page shape, the stack and the deploy — is the
kit's `worldkit-docs/site-publishing.md`.** Cite it as "the kit's `worldkit-docs/site-publishing.md` section N"; never
by wikilink. This note holds only what is this world's.

**Status:** `REPLACE` — not published, in progress, or live at <url>. A world that is not going
public deletes the `site` feature from `world.config.yaml` and the `site/` directory.

## 1. Purpose and audience

- **Audience:** `REPLACE` — players at the table, or strangers on the internet?
- **Purpose:** `REPLACE` — one sentence on what the site is for.
- **The rule that follows from the audience:** `REPLACE` — what the site will and will not show, in
  terms a reader can check. Say it on the site itself if it is a promise.
- **Is the codex repository private?** `REPLACE` — if it is public, every secret ships with it and
  the audit is decoration.

## 2.4 The site's own judgement calls

`REPLACE` — anything the world has decided about publishing that the rules do not settle: a Summary
that says too much, a note that must stay dark, a page worth re-reading every session. Delete this
section if there is nothing.

## 4. The landing page

The section list is `world.config.yaml` → `site.sections`, and the doorways are `site.doorways`.
What the landing page itself carries is this world's:

- `REPLACE` — the hero image, the wordmark and the tagline.
- `REPLACE` — the world in a few paragraphs.
- `REPLACE` — what this is (a world bible, built to run in the engine).
- `REPLACE` — the doorways, the tone lines from [[what-to-expect]], and the content descriptors.
- `REPLACE` — the follow form, the footer and the author credit.

## 5. Visual direction

`REPLACE` — the look, decided once and then held. The theme reads it from this world's own stylesheet
and config, so a world that wants another look changes its own file, not the kit's.

- **Palette:** `REPLACE`
- **Texture:** `REPLACE`
- **Type:** `REPLACE`
- **Layout:** `REPLACE`
- **Motion:** `REPLACE`
- **Accessibility:** `REPLACE`

## 10. Launch state

`REPLACE` — the world's own record of how far the site has got: what is done, what is next, and what
blocks the launch. The build's numbers are in `site/audit/latest.json`; there is no reference figure
to match.

## The site vocabulary

The block below is the world's answers about its own site. `tools/site_export.py` reads it by the id
`vault.notes.site_vocabulary` names — this note. The mechanism is the kit's
`worldkit-docs/site-publishing.md` §3.3.

```site-vocabulary
published_tags: [REPLACE]

keystones: []

plot_web_surfaces: []
```

- **`published_tags`** — the tags that earn an index page: twelve to twenty is browsable, sixty is a
  maze. The vault's own tag vocabulary is [[tag-vocabulary]].
- **`keystones`** — the sealed truths the audit's `keyword_hits` scans for. `[]` switches the scan
  off, so `keyword_hits: 0` proves nothing until the list is filled.
- **`plot_web_surfaces`** — thread names that are also ordinary in-world vocabulary; each needs a
  reason. Anything else is a leak to fix at source.
- **`what_to_expect`** — the tone lines from [[what-to-expect]], copied here verbatim once written.
- **`tag_labels`** — how a published tag reads on a page; a tag with no entry falls back to its slug.

## Links

[[tag-vocabulary]], [[what-to-expect]], [[open-questions]]
