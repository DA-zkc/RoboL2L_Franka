"""Shared, resumable native calibration jobs; no family programs or nested pools."""
import hashlib
from pathlib import Path
from task_proposer.artifacts import read_ref,seal
from task_proposer.contracts import require
from task_proposer.identity import canonical
from .acceptance import run_job_graph
from .acceptance_driver import native_wait_result
from .native_verifier import NativeVerifierCallbacks
from .native_protocol import default_protocol


def calibration_seeds(protocol,excluded=()):
    require(type(protocol['preflight_seed']) is int and protocol['preflight_seed']>=0,'explicit calibration preflight seed required')
    require(all(type(seed) is int and seed>=0 for seed in excluded),'nonnegative excluded calibration seeds required')
    blocked=set(excluded);seeds=[];seed=protocol['preflight_seed']+1
    while len(seeds)<20:
        if seed not in blocked:seeds.append(seed)
        seed+=1
    return seeds


def negative_control_plan(descriptor,profile):
    """Bind implemented faults to real declared sources, exposing missing kinds.

    Faults alter in-memory native arrays in isolated calibration children. These
    definitions are expectations, never fabricated observations or evidence.
    """
    required=set(profile['required_checks']['global_checks']+profile['required_checks']['seed_checks'])
    rows=[]
    def add(check,kind,**values):
        if check in required:rows.append(dict(check_id=check,expected_status='fail',fault=dict(kind=kind,**values)))
    add('native_state_finite','nonfinite_state')
    assets=descriptor['assets'];objects=[a for a in assets if a.get('native_kind','object')=='object']
    if assets:
        entity=assets[0]['entity'];add('mass_inertia_valid','negative_mass',entity=entity,mass_kg=.001)
        add('collision_geometry','collision_disabled',entity=entity)
    joints=profile.get('robot_binding',{}).get('joint_names',[])
    if joints:add('joint_limits','joint_limit',joint=joints[0],excess=.001)
    if objects:
        entity=objects[0]['entity'];add('target_workspace','workspace_exit',entity=entity,excess_m=1.)
        targets=[a['entity'] for a in assets if a['entity']!=entity]
        if targets:add('penetration','deep_penetration',entity=entity,target_entity=targets[0])
    covered={row['check_id'] for row in rows}
    return dict(controls=rows,missing_checks=sorted(required-covered-{'native_model_fidelity'}),missing_search_controls=['ik_search_miss','path_search_miss'])


def missing_negative_coverage(profile,plans):
    """Any actual case may supply each required negative control kind."""
    require(plans,'native negative-control plans required')
    return sorted(set.intersection(*(set(plan['missing_checks']+plan['missing_search_controls']) for plan in plans)))


def merge_input_profiles(profiles):
    """Merge actual prepared source scopes before collecting any reports."""
    import copy
    require(profiles,'actual native input profiles required')
    first=copy.deepcopy(profiles[0]);base={k:v for k,v in first.items() if k!='calibration_scope'}
    immutable={k:v for k,v in first['calibration_scope'].items() if k not in ('asset_hashes','scale_intervals')}
    hashes=set();intervals={}
    for profile in profiles:
        scope=profile['calibration_scope']
        require({k:v for k,v in profile.items() if k!='calibration_scope'}==base and {k:v for k,v in scope.items() if k not in ('asset_hashes','scale_intervals')}==immutable,'prepared protocol/controller definitions differ')
        hashes.update(scope['asset_hashes'])
        for asset,bounds in scope['scale_intervals'].items():
            if asset not in intervals:intervals[asset]=list(bounds)
            else:intervals[asset]=[min(intervals[asset][0],bounds[0]),max(intervals[asset][1],bounds[1])]
    first['calibration_scope']=dict(immutable,asset_hashes=sorted(hashes),scale_intervals=dict(sorted(intervals.items())))
    return first


class CalibrationStageDriver:
    def __init__(self,matrix,cases,root,store,protocol_ref,*,heartbeat=None):
        self.heartbeat=heartbeat or (lambda:None)
        self.matrix=matrix;self.catalog_ref=matrix.get('native_catalog_ref',matrix.get('catalog_ref'));require(self.catalog_ref,'native catalog reference required');self.cases=cases;self.root=Path(root).resolve();self.store=store;self.protocol_ref=protocol_ref;self.results={}
        self.bootstrap=seal(self.root/'calibration-inputs',{})
        self.groups={}
        for row in matrix['cases']:
            key=row['case_id'];config=cases[key]['config'];group=hashlib.sha256(canonical([row['family'],config['verification_profile']]).encode()).hexdigest()[:20]
            self.groups.setdefault(group,[]).append(key)

    def versions(self):
        return dict(protocol=self.protocol_ref,catalog=self.catalog_ref,annotations=self.matrix['annotations_ref'],cases={key:dict(config=value['config_ref'],content_sha256=hashlib.sha256(canonical(value['config']).encode()).hexdigest(),runtime=value['compile_runtime_ref'],registration_closure=value.get('registration_closure'),excluded_seeds=value.get('excluded_seeds',[])) for key,value in sorted(self.cases.items())})

    def prepare_jobs(self,jobs):return [dict(job,input_versions=self.versions()) for job in jobs]

    def initial_jobs(self):
        rows=[]
        for key,spec in self.cases.items():
            rows.extend([dict(case_id=key+':calibration_compile',task_case=key,stage='compile',dependencies=[],resource=spec['resource']),dict(case_id=key+':calibration_prepare',task_case=key,stage='prepare',dependencies=[key+':calibration_compile'],resource=spec['resource'])])
        for group,keys in self.groups.items():rows.append(dict(case_id=group+':calibration_scope',group=group,task_case=keys[0],stage='scope',dependencies=[k+':calibration_prepare' for k in keys],resource=self.cases[keys[0]]['resource']))
        return rows

    def validate_cached(self,node,result):
        from .qualification import verify_tree,runtime_external_refs
        require(node['input_versions']==self.versions(),'calibration input versions changed')
        external=[]
        for row in list(self.results.values())+[result]:
            if row.get('build_manifest'):
                build=read_ref(row['build_manifest'],self.root)
                if build.get('runtime_lock'):external.extend(runtime_external_refs(row['build_manifest'],self.root))
        verify_tree(result,self.root,allowed_external_refs=external)
        self.results[node['case_id']]=result
        return True

    def job(self,key):
        ref=self.results[key+':calibration_compile']['build_manifest'];build=read_ref(ref,self.root);config=read_ref(build['config'],self.root)
        require(config==self.cases[key]['config'],'compiled calibration configuration changed')
        return dict(task_id=config['definition']['task_id'],config=config,config_ref=build['config'],build_manifest=ref)

    def execute(self,node):
        self.heartbeat()
        result=self._execute(node);self.results[node['case_id']]=result;return result

    def _execute(self,node):
        key=node['task_case'];spec=self.cases[key];stage=node['stage'];heartbeat=self.heartbeat
        if stage=='compile':
            version=hashlib.sha256(canonical(dict(config=spec['config_ref'],runtime=spec['compile_runtime_ref'])).encode()).hexdigest()
            result=spec['compiler'](spec['config'],self.root/'calibration-builds'/key/version,heartbeat)
            waiting=native_wait_result(result)
            if waiting:return waiting
            require(read_ref(read_ref(result,self.root)['config'],self.root)==spec['config'],'calibration compile changed configuration')
            return dict(status='pass',build_manifest=result)
        if stage=='prepare':
            callback=NativeVerifierCallbacks(self.store,self.root,self.bootstrap)
            ref=callback.prepare_inputs(self.job(key),self.protocol_ref,heartbeat);result=read_ref(ref,self.root)
            if result.get('status')!='input_definitions_prepared':return dict(status='pending',reason=result.get('reason','native_inputs_not_prepared'),native_result=ref)
            return dict(status='pass',native_result=ref)
        if stage=='scope':return self._scope(node)
        group=self.results[node['group']+':calibration_scope'];policy=group['policies'][key]
        if stage=='collect':
            callback=NativeVerifierCallbacks(self.store,self.root,policy);job=self.job(key)
            ref=callback.collect_calibration(job,stage=node['collection_stage'],heartbeat=heartbeat,seed=node.get('seed'),fault=node.get('control',{}).get('fault'))
            result=read_ref(ref,self.root)
            if not result.get('report'):return dict(status='pending',reason=result.get('reason','native_report_missing'),native_result=ref)
            report=read_ref(result['report'],self.root);control=node.get('control')
            status=report['status']
            if control:
                check=next((c for c in report['checks'] if c['check_id']==control['check_id']),{})
                status='pass' if check.get('status')==control['expected_status'] and check.get('required') is True and check.get('evidence_refs') else 'fail'
                profile_ref=read_ref(policy,self.root)['profile'];profile=read_ref(profile_ref,self.root)
                if profile.get('oracle_protocol')=='necessary_local_v2' and control['fault']['kind'] in ('oracle_path_blocked','oracle_object_corridor_blocked','oracle_mechanism_blocked'):
                    from .oracle_scope import validate_local_negative
                    proofs=[]
                    for eid in check.get('evidence_refs',[]):
                        proof_ref=result.get('evidence_registry',{}).get(eid)
                        if proof_ref is None or Path(proof_ref['path']).suffix!='.json':continue
                        value=read_ref(proof_ref,self.root)
                        if value.get('schema_version')=='native_injected_fault_v2':proofs.append(value)
                    require(len(proofs)==1,'exact local negative injection evidence required')
                    if proofs[0].get('measurement',{}).get('baseline',{}).get('status')!='pass':
                        return dict(status='pending',reason='local_negative_baseline_not_pass',native_result=ref)
                    validate_local_negative(proofs[0],profile_sha256=profile_ref['sha256'],case=dict(config=job['config_ref'],build_manifest=job['build_manifest'],seed=node['seed']))

            complete_seed=node['collection_stage']=='seed' and not control
            return dict(status='pass' if complete_seed else status,environment_status=report['status'],native_result=ref,reason='negative_control_detected' if control and status=='pass' else 'actual_native_'+status)
        if stage=='round':return self._round(node,group)
        if stage=='assemble':return self._assemble(node,group)
        raise ValueError('unknown calibration stage: '+stage)

    def _scope(self,node):
        from .calibration import profile_scope_match
        keys=self.groups[node['group']]
        if len(keys)<2:return dict(status='pending',reason='two_distinct_configuration_sources_required')
        definitions={key:read_ref(self.results[key+':calibration_prepare']['native_result'],self.root) for key in keys}
        profiles={key:read_ref(value['profile'],self.root) for key,value in definitions.items()}
        facts={key:read_ref(value['source_derivation'],self.root)['source_scope'] for key,value in definitions.items()}
        try:profile=merge_input_profiles(list(profiles.values()))
        except ValueError as exc:return dict(status='pending',reason='separate_native_protocol_scope_requires_two_configurations: '+str(exc))
        require(all(profile_scope_match(profile,fact).applicable for fact in facts.values()),'prepared profile/source facts differ')
        profile_ref=seal(self.root/'calibration-inputs',profile)
        builds=[read_ref(self.job(key)['build_manifest'],self.root) for key in keys]
        if len({b['task_fingerprint'] for b in builds})<2:return dict(status='pending',reason='two_distinct_physical_configurations_required')
        policies={};plans={}
        for key in keys:
            definition=definitions[key];controls=read_ref(definition['goal_controls'],self.root)
            require(controls.get('schema_version')=='automatic_goal_controls_v1','common automatic source controls required')
            # Rebind input definitions to the same applicable frozen profile;
            # actual config, model, initial state and goal parameters stay fixed.
            controls_ref=seal(self.root/'calibration-inputs',dict(controls,profile=profile_ref))
            policy=dict(profile=profile_ref,goal_controls=controls_ref,preflight_seed=definition['preflight_seed'])
            if self.cases[key].get('registration_closure'):policy['registration_closure']=self.cases[key]['registration_closure']
            policies[key]=seal(self.root/'calibration-inputs',policy)
            build=read_ref(self.job(key)['build_manifest'],self.root)
            descriptor=next(read_ref(r,self.root) for r in build['native_files'] if r['path'].endswith('/native-task.json'))
            plans[key]=definition.get('negative_control_plan') or negative_control_plan(descriptor,profile)
        excluded=set().union(*(set(self.cases[key].get('excluded_seeds',[])) for key in keys))
        seeds=calibration_seeds(read_ref(self.protocol_ref,self.root),excluded)
        return dict(status='pass',profile=profile_ref,policies=policies,negative_plans=plans,seeds=seeds,keys=keys)

    def expand(self,node,result):
        if result['status']!='pass':return []
        if node['stage']=='round':return self._expand_round(node,result)
        if node['stage']!='scope':return []
        rows=[];group=node['group']
        for key in result['keys']:
            base=dict(task_case=key,group=group,stage='collect',dependencies=[node['case_id']],resource=self.cases[key]['resource'],input_versions=node['input_versions'])
            rows.append(dict(base,case_id=key+':calibration_global',collection_stage='global'))
            rows.extend(dict(base,case_id=key+':calibration_seed:'+str(seed),collection_stage='seed',seed=seed) for seed in result['seeds'])
            for i,source_control in enumerate(result['negative_plans'][key]['controls']):
                import copy
                control=copy.deepcopy(source_control);stage=control.get('stage','seed');require(stage in ('seed','global'),'unknown native negative collection stage')
                if control['fault']['kind']=='reopen_seed_changed':control['fault']['seed']=result['seeds'][0]
                row=dict(base,case_id=key+':calibration_fault:'+str(i),collection_stage=stage,control=control)
                if stage=='seed':row['seed']=result['seeds'][0]
                rows.append(row)
        rows.append(dict(case_id=group+':calibration_round:0',task_case=result['keys'][0],group=group,stage='round',round_index=0,dependencies=[row['case_id'] for row in rows],resource=node['resource'],input_versions=node['input_versions'],collection_jobs=rows.copy()))
        return rows

    def _round(self,node,group):
        missing=missing_negative_coverage(read_ref(group['profile'],self.root),list(group['negative_plans'].values()))
        if missing:return dict(status='pending',reason='native_negative_control_coverage_incomplete',missing_controls=missing)
        positive={key:[] for key in group['keys']};selected=[];counts={}
        for child in node['collection_jobs']:
            if child.get('control') or child['collection_stage']=='global':selected.append(child);continue
            value=self.results[child['case_id']]
            if value.get('environment_status')=='pass':positive[child['task_case']].append(child)
        for key,rows in positive.items():
            ordered=sorted(rows,key=lambda row:row['seed']);counts[key]=len(ordered);selected.extend(ordered[:20])
        return dict(status='pass',positive_counts=counts,needs_more=[key for key in group['keys'] if counts[key]<20],selected_jobs=selected,collection_jobs=node['collection_jobs'])

    def _expand_round(self,node,result):
        base=dict(task_case=node['task_case'],group=node['group'],resource=node['resource'],input_versions=node['input_versions'])
        if not result['needs_more']:
            return [dict(base,case_id=node['group']+':calibration_assemble',stage='assemble',dependencies=[node['case_id']],collection_jobs=result['selected_jobs'],observed_jobs=result['collection_jobs'])]
        rows=[];protocol=read_ref(self.protocol_ref,self.root)
        group=self.results[node['group']+':calibration_scope']
        excluded=set().union(*(set(self.cases[key].get('excluded_seeds',[])) for key in group['keys']))
        for key in result['needs_more']:
            used={row['seed'] for row in result['collection_jobs'] if row['task_case']==key and row.get('collection_stage')=='seed' and not row.get('control')}
            seeds=calibration_seeds(protocol,excluded|used)
            rows.extend(dict(base,case_id=key+':calibration_seed:'+str(seed),task_case=key,resource=self.cases[key]['resource'],stage='collect',collection_stage='seed',seed=seed,dependencies=[node['case_id']]) for seed in seeds)
        index=node['round_index']+1
        rows.append(dict(base,case_id=node['group']+':calibration_round:'+str(index),stage='round',round_index=index,dependencies=[row['case_id'] for row in rows],collection_jobs=result['collection_jobs']+rows.copy()))
        return rows

    def _assemble(self,node,group):
        from .calibration import assemble_calibration
        from .promotion import promote_calibrated_catalog
        missing=missing_negative_coverage(read_ref(group['profile'],self.root),list(group['negative_plans'].values()))
        if missing:return dict(status='pending',reason='native_negative_control_coverage_incomplete',missing_controls=missing)
        good=[];global_cases=[];bad=[];registry={}
        for child in node['collection_jobs']:
            result=read_ref(self.results[child['case_id']]['native_result'],self.root);registry.update(result['evidence_registry']);job=self.job(child['task_case'])
            row=dict(task_id=job['task_id'],config=job['config_ref'],build_manifest=job['build_manifest'],evidence=result['report'])
            if child.get('control'):
                control=child['control'];bad.append(dict(row,seed=child.get('seed'),check_id=control['check_id'],expected_status=control['expected_status'],kind=control.get('kind',control['fault']['kind'])))
            elif child['collection_stage']=='global':global_cases.append(row)
            else:good.append(dict(row,seed=child['seed']))
        history=[]
        for child in node.get('observed_jobs',node['collection_jobs']):
            if child.get('control') or child['collection_stage']!='seed':continue
            result=read_ref(self.results[child['case_id']]['native_result'],self.root);registry.update(result['evidence_registry'])
            history.append(dict(task_id=self.job(child['task_case'])['task_id'],seed=child['seed'],report=result['report'],status=read_ref(result['report'],self.root)['status']))
        history_ref=seal(self.root/'calibration-evidence',dict(schema_version='native_calibration_sampling_history_v1',samples=history,scope='all_observed_seed_reports_in_complete_blocks_including_nonpositive'))
        registry[history_ref['sha256']]=history_ref
        record=assemble_calibration(group['profile'],good,global_cases,bad,registry,self.root);receipt=seal(self.root/'calibration-evidence',record)
        promotion=promote_calibrated_catalog(self.catalog_ref,self.matrix['annotations_ref'],group['profile'],receipt,self.cases[node['task_case']]['compile_runtime_ref'],self.root,self.root/'calibration-promotions'/node['group'])
        return dict(status='pass',calibration_ref=receipt,**promotion)


def run_calibration_matrix(matrix,cases,artifact_root,*,store,slots,resources,protocol_ref=None,resume=False,checkpoint=None,heartbeat=None,execution_devices=None,resource_admission=None,scene_budget=None):
    """Execute actual common calibration collectors through one resource graph.

    cases use the same config/compiler/runtime/resource bindings as acceptance,
    plus the unchanged original registration_closure. No family dispatch table,
    task edits, synthetic reports, or calibration activation flags are created.
    """
    root=Path(artifact_root).resolve();require(set(cases)=={row['case_id'] for row in matrix['cases']},'calibration bindings must cover matrix')
    protocol_ref=protocol_ref or seal(root/'calibration-inputs',default_protocol())
    driver=CalibrationStageDriver(matrix,cases,root,store,protocol_ref,heartbeat=heartbeat)
    results=run_job_graph(driver.initial_jobs(),driver.execute,slots=slots,resources=resources,checkpoint=checkpoint or root/'calibration-checkpoint.json',resume=resume,expand=driver.expand,execution_devices=execution_devices,resource_admission=resource_admission,heartbeat=heartbeat,scene_budget=scene_budget)
    promotions=[{key:row[key] for key in ('catalog_ref','annotations_ref','promotion_receipt_ref','calibration_ref')} for row in results if row.get('promotion_receipt_ref')]
    status='pass' if len(promotions)==len(driver.groups) else 'fail' if any(row['status']=='fail' for row in results) else 'pending'
    return dict(schema_version='common_native_calibration_run_v1',status=status,results=results,promotions=promotions,protocol_ref=protocol_ref,calibration_scope_count=len(driver.groups))


def validate_calibration_bindings(bindings,resources):
    require(bindings and resources,'explicit calibration bindings/resources required')
    require(all(type(row.get('slots')) is int and row['slots']>0 and 'gpu' in row for row in resources.values()),'positive explicit GPU scene capacities required')
    codes=set()
    for binding in bindings.values():
        require(binding['resource'] in resources,'undeclared calibration resource')
        lock=read_ref(binding['compile_runtime_ref'])
        require(lock['mode']=='calibration','calibration runtime required')
        require(str(lock['gpu'])==str(resources[binding['resource']]['gpu']),'calibration runtime GPU differs from assigned resource')
        codes.add(read_ref(lock['code_manifest'])['code_sha256'])
    require(len(codes)==1,'calibration cases must share frozen code')
    return next(iter(codes))


def run_calibration_runtime(matrix_ref,runtime_config,*,output,parallel_slots=None,resume=False):
    """File-bound entry point paired with acceptance_runtime qualification."""
    from .acceptance import validate_matrix
    from .native_worker import NativeCompileCallback
    from task_proposer.contracts import validate_document
    from task_proposer.store import OuterStore
    matrix=read_ref(matrix_ref);rows=validate_matrix(matrix);bindings=runtime_config['cases'];resources=runtime_config['resources']
    require(set(bindings)=={row['case_id'] for row in rows},'runtime must bind every calibration matrix case')
    code=validate_calibration_bindings(bindings,resources)
    root=Path(runtime_config['artifact_root']).resolve();out=Path(output).resolve()
    require(out.is_relative_to(root),'calibration output must be inside artifact root');out.mkdir(parents=True,exist_ok=True,mode=0o700)
    capacities={key:row['slots'] for key,row in resources.items()}
    from .native_device import matrix_parallel_slots
    slots=matrix_parallel_slots(capacities,parallel_slots)
    protocol=runtime_config.get('protocol_ref') or seal(out/'inputs',default_protocol())
    campaign=hashlib.sha256(canonical(dict(matrix=matrix_ref,bindings=bindings,code=code,protocol=protocol)).encode()).hexdigest()
    store=OuterStore(out/('calibration-'+campaign+'.sqlite'));cases={}
    for row in rows:
        key=row['case_id'];binding=bindings[key];config=read_ref(row['config_ref']);validate_document('resolved_config_v1',config)
        require(config['definition']['family']==row['family'],'calibration matrix family/config mismatch')
        require(binding.get('registration_closure'),'original registration closure required for actual global controls')
        excluded=list(runtime_config.get('excluded_seeds',[]))+list(binding.get('excluded_seeds',[]))
        campaign_ref=binding.get('evaluation_campaign',runtime_config.get('evaluation_campaign'))
        if campaign_ref:excluded.extend(read_ref(campaign_ref)['unseen_seeds'])
        require(read_ref(protocol)['preflight_seed'] not in excluded,'calibration preflight seed overlaps reserved evaluation seeds')
        cases[key]=dict(excluded_seeds=sorted(set(excluded)),config=config,config_ref=row['config_ref'],compiler=NativeCompileCallback(binding['compile_runtime_ref'],root),compile_runtime_ref=binding['compile_runtime_ref'],resource=binding['resource'],registration_closure=binding['registration_closure'])
    catalogs=[read_ref(binding['compile_runtime_ref'])['catalog'] for binding in bindings.values()]
    require(len({ref['sha256'] for ref in catalogs})==1,'shared calibration requires the same source catalog version')
    require(runtime_config.get('annotations_ref'),'staged runtime annotations reference required for promotion')
    effective_matrix=dict(matrix,native_catalog_ref=catalogs[0],annotations_ref=runtime_config['annotations_ref'])
    from .native_device import runtime_execution_devices, runtime_resource_admission
    devices=runtime_execution_devices(runtime_config)
    admission=runtime_resource_admission(runtime_config)
    from .scene_budget import runtime_scene_budget
    budget=runtime_scene_budget(runtime_config,root)
    result=run_calibration_matrix(effective_matrix,cases,root,store=store,slots=slots,resources=capacities,protocol_ref=protocol,resume=resume,checkpoint=out/('jobs-'+campaign+'.json'),execution_devices=devices,resource_admission=admission,scene_budget=budget)
    return seal(out/'reports',dict(result,matrix=matrix_ref,campaign=campaign,code_sha256=code,phase='calibration',training_started=False))
