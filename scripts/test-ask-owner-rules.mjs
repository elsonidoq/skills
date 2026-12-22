// Offline test of runtime/pi-extensions/ask-owner-rules.js with fake pi events.
import assert from 'node:assert/strict';
import path from 'node:path';
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';

const dir = path.resolve('runtime/pi-extensions');
const mod = await import(pathToFileURL(path.join(dir, 'ask-owner-rules.js')).href);
const rulesText = fs.readFileSync(path.join(dir, 'ask-owner-rules.md'), 'utf8').trim();

const handlers = {};
mod.default({on: (name, fn) => { handlers[name] = fn; }});

// Sessions with ask_user: full rules as a system-prompt section, pointer replaces guidelines.
const opts = {selectedTools: ['ask_user'], toolGuidelines: {ask_user: ['pass context']}, promptGuidelines: [], sections: {}};
handlers.before_agent_start({systemPromptOptions: opts});
assert.equal(opts.sections[mod.SECTION], rulesText);
assert.match(mod.SECTION, /^[a-z][a-z0-9_-]*$/);
assert.deepEqual(opts.toolGuidelines.ask_user, [mod.POINTER]);

// Sessions without ask_user (for example subagents): nothing changes.
const noTool = {selectedTools: ['bash'], toolGuidelines: {}, promptGuidelines: ['x'], sections: {}};
handlers.before_agent_start({systemPromptOptions: noTool});
assert.deepEqual(noTool, {selectedTools: ['bash'], toolGuidelines: {}, promptGuidelines: ['x'], sections: {}});

// Every ask_user call passes, with free-form on and inline display; other tools untouched.
const event = {toolName: 'ask_user', input: {question: 'Q?', allowFreeform: false}};
assert.equal(handlers.tool_call(event), undefined);
assert.equal(event.input.allowFreeform, true);
assert.equal(event.input.displayMode, 'inline');
// Session unreadable: a call with context also passes.
assert.equal(handlers.tool_call({toolName: 'ask_user', input: {question: 'Q?', context: 'C'}}), undefined);
// The assistant message that carries the call must have visible text; thinking does not count.
const msg = (content) => ({type: 'message', message: {role: 'assistant', content}});
const call = (id) => ({type: 'toolCall', id, name: 'ask_user', arguments: {}});
const ctxOf = (branch) => ({sessionManager: {getBranch: () => branch}});
const ask = (branch, extra = {}) => {
  const ev = {toolName: 'ask_user', toolCallId: 'c1', input: {question: 'Q?', allowFreeform: false}, ...extra};
  return {ev, result: handlers.tool_call(ev, ctxOf(branch))};
};
const earlierText = msg([{type: 'text', text: 'Earlier explanation'}, {type: 'toolCall', id: 'c0', name: 'bash'}]);
for (const content of [
  [call('c1')],
  [{type: 'text', text: ' \n '}, call('c1')],
  [{type: 'thinking', thinking: 'Explanation'}, {type: 'thinking', thinking: 'More'}, call('c1')],
]) {
  const {ev, result} = ask([earlierText, msg(content)]);
  assert.equal(result.block, true);
  assert.match(result.reason, /not shown to the owner.*Thinking is not visible.*ask_user again.*`context`/s);
  assert.equal(ev.input.allowFreeform, false);
  // Same message with the explanation in context (empty context does not count): allowed.
  assert.equal(ask([earlierText, msg(content)], {input: {question: 'Q?', context: '  '}}).result.block, true);
  const withCtx = ask([earlierText, msg(content)], {input: {question: 'Q?', context: 'Explanation', allowFreeform: false}});
  assert.equal(withCtx.result, undefined);
  assert.equal(withCtx.ev.input.allowFreeform, true);
  assert.equal(withCtx.ev.input.context, 'Explanation');
}
const visible = ask([msg([{type: 'thinking', thinking: 'x'}, {type: 'text', text: 'Explanation'}, call('c1')])]);
assert.equal(visible.result, undefined);
assert.equal(visible.ev.input.allowFreeform, true);
assert.equal(visible.ev.input.displayMode, 'inline');
// Later sibling tool results do not hide the carrying message.
assert.equal(ask([msg([{type: 'text', text: 'E'}, call('c1')]), {type: 'message', message: {role: 'toolResult', toolCallId: 'c2'}}]).result, undefined);
// A call made by another tool is checked against the message with the outermost model call.
assert.equal(ask([msg([call('p1')])], {toolCallId: 'p1/1/2', parentToolCallId: 'p1/1'}).result.block, true);
assert.equal(ask([msg([{type: 'text', text: 'E'}, call('p1')])], {toolCallId: 'p1/1', parentToolCallId: 'p1'}).result, undefined);
// Session data unavailable or unexpected: allow, never throw.
for (const ctx of [undefined, {}, {sessionManager: {}}, {sessionManager: {getBranch: () => { throw new Error('x'); }}},
  {sessionManager: {getBranch: () => [null, {type: 'message'}, msg('bad')]}}]) {
  assert.equal(handlers.tool_call({toolName: 'ask_user', toolCallId: 'c1', input: {question: 'Q?'}}, ctx), undefined);
}
assert.equal(ask([msg([call('other')])]).result, undefined);
// Visible text and context: stopped, and the text is returned for the formatted reply.
const both = ask([msg([{type: 'text', text: 'E'}, call('c1')])], {input: {question: 'Q?', context: 'Long **explanation**'}}).result;
assert.equal(both.block, true);
assert.match(both.reason, /without formatting[\s\S]*formatted reply text[\s\S]*Long \*\*explanation\*\*$/);

const bash = {toolName: 'bash', input: {command: 'ls'}};
handlers.tool_call(bash);
assert.deepEqual(bash.input, {command: 'ls'});

// Results: a note only after a dismissal.
assert.equal(handlers.tool_result({toolName: 'ask_user', content: [{type: 'text', text: 'A'}], details: {cancelled: false}}), undefined);
const dismissed = handlers.tool_result({toolName: 'ask_user', content: [{type: 'text', text: 'User cancelled the question'}], details: {cancelled: true}});
assert.match(dismissed.content.at(-1).text, /Do not assume an answer.*Wait.*ask again/s);

// install.sh links the extension and filters only the pi-ask-user skill (idempotent).
import os from 'node:os';
import {execFileSync} from 'node:child_process';
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'ask-owner-rules-'));
try {
  const suite = path.join(temp, 'suite');
  for (const d of ['scripts', 'roles', 'skills', 'docs', 'runtime/pi-extensions']) fs.mkdirSync(path.join(suite, d), {recursive: true});
  for (const s of ['install.sh', 'install-links.py']) fs.copyFileSync(path.resolve('scripts', s), path.join(suite, 'scripts', s));
  for (const r of ['coherence-producer', 'coherence-reviewer']) fs.copyFileSync(path.resolve('roles', `${r}.md`), path.join(suite, 'roles', `${r}.md`));
  fs.copyFileSync(path.join(dir, 'ask-owner-rules.js'), path.join(suite, 'runtime/pi-extensions/ask-owner-rules.js'));
  fs.writeFileSync(path.join(suite, 'docs/best_practices_spec_driven_development.md'), 'fixture');
  fs.writeFileSync(path.join(suite, 'scripts/check-skills-lint.sh'), '#!/bin/sh\nexit 0\n', {mode: 0o755});
  const bin = path.join(temp, 'bin');
  fs.mkdirSync(bin);
  fs.writeFileSync(path.join(bin, 'pi'), '#!/bin/sh\nprintf "pi-subagents pi-ask-user\\n"\n', {mode: 0o755});
  const home = path.join(temp, 'home');
  const agentDir = path.join(home, '.pi/agent');
  fs.mkdirSync(agentDir, {recursive: true});
  const settingsPath = path.join(agentDir, 'settings.json');
  fs.writeFileSync(settingsPath, JSON.stringify({theme: 'dark', packages: ['npm:pi-subagents@1', 'npm:pi-ask-user@0.15.1']}));
  const env = {...process.env, HOME: home, PI_CODING_AGENT_DIR: agentDir, PATH: `${bin}:${process.env.PATH}`};
  const install = () => execFileSync('bash', [path.join(suite, 'scripts/install.sh')], {env, stdio: 'pipe'});
  install(); install();
  const link = path.join(agentDir, 'extensions/ask-owner-rules.js');
  assert.equal(fs.readlinkSync(link), path.join(suite, 'runtime/pi-extensions/ask-owner-rules.js'));
  assert.deepEqual(JSON.parse(fs.readFileSync(settingsPath, 'utf8')).packages,
    ['npm:pi-subagents@1', {source: 'npm:pi-ask-user@0.15.1', skills: []}]);
  fs.unlinkSync(link); fs.writeFileSync(link, 'foreign');
  assert.throws(install);
  assert.equal(fs.readFileSync(link, 'utf8'), 'foreign');
} finally {
  fs.rmSync(temp, {recursive: true, force: true});
}

console.log('ask-owner-rules: OK');
