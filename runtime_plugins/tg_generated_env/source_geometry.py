"""Source-factory CPU geometry extraction in the actual parent MJCF context.

No environment, policy, rendering or calibration runs here. Native source bytes,
collision names and parent defaults remain evidence-bound; source-local bounds
are geometric domain inputs, never invented cavity/grasp certificates.
"""
import copy
import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET
from task_proposer.contracts import require


def measure_source_envelope(asset,parent_model_xml,*,discover_binding=False):
    import mujoco
    import numpy as np
    from robosuite.models.world import MujocoWorldBase
    from .procedural_asset import register_procedural_asset
    from .native_domain import verify_native_asset,native_physical_geoms
    if asset.get('factory')=='serialized_mjcf':
        path=Path(asset['procedural_xml']['path'])
        require(hashlib.sha256(path.read_bytes()).hexdigest()==asset['procedural_xml']['sha256'],'source procedural XML changed')
        factory=register_procedural_asset(asset['category'],path,physical_geoms=asset['native_binding']['geoms'])
    else:
        try:from libero.envs.objects import get_object_fn
        except ImportError:from libero.libero.envs.objects import get_object_fn
        factory=get_object_fn(asset['category'])
    obj=factory(name='source_probe',**({'joints':None} if asset.get('native_kind')=='fixture' and asset.get('factory')!='serialized_mjcf' else {}));verify_native_asset(obj,asset)
    world=MujocoWorldBase();world.merge_assets(obj);world.worldbody.append(obj.get_obj())
    parent_path=Path(parent_model_xml);parent_raw=parent_path.read_bytes();parent=ET.fromstring(parent_raw)
    for tag in ('compiler','default'):
        existing=world.root.find(tag)
        if existing is not None:world.root.remove(existing)
        source=parent.find(tag)
        if source is not None:world.root.append(copy.deepcopy(source))
    model=mujoco.MjModel.from_xml_string(world.get_xml());data=mujoco.MjData(model);mujoco.mj_forward(model,data)
    bid=int(model.body(obj.root_body).id);geoms=native_physical_geoms(model,bid)
    if not discover_binding:require({model.geom(g).name for g in geoms}=={g.format(entity='source_probe') for g in asset['native_binding']['geoms']},'source collision envelope has incomplete named geometry')
    origin=data.xpos[bid];body_rotation=data.xmat[bid].reshape(3,3);points=[];envelope=0.
    for g in geoms:
        require(2<=int(model.geom_type[g])<=7,'unbounded/unsupported source collision geometry')
        center=model.geom_aabb[g,:3];half=model.geom_aabb[g,3:];rotation=data.geom_xmat[g].reshape(3,3)
        for x in (-1,1):
            for y in (-1,1):
                for z in (-1,1):points.append(body_rotation.T@(data.geom_xpos[g]+rotation@(center+half*np.array([x,y,z]))-origin))
        # Triangle-inequality envelope remains valid across declared scalar joints.
        bound=float(np.linalg.norm(model.geom_pos[g]))+float(np.linalg.norm(center))+float(np.linalg.norm(half))
        body=int(model.geom_bodyid[g])
        while True:
            for jid in range(int(model.body_jntadr[body]),int(model.body_jntadr[body]+model.body_jntnum[body])):
                kind=int(model.jnt_type[jid])
                if kind==2:
                    require(bool(model.jnt_limited[jid]),'unbounded source slide has no finite envelope')
                    bound+=max(abs(float(q)) for q in model.jnt_range[jid])
                elif kind==3:bound+=2*float(np.linalg.norm(model.jnt_pos[jid]))
                else:require(body==bid and kind==0,'unsupported source joint envelope')
            if body==bid:break
            bound+=float(np.linalg.norm(model.body_pos[body]));body=int(model.body_parentid[body])
        envelope=max(envelope,bound)
    points=np.array(points);radius=max(envelope,max(float(np.linalg.norm(p)) for p in points))
    result=dict(schema_version='source_collision_envelope_v1',collision_lower_m=points.min(axis=0).tolist(),collision_upper_m=points.max(axis=0).tolist(),collision_radius_m=radius,collision_geom_count=len(geoms),source_hashes=copy.deepcopy(asset['source_hashes']),parent_model=dict(path=str(parent_path),sha256=hashlib.sha256(parent_raw).hexdigest()),mujoco_version=mujoco.__version__,scope='source_factory_in_actual_parent_defaults_full_joint_envelope_not_calibration')

    if discover_binding:
        template=lambda name:name.replace('source_probe','{entity}')
        result['measured_native_binding']=dict(body=template(obj.root_body),joints=[template(name) for name in obj.joints],sites=[template(name) for name in sorted(set(obj.sites)|{s.get('name') for s in obj.get_obj().iter('site') if s.get('name')})],geoms=[template(model.geom(g).name) for g in geoms])
        result['measured_scalar_joints']=[]
        for name in obj.joints:
            jid=int(model.joint(name).id);kind=int(model.jnt_type[jid])
            if kind==0:continue
            require(kind in (2,3) and bool(model.jnt_limited[jid]),'source scalar needs actual finite limits')
            result['measured_scalar_joints'].append(dict(joint_ref=template(name),joint_type={2:'slide',3:'hinge'}[kind],axis=model.jnt_axis[jid].tolist(),limits=model.jnt_range[jid].tolist(),source_refs=asset['source_refs'],geometry_refs=['sha256:'+v for v in asset['source_hashes'].values()]))
    return result
