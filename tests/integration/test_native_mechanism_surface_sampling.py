import os
import unittest
from types import SimpleNamespace


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeMechanismSurfaceTests(unittest.TestCase):
    def context(self,obstacles=''):
        import mujoco
        xml='<mujoco><worldbody>'+obstacles+'<body name="hand" pos="0 0 .7"><freejoint/><geom name="hand_collision" size=".005" mass="1"/><site name="eef"/><body pos="0 .02 .1"><joint name="left" type="slide" axis="0 1 0" range="0 .04"/><geom name="pad_l" type="box" size=".01 .005 .02" mass=".1"/></body><body pos="0 -.02 .1"><joint name="right" type="slide" axis="0 -1 0" range="0 .04"/><geom name="pad_r" type="box" size=".01 .005 .02" mass=".1"/></body></body><body name="device" pos=".3 0 .3"><joint name="mechanism" axis="0 0 1" range="-1 1"/><geom name="panel" type="box" size=".15 .1 .02" mass="1"/></body></worldbody></mujoco>'
        model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);data.qpos[7:9]=.03;mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')});wrapper.geom_id2name=lambda i:model.geom(i).name
        gripper=SimpleNamespace(important_sites={'grip_site':'eef'},important_geoms={'left_fingerpad':['pad_l'],'right_fingerpad':['pad_r']},joints=['left','right'],root_body='hand')
        return SimpleNamespace(model=model,data=data,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),robots=[SimpleNamespace(gripper=gripper)]),bindings={'device':{'body_id':model.body('device').id}},semantic_parts={})

    def test_surface_offsets_preserve_center_and_recover_blocked_center_contact(self):
        import mujoco,numpy as np
        from task_generator.native_mechanism_contact import contact_candidates,measure_contact
        from task_generator.kinematics import _collision_free
        context=self.context();parameters={'max_penetration_m':.003}
        baseline=contact_candidates(context,'device',[context.model.geom('panel').id],parameters=parameters)
        # Physical small obstacles block each former face-center hand position.
        centers={tuple(row['pose']['position_m']) for row in baseline if row.get('face_offset_fractions',[0,0])==[0,0]}
        obstacles=''.join('<geom type="sphere" size=".005" pos="'+' '.join(map(str,p))+'"/>' for p in centers)
        context=self.context(obstacles);model=context.model;original=context.data.qpos.copy()
        candidates=contact_candidates(context,'device',[model.geom('panel').id],parameters=parameters)
        results={True:[],False:[]}
        for row in candidates:
            data=mujoco.MjData(model);data.qpos[:]=original;pose=row['pose'];quat=np.empty(4)
            mujoco.mju_mat2Quat(quat,np.asarray(pose['rotation']).reshape(-1));data.qpos[:3]=pose['position_m'];data.qpos[3:7]=quat;mujoco.mj_forward(model,data)
            clear=_collision_free(data,parameters) and measure_contact(model,data,pose['native_contact'])['status']=='pass'
            results[row.get('face_offset_fractions',[0,0])==[0,0]].append(clear)
        self.assertTrue(results[True]);self.assertFalse(any(results[True]))
        self.assertTrue(any(results[False]))
        self.assertTrue(np.array_equal(context.data.qpos,original))
