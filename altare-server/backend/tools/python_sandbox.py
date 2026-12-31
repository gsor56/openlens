"""Execute model-supplied Python only after a real Linux isolation probe."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import sys

OUTPUT_LIMIT = 8192
CODE_LIMIT = 2400
MEMORY_LIMIT = 512 * 1024**2
WALL_LIMIT = 10
MAX_RUNS = 3
BOOTSTRAP = r'''
import ctypes, errno, resource, sys

for kind, limit in ((resource.RLIMIT_AS, 512 * 1024**2), (resource.RLIMIT_CPU, 9),
                    (resource.RLIMIT_NOFILE, 32), (resource.RLIMIT_CORE, 0),
                    (resource.RLIMIT_FSIZE, 1024**2)):
    resource.setrlimit(kind, (limit, limit))
library = ctypes.CDLL('libseccomp.so.2')
library.seccomp_init.argtypes = (ctypes.c_uint32,)
library.seccomp_init.restype = ctypes.c_void_p
library.seccomp_syscall_resolve_name.argtypes = (ctypes.c_char_p,)
library.seccomp_rule_add.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint)
library.seccomp_load.argtypes = (ctypes.c_void_p,)
context = library.seccomp_init(0x7fff0000)
if not context:
    raise RuntimeError('seccomp initialization failed')
for name in (b'clone', b'clone3', b'fork', b'vfork', b'execve', b'execveat', b'socket', b'socketpair',
             b'unshare', b'setns', b'mount', b'ptrace', b'bpf', b'io_uring_setup', b'pidfd_getfd'):
    number = library.seccomp_syscall_resolve_name(name)
    if number >= 0 and library.seccomp_rule_add(context, 0x00050000 | errno.EPERM, number, 0):
        raise RuntimeError('seccomp rule failed')
if library.seccomp_load(context):
    raise RuntimeError('seccomp load failed')
program = sys.stdin.read()
exec(compile(program, '<run_python>', 'exec'), {'__name__': '__main__'})
'''
PROBE = '''
import os, socket
assert os.getcwd() == '/work' and not os.path.exists('/etc/passwd')
assert not os.path.exists('/home') and not os.path.exists('/proc')
assert not any(key.startswith(('KAGGLE_', 'ALTARE_', 'GPU_')) for key in os.environ)
for action in (socket.socket, os.fork):
    try:
        action()
    except PermissionError:
        pass
    else:
        raise AssertionError('isolation failed')
print('openlens-isolation-v1')
'''


@dataclass(frozen=True)
class Result:
    status: str
    output: str = ""


def command() -> list[str] | None:
    if sys.platform != "linux":
        return None
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
    python = Path("/usr/bin/python3").resolve()
    if not bwrap or not python.is_file():
        return None
    return [bwrap, "--unshare-all", "--disable-userns", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
            "--clearenv", "--setenv", "PATH", "/usr/bin", "--setenv", "HOME", "/work", "--setenv", "TMPDIR", "/work",
            "--setenv", "LANG", "C.UTF-8", "--ro-bind", "/usr/lib", "/usr/lib",
            *(arg for library in ("/lib", "/lib64") if Path(library).is_dir() for arg in ("--ro-bind", library, library)),
            "--ro-bind", str(python), str(python), "--dev", "/dev", "--remount-ro", "/dev",
            "--size", str(8 * 1024**2), "--tmpfs", "/work",
            "--remount-ro", "/", "--chdir", "/work", str(python), "-I", "-S", "-B", "-u", "-c", BOOTSTRAP]


def memory_headroom() -> bool:
    if os.getenv("OPENLENS_MANAGED_MODELS") != "1":
        return True
    try:
        cgroup = Path("/sys/fs/cgroup")
        configured = (cgroup / "memory.max").read_text().strip()
        limit = min(4_000_000_000, int(configured)) if configured != "max" else 4_000_000_000
        current = int((cgroup / "memory.current").read_text())
        return current + MEMORY_LIMIT + 128 * 1024**2 < limit
    except (OSError, ValueError):
        return False


async def execute(argv: list[str], code: str, deadline=WALL_LIMIT) -> Result:
    try:
        process = await asyncio.create_subprocess_exec(*argv, env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    except OSError:
        return Result("unavailable")
    output = bytearray()
    status = "failed"
    try:
        async with asyncio.timeout(deadline):
            with suppress(BrokenPipeError, ConnectionResetError):
                process.stdin.write(code.encode("utf-8"))
                await process.stdin.drain()
            process.stdin.close()
            while chunk := await process.stdout.read(1024):
                output.extend(chunk[:OUTPUT_LIMIT - len(output)])
                if len(output) == OUTPUT_LIMIT:
                    status = "output_limit"
                    break
            else:
                status = "ok" if await process.wait() == 0 else "failed"
    except TimeoutError:
        status = "timeout"
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.communicate()
    return Result(status, output.decode("utf-8", errors="replace"))


class PythonSandbox:
    def __init__(self):
        self.argv: list[str] | None = None

    @property
    def available(self) -> bool:
        return self.argv is not None

    async def probe(self) -> None:
        self.argv = None
        if os.getenv("ENABLE_PYTHON_SANDBOX", "0") != "1" or not (argv := command()):
            return
        result = await execute(argv, PROBE, deadline=4)
        if result == Result("ok", "openlens-isolation-v1\n"):
            self.argv = argv

    async def run(self, code: str) -> Result:
        if not self.argv or not memory_headroom():
            return Result("unavailable")
        if not code.strip() or len(code.encode("utf-8")) > CODE_LIMIT:
            return Result("invalid")
        return await execute(self.argv, code)
