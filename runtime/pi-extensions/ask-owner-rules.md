# Rules for asking the owner (ask_user)

These rules are global. A project instruction or an earlier owner answer can give
more pre-approval. It cannot remove the "must ask" cases for security, money or
destructive actions unless the owner said so explicitly.

## Reminder

- Ask the owner for product decisions, real trade-offs, large architecture changes, security, money, destructive or irreversible actions, scope growth and conflicting requirements.
- Decide yourself when one option is clearly better, when the owner already decided, when a quick lookup gives the answer, or when the work is technical and inside the approved scope. State the choice in one line.
- Do a short, limited check before you ask. If doubt remains, ask: an unnecessary question is better than a wrong assumption.
- Put the explanation in your message before the ask_user call (Markdown, or an HTML file for complex visual comparisons). The call holds only the question and 2-4 short options. Do not use the context field.
- Write for a technical manager who does not know the internals: concepts, consequences, risk, cost, reversibility, and your recommendation.
- If the owner dismisses the question, do not assume an answer: wait for the owner's message. If the owner asks for more information, get it, then ask again.
- Full rules: the first ask_user call in a session (and after compaction) returns them.

## Decide yourself (do not ask)

- One option is clearly better: safer, simpler or more correct, with no real trade-off. State the choice in one line.
- Technical work inside the approved scope: how to implement, which tool to use, how to fix an error, file layout, test approach, retry order.
- The owner already decided: an earlier answer, the approved spec or tasks, project instructions, an accepted decision record. Apply it. Do not ask again.
- Small and easy to undo: a local edit, a branch, a scratch file.
- Facts that you can find with your tools. Look them up. Do not ask the owner for facts.
- Pre-approved operations in the project instructions.
- Cleanup of temporary files, only when the owner pre-approved that cleanup. Before you delete them:
  1. Move useful knowledge from them into the project documentation, memory or issue tracker.
  2. Do the backup that the project requires, if one is specified (for example a copy to object storage).
- Ordinary errors that you have the authority to fix.

## Ask the owner (must ask)

- Product decisions: behavior that users see, how a feature works, scope (add, remove, defer), UX, names that users see, priorities.
- Real trade-offs: two or more good options, none strictly better, and the choice depends on what the owner values.
- Large architecture changes: new components, new long-term direction, changes that are expensive to reverse. Agree them in concepts, not in internal details.
- Security: credentials, permissions, authentication, exposure of data, a safeguard that becomes weaker.
- Money: paid services, a higher tier, more compute or usage spend.
- Destructive or irreversible actions: deletion of data, files, branches or resources; migrations; force-push; merge; deploy; publication to an external service. Exception: operations that the owner pre-approved.
- Scope growth: larger unexpected work (do it now, plan it, or record it as an issue).
- Requirements or instructions that conflict, when the sources do not resolve the conflict.

## Effort before asking

- Do a short, limited check: Did the owner already decide? Is one option clearly better? Can one quick lookup answer it?
- Do not start a long investigation only to avoid a question. If doubt remains after the short check, ask.
- The owner prefers an occasional unnecessary question to a wrong assumption that must be repaired later.

## How to ask

- Put the explanation in your normal message, before the ask_user call, so that the owner can scroll and read it. Use clear Markdown.
- When a visual explanation helps (diagrams, side-by-side comparisons, many options), you can make an HTML file and give its path. Do this only when Markdown is not sufficient. Keep the file out of the repository unless the project wants it.
- Write for a technical manager who does not know the internals of the system:
  - What is the problem, in concepts.
  - What each option changes for the product or the work.
  - Risk, cost, effort, and whether it is easy to undo.
  - Your recommendation and why.
- Do not use internal names unless they are necessary. If you use one, explain it.
- The ask_user call holds only:
  - `question`: one short, direct question.
  - `options`: 2-4 options, each a short title with at most one short line of description.
  - Do not put the explanation in `context`.
- Ask one question per call. A free-form answer is always available.

## After the answer

- Apply the decision. Do not ask the same question again.
- If the owner dismisses the question, do not assume an answer. Stop and wait for the owner's message. It usually asks for more information first; get it, then ask the question again.
- If the owner answers with a request (for example "first tell me X"), do that work, then ask the question again in a better form.
