"""Actual MuJoCo release physics; transport is a separately tested boundary."""
import os,unittest
from types import SimpleNamespace
from unittest.mock import patch

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires locked native runtime')
class NativeReleaseTests(unittest.TestCase):
    def fixture(self,articulated_background=False):
        import mujoco,numpy as np
        from robosuite.models.grippers.panda_gripper import PandaGripper
        gripper=PandaGripper(idn=0);j1,j2=gripper.joints;a1,a2=gripper.actuators
        xml=f'<mujoco><option timestep=".002"/><worldbody><geom name="floor" type="plane" size="1 1 .1"/><body name="{gripper.root_body}" pos="0 0 .2"><site name="eef"/><body pos=".06 0 0"><joint name="{j1}" type="slide" axis="1 0 0" range="-.05 .05" damping="10"/><geom size=".005" mass=".1"/></body><body pos="-.06 0 0"><joint name="{j2}" type="slide" axis="1 0 0" range="-.05 .05" damping="10"/><geom size=".005" mass=".1"/></body></body><body name="payload" pos="0 0 .025"><freejoint name="payload_joint"/><geom name="payload_geom" size=".02" mass=".1"/></body></worldbody><actuator><position name="{a1}" joint="{j1}" kp="100" ctrlrange="-.05 .05"/><position name="{a2}" joint="{j2}" kp="100" ctrlrange="-.05 .05"/></actuator></mujoco>'
        if articulated_background:
            xml=xml.replace('</worldbody>','<body name="cabinet" pos=".5 0 .1"><geom type="box" size=".03 .03 .03"/><body name="drawer" pos=".1 0 0"><joint name="drawer_joint" type="slide" axis="1 0 0" damping="10"/><geom type="box" size=".02 .02 .02" mass=".1"/></body></body></worldbody>')
        model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint','actuator')},joint_id2name=lambda j:model.joint(j).name)
        controller=SimpleNamespace(name='JOINT_POSITION',impedance_mode='fixed',qpos_index=[],input_min=np.zeros(0),input_max=np.zeros(0),output_min=np.zeros(0),output_max=np.zeros(0),update=lambda **k:None)
        env=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data)),robots=[SimpleNamespace(controller=controller,gripper=gripper)],action_dim=1,control_timestep=.05,_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        def pre_action(action,policy_step):
            formatted=env.robots[0].gripper.format_action(np.asarray(action));live=env.sim.data._data
            live.ctrl[:]=formatted*.05
        env._pre_action=pre_action
        body=wrapper.body_name2id('payload');joint=wrapper.joint_name2id('payload_joint')
        def observe():
            live=env.sim.data._data;valid=abs(float(live.xpos[body,2])-.02)<.002 and abs(float(live.cvel[body,5]))<.02
            env._tg_leaf_candidates={'placed':valid};return {'condition_values':{'placed':valid}}
        env.observe_generated_goal=observe
        limits=dict(duration_s=1.,settled_window_s=.2,max_displacement_m=.01,max_rotation_rad=.1,max_linear_speed_m_s=.02,max_angular_speed_rad_s=.2)
        context=SimpleNamespace(model=model,data=data,entry=env,seed=1,bindings={'object':{'body_id':body,'joint_ids':[joint],'geom_ids':{'payload_geom':wrapper.geom_name2id('payload_geom')}}},profiles={'goal':{}},profile={'max_local_probe_duration_s':1.})
        if articulated_background:context.bindings['cabinet']={'body_id':wrapper.body_name2id('cabinet'),'joint_ids':[wrapper.joint_name2id('drawer_joint')],'geom_ids':{}}
        physics=dict(profile_ref='actual',max_penetration_m=.003,max_revolute_violation_rad=1e-5,max_prismatic_violation_m=1e-5,workspace_bounds_m=[[-2,-2,-2],[2,2,2]])
        target={'status':'pass','joint_values':{'payload_joint':[0,0,.02,1,0,0,0]}}
        return context,target,physics,limits
    def test_release_uses_transport_endpoint_then_real_gravity_and_preserves_source(self):
        import numpy as np
        from task_generator.native_release import measure_release_transport
        context,target,physics,limits=self.fixture(articulated_background=True);before=context.data.qpos.copy();robots=context.entry.robots;latent=robots[0].gripper.current_action.copy();velocity=context.data.qvel.copy();initial_time=context.data.time
        transport={'status':'pass','samples_checked':3,'ik':{'status':'pass'},'path':{'status':'pass','qpos':before.tolist()}}
        candidate={'status':'pass','joint_values':{},'release_geometry':{'actual_fixture':'entry'}}
        with patch('task_generator.native_release.release_candidates',return_value=[candidate]),patch('task_generator.attached_path.measure_attached_transport',return_value=transport):
            result=measure_release_transport(context,{'id':'placed','subject':'object','predicate':'inside_released','profile_ref':'goal'},{'status':'pass'},target,{},parameters={'position_tolerance_m':.002,'rotation_tolerance_rad':.1},physics=physics,search={'target_stability':limits},heartbeat=lambda:None)
        from task_generator.physics import judge_native
        bad=[(c['check_id'],row['physics']['contacts'],row['physics']['max_prismatic_violation_m']) for attempt in result.get('attempts',[]) for op in attempt.get('opening_attempts',[]) for probe in op['probes'] for row in probe['rows'] for c in judge_native(row['physics'],physics) if c['status']!='pass']
        from task_proposer.identity import canonical
        canonical(result)
        self.assertEqual(result['status'],'pass',str(bad[:3]));self.assertEqual(result['release']['probes'][0]['initial_qpos'],before.tolist())
        rows=result['release']['probes'][0]['rows'];body=str(context.bindings['object']['body_id']);self.assertGreater(rows[0]['positions'][body][2],.024);self.assertLess(rows[-1]['positions'][body][2],.021)
        self.assertTrue(np.array_equal(context.data.qpos,before));self.assertTrue(np.array_equal(context.data.qvel,velocity));self.assertEqual(context.data.time,initial_time);self.assertIs(context.entry.robots,robots);self.assertTrue(np.array_equal(robots[0].gripper.current_action,latent))
    def test_colliding_release_is_not_promoted_to_success(self):
        from task_generator.native_release import measure_release_transport
        context,target,physics,limits=self.fixture();physics['max_penetration_m']=0.
        transport={'status':'pass','samples_checked':3,'ik':{'status':'pass'},'path':{'status':'pass','qpos':context.data.qpos.tolist()}}
        with patch('task_generator.native_release.release_candidates',return_value=[{'status':'pass','joint_values':{}}]),patch('task_generator.attached_path.measure_attached_transport',return_value=transport):
            result=measure_release_transport(context,{'id':'placed','subject':'object','predicate':'inside_released','profile_ref':'goal'},{'status':'pass'},target,{},parameters={'position_tolerance_m':.002,'rotation_tolerance_rad':.1},physics=physics,search={'target_stability':limits},heartbeat=lambda:None)
        from task_proposer.identity import canonical
        canonical(result)
        self.assertEqual(result['status'],'unknown')
    def test_geometry_candidates_use_actual_entry_plane_and_preserve_source(self):
        from task_generator.native_release import release_candidates
        context,target,_,_=self.fixture();before=context.data.qpos.copy()
        record={'kind':'cavity','entity':'container','frame':{'position_m':[0,0,0],'rotation':[[1,0,0],[0,1,0],[0,0,1]]},'dimensions':{'entry_upper_m':[.1,.1,.1]}}
        with patch('runtime_plugins.tg_generated_env.functional_geometry.collect_functional_records',return_value={'records':[record]}):
            rows=release_candidates(context,{'predicate':'inside_released','subject':'object','profile_ref':'goal'},{'qpos':before.tolist()},target,{}, {'position_tolerance_m':.002})
        self.assertEqual(len(rows),2);self.assertAlmostEqual(rows[0]['joint_values']['payload_joint'][2],.022);self.assertAlmostEqual(rows[1]['joint_values']['payload_joint'][2],.122)
        self.assertEqual(context.data.qpos.tolist(),before.tolist());self.assertEqual(rows[0]['release_geometry']['record'],record)
    def test_released_goal_at_wrong_endpoint_cannot_validate_original_stage(self):
        from task_generator.native_release import measure_release_transport
        context,target,physics,limits=self.fixture();target['joint_values']['payload_joint'][0]=.01
        transport={'status':'pass','samples_checked':3,'ik':{'status':'pass'},'path':{'status':'pass','qpos':context.data.qpos.tolist()}}
        with patch('task_generator.native_release.release_candidates',return_value=[{'status':'pass','joint_values':{}}]),patch('task_generator.attached_path.measure_attached_transport',return_value=transport):
            result=measure_release_transport(context,{'id':'placed','subject':'object','predicate':'inside_released','profile_ref':'goal'},{'status':'pass'},target,{},parameters={'position_tolerance_m':.002,'rotation_tolerance_rad':.1},physics=physics,search={'target_stability':limits},heartbeat=lambda:None)
        from task_proposer.identity import canonical
        canonical(result)
        self.assertEqual(result['status'],'pass');self.assertTrue(result['requires_stage_materialization']);self.assertFalse(result['requested_pose_match']);self.assertAlmostEqual(result['realized_joint_values']['payload_joint'][0],0.)

    def test_deduplicated_actual_maximum_aperture_is_not_discarded(self):
        from task_generator.native_release import measure_release_transport
        context,target,physics,limits=self.fixture()
        transport={'status':'pass','samples_checked':3,'ik':{'status':'pass'},'path':{'status':'pass','qpos':context.data.qpos.tolist()}}
        opening={'basis':'actual_reset_aperture','normalized_target':-1.,'joint_values':{}}
        with patch('task_generator.native_release.release_candidates',return_value=[{'status':'pass','joint_values':{}}]),patch('task_generator.attached_path.measure_attached_transport',return_value=transport),patch('task_generator.native_control.source_gripper_openings',return_value=[opening]):
            result=measure_release_transport(context,{'id':'placed','subject':'object','predicate':'inside_released','profile_ref':'goal'},{'status':'pass'},target,{},parameters={'position_tolerance_m':.002,'rotation_tolerance_rad':.1},physics=physics,search={'target_stability':limits},heartbeat=lambda:None)
        from task_proposer.identity import canonical
        canonical(result)
        self.assertEqual(result['status'],'pass');self.assertEqual(result['release']['opening'],opening)

    def test_numpy_joint_match_evidence_is_plain_json_boolean(self):
        import numpy as np
        from task_generator.native_release import joint_values_match
        from task_proposer.identity import canonical
        parameters=dict(position_tolerance_m=.002,rotation_tolerance_rad=.1)
        for kind,values in [(0,[0,0,0,1,0,0,0]),(1,[1,0,0,0]),(2,[0]),(3,[0])]:
            first=np.asarray(values,dtype=float);second=first.copy()
            for delta in (0.,.2):
                second[0]=first[0]+delta
                value=joint_values_match(kind,first,second,parameters)
                canonical(dict(within_original_tolerance=value))
                self.assertIs(type(value),bool)
