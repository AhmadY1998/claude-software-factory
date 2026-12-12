# Claude Software Factory

**Turn GitHub issues into reviewed, tested pull requests, using Claude Code
and Codex together.**

You describe a feature. The factory interviews you, writes the issues, then
builds each one in its own branch: a builder writes the code and tests and
opens a draft pull request, a deterministic gate runs your checks, and
independent reviewers look at the code and spec, plus security, UI and UX when
the change calls for it. Changes to login, permissions or which customer sees
which data also face a red team, and an approver decides whether the pull
request is ready or needs you. By default every reviewed pull request waits
for your approval before it merges.

It's a set of Claude Code skills, subagents and scripts that you install into
your own repository. There's no service to sign up for: it runs on your machine with your own
Claude, Codex and GitHub accounts.

```mermaid
flowchart LR
    A["/shape &lt;idea&gt;"] --> B[GitHub issues]
    B --> C["/factory run"]
    C --> D[Intake<br/>Claude vs Codex debate]
    D --> E[Build<br/>code + tests + draft PR]
    E --> F[Gate<br/>your checks]
    F --> G[Review<br/>code + spec<br/>security · UI · UX if relevant]
    G --> H[Red team<br/>access changes only]
    H --> I[Approve or escalate]
    I --> J[You merge<br/>or answer]
```

## Why use it

- **Two models check each other.** Claude leads, and Codex challenges intake
  decisions and reviews planned work, so one model's blind spots don't go
  straight into your code.
- **Reviews you'd want from a senior team.** Every job gets a code review on
  your standards and the spec. Jobs that change pages get UI and UX reviews,
  and the security reviewer checks against OWASP guidance.
- **Real attacks on access control.** Changes that touch login, permissions
  or which customer sees which data are attacked by a red team, pointed at
  the job's app running on 127.0.0.1, before they can be approved.
- **Test evidence, not claims.** Builders record a failing run before the
  fix where they can, and reviewers check that evidence or run the
  outstanding checks themselves.
- **A branch can't rewrite its judge.** The gate runs from the main checkout,
  and a job that changes the factory's own files fails the gate.
- **You stay in charge.** Anything risky (payments, auth, migrations, new
  dependencies, CI changes, product decisions) is escalated to you with a
  concrete checklist instead of being merged quietly.
- **Parallel and resumable.** Jobs run side by side in separate git
  worktrees, and an interrupted run resumes where it stopped.
- **Pick your models.** Choose which Claude and Codex models build and review,
  and at what effort, per job size.

## Quick start

Once the [requirements](#requirements) and [sign-ins](#sign-in) are in place,
follow [Install into a project](#install-into-a-project) to clone the factory
and install it.
When the project is set up, start Claude Code in it and try:

```
/shape a CSV export for the monthly report
/factory run
```

## Requirements

- macOS or Linux with Bash and `lsof`. Keep the project in a folder whose
  path has no spaces or shell special characters.
- [Claude Code](https://docs.claude.com/en/docs/claude-code)
- [Codex CLI](https://github.com/openai/codex) with a ChatGPT plan that
  includes Codex
- git, the [GitHub CLI](https://cli.github.com) (`gh`), Node.js 18.18 or later
  and Python 3.10 or later
- [gitleaks](https://github.com/gitleaks/gitleaks) 8.30.1 or later
- For projects with an application manifest: Semgrep (`pipx install semgrep`).
  For Python projects: pip-audit (`pipx install pip-audit`). The checks look
  for `package.json` (with a committed `package-lock.json`), `pyproject.toml`
  or `requirements.txt` at the repository root.
- For projects with pages: [agent-browser](https://github.com/vercel-labs/agent-browser)
  with its browser installed. The UI and UX reviewers use it to look at the app.

## Sign in

### Claude

Run `claude` and sign in with your Claude subscription or an Anthropic API key
(`/login` inside Claude Code switches accounts). Then add the plugins the factory uses, inside
Claude Code:

```
/plugin marketplace add openai/codex-plugin-cc
/plugin install codex@openai-codex
/plugin install mattpocock-skills@claude-plugins-official
/reload-plugins
```

### Codex

The factory runs Codex in its own private home, so it never touches your
everyday Codex settings. Create it and sign in once:

```bash
mkdir -p ~/.factory-codex-home && chmod 700 ~/.factory-codex-home && CODEX_HOME=~/.factory-codex-home codex login
```

Run the same command again if the credentials expire.

Always start Claude Code for factory work with the same home, so the Codex
plugin uses it too:

```bash
CODEX_HOME="$HOME/.factory-codex-home" claude
```

Inside that session, run `/codex:setup` once to check the plugin can reach
Codex.

### GitHub

```bash
gh auth login
```

```bash
gh auth setup-git
```

The second command lets `git push` use the same login. If you use SSH for Git
instead, make sure `git push` to the project works without a prompt. If you
haven't set your Git identity yet:

```bash
git config --global user.name "Your Name"
```

```bash
git config --global user.email "you@example.com"
```

Leave out `--global` inside the project to set it for that repository only.
If a push of `.github/workflows/` is refused, add the scope with
`gh auth refresh -s workflow`.

The repository needs Issues, Actions and draft pull requests available (draft
pull requests depend on your GitHub plan and the repository's visibility).
The account needs write access to the project repository's contents, issues
and pull requests, read access to its Actions runs, and permission to push
workflow files (the factory adds `.github/workflows/checks.yml`). The
repository must allow the merge method set in `merge_method` in
`factory/config.json` (`merge` by default).

## Install into a project

The project must be a git repository whose `origin` is on GitHub, with a
`main` branch pushed to it. The factory builds every job from
`origin/main`, so the factory files must be on `origin/main` before the first
run.

```bash
git clone https://github.com/AhmadY1998/claude-software-factory ~/claude-software-factory
```

```bash
~/claude-software-factory/factory/bin/install /path/to/your-project
```

Then work inside your project:

```bash
cd /path/to/your-project
```

1. Add the lines the installer prints to `.gitignore`, plus
   `/factory/install.pending.json`, `.claude/settings.local.json` and your
   stack's generated folders (for example `node_modules/`, `.venv/`,
   `__pycache__/`, `.pytest_cache/`).
2. Write the project's `AGENTS.md` (see below).
3. Enable the Git hooks with an absolute path, so job worktrees use this
   checkout's hook rather than their own copy:
   `git config --local core.hooksPath "$(git rev-parse --show-toplevel)/.githooks"`.
   If the project already uses other hooks, merge them into `.githooks/` first.
4. Review and commit the files the installer listed, plus
   `factory/install.json`, `.gitignore` and `AGENTS.md`.
   `factory/install.json` marks the project as an installed copy, and without
   it a fresh clone doesn't wait for your merge approval. Push the commit to
   `main`, or merge it through a pull request if `main` is protected. If you
   merged on GitHub, run `git fetch origin` so your checkout sees it.
5. Fetch the pinned engineering standards: `factory/bin/standards sync`
6. Fetch the pinned UI/UX data: `factory/bin/uiux sync`
7. Trust the folder: run `CODEX_HOME="$HOME/.factory-codex-home" claude` in
   the project folder and accept the trust dialog. The factory's agents use
   hooks, and Claude Code runs them only in a trusted folder. Trust covers this exact folder only.
8. Run `factory/bin/preflight`. It checks folder trust, the installed skills,
   the engineering standards, the scanners the project needs, the UI/UX data
   when present, the factory's Codex home, and that the last fetched `origin/main`
   contains the install record and the files it lists. It doesn't check GitHub access or the browser tools.

The project's `AGENTS.md` tells the agents how to work in it; the factory
reads its commands from `AGENTS.md`, not `CLAUDE.md`. Describe how to
validate a change. If the project has pages, or a login or user roles, add a
`## Dev server` section with one fenced command that binds to 127.0.0.1 and
takes a `<port>` placeholder. If it has a login or user roles, also add a
`## Seed data` section with one fenced command that creates at least two test
customers, each with users in different roles, and prints their test
accounts. Changes to access need both sections, even for an API with no
pages. `git status` must stay clean after both commands. The gate and the
red team use them.

A project with a single owner and no customers seeds one owner account
instead. Declare it by committing `docs/project.json` containing
`{"type":"single-owner"}`.

## Use

In Claude Code, from the project folder:

| Command | What it does |
| --- | --- |
| `/shape <idea>` | Interviews you, drafts the issues, and publishes them after you approve the exact preview |
| `/factory run` | Processes the eligible open issues labeled `factory`; each one that is built gets its own pull request |
| `/factory run <n>` | Builds one issue |
| `/factory <question or feedback>` | Ask about a job or steer it |

`/factory run <n>` needs an open issue labeled `factory`; create the label in
the repository first if `/shape` hasn't. Run the same
`/factory run` command again to resume an unfinished run, and use
`/shape resume <plan-id>` to continue a plan.

Not every job ends in a merged pull request. A job can stop to ask you a
question, wait for another issue it depends on, or be rejected at intake. A
reviewed pull request waits in **Awaiting your merge**. Anything risky is
escalated to you with a checklist.

Builders publish through one command that scans the committed changes for
secrets through the exact commit being pushed. Claude Code's builder hook
limits which shell commands a Claude builder may run, and the gate checks
that the pull request matches the scanned commit. If a push stops, see
[Scanned job branch publication](docs/factory-operations.md#scanned-job-branch-publication).

To watch jobs, the factory starts a dashboard with `factory/bin/dashboard
ensure`. Open it from your own terminal with `factory/bin/dashboard link
--open`. The link carries a login token, and the agents are instructed not
to print it. With the default approval policy, that dashboard can't merge. To merge, run one of these
in a terminal outside Claude Code: `factory/bin/dashboard --port 0` and use
**Merge** in the dashboard it prints, or
`factory/bin/job approve <id> --head <full-sha>`, using the full SHA in
`merge_request.head` from `factory/bin/job card <id>`.

The factory sends your code and issue text to Claude and Codex, and posts
summaries, decisions and escalations to your GitHub issues and pull requests. [docs/factory-operations.md](docs/factory-operations.md)
covers recovery, the dashboard, the red team, merge checks and every other
operation.

## Model selection

Models are set in `factory/config.json`. Intake picks a builder for each job,
and the builder's subscription decides which reviewers check it.

| Key | What it chooses |
| --- | --- |
| `subscriptions.claude.builders`, `subscriptions.codex.builders` | The models intake may pick to build a job, and at which efforts |
| `default_builders` | The suggested builder for trivial, small, medium and large jobs, also used when a job that isn't large or high risk moves to the other subscription because the first is full |
| `subscriptions.*.slots` | How many jobs each subscription works on at once (waiting and merging jobs release their slots) |
| `subscriptions.claude.reviewer` | The code reviewer that checks every job against your standards |
| `subscriptions.*.reviewer` | The spec reviewer and security reviewer, taken from the subscription that did not build the job |
| `review_effort` | The effort of the code, spec and security reviewers, by the job's risk |
| `surface_reviewers` | The models for the UI and UX reviewers |
| `intake_debate.challenger` | The Codex model that challenges intake decisions |
| `batch_review.reviewer` | The Codex model that reviews `/shape` batches |
| `red_team.model` | The Claude model for the red team. Change the `model:` line in `.claude/agents/red-team.md` to match |
| `models` | The full Claude model IDs recorded for the `opus`, `sonnet` and `haiku` names, used for reporting |

The installer protects the files it copies, so don't edit
`factory/config.json` inside your project: the next update would refuse to
run. Make the change in your clone of this repository instead, commit it on
your own branch, and install from that branch:

```bash
cd ~/claude-software-factory && git switch -c my-config
```

Edit `factory/config.json`, commit, then:

```bash
~/claude-software-factory/factory/bin/install /path/to/your-project --commit my-config
```

## Update

Without a config branch:

```bash
cd ~/claude-software-factory && git pull
```

With a config branch, rebase it onto the new release:

```bash
cd ~/claude-software-factory && git fetch origin && git switch my-config && git rebase origin/main
```

Then preview the file changes (add `--commit my-config` to both commands if
you use a config branch):

```bash
~/claude-software-factory/factory/bin/install /path/to/your-project --diff
```

```bash
~/claude-software-factory/factory/bin/install /path/to/your-project
```

`--diff` only compares files. The install itself refuses while a factory run
is unfinished, so finish or resume the run first. Then check the installed
files against the install record:

```bash
~/claude-software-factory/factory/bin/install verify /path/to/your-project
```

Then, in your project:

```bash
cd /path/to/your-project
```

Commit the changed files, including `factory/install.json`, and push them to
`main` (or merge them through a pull request) before the next run. If you
merged the update on GitHub, run `git fetch origin` in the project before
the next factory run. If a
release changes the pinned standards or UI/UX data, run
`factory/bin/standards sync` and `factory/bin/uiux sync` again.

## Good to know

- **Cost.** Every job uses several model calls (intake debate, build, up to
  five review lanes, plus a red team for access changes). Start with small
  issues and watch your usage.
- **Runs on your machine, with your access.** Jobs, checks and the red team
  run locally under your user account. The red team is instructed to attack
  only the job's app on 127.0.0.1, but it isn't sandboxed off the network; see
  Known limitations in the operations guide. Model calls go to Claude and
  Codex, and job updates go to GitHub.
- **This is not an official Anthropic or OpenAI project.**

## License

MIT. See [LICENSE](LICENSE), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
and the skill-pack notices in
[factory/packs/THIRD_PARTY_NOTICES.md](factory/packs/THIRD_PARTY_NOTICES.md).
