import copy
import json
from pathlib import Path
import tempfile
import unittest
from jsonschema import Draft202012Validator
from .test_contracts import fixture
from . import test_model_corrections as helpers
from task_proposer.artifacts import read_ref
from task_proposer.api_driver import execute_request


class SourceConditionTests(unittest.TestCase):
    def test_real_six_proposals_report_additions_without_missing_source_conditions(self):
        from task_proposer.source_conditions import source_condition_issue
        rows=json.loads((Path(__file__).parents[1]/'fixtures/outer/source-condition-rejections.samples').read_text())
        self.assertEqual(len(rows),6)
        for row in rows:
            with self.subTest(family=row['family']):
                task=dict(references=[dict(structure_id=row['structure_id'])],initialization=dict(required_initial_conditions=row['proposed_conditions']))
                sources={row['structure_id']:dict(initial_conditions=row['source_conditions'])}
                issue=source_condition_issue(task,sources)
                self.assertEqual(issue['missing'],[])
                self.assertTrue(issue['added'])
                self.assertEqual(issue['expected'],sorted(row['source_conditions']))
                task['initialization']['required_initial_conditions']=list(reversed(row['source_conditions']))
                self.assertIsNone(source_condition_issue(task,sources))

    def test_generated_schema_rejects_missing_or_added_source_conditions(self):
        with tempfile.TemporaryDirectory() as d:
            p,r,_=helpers.ModelCorrectionsTests().setup_request(Path(d),'propose')
            schema=read_ref(r['output_schema_ref']);good=fixture('03-proposals.json')
            self.assertFalse(list(Draft202012Validator(schema).iter_errors(good)))
            for change in ('add','remove'):
                value=copy.deepcopy(good);conditions=value['proposals'][0]['task']['initialization']['required_initial_conditions']
                if change=='add':conditions.append('Must first open the drawer')
                else:conditions.pop()
                self.assertTrue(list(Draft202012Validator(schema).iter_errors(value)))

    def test_correction_preserves_original_requirement_for_review_and_replay(self):
        with tempfile.TemporaryDirectory() as d:
            helper=helpers.ModelCorrectionsTests();p,r,path=helper.setup_request(Path(d),'propose')
            good=fixture('03-proposals.json');bad=copy.deepcopy(good)
            bad['proposals'][0]['task']['initialization']['required_initial_conditions'].append('Must first open the drawer')
            seen=[];send=helper.transport([bad,good],seen)
            result=execute_request(path,allow_examples=True,transport=send)
            self.assertEqual(len(seen),2)
            review=result['requests'][0]
            self.assertIn('Must first open the drawer',read_ref(review['prompt'],json_value=False).decode())
            self.assertEqual(execute_request(path,allow_examples=True,transport=send),result)
            self.assertEqual(len(seen),2)
            # A real semantic rejection still consumes the review and approves nothing.
            rejected=fixture('04-review.json')
            for row in rejected['task_results']:row.update(decision='reject',reason_codes=['lost_substantive_requirement'])
            result=p.accept(review['request_id'],json.dumps(rejected))
            self.assertEqual(result['approved_tasks'],[])

    def test_condition_correction_cannot_swap_source_or_goal(self):
        with tempfile.TemporaryDirectory() as d:
            helper=helpers.ModelCorrectionsTests();p,r,path=helper.setup_request(Path(d),'propose')
            good=fixture('03-proposals.json');bad=copy.deepcopy(good)
            bad['proposals'][0]['task']['initialization']['required_initial_conditions'].append('extra explanation')
            changed=copy.deepcopy(good);changed['proposals'][0]['task']['goal']['conditions'][0]['id']='different_goal'
            seen=[];result=execute_request(path,allow_examples=True,transport=helper.transport([bad,changed,good],seen))
            self.assertEqual(len(seen),3)
            self.assertEqual(result['requests'][0]['stage'],'review')

    def test_proposal_and_projection_reject_same_added_or_missing_conditions(self):
        from task_proposer.bindings import validate_task_bindings
        from task_generator.catalog_projection import _approved
        snapshot=fixture('01-inputs.json');space=snapshot['task_space']
        task=fixture('03-proposals.json')['proposals'][0]['task'];task['example_only']=False
        source=next(s for s in space['structures'] if s['structure_id']==task['references'][0]['structure_id'])
        assets={a['asset_ref']:a for a in space['assets']};slot=space['slots'][0]
        for change in ('valid','add','remove'):
            candidate=copy.deepcopy(task)
            if change=='add':candidate['initialization']['required_initial_conditions'].append('an extra initial requirement')
            if change=='remove':candidate['initialization']['required_initial_conditions'].pop()
            checks=[lambda:validate_task_bindings(candidate,snapshot,slot),lambda:_approved(candidate,source,assets)]
            for check in checks:
                if change=='valid':check()
                else:
                    with self.assertRaisesRegex(ValueError,'changed source initial conditions'):check()

    def test_malformed_proposal_collection_is_corrected(self):
        with tempfile.TemporaryDirectory() as d:
            helper=helpers.ModelCorrectionsTests();p,r,path=helper.setup_request(Path(d),'propose');seen=[]
            result=execute_request(path,allow_examples=True,transport=helper.transport([{'proposals':None},fixture('03-proposals.json')],seen))
            self.assertEqual(result['requests'][0]['stage'],'review')
            self.assertEqual(len(seen),2)

    def test_malformed_nested_task_during_correction_does_not_crash_guard(self):
        with tempfile.TemporaryDirectory() as d:
            helper=helpers.ModelCorrectionsTests();p,r,path=helper.setup_request(Path(d),'propose');seen=[]
            good=fixture('03-proposals.json');bad=copy.deepcopy(good)
            bad['proposals'][0]['task']['initialization']['required_initial_conditions'].append('extra explanation')
            malformed=copy.deepcopy(good);malformed['proposals'][0]['task']['scene']=None
            result=execute_request(path,allow_examples=True,transport=helper.transport([bad,malformed,good],seen))
            self.assertEqual(result['requests'][0]['stage'],'review');self.assertEqual(len(seen),3)
