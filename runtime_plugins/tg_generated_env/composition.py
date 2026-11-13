"""Mix may only instantiate the complete trusted source operation/goal graph."""
from runtime_plugins.tg_generated_env.profile_binding import condition_profile
from task_proposer.contracts import require,_dag
from .articulated import MECHANISMS

from task_generator.capabilities import PREDICATE_FAMILIES
PREDICATE_FAMILY = PREDICATE_FAMILIES


def condition_family(condition,profiles):
    if condition['predicate']=='joint_in_state':
        mechanism=condition_profile(profiles,condition).get('mechanism')
        families=[family for family,(kind,_) in MECHANISMS.items() if kind==mechanism]
        require(len(families)==1,'unresolved source scalar mechanism family')
        return families[0]
    require(condition['predicate'] in PREDICATE_FAMILY,'unsupported source event/native leaf implementation')
    return PREDICATE_FAMILY[condition['predicate']]


def validate_mix_graph(task,structure,profiles):
    require(structure.get('source_refs'),'Mix primary whole-task source missing')
    graph=structure.get('operation_graph',{});nodes=graph.get('nodes',[])
    ids=[node['id'] for node in nodes];_dag(ids,graph.get('edges',[]))
    source=structure.get('native_goal_nodes',[])
    require({node['id'] for node in source}==set(ids) and len(source)==len(nodes),'complete source native goal-node mapping required')
    require(task['goal']['mode']==structure.get('goal_mode'),'Mix source goal mode changed')
    roles={row['role']:row['entities'] for row in task['references'][0]['role_bindings']}
    conditions=task['goal']['conditions'];require(len(conditions)==len(source),'Mix omitted/added source operation core')
    mapped={};result={};used=set()
    for node in source:
        subject=roles.get(node['subject_role'],[]);require(len(subject)==1,'Mix source role multiplicity requires explicit source node expansion')
        target_role=node.get('target_role');target=roles.get(target_role,[]) if target_role else []
        require(target_role is None or len(target)==1,'Mix source target role binding missing')
        workspace=node.get('target_workspace_region')
        if workspace is not None:
            require(isinstance(workspace,str) and bool(workspace) and '.' not in workspace and target_role is None and not node.get('target_part'),'Mix ambiguous source workspace target')
        def matches(c):
            if c['id'] in used or c['predicate']!=node['predicate'] or c['subject']!=subject[0]:return False
            if workspace is not None:return c['target']=='workspace.'+workspace
            if target_role:
                return c['target']==target[0]+('.'+node['target_part'] if node.get('target_part') else '')
            if node.get('target_part'):return c['target']==subject[0]+'.'+node['target_part']
            return c['target'] is None
        candidates=[c for c in conditions if matches(c)];require(len(candidates)==1,'Mix source role/part/predicate graph changed')
        condition=candidates[0];family=condition_family(condition,profiles)
        original=next(item for item in nodes if item['id']==node['id'])
        require(family==original['family'],'Mix source operation family changed')
        require({node['subject_role']}|({target_role} if target_role else set())<=set(original['roles']),'Mix operation source role mapping changed')
        mapped[node['id']]=condition['id'];used.add(condition['id']);result[condition['id']]=family
    require(len(set(result.values()))>=2,'Mix requires distinct source-grounded operation families')
    edges=structure.get('goal_order_edges');require(edges is not None,'Mix source goal-order declaration missing')
    _dag(ids,edges)
    expected={(mapped[a],mapped[b]) for a,b in edges};actual={tuple(edge) for edge in task['goal']['order_edges']}
    require(actual==expected,'Mix source goal order changed')
    return result


def validate_composition(task,structures,profiles,*,assets=None):
    """Validate explicit stage instances against their cited source operations.

    Pairing is supplied by condition IDs, never a Cartesian product. Source
    edges between retained stages remain dependencies; omitted stages are not
    silently reinstated. Physical state compatibility is a verifier obligation.
    """
    composition=task['composition']
    require(composition['schema_version']=='task_composition_v1','unsupported composition version')
    stages=[]
    for row in composition['stages']:
        matching=[i for i,r in enumerate(task['references']) if r['structure_id']==row['source_structure_id'] and r['role_bindings']==row['role_bindings']]
        require(len(matching)==1,'composition stage must have an unambiguous source reference and role binding')
        require(row['change_reason'].strip(),'composition change reason missing')
        stages.append(dict(id=row['stage_id'],reference_index=matching[0],source_node_id=row['source_operation_id'],condition_ids=row['condition_ids'],family=row['family']))
    ids=[n['id'] for n in stages]
    dependency_edges=[[d['before'],d['after']] for d in composition['dependencies']]
    _dag(ids,dependency_edges)
    bases={ref for r in task['references'] for ref in r['source_refs']}
    bases|={ref for p in profiles.values() for key in ('source_refs','geometry_refs') for ref in p.get(key,[]) if isinstance(ref,str)}
    require(all(d['basis_ref'] in bases for d in composition['dependencies']),'composition dependency lacks source/geometry basis')
    conditions={c['id']:c for c in task['goal']['conditions']};assigned=[];result={};instances={}
    for stage in stages:
        index=stage['reference_index'];require(0<=index<len(task['references']),'unknown composition reference')
        reference=task['references'][index];structure=structures[reference['structure_id']]
        require(reference['source_refs'] and set(reference['source_refs'])<=set(structure['source_refs']),'composition source citation mismatch')
        nodes={n['id']:n for n in structure['operation_graph']['nodes']}
        require(stage['source_node_id'] in nodes,'unknown composition source node')
        source_node=nodes[stage['source_node_id']];roles={r['role']:r['entities'] for r in reference['role_bindings']}
        entities={e['id']:e for e in task['entities']}
        require(all(e in entities for bound in roles.values() for e in bound),'composition unknown entity')
        if assets is not None:
            for role in structure['roles']:
                if role['role'] not in source_node['roles']:continue
                bound=roles.get(role['role'],[])
                limits=structure.get('quantity_policy',{}).get('hard_role_counts',{}).get(role['role'],dict(min=role['min_count'],max=None))
                require(len(bound)>=limits['min'] and (limits['max'] is None or len(bound)<=limits['max']),'composition hard role count violated')
                require(all(set(role['required_affordances'])<=set(assets[entities[e]['asset_ref']]['affordances']) for e in bound),'composition missing required affordance')
        require(set(source_node['roles'])<=set(roles),'composition source role missing')
        if 'native_goal_nodes' in structure:
            templates=[n for n in structure['native_goal_nodes'] if n['id']==stage['source_node_id']]
            def matches(c,t):
                if c['predicate']!=t['predicate'] or c['subject'] not in roles[t['subject_role']]:return False
                if t.get('target_workspace_region'):targets=['workspace.'+t['target_workspace_region']]
                elif t.get('target_role'):targets=[e+('.'+t['target_part'] if t.get('target_part') else '') for e in roles[t['target_role']]]
                elif t.get('target_part'):targets=[c['subject']+'.'+t['target_part']]
                else:targets=[None]
                return c['target'] in targets
        else:
            templates=[c for c in structure['goal_template']['conditions'] if c['id'] in source_node['completion_condition_ids']]
            def matches(c,t):
                def endpoints(value):
                    if value is None:return [None]
                    head,sep,part=value.partition('.')
                    return [e+(sep+part if sep else '') for e in roles.get(head,[head])]
                return c['predicate']==t['predicate'] and c['profile_ref']==t['profile_ref'] and c['subject'] in endpoints(t['subject']) and c['target'] in endpoints(t['target'])
        require(templates,'source stage lacks goal semantics')
        covered=set()
        for cid in stage['condition_ids']:
            require(cid in conditions,'composition condition missing')
            c=conditions[cid];matching=[i for i,t in enumerate(templates) if matches(c,t)]
            require(matching,'composition changed source role/part/predicate')
            covered.update(matching)
            family=source_node['family'] if assets is not None and c['predicate']=='joint_in_state' else condition_family(c,profiles)
            require(family==source_node['family']==stage['family'],'composition changed operation family')
            assigned.append(cid);result[cid]=family
        require(covered==set(range(len(templates))),'composition omitted part of source operation')
        instances.setdefault((index,stage['source_node_id']),[]).append(stage['id'])
    require(len(assigned)==len(set(assigned)) and set(assigned)==set(conditions),'composition must bind each condition once')
    require(len(set(result.values()))>=2 if task['family']=='Mix' else set(result.values())=={task['family']},'composition crosses declared family')
    for index,reference in enumerate(task['references']):
        source=structures[reference['structure_id']]
        maximum=source.get('generation_limits',{}).get('max_conditions')
        count=sum(len(stage['condition_ids']) for stage in stages if stage['reference_index']==index)
        require(maximum is None or count<=maximum,'composition exceeds actual native condition limit')
    edges={tuple(e) for e in dependency_edges}
    for index,reference in enumerate(task['references']):
        source=structures[reference['structure_id']]
        for left,right in source['operation_graph']['edges']:
            for a in instances.get((index,left),[]):
                for b in instances.get((index,right),[]):
                    require((a,b) in edges,'composition omitted retained source dependency')
    return result
