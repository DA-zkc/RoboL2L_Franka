"""Bounded correction of completed model replies; never retry unknown calls."""
import copy
import hashlib
from .artifacts import read_ref, seal
from .contracts import parse_json, validate_document
from .identity import canonical
from .pipeline import KINDS
from .source_conditions import source_condition_issue
from .source_support import proposal_support_issue


def reply_issues(request, payload, text, *, allow_examples=False, binding_mode="production"):
    """Validate model-owned data only. Trusted request/storage errors propagate."""
    try:
        value=parse_json(text)
        validate_document(KINDS[request['stage']],value,allow_examples=allow_examples)
    except (ValueError, TypeError, KeyError) as exc:
        return [dict(code='invalid_response_contract',detail=str(exc)[:4000])]
    snapshot=payload.get('snapshot')
    issues=[]
    if snapshot:
        allowed={e['id'] for e in snapshot['feedback_summaries']['evidence_registry']}
        def visit(node,path):
            if isinstance(node,dict):
                for key,item in node.items():
                    if key=='evidence_refs' and isinstance(item,list):
                        unknown=sorted(set(item)-allowed)
                        if unknown:issues.append(dict(code='unknown_feedback_evidence',path=path+'/'+key,unknown=unknown,allowed=sorted(allowed)))
                    else:visit(item,path+'/'+key)
            elif isinstance(node,list):
                for i,item in enumerate(node):visit(item,path+'/'+str(i))
        visit(value,'')
    stage=request['stage']
    if stage=='coverage':
        if value['snapshot_id']!=snapshot['snapshot_id']:
            issues.append(dict(code='stale_snapshot',required=snapshot['snapshot_id']))
        gaps={g['gap_id']:g for g in snapshot['feedback_summaries']['gap_candidates']}
        seen=set()
        for gap in value['gaps']:
            source=gaps.get(gap['gap_id'])
            if source is None:
                issues.append(dict(code='unknown_gap',unknown=gap['gap_id'],allowed=[dict(gap_id=g['gap_id'],family=g['family'],purpose=g['purpose'],allowed_question_codes=g['allowed_question_codes']) for g in gaps.values()]))
            else:
                if any(gap[k]!=source[k] for k in ('family','purpose')):
                    issues.append(dict(code='changed_gap_binding',gap_id=gap['gap_id'],family=source['family'],purpose=source['purpose']))
                if gap['learning_question_code'] not in source['allowed_question_codes']:
                    issues.append(dict(code='unregistered_question_code',gap_id=gap['gap_id'],allowed=source['allowed_question_codes']))
            if gap['gap_id'] in seen:issues.append(dict(code='duplicate_gap',gap_id=gap['gap_id']))
            seen.add(gap['gap_id'])
    if stage=='review':
        expected={r['slot_id'] for r in payload['batch']['proposals']}
        slots=[r['slot_id'] for r in value['task_results']]
        if set(slots)!=expected or len(slots)!=len(set(slots)):
            issues.append(dict(code='invalid_review_slots',required=sorted(expected)))
        if value['batch_id']!=payload['batch']['batch_id']:
            issues.append(dict(code='changed_review_batch',required=payload['batch']['batch_id']))
        for row in value['task_results']:
            if row['decision']=='accept' and row['reason_codes']:
                issues.append(dict(code='accept_has_rejection_reasons',slot_id=row['slot_id']))
    if stage=='propose':
        if value['batch_id']!=payload['batch_id'] or value['snapshot_id']!=snapshot['snapshot_id']:
            issues.append(dict(code='stale_batch_or_snapshot',batch_id=payload['batch_id'],snapshot_id=snapshot['snapshot_id']))
        if {r['slot_id'] for r in value['proposals']}!={r['slot_id'] for r in snapshot['task_space']['slots']}:
            issues.append(dict(code='changed_proposal_slots',required=[r['slot_id'] for r in snapshot['task_space']['slots']]))
    if stage=='resolve':
        from .bindings import validate_resolution
        inputs=payload['generator_inputs']
        if value['task_id']!=inputs['approved_task']['task_id']:
            issues.append(dict(code='changed_resolved_task_id',required=inputs['approved_task']['task_id']))
        try:validate_resolution(value,inputs,mode=binding_mode)
        except (ValueError,KeyError,TypeError) as error:
            issues.append(dict(code='invalid_resolution_binding',detail=str(error)))
    if request['stage']=='propose':
        assets={a['asset_ref']:a for a in snapshot['task_space']['assets']}
        structures={s['structure_id']:s for s in snapshot['task_space']['structures']}
        for row in value['proposals']:
            if row['task'] is None:continue
            issue=source_condition_issue(row['task'],structures)
            if issue:issues.append(dict(issue,slot_id=row['slot_id']))
            support=proposal_support_issue(row['task'],snapshot['task_space'])
            if support:issues.append(dict(support,slot_id=row['slot_id']))
            for entity in row['task']['entities']:
                asset=assets.get(entity['asset_ref'])
                if asset is None:continue  # Semantic binding rejection remains authoritative.
                unknown=sorted(set(entity['affordance_refs'])-set(asset['affordances']))
                if unknown:issues.append(dict(code='unknown_asset_affordance',slot_id=row['slot_id'],entity=entity['id'],asset_ref=entity['asset_ref'],unknown=unknown,allowed=asset['affordances']))
    return issues


def protected_task(task):
    value=copy.deepcopy(task)
    value.get('initialization',{}).pop('required_initial_conditions',None)
    value.get('learning_intent',{}).pop('evidence_refs',None)
    for key in ('layout_intent','relations'):value.get('scene',{}).pop(key,None)
    for entity in value.get('entities',[]):entity.pop('affordance_refs',None)
    return value


def execute_corrected(pipeline, request, payload, driver):
    request_id=request['request_id']
    accepted=pipeline.root/(request_id+'.response.json')
    failure=pipeline.root/(request_id+'.failure.json')
    if accepted.exists():
        response=parse_json(accepted.read_bytes())
        return pipeline.accept(request_id,read_ref(response['raw_response_ref'],pipeline.root,json_value=False).decode(),response['provider_receipt_ref'])
    if failure.exists():
        failed=parse_json(failure.read_bytes())
        if failed['request_id']!=request_id:raise ValueError('failure request mismatch')
        for ref in failed['attempts']:read_ref(ref,pipeline.root)
        return failed
    base=read_ref(request['prompt'],pipeline.root,json_value=False).decode()
    prompt=base;call_id=request_id;attempts=[];review_decisions={};proposal_originals={}
    for attempt in range(3):
        # Driver caches completed replies; an attempt without a result blocks.
        response=driver.call(prompt,call_id)
        issues=reply_issues(request,payload,response['text'],allow_examples=pipeline.allow_examples,binding_mode=pipeline.binding_mode)
        try:value=parse_json(response['text'])
        except ValueError:value=None
        if request['stage']=='propose' and isinstance(value,dict):
            proposals=value.get('proposals',[])
            for row in proposals if isinstance(proposals,list) else []:
                if not isinstance(row,dict) or not isinstance(row.get('task'),dict):continue
                slot=row.get('slot_id');task=row['task']
                if not isinstance(slot,str):continue
                try:validate_document('task_definition_v1',task,allow_examples=pipeline.allow_examples)
                except (ValueError,TypeError,KeyError):continue
                if slot not in proposal_originals:proposal_originals[slot]=copy.deepcopy(task)
                if protected_task(task)!=protected_task(proposal_originals[slot]):
                    issues.append(dict(code='proposal_correction_changed_task',slot_id=slot,
                                       detail='Preserve task identity, source, composition mode, entities, goals and profiles; do not evade reference or condition checks.'))
        if request['stage']=='review' and isinstance(value,dict):
            rows=value.get('task_results',[])
            if isinstance(rows,list):
                for row in rows:
                    if not isinstance(row,dict) or not isinstance(row.get('slot_id'),str):continue
                    if row.get('decision') not in ('accept','reject','unsupported'):continue
                    reasons=row.get('reason_codes')
                    if not isinstance(reasons,list) or not all(isinstance(x,str) for x in reasons):continue
                    if row['decision']=='accept' and reasons:continue
                    slot=row['slot_id'];decision=(row['decision'],reasons)
                    if slot not in review_decisions:review_decisions[slot]=copy.deepcopy(decision)
                    elif decision!=review_decisions[slot]:
                        issues.append(dict(code='changed_semantic_decision',slot_id=slot,required=review_decisions[slot]))
        audit=seal(pipeline.objects,dict(request_id=request_id,attempt=attempt,call_id=call_id,
            prompt=seal(pipeline.objects,prompt,suffix='.txt'),raw_response=seal(pipeline.objects,response['text'],suffix='.txt'),
            provider_receipt=response['receipt'],issues=issues))
        attempts.append(audit)
        if not issues:
            audit_ref=seal(pipeline.objects,dict(request_id=request_id,attempts=attempts)) if len(attempts)>1 else None
            return pipeline.accept(request_id,response['text'],response['receipt'],**(dict(correction_audit_ref=audit_ref) if audit_ref else {}))
        if attempt==2:
            return pipeline._named(failure,dict(status='model_corrections_exhausted',request_id=request_id,stage=request['stage'],attempts=attempts,issues=issues))
        feedback=dict(previous_response=response['text'],validation_issues=issues,correction_number=attempt+1)
        prompt=base+'\n\nCOMPLETED RESPONSE CORRECTION\n'+canonical(feedback)+'''\nCorrect only the reported contract/reference errors and return the complete JSON. Preserve task semantics, slot bindings, source constraints and goals. For source_initial_conditions_mismatch, the field accepts exactly the supplied source identifiers, not explanatory prose. Do not silently discard real requirements: keep their meaning in existing supported scene relations or description for semantic review; if unsupported return unsupported. The reviewer receives the original proposal and correction history. Do not change source, composition mode, assets, goal or task identity to evade this check. For invalid_resolution_binding, preserve the approved definition exactly and satisfy all supplied hard domains and citations. status=resolved requires diagnostics=[] and remains unverified; pending native verification is not a resolution failure. If a real unsupported binding or contradiction prevents resolution, return status=skip with config=null and actionable diagnostics. Do not erase a real blocker to claim resolution. Asset affordances must come from that asset's listed allowed values. Preserve every review decision and reason_codes; a semantic rejection is final and must not be changed to acceptance. Do not claim physical or seed verification has occurred. This is a correction of a known completed reply, not a retry of an unknown request.\n'''
        call_id=hashlib.sha256(canonical([request_id,'correction',attempt+1,hashlib.sha256(prompt.encode()).hexdigest()]).encode()).hexdigest()
