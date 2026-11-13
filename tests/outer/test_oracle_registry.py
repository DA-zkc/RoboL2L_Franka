"""Protocol contracts only; synthetic observations establish no native support."""
import unittest


class UnifiedOracleRegistryTests(unittest.TestCase):
    def context(self,family='F02'):
        from task_generator.oracle_registry import OracleContext
        predicate={'F01':'lifted_held','F02':'on_released','F03':'inside_released','F04':'stack_stable','F05':'pushed_to_region'}.get(family,'inserted')
        target='workspace.goal' if family=='F05' else None if family=='F01' else 'b'
        return OracleContext(config={'definition':{'family':family,'task_id':'contract-task','goal':{'conditions':[{'id':'g','predicate':predicate,'subject':'a','target':target,'profile_ref':'goal'}]}}},profiles={'goal':{'source_refs':['fixture:not_native'],'geometry_certificate':{'fixture':'not_native'},'cavity_lower_m':[-1,-1,-1],'cavity_upper_m':[1,1,1]}},bindings={'a':{},'b':{},'workspace':{}},semantic_parts={'a':{'grasp_surface':{'source_ref':'fixture:not_native'}},'b':{'support_surface':{'source_ref':'fixture:not_native'},'contain_region':{'source_ref':'fixture:not_native'}}},provenance={'scope':'offline_contract_test_not_native_proof'})

    def test_registration_without_executor_is_explicit_unknown(self):
        from task_generator.oracle_registry import create_registry
        registry=create_registry()
        for family in ('F01','F02','F04','F05','F06','F11b','Mix'):
            result=registry.measure(self.context(family),None,lambda:None)
            self.assertEqual(result.status,'unknown');self.assertFalse(result.qualified)
            self.assertFalse(registry.resolve(family).preflight(self.context(family)).supported)
            self.assertTrue(result.reason)

    def test_place_contain_stack_share_one_strategy_object(self):
        from task_generator.oracle_registry import create_registry
        def measured(*args):raise AssertionError('not executed in dispatch-only test')
        registry=create_registry({'pick_carry_release':measured})
        self.assertIs(registry.resolve('F02'),registry.resolve('F03'))
        self.assertIs(registry.resolve('F03'),registry.resolve('F04'))
        self.assertNotEqual(registry.resolve('F01').strategy,registry.resolve('F05').strategy)

    def test_empty_or_partial_measurements_never_pass(self):
        from task_generator.oracle_registry import create_registry,OracleObservation,PhaseObservation
        for phases,evidence in (([],[]),([PhaseObservation('approach',1,0.,.05,'pass')],[{'path':'/offline','sha256':'a'*64}])):
            def measured(*args):return OracleObservation('pass','synthetic fixture',phases,evidence,{'terminal_goal':True,'released':True,'support':True})
            with self.subTest(phases=len(phases)):
                with self.assertRaisesRegex(ValueError,'phase|evidence'):
                    create_registry({'pick_carry_release':measured}).measure(self.context(),None,lambda:None)

    def test_missing_source_cavity_or_semantic_part_blocks_executor(self):
        from task_generator.oracle_registry import create_registry
        calls=[]
        def measured(*args):calls.append(True)
        registry=create_registry({'pick_carry_release':measured});context=self.context('F03')
        context.profiles['goal'].pop('geometry_certificate')
        self.assertFalse(registry.resolve('F03').preflight(context).supported)
        self.assertEqual(registry.measure(context,None,lambda:None).status,'unknown')
        context=self.context('F02');context.semantic_parts['a'].pop('grasp_surface')
        self.assertFalse(registry.resolve('F02').preflight(context).supported)
        self.assertEqual(calls,[])

    def test_complete_observation_is_local_only_and_does_not_qualify(self):
        from task_generator.oracle_registry import create_registry,OracleObservation,PhaseObservation
        names=('approach','grasp','carry','release','retreat','hold')
        def measured(context,primitives,heartbeat):
            heartbeat()
            phases=[PhaseObservation(name,1,float(i),float(i)+.05,'pass') for i,name in enumerate(names)]
            return OracleObservation('pass','offline synthetic contract',phases,[{'path':'/offline','sha256':'a'*64}],{'terminal_goal':True,'released':True,'support':True})
        beats=[];result=create_registry({'pick_carry_release':measured}).measure(self.context(),None,lambda:beats.append(True))
        self.assertEqual(result.status,'pass');self.assertFalse(result.qualified);self.assertFalse(result.profile_enabled)
        self.assertTrue(beats)

    def test_duplicate_family_registration_is_rejected(self):
        from task_generator.oracle_registry import create_registry
        registry=create_registry()
        with self.assertRaisesRegex(ValueError,'duplicate'):
            registry.register(registry.resolve('F02'))


if __name__=='__main__':unittest.main()
