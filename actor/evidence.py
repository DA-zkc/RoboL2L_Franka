"""Export real public sensor data, never the native environment or score internals."""
from collections.abc import Mapping
import dataclasses
from enum import Enum
from pathlib import Path
import re
import numpy as np
from .storage import digest, encoded, write

SENSITIVE = re.compile(r"(password|secret|token|api_key|authorization|reward|ground.?truth|native_env|sim_state|bddl_path)", re.I)


class Evidence:
    def __init__(self, directory, context):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.context = context
        self.files = {}
        self.counter = 0

    def array(self, value):
        name = digest(value.dtype.str.encode() + str(value.shape).encode() + value.tobytes()) + ".npy"
        path = self.directory / name
        if not path.exists():
            np.save(path, value, allow_pickle=False)
        self.files[name] = digest(path.read_bytes())
        return {"file": name, "shape": list(value.shape), "dtype": str(value.dtype), "sha256": self.files[name]}

    def value(self, v):
        from cap_harness.contracts import CameraObservation, Observation, StepResult
        if isinstance(v, StepResult):
            v = v.public_view()
        if isinstance(v, Enum):
            return v.value
        if v is None or isinstance(v, (str, bool, int)):
            if isinstance(v, str):
                return re.sub(r"(?i)(bearer\s+|sk-)[A-Za-z0-9_\-]{12,}", "[REDACTED]", v)
            return v
        if isinstance(v, (float, np.floating)):
            return float(v) if np.isfinite(v) else None
        if isinstance(v, np.integer):
            return int(v)
        if isinstance(v, np.ndarray):
            return v.tolist() if v.size <= 64 else self.array(v)
        if isinstance(v, CameraObservation):
            from PIL import Image
            rgb = v.rgb if v.rgb.dtype == np.uint8 else (v.rgb * 255).astype(np.uint8)
            name = digest(rgb.tobytes()) + ".png"
            path = self.directory / name
            if not path.exists():
                Image.fromarray(rgb).save(path)
            self.files[name] = digest(path.read_bytes())
            return {"rgb": name, "rgb_sha256": self.files[name], "depth_m": self.array(v.depth_m),
                    "intrinsics": v.intrinsics.tolist(), "camera_pose": self.value(v.camera_pose),
                    "frame": v.frame, "timestamp_s": v.timestamp_s}
        if dataclasses.is_dataclass(v):
            return {"type": type(v).__name__, **{f.name: self.value(getattr(v, f.name)) for f in dataclasses.fields(v)
                    if not SENSITIVE.search(f.name)}}
        if isinstance(v, Mapping):
            return {str(k): self.value(x) for k, x in v.items() if not SENSITIVE.search(str(k))}
        if isinstance(v, (list, tuple)):
            return [self.value(x) for x in v]
        raise ValueError(f"unsupported evidence value: {type(v).__name__}")

    def save(self, label, value):
        self.counter += 1
        name = f"{self.counter:04d}-{label}.json"
        row = {"context": self.context(), "content": self.value(value), "truncated": False}
        write(self.directory / name, row)
        self.files[name] = digest((self.directory / name).read_bytes())
        return name

    def seal(self):
        write(self.directory / "manifest.json", {"files": self.files, "truncated": False})
        return digest((self.directory / "manifest.json").read_bytes())
