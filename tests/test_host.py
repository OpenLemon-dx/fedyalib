import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import fedyalib as f
from fedyalib import config, ota


class HostTests(unittest.TestCase):
    def test_versions_and_manifest(self):
        with open('os.example.json') as handle:
            manifest = json.load(handle)
        self.assertEqual(manifest['min_zest_version'], '10.0.0')
        self.assertFalse(f.is_zest_compatible(manifest, '9.2.9'))
        self.assertTrue(f.is_zest_compatible(manifest, '10.0.0'))
        self.assertTrue(f.is_zest_compatible(manifest, None))
        self.assertEqual(f.compare_versions('1.10', '1.9.9'), 1)
        self.assertEqual(f.parse_version('v10.1.0-beta.1'), (10, 1, 0))
        self.assertFalse(f.check_update({'version': '2', 'min_fedyalib_version': '2'}, '1')['available'])
        self.assertTrue(f.check_update({'version': '2', 'min_zest_version': '99'}, '1')['available'])

    def test_events_and_example(self):
        ctx = f.create_context()
        calls = []
        @ctx.on(f.TICK)
        def tick(event):
            calls.append(event.get('ticks'))
        ctx.on(f.TICK, lambda event: 1 / 0)
        ctx.run(tick_period=0, max_ticks=2)
        self.assertEqual(calls, [0, 1])
        self.assertFalse(ctx.running)
        import runpy
        runpy.run_path('examples/minimal_os.py', run_name='not_main')

    def test_config_and_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            c = f.ConfigManager(base_dir=d)
            c.set_user('other', 42)
            c.claim_device('secret')
            self.assertEqual(c.get('other'), 42)
            c.set_state('one', 1, save=False)
            self.assertEqual(c.get_state('one'), 1)
            c.save_state(c.get_state())
            self.assertEqual(f.ConfigManager(base_dir=d).get_state('one'), 1)
            path = c.path('user_config.json')
            with open(path) as handle:
                original = handle.read()
            real_rename = os.rename
            def fail_tmp(src, dst):
                if src == path + '.tmp':
                    raise OSError('failed')
                real_rename(src, dst)
            with patch.object(config.os, 'rename', side_effect=fail_tmp):
                with self.assertRaises(OSError):
                    c.set_user('other', 5)
            with open(path) as handle:
                self.assertEqual(handle.read(), original)

    def test_http_circuitpython_session(self):
        class Response:
            status_code = 200
            def json(self): return {'ok': True}
            def close(self): self.closed = True
        class Session:
            def __init__(self, pool, ssl_context): self.pool = pool
            def request(self, method, url, **kw):
                self.kw = kw
                return Response()
        wifi = types.SimpleNamespace(radio=types.SimpleNamespace(connected=True))
        socketpool = types.SimpleNamespace(SocketPool=lambda radio: radio)
        modules = {'wifi': wifi, 'socketpool': socketpool,
                   'adafruit_requests': types.SimpleNamespace(Session=Session)}
        with patch.dict(sys.modules, modules):
            http = f.HttpClient()
            self.assertEqual(http.get_json('https://example.invalid/a'), {'ok': True})
            self.assertEqual(http._session.kw['timeout'], 10)

    def test_ota_protection_and_size(self):
        class Response:
            headers = {'content-length': '5'}
            closed = False
            @property
            def content(self):
                raise AssertionError('must reject before reading')
            def close(self): self.closed = True
        class Http:
            def __init__(self): self.response = Response()
            def get_raw(self, url): return self.response
            def close_response(self, response):
                if response: response.close()
        with tempfile.TemporaryDirectory() as d:
            http = Http()
            for name in f.RESERVED_FILES:
                with self.assertRaises(f.OtaError):
                    ota.download_file(http, 'anything', os.path.join(d, name))
            with self.assertRaises(f.OtaError):
                ota.download_file(http, 'anything', os.path.join(d, 'file'), max_bytes=4)
            self.assertTrue(http.response.closed)
            self.assertFalse(os.path.exists(os.path.join(d, 'file.tmp')))

    def test_ota_download_install_and_unknown_length_limit(self):
        class Response:
            headers = {}
            content = b'hello'
            def close(self): pass
        class Http:
            def get_raw(self, url): return Response()
            def close_response(self, response): response.close()
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, 'code.py')
            with open(dest, 'wb') as handle:
                handle.write(b'old')
            http = Http()
            with self.assertRaises(f.OtaError):
                ota.download_file(http, 'file', dest, max_bytes=4)
            with open(dest, 'rb') as handle:
                self.assertEqual(handle.read(), b'old')
            self.assertEqual(ota.install_update(http, [('file', dest)], max_bytes=5), 1)
            with open(dest, 'rb') as handle:
                self.assertEqual(handle.read(), b'hello')


if __name__ == '__main__':
    unittest.main()
