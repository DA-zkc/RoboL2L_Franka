"""Mock streams only: invalid frames never escape, acquisition survives rejection."""
import json
import queue
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np

from robol2l_deploy.cameras import CameraOwner,CameraUnavailable,Frame,RejectedCameraFrame
from robol2l_deploy.platforms.franka.adapters.rgbd import GeminiSource,capture_monotonic
from robol2l_deploy.cap.experiment import ExperimentController
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime


class QueueSource:
    max_frame_age_s=.5
    def __init__(self):self.items=queue.Queue();self.opens=0;self.closed=False
    def open(self):self.opens+=1
    def close(self):self.closed=True
    def read(self):
        try:value=self.items.get(timeout=.1)
        except queue.Empty:raise RejectedCameraFrame('test_no_frame',{})
        if isinstance(value,Exception):raise value
        return value


class CameraRecoveryTests(unittest.TestCase):
    def frame(self,age=0):
        return Frame(np.zeros((2,3,3),np.uint8),np.ones((2,3)),{},time.monotonic()-age)

    def test_malformed_packet_reason_without_vendor_log_content(self):
        import io
        for header in (b'[error] test vendor line\n', b'1 nope 3\n'):
            source=GeminiSource('test')
            source._read=io.BytesIO(header).read
            with self.assertRaisesRegex(ValueError,'^invalid_stream_header$'):
                source.read()
        for detail in ('invalid_stream_header', 'private vendor text'):
            source=QueueSource();owner=CameraOwner(source,name='wrist')
            try:
                source.items.put(ValueError(detail))
                with self.assertRaises(CameraUnavailable) as caught:owner.latest(timeout=1)
                self.assertEqual(caught.exception.diagnostics.get('source_error'),
                                 detail if detail=='invalid_stream_header' else None)
                self.assertNotIn('private vendor text',json.dumps(caught.exception.details()))
            finally:owner.close()

    def test_one_rejection_does_not_kill_owner_or_return_old_frame(self):
        source=QueueSource();owner=CameraOwner(source,name='wrist')
        try:
            source.items.put(RejectedCameraFrame('stale_capture_timestamp',{'capture_age_ms':750.}))
            expected=self.frame();source.items.put(expected)
            self.assertIs(owner.latest(timeout=1),expected)
            self.assertTrue(owner.thread.is_alive());self.assertEqual(source.opens,1)
        finally:owner.close()

    def test_persistent_invalid_then_fresh_recovers_without_restart(self):
        source=QueueSource();owner=CameraOwner(source,name='wrist',rejection_grace_s=0)
        try:
            source.items.put(RejectedCameraFrame('future_capture_timestamp',{'capture_age_ms':-20.}))
            with self.assertRaises(CameraUnavailable) as caught:owner.latest(timeout=1)
            self.assertEqual(caught.exception.reason,'future_capture_timestamp')
            self.assertTrue(owner.thread.is_alive())
            expected=self.frame();source.items.put(expected)
            with owner.condition:
                self.assertTrue(owner.condition.wait_for(lambda:owner.frame is expected,timeout=1))
            self.assertIs(owner.latest(timeout=1),expected)
            self.assertEqual(source.opens,1)
        finally:owner.close()

    def test_stale_cached_frame_not_served(self):
        source=QueueSource();owner=CameraOwner(source,name='wrist')
        try:
            source.items.put(self.frame(age=2))
            with self.assertRaises(CameraUnavailable) as error:owner.latest(timeout=.05)
            self.assertEqual(error.exception.reason,'camera_frame_timeout')
        finally:owner.close()

    def test_timing_diagnostics_distinguish_pipe_backlog_from_delivery(self):
        meta=dict(frame_id=7,depth_frame_id=8,global_timestamp_supported=True,sdk_host_clock='realtime',
                  host_dequeue_realtime_s=1000.,host_dequeue_monotonic_s=100.,
                  global_capture_realtime_us=999910000,depth_global_capture_realtime_us=999900000)
        with tempfile.TemporaryDirectory() as temp:
            log=Path(temp)/'wrist.jsonl';source=GeminiSource('test',usb_gemini305=True,diagnostics_path=log)
            with patch('robol2l_deploy.platforms.franka.adapters.rgbd.time.monotonic',return_value=100.6):
                with self.assertRaises(RejectedCameraFrame):source._capture_stamp(meta)
            entry=json.loads(log.read_text())
            self.assertAlmostEqual(entry['capture_age_ms'],700.,places=3)
            self.assertAlmostEqual(entry['dequeue_to_read_ms'],600.,places=3)
            self.assertAlmostEqual(entry['color_delivery_latency_ms'],90.,places=3)
            with patch('robol2l_deploy.platforms.franka.adapters.rgbd.time.monotonic',return_value=100.01):
                self.assertAlmostEqual(source._capture_stamp(meta),99.9)
            # Original freshness constraint has not changed.
            with self.assertRaises(RejectedCameraFrame):capture_monotonic(meta,100.41)

    def test_experiment_reports_camera_cause_without_motion_or_return(self):
        with tempfile.TemporaryDirectory() as temp:
            runtime=StationRuntime(MockAdapter(),Path(temp)/'runtime')
            controller=ExperimentController(runtime,lambda:SimpleNamespace(label='mock'))
            try:
                controller.start('mock','mock',True);controller.thread.join(3)
                with patch.object(runtime,'get_observation',side_effect=CameraUnavailable('wrist','stale_capture_timestamp',{'capture_age_ms':800.})):
                    controller.confirm_reset(controller.state['session_id'],True,expected_attempt=0)
                    controller.thread.join(3)
                state=controller.snapshot()
                self.assertEqual(state['error_category'],'camera')
                self.assertEqual(state['camera_failure']['camera'],'wrist')
                self.assertEqual(state['camera_failure']['diagnostics']['capture_age_ms'],800.)
                self.assertEqual(runtime.adapter.executions,0)
                self.assertFalse(runtime.allow_motion)
            finally:runtime.close()


if __name__=='__main__':unittest.main()
