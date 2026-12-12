"""Companion discovery and task calls shared by the factory's Codex lanes."""

import base64
import hashlib
import json
import math
import os
import re
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack, suppress
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _state import Refused, json_load, open_factory
sys.path.pop(0)

REPO = Path(__file__).resolve().parents[2]
LOGIN = ("mkdir -p ~/.factory-codex-home && chmod 700 ~/.factory-codex-home && "
         "CODEX_HOME=~/.factory-codex-home codex login")
PLUGIN_KEY = "codex@openai-codex"
PLUGINS = Path.home() / ".claude" / "plugins"
HOOK_TIMEOUT = 10
TAG_ENV = "FACTORY_CODEX_ATTEMPT"
ATTEMPT_KEY = re.compile(r"r[0-9]+/[a-z0-9-]+/[0-9]+")
ATTEMPT_TAG = re.compile(r"[0-9a-f]{32}")
BROKER_ENV = ("CODEX_COMPANION_APP_SERVER_ENDPOINT", "CODEX_COMPANION_APP_SERVER_PID_FILE",
              "CODEX_COMPANION_APP_SERVER_LOG_FILE", "CODEX_COMPANION_SESSION_ID")
ENV_ALLOW = (
    # Identity and shell
    "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "TERM", "TZ",
    # Locale
    "LANG", "LC_ALL", "LC_CTYPE", "LC_COLLATE", "LC_MESSAGES", "LC_MONETARY", "LC_NUMERIC", "LC_TIME",
    "__CF_USER_TEXT_ENCODING",
    # Base directories
    "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR",
    # Network trust
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "NODE_USE_SYSTEM_CA", "CODEX_CA_CERTIFICATE",
)
PROJECT_TRUST = re.compile(r'\n\[projects\."(/[^"\\\x00-\x1f\x7f-\x9f]*)"\]\n'
                           r'trust_level = "(?:trusted|untrusted)"\n')


# ---- redaction, ported from paperclipai/paperclip@009c2dd7 command-redaction.ts (MIT) ----------------------

REDACTED = "***REDACTED***"
# Paperclip's SECRET_NAME_WORDS plus `access[-_]?key` (an extension, so AWS_SECRET_ACCESS_KEY is a secret name).
SECRET_WORDS = (r"(?:api[-_]?key|access[-_]?key|(?:access[-_]?|auth[-_]?)?token|authorization(?:[-_]?code)?|bearer|secrets?"
                r"|passwd|passwords?|credentials?|jwt|private[-_]?key|cookie|connectionstring)"
                r"(?:[-_]?(?:value|header|prod(?:uction)?|dev(?:elopment)?|test|staging|primary|secondary))*")
SECRET_NAME = r"[A-Za-z0-9_-]*" + SECRET_WORDS
HINTS = re.compile(r"api|key|token|auth|bearer|secret|pass|credential|jwt|private|cookie|connectionstring"
                   r"|sk[-_]|rk_|gh|github|xox|akia|asia|aiza|glpat|eyj|\.|://|-----begin", re.I)
PEM = re.compile(r"(-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----)[\s\S]*?(-----END [A-Z0-9 ]{0,40}PRIVATE KEY-----|\Z)")
URL_USER = re.compile(r"(://[^\s/:@]*:)[^\s/@]+(?=@)")
QUOTED = r"([\"'])(?:(?<=\")[^\"\r\n]*|(?<=')[^'\r\n]*)\2"  # spaces and the other quote included
QUERY = re.compile(r"([?&]" + SECRET_NAME + r"=)(?:" + QUOTED + r"|[^\s&#\"'`]+)", re.I)
OPTION = re.compile(r"(\B-{1,2}(?:[A-Za-z0-9_]|-(?!-))*" + SECRET_WORDS + r"(?:\s+|=))(?:" + QUOTED + r"|[^\s\"'`]+)",
                    re.I)
SCHEME = r"(?:bearer|basic|token|digest)"  # an auth scheme word, kept
# A header's value runs to the end of the line, or to the quote that opened the `-H '...'` around it.
HEADER = re.compile(r"((?<![A-Za-z0-9_-])([\"']?)(?:(?:set-)?cookie|(?:proxy-)?authorization|(?:x-)?api-key"
                    r"|x-factory-token)[ \t]*:[ \t]*(?:" + SCHEME + r"[ \t]+)?)([^\r\n]+)", re.I)
# A name, `=` or `:`, an optional auth scheme, then a value: escaped-quoted (closed, else to the line end),
# quoted (closed, else to the line end; the other quote may be inside) or bare.
ASSIGN = re.compile(r"((?<![A-Za-z0-9_?&-])" + SECRET_NAME + r"\s*[:=]\s*(?:" + SCHEME + r"\s+)?)"
                    r"(?:(\\[\"'])(?:[\s\S]*?(\2)|[^\r\n]*)|([\"'])(?:(?<=\")[^\"\r\n]*|(?<=')[^'\r\n]*)(\4)?"
                    r"|[^\s\"'`]+)", re.I)
LINE_END = re.compile(r"[\r\n]")
TOKEN = re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b|\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"
                   r"|\b(?:gh[pousr]|github_pat)_[A-Za-z0-9_]{16,}\b|\bxox[baprs]-[A-Za-z0-9-]{10,}\b"
                   r"|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{20,}\b|\bglpat-[A-Za-z0-9_-]{16,}\b")
JWT = re.compile(r"(?<![A-Za-z0-9_-])(-*)([A-Za-z0-9_][A-Za-z0-9_-]{7,}(?:\.[A-Za-z0-9_-]{8,}){2}"
                 r"(?:\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})?)")
# A JSON key at any escaping level: `"k":"`, `\"k\":\"`, `\\\"k\\\":\\\"`.
JSON_KEY = re.compile(r"(?<!\\)(\\*)\"" + SECRET_NAME + r"\1\"\s*:\s*\1\"", re.I)


def scrub(text):
    """Replace secret values with ***REDACTED***, keeping the key or header name. Idempotent; never raises.

    The exact command shown in a permission prompt is never scrubbed, and it stays out of saved logs.
    """
    if not isinstance(text, str):
        try:
            text = str(text)
        except Exception:
            return REDACTED
    if not HINTS.search(text):
        return text
    if "-----BEGIN" in text:
        text = PEM.sub(lambda m: m[1] + "\n" + REDACTED + ("\n" + m[2] if m[2] else ""), text)
    text = HEADER.sub(header, text)
    if "://" in text:
        text = URL_USER.sub(lambda m: m[1] + REDACTED, text)
    if "?" in text or "&" in text:
        text = QUERY.sub(quoted, text)
    if "-" in text:
        text = OPTION.sub(quoted, text)
    text = ASSIGN.sub(lambda m: m[1] + (m[2] or m[4] or "") + REDACTED + (m[3] or m[5] or ""), text)
    text = TOKEN.sub(REDACTED, text)
    if "." in text:
        text = JWT.sub(lambda m: m[1] + REDACTED if looks_like_jwt(m[2]) else m[0], text)
    if '"' in text:
        text = json_values(text)
    return text


def header(m):
    cut = m[3].find(m[2]) if m[2] else -1
    return m[1] + REDACTED + (m[3][cut:] if cut >= 0 else "")


def quoted(m):
    return m[1] + (m[2] or "") + REDACTED + (m[2] or "")


def tail(text, limit=800):
    """The scrubbed end of a stream. The whole stream is scrubbed first, so a cut can't leave part of a secret."""
    return scrub(text).strip()[-limit:]


def looks_like_jwt(token):
    head = token.split(".")[0]
    if head.startswith("eyJ"):
        return True
    try:
        header = json.loads(base64.urlsafe_b64decode(head + "=" * (-len(head) % 4)))
    except (ValueError, RecursionError):
        return False
    return isinstance(header, dict) and isinstance(header.get("alg"), str)


def json_values(text):
    """Redact the string value of each secret-named JSON key, at any escaping level."""
    parts, pos = [], 0
    while True:
        m = JSON_KEY.search(text, pos)
        if not m:
            break
        parts += [text[pos:m.end()], REDACTED]
        pos = json_close(text, m.end(), len(m[1]))
    return "".join(parts) + text[pos:]


def json_close(text, start, level):
    """Where the closing quote (with its `level` backslashes) of a string opened at `start` begins.

    At escaping level k (k backslashes before each structural quote), a quote closes the string when the
    run of backslashes before it has length k modulo 2 * (k + 1). A JSON string never holds a raw line
    break, so an unclosed value (a cut stream) ends at the end of its line.
    """
    pos = start
    while True:
        quote = text.find('"', pos)
        end = len(text) if quote < 0 else quote
        line_end = LINE_END.search(text, pos, end)
        if line_end:
            return line_end.start()
        if quote < 0:
            return end
        run = quote
        while run > start and text[run - 1] == "\\":
            run -= 1
        if (quote - run) % (2 * (level + 1)) == level:
            return quote - level
        pos = quote + 1


class Exit(Exception):
    def __init__(self, msg, code):
        super().__init__(msg)
        self.code = code


class Timeout(Exit):
    def __init__(self, timeout):
        super().__init__(f"Codex timed out after {timeout}s", 2)


def version_key(name):
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"[.\-+]", name)]


def companion():
    """The enabled plugin's companion script; the newest cached one as a fallback."""
    try:
        entries = json.loads((PLUGINS / "installed_plugins.json").read_text())
        entries = entries.get("plugins", entries).get(PLUGIN_KEY) or []
        for e in entries:
            script = Path(e["installPath"]) / "scripts" / "codex-companion.mjs"
            if script.exists():
                return script
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass
    scripts = sorted((PLUGINS / "cache" / "openai-codex" / "codex").glob("*/scripts/codex-companion.mjs"),
                     key=lambda p: version_key(p.parts[-3]))
    if not scripts:
        raise Exit("the Codex plugin isn't installed. In Claude Code run "
                   "`/plugin marketplace add openai/codex-plugin-cc`, `/plugin install codex@openai-codex`, "
                   "then `/codex:setup`.", 2)
    return scripts[-1]


def home_settings():
    try:
        settings = json_load((REPO / "factory" / "config.json").read_text())["codex_home"]
        features = settings["disabled_features"]
        timeout = settings["inventory_timeout_s"]
        if (isinstance(features, list) and features
                and all(isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]+", key) for key in features)
                and len(features) == len(set(features))
                and type(timeout) in (int, float) and math.isfinite(timeout) and timeout > 0):
            return settings
    except (OSError, ValueError, OverflowError, RecursionError, KeyError, TypeError):
        pass
    raise Exit("missing or invalid codex_home settings in factory/config.json", 2)


def managed_config():
    return ("# Managed by the factory.\n[features]\n"
            + "".join(f"{key} = false\n" for key in home_settings()["disabled_features"]))


def valid_managed_config(text, expected):
    if not text.startswith(expected):
        return False
    projects, offset = set(), len(expected)
    while offset < len(text):
        block = PROJECT_TRUST.match(text, offset)
        if block is None or block[1] in projects:
            return False
        projects.add(block[1])
        offset = block.end()
    return True


def check_managed_config(folder):
    expected = managed_config()
    name = "config.toml"
    try:
        if folder.mode(name) is None:
            temporary = f".config-{uuid.uuid4().hex}"
            with folder.open_file(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, "w") as file:
                try:
                    os.fchmod(file.fileno(), 0o600)
                    file.write(expected)
                    file.flush()
                    os.fsync(file.fileno())
                    with suppress(FileExistsError):
                        os.link(temporary, name, src_dir_fd=folder.fd, dst_dir_fd=folder.fd,
                                follow_symlinks=False)
                finally:
                    os.unlink(temporary, dir_fd=folder.fd)
        if stat.S_ISREG(folder.mode(name) or 0) and valid_managed_config(folder.read(name), expected):
            return
    except (Refused, UnicodeError):
        pass
    except OSError as exc:
        raise Exit(f"could not read or install factory Codex home config.toml: {scrub(exc)}", 2) from None
    raise Exit(f"factory Codex home configuration drift. Expected config.toml:\n{expected}", 2)


def codex_home(*, launch=True, cwd=None):
    home = Path.home() / ".factory-codex-home"
    try:
        entry = home.lstat()
        if not stat.S_ISDIR(entry.st_mode) or entry.st_uid != os.getuid():
            raise Exit(f"{home} must be a real directory owned by the current user. Set it up with `{LOGIN}`.", 2)
        if entry.st_mode & 0o077:
            raise Exit(f"factory Codex home permissions are too open. Run `chmod 700 {home}`.", 2)
        resolved = home.resolve()
        if resolved == (Path.home() / ".codex").resolve():
            raise Exit("factory Codex home aliases the owner's Codex home. Use separate directories.", 2)
        if resolved.is_relative_to(REPO) or (cwd is not None and resolved.is_relative_to(Path(cwd).resolve())):
            raise Exit("factory Codex home must be outside the repository and launch directory.", 2)
        if launch:
            with open_factory(resolved) as folder:
                if not os.path.samestat(entry, os.fstat(folder.fd)):
                    raise Exit("factory Codex home changed during validation. Check the directory and retry.", 2)
                try:
                    auth = os.stat("auth.json", dir_fd=folder.fd, follow_symlinks=False)
                    if not stat.S_ISREG(auth.st_mode) or auth.st_size == 0:
                        raise FileNotFoundError
                except FileNotFoundError:
                    raise Exit(f"factory Codex home needs a non-empty regular auth.json. Run `{LOGIN}`.", 2) from None
                check_managed_config(folder)
        return resolved
    except FileNotFoundError:
        raise Exit(f"factory Codex home is missing. Run `{LOGIN}`.", 2) from None
    except (OSError, RuntimeError):
        raise Exit(f"could not validate the factory Codex home. Check {home} and retry.", 2) from None


def tool_env(node=True, *, launch=True, cwd=None):
    """Build the shared Codex environment with an extended PATH and the pinned home."""
    extra = ["/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".local" / "bin")]
    path = os.pathsep.join([os.environ.get("PATH", "")] + extra)
    node_path = shutil.which("node", path=path) if node else None
    if node and node_path is None:
        raise Exit("node isn't installed (the Codex plugin needs Node.js 18.18+): `brew install node`", 2)
    if not shutil.which("codex", path=path):
        raise Exit(f"the Codex CLI isn't installed: `npm install -g @openai/codex`, then `{LOGIN}`", 2)
    env = {name: os.environ[name] for name in ENV_ALLOW if name in os.environ}
    env["PATH"] = path
    if node_path is not None:
        try:
            result = subprocess.run([os.path.abspath(node_path), "--version"], env=env, cwd=cwd,
                                    stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=True)
        except (OSError, subprocess.SubprocessError):
            raise Exit("could not determine the Node.js version (requires >= 18.18.0)", 2) from None
        match = re.fullmatch(rb"v?(\d+)\.(\d+)\.(\d+)", result.stdout.strip())
        if not match:
            raise Exit("unrecognized Node.js version (requires >= 18.18.0)", 2)
        if tuple(map(int, match.groups())) < (18, 18, 0):
            version = result.stdout.strip().decode("ascii")
            raise Exit(f"found Node.js {version}, requires >= 18.18.0", 2)
    env["CODEX_HOME"] = str(codex_home(launch=launch, cwd=cwd))
    return env


def inventory(cwd, env, extra_args=(), *, deadline):
    """Verify the app-server's effective configuration before starting a worker."""
    settings = home_settings()
    end = min(deadline, time.monotonic() + settings["inventory_timeout_s"])
    method = "initialize"
    try:
        if end <= time.monotonic():
            raise ValueError("deadline has passed")
        with subprocess.Popen(["codex", "app-server", *extra_args], cwd=cwd, env=env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True) as proc:
            try:
                rpc = InventoryRPC(proc, end)
                initialized = rpc.request(method, {"clientInfo": {"name": "factory-inventory", "version": "1"}})
                inventory_field(initialized, "userAgent", str)
                rpc.send({"method": "initialized"})
                method = "config/read"
                config = inventory_field(rpc.request(method, {"cwd": str(cwd)}), "config", dict)
                servers = inventory_field(config, "mcp_servers", dict, default={})
                if servers:
                    raise ValueError(f"configured MCP servers: {list(servers)}")
                if config.get("cli_auth_credentials_store") != "file":
                    raise ValueError("cli_auth_credentials_store must be file")
                features = inventory_field(config, "features", dict, default={})
                enabled = [key for key in settings["disabled_features"] if features.get(key, False) is not False]
                if enabled:
                    raise ValueError(f"features must be disabled: {enabled}")

                method = "mcpServerStatus/list"
                params, cursors = {}, set()
                while True:
                    result = rpc.request(method, params)
                    servers = inventory_field(result, "data", list)
                    if servers:
                        names = [inventory_field(server, "name", str) for server in servers if isinstance(server, dict)]
                        raise ValueError(f"MCP servers appeared: {names}")
                    cursor = result["nextCursor"]
                    if cursor is None:
                        break
                    if not isinstance(cursor, str) or not cursor or cursor in cursors:
                        raise ValueError("invalid MCP pagination cursor")
                    cursors.add(cursor)
                    params = {"cursor": cursor}

                params = {"cwds": [str(cwd)]}
                method = "plugin/list"
                result = rpc.request(method, params)
                for key in ("marketplaces", "marketplaceLoadErrors", "featuredPluginIds", "plugins", "errors"):
                    default = None if key == "marketplaces" else []
                    if inventory_field(result, key, list, default=default):
                        raise ValueError(f"unexpected {key} in plugin inventory")

                method = "skills/list"
                system = (Path(env["CODEX_HOME"]) / "skills" / ".system").resolve()
                reports = inventory_field(rpc.request(method, params), "data", list)
                if len(reports) != 1 or not isinstance(reports[0], dict) or reports[0].get("cwd") != str(cwd):
                    raise ValueError("expected one skill inventory for the launch directory")
                if inventory_field(reports[0], "errors", list):
                    raise ValueError("could not load skills")
                for skill in inventory_field(reports[0], "skills", list):
                    if not isinstance(skill, dict) or type(skill.get("enabled")) is not bool:
                        raise ValueError("malformed skill")
                    plugin_id = skill.get("pluginId")
                    if plugin_id is not None and not isinstance(plugin_id, str):
                        raise ValueError("malformed pluginId")
                    if skill["enabled"]:
                        path = Path(inventory_field(skill, "path", str))
                        if (skill.get("scope") != "system" or plugin_id is not None
                                or not path.is_absolute() or system not in path.resolve().parents):
                            raise ValueError(f"unexpected skill {str(path)!r}")
            finally:
                signal_group(proc.pid, signal.SIGKILL)
                proc.wait()
    except (KeyError, RecursionError):
        raise Exit(f"Codex inventory refused at {method}: malformed response", 2) from None
    except (OSError, RuntimeError, ValueError) as exc:
        raise Exit(f"Codex inventory refused at {method}: {tail(exc)}", 2) from None


def inventory_field(result, key, kind, *, default=None):
    value = result.get(key, default)
    if not isinstance(value, kind):
        raise ValueError(f"malformed {key}")
    return value


class InventoryRPC:
    def __init__(self, proc, deadline):
        self.reader, self.writer = proc.stdout.fileno(), proc.stdin.fileno()
        self.deadline = deadline
        self.pending = bytearray()
        self.request_id = 0
        os.set_blocking(self.writer, False)

    def remaining(self):
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise ValueError("timed out")
        return left

    def send(self, message):
        data = (json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode()
        self.remaining()
        if os.write(self.writer, data) != len(data):
            raise ValueError("incomplete request")

    def receive(self):
        # Read the pipe directly so readiness and buffered bytes share the same deadline.
        while True:
            left = self.remaining()
            newline = self.pending.find(b"\n")
            if newline >= 0:
                line = self.pending[:newline]
                del self.pending[:newline + 1]
                try:
                    message = json_load(line)
                except ValueError:
                    raise ValueError("malformed JSON-RPC message") from None
                if not isinstance(message, dict) or message.get("jsonrpc", "2.0") != "2.0":
                    raise ValueError("malformed JSON-RPC message")
                return message
            if len(self.pending) >= 4 * 1024 * 1024:
                raise ValueError("oversized JSON-RPC message")
            if not select.select([self.reader], [], [], left)[0]:
                raise ValueError("timed out")
            chunk = os.read(self.reader, 65536)
            if not chunk:
                raise ValueError("app-server closed the stream")
            self.pending.extend(chunk)

    def request(self, method, params):
        self.request_id += 1
        self.send({"id": self.request_id, "method": method, "params": params})
        while True:
            message = self.receive()
            if ("id" not in message and isinstance(message.get("method"), str)
                    and "result" not in message and "error" not in message):
                continue
            if type(message.get("id")) is not int or message["id"] != self.request_id or "method" in message:
                raise ValueError("unexpected JSON-RPC response")
            if "error" in message:
                raise ValueError(f"app-server error: {json.dumps(message['error'])}")
            return inventory_field(message, "result", dict)


def launch_env(cwd, *, node=True, deadline=None, extra_args=(), tag=None):
    env = tool_env(node=node, cwd=cwd)
    if tag is not None:
        env[TAG_ENV] = tag
    inventory(Path(cwd).resolve(), env, extra_args=extra_args,
              deadline=float("inf") if deadline is None else deadline)
    return env


def private_directory(path, *, exist_ok=True):
    path.mkdir(mode=0o700, parents=True, exist_ok=exist_ok)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)
    return path


def private_folder():
    """A new 0700 folder for one call, outside the temp dir. The caller deletes it."""
    cache = private_directory(Path.home() / ".cache" / "factory-codex")
    return tempfile.mkdtemp(prefix="factory-codex-", dir=cache.resolve())


def remove_attempt_dir(parent, name, directory):
    # Python 3.9's rmtree has no dir_fd argument. Keep the entire traversal
    # relative to open directories, including the final rmdir.
    for child in directory.names():
        try:
            entry = os.stat(child, dir_fd=directory.fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(entry.st_mode):
            with directory.open_dir(child) as nested:
                if not os.path.samestat(entry, os.fstat(nested.fd)):
                    raise ValueError("Codex attempt data directory changed during cleanup")
                remove_attempt_dir(directory, child, nested)
        else:
            with suppress(FileNotFoundError):
                os.unlink(child, dir_fd=directory.fd)
    with suppress(FileNotFoundError):
        current = os.stat(name, dir_fd=parent.fd, follow_symlinks=False)
        if not os.path.samestat(current, os.fstat(directory.fd)):
            raise ValueError("Codex attempt data directory changed during cleanup")
        os.rmdir(name, dir_fd=parent.fd)


def attempt_data(job_id, key, tag, *, create=False, recorded=None, delete=False):
    from _state import JOB_ID, open_factory

    if not (isinstance(key, str) and ATTEMPT_KEY.fullmatch(key)
            and isinstance(tag, str) and ATTEMPT_TAG.fullmatch(tag)):
        raise ValueError("invalid Codex attempt key or tag")
    if not JOB_ID.fullmatch(job_id):
        raise ValueError("invalid Codex attempt job")
    cache = Path.home() / ".cache" / "factory-codex"
    name = f"{key.replace('/', '-')}-{tag[:8]}"
    # Keep the lexical HOME path for existing journals and the companion.
    data = str(cache / "attempts" / job_id / name)
    if recorded is not None and recorded != data:
        raise ValueError("invalid Codex attempt data path")
    try:
        cache = cache.resolve()
    except RuntimeError as exc:  # symlink loop on Python 3.9
        raise ValueError("invalid Codex attempt data root") from exc
    if create:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ExitStack() as stack:
        try:
            root = stack.enter_context(open_factory(cache))
            attempts = stack.enter_context(root.open_dir("attempts", create=create))
            parent = stack.enter_context(attempts.open_dir(job_id, create=create))
            if create:
                os.mkdir(name, mode=0o700, dir_fd=parent.fd)
            leaf = stack.enter_context(parent.open_dir(name))
        except FileNotFoundError:
            if create:
                raise
            return data
        if create:
            for directory in (root, attempts, parent, leaf):
                os.fchmod(directory.fd, 0o700)
        if delete:
            remove_attempt_dir(parent, name, leaf)
    return data


def companion_env(env, data, tag=None):
    env = {**env, "CLAUDE_PLUGIN_DATA": data}
    for name in (*BROKER_ENV, TAG_ENV):
        env.pop(name, None)
    if tag is not None:
        env[TAG_ENV] = tag
    return env


def session_end(script, cwd, env, *, keep_history=False):
    env = {**env, "CODEX_HOME": str(codex_home(launch=False, cwd=cwd))}
    hook = script.resolve().with_name("session-lifecycle-hook.mjs")
    if hook.is_file():
        event = {"cwd": str(cwd)}
        if keep_history:
            # SessionEnd deletes jobs for its session ID. Use an unused ID to close only the broker.
            event["session_id"] = uuid.uuid4().hex
        subprocess.run(["node", str(hook), "SessionEnd"],
                       cwd=cwd if Path(cwd).is_dir() else env["CLAUDE_PLUGIN_DATA"], env=env,
                       input=json.dumps(event), text=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=HOOK_TIMEOUT, check=True)


def run_companion(script, args, *, cwd, env=None, data=None, tag=None, on_child=None, on_poll=None, **options):
    """Give untracked callers temporary data. The job wrapper owns durable attempt data."""
    script, cwd = script.resolve(), Path(cwd).resolve()
    if args[0] == "task":
        env = launch_env(cwd, deadline=time.monotonic() + options["timeout"], tag=tag)
    temporary = data is None
    if temporary:
        try:
            data = private_folder()
        except OSError:
            raise Exit("could not create temporary Codex plugin data", 2) from None
    env = companion_env(env, data, tag)
    argv = ["node", str(script), *args]
    if not temporary:
        result = wait_companion(argv, cwd, env, on_child, on_poll, **options)
        # Read identities before the hook removes the broker record.
        if on_poll is None or on_poll(final=True):
            try:
                session_end(script, cwd, env)
            except Exit as exc:
                print(f"Codex cleanup skipped: {scrub(exc)}", file=sys.stderr)
            except (OSError, subprocess.SubprocessError):
                print("Codex cleanup failed (SessionEnd failed)", file=sys.stderr)
        return result

    try:
        return subprocess.run(argv, cwd=cwd, env=env, **options)
    finally:
        failures = []
        try:
            session_end(script, cwd, env)
        except Exit as exc:
            failures.append(f"SessionEnd skipped: {scrub(exc)}")
        except Exception:
            failures.append("SessionEnd failed")
        try:
            shutil.rmtree(data)
        except Exception:
            failures.append("could not delete temporary plugin data")
        if failures:
            with suppress(Exception):
                print(f"Codex cleanup failed ({', '.join(failures)})", file=sys.stderr)


def wait_companion(argv, cwd, env, on_child, on_poll, *, input, stdin, timeout, **options):
    deadline = time.monotonic() + timeout
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=stdin if input is None else subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        if on_child:
            on_child(proc.pid)
        while True:
            try:
                left = max(0, deadline - time.monotonic())
                stdout, stderr = proc.communicate(input, timeout=min(0.5, left))
                return subprocess.CompletedProcess(argv, proc.returncode, stdout, stderr)
            except subprocess.TimeoutExpired:
                if left <= 0.5:
                    raise
                input = None  # communicate keeps its original input across retries
                if on_poll:
                    on_poll()
    finally:
        # On interruption or timeout the job wrapper stops the session using its attempt record.
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream:
                stream.close()


def plugin_state_dir(data, cwd):
    root = str(Path(cwd).resolve())
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", Path(root).name).strip("-") or "workspace"
    key = hashlib.sha256(root.encode()).hexdigest()[:16]
    return Path(data) / "state" / f"{slug}-{key}"


def plugin_state(data, cwd):
    """The plugin's job and broker records for this workspace."""
    state_dir = plugin_state_dir(data, cwd)

    def read(name):
        try:
            value = json.loads((state_dir / name).read_text())
        except FileNotFoundError:
            return {}
        if not isinstance(value, dict):
            raise ValueError("invalid Codex plugin state")
        return value

    # A killed companion can leave a partial state.json. Cancel is best effort.
    jobs = []
    with suppress(ValueError):
        entries = read("state.json").get("jobs", [])
        if isinstance(entries, list):
            jobs = [job for job in entries if isinstance(job, dict)]
    pid = read("broker.json").get("pid")
    if pid is not None and (type(pid) is not int or pid < 2):
        raise ValueError("invalid Codex broker pid")
    return jobs, pid


def task(model, effort, cwd, *, prompt=None, prompt_file=None, write=False, timeout,
         data=None, tag=None, on_child=None, on_poll=None):
    try:
        args = ["task", "--json", "--model", model, "--effort", effort, "--cwd", str(cwd)]
        if write:
            args.append("--write")
        if prompt_file is not None:
            args.extend(["--prompt-file", str(prompt_file)])
        res = run_companion(companion(), args, cwd=cwd, capture_output=True, text=True,
                            input=prompt, stdin=subprocess.DEVNULL if prompt is None else None,
                            timeout=timeout, data=data, tag=tag, on_child=on_child, on_poll=on_poll)
    except FileNotFoundError:
        raise Exit("node isn't installed (the Codex plugin needs Node.js 18.18+)", 2)
    except subprocess.TimeoutExpired:
        raise Timeout(timeout)

    try:
        payload = json.loads(res.stdout)
    except json.JSONDecodeError:
        raise Exit(f"Codex failed (exit {res.returncode}): {tail(res.stderr or res.stdout)}", 2)
    if not isinstance(payload, dict):
        raise Exit("Codex returned malformed output (not a JSON object)", 2)
    reply = payload.get("rawOutput")
    status = payload.get("status")
    if status != 0 or not isinstance(reply, str) or not reply.strip():
        shown = status if type(status) is int else "invalid"
        raise Exit(f"Codex returned no answer (status {shown}): {tail(res.stderr or '')}", 2)
    return payload


def disabled_feature_overrides():
    return [f"features.{key}=false" for key in home_settings()["disabled_features"]]


def red_team_config(effort, out, features, read_roots):
    """The `-c` overrides for restricted home reads, output writes and loopback.

    Measured with codex-cli 0.172.0. Without network_proxy the same profile allows the whole internet.
    Keys split at every dot, quoted or not, so paths go in inline tables.
    """
    name = "factory-red-team"
    rules = [("/", "read"), (Path.home().resolve(), "none")]
    rules.extend((root, "read") for root in read_roots)
    rules.append((out, "write"))
    filesystem = ",".join(f'{json.dumps(str(path), ensure_ascii=False)}="{mode}"' for path, mode in rules)
    return [*features, "features.network_proxy=true",
            f'default_permissions="{name}"',
            f"permissions.{name}.filesystem={{{filesystem}}}",
            f"permissions.{name}.network={{enabled=true,allow_local_binding=true}}",
            'approval_policy="never"',
            f"model_reasoning_effort={json.dumps(effort)}",
            'web_search="disabled"']


def kill_codex(proc):
    """SIGKILL Codex's process group and, while Codex runs, the groups of all its descendants.

    Codex gives each shell command its own group. Every group is stopped before the next listing, so the tree can't
    grow or lose its parent links. Residual: a child that double-forked into a new session earlier is not found.
    """
    groups = {proc.pid}
    try:
        if proc.poll() is None:
            signal_group(proc.pid, signal.SIGSTOP)
            for _ in range(20):
                res = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid="], stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True, timeout=2, check=True)
                rows = [tuple(map(int, line.split())) for line in res.stdout.splitlines()]
                family, size = {proc.pid}, 0
                while len(family) > size:
                    size = len(family)
                    family |= {pid for pid, ppid, _ in rows if ppid in family}
                new = {pgid for pid, _, pgid in rows if pid in family} - groups - {os.getpgrp(), 0, 1}
                if not new:
                    break
                groups |= new
                for pgid in new:
                    signal_group(pgid, signal.SIGSTOP)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass  # ps failed: kill what is known.
    finally:
        for pgid in groups:
            signal_group(pgid, signal.SIGKILL)


def signal_group(pgid, sig):
    with suppress(OSError):
        os.killpg(pgid, sig)


def exec_red_team(model, effort, cwd, out, prompt, timeout, *, read_roots, tag=None, on_child=None):
    """One `codex exec` turn in the red team's sandbox. It never runs in another one.

    Exit code 3: refused, nothing launched. 2: Codex failed or timed out. The caller saves the reply.
    """
    cwd, folder = Path(cwd).resolve(), Path(out)
    if not cwd.is_dir():
        raise Exit(f"the worktree {cwd} is missing", 3)
    if folder.is_symlink() or not folder.is_dir():
        raise Exit(f"the output folder {folder} is missing or not a real folder", 3)
    out = folder.resolve()
    try:
        worktree, job_folder, common_dir, standards = [Path(root).resolve(strict=True) for root in read_roots]
    except (OSError, ValueError, RuntimeError):
        raise Exit("could not resolve the sandbox read folders", 3) from None
    read_roots = (worktree, job_folder, common_dir, standards)
    if (worktree != cwd or job_folder not in out.parents or len(set(read_roots)) != len(read_roots)
            or any(not root.is_dir() or root in (Path("/"), Path.home().resolve()) for root in read_roots)):
        raise Exit("invalid sandbox read folders", 3)
    if any(root == out or out in root.parents or root in out.parents
           for root in (worktree, common_dir, standards)):
        raise Exit("the output folder overlaps a sandbox read folder", 3)
    if timeout <= 0:
        raise Exit("the app's deadline has passed", 3)
    deadline = time.monotonic() + timeout
    try:
        # app-server rejects --ignore-user-config. Probe with the same feature overrides.
        features = disabled_feature_overrides()
        overrides = [arg for value in features for arg in ("-c", value)]
        env = launch_env(cwd, node=False, deadline=deadline, extra_args=overrides, tag=tag)
        data = Path(private_folder())
    except Exit as e:
        raise Exit(str(e), 3) from None
    except OSError:
        raise Exit("could not create a private folder for the Codex reply", 3) from None
    started = False
    try:
        # The CLI writes the -o file outside its sandbox, so it can't be in `out`, where the agent could plant a link.
        last = data / "reply"
        args = ["codex", "exec", "--json", "--strict-config", "--ignore-user-config", "--skip-git-repo-check",
                "-m", model, "-C", str(cwd), "-o", str(last)]
        for override in red_team_config(effort, out, features, read_roots):
            args += ["-c", override]
        (data / "prompt").write_text(prompt, encoding="utf-8")
        # Files, not pipes: a child that outlives Codex can't hold up the deadline.
        # Anonymous files: the raw streams, secrets and all, never get a name on disk.
        with open(data / "prompt", "rb") as stdin, tempfile.TemporaryFile(dir=data) as stdout, \
                tempfile.TemporaryFile(dir=data) as stderr:
            if time.monotonic() >= deadline:
                raise Exit("the app's deadline has passed", 3)
            try:
                proc = subprocess.Popen(args, cwd=cwd, env=env, stdin=stdin, stdout=stdout, stderr=stderr,
                                        start_new_session=True)
                started = True
            except OSError as e:
                raise Exit(f"could not start Codex: {scrub(e)}", 3) from None
            try:
                if on_child:
                    on_child(proc.pid)
                proc.wait(max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                raise Timeout(timeout) from None
            finally:
                if proc.poll() is None:
                    kill_codex(proc)
                    proc.wait()
            events, errors = (read_back(stream) for stream in (stdout, stderr))
        reply = last.read_text(encoding="utf-8", errors="replace") if last.is_file() else ""
        if proc.returncode or not reply.strip():
            # With --json the reason can be in either stream.
            detail = "\n".join(tail(text) for text in (errors, events) if text.strip())
            raise Exit(f"Codex returned no report (exit {proc.returncode}): {detail}", 2)
        return {"threadId": thread_id(events), "rawOutput": reply}
    except (OSError, ValueError) as e:
        raise Exit(f"unexpected error: {type(e).__name__}: {scrub(e)}", 2 if started else 3) from None
    finally:
        shutil.rmtree(data, ignore_errors=True)


def read_back(stream):
    stream.seek(0)
    return stream.read().decode("utf-8", errors="replace")


def thread_id(events):
    for line in events.splitlines():
        with suppress(ValueError, AttributeError):
            event = json.loads(line)
            if event.get("type") == "thread.started":
                return event.get("thread_id")
    return None


def process_output(args):
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            errors="surrogateescape", timeout=HOOK_TIMEOUT, check=True)
    if result.stderr or not result.stdout:
        raise ValueError("incomplete process listing")
    return result.stdout


def processes():
    """Live processes (including other users for group membership), with names only."""
    name_column = "ucomm" if sys.platform == "darwin" else "comm"
    output = process_output(["ps", "-A", "-ww", "-o", f"pid=,pgid=,uid=,stat=,{name_column}="])
    rows = {}
    for line in output.splitlines():
        pid, pgid, uid, state, command = line.split(None, 4)
        if not state.startswith("Z"):
            rows[int(pid)] = (int(pgid), int(uid), Path(command).name)
    if os.getpid() not in rows:
        raise ValueError("incomplete process listing")
    return rows


def process_identity(pid, *, include_zombie=False):
    if type(pid) is not int or pid < 2:
        return None
    if sys.platform.startswith("linux"):
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(errors="surrogateescape")
        except (FileNotFoundError, ProcessLookupError):
            return None
        fields = stat.rsplit(")", 1)[1].split()
        state, start = fields[0], fields[19]
    else:
        result = subprocess.run(["ps", "-p", str(pid), "-o", "stat=,lstart="],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                env={**os.environ, "LC_ALL": "C"}, timeout=HOOK_TIMEOUT)
        if result.returncode == 1 and not result.stdout.strip() and not result.stderr:
            return None  # ps found no such pid
        result.check_returncode()
        if result.stderr:
            raise ValueError("incomplete process identity")
        state, start = result.stdout.strip().split(None, 1)
        if len(start.split()) != 5:
            raise ValueError("incomplete process start time")
    if state.startswith("Z") and not include_zombie:
        return None
    return {"pid": pid, "start": start}


def matches_identity(identity):
    if not identity or not identity.get("start"):
        return False
    return process_identity(identity["pid"]) == {"pid": identity["pid"], "start": identity["start"]}


def same_user_proc():
    uid = str(os.getuid())
    with os.scandir("/proc") as entries:
        for entry in entries:
            if not entry.name.isdecimal():
                continue
            path = Path(entry.path)
            try:
                status = (path / "status").read_text(errors="surrogateescape")
            except (FileNotFoundError, ProcessLookupError):
                continue
            match = re.search(r"^Uid:[ \t]+(\d+)[ \t]+(\d+)", status, re.M)
            if not match:
                raise ValueError("incomplete process uid")
            if uid in match.groups():
                yield int(entry.name), path


def _retry_process_snapshot(snapshot, *args):
    """Retake all listings when a multi-command process snapshot is incomplete."""
    max_attempts = 5
    for attempt in range(1, max_attempts + 1):
        try:
            return snapshot(*args)
        except (ValueError, ProcessLookupError, subprocess.CalledProcessError):
            if attempt == max_attempts:
                raise
            time.sleep(0.1)


def tagged(tag):
    """Return (pid, pgid, command name) for the caller's processes with this tag."""
    if not ATTEMPT_TAG.fullmatch(tag):
        raise ValueError("invalid Codex attempt tag")
    value = f"{TAG_ENV}={tag}"
    if sys.platform.startswith("linux"):
        found = []
        for pid, path in same_user_proc():
            try:
                if value.encode() in (path / "environ").read_bytes().split(b"\0"):
                    found.append((pid, os.getpgid(pid), (path / "comm").read_text().strip()))
            except (FileNotFoundError, ProcessLookupError):
                continue
        return found

    return _retry_process_snapshot(_tagged_snapshot, value)


def _tagged_snapshot(value):
    before = processes()
    args = ["ps", "-A", "-ww", "-o", "pid=,pgid=,command="]

    def commands(argv):
        result = {}
        for line in process_output(argv).splitlines():
            pid, group, command = line.split(None, 2)
            result[int(pid)] = (int(group), command)
        return result

    plain = commands(args)
    extended = commands(args[:2] + ["-E"] + args[2:])
    result = []
    for pid, (pgid, uid, name) in before.items():
        if uid != os.getuid():
            continue
        pair = plain.get(pid)
        row = extended.get(pid)
        if pair and row and pair[0] == row[0] == pgid:
            if row[1] == pair[1]:
                continue
            if row[1].startswith(pair[1] + " "):
                if value in row[1][len(pair[1]):].split():
                    result.append((pid, pgid, name))
                continue
        if process_identity(pid):
            raise ValueError("incomplete process environment listing")
    return result


def working_folders():
    """Return the working folders visible for live processes of the caller's user."""
    if sys.platform.startswith("linux"):
        folders = {}
        for pid, path in same_user_proc():
            try:
                folders[pid] = os.readlink(path / "cwd")
            except (FileNotFoundError, ProcessLookupError):
                if process_identity(pid):
                    raise ValueError("missing process working folder") from None
        return folders

    return _retry_process_snapshot(_working_folders_snapshot)


def _working_folders_snapshot():
    rows = processes()
    output = process_output(["lsof", "-a", "-u", str(os.getuid()), "-d", "cwd", "-F0pn"])
    folders = {}
    pid = None
    for field in output.split("\0"):
        field = field.lstrip("\n")
        if field.startswith("p"):
            pid = int(field[1:])
        elif field.startswith("n") and pid is not None:
            folders[pid] = field[1:]
        elif field not in {"", "fcwd"}:
            raise ValueError("incomplete working folder listing")
    if os.getpid() not in folders or any(
            pid not in folders and uid == os.getuid() and process_identity(pid)
            for pid, (_, uid, _) in rows.items()):
        raise ValueError("incomplete working folder listing")
    return folders


def attempts(records):
    """Fold append-only rows into attempts, pairing historical starts and ends."""
    result, counts, pending = {}, {}, {}
    for row in records:
        key = row.get("key")
        if key is not None and not isinstance(key, str):
            raise ValueError("invalid Codex attempt key")
        if not key:
            lane_round = (row["lane"], row["round"])
            waiting = pending.setdefault(lane_round, [])
            if waiting and row["status"] != "running":
                key = waiting.pop(0)
            else:
                counts[lane_round] = counts.get(lane_round, 0) + 1
                key = f"legacy:r{row['round']}/{row['lane']}/{counts[lane_round]}"
                if row["status"] == "running":
                    waiting.append(key)
        result.setdefault(key, {}).update(row, key=key)
    return result


def unsettled(record):
    status = record["status"]
    if status == "stopped":
        evidence = record.get("evidence") or {}
        return not (evidence.get("owner_confirmed") is True or evidence.get("tagged") == 0)
    if record["key"].startswith("legacy:") and status == "failed":
        return not record.get("thread")
    return status not in {"done", "failed"}
