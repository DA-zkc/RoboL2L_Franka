"""Four-stage model inbox/outbox. Only deterministic code advances its artifacts."""
from contextlib import contextmanager
import copy
import fcntl
import hashlib
from pathlib import Path
from .artifacts import file_ref, read_ref, seal, publish
from .bindings import validate_resolution, validate_task_bindings
from .contracts import parse_json, require, render_prompt, validate_document, output_schema, unique
from .identity import canonical, task_identity
from .scheduler import allocate_slots

KINDS=dict(coverage='coverage_v1',propose='batch_v1',review='review_v1',resolve='generator_result_v1')


class ProposalPipeline:
    def __init__(self,root,model_config,*,allow_examples=False,binding_mode='production'):
        require(binding_mode in ('production','calibration'),'unknown pipeline binding mode')
        self.binding_mode=binding_mode
        self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.objects=self.root/'objects';self.model_config=file_ref(model_config)
        self.allow_examples=allow_examples

    @contextmanager
    def _lock(self):
        with (self.root/'coordinator.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            try:yield
            finally:fcntl.flock(lock,fcntl.LOCK_UN)

    def _named(self,path,value):
        ref=seal(self.objects,value);raw=read_ref(ref,json_value=False)
        publish(path,raw)
        return value

    def _validate(self,kind,value):return validate_document(kind,value,allow_examples=self.allow_examples)

    def _prepare(self,stage,payload):
        if self.binding_mode=='calibration':payload=dict(payload,binding_mode=self.binding_mode)
        data=payload.get('snapshot');inputs=payload.get('generator_inputs')
        schema=copy.deepcopy(output_schema(KINDS[stage]))
        evidence_ids=sorted(e['id'] for e in data['feedback_summaries']['evidence_registry']) if data else []
        if data:
            for definition in schema['$defs'].values():
                refs=definition.get('properties',{}).get('evidence_refs')
                if refs is not None:
                    refs['items']={'type':'string','enum':evidence_ids} if evidence_ids else False
        if data:
            for definition in schema['$defs'].values():
                props=definition.get('properties',{})
                if 'snapshot_id' in props:props['snapshot_id']={'const':data['snapshot_id']}
                if stage=='coverage' and 'gap_id' in props:
                    ids=[g['gap_id'] for g in data['feedback_summaries']['gap_candidates']]
                    props['gap_id']={'type':'string','enum':ids} if ids else False
                if stage in ('propose','review') and 'batch_id' in props:
                    props['batch_id']={'const':payload['batch_id'] if stage=='propose' else payload['batch']['batch_id']}
                if stage in ('propose','review') and 'slot_id' in props:
                    slots=data['task_space']['slots'] if stage=='propose' else payload['batch']['proposals']
                    props['slot_id']={'enum':[r['slot_id'] for r in slots]}
        if stage=='propose':
            from .source_conditions import bind_condition_schema
            bind_condition_schema(schema,data['task_space']['structures'])
        fields={'OUTPUT_SCHEMA':schema,'EXAMPLE_ONLY':(data or inputs)['example_only']}
        fields['ALLOWED_EVIDENCE_IDS']=evidence_ids
        if data:
            fields.update({k.upper():data[k] for k in ('research_contract','task_space','ac_experiences','feedback_summaries','task_history')})
            fields['SNAPSHOT_ID']=data['snapshot_id']
        if stage=='propose':fields.update(BATCH_ID=payload['batch_id'],GAP_ANALYSIS=payload['coverage'])
        if stage=='review':fields.update(PROPOSED_BATCH=payload['batch'],VALIDATION_FINDINGS=payload['findings'],PROPOSAL_CORRECTIONS=payload.get('proposal_corrections',[]))
        if stage=='resolve':
            fields.update({k.upper():v for k,v in inputs.items() if k not in ('schema_version','example_only')})
            fields['LAYOUT_HISTORY']=payload.get('layout_history',[])
        prompt_text=render_prompt(stage,fields)
        if self.binding_mode=='calibration':
            prompt_text='Trusted orchestrator binding mode: calibration. Define and review source-backed candidates, including candidate_only sources. Missing measured calibration is a downstream calibration dependency, not a semantic rejection. Preserve every source, semantic and hard-domain check; do not claim production admission or invent calibration evidence.\n\n'+prompt_text
        prompt=seal(self.objects,prompt_text,suffix='.txt')
        schema_ref=seal(self.objects,schema);input_ref=seal(self.objects,payload)
        key=hashlib.sha256(canonical([stage,input_ref['sha256'],prompt['sha256'],self.model_config['sha256']]).encode()).hexdigest()
        request=dict(schema_version='llm_request_v1',request_id=key,stage=stage,
            snapshot_ref=seal(self.objects,data or inputs),input_ref=input_ref,prompt=prompt,
            output_schema_ref=schema_ref,model_config_ref=self.model_config,
            output_path=str(self.root/(key+'.response.json')))
        return self._named(self.root/(key+'.request.json'),request)

    def _request(self,request_id):
        require(len(request_id)==64 and all(c in '0123456789abcdef' for c in request_id),'invalid request ID')
        r=parse_json((self.root/(request_id+'.request.json')).read_bytes())
        require(r['request_id']==request_id,'request ID mismatch')
        expected=hashlib.sha256(canonical([r['stage'],r['input_ref']['sha256'],r['prompt']['sha256'],r['model_config_ref']['sha256']]).encode()).hexdigest()
        require(request_id==expected,'request identity mismatch')
        for key in ('snapshot_ref','input_ref','prompt','output_schema_ref'):
            read_ref(r[key],self.root,json_value=False)
        read_ref(r['model_config_ref'],json_value=False)
        require(r['model_config_ref']==self.model_config,'model configuration changed')
        return r,read_ref(r['input_ref'],self.root)

    @classmethod
    def from_request(cls,path,*,allow_examples=False):
        """Restore mode only from the hash-checked immutable request payload."""
        path=Path(path);request=parse_json(path.read_bytes())
        payload=read_ref(request['input_ref'],path.parent)
        pipeline=cls(path.parent,request['model_config_ref']['path'],allow_examples=allow_examples,
                     binding_mode=payload.get('binding_mode','production'))
        validated,_=pipeline._request(request['request_id'])
        require(validated==request,'request file differs from canonical request')
        return pipeline

    def start(self,snapshot,batch_id):
        self._validate('proposer_inputs_v1',snapshot)
        with self._lock():return self._prepare('coverage',dict(snapshot=snapshot,batch_id=batch_id))

    def accept(self,request_id,raw_response,provider_receipt=None,*,correction_audit_ref=None):
        with self._lock():
            request,payload=self._request(request_id)
            value=parse_json(raw_response);self._validate(KINDS[request['stage']],value)
            response_path=self.root/(request_id+'.response.json')
            raw_ref=seal(self.objects,raw_response,suffix='.txt')
            if response_path.exists():
                previous=parse_json(response_path.read_bytes())
                require(previous['raw_response_ref']==raw_ref,'request already consumed with different response')
                if correction_audit_ref is not None:
                    require(previous.get('correction_audit_ref')==correction_audit_ref,'changed correction audit')
                correction_audit_ref=previous.get('correction_audit_ref')
            if correction_audit_ref is not None:
                audit=read_ref(correction_audit_ref,self.root)
                require(audit['request_id']==request_id and 1<=len(audit['attempts'])<=3,'invalid correction audit')
                attempts=[read_ref(ref,self.root) for ref in audit['attempts']]
                require(all(a['request_id']==request_id for a in attempts),'correction audit request mismatch')
                require(attempts[-1]['raw_response']==raw_ref,'correction audit final response mismatch')
                corrections=[]
                for attempt in attempts[:-1]:
                    corrections.append(dict(attempt=attempt['attempt'],issues=attempt['issues'],
                        original_response=read_ref(attempt['raw_response'],self.root,json_value=False).decode()))
                payload=dict(payload,proposal_corrections=corrections)
            # Validate before sealing a response as consumed; a malformed model
            # reply can be corrected, while valid consumed replies are immutable.
            result=self._advance(request,payload,value)
            if not response_path.exists():
                if provider_receipt is not None:read_ref(provider_receipt,json_value=False)
                self._named(response_path,dict(request_id=request_id,raw_response_ref=raw_ref,provider_receipt_ref=provider_receipt,**(dict(correction_audit_ref=correction_audit_ref) if correction_audit_ref else {})))
            return result

    def _advance(self,request,p,value):
        require(p.get('binding_mode','production')==self.binding_mode,'persisted request binding mode changed')
        stage=request['stage'];s=p.get('snapshot')
        evidence={e['id'] for e in s['feedback_summaries']['evidence_registry']} if s else set()
        if stage=='coverage':
            require(value['snapshot_id']==s['snapshot_id'],'stale snapshot response')
            history={g['gap_id']:g for g in s['feedback_summaries']['gap_candidates']}
            unique([g['gap_id'] for g in value['gaps']],'analysis gap')
            for g in value['gaps']:
                require(g['gap_id'] in history,'invented gap')
                original=history[g['gap_id']]
                require(all(g[k]==original[k] for k in ('family','purpose')),'changed gap binding')
                require(g['learning_question_code'] in original['allowed_question_codes'],'unregistered question code')
                require(set(g['evidence_refs'])<=evidence,'unknown analysis evidence')
            allocation=allocate_slots(s,value['gaps'],mode=self.binding_mode)
            if allocation['status']!='allocated':return dict(status=allocation['status'],allocation=allocation,requests=[])
            data=copy.deepcopy(s);data['task_space']['slots']=allocation['slots']
            next_request=self._prepare('propose',dict(snapshot=data,batch_id=p['batch_id'],coverage=value))
            return dict(status='awaiting_model',requests=[next_request])
        if stage=='propose':
            require(value['batch_id']==p['batch_id'] and value['snapshot_id']==s['snapshot_id'],'stale batch or snapshot')
            slots={x['slot_id']:x for x in s['task_space']['slots']}
            require({x['slot_id'] for x in value['proposals']}==set(slots),'proposal does not match binding slots')
            findings={}
            for row in value['proposals']:
                if row['status']=='unsupported':findings[row['slot_id']]=row['reason_codes'];continue
                try:
                    require(row['task']['task_id'] not in {t['task_id'] for t in s['task_history']['tasks']},'task ID already exists')
                    validate_task_bindings(row['task'],s,slots[row['slot_id']],mode=self.binding_mode)
                except ValueError as exc:findings[row['slot_id']]=[str(exc)]
            r=self._prepare('review',dict(snapshot=s,batch=value,findings=findings,**(dict(proposal_corrections=p['proposal_corrections']) if p.get('proposal_corrections') else {})))
            return dict(status='awaiting_model',requests=[r],deterministic_rejections=sorted(findings))
        if stage=='review':
            require(value['batch_id']==p['batch']['batch_id'],'review changed batch')
            rows={x['slot_id']:x for x in p['batch']['proposals']}
            unique([r['slot_id'] for r in value['task_results']],'review slot')
            require({r['slot_id'] for r in value['task_results']}==set(rows),'incomplete review')
            accepted=[];skipped=[]
            for r in value['task_results']:
                require(set(r['evidence_refs'])<=evidence,'unknown review evidence')
                require(r['decision']!='accept' or not r['reason_codes'],'accept has rejection reasons')
                if r['decision']=='accept' and r['slot_id'] not in p['findings'] and rows[r['slot_id']]['task'] is not None:
                    accepted.append(rows[r['slot_id']]['task'])
                else:skipped.append(r['slot_id'])
            return dict(status='awaiting_generator_inputs' if accepted else 'skipped',approved_tasks=accepted,skipped_slots=skipped,requests=[])
        self._validate('generator_inputs_v1',p['generator_inputs'])
        require(value['task_id']==p['generator_inputs']['approved_task']['task_id'],'generator changed task ID')
        validate_resolution(value,p['generator_inputs'],mode=self.binding_mode)
        if value['config'] is not None:
            identity=task_identity(value['config']['definition'],value['config'])
            previous={t['resolved_fingerprint'] for t in p['task_history']}
            previous.update(task_identity(t['config']['definition'],t['config'])['resolved_fingerprint'] for t in p.get('layout_history',[]))
            require(identity['resolved_fingerprint'] not in previous,
                    'exact duplicate resolved task')
        return dict(status='skipped' if value['status']=='skip' else 'awaiting_compile',
                    result=seal(self.objects,value),requests=[])

    def resolve(self,review_request_id,inputs,*,layout_history=()):
        self._validate('generator_inputs_v1',inputs)
        with self._lock():
            request,payload=self._request(review_request_id)
            require(request['stage']=='review','generator requires completed review')
            response=parse_json((self.root/(review_request_id+'.response.json')).read_bytes())
            raw=read_ref(response['raw_response_ref'],self.root,json_value=False)
            approved=self._advance(request,payload,parse_json(raw))['approved_tasks']
            require(inputs['approved_task'] in approved,'generator task was not approved')
            source=payload['snapshot']['task_space']
            require(all(a in source['assets'] for a in inputs['asset_catalog']),'generator catalog changed snapshot assets')
            require(all(p['profile'] in source['profiles'] for p in inputs['profiles']),'generator profiles changed snapshot')
            return self._prepare('resolve',dict(generator_inputs=inputs,review_request_id=review_request_id,
                                               task_history=payload['snapshot']['task_history']['tasks'],layout_history=list(layout_history)))
