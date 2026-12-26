import asyncio
import json
import sys
from unittest.mock import AsyncMock, Mock

import pytest
from fastmcp.exceptions import ToolError

from colab_mcp.overnight import Overnight


def proxy():
    item = Mock(
        target="/drive/notebook",
        run_task=None,
        start_cell_run=AsyncMock(return_value={"status": "pending"}),
    )
    item.runtime.runtime_id = "test-boot"
    item.runtime.execute = AsyncMock(return_value=True)
    item.runtime.client.return_value.call_tool = AsyncMock(
        return_value=Mock(structured_content={"newCellId": "overnight"})
    )
    return item


@pytest.mark.asyncio
async def test_launch_guards():
    item = proxy()
    tools = Overnight(item)
    with pytest.raises(ToolError):
        await tools.run_overnight("echo test", "../foo")
    item.target = "/notebooks/empty.ipynb"
    with pytest.raises(ToolError, match="saved private"):
        await tools.run_overnight("echo test", "safe")
    item.target = "/drive/notebook"
    item.runtime.execute.side_effect = ToolError("Mount Google Drive first")
    with pytest.raises(ToolError, match="Mount"):
        await tools.run_overnight("echo test", "safe")
    item.start_cell_run.assert_not_called()
    item.runtime.client.return_value.call_tool.assert_not_called()


@pytest.mark.asyncio
async def test_report_after_reconnect():
    item = proxy()
    cell = {"source": ["# Colab MCP overnight: demo\n"], "id": "a"}
    state = {
        "job_id": "demo",
        "status": "completed",
        "boot_id": "old-boot",
        "exit_code": 0,
    }
    output = {"text": ["COLAB_JOB " + json.dumps(state) + "\n"]}
    item.runtime.client.return_value.call_tool.side_effect = [
        Mock(structured_content={"cells": [cell]}),
        Mock(structured_content={"cells": [dict(cell, outputs=[output])]}),
    ]
    tools = Overnight(item)
    assert (await tools.overnight_status("demo"))["last_report"] == state
    item.runtime.execute.assert_not_called()
    item.runtime.execute.return_value = state
    assert not (await tools.overnight_status("demo", from_drive=True))["same_runtime"]
    item.start_cell_run.assert_not_called()


@pytest.mark.skipif(
    sys.platform != "linux", reason="Run the actual generated Linux cell with Bash"
)
@pytest.mark.asyncio
async def test_detached_cell_and_duplicate_guard(tmp_path):
    item = proxy()
    cmd = 'sleep 1; echo rendered > "$COLAB_JOB_DIR/result"; echo success'
    await Overnight(item).run_overnight(cmd, "demo")
    cell = item.runtime.client.return_value.call_tool.call_args.args[1]["code"]
    item.start_cell_run.assert_awaited_once_with("overnight")
    drive = tmp_path / "MyDrive"
    drive.mkdir()
    boot = tmp_path / "boot"
    boot.write_text("test-boot")
    script = tmp_path / "cell.py"
    script.write_text(
        cell.replace("/content/drive/MyDrive", str(drive))
        .replace('os.path.ismount("/content/drive")', 'os.path.ismount("/")')
        .replace("/proc/sys/kernel/random/boot_id", str(boot))
    )
    folder = drive / "ColabJobs" / "demo"

    async def execute():
        return await asyncio.create_subprocess_exec(
            sys.executable,
            str(script),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

    process = await execute()
    assert b'"running"' in await asyncio.wait_for(process.stdout.readline(), 5)
    del item
    duplicate = await execute()
    _, err = await duplicate.communicate()
    assert b"FileExistsError" in err
    await asyncio.wait_for(process.communicate(), 10)
    assert process.returncode == 0
    assert json.loads((folder / "state.json").read_text())["status"] == "completed"
    assert (folder / "result").read_text().strip() == "rendered"
    assert (folder / "output.log").read_text().strip() == "success"
    boot.write_text("new-boot")
    replaced = await execute()
    _, err = await replaced.communicate()
    assert b"RUNTIME_REPLACED" in err
