"""Public three-proposal bridge around the unchanged native and original runners.

Snapshot/plan commands are CPU-only. Model, native and original-loop steps are
separate explicit commands; no acceptance configuration substitutes for a model
proposal. Outer code has its own immutable version, distinct from calibrated
native child code.
"""
import copy
import json
from pathlib import Path
from task_proposer.artifacts import read_ref,file_ref,seal
from task_proposer.contracts import require,validate_document,FAMILIES


def build_business_snapshot(coordinator,original,native_catalog,annotations,*,research_contract,branches,task_conditions,capacity,task_summaries=None):
    from .proposal_inputs import source_parameter_annotations
    from .catalog_projection import project_catalog
    from .capabilities import BASE_PREDICATES
    from runtime_plugins.tg_generated_env.articulated import MECHANISMS
    require(capacity.get('snapshot_id') and type(capacity.get('available_slots')) is int and capacity['available_slots']>=0 and capacity.get('expires_at',0)>coordinator.store.clock(),'fresh actual runner capacity snapshot required')
    projection=project_catalog(native_catalog,source_parameter_annotations(native_catalog,annotations))
    require(not projection['diagnostics'],'public source catalog projection is incomplete')
    cores={f:(BASE_PREDICATES[f]+(':'+MECHANISMS[f][0] if f in MECHANISMS else '')) for f in BASE_PREDICATES}
    cores['Mix']='composition_of_multiple_native_operation_families'
    families=[dict(family=f,core=cores[f],forbidden_other_cores=[] if f=='Mix' else [cores[g] for g in sorted(BASE_PREDICATES) if g!=f],capability_status=projection['capability_status'][f],covered=False,coverage_evidence_refs=[],pending_count=0,coverage_proposal_count=0,last_selected_seq=None) for f in sorted(FAMILIES)]
    with coordinator.store.transaction() as db:
        failures=[r['task_id']+': '+r['reason'] for r in db.execute("SELECT task_id,reason FROM tasks WHERE state='skipped' AND reason IS NOT NULL ORDER BY updated_seq,task_id")]
    template=dict(schema_version='proposer_inputs_v1',example_only=False,snapshot_id='awaiting_actual_journal_projection',research_contract=copy.deepcopy(research_contract),task_space=dict(projection['catalog'],families=families,slots=[]),ac_experiences=[],feedback_summaries=dict(task_results=[],family_metrics=[],evidence_registry=[],generation_failures=failures,gap_candidates=[]),task_history=dict(snapshot_seq=0,tasks=[],queued_task_ids=[],active_branch_ids=[],runner_available_slots=capacity['available_slots'],unhanded_count=0,external_worker_limit=3,unhanded_limit=6))
    # The original reader and persistent journal replace all dynamic defaults;
    # no test/example document or hand-written success metric is imported.
    result=coordinator.snapshot(original,template,branches,task_conditions)
    if task_summaries:
        from task_proposer.identity import canonical
        import hashlib
        for row in result['task_history']['tasks']:
            if row['task_id'] in task_summaries:row['condition_summary']=task_summaries[row['task_id']]
        result['snapshot_id']='business-structural-projection'
        result['snapshot_id']='outer-'+hashlib.sha256(canonical(result).encode()).hexdigest()
    validate_document('proposer_inputs_v1',result)
    return result


def business_feedback_bindings(store,original,root,branches,task_conditions):
    """Map only this outer journal's actual handed-off frozen tasks.

    No family is inferred from unrelated branch names. Frozen structural
    identity ignores task/entity relabeling and resolved numeric layout, while
    retaining selected structures, counts, geometry profiles and goal relations.
    """
    from task_proposer.queue import DeliveryQueue
    from task_proposer.identity import canonical,task_identity
    branches=copy.deepcopy(branches);conditions=copy.deepcopy(task_conditions);summaries={}
    with store.transaction() as db:
        rows=[dict(row) for row in db.execute("SELECT d.payload,t.task_id,t.family,t.state FROM deliveries d JOIN tasks t ON json_extract(d.payload,'$.bundle.document.task_id')=t.task_id ORDER BY t.task_id")]
    for row in rows:
        payload=json.loads(row['payload'])
        if payload.get('handoff') is None:continue
        require(row['state'] in ('delivering','delivered'),'handed-off task has inconsistent outer state')
        record=payload['bundle'];envelope=DeliveryQueue._envelope(record);doc=envelope.revalidate();facts=envelope.frozen.revalidate()
        receipt=read_ref(payload['handoff']['receipt'],root);branch=doc['branch_id'];tid=row['task_id']
        require(receipt['delivery_id']==doc['delivery_id'] and receipt['branch_id']==branch and receipt['frozen_task']==envelope.frozen.index_ref,'feedback handoff receipt identity mismatch')
        require(facts['task_id']==doc['task_id']==tid and row['family']==doc['semantic_family']==facts['config']['definition']['family'],'feedback task/family mismatch')
        state=original.status(branch)
        with original.transaction() as db:
            saved=db.execute('SELECT config FROM branches WHERE id=?',(branch,)).fetchone()
        require(saved is not None,'feedback original branch is missing')
        original_config=json.loads(saved[0])
        require(original_config['family']==facts['family'] and original_config['context']==read_ref(doc['context'],root),'feedback original branch differs from actual delivered task')
        require(state['branch']==branch and state['family']==facts['family']['id'] and state['source_task_id']==facts['family']['source_task_id'],'feedback original branch identity mismatch')
        identity=dict(task_id=tid,family=row['family'])
        require(branch not in branches or branches[branch]==identity,'feedback branch mapping conflict')
        definition=facts['config']['definition'];refs=['semantic-condition-v1:'+task_identity(definition)['proposal_fingerprint']]
        require(tid not in conditions or conditions[tid]==refs,'feedback condition mapping conflict')
        branches[branch]=identity;conditions[tid]=refs
        summaries[tid]=canonical(dict({key:definition[key] for key in ('family','references','entities','scene','initialization','goal','composition','learning_intent') if key in definition},layout=dict(initialization_parameters=facts['config']['initialization_parameters'],workspace_parameters=facts['config'].get('workspace_parameters',{})),scope='Public resolved layout and task conditions; not private oracle state'))
    require(len({value['task_id'] for value in branches.values()})==len(branches),'feedback task mapped to multiple branches')
    return branches,conditions,summaries


def _build_runtime_identity(build_ref,root):
    from .qualification import verify_build_tree
    from .native_worker import verify_runtime
    build=verify_build_tree(build_ref,root)
    lock=verify_runtime(read_ref(build['runtime_lock'],root)['proof_native_compile_runtime'],root)
    return {key:(lock[key]['sha256'] if isinstance(lock[key],dict) else lock[key]) for key in ('python_sha256','code_manifest','sdk_lock','helper_script','child_script')}


def _verify_prepared_origin(prepared,build,build_ref,root):
    from .native_worker import verify_runtime
    from .native_verifier import validate_execution_origins
    request=prepared['request'];execution=prepared['execution']
    proof=read_ref(build['runtime_lock'],root)['proof_native_compile_runtime'];lock=verify_runtime(proof,root)
    require(lock['mode']=='production' and request['operation']=='prepare_inputs' and request['collection_mode']=='production','actual production input-definition producer required')
    require(request['build_manifest']==build_ref and request['config']==build['config'] and request['task_id']==build['task_id'] and request['runtime_lock']==proof,'prepared producer belongs to another build/config')
    script=file_ref(Path(lock['code_manifest']['path']).parent/'task_generator/native_verifier_child.py')
    require(execution['script']==script and execution['runtime_lock']==proof and execution['python']==file_ref(lock['python']),'prepared producer runtime/interpreter/source changed')
    validate_execution_origins(execution['origins'],lock)
    require(prepared['status']=='input_definitions_prepared','input definitions must not assert admission')
    source=read_ref(prepared['source_derivation'],root)
    require(source['protocol']==request['protocol'] and source['provenance']['runtime_lock']==proof and source['provenance']['seed']==prepared['preflight_seed'],'native input derivation protocol/entry changed')


def bind_proposed_policy(build_ref,prepared_ref,calibrated_policy_refs,artifact_root,*,registration_closure=None,evaluation_campaign=None,selection_rng_seed=None,excluded_seeds=()):
    """Bind this task's actual prepared inputs, without a development campaign.

    Legacy policies supply operational settings only. Their calibration results,
    controls and task/global reports are never reused as task admission evidence.
    """
    root=Path(artifact_root).resolve();build=read_ref(build_ref,root);config=read_ref(build['config'],root)
    prepared=read_ref(prepared_ref,root);draft=read_ref(prepared['profile'],root);controls=read_ref(prepared['goal_controls'],root);derivation=read_ref(prepared['source_derivation'],root)
    require(derivation['build_manifest']==build_ref,'proposed native source derivation/build mismatch')
    require(controls['config_hash']==build['config']['sha256'] and controls['profile']==prepared['profile'],'proposed control/config binding mismatch')
    require(draft['id']==config['verification_profile'],'proposed profile/config identity mismatch')
    _build_runtime_identity(build_ref,root);_verify_prepared_origin(prepared,build,build_ref,root)
    legacy=read_ref(calibrated_policy_refs[0],root) if calibrated_policy_refs else {}
    registration_closure=registration_closure or legacy.get('registration_closure')
    evaluation_campaign=evaluation_campaign or legacy.get('evaluation_campaign')
    if selection_rng_seed is None:selection_rng_seed=legacy.get('selection_rng_seed')
    require(registration_closure is not None and evaluation_campaign is not None and type(selection_rng_seed) is int,'task verification registration/evaluation/selection settings required')
    read_ref(registration_closure,root);campaign=read_ref(evaluation_campaign,root);evaluation=campaign['unseen_seeds']
    require(isinstance(evaluation,list) and evaluation and all(type(seed) is int and seed>=0 for seed in evaluation) and len(evaluation)==len(set(evaluation)),'explicit unique original evaluation seeds required')
    excluded=sorted(set([prepared['preflight_seed'],*excluded_seeds]))
    require(all(type(seed) is int and seed>=0 for seed in excluded) and not set(excluded)&set(evaluation),'preparatory/excluded seeds overlap original evaluation')
    contract=seal(root/'business-task-contracts',dict(schema_version='task_verification_contract_v1',task_id=build['task_id'],build_manifest=build_ref,config=build['config'],prepared_inputs=prepared_ref,profile=prepared['profile'],goal_controls=prepared['goal_controls'],source_derivation=prepared['source_derivation'],registration_closure=registration_closure,evaluation_campaign=evaluation_campaign,selection_rng_seed=selection_rng_seed,excluded_seeds=excluded,excluded_eval_seeds=evaluation,scope='per_task_environment_verification_not_development_calibration',qualified=False))
    policy=seal(root/'business-policies',dict(schema_version='task_verification_policy_v1',profile=prepared['profile'],goal_controls=prepared['goal_controls'],preflight_seed=prepared['preflight_seed'],registration_closure=registration_closure,evaluation_campaign=evaluation_campaign,selection_rng_seed=selection_rng_seed,excluded_seeds=excluded,excluded_eval_seeds=evaluation,task_verification_contract=contract,source_build=build_ref))
    return dict(status='bound',policy_ref=policy,build_manifest=build_ref,prepared_inputs=prepared_ref,qualified=False)


class BusinessNativeCallbacks:
    """One outer worker lease; fresh controls and global evidence per task."""
    def __init__(self,store,root,compile_runtime_ref,protocol_ref,calibrated_policy_refs,*,request_calibration=None,task_binding=None,catalog_ref=None,task_verification=None):
        from .native_worker import NativeCompileCallback,verify_runtime
        self.store=store;self.root=Path(root).resolve();self.protocol=protocol_ref;self.policies=calibrated_policy_refs
        lock=verify_runtime(compile_runtime_ref,self.root)
        require(lock['mode']=='production','business worker requires measured production catalog/runtime')
        if catalog_ref is not None:compile_runtime_ref=seal(self.root/'business-worker-runtimes',dict(lock,catalog=catalog_ref))
        self.compile_runtime=compile_runtime_ref;self.native_compile=NativeCompileCallback(compile_runtime_ref,self.root)
        self.request_calibration=request_calibration;self.task_binding=task_binding;self.task_verification=task_verification or {}
        self.bootstrap=seal(self.root/'business-policies',{})

    def initialization_status(self,job):
        from .initial_state_diversity import sampling_variation
        return sampling_variation(job['config'])

    def compile(self,config,workdir,heartbeat):
        from .config import resolve_bindings
        from .worker import NativeSkip
        from runtime_plugins.tg_generated_env.initialization import UnsupportedInitialRelation
        binding=self.task_binding(config['definition']['task_id']) if getattr(self,'task_binding',None) else None
        runtime_ref=self.compile_runtime
        if binding:
            base=read_ref(self.compile_runtime,self.root);promoted=read_ref(binding['compile_runtime_ref'],self.root)
            require(base['code_manifest']==promoted['code_manifest'] and base['runtime_root']==promoted['runtime_root'],'calibration changed native runtime implementation')
            runtime_ref=seal(self.root/'business-worker-runtimes',dict(promoted,gpu=base['gpu'],egl_device_id=base['egl_device_id']))
        catalog=read_ref(read_ref(runtime_ref,self.root)['catalog'],self.root)
        try:resolve_bindings(config,catalog,mode='production')
        except UnsupportedInitialRelation as error:
            evidence=seal(self.root/'worker-errors',dict(schema_version='generator_initial_relation_rejection_v1',
                status='needs_generator_revision',task_id=config['definition']['task_id'],
                config_ref=seal(self.root/'worker-inputs',config),runtime_ref=runtime_ref,
                reason='unsupported_initial_relation',relation=error.relation,detail=str(error)))
            return NativeSkip('unsupported_initial_relation_requires_generator_revision',evidence)
        if runtime_ref==self.compile_runtime:return self.native_compile(config,workdir,heartbeat)
        from .native_worker import NativeCompileCallback
        return NativeCompileCallback(runtime_ref,self.root)(config,workdir,heartbeat)

    def prepare_verification(self,job,heartbeat):
        from .native_verifier import NativeVerifierCallbacks
        from .worker import AwaitingNative
        source=NativeVerifierCallbacks(self.store,self.root,self.bootstrap)
        prepared=source.prepare_production_inputs(job,self.protocol,heartbeat)
        promoted=self.task_binding(job['task_id']) if getattr(self,'task_binding',None) else None
        policies=self.policies+(promoted['policy_refs'] if promoted else [])
        binding=bind_proposed_policy(job['build_manifest'],prepared,policies,self.root,**getattr(self,'task_verification',{}))
        receipt=seal(self.root/'business-policy-history',binding)
        with self.store.transaction(write=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS business_policy_bindings(task_id TEXT PRIMARY KEY,build_sha TEXT NOT NULL,binding_ref TEXT NOT NULL)')
            old=db.execute('SELECT binding_ref FROM business_policy_bindings WHERE task_id=?',(job['task_id'],)).fetchone()
            if not old or json.loads(old[0])!=receipt:
                db.execute('INSERT INTO business_policy_bindings VALUES(?,?,?) ON CONFLICT(task_id) DO UPDATE SET build_sha=excluded.build_sha,binding_ref=excluded.binding_ref',(job['task_id'],job['build_manifest']['sha256'],json.dumps(receipt,sort_keys=True)))
                self.store._event(db,'business.policy_binding',dict(task_id=job['task_id'],binding_ref=receipt,status=binding['status']))
        return NativeVerifierCallbacks(self.store,self.root,binding['policy_ref']).prepare_verification(job,heartbeat)

    def _verifier(self,job):
        from .native_verifier import NativeVerifierCallbacks
        return NativeVerifierCallbacks(self.store,self.root,job['verification']['native_context']['policy'])

    def verify_seed(self,job,seed,heartbeat):return self._verifier(job).verify_seed(job,seed,heartbeat)
    def sampling_options(self,job):return self._verifier(job).sampling_options(job)
    def seed_initial_state(self,job,seed,heartbeat):return self._verifier(job).seed_initial_state(job,seed,heartbeat)
    def capture_entry(self,job,seed,capture_role,heartbeat):return self._verifier(job).capture_entry(job,seed,capture_role,heartbeat)
    def assemble_registration(self,job,seeds,captures,heartbeat):return self._verifier(job).assemble_registration(job,seeds,captures,heartbeat)
    def freeze(self,job,selected,heartbeat,*,registration_result=None):return self._verifier(job).freeze(job,selected,heartbeat,registration_result=registration_result)



def latest_meta_context(original):
    """Read the latest committed Meta and verify every referenced document."""
    with original.transaction() as db:
        row=db.execute('SELECT version,entry FROM meta_revisions ORDER BY version DESC LIMIT 1').fetchone()
    if row is None:return dict(version=0,revision_ref=None,documents={},source_entry_ids=[],unresolved_conflicts=[])
    ref=json.loads(row[1]);value=read_ref(ref)
    require(value['version']==row[0],'latest Meta revision identity changed')
    documents=value['documents'];files=value['document_files']
    require(set(documents)==set(files),'Meta document inventory changed')
    for name,body in documents.items():
        require(read_ref(files[name],json_value=False)==body.encode(),'Meta document content changed')
    for source in value['source_entries'].values():read_ref(source)
    return dict(version=row[0],revision_ref=ref,documents=documents,source_entry_ids=value['source_entry_ids'],unresolved_conflicts=value['unresolved_conflicts'])

class BusinessRuntime:
    """Explicit public steps; the caller controls paid/model/native dispatch."""
    def __init__(self,spec):
        from runtime_plugins.freeze_code import verify_code
        from task_proposer.store import OuterStore
        from task_proposer.pipeline import ProposalPipeline
        from task_proposer.coordinator import OuterCoordinator
        from acv.loop import BranchStore
        self.spec=spec;self.root=Path(spec['artifact_root']).resolve()
        outer=verify_code(spec['outer_code_root'])
        require(Path(__file__).resolve().parents[1]==Path(outer['root']),'business entry differs from independently frozen outer code')
        self.store=OuterStore(spec['outer_store'],unhanded_limit=spec.get('unhanded_limit'));self.pipeline=ProposalPipeline(spec['pipeline_root'],spec['model_config'],binding_mode='production')
        require(self.store.path.resolve().is_relative_to(self.root) and self.pipeline.root.is_relative_to(self.root),'business journal/pipeline must be inside artifact root')
        self.coordinator=OuterCoordinator(self.store,self.pipeline,self.root)
        self.original=BranchStore(spec['original_store'])
        require(self.original.db_path.is_file(),'existing original branch store required')
        self.catalog_ref,self.annotations_ref=spec['catalog_ref'],spec['annotations_ref']
        self.catalog=read_ref(self.catalog_ref,self.root);self.annotations=read_ref(self.annotations_ref,self.root)
        self.calibrated_policy_refs=list(spec.get('calibrated_policy_refs',[]))
        self.outer_binding=seal(self.root/'business-bindings',dict(schema_version='business_outer_binding_v1',outer_code=file_ref(Path(outer['root'])/'runtime-code-manifest.json'),native_runtime_refs=[row['compile_runtime_ref'] for row in spec.get('workers',[])],source_spec=seal(self.root/'business-bindings',spec),scope='outer_orchestration_version_not_native_calibration_identity'))

    def require_acceptance(self):
        """Optional campaign gate, not a permanent production capability limit."""
        ref=getattr(self,'spec',{}).get('require_acceptance_ref')
        if ref is None:return
        from .acceptance import validate_matrix
        from .freeze import FrozenTask
        report=read_ref(ref,self.root)
        require(report.get('schema_version')=='unified_acceptance_report_v1' and report.get('phase')=='qualification' and report.get('status')=='pass','required acceptance campaign is not passed')
        cases=validate_matrix(read_ref(report['matrix'],self.root));rows=report['cases']
        require(len(rows)==len(cases) and len({r['case_id'] for r in rows})==len(rows),'acceptance case coverage changed')
        measured={r['case_id']:r for r in rows}
        for case in cases:
            row=measured.get(case['case_id'],{})
            require(row.get('qualified') is True and row.get('status')=='pass' and row.get('family')==case['family'] and row.get('config_ref')==case['config_ref'],'acceptance case is not qualified')
            index=FrozenTask(self.root,row['frozen_index']).revalidate()
            build=index['build']
            require(read_ref(build['config'],self.root)==read_ref(case['config_ref'],self.root),'acceptance frozen configuration changed')
            proof=read_ref(build['runtime_lock'],self.root)['proof_native_compile_runtime']
            lock=read_ref(proof,self.root);code=read_ref(lock['code_manifest'],self.root)
            require(code['code_sha256']==report['code_sha256'],'acceptance native source version changed')
        for worker in self.spec.get('workers',[]):
            lock=read_ref(worker['compile_runtime_ref'],self.root)
            require(read_ref(lock['code_manifest'],self.root)['code_sha256']==report['code_sha256'],'business native version differs from required acceptance')

    def snapshot(self,capacity):
        branches,conditions,summaries=business_feedback_bindings(self.store,self.original,self.root,read_ref(self.spec['branch_bindings_ref'],self.root),read_ref(self.spec['task_conditions_ref'],self.root))
        research=read_ref(self.spec['research_contract_ref'],self.root)
        if self.spec.get('include_latest_meta',False):research=dict(research,latest_meta=latest_meta_context(self.original))
        # Frozen feedback may take longer than a capacity lease to verify.
        # Sample the live capacity only after that I/O; never extend a stale lease.
        capacity=capacity() if callable(capacity) else capacity
        result=build_business_snapshot(self.coordinator,self.original,self.catalog,self.annotations,research_contract=research,branches=branches,task_conditions=conditions,capacity=capacity,task_summaries=summaries)
        return seal(self.root/'business-snapshots',result)

    def begin(self,snapshot_ref,batch_id):return self.coordinator.begin(read_ref(snapshot_ref,self.root),batch_id)

    def status(self,batch_id):
        state=self.coordinator.status(batch_id)
        with self.store.transaction() as db:
            tasks=[dict(row) for row in db.execute('SELECT task_id,state,reason FROM tasks WHERE batch_id=? ORDER BY task_id',(batch_id,))]
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='business_policy_bindings'").fetchone()
            bindings=[dict(task_id=row['task_id'],binding_ref=json.loads(row['binding_ref'])) for row in db.execute('SELECT p.task_id,p.binding_ref FROM business_policy_bindings p JOIN tasks t ON t.task_id=p.task_id WHERE t.batch_id=?',(batch_id,))] if exists else []
        from .calibration_ledger import CalibrationRequestLedger
        task_ids={row['task_id'] for row in tasks}
        requests=[{key:request[key] for key in ('request_id','status','reason','attempt','dependencies','promoted_refs')} for request in CalibrationRequestLedger(self.store,self.root).list_requests() if any(dep['task_id'] in task_ids for dep in request['dependencies'])]
        return dict(state,native_tasks=tasks,policy_bindings=bindings,calibration_requests=requests,outer_binding=self.outer_binding)

    def model_step(self,batch_id,*,execute_model=False):
        from .proposal_inputs import source_parameter_annotations
        from .catalog_projection import project_generator_inputs
        state=self.coordinator.status(batch_id)
        remaining=[t for t in state['approved_tasks'] if t['task_id'] not in {r['task_id'] for r in state['resolved_tasks']}]
        inputs=None
        if not state['requests'] and remaining:
            projected=project_generator_inputs(remaining[0],self.catalog,source_parameter_annotations(self.catalog,self.annotations),mode='production')
            if projected['status']!='projected':return dict(state,status='awaiting_calibration' if all(d['code']=='calibration_unavailable' for d in projected['diagnostics']) else 'unavailable_inputs',diagnostics=projected['diagnostics'])
            inputs=projected['generator_inputs']
        def execute(request):
            from task_proposer.api_driver import execute_request
            return execute_request(self.pipeline.root/(request['request_id']+'.request.json'))
        return self.coordinator.advance(batch_id,execute_request=execute if execute_model else None,generator_inputs=(lambda task:inputs) if inputs is not None else None)

    def task_verification_options(self):
        options=self.spec.get('task_verification',self.spec.get('on_demand_calibration',{}))
        return {key:options[key] for key in ('registration_closure','evaluation_campaign','selection_rng_seed','excluded_seeds') if key in options}

    def worker_once(self,batch_id,worker_id):
        from .worker import GeneratorWorker,WorkerCallbacks
        rows={row['worker_id']:row for row in self.spec['workers']};require(1<=len(rows)<=3 and worker_id in rows,'one of at most three declared business workers required')
        row=rows[worker_id];native=BusinessNativeCallbacks(self.store,self.root,row['compile_runtime_ref'],self.spec['protocol_ref'],self.calibrated_policy_refs,catalog_ref=self.catalog_ref,task_verification=self.task_verification_options())
        worker=GeneratorWorker(self.store,self.root,WorkerCallbacks(native.compile,native.prepare_verification,native.verify_seed,native.freeze,native.sampling_options,native.seed_initial_state,initialization_status=native.initialization_status),coordinator=self.coordinator)
        runner=read_ref(self.spec['runner_config_ref'],self.root)
        from .native_worker import verify_runtime
        runtime=verify_runtime(row['compile_runtime_ref'],self.root)
        require(Path(runner['aspire_root']).resolve()==Path(runtime['runtime_root']).resolve(),'runner must inherit the actual qualified native runtime')
        worker.enqueue_resolved(batch_id,runner)
        result=worker.run_once(worker_id)
        return result

    def take_deliveries(self,capacity):
        envelopes=self.coordinator.queue.take_ready(capacity)
        if not envelopes:envelopes=self.coordinator.queue.pending()
        return [seal(self.root/'business-deliveries',dict(artifact_root=str(e.frozen.artifact_root),frozen_task=e.frozen.index_ref,document=e.document,runner_ref=e.runner_ref)) for e in envelopes]

    def run_original(self,delivery_record,*,through='branch'):
        from task_proposer.queue import DeliveryQueue
        from .training_runner import ExistingCodexHost,OriginalMainRunner
        record=read_ref(delivery_record,self.root);envelope=DeliveryQueue._envelope(record)
        with self.store.transaction() as db:
            saved=db.execute("SELECT d.payload,t.state FROM deliveries d JOIN tasks t ON json_extract(d.payload,'$.bundle.document.task_id')=t.task_id WHERE d.id=?",(envelope.document['delivery_id'],)).fetchone()
        require(saved and saved['state'] in ('delivering','delivered') and json.loads(saved['payload'])['bundle']==record,'original runner requires an actual taken/reconciled queue delivery')
        host=ExistingCodexHost(self.spec['host_lock_ref'],self.root)
        return OriginalMainRunner(envelope,self.original,host,queue=self.coordinator.queue).run(through=through)


def _native_business_job(value):
    spec,batch_id,worker_id=value
    return BusinessRuntime(spec).worker_once(batch_id,worker_id)


def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--spec',type=Path,required=True)
    commands=parser.add_subparsers(dest='command',required=True)
    snapshot=commands.add_parser('snapshot');snapshot.add_argument('--capacity',type=Path,required=True)
    begin=commands.add_parser('begin');begin.add_argument('--snapshot',type=Path,required=True);begin.add_argument('--batch-id',required=True)
    model=commands.add_parser('model-step');model.add_argument('--batch-id',required=True);model.add_argument('--execute-model',action='store_true',help='Send exactly the persisted request using the existing configured API')
    native=commands.add_parser('native-cycle');native.add_argument('--batch-id',required=True)
    single=commands.add_parser('native-once',help='Run one declared worker independently; existing global leases still bound scene capacity');single.add_argument('--batch-id',required=True);single.add_argument('--worker-id',required=True)
    deliver=commands.add_parser('take-ready');deliver.add_argument('--capacity',type=Path,required=True)
    run=commands.add_parser('run-original');run.add_argument('--delivery-record',type=Path,required=True);run.add_argument('--through',choices=('baseline','branch'),default='branch')
    status=commands.add_parser('status');status.add_argument('--batch-id',required=True)
    args=parser.parse_args(argv)
    try:
        spec=read_ref(file_ref(args.spec));runtime=BusinessRuntime(spec)
        if args.command=='snapshot':result=dict(snapshot_ref=runtime.snapshot(read_ref(file_ref(args.capacity))),outer_binding=runtime.outer_binding)
        elif args.command=='begin':result=runtime.begin(file_ref(args.snapshot),args.batch_id)
        elif args.command=='model-step':result=runtime.model_step(args.batch_id,execute_model=args.execute_model)
        elif args.command=='native-once':result=runtime.worker_once(args.batch_id,args.worker_id)
        elif args.command=='native-cycle':
            from .parallel import run_jobs
            workers=spec['workers'];require(1<=len(workers)<=3,'business native worker limit is three')
            result=run_jobs(_native_business_job,[(spec,args.batch_id,row['worker_id']) for row in workers],workers=len(workers))
        elif args.command=='take-ready':result=dict(deliveries=runtime.take_deliveries(read_ref(file_ref(args.capacity))))
        elif args.command=='run-original':result=runtime.run_original(file_ref(args.delivery_record),through=args.through)
        else:result=runtime.status(args.batch_id)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False));return 0
    except (ValueError,KeyError,OSError) as error:parser.exit(2,str(error)+'\n')


if __name__=='__main__':raise SystemExit(main())
