"""Immutable, revalidated task capability issued only after private checks."""
from dataclasses import dataclass
import json
from pathlib import Path
import random
from task_proposer.artifacts import read_ref, seal
from task_proposer.contracts import require, validate_document, unique
from .qualification import validate_qualification, verify_tree, runtime_external_refs
from .seeds import select_fifteen


@dataclass(frozen=True)
class FrozenTask:
    artifact_root: Path
    index_ref: dict

    def revalidate(self):
        return _validate(read_ref(self.index_ref,self.artifact_root),self.artifact_root)

    @property
    def seeds(self):return self.revalidate()['seeds']

    @property
    def task_id(self):return self.revalidate()['task_id']


def _validate(index,root):
    require(index.get('schema_version')=='frozen_task_index_v1','frozen task index required')
    verify_tree(index,root,allowed_external_refs=runtime_external_refs(index['build_manifest'],root))
    checked=validate_qualification(index['qualification'],index['build_manifest'],root)
    closure=checked['index'].get('registration_closure')
    if closure is not None:
        from .native_registration import load_registration
        registration=load_registration(closure)
        task_family=registration.task_family
        verify_reopen=registration.verify_reopen
    else:
        # Legacy artifacts predate the explicitly frozen registration closure.
        from acv import task_family
        from tools.register_libero_family import verify_reopen
    build=checked['build'];tid=build['task_id'];settings=index['sampler_settings']
    contract=checked['index'].get('task_verification_contract')
    if contract is not None:
        require(settings.get('config_ref')==build['config'],'production task freeze requires distinct initial-state sampling evidence')
        from .task_verification import validate_task_sampling
        validate_task_sampling(read_ref(contract,root),settings)
    require(index['task_id']==tid and settings['config_hash']==build['config']['sha256'],'frozen task/config mismatch')
    require(settings['profile_ref']==checked['profile']['id'] and settings['required_checks']==checked['profile']['required_checks'] and settings['global_report']==checked['index']['global_report'],'sampler used different qualification profile')
    manifest=read_ref(index['seed_manifest'],root);validate_document('seed_manifest_v1',manifest)
    require(manifest['task_id']==tid and manifest['config_hash']==settings['config_hash'],'seed manifest identity mismatch')
    selected=[r['seed'] for r in manifest['selected']]
    checks=index['candidate_checks'];unique([c['seed'] for c in checks],'candidate seed')
    require(manifest['candidate_seed_ids']==sorted(c['seed'] for c in checks),'candidate history missing')
    passed=[]
    for c in checks:
        report=read_ref(c['report'],root);validate_document('verifier_report_v1',report)
        require(report['seed']==c['seed'] and report['task_id']==tid and report['config_hash']==settings['config_hash'] and report['status']==c['status'],'candidate report mismatch')
        if c['status']=='pass':
            require(checked['reports'].get(c['seed'])==c['report'],'passed candidate qualification absent');passed.append(c['seed'])
    require(sorted(passed)==manifest['passed_seed_ids'],'passed seed history mismatch')
    eligible=passed
    if settings.get('config_ref') is not None:
        from .initial_state_diversity import eligible_seed_ids
        require(settings['config_ref']==build['config'],'diversity configuration changed')
        diversity=eligible_seed_ids(config=read_ref(build['config'],root),candidates=checks,root=root,resolution=settings['state_resolution'])
        require(diversity['status']=='ready','initial-state diversity evidence incomplete')
        eligible=diversity['eligible_seed_ids']
    require(selected==select_fifteen(eligible,random.Random(settings['selection_rng_seed'])),'seed retention not uniform from distinct complete candidates')
    require(manifest['selection_rng_seed']==settings['selection_rng_seed'] and not set(selected)&set(settings['excluded']),'seed selection settings changed')
    family=read_ref(index['registered_family'],root)
    task_family.validate(family,task=checked['index']['registered_task'],seeds=selected)
    require(manifest['registration'] in family['registration_evidence'],'seed manifest registration mismatch')
    receipt=read_ref(manifest['registration'],root)
    require(receipt.get('schema_version')=='libero_reset_registration_v1' and receipt.get('family_sha256')==task_family.identity(family) and receipt.get('task')==family['task'] and receipt.get('seed_variants')==family['seed_variants'] and receipt.get('status')=='registered','original native registration receipt required')
    provenance=read_ref(receipt['source_provenance'],root)
    require(provenance.get('source_files') and provenance.get('runtime_options',{}).get('init_mode')=='seeded','native runtime provenance missing')
    for path,digest in provenance['source_files'].items():
        read_ref(dict(path=path,sha256=digest),json_value=False)
    initial=receipt['initial_samples'];reopened=receipt['reopened_samples']
    require(len(initial)==len(reopened)==15,'native initial/reopen capture incomplete')
    by_seed={r['seed']:r for r in family['seed_variants']}
    require(len(receipt['reopen_checks'])==15,'native reopen comparisons missing')
    for row,a,b,comparison in zip(manifest['selected'],initial,reopened,receipt['reopen_checks']):
        require(row['initial_state']==a and row['reopen']==b and row['verification']==checked['reports'][row['seed']],'selected evidence differs from native registration')
        first=read_ref(a,root);second=read_ref(b,root)
        require(first['seed']==row['seed'] and first['task']==family['task'] and first['poses']==by_seed[row['seed']]['poses'],'native capture differs from registered layout')
        require(first['init_mode']=='seeded','saved-state replay cannot qualify')
        require(verify_reopen(first,second)==comparison,'native reopen comparison changed')
    if settings.get('config_ref') is not None:
        from .initial_state_diversity import equivalent_task_states
        config=read_ref(build['config'],root)
        captured=[read_ref(ref,root) for ref in initial]
        for i,first in enumerate(captured):
            for second in captured[i+1:]:
                require(not equivalent_task_states(config,first,second,resolution=settings['state_resolution']),
                        'selected native captures contain duplicate task initial states')
    return dict(task_id=tid,seeds=selected,family=family,manifest=manifest,**checked)


def freeze_task(store,task_id,artifact_root,*,build_manifest,qualification,registered_family,seed_evidence):
    root=Path(artifact_root).resolve()
    checked=validate_qualification(qualification,build_manifest,root)
    require(checked['build']['task_id']==task_id,'freeze task mismatch')
    with store.transaction() as db:
        sampler=db.execute('SELECT * FROM seed_samplers WHERE task_id=?',(task_id,)).fetchone()
        require(sampler and sampler['selected'] is not None and sampler['pending'] is None,'completed seed selection required')
        settings=json.loads(sampler['settings']);selected=json.loads(sampler['selected'])
        candidates=[dict(seed=r['seed'],**json.loads(r['payload'])) for r in db.execute('SELECT seed,payload FROM seed_checks WHERE task_id=? ORDER BY seed',(task_id,))]
    unique([e['seed'] for e in seed_evidence],'seed evidence')
    require(sorted(e['seed'] for e in seed_evidence)==selected,'exact selected seed evidence required')
    require(all(c['seed'] in checked['reports'] for c in candidates if c['status']=='pass'),'passed candidate qualification absent')
    evidence={e['seed']:e for e in seed_evidence};family=read_ref(registered_family,root)
    manifest=dict(schema_version='seed_manifest_v1',example_only=False,task_id=task_id,config_hash=settings['config_hash'],candidate_seed_ids=[c['seed'] for c in candidates],passed_seed_ids=[c['seed'] for c in candidates if c['status']=='pass'],selection_rng_seed=settings['selection_rng_seed'],selection_method='uniform_without_replacement',selected=[dict(seed=s,initial_state=evidence[s]['initial_state'],verification=checked['reports'][s],reopen=evidence[s]['reopen_evidence']) for s in selected],registration=family['registration_evidence'][0],immutable=True)
    index=dict(schema_version='frozen_task_index_v1',task_id=task_id,build_manifest=build_manifest,qualification=qualification,registered_family=registered_family,seed_manifest=seal(root,manifest),sampler_settings=settings,candidate_checks=candidates)
    _validate(index,root)
    return FrozenTask(root,seal(root,index))
