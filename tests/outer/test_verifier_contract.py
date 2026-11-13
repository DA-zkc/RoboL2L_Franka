import unittest
from task_generator.verifier import combine_checks, classify_outcome


def check(name,status,required=True):
    return dict(check_id=name,status=status,required=required,profile_ref='verify:v1',measurements=[],evidence_refs=[],reason='test measurement')


class VerifierContractTest(unittest.TestCase):
    def run_report(self,checks,scope='seed'):
        return combine_checks('task','a'*64,1001 if scope=='seed' else None,'verify:v1',['physics','oracle'],checks)

    def test_missing_unknown_and_search_miss_never_pass(self):
        for checks in ([check('physics','pass')],[check('physics','pass'),check('oracle','unknown')]):
            r=self.run_report(checks)
            self.assertEqual(r['status'],'unknown')
            self.assertEqual(classify_outcome(r),'resample_seed')

    def test_explicit_contradiction_fails_even_with_missing_check(self):
        r=self.run_report([check('physics','fail')]);self.assertEqual(r['status'],'fail')
        self.assertEqual(classify_outcome(r),'resample_seed')
        r=self.run_report([check('physics','fail')],scope='global')
        self.assertEqual(classify_outcome(r),'skip_task')

    def test_disabled_or_missing_global_capability_skips_not_infinite_seed_retry(self):
        r=self.run_report([check('physics','pass')],scope='global')
        self.assertEqual(classify_outcome(r),'skip_task')

    def test_caller_cannot_downgrade_required_or_duplicate_checks(self):
        with self.assertRaises(ValueError):self.run_report([check('physics','pass',False)])
        with self.assertRaises(ValueError):self.run_report([check('physics','pass'),check('physics','pass')])
        with self.assertRaises(ValueError):self.run_report([check('physics','not_applicable')])

    def test_only_complete_required_pass_advances_and_optional_fail_is_failure(self):
        r=self.run_report([check('physics','pass'),check('oracle','pass')])
        self.assertEqual(r['status'],'pass');self.assertEqual(classify_outcome(r),'qualified')
        r=self.run_report([check('physics','pass'),check('oracle','pass'),check('optional','fail',False)])
        self.assertEqual(r['status'],'fail')
