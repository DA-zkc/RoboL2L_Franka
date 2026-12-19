"""T_A_B maps B coordinates into A. All lengths are meters."""
import numpy as np

def transform(value):
    a = np.asarray(value, dtype=float)
    if a.shape != (4, 4) or not np.isfinite(a).all():
        raise ValueError("Expected finite 4x4 transform")
    if not np.allclose(a[3], [0, 0, 0, 1], atol=1e-7):
        raise ValueError("Invalid homogeneous bottom row")
    r = a[:3, :3]
    if not np.allclose(r.T @ r, np.eye(3), atol=1e-5) or not np.isclose(np.linalg.det(r), 1, atol=1e-5):
        raise ValueError("Rotation must be SO(3), not a reflection or scale")
    return a

def apply(T, points):
    T = transform(T)
    p = np.asarray(points, float)
    return p @ T[:3, :3].T + T[:3, 3]

def camera_to_base(T_base_ee, T_ee_camera):
    return transform(T_base_ee) @ transform(T_ee_camera)

def points_from_depth(depth, intrinsics, mask=None, max_points=12000):
    depth = np.asarray(depth)
    good = np.isfinite(depth) & (depth > 0) & (depth < 3)
    if mask is not None:
        if mask.shape != depth.shape:
            raise ValueError("Mask and aligned depth shape mismatch")
        good &= mask
    y, x = np.nonzero(good)
    if len(x) == 0:
        raise ValueError("No valid metric depth in selection")
    indices = np.linspace(0, len(x)-1, min(max_points, len(x)), dtype=int)
    x, y = x[indices], y[indices]
    z = depth[y, x]
    k = intrinsics
    # For distorted RealSense streams use the SDK, rather than assuming pinhole geometry.
    if any(abs(c) > 1e-12 for c in k.get("coeffs", [])):
        import pyrealsense2 as rs
        i = rs.intrinsics()
        i.width, i.height = k["width"], k["height"]
        i.fx, i.fy, i.ppx, i.ppy = k["fx"], k["fy"], k["ppx"], k["ppy"]
        i.coeffs = k["coeffs"]
        i.model = getattr(rs.distortion, k["model"].split(".")[-1])
        return np.asarray([rs.rs2_deproject_pixel_to_point(i, [float(u), float(v)], float(d))
                           for u, v, d in zip(x, y, z)])
    return np.column_stack(((x-k["ppx"])*z/k["fx"], (y-k["ppy"])*z/k["fy"], z))

def check_workspace(T, cfg):
    T = transform(T)
    lo, hi = cfg.get("workspace_min_m"), cfg.get("workspace_max_m")
    if lo is None or hi is None:
        raise ValueError("Workspace has not been measured/configured")
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    if lo.shape != (3,) or hi.shape != (3,) or not np.isfinite([lo, hi]).all() or np.any(lo >= hi):
        raise ValueError("Invalid workspace bounds")
    if np.any(T[:3, 3] < lo) or np.any(T[:3, 3] > hi):
        raise ValueError("TCP target outside configured workspace")
