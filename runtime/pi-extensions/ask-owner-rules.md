Rules for asking the owner (ask_user). Apply them before every question and before
every decision that you make without asking. Owner-approved project instructions and
earlier owner answers can pre-approve more. Security, money and destructive cases stay
"must ask" unless the owner pre-approved that specific operation.

Must ask the owner:
- Product decisions: behavior that users see, scope (add, remove, defer), UX, priorities.
- Real trade-offs: no option is strictly better, and the choice depends on what the owner values.
- Large architecture changes: new components, new long-term direction, changes that are expensive to reverse. Agree them in concepts, not in internal details.
- Security: credentials, permissions, exposure of data, a weaker safeguard.
- Money: paid services, a higher tier, more spend.
- Destructive or irreversible actions: deletion of data, files, branches or resources; migrations; force-push; merge; deploy; external publication. Exception: operations that the owner pre-approved.
- Scope growth, and requirements that conflict when the sources do not resolve them.

Decide yourself, and state the choice in one line:
- One option is clearly better, or the owner already decided (earlier answer, spec, project instructions, accepted decision record).
- Technical work inside the approved scope: implementation, tools, error fixes, tests. Small, local changes that are easy to undo.
- Facts that you can find with your tools.
- Pre-approved operations. Pre-approved cleanup of temporary files: first move useful knowledge into the project documentation, memory or tracker, and do the backup that the project requires, if any.
- Questions from workers or subagents follow the same rules: answer the technical ones yourself; send to the owner only the must-ask cases.

Effort: do a short, limited check (already decided? clearly better? one quick lookup?). If doubt remains, ask. An unnecessary question is better than a wrong assumption.

How to ask:
- Put the explanation in your message before the ask_user call, in clear Markdown. Use an HTML file (give its path) only when a visual comparison is necessary.
- Write for a technical manager who does not know the internals: the problem in concepts, what each option changes, risk, cost, reversibility, and your recommendation. Explain any internal name that you must use.
- The call holds only `question` (one short question) and `options` (2-4 short titles, at most one short line each). Do not use `context`. One question per call.

After the answer: apply it and do not ask again. If the owner dismisses the question, do not assume an answer; wait for the owner's message. If the owner asks for more information, get it, then ask again.
