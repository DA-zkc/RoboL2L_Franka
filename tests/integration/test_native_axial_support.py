"""Finite axial candidates use actual scene support, including rotated scenes."""
import os,unittest
from types import SimpleNamespace

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeAxialSupportTests(unittest.TestCase):
    def test_aperture_axis_adds_touching_support_and_keeps_prior_samples(self):
        import mujoco,numpy as np
        from task_generator.native_candidates import native_target_candidates
        for rotated in (False,True):
            rotation=np.array([[0,0,1],[0,1,0],[-1,0,0]]) if rotated else np.eye(3)
            quat='.7071067811865476 0 .7071067811865476 0' if rotated else '1 0 0 0'
            text=lambda values:' '.join(str(x) for x in values)
            pos=lambda values:text(rotation@np.asarray(values))
            xml=f'<mujoco><option gravity="{pos([0,0,-9.81])}"/><worldbody><geom name="table_collision" type="box" pos="{pos([0,0,.85])}" quat="{quat}" size=".3 .3 .05"/><body name="peg" pos="{pos([.15,0,.95])}" quat="{quat}"><geom name="shaft" type="cylinder" size=".005 .1"/></body><body name="nut" pos="{pos([-.1,0,.92])}" quat="{quat}"><freejoint name="nut_free"/><geom name="wall0" type="box" pos=".03 0 0" size=".01 .04 .01"/><geom name="wall1" type="box" pos="-.03 0 0" size=".01 .04 .01"/><geom name="wall2" type="box" pos="0 .03 0" size=".02 .01 .01"/><geom name="wall3" type="box" pos="0 -.03 0" size=".02 .01 .01"/></body></worldbody></mujoco>'
            model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
            wrapper=SimpleNamespace(joint_id2name=lambda j:mujoco.mj_id2name(model,mujoco.mjtObj.mjOBJ_JOINT,j),geom_name2id=lambda name:mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_GEOM,name))
            nut=model.body('nut').id;peg=model.body('peg').id;shaft=model.geom('shaft').id
            context=SimpleNamespace(model=model,data=data,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper)),bindings={'nut':{'body_id':nut,'joint_ids':[0]},'peg':{'body_id':peg,'joint_ids':[]}},profiles={'goal':{}})
            functional={'records':[dict(kind='bore',entity='nut',frame=dict(position_m=data.xpos[nut].tolist(),rotation=data.xmat[nut].reshape(3,3).tolist()),dimensions={'half_thickness_m':.01}),dict(kind='shaft',entity='peg',frame=dict(position_m=data.geom_xpos[shaft].tolist(),rotation=data.geom_xmat[shaft].reshape(3,3).tolist()),dimensions={'half_length_m':.1})]}
            candidates=native_target_candidates(context,{'subject':'nut','target':'peg','predicate':'inserted','profile_ref':'goal'},functional)
            heights=[float((rotation.T@np.asarray(row['pose']['position_m']))[2]) for row in candidates]
            for expected in (.86,.91,.95,1.04):self.assertTrue(any(abs(value-expected)<1e-9 for value in heights),(rotated,expected,heights))
            supported=[row for row in candidates if 'source_support_patch' in row]
            self.assertTrue(any(row['source_support_patch']['native_refs']['geoms']==['table_collision'] for row in supported))
