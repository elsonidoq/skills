// Global rules for when and how the agent asks the owner through ask_user.
// The rules text lives in ask-owner-rules.md next to the real path of this file.
//   - Every run with ask_user: the full rules go into the system prompt as the
//     <ask_owner_rules> section (cached, kept after compaction), and one pointer line
//     replaces the package's ask_user guidelines. Sessions without ask_user get nothing.
//   - Every ask_user call: free-form answers on, inline display.
//   - Dismissal: the result tells the agent not to assume an answer.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

export const SECTION = 'ask_owner_rules';
export const POINTER = 'Before any ask_user call, and before you decide something without asking, apply the <ask_owner_rules> section.';
const TOOL = 'ask_user';

function defaultRulesPath() {
  return path.join(path.dirname(fs.realpathSync(fileURLToPath(import.meta.url))), 'ask-owner-rules.md');
}

export default function askOwnerRules(pi, {rulesPath = defaultRulesPath()} = {}) {
  pi.on('before_agent_start', (event) => {
    const options = event.systemPromptOptions;
    if (!options || !(options.selectedTools ?? []).includes(TOOL)) return;
    options.sections = options.sections ?? {};
    options.sections[SECTION] = fs.readFileSync(rulesPath, 'utf8').trim();
    options.toolGuidelines = options.toolGuidelines ?? {};
    options.toolGuidelines[TOOL] = [POINTER];
  });

  pi.on('tool_call', (event) => {
    if (event.toolName !== TOOL) return;
    event.input.allowFreeform = true;
    event.input.displayMode = 'inline';
  });

  pi.on('tool_result', (event) => {
    if (event.toolName !== TOOL || event.isError || !event.details?.cancelled) return;
    const note = 'The owner dismissed the question. Do not assume an answer. Wait for the owner\'s message; ' +
      'if it asks for more information, get it, then ask again.';
    return {content: [...(event.content ?? []), {type: 'text', text: note}]};
  });
}
