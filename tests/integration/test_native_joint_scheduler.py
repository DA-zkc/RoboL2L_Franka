"""Actual three-group joint admission, native physics and completion refill.

This is a short scheduling/physics fixture, never a full task qualification.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest


def open_scene(payload):
    import mujoco
    from types import SimpleNamespace
    model=mujoco.MjModel.from_xml_string('<mujoco><option timestep=".002"/><worldbody><light pos="0 -1 2" dir="0 1 -2"/><camera name="view" pos="0 -.5 .25" xyaxes="1 0 0 0 .287347886 .957826285"/><geom type="plane" size="1 1 .1" rgba=".3 .3 .3 1"/><body pos="0 0 .1"><freejoint/><geom type="box" size=".02 .02 .02" mass=".1" rgba=".8 .1 .1 1"/></body></worldbody></mujoco>')
    data=mujoco.MjData(model);mujoco.mj_forward(model,data)
    renderer=mujoco.Renderer(model,height=16,width=16)
    try:
        renderer.update_scene(data,camera='view');image=renderer.render()
        assert image.shape==(16,16,3) and image.max()>image.min()
    except BaseException:renderer.close();raise
    return SimpleNamespace(model=model,data=data,close=renderer.close,rendered_shape=list(image.shape))


def native_steps(context,job,heartbeat):
    import mujoco
    from task_generator.kinematics import clone_native_data
    from task_generator.physics import measure_native
    state=clone_native_data(context.model,context.data)
    for _ in range(20):heartbeat();mujoco.mj_step(context.model,state)
    measured=measure_native(context.model,state,[1])
    time.sleep(.08)
    return dict(pid=os.getpid(),gpu=os.environ['MUJOCO_EGL_DEVICE_ID'],samples_checked=20,
                finite=bool(measured['finite']),qpos=state.qpos.tolist(),physics=measured,rendered_shape=context.rendered_shape)


def child_main(folder,code_root):
    for name in list(sys.modules):
        if any(name==prefix or name.startswith(prefix+'.') for prefix in ('task_generator','task_proposer','runtime_plugins')):del sys.modules[name]
    sys.path.insert(0,code_root)
    from task_generator.native_parallel import NativePool
    from task_generator.scene_budget import current_scene_group,current_budget_spec
    from task_proposer.artifacts import file_ref
    context=open_scene({});folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();gpu=os.environ['MUJOCO_EGL_DEVICE_ID'];before=context.data.qpos.tolist()
    (folder/'parent-ready.json').write_text(json.dumps(dict(pid=os.getpid(),gpu=gpu,started=started,opened_actual_mujoco=True)))
    module='tests.integration.test_native_joint_scheduler'
    try:
        with NativePool(initializer=module+':open_scene',payload={},heartbeat=lambda:None,
                        folder=folder/'workers',source_refs={module:file_ref(__file__)}) as pool:
            actual=pool.evaluate([dict(index=i) for i in range(8)],handler=module+':native_steps',serial=lambda job:(_ for _ in ()).throw(AssertionError('reserved group unexpectedly ran serial')))
            pids=[row['process'].pid for row in pool.children]
            assert len(pids)==4 and len(set(pids))==4
            assert all(row['gpu']==gpu and row['finite'] and row['samples_checked']==20 for row in actual['results'])
            reference=native_steps(context,{},lambda:None)
            for row in actual['results']:
                assert row['physics']==reference['physics'] and row['qpos']==reference['qpos']
            assert context.data.qpos.tolist()==before
            receipt=dict(parent_pid=os.getpid(),worker_pids=pids,gpu=gpu,reserved_scenes=current_scene_group().resources['scenes'],
                         native_samples=160,all_native_results_equal=True,source_state_unchanged=True,
                         started=started,ended=time.monotonic(),budget=current_budget_spec(),diagnostic_only=True,qualified=False)
            (folder/'result.json').write_text(json.dumps(receipt))
    finally:context.close()


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeJointSchedulerTests(unittest.TestCase):
    def test_two_real_groups_four_workers_each_and_queued_third_refills(self):
        from task_generator.acceptance import run_job_graph
        from task_generator.native_device import execution_environment
        from task_generator.native_process import run_serial
        from task_generator.scene_budget import budget_from_spec
        import task_generator
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);spec=dict(directory=str(root/'budget'),policy=dict(max_scenes=10,max_cpu_tokens=10,max_memory_mib=20000,
                gpu_limits={'0':5,'4':5},reserved_scenes=0,reserved_cpu_tokens=0,reserved_memory_mib=0),scene_memory_mib=100,worker_count=4,reserve_worker_groups=True)
            budget=budget_from_spec(spec);stop=threading.Event();samples=[]
            def sample():
                while not stop.is_set():
                    pids=set()
                    for path in [*root.glob('group-*/parent-ready.json'),*root.glob('group-*/workers/worker-*/ready.json')]:
                        try:row=json.loads(path.read_text())
                        except (FileNotFoundError,json.JSONDecodeError):continue
                        pid=row['pid']
                        try:
                            # Only exact PID records emitted by these owned jobs.
                            stat=(Path('/proc')/str(pid)/'stat').read_text()
                            if not stat.split(') ',1)[1].startswith('Z'):pids.add(pid)
                        except FileNotFoundError:pass
                    samples.append(dict(time=time.monotonic(),usage=budget.usage(),live_owned_scene_pids=sorted(pids)))
                    stop.wait(.01)
            def execute(job):
                folder=root/('group-'+job['case_id']);env=dict(os.environ,**execution_environment({'gpu':'7','egl_device_id':'7'}))
                run_serial([sys.executable,str(Path(__file__).resolve()),'--joint-child',str(folder),str(Path(task_generator.__file__).resolve().parent.parent)],
                    cwd=str(root),env=env,folder=root/('process-'+job['case_id']),heartbeat=lambda:None,poll_seconds=.01)
                return dict(status='pass',native=json.loads((folder/'result.json').read_text()))
            monitor=threading.Thread(target=sample);monitor.start()
            try:
                jobs=[dict(case_id=str(i),stage='collect',collection_stage='seed',dependencies=[],resource='gpu0') for i in range(3)]
                results=run_job_graph(jobs,execute,slots=32,resources={'gpu0':5,'gpu4':5},execution_devices={'gpu0':{'gpu':'0'},'gpu4':{'gpu':'4'}},scene_budget=spec)
            finally:stop.set();monitor.join(timeout=3)
            destination=os.environ.get('TG_JOINT_NATIVE_TEST_OUTPUT')
            if destination:
                import shutil
                shutil.copytree(root,Path(destination).with_suffix('.artifacts'))
            self.assertTrue(all(row['status']=='pass' for row in results),results)
            rows=[row['native'] for row in results]
            self.assertEqual({row['gpu'] for row in rows[:2]},{'0','4'})
            self.assertTrue(all(row['reserved_scenes']==5 and len(row['worker_pids'])==4 for row in rows))
            self.assertGreaterEqual(rows[2]['started'],min(row['ended'] for row in rows[:2]))
            self.assertEqual(max(row['usage']['scenes'] for row in samples),10)
            self.assertGreaterEqual(max(len(row['live_owned_scene_pids']) for row in samples),10)
            self.assertTrue(all(row['usage']['scenes']<=10 and all(v<=5 for v in row['usage']['gpus'].values()) for row in samples))
            self.assertEqual(budget.usage()['scenes'],0)
            receipt=dict(groups=rows,samples=samples,global_production_cap=32,fixture_cap=10,queued_group_refilled=True,diagnostic_only=True,qualified=False)
            if destination:Path(destination).write_text(json.dumps(receipt))


if __name__=='__main__' and len(sys.argv)>1 and sys.argv[1]=='--joint-child':child_main(sys.argv[2],sys.argv[3])
