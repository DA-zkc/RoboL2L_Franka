import copy
import unittest

from task_proposer.source_support import support_paths, proposal_support_issue


class SourceSupportTests(unittest.TestCase):
    def setUp(self):
        self.task={'entities':[{'id':'object','asset_ref':'object'},{'id':'base','asset_ref':'base'}], 'scene':{'workspace_profile':'w','relations':[]}}
        self.assets={'object':{},'base':{}}

    def test_missing_path_names_entity(self):
        with self.assertRaisesRegex(ValueError,'object.*workspace.table'):
            support_paths(self.task,self.assets,'workspace.table')

    def test_inside_chain_and_cycle(self):
        self.task['scene']['relations']=[dict(subject='object',kind='inside',target='base.cavity'),dict(subject='base',kind='on',target='workspace.table')]
        self.assertEqual(support_paths(self.task,self.assets,'workspace.table')['object'],'base')
        self.task['scene']['relations'][1]['target']='object'
        with self.assertRaisesRegex(ValueError,'path'):support_paths(self.task,self.assets,'workspace.table')

    def test_certified_fixture_only_and_world_is_not_surface(self):
        self.task['scene']['relations']=[dict(subject='object',kind='on',target='base.surface')]
        self.assets['base']={'native_kind':'fixture','preassembled_evidence':True}
        self.assertEqual(support_paths(self.task,self.assets,'workspace.table')['base'],'workspace.table')
        self.task['scene']['relations'].append(dict(subject='base',kind='on',target='workspace.world'))
        with self.assertRaisesRegex(ValueError,'fixed fixture'):support_paths(self.task,self.assets,'workspace.world')
        self.task['scene']['relations'][-1]['kind']='fixed_to'
        support_paths(self.task,self.assets,'workspace.world')

    def test_ambiguous_parent_rejected(self):
        self.task['scene']['relations']=[dict(subject='object',kind='on',target='workspace.table'),dict(subject='object',kind='inside',target='base')]
        with self.assertRaisesRegex(ValueError,'multiple'):support_paths(self.task,self.assets,'workspace.table')

    def test_public_contract_uses_same_validator_without_mutating_task(self):
        space={'profiles':[{'id':'w','parameters':{'source_support':{'workspace_anchor':'workspace.table'}}},{'id':'p','parameters':{'source_support':{'native_kind':'object','preassembled_evidence':False}}}], 'assets':[{'asset_ref':k,'physical_definition_ref':'p'} for k in self.assets]}
        before=copy.deepcopy(self.task)
        issue=proposal_support_issue(self.task,space)
        self.assertEqual(issue['code'],'source_support_path_missing')
        self.assertIn('object',issue['detail']);self.assertEqual(self.task,before)

    def test_proposal_correction_precedes_review_and_retains_original(self):
        import json,tempfile
        from pathlib import Path
        from tests.outer.test_contracts import fixture
        from tests.outer.test_model_corrections import ModelCorrectionsTests
        from task_proposer.artifacts import read_ref
        from task_proposer.api_driver import execute_request
        from unittest.mock import patch
        # Use the actual API correction path with a trusted workspace contract.
        helper=ModelCorrectionsTests()
        with tempfile.TemporaryDirectory() as tmp:
            pipeline,request,path=helper.setup_request(Path(tmp),'propose')
            good=fixture('03-proposals.json');bad=copy.deepcopy(good)
            bad['proposals'][0]['task']['scene']['relations']=[]
            from task_proposer.source_support import proposal_support_issue as real
            def checked(task,space):
                space=copy.deepcopy(space)
                for p in space['profiles']:
                    if p['id']==task['scene']['workspace_profile']:p.setdefault('parameters',{})['source_support']={'workspace_anchor':'workspace.table'}
                return real(task,space)
            seen=[]
            with patch('task_proposer.corrections.proposal_support_issue',side_effect=checked):
                result=execute_request(path,allow_examples=True,transport=helper.transport([bad,good],seen))
            self.assertEqual(len(seen),2)
            self.assertEqual(result['requests'][0]['stage'],'review')
            self.assertIn('source_support_path_missing',read_ref(result['requests'][0]['prompt'],json_value=False).decode())
