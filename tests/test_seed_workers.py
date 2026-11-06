"""Run the real Player wrapper against a batch-shaped offline harness."""
import json
from dataclasses import replace
from unittest.mock import patch

from player import check, context
from player.gate import GateRefused, run_version
from player.journal import assemble
from tests.player_helpers import PlayerCase


class SeedWorkers(PlayerCase):
    seeds_dev = tuple(range(51, 66))
    seeds_unseen = tuple(range(66, 81))

    def configure(self, workers):
        path = self.run_root / "campaign.json"
        settings = json.loads(path.read_text())
        settings["seed_workers"] = workers
        path.write_text(json.dumps(settings))
        self.ctx = context.build(aspire_root=self.aspire, run_root=self.run_root,
                                 **self.ctx.meta, gpu="0")

    def start(self, marker=""):
        rel = self.program("v00_initial.py", "# PASS: " + ",".join(map(str, range(51, 81))) + "\n" + marker)
        self.pre_a("v00"); self.pre_b("v00", rel)
        return rel

    def test_default_and_invalid_configuration(self):
        self.assertEqual(self.ctx.seed_workers, 4)
        self.assertEqual(context.read_campaign(self.run_root)["seed_workers"], 4)
        for value in (0, -1, True, "15", 1.5, None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "positive integer"):
                self.configure(value)

    def test_default_four_and_seed_count_cap(self):
        rel = self.start()
        self.assertEqual(self.launch("v00", rel), 0)
        run = assemble(self.ledger.read())["v00"]["runs"][0]
        self.assertEqual(run["worker_contract"]["effective"], 4)
        self.assertEqual(run["command"][run["command"].index("--workers") + 1], "4")

    def test_fifteen_development_and_unseen_with_immutable_receipts(self):
        self.configure(15)
        rel = self.start()
        self.assertEqual(self.launch("v00", rel), 0)
        self.post("v00")
        (self.task / "fix_code.py").write_bytes((self.task / rel).read_bytes())
        self.assertEqual(self.launch("unseen"), 0)
        for attempt in assemble(self.ledger.read()).values():
            run = attempt["runs"][0]
            self.assertEqual(run["worker_contract"]["effective"], 15)
            self.assertEqual(run["end"]["batch_validation"]["problems"], [])
        receipt = run["end"]["batch_validation"]["receipt"]
        (self.task / receipt["path"]).write_text("{}")
        self.assertTrue(any("receipt changed" in p for p in check.audit(self.ctx, self.ledger)[0]))

    def test_more_workers_than_seeds_caps_effective_count(self):
        self.configure(30)
        self.assertEqual(self.launch("v00", self.start()), 0)
        self.assertEqual(assemble(self.ledger.read())["v00"]["runs"][0]["worker_contract"]["effective"], 15)

    def test_override_rejected_without_launch_or_event(self):
        rel = self.start()
        before = self.ledger.path.read_bytes()
        for args in (("--workers", "1"), ("--workers=1",), ("--work=1",), ("--w", "1"),
                     ("--program", "elsewhere.py"), ("--results-jsonl=elsewhere",)):
            with self.subTest(args=args), patch("player.gate._execute", side_effect=AssertionError("no launch")):
                with self.assertRaisesRegex(GateRefused, "cannot override"):
                    run_version(self.ctx, self.ledger, "v00", rel, extra_args=args)
        self.assertEqual(self.ledger.path.read_bytes(), before)

    def test_missing_metadata_is_incomplete(self):
        self.assertEqual(self.launch("v00", self.start("# NO-BATCH")), 1)
        self.assertEqual(assemble(self.ledger.read())["v00"]["runs"][0]["end"]["status"], "batch-contract-error")
        self.assertTrue(any("batch worker receipt" in p for p in check.audit(self.ctx, self.ledger)[0]))

    def test_wrong_metadata_or_changed_configuration_is_rejected(self):
        self.assertEqual(self.launch("v00", self.start("# BAD-WORKERS")), 1)
        problems = check.audit(replace(self.ctx, seed_workers=15), self.ledger)[0]
        self.assertTrue(any("batch workers differ" in p for p in problems))
        self.assertTrue(any("configuration changed" in p for p in problems))

    def test_historical_run_without_contract_is_not_reinterpreted(self):
        from player.batch_contract import audit
        self.assertEqual(audit(self.ctx, {"end": {"outcome": {"seeds_total": 15}}}), [])
