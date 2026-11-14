"""Deterministic catalog/profile bindings before any model review or build."""
from collections import Counter
import itertools
from .contracts import require, unique
from .identity import canonical
from .domains import contains,validate_domain


def joint_part_name(name,entity):
    """Expand the one explicit native instance token, never a format language."""
    value=name.replace('{entity}',entity)
    require(value and '{' not in value and '}' not in value,'unsupported source joint name template')
    return value


def validate_task_bindings(task,snapshot,slot,*,mode='production'):
    require(mode in ('production','calibration'),'unknown binding mode')
    require(all(task[k]==slot[k] for k in ('family','purpose','gap_id')),'task changed its slot binding')
    space=snapshot['task_space'];assets={a['asset_ref']:a for a in space['assets']}
    profiles={p['id']:p for p in space['profiles']};structures={s['structure_id']:s for s in space['structures']}
    evidence={e['id'] for e in snapshot['feedback_summaries']['evidence_registry']}
    gap=next(g for g in snapshot['feedback_summaries']['gap_candidates'] if g['gap_id']==slot['gap_id'])
    require(task['learning_intent']['question_code'] in gap['allowed_question_codes'],'unsupported learning question code')
    require(set(task['learning_intent']['evidence_refs'])<=evidence,'unknown task evidence')
    entities={e['id']:e for e in task['entities']}
    for e in entities.values():
        require(e['asset_ref'] in assets,'unknown asset')
        a=assets[e['asset_ref']]
        require(a['status']=='buildable' or (mode=='calibration' and a['status']=='candidate_only'),'asset is candidate_only')
        require(set(e['affordance_refs'])<=set(a['affordances']),'unknown asset affordance')
    def endpoint(value):
        head,sep,part=value.partition('.')
        if head=='workspace':return
        require(head in entities,'unknown relation entity')
        if sep:require(part in {p['name'] for p in assets[entities[head]['asset_ref']]['parts']},'unknown asset part')
    for r in task['scene']['relations']:
        endpoint(r['subject']);endpoint(r['target'])
        require(r['subject']!=r['target'],'self relation')
    # Physical support/containment cannot contain a dependency cycle.
    edges=[(r['subject'].split('.')[0],r['target'].split('.')[0]) for r in task['scene']['relations'] if r['kind'] in ('on','inside','fixed_to')]
    remaining=set(entities)
    while remaining:
        leaves={x for x in remaining if not any(a==x and b in remaining for a,b in edges)}
        require(leaves,'cyclic physical relation');remaining-=leaves
    for c in task['goal']['conditions']:
        endpoint(c['subject'])
        if c['target'] is not None:endpoint(c['target'])
        require(c['profile_ref'] in profiles and profiles[c['profile_ref']]['kind']=='goal','unknown goal profile')
    for key,kind in [(task['runtime_profile'],'runtime'),(task['verification_profile'],'verification'),
                     (task['scene']['workspace_profile'],'workspace'),(task['initialization']['profile_ref'],'initialization'),
                     (task['goal']['checker_profile'],'checker')]:
        require(key in profiles and profiles[key]['kind']==kind,'unknown or mismatched profile')
    for r in task['references']:
        require(r['structure_id'] in structures,'unknown source structure')
        s=structures[r['structure_id']]
        require(set(r['source_refs'])<=set(s['source_refs']),'unknown source reference')
    from .source_support import proposal_support_issue
    support=proposal_support_issue(task,snapshot['task_space'])
    require(support is None, support['detail'] if support else '')
    if task.get('composition'):
        from runtime_plugins.tg_generated_env.composition import validate_composition
        validate_composition(task,structures,profiles,assets=assets)
        return
    s=structures[task['references'][0]['structure_id']]
    require(s['family']==task['family'],'source family mismatch')
    if task['family']!='Mix':require(set(s['components'])=={task['family']},'cross-family prerequisite')
    require(task['goal']['mode'] in s['goal_modes'] and task['goal']['mode']==s['goal_template']['mode'],'changed source completion mode')
    from task_proposer.source_conditions import require_source_conditions
    require_source_conditions(task,s)
    bindings={r['role']:r['entities'] for r in task['references'][0]['role_bindings']}
    require(set(bindings)=={r['role'] for r in s['roles']},'incomplete source role bindings')
    for role in s['roles']:
        bound=bindings[role['role']];unique(bound,'bound role entity')
        require(len(bound)>=role['min_count'] and (role['max_count'] is None or len(bound)<=role['max_count']),'invalid source role count')
        require(all(set(role['required_affordances'])<=set(assets[entities[e]['asset_ref']]['affordances']) for e in bound),'missing required affordance')
    goal=s['goal_template'];require(task['goal']['checker_profile']==goal['checker_profile'],'changed source checker')
    require(set(task['goal']['process_constraints'])==set(goal['process_constraints']),'changed source process')
    def expand(value):
        if value is None:return [None]
        head,sep,part=value.partition('.')
        return [x+(sep+part if sep else '') for x in bindings.get(head,[head])]
    expected=[];expanded={}
    for c in goal['conditions']:
        expanded[c['id']]=[]
        for subject,target in itertools.product(expand(c['subject']),expand(c['target'])):
            v=dict(predicate=c['predicate'],subject=subject,target=target,profile_ref=c['profile_ref'])
            expected.append(canonical(v));expanded[c['id']].append(canonical(v))
    actual={c['id']:canonical({k:v for k,v in c.items() if k!='id'}) for c in task['goal']['conditions']}
    require(Counter(expected)==Counter(actual.values()),'goal does not preserve complete source structure')
    required_edges=Counter((a,b) for u,v in goal['order_edges'] for a,b in itertools.product(expanded[u],expanded[v]))
    require(Counter((actual[a],actual[b]) for a,b in task['goal']['order_edges'])==required_edges,'changed source order')


def validate_resolution(value,inputs,*,mode='production'):
    require(mode in ('production','calibration'),'unknown binding mode')
    if value['status']=='skip':return
    config=value['config'];require(not value['diagnostics'],'resolved configuration has diagnostics')
    require(config['definition']==inputs['approved_task'],'generator changed approved definition')
    assets={a['asset_ref']:a for a in inputs['asset_catalog']}
    for b in config['asset_bindings']:
        require(b['asset_ref'] in assets and (assets[b['asset_ref']]['status']=='buildable' or (mode=='calibration' and assets[b['asset_ref']]['status']=='candidate_only')),'unknown generator asset')
        require(b['manifest_id']==assets[b['asset_ref']]['manifest_id'],'unknown asset manifest')
    unique([p['profile']['id'] for p in inputs['profiles']], 'generator profile')
    profiles={p['profile']['id']:p for p in inputs['profiles']}
    # Several profiles may constrain the same field. Every hard constraint
    # applies; a later, broader declaration cannot overwrite a source limit.
    domains={}
    pose_units=dict(position_m='m',rpy_rad='rad',position_radius_m='m',rotation_radius_rad='rad')
    for wrapper in inputs['profiles']:
        owner=wrapper['profile']['id']
        for d in wrapper['parameter_domains']:
            require(d['source_ref']==owner,'parameter domain source differs from owning profile')
            field=d['field'];size=3 if field in ('position_m','rpy_rad') else 1
            validate_domain(d)
            require(d['unit'] in ('m','rad') and (field=='joints' or d['unit']==pose_units[field]),'parameter domain unit mismatch')
            key=(d['entity'],field,d.get('joint_ref'))
            domains.setdefault(key,[]).append(d)
    pointers=[]
    for source in config['parameter_sources']:
        ptr=source['json_pointer']
        require((ptr.startswith('/initialization_parameters/') or ptr.startswith('/workspace_parameters/')) and source['source_ref'] in profiles,'invalid parameter source')
        obj=config
        for token in ptr[1:].split('/'):
            token=token.replace('~1','/').replace('~0','~')
            try:obj=obj[int(token)] if isinstance(obj,list) else obj[token]
            except (KeyError,IndexError,ValueError):raise ValueError('parameter source pointer does not exist') from None
        pointers.append((ptr,source['source_ref']))
    if 'workspace_parameters' in config:
        import math
        selected=config['definition']['scene']['workspace_profile']
        wrapper=profiles.get(selected,{})
        require(wrapper.get('profile',{}).get('kind')=='workspace' and wrapper['profile'].get('parameters',{}).get('native_workspace',{}).get('schema_version')=='fixed_panda_workspace_v1','workspace parameters lack selected source workspace')
        parameters=config['workspace_parameters']
        require(isinstance(parameters,dict) and set(parameters)=={'mount_transform'},'unknown workspace parameter')
        transform=parameters['mount_transform']
        require(isinstance(transform,dict) and set(transform)=={'position_m','rpy_rad'},'explicit rigid workspace transform required')
        for field in ('position_m','rpy_rad'):
            values=transform[field]
            require(isinstance(values,list) and len(values)==3 and all(type(x) in (int,float) and math.isfinite(x) for x in values),'finite workspace transform required')
            pointer='/workspace_parameters/mount_transform/'+field
            require(any((pointer==ptr or pointer.startswith(ptr+'/')) and ref==selected for ptr,ref in pointers),'workspace parameter source coverage missing')
    def check(entity,field,values,pointer,joint_ref=None):
        constraints=domains.get((entity,field,joint_ref),[])
        require(constraints,'missing hard parameter domain')
        require(len({d['unit'] for d in constraints})==1,'conflicting hard domain units')
        for d in constraints:
            require(contains(d,values),'parameter outside hard profile range')
            require(any((pointer==ptr or pointer.startswith(ptr+'/')) and ref==d['source_ref'] for ptr,ref in pointers),'parameter source coverage missing for hard domain')
        return constraints
    for i,p in enumerate(config['initialization_parameters']):
        for field in ('position_m','rpy_rad','position_radius_m','rotation_radius_rad'):
            check(p['entity'],field,p[field] if isinstance(p[field],list) else [p[field]],f'/initialization_parameters/{i}/{field}')
        asset=assets[next(b['asset_ref'] for b in config['asset_bindings'] if b['entity']==p['entity'])]
        joint_parts=[part for part in asset['parts'] if part['kind']=='joint']
        parts={joint_part_name(part['name'],p['entity']):part for part in joint_parts}
        require(len(parts)==len(joint_parts),'ambiguous instantiated source joint names')
        unique([j['joint_ref'] for j in p['joints']],'initialization joint')
        require({j['joint_ref'] for j in p['joints']}==set(parts),'complete named source joint initialization required')
        for j,joint in enumerate(p['joints']):
            name=joint['joint_ref'];lo,hi=joint['range_rad_or_m']
            require(lo<=hi and (joint['distribution']!='constant' or lo==hi),'invalid joint distribution range')
            require(lo==hi or all('articulation_qpos' in x['allowed_vary'] for x in (config['definition']['initialization'],asset)),'undeclared articulation variation')
            constraints=check(p['entity'],'joints',[lo],f'/initialization_parameters/{i}/joints/{j}/range_rad_or_m',name)
            check(p['entity'],'joints',[hi],f'/initialization_parameters/{i}/joints/{j}/range_rad_or_m',name)
            physical=parts[name]['profile_ref']
            require(physical in profiles and profiles[physical]['profile']['kind']=='physical' and any(d['source_ref']==physical for d in constraints),'source joint physical domain missing')
