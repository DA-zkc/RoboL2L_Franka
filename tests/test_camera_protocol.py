"""Device-free check of the native RGB-D packet channel with the bundled Orbbec logger."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CameraProtocolTests(unittest.TestCase):
    def test_stdout_is_isolated_from_packets(self):
        self.probe(False)

    @unittest.skipUnless(os.environ.get('ROBOL2L_TEST_SDK_LOGGER') == '1',
                         'SDK logger initialization needs host interface enumeration')
    def test_sdk_log_is_isolated_from_packets(self):
        self.probe(True)

    def probe(self, sdk_log):
        if not shutil.which('c++'):
            self.skipTest('C++ compiler required')
        source = r'''
#include "camera_protocol.hpp"
#ifdef CHECK_SDK_LOGGER
#include <libobsensor/ObSensor.hpp>
#endif
#include <chrono>
#include <thread>
int main() {
    CameraProtocol channel(true);
#ifdef CHECK_SDK_LOGGER
    ob::Context::setLoggerSeverity(OB_LOG_SEVERITY_ERROR);
    ob::Context ctx;
    ob::Context::logExternalMessage(OB_LOG_SEVERITY_ERROR, "test", "SDK_CHANNEL_PROBE", "test", "main", 1);
#endif
    for (int i=0; i<4; ++i) {
        printf("stdout diagnostic\n"); fflush(stdout);
        if (!channel.packet("{}",2,"\0\n",2,"\xff",1)) return 2;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(200));
}
'''
        sdk = ROOT / 'vendor/orbbec'
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'probe'
            subprocess.run(['c++', '-std=c++17', *(['-DCHECK_SDK_LOGGER'] if sdk_log else []), '-x', 'c++', '-', '-I'+str(ROOT/'native'),
                            *(['-I'+str(sdk/'include'), '-L'+str(sdk/'lib'), '-Wl,-rpath,'+str(sdk/'lib'),
                               '-lOrbbecSDK'] if sdk_log else []), '-pthread', '-o', str(exe)], input=source.encode(), check=True)
            result = subprocess.run([exe], capture_output=True, cwd=tmp, timeout=8)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, b'2 2 1\n{}\0\n\xff' * 4)
            if sdk_log:
                self.assertIn(b'SDK_CHANNEL_PROBE', result.stderr)
            self.assertIn(b'stdout diagnostic', result.stderr)
