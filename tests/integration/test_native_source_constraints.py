"""Actual generated LIBERO environment, rather than a standalone SDK merge."""
import copy
import hashlib
import importlib
import json
import os
from pathlib import Path
import tempfile
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo and original SDK')
class NativeSourceConstraintTests(unittest.TestCase):
    def test_two_native_instances_namespace_whitespace_names_and_scalar_references(self):
        import mujoco
        from robosuite.models.base import MujocoXML
        from runtime_plugins.tg_generated_env.procedural_asset import register_procedural_asset
        xml='<mujoco><compiler angle="radian"/><asset/><worldbody><body name="envelope"><body name="root"><body name="knob 1"><joint name="angle joint" type="hinge" ref=".2"/><geom name="knob geom" type="sphere" size=".02" mass=".1"/></body><body name="burner plate" pos=".1 0 0"><joint name="passive joint" type="slide" ref=".03"/><geom name="burner geom" type="sphere" size=".02" mass=".1"/></body></body></body></worldbody><equality><joint name="source pair" joint1="angle joint" joint2="passive joint" polycoef="0 174 0 0 0"/></equality></mujoco>'
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source.xml';source.write_text(xml)
            cls=register_procedural_asset('tg_test_space_names_constraints',source)
            first=cls(name='component_0');second=cls(name='component_1')
            scene=Path(directory)/'scene.xml';scene.write_text('<mujoco><compiler angle="radian"/><worldbody/></mujoco>')
            combined=MujocoXML(str(scene));combined.merge([first,second])
            model=mujoco.MjModel.from_xml_string(combined.get_xml())
            self.assertEqual(model.neq,2)
            for component in ('component_0','component_1'):
                self.assertGreater(model.body(component+'_knob 1').id,0)
                self.assertGreater(model.body(component+'_burner plate').id,0)
                self.assertGreaterEqual(model.joint(component+'_angle joint').id,0)
                self.assertGreaterEqual(model.joint(component+'_passive joint').id,0)
            self.assertNotEqual(model.body('component_0_knob 1').id,model.body('component_1_knob 1').id)
            self.assertEqual(source.read_text(),xml)

    def test_generated_env_preserves_all_source_eq_defaults_refs_motion_and_paired_goal(self):
        self._exercise_generated_env('radian')

    def test_degree_source_reference_cannot_silently_become_a_radian_reference(self):
        self._exercise_generated_env('degree')

    def test_export_roundtrip_preserves_source_eq_in_final_generated_env(self):
        self._exercise_generated_env('radian',export_roundtrip=True)

    def _exercise_generated_env(self,angle,*,export_roundtrip=False):
        import mujoco
        import numpy as np
        from tests.generator.test_articulated_bindings import ArticulatedCompilerTests
        from task_generator.compiler import build
        from runtime_plugins.tg_generated_env.native_domain import register_native_problem
        from runtime_plugins.tg_generated_env.source_constraints import verify_source_equalities,install_source_equalities
        from runtime_plugins.tg_generated_env.articulated import articulation_joint_values
        from runtime_plugins.tg_generated_env import native_benchmark
        register_native_problem()
        package=native_benchmark().__name__.rsplit('.',1)[0]
        wrapper_type=importlib.import_module(package+'.envs').OffScreenRenderEnv
        bodies=[];eq=[]
        for i in range(5):
            bodies.append(f'<body name="knob_{i}" pos="{i*.06} 0 .03"><joint name="knob_joint_{i}" type="hinge" axis="0 0 1" limited="true" range="-1.57 0" ref="-.2"/><geom name="knob_geom_{i}" type="sphere" size=".01" mass=".1"/></body>')
            bodies.append(f'<body name="burner_{i}" pos="{i*.06} .04 .03"><joint name="burner_joint_{i}" type="slide" axis="1 0 0" limited="true" range="-.009 0" ref="-.001"/><geom name="burner_geom_{i}" type="sphere" size=".005" mass=".1"/></body>')
            eq.append(f'<joint joint1="knob_joint_{i}" joint2="burner_joint_{i}" polycoef="0 174 0 0 0"/>')
        # A non-joint source equality exercises effective defaults and the
        # engine-derived weld reference pose in the actual generated scene.
        eq.append('<weld name="source_weld" body1="burner_4" body2="root"/>')
        xml='<mujoco><compiler angle="radian"/><default><equality solref=".037 2"/></default><asset/><worldbody><body name="asset_envelope"><body name="root">'+''.join(bodies)+'<site name="default_site" pos="0 0 .03"/></body><site name="bottom_site" pos="0 0 0"/><site name="top_site" pos="0 0 .05"/><site name="horizontal_radius_site" pos=".3 0 0"/></body></worldbody><equality>'+''.join(eq)+'</equality><equality/></mujoco>'
        xml=xml.replace('<compiler angle="radian"/>','<compiler angle="'+angle+'"/>')
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source.xml';source.write_text(xml);sha=hashlib.sha256(source.read_bytes()).hexdigest()
            if export_roundtrip:
                from runtime_plugins.tg_generated_env.procedural_asset import register_procedural_asset,export_procedural_asset
                source_bytes=source.read_bytes()
                cls=register_procedural_asset('tg_export_source_eq_'+''.join(chr(ord('a')+int(c,16)) for c in sha[:12]),source)
                obj=cls(name='source_instance');before=obj.get_xml()
                exported=export_procedural_asset(obj,Path(directory)/'exported',source_refs=[str(source)],unit_source_ref=str(source),source_roots=[directory])
                source=Path(exported['exported_xml']);native=mujoco.MjModel.from_xml_path(str(source))
                self.assertEqual(native.neq,6,'procedural export must preserve source constraints before reload')
                self.assertTrue(all(abs(float(native.eq_solref[i,0])-.037)<1e-12 for i in range(6)))
                self.assertEqual(obj.get_xml(),before,'export must not mutate the source instance')
                self.assertEqual((Path(directory)/'source.xml').read_bytes(),source_bytes)
                sha=hashlib.sha256(source.read_bytes()).hexdigest()
                xml=source.read_text()
            config,catalog=ArticulatedCompilerTests().fixture('F11a');entity=config['definition']['goal']['conditions'][0]['subject'];binding=config['asset_bindings'][0];mid=binding['manifest_id'];asset=catalog['assets'][mid]
            catalog['asset_roots']=[str(Path(directory).resolve())]
            category='tg_source_eq_'+''.join(chr(ord('a')+int(c,16)) for c in sha[:12])
            asset.update(category=category,factory='serialized_mjcf',procedural_xml={'path':str(source),'sha256':sha},source_hashes={str(source):sha},source_refs=[str(source)],native_kind='fixture',units='m_kg_s',collision_geometry=True,runtime_compatible=True)
            names=[name for i in range(5) for name in ('knob_joint_'+str(i),'burner_joint_'+str(i))]
            asset['native_binding']=dict(body='{entity}_root',joints=['{entity}_'+n for n in names],sites=['{entity}_default_site'],geoms=['{entity}_'+n for i in range(5) for n in ('knob_geom_'+str(i),'burner_geom_'+str(i))])
            scalar=[]
            for name in names:
                knob=name.startswith('knob');row=dict(joint_ref='{entity}_'+name,joint_type='hinge' if knob else 'slide',axis=[0,0,1] if knob else [1,0,0],limits=[-1.57,0] if knob else [-.009,0],source_refs=[str(source)],geometry_refs=['sha256:'+sha])
                if name=='knob_joint_0':row['mechanism']='rotary_knob'
                scalar.append(row)
            asset['scalar_joints']=scalar
            config['definition']['entities']=config['definition']['entities'][:1];config['asset_bindings']=config['asset_bindings'][:1];config['initialization_parameters']=config['initialization_parameters'][:1]
            initial=config['initialization_parameters'][0];initial['joints']=[dict(joint_ref=entity+'_'+n,distribution='constant',range_rad_or_m=[-.2,-.2] if n.startswith('knob') else [-.001,-.001]) for n in names]
            config['definition']['scene']['relations']=[dict(kind='fixed_to',subject=entity,target='workspace.table')]
            reference=config['definition']['references'][0];reference['role_bindings']=[dict(role='device',entities=[entity])];structure=catalog['structures'][reference['structure_id']];structure['roles']=['device']
            condition=config['definition']['goal']['conditions'][0];condition['target']=None;profile=catalog['profiles'][condition['profile_ref']]
            profile.update(joint_ref=entity+'_knob_joint_0',joint_type='hinge',axis=[0,0,1],limits=[-1.57,0],mechanism='rotary_knob',target_interval=[-1.22,-.62],state_label='on',require_released=False,source_refs=[str(source)],geometry_refs=['sha256:'+sha],source_joint_couplings=[dict(joint1=entity+'_knob_joint_0',joint2=entity+'_burner_joint_0',polycoef=[0,174,0,0,0],source_refs=[str(source)])],benchmark_goal=dict(joint_refs=[entity+'_knob_joint_0',entity+'_burner_joint_0'],target=[-.92,-.01],threshold_l2=.3,source_refs=[str(source)]))
            folder=Path(directory)/'build';build(config,folder,catalog)
            if angle=='degree':
                with self.assertRaisesRegex(ValueError,'source equality qpos0 reference'):
                    wrapper_type(bddl_file_name=str(folder/'task.bddl'),camera_heights=32,camera_widths=32)
                return
            wrapper=wrapper_type(bddl_file_name=str(folder/'task.bddl'),camera_heights=32,camera_widths=32)
            try:
                wrapper.seed(1002);wrapper.reset();env=wrapper.env;model=env.sim.model._model;data=env.sim.data._data
                self.assertEqual(model.neq,6,'all five source pairs and the weld must survive real LIBERO task assembly')
                contract=env._tg_source_equalities;self.assertEqual(len(contract['source_rows']),6)
                self.assertTrue(verify_source_equalities(model,contract))
                self.assertTrue(all(abs(float(model.eq_solref[i,0])-.037)<1e-12 for i in range(model.neq)))
                lookup=env.sim.model.joint_name2id;main=int(lookup(profile['joint_ref']));passive=int(lookup(profile['benchmark_goal']['joint_refs'][1]));ma=int(model.jnt_qposadr[main]);pa=int(model.jnt_qposadr[passive])
                self.assertEqual(float(model.qpos0[ma]),-.2);self.assertEqual(float(model.qpos0[pa]),-.001)
                refs={name:float(model.qpos0[int(model.jnt_qposadr[int(lookup(name))])]) for name in profile['benchmark_goal']['joint_refs']}
                self.assertFalse(env.observe_generated_goal()['condition_values'][condition['id']])
                for name,values in articulation_joint_values(profile,-.92,reference_values=refs).items():env.sim.data.set_joint_qpos(name,values[0])
                mujoco.mj_forward(model,data);self.assertTrue(env.observe_generated_goal()['condition_values'][condition['id']])
                first=float(data.qpos[pa]);data.qfrc_applied[int(model.jnt_dofadr[main])]=-1e-5
                for _ in range(100):mujoco.mj_step(model,data)
                self.assertLess(float(data.qpos[pa]),first,'actual equality must move the passive source coordinate')
                data.qpos[ma]=-.62;data.qpos[pa]=0;mujoco.mj_forward(model,data)
                self.assertFalse(env.observe_generated_goal()['condition_values'][condition['id']],'the original two-coordinate strict threshold must reject this state')
                # Fault an untargeted source pair: global source validation must
                # reject it even though no task condition mentions that pair.
                saved=float(model.eq_data[1,1]);model.eq_data[1,1]=173.
                with self.assertRaisesRegex(ValueError,'source equality parameters'):verify_source_equalities(model,contract)
                model.eq_data[1,1]=saved
                before=len(env.model.equality);install_source_equalities(env.model,[(entity,env.get_object(entity))]);self.assertEqual(len(env.model.equality),before)
            finally:wrapper.close()
            self.assertEqual(source.read_text(),xml)
