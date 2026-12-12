# Factory operations

**What leaves your machine.** The factory sends issue drafts you approve,
issue replies and follow-ups, pushed commits, and pull requests to GitHub.
Claude and Codex receive prompts and content agents read while working,
which can include issue text, repository files and job records.

## Trust

Run `factory/bin/preflight` before starting the factory. It names the checkout
where you can run `claude` and accept the trust dialog. Use an interactive
Claude Code session to grant trust.

Trust is per exact folder. A trusted parent folder such as `~/Desktop` does
not count. Grant trust once for each newly installed project before
`/factory run`.

The trust dialog warns that the folder configures hooks that can run commands
without asking. This is expected. The hooks in `.claude/agents` are the
factory's intake guards and the builder's Bash guard and Stop-hook gate. Inspect the hook
declarations in `.claude/agents` and the scripts they call before accepting
the trust dialog.

Preflight checks that you are in the main checkout, that Claude Code trusts
that exact checkout, that the required Claude plugin skills are available, and
that the standards tools and pinned references are ready. It validates the
factory Codex home and launch inventory and reports a disconnected install.
Issue and label eligibility, remote base checks, application startup and
build validation happen later in the run.

For an interactive session, preflight prints a launch command that sets
`CODEX_HOME`. You can also set it in the project's
`.claude/settings.local.json`. Keep that file out of Git and use the absolute
path to your factory Codex home.

```json
{"env": {"CODEX_HOME": "/absolute/path"}}
```

## Headless use

An interactive Claude Code session is the supported default. In headless mode,
`claude -p` can stop a background builder 10 minutes after the last
turn, even though Claude exits successfully. Launch
`claude -p` with `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` to wait indefinitely
for background tasks. If the ceiling interrupted a run, resume the same Claude
session with that setting and invoke the same `/factory run` scope. The run
continues the interrupted round from its partial worktree.

## Installing the factory in a project

Run `factory/bin/install <project-dir> [--commit REV]` from the factory source
checkout to install or update an existing project directory. The installer
copies files from the selected Git commit, which defaults to `HEAD`, and
leaves the changes for you to commit. Add `--diff` to preview file changes and
see any local edits that would block the install without writing files.

`factory/install.json` records the source commit, file hashes, and modes.
Run `factory/bin/install verify <project-dir>` to check the copied files
against that record. On success the installer also records the project under
`$FACTORY_HOME/projects/`. Set `FACTORY_HOME` to an absolute path or leave it
unset or empty to use `~/.factory`.

The installer refuses in these cases.

- **Unfinished run.** Resume the run and finish it before retrying. If its
  manifest is unreadable or invalid, recover the run state first.
- **Hand-edited copied file.** Save your changes separately, then restore the
  file to the version in `factory/install.json`. This also applies to missing
  files, executable-bit changes, and edits to `factory/config.json`.
- **Unrecorded file differs.** The project already has a file at a path the
  install record does not own (for example a project connected for the first
  time, or a file a newer commit adds), and its content or mode differs from
  the source. The installer does not guess whether it is an earlier copy. To
  connect an existing project by hand, review
  `factory/bin/install <project-dir> --diff`, move the listed files aside, and
  reconcile any project settings you changed (such as values in
  `factory/config.json`). Then rerun the install and run
  `factory/bin/install verify <project-dir>`.
- **Project-owned file in the way.** Move the conflicting file or directory
  to a safe location before retrying. This includes project files inside a
  directory the installer needs to replace with a file.
- **Unsafe path.** Move a symlink or special file out of the affected path so
  the installer can use regular files and directories. If the selected source
  commit contains an unsafe entry, select a corrected source commit.
- **Interrupted install of another commit.** Rerun with `--commit <sha>` using
  the SHA in `factory/install.pending.json`. If the commit is missing, recover
  it from another clone or backup if available. Otherwise, save local edits
  separately. Remove the files created by the interrupted install that were
  absent before it started, and clear any empty directories that block
  restoration. Restore the pre-install copies of the affected files and
  `factory/install.json` from Git or a backup. For an interrupted first install,
  remove any install record it wrote. Then remove
  `factory/install.pending.json` and retry with an available commit.

After a successful install, the script reminds you to run
`git config --local core.hooksPath "$(git rev-parse --show-toplevel)/.githooks"`
and `factory/bin/standards sync` in the project to enable the hooks and fetch the pinned engineering standards.
Commit `factory/install.json` with the installed files. Preflight requires
the record on the last fetched `origin/<base_branch>`. Push the install,
merge it if you use a PR, then run `git fetch origin`.
Add the printed runtime paths to the project's `.gitignore`.
Follow the trust step above before the first run in that project.

Recommended additional entries in the project's `.gitignore` are
`/factory/install.pending.json`, `.claude/settings.local.json`,
`node_modules/`, `.venv/`, `__pycache__/` and `.pytest_cache/`. Keep
`factory/install.json` tracked.

## ui-ux-pro-max core

Run `factory/bin/uiux sync` once per clone from the main checkout and add
`/factory/cache/` to the project's `.gitignore`. Sync requires a Git server
that supports partial clone filtering. It fetches commit
`10c940056cce709c05df020b40e7113d62b3a30e` and its tree metadata, then
fetches the 41 allowlisted file blobs (five Python scripts and 36 CSVs) in
one batch. When the server honours the blob filter, sync never fetches
upstream tests, JSON data, templates, installers, the browser-tool setup
under `stack/`, the Apache-2.0 `ui-styling` skill and its fonts, or the other
skills. If the server ignores the filter, sync refuses and deletes the
received pack with the staging folder. Sync reuses a valid cache offline
when its file list and hashes match, even after a commit-only pin change.

`factory/bin/uiux check` verifies the cache layout and SHA-256 hashes
offline. Preflight and every lookup or run also verify integrity offline.
Preflight permits a currently absent cache with a notice. A cache can be
absent even after a previous sync. Preflight refuses modified, partial,
extra-file or interrupted caches, including an empty core directory.

Run `factory/bin/uiux sync` to replace a damaged cache or recover an
interrupted sync. A hash mismatch during sync indicates a problem with the
upstream bytes or the pin. Change the pin only in a factory release
that reviews the upstream diff. Never edit the hashes by hand
to clear a mismatch.

For `.stage-*` or `.old-*` leftovers, run `factory/bin/uiux sync`.
For a foreign entry in `factory/cache/`, `factory/bin/uiux check` names an
unexpected entry and says to remove it by hand. Never remove the
`ui-ux-pro-max` core or `.sync.lock`.

Job lookups are limited to UX guidelines (`lookup ux`), icons
(`lookup icons`) and stack notes (`lookup stack <stack>`). From a job
worktree, invoke the wrapper by its absolute path in the main checkout.
Use `uiux run -- <args>` for Shape's style, colour and typography searches
and design-system generation. The core needs Python 3.10 or later. If the
wrapper's Python is too old, it checks versioned `python3.<minor>`
executables on `PATH`.

The wrapper runs the verified bytes in a private temporary directory with
Python's `-I -S -B` flags. It trusts the main checkout's configuration and
launcher, the selected interpreter and its standard library, and processes
that can write the temporary directory as the same user.

## Interrupted issue publication

After an interrupted submission, run `factory/bin/plan publish <plan-id>` to
reconcile using the draft marker. If a pending draft has no match, investigate
that marker across the destination's issues and keep the pending record intact.
The script will pick up an issue once it can see the marker.

If the POST definitely failed, such as a 403 or disabled Issues, and the
investigation confirms there is no issue, fix the cause and start a fresh
plan. Carry forward only drafts confirmed to be unpublished.

## Interrupted retrospective

Run `factory/bin/run finish <run-id>` if finalization was interrupted. It
validates the completion marker, finalizes a complete staged or already
renamed report, and prints the path to `retro.md`. Resume the run to
regenerate a missing or incomplete staged report.

## Job that lost eligibility

If an issue is closed or loses its `factory` label mid-build, a selected job
can stay in a running stage and block `run seal`. To continue the job, restore
the issue's eligibility and resume the run. Otherwise, move the job to
`needs-human` with `factory/bin/job advance <id> needs-human` where that
transition is legal.

## Job waiting in intake

A job waiting for a builder slot stays in intake. Resume the same
`/factory run` scope after a slot frees. When `factory/bin/job queue` shows
`builder slot free`, the factory runs `factory/bin/job route <id>` again and,
on success, `factory/bin/job advance <id> build`. If the queue still shows
`waiting for a <sub> slot` and no job running in the session will free one,
the factory reports which jobs hold the slots and leaves the run open.

A queue row saying `overlaps #n` is an overlap wait. If another job in the
session will clear it, the factory keeps running. Otherwise it names the
other job and seals when the rest of the scope is ready. A later
`/factory run` resumes the waiting job once the overlap clears and a builder
slot is free. The sealed run and its retrospective record the parked jobs
and their attributed spend, including when every selected job is parked.
Later runs attribute only the change in recorded spend for those jobs.

The run owner can record a provider wait with `factory/bin/job wait`.

```sh
factory/bin/job wait <id> quota <provider> --resets-at "<provider reset text>" [--note "<note>"]
factory/bin/job wait <id> account <provider> [--note "<note>"]
factory/bin/job wait <id> --clear
```

Use a configured subscription name such as `claude` or `codex`. Quota waits
keep the provider's reset text verbatim. A provider wait blocks queue
dispatch and routing until explicitly cleared, even after the stated reset
time. Jobs keep any slots they already hold. The queue's read-only JSON
includes the wait reason and the current holders for slot waits.

## Factory Codex home

The factory runs Codex with a single private home at
`~/.factory-codex-home`. It must be a real directory owned by the machine user
with mode `0700`, outside the repository and launch worktree. Create it and
sign in as the machine user.

```bash
mkdir -p ~/.factory-codex-home && chmod 700 ~/.factory-codex-home && CODEX_HOME=~/.factory-codex-home codex login
```

If the credentials expire, run the same command again. The factory creates
`config.toml` in that home on first launch with the feature settings pinned in
`factory/config.json`. Codex can append project trust blocks for absolute
paths, with a `trust_level` of `"trusted"` or `"untrusted"`. If the managed
settings change or the file contains other additions, the factory refuses the
launch and prints the expected managed contents.

Preflight and each launch check the app-server's effective configuration before
starting a worker. A launch refusal means the worker did not start. The check
requires file-based credentials, disabled managed features, an empty MCP server
and plugin inventory, and only bundled system skills among enabled skills.
If the home is missing, symlinked, or otherwise unsafe, a stop skips companion
cleanup and still checks and stops the recorded worker processes.

Cost and usage read rollouts from the factory home. Threads with neither a
factory rollout nor a stored final reading have unknown cost.

Keep the parent Claude session pinned to the factory home for its Codex plugin
hooks. Keep the pin in the project's `.claude/settings.local.json` and
launch the parent with `CODEX_HOME=~/.factory-codex-home claude`.

### Codex environment

These groups are the complete list of names copied from the caller's
environment when present.

- Identity and shell settings include `HOME`, `USER`, `LOGNAME`, `SHELL`,
  `TMPDIR`, `TERM`, and `TZ`.
- Locale settings include `LANG`, `LC_ALL`, `LC_CTYPE`, `LC_COLLATE`,
  `LC_MESSAGES`, `LC_MONETARY`, `LC_NUMERIC`, `LC_TIME`, and macOS
  `__CF_USER_TEXT_ENCODING`.
- Base directories include `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `XDG_DATA_HOME`,
  `XDG_STATE_HOME`, and `XDG_RUNTIME_DIR`.
- Network trust settings include `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`,
  `NO_PROXY` and their lowercase forms, `SSL_CERT_FILE`, `SSL_CERT_DIR`,
  `NODE_EXTRA_CA_CERTS`, `NODE_USE_SYSTEM_CA`, and `CODEX_CA_CERTIFICATE`.

To pass another setting, review what it exposes to the Codex child processes.
Add the approved variable name to `ENV_ALLOW` in `factory/bin/_codex.py` and
update this list. Keep the default allowlist limited to the reviewed names.

The factory extends the caller's `PATH` and pins `CODEX_HOME`. It sets
`FACTORY_CODEX_ATTEMPT` for tagged attempts and assigns private
`CLAUDE_PLUGIN_DATA` to the companion after the inventory probe. Codex
authenticates using `auth.json` in the factory home.

The allowlist strips other caller variables, including API keys and tokens,
`SSH_AUTH_SOCK`, `NODE_OPTIONS`, `PYTHONPATH`, Claude session variables,
`CODEX_COMPANION_TRANSCRIPT_PATH`, broker variables, and inherited
`CODEX_HOME`, `CLAUDE_PLUGIN_DATA`, and `FACTORY_CODEX_ATTEMPT`.

Launch both the parent Claude session and the companion with the factory Codex
home (`CODEX_HOME="$HOME/.factory-codex-home"`).

## Scanned job branch publication

During build, the Claude builder uses `factory/bin/job push <job-id>` from
the main checkout's factory. The Codex host wrapper uses the same publication
step before creating or editing the PR and saving the READY report.
The command checks the job's registered worktree and runs the main checkout's
`factory/checks.sh --secrets-only` against the exact clean commit. The range
starts at the base pinned for the current round and includes earlier unpushed
commits, even if a later commit removed the finding. Publication requires
exactly one effective fetch URL and one effective push URL for `origin`.
Both must identify the pinned GitHub repository. The command records the
scanned commit, pinned base and round after verifying the branch at the push
destination. The live branch at the fetch origin, the clean local HEAD and the
open PR in the pinned repository must match the recorded head before the job
enters the gate. The PR stays in draft until the factory marks it ready.

The pre-push hook finds the main checkout through Git's common directory and
reads the protected base from its committed `factory/config.json`. It refuses
pushes to `main` or that base from linked worktrees or named factory refs.
Allowed pushes to those branches run full checks on the outgoing commit.
Other destinations pass through, and `factory/*` destinations skip checks.
Factory publication passes a per-command absolute `core.hooksPath` pointing
at the main checkout's `.githooks`. An ordinary relative `core.hooksPath` can
select a hook controlled by the candidate in the job worktree.

If the scan reports a finding or fails, the local commit and any saved Codex
reply are available for retry. Amend or rewrite all affected unpushed commits,
resolve any scanner error and rotate any exposed credential. Rerun
`factory/bin/job push <job-id>` for Claude or
`factory/bin/job codex <job-id> builder --publish` for Codex.

A push outside scanned publication may already have exposed content by the
time gate admission refuses it. Rotate any exposed credential.

## Protected paths and command execution

The gate fails a factory job that changes the installer-managed payload, the
metadata files `factory/install.json`, `factory/owner-policy.json` and
`docs/project.json`, or any configured `protected_paths` pattern. The rule
covers additions, removals and both sides of renames in source and installed
checkouts. For factory-managed files, edit your clone of the factory source,
commit on your own branch, and install that revision with
`factory/bin/install --commit <branch> <project-dir>` from the source clone.
Project-owned paths such as `docs/project.json` need an owner change in the
project. Upstream changes incorporated in a re-pin or merge sync are part of
the gate's comparison base.

A protected-path failure skips validation and the quality report. When run,
validation, tests, the app server and seed commands use your OS user and
environment. The builder can already run branch code before the gate.
Use a separate OS identity or an isolated runner with scoped credentials
for untrusted projects.

The gate and builder Stop hook also protect `.githooks`,
`.claude/settings*.json`, `.claude/hooks`, `.codex` and `.mcp.json`, even
when ignored. A file or symlink at `.claude` itself is protected.
Factory Git operations in a job worktree can run hooks from
`core.hooksPath=.githooks` before the gate rejects the change.

Reserved state includes `factory/jobs`, `factory/runs`, `factory/plans`,
`factory/cache`, `factory/standards/owasp`, `factory/owner-policy.json`,
`factory/install.json` and `factory/install.pending.json`. The gate rejects
committed, staged, unstaged tracked and non-ignored untracked changes to
these paths. Ignored runtime state can stay in the worktree.

## Codex builder retries and recovery

A same-round retry after a retryable Codex failure saves tracked edits and
untracked files to `<job folder>/codex-discarded-r<N>-<n>.patch` before
discarding them. Cleanup refuses before discarding anything if it finds
staged changes, changed `.gitignore` rules, or paths it cannot safely archive.
If cleanup refuses, stop and ask the owner to decide what to keep.

An ignored `.gitignore` in a tool cache below the worktree root is allowed
when a regular `CACHEDIR.TAG` file sits beside it.

Codex records checks it defers under `## Validation` with the exact commands
to verify them. The gate covers only what `factory/checks.sh` runs outside the
sandbox. Reviewers and the approver verify the remaining deferred items.

A `STATUS: BLOCKED` reply or an exhausted retry leaves edits in the worktree
and stops launches for that round, even on a clean tree. Advance to
`needs-human` and send feedback to open a new round.

If a Codex attempt is unsettled after an interruption or timeout, run
`factory/bin/job codex <id> --stop`. Add a lane name after `--stop` to stop
just that lane. The factory checks the recorded process identities and groups,
the attempt tag and processes working in the job folders. Once the stop is
confirmed, the run owner can use `factory/bin/job codex <id> <lane> --publish`
to apply a saved reply for that attempt. In parent mode (`pid_kind: parent`),
a descendant of the original shell can publish at the original generation.
If recovery requires adoption or `run take`, the saved reply is stale and
the lane must rerun. If there is no saved builder reply, resume through the
factory so its retry can record the leftover edits in a patch. Leave the edits
in place if the stop or cleanup refuses and ask the owner.

The stop command can print unexplained processes and a SHA-256 digest. If you
can confirm those processes are no longer working on the job, repeat the
command with `--owner-confirmed <digest>` using the value it printed. The
factory checks that a fresh scan, the selected attempts and the owner
generation give the same digest. Confirmation cannot override a live recorded
process or a Codex attempt the factory can still stop.

A round that mixes a Claude reviewer and a Codex lane in one worktree
may need an owner-confirmed stop if they overlap. The exit check scans the
whole worktree for active processes.

## Take over a run

On an ownership refusal, read the session, process ID and generation in the
message. To take over from a stopped session, run
`factory/bin/run take <run-id> --generation <N>` in the Claude Code session
that will resume the work. Use the generation shown in the refusal. A legacy
run with no recorded owner uses generation `0`. The current generation is
kept in `factory/runs/owner.json` and mirrored in unfinished runs.

Takeover checks that the old session has stopped and scans every job folder
and worktree in the project. Stop any unsettled Codex attempts it reports.
If the old session cannot be identified or the scan lists unexplained
processes, review the report and use the displayed `--owner-confirmed <digest>`
only after you verify the old work has stopped. A changed generation or scan
requires a fresh review. Successful takeover moves all unfinished runs to the
new session. Resume the same `/factory run` scope there.

In parent mode (`pid_kind: parent`, no Claude process in the caller's process
chain), the same session from the same parent shell keeps the run. The same
session from another process adopts the run at the next generation only after
the automatic stop check finds the recorded shell gone and no processes in the
job folders; otherwise adoption is refused with the `run take` repair line.

From a plain terminal or a `!` command, where there is no Claude Code session
ID, hand the run to a named session with
`factory/bin/run take <run-id> --generation <N> --to <session-id>`. The
session ID is the one printed in the refusal's repair line (`--to <session ID>`
when the refused caller had none). This form always needs your confirmation,
even when the old session is gone: the first call refuses with the process
listing and `--owner-confirmed <digest>`, and you repeat it with that digest.
The digest covers the generation, the scan, the target session, the project
and the run, so it can't be reused for another target. On success it prints
`run <run-id> generation <N+1> handed to <session-id>`. The hand-off does not
authorize work by itself: the named session's next factory command (such as
`run begin`) runs the automatic stop check and takes the run at the following
generation without asking you again. Any other session is refused. If the
check lists processes in the job folders, end them, or run
`factory/bin/run take <run-id> --generation <N+1> --owner-confirmed <digest>`
in the named session. A hand-off does not expire. Until the named session's
first command, another local process that presents the same session ID could
adopt the run; your confirmation, not the session ID, is the proof. Another
`run take --to` at the new generation re-targets the hand-off.

## Release a stale run claim

Connected projects share a claim while a run is active. If another project
holds a stale claim, use `factory/bin/run release-claim <nonce>` with the
nonce in the refusal. Release runs the same stop check as `run take` across
every job folder and worktree of the project that holds the claim. If it gives
you a process report and digest, the same `--owner-confirmed <digest>` rule
applies. A live holder or unsettled work blocks release. Once the claim is
released, retry starting or resuming your run.

## Rebase round recovery

With approval off, `factory/bin/job merge <id>` can refuse to resume because
the worktree is dirty. If `job.json` also has `rebase_pending`, preserve any
manual edits first.
Restore the job worktree to a clean `rebase_pending.head` for a conflict
replay, or to `rebase_pending.integration` for a gate-failure replay. Then
rerun `factory/bin/job merge <id>`.

The gate transition always refuses a line starting with `<<<<<<< ` or
`>>>>>>> ` in a reported text file, even when the line is intentional.
Feedback does not clear the check. A person can change the text so no line
starts with either marker, commit and push the fix, and resume the build.
If the exact text must stay, a person can review and merge the PR on GitHub
and run `factory/bin/job queue` to reconcile the job.

## Red team

Jobs with an access surface run `redteam` between review and approve. The
project's `AGENTS.md` needs one fenced command under each of `## Dev server`
(with `<port>`) and `## Seed data`. The gate names a missing one. The red team
limits are `red_team.start_s` (for each of start and seed) and
`red_team.limit_s` (for the attack) in `factory/config.json`.
`red_team.subscription` is `claude`, so Claude red-teams every access job. `other`
gives it to the subscription that didn't build the job, which runs the Codex lane
for Claude-built jobs. A Claude red team runs on `red_team.model`
(`claude-opus-4-8`), which is also pinned in `.claude/agents/red-team.md`.
Change both together.

Jobs that add or change access controls or customer isolation need both
`AGENTS.md` sections even when the application is an API with no pages.
The seed command for a single-owner project creates one owner account when
the pinned base contains a committed `docs/project.json` declaring
`{"type":"single-owner"}`. Both sections are required.

The Codex sandbox permits reads outside the user's home directory and
re-grants reads within it for the job worktree, job folder, Git common
directory and the main checkout's `factory/standards`. The attempt's
`out` folder is writable.

`factory/bin/job redteam <id> start` starts and seeds the app.
`factory/bin/job redteam <id> finish` stops it and judges the report. Run
`finish` only after the red team agent has returned or been stopped. The red team
agent replies with its report instead of writing it;
the orchestrator saves that reply unchanged as `out/report.md` before `finish`, as
`job codex` does for Codex. Each attempt
is in `round-<N>/red-team-<k>/`: `app.json`, `app.log` and the agent's `out/`.
`finish` publishes a valid report as `round-<N>/red-team.md` and its scripts in
`round-<N>/red-team/`. A failed start, seed or binding check, or a server that stops during the attack
without a valid CHANGES report, returns the job to build with
`round-<N>/app-failure.md`, or escalates as `gate-exhausted` in the last round.

A missing or invalid report, or a changed worktree, is retried once in the same
round. A second failure escalates as `redteam-failed` (Red team failed), with
each reason in the hand-off. Edits found in the worktree are saved to
`<job folder>/redteam-discarded-r<N>-<k>.patch`, then discarded. If the
branch or HEAD moved, or the edits can't be archived, nothing is touched and the
round fails at once. Inspect the worktree, save what you need and restore the
reviewed commit by hand.

If `start` or `finish` refuses because the app isn't verifiably down, run
`factory/bin/app stop <job folder>/round-<N>/red-team-<k>`. Exit 2 names a
process group it couldn't identify. Check that group by hand before killing
it. If the app's guard, `app wait` and the session are all killed with SIGKILL,
the server keeps running until the next `start` or `finish`.

## Single-owner projects

For an app with one user and no customers, the owner commits
`docs/project.json` to the base branch with exactly:

```json
{"type": "single-owner"}
```

The file is a protected path, so a job can't add or change it. Each job reads it
at its pinned base. `factory/bin/job project <id>` prints `single-owner` or
`customers`. A missing, unreadable, symlinked or different file means
`customers`, the full rule.

## GitHub checks before merge

After the local gate passes and the integration commit is pushed, the factory
waits for GitHub Actions `pull_request` runs on that commit. Skipped and
neutral runs pass. The wait ignores external statuses. A commit without a
`pull_request` workflow proceeds directly to merge.

`merge_checks.limit_s` in `factory/config.json` defaults to 600 seconds. Set it
to `0` to disable the wait. A failure or timeout sends the job to `needs-human`.
Fix or re-run the checks on GitHub and retry with `factory/bin/job approve <id>`.
When approval is required, add `--head <full-sha>` using the head in the
job's escalation.
To override the wait from `needs-human`, run
`factory/bin/job approve <id> --head <escalation head> --skip-checks`
with the full SHA from the escalation. The local gate still runs.

`job.json` keeps the last 20 waits under `checks_waits`. Each record names the
integration commit and records the outcome and the last set of runs read.
`factory/bin/job card <id>` shows the latest record as `checks_wait`.

The merge command holds the job lock throughout the wait. After an interruption,
if the job is still in `needs-human`, repeat the same `job approve` command,
including `--skip-checks` if you used it. An interrupted owner approval in
`merging` resumes with **Finish the merge** or the saved approval arguments
below. For an interrupted automatic merge with approval off, run
`factory/bin/job merge <id>` again. When approval is required, the run's
`job queue` checks GitHub and sends an unfinished automatic merge to
`awaiting-merge`.

Dashboard **Merge** waits too. Overrides are available only through the CLI.
If the browser gives up waiting, the job continues and the board shows its
result.

## Awaiting your merge

When merge approval is required, a reviewed PR goes to `awaiting-merge`.
The builder slot is free and the run can seal. The job keeps its worktree
and still blocks dependent jobs until it moves on.

An installed project requires merge approval unless its registry contains a
valid regular-file record for the canonical checkout and its regular
`factory/owner-policy.json` file sets `"merge_approval": false`. Approval is
required if the status of `factory/install.json` cannot be determined.
A disconnected installed project requires approval and uses no machine-wide
run claim. Successful preflight reports a disconnection and identifies the
reconnect command or the need for operator repair.

In a source checkout with no `factory/install.json`, a connected project
requires approval even when the policy says `false`. A disconnected source
checkout merges automatically.

The outside Claude check relies on session markers that a process running
as the same OS user can unset. The factory still checks the exact SHA,
revision, lock and merge policy. For independent approval, keep merge
authority outside the account that runs branch code.

`factory/bin/policy show` prints the policy as JSON (`connected`, `file`,
`merge_approval` and `approval_required`) and writes nothing.
`factory/bin/policy merge-approval on|off` requires a valid registry record,
writes `factory/owner-policy.json` under the merge's owner lock and prints
the `show` object. `on` works from anywhere and
applies at once: the next merge not yet submitted goes to `awaiting-merge`.
`off` is the owner's decision: run it in a terminal outside Claude Code (it
refuses when `CLAUDE_CODE_SESSION_ID`, `CLAUDECODE`,
or `FACTORY_DASHBOARD_IN_CLAUDE` is set). Jobs
already in `awaiting-merge` keep waiting for your `job approve`, feedback or
reject after the switch goes off. The command does not commit or push the
file.

Open **Awaiting your merge** in the dashboard's **you** column. **Merge**
asks you to confirm the repository, PR number, branch and full reviewed commit.
From a terminal outside Claude Code you can also run
`factory/bin/job approve <id> --head <full-sha>` using the head from
`merge_request.head` in `factory/bin/job card <id>`. **Send feedback**
withdraws the approval request and queues a new build if its builder slot is
busy. **Reject** asks for a reason and ends the job. A rebase round opened
after an unsuccessful merge needs a fresh review and approval.

If the job is still in `merging` after an interruption, reopen its card and
click **Finish the merge**. The dashboard reuses the original approval even
after a reload. To resume from the terminal, use `job approve` with the
original `--head`, `--revision` and `--action-id` from the in-flight approve
record in `job.json`, and repeat `--skip-checks` if the original did.

## Read-only status

These commands print one JSON object, write nothing and take no lock or run
claim, so they are safe from any session:

- `factory/bin/run status` lists the runs with their owner, the caller's
  session, the connected-project claim, and for each unfinished run a
  classification (`working`, `stop-unconfirmed` or `ready`) with its evidence.
- `factory/bin/plan status <plan-id>` shows a Shape plan's step (`brief`,
  `drafts`, `preview`, `approved`, `publishing` or `published`), its drafts,
  the approval and whether it still matches the drafts, the pending draft, the
  published issues, the latest batch review (its verdict and whether the brief
  or drafts changed since), and the approval history. `plan.json` keeps a
  history record for each `plan approve` and `plan publish` that reaches a
  decision; an interrupted
  publish leaves its record open and the next `plan publish` reuses it.
- `factory/bin/job queue --read-only` gives the rows `job queue` would print
  as JSON, plus `pending`: jobs that a plain `job queue` would change (a PR
  merged on GitHub, or a merge to recover).
- `factory/bin/job card <id>` has `head_sha`, the full SHA of the PR's
  current published head, next to the short `head`. It is not always the
  reviewed commit. In `awaiting-merge`, `job approve --head` takes
  `merge_request.head` from the same card.

## Abandon or retry a job

To abandon a job, stop its agents. When abandoning a job or retrying a legacy
or abandoned job, first preserve any work in its worktree and any artifacts
you need. Remove the worktree with `git worktree remove .worktrees/<id>` and
delete the local `factory/<id>` branch before deleting `factory/jobs/<id>/`.
Resume the same run to seal it.

## Dashboard

Run `factory/bin/dashboard ensure` to start the project's dashboard in the
background or reuse the running instance. It prints a tokenless loopback
address. In your own terminal, run `factory/bin/dashboard link` for the
recorded instance's URL or `factory/bin/dashboard link --open` to open it.
A new instance tries port 8765 and picks a free port if 8765 is in use.
Use `ensure --port N` to require a specific port for a new instance, or
`--port 0` to pick a free one. An existing instance keeps its port.

The registry is in `~/.factory/dashboards` by default, or in `dashboards/`
under `FACTORY_HOME` if set. Keep the registry outside the project. The
dashboard keeps its token only in memory and leaves it out of registry files and
logs. Run `factory/bin/dashboard stop` to stop the registered instance. If
its registry files were deleted, stop cannot find it.

The page clears the token fragment after reading it. On reload, reopen the
URL from your terminal or get a fresh link for the background instance.

When the project requires merge approval, ensure prints the following line.

> Merge is off in this dashboard. To merge, run factory/bin/dashboard --port 0 in a terminal outside Claude Code and open the URL it prints.

The background dashboard supports monitoring, feedback, answers and rejection.
Merge follows the project's approval policy.

Run `factory/bin/dashboard` from the checkout. Open the printed loopback
URL with its token fragment, or use `--open`. This runs in the foreground.
Use `--port N` to change the default port (8765). The dashboard shows job
stages, models, observed activity and Claude and Codex cost estimates.
Open a Needs human card to see the `For the human` checklist above the
action buttons.

- **Merge** approves a reviewed PR and runs the merge gate and GitHub checks
  on the integration commit before merging. The drawer shows the result of
  the action. After a merge it also shows the reviewed, integration and landed
  commits when recorded, and whether the factory can attribute the merge.
- **Send feedback** saves the feedback and queues it if all slots are busy.
  The next `/factory run` dispatches the build or repeats intake for a
  follow-up that tried to rescope again.
- **Reject** records the reason and ends the job immediately.
- **Answer** posts an operator reply. The next `/factory run` picks it up.

### Job card costs

`factory/bin/job card <id>` reports an API-equivalent estimate based on
observed tokens and the configured price table. It includes the price table
version, a breakdown by round, stage, lane and model, and counts of interim,
unpriced and unknown readings. The estimate is null when there is no priced
reading or carried total. Measured zero is shown as `$0.00`. Saved final
readings retain their prices, and conflicting readings appear on the card.

`charged_usd` is reserved for provider-reported charges and is currently
null. Subscription usage is available separately through `job usage`.
In `job summary`, `+?` indicates excluded unpriced or unknown readings and
`*` marks a total carried from a legacy job.

If follow-up filing is interrupted, retry `factory/bin/job advance <id> build`
to reconcile the frozen batch. Investigate any reported marker with zero
or multiple matches before proceeding. If the retry refuses because
intake.md changed after the batch froze, restore the frozen file (its hash is
`followups.intake_sha256` in `job.json`) or ask a human to decide.

## Known limitations

- Codex publication commits every non-ignored change in the job worktree.
- The Claude red-team lane has Bash and Read access without a filesystem
  sandbox. The Codex red-team sandbox blocks tools under the home directory,
  and the real `codex exec --strict-config` launch and Linux enforcement
  still need verification.
- The CI push filter is set to `main` and needs a manual edit for an
  additional base branch. The pre-push hook does not compare the GitHub CLI
  repository with Git's `origin`.
- CI checks the checkout directly and does not run an install smoke test.
- The Codex and Pocock plugin resolvers use different search roots and
  selection rules.
- An agent that runs `factory/bin/dashboard link` can see the token.
- The intake guard requires an unquoted executable path. Checkout paths
  containing spaces or shell metacharacters are unsupported.
- Shape reconciliation trusts a matching marker in the issue body.
  Concurrent edits between reading an issue and updating it can be lost.
- Python application tests can run before dependencies are installed.
  A tooling-only `pyproject.toml` is treated as an installable project.
- Application manifests belong at the repository root, and Node projects
  need a committed root `package-lock.json`. Nested apps are unsupported.
- The dashboard drawer has limited focus management. Failed eligibility
  lookups can be cached, and **Finish the merge** can be offered without
  confirming that the interrupted approval can resume.
- A malformed intake challenger reply is treated as `OBJECT`.
- The builder's dev-server prompt still uses the listener PID to stop its
  server until it has a launcher that tracks the process tree it starts.
- The pre-push hook is a convenience check for your own pushes to the base
  branch, not a security boundary. It runs `factory/checks.sh` from the
  commit being pushed, and it recognises job branches by their ref name, so
  a job commit pushed to the base by object ID is checked like any other
  commit. The factory itself never pushes the base branch; it merges through
  GitHub pull requests.
