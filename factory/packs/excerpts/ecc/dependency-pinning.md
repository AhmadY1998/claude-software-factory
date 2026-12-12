---
source: github.com/affaan-m/ECC
path: skills/mcp-dependency-review/SKILL.md
lines: 40-48, 54-59, 62-62
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Dependency and config changes: pins, lockfiles, compatibility.
- Exact (`pkg@1.2.3`, `pkg==1.2.3`): fixed direct version, but not a reproducible tree without a lockfile or equivalent integrity controls.
- Bare name, `@latest`, `@next`, `@beta` or any distribution tag: mutable; a later install can pick different code.
- Ranges (`^1.2.0`, `~1.2.0`, `>=1.2,<2`, `~=1.2`, `==1.*`, wildcards): resolution can move within the range.
- Docker: any tag, version-looking or the default `latest`, can move; a full `@sha256:` digest fixes the content.
- Editable, direct-URL, VCS or local-path references need their own source review; a commit-looking suffix proves nothing.
- An exact pin says nothing about provenance or integrity; it is not a security verdict.
The lines below are checks to report on, not new gates:
- New or changed direct dependencies: an exact version, or a range backed by the project's lockfile.
- When the project uses a lockfile, the lockfile change is committed with the manifest change.
- Read the changelog or release notes between the old and new versions; name the breaking changes that apply.
- Check peer-dependency and runtime ranges (language, framework) against the project's.
- Config changes: state each changed key, old and new value (secret values redacted), and its effect.
