"""Read original loop summaries without changing its AC selection or records."""
import copy
import hashlib
from pathlib import Path
from .contracts import parse_json, require


def _read_ref(store, ref):
    path=Path(ref['path'])
    require(not path.is_symlink() and path.resolve().is_relative_to(Path(store.root).resolve()),
            'summary reference escapes the loop store')
    raw=path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == ref['sha256'], 'summary hash mismatch')
    return parse_json(raw)


def _metric(value, evidence_ref):
    require(value['final_trials'] == 15 and value['status'] in ('solved','budget_exhausted'),
            'incomplete terminal metric')
    result={key:value[key] for key in ('status','final_successes','final_trials',
                                      'solve_iterations','learning_iterations','full_version_limit')}
    require(type(result['final_successes']) is int and 0 <= result['final_successes'] <= 15,
            'invalid success count')
    result['evidence_ref']=evidence_ref
    return result


def read_noncanonical_failures(store,branches):
    """Verified round-level failures only when canonical guided is unavailable.

    These facts can justify an unscored question, never a task success average.
    An admitted branch is represented by its canonical winner instead.
    """
    admitted={entry['branch'] for entry in store.library()}
    facts=[]
    for branch,identity in sorted(branches.items()):
        if branch in admitted:continue
        state=store.status(branch)
        require(state['phase']!='accepted','accepted branch admission is missing; retry snapshot')
        for record in state['rounds']:
            if 'verdict' not in record:continue
            eid=f'round:{branch}:{record["number"]}'
            metric=_metric(_read_ref(store,record['verdict'])['guided'],eid)
            if metric['final_successes']<14:
                facts.append(dict(task_id=identity['task_id'],family=identity['family'],perspective='guided',evidence_ref=eid))
    return facts


def read_loop_snapshot(store, task_mapping, *, journal=None):
    """task_mapping contains five input blocks plus branches[inner_id]={task_id,family}.

    Only mapped tasks belong to this outer curriculum. Caller freezes its catalog,
    queue/history snapshot and branch mapping before invoking this reader.
    """
    result=copy.deepcopy({k:v for k,v in task_mapping.items() if k != 'branches'})
    require(result.get('example_only') is True or journal is not None,
            'production evidence requires a persistent outer journal')
    mapping=task_mapping['branches']
    ids=[m['task_id'] for m in mapping.values()]
    require(len(ids) == len(set(ids)), 'one outer task cannot be counted as two branches')
    admissions={entry['branch']:entry for entry in store.library() if entry['branch'] in mapping}
    feedback=result['feedback_summaries']
    feedback['task_results']=[]
    feedback['family_metrics']=[]
    feedback['evidence_registry']=[]
    # Existing gap history is owned by the outer event reducer, not inferred from V.
    result['ac_experiences']=[]
    active=[]
    def evidence(identifier, kind, summary, artifact=None):
        fact={'id':identifier,'kind':kind,'summary':summary,'artifact':artifact}
        # In example-only offline calls use a stable sentinel. Production assigns
        # the first-observed event sequence once, outside the unchanged loop.
        fact=journal.record_evidence(fact) if journal is not None else dict(fact,seq=0)
        feedback['evidence_registry'].append(fact)
    for branch, identity in sorted(mapping.items()):
        state=store.status(branch)
        ended=state['phase'] in ('accepted','discarded')
        admission=admissions.get(branch)
        require(state['phase'] != 'accepted' or admission is not None,
                'accepted branch has no final library entry; retry snapshot')
        if not ended:
            active.append(branch)
        baseline=None;guided=None;round_refs=[]
        verdicts={}
        for record in state['rounds']:
            if 'verdict' not in record:
                continue
            verdict=_read_ref(store,record['verdict'])
            verdicts[record['number']]=verdict
            eid=f'round:{branch}:{record["number"]}'
            round_refs.append(eid)
            evidence(eid,'round',
                     f'Noncanonical round {record["number"]}: decision={verdict["decision"]}; '
                     f'guided={verdict["guided"]["final_successes"]}/15',record['verdict'])
            if ended and baseline is None:
                eid=f'metric:{branch}:baseline'
                baseline=_metric(verdict['baseline'],eid)
                evidence(eid,'metric',f'Terminal baseline {baseline["final_successes"]}/15',record['verdict'])
        if admission:
            require('admission' in state and _read_ref(store,state['admission']) == admission,
                    'final admission artifact does not match library entry')
            winner=admission['round']
            require(winner in verdicts, 'admitted winner is absent from verified branch rounds')
            require(ended, 'final admission exists for an unfinished branch')
            eid=f'metric:{branch}:guided'
            guided=_metric(verdicts[winner]['guided'],eid)
            evidence(eid,'metric',f'Admitted winner guided {guided["final_successes"]}/15',admission['verdict'])
            aid=f'admission:{branch}'
            evidence(aid,'admission','Final library admission; within-task claim only',state['admission'])
            guidance=admission['guidance']
            result['ac_experiences'].append({
                'id':f'ac:{branch}:{winner}','task_id':identity['task_id'],'family':identity['family'],
                'strategic':guidance['strategic'],'tactical':guidance['tactical'],
                'limitations':['Within-task evidence only'],'applicability':[],
                'counterexamples':[],'unresolved_questions':[],
                'verification_status':'finally_admitted','final_admission':True,'evidence_refs':[aid]})
        for record in state['rounds']:
            if 'candidate' not in record or (admission and record['number']==admission['round']):continue
            candidate=_read_ref(store,record['candidate'])
            guidance=candidate['guidance']
            eid=f'candidate:{branch}:{record["number"]}'
            evidence(eid,'round',f'Sealed task-level AC candidate from round {record["number"]}',record['candidate'])
            verdict=verdicts.get(record['number'])
            status=('no_admission' if ended else 'round_accepted' if verdict and verdict['decision']=='ACCEPT'
                    else 'round_adjust' if verdict and verdict['decision']=='ADJUST' else 'unverified')
            result['ac_experiences'].append(dict(id=f'ac:{branch}:{record["number"]}',
                task_id=identity['task_id'],family=identity['family'],strategic=guidance['strategic'],tactical=guidance['tactical'],
                limitations=['Not a final admitted winner; no cross-task causal claim'],applicability=[],counterexamples=[],
                unresolved_questions=[],verification_status=status,final_admission=False,evidence_refs=[eid]))
        feedback['task_results'].append({
            'task_id':identity['task_id'],'family':identity['family'],'ended':ended,
            'baseline_final':baseline,'guided_final':guided,
            'guided_missing_reason':None if guided else 'canonical_result_unavailable' if ended else 'learning_in_progress',
            'admitted':bool(admission),'round_evidence_refs':round_refs})
    for family in result['task_space']['families']:
        admitted=[b for b,entry in admissions.items() if mapping[b]['family'] == family['family']]
        family['covered']=bool(admitted)
        family['coverage_evidence_refs']=[f'admission:{b}' for b in admitted]
        for perspective in ('baseline','guided'):
            rows=[r for r in feedback['task_results'] if r['family']==family['family'] and r['ended']]
            available=[r for r in rows if r[perspective+'_final'] is not None]
            feedback['family_metrics'].append({
                'family':family['family'],'perspective':perspective,'n':len(available),
                'mean_success':sum(r[perspective+'_final']['final_successes']/15 for r in available)/len(available) if available else None,
                'task_ids':[r['task_id'] for r in available],
                'missing_task_ids':[r['task_id'] for r in rows if r[perspective+'_final'] is None]})
    result['task_space']['slots']=[]
    result['task_history']['active_branch_ids']=active
    # Old unresolved gaps keep their original evidence registry; the gap reducer
    # must refresh them against this snapshot before model dispatch.
    feedback['gap_candidates']=[]
    return result
