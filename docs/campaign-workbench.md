---
id: topic_campaign_workbench
kind: TOPIC
title: Campaign Workbench
aliases: [Campaign visualisation, The ladder view]
name_status: working
status: working
engine: false
era: present
tags: []
disclosure: open
---

# Campaign Workbench

**Summary:** the design for a **campaign** view — its Modules, Quests, the flags they set, the threads it arms, and the scenarios that prove them — generated from the notes by one analyser, with two surfaces: an HTML viewer (a picture) and a text report (a decision aid you run while authoring). It is the campaign counterpart of [[timeline-visualisation]] and [[plot-web-visualisation]]. **Decisions from the design interview live here; the how-to comes with the build.**

## Why it exists

Campaign authoring here is iterative: a Module is written, its Quests' gates are guessed, the five checks are run, and the console output has to be joined by hand to the note you just edited. The Tallyman's Ledger already shows the cost — 24 Modules, 48 Quests, 92 scenarios, 29 `campaigns/` notes, and **no single view of what unlocks what.** The campaign note's ladder is prose; the `unlocks:` block and `scenarios/*-quest-gates.yaml` are the same information twice with nothing keeping them in step; and a flag set in a Quest's `on_complete` is read by a Module's gate three notes away.

The worldkit's `worldkit-docs/campaign-authoring-guide.md` says it "will be replaced by an authoring tool one day". This note is the first half of that: the reading half. The writing (scaffolding notes) is deliberately out of scope.

## What is already machine-readable

No note format has to change to build this. Everything a campaign view needs is in YAML today:

| What | Where | Gives |
|---|---|---|
| `modules:`, `unlocks:`, `opening_module` | the `CAMPAIGN` block | the **module graph**, as real Conditions |
| `from_want`, `giver_npc_id`, milestones' `when`, `on_complete` Effects | `QUEST` blocks | quest → flag → gate chains, Want coverage |
| per-quest availability gates | `scenarios/<id>-quest-gates.yaml` | who can open what (a second copy of the same edges — **currently unchecked against the blocks**) |
| `adds:` events | the `CAMPAIGN_OVERLAY` block | which threads are armed, and when in the act sequence |
| `interface: sets/reads` | the thread cards | the thread side of every campaign flag |
| actions | `scenarios/*.yaml`, `playthrough/*.yaml` | what is proved by test |

**The exception is the act structure.** Acts exist only as prose (the campaign note's ladder table and the five `act-N-*.md` notes); nothing machine-readable knows that `mod_tl_quay_boy` is Act I. Decision 4 below gives them a home.

## Decisions (round 1, agreed with the user)

| # | Decision |
|---|---|
| 1 | **One analyser, two surfaces — not two tools.** `tools/make_campaign.py` parses everything into `build/campaign/<campaign-id>/campaign.json`, then renders (a) a self-contained viewer in the timeline/plot-web pattern and (b) text reports behind `--check`, `--brief`, `--list`, `--what-if`. Visualisation and assistance are the same data asked two ways; two tools would be two parsers and two disagreements about reachability. |
| 2 | **Unit of view: one campaign at a time.** One dataset per `camp_*`, chosen by id or folder; the viewer can switch between the campaigns present. No world-wide campaign super-graph in v1. |
| 3 | **Read-only in v1.** The tool never writes notes. It analyses and proposes; the author (or an agent) makes every edit. |
| 4 | **Acts come from an authored sidecar**: `campaigns/<id>/campaign-structure.yaml` — act id, title, ordinal, `modules:`, `exit_flag:`, `scale:`. It carries only what the notes cannot express; everything else is derived. Precedent: `author-docs/timeline-supplement.yaml` and the quest-gates sidecar. Inferring acts from title prefixes ("Module 1.1") is rejected as fragile. |
| 5 | **An edge in the module graph** is a real Condition: solid = the campaign's `unlocks:` gate on the target Module, dotted from each flag's *setter* (a Quest's `on_complete`, or an overlay event). Dashed = shared thread or giver NPC with no unlock relationship. An act is a lane; a level band is a label, never an edge. |
| 6 | **The analyser runs the checks and joins their findings onto the picture.** `lint`, `thread-check` and `simulate-world --coverage` are run or ingested, and every finding is attributed to the entity it draws: a flag set nowhere reddens the Module that can never open; a Quest with no scenario greys out; a stale scenario names its Module. One command answers "state of the campaign". |
| 7 | **Scenario coverage is in the picture**, read from the scenario and playthrough YAMLs: per Quest, Event, Want and Module, which scenarios touch it — so a new Module visibly starts naked and an edit visibly orphans its tests. Scoped per Module, where `simulate-world --coverage` is scoped per thread. |
| 8 | **No scaffolder in v1.** Reports may print a copy-pasteable block stub with the right ids; the tool writes nothing. A real scaffolder is a separate, later decision. |
| 9 | **Gaps are the product, not errors.** The tool tolerates half-built campaigns — a Module with no unlock, a `from_want` that does not exist yet, a flag set but never read — and draws them as graded gaps. Only `--check` exits non-zero. Refuse nothing, hide nothing. |
| 10 | **Outputs and git:** everything generated goes to `build/campaign/` (ignored); the script, the viewer template and `test_make_campaign.py` are committed in `tools/local/`; this note records the decisions, as [[plot-web-visualisation]] did. |

## Decisions (round 2, agreed with the user)

| # | Decision |
|---|---|
| 1 | **The six lenses, ranked A, C, B, D, E, F.** The **ladder** leads the viewer; a Module's panel carries **Want coverage** and **scenario coverage**; the **flag join** is the detail view; **progression** is a strip; **what-if** is the query box. |
| 2 | **What-if is a query, not a simulator.** `--what-if` reports which Modules, Quests and Events become open or blocked, computed from the Conditions in the notes. It never mutates the dataset and never pretends to play; real dynamics stay with `tools/simulate-world.mjs`. |
| 3 | **"What changed" is a dataset diff.** `--brief` compares the freshly built dataset against the previous build in `build/campaign/<id>/`, names the entities whose content changed, and re-reports only the gaps they touch. `git diff --name-only` maps changed files to entities for name-only edits. This is what makes it usable *during* an edit, not only after one. |
| 4 | **Three checks nothing else does, owned by the analyser:** a thread this campaign arms has no arming event; a Module's `unlocks:` gate and its Quest's quest-gates entry disagree; an act's `exit_flag` is not what actually unlocks the next act. **One authority: the engine block.** The analyser never reads actor-facing prose tables, so a prose/block divergence (the `tl_rail_broken` count of 1 against the prose's 2) stays a manual catch — by design. |
| 5 | **Gap codes `CW0xx`, PW-style, with a strict severity policy.** ERROR only when a note cannot be parsed or names an id that does not exist; WARN for a decision that will bite; INFO for coverage. `--check` fails on ERROR alone. |
| 6 | **Three viewer levels, plotweb-style hash routes.** L1 campaign — acts as lanes, Modules as nodes on the ladder, gaps pre-lit, level band as a label, armed threads as a side rail (not nodes). L2 Module — its Quests drawn gate → milestone → `on_complete` flags, plus the Wants, threads, places and scenarios it touches. L3 entity — one flag, Quest or Want with its full join and its note. `#module:...`, `#flag:...`. |
| 7 | **`--brief` prints next actions, mechanically.** Each gap code maps to exactly one action sentence derived from the code, never invented: the tool states what is missing, the *choice* stays with the author. |
| 8 | **The name is Campaign Workbench** — `make_campaign.py`, `campaign_viewer.html`, `build/campaign/`, `meta/campaign-workbench.md`. "Workbench" covers both surfaces; "visualisation" would under-sell the report half. |
| 9 | **The act sidecar**, `campaigns/<id>/campaign-structure.yaml`, carries `campaign:` and, per act, `act` (`a1`…), `title`, `ordinal`, `modules:`, `exit_flag:`, `scale:`. Act ids are `a1`…`a5` so "Module 1.1" reads from the ordinal, not the title. **Threads armed per act are derived** from the overlay's events (which `when` an act's flag) — never written twice. |

## Decisions (round 3, agreed with the user)

| # | Decision |
|---|---|
| 1 | **Parse contract: stdlib Python only, no node.** `make_campaign.py` reads the notes directly — `lint.load_notes` and `yaml_subset` for the engine blocks, `yaml_subset` for the sidecars and scenarios — as [[plot-web-visualisation|`make_plotweb.py`]] does. It never reads the generated Game Ready Repository. |
| 2 | **The checks are computed in-process, not shelled out** (amends round 1 decision 6). `thread-check.mjs` needs a built repo (it reads `manifest.yaml` from it) and `simulate-world.mjs --coverage` prints console text, not JSON; both also need `npm install` with a GitHub Packages token. So the analyser **computes** the flag join, the ladder, Want coverage and scenario coverage from the parse it already needs for the picture. A later `--engine` flag may ingest the two node checks when a repo exists; nothing in v1 depends on node. |
| 3 | **The sidecars are bootstrapped by hand, once.** The Tallyman's Ledger's five acts and the pilot's one act are transcribed from the prose ladder into `campaign-structure.yaml` as authored metadata. A campaign **without** a sidecar still builds: one lane `unassigned`, Modules in `modules:` order, plus a WARN. |
| 4 | **Two scales prove it.** The Tallyman's Ledger (24 Modules, 48 Quests, 92 scenarios) is the stress test; the dustport pilot (2 Modules) is the regression fixture. `--campaign` picks one; the default is the campaign with the most Quests. |
| 5 | **Nothing publishes, nothing joins the pipeline.** No site change and no exporter work — a campaign is already in `site.deferred_kinds`, and the dataset lives in `build/campaign/` only. It does **not** go into `verify-world.sh` (that proves the kit's pipeline, not this tooling). Instead: a `/campaign-refresh` prompt mirroring `/plotweb-refresh`, and the Commands section below as the how-to. |
| 6 | **Determinism and tests.** No timestamps in the dataset; a deterministic grid ordered by act ordinal then `modules:` order, so a diff means the campaign changed, not that the layout ran again. `tools/test_make_campaign.py`: fixtures per gap code, a pass over both real campaigns, and a test that every entity the tool draws resolves to a note. |
| 7 | **Work order: four tasks.** (1) parser, dataset, gap engine, `--list`/`--check`, tests. (2) the viewer, three levels. (3) both sidecars and a **gap triage**. (4) `--brief`, `--what-if`, the dataset diff, the refresh prompt. The parser comes before the picture: the gap engine is what the picture draws. |

## The six lenses

| Lens | Question it answers | Draws as |
|---|---|---|
| **A. The ladder** | From the opening Module at day 0, which Modules and Quests can *ever* open? Dead gates, Modules nothing unlocks, Conditions that can never all be true, a Quest whose gate opens but whose milestone `when` can never be satisfied. | L1, the main graph |
| **C. Want coverage** | For every Want in a thread this campaign arms: resolvable by a Quest in a reachable Module, or **only by its deadline**? Per act, the ratio of "the players can intervene" to "the world moves without them" — the *no clean fixes* rule, measured. | L2 panel |
| **B. The flag join** | Every campaign flag: declared → set by (which Quest, Event or Want deadline, in which act) → read by (which gate, milestone, quest-gates entry) → when. Also joins the thread cards' `interface:`, so an unclaimed campaign flag shows. | L3 detail |
| **D. Scenario coverage** | Which Modules, Quests, Events and Wants have scenarios, what each scenario touches, the playthrough as a spine, and which test an edit orphaned. | L2 panel |
| **E. Progression continuity** | Level bands across acts, the day budget, key locations and travel between Modules. | A strip on L1 |
| **F. What-if** | "If `tl_rail_broken` were set once more, what opens?" | The query box / `--what-if` |

## The checks it runs

| Code | Level | Meaning |
|---|---|---|
| `CW001` | WARN | a gate reads a flag **nothing in the campaign sets** — reported once per flag, not once per gate |
| `CW002` | WARN | a Module in `modules:` that no `unlocks:` entry gates (and is not the `opening_module`) |
| `CW003` | WARN | a Quest that cannot open (its Module never opens, or its gate can never be true) |
| `CW004` | WARN | a milestone chain that cannot finish: a dangling `next_milestone`, two steps nothing leads to, or a chain that never reaches `COMPLETED` |
| `CW005` | WARN | a Quest with no availability gate in the quest-gates sidecar (the kit's `worldkit-docs/campaign-authoring-guide.md` §7.2 checklist item) |
| `CW006` | WARN | a thread this campaign arms has no arming event and no Quest that arms it |
| `CW007` | WARN | an act's `exit_flag` is not read by any Module gate in the next act |
| `CW008` | INFO | a Want in an armed thread whose Quests are all unreachable: only its deadline can settle it |
| `CW009` | INFO | a Quest with no scenario |
| `CW010` | WARN | a scenario or sidecar names a Quest, event or flag that nothing in the vault defines |
| `CW011` | **ERROR** | content that cannot be parsed (a note's engine block, a sidecar, a scenario) |
| `CW012` | WARN | a flag **crossing the layer boundary** — set by campaign content and read by world content, or the reverse — that no thread card's `interface:` names |
| `CW013` | WARN | no `campaign-structure.yaml`, so the acts are unknown (the campaign still draws) |
| `CW014` | INFO | an act starts at a level the act before it never reached |
| `CW015` | WARN | a Quest says it resolves a Want that does not list it in `resolution_paths` |
| `CW016` | WARN | a gate reads a flag whose **only setters are themselves blocked** — the root cause, named |
| `CW017` | WARN | a gate reads a flag that only a **draft** (`engine-example`) block sets: a promotion waiting to happen |

`--check` exits non-zero on an ERROR only, which in practice means CW011: the vault's content cannot be read. Every other code is a gap, and gaps are the product.

### Why CW001 and CW016 are separate

A single unset upstream flag can block twenty gates behind it. Reported per gate, those twenty messages hide the one that matters, and the author reads a wall of red instead of one break. So the diagnosis is **per flag** and split: no setter at all (`CW001`), or setters that are themselves blocked (`CW016`, naming them). The first build of the tool against the Tallyman's Ledger reported 340 gaps, 48 of them `CW001` for flags downstream of one missing chain; split this way it reports 34, and the biggest group is a real backlog rather than a symptom.

### Why CW012 asks about the *boundary* only

A flag set and read entirely inside the campaign (a Module's outcome, read by the next Module's gate) needs no thread claim, and demanding one for all 198 flags of the Ledger would be noise. What matters is the flag that **crosses**: a Quest's outcome that a thread's events read, or a thread's stage that a Module's gate reads. That set is 29 in the Ledger, and each is a real undeclared part of the layer API.

### Scenarios: the proof, drawn

`--check` can say a Quest has no scenario. It cannot show what the scenarios *are*, and in the Ledger they are 77 files and 92 assertions: the only evidence the ladder works. So the viewer has two more pages, and this is lens D taken seriously rather than a list on a Module's page.

| Page | Shows |
|---|---|
| **Scenarios** (`#scenarios`) | every scenario grouped as playthrough or test: days, actions, the Modules it walks (by ladder position: `1.1`, `2.3`…), and how many things it asserts. A scenario with no `expect` reads as `none`, in ember: it proves only that nothing crashes. |
| **A scenario** (`#scenario:<slug>`) | its description, its `inputs` (the day-0 state a stage test assumes — without them "this test walks Act V" hides "this test assumes you got there"), **the path**, its actions day by day, and everything it asserts: flags, `not_flags`, Modules, events with their day windows, Wants, edges, rejected Quests. |

**The path is the picture**: the ladder again, small, with the Modules this scenario walks filled in and numbered in the order it reaches them, the day written on each hop, and every Module it skips left pale. It carries its own key, because the marks are not obvious: a **numbered square** is *the order the scenario reaches that Module*, an **ember curve** is *a hop* between two Modules, the **day** above a Module is *when it arrives*, and a pale Module is one it never reaches. The ladder's mark is deliberately a different shape — a circle there is a **gap count**, so a square here cannot be misread as one.

**A Module can be reached twice.** The best-ending playthrough returns to the Quay-boy on day 10 and to the Chancery Empties later that week. So the markers are per **visit**, not per Module: a node reads `visits 1, 4`, its two markers sit side by side, and each hop label is staggered so two days arriving at the same Module can both be read. Numbering per Module put two numbers on one point and showed only the last, which is the sort of quiet lie a picture must not tell. A test that walks I → II → IV with III dark is a fact you can see in a second, and it is the fact a coverage count hides.

Two derived facts make it possible without a second parser: a scenario's **visits** (the Modules its Quests belong to, in day order, de-duplicated) and **`quest_days`** (which Quest is played on which day, in which scenario). Both are computed in `_scenario_visits()` from the Quest blocks and the scenario files.

## The may-analysis, and what it does not claim

Reachability asks **"could this ever open?"**, never "does it open on day 40" — that is `simulate-world.mjs`'s job. Four approximations, all deliberately permissive so the tool never invents a dead end:

| Predicate | Read as |
|---|---|
| `day_reached`, `in_location`, `npc_alive`, `edge_exists`, `fact_revealed`, `has_item` | possibly true (the world is not modelled) |
| `quest_complete` | true if that Quest is reachable |
| `not <flag>` | true unless the flag is **inevitable** — set by a flagless campaign genesis event |
| `flag_count_gte` | true if that many **reachable** sources set the flag (a counter is set once per source) |

The names of the predicates actually assumed are printed by `--check` and carried in the dataset (`assumed`), so the report says what it is standing on.

### Three readings the build had to settle

- **A thread's own card attributes its blocks.** A card's "22 events, 15 Wants, 9 Quests" carry no `_thread:` key, because the card says it once. Content outside a card is attributed by `_thread:`, as `worldkit-docs/thread-pattern.md` describes.
- **A thread may be armed by a Quest.** The Tallyman's hunt goes live when the party names him, not at day 0 — the ledger's overlay arms nothing for it. Counting only overlay events lost that thread, its events and every flag downstream of it, so a thread is in scope when its armed flag is set by the campaign's overlay **or by one of its own Quests**.
- **Draft blocks are not structure, but they explain a gap.** A real `when:` that reads a flag only an `engine-example` block sets is not a dead end; it is a promotion waiting to happen (`CW017`). The Ledger has 237 draft blocks against 500 real ones: they are the plot web's Step-12 backlog, visible from here.

## Commands

| Command | The question it answers |
|---|---|
| `python3 tools/make_campaign.py` | build every campaign's `campaign.json` and `campaign.html` |
| `… --campaign <slug>` | the same, for one campaign |
| `… --check` | every gap, grouped by code with the action; exit 1 only on an ERROR |
| `… --check --verbose` | all of them, not the first twelve |
| `… --list` | acts, Modules, Quests, threads — the shape of the campaign in one screen |
| `… --brief` | *what changed since the last build, and what it broke* |
| `… --what-if flag:x=2` | *what opens if `x` were set twice* (a counter probe) |
| `… --what-if flag:x=0` | *what stays shut if `x` never happens* — the subtractive question |
| `… --what-if event:evt_y` | *what opens if that event fires* |
| `… --json` | the dataset on stdout, for another tool |

## How to use it while authoring

The loop the tool exists for is three commands long:

1. **Edit the campaign** — a Module, a Quest's gate, a scenario.
2. **`--brief`** — it diffs the fresh dataset against the last build and prints only what moved:
   the entities whose content changed, the gaps that touched them, the gaps that closed, and
   (via `git status`) a note whose edit the analysis cannot see because it was prose. It writes
   the new build, so the next `--brief` compares against this one.
3. **Look at the ladder** — `build/campaign/<slug>/campaign.html`, or just the code the brief named.

`--what-if` is the other half: it answers a question about a Condition without touching a note. Both
directions matter. *"If I add a Quest that sets `tl_named_ear`, what opens?"* is `flag:x=1`.
*"If the party never breaks a second rail, what stays shut?"* is `flag:tl_rail_broken=1` against a
baseline of 2 — or `flag:x=0` when the flag is the one being taken away.

Neither command decides anything, and neither writes a note. **One authority: the engine block.**
A divergence between prose and block (the Ledger's `tl_rail_broken` count of 1 against its prose's
2) stays a manual catch, by design.

## Home

`meta/`, not `world/` — `world/` is exclusively lore and this is tooling design (the same reasoning as [[timeline-visualisation]] and [[plot-web-visualisation]]). The act sidecar lives with its campaign in `campaigns/<id>/`, beside `scenarios/`, because it is that campaign's authored metadata.

## Implementation

- **Task 4 done (the report half):** `--brief` (a dataset diff by fingerprint, with the new and closed gaps attributed to the entities that moved, plus `git status` to name a prose-only edit), `--what-if` (the same analysis seeded with a hypothesis — `flag:x=N`, `flag:x=0` to subtract, `event:y`; writes nothing), and `.pi/prompts/campaign-refresh.md`, the operator's prompt in the pattern of `/plotweb-refresh`. Verified on the real vault: a one-line level-band edit shows as `~mod_tl_quay_boy` and nothing else; `--what-if flag:lin_s2_snatch=0` on the pilot closes one Module, five Quests and two events.
- **Task 2 done (the viewer):** `tools/campaign_viewer.html`, generated into `build/campaign/<slug>/campaign.html` with the dataset embedded (one file, opens from `file://`). **L1 the ladder** — acts as lanes, Modules as nodes in declaration order, gate edges drawn from the Quest or event that sets the gate flag, gap badges, a progression strip of level bands, and a "campaign" rail of the events that arm a thread or open a Module (overlay events dashed, a thread's own events solid). **L2 a Module** — its opening gate, its Quests with gate → sets, and coverage (Wants, threads, scenarios, places, gaps). **L3 an entity** — a flag's join, a Quest's milestone chain, a Want's resolution paths, an event's guard, a thread's interface, an act's Modules; plus a **Gaps** page grouped by code. Routes: `#module:…`, `#quest:…`, `#flag:…`, `#want:…`, `#event:…`, `#thread:…`, `#act:…`, `#gaps`. Verified by headless-Chrome screenshots of all three levels (`file://`, 1600×1000).
- **Three layout decisions the build forced:** the rail holds only events that arm a thread or open a **Module** (drawing every quest-gate source put 62 events in it and turned the ladder into a scroll); the rail wraps into two columns for the same reason; and a Module's badge counts its own gaps **plus its Quests'** and those of the flags that gate it, because the author's question is "does this piece of the ladder need a decision?", not "is this one block clean?".
- **The trail carries the referrer, not just the data (user, after task 4).** A Quest's parent is in its own note (`from_want`, its Module), so a Module page keeps its place when you open a Quest. A **scenario's** parent is not: it can be reached from a Quest, a Module, a flag or the index, and nothing in the file says which. So the route carries it — `#scenario:<slug>?from=quest:<id>` — and the page builds its trail from that: `L The ladder › A Hands › M The Quay-boy › Q Hide the Quay-boy › S TL09 hide Ennis…`. Every link on a page carries that page as `from`, so the rule is uniform: **the last crumb is where you came from**, and a page opened cold from the ladder or the index still shows its data path. Verified in headless Chrome through the actual clicks: quest→scenario, module→scenario and quest→flag all keep the whole trail.
- **Breadcrumbs are typed paths (user, after task 4).** Every page carries its whole trail with a letter badge per kind — `L The ladder › A Hands › M The Quay-boy › Q Hide the Quay-boy` — so the Module is not lost when you open one of its Quests, and a flag or scenario is recognisable at a glance. A Module's **ladder position** (`1.4`) is derived from the act sidecar (act ordinal + place in the act list) and shown on its node, its page and every scenario chip, because that is the number the campaign's own titles use.
- **Scenarios have pages of their own (user: "there is no visualisation of the scenarios").** The Scenarios index and a page per scenario with its **path** — see "Scenarios: the proof, drawn" above. The scenario records grew to carry the whole file: actions (day, quest, kill, moves, player_at), `inputs`, and every `expect` key.
- **Two viewer fixes from the first walk (user, after task 3):** clicking a Module did nothing, because `svg.setPointerCapture` on `pointerdown` retargets the pointer events to the `<svg>` and the click never reached the node — panning now listens on the window and a pan that moved suppresses the click that follows it (verified in headless Chrome: a click navigates, a 60 px drag does not). And the legend is one item per line instead of one run-on paragraph. Both have a named test.
- **Task 3, first half done (the sidecars):** `campaigns/the-tallymans-ledger/campaign-structure.yaml` (five acts, 24 Modules, exit flags, scales) and `campaigns/dustport-pilot/campaign-structure.yaml` (one act). With them the ladder reads as five lanes and every Module resolves to an act — and `CW007` found a real break, Act III's exit flag opening nothing.
- **Task 1 done (parser, dataset and gap engine):** `tools/make_campaign.py` (stdlib only, imports the kit's `lint` and a new `tools/flowyaml.py`), tests in `tools/test_make_campaign.py` (31) and `tools/test_flowyaml.py` (18). Reads `campaigns/`, the thread cards, the flag register, the quest-gates sidecar and every scenario — never the generated repo, so it needs no `npm install` and no engine.
- **`flowyaml.py` exists because `yaml_subset` refuses flow mappings by design**, and engine blocks are full YAML (`when: { flag_set: { flag: lin_armed } }`). It reads block mappings and sequences, flow mappings and lists, scalars, and comments; it refuses block scalars and anchors, which no engine block uses. Its test parses all 500 `engine` blocks in the vault: a reader that cannot read the notes is not a reader.
- **What it reports today** (`--check`, both campaigns, no ERROR): the Tallyman's Ledger reads **24 Modules, 48 Quests** (all reachable), **11 threads armed, 39 Wants live, 198 flags, 77 scenarios** and **34 gaps** — 29 undeclared layer crossings (`CW012`), 2 flags only a draft sets (`CW017`), 2 Quests its Want's `resolution_paths` does not list (`CW015`), and one missing act sidecar (`CW013`). The pilot reads 2 Modules, 9 Quests, 20 gaps, and its gaps are the older fixture's: three Lineage-removal flags nothing in *that* campaign sets.
- **The dataset** is `build/campaign/<slug>/campaign.json` (563 KB for the Ledger), deterministic — no timestamps, modules ordered by act then declaration — so a rebuild diffs cleanly.
- **Task 3, second half: the gap triage is in [[open-questions]]**, one `[OPEN]` per finding with a recommendation — the 29 undeclared layer crossings, the Want whose `resolution_paths` names the pilot's Quest ids, Act III's exit flag, and the two flags that exist only in drafts. Nothing was silently "fixed": a tooling session does not change canon.
- **What the checks found in the real vault, after the sidecars:** Ledger 34 gaps (29 `CW012`, 2 `CW015`, 2 `CW017`, 1 `CW007`), pilot 19 (14 `CW012`, 2 `CW017`, 3 `CW001` INFO); no ERROR in either.
- **Nothing left in Step 18a** but the CI wiring, which was left out of scope on purpose.
- **Still open:** where the two test suites run in CI. The timeline's run in `site.yml`'s world-owned step; the plot web's run nowhere. A decision for task 4, not a blocker — `python3 tools/test_make_campaign.py` is the local gate.

## Open questions

- **Settled (round 1 and 2):** one analyser with two surfaces; one campaign per dataset; read-only; the acts sidecar; what an edge is; the checks joined onto the picture; scenario coverage; no scaffolder; gaps as the product; the six lenses; what-if as a query; the dataset diff; the gap codes; the three levels; mechanical next actions; the name; the sidecar's fields.
- **Settled (round 3):** stdlib Python and no node dependency; the checks computed in-process; the two sidecars bootstrapped by hand; two campaigns as proof; nothing publishes and nothing joins `verify-world.sh`; determinism and the test shape; the four-task order.
- **Nothing open.** The build is Step 18a in [[ROADMAP]], and each gap the build finds is either fixed in-campaign or logged in [[open-questions]] — never silently fixed.

## Links

[[plot-web-visualisation]], [[timeline-visualisation]], [[the-tallymans-ledger]], [[flags|World Flags]], [[mechanics-gap-register]]
