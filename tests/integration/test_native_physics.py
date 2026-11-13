"""Native MuJoCo fault injection; no mock can satisfy these checks."""
import os
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativePhysicsTest(unittest.TestCase):
    def setUp(self):
        import mujoco
        from task_generator.physics import measure_native, judge_native
        self.mujoco=mujoco;self.measure=measure_native;self.judge=judge_native
        self.profile=dict(profile_ref='verify:calibration_fixture_v1',max_penetration_m=0.002,
            max_revolute_violation_rad=0.0001,max_prismatic_violation_m=0.0001,
            workspace_bounds_m=[[-1,-1,0],[1,1,1]])

    def scene(self,z=0.05,joint='<freejoint/>'):
        m=self.mujoco.MjModel.from_xml_string(f'<mujoco><worldbody><geom name="floor" type="plane" size="2 2 .1"/>'
            f'<body name="target" pos="0 0 {z}">{joint}<geom name="cube" type="box" size=".05 .05 .05" mass=".1"/>'
            '</body></worldbody></mujoco>')
        d=self.mujoco.MjData(m);self.mujoco.mj_forward(m,d)
        return m,d

    def statuses(self,m,d):
        value=self.measure(m,d,[1]);return {c['check_id']:c['status'] for c in self.judge(value,self.profile)}

    def test_supported_valid_cube_and_deep_penetration(self):
        m,d=self.scene();self.assertTrue(all(s=='pass' for s in self.statuses(m,d).values()))
        m,d=self.scene(z=-0.1)
        self.assertEqual(self.statuses(m,d)['penetration'],'fail')
        self.assertEqual(self.statuses(m,d)['target_workspace'],'fail')

    def test_static_cross_entity_overlap_is_measured_without_native_contacts(self):
        m,d=self.scene(z=.04,joint='')
        self.assertEqual(d.ncon,0)
        self.assertEqual(self.statuses(m,d)['penetration'],'fail')
        m,d=self.scene(z=.05,joint='')
        self.assertEqual(self.statuses(m,d)['penetration'],'pass')
        m=self.mujoco.MjModel.from_xml_string('<mujoco><worldbody><body name="source"><geom type="box" size=".1 .1 .1"/><body><geom type="box" size=".1 .1 .1"/></body></body><body pos=".15 0 0"><geom type="box" size=".1 .1 .1"/></body></worldbody></mujoco>')
        d=self.mujoco.MjData(m);self.mujoco.mj_forward(m,d)
        measured=self.measure(m,d,[1,3])
        self.assertTrue(measured['contacts'])
        self.assertNotIn([0,1],[row['geom_pair'] for row in measured['contacts']])
        self.assertGreater(max(row['penetration_m'] for row in measured['contacts']),.002)

    def test_nonfinite_state_and_missing_target_collision_are_rejected(self):
        m,d=self.scene();d.qpos[0]=float('nan')
        self.assertEqual(self.statuses(m,d)['native_state_finite'],'fail')
        m,d=self.scene();m.geom_contype[1]=m.geom_conaffinity[1]=0
        self.assertEqual(self.statuses(m,d)['collision_geometry'],'fail')

    def test_out_of_limit_joint_and_invalid_inertia_are_rejected(self):
        m,d=self.scene(joint='<joint type="slide" axis="1 0 0" limited="true" range="-.1 .1"/>')
        d.qpos[0]=0.3;self.mujoco.mj_forward(m,d)
        self.assertEqual(self.statuses(m,d)['joint_limits'],'fail')
        m,d=self.scene();m.body_inertia[1,0]=-1
        self.assertEqual(self.statuses(m,d)['mass_inertia_valid'],'fail')

    def test_empty_required_target_binding_cannot_pass(self):
        m,d=self.scene()
        with self.assertRaises(ValueError):self.measure(m,d,[])

    def test_dynamic_weld_group_requires_mass_and_positive_aggregate_inertia(self):
        # One CPU model, one baseline forward. Faults are inspected directly;
        # no solver/forward step may hide the independent mass/inertia defect.
        import numpy as np
        model=self.mujoco.MjModel.from_xml_string(
            '<mujoco><worldbody><geom type="plane" size="2 2 .1"/>'
            '<body name="plain" pos="0 0 .3"><freejoint/><geom type="sphere" size=".04" mass=".2"/></body>'
            '<body name="composite" pos=".3 0 .3"><freejoint/>'
            '<body pos="-.03 0 0"><geom type="box" size=".02 .02 .02" mass=".1"/></body>'
            '<body pos=".03 0 0"><geom type="box" size=".02 .02 .02" mass=".1"/></body>'
            '<body pos="0 .03 0"><geom type="box" size=".02 .02 .02" mass=".1"/></body></body>'
            '<body name="static_empty"><body><geom type="box" size=".02 .02 .02" pos=".5 0 .1" mass=".1"/></body></body>'
            '</worldbody></mujoco>')
        data=self.mujoco.MjData(model);self.mujoco.mj_forward(model,data)
        original_mass=model.body_mass.copy();original_inertia=model.body_inertia.copy()
        qpos=data.qpos.copy();plain=int(model.body('plain').id);composite=int(model.body('composite').id)
        groups={root:np.flatnonzero(model.body_weldid==model.body_weldid[root]) for root in (plain,composite)}
        self.assertEqual(float(model.body_mass[composite]),0.)
        self.assertEqual(float(model.body_mass[0]),0.)
        self.assertTrue(self.measure(model,data,[composite])['mass_inertia_valid'])
        for root in (plain,composite):
            members=groups[root]
            try:
                with self.subTest(fault='zero_total_dynamic_mass',root=root):
                    model.body_mass[members]=0;model.body_inertia[members]=0
                    measured=self.measure(model,data,[root])
                    self.assertTrue(measured['finite'])
                    self.assertFalse(measured['mass_inertia_valid'])
            finally:model.body_mass[:]=original_mass;model.body_inertia[:]=original_inertia
        try:
            with self.subTest(fault='zero_dynamic_rotational_inertia'):
                model.body_inertia[groups[plain]]=0
                self.assertFalse(self.measure(model,data,[plain])['mass_inertia_valid'])
        finally:model.body_inertia[:]=original_inertia
        # Three non-collinear welded point masses have positive composite
        # inertia from parallel-axis terms, despite each child's zero diagonal.
        model.body_inertia[groups[composite]]=0
        self.assertTrue(self.measure(model,data,[composite])['mass_inertia_valid'])
        model.body_inertia[:]=original_inertia
        static=np.flatnonzero(model.body_weldid==0);model.body_mass[static]=0;model.body_inertia[static]=0
        self.assertTrue(self.measure(model,data,[plain])['mass_inertia_valid'])
        self.assertTrue(np.array_equal(data.qpos,qpos))


if __name__=='__main__':unittest.main(verbosity=2)
