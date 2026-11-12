import copy
import unittest

from task_proposer.bindings import validate_resolution
from task_proposer.contracts import validate_document
from tests.outer.test_contracts import fixture


class ResolutionDomainTests(unittest.TestCase):
    def fixture(self, joints=False):
        inputs = fixture('11-generator-input.json')
        value = fixture('05-generator-resolved.json')
        if joints:
            asset = inputs['asset_catalog'][0]
            physical = asset['physical_definition_ref'] + ':joint'
            asset['parts'].append(dict(name='can_control_joint', kind='joint', affordances=[], profile_ref=physical))
            asset['allowed_vary'].append('articulation_qpos')
            inputs['approved_task']['initialization']['allowed_vary'].append('articulation_qpos')
            value['config']['definition'] = copy.deepcopy(inputs['approved_task'])
            inputs['profiles'].append(dict(profile=dict(id=physical, kind='physical', summary='Locked source limits', source_refs=['source@locked']),
                parameter_domains=[dict(entity='can', field='joints', joint_ref='can_control_joint', lower=[-.3], upper=[.3], unit='rad', source_ref=physical)], locked_constraints=[]))
            value['config']['initialization_parameters'][0]['joints'] = [dict(joint_ref='can_control_joint', distribution='uniform', range_rad_or_m=[-.2, .1])]
            value['config']['parameter_sources'].append(dict(json_pointer='/initialization_parameters/0/joints/0/range_rad_or_m', source_ref=physical, kind='hard_profile', explanation='Locked named source joint interval.'))
        return inputs, value

    def test_named_joint_with_source_limits_and_citations_resolves(self):
        inputs, value = self.fixture(True)
        validate_document('generator_inputs_v1', inputs, allow_examples=True)
        validate_document('generator_result_v1', value, allow_examples=True)
        validate_resolution(value, inputs)

    def test_joint_name_template_is_instantiated_for_the_bound_entity(self):
        inputs,value=self.fixture(True)
        inputs['asset_catalog'][0]['parts'][0]['name']='{entity}_control_joint'
        validate_resolution(value,inputs)

    def test_joint_template_cannot_evaluate_attributes_or_other_fields(self):
        from task_proposer.bindings import joint_part_name
        self.assertEqual(joint_part_name('{entity}_joint','device'),'device_joint')
        self.assertEqual(joint_part_name('named_joint','device'),'named_joint')
        for value in ('{entity.foo}','{other}_joint','{entity!r}','{entity:10}','{{entity}}','{entity[0]}'):
            with self.subTest(value=value),self.assertRaises(ValueError):joint_part_name(value,'device')

    def test_direct_config_entry_also_rejects_ambiguous_scalar_samples(self):
        for mutation in ('duplicate','reversed','nonconstant'):
            with self.subTest(mutation=mutation):
                inputs,value=self.fixture(True)
                p=value['config']['initialization_parameters'][0]
                if mutation=='duplicate':p['joints']*=2
                if mutation=='reversed':p['joints'][0]['range_rad_or_m']=[.1,-.2]
                if mutation=='nonconstant':p['joints'][0]['distribution']='constant'
                with self.assertRaises(ValueError):validate_document('resolved_config_v1',value['config'],allow_examples=True)

    def test_joint_limits_names_completeness_distribution_and_variation_are_enforced(self):
        for mutation in ('range', 'name', 'missing', 'duplicate', 'constant', 'vary', 'asset_vary', 'citation', 'physical_domain'):
            with self.subTest(mutation=mutation):
                inputs, value = self.fixture(True)
                p = value['config']['initialization_parameters'][0]
                if mutation == 'range': p['joints'][0]['range_rad_or_m'] = [-.4, .1]
                if mutation == 'name': p['joints'][0]['joint_ref'] = 'invented'
                if mutation == 'missing': p['joints'] = []
                if mutation == 'duplicate': p['joints'] *= 2
                if mutation == 'constant': p['joints'][0]['distribution'] = 'constant'
                if mutation == 'vary': inputs['approved_task']['initialization']['allowed_vary'].remove('articulation_qpos')
                if mutation == 'asset_vary': inputs['asset_catalog'][0]['allowed_vary'].remove('articulation_qpos')
                if mutation == 'citation': value['config']['parameter_sources'][-1]['source_ref'] = inputs['profiles'][0]['profile']['id']
                if mutation == 'physical_domain': inputs['profiles'][-1]['parameter_domains'] = []
                value['config']['definition'] = copy.deepcopy(inputs['approved_task'])
                with self.assertRaises(ValueError): validate_resolution(value, inputs)

    def test_multiple_hard_domains_are_intersected_instead_of_overwritten(self):
        inputs, value = self.fixture()
        domain = copy.deepcopy(inputs['profiles'][2]['parameter_domains'][0])
        domain['lower'][0] = -.1
        inputs['profiles'][2]['parameter_domains'].insert(0, domain)
        # Original center is -.12: the old last-write-wins map drops this tighter bound.
        with self.assertRaisesRegex(ValueError, 'range'): validate_resolution(value, inputs)

    def test_parameter_citations_must_bind_the_domain_that_authorizes_them(self):
        inputs, value = self.fixture()
        value['config']['parameter_sources'][0]['source_ref'] = inputs['profiles'][0]['profile']['id']
        with self.assertRaisesRegex(ValueError, 'source'): validate_resolution(value, inputs)

    def test_malformed_or_conflicting_units_and_ranges_are_rejected(self):
        for mutation in ('unit', 'range', 'source', 'dimension'):
            with self.subTest(mutation=mutation):
                inputs, value = self.fixture()
                domain = inputs['profiles'][2]['parameter_domains'][0]
                if mutation == 'unit': domain['unit'] = 'rad'
                if mutation == 'range': domain['lower'][0] = 1
                if mutation == 'source': domain['source_ref'] = 'invented'
                if mutation == 'dimension': domain['upper'] = [0]
                with self.assertRaises(ValueError): validate_resolution(value, inputs)


if __name__ == '__main__': unittest.main()
