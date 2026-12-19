"""Offline-only FR3 station and perception regression."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import numpy as np
from robol2l_deploy.platforms.franka.cap.common import config
from robol2l_deploy.platforms.franka import workcell as wc
from robol2l_deploy.platforms.franka.initial_position import InitialPositionStore
from robol2l_deploy.platforms.franka.perception_check import check_frame, ready

spec = importlib.util.spec_from_file_location('install', wc.ROOT/'scripts/setup-franka-perception.py')
install = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install)


def session(path, role):
    path.mkdir()
    matrix = np.eye(4).tolist()
    serial = 'TEST'+role
    data = dict(units='meters', camera_serial=serial, parent_frame='base' if role=='global' else 'EE',
                T_base_Gemini_color=matrix, T_EE_camera=matrix, F_T_EE=matrix)
    raw = json.dumps(data).encode()
    (path/'candidate.json').write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    check = dict(candidate_sha256=sha, passed=True, prediction_rms_px=1,
                 board_origin_difference_mm=1, board_rotation_difference_deg=.25)
    rows = [dict(index=i, role='heldout', validation=check) for i in range(12,15)]
    state = dict(heldout_samples=[12,13,14], rows=rows, candidate='candidate.json',
                 candidate_sha256=sha, camera_serial=serial, F_T_EE=matrix, status='consistency_passed',
                 id=role, intrinsics=dict(width=640,height=480,fx=400,fy=400,ppx=320,ppy=240))
    (path/'session.json').write_text(json.dumps(state))
    return path


class StationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sessions = {name:session(self.root/name, name) for name in wc.ROLES}

    def make(self, name):
        return wc.create(self.root/name, '172.16.0.2', 'TEST-ARM', 'TEST-TOOL', self.sessions)

    def test_new_target_and_no_reuse_at_same_ip(self):
        first = config(self.make('new station'))
        second = config(self.make('another station'))
        self.assertNotEqual(wc.validate(first), wc.validate(second))
        old = wc.ROOT/'config/reference/initial-position.reference.json'
        self.assertFalse(InitialPositionStore(old, wc.identity(first), False).snapshot()['configured'])
        self.assertFalse((self.root/'new station/initial-position.json').exists())
        with self.assertRaises(FileExistsError):
            self.make('new station')
        with self.assertRaises(ValueError):
            wc.validate(config(wc.ROOT/'config/reference/station.json'))

    def test_digest_at_runtime(self):
        from robol2l_deploy.platforms.franka.adapters.fr3 import FR3Adapter
        cfg = config(self.make('station'))
        with patch('robol2l_deploy.platforms.franka.adapters.drivers.make_driver', return_value=NS()):
            adapter = FR3Adapter(NS(cfg=cfg,run_dir=self.root),cameras={})
        adapter.check_workcell()
        Path(cfg['global_calibration']).write_text('{}')
        with self.assertRaisesRegex(ValueError, 'calibration changed'):
            adapter.check_workcell()

    def test_invalid_check_leaves_no_station(self):
        (self.sessions['wrist']/'candidate.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'digest'):
            self.make('bad')
        self.assertFalse((self.root/'bad').exists())

    def test_staging_is_repeatable_and_refuses_changed_weights(self):
        lock, sources = {}, {}
        for key in install.SERVICES:
            sources[key] = self.root/(key+'.pt')
            sources[key].write_bytes(key.encode())
            lock[key] = dict(vendor=key, weights_sha256=install.sha(sources[key]))
        cfg = self.root/'config.yaml'
        cfg.write_text('DATA: {}')
        with patch.object(install, 'ROOT', self.root):
            first = install.stage(lock, sources, cfg)
            self.assertEqual(install.stage(lock,sources,cfg), first)
            sources['sam3'].write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'digest mismatch'):
                install.stage(lock,sources,cfg)
            self.assertEqual(json.loads((self.root/'.robol2l/perception/weights.json').read_text()),first)

    def test_refuse_wrong_listener(self):
        client = Mock()
        client.get.return_value.json.return_value = {'info':{'title':'other'}}
        with self.assertRaisesRegex(ValueError,'Unexpected service'):
            ready(client, 'http://127.0.0.1:8114','SAM',1)

    def test_mask_to_metric_points(self):
        archive = self.root/'frame.npz'
        np.savez(archive, rgb=np.zeros((4,4,3),dtype=np.uint8), depth_m=np.full((4,4),.7),
                 intrinsics=np.array([[3.,0,2],[0,3.,2],[0,0,1]]))
        mask = np.eye(4,dtype=bool)
        sam, planner = Mock(), Mock()
        sam.segment_text.return_value = NS(ok=True,segmentations=[NS(mask=mask,score=.8)])
        planner.generate_grasps.return_value = NS(ok=True, grasps=[1])
        self.assertEqual(check_frame(archive, 'cube', sam, planner)['mask_pixels'],4)
        cloud = planner.generate_grasps.call_args.args[0]
        np.testing.assert_allclose(cloud.points[2],[0,0,.7])
        self.assertEqual(planner.generate_grasps.call_args.kwargs['scene_point_cloud'].points.shape,(16,3))
        planner.generate_grasps.return_value = NS(ok=True, grasps=[],error=None)
        with self.assertRaisesRegex(ValueError,'No grasp'):
            check_frame(archive,'cube', sam,planner)

