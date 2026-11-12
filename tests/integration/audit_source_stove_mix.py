"""Manual native checker acceptance for the complete source stove/moka graph.

No LLM proposal, dynamics/Oracle reachability, or qualified task is claimed.
Original BDDL role objects, cook_region and both simultaneous cores are checked.
"""
import argparse
import copy
import hashlib
import importlib
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    for name in ('source-bddl','template-config','template-catalog','candidate-assets','output'):
        p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    import numpy as np
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem,native_physical_geoms
    from runtime_plugins.tg_generated_env.parts import source_part_bindings
    from tests.integration.inspect_native_candidates import native_source_sites
    from task_generator.compiler import build
    from task_generator.geometry import body_collision_bounds
    from task_proposer.contracts import require
    from robosuite.utils.transform_utils import mat2euler
    require(not a.output.exists(),'Mix checker evidence directory exists')
    package=native_benchmark().__name__.rsplit('.',1)[0]
    parsed=importlib.import_module(package+'.envs.bddl_utils').robosuite_parse_problem(str(a.source_bddl))
    expected={('turnon','yellow_stove_1'),('on','yellow_moka_pot_1','yellow_stove_1_cook_region')}
    require({tuple(row) for row in parsed['goal_state']}==expected,'not the exact original two-core stove/moka source task')
    require(parsed['objects']=={'chefmate_8_frypan':['chefmate_8_frypan_1'],'yellow_moka_pot':['yellow_moka_pot_1']},'source background/object roles changed')
    require(parsed['fixtures']=={'kitchen_table':['kitchen_table'],'yellow_stove':['yellow_stove_1']},'source stove fixture roles changed')
    wrapper_type=importlib.import_module(package+'.envs').OffScreenRenderEnv
    inspected=json.loads(a.candidate_assets.read_text())['assets'];config=json.loads(a.template_config.read_text());catalog=json.loads(a.template_catalog.read_text())
    source_ref='https://github.com/Zxy-MLlab/LIBERO-PRO/blob/47aaa8038930bcdc84ab9ea2867e2ffc8039ab4a/libero/libero/bddl_files/libero_10_object/'+a.source_bddl.name
    roles=[('stove','yellow_stove_1','yellow_stove'),('vessel','yellow_moka_pot_1','yellow_moka_pot'),('background_frypan','chefmate_8_frypan_1','chefmate_8_frypan')]
    source=wrapper_type(bddl_file_name=str(a.source_bddl),camera_heights=64,camera_widths=64)
    assets={};initial=[];entities=[];bindings=[]
    try:
        source.seed(1001);source.reset();env=source.env;model=env.sim.model._model;data=env.sim.data._data
        for role,name,category in roles:
            obj=env.get_object(name);asset=copy.deepcopy(inspected['manifest:native/'+category]);bid=int(model.body(obj.root_body).id)
            asset['native_binding']=dict(body=obj.root_body.replace(name,'{entity}',1),joints=[n.replace(name,'{entity}',1) for n in obj.joints],sites=[n.replace(name,'{entity}',1) for n in native_source_sites(obj)],geoms=[model.geom(g).name.replace(name,'{entity}',1) for g in native_physical_geoms(model,bid)])
            asset['native_parts']=source_part_bindings(asset['native_binding']);asset.update(status='candidate_only',pending_calibration_reason='Manual source whole-goal checker witness only; no physics/Oracle qualification.',physical_geom_binding_source='actual_original_whole_source_scene_MjModel_collision_masks')
            joints=[]
            if role=='stove':
                require(len(obj.joints)==1,'source stove mechanism ambiguity')
                jid=int(model.joint(obj.joints[0]).id)
                scalar=dict(joint_ref=asset['native_binding']['joints'][0],joint_type='hinge',axis=model.jnt_axis[jid].tolist(),limits=model.jnt_range[jid].tolist(),mechanism='rotary_knob',source_refs=[source_ref],geometry_refs=['sha256:'+hashlib.sha256(Path(asset['source_xml']).read_bytes()).hexdigest()+'#body=button'])
                asset['scalar_joints']=[scalar];state_profile=dict(scalar,joint_ref=obj.joints[0],target_interval=list(obj.object_properties['articulation']['default_turnon_ranges']),state_label='on',require_released=False,calibration_status='pending')
                joints=[dict(joint_ref=obj.joints[0],distribution='constant',range_rad_or_m=[0.,0.])]
            manifest_id='manual-source:'+category;assets[manifest_id]=asset
            bindings.append(dict(entity=name,asset_ref=asset['asset_ref'],manifest_id=manifest_id));entities.append(dict(id=name,asset_ref=asset['asset_ref'],role='target',affordance_refs=['source:'+role]))
            initial.append(dict(entity=name,position_m=data.xpos[bid].tolist(),rpy_rad=mat2euler(np.asarray(data.xmat[bid]).reshape(3,3)).tolist(),position_distribution='uniform_disk_xy',position_radius_m=0.,rotation_distribution='uniform_yaw',rotation_radius_rad=0.,joints=joints))
    finally:source.close()
    task=config['definition'];task.update(task_id='manual_source_stove_moka_mix',family='Mix',instruction='Turn on the stove and put the moka pot on its source cooking region.',gap_id='checker-fixture:Mix')
    task['learning_intent'].update(question='Manual native complete source-goal checker acceptance, not an LLM proposal.',condition_delta='Original source operation graph and background objects preserved in generated tabletop checker fixture.',observable_evidence='Named native positive and adverse state witnesses only.')
    task['entities']=entities;task['references']=[dict(structure_id='source:stove-moka-whole',source_refs=[source_ref],changes=['Generated tabletop fixture for manual checker acceptance; source whole goal/roles/cook_region preserved.'],role_bindings=[dict(role=role,entities=[name]) for role,name,_ in roles])]
    task['scene']['relations']=[dict(kind='on',subject=name,target='workspace.table') for _,name,_ in roles];task['initialization']['allowed_vary']=[]
    task['goal'].update(mode='simultaneous_terminal',conditions=[dict(id='stove_on',predicate='joint_in_state',subject='yellow_stove_1',target=None,profile_ref='goal:source-stove-on'),dict(id='pot_placed',predicate='on_released',subject='yellow_moka_pot_1',target='yellow_stove_1.cook_region',profile_ref='goal:source-pot-on')],order_edges=[],process_constraints=[],checker_profile='checker:source-mix-fixture')
    config.update(asset_bindings=bindings,initialization_parameters=initial,checker_profile=task['goal']['checker_profile'])
    config['parameter_sources']=[dict(json_pointer='/initialization_parameters',source_ref=task['initialization']['profile_ref'],kind='hard_profile',explanation='Deterministic poses from actual original source scene reset, for artificial checker acceptance only.')]
    catalog['assets']=assets;catalog['asset_roots']=[str(Path(next(iter(assets.values()))['source_xml']).parents[1])]
    catalog['profiles'].update({'goal:source-stove-on':state_profile,'goal:source-pot-on':dict(source_refs=[source_ref],calibration_status='pending'),'checker:source-mix-fixture':dict(source_refs=[source_ref],calibration_status='pending')})
    catalog['structures']={'source:stove-moka-whole':dict(family='Mix',roles=[role for role,_,_ in roles],predicates=['joint_in_state','on_released'],source_refs=[source_ref],max_conditions=2,operation_graph=dict(nodes=[dict(id='turnon',family='F11a',roles=['stove']),dict(id='place',family='F02',roles=['vessel','stove'])],edges=[]),native_goal_nodes=[dict(id='turnon',predicate='joint_in_state',subject_role='stove'),dict(id='place',predicate='on_released',subject_role='vessel',target_role='stove',target_part='cook_region')],goal_mode='simultaneous_terminal',goal_order_edges=[])}
    a.output.mkdir(parents=True);(a.output/'config.json').write_text(json.dumps(config,indent=2)+'\n');(a.output/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n')
    (a.output/'source-structure.json').write_text(json.dumps(dict(source_bddl_sha256=hashlib.sha256(a.source_bddl.read_bytes()).hexdigest(),source_ref=source_ref,parsed_source=parsed,qualified=False,production_enabled=False),indent=2)+'\n')
    build(config,a.output/'build',catalog,mode='calibration');register_native_problem()
    wrapper=wrapper_type(bddl_file_name=str(a.output/'build/task.bddl'),camera_heights=64,camera_widths=64)
    cases=[];observations=[]
    try:
        wrapper.seed(1001);wrapper.reset();env=wrapper.env;require(not env._check_success(),'Mix already true at reset')
        model=env.sim.model._model;data=env.sim.data._data;pot='yellow_moka_pot_1';stove='yellow_stove_1'
        pot_joint=env.get_object(pot).joints[0];knob=state_profile['joint_ref'];pot_body=int(model.body(env.get_object(pot).root_body).id)
        bounds=body_collision_bounds(model,data,pot_body);bottom_offset=float(bounds['lower_m'][2]-data.xpos[pot_body,2])
        support=int(model.geom(stove+'_collision_burner').id);top=float(data.geom_xpos[support,2]+model.geom_size[support,2]);site=int(model.site(stove+'_cook_region').id)
        q=np.asarray(env.sim.data.get_joint_qpos(pot_joint)).copy();q[:2]=data.site_xpos[site,:2];q[2]=top-bottom_offset
        positive=None
        for delta in (0.,-1e-7,-1e-6,-1e-5,-1e-4):
            candidate=q.copy();candidate[2]+=delta
            env.sim.data.set_joint_qpos(pot_joint,candidate);env.sim.data.set_joint_qpos(knob,sum(state_profile['target_interval'])/2);env.sim.forward();result=env.observe_generated_goal()
            if result['success']:positive=candidate.tolist();break
        require(positive is not None,'source On+release positive native contact witness not found')
        away=positive.copy();away[0]+=float(model.site_size[site,0])*3
        for name,joints,expected in [('positive_both_source_cores',{pot_joint:positive,knob:1.3},True),('bad_stove_off',{pot_joint:positive,knob:0.},False),('bad_pot_outside_source_region',{pot_joint:away,knob:1.3},False),('bad_stove_beyond_source_limit',{pot_joint:positive,knob:state_profile['limits'][1]+.1},False)]:
            wrapper.seed(1001);wrapper.reset()
            for joint,value in joints.items():env.sim.data.set_joint_qpos(joint,value)
            env.sim.forward();result=env.observe_generated_goal();require(result['success'] is expected,'native Mix case mismatch '+name)
            before=env._tg_bridge.tracker.frame
            require(all(env._check_success() is expected for _ in range(20)) and before==env._tg_bridge.tracker.frame,'Mix query changed goal history')
            cases.append(dict(family='Mix',name=name,bundle=str((a.output/'build').resolve()),seed=1001,joint_qpos=joints,expected_success=expected,expected_conditions=result['condition_values']))
            observations.append(dict(name=name,result=result))
        (a.output/'cases.json').write_text(json.dumps(cases)+'\n')
        report=dict(status='native_source_mix_checker_cases_pass',scope='whole_source_goal_graph_checker_only_not_manipulation_reachability',source_ref=source_ref,cases=observations,qualified=False,production_enabled=False)
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
    finally:wrapper.close()


if __name__=='__main__':main()
