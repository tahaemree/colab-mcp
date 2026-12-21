import asyncio
import hashlib
from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastmcp.exceptions import ToolError

from colab_mcp.runtime import RuntimeTools
from colab_mcp.session import ColabProxyClient


@pytest.mark.asyncio
async def test_reopen_only_after_disconnect():
    server = Mock(connection_live=asyncio.Event(), token="abc", port=1234)
    proxy = ColabProxyClient(server)
    proxy.target = "/drive/abc"
    proxy.auto_reconnect = True
    with (
        patch("colab_mcp.session.asyncio.sleep", new_callable=AsyncMock),
        patch("webbrowser.open_new") as browser,
    ):
        server.connection_live.set()
        await proxy.reopen()
        browser.assert_not_called()
        server.connection_live.clear()
        await proxy.reopen()
        browser.assert_called_once_with(proxy.connection_url())


@pytest.mark.asyncio
async def test_runtime_error_removes_only_helper_cell():
    client = AsyncMock()
    client.call_tool.side_effect = [
        Mock(structured_content={"newCellId": "helper"}),
        Mock(
            structured_content={
                "outputs": [
                    {"output_type": "error", "ename": "RuntimeError", "evalue": "oops"}
                ]
            }
        ),
        Mock(),
    ]
    with pytest.raises(ToolError, match="oops"):
        await RuntimeTools(Mock()).execute(client, "raise RuntimeError('oops')")
    client.call_tool.assert_awaited_with("delete_cell", {"cellId": "helper"})


@pytest.mark.asyncio
async def test_upload_scope(tmp_path, monkeypatch):
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    (tmp_path / "outside").write_bytes(b"private")
    runtime = RuntimeTools(Mock())
    with pytest.raises(ToolError):
        await runtime.upload_file("../../outside", AsyncMock())


@pytest.mark.asyncio
async def test_chunked_upload_and_collision(tmp_path, monkeypatch):
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    folder = tmp_path / "Downloads" / "ColabUploads"
    folder.mkdir(parents=True)
    data = b"a" * (2 * 1024 * 1024 + 1)
    (folder / "test.bin").write_bytes(data)
    runtime = RuntimeTools(Mock())

    async def local_cell(client, code):
        import json

        output = []
        exec(  # noqa: S102 - exercise the generated cell with synthetic data in tmp_path
            code.replace("/content", tmp_path.as_posix()),
            {"print": output.append},
        )
        return json.loads(output[0])

    runtime.execute = local_cell
    ctx = AsyncMock()
    result = await runtime.upload_file("test.bin", ctx)
    assert result["sha256"] == hashlib.sha256(data).hexdigest()
    assert (tmp_path / "test.bin").read_bytes() == data
    assert ctx.report_progress.await_count == 2
    with pytest.raises(FileExistsError):
        await runtime.upload_file("test.bin", ctx)

    original = tmp_path / "test.bin"
    original.rename(tmp_path / ("test.bin.upload-" + result["sha256"]))
    resumed = await runtime.upload_file("test.bin", ctx)
    assert resumed["resumed_bytes"] == len(data)
    local = tmp_path / "Downloads" / "ColabDownloads"
    local.mkdir()
    (local / (".partial-" + result["sha256"])).write_bytes(data[: len(data) - 100])
    download = await runtime.download_file("/content/test.bin", ctx)
    assert download["resumed_bytes"] == len(data) - 100
    assert (local / "test.bin").read_bytes() == data
    with pytest.raises(ToolError):
        await runtime.download_file("/content/test.bin", ctx)
    nested = folder / "files"
    nested.mkdir()
    sample = nested / "x"
    sample.write_bytes(b"one")
    assert (await runtime.upload_folder("files", ctx=ctx))["uploaded"] == 1
    assert (await runtime.sync_folder("files", ctx=ctx))["unchanged"] == 1
    sample.write_bytes(b"two")
    assert (await runtime.sync_folder("files", ctx=ctx))["conflict"] == 1
    assert (await runtime.sync_folder("files", replace=True, ctx=ctx))["uploaded"] == 1
    assert (tmp_path / "files" / "x").read_bytes() == b"two"
