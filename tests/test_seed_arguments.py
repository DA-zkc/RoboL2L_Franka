"""Exercise the harness's nargs seed boundary, including non-contiguous sweeps."""
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from player.context import seeds_arg, seeds_argv
from player.journal import assemble
from tests.player_helpers import PlayerCase


class SeedArgumentFormatting(unittest.TestCase):
    def test_cli_tokens_preserve_contiguous_and_noncontiguous_seed_sets(self):
        for seeds, expected in (
            (list(range(51, 66)), ["51-65"]),
            (list(range(51, 64)) + [65, 81], ["51-63", "65", "81"]),
            ([70, 66, 68], ["66", "68", "70"]),
            ([51], ["51"]),
        ):
            with self.subTest(seeds=seeds):
                self.assertEqual(seeds_argv(seeds), expected)

    def test_historical_ledger_format_is_unchanged(self):
        self.assertEqual(seeds_arg([51, 52, 53]), "51-53")
        self.assertEqual(seeds_arg([81, 51, 52, 65]), "51,52,65,81")


class SeedSweepArguments(PlayerCase):
    seeds_dev = tuple(range(51, 64)) + (65, 81)
    seeds_unseen = (66, 68, 70)

    def execute_fake_with_python(self, argv, env, cwd, timeout):
        # Invoke the same fake executable through Python for Windows portability.
        # Gate command construction, ledger writes and fake CLI parsing stay real.
        done = subprocess.run([sys.executable, *argv], env=env, cwd=cwd, timeout=timeout,
                              text=True, capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return "completed", done.returncode, 0.0

    def test_development_and_unseen_sweeps_use_separate_tokens_and_keep_ledger_text(self):
        passing = ",".join(str(n) for n in self.seeds_dev + self.seeds_unseen)
        rel = self.program("v00_initial.py", "# PASS: " + passing)
        self.pre_a("v00"); self.pre_b("v00", rel)
        with patch("player.gate._execute", side_effect=self.execute_fake_with_python):
            self.assertEqual(self.launch("v00", rel), 0)
            self.post("v00")
            (self.task / "fix_code.py").write_bytes((self.task / rel).read_bytes())
            self.assertEqual(self.launch("unseen"), 0)
        attempts = assemble(self.ledger.read())
        for version, expected, tokens in (
            ("v00", self.seeds_dev, ["51-63", "65", "81"]),
            ("unseen", self.seeds_unseen, ["66", "68", "70"]),
        ):
            with self.subTest(version=version):
                run = attempts[version]["runs"][0]
                command = run["command"]
                self.assertEqual(command[command.index("--seeds") + 1:command.index("--program")], tokens)
                self.assertEqual(run["seeds"], list(expected))
                self.assertEqual(run["seeds_arg"], seeds_arg(expected))
                self.assertEqual(run["end"]["outcome"]["task_success"], len(expected))
                self.assertEqual(run["end"]["outcome"]["missing_seeds"], [])

    def fake_batch(self, seed_tokens, *, extra=()):
        rel = self.program("v00_parser.py", "# PASS: 51,52,53,65,81")
        output = self.tmp / "parser-output"
        results = self.tmp / "parser-results.jsonl"
        command = [sys.executable, str(self.aspire / ".venv-libero/bin/cap-harness"),
                   "run-batch", "--seeds", *seed_tokens,
                   "--program", str(self.task / rel), "--output-root", str(output),
                   "--results-jsonl", str(results), *extra]
        return subprocess.run(command, text=True, capture_output=True), output, results

    def test_fake_harness_rejects_comma_lists_before_running(self):
        done, output, results = self.fake_batch(["51,53,81"])
        self.assertEqual(done.returncode, 2)
        self.assertIn("not comma lists", done.stderr)
        self.assertFalse(output.exists())
        self.assertFalse(results.exists())

    def test_fake_harness_accepts_multiple_integer_and_range_tokens(self):
        done, _, results = self.fake_batch(["51-53", "65", "81"])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([json.loads(line)["seed"] for line in results.read_text().splitlines()],
                         [51, 52, 53, 65, 81])

    def test_fake_harness_matches_argparse_last_seeds_option_wins(self):
        done, _, results = self.fake_batch(["51,53,81"], extra=("--seeds", "51", "53", "81"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([json.loads(line)["seed"] for line in results.read_text().splitlines()], [51, 53, 81])


if __name__ == "__main__":
    unittest.main()
