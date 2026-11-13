from concurrent.futures import ThreadPoolExecutor
import importlib.util
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from task_generator.native_registration import load_registration,materialize_registration


class NativeRegistrationConcurrencyTests(unittest.TestCase):
    def test_concurrent_original_loads_serialize_only_temporary_import_section(self):
        repo=Path(__file__).resolve().parents[2]
        # Keep shared original modules bound to durable repository source,
        # rather than a fixture closure that is removed after this test.
        for name in ('acv','acv.tg1','acv.task_family'):importlib.import_module(name)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);first=materialize_registration(repo,root/'first');second=materialize_registration(repo,root/'second')
            entered=threading.Event();second_entered=threading.Event();attempted=threading.Event();release=threading.Event()
            original_path=list(sys.path);self.addCleanup(lambda:sys.path.__setitem__(slice(None),original_path))
            real_spec=importlib.util.spec_from_file_location
            class Loader:
                def __init__(self,delegate,path):self.delegate=delegate;self.path=Path(path)
                def __getattr__(self,name):return getattr(self.delegate,name)
                def exec_module(self,module):
                    if 'first' in self.path.parts:entered.set();release.wait(timeout=3)
                    else:second_entered.set()
                    self.delegate.exec_module(module)
            def spec(name,path,*args,**kwargs):
                value=real_spec(name,path,*args,**kwargs);value.loader=Loader(value.loader,path);return value
            def load_second():attempted.set();return load_registration(second)
            with patch('importlib.util.spec_from_file_location',side_effect=spec),ThreadPoolExecutor(max_workers=2) as pool:
                a=pool.submit(load_registration,first)
                try:
                    self.assertTrue(entered.wait(timeout=2))
                    b=pool.submit(load_second);self.assertTrue(attempted.wait(timeout=2))
                    self.assertFalse(second_entered.wait(timeout=.1),'original loaders overlapped while sys.path was temporary')
                finally:release.set()
                self.assertTrue(callable(a.result(timeout=2).verify_reopen));self.assertTrue(callable(b.result(timeout=2).verify_reopen))
            self.assertTrue(second_entered.is_set());self.assertEqual(sys.path,original_path)
