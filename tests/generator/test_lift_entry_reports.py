"""Entry contracts only; synthetic arrays never establish native qualification."""
import copy
import importlib.util
import unittest


class LiftEntryReportTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('task_generator.lift_entry'),'actual adapter-entry ingestion absent')
        from task_generator import lift_entry
        return lift_entry

    def fixture(self):
        from tests.integration.audit_lift_oracle import hold_observations
        control=dict(controller_class='JointPositionController',controller_module='robosuite.controllers.joint_pos',control_dim=7,action_dim=8,gripper_dof=1,impedance_mode='fixed',input_min=[-1.]*7,input_max=[1.]*7,output_min=[-.05]*7,output_max=[.05]*7,semantics='actual_original_JointPositionController_relative_joint_zero_delta_plus_gripper_zero_action')
        plan=dict(schema_version='private_player_entry_gripper_hold_plan_v1',status='supported',initial_current_action_shape=[1],initial_current_action=[0.],joint_qpos_indices=[7,8],initial_gripper_qpos=[.02,-.02],initial_actuator_ctrl=[.04,-.04],latent_targets=[0.,0.],desired_position_ctrl=[.02,-.02],hold_action=[0.]*8,ee_policy=control['semantics'])
        setup=dict(status='supported',plan=plan,qpos_unchanged=True,time_unchanged=True,actual_sdk_gripper_action=[0.],actual_native_hold_action=[0.]*8,actual_current_action=[0.,0.],actual_position_ctrl=[.02,-.02])
        rows=[dict(phase='player_entry_reset' if i==0 else 'initial_hold',action=None if i==0 else [0.]*8,time=i/20,qpos=[0.,0.,1.,1.,0.,0.,0.,.02,-.02],object_position=[0.,0.,1.],target_freebody_velocity=dict(linear_qvel_m_s=[0.,0.,0.],angular_qvel_rad_s=[0.,0.,0.],finite=True),gripper_qpos=[.02,-.02],gripper_actuator_ctrl=[.04,-.04] if i==0 else [.02,-.02],gripper_current_action=[0.] if i==0 else [0.,0.]) for i in range(21)]
        return dict(schema_version='private_player_entry_hold_v2',entry_binding=dict(control=control),control_freq_hz=20.,duration_s=1.,tail_duration_s=.2,rows=rows,binding=dict(schema_version='private_player_entry_native_binding_v1',protocol=dict(protocol_version='actual_adapter_joint_zero_hold_v2',control_freq_hz=20.,hold_duration_s=1.,tail_duration_s=.2,action_dim=8,control=control),native_binding=dict(initial_hold_plan=plan)),initial_hold_setup=setup,initial_hold_observations=hold_observations(rows,tail_duration_s=.2,phase='initial_hold'))

    def test_entry_complete_second_and_real_sdk_targets_cannot_be_relabelled(self):
        module=self.module();from tests.integration.audit_lift_oracle import hold_observations
        entry=self.fixture();module.validate_entry_controls(entry,hold_observations)
        variants=[]
        bad=copy.deepcopy(entry);bad['rows']=bad['rows'][:-1];variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][0]['phase']='initial_reset';variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][2]['time']=bad['rows'][1]['time'];variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][1]['action']=[False]*8;variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][1]['action']=[0.]*7;variants.append(bad)
        bad=copy.deepcopy(entry);bad['schema_version']='private_player_entry_hold_v1';variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][1]['gripper_actuator_ctrl']=[.04,-.04];variants.append(bad)
        bad=copy.deepcopy(entry);bad['initial_hold_setup']['qpos_unchanged']=False;variants.append(bad)
        bad=copy.deepcopy(entry);bad['initial_hold_observations']['tail_row_indices']=[20];variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][20]['target_freebody_velocity']['linear_qvel_m_s'][0]=None;variants.append(bad)
        for index,bad in enumerate(variants):
            with self.subTest(index=index),self.assertRaises(ValueError):module.validate_entry_controls(bad,hold_observations)

    def test_native_dynamic_group_com_includes_fixed_mass_children(self):
        module=self.module()
        fields=dict(body_mass=[0.,0.,2.],body_ipos=[[0,0,0],[0,0,0],[0,0,.1]],body_pos=[[0,0,0],[0,0,0],[0,0,.2]],body_quat=[[1,0,0,0]]*3)
        arrays=dict(body_parentid=[0,0,1],jnt_bodyid=[1])
        self.assertEqual(module.native_group_com(fields,arrays,1),[0.,0.,.30000000000000004])
        fields['body_mass'][2]=0.
        with self.assertRaises(ValueError):module.native_group_com(fields,arrays,1)

    def test_actual_entry_support_com_drift_and_terminal_speed_are_independent_observations(self):
        module=self.module();self.assertTrue(hasattr(module,'entry_initial_checks'),'entry measurement evaluation absent')
        import itertools,math
        entry=self.fixture()
        for row in entry['rows']:
            row.update(contacts=[dict(geom_pair=[7,83],signed_distance_m=0.,normal_force_n=1.)],goal=dict(success=False,condition_values={'g':False}),physics=dict(finite=True,mass_inertia_valid=True,target_collision_present=True,max_revolute_violation_rad=0.,max_prismatic_violation_m=0.,contacts=[],target_positions_m=[[0.,0.,1.]]))
        supplement=dict(target=dict(body_id=1,qpos_indices=list(range(7)),collision_geometry=[dict(geom_id=83,corners_local_m=[list(corner) for corner in itertools.product(*[[-.02,.02]]*3)])]),support=dict(geom_ids=[7],normal=[0,0,1],point_m=[0,0,.98],center_m=[0,0,.955],rotation=[[1,0,0],[0,1,0],[0,0,1]],half_size_m=[1,1,.025]),native_binding_arrays=dict(body_parentid=[0,0],jnt_bodyid=[1]),model_fields=dict(body_mass=[0,1],body_ipos=[[0,0,0],[0,0,0]]))
        evaluation=dict(profile_ref='verify:F01_v1',max_penetration_m=.001,max_revolute_violation_rad=.001,max_prismatic_violation_m=.0001,workspace_bounds_m=[[-1,-1,0],[1,1,2]],allowed_contact_depth_m={})
        statuses,observations=module.entry_initial_checks(entry,supplement,evaluation)
        self.assertEqual(statuses,dict(initial_conditions='pass',initial_hold_stability='pass'))
        self.assertAlmostEqual(observations['min_com_height_m'],.02)
        self.assertTrue(callable(getattr(module,'entry_support_measurements',None)),'raw support measurement interface absent')
        self.assertTrue(all(module.entry_support_measurements(entry['rows'],supplement,evaluation)['valid_states']))
        self.assertTrue(callable(getattr(module,'merge_entry_checks',None)),'entry and oracle physical conjunction absent')
        from task_generator.lift_verifier import unknown_report
        from task_generator.physics import PHYSICS_CHECKS
        checks=unknown_report('task','a'*64,'verify:F01_v1',1001,'missing')['checks']
        for check in checks:
            if check['check_id'] in PHYSICS_CHECKS:check['status']='pass'
        entry['reset_rgb']=dict(status='pass');sample=dict(supplement=supplement,evidence_ids=['actual-entry-contract-unit-only'])
        merged,_=module.merge_entry_checks(checks,entry,sample,evaluation,'verify:F01_v1');found={check['check_id']:check for check in merged}
        self.assertEqual(found['initial_conditions']['status'],'pass');self.assertEqual(found['reset_rgb']['status'],'pass')
        changed=copy.deepcopy(entry);changed['rows'][-1]['physics']['mass_inertia_valid']=False
        merged,_=module.merge_entry_checks(checks,changed,sample,evaluation,'verify:F01_v1')
        self.assertEqual(next(c['status'] for c in merged if c['check_id']=='mass_inertia_valid'),'fail')
        changed=copy.deepcopy(entry);changed['rows'][-1]['target_freebody_velocity']['linear_qvel_m_s'][0]=.03
        self.assertEqual(module.entry_initial_checks(changed,supplement,evaluation)[0]['initial_hold_stability'],'fail')

        changed=copy.deepcopy(entry)
        for row in changed['rows']:row['qpos'][2]+=.02
        self.assertEqual(module.entry_initial_checks(changed,supplement,evaluation)[0]['initial_conditions'],'fail')
        changed=copy.deepcopy(entry);changed['rows'][0]['contacts']=[]
        self.assertEqual(module.entry_initial_checks(changed,supplement,evaluation)[0]['initial_conditions'],'fail')
        changed=copy.deepcopy(entry);changed['rows'][-1]['qpos'][3:7]=[math.cos(.1),0,0,math.sin(.1)]
        self.assertEqual(module.entry_initial_checks(changed,supplement,evaluation)[0]['initial_hold_stability'],'fail')

    def test_producer_entry_is_explicit_external_run_bound_not_implicit_v1_upgrade(self):
        module=self.module();self.assertTrue(callable(getattr(module,'load_player_entry',None)))
        import inspect
        from task_generator.lift_verifier import LiftReportProducer
        self.assertIn('player_entry_ref',inspect.signature(LiftReportProducer.seed_report).parameters)
        self.assertIn('entry_run_ref',inspect.signature(LiftReportProducer.seed_report).parameters)
        self.assertIn('player_entry_index_ref',inspect.signature(LiftReportProducer.batch_reports).parameters)

    def test_standalone_writer_preserves_unknown_private_reports_without_overwrite(self):
        self.assertIsNotNone(importlib.util.find_spec('tests.integration.audit_lift_reports'),'locked offline report publisher absent')
        from tests.integration.audit_lift_reports import publish_reports
        from task_generator.lift_verifier import unknown_report
        import tempfile,stat
        from pathlib import Path
        report=unknown_report('task','a'*64,'verify:F01_v1',1001,'missing actual evidence')
        bundle=dict(reports=[dict(label='unit-contract',report=report)],evidence_registry={},qualified=False,profile_enabled=False)
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'reports';manifest=publish_reports(output,bundle,dict(scope='offline-contract-only'))
            self.assertTrue(manifest['reports']);self.assertFalse(manifest['qualified'])
            for path in output.rglob('*'):
                if path.is_file():self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            with self.assertRaises(ValueError):publish_reports(output,bundle,{})

    def test_entry_raw_physics_cannot_vacuously_accept_missing_target_or_nonfinite_contact(self):
        module=self.module();self.assertTrue(callable(getattr(module,'validate_entry_physics',None)))
        entry=self.fixture()
        for row in entry['rows']:
            row.update(contacts=[dict(geom_pair=[7,83],signed_distance_m=0.,normal_force_n=1.)],physics=dict(finite=True,mass_inertia_valid=True,target_collision_present=True,max_revolute_violation_rad=0.,max_prismatic_violation_m=0.,contacts=[dict(geom_pair=[7,83],penetration_m=0.)],target_positions_m=[[0.,0.,1.]]))
        module.validate_entry_physics(entry,85)
        variants=[]
        bad=copy.deepcopy(entry);bad['rows'][0]['physics']['target_positions_m']=[];variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][0]['physics']['target_positions_m']=[[0.,0.]];variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][0]['physics']['finite']=1;variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][0]['physics']['contacts'][0]['penetration_m']=float('nan');variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][0]['contacts'][0]['signed_distance_m']=-.01;variants.append(bad)
        bad=copy.deepcopy(entry);bad['rows'][0]['contacts'][0]['geom_pair']=[7,99];variants.append(bad)
        for index,bad in enumerate(variants):
            with self.subTest(index=index),self.assertRaises(ValueError):module.validate_entry_physics(bad,85)

    def test_report_source_closure_explicitly_locks_optional_global_module(self):
        from tests.integration import audit_lift_reports as runner
        self.assertTrue(callable(getattr(runner,'validate_source_lock',None)))
        import tempfile
        from pathlib import Path
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);script=root/'report.py';script.write_text('# no execution in contract test\n')
            modules={}
            for name in ('lift_measurements','lift_verifier','lift_entry','lift_global_controls'):
                path=root/(name+'.py');path.write_text('# contract bytes only\n');modules[name]=file_ref(path)
            lock=dict(schema_version='lift_report_producer_sources_v1',script=file_ref(script),modules=modules)
            runner.validate_source_lock(lock,script)
            bad=copy.deepcopy(lock);bad['modules']['undeclared_executable']=bad['modules']['lift_entry']
            with self.assertRaises(ValueError):runner.validate_source_lock(bad,script)
            Path(modules['lift_global_controls']['path']).write_text('# modified\n')
            with self.assertRaises(ValueError):runner.validate_source_lock(lock,script)
