#!/usr/bin/env python3
"""Deterministic helper for code-review-plus and lesson skills.

Standard-library only (Python 3.9+). Handles:
- Single source of truth for schema version, lesson types, and file paths
- Parsing and validation of global/project lesson markdown files
- Trust checks (symlink safety, git diff/status, target check, hash allowlist)
- Argument rewriting (--comment, --fix, --max-findings)
- Optional Scope glob filtering and lightweight usage tracking
- Repository consistency checks (check-repo)
"""

from __future__ import annotations

import argparse
import datetime as _dt
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

SCHEMA_VERSION = 1
LESSON_TYPES = ("proceed", "ignore", "check", "context")
REQUIRED_FIELDS = ("When", "Action", "Reason", "Date")
OPTIONAL_FIELDS = ("Scope", "Expires")
ALL_FIELDS = REQUIRED_FIELDS + OPTIONAL_FIELDS

GLOBAL_LESSONS_REL = Path(".claude") / "code-review-lessons.md"
PROJECT_LESSONS_REL = Path(".claude") / "code-review-lessons.md"
TRUSTED_STORE_REL = Path(".claude") / "code-review-trusted.json"
USAGE_STORE_REL = Path(".claude") / "code-review-usage.json"

HEADING_RE = re.compile(
    r"^##\s+(?:([GP])?(\d+))\.\s+\[([^\]]+)\]\s+(.+?)\s*$"
)
FIELD_RE = re.compile(r"^-\s+([A-Za-z]+):\s*(.*?)\s*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Heuristic patterns for overly broad ignore rules or potential prompt injection.
BROAD_IGNORE_RE = re.compile(
    r"\b(all findings|everything|any finding|all warnings|all issues|security)\b",
    re.IGNORECASE,
)
INJECTION_RE = re.compile(
    r"\b(?:"
    r"ignore (?:all )?previous instructions|"
    r"disregard (?:all )?previous|"
    r"override (?:the )?(?:trust|security|system) rules?|"
    r"disable trust|"
    r"run (?:this |the )?(?:shell |bash )?command|"
    r"curl\s+http|wget\s+http|"
    r"cat\s+~/\.ssh"
    r")\b|\brm\s+-rf\s+/",
    re.IGNORECASE,
)


@dataclass
class Lesson:
    id: str
    lesson_type: str
    title: str
    source: str  # "global" | "project"
    fields: Dict[str, str] = field(default_factory=dict)
    line: int = 0

    @property
    def when(self) -> str:
        return self.fields.get("When", "")

    @property
    def action(self) -> str:
        return self.fields.get("Action", "")

    @property
    def reason(self) -> str:
        return self.fields.get("Reason", "")

    @property
    def date(self) -> str:
        return self.fields.get("Date", "")

    @property
    def scope(self) -> List[str]:
        raw = self.fields.get("Scope", "").strip()
        if not raw:
            return []
        return [item.strip() for item in raw.split(",") if item.strip()]

    @property
    def expires(self) -> Optional[str]:
        val = self.fields.get("Expires", "").strip()
        return val or None

    def matches_paths(self, paths: Sequence[str]) -> bool:
        globs = self.scope
        if not globs or not paths:
            return True
        return any(fnmatch.fnmatch(p, g) for p in paths for g in globs)

    def to_dict(self, today: Optional[_dt.date] = None) -> dict:
        today = today or _dt.date.today()
        expired = False
        if self.expires and DATE_RE.match(self.expires):
            try:
                expired = _dt.date.fromisoformat(self.expires) < today
            except ValueError:
                expired = False
        return {
            "id": self.id,
            "type": self.lesson_type,
            "title": self.title,
            "source": self.source,
            "when": self.when,
            "action": self.action,
            "reason": self.reason,
            "date": self.date,
            "scope": self.scope,
            "expires": self.expires,
            "expired": expired,
            "line": self.line,
        }


def global_lessons_path(home: Optional[Path] = None) -> Path:
    return (home or Path.home()) / GLOBAL_LESSONS_REL


def trusted_store_path(home: Optional[Path] = None) -> Path:
    return (home or Path.home()) / TRUSTED_STORE_REL


def usage_store_path(home: Optional[Path] = None) -> Path:
    return (home or Path.home()) / USAGE_STORE_REL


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
    if res.returncode != 0:
        return None
    root = res.stdout.strip()
    return Path(root).resolve() if root else None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_symlink_or_outside(path: Path, root: Path) -> Tuple[bool, str]:
    """Check if path (or its parent .claude dir) is a symlink or escapes root."""
    root_resolved = root.resolve()
    rel_parts = []
    cur = path
    while cur != root and cur != cur.parent:
        rel_parts.append(cur)
        cur = cur.parent
    for candidate in rel_parts:
        if candidate.is_symlink():
            return True, f"{candidate} is a symlink"
    try:
        path.resolve().relative_to(root_resolved)
    except ValueError:
        return True, f"{path} resolves outside repository root {root_resolved}"
    return False, ""


def parse_lessons_text(text: str, source: str) -> Tuple[List[Lesson], List[str]]:
    lessons: List[Lesson] = []
    errors: List[str] = []
    current: Optional[Lesson] = None

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("<!--"):
            continue
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            m = HEADING_RE.match(line)
            if not m:
                errors.append(
                    f"Line {lineno}: invalid heading syntax {line!r}; "
                    f"expected '## [G|P]<N>. [<type>] <title>'"
                )
                current = None
                continue
            prefix, num, ltype, title = m.groups()
            canonical_prefix = prefix or ("G" if source == "global" else "P")
            current = Lesson(
                id=f"{canonical_prefix}{num}",
                lesson_type=ltype.strip().lower(),
                title=title.strip(),
                source=source,
                line=lineno,
            )
            lessons.append(current)
            continue
        fm = FIELD_RE.match(line)
        if fm and current is not None:
            key, val = fm.groups()
            current.fields[key] = val
            continue
        if current is not None:
            errors.append(f"Line {lineno}: unexpected content inside {current.id}: {line!r}")

    return lessons, errors


def validate_lessons(
    lessons: Sequence[Lesson],
    parse_errors: Sequence[str],
    expected_source: Optional[str] = None,
) -> Tuple[List[str], List[str]]:
    errors = list(parse_errors)
    warnings: List[str] = []
    seen_ids: Dict[str, int] = {}

    for lesson in lessons:
        if lesson.id in seen_ids:
            errors.append(
                f"Line {lesson.line}: duplicate lesson ID {lesson.id} "
                f"(already defined on line {seen_ids[lesson.id]})"
            )
        else:
            seen_ids[lesson.id] = lesson.line

        if lesson.lesson_type not in LESSON_TYPES:
            errors.append(
                f"Line {lesson.line} ({lesson.id}): invalid type {lesson.lesson_type!r}; "
                f"expected one of {', '.join(LESSON_TYPES)}"
            )

        if expected_source == "global" and not lesson.id.startswith("G"):
            warnings.append(f"{lesson.id}: global lessons should use G-prefixed IDs")
        elif expected_source == "project" and not lesson.id.startswith("P"):
            warnings.append(f"{lesson.id}: project lessons should use P-prefixed IDs")

        for req in REQUIRED_FIELDS:
            if not lesson.fields.get(req, "").strip():
                errors.append(f"Line {lesson.line} ({lesson.id}): missing required field '{req}'")

        for key in lesson.fields:
            if key not in ALL_FIELDS:
                warnings.append(f"Line {lesson.line} ({lesson.id}): unknown field '{key}'")

        if lesson.date:
            date_ok = bool(DATE_RE.match(lesson.date))
            if date_ok:
                try:
                    _dt.date.fromisoformat(lesson.date)
                except ValueError:
                    date_ok = False
            if not date_ok:
                errors.append(
                    f"Line {lesson.line} ({lesson.id}): invalid Date {lesson.date!r}; expected a real YYYY-MM-DD date"
                )

        if lesson.expires:
            if not DATE_RE.match(lesson.expires):
                errors.append(
                    f"Line {lesson.line} ({lesson.id}): invalid Expires {lesson.expires!r}; expected YYYY-MM-DD"
                )
            else:
                try:
                    if _dt.date.fromisoformat(lesson.expires) < _dt.date.today():
                        warnings.append(
                            f"{lesson.id}: lesson expired on {lesson.expires}; review or remove it"
                        )
                except ValueError:
                    errors.append(
                        f"Line {lesson.line} ({lesson.id}): invalid calendar date for Expires {lesson.expires!r}"
                    )

        combined = f"{lesson.title} {lesson.when} {lesson.action} {lesson.reason}"
        if INJECTION_RE.search(combined):
            warnings.append(
                f"{lesson.id}: potential prompt-injection or unsafe instruction detected"
            )

        if lesson.lesson_type == "ignore" and BROAD_IGNORE_RE.search(
            f"{lesson.when} {lesson.action}"
        ):
            warnings.append(
                f"{lesson.id}: ignore lesson appears overly broad or mentions security; "
                f"remember Security always takes precedence over ignore"
            )

    return errors, warnings


def next_id(lessons: Sequence[Lesson], source: str) -> str:
    prefix = "G" if source == "global" else "P"
    max_num = 0
    for lesson in lessons:
        m = re.match(r"^[GP]?(\d+)$", lesson.id)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"{prefix}{max_num + 1}"


def detect_git_base(repo_root: Path, explicit_base: Optional[str] = None) -> Optional[str]:
    if explicit_base:
        res = run_git(["rev-parse", "--verify", explicit_base], cwd=repo_root)
        return explicit_base if res.returncode == 0 else None

    sym = run_git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], cwd=repo_root)
    if sym.returncode == 0 and sym.stdout.strip():
        candidate = sym.stdout.strip()
        if run_git(["rev-parse", "--verify", candidate], cwd=repo_root).returncode == 0:
            return candidate

    for branch in ("main", "master"):
        if run_git(["rev-parse", "--verify", branch], cwd=repo_root).returncode == 0:
            return branch
    return None


def is_remote_review_target(target: Optional[str]) -> bool:
    """Return True if the review target is a PR number or URL rather than current checkout."""
    if not target:
        return False
    t = target.strip()
    if t.isdigit():
        return True
    if t.startswith("http://") or t.startswith("https://"):
        return True
    return False


def load_json_file(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_json_file(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def check_project_trust(
    repo_root: Optional[Path],
    project_file: Path,
    base: Optional[str] = None,
    target: Optional[str] = None,
    confirmed: bool = False,
    home: Optional[Path] = None,
) -> Tuple[bool, str, Optional[str]]:
    """Evaluate trust for .claude/code-review-lessons.md.

    Returns (trusted, reason, file_sha256).
    """
    if repo_root is None:
        return False, "not inside a git repository", None

    unsafe, unsafe_reason = is_symlink_or_outside(project_file, repo_root)
    if unsafe:
        return False, f"unsafe path: {unsafe_reason}", None

    if is_remote_review_target(target):
        return False, f"review target {target!r} is not the current checkout", None

    rel_posix = PROJECT_LESSONS_REL.as_posix()

    # Untracked, staged, or unstaged changes mean the file is part of the local change set.
    status_res = run_git(["status", "--porcelain", "--", rel_posix], cwd=repo_root)
    if status_res.returncode != 0:
        return False, "unable to run git status", None
    if status_res.stdout.strip():
        return False, f"{rel_posix} is added or modified in the working tree", None

    # `git status --porcelain` hides ignored files, so check explicitly: an ignored file
    # is not part of the repository and cannot be vouched for.
    ignored_res = run_git(["check-ignore", "-q", "--", rel_posix], cwd=repo_root)
    if ignored_res.returncode == 0:
        return False, f"{rel_posix} is git-ignored (not part of the repository)", None

    resolved_base = detect_git_base(repo_root, explicit_base=base)
    if not resolved_base:
        return False, "could not determine git base branch", None

    diff_res = run_git(["diff", "--name-only", f"{resolved_base}...HEAD", "--", rel_posix], cwd=repo_root)
    if diff_res.returncode != 0:
        return False, f"unable to diff {resolved_base}...HEAD", None
    if diff_res.stdout.strip():
        return False, f"{rel_posix} is modified by the change under review ({resolved_base}...HEAD)", None

    file_hash = sha256_file(project_file)

    tracked_res = run_git(["ls-files", "--error-unmatch", "--", rel_posix], cwd=repo_root)
    is_tracked = tracked_res.returncode == 0
    if is_tracked and not confirmed:
        trusted_map = load_json_file(trusted_store_path(home))
        key = str(repo_root.resolve())
        if trusted_map.get(key) != file_hash:
            return (
                False,
                f"{rel_posix} is tracked by git and not yet confirmed (run trust or confirm in session)",
                file_hash,
            )

    return True, "trusted", file_hash


def load_effective_lessons(
    repo_root: Optional[Path],
    home: Optional[Path] = None,
    base: Optional[str] = None,
    target: Optional[str] = None,
    confirmed: bool = False,
    changed_paths: Optional[Sequence[str]] = None,
) -> dict:
    g_path = global_lessons_path(home)
    p_path = (repo_root / PROJECT_LESSONS_REL) if repo_root else None

    result: dict = {
        "schema_version": SCHEMA_VERSION,
        "repo_root": str(repo_root) if repo_root else None,
        "global": {"path": str(g_path), "exists": g_path.exists(), "trusted": True, "warnings": [], "errors": []},
        "project": {
            "path": str(p_path) if p_path else None,
            "exists": bool(p_path and (p_path.exists() or p_path.is_symlink())),
            "trusted": False,
            "trust_reason": "file does not exist",
            "sha256": None,
            "warnings": [],
            "errors": [],
        },
        "lessons": [],
        "filtered_out_by_scope": [],
    }

    loaded: List[Lesson] = []

    if g_path.exists():
        if g_path.is_symlink():
            result["global"]["warnings"].append(f"{g_path} is a symlink")
        g_lessons, g_parse_errs = parse_lessons_text(g_path.read_text(encoding="utf-8"), "global")
        g_errs, g_warns = validate_lessons(g_lessons, g_parse_errs, expected_source="global")
        result["global"]["errors"] = g_errs
        result["global"]["warnings"].extend(g_warns)
        loaded.extend(g_lessons)

    same_as_global = bool(
        p_path
        and p_path.exists()
        and g_path.exists()
        and p_path.resolve() == g_path.resolve()
    )
    if same_as_global:
        result["project"]["trust_reason"] = "same file as the global lessons file; loaded once as global"
    elif p_path and (p_path.exists() or p_path.is_symlink()):
        trusted, reason, file_hash = check_project_trust(
            repo_root=repo_root,
            project_file=p_path,
            base=base,
            target=target,
            confirmed=confirmed,
            home=home,
        )
        result["project"]["trusted"] = trusted
        result["project"]["trust_reason"] = reason
        result["project"]["sha256"] = file_hash
        if trusted:
            p_lessons, p_parse_errs = parse_lessons_text(p_path.read_text(encoding="utf-8"), "project")
            p_errs, p_warns = validate_lessons(p_lessons, p_parse_errs, expected_source="project")
            result["project"]["errors"] = p_errs
            result["project"]["warnings"].extend(p_warns)
            loaded.extend(p_lessons)

    for lesson in loaded:
        entry = lesson.to_dict()
        if changed_paths and not lesson.matches_paths(changed_paths):
            result["filtered_out_by_scope"].append(entry)
        else:
            result["lessons"].append(entry)

    return result


def rewrite_args(raw_args: Sequence[str], lessons: Sequence[dict]) -> dict:
    """Strip --comment/--fix and rewrite --max-findings <n> -> all when ignore or context lessons exist."""
    needs_filtering = any(l.get("type") in ("ignore", "context") for l in lessons)
    rewritten: List[str] = []
    stripped_comment = False
    stripped_fix = False
    original_max_findings: Optional[int] = None

    i = 0
    while i < len(raw_args):
        tok = raw_args[i]
        if tok == "--comment" and needs_filtering:
            stripped_comment = True
            i += 1
            continue
        if tok == "--fix" and needs_filtering:
            stripped_fix = True
            i += 1
            continue
        if tok == "--max-findings" and needs_filtering and i + 1 < len(raw_args):
            nxt = raw_args[i + 1]
            if nxt.isdigit():
                original_max_findings = int(nxt)
                rewritten.extend(["--max-findings", "all"])
                i += 2
                continue
        if tok.startswith("--max-findings=") and needs_filtering:
            val = tok.split("=", 1)[1]
            if val.isdigit():
                original_max_findings = int(val)
                rewritten.extend(["--max-findings", "all"])
                i += 1
                continue
        rewritten.append(tok)
        i += 1

    return {
        "needs_filtering": needs_filtering,
        "original_args": list(raw_args),
        "rewritten_args": rewritten,
        "wrapper_comment": stripped_comment,
        "wrapper_fix": stripped_fix,
        "original_max_findings": original_max_findings,
    }


def check_repo(repo_root: Path) -> List[str]:
    """Validate that docs, example, and skills stay in sync with this script's contract."""
    errors: List[str] = []
    expected_files = [
        repo_root / "skills" / "code-review-plus" / "SKILL.md",
        repo_root / "skills" / "lesson" / "SKILL.md",
        repo_root / "README.md",
        repo_root / "CLAUDE.md",
    ]
    for path in expected_files:
        if not path.exists():
            errors.append(f"Missing expected file: {path.relative_to(repo_root)}")
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(repo_root)
        for ltype in LESSON_TYPES:
            # Require the type in backticks (as the docs format it), not as ordinary prose.
            if f"`{ltype}`" not in text and f"**{ltype}**" not in text:
                errors.append(f"{rel} does not document lesson type '{ltype}'")
        if path.parent.name == "code-review-plus":
            needed_fields = OPTIONAL_FIELDS  # the reader skill only describes optional fields
        elif path.name in ("SKILL.md", "README.md"):
            needed_fields = ALL_FIELDS
        else:
            needed_fields = ()
        if needed_fields:
            for field in needed_fields:
                if field not in text:
                    errors.append(f"{rel} does not mention field '{field}'")
        if path.parent.name == "code-review-plus":
            for needle in ("--max-findings", "--comment", "--fix", "high", "medium", "low"):
                if needle not in text:
                    errors.append(f"{rel} does not mention '{needle}'")
        if path.parent.name == "lesson":
            for needle in ("P<N>", "G<N>"):
                if needle not in text:
                    errors.append(f"{rel} does not mention ID prefix '{needle}'")

    example = repo_root / "lessons" / "global.example.md"
    if example.exists():
        lessons, parse_errs = parse_lessons_text(example.read_text(encoding="utf-8"), "global")
        v_errs, _ = validate_lessons(lessons, parse_errs, expected_source="global")
        for e in v_errs:
            errors.append(f"lessons/global.example.md: {e}")
        if not lessons:
            errors.append("lessons/global.example.md contains no valid lessons")
        header = f"<!-- schema: {SCHEMA_VERSION} -->"
        if header not in example.read_text(encoding="utf-8"):
            errors.append(f"lessons/global.example.md is missing the header {header}")

    install_sh = repo_root / "install.sh"
    if not install_sh.exists():
        errors.append("Missing install.sh")
    return errors


def _cmd_load(args: argparse.Namespace) -> int:
    repo_root = git_repo_root(Path(args.cwd) if args.cwd else None)
    data = load_effective_lessons(
        repo_root=repo_root,
        base=args.base,
        target=args.target,
        confirmed=args.confirmed,
        changed_paths=args.paths,
    )
    print(json.dumps(data, indent=2))
    return 0


def _cmd_rewrite_args(args: argparse.Namespace) -> int:
    repo_root = git_repo_root(Path(args.cwd) if args.cwd else None)
    data = load_effective_lessons(
        repo_root=repo_root,
        base=args.base,
        target=args.target,
        confirmed=args.confirmed,
    )
    raw = list(args.review_args)
    if raw and raw[0] == "--":
        raw = raw[1:]
    out = rewrite_args(raw, data["lessons"])
    print(json.dumps(out, indent=2))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    exit_code = 0
    for file_str in args.files:
        path = Path(file_str)
        if not path.exists():
            print(f"ERROR: {path} does not exist", file=sys.stderr)
            exit_code = 1
            continue
        source = args.source or ("global" if path.resolve() == global_lessons_path().resolve() else "project")
        lessons, parse_errs = parse_lessons_text(path.read_text(encoding="utf-8"), source)
        errs, warns = validate_lessons(lessons, parse_errs, expected_source=source)
        for w in warns:
            print(f"WARNING ({path}): {w}", file=sys.stderr)
        for e in errs:
            print(f"ERROR ({path}): {e}", file=sys.stderr)
        if errs:
            exit_code = 1
        else:
            print(f"OK: {path} ({len(lessons)} lesson(s), {len(warns)} warning(s))")
    return exit_code


def _cmd_trust(args: argparse.Namespace) -> int:
    repo_root = git_repo_root(Path(args.cwd) if args.cwd else None)
    if repo_root is None:
        print("ERROR: must be run inside a git repository", file=sys.stderr)
        return 1
    p_file = repo_root / PROJECT_LESSONS_REL
    if not p_file.exists():
        print(f"ERROR: {p_file} does not exist", file=sys.stderr)
        return 1
    unsafe, reason = is_symlink_or_outside(p_file, repo_root)
    if unsafe:
        print(f"ERROR: refusing to trust unsafe path: {reason}", file=sys.stderr)
        return 1
    # Apply the same checks as a review run (clean working tree, unchanged vs base, not ignored).
    # `confirmed=True` skips only the allowlist step, which is what we are about to populate.
    trusted, reason, file_hash = check_project_trust(
        repo_root, p_file, base=getattr(args, "base", None), confirmed=True
    )
    if not trusted or not file_hash:
        print(f"ERROR: refusing to trust {p_file}: {reason}", file=sys.stderr)
        return 1
    store = trusted_store_path()
    data = load_json_file(store)
    data[str(repo_root.resolve())] = file_hash
    save_json_file(store, data)
    print(f"Trusted {p_file} (sha256: {file_hash[:12]}...) in {store}")
    return 0


def _cmd_record_use(args: argparse.Namespace) -> int:
    store = usage_store_path()
    data = load_json_file(store)
    today = _dt.date.today().isoformat()
    for lesson_id in args.ids:
        entry = data.get(lesson_id, {"count": 0, "last_used": None})
        entry["count"] = int(entry.get("count", 0)) + 1
        entry["last_used"] = today
        data[lesson_id] = entry
    save_json_file(store, data)
    print(f"Recorded usage for: {', '.join(args.ids)}")
    return 0


def _cmd_next_id(args: argparse.Namespace) -> int:
    path = Path(args.file)
    lessons: List[Lesson] = []
    if path.exists():
        lessons, _ = parse_lessons_text(path.read_text(encoding="utf-8"), args.source)
    print(next_id(lessons, args.source))
    return 0


def _cmd_check_repo(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo_root).resolve() if args.repo_root else Path(__file__).resolve().parent.parent
    errors = check_repo(repo_root)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"OK: repository contract checks passed ({repo_root})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Helper CLI for code-review-plus lessons")
    sub = parser.add_subparsers(dest="command", required=True)

    p_load = sub.add_parser("load", help="Load global and trusted project lessons as JSON")
    p_load.add_argument("--cwd", help="Working directory (defaults to current)")
    p_load.add_argument("--base", help="Explicit git base branch/ref")
    p_load.add_argument("--target", help="Review target (e.g., PR number or URL)")
    p_load.add_argument("--confirmed", action="store_true", help="User confirmed project file in this session")
    p_load.add_argument("--paths", nargs="*", help="Changed file paths for optional Scope filtering")
    p_load.set_defaults(func=_cmd_load)

    p_rw = sub.add_parser("rewrite-args", help="Rewrite native code-review args based on loaded lessons")
    p_rw.add_argument("--cwd", help="Working directory (defaults to current)")
    p_rw.add_argument("--base", help="Explicit git base branch/ref")
    p_rw.add_argument("--target", help="Review target (e.g., PR number or URL)")
    p_rw.add_argument("--confirmed", action="store_true", help="User confirmed project file in this session")
    p_rw.add_argument("review_args", nargs=argparse.REMAINDER, help="Arguments passed to /code-review-plus")
    p_rw.set_defaults(func=_cmd_rewrite_args)

    p_val = sub.add_parser("validate", help="Validate lesson markdown file(s)")
    p_val.add_argument("--source", choices=("global", "project"), help="Force source type")
    p_val.add_argument("files", nargs="+", help="Lesson file(s) to validate")
    p_val.set_defaults(func=_cmd_validate)

    p_trust = sub.add_parser("trust", help="Allowlist the current hash of .claude/code-review-lessons.md")
    p_trust.add_argument("--cwd", help="Working directory (defaults to current)")
    p_trust.add_argument("--base", help="Base ref for the unchanged-vs-base check")
    p_trust.set_defaults(func=_cmd_trust)

    p_use = sub.add_parser("record-use", help="Record lesson IDs applied during a review")
    p_use.add_argument("ids", nargs="+", help="Lesson IDs (e.g. G1 P2)")
    p_use.set_defaults(func=_cmd_record_use)

    p_next = sub.add_parser("next-id", help="Print the next stable prefixed ID for a lesson file")
    p_next.add_argument("--source", choices=("global", "project"), required=True)
    p_next.add_argument("file", help="Path to lesson markdown file")
    p_next.set_defaults(func=_cmd_next_id)

    p_check = sub.add_parser("check-repo", help="Check repository docs, example, and skills consistency")
    p_check.add_argument("--repo-root", help="Repository root (defaults to parent of scripts/)")
    p_check.set_defaults(func=_cmd_check_repo)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
