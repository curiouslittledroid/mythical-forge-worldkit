#!/usr/bin/env python3
"""Check every section citation against the document it names.

A vault cites its rules by number — "the kit's `worldkit-docs/world-conventions-guide.md` §9.6", "the register's
corrections table (§14)" — and nothing else in the toolchain notices when one of those numbers
stops being true. A document that renumbers silently breaks every citation of it, in both
repositories, and the broken ones read exactly like the correct ones.

What this checks:

1. **The document is named.** A citation inside a paragraph that names a document checks against
   that document; the nearest reference *before* the number wins, which is why a citation should
   name its document in the same sentence.
2. **The document numbers its sections.** Asking for §4 of a document with named sections is an
   error even if §4 would have been plausible.
3. **The number exists** as a heading, or as a numbered table row (`| 14.32 |`), or the cited
   number is a prefix of one (§9 is satisfied by §9.1).
4. **The path exists.** `worldkit-docs/atlas-guide.md` that no longer exists is an error, not a silent pass.

Deliberately not checked: citations of the platform's specs (`Design 23 §1.1`), paths outside the
repository, and **historical** citations — "formerly `worldkit-docs/site-publishing.md` §3.4" describes where something
used to be, so the rule is to write it with a word that says so. A line containing the words
A reference to a document this repository does not have (a kit prompt citing a world's atlas
register, say) is reported as a NOTE: checked where it lives, and visible here, because silence is
how a stale citation in a template stayed invisible until a world ran the check.

`citations: ignore` opts out — on a line, for an example of a bad citation in prose, or in the
first five lines of a file, for a test whose fixtures cite documents that exist only inside it.

**The kit's own check cannot see what a world checks.** This repository keeps its documents
directly in `template/worldkit-docs/` and its demo world under `template/example-world/`, and both are
skipped here -- a template's skeleton notes are another world's, and indexing them would let one
world's note resolve a citation meant for the kit's. But a WORLD holds those same documents at
`worldkit-docs/` with the demo world's `world/` beside them, and the binding rules then have more
documents to choose from. A guide sentence that read "`the-ferrymans-debt.md` is Resolvable, so
section 8.2 sketches one" passed here (no such file) and failed in every world (a file with no
numbered sections). `--as-world` checks the documents in the layout a world reads them in, which is
the only layout where that class of citation can fail.

Usage:
  python3 tools/check_citations.py            # the whole repo
  python3 tools/check_citations.py docs/      # only files under one path
  python3 tools/check_citations.py --as-world # the docs where a world holds them, beside the demo world

Exit codes: 0 clean, 1 mismatches (errors), 2 usage.
"""
from __future__ import annotations

import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Directories that are not the vault: build output, vendored kit prose that is checked where it
# lives (the kit), and the template's mirrored example world.
# Directories that are not prose to check: build output, caches, and the template's mirrored
# example world. `site/` is NOT skipped -- the art prompts are markdown that cites sections.
SKIP_DIRS = {".git", ".obsidian", ".trash", "node_modules", "example-world",
             "__pycache__", ".astro", "dist"}
SKIP_PATHS = {".git", "node_modules", "example-world", "template", "site/node_modules", "site/dist",
              "site/.astro", "site-theme/node_modules", "site-theme/dist", "site-theme/.astro",
              "site/src/content/generated", "site/src/data/generated",
              "site-theme/src/content/generated", "site-theme/src/data/generated"}


# A changelog records what was true at each release, including paths that have since moved. Its
# citations are history, not references: "the rule is in the conventions document §16.1" was true
# when it was written, and rewriting it to today's path would make the entry lie about the past.
SKIP_FILES = {"CHANGELOG.md"}


def skipped(rel: str) -> bool:
    return rel in SKIP_FILES or any(rel == d or rel.startswith(d + "/") for d in SKIP_PATHS)
SCAN_SUFFIXES = {".md", ".py", ".sh", ".mjs", ".yaml", ".yml"}

# The kit's world-facing documents, as prose names them. They live directly in `worldkit-docs/`, in
# both a world and the kit, so the alias is written as the SUFFIX both layouts share --
# `candidate_docs` matches it against whatever the repository actually has.
ALIASES = {
    "conventions": "worldkit-docs/world-conventions-guide.md",
    "world-conventions-guide": "worldkit-docs/world-conventions-guide.md",
    "engine-capability-register": "meta/platform-requests/engine-capability-register.md",
    "capability register": "meta/platform-requests/engine-capability-register.md",
    "campaign-authoring-guide": "worldkit-docs/campaign-authoring-guide.md",
    "thread-pattern": "worldkit-docs/thread-pattern.md",
    "tag-vocabulary-guide": "worldkit-docs/tag-vocabulary-guide.md",
    "agent-protocol": "worldkit-docs/agent-protocol.md",
    "licensing": "worldkit-docs/licensing.md",
}

# A line can opt out: fixture text in a test, or an example of a BAD citation in documentation.
# Write it in a comment or in the surrounding prose of a markdown file.
NOCHECK = "citations: ignore"

CITE = re.compile(r"§\s*(\d+(?:\.\d+)*)|[Ss]ections?\s+(\d+(?:\.\d+)*)")
# A document reference: a path-like token ending in .md, optionally in backticks.
DOCREF = re.compile(r"`([^`]*?\.md)`|([\w./-]+\.md)")
# "was", "formerly", "renumbered": a citation of where something USED to live.
HISTORICAL = re.compile(r"\b(was|were|formerly|previously|used to be|used to live|renumbered)\b",
                        re.IGNORECASE)
EXTERNAL = re.compile(r"Design\s*\d|SRD|\bdesign doc", re.IGNORECASE)


class Doc:
    """A markdown document, with the numbers it can be cited by."""

    def __init__(self, path: Path, rel: str):
        self.path, self.rel = path, rel
        self.headings: set[str] = set()
        self.rows: set[str] = set()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            text = ""
        for line in text.split("\n"):
            m = re.match(r"^#{1,6}\s+(\d+(?:\.\d+)*)", line)
            if m:
                self.headings.add(m.group(1))
                continue
            m = re.match(r"^\|\s*\*{0,2}(\d+(?:\.\d+)*)\*{0,2}\s*\|", line)
            if m:
                self.rows.add(m.group(1))

    @property
    def numbers(self) -> bool:
        return bool(self.headings or self.rows)

    def has(self, number: str) -> bool:
        """Is `number` cited exactly, or as a prefix of a longer number (§9 for §9.4)?"""
        if number in self.headings or number in self.rows:
            return True
        return any(h.startswith(number + ".") for h in self.headings | self.rows)


def scan_docs(root: Path) -> dict[str, Doc]:
    """Every document in the repository, by relative path. All of them, numbered or not: a
    citation of a document that numbers nothing must fail rather than go unchecked."""
    docs: dict[str, Doc] = {}
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root).as_posix()
        if skipped(rel):
            continue
        docs[rel] = Doc(path, rel)
    # `template/` is skipped: its skeleton notes and its example world are a DIFFERENT world, and
    # indexing them would let `author-docs/site.md` (a world note the kit does not hold) resolve to
    # the template's copy of the same name. The kit's own world-facing documents under it are the
    # exception -- they are cited by section from the tools, and must resolve here.
    conventions = root / "template" / "meta" / "conventions"
    if conventions.is_dir():
        for path in sorted(conventions.rglob("*.md")):
            rel = path.relative_to(root).as_posix()
            docs[rel] = Doc(path, rel)
    # The documents that have moved out of the folder to `template/worldkit-docs/` (it is being flattened
    # file by file). They are the kit's, so they are indexed here too.
    for kit_rel, _world_rel in FLAT_DOCS:
        path = root / kit_rel
        if path.is_file():
            docs[kit_rel] = Doc(path, kit_rel)
    return docs


def candidate_docs(token: str, docs: dict[str, Doc]) -> list[Doc]:
    """Documents a reference could mean: as written, as a suffix of a path, or by basename."""
    token = token.strip().lstrip("./")
    found = []
    if token in docs:
        found.append(docs[token])
    if not found:
        for rel, doc in docs.items():
            if rel.endswith("/" + token):
                found.append(doc)
    if not found and "/" not in token:
        # A bare basename may match anywhere (there is nothing else to go on), but a token that names
        # a directory must not: `author-docs/site.md` is not the kit's `worldkit-docs/site-publishing.md`.
        base = token.split("/")[-1]
        found = [doc for rel, doc in docs.items() if rel.split("/")[-1] == base]
    if not found:
        for name, rel in ALIASES.items():          # a prose name for a kit document
            if token == name or token.endswith("/" + name):
                if rel in docs:
                    found.append(docs[rel])
                else:
                    for r, doc in docs.items():
                        if r.endswith("/" + rel):
                            found.append(doc)
    return found


def context(text: str, pos: int) -> str:
    """The stretch of text a citation is read in: from the enclosing heading down to the citation.

    A citation often names its document a few lines earlier -- in the sentence introducing a list,
    say -- so the unit is the whole section rather than the paragraph. The nearest reference BEFORE
    the number still wins, so a wider window only helps citations that name their document earlier.
    """
    head = text.rfind("\n#", 0, pos)
    start = 0 if head == -1 else head + 1
    return text[start:pos]


VAULT_DIRS = ("world/", "campaigns/", "principles/", "maps/", "meta/", "author-docs/")

# The kit's world-facing documents, as (kit path, world path). They all live in
# `worldkit-docs/` now.
FLAT_DOCS = (("template/worldkit-docs/site-publishing.md", "worldkit-docs/site-publishing.md"),
             ("template/worldkit-docs/tag-vocabulary-guide.md", "worldkit-docs/tag-vocabulary-guide.md"),
             ("template/worldkit-docs/testimony-guide.md", "worldkit-docs/testimony-guide.md"),
             ("template/worldkit-docs/licensing.md", "worldkit-docs/licensing.md"),
             ("template/worldkit-docs/atlas-guide.md", "worldkit-docs/atlas-guide.md"),
             ("template/worldkit-docs/agent-protocol.md", "worldkit-docs/agent-protocol.md"),
             ("template/worldkit-docs/tooling.md", "worldkit-docs/tooling.md"),
             ("template/worldkit-docs/thread-pattern.md", "worldkit-docs/thread-pattern.md"),
             ("template/worldkit-docs/campaign-authoring-guide.md", "worldkit-docs/campaign-authoring-guide.md"),
             ("template/worldkit-docs/world-conventions-guide.md", "worldkit-docs/world-conventions-guide.md"),
             ("template/worldkit-docs/timeline.md", "worldkit-docs/timeline.md"),
             ("template/worldkit-docs/plot-web.md", "worldkit-docs/plot-web.md"),
             ("template/worldkit-docs/campaign-workbench.md", "worldkit-docs/campaign-workbench.md"),
             ("template/worldkit-docs/simulate-world.md", "worldkit-docs/simulate-world.md"),
             ("template/worldkit-docs/tools.md", "worldkit-docs/tools.md"))
# The same documents as a world holds them, for classifying a citation.
FLAT_TOKENS = frozenset(world for _kit, world in FLAT_DOCS)


def kit_doc(token: str) -> bool:
    """A kit document: prose the kit owns, held in the vault but not a note. All of them are
    directly in `worldkit-docs/` now."""
    return token in FLAT_TOKENS


def vaultish(token: str) -> bool:
    """A reference to something that looks like one of a world's own documents.

    The kit's own documents live directly in `worldkit-docs/`, which is inside the vault but is not
    a note: it is prose the kit owns, held there so a rule is one file away. Those are documents,
    and a citation of one that does not resolve is an ERROR, not a note.
    """
    if kit_doc(token):
        return False
    return token.startswith(VAULT_DIRS) or token in ALIASES


def references(ctx: str, docs: dict[str, Doc]) -> list[tuple[int, list[Doc], str]]:
    """(offset, documents, as-written) for every document reference in the context.

    Two forms: a path-like token (`worldkit-docs/site-publishing.md`) and a PROSE name for a
    kit document ("conventions", "the guide"). A reference to a note in this vault -- `world/places/a.md`
    -- is not a reference to a document, and is ignored so it cannot shadow one.
    """
    found: list[tuple[int, list[Doc], str]] = []
    for m in DOCREF.finditer(ctx):
        token = (m.group(1) or m.group(2)).strip()
        if token.startswith("http") or token.startswith("~"):
            continue
        candidates = candidate_docs(token, docs)
        if token.startswith(VAULT_DIRS) and not kit_doc(token):
            # A note, not a kit document: citable by number only if it actually numbers sections.
            # Kept even when empty, so it can still say "a document, but not one of this repository's"
            # -- a prompt the kit ships cites the world's atlas register, which lives in a world.
            candidates = [d for d in candidates if d.numbers]
        found.append((m.end(), candidates, token))
    for m in re.finditer(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]", ctx):
        token = m.group(1).strip()
        # A wikilink can only mean a NOTE, and only a note that numbers its sections can be cited
        # by number. The kit's documents are never wikilinked (the kit is not a vault).
        candidates = [d for d in candidate_docs(token, docs) + candidate_docs(token + ".md", docs)
                      if d.numbers and "/conventions/" not in d.rel]
        found.append((m.end(), candidates, f"[[{token}]]"))
    for name in ALIASES:
        # The alias is a PROSE name ("the conventions"), so it must be a whole word AND not a
        # path segment: `worldkit-docs/site-publishing.md` is one document, not a reference to the
        # conventions document plus a stray `site-publishing.md`.
        for m in re.finditer(rf"(?<![\w\-/]){re.escape(name)}(?![\w\-/])", ctx):
            found.append((m.end(), candidate_docs(name, docs), name))
    return sorted(found)


def check_file(path: Path, rel: str, docs: dict[str, Doc]) -> list[tuple[int, str, str]]:
    """(line number, level, message) for every citation in one file."""
    issues: list[tuple[int, str, str]] = []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return issues
    lines = text.split("\n")
    if any(NOCHECK in head for head in lines[:5]):
        return issues                            # the whole file opts out: a fixture world
    offsets, running = [], 0
    for line in lines:
        offsets.append(running)
        running += len(line) + 1

    for m in CITE.finditer(text):
        number = m.group(1) or m.group(2)
        span = text[m.start():m.start() + len(m.group(0)) + 8]
        if re.match(r"^\s*[–—-]\s*\d", span[len(m.group(0)):]) or \
           re.search(r"\d\s*[–—-]\s*$", text[max(0, m.start() - 4):m.start()]):
            continue                                     # a range (1–24), not a citation
        line_no = next((i for i, off in enumerate(offsets) if off > m.start()), len(lines))
        line = lines[line_no - 1] if 0 < line_no <= len(lines) else ""
        if NOCHECK in line:
            continue
        ctx = context(text, m.start())
        ctx_offset = len(ctx)
        # The nearest reference BEFORE the number wins, but a token that matches no document (a
        # fixture path in a test, say) must not stop the search: fall back to the previous one.
        before = [r for r in references(ctx, docs) if r[0] <= ctx_offset]
        # Keep the nearest reference even when this repository has no such document: it is the one
        # the sentence cites, and saying so (a NOTE) beats silently checking a document it did not.
        refs = [r for r in before if r[1] or vaultish(r[2])]
        if refs:
            refs = [refs[-1]]
        if EXTERNAL.search(ctx):
            continue
        if not refs:
            # No document named at all: the file's own numbering (a ROADMAP cites its own sections).
            if before:
                _, _, token = before[-1]
                if vaultish(token):
                    if candidate_docs(token, docs):
                        issues.append((line_no, "warning",
                                       f"§{number} is read against `{token}`, which numbers nothing. "
                                       f"If another document was meant, name it here."))
                    else:
                        issues.append((line_no, "note",
                                       f"§{number} cites `{token}`, which this repository does not have"))
                    continue
                if not (token.startswith(("docs/", "template/docs/"))
                        or kit_doc(token)):
                    continue                          # not a document of ours; checked where it lives
                issues.append((line_no, "error", f"§{number}: no document matches `{token}`"))
                continue
            own = docs.get(rel)
            if own and not own.has(number):
                issues.append((line_no, "error",
                               f"§{number} is not a section of this file ({rel}). "
                               f"Name the document it belongs to in the same sentence."))
            continue
        off, docs_here, token = refs[-1]
        ref_start = max(0, ctx.rfind(token, 0, off))
        between = ctx[max(0, ref_start - 40):ctx_offset]
        if HISTORICAL.search(between):
            continue
        if "Design" in token or "/Users/" in token:
            continue
        if not docs_here:
            if vaultish(token):
                if candidate_docs(token, docs):
                    issues.append((line_no, "warning",
                                   f"§{number} is read against `{token}`, which numbers nothing. "
                                   f"If another document was meant, name it here."))
                else:
                    issues.append((line_no, "note",
                                   f"§{number} cites `{token}`, which this repository does not have"))
                continue
            issues.append((line_no, "error", f"§{number}: no document matches `{token}`"))
            continue
        if len(docs_here) > 1:
            issues.append((line_no, "warning",
                           f"§{number} is ambiguous: `{token}` matches "
                           f"{', '.join(d.rel for d in docs_here)}. Cite the path."))
            if not any(d.has(number) for d in docs_here):
                issues.append((line_no, "error", f"§{number} is in none of them"))
            continue
        doc = docs_here[-1]
        if not doc.numbers:
            issues.append((line_no, "error",
                           f"§{number} cites `{doc.rel}`, which numbers nothing. "
                           f"Cite the section by name."))
        elif not doc.has(number):
            have = sorted(doc.headings | doc.rows)
            shown = ", ".join(have[:12]) + ("…" if len(have) > 12 else "")
            issues.append((line_no, "error",
                           f"§{number} is not in `{doc.rel}`. It numbers: {shown or '(nothing)'}"))
    return issues


def as_world(root: Path) -> tuple[tempfile.TemporaryDirectory, Path]:
    """A throwaway copy of this kit's world-facing material, in the layout a WORLD holds it in.

    The flat documents and `template/worldkit-templates/` -> `worldkit-templates/`, and the demo
    world's `world/`, `campaigns/` and `author-docs/` at the root -- so the documents are read with the same
    neighbours a world gives them. Returns the copy, and the directory to hand to the scanner.
    """
    import tempfile as _t
    tmp = _t.TemporaryDirectory()
    world = Path(tmp.name)
    for source, dest in ((root / "template/worldkit-templates", world / "worldkit-templates"),):
        if source.is_dir():
            shutil.copytree(source, dest, dirs_exist_ok=True)
    for kit_rel, world_rel in FLAT_DOCS:
        source = root / kit_rel
        if source.is_file():
            dest = world / world_rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
    demo = root / "template" / "example-world"
    if demo.is_dir():
        shutil.copytree(demo, world, dirs_exist_ok=True)
    return tmp, world


def main(argv: list[str]) -> int:
    global ROOT
    args = argv[1:]
    if any(a in {"-h", "--help"} for a in args):
        print(__doc__)
        return 0
    as_world_mode = "--as-world" in args
    paths = [a for a in args if a != "--as-world"]
    if len(paths) > 1 or (as_world_mode and paths):
        print("check_citations: name a path, or --as-world, not both", file=sys.stderr)
        return 2

    kit = ROOT
    keep: tempfile.TemporaryDirectory | None = None
    if as_world_mode:
        keep, target = as_world(kit)
        # Every reader below -- the rel paths, the skip list, the file's own numbering -- reads
        # from the root it is handed, so the assembled world becomes the root for this run.
        ROOT = target
    else:
        target = (kit / paths[0]).resolve() if paths else ROOT

    docs = scan_docs(ROOT)
    errors = warnings = notes = checked = 0
    for path in sorted(target.rglob("*")):
        if not path.is_file() or path.suffix not in SCAN_SUFFIXES:
            continue
        rel = path.relative_to(ROOT).as_posix()
        if skipped(rel):
            continue
        issues = check_file(path, rel, docs)
        for line_no, level, message in issues:
            checked += 1
            if level == "error":
                errors += 1
            elif level == "warning":
                warnings += 1
            else:
                notes += 1
            print(f"{rel}:{line_no}: {level.upper()}: {message}")
    print(f"{checked} citation problem(s): {errors} error(s), {warnings} warning(s)"
          + (f", {notes} note(s): references to documents this repository does not have" if notes else ""))
    if keep is not None:
        keep.cleanup()
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
