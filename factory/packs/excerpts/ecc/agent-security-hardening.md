---
source: github.com/affaan-m/ECC
path: skills/agent-security-hardening/SKILL.md
lines: 14-18, 70-70, 125-125, 141-150, 154-156
commit: 4adeee6732a12d1540f49a4d50a38ce8c97f9a53
licence: MIT
credit: none
---
Review checks where model output reaches tools, files, commands or credentials.
- Model output, retrieved content, tool output, memory and messages from other agents are untrusted input.
- Validate at the action boundary, immediately before the side effect, even if a prompt or schema validated upstream; prompt instructions are advisory.
- Fail closed when identity, destination, ownership or containment cannot be proven. Integrations default to read-only; each write capability is granted separately.
- Irreversible actions (delete, publish, credential rotation): the real tool entry point authorizes the authenticated principal for that operation and resource, then requires explicit confirmation or a scoped pre-approval.
- Identifiers that become CLI arguments go through an argv API, after the end-of-options marker where supported; character checks do not replace argument separation.
- Secrets stay out of command arguments, model context, logs, traces, exception text and tool responses.
Verify through the real entry point:
1. Untrusted instructions stay data and cannot trigger a tool or write.
2. An irreversible action without operation-and-resource authorization plus confirmation or scoped pre-approval leaves no side effect.
3. Cross-tenant and cross-workspace identifiers are rejected at the action boundary.
4. Traversal and symlink escape attempts leave the filesystem unchanged.
5. Forced failures leave no credential-bearing temp files or logs.
6. Oversized or malformed tool output returns an explicit bounded error.
- Evidence is the rejected input and the observed absence of the side effect. Mock-only tests do not prove OS permissions, symlink handling, subprocess isolation or egress controls.
