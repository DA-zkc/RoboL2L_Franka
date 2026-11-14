"""Offline V handoff through the existing runner; no provider or simulator calls."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from task_generator import training_runner as runner
from task_generator.training_host_child import review_command
from task_proposer.artifacts import file_ref, read_ref, seal
from tests import test_agent_verifier_loop as fixtures
from tests.outer import test_training_runner as host_fixtures


class ReviewHandoffTests(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.AgentVerifierLoopTests()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.state, self.request = self.case.prepare_review()
        self.store = self.case.store
        self.root = self.case.root

    def result(self, decision='ACCEPT'):
        return dict(status='agent_returned', final=seal(self.root,
                    fixtures.review_response(self.request, decision)))

    def driver(self, result):
        host = Mock()
        host.run.return_value = result
        delivery = SimpleNamespace(document={'branch_id': 'b1'},
                                   frozen=SimpleNamespace(artifact_root=self.root))
        runtime = dict(model_contract={'id': 'test-model', 'reasoning_effort': 'high'},
                       runtime_root=self.root, registry={}, gpu='0', main_root=self.root,
                       import_binding={'main': {'fixture': True}})
        for target, value in [('task_generator.training_runner.training_runtime', runtime),
                              ('task_generator.delivery.start_or_reconcile', {}),
                              ('acv.campaign.contract', {}),
                              ('task_generator.training_runner.original_main_binding', runtime['import_binding']['main'])]:
            mock = patch(target, return_value=value)
            mock.start(); self.addCleanup(mock.stop)
        return runner.OriginalMainRunner(delivery, self.store, host), host

    def test_verifier_job_uses_frozen_prompt_separate_work_and_public_evidence(self):
        job = runner.phase_job(self.state, self.store.root, self.root / 'audit')
        self.assertEqual(job['work'], Path(self.request['response_path']).parent / 'scratch')
        self.assertEqual(job['evidence_access'], self.request['evidence_access'])
        text = read_ref(job['prompt'], json_value=False).decode()
        self.assertIn(read_ref(self.request['prompt'], json_value=False).decode(), text)
        self.assertIn(self.request['request_id'], text)
        self.assertIn('baseline/log.txt', text)
        self.assertIn('round-1/guided/log.txt', text)
        private = copy.deepcopy(self.request)
        private['family_contract'] = {'path': 'PRIVATE_TG'}
        private['prior_rounds'] = [{'number': 1, 'context': 'PRIVATE_CONTEXT',
                                    'family_contract': 'PRIVATE_FAMILY'}]
        text = runner.verifier_input(private)
        for secret in ('PRIVATE_TG', 'PRIVATE_CONTEXT', 'PRIVATE_FAMILY'):
            self.assertNotIn(secret, text)

    def test_runner_submits_review_and_admits_unchanged_candidate(self):
        candidate = read_ref(self.state['rounds'][0]['candidate'])
        driver, host = self.driver(self.result())
        accepted = driver.run()
        self.assertEqual(accepted['phase'], 'accepted')
        self.assertEqual(self.store.library()[0]['guidance'], candidate['guidance'])
        self.assertEqual(host.run.call_count, 1)
        self.assertEqual(driver.run(), accepted)
        self.assertEqual(host.run.call_count, 1)

    def test_insufficient_exits_and_retry_does_not_relaunch(self):
        driver, host = self.driver(self.result('INSUFFICIENT'))
        pending = driver.run()
        self.assertEqual(pending['phase'], 'verifier')
        self.assertEqual(len(pending['rounds'][0]['v_responses']), 1)
        self.assertEqual(driver.run(), pending)
        self.assertEqual(host.run.call_count, 1)
        self.assertEqual(self.store.library(), [])
        accepted = runner.advance_original(self.store, 'b1', pending, self.result())
        self.assertEqual(accepted['phase'], 'accepted')

    def test_adjust_is_coordinator_transition_to_ac_with_feedback(self):
        result = self.result('ADJUST')
        state = runner.advance_original(self.store, 'b1', self.state, result)
        self.assertEqual((state['phase'], state['round']), ('ac', 2))
        request = read_ref(state['rounds'][-1]['ac_request'])
        self.assertEqual(read_ref(request['previous_verdict'])['feedback'],
                         read_ref(result['final'])['feedback'])

    def test_ac_contract_survives_filter_without_private_family(self):
        request = read_ref(self.state['rounds'][0]['ac_request'])
        request['evidence_access'] = self.request['evidence_access']
        request['family_contract'] = 'PRIVATE_TG'
        text = runner.ac_input(request, self.root / 'history.json')
        self.assertIn('read_roots', text)
        self.assertIn('agent-v1', text)
        self.assertNotIn('PRIVATE_TG', text)

    def test_agent_verdict_retains_existing_tg_metric_projection(self):
        from task_proposer.evidence import read_loop_snapshot
        from tests.outer.test_contracts import fixture
        runner.advance_original(self.store, 'b1', self.state, self.result())
        context = fixture('01-inputs.json')
        context['branches'] = {'b1': {'task_id': 'external-task', 'family': 'F03'}}
        result = read_loop_snapshot(self.store, context)
        guided = result['feedback_summaries']['task_results'][0]['guided_final']
        measured = read_ref(self.state['rounds'][0]['v_metrics'])['guided']
        for key in ('status', 'final_successes', 'final_trials', 'solve_iterations',
                    'learning_iterations', 'full_version_limit'):
            self.assertEqual(guided[key], measured[key])


class ReviewHostTests(unittest.TestCase):
    def test_fresh_host_receipt_binds_read_only_access_and_is_idempotent(self):
        case = host_fixtures.ExistingTrainingHostTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        access = {'mode': 'read-only', 'read_roots': [str(case.root / 'archive')]}
        host = case.host()
        result = case.run_host(host, evidence_access=access)
        execution = read_ref(result['execution'])
        self.assertEqual(execution['evidence_access'], access)
        command = execution['command']
        self.assertEqual(command[-3:], ['-c', 'model_reasoning_effort="high"', '-'])
        self.assertNotIn('--add-dir', command)
        self.assertNotIn(str(case.runtime), command)
        self.assertIn('default_permissions="robol2l_review"', command)
        self.assertIn('approval_policy="never"', command)
        self.assertIn('permissions.robol2l_review.filesystem={":root"="read",' +
                      json.dumps(str(case.work)) + '="write"}', command)
        self.assertEqual(case.run_host(host, evidence_access=access), result)
        with self.assertRaisesRegex(ValueError, 'changed'):
            case.run_host(host, evidence_access={**access, 'read_files': ['/different']})
        with self.assertRaisesRegex(ValueError, 'original inputs'):
            case.run_host(host, evidence_access={'mode': 'read-only', 'read_roots': [str(case.work)]})

    def test_host_write_grants_and_overrides_cannot_reach_review_session(self):
        command = ['codex', 'exec', '--dangerously-bypass-approvals-and-sandbox',
                   '--full-auto', '--add-dir=/input', '--add-dir', '/library',
                   '--sandbox=danger-full-access', '-C', '/wrong', '--profile', 'wide',
                   '-c', 'sandbox_workspace_write.writable_roots=["/everything"]',
                   '--config=approval_policy="on-request"', '--enable', 'apps',
                   '-c', 'model_provider="original"', '--json', '-']
        result = review_command(command, '/scratch')
        for forbidden in ('/input', '/library', '/wrong', '/everything', 'danger-full-access', 'on-request'):
            self.assertNotIn(forbidden, ' '.join(result))
        self.assertIn('model_provider="original"', result)
        self.assertEqual(result[result.index('-C') + 1], '/scratch')
        self.assertEqual(result[-1], '-')

    def test_source_inventory_rejects_missing_extra_and_changed_hashes(self):
        hashes = json.loads(runner.PROTECTED_MAIN_FILES.read_text())
        with tempfile.TemporaryDirectory() as folder:
            manifest = Path(folder) / 'sources.json'
            for label in ('missing', 'extra', 'hash'):
                bad = dict(hashes)
                if label == 'missing':
                    del bad['acv/review.py']
                elif label == 'extra':
                    bad['acv/nonexistent.py'] = '0' * 64
                else:
                    bad['acv/review.py'] = '0' * 64
                manifest.write_text(json.dumps(bad))
                with self.subTest(label=label), patch.object(runner, 'PROTECTED_MAIN_FILES', manifest):
                    with self.assertRaisesRegex(ValueError, 'inventory|hash'):
                        runner.original_main_binding()
