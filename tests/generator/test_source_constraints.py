import copy
import unittest
import xml.etree.ElementTree as ET


def row(name=None,coefficient=174):
    attributes={'joint1':'device_knob','joint2':'device_burner','polycoef':'0 '+str(coefficient)+' 0 0 0'}
    if name is not None:attributes['name']=name
    return dict(tag='joint',attributes=attributes,parameters=dict(data=[0,coefficient,0,0,0],solref=[.02,1],solimp=[.9,.95,.001,.5,2],active=True),objects=[dict(kind='joint',name='device_knob'),dict(kind='joint',name='device_burner')],references={'device_knob':.2,'device_burner':.03})


class SourceConstraintMergeTests(unittest.TestCase):
    def test_names_and_scalar_constraint_references_keep_whitespace_identifiers(self):
        from runtime_plugins.tg_generated_env.procedural_asset import namespace_serialized_identifiers
        root=ET.fromstring('<mujoco><worldbody><body name="knob 1"/><body name="burner plate"/><body name="anchor"/><body name="frame"/></worldbody><equality><weld name="pair constraint" body1="knob 1" body2="burner plate"/></equality><deformable><flex name="cloth" body="anchor frame"/></deformable></mujoco>')
        namespace_serialized_identifiers((root,),'component_1_')
        self.assertEqual(root.find('./worldbody/body').get('name'),'component_1_knob 1')
        weld=root.find('./equality/weld');self.assertEqual(weld.get('body1'),'component_1_knob 1');self.assertEqual(weld.get('body2'),'component_1_burner plate')
        self.assertEqual(weld.get('name'),'component_1_pair constraint')
        self.assertEqual(root.find('./deformable/flex').get('body'),'component_1_anchor component_1_frame')

    def test_all_unnamed_duplicates_are_retained_and_repeat_install_is_idempotent(self):
        from runtime_plugins.tg_generated_env.source_constraints import merge_equality_records
        target=ET.Element('equality');source=[dict(row(),entity='device',source_index=i) for i in range(2)];before=copy.deepcopy(source)
        records=merge_equality_records(target,source,[])
        self.assertEqual(len(target),2);self.assertEqual(source,before)
        again=merge_equality_records(target,source,[dict(r,index=i) for i,r in enumerate(source)])
        self.assertEqual(len(target),2);self.assertEqual([r['target_index'] for r in again],[0,1])
        self.assertEqual([r['target_index'] for r in records],[0,1])

    def test_named_conflict_is_rejected_without_replacing_existing_constraint(self):
        from runtime_plugins.tg_generated_env.source_constraints import merge_equality_records
        target=ET.Element('equality');existing=row('source_coupling',3);ET.SubElement(target,'joint',existing['attributes']);before=ET.tostring(target)
        with self.assertRaisesRegex(ValueError,'conflicting source equality'):
            merge_equality_records(target,[dict(row('source_coupling'),entity='device',source_index=0)],[dict(existing,index=0)])
        self.assertEqual(ET.tostring(target),before)

    def test_solver_defaults_are_materialized_without_mutating_the_source(self):
        from runtime_plugins.tg_generated_env.source_constraints import merge_equality_records
        source=row();source['parameters']['solref']=[.037,2];target=ET.Element('equality')
        merge_equality_records(target,[dict(source,entity='device',source_index=0)],[])
        self.assertEqual(list(map(float,target[0].get('solref').split())),[.037,2])
        self.assertNotIn('solref',source['attributes'])
