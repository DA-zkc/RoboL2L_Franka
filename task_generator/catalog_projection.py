"""Pure native-to-proposal projection from explicit versioned annotations.

This module neither discovers semantics from names nor qualifies native assets.
It supplies static catalog fields only; the coordinator supplies family history,
coverage, evidence, priors and slots. No simulator/model imports or execution.
"""
import copy
from collections import Counter
import hashlib
import itertools
import json
import re

from task_proposer.contracts import require, schema, unique, validate_document, FAMILIES
from task_proposer.bindings import joint_part_name
from task_proposer.domains import validate_domain,intersects


def record_sha256(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def _validate(name,value):
    from jsonschema import Draft202012Validator
    errors=list(Draft202012Validator({'$defs':schema()['$defs'],'$ref':'#/$defs/'+name}).iter_errors(value))
    require(not errors,str(errors[0]) if errors else '')


def _concrete(name,entity):
    return joint_part_name(name,entity)


def _available(record):
    # Buildability is source completeness; development calibration is separate.
    return record.get('status') not in ('disabled','unavailable')


def _intersections(domains,*,joint_names=None):
    grouped={}
    for domain in domains:
        if domain['field']=='joints' and joint_names is not None:
            require((domain['entity'],domain['joint_ref']) in joint_names,'hard domain names undeclared source scalar joint')
        key=(domain['entity'],domain['field'],domain.get('joint_ref'))
        grouped.setdefault(key,[]).append(domain)
    for constraints in grouped.values():
        require(len({d['unit'] for d in constraints})==1,'conflicting cumulative hard domain units')
        require(intersects(constraints),'empty cumulative hard domain intersection')


def _bound(native,kind,ref,digest):
    require(kind in ('asset','profile'),'unsupported annotation binding')
    row=native['assets' if kind=='asset' else 'profiles'].get(ref)
    require(row is not None,'native annotation record missing')
    require(record_sha256(row)==digest,'native annotation digest mismatch')
    require(row.get('source_refs'),'native source provenance missing')
    return row


def _graph(nodes,edges):
    ids=[n['id'] for n in nodes];unique(ids,'operation node');remaining=set(ids)
    require(all(a in remaining and b in remaining and a!=b for a,b in edges),'invalid operation graph edge')
    while remaining:
        roots={v for v in remaining if not any(a in remaining and b==v for a,b in edges)}
        require(roots,'cyclic operation graph');remaining-=roots


def _structure(native,row):
    value=copy.deepcopy(row['structure']);_validate('Structure',value)
    require(record_sha256(native)==row['native_sha256'],'native structure digest mismatch')
    require(value['family']==native['family'] and set(value['source_refs'])==set(native['source_refs']),'changed source structure binding')
    roles={r['role']:r for r in value['roles']};unique([r['role'] for r in value['roles']],'source role')
    require(set(roles)==set(native['roles']),'changed source roles')
    require(all(r['max_count'] is None or r['min_count']<=r['max_count'] for r in roles.values()),'invalid source multiplicity')
    goal=value['goal_template'];ids={c['id'] for c in goal['conditions']};unique([c['id'] for c in goal['conditions']],'source condition')
    require(set(c['predicate'] for c in goal['conditions'])==set(native['predicates']),'changed source predicates')
    require(goal['mode'] in value['goal_modes'],'source completion mode missing')
    require(goal['mode']=='ordered_events' or not goal['order_edges'],'unordered source mode cannot add goal order')
    if native.get('goal_mode'):require(goal['mode']==native['goal_mode'],'changed source completion mode')
    def count(endpoint):
        if endpoint is None or endpoint.startswith('workspace.'):return 1
        head=endpoint.split('.')[0];require(head in roles,'unknown source goal role')
        if roles[head]['max_count'] is None:
            require('generation_limits' in native and native['generation_limits'].get('max_conditions') is None,'unbounded role has no native multiplicity contract')
            return roles[head]['min_count']
        return roles[head]['max_count']
    counted=sum(count(c['subject'])*count(c['target']) for c in goal['conditions'])
    maximum=native.get('generation_limits',{}).get('max_conditions',native['max_conditions'])
    require(maximum is None or counted<=maximum,'source multiplicity exceeds native condition capacity')
    nodes=value['operation_graph']['nodes'];_graph(nodes,value['operation_graph']['edges'])
    for node in nodes:
        require(set(node['roles'])<=set(roles) and set(node['completion_condition_ids'])<=ids,'operation node has unbound role/condition')
    require(set().union(*(set(node['completion_condition_ids']) for node in nodes))==ids,'source operation graph omits goal conditions')
    require(set(node['family'] for node in nodes)==set(value['components']),'source component graph mismatch')
    require(value['family']=='Mix' or set(value['components'])=={value['family']},'extra source core operation')
    _graph([dict(id=x) for x in ids],goal['order_edges'])
    if native.get('operation_graph'):
        strip=lambda n:{k:v for k,v in n.items() if k!='completion_condition_ids'}
        require([strip(n) for n in nodes]==[strip(n) for n in native['operation_graph']['nodes']] and value['operation_graph']['edges']==native['operation_graph']['edges'],'changed native operation graph')
    return value


def project_catalog(native_catalog,annotations):
    """Return static catalog fields, readiness hints and fail-closed diagnostics.

    `catalog` is an allowlisted fragment of task_space, deliberately excluding
    dynamic families/slots/coverage/history. Candidates are useful for catalog
    inspection; generator projection accepts complete source bindings; admission still requires task measurements.
    """
    require(annotations.get('schema_version')=='native_semantic_annotations_v1' and annotations.get('revision') and annotations.get('source_refs'),'versioned semantic annotation source required')
    native=copy.deepcopy(native_catalog);a=copy.deepcopy(annotations);diagnostics=[];profiles={};profile_bindings={};assets={};asset_bindings={};structures={};structure_profiles={};structure_ready={}
    def diagnostic(code,ref,reason):diagnostics.append(dict(code=code,ref=ref,reason=reason))
    for ref,row in a['profiles'].items():
        try:
            p=copy.deepcopy(row['profile']);_validate('Profile',p);require(p['id']==ref and p['source_refs'],'profile identity/source missing')
            source=_bound(native,row['native_kind'],row['native_ref'],row['native_sha256'])
            if p['kind']=='workspace' and source.get('native_workspace') is not None:
                p.setdefault('parameters',{})['native_workspace']=copy.deepcopy(source['native_workspace'])
            recipe=row.get('domain_recipe',{})
            if p['kind']=='workspace' and recipe.get('kind') in ('source_supported_tabletop_v1','source_supported_workspace_v1'):
                p.setdefault('parameters',{})['source_support']={'workspace_anchor':recipe['certificate'].get('workspace_anchor','workspace.table')}
            if row['native_kind']=='asset':
                p.setdefault('parameters',{})['source_support']={'native_kind':source.get('native_kind'),'preassembled_evidence':bool(source.get('preassembled_evidence'))}
            require(set(p['source_refs'])<=set(source['source_refs']),'profile source differs from native binding')
            require((row['native_kind']=='asset')==(p['kind']=='physical'),'physical profile must bind actual native asset')
            for d in row['parameter_domains']:
                require(d.get('role') and d['source_ref']==ref,'hard domain owner/role missing')
                domain={k:v for k,v in d.items() if k not in ('role','asset_ref')};domain['entity']='annotation_role';_validate('ParameterDomain',domain)
                size=3 if d['field'] in ('position_m','rpy_rad') else 1
                validate_domain(d)
                require(d['field']=='joints' or d['unit']==('rad' if d['field'] in ('rpy_rad','rotation_radius_rad') else 'm'),'hard domain units mismatch')
            require(isinstance(row['locked_constraints'],list) and all(isinstance(x,str) and x for x in row['locked_constraints']),'invalid locked constraints')
            profiles[ref]=p;profile_bindings[ref]=row
        except (ValueError,KeyError,TypeError) as exc:diagnostic('profile_annotation_unavailable',ref,str(exc))
    for mid,source in native['assets'].items():
        try:
            row=a['assets'].get(mid);require(row is not None,'explicit asset semantics missing')
            require(record_sha256(source)==row['native_sha256'],'native asset annotation digest mismatch')
            require(source.get('units')=='m_kg_s' and source.get('source_hashes') and source.get('collision_geometry') is True and source.get('runtime_compatible') is True,'native physical metadata missing')
            for name in [source['native_binding']['body']]+[name for key in ('joints','sites','geoms') for name in source['native_binding'][key]]:_concrete(name,'source_probe')
            s=copy.deepcopy(row['semantics']);require(s['source_ref'] in source['source_refs'],'asset semantic provenance differs from native')
            physical=s['physical_definition_ref'];require(physical in profiles and profiles[physical]['kind']=='physical','asset physical semantic profile missing')
            pb=profile_bindings[physical];require(pb['native_kind']=='asset' and pb['native_ref']==mid,'asset physical profile binds different source')
            parts=[];scalar={j['joint_ref']:j for j in source.get('scalar_joints',[])};declared=[]
            require(len(scalar)==len(source.get('scalar_joints',[])),'duplicate native scalar declaration')
            require(not (source.get('native_kind')=='fixture' and source['native_binding']['joints']) or scalar,'fixed source fixture joints lack explicit scalar declarations')
            for part in s['parts']:
                native_kind=part['native_kind'];name=part['native_ref'];require(native_kind in ('body','joint','site','geom'),'explicit native part binding kind required')
                inventory=[source['native_binding']['body']] if native_kind=='body' else source['native_binding'][{'joint':'joints','site':'sites','geom':'geoms'}[native_kind]]
                require(name in inventory,'semantic part missing from actual native binding');require(part['profile_ref'] in profiles,'part physical profile missing')
                if part['kind'] in ('body','site'):require(native_kind==part['kind'],'semantic body/site kind differs from native binding')
                profile_source=profile_bindings[part['profile_ref']];require(profile_source['native_kind']=='asset' and profile_source['native_ref']==mid and profiles[part['profile_ref']]['kind']=='physical','part profile binds different physical source')
                if part['kind']=='joint':
                    require(native_kind=='joint' and name in scalar and part['name']==name,'joint part must declare exact native scalar name/template')
                    joint=scalar[name];require(joint['joint_type'] in ('slide','hinge') and part.get('unit')==('m' if joint['joint_type']=='slide' else 'rad'),'source scalar joint unit/type mismatch')
                    require(len(joint['limits'])==2 and joint['limits'][0]<joint['limits'][1],'invalid actual source joint limits');declared.append(name)
                elif native_kind=='joint':raise ValueError('scalar joint cannot be hidden under another part kind')
                parts.append({k:part[k] for k in ('name','kind','affordances','profile_ref')})
            require(set(declared)==set(scalar) and len(declared)==len(scalar),'complete semantic source scalar parts required')
            if scalar:require(set(scalar)==set(source['native_binding']['joints']),'untyped native scalar joint binding')
            unique([p['name'] for p in parts],'semantic part')
            ready=_available(source) and all(_available(_bound(native,profile_bindings[ref]['native_kind'],profile_bindings[ref]['native_ref'],profile_bindings[ref]['native_sha256'])) for ref in {physical}|{p['profile_ref'] for p in parts})
            asset={k:s[k] for k in ('source_ref','affordances','physical_definition_ref','native_orientation_rpy_rad','allowed_vary')}
            asset.update(asset_ref=source['asset_ref'],manifest_id=mid,status='buildable' if ready else 'candidate_only',parts=parts);_validate('Asset',asset)
            require(asset['asset_ref'] not in assets,'duplicate native asset identity')
            assets[asset['asset_ref']]=asset;asset_bindings[asset['asset_ref']]=row
        except (ValueError,KeyError,TypeError) as exc:diagnostic('asset_annotation_unavailable',mid,str(exc))
    for sid,source in native['structures'].items():
        try:
            row=a['structures'].get(sid);require(row is not None,'explicit complete structure semantics missing')
            value=_structure(source,row);require(value['structure_id']==sid,'source structure ID changed')
            goal=value['goal_template'];needed=set(row['required_profiles'])|{goal['checker_profile']}|{c['profile_ref'] for c in goal['conditions']}|set(goal['process_constraints'])
            require(needed<=set(profiles),'source structure profile missing')
            required_kinds=[profiles[x]['kind'] for x in row['required_profiles']]
            require(Counter(required_kinds)==Counter(('runtime','workspace','initialization','verification')),'source runtime/layout profile bindings incomplete')
            require(profiles[goal['checker_profile']]['kind']=='checker' and all(profiles[c['profile_ref']]['kind']=='goal' for c in goal['conditions']),'source goal/checker profile kind mismatch')
            structures[sid]=value;structure_profiles[sid]=needed
            all_ready=_available(source) and all(_available(_bound(native,profile_bindings[ref]['native_kind'],profile_bindings[ref]['native_ref'],profile_bindings[ref]['native_sha256'])) for ref in needed)
            for role in value['roles']:
                possible=[x for x in assets.values() if x['status']=='buildable' and set(role['required_affordances'])<=set(x['affordances'])]
                viable=False
                for asset in possible:
                    try:
                        refs=needed|{asset['physical_definition_ref']}|{part['profile_ref'] for part in asset['parts']};domains=[];joint_names=set();name='source_probe'
                        for ref in refs:
                            for d in profile_bindings[ref]['parameter_domains']:
                                if d['role']!=role['role'] or d.get('asset_ref',asset['asset_ref'])!=asset['asset_ref']:continue
                                concrete={k:v for k,v in d.items() if k not in ('role','asset_ref')};concrete['entity']=name
                                if 'joint_ref' in concrete:concrete['joint_ref']=_concrete(concrete['joint_ref'],name)
                                domains.append(concrete)
                        raw=native['assets'][asset['manifest_id']]
                        for part in asset_bindings[asset['asset_ref']]['semantics']['parts']:
                            if part['kind']!='joint':continue
                            joint=next(j for j in raw['scalar_joints'] if j['joint_ref']==part['native_ref']);joint_name=_concrete(part['name'],name);joint_names.add((name,joint_name))
                            domains.append(dict(entity=name,field='joints',joint_ref=joint_name,lower=[joint['limits'][0]],upper=[joint['limits'][1]],unit=part['unit'],source_ref=part['profile_ref']))
                        _intersections(domains,joint_names=joint_names)
                        recipe_available=any(profile_bindings[ref].get('domain_recipe',{}).get('kind') in ('source_supported_tabletop_v1','source_supported_workspace_v1') for ref in refs) and bool(raw.get('measured_source_envelope'))
                        viable=viable or recipe_available or {'position_m','rpy_rad','position_radius_m','rotation_radius_rad'}<={d['field'] for d in domains}
                    except (ValueError,KeyError,TypeError,StopIteration):continue
                all_ready=all_ready and viable
            structure_ready[sid]=bool(all_ready)
        except (ValueError,KeyError,TypeError) as exc:diagnostic('structure_profile_missing' if 'profile' in str(exc) else 'structure_annotation_unavailable',sid,str(exc))
    capabilities={family:('ready' if any(s['family']==family and structure_ready[sid] for sid,s in structures.items()) else 'candidate_only') for family in sorted(FAMILIES)}
    catalog=dict(catalog_revision=a['revision']+'@'+record_sha256(a),assets=[assets[k] for k in sorted(assets)],structures=[structures[k] for k in sorted(structures)],profiles=[profiles[k] for k in sorted(profiles)],retrieved_priors=[])
    return dict(schema_version='catalog_projection_v1',native_catalog_sha256=record_sha256(native),annotation_sha256=record_sha256(a),catalog=catalog,capability_status=capabilities,diagnostics=diagnostics,structure_ready=structure_ready)


def _approved(task,structure,assets,*,structures=None,profiles=None):
    validate_document('task_definition_v1',task)
    ref=task['references'][0];require(ref['structure_id']==structure['structure_id'] and (task['family']==structure['family'] or task.get('composition')),'approved task source mismatch')
    if task.get('composition'):
        from runtime_plugins.tg_generated_env.composition import validate_composition
        validate_composition(task,structures,profiles,assets=assets)
        result={}
        for reference in task['references']:
            for row in reference['role_bindings']:result.setdefault(row['role'],[]).extend(e for e in row['entities'] if e not in result.get(row['role'],[]))
        result['distractor']=[e['id'] for e in task['entities'] if e['role']=='distractor']
        return result
    require(set(ref['source_refs'])<=set(structure['source_refs']),'unbound task source citation')
    roles={r['role']:r for r in structure['roles']};bindings={r['role']:r['entities'] for r in ref['role_bindings']}
    require(set(bindings)==set(roles),'approved role binding incomplete')
    entities={e['id']:e for e in task['entities']}
    grounded=set().union(*(set(x) for x in bindings.values()))
    require(all(e['id'] in grounded or e['role']=='distractor' for e in task['entities']),'approved ungrounded entity')
    for role,bound in bindings.items():
        unique(bound,'bound role entity');r=roles[role]
        require(len(bound)>=r['min_count'] and (r['max_count'] is None or len(bound)<=r['max_count']),'changed source role multiplicity')
        for entity in bound:
            require(re.fullmatch('[a-z][a-z0-9_]*',entity),'unsafe native entity')
            asset=assets[entities[entity]['asset_ref']]
            require(set(r['required_affordances'])<=set(asset['affordances']) and set(entities[entity]['affordance_refs'])<=set(asset['affordances']),'unsupported role affordance')
    def endpoint(value):
        if value is None:return [None]
        head,sep,tail=value.partition('.')
        return [name+(sep+tail if sep else '') for name in bindings.get(head,[head])]
    canonical=lambda x:json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
    expected=[];expanded={}
    goal=structure['goal_template']
    for c in goal['conditions']:
        rows=[canonical(dict(predicate=c['predicate'],subject=s,target=t,profile_ref=c['profile_ref'])) for s,t in itertools.product(endpoint(c['subject']),endpoint(c['target']))]
        expected+=rows;expanded[c['id']]=rows
    actual={c['id']:canonical({k:v for k,v in c.items() if k!='id'}) for c in task['goal']['conditions']}
    require(Counter(expected)==Counter(actual.values()),'changed complete source goal graph')
    require(Counter((actual[a],actual[b]) for a,b in task['goal']['order_edges'])==Counter((a,b) for u,v in goal['order_edges'] for a,b in itertools.product(expanded[u],expanded[v])),'changed source goal order')
    require(task['goal']['mode']==goal['mode'] and task['goal']['checker_profile']==goal['checker_profile'] and set(task['goal']['process_constraints'])==set(goal['process_constraints']),'changed source goal completion/process')
    from task_proposer.source_conditions import require_source_conditions
    require_source_conditions(task,structure)
    for c in task['goal']['conditions']:
        for ep in (c['subject'],c['target']):
            if ep is None or ep.startswith('workspace.'):continue
            entity,sep,part=ep.partition('.');require(entity in entities,'unknown goal entity')
            if sep:require(part in {x['name'] for x in assets[entities[entity]['asset_ref']]['parts']},'undeclared semantic goal part')
    bindings['distractor']=[e['id'] for e in task['entities'] if e['role']=='distractor']
    return bindings


def project_generator_inputs(approved_task,native_catalog,annotations,*,mode='production'):
    """Project one approved task or return explicit skip without repairing it.

    Priors/history/evidence are supplied by the coordinator after projection;
    no raw oracle or Meta data is accepted or forwarded by this function.
    """
    require(mode in ('production','calibration'),'unknown projection mode')
    p=project_catalog(native_catalog,annotations);diagnostics=[];waiting=[]
    def diagnostic(code,ref,reason):
        row=dict(code=code,ref=ref,reason=reason)
        if mode=='calibration' and code=='calibration_unavailable':waiting.append(row)
        else:diagnostics.append(row)
    task=copy.deepcopy(approved_task);assets={a['asset_ref']:a for a in p['catalog']['assets']};structures={s['structure_id']:s for s in p['catalog']['structures']}
    try:
        sid=task['references'][0]['structure_id'];require(sid in structures,'complete bound source structure unavailable')
        structure=structures[sid];bindings=_approved(task,structure,assets,structures=structures,profiles={row['id']:row for row in p['catalog']['profiles']})
        required={task['runtime_profile'],task['verification_profile'],task['scene']['workspace_profile'],task['initialization']['profile_ref'],task['goal']['checker_profile']}|{c['profile_ref'] for c in task['goal']['conditions']}|set(task['goal']['process_constraints'])
        declared=set(annotations['structures'][sid]['required_profiles'])|{structure['goal_template']['checker_profile']}|{c['profile_ref'] for c in structure['goal_template']['conditions']}|set(structure['goal_template']['process_constraints'])
        if task.get('composition'):
            declared=set()
            for reference in task['references']:
                source=structures[reference['structure_id']]
                declared|=set(annotations['structures'][reference['structure_id']]['required_profiles'])|{source['goal_template']['checker_profile']}|{c['profile_ref'] for c in source['goal_template']['conditions']}|set(source['goal_template']['process_constraints'])
            require(required<=declared,'approved task changed bound profile versions')
        else:require(required==declared,'approved task changed bound profile versions')
        selected={e['asset_ref']:assets[e['asset_ref']] for e in task['entities']}
        for asset in selected.values():
            required.add(asset['physical_definition_ref']);required|={part['profile_ref'] for part in asset['parts']}
            require(asset['status']=='buildable','native asset or physical profiles unavailable')
        for reference in task['references']:
            require(_available(native_catalog['structures'][reference['structure_id']]),'source structure disabled')
        public_profiles={row['id']:row for row in p['catalog']['profiles']}
        wrappers={}
        for ref in sorted(required):
            row=annotations['profiles'][ref];source=_bound(native_catalog,row['native_kind'],row['native_ref'],row['native_sha256'])
            require(_available(source),'native profile disabled')
            domains=[]
            for d in row['parameter_domains']:
                if d['role'] not in bindings:continue
                for entity in bindings[d['role']]:
                    e=next(e for e in task['entities'] if e['id']==entity)
                    if d.get('asset_ref',e['asset_ref'])!=e['asset_ref']:continue
                    concrete={k:copy.deepcopy(v) for k,v in d.items() if k not in ('role','asset_ref')};concrete['entity']=entity
                    if 'joint_ref' in concrete:concrete['joint_ref']=_concrete(concrete['joint_ref'],entity)
                    domains.append(concrete)
            wrappers[ref]=dict(profile=copy.deepcopy(public_profiles[ref]),parameter_domains=domains,locked_constraints=copy.deepcopy(row['locked_constraints']))
            if row['profile']['kind']=='workspace' and source.get('native_workspace') is not None:
                wrappers[ref]['profile'].setdefault('parameters',{})['native_workspace']=copy.deepcopy(source['native_workspace'])
        for ref,wrapper in wrappers.items():
            recipe=annotations['profiles'][ref].get('domain_recipe')
            if recipe:
                require(recipe['kind'] in ('source_supported_tabletop_v1','source_supported_workspace_v1'),'unknown source domain recipe')
                from .source_domains import layout_domains
                sources={a['asset_ref']:a for a in native_catalog['assets'].values()}
                wrapper['parameter_domains']+=layout_domains(task,sources,recipe['certificate'],ref)
        joint_names=set()
        for entity in task['entities']:
            name=entity['id'];asset=selected[entity['asset_ref']];source=native_catalog['assets'][asset['manifest_id']];annotation=annotations['assets'][asset['manifest_id']]['semantics']
            for part in annotation['parts']:
                if part['kind']!='joint':continue
                joint=next(j for j in source['scalar_joints'] if j['joint_ref']==part['native_ref']);ref=part['profile_ref']
                concrete_joint=_concrete(part['name'],name);joint_names.add((name,concrete_joint))
                wrappers[ref]['parameter_domains'].append(dict(entity=name,field='joints',joint_ref=concrete_joint,lower=[joint['limits'][0]],upper=[joint['limits'][1]],unit=part['unit'],source_ref=ref))
            for field in ('position_m','rpy_rad','position_radius_m','rotation_radius_rad'):
                if not any(d['entity']==name and d['field']==field for w in wrappers.values() for d in w['parameter_domains']):diagnostic('hard_domain_missing',name+'.'+field,'no explicit source-backed hard domain; resolved point values are not allowed-domain evidence')
        _intersections([d for w in wrappers.values() for d in w['parameter_domains']],joint_names=joint_names)
        inputs=dict(schema_version='generator_inputs_v1',example_only=False,approved_task=task,asset_catalog=list(selected.values()),profiles=list(wrappers.values()),benchmark_priors=[],generated_priors=[],build_constraints=['Exact source structure, manifest and numerical profile versions remain locked.'])
        validate_document('generator_inputs_v1',inputs)
    except (ValueError,KeyError,TypeError,IndexError,StopIteration) as exc:diagnostic('projection_unavailable',task.get('task_id','unknown'),str(exc));inputs=None
    return dict(status='skip' if diagnostics else 'projected',generator_inputs=None if diagnostics else inputs,diagnostics=diagnostics,catalog_revision=p['catalog']['catalog_revision'],projection_mode=mode,calibration_required=(mode=='calibration'),production_admissible=False,production_buildable=(mode=='production' and not diagnostics),task_verification_required=True,calibration_diagnostics=waiting)
