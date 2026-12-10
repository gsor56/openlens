import asyncio
import os
import sys
import unittest
from unittest.mock import AsyncMock, patch

from backend import server
from backend.tools import python_sandbox


class PythonSandboxTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_or_failed_probe_never_executes_user_program(self):
        sandbox = python_sandbox.PythonSandbox()
        with patch.dict(os.environ, {"ENABLE_PYTHON_SANDBOX": "1"}), \
             patch.object(python_sandbox, "command", return_value=["unusable"]), \
             patch.object(python_sandbox, "execute", new=AsyncMock(return_value=python_sandbox.Result("failed", "namespace denied"))) as execute:
            await sandbox.probe()
            self.assertFalse(sandbox.available)
            self.assertEqual(await sandbox.run("print(6 * 7)"), python_sandbox.Result("unavailable"))
            execute.assert_awaited_once()

    async def test_capture_strips_environment_and_bounds_merged_output(self):
        with patch.dict(os.environ, {"KAGGLE_API_TOKEN": "fake-fixture-only"}):
            run = await python_sandbox.execute([sys.executable, "-c",
                "import os; print(os.environ.get('KAGGLE_API_TOKEN')); print(input())"], "42")
        self.assertEqual(run.status, "ok")
        self.assertEqual(run.output.splitlines(), ["None", "42"])
        noisy = await python_sandbox.execute([sys.executable, "-u", "-c", "import sys; sys.stderr.write('x'*40000)"], "")
        self.assertEqual(noisy.status, "output_limit")
        self.assertEqual(len(noisy.output.encode()), 8192)

    async def test_subprocess_wall_timeout(self):
        result = await asyncio.wait_for(python_sandbox.execute(
            [sys.executable, "-c", "import time; time.sleep(60)"], "", deadline=.1), 3)
        self.assertEqual(result.status, "timeout")

    async def test_tool_actions_must_be_available_bounded_and_new(self):
        action = server.AgentDecision(action="run_python", args=server.AgentArgs(code="print(42)"))
        run = server.AgentRun(None)
        self.assertFalse(server.available_action(run, action))
        run.python_enabled = True
        self.assertTrue(server.available_action(run, action))
        run.attempted.add(("python", action.args.code))
        self.assertFalse(server.available_action(run, action))
        run.attempted.clear()
        run.python_runs = python_sandbox.MAX_RUNS
        self.assertFalse(server.available_action(run, action))

    @unittest.skipUnless(sys.platform == "linux" and os.getenv("ENABLE_PYTHON_SANDBOX") == "1", "requires an enabled Linux host")
    async def test_real_isolation_only_when_the_host_passes_the_probe(self):
        sandbox = python_sandbox.PythonSandbox()
        await sandbox.probe()
        if not sandbox.available and os.getenv("REQUIRE_PYTHON_SANDBOX") != "1":
            self.skipTest("Linux host denied bubblewrap/seccomp isolation")
        self.assertTrue(sandbox.available)
        outcome = await sandbox.run("from pathlib import Path\np=Path('/work/scratch')\np.write_text('42')\nprint(p.read_text())")
        self.assertEqual(outcome, python_sandbox.Result("ok", "42\n"))
        next_run = await sandbox.run("from pathlib import Path\nprint(Path('/work/scratch').exists())")
        self.assertEqual(next_run, python_sandbox.Result("ok", "False\n"))
