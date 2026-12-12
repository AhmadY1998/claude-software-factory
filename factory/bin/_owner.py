"""Project ownership and connected-project claims.

The lock order is lane, job, creation, owner (runs directory), then claim.
Future writers of owner-policy.json must take the owner lock, as does merge
submission. Never acquire a job or creation lock in an owner section.
"""

import errno
import fcntl
import hashlib
import json
import os
import pwd
import re
import signal
import struct
import subprocess
import sys
import uuid
from collections import defaultdict, deque
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from _state import JOB_ID, UUID4, Refused, check_connection, json_load, json_text, open_factory

FACTORY = Path(__file__).resolve().parents[1]
BOOT_ID_PATH = Path("/proc/sys/kernel/random/boot_id")
DASHBOARD_CLAUDE = "FACTORY_DASHBOARD_IN_CLAUDE"
OWNER_KEYS = ("session", "kind", "pid", "pid_start", "pid_kind", "started", "generation")
POLICY = "owner-policy.json"
TAKE_SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
_locks = {}
_token = None


class TakenOver(Refused):
    """The run ownership changed after the command entered."""


class StepTimedOut(Refused):
    """A guarded step timed out and may have reached the remote."""


def factory_home():
    return Path(os.environ.get("FACTORY_HOME") or "~/.factory").expanduser()


def project_key(root):
    return hashlib.sha256(os.fsencode(root)).hexdigest()[:16]


def read_object(path):
    try:
        data = json_load(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def connected():
    root = FACTORY.parent.resolve()
    record = factory_home() / "projects" / (project_key(root) + ".json")
    return read_object(record).get("root") == str(root)


def registry_status():
    try:
        root = FACTORY.parent.resolve()
        key = project_key(root) + ".json"
        home = factory_home()
        if not home.is_absolute():
            return "invalid"
        with open_factory(home.resolve()) as directory, directory.open_dir("projects") as projects:
            return "valid" if check_connection(projects, key, str(root)) else "missing"
    except FileNotFoundError:
        return "missing"
    except (OSError, ValueError, Refused, RuntimeError):
        return "invalid"


def installed():
    with open_factory(FACTORY) as factory:
        return factory.mode("install.json") is not None


def merge_policy():
    try:
        with open_factory(FACTORY) as factory:
            record = factory.read_json(POLICY)
    except FileNotFoundError:
        return "missing", None
    except (Refused, OSError, ValueError, RecursionError):
        return "invalid", None
    value = record.get("merge_approval") if isinstance(record, dict) else None
    return ("valid", value) if isinstance(value, bool) else ("invalid", None)


def approval_required():
    try:
        has_install = installed()
    except OSError:
        return True
    if not has_install:
        return connected()
    return registry_status() != "valid" or merge_policy()[1] is not False


@contextmanager
def lock(factory=FACTORY, *, create=True):
    # Nested sections share the open runs directory and its flock.
    with ExitStack() as stack:
        if factory not in _locks:
            root = stack.enter_context(open_factory(factory))
            try:
                runs = stack.enter_context(root.open_dir("runs", create=create))
            except FileNotFoundError:
                if create:
                    raise
                # Standalone job commands have no run owner when the store is absent.
                yield None
                return
            stack.enter_context(runs.lock())
            _locks[factory] = [runs, 0]
        entry = _locks[factory]
        entry[1] += 1
        try:
            yield entry[0]
        finally:
            entry[1] -= 1
            if not entry[1]:
                del _locks[factory]


def unfinished(runs):
    states = {}
    for name in runs.names():
        if UUID4.fullmatch(name):
            with runs.open_dir(name) as folder:
                state = folder.read_json("run.json")
            if (not isinstance(state, dict) or state.get("id") != name
                    or state.get("status") not in ("active", "retro", "done")):
                raise Refused(f"invalid run.json for {name}")
            if state["status"] != "done":
                states[name] = state
    return states


def read_owner(runs):
    if runs.mode("owner.json") is None:
        return None
    owner = runs.read_json("owner.json")
    if (not isinstance(owner, dict) or not set(OWNER_KEYS) <= owner.keys()
            or not all(isinstance(owner[k], str) and owner[k]
                       for k in ("session", "pid_start", "started"))
            or owner["kind"] not in ("terminal", "hosted")
            or owner["pid_kind"] not in ("claude", "parent", "handoff")
            or type(owner["pid"]) is not int or owner["pid"] < 1
            or type(owner["generation"]) is not int or owner["generation"] < 1):
        raise Refused("invalid factory/runs/owner.json")
    return owner


def generation(owner):
    return owner["generation"] if owner else 0


def describe(owner):
    if owner:
        return (f"{owner['session']} ({owner.get('kind', 'unknown kind')}, pid {owner['pid']}, "
                f"generation {owner['generation']})")
    return "an unknown session (legacy run, generation 0)"


def require_session(owner):
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        msg = "no Claude Code session ID"
        if owner:
            msg += f"; this project's run belongs to {describe(owner)}"
        raise Refused(msg)
    return session


def _mac_process(pid):
    # PROC_PIDTBSDINFO supplies the kernel command name (ps ucomm), PPID and
    # microsecond start time in a single snapshot, independent of argv.
    import ctypes

    info = struct.Struct("=12I16s32s6I2Q")
    buf = ctypes.create_string_buffer(info.size)
    lib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    size = lib.proc_pidinfo(pid, 3, ctypes.c_uint64(0), buf, info.size)
    if size == 0 and ctypes.get_errno() == errno.ESRCH:
        return None
    if size != info.size:
        raise Refused(f"cannot verify process identity for pid {pid}")
    row = info.unpack(buf.raw)
    if row[1] == 5:  # SZOMB
        return None
    return row[4], f"{row[-2]}.{row[-1]:06}", os.fsdecode(row[12].split(b"\0", 1)[0])


def process(pid):
    if sys.platform == "darwin":
        return _mac_process(pid)
    try:
        raw = (Path("/proc") / str(pid) / "stat").read_bytes()
    except FileNotFoundError:
        return None
    name, sep, fields = raw.partition(b" (")[2].rpartition(b") ")
    fields = fields.split()
    if not sep or len(fields) < 20:
        raise Refused(f"cannot verify process identity for pid {pid}")
    if fields[0] in (b"Z", b"X"):
        return None
    return int(fields[1]), fields[19].decode("ascii"), os.fsdecode(name)


def process_path(pid):
    """Read the kernel's executable path for a process."""
    try:
        if sys.platform == "darwin":
            import ctypes

            buf = ctypes.create_string_buffer(4096)  # PROC_PIDPATHINFO_MAXSIZE
            lib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
            if lib.proc_pidpath(pid, buf, len(buf)) > 0:
                return os.fsdecode(buf.value)
            return None
        return os.readlink(f"/proc/{pid}/exe")
    except OSError:
        return None


def process_argv(pid):
    """Read argv without interpreting a shell-quoted process listing."""
    if sys.platform == "darwin":
        import ctypes

        mib = (ctypes.c_int * 3)(1, 49, pid)  # CTL_KERN, KERN_PROCARGS2
        buf = ctypes.create_string_buffer(os.sysconf("SC_ARG_MAX"))
        size = ctypes.c_size_t(len(buf))
        libc = ctypes.CDLL(None)
        if libc.sysctl(mib, len(mib), buf, ctypes.byref(size), None, 0) or size.value < 4:
            return []
        argc, = struct.unpack_from("=i", buf)
        # The executable path and alignment padding precede argv. Env follows it.
        args = buf.raw[4:size.value].partition(b"\0")[2].lstrip(b"\0").split(b"\0")
        return [os.fsdecode(arg) for arg in args[:argc]] if argc > 0 else []
    try:
        return [os.fsdecode(arg) for arg in
                (Path("/proc") / str(pid) / "cmdline").read_bytes().removesuffix(b"\0").split(b"\0")]
    except OSError:
        return []


def claude_node(pid):
    argv = process_argv(pid)
    scripts = argv[2:] if argv[1:2] == ["--"] else argv[1:]
    if not scripts or scripts[0].startswith("-"):
        return False
    script = Path(scripts[0])
    return script.name == "claude" or script.parts[-3:] == ("@anthropic-ai", "claude-code", "cli.js")


def claude_versions():
    """Resolve the native CLI versions directory under the account's home."""
    try:
        home = Path(pwd.getpwuid(os.getuid()).pw_dir)
        if home.is_absolute():
            return (home / ".local" / "share" / "claude" / "versions").resolve(strict=True)
    except (OSError, KeyError, RuntimeError):
        return None
    return None


def caller():
    for _ in range(3):
        parent = pid = os.getppid()
        first = None
        seen = set()
        versions = None
        versions_checked = False
        while pid > 1 and pid not in seen and (info := process(pid)):
            seen.add(pid)
            if first is None:
                first = info
            if info[2] == "claude" or (info[2] == "node" and claude_node(pid) and process(pid) == info):
                return pid, info[1], "claude"
            if not versions_checked:
                versions = claude_versions()
                versions_checked = True
            path = process_path(pid) if versions is not None else None
            if path:
                exe = Path(path)
                if exe.is_absolute() and exe.parent == versions:
                    if process(pid) == info:
                        return pid, info[1], "claude"
                    # Restart from the current parent when this link changes.
                    break
            pid = info[0]
        else:
            if not first:
                raise Refused(f"cannot verify parent process identity for pid {parent}")
            return parent, first[1], "parent"
    raise Refused(f"cannot verify Claude process identity for pid {pid}")


def boot_id():
    try:
        return BOOT_ID_PATH.read_text().strip()
    except OSError as exc:
        raise Refused("cannot read the Linux boot ID (/proc/sys/kernel/random/boot_id). "
                      "Stop and ask the owner.") from exc


def new_owner(session, identity, number):
    pid, start, pid_kind = identity
    owner = {"session": session, "kind": "hosted" if "FACTORY_HOSTED_SESSION" in os.environ else "terminal",
             "pid": pid, "pid_start": start, "pid_kind": pid_kind, "generation": number,
             "started": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if pid_kind in ("parent", "handoff") and sys.platform.startswith("linux"):
        owner["boot_id"] = boot_id()
    return owner


def alive(owner):
    if owner is None:
        return False
    # An earlier boot proves this identity exited. For legacy records, a
    # matching live PID and start time still block takeover conservatively.
    if (owner.get("pid_kind") in ("parent", "handoff") and sys.platform.startswith("linux")
            and "boot_id" in owner and owner["boot_id"] != boot_id()):
        return False
    info = process(owner["pid"])
    return bool(info and info[1] == owner["pid_start"])


def parent_continuity(owner):
    if sys.platform.startswith("linux") and owner.get("boot_id") != boot_id():
        return False
    parent = pid = os.getppid()
    chain = {}
    while pid > 1 and pid not in chain:
        info = process(pid)
        if not info:
            return False
        chain[pid] = info[:2]
        ppid, start = chain[pid]
        if pid == owner["pid"]:
            if start != owner["pid_start"] or ppid in chain:
                return False
            for pid, link in chain.items():
                current = process(pid)
                if not current or current[:2] != link:
                    return False
            return os.getppid() == parent
        pid = ppid
    return False


def resumed_identity(owner):
    # Both entry points have already matched the session ID.
    if owner["pid_kind"] == "handoff":
        return caller()
    if owner["pid_kind"] == "parent":
        return None if parent_continuity(owner) else caller()
    identity = caller()
    if identity != (owner["pid"], owner["pid_start"], "claude"):
        return identity
    return None


def unsettled(text):
    records = {}
    sequence = defaultdict(int)
    starts = defaultdict(deque)
    for line in text.splitlines():
        try:
            row = json_load(line)
            if not isinstance(row, dict) or not isinstance(row.get("status"), str):
                raise ValueError
            key = row.get("key")
            if key is not None and not isinstance(key, str):
                raise ValueError
            if not key:
                lane, number = row.get("lane"), row.get("round")
                if not isinstance(lane, str) or type(number) is not int:
                    raise ValueError
                pair = number, lane
                if row["status"] != "running" and starts[pair]:
                    key = starts[pair].popleft()
                else:
                    sequence[pair] += 1
                    key = f"legacy:r{number}/{lane}/{sequence[pair]}"
                    if row["status"] == "running":
                        starts[pair].append(key)
            records[key] = row
        except ValueError:
            # A torn or unrecognizable row cannot establish that work ended.
            return True
    return any(row["status"] in ("running", "timeout")
               or (key.startswith("legacy:") and row["status"] == "failed"
                   and not row.get("thread"))
               for key, row in records.items())


def job_paths(factory, owner, *, unsettled_jobs=None):
    paths = set()
    with open_factory(factory) as root:
        if root.mode("jobs") is None:
            return paths
        with root.open_dir("jobs") as jobs:
            for name in jobs.names():
                if not JOB_ID.fullmatch(name):
                    continue
                path = factory / "jobs" / name
                with jobs.open_dir(name) as folder:
                    if folder.mode("codex.jsonl") is not None and unsettled(folder.read("codex.jsonl")):
                        if unsettled_jobs is None:
                            raise Refused(f"{describe(owner)} has unsettled Codex work. "
                                          f"Stop and ask the owner: job codex {name} --stop")
                        unsettled_jobs.append(name)
                    paths.add(path.resolve())
                    paths.add((factory.parent / ".worktrees" / name).resolve())
                    if folder.mode("job.json") is not None:
                        job = folder.read_json("job.json")
                        if not isinstance(job, dict):
                            raise Refused(f"invalid {name}/job.json")
                        worktree = job.get("worktree")
                        if isinstance(worktree, str) and Path(worktree).is_absolute():
                            paths.add(Path(worktree).resolve())
    return paths


def working_dirs():
    if sys.platform == "darwin":
        result = subprocess.run(["/usr/sbin/lsof", "-a", "-u", str(os.getuid()), "-d", "cwd",
                                 "-F0pn"], capture_output=True, timeout=30)
        if result.returncode != 0 or result.stderr or not result.stdout:
            raise Refused("cannot verify job working directories with lsof")
        pid = None
        for field in result.stdout.split(b"\0"):
            field = field.lstrip(b"\n")
            if field.startswith(b"p"):
                pid = int(field[1:])
            elif field.startswith(b"n") and pid is not None:
                yield pid, Path(os.fsdecode(field[1:]))
        return
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if entry.stat().st_uid == os.getuid():
                    yield int(entry.name), (entry / "cwd").readlink()
            except (FileNotFoundError, ProcessLookupError):
                # Exited processes and zombies have no working directory.
                continue


def stop_evidence(factory, owner, *, strict=False):
    """Read stop evidence, preserving early admission errors in strict mode."""
    rows = []
    unsettled_jobs = []
    try:
        if alive(owner):
            return True, rows, unsettled_jobs, None
        paths = job_paths(factory, owner, unsettled_jobs=None if strict else unsettled_jobs)
    except (OSError, ValueError, RuntimeError, Refused) as exc:
        if strict:
            raise
        return False, rows, unsettled_jobs, exc

    scan_error = None
    try:
        if paths:
            for pid, cwd in working_dirs():
                if pid == os.getpid():
                    continue
                # Linux appends this marker for a cwd that was removed.
                cwd = Path(str(cwd).removesuffix(" (deleted)"))
                if cwd in paths or paths.intersection(cwd.parents):
                    info = process(pid)
                    if info:
                        rows.append((pid, info[1], info[2]))
    except (OSError, subprocess.TimeoutExpired, ValueError, Refused) as exc:
        scan_error = exc
    return False, sorted(rows), unsettled_jobs, scan_error


def stop_check(factory, owner, confirmed=None, *, automatic=False, target=None, run_id=None):
    owner_alive, rows, _, scan_error = stop_evidence(factory, owner, strict=True)
    if owner_alive:
        raise Refused(f"the owner's process is alive: {describe(owner)}")
    if scan_error is not None:
        raise Refused(f"could not verify that job processes ended for {describe(owner)}. "
                      "Stop and ask the owner.") from scan_error
    uncertain = not owner or owner.get("pid_kind") != "claude"
    if target is not None or rows or confirmed is not None or (uncertain and not automatic):
        number = generation(owner)
        payload = [number, rows]
        if target is not None:
            payload.extend(("to", target, str(factory.parent.resolve()), run_id))
        digest = hashlib.sha256(json_text(payload).encode()).hexdigest()
        if automatic or confirmed != digest:
            listing = "".join(f"\n  pid {pid}: {name!r}" for pid, _, name in rows)
            confirmation = f"--owner-confirmed {digest}"
            if automatic and run_id and owner and owner["pid_kind"] == "handoff":
                confirmation = ("End the listed processes or run this in the named session:\n"
                                f"  run take {run_id} --generation {number} {confirmation}")
            raise Refused(f"Stop and ask the owner to confirm {describe(owner)} has stopped."
                          f"{listing}\n{confirmation}")


@contextmanager
def claim_lock():
    home = factory_home()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open_factory(home) as directory, directory.open_file(
            ".claim.lock", os.O_RDWR | os.O_CREAT, "r+") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield directory


def read_claim(directory):
    if directory.mode("run-claim.json") is None:
        return None
    claim = directory.read_json("run-claim.json")
    required = {"root", "project", "runs", "nonce", "session", "generation", "pid", "pid_start"}
    if not isinstance(claim, dict) or not required <= claim.keys():
        raise Refused("invalid run-claim.json")
    root = claim.get("root")
    if (not isinstance(root, str) or not Path(root).is_absolute()
            or claim.get("project") != project_key(root)
            or not isinstance(claim.get("nonce"), str) or not isinstance(claim.get("runs"), list)
            or not isinstance(claim["session"], str) or not isinstance(claim["pid_start"], str)
            or type(claim["pid"]) is not int or claim["pid"] < 1
            or type(claim["generation"]) is not int or claim["generation"] < 1):
        raise Refused("invalid run-claim.json")
    return claim


def claim_status():
    if not connected():
        return None
    try:
        with open_factory(factory_home()) as directory:
            claim = read_claim(directory)
    except FileNotFoundError:
        # Release can remove the claim between the existence check and read.
        return None
    if claim is None:
        return None
    return {"this_project": claim["project"] == project_key(FACTORY.parent.resolve()),
            "root": claim["root"], "generation": claim["generation"], "runs": claim["runs"]}


@contextmanager
def update_claim(owner, active):
    if not active or not connected():
        yield
        return
    root = FACTORY.parent.resolve()
    key = project_key(root)
    with claim_lock() as directory:
        claim = read_claim(directory)
        if claim and claim["project"] != key:
            raise Refused(f"another project holds the run claim for {describe(claim)} at {claim['root']}. "
                          f"Stop and ask the owner: run release-claim {claim['nonce']}")
        nonce = claim["nonce"] if claim and claim["generation"] == owner["generation"] else uuid.uuid4().hex
        new = dict(owner, project=key, root=str(root), runs=sorted(active), nonce=nonce)
        if claim != new:
            directory.write_json("run-claim.json", new)
        yield


def release_inactive(runs):
    if not connected() or any(state["status"] == "active" for state in unfinished(runs).values()):
        return
    with claim_lock() as directory:
        claim = read_claim(directory)
        if claim and claim["project"] == project_key(FACTORY.parent.resolve()):
            os.unlink("run-claim.json", dir_fd=directory.fd)


def release_claim(nonce, confirmed):
    with claim_lock() as directory:
        claim = read_claim(directory)
        if not claim or claim["nonce"] != nonce:
            raise Refused("the run claim changed since you looked")
    # Reacquire in order, using the claimant's owner lock so its launches and
    # its claim updates cannot race the project-wide stop check.
    factory = Path(claim["root"]) / "factory"
    with lock(factory) as runs, claim_lock() as directory:
        if read_claim(directory) != claim:
            raise Refused("the run claim changed since you looked")
        current = read_owner(runs)
        if current and current["generation"] != claim["generation"]:
            raise Refused(f"the claim and {describe(current)} have different generations. "
                          "Stop and ask the owner to repair the claim with run take.")
        same_identity = current and all(current.get(k) == claim.get(k) for k in
                                        ("session", "pid", "pid_start", "boot_id", "generation"))
        stop_check(factory, current if same_identity else claim, confirmed)
        os.unlink("run-claim.json", dir_fd=directory.fd)


def active_ids(states):
    return [run_id for run_id, state in states.items() if state["status"] == "active"]


def mirror(runs, states, owner):
    for run_id, state in states.items():
        if state.get("owner") != owner:
            with runs.open_dir(run_id) as folder:
                state["owner"] = owner
                folder.write_json("run.json", state)


def set_owner(runs, states, owner):
    runs.write_json("owner.json", owner)
    mirror(runs, states, owner)


def admit(runs, states, owner, *, begin=False):
    if not states:
        return owner
    first = next(iter(states))
    caller_session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    target = caller_session if TAKE_SESSION.fullmatch(caller_session) else "<session ID>"
    repair = (f"Stop and ask the owner: run take {first} --generation {generation(owner)} --to {target} "
              "(run it in a terminal; it asks the owner to confirm)")
    try:
        session = require_session(owner)
    except Refused as exc:
        raise Refused(f"{exc}. {repair}") from None
    if not owner or session != owner["session"]:
        raise Refused(f"this project's run belongs to {describe(owner)}. {repair}")
    identity = resumed_identity(owner)
    if identity:
        try:
            stop_check(FACTORY, owner, automatic=True, run_id=first)
        except Refused as exc:
            raise Refused(f"{exc}\n{repair}") from None
        owner = new_owner(session, identity, generation(owner) + 1)
        with update_claim(owner, active_ids(states)):
            set_owner(runs, states, owner)
        return owner
    if begin:
        with update_claim(owner, active_ids(states)):
            mirror(runs, states, owner)
    else:
        mirror(runs, states, owner)
    return owner


def enter(*, create=True):
    global _token
    with lock(create=create) as runs:
        states = unfinished(runs) if runs is not None else {}
        owner = read_owner(runs) if states else None
        owner = admit(runs, states, owner)
        _token = (tuple(states), owner)


@contextmanager
def guard(*, create=True):
    with lock(create=create) as runs:
        if _token is not None:
            ids, before = _token
            states = unfinished(runs) if runs is not None else {}
            current = read_owner(runs) if runs is not None and (before or states) else None
            if ids != tuple(states) or before != current:
                # With no run at entry, an old owner record is harmless until
                # another command starts a run.
                if ids or states:
                    run_id = next(iter(ids or states))
                    raise TakenOver(f"run {run_id} was taken over by {describe(current)}; "
                                    "this command's result is not used. Stop.")
        yield


def guarded(func):
    @wraps(func)
    def call(*args, **kwargs):
        with guard():
            return func(*args, **kwargs)
    return call


def step(cmd, *, guarded_step=False, step_timeout, input=None, **options):
    guarded_read = FACTORY in _locks and cmd[0] in {"git", os.environ.get("FACTORY_GH", "gh")}
    if not guarded_step and not guarded_read:
        return subprocess.run(cmd, capture_output=True, input=input, **options)
    with guard():
        timeout = min(options.pop("timeout", step_timeout), step_timeout)
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.PIPE if input is not None else None,
                              start_new_session=True, **options) as child:
            try:
                out, err = child.communicate(input=input, timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
                raise StepTimedOut(f"{Path(cmd[0]).name} step timed out after {timeout}s; "
                                   "its outcome may be ambiguous. Stop and ask the owner.") from None
        return subprocess.CompletedProcess(cmd, child.returncode, out, err)


def mutating_step(cmd):
    if cmd[0] == "git":
        args = iter(cmd[1:])
        for arg in args:
            if arg == "-c":
                next(args, None)
            elif not arg.startswith("-"):
                return (arg in {"add", "commit", "fetch", "merge", "push", "reset"}
                        or (arg == "branch" and "-D" in cmd)
                        or (arg == "worktree" and next(args, None) != "list"))
    elif cmd[0] == os.environ.get("FACTORY_GH", "gh"):
        group, operation = (cmd[1:] + ["", ""])[:2]
        return ((group in {"pr", "issue"} and operation in
                 {"close", "comment", "create", "edit", "merge", "ready"})
                or (group == "api" and operation == "--method" and cmd[3] != "GET"))
    return False


def merge_gate_action(job_id, value):
    if not value or not JOB_ID.fullmatch(job_id):
        return None
    job, sep, action = value.partition(":")
    if not sep or job != job_id or not action:
        return None
    # The invoking approve holds the job lock throughout the gate; use the
    # atomic manifest snapshot without trying to acquire that lock here.
    try:
        with open_factory(FACTORY) as root, root.open_dir("jobs") as jobs, jobs.open_dir(job_id) as folder:
            state = folder.read_json("job.json")
        record = (state.get("actions") or {}).get(action) or {}
        if (state["id"] == job_id and state["stage"] == "merging"
                and (state.get("approval") or {}).get("action_id") == action
                and record.get("kind") == "approve" and record.get("state") == "in-flight"):
            return value
    except (OSError, Refused, ValueError, AttributeError, KeyError):
        pass
    return None
