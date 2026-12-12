#!/usr/bin/env bash
# Run from the project directory. The gate invokes this copy from the main
# checkout, so factory helpers must resolve relative to this script.
set -uo pipefail

mode=full
if [[ $# == 1 && $1 == --secrets-only ]]; then
  mode=secrets-only
  # This mode hides diagnostics and reports crashes through the S1 result line.
  # Rerun bash factory/checks.sh with no arguments to see the crash error.
  exec 2>/dev/null
elif [[ $# != 0 ]]; then
  printf 'Usage: bash factory/checks.sh [--secrets-only]\n' >&2
  exit 2
fi

status=0

run() {
  "$@" || status=1
}

standards_failed() {
  if [[ $mode == secrets-only ]]; then
    printf 'STANDARDS RESULT S1: FAIL\n'
  else
    printf '\n'
    printf 'STANDARDS RESULT %s: FAIL\n' S1 S2 S3 T2
  fi
  status=1
}

factory_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || { standards_failed; exit "$status"; }

if [[ $mode == full && -d tests ]]; then
  run python3 -B "$factory_dir/bin/run-tests"
fi

if [[ $mode == full && -f package.json ]]; then
  if [[ -f package-lock.json ]]; then
    run npm ci --prefer-offline --no-audit --no-fund
  else
    run npm install --no-package-lock --no-audit --no-fund
  fi
  scripts=$(python3 -I -B -c '
import json
with open("package.json", encoding="utf-8") as f:
    scripts = json.load(f).get("scripts", {})
for name in ("lint", "typecheck", "test", "build", "test:e2e"):
    if name in scripts:
        print(name)
') || status=1
  for script in $scripts; do
    case $script in
      test|test:e2e) run env CI=true npm run "$script" ;;
      *) run npm run "$script" ;;
    esac
  done
fi

if [[ $mode == full && ( -f pyproject.toml || -f requirements.txt ) ]]; then
  run python3 -m venv .venv
  run .venv/bin/pip install --quiet --upgrade pip
  if [[ -f requirements.txt ]]; then
    run .venv/bin/pip install --quiet -r requirements.txt
  fi
  if [[ -f pyproject.toml ]]; then
    .venv/bin/pip install --quiet -e '.[dev]' || run .venv/bin/pip install --quiet -e .
  fi
  run .venv/bin/python -m compileall -q -x '(^|/)\.(venv|worktrees)/' .
  if [[ -n $(find . -type d \( -name .venv -o -name .worktrees -o -name node_modules \) -prune \
      -o -type f \( -name 'test_*.py' -o -name '*_test.py' \) -print -quit) ]]; then
    run .venv/bin/pip install --quiet pytest
    run .venv/bin/python -m pytest -q
  fi
fi

# Capture raw tool output privately. Only structured finding fields and
# fixed diagnostic text should reach the checks log.
python3 -I -B - "$factory_dir" "${FACTORY_BASE:-}" "$mode" <<'PY'
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

factory, base, mode = sys.argv[1:]
failed = set()
applicable = {"S1"}
manifests = {"package.json", "requirements.txt", "pyproject.toml"}
skipped = {".git", "node_modules", ".venv", ".worktrees", "factory"}


def fail(rule, message):
    failed.add(rule)
    print(f"STANDARDS FAIL {rule}: {message}", flush=True)


def installed(rule, tool, hint):
    if shutil.which(tool):
        return True
    fail(rule, f"{tool} is not installed ({hint})")
    return False


def call(*args, **kwargs):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kwargs)


def report(*args):
    result = call(*args)
    if result.returncode not in (0, 1):
        raise ValueError("tool failed")
    return result.returncode, json.loads(result.stdout)


def fields(result, key):
    value = result[key]
    if not isinstance(value, list):
        raise ValueError("not a list")
    return value


def ident(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w@./-]+", value, re.ASCII):
        return "(unknown)"
    return value


def location(path, line):
    if not isinstance(path, str) or type(line) is not int or line < 1:
        raise ValueError("invalid location")
    return f"{path if path.isprintable() else ascii(path)}:{line}"


def leaks():
    if not installed("S1", "gitleaks", "install gitleaks >= 8.30.1 from github.com/gitleaks/gitleaks/releases"):
        return
    version = call("gitleaks", "version")
    match = re.match(rb"v?(\d+)\.(\d+)\.(\d+)", version.stdout.strip())
    if version.returncode or not match or tuple(map(int, match.groups())) < (8, 30, 1):
        fail("S1", "gitleaks >= 8.30.1 is required (install from github.com/gitleaks/gitleaks/releases)")
        return
    repo = call("git", "rev-parse", "--absolute-git-dir")
    if repo.returncode:
        raise ValueError("could not resolve the Git directory")
    git_dir = os.fsdecode(repo.stdout.removesuffix(b"\n"))
    head = os.environ.get("FACTORY_SCAN_HEAD", "HEAD") if mode == "secrets-only" else "HEAD"
    if head != "HEAD" and not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("invalid scan commit")
    log_opts = f"{base}..{head}" if base else head
    # Gitleaks also reads .gitleaksignore from its source directory.
    # Scan from a private directory using the checked worktree's Git metadata.
    with tempfile.TemporaryDirectory(prefix="factory-gitleaks-") as directory:
        scratch = Path(directory)
        config = scratch / "gitleaks.toml"
        config.write_text("[extend]\nuseDefault = true\n", encoding="utf-8")
        ignore = scratch / "empty.ignore"
        ignore.touch()
        target = scratch / "report.json"
        scan = call(
            "gitleaks", "git", f"--log-opts={log_opts}", "--redact", "--no-banner",
            "--ignore-gitleaks-allow", "--config", str(config), "--gitleaks-ignore-path", str(ignore),
            "--report-format", "json", "--report-path", str(target), "--exit-code", "10", ".",
            cwd=directory, env=dict(os.environ, GIT_DIR=git_dir),
        )
        if scan.returncode not in (0, 10):
            raise ValueError("gitleaks scan failed")
        findings = json.loads(target.read_bytes())
    if not isinstance(findings, list) or (scan.returncode != 0 and not findings):
        raise ValueError("invalid gitleaks report")
    for hit in findings:
        fail("S1", f"{ident(hit['RuleID'])} {location(hit['File'], hit['StartLine'])}")


def npm_advisories(vulnerabilities, package):
    pending = [package]
    visited = set()
    advisories = set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        for item in fields(vulnerabilities[name], "via"):
            if isinstance(item, str):
                pending.append(item)
            else:
                url = item.get("url", "")
                advisory = re.search(r"/(GHSA-[\w-]+|CVE-[\d-]+)$", url)
                if advisory:
                    advisories.add(advisory[1])
                elif type(item.get("source")) is int:
                    advisories.add(str(item["source"]))
    return ", ".join(sorted(advisories)) or "advisory ID unavailable"


def npm_audit():
    lockfile = Path("package-lock.json")
    if not lockfile.is_file() or call("git", "cat-file", "-e", "HEAD:package-lock.json").returncode:
        fail("S2", "no lockfile (commit package-lock.json)")
        return
    if not installed("S2", "npm", "install Node.js with npm"):
        return
    code, result = report("npm", "audit", "--audit-level=high", "--json")
    vulnerabilities = result["vulnerabilities"]
    if not isinstance(vulnerabilities, dict):
        raise ValueError("invalid npm audit report")
    findings = []
    for package, entry in vulnerabilities.items():
        severity = entry["severity"]
        if severity in ("high", "critical"):
            findings.append(f"{ident(package)} {severity} {npm_advisories(vulnerabilities, package)}")
        elif severity not in ("info", "low", "moderate"):
            raise ValueError("invalid severity")
    if code and not findings:
        raise ValueError("npm audit returned an error")
    for finding in findings:
        fail("S2", finding)


def pip_audit():
    if not installed("S2", "pip-audit", "pipx install pip-audit"):
        return
    target = ("-r", "requirements.txt") if Path("requirements.txt").is_file() else (".",)
    code, result = report("pip-audit", "--format", "json", *target)
    found = False
    for package in fields(result, "dependencies"):
        name = ident(package["name"])
        if "skip_reason" in package:
            fail("S2", f"audit unavailable for {name} (dependency was skipped)")
            continue
        for vuln in fields(package, "vulns"):
            found = True
            advisory = ident(vuln["id"])
            if fields(vuln, "fix_versions"):
                fail("S2", f"{name} {advisory} (fixed version available)")
            else:
                print(f"STANDARDS NOTE S2: {name} {advisory} (no fixed version available)", flush=True)
    if code and not found:
        raise ValueError("pip-audit returned an error")


def semgrep():
    if not installed("S3", "semgrep", "pipx install semgrep"):
        return
    targets = ["."]
    if base:
        diff = call("git", "diff", "--name-only", "-z", "--no-ext-diff", base, "--")
        untracked = call(
            "git", "ls-files", "--others", "--exclude-standard", "-z", "--", ".",
            ":(exclude,glob)**/node_modules/**", ":(exclude,glob)**/.venv/**",
            ":(exclude,glob)**/.worktrees/**",
        )
        if diff.returncode or untracked.returncode:
            raise ValueError("could not list changed files")
        changed = os.fsdecode(diff.stdout + untracked.stdout).split("\0")
        targets = sorted({f"./{p}" for p in changed if p and Path(p).is_file()})
        if not targets:
            return
    applicable.add("S3")
    # --x-ignore-semgrepignore-files (internal, may change between Semgrep
    # releases) stops a project .semgrepignore from hiding findings; it also
    # drops Semgrep's default ignores, so the excludes below restore them.
    excludes = [arg for d in ("node_modules", ".venv", ".worktrees", "dist", "build", "coverage", "factory")
                for arg in ("--exclude", d)]
    code, result = report(
        "semgrep", "scan", "--config", "p/default", "--severity", "ERROR",
        "--error", "--metrics", "off", "--disable-nosem", "--x-ignore-semgrepignore-files",
        *excludes, "--json", *targets,
    )
    findings = fields(result, "results")
    errors = fields(result, "errors") if "errors" in result else []
    for error in errors:
        rule = ident(error.get("rule_id"))
        path = error.get("path")
        label = path if isinstance(path, str) and path.isprintable() else "(unknown)"
        fail("S3", f"semgrep scan coverage incomplete ({rule} {label})")
    if code and not (findings or errors):
        raise ValueError("semgrep returned an error")
    for hit in findings:
        fail("S3", f"{ident(hit['check_id'])} {location(hit['path'], hit['start']['line'])}")


def checked(rule, unavailable, check):
    try:
        check()
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        fail(rule, unavailable)


checked("S1", "gitleaks scan unavailable", leaks)
if mode == "secrets-only":
    print(f"STANDARDS RESULT S1: {'FAIL' if failed else 'PASS'}")
    sys.exit(10 if failed else 0)

has_node = Path("package.json").is_file()
has_python = any(Path(p).is_file() for p in manifests - {"package.json"})
if has_node or has_python:
    applicable.add("S2")
    if has_node:
        checked("S2", "npm audit unavailable", npm_audit)
    if has_python:
        checked("S2", "pip-audit: audit unavailable", pip_audit)
    checked("S3", "semgrep scan unavailable (the rules download needs network access to semgrep.dev)", semgrep)
    if base:
        applicable.add("T2")
        try:
            if subprocess.run([str(Path(factory) / "bin" / "test-lint"), "--base", base]).returncode:
                fail("T2", "test-lint failed (see diagnostics above)")
        except OSError:
            fail("T2", "test-lint could not run")
    else:
        print("STANDARDS NOTE T2: no base commit; test-lint skipped", flush=True)
else:
    listing = call("git", "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listing.returncode:
        fail("layout", "could not list project files")
    for name in os.fsdecode(listing.stdout).split("\0"):
        path = Path(name)
        parents = path.parts[:-1]
        if path.name in manifests and parents and not skipped.intersection(parents) and path.is_file():
            fail("layout", "application manifests must be at the repository root")
            break

# Project output may end without a newline.
print()
for rule in ("S1", "S2", "S3", "T2"):
    if rule in failed:
        outcome = "FAIL"
    else:
        outcome = "PASS" if rule in applicable else "SKIPPED"
    print(f"STANDARDS RESULT {rule}: {outcome}")
sys.exit(10 if failed else 0)
PY

# Exit 10 means the reporter finished with failures. Exit 1 can be a crash.
case $? in
  0) ;;
  10) status=1 ;;
  *) standards_failed ;;
esac

exit "$status"
