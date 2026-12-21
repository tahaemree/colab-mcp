import inspect
import sys
from unittest.mock import Mock

import pytest
from fastmcp.exceptions import ToolError

from colab_mcp import remote, worker
from colab_mcp.jobs import Jobs


@pytest.mark.asyncio
async def test_invalid_job():
    with pytest.raises(ToolError):
        await Jobs(Mock()).stop_job("../other")


@pytest.mark.skipif(sys.platform != "linux", reason="Colab supervisor targets Linux")
def test_runtime_jobs(tmp_path, monkeypatch):
    monkeypatch.setattr(remote, "ROOT", tmp_path)
    src = inspect.getsource(worker)
    first = remote.launch("sleep 10", True, src)
    second = remote.launch("echo test; exit 3", True, src)
    assert second["status"] == "queued"
    remote.status(first["id"], stop=True)
    assert remote.status(first["id"], 5)["status"] == "stopped"
    assert remote.status(second["id"], 5)["exit_code"] == 3
    assert remote.jobs(0, 10)["total"] == 2
