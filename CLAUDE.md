# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A pair of Claude Code skills (Markdown prompt files), a zero-dependency Python 3 helper (`scripts/lessons.py`), unit tests, and a symlink installer. `code-review-plus` wraps the built-in `/code-review` skill (compiled into Claude Code and not editable) and adds a lessons memory layer on top. All text in the repo must be in English.

## Commands

- `./install.sh [--project] [--init-global] [--dry-run] [--uninstall]` — install/uninstall skills via symlinks.
- `python3 scripts/lessons.py check-repo` — verify docs, example file, and skills match the canonical contract.
- `python3 scripts/lessons.py validate <file>` — validate a lessons markdown file.
- `python3 -m unittest discover -s tests -v` — run unit tests.
- `bash -n install.sh` — check installer syntax.

Skills are symlinked, so edits here take effect immediately with no rebuild.

## Architecture & invariants

- `scripts/lessons.py` is the single source of truth for `SCHEMA_VERSION`, `LESSON_TYPES` (`proceed`, `ignore`, `check`, `context`), required/optional fields (`When`, `Action`, `Reason`, `Date`, optional `Scope`/`Expires`), trust checks, symlink safety, arg rewriting, and `check-repo`.
- `skills/lesson/SKILL.md` is the only writer of lessons. It resolves `<repo-root>` via `git rev-parse --show-toplevel`, refuses symlinked destinations, uses stable prefixed IDs (`P<N>` for project, `G<N>` for global), and never renumbers on deletion.
- `skills/code-review-plus/SKILL.md` is the reader and wrapper. It loads trusted lessons, enforces Security > `ignore` and prompt-injection guardrails, strips `--comment`/`--fix` and rewrites `--max-findings <n>` to `all` whenever any trusted `ignore` or `context` lesson is loaded, invokes native `code-review`, then filters/verifies and reports.
- Trust model: global file is trusted (warn on symlink). Project file is trusted only when not a symlink/outside repo, reviewing the current checkout, clean in `git status --porcelain`, unmodified in `<base>...HEAD`, and (if tracked) either SHA-256 allowlisted in `~/.claude/code-review-trusted.json` or confirmed in session.
- Findings are always presented as `high`/`medium`/`low`. Native labels (`important`, `nit`, `pre_existing`) are mapped, never shown.
- `code-review-plus` never writes lessons; it only suggests a `/lesson` command. (Optional usage counts go to `~/.claude/code-review-usage.json`.)
