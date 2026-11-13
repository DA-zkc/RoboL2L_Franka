"""Instantiate source native identifiers without changing public task definitions.

Condition-scoped profiles keep repeated source operations paired explicitly.
Only identifier fields are rewritten; source facts, geometry and tolerances are
copied verbatim. This module imports no simulator.
"""
import copy
from collections import defaultdict
from task_proposer.contracts import require


_IDENTIFIER_FIELDS=frozenset(('joint_ref','joint_refs','joint1','joint2','entity','entities','static_entities','body','bodies','geom','geoms','site','sites','joint','joints'))


def _identifier_field(key):
    return key in _IDENTIFIER_FIELDS or key.endswith(('_geom','_geoms','_body','_bodies','_site','_sites','_joint','_joints'))


def _key(ref,condition):return ref+'#condition/'+condition['id']


def condition_profile(profiles,condition,*,ref=None):
    """Read a compiled condition view, falling back for legacy descriptors."""
    ref=condition['profile_ref'] if ref is None else ref
    return profiles.get(_key(ref,condition),profiles[ref])


def _scope(task,structures,condition):
    references=task['references'];operation=None
    if task.get('composition'):
        stages=[s for s in task['composition']['stages'] if condition['id'] in s['condition_ids']]
        require(len(stages)==1,'profile binding requires one explicit condition stage')
        stage=stages[0];operation=stage['source_operation_id']
        references=[r for r in references if r['structure_id']==stage['source_structure_id'] and r['role_bindings']==stage['role_bindings']]
    require(len(references)==1,'profile binding requires one explicit source reference')
    reference=references[0];source=structures[reference['structure_id']]
    roles={r['role']:set(r['entities']) for r in reference['role_bindings']}
    nodes=source.get('native_goal_nodes',[])
    if operation is not None:nodes=[n for n in nodes if n['id']==operation]
    def matches(node,c):
        if node['predicate']!=c['predicate'] or c['subject'].split('.')[0] not in roles.get(node['subject_role'],set()):return False
        target=node.get('target_role')
        if target:return c['target'] is not None and c['target'].split('.')[0] in roles.get(target,set())
        return c['target'] is None or c['target'].split('.')[0] in (c['subject'].split('.')[0],'workspace')
    candidates=[n for n in nodes if matches(n,condition)]
    require(not nodes or candidates,'profile condition has no source native role mapping')
    if candidates:
        assignments=[]
        for node in candidates:
            bound={role:set(values) for role,values in roles.items()}
            bound[node['subject_role']]={condition['subject'].split('.')[0]}
            if node.get('target_role'):bound[node['target_role']]={condition['target'].split('.')[0]}
            # Follow explicit actual condition edges to non-endpoint roles,
            # e.g. the lower support of a stack. Never zip role lists or form
            # a Cartesian product to invent a pairing.
            changed=True
            while changed:
                changed=False
                for edge in source.get('native_goal_nodes',[]):
                    a=edge['subject_role'];b=edge.get('target_role')
                    if not b:continue
                    pairs=[(c['subject'].split('.')[0],c['target'].split('.')[0]) for c in task['goal']['conditions'] if matches(edge,c)]
                    pairs=[(x,y) for x,y in pairs if x in bound[a] and y in bound[b]]
                    if not pairs or not (len(bound[a])==1 or len(bound[b])==1):continue
                    for role,values in ((a,{x for x,_ in pairs}),(b,{y for _,y in pairs})):
                        narrowed=bound[role]&values
                        if narrowed and narrowed!=bound[role]:bound[role]=narrowed;changed=True
            assignments.append(bound)
        roles={role:set().union(*(row[role] for row in assignments)) for role in roles}
    else:
        # Legacy structures may have no native goal graph. Their explicit role
        # membership still disambiguates the current subject/target.
        endpoints={condition['subject'].split('.')[0],(condition['target'] or '').split('.')[0]}
        for role,values in roles.items():
            selected=values&endpoints
            if len(selected)==1:roles[role]=selected
    return roles


def bind_condition_profiles(task,structures,assets,profiles):
    """Return immutable-source copies plus per-condition native binding views."""
    result=copy.deepcopy(profiles);assets={a['entity']:a for a in assets};by_ref=defaultdict(list)
    for condition in task['goal']['conditions']:
        roles=_scope(task,structures,condition);names=defaultdict(set)
        for role,entities in roles.items():
            for entity in entities:
                native=assets[entity]['native_binding']
                templates=[native['body'],*native['joints'],*native['sites'],*native['geoms']]
                for template in templates:
                    names[template.format(entity=role)].add(template.format(entity=entity))
                names[role].add(entity)
        def identifier(value):
            if isinstance(value,list):return [identifier(v) for v in value]
            if not isinstance(value,str):return rewrite(value)
            if '{entity}' in value:return value.replace('{entity}',condition['subject'].split('.')[0])
            choices=names.get(value)
            require(not choices or len(choices)==1,'ambiguous native profile identifier needs explicit condition pairing: '+value)
            return next(iter(choices)) if choices else value
        def rewrite(value):
            if isinstance(value,dict):return {k:(identifier(v) if _identifier_field(k) else rewrite(v)) for k,v in value.items()}
            if isinstance(value,list):return [rewrite(v) for v in value]
            return value
        pending=list(profiles);visited=set()
        while pending:
            ref=pending.pop()
            if ref in visited:continue
            visited.add(ref);bound=rewrite(profiles[ref]);key=_key(ref,condition)
            require(key not in profiles,'condition profile key collides with catalog')
            result[key]=bound;by_ref[ref].append(bound)
            if bound.get('process_profile'):pending.append(bound['process_profile'])
    # Keep the historical single-profile interface when binding is identical
    # for every use. Shared profiles with different pairs remain source copies.
    for ref,values in by_ref.items():
        if all(value==values[0] for value in values):result[ref]=copy.deepcopy(values[0])
    return result
