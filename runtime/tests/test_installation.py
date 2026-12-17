"""Portable packaging and entry inspection; no installation or global changes."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]


class PackagingTests(unittest.TestCase):
    def test_only_live_product_resources_packaged(self):
        config = tomllib.loads((ROOT/'runtime/pyproject.toml').read_text())
        self.assertEqual(config['project']['dependencies'], [
            'PyYAML==6.0.3', 'langgraph==1.2.21', 'langgraph-checkpoint-sqlite==3.1.3',
            'opentelemetry-api==1.45.2', 'opentelemetry-sdk==1.45.2',
            'opentelemetry-exporter-otlp-proto-http==1.45.2'])
        self.assertEqual(config['tool']['setuptools']['package-data']['coherence_workflow'], ['schemas/*.json'])
        host_files = config['tool']['setuptools']['data-files']['share/coherence-workflow/pi-host']
        self.assertIn('pi-host/sdk-resolution.mjs', host_files)
        for path in host_files:
            self.assertTrue((ROOT/'runtime'/path).is_file())
        self.assertEqual(config['project']['scripts']['coordinate-implementation'], 'coherence_workflow.cli:main')
        self.assertEqual(config['project']['scripts']['coherence-status'], 'coherence_workflow.status_cli:main')

    def test_global_install_preserves_foreign_commands_before_creating_prefix(self):
        for name in ('coordinate-implementation', 'coherence-status'):
            with self.subTest(name=name):
                self.check_global_command_conflict(name)

    def check_global_command_conflict(self, name):
        with tempfile.TemporaryDirectory(prefix='coherence-global-conflict-') as directory:
            home = Path(directory)
            command = home / '.local/bin' / name
            command.parent.mkdir(parents=True)
            command.write_text('foreign command\n')
            prefix = home / 'runtime'
            result = subprocess.run([str(ROOT/'scripts/install-workflow.sh'), '--prefix', str(prefix),
                                     '--allow-network', '--global'],
                                    env=dict(os.environ, HOME=str(home), PI_CODING_AGENT_DIR=str(home/'agent')),
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn('existing/foreign destination preserved', result.stderr)
            self.assertEqual(command.read_text(), 'foreign command\n')
            self.assertFalse(prefix.exists(), 'conflicts must stop before downloads or installation')

    def test_wrong_python_version_stops_before_installation(self):
        with tempfile.TemporaryDirectory(prefix='coherence-wrong-python-') as directory:
            home = Path(directory)
            python = home / 'python-not-312'
            python.write_text('#!/bin/sh\nexit 1\n')
            python.chmod(0o700)
            prefix = home / 'runtime'
            result = subprocess.run([str(ROOT/'scripts/install-workflow.sh'), '--prefix', str(prefix),
                                     '--allow-network'],
                                    env=dict(os.environ, HOME=str(home), PYTHON=str(python)),
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn('Python 3.12 required', result.stderr)
            self.assertFalse(prefix.exists(), 'a wrong Python must stop before downloads or installation')

    def test_global_install_links_bridge_outside_project_discovery(self):
        with tempfile.TemporaryDirectory(prefix='coherence-global-bridge-') as directory:
            home = Path(directory)
            bin_dir = home / 'test-bin'
            bin_dir.mkdir()
            # Stub only provisioning commands: run the real link installation,
            # with no downloads, package installs or changes to the user's home.
            python = bin_dir / 'python3'
            python.write_text('''#!/bin/sh
if [ "$1" = -c ]; then exit 0; fi
mkdir -p "$3/bin"
printf '#!/bin/sh\\nif [ "$1" = -c ]; then printf "%%s\\\\n" "$TEST_HOST"; fi\\n' > "$3/bin/python"
chmod +x "$3/bin/python"
''')
            python.chmod(0o700)
            npm = bin_dir / 'npm'
            npm.write_text('#!/bin/sh\nexit 0\n')
            npm.chmod(0o700)
            prefix = home / 'runtime'
            agent = home / 'agent'
            result = subprocess.run([str(ROOT/'scripts/install-workflow.sh'), '--prefix', str(prefix),
                                     '--allow-network', '--global'],
                                    env=dict(os.environ, HOME=str(home), PI_CODING_AGENT_DIR=str(agent),
                                             PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
                                             PYTHON=str(python), TEST_HOST=str(home/'host')),
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            bridge = agent / 'extensions/coordinate-implementation-bridge.js'
            self.assertEqual(bridge.readlink(), ROOT/'runtime/pi-extensions/coordinate-implementation-bridge.js')
            self.assertTrue(bridge.is_file())
            # The installer resolves the prefix parent (npm ci fails across symlinks such as macOS /var).
            self.assertEqual((home / '.local/bin/coherence-status').readlink(), prefix.parent.resolve() / prefix.name / 'bin/coherence-status')
            self.assertFalse((ROOT/'.pi/extensions/coordinate-implementation-bridge.js').exists())

    def test_actual_entry_help_from_unrelated_directory(self):
        with tempfile.TemporaryDirectory(prefix='coherence-simplification-03-help-') as directory:
            result = subprocess.run([str(ROOT/'scripts/coordinate-implementation'), '--help'], cwd=directory,
                                    env=dict(os.environ, COHERENCE_PYTHON=sys.executable), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('start', result.stdout)
        self.assertNotIn('manifest', result.stdout)
