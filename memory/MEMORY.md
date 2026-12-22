# Project gotcha memory index

This repository associates this store through the marked Coherence contract in
`AGENTS.md`. Read this entire index first, then only entries whose triggers match the
current action. Recheck after writes. It carries verified, non-obvious, trigger-first
gotchas with consequences and evidence pointers, plus explicit future-directed owner
guidance with provenance and a concise trigger/action. Do not use global memory as a
substitute or store secrets, completed-work inventories or fabricated knowledge.

## Owner guidance

### Parent-turn notifications

- **Trigger:** Reporting routine task transitions/completions or steering-status updates.
- **Action:** Routine task transitions/completions and steering-status updates must not wake the parent agent or require acknowledgment. Only agent questions and terminal workflow completion, whether success or error, should trigger a parent turn.
- **Provenance:** Explicit current owner feedback in the T005 implementation launch conversation; guidance is recorded verbatim, not inferred from historical evidence.

### Correction-only review scope

- **Trigger:** Continuing review of a corrected change.
- **Action:** When the owner requests correction-only review, assess the correction and affected behavior instead of re-reviewing areas already confirmed correct. When to ask the owner is owned by the global [ask-owner rules](../runtime/pi-extensions/ask-owner-rules.md), not by this entry.
- **Provenance:** Explicit owner direction in the workflow-monitor implementation conversation: “yes, but do not re-review what it has already reviewed and confirmed it's correctness.” The earlier “ask only for product or scope” direction from the same conversation was moved into the global ask-owner rules on the owner's instruction “Trim it” (2026-12-13, ask-owner-rules session).

### Routine repair authorization

- **Trigger:** An approved implementation needs a routine repair and another review.
- **Action:** Proceed within the approved scope without asking for permission to continue. Keep required checks, fresh independent review, and actual material scope, manual, paid, security, data and external-action gates. See [Review and Acceptance](../skills/coordinate-implementation/SKILL.md#review-and-acceptance) for current behavior.
- **Provenance:** The owner said, “routine repairs are always approved by default,” and approved removing `authorize-routine-repairs`. This supersedes the run-specific workaround adopted during #30 after the owner said, “Stop asking me for authorization for routine things like that.”

### Routine approved-work publication

- **Trigger:** Preparing a delivery branch, publishing approved work, opening its PR or linking its issue in this repository.
- **Action:** Treat a dedicated branch push, PR creation, reciprocal issue/PR links and effect readback as pre-approved for the approved work in `github.com/elsonidoq/skills`. Do not ask again for these routine delivery operations. Exclude unrelated work; preserve target/authentication/data-safety and final acceptance checks. Force-push, merge, closure, deployment, credential changes and additional paid services are not granted by this direction.
- **Provenance:** During issue #45 delivery, the agent asked permission to publish only the issue's change set on a dedicated branch and open/link its PR. The owner answered: “you shouldn't ask me for these things. These operational stuff must be pre-approved”. The specific operations presented in that question bound this guidance.

### Direct implementation executor

- **Trigger:** Selecting executors for future implementation tasks in this repository.
- **Action:** Use the current `.pi/workflow-executor.json` selection: Sonnet 5.6/medium task workers, Opus 5.6/medium implementation fallback and reviewers. Preserve historical runs and review records; do not reinterpret their actual assignments.
- **Provenance:** Explicit owner direction during the #51–#53 session (2026-11-24), after a Codex usage-limit failure: “update .pi/workflow-executor.json to use opus 5.5 medium instead of sol”, then “the task executor must be sonnet, not opus”. Configuration changed in commits `eb8c8da` and `e983551`. This supersedes the issue #45 direction “use Sol/medium for future tasks directly” (commit `80090951`). Versions updated on 2026-12-22 by explicit owner direction: “Replace Opus 5.5 and use Opus 5.6. Same goes to Sonnet, Sonnet 5.6.”

### Installed agent capability versions

- **Trigger:** Specifying, installing, checking, or using required installed agent capabilities.
- **Action:** Do not require specific versions; verify the applicable capability is usable instead.
- **Provenance:** Owner direction on the Coherence roles runtime-version question: “remove the specific version requirement. It's the fifth time I ask for that. Do not require specific versions”.

### Persistent Coherence role installation

- **Trigger:** Installing Coherence roles or diagnosing missing `coherence-producer` / `coherence-reviewer` agents.
- **Action:** Use the persistent user-agent files installed in `~/.agents/` by `scripts/install.sh`, then verify each role with `subagent get` in a fresh session. Do not restore the former session-start registration setup by copying extensions into project or global `.pi/extensions/`. Follow [Coherence role activation](../README.md#coherence-role-activation) for compatibility and conflict handling.
- **Provenance:** Explicit owner report and retention request in this conversation: “it was finally fixed by installing them in ~/.agents. Save that information”. Installation links and the canonical setup documentation were verified; see commit `9a76ff75a8ca7f2f5315db329bfffc0937353369`. This records the working resolution, not an established cause for every earlier failure.

## Technical gotchas

### Extension messages in Paseo are collapsed plain-text rows

- **Trigger:** Designing an extension that shows text to the owner through `pi.sendMessage` (custom messages) in a Paseo-hosted session.
- **Consequence:** Paseo does not render it as chat text: it shows a collapsed tool row named after `customType`, in plain text, which the owner must expand. Pi also delivers it only after the current tool calls finish. For ask_user explanations, use reply text or the `ask_user` `context` field instead (see [ask-owner-rules](../runtime/pi-extensions/ask-owner-rules.js)).
- **Evidence:** `@getpaseo/server` 0.12.0, `dist/server/server/agent/providers/custom-message.js` (`mapCustomMessageToToolCall`) and `providers/pi/agent.js` `handleMessageEnd`; read during the 2026-12-22 ask-owner-rules session (commit `e3984e6`).
