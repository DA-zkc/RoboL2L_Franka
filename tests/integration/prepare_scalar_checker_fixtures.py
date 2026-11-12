"""Manual source-backed checker acceptance fixtures, never LLM proposals.

All outputs remain candidate/calibration-only and cannot establish reachability.
Run this preparation before opening any native scene.
"""
import argparse
import copy
import hashlib
import importlib
import json
import math
from pathlib import Path


def main():
    p=argparse.ArgumentParser()
    for name in ('template-config','template-catalog','candidate-assets','lever-record','mechanism-records','parent-scene-xml','output'):
        p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    from runtime_plugins.tg_generated_env import native_benchmark
    from task_generator.compiler import build
    from task_generator.config import resolve_bindings
    from task_proposer.contracts import require
    from tests.integration.inspect_native_candidates import native_source_sites
    from runtime_plugins.tg_generated_env.parts import source_part_bindings
    from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
    import xml.etree.ElementTree as ET
    import mujoco
    require(not a.output.exists(),'checker fixture output already exists')
    template=json.loads(a.template_config.read_text());base_catalog=json.loads(a.template_catalog.read_text())
    inspected=json.loads(a.candidate_assets.read_text())['assets'];mechanisms=json.loads(a.mechanism_records.read_text())['records']
    get_object_fn=importlib.import_module(native_benchmark().__name__.rsplit('.',1)[0]+'.envs.objects').get_object_fn
    fixtures={}
    for family,category,kind,target,initial in (
        ('F09','wooden_cabinet','prismatic_drawer',[-.16,math.nextafter(-.14,-.16)],0.),
        ('F10','microwave','hinged_door',[-2.094,math.nextafter(-1.3,-2.094)],0.),
        ('F11a','yellow_stove','rotary_knob',[.5,2.1],0.),
        ('F11b',None,'pivot_lever',[0.,.3],-.3)):
        config=copy.deepcopy(template);catalog=copy.deepcopy(base_catalog)
        task=config['definition'];task.update(task_id='checker_fixture_'+family.lower(),family=family,instruction='Checker acceptance fixture for '+kind+'; no manipulation or qualification claim.')
        task['learning_intent'].update(question='Manual native checker acceptance, not a model proposal.',condition_delta='Source-backed scalar state installation only.',observable_evidence='One positive and three adverse native named-qpos cases.')
        task['gap_id']='checker-fixture:'+family
        if category:
            asset=copy.deepcopy(inspected['manifest:native/'+category]);obj=get_object_fn(category)(name='native_probe',joints=None)
            asset['native_binding']['sites']=[s.replace('native_probe','{entity}') for s in native_source_sites(obj)]
            asset['native_parts']=source_part_bindings(asset['native_binding'])
            parent=ET.parse(a.parent_scene_xml).getroot();root=ET.Element('mujoco')
            require(parent.find('compiler').get('angle')=='radian','actual source parent radians compiler required')
            root.append(copy.deepcopy(parent.find('compiler')))
            defaults=copy.deepcopy(parent.find('default'))
            source_defaults=obj.root.find('default')
            if defaults is None and source_defaults is not None:defaults=copy.deepcopy(source_defaults)
            elif defaults is not None and source_defaults is not None:
                for child in source_defaults:defaults.append(copy.deepcopy(child))
            if defaults is not None:root.append(defaults)
            # Use the same SDK merge method as native ManipulationTask. Some
            # actual factories repeat material/texture names in their assets.
            from types import SimpleNamespace
            from robosuite.models.base import MujocoXML
            MujocoXML.merge_assets(SimpleNamespace(asset=ET.SubElement(root,'asset')),obj)
            ET.SubElement(root,'worldbody').append(copy.deepcopy(obj.get_obj()))
            model=mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'))
            physical=native_physical_geoms(model,int(model.body(obj.root_body).id))
            asset['native_binding']['geoms']=[model.geom(g).name.replace('native_probe','{entity}') for g in physical]
            asset['collision_geometry']=bool(physical)
            asset['physical_geom_binding_source']='actual_source_MjModel_collision_masks_independent_of_visual_group'
            if family in ('F09','F10'):
                reference=mechanisms[category]
                require(hashlib.sha256(Path(asset['source_xml']).read_bytes()).hexdigest()==reference['source_xml_sha256'],'actual source fixture differs from locked mechanism geometry')
                scalar=copy.deepcopy(reference['scalar_joints'])
            else:
                joint=asset['source_joint_xml'][0]
                scalar=[dict(joint_ref=joint['name'].replace('native_probe','{entity}'),joint_type=joint['type'],axis=list(map(float,joint['axis'].split())),limits=list(map(float,joint['range'].split())),mechanism=kind,source_refs=asset['source_refs'],geometry_refs=['sha256:'+hashlib.sha256(Path(asset['source_xml']).read_bytes()).hexdigest()+'#body=button'])]
            source_target=obj.object_properties['articulation']['default_turnon_ranges' if family=='F11a' else 'default_open_ranges']
            require(all(source_target[0]<=v<=source_target[1] for v in target),'checker target not inside source state range')
            asset['scalar_joints']=scalar
            asset_root=Path(asset['source_xml']).parents[1]
        else:
            asset=json.loads(a.lever_record.read_text());scalar=asset['scalar_joints'];asset_root=a.lever_record.parent
        asset.update(status='candidate_only',pending_calibration_reason='Manual scalar checker acceptance only; no family physics/Oracle/calibration qualification.')
        refs=asset['source_refs'];profile=copy.deepcopy(scalar[0]);profile.update(joint_ref=scalar[0]['joint_ref'].format(entity='device'),target_interval=target,state_label='on' if family in ('F11a','F11b') else 'open',require_released=False,calibration_status='pending')
        structure_id='checker-source:'+family;goal_ref='checker-goal:'+family
        task['references']=[dict(structure_id=structure_id,source_refs=refs,changes=['Manual checker acceptance fixture; source scalar geometry and limits retained.'],role_bindings=[dict(role='device',entities=['device'])])]
        task['entities']=[dict(id='device',asset_ref=asset['asset_ref'],role='target',affordance_refs=['source:'+kind])]
        task['scene']['relations']=[dict(kind='on',subject='device',target='workspace.table')]
        task['initialization']['allowed_vary']=[]
        task['goal'].update(mode='simultaneous_terminal',conditions=[dict(id='source_state',predicate='joint_in_state',subject='device',target=None,profile_ref=goal_ref)],order_edges=[],process_constraints=[])
        task['goal']['checker_profile']='checker:scalar-fixture-v1';config['checker_profile']=task['goal']['checker_profile']
        config['asset_bindings']=[dict(entity='device',asset_ref=asset['asset_ref'],manifest_id='checker-asset:'+family)]
        config['initialization_parameters']=[dict(entity='device',position_m=[.1,0.,.9],rpy_rad=[0.,0.,0.],position_distribution='uniform_disk_xy',position_radius_m=0.,rotation_distribution='uniform_yaw',rotation_radius_rad=0.,joints=[dict(joint_ref=j['joint_ref'].format(entity='device'),distribution='constant',range_rad_or_m=[initial,initial]) for j in scalar])]
        config['parameter_sources']=[dict(json_pointer='/initialization_parameters/0',source_ref=task['initialization']['profile_ref'],kind='hard_profile',explanation='Artificial checker witness fixture at deterministic pose; scalar initialization is inside exact source limits. Not LLM-owned proposal or qualified task.')]
        catalog['assets']={config['asset_bindings'][0]['manifest_id']:asset};catalog['structures']={structure_id:dict(family=family,roles=['device'],predicates=['joint_in_state'],source_refs=refs,max_conditions=1)}
        catalog['profiles'][goal_ref]=profile
        catalog['profiles'][config['checker_profile']]=dict(source_refs=refs,calibration_status='pending',scope='manual_native_scalar_checker_acceptance_only')
        catalog['asset_roots']=sorted(set(catalog.get('asset_roots',[])+[str(asset_root.resolve())]))
        resolve_bindings(config,catalog,mode='calibration')
        fixtures[family]=(config,catalog)
    a.output.mkdir(parents=True)
    for family,(config,catalog) in fixtures.items():
        directory=a.output/family;directory.mkdir()
        (directory/'config.json').write_text(json.dumps(config,indent=2)+'\n');(directory/'catalog.json').write_text(json.dumps(catalog,indent=2)+'\n')
        manifest=build(config,directory/'build',catalog,mode='calibration')
        require(json.loads((directory/'build/native-task.json').read_text())['calibration_only'],'manual fixture unexpectedly production-enabled')
    (a.output/'fixture-scope.json').write_text(json.dumps(dict(families=list(fixtures),source='manual_checker_acceptance_fixture',llm_proposal=False,qualified=False,production_enabled=False),indent=2)+'\n')
    print(json.dumps(dict(output=str(a.output),families=list(fixtures),qualified=False,production_enabled=False)))


if __name__=='__main__':main()
