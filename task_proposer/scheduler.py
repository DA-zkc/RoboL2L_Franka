"""Deterministic outer allocation. No model score can replace measured results."""
from fractions import Fraction
from .contracts import require


def allocate_slots(snapshot, gaps, *, mode='production'):
    require(mode in ('production','calibration'),'unknown allocation mode')
    allowed={'ready','candidate_only'} if mode=='calibration' else {'ready'}
    families = {f['family']: f for f in snapshot['task_space']['families']}
    history = {g['gap_id']: g for g in snapshot['feedback_summaries']['gap_candidates']}
    results = snapshot['feedback_summaries']['task_results']
    choices = []
    for gap in gaps:
        require(gap['gap_id'] in history, 'analysis invented a gap')
        state = history[gap['gap_id']]
        require(all(gap[k] == state[k] for k in ('family','purpose')), 'analysis changed a binding gap')
    # Coverage analysis annotates questions; omission cannot veto measured gaps.
    for gap in history.values():
        state = gap
        f = families[gap['family']]
        if f['capability_status'] not in allowed or state['state'] == 'resolved':
            continue
        perspective = state['perspective']
        metrics = [r[perspective + '_final'] for r in results
                   if perspective in ('baseline','guided') and r['family'] == f['family']
                   and r['ended'] and r[perspective + '_final'] is not None]
        supported = [m for m in metrics if m['evidence_ref'] in state['evidence_refs']]
        if gap['purpose'] == 'efficiency_transfer' and supported:
            exhausted = [m for m in supported if m['status'] == 'budget_exhausted']
            metric = min(exhausted,key=lambda m:m['final_successes']) if exhausted else max(supported,key=lambda m:m['solve_iterations'])
        else:
            metric = min(supported, key=lambda m: m['final_successes']) if supported else None
        mean = sum((Fraction(m['final_successes'],15) for m in metrics), Fraction(0))/len(metrics) if metrics else Fraction(1)
        last = f['last_selected_seq'] if f['last_selected_seq'] is not None else -1
        new = state['last_response_seq'] is None or state['last_evidence_seq'] > state['last_response_seq']
        if gap['purpose'] == 'coverage':
            if f['covered']:
                continue
            score = (0, not new, f['pending_count'], f['coverage_proposal_count'], last, f['family'])
        elif gap['purpose'] == 'success':
            if metric and metric['final_successes'] >= 14:
                continue
            score = (1, 0 if perspective == 'guided' else 1, metric is None,
                     Fraction(metric['final_successes'],15) if metric else Fraction(1),
                     mean, not new, last, f['family'])
        else:
            if metric is not None and metric['status'] == 'budget_exhausted':
                rank, detail = 0, metric['final_successes']
            elif metric is not None and metric['status'] == 'solved':
                rank, detail = 1, -metric['solve_iterations']
            else:
                rank, detail = 2, 0
            score = (2, rank, detail, not new, last, f['family'])
        choices.append((score,gap))
    selected = []
    used = set()
    for _, gap in sorted(choices, key=lambda row: (row[0], row[1]['gap_id'])):
        if gap['family'] not in used:
            used.add(gap['family'])
            selected.append({'slot_id':f'slot-{len(selected)+1}', **{k:gap[k] for k in ('family','purpose','gap_id')}})
        if len(selected) == 3:
            return {'status':'allocated','slots':selected,'blocked_family_ids':[],'reason_codes':[]}
    return {'status':'waiting_for_task_space','slots':[],
            'blocked_family_ids':sorted(f['family'] for f in families.values() if f['capability_status'] not in allowed),
            'reason_codes':['fewer_than_three_supported_distinct_families']}
