# `author-docs/` — what the worldkit seeded, and what is yours to fill in

**This folder holds a world's own documents.** The worldkit seeds each one so a new world is not
faced with a blank page, and every one of them is meant to be **written by the author**: the notes
the canon digest, the registers and the site all read are the ones you write here, not the ones the
kit shipped.

**A sync never overwrites anything in this folder.** What you write stays. The one exception is this
README, which is the kit's and is updated in place.

Nothing here is extracted by the transformer, and nothing here is published to the site. Only
`world/` and `campaigns/` are. A document in this folder is either a note — with frontmatter and an
id, so wikilinks to it resolve — or a file a tool reads.

## The kit seeds these, and you fill them in

Every one carries `REPLACE` markers. `grep -rl REPLACE author-docs/` lists the ones still waiting;
`python3 tools/check_config.py` prints a **NOTE** for each and never fails on one, because a world
that was just forked is not a broken world.

| Document | What it wants |
|---|---|
| `canon-digest.md` | the one-to-two page summary of the canon. Read it before the detailed notes, and keep it true as they change |
| `world-conventions.md` | this world's decisions on top of the kit's rules — the folder shape it chose, the headings it adds, its vocabularies, its keystones. The rules themselves are the kit's `worldkit-docs/world-conventions-guide.md` |
| `site.md` | what this world's site is, and the `site-vocabulary` block the exporter reads |
| `tag-vocabulary.md` | the tags this world's notes may carry, and which of them earn an index page |
| `testimony.md` | this world's testimony device: its book, its cast, its voice sheets. The how-to is the kit's `worldkit-docs/testimony-guide.md` |
| `timeline.md` | the eras note: the dated skeleton the timeline tool parses. Which note this is, is `vault.notes.eras` in `world.config.yaml` |
| `names.md` | the placeholder table, generated from every note's `name_status`. A world names things as it goes; this is where the names it has not settled are collected |

## The kit seeds these as empty skeletons a tool reads

They carry a `schema:` and empty lists rather than `REPLACE`, because empty is a valid answer and a
tool can say exactly what it is missing.

| File | Read by | Until it is filled |
|---|---|---|
| `timeline-supplement.yaml` | `tools/make_timeline.py` | the tool **warns** about every part you have not filled — the lanes, the era bands, the T0 offset. It never fails for it |
| `plotweb-clusters.yaml` | `tools/make_plotweb.py` | the tool **warns** (`PW015` when it is empty, `PW008` per thread with no cluster) and paints every thread unclustered |
| `atlas-style.yaml` | `tools/make_atlas.py` | the tool **warns** about every part you have not filled — the labels, the style maps, the legend — and draws the sheets in default ink, unlabelled |

## You write these as the world grows

The kit seeds a starter and a shape; what goes in them is the world's history of its own decisions.

| Document | What it is for |
|---|---|
| `open-questions.md` | everything the world has raised and not settled, with the owner and the state. An `[OPEN]` item belongs here, not as prose inside a note |
| `mechanics-gap-register.md` | the mechanics the engine cannot express yet, and the workaround in use |
| `world-events-design.md` | how this world's plot web is built: which threads exist, and how they interlock |
| `game-ready-pipeline.md` | how this world's codex reaches the engine |
| `_index.md` | the folder's index: the note that lists what is here and links the vault. Add to it as you add documents |

## Where the rules live

This folder is a world's; the kit's documents are in `worldkit-docs/` and are read, never edited.
The kit's `worldkit-docs/_index.md` lists them, and one of them — `world-conventions-guide.md` — is
the guide this folder's decisions are made against.
