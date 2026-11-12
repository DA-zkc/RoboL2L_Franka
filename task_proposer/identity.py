"""Exact structural fingerprints, independent of task labels and sampling seed IDs."""
from collections import defaultdict
import hashlib
import itertools
import json
import math
from .contracts import require


def canonical(value):
    def numeric(x):
        if isinstance(x,dict):return {k:numeric(v) for k,v in x.items()}
        if isinstance(x,list):return [numeric(v) for v in x]
        if type(x) is float and math.isfinite(x) and x.is_integer():return int(x)
        return x
    return json.dumps(numeric(value),sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)


def _digest(value):return hashlib.sha256(canonical(value).encode()).hexdigest()


def _assignments(groups, prefix):
    groups=[sorted(v) for _,v in sorted(groups.items())]
    for choices in itertools.product(*(itertools.permutations(g) for g in groups)):
        yield {old:f'{prefix}{i}' for i,old in enumerate(itertools.chain.from_iterable(choices))}


def _entity_assignments(definition,groups,aliases):
    """Exact labeling with assigned-neighbor refinement across asset groups.

    Independent permutations of paired object/container groups cause factorial
    cross products. Once a group is labeled, neighbor signatures canonically
    split later groups. Unresolved symmetry is still searched, never rejected
    using an arbitrary object-count limit or collapsed to a false identity.
    """
    # Preserve all previously supported fingerprints and frozen dedup keys.
    if math.prod(math.factorial(len(values)) for values in groups.values())<=40320:
        yield from _assignments(groups,'entity-')
        return
    ordered=[sorted(values) for _,values in sorted(groups.items())]
    edges=[]
    for c in definition['goal']['conditions']:
        if c['target'] is not None:
            target,_,part=c['target'].partition('.')
            edges.append((c['subject'],target,canonical(['goal',c['predicate'],part,aliases.get(c['profile_ref'],c['profile_ref'])])))
    for r in definition['scene']['relations']:
        subject,_,sp=r['subject'].partition('.');target,_,tp=r['target'].partition('.')
        edges.append((subject,target,canonical(['scene',r['kind'],sp,tp])))
    def visit(index,names,offset):
        if index==len(ordered):
            yield names;return
        partitions=defaultdict(list)
        for entity in ordered[index]:
            signature=sorted([(label,'out',names[b]) for a,b,label in edges if a==entity and b in names]+[(label,'in',names[a]) for a,b,label in edges if b==entity and a in names])
            partitions[canonical(signature)].append(entity)
        chunks=[v for _,v in sorted(partitions.items())]
        for choices in itertools.product(*(itertools.permutations(v) for v in chunks)):
            extra={entity:f'entity-{offset+i}' for i,entity in enumerate(itertools.chain.from_iterable(choices))}
            yield from visit(index+1,dict(names,**extra),offset+len(ordered[index]))
    yield from visit(0,{},0)


def task_identity(definition, resolved=None, *, aliases=None, parameters_fixed=False):
    """Aliases must come from the version-locked catalog, never model output.

    Proposal identity detects repeated intent; it is not an exact physical task
    while layout values remain unresolved. The compiler supplies resolved input
    and hash/version-qualified manifests before database exact deduplication.
    """
    aliases=aliases or {}
    def ref(x):return aliases.get(x,x)
    groups=defaultdict(list)
    for e in definition['entities']:
        groups[canonical([ref(e['asset_ref']),e['role'],sorted(e['affordance_refs'])])].append(e['id'])
    require(sum(len(v) for v in groups.values())==len({e['id'] for e in definition['entities']}),'duplicate identity entity')
    proposals=[];builds=[]
    for names in _entity_assignments(definition,groups,aliases):
        def binding(value):
            if value is None:return None
            head,sep,tail=value.partition('.')
            return names.get(head,head)+(sep+tail if sep else '')
        entities=sorted([dict(id=names[e['id']],asset_ref=ref(e['asset_ref']),role=e['role'],
                              affordance_refs=sorted(ref(x) for x in e['affordance_refs'])) for e in definition['entities']],key=canonical)
        refs=[]
        for r in definition['references']:
            refs.append(dict(structure_id=ref(r['structure_id']),role_bindings=sorted([
                dict(role=x['role'],entities=sorted(names[i] for i in x['entities'])) for x in r['role_bindings']],key=canonical)))
        goal=definition['goal'];conditions={};cg=defaultdict(list)
        for c in goal['conditions']:
            value=dict(predicate=c['predicate'],subject=binding(c['subject']),target=binding(c['target']),profile_ref=ref(c['profile_ref']))
            conditions[c['id']]=value;cg[canonical(value)].append(c['id'])
        for cnames in _assignments(cg,'condition-'):
            core=dict(family=definition['family'],entities=entities,
                primary_structure=refs[0],scene=dict(workspace_profile=ref(definition['scene']['workspace_profile']),
                    relations=sorted([dict(kind=r['kind'],subject=binding(r['subject']),target=binding(r['target'])) for r in definition['scene']['relations']],key=canonical)),
                initialization=dict(profile_ref=ref(definition['initialization']['profile_ref']),
                    allowed_vary=sorted(definition['initialization']['allowed_vary']),
                    required_initial_conditions=sorted(binding(x) for x in definition['initialization']['required_initial_conditions'])),
                goal=dict(mode=goal['mode'],conditions=sorted([dict(id=cnames[c],**v) for c,v in conditions.items()],key=canonical),
                    order_edges=sorted([cnames[a],cnames[b]] for a,b in goal['order_edges']),
                    process_constraints=sorted(ref(x) for x in goal['process_constraints']),checker_profile=ref(goal['checker_profile'])),
                runtime_profile=ref(definition['runtime_profile']),verification_profile=ref(definition['verification_profile']))
            if definition.get('composition'):
                composition=definition['composition']
                stages={s['stage_id']:dict(family=s['family'],condition_ids=sorted(cnames[c] for c in s['condition_ids']),source_structure_id=ref(s['source_structure_id']),source_operation_id=s['source_operation_id'],role_bindings=sorted([dict(role=r['role'],entities=sorted(names[e] for e in r['entities'])) for r in s['role_bindings']],key=canonical)) for s in composition['stages']}
                core['composition']=dict(schema_version=composition['schema_version'],stages=sorted(stages.values(),key=canonical),dependencies=sorted([dict(before=stages[d['before']],after=stages[d['after']]) for d in composition['dependencies']],key=canonical))
            proposals.append(canonical(core))
            if resolved is not None:
                init=[]
                for p in resolved['initialization_parameters']:
                    init.append({**p,'entity':names[p['entity']],'joints':sorted(p['joints'],key=canonical)})
                builds.append(canonical(dict(definition=core,
                    asset_bindings=sorted([dict(entity=names[b['entity']],asset_ref=ref(b['asset_ref']),manifest_id=ref(b['manifest_id'])) for b in resolved['asset_bindings']],key=canonical),
                    initialization_parameters=sorted(init,key=canonical),
                    runtime_profile=ref(resolved['runtime_profile']),checker_profile=ref(resolved['checker_profile']),
                    verification_profile=ref(resolved['verification_profile']),
                    **({'workspace_parameters':resolved['workspace_parameters']} if 'workspace_parameters' in resolved else {}))))
    proposal=hashlib.sha256(min(proposals).encode()).hexdigest()
    physical=hashlib.sha256(min(builds).encode()).hexdigest() if builds else None
    return dict(proposal_fingerprint=proposal,resolved_fingerprint=physical,
                exact_fingerprint=physical or (proposal if parameters_fixed else None))
