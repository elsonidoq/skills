// Global rules for when and how the agent asks the owner through ask_user.
// The rules text lives in ask-owner-rules.md next to the real path of this file.
//   - Every run with ask_user: the "Reminder" section replaces the ask_user prompt guidelines.
//   - First ask_user call while the full rules are not in the context (new session or
//     after compaction; a resumed session keeps them): block it and return the full rules.
//   - Sessions without ask_user get nothing (for example subagents).
//   - Later calls: free-form answers on, inline display, short pointer in the result.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

export const MARKER = '[ask-owner-rules: full rules]';
const TOOL = 'ask_user';

function defaultRulesPath() {
  return path.join(path.dirname(fs.realpathSync(fileURLToPath(import.meta.url))), 'ask-owner-rules.md');
}

export function reminderBullets(text) {
  const match = text.match(/^## Reminder\s*$([\s\S]*?)(?=^## )/m);
  if (!match) return [];
  return match[1].split('\n').filter((l) => l.startsWith('- ')).map((l) => l.slice(2).trim());
}

// Only a blocked ask_user result that starts with the marker counts; file reads or
// grep output that contain the marker text do not.
export function fullRulesInContext(entries) {
  return entries.some(({message}) => message?.role === 'toolResult' && message.toolName === TOOL &&
    (message.content ?? []).some((c) => typeof c.text === 'string' && c.text.startsWith(MARKER)));
}

export default function askOwnerRules(pi, {rulesPath = defaultRulesPath()} = {}) {
  const readRules = () => fs.readFileSync(rulesPath, 'utf8');

  pi.on('before_agent_start', (event) => {
    const options = event.systemPromptOptions;
    if (!options || !(options.selectedTools ?? []).includes(TOOL)) return;
    const bullets = reminderBullets(readRules());
    if (bullets.length === 0) return;
    options.toolGuidelines = options.toolGuidelines ?? {};
    options.toolGuidelines[TOOL] = bullets;
  });

  pi.on('tool_call', (event, ctx) => {
    if (event.toolName !== TOOL) return;
    if (!fullRulesInContext(ctx.sessionManager.buildContextEntries())) {
      return {
        block: true,
        reason: `${MARKER}\nThis question was not shown to the owner. Read these rules first. ` +
          'If the question still needs the owner, put the explanation in your message, ' +
          'then call ask_user again with only the question and short options. ' +
          'If the rules say you decide, decide and state the choice in one line.\n\n' + readRules(),
      };
    }
    event.input.allowFreeform = true;
    event.input.displayMode = 'inline';
  });

  pi.on('tool_result', (event) => {
    if (event.toolName !== TOOL || event.isError) return;
    const note = event.details?.cancelled
      ? 'The owner dismissed the question. Do not assume an answer. Stop and wait for the owner\'s message; ' +
        'if it asks for more information, get it, then ask again.'
      : 'Reminder: the full rules for asking the owner are earlier in this conversation ' +
        '(the result of the first ask_user call). '+
        'If the answer asks for more information, get it and ask again.';
    return {content: [...(event.content ?? []), {type: 'text', text: note}]};
  });
}
