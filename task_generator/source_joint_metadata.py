"""Source-measured joint dependencies for the public catalog, not reset repair."""
import copy
from task_proposer.artifacts import read_ref
from task_proposer.contracts import require


def measure_source_joint_constraints(asset):
    import mujoco
    source=asset['procedural_xml'];read_ref(source,json_value=False)
    for path,sha in asset['source_hashes'].items():read_ref(dict(path=path,sha256=sha),json_value=False)
    model=mujoco.MjModel.from_xml_path(source['path'])
    declarations=asset['scalar_joints'];names={};rows=[]
    for declaration in declarations:
        template=declaration['joint_ref']
        require(template.startswith('{entity}_'),'explicit source joint naming template required')
        raw=template[len('{entity}_'):];jid=mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_JOINT,raw)
        require(jid>=0,'declared scalar joint absent from source')
        kind=int(model.jnt_type[jid]);require(kind in (2,3),'source scalar declaration is not scalar')
        require({2:'slide',3:'hinge'}[kind]==declaration['joint_type'] and bool(model.jnt_limited[jid]) and model.jnt_range[jid].tolist()==declaration['limits'],'source joint declaration differs from native limits/type')
        names[jid]=template
        rows.append(dict(joint_ref=template,joint_type=declaration['joint_type'],limits=model.jnt_range[jid].tolist(),qpos0=float(model.qpos0[int(model.jnt_qposadr[jid])]),axis=model.jnt_axis[jid].tolist()))
    require(len(names)==len(declarations),'duplicate source joint declaration')
    equalities=[]
    for i in range(model.neq):
        if int(model.eq_type[i])!=int(mujoco.mjtEq.mjEQ_JOINT):continue
        first,second=int(model.eq_obj1id[i]),int(model.eq_obj2id[i])
        require(first in names and (second<0 or second in names),'joint dependency missing from scalar declarations')
        equalities.append(dict(joint1=names[first],joint2=None if second<0 else names[second],polycoef=model.eq_data[i,:5].tolist(),active=bool(model.eq_active0[i])))
    result=dict(schema_version='source_joint_constraints_v1',source_xml=copy.deepcopy(source),joints=rows,equalities=equalities,
        equation='q1-qpos0_1 = sum(polycoef[k] * (q2-qpos0_2)**k); absent joint2 uses zero',qualified=False)
    if asset.get('native_binding'):
        from .geometry import body_collision_inventory
        body=asset['native_binding']['body'].removeprefix('{entity}_')
        identifier=mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_BODY,body)
        require(identifier>=0,'source asset root body absent')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        result['collision_inventory']=body_collision_inventory(model,data,identifier)
    return result


def attach_source_joint_constraints(catalog,annotations):
    """Annotate serialized source mechanisms without changing physical bytes."""
    from .catalog_projection import record_sha256
    native=copy.deepcopy(catalog);semantic=copy.deepcopy(annotations)
    for key,asset in native['assets'].items():
        if asset.get('factory')!='serialized_mjcf' or not asset.get('scalar_joints'):continue
        asset['evidence_source_joint_constraints']=measure_source_joint_constraints(asset)
        digest=record_sha256(asset)
        if key in semantic['assets']:semantic['assets'][key]['native_sha256']=digest
        for row in semantic['profiles'].values():
            if row['native_kind']=='asset' and row['native_ref']==key:row['native_sha256']=digest
    return native,semantic
