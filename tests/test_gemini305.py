"""Offline Gemini 305 protocol, timing, calibration and camera selection checks."""
import copy
import json
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from robol2l_deploy.common.files import read_json, digest
from robol2l_deploy.platforms.franka.cap.common import config
from robol2l_deploy.platforms.franka.cap.devices import calibration, _check_intrinsics
from robol2l_deploy.platforms.franka.adapters.rgbd import GeminiSource, RealSenseSource, camera_source, capture_monotonic
from robol2l_deploy.cameras import Frame, rectify


class Gemini305Tests(unittest.TestCase):
    def test_hardware_description_exposes_configured_fingers_without_claiming_clearance(self):
        from robol2l_deploy.platforms.franka.adapters.fr3 import FR3Adapter
        adapter=object.__new__(FR3Adapter)
        adapter.sdk=SimpleNamespace(cfg={'gripper_model':'Franka Hand with original fingers', 'secret':'not exposed'})
        adapter.driver=SimpleNamespace();adapter.cameras={};adapter.raw=None
        description=adapter.describe()
        self.assertEqual(description['gripper_configuration']['model'],'Franka Hand with original fingers')
        self.assertFalse(description['gripper_configuration']['clearance_verified'])
        self.assertNotIn('secret',json.dumps(description))

    def timing(self):
        return dict(global_timestamp_supported=True,sdk_host_clock='realtime',
            host_dequeue_realtime_s=1000.,host_dequeue_monotonic_s=100.,
            global_capture_realtime_us=999910000,depth_global_capture_realtime_us=999900000)

    def test_exposure_freshness_not_dequeue(self):
        m=self.timing()
        stamp=capture_monotonic(m,100.01)
        self.assertAlmostEqual(stamp,99.9)
        # A frame delivered after this boundary was exposed before it.
        self.assertLess(stamp,99.95)
        self.assertGreater(m['host_dequeue_monotonic_s'],99.95)
        for changes in [dict(global_timestamp_supported=False),dict(global_capture_realtime_us=0),
                        dict(global_capture_realtime_us=1000010000),dict(depth_global_capture_realtime_us=999700000),
                        dict(host_dequeue_realtime_s=float('nan'))]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                capture_monotonic(dict(m,**changes),100.01)
        with self.assertRaisesRegex(ValueError,'stale'):
            capture_monotonic(m,101.)

    def test_backend_selection(self):
        c=config();s=camera_source(c,'wrist')
        self.assertIsInstance(s,GeminiSource);self.assertTrue(s.usb_gemini305)
        self.assertEqual(s.serial,'ExampleGeminiWrist')
        self.assertFalse(camera_source(c,'global').usb_gemini305)
        self.assertIsInstance(camera_source(dict(wrist_serial='old'),'wrist'),RealSenseSource)
        with self.assertRaises(ValueError):camera_source(dict(c,wrist_backend='unknown'),'wrist')

    def test_acceptance_is_exact_file_bound_and_ee_bound(self):
        cfg=config();cal=read_json(cfg['wrist_calibration'])
        state=dict(F_T_EE=cal['F_T_EE'],T_base_ee=np.eye(4).tolist())
        result,T,sha=calibration(cfg,'wrist',state)
        self.assertEqual(result['status'],cal['status'])
        self.assertEqual(sha,cfg['wrist_calibration_sha256'])
        np.testing.assert_allclose(T,cal['T_EE_camera'])
        for bad in [dict(cfg,wrist_serial='old'),dict(cfg,wrist_calibration_sha256='wrong')]:
            with self.assertRaises(ValueError):calibration(bad,'wrist',state)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'changed.json';modified=copy.deepcopy(cal)
            modified['T_EE_camera'][0][3]+=.001;path.write_text(json.dumps(modified))
            with self.assertRaises(ValueError):calibration(dict(cfg,wrist_calibration=str(path)),'wrist',state)
        with self.assertRaises(ValueError):calibration(cfg,'wrist',dict(state,F_T_EE=np.eye(4).tolist()))

    def test_intrinsics_and_rational_distortion(self):
        cal=read_json(config()['wrist_calibration']);meta=copy.deepcopy(cal['intrinsics'])
        meta['model']='distortion.brown_conrady';_check_intrinsics(meta,cal)
        for key,value in [('width',640),('fx',meta['fx']+1),('coeffs',[0]*8),('model','distortion.none')]:
            with self.assertRaises(ValueError):_check_intrinsics(dict(meta,**{key:value}),cal)
        rgb=np.zeros((800,1280,3),np.uint8);depth=np.full((800,1280),.8)
        _,d,k=rectify(Frame(rgb,depth,meta,0))
        self.assertEqual(d.shape,(800,1280));self.assertAlmostEqual(k[0,0],meta['fx'])
        self.assertAlmostEqual(d[400,640],.8)

    def test_rgbd_protocol_scale_alignment_and_capture_clock(self):
        meta=dict(self.timing(),serial='test',width=3,height=2,alignment='depth_to_color',
                  depth_scale_m=.001,color_timestamp_ms=10.,depth_timestamp_ms=10.)
        def source(m):
            jpeg=cv2.imencode('.jpg',np.zeros((2,3,3),np.uint8))[1].tobytes()
            depth=np.full((2,3),800,np.uint16).tobytes();encoded=json.dumps(m).encode()
            packet=f'{len(encoded)} {len(jpeg)} {len(depth)}\n'.encode()+encoded+jpeg+depth
            import io
            reader=io.BytesIO(packet);s=GeminiSource('test',usb_gemini305=True);s._read=reader.read
            return s
        with patch('robol2l_deploy.platforms.franka.adapters.rgbd.time.monotonic',return_value=100.01):
            frame=source(meta).read();np.testing.assert_allclose(frame.depth_m,.8)
            self.assertAlmostEqual(frame.monotonic_s,99.9)
            for change in [dict(serial='wrong'),dict(alignment='none'),dict(depth_scale_m=-1),dict(depth_timestamp_ms=100)]:
                with self.assertRaises(ValueError):source(dict(meta,**change)).read()

    def test_adapter_observation_uses_saved_transform_and_records_acceptance(self):
        from robol2l_deploy.platforms.franka.adapters.fr3 import FR3Adapter
        from robol2l_deploy.common.contracts import RobotState,Pose
        from unittest.mock import MagicMock
        cfg=config();cal=read_json(cfg['wrist_calibration'])
        meta=dict(cal['intrinsics'],serial=cfg['wrist_serial'],model='distortion.brown_conrady')
        owner=MagicMock();owner.latest.return_value=Frame(np.zeros((800,1280,3),np.uint8),np.full((800,1280),.8),meta,100.)
        state=RobotState([0.]*7,[0.]*7,Pose([0.,0.,0.],[1.,0.,0.,0.],'base'),1.,'base',embodiment='franka_fr3')
        with tempfile.TemporaryDirectory() as temp:
            adapter=object.__new__(FR3Adapter)
            adapter.sdk=SimpleNamespace(cfg=cfg,run_dir=Path(temp));adapter.cameras={'wrist':owner}
            adapter.raw=dict(F_T_EE=cal['F_T_EE'],T_base_ee=np.eye(4).tolist())
            adapter.get_robot_state=MagicMock(return_value=state)
            obs=adapter.get_observation(['wrist'])
            np.testing.assert_allclose(obs.cameras['wrist'].camera_pose.as_matrix(),cal['T_EE_camera'],atol=1e-7)
            record=json.loads(next(Path(temp).glob('raw-wrist-*/metadata.json')).read_text())
            self.assertEqual(record['calibration_sha256'],digest(cfg['wrist_calibration']))
            self.assertEqual(record['accepted_thresholds'],cal['accepted_thresholds'])
            self.assertIn('observation_request_boundary_monotonic_s',record)


if __name__=='__main__':unittest.main()
