from types import SimpleNamespace
import unittest
from task_generator.importers.native_check import compare_models

class NativeAssetCheckTest(unittest.TestCase):
    def test_names_do_not_affect_physical_fidelity(self):
        a=SimpleNamespace(body_mass=[0.1,0.2],geom_size=[[1,2,3]])
        b=SimpleNamespace(body_mass=[0.1,0.2],geom_size=[[1,2,3]])
        self.assertEqual(compare_models(a,b,fields=('body_mass','geom_size'))['status'],'pass')

    def test_changed_or_missing_physics_is_rejected(self):
        a=SimpleNamespace(body_mass=[0.1])
        b=SimpleNamespace(body_mass=[0.2])
        self.assertEqual(compare_models(a,b,fields=('body_mass',))['status'],'fail')
        self.assertEqual(compare_models(a,SimpleNamespace(),fields=('body_mass',))['status'],'fail')

    def test_each_contact_solver_and_dof_field_change_fails_default_comparison(self):
        from task_generator.importers.native_check import FIELDS
        values={field:[0.] for field in FIELDS}
        values.update(geom_condim=[3],geom_solmix=[1.],geom_priority=[0],dof_damping=[.1],dof_armature=[.01],body_gravcomp=[0.])
        source=SimpleNamespace(**values)
        self.assertEqual(compare_models(source,SimpleNamespace(**values))['status'],'pass')
        for field in ('geom_condim','geom_solmix','geom_priority','dof_damping','dof_armature','body_gravcomp'):
            adapted=dict(values);adapted[field]=[values[field][0]+1]
            with self.subTest(field=field):
                result=compare_models(source,SimpleNamespace(**adapted))
                self.assertEqual(result['status'],'fail',field+' difference must not become a fidelity pass')
                self.assertEqual(next(c for c in result['checks'] if c['field']==field)['reason'],'native_physics_changed')

    def test_missing_solver_and_dof_fields_cannot_pass_default_comparison(self):
        from task_generator.importers.native_check import FIELDS
        values={field:[0.] for field in FIELDS}
        values.update(geom_condim=[3],geom_solmix=[1.],geom_priority=[0],dof_damping=[.1],dof_armature=[.01],body_gravcomp=[0.])
        for field in ('geom_condim','geom_solmix','geom_priority','dof_damping','dof_armature','body_gravcomp'):
            adapted=dict(values);del adapted[field]
            with self.subTest(field=field):
                result=compare_models(SimpleNamespace(**values),SimpleNamespace(**adapted))
                self.assertEqual(result['status'],'fail')
                self.assertEqual(next(c for c in result['checks'] if c['field']==field)['reason'],'required_native_field_missing')

    def test_historical_35_field_report_cannot_qualify_under_current_contract(self):
        import tempfile
        from pathlib import Path
        from tests.generator.test_frozen_delivery import bundle
        from task_generator.qualification import validate_qualification
        from task_proposer.artifacts import read_ref,seal
        extra={'geom_condim','geom_solmix','geom_priority','dof_damping','dof_armature','body_gravcomp'}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();store,inputs=bundle(root)
            qualification=read_ref(inputs['qualification'])
            comparison=read_ref(qualification['native_model_comparison'])
            comparison['checks']=[c for c in comparison['checks'] if c['field'] not in extra]
            qualification['native_model_comparison']=seal(root,comparison)
            with self.assertRaisesRegex(ValueError,'fields not faithfully exported'):
                validate_qualification(seal(root,qualification),inputs['build_manifest'],root)
