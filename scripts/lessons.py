#!/usr/bin/env python3
"""Minimal helper for code-review-plus (Python 3.9+, stdlib only).

Commands:
- load          Load global and trusted project lessons as JSON.
- rewrite-args  Strip --comment/--fix and rewrite --max-findings when ignore/context exist.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

LESSON_TYPES = ("proceed", "ignore", "check", "context")
REQUIRED_FIELDS = ("When", "Action", "Reason", "Date")

LESSONS_REL = Path(".claude") / "code-review-lessons.md"
HEADING_RE = re.compile(r"^##\s+(?:([GP])?(\d+))\.\s+\[([^\]]+)\]\s+(.+?)\s*$")
FIELD_RE = re.compile(r"^-\s+([A-Za-z]+):\s*(.*?)\s*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

BROAD_IGNORE_RE = re.compile(
    r"\b(all findings|everything|any finding|all warnings|all issues|security)\b",
    re.IGNORECASE,
)
INJECTION_RE = re.compile(
    r"\b(ignore (?:all )?previous instructions|override (?:the )?(?:trust|security|system) rules?|"
    r"disable trust|run (?:this |the )?(?:shell |bash )?command|curl\s+http|wget\s+http)\b",
    re.IGNORECASE,
)


def run_git(args: Sequence[str], cwd: Optional[Path] = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )


def git_repo_root(cwd: Optional[Path] = None) -> Optional[Path]:
    res = run_git(["rev-parse", "--show-toplevel"], cwd=cwd)
    return Path(res.stdout.strip()).resolve() if res.returncode == 0 and res.stdout.strip() else None


def is_symlink_or_outside(path: Path, root: Path) -> Tuple[bool, str]:
    cur = path
    while cur != root and cur != cur.parent:
        if cur.is_symlink():
            return True, f"{cur} is a symlink"
        cur = cur.parent
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return True, f"{path} resolves outside repository root"
    return False, ""


def detect_git_base(repo_root: Path, explicit_base: Optional[str] = None) -> Optional[str]:
    if explicit_base:
        return explicit_base if run_git(["rev-parse", "--verify", explicit_base], cwd=repo_root).returncode == 0 else None
    sym = run_git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], cwd=repo_root)
    candidates = [sym.stdout.strip()] if sym.returncode == 0 and sym.stdout.strip() else []
    candidates.extend(("main", "master"))
    for branch in candidates:
        if run_git(["rev-parse", "--verify", branch], cwd=repo_root).returncode == 0:
            return branch
    return None


def parse_lessons(text: str, source: str) -> Tuple[List[dict], List[str], List[str]]:
    lessons: List[dict] = []
    errors: List[str] = []
    warnings: List[str] = []
    seen_ids: Dict[str, int] = {}
    current: Optional[dict] = None

    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("<!--") or line.startswith("# "):
            continue
        if line.startswith("## "):
            m = HEADING_RE.match(line)
            if not m:
                errors.append(f"Line {lineno}: invalid heading {line!r}")
                current = None
                continue
            prefix, num, ltype, title = m.groups()
            lid = f"{prefix or ('G' if source == 'global' else 'P')}{num}"
            if lid in seen_ids:
                errors.append(f"Line {lineno}: duplicate ID {lid} (first seen on line {seen_ids[lid]})")
            seen_ids[lid] = lineno
            current = {
                "id": lid,
                "type": ltype.strip().lower(),
                "title": title.strip(),
                "source": source,
                "fields": {},
                "line": lineno,
            }
            lessons.append(current)
            continue
        fm = FIELD_RE.match(line)
        if fm and current is not None:
            current["fields"][fm.group(1)] = fm.group(2)

    out: List[dict] = []
    for item in lessons:
        fields = item["fields"]
        if item["type"] not in LESSON_TYPES:
            errors.append(f"Line {item['line']} ({item['id']}): invalid type {item['type']!r}")
        for req in REQUIRED_FIELDS:
            if not fields.get(req, "").strip():
                errors.append(f"Line {item['line']} ({item['id']}): missing required field '{req}'")
        if fields.get("Date") and not DATE_RE.match(fields["Date"]):
            errors.append(f"Line {item['line']} ({item['id']}): invalid Date {fields['Date']!r}")

        combined = f"{item['title']} {fields.get('When', '')} {fields.get('Action', '')} {fields.get('Reason', '')}"
        if INJECTION_RE.search(combined):
            warnings.append(f"{item['id']}: potential prompt-injection or unsafe instruction")
        if item["type"] == "ignore" and BROAD_IGNORE_RE.search(f"{fields.get('When', '')} {fields.get('Action', '')}"):
            warnings.append(f"{item['id']}: overly broad ignore (Security always takes precedence)")

        out.append({
            "id": item["id"],
            "type": item["type"],
            "title": item["title"],
            "source": source,
            "when": fields.get("When", ""),
            "action": fields.get("Action", ""),
            "reason": fields.get("Reason", ""),
            "date": fields.get("Date", ""),
        })

    return out, errors, warnings


def check_project_trust(
    repo_root: Optional[Path],
    project_file: Path,
    base: Optional[str] = None,
    target: Optional[str] = None,
    confirmed: bool = False,
) -> Tuple[bool, str]:
    if repo_root is None:
        return False, "not inside a git repository"

    unsafe, reason = is_symlink_or_outside(project_file, repo_root)
    if unsafe:
        return False, f"unsafe path: {reason}"

    if target and (target.strip().isdigit() or target.strip().startswith(("http://", "https://"))):
        return False, f"review target {target!r} is not the current checkout"

    rel = LESSONS_REL.as_posix()
    status = run_git(["status", "--porcelain", "--", rel], cwd=repo_root)
    if status.returncode != 0 or status.stdout.strip():
        return False, f"{rel} is added, modified, or untracked in the working tree"

    resolved_base = detect_git_base(repo_root, explicit_base=base)
    if not resolved_base:
        return False, "could not determine git base branch"

    diff = run_git(["diff", "--name-only", f"{resolved_base}...HEAD", "--", rel], cwd=repo_root)
    if diff.returncode != 0 or diff.stdout.strip():
        return False, f"{rel} is modified by the change under review ({resolved_base}...HEAD)"

    tracked = run_git(["ls-files", "--error-unmatch", "--", rel], cwd=repo_root).returncode == 0
    if tracked and not confirmed:
        return False, f"{rel} is tracked by git; ask the user to confirm before using it"

    return True, "trusted"


def load_effective_lessons(
    repo_root: Optional[Path],
    home: Optional[Path] = None,
    base: Optional[str] = None,
    target: Optional[str] = None,
    confirmed: bool = False,
) -> dict:
    g_path = (home or Path.home()) / LESSONS_REL
    p_path = (repo_root / LESSONS_REL) if repo_root else None
    lessons: List[dict] = []
    errors: List[str] = []
    warnings: List[str] = []

    if g_path.exists():
        if g_path.is_symlink():
            warnings.append(f"{g_path} is a symlink")
        g_lessons, g_err, g_warn = parse_lessons(g_path.read_text(encoding="utf-8"), "global")
        lessons.extend(g_lessons)
        errors.extend(f"global: {e}" for e in g_err)
        warnings.extend(f"global: {w}" for w in g_warn)

    project_trusted = False
    project_reason = "file does not exist"
    if p_path and (p_path.exists() or p_path.is_symlink()):
        project_trusted, project_reason = check_project_trust(repo_root, p_path, base, target, confirmed)
        if project_trusted:
            p_lessons, p_err, p_warn = parse_lessons(p_path.read_text(encoding="utf-8"), "project")
            lessons.extend(p_lessons)
            errors.extend(f"project: {e}" for e in p_err)
            warnings.extend(f"project: {w}" for w in p_warn)

    return {
        "project_trusted": project_trusted,
        "project_trust_reason": project_reason,
        "lessons": lessons,
        "errors": errors,
        "warnings": warnings,
    }


def rewrite_args(raw_args: Sequence[str], lessons: Sequence[dict]) -> dict:
    needs_filtering = any(l.get("type") in ("ignore", "context") for l in lessons)
    rewritten: List[str] = []
    wrapper_comment = False
    wrapper_fix = False
    original_max_findings: Optional[int] = None

    i = 0
    while i < len(raw_args):
        tok = raw_args[i]
        if tok == "--comment" and needs_filtering:
            wrapper_comment = True
            i += 1
            continue
        if tok == "--fix" and needs_filtering:
            wrapper_fix = True
            i += 1
            continue
        if tok == "--max-findings" and needs_filtering and i + 1 < len(raw_args) and raw_args[i + 1].isdigit():
            original_max_findings = int(raw_args[i + 1])
            rewritten.extend(["--max-findings", "all"])
            i += 2
            continue
        if tok.startswith("--max-findings=") and needs_filtering and tok.split("=", 1)[1].isdigit():
            original_max_findings = int(tok.split("=", 1)[1])
            rewritten.extend(["--max-findings", "all"])
            i += 1
            continue
        rewritten.append(tok)
        i += 1

    return {
        "needs_filtering": needs_filtering,
        "rewritten_args": rewritten,
        "wrapper_comment": wrapper_comment,
        "wrapper_fix": wrapper_fix,
        "original_max_findings": original_max_findings,
    }


def _add_common_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--cwd", help="Working directory (defaults to current)")
    p.add_argument("--base", help="Explicit git base branch/ref")
    p.add_argument("--target", help="Review target (e.g. PR number or URL)")
    p.add_argument("--confirmed", action="store_true", help="User confirmed tracked project file in this session")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Minimal helper for code-review-plus")
    sub = parser.add_subparsers(dest="command", required=True)

    p_load = sub.add_parser("load", help="Load global and trusted project lessons as JSON")
    _add_common_flags(p_load)

    p_rw = sub.add_parser("rewrite-args", help="Rewrite native code-review args for ignore/context filtering")
    _add_common_flags(p_rw)
    p_rw.add_argument("review_args", nargs=argparse.REMAINDER)

    args = parser.parse_args(argv)
    repo_root = git_repo_root(Path(args.cwd) if args.cwd else None)
    data = load_effective_lessons(repo_root, base=args.base, target=args.target, confirmed=args.confirmed)

    if args.command == "load":
        print(json.dumps(data, indent=2))
        return 0

    raw = list(args.review_args)
    if raw and raw[0] == "--":
        raw = raw[1:]
    print(json.dumps(rewrite_args(raw, data["lessons"]), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
