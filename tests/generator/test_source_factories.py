import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from runtime_plugins.tg_generated_env.source_factories import load_toolhang_factories


class VerifiedSourceFactoryTests(unittest.TestCase):
    def test_unverified_source_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            from runtime_plugins.tg_generated_env.source_factories import EXPECTED
            for name in EXPECTED:(p/name).write_text('raise RuntimeError("untrusted source must not execute")')
            with self.assertRaisesRegex(ValueError,'source hash'):load_toolhang_factories(p)

    def test_pinned_arguments_construct_all_objects_without_sdk_mutation(self):
        from runtime_plugins.tg_generated_env import source_factories as factory
        args={'stand_args':{'name':'stand','density':50000.},'frame_args':{'name':'frame','tip_size':(.01,.002,.003,.02)},'real_tool_args':{'name':'tool','friction':(.95,.3,.1)}}
        calls={}
        def constructor(label):
            def create(**kwargs):calls[label]=kwargs;return object()
            return create
        classes={name:constructor(label) for name,label in [('StandWithMount','stand'),('HookFrame','frame'),('RatchetingWrenchObject','tool')]}
        with patch.object(factory,'source_toolhang_arguments',return_value=args),patch.object(factory,'load_toolhang_factories',return_value=classes):
            result=factory.construct_source_toolhang('/unused')
        self.assertEqual(calls,dict(stand=args['stand_args'],frame=args['frame_args'],tool=args['real_tool_args']))
        self.assertEqual(set(result['objects']),{'stand','frame','tool'})
        self.assertEqual(result['tool_args'],args['real_tool_args'])

    def test_bad_argument_source_rejected_before_factory_execution(self):
        from runtime_plugins.tg_generated_env import source_factories as factory
        with tempfile.TemporaryDirectory() as tmp,patch.object(factory,'load_toolhang_factories') as load:
            (Path(tmp)/'source-tool_hang.py').write_text('raise RuntimeError("must not execute")')
            with self.assertRaisesRegex(ValueError,'argument source hash'):factory.construct_source_toolhang(tmp)
            load.assert_not_called()

    def test_pose_witness_is_explicit_finite_and_unit_quaternion(self):
        from runtime_plugins.tg_generated_env.source_factories import validate_toolhang_poses
        good={label:dict(position_m=[0.,0.,1.],quaternion_wxyz=[1.,0.,0.,0.]) for label in ('stand','frame','tool')}
        self.assertEqual(validate_toolhang_poses(good),good)
        import copy
        for change in ('missing','nonfinite','quaternion'):
            bad=copy.deepcopy(good)
            if change=='missing':bad.pop('stand')
            if change=='nonfinite':bad['frame']['position_m'][0]=float('nan')
            if change=='quaternion':bad['tool']['quaternion_wxyz']=[2.,0.,0.,0.]
            with self.assertRaises(ValueError):validate_toolhang_poses(bad)

    def test_source_closure_export_is_hash_bound_and_self_contained(self):
        import hashlib
        from runtime_plugins.tg_generated_env import source_factories as factory
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';source.mkdir()
            expected={}
            for name in factory.EXPECTED:
                raw=('# '+name+'\n').encode();(source/name).write_bytes(raw);expected[name]=hashlib.sha256(raw).hexdigest()
            raw=b'# source arguments\n';(source/'source-tool_hang.py').write_bytes(raw)
            with patch.dict(factory.EXPECTED,expected,clear=True),patch.object(factory,'TOOLHANG_SHA256',hashlib.sha256(raw).hexdigest()):
                refs=factory.export_toolhang_source_closure(source,root/'closure')
                self.assertEqual(len(refs),7)
                for ref in refs:self.assertEqual(hashlib.sha256(Path(ref['path']).read_bytes()).hexdigest(),ref['sha256'])
                (source/next(iter(expected))).write_text('tamper')
                with self.assertRaisesRegex(ValueError,'source hash'):factory.export_toolhang_source_closure(source,root/'bad')
                self.assertFalse((root/'bad').exists())

    def test_nested_cone_and_hollow_imports_use_own_verified_namespace(self):
        import hashlib
        import sys
        from types import ModuleType
        from runtime_plugins.tg_generated_env import source_factories as factory
        snippets={'source-generated_objects.py':'class CompositeObject: pass\nclass CompositeBodyObject: pass\n',
                  'source-hollow_cylinder.py':'from robosuite.models.objects import CompositeObject\nclass HollowCylinderObject(CompositeObject): pass\n',
                  'source-cone.py':'from robosuite.models.objects import CompositeObject\nclass ConeObject(CompositeObject): pass\n',
                  'source-hook_frame.py':'from robosuite.models.objects import CompositeObject\nclass HookFrame(CompositeObject):\n def dependency(self):\n  from robosuite.models.objects import ConeObject\n  return ConeObject\n',
                  'source-stand_with_mount.py':'from robosuite.models.objects import CompositeObject\nclass StandWithMount(CompositeObject): pass\n',
                  'source-ratcheting_wrench.py':'from robosuite.models.objects import CompositeBodyObject, HollowCylinderObject\nclass RatchetingWrenchObject(CompositeBodyObject):\n dependency=HollowCylinderObject\n'}
        sdk=ModuleType('robosuite.models.objects');sdk.CompositeBodyObject=object
        with tempfile.TemporaryDirectory() as tmp:
            for name,raw in snippets.items():(Path(tmp)/name).write_text(raw)
            hashes={name:hashlib.sha256(raw.encode()).hexdigest() for name,raw in snippets.items()}
            with patch.dict(factory.EXPECTED,hashes,clear=True),patch.dict(sys.modules,{'robosuite.models.objects':sdk}):
                classes=factory.load_toolhang_factories(tmp)
                self.assertIs(classes['HookFrame']().dependency(),classes['ConeObject'])
                self.assertIs(classes['RatchetingWrenchObject'].dependency,classes['HollowCylinderObject'])
                self.assertIs(classes['RatchetingWrenchObject'].__bases__[0],classes['CompositeBodyObject'])
                self.assertIs(classes['HookFrame'].__bases__[0],classes['CompositeObject'])
                self.assertFalse(hasattr(sdk,'ConeObject'));self.assertFalse(hasattr(sdk,'HollowCylinderObject'))
                # A source factory's own bytes may stay fixed when its pinned
                # base changes. Its cached class must still bind the new base.
                revised=snippets['source-generated_objects.py']+'# revised dependency\n'
                (Path(tmp)/'source-generated_objects.py').write_text(revised)
                factory.EXPECTED['source-generated_objects.py']=hashlib.sha256(revised.encode()).hexdigest()
                updated=factory.load_toolhang_factories(tmp)
                self.assertIs(updated['HookFrame'].__bases__[0],updated['CompositeObject'])
