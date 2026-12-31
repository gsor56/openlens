"""OpenLens container diagnostics. No prompts, secrets or environment values."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent


def read(path: str):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def health(url: str):
    try:
        with urlopen(url, timeout=3) as response:
            return {"http_status": response.status, "body": json.load(response)}
    except Exception as exc:
        return {"error": type(exc).__name__}


def snapshot():
    processes = []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            args = (entry / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
            comm = (entry / 'comm').read_text().strip()
            if not (comm == 'llama-server' or 'uvicorn backend.server:app' in args or 'cloudflared tunnel' in args or 'backend/cpu_limit.py' in args):
                continue
            # Executable label and memory only; never persist arbitrary argv.
            kind = 'llama' if comm == 'llama-server' else ('cpu_limiter' if 'backend/cpu_limit.py' in args else ('api' if 'uvicorn' in args else 'tunnel'))
            memory = next((line.split(':', 1)[1].strip() for line in (entry / 'status').read_text().splitlines() if line.startswith('VmRSS:')), None)
            item = {"kind": kind, "pid": int(entry.name), "rss": memory}
            fields = (entry / 'stat').read_text().rsplit(')', 1)[1].split()
            item['cpu_seconds'] = round((int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK'), 3)
            if kind == 'llama':
                item['no_mmap'] = any(flag in args for flag in ('--no-mmap', '--load-mode none', '--load-mode dio'))
                item['load_mode'] = 'dio' if '--load-mode dio' in args else 'none'
                item['parallel_one'] = '--parallel 1' in args
                item['context_4096'] = '-c 4096' in args
                for flag, label in (("-t", "threads"), ("-tb", "batch_threads"), ("--poll", "poll"), ("--poll-batch", "poll_batch")):
                    match = re.search(r"(?:^| )" + flag + r" (\d+) ", args)
                    item[label] = int(match[1]) if match else None
                item['one_thread'] = item['threads'] == item['batch_threads'] == 1
            processes.append(item)
        except (OSError, StopIteration):
            pass
    memory = dict(line.split() for line in (read('/sys/fs/cgroup/memory.stat') or '').splitlines())
    return {
        "checked_at": time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        "processes": processes,
        "memory_current_bytes": read('/sys/fs/cgroup/memory.current'),
        "memory_limit_bytes": read('/sys/fs/cgroup/memory.max'),
        "memory_peak_bytes": read('/sys/fs/cgroup/memory.peak'),
        "memory_anon_bytes": memory.get('anon'),
        "memory_file_bytes": memory.get('file'),
        "memory_events": read('/sys/fs/cgroup/memory.events'),
        "cpu_max": read('/sys/fs/cgroup/cpu.max'),
        "cpu_max_burst": read('/sys/fs/cgroup/cpu.max.burst'),
        "cpu_stat": read('/sys/fs/cgroup/cpu.stat'),
        "browser_smoke_passed": (ROOT / 'runtime/browser-ready').exists(),
        "model_health": health('http://127.0.0.1:8080/health'),
        "api_health": health('http://127.0.0.1:8000/health'),
    }


if __name__ == '__main__':
    target = ROOT / 'runtime/status.json'
    while True:
        target.with_suffix('.tmp').write_text(json.dumps(snapshot(), indent=2))
        os.replace(target.with_suffix('.tmp'), target)
        time.sleep(30)
