---
id: topic_open_questions
kind: TOPIC
title: Open Questions
name_status: agreed
status: agreed
engine: false
tags: []
---

# Open Questions

**Summary:** The demo world's unresolved questions, with the owner and the state. A question lives here
until it is decided; then it moves into the note it is about. **Rule of the vault: a session ends by
moving what it decided out of here.** This is the worked example of the shape; a real world's is longer.

## Deciding

- **[OPEN] Who buys Reed's contract?** [[the-ferrymans-debt]] ends its idle path with the sale, and
  names no buyer — only "the buyer (a later thread's problem)". It blocks a second thread that would
  pick Reed up at the pans; it blocks nothing in this one. **Recommended:** leave the buyer unnamed
  until a thread needs him, then give him a note and an `OWES` or `CONTROLS` edge.
- **[OPEN] What is the Moot?** `fact_ferry_debt_was_padded` leans on "the Moot's own sluice-log", and
  the Moot is named nowhere else — no note, no id. It blocks the proof that the debt is padded, which is
  the party's one non-violent lever. **Recommended:** give the Moot a note (a water-court that keeps the
  sluice-log) and make the log a Fact the party can find, or drop the phrase and let the padding stand
  unprovable.

## Waiting on the platform

- **The demo's one region has no entity kind.** [[the-reach]] is `engine: false` on purpose: a zone is
  not yet an authored entity (the kit's platform request **PR-3**), so `zone_starting_region` resolves in
  the vault and dangles in the Game Ready Repository. The thread's World Events name it. Nothing here
  can convert until a `ZONE` kind ships.
