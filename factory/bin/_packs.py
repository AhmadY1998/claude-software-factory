"""Read, select and check factory-owned skill excerpts."""

import os
import re
from contextlib import contextmanager
from pathlib import Path

from _pocock import SKILLS, paths as pocock_paths
from _state import Refused, json_load, open_factory

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "manifest.json"
NOTICES = "THIRD_PARTY_NOTICES.md"
NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"
EXCERPT_ID = re.compile(f"{NAME}:{NAME}")
LIST_PREDICATES = ("surfaces", "task_kinds", "stacks", "changes")
HEADER = ("source", "path", "lines", "commit", "licence", "credit")
ECC_PIN = "4adeee6732a12d1540f49a4d50a38ce8c97f9a53"
UIUX_PIN = "10c940056cce709c05df020b40e7113d62b3a30e"
REQUIRED_NOTICES = (
    ("github.com/affaan-m/ECC", ECC_PIN, "MIT"),
    ("github.com/nextlevelbuilder/ui-ux-pro-max-skill", UIUX_PIN, "MIT"),
    ("github.com/vercel-labs/agent-skills", ECC_PIN, "MIT"),
    ("github.com/supabase/agent-skills", ECC_PIN, "MIT"),
)
BANNED = {
    "coverage percentage":
        r"\b\d{1,3}\s*%[^\n.]{0,40}\bcover|\bcover(age|ed)\b[^\n.]{0,40}\b\d{1,3}\s*%",
    "one assertion per test": r"\b(one|single|a single)\s+assert(ion)?s?\s+per\s+test",
    "mocking the unit under test":
        r"\bmock(s|ing|ed)?\b[^\n.]{0,40}\b(unit|class|module|function|component|service|code|system)\s+under\s+test",
    "skip/fixme quarantine":
        r"\btest\.(skip|fixme)\b|\b(it|describe)\.skip\b|@pytest\.mark\.skip\b(?!if)|\bquarantin",
    "always-immutable":
        r"\balways\b[^\n.]{0,30}\bimmutab|\b(all|every)\s+(data|state|objects?|values?)\s+(must|should)\s+be\s+immutable",
}
PROSE_SOURCE_ERRORS = {
    "django-double-escape": r"format_html\([^\n]*\bescape\(",
    "supabase-identity": r"\bauth\.uid\(\)",
    "create-all": r"\bcreate_all\b",
    "unmaintained-auth-libs": r"\bpython-jose\b|\bfrom jose import\b|\bpasslib\b",
    "x-xss-protection": r"x-xss-protection|secure_browser_xss_filter",
}
USE_CLIENT = r"""(?m)^[ \t]*(['"])use client\1[ \t]*;?[ \t]*(?://[^\n]*)?$"""
USE_SERVER = r"""(?m)^[ \t]*(['"])use server\1[ \t]*;?[ \t]*(?://[^\n]*)?$"""
# Every pattern in a tuple must match the same fenced block.
SOURCE_ERRORS = {
    **{name: (rf"(?i){pattern}",) for name, pattern in PROSE_SOURCE_ERRORS.items()},
    "nuxt-api-cache": (
        r"""['"]/api/\*\*['"]\s*:\s*\{[^}]*\b"""
        r"(cache\s*:\s*\{|cache\s*:\s*true|swr\s*:\s*(true|\d)|isr\s*:\s*(true|\d))",
    ),
    "react-client-server-action": (USE_CLIENT, USE_SERVER),
    "unchecked-submitted-id": (
        USE_SERVER,
        r"\b(update|delete)\w*\(\s*\{\s*where\s*:\s*\{\s*id\s*:\s*"
        r"[\w.]*(parsed|data|formData|input)[\w.]*(?:\s*\([^()]*\))?\s*,?\s*\}",
    ),
    "fastapi-unscoped-list": (
        r"\bUserService\(\s*db\s*\)",
        r"\.list\(\s*skip\s*=\s*skip\s*,\s*limit\s*=\s*limit\s*\)",
    ),
    "pytest-rollback-after-commit": (
        r"(?m)^[ \t]*yield[ \t]+(?P<fixture>\w+)\b[^\n]*\n"
        r"(?:[^\n]*\n){0,2}[ \t]*(?:await[ \t]+)?(?P=fixture)\.rollback\(\)",
    ),
    "postgres-reload-max-connections": (
        r"(?i)\b(?:ALTER\s+SYSTEM\s+SET\s+max_connections\b|max_connections\s*=)",
        r"(?i)\bpg_reload_conf\(\)",
    ),
    "redis-pending-never-reclaimed": (
        r"(?i)\bxreadgroup\b", r"""['"]>['"]""", r"(?is)\A(?!.*\bx(?:auto)?claim\b)",
    ),
    "stale-check-constraint": (r"CheckConstraint\([^)]*\bcheck\s*=",),
    "unbounded-backfill-loop": (r"while\s+\w+\.exists\(\)",),
}
READ_ERRORS = (OSError, Refused, ValueError)


@contextmanager
def open_packs():
    with open_factory(ROOT) as factory, factory.open_dir("packs") as packs:
        yield packs


def read_file(directory, name):
    try:
        with directory.open_file(name, os.O_RDONLY, "r") as stream:
            if os.fstat(stream.fileno()).st_nlink != 1:
                raise Refused("expected a single link to the file")
            return stream.read()
    except READ_ERRORS as error:
        raise Refused(f"{name}: {error}") from None


def config():
    with open_factory(ROOT) as factory:
        return factory.read_json("config.json")


def caps(settings):
    try:
        stages = settings["skill_packs"]["caps"]
        if isinstance(stages, dict) and stages and all(
            type(limit) is int and limit >= 0 for limit in stages.values()
        ):
            return stages
    except (KeyError, TypeError):
        pass
    raise Refused("config.json: invalid skill_packs caps")


def stage_cap(settings, stage):
    stages = caps(settings)
    if stage not in stages:
        raise Refused(f"unknown stage {stage} (stages: {', '.join(stages)})")
    return stages[stage]


def known_id(name):
    if not isinstance(name, str) or not EXCERPT_ID.fullmatch(name):
        return False
    namespace, skill = name.split(":")
    return namespace != "pocock" or skill in SKILLS


def nonempty_list(value):
    return isinstance(value, list) and bool(value)


def validate_when(when, allowed):
    alternatives = when if isinstance(when, list) else [when]
    if not alternatives or not all(isinstance(clause, dict) for clause in alternatives):
        raise Refused("when must be an object or a non-empty list of objects")
    for clause in alternatives:
        for key, value in clause.items():
            if key in LIST_PREDICATES:
                if isinstance(value, dict) and value.keys() == {"all"}:
                    value = value["all"]
                valid = nonempty_list(value) and all(item in allowed[key] for item in value)
            elif key == "nextjs_major":
                valid = nonempty_list(value) and all(type(item) is int for item in value)
            elif key in ("async_lifespan", "failed_gate"):
                valid = value is True
            else:
                raise Refused(f"unknown when key {key!r}")
            if not valid:
                raise Refused(f"invalid when {key}: {value!r}")


def validate_row(row, stages, allowed):
    required = {"id", "priority", "stages"}
    if not isinstance(row, dict) or not required <= row.keys() <= required | {"when"}:
        raise Refused("expected id, priority, stages and optional when")
    name = row["id"]
    if not known_id(name):
        raise Refused(f"unknown excerpt {name!r}")
    if type(row["priority"]) is not int:
        raise Refused("priority must be an integer")
    targets = row["stages"]
    if not nonempty_list(targets) or not all(isinstance(s, str) and s in stages for s in targets):
        raise Refused(f"invalid stages: {targets!r}")
    if len(targets) != len(set(targets)):
        raise Refused("duplicate stage")
    validate_when(row.get("when", {}), allowed)


def load_manifest(packs, settings, problems):
    document = json_load(read_file(packs, MANIFEST))
    if not isinstance(document, dict) or document.keys() != {"excerpts"} or not isinstance(
        document["excerpts"], list
    ):
        raise Refused("expected an object with an excerpts list")
    stages = caps(settings)
    allowed = dict(settings["job_type"], surfaces=("access", "security", "ui"))
    entries, declared = {}, set()
    for index, row in enumerate(document["excerpts"], 1):
        name = row.get("id") if isinstance(row, dict) else None
        try:
            if known_id(name):
                if name in declared:
                    raise Refused("duplicate ID")
                declared.add(name)
            validate_row(row, stages, allowed)
        except Refused as error:
            problems.append(f"{MANIFEST} entry {index} ({name!r}): {error}")
        else:
            entries[name] = row
    return entries, declared


def runtime_manifest(packs, settings):
    problems = []
    try:
        entries, _ = load_manifest(packs, settings, problems)
    except READ_ERRORS as error:
        raise Refused(f"{MANIFEST}: {error}") from None
    if problems:
        raise Refused(problems[0])
    # Check the notices file on dispatch as well as in the offline checker.
    read_file(packs, NOTICES)
    return entries


def read_excerpt(packs, excerpt_id):
    namespace, name = excerpt_id.split(":")
    filename = name + ".md"
    try:
        with packs.open_dir("excerpts") as excerpts, excerpts.open_dir(namespace) as folder:
            text = read_file(folder, filename)
    except READ_ERRORS as error:
        raise Refused(f"{excerpt_id}: {error}") from None
    # Readers reopen the returned path. Keep the factory checkout trusted through that read.
    return str(ROOT / "packs" / "excerpts" / namespace / filename), text.splitlines()


def resolve(excerpt_id):
    if not known_id(excerpt_id):
        raise Refused(f"unknown excerpt {excerpt_id}")
    with open_packs() as packs:
        if excerpt_id not in runtime_manifest(packs, config()):
            raise Refused(f"unknown excerpt {excerpt_id}")
        if excerpt_id.startswith("pocock:"):
            return str(pocock_paths([excerpt_id.split(":")[1]])[0])
        return read_excerpt(packs, excerpt_id)[0]


def matches_predicate(job, key, value):
    if key in LIST_PREDICATES:
        actual = job[key]
        if isinstance(value, dict):
            return all(item in actual for item in value["all"])
        return any(item in actual for item in value)
    if key == "failed_gate":
        return job[key] is True
    actual = job["facts"].get(key)
    if key == "async_lifespan":
        return actual is True
    return actual in value


def matches(job, when):
    if when == {}:
        return True
    if not job["marked"]:
        return False
    alternatives = when if isinstance(when, list) else [when]
    return any(all(matches_predicate(job, key, value) for key, value in clause.items())
               for clause in alternatives)


def select(job_type, stage):
    """Return ordered (excerpt ID, absolute path) pairs within the stage cap."""
    settings = config()
    remaining = stage_cap(settings, stage)
    selected = []
    with open_packs() as packs:
        entries = runtime_manifest(packs, settings)
        ordered = sorted(entries.values(), key=lambda row: (-row["priority"], row["id"]))
        for row in ordered:
            if stage not in row["stages"] or not matches(job_type, row.get("when", {})):
                continue
            excerpt_id = row["id"]
            namespace, name = excerpt_id.split(":")
            if namespace == "pocock":
                path = str(pocock_paths([name])[0])
            else:
                path, lines = read_excerpt(packs, excerpt_id)
                if len(lines) > remaining:
                    continue
                remaining -= len(lines)
            selected.append((excerpt_id, path))
    return selected


def notice_sections(packs):
    parts = re.split(r"(?m)^##[ \t]+([^\r\n]+)\r?$", read_file(packs, NOTICES))
    return list(zip(parts[1::2], parts[2::2]))


def has_notice(sections, source, commit, licence):
    return any(source.lower() in body.lower() and commit in body and licence in body
               for title, body in sections if title.strip() != "Credits")


def has_credit(sections, credit):
    pattern = rf"(?<![\w-]){re.escape(credit)}(?![\w-])"
    return any(re.search(pattern, body) for title, body in sections if title.strip() == "Credits")


def valid_ranges(value):
    previous = 0
    for span in value.split(","):
        match = re.fullmatch(r"([0-9]+)-([0-9]+)", span.strip())
        if not match:
            return False
        try:
            first, last = map(int, match.groups())
        except ValueError:
            return False
        if not previous < first <= last:
            return False
        previous = last
    return True


def check_header(lines):
    if not lines or lines[0] != "---":
        return {}, lines, ["missing opening source header delimiter"]
    try:
        end = lines.index("---", 1)
    except ValueError:
        return {}, lines[1:], ["missing closing source header delimiter"]
    fields, problems = {}, []
    for line in lines[1:end]:
        key, separator, value = line.partition(":")
        if not separator or key not in HEADER:
            problems.append(f"invalid source header field {key!r}")
        elif key in fields:
            problems.append(f"duplicate source header field {key}")
        else:
            fields[key] = value.strip()
    for key in HEADER:
        if not fields.get(key):
            problems.append(f"missing or empty source header field {key}")
    if fields.keys() == set(HEADER) and tuple(fields) != HEADER:
        problems.append("source header fields must be in order: " + ", ".join(HEADER))
    if fields.get("commit") and not re.fullmatch(r"[0-9a-f]{40}", fields["commit"]):
        problems.append("commit must be 40 lowercase hexadecimal digits")
    if fields.get("lines") and not valid_ranges(fields["lines"]):
        problems.append("lines must be ascending, non-overlapping positive ranges")
    return fields, lines[end + 1:], problems


# Start a new paragraph at Markdown block markers as well as at blank lines.
BLOCK_START = re.compile(r"^(?:#{1,6}\s|[-+*]\s|\d+[.)]\s|```|~~~|\|)")
QUOTE = re.compile(r"^(?:>\s*)+")
# Look for whitespace so a prefix ending in a dotted name cannot end a sentence.
SENTENCE_END = re.compile(r"[.!?]+(?=[\"'`\])]*\s)")
WORD = re.compile(r"\b\w+(?:['’]\w+)?\b")
PROHIBITIONS = {"never", "don't", "don’t", "not", "avoid", "no"}
FENCE = re.compile(r"(`{3,}|~{3,})(.*)")


def paragraphs(lines):
    current = []
    quote_depth = 0
    for line in lines:
        clean = line.strip()
        quote = QUOTE.match(clean)
        depth = quote.group().count(">") if quote else 0
        if quote:
            clean = clean[quote.end():]
        if current and (not clean or depth != quote_depth or BLOCK_START.match(clean)):
            yield " ".join(current)
            current = []
        if clean:
            current.append(clean)
        quote_depth = depth
    if current:
        yield " ".join(current)


def rule_matches(lines, rules):
    for paragraph in paragraphs(lines):
        for rule, pattern in rules.items():
            for match in re.finditer(pattern, paragraph, re.I):
                prefix = SENTENCE_END.split(paragraph[:match.start()])[-1]
                if PROHIBITIONS.isdisjoint(WORD.findall(prefix.lower())[-5:]):
                    yield rule, match.group()


def excerpt_sections(lines):
    """Yield (is_code, lines) sections, preserving line breaks inside fences."""
    fence = ""
    section = []
    for line in lines:
        marker = FENCE.fullmatch(line.strip())
        if marker:
            run, info = marker.groups()
            if not fence and (run.startswith("~") or "`" not in info):
                yield False, section
                fence, section = run, []
                continue
            if fence and run.startswith(fence) and not info:
                yield True, section
                fence, section = "", []
                continue
        section.append(line)
    if section:
        yield bool(fence), section


def check_source_errors(lines):
    found = set()
    for is_code, section in excerpt_sections(lines):
        if not is_code:
            found.update(name for name, _ in rule_matches(section, PROSE_SOURCE_ERRORS))
            continue
        block = "\n".join(section)
        found.update(name for name, patterns in SOURCE_ERRORS.items()
                     if all(re.search(pattern, block) for pattern in patterns))
    # A commit can persist fixture changes even if shown in a separate fence.
    if "pytest-rollback-after-commit" in found and not any(
        re.search(r"\.commit\(\)", line) for line in lines
    ):
        found.remove("pytest-rollback-after-commit")
    return sorted(found)


def check_tree(packs, declared, problems):
    with packs.open_dir("excerpts") as excerpts:
        for namespace in excerpts.names():
            if namespace.startswith("."):
                continue
            if namespace == "pocock":
                problems.append("excerpts/pocock: reserved namespace for plugin skills")
            try:
                with excerpts.open_dir(namespace) as folder:
                    for filename in folder.names():
                        if filename.startswith("."):
                            continue
                        excerpt_id = f"{namespace}:{filename[:-3]}"
                        if not filename.endswith(".md"):
                            problems.append(f"excerpts/{namespace}/{filename}: expected .md extension")
                        elif declared is not None and (
                            namespace == "pocock" or excerpt_id not in declared
                        ):
                            problems.append(f"excerpts/{namespace}/{filename}: not listed in {MANIFEST}")
            except READ_ERRORS as error:
                problems.append(f"excerpts/{namespace}: {error}")


def check_excerpt(excerpt_id, path, lines, limit, sections):
    fields, body, problems = check_header(lines)
    if limit is not None and len(lines) > limit:
        problems.append(f"{len(lines)} lines exceeds stage cap of {limit}")
    if sections is not None:
        attribution = tuple(fields.get(key) for key in ("source", "commit", "licence"))
        if all(attribution) and not has_notice(sections, *attribution):
            problems.append(f"{NOTICES} has no matching notice for {fields['source']}")
        credit = fields.get("credit")
        if credit and credit != "none" and not has_credit(sections, credit):
            problems.append(f"{NOTICES} is missing credit for {credit}")
    problems.extend(f"banned rule ({rule}): {match}" for rule, match in rule_matches(body, BANNED))
    diagnostics = [f"{excerpt_id}: {problem}" for problem in problems]
    diagnostics.extend(f"{path}: source error {name}" for name in check_source_errors(body))
    return diagnostics


def check():
    """Return the problems found in the factory's excerpt tree."""
    problems = []
    try:
        settings = config()
        stages = caps(settings)
        with open_packs() as packs:
            entries, declared, sections = {}, None, None
            try:
                entries, declared = load_manifest(packs, settings, problems)
            except READ_ERRORS as error:
                problems.append(f"{MANIFEST}: {error}")
            try:
                sections = notice_sections(packs)
                for attribution in REQUIRED_NOTICES:
                    if not has_notice(sections, *attribution):
                        problems.append(f"{NOTICES}: missing notice for {attribution[0]}")
                if not has_credit(sections, "linus707"):
                    problems.append(f"{NOTICES}: missing credit for linus707")
            except READ_ERRORS as error:
                problems.append(str(error))
            try:
                check_tree(packs, declared, problems)
            except READ_ERRORS as error:
                problems.append(f"excerpts: {error}")
            for excerpt_id in sorted(declared or ()):
                if excerpt_id.startswith("pocock:"):
                    continue
                try:
                    path, lines = read_excerpt(packs, excerpt_id)
                except Refused as error:
                    problems.append(str(error))
                    continue
                row = entries.get(excerpt_id)
                limit = min(stages[stage] for stage in row["stages"]) if row else None
                problems.extend(check_excerpt(excerpt_id, path, lines, limit, sections))
    except READ_ERRORS as error:
        problems.append(str(error))
    return problems
