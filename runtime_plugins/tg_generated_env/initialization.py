"""Source relation binding and seed-local observations of explicit world poses.

Resolved coordinates remain authoritative. No goal/layout repair or object
teleport is performed to force a relation true; false observations reject seeds.
"""
import copy
from task_proposer.contracts import require, _dag


class UnsupportedInitialRelation(ValueError):
    """A known physical relation needs a generator revision, not a native retry."""
    def __init__(self,message,relation):
        super().__init__(message)
        self.relation=copy.deepcopy(relation)


def validate_initial_relations(relations,assets,*,workspace_anchor='workspace.table'):
    from .parts import target_state_name
    entities={a['entity']:a for a in assets};edges=[]
    for relation in relations:
        kind=relation['kind'];subject=relation['subject'];target=relation['target']
        require(subject in entities,'initial relation subject must be a bound entity')
        if kind=='preassembled':
            raise UnsupportedInitialRelation('initial relation adapter unavailable: preassembled',relation)
        require(kind in ('on','inside','fixed_to'),'initial relation adapter unavailable: '+kind)
        require(target!=subject,'self initial relation')
        if target.startswith('workspace.'):
            require(target==workspace_anchor and (kind in ('on','fixed_to') if target=='workspace.table' else kind=='fixed_to'),'initial workspace relation adapter unavailable')
        else:
            require(target.split('.')[0] in entities,'initial relation target missing')
            target_state_name(target,assets)
            edges.append((subject,target.split('.')[0]))
        if kind=='fixed_to' and not (target==workspace_anchor and entities[subject].get('native_kind')=='fixture'):
            raise UnsupportedInitialRelation('fixed_to requires an actual fixed source fixture; dynamic attachment adapter unavailable',relation)
    _dag(list(entities),edges)
    return copy.deepcopy(relations)


def observe_initial_relations(relations,query):
    """query reads real source states; no synthetic geometry or pose correction."""
    return [dict(relation=copy.deepcopy(r),satisfied=bool(query(r['kind'],r['subject'],r['target']))) for r in relations]


def observe_workspace_support(model,data,subject_geoms,table_geom):
    """Actual upward contact with the arena support, without object-state fiction.

    This records an initial relation only. Stability/force adequacy and forbidden
    penetration are separately checked by the native verifier.
    """
    for contact in data.contact[:data.ncon]:
        a,b=int(contact.geom1),int(contact.geom2)
        if a==table_geom and b in subject_geoms:sign=1.
        elif b==table_geom and a in subject_geoms:sign=-1.
        else:continue
        if float(contact.dist)<=0 and sign*float(contact.frame[2])>0:return True
    return False
