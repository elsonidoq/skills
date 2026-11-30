"""Host resource watcher: sampler and selection core (see DESIGN.md).

Pure functions only: no signals, no paseo calls, no actions. /proc and the
filesystem root are injectable so tests can use fixture trees.
"""
import json
import os
from collections import deque
from dataclasses import dataclass, field

# ---- Tunable thresholds (all in one place) ---------------------------------
GIB = 1024 ** 3
MB = 1024 ** 2
MEM_AVAIL_WARN = 2.5 * GIB
MEM_AVAIL_CRIT = 1.2 * GIB
MEM_PSI_WARN = 10.0          # memory PSI "full" avg60, percent
MEM_PSI_CRIT = 30.0
CPU_PSI_WARN = 60.0          # cpu PSI "some" avg60, percent
CPU_PSI_CRIT = 85.0
CPU_CONSECUTIVE_SAMPLES = 3
DISK_FREE_WARN = 8 * 10 ** 9  # bytes
DISK_FREE_CRIT = 3 * 10 ** 9
CANDIDATE_RAM_FRACTION = 0.10
CANDIDATE_CORES = 1.0
LEAK_GROWTH_BYTES = 300 * MB
LEAK_WINDOW_SAMPLES = 10
AGENT_COMMS = ("pi", "claude")
PROTECTED_COMMS = ("pi", "claude", "systemd", "init")
PROTECTED_CMDLINE_WORDS = ("paseo",)  # Paseo daemon/CLI processes

OK, WARNING, CRITICAL = 0, 1, 2
LEVEL_NAMES = {OK: "ok", WARNING: "warning", CRITICAL: "critical"}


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
    head = [p.comm] + p.cmdline.split(" ")[:2]
    return any(w in tok for w in PROTECTED_CMDLINE_WORDS for tok in head)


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
    Returns trees whose root is not protected. Processes with no agent ancestor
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
            if is_protected(root):
                continue
            tree = ToolTree(rpid, root.start, agent.pid, agent.cwd, root.cmdline or root.comm)
            stack = [rpid]
            while stack:
                p = procs[stack.pop()]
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

        if s.disk_free_bytes < DISK_FREE_CRIT:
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
