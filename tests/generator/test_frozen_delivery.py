"""Offline metadata tests only; fabricated evidence never establishes native validity."""
import copy
import json
from pathlib import Path
import unittest
import tempfile
from task_proposer.artifacts import seal, file_ref, read_ref
from task_proposer.store import OuterStore
from task_generator.sampling import SeedSampler
from task_generator.verifier import combine_checks


def bundle(tmp_path,*,calibration_only=False,export_native=True,distinct_calibration=True):
    """Synthetic private evidence for exercising fail-closed gates."""
    from acv.task_family import identity
    root=tmp_path.resolve(); root.mkdir(exist_ok=True)
    def put(v):return seal(root,v)
    cfg=json.loads((Path(__file__).parents[1]/'fixtures/outer/05-generator-resolved.json').read_text())['config']
    def production(v):
        if isinstance(v,dict):
            for k,x in v.items():
                if k=='example_only':v[k]=False
                else:production(x)
        elif isinstance(v,list):
            for x in v:production(x)
    production(cfg);tid=cfg['definition']['task_id']; config=put(cfg)
    store=OuterStore(root/'outer.sqlite')
    entries=[dict(task_id=t,family=f,purpose='coverage',gap_id=f,semantic_fingerprint=f) for t,f in [(tid,'F03'),('other','F01'),('third','F02')]]
    store.reserve_batch('batch',entries);lease=store.take_worker('worker');store.finish_worker(lease,'generated')
    profile=dict(id=cfg['verification_profile'],enabled=True,required_checks=dict(global_checks=['native_model_fidelity'],seed_checks=['physics','oracle']))
    pref=put(profile); ev=put(dict(scope='synthetic_offline_fixture'))
    calibration_configs={}
    def calibration_report(task,seed,check_ids,status):
        case_config=copy.deepcopy(cfg);case_config['definition']['task_id']=task
        if distinct_calibration and task=='calibration-b':case_config['initialization_parameters'][0]['position_m'][0]+=0.001
        calibration_configs[task]=put(case_config)
        return put(combine_checks(task,calibration_configs[task]['sha256'],seed,profile['id'],check_ids,[dict(check_id=c,status=status,required=True,profile_ref=profile['id'],measurements=[],evidence_refs=['fixture'],reason='offline calibration fixture') for c in check_ids]))
    good=[dict(task_id=t,seed=i,evidence=calibration_report(t,i,['physics','oracle'],'pass')) for t in ['calibration-a','calibration-b'] for i in range(20)]
    bad=[dict(check_id=c,status='detected',expected_status='fail',observed_status='fail',evidence=calibration_report('bad-'+c,0,[c],'fail')) for c in ['physics','oracle']]
    bad += [dict(check_id='oracle',kind=k,status='detected',expected_status='unknown',observed_status='unknown',evidence=calibration_report('bad-'+k,0,['oracle'],'unknown')) for k in ['ik_search_miss','path_search_miss']]
    for case in good:
        case['config']=calibration_configs[case['task_id']]
    for case in bad:
        report_data=read_ref(case['evidence'])
        case['config']=calibration_configs[report_data['task_id']]
    calibration=put(dict(schema_version='environment_calibration_v1',profile_ref=profile['id'],profile_sha256=pref['sha256'],status='pass',required_checks=profile['required_checks'],evidence_refs=[ev],evidence_registry=dict(fixture=ev),good_cases=good,bad_cases=bad))
    xml=root/'scene.xml';xml.write_text('<mujoco/>')
    build=dict(schema_version='build_manifest_v1',example_only=False,task_id=tid,task_fingerprint='a'*64,config=config,runtime_lock=put({'version':'offline'}),compiler_version='offline-fixture',native_files=[file_ref(xml)],asset_manifests=[put({'asset':'offline'})],binding_map=[dict(entity=e['id'],body=e['id'],joints=[],sites=[],geoms=[]) for e in cfg['definition']['entities']],checker_implementation=put({'checker':'offline'}))
    native=root/'native-task.json';native.write_text(json.dumps(dict(schema_version='native_task_v2',config=cfg,calibration_only=calibration_only)))
    bddl=root/'task.bddl';bddl.write_text('(define offline_fixture)')
    if not export_native:build['native_files']=[]
    build['native_files'] += [file_ref(native),file_ref(bddl)]
    from task_generator.importers.native_check import FIELDS
    comparison=put(dict(status='pass',exported_mjcf=file_ref(xml),checks=[dict(field=f,**{'pass':True}) for f in FIELDS]))
    bref=put(build)
    from task_proposer.identity import task_identity
    for case in good:
        cc=read_ref(case['config'])
        cb=dict(build,task_id=cc['definition']['task_id'],config=case['config'],task_fingerprint=task_identity(cc['definition'],cc)['resolved_fingerprint'])
        case['build_manifest']=put(cb)
    calibration=put(dict(schema_version='environment_calibration_v1',profile_ref=profile['id'],profile_sha256=pref['sha256'],status='pass',required_checks=profile['required_checks'],evidence_refs=[ev],evidence_registry=dict(fixture=ev),good_cases=good,bad_cases=bad))
    states=root/'init-states.json';states.write_text('[[0,1]]')
    registry=put(dict(schema_version='generated_suite_registry_v2',suites=[dict(name='offline',task_name='fixture',native_task_path=native.name,native_task_sha256=file_ref(native)['sha256'],bddl_path=bddl.name,bddl_sha256=file_ref(bddl)['sha256'],init_states_path=states.name,init_states_sha256=file_ref(states)['sha256'])]))
    from runtime_plugins.freeze_code import freeze_code
    source=root/'offline-source'
    for package in ('task_generator','task_proposer','runtime_plugins'):
        (source/package).mkdir(parents=True);(source/package/'__init__.py').write_text('# offline fixture')
    plugin=freeze_code(source,root/'code-cache');plugin_ref=file_ref(Path(plugin['root'])/'runtime-code-manifest.json')
    def report(seed):
        ids=profile['required_checks']['global_checks' if seed is None else 'seed_checks']
        return put(combine_checks(tid,config['sha256'],seed,profile['id'],ids,[dict(check_id=i,status='pass',required=True,profile_ref=profile['id'],measurements=[],evidence_refs=['model','comparison'] if i=='native_model_fidelity' else ['fixture'],reason="offline metadata fixture") for i in ids]))
    glob=report(None);sampler=SeedSampler(store,tid,root,config_hash=config['sha256'],profile_ref=profile['id'],required_checks=profile['required_checks'],global_report=glob,selection_rng_seed=72,chunk_size=20)
    refs={}
    for seed in sampler.next_block():refs[seed]=report(seed);sampler.record(refs[seed])
    selected=sampler.finish_block()['selected']
    from tests.family_helpers import family
    fam=family(root,task=dict(benchmark='libero-pro',suite='offline',task_id=0),first_seed=1001)
    for row,s in zip(fam['seed_variants'],selected):row['seed']=s
    # Never used as native evidence outside this private fixture.
    initial_refs=[];reopen_refs=[];comparisons=[];evidence=[]
    from tools.register_libero_family import verify_reopen
    for row in fam['seed_variants']:
        s=row['seed']
        snap=dict(seed=s,task=fam['task'],task_type=fam['task_type'],goal=fam['goal'],objects=fam['objects'],target_identity='fixture',assets={},model_xml_sha256=file_ref(xml)['sha256'],init_mode='seeded',init_state_index=None,frame='world',poses=row['poses'],joints={})
        initial=put(snap);reopen=put(snap)
        initial_refs.append(initial);reopen_refs.append(reopen);comparisons.append(verify_reopen(snap,snap))
        evidence.append(dict(seed=s,initial_state=initial,reopen_evidence=reopen))
    from task_proposer.identity import canonical
    fam=json.loads(canonical(fam))
    provenance=put(dict(source_files={str(native):file_ref(native)['sha256']},runtime_options=dict(init_mode='seeded')))
    receipt=put(dict(source_provenance=provenance,schema_version='libero_reset_registration_v1',family_sha256=identity(fam),task=fam['task'],status='registered',seed_variants=fam['seed_variants'],initial_samples=initial_refs,reopened_samples=reopen_refs,reopen_checks=comparisons))
    fam['registration_evidence']=[receipt]
    qualification=put(dict(schema_version='environment_qualification_v1',example_only=False,task_id=tid,config_hash=config['sha256'],build_manifest=bref,profile=pref,calibration=calibration,plugin_manifest=plugin_ref,native_model_comparison=comparison,native_registry=registry,registered_task=fam['task'],global_report=glob,evidence_registry=dict(fixture=ev,model=file_ref(xml),comparison=comparison),seed_reports=[dict(seed=s,report=r) for s,r in refs.items()]))
    return store,dict(task_id=tid,artifact_root=root,build_manifest=bref,qualification=qualification,registered_family=put(fam),seed_evidence=evidence)


class FrozenTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()

    def test_freeze_binds_selection_and_rechecks_bytes(self):
        from task_generator.freeze import freeze_task
        store,kwargs=bundle(self.root);frozen=freeze_task(store,**kwargs)
        self.assertEqual(len(frozen.seeds),15)
        frozen.revalidate()
        Path(kwargs['seed_evidence'][0]['initial_state']['path']).write_text('tampered')
        with self.assertRaisesRegex(ValueError,'hash'):frozen.revalidate()

    def test_missing_required_profile_check_never_freezes(self):
        from task_generator.freeze import freeze_task
        from task_proposer.artifacts import read_ref
        store,kwargs=bundle(self.root);q=read_ref(kwargs['qualification']);p=read_ref(q['profile'])
        p['required_checks']['seed_checks'].append('missing_native_oracle');q['profile']=seal(self.root,p)
        kwargs['qualification']=seal(self.root,q)
        with self.assertRaises(ValueError):freeze_task(store,**kwargs)

    def test_reopen_wrong_seed_never_freezes(self):
        from task_generator.freeze import freeze_task
        store,kwargs=bundle(self.root);kwargs['seed_evidence'][0]['reopen_evidence']=seal(self.root,dict(seed=0,status='pass'))
        with self.assertRaises(ValueError):freeze_task(store,**kwargs)
