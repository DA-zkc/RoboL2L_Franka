"""Replay a saved native source state with compound collision geometry."""
import os
import unittest

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1' and os.environ.get('NATIVE_GRASP_SOURCE_RESULT'),'requires saved actual native source result')
class NativeGraspSamplingTest(unittest.TestCase):
    def test_compound_surface_search_finds_actual_contact_without_moving_source(self):
        import json
        from pathlib import Path
        from types import SimpleNamespace
        import mujoco
        from robosuite.models.grippers.panda_gripper import PandaGripper
        from task_generator.native_candidates import install_candidate_joints,find_native_grasp_candidate
        from task_generator.native_grasp_sampling import supplemental_grasp_candidates
        from task_generator.kinematics import _collision_free
        native=json.loads(Path(os.environ['NATIVE_GRASP_SOURCE_RESULT']).read_text())
        report=json.loads(Path(native['report']['path']).read_text());records={}
        for check in report['checks']:
            if check['check_id'] not in ('oracle.grasp','oracle.shared_scene'):continue
            for eid in check['evidence_refs']:
                value=json.loads(Path(native['evidence_registry'][eid]['path']).read_text())
                if 'check_id' in value:records[check['check_id']]=value['measurement']
        old=records['oracle.grasp']['native_geometry_witness']['candidate_measurement']
        self.assertEqual(old['status'],'unknown')
        self.assertTrue(all(a['ik']['status']=='unknown' for a in old['attempts']))
        build=json.loads(Path(native['request']['build_manifest']['path']).read_text())
        model=mujoco.MjModel.from_xml_path(next(f['path'] for f in build['native_files'] if f['path'].endswith('/model.xml')))
        data=mujoco.MjData(model)
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')})
        wrapper.geom_id2name=lambda i:model.geom(i).name
        bindings={b['entity']:dict(body_id=int(wrapper.body_name2id(b['body'])),joint_ids=[int(wrapper.joint_name2id(n)) for n in b['joints']],geom_ids={n:int(wrapper.geom_name2id(n)) for n in b['geoms']}) for b in build['binding_map']}
        gripper=PandaGripper(idn=0);robot=SimpleNamespace(robot_model=SimpleNamespace(joints=['robot0_joint'+str(i) for i in range(1,8)]),gripper=gripper)
        context=SimpleNamespace(model=model,data=data,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),robots=[robot]),bindings=bindings,seed=native['request']['seed'],semantic_parts={})
        install_candidate_joints(context,data,records['oracle.shared_scene']['stage_measurements'][0]['measurement']['joint_values'])
        snapshot=json.loads(Path(native['entry_snapshot']['path']).read_text())
        install_candidate_joints(context,data,{k:v['qpos'] for k,v in snapshot['joints'].items()})
        before=data.qpos.copy();parameters=records['oracle.grasp']['precision_sampling']['parameters']
        result=find_native_grasp_candidate(context,'object',joint_values={},parameters=parameters,closure_samples=9,heartbeat=lambda:None)
        self.assertEqual(result['status'],'pass')
        self.assertIn('native_geometry_sampling',result['candidate'])
        held=mujoco.MjData(model);held.qpos[:]=result['qpos'];mujoco.mj_forward(model,held)
        self.assertTrue(_collision_free(held,parameters))
        groups=[{int(wrapper.geom_name2id(n)) for n in gripper.important_geoms[k]} for k in ('left_fingerpad','right_fingerpad')]
        subject=set(bindings['object']['geom_ids'].values());touch=[False,False]
        for contact in held.contact[:held.ncon]:
            pair={int(contact.geom1),int(contact.geom2)}
            if contact.dist<=0 and pair.intersection(subject):
                for i,group in enumerate(groups):touch[i]=touch[i] or bool(pair.intersection(group))
        self.assertEqual(touch,[True,True]);self.assertEqual(data.qpos.tolist(),before.tolist())
