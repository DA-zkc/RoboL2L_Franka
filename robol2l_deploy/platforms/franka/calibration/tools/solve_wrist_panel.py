"""Offline fixed-board hand-eye optimization. No camera, network or deployment."""
import json
import sys
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as Rot


def vec(t):
    return np.r_[Rot.from_matrix(t[:3, :3]).as_rotvec(), t[:3, 3]]


def mat(v):
    t = np.eye(4)
    t[:3, :3] = Rot.from_rotvec(v[:3]).as_matrix()
    t[:3, 3] = v[3:]
    return t


def project(t, obj, k):
    p = np.array(obj) @ t[:3, :3].T + t[:3, 3]
    if np.any(p[:, 2] <= 0):
        raise ValueError('Predicted board behind camera')
    x, y = p[:, 0] / p[:, 2], p[:, 1] / p[:, 2]
    r = x*x + y*y
    d = np.zeros(8)
    d[:len(k['coeffs'])] = k['coeffs']
    a, b, c, e, f, g, h, i = d
    rad = (1+a*r+b*r*r+f*r**3)/(1+g*r+h*r*r+i*r**3)
    return np.c_[(x*rad+2*c*x*y+e*(r+2*x*x))*k['fx']+k['ppx'],
                 (y*rad+c*(r+2*y*y)+2*e*x*y)*k['fy']+k['ppy']]


def solve(data):
    rows = data['rows']
    if len(rows) < 12 or any(d['role'] != 'fit' or d.get('excluded') for d in rows):
        raise ValueError('Need 12 eligible fit rows; validation rows forbidden')
    axes = [Rot.from_matrix(np.array(rows[0]['A'])[:3, :3].T @ np.array(d['A'])[:3, :3]).as_rotvec() for d in rows[1:]]
    coverage = np.linalg.svd(axes, compute_uv=False)
    if coverage[1] < .15:
        raise ValueError('Insufficient rotation coverage')
    X0 = np.array(data['initial_X'])
    closures = [np.array(d['A']) @ X0 @ np.array(d['B']) for d in rows]
    Y0 = np.eye(4)
    Y0[:3, :3] = Rot.from_matrix([t[:3, :3] for t in closures]).mean().as_matrix()
    Y0[:3, 3] = np.mean([t[:3, 3] for t in closures], axis=0)

    def residual(v, selected):
        X, Y = mat(v[:6]), mat(v[6:])
        return np.concatenate([(project(np.linalg.inv(np.array(d['A']) @ X) @ Y, d['obj'], d['k']) - d['img']).ravel() for d in selected])

    def fit(selected, start):
        result = least_squares(residual, start, args=(selected,), loss='soft_l1', f_scale=.5, max_nfev=400)
        if not result.success or not np.isfinite(result.x).all():
            raise ValueError('Optimization failed: ' + str(result.message))
        return result

    def metric(v, d):
        X, Y = mat(v[:6]), mat(v[6:])
        C = np.array(d['A']) @ X @ np.array(d['B'])
        e = residual(v, [d]).reshape(-1, 2)
        return dict(index=d['index'], corners=len(e), rms_px=float(np.sqrt(np.mean(np.sum(e*e, axis=1)))),
                    board_origin_error_mm=float(np.linalg.norm(C[:3, 3]-Y[:3, 3])*1000),
                    board_rotation_error_deg=float(np.degrees(Rot.from_matrix(Y[:3, :3].T @ C[:3, :3]).magnitude())))

    result = fit(rows, np.r_[vec(X0), vec(Y0)])
    X, Y = mat(result.x[:6]), mat(result.x[6:])
    loo = []
    for i, d in enumerate(rows):
        print('PROGRESS', i+1, len(rows), flush=True)
        rr = fit(rows[:i]+rows[i+1:], result.x)
        xx = mat(rr.x[:6])
        loo.append(dict(**metric(rr.x, d), fit_success=True,
                        extrinsic_translation_change_mm=float(np.linalg.norm(xx[:3, 3]-X[:3, 3])*1000),
                        extrinsic_rotation_change_deg=float(np.degrees(Rot.from_matrix(X[:3, :3].T @ xx[:3, :3]).magnitude()))))
    e = residual(result.x, rows).reshape(-1, 2)
    crosscheck = max(float(np.max(np.abs(project(np.array(d['B']), d['obj'], d['k'])-d['opencv_projection']))) for d in rows)
    if crosscheck > 1e-4:
        raise ValueError('Projection implementation disagrees with OpenCV')
    return dict(success=True, status='candidate_not_deployed', sample_count=len(rows),
                T_EE_camera=X.tolist(), T_base_board=Y.tolist(),
                joint_rms_px=float(np.sqrt(np.mean(np.sum(e*e, axis=1)))),
                per_view=[metric(result.x, d) for d in rows], leave_one_out=loo,
                rotation_singular_values_rad=coverage.tolist(), projection_crosscheck_max_px=crosscheck,
                equation='T_base_EE @ T_EE_camera @ T_camera_board = T_base_board',
                method='PARK initialization; fixed-intrinsics joint soft_l1 reprojection, scale 0.5 px')


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    data = json.loads((folder/'solver-input.json').read_text())
    result = solve(data)
    tmp = folder/'solver-result.tmp'
    tmp.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    tmp.replace(folder/'solver-result.json')
