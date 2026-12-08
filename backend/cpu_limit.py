"""Linux child-process CPU budget, expressed as percent of one CPU core.

Only controls the launched model process group. API/tunnel stay responsive.
Uses a small token bucket and /proc CPU time; no root or external dependency.
"""
from __future__ import annotations

import argparse
import contextlib
import os
from pathlib import Path
import signal
import subprocess
import time


def replenish(credit: float, elapsed: float, used: float, rate: float) -> float:
    return min(0.08, credit + max(0.0, elapsed) * rate - max(0.0, used))


def cpu_seconds(pid: int) -> float:
    # comm may contain spaces and parentheses; fields after its final ')' start
    # at state (field 3). utime/stime are fields 14/15, all process threads.
    fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')


def run(command: list[str], percent: float) -> int:
    child = subprocess.Popen(command, start_new_session=True)
    stopping = False
    paused = False

    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    rate = min(90.0, max(10.0, percent)) / 100.0
    credit = 0.0
    previous_wall = time.monotonic()
    previous_cpu = cpu_seconds(child.pid)
    print(f'[OpenLens] model CPU budget {rate * 100:.0f}% of one core', flush=True)
    try:
        while child.poll() is None and not stopping:
            time.sleep(0.05)
            wall = time.monotonic()
            try:
                cpu = cpu_seconds(child.pid)
            except FileNotFoundError:
                break
            credit = replenish(credit, wall - previous_wall, cpu - previous_cpu, rate)
            previous_wall, previous_cpu = wall, cpu
            should_pause = credit < 0
            if should_pause != paused:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGSTOP if should_pause else signal.SIGCONT)
                paused = should_pause
        if not stopping:
            return child.wait()
    finally:
        # A stopped process cannot handle TERM. Always resume before cleanup,
        # including on an unexpected supervisor error or container restart.
        with contextlib.suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGCONT)
        if child.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--percent', type=float, default=85)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command:
        parser.error('missing child command')
    raise SystemExit(run(command, args.percent))
