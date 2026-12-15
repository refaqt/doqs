# 2026-12-15 — The checks read the copies in agent worktrees

## What happened

In a local aqtuator checkout, `validate_cad.py` printed about 400 lines about
files in `.claude/worktrees/`. Claude Code keeps one git worktree per session
there: a full copy of the repository on another branch. The CAD check reported
those copies as if they were part of the checkout. `doqs hide-frames` uses the
same list of files, so it would have changed files in another session's
worktree. The other gates that walk the repository root read the copies too.

CI did not see the problem, because a CI checkout has no worktrees.

## Why it went wrong

The gates walk the repository root with `rglob` and skip only the tooling
submodules (`doqs/`, `.agents/`). Nobody had a checkout with agent worktrees
in mind when the skip list was written.

## What we changed

`is_under_tooling_submodule()` in `scripts/naming_rules.py` now also skips
`.claude/worktrees/` (`AGENT_WORKTREE_DIRS`). Every gate that walks the root
already calls it, so one change covers them all. A test copies a broken machine
into `.claude/worktrees/` and runs the gates and `cad_documents()` against it.

## Prevention rule

A gate that walks the repository root must skip every folder that is not this
checkout's own content: tooling submodules and agent worktrees. Add such a
folder to the one shared list in `scripts/naming_rules.py`, and test a gate
against a checkout that holds a broken copy in that folder.

## Related

- [Validators walked the shared agent kit](2026-09-16_validators-walked-agent-kit.md)
- `docs/architecture/git.md`, the section on tooling submodules
