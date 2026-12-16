---
id: topic_lore_corpus
kind: TOPIC
title: The Lore Corpus
name_status: agreed
status: agreed
engine: false
era: present
tags: []
sources: ["Design 24", "Design 23.2", "Design 23.5", "Design 07"]
---

# The Lore Corpus

**Summary:** What the codex hands the engine so that NPC agents and the narrator can know the world. It is **retrieval**, and the platform specified it in Design 24 (approved 2026-11-02, all six open items dispositioned 2026-11-11): a compiled corpus of **Lore chunks**, embedded once at publish into `authored_lore_chunks` (`pgvector`, 1536 dimensions, already provisioned), retrieved through a permission filter and then ranked. The codex owns the chunker because Design 24 §2.2 says the split rules are ours. `tools/lore_export.py` builds the chunks and measures them; the rules are normative in the kit's `worldkit-docs/world-conventions-guide.md` §7.5. Measured 2026-11-14.

## 1. The shape the engine runs

Four mechanisms, only one of which is retrieval:

| Mechanism | Answers | Why not retrieval |
|---|---|---|
| **Graph, Facts, Conditions** | "is the gate open", "does he owe her", "can this quest complete" | Outcomes must be deterministic and validatable |
| **Permission filter** (SQL `WHERE`) | "may this NPC know this at all" | Security and canon integrity cannot live in a similarity score |
| **Vector ranking** (`pgvector` HNSW) | "which of the things he knows is relevant to *this* utterance" | — the only ranking job, and the least interesting one |
| **Knowledge ledger** (`DISCLOSURE#`) | "what has the player actually been told" | Retrieval cannot remember |

Design 24 runs **two paths over one corpus and one embedding column**, differing only in the filter: the NPC path filters on `audience` and the layer that NPC believes; the narrator's answer path filters on `disclosure = open` plus the player's ledger. The narrator's scene path adds a small, capped **consistency set** that is an id lookup, not a search (§3.3 there).

The rule this places on the codex: **if a gameplay outcome depends on something, it must be a Fact, a flag or a Condition — never lore.** Chunks are texture, voice and provenance, and the answer to "what is the story here".

## 2. Decisions (2026-11-14)

| # | Decision | Why |
|---|---|---|
| 1 | **The codex emits the chunks**, not just classification metadata | Design 24 §2.2 makes the split rules ours, and only the codex knows that a `**Truth:**` line is a layer, a `Named members` roster is not lore, and `## Hooks` is design. Otherwise every prose-convention change becomes a platform release |
| 2 | **One chunk per paragraph**; a paragraph over 300 words splits at sentence boundaries; nothing is truncated | Measured: median 40 words, p90 126, p99 273. The cap bites 2 chunks in 1,555, both a single long sentence |
| 3 | **Audience is derived by rule** (the kit's `worldkit-docs/world-conventions-guide.md` §7.5), with `**Known by:**` as the author's override; emitted as groups and tiers, never as NPC ids | NPCs already declare `race`, `groups: [{id, rank}]` and `home`, so the burden is near zero — and a roster edit must not re-embed the corpus |
| 4 | **Only `sealed` needs a named reveal path** | `earned` is reached by a generic authored path (an NPC in the audience, a document, a check). A per-chunk path would be 376 authored Conditions for no gain; the rule that protects Facts must not be inherited by prose |
| 5 | **Ask the platform to keep resolved audience out of the chunk hash** — filed as a PR-14 amendment | As specified, a chunk's content hash includes its NPC-id audience, so adding one warden would re-hash and re-embed every chunk that faction can see |
| 6 | **Measure before A4 freezes top-k** — `tools/lore_export.py --json` is that report | The platform's two numbers (top-k, token cap) cannot be set before the chunk distribution is known, and A4's acceptance criterion asks for exactly this |

## 3. The numbers (2026-11-14)

`python3 tools/lore_export.py` over the 366 notes of `world/` (326 of them carry lore):

| Quantity | Value |
|---|---|
| Chunks | **1,555** |
| Words / tokens | **86,946 / ~116,000** |
| By class | `open` 1,053 · `earned` 456 · `sealed` 46 |
| By layer | `truth` 1,510 · `official` 16 · `myth` 16 · `rival` 13 |
| Chunk length | median **40** words, p90 **127**, p99 **273**, max **310** |
| Over the 300-word cap | **2** (a single sentence each) |
| Audience scope | `world` 1,379 · `self` 76 · `zone` 56 · `faction` 44 |
| Chunks in scope for one NPC | min 1,380, median **1,387**, max 1,391 (of 1,555) |
| Chunks with a subject beyond their own topic | **66%** |
| Chunks per non-topic subject | median **7**, p90 26, max 106; 211 of 290 subjects select ≤ 12 |

### 3.1 Three conclusions that change the design

1. **Audience is a permission gate, not a selector.** 89% of the corpus is `world`-scoped (it is public knowledge, which is correct), so the audience filter removes about 10% and every NPC is in scope for ~1,387 chunks. Design 24's top-k therefore **cannot be reached by the audience filter**, and the ranking step must carry the load. Anything that assumes "the NPC's audience is a prompt-sized set" is wrong by two orders of magnitude.
2. **The wikilinks are the subject index.** Extracted from prose alone, only 0.3% of chunks had a subject beyond their own topic; taken from the `[[links]]`, 66% do, and a subject selects a median of **7** chunks. That is what makes retrieval land in top-k range — so *linking what a sentence is about* becomes an authoring rule, not a courtesy.
3. **The whole corpus would fit in a modern context window (~116k tokens), and that is the trap.** Stuffing it removes the audience gate by construction — every NPC would hold all 46 `sealed` chunks — and pays 116k tokens per turn. Design 24's answer path exists precisely to avoid this.

## 4. The chunk record

`tools/lore_export.py` emits one record per chunk (Design 24 §2.1's fields, plus `_`-prefixed exporter-only traceability):

| Field | Meaning |
|---|---|
| `id` | **A logical id**, `lore_<topic>_<heading>_<ordinal>`: stable, diffable, never content-addressed. The compiler owns the content hash, and per decision 5 the audience must not enter it |
| `topic` | The note it came from |
| `heading` | The section (`Summary`, `Details`, `Secrets`, `Keystone secrets`, `Folklore`, …) |
| `layer` | `truth` / `official` / `myth` / `rival`. Default `truth`; a history event's `**Official:**`, `**Myth:**`, `**Rival:**` and `**Truth:**` lines each become their own chunk |
| `disclosure` | `open` / `earned` / `sealed`, from `disclosure.classify` — imported, never re-derived |
| `audience` | `{scope: world}` or `{scope: self\|zone, about: <id>}` or `{scope: faction, groups: [...], tiers: [...]}` |
| `reveal_when` | The words after `**Reveal when:**`, `earned` only, until the platform accepts a Condition |
| `subjects` | The note's own id plus every wikilink target that resolves to an entity, and any literal ids |
| `text` | The prose, links flattened to their labels, `[OPEN]` stripped |
| `_source`, `_line`, `_kind`, `_words` | Exporter only; never emitted to the engine |

## 5. Not built yet

- **The write into the Game Ready Repository.** `LORE` is not an entity kind in `packages/authored-content`, so `--json` is the hand-off. When A4 lands a schema, the emitter is a thin writer over `build_chunks()`.
- **Embedding.** The platform embeds at publish, once per content hash (Design 24 §2.5). The codex never embeds.
- **The eval set that proves it.** Step 14a writes the leak and belief-fidelity cases; this note only supplies the corpus they run against.

## 6. Open questions

- **[OPEN]** Whether `## Folklore` (the drafted open face of an earned note) should be a `myth` layer chunk or an `open` `truth` chunk. It is currently `truth`, because it states local belief as fact of the place, not as the myth of the truth.
- **Decided 2026-11-14: a zone is a widening filter, not a hard one.** A scene's candidates are `subjects` ∩ (the scene's zone ∪ its parent) ∩ audience, then ranked — because audience removes only ~10% of the corpus and `subjects` alone still leaves the whole World reachable. Filed with the PR-14 amendment so it lands in the retriever contract, not in the chunk. Zones themselves are the kit's `worldkit-docs/world-conventions-guide.md` §5.3 and [[game-ready-pipeline]] §9.1.

See also: the kit's `worldkit-docs/world-conventions-guide.md` §7.5, and a world's `author-docs/game-ready-pipeline.md`, `author-docs/mechanics-gap-register.md` and `author-docs/open-questions.md`.
