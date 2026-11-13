"""Actual MuJoCo file-resolution and source-preserving closure differential."""
import hashlib
import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
import zlib


def _png(color):
    def chunk(kind,data):return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    raw=b''.join(b'\0'+bytes(color)*2 for _ in range(2))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires actual MuJoCo')
class NativeFileDependencyTests(unittest.TestCase):
    def test_effective_compiler_directories_and_include_fallback_match_actual_mesh_hfield_texture(self):
        import mujoco
        import numpy as np
        from runtime_plugins.tg_generated_env.native_export import export_native_model
        from task_generator.importers.native_check import compare_models
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'parts').mkdir()
            for folder,scale,color in (('old',.05,(200,20,20)),('new',.08,(20,200,20))):
                target=root/folder;target.mkdir()
                (target/'shape.obj').write_text('v 0 0 0\nv '+str(scale)+' 0 0\nv 0 '+str(scale)+' 0\nv 0 0 '+str(scale)+'\nf 1 3 2\nf 1 2 4\nf 1 4 3\nf 2 3 4\n')
                (target/'image.png').write_bytes(_png(color));(target/'height.bin').write_bytes(struct.pack('<ii4f',2,2,0.,1.,.25,.75))
            # This file is available only beside the including XML. The native
            # main-directory-first/current-directory-fallback must retain it.
            (root/'parts/local.xml').write_text('<mujocoinclude><body name="fallback_body" pos=".2 .1 .3"><geom type="sphere" size=".01"/></body></mujocoinclude>')
            (root/'parts/assets.xml').write_text('<mujocoinclude><asset><mesh name="shape" file="shape.obj"/><texture name="image" type="2d" file="image.png"/><material name="paint" texture="image"/><hfield name="terrain" nrow="2" ncol="2" size=".1 .1 .1 .05" file="height.bin"/></asset></mujocoinclude>')
            (root/'parts/world.xml').write_text('<mujocoinclude><include file="local.xml"/><body name="moving"><joint name="angle" type="hinge" damping=".1"/><geom type="mesh" mesh="shape" density="500" material="paint"/></body><geom type="hfield" hfield="terrain" pos=".5 .5 0"/></mujocoinclude>')
            variants=('<compiler meshdir="old" texturedir="old"/><compiler assetdir="new"/>','<compiler assetdir="old" meshdir="new" texturedir="new"/>','<compiler assetdir="new"/><compiler angle="radian"/>')
            for index,settings in enumerate(variants):
                with self.subTest(settings=settings):
                    raw='<mujoco>'+settings+'<include file="parts/assets.xml"/><worldbody><include file="parts/world.xml"/></worldbody></mujoco>'
                    source=root/'main.xml';source.write_text(raw);native=mujoco.MjModel.from_xml_path(str(source))
                    before={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file() and not any(part.startswith('out') for part in p.relative_to(root).parts)}
                    refs=export_native_model(SimpleNamespace(model=SimpleNamespace(get_xml=lambda:raw)),root/('out'+str(index)),[root],source_base=root)
                    copied=mujoco.MjModel.from_xml_path(refs[0]['path']);comparison=compare_models(native,copied);self.assertEqual(comparison['status'],'pass',comparison)
                    for field in ('mesh_vert','mesh_face','hfield_size','hfield_data'):
                        np.testing.assert_array_equal(getattr(native,field),getattr(copied,field),err_msg=field)
                    texture_field='tex_data' if hasattr(native,'tex_data') else 'tex_rgb'
                    np.testing.assert_array_equal(getattr(native,texture_field),getattr(copied,texture_field))
                    self.assertEqual({p:hashlib.sha256(p.read_bytes()).hexdigest() for p in before},before)

    def test_repeated_include_is_rejected_by_native_and_public_export(self):
        import mujoco
        from runtime_plugins.tg_generated_env.native_export import export_native_model
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'part.xml').write_text('<mujocoinclude><compiler angle="radian"/></mujocoinclude>')
            raw='<mujoco><include file="part.xml"/><include file="part.xml"/><worldbody/></mujoco>'
            source=root/'main.xml';source.write_text(raw)
            with self.assertRaisesRegex(ValueError,'already included'):mujoco.MjModel.from_xml_path(str(source))
            with self.assertRaisesRegex(ValueError,'already included'):export_native_model(SimpleNamespace(model=SimpleNamespace(get_xml=lambda:raw)),root/'out',[root],source_base=root)

    @unittest.skipUnless(os.environ.get('TG_REFERENCE_D4RL_XML'),'requires explicitly selected immutable D4RL XML')
    def test_actual_d4rl_workspace_full_file_closure_and_fixed_reference_remain_valid(self):
        from runtime_plugins.tg_generated_env.native_export import export_native_model
        from runtime_plugins.tg_generated_env.native_workspace import validate_workspace_profile
        from task_generator.runtime_catalog import stage_functional_source_closure
        from task_proposer.artifacts import file_ref,read_ref
        import math
        source=Path(os.environ['TG_REFERENCE_D4RL_XML']).resolve(strict=True)
        # A full export of all XML/includes and binary assets, without deleting
        # any task/robot geometry from the actual source dependency graph.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);mapping=[]
            refs=export_native_model(SimpleNamespace(model=SimpleNamespace(get_xml=lambda:source.read_text())),root/'full-export',[source.parents[3]],source_base=source.parent,dependency_mapping=mapping)
            self.assertGreater(len(refs),20);self.assertTrue(any(row['source']['path'].endswith('.stl') for row in mapping))
            arena=root/'arena.xml';arena.write_text('<mujoco><worldbody><geom name="actual_ground" type="plane" size="3 3 .1"/></worldbody></mujoco>')
            evidence={source.as_posix():file_ref(source),str(arena):file_ref(arena)}
            for row in mapping:evidence[row['source']['path']]=row['source']
            profile=dict(native_workspace=dict(schema_version='fixed_panda_workspace_v1',anchor='workspace.world',arena=dict(type='floor',scene_xml=file_ref(arena)),robot_mount=dict(frame='robot_root_body',position_m=[0.,0.,1.8],rpy_rad=[0.,0.,1.57],source_frame=dict(xml_ref=file_ref(source),body_name='panda0_link0')),source_evidence=list(evidence.values())))
            workspace=profile['native_workspace'];workspace['source_evidence']=list(reversed(workspace['source_evidence']));profile['native_workspace']={'source_evidence':workspace['source_evidence'],**{key:value for key,value in workspace.items() if key!='source_evidence'}}
            initial=validate_workspace_profile(profile)
            native=dict(assets={},profiles={'workspace':profile},structures={},asset_roots=[str(source.parents[3]),str(root)])
            annotations=dict(assets={},profiles={},structures={},revision='native-source-closure-diagnostic')
            closed=stage_functional_source_closure(native,annotations,root/'closed',source_roots=[source.parents[3],root]);final=validate_workspace_profile(closed['native_catalog']['profiles']['workspace'])
            self.assertEqual(final['source_robot_pose'],initial['source_robot_pose']);self.assertEqual(final['robot_mount']['position_m'],[0.,0.,1.8])
            self.assertEqual(len(final['source_arena_geometry']),1)
            for row in closed['source_mapping']:
                read_ref(row['source'],json_value=False);read_ref(row['staged'],json_value=False)
