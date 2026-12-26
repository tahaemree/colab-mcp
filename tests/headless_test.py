import asyncio
import sys
from unittest.mock import AsyncMock, Mock

import pytest
from fastmcp.exceptions import ToolError

from colab_mcp import headless
from colab_mcp.overnight import Overnight


@pytest.mark.asyncio
async def test_invalid_session():
    with pytest.raises(ToolError, match="existing"):
        await Overnight(None).run_overnight("true", "demo", "--help")


@pytest.mark.asyncio
async def test_missing_ack(monkeypatch):
    async def launch(*args, **kwargs):
        proc = Mock()
        proc.stdout = asyncio.StreamReader()
        proc.stdout.feed_data(b'COLAB_JOB {"job_id":"other","status":"running"}\n')
        proc.stdout.feed_eof()
        proc.wait = AsyncMock()
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    with pytest.raises(ToolError, match="Do not resubmit"):
        await Overnight(None).run_overnight("true", "demo", "night")


@pytest.mark.asyncio
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX CLI stub")
async def test_cli(tmp_path, monkeypatch):
    cli = tmp_path / "colab"
    cli.write_text(
        """#!/usr/bin/env python3
import sys
from pathlib import Path
args = sys.argv[1:]
assert args[1:3] == ['-s', 'night']
if args[0] == 'exec':
    assert args[3:6] == ['--timeout', '0', '-f']
    code = Path(args[6]).read_text()
    compile(code, 'remote', 'exec')
    assert 'echo café' in code
    print('COLAB_JOB {"job_id":"demo","status":"running"}', flush=True)
elif args[0] == 'download':
    assert args[3] == '/content/drive/MyDrive/ColabJobs/demo/state.json'
    Path(args[4]).write_text('{"job_id":"demo","status":"completed"}')
""",
        encoding="utf-8",
    )
    cli.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    tools = Overnight(None)
    start = await tools.run_overnight("echo café", "demo", "night")
    assert start["last_report"]["status"] == "running"
    end = await tools.overnight_status("demo", cli_session="night")
    assert end["last_report"]["status"] == "completed"
    await asyncio.gather(*headless._pending)
