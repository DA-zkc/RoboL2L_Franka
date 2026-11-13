"""Offline contracts/analytic geometry; these are not native qualification evidence."""
import unittest
from task_generator.oracle_registry import OracleContext, create_registry


class UnifiedVerifierTests(unittest.TestCase):
    def context(self, family, predicate=None, count=1):
        predicates={'F01':'lifted_held','F02':'on_released','F03':'inside_released','F04':'stack_stable','F05':'pushed_to_region','F06':'inserted','F07':'threaded','F08':'hung'}
        conditions=[dict(id='g'+str(i),predicate=predicate or predicates.get(family,'joint_in_state'),subject='a'+str(i),target='b',profile_ref='p') for i in range(count)]
        mechanism={'F09':'prismatic_drawer','F10':'hinged_door','F11a':'rotary_knob','F11b':'pivot_lever'}.get(family)
        return OracleContext({'definition':{'family':family,'goal':{'conditions':conditions,'order_edges':[]}}},{'p':{'mechanism':mechanism,'source_refs':['offline:test']}},{**{'a'+str(i):{} for i in range(count)},'b':{}})

    def test_all_base_families_have_executable_necessary_plans_without_rollout(self):
        from task_generator.oracle_checks import CHECKERS
        for family in ('F01','F02','F03','F04','F05','F06','F07','F08','F09','F10','F11a','F11b'):
            with self.subTest(family=family):
                plan=create_registry().plan(self.context(family))
                self.assertTrue(plan)
                self.assertTrue(all(item.kind in CHECKERS for item in plan))
                self.assertFalse(any('rollout' in item.kind for item in plan))

    def test_multiple_targets_are_not_silently_dropped(self):
        plan=create_registry().plan(self.context('F03',count=4))
        self.assertEqual({x.condition_id for x in plan if x.condition_id}, {'g0','g1','g2','g3'})
        self.assertIn('shared_scene', {x.kind for x in plan})

    def test_missing_checker_is_global_implementation_error_not_seed_unknown(self):
        from task_generator.oracle_checks import run_checks, MissingChecker
        context=self.context('F01');plan=create_registry().plan(context)
        with self.assertRaises(MissingChecker):run_checks(context,plan,lambda:None,checkers={})

    def test_analytic_geometry_contradictions_are_fail_and_missing_measurement_unknown(self):
        from task_generator.oracle_checks import evaluate_geometry
        self.assertEqual(evaluate_geometry('clearance',{'available_m':.01,'required_m':.02})['status'],'fail')
        self.assertEqual(evaluate_geometry('clearance',{})['status'],'unknown')
        self.assertEqual(evaluate_geometry('clearance',{'available_m':.03,'required_m':.02})['status'],'pass')

    def test_cavity_needs_source_certificate_not_outer_bounds(self):
        from task_generator.oracle_checks import evaluate_geometry
        value={'object_extents_m':[.01,.02,.03],'cavity_extents_m':[.1,.1,.1],'entry_extents_m':[.1,.1], 'retreat_clearance_m':.02,'required_retreat_m':.01}
        self.assertEqual(evaluate_geometry('cavity',value)['status'],'unknown')
        value['source_certificate']='sha256:source';self.assertEqual(evaluate_geometry('cavity',value)['status'],'pass')
        value['object_extents_m'][2]=.2;self.assertEqual(evaluate_geometry('cavity',value)['status'],'fail')

    def test_mix_cycle_fails_and_no_full_trajectory_is_required(self):
        from task_generator.oracle_checks import evaluate_shared_scene
        value={'condition_ids':['a','b'],'edges':[['a','b'],['b','a']],'terminal_boxes':[],'state_requirements':[]}
        self.assertEqual(evaluate_shared_scene(value)['status'],'fail')

    def test_finite_pose_search_miss_remains_unknown(self):
        from task_generator.oracle_checks import normalize_witness
        self.assertEqual(normalize_witness({'status':'unknown','reason':'finite_ik_search_exhausted'})['status'],'unknown')
        with self.assertRaises(ValueError):normalize_witness({'status':'pass','reason':'empty'})

class EvidenceBoundaryTests(unittest.TestCase):
    def test_failed_measurement_without_evidence_is_not_observed_failure(self):
        from task_generator.oracle_checks import run_checks,CheckSpec
        context=OracleContext({}, {}, {},measurements={'x':{'available_m':.01,'required_m':.02}})
        checks=run_checks(context,[CheckSpec('x','clearance',None,'p')],lambda:None)
        self.assertEqual(checks[0]['status'],'unknown')

    def test_stable_overhang_is_not_rejected_by_full_footprint_rule(self):
        from task_generator.oracle_checks import evaluate_geometry
        value={'support_half_extents_m':[.1,.1],'object_half_extents_m':[.2,.2],'com_offset_m':[0,0],'support_gap_m':0,'max_support_gap_m':.001}
        self.assertEqual(evaluate_geometry('support',value)['status'],'pass')

class ConditionCoverageTests(unittest.TestCase):
    context=UnifiedVerifierTests.context
    def test_aggregate_requires_every_condition_and_keeps_fixed_kind_id(self):
        from task_generator.oracle_checks import aggregate_condition_checks
        context=self.context('F03',count=2);plan=create_registry().plan(context)
        checks=[dict(check_id=s.check_id,status='pass',required=True,profile_ref=s.profile_ref,measurements=[],evidence_refs=['raw'],reason='measured') for s in plan]
        aggregate,coverage=aggregate_condition_checks(context,plan,checks,config_hash='a'*64,seed=1001)
        self.assertIn('oracle.cavity',{x['check_id'] for x in aggregate})
        self.assertEqual(len([x for x in coverage['checks'] if x['kind']=='cavity']),2)
        dropped=checks[1:]
        aggregate,_=aggregate_condition_checks(context,plan,dropped,config_hash='a'*64,seed=1001)
        self.assertIn('unknown',{x['status'] for x in aggregate})

    def test_qualification_rejects_coverage_missing_second_target(self):
        from task_generator.oracle_checks import aggregate_condition_checks
        from task_generator.qualification import validate_oracle_coverage
        context=self.context('F03',count=2);plan=create_registry().plan(context)
        checks=[dict(check_id=s.check_id,status='pass',required=True,profile_ref=s.profile_ref,measurements=[],evidence_refs=['raw'],reason='measured') for s in plan]
        _,coverage=aggregate_condition_checks(context,plan,checks,config_hash='a'*64,seed=1001)
        validate_oracle_coverage(coverage,context,config_hash='a'*64,seed=1001,evidence_ids={'raw'})
        coverage['checks'].pop()
        with self.assertRaises(ValueError):validate_oracle_coverage(coverage,context,config_hash='a'*64,seed=1001,evidence_ids={'raw'})

class SweepSamplingTests(unittest.TestCase):
    def test_joint_sweep_spans_current_to_target_with_bounded_spacing(self):
        from task_generator.kinematics import joint_sweep_values
        values=joint_sweep_values(0,[.8,1.],[-1,1],.1)
        self.assertEqual(values[0],0);self.assertTrue(.8<=values[-1]<=1)
        self.assertTrue(all(abs(b-a)<=.10000001 for a,b in zip(values,values[1:])))
        with self.assertRaises(ValueError):joint_sweep_values(0,[2,3],[-1,1],.1)

class TransportCoverageTests(unittest.TestCase):
    def test_carrying_requires_object_collision_sweep_not_only_robot_path(self):
        context=UnifiedVerifierTests().context('F01')
        self.assertIn('object_sweep',{s.kind for s in create_registry().plan(context)})

class StabilityBoundaryTests(unittest.TestCase):
    def test_mid_probe_excursion_cannot_be_hidden_by_stable_last_frame(self):
        from task_generator.physics import judge_stability_samples
        limits={'max_displacement_m':.01,'max_rotation_rad':.1,'max_linear_speed_m_s':.02,'max_angular_speed_rad_s':.2}
        safe={'displacement_m':0.,'rotation_rad':0.,'linear_speed_m_s':0.,'angular_speed_rad_s':0.}
        bad=dict(safe,displacement_m=.03)
        self.assertFalse(judge_stability_samples([safe,bad,safe],limits))
        self.assertTrue(judge_stability_samples([safe,safe],limits))
        with self.assertRaises(ValueError):judge_stability_samples([],limits)

class MissingSharedCheckerTests(unittest.TestCase):
    def test_mix_shared_checker_missing_is_global_capability_gap(self):
        from task_generator.oracle_checks import CHECKERS,MissingChecker
        context=UnifiedVerifierTests().context('F03',count=2)
        checker=CHECKERS.pop('shared_scene')
        try:
            with self.assertRaises(MissingChecker):create_registry().plan(context)
        finally:CHECKERS['shared_scene']=checker

class NativeCloneApiTests(unittest.TestCase):
    def test_native_clone_uses_declared_integration_state_api(self):
        # A small API double allows the state contract to fail without importing
        # a different local MuJoCo version. Real native tests remain separate.
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        from task_generator import kinematics
        values=[.25,.2,.3]
        source=SimpleNamespace(values=values)
        def get_state(model,data,out,spec):out[:]=data.values
        def set_state(model,data,state,spec):data.values=list(state)
        mj=SimpleNamespace(mjtState=SimpleNamespace(mjSTATE_INTEGRATION=7),mj_stateSize=lambda m,s:3,
            mj_getState=get_state,mj_setState=set_state,MjData=lambda m:SimpleNamespace(),mj_forward=lambda m,d:None)
        np=SimpleNamespace(empty=lambda n:[0.]*n)
        with patch.dict(sys.modules,{'mujoco':mj,'numpy':np}):
            clone=kinematics.clone_native_data(object(),source)
        self.assertEqual(clone.values,values);clone.values[0]=9;self.assertEqual(source.values[0],.25)
