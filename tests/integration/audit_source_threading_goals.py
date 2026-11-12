"""Manual source Needle/RingTripod native checker fixtures; no qualification.

This helper opens a native scene and requires a resource-coordinator window.
It measures true two-face crossing, not center distance or an outer AABB hole.
"""
import argparse
import copy
import importlib
import json
import math
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    for name in ('template-config','template-catalog','source-assets','output'):parser.add_argument('--'+name,type=Path,required=True)
    a=parser.parse_args()
    import numpy as np
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    from runtime_plugins.tg_generated_env.apertures import native_aperture_candidate
    from task_generator.compiler import build
    from task_proposer.contracts import require
    require(not a.output.exists(),'source Threading checker output exists')
    source=json.loads(a.source_assets.read_text())['assets'];config=json.loads(a.template_config.read_text());catalog=json.loads(a.template_catalog.read_text())
    selected={name:copy.deepcopy(source['manifest:mimicgen/Threading/'+name]) for name in ('needle','ring')}
    for asset in selected.values():asset.update(status='candidate_only',pending_calibration_reason='Artificial original-source rigid threading checker witness only, not Oracle/calibration qualification.')
    refs=sorted({ref for asset in selected.values() for ref in asset['source_refs']})
    p=copy.deepcopy(selected['ring']['measured_source_bore']);p.pop('source',None)
    p['wall_geoms']=[name.format(entity='ring') for name in p['wall_geoms']]
    shaft=selected['needle']['measured_source_shaft'];p.update(shaft_geom=shaft['shaft_geom'].format(entity='needle'),shaft_axis=shaft['shaft_axis'],min_axis_alignment=.98,min_through_m=.002,clearance_margin_m=.001,geometry_tolerance_m=1e-8,max_pair_penetration_m=.001,require_released=False,source_refs=refs,geometry_refs=['sha256:'+selected['ring']['procedural_xml']['sha256']],calibration_status='pending',scope='manual_checker_fixture_constants_not_enabled_calibration')
    task=config['definition'];task.update(task_id='manual_source_threading_checker',family='F07',instruction='Manual native source rigid needle threading through its actual ring aperture.',gap_id='checker-fixture:F07')
    task['learning_intent'].update(question='Manual original-source rigid-threading checker acceptance, not an LLM proposal.',condition_delta='Original Needle/RingTripod geometry and two-face crossing relation.',observable_evidence='Actual positive and adverse native two-face/axis/radial cases only.')
    task['references']=[dict(structure_id='checker:source-threading',source_refs=refs,changes=['Artificial source-object checker fixture, not complete source environment or manipulation reachability.'],role_bindings=[dict(role=name,entities=[name]) for name in selected])]
    task['entities']=[dict(id=name,asset_ref=asset['asset_ref'],role='target',affordance_refs=['source:'+name]) for name,asset in selected.items()]
    task['scene']['relations']=[dict(kind='on',subject=name,target='workspace.table') for name in selected]
    task['scene']['layout_intent']='Original rigid source needle and ready ring tripod in a deterministic tabletop checker fixture; physical qualification remains pending.'
    task['initialization']['allowed_vary']=[]
    task['goal'].update(mode='simultaneous_terminal',conditions=[dict(id='threaded',predicate='threaded',subject='needle',target='ring',profile_ref='goal:source-threading')],order_edges=[],process_constraints=[],checker_profile='checker:source-threading-fixture')
    ring_height=.9-float(selected['ring']['measured_source_geometry']['bounds']['lower_m'][2])+.001
    config.update(asset_bindings=[dict(entity=name,asset_ref=asset['asset_ref'],manifest_id='checker:source:'+name) for name,asset in selected.items()],checker_profile=task['goal']['checker_profile'],initialization_parameters=[dict(entity=name,position_m=position,rpy_rad=[0.,0.,0.],position_distribution='uniform_disk_xy',position_radius_m=0.,rotation_distribution='uniform_yaw',rotation_radius_rad=0.,joints=[]) for name,position in [('needle',[-.15,-.15,.95]),('ring',[.15,0.,ring_height])]],parameter_sources=[dict(json_pointer='/initialization_parameters',source_ref=task['initialization']['profile_ref'],kind='hard_profile',explanation='Artificial deterministic checker poses; ring height references original measured collision bounds, not aperture proof.')])
    catalog['assets']={'checker:source:'+name:asset for name,asset in selected.items()};catalog['structures']={'checker:source-threading':dict(family='F07',roles=list(selected),predicates=['threaded'],source_refs=refs,max_conditions=1)}
    catalog['profiles'].update({'goal:source-threading':p,'checker:source-threading-fixture':dict(source_refs=refs,calibration_status='pending')});catalog['asset_roots']=[str(a.source_assets.resolve().parent)]
    a.output.mkdir(parents=True);(a.output/'config.json').write_text(json.dumps(config,indent=2)+'\n');(a.output/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n')
    build(config,a.output/'build',catalog,mode='calibration');register_native_problem()
    wrapper_type=importlib.import_module(native_benchmark().__name__.rsplit('.',1)[0]+'.envs').OffScreenRenderEnv
    wrapper=wrapper_type(bddl_file_name=str(a.output/'build/task.bddl'),camera_heights=64,camera_widths=64)
    try:
        wrapper.seed(1001);wrapper.reset();env=wrapper.env;model=env.sim.model._model;data=env.sim.data._data;require(not env._check_success(),'threading goal true at reset')
        obj=env.get_object('needle');joint=obj.joints[0];ring=int(model.body(env.get_object('ring').root_body).id)
        frame=np.asarray(data.xmat[ring]).reshape(3,3)@np.asarray(p['aperture_rotation']);center=np.asarray(data.xpos[ring])+np.asarray(data.xmat[ring]).reshape(3,3)@np.asarray(p['aperture_center_m'])
        positive=np.asarray(env.sim.data.get_joint_qpos(joint)).copy();positive[3:]=[math.sqrt(.5),0.,0.,-math.sqrt(.5)]
        env.sim.data.set_joint_qpos(joint,positive);env.sim.forward();shaft_id=int(model.geom(p['shaft_geom']).id)
        positive[:3]+=center-np.asarray(data.geom_xpos[shaft_id]);positive=positive.tolist()
        partial=positive.copy();partial[:3]=(np.asarray(partial[:3])+frame[:,2]*(float(model.geom_size[shaft_id,p['shaft_axis']])-.002)).tolist()
        radial=positive.copy();radial[:3]=(np.asarray(radial[:3])+frame[:,0]*(float(p['aperture_half_extents_m'][0])+.005)).tolist()
        tilted=positive.copy();tilted[3:]=[1.,0.,0.,0.]
        cases=[];observations=[]
        for label,qpos,expected in [('positive_true_two_face_crossing',positive,True),('bad_partial_one_face_only',partial,False),('bad_radial_outside_empty_aperture',radial,False),('bad_shaft_axis_misaligned',tilted,False)]:
            wrapper.seed(1001);wrapper.reset();env.sim.data.set_joint_qpos(joint,qpos);env.sim.data.set_joint_qvel(joint,np.zeros(6));env.sim.forward();result=env.observe_generated_goal()
            raw=native_aperture_candidate(env,'needle','ring',p,'F07');require(raw is expected and result['success'] is expected,'source Threading case mismatch '+label+': '+str(result))
            cases.append(dict(family='F07',name=label,bundle=str((a.output/'build').resolve()),seed=1001,joint_qpos={joint:qpos},joint_qvel={joint:[0.]*6},expected_success=expected,expected_conditions=result['condition_values']))
            observations.append(dict(name=label,result=result,candidate=raw))
        report=dict(status='native_source_threading_checker_cases_pass',scope='manual_source_pair_checker_witness_only_not_reachability',cases=observations,qualified=False,production_enabled=False)
        (a.output/'cases.json').write_text(json.dumps(cases)+'\n');(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
    finally:wrapper.close()


if __name__=='__main__':main()
