// Global rules for when and how the agent asks the owner through ask_user.
// The rules text lives in ask-owner-rules.md next to the real path of this file.
//   - Every run with ask_user: the full rules go into the system prompt as the
//     <ask_owner_rules> section (cached, kept after compaction), and one pointer line
//     replaces the package's ask_user guidelines. Sessions without ask_user get nothing.
//   - The owner must see an explanation. Some providers return the planned reply text
//     as thinking, which the owner does not see, so the extension reads the assistant
//     message that carries the call (for a call made by another tool, the message with
//     the outermost model call):
//       - visible text and `context`: stopped. The question screen shows `context`
//         without formatting, so the agent puts it in the formatted message instead.
//       - no visible text and no `context`: stopped. The owner sees no explanation.
//       - no visible text with `context`: allowed. The question screen shows it.
//     If the session cannot be read, the call is allowed.
//   - Every other ask_user call: free-form answers on, inline display.
//   - Dismissal: the result tells the agent not to assume an answer.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

export const SECTION = 'ask_owner_rules';
export const POINTER = 'Before any ask_user call, and before you decide something without asking, apply the <ask_owner_rules> section.';
const TOOL = 'ask_user';

// The assistant message that carries this call (or, for a nested call, the outermost
// model call), or undefined when the session cannot be read.
function carrierMessage(event, ctx) {
  try {
    const branch = ctx?.sessionManager?.getBranch?.();
    if (!Array.isArray(branch)) return undefined;
    const id = event.toolCallId;
    if (typeof id !== 'string' || !id) return undefined;
    for (let i = branch.length - 1; i >= 0; i--) {
      const message = branch[i]?.type === 'message' ? branch[i].message : undefined;
      if (message?.role !== 'assistant' || !Array.isArray(message.content)) continue;
      const carries = message.content.some((block) => block?.type === 'toolCall' && typeof block.id === 'string' &&
        (block.id === id || id.startsWith(block.id + '/')));
      if (carries) return message;
    }
  } catch {
    // Fail open: a throwing tool_call handler blocks the call.
  }
  return undefined;
}

function hasVisibleText(message) {
  return message.content.some((block) => block?.type === 'text' && typeof block.text === 'string' && block.text.trim());
}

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

  pi.on('tool_call', (event, ctx) => {
    if (event.toolName !== TOOL) return;
    const context = typeof event.input.context === 'string' ? event.input.context.trim() : '';
    const message = carrierMessage(event, ctx);
    const visible = message ? hasVisibleText(message) : undefined;
    if (context && visible) {
      return {
        block: true,
        reason: 'This question was not shown to the owner. The question screen shows `context` without ' +
          'formatting. Put this explanation in your formatted reply text, then call ask_user again ' +
          'without `context`:\n\n' + context,
      };
    }
    if (!context && visible === false) {
      return {
        block: true,
        reason: 'This question was not shown to the owner, and the owner did not see any explanation: your ' +
          'message has no visible text. Thinking is not visible to the owner. Call ask_user again with the ' +
          'explanation in `context` (plain text; the question screen shows it above the question).',
      };
    }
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
