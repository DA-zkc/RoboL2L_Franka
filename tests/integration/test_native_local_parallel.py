"""Real candidate decomposition and complete-state worker replay differences."""
import hashlib
import math
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch


def open_fixture_context(payload):
    """Construct a new actual native model/data in a fresh worker interpreter."""
    return NativeLocalParallelTests().scene(payload['blocked'])[0]


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeLocalParallelTests(unittest.TestCase):
    def scene(self,blocked=False):
        import mujoco as mj
        obstacle='<geom name="wall" type="box" size=".01 .08 .01" pos=".2 0 .16"/>' if blocked else ''
        xml='<mujoco><option gravity="0 0 0"/><worldbody>'+obstacle+'<body name="hand"><inertial pos="0 0 .05" mass=".1" diaginertia=".001 .001 .001"/><joint name="x" type="slide" axis="1 0 0" range="-.5 .5"/><joint name="y" type="slide" axis="0 1 0" range="-.5 .5"/><joint name="z" type="slide" axis="0 0 1" range="-.5 .5"/><site name="eef" pos="0 0 .1"/><body pos="0 .04 .1"><joint name="left_joint" type="slide" axis="0 1 0" range="-.03 0"/><geom name="left" type="box" size=".015 .005 .015" mass=".1"/></body><body pos="0 -.04 .1"><joint name="right_joint" type="slide" axis="0 1 0" range="0 .03"/><geom name="right" type="box" size=".015 .005 .015" mass=".1"/></body></body><body name="payload" pos=".2 0 .1"><freejoint name="payload_joint"/><geom name="payload_geom" type="box" size=".015 .015000001 .015" mass=".1"/></body></worldbody></mujoco>'
        model=mj.MjModel.from_xml_string(xml);data=mj.MjData(model);mj.mj_forward(model,data)
        wrapper=SimpleNamespace(**{kind+'_name2id':lambda n,kind=kind:int(getattr(model,kind)(n).id) for kind in ('geom','joint','site','body')})
        wrapper.geom_id2name=lambda i:model.geom(i).name
        gripper=SimpleNamespace(joints=['left_joint','right_joint'],root_body='hand',important_sites={'grip_site':'eef'},important_geoms={'left_fingerpad':['left'],'right_fingerpad':['right']})
        env=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data)),robots=[SimpleNamespace(robot_model=SimpleNamespace(joints=['x','y','z']),gripper=gripper)],_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
        context=SimpleNamespace(model=model,data=data,entry=env,seed=7,bindings={'payload':{'body_id':model.body('payload').id,'geom_ids':{'payload_geom':model.geom('payload_geom').id},'joint_ids':[model.joint('payload_joint').id]}},semantic_parts={},profile={'native_measurement_plan':{'search':{'gripper_closure_samples':7}}})
        parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=.08,damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.00001,sweep_translation_step_m=.005,sweep_rotation_step_rad=.03,sweep_joint_step=.03)
        pool=[]
        for index,x in enumerate((2.,.2)):
            pool.append(dict(candidate_id=str(index),pose={'position_m':[x,0,.1],'rotation':[[1,0,0],[0,1,0],[0,0,1]]},approach_pose={'position_m':[x,0,.2],'rotation':[[1,0,0],[0,1,0],[0,0,1]]}))
        return context,parameters,pool

    def test_serial_contact_decomposition_matches_frozen_positive_and_negative(self):
        import numpy as np
        import task_generator.native_candidates as current
        from task_proposer.contracts import require
        source=Path(__file__).parents[1]/'fixtures'/'native-grasp-d315-reference.txt'
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),'9bad73a914408866bb26e3bb335f29844bd8d268e5a7d4c740e6d823f04a410e')
        namespace=dict(math=math,require=require,measure_gripper_geometry=current.measure_gripper_geometry,install_candidate_joints=current.install_candidate_joints)
        exec(compile(source.read_text(),str(source),'exec'),namespace)
        for blocked in (False,True):
            c,p,pool=self.scene(blocked);before={k:getattr(c.data,k).copy() for k in ('qpos','qvel','ctrl','qacc_warmstart','qfrc_applied','xfrc_applied')}
            namespace['native_grasp_candidates']=lambda *args,**kwargs:{'candidates':pool}
            old_attempts=[];new_attempts=[]
            old=list(namespace['iter_native_grasp_candidates'](c,'payload',joint_values={},parameters=p,closure_samples=7,heartbeat=lambda:None,attempts=old_attempts))
            with patch.object(current,'native_grasp_candidates',return_value={'candidates':pool}):
                new=list(current.iter_native_grasp_candidates(c,'payload',joint_values={},parameters=p,closure_samples=7,heartbeat=lambda:None,attempts=new_attempts))
            self.assertEqual(new,old);self.assertEqual(new_attempts,old_attempts)
            self.assertEqual(len(new_attempts),2)
            self.assertTrue(new,'fixture must include a real bilateral-contact positive')
            for key,value in before.items():np.testing.assert_array_equal(getattr(c.data,key),value)

    def test_independent_source_job_matches_serial_local_witness_and_keeps_state(self):
        import numpy as np
        import task_generator.native_candidates as candidates
        from task_generator.local_collector import _grasp_approach
        from task_generator.local_parallel import handle
        class SerialExecutor:
            def evaluate(self,jobs,*,handler,serial,accept=None):
                rows=[];selected=None;index=None
                for i,job in enumerate(jobs):
                    row=serial(job);rows.append(row)
                    if accept and accept(row):selected=row;index=i;break
                return {'results':rows,'selected':selected,'selected_index':index}
        for blocked in (False,True):
            c,p,pool=self.scene(blocked);before=c.data.qpos.copy();morphology=candidates.measure_gripper_geometry(c)
            with patch.object(candidates,'native_grasp_candidates',return_value={'candidates':pool}):
                serial=_grasp_approach(c,{'subject':'payload'},p,morphology,lambda:None)
                replay=_grasp_approach(c,{'subject':'payload'},p,morphology,lambda:None,pool=SerialExecutor())
            self.assertEqual(replay,serial)
            self.assertEqual(serial['key_poses']['status'],'pass')
            self.assertEqual(serial['local_path']['status'],'unknown' if blocked else 'pass')
            np.testing.assert_array_equal(c.data.qpos,before)

    def test_fresh_native_workers_match_serial_positive_and_blocked_segment(self):
        import task_generator.native_candidates as candidates
        from task_generator.native_parallel import NativePool
        from task_generator.local_collector import _grasp_approach
        from task_generator.local_parallel import integration_state
        for blocked in (False,True):
            with self.subTest(blocked=blocked),tempfile.TemporaryDirectory() as folder:
                c,p,domain=self.scene(blocked);morphology=candidates.measure_gripper_geometry(c)
                c.data.qvel[:]=.017;before=integration_state(c)
                policy=dict(directory=str(Path(folder)/'budget'),policy=dict(max_scenes=3,max_cpu_tokens=3,max_memory_mib=100,gpu_limits={},reserved_scenes=0,reserved_cpu_tokens=0,reserved_memory_mib=0),scene_memory_mib=10,worker_count=2)
                with patch.object(candidates,'native_grasp_candidates',return_value={'candidates':domain}):
                    serial=_grasp_approach(c,{'subject':'payload'},p,morphology,lambda:None)
                    from task_proposer.artifacts import file_ref
                    with NativePool(initializer='tests.integration.test_native_local_parallel:open_fixture_context',payload={'blocked':blocked},budget=policy,heartbeat=lambda:None,folder=Path(folder)/'workers',source_refs={'tests.integration.test_native_local_parallel':file_ref(__file__)}) as pool:
                        replay=_grasp_approach(c,{'subject':'payload'},p,morphology,lambda:None,pool=pool)
                        self.assertTrue(pool.children,'test must execute actual fresh workers')
                        self.assertTrue(all(row['process'].pid!=os.getpid() for row in pool.children))
                self.assertEqual(replay,serial)
                self.assertEqual(replay['key_poses']['status'],'pass')
                self.assertEqual(replay['local_path']['status'],'unknown' if blocked else 'pass')
                self.assertEqual(integration_state(c),before)
