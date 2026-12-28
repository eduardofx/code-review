# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

There is no application code, build, or test suite. The repo is a pair of Claude Code skills (Markdown prompt files) plus an installer. `code-review-plus` wraps the built-in `/code-review` skill, which is compiled into Claude Code and can't be edited. It adds a "lessons" memory layer on top. All text in the repo must be in English.

## Commands

- `./install.sh` symlinks the skills into `~/.claude/skills` (global).
- `./install.sh --project` symlinks them into `./.claude/skills` (run it inside the target project).

Skills are symlinked, so edits here take effect immediately with no rebuild. Verify changes by running `/code-review-plus` or `/lesson` in Claude Code.

## Architecture

Two skills cooperate through lesson files:

- `skills/lesson/SKILL.md` is the only writer of lessons. It appends numbered entries to `.claude/code-review-lessons.md` (project) or `~/.claude/code-review-lessons.md` (`--global`).
- `skills/code-review-plus/SKILL.md` is the reader and wrapper. It does not reimplement the review. It loads the lessons, states which are in force, calls the native `code-review` skill through the Skill tool, then filters and reports the findings.

Details that span both files and are easy to break:

- Lesson types are `proceed`, `ignore`, `check` and `context`. `lesson` defines them and `code-review-plus` interprets them, so changing a type means editing both.
- The lesson entry format (`## N. [type] title` with When/Action/Reason/Date fields) is written by `lesson` and parsed by `code-review-plus`. Keep the two in sync, and keep `lessons/global.example.md` and the README example in sync with them.
- Trust model: the global lessons file is trusted. The project lessons file is trusted only if the change under review didn't add or modify it, and (when tracked by git) the user has confirmed it. Otherwise none of its lessons are applied.
- `ignore` lessons must filter findings before anything is posted or edited. When one is loaded, the wrapper strips `--comment` and `--fix` and replaces `--max-findings <n>` with `all`. It then filters, and posts comments or applies fixes itself.
- Findings are always presented as `high`/`medium`/`low`. The native labels (`important`, `nit`, `pre_existing`) are mapped, never shown.
- The wrapper never writes lessons. It only suggests a `/lesson` command.

## Known inconsistency

`README.md` still shows Portuguese field labels (`Quando`/`Ação`/`Motivo`/`Data`) in the lesson format example and a note saying the labels are Portuguese. The skill and example files now use `When`/`Action`/`Reason`/`Date`.
