"""Create checker-only states from a real recorded native Lift witness."""
import argparse,json,os
from pathlib import Path

def main():
 p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,required=True);p.add_argument('--witness',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 import mujoco
 import numpy as np
 witness=json.loads(a.witness.read_text());manifest=json.loads((a.bundle/'build-manifest.json').read_text());model=mujoco.MjModel.from_xml_path(str(a.bundle/'native-model/model.xml'))
 binding=witness['binding']
 from task_proposer.contracts import require as check
 def require(value):check(value,'checker witness identity mismatch')
 from task_proposer.artifacts import file_ref
 from task_generator.qualification import verify_tree
 verify_tree(binding,Path('/'))
 require(binding['schema_version']=='private_lift_binding_v4' and binding['build_manifest']==file_ref(a.bundle/'build-manifest.json') and binding['config']==manifest['config'])
 require(witness['status']=='pass' and witness['initial_goal_false'])
 by_phase=lambda phase:[row for row in witness['rows'] if row['phase']==phase][-1]['qpos']
 good=np.array(by_phase('grasp_hold'));low=np.array(by_phase('close'));released=good.copy();far=good.copy()
 for name in ('gripper0_finger_joint1','gripper0_finger_joint2'):
  jid=int(mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_JOINT,name));adr=int(model.jnt_qposadr[jid]);released[adr]=max(model.jnt_range[jid],key=abs)
 obj=manifest['binding_map'][0]['joints'][0];jid=int(mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_JOINT,obj));far[int(model.jnt_qposadr[jid])]+=.2
 def joints(q):
  out={}
  for j in range(model.njnt):
   name=model.joint(j).name;adr=int(model.jnt_qposadr[j]);size=7 if model.jnt_type[j]==0 else 4 if model.jnt_type[j]==1 else 1
   out[name]=q[adr:adr+size].tolist() if size>1 else float(q[adr])
  return out
 rows=[dict(family='F01',name=name,seed=witness['seed'],bundle=str(a.bundle.resolve()),joint_qpos=joints(q),expected_success=success,source_witness=file_ref(a.witness),case_builder=file_ref(Path(__file__)),build_manifest=file_ref(a.bundle/'build-manifest.json'),qualified=False) for name,q,success in [('held_and_clear',good,True),('grasped_below_clearance',low,False),('lifted_open_gripper',released,False),('lifted_away_from_gripper',far,False)]]
 a.output.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
 with os.fdopen(os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as out:json.dump(rows,out,allow_nan=False)
 print(json.dumps(dict(checker_states=len(rows),qualified=False)))

if __name__=='__main__':main()
