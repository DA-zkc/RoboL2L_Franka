"""Actual source square-nut/peg checker witnesses, candidate fixture only."""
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
    from task_generator.geometry import body_collision_bounds
    from task_proposer.contracts import require
    require(not a.output.exists(),'nut checker output exists')
    source=json.loads(a.source_assets.read_text())['assets'];config=json.loads(a.template_config.read_text());catalog=json.loads(a.template_catalog.read_text())
    selected={'nut':copy.deepcopy(source['manifest:robosuite/NutAssembly/square']),'peg':copy.deepcopy(source['manifest:robosuite/NutAssembly/peg1'])}
    for asset in selected.values():asset.update(status='candidate_only',pending_calibration_reason='Artificial source nut/peg checker witness only, no Oracle or qualification.')
    refs=selected['nut']['source_refs'];bore=selected['nut']['measured_source_bore']
    profile={k:v for k,v in bore.items() if k not in ('source','wall_measurements')}
    profile['wall_geoms']=[name.format(entity='nut') for name in profile['wall_geoms']]
    profile.update(shaft_geom='peg_g0',shaft_axis=2,min_axis_alignment=.98,min_through_m=.002,clearance_margin_m=.001,geometry_tolerance_m=1e-8,max_pair_penetration_m=.001,require_released=True,seat_support_geom='table_collision',seat_tolerance_m=.002,seat_support_margin_m=0.,seat_min_up_dot=.99,stable_duration_s=.2,max_linear_speed_m_s=.01,max_angular_speed_rad_s=.02,source_refs=refs,geometry_refs=['sha256:'+selected['nut']['procedural_xml']['sha256']],calibration_status='pending',scope='manual_checker_fixture_constants_not_enabled_calibration')
    task=config['definition'];task.update(task_id='manual_source_square_nut_checker',family='F06',instruction='Manual native source square-nut and original peg insertion checker fixture.',gap_id='checker-fixture:F06')
    task['learning_intent'].update(question='Manual native source insertion checker acceptance, not LLM proposal.',condition_delta='Extract original square-nut and peg1 pair, preserving native bore/shaft dimensions and source physics.',observable_evidence='Actual positive and adverse native geometry/time witnesses only.')
    task['references']=[dict(structure_id='checker:source-square-nut',source_refs=refs,changes=['Artificial checker fixture isolates original source square-nut/peg1 pair; not a complete dual-nut benchmark run.'],role_bindings=[dict(role=name,entities=[name]) for name in selected])]
    task['entities']=[dict(id=name,asset_ref=asset['asset_ref'],role='target',affordance_refs=['source:'+name]) for name,asset in selected.items()]
    task['scene']['relations']=[dict(kind='on',subject=name,target='workspace.table') for name in selected];task['initialization']['allowed_vary']=[]
    task['goal'].update(mode='simultaneous_terminal',conditions=[dict(id='inserted',predicate='inserted',subject='nut',target='peg',profile_ref='goal:source-square-nut')],order_edges=[],process_constraints=[],checker_profile='checker:source-nut-fixture')
    config.update(asset_bindings=[dict(entity=name,asset_ref=asset['asset_ref'],manifest_id='checker:source:'+name) for name,asset in selected.items()],checker_profile=task['goal']['checker_profile'],initialization_parameters=[dict(entity=name,position_m=position,rpy_rad=[0.,0.,0.],position_distribution='uniform_disk_xy',position_radius_m=0.,rotation_distribution='uniform_yaw',rotation_radius_rad=0.,joints=[]) for name,position in [('nut',[-.1,0.,.92]),('peg',[.15,0.,.95])]],parameter_sources=[dict(json_pointer='/initialization_parameters',source_ref=task['initialization']['profile_ref'],kind='hard_profile',explanation='Deterministic artificial checker poses; source shaft/bore geometry retained, not a model proposal.')])
    catalog['assets']={'checker:source:'+name:asset for name,asset in selected.items()};catalog['structures']={'checker:source-square-nut':dict(family='F06',roles=list(selected),predicates=['inserted'],source_refs=refs,max_conditions=1)}
    catalog['profiles'].update({'goal:source-square-nut':profile,'checker:source-nut-fixture':dict(source_refs=refs,calibration_status='pending')});catalog['asset_roots']=[str(a.source_assets.resolve().parent)]
    a.output.mkdir(parents=True);(a.output/'config.json').write_text(json.dumps(config,indent=2)+'\n');(a.output/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n')
    build(config,a.output/'build',catalog,mode='calibration');register_native_problem()
    wrapper_type=importlib.import_module(native_benchmark().__name__.rsplit('.',1)[0]+'.envs').OffScreenRenderEnv
    wrapper=wrapper_type(bddl_file_name=str(a.output/'build/task.bddl'),camera_heights=64,camera_widths=64)
    try:
        wrapper.seed(1001);wrapper.reset();env=wrapper.env;model=env.sim.model._model;data=env.sim.data._data;require(not env._check_success(),'nut goal true at reset')
        obj=env.get_object('nut');joint=obj.joints[0];bid=int(model.body(obj.root_body).id);bounds=body_collision_bounds(model,data,bid)
        lower_offset=float(bounds['lower_m'][2]-data.xpos[bid,2]);table=int(model.geom('table_collision').id);top=float(data.geom_xpos[table,2]+model.geom_size[table,2]);peg=int(model.geom('peg_g0').id)
        positive=[float(data.geom_xpos[peg,0]),float(data.geom_xpos[peg,1]),top-lower_offset-1e-6,1.,0.,0.,0.]
        above=positive.copy();above[2]=float(data.geom_xpos[peg,2]+model.geom_size[peg,2])+.03
        radial=positive.copy();radial[0]+=.08
        tilted=positive.copy();tilted[3:]=[math.sqrt(.5),0.,math.sqrt(.5),0.]
        unseated=positive.copy();unseated[2]+=.04
        controls=[np.zeros(env.action_dim).tolist() for _ in range(16)]
        specs=[('positive_seated_source_nut',positive,controls,True),('bad_above_shaft_tip',above,[],False),('bad_radial_misalignment',radial,[],False),('bad_axis_misalignment',tilted,[],False),('bad_unseated_but_through',unseated,[],False)]
        cases=[];observations=[]
        for label,qpos,actions,expected in specs:
            wrapper.seed(1001);wrapper.reset();env.sim.data.set_joint_qpos(joint,qpos);env.sim.data.set_joint_qvel(joint,np.zeros(6));env.sim.forward();env.observe_generated_goal()
            if not expected:require(not native_aperture_candidate(env,'nut','peg',profile,'F06'),'bad aperture candidate passed before stability '+label)
            for action in actions:wrapper.step(np.asarray(action))
            result=env.observe_generated_goal();require(result['success'] is expected,'source nut case mismatch '+label+': '+str(result))
            cases.append(dict(family='F06',name=label,bundle=str((a.output/'build').resolve()),seed=1001,joint_qpos={joint:qpos},joint_qvel={joint:[0.]*6},actions=actions,expected_success=expected,expected_conditions=result['condition_values']))
            observations.append(dict(name=label,result=result,native_time=float(env.sim.data._data.time),candidate=env._tg_leaf_candidates['inserted']))
        report=dict(status='native_source_nut_checker_cases_pass',scope='manual_source_pair_checker_witness_only',cases=observations,qualified=False,production_enabled=False)
        (a.output/'cases.json').write_text(json.dumps(cases)+'\n');(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
    finally:wrapper.close()


if __name__=='__main__':main()
