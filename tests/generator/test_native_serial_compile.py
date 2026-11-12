"""Serial compiler publication contracts; numeric controls below are unit inputs."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from task_generator.importers.native_check import FIELDS
from task_proposer.artifacts import file_ref

PATH=Path(__file__).parents[2]/'task_generator/native_serial_compile.py'


class SharedNativeSerialCompileTests(unittest.TestCase):
    def load(self):
        self.assertTrue(PATH.is_file(),'new serial compiler helper is missing')
        spec=importlib.util.spec_from_file_location('unit_shared_native_compiler',PATH)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return module

    def fixture(self,root):
        # No simulator was run: this exercises publication only, never fidelity proof.
        for name in ('resolved-config.json','native-task.json','build-manifest.json','model.xml','live.json'):
            (root/name).write_text('{}')
        manifest=dict(config=file_ref(root/'resolved-config.json'),native_files=[])
        fields={k:0 for k in FIELDS}
        (root/'live.json').write_text(json.dumps(fields))
        (root/'native-build-status.json').write_text('{"status":"pending_native_export"}')
        return manifest,fields,[file_ref(root/'model.xml')],file_ref(root/'live.json')

    def test_serial_comparison_binds_exact_xml_live_fields_and_pending_manifest(self):
        helper=self.load()
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);m,live,exports,source=self.fixture(root)
            result=helper.finalize_serial_export(m,live,copy.deepcopy(live),exports,source,mode='calibration',mujoco_version='unit-only')
            comparison=json.loads((root/'native-model-fidelity.json').read_text())
            self.assertEqual(comparison['exported_mjcf'],exports[0]);self.assertEqual(comparison['source_fields'],source)
            self.assertEqual(len(comparison['checks']),41)
            status=json.loads((root/'native-build-status.json').read_text())
            self.assertTrue(status['calibration_only']);self.assertEqual(status['model_fidelity'],'pass')
            self.assertIn(exports[0],result['native_files']);self.assertIn(source,result['native_files'])
            self.assertEqual((root/'pre-native-build-manifest.json').read_text(),'{}')
            self.assertEqual(json.loads((root/'pre-native-build-status.json').read_text())['status'],'pending_native_export')
            self.assertEqual(json.loads((root/'build-manifest.json').read_text()),result)

    def test_changed_field_or_unbound_source_cannot_publish_pass(self):
        helper=self.load()
        for mutation in ('physics','source'):
            with tempfile.TemporaryDirectory() as t:
                root=Path(t);m,live,exports,source=self.fixture(root);other=copy.deepcopy(live)
                if mutation=='physics':other['geom_condim']=4
                else:(root/'live.json').write_text('changed')
                with self.assertRaises(ValueError):helper.finalize_serial_export(m,live,other,exports,source,mode='calibration',mujoco_version='unit-only')
                self.assertEqual(json.loads((root/'native-build-status.json').read_text())['status'],'pending_native_export')
                self.assertEqual((root/'build-manifest.json').read_text(),'{}')

    def test_sealed_child_attempt_is_read_only_even_when_fields_match(self):
        helper=self.load()
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);m,live,exports,source=self.fixture(root)
            (root/'child-receipt.json').write_text('{}')
            before={p.name:p.read_bytes() for p in root.iterdir()}
            with self.assertRaises(ValueError):helper.finalize_serial_export(m,live,live,exports,source,mode='calibration',mujoco_version='unit-only')
            self.assertEqual({p.name:p.read_bytes() for p in root.iterdir()},before)

    def test_shared_finalization_preserves_production_and_calibration_modes(self):
        helper=self.load()
        for mode in ('production','calibration'):
            with tempfile.TemporaryDirectory() as t:
                root=Path(t);m,live,exports,source=self.fixture(root)
                helper.finalize_serial_export(m,live,live,exports,source,mode=mode,mujoco_version='unit-only')
                status=json.loads((root/'native-build-status.json').read_text())
                self.assertEqual(status['calibration_only'],mode=='calibration')
                fields=json.loads((root/'native-model-fidelity.json').read_text())['checks']
                self.assertEqual({v['field'] for v in fields},set(FIELDS))

    def test_missing_field_or_unknown_mode_cannot_finalize(self):
        helper=self.load()
        for bad in ('missing_field','mode'):
            with tempfile.TemporaryDirectory() as t:
                root=Path(t);m,live,exports,source=self.fixture(root);other=copy.deepcopy(live)
                if bad=='missing_field':other.pop('geom_condim')
                before={p.name:p.read_bytes() for p in root.iterdir()}
                with self.assertRaises(ValueError):helper.finalize_serial_export(m,live,other,exports,source,mode='unexpected' if bad=='mode' else 'production',mujoco_version='unit-only')
                self.assertEqual({p.name:p.read_bytes() for p in root.iterdir()},before)

    def test_registry_and_actual_reset_state_are_bound_by_final_manifest(self):
        helper=self.load();self.assertTrue(hasattr(helper,'publish_native_suite'),'suite evidence publisher missing')
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);m,live,exports,source=self.fixture(root)
            (root/'task.bddl').write_text('unit-not-a-native-model')
            m.update(task_id='unit_task',native_files=[file_ref(root/'task.bddl'),file_ref(root/'native-task.json')])
            result=helper.finalize_serial_export(m,live,live,exports,source,mode='production',mujoco_version='unit-only')
            result=helper.publish_native_suite(result,task_id='unit_task',suite='unit_suite',state=[0.,1.])
            registry=json.loads((root/'registry-native.json').read_text());row=registry['suites'][0]
            self.assertEqual(registry['schema_version'],'generated_suite_registry_v2')
            self.assertEqual(row['native_task_sha256'],file_ref(root/'native-task.json')['sha256'])
            self.assertEqual(row['init_states_sha256'],file_ref(root/'native-states.json')['sha256'])
            self.assertIn(file_ref(root/'registry-native.json'),result['native_files'])
            self.assertIn(file_ref(root/'native-states.json'),result['native_files'])
            self.assertEqual(json.loads((root/'build-manifest.json').read_text()),result)

    def test_registry_cannot_change_task_identity_or_finalize_nonfinite_state(self):
        helper=self.load();self.assertTrue(hasattr(helper,'publish_native_suite'),'suite evidence publisher missing')
        for bad in ('task','state'):
            with tempfile.TemporaryDirectory() as t:
                root=Path(t);m,live,exports,source=self.fixture(root);m['task_id']='unit_task'
                before={p.name:p.read_bytes() for p in root.iterdir()}
                with self.assertRaises(ValueError):helper.publish_native_suite(m,task_id='other' if bad=='task' else 'unit_task',suite='unit_suite',state=[float('nan')] if bad=='state' else [0.])
                self.assertEqual({p.name:p.read_bytes() for p in root.iterdir()},before)

    def test_query_purity_covers_full_native_state_fields_and_history(self):
        helper=self.load();self.assertTrue(hasattr(helper,'validate_query_purity'),'full native query purity check missing')
        fields={k:0 for k in FIELDS}
        for mutation in ('none','state','field','history','success'):
            after=[0.,1.,2.];other=copy.deepcopy(fields);frame=2;queries=[False]*20
            if mutation=='state':after[-1]=3.
            if mutation=='field':other['geom_condim']=4
            if mutation=='history':frame=3
            if mutation=='success':queries[-1]=True
            if mutation=='none':
                result=helper.validate_query_purity([0.,1.,2.],after,fields,other,2,frame,queries)
                self.assertEqual(result['queries'],20)
            else:
                with self.assertRaises(ValueError):helper.validate_query_purity([0.,1.,2.],after,fields,other,2,frame,queries)

    def test_actual_workspace_receipt_is_bound_before_child_sealing(self):
        helper=self.load()
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);m,live,exports,source=self.fixture(root)
            workspace=dict(anchor='workspace.world',mount_transform=dict(position_m=[0,0,0],rpy_rad=[0,0,0]))
            (root/'native-task.json').write_text(json.dumps({'workspace':workspace}))
            m['native_files'].append(file_ref(root/'native-task.json'))
            result=helper.finalize_serial_export(m,live,live,exports,source,mode='calibration',mujoco_version='unit-only')
            receipt=dict(schema_version='native_workspace_pose_receipt_v1',fixed_base=True,reachability_validated=False,anchor='workspace.world',mount_transform=workspace['mount_transform'],arena_geometry=dict(geoms_checked=1))
            result=helper.publish_workspace_receipt(result,receipt)
            evidence=file_ref(root/'native-workspace-installation.json')
            self.assertIn(evidence,result['native_files'])
            self.assertEqual(json.loads(Path(evidence['path']).read_text()),receipt)
            self.assertIn(evidence,json.loads((root/'native-build-status.json').read_text())['native_files'])


if __name__=='__main__':unittest.main()
