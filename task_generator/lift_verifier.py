"""Strict offline F01 measurement reports; never enables or qualifies a profile."""
from .physics import PHYSICS_CHECKS
from .verifier import combine_checks

# Root ruling 2026-11-11: normative responsibilities had no frozen machine IDs.
GLOBAL_CHECKS=('config_bindings','native_model_fidelity','goal_checker_controls','runtime_reopen')
SEED_CHECKS=(*PHYSICS_CHECKS,'reset_rgb','goal_false_at_reset','initial_conditions','initial_hold_stability','oracle.key_poses','oracle.local_approach','oracle.attached_lift','oracle.grasp_hold')


def unknown_report(task_id,config_hash,profile_id,seed,reason):
    required=GLOBAL_CHECKS if seed is None else SEED_CHECKS
    return combine_checks(task_id,config_hash,seed,profile_id,required,[dict(check_id=cid,status='unknown',required=True,profile_ref=profile_id,measurements=[],evidence_refs=[],reason=reason) for cid in required])

import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path
from task_proposer.artifacts import read_ref,file_ref
from task_proposer.contracts import require,validate_document
from task_proposer.identity import canonical
from .importers.native_check import FIELDS
from . import lift_measurements as measures


def evidence_id(ref):return 'lift:'+hashlib.sha256(canonical(ref).encode()).hexdigest()


def register(registry,ref):
    read_ref(ref,json_value=False);eid=evidence_id(ref)
    require(eid not in registry or registry[eid]==ref,'evidence registry identity conflict');registry[eid]=ref
    return eid


def _same_numeric(a,b):
    if isinstance(a,dict) and isinstance(b,dict):return set(a)==set(b) and all(_same_numeric(a[k],b[k]) for k in a)
    if isinstance(a,list) and isinstance(b,list):return len(a)==len(b) and all(_same_numeric(x,y) for x,y in zip(a,b))
    if measures.finite(a) and measures.finite(b):return math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12)
    return type(a)==type(b) and a==b


def validate_origin_inventory(origins,sdk,code_root,code_manifest,numpy_origin):
    """Use verified inventories and a caller-derived actual-runtime NumPy Ref."""
    required={'task_generator.physics','task_generator.geometry','task_generator.kinematics','task_proposer.contracts','runtime_plugins.tg_generated_env.native_domain',*sdk['module_roots'],'numpy'}
    require(required<=set(origins),'complete actual measurement source origins required')
    code_root=Path(code_root).resolve()
    for name,ref in origins.items():
        read_ref(ref,json_value=False);path=Path(ref['path']).resolve()
        require(path==Path(ref['path']),'canonical actual source origin path required')
        if name=='numpy':
            require(ref==numpy_origin,'NumPy origin differs from the actual locked native interpreter');continue
        owners=[key for key in sdk['module_roots'] if name==key or name.startswith(key+'.')]
        if owners:
            owner=max(owners,key=len);root=Path(sdk['module_roots'][owner]).resolve()
            require(path.is_relative_to(root),'actual SDK module escaped its verified root: '+name)
            relative=owner+'/'+path.relative_to(root).as_posix()
            require(sdk['files'].get(relative)==ref['sha256'],'actual SDK module differs from its locked relative-file inventory: '+name)
        else:
            require(any(name==key or name.startswith(key+'.') for key in ('task_generator','task_proposer','runtime_plugins')) and path.is_relative_to(code_root),'actual core origin escaped frozen code root: '+name)
            relative=path.relative_to(code_root).as_posix()
            require(code_manifest['files'].get(relative)==ref['sha256'],'actual core origin differs from frozen file manifest: '+name)
    return True


def validate_measurement_execution(execution,verified_lock):
    """The report decoder must use the same actual native interpreter/NumPy."""
    native_prefix=Path(verified_lock['python']).parent.parent.resolve()
    require(Path(sys.prefix).resolve()==native_prefix,'report process is not the actual locked native interpreter')
    actual_python=file_ref(sys.executable);locked_python=file_ref(verified_lock['python'])
    require(actual_python==locked_python and actual_python['sha256']==verified_lock['python_sha256'],'actual native interpreter bytes changed')
    require(execution['python']==locked_python and execution['code_manifest']==verified_lock['code_manifest'] and execution['isolation_manifest']==verified_lock['isolation_manifest'],'measurement runtime/code/interpreter source lock changed')
    numpy=importlib.import_module('numpy');actual_numpy=file_ref(numpy.__file__)
    sdk=read_ref(verified_lock['sdk_lock']);manifest=read_ref(verified_lock['code_manifest']);code_root=Path(verified_lock['code_manifest']['path']).parent
    return validate_origin_inventory(execution['origins'],sdk,code_root,manifest,actual_numpy)


def validate_native_binding(supplement,dynamic):
    binding=dynamic['binding'];native=binding['native_binding']
    require(supplement.get('schema_version')=='lift_native_binding_v1','actual native binding sidecar required')
    require(supplement['config']==binding['config'] and supplement['build_manifest']==binding['build_manifest'] and supplement['execution']==binding['execution'],'supplement task/build/execution mismatch')
    require(supplement['model_fields_sha256']==native['model_fields_sha256'],'supplement actual model hash mismatch')
    fields=supplement['model_fields']
    require(set(fields)==set(FIELDS) and len(fields)==41 and hashlib.sha256(canonical(fields).encode()).hexdigest()==supplement['model_fields_sha256'],'actual41-field model data missing or changed')
    target=supplement['target'];velocity=native['target_velocity_binding'];arrays=supplement['native_binding_arrays']
    require(target['subject']==velocity['subject'] and target['body_id']==velocity['body_id'] and target['joint_id']==velocity['joint_id'] and target['joint_name']==velocity['joint_name'],'supplement subject/joint binding changed')
    body=target['body_id'];joint=target['joint_id']
    require(target['parent_body_id']==arrays['body_parentid'][body]==0 and target['joint_type']=='free' and fields['jnt_type'][joint]==0 and arrays['jnt_bodyid'][joint]==body,'supplement actual top-level free body proof missing')
    require(target['qpos_indices']==list(range(arrays['jnt_qposadr'][joint],arrays['jnt_qposadr'][joint]+7)) and target['qvel_indices']==list(range(arrays['jnt_dofadr'][joint],arrays['jnt_dofadr'][joint]+6)) and target['qvel_indices']==velocity['linear_dof_indices']+velocity['angular_dof_indices'],'supplement native qpos/dof address mismatch')
    require(len(arrays['body_parentid'])==fields['nbody'] and len(arrays['geom_bodyid'])==fields['ngeom'] and len(arrays['jnt_bodyid'])==fields['njnt'],'native binding array dimensions changed')
    qadr=0;dadr=0
    for index,kind in enumerate(fields['jnt_type']):
        require(arrays['jnt_qposadr'][index]==qadr and arrays['jnt_dofadr'][index]==dadr,'native joint address/type closure inconsistent')
        require(kind in (0,1,2,3),'unknown native joint type');qadr+=(7,4,1,1)[kind];dadr+=(6,3,1,1)[kind]
    require(qadr==fields['nq'] and dadr==fields['nv'],'native qpos/dof dimensions inconsistent')
    geoms=target['collision_geometry'];require(sorted(g['geom_id'] for g in geoms)==sorted(native['object_geom_ids']),'complete physical target geometry binding required')
    for geom in geoms:
        gid=geom['geom_id'];require(geom['type']=='box' and fields['geom_type'][gid]==6 and geom['name']==native['geom_names'][gid] and len(geom['corners_local_m'])==8,'source-supported actual box geometry required')
        require(_same_numeric(geom['half_size_m'],fields['geom_size'][gid][:3]),'native box dimensions changed')
        center,rotation,orientation=measures.native_geom_pose(fields,arrays,gid,ancestor=body)
        require(_same_numeric(center,geom['center_local_m']) and _same_numeric(rotation,geom['rotation_local']),'native target box transform changed')
        import itertools
        expected=[[a+b for a,b in zip(center,measures.rotate(orientation,list(corner)))] for corner in itertools.product(*[[-size,size] for size in geom['half_size_m']])]
        require(all(any(_same_numeric(point,candidate) for candidate in geom['corners_local_m']) for point in expected),'native target box corners changed')
    robot=supplement['robot'];descendants={robot['root_body_id']}
    while True:
        expanded=descendants|{i for i,p in enumerate(arrays['body_parentid']) if i and p in descendants}
        if expanded==descendants:break
        descendants=expanded
    require(sorted(descendants)==sorted(robot['body_ids']) and sorted(i for i,b in enumerate(arrays['geom_bodyid']) if b in descendants)==sorted(robot['geom_ids']),'actual robot geometry closure changed')
    support=supplement['support'];require(support['geom_type']=='box' and len(support['geom_ids'])==len(support['geom_names'])==1 and measures.norm(support['normal'])>0,'actual support geometry required')
    gid=support['geom_ids'][0];require(native['geom_names'][gid]==support['geom_names'][0] and fields['geom_type'][gid]==6 and _same_numeric(fields['geom_size'][gid][:3],support['half_size_m']),'support native geometry mismatch')
    require(_same_numeric(measures.norm(support['normal']),1.),'unit support normal required')
    center,rotation,orientation=measures.native_geom_pose(fields,arrays,gid)
    normal=[rotation[i][2] for i in range(3)];point=[a+b*support['half_size_m'][2] for a,b in zip(center,normal)]
    require(_same_numeric(center,support['center_m']) and _same_numeric(rotation,support['rotation']) and _same_numeric(normal,support['normal']) and _same_numeric(point,support['point_m']),'actual native support plane/footprint changed')
    require(support['relation']==dict(kind='on',subject=target['subject'],target='workspace.table'),'unsupported source initial support relation')
    return supplement


class LiftReportProducer:
    """Read-only factory. Reports are measurements, never a qualification token."""
    def __init__(self,run_binding_ref,artifact_root):
        self.run_ref=run_binding_ref;self.root=Path(artifact_root).resolve();self.run=read_ref(run_binding_ref)
        require(self.run['schema_version']=='calibration_batch_binding_v1' and self.run.get('qualified') is False,'frozen unqualified measurement run required')
        self.cap_profile=read_ref(self.run['profile']);require(self.cap_profile.get('enabled') is False and self.cap_profile.get('stage')=='calibration_caps_not_production_thresholds','explicit disabled measurement-cap source required')
        require(len(self.run['planned'])==len({(label,seed) for label,seed in self.run['planned']}),'duplicate planned calibration identity')
        ref=self.run['helpers']['audit_lift_oracle.py'];read_ref(ref,json_value=False)
        spec=importlib.util.spec_from_file_location('validated_lift_measurement_contract',ref['path']);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        self.helper=module;self._builds={};self._supplements={};self._runtime_locks={}

    @property
    def draft_profile(self):
        return dict(id=self.cap_profile['profile_ref'],enabled=False,required_checks=dict(global_checks=list(GLOBAL_CHECKS),seed_checks=list(SEED_CHECKS)))

    def _build(self,label):
        if label in self._builds:return self._builds[label]
        from .native_worker import NativeCompileCallback,verify_runtime
        entry=self.run['builds'][label];bundle=Path(entry['bundle'])
        request=json.loads((bundle.parent/'request.json').read_bytes())
        require(request['runtime_lock']==entry['runtime_lock'] and entry['model_fields']==41,'actual41-field compile runtime required')
        locked=verify_runtime(entry['runtime_lock'],self.root)
        NativeCompileCallback(entry['runtime_lock'],self.root)._output(request,expected=entry['build'])
        build=read_ref(entry['build']);original=read_ref(file_ref(bundle/'build-manifest.json'));config=read_ref(build['config'])
        require(build['task_id']==entry['task_id'] and original['config']==build['config'],'run/compiler task/config changed')
        self.helper.calibration_subject(config)
        self._builds[label]=(entry,build,original,config);self._runtime_locks[label]=locked
        return self._builds[label]

    def load_sample(self,label,seed,dynamic_ref,path_ref,*,supplemental_native_binding_ref=None,path_helper_ref=None):
        require((label,seed) in {(a,b) for a,b in self.run['planned']},'unplanned measurement seed cannot enter calibration')
        entry,build,original,config=self._build(label)
        dynamic=read_ref(dynamic_ref);path=read_ref(path_ref);binding=dynamic.get('binding',{})
        require(dynamic.get('schema_version')=='private_lift_dynamic_witness_v4' and path.get('schema_version')=='private_lift_path_witness_v4','fresh v4b dynamic/path evidence required')
        require(dynamic['seed']==path['seed']==binding['seed']==seed and binding['config']==build['config'] and binding['build_manifest']==file_ref(Path(entry['bundle'])/'build-manifest.json'),'measurement seed/config/build changed')
        require(binding['execution']['isolation_manifest']==self.run['isolation'] and read_ref(binding['execution']['code_manifest'])['code_sha256']==self.run['code'],'measurement runtime/code changed')
        validate_measurement_execution(binding['execution'],self._runtime_locks[label])
        for name in ('physics','geometry','kinematics'):
            source=binding['execution']['origins']['task_generator.'+name]
            require(source['sha256']==file_ref(Path(importlib.import_module('task_generator.'+name).__file__))['sha256'],'measurement checker version differs from report checker')
        require(binding['contract_helper']==self.run['helpers']['audit_lift_oracle.py'] and binding['helper'] in [self.run['helpers'][name] for name in ('audit_lift_oracle.py','audit_lift_oracle_vertical.py')],'measurement helper closure changed')
        expected_helper=path_helper_ref or self.run['helpers']['audit_lift_paths.py'];read_ref(expected_helper,json_value=False)
        require(path['binding']['helper']==expected_helper and path['dynamic_evidence']==dynamic_ref,'path helper/dynamic evidence mismatch')
        for key in ('build_manifest','config','profile','contract_helper','execution','native_binding','seed','protocol'):
            require(path['binding'][key]==binding[key],'independent path/native binding mismatch: '+key)
        require(binding['profile']==self.run['profile'],'measurement borrowed another physical-cap source')
        supplement=None
        if supplemental_native_binding_ref is not None:
            key=(label,supplemental_native_binding_ref['sha256'])
            read_ref(supplemental_native_binding_ref,json_value=False)
            if key not in self._supplements:
                value=read_ref(supplemental_native_binding_ref);self.helper.verify_binding_files(value);validate_native_binding(value,dynamic);self._supplements[key]=value
            supplement=self._supplements[key]
            require(supplement['config']==binding['config'] and supplement['build_manifest']==binding['build_manifest'] and supplement['model_fields_sha256']==binding['native_binding']['model_fields_sha256'] and supplement['execution']==binding['execution'],'supplement native model/config binding changed across seeds')
            require(supplement['exported_model'] in original['native_files'],'supplement exported model does not belong to actual build')
            source=read_ref(supplement['source_witness']);require(source['binding']['native_binding']['model_fields_sha256']==binding['native_binding']['model_fields_sha256'] and source['binding']['config']==binding['config'],'supplement source witness/config mismatch')
        applied=dynamic['metadata']['applied_physics_profile']
        if supplement is not None:
            recomputed=measures.recompute_caps(self.cap_profile,supplement)
            require(_same_numeric(recomputed,applied),'actual native sidecar/trusted cap reconstruction differs from measured profile')
        self.helper.validate_dynamic_witness(dynamic,expected_binding=path['binding'],applied_profile=applied,allowed_producers=[self.run['helpers'][name] for name in ('audit_lift_oracle.py','audit_lift_oracle_vertical.py')])
        self.helper.verify_reset_rgb(dynamic['reset_rgb'])
        actual=[row for row in dynamic['rows'] if row['phase'] in ('approach','descend')]
        require(len(path['approach'])==len(actual) and all(p['phase']==d['phase'] and p['time']==d['time'] for p,d in zip(path['approach'],actual)),'path segment timing/coverage changed')
        for row in dynamic['rows']:
            require(set(row['physics'])>={'finite','mass_inertia_valid','max_prismatic_violation_m','max_revolute_violation_rad','target_collision_present','contacts','target_positions_m'},'actual raw native physical measurements missing')
        registry={}
        refs=[self.run_ref,dynamic_ref,path_ref,entry['build'],binding['build_manifest'],binding['config'],self.run['profile'],dynamic['reset_rgb']['raw_npz'],binding['execution']['code_manifest'],binding['execution']['origins']['task_generator.physics'],expected_helper,*build['native_files']]
        if supplemental_native_binding_ref is not None:refs.append(supplemental_native_binding_ref)
        ids=[register(registry,ref) for ref in refs]
        return dict(label=label,seed=seed,entry=entry,build=build,config=config,dynamic=dynamic,path=path,supplement=supplement,dynamic_ref=dynamic_ref,path_ref=path_ref,registry=registry,evidence_ids=ids,cap_profile=applied,feature_m=measures.native_feature(supplement) if supplement is not None else applied['target_feature_m'],pair_max_depth_m=measures.pair_depths(dynamic),model_fields_sha256=binding['native_binding']['model_fields_sha256'])

    def seed_report(self,label,seed,dynamic_ref,path_ref,*,evaluation_profile_ref,supplemental_native_binding_ref=None,path_helper_ref=None,player_entry_ref=None,entry_run_ref=None):
        entry,build,original,config=self._build(label)
        profile_id=config['verification_profile'];registry={};diagnostics=[]
        try:
            sample=self.load_sample(label,seed,dynamic_ref,path_ref,supplemental_native_binding_ref=supplemental_native_binding_ref,path_helper_ref=path_helper_ref)
            evaluation=read_ref(evaluation_profile_ref);validate_evaluation(evaluation,sample['cap_profile'])
            register(sample['registry'],evaluation_profile_ref)
            checks,observations=evaluate_seed(sample,evaluation,evaluation_profile_ref,profile_id)
            if player_entry_ref is not None:
                from .lift_entry import load_player_entry,merge_entry_checks
                player_entry=load_player_entry(self,sample,player_entry_ref,entry_run_ref,evaluation_profile_ref)
                checks,entry_observations=merge_entry_checks(checks,player_entry,sample,evaluation,profile_id)
                observations['actual_player_entry']=entry_observations
            registry=sample['registry']
            result=combine_checks(entry['task_id'],build['config']['sha256'],seed,profile_id,SEED_CHECKS,checks)
        except (ValueError,KeyError,OSError,ImportError,TypeError,IndexError) as error:
            result=unknown_report(entry['task_id'],build['config']['sha256'],profile_id,seed,'actual evidence unavailable or invalid: '+str(error))
            diagnostics.append(str(error));observations={}
        return dict(report=result,evidence_registry=registry,observations=observations,diagnostics=diagnostics,qualified=False,profile_enabled=False,scope='native_necessary_conditions_and_finite_witnesses_not_qualification')

    def threshold_candidates(self,index_ref,*,supplemental_native_binding_refs):
        index=read_ref(index_ref);require(index['run_binding']==self.run_ref and index.get('qualified') is False,'calibration index/run binding changed')
        require(index.get('pending_count')==0 and index['completed_count']==index['planned_count']==len(self.run['planned']),'incomplete calibration observations cannot fit a threshold')
        records={(r['label'],r['seed']):r for r in index['results']}
        require(len(records)==len(index['results']) and set(records)=={tuple(item) for item in self.run['planned']},'missing/duplicate/unplanned calibration result')
        samples=[];identities=set();cases={};registry={}
        for (label,seed),row in sorted(records.items()):
            require(row.get('dynamic') and row.get('path'),'actual calibration measurement references missing')
            sample=self.load_sample(label,seed,row['dynamic'],row['path'],supplemental_native_binding_ref=supplemental_native_binding_refs.get(label))
            require(sample['supplement'] is not None,'actual native cap binding required to calibrate numeric pair limits')
            require(sample['dynamic']['status']=='pass' and sample['path']['status']=='pass','unknown/failed probe is an observation, not a good calibration case')
            samples.append(sample);registry.update(sample['registry']);cases.setdefault(label,[]).append(seed)
            identities.add((sample['build']['config']['sha256'],sample['build']['task_fingerprint']))
        require(len(cases)>=2 and len(identities)>=2 and all(len(seeds)>=20 and len(seeds)==len(set(seeds)) for seeds in cases.values()),'two distinct physical calibration tasks and twenty distinct seeds each required')
        physics,candidates=measures.fit_physics_evaluation(samples)
        candidates.update(source_index=index_ref,run_binding=self.run_ref,case_seeds=cases,physical_identities=[list(value) for value in sorted(identities)],source_refs=[register(registry,index_ref)],required_checks=self.draft_profile['required_checks'],pending_bad_controls=list(GLOBAL_CHECKS)+list(SEED_CHECKS),reset_scope='direct_wrapper_reset_before_actual_adapter_post_settle')
        return dict(physics=physics,candidates=candidates,evidence_registry=registry,qualified=False,profile_enabled=False)

    def global_report(self,label,seed,dynamic_ref,path_ref,*,supplemental_native_binding_ref=None,path_helper_ref=None,goal_controls_ref=None,reopen_controls_ref=None):
        entry,build,original,config=self._build(label);profile_id=config['verification_profile'];registry={};diagnostics=[]
        checks=[]
        try:
            sample=self.load_sample(label,seed,dynamic_ref,path_ref,supplemental_native_binding_ref=supplemental_native_binding_ref,path_helper_ref=path_helper_ref)
            registry=sample['registry'];evidence=sample['evidence_ids']
            checks.append(_check('config_bindings','pass',profile_id,evidence,'actual finalized compile/config/helper/runtime chain independently revalidated read-only'))
            checks.append(_check('native_model_fidelity','pass',profile_id,evidence,'actual exported native model comparison and complete41-field compile proof revalidated',[_measurement('compared_native_fields',len(FIELDS),'count')]))
        except (ValueError,KeyError,OSError,ImportError,TypeError,IndexError) as error:
            diagnostics.append(str(error))
        for cid,ref in [('goal_checker_controls',goal_controls_ref),('runtime_reopen',reopen_controls_ref)]:
            if ref is not None:
                try:
                    from .lift_global_controls import validate_goal_controls,validate_reopen_controls
                    validate=validate_goal_controls if cid=='goal_checker_controls' else validate_reopen_controls
                    control=validate(ref,entry['build'],self.root);check=control['check']
                    require(check['check_id']==cid and check['profile_ref']==profile_id and check['required'] is True,'global control check identity/profile changed')
                    for key,artifact in control['evidence_registry'].items():require(register(registry,artifact)==key,'global control evidence identity changed')
                    require(check['evidence_refs'] and all(key in registry for key in check['evidence_refs']),'global control evidence reference unresolved')
                    checks.append(check);continue
                except (ValueError,KeyError,OSError,ImportError,TypeError,IndexError) as error:diagnostics.append(cid+': '+str(error))
            checks.append(_check(cid,'unknown',profile_id,[],'separate actual control/reopen receipt missing or rejected; no status-only fallback'))
        report=combine_checks(entry['task_id'],build['config']['sha256'],None,profile_id,GLOBAL_CHECKS,checks)
        return dict(report=report,evidence_registry=registry,diagnostics=diagnostics,qualified=False,profile_enabled=False)

    def batch_reports(self,index_ref,*,evaluation_profile_ref,supplemental_native_binding_refs,path_evaluation_index_ref=None,player_entry_index_ref=None,entry_run_ref=None,global_controls_refs=None):
        """Keep raw cap calibration separate from selected-profile native replays."""
        index=read_ref(index_ref)
        require(index['run_binding']==self.run_ref and index.get('qualified') is False and index.get('pending_count')==0,'complete exact source measurement index required')
        planned={tuple(item) for item in self.run['planned']}
        records={(row['label'],row['seed']):row for row in index['results']}
        require(len(records)==len(index['results'])==index['completed_count']==index['planned_count']==len(planned) and set(records)==planned,'source calibration coverage changed')
        helper_ref=None;paths={key:row['path'] for key,row in records.items()};registry={};source_refs=[self.run_ref,index_ref,evaluation_profile_ref]
        if path_evaluation_index_ref is not None:
            evaluated=read_ref(path_evaluation_index_ref);replay=read_ref(evaluated['run_binding'])
            require(evaluated.get('schema_version')=='private_calibrated_path_index_v1' and evaluated.get('qualified') is False and evaluated.get('profile_enabled') is False and evaluated['pending_count']==0,'complete disabled calibrated native path index required')
            require(replay.get('schema_version')=='private_path_evaluation_run_v1' and replay['source_run']==self.run_ref and replay['source_index']==index_ref and replay['evaluation_profile']==evaluation_profile_ref,'native path replay source/evaluation changed')
            new={(row['label'],row['seed']):row for row in evaluated['results']}
            require(len(new)==len(evaluated['results'])==evaluated['completed_count']==evaluated['planned_count']==len(planned) and set(new)==planned,'calibrated native path coverage changed')
            require(all(row['dynamic']==records[key]['dynamic'] for key,row in new.items()),'path replay borrowed another measured dynamic state')
            helper_ref=replay['helper'];paths={key:row['path'] for key,row in new.items()};source_refs.extend([path_evaluation_index_ref,evaluated['run_binding'],helper_ref])
        entries={}
        if player_entry_index_ref is not None:
            entry_index=read_ref(player_entry_index_ref)
            require(entry_run_ref is not None and entry_index['run_binding']==entry_run_ref and entry_index.get('qualified') is False and entry_index['pending_count']==0,'complete externally bound actual entry index required')
            entries={(row['label'],row['seed']):row['player_entry'] for row in entry_index['results']}
            require(len(entries)==len(entry_index['results'])==entry_index['completed_count']==entry_index['planned_count']==len(planned) and set(entries)==planned,'actual entry complete planned coverage changed')
            source_refs.extend([player_entry_index_ref,entry_run_ref])
        for ref in source_refs:register(registry,ref)
        global_controls_refs={} if global_controls_refs is None else global_controls_refs
        require(set(global_controls_refs)<={label for label,seed in planned} and all(set(refs)<={'goal_checker_controls','runtime_reopen'} for refs in global_controls_refs.values()),'unplanned global control inputs')
        bundles=[];reports=[];expected=[];global_labels=set()
        for (label,seed),row in sorted(records.items()):
            kwargs=dict(supplemental_native_binding_ref=supplemental_native_binding_refs.get(label),path_helper_ref=helper_ref)
            result=self.seed_report(label,seed,row['dynamic'],paths[label,seed],evaluation_profile_ref=evaluation_profile_ref,player_entry_ref=entries.get((label,seed)),entry_run_ref=entry_run_ref,**kwargs)
            bundles.append(dict(label=label,**result));reports.append(result['report']);registry.update(result['evidence_registry'])
            identity=(result['report']['task_id'],result['report']['config_hash']);expected.append((*identity,seed))
            if label not in global_labels:
                controls=global_controls_refs.get(label,{})
                global_result=self.global_report(label,seed,row['dynamic'],paths[label,seed],goal_controls_ref=controls.get('goal_checker_controls'),reopen_controls_ref=controls.get('runtime_reopen'),**kwargs)
                bundles.append(dict(label=label,**global_result));reports.append(global_result['report']);registry.update(global_result['evidence_registry']);expected.append((*identity,None));global_labels.add(label)
        return dict(schema_version='lift_measurement_report_bundle_v1',draft_profile=self.draft_profile,reports=bundles,evidence_registry=registry,aggregation=aggregate_reports(reports,expected),qualified=False,profile_enabled=False,source_refs=source_refs,reset_scope='actual_original_LiberoAdapter_entry_plus_separate_v4_oracle_rollout' if entries else 'direct_wrapper_reset_not_actual_LiberoAdapter_post_settle_entry')


def validate_evaluation(chosen,caps):
    required={'profile_ref','max_penetration_m','max_revolute_violation_rad','max_prismatic_violation_m','workspace_bounds_m','allowed_contact_depth_m'}
    require(set(chosen)==required and chosen['profile_ref']==caps['profile_ref'],'explicit matching numeric physics evaluation profile required')
    for key in ('max_penetration_m','max_revolute_violation_rad','max_prismatic_violation_m'):
        require(measures.finite(chosen[key]) and 0<=chosen[key]<=caps[key],'evaluation threshold exceeds actual native cap')
    require(chosen['workspace_bounds_m']==caps['workspace_bounds_m'],'evaluation workspace changed')
    for key in set(chosen['allowed_contact_depth_m'])|set(caps.get('allowed_contact_depth_m',{})):
        parts=key.split(':');require(len(parts)==2 and all(p.isdigit() and str(int(p))==p for p in parts) and int(parts[0])<int(parts[1]),'invalid native geom pair')
        value=chosen['allowed_contact_depth_m'].get(key,chosen['max_penetration_m'])
        require(measures.finite(value) and 0<=value<=caps.get('allowed_contact_depth_m',{}).get(key,caps['max_penetration_m']),'evaluation pair limit exceeds actual native cap')


def _measurement(name,value,unit):return dict(name=name,value=value,unit=unit)


def _check(check_id,status,profile_id,evidence,reason,measurements=()):
    return dict(check_id=check_id,status=status,required=True,profile_ref=profile_id,measurements=list(measurements),evidence_refs=evidence,reason=reason)


def _support_observations(dynamic,supplement,evaluation):
    if supplement is None:return None
    support=supplement['support'];rows=dynamic['rows'];initial=rows[0];tail=[rows[i] for i in dynamic['initial_hold_observations']['tail_row_indices']]
    normal=support['normal'];point=support['point_m'];center=support['center_m'];rotation=support['rotation'];half=support['half_size_m']
    corners=measures.object_world_corners(initial,supplement)
    gap=min(measures.dot(measures.subtract(corner,point),normal) for corner in corners)
    footprint=all(all(abs(sum(rotation[axis][i]*(corner[axis]-center[axis]) for axis in range(3)))<=half[i]+measures.geometry_floor(measures.native_feature(supplement)) for i in (0,1)) for corner in corners)
    target={g['geom_id'] for g in supplement['target']['collision_geometry']};table=set(support['geom_ids'])
    def supported(row):
        return any(set(c['pair'])&target and set(c['pair'])&table and c['normal_force_n']>0 and c['signed_distance_m']<=0 and -c['signed_distance_m']<=evaluation['allowed_contact_depth_m'].get(':'.join(map(str,sorted(c['pair']))),evaluation['max_penetration_m']) for c in row['object_contacts'])
    return dict(initial_bottom_plane_gap_m=gap,initial_footprint_inside_table=footprint,tail_support_contact_observed=bool(tail) and all(supported(row) for row in tail),scope='actual_wrapper_reset_geometry_and_hold_contact_not_adapter_entry')


def _bilateral_force(row,binding):
    native=binding['native_binding'];names=native['geom_names'];pads=[{names.index(name) for name in group} for group in native['pad_names']];objects=set(native['object_geom_ids'])
    found=[False,False]
    for contact in row['object_contacts']:
        pair=set(contact['pair'])
        require(len(pair)==2 and all(type(i) is int and 0<=i<len(names) for i in pair) and measures.finite(contact['signed_distance_m']) and measures.finite(contact['normal_force_n']),'actual finite bound contact force required')
        if contact['signed_distance_m']<=0 and contact['normal_force_n']>0 and pair&objects:
            for index,pad in enumerate(pads):found[index]=found[index] or bool(pair&pad)
    return all(found)


def path_results(dynamic,path,evaluation,evaluation_profile_ref):
    """Evaluate only a finite native candidate under its exact selected profile."""
    parameters=path.get('search_parameters',{})
    bound=(path.get('evaluation_profile')==evaluation_profile_ref and path.get('evaluated_physics_profile')==evaluation and parameters.get('max_penetration_m')==evaluation['max_penetration_m'] and parameters.get('allowed_contact_depth_m')==evaluation['allowed_contact_depth_m'] and parameters.get('sweep_translation_step_m')==.005 and parameters.get('sweep_rotation_step_rad')==math.radians(2))
    def measured(parts):
        return bool(parts) and all(p.get('status')=='pass' and type(p.get('samples_checked')) is int and p['samples_checked']>=2 for p in parts)
    attached=path.get('attached_lift',{})
    result={'oracle.local_approach':bound and measured([p['result'] for p in path.get('approach',[])]),'oracle.attached_lift':bound and attached.get('scope')=='kinematic_attached_collision_witness_not_dynamic_grasp_proof' and measured([attached])}
    poses=path.get('key_poses',[])
    okay=(bound and parameters.get('attempts')==8 and parameters.get('max_iterations')==100 and parameters.get('position_tolerance_m')==.002 and parameters.get('rotation_tolerance_rad')==math.radians(5) and len(poses)==3 and {p.get('role') for p in poses}=={'pregrasp','grasp','lift'})
    for pose in poses:
        phase=dict(pregrasp='approach',grasp='descend',lift='grasp_hold').get(pose.get('role'));source=[row for row in dynamic['rows'] if row['phase']==phase]
        require(source and pose.get('phase')==phase and pose.get('source_qpos_sha256')==hashlib.sha256(json.dumps(source[-1]['qpos'],separators=(',',':')).encode()).hexdigest() and pose.get('target_position_m')==source[-1]['eef'] and pose.get('target_rotation')==dynamic['metadata']['target_rotation'],'key-pose native configuration/target binding changed')
        outcome=pose['result'];okay=okay and outcome.get('status')=='pass' and measures.finite(outcome.get('position_error_m')) and 0<=outcome['position_error_m']<=.002 and measures.finite(outcome.get('rotation_error_rad')) and 0<=outcome['rotation_error_rad']<=math.radians(5)
    result['oracle.key_poses']=okay
    return result


def aggregate_reports(reports,expected_identities):
    """Summarize report scope without converting incomplete evidence to pass."""
    expected=[tuple(item) for item in expected_identities]
    require(expected and len(set(expected))==len(expected),'unique expected report identities required')
    seen=set();unknown={'global':set(),'seed':set()};failed={'global':set(),'seed':set()}
    for report in reports:
        validate_document('verifier_report_v1',report)
        identity=(report['task_id'],report['config_hash'],report['seed'])
        require(identity in expected and identity not in seen,'duplicate or unplanned report identity')
        seen.add(identity);scope=report['scope'];required=GLOBAL_CHECKS if report['seed'] is None else SEED_CHECKS
        require(scope==('global' if report['seed'] is None else 'seed') and {c['check_id'] for c in report['checks']}==set(required),'global/seed required checks cannot be mixed or omitted')
        status=combine_checks(report['task_id'],report['config_hash'],report['seed'],report['checks'][0]['profile_ref'],required,report['checks'])['status']
        require(status==report['status'],'report status contradicts actual check statuses')
        for check in report['checks']:
            if check['status']=='unknown':unknown[scope].add(check['check_id'])
            if check['status']=='fail':failed[scope].add(check['check_id'])
    missing=[list(item) for item in expected if item not in seen]
    return dict(schema_version='lift_measurement_aggregation_v1',status='fail' if any(failed.values()) else 'unknown' if missing or any(unknown.values()) else 'pass',qualified=False,profile_enabled=False,expected_report_count=len(expected),observed_report_count=len(reports),missing_reports=missing,unknown_checks={k:sorted(v) for k,v in unknown.items()},failed_checks={k:sorted(v) for k,v in failed.items()},scope='necessary_conditions_and_local_witnesses_only_not_qualification')


def evaluate_seed(sample,evaluation,evaluation_profile_ref,profile_id):
    """Consume only the factory's validated sample; no task-level pass shortcut."""
    dynamic=sample['dynamic'];path=sample['path'];supplement=sample['supplement'];rows=dynamic['rows'];evidence=sample['evidence_ids']+[evidence_id(evaluation_profile_ref)]
    checks=[];append=lambda cid,status,why,values=():checks.append(_check(cid,status,profile_id,evidence,why,values))
    for cid,key in [('native_state_finite','finite'),('mass_inertia_valid','mass_inertia_valid'),('collision_geometry','target_collision_present')]:
        require(all(type(row['physics'][key]) is bool for row in rows),'actual native physical boolean missing')
        okay=all(row['physics'][key] for row in rows)
        append(cid,'pass' if okay else 'fail','actual native measurement at every recorded wrapper control state',[_measurement('states_checked',len(rows),'count')])
    maxima={key:max(row['physics'][key] for row in rows) for key in ('max_revolute_violation_rad','max_prismatic_violation_m')}
    require(all(measures.finite(v) and v>=0 for v in maxima.values()),'finite measured joint-bound excess required')
    append('joint_limits','pass' if all(value<=evaluation[key] for key,value in maxima.items()) else 'fail','measured actual joint excess versus unchanged frozen boundcap',[_measurement(key,value,'rad' if key.endswith('rad') else 'm') for key,value in maxima.items()])
    excess=max([depth-evaluation['allowed_contact_depth_m'].get(pair,evaluation['max_penetration_m']) for pair,depth in sample['pair_max_depth_m'].items()]+[0.])
    append('penetration','unknown' if supplement is None else 'pass' if excess<=0 else 'fail','actual per-pair depth re-evaluated under selected profile' if supplement is not None else 'native geometry cap binding absent',[_measurement('max_penetration_excess',excess,'m')])
    lo,hi=evaluation['workspace_bounds_m'];positions=[p for row in rows for p in row['physics']['target_positions_m']]
    require(positions and all(isinstance(p,list) and len(p)==3 and all(measures.finite(v) for v in p) for p in positions),'actual finite native target positions required')
    okay=all(all(a<=v<=b for a,v,b in zip(lo,p,hi)) for p in positions)
    append('target_workspace','pass' if okay else 'fail','actual measured target positions inside the frozen workspace')
    append('reset_rgb','unknown','wrapper-reset raw NPZ independently decoded; actual adapter-entry RGB evidence missing')
    initial=rows[0];condition_ids={c['id'] for c in sample['config']['definition']['goal']['conditions']}
    require(set(initial['goal']['condition_values'])==condition_ids and all(type(value) is bool for value in initial['goal']['condition_values'].values()),'initial checker condition observations incomplete')
    wrapper_goal_false=initial['goal']['success'] is False and all(not value for value in initial['goal']['condition_values'].values())
    append('goal_false_at_reset','unknown','wrapper-reset goal observed; actual adapter-entry post-settle goal evidence missing')
    support=_support_observations(dynamic,supplement,evaluation);hold=measures.summarize_initial_hold(dynamic,supplement)
    values=[_measurement(k,v,'rad' if k.endswith('rad') else 'rad/s' if k.endswith('rad_s') else 'm/s' if k.endswith('m_s') else 's' if k.endswith('_s') else 'm') for k,v in hold.items() if v is not None]
    # Direct wrapper.reset precedes the Player adapter's native post-settle10.
    # Even sufficient geometry must not claim the actual Player entry state.
    append('initial_conditions','unknown','wrapper_reset conditions only; actual LiberoAdapter seeded entry/post-settle observation absent',[] if support is None else [_measurement('wrapper_initial_bottom_plane_gap',support['initial_bottom_plane_gap_m'],'m')])
    append('initial_hold_stability','unknown','actual wrapper initial_hold measured; adapter-entry scope identity still missing',values)
    native_paths=path_results(dynamic,path,evaluation,evaluation_profile_ref)
    if supplement is None:native_paths={cid:False for cid in native_paths}
    for cid,okay in native_paths.items():
        append(cid,'pass' if okay else 'unknown','native finite candidate under exact selected profile' if okay else 'required native pose/path/profile/scope evidence absent or finite search missed')
    grasp=[row for row in rows if row['phase']=='grasp_hold']
    held=supplement is not None and bool(grasp) and all(row['goal']['success'] is True and set(row['goal']['condition_values'])==condition_ids and all(value is True for value in row['goal']['condition_values'].values()) and row['grasped'] is True and _bilateral_force(row,dynamic['binding']) for row in grasp)
    append('oracle.grasp_hold','pass' if held else 'unknown','actual goal truth, native grasp and positive bilateral pad forces at every grasp_hold sample',[_measurement('grasp_hold_samples',len(grasp),'count'),_measurement('grasp_hold_duration',dynamic['grasp_hold_observations']['observed_hold_duration_s'],'s')])
    return checks,dict(reset_scope='direct_wrapper_reset_pre_adapter_postsettle10',wrapper_reset_rgb_status=dynamic['reset_rgb']['status'],wrapper_goal_false_at_reset=wrapper_goal_false,wrapper_initial_hold=hold,wrapper_initial_support=support,formal_entry_initial_conditions='unknown',formal_entry_stability='unknown')
