"""Build missing ToolHang source factories in our namespace on pinned SDK.

One CPU primitive compile. Exact original factory code + constructor expressions
are hash checked. Ready frame pose is derived from source assembly sites and is
accepted by the ORIGINAL pure spatial checker; no full incompatible env import,
SDK upgrade, source monkeypatch, Player trajectory or production claim.
"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--source-dir',type=Path,required=True);parser.add_argument('--source-root',type=Path,action='append',required=True);parser.add_argument('--parent-scene-xml',type=Path,required=True);parser.add_argument('--runtime-ref',required=True);parser.add_argument('--unit-source-ref',required=True);parser.add_argument('--output',type=Path,required=True);a=parser.parse_args()
    import numpy as np
    import mujoco
    from task_proposer.contracts import require
    from task_proposer.identity import canonical
    from runtime_plugins.tg_generated_env.source_factories import load_toolhang_factories,source_toolhang_arguments,source_frame_checker,EXPECTED
    from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset,register_procedural_asset
    from runtime_plugins.tg_generated_env.native_domain import verify_native_asset,native_physical_geoms
    require(not a.output.exists(),'pinned ToolHang output exists')
    classes=load_toolhang_factories(a.source_dir);arguments=source_toolhang_arguments(a.source_dir/'tool_hang.py');check=source_frame_checker(a.source_dir/'tool_hang.py')
    stand=classes['StandWithMount'](**arguments['stand_args']);frame=classes['HookFrame'](**arguments['frame_args']);tool=classes['RatchetingWrenchObject'](**arguments['real_tool_args'])
    parent=ET.parse(a.parent_scene_xml).getroot();compiler=parent.find('compiler');require(compiler is not None and compiler.get('angle')=='radian','actual source parent radians context required')
    root=ET.Element('mujoco');root.append(copy.deepcopy(compiler));default=parent.find('default')
    if default is not None:root.append(copy.deepcopy(default))
    asset=ET.SubElement(root,'asset');world=ET.SubElement(root,'worldbody');seen={}
    for obj in (stand,frame,tool):
        for element in obj.asset:
            key=(element.tag,element.get('name'));raw=ET.tostring(element)
            if key in seen:require(seen[key]==raw,'source asset namespace conflict');continue
            seen[key]=raw;asset.append(copy.deepcopy(element))
        world.append(copy.deepcopy(obj.get_obj()))
    model=mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'));data=mujoco.MjData(model);mujoco.mj_forward(model,data)
    site=lambda name:int(model.site(name).id);geom=lambda name:int(model.geom(name).id)
    site_names=['frame_hang_site','frame_mount_site','frame_intersection_site','stand_mount_site','frame_tip_site']
    proxy=SimpleNamespace(sim=SimpleNamespace(data=data),obj_site_id={name:site(name) for name in site_names},obj_geom_id=dict(stand_base=geom('stand_base'),**{'stand_wall_'+str(i):geom('stand_wall'+str(i)) for i in range(4)}),frame_args=arguments['frame_args'])
    # Align the actual frame mounting shaft to source stand shaft using native
    # site vectors. All translations are derived from source geometry.
    stand_vector=np.asarray(data.site_xpos[site('stand_mount_site')])-np.asarray(data.geom_xpos[geom('stand_base')]);stand_vector=stand_vector/np.linalg.norm(stand_vector)
    vector=np.asarray(data.site_xpos[site('frame_intersection_site')])-np.asarray(data.site_xpos[site('frame_mount_site')]);vector=vector/np.linalg.norm(vector)
    cross=np.cross(vector,stand_vector);dot=float(np.dot(vector,stand_vector));require(dot>-1+1e-10,'opposite shaft orientation needs a source-specific pose adapter')
    skew=np.asarray([[0,-cross[2],cross[1]],[cross[2],0,-cross[0]],[-cross[1],cross[0],0]])
    alignment=np.eye(3)+skew+skew@skew/(1+dot)
    fbid=int(model.body(frame.root_body).id);address=int(model.jnt_qposadr[int(model.joint(frame.joints[0]).id)]);q=np.zeros(4);mujoco.mju_mat2Quat(q,(alignment@np.asarray(data.xmat[fbid]).reshape(3,3)).reshape(-1));data.qpos[address+3:address+7]=q;mujoco.mj_forward(model,data)
    mount=np.asarray(data.site_xpos[site('stand_mount_site')]);tip=np.asarray(data.site_xpos[site('frame_tip_site')]);frame_mount=np.asarray(data.site_xpos[site('frame_mount_site')]);base=np.asarray(data.geom_xpos[geom('stand_base')]);translation=np.asarray([mount[0]-frame_mount[0],mount[1]-frame_mount[1],base[2]-tip[2]])
    data.qpos[address:address+3]+=translation;mujoco.mj_forward(model,data)
    require(bool(check(proxy)),'source-derived pose did not pass original frame-assembly checker')
    a.output.mkdir(parents=True);records={};source_refs=['https://github.com/ARISE-Initiative/robosuite/tree/5ce6643f3092639d08f7b0f90ed1c6a84f50552c/robosuite/models/objects',a.runtime_ref]
    tool_manifest=export_procedural_asset(tool,a.output/'tool',source_refs=source_refs,unit_source_ref=a.unit_source_ref,source_roots=a.source_root,native_model=model)
    # Build one rigid ready-support unit so seed XY/yaw variation cannot break
    # the source frame/stand relation. Only source root free joints are removed.
    support_body=ET.Element('body',name='ready_support_main');support_asset=ET.Element('asset');support_seen=set();sbid=int(model.body(stand.root_body).id);sr=np.asarray(data.xmat[sbid]).reshape(3,3);so=np.asarray(data.xpos[sbid]);physical=[];removed=[]
    for obj in (stand,frame):
        body=copy.deepcopy(obj.get_obj());bid=int(model.body(obj.root_body).id)
        for joint in list(body.findall('joint')):
            if joint.get('type')=='free':removed.append(joint.get('name'));body.remove(joint)
        body.set('pos',' '.join(map(str,sr.T@(np.asarray(data.xpos[bid])-so))));relative=sr.T@np.asarray(data.xmat[bid]).reshape(3,3);quat=np.zeros(4);mujoco.mju_mat2Quat(quat,relative.reshape(-1));body.set('quat',' '.join(map(str,quat)));support_body.append(body)
        physical.extend(model.geom(g).name for g in native_physical_geoms(model,bid))
        for element in obj.asset:
            key=(element.tag,element.get('name'))
            if key not in support_seen:support_seen.add(key);support_asset.append(copy.deepcopy(element))
    support_proxy=SimpleNamespace(name='ready_support',naming_prefix='ready_support_',asset=support_asset,get_obj=lambda:support_body)
    support_manifest=export_procedural_asset(support_proxy,a.output/'ready_support',source_refs=source_refs,unit_source_ref=a.unit_source_ref,source_roots=a.source_root)
    support_manifest['native_binding']['geoms']=['{entity}_'+name for name in physical]
    support_manifest['adapter_modifications']=[dict(kind='source_preassembled_fixed_support_unit',removed_source_root_free_joints=removed,source_checker='_check_frame_assembled',geometry_physics='Original component geometry/density/inertia/friction retained; fixed ready-fixture dynamics explicitly differ from free original assembly task.')]
    for label,manifest in [('tool',tool_manifest),('ready_support',support_manifest)]:
        path=Path(manifest['exported_xml']);digest=hashlib.sha256(path.read_bytes()).hexdigest();letters=''.join(chr(ord('a')+int(x,16)) for x in digest[:12]);category='tg_pinned_'+label+'_'+letters
        cls=register_procedural_asset(category,path,physical_geoms=manifest['native_binding']['geoms']);verify_native_asset(cls(name='native_probe'),manifest)
        records[label]=dict(manifest,asset_ref='asset:pinned-ToolHang/'+label+'@'+digest,category=category,factory='serialized_mjcf',procedural_xml=dict(path=str(path),sha256=digest),native_kind='object' if label=='tool' else 'fixture',collision_geometry=bool(manifest['native_binding']['geoms']),runtime_compatible=True,runtime_compatibility_evidence='Exact pinned factories compile against native base SDK under own namespace; source frame geometry checker passed, serialized object reload passed. Native task/physical/oracle/calibration remain pending.')
    # Measure source tool polygonal hole from actual inner collision-box faces.
    tbid=int(model.body(tool.root_body).id);tr=np.asarray(data.xmat[tbid]).reshape(3,3);to=np.asarray(data.xpos[tbid]);walls=[geom('tool_hole1_hc_'+str(i)) for i in range(arguments['real_tool_args']['ngeoms'])];centers=np.asarray([tr.T@(np.asarray(data.geom_xpos[g])-to) for g in walls]);center=centers.mean(axis=0);_,vectors=np.linalg.eigh((centers-center).T@(centers-center));normal=vectors[:,0]
    if normal[2]<0:normal=-normal
    seed=np.eye(3)[int(np.argmin(abs(normal)))];u=seed-normal*np.dot(seed,normal);u/=np.linalg.norm(u);basis=np.column_stack((u,np.cross(normal,u),normal));planes=[];thickness=[]
    for g in walls:
        require(int(model.geom_type[g])==6,'source aperture wall needs non-box adapter')
        c=basis.T@(tr.T@(np.asarray(data.geom_xpos[g])-to)-center);r=basis.T@tr.T@np.asarray(data.geom_xmat[g]).reshape(3,3);size=np.asarray(model.geom_size[g]);axial=int(np.argmax(abs(r[2])));radial=[i for i in range(3) if i!=axial];rr=r[:2,radial];local=rr.T@c[:2];k=int(np.argmax(abs(local)/size[radial]));n=rr[:,k]*(1 if local[k]>=0 else -1);planes.append([float(n[0]),float(n[1]),float(np.dot(n,c[:2])-size[radial][k])]);thickness.append(float(size[axial]))
    records['tool']['measured_source_bore']=dict(aperture_role='subject',aperture_shape='source_polygon',aperture_center_m=center.tolist(),aperture_rotation=basis.tolist(),aperture_halfplanes=planes,aperture_half_thickness_m=max(thickness),wall_geoms=['{entity}_hole1_hc_'+str(i) for i in range(len(walls))])
    hook=geom('frame_horizontal_frame');records['ready_support']['measured_source_shaft']=dict(shaft_geom='{entity}_frame_horizontal_frame',shaft_axis=int(np.argmax(model.geom_size[hook])),geom_type=int(model.geom_type[hook]),geom_size_m=model.geom_size[hook].tolist())
    proof=a.output/'source-frame-assembly.json';proof.write_text(canonical(dict(status='source_frame_assembled',source_checker='_check_frame_assembled',source_frame_root_position=data.xpos[fbid].tolist(),source_frame_root_quaternion=data.xquat[fbid].tolist(),constructor_args=arguments,source_factory_hashes=EXPECTED,scope='source geometry and explicit fixed ready-fixture extraction; not a successful manipulation trajectory',qualified=False))+'\n');evidence=dict(path=str(proof.resolve()),sha256=hashlib.sha256(proof.read_bytes()).hexdigest())
    records['ready_support']['preassembled_evidence']=evidence
    (a.output/'candidate-records.json').write_text(canonical(dict(assets={'manifest:pinned-ToolHang/'+key:value for key,value in records.items()},source_preassembled_evidence=evidence,production_enabled=False))+'\n');print(json.dumps(dict(output=str(a.output/'candidate-records.json'),qualified=False,production_enabled=False)))


if __name__=='__main__':main()
