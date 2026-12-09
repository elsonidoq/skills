import json
import os
import shutil
import signal
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import watcher as w
from test_watcher import add_proc

GIB = 1024 ** 3
FAKE_PASEO = """#!/bin/bash
D="$(dirname "$0")"
if [ "$1" = ls ]; then
  [ -e "$D/unreachable" ] && exit 1
  cat "$D/ls.json"; exit 0
fi
if [ "$1" = send ]; then
  echo "$*" >> "$D/sends.log"
  # args: send --behavior steer --no-wait AGENT --prompt-file FILE
  cat "$7" >> "$D/messages.log"; echo >> "$D/messages.log"
  [ -e "$D/failsend" ] && exit 2
  exit 0
fi
exit 3
"""


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Env(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = self.tmp.name
        self.proc, self.state, self.bin = (os.path.join(t, d) for d in ("proc", "state", "bin"))
        for d in (self.proc, self.bin, os.path.join(self.proc, "pressure")):
            os.makedirs(d)
        self.paseo = os.path.join(self.bin, "paseo")
        with open(self.paseo, "w") as f:
            f.write(FAKE_PASEO)
        os.chmod(self.paseo, os.stat(self.paseo).st_mode | stat.S_IEXEC)
        self.write_ls([{"id": "agent-a", "cwd": "/work/a"}])
        add_proc(self.proc, 1, 0, "systemd")
        add_proc(self.proc, 10, 1, "pi", rss_mb=100, cwd="/work/a")
        add_proc(self.proc, 11, 10, "bash", rss_mb=5, start=500, cmd="bash -c npm test", cwd="/work/a")
        add_proc(self.proc, 12, 11, "node", rss_mb=900, start=510, cmd="node vitest", cwd="/work/a")
        self.set_mem(8)
        self.clock = Clock()
        self.signals = []
        self.wt = os.path.join(t, "wt")
        os.makedirs(self.wt)
        self.watcher = self.make()

    def make(self, **kw):
        args = dict(paseo=self.paseo, send_signal=lambda pid, sig: self.signals.append((pid, sig)),
                    clock=self.clock, proc_root=self.proc, disk_path=self.proc, home=self.tmp.name,
                    worktrees_dir=self.wt, cache_dirs=())
        args.update(kw)
        return w.Watcher(self.state, **args)

    def write_ls(self, agents):
        with open(os.path.join(self.bin, "ls.json"), "w") as f:
            json.dump(agents, f)

    def set_mem(self, avail_gib):
        with open(os.path.join(self.proc, "meminfo"), "w") as f:
            f.write(f"MemTotal: {8 * 1024 * 1024} kB\nMemAvailable: {int(avail_gib * 1024 * 1024)} kB\n")

    @staticmethod
    def slurp(p):
        if not os.path.exists(p):
            return ""
        with open(p) as f:
            return f.read()

    def ledger(self):
        return json.loads(self.slurp(os.path.join(self.state, "pause-ledger.json")))

    def sends(self):
        p = os.path.join(self.bin, "sends.log")
        return self.slurp(p).splitlines()

    def messages(self):
        p = os.path.join(self.bin, "messages.log")
        return self.slurp(p)

    def log_events(self):
        return [json.loads(x) for x in self.slurp(os.path.join(self.state, "decisions.jsonl")).splitlines()]

    def sigs(self, sig):
        return sorted(pid for pid, s in self.signals if s == sig)

    def flag(self, name, on=True):
        p = os.path.join(self.bin, name)
        if on:
            open(p, "w").close()
        elif os.path.exists(p):
            os.unlink(p)

    def tick(self, advance=60):
        self.clock.t += advance
        self.watcher.tick()


class LoadActions(Env):
    def test_warn_once_no_repeat(self):
        self.set_mem(0.75)
        self.tick()
        self.tick()
        self.tick()
        self.assertEqual(len(self.sends()), 1)
        self.assertIn("send --behavior steer --no-wait agent-a --prompt-file", self.sends()[0])
        m = self.messages()
        for part in ("PID 11", "MemAvailable", "no further warning unless", "Suggestion"):
            self.assertIn(part, m)
        self.assertEqual(self.signals, [])

    def test_escalate_to_pause_then_resume_on_normal(self):
        self.set_mem(0.75)
        self.tick()
        self.set_mem(0.25)
        self.tick()
        self.assertEqual(len(self.sends()), 2)
        self.assertEqual(self.sigs(signal.SIGSTOP), [11, 12])
        ledger = self.ledger()
        self.assertEqual(ledger[0]["pids"], [{"pid": 11, "start": 500}, {"pid": 12, "start": 510}])
        self.tick()  # still critical: no repeat, no second stop
        self.assertEqual(len(self.sends()), 2)
        self.assertEqual(len(self.sigs(signal.SIGSTOP)), 2)
        self.set_mem(8)
        self.tick()
        self.assertEqual(self.sigs(signal.SIGCONT), [11, 12])
        self.assertEqual(self.ledger(), [])
        self.assertIn("resumed", self.messages())
        self.assertEqual(len(self.sends()), 3)
        self.tick()  # resolved only once
        self.assertEqual(len(self.sends()), 3)

    def test_auto_resume_after_five_minutes_then_next_candidate(self):
        add_proc(self.proc, 13, 10, "make", rss_mb=900, start=400, cmd="make -j", cwd="/work/a")
        self.set_mem(0.25)
        self.tick()
        self.assertEqual(self.sigs(signal.SIGSTOP), [11, 12])  # newest first
        self.tick(200)
        self.assertEqual(self.sigs(signal.SIGCONT), [])
        self.tick(120)  # 320 s since pause
        self.assertEqual(self.sigs(signal.SIGCONT), [11, 12])
        self.assertEqual(sorted(pid for pid, s in self.signals if s == signal.SIGSTOP), [11, 12, 13])
        self.assertTrue(any(e["event"] == "resumed" and e["reason"] == "timeout" for e in self.log_events()))

    def test_resume_on_paseo_failure(self):
        self.set_mem(0.25)
        self.tick()
        self.assertEqual(self.sigs(signal.SIGSTOP), [11, 12])
        self.flag("unreachable")
        self.tick(61)  # ledger present, ls cache expired -> unreachable
        self.assertEqual(self.sigs(signal.SIGCONT), [11, 12])
        self.assertEqual(self.watcher.load_ledger(), [])

    def test_send_failure_does_not_pause(self):
        self.flag("failsend")
        self.set_mem(0.25)
        self.tick()
        self.assertEqual(self.signals, [])
        self.assertTrue(any(e["event"] == "send_failed" for e in self.log_events()))

    def test_startup_ledger_recovery(self):
        self.set_mem(0.25)
        self.tick()
        self.signals.clear()
        # new watcher process; pid 12 restarted with a different start time
        shutil.rmtree(os.path.join(self.proc, "12"))
        add_proc(self.proc, 12, 11, "node", rss_mb=900, start=999, cmd="node other", cwd="/work/a")
        w2 = self.make()
        w2.recover()
        self.assertEqual(self.sigs(signal.SIGCONT), [11])
        self.assertEqual(w2.load_ledger(), [])

    def test_dry_run_no_signals_no_sends(self):
        wd = self.make(dry_run=True)
        self.set_mem(0.25)
        self.clock.t += 60
        wd.tick()
        self.assertEqual(self.signals, [])
        self.assertEqual(self.sends(), [])
        ev = [e["event"] for e in self.log_events()]
        self.assertIn("would_send", ev)
        self.assertIn("would_signal", ev)

    def test_unattributed_heavy_owner_only(self):
        add_proc(self.proc, 30, 1, "stress", rss_mb=1200, start=700, cmd="stress --vm 1")
        shutil.rmtree(os.path.join(self.proc, "11"))
        shutil.rmtree(os.path.join(self.proc, "12"))  # no candidate tree left
        self.set_mem(0.75)
        err = []

        class E:
            def write(s, x): err.append(x)
            def flush(s): pass
        wt = self.make(err=E())
        self.clock.t += 60
        wt.tick()
        self.assertEqual(self.sends(), [])
        self.assertEqual(self.signals, [])
        self.assertTrue(any("PID 30" in x for x in err))
        self.assertTrue(any(e["event"] == "owner_notice" and e.get("pid") == 30 for e in self.log_events()))


class DiskActions(Env):
    def setUp(self):
        super().setUp()
        self.wa = os.path.join(self.wt, "h1", "a")  # real layout: worktrees/<hash>/<name>
        os.makedirs(self.wa)
        self.write_ls([{"id": "agent-a", "cwd": self.wa}])
        # root fs free space is read from the real statvfs of proc dir; force levels via thresholds
        self.old = (w.DISK_FREE_WARN, w.DISK_GROWTH_BYTES)
        w.DISK_FREE_WARN = 1 << 62
        w.DISK_GROWTH_BYTES = 1000
        self.addCleanup(lambda: (setattr(w, "DISK_FREE_WARN", self.old[0]),
                                 setattr(w, "DISK_GROWTH_BYTES", self.old[1])))

    def grow(self, name, n):
        with open(os.path.join(self.wt, "h1", name, "big"), "ab") as f:
            f.write(b"x" * n)

    def test_disk_notify_only(self):
        self.tick()  # baseline snapshot
        self.assertEqual(self.sends(), [])
        self.grow("a", 5000)
        self.tick(w.DISK_INTERVAL_SECONDS)
        self.assertEqual(len(self.sends()), 1)
        self.assertIn("agent-a", self.sends()[0])
        self.assertIn("notification only", self.messages())
        self.assertEqual(self.signals, [])

    def test_disk_unattributed_goes_to_owner(self):
        other = os.path.join(self.wt, "h1", "unknown")
        os.makedirs(other)
        self.tick()
        self.grow("unknown", 5000)
        self.tick(w.DISK_INTERVAL_SECONDS)
        self.assertEqual(self.sends(), [])
        self.assertTrue(any(e["event"] == "owner_notice" and "disk" in e["message"] for e in self.log_events()))

    def emergency(self):
        old = w.DISK_FREE_EMERGENCY
        w.DISK_FREE_EMERGENCY = 1 << 62
        self.addCleanup(setattr, w, "DISK_FREE_EMERGENCY", old)

    def test_disk_emergency_immediate_all_agents_when_none_grew(self):
        self.write_ls([{"id": "agent-a", "cwd": self.wa}, {"id": "agent-b", "cwd": "/work/b"}])
        self.tick()  # baseline at warning level
        self.assertEqual(self.sends(), [])
        self.emergency()
        self.tick(60)  # escalation: no wait for the disk interval
        self.assertEqual(len(self.sends()), 2)
        self.assertIn("URGENT: DISK ALMOST FULL", self.messages())
        self.assertIn("every running agent", self.messages())
        self.assertTrue(any(e["event"] == "owner_notice" and "URGENT" in e["message"] for e in self.log_events()))
        self.tick(60)  # no repeat before the interval
        self.assertEqual(len(self.sends()), 2)
        self.tick(w.DISK_INTERVAL_SECONDS)  # repeats while the level stays
        self.assertEqual(len(self.sends()), 4)
        self.assertEqual(self.signals, [])

    def test_disk_emergency_only_grown_agent(self):
        self.write_ls([{"id": "agent-a", "cwd": self.wa}, {"id": "agent-b", "cwd": "/work/b"}])
        self.emergency()
        self.tick()  # first sample: no growth data, so every agent is told
        self.assertEqual(len(self.sends()), 2)
        self.grow("a", 5000)
        self.tick(w.DISK_INTERVAL_SECONDS)
        self.assertEqual(len(self.sends()), 3)
        self.assertIn("agent-a", self.sends()[-1])
        self.assertIn("Growth in your worktree", self.messages())


class Robustness(Env):
    def test_critical_no_candidate_owner_notice_once(self):
        import shutil
        shutil.rmtree(os.path.join(self.proc, "11"))
        shutil.rmtree(os.path.join(self.proc, "12"))
        self.set_mem(0.25)
        for _ in range(3):
            self.tick()
        notes = [e for e in self.log_events() if e["event"] == "owner_notice" and "no candidate" in e["message"]]
        self.assertEqual(len(notes), 1)

    def test_pid_start_mismatch_skips_sigstop(self):
        self.set_mem(0.75)
        self.tick()
        orig = w.read_processes
        calls = []

        def swapped(*a, **k):
            r = orig(*a, **k)
            if calls:
                r[12].start = 999  # pid reused after the sample
            calls.append(1)
            return r
        w.read_processes = swapped
        self.addCleanup(lambda: setattr(w, "read_processes", orig))
        self.set_mem(0.25)
        self.tick()
        self.assertEqual(self.sigs(signal.SIGSTOP), [11])

    def test_failed_tick_still_resumes_after_timeout(self):
        self.set_mem(0.25)
        self.tick()
        self.assertEqual(self.sigs(signal.SIGSTOP), [11, 12])
        orig = w.read_system

        def boom(*a, **k):
            raise OSError("boom")
        w.read_system = boom
        self.addCleanup(lambda: setattr(w, "read_system", orig))
        with self.assertRaises(OSError):
            self.tick(w.PAUSE_MAX_SECONDS + 1)
        self.assertEqual(self.sigs(signal.SIGCONT), [11, 12])
        self.assertEqual(self.ledger(), [])

    def test_log_failure_does_not_block_resume(self):
        self.set_mem(0.25)
        self.tick()
        self.watcher.log_path = "/nonexistent-dir/x.jsonl"
        self.watcher.err = open(os.devnull, "w")
        self.set_mem(8)
        self.tick()
        self.assertEqual(self.sigs(signal.SIGCONT), [11, 12])


if __name__ == "__main__":
    unittest.main()
