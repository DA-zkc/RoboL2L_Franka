"""Preserve source-object equalities through the public LIBERO task assembly.

LIBERO's object insertion copies assets/bodies but does not merge object-level
equalities. Effective source defaults are resolved by the installed MuJoCo,
then checked against the final generated model as well as the exported model.
"""
import copy
import json
import math
import xml.etree.ElementTree as ET
from task_proposer.contracts import require


def _signature(row):
    return json.dumps(dict(tag=row['tag'],name=row['attributes'].get('name'),parameters=row['parameters'],objects=row['objects'],references=row['references']),sort_keys=True,separators=(',',':'))


def _capture(root,xml,*,model=None):
    elements=[e for section in root.findall('equality') for e in section]
    if not elements:return []
    import mujoco
    model=mujoco.MjModel.from_xml_string(xml) if model is None else model
    require(model.neq==len(elements),'source equality XML/model count differs')
    rows=[]
    for index,element in enumerate(elements):
        expected=getattr(mujoco.mjtEq,'mjEQ_'+element.tag.upper(),None)
        require(expected is not None and int(model.eq_type[index])==int(expected),'unsupported or changed source equality type')
        kind=next((kind for kind in ('joint','tendon','site','body') if element.get(kind+'1') is not None),'flex' if element.tag=='flex' else None)
        require(kind is not None,'source equality object binding type unresolved')
        enum=getattr(mujoco.mjtObj,'mjOBJ_'+kind.upper());objects=[];refs={}
        for identifier in (int(model.eq_obj1id[index]),int(model.eq_obj2id[index])):
            if identifier<0:objects.append(None);continue
            name=mujoco.mj_id2name(model,enum,identifier)
            require(name is not None,'source equality references unnamed native object')
            objects.append(dict(kind=kind,name=name))
            if kind=='joint':
                address=int(model.jnt_qposadr[identifier]);size=(7,4,1,1)[int(model.jnt_type[identifier])]
                refs[name]=model.qpos0[address:address+size].tolist()
        rows.append(dict(index=index,tag=element.tag,attributes=dict(element.attrib),parameters=dict(data=model.eq_data[index].tolist(),solref=model.eq_solref[index].tolist(),solimp=model.eq_solimp[index].tolist(),active=bool(model.eq_active0[index])),objects=objects,references=refs))
    return rows


def restore_source_equality_defaults(obj,*,namespaced=False):
    """Recover source defaults removed by the unchanged SDK XML loader.

    SDK inline expansion ignores unnamed global equality defaults, then removes
    their declarations. Resolve the immutable source file with the actual
    MuJoCo parser, and explicitly retain missing effective values in our private
    object trees. Explicit realized-object attributes continue to take priority.
    """
    from pathlib import Path
    source_file=getattr(obj,'file',None)
    rows=[e for section in obj.root.findall('equality') for e in section]
    if not rows:return
    require(source_file is not None,'source equalities require their immutable source/default context')
    source_root=ET.parse(source_file).getroot()
    import mujoco
    source_model=mujoco.MjModel.from_xml_path(str(Path(source_file).resolve()))
    source_rows=_capture(source_root,None,model=source_model)
    require(len(rows)==len(source_rows) and all(e.tag==r['tag'] for e,r in zip(rows,source_rows)),'realized source equality order/count changed without source evidence')
    for element,row in zip(rows,source_rows):
        p=row['parameters']
        for key in ('solref','solimp'):
            if element.get(key) is None:element.set(key,' '.join(map(str,p[key])))
        if element.get('active') is None:element.set('active','true' if p['active'] else 'false')
        if element.tag in ('joint','tendon') and element.get('polycoef') is None:element.set('polycoef',' '.join(map(str,p['data'][:5])))
        if element.tag=='weld' and element.get('torquescale') is None:element.set('torquescale',str(p['data'][10]))
    compiler=source_root.find('compiler');degree=compiler is None or compiler.get('angle','degree')=='degree'
    prefix=getattr(obj,'naming_prefix','')
    # Source refs are written in XML units. A hinge degree reference must not
    # be written as radians under a still-degree source compiler.
    for tree in (obj.root.find('worldbody'),obj.get_obj()):
        if tree is None:continue
        for joint in tree.iter('joint'):
            if joint.get('ref') is not None or joint.get('name') is None:continue
            actual=joint.get('name');raw=actual[len(prefix):] if namespaced and prefix and actual.startswith(prefix) else actual
            jid=mujoco.mj_name2id(source_model,mujoco.mjtObj.mjOBJ_JOINT,raw)
            if jid<0:continue
            kind=int(source_model.jnt_type[jid])
            if kind not in (2,3):continue
            value=float(source_model.qpos0[int(source_model.jnt_qposadr[jid])])
            if kind==3 and degree:value=math.degrees(value)
            joint.set('ref',str(value))


def _materialized_element(row):
    element=ET.Element(row['tag'],copy.deepcopy(row['attributes']));element.attrib.pop('class',None)
    p=row['parameters']
    element.set('active','true' if p['active'] else 'false')
    for key in ('solref','solimp'):element.set(key,' '.join(map(str,p[key])))
    if row['tag'] in ('joint','tendon'):element.set('polycoef',' '.join(map(str,p['data'][:5])))
    if row['tag']=='weld':
        element.set('relpose',' '.join(map(str,p['data'][3:10])))
        element.set('torquescale',str(p['data'][10]))
    return element


def merge_equality_records(target,source_rows,existing_rows):
    """Keep multiplicity/order, reject named conflicts and never move a node."""
    from collections import defaultdict
    available=defaultdict(list);names={}
    for row in existing_rows:
        signature=_signature(row);available[signature].append(row['index'])
        if row['attributes'].get('name'):names[row['attributes']['name']]=signature
    # Validate the entire request before mutating the task XML.
    for row in source_rows:
        name=row['attributes'].get('name');signature=_signature(row)
        require(name is None or name not in names or names[name]==signature,'conflicting source equality name/attributes')
        if name is not None:names[name]=signature
    result=[]
    for row in source_rows:
        signature=_signature(row)
        if available[signature]:index=available[signature].pop(0)
        else:index=len(target);target.append(_materialized_element(row))
        result.append(dict(copy.deepcopy(row),target_index=index))
    return result


def install_source_equalities(task,objects):
    """Add every source constraint, including ones without a task goal."""
    sources=[]
    for entity,obj in objects:
        root=obj.root
        if not any(len(section) for section in root.findall('equality')):continue
        for row in _capture(root,obj.get_xml()):sources.append(dict(row,entity=entity,source_index=row['index']))
    if not sources:return None
    require(len(task.root.findall('equality'))==1 and task.root.find('equality') is task.equality,'task equality section/index semantics must be unambiguous')
    existing=_capture(task.root,task.get_xml())
    rows=merge_equality_records(task.equality,sources,existing)
    return dict(schema_version='source_equality_assembly_v1',task_equality_count=len(task.equality),source_rows=rows)


def verify_source_equalities(model,contract):
    """Validate source semantics in the actual generated native model.

    Comparing live/export models alone cannot detect a constraint lost before
    either was built. This comparison starts from the actual source object.
    """
    if contract is None:return True
    import mujoco
    require(model.neq==contract['task_equality_count'],'generated model equality count differs from task/source assembly')
    def equal(first,second):return len(first)==len(second) and all(math.isclose(float(x),float(y),rel_tol=1e-12,abs_tol=1e-12) for x,y in zip(first,second))
    for row in contract['source_rows']:
        index=row['target_index'];p=row['parameters']
        expected=getattr(mujoco.mjtEq,'mjEQ_'+row['tag'].upper(),None)
        require(expected is not None and int(model.eq_type[index])==int(expected),'generated model changed source equality type')
        for slot,source in enumerate(row['objects']):
            identifier=int(model.eq_obj1id[index] if slot==0 else model.eq_obj2id[index])
            if source is None:require(identifier<0,'generated model added foreign source equality endpoint');continue
            enum=getattr(mujoco.mjtObj,'mjOBJ_'+source['kind'].upper())
            expected_id=mujoco.mj_name2id(model,enum,source['name'])
            require(expected_id>=0 and identifier==expected_id,'generated model changed named source equality endpoint')
        require(equal(model.eq_data[index],p['data']) and equal(model.eq_solref[index],p['solref']) and equal(model.eq_solimp[index],p['solimp']) and bool(model.eq_active0[index]) is p['active'],'generated model changed effective source equality parameters/defaults')
        for name,expected_ref in row['references'].items():
            joint=mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_JOINT,name);require(joint>=0,'generated model lost source equality reference joint')
            address=int(model.jnt_qposadr[joint]);actual=model.qpos0[address:address+len(expected_ref)]
            require(equal(actual,expected_ref),'generated model changed source equality qpos0 reference')
    return True
