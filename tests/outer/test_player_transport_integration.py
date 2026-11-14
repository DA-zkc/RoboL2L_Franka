import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest


class PlayerTransportIntegrationTests(unittest.TestCase):
    def state(self, phase='baseline'):
        return dict(phase=phase, campaign=dict(dev_seeds=list(range(15)),
                    unseen_seeds=[66, 67], seed_workers=4),
                    rounds=[dict(task=dict(benchmark='libero-pro', suite='tg_test', task_id=0))])

    def test_contract_comes_from_frozen_campaign_and_only_player_phases(self):
        from task_generator import training_runner as module
        fn=getattr(module, 'player_compute_contract', None)
        self.assertTrue(callable(fn), 'Player compute contract is missing')
        runtime=dict(gpu='1', seed_workers=4)
        state=self.state()
        contract=fn(state, runtime)
        self.assertEqual(contract['dev_seeds'], list(range(15)))
        self.assertEqual(contract['seed_workers'], 4)
        self.assertEqual(contract['suite'], 'tg_test')
        state['campaign']['dev_seeds'].append(99)
        self.assertNotIn(99, contract['dev_seeds'])
        for phase in ('ac', 'verifier'):
            self.assertIsNone(fn(self.state(phase), runtime))

    def test_contract_rejects_worker_or_seed_drift_and_reserved_gpu(self):
        from task_generator import training_runner as module
        fn=getattr(module, 'player_compute_contract', None)
        self.assertTrue(callable(fn), 'Player compute contract is missing')
        for change in ('workers', 'overlap', 'duplicate', 'reserved_gpu'):
            state=self.state();runtime=dict(gpu='1',seed_workers=4)
            if change=='workers':runtime['seed_workers']=3
            elif change=='overlap':state['campaign']['unseen_seeds']=[0]
            elif change=='duplicate':state['campaign']['dev_seeds']=[0,0]
            else:runtime['gpu']='0'
            with self.subTest(change=change),self.assertRaises(ValueError):fn(state,runtime)

    def test_launcher_identity_is_verified_and_part_of_startup_lock(self):
        from task_generator import training_host_child as host
        from task_generator.native_worker import startup_inventory
        fn=getattr(host, 'player_transport_manifest', None)
        self.assertTrue(callable(fn), 'Player transport launcher verification is missing')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);runtime=root/'runtime';source=root/'source'
            for path in (runtime/'.venv-libero/bin', source/'.venv-libero', runtime/'.libero'):
                path.mkdir(parents=True)
            cli=runtime/'.venv-libero/bin/cap-harness';cli.write_text('# controlled launcher\n')
            ref=dict(path=str(cli),sha256=hashlib.sha256(cli.read_bytes()).hexdigest())
            isolation=dict(source_root=str(source),harness_transport='player-compute-v1',harness_launcher=ref)
            (runtime/'isolation-manifest.json').write_text(json.dumps(isolation))
            self.assertEqual(fn(runtime)['launcher'],ref)
            self.assertEqual(startup_inventory(runtime,isolation)[str(cli)],ref['sha256'])
            cli.write_text('# drift\n')
            with self.assertRaises(ValueError):fn(runtime)
            with self.assertRaises(ValueError):startup_inventory(runtime,isolation)

    def test_host_closes_transport_and_records_receipt_on_failure(self):
        from unittest.mock import patch
        from task_generator import training_host_child as host
        fn=getattr(host,'execute_host',None)
        self.assertTrue(callable(fn),'host compute lifecycle is missing')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);events=[]
            class Broker:
                receipt={'protocol':'fixture'}
                def __init__(self,*args):events.append('construct')
                def start(self):events.append('start');return {'TG_PLAYER_HARNESS_TRANSPORT':'secret'}
                def close(self):events.append('close')
            request=dict(audit=str(root),runtime_root='/runtime',compute_contract={})
            def runner(cmd,**options):
                self.assertEqual(options['env']['TG_PLAYER_HARNESS_TRANSPORT'],'secret')
                events.append('run');raise RuntimeError('host failed')
            with patch('task_generator.player_gpu_sandbox.prepare',return_value={'verified':True}),patch('task_generator.player_compute.PlayerComputeBroker',Broker),patch.object(host,'player_transport_manifest',return_value={}):
                with self.assertRaises(RuntimeError):fn(request,{}, {},['codex'],{},runner)
            self.assertEqual(events,['construct','start','run','close'])
            receipt=json.loads((root/'actual-host-execution.json').read_text())
            self.assertEqual(receipt['player_compute'],{'protocol':'fixture'})
            self.assertNotIn('secret',json.dumps(receipt))

    def test_review_never_inherits_player_transport(self):
        from task_generator import training_host_child as host
        fn=getattr(host,'execute_host',None)
        self.assertTrue(callable(fn),'host compute lifecycle is missing')
        with tempfile.TemporaryDirectory() as folder:
            env={'TG_PLAYER_HARNESS_TRANSPORT':'inherited'}
            def runner(cmd,**options):
                self.assertNotIn('TG_PLAYER_HARNESS_TRANSPORT',options['env']);return 42
            self.assertEqual(fn(dict(audit=folder),env,{},['codex'],{},runner),42)

    def test_generated_launcher_routes_through_frozen_transport_client(self):
        from runtime_plugins import setup_isolated_runtime as module
        fn=getattr(module,'harness_launcher_source',None)
        self.assertTrue(callable(fn), 'Controlled harness launcher source is missing')
        source=fn('/runtime/.venv-libero/bin/python')
        self.assertTrue(source.startswith('#!/runtime/.venv-libero/bin/python\n'))
        self.assertIn('runtime_plugins.player_compute_client',source)


if __name__=='__main__':unittest.main()

class PlayerWriteScopeTests(unittest.TestCase):
    def test_player_write_scope_excludes_runtime_and_main(self):
        from task_generator import training_host_child as host
        fn=getattr(host,'player_command',None)
        self.assertTrue(callable(fn),'explicit Player write scope is missing')
        command=fn(['codex','exec','--add-dir','/runtime','--add-dir','/main/player','--full-auto','prompt'],'/work')
        self.assertNotIn('--add-dir',command)
        self.assertIn('permissions.robol2l_player.filesystem={":root"="read","/work"="write","/tmp"="write"}',command)
        self.assertIn('permissions.robol2l_player.network.enabled=true',command)

class ProviderConfigurationTests(unittest.TestCase):
    def test_private_host_provider_configuration_is_loaded_for_player_and_review(self):
        from task_generator.training_host_child import player_command,review_command
        # Host-generated CODEX_HOME carries provider/base URL/header settings.
        # Ignoring it silently switches endpoint even if model effort survives.
        for build in (player_command,review_command):
            with self.subTest(role=build.__name__):
                command=build(['codex','exec','--json','prompt'],'/work')
                self.assertNotIn('--ignore-user-config',command)
                self.assertTrue(any(v.startswith('default_permissions=') for v in command))
                self.assertIn('approval_policy="never"',command)

class HostAdapterAuditTests(unittest.TestCase):
    def test_new_adapter_uses_separate_audit_root_without_overwriting_old_attempt(self):
        from types import SimpleNamespace
        from task_generator import training_runner as runner
        fn=getattr(runner,'host_audit_root',None)
        self.assertTrue(callable(fn),'adapter audit namespace is missing')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);legacy=root/'original-host-sessions';legacy.mkdir();(legacy/'intent.json').write_text('old evidence')
            child=root/'child.py';child.write_text('version1')
            ref=dict(path=str(child),sha256=hashlib.sha256(child.read_bytes()).hexdigest())
            first=fn(root,SimpleNamespace(child_ref=ref))
            child.write_text('version2');ref=dict(path=str(child),sha256=hashlib.sha256(child.read_bytes()).hexdigest())
            second=fn(root,SimpleNamespace(child_ref=ref))
            self.assertNotEqual(first,second);self.assertNotEqual(first,legacy)
            self.assertEqual((legacy/'intent.json').read_text(),'old evidence')
            self.assertEqual(fn(root,SimpleNamespace()),legacy)

class ComputeControlVersionTests(unittest.TestCase):
    def test_host_loads_compute_control_from_its_own_frozen_version(self):
        from unittest.mock import patch
        from task_generator import training_host_child as host
        from task_generator import player_compute as native_control
        from runtime_plugins.freeze_code import freeze_code
        fn=getattr(host,'host_compute_module',None)
        self.assertTrue(callable(fn),'host control source binding is missing')
        with tempfile.TemporaryDirectory() as folder:
            frozen=freeze_code(Path(host.__file__).parents[1],Path(folder)/'cache')
            root=Path(frozen['root'])
            with patch.object(host,'__file__',str(root/'task_generator/training_host_child.py')):
                module=fn()
            self.assertEqual(Path(module.__file__),root/'task_generator/player_compute.py')
            self.assertIsNot(module.PlayerComputeBroker,native_control.PlayerComputeBroker)

    def test_native_temporary_log_directory_is_writable_without_source_grants(self):
        from task_generator.training_host_child import player_command
        command=player_command(['codex','exec','prompt'],'/work')
        self.assertIn('permissions.robol2l_player.filesystem={":root"="read","/work"="write","/tmp"="write"}',command)
        self.assertNotIn('--add-dir',command)
