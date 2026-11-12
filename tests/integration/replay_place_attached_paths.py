"""One CPU native model; replay an alternative piecewise attached candidate.

Uses existing actual dynamic trace; does not rerun successful manipulation,
change old status/evidence, or splice any recorded non-arm coordinates.
"""
import argparse,gc,hashlib,importlib,importlib.util,json,os,sys
from pathlib import Path


def main():
 p=argparse.ArgumentParser();p.add_argument('--helper-sha256',required=True);p.add_argument('--source-report',type=Path,required=True);p.add_argument('--source-report-sha256',required=True);p.add_argument('--placement',type=Path,required=True);p.add_argument('--placement-sha256',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 from task_proposer.artifacts import read_ref,file_ref,publish
 from task_proposer.contracts import require
 from task_proposer.identity import canonical
 from task_generator.importers.native_check import FIELDS
 from task_generator.native_worker import verify_runtime
 from task_generator.kinematics import check_attached_sweep
 import mujoco,numpy as np
 from robosuite.models.grippers.panda_gripper import PandaGripper
 require(file_ref(__file__)['sha256']==a.helper_sha256,'replay helper differs from caller-pinned source')
 source_ref=dict(path=str(a.source_report.resolve()),sha256=a.source_report_sha256);source=read_ref(source_ref);lock=verify_runtime(source['execution']['runtime_lock'],Path(source['source_lock']['path']).parents[2])
 require(Path(sys.prefix).resolve()==Path(lock['python']).parent.parent.resolve() and file_ref(sys.executable)==file_ref(lock['python']),'replay must use exact native interpreter')
 require(os.environ.get('CUDA_VISIBLE_DEVICES')==lock['gpu'] and os.environ.get('MUJOCO_EGL_DEVICE_ID')==lock['egl_device_id'],'replay GPU identity differs from new explicit runtime lock')
 raw=read_ref(dict(path=str(a.placement.resolve()),sha256=a.placement_sha256),json_value=False);spec=importlib.util.spec_from_file_location('locked_placement_replay',a.placement);placement=importlib.util.module_from_spec(spec);spec.loader.exec_module(placement)
 witness=read_ref(source['oracle']);old_paths=read_ref(witness['finite_paths']);base=a.source_report.parent;config=read_ref(file_ref(base/'config.json'));build=read_ref(file_ref(base/'final-build-manifest.json'))
 require(witness['schema_version']=='private_place_contain_dynamic_v1' and witness['source_config']==file_ref(base/'config.json') and source['family']==witness['family']==config['definition']['family'],'actual family/config source changed')
 require(witness['physics_pass'] and witness['placed_released_load_observed'] and witness['grasp_bilateral_observed'] and all(r['result']['status']=='pass' for r in old_paths['keyposes']) and all(r['result']['status']=='pass' for r in old_paths['approach']),'new attached path cannot replace absent actual dynamic/physics/keypose/approach proof')
 require(not a.output.exists(),'new immutable replay result required')
 model=mujoco.MjModel.from_xml_path(str(base/'bundle/native-model/model.xml'))
 try:
  fields={f:(getattr(model,f).tolist() if hasattr(getattr(model,f),'tolist') else getattr(model,f)) for f in FIELDS};require(hashlib.sha256(canonical(fields).encode()).hexdigest()==witness['model_fields_sha256'],'replayed native41 model differs from actually measured scene')
  rows=witness['rows'];phase=lambda name:[r for r in rows if r['phase']==name];held=phase('grasp_hold');require(len(held)==20 and all(r['grasped'] and r['bilateral_pad_force'] for r in held),'actual measured bilateral hold absent')
  gripper=PandaGripper(idn=0);groups=[[int(model.geom(n).id) for n in gripper.important_geoms[key]] for key in ('left_fingerpad','right_fingerpad')];site=int(model.site(gripper.important_sites['grip_site']).id);arm=[int(model.joint('robot0_joint'+str(i)).id) for i in range(1,8)];qids=[int(model.jnt_qposadr[j]) for j in arm];obj=next(b for b in build['binding_map'] if b['entity']=='object');object_joint=int(model.joint(obj['joints'][0]).id);object_geoms=[int(model.geom(n).id) for n in obj['geoms']]
  data=mujoco.MjData(model);data.qpos[:]=held[-1]['qpos'];mujoco.mj_forward(model,data);parameters=old_paths['parameters'];segments=[];planned=phase('lift')+phase('carry')+phase('lower');require(len(planned)==280,'complete source carry phases required')
  for row in planned:
   target=placement.arm_only_target(data.qpos.tolist(),row['qpos'],qids);result=check_attached_sweep(model,data,site,arm,target,object_joint_id=object_joint,pad_geom_groups=groups,object_geom_ids=object_geoms,gripper_root_body_id=int(model.body(gripper.root_body).id),parameters=parameters)
   segments.append(dict(phase=row['phase'],source_time=row['time'],result=result))
   if result['status']!='pass':break
   data.qpos[:]=result['qpos'];mujoco.mj_forward(model,data)
  passed=len(segments)==len(planned) and all(s['result']['status']=='pass' for s in segments)
  result=dict(schema_version='private_place_contain_attached_replay_v1',status='pass' if passed else 'unknown',segments=segments,planned_segments=len(planned),source_report=source_ref,source_witness=source['oracle'],source_finite_paths=witness['finite_paths'],actual_model_fields_sha256=witness['model_fields_sha256'],parameters=parameters,helper=file_ref(__file__),placement=dict(path=str(a.placement.resolve()),sha256=a.placement_sha256),execution=dict(runtime_lock=source['execution']['runtime_lock'],python=file_ref(sys.executable),python_prefix=str(Path(sys.prefix).resolve()),origins={n:file_ref(importlib.import_module(n).__file__) for n in ('task_generator.kinematics','task_generator.physics','mujoco','numpy')}),qualified=False,scope='existing_actual_dynamic_witness_plus_new_continuous_280_segment_rigid_attachment_candidate_not_production_qualification')
 finally:data=model=gripper=None;gc.collect()
 publish(a.output,canonical(result).encode());print(canonical(dict(output=file_ref(a.output),status=result['status'],segments=len(segments),qualified=False)))


if __name__=='__main__':main()
