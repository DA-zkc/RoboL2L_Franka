from contextlib import contextmanager
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class ParallelContextTests(unittest.TestCase):
    def test_payload_binds_original_refs_and_active_numeric_profile(self):
        from task_generator.native_parallel_context import context_payload
        with tempfile.TemporaryDirectory() as d:
            provenance=dict(build_manifest={'path':d+'/build.json','sha256':'b'*64},runtime_lock={'path':d+'/lock.json','sha256':'c'*64},profile_ref={'path':d+'/profile.json','sha256':'d'*64},artifact_root=d)
            context=SimpleNamespace(provenance=provenance,seed=1002,profile={'physics':{'penetration_m':.001},'oracle_protocol':'necessary_local_v2'},config={'definition':{'task_id':'t'}},build={'config':{'sha256':'a'*64}})
            payload=context_payload(context)
            self.assertEqual(payload['profile_ref'],provenance['profile_ref'])
            self.assertEqual(payload['active_profile'],context.profile)
            self.assertEqual(payload['seed'],1002)
            self.assertEqual(payload['budget_spec']['policy']['max_scenes'],32)
            self.assertNotIn('environment',payload)

    def test_worker_reopens_original_context_and_never_reuses_parent_object(self):
        from task_generator.native_parallel_context import open_worker_context
        payload=dict(build_manifest={'sha256':'build'},runtime_lock={'sha256':'lock'},seed=1002,profile_ref={'sha256':'profile'},artifact_root='/root',active_profile={'physics':{'x':1}},task_id='t',config_hash='hash')
        child=SimpleNamespace(config={'definition':{'task_id':'t'}},build={'config':{'sha256':'hash'}},profile={})
        closed=[]
        @contextmanager
        def opened(*args,**kwargs):
            self.assertEqual(args,(payload['build_manifest'],payload['runtime_lock'],1002,payload['profile_ref']))
            try:yield child
            finally:closed.append(True)
        with patch('task_generator.native_context.open_native_context',opened):
            with open_worker_context(payload) as actual:
                self.assertIs(actual,child);self.assertEqual(actual.profile,payload['active_profile'])
        self.assertEqual(closed,[True])
