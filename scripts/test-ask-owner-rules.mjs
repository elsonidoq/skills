// Offline test of runtime/pi-extensions/ask-owner-rules.js with fake pi events.
import assert from 'node:assert/strict';
import path from 'node:path';
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';

const dir = path.resolve('runtime/pi-extensions');
const mod = await import(pathToFileURL(path.join(dir, 'ask-owner-rules.js')).href);
const rulesText = fs.readFileSync(path.join(dir, 'ask-owner-rules.md'), 'utf8');

const handlers = {};
mod.default({on: (name, fn) => { handlers[name] = fn; }});

// Reminder replaces ask_user guidelines when the tool is active.
const bullets = mod.reminderBullets(rulesText);
assert(bullets.length >= 5 && bullets.length <= 10, `reminder bullets: ${bullets.length}`);
const opts = {selectedTools: ['ask_user'], toolGuidelines: {ask_user: ['pass context']}, promptGuidelines: []};
handlers.before_agent_start({systemPromptOptions: opts});
assert.deepEqual(opts.toolGuidelines.ask_user, bullets);
const noTool = {selectedTools: ['bash'], toolGuidelines: {}, promptGuidelines: ['x']};
handlers.before_agent_start({systemPromptOptions: noTool});
assert.deepEqual(noTool, {selectedTools: ['bash'], toolGuidelines: {}, promptGuidelines: ['x']});

const call = (entries) => {
  const event = {toolName: 'ask_user', input: {question: 'Q?', allowFreeform: false}};
  const result = handlers.tool_call(event, {sessionManager: {buildContextEntries: () => entries}});
  return {event, result};
};
const blockedEntry = (reason) => ({type: 'message', message: {role: 'toolResult', toolName: 'ask_user',
  isError: true, content: [{type: 'text', text: reason}]}});

// First call (new session, or after compaction removed the rules): blocked with full rules.
const first = call([{type: 'message', message: {role: 'user', content: 'hi'}}]);
assert.equal(first.result.block, true);
assert(first.result.reason.startsWith(mod.MARKER));
assert(first.result.reason.includes('## Ask the owner (must ask)'));

// The marker text inside other output (a file read, grep) does not count.
const readOutput = {type: 'message', message: {role: 'toolResult', toolName: 'read',
  content: [{type: 'text', text: first.result.reason}]}};
assert.equal(call([readOutput]).result.block, true);

// Later call, full rules in context: passes, free-form on, inline.
const later = call([blockedEntry(first.result.reason)]);
assert.equal(later.result, undefined);
assert.equal(later.event.input.allowFreeform, true);
assert.equal(later.event.input.displayMode, 'inline');

// After compaction the old result is gone from context entries: blocked again.
const compacted = call([{type: 'compaction', summary: 'earlier work'}]);
assert.equal(compacted.result.block, true);

// Other tools are not affected.
assert.equal(handlers.tool_call({toolName: 'bash', input: {}}, {sessionManager: {buildContextEntries: () => []}}), undefined);

// Results: pointer after an answer; wait instruction after a dismissal.
const answered = handlers.tool_result({toolName: 'ask_user', content: [{type: 'text', text: 'A'}], details: {cancelled: false}});
assert.match(answered.content.at(-1).text, /full rules/);
const dismissed = handlers.tool_result({toolName: 'ask_user', content: [{type: 'text', text: 'User cancelled the question'}], details: {cancelled: true}});
assert.match(dismissed.content.at(-1).text, /Do not assume an answer.*wait.*ask again/s);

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
