"""Exercise the monitor without touching the real lab logs."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class MonitorTest(unittest.TestCase):
    def test_creates_valid_snapshot_and_history(self):
        script = Path(__file__).with_name('monitor_lab.py')
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home)
            result = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            directory = Path(home) / 'lab/logs/monitoring'
            latest = json.loads((directory / 'latest.json').read_text(encoding='utf-8'))
            history = (directory / 'status.jsonl').read_text(encoding='utf-8').splitlines()
            self.assertEqual(json.loads(history[0]), latest)
            self.assertIsInstance(latest['warnings'], list)
            self.assertIn('tailscale_service', latest)
            self.assertIn('windows_c_free_gib', latest)


if __name__ == '__main__':
    unittest.main()
