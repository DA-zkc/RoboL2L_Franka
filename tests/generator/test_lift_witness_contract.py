"""CPU-only evidence-contract tests; no simulator imports or scenes."""
import copy
import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT=Path(__file__).resolve().parents[1]/'integration/audit_lift_oracle.py'
spec=importlib.util.spec_from_file_location('lift_contract_test',SCRIPT)
contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(contract)


class LiftWitnessContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)

    def test_shared_validation_api_exists(self):
        self.assertTrue(callable(getattr(contract,'validate_dynamic_witness',None)),'fresh evidence validation API missing')

    def binding(self):
        from task_proposer.artifacts import file_ref,seal
        helper=self.root/'audit_lift_oracle.py';helper.write_text('# offline producer fixture')
        shared=file_ref(helper)
        config=seal(self.root,dict(task='fixture-a'))
        build=seal(self.root,dict(config=config))
        profile=seal(self.root,dict(stage='calibration_caps_not_production_thresholds'))
        module=self.root/'checker.py';module.write_text('# actual fixture source')
        return dict(schema_version='private_lift_binding_v4',build_manifest=build,config=config,profile=profile,helper=shared,contract_helper=shared,execution=dict(origins={'checker':file_ref(module)}),native_binding=dict(model_fields_sha256='a'*64,pad_names=[['left'],['right']],object_geom_ids=[1]))

    def rgb_fixture(self):
        # Real tiny numeric NPZ fixture, encoded with the documented NPY1 header;
        # this test does not invent a native render or assert task qualification.
        import os,struct,zipfile,uuid,hashlib
        from task_proposer.artifacts import file_ref
        path=self.root/('rgb-'+uuid.uuid4().hex+'.npz');pixels=bytes([0,0,0,255,0,0])
        header=repr(dict(descr='|u1',fortran_order=False,shape=(1,2,3))).encode('ascii')
        header+=b' '*((16-(10+len(header)+1)%16)%16)+b'\n'
        array=b'\x93NUMPY\x01\x00'+struct.pack('<H',len(header))+header+pixels
        with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as stream:
            with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:archive.writestr('camera_image.npy',array)
        summary=dict(shape=[1,2,3],dtype='uint8',sample_count=6,shape_valid=True,finite=True,nonconstant=True,minimum=0.,maximum=255.,status='pass',array_sha256=hashlib.sha256(pixels).hexdigest())
        return dict(schema_version='private_reset_rgb_v1',raw_npz=file_ref(path),images=dict(camera_image=summary),status='pass',scope='actual_wrapper_reset_rgb_observations')

    def witness(self):
        binding=self.binding();params=dict(protocol_version='reset_initial_hold_then_grasp_hold_v4',initial_hold_steps=20,settle_steps=1,approach_steps=2,descend_steps=2,close_steps=1,lift_steps=1,grasp_hold_steps=20,approach_and_lift_delta_m=.12,initial_hold_duration_s=1.,grasp_hold_duration_s=1.,stability_tail_duration_s=.2)
        binding['seed']=7;binding['protocol']=copy.deepcopy(params)
        velocity_binding=dict(linear_dof_indices=[2,3,4],angular_dof_indices=[5,6,7],native_nv=8,joint_id=2,joint_name='subject_free',dof_start=2)
        binding['native_binding']['target_velocity_binding']=velocity_binding
        plan=dict(status='supported',initial_current_action_shape=[2],initial_current_action=[.04165,-.04165],joint_qpos_indices=[0,1],source_refs=binding['execution']['origins'],latent_targets=[.04165,-.04165],desired_position_ctrl=[.020833,-.020833],initial_gripper_qpos=[.020833,-.020833],hold_action=[0.]*7)
        binding['native_binding']['initial_hold_plan']=plan
        setup=dict(status='supported',plan=plan,qpos_unchanged=True,time_unchanged=True,actual_sdk_zero_action=[0.]*7,actual_current_action=[.04165,-.04165],actual_position_ctrl=[.020833,-.020833])
        phases=['initial_reset']+['initial_hold']*20+['settle_open','approach','approach','descend','descend','close','lift']+['grasp_hold']*20
        rows=[dict(phase=p,time=i*.05,qpos=[.020833,-.020833,0.,0.,0.,1.,0.,0.,0.],gripper_qpos=[.020833,-.020833],gripper_actuator_ctrl=[.020833,-.020833],gripper_current_action=[.04165,-.04165],action=None if i==0 else [0.]*7,target_freebody_velocity=dict(linear_qvel_m_s=[0.,0.,0.],angular_qvel_rad_s=[0.,0.,0.],finite=True)) for i,p in enumerate(phases)]
        return dict(schema_version='private_lift_dynamic_witness_v4',status='pass',seed=7,binding=binding,parameters=params,reset_rgb=self.rgb_fixture(),initial_hold_observations=contract.hold_observations(rows,tail_duration_s=.2,phase='initial_hold'),grasp_hold_observations=contract.hold_observations(rows,tail_duration_s=.2,phase='grasp_hold'),metadata=dict(initial_hold_setup=setup,control_freq_hz=20,physics_timestep_s=.002,applied_physics_profile={'max_penetration_m':.001},target_velocity_binding=velocity_binding),rows=rows)

    def validate(self,witness,*,expected=None,profile=None):
        return contract.validate_dynamic_witness(witness,expected_binding=witness['binding'] if expected is None else expected,applied_profile=witness['metadata']['applied_physics_profile'] if profile is None else profile,allowed_producers=[witness['binding']['helper']] if 'binding' in witness else [])

    def test_fresh_bound_witness_accepts_complete_positive_phase_sequence(self):
        phases=self.validate(self.witness())
        self.assertEqual(len(phases['approach']),2)
        self.assertEqual(len(phases['descend']),2)

    def test_same_qpos_shape_and_seed_cannot_relabel_other_build_or_profile(self):
        from task_proposer.artifacts import seal
        witness=self.witness()
        for field in ('build_manifest','config','profile'):
            expected=copy.deepcopy(witness['binding']);expected[field]=seal(self.root,{field:'different'})
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'binding'):
                self.validate(witness,expected=expected)

    def test_borrowed_numeric_contact_allowances_are_rejected(self):
        witness=self.witness()
        with self.assertRaisesRegex(ValueError,'profile'):
            self.validate(witness,profile=dict(max_penetration_m=.001,allowed_contact_depth_m={'1:2':.5}))

    def test_old_unbound_measurements_are_not_promotable(self):
        witness=self.witness();witness.pop('binding');witness.pop('schema_version')
        with self.assertRaisesRegex(ValueError,'v4'):self.validate(witness,expected={})

    def test_empty_missing_reordered_or_zero_count_phases_are_rejected(self):
        pristine=self.witness()
        cases=[]
        missing=copy.deepcopy(pristine);missing['rows']=[r for r in missing['rows'] if r['phase'] not in ('approach','descend')];cases.append(missing)
        reordered=copy.deepcopy(pristine);reordered['rows'][2]['phase']='descend';cases.append(reordered)
        zero=copy.deepcopy(pristine);zero['parameters']['approach_steps']=0;cases.append(zero)
        absent=copy.deepcopy(pristine);absent['parameters'].pop('descend_steps');cases.append(absent)
        for witness in cases:
            with self.subTest(witness=witness['parameters']),self.assertRaises(ValueError):self.validate(witness)

    def test_nonmonotonic_or_wrong_timestep_or_nonfinite_state_rejects(self):
        pristine=self.witness()
        for field,value in [('time',0.),('time',.123),('qpos',[float('nan'),1.])]:
            witness=copy.deepcopy(pristine);witness['rows'][3][field]=value
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):self.validate(witness)

    def test_actual_checker_source_drift_rejects_even_if_binding_labels_match(self):
        witness=self.witness();(self.root/'checker.py').write_text('# drift')
        with self.assertRaisesRegex(ValueError,'hash'):self.validate(witness)

    def test_continuous_candidate_keeps_nonrobot_coordinates_across_segments(self):
        from types import SimpleNamespace
        data=SimpleNamespace(qpos=[0.,100.]);starts=[]
        rows=[dict(phase='approach',time=.1,qpos=[1.,101.]),dict(phase='descend',time=.2,qpos=[2.,102.])]
        def sweep(model,state,site,joints,target,parameters):
            starts.append((list(state.qpos),list(target)))
            return dict(status='pass')
        paths=contract.check_continuous_approach(None,data,0,[0],[0],rows,{},sweep=sweep,forward=lambda model,state:None)
        self.assertEqual(starts,[([0.,100.],[1.,100.]),([1.,100.],[2.,100.])])
        self.assertEqual(data.qpos,[2.,100.])
        self.assertEqual(len(paths),2)

    def test_seed_native_signature_and_bound_protocol_cannot_be_relabelled(self):
        witness=self.witness()
        for key in ('seed','protocol','native_binding','execution'):
            expected=copy.deepcopy(witness['binding']);expected[key]='different'
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'binding'):
                self.validate(witness,expected=expected)
        witness['seed']=8
        with self.assertRaisesRegex(ValueError,'seed'):self.validate(witness)

    def test_absolute_helpers_parse_profile_requirement_outside_repository(self):
        import subprocess,sys
        for name in ('audit_lift_oracle.py','audit_lift_oracle_vertical.py','audit_lift_paths.py'):
            script=SCRIPT.with_name(name)
            result=subprocess.run([sys.executable,str(script),'--help'],cwd=self.root,text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('--profile',result.stdout)
            missing=subprocess.run([sys.executable,str(script),'--bundle','absent','--output','unused'],cwd=self.root,text=True,capture_output=True)
            self.assertEqual(missing.returncode,2)
            self.assertIn('--profile',missing.stderr)
            self.assertFalse((self.root/'unused').exists())

    def test_invalid_trusted_profile_rejects_before_native_initialization(self):
        import subprocess,sys,os
        for name in ('audit_lift_oracle.py','audit_lift_oracle_vertical.py'):
            result=subprocess.run([sys.executable,str(SCRIPT.with_name(name)),'--bundle','absent','--profile',str(self.root/'missing-profile.json'),'--output',str(self.root/'unused')],cwd=self.root,env=dict(os.environ,PYTHONPATH=str(SCRIPT.parents[2])),text=True,capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('missing-profile.json',result.stderr)
            self.assertNotIn('No module named',result.stderr)

    def test_pass_without_reset_rgb_and_velocity_observations_is_rejected(self):
        witness=self.witness();witness.pop('reset_rgb')
        with self.assertRaisesRegex(ValueError,'RGB|velocity'):
            self.validate(witness)

    def test_rgb_summary_requires_finite_spatially_varying_three_channel_image(self):
        self.assertTrue(callable(getattr(contract,'summarize_rgb',None)),'actual RGB summary API missing')
        self.assertEqual(contract.summarize_rgb([1,2,3],[0,0,0,255,0,0],dtype='uint8')['status'],'pass')
        for shape,values in [([1,2,4],[0]*8),([1,2,3],[255,0,0]*2),([1,2,3],[0,0,0,float('nan'),0,0])]:
            with self.subTest(shape=shape,values=values):
                self.assertEqual(contract.summarize_rgb(shape,values,dtype='uint8')['status'],'unknown')

    def test_current_calibration_prototype_rejects_multiple_conditions_or_targets(self):
        self.assertTrue(callable(getattr(contract,'calibration_subject',None)),'single-target calibration guard missing')
        config=dict(definition=dict(family='F01',entities=[{'id':'subject'}],goal=dict(conditions=[dict(predicate='lifted_held',subject='subject',target=None)])))
        self.assertEqual(contract.calibration_subject(config),'subject')
        for conditions in [config['definition']['goal']['conditions']*2,[dict(predicate='lifted_held',subject='subject',target='other')]]:
            changed=copy.deepcopy(config);changed['definition']['goal']['conditions']=conditions
            with self.assertRaisesRegex(ValueError,'unsupported'):contract.calibration_subject(changed)

    def test_velocity_sampling_uses_actual_bound_native_dof_addresses(self):
        self.assertTrue(callable(getattr(contract,'sample_target_velocity',None)),'bound native velocity API missing')
        observed=contract.sample_target_velocity([9.,8.,1.,2.,3.,4.,5.,6.],dict(linear_dof_indices=[2,3,4],angular_dof_indices=[5,6,7]))
        self.assertEqual(observed['linear_qvel_m_s'],[1.,2.,3.])
        self.assertEqual(observed['angular_qvel_rad_s'],[4.,5.,6.])
        self.assertTrue(observed['finite'])

    def test_actual_velocity_binding_uses_free_joint_and_native_indices(self):
        from types import SimpleNamespace
        model=SimpleNamespace(body_jntnum=[0,1],body_jntadr=[-1,2],jnt_type=[3,3,0],jnt_bodyid=[0,0,1],jnt_dofadr=[0,1,2],nv=8,joint=lambda index:SimpleNamespace(name='subject_free'),body=lambda index:SimpleNamespace(name='subject_body'))
        binding=contract.target_velocity_binding(model,1,'subject',[dict(entity='subject',joints=['subject_free'])])
        self.assertEqual(binding['joint_id'],2);self.assertEqual(binding['dof_start'],2)
        self.assertEqual(binding['linear_dof_indices'],[2,3,4]);self.assertEqual(binding['angular_dof_indices'],[5,6,7])
        model.jnt_type[2]=3
        with self.assertRaisesRegex(ValueError,'unsupported'):contract.target_velocity_binding(model,1,'subject',[dict(entity='subject',joints=['subject_free'])])

    def test_velocity_observation_and_bound_metadata_are_required_on_every_row(self):
        witness=self.witness();del witness['rows'][5]['target_freebody_velocity']
        with self.assertRaisesRegex(ValueError,'velocity'):self.validate(witness)
        witness=self.witness();witness['metadata']['target_velocity_binding']=dict(linear_dof_indices=[0,1,2])
        with self.assertRaisesRegex(ValueError,'velocity binding'):self.validate(witness)

    def test_raw_rgb_hash_and_private_mode_are_checked(self):
        import os
        witness=self.witness();raw=Path(witness['reset_rgb']['raw_npz']['path'])
        os.chmod(raw,0o644)
        with self.assertRaisesRegex(ValueError,'0600'):self.validate(witness)
        os.chmod(raw,0o600);raw.write_bytes(b'changed raw RGB')
        with self.assertRaisesRegex(ValueError,'hash'):self.validate(witness)

    def test_hold_window_reports_measured_speeds_without_inventing_stability_verdict(self):
        witness=self.witness()
        for row in witness['rows'][-5:]:row['target_freebody_velocity']=dict(linear_qvel_m_s=[3.,4.,0.],angular_qvel_rad_s=[0.,0.,2.],finite=True)
        observed=contract.hold_observations(witness['rows'],tail_duration_s=.2,phase='grasp_hold')
        self.assertAlmostEqual(observed['observed_hold_duration_s'],1.)
        self.assertEqual(observed['hold_sample_count'],20)
        self.assertEqual(len(observed['tail_row_indices']),5)
        self.assertAlmostEqual(observed['tail_observed_span_s'],.2)
        self.assertEqual(observed['tail_max_linear_qvel_norm_m_s'],5.)
        self.assertEqual(observed['tail_max_angular_qvel_norm_rad_s'],2.)
        self.assertEqual(observed['stability_status'],'not_evaluated')
        self.assertNotIn('stable',observed)
        self.assertEqual(contract.native_protocol(30)['grasp_hold_steps'],30)

    def test_nonfinite_velocity_remains_unknown_instead_of_becoming_zero(self):
        sample=contract.sample_target_velocity([1.,2.,float('nan'),4.,5.,6.],dict(linear_dof_indices=[0,1,2],angular_dof_indices=[3,4,5]))
        self.assertFalse(sample['finite']);self.assertIsNone(sample['linear_qvel_m_s'][2])
        witness=self.witness();witness['rows'][-1]['target_freebody_velocity']=sample
        witness['grasp_hold_observations']=contract.hold_observations(witness['rows'],tail_duration_s=.2,phase='grasp_hold')
        with self.assertRaisesRegex(ValueError,'finite velocity'):self.validate(witness)
        witness['status']='unknown';self.validate(witness)
        self.assertIsNone(witness['grasp_hold_observations']['tail_max_linear_qvel_norm_m_s'])

    @unittest.skipUnless(importlib.util.find_spec('numpy') is not None,'requires NumPy for actual numeric NPZ roundtrip; no simulator')
    def test_real_numeric_npz_roundtrip_matches_reset_arrays_and_summary(self):
        import numpy as np
        import stat
        images={'camera_image':np.array([[[0,0,0],[255,0,0]]],dtype=np.uint8),'robot_state':np.array([1.])}
        record=contract.save_reset_rgb(images,self.root/'actual-reset.npz')
        self.assertTrue(contract.verify_reset_rgb(record))
        self.assertEqual(stat.S_IMODE(Path(record['raw_npz']['path']).stat().st_mode),0o600)
        with np.load(record['raw_npz']['path'],allow_pickle=False) as archive:
            self.assertEqual(archive.files,['camera_image']);self.assertTrue(np.array_equal(archive['camera_image'],images['camera_image']))
        changed=copy.deepcopy(record);changed['images']['camera_image']['array_sha256']='a'*64
        with self.assertRaisesRegex(ValueError,'raw RGB arrays'):contract.verify_reset_rgb(changed)

    def test_post_lift_hold_cannot_stand_in_for_reset_initial_hold(self):
        witness=self.witness();witness['schema_version']='private_lift_dynamic_witness_v2'
        with self.assertRaisesRegex(ValueError,'v4|initial_hold'):
            self.validate(witness)

    def test_actual_position_range_inverse_preserves_initial_finger_targets(self):
        self.assertTrue(callable(getattr(contract,'initial_gripper_latent_targets',None)),'native initial-gripper inverse mapping missing')
        target=contract.initial_gripper_latent_targets([.020833,-.020833],[[0.,.04],[-.04,0.]])
        self.assertAlmostEqual(target[0],.04165);self.assertAlmostEqual(target[1],-.04165)
        for value,bounds in zip(target,[[0.,.04],[-.04,0.]]):
            actual=.5*(bounds[1]+bounds[0])+.5*(bounds[1]-bounds[0])*value
            self.assertAlmostEqual(actual,.020833 if bounds[0]==0 else -.020833)
        with self.assertRaisesRegex(ValueError,'unsupported'):
            contract.initial_gripper_latent_targets([.05,-.02],[[0.,.04],[-.04,0.]])

    def test_initial_hold_requires_full_stage_and_zero_gripper_action(self):
        witness=self.witness();witness['rows']=[r for r in witness['rows'] if r['phase']!='initial_hold']
        with self.assertRaisesRegex(ValueError,'ordered native phases'):self.validate(witness)
        witness=self.witness();next(r for r in witness['rows'] if r['phase']=='initial_hold')['action'][-1]=-1.
        with self.assertRaisesRegex(ValueError,'zero EE/gripper action'):self.validate(witness)

    def test_midpoint_control_cannot_replace_initial_gripper_target(self):
        witness=self.witness();row=next(r for r in witness['rows'] if r['phase']=='initial_hold');row['gripper_actuator_ctrl']=[.02,-.02]
        with self.assertRaisesRegex(ValueError,'control targets'):self.validate(witness)
        witness=self.witness();witness['metadata']['initial_hold_setup']['actual_position_ctrl']=[.04,-.04]
        with self.assertRaisesRegex(ValueError,'position-control mapping'):self.validate(witness)

    def test_initial_and_grasp_windows_are_distinct_and_joint_drift_is_measured(self):
        witness=self.witness();row=[r for r in witness['rows'] if r['phase']=='initial_hold'][-1]
        row['gripper_qpos']=[.021833,-.021833];row['qpos'][:2]=row['gripper_qpos']
        initial=contract.hold_observations(witness['rows'],tail_duration_s=.2,phase='initial_hold')
        witness['initial_hold_observations']=initial
        self.validate(witness)
        self.assertAlmostEqual(initial['observed_hold_duration_s'],1.)
        self.assertAlmostEqual(initial['max_gripper_joint_abs_drift_m'],.001)
        self.assertEqual(initial['observation_kind'],'reset_initial_configuration_static_candidate')
        self.assertEqual(witness['grasp_hold_observations']['observation_kind'],'F01_post_lift_grasp_candidate')
        self.assertEqual(initial['stability_status'],'not_evaluated')
        witness['initial_hold_observations']=witness['grasp_hold_observations']
        with self.assertRaisesRegex(ValueError,'initial_hold observations'):self.validate(witness)

    def test_unsupported_initial_mapping_cannot_be_normal_witness_pass(self):
        witness=self.witness();witness['metadata']['initial_hold_setup']['status']='unknown'
        with self.assertRaisesRegex(ValueError,'supported actual initial'):self.validate(witness)
        self.assertEqual(contract.native_protocol(30)['initial_hold_steps'],30)
        self.assertEqual(contract.native_protocol(30)['grasp_hold_steps'],30)

    def test_actual_sdk_reset_shape1_is_preserved_before_two_finger_hold(self):
        witness=self.witness();plan=witness['binding']['native_binding']['initial_hold_plan']
        plan['initial_current_action_shape']=[1];plan['initial_current_action']=[0.]
        witness['rows'][0]['gripper_current_action']=[0.]
        try:self.validate(witness)
        except ValueError as error:self.fail('normal observed Panda reset shape1 was rejected: '+str(error))
        self.assertEqual(witness['rows'][0]['gripper_current_action'],[0.])
        self.assertTrue(all(len(row['gripper_current_action'])==2 for row in witness['rows'][1:]))

    def test_only_reset_row_may_have_observed_single_latent_entry(self):
        witness=self.witness();witness['rows'][1]['gripper_current_action']=[0.]
        with self.assertRaisesRegex(ValueError,'latent shape'):self.validate(witness)
        witness=self.witness();witness['binding']['native_binding']['initial_hold_plan']['initial_current_action_shape']=[3]
        with self.assertRaisesRegex(ValueError,'reset latent shape'):self.validate(witness)
        witness=self.witness();witness['rows'][0]['gripper_current_action']=[0.,0.]
        with self.assertRaisesRegex(ValueError,'original reset'):self.validate(witness)
