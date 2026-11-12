import copy
import unittest
from task_generator.capabilities import BASE_PREDICATES, merge_catalogs
from task_proposer.contracts import FAMILIES

class UnifiedCapabilitiesTests(unittest.TestCase):
    def test_all_base_families_share_one_predicate_contract(self):
        from task_generator.config import SUPPORTED
        from runtime_plugins.tg_generated_env.composition import PREDICATE_FAMILY
        self.assertEqual(set(BASE_PREDICATES),FAMILIES-{'Mix'})
        self.assertEqual(SUPPORTED,BASE_PREDICATES)
        self.assertEqual({p:f for f,p in SUPPORTED.items() if p!='joint_in_state'},PREDICATE_FAMILY)

    def test_catalog_merge_preserves_shared_records_and_rejects_conflicts(self):
        first=dict(profiles={'same':dict(source_refs=['locked-source'],value=1)},assets={},structures={})
        before=copy.deepcopy(first)
        self.assertEqual(merge_catalogs(first,first),first)
        other=copy.deepcopy(first);other['profiles']['same']['value']=2
        with self.assertRaisesRegex(ValueError,'conflicting profiles ID'):merge_catalogs(first,other)
        self.assertEqual(first,before)

    def test_all_thirteen_families_compile_via_same_public_entry(self):
        import tempfile
        from pathlib import Path
        from task_generator.compiler import build
        from tests.generator.test_config import fixture
        from tests.generator.test_aperture_goals import ApertureCompilerTests
        from tests.generator.test_stacking_pushing import StackPushCompilerTests
        from tests.generator.test_articulated_bindings import ArticulatedCompilerTests
        from tests.generator.test_composition import MixCompilerTests
        factories={**{f:lambda f=f:fixture(f) for f in ('F01','F02','F03')},**{f:lambda f=f:StackPushCompilerTests().fixture(f) for f in ('F04','F05')},**{f:lambda f=f:ApertureCompilerTests().fixture(f) for f in ('F06','F07','F08')},**{f:lambda f=f:ArticulatedCompilerTests().fixture(f) for f in ('F09','F10','F11a','F11b')},'Mix':MixCompilerTests().fixture}
        self.assertEqual(set(factories),FAMILIES)
        for family,make in factories.items():
            with self.subTest(family=family),tempfile.TemporaryDirectory() as tmp:
                config,catalog=make();before=copy.deepcopy(config)
                result=build(config,Path(tmp)/'build',catalog)
                self.assertEqual(result['schema_version'],'build_manifest_v1')
                self.assertEqual(config,before)
                self.assertEqual({b['entity'] for b in result['binding_map']},{e['id'] for e in config['definition']['entities']})

    def test_unbounded_generated_role_is_distinct_from_source_observation(self):
        from tests.generator.test_catalog_projection import synthetic_ready_control
        from task_generator.catalog_projection import project_catalog,record_sha256
        native,annotations,_=synthetic_ready_control()
        sid=next(iter(native['structures']))
        native['structures'][sid]['generation_limits']={'max_conditions':None}
        annotations['structures'][sid]['native_sha256']=record_sha256(native['structures'][sid])
        annotations['structures'][sid]['structure']['roles'][0]['max_count']=None
        result=project_catalog(native,annotations)
        self.assertEqual(len(result['catalog']['structures']),1,result['diagnostics'])
        self.assertIsNone(result['catalog']['structures'][0]['roles'][0]['max_count'])

    def test_bundle_loader_validates_bytes_and_preserves_candidate_state(self):
        from task_generator.capabilities import load_catalog_bundles
        from pathlib import Path
        result=load_catalog_bundles([Path('catalogs/bundles/source-placement-v1')])
        self.assertEqual(len(result['native_catalog']['assets']),5)
        self.assertEqual(result['native_catalog']['assets']['manifest:native/basket']['status'],'candidate_only')
        self.assertEqual(len(result['source_lineage']),1)

    def test_source_annotation_supplies_native_stage_mapping_without_physics_changes(self):
        from task_generator.capabilities import materialize_source_semantics
        from tests.generator.test_catalog_projection import synthetic_ready_control
        from task_generator.config import resolve_bindings
        native,annotations,task=synthetic_ready_control()
        result=materialize_source_semantics(native,annotations)
        sid=task['references'][0]['structure_id'];source=result['native_catalog']['structures'][sid]
        self.assertTrue(source['operation_graph']['nodes'])
        self.assertEqual(source['native_goal_nodes'][0]['predicate'],'lifted_held')
        for mid,asset in result['native_catalog']['assets'].items():
            self.assertEqual(asset['semantic_parts'],annotations['assets'][mid]['semantics']['parts'])
            self.assertEqual({k:v for k,v in asset.items() if k!='semantic_parts'},native['assets'][mid])
        self.assertEqual(result['native_catalog']['profiles'],native['profiles'])

    def test_composable_scope_does_not_promote_original_calibration(self):
        from task_generator.capabilities import derive_composable_catalog
        from tests.generator.test_catalog_projection import synthetic_ready_control
        from task_generator.catalog_projection import project_catalog
        native,annotations,_=synthetic_ready_control();before=copy.deepcopy((native,annotations))
        result=derive_composable_catalog(native,annotations)
        self.assertEqual((native,annotations),before)
        original=next(iter(native['structures']));derived=original+':composable-v1'
        self.assertEqual(result['native_catalog']['structures'][derived]['calibration_status'],'pending')
        projection=project_catalog(result['native_catalog'],result['annotations'])
        self.assertTrue(projection['structure_ready'][derived]);self.assertEqual(result['native_catalog']['structures'][derived]['calibration_status'],'pending')
        row=next(s for s in projection['catalog']['structures'] if s['structure_id']==derived)
        self.assertEqual(row['quantity_policy']['source_observed_role_counts']['object']['max'],1)
        self.assertIsNone(row['quantity_policy']['hard_role_counts']['object']['max'])

    def test_missing_public_checker_implementation_is_not_calibration_pending(self):
        from task_generator.capabilities import audit_capabilities
        from task_generator.oracle_checks import CHECKERS
        from tests.generator.test_catalog_projection import synthetic_ready_control
        native,annotations,_=synthetic_ready_control()
        complete=audit_capabilities(native,annotations,checkers=CHECKERS)
        missing=dict(CHECKERS);missing.pop('thread')
        broken=audit_capabilities(native,annotations,checkers=missing)
        self.assertNotIn('checker_implementation_missing:thread',complete['families']['F07']['missing'])
        self.assertIn('checker_implementation_missing:thread',broken['families']['F07']['missing'])
        self.assertEqual(broken['families']['F01']['calibration_status'],'ready')
