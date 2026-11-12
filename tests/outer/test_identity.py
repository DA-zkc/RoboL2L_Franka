import copy
import unittest
from .test_contracts import fixture
from task_proposer.identity import task_identity


class IdentityTest(unittest.TestCase):
    def config(self):return fixture('05-generator-resolved.json')['config']

    def test_names_language_order_and_seed_metadata_do_not_change_identity(self):
        a=self.config();b=copy.deepcopy(a)
        b['definition'].update(task_id='renamed',instruction='Completely different wording',purpose='coverage',gap_id='other')
        b['definition']['learning_intent']['question']='A rephrased learning question'
        b['definition']['scene']['layout_intent']='new wording'
        for ent in b['definition']['entities']:ent['id']='renamed-'+ent['id']
        for ref in b['definition']['references']:
            ref['changes']=['reworded'];ref['source_refs']=['different URL alias']
            for role in ref['role_bindings']:role['entities']=['renamed-'+x for x in role['entities']]
        for r in b['definition']['scene']['relations']:
            for k in ('subject','target'):r[k]='renamed-'+r[k] if not r[k].startswith('workspace') else r[k]
        for c in b['definition']['goal']['conditions']:
            c['id']='renamed-'+c['id'];c['subject']='renamed-'+c['subject']
            if c['target']:c['target']='renamed-'+c['target']
        for name in ('asset_bindings','initialization_parameters'):
            for r in b[name]:r['entity']='renamed-'+r['entity']
            b[name].reverse()
        b['definition']['entities'].reverse()
        self.assertEqual(task_identity(a['definition'],a),task_identity(b['definition'],b))

    def test_layout_or_asset_change_is_real_and_unresolved_is_not_exact(self):
        a=self.config();b=copy.deepcopy(a)
        b['initialization_parameters'][0]['position_m'][0]+=0.0000001
        self.assertNotEqual(task_identity(a['definition'],a)['resolved_fingerprint'],task_identity(b['definition'],b)['resolved_fingerprint'])
        self.assertEqual(task_identity(a['definition'])['proposal_fingerprint'],task_identity(b['definition'])['proposal_fingerprint'])
        self.assertIsNone(task_identity(a['definition'])['exact_fingerprint'])
        b['definition']['entities'][0]['asset_ref']='different-asset@version'
        self.assertNotEqual(task_identity(a['definition'])['proposal_fingerprint'],task_identity(b['definition'])['proposal_fingerprint'])

    def test_source_aliases_canonicalize_and_physics_versions_are_bound(self):
        a=self.config();b=copy.deepcopy(a);sid=a['definition']['references'][0]['structure_id']
        b['definition']['references'][0]['structure_id']='alias'
        self.assertEqual(task_identity(a['definition'],a),task_identity(b['definition'],b,aliases={'alias':sid}))
        b['definition']['runtime_profile']='changed-runtime'
        b['runtime_profile']='changed-runtime'
        self.assertNotEqual(task_identity(a['definition'],a)['resolved_fingerprint'],task_identity(b['definition'],b,aliases={'alias':sid})['resolved_fingerprint'])

    def test_symmetric_identical_objects_are_invariant_and_goal_count_is_retained(self):
        a=self.config();e=copy.deepcopy(a['definition']['entities'][0]);e['id']='second'
        a['definition']['entities'].append(e)
        b=copy.deepcopy(a)
        first=b['definition']['entities'][0]['id']
        b['definition']['entities'][0]['id']='second';b['definition']['entities'][-1]['id']=first
        for r in b['definition']['references'][0]['role_bindings']:
            r['entities']=['second' if x==first else x for x in r['entities']]
        for c in b['definition']['goal']['conditions']:
            if c['subject']==first:c['subject']='second'
        for r in b['definition']['scene']['relations']:
            for k in ('subject','target'):
                if r[k]==first:r[k]='second'
        self.assertEqual(task_identity(a['definition']),task_identity(b['definition']))
        b['definition']['goal']['conditions'].append(dict(b['definition']['goal']['conditions'][0],id='extra'))
        self.assertNotEqual(task_identity(a['definition']),task_identity(b['definition']))

    def test_equal_si_numbers_have_the_same_identity_without_rounding_small_changes(self):
        a=self.config();b=copy.deepcopy(a)
        a['initialization_parameters'][0]['position_m'][2]=1
        b['initialization_parameters'][0]['position_m'][2]=1.0
        self.assertEqual(task_identity(a['definition'],a),task_identity(b['definition'],b))
