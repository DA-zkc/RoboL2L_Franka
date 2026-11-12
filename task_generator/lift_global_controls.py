"""Strict read-only F01 checker/reset receipt verification, never qualification."""
import copy
import hashlib
import importlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

from task_proposer.artifacts import file_ref,read_ref
from task_proposer.contracts import require,unique
from task_proposer.identity import canonical
from .importers.native_check import FIELDS,compare_models

ORIGINAL_REGISTRATION_SHA='072e66dd1cb04a0e8b8f66ba4c091a3cf7b7f910a8fdbb92bf4d3e786465db57'
GOAL_CASES={'held_and_clear':True,'grasped_below_clearance':False,'lifted_open_gripper':False,'lifted_away_from_gripper':False}
# Set to the exact independent integration helper source when it is finalized.
GOAL_HELPER_SHAS={'eabbba51fd894b7b2a0378a4fb12238b968ff136db7ceb786b3ece5ba0450efe','ae0854017d5eb1d430397590a2331756c1933f76a8f6e89efeb624f6f7fa376f'}


def _finite(value):
    if isinstance(value,dict):
        for child in value.values():_finite(child)
    elif isinstance(value,(list,tuple)):
        for child in value:_finite(child)
    elif type(value) is float:require(math.isfinite(value),'nonfinite native receipt')


def _original_tool(ref=None):
    if ref is None:module=importlib.import_module('tools.register_libero_family')
    else:
        from importlib import util
        import sys
        from types import ModuleType
        require(ref['sha256']==ORIGINAL_REGISTRATION_SHA,'original registration tool source changed');read_ref(ref,json_value=False)
        base=Path(ref['path']).parent.parent
        dependencies=[dict(path=str(base/'acv/tg1.py'),sha256='d9efc9e3f515b067943162a18a45cffda32310b3f2a5977bc59841a8f1ef064f'),dict(path=str(base/'acv/task_family.py'),sha256='1192eae64f37862b69ba7c134d6c2707a256be3ced6c026322f21a3d7d4c7b1d')]
        for source in dependencies:read_ref(source,json_value=False)
        namespace='_tg_lift_registration_'+hashlib.sha256(canonical([ref['sha256'],*[r['sha256'] for r in dependencies]]).encode()).hexdigest()[:16]
        if namespace+'.tool' in sys.modules:return sys.modules[namespace+'.tool']
        package=ModuleType(namespace);package.__path__=[];sys.modules[namespace]=package
        for label,source in zip(('tg1','task_family'),dependencies):
            spec=util.spec_from_file_location(namespace+'.'+label,source['path']);loaded=util.module_from_spec(spec);sys.modules[spec.name]=loaded;spec.loader.exec_module(loaded);setattr(package,label,loaded)
        raw=read_ref(ref,json_value=False).decode();require(raw.count('from acv import task_family')==1,'unrecognized original registration import closure')
        adapted=raw.replace('from acv import task_family','from '+namespace+' import task_family')
        spec=util.spec_from_file_location(namespace+'.tool',ref['path']);module=util.module_from_spec(spec);sys.modules[spec.name]=module
        exec(compile(adapted,ref['path'],'exec'),module.__dict__)
        module._tg_registration_dependency_refs=dependencies
    require(file_ref(module.__file__)['sha256']==ORIGINAL_REGISTRATION_SHA,'original registration tool changed')
    return module


def goal_control_facts(rows,cases,condition_ids,checker_profile):
    """Recompute checker/purity/reset facts from raw observed rows, not status."""
    require(len(rows)==len(cases)==4,'four actual checker cases required')
    unique([row['name'] for row in rows],'observed checker case');unique([case['name'] for case in cases],'source checker case')
    require({case['name']:case['expected_success'] for case in cases}==GOAL_CASES,'source positive/three negative controls changed')
    require({row['name'] for row in rows}==set(GOAL_CASES),'actual checker cases missing')
    by_name={case['name']:case for case in cases}
    for row in rows:
        _finite(row);case=by_name[row['name']]
        require(case['family']=='F01' and type(case['seed']) is int and row['seed']==case['seed'],'checker case family/seed changed')
        observed=row['observed'];values=observed['condition_values']
        require(set(values)==set(condition_ids) and all(type(v) is bool for v in values.values()),'complete actual condition values required')
        require(type(observed['success']) is bool and observed['success']==GOAL_CASES[row['name']] and all(values.values())==observed['success'],'actual checker control disagrees with source case')
        require(observed['checker_profile']==checker_profile and observed['satisfied_edges']==[],'checker profile/order changed')
        require(len(row['queries'])==20 and all(type(x) is bool and x==observed['success'] for x in row['queries']),'twenty actual consistent success queries required')
        before,after=row['before'],row['after']
        require(before==after,'success queries mutated native state or goal history')
        require(before['tracker']['values']==values,'observed goal differs from native tracker')
        for sample in (before,after,row['initial_reset'],row['after_reset']):
            state=sample['native'];require(set(state)=={'time','qpos','qvel','act','ctrl'} and state['qpos'] and state['qvel'],'complete native query/reset state required')
            require(type(state['time']) in (int,float) and math.isfinite(state['time']) and all(isinstance(state[key],list) and all(type(value) in (int,float) and math.isfinite(value) for value in state[key]) for key in ('qpos','qvel','act','ctrl')),'finite numeric native state vectors required')
            tracker=sample['tracker'];require(type(tracker['frame']) is int and tracker['frame']>=0 and set(tracker['values'])==set(condition_ids),'actual goal tracker state missing')
        reset=row['reset_goal'];require(reset['success'] is False and set(reset['condition_values'])==set(condition_ids) and all(x is False for x in reset['condition_values'].values()) and reset['achieved_ids']==[] and reset['satisfied_edges']==[] and reset['checker_profile']==checker_profile,'reset did not clear actual goal')
        require(row['after_reset']==row['initial_reset'],'same-seed reset did not restore native state and empty history')
        require(row['after_reset']['tracker']['achieved']=={} and all(x is False for x in row['after_reset']['tracker']['values'].values()),'reset retained goal history')
    return dict(positive_cases=1,negative_cases=3,case_count=4,pure_queries=80,fresh_case_scenes=4,reset_clears=4,scope='checker_states_only_not_physical_validity_or_reachability')


def reopen_control_facts(registration,family,initial,reopened,*,tool=None):
    """Recompute original tool comparisons for exactly fifteen bound seeds."""
    tool=tool or _original_tool();tool.task_family.validate(family,require_registration=False)
    seeds=[row['seed'] for row in family['seed_variants']]
    require(len(initial)==len(reopened)==len(registration['reopen_checks'])==15,'fifteen initial and fresh reopen captures required')
    require(registration['status']=='registered' and registration['task']==family['task'] and registration['seed_variants']==family['seed_variants'],'original registration/family binding changed')
    require([row['seed'] for row in initial]==[row['seed'] for row in reopened]==[row['seed'] for row in registration['reopen_checks']]==seeds,'missing duplicate reordered or changed seed captures')
    for a,b,variant,comparison in zip(initial,reopened,family['seed_variants'],registration['reopen_checks']):
        _finite(a);_finite(b)
        require(a['init_mode']==b['init_mode']=='seeded' and a['init_state_index'] is None and b['init_state_index'] is None and a['frame']==b['frame']=='world','saved-state/non-world capture cannot attest seeded entry')
        require(a['task']==family['task'] and all(a[key]==variant[key] for key in ('seed','task_type','goal','objects','poses')),'native capture differs from registered variant')
        require(a['target_identity']==family['target_identity'] and a['assets'] and len(a['model_xml_sha256'])==64,'actual native scene/model identity missing')
        require(tool.verify_reopen(a,b)==comparison,'original verify_reopen recomputation changed')
    return dict(seeds=seeds,initial_captures=15,fresh_reopens=15,original_tool_sha256=ORIGINAL_REGISTRATION_SHA,scope='original_seeded_reset_scene_identity_pose_and_repeatability_not_solvability')


def _context(expected_build,root):
    from .qualification import verify_build_tree
    from .native_worker import verify_runtime,NativeCompileCallback
    root=Path(root).resolve();build=verify_build_tree(expected_build,root)
    config=read_ref(build['config'],root);task=config['definition']
    require(task['family']=='F01' and len(task['goal']['conditions'])==len(task['entities'])==1,'receipt helper supports explicit single-object F01 checker fixtures only')
    models=[r for r in build['native_files'] if r['path'].endswith('/native-model/model.xml')];require(len(models)==1,'unique actual exported native model required')
    model=models[0];bundle=Path(model['path']).parent.parent
    request=json.loads((bundle.parent/'request.json').read_bytes());runtime=read_ref(build['runtime_lock'],root);runtime_ref=runtime['proof_native_compile_runtime'];lock=verify_runtime(runtime_ref,root)
    NativeCompileCallback(runtime_ref,root)._output(request,expected=expected_build)
    return dict(root=root,build_ref=expected_build,build=build,config=config,bundle=bundle,original=file_ref(bundle/'build-manifest.json'),model=model,runtime=runtime,runtime_ref=runtime_ref,lock=lock,request=request)


def _registry(ctx,ref):
    require(ref==file_ref(ctx['bundle']/'registry-native.json'),'receipt borrowed another registry')
    registry=read_ref(ref,ctx['root']);require(registry['schema_version']=='generated_suite_registry_v2' and len(registry['suites'])==1,'one actual native registered suite required')
    suite=registry['suites'][0];require(suite['name']==ctx['request']['suite'] and suite['task_name']==ctx['build']['task_id'],'registry task/build identity changed')
    refs=[]
    for pathkey,hashkey in [('native_task_path','native_task_sha256'),('bddl_path','bddl_sha256'),('init_states_path','init_states_sha256')]:
        relative=Path(suite[pathkey]);path=(ctx['bundle']/relative).resolve()
        require(not relative.is_absolute() and path.is_relative_to(ctx['bundle']),'native registry dependency escapes actual build')
        bound=dict(path=str(path),sha256=suite[hashkey]);read_ref(bound,ctx['root'],json_value=False)
        if pathkey!='init_states_path':require(bound in ctx['build']['native_files'],'registry descriptor/BDDL absent from sealed actual build')
        refs.append(bound)
    descriptor=read_ref(refs[0],ctx['root']);require(descriptor['config']==ctx['config'] and descriptor['binding_map']==ctx['build']['binding_map'],'native registry descriptor config/bindings changed')
    return suite,descriptor,refs


def _result(check_id,ctx,facts,refs,reason):
    registry={}
    for ref in refs:
        read_ref(ref,json_value=False);registry['lift:'+hashlib.sha256(canonical(ref).encode()).hexdigest()]=ref
    counts=('positive_cases','negative_cases','pure_queries','reset_clears') if check_id=='goal_checker_controls' else ('initial_captures','fresh_reopens')
    check=dict(check_id=check_id,status='pass',required=True,profile_ref=ctx['config']['verification_profile'],measurements=[dict(name=k,value=facts[k],unit='count') for k in counts],evidence_refs=list(registry),reason=reason)
    return dict(check=check,facts=facts,evidence_registry=registry)


def _execution(ctx,execution):
    lock=ctx['lock'];runtime=Path(lock['runtime_root']);code=Path(lock['code_manifest']['path']).parent
    require(execution['runtime_lock']==ctx['runtime_ref'] and execution['code_manifest']==lock['code_manifest'] and execution['isolation_manifest']==lock['isolation_manifest'] and execution['python']==file_ref(lock['python']) and execution['cwd']==str(runtime),'actual checker runtime/code/interpreter/cwd binding changed')
    registry=file_ref(ctx['bundle']/'registry-native.json');require(execution['registry']==registry,'actual checker startup registry changed')
    env=execution['startup_environment'];expected=dict(LIBERO_CONFIG_PATH=str(runtime/'.libero'),TG_BUNDLE_REGISTRY=registry['path'],MUJOCO_GL='egl',PYOPENGL_PLATFORM='egl',EGL_PLATFORM='device',CUDA_VISIBLE_DEVICES=lock['gpu'],MUJOCO_EGL_DEVICE_ID=lock['egl_device_id'],TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD='1')
    require(all(env.get(k)==v for k,v in expected.items()),'native environment was not bound before checker launch')
    # Legacy helper v1 did not self-record optional Python startup variables.
    # Exact frozen import roots are mandatory in both versions; an explicitly
    # recorded redundant path may name ONLY that same immutable code root.
    if env.get('PYTHONPATH') is not None:require(env['PYTHONPATH']==str(code),'checker Python path differs from exact frozen code root')
    require(execution['mujoco_version']==ctx['runtime']['mujoco'],'native MuJoCo version changed')
    sdk=read_ref(lock['sdk_lock'],ctx['root'])['module_roots'];origins=execution['origins']
    required={'task_generator','task_generator.goals','task_generator.config','task_generator.importers.native_check','runtime_plugins','runtime_plugins.tg_generated_env.native_domain','runtime_plugins.tg_generated_env.procedural_asset','task_proposer',*sdk}
    require(required<=set(origins),'actual frozen checker import origins incomplete')
    refs=[lock['code_manifest'],lock['isolation_manifest'],execution['python'],registry,ctx['runtime_ref']]
    for name,ref in origins.items():
        read_ref(ref,json_value=False);path=Path(ref['path']).resolve();base=Path(sdk[name]) if name in sdk else code
        require(path.is_relative_to(base.resolve()),'actual checker import escaped locked source root');refs.append(ref)
    return refs


def _model_fields(ref,root):
    fields=read_ref(ref,root);require(set(fields)==set(FIELDS) and len(fields)==41,'complete actual41-field model source required');_finite(fields)
    return fields


def validate_goal_controls(receipt_ref,expected_build,root):
    ctx=_context(expected_build,root);r=read_ref(receipt_ref,root)
    require(r.get('schema_version')=='lift_goal_checker_controls_v1' and r.get('status')=='observations_collected' and r.get('qualified') is False and r.get('scope')=='checker_states_only_not_physical_validity_or_reachability','fresh scoped checker control receipt required')
    require(r['build_manifest']==expected_build and r['config']==ctx['build']['config'] and r['exported_model']==ctx['model'],'checker receipt build/config/model changed')
    require(r['helper']['sha256'] in GOAL_HELPER_SHAS and r['execution']['argv'][0]==r['helper']['path'],'unrecognized checker receipt producer source')
    refs=[receipt_ref,expected_build,r['config'],r['helper'],r['cases'],r['exported_model']]+_execution(ctx,r['execution'])
    cases=read_ref(r['cases'],root);expected=_model_fields(r['compiled_exported_fields'],root);refs.append(r['compiled_exported_fields'])
    by_name={c['name']:c for c in cases}
    for row in r['rows']:
        source=by_name[row['name']];require(source.get('build_manifest')==ctx['original'] and Path(source['bundle']).resolve()==ctx['bundle'],'source checker case borrowed another build')
        read_ref(source['source_witness'],root);read_ref(source['case_builder'],json_value=False);refs.extend([source['source_witness'],source['case_builder']])
        witness=read_ref(source['source_witness'],root);require(witness['binding']['config']==ctx['build']['config'] and witness['binding']['build_manifest']==ctx['original'],'checker source witness task/build changed')
        actual=_model_fields(row['model_fields'],root);comparison=compare_models(SimpleNamespace(**expected),SimpleNamespace(**actual));require(comparison['status']=='pass' and row['model_comparison']==comparison,'actual checker live model differs from exported physical model')
        require(row['installed_joint_qpos']==source.get('joint_qpos',{}) and row['installed_joint_qvel']==source.get('joint_qvel',{}),'actual installed checker state differs from hash-bound source case')
        joints=row['joint_bindings'];require(len(joints)==actual['njnt'] and {j['name'] for j in joints}==set(row['installed_joint_qpos']),'complete actual installed native joint inventory required')
        qadr=dadr=0
        for i,joint in enumerate(joints):
            kind=actual['jnt_type'][i];require(joint['id']==i and joint['type']==kind and joint['qpos_adr']==qadr and joint['dof_adr']==dadr and kind in (0,1,2,3),'actual native joint type/address binding changed')
            width=(7,4,1,1)[kind];value=row['installed_joint_qpos'][joint['name']];require(row['before']['native']['qpos'][qadr:qadr+width]==(value if isinstance(value,list) else [value]),'installed source state differs from actual complete native qpos')
            if joint['name'] in row['installed_joint_qvel']:
                velocity=row['installed_joint_qvel'][joint['name']];count=(6,3,1,1)[kind];require(row['before']['native']['qvel'][dadr:dadr+count]==(velocity if isinstance(velocity,list) else [velocity]),'installed source velocity differs from actual native qvel')
            qadr+=width;dadr+=(6,3,1,1)[kind]
        require(qadr==actual['nq'] and dadr==actual['nv'],'actual complete native state dimensions changed')
        refs.append(row['model_fields'])
    task=ctx['config']['definition'];facts=goal_control_facts(r['rows'],cases,{c['id'] for c in task['goal']['conditions']},task['goal']['checker_profile'])
    facts.update(frozen_imports_verified=True,startup_pythonpath=r['execution']['startup_environment'].get('PYTHONPATH','not_self_recorded_by_legacy_helper'))
    return _result('goal_checker_controls',ctx,facts,refs,'actual pinned-helper native positive/three adverse states,41-field fidelity,pure queries and reset clearing independently revalidated')


def validate_reopen_controls(receipt_ref,expected_build,root):
    ctx=_context(expected_build,root);r=read_ref(receipt_ref,root)
    require(r.get('schema_version')=='lift_runtime_reopen_controls_v1' and r.get('qualified') is False and r.get('scope')=='original_seeded_initial_reset_and_fresh_reopen_only','bound original fifteen-seed reopen receipt required')
    require(r['build_manifest']==expected_build and r['runtime_lock']==ctx['runtime_ref'],'reopen controls borrowed another build/runtime')
    require(r['registration_tool']['sha256']==ORIGINAL_REGISTRATION_SHA,'original registration tool source changed');read_ref(r['registration_tool'],json_value=False)
    tool=_original_tool(r['registration_tool']);registration=read_ref(r['registration'],root);family=read_ref(r['family'],root);tool.task_family.validate(family)
    require(registration.get('schema_version')=='libero_reset_registration_v1' and registration['family_sha256']==tool.task_family.identity(family) and r['registration'] in family['registration_evidence'],'original registration/family identity changed')
    suite,descriptor,registry_deps=_registry(ctx,r['registry']);require(family['task']==dict(benchmark='libero-pro',suite=suite['name'],task_id=0) and family['task_type']==ctx['build']['task_id'],'registered task/build changed')
    language=' '.join(ctx['config']['definition']['instruction'].translate(str.maketrans({'(':' ',')':' ',';':' '})).split());require(family['goal']==language,'registered source language/config changed')
    objects={a['entity']:a['category']+':sha256:'+a['procedural_xml']['sha256'] for a in descriptor['assets']};require(family['objects']==objects,'registered source asset identities changed')
    provenance=read_ref(registration['source_provenance'],root);lock=ctx['lock'];sdk=read_ref(lock['sdk_lock'],root);expected_roots={k:v for k,v in sdk['module_roots'].items() if k in ('cap_harness','libero','robosuite')}
    require(provenance['source_roots']==expected_roots and provenance['python_executable']==lock['python'] and provenance['runtime_options']['init_mode']=='seeded' and provenance['runtime_options']['post_settle_steps']==10,'original registration runtime/interpreter/protocol changed')
    expected_files={str(Path(r['registration_tool']['path'])):ORIGINAL_REGISTRATION_SHA}
    for base in expected_roots.values():
        for path in sorted(Path(base).rglob('*.py')):expected_files[str(path)]=file_ref(path)['sha256']
    require(provenance['source_files']==expected_files,'original registration complete runtime source closure changed')
    contract=read_ref(r['registration_contract'],root)
    require(contract['task']==family['task'] and contract['seeds']==[v['seed'] for v in family['seed_variants']] and contract['reopen_tolerances']==dict(position_m=1e-7,rotation_deg=1e-5,joint_qpos=1e-7),'original registration seed/strict tolerance contract changed')
    initial_refs=registration['initial_samples'];reopen_refs=registration['reopened_samples'];require(len(initial_refs)==len(reopen_refs)==15,'original source capture refs incomplete')
    initial=[read_ref(ref,root) for ref in initial_refs];reopened=[read_ref(ref,root) for ref in reopen_refs]
    asset_refs=[]
    bddl=registry_deps[1]
    for snapshot in initial+reopened:
        require(snapshot['assets'].get(bddl['path'])==bddl['sha256'],'native snapshot did not load actual build BDDL')
        require(snapshot['target_identity']==sorted(objects),'actual target identity changed')
        for asset in descriptor['assets']:
            p=asset['procedural_xml'];require(snapshot['assets'].get(p['path'])==p['sha256'],'native capture source asset differs from sealed build')
        for path,sha in snapshot['assets'].items():
            ref=dict(path=path,sha256=sha);read_ref(ref,json_value=False);asset_refs.append(ref)
    facts=reopen_control_facts(registration,family,initial,reopened,tool=tool)
    facts['registration_import_adaptation']='original import routed to own hash-locked task_family/tg1 namespace; function bodies unchanged'
    refs=[receipt_ref,expected_build,ctx['build']['config'],ctx['runtime_ref'],lock['code_manifest'],lock['isolation_manifest'],r['registration'],r['family'],r['registry'],r['registration_contract'],r['registration_tool'],registration['source_provenance'],*registry_deps,*initial_refs,*reopen_refs,*asset_refs]
    refs.extend(dict(path=path,sha256=sha) for path,sha in expected_files.items())
    refs.extend(tool._tg_registration_dependency_refs)
    return _result('runtime_reopen',ctx,facts,refs,'original pinned registration15seed+15fresh captures,source/registry/build/runtime and strict verify_reopen recomputed')


def _rejected(call,expected):
    try:call()
    except ValueError as error:
        require(str(error)==expected,'control failed for an unrelated reason: '+str(error))
        return dict(observed_status='fail',exception_type='ValueError',exception=str(error))
    raise ValueError('intentional adverse control was not detected')


def config_binding_control_facts(original,modified,catalog,*,resolver=None):
    from task_proposer.contracts import validate_document
    if resolver is None:
        from .config import resolve_bindings
        resolver=resolve_bindings
    expected=copy.deepcopy(original);old=original['asset_bindings'][0]['asset_ref'];wrong='asset:intentional_source_binding_mismatch'
    require(old!=wrong,'control source already has invalid identity')
    entity=original['asset_bindings'][0]['entity'];expected['asset_bindings'][0]['asset_ref']=wrong
    next(e for e in expected['definition']['entities'] if e['id']==entity)['asset_ref']=wrong
    require(modified==expected,'binding negative changed unrelated config fields');validate_document('resolved_config_v1',modified)
    resolver(original,catalog,mode='calibration')
    return dict(_rejected(lambda:resolver(modified,catalog,mode='calibration'),'asset provenance mismatch'),control='consistent_config_shape_but_actual_source_asset_ref_mismatch',entity=entity,before=old,after=wrong)


def goal_bad_control_facts(rows,cases,modified,condition_ids,checker_profile):
    goal_control_facts(rows,cases,condition_ids,checker_profile)
    expected=copy.deepcopy(cases);target=next(c for c in expected if c['name']=='grasped_below_clearance');target['expected_success']=True
    require(modified==expected,'goal negative changed unrelated source cases')
    observed=next(r['observed']['success'] for r in rows if r['name']==target['name']);require(observed is False,'bad-label control lacks actual false observation')
    return dict(_rejected(lambda:goal_control_facts(rows,modified,condition_ids,checker_profile),'source positive/three negative controls changed'),control='actual_false_observation_mislabeled_expected_true',case_name=target['name'],actual_observed_success=observed,invalid_expected_success=True)


def reopen_bad_control_facts(initial,original_reopened,modified,*,tool=None):
    tool=tool or _original_tool();tool.verify_reopen(initial,original_reopened)
    expected=copy.deepcopy(original_reopened);subject=sorted(expected['poses'])[0];expected['poses'][subject]['position_m'][0]+=.001
    require(modified==expected,'reopen negative changed unrelated native fields');_finite(modified)
    return dict(_rejected(lambda:tool.verify_reopen(initial,modified),'same-seed fresh reopen did not reproduce the native initial state'),control='actual_fresh_snapshot_copy_one_mm_position_drift',subject=subject,seed=initial['seed'],intentional_drift_m=.001)


def validate_global_negative(control_ref,expected_build,root):
    """Map independently re-executed input faults, leaving untested IDs unknown."""
    import importlib.util
    from .verifier import combine_checks
    ctx=_context(expected_build,root);c=read_ref(control_ref,root);require(c.get('schema_version')=='lift_global_bad_control_v1' and c.get('qualified') is False and c['build_manifest']==expected_build,'bound unqualified global bad control required')
    cid=c['check_id'];refs=[control_ref,expected_build,ctx['build']['config'],ctx['runtime_ref']];config_ref=ctx['build']['config'];task=ctx['config']['definition']
    if cid=='config_bindings':
        require(c['source_config']==ctx['build']['config'] and c['native_catalog']==ctx['lock']['catalog'],'config bad control borrowed another native source')
        code=Path(ctx['lock']['code_manifest']['path']).parent;source_ref=file_ref(code/'task_generator/config.py')
        spec=importlib.util.spec_from_file_location('_tg_actual_config_control_'+source_ref['sha256'],source_ref['path']);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        modified=read_ref(c['modified_config'],root);catalog=read_ref(c['native_catalog'],root)
        facts=config_binding_control_facts(ctx['config'],modified,catalog,resolver=module.resolve_bindings);config_ref=c['modified_config'];refs.extend([c['source_config'],c['native_catalog'],c['modified_config'],source_ref])
    elif cid=='goal_checker_controls':
        good=validate_goal_controls(c['source_receipt'],expected_build,root);receipt=read_ref(c['source_receipt'],root);cases=read_ref(receipt['cases'],root);modified=read_ref(c['modified_cases'],root)
        facts=goal_bad_control_facts(receipt['rows'],cases,modified,{x['id'] for x in task['goal']['conditions']},task['goal']['checker_profile']);refs.extend([c['source_receipt'],c['modified_cases'],*good['evidence_registry'].values()])
    elif cid=='runtime_reopen':
        good=validate_reopen_controls(c['source_receipt'],expected_build,root);receipt=read_ref(c['source_receipt'],root);registration=read_ref(receipt['registration'],root)
        require(c['initial'] in registration['initial_samples'] and c['original_reopened'] in registration['reopened_samples'],'reopen negative source sample not registered')
        facts=reopen_bad_control_facts(read_ref(c['initial'],root),read_ref(c['original_reopened'],root),read_ref(c['modified_reopened'],root),tool=_original_tool(receipt['registration_tool']));refs.extend([c['source_receipt'],c['initial'],c['original_reopened'],c['modified_reopened'],*good['evidence_registry'].values()])
    else:raise ValueError('unsupported global input negative control')
    require(c['observed_exception']=={k:facts[k] for k in ('exception_type','exception')},'bad control exception differs from actual independent recomputation')
    registry={}
    for ref in refs:
        read_ref(ref,json_value=False);registry['lift:'+hashlib.sha256(canonical(ref).encode()).hexdigest()]=ref
    check=dict(check_id=cid,status='fail',required=True,profile_ref=ctx['config']['verification_profile'],measurements=[],evidence_refs=list(registry),reason='intentional source-bound input control independently rejected: '+facts['exception'])
    required=['config_bindings','native_model_fidelity','goal_checker_controls','runtime_reopen']
    report=combine_checks(task['task_id'],config_ref['sha256'],None,ctx['config']['verification_profile'],required,[check])
    return dict(report=report,case=dict(check_id=cid,status='detected',expected_status='fail',observed_status='fail',config=config_ref),facts=facts,evidence_registry=registry,qualified=False,profile_enabled=False)
