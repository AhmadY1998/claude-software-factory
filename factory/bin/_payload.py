"""Paths managed by the factory installer."""

import re

RECORD = "factory/install.json"
JOURNAL = "factory/install.pending.json"
CACHE = "factory/cache"
RESERVED = (
    "factory/jobs", "factory/runs", "factory/plans", "factory/standards/owasp",
    "factory/owner-policy.json", RECORD, JOURNAL, CACHE,
)
COPY_DIRS = ("factory", ".claude/skills/factory", ".claude/skills/shape", ".claude/agents")
COPY_FILES = (".github/workflows/checks.yml", ".githooks/pre-push", "docs/factory-operations.md")


def under(path, prefix):
    return path == prefix or path.startswith(prefix + "/")


def reserved_path(path):
    folded = path.casefold()
    return any(under(folded, prefix) for prefix in RESERVED)


def copied_path(path, *, legacy_record=False, ignore_case=False):
    folded = path.casefold()
    copy_dirs, copy_files = COPY_DIRS, COPY_FILES
    if ignore_case:
        path = folded
        copy_dirs = tuple(folder.casefold() for folder in COPY_DIRS)
        copy_files = tuple(name.casefold() for name in COPY_FILES)
    return (
        "\0" not in path
        and all(part not in ("", ".", "..") for part in path.split("/"))
        # A spelling such as factory/Jobs can address reserved state on macOS.
        and not any(under(folded, prefix) for prefix in RESERVED
                    if not (legacy_record and prefix == CACHE))
        and (path in copy_files or any(path.startswith(folder + "/") for folder in copy_dirs))
    )


def hex_string(value, length):
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{length}}}", value) is not None


def parse_record(data, path):
    from _state import Refused, json_load

    try:
        record = json_load(data.decode("utf-8") if isinstance(data, bytes) else data)
    except (ValueError, RecursionError) as error:
        raise Refused(f"invalid {path}") from error
    if (not isinstance(record, dict) or not hex_string(record.get("commit"), 40)
            or not isinstance(record.get("files"), dict)):
        raise Refused(f"invalid {path}")
    for name, signature in record["files"].items():
        if not copied_path(name, legacy_record=True):
            raise Refused(f"invalid copied path {name!r} in {path}")
        if (not isinstance(signature, dict) or signature.keys() != {"sha256", "mode"}
                or not hex_string(signature["sha256"], 64)
                or signature["mode"] not in ("100644", "100755")):
            raise Refused(f"invalid file signature for {name!r} in {path}")
    record["files"] = {name: signature for name, signature in record["files"].items()
                       if not under(name.casefold(), CACHE)}
    return record
