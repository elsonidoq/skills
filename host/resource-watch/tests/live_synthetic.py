#!/usr/bin/env python3
"""Live synthetic test: real /proc readings and real signals, fake agent and fake paseo.

Starts a fake agent process named `pi` (a copy of bash) in a temp dir, with one `sleep`
child. Thresholds are overridden on the imported watcher module so the real machine
readings trigger warning, then critical, then normal. Signals only processes it started.
Run: python3 host/resource-watch/tests/live_synthetic.py
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import watcher  # noqa: E402

BIG = 1e15


def proc_state(pid):
    with open(f"/proc/{pid}/stat") as f:
        s = f.read()
    return s[s.rindex(")") + 2]


def set_thresholds(mem_warn, mem_crit):
    watcher.MEM_AVAIL_WARN, watcher.MEM_AVAIL_CRIT = mem_warn, mem_crit
    watcher.MEM_PSI_WARN = watcher.MEM_PSI_CRIT = 1e9
    watcher.CPU_PSI_WARN = watcher.CPU_PSI_CRIT = 1e9
    watcher.DISK_FREE_WARN = watcher.DISK_FREE_CRIT = 0
    watcher.CANDIDATE_RAM_FRACTION = 1e-9   # the tiny synthetic child counts as a candidate


def main():
    tmp = tempfile.mkdtemp(prefix="rw-live-")
    started = []
    failures = []

    def check(cond, what):
        print(("ok   " if cond else "FAIL ") + what)
        if not cond:
            failures.append(what)

    try:
        work = os.path.join(tmp, "agent-cwd")
        os.makedirs(work)
        record = os.path.join(tmp, "sent.txt")
        fake = os.path.join(tmp, "paseo")
        with open(fake, "w") as f:
            f.write(f"""#!/bin/sh
if [ "$1" = ls ]; then echo '[{{"id":"fake-agent","cwd":"{work}"}}]'; exit 0; fi
if [ "$1" = send ]; then
  while [ $# -gt 0 ]; do [ "$1" = --prompt-file ] && f="$2"; shift; done
  {{ echo "--- send"; cat "$f"; echo; }} >> "{record}"; exit 0
fi
exit 1
""")
        os.chmod(fake, 0o755)
        pi = os.path.join(tmp, "pi")
        shutil.copy(shutil.which("bash"), pi)       # comm becomes "pi"
        agent = subprocess.Popen([pi, "-c", "sleep 600 & wait"], cwd=work)
        started.append(agent)
        child = None
        deadline = time.time() + 5
        while time.time() < deadline and child is None:
            kids = subprocess.run(["pgrep", "-P", str(agent.pid)], capture_output=True, text=True).stdout.split()
            child = int(kids[0]) if kids else None
            time.sleep(0.05)
        check(child is not None, "synthetic child started under fake pi")
        if child is None:
            return 1

        w = watcher.Watcher(os.path.join(tmp, "state"), paseo=fake, interval=1.0,
                            err=open(os.devnull, "w"))
        w.recover()

        def sent():
            return open(record).read() if os.path.exists(record) else ""

        set_thresholds(BIG, 1)           # warning only
        w.tick(); time.sleep(1.1)
        check("warning" in sent() and str(child) in sent(), "warning message recorded")
        check(proc_state(child) != "T", "child not stopped at warning")

        set_thresholds(BIG, BIG)         # critical
        w.tick()
        time.sleep(0.2)
        check(proc_state(child) == "T", "child stopped (state T) at critical")
        check("PAUSED" in sent(), "paused message recorded")

        set_thresholds(0, 0)             # normal
        w.tick()
        time.sleep(0.2)
        check(proc_state(child) != "T", "child resumed after pressure cleared")
        check("resumed" in sent(), "resolved/resumed message recorded")
        check(w.load_ledger() == [], "pause ledger empty")
    finally:
        for p in started:
            try:
                os.kill(p.pid, signal.SIGKILL)
                p.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        # the sleep child was started by us; it dies with the agent's group only if signalled
        if "child" in locals() and child:
            try:
                os.kill(child, signal.SIGKILL)
            except OSError:
                pass
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED" if failures else "PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
