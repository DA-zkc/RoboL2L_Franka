"""Different seed IDs cannot substitute for different task entity initial states."""
import copy
from pathlib import Path
import random
import tempfile
import unittest

from task_proposer.artifacts import seal
from task_proposer.store import OuterStore
from task_generator.verifier import combine_checks


def config(variable=True):
    return dict(definition=dict(task_id='task',entities=[dict(id='item'),dict(id='background')]),
                initialization_parameters=[dict(entity=name,position_radius_m=.01 if variable and name=='item' else 0,
                    rotation_radius_rad=0,joints=[]) for name in ('item','background')])


def snapshot(seed,x=0.,joint=None):
    result=dict(seed=seed,init_mode='seeded',frame='world',task=dict(benchmark='libero-pro',suite='actual-suite',task_id=0),
                objects={'item':'source:item','background':'source:background'},
                poses={name:dict(position_m=[x if name=='item' else .5,0,.9],rpy_deg=[0,0,0]) for name in ('item','background')},
                joints={'free':dict(object='item',type=0,qpos=[x,0,.9,1,0,0,0])})
    if joint is not None:result['joints']['hinge']=dict(object='item',type=3,qpos=[joint])
    return result


class InitialStateDiversityTests(unittest.TestCase):
    def test_entity_poses_ignore_seed_robot_time_and_sub_reopen_precision_jitter(self):
        from task_generator.initial_state_diversity import equivalent_task_states,registration_state_resolution
        c=config();a=snapshot(1001);b=snapshot(1002,x=1e-9)
        b.update(time_s=999.,qpos=[34.,78.],qvel=[999.]);b['joints']['free']['qpos'][0]=1e-9
        self.assertTrue(equivalent_task_states(c,a,b))
        b['poses']['item']['position_m'][0]=.001
        self.assertFalse(equivalent_task_states(c,a,b))
        resolution=registration_state_resolution()
        self.assertEqual(resolution['position_tolerance_m'],1e-7)
        self.assertEqual(resolution['rotation_tolerance_deg'],1e-5)
        self.assertEqual(resolution['joint_tolerance'],1e-7)
        b=snapshot(1002);a['poses']['item']['position_m'][0]=.49e-7;b['poses']['item']['position_m'][0]=.51e-7
        self.assertTrue(equivalent_task_states(c,a,b))  # No rounding-bin boundary.

    def test_internal_scalar_changes_and_background_changes_are_real_states(self):
        from task_generator.initial_state_diversity import equivalent_task_states
        c=config();a=snapshot(1,joint=.1);b=snapshot(2,joint=.100000001)
        self.assertTrue(equivalent_task_states(c,a,b))
        b['joints']['hinge']['qpos']=[.12]
        self.assertFalse(equivalent_task_states(c,a,b))
        a=snapshot(1);b=snapshot(2);b['poses']['background']['position_m'][1]=.02
        self.assertFalse(equivalent_task_states(c,a,b))

    def test_only_constant_entity_sampling_requests_generator_revision(self):
        from task_generator.initial_state_diversity import sampling_variation
        c=config(False);self.assertEqual(sampling_variation(c)['status'],'needs_generator_revision')
        c['initialization_parameters'][1]['rotation_radius_rad']=.01
        self.assertEqual(sampling_variation(c)['status'],'variable')
        c=config(False);c['initialization_parameters'][0]['joints']=[dict(joint_ref='hinge',distribution='uniform',range_rad_or_m=[.1,.2])]
        self.assertEqual(sampling_variation(c)['status'],'variable')
        c['initialization_parameters'][0]['joints'][0]['range_rad_or_m']=[.1,.1]
        self.assertEqual(sampling_variation(c)['status'],'needs_generator_revision')

    def setup_sampler(self,root,variable=True):
        from task_generator.sampling import SeedSampler
        root=Path(root);c=config(variable);ref=seal(root/'inputs',c)
        def check(status):return dict(check_id='physics',status=status,required=True,profile_ref='v',measurements=[],evidence_refs=[],reason='offline fixture')
        glob=seal(root/'reports',combine_checks('task',ref['sha256'],None,'v',['physics'],[check('pass')]))
        sampler=SeedSampler(OuterStore(root/'store.sqlite'),'task',root,config_hash=ref['sha256'],profile_ref='v',
            required_checks=dict(global_checks=['physics'],seed_checks=['physics']),global_report=glob,selection_rng_seed=17,config_ref=ref)
        return sampler,check

    def report(self,s,check,seed):
        return seal(s.artifact_root/'reports',combine_checks('task',s.config_hash,seed,'v',['physics'],[check('pass')]))

    def test_passing_ids_for_one_layout_never_select_fifteen(self):
        with tempfile.TemporaryDirectory() as d:
            s,check=self.setup_sampler(d);block=s.next_block()
            for seed in block:s.record(self.report(s,check,seed),initial_state=seal(Path(d)/'states',snapshot(seed)))
            result=s.finish_block()
            self.assertEqual(result['status'],'continue_sampling')
            self.assertEqual(result['unique_state_count'],1)
            self.assertEqual(result['duplicate_count'],len(block)-1)
            self.assertEqual(result['passed_count'],len(block))
            self.assertNotIn('selected',result)

    def test_strict_missing_state_waits_and_can_attach_once_without_report_change(self):
        with tempfile.TemporaryDirectory() as d:
            s,check=self.setup_sampler(d);block=s.next_block()
            reports={seed:self.report(s,check,seed) for seed in block}
            for seed in block:s.record(reports[seed])
            self.assertEqual(s.finish_block()['status'],'awaiting_evidence')
            self.assertEqual(s.next_block(),block)
            for i,seed in enumerate(block):s.record(reports[seed],initial_state=seal(Path(d)/'states',snapshot(seed,x=i*.001)))
            result=s.finish_block()
            self.assertEqual(result['status'],'selected')
            self.assertEqual(result['selected'],sorted(random.Random(17).sample(block,15)))
            self.assertEqual(result,s.finish_block())
            self.assertIn('state_resolution',s.settings);self.assertIn('config_ref',s.settings)

    def test_zero_domain_stops_before_sampling_and_does_not_edit_config(self):
        from task_generator.seeds import NeedsGeneratorRevision
        with tempfile.TemporaryDirectory() as d:
            s,_=self.setup_sampler(d,False);before=Path(s.settings['config_ref']['path']).read_bytes()
            self.assertEqual(s.initialization_status()['status'],'needs_generator_revision')
            with self.assertRaises(NeedsGeneratorRevision):s.next_block()
            self.assertEqual(Path(s.settings['config_ref']['path']).read_bytes(),before)

    def test_capture_tamper_or_wrong_seed_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            s,check=self.setup_sampler(d);seed=s.next_block()[0]
            with self.assertRaisesRegex(ValueError,'seed'):
                s.record(self.report(s,check,seed),initial_state=seal(Path(d)/'states',snapshot(seed+1)))
            ref=seal(Path(d)/'states',snapshot(seed));s.record(self.report(s,check,seed),initial_state=ref)
            Path(ref['path']).write_text('{}')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):s.record(self.report(s,check,seed),initial_state=ref)

    def test_resolution_cannot_be_loosened_under_the_same_locked_source(self):
        from task_generator.initial_state_diversity import equivalent_task_states,registration_state_resolution
        policy=registration_state_resolution();policy['position_tolerance_m']=.1
        with self.assertRaisesRegex(ValueError,'resolution'):
            equivalent_task_states(config(),snapshot(1),snapshot(2),resolution=policy)
