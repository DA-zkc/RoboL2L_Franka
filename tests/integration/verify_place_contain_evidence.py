"""CPU-only independent rejudgment of actual source-pinned family artifacts.

No MjModel/environment is constructed. This validates necessary experimental
facts, never enables profiles or issues qualification/calibration receipts.
"""
import argparse,collections,hashlib,importlib,json,math,sys
from pathlib import Path


def main():
 p=argparse.ArgumentParser();p.add_argument('--report',type=Path,required=True);p.add_argument('--report-sha256',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 from task_proposer.artifacts import read_ref,file_ref,publish
 from task_proposer.contracts import require
 from task_proposer.identity import canonical
 from task_generator.physics import judge_native
 from task_generator.importers.native_check import FIELDS
 from task_generator.native_worker import verify_runtime
 report_ref=dict(path=str(a.report.resolve()),sha256=a.report_sha256);report=read_ref(report_ref);base=a.report.parent;source_lock=read_ref(report['source_lock']);runtime=verify_runtime(report['execution']['runtime_lock'],source_lock['repo_root'])
 require(report['execution']['runtime_lock']==source_lock['runtime_lock'] and runtime['gpu']==runtime['egl_device_id']=='4','experiment GPU/runtime source identity changed')
 require(report['execution']['helper']==source_lock['helper'] and report['execution']['placement']==source_lock['placement'] and report['execution']['contract']==source_lock['contract'],'experiment source closure changed')
 require(Path(sys.prefix).resolve()==Path(runtime['python']).parent.parent.resolve(),'actual native interpreter prefix required for source audit')
 for ref in [*report['execution']['origins'].values(),source_lock['helper'],source_lock['placement'],source_lock['contract']]:read_ref(ref,json_value=False)
 require(file_ref(importlib.import_module('task_generator.physics').__file__)==report['execution']['origins']['task_generator.physics'],'independent physical judge differs from actual measured source')
 fields=read_ref(file_ref(base/'live-model-fields.json'));require(set(fields)==set(FIELDS),'actual41-field model inventory missing')
 comparison=read_ref(report['model_comparison']);require(comparison['status']=='pass' and len(comparison['checks'])==41 and {r['field'] for r in comparison['checks']}==set(FIELDS) and all(r['pass'] for r in comparison['checks']),'actual native fidelity proof incomplete')
 require(all(report['fresh_reopen'].values()) and report['error'] is None,'actual fresh model/reset/reopen failed')
 controls=read_ref(report['checker_controls']);require(len(controls)==3 and {r['name'] for r in controls}=={'released_on_or_inside_target','outside_target','above_without_contact'},'actual checker coverage changed')
 for row in controls:require(row['observed']['goal']['success']==row['expected_success'] and row['pure'] and len(row['queries'])==20 and all(v==row['expected_success'] for v in row['queries']),'native checker/negative/query-purity observation failed')
 witness=read_ref(report['oracle']);require(witness['protocol_version']=='loaded_grasp_hold_after_lift_v2' and witness['model_fields_sha256']==hashlib.sha256(canonical(fields).encode()).hexdigest(),'wrong protocol or actual model identity')
 profile=read_ref(witness['profile']);summary=read_ref(witness['native_physics_substeps']);read_ref(summary['native_step_source'],json_value=False);require(summary['original_step_count_agrees'] and summary['original_physics_timestep_s']>0,'original native step coverage mismatch')
 ref=summary['raw_states'];raw=read_ref(ref,json_value=False);del raw;count=0;phases=collections.Counter();previous=None;bad=collections.Counter()
 with Path(ref['path']).open() as stream:
  for line in stream:
   row=json.loads(line);count+=1;require(row['index']==count,'missing/duplicated native substep index');require(math.isclose(row['time']-row['before_time'],summary['original_physics_timestep_s'],rel_tol=1e-8,abs_tol=1e-12),'source physics timestep changed')
   if previous is not None:require(math.isclose(row['before_time'],previous,rel_tol=0,abs_tol=1e-10),'native step chronology gap')
   previous=row['time'];require(len(row['qpos'])==len(row['before_qpos'])==fields['nq'] and len(row['qvel'])==fields['nv'] and all(type(v) in (int,float) and math.isfinite(v) for v in row['qpos']+row['before_qpos']+row['qvel']),'actual native substep state dimensions/nonfinite')
   checks=judge_native(row['physics'],profile);require(checks==row['physical_checks'],'stored substep judgment differs from independent actual judge');bad.update(c['check_id'] for c in checks if c['status']!='pass');phases[row['phase']]+=1
 require(count==summary['original_native_steps'] and not bad and not summary['failed_check_counts'],'some actual native substep physical checks failed');read_ref(ref,json_value=False)
 rows=witness['rows'];require(len(rows)==681 and rows[0]['phase']=='initial_reset','complete control protocol coverage required')
 for row in rows:require(judge_native(row['physics'],profile)==row['physical_checks'] and all(c['status']=='pass' for c in row['physical_checks']),'controller-state physics rejudge failed')
 held=[r for r in rows if r['phase']=='grasp_hold'];placed=[r for r in rows if r['phase']=='placed_hold'];require(len(held)==len(placed)==20 and all(r['grasped'] and r['bilateral_pad_force'] for r in held),'actual loaded bilateral hold missing')
 require(all(r['goal']['success'] and not r['grasped'] and not r['gripper_contact'] and r['target_support_load_ratio']>=.5 for r in placed),'actual placed/released load support failed')
 require(witness['loaded_grasp_hold_duration_s']+1e-8>=1 and witness['placed_hold_duration_s']+1e-8>=1 and all(v['status']=='pass' for v in witness['hold_stability'].values()),'independent loaded/placed hold duration or stability failed')
 paths=read_ref(witness['finite_paths']);require(len(paths['keyposes'])==5 and all(r['result']['status']=='pass' for r in paths['keyposes']) and len(paths['approach'])==160 and all(r['result']['status']=='pass' for r in paths['approach']),'actual finite pose/continuous approach gate failed')
 require(paths['recorded_full_scene_low_prefix']['status']=='pass' and paths['attached_carry']['status']=='pass' and all(r['result']['status']=='pass' for r in paths['attached_carry']['segments']),'low prefix or attached segment failed')
 low=read_ref(summary['low_prefix_states']);require(low and all(r['phase'] in ('close','lift') for r in low),'actual low-prefix native observations absent')
 result=dict(schema_version='place_contain_independent_experiment_audit_v1',status='pass',family=report['family'],source_report=report_ref,source_lock=report['source_lock'],control_states=len(rows),native_physics_substeps=count,substeps_by_phase=dict(phases),physical_failures=dict(bad),checker_positive=1,checker_negative=2,pure_checker_queries=60,loaded_hold_duration_s=witness['loaded_grasp_hold_duration_s'],placed_hold_duration_s=witness['placed_hold_duration_s'],loaded_pad_force_states=len(held),placed_released_load_states=len(placed),target_load_ratio_range=[min(r['target_support_load_ratio'] for r in placed),max(r['target_support_load_ratio'] for r in placed)],hold_stability=witness['hold_stability'],keyposes=5,approach_segments=160,recorded_low_prefix_segments=len(paths['recorded_full_scene_low_prefix']['segments']),actual_low_substep_rows=len(low),attached_segments=len(paths['attached_carry']['segments']),attachment_start_time=paths['attachment_start_time'],helper=file_ref(__file__),python=file_ref(sys.executable),source_judge=file_ref(importlib.import_module('task_generator.physics').__file__),qualified=False,profile_enabled=False,training_started=False,scope='independent_raw_source_physics_time_refs_and_necessary_experiment_facts_not_formal_calibration_or_task_qualification')
 publish(a.output,canonical(result).encode());print(canonical(result))


if __name__=='__main__':main()
