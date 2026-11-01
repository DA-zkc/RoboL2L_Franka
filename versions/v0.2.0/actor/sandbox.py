"""Two execution spaces, one small launcher. No host network or device mounts."""
import os
from pathlib import Path
import subprocess
import sys


def command(workspace, args, *, cap_root=None):
    python = Path(sys.executable).absolute()
    runtime = python.resolve().parents[1]
    venv = python.parent.parent
    cmd = ["bwrap", "--die-with-parent", "--new-session", "--unshare-user", "--unshare-pid",
           "--unshare-net", "--unshare-ipc", "--unshare-uts", "--clearenv"]
    mounts = {Path(x) for x in ("/usr", "/lib", "/lib64", "/bin") if Path(x).exists()}
    mounts.update((runtime, venv))
    link = python
    for _ in range(12):
        if not link.is_symlink():
            break
        target = Path(os.readlink(link))
        link = target if target.is_absolute() else link.parent / target
        # uv often uses a versionless directory symlink in the venv executable.
        mounts.add(link.parent.parent)
    # Avoid overlapping runtime roots; neither the user's home nor repositories are mounted.
    for p in sorted(mounts, key=lambda x: len(str(x))):
        if any(p != q and p.is_relative_to(q) for q in mounts):
            continue
        cmd += ["--ro-bind", str(p), str(p)]
    cmd += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--bind", str(Path(workspace).resolve()), "/workspace", "--chdir", "/workspace",
            "--setenv", "PATH", str(python.parent) + ":/usr/bin:/bin",
            "--setenv", "HOME", "/tmp", "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
            "--setenv", "OPENBLAS_NUM_THREADS", "1", "--setenv", "OMP_NUM_THREADS", "1"]
    for name in ("input", "evidence", "receipts"):
        path = Path(workspace).resolve() / name
        if path.exists():
            cmd += ["--ro-bind", str(path), "/workspace/" + name]
    if cap_root:
        package = Path(__file__).resolve().parent
        cmd += ["--ro-bind", str(package), "/opt/robol2l/actor",
                "--ro-bind", str(Path(cap_root) / "src/cap_harness"), "/opt/aspire/cap_harness",
                "--setenv", "PYTHONPATH", "/opt/robol2l:/opt/aspire"]
    return cmd + [str(python), *args]


def analyze(workspace, script, timeout=120):
    from .storage import inside
    target = inside(workspace, script)
    if not target.is_file():
        raise ValueError("analysis script does not exist")
    result = subprocess.run(command(workspace, ["-u", str(Path('/workspace') / target.relative_to(workspace))]),
                            capture_output=True, text=True, timeout=timeout,
                            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
    return {"returncode": result.returncode, "stdout": result.stdout[-32000:],
            "stderr": result.stderr[-16000:], "truncated": len(result.stdout) > 32000 or len(result.stderr) > 16000}
