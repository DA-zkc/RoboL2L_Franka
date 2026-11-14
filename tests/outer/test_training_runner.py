"""Offline host subprocess contracts; these tests make no API or native calls."""
import json
import tempfile
import unittest
from pathlib import Path
from task_proposer.artifacts import file_ref, read_ref, seal


class ExistingTrainingHostTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root/'original'; (self.repo/'reproduction').mkdir(parents=True)
        self.api = self.repo/'reproduction/api_agent.py'
        self.api.write_text("def provider():\n return {'RATS_ISAAC_MODEL':'gpt-6-astra','RATS_ISAAC_BASE_URL':'https://example.invalid','RATS_ISAAC_API_KEY':'never-log-this-test-secret'}\n")
        self.client = self.repo/'reproduction/client_env.json'; self.client.write_text('{}')
        self.launch = self.repo/'reproduction/launch_codex.py'
        # Same host entrypoint/argv contract, but no external model. Exercises the
        # actual adapter, subprocess/event evidence and crash reconciliation.
        self.launch.write_text('''import argparse,json,subprocess,os
from pathlib import Path
from api_agent import provider
REPO=Path("unused"); DATA=Path("unused")
def main():
 p=argparse.ArgumentParser();p.add_argument('--prompt',type=Path);p.add_argument('--work',type=Path);p.add_argument('--audit',type=Path);p.add_argument('--gpu',type=int);p.add_argument('--resume');a=p.parse_args()
 c=provider();a.audit.mkdir(parents=True,exist_ok=True)
 env=os.environ.copy();env['ASPIRE_API_KEY']=c['RATS_ISAAC_API_KEY']
 (a.audit/'launch.json').write_text(json.dumps({'model':c['RATS_ISAAC_MODEL']}))
 cmd=['codex','exec','--skip-git-repo-check','-C',str(a.work),'--add-dir',str(REPO),'--add-dir',str(DATA),'--json','--output-last-message',str(a.audit/'final.txt'),'-']
 with a.prompt.open() as source:r=subprocess.run(cmd,stdin=source,env=env)
 (a.audit/'exit.json').write_text(json.dumps({'exit_code':r.returncode}))
 raise SystemExit(r.returncode)
''')
        self.codex = self.root/'codex'
        self.codex.write_text('''#!/usr/bin/env python3
import json,sys,os
from pathlib import Path
args=sys.argv;out=Path(args[args.index('--output-last-message')+1]);
with (out.parent/'invocations.log').open('a') as log:log.write('started\\n')
out.write_text('{"answer":"model owned"}')
print(json.dumps({'type':'thread.started','thread_id':'actual-test-thread'}),flush=True)
print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'completed test tool round'}}),flush=True)
(out.parent/'observed-environment.json').write_text(json.dumps({k:os.environ[k] for k in ['LIBERO_CONFIG_PATH','TG_BUNDLE_REGISTRY','CUDA_VISIBLE_DEVICES','MUJOCO_EGL_DEVICE_ID']}))
'''); self.codex.chmod(0o700)
        self.runtime = self.root/'isolated'; (self.runtime/'.libero').mkdir(parents=True); (self.runtime/'.venv-libero/bin').mkdir(parents=True)
        self.registry=seal(self.root,{'suites':[]})
        self.prompt=self.root/'original-worker.md';self.prompt.write_text('Original frozen public Player package.\n')
        self.work=self.root/'player-task';self.work.mkdir()

    def host(self):
        from task_generator.training_runner import ExistingCodexHost, freeze_existing_host
        ref=freeze_existing_host(self.root,launch=file_ref(self.launch),api_agent=file_ref(self.api),client_env=file_ref(self.client),codex=file_ref(self.codex))
        return ExistingCodexHost(ref,self.root)

    def run_host(self,host,**changes):
        params=dict(prompt=file_ref(self.prompt),model_contract={'id':'gpt-6-astra','reasoning_effort':'high'},work=self.work,audit=self.root/'session',runtime_root=self.runtime,registry=self.registry,gpu='3',data_root=self.work,main_root=Path(__file__).resolve().parents[2])
        params.update(changes);return host.run(**params)

    def test_actual_child_event_and_completed_artifact_resume_without_another_host(self):
        events=[];host=self.host();result=self.run_host(host,on_started=events.append)
        self.assertEqual(len(events),1);self.assertEqual(read_ref(events[0])['thread_id'],'actual-test-thread')
        self.assertEqual(result['status'],'agent_returned')
        execution=read_ref(result['execution'])
        self.assertEqual(execution['command'][0],str(self.codex))
        self.assertEqual(execution['command'][-3:], ['-c', 'model_reasoning_effort="high"', '-'])
        self.assertEqual(execution['environment']['TG_BUNDLE_REGISTRY'],self.registry['path'])
        self.assertEqual(execution['runtime_root'],str(self.runtime))
        self.assertIn(str(self.runtime),execution['command'])
        self.assertEqual(read_ref(result['final'],json_value=False),b'{"answer":"model owned"}')
        self.assertEqual(self.run_host(host,on_started=events.append),result)
        self.assertEqual(len(events),2,'reconciliation reuses the exact original dispatch receipt')
        self.assertEqual(events[0],events[1])
        observed=json.loads((self.root/'session/observed-environment.json').read_text())
        self.assertEqual(observed['LIBERO_CONFIG_PATH'],str(self.runtime/'.libero'))
        self.assertEqual(observed['TG_BUNDLE_REGISTRY'],self.registry['path'])
        self.assertEqual(observed['CUDA_VISIBLE_DEVICES'],'3')
        for p in (self.root/'session').glob('*.json'):
            self.assertNotIn('never-log-this-test-secret',p.read_text())

    def test_native_jit_cache_uses_writable_player_workspace(self):
        from unittest.mock import patch
        import os
        self.codex.write_text(self.codex.read_text().replace("'MUJOCO_EGL_DEVICE_ID']", "'MUJOCO_EGL_DEVICE_ID','NUMBA_CACHE_DIR']"))
        with patch.dict(os.environ,{'NUMBA_CACHE_DIR':'/unwritable/shared-cache'}):
            result=self.run_host(self.host())
        observed=json.loads((self.root/'session/observed-environment.json').read_text())
        cache=Path(observed['NUMBA_CACHE_DIR'])
        self.assertTrue(cache.is_relative_to(self.work))
        self.assertTrue(cache.is_dir())
        (cache/'write-probe').write_text('writable')
        self.assertEqual(read_ref(result['execution'])['environment']['NUMBA_CACHE_DIR'],str(cache))

    def test_thread_id_without_model_output_never_counts_as_started(self):
        self.codex.write_text('#!/usr/bin/env python3\nprint(\'{"type":"thread.started","thread_id":"only-process"}\')\n')
        events=[]
        with self.assertRaisesRegex(ValueError,'model event'):
            self.run_host(self.host(),on_started=events.append)
        self.assertEqual(events,[])
        with self.assertRaisesRegex(ValueError,'incomplete|uncertain'):
            self.run_host(self.host())

    def test_crash_after_host_exit_recovers_without_a_new_model_session(self):
        from unittest.mock import patch
        from task_generator.training_runner import publish
        host=self.host()
        def crash(path,raw):
            if Path(path).name=='completed.json':raise SystemExit('outer runner crashed after actual host exit')
            return publish(path,raw)
        with patch('task_generator.training_runner.publish',side_effect=crash):
            with self.assertRaises(SystemExit):self.run_host(host)
        recovered=self.run_host(host)
        self.assertEqual(recovered['status'],'agent_returned')
        self.assertEqual((self.root/'session/invocations.log').read_text().count('started'),1)

    def test_model_and_source_drift_fail_before_subprocess(self):
        host=self.host()
        for contract in ({'id':'different','reasoning_effort':'high'},{'id':'gpt-6-astra','reasoning_effort':'low'}):
            with self.assertRaisesRegex(ValueError,'model|effort'):
                self.run_host(host,model_contract=contract)
        self.assertFalse((self.root/'session').exists())
        self.launch.write_text('# drift')
        with self.assertRaisesRegex(ValueError,'hash'):
            self.run_host(host)

    def test_changed_retry_prompt_rejects_and_preserves_original_result(self):
        host=self.host();result=self.run_host(host)
        self.prompt.write_text('changed after paid session')
        with self.assertRaisesRegex(ValueError,'changed|conflict'):
            self.run_host(host)
        self.assertEqual(read_ref(result['final'],json_value=False),b'{"answer":"model owned"}')


class OriginalLoopDriverTests(unittest.TestCase):
    def test_ac_prompt_does_not_serialize_private_family_or_native_request(self):
        from task_generator.training_runner import ac_input
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);base=root/'base.md';base.write_text('Frozen original AC prompt')
            rev=root/'revision.md';rev.write_text('Frozen original revision')
            history=root/'history.json';history.write_text('{}')
            request={'request_id':'r1','round':1,'max_rounds':5,'round_policy':'early_stop','prompts':[file_ref(base),file_ref(rev)],'family_contract':{'path':'PRIVATE_NATIVE_ASSETS_XML'},'private_oracle':'NEVER_MODEL_INPUT','current_baseline':{'path':'baseline.json'},'prior_rounds':[],'required_revision_evidence':[]}
            text=ac_input(request,history)
            self.assertIn('Frozen original AC prompt',text);self.assertIn(str(history),text)
            self.assertNotIn('PRIVATE_NATIVE_ASSETS_XML',text);self.assertNotIn('NEVER_MODEL_INPUT',text)
            self.assertIn('r1',text)

    def test_host_return_does_not_skip_original_player_audit(self):
        from task_generator.training_runner import advance_original
        class Store:
            def baseline_ready(self,branch):raise ValueError('original Player final audit missing')
        with self.assertRaisesRegex(ValueError,'original Player final audit'):
            advance_original(Store(),'b',{'phase':'baseline','round':1}, {'status':'agent_returned'})


if __name__=='__main__':unittest.main()

class RunnerPhaseTests(unittest.TestCase):
    def test_baseline_job_creates_missing_player_workspace(self):
        from task_generator.training_runner import phase_job
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();package=root/'worker.md';package.write_text('original handoff')
            task=root/'run/libero-pro/generated/task_0'
            handoff=dict(package=str(package),package_sha256=file_ref(package)['sha256'],model_contract={'id':'gpt-6-astra','reasoning_effort':'high'},fresh_agent_session_required=True,baseline_task=str(task))
            state=dict(branch='b',phase='baseline',round=1,model='gpt-6-astra',effort='high',template={'run_root':str(root/'run')},rounds=[{'baseline_handoff':handoff}])
            job=phase_job(state,root/'store',root/'audit')
            self.assertTrue(job['work'].is_dir());self.assertEqual(job['prompt'],file_ref(package))

    def test_baseline_job_uses_exact_original_package_and_each_guided_is_fresh(self):
        from task_generator.training_runner import phase_job
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve(); public=root/'run';public.mkdir(); task=public/'task';task.mkdir()
            package=task/'worker.md';package.write_text('ORIGINAL PUBLIC PACKAGE\n')
            cycle=root/'store/branches/b/round-01/cycle';cycle.mkdir(parents=True)
            handoff=dict(package=str(package),package_sha256=file_ref(package)['sha256'],model_contract={'id':'gpt-6-astra','reasoning_effort':'high'},fresh_agent_session_required=True,baseline_task=str(task))
            state=dict(branch='b',phase='baseline',round=1,model='gpt-6-astra',effort='high',template={'run_root':str(public),'aspire_root':str(root)},rounds=[{'baseline_handoff':handoff}])
            job=phase_job(state,root/'store',root/'private')
            self.assertEqual(job['prompt'],file_ref(package));self.assertEqual(job['work'],task)
            self.assertNotIn('resume',job)
            state['phase']='guided';state['rounds'][0]['guided_handoff']=dict(handoff,player={'aspire_root':str(root),'run_root':str(public),'benchmark':'libero-pro','suite':'generated','task_id':0,'gpu':'3'},actual_agent_session_verified=False)
            guided=phase_job(state,root/'store',root/'private')
            self.assertNotEqual(guided['audit'],job['audit'])
            self.assertEqual(guided['work'],public/'libero-pro/generated/task_0')
            state['rounds'][0]['guided_handoff']['fresh_agent_session_required']=False
            with self.assertRaisesRegex(ValueError,'fresh'):
                phase_job(state,root/'store',root/'private')

    def test_ac_model_final_is_checked_by_original_submit_and_verifier(self):
        from task_generator.training_runner import advance_original
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);answer=seal(root,{'request_id':'actual-request','candidate':{'guidance':{'strategic':'s','tactical':'t'}}})
            class Store:
                def submit_ac(self,branch,response,path):
                    self.call=(branch,response,path)
                    return {'phase':'guided'}
                def verify(self,branch):
                    self.verified=branch
                    raise ValueError('original V rejects incomplete guided Player')
            store=Store();guided=root/'fresh-guided'
            result={'status':'agent_returned','final':answer}
            state=advance_original(store,'b',{'phase':'ac'},result,guided_run_root=guided)
            self.assertEqual(store.call[1]['request_id'],'actual-request');self.assertEqual(store.call[2],guided)
            with self.assertRaisesRegex(ValueError,'original V'):
                advance_original(store,'b',state,result)

class FrozenTrainingImportTests(unittest.TestCase):
    def test_frozen_outer_directory_is_not_original_main_source(self):
        from unittest.mock import patch
        import task_generator.training_runner as runner
        with tempfile.TemporaryDirectory() as folder:
            fake_outer=Path(folder)/'outer-code-hash/task_generator/training_runner.py'
            with patch.object(runner,'__file__',str(fake_outer)):
                binding=runner.original_main_binding()
            actual=Path(__file__).resolve().parents[2]
            self.assertEqual(binding['root'],str(actual))
            self.assertEqual(set(binding['files']), runner.protected_main_inventory(actual))
            for name in ('player/session_scan.py', 'acv/review.py', 'acv/v_metrics.py',
                         'acv/evidence.py', 'acv/verifier-agent.md', 'acv/revision-agent.md',
                         'acv/prompts/06-purposeful-interaction-revised.md'):
                self.assertIn(name, binding['files'])
            self.assertEqual(binding['files']['player/entry.py'],file_ref(actual/'player/entry.py'))
            self.assertNotEqual(binding['root'],str(fake_outer.parents[1]))

    def test_actual_import_inventory_rejects_mutable_outer_and_wrong_player(self):
        from task_generator.training_host_child import validate_import_inventory
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();expected={}
            for name in ('player','acv','cap_harness','task_generator','task_proposer','runtime_plugins'):
                file=root/name/'__init__.py';file.parent.mkdir();file.write_text('# '+name)
                expected[name]=file_ref(file)
            binding={'python':str(root/'native/bin/python'),'prefix':str(root/'native'),'imports':expected}
            observed={'python':binding['python'],'prefix':binding['prefix'],'imports':expected}
            validate_import_inventory(binding,observed)
            for name in ('player','task_generator','cap_harness'):
                wrong=dict(observed,imports=dict(expected));wrong['imports'][name]=dict(path=str(root/'mutable'/name/'__init__.py'),sha256=expected[name]['sha256'])
                with self.assertRaisesRegex(ValueError,'import'):
                    validate_import_inventory(binding,wrong)
            with self.assertRaisesRegex(ValueError,'prefix'):
                validate_import_inventory(binding,dict(observed,prefix='/wrong-native'))

class NativeImportProbeSubprocessTests(unittest.TestCase):
    def test_cpu_probe_measures_frozen_outer_after_original_entry_root_insertion(self):
        """Synthetic module trees/startup only; does not establish native validity."""
        from task_generator.training_host_child import native_import_probe
        import os
        import sys
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();main=root/'main';outer=root/'outer';runtime=root/'runtime';startup=root/'startup';audit=root/'audit'
            for path in (main,outer,runtime/'src',runtime/'.libero',startup,audit):path.mkdir(parents=True,exist_ok=True)
            imports={}
            for name in ('player','acv','task_generator','task_proposer','runtime_plugins','cap_harness'):
                parent=main if name in ('player','acv') else runtime/'src' if name=='cap_harness' else outer
                file=parent/name/'__init__.py';file.parent.mkdir();file.write_text('# actual subprocess fixture '+name)
                imports[name]=file_ref(file)
                if parent==outer:
                    shadow=main/name/'__init__.py';shadow.parent.mkdir();shadow.write_text('# mutable wrong origin')
            # Reproduce native .pth's eager v2-registry outer imports before the
            # unchanged player entry inserts the original-main root at sys.path0.
            (startup/'sitecustomize.py').write_text('import task_generator,task_proposer,runtime_plugins\n')
            manifest=seal(root,{'fixture':'synthetic startup, not native proof'})
            files={name+'/__init__.py':imports[name] for name in ('player','acv')}
            binding={'python':sys.executable,'prefix':sys.prefix,'imports':imports,'main':{'root':str(main),'manifest':manifest,'files':files}}
            env=dict(os.environ,PYTHONPATH=os.pathsep.join(map(str,(startup,outer,main,runtime/'src'))),LIBERO_CONFIG_PATH=str(runtime/'.libero'))
            result=native_import_probe(binding,env,audit)
            self.assertEqual(read_ref(result)['imports'],imports)
            self.assertEqual((audit/'python-import-inventory.json').stat().st_mode&0o777,0o600)
