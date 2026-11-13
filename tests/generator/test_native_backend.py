import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from runtime_plugins.tg_generated_env import register_suites
from runtime_plugins.tg_generated_env.native_domain import register_native_problem
from runtime_plugins.tg_generated_env.native_export import export_native_model


class BackendTests(unittest.TestCase):
    def test_registration_uses_registry_base_when_decorator_returns_none(self):
        class Parent:pass
        mapping={'libero_tabletop_manipulation':Parent}
        base=SimpleNamespace(__name__='libero.envs.bddl_base_domain',TASK_MAPPING=mapping,register_problem=lambda cls:mapping.update({cls.__name__.lower():cls}))
        def load(name):return base if name.endswith('bddl_base_domain') else SimpleNamespace(Libero_Tabletop_Manipulation=None)
        with patch('runtime_plugins.tg_generated_env.native_domain.importlib.import_module',side_effect=load):
            cls=register_native_problem();self.assertTrue(issubclass(cls,Parent));self.assertIs(register_native_problem(),cls)
    def test_export_closure_and_declared_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'sdk';source.mkdir();mesh=source/'shape.stl';mesh.write_bytes(b'actual-dependency')
            inner=SimpleNamespace(model=SimpleNamespace(get_xml=lambda:f'<mujoco><asset><mesh name="mesh" file="{mesh}"/></asset></mujoco>'))
            refs=export_native_model(inner,root/'build',[source])
            xml=Path(refs[0]['path']).read_text();self.assertNotIn(str(source),xml);self.assertEqual(len(refs),2)
            self.assertEqual(hashlib.sha256(Path(refs[1]['path']).read_bytes()).hexdigest(),refs[1]['sha256'])
            with self.assertRaisesRegex(ValueError,'declared'):export_native_model(inner,root/'bad',[root/'build'])
    def test_registry_v2_checks_descriptor_before_native_registration(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/'task.bddl').write_text('task');(p/'states.json').write_text('[[0]]')
            (p/'native-task.json').write_text('{"schema_version":"native_task_v2"}')
            def digest(name):return hashlib.sha256((p/name).read_bytes()).hexdigest()
            record=dict(name='tg_v2',task_name='t',bddl_path='task.bddl',bddl_sha256=digest('task.bddl'),init_states_path='states.json',init_states_sha256=digest('states.json'),native_task_path='native-task.json',native_task_sha256=digest('native-task.json'))
            (p/'registry.json').write_text(json.dumps(dict(schema_version='generated_suite_registry_v2',suites=[record])))
            mapping={};module=SimpleNamespace(get_benchmark_dict=lambda **kw:mapping,register_benchmark=lambda cls:mapping.update({cls.__name__:cls}))
            with patch('runtime_plugins.tg_generated_env.native_domain.register_native_problem') as register:
                register_suites(p/'registry.json',module);register.assert_called_once()
            (p/'native-task.json').write_text('{}')
            with self.assertRaises(ValueError):register_suites(p/'registry.json',module)

class AssetBindingTests(unittest.TestCase):
    def test_installed_asset_hash_must_match_manifest(self):
        from runtime_plugins.tg_generated_env.native_domain import verify_native_asset
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'object.xml';p.write_text('<mujoco/>')
            obj=SimpleNamespace(file=str(p),asset=None)
            manifest=dict(source_hashes={'object.xml':hashlib.sha256(p.read_bytes()).hexdigest()})
            verify_native_asset(obj,manifest)
            p.write_text('<mujoco model="changed"/>')
            with self.assertRaisesRegex(ValueError,'asset hash'):verify_native_asset(obj,manifest)

class ProceduralExportTests(unittest.TestCase):
    def test_instance_prefix_matching_local_geom_name_is_not_skipped(self):
        import xml.etree.ElementTree as ET
        from runtime_plugins.tg_generated_env.procedural_asset import namespace_serialized_identifiers
        root=ET.fromstring('<mujoco><asset><material name="needle_material" rgba=".1 .2 .3 1"/></asset><worldbody><body name="main"><geom name="needle_vis" material="needle_material" type="box" size=".01 .02 .03" friction=".3 .005 .0001"/><joint name="needle_joint0" type="free"/></body></worldbody></mujoco>')
        obj=__import__('copy').deepcopy(root.find('worldbody/body'))
        namespace_serialized_identifiers((root,obj),'needle_')
        geom=obj.find('geom');self.assertEqual(geom.get('name'),'needle_needle_vis')
        self.assertEqual(geom.get('material'),'needle_needle_material')
        self.assertEqual(root.find('asset/material').get('name'),'needle_needle_material')
        self.assertEqual(obj.find('joint').get('name'),'needle_needle_joint0')
        self.assertEqual(geom.get('size'),'.01 .02 .03');self.assertEqual(geom.get('friction'),'.3 .005 .0001')

    def test_source_constraints_without_immutable_context_cannot_silently_disappear(self):
        import xml.etree.ElementTree as ET
        from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset
        root=ET.fromstring('<mujoco><asset/><worldbody><body name="part_root"><body name="part_a"><joint name="part_angle"/></body></body></worldbody><equality><joint joint1="part_angle"/></equality></mujoco>')
        obj=SimpleNamespace(name='part',naming_prefix='part_',root=root,asset=root.find('asset'),get_obj=lambda:root.find('worldbody/body'))
        before=ET.tostring(root)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'immutable source/default context'):
                export_procedural_asset(obj,Path(tmp)/'export',source_refs=['actual-source'],unit_source_ref='source-units',source_roots=[tmp])
        self.assertEqual(ET.tostring(root),before)

    def test_unvalidated_source_tendon_dependencies_cannot_silently_disappear(self):
        import xml.etree.ElementTree as ET
        from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset
        root=ET.fromstring('<mujoco><asset/><worldbody><body name="part_root"><joint name="part_angle"/></body></worldbody><tendon><fixed name="part_cable"><joint joint="part_angle" coef="1"/></fixed></tendon><equality><tendon tendon1="part_cable"/></equality></mujoco>')
        obj=SimpleNamespace(name='part',naming_prefix='part_',root=root,asset=root.find('asset'),get_obj=lambda:root.find('worldbody/body'))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'source tendon dependencies'):
                export_procedural_asset(obj,Path(tmp)/'export',source_refs=['actual-source'],unit_source_ref='source-units',source_roots=[tmp])

    def test_realized_object_physics_exported_without_reconstruction(self):
        import xml.etree.ElementTree as ET
        from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset
        obj=SimpleNamespace(name='cube',naming_prefix='cube_',asset=ET.fromstring('<asset><material name="cube_material" rgba=".1 .2 .3 1"/></asset>'),get_obj=lambda:ET.fromstring('<body name="cube_main"><joint name="cube_joint0" type="free"/><geom name="cube_g0" type="box" size=".021 .021 .021" density="500" friction="1 .005 .0001" material="cube_material"/></body>'))
        with tempfile.TemporaryDirectory() as tmp:
            manifest=export_procedural_asset(obj,Path(tmp)/'export',source_refs=['actual-source'],unit_source_ref='source-units',source_roots=[tmp])
            tree=ET.parse(manifest['exported_xml'])
            geom=tree.find('.//geom');self.assertEqual(geom.get('density'),'500');self.assertEqual(geom.get('size'),'.021 .021 .021')
            self.assertEqual(geom.get('material'),'material');self.assertEqual(tree.find('.//joint').get('name'),'joint0')
            self.assertEqual(manifest['status'],'candidate_only')

class DependencyClosureTests(unittest.TestCase):
    def test_cubemap_face_file_is_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);image=root/'face.png';image.write_bytes(b'face')
            inner=SimpleNamespace(model=SimpleNamespace(get_xml=lambda:f'<mujoco><asset><texture name="sky" type="skybox" filefront="{image}"/></asset></mujoco>'))
            refs=export_native_model(inner,root/'export',[root])
            self.assertEqual(len(refs),2)
            self.assertNotIn(str(image),Path(refs[0]['path']).read_text())

class LiveFixtureExportTests(unittest.TestCase):
    def test_changed_fixture_pose_uses_live_native_body_parameters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            raw=SimpleNamespace(body_pos=[[0,0,0],[.3,.2,.9]],body_quat=[[1,0,0,0],[1,0,0,0]],
                                body_ipos=[[0,0,0],[0,0,0]],body_iquat=[[1,0,0,0],[1,0,0,0]],
                                body_mass=[0,0],body_inertia=[[0,0,0],[0,0,0]])
            model=SimpleNamespace(_model=raw,body_name2id=lambda name:1)
            inner=SimpleNamespace(model=SimpleNamespace(get_xml=lambda:'<mujoco><worldbody><body name="fixture" pos="0 0 0" euler="0 0 0"/></worldbody></mujoco>'),sim=SimpleNamespace(model=model))
            refs=export_native_model(inner,root/'export',[root])
            import xml.etree.ElementTree as ET
            body=ET.parse(refs[0]['path']).find('.//body')
            self.assertEqual([float(x) for x in body.get('pos').split()],[.3,.2,.9])
            self.assertIsNone(body.get('euler'))

class PhysicalGeomBindingTests(unittest.TestCase):
    def test_visible_physical_geom_has_one_native_id_registration(self):
        from runtime_plugins.tg_generated_env.procedural_asset import bind_physical_geom_metadata
        obj=SimpleNamespace(name='lever',naming_prefix='lever_',_visual_geoms=['physical_visible','visual_only'],_contact_geoms=['collision'])
        bind_physical_geom_metadata(obj,['{entity}_physical_visible','{entity}_collision'])
        self.assertEqual(obj._contact_geoms,['physical_visible','collision'])
        self.assertEqual(obj._visual_geoms,['visual_only'])

    def test_collision_group_label_does_not_decide_physical_geometry(self):
        from runtime_plugins.tg_generated_env.native_domain import native_physical_geoms
        model=SimpleNamespace(nbody=3,ngeom=3,body_parentid=[0,0,1],geom_bodyid=[1,2,2],geom_contype=[0,1,0],geom_conaffinity=[0,1,1])
        self.assertEqual(native_physical_geoms(model,1),[1,2])

class FixedSourceBaseTests(unittest.TestCase):
    def test_explicit_fixed_base_removes_only_original_root_free_joint(self):
        import xml.etree.ElementTree as ET
        from runtime_plugins.tg_generated_env.procedural_asset import export_procedural_asset
        obj=SimpleNamespace(name='frame',naming_prefix='frame_',asset=ET.fromstring('<asset/>'),get_obj=lambda:ET.fromstring('<body name="frame_main"><joint name="frame_free" type="free"/><geom name="frame_g0" type="box" size=".01 .02 .03" density="500" group="0"/><body name="frame_part"><joint name="frame_hinge" type="hinge" range="0 1"/></body></body>'))
        with tempfile.TemporaryDirectory() as tmp:
            result=export_procedural_asset(obj,Path(tmp)/'fixed',source_refs=['actual-source'],unit_source_ref='source-SI',source_roots=[tmp],fixed_base=True)
            tree=ET.parse(result['exported_xml']);self.assertEqual([j.get('name') for j in tree.iter('joint')],['hinge'])
            self.assertEqual(tree.find('.//geom').get('density'),'500')
            self.assertEqual(result['adapter_modifications'][0]['kind'],'fixed_source_root_base')
