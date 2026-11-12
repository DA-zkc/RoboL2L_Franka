import os
import unittest
from types import SimpleNamespace


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeMechanismContactTests(unittest.TestCase):
    def test_external_pad_candidates_touch_actual_moving_geometry_without_mutating_source(self):
        import mujoco,numpy as np
        from task_generator.native_mechanism_contact import contact_candidates,measure_contact
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body name="hand" pos="0 0 .5"><freejoint name="hand_free"/><geom size=".03" mass="1" contype="0" conaffinity="0"/><site name="eef"/><body pos="0 .02 .1"><joint name="left" type="slide" axis="0 1 0" range="0 .04"/><geom name="pad_l" type="box" size=".01 .005 .02" mass=".1"/></body><body pos="0 -.02 .1"><joint name="right" type="slide" axis="0 -1 0" range="0 .04"/><geom name="pad_r" type="box" size=".01 .005 .02" mass=".1"/></body></body><body name="device" pos=".3 0 .3"><body name="moving"><joint name="mechanism" axis="0 0 1" range="-1 1"/><geom name="panel" type="box" size=".15 .1 .02" mass="1"/></body></body></worldbody></mujoco>')
        data=mujoco.MjData(model);data.qpos[7:9]=.03;mujoco.mj_forward(model,data);original=data.qpos.copy()
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')})
        wrapper.geom_id2name=lambda i:model.geom(i).name
        gripper=SimpleNamespace(important_sites={'grip_site':'eef'},important_geoms={'left_fingerpad':['pad_l'],'right_fingerpad':['pad_r']},joints=['left','right'],root_body='hand')
        context=SimpleNamespace(model=model,data=data,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),robots=[SimpleNamespace(gripper=gripper)]),bindings={'device':{'body_id':model.body('device').id}},semantic_parts={})
        pool=contact_candidates(context,'device',[model.geom('panel').id],parameters={'max_penetration_m':.003})
        self.assertTrue(pool)
        from unittest.mock import patch
        with patch('task_generator.native_mechanism_contact._tilted_external_contacts',return_value=[]):
            original_pool=contact_candidates(context,'device',[model.geom('panel').id],parameters={'max_penetration_m':.003})
        self.assertEqual([row for row in pool if 'external_orientation_refinement_rad' not in row],original_pool)
        successes=[];tilted_successes=[]
        self.assertTrue(any('external_orientation_refinement_rad' in candidate for candidate in pool))
        for candidate in pool:
            proposed=mujoco.MjData(model);proposed.qpos[:]=data.qpos
            pose=candidate['pose'];quat=np.empty(4);mujoco.mju_mat2Quat(quat,np.asarray(pose['rotation']).reshape(-1))
            proposed.qpos[:3]=pose['position_m'];proposed.qpos[3:7]=quat;mujoco.mj_forward(model,proposed)
            measurement=measure_contact(model,proposed,pose['native_contact'])
            if measurement['status']=='pass':
                successes.append(measurement)
                if 'external_orientation_refinement_rad' in candidate:
                    from task_generator.kinematics import _collision_free
                    if _collision_free(proposed,{'max_penetration_m':.003}):tilted_successes.append(measurement)
        self.assertTrue(successes)
        self.assertTrue(tilted_successes)
        self.assertTrue(all(row['contacts'] for row in successes))
        self.assertTrue(np.array_equal(data.qpos,original))
        moved=mujoco.MjData(model);moved.qpos[:]=data.qpos;moved.qpos[:3]=[4,4,4];mujoco.mj_forward(model,moved)
        self.assertEqual(measure_contact(model,moved,pool[0]['pose']['native_contact'])['status'],'unknown')
