import json
import subprocess
import sys
import unittest
from .test_contracts import FIXTURES

class CliTest(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'task_proposer', *args], capture_output=True, text=True)

    def test_explicit_fixture_validation(self):
        result = self.run_cli('check-contracts', '--examples', str(FIXTURES), '--allow-examples')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['validated'], 11)

    def test_fixtures_are_not_production_by_default(self):
        self.assertNotEqual(self.run_cli('check-contracts', '--examples', str(FIXTURES)).returncode, 0)

    def test_lightweight_help(self):
        self.assertEqual(self.run_cli('--help').returncode, 0)

    def test_unimplemented_command_does_not_succeed(self):
        self.assertNotEqual(self.run_cli('tick').returncode, 0)
