"""Host-operated commands. The learning Actor submits files; the host forwards them."""
import argparse
import ast
import copy
import inspect
import json
import multiprocessing
import os
from pathlib import Path
import signal
import socket
import sys
import time
from .storage import Journal, digest, encoded, immutable, read, write
from . import __version__, RECORD_PROTOCOL

PACKAGE = Path(__file__).resolve().parent


def environment(config):
    cap_root = Path(config["cap_root"]).resolve()
    sys.path.insert(0, str(cap_root / "src"))
    os.environ.update({"LIBERO_CONFIG_PATH": str(cap_root / ".libero"), "MUJOCO_GL": "egl",
                       "PYOPENGL_PLATFORM": "egl", "EGL_PLATFORM": "device",
                       "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD": "1", "PYTHONDONTWRITEBYTECODE": "1",
                       "CUDA_VISIBLE_DEVICES": str(config.get("gpu", 0)),
                       "MUJOCO_EGL_DEVICE_ID": str(config.get("gpu", 0)),
                       "NO_PROXY": "localhost,127.0.0.1,::1", "no_proxy": "localhost,127.0.0.1,::1"})


def check_config(config):
    if config["model"] != {"id": "gpt-6-astra", "reasoning_effort": "high"}:
        raise ValueError("this protocol requires gpt-6-astra/high")
    t, b = config["task"], config["budget"]
    if t["benchmark"] not in ("libero-pro", "robosuite") or t["init_mode"] not in ("seeded", "saved"):
        raise ValueError("invalid simulation task")
    if not t["dev_seeds"] or len(set(t["dev_seeds"])) != len(t["dev_seeds"]):
        raise ValueError("development seeds must be nonempty and unique")
    for name in ("max_episodes", "max_control_ticks", "max_ticks_per_episode", "max_probe_episodes", "max_probe_ticks",
                 "reserve_episodes", "reserve_ticks", "max_responses", "max_input_tokens", "max_output_tokens", "max_wall_seconds"):
        if type(b[name]) is not int or b[name] < 0:
            raise ValueError("budgets must be nonnegative integers: " + name)
    if b["reserve_episodes"] < len(t["dev_seeds"]) or b["reserve_ticks"] < len(t["dev_seeds"]) * b["max_ticks_per_episode"]:
        raise ValueError("reserve does not cover final development validation")
    if b["max_episodes"] <= b["reserve_episodes"] or b["max_control_ticks"] <= b["reserve_ticks"]:
        raise ValueError("no budget left for learning")
    if set(t.get("eval_seeds", [])) & set(t["dev_seeds"]):
        raise ValueError("independent evaluation seeds overlap development")


def api_reference():
    from cap_harness.api import CapApi
    from cap_harness.registry import SHARED_PUBLIC_TOOL_NAMES
    from cap_harness import contracts
    lines = ["# Public CaP API", "", "Generated from the installed ASPIRE implementation. No trained skills or task policies are included.",
             "Only `import math` is allowed in CaP. Constructors and tools below are injected. Use a top-level `result`.",
             "Use `def main(): ...; result = main()` for branches and early returns. Every execution gets fresh Python locals.",
             "All poses and points carry coordinate frames; do not mix camera, world and robot-base coordinates.", ""]
    for name in sorted(SHARED_PUBLIC_TOOL_NAMES):
        fn = getattr(CapApi, name)
        lines += [f"## {name}{inspect.signature(fn)}", "", inspect.getdoc(fn) or "", ""]
    lines += ["# Public data contracts", "", "Only Pose, MotionStrategy, RobotAction, ArmCommand, Trajectory, SynchronizedTrajectory are injected constructors."]
    allowed = ("Pose", "MotionStrategy", "RobotAction", "ArmCommand", "Trajectory", "SynchronizedTrajectory", "RobotState", "TaskContext",
               "Observation", "CameraObservation", "Segmentation", "SegmentationSet", "PointCloud", "LocalizationResult", "PlanResult",
               "ExecutionResult", "StepResult", "Grasp", "GraspSet", "GeometryEstimate", "IKResult")
    for name in allowed:
        cls = getattr(contracts, name, None)
        if cls:
            # Contract definitions contain methods/properties needed to use returned arrays correctly.
            lines += [f"## {name}", "", "```python", inspect.getsource(cls), "```", ""]
    lines += ["# Simulation metadata extensions", "",
              "For LIBERO, `libero.get_controller_metadata()` returns action bounds, joint-command semantics, control frequency, camera names and gripper conventions. `libero.get_task_metadata()` returns the assigned task identity and initialization metadata.",
              "For Robosuite the equivalent namespace is `robosuite`. These calls do not reveal object ground truth, physical parameters or task-success internals.", "",
              "# Information protocol", "",
              "RGB-D, camera calibration/extrinsics, robot joint/gripper state and end-effector pose are public simulated sensor/kinematic measurements. Calibration and kinematics are idealized simulator-derived quantities, not learned here. Object estimates come from images/depth and perception providers, not simulator object poses.",
              "The Runner may return one Boolean development task-success result after an attempt. This is evaluator feedback, not a sensor or a callable in-program success oracle. Rewards, native object state, hidden goal predicates and historical task solutions are excluded."]
    return "\n".join(lines)


def prepare(config_path, root):
    config = read(config_path)
    check_config(config)
    environment(config)
    if root.exists():
        raise ValueError("prepare requires a new run directory")
    root.mkdir(parents=True)
    workspace = root / "workspace"
    for name in ("input", "code", "analysis", "requests", "receipts", "evidence"):
        (workspace / name).mkdir(parents=True)
    for path in (PACKAGE / "prompts").glob("*.md"):
        (workspace / "input" / path.name).write_bytes(path.read_bytes())
    (workspace / "input" / "api.md").write_text(api_reference())
    assignment = {"task": config["task"], "model": config["model"], "budget": config["budget"],
                  "workspace": str(workspace), "prior_task_experience": [], "meta_guidance": None}
    if config.get("meta_guidance_file"):
        text = Path(config["meta_guidance_file"]).read_text()
        (workspace / "input/meta_guidance.md").write_text(text)
        assignment["meta_guidance"] = "input/meta_guidance.md"
    write(workspace / "input/assignment.json", assignment)
    hashes = {str(p.relative_to(workspace)): digest(p.read_bytes()) for p in (workspace / "input").iterdir()}
    sources = list(PACKAGE.rglob("*.py"))
    cap = Path(config["cap_root"]) / "src/cap_harness"
    sources += list(cap.glob("*.py")) + list((cap / "libero").glob("*.py")) + list((cap / "robosuite").glob("*.py"))
    sources += list((cap / "providers").rglob("*.py"))
    source_hashes = {str(p.resolve()): digest(p.read_bytes()) for p in sources}
    snapshots = {}
    for p in sources:
        relative = (Path("actor") / p.relative_to(PACKAGE) if p.is_relative_to(PACKAGE)
                    else Path("cap_harness") / p.relative_to(cap))
        target = root / "runtime_snapshot" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(p.read_bytes())
        snapshots[str(target.relative_to(root))] = source_hashes[str(p.resolve())]
    write(root / "config.json", config)
    write(root / "manifest.json", {"schema_version": RECORD_PROTOCOL, "actor_version": __version__,
          "snapshots": snapshots, "config_sha256": digest(encoded(config)), "inputs": hashes,
          "source_hashes": source_hashes, "created_at": time.time(), "model_transport": "Codex Desktop native spawn_agent",
          "isolation": "Runner/worker process boundaries; host-agent workspace access is an audited convention, not whole-host OS isolation"})
    write(root / "state.json", {"status": "learning", "scene_epoch": 0, "pending_feedback": None, "learning_revision": 0,
                                "learning": {"plan": "", "knowledge": [], "next": ""}})
    from .budget import Budget
    Budget(root / "budget.json", config["budget"])
    Journal(root / "events.jsonl").add("prepared", manifest_sha256=digest((root / "manifest.json").read_bytes()))
    return {"root": str(root), "workspace": str(workspace), "dispatch": str(workspace / "input/dispatch.md")}


def engine(pipe, root, unused_parent):
    os.setsid()
    unused_parent.close()
    from .runner import Runner
    from .budget import BudgetStop
    runner = Runner(root)
    pipe.send({"ready": True})
    while True:
        try:
            request = pipe.recv()
        except EOFError:
            break
        try:
            if request.get("op") in ("run", "observe", "reset", "validate"):
                from .host import refresh
                actual = refresh(root)
                runner.budget.state["model"] = actual["usage"]
                runner.budget.save()
            pipe.send({"ok": True, "result": runner.handle(request)})
        except BudgetStop as exc:
            pipe.send({"ok": False, "type": "BudgetStop", "error": str(exc), "status": runner.status()})
        except Exception as exc:
            pipe.send({"ok": False, "type": type(exc).__name__, "error": str(exc)})
    if runner.backend is not None:
        runner.backend.close()


def stop_engine(process):
    if not process.is_alive():
        process.join()
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:  # Startup may not have reached setsid yet.
        process.terminate()
    process.join(5)
    if process.is_alive():
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            process.kill()
        process.join()


def serve(root):
    import fcntl
    config = read(root / "config.json")
    environment(config)
    lock = (root / ".runner.lock").open("w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    sockpath = root / "runner.sock"
    sockpath.unlink(missing_ok=True)
    parent, child = multiprocessing.Pipe()
    process = multiprocessing.Process(target=engine, args=(child, root, parent))
    process.start()
    child.close()
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(sockpath)); server.listen(4)
    os.chmod(sockpath, 0o600)
    def stop(signum, frame):
        # Python's default SIGTERM exit skips finally, orphaning the engine and
        # its inherited run lock. Keep shutdown inside this cleanup boundary.
        raise SystemExit(128 + signum)
    previous_sigterm = signal.getsignal(signal.SIGTERM)
    try:
        signal.signal(signal.SIGTERM, stop)
        if not parent.poll(30) or parent.recv() != {"ready": True}:
            raise RuntimeError("runner did not complete startup")
        print(json.dumps({"ready": True, "pid": os.getpid(), "worker_pid": process.pid, "socket": str(sockpath)}), flush=True)
        while True:
            conn, _ = server.accept()
            with conn:
                conn.settimeout(10)
                stream = conn.makefile("rwb")
                raw = stream.readline(2 * 1024 * 1024)
                request = json.loads(raw)
                if request.get("op") == "shutdown":
                    stream.write(b'{"ok":true,"stopped":true}\n'); stream.flush()
                    break
                if not process.is_alive():
                    result = {"ok": False, "error": "runner process unavailable; restart serve to recover", "type": "EnvironmentBlocked"}
                else:
                    parent.send(request)
                    timeout = (config["attempt_timeout_seconds"] + config["reset_timeout_seconds"] + 60)
                    if request.get("op") == "validate":
                        timeout *= len(config["task"]["dev_seeds"])
                    if parent.poll(timeout):
                        try:
                            result = parent.recv()
                        except EOFError:
                            result = {"ok": False, "error": "runner exited; recover without replay"}
                    else:
                        stop_engine(process)
                        result = {"ok": False, "type": "EnvironmentBlocked", "error": "watchdog stopped runner; restart serve for accounting recovery"}
                stream.write(encoded(result) + b"\n"); stream.flush()
                stream.close()
    finally:
        signal.signal(signal.SIGTERM, previous_sigterm)
        stop_engine(process)
        parent.close()
        server.close(); sockpath.unlink(missing_ok=True); lock.close()


def call(root, request):
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(2000)
    try:
        sock.connect(str(root / "runner.sock"))
        with sock.makefile("rwb") as f:
            f.write(encoded(request) + b"\n"); f.flush()
            return json.loads(f.readline())
    finally:
        sock.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare"); p.add_argument("--config", type=Path, required=True); p.add_argument("--root", type=Path, required=True)
    for name in ("serve", "status", "validate", "shutdown", "check", "usage"):
        p = sub.add_parser(name); p.add_argument("--root", type=Path, required=True)
    p = sub.add_parser("call"); p.add_argument("--root", type=Path, required=True); p.add_argument("--file", type=Path, required=True)
    p = sub.add_parser("bind"); p.add_argument("--root", type=Path, required=True); p.add_argument("--agent", required=True); p.add_argument("--native-call-id", required=True)
    p = sub.add_parser("analyze"); p.add_argument("--workspace", type=Path, required=True); p.add_argument("--script", required=True)
    p = sub.add_parser("doctor"); p.add_argument("--config", type=Path, required=True); p.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            result = prepare(args.config, args.root.resolve())
        elif args.command == "serve":
            serve(args.root.resolve()); return
        elif args.command == "call":
            result = call(args.root.resolve(), read(args.file))
        elif args.command in ("status", "validate", "shutdown"):
            result = call(args.root.resolve(), {"op": args.command})
        elif args.command == "bind":
            from .host import find_session, inspect_session
            session = find_session(args.agent)
            actual = inspect_session(session, args.agent)
            receipt = {"session_file": str(session), "agent_path": args.agent, "native_call_id": args.native_call_id,
                       "actual": actual, "fresh_context": True}
            immutable(args.root / "host.json", receipt); result = receipt
        elif args.command == "usage":
            from .host import refresh
            result = refresh(args.root)
        elif args.command == "analyze":
            from .sandbox import analyze
            result = analyze(args.workspace.resolve(), args.script)
        elif args.command == "doctor":
            config = read(args.config); environment(config)
            from .doctor import doctor
            result = doctor(config); write(args.output, result)
        else:
            from .runner import Runner
            environment(read(args.root / "config.json"))
            # Do not open a second ledger writer while the server is live.
            manifest = read(args.root / "manifest.json")
            Journal(args.root / "events.jsonl")
            failures = []
            for directory in (args.root / "workspace/evidence").glob("*"):
                m = directory / "manifest.json"
                if m.exists():
                    for name, sha in read(m)["files"].items():
                        if digest((directory / name).read_bytes()) != sha: failures.append(str(directory / name))
            result = {"integrity_ok": not failures, "failures": failures,
                      "status": read(args.root / "state.json")["status"], "note": "Record integrity is not task success."}
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    except (Exception, KeyboardInterrupt) as exc:
        print(json.dumps({"ok": False, "type": type(exc).__name__, "error": str(exc)}))
        raise SystemExit(1)
