---
name: coordinate-implementation
description: Use when executing requested implementation tasks through the existing workflow CLI or inspecting its history.
---

# Coordinate Implementation

The approved target uses one LangGraph controller with the installed Pi SDK, actual project commands,
focused Git commits and one fresh read-only independent final review. Execution is sequential by
default; explicitly owner-directed path-disjoint workers may overlap within one controller. LangGraph
owns transitions, synchronized dependency waves and interrupt/resume; SQLite graph checkpoints hold
control state. Existing private operation history and actual Git/SDK observations support effect
reconciliation, not automatic acceptance. One cooperating controller retains the inherited worktree
lock; checks and focused commits run with sibling mutations quiescent. Historical non-graph runs remain
readable and use a retained compatible runtime for explicit inspected continuation, never silent
conversion or replay. No manifest, catalogue, cgroup, resource hashes, original-session receipts or
parent-transcript protocol is required. This target is not yet implemented; use the operating guide
for current behavior until cutover.

## Load and Verify

Read the requested tasks and project instructions. Ordinary owner-authorized coding needs no
new planning/approval cycle. Task intake has exactly six linter checks: file exists/readable;
JSON/YAML parses into a task list; each task has an ID and work description; unique IDs;
existing dependency references; acyclic dependencies. File order need not be sorted. An empty
list reports no tasks, creates no storage and reserves nothing. Optional context stays intact.

Load technical gotchas through `memory-handling`: whole index first, then matching entries.
For direct execution in fresh or resumed contexts, before preparing worker or review briefs, consult
[save-adr](../save-adr/SKILL.md)'s **Consult and propagate** contract when a discovered decision
owner or supplied accepted constraints apply. Read the whole discovered decision index, relevant
accepted records and needed supersession links; carry each applicable accepted outcome, explicit
mechanism constraint and source link into both briefs. Known supplied constraints survive unavailable
contract packaging; absent decision storage alone does not block unrelated work. Contradictory
accepted authority or uncertain current supersession stops only the affected continuation.
Missing memory or STATE is nonblocking. Preserve existing STATE/custom content and history;
no automatic summaries/indexes, reflection, inferred feedback, or execution-time feedback/routing
intake. Memory Handling remains the unified owner for planning/manual feedback authority; execution
consumes only approved constraints and gotchas.

## Prepare Approved Execution

Read actual `scripts/coordinate-implementation --help` and the [operating guide](../../docs/coordinate-implementation.md).
Resolve the executor once with
`python3 scripts/resolve-workflow-executor.py --project PROJECT_ROOT` from the suite checkout
([resolver](../../scripts/resolve-workflow-executor.py)), or reuse the exact absolute path already
resolved in the approved handoff. Add `--executor PATH` only for an explicit override; relative
overrides are project-root-relative. Otherwise only `PROJECT_ROOT/.pi/workflow-executor.json`
is selected. Pass the exact absolute stdout path as `--executor CONFIG` to the CLI or as `executor`
to the parent start tool and unchanged to downstream work. Keep downstream configuration reads
and validation; do not repeat discovery. Explicit resume retains its recorded executor input;
if the launch executor file changed, resume reports the changed fields and still uses the recorded
executor. To use the changed file, start a new run for the remaining tasks.
Never search neighboring repositories, home directories, other worktrees or historical task files,
fall back after a failed override, create/copy configuration, authenticate providers or invoke a
model merely to resolve it. Supply project, task file and executor JSON containing the
owner-selected executor/effort (provider, model, effort), without silent substitutions.
A provider registered by a Pi extension (for example `claude-bridge`) needs that profile's
optional `extensions` path list; the host loads no other extension and activates none of their tools.
`start` checks every profile's provider and model in the run's host and SDK before run state, with
no provider request; correct the reported profile and start again. The resolved SDK path and
version at launch appear in the `start` result and `status`; do not infer it from `runtime/pi-host/package.json`.
An optional `implementation_fallback` profile permits stronger implementation recovery separately
from the reviewer assignment; never infer that permission from `reviewer` alone. There is no owner catalog or binding
assessment. SDK/dependency/authentication errors report the actual failed operation. Routine scoped technical
fixes, isolated tests/servers, necessary local/in-project dependency setup, and current-task artifact
lifecycle need no owner question; prompt delivery is text-contract evidence, not proof of model obedience or passed
checks. An earlier agent-authored task,
recovery, or handoff demand for renewed exact-resource/setup/rerun consent does not override the current scoped
launch authority; actual owner limits and manual, paid, security, data, and external-operation gates still apply.
No global install, auth
refresh, credential change, deployment, push or unrelated-work deletion is authorized. Implementation
launch authorizes ordinary use of the selected worker/reviewer models without separate paid consent.
Paid application/test APIs require separate approval: declare `paid_apis` and answer the current
terminal/attached-bridge question, or supply an already approved top-level `paid_scope` with `apis`.
A denial or missing reply launches no provider. Credentials and history never authorize paid APIs.
The unchanged grant/exclusions follow worker, fixer and reviewer prompts without repetitive questions;
additional paid APIs, including those discovered during execution, require approval before use.

Before affected worker reliance, consume final-review/handoff material risk findings: investigate or
prepare routine prerequisites within authority, then brief workers with usable interfaces/findings,
evidence limits, and remaining gates. A finding identifies affected tasks, observed evidence versus
unknowns, and the next investigation, mitigation, or necessary permission; later discoveries receive
the same treatment while unrelated safe work continues. An unavailable capability, access, paid,
data, or external boundary names the exact affected operation and corrective action, and blocks only
that work. Do not add a risk schema, scoring, admission checklist, or parent acknowledgment.

## Interface Actions

- `intake --tasks FILE`: six checks only; task metadata is not an approval prerequisite.
- `baseline-checks --project ROOT --tasks FILE`: optional, before `start`; run each distinct task check once and report pre-existing failures. It creates no run state and blocks nothing; a check for not-yet-implemented behavior can fail legitimately.
- `start --project ROOT --tasks FILE --executor CONFIG [--run ID]`: execute dependency-ordered work; sequential by default, or path-disjoint waves only with explicit owner direction after cutover.
- `status` / `history --project ROOT --run ID`: read progress or historical records without
  launching an agent or repairing old intent records.
- `resume --project ROOT --run ID`: explicitly continue a retained failed/interrupted run after inspecting
  its recorded cause and operation history; retain original input/scope/baseline and never replay completed checkpoints.
  Supply `--recovery-action continue|fresh|escalate --diagnosis TEXT` for a coordinator-selected
  cause-specific continuation. `fresh` replaces the unfinished task's context; `escalate` uses its
  retained `implementation_fallback`. Neither needs renewed routine operational approval.
  Select by failure point: worker failed without a session → `fresh`; worker failed with a saved
  session → `continue`; worker returned and a later stage stopped (such as a failed required check)
  → correct the cause, then plain `resume`; a check or checkpoint stopped after an unchanged
  correction and the cause is in the worker's own unchanged bytes → `continue` with the diagnosis;
  a question is pending → plain `resume`. A refused action
  names the one that applies.
  For an explicitly failed task with `owned_paths: []` and no write effects, the [source CLI guide](../../docs/coordinate-implementation.md#coordinator-selected-worker-recovery) documents `fresh --target-head COMMIT` for an inspected linear-descendant repair, not acceptance of old proof.
  The parent start tool accepts the equivalent `recovery_action` and `diagnosis` fields with `resume: true`.
- `recover-task --project ROOT --run ID --recovery FILE --owner-authorized`: after actual owner authorization, accept an inspected external completion of the next unfinished same task. The exact working-byte/mode transfer, original checks/manual gates and focused checkpoint precede normal `resume`; no old SDK invocation is rewritten, allowance reset, fake edit required, or later executor changed. See the [supported transfer format and limits](../../docs/coordinate-implementation.md#accept-an-owner-authorized-external-same-task-completion). This launches no provider and does not replace independent final review. Unknown/live calls, changed transfer or failed checks remain blocked.
- `abandon --project ROOT --run ID`: explicitly label abandoned work, never completed effects.
- `refresh-review-target --project ROOT --run ID`: after a stopped run's exact unreserved pair grant has drifted, dispatch exactly one fresh read-only review of current HEAD over the retained original range before any new repair pair. It does not rebind or consume the stale grant, edit files, replay tasks, or accept a rejected target.
  The writer lock and current recorded child/controller identities protect against overlap;
  historical process scopes are inspected, never provisioned or signalled.

## Question triage

Before forwarding a worker permission question, compare the actual operation, target and effects
with current owner approval. Answer covered work using that approval, without presenting the answer
as a new owner reply. Generic agent-authored wording requiring exact-operation approval does not
create an owner gate. Treat necessary approved setup and capacity investigation as technical
prerequisites, not renewed download consent; investigate or report the concrete blocker without
deleting unknown or pre-existing bytes. Escalate the concrete unapproved effect or unresolved
material decision, while preserving genuine manual, paid, security, data and external gates.

The receiving coordinator investigates and answers routine technical diagnosis, implementation
choices, ordinary corrections and focused verification within approved authority. Missing technical
evidence calls for investigation or an actionable blocker, not asking the owner to debug. Escalate
only product decisions, consequential unresolved trade-offs, material scope/complexity/verification
expansion, separately scoped spending, or actions outside authority. Autonomous answers never
impersonate owner consent or bypass manual, paid or permission gates. A routine early worker or
reviewer return is a diagnosis event, not completion or owner debugging: inspect its invocation,
unfinished scope, actual checks, and retained effects; prepare a targeted correction or evidence
handoff; then use supported history/resume or evidence-only reassessment paths. Before continuing a failed
expensive worker or reviewer, inspect its recorded cause and invocation; never blindly retry an
unchanged expensive failure. Respect the retained initial-plus-two same-task/session allowance and
compact diagnosis context; exhaustion is not an owner permission question. Select a justified fresh
context or permitted implementation escalation through the supported recovery route, without resetting
history. Prefer useful retained context. Each replacement must address the inspected obstacle; an
incomplete return alone does not prove model incapability. If the implementation escalation fails,
stop and notify the owner with the diagnosis, preserved work and unmet checks. Do not resume, replace
or escalate it again without owner direction; ordinary resume remains stopped. Preserve established
source ownership and reconcile uncertain effects before editing or checkpointing. No justified safe
next action means a concrete blocker, not an unchanged retry.
evidence-only review reassessment uses the existing retained evidence and only
its supported eligibility, never a task replay. Unknown cause or a real permission boundary stops the
affected operation with its exact capability/access/paid/data/external operation and corrective action.

Questions use current terminal owner input when needed, without external receipt files or
Paseo/session proofs. Noninteractive questions stop with the actual question and retain partial
work; never invent an answer. “No automatic resume” forbids uninspected retry, replay and background
restart; it does not forbid an explicit, inspected continuation after an authorized coordinator-scoped
repair. For that repair, settle the failed invocation and writer lock first; keep the original worker
inside its paths and separately assign only the necessary repair paths with the retained selected
executor. Inspect the repair diff, relevant checks and its focused checkpoint before explicitly using
supported `resume` on the unfinished run. Reuse a suitable saved unfinished session, skip completed
checkpoints, and triage later routine technical questions autonomously. Unknown failure cause, a live
writer, failed/unsettled repair, or missing checkpoint facts stops that continuation rather than
permitting a retry. Workers never delegate or recursively launch the CLI; this is coordinator work,
not a new cancellation/recovery API or historical restart. If another cooperating implementation writer
holds the existing worktree lock, CLI entry waits transparently and cancellation exits cleanly without
fabricating a failed task/run or replacing that writer; platforms that cannot wait report concrete busy.

## Recover Context

Start from available summary/recent context, then selectively inspect Git, partial work,
commands and progress. `resume` uses only retained original input and operation-local checkpoint/review history under the writer lock: changed files, index, HEAD and outputs are neither failure evidence nor admission. Missing history, uncertain completed effects, an uncertain review invocation, or a known live writer stops only that unsafe continuation. For an interrupted unfinished task, only its previously recorded source paths and generated-artifact facts may be reused for the next actual edit or selective cleanup; unknown bytes remain preserved and never become an admission test. In a resumed direct run, re-establish applicable accepted-decision authority
from supplied constraints or the discovered current records; retain their outcomes, explicit mechanism
constraints and source links in the resumed worker and review briefs rather than relying on a prior
read claim. Inspect a failed run and its invocation; unknown cause stops blind retries.
Preserve partial and unrelated work. A failed API/tool operation is not permanent launch poison.
Before a new task, inspect conflicting writers and actual files; do not adopt unknown work,
replay uncertain external effects, kill unrelated processes or infer liveness from old SQL rows.
Historical graph/SDK/Git intents remain untouched, not converted to successful completion.

## Execute and Integrate

The runner retains initial history for reporting but never uses HEAD, index, dirty paths or filesystem changes as continuation admission. It never adopts or commits unknown work.
Dependency-ready tasks run sequentially by default using ordinary SDK read/search/edit/write/command tools. Explicit owner direction may authorize path-disjoint workers in one checkout; coordinate overlapping or uncertain ownership, and quiesce sibling mutations during shared checks and focused Git checkpoints.
Its task brief carries applicable accepted outcomes, explicit mechanism constraints and source links;
those complement rather than replace task requirements or existing execution authority. Harmless
read/argument/edit errors can be corrected in the same conversation. SDK automatic compaction
and output continuation remain normal behavior, not fatal workflow conditions. No arbitrary workflow
size caps, deadlines, lifetime quotas or repair budgets. Coordinator recovery selects a cause-specific
next action; it is not an automatic retry loop. The narrow exception is a durable per-task,
per-exact-worker-session allowance of the initial dispatch plus two further worker calls; it includes
check/checkpoint corrections and survives reopen, but does not apply to reviewer/fixer lifecycle calls.
Do not autonomously loop expensive failed runs.

Project check commands are optional; run specified checks and report their actual outcomes with
no universal collection-count/receipt format. A nonzero required command retains its exact command, exit and output as a failed attempt and returns it to the live or compatible same-task worker with its ordinary corrective tools. The worker makes a reasoned safe scoped source/setup correction or reports the actual blocker; the runner reruns affected required commands and never checkpoints before they pass. This is not cross-task reuse, a post-review round, a skip, or an unchanged-command spin. A saved worker may enter the private same-run reuse registry only after idle settlement, real required passes, and its focused checkpoint; corrective prompts remain in that same task context, and failed/unsettled sessions are never candidates for another task. A failed check is not passed. At an actual edit or destructive
cleanup, preserve pre-existing/unknown bytes; never adopt them. Optional `owned_paths` limits source edits;
explicit task edit selections determine checkpoint paths. An optional task `handoff_paths` list transfers only
explicitly authorized exact pre-existing dirty regular files: the runner preserves and rechecks their starting
bytes at claim before the intended edit and focused checkpoint. A resumed task keeps an already claimed
exact transfer rather than resnapshotting its intended edit or demanding a second edit. It is not an `owned_paths` extension—directory,
glob, or broad path coverage never authorizes adoption. A missing, changed, symlinked, or unapproved target
stops that claim with its filename, operation, and corrective action. Optional `generated_outputs` guides selective
known-artifact regeneration/cleanup only: it is not an allowlist, registration, permission prerequisite or
commit target. New, ignored, Git-visible, deleted or undeclared output never blocks commands or checks.
The SDK is an instruction-managed coding tool, not an adversarial filesystem/command sandbox.

Inspect the actual diff and preserve unrelated staged/unstaged/untracked work. The runner creates
one focused verified owned-path checkpoint per implementation/repair task before subsequent mutation or handoff.
It uses explicit paths and normal Git hooks/signing; failed hooks/signing, whitespace, source, or ownership errors return their actual cause to the same task for safe correction; ownership conflict blocks the affected checkpoint. Then rerun affected required checks and retry normally—never configure around them. After a reported-failed or interrupted commit, reconcile that operation's selected paths, attempted parent, and actual commit before retry; retain a matching SHA without recommit. An unsafe/out-of-scope action or unrecoverable signing/authority issue reports its exact blocker. No skip/defer, No-Git fallback, broad staging, reset,
cleanup or history rewrite. Read-only/no-change makes no empty commit. No extra evidence-only checkpoint.
Dependencies release after the producer's real focused checkpoint, not an approval envelope.
Never blindly replay a Git commit after interruption; inspect the actual resulting commit first.
See the canonical [task-commit contract](../memory-handling/references/task-commit-contract.md).
Planning/standalone/bootstrap writers retain their existing checkpoint duties.

## Review and Acceptance

After task checkpoints, use a fresh independent read/search-only reviewer context. Treat a routine
reviewer early return or evidence gap as a diagnosis/recovery event, not completion or an owner-debugging
request: inspect the review invocation, retained task/check evidence, scope, and effects; investigate
within authority; and use the supported targeted resume or evidence-only reassessment path when its
requirements hold. Do not repeat an unchanged expensive failed review. Unknown cause, target drift, or
an actual manual/paid/security/data/external gate stops only the affected continuation with the exact
operation and corrective action; unrelated safe work continues. Initial review examines the original `review_base..actual_head` full diff and explicitly records examined/passing coverage alongside actionable findings and remaining coverage gaps. Each follow-up independently reviews the actual delta from the prior reviewed head plus affected interactions, receiving that prior outcome. Carry forward still-valid unaffected coverage instead of rereviewing the original work wholesale; explain and revisit conclusions invalidated by repairs. Return updated cumulative coverage, unresolved findings and gaps. Completion requires valid retained coverage plus successful repair review; a focused fix review cannot certify unchecked original work. Historical outcomes without explicit coverage supply a visible gap, not invented passing areas; existing historical records remain unchanged. On explicit resume only, `owner-pair-v1` also permits one evidence reassessment after the latest settled findings-free evidence/coverage rejection at the original reviewed HEAD, or across this run's directly-following successful non-no-change metrics commit. For the exception, use the latest retained artifact-finalization outcome, skipping only exact `not_created` reports with no other facts; a resume with no new artifact does not erase earlier commit evidence. Failed, malformed or conflicting outcomes still block. The finalizer status must be `committed` or `committed_after_reported_error`, its SHA=current HEAD, parent=reviewed head and path=this run's exact artifact, with actual Git verifying a single parent and exact changed path. Mismatches stop dispatch for inspection; completion records the reviewed application SHA, not metrics HEAD. In either case: the coordinator first retains a substantive targeted diagnosis or newly applicable retained evidence, then a fresh reviewer reassesses only outstanding gaps and affected conclusions. It preserves the rejection, range, checkpoints and unaffected coverage; no fixer, task replay, empty commit, changed-target refresh, or replacement verdict is allowed. Unchanged handoff, uncertainty, drift, failed/missing required checks, or remaining gaps stops it. Remaining evidence gaps end that explicit resume after one reassessment; a later resume requires an improved diagnosis or evidence, not the same basis under a new rejecting execution ID. Initial and follow-up reviewer briefs separately include private completed-task worker-reported returns with task ID and result checkpoint; missing or unusable historical returns are unavailable, and unsuccessful diagnostics are not completed acceptance. These returns are not verified checks or Git facts and must not enter safe projections or review references. The existing evidence digest includes applicable returns, retaining the historical check-only value when none are usable; do not backfill historical references. Brief the reviewer with actual task/repair checkpoints verified against Git commits, parents and changed paths; a no-change checkpoint claims no commit changes, not an unrelated HEAD. Keep intervening commits as unrelated/unattributed integration context and state missing/ambiguous attribution rather than inferring ownership. The reviewer must not reject unrelated context solely for task-path scope or certify it as delivery: causal cross-commit integration defects remain blockers, while independently unrelated defects report ownership/repair limits without expanding fixer authority. A findings-free approval with explicit passing coverage and no coverage gaps completes immediately. New runs retain `owner-pair-v1` before dependent work: the first actionable rejection gets the existing scoped repair/checkpoint and a fresh cumulative repair review. Routine repairs within the assigned scope are approved by default at every round. For each later actionable rejection, retain or reuse its exact grant and assigned fixer/fresh reviewer. Do not ask about the round. Ask only about a specific effect that needs separate authority. Material scope, paid, security, data, external, uncertain, and target-drift cases remain blocked or owner-gated. Malformed, nonactionable, uncertain, failed, or target-drifted stages stop with retained work and never gain a replacement pair. The existing `fixer` history role records a configured-reviewer-model correction, not a task-worker agent; repair preserves original scope and never independently accepts delivery. Historical runs without policy retain the old two-review/one-fixer limit. Resume selects the last eligible persisted stage, reuses a completed exact verdict/head without another call, and never replays uncertain invocations or commits. Assigned-repair recovery may dispatch a provably not-started reserved fixer once or continue a returned repair's local checks/checkpoint without another fixer call. Explicit resume of a settled unsuccessful fixer first inspects its diagnostic and verifies retained HEAD, exact claimed source/artifact working bytes and file modes, and operation-local selected-path Git index entries, independently of Git clean-filter normalization; its same-assignment corrective brief carries the failed call and partial diff for targeted diagnosis/correction before editing, not an unchanged retry or a routine human-debugging question. A later returned call takes precedence over historical failures, so interrupted local checks/checkpoint work is reconciled without repeating the provider call. Restoring uncommitted ownership from returned-call or passed-check facts verifies retained exact source/artifact working bytes, file modes, and selected-path Git index entries, not only Git-normalized blobs; missing historical facts stop that operation without replay or adoption. Missing facts or target/source/index drift stops the affected continuation and preserves staged and working bytes; earlier historical gaps are not backfilled. Retain matching checkpoint SHA/parent/content facts; missing or uncertain effects stop for inspection. Dispatch validates the exact causal grant/reservation, not a numeric round allowance. Findings start with a `path:line` or `path:start-end` location, then ` - defect`, with impact/basis in ordinary prose; further ranges or files belong to that prose, and no literal basis suffix is required.

## Runner-configured worker role

Do NOT launch this CLI recursively, delegate, stage/commit or manage workflow state.
Implement only the selected task with normal SDK tools; prefer edit/write for file changes. Files that a bash
command creates, changes or deletes in the task's scope are also checkpointed. Correct ordinary scoped technical errors in the
same conversation, including isolated test/server and necessary local setup issues. Preserve unrelated
work; use `ask_owner` only for product decisions, substantial complexity increases, separately scoped
paid usage, or actions outside authority. Authority never proves a check passed. Leave the independent
review read-only in a fresh context.

## Maintaining this contract

Operative runtime instructions supersede older graph/custody/evidence eligibility mandates.
Historical plans/specs/approvals remain historical, not a launch checklist. Keep global assets
portable and consent boundaries intact. In Paseo, changed global skills/prompts require a fresh-session
handoff verifying checkout, revision, current approval and loaded capabilities; never ask the owner to
run `/reload` or automatically reload/restart. Elsewhere follow the host's normal activation guidance.
