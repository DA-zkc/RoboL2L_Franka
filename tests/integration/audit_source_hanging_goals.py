"""Actual source hanging load diagnostics and optional checker witnesses.

Requires coordinator authorization to open a native scene. A missing actual
positive remains UNKNOWN; through-only or center-distance states never pass.
Fixed support is an explicit variant, not original full ToolHang execution.
"""
import argparse
import copy
import hashlib
import importlib
import json
import math
from pathlib import Path
from types import SimpleNamespace


def main():
    parser=argparse.ArgumentParser()
    for name in ('template-config','template-catalog','source-assets','preassembled-poses','toolhang-source-dir','output'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--max-control-steps',type=int,default=40);a=parser.parse_args()
    import numpy as np
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    from runtime_plugins.tg_generated_env.source_factories import validate_toolhang_poses,source_frame_checker
    from runtime_plugins.tg_generated_env.apertures import native_aperture_candidate
    from tests.integration.hanging_source_geometry import source_bore_halfplanes,native_hanging_metrics
    from task_generator.compiler import build
    from task_proposer.contracts import require
    from robosuite.utils.transform_utils import quat2mat,mat2euler
    require(not a.output.exists(),'source hanging checker output exists')
    require(a.max_control_steps>0,'positive finite native witness search steps required')
    records=json.loads(a.source_assets.read_text())['assets'];poses=validate_toolhang_poses(json.loads(a.preassembled_poses.read_text()))
    selected={name:copy.deepcopy(records['manifest:robosuite/ToolHang/'+name]) for name in ('tool','frame','stand')}
    for name,asset in selected.items():
        require(asset['native_kind']==('object' if name=='tool' else 'fixture'),'source support must be explicit fixed-root variant')
        if name!='tool':require(any(row['kind']=='fixed_source_root_base' for row in asset['adapter_modifications']),'fixed support source adaptation not recorded')
        asset.update(status='candidate_only',pending_calibration_reason='Artificial source-ready fixed support hanging checker; real load/through/stability required, no Oracle/calibration qualification.')
    proof_ref=selected['frame']['preassembled_evidence'];proof_path=Path(proof_ref['path'])
    require(hashlib.sha256(proof_path.read_bytes()).hexdigest()==proof_ref['sha256'],'source preassembled proof hash changed')
    proof=json.loads(proof_path.read_text());require(proof.get('source_checker_result') is True,'original spatial source checker has not accepted support poses')
    require(proof['source_poses_sha256']==hashlib.sha256(a.preassembled_poses.read_bytes()).hexdigest(),'source poses do not match accepted proof')
    config=json.loads(a.template_config.read_text());catalog=json.loads(a.template_catalog.read_text())
    refs=sorted({ref for asset in selected.values() for ref in asset['source_refs']});bore=selected['tool']['measured_source_bore'];shaft=selected['frame']['measured_source_shaft']
    p=copy.deepcopy(bore);p.pop('source',None);p['aperture_shape']='source_polygon';p['aperture_halfplanes']=source_bore_halfplanes(bore,selected['tool']['measured_source_geoms'])
    p['wall_geoms']=[name.format(entity='tool') for name in bore['wall_geoms']]
    p['hanging_contact_semantics']='observed_parallel_inner_face_v1'
    p.update(shaft_geom=shaft['shaft_geom'].format(entity='frame'),shaft_axis=shaft['shaft_axis'],min_axis_alignment=.98,min_through_m=.002,clearance_margin_m=0.,geometry_tolerance_m=1e-8,max_pair_penetration_m=.001,require_released=True,stable_duration_s=.2,max_linear_speed_m_s=.01,max_angular_speed_rad_s=.02,min_load_fraction=.9,allowed_support_geoms=[shaft['shaft_geom'].format(entity='frame')],preassembled_evidence=[proof_ref],source_refs=refs,geometry_refs=['sha256:'+selected['tool']['procedural_xml']['sha256']],calibration_status='pending',scope='manual_checker_fixture_constants_not_enabled_calibration')
    task=config['definition'];task.update(task_id='manual_source_hanging_checker',family='F08',instruction='Hang the source tool on the already assembled and explicitly fixed source support.',gap_id='checker-fixture:F08')
    task['learning_intent'].update(question='Manual native source hanging checker acceptance, not an LLM proposal.',condition_delta='Original source wrench/frame/stand geometry, source-checker-accepted ready fixed support; no assembly action.',observable_evidence='Actual two-face crossing, matched hook contact, gravity load fraction, release and time stability; failed search remains unknown.')
    task['references']=[dict(structure_id='checker:source-ready-hanging',source_refs=refs,changes=['Explicit fixed-root already assembled support extraction for F08; not the full assembly+hanging source ToolHang task.'],role_bindings=[dict(role=name,entities=[name]) for name in selected])]
    task['entities']=[dict(id=name,asset_ref=asset['asset_ref'],role='target',affordance_refs=['source:'+name]) for name,asset in selected.items()]
    task['scene']['relations']=[dict(kind='on',subject=name,target='workspace.table') for name in ('tool','stand')]
    task['scene']['layout_intent']='Source stand/frame retain actual source-checker-accepted preassembled poses under explicit fixed roots; tool starts separately on the tabletop.'
    task['initialization']['allowed_vary']=[]
    task['goal'].update(mode='simultaneous_terminal',conditions=[dict(id='hung',predicate='hung',subject='tool',target='frame',profile_ref='goal:source-hanging')],order_edges=[],process_constraints=[],checker_profile='checker:source-hanging-fixture')
    initial=[]
    for name,pose in poses.items():
        w,x,y,z=pose['quaternion_wxyz'];rpy=mat2euler(quat2mat(np.asarray([x,y,z,w]))).tolist()
        initial.append(dict(entity=name,position_m=pose['position_m'],rpy_rad=rpy,position_distribution='uniform_disk_xy',position_radius_m=0.,rotation_distribution='uniform_yaw',rotation_radius_rad=0.,joints=[]))
    config.update(asset_bindings=[dict(entity=name,asset_ref=asset['asset_ref'],manifest_id='checker:source:'+name) for name,asset in selected.items()],checker_profile=task['goal']['checker_profile'],initialization_parameters=initial,parameter_sources=[dict(json_pointer='/initialization_parameters',source_ref=task['initialization']['profile_ref'],kind='hard_profile',explanation='Actual source spatial-checker-accepted poses for an explicit ready fixed support variant; not an LLM proposal or source-dynamics proof.')])
    catalog['assets']={'checker:source:'+name:asset for name,asset in selected.items()};catalog['structures']={'checker:source-ready-hanging':dict(family='F08',roles=list(selected),predicates=['hung'],source_refs=refs,max_conditions=1)}
    catalog['profiles'].update({'goal:source-hanging':p,'checker:source-hanging-fixture':dict(source_refs=refs,calibration_status='pending')});catalog['asset_roots']=[str(a.source_assets.resolve().parent)]
    a.output.mkdir(parents=True);(a.output/'config.json').write_text(json.dumps(config,indent=2)+'\n');(a.output/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n')
    build(config,a.output/'build',catalog,mode='calibration');register_native_problem()
    wrapper_type=importlib.import_module(native_benchmark().__name__.rsplit('.',1)[0]+'.envs').OffScreenRenderEnv
    wrapper=wrapper_type(bddl_file_name=str(a.output/'build/task.bddl'),camera_heights=64,camera_widths=64)
    try:
        wrapper.seed(1001);wrapper.reset();env=wrapper.env;model=env.sim.model._model;data=env.sim.data._data;require(not env._check_success(),'hanging true at reset')
        source_view=SimpleNamespace(sim=env.sim,obj_geom_id={'stand_base':int(model.geom('stand_base').id),**{'stand_wall_'+str(i):int(model.geom('stand_wall'+str(i)).id) for i in range(4)}},obj_site_id={name:int(model.site(name).id) for name in ('stand_mount_site','frame_mount_site','frame_intersection_site','frame_hang_site','frame_tip_site')})
        require(bool(source_frame_checker(a.toolhang_source_dir/'source-tool_hang.py')(source_view)),'source spatial checker does not accept ACTUAL generated fixed support state')
        obj=env.get_object('tool');joint=obj.joints[0];pole=int(model.geom(p['shaft_geom']).id)
        rotation=quat2mat(np.asarray([0.,math.sqrt(.5),0.,math.sqrt(.5)]));basis=rotation@np.asarray(p['aperture_rotation']);up=np.asarray([0.,0.,1.]);up_bore=basis[:,:2].T@up
        pole_rotation=np.asarray(data.geom_xmat[pole]).reshape(3,3);relative=basis.T@pole_rotation;radial=[i for i in range(3) if i!=p['shaft_axis']];pole_size=np.asarray(model.geom_size[pole])
        gaps=[]
        for nx,ny,offset in p['aperture_halfplanes']:
            normal=np.asarray([nx,ny]);den=float(np.dot(normal,up_bore))
            if den>0:
                extent=sum(abs(float(np.dot(normal,relative[:2,k])))*float(pole_size[k]) for k in radial);gaps.append((offset-extent)/den)
        require(gaps and min(gaps)>0,'source shaft does not fit true source hole')
        clearance=min(gaps);pole_center=np.asarray(data.geom_xpos[pole]).copy();center_local=np.asarray(p['aperture_center_m'])
        def pose(hole_center):return (np.asarray(hole_center)-rotation@center_local).tolist()+[math.sqrt(.5),0.,math.sqrt(.5),0.]
        base=pose(pole_center-up*clearance);action=np.zeros(env.action_dim).tolist();attempts=[];positive=None
        for lift in (0.,.00005,-.00005,.0001,-.0001):
            wrapper.seed(1001);wrapper.reset();qpos=base.copy();qpos[2]+=lift;env.sim.data.set_joint_qpos(joint,qpos);env.sim.data.set_joint_qvel(joint,np.zeros(6));env.sim.forward();env.observe_generated_goal();trace=[native_hanging_metrics(env,'tool','frame',p)]
            controls=[]
            for _ in range(a.max_control_steps):
                wrapper.step(np.asarray(action));controls.append(action);result=env.observe_generated_goal();trace.append(native_hanging_metrics(env,'tool','frame',p))
                if result['success']:positive=dict(family='F08',name='positive_actual_source_hanging_load_hold',bundle=str((a.output/'build').resolve()),seed=1001,joint_qpos={joint:qpos},joint_qvel={joint:[0.]*6},actions=controls.copy(),expected_success=True,expected_conditions=result['condition_values']);break
            attempts.append(dict(initial_hole_lift_m=lift,result=env.observe_generated_goal(),trace=trace))
            if positive:break
        unloaded=pose(pole_center);partial=pose(pole_center+pole_rotation[:,p['shaft_axis']]*(float(pole_size[p['shaft_axis']])+p['aperture_half_thickness_m']))
        parallel=unloaded.copy();parallel[3:]=[1.,0.,0.,0.]
        # The outer bottom wall can carry weight while the shaft is OUTSIDE
        # the real hole. Derive its external face from actual source boxes.
        source_geoms=selected['tool']['measured_source_geoms'];outside_rotation=quat2mat(np.asarray([0.,-math.sqrt(.5),0.,math.sqrt(.5)]))
        outer_bottom=min(float((outside_rotation@(np.asarray(g['position_m'])-center_local))[2])-float(np.sum(abs(outside_rotation[2]@np.asarray(g['rotation']))*np.asarray(g['size']))) for g in source_geoms.values())
        pole_top=float(pole_center[2]+np.sum(abs(pole_rotation[2])*pole_size))
        outside_center=pole_center.copy();outside_center[2]=pole_top-outer_bottom
        outside=(outside_center-outside_rotation@center_local).tolist()+[math.sqrt(.5),0.,-math.sqrt(.5),0.]
        deep=base.copy();deep[2]-=.003
        negatives=[];negative_metrics=[]
        for name,qpos in [('bad_through_but_no_hook_load',unloaded),('bad_shaft_not_crossing_two_faces',partial),('bad_axis_parallel_to_aperture_plane',parallel),('bad_outer_wall_support_not_through',outside),('bad_overlap_exceeds_existing_pair_cap',deep)]:
            wrapper.seed(1001);wrapper.reset();env.sim.data.set_joint_qpos(joint,qpos);env.sim.data.set_joint_qvel(joint,np.zeros(6));env.sim.forward();result=env.observe_generated_goal();negative_actions=[]
            if name=='bad_outer_wall_support_not_through':
                for _ in range(4):wrapper.step(np.asarray(action));negative_actions.append(action)
                result=env.observe_generated_goal()
            metrics=native_hanging_metrics(env,'tool','frame',p)
            require(not native_aperture_candidate(env,'tool','frame',p,'F08') and not result['success'],'source hanging adverse raw candidate passed '+name)
            if name=='bad_through_but_no_hook_load':require(metrics['through'] and not metrics['hook_contacts'] and metrics['load_fraction']==0.,'unloaded witness does not distinguish true crossing from actual load support')
            if name=='bad_outer_wall_support_not_through':require(metrics['load_fraction']>=p['min_load_fraction'] and metrics['pair_penetration_m']<=p['max_pair_penetration_m'] and not metrics['external_contact_geoms'] and not metrics['through'] and not metrics['observed_inner_face_through'],'outside wall control is not clean actual load support outside true hole')
            if name=='bad_overlap_exceeds_existing_pair_cap':require(metrics['pair_penetration_m']>p['max_pair_penetration_m'],'deep witness not beyond retained pair cap')
            negatives.append(dict(family='F08',name=name,bundle=str((a.output/'build').resolve()),seed=1001,joint_qpos={joint:qpos},joint_qvel={joint:[0.]*6},actions=negative_actions,expected_success=False,expected_conditions=result['condition_values']));negative_metrics.append(dict(name=name,metrics=metrics))
        report=dict(status='native_source_hanging_checker_cases_pass' if positive else 'unknown_no_actual_source_hanging_load_witness',scope='manual_ready_fixed_source_support_checker_only_not_reachability',source_spatial_checker_in_actual_generated_state=True,attempts=attempts,adverse_cases=negative_metrics,qualified=False,production_enabled=False)
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');(a.output/'negative-cases.json').write_text(json.dumps(negatives)+'\n')
        if positive:(a.output/'cases.json').write_text(json.dumps([positive]+negatives)+'\n')
        print(json.dumps(dict(status=report['status'],attempts=len(attempts),positive=positive is not None,adverse_cases=len(negatives),qualified=False,production_enabled=False)))
        require(positive is not None,'no actual load-bearing stable source witness; keep UNKNOWN and inspect native diagnostics')
    finally:wrapper.close()


if __name__=='__main__':main()
