"""Reduce immutable loop facts into stable curriculum gaps; no loop policy changes."""
import copy
import hashlib
import json
from .contracts import require


def gap_key(family, purpose, perspective='none', condition_refs=()):
    key=[family,purpose] if purpose=='coverage' else [family,purpose,perspective,sorted(set(condition_refs))]
    return 'gap:'+hashlib.sha256(json.dumps(key,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def reduce_gaps(snapshot, task_conditions, previous=(), *, noncanonical_failures=()):
    """task_conditions is an outer-owned projection of frozen structural conditions.

    Evidence.seq must be its persisted ingestion sequence, never the current poll
    sequence. Replaying the same facts cannot create new learning opportunities.
    A terminal response closes only its explicitly targeted, same-condition gap.
    """
    gaps={g['gap_id']:copy.deepcopy(g) for g in previous}
    evidence={e['id']:e for e in snapshot['feedback_summaries']['evidence_registry']}
    history={t['task_id']:t for t in snapshot['task_history']['tasks']}
    now=snapshot['task_history']['snapshot_seq']

    def get(family,purpose,perspective,conditions,seq):
        key=gap_key(family,purpose,perspective,conditions)
        if key not in gaps:
            gaps[key]=dict(gap_id=key,family=family,purpose=purpose,perspective=perspective,
                condition_refs=sorted(set(conditions)),resolution_evidence_refs=[],
                allowed_question_codes=['L1'] if purpose=='coverage' else ['L2','L3'] if purpose=='success' else ['L5','L6'],
                evidence_refs=[],first_seen_seq=seq,last_evidence_seq=seq,last_response_seq=None,state='open')
        g=gaps[key]
        require(gap_key(g['family'],g['purpose'],g['perspective'],g['condition_refs'])==key,'gap key does not match conditions')
        return g

    for f in snapshot['task_space']['families']:
        key=gap_key(f['family'],'coverage')
        g=get(f['family'],'coverage','none',['family:'+f['family']],gaps.get(key,{}).get('first_seen_seq',now))
        if f['covered']:
            refs=f['coverage_evidence_refs']
            require(refs and all(r in evidence and evidence[r]['kind']=='admission' for r in refs),
                    'coverage requires final admission evidence')
            g.update(state='resolved',resolution_evidence_refs=sorted(refs),
                     last_evidence_seq=max(evidence[r]['seq'] for r in refs))
        elif g['state']=='resolved':
            raise ValueError('final coverage disappeared; inconsistent snapshot')

    facts=[]
    for row in snapshot['feedback_summaries']['task_results']:
        if not row['ended']:continue
        for side in ('baseline','guided'):
            m=row[side+'_final']
            if m is None:continue
            require(row['task_id'] in task_conditions and task_conditions[row['task_id']],
                    'frozen task condition references are required')
            require(m['evidence_ref'] in evidence,'metric evidence is missing')
            require(m['final_trials']==15 and m['status'] in ('solved','budget_exhausted'),'nonterminal metric')
            facts.append((evidence[m['evidence_ref']]['seq'],m['evidence_ref'],row,side,m))
    for row in noncanonical_failures:
        require(row['perspective']=='guided' and row['task_id'] in task_conditions and task_conditions[row['task_id']],
                'noncanonical failure needs frozen task conditions')
        eid=row['evidence_ref']
        require(eid in evidence and evidence[eid]['kind']=='round','noncanonical failure requires verified round evidence')
        facts.append((evidence[eid]['seq'],eid,row,'guided',None))
    for seq,eid,row,side,m in sorted(facts,key=lambda item:(item[0],item[1])):
        conditions=task_conditions[row['task_id']]
        key=gap_key(row['family'],'success',side,conditions)
        if m is None or m['final_successes']<14:
            g=get(row['family'],'success',side,conditions,seq)
            # Replaying an older low score must not undo a later resolution.
            if seq>=g['last_evidence_seq']:
                if g['state']=='resolved':g['resolution_evidence_refs']=[]
                g['state']='responded' if g['last_response_seq'] is not None and seq<=g['last_response_seq'] else 'open'
                g['last_evidence_seq']=seq
            g['evidence_refs']=sorted(set(g['evidence_refs'])|{eid})
        else:
            g=gaps.get(key);response=history.get(row['task_id'],{})
            if (g and response.get('purpose')=='success' and response.get('gap_id')==key
                    and response['proposal_seq']>g['first_seen_seq'] and seq>=g['last_evidence_seq']):
                g.update(state='resolved',last_evidence_seq=seq,resolution_evidence_refs=[eid])
            eff=get(row['family'],'efficiency_transfer',side,conditions,seq)
            eff['evidence_refs']=sorted(set(eff['evidence_refs'])|{eid})
            eff['last_evidence_seq']=max(seq,eff['last_evidence_seq'])
            eff['state']='responded' if eff['last_response_seq'] is not None and seq<=eff['last_response_seq'] else 'open'
    return sorted(gaps.values(),key=lambda g:g['gap_id'])
