"""Parse, fold and summarize the excerpt dispatch journal."""

import fcntl
import os
import re
from collections import Counter
from datetime import datetime, timezone

from _packs import EXCERPT_ID, NAME
from _pocock import SKILLS
from _state import Refused, json_load

JOURNAL = "excerpts.jsonl"
SOURCE = re.compile(r"codex:r[0-9]+/[a-z0-9-]+/[1-9][0-9]*|claude:[a-zA-Z0-9_-]+#[1-9][0-9]*")
LANE = re.compile(r"[a-z0-9-]+")
INTAKE_HEADING = "Change-impact questions (apply them only when the change crosses modules):"


def skills_block(prompt):
    lines = iter(prompt.splitlines())
    for line in lines:
        if line.rstrip(" \t") == "Skills: none":
            return []
        if line.rstrip(" \t") == "Skills:":
            paths = []
            for entry in lines:
                if not entry.startswith("- ") or not entry[2:].strip():
                    break
                paths.append(entry[2:].strip())
            return paths
    return None


def excerpt_id(token):
    match = re.search(rf"(?:^|/)factory/packs/excerpts/({NAME})/({NAME})\.md\Z", token)
    if match:
        return f"{match[1]}:{match[2]}"
    match = re.search(rf"(?:^|/)({NAME})/SKILL\.md\Z", token)
    if match and match[1] in SKILLS:
        return f"pocock:{match[1]}"
    return token if EXCERPT_ID.fullmatch(token) else None


def sent_ids(paths):
    return list(dict.fromkeys(ident for path in paths if (ident := excerpt_id(path)) is not None))


def footer(report_text):
    report = re.split(r"^<!-- pr-body -->[ \t]*\r?$", report_text, maxsplit=1, flags=re.M)[0]
    lines = report.rstrip().splitlines()
    line = lines[-1] if lines else ""
    match = re.fullmatch(r"Excerpts relied on:[ \t]*(.*)", line)
    if not match:
        return None
    value = match[1].strip()
    if not value or value.lower() == "none":
        return [], 0
    tokens, extra = [], 0
    for token in value.split(","):
        words = re.split(r"[\s;]+", token.strip())
        first, *rest = (excerpt_id(word.lstrip("`'\"").rstrip("`'\".;:")) for word in words)
        tokens.append(first)
        extra += sum(ident is not None for ident in rest)
    return list(dict.fromkeys(token for token in tokens if token is not None)), tokens.count(None) + extra


def dispatch_header(prompt, agent_type):
    if agent_type == "intake":
        if any(line.strip(" \t`") == INTAKE_HEADING for line in prompt.splitlines()):
            return 0, "intake"
        return None
    match = re.search(r"\b(Build|Review) round ([0-9]+)\b", prompt)
    if match:
        rnd = int(match[2])
        if match[1] == "Build":
            return rnd, "builder"
        report = re.search(r"\bReport: round-[0-9]+/review-([a-z-]+)\.md\b", prompt)
        return rnd, report[1] if report else agent_type.removeprefix("reviewer-")
    return None


def timestamp(value):
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def valid_ids(value):
    return isinstance(value, list) and all(isinstance(ident, str) and EXCERPT_ID.fullmatch(ident)
                                           for ident in value)


def fold(rows):
    sent, answers, void = {}, {}, set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        source, event = row.get("source"), row.get("event")
        if not isinstance(source, str) or not SOURCE.fullmatch(source):
            continue
        if event == "sent":
            rnd, lane = row.get("round"), row.get("lane")
            started = timestamp(row.get("started"))
            if (type(rnd) is int and rnd >= 0 and isinstance(lane, str)
                    and LANE.fullmatch(lane) and started and valid_ids(row.get("sent"))):
                sent.setdefault(source, (started, row))
        elif event == "void" and source.startswith("codex:"):
            void.add(source)
        elif event == "relied":
            via = "reply" if source.startswith("claude:") else "codex-reply"
            if (valid_ids(row.get("relied")) and type(row.get("unrecognized")) is int
                    and row["unrecognized"] >= 0 and timestamp(row.get("captured")) and row.get("via") == via):
                answers[source] = row

    ordinals = Counter()
    dispatches = []
    for source in sorted(sent.keys() - void, key=lambda source: (sent[source][0], source)):
        _, row = sent[source]
        rnd, lane = row["round"], row["lane"]
        ordinals[rnd, lane] += 1
        answer = answers.get(source, {})
        dispatches.append(dict(source=source, round=rnd, lane=lane, attempt=ordinals[rnd, lane],
                               started=row["started"], sent=list(dict.fromkeys(row["sent"])),
                               relied=answer.get("relied"), unrecognized=answer.get("unrecognized", 0),
                               captured=answer.get("captured"), via=answer.get("via")))
    return dispatches


def read(folder):
    """Return None for a legacy job, or a fold of the complete journal rows."""
    try:
        file = folder.open_file(JOURNAL, os.O_RDONLY, "r")
    except FileNotFoundError:
        return None
    with file:
        fcntl.flock(file, fcntl.LOCK_SH)
        if os.fstat(file.fileno()).st_nlink != 1:
            raise Refused(f"{JOURNAL} must have exactly one link")

        def rows():
            for line in file:
                if not line.endswith("\n"):
                    break
                try:
                    yield json_load(line)
                except (ValueError, RecursionError):
                    continue  # A previously torn tail may have been terminated by the next append.

        return fold(rows())


def summarize(jobs):
    excerpts, unknown_dispatches, no_record, invalid_record = {}, [], [], []
    for job, record in jobs.items():
        if record.get("record") == "none":
            no_record.append(job)
        elif record.get("record") == "invalid":
            invalid_record.append(job)
        for dispatch in record.get("dispatches", ()):
            relied = dispatch["relied"]
            uncertain = dispatch.get("unrecognized", 0) > 0
            if relied is None or (uncertain and not relied):
                unknown_dispatches.append({"job": job, "source": dispatch["source"]})
            evidence = dict(job=job, **{key: dispatch[key] for key in ("source", "round", "lane", "attempt")})
            for ident in dispatch["sent"]:
                row = excerpts.setdefault(ident, dict(sent=0, relied=0, explicit_not_relied=0,
                                                      unknown=0, evidence=[]))
                row["sent"] += 1
                if relied is not None and ident in relied:
                    row["relied"] += 1
                elif relied is None or uncertain:
                    row["unknown"] += 1
                else:
                    row["explicit_not_relied"] += 1
                row["evidence"].append(evidence)
    for row in excerpts.values():
        if row["relied"]:
            row["status"] = "relied"
        elif not row["unknown"]:
            row["status"] = "never-relied"
        else:
            row["status"] = "mixed" if row["explicit_not_relied"] else "unknown"
    return dict(excerpts=excerpts, unknown_dispatches=unknown_dispatches, no_record=no_record,
                invalid_record=invalid_record)
