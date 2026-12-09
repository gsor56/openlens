import base64
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import monitor_status


class StatusMonitorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.history = root / 'status' / 'history.json'
        self.history.parent.mkdir()
        self.endpoint = 'https://monitor-qa.invalid'
        (root / 'config.json').write_text(json.dumps({'endpoints': [{'url': self.endpoint}]}), encoding='utf-8')
        self.enterContext(patch.object(monitor_status, 'ROOT', root))
        self.enterContext(patch.object(monitor_status, 'HISTORY', self.history))
        self.enterContext(redirect_stdout(io.StringIO()))

    def test_probes_distinguish_readiness_from_invalid_response(self):
        cases = [({'status': 'ok', 'model_ready': True}, 'up'),
                 ({'status': 'ok', 'model_ready': False}, 'degraded'),
                 ({'status': 'degraded'}, 'degraded'),
                 ({'other': 'service'}, 'down'),
                 ([], 'down')]
        for payload, expected in cases:
            with self.subTest(payload=payload), patch.object(
                monitor_status.urllib.request, 'urlopen', return_value=io.BytesIO(json.dumps(payload).encode())
            ) as request:
                self.assertEqual(monitor_status.probe(self.endpoint)[0], expected)
                self.assertEqual(request.call_args.args[0].full_url, self.endpoint + '/health')

    def test_publication_bootstraps_branch_then_updates_existing_history(self):
        seed = {'at': '2026-12-09T07:17:17Z', 'state': 'up'}
        self.history.write_text(json.dumps({'samples': [seed]}), encoding='utf-8')
        missing = HTTPError('https://api.github.com', 404, 'Not Found', None, None)
        probe = ('up', 'Health check passed')
        with patch.dict(os.environ, {'STATUS_PUBLISH': '1', 'GITHUB_SHA': 'fixture-commit'}), patch.object(
            monitor_status, 'probe', return_value=probe
        ), patch.object(monitor_status, 'github', side_effect=[missing, missing, {}, {}]) as github:
            monitor_status.main()
            self.assertEqual(github.call_args_list[2].args, ('POST', '/git/refs', {'ref': 'refs/heads/status-data', 'sha': 'fixture-commit'}))
            method, path, payload = github.call_args_list[3].args
            self.assertEqual((method, path, payload['branch']), ('PUT', '/contents/history.json', 'status-data'))
            self.assertNotIn('sha', payload)
            first = json.loads(base64.b64decode(payload['content']))['samples']
            self.assertEqual(len(first), 2)
            self.assertEqual(first[0], seed)
            github.reset_mock()
            github.side_effect = [{'content': payload['content'], 'sha': 'fixture-blob'}, {}]
            monitor_status.main()
            updated = github.call_args.args[2]
            self.assertEqual(updated['sha'], 'fixture-blob')
            samples = json.loads(base64.b64decode(updated['content']))['samples']
            self.assertEqual(samples[:2], first)
            self.assertEqual(len(samples), 3)

    def test_retained_history_stays_below_github_contents_limit(self):
        detail = 'No valid health response from the monitor'
        oldest = {'at': '2026-12-08T00:00:00Z', 'state': 'down', 'detail': detail}
        samples = [oldest] * monitor_status.MAX_SAMPLES
        self.history.write_text(json.dumps({'samples': samples}), encoding='utf-8')
        with patch.dict(os.environ, {'STATUS_PUBLISH': '0'}), patch.object(monitor_status, 'probe', return_value=('down', detail)):
            monitor_status.main()
        data = self.history.read_bytes()
        self.assertLess(len(data), 1_000_000)
        retained = json.loads(data)['samples']
        self.assertEqual(len(retained), monitor_status.MAX_SAMPLES)
        self.assertNotEqual(retained[-1]['at'], oldest['at'])
