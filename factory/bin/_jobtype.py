"""Validate intake job types and detect stack facts from a pinned Git tree."""

import hashlib
import json
import re
import subprocess
from collections import defaultdict
from functools import partial
from itertools import chain
from pathlib import Path

from _state import Refused

FACTORY = Path(__file__).resolve().parents[1]
FIELDS = (
    ("TASK KINDS", "task_kinds", "task kind", "kind"),
    ("STACKS", "stacks", "stack", "stack"),
    ("CHANGES", "changes", "change", "change"),
)
IGNORED_DIRS = {b"node_modules", b".venv", b"venv", b"vendor", b"dist", b"build", b".git", b".worktrees"}
MAX_TREE_ENTRIES = 50_000
MAX_BLOBS = 400
MAX_BLOB_SIZE = 256 * 1024
MAX_PYTHON_FILES = 300
MAX_HINTS = 50
MAX_PATH_COMPONENTS = 32
MAX_PATH_LENGTH = 1024
MAX_TOML_KEY_PARTS = 16
# Bound decimal conversion even when Python's integer digit guard is disabled.
MAX_NEXT_MAJOR_DIGITS = 6
PYTHON_STACKS = {
    "django": "django", "fastapi": "fastapi", "celery": "celery", "redis": "redis",
    "psycopg": "postgres", "psycopg2": "postgres", "psycopg2-binary": "postgres", "asyncpg": "postgres",
}
NODE_STACKS = {
    "react": ("react",), "next": ("nextjs", "react"), "vue": ("vue",), "nuxt": ("nuxt", "vue"),
    "vite": ("vite",), "@nestjs/core": ("nestjs",), "prisma": ("prisma",), "@prisma/client": ("prisma",),
    "pg": ("postgres",), "postgres": ("postgres",), "redis": ("redis",), "ioredis": ("redis",),
}
PATH_EXTENSIONS = set(
    "py pyi pyw js jsx mjs cjs ts tsx mts cts vue json jsonc prisma toml txt in lock "
    "yaml yml md mdx rst html htm css scss sass less sql sh bash zsh cfg conf ini "
    "xml graphql gql go rs rb php java kt cs c cpp h hpp swift".split()
)


def marked(job):
    value = job.get("job_type")
    return type(value) is int and value == 1


def check_mark(job):
    result = marked(job)
    if not result and "job_type" in job:
        raise Refused(f"job.json has unsupported job_type: {job['job_type']!r}")
    return result


def raw_headers(headers):
    return {key: headers.get(header) for header, key, _, _ in FIELDS}


def parse_job_type(intake, config):
    parsed = {}
    for header, key, singular, example in FIELDS:
        allowed = config[key]
        none_allowed = key != "task_kinds"
        raw = intake.get(key)
        if raw is None:
            suffix = " | none" if none_allowed else ""
            raise Refused(f"intake.md needs {header}: <{example}>, ...{suffix} (allowed: {', '.join(allowed)})")
        value = raw.strip()
        if none_allowed and value == "none":
            parsed[key] = []
            continue
        items = [item.strip() for item in value.split(",")]
        if "" in items:
            message = f"name {key} or write {header}: none" if none_allowed else "name at least one task kind"
            raise Refused(f"{header} is empty: {message}")
        if none_allowed and "none" in items:
            raise Refused(f"{header}: none can't be combined with other {key}")
        seen = set()
        for item in items:
            if item not in allowed:
                raise Refused(f"unknown {singular}: {item!r}")
            if item in seen:
                raise Refused(f"duplicate {singular}: {item!r}")
            seen.add(item)
        parsed[key] = [item for item in allowed if item in seen]
    return parsed


def body_paths(body):
    for match in re.finditer(r"""`([^`\n]+)`|[^\s`]+""", body):
        token = (match[1] or match[0]).strip().lstrip("([<{\"'")
        punctuation = ",:;!?)]}>\"'"
        if token.rstrip(punctuation).rsplit("/", 1)[-1] == "..":
            continue
        has_slash = "/" in token
        token = token.rstrip("." + punctuation).removeprefix("./")
        stem, _, suffix = token.rpartition(".")
        if has_slash or (match[1] and stem and suffix.lower() in PATH_EXTENSIONS):
            yield token


def hint_paths(body, likely_files):
    prefixes = (path.split("*", 1)[0].strip().removeprefix("./") for path in likely_files)
    for path in chain(body_paths(body), prefixes):
        if not path or len(path) > MAX_PATH_LENGTH or path.startswith("/") or "://" in path:
            continue
        parts = path.split("/")
        if ".." not in parts and sum(part not in {"", "."} for part in parts) <= MAX_PATH_COMPONENTS:
            yield path


def git_command(*args):
    return ["git", "--no-replace-objects", *args]


def git_records(stream):
    pending = []
    while chunk := stream.read1(65536):
        records = chunk.split(b"\0")
        if len(records) == 1:
            pending.append(chunk)
            continue
        if pending:
            pending.append(records[0])
            yield b"".join(pending)
        else:
            yield records[0]
        yield from records[1:-1]
        pending = [records[-1]]


class Tree:
    """Scan only ordinary blobs and enforce the budgets before requesting contents."""

    def __init__(self, base):
        if not isinstance(base, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", base):
            raise Refused(f"job.json has invalid base: {base!r}")
        self.entries = {}
        self.remaining = MAX_BLOBS
        self.truncated = False
        with subprocess.Popen(git_command("ls-tree", "-r", "-l", "-z", base), cwd=FACTORY.parent,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            for index, record in enumerate(git_records(process.stdout)):
                if index == MAX_TREE_ENTRIES:
                    self.truncated = True
                    process.kill()
                    break
                meta, path = record.split(b"\t", 1)
                mode, kind, oid, size = meta.split()
                if mode not in {b"100644", b"100755"} or kind != b"blob":
                    continue
                directories = path.split(b"/")[:-1]
                if IGNORED_DIRS.intersection(directories):
                    continue
                if len(path) > MAX_PATH_LENGTH or len(directories) >= MAX_PATH_COMPONENTS:
                    self.truncated = True
                    continue
                try:
                    path = path.decode("utf-8")
                except UnicodeDecodeError:
                    continue
                self.entries[path] = (oid.decode("ascii"), int(size))
            else:
                error = process.stderr.read()
                if process.wait():
                    raise Refused(f"git ls-tree failed at {base}: {error.decode(errors='replace').strip()}")


def parse_blob(tree, batch, path, parse, default):
    oid, size = tree.entries[path]
    if size > MAX_BLOB_SIZE or not tree.remaining:
        tree.truncated = True
        return default
    tree.remaining -= 1
    batch.stdin.write(f"{oid}\n".encode("ascii"))
    batch.stdin.flush()
    if batch.stdout.readline() != f"{oid} blob {size}\n".encode("ascii"):
        raise Refused(f"git cat-file failed for {path}: unexpected batch header")
    content = batch.stdout.read(size)
    if len(content) != size or batch.stdout.read(1) != b"\n":
        raise Refused(f"git cat-file failed for {path}: incomplete batch response")
    try:
        return parse(content.decode("utf-8"))
    except Exception:
        # Parsing is best effort. The batch response was consumed in full.
        return default


def requirement_names(lines):
    for line in lines:
        line = line.split("#", 1)[0].strip()
        match = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)(?=\s|[\[<>=!~;@]|$)", line)
        if match:
            yield re.sub(r"[-_.]+", "-", match[1]).lower()


# Validate dependency declarations and skip TOML constructs we do not use.
TOML_TOKEN = re.compile(
    r"""[ \t]+|#[^\n]*|\n|"(?:[^"\\\r\n]|\\[^\r\n])*"?|'[^'\r\n]*'?|[A-Za-z0-9_+-]+|."""
)
TOML_STRING = re.compile(
    r""""(?:[^"\\\x00-\x1f\x7f]|\\(?:["\\btnfr]|u[0-9a-fA-F]{4}))*"|'[^'\x00-\x1f\x7f]*'"""
)
TOML_MULTILINE = {
    '"""': re.compile(r'(?:[^"\\]|"(?!"")|\\[\s\S])*"{3,5}'),
    "'''": re.compile(r"(?:[^']|'(?!''))*'{3,5}"),
}
SKIPPED_STRING = object()
TOML_KEY = re.compile(r"[A-Za-z0-9_-]+")
TOML_NUMBER = re.compile(
    r"[+-]?(?:(?:0|[1-9](?:_?[0-9])*)(?:\.[0-9](?:_?[0-9])*)?(?:[eE][+-]?[0-9](?:_?[0-9])*)?"
    r"|inf|nan)|0(?:x[0-9a-fA-F](?:_?[0-9a-fA-F])*|o[0-7](?:_?[0-7])*|b[01](?:_?[01])*)"
)


class TomlPath:
    """Track declarations on individual key components."""

    def __init__(self):
        self.children = {}
        self.kind = None
        self.has_declared_child = False

    def walk(self, parts):
        node = self
        for part in parts:
            child = node.children.get(part)
            if child is None:
                child = node.children[part] = TomlPath()
            node = child
            yield node


class TomlSubset:
    def __init__(self, text):
        self.tokens = self.lex(text.replace("\r\n", "\n"))
        self.token = next(self.tokens, "")

    @staticmethod
    def lex(text):
        pos = 0
        while pos < len(text):
            multiline = TOML_MULTILINE.get(text[pos:pos + 3])
            if multiline is not None:
                match = multiline.match(text, pos + 3)
                if match is None:
                    raise ValueError("unterminated TOML string")
                pos = match.end()
                yield SKIPPED_STRING
                continue
            match = TOML_TOKEN.match(text, pos)
            token = match[0]
            pos = match.end()
            if token[0] not in " \t#":
                yield token

    def pop(self):
        token = self.token
        self.token = next(self.tokens, "")
        return token

    def take(self, token):
        if self.token == token:
            self.pop()
            return True
        return False

    def expect(self, token):
        if not self.take(token):
            raise ValueError("malformed TOML")

    @staticmethod
    def string(token):
        if TOML_STRING.fullmatch(token) is None:
            raise ValueError("malformed TOML string")
        return json.loads(token) if token.startswith('"') else token[1:-1]

    def key(self):
        parts = []
        for _ in range(MAX_TOML_KEY_PARTS):
            token = self.pop()
            if token is SKIPPED_STRING:
                raise ValueError("malformed TOML key")
            if len(token) >= 2 and token.startswith(('"', "'")):
                parts.append(self.string(token))
            elif TOML_KEY.fullmatch(token):
                parts.append(token)
            else:
                raise ValueError("malformed TOML key")
            if not self.take("."):
                return tuple(parts)
        raise ValueError("TOML key has too many parts")

    def newlines(self):
        while self.take("\n"):
            pass

    def value(self):
        if self.take("["):
            items = []
            self.newlines()
            while not self.take("]"):
                items.append(self.value())
                self.newlines()
                if not self.take(","):
                    self.expect("]")
                    break
                self.newlines()
            return items
        if self.take("{"):
            keys = set()
            if not self.take("}"):
                while True:
                    key = self.key()
                    if key in keys:
                        raise ValueError("repeated TOML key")
                    keys.add(key)
                    self.expect("=")
                    self.value()
                    if self.take("}"):
                        break
                    self.expect(",")
            return None
        token = self.pop()
        if token is SKIPPED_STRING:
            return token
        if len(token) >= 2 and token.startswith(('"', "'")):
            return self.string(token)
        if self.take("."):
            fraction = self.pop()
            if not isinstance(fraction, str):
                raise ValueError("malformed TOML number")
            token += "." + fraction
        if token not in {"true", "false"} and not TOML_NUMBER.fullmatch(token):
            raise ValueError("unsupported TOML value")
        return None

    def skip_table_body(self):
        # Array values can begin a continuation line with an opening bracket.
        depth = 0
        line_start = True
        key_parts = 0
        after_dot = False
        while self.token and not (line_start and depth == 0 and self.token == "["):
            token = self.pop()
            if token == "[":
                depth += 1
            elif token == "]":
                depth -= 1
            line_start = token == "\n"
            # Skip values we do not interpret, but still enforce the dotted-key limit.
            if token == "=" and key_parts > MAX_TOML_KEY_PARTS and not after_dot:
                raise ValueError("TOML key has too many parts")
            if token == "." and key_parts and not after_dot:
                after_dot = True
                continue
            if isinstance(token, str) and (token.startswith(('"', "'")) or TOML_KEY.fullmatch(token)):
                key_parts = key_parts + 1 if after_dot else 1
            else:
                key_parts = 0
            after_dot = False

    def assignments(self):
        root = table_node = TomlPath()
        table = ()
        values = {}
        self.newlines()
        while self.token:
            if self.take("["):
                array_table = self.take("[")
                table = self.key()
                nodes = list(root.walk(table))
                table_node = nodes[-1]
                self.expect("]")
                if array_table:
                    self.expect("]")
                if any(node.kind == "value" for node in nodes):
                    raise ValueError("redefined TOML table")
                inside_array = any(node.kind == "array" for node in nodes[:-1])
                if not inside_array:
                    if array_table:
                        if (table_node.kind not in {None, "array"}
                                or table_node.has_declared_child):
                            raise ValueError("redefined TOML table")
                        table_node.kind = "array"
                    elif table_node.kind is not None:
                        raise ValueError("redefined TOML table")
                    else:
                        table_node.kind = "table"
                    for node in nodes[:-1]:
                        node.has_declared_child = True
                # Dependencies inside array elements are outside the parsed subset.
                if array_table or inside_array:
                    if self.token:
                        self.expect("\n")
                    self.skip_table_body()
                    continue
            else:
                key = self.key()
                for index, node in enumerate(table_node.walk(key), 1):
                    if node.kind in {"table", "value", "array"}:
                        raise ValueError("redefined TOML key")
                    if index < len(key):
                        node.kind = "dotted"
                        node.has_declared_child = True
                if node.has_declared_child:
                    raise ValueError("redefined TOML key")
                node.kind = "value"
                self.expect("=")
                values[table + key] = self.value()
            if self.token:
                self.expect("\n")
            self.newlines()
        return values


def pyproject_names(text):
    values = TomlSubset(text).assignments()
    requirements = []
    poetry = []
    for key, value in values.items():
        table, name = key[:-1], key[-1]
        if key == ("project", "dependencies") or table == ("project", "optional-dependencies"):
            if value is SKIPPED_STRING:
                continue
            if not isinstance(value, list):
                return set()
            for item in value:
                if item is SKIPPED_STRING:
                    continue
                if not isinstance(item, str):
                    return set()
                requirements.append(item)
        if (table == ("tool", "poetry", "dependencies")
                    or (len(table) == 5 and table[:3] == ("tool", "poetry", "group")
                        and table[-1] == "dependencies")):
            poetry.append(name)
    return set(requirement_names(requirements + poetry)) - {"python"}


def invalid_json_constant(value):
    raise ValueError(f"invalid JSON constant {value}")


def json_object(text):
    return object_or_empty(json.loads(text, parse_constant=invalid_json_constant,
                                     parse_int=lambda _: None, parse_float=lambda _: None))


def object_or_empty(value):
    return value if isinstance(value, dict) else {}


def node_dependencies(text):
    package = json_object(text)
    deps = object_or_empty(package.get("peerDependencies")).copy()
    # A peer requirement alone does not indicate that this app uses Vite.
    deps.pop("vite", None)
    # A runtime dependency takes precedence over a duplicate dev or peer entry.
    for field in ("devDependencies", "dependencies"):
        deps.update(object_or_empty(package.get(field)))
    return deps


NUMBER = r"(?:0|[1-9][0-9]*)"
SEMVER_SUFFIX = r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
EXACT_VERSION = rf"({NUMBER})\.{NUMBER}\.{NUMBER}{SEMVER_SUFFIX}"
NEXT_RANGE = re.compile(
    rf"(?:[~^]?{EXACT_VERSION}|[~^]?({NUMBER})(?:\.{NUMBER})?|({NUMBER})(?:\.{NUMBER})?\.[xX]|({NUMBER})\.[xX]\.[xX])"
)
LOCK_NEXT = "node_modules/next"


def next_major(version, pattern):
    try:
        if isinstance(version, str):
            match = re.fullmatch(pattern, version.strip())
            if match:
                major = next(group for group in match.groups() if group is not None)
                if len(major) <= MAX_NEXT_MAJOR_DIGITS:
                    return int(major)
    except Exception:
        pass
    return None


def installed_next(packages, path):
    entry = object_or_empty(packages.get(path))
    return next_major(entry.get("version"), EXACT_VERSION)


def next_version(app, declared, read_lock):
    _, version = read_lock(app)
    if version is not None:
        return version
    if app != ".":
        root, hoisted = read_lock(".")
        version = installed_next(root, f"{app}/{LOCK_NEXT}")
        if version is None and app in root:
            version = hoisted
        if version is not None:
            return version
    return next_major(declared, NEXT_RANGE)


PYTHON_NON_CODE = re.compile(
    r"""#[^\r\n]*|'''(?:[^'\\]|'(?!'')|\\[\s\S])*(?:''')?|"""
    r'"""(?:[^"\\]|"(?!"")|\\[\s\S])*(?:""")?|'
    r"""'(?:[^'\\\r\n]|\\[\s\S])*'?|"(?:[^"\\\r\n]|\\[\s\S])*"?"""
)
ASYNC_DEF = re.compile(r"(?m)^[ \t]*async[ \t]+def[ \t]+([^\W\d]\w*)\s*\(")
LIFESPAN_TOKENS = re.compile(
    r"(?P<signature>\bdef[ \t]+[^\W\d]\w*\s*\()|\blambda\b|[()\[\]{}:]"
    r"|(?<=[(,])\s*lifespan\s*=\s*(?P<argument>[^\W\d]\w*)\s*(?=[,)])"
)


def has_async_lifespan(text):
    source = PYTHON_NON_CODE.sub(lambda match: "" if match[0].startswith("#") else "''", text)
    definitions = set(ASYNC_DEF.findall(source))
    if not definitions:
        return False
    # A parameter default has the same spelling as a keyword argument.
    outer_contexts = []
    in_signature = False
    lambdas = 0
    for match in LIFESPAN_TOKENS.finditer(source):
        token = match[0]
        if match["argument"] is not None:
            if outer_contexts and not in_signature and not lambdas and match["argument"] in definitions:
                return True
        elif token == "lambda":
            lambdas += 1
        elif token == ":" and lambdas:
            lambdas -= 1
        elif match["signature"] is not None or token in "([{":
            outer_contexts.append((in_signature, lambdas))
            in_signature = match["signature"] is not None
            lambdas = 0
        elif token in ")]}" and outer_contexts:
            in_signature, lambdas = outer_contexts.pop()
    return False


def python_manifest(name):
    return (name in {"pyproject.toml", "Pipfile", "setup.py"}
            or (name.startswith("requirements") and name.endswith(".txt")))


def enclosing_app(directory, memo):
    visited = []
    while directory not in memo:
        visited.append(directory)
        directory = directory.rsplit("/", 1)[0] if "/" in directory else "."
    app = memo[directory]
    for directory in visited:
        memo[directory] = app
    return app


PRISMA_TOKEN = re.compile(r'//.*|"(?:[^"\\]|\\.)*"?|\w+|\S')


def prisma_postgres(text):
    # Track the block across lines, ignoring braces and comment markers inside strings.
    depth = 0
    datasource = postgres = False
    before_previous = previous = ""
    for line in text.splitlines():
        for match in PRISMA_TOKEN.finditer(line):
            token = match[0]
            if token.startswith("//"):
                break
            if token == "{":
                if depth == 0:
                    datasource = before_previous == "datasource" and previous.isidentifier()
                depth += 1
            elif token == "}" and depth:
                depth -= 1
                if depth == 0:
                    if datasource and postgres:
                        return True
                    datasource = postgres = False
            elif (datasource and depth == 1 and token == '"postgresql"'
                  and previous == "=" and before_previous == "provider"):
                postgres = True
            before_previous, previous = previous, token
    return False


def scan_app(read, data, files):
    stacks = data["stacks"]
    node = {}
    for path in files:
        name = path.rpartition("/")[2]
        if python_manifest(name):
            stacks.add("python")
            data["manifests"].append(path)
            if name == "pyproject.toml":
                deps = read(path, pyproject_names, ())
            elif name.endswith(".txt"):
                deps = read(path, lambda text: set(requirement_names(text.splitlines())), ())
            else:
                deps = ()
            stacks.update(PYTHON_STACKS[dep] for dep in deps if dep in PYTHON_STACKS)
        elif name == "package.json":
            stacks.add("node")
            data["manifests"].append(path)
            node = read(path, node_dependencies, {})
            for dependency in node:
                stacks.update(NODE_STACKS.get(dependency, ()))
        elif name == "package-lock.json":
            data["manifests"].append(path)
        elif name.endswith(".prisma"):
            data["manifests"].append(path)
            stacks.add("prisma")
            if read(path, prisma_postgres, False):
                stacks.add("postgres")
    return node.get("next")


def existing_hints(entries, candidates):
    # If any non-root ancestor exists, its top-level directory also exists.
    directories = {path.partition("/")[0] for path in entries if "/" in path}
    hints = {}
    for hint in candidates:
        path = "/".join(part for part in hint.split("/") if part not in {"", "."}) or "."
        if path in entries or path.partition("/")[0] in directories:
            hints[hint] = path
            if len(hints) == MAX_HINTS:
                break
    return hints


def detect(base, candidates, stack_order, *, cache=None):
    candidates = list(candidates)
    encoded = json.dumps(candidates, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest()
    if (cache is not None and cache.get("base") == base and "candidates" not in cache
            and cache.get("candidates_sha256") == digest):
        return cache
    tree = Tree(base)
    hints = existing_hints(tree.entries, candidates) if candidates else {}
    with subprocess.Popen(git_command("cat-file", "--batch"), cwd=FACTORY.parent,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as batch:
        result = scan_tree(tree, partial(parse_blob, tree, batch), hints, stack_order)
    return dict(base=base, candidates_sha256=digest, hints=list(hints), **result)


def scan_tree(tree, read, hints, stack_order):
    apps = {}
    for path in tree.entries:
        directory, _, name = path.rpartition("/")
        if name == "package.json" or python_manifest(name):
            app = directory or "."
            apps.setdefault(app, dict(path=app, stacks=set(), manifests=[], near=False,
                                      nextjs_major=None, async_lifespan=False))

    memo = {".": None}
    memo.update((app, app) for app in apps)
    for path in hints.values():
        # A path may name the app itself or a new file under that app.
        app = enclosing_app(path, memo)
        if app is not None:
            apps[app]["near"] = True

    by_app = defaultdict(list)
    for path in sorted(tree.entries):
        app = enclosing_app(path.rpartition("/")[0] or ".", memo)
        if app is not None:
            by_app[app].append(path)

    locks = {}

    def read_lock(directory):
        if directory not in locks:
            path = "package-lock.json" if directory == "." else f"{directory}/package-lock.json"
            lock = read(path, json_object, {}) if path in tree.entries else {}
            packages = object_or_empty(lock.get("packages"))
            locks[directory] = packages, installed_next(packages, LOCK_NEXT)
        return locks[directory]

    sorted_apps = sorted(apps.items())
    for app, data in sorted_apps:
        version = scan_app(read, data, by_app[app])
        if "nextjs" in data["stacks"]:
            data["nextjs_major"] = next_version(app, version, read_lock)
        data["stacks"] = [stack for stack in stack_order if stack in data["stacks"]]

    # Use the remaining read budget for source facts after manifest detection.
    for app, data in sorted_apps:
        if "python" in data["stacks"]:
            files = [path for path in by_app[app] if path.endswith(".py")]
            if len(files) > MAX_PYTHON_FILES:
                tree.truncated = True
            data["async_lifespan"] = any(read(path, has_async_lifespan, False)
                                         for path in files[:MAX_PYTHON_FILES])

    near = [data for _, data in sorted_apps if data["near"]]
    ordered = near + [data for _, data in sorted_apps if not data["near"]]
    considered = near or ordered
    majors = {app["nextjs_major"] for app in considered if "nextjs" in app["stacks"]}
    stacks = {stack for app in ordered for stack in app["stacks"]}
    facts = dict(nextjs_major=next(iter(majors)) if len(majors) == 1 else None,
                 async_lifespan=any(app["async_lifespan"] for app in considered))
    return dict(truncated=tree.truncated, apps=ordered,
                stacks=[stack for stack in stack_order if stack in stacks], facts=facts)


def suggestion(detected):
    heading = f"Detected stacks at base {detected['base'][:7]}"
    apps = detected["apps"]
    if apps:
        lines = [heading + " (a suggestion: confirm them, add a stack the change introduces, "
                 "or drop one it does not touch):"]
    else:
        lines = [heading + ": none"]
    for app in apps:
        near = " (near)" if app["near"] else ""
        line = f"- {app['path']}{near}: " + ", ".join(app["stacks"])
        if "nextjs" in app["stacks"]:
            major = app["nextjs_major"]
            line += "; Next.js " + (str(major) if major is not None else "version unknown")
        if app["async_lifespan"]:
            line += "; async lifespan"
        lines.append(line + "; manifests: " + ", ".join(app["manifests"]))
    if len({tuple(app["stacks"]) for app in apps}) > 1:
        lines.append("Conflict: these apps use different stacks; record the stacks of the app(s) this change touches.")
    if detected["truncated"]:
        lines.append("Detection stopped early: the repository exceeds the scan limits.")
    return "\n".join(lines)
