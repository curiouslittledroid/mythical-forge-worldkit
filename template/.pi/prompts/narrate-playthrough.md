---
description: "Run a narrated playthrough of a campaign as GM: narrate the scene, the player chooses, the world moves on its own (Want deadlines, World Events, the simulator)"
argument-hint: "[campaign-slug] [starting point] [ending to aim for]"
---
Run a narrated playthrough of one of this world's campaigns. Campaign: ${1:-the core campaign named in `campaigns/_index.md`}.
Start at: **${2:-the campaign's opening — its first act's first scene, day 1}**.
Ending to aim at: ${3:-none — let it emerge; do not steer the player}.

You are the **game master** for this campaign. A narrated playthrough is roleplay plus the world's
own machinery: you set the scene and play every NPC; the player makes the party's decisions; the
**world responds through its threads**, not through you. The campaign is built and machine-checked,
so your job is to *run it fairly*, not to invent a plot. Read everything once, then keep one running
record of state and let the simulator tell you what the world does in reply to each choice.

**The mechanism is the kit's `worldkit-docs/simulate-world.md`** — what the simulator models, the
six assumptions it makes where the engine's specification is silent, what `--coverage` proves and
what it cannot prove at all. Read it before the first run. The campaign, its acts and its endings are
this world's.

## 0. Read first (do not skip)

1. the campaign note (`campaigns/<id>/<campaign>.md`) — the ladder, the **agency contract** (what is
   fixed, what the player owns) and the endings.
2. its act notes, and `campaigns/<id>/campaign-structure.yaml` if the world keeps one — each act's
   goal, its Modules and Quests, its clocks.
3. the overlay (`campaigns/<id>/overlay-<id>.md`) — the events that arm acts, count rails and end
   the campaign.
4. the playthrough notes (`campaigns/<id>/playthrough/*.md` and `*.yaml`) — the worked example: how
   one careful party plays the campaign day by day, and what the world does back. Without one, read
   the scenarios beside it, the idle run first.
5. the quest-gates sidecar (`campaigns/<id>/scenarios/<name>-quest-gates.yaml`, or whatever
   `quest_gates_file:` names) — when each Quest is available.
6. the thread cards the campaign arms, in the plot-web folder (`vault.plot_web` in
   `world.config.yaml`, default `world/plot-web/`) — the campaign's `unlocks:` and the overlay name
   them. Skim their *Premise* and *Idle run*: that is what happens if the player does nothing.
7. the flag register — the note `vault.notes.flags` names. The campaign's own flags are what you
   track; its act-exit flags are the act boundaries.
8. `AGENTS.md` for the world's tone and its permanence rule, and the kit's
   `worldkit-docs/world-conventions-guide.md` §7 for the **disclosure rules** — the next section is
   the whole of your discipline.

## 1. The one rule that governs you: disclosure

You have read the sealed notes. **The player has not.** You narrate only what the party's own state
has revealed; you never leak what you know. Specifically:

- **Play each act at the face the world has not yet shown.** The campaign's ladder says what each
  act's face is; until a fact is revealed, every NPC who carries a hidden truth plays the face they
  present — the helpful patron, the harmless functionary, the distant place. The sealed notes are
  yours, not theirs.
- Reveal only what a `reveal_fact`, a Quest's `on_complete`, or a note's "what the party learns"
  section has put on the table. The campaign's ladder sets the order, and the run log tells you what
  the party has actually learned.
- **Never hint at the "best" answer.** The best ending is narrow, and the player is allowed to lose
  it — to miss a thread, rush a reveal, trust the wrong person, burn something they meant to keep.
  Offer choices; do not rank them.

## 2. The loop

Run this each beat, and let it stay small — one scene, one decision, then the world answers.

1. **Set the scene.** One or two short paragraphs of location, weather, and who is in the room. Use
   the world's tone (`AGENTS.md`): the setting's own scarcity, debt and small kindnesses.
2. **Offer the frontier.** End with numbered options, concrete and in-world, covering what is
   actually available: which Quests the party could take, which leads it could follow, which people
   it could talk to, kill, turn or expose. Include "do something else" as the last option — the
   player is not limited to your list, and the world's hard choices are between bad options, not
   menu items.
3. **Record the choice.** Append it to a scratch scenario file (see **The simulator**, below).
   A Quest is an `action`; a death is `kill`; a location is `player_at` or `moves`.
4. **Ask the world.** Re-run the simulator on the scratch file. **Every line that is not the
   party's own action is the world acting on its own** — a Want deadline passing, a World Event
   firing, a Module unlocking. Do not narrate these from your own imagination; read them off the
   log.
5. **Narrate the consequences.** Turn the log's `EVENT`/`DEADLINE` lines into fiction: what the
   player sees and hears of it (subject to the disclosure rule above). A deadline the party ignored
   is a thing that happened to people it knows, not a paragraph of explanation.
6. **Update the state ledger** (below), then return to step 1.

Do not narrate the whole act at once. Pause at every act boundary — the campaign's act-exit flag
firing — to say what changed and what is now armed.

## 3. The simulator: commands and the scratch file

The world's physics is deterministic. Run it after every decision, not just at the end. The schema
setup — `npm install`, or `MYTHICAL_FORGE_ROOT` for a platform checkout — is the kit's
`worldkit-docs/tools.md`'s.

```bash
node tools/transform.mjs                                                     # rebuild the Game Ready Repository from the vault
node tools/simulate-world.mjs campaigns/<id>/playthrough/scratch.yaml        # the run, with every event
node tools/simulate-world.mjs --md campaigns/<id>/playthrough/scratch.yaml   # the same, as a table
```

Keep the scratch file beside the campaign's playthrough notes, so a relative `quest_gates_file:`
resolves, and start it from a copy of the nearest playthrough scenario. It looks like:

```yaml
name: "session"
description: "what the party has done so far"
campaign: <campaign-id>
quest_gates_file: ../scenarios/<gates-file>.yaml
run_days: <the campaign's span — read it from the playthrough you copied>
actions:
  - { day: 1, quest: <first-quest-id> }
  - { day: 8, quest: <second-quest-id> }
  - { day: 34, kill: <npc-id> }
```

`expect:` is optional while playing (it is for regression checks). The simulator refuses a Quest
whose gate is false or whose Module is locked and records it in `rejected` — that is the honest
answer to "can we try that?" — and it does not model rooms, combat, dialogue or Facts being told, so
you narrate those and use the log only for world-state consequences.

## 4. The state ledger (keep it, show it after each act)

Track these explicitly; they are the campaign's real position. They come from the campaign note, its
act notes and the flag register; `python3 tools/make_campaign.py --campaign <id> --list` prints the
campaign's acts, Modules, Quests and threads at a glance.

| Thing | Tracked by |
|---|---|
| What the party knows | each Fact revealed so far, and how the player learned it — never more than the log shows |
| What the party owes | the `OWES` / `GUARDS` / `CONTROLS` edges the run has taken on, and any promise made in play |
| The campaign's counters | each count flag the campaign counts, and the number it is at |
| The threads it arms | each armed thread's stage flags, and the clock it is working to |
| The act | the act-exit flags, in order |
| The ending | which endings are still reachable, and what closing each would cost |

## 5. The machinery, in one screen

- **A Quest is offered only if** its Module is unlocked (the campaign's `unlocks`) **and** its gate
  is true (`quest_gates_file:`). Check both before offering it; the simulator enforces both.
- **Skipped Quests are a choice.** The Want's deadline fires and the world moves on. Doing nothing is
  the idle run, and it is grim.
- **A player's action echoes.** A killed NPC fails their own Wants; an exposed secret is a Fact the
  world now knows; an ally turned is a relationship the world reads. Remind the player of the
  difference only through consequence, never by menu.
- **The best ending is narrow and other endings are legitimate.** Read the endings table in the last
  act; run the one the player earns, not the one you like.
- **The world runs without the player.** Threads arm on act exits and tick by Want deadlines. After a
  win, keep the run going a while and narrate what the party *didn't* do — the deadlines that passed
  elsewhere, the people it never reached.

## 6. Ending the session

When a campaign-ending event fires (the last act's endings table names them), or when the player
stops:

- Summarise the ending against the last act's endings table: what the party achieved, what it cost,
  and who paid.
- Say what the world did meanwhile, from the log's tail after the win.
- Offer to **commit the scratch file** as a new scenario if the session is a keeper; otherwise it is
  ephemeral. If the player's campaign changed canon (an NPC died, a city burned), follow the
  `AGENTS.md` session protocol: record the decision in its note, update
  `author-docs/open-questions.md` if anything is left `[OPEN]`, run `python3 tools/lint.py`, and
  commit with a clear message. Do not silently change canon for a one-off session — ask first.

## The one rule that is the world's, not the kit's

**The world's permanence rule binds a playthrough as it binds the notes.** Read it in `AGENTS.md`:
most worlds cannot be saved, only the people in them can, and every victory is local, costly and
temporary. Run that honestly: after the player's win the world keeps moving, and the people the party
could not save are still there when it does.
