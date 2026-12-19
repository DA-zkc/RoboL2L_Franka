"""FR3 workcell configuration; common file handling is shared."""
from pathlib import Path
from robol2l_deploy.common.files import ROOT, read_json, write_json, digest, scalar, new_run, hardware_lock

def config(path=None):
    path = Path(path or ROOT / "config/reference/station.json").resolve()
    cfg = read_json(path)
    if cfg.get("schema") != 1 or cfg.get("station") != "fr3-single":
        raise ValueError("Unsupported station configuration")
    # Runtime owns motion activation; station files keep startup read-only.
    if cfg.get("motion_enabled") is not False:
        raise ValueError("Motion activation belongs to Runtime; station motion_enabled must be false")
    cfg["config_path"] = str(path)
    for key in ("wrist_calibration", "global_calibration"):
        cfg[key] = str((path.parent / cfg[key]).resolve())
    return cfg

