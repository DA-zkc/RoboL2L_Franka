"""Geometry-domain unit cases; these are not native calibration evidence."""
import copy,math,unittest
import hashlib,tempfile
from pathlib import Path
from task_proposer.artifacts import seal,read_ref
from task_proposer.identity import canonical


class LiftDomainTests(unittest.TestCase):
    def inputs(self):
        return dict(support=dict(center_m=[0.,0.,.875],half_size_m=[.5,.6,.025],point_m=[0.,0.,.9],normal=[0.,0.,1.],rotation=[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]]),target=dict(collision_geometry=[dict(type='box',center_local_m=[0.,0.,0.],rotation_local=[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]],half_size_m=[.02,.021,.022])]))

    def domains(self,data):
        from task_generator.lift_catalog import geometry_domains
        return geometry_domains(data,'init:small_pose_v1',support_gap_m=.005)

    def test_domains_come_from_support_geometry_and_original_registration_limits(self):
        d={x['field']:x for x in self.domains(self.inputs())}
        margin=math.hypot(.02,.021)+.025
        self.assertAlmostEqual(d['position_m']['lower'][0],-.5+margin)
        self.assertAlmostEqual(d['position_m']['upper'][1],.6-margin)
        self.assertAlmostEqual(d['position_m']['lower'][2],.922)
        self.assertAlmostEqual(d['position_m']['upper'][2],.927)
        self.assertEqual(d['position_radius_m']['upper'],[.025])
        self.assertEqual(d['rotation_radius_rad']['upper'],[math.radians(7.5)])
        self.assertEqual(d['rpy_rad']['lower'][:2],[0.,0.])

    def test_a_resolved_example_pose_cannot_authorize_its_own_range(self):
        d=self.inputs();before=self.domains(d);d['example_resolved_pose']=[99.,99.,99.]
        self.assertEqual(self.domains(d),before)
        d['target']['collision_geometry'][0]['half_size_m'][0]=.05
        self.assertLess(self.domains(d)[0]['upper'][0],before[0]['upper'][0])

    def test_unsupported_table_or_asset_geometry_and_nonfinite_values_reject(self):
        for fault in ('table_rotation','object_rotation','offset','huge','nonfinite'):
            d=copy.deepcopy(self.inputs())
            if fault=='table_rotation':d['support']['rotation'][0][0]=.5
            if fault=='object_rotation':d['target']['collision_geometry'][0]['rotation_local'][0][0]=.5
            if fault=='offset':d['target']['collision_geometry'][0]['center_local_m'][0]=.1
            if fault=='huge':d['target']['collision_geometry'][0]['half_size_m'][0]=.6
            if fault=='nonfinite':d['support']['half_size_m'][0]=math.nan
            with self.subTest(fault=fault),self.assertRaises(ValueError):self.domains(d)


class LiftPromotionTests(unittest.TestCase):
    def setUp(self):
        from tests.generator.test_catalog_projection import actual
        from task_generator.importers.native_check import FIELDS
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.native,self.annotations,_=actual()
        import json
        config=json.loads((Path(__file__).parents[1]/'fixtures/catalog_projection/source-cube-config.json').read_text());self.config=seal(self.root,config)
        original=seal(self.root,self.native);proof=seal(self.root,dict(catalog=original));runtime=seal(self.root,dict(proof_native_compile_runtime=proof));build=seal(self.root,dict(runtime_lock=runtime))
        binding=LiftDomainTests().inputs();size=next(iter(self.native['assets'].values()))['measured_source_geometry']['size_m']
        binding['target']['collision_geometry'][0]['half_size_m']=[x/2 for x in size]
        binding.update(schema_version='lift_native_binding_v1',config=self.config,model_fields={key:0 for key in FIELDS})
        binding['model_fields_sha256']=hashlib.sha256(canonical(binding['model_fields']).encode()).hexdigest();self.binding=seal(self.root,binding)
        self.profile=seal(self.root,dict(id='verify:F01_v1',enabled=True,native_model_fields_sha256=binding['model_fields_sha256'],stability_caps=dict(support_gap_m=.005),required_checks=dict(global_checks=['fixture'],seed_checks=['fixture'])))
        self.calibration=seal(self.root,dict(status='pass',profile_sha256=self.profile['sha256'],required_checks=read_ref(self.profile)['required_checks'],good_cases=[dict(config=self.config,build_manifest=build)],evidence_registry={'explicit-unit-only-geometry':self.binding}))
        self.activation=seal(self.root,dict(schema_version='lift_profile_activation_receipt_v1',status='pass',profile_enabled=True,qualified=False,profile=self.profile,calibration=self.calibration))

    def promote(self):
        from task_generator.lift_catalog import promote_lift_catalog
        return promote_lift_catalog(self.native,self.annotations,self.activation,self.binding,self.root)

    def test_scoped_metadata_promotion_enables_only_bound_family_and_preserves_inputs(self):
        before=copy.deepcopy((self.native,self.annotations));out=self.promote()
        self.assertEqual((self.native,self.annotations),before)
        self.assertEqual(out['projection']['capability_status']['F01'],'ready')
        self.assertTrue(all(value=='candidate_only' for family,value in out['projection']['capability_status'].items() if family!='F01'))
        self.assertFalse(out['qualified'])

    def test_changed_source_properties_and_partial_or_foreign_geometry_reject(self):
        source=copy.deepcopy(self.native);original=self.binding
        self.native['assets'][next(iter(self.native['assets']))]['measured_source_geometry']['size_m'][0]*=2
        with self.assertRaises(ValueError):self.promote()
        self.native=source
        for mutation in ('partial','hash','foreign'):
            binding=read_ref(original)
            if mutation=='partial':binding['model_fields'].pop(next(iter(binding['model_fields'])))
            if mutation=='hash':binding['model_fields_sha256']='0'*64
            if mutation=='foreign':binding['unregistered_copy']=True
            self.binding=seal(self.root,binding)
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):self.promote()
        self.binding=original

    def test_geometry_uses_its_own_calibration_build_not_first_other_layout(self):
        other=copy.deepcopy(self.native);mid=next(iter(other['assets']))
        other['assets'][mid]['source_refs'].append('unit-only-additional-source-citation')
        original=seal(self.root,other);proof=seal(self.root,dict(catalog=original));runtime=seal(self.root,dict(proof_native_compile_runtime=proof));build=seal(self.root,dict(runtime_lock=runtime))
        calibration=read_ref(self.calibration);other_config=seal(self.root,dict(other_layout=True))
        calibration['good_cases'].insert(0,dict(config=other_config,build_manifest=build));ref=seal(self.root,calibration)
        activation=read_ref(self.activation);activation['calibration']=ref;self.activation=seal(self.root,activation)
        self.assertEqual(self.promote()['projection']['capability_status']['F01'],'ready')

    def test_rehashed_goal_profile_cannot_inherit_another_checker_calibration(self):
        from task_generator.catalog_projection import record_sha256
        ref='goal:lift_held_v1';self.native['profiles'][ref]['lift_clearance_m']+=.1
        self.annotations['profiles'][ref]['native_sha256']=record_sha256(self.native['profiles'][ref])
        with self.assertRaisesRegex(ValueError,'profile'):self.promote()


if __name__=='__main__':unittest.main()
