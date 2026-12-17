# The tools

**Summary:** The reference for `tools/`: every script, what it is for, its flags, and the document
that explains it. **Which script to run, and when is the other document** — the task-first map is
the kit's `worldkit-docs/tooling.md`.

The scripts that read a world codex and produce the things made from it: the Game Ready
Repository, the public site, the atlas, the timeline, the plot web, a campaign's dataset — and the
checks that keep the vault honest.

**Nothing here is specific to one world.** Every world value lives in `world.config.yaml` at the
vault root and in the world's fenced vault blocks, both read by `kit_config` (Python and Node).
A script that needs to know the world's name, its section list, its era vocabulary or where its
flags note lives asks the config. The design and the reasoning are the kit's, in its own
`docs/extraction.md`; a world does not receive that file.

Standard library Python 3.12+; Node 18+ for the transformer and the site.

## Setup: the engine's schemas

The Node tools read the engine's own schemas and its YAML implementation. They come
from one of two places, and `tools/kit_config.mjs` is the only code that decides which:

| Source | When | How |
|---|---|---|
| **The published package** — `@curiouslittledroid/authored-content`, pinned exactly in this repository's root `package.json` | The default, and what CI uses | `export NODE_AUTH_TOKEN=<a PAT with read:packages>`, then `npm install`. The repository's `.npmrc` points at GitHub Packages; without a token the install is a 401 |
| **A local checkout** — `packages/authored-content` in the platform repository | Developing an unreleased schema change | `export MYTHICAL_FORGE_ROOT=/path/to/mythical-forge/main` — it wins when set |

A tool that finds neither stops immediately and names the install — the token and `npm install` —
because the message is written for an author, who has the vault and nothing else; the checkout is
for developing a schema change and is never offered as the way to get started. A
`MYTHICAL_FORGE_ROOT` pointing somewhere without `packages/authored-content` is its own loud error,
rather than a stray `require` much later. In a bare-repo-plus-worktree layout the path is the
*worktree* (`.../mythical-forge/main`), not the parent.

## Configuration

| File | What it is |
|---|---|
| `world.config.yaml` | The world's identity, the ids of the notes the tools need, the feature switches, and the site's plumbing. Validated strictly: an unknown key is an error. |
| `kit_config.py` / `kit_config.mjs` | The readers. `path_of("flags")` resolves a config name to a note **by id**; `block("eras")` parses a vault block. Run `python3 tools/kit_config.py` to print what the tools see. |
| `yaml_subset.py` | The strict YAML reader, shared by `kit_config.py` and `atlas_yaml.py`. A world file that steps outside the subset is refused with a `file:line`. |

A world's `features:` switch turns subsystems off. A tool that belongs to an off feature refuses
to run rather than guessing.

## The scripts

`worldkit-docs/` is the folder this document is in. Where a script has a document of its own it is
named; the rest are described here.

| Script | What it does | Explainer |
|---|---|---|
| `kit_config.py` | Reads the world config and its blocks. Import it; also runnable to print a summary. | — |
| `kit_config.mjs` | The same, for Node. `loadConfig()`, `mfRoot()`, `block()`, `notePath()`. | — |
| `yaml_subset.py` | The strict YAML reader behind both config readers and the atlas. | — |
| `lint.py` | The vault linter (standard-library Python only). | `worldkit-docs/world-conventions-guide.md` §16 |
| `check_workflows.py` | Loads every `.github/workflows/*.yml` far enough to find a **duplicate key**. A lenient parser keeps the last one; GitHub refuses the file, and the workflow then appears in Actions named by its path, failing every run. Writes nothing. | — |
| `check_citations.py` | Resolves every `§N` citation against the document it names and fails on one that does not exist. `--as-world` checks the documents in the layout a world holds them in, beside the demo world. | `worldkit-docs/world-conventions-guide.md` §16.1 |
| `check_doc_examples.py` | Checks the world-facing documents themselves (and, with `--all`, the whole machinery): every engine id they name must exist in the demo world (`example-world/`) or be an obvious placeholder, and none of the extracted world's phrases may appear. | — |
| `check_config.py` | **Does the config agree with the vault?** Every `vault.notes` id resolves to a note that carries the right block; the blocks are shaped right; no two site sections claim a kind; a published tag is in the world's vocabulary; the Python and Node readers agree about this config. Exit 1 on errors only — a warning and a `REPLACE` note never fail. The first check on the vault in `verify-world.sh`. | `worldkit-docs/world-conventions-guide.md` §16 |
| `disclosure.py` | The effective disclosure class of every lore section; `--list` shows the sections still unreviewed; `--check` exits 1 if there are any (run it before a commit). Its `classify` is the reference for the corpus export. | `worldkit-docs/world-conventions-guide.md` §7 |
| `voice_lint.py` | Checks each testimony against its teller's voice sheet: vocabulary the teller never says, and places outside their range. | `worldkit-docs/testimony-guide.md` |
| `voice_stale.py` | Reports accounts that claim to describe the present but whose surrounding canon has moved since. Reads the present year from the `chronology` block. | `worldkit-docs/testimony-guide.md` |
| `lore_export.py` | Builds the **Lore corpus** — one chunk per paragraph, layer-split history events, derived audience, wikilink subjects — and prints the calibration report. `--json PATH` writes every chunk record. | `worldkit-docs/world-conventions-guide.md` §7.5 |
| `transform.mjs` | Codex → Game Ready Repository. Deterministic. | `worldkit-docs/world-conventions-guide.md` §9.4 |
| `validate-world.mjs` | Validates a generated Game Ready Repository with `@curiouslittledroid/authored-content`. | — |
| `thread-check.mjs` | Flag registry (declared, set, read), own-stage guards, references inside Conditions and Effects, thread interface. | `worldkit-docs/thread-pattern.md` |
| `simulate-world.mjs` | The idle-world and scenario simulator; generates fast-forward start states; reports coverage. | `worldkit-docs/simulate-world.md` |
| `verify-world.sh` | **A world's pipeline proof.** Copies the vault to a throwaway directory and runs the whole pipeline on the world's **own** content: lint → disclosure → transform → validate → thread-check → voice → every scenario in `vault.scenarios`. **It overlays nothing.** `verify-kit.sh` (in the kit) proves the **toolchain** against the demo world; this proves the **world**. | `worldkit-docs/tooling.md` |
| `site_export.py` | Exports the **player-facing site content** from the `open` part of every section. Imports `disclosure.classify`; never re-derives it. Emits `site.json` so the Astro build gets the world's branding. | `worldkit-docs/site-publishing.md` |
| `site_link_check.py` | Fails the build on any internal link to a file that does not exist. | `worldkit-docs/site-publishing.md` |
| `site_audit_report.py` | Prints the publish audit into a CI run summary; `--strict` gates the build. | `worldkit-docs/site-publishing.md` |
| `sync-tooling.sh` | **A world's updater.** Fetches a release tag of the worldkit and replaces this repo's `tools/` (except `tools/local/`), the kit's documents into `worldkit-docs/`, the templates and the theme. It is the one command that moves a world's `TOOLING_VERSION` pin, and its diff is the whole review surface. It fetches the released **payload** (an archive, no token needed) and falls back to a clone; with no tag it takes the newest, `--archive FILE` syncs from a file with no network at all, and `--dry-run` writes nothing. | `worldkit-docs/tooling.md` |
| `build_payload.py` | **The kit's release tool**: builds the tarball a world syncs from — deterministic, digested, and reduced to what a world receives. `--check` validates one. It ships here because `tools/` is copied whole; in a world it has nothing to build, and says so. | — |
| `verify-payload.sh` | **The payload's own proof**, run in CI on every commit: the payload lints a vault, a sync from the payload alone places everything, and a second sync changes nothing. | — |
| `check-guide.mjs` | Checks every `yaml` block in the campaign authoring guide against the engine's schema. The guide is a kit document, so its path is **resolved**, not hardcoded: `template/worldkit-docs/` in the kit, a world's `worldkit-docs/`, or an argument. | `worldkit-docs/campaign-authoring-guide.md` |
| `sync-agent-protocol.py` | Writes the kit's `worldkit-docs/agent-protocol.md` into `AGENTS.md`, between the marked region. `--check` fails on drift and is what CI runs. A world's `AGENTS.md` is its own brief plus this region; the protocol is duplicated on purpose, because an agent may never follow a link out of the repository, and the duplication is kept honest by this tool. | `worldkit-docs/agent-protocol.md` |
| `atlas_yaml.py` | Reads and validates `maps/atlas-features.yaml`. | `worldkit-docs/atlas-guide.md` |
| `atlas_tables.py` | Renders `maps/atlas-features.md` from the YAML; `--check` fails if it is stale. | `worldkit-docs/atlas-guide.md` |
| `atlas_diff.py` | Compares the YAML with `HEAD` or a file; reports added, removed, moved and changed features. | `worldkit-docs/atlas-guide.md` |
| `atlas_previews.sh` | Renders the PNG previews (macOS + Chrome). | `worldkit-docs/atlas-guide.md` |
| `make_atlas.py` | Renders the SVG sheets, one per plate, into `maps/svg/`, from `maps/atlas-features.yaml` and this world's presentation in `author-docs/atlas-style.yaml` (the kit ships a skeleton; the tool **warns** when it is missing or thin). `--check` validates only; `--out DIR` writes elsewhere. | `worldkit-docs/atlas-guide.md` |
| `make_timeline.py` | Builds the timeline datasets from the eras note `world.config.yaml` names and `author-docs/timeline-supplement.yaml` (the kit ships a skeleton): `build/timeline/timeline-open.json` (player) and `timeline-full.json` (author), plus a self-contained HTML viewer per version. `--check` validates, `--list` prints the parsed events. | `worldkit-docs/timeline.md` |
| `timeline_viewer.html` | The viewer template `make_timeline.py` embeds each dataset in. | `worldkit-docs/timeline.md` |
| `make_plotweb.py` | Builds the plot-web dataset, the viewer, the Obsidian canvases and the interaction grid from the thread cards and the flag register. Reads this world's clusters from `author-docs/plotweb-clusters.yaml` (the kit ships a skeleton) and **warns** when a thread has none. `--check` validates, `--list` prints the threads and couplings. | `worldkit-docs/plot-web.md` |
| `plotweb_viewer.html` | The viewer template `make_plotweb.py` embeds the dataset in. | `worldkit-docs/plot-web.md` |
| `make_campaign.py` | Builds a campaign's dataset and viewer from the CAMPAIGN/OVERLAY/MODULE/QUEST blocks, the thread cards, the flag register and the scenario gates, and reports the **gaps** (which are the product). `--campaign <slug>`, `--check` (exit 1 on an ERROR only), `--list`, `--brief`, `--what-if`. | `worldkit-docs/campaign-workbench.md` |
| `flowyaml.py` | The reader for the **engine blocks'** YAML subset: block and flow mappings, nested. The kit's `yaml_subset` refuses flow mappings by design; engine blocks use them everywhere. | `worldkit-docs/campaign-workbench.md` |
| `campaign_viewer.html` | The viewer template `make_campaign.py` embeds the dataset in. | `worldkit-docs/campaign-workbench.md` |
| `local/` | **The world's own tools**, and the one part of `tools/` the kit never writes: `local/README.md` says what goes here and what it may assume. Everything else there is the world's, committed and never sync-ed. | — |

## Transformer and thread tools

```
node tools/transform.mjs [--out <game-ready-repo>]
node tools/validate-world.mjs [--repo <game-ready-repo>]
node tools/thread-check.mjs   [--repo <game-ready-repo>]
node tools/simulate-world.mjs --coverage   # every scenario; --quiet for results only; --md for a table
node tools/simulate-world.mjs campaigns/<campaign>/scenarios/<name>.yaml   # one scenario, full timeline
```

The Game Ready Repository defaults to `world.game_ready_repo` in the config; the flags note is
found by the id in `vault.notes.flags`; the overland entity id comes from `world.overland`.

- Reads notes in `world/` and `campaigns/` whose frontmatter is `engine: true`.
- Extracts fenced `engine` blocks; assembles `OVERLAND_NODE` / `OVERLAND_EDGE` fragments into the
  overland graph; converts `distance_km` → whole `distance_miles`.
- Reads the world's flags from the `flags` block into `manifest.yaml`.
- Resolves `_known_by_groups` / `_believed_by_groups` to NPC ids (`worldkit-docs/world-conventions-guide.md` §9.5).
- Never writes `author_id` or `world_id` except in `manifest.yaml`.

A scenario scripts the player (`quest:`, `kill:`, `move:`) and other threads (`inputs:`), then
asserts flags, events, edges, locations and Want states. `start: { fast_forward: <stage flag> }`
generates and applies a Campaign start state. `transform.mjs` also writes `codex-threads.yaml`
beside the Game Ready Repository: each thread's members and interface. Tooling only; not an entity.
