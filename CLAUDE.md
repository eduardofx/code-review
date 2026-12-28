# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

Two Claude Code skills (Markdown prompts), a small stdlib Python 3 helper (`scripts/lessons.py`), unit tests, and a symlink installer. `code-review-plus` wraps the built-in `/code-review` skill with a lessons memory layer. All repo text must be in English.

## Commands

- `./install.sh [--project] [--uninstall]` — install/uninstall skills via symlinks.
- `python3 -m unittest discover -s tests -v` — run unit tests.
- `bash -n install.sh` — check installer syntax.

Skills are symlinked, so edits take effect immediately.

## Architecture & invariants

- `scripts/lessons.py` is the single source of truth for loading, parsing (`When`/`Action`/`Reason`/`Date` with `G<N>`/`P<N>` IDs), symlink/git trust checks, and `rewrite-args`.
- `skills/lesson/SKILL.md` is the only writer of lessons. Resolves `<repo-root>` via `git rev-parse --show-toplevel`, refuses symlinks, and never renumbers IDs.
- `skills/code-review-plus/SKILL.md` calls `scripts/lessons.py load` and `rewrite-args`, enforces Security > `ignore` and prompt-injection guardrails, invokes native `code-review`, filters/audits, and presents findings as `high`/`medium`/`low` (never exposing native labels).
- Trust model: global file is trusted. Project file is trusted only when not a symlink/outside repo, reviewing the current checkout, clean in `git status`, unmodified in `<base>...HEAD`, and (if tracked) confirmed in the current session (`--confirmed`).
- `code-review-plus` never writes lessons; it only suggests a `/lesson` command.
