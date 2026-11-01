"""Thin simulation adapter. ASPIRE owns control; this module owns the boundary."""
import dataclasses
import json
from pathlib import Path
import selectors
import signal
import subprocess
import time
from .budget import BudgetStop
from .sandbox import command
from .wire import encode, decode


class RecorderRouter:
    current = None

    def __getattr__(self, key):
        if self.current is None:
            raise RuntimeError("no active recorder")
        return getattr(self.current, key)


class MeteredEnv:
    def __init__(self, env, budget, backend):
        self._wrapped_env, self.budget, self.backend = env, budget, backend

    def __getattr__(self, key):
        return getattr(self._wrapped_env, key)

    def step(self, *args, **kwargs):
        self.budget.before_tick(settling=self.backend.resetting)
        value = self._wrapped_env.step(*args, **kwargs)
        self.budget.after_tick()  # Even a later normalization error has consumed this tick.
        return value


class Aspire:
    def __init__(self, config, budget):
        from cap_harness.libero.registry import LiberoSuiteRegistry
        from cap_harness.libero.adapter import LiberoAdapter, _load_offscreen_render_env
        self.config, self.budget = config, budget
        self.router = RecorderRouter()
        self.resetting = False
        self.api = None
        task = config["task"]
        kwargs = dict(run_observer=self.router, horizon=config["budget"]["max_ticks_per_episode"],
                      camera_width=640, camera_height=480)
        if task["benchmark"] == "libero-pro":
            self.registry = LiberoSuiteRegistry()
            self.metadata = self.registry.resolve(task["suite"], task["task_id"])
            self.adapter = LiberoAdapter(registry=self.registry, init_mode=task["init_mode"],
                env_factory=lambda **kw: MeteredEnv(_load_offscreen_render_env()(**kw), budget, self), **kwargs)
        elif task["benchmark"] == "robosuite":
            from cap_harness.robosuite.registry import RobosuiteTaskRegistry
            from cap_harness.robosuite.adapter import RobosuiteAdapter
            if task["init_mode"] != "saved":
                raise ValueError("Robosuite requires saved init mode")
            self.registry = RobosuiteTaskRegistry()
            self.metadata = self.registry.resolve(task["suite"], task["task_id"])
            if self.metadata.task_name not in {"cube_lifting", "cube_stack", "cube_restack", "nut_assembly", "spill_wipe"}:
                raise ValueError("task is outside the audited single-arm reset boundary")
            backend = self
            class MeteredRobosuite(RobosuiteAdapter):
                def _make_environment(inner, metadata):
                    return MeteredEnv(super()._make_environment(metadata), budget, backend)
            self.adapter = MeteredRobosuite(registry=self.registry, **kwargs)
        else:
            raise ValueError("only audited simulation benchmarks are supported")
        expected = task.get("expected_name")
        if expected and self.metadata.task_name != expected:
            raise ValueError(f"task identity mismatch: {self.metadata.task_name}")

    def start_recording(self, directory, seed):
        from cap_harness.artifacts import RunRecorder
        m, c = self.metadata, self.config
        self.recorder = RunRecorder(output_root=Path(directory), benchmark=c["task"]["benchmark"],
            suite=m.suite_name, task_id=m.task_id, task_name=m.task_name, seed=seed,
            max_steps=c["budget"]["max_ticks_per_episode"], camera_width=640, camera_height=480,
            init_mode=c["task"]["init_mode"], flat_layout=True, capture_videos=True, video_frame_stride=4)
        self.router.current = self.recorder
        if self.api is not None:
            self.recorder.last_observation = self.adapter.get_observation()

    def reset(self, seed):
        self.resetting = True
        def expired(signum, frame):
            raise TimeoutError("environment reset wall-time limit")
        previous = signal.signal(signal.SIGALRM, expired)
        signal.setitimer(signal.ITIMER_REAL, self.config["reset_timeout_seconds"])
        try:
            obs = self.adapter.reset(self.metadata, seed)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
            self.resetting = False
        self.budget.reset_done()
        self._api()
        return obs

    def _api(self):
        from cap_harness.api import CapApi
        from cap_harness.artifacts import TracedProvider
        from cap_harness.providers.sam3.client import Sam3Provider
        from cap_harness.providers.graspnet.client import ContactGraspNetProvider
        from cap_harness.providers.pyroki.client import PyRokiProvider
        from cap_harness.providers.curobo.client import CuRoboProvider
        budget = self.budget
        class MeteredApi(CapApi):
            def get_task_context(inner):
                ctx = inner._adapter.get_task_context()
                ep = budget.state["episode"]
                return dataclasses.replace(ctx, metadata={**ctx.metadata,
                    "runner_episode_id": ep["id"],
                    "episode_max_steps": budget.limits["max_ticks_per_episode"],
                    "episode_steps_used": ep["ticks"],
                    "episode_steps_remaining": budget.limits["max_ticks_per_episode"] - ep["ticks"]})
        sam = TracedProvider(Sam3Provider(), self.router, "sam3")
        grasp = TracedProvider(ContactGraspNetProvider(), self.router, "contact_graspnet")
        ik = TracedProvider(PyRokiProvider(), self.router, "pyroki")
        planner = TracedProvider(CuRoboProvider(), self.router, "curobo")
        self.api = MeteredApi(self.adapter, segmentation_provider=sam,
            grasp_providers={"contact-graspnet": grasp}, ik_providers={"pyroki": ik, "curobo": planner},
            trajectory_planning_providers={"curobo": planner},
            integrated_pose_planning_providers={"curobo-integrated": planner}, recorder=self.router)

    def observe(self):
        if self.api is None:
            raise RuntimeError("no live environment")
        obs = self.api.get_observation()
        self.recorder.last_observation = obs
        return obs

    def execute(self, program, evidence, scratch):
        from cap_harness.registry import ToolRegistry, LIBERO_PUBLIC_TOOL_NAMES, ROBOSUITE_PUBLIC_TOOL_NAMES
        from cap_harness.runtime import ProgramExecutor
        extensions = LIBERO_PUBLIC_TOOL_NAMES if self.config["task"]["benchmark"] == "libero-pro" else ROBOSUITE_PUBLIC_TOOL_NAMES
        registry = self.api.register_tools(ToolRegistry(public_extension_allowlist=extensions))
        tools = registry.public_tools()
        tracing = ProgramExecutor(registry, recorder=self.recorder)
        self.recorder.save_program(Path(program))
        scratch = Path(scratch)
        scratch.mkdir(parents=True, exist_ok=True)
        (scratch / "program.py").write_bytes(Path(program).read_bytes())
        error_file = scratch / "worker.stderr"
        started = time.monotonic()
        calls = []
        with error_file.open("w") as err:
            worker = subprocess.Popen(command(scratch, ["-u", "-m", "actor.worker"], cap_root=self.config["cap_root"]),
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, bufsize=1)
            selector = selectors.DefaultSelector()
            selector.register(worker.stdout, selectors.EVENT_READ)
            try:
                worker.stdin.write(json.dumps({"tools": list(tools), "program": "/workspace/program.py"}) + "\n")
                worker.stdin.flush()
                while True:
                    self.budget.check_time()
                    if time.monotonic() - started > self.config["attempt_timeout_seconds"]:
                        raise TimeoutError("CaP attempt wall-time limit")
                    if not selector.select(0.25):
                        if worker.poll() is not None:
                            raise RuntimeError("CaP worker exited: " + error_file.read_text()[-2000:])
                        continue
                    line = worker.stdout.readline()
                    if not line:
                        raise RuntimeError("CaP worker closed its protocol: " + error_file.read_text()[-2000:])
                    msg = json.loads(line)
                    if msg.get("done"):
                        return {"program_ok": msg["ok"], "result": decode(msg["result"]),
                                "stdout": msg["stdout"], "stdout_truncated": msg["stdout_truncated"],
                                "error": decode(msg["error"]), "calls": calls}
                    name = msg["tool"]
                    if name not in tools:
                        raise ValueError("unregistered tool")
                    args, kwargs = decode(msg["args"]), decode(msg["kwargs"])
                    before = evidence.save("tool-input", {"tool": name, "args": args, "kwargs": kwargs})
                    try:
                        value = tracing._wrapped_tool(name, tools[name])(*args, **kwargs)
                        after = evidence.save("tool-output", {"tool": name, "value": value})
                        calls.append({"tool": name, "input": before, "output": after,
                                      "ok": bool(getattr(value, "ok", True)),
                                      "error_code": getattr(getattr(value, "error", None), "code", None)})
                        response = {"value": encode(value)}
                    except Exception as exc:
                        after = evidence.save("tool-error", {"tool": name, "type": type(exc).__name__, "message": str(exc)})
                        calls.append({"tool": name, "input": before, "output": after, "ok": False})
                        response = {"error": f"{type(exc).__name__}: {exc}"}
                    worker.stdin.write(json.dumps(response) + "\n")
                    worker.stdin.flush()
            finally:
                selector.close()
                if worker.poll() is None:
                    worker.terminate()
                    try:
                        worker.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        worker.kill()
                        worker.wait()
                worker.stdin.close()
                worker.stdout.close()

    def success(self):
        return bool(self.adapter.check_success())

    def finalize(self, result, status):
        reason = "task_succeeded" if result.get("task_success") else (
            "program_completed" if result.get("program_ok") else "program_error")
        self.recorder.finalize(program_ok=result.get("program_ok", False), task_success=result.get("task_success"),
            termination_reason=reason, program_result=result.get("result"), error=result.get("error"))

    def close(self):
        self.adapter.close()
