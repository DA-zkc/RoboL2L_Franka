"""Offline replay of actual raw RGB-D and masks, without simulator access.
The candidate score rule is new; old unknown receipts remain unchanged.
"""
import sys
from pathlib import Path
import json
import numpy as np
from PIL import Image
sys.path.insert(0, '/home/solution/ASPIRE/src')
from cap_harness.contracts import CameraObservation, Pose, Segmentation
from cap_harness.geometry import mask_to_point_cloud
from lift_guard import lift_guard

ROOT=Path(__file__).resolve().parents[2]
OLD=ROOT/'runs/guard-v0.2.0-r1/workspace'
records=[]
for name in ['positive_51','positive_52','empty_51','empty_52']:
    receipt=json.loads((OLD/'receipts'/f'{name}.json').read_text())
    directory=OLD/'evidence'/name
    captures=[]; sources=[]; observation=None; observation_file=None
    for call in receipt['calls']:
        row=json.loads((directory/call['output']).read_text())
        value=row['content']['value']
        if call['tool']=='get_observation':
            observation=value; observation_file=call['output']
        elif call['tool']=='segment_text':
            chosen=[x for x in value['segmentations'] if x['score'] >= .5]
            if len(chosen)!=1:
                captures.append(None);continue
            seg=chosen[0]; cam=observation['cameras']['agentview']
            pose=cam['camera_pose']
            camera=CameraObservation(rgb=np.asarray(Image.open(directory/cam['rgb'])),
                depth_m=np.load(directory/cam['depth_m']['file']),intrinsics=cam['intrinsics'],
                camera_pose=Pose(pose['position'],pose['quaternion_wxyz'],pose['frame']),
                frame=cam['frame'],timestamp_s=cam['timestamp_s'])
            segmentation=Segmentation(mask=np.load(directory/seg['mask']['file']),label=seg['label'],
                score=seg['score'],camera_name=seg['camera_name'],frame=seg['frame'],box_xyxy=seg['box_xyxy'])
            cloud=mask_to_point_cloud(camera,segmentation,target_frame='robot_base')
            captures.append(dict(points=cloud.points,hand=observation['robot_state']['end_effector_poses']['primary']['position'],
                target=seg['label'],identity_ok=True,quality_ok=True,filtered=False,
                scene=row['context']['scene_epoch'],camera='agentview',frame='robot_base',
                camera_pose=pose['position']+pose['quaternion_wxyz'],timestamp=cam['timestamp_s']))
            sources.append({'observation':observation_file,'segmentation':call['output'],'rgb':cam['rgb'],
                            'depth':cam['depth_m'],'mask':seg['mask'],'score':seg['score']})
    outcome=lift_guard(captures[0],captures[1])
    records.append({'attempt_id':name,'original_assessment':receipt['result']['guard']['assessment'],
                    'replayed_guard':outcome,'sources':sources})
print(json.dumps({'scope':'offline replay of real positive and empty-grasp evidence; not a new physical trial',
                  'candidate_score_rule':.5,'records':records},indent=2))
