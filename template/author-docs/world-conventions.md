---
id: topic_conventions
kind: TOPIC
title: World Conventions
name_status: working
status: working
engine: false
---

# World Conventions

**Summary:** This world's decisions **on top of** the kit's rules. **The rules themselves are the
kit's `world-conventions-guide.md`**, at `worldkit-docs/world-conventions-guide.md`: the id grammar,
frontmatter, the note body, blocks, disclosure, ids and filenames. Cite it by section ("the kit's
`world-conventions-guide.md` §9.6"); never by wikilink.

**Where a rule comes from.** If it is not in this note, it is the kit's. If it is in this note, the
kit has a sensible default and this world chose otherwise, or the kit has no opinion.

## 1. Identity

| Field | Value |
|---|---|
| World id | `REPLACE` — `world_…`, in `world.config.yaml` |
| Title, slug | `REPLACE` |
| The graph's engine id | `REPLACE` — `overland_…` |
| The generated repository | `REPLACE` — a sibling directory |
| Features in use | `REPLACE` — some of `site`, `atlas`, `testimony`, `voice` |

Canon lives at the vault root; `world/` and `campaigns/` are the only extracted folders; and nothing
in the codex is authoritative for engine *shapes* — the platform's package is.

## 2. Layout: what is where in `world/`

The kit fixes the top-level contracts (`world/`, `campaigns/`, `worldkit-docs/`, …) and leaves the inside of
`world/` to the world. This world's shape:

| Folder | Holds |
|---|---|
| `REPLACE` | `REPLACE` |

## 3. The headings this world adds

The kit recognises a fixed set of headings (the kit's `world-conventions-guide.md` §10). **Every
other `##` heading is lore that publishes**, so it needs a disclosure class or
`disclosure.py --check` fails. A world declares the headings it adds deliberately:

| Heading | Meaning | Class |
|---|---|---|
| `REPLACE` | `REPLACE` | `open` · `earned` · `sealed` |

## 4. This world's vocabularies

Each is a fenced block in the note `world.config.yaml` names, so the linter enforces it and a session
edits it in Obsidian rather than in code.

| Vocabulary | Block | Note |
|---|---|---|
| Eras for `era:` | `eras` | [[timeline]] |
| The date prefix and the present year | `chronology` | [[calendar]] |
| What a `tags:` entry may be | `tags-vocabulary` | [[tag-vocabulary]] |
| The effect-only flags | `flags` | [[flags]] |
| Published tags, keystones and plot-web surfaces | `site-vocabulary` | [[site]] |

## 5. Where this world's secrets live

The rules are the kit's; these are this world's decisions on top of them.

- `REPLACE` — the sealed keystones: the truths that, printed, spoil the world. The full accounts go
  in the world's own truth ledger; the words the publish gate watches for go in [[site]].
- **Every lore section in `world/` is classified**, and `python3 tools/disclosure.py --check` stays
  clean.
- `REPLACE` — how this world's dates work: the epoch, the present year, and which note is the
  authority on each.

## 6. Style, spelling and units

- **Spelling** is `vault.spelling` in `world.config.yaml`: `REPLACE` (`british` · `american` · `off`).
- **Units are metric** (km, m, kg) throughout the codex; the transformer converts to the engine's
  imperial. That is the kit's law, not a choice.
- `REPLACE` — how this world writes dates, and where a name collision is ruled on ([[names]]).

## 7. Pointers to the kit's rules

| If you want | Read |
|---|---|
| Ids, filenames, frontmatter fields, the status flow | the kit's `worldkit-docs/world-conventions-guide.md` §5, §6 |
| What may be published, and how a secret is marked | the kit's `worldkit-docs/world-conventions-guide.md` §7; [[site]] for this world's vocabulary |
| Fenced blocks, engine blocks, block homes, group knowledge | the kit's `worldkit-docs/world-conventions-guide.md` §8, §9 |
| The note body, and what counts as lore | the kit's `worldkit-docs/world-conventions-guide.md` §10; this note's headings, above |
| The thread pattern, guards and resolution classes | [[world-events-design]] |
| Authoring a thread, a Campaign, its Modules and Quests | the kit's `worldkit-docs/campaign-authoring-guide.md` |
| Writing a testimony | [[testimony]] |
| What the engine cannot express yet | [[mechanics-gap-register]] |
| The lint codes and their meaning | the kit's `world-conventions-guide.md` §16 |

## Links

- The kit's rules: `worldkit-docs/world-conventions-guide.md`
- [[canon-digest]], [[open-questions]], [[names]], [[mechanics-gap-register]], [[tag-vocabulary]],
  [[site]], [[testimony]], [[world-events-design]]
