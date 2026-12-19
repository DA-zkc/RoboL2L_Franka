"""Exercise local SAM3 and Contact-GraspNet with a saved aligned RGB-D frame only."""
import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import requests
from cap_harness.contracts import CameraObservation, PointCloud, Pose
from cap_harness.providers.graspnet.client import ContactGraspNetProvider
from cap_harness.providers.sam3.client import Sam3Provider


def check_frame(path, text, segmenter, planner):
    with np.load(path, allow_pickle=False) as data:
        frame = CameraObservation(data['rgb'], data['depth_m'], data['intrinsics'],
                                  'camera', Pose([0,0,0], [1,0,0,0], 'base'))
    masks = segmenter.segment_text(frame, text)
    if not masks.ok or not masks.segmentations:
        raise ValueError(f'SAM3 returned no mask: {masks.error}')
    mask = max(masks.segmentations, key=lambda m:m.score).mask
    depth = frame.depth_m
    if mask.shape != depth.shape:
        raise ValueError('Mask and depth are not aligned')
    y, x = np.nonzero(np.isfinite(depth) & (depth > 0))
    selected = mask[y,x]
    if not selected.any():
        raise ValueError('No valid depth in the selected mask')
    rays = np.linalg.solve(frame.intrinsics, np.stack((x,y,np.ones_like(x))))
    xyz = (rays * depth[y,x]).T
    result = planner.generate_grasps(PointCloud(xyz[selected], 'camera'),
                                     scene_point_cloud=PointCloud(xyz, 'camera'))
    if not result.ok or not result.grasps:
        raise ValueError(f'No grasp candidates: {result.error}')
    return dict(rgbd_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), query=text,
                mask_pixels=int(selected.sum()), candidates=len(result.grasps), motion_sent=False)


def ready(client, url, title, timeout):
    end = time.monotonic()+timeout
    while True:
        try:
            spec = client.get(url+'/openapi.json', timeout=3)
            if not spec.ok or spec.json()['info']['title'] != title:
                raise ValueError('Unexpected service at '+url)
            health = client.get(url+'/healthz', timeout=3)
            if health.ok and health.json().get('weights_loaded') is True:
                return
        except (requests.ConnectionError, requests.Timeout):
            pass
        if time.monotonic() >= end:
            raise ValueError('Provider did not load at '+url+'; check the perception logs')
        time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('frame', type=Path)
    parser.add_argument('--query', required=True)
    args = parser.parse_args()
    if not args.frame.is_file() or not args.query.strip():
        parser.error('Supply an archived camera-N.npz and a nonempty object description')
    from robol2l_deploy.providers.services import ensure_local_services
    from robol2l_deploy.providers.perception import configuration
    cfg = configuration()
    if not cfg.get('enabled') or (cfg['sam3_url'],cfg['graspnet_url']) != (
            'http://127.0.0.1:8114', 'http://127.0.0.1:8115'):
        parser.error('This check targets only the two reference loopback providers')
    ensure_local_services()
    with requests.Session() as session:
        session.trust_env = False
        ready(session, cfg['sam3_url'], 'cap-harness SAM3 provider', 180)
        ready(session, cfg['graspnet_url'], 'cap-harness Contact-GraspNet provider', 180)
        sam = Sam3Provider(cfg['sam3_url'], session=session, max_retries=0)
        grasp = ContactGraspNetProvider(cfg['graspnet_url'], session=session, max_retries=0,
            grasp_to_tcp=np.asarray(cfg['grasp_to_tcp']), require_predicted_width=True,
            maximum_width_m=cfg['maximum_width_m'], service_max_retries=0)
        print(json.dumps(check_frame(args.frame, args.query, sam, grasp)))


if __name__ == '__main__':
    main()
