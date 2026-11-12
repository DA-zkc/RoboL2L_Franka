"""Measure a locked fixed source-body frame without loading its whole scene.

Only the reference model omits irrelevant scene contents. Runtime assets and
robot geometry are still assembled and validated by their original native path.
"""
import copy
from pathlib import Path
import xml.etree.ElementTree as ET
from task_proposer.artifacts import read_ref
from task_proposer.contracts import require


_POSE_ATTRIBUTES=frozenset(('name','pos','quat','euler','axisangle','xyaxes','zaxis'))
_BODY_ATTRIBUTES=_POSE_ATTRIBUTES|{'childclass','gravcomp','user','mocap','sleep'}


def fixed_source_reference_xml(frame,source_evidence):
    """Return the full fixed ancestor chain in the source coordinate convention.

    Includes must have exact immutable evidence. A reference underneath any
    joint, mocap body or unhandled frame construct is deliberately unsupported.
    """
    evidence={}
    for ref in source_evidence:
        path=str(Path(ref['path']).resolve(strict=True))
        require(path not in evidence or evidence[path]==ref,'conflicting source frame evidence')
        evidence[path]=ref
    source=Path(frame['xml_ref']['path']).resolve(strict=True)
    require(str(source) in evidence and evidence[str(source)]['sha256']==frame['xml_ref']['sha256'],'source frame XML missing from source frame evidence')
    from .native_file_dependencies import NativeFileDependencies
    def locked_read(path):
        key=str(path.resolve(strict=True))
        require(key in evidence,'source frame include missing from source frame evidence: '+key)
        return read_ref(evidence[key],json_value=False)
    root=ET.fromstring(locked_read(source))
    root=NativeFileDependencies(root,source.parent,[],include_assets=False,read_file=locked_read).expanded_root()
    compilers=root.findall('compiler')
    require(len(compilers)==len(list(root.iter('compiler'))),'unhandled nested source frame compiler context')
    # Native XML parsing applies explicitly declared attributes in document
    # order. Later compiler elements do not reset omitted earlier attributes.
    compiler={}
    for element in compilers:compiler.update(element.attrib)
    require(compiler.get('coordinate','local')=='local','unsupported source frame coordinate convention')
    require(compiler.get('angle','degree') in ('degree','radian'),'unsupported source frame angle convention')
    # Declare the effective default conventions explicitly in the small model.
    orientation={key:compiler.get(key,default) for key,default in (('angle','degree'),('eulerseq','xyz'))}
    bodies=[body for body in root.iter('body') if body.get('name')==frame['body_name']]
    require(len(bodies)==1,'source frame body must resolve uniquely')
    parents={child:parent for parent in root.iter() for child in parent}
    chain=[];body=bodies[0]
    while body.tag=='body':
        require(not (set(body.attrib)-_BODY_ATTRIBUTES),'unsupported source frame body attributes')
        require(body.get('mocap','false')=='false','source fixed frame cannot be a mocap body')
        require(body.find('joint') is None and body.find('freejoint') is None,'source fixed frame has a joint in its ancestor chain')
        chain.append(body);body=parents[body]
    require(body.tag=='worldbody' and parents.get(body) is root,'unhandled source frame ancestor transform')
    result=ET.Element('mujoco');ET.SubElement(result,'compiler',orientation);parent=ET.SubElement(result,'worldbody')
    for body in reversed(chain):
        parent=ET.SubElement(parent,'body',{key:value for key,value in body.attrib.items() if key in _POSE_ATTRIBUTES})
    return ET.tostring(result,encoding='unicode')


def read_fixed_source_body_pose(frame,source_evidence):
    """Use the installed native engine to evaluate every retained pose field."""
    import mujoco
    xml=fixed_source_reference_xml(frame,source_evidence)
    model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
    body=int(model.body(frame['body_name']).id)
    require(body>0,'source fixed body missing from native reference model')
    return dict(position_m=data.xpos[body].tolist(),quaternion_wxyz=data.xquat[body].tolist())
