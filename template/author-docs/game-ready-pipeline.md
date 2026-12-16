---
id: topic_game_ready_pipeline
kind: TOPIC
title: The Game Ready Pipeline
name_status: agreed
status: agreed
engine: false
era: present
tags: []
sources: ["Design 23", "Design 23.2", "Design 23.4", "Design 24", "ADR-0005", "ADR-0003", "Design 07"]
---

# The Game Ready Pipeline

**Summary:** How the Game Ready Repository reaches the engine. The YAML is **authoring source**, not a database seed: nothing imports it into DynamoDB or RDS. It is pushed as a bundle, validated, **compiled to canonical JSON keyed by content hash**, stored in a **private S3 bucket**, indexed by a small **DynamoDB** table, and projected into **derived PostgreSQL** rows that are only there to seed a sandbox's graph by zone. The engine then reads entities lazily from S3, pinned to the Campaign version the sandbox started on. Written 2026-11-14; the contract is platform-approved, the implementation is not built (see §8).

## 1. The contract in one picture

```
codex note (engine: true, fenced `engine` block)
   │  python3 tools/lint.py, tools/disclosure.py
   ▼
tools/transform.mjs            deterministic, no LLM, no author_id / world_id
   ▼
<world>-gameready/             ← the Game Ready Repository (a World Repository, Design 23 §4.1)
   │                              YAML, one file per entity, git-tracked, never hand-edited
   │  cli/author-cli validate | diff | playtest | publish
   │  ── bundle (tar.gz + sha256), authenticated as the Author ──▶
   ▼
services/author-api            re-validates with packages/authored-content (never trusts the client)
   │  compile → canonical JSON (RFC 8785) → sha256 per entity
   ▼
   ├── S3 PRIVATE bucket   the content: immutable objects + zone-sharded manifests
   ├── DynamoDB            rpg_content_index: which versions exist, and their publish status
   ├── PostgreSQL          authored_* : derived graph projections, for bulk zone seeding
   └── S3 bundles/         the pushed source, kept so any version can be recompiled
```

The **push, never pull** rule is ADR-0005: the platform holds no credentials to any Author's git host. The **files are the source of truth**; every store downstream of the bundle is compiled output and is never hand-edited (ADR-0003).

## 2. What the codex emits

The source side of the contract is already fixed. It is the only part of the pipeline this repository owns.

| Item | Rule |
|---|---|
| **Scope** | Only notes in `world/` and `campaigns/` with frontmatter `engine: true` and a fenced `engine` block. `worldkit-docs/`, `principles/`, `maps/`, `site/` are never extracted (the kit's `worldkit-docs/world-conventions-guide.md` §3) |
| **One file per entity** | `<kind>/<id>.yaml`. The engine **dispatches on `kind`, not on path**, so the folder is cosmetic: `world/facts/` and `world/relationships/` are ours, and Design 23 §4.1's list is indicative. Do not "fix" this later |
| **Manifest** | `manifest.yaml` at the root: `schema_version`, `world_id`, optional `title`, `calendar`, and the `flags` block copied from [[flags]] |
| **Ids are frozen** | An id is the entity's identity in every published version. Renaming one is a delete plus an add, not an edit (§7) |
| **Never authored** | `author_id` and `world_id` on entities are **stamped by the Author API from the authenticated principal**. `world_id` appears once, in `manifest.yaml`, and nowhere else |
| **Never authored** | Derived values: `hp`, `ac`, `bab`, `cr`, and any compiled hash |
| **Units** | The codex is metric; the transformer converts `distance_km` → whole `distance_miles` |
| **Tooling sidecar** | `codex-threads.yaml` at the repository root (thread membership and interfaces) is **not** an entity: it sits outside `world/` and `campaigns/`, and the platform ignores it |
| **Lore corpus** | 1,555 **Lore chunks** built by `tools/lore_export.py` (the kit's `docs/lore-corpus.md` and `worldkit-docs/world-conventions-guide.md` §7.5). Not yet written into the repository: `LORE` is not an entity kind yet (§9) |

The output is a **World Repository**, which the codex calls the Game Ready Repository (`<world>-gameready`). One repository holds one World and its Campaigns.

## 3. Publish, step by step

Design 23.2 §5. The **DynamoDB version item is the commit point**: before it exists nothing is visible; after it exists everything it references already exists.

1. `author-api` receives the bundle; the principal becomes `author_id`.
2. Idempotency: conditional `PutItem PUBLISH#<bundle_sha256>`. Already there → return the recorded version sequences. A re-push publishes nothing.
3. **Validate** (Design 23 §11, Design 23.3 §8, Design 23.5): schema, reference integrity over the *effective* entity set, overlay conflicts, reachability, Want and visibility integrity, the Product Identity blocklist, content descriptors, token and density limits. Failure → no side effects.
4. **Compile**: entities → canonical bytes (sorted keys, no insignificant whitespace, NFC) → SHA-256.
5. Write S3 objects, zone shards and manifests with conditional create (`If-None-Match: *`). Same content ⇒ same key ⇒ a retry is a no-op.
6. Write the PostgreSQL `authored_*` rows (`INSERT … ON CONFLICT DO NOTHING`).
7. **Commit**: one transaction puts `WVERSION#<seq>` and `CVERSION#<seq>` (allocating the sequence by conditional increment), updates the metadata items and marks `PUBLISH#` complete.
8. Publish always lands as **`RESTRICTED`**. Promotion to `PUBLISHED` is a separate, review-guarded, step-up-MFA status transition.

Note what is *not* in that list: no per-entity database insert, no YAML stored anywhere, no schema migration of a database.

## 4. Where the content lives

| Store | Holds | Source of truth for |
|---|---|---|
| **S3** `{world_id}/objects/{hh}/{sha256}.json` | One immutable JSON object per entity, with an envelope (`compiled_format_version`, `kind`, `id`, `world_id`, `author_id`, `layer`, `zone_id`, `thread?`) | **The content of every published version** |
| **S3** `{world_id}/manifests/world/{seq}.json` and `.../zones/{zone_id}.{sha256}.json` | `entity_id → {kind, hash}`, sharded by `zone_id` so a zone can be loaded without the whole World | Which entities a version contains |
| **S3** `{world_id}/manifests/campaign/{id}/{seq}.json` | The pinned `world_version_seq` plus `adds`, `overrides` (hash of a patch object), `suppresses` | What a Campaign version changes |
| **DynamoDB** `rpg_content_index` | `WORLD#…METADATA`, one `WVERSION#<seq>` and `CVERSION#<seq>` per version (status, manifest pointer, `breaking`), `ALLOW#`, `PUBLISH#`; sparse `GSI1` feeds the Campaign picker | **Which** version exists and its `publish_status` / `review_status` |
| **PostgreSQL** `authored_graph_nodes`, `authored_graph_edges` | One row per node and edge, keyed by the **content hash of the entity it came from** | Nothing — derived, for `INSERT … SELECT` |
| **PostgreSQL** `authored_zone_members` | Which entity, at which **effective hash**, is in which zone of which Campaign version | Nothing — derived; drives lazy seeding |
| **PostgreSQL** `authored_memory_seeds` | The initial episodic memories an NPC gets from a Fact, embedded at publish | Nothing — derived |
| **PostgreSQL** `authored_lore_chunks` | The chunked Lore corpus, with audience and disclosure class (Design 24, Phase 5 A4) | Nothing — derived |
| **DynamoDB** `rpg_game_state` | Per-Sandbox state, plus `CONTENT_PIN`, `PIN#`, `HYDRATED#`, `FIRED#`, `MIGRATION#`, `FLAG#`, `DISCLOSURE#` | Per-Sandbox state. **Authored data is never written here** |

Security rule: the content bucket is **private** and never served by CloudFront, because compiled entities contain secrets — hidden Relationships, Facts, Want stakes. Only map and sprite assets live in the public bucket.

## 5. What happens at runtime

Content is **lazy, never preloaded**. A Sandbox pins a Campaign version, which pins a World version; the graph is hydrated one zone at a time (Design 04.1 §3, Design 23.2 §7.1).

```
hydrate(sandbox, entity_id):
  1. CONTENT_PIN → Campaign version → manifest → zone shard → entity object(s) from S3
  2. Postgres tx: INSERT…SELECT the zone's nodes/edges and memory seeds (ON CONFLICT DO NOTHING)
  3. PutItem HYDRATED#<entity_id> { effective_hash }
```

- Step 2 is the only moment authored content becomes database rows, and it is **per sandbox, per zone**.
- Step 3's marker is what makes a later version change classifiable: an entity the sandbox has hydrated is never silently rewritten; it moves only through an authored **Migration** (Design 23.4).
- Manifests, shards and objects are immutable, so they are cached in Lambda memory with no TTL and no invalidation. The only per-turn read of authored state is the cached `publish_status` check that enforces `REVOKED`.
- Campaign `overrides` are compiled at publish into their own **effective-hash** rows, so overlay resolution costs nothing at read time.

## 6. Why the YAML is not imported into the databases

1. **Identity is the hash.** Pinning a version, comparing two versions and deciding "did this entity change?" are one hash comparison each. A relational import loses that, and adoption classification (Design 23.4) is built on it.
2. **Immutability is the safety property.** A Sandbox pinned to v12 must read exactly the bytes it started on, forever. A shared table that gets updated cannot promise that.
3. **Secrets must not be queryable by the play path.** The player path has read-only S3 and read-only `authored_*` access. Compiled entities hold hidden truths; a wide table invites a query that leaks them.
4. **The Postgres rows are a cache of a projection, not the data.** Only nodes, edges, zone membership, memory seeds and lore chunks are needed in bulk; the rest is read as JSON when a zone hydrates.
5. **The index must stay small.** The commit point is a handful of items per version, so publishing is one transaction and the picker is one GSI query.

## 7. What this means for the codex

- **The long version stays in prose.** Authored text is token-capped and is untrusted prompt input. The engine gets the short, typed version; the note keeps the rest.
- **A Fact only reaches the NPCs in `known_by`.** It has no other route into an NPC's head, and prose lore has **no route at all** until the Lore corpus export lands (PR-14, Phase 5 A4).
- **Deleting is real and one-way.** Dropping an entity from the repository means the next World version does not contain it: new sandboxes never see it, and sandboxes pinned to an older version keep it forever. There is no delete API, and `REVOKED` is a manifest-level status, not a deletion. So remove engine blocks with the same care as changing a canon fact.
- **Renaming an id is a delete plus an add.** Sandboxes hydrated on the old id do not follow.
- **The Game Ready Repository is generated.** Never hand-edit it: fix the note and re-run the transformer (the kit's `worldkit-docs/world-conventions-guide.md` §4).
- **Conversion is per campaign** (Step 15). Unconverted lore stays prose and costs nothing.

## 8. Current state (2026-11-14)

The codex half is working; the platform half is **specified and unbuilt**. Phase 5 of `docs/tasks/05 - Content Pipeline.md` is the owning plan, and these are unchecked:

| Task | What it builds |
|---|---|
| **A2** | The four ingestion stages: validate, compile and hash, embed, publish (S3 + `authored_*` + the commit item) |
| **A3** | The validator's checks (reference integrity, reachability, visibility, blocklist, limits) |
| **A4** | The Lore corpus and `authored_lore_chunks` |
| **C1** | `services/author-api` — the push endpoint |
| **C4** | `cli/author-cli` — `validate`, `diff`, `playtest`, `cost-estimate`, `migrate-schema`, `publish` |

Verified absent in `mythical-forge` today: no `services/author-api`, no `cli/author-cli` (only `cli/play-cli`), no `rpg_content_index` and no `authored_*` DDL in `infra/lib/data-stack.ts` (it creates `rpg_game_state` only).

So **nothing consumes the Game Ready Repository yet except this repository's own tools**:

```
node tools/transform.mjs          # codex → <world>-gameready
node tools/validate-world.mjs     # every file against packages/authored-content (the engine's real reader)
node tools/thread-check.mjs       # flags, guards, conditions, thread interfaces
node tools/simulate-world.mjs     # scenarios against the deterministic web
python3 tools/lore_export.py      # the Lore corpus and its calibration report (the kit's docs/lore-corpus.md)
```

That is the correct way to dry-run a publish: the checker is the engine's own Zod package, not a copy of it.

## 9. Frictions to clear before Step 14 freezes the output

| Friction | Detail |
|---|---|
| **No `ZONE` entity kind** | PR-3 is accepted in the specs (S47, S65, ADR-0009) but `packages/authored-content` has no `ZONE` in `ID_PREFIX` or `BASE_ENTITY_SCHEMAS`, so a `zone_` entity cannot be emitted yet. The codex's own zone data is also inconsistent — see §9.1 |
| **No `LORE` kind** | The codex now emits chunks (the kit's `docs/lore-corpus.md`); the record shape is a proposal until Phase 5 A4 lands the schema and the `authored_lore_chunks` DDL. Until then `tools/lore_export.py --json` is the hand-off |
| **SRD id convention** | The SRD library ships `monster_…` / `item_…` while `SrdRef` expects `srd_…` (PR-4), which blocks monster and item references |
| **No campaigns converted yet** | The transformer supports `campaigns/<id>/{campaign,overlay,modules}`, but the output currently has none. `manifest.yaml` also has no `calendar` yet |
| **Toolchain path** | `MYTHICAL_FORGE_ROOT` defaults to `/Users/phil/mythical-forge`, which is a container directory (`main/`, `01-D9/`, `bare.git/`), not a checkout, and package dependencies are not installed. Pin it to `.../mythical-forge/main` in the pipeline docs and CI, or `validate-world.mjs` dies on `Cannot find module 'yaml'` |

### 9.1 Zones: what defines one

A **zone** is the engine's **lazy-hydration unit** (Design 04.1 §3) and, since ADR-0009, an authored entity kind carrying an optional magic/leyline descriptor (`well`, `knot`, `eddy`, `sink`, `normal`). In the codex it is **three things in three homes**, and the rule is the kit's `worldkit-docs/world-conventions-guide.md` §5.3:

| Home | Holds | Example |
|---|---|---|
| A **REGION note** (`world/places/regions/`, `world/places/continents/`) | The zone's **identity and prose**, its `coords` centre, its `parent`, and its `**Magic class:**` line | `zone_starting_region` |
| `maps/atlas-features.yaml` | The zone's **geometry** (bounds, or a polygon) under `landmasses` / `regions` / `seas_and_lakes` / `relief` | `bounds: [1700, 450, 2600, 1700]` |
| Every other note's frontmatter `zone:` (a settlement, site or NPC through its `home`) | **Membership**: which zone a thing is in | `loc_dustport` → `zone: zone_dry_sea` |

So **we define zones, in the region notes**; the atlas draws them; everything else points at one.

**Reconciled 2026-11-14: 25 zone ids in 25 zone notes, none dangling either way.** Before that, the three homes disagreed: the atlas named 30 zone ids against 20 notes; 12 zone entries had no note; `zone_the_dry_sea` (atlas) did not match `zone_dry_sea` (the note every settlement points at); `zone_the_river` had a note and no atlas entry; five entries minted `zone_` ids for what are **sites** in the codex (`loc_the_wound`, `loc_the_fringe`, `loc_the_gate_basin`, `loc_the_fire_ring`, and the Storm Wall), breaking the atlas's own rule to reuse the owner's `loc_` id; and no note recorded a parent.

What changed:

- **Five new region notes** give the other continents their missing hydration granularity: `zone_the_fray` and `zone_the_provinces` (Severed West), `zone_the_shingle` and `zone_the_sheet` (Frostbound North), `zone_the_canopy` (the Bloom). Before this, a whole continent was one zone — the Bloom's interior had no zone at all.
- **A site is never a zone.** The five site-owned areas took their owner's `loc_` id and a `zone:` pointer; the Fae Borderlands is an area inside `zone_green_belt`.
- **Ids now agree**, in the direction the notes and the settlements already used (`zone_dry_sea`), and the river is drawn under its zone id (`zone_the_river`).
- **Every region note records `parent:`**, so nesting is in the data and not only in the polygons.
- **Zones are infrastructure, so all 25 convert** (Step 14), even though Step 15 converts only what a campaign uses: every other entity resolves against a zone.
- **A zone narrows lore retrieval** as a widening filter — `subjects` ∩ (zone ∪ parent) ∩ audience, then rank — because audience alone removes only ~10% of the corpus (the kit's `docs/lore-corpus.md` §3.1). Filed with the PR-14 amendment.

The remaining gap is the pipeline's, not the data's: `ZONE` is still not an entity kind in `packages/authored-content`, so the 25 notes stay `engine: false` until PR-3 is implemented.

## 10. Open questions

- **[OPEN]** `migrations/` has no codex home yet: no schema exists for a Migration note. Step 14 or Step 15 must decide where an authored Migration is written.
- **[OPEN]** Where the Step 14 pipeline lives (TypeScript vs the current `tools/*.mjs`) is still open in [[ROADMAP]] Step 14, and decides whether the codex can link `packages/authored-content` as a workspace dependency.
- **[OPEN]** Zones: the Severed West defines a fourth sub-region, **the Margin** (the coasts, where its 250,000 people actually live), which has no note and is not drawn. Give it a zone note, or fold it into the Provinces? ([[game-ready-pipeline]] §9.1)

See also: the kit's `worldkit-docs/world-conventions-guide.md` §9 (engine blocks), [[pilot-findings]], [[mechanics-gap-register|the Mechanics Gap Register]], [[world-events-design]], [[open-questions]].
