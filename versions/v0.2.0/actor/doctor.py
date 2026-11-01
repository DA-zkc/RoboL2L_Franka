"""Bounded real provider computation; no robot motion or task answers."""
import base64
import io
import json
from pathlib import Path
import subprocess
import time
import urllib.request
import numpy as np


def doctor(config):
    from PIL import Image, ImageDraw
    from cap_harness.providers.wire import encode_numpy, decode_numpy
    start = time.time()
    results = {}
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.used", "--format=csv,noheader"],
                         capture_output=True, text=True, timeout=10)
    results["gpu"] = {"ok": gpu.returncode == 0, "detail": gpu.stdout.strip() or gpu.stderr.strip()}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for name, port in (("sam3", 8114), ("graspnet", 8115), ("pyroki", 8116), ("curobo", 8118)):
        at = time.time()
        try:
            with opener.open(f"http://127.0.0.1:{port}/healthz", timeout=5) as f:
                health = json.load(f)
            if name == "sam3":
                im = Image.new("RGB", (128, 128), "white")
                ImageDraw.Draw(im).rectangle((32, 32, 96, 96), fill="red")
                stream = io.BytesIO(); im.save(stream, format="PNG")
                endpoint, payload = "/segment", {"image_base64": base64.b64encode(stream.getvalue()).decode(), "text_prompt": "red square"}
            elif name == "pyroki":
                endpoint, payload = "/ik", {"target_pose_wxyz_xyz": [0, 1, 0, 0, 0.5, 0, 0.4],
                                           "prev_cfg": [0, -0.7, 0, -2.2, 0, 1.5, 0.8, 0.04]}
            elif name == "graspnet":
                rng = np.random.default_rng(0); a = rng.normal(size=(2048, 3))
                a = (a / np.linalg.norm(a, axis=1, keepdims=True) * .04 + [0, 0, .5]).astype(np.float32)
                endpoint, payload = "/plan_point_clouds", {"pc_full_base64": encode_numpy(a), "pc_segment_base64": encode_numpy(a),
                    "local_regions": False, "filter_grasps": False, "forward_passes": 1, "max_retries": 0}
            else:
                from cap_harness.contracts import DEFAULT_JOINT_NAMES
                # Synthetic Panda joint-space request, not a scene-derived task policy.
                q = [0, -0.7, 0, -2.2, 0, 1.5, 0.8]
                target = list(q); target[0] += .02
                endpoint, payload = "/plan", {"base_frame": "robot_base", "model": "panda", "arm": "primary",
                    "joint_positions": {"primary": q}, "joint_names": {"primary": list(DEFAULT_JOINT_NAMES)},
                    "base_transforms": {"primary": np.eye(4).tolist()}, "end_effector_links": {"primary": "panda_hand"},
                    "target": {"type": "joints", "joint_positions": target}}
            req = urllib.request.Request(f"http://127.0.0.1:{port}" + endpoint, data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
            with opener.open(req, timeout=60) as f:
                data = json.load(f)
            if name == "sam3":
                items = data["results"]
                ok = isinstance(items, list) and all(len(base64.b64decode(x["mask_base64"])) == np.prod(x["shape"]) for x in items)
                summary = {"segmentation_count": len(items)}
            elif name == "pyroki":
                a = np.asarray(data["joint_positions"])
                ok = a.shape == (8,) and bool(np.isfinite(a).all())
                summary = {k: data[k] for k in ("position_error_m", "orientation_error_rad")}
            elif name == "graspnet":
                a = decode_numpy(data["grasps_base64"])
                ok = bool(np.isfinite(a).all()) and (a.size == 0 or a.shape[1:] == (4, 4))
                summary = {"grasp_count": len(a)}
            else:
                a = decode_numpy(data["joint_positions_base64"])
                ok = a.ndim == 2 and a.shape[1] == 7 and bool(np.isfinite(a).all())
                summary = {"trajectory_steps": len(a), "dt_s": data["dt_s"]}
            results[name] = {"ok": bool(ok), "health": health, "real_computation": True, "summary": summary, "seconds": time.time() - at}
        except Exception as exc:
            results[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "seconds": time.time() - at}
    return {"scope": "engineering preflight; zero robot episodes; synthetic provider inputs",
            "passed": all(x["ok"] for x in results.values()), "results": results, "seconds": time.time() - start}
