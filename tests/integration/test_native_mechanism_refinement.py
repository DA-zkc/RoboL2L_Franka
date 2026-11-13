"""Actual source-frame contact candidates; no full mechanism policy claim."""
import os,unittest
from types import SimpleNamespace

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeMechanismRefinementTests(unittest.TestCase):
    def context(self):
        import mujoco
        xml='''<mujoco><option gravity="0 0 0"/><worldbody>
        <body name="hand" pos="0 0 .5"><freejoint/><geom size=".01" mass="1" contype="0" conaffinity="0"/><site name="eef"/>
        <body pos="0 .0045 .1"><joint name="left" type="slide" axis="0 1 0" range="0 .04"/><geom name="pad_l" type="box" size=".008 .005 .008" mass=".1"/></body>
        <body pos="0 -.0045 .1"><joint name="right" type="slide" axis="0 -1 0" range="0 .04"/><geom name="pad_r" type="box" size=".008 .005 .008" mass=".1"/></body></body>
        <body name="device" pos=".3 0 .3"><joint name="mechanism" type="slide" axis="0 1 0" range="-.2 0"/><geom name="handle" type="box" size=".04445 .0077 .00817" mass="1"/></body>
        </worldbody></mujoco>'''
        model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);data.qpos[7:9]=.04;mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')});wrapper.geom_id2name=lambda i:model.geom(i).name
        gripper=SimpleNamespace(important_sites={'grip_site':'eef'},important_geoms={'left_fingerpad':['pad_l'],'right_fingerpad':['pad_r']},joints=['left','right'],root_body='hand')
        return SimpleNamespace(model=model,data=data,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),robots=[SimpleNamespace(gripper=gripper)]),bindings={'device':{'body_id':model.body('device').id}},semantic_parts={})

    def test_tilted_contact_uses_measured_interior_opening_and_keeps_source_pure(self):
        import mujoco,numpy as np
        from task_generator.native_mechanism_contact import contact_candidates,measure_contact
        from task_generator.kinematics import clone_native_data,_collision_free
        context=self.context();model=context.model;data=context.data;before=data.qpos.copy();parameters={'max_penetration_m':.003}
        pool=contact_candidates(context,'device',[model.geom('handle').id],parameters=parameters)
        refined=[row for row in pool if row.get('orientation_refinement_rad')]
        self.assertTrue(refined,'source-frame angular refinement candidates missing')
        self.assertTrue(any('face_offset_fractions' in row and not row.get('orientation_refinement_rad') for row in pool),'legacy external face candidates must remain')
        successes=[]
        for row in refined:
            self.assertEqual(row['gripper_joint_values'],row['pose']['gripper_joint_values'])
            proposed=clone_native_data(model,data)
            for name,value in row['gripper_joint_values'].items():
                self.assertGreater(value[0],0);self.assertLess(value[0],.04)
                proposed.qpos[model.jnt_qposadr[model.joint(name).id]]=value[0]
            pose=row['pose'];quat=np.empty(4);mujoco.mju_mat2Quat(quat,np.asarray(pose['rotation']).ravel());proposed.qpos[:3]=pose['position_m'];proposed.qpos[3:7]=quat;mujoco.mj_forward(model,proposed)
            result=measure_contact(model,proposed,pose['native_contact'])
            if result['status']=='pass' and _collision_free(proposed,parameters):successes.append((row,proposed))
        self.assertTrue(successes,'refined source geometry must produce actual bilateral contact within unchanged caps')
        self.assertTrue(np.array_equal(before,data.qpos));self.assertEqual(data.time,0)
        row,proposed=successes[0];definition=row['pose']['native_contact']
        # Physically withdraw one pad; a bilateral record cannot pass on the remaining pad.
        proposed.qpos[model.jnt_qposadr[model.joint('left').id]]=.04;mujoco.mj_forward(model,proposed)
        result=measure_contact(model,proposed,definition)
        self.assertEqual(result['status'],'unknown')
