"""Saved real precision scene: preserve attachment and check the complete route."""
import os
import unittest

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1' and os.environ.get('NATIVE_CORRIDOR_INPUT'),'requires saved native precision path inputs')
class NativeAttachmentCorridorTest(unittest.TestCase):
    def test_geometry_corridor_connects_source_to_original_target_with_original_caps(self):
        import json
        from pathlib import Path
        import mujoco
        import numpy as np
        from task_generator.attachment_corridor import geometry_goal_corridors
        from task_generator.path_search import find_attached_path
        value=json.loads(Path(os.environ['NATIVE_CORRIDOR_INPUT']).read_text())
        native=json.loads(Path(value['source_result']['path']).read_text())
        build=json.loads(Path(native['request']['build_manifest']['path']).read_text())
        model=mujoco.MjModel.from_xml_path(next(row['path'] for row in build['native_files'] if row['path'].endswith('/model.xml')))
        data=mujoco.MjData(model);data.qpos[:]=value['source_qpos'];mujoco.mj_forward(model,data);before=data.qpos.copy()
        binding={key:value[key] for key in ('object_joint_id','object_geom_ids','pad_geom_groups','gripper_root_body_id')}
        result=find_attached_path(model,data,value['site_id'],value['arm_joint_ids'],value['target_qpos'],parameters=value['parameters'],seed=native['request']['seed'],**binding)
        self.assertEqual(result['status'],'pass')
        self.assertEqual(result['reason'],'native_checked_geometry_corridor')
        self.assertTrue(all(segment['status']=='pass' for segment in result['segments']))
        self.assertGreater(len(result['segments']),2)
        self.assertEqual(result['waypoints'][0],[value['source_qpos'][int(model.jnt_qposadr[j])] for j in value['arm_joint_ids']])
        self.assertEqual(result['waypoints'][-1],[value['target_qpos'][int(model.jnt_qposadr[j])] for j in value['arm_joint_ids']])
        self.assertEqual(data.qpos.tolist(),before.tolist());self.assertEqual(data.time,0.)
        # Verify the resulting object transform from the same measured grasp.
        final=mujoco.MjData(model);final.qpos[:]=result['qpos'];mujoco.mj_forward(model,final)
        site=value['site_id'];body=int(model.jnt_bodyid[value['object_joint_id']])
        source_rotation=data.site_xmat[site].reshape(3,3);relative=source_rotation.T@(data.xpos[body]-data.site_xpos[site])
        self.assertTrue(np.allclose(final.xpos[body],final.site_xpos[site]+final.site_xmat[site].reshape(3,3)@relative,atol=1e-10))
        from task_generator.kinematics import _rotation_error
        goal=value['selected']['candidate']['pose']
        self.assertLessEqual(float(np.linalg.norm(final.xpos[body]-np.asarray(goal['position_m']))),value['parameters']['position_tolerance_m'])
        _,angle=_rotation_error(final.xmat[body].reshape(3,3),np.asarray(goal['rotation']))
        self.assertLessEqual(angle,value['parameters']['rotation_tolerance_rad'])
