import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request


class LauncherTests(unittest.TestCase):
    def test_local_data_survives_server_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            url = f'http://127.0.0.1:{port}'
            env = dict(os.environ, SITEOPS_DATA_DIR=folder)
            for attempt in range(2):
                process = subprocess.Popen(
                    [sys.executable, str(Path(__file__).with_name('start.py')), '--serve', '--no-browser', '--port', str(port)],
                    env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                try:
                    for _ in range(100):
                        if process.poll() is not None:
                            self.fail(process.stdout.read().decode())
                        try:
                            with urllib.request.urlopen(url, timeout=1) as response:
                                self.assertEqual(response.status, 200)
                            break
                        except OSError:
                            time.sleep(.1)
                    else:
                        self.fail('Local server did not start')
                    if attempt == 0:
                        with urllib.request.urlopen(url+'/site/new', data=b'id=LOCAL-PERSISTENCE') as response:
                            self.assertEqual(response.status, 200)
                    with urllib.request.urlopen(url+'/site/LOCAL-PERSISTENCE') as response:
                        self.assertIn(b'LOCAL-PERSISTENCE', response.read())
                    self.assertTrue((Path(folder)/'portal.sqlite').exists())
                finally:
                    process.terminate()
                    process.communicate(timeout=10)


if __name__ == '__main__':
    unittest.main()
