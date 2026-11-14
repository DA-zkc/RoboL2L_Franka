"""Exact foreign dependency refs, never a broad filesystem escape permission."""
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from task_proposer.artifacts import file_ref,seal
from task_generator.qualification import verify_tree


class ExternalEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve();self.root=self.base/'private';self.root.mkdir()
        self.foreign=self.base/'sdk.py';self.foreign.write_text('# frozen SDK source\n')
        self.ref=file_ref(self.foreign)

    def test_default_boundary_stays_private(self):
        with self.assertRaisesRegex(ValueError,'escapes'):verify_tree(self.ref,self.root)

    def test_only_the_exact_approved_file_hash_can_cross(self):
        verify_tree(self.ref,self.root,allowed_external_refs=[self.ref])
        other=self.base/'other.py';other.write_bytes(self.foreign.read_bytes())
        with self.assertRaises(ValueError):verify_tree(file_ref(other),self.root,allowed_external_refs=[self.ref])
        self.foreign.write_text('# changed source\n')
        with self.assertRaisesRegex(ValueError,'hash'):verify_tree(self.ref,self.root,allowed_external_refs=[self.ref])

    def test_foreign_json_does_not_whitelist_its_nested_foreign_references(self):
        outside=self.base/'outside';outside.mkdir();value=seal(outside,dict(dependency=self.ref))
        with self.assertRaises(ValueError):verify_tree(value,self.root,allowed_external_refs=[value])
        verify_tree(value,self.root,allowed_external_refs=[value,self.ref])

    def test_self_declared_allowlist_inside_artifact_does_not_grant_access(self):
        value=seal(self.root,dict(allowed_external_refs=[self.ref],dependency=self.ref))
        with self.assertRaises(ValueError):verify_tree(value,self.root)

    def test_build_without_native_runtime_proof_has_no_foreign_permissions(self):
        from task_generator.qualification import runtime_external_refs
        runtime=seal(self.root,dict(version='offline fixture'))
        build=seal(self.root,dict(runtime_lock=runtime))
        self.assertEqual(runtime_external_refs(build,self.root),[])

    def test_compile_runtime_mismatch_rejects_before_issuing_external_capabilities(self):
        from task_generator.qualification import verify_build_tree
        first=seal(self.root,dict(version='first-runtime'))
        other=seal(self.root,dict(version='other-runtime'))
        runtime=seal(self.root,dict(proof_native_compile_runtime=first))
        build=seal(self.root,dict(runtime_lock=runtime))
        with patch('task_generator.qualification.runtime_external_refs') as authority:
            with self.assertRaisesRegex(ValueError,'actual compile runtime'):verify_build_tree(build,self.root,expected_runtime=other)
            authority.assert_not_called()

    def test_equal_interpreter_bytes_in_another_prefix_do_not_authorize_numpy(self):
        from task_generator.qualification import runtime_external_refs
        native=self.base/'native';(native/'bin').mkdir(parents=True)
        python=native/'bin/python';python.write_bytes(b'shared interpreter bytes')
        foreign=self.base/'foreign';(foreign/'bin').mkdir(parents=True)
        other=foreign/'bin/python';other.write_bytes(python.read_bytes())
        numpy=foreign/'lib/numpy';numpy.mkdir(parents=True);(numpy/'__init__.py').write_text('# foreign numpy\n')
        sdk=seal(self.root,dict(files={},module_roots={}))
        lock=dict(python=str(python),python_sha256=file_ref(python)['sha256'],sdk_lock=sdk,catalog=seal(self.root,{}),source_roots=[str(self.base)])
        runtime=seal(self.root,dict(proof_native_compile_runtime=seal(self.root,dict(test_only=True))))
        build=seal(self.root,dict(runtime_lock=runtime))
        from types import SimpleNamespace
        with patch('task_generator.native_worker.verify_runtime',return_value=lock),patch('sys.executable',str(other)),patch('sys.prefix',str(foreign)),patch('importlib.util.find_spec',return_value=SimpleNamespace(origin=str(numpy/'__init__.py'))):
            self.assertEqual(runtime_external_refs(build,self.root),[file_ref(python)])

    def test_matching_native_prefix_can_authorize_only_actual_numpy_origin(self):
        from task_generator.qualification import runtime_external_refs
        native=self.base/'native';(native/'bin').mkdir(parents=True)
        python=native/'bin/python';python.write_bytes(b'native interpreter bytes')
        numpy=native/'lib/numpy';numpy.mkdir(parents=True);(numpy/'__init__.py').write_text('# native numpy\n')
        sdk=seal(self.root,dict(files={},module_roots={}))
        lock=dict(python=str(python),python_sha256=file_ref(python)['sha256'],sdk_lock=sdk,catalog=seal(self.root,{}),source_roots=[str(self.base)])
        runtime=seal(self.root,dict(proof_native_compile_runtime=seal(self.root,dict(test_only=True))))
        build=seal(self.root,dict(runtime_lock=runtime))
        from types import SimpleNamespace
        with patch('task_generator.native_worker.verify_runtime',return_value=lock),patch('sys.executable',str(python)),patch('sys.prefix',str(native)),patch('importlib.util.find_spec',return_value=SimpleNamespace(origin=str(numpy/'__init__.py'))):
            self.assertEqual(runtime_external_refs(build,self.root),[file_ref(python),file_ref(numpy/'__init__.py')])


if __name__=='__main__':unittest.main()

class CatalogDependencyTests(unittest.TestCase):
    setUp=ExternalEvidenceTests.setUp
    def lock(self,value):
        return dict(catalog=seal(self.root,value),source_roots=[str(self.base/'sources')])

    def test_pinned_nested_catalog_dependencies_only(self):
        from task_generator.qualification import catalog_external_refs
        sources=self.base/'sources';sources.mkdir()
        data=sources/'model.xml';data.write_text('<model/>');ref=file_ref(data)
        nested=seal(sources,dict(source=ref));lock=self.lock(dict(assets=[nested]))
        refs=catalog_external_refs(lock,self.root)
        self.assertEqual({r['path'] for r in refs},{ref['path'],nested['path']})
        verify_tree(lock['catalog'],self.root,allowed_external_refs=refs)
        other=sources/'unlisted.xml';other.write_text('<model/>')
        with self.assertRaisesRegex(ValueError,'escapes'):verify_tree(file_ref(other),self.root,allowed_external_refs=refs)
        data.write_text('<changed/>')
        with self.assertRaisesRegex(ValueError,'hash'):catalog_external_refs(lock,self.root)

    def test_nested_ref_outside_locked_roots_is_not_authorized(self):
        from task_generator.qualification import catalog_external_refs
        sources=self.base/'sources';sources.mkdir()
        nested=seal(sources,dict(source=self.ref))
        with self.assertRaisesRegex(ValueError,'source roots'):catalog_external_refs(self.lock(dict(assets=[nested])),self.root)

    def test_symlink_escape_and_filesystem_root_are_rejected(self):
        from task_generator.qualification import catalog_external_refs
        sources=self.base/'sources';sources.mkdir();link=sources/'link.py';link.symlink_to(self.foreign)
        lock=self.lock(dict(asset=dict(path=str(link),sha256=self.ref['sha256'])))
        with self.assertRaisesRegex(ValueError,'source roots'):catalog_external_refs(lock,self.root)
        lock['source_roots']=['/']
        with self.assertRaisesRegex(ValueError,'source roots'):catalog_external_refs(lock,self.root)
