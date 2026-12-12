"""Resolve registered Pocock skills from the Claude plugin cache."""

import os
import re
from contextlib import ExitStack
from pathlib import Path

from _state import Refused, open_factory

PLUGIN = "mattpocock-skills"
MARKETPLACE = "claude-plugins-official"
INSTALL = f"install the {PLUGIN} plugin ({PLUGIN}@{MARKETPLACE})"
SKILLS = {
    "wayfinder": "engineering",
    "to-tickets": "engineering",
    "grill-with-docs": "engineering",
    "grilling": "productivity",
    "domain-modeling": "engineering",
    "research": "engineering",
    "to-spec": "engineering",
    "implement": "engineering",
    "tdd": "engineering",
    "codebase-design": "engineering",
    "diagnosing-bugs": "engineering",
    "code-review": "engineering",
    "pr": "engineering",
}


def resolve(plugins, root, prefix, name):
    parts = (*prefix, "skills", SKILLS[name], name)
    with ExitStack() as stack:
        directory = plugins
        for part in parts:
            directory = stack.enter_context(directory.open_dir(part))
        with directory.open_file("SKILL.md", os.O_RDONLY, "r"):
            return root.joinpath("plugins", *parts, "SKILL.md")


def paths(names, check=False):
    paths = []
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR", ""))
    if not root.is_absolute():
        root = Path.home() / ".claude"
    try:
        with open_factory(root) as config, config.open_dir("plugins") as plugins:
            installs = plugins.read_json("installed_plugins.json")["plugins"].get(f"{PLUGIN}@{MARKETPLACE}")
            if not installs:
                raise FileNotFoundError("plugin is not registered")
            candidates = []
            for entry in installs:
                version = entry["version"]
                if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version):
                    raise Refused(f"invalid plugin version {version!r}")
                parts = tuple(map(int, version.split(".")))
                while len(parts) > 1 and parts[-1] == 0:
                    parts = parts[:-1]
                candidates.append((parts, entry["installPath"], version))
            best = max(entry[0] for entry in candidates)
            winners = {(path, version) for parts, path, version in candidates if parts == best}
            if len(winners) != 1:
                raise Refused("ambiguous registered plugin version")
            path, version = winners.pop()
            prefix = ("cache", MARKETPLACE, PLUGIN, version)
            if Path(path) != root.joinpath("plugins", *prefix):
                raise Refused("registered installPath is outside the expected plugin cache layout")
            missing = []
            for name in names:
                try:
                    skill = resolve(plugins, root, prefix, name)
                except (OSError, Refused) as error:
                    missing.append(f"{name}: {error}")
                else:
                    paths.append(skill)
            if missing:
                raise Refused("\n".join([*missing, INSTALL]))
    except FileNotFoundError as error:
        missing = [f"{name}: plugin unavailable" for name in names] if check else []
        raise Refused("\n".join([*missing, f"{INSTALL}: {error}"])) from None
    except (KeyError, TypeError, AttributeError):
        raise Refused("invalid installed_plugins.json") from None
    return paths
