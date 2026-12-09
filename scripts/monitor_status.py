"""Record public /health observations. No inference, credentials, or server changes.

Local: python scripts/monitor_status.py
CI: STATUS_PUBLISH=1 GITHUB_TOKEN=... GITHUB_REPOSITORY=owner/repo
CI publishes history.json on the status-data branch, not main.
"""
from __future__ import annotations
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / 'status' / 'history.json'
MAX_SAMPLES = 8640  # about 30 days at the requested five-minute cadence


def probe(endpoint):
    """Report the monitor's observation; never infer earlier uptime."""
    request = urllib.request.Request(endpoint.rstrip('/') + '/health', headers={'User-Agent': 'OpenLens-Status/1.0', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.load(response)
        if not isinstance(data, dict) or data.get('status') not in ('ok', 'degraded'):
            raise ValueError('Not an OpenLens health response')
        if data['status'] == 'ok' and data.get('model_ready') is not False:
            return 'up', 'Health check passed'
        return 'degraded', 'API responded; model is not ready'
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return 'down', 'No valid health response from the monitor'


def github(method, route, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request('https://api.github.com/repos/' + os.environ['GITHUB_REPOSITORY'] + route, data=body, method=method, headers={
        'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'], 'Accept': 'application/vnd.github+json',
        'User-Agent': 'OpenLens-Status', 'X-GitHub-Api-Version': '2022-11-28'})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def main():
    publish = os.environ.get('STATUS_PUBLISH') == '1'
    prior = None
    if publish:
        try:
            prior = github('GET', '/contents/history.json?ref=status-data')
            history = json.loads(base64.b64decode(prior['content']))
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            history = json.loads(HISTORY.read_text())
    else:
        history = json.loads(HISTORY.read_text()) if HISTORY.exists() else {'samples': []}
    config = json.loads((ROOT / 'config.json').read_text())
    endpoints = config.get('endpoints') or [config['endpoint']]
    endpoints = [item if isinstance(item, str) else item['url'] for item in endpoints]
    observations = [probe(endpoint) for endpoint in endpoints]
    # Shared chat can use any healthy discovery endpoint.
    state = 'up' if any(s == 'up' for s, _ in observations) else ('degraded' if any(s == 'degraded' for s, _ in observations) else 'down')
    now = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    sample = {'at': now, 'state': state, 'detail': next(note for status, note in observations if status == state)}
    history['samples'] = (history.get('samples', []) + [sample])[-MAX_SAMPLES:]
    history.update({'version': 1, 'interval_seconds': 300, 'updated_at': now, 'source': 'External health checks; samples do not prove continuous availability or actual process uptime.'})
    HISTORY.parent.mkdir(exist_ok=True)
    HISTORY.write_text(json.dumps(history, separators=(',', ':')) + '\n', encoding='utf-8')
    if publish:
        if not prior:
            try:
                github('GET', '/git/ref/heads/status-data')
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
                github('POST', '/git/refs', {'ref': 'refs/heads/status-data', 'sha': os.environ['GITHUB_SHA']})
        payload = {'message': 'Record public health observation', 'branch': 'status-data', 'content': base64.b64encode(HISTORY.read_bytes()).decode()}
        if prior:
            payload['sha'] = prior['sha']
        github('PUT', '/contents/history.json', payload)
    print(json.dumps(sample))


if __name__ == '__main__':
    main()
