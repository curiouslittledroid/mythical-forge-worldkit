# The Simulator

**Summary:** `tools/simulate-world.mjs` is a **model of the engine, not the engine itself** — a
deterministic, day-by-day replayer of the Conditions and Effects a world authors. It proves that a
thread's state graph is reachable, robust to unscripted actions and idle-stable **before** any real
engine runs.

**This is the kit's mechanism.** A world supplies the scenarios; what is fixed here is what the
simulator models, what it deliberately refuses to, and the six assumptions it makes where the
engine's own specification is silent.

## The loop

For each scenario file:

1. **`loadWorld`** — reads the generated Game Ready Repository (`world.game_ready_repo` in the
   config): every `world/*.yaml`, the Campaign's `campaign.yaml` and `overlay.yaml` (applying `adds`
   and `overrides`), and its `modules/`.
2. **`newState`** — a fresh sandbox: the day counter, a flag map, the set of fired events, Want
   statuses (`dormant` / `active` / `expired` / `resolved` / `failed`), relationship edges, dead
   NPCs, locations, revealed facts, unlocked Modules (starting with the opening Module).
3. **Plays days 0 to `run_days`** — each day it calls `settle`, then applies that day's scripted
   player actions.

## `settle` — the heart of it

It repeatedly evaluates everything, in **rounds**, until nothing changes. Within one round it
collects three kinds of fire:

- **Module unlocks** — any `unlocks` entry whose Condition is now true.
- **Want activation and deadlines** — a dormant Want activates when its `urgent_when` first holds;
  an active Want expires when `day >= since + deadline_days`, and then its `on_deadline` effects run.
- **World Events** — any event that has not fired yet, whose `when` Condition is true, fires once.

It then applies them. The rule that matters is **snapshot per round**: effects in one round do not
see each other; they produce the next round. That is why the log shows a cascade — a fact revealed,
an event fired, another thread's event fired in answer — each as a separate round. The cascade is
capped (`MAX_ROUNDS`) and throws if a chain does not settle.

## Player actions (`doAction`)

The only places a scenario may touch the world:

| Key | What it does |
|---|---|
| `quest:` | checks the Quest's **gate** and Module lock. If both pass, marks it `COMPLETED` and runs `on_complete`. If not, records it in `rejected` — which is why "a Quest too late is refused" is testable |
| `kill:` | marks the NPC dead and **fails that NPC's own Wants** (nobody else's — assumption A-4) |
| `move:` / `player_at:` | sets an NPC's or the party's location |
| `set_flag:` / `effects:` | sets a flag, or applies raw effects directly |

What is deliberately **not** scriptable: a scenario cannot make a World Event fire, resolve someone
else's Want, or unlock a Module. Those must happen through the world's own logic — which is what
makes a playthrough a test rather than a description.

## Checking

`check` walks the scenario's `expect:` block and produces failure lines for each of:

- `flags` / `not_flags`
- `events` / `not_events`
- `fired_between` — the exact-day window an event must fire in
- `edges` / `not_edges`
- `locations`
- `modules`
- `rejected` / `not_rejected`
- `wants` — asserting a specific status (`expired`, `failed`, `resolved`, …)

It also enforces the terminal rule independently: if a declared terminal event fired, none of that
thread's Wants may still be `active`.

## The assumptions

The engine's specification is silent in several places. The simulator names them at the top of its
own source, and they are worth reading before trusting a run:

| Id | Assumption |
|---|---|
| A-1 | A Want starts its clock on the first day its `urgent_when` holds (or the day an `activate_want` names it); with no `urgent_when` it is active from day 0 |
| A-2 | `urgent_when` only **activates** a Want. Once active it stays active until resolved, failed, or its deadline fires |
| A-3 | `on_deadline` fires once, only if the Want is still active at the deadline. `resolve_want` and `fail_want` both stop it |
| A-4 | A dead NPC's own Wants are failed. Other NPCs' Wants are not retired automatically |
| A-5 | Effects within one round do not see each other (snapshot per round). Rounds are capped |
| A-6 | A Quest can start only if its Module is unlocked, it is not complete, and its gate — the quest-gates sidecar — holds |

A world that disagrees with one of these is disagreeing with the simulator, not with the engine:
the run is still the best evidence there is, and the assumption belongs in the world's own notes.

## Coverage

With `--coverage`, after every scenario has run it compares everything that *could* fire against
what did, and fails if any event, Want deadline or Quest was never exercised (`NEVER: …`). That is
the line that catches an under-tested thread — and it is the reason to run coverage over the whole
set rather than one scenario at a time.

## What it cannot do

It skips the predicates and effects it cannot model faithfully:

- **Conditions not modelled:** `has_item`, `disposition_*`, `faction_rep_gte`, `season_is`,
  `player_level_gte`, `milestone_complete`.
- **Effects only noted, not modelled:** `spawn_encounter`, `set_exit_state`, `emit_ripple`,
  `adjust_disposition`, `grant_reward`.

So it proves the **logic graph** of flags, edges, Wants and events — never combat, rooms, items or
narration.

## Running it

The schemas come from the engine's published package, or from a platform checkout while one is being
developed — `worldkit-docs/tools.md`'s setup section is the authority on which. Then:

```bash
node tools/transform.mjs                                  # build the Game Ready Repository first

# one scenario, full log
node tools/simulate-world.mjs campaigns/<id>/scenarios/<name>.yaml
# one scenario, as a table (for a playthrough note)
node tools/simulate-world.mjs --md campaigns/<id>/scenarios/<name>.yaml
# everything under vault.scenarios, quiet, with coverage
node tools/simulate-world.mjs --quiet --coverage
```

A scenario's `start: { fast_forward: <stage flag> }` generates and applies a Campaign start state
rather than replaying from day 0, which is how a late-game thread is tested without a long scenario.
