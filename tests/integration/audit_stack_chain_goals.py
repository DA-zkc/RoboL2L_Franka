"""Artificial source-Stack-asset grounded support-chain checker witnesses.

The three-body variant clones original cubeB; it is not a claim to execute the
complete source StackThree environment, an Oracle, or a qualified task.
"""
import argparse
import copy
import importlib
import json
from pathlib import Path


def main():
    parser=argparse.ArgumentParser()
    for name in ('template-config','template-catalog','source-assets','output'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--levels',type=int,choices=(2,3),required=True);a=parser.parse_args()
    import numpy as np
    from runtime_plugins.tg_generated_env import native_benchmark
    from runtime_plugins.tg_generated_env.native_domain import register_native_problem
    from runtime_plugins.tg_generated_env.stack_push import stack_support_order,native_stack_valid,native_box_support
    from task_generator.compiler import build
    from task_generator.config import resolve_bindings
    from task_proposer.contracts import require
    require(not a.output.exists(),'stack checker output exists')
    config=json.loads(a.template_config.read_text());catalog=json.loads(a.template_catalog.read_text())
    source=json.loads(a.source_assets.read_text())['assets'];names=['a','b','c'][:a.levels]
    assets={};bindings=[];conditions=[];profiles={};initial=[]
    source_refs=sorted({ref for asset in source.values() for ref in asset['source_refs']})
    for index,name in enumerate(names):
        key='manifest:robosuite/Stack/'+('cubeA' if name=='a' else 'cubeB');asset=copy.deepcopy(source[key])
        asset.update(status='candidate_only',pending_calibration_reason='Artificial native support-chain checker witness only; original source Stack assets, not qualified or Oracle feasible.')
        manifest='checker:source-stack:'+name;assets[manifest]=asset;bindings.append(dict(entity=name,asset_ref=asset['asset_ref'],manifest_id=manifest))
        initial.append(dict(entity=name,position_m=[-.1+index*.12,.12,.94],rpy_rad=[0.,0.,0.],position_distribution='uniform_disk_xy',position_radius_m=0.,rotation_distribution='uniform_yaw',rotation_radius_rad=0.,joints=[]))
        if index<a.levels-1:
            ref='goal:stack-link:'+name;cid='stack_'+name
            conditions.append(dict(id=cid,predicate='stack_stable',subject=name,target=names[index+1],profile_ref=ref))
            profiles[ref]=dict(support_geom=names[index+1]+'_g0',base_support_geom=names[index+2]+'_g0' if index+2<a.levels else 'table_collision',support_criterion='center_of_mass_contact_v1',support_tolerance_m=.002,support_margin_m=0.,min_support_up_dot=.99,max_linear_speed_m_s=.01,max_angular_speed_rad_s=.02,stable_duration_s=.2,max_penetration_m=.001,source_refs=source_refs,calibration_status='pending',scope='manual_checker_fixture_constants_not_enabled_calibration')
    task=config['definition'];task.update(task_id='manual_source_stack_'+str(a.levels),family='F04',instruction='Manual native grounded source-object stack checker fixture.',gap_id='checker-fixture:F04')
    task['learning_intent'].update(question='Manual native grounded support-chain checker acceptance, not LLM proposal.',condition_delta='Original source Stack cubeA/cubeB; optional duplicated cubeB for artificial three-body support chain.',observable_evidence='Actual positive and adverse native geometry/time witnesses only.')
    task['references']=[dict(structure_id='checker:source-stack-chain',source_refs=source_refs,changes=['Manual checker fixture, source asset physics preserved; three-body variant is not a complete source StackThree execution.'],role_bindings=[dict(role=name,entities=[name]) for name in names])]
    task['entities']=[dict(id=name,asset_ref=assets[bindings[index]['manifest_id']]['asset_ref'],role='target',affordance_refs=['source:stackable']) for index,name in enumerate(names)]
    task['scene']['relations']=[dict(kind='on',subject=name,target='workspace.table') for name in names];task['initialization']['allowed_vary']=[]
    task['goal'].update(mode='simultaneous_terminal',conditions=conditions,order_edges=[],process_constraints=[],checker_profile='checker:stack-fixture')
    config.update(asset_bindings=bindings,initialization_parameters=initial,checker_profile=task['goal']['checker_profile'],parameter_sources=[dict(json_pointer='/initialization_parameters',source_ref=task['initialization']['profile_ref'],kind='hard_profile',explanation='Deterministic artificial native checker initial poses, no proposal or physical reachability claim.')])
    catalog['assets']=assets;catalog['structures']={'checker:source-stack-chain':dict(family='F04',roles=names,predicates=['stack_stable'],source_refs=source_refs,max_conditions=a.levels-1)}
    catalog['profiles'].update(profiles);catalog['profiles'][config['checker_profile']]=dict(source_refs=source_refs,calibration_status='pending')
    catalog['asset_roots']=[str(a.source_assets.resolve().parent)]
    # Native construction must not even start for cyclic source support graphs.
    cyclic=copy.deepcopy(config);cycle_profile='goal:cyclic';bad_catalog=copy.deepcopy(catalog)
    cyclic['definition']['goal']['conditions'].append(dict(id='cycle',predicate='stack_stable',subject=names[-1],target=names[0],profile_ref=cycle_profile))
    bad_catalog['profiles'][cycle_profile]=dict(next(iter(profiles.values())),support_geom=names[0]+'_g0',base_support_geom=names[1]+'_g0');bad_catalog['structures']['checker:source-stack-chain']['max_conditions']=a.levels
    try:resolve_bindings(cyclic,bad_catalog,mode='calibration')
    except ValueError as error:cycle_rejection=str(error);require('cycle' in cycle_rejection,'cycle rejected for unrelated reason')
    else:raise AssertionError('cyclic floating support graph accepted')
    a.output.mkdir(parents=True);(a.output/'config.json').write_text(json.dumps(config,indent=2)+'\n');(a.output/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n')
    build(config,a.output/'build',catalog,mode='calibration');register_native_problem()
    wrapper_type=importlib.import_module(native_benchmark().__name__.rsplit('.',1)[0]+'.envs').OffScreenRenderEnv
    wrapper=wrapper_type(bddl_file_name=str(a.output/'build/task.bddl'),camera_heights=64,camera_widths=64)
    try:
        wrapper.seed(1001);wrapper.reset();env=wrapper.env;model=env.sim.model._model;data=env.sim.data._data
        require(not env._check_success(),'stack already complete at reset')
        table=int(model.geom('table_collision').id);height=float(data.geom_xpos[table,2]+model.geom_size[table,2]);poses={}
        for name in reversed(names):
            geom=int(model.geom(name+'_g0').id);half=float(model.geom_size[geom,2]);position=[.12,.12,height+half-1e-6]
            poses[env.get_object(name).joints[0]]=position+[1.,0.,0.,0.];height=position[2]+half
        actions=[np.zeros(env.action_dim).tolist() for _ in range(16)]
        floating=copy.deepcopy(poses)
        for value in floating.values():value[2]+=.3
        broken=copy.deepcopy(poses);broken[env.get_object(names[-1]).joints[0]][0]+=.2
        separated=copy.deepcopy(poses);separated[env.get_object('a').joints[0]][2]+=.08
        com_out=copy.deepcopy(poses);com_out[env.get_object('a').joints[0]][0]+=float(model.geom_size[int(model.geom('b_g0').id),0])+.001
        specs=[('positive_grounded_stack',poses,actions,True),('bad_floating_touching_cluster',floating,[],False),('bad_broken_bottom_link',broken,[],False),('bad_missing_upper_contact',separated,[],False),('bad_com_outside_support_face',com_out,[],False),('bad_unstable_rotating_subject',poses,[],False)]
        cases=[];observations=[]
        for label,joints,controls,expected in specs:
            wrapper.seed(1001);wrapper.reset()
            model=env.sim.model._model;data=env.sim.data._data
            for joint,value in joints.items():env.sim.data.set_joint_qpos(joint,value);env.sim.data.set_joint_qvel(joint,np.zeros(6))
            velocities={joint:[0.]*6 for joint in joints}
            if label=='bad_unstable_rotating_subject':
                top_joint=env.get_object('a').joints[0];velocities[top_joint]=[0.,0.,0.,.2,0.,0.];env.sim.data.set_joint_qvel(top_joint,velocities[top_joint])
            env.sim.forward();env.observe_generated_goal()
            # Floating clusters must fail actual grounded candidates, not merely
            # fail because a stability timer has not yet elapsed.
            if label=='bad_floating_touching_cluster':
                local=[native_stack_valid(env,c['subject'],c['target'],profiles[c['profile_ref']]) for c in conditions]
                require(not any(env._tg_leaf_candidates.values()),'floating cluster became grounded candidate')
                if a.levels==3:require(local[0] and not local[-1],'floating witness did not exercise touching upper dynamic support')
            for action in controls:wrapper.step(np.asarray(action))
            result=env.observe_generated_goal();require(result['success'] is expected,'native stack witness mismatch '+label+': '+str(result))
            support_samples={c['id']:native_box_support(model,data,int(model.body(env.get_object(c['subject']).root_body).id),int(model.geom(profiles[c['profile_ref']]['support_geom']).id),profiles[c['profile_ref']]) for c in conditions}
            if label=='bad_com_outside_support_face':require(support_samples[conditions[0]['id']]['contact'] and not support_samples[conditions[0]['id']]['com_inside'],'COM adverse witness not in actual contact beyond support face')
            cases.append(dict(family='F04',name=label,bundle=str((a.output/'build').resolve()),seed=1001,joint_qpos=joints,joint_qvel=velocities,actions=controls,expected_success=expected,expected_conditions=result['condition_values']))
            observations.append(dict(name=label,result=result,candidates=dict(env._tg_leaf_candidates),native_time=float(data.time),support_samples=support_samples))
        report=dict(status='native_grounded_stack_checker_cases_pass',levels=a.levels,source_complete_StackThree_run=False,scope='manual_source_asset_checker_witness_only',cases=observations,cycle_rejection=cycle_rejection,support_order=stack_support_order(conditions,profiles),qualified=False,production_enabled=False)
        (a.output/'cases.json').write_text(json.dumps(cases)+'\n');(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
    finally:wrapper.close()


if __name__=='__main__':main()
