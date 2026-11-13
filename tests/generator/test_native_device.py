"""Hardware allocation/provenance tests; these do not claim native qualification."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor


class NativeDeviceTests(unittest.TestCase):
    def test_two_real_children_receive_thread_local_devices_without_mutating_parent(self):
        from task_generator.native_device import execution_device_scope, execution_environment, current_execution_device
        from task_generator.native_process import run_serial
        barrier=threading.Barrier(2);before=dict(os.environ)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def collect(gpu):
                with execution_device_scope(dict(gpu=str(gpu),egl_device_id=str(gpu+10),resource='gpu'+str(gpu))):
                    barrier.wait(timeout=3);env=dict(os.environ,**execution_environment(dict(gpu='7',egl_device_id='7')))
                    run_serial([sys.executable,'-c','import json,os; print(json.dumps([os.environ["CUDA_VISIBLE_DEVICES"],os.environ["MUJOCO_EGL_DEVICE_ID"]]))'],cwd=tmp,env=env,folder=root/str(gpu),heartbeat=lambda:None,poll_seconds=.01)
                    return json.loads((root/str(gpu)/'stdout.log').read_text()),current_execution_device()
            with ThreadPoolExecutor(max_workers=2) as pool:rows=list(pool.map(collect,[0,4]))
        self.assertEqual([row[0] for row in rows],[['0','10'],['4','14']])
        self.assertEqual([row[1]['gpu'] for row in rows],['0','4'])
        self.assertIsNone(current_execution_device());self.assertEqual(dict(os.environ),before)

    def test_execution_device_is_nonsemantic_but_actual_record_cannot_be_relabelled(self):
        from task_generator.native_device import semantic_native_request, validate_execution_device_record
        lock=dict(gpu='7',egl_device_id='7');old=dict(operation='seed',runtime_lock='original')
        moved=dict(old,execution_device=dict(gpu='0',egl_device_id='0',resource='gpu0'))
        self.assertEqual(semantic_native_request(old),semantic_native_request(moved))
        self.assertTrue(validate_execution_device_record(old,{},lock))
        self.assertTrue(validate_execution_device_record(moved,dict(execution_device=moved['execution_device']),lock))
        with self.assertRaisesRegex(ValueError,'device'):
            validate_execution_device_record(moved,dict(execution_device=dict(gpu='4',egl_device_id='4',resource='gpu4')),lock)
        with self.assertRaisesRegex(ValueError,'device'):validate_execution_device_record(moved,{},lock)

    def test_child_device_must_match_actual_environment_before_simulator_imports(self):
        from task_generator.native_device import validate_child_device
        from unittest.mock import patch
        request=dict(execution_device=dict(gpu='4',egl_device_id='2',resource='gpu4'));lock=dict(gpu='7',egl_device_id='7')
        with patch.dict(os.environ,{'CUDA_VISIBLE_DEVICES':'4','MUJOCO_EGL_DEVICE_ID':'2'}):
            self.assertEqual(validate_child_device(request,lock)['gpu'],'4')
        with patch.dict(os.environ,{'CUDA_VISIBLE_DEVICES':'7','MUJOCO_EGL_DEVICE_ID':'7'}):
            with self.assertRaisesRegex(ValueError,'environment'):validate_child_device(request,lock)

class GPUMemoryAdmissionTests(unittest.TestCase):
    def test_memory_gate_uses_measured_free_memory_and_explicit_scene_reservations(self):
        from task_generator.native_device import GPUMemoryAdmission
        from types import SimpleNamespace
        calls=[]
        def query(command,**kwargs):
            calls.append(command);return SimpleNamespace(stdout='0, 8000\n4, 31000\n')
        gate=GPUMemoryAdmission({'gpu0':dict(gpu='0'),'gpu4':dict(gpu='4')},reserve_mib=2000,per_scene_mib=3000,run=query)
        self.assertTrue(gate('gpu0',0));gate.reserve('gpu0','first')
        self.assertTrue(gate('gpu0',1));gate.reserve('gpu0','second');self.assertFalse(gate('gpu0',2))
        self.assertTrue(gate('gpu4',3));self.assertEqual(len(calls),1)
        self.assertIn('--query-gpu=index,memory.free',calls[0])

    def test_duplicate_physical_gpu_resources_are_rejected(self):
        from task_generator.native_device import runtime_execution_devices
        with self.assertRaisesRegex(ValueError,'duplicate'):
            runtime_execution_devices(dict(resources={'a':dict(gpu='0',slots=4),'b':dict(gpu='0',slots=4)}))

    def test_fresh_memory_sample_does_not_charge_existing_scene_usage_twice(self):
        from task_generator.native_device import GPUMemoryAdmission
        from types import SimpleNamespace
        now=[0.];free=[8000]
        gate=GPUMemoryAdmission({'gpu0':dict(gpu='0')},reserve_mib=2000,per_scene_mib=3000,clock=lambda:now[0],run=lambda *a,**k:SimpleNamespace(stdout=f'0, {free[0]}\n'))
        self.assertTrue(gate('gpu0',0));gate.reserve('gpu0','old')
        self.assertTrue(gate('gpu0',1));gate.reserve('gpu0','new')
        self.assertFalse(gate('gpu0',2))
        now[0]=1.;free[0]=5000
        self.assertTrue(gate('gpu0',2),'actual free memory already includes older scenes')
        gate.reserve('gpu0','fresh');gate.release('gpu0','old')
        self.assertFalse(gate('gpu0',2),'releasing an old scene must not erase a newer reservation')
        gate.release('gpu0','fresh');self.assertTrue(gate('gpu0',1))

class MatrixResourcePolicyTests(unittest.TestCase):
    def test_independent_matrix_never_exceeds_thirty_two_scene_slots(self):
        from task_generator.native_device import matrix_parallel_slots
        capacities={str(i):8 for i in range(8)}
        self.assertEqual(matrix_parallel_slots(capacities,None),32)
        self.assertEqual(matrix_parallel_slots({'one':3},None),3)
        with self.assertRaisesRegex(ValueError,'capacity'):matrix_parallel_slots(capacities,33)
