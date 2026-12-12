"""Filesystem operations shared by the plan and run stores."""

import fcntl
import json
import os
import re
import stat
import sys
import uuid
from contextlib import contextmanager

UUID4 = re.compile(r"[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}")


class Refused(Exception):
    """A missing record, corrupt state or refused operation."""


class BadInput(Exception):
    """Invalid command line or stdin."""


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def json_load(text):
    return json.loads(text, object_pairs_hook=unique_keys)


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def component(name):
    if not name or name in {".", ".."} or "/" in name:
        raise Refused(f"invalid path component {name!r}")
    return name


class Directory:
    """Operate relative to a verified directory, without following child symlinks."""

    def __init__(self, fd):
        self.fd = fd

    def names(self):
        return sorted(os.listdir(self.fd))

    def mode(self, name):
        try:
            return os.stat(component(name), dir_fd=self.fd, follow_symlinks=False).st_mode
        except FileNotFoundError:
            return None

    @contextmanager
    def open_dir(self, name, create=False):
        name = component(name)
        if create:
            try:
                os.mkdir(name, mode=0o700, dir_fd=self.fd)
            except FileExistsError:
                pass
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self.fd)
        try:
            yield Directory(fd)
        finally:
            os.close(fd)

    def open_file(self, name, flags, mode):
        fd = os.open(component(name), flags | os.O_NOFOLLOW | os.O_NONBLOCK,
                     0o600, dir_fd=self.fd)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise Refused(f"{name} is not a regular file")
            return os.fdopen(fd, mode, encoding="utf-8", newline="")
        except BaseException:
            os.close(fd)
            raise

    @contextmanager
    def lock(self):
        # The directory inode stays fixed while its manifest is replaced.
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(self.fd, fcntl.LOCK_UN)

    def read(self, name):
        with self.open_file(name, os.O_RDONLY, "r") as file:
            return file.read()

    def read_json(self, name):
        return json_load(self.read(name))

    def replace(self, source, target):
        os.replace(component(source), component(target),
                   src_dir_fd=self.fd, dst_dir_fd=self.fd)

    def write(self, name, value):
        mode = self.mode(name)
        if mode is not None and not stat.S_ISREG(mode):
            raise Refused(f"{name} is not a regular file")
        temporary = f".tmp-{uuid.uuid4().hex}"
        try:
            with self.open_file(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, "w") as file:
                file.write(value)
                file.flush()
                os.fsync(file.fileno())
            self.replace(temporary, name)
        finally:
            try:
                os.unlink(temporary, dir_fd=self.fd)
            except FileNotFoundError:
                pass

    def write_json(self, name, value):
        self.write(name, json.dumps(value, ensure_ascii=False, indent=2) + "\n")

    def create_record(self, filename, state):
        # Publish the record directory only once its manifest exists.
        temporary = f".new-{uuid.uuid4().hex}"
        os.mkdir(temporary, mode=0o700, dir_fd=self.fd)
        try:
            with self.open_dir(temporary) as folder:
                folder.write_json(filename, state)
            self.replace(temporary, state["id"])
        except Exception:
            with self.open_dir(temporary) as folder:
                if folder.mode(filename) is not None:
                    os.unlink(filename, dir_fd=folder.fd)
            os.rmdir(temporary, dir_fd=self.fd)
            raise


@contextmanager
def open_factory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield Directory(fd)
    finally:
        os.close(fd)


def check_connection(projects, key, root):
    if projects.mode(key) is None:
        return False
    try:
        entry = projects.read_json(key)
    except (OSError, ValueError, Refused, RecursionError) as error:
        raise Refused(f"cannot read connected-project record {key}") from error
    if not isinstance(entry, dict) or not all(
        isinstance(entry.get(field), str) for field in ("root", "connected")
    ):
        raise Refused(f"invalid connected-project record {key}")
    if entry["root"] != root:
        raise Refused(f"connected-project key collision for {key}")
    return True


def cli(name, main):
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main(sys.argv[1:])
    except BadInput as error:
        print(f"{name}: {error}", file=sys.stderr)
        sys.exit(2)
    except (Refused, OSError, ValueError) as error:
        print(f"{name}: {error}", file=sys.stderr)
        sys.exit(1)


JOB_ID = re.compile(r"[0-9]{3,}-[a-z0-9-]+")
REPOSITORY = re.compile(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+")


def markdown_fence(line, fence):
    """Return the open fence marker after reading a Markdown line."""
    marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)", line)
    if marker:
        chars, suffix = marker.groups()
        if fence is None:
            return chars
        if chars[0] == fence[0] and len(chars) >= len(fence) and not suffix.strip():
            return None
    return fence


def app_commands(text):
    commands = {"Dev server": None, "Seed data": None}
    sections = {}
    used = set()
    fence = None
    body = []
    for line in text.splitlines():
        marker = markdown_fence(line, fence)
        if fence is not None:
            if marker is not None:
                body.append(line)
            else:
                command = "\n".join(body).strip()
                for name in sections.keys() - used:
                    used.add(name)
                    if (any(row.strip() and not row.lstrip().startswith("#") for row in body)
                            and (name != "Dev server" or "<port>" in command)):
                        commands[name] = command
        elif marker is not None:
            body = []
        else:
            heading = re.match(r"^ {0,3}(#{1,6})[ \t]+(.*)$", line)
            if heading:
                level = len(heading[1])
                name = re.sub(r"[ \t]+#+[ \t]*$", "", heading[2]).strip()
                sections = {key: depth for key, depth in sections.items() if depth < level}
                if name in commands:
                    sections[name] = level
        fence = marker
    return commands


def access_job(job):
    intake = job.get("intake") or {}
    return "access" in (intake.get("surfaces") or ()) or "red_team" in (job.get("agents") or {})


def blocked_footer(body, token):
    """Return the offset and entries of an unfenced final blocker line."""
    lines = (body or "").splitlines(keepends=True)
    while lines and (not lines[-1].strip()
                     or re.fullmatch(r"\s*<!--(?:(?!-->).)*-->\s*", lines[-1].rstrip("\r\n"))):
        lines.pop()
    if not lines:
        return None, []
    line = lines[-1].rstrip("\r\n")
    match = re.fullmatch(rf"Blocked by: (none|{token}(?:, {token})*)", line)
    if not match:
        return None, []
    fence = None
    for earlier in lines[:-1]:
        fence = markdown_fence(earlier, fence)
    if fence is not None:
        return None, []
    entries = match[1]
    return (sum(map(len, lines[:-1])),
            [] if entries == "none" else entries.split(", "))


def agent_settings(repo, name):
    fields = {"model": None, "effort": None}
    try:
        lines = (repo / ".claude" / "agents" / f"{name}.md").read_text().splitlines()
    except FileNotFoundError:
        return fields
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return fields
    for line in lines[1:lines.index("---", 1)]:
        match = re.fullmatch(r"(model|effort):\s*(.*?)\s*", line)
        if match:
            fields[match[1]] = match[2].strip("'\"") or None
    return fields


def with_model_id(settings, aliases):
    model = settings["model"]
    return {**settings, "model_id": aliases.get(model, model)}
