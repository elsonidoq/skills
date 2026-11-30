import tempfile
import unittest

import watcher


class SetFlagTest(unittest.TestCase):
    def test_set_overrides_constant(self):
        old = watcher.MEM_AVAIL_WARN
        try:
            with tempfile.TemporaryDirectory() as d:
                watcher.main(["--once", "--dry-run", "--state-dir", d, "--paseo", "/nonexistent",
                              "--set", "MEM_AVAIL_WARN=1000"])
            self.assertEqual(watcher.MEM_AVAIL_WARN, 1000)
        finally:
            watcher.MEM_AVAIL_WARN = old

    def test_unknown_name_rejected(self):
        with self.assertRaises(SystemExit):
            watcher.main(["--once", "--set", "NOPE=1"])


if __name__ == "__main__":
    unittest.main()
