"""Pure receipt-content controls; synthetic rows never attest native execution."""
import copy
import unittest
from task_generator.lift_global_controls import goal_control_facts,reopen_control_facts


def goal_rows():
    names=['held_and_clear','grasped_below_clearance','lifted_open_gripper','lifted_away_from_gripper'];cases=[];rows=[]
    for index,name in enumerate(names):
        truth=index==0;goal=dict(success=truth,condition_values={'held':truth},achieved_ids=['held'] if truth else [],satisfied_edges=[],checker_profile='checker:source')
        tracker=dict(values={'held':truth},achieved={'held':2} if truth else {},frame=2,process_ok=None)
        state=dict(time=0.,qpos=[1.,0.,0.,0.,1.,0.,0.],qvel=[0.]*6,act=[],ctrl=[0.])
        before=dict(native=state,tracker=tracker);initial=dict(native=dict(state,qpos=[0.,0.,0.,0.,1.,0.,0.]),tracker=dict(values={'held':False},achieved={},frame=1,process_ok=None))
        cases.append(dict(family='F01',name=name,seed=1001,expected_success=truth))
        rows.append(dict(name=name,seed=1001,observed=goal,queries=[truth]*20,before=before,after=copy.deepcopy(before),initial_reset=initial,after_reset=copy.deepcopy(initial),reset_goal=dict(goal,success=False,condition_values={'held':False},achieved_ids=[])))
    return cases,rows


class GoalReceiptContentTests(unittest.TestCase):
    def test_all_actual_results_and_full_query_state_must_agree(self):
        cases,rows=goal_rows();facts=goal_control_facts(rows,cases,{'held'},'checker:source')
        self.assertEqual(facts['positive_cases'],1);self.assertEqual(facts['negative_cases'],3);self.assertEqual(facts['pure_queries'],80)
        for mutation in ('missing','duplicate','expected','observed','condition','query','native','tracker','reset','nonfinite','boolean_velocity','string_position'):
            with self.subTest(mutation=mutation):
                c,r=copy.deepcopy((cases,rows))
                if mutation=='missing':r.pop()
                if mutation=='duplicate':r[-1]=copy.deepcopy(r[0])
                if mutation=='expected':c[1]['expected_success']=True
                if mutation=='observed':r[1]['observed']['success']=True
                if mutation=='condition':r[1]['observed']['condition_values']={}
                if mutation=='query':r[0]['queries'][-1]=False
                if mutation=='native':r[0]['after']['native']['qpos'][0]+=.001
                if mutation=='tracker':r[0]['after']['tracker']['frame']+=1
                if mutation=='reset':r[0]['after_reset']['tracker']['achieved']={'held':2}
                if mutation=='nonfinite':r[0]['before']['native']['qvel'][0]=float('nan')
                if mutation=='boolean_velocity':r[0]['before']['native']['qvel'][0]=r[0]['after']['native']['qvel'][0]=False
                if mutation=='string_position':r[0]['before']['native']['qpos'][0]=r[0]['after']['native']['qpos'][0]='1.0'
                with self.assertRaises(ValueError):goal_control_facts(r,c,{'held'},'checker:source')


class ReopenReceiptContentTests(unittest.TestCase):
    def test_pinned_registration_dependency_closure_uses_only_own_namespace(self):
        import sys
        from task_proposer.artifacts import file_ref
        from tools import register_libero_family as original
        from task_generator.lift_global_controls import _original_tool
        before={k:v for k,v in sys.modules.items() if k=='acv' or k.startswith('acv.')}
        loaded=_original_tool(file_ref(original.__file__))
        self.assertTrue(loaded.__name__.startswith('_tg_lift_registration_'))
        self.assertTrue(loaded.task_family.__name__.startswith('_tg_lift_registration_'))
        self.assertEqual(loaded.verify_reopen.__code__.co_code,original.verify_reopen.__code__.co_code)
        self.assertEqual({k:v for k,v in sys.modules.items() if k=='acv' or k.startswith('acv.')},before)

    def test_original_tool_works_in_real_isolated_cwd_without_acv_on_sys_path(self):
        import json,os,subprocess,sys,tempfile
        from pathlib import Path
        from runtime_plugins.freeze_code import freeze_code
        from task_proposer.artifacts import file_ref
        project=Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);code=freeze_code(project,root/'frozen')['root'];isolated=root/'isolated';isolated.mkdir()
            program="import sys,importlib.util,json;sys.path.insert(0,sys.argv[1]);assert importlib.util.find_spec('acv') is None;from task_generator.lift_global_controls import _original_tool;tool=_original_tool(json.loads(sys.argv[2]));assert tool.__name__.startswith('_tg_lift_registration_');assert 'acv' not in sys.modules;assert tool.task_family.fingerprint({'x':1});print('isolated original tool closure pass')"
            result=subprocess.run([sys.executable,'-I','-S','-c',program,code,json.dumps(file_ref(project/'tools/register_libero_family.py'))],cwd=isolated,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr);self.assertIn('isolated original tool closure pass',result.stdout)

    def fixture(self):
        from tools.register_libero_family import build_family,verify_reopen
        snapshots=[]
        for seed in range(1001,1016):
            snapshots.append(dict(seed=seed,task=dict(benchmark='libero-pro',suite='source',task_id=0),task_type='source-task',goal='Lift the cube.',objects={'cube':'source-box:sha256:'+'a'*64},target_identity=['cube'],assets={'/source.xml':'a'*64},model_xml_sha256='b'*64,init_mode='seeded',init_state_index=None,frame='world',poses={'cube':dict(position_m=[(seed-1008)*.001,0.,.9],rpy_deg=[0.,0.,0.])},joints={'cube_joint':dict(object='cube',type=0,qpos=[(seed-1008)*.001,0.,.9,1.,0.,0.,0.])}))
        family=build_family(snapshots,'unit-only-no-native-claim');registration=dict(status='registered',seed_variants=family['seed_variants'],task=family['task'],reopen_checks=[verify_reopen(s,s) for s in snapshots])
        return registration,family,snapshots,copy.deepcopy(snapshots)

    def test_fifteen_actual_seed_comparisons_are_recomputed_by_original_tool(self):
        r,f,initial,reopened=self.fixture();facts=reopen_control_facts(r,f,initial,reopened)
        self.assertEqual(facts['seeds'],list(range(1001,1016)));self.assertEqual(facts['fresh_reopens'],15)
        for mutation in ('missing','duplicate','reorder','pose','joint','comparison','variant','savedstate','model'):
            with self.subTest(mutation=mutation):
                r,f,i,o=copy.deepcopy(self.fixture())
                if mutation=='missing':o.pop()
                if mutation=='duplicate':o[-1]=copy.deepcopy(o[0])
                if mutation=='reorder':o.reverse()
                if mutation=='pose':o[2]['poses']['cube']['position_m'][0]+=.001
                if mutation=='joint':o[2]['joints']['cube_joint']['qpos'][0]+=.001
                if mutation=='comparison':r['reopen_checks'][2]['max_position_error_m']=.001
                if mutation=='variant':f['seed_variants'][2]['poses']['cube']['position_m'][0]+=.001
                if mutation=='savedstate':i[0]['init_mode']='saved';o[0]['init_mode']='saved'
                if mutation=='model':o[0]['model_xml_sha256']='c'*64
                with self.assertRaises(ValueError):reopen_control_facts(r,f,i,o)


class GlobalNegativeContentTests(unittest.TestCase):
    def test_real_candidate_source_binding_error_invokes_actual_resolver(self):
        import json
        from pathlib import Path
        from task_generator.lift_global_controls import config_binding_control_facts
        root=Path(__file__).parents[1]/'fixtures/catalog_projection'
        original=json.loads((root/'source-cube-config.json').read_text());catalog=json.loads((root/'source-cube-native-catalog.json').read_text());bad=copy.deepcopy(original)
        bad['definition']['entities'][0]['asset_ref']=bad['asset_bindings'][0]['asset_ref']='asset:intentional_source_binding_mismatch'
        self.assertEqual(config_binding_control_facts(original,bad,catalog)['observed_status'],'fail')
        bad['definition']['instruction']='Unrelated changed instruction'
        with self.assertRaises(ValueError):config_binding_control_facts(original,bad,catalog)

    def test_bad_label_and_actual_snapshot_drift_only_attest_the_target_checker(self):
        from task_generator.lift_global_controls import goal_bad_control_facts,reopen_bad_control_facts
        cases,rows=goal_rows();bad=copy.deepcopy(cases);bad[1]['expected_success']=True
        self.assertEqual(goal_bad_control_facts(rows,cases,bad,{'held'},'checker:source')['observed_status'],'fail')
        r,f,i,o=ReopenReceiptContentTests().fixture();changed=copy.deepcopy(o[0]);changed['poses']['cube']['position_m'][0]+=.001
        self.assertEqual(reopen_bad_control_facts(i[0],o[0],changed)['observed_status'],'fail')
        changed['goal']='Different task'
        with self.assertRaises(ValueError):reopen_bad_control_facts(i[0],o[0],changed)


if __name__=='__main__':unittest.main()
