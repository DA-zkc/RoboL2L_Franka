import unittest
from runtime_plugins.tg_generated_env.initialization import validate_initial_relations, observe_initial_relations

class InitialRelationsTests(unittest.TestCase):
    def test_source_support_and_containment_are_observed_without_mutation(self):
        relations=[dict(kind='on',subject='a',target='tray.surface'),dict(kind='inside',subject='b',target='box')]
        assets=[dict(entity=e,native_parts={'surface':dict(kind='site',name='{entity}_surface')},native_kind='object',native_binding=dict(sites=['{entity}_surface'])) for e in ('a','tray','b','box')]
        self.assertEqual(validate_initial_relations(relations,assets),relations)
        calls=[]
        rows=observe_initial_relations(relations,lambda kind,subject,target:calls.append((kind,subject,target)) or subject=='a')
        self.assertEqual([r['satisfied'] for r in rows],[True,False])
        self.assertEqual(len(calls),2)
    def test_only_known_unsupported_fixed_attachment_has_a_typed_failure(self):
        from runtime_plugins.tg_generated_env import initialization
        error_type=getattr(initialization,'UnsupportedInitialRelation',None)
        self.assertIsNotNone(error_type,'known unsupported attachment must be distinguishable from corrupt input')
        assets=[dict(entity='a',native_parts={},preassembled_evidence={'source':'actual-source'})]
        relation=dict(kind='fixed_to',subject='a',target='workspace.table')
        with self.assertRaises(error_type) as caught:validate_initial_relations([relation],assets)
        self.assertEqual(caught.exception.relation,relation)
        with self.assertRaises(ValueError) as invalid:validate_initial_relations([dict(kind='inside',subject='a',target='missing')],assets)
        self.assertNotIsInstance(invalid.exception,error_type)

    def test_known_preassembled_relation_needs_a_generator_revision(self):
        from runtime_plugins.tg_generated_env.initialization import UnsupportedInitialRelation
        relation=dict(kind='preassembled',subject='a',target='b')
        assets=[dict(entity=e,native_parts={},native_kind='fixture') for e in ('a','b')]
        with self.assertRaises(UnsupportedInitialRelation):validate_initial_relations([relation],assets)

    def test_unknown_target_and_unsupported_physical_attachment_are_explicit(self):
        assets=[dict(entity='a',native_parts={})]
        for relation in (dict(kind='inside',subject='a',target='missing'),dict(kind='fixed_to',subject='a',target='workspace.table')):
            with self.assertRaises(ValueError):validate_initial_relations([relation],assets)

class ActualWorkspaceContactTests(unittest.TestCase):
    def test_upward_contact_is_required_in_either_geom_order(self):
        from types import SimpleNamespace as S
        from runtime_plugins.tg_generated_env.initialization import observe_workspace_support
        def query(a,b,z,dist=0):
            return observe_workspace_support(None,S(ncon=1,contact=[S(geom1=a,geom2=b,dist=dist,frame=[0,0,z])]),{2},1)
        self.assertTrue(query(1,2,1));self.assertTrue(query(2,1,-1))
        self.assertFalse(query(1,2,0));self.assertFalse(query(1,2,1,.01));self.assertFalse(query(3,2,1))
