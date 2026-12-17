# One runtime or two: Python and Node in the worldkit's toolchain

**Kit maintenance, and an open decision.** A world author never reads this file. What they need is
`worldkit-docs/tooling.md` (which command, when) and the setup paragraph of `README.md`, which
this decision will eventually settle.

Evidence measured against `<world>-codex` at the `v3.4.2` pin, 2026-12-14. Line counts are that
world's vendored `tools/`, which is a faithful copy of the kit's at the pin.

## The question, stated honestly

The kit ships tools in two languages: twenty Python tools that do the words, the site and the
release payload, and five Node tools that do the engine. The proposal on the table was to remove
one of the two runtimes. It surfaced as "convert `tools/transform.mjs` to Python", which the
evidence killed: the transform imports nothing of the platform's, so that port is possible — but it
is not the port that matters, because **it would not remove a runtime.** `validate-world.mjs` calls
`parseAuthoredEntity` and `parseWorldManifest`, which are zod schemas in a JS package. The
transformer's output can only be *proved* by Node.

So the real question is not Python versus Node. It is **one runtime versus two**, and only one
direction is even possible:

| target | possible? | why |
|---|---|---|
| Python only | **no** | the engine's schemas are a JS package (`@curiouslittledroid/authored-content`, zod); nothing in Python can validate an authored entity. Unless the engine publishes JSON Schema, the proof step is Node forever. |
| Node only | **yes** | everything the Python tools do is doable in Node; the site is already Astro (Node), and the engine is already Node. |
| two runtimes (today) | yes | Python 3.12+ stdlib for words and site; Node 18+ for the engine and the site build. |

That asymmetry is the entire case *for* a migration, and it has to be weighed against what it costs
in the part of the toolchain that has no type safety net.

## Inventory: what "all the tooling" actually is

| | Python | Node |
|---|---|---|
| Kit tools | **10,179 lines**, 20 files | **1,625 lines**, 5 files |
| Kit tests | **4,057 lines**, 17 files | 0 — the Node tools are tested *from* Python (`test_kit_config.py` runs `kit_config.mjs --json` and compares) |
| Largest single tool | `site_export.py`, 1,292 | `simulate-world.mjs`, 442 |
| Third-party dependencies | **none.** Standard library only, verified across all 20 tools | `yaml`, plus the engine's schema package |
| Documented invocations | `python3 tools/…` in **27 files** (`tools/lint.py` alone: 31 mentions) | `node tools/…` in **7 files** |
| World-owned tooling (`tools/local/`, the sync never touches it) | **4,500 lines + 1,600 test lines** in one world alone (`make_atlas`, `make_campaign`, `make_plotweb`, `make_timeline`) | — |

Two footnotes that matter to the decision:

1. **The Python half is dependency-free by design.** `lint.py` says "no PyYAML" in a comment, and
   `yaml_subset.py` exists to keep it that way. The kit has three YAML readers today: the strict
   subset (`yaml_subset.py`), a second subset reader in `kit_config.mjs` kept honest by a parity
   test, and the real `yaml` npm package for engine blocks.
2. **The Node half cannot start without a private registry token.** Every Node tool loads `yaml`
   through `requireMf`, which is routed through `schemaRequire()` — so `transform.mjs`, which uses
   none of the engine's schemas, still refuses to run until `npm install` succeeds with a
   `read:packages` token on `@curiouslittledroid`.

## The case for Node only

1. **One runtime, one language, one package manager.** An author installs Node and stops. Today
   `README.md` leads with *"Standard library Python 3.12+; Node 18+ for the transformer and the
   site."*
2. **Node is already non-optional; Python is the removable half.** Every world that publishes runs
   `npm ci && astro build`. Every world that compiles runs `node tools/transform.mjs`. Python is
   required only because the other tools were written in it.
3. **One YAML reader instead of three.** Node-only collapses the subset readers, the parity test and
   the real parser into one, with YAML 1.2 semantics that already match the engine. The
   `truth: true` → `'TRUE'` normalisation in the transform exists *because* of the split, and it is
   the shape of bug this removes permanently.
4. **The compile pipeline becomes one process.** Transform → validate → thread-check → simulate
   currently serialise through a Game Ready Repository on disk and re-parse it three times. In Node
   it is in memory, typed by the same schemas the engine uses.
5. **No Python version drift.** CI pins 3.12, stock macOS ships 3.9.6, a current machine may run 3.15.
   Node pins are `20`/`22` in the workflows and `engines` is enforced by npm.
6. **A better fit for the site.** The site is Astro, Tailwind and pagefind; `site_export.py` is the
   only Python left in an otherwise entirely JS publishing path. `npm run build` would be one
   toolchain end to end.
7. **Contributor pool.** The people likely to extend the kit beyond its maintainer already work in JS
   if they touch `site-theme/`.

## The case against

1. **~14,200 lines to rewrite, in the part of the kit whose proof is "run the pipeline".** 10,179
   tool lines plus 4,057 test lines. Not a port but a re-derivation: regexes over Obsidian
   markdown, wikilink resolution, the British-spelling vocabulary, the disclosure classifier, the
   site exporter's markdown transform. Every one of those fails *silently and wrongly* — a bad
   published site rather than a stack trace.
2. **Worlds pay twice, because `tools/local/` stays Python.** It is world-owned and the sync never
   writes it. A Node-only kit leaves every world bi-lingual — now the *kit* in JS and the *world's
   own scripts* in Python — or forces every world to rewrite its tooling, or obliges the kit to ship
   JS examples authors will actually copy.
3. **It loses the stdlib-only property, which is the best author-facing feature the kit has.** Today
   `python3 tools/lint.py` runs on a fresh clone: no venv, no lockfile, no network, no token, no
   supply chain. A Node equivalent is an `npm install` before a single note can be checked.
4. **The token gate gets worse unless it is fixed deliberately.** `lint`, `citations`, `disclosure`,
   `atlas` and `voice` need nothing today. Moved to Node they would sit beside `transform.mjs`,
   which currently cannot start without the private install — extending an onboarding gate to the
   everyday checks, which is the opposite of "as easy as possible".
5. **The linter stops being patchable.** A 632-line dependency-free `lint.py` is a rule a writer can
   read and fix; the same thing importing the engine's schema package is not.
6. **Migration surface beyond code.** ~27 documents, `tooling.md` (18 Python commands),
   `world-conventions-guide.md`, `site.md`, `atlas-guide.md`, `testimony.md`, three workflows, the prompt files, and
   every world's `AGENTS.md`, `README.md` and `ROADMAP.md` — each a chance for documentation to lie
   about a command. Plus a `TOOLING_VERSION` bump and a release.
7. **CI savings are trivial.** Both runtimes are already installed in `checks.yml` and `site.yml`;
   Node-only saves one `setup-python` step.

## What an author actually experiences

| Journey | Two runtimes (today) | Node only |
|---|---|---|
| Fresh clone → write a note | nothing installed, Obsidian alone | same |
| …→ check the lore | `python3 tools/lint.py` — **zero installs** | `npm install` first |
| …→ compile to the engine | `npm install` + `NODE_AUTH_TOKEN`, four `node` commands | same |
| …→ build the site | `npm ci` in `site-theme/`, then `python3 tools/site_export.py` | `npm ci`, then `astro build` — cleaner |
| …→ write a local generator | copy a Python example | no example unless the kit ships JS ones |

The Node-only win is concentrated in one row, the site. The losses are in the row authors hit most
often (check the lore) and in the thing that makes the kit teachable (local tooling examples).

## The friction is not the language

Three things make this kit hard for an outsider, and all three are cheaper than a rewrite:

1. **The private token.** `requireMf` routes even the transform through `schemaRequire()`, so a tool
   that uses none of the schemas still needs the schema install. Decoupling `yaml` (a plain public
   dependency) leaves the token gating only `validate-world.mjs` and `check-guide.mjs` — the proof,
   not the work.
2. **Command sprawl.** Twenty commands, `python3` or `node` depending on the layer. One
   `tools/check.py` shelling out to each and printing one verdict also creates the single seam where
   an implementation could later be swapped without touching a document.
3. **Two install steps, one of them hostile.** Root `npm install` (private) and `site-theme/`
   `npm ci`. A `tools/doctor.py` reporting Python and Node versions, install state and the one next
   command is a hundred lines and buys more goodwill than any port.

## Recommendation

**Do not migrate now. Do not leave the split as it is either. The seam is right; the friction is
wrong.**

The seam means something: **Python = words, site and payload; Node = the engine.** The one-runtime
benefit is real but concentrated in the site build; the cost is 14,200 lines of rewrite in the code
with no type safety net, plus every world's `tools/local/`, plus 27 documents. Trading a
zero-dependency, zero-install linter for one runtime is a bad trade for external authors today.

Do now:

1. Decouple `yaml` from `requireMf`, so transform, thread-check and the simulator run without the
   private install.
2. One author-facing entrypoint (`tools/check.py`) and `tools/doctor.py`.
3. `README.md` says plainly: *"you can write and check lore with Python 3 alone; Node is needed only
   to compile to the engine and to build the site."*

Sequencing, **if** Node-only is chosen later. One project, not a trickle:

1. `site_export.py`, `lore_export.py`, `atlas_*` → Node. This is the only port that removes a whole
   runtime step from a real workflow, and the site is already the JS half.
2. Then `lint`, `citations`, `disclosure`, `voice` — the everyday path, preserving the zero-install
   property by vendoring a small parser rather than importing the engine's package.
3. Last: the 17 test files → `node:test`, the documents, `TOOLING_VERSION`, and `verify-kit.sh`.
4. Never: the `tools/local/` examples stay Python until the kit ships JS examples authors will copy.

## The decision test

- If the goal is *"an author clones a world and sees something work in under two minutes"*,
  Node-only loses: it adds an install to the first minute.
- If the goal is *"one language for maintainers and one toolchain for a site-plus-engine product"*,
  Node-only wins — but only after the site exporter has left Python, because until then the
  rewrite's hardest 1,300 lines buy the user nothing.

The evidence supports the first goal, which is the one `README.md` sets.
