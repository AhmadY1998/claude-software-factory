# Engineering standards floor

The floor applies to every job. Apply any additions in the job worktree's
`docs/engineering-standards.md` as well. The floor takes precedence if rules
conflict.

## Testing

### T1

Every behaviour change ships unit tests written first that fail without the
change and pass with it. In `build.md`, record the command run against the code
without the change and the names of the failing tests for each new or changed
test case.

Enforced by: review: code.

### T2

Every test asserts something about the behaviour.

The automated check uses a name-based heuristic. The reviewer judges whether
the assertions cover the intended behaviour.

Enforced by: gate: `test-lint` on changed test files when a base is supplied.

### T3

A test never mocks the unit it tests.

Enforced by: review: code.

### T4

Give a reason in `build.md` whenever you skip, delete or weaken an existing test.
Loosening lint, type-check, test or coverage configuration (new exclusions,
disabled rules, lowered strictness) counts as weakening a test.

Enforced by: report and review: code. The code review checks each loosened
configuration in the diff against a reason in `build.md`.

### T5

Every user-visible flow has an end-to-end browser test and evidence it ran.

Enforced by: review: code and UX (blocking). The gate also runs `test:e2e` when
defined.

## Security

### S1

Keep secrets out of commits.
The gate ignores project suppressions.

Enforced by: gate: gitleaks.

Source: OWASP Secrets Management Cheat Sheet.

### S2

Node projects commit `package-lock.json` and have no known high or critical
dependency vulnerabilities. Python dependency findings block when a fix is
available and are reported otherwise.

Enforced by: gate: `npm audit` and `pip-audit`. An unavailable audit fails.

Source: OWASP Vulnerable Dependency Management Cheat Sheet.

### S3

Resolve all high-severity static analysis findings.
The gate ignores project suppressions.

Enforced by: gate: Semgrep.

### S4

Every protected route or handler has automated tests showing that requests with
no login are rejected, requests from the wrong customer are rejected without
returning data, and requests from the right customer are allowed.

For projects declared single-owner by `{"type": "single-owner"}` in
`docs/project.json` at the pinned base, replace the wrong customer test with
three tests. Verify rejection of a request with a missing token, a request with
a wrong token, and a request from another website. All other requirements
apply in full.

Enforced by: review: code and security (blocking).

Sources: OWASP ASVS 5.0 V8 Authorization and the Authorization and Multi-Tenant
Security Cheat Sheets.

### S5

Scope every read or write of customer data to the caller's customer on the
server.

Enforced by: review: security (blocking).

Sources: OWASP Insecure Direct Object Reference Prevention and Multi-Tenant
Security Cheat Sheets.

### S6

Validate input on the server and encode output for its context. Never render
user data as raw HTML.

Enforced by: gate: Semgrep and review: security.

Sources: OWASP ASVS 5.0 V1 and V2 and the Input Validation and Cross Site
Scripting Prevention Cheat Sheets.

### S7

Keep secrets, tokens, personal data and internal details out of logs and error
responses.

Enforced by: review: security.

Sources: OWASP Logging and Error Handling Cheat Sheets.

### S8

Projects with an access surface document one fenced command under each of
`## Dev server` and `## Seed data` in `AGENTS.md`. The dev server binds to
127.0.0.1 and takes a `<port>` placeholder. The seed creates at least two test
customers, each with users in different roles, and prints their test accounts.
For declared single-owner projects, the seed creates one owner and prints the
owner's test account. `git status` stays clean after both commands.

Enforced by: gate and red team.

## Code organization

### C1

Report code duplication when jscpd is installed.

Enforced by: report (jscpd).

### C2

Report changed lines against `standards.pr_size_lines` in `factory/config.json`.

Enforced by: report (PR size).

### C3

Reuse existing code before copying it. Hide module internals behind small
interfaces.

Enforced by: review: code.

### C4

Run configured project checks for complexity, unused code and mutation
testing. Report each command's exit status and output line count, or
`not configured` when the project defines no command for that check.

Enforced by: report.
