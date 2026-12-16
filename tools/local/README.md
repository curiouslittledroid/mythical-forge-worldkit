# `tools/local/` — your own tools

**This folder is yours.** Everything the worldkit ships sits in `tools/` beside it. This one folder
is where an author puts their own scripts, and **the kit never deletes what is here, never replaces
it, and never sends it anywhere.**

Put here whatever the codex needs that no other world would: a renderer for *this* world's maps, a
one-off migration script, a check about this world's own facts, a playthrough runner.

## The rules

| | |
|---|---|
| **The sync skips it.** `tools/sync-tooling.sh` replaces `tools/` on every update and excludes `local/`, so a script written here survives every release. It is the one part of `tools/` that is not the kit's. |
| **It is committed, and it is meant to be read.** Unlike `build/`, nothing here is generated and nothing here is ignored. It goes in the repository, and the next author reads it. |
| **It may assume *this* world.** A tool in `tools/` beside it runs against any codex. A script here may assume this one — its folder names, its config ids, its history, its places. That is the point of the folder. |
| **It is not a second toolkit.** A tool that would help the *next* world belongs in `tools/`, where the kit carries it and documents it in `worldkit-docs/tools.md`. If you write one that generalises, say so — moving it into the kit is how the last three visualisation tools arrived. |
| **Nothing reads it for you.** No kit document, prompt, check or lint reads this folder. Name your script in the world's own documentation — a line in `ROADMAP.md`, or the note it serves — or the next person will not know it exists. |

## Running one

```bash
python3 tools/local/<script>.py
```

Nothing needs installing: the kit's tools are standard library Python, and a script here may import
them — `import lint`, `import kit_config`, `import flowyaml` — because they sit one directory up.
That is why this folder lives *inside* `tools/` rather than beside it.

**The one exception to "yours":** the `README.md` you are reading is the kit's. It is placed here on
a sync, like every other kit file, and it will be updated. Nothing else in this folder ever will.
