---
description: "Reference: the prompts the kit ships, what each one does, and how to use them"
---
# The Kit's Prompts

**Summary:** Every prompt the kit ships, what each one is for, and how to run it. In a world this
folder is `.pi/prompts/`; the kit's copies live in `template/.pi/prompts/` and
`tools/sync-tooling.sh` copies them **by name** on every sync. A world's own prompts in this folder
are left alone.

A prompt is a **Pi prompt template**: the filename is the command (`atlas-refresh.md` is
`/atlas-refresh`), the frontmatter's `description` is what command completion shows, and
`argument-hint` shows its arguments. Each is a **sequence of steps, not the authority**: the
mechanism lives in the document named in the last column, and `AGENTS.md`'s session protocol and the
kit's `worldkit-docs/world-conventions-guide.md` apply to every one of them.

## The prompts

| Prompt | What it does | Arguments | The mechanism |
|---|---|---|---|
| `/atlas-refresh` | Rebuild the atlas from the codex: `maps/atlas-features.yaml`, the feature tables and the SVG skeletons. Never hand-edit a rendered file. | `[section or scope]` — default: everything | the kit's `worldkit-docs/atlas-guide.md` |
| `/timeline-refresh` | Refresh the timeline datasets and viewer from the dated notes: `author-docs/timeline-supplement.yaml`, the JSON datasets, the site fragment. | `[scope]` — default: everything | the kit's `worldkit-docs/timeline.md` |
| `/plotweb-refresh` | Rebuild the plot-web graph, the generated interaction grid and the Obsidian canvases from the thread cards. | `[scope]` — default: everything | the kit's `worldkit-docs/plot-web.md` |
| `/campaign-refresh` | Rebuild a campaign's dataset and ladder, and read its gaps as a work queue. | `[campaign-slug]` — default: every campaign | the kit's `worldkit-docs/campaign-workbench.md` |
| `/narrate-playthrough` | Run a narrated playthrough of a campaign as GM: set the scene, let the player choose, and read the world's own answer off the simulator log. | `[campaign-slug] [starting point] [ending to aim for]` — defaults: the core campaign `campaigns/_index.md` names, its opening, no steering | the kit's `worldkit-docs/simulate-world.md` |
| `/new-creature` | Design new creatures for a region or biome: the world's own creature rules first, one cause per creature, the interview, then the notes. | `<region, biome or continent>` `[how many]` — default: 3 to 6 | the world's creature rules (`world/creatures/_index.md`), `worldkit-templates/creature.md`, the kit's `worldkit-docs/world-conventions-guide.md` |
| `/image-prompt` | Author a new image prompt note in the house shape (`site/image-prompts/NN-slug.md`): the interview, canon anchors, the machine block, the prompt body and its checks. | `<slug or subject>` `[plate number]` — default: the next free one | `site/image-prompts/README.md`; the kit's `worldkit-docs/site-publishing.md`, section 6 |
| `/image-run` | Run one round of the image loop on a plate: compile the note, generate candidates, look at each, score it against the note's checks, log the round. | `<plate slug>` `[candidate count]` — default: the note's `n` | `site/image-prompts/README.md`; the kit's `worldkit-docs/site-publishing.md`, section 6 |
| `/image-iterate` | Move a plate by one named change: bump the version, edit only that clause, regenerate, compare against the last version, log the diff. | `<plate slug> <change to apply>` `[reference candidate]` | `site/image-prompts/README.md`; the kit's `worldkit-docs/site-publishing.md`, section 6 |
| `/image-accept` | Accept a candidate: verify the checks, crop to the declared ratios, place the files under `site/public/img/`, wire the hero, mark the note accepted. | `<plate slug> <candidate file or version>` | `site/image-prompts/README.md`; the kit's `worldkit-docs/site-publishing.md`, section 6 |

## How to use them

1. **Run from the repository root.** Every prompt assumes it and reads the world's values from
   `world.config.yaml`.
2. **Type the command, with its arguments** — for example:

   ```
   /atlas-refresh
   /atlas-refresh Heartland
   /campaign-refresh ferryman-demo
   /narrate-playthrough ferryman-demo
   /new-creature "the salt pans" 4
   ```

   `argument-hint` uses `<angle brackets>` for a required argument and `[square brackets]` for an
   optional one. A quoted argument is one argument, which is how a space reaches a prompt. Anything
   you leave out takes the default in the table.
3. **Read what the prompt names before it changes anything.** The prompt's own `Read first` list is
   the short one; the document in the last column is the authority.
4. **Review and commit.** A refresh prompt writes generated files (`build/`, `maps/svg/`, the
   generated interaction grid, the generated site fragments) and sometimes `author-docs/`; read the
   diff before committing.
5. **After adding or editing a prompt** in an active session, run `/reload` so Pi picks up the file.

## A world's own prompts

A world may keep its own prompts here — a playthrough runner, an authoring process, a house check.
The sync copies the kit's prompts **by name** and never deletes one of yours; a prompt the kit stops
shipping stops being copied, and your copy is left alone.

**Never hand-edit a kit prompt:** the next sync replaces it. Put a world's variation in its own
prompt, in `author-docs/`, or in `worldkit-docs/world-conventions.md`.

A prompt carries a prompt's frontmatter (`description`, `argument-hint`), not a note's — no `id`, no
`kind` — and it is not linted as a note.
