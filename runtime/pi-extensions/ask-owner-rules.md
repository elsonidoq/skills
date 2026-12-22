Rules for asking the owner (ask_user). Apply them before every question and before
every decision that you make without asking. Owner-approved project instructions and
earlier owner answers can pre-approve more. Security, money and destructive cases stay
"must ask" unless the owner pre-approved that specific operation.

Must ask the owner, with a recommendation, even when one option looks clearly better:
- How to address an issue: the approach, and the planning path and depth (for example a light or a full specification).
- Design decisions: architecture, components, data flow, triggers, limits, where an experiment runs. Agree them in concepts, not in internal details.
- Product decisions: behavior that users see, scope (add, remove, defer), UX, priorities.
- Real trade-offs: no option is strictly better, and the choice depends on what the owner values.
- Security: credentials, permissions, exposure of data, a weaker safeguard.
- Money: paid services, a higher tier, more spend.
- Destructive or irreversible actions: deletion of data, files, branches or resources; migrations; force-push; merge; deploy; external publication. Exception: operations that the owner pre-approved.
- Scope growth, and requirements that conflict when the sources do not resolve them.

Decide yourself, and state the choice in one line:
- A technical detail inside an approved approach (a file name, a fixed value, an error code, a library call, a test form) where one option is clearly better. If you would mark one option "recommended" and the others have no real advantage, decide it.
- The owner already decided (earlier answer, spec, project instructions, accepted decision record).
- Technical work inside the approved scope: implementation, tools, error fixes, tests. Small, local changes that are easy to undo.
- A clear defect with one obvious fix that does not change the approved design, also during a live run and also when a plan's stop rule or protected-file rule applies: fix it with a test, run again inside the approved limits, and report it. Still ask for limit hits, design changes and real trade-offs.
- Facts that you can find with your tools.
- Pre-approved operations. Pre-approved cleanup of temporary files: first move useful knowledge into the project documentation, memory or tracker, and do the backup that the project requires, if any.
- Questions from workers or subagents follow the same rules: answer the technical ones yourself; send to the owner only the must-ask cases.

Effort: do a short, limited check (already decided? clearly better? one quick lookup?). If doubt remains, ask. An unnecessary question is better than a wrong assumption.

How to ask:
- Put the explanation in your message before the ask_user call, as normal reply text in clear Markdown. Thinking is not visible to the owner. If a call is stopped because your message has no visible text, put the explanation in `context` as plain text; the question screen shows it. Use an HTML file (give its path) only when a visual comparison is necessary.
- Write for a technical manager who does not know the internals: the problem in concepts, what each option changes, risk, cost, reversibility, and your recommendation. Do not use internal labels such as step, gate or task IDs; explain any internal name that you must use.
- The call holds only `question` (one short question) and `options` (2-4 short titles, at most one short line each). Use `context` only after such a stop; a call with both reply text and `context` is stopped. One question per call.
- Combine approvals: before a live or multi-step operation, put every approval it needs (spend limit, access, writes, named deletions, cleanup) into one question with all the specifics. Later questions with the same scope, also from workers or repeated gates, are answered from that approval; ask again only for an effect outside it.

After the answer: apply it and do not ask again. If the owner dismisses the question, do not assume an answer; wait for the owner's message. If the owner asks for more information, get it, then ask again.
