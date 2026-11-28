"""Transport framing, local edit errors, current questions, and owned cancellation."""
import contextlib
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from unittest.mock import patch

from coherence_workflow.pi_adapter import PiAdapter, WaitingQuestion, parent_question, terminal_question
from coherence_workflow.store import Authority, Blocked
from coherence_workflow.trace_capture import persist_parent_events, optional_record, record_worker_question
from fixtures.support import ProjectTest


class ParentCaptureTests(ProjectTest):
    def test_reopen_duplicate_conflict_and_credential_exclusion(self):
        event = {'version': 1, 'id': 'stable', 'kind': 'owner_result', 'tool_call_id': 'one',
                 'details': {'response': {'freeform': 'ordinary wording', 'comment': 'comment'},
                             'authorization': 'CREDENTIAL-SENTINEL', 'token': 'TOKEN-SENTINEL'}}
        with Authority(self.project) as authority:
            persist_parent_events(authority.store, 'run', [event, event])
        with Authority(self.project) as authority:
            persist_parent_events(authority.store, 'run', [event])
            rows = authority.store.db.execute("SELECT details FROM execution_history WHERE kind='parent_trace'").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertNotIn('CREDENTIAL-SENTINEL', rows[0][0])
            self.assertNotIn('TOKEN-SENTINEL', rows[0][0])
            self.assertIn('ordinary wording', rows[0][0])
            self.assertEqual(json.loads(rows[0][0])['gaps'], ['credential or transport field excluded'])
            with self.assertRaisesRegex(ValueError, 'conflicting'):
                persist_parent_events(authority.store, 'run', [{**event, 'id': 'new'}, {**event, 'kind': 'gap'}])
            self.assertEqual(authority.store.db.execute("SELECT count(*) FROM execution_history WHERE kind='parent_trace'").fetchone()[0], 1)

    def test_known_bridge_token_is_excluded_even_in_text(self):
        with Authority(self.project) as authority, patch.dict(os.environ, {'COHERENCE_PARENT_BRIDGE_TOKEN': 'private-token-sentinel'}):
            persist_parent_events(authority.store, 'run', [{'version': 1, 'id': 'one', 'kind': 'owner_result',
                'content': [{'type': 'text', 'text': 'ordinary private-token-sentinel text'}]}])
            row = authority.store.db.execute("SELECT details FROM execution_history WHERE kind='parent_trace'").fetchone()[0]
            self.assertNotIn('private-token-sentinel', row)
            self.assertIn('ordinary', row)
            self.assertIn('excluded credential', row)

    def test_optional_observer_error_is_not_an_operation_error(self):
        def broken(*args): raise RuntimeError('storage failed')
        self.assertFalse(optional_record(broken, 'actual reply'))
        self.assertFalse(optional_record(None, 'actual reply'))


class SDKTransportTests(ProjectTest):
    def fixture(self, body):
        host = self.root/'offline_host.py'
        host.write_text('import json,sys\nrequest=json.loads(input())\n' + body)
        return patch('coherence_workflow.pi_adapter.host_path', return_value=host), patch.dict(
            'os.environ', {'COHERENCE_NODE': sys.executable})

    def test_pre_steering_transport_with_opt_in_host(self):
        """Frozen pre-change framing reaches the changed production host dispatcher."""
        host = Path(__file__).resolve().parents[1] / 'pi-host' / 'host.mjs'
        preload = Path(__file__).with_name('cleanup_adapter_fixture.mjs')
        env = {**os.environ, 'COHERENCE_HOST_PRELOAD': '1',
               'NODE_OPTIONS': '--import=' + str(preload),
               'PI_CODING_AGENT_DIR': str(self.root/'private-agent')}
        proc = subprocess.Popen(['node', str(host)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding='utf-8', cwd=self.project, env=env)
        try:
            # This deliberately predates sessionObservations and steering: it is
            # the original one-request/one-uncorrelated-callback transport.
            request = {'project': str(self.project), 'executor': {'provider': 'openai', 'model': 'gpt-4o-mini',
                       'effort': 'off'}, 'prompt': 'ordinary prompt', 'readOnly': False,
                       # Existing observation opt-in is deliberately not steering consent.
                       'sessionObservations': True}
            proc.stdin.write(json.dumps(request) + '\n')
            proc.stdin.flush()
            records = []
            while True:
                line = proc.stdout.readline()
                if not line:
                    self.fail('production host ended before a transport record: ' + proc.stderr.read())
                record = json.loads(line)
                records.append(record)
                if record['type'] == 'session':
                    self.assertIn('session', record)
                    self.assertEqual(record['before']['requested_assignment'], request['executor'])
                    self.assertEqual(record['before']['sdk_observed_assignment'], request['executor'])
                elif record['type'] == 'question':
                    # Original replies have no correlation wrapper.
                    self.assertNotIn('request_id', record)
                    proc.stdin.write(json.dumps({'answer': 'ordinary callback'}) + '\n')
                    proc.stdin.flush()
                elif record['type'] == 'result':
                    self.assertEqual(record['text'], 'legacy complete')
                    self.assertEqual(record['before']['requested_assignment'], request['executor'])
                    self.assertEqual(record['before']['sdk_observed_assignment'], request['executor'])
                    self.assertEqual(record['after']['requested_assignment'], request['executor'])
                    self.assertEqual(record['after']['sdk_observed_assignment'], request['executor'])
                    break
                else:
                    self.fail('unexpected legacy record: ' + repr(record))
            self.assertEqual([record['type'] for record in records], ['session', 'question', 'result'])
            self.assertEqual(proc.wait(timeout=10), 0, proc.stderr.read())
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
            proc.stdout.close()
            proc.stderr.close()

    def test_real_sdk_question_pause_reopens_saved_context(self):
        host = Path(__file__).resolve().parents[1] / 'pi-host' / 'host.mjs'
        preload = Path(__file__).parent / 'fixtures' / 'steering_adapter_fixture.mjs'
        env = {'COHERENCE_HOST_PRELOAD': '1', 'NODE_OPTIONS': '--import=' + str(preload),
               'COHERENCE_STEERING_CALLBACK': 'pause', 'PI_CODING_AGENT_DIR': str(self.root/'private-agent')}
        events = []
        adapter = PiAdapter(self.project, {'provider': 'openai', 'model': 'gpt-4o-mini', 'effort': 'off'},
                            question=lambda _: self.fail('pause must not invoke the live answer callback'),
                            observe=events.append)
        with patch('coherence_workflow.pi_adapter.host_path', return_value=host), patch.dict(os.environ, env, clear=False):
            waiting = adapter.prompt('ask before effect', pause_questions=True)
            self.assertIsInstance(waiting, WaitingQuestion)
            self.assertEqual(waiting.question, {'tool_call_id': 'callback-tool', 'question': 'fixture callback'})
            first = adapter.last_observation
            self.assertTrue(Path(waiting.session['file']).is_file())
            self.assertFalse((self.project/'steering-owned.txt').exists())
            self.assertFalse((self.project/'premature.txt').exists())
            # Pi 1.7 records never-started batch calls as "Operation aborted" errors
            # (start+end events, no execution); only a successful write is an effect.
            self.assertFalse(any(event.get('event') == 'tool_execution_end' and event.get('tool') == 'write'
                                 and not event.get('isError') for event in events))
            reopened = PiAdapter(self.project, adapter.executor)
            claims = []
            result = reopened.prompt('actual consent', saved_session=waiting.session, pause_questions=True,
                                     claim=claims.append)
            self.assertEqual(result, 'steering complete')
            self.assertEqual(claims, ['steering-owned.txt'])
            self.assertEqual((self.project/'steering-owned.txt').read_text(), 'consented\n')
            self.assertEqual(reopened.saved_session['id'], waiting.session['id'])
            self.assertNotEqual(first['after']['epoch'], reopened.last_observation['before']['epoch'])
            self.assertEqual(first['after']['counters'], reopened.last_observation['before']['counters'])
            self.assertIsNotNone(adapter.last_interval)
            self.assertIsNotNone(reopened.last_interval)

    def test_real_sdk_question_denial_has_no_effect(self):
        host = Path(__file__).resolve().parents[1] / 'pi-host' / 'host.mjs'
        preload = Path(__file__).parent / 'fixtures' / 'steering_adapter_fixture.mjs'
        env = {'COHERENCE_HOST_PRELOAD': '1', 'NODE_OPTIONS': '--import=' + str(preload),
               'COHERENCE_STEERING_CALLBACK': 'pause', 'PI_CODING_AGENT_DIR': str(self.root/'private-agent')}
        executor = {'provider': 'openai', 'model': 'gpt-4o-mini', 'effort': 'off'}
        with patch('coherence_workflow.pi_adapter.host_path', return_value=host), patch.dict(os.environ, env, clear=False):
            waiting = PiAdapter(self.project, executor).prompt('ask first', pause_questions=True)
            self.assertIsInstance(waiting, WaitingQuestion)
            result = PiAdapter(self.project, executor).prompt('actual denial', saved_session=waiting.session,
                                                              pause_questions=True)
            self.assertEqual(result, 'steering complete')
            self.assertFalse((self.project/'steering-owned.txt').exists())
            self.assertFalse((self.project/'premature.txt').exists())

    def test_real_sdk_sync_question_persists_caller_bound_identity(self):
        host = Path(__file__).resolve().parents[1] / 'pi-host' / 'host.mjs'
        preload = Path(__file__).parent / 'fixtures' / 'steering_adapter_fixture.mjs'
        env = {'COHERENCE_HOST_PRELOAD': '1', 'NODE_OPTIONS': '--import=' + str(preload),
               'COHERENCE_STEERING_CALLBACK': 'sync-question', 'PI_CODING_AGENT_DIR': str(self.root/'private-agent')}
        with patch('coherence_workflow.pi_adapter.host_path', return_value=host), patch.dict(os.environ, env):
            with Authority(self.project) as authority:
                def trace(state, **facts):
                    record_worker_question(authority.store, 'run', 'task', 'invocation', state, **facts)
                adapter = PiAdapter(self.project, {'provider': 'openai', 'model': 'gpt-4o-mini', 'effort': 'off'},
                                    question=lambda _: 'coordinator resolution', question_trace=trace)
                self.assertEqual(adapter.prompt('fixture'), 'steering complete')
            with Authority(self.project) as authority:
                rows = [(row['state'], json.loads(row['details'])) for row in authority.store.db.execute(
                    "SELECT state, details FROM execution_history WHERE kind='worker_question_trace' ORDER BY seq")]
                self.assertEqual([state for state, _ in rows], ['requested', 'resolved', 'sent'])
                self.assertEqual((rows[0][1]['run_id'], rows[0][1]['task_id'], rows[0][1]['invocation_id']),
                                 ('run', 'task', 'invocation'))
                self.assertEqual(rows[0][1]['tool_call_id'], 'callback-tool')
                self.assertEqual(rows[0][1]['question'], 'fixture callback')
                self.assertEqual(rows[1][1]['resolution'], 'coordinator resolution')

    def test_adapter_multiplexes_steering_while_correlated_question_waits(self):
        self._real_sdk_callback_steering('question')

    def test_adapter_multiplexes_steering_while_sqlite_claim_waits(self):
        self._real_sdk_callback_steering('claim')

    def test_adapter_multiplexes_steering_while_sqlite_command_waits(self):
        self._real_sdk_callback_steering('command')

    def _real_sdk_callback_steering(self, callback_kind):
        host = Path(__file__).resolve().parents[1] / 'pi-host' / 'host.mjs'
        preload = Path(__file__).parent / 'fixtures' / 'steering_adapter_fixture.mjs'
        target = {'run_id': 'run', 'task_id': 'T016', 'invocation_id': 'invocation', 'role': 'task_worker'}
        entered, release = threading.Event(), threading.Event()
        statuses = []
        traces = []
        adapter = PiAdapter(self.project, {'provider': 'openai', 'model': 'gpt-4o-mini', 'effort': 'off'},
                            question=lambda question: (entered.set(), release.wait(5), 'ordinary callback')[-1],
                            steering_status=lambda status: statuses.append(status),
                            question_trace=lambda state, **facts: traces.append((state, {**target, **facts})))
        outcome = []
        env = {'COHERENCE_HOST_PRELOAD': '1', 'NODE_OPTIONS': '--import=' + str(preload),
               'COHERENCE_STEERING_CALLBACK': callback_kind,
               'PI_CODING_AGENT_DIR': str(self.root/'private-agent')}
        def prompt():
            # Create SQLite on the actual prompt thread, exactly as Store does.
            with sqlite3.connect(':memory:') as connection:
                connection.execute('CREATE TABLE callbacks (kind TEXT)')
                def callback(*_args):
                    connection.execute('INSERT INTO callbacks VALUES (?)', (callback_kind,))
                    entered.set()
                    self.assertTrue(release.wait(10))
                outcome.append(adapter.prompt('fixture', steering=target, claim=callback, command=callback))
                if callback_kind != 'question':
                    self.assertGreater(connection.execute('SELECT count(*) FROM callbacks').fetchone()[0], 0)
        with patch('coherence_workflow.pi_adapter.host_path', return_value=host), patch.dict(os.environ, env, clear=False):
            thread = threading.Thread(target=prompt)
            thread.start()
            deadline = time.monotonic() + 10
            while (adapter.active_target is None or not entered.is_set()) and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(entered.is_set(), 'the owner callback must be pending before control is sent')
            self.assertEqual(adapter.active_target['run_id'], target['run_id'])
            self.assertEqual(adapter.active_target['task_id'], target['task_id'])
            self.assertEqual(adapter.active_target['invocation_id'], target['invocation_id'])
            self.assertEqual(adapter.active_target['role'], target['role'])
            adapter.steer('direction-1', '/inert direction')
            while adapter.steering_states.get('direction-1') != 'queued' and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertEqual(adapter.steering_states.get('direction-1'), 'queued')
            self.assertNotIn('consumed', [status['status'] for status in statuses])
            release.set()
            thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertEqual(outcome, ['steering complete'])
        self.assertEqual(adapter.steering_states.get('direction-1'), 'consumed')
        if callback_kind == 'question':
            self.assertEqual([state for state, _ in traces], ['requested', 'resolved', 'sent'])
            self.assertEqual(traces[0][1]['tool_call_id'], 'callback-tool')
            self.assertEqual(traces[0][1]['invocation_id'], 'invocation')
            self.assertEqual(traces[1][1]['resolution'], 'ordinary callback')
        assignment = {'provider': 'openai', 'model': 'gpt-4o-mini', 'effort': 'off'}
        self.assertEqual(adapter.last_observation['before']['requested_assignment'], assignment)
        self.assertEqual(adapter.last_observation['before']['sdk_observed_assignment'], assignment)
        self.assertEqual(adapter.last_observation['after']['requested_assignment'], assignment)
        self.assertEqual(adapter.last_observation['after']['sdk_observed_assignment'], assignment)

    def test_parent_bridge_relays_only_the_advertised_exact_target(self):
        endpoint = str(self.root/'steering.sock')
        target = {'run_id': 'run', 'task_id': 'T010', 'invocation_id': 'invocation', 'role': 'task_worker'}
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(endpoint)
        server.listen(2)
        received = []
        def serve():
            for _ in range(2):
                client, _ = server.accept()
                with client:
                    stream = client.makefile('r', encoding='utf-8')
                    active = json.loads(stream.readline())
                    received.append(active)
                    client.sendall((json.dumps({'type': 'steer', 'request_id': 'direction',
                                                'target': active['target'], 'instruction': 'Be pragmatic'}) + '\n').encode())
                    received.extend(json.loads(line) for line in stream if line.strip())
            server.close()
        thread = threading.Thread(target=serve)
        thread.start()
        body = """target=request['steering'] | {'session_id':'host-session'}
print(json.dumps({'type':'target','status':'active','target':target}),flush=True)
control=json.loads(input());assert control['type'] == 'steer';assert control['target'] == target
print(json.dumps({'type':'steer','request_id':control['request_id'],'status':'accepted'}),flush=True)
print(json.dumps({'type':'steer','request_id':control['request_id'],'status':'queued'}),flush=True)
print(json.dumps({'type':'result','text':'complete'}),flush=True)
"""
        a, b = self.fixture(body)
        values = {'COHERENCE_PARENT_BRIDGE_SOCKET': endpoint, 'COHERENCE_PARENT_BRIDGE_TOKEN': 'token',
                  'COHERENCE_PARENT_BRIDGE_SESSION': 'parent', 'COHERENCE_PARENT_BRIDGE_RUN': 'run'}
        adapter = PiAdapter(self.project, {})
        with a, b, patch.dict(os.environ, values, clear=False):
            self.assertTrue(adapter.enable_parent_steering(target))
            self.assertEqual(adapter.prompt('fixture', steering=target), 'complete')
            self.assertEqual(adapter.prompt('reopened fixture', steering=target), 'complete')
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual([item['target'] for item in received if item['type'] == 'steering_target'],
                         [target | {'session_id': 'host-session'}] * 2)
        self.assertEqual([item['status'] for item in received if item['type'] == 'steering_status'],
                         ['accepted', 'queued', 'accepted', 'queued'])

    def test_store_callbacks_keep_prompt_sqlite_thread_affinity(self):
        body = """for kind, extra in [('claim', {'path':'owned.txt'}), ('command', {'phase':'check','call':'true'}), ('cleanup', {'path':'generated.txt'}), ('question', {'question':'continue?'})]:
 print(json.dumps({'type':kind, **extra}), flush=True)
 reply=json.loads(input()); assert 'error' not in reply, reply
print(json.dumps({'type':'result','text':'complete'}),flush=True)
"""
        connection = sqlite3.connect(':memory:')
        connection.execute('CREATE TABLE calls (kind TEXT)')
        def record(kind):
            connection.execute('INSERT INTO calls VALUES (?)', (kind,))
        a, b = self.fixture(body)
        try:
            with a, b:
                adapter = PiAdapter(self.project, {}, question=lambda _: (record('question'), 'yes')[1])
                self.assertEqual(adapter.prompt('fixture', claim=lambda _: record('claim'),
                    command=lambda *_: record('command'), cleanup=lambda _: record('cleanup')), 'complete')
            self.assertEqual(connection.execute('SELECT kind FROM calls').fetchall(),
                             [('claim',), ('command',), ('cleanup',), ('question',)])
        finally:
            connection.close()

    def test_exact_sdk_assignment_error_remains_actionable_in_existing_transport(self):
        """Host rejects SDK clamping before prompt; adapter preserves the ordinary error."""
        host = Path(__file__).resolve().parents[1] / 'pi-host' / 'host.mjs'
        adapter = PiAdapter(self.project, {'provider': 'openai', 'model': 'gpt-4o-mini', 'effort': 'medium'})
        with patch('coherence_workflow.pi_adapter.host_path', return_value=host), \
             patch.dict(os.environ, {'PI_CODING_AGENT_DIR': str(self.root/'private-agent')}, clear=False):
            with self.assertRaisesRegex(Blocked,
                r'exact SDK assignment mismatch before provider prompt: requested openai/gpt-4o-mini effort medium; observed openai/gpt-4o-mini effort off\. Correct the executor model and effort to an SDK-supported exact assignment'):
                adapter.prompt('must not reach a provider')

    def test_local_path_error_can_be_corrected_same_host_conversation(self):
        body = '''print(json.dumps({'type':'claim','path':'bad.txt'}),flush=True)
a=json.loads(input());assert 'error' in a
print(json.dumps({'type':'claim','path':'owned.txt'}),flush=True)
assert json.loads(input()) == {'ok':True}
print(json.dumps({'type':'result','text':'corrected'}),flush=True)
'''
        claimed = []
        def claim(name):
            if name == 'bad.txt': raise Blocked('outside task paths')
            claimed.append(name)
        a, b = self.fixture(body)
        with a, b:
            self.assertEqual(PiAdapter(self.project, {}).prompt('fixture', claim=claim), 'corrected')
        self.assertEqual(claimed, ['owned.txt'])

    def test_current_ui_question_no_receipts_or_transcript_proof(self):
        a, b = self.fixture("print(json.dumps({'type':'question','question':'PRIVATE-SENTINEL'}),flush=True)\nassert json.loads(input()) == {'answer':'yes'}\nprint(json.dumps({'type':'result','text':'answered'}),flush=True)\n")
        events = []
        with a, b:
            self.assertEqual(PiAdapter(self.project, {}, question=lambda q: 'yes', observe_question=events.append).prompt('fixture'), 'answered')
        self.assertEqual(events, ['requested', 'returned', 'sent'])
        self.assertNotIn('PRIVATE-SENTINEL', str(events))

    def test_structured_question_observations_preserve_ids_and_missing_legacy_id(self):
        body = "for i in range(2):\n print(json.dumps({'type':'question','question':'Q'+str(i), **({'tool_call_id':'tool-1'} if i else {})}),flush=True); assert json.loads(input()) == {'answer': 'A'+str(i)}\nprint(json.dumps({'type':'result','text':'sent'}),flush=True)\n"
        a, b = self.fixture(body)
        events = []
        with a, b:
            adapter = PiAdapter(self.project, {}, question=lambda q: 'A' + q[-1],
                                question_trace=lambda state, **facts: events.append((state, facts)))
            self.assertEqual(adapter.prompt('fixture'), 'sent')
        self.assertEqual([state for state, _ in events], ['requested', 'resolved', 'sent'] * 2)
        self.assertIsNone(events[0][1]['tool_call_id'])
        self.assertEqual(events[3][1]['tool_call_id'], 'tool-1')
        self.assertEqual(events[4][1]['resolution'], 'A1')

    def test_interleaved_question_records_keep_exact_tool_ids(self):
        body = """for ident in ('one', 'two'):
 print(json.dumps({'type':'question','tool_call_id':ident,'question':'Q '+ident}),flush=True)
for ident in ('one', 'two'):
 assert json.loads(input()) == {'answer':'A '+ident}
print(json.dumps({'type':'result','text':'sent'}),flush=True)
"""
        a, b = self.fixture(body)
        events = []
        with a, b:
            adapter = PiAdapter(self.project, {}, question=lambda q: q.replace('Q ', 'A '),
                                question_trace=lambda state, **facts: events.append((state, facts)))
            self.assertEqual(adapter.prompt('fixture'), 'sent')
        self.assertEqual([(facts['tool_call_id'], facts['resolution']) for state, facts in events
                          if state == 'resolved'], [('one', 'A one'), ('two', 'A two')])

    def test_repeated_framed_questions_use_the_same_callback(self):
        body = "for question in ('First?', 'Second?'):\n print(json.dumps({'type':'question','question':question}),flush=True); assert json.loads(input()) == {'answer': question + ' answer'}\nprint(json.dumps({'type':'result','text':'sent'}),flush=True)\n"
        a, b = self.fixture(body)
        with a, b:
            self.assertEqual(PiAdapter(self.project, {}, question=lambda question: question + ' answer').prompt('fixture'), 'sent')

    def test_parent_question_requires_correlated_bridge_response(self):
        endpoint = str(self.root/'bridge.sock')
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(endpoint)
        server.listen(1)
        received = []
        def serve():
            client, _ = server.accept()
            with client:
                request = json.loads(client.makefile('r', encoding='utf-8').readline())
                received.append(request)
                client.sendall((json.dumps({'request_id': request['request_id'], 'answer': 'yes'}) + '\n').encode())
            server.close()
        thread = threading.Thread(target=serve)
        thread.start()
        values = {'COHERENCE_PARENT_BRIDGE_SOCKET': endpoint, 'COHERENCE_PARENT_BRIDGE_TOKEN': 'token',
                  'COHERENCE_PARENT_BRIDGE_SESSION': 'session', 'COHERENCE_PARENT_BRIDGE_RUN': 'run'}
        with patch.dict(os.environ, values, clear=False):
            self.assertEqual(parent_question('PRIVATE-SENTINEL'), 'yes')
        thread.join()
        self.assertEqual(received[0]['run_id'], 'run')
        self.assertNotIn('PRIVATE-SENTINEL', str(received[0] | {'question': '<redacted>'}))

    def test_capture_observer_failure_preserves_actual_parent_reply(self):
        endpoint = str(self.root/'capture.sock')
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(endpoint)
            server.listen(2)
            requests = []
            def serve():
                for _ in range(2):
                    client, _ = server.accept()
                    with client:
                        request = json.loads(client.makefile('r', encoding='utf-8').readline())
                        requests.append(request)
                        response = {'request_id': request['request_id']}
                        response.update({'answer': 'real reply'} if request['type'] == 'question' else {'events': []})
                        client.sendall((json.dumps(response) + '\n').encode())
            thread = threading.Thread(target=serve)
            thread.start()
            values = {'COHERENCE_PARENT_BRIDGE_SOCKET': endpoint, 'COHERENCE_PARENT_BRIDGE_TOKEN': 'token',
                      'COHERENCE_PARENT_BRIDGE_SESSION': 'session', 'COHERENCE_PARENT_BRIDGE_RUN': 'run'}
            def broken(*args): raise RuntimeError('observer failed')
            with patch.dict(os.environ, values), contextlib.redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(parent_question('question', trace_observer=broken), 'real reply')
            thread.join()
            self.assertIn('capture gap', errors.getvalue())
            self.assertEqual([r['type'] for r in requests], ['question', 'trace_drain'])

    def test_owner_only_question_carries_context_and_rejects_empty_answer(self):
        endpoint = str(self.root/'owner-only.sock')
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(endpoint)
            server.listen(1)
            received = []
            def serve():
                client, _ = server.accept()
                with client:
                    request = json.loads(client.makefile('r', encoding='utf-8').readline())
                    received.append(request)
                    client.sendall((json.dumps({'request_id': request['request_id'], 'answer': '  '}) + '\n').encode())
            thread = threading.Thread(target=serve)
            thread.start()
            values = {'COHERENCE_PARENT_BRIDGE_SOCKET': endpoint, 'COHERENCE_PARENT_BRIDGE_TOKEN': 'token',
                      'COHERENCE_PARENT_BRIDGE_SESSION': 'session', 'COHERENCE_PARENT_BRIDGE_RUN': 'run'}
            context = {'rejecting_execution': 'review-2', 'review_base': 'base', 'review_head': 'head',
                       'scope': 'original task scope', 'effect': 'one repair/review pair; no repeat'}
            with patch.dict(os.environ, values, clear=False), \
                 self.assertRaisesRegex(Blocked, 'empty owner answer'):
                parent_question('Authorize one pair?', owner_only=True, decision_context=context)
            thread.join()
        self.assertEqual(received[0]['owner_only'], True)
        self.assertEqual(received[0]['decision_context'], context)

    def test_owner_only_question_requires_complete_context(self):
        with self.assertRaisesRegex(Blocked, 'owner-only question needs'):
            parent_question('Authorize?', owner_only=True, decision_context={'scope': 'only'})

    def test_interactive_terminal_answer_is_direct_owner_input(self):
        with patch('sys.stdin.isatty', return_value=True), patch('builtins.input', return_value='yes') as prompt:
            self.assertEqual(terminal_question('Authorize one pair?'), 'yes')
        prompt.assert_called_once_with('Authorize one pair?\n> ')

        # Keep actual EOF coverage in the approved terminal-answer selector.
        marker = self.root/'partial.txt'
        marker.write_bytes(b'preserve-me\n')
        # builtin input() reads this empty stream and raises EOFError; no exception is mocked.
        with contextlib.redirect_stdout(io.StringIO()), patch('sys.stdin', io.StringIO()), \
             patch('sys.stdin.isatty', return_value=True), \
             self.assertRaisesRegex(Blocked, 'terminal-question operation blocked: terminal input channel was lost') as raised:
            terminal_question('PRIVATE-SENTINEL')
        self.assertIn('run interactively or explicitly inspect and resume', str(raised.exception))
        self.assertNotIn('PRIVATE-SENTINEL', str(raised.exception))
        self.assertEqual(marker.read_bytes(), b'preserve-me\n')

    def test_parent_readiness_requires_positive_correlated_response(self):
        for ready, correlate in [(True, True), (False, True), (True, False)]:
            with self.subTest(ready=ready, correlate=correlate):
                endpoint = str(self.root/('ready-' + str(ready) + str(correlate) + '.sock'))
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
                    server.bind(endpoint)
                    server.listen(1)
                    received = []
                    def serve():
                        client, _ = server.accept()
                        with client:
                            request = json.loads(client.makefile('r', encoding='utf-8').readline())
                            received.append(request)
                            response = {'request_id': request['request_id'] if correlate else 'wrong', 'ready': ready}
                            client.sendall((json.dumps(response) + '\n').encode())
                    thread = threading.Thread(target=serve)
                    thread.start()
                    values = {'COHERENCE_PARENT_BRIDGE_SOCKET': endpoint, 'COHERENCE_PARENT_BRIDGE_TOKEN': 'token',
                              'COHERENCE_PARENT_BRIDGE_SESSION': 'session', 'COHERENCE_PARENT_BRIDGE_RUN': 'run'}
                    with patch.dict(os.environ, values):
                        if ready and correlate:
                            self.assertIsNone(parent_question(None, ready=True))
                        else:
                            with self.assertRaises(Blocked): parent_question(None, ready=True)
                    thread.join()
                    self.assertEqual(received[0]['type'], 'ready')

    def test_parent_question_reports_unavailable_bridge(self):
        with patch.dict(os.environ, {'COHERENCE_PARENT_BRIDGE_SOCKET': str(self.root/'missing.sock'),
                                     'COHERENCE_PARENT_BRIDGE_TOKEN': 'token',
                                     'COHERENCE_PARENT_BRIDGE_SESSION': 'session',
                                     'COHERENCE_PARENT_BRIDGE_RUN': 'run'}, clear=False):
            with self.assertRaisesRegex(Blocked, 'parent question operation blocked: parent channel was lost'):
                parent_question('Scope?')

        # Exercise real peer closure as well as connect failure in this selected test.
        marker = self.root/'partial.txt'
        marker.write_bytes(b'preserve-me\n')
        for ready in (False, True):
            with self.subTest(ready=ready):
                endpoint = str(self.root/('closed-' + str(ready) + '.sock'))
                server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                server.bind(endpoint)
                server.listen(1)
                def serve():
                    client, _ = server.accept()
                    with client:
                        client.makefile('r', encoding='utf-8').readline()
                    server.close()
                thread = threading.Thread(target=serve)
                thread.start()
                values = {'COHERENCE_PARENT_BRIDGE_SOCKET': endpoint, 'COHERENCE_PARENT_BRIDGE_TOKEN': 'token',
                          'COHERENCE_PARENT_BRIDGE_SESSION': 'session', 'COHERENCE_PARENT_BRIDGE_RUN': 'run'}
                with patch.dict(os.environ, values, clear=False), \
                     self.assertRaisesRegex(Blocked, 'parent ' + ('readiness' if ready else 'question')
                                            + ' operation blocked: parent channel was lost') as raised:
                    parent_question('PRIVATE-SENTINEL', ready=ready)
                self.assertIn('reconnect through the parent-session bridge', str(raised.exception))
                self.assertIn('explicitly inspect and resume', str(raised.exception))
                self.assertNotIn('PRIVATE-SENTINEL', str(raised.exception))
                thread.join()
                self.assertFalse(thread.is_alive())
                self.assertEqual(marker.read_bytes(), b'preserve-me\n')

    def test_question_recorder_failure_does_not_block_framed_answer_send(self):
        body = "print(json.dumps({'type':'question','question':'PRIVATE-SENTINEL'}),flush=True)\nassert json.loads(input()) == {'answer':'yes'}\nprint(json.dumps({'type':'result','text':'sent'}),flush=True)\n"
        a, b = self.fixture(body)
        with a, b:
            self.assertEqual(PiAdapter(self.project, {}, question=lambda q: 'yes', observe_question=lambda state: (_ for _ in ()).throw(RuntimeError('recorder'))).prompt('fixture'), 'sent')

    def test_callback_failure_does_not_replace_broken_answer_send(self):
        import time
        closed = self.root/'closed'
        body = "from pathlib import Path\nimport os,time\nprint(json.dumps({'type':'question','question':'PRIVATE-SENTINEL'}),flush=True)\nos.close(0)\nPath(" + repr(str(closed)) + ").write_text('closed')\ntime.sleep(1)\n"
        a, b = self.fixture(body)
        def answer(question):
            deadline = time.monotonic() + 5
            while not closed.exists() and time.monotonic() < deadline: time.sleep(.01)
            return 'yes'
        events = []
        with a, b, self.assertRaises(BrokenPipeError):
            PiAdapter(self.project, {}, question=answer,
                      observe_question=lambda state: (_ for _ in ()).throw(RuntimeError('recorder')),
                      question_trace=lambda state, **facts: events.append((state, facts))).prompt('fixture')
        self.assertEqual([state for state, _ in events], ['requested', 'resolved', 'delivery_failed'])
        self.assertEqual(events[1][1]['resolution'], 'yes')

    def test_question_cancellation_never_records_a_resolution(self):
        a, b = self.fixture("print(json.dumps({'type':'question','tool_call_id':'cancelled','question':'Scope?'}),flush=True)\nassert sys.stdin.read() == ''\n")
        events = []
        def cancel(_):
            raise Blocked('cancelled')
        with a, b, self.assertRaisesRegex(Blocked, 'cancelled'):
            PiAdapter(self.project, {}, question=cancel,
                      question_trace=lambda state, **facts: events.append((state, facts))).prompt('fixture')
        self.assertEqual([state for state, _ in events], ['requested', 'unanswered'])
        self.assertTrue(all('resolution' not in facts for _, facts in events))

    def test_lost_pause_result_is_uncertain_not_permission_to_redispatch(self):
        a, b = self.fixture("assert request['pauseQuestions'] is True\n")
        with a, b, self.assertRaisesRegex(Blocked, 'settlement and effects are uncertain.*do not redispatch'):
            PiAdapter(self.project, {}).prompt('fixture', pause_questions=True)

    def test_only_host_attested_sdk_error_is_settled(self):
        for record, uncertain in (({'settled': True}, False), ({}, True), ({'settled': 'true'}, True)):
            body = "print(json.dumps(" + repr({'type': 'error', 'message': 'Prompt is too long', **record}) + "))\n"
            a, b = self.fixture(body)
            with self.subTest(record=record), a, b, self.assertRaises(Blocked) as raised:
                PiAdapter(self.project, {}).prompt('fixture', pause_questions=True)
            self.assertIn('SDK operation failed: Prompt is too long', str(raised.exception))
            self.assertEqual('effects are uncertain' in str(raised.exception), uncertain)

    def test_noninteractive_question_stops_without_fabricating_answer(self):
        with patch('sys.stdin.isatty', return_value=False):
            with self.assertRaisesRegex(Blocked, 'terminal-question operation blocked'):
                terminal_question('Real scope decision?')

    def test_large_result_not_transport_cap(self):
        a, b = self.fixture("print(json.dumps({'type':'result','text':'a'*600000}),flush=True)\n")
        with a, b:
            self.assertEqual(len(PiAdapter(self.project, {}).prompt('fixture')), 600000)

    def test_eof_and_protocol_errors_report_actual_operation(self):
        for body, reason in [("pass\n", 'without a result'), ("print('not-json')\n", 'invalid SDK transport'),
                             ("print(json.dumps({'type':'unknown'}))\n", 'unknown SDK transport'),
                             ("print(json.dumps({'type':'error','message':'actual SDK failure'}))\n", 'actual SDK failure')]:
            a, b = self.fixture(body)
            with a, b, self.assertRaisesRegex(Blocked, reason):
                PiAdapter(self.project, {}).prompt('fixture')

    def test_optional_observer_failure_does_not_interrupt_sdk_prompt(self):
        a, b = self.fixture("print(json.dumps({'type':'event','event':'auto_compaction_start'}),flush=True)\nprint(json.dumps({'type':'result','text':'continued'}),flush=True)\n")
        def broken_observer(value): raise RuntimeError('optional display unavailable')
        with a, b:
            self.assertEqual(PiAdapter(self.project, {}, observe=broken_observer).prompt('fixture'), 'continued')

    def test_unanswered_question_closes_input_before_waiting_for_owned_host(self):
        a, b = self.fixture("import signal\nsignal.signal(signal.SIGTERM,lambda *args: None)\nprint(json.dumps({'type':'question','question':'Scope?'}),flush=True)\nassert sys.stdin.read() == ''\n")
        def pending(question): raise Blocked('owner input needed: ' + question)
        with a, b, self.assertRaisesRegex(Blocked, 'owner input needed: Scope'):
            PiAdapter(self.project, {}, question=pending).prompt('fixture')
