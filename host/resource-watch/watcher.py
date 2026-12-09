"""Host resource watcher (see DESIGN.md).

Sampler and selection core are pure functions; `Watcher` adds actions (paseo
notifications, SIGSTOP/SIGCONT with a persisted ledger, disk notify-only) and
the main loop. /proc, paseo executable, signal sender, clock and sleep are
injectable so tests use fixtures and fakes.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections import deque
from dataclasses import dataclass, field

# ---- Tunable thresholds (all in one place) ---------------------------------
GIB = 1024 ** 3
MB = 1024 ** 2
MEM_AVAIL_WARN = 1 * GIB
MEM_AVAIL_CRIT = 0.5 * GIB
MEM_PSI_WARN = 10.0          # memory PSI "full" avg60, percent
MEM_PSI_CRIT = 30.0
CPU_PSI_WARN = 60.0          # cpu PSI "some" avg60, percent
CPU_PSI_CRIT = 85.0
CPU_CONSECUTIVE_SAMPLES = 3
DISK_FREE_WARN = 8 * 10 ** 9  # bytes
DISK_FREE_CRIT = 3 * 10 ** 9
DISK_FREE_EMERGENCY = 1 * 10 ** 9  # urgent; checked at once, repeated every DISK_INTERVAL_SECONDS
CANDIDATE_RAM_FRACTION = 0.10
CANDIDATE_CORES = 1.0
LEAK_GROWTH_BYTES = 300 * MB
LEAK_WINDOW_SAMPLES = 10
AGENT_COMMS = ("pi", "claude")
PROTECTED_COMMS = ("pi", "claude", "systemd", "init")

OK, WARNING, CRITICAL, EMERGENCY = 0, 1, 2, 3  # EMERGENCY is used for disk only
LEVEL_NAMES = {OK: "ok", WARNING: "warning", CRITICAL: "critical", EMERGENCY: "emergency"}


# ---- System state ----------------------------------------------------------
@dataclass
class SystemState:
    mem_available: int = 0      # bytes
    mem_total: int = 0
    swap_total: int = 0
    swap_free: int = 0
    mem_psi_full_avg60: float = 0.0
    cpu_psi_some_avg60: float = 0.0
    disk_free_bytes: int = 0
    disk_free_inodes: int = 0


def _read(path):
    with open(path) as f:
        return f.read()


def parse_meminfo(text):
    out = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts:
            out[key] = int(parts[0]) * (1024 if len(parts) > 1 else 1)
    return out


def parse_psi_avg60(text, kind):
    """Return avg60 of the `some` or `full` line, or 0.0 if absent."""
    for line in text.splitlines():
        fields = line.split()
        if fields and fields[0] == kind:
            for item in fields[1:]:
                if item.startswith("avg60="):
                    return float(item[6:])
    return 0.0


def read_system(proc_root="/proc", disk_path="/"):
    mi = parse_meminfo(_read(os.path.join(proc_root, "meminfo")))
    st = SystemState(
        mem_available=mi.get("MemAvailable", 0), mem_total=mi.get("MemTotal", 0),
        swap_total=mi.get("SwapTotal", 0), swap_free=mi.get("SwapFree", 0))
    try:
        st.mem_psi_full_avg60 = parse_psi_avg60(
            _read(os.path.join(proc_root, "pressure", "memory")), "full")
        st.cpu_psi_some_avg60 = parse_psi_avg60(
            _read(os.path.join(proc_root, "pressure", "cpu")), "some")
    except OSError:
        pass  # PSI unavailable: treat as no pressure signal
    vfs = os.statvfs(disk_path)
    st.disk_free_bytes = vfs.f_bavail * vfs.f_frsize
    st.disk_free_inodes = vfs.f_favail
    return st


# ---- Process table ---------------------------------------------------------
@dataclass
class Proc:
    pid: int
    ppid: int
    comm: str
    cmdline: str
    rss: int          # bytes
    cpu_ticks: int    # utime + stime
    start: int        # starttime, clock ticks since boot
    cwd: str = ""


def parse_stat(text):
    """Parse /proc/PID/stat; comm may contain spaces and parentheses."""
    lpar, rpar = text.index("("), text.rindex(")")
    pid = int(text[:lpar])
    comm = text[lpar + 1:rpar]
    f = text[rpar + 2:].split()
    # f[0]=state f[1]=ppid f[11]=utime f[12]=stime f[19]=starttime f[21]=rss(pages)
    return pid, comm, int(f[1]), int(f[11]) + int(f[12]), int(f[19]), int(f[21])


def read_processes(proc_root="/proc", page_size=None):
    page_size = page_size or os.sysconf("SC_PAGE_SIZE")
    procs = {}
    for name in os.listdir(proc_root):
        if not name.isdigit():
            continue
        d = os.path.join(proc_root, name)
        try:
            pid, comm, ppid, ticks, start, rss_pages = parse_stat(_read(os.path.join(d, "stat")))
            try:
                cmdline = _read(os.path.join(d, "cmdline")).replace("\0", " ").strip()
            except OSError:
                cmdline = ""
            try:
                cwd = os.readlink(os.path.join(d, "cwd"))
            except OSError:
                cwd = ""
        except (OSError, ValueError, IndexError):
            continue  # process vanished or unreadable
        procs[pid] = Proc(pid, ppid, comm, cmdline, rss_pages * page_size, ticks, start, cwd)
    return procs


def is_agent(p):
    return p.comm in AGENT_COMMS


def is_kernel_thread(p):
    return p.pid == 2 or p.ppid == 2


def is_protected(p):
    if p.pid == 1 or is_kernel_thread(p) or p.comm in PROTECTED_COMMS:
        return True
    if p.comm.lower() == "paseo" or p.comm.startswith("Paseo "):
        return True  # e.g. comm "Paseo Daemon"
    head = p.cmdline.split(" ")[:3]
    if head[:1] == ["Paseo"]:
        return True  # cmdline "Paseo Daemon"
    return any(os.path.basename(tok).lower() == "paseo" for tok in head)


def nearest_agent(procs, pid):
    """Nearest strict ancestor that is a pi/claude process, else None."""
    seen = set()
    cur = procs.get(pid)
    while cur is not None and cur.ppid not in seen:
        seen.add(cur.pid)
        parent = procs.get(cur.ppid)
        if parent is None:
            return None
        if is_agent(parent):
            return parent
        cur = parent
    return None


# ---- cwd -> Paseo agent ----------------------------------------------------
def parse_paseo_ls(text, home=None):
    """Parse `paseo ls --json` into {resolved_cwd: agent_id}. Skips bad entries."""
    home = home or os.path.expanduser("~")
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("agents", [])
    mapping = {}
    for item in data:
        aid, cwd = item.get("id"), item.get("cwd")
        if not aid or not cwd:
            continue
        if cwd == "~" or cwd.startswith("~/"):
            cwd = home + cwd[1:]
        mapping[os.path.realpath(cwd)] = aid
    return mapping


def agent_for_cwd(mapping, cwd):
    """Exact realpath match first, else the longest mapped ancestor directory."""
    if not cwd:
        return None
    real = os.path.realpath(cwd)
    if real in mapping:
        return mapping[real]
    best = None
    for path in mapping:
        if real.startswith(path.rstrip("/") + "/") and (best is None or len(path) > len(best)):
            best = path
    return mapping[best] if best else None


# ---- Tool trees ------------------------------------------------------------
@dataclass
class ToolTree:
    root_pid: int
    start: int
    agent_pid: int
    cwd: str
    command: str
    pids: list = field(default_factory=list)
    rss: int = 0
    cpu_cores: float = 0.0


def build_trees(procs, prev_ticks=None, interval=60.0, clk_tck=None):
    """Group processes into tool trees (direct child of an agent + descendants).

    prev_ticks: {pid: cpu_ticks} from the previous sample; CPU is the delta rate.
    Returns trees whose root is not protected; agent and protected processes are
    never members and are never descended into. Processes with no agent ancestor
    are never included.
    """
    clk_tck = clk_tck or os.sysconf("SC_CLK_TCK")
    prev_ticks = prev_ticks or {}
    children = {}
    for p in procs.values():
        children.setdefault(p.ppid, []).append(p.pid)
    trees = []
    for agent in (p for p in procs.values() if is_agent(p)):
        for rpid in children.get(agent.pid, []):
            root = procs[rpid]
            if is_protected(root) or is_agent(root):
                continue
            tree = ToolTree(rpid, root.start, agent.pid, agent.cwd, root.cmdline or root.comm)
            stack = [rpid]
            while stack:
                p = procs[stack.pop()]
                if p.pid != rpid and (is_agent(p) or is_protected(p)):
                    continue  # a nested agent starts its own attribution
                tree.pids.append(p.pid)
                tree.rss += p.rss
                if p.pid in prev_ticks and p.cpu_ticks >= prev_ticks[p.pid]:
                    tree.cpu_cores += (p.cpu_ticks - prev_ticks[p.pid]) / (clk_tck * interval)
                stack.extend(children.get(p.pid, []))
            trees.append(tree)
    return trees


def unattributed_heavy(procs, mem_total, prev_ticks=None, interval=60.0, clk_tck=None):
    """Heavy, non-protected processes with no agent ancestor (notify-only)."""
    clk_tck = clk_tck or os.sysconf("SC_CLK_TCK")
    prev_ticks = prev_ticks or {}
    out = []
    for p in procs.values():
        if is_protected(p) or is_agent(p) or nearest_agent(procs, p.pid):
            continue
        cores = 0.0
        if p.pid in prev_ticks and p.cpu_ticks >= prev_ticks[p.pid]:
            cores = (p.cpu_ticks - prev_ticks[p.pid]) / (clk_tck * interval)
        if p.rss >= CANDIDATE_RAM_FRACTION * mem_total or cores >= CANDIDATE_CORES:
            out.append(p)
    return out


# ---- Levels ----------------------------------------------------------------
@dataclass
class Levels:
    memory: int = OK
    cpu: int = OK
    disk: int = OK
    triggers: dict = field(default_factory=dict)  # resource -> (trigger text, threshold text)

    @property
    def overall(self):
        return max(self.memory, self.cpu, self.disk)


class LevelTracker:
    """Computes levels; remembers consecutive CPU samples over each threshold."""

    def __init__(self):
        self.cpu_warn_run = 0
        self.cpu_crit_run = 0

    def update(self, s):
        lv = Levels()
        if s.mem_available < MEM_AVAIL_CRIT:
            lv.memory = CRITICAL
            lv.triggers["memory"] = (f"MemAvailable {s.mem_available / GIB:.2f} GiB", f"< {MEM_AVAIL_CRIT / GIB:.1f} GiB")
        elif s.mem_psi_full_avg60 > MEM_PSI_CRIT:
            lv.memory = CRITICAL
            lv.triggers["memory"] = (f"memory PSI full avg60 {s.mem_psi_full_avg60:.1f}%", f"> {MEM_PSI_CRIT}%")
        elif s.mem_available < MEM_AVAIL_WARN:
            lv.memory = WARNING
            lv.triggers["memory"] = (f"MemAvailable {s.mem_available / GIB:.2f} GiB", f"< {MEM_AVAIL_WARN / GIB:.1f} GiB")
        elif s.mem_psi_full_avg60 > MEM_PSI_WARN:
            lv.memory = WARNING
            lv.triggers["memory"] = (f"memory PSI full avg60 {s.mem_psi_full_avg60:.1f}%", f"> {MEM_PSI_WARN}%")

        self.cpu_warn_run = self.cpu_warn_run + 1 if s.cpu_psi_some_avg60 > CPU_PSI_WARN else 0
        self.cpu_crit_run = self.cpu_crit_run + 1 if s.cpu_psi_some_avg60 > CPU_PSI_CRIT else 0
        if self.cpu_crit_run >= CPU_CONSECUTIVE_SAMPLES:
            lv.cpu = CRITICAL
            lv.triggers["cpu"] = (f"CPU PSI some avg60 {s.cpu_psi_some_avg60:.1f}%", f"> {CPU_PSI_CRIT}% for {CPU_CONSECUTIVE_SAMPLES} samples")
        elif self.cpu_warn_run >= CPU_CONSECUTIVE_SAMPLES:
            lv.cpu = WARNING
            lv.triggers["cpu"] = (f"CPU PSI some avg60 {s.cpu_psi_some_avg60:.1f}%", f"> {CPU_PSI_WARN}% for {CPU_CONSECUTIVE_SAMPLES} samples")

        if s.disk_free_bytes < DISK_FREE_EMERGENCY:
            lv.disk = EMERGENCY
            lv.triggers["disk"] = (f"free {s.disk_free_bytes / 1e9:.2f} GB", f"< {DISK_FREE_EMERGENCY / 1e9:.0f} GB")
        elif s.disk_free_bytes < DISK_FREE_CRIT:
            lv.disk = CRITICAL
            lv.triggers["disk"] = (f"free {s.disk_free_bytes / 1e9:.1f} GB", f"< {DISK_FREE_CRIT / 1e9:.0f} GB")
        elif s.disk_free_bytes < DISK_FREE_WARN:
            lv.disk = WARNING
            lv.triggers["disk"] = (f"free {s.disk_free_bytes / 1e9:.1f} GB", f"< {DISK_FREE_WARN / 1e9:.0f} GB")
        return lv


# ---- Candidate selection ---------------------------------------------------
class RssHistory:
    """Per-tree RSS over the last samples, keyed by (root pid, start time)."""

    def __init__(self):
        self._h = {}

    def record(self, trees):
        live = set()
        for t in trees:
            key = (t.root_pid, t.start)
            live.add(key)
            self._h.setdefault(key, deque(maxlen=LEAK_WINDOW_SAMPLES)).append(t.rss)
        for key in list(self._h):
            if key not in live:
                del self._h[key]

    def leaking(self, tree):
        h = self._h.get((tree.root_pid, tree.start))
        return bool(h) and len(h) >= LEAK_WINDOW_SAMPLES and h[-1] - h[0] >= LEAK_GROWTH_BYTES


def candidate_reasons(tree, mem_total, history=None):
    reasons = []
    if mem_total and tree.rss >= CANDIDATE_RAM_FRACTION * mem_total:
        reasons.append("ram")
    if tree.cpu_cores >= CANDIDATE_CORES:
        reasons.append("cpu")
    if history is not None and history.leaking(tree):
        reasons.append("leak")
    return reasons


def select_candidates(trees, mem_total, history=None, exclude=()):
    """Candidates newest first. `exclude` = root pids already tried/paused."""
    cands = [t for t in trees
             if t.root_pid not in exclude and candidate_reasons(t, mem_total, history)]
    return sorted(cands, key=lambda t: t.start, reverse=True)


def select_candidate(trees, mem_total, history=None, exclude=()):
    cands = select_candidates(trees, mem_total, history, exclude)
    return cands[0] if cands else None


# ---- Actions and state -----------------------------------------------------
PAUSE_MAX_SECONDS = 300          # maximum SIGSTOP duration
NOTIFY_COOLDOWN_SECONDS = 600    # backstop between warning-to-warning messages
DISK_INTERVAL_SECONDS = 600
DISK_GROWTH_BYTES = 500 * MB     # growth between snapshots that counts as "clearly grew"
PASEO_LS_TTL_SECONDS = 60
PASEO_TIMEOUT_SECONDS = 30
DEFAULT_STATE_DIR = "~/.local/state/resource-watch"

SUGGESTION = ("Suggestion: run fewer parallel jobs, stop dev servers and headless "
              "browsers you do not need, and run smaller test subsets.")


def dir_size(path):
    total = 0
    for base, _dirs, files in os.walk(path, onerror=lambda e: None):
        for name in files:
            try:
                total += os.lstat(os.path.join(base, name)).st_size
            except OSError:
                pass
    return total


def _fmt_age(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}h{seconds % 3600 // 60:02d}m" if seconds >= 3600 else f"{seconds // 60}m{seconds % 60:02d}s"


class Watcher:
    def __init__(self, state_dir, paseo="paseo", send_signal=os.kill, clock=time.time,
                 sleep=time.sleep, dry_run=False, proc_root="/proc", disk_path="/",
                 worktrees_dir="~/.paseo/worktrees", cache_dirs=("~/.cache", "~/.npm"),
                 home=None, err=None, interval=60.0):
        self.state_dir = os.path.expanduser(state_dir)
        self.paseo, self.send_signal, self.clock, self.sleep = paseo, send_signal, clock, sleep
        self.dry_run, self.proc_root, self.disk_path = dry_run, proc_root, disk_path
        self.home = home or os.path.expanduser("~")
        self.worktrees_dir = worktrees_dir.replace("~", self.home, 1)
        self.cache_dirs = [d.replace("~", self.home, 1) for d in cache_dirs]
        self.err = err if err is not None else sys.stderr
        self.interval = interval
        os.makedirs(self.state_dir, exist_ok=True)
        self.log_path = os.path.join(self.state_dir, "decisions.jsonl")
        self.ledger_path = os.path.join(self.state_dir, "pause-ledger.json")
        self.tracker, self.history = LevelTracker(), RssHistory()
        self.prev_ticks, self.prev_time = {}, None
        self.mapping, self.mapping_time = {}, None
        self.paseo_ok = True
        self.tried = set()        # root pids already paused in this critical episode
        self.notified = {}        # (agent, kind) -> {"state": tuple, "t": time}
        self.owner_seen = set()   # (pid, start) of unattributed processes already reported
        self.disk_snapshot, self.disk_time = None, None
        self.disk_last_level = OK

    # -- logging ------------------------------------------------------------
    def log(self, event, **fields):
        rec = {"ts": self.clock(), "event": event, "dry_run": self.dry_run, **fields}
        try:
            with open(self.log_path, "a") as f:
                f.write(json.dumps(rec, sort_keys=True) + "\n")
        except OSError as e:  # e.g. ENOSPC: logging must never block resume
            print(f"resource-watch: log write failed: {e}", file=self.err, flush=True)

    def owner(self, message, **fields):
        """Owner channel: decision log plus stderr (journal under systemd)."""
        self.log("owner_notice", channel="owner", message=message, **fields)
        print(f"resource-watch: {message}", file=self.err, flush=True)

    # -- ledger and signals ---------------------------------------------------
    def load_ledger(self):
        try:
            with open(self.ledger_path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def save_ledger(self, entries):
        if self.dry_run:
            return
        tmp = self.ledger_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(entries, f)
        os.replace(tmp, self.ledger_path)

    def signal(self, pid, sig):
        name = signal.Signals(sig).name
        if self.dry_run:
            self.log("would_signal", pid=pid, signal=name)
            return True
        try:
            self.send_signal(pid, sig)
            return True
        except OSError as e:
            self.log("signal_failed", pid=pid, signal=name, error=str(e))
            return False

    def resume_entry(self, entry, procs, reason):
        """SIGCONT every pid of the entry that still exists with the same start time."""
        for item in entry["pids"]:
            p = procs.get(item["pid"])
            if p is not None and p.start == item["start"]:
                self.signal(item["pid"], signal.SIGCONT)
        self.log("resumed", root_pid=entry["root_pid"], agent=entry["agent"], reason=reason)

    def recover(self):
        """Startup: SIGCONT ledger pids that still match, then clear the ledger."""
        entries = self.load_ledger()
        if entries:
            procs = read_processes(self.proc_root)
            for e in entries:
                self.resume_entry(e, procs, "startup-recovery")
            self.save_ledger([])

    # -- paseo ----------------------------------------------------------------
    def refresh_mapping(self, force=False):
        now = self.clock()
        if not force and self.mapping_time is not None and now - self.mapping_time < PASEO_LS_TTL_SECONDS:
            return True
        try:
            r = subprocess.run([self.paseo, "ls", "--json"], capture_output=True, text=True,
                               timeout=PASEO_TIMEOUT_SECONDS)
            if r.returncode != 0:
                raise RuntimeError(f"exit {r.returncode}: {r.stderr.strip()[:200]}")
            self.mapping = parse_paseo_ls(r.stdout, self.home)
            self.mapping_time = now
            return True
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
            self.log("paseo_unreachable", error=str(e))
            return False

    def notify(self, agent, text, **fields):
        """Send text to an agent. Returns False when paseo send fails."""
        if self.dry_run:
            self.log("would_send", agent=agent, text=text, **fields)
            return True
        fd, path = tempfile.mkstemp(prefix="msg-", suffix=".txt", dir=self.state_dir)
        try:
            with os.fdopen(fd, "w") as f:
                f.write(text)
            r = subprocess.run([self.paseo, "send", "--behavior", "steer", "--no-wait", agent,
                                "--prompt-file", path], capture_output=True, text=True,
                               timeout=PASEO_TIMEOUT_SECONDS)
            ok = r.returncode == 0
            err = r.stderr.strip()[:200]
        except (OSError, subprocess.TimeoutExpired) as e:
            ok, err = False, str(e)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        self.log("sent" if ok else "send_failed", agent=agent, text=text, error=None if ok else err, **fields)
        if not ok:
            self.paseo_ok = False
        return ok

    # -- messages -------------------------------------------------------------
    def describe(self, tree, procs, level_word, levels, uptime):
        parts = []
        for res in ("memory", "cpu"):
            if res in levels.triggers:
                t, th = levels.triggers[res]
                parts.append(f"{res}: {t} ({th})")
        age = ""
        if uptime is not None:
            age = f", age {_fmt_age(max(0, uptime - tree.start / os.sysconf('SC_CLK_TCK')))}"
        return (f"Resource watcher {level_word}: your command `{tree.command[:120]}` (PID {tree.root_pid}) "
                f"and its {len(tree.pids)} process(es) use {tree.rss / MB:.0f} MB RSS and "
                f"{tree.cpu_cores:.1f} CPU cores{age}. Trigger: {'; '.join(parts) or 'n/a'}.")

    def msg_warning(self, base):
        return (base + " What happens next: no further warning unless the level becomes critical; "
                "at critical this process is paused and resumed automatically. " + SUGGESTION)

    def msg_paused(self, base):
        return (base + f" The process tree is now PAUSED (SIGSTOP) and resumes automatically when pressure "
                f"drops, or after {PAUSE_MAX_SECONDS // 60} minutes at most. " + SUGGESTION)

    # -- main tick --------------------------------------------------------------
    def uptime(self):
        try:
            return float(_read(os.path.join(self.proc_root, "uptime")).split()[0])
        except (OSError, ValueError, IndexError):
            return None

    def tick(self):
        now = self.clock()
        procs = read_processes(self.proc_root)
        try:
            self.tick_body(now, procs)
        except BaseException:
            self.expire_pauses(now, procs)  # a failed tick must still end overdue pauses
            raise

    def expire_pauses(self, now, procs):
        """Resume ledger entries past the pause limit or whose pids are gone; no notifications."""
        keep = []
        for e in self.load_ledger():
            if now - e["paused_at"] >= PAUSE_MAX_SECONDS:
                self.resume_entry(e, procs, "timeout-after-tick-failure")
            else:
                keep.append(e)
        self.save_ledger(keep)

    def tick_body(self, now, procs):
        elapsed = (now - self.prev_time) if self.prev_time else self.interval
        prev_ticks = self.prev_ticks
        trees = build_trees(procs, prev_ticks, max(elapsed, 1e-6))
        self.prev_ticks = {p.pid: p.cpu_ticks for p in procs.values()}
        self.prev_time = now
        self.history.record(trees)
        system = read_system(self.proc_root, self.disk_path)
        levels = self.tracker.update(system)
        load = max(levels.memory, levels.cpu)
        ledger = self.load_ledger()
        self.log("sample", load=LEVEL_NAMES[load], disk=LEVEL_NAMES[levels.disk],
                 mem_available=system.mem_available, mem_psi=system.mem_psi_full_avg60,
                 cpu_psi=system.cpu_psi_some_avg60, disk_free=system.disk_free_bytes)

        need_paseo = load != OK or levels.disk != OK or bool(ledger) or bool(self.notified)
        self.paseo_ok = self.refresh_mapping() if need_paseo else True

        ledger = self.handle_pauses(ledger, procs, load)
        if load == OK:
            self.tried.clear()
            self.owner_seen.clear()
        elif self.paseo_ok:
            self.handle_load(trees, procs, system, levels, load, ledger)
        if load != OK and self.paseo_ok:
            self.report_unattributed(procs, system, prev_ticks, elapsed)
        if self.paseo_ok:
            self.handle_resolved(load, levels.disk)
        self.handle_disk(levels, now)

    def handle_pauses(self, ledger, procs, load):
        keep = []
        now = self.clock()
        for e in ledger:
            alive = any((p := procs.get(i["pid"])) is not None and p.start == i["start"] for i in e["pids"])
            if not alive:
                self.log("pause_entry_gone", root_pid=e["root_pid"], agent=e["agent"])
                self.notified.pop((e["agent"], "load"), None)
                continue
            if not self.paseo_ok:
                reason = "paseo-unreachable"
            elif load == OK:
                reason = "normal"
            elif now - e["paused_at"] >= PAUSE_MAX_SECONDS:
                reason = "timeout"
            else:
                keep.append(e)
                continue
            self.resume_entry(e, procs, reason)
            self.tried.add(e["root_pid"])
            if reason == "paseo-unreachable":
                self.notified.pop((e["agent"], "load"), None)
            else:
                text = ("Resource watcher: your paused command (PID %d) has been resumed (%s). "
                        % (e["root_pid"], "pressure returned to normal" if reason == "normal"
                           else f"{PAUSE_MAX_SECONDS // 60}-minute pause limit reached"))
                if reason == "timeout":
                    text += " If pressure stays critical another command may be paused. " + SUGGESTION
                self.notify(e["agent"], text, kind="resumed", reason=reason, root_pid=e["root_pid"])
                if reason == "normal":
                    self.notified.pop((e["agent"], "load"), None)
                else:
                    self.notified[(e["agent"], "load")] = {"state": ("resumed", e["root_pid"], e["start"]), "t": now}
        if len(keep) != len(ledger) or not self.paseo_ok:
            self.save_ledger(keep)
        return keep

    def handle_load(self, trees, procs, system, levels, load, ledger):
        now = self.clock()
        paused_roots = {e["root_pid"] for e in ledger}
        if load == CRITICAL and paused_roots:
            return  # one tree paused at a time
        exclude = self.tried | paused_roots
        cand = select_candidate(trees, system.mem_total, self.history, exclude)
        if cand is None:
            if ("load", "none", load) not in self.owner_seen:
                self.owner_seen.add(("load", "none", load))
                self.owner(f"{LEVEL_NAMES[load]} load but no candidate tool tree", triggers=levels.triggers)
            return
        agent = agent_for_cwd(self.mapping, cand.cwd)
        if agent is None:
            if (cand.root_pid, cand.start) not in self.owner_seen:
                self.owner_seen.add((cand.root_pid, cand.start))
                self.owner(f"{LEVEL_NAMES[load]} load, candidate PID {cand.root_pid} "
                           f"({cand.command[:80]}) has no Paseo agent for cwd {cand.cwd}")
            return
        base = self.describe(cand, procs, LEVEL_NAMES[load], levels, self.uptime())
        key = (agent, "load")
        prev = self.notified.get(key)
        if load == WARNING:
            if prev is not None and not (prev["state"][0] == "warning" and prev["state"][1:] != (cand.root_pid, cand.start)
                                         and now - prev["t"] >= NOTIFY_COOLDOWN_SECONDS):
                return
            if self.notify(agent, self.msg_warning(base), kind="warning", root_pid=cand.root_pid):
                self.notified[key] = {"state": ("warning", cand.root_pid, cand.start), "t": now}
            return
        # CRITICAL: tell the agent first; never pause when no one can be told.
        if not self.notify(agent, self.msg_paused(base), kind="paused", root_pid=cand.root_pid):
            self.log("pause_skipped", reason="send-failed", root_pid=cand.root_pid)
            return
        entry = {"root_pid": cand.root_pid, "start": cand.start, "agent": agent, "paused_at": now,
                 "pids": [{"pid": pid, "start": procs[pid].start} for pid in cand.pids]}
        self.save_ledger(ledger + [entry])
        fresh = read_processes(self.proc_root)
        for pid in cand.pids:
            cur = fresh.get(pid)
            if cur is None or cur.start != procs[pid].start:
                self.log("stop_skipped", pid=pid, reason="start-time-mismatch")
                continue
            self.signal(pid, signal.SIGSTOP)
        self.notified[key] = {"state": ("paused", cand.root_pid, cand.start), "t": now}
        self.log("paused", root_pid=cand.root_pid, agent=agent, pids=cand.pids, triggers=levels.triggers)

    def handle_resolved(self, load, disk):
        for (agent, kind), info in list(self.notified.items()):
            if (kind == "load" and load == OK) or (kind == "disk" and disk == OK):
                self.notify(agent, "Resource watcher: the problem has cleared; resource levels are back to "
                            "normal. No action needed.", kind="resolved", resource=kind)
                self.notified.pop((agent, kind), None)

    def report_unattributed(self, procs, system, prev_ticks, elapsed):
        for p in unattributed_heavy(procs, system.mem_total, prev_ticks, max(elapsed, 1e-6)):
            if (p.pid, p.start) not in self.owner_seen:
                self.owner_seen.add((p.pid, p.start))
                self.owner(f"unattributed heavy process PID {p.pid} ({p.cmdline[:80] or p.comm}) "
                           f"RSS {p.rss / MB:.0f} MB; not under a Paseo agent, not touched",
                           pid=p.pid, rss=p.rss)

    # -- disk -----------------------------------------------------------------
    def snapshot_disk(self):
        sizes = {}
        try:
            names = sorted(os.listdir(self.worktrees_dir))
        except OSError:
            names = []
        for n in names:  # layout: worktrees/<hash>/<name>, the level agent cwds use
            hdir = os.path.join(self.worktrees_dir, n)
            try:
                subs = sorted(os.listdir(hdir)) if os.path.isdir(hdir) else []
            except OSError:
                subs = []
            for sub in subs:
                path = os.path.join(hdir, sub)
                if os.path.isdir(path):
                    sizes[path] = dir_size(path)
        for path in self.cache_dirs:
            if os.path.isdir(path):
                sizes[path] = dir_size(path)
        return sizes

    def handle_disk(self, levels, now):
        emergency = levels.disk == EMERGENCY
        escalated = emergency and self.disk_last_level != EMERGENCY
        if not escalated and self.disk_time is not None and now - self.disk_time < DISK_INTERVAL_SECONDS:
            return
        old, self.disk_snapshot = self.disk_snapshot, self.snapshot_disk()
        span = (now - self.disk_time) if self.disk_time is not None else 0
        self.disk_time = now
        self.disk_last_level = levels.disk
        self.log("disk_snapshot", sizes=self.disk_snapshot, level=LEVEL_NAMES[levels.disk])
        if levels.disk == OK:
            return
        trig, th = levels.triggers["disk"]
        if emergency:  # always reaches the owner, even when Paseo is unreachable
            self.owner(f"URGENT: disk almost full ({trig}, {th})")
        if (old is None and not emergency) or not self.paseo_ok:
            return
        grown = [] if old is None else sorted(
            ((self.disk_snapshot[p] - old.get(p, 0), p) for p in self.disk_snapshot
             if self.disk_snapshot[p] - old.get(p, 0) >= DISK_GROWTH_BYTES), reverse=True)
        agents = {}
        for growth, path in grown:
            agent = agent_for_cwd(self.mapping, path)
            if agent:
                agents.setdefault(agent, []).append((growth, path))
        if emergency:
            self.disk_emergency(agents, trig, th, span, now)
            return
        if not agents:
            self.owner(f"disk {LEVEL_NAMES[levels.disk]} ({trig}, {th}); no attributable worktree grew",
                       grown=[p for _g, p in grown])
            return
        for agent, items in agents.items():
            key = (agent, "disk")
            if self.notified.get(key, {}).get("state") == ("disk", levels.disk):
                continue
            detail = "; ".join(f"{p} grew {g / MB:.0f} MB in {DISK_INTERVAL_SECONDS // 60} min" for g, p in items)
            text = (f"Resource watcher disk {LEVEL_NAMES[levels.disk]}: root filesystem {trig} ({th}). "
                    f"Growth in your worktree: {detail}. What happens next: this is a notification only; "
                    f"nothing is paused or deleted, and no further message unless the level changes. "
                    f"Suggestion: delete build outputs, node_modules caches, logs and test artifacts you "
                    f"no longer need.")
            if self.notify(agent, text, kind="disk", level=LEVEL_NAMES[levels.disk]):
                self.notified[key] = {"state": ("disk", levels.disk), "t": now}

    def disk_emergency(self, agents, trig, th, span, now):
        """Below DISK_FREE_EMERGENCY: tell the agents whose worktree grew, else every agent.
        Repeats on every disk check (DISK_INTERVAL_SECONDS) while the level stays."""
        targets = agents or {a: [] for a in sorted(set(self.mapping.values()))}
        for agent, items in targets.items():
            if items:
                mins = max(1, round(span / 60))
                why = "Growth in your worktree: " + "; ".join(
                    f"{p} grew {g / MB:.0f} MB in {mins} min" for g, p in items) + "."
            else:
                why = ("No single worktree clearly grew, so every running agent gets this message. "
                       "Check whether your work writes large files.")
            text = (f"URGENT: DISK ALMOST FULL. Resource watcher: root filesystem {trig} ({th}). "
                    f"When the disk is full, writes fail for every agent: builds, git, logs and "
                    f"session files. {why} Do this now: stop any command that writes large output, "
                    f"then delete build outputs, node_modules, caches, logs and test artifacts you no "
                    f"longer need. Nothing is paused or deleted automatically. This message repeats "
                    f"every {DISK_INTERVAL_SECONDS // 60} min while free space stays below the limit.")
            if self.notify(agent, text, kind="disk", level="emergency"):
                self.notified[(agent, "disk")] = {"state": ("disk", EMERGENCY), "t": now}

    # -- loop -----------------------------------------------------------------
    def run(self, once=False):
        self.recover()

        def stop(signum, _frame):
            self.recover()  # resume every ledger entry before exit
            sys.exit(0)
        if not once:
            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, stop)
        while True:
            try:
                self.tick()
            except Exception as e:  # keep watching; log and continue
                self.log("tick_error", error=repr(e))
                print(f"resource-watch: tick error: {e!r}", file=self.err, flush=True)
            if once:
                return
            self.sleep(self.interval)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Host resource watcher")
    ap.add_argument("--interval", type=float, default=60.0, help="seconds between samples")
    ap.add_argument("--once", action="store_true", help="run one sample and exit")
    ap.add_argument("--dry-run", action="store_true", help="no signals, no sends; log intended actions")
    ap.add_argument("--state-dir", default=DEFAULT_STATE_DIR)
    ap.add_argument("--paseo", default="paseo", help="paseo executable")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="override a threshold constant, e.g. MEM_AVAIL_WARN=2147483648 (repeatable)")
    a = ap.parse_args(argv)
    for item in a.set:
        name, _, value = item.partition("=")
        if not name.isupper() or not isinstance(globals().get(name), (int, float)):
            ap.error(f"--set: unknown numeric constant {name!r}")
        try:
            globals()[name] = type(globals()[name])(float(value))
        except ValueError:
            ap.error(f"--set: bad value for {name}: {value!r}")
    Watcher(a.state_dir, paseo=a.paseo, dry_run=a.dry_run, interval=a.interval).run(once=a.once)


if __name__ == "__main__":
    main()
