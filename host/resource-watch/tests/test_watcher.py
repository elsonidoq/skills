import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import watcher as w

PAGE = 4096


def add_proc(root, pid, ppid, comm, rss_mb=1, ticks=0, start=100, cmd=None, cwd="/tmp"):
    d = os.path.join(root, str(pid))
    os.makedirs(d, exist_ok=True)
    rest = ["S", str(ppid)] + ["0"] * 9 + [str(ticks), "0", "0", "0", "0", "0", "0", "0",
                                            str(start), "0", str(rss_mb * 1024 * 1024 // PAGE)]
    with open(os.path.join(d, "stat"), "w") as f:
        f.write(f"{pid} ({comm}) " + " ".join(rest) + "\n")
    with open(os.path.join(d, "cmdline"), "w") as f:
        f.write("\0".join((cmd or comm).split(" ")) + "\0")
    os.symlink(cwd, os.path.join(d, "cwd"))


def tree_fixture(root):
    add_proc(root, 1, 0, "systemd")
    add_proc(root, 2, 0, "kthreadd", rss_mb=0)
    add_proc(root, 3, 2, "kworker", rss_mb=0)
    add_proc(root, 10, 1, "pi", rss_mb=200, cwd="/work/a")
    add_proc(root, 11, 10, "bash", rss_mb=5, start=500, cmd="bash -c npm test")
    add_proc(root, 12, 11, "node", rss_mb=700, ticks=0, start=510, cmd="node vitest")
    add_proc(root, 13, 10, "make", rss_mb=50, start=300)
    add_proc(root, 14, 1, "paseo", rss_mb=300)
    add_proc(root, 15, 14, "node", rss_mb=300)
    add_proc(root, 20, 1, "stress", rss_mb=900, cmd="stress --vm 1")
    add_proc(root, 21, 10, "pi", rss_mb=10)  # nested agent: protected root


class SystemTests(unittest.TestCase):
    def test_read_system(self):
        with tempfile.TemporaryDirectory() as r:
            os.makedirs(os.path.join(r, "pressure"))
            open(os.path.join(r, "meminfo"), "w").write(
                "MemTotal: 8000000 kB\nMemAvailable: 1000000 kB\nSwapTotal: 100 kB\nSwapFree: 40 kB\n")
            open(os.path.join(r, "pressure", "memory"), "w").write(
                "some avg10=1.00 avg60=5.00 avg300=0.00 total=1\nfull avg10=0.00 avg60=12.50 avg300=0.00 total=1\n")
            open(os.path.join(r, "pressure", "cpu"), "w").write(
                "some avg10=1.00 avg60=70.25 avg300=0.00 total=1\n")
            s = w.read_system(r, r)
            self.assertEqual(s.mem_available, 1000000 * 1024)
            self.assertEqual(s.swap_free, 40 * 1024)
            self.assertEqual(s.mem_psi_full_avg60, 12.5)
            self.assertEqual(s.cpu_psi_some_avg60, 70.25)
            self.assertGreater(s.disk_free_bytes, 0)

    def test_missing_psi_is_zero(self):
        with tempfile.TemporaryDirectory() as r:
            open(os.path.join(r, "meminfo"), "w").write("MemAvailable: 5 kB\n")
            s = w.read_system(r, r)
            self.assertEqual(s.mem_psi_full_avg60, 0.0)


class LevelTests(unittest.TestCase):
    def sys(self, **kw):
        base = dict(mem_available=8 * w.GIB, disk_free_bytes=100 * 10 ** 9)
        base.update(kw)
        return w.SystemState(**base)

    def test_memory_levels(self):
        t = w.LevelTracker()
        self.assertEqual(t.update(self.sys()).memory, w.OK)
        self.assertEqual(t.update(self.sys(mem_available=int(0.75 * w.GIB))).memory, w.WARNING)
        self.assertEqual(t.update(self.sys(mem_available=int(0.25 * w.GIB))).memory, w.CRITICAL)
        self.assertEqual(t.update(self.sys(mem_psi_full_avg60=11)).memory, w.WARNING)
        self.assertEqual(t.update(self.sys(mem_psi_full_avg60=31)).memory, w.CRITICAL)

    def test_disk_levels(self):
        t = w.LevelTracker()
        self.assertEqual(t.update(self.sys(disk_free_bytes=7 * 10 ** 9)).disk, w.WARNING)
        self.assertEqual(t.update(self.sys(disk_free_bytes=2 * 10 ** 9)).disk, w.CRITICAL)
        self.assertEqual(t.update(self.sys(disk_free_bytes=5 * 10 ** 8)).disk, w.EMERGENCY)

    def test_cpu_needs_three_consecutive(self):
        t = w.LevelTracker()
        hot = self.sys(cpu_psi_some_avg60=70)
        self.assertEqual(t.update(hot).cpu, w.OK)
        self.assertEqual(t.update(hot).cpu, w.OK)
        self.assertEqual(t.update(self.sys(cpu_psi_some_avg60=10)).cpu, w.OK)  # resets
        t.update(hot); t.update(hot)
        self.assertEqual(t.update(hot).cpu, w.WARNING)

    def test_cpu_critical_after_three(self):
        t = w.LevelTracker()
        crit = self.sys(cpu_psi_some_avg60=90)
        t.update(crit); t.update(crit)
        lv = t.update(crit)
        self.assertEqual(lv.cpu, w.CRITICAL)
        self.assertIn("cpu", lv.triggers)

    def test_cpu_critical_run_counts_for_warning_run(self):
        t = w.LevelTracker()
        t.update(self.sys(cpu_psi_some_avg60=70))
        t.update(self.sys(cpu_psi_some_avg60=90))
        self.assertEqual(t.update(self.sys(cpu_psi_some_avg60=90)).cpu, w.WARNING)


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        tree_fixture(self.root)
        self.procs = w.read_processes(self.root, PAGE)

    def tearDown(self):
        self.tmp.cleanup()

    def test_parse_stat_comm_with_spaces(self):
        pid, comm, ppid, ticks, start, rss = w.parse_stat(
            "5 (a b) c) S 1 " + " ".join(["0"] * 9) + " 7 3 0 0 0 0 0 0 99 0 12\n")
        self.assertEqual((pid, comm, ppid, ticks, start, rss), (5, "a b) c", 1, 10, 99, 12))

    def test_read_processes(self):
        p = self.procs[12]
        self.assertEqual((p.ppid, p.rss, p.start, p.comm), (11, 700 * 2 ** 20, 510, "node"))
        self.assertEqual(self.procs[10].cwd, "/work/a")

    def test_attribution(self):
        self.assertEqual(w.nearest_agent(self.procs, 12).pid, 10)
        self.assertIsNone(w.nearest_agent(self.procs, 15))
        self.assertIsNone(w.nearest_agent(self.procs, 20))

    def test_nested_agents_never_in_tool_tree(self):
        r = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(r, ignore_errors=True))
        add_proc(r, 1, 0, "systemd")
        add_proc(r, 10, 1, "pi", cwd="/work/a")
        add_proc(r, 11, 10, "python3", start=11)
        add_proc(r, 12, 11, "node", start=12)
        add_proc(r, 13, 12, "claude", start=13)
        add_proc(r, 14, 13, "bash", start=14)
        add_proc(r, 20, 1, "pi", cwd="/work/b")
        add_proc(r, 21, 20, "MainThread", start=21, cmd="node runner")
        add_proc(r, 22, 21, "claude", start=22)
        add_proc(r, 23, 22, "make", start=23)
        procs = w.read_processes(r, PAGE)
        trees = {t.root_pid: t for t in w.build_trees(procs, clk_tck=100)}
        self.assertEqual(trees[11].pids and sorted(trees[11].pids), [11, 12])
        self.assertEqual(trees[21].pids, [21])
        self.assertEqual(trees[14].agent_pid, 13)  # nested agent starts its own attribution
        self.assertEqual(trees[23].agent_pid, 22)

    def test_paseo_daemon_protected_but_tool_paths_not(self):
        r = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(r, ignore_errors=True))
        add_proc(r, 5, 1, "Paseo Daemon", cmd="Paseo Daemon")
        add_proc(r, 6, 5, "MainThread", cmd="node --disable-warning=DEP0040 /x/bin/paseo daemon run")
        add_proc(r, 7, 1, "python3", cmd="python3 /home/dev/.paseo/worktrees/h/n/run.py")
        procs = w.read_processes(r, PAGE)
        self.assertTrue(w.is_protected(procs[5]))
        self.assertTrue(w.is_protected(procs[6]))
        self.assertFalse(w.is_protected(procs[7]))

    def test_protected(self):
        for pid in (1, 2, 3, 10, 14, 21):
            self.assertTrue(w.is_protected(self.procs[pid]), pid)
        self.assertFalse(w.is_protected(self.procs[12]))

    def test_trees_group_and_aggregate(self):
        prev = {12: 0, 11: 0}
        self.procs[12].cpu_ticks = 60 * 100 * 2  # 2 cores over 60s at 100 Hz
        trees = {t.root_pid: t for t in w.build_trees(self.procs, prev, 60, 100)}
        self.assertEqual(set(trees), {11, 13})  # not 21 (agent), not 15/20
        t = trees[11]
        self.assertEqual(sorted(t.pids), [11, 12])
        self.assertEqual(t.rss, 705 * 2 ** 20)
        self.assertAlmostEqual(t.cpu_cores, 2.0)
        self.assertEqual(t.cwd, "/work/a")

    def test_unattributed_heavy(self):
        out = w.unattributed_heavy(self.procs, 4000 * 2 ** 20, {}, 60, 100)
        self.assertEqual([p.pid for p in out], [20])


class SelectionTests(unittest.TestCase):
    def tree(self, pid, start, rss_mb=1, cores=0.0):
        return w.ToolTree(pid, start, 10, "/x", "cmd", [pid], rss_mb * 2 ** 20, cores)

    def test_newest_candidate_wins(self):
        total = 1000 * 2 ** 20
        trees = [self.tree(1, 100, rss_mb=500), self.tree(2, 300, rss_mb=150),
                 self.tree(3, 400, rss_mb=50), self.tree(4, 200, cores=1.5)]
        self.assertEqual(w.select_candidate(trees, total).root_pid, 2)
        self.assertEqual(w.select_candidate(trees, total, exclude={2}).root_pid, 4)
        self.assertEqual([t.root_pid for t in w.select_candidates(trees, total)], [2, 4, 1])

    def test_none_when_below_limits(self):
        self.assertIsNone(w.select_candidate([self.tree(1, 1, rss_mb=50, cores=0.5)], 1000 * 2 ** 20))

    def test_leak_detection(self):
        h = w.RssHistory()
        for i in range(10):
            h.record([self.tree(1, 100, rss_mb=10 + i * 40)])
        t = self.tree(1, 100, rss_mb=370)
        self.assertEqual(w.candidate_reasons(t, 10 ** 12, h), ["leak"])
        h2 = w.RssHistory()
        for i in range(9):
            h2.record([self.tree(1, 100, rss_mb=10 + i * 100)])
        self.assertEqual(w.candidate_reasons(t, 10 ** 12, h2), [])  # window not full
        h3 = w.RssHistory()
        for i in range(10):
            h3.record([self.tree(1, 100, rss_mb=10 + i * 10)])
        self.assertEqual(w.candidate_reasons(t, 10 ** 12, h3), [])  # growth < 300MB


class MappingTests(unittest.TestCase):
    def test_parse_and_lookup(self):
        with tempfile.TemporaryDirectory() as r:
            home = os.path.join(r, "home")
            os.makedirs(os.path.join(home, "p", "sub"))
            os.makedirs(os.path.join(r, "other"))
            os.symlink(os.path.join(r, "other"), os.path.join(r, "link"))
            text = ('[{"id":"A","cwd":"~/p"},{"id":"B","cwd":"~/p/sub"},'
                    f'{{"id":"C","cwd":"{r}/link"}},{{"id":"D"}}]')
            m = w.parse_paseo_ls(text, home=home)
            self.assertEqual(w.agent_for_cwd(m, os.path.join(home, "p")), "A")
            self.assertEqual(w.agent_for_cwd(m, os.path.join(home, "p", "sub")), "B")  # exact
            self.assertEqual(w.agent_for_cwd(m, os.path.join(home, "p", "sub", "deep")), "B")
            self.assertEqual(w.agent_for_cwd(m, os.path.join(r, "other")), "C")  # realpath
            self.assertIsNone(w.agent_for_cwd(m, os.path.join(r, "nothing")))
            self.assertIsNone(w.agent_for_cwd(m, ""))


if __name__ == "__main__":
    unittest.main()
