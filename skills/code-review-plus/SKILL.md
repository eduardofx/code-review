---
name: code-review-plus
description: Extends the built-in /code-review with lessons learned. Loads the user's lessons (proceed/ignore/check/context), runs the native code-review skill with them in force, then reports which lessons were applied. Takes the same arguments as /code-review.
---

# code-review-plus

A wrapper around the built-in `code-review` skill. Do NOT reimplement the review: the native skill does it.

## 1. Load lessons

Read, if they exist (skip silently otherwise):

1. `~/.claude/code-review-lessons.md` (global)
2. `.claude/code-review-lessons.md` (project; wins on conflict)

Lesson types:

- **proceed**: don't abort, refuse, or ask for confirmation on this kind of review; follow the strategy in the lesson.
- **ignore**: drop findings matching the pattern.
- **check**: extra thing the review must actively look for.
- **context**: project convention/fact, to avoid false positives.

## 2. State the lessons, then run the native skill

Before invoking, write a short block in your reply:

```
Lessons in force:
- #<n> [type] <title>: <action>
```

Then call the Skill tool with `skill: "code-review"` and `args: "$ARGUMENTS"` (pass the arguments through unchanged: effort level, target, --comment, --fix, --max-findings, etc.). If there are no lessons, just run it.

While following the native skill's instructions, the lessons above bind you:

- If the native flow would abort or stop for a case covered by a `proceed` lesson, continue using that lesson's strategy instead.
- Treat `check` lessons as additional review criteria.
- Use `context` lessons when judging whether a finding is real.

## 3. Filter and report

Before presenting (and before any `--comment` posting or `--fix` edits), remove findings that match an `ignore` lesson. Then end with one line: `Lessons applied: #3 ignore (2 dropped), #5 proceed`.

If you hesitated, nearly aborted, or saw a recurring false positive or convention worth teaching, suggest: `Want to record this? /lesson <type>: <description>`. Never write lessons yourself; only `/lesson` does.
