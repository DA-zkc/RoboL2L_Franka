"""Native compilers emit numeric state arrays alongside object descriptors."""
import tempfile
from pathlib import Path
import unittest
from task_proposer.artifacts import read_ref,seal,file_ref
from task_generator.qualification import validate_qualification
from tests.generator.test_frozen_delivery import bundle

class NativeJsonArrayQualificationTests(unittest.TestCase):
    def build_with_states(self,root,states=None):
        store,kw=bundle(root)
        build=read_ref(kw['build_manifest']);q=read_ref(kw['qualification'])
        registry=read_ref(q['native_registry']);row=registry['suites'][0]
        path=root/row['init_states_path']
        if states is not None:
            from task_proposer.identity import canonical
            path.write_text(canonical(states));row['init_states_sha256']=file_ref(path)['sha256'];q['native_registry']=seal(root,registry)
        build['native_files'].append(file_ref(path))
        kw['build_manifest']=seal(root,build);q['build_manifest']=kw['build_manifest'];kw['qualification']=seal(root,q)
        return kw

    def test_registered_numeric_state_array_is_not_a_task_descriptor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();kw=self.build_with_states(root)
            checked=validate_qualification(kw['qualification'],kw['build_manifest'],root)
            self.assertEqual(checked['build']['task_id'],kw['task_id'])

    def test_state_array_still_requires_finite_numeric_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();kw=self.build_with_states(root,[[{'mode':'calibration'}]])
            with self.assertRaisesRegex(ValueError,'native initial states missing'):
                validate_qualification(kw['qualification'],kw['build_manifest'],root)
