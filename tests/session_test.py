# Copyright 2026 Google Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import asyncio
from colab_mcp import session
from fastmcp import FastMCP
from fastmcp.server.middleware import MiddlewareContext
import pytest
from unittest.mock import patch, AsyncMock, Mock


@pytest.fixture(autouse=True)
def mock_webbrowser(monkeypatch):
    import webbrowser

    mock_open = Mock()
    monkeypatch.setattr(webbrowser, "open_new", mock_open)
    return mock_open


@pytest.fixture
def mock_wss():
    """Provides a mock ColabWebSocketServer instance."""
    return MockColabWebSocketServer()


class MockColabWebSocketServer:
    def __init__(self):
        self.connection_live = asyncio.Event()
        self.read_stream = AsyncMock()
        self.write_stream = AsyncMock()
        self.token = "test-token"
        self.port = 1234

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass


@pytest.fixture
def mock_proxy_client(mock_wss):
    client = Mock(spec=session.ColabProxyClient)
    client.wss = mock_wss
    client.is_connected.return_value = False
    return client


class TestColabProxyMiddleware:
    @pytest.mark.asyncio
    async def test_connection_live(self, mock_proxy_client):
        """Tests connection state change from disconnected to connected."""
        middleware = session.ColabProxyMiddleware(mock_proxy_client)
        mock_proxy_client.is_connected.return_value = True
        context = Mock(spec=MiddlewareContext)
        context.fastmcp_context.set_state = Mock()
        context.fastmcp_context.send_tool_list_changed = AsyncMock()
        call_next = AsyncMock()

        await middleware.on_message(context, call_next)

        call_next.assert_called_once_with(context)
        context.fastmcp_context.set_state.assert_any_call("fe_connected", True)
        context.fastmcp_context.set_state.assert_any_call("proxy_token", "test-token")
        context.fastmcp_context.set_state.assert_any_call("proxy_port", 1234)
        assert middleware.last_message_connected is True
        context.fastmcp_context.send_tool_list_changed.assert_called_once()

    @pytest.mark.asyncio
    async def test_connection_not_live(self, mock_proxy_client):
        """Tests connection state change from connected to disconnected."""
        mock_proxy_client.is_connected.return_value = True
        middleware = session.ColabProxyMiddleware(mock_proxy_client)
        mock_proxy_client.is_connected.return_value = False
        context = Mock(spec=MiddlewareContext)
        context.fastmcp_context.set_state = Mock()
        context.fastmcp_context.send_tool_list_changed = AsyncMock()
        call_next = AsyncMock()

        await middleware.on_message(context, call_next)

        call_next.assert_called_once_with(context)
        context.fastmcp_context.set_state.assert_any_call("fe_connected", False)
        assert middleware.last_message_connected is False
        context.fastmcp_context.send_tool_list_changed.assert_called_once()

    @pytest.mark.asyncio
    async def test_no_connection_change(self, mock_proxy_client):
        """Tests no connection state change."""
        mock_proxy_client.is_connected.return_value = True
        middleware = session.ColabProxyMiddleware(mock_proxy_client)
        context = Mock(spec=MiddlewareContext)
        context.fastmcp_context.set_state = Mock()
        context.fastmcp_context.send_tool_list_changed = AsyncMock()
        call_next = AsyncMock()

        await middleware.on_message(context, call_next)

        call_next.assert_called_once_with(context)
        context.fastmcp_context.set_state.assert_any_call("fe_connected", True)
        assert middleware.last_message_connected is True
        context.fastmcp_context.send_tool_list_changed.assert_not_called()

    @pytest.mark.asyncio
    async def test_on_call_tool_await_connection(self, mock_proxy_client):
        middleware = session.ColabProxyMiddleware(mock_proxy_client)
        context = Mock()
        context.fastmcp_context.report_progress = AsyncMock()
        context.message.name = session.INJECTED_TOOL_NAME
        mock_proxy_client.is_connected.return_value = True
        mock_proxy_client.await_proxy_connection = AsyncMock()
        call_next = AsyncMock()

        result = await middleware.on_call_tool(context, call_next)

        mock_proxy_client.await_proxy_connection.assert_called_once()
        context.fastmcp_context.report_progress.assert_called()
        assert result.structured_content == {"result": True}

    @pytest.mark.asyncio
    async def test_on_call_tool_timeout(self, mock_proxy_client):
        middleware = session.ColabProxyMiddleware(mock_proxy_client)
        context = Mock()
        context.fastmcp_context.report_progress = AsyncMock()
        context.message.name = session.INJECTED_TOOL_NAME
        mock_proxy_client.is_connected.return_value = False
        mock_proxy_client.await_proxy_connection = AsyncMock()
        call_next = AsyncMock()

        result = await middleware.on_call_tool(context, call_next)

        mock_proxy_client.await_proxy_connection.assert_called_once()
        assert result.structured_content == {"result": False}


class TestCheckSessionProxyToolFn:
    @pytest.mark.asyncio
    async def test_connected(self):
        ctx = Mock()
        ctx.get_state.side_effect = (
            lambda k: True if k == session.FE_CONNECTED_KEY else None
        )
        assert await session.check_session_proxy_tool_fn(ctx) is True

    @pytest.mark.asyncio
    async def test_disconnected(self, mock_webbrowser):
        ctx = Mock()

        def get_state(k):
            if k == session.FE_CONNECTED_KEY:
                return False
            if k == session.PROXY_TOKEN_KEY:
                return "test-token"
            if k == session.PROXY_PORT_KEY:
                return 1234
            return None

        ctx.get_state.side_effect = get_state
        assert await session.check_session_proxy_tool_fn(ctx) is False
        mock_webbrowser.assert_called_once()
        args, _ = mock_webbrowser.call_args
        assert "mcpProxyToken=test-token" in args[0]
        assert "mcpProxyPort=1234" in args[0]


class TestColabProxyClient:
    def test_is_connected(self, mock_wss):
        client = session.ColabProxyClient(mock_wss)
        assert client.is_connected() is False
        mock_wss.connection_live.set()
        assert client.is_connected() is False
        client.proxy_mcp_client = Mock()
        assert client.is_connected() is True

    def test_client_factory_connection_live(self, mock_wss):
        mock_wss.connection_live.set()
        client = session.ColabProxyClient(mock_wss)
        client.proxy_mcp_client = Mock()

        assert client.client_factory() is client.proxy_mcp_client

    def test_client_factory_connection_not_live(self, mock_wss):
        client = session.ColabProxyClient(mock_wss)
        assert client.client_factory() is client.stubbed_mcp_client

    @pytest.mark.asyncio
    async def test_await_proxy_connection(self, mock_wss):
        client = session.ColabProxyClient(mock_wss)
        client._ready.set()
        await client.await_proxy_connection()
        assert client._ready.is_set()

    @pytest.mark.asyncio
    @patch("colab_mcp.session.Client")
    async def test_start_proxy_client(self, mock_client, mock_wss):
        mock_client.return_value.__aenter__ = AsyncMock()
        client = session.ColabProxyClient(mock_wss)
        mock_wss.connection_live.set()
        task = asyncio.create_task(mock_wss.run_session())
        await asyncio.wait_for(client.await_proxy_connection(), timeout=1)
        assert client.is_connected()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not client.is_connected()
        mock_client.return_value.__aexit__.assert_awaited_once()


class TestColabTransport:
    @pytest.mark.asyncio
    @patch("colab_mcp.session.ClientSession")
    async def test_connect_session(self, mock_client_session, mock_wss):
        transport = session.ColabTransport(mock_wss)
        mock_client_session.return_value.__aenter__ = AsyncMock()
        async with transport.connect_session(foo="bar") as client_session:
            assert (
                client_session
                == mock_client_session.return_value.__aenter__.return_value
            )

        mock_client_session.assert_called_once_with(
            mock_wss.read_stream, mock_wss.write_stream, foo="bar"
        )


class TestColabSessionProxy:
    @pytest.mark.asyncio
    @patch("colab_mcp.session.ToolInjectionMiddleware")
    @patch("colab_mcp.session.ColabWebSocketServer")
    @patch("colab_mcp.session.ColabProxyMiddleware")
    async def test_start_proxy_server(
        self,
        mock_colab_proxy_middleware,
        mock_colab_web_socket_server,
        mock_tool_injection_middleware,
    ):
        mock_colab_web_socket_server.return_value.__aenter__ = AsyncMock()
        proxy = session.ColabSessionProxy()
        await proxy.start_proxy_server()
        assert proxy.proxy_server is not None
        mock_colab_proxy_middleware.assert_called_once()
        mock_tool_injection_middleware.assert_called_once()

    @pytest.mark.asyncio
    async def test_cleanup(self):
        proxy = session.ColabSessionProxy()
        proxy._exit_stack = AsyncMock()
        await proxy.cleanup()
        proxy._exit_stack.aclose.assert_called_once()


@pytest.mark.asyncio
async def test_browser_launch_failure(mock_webbrowser):
    mock_webbrowser.return_value = False
    ctx = Mock()
    ctx.get_state.return_value = False
    with pytest.raises(RuntimeError, match="default browser"):
        await session.check_session_proxy_tool_fn(ctx)


@pytest.mark.asyncio
async def test_status_without_browser(mock_webbrowser):
    proxy = session.ColabSessionProxy()
    await proxy.start_proxy_server()
    try:
        app = FastMCP()
        app.mount(proxy.proxy_server)
        for middleware in proxy.middleware:
            app.add_middleware(middleware)
        async with session.Client(app) as client:
            assert "colab_status" in {tool.name for tool in await client.list_tools()}
            result = await client.call_tool("colab_status")
            assert result.structured_content == {"result": False}
            mock_webbrowser.assert_not_called()
    finally:
        await proxy.cleanup()


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, session.SCRATCH_PATH),
        ("file_12-3", "/drive/file_12-3"),
        (
            "https://colab.research.google.com/drive/abc?usp=sharing#scrollTo=x",
            "/drive/abc",
        ),
        (
            "https://colab.google.com/github/a/b/blob/main/c.ipynb",
            "/github/a/b/blob/main/c.ipynb",
        ),
    ],
)
def test_notebook_path(value, expected):
    assert session.notebook_path(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "https://example.org/drive/abc",
        "https://colab.google.com/drive/../abc",
        "http://colab.google.com/drive/abc",
        "https://colab.google.com/github/a/b/blob/../c.ipynb",
    ],
)
def test_invalid_notebook(value):
    with pytest.raises(session.ToolError):
        session.notebook_path(value)


@pytest.mark.asyncio
async def test_initial_inventory(mock_wss):
    proxy = session.ColabProxyClient(mock_wss)
    async with proxy.client_factory() as client:
        assert {t.name for t in await client.list_tools()} == {
            "get_cells",
            "run_code_cell",
            "move_cell",
            "update_cell",
            "add_text_cell",
            "add_code_cell",
            "delete_cell",
        }
        result = await client.call_tool_mcp("get_cells", {})
        assert (
            result.isError and "open_colab_browser_connection" in result.content[0].text
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "output,expected", [("stream", "completed"), ("error", "error")]
)
async def test_tracked_run(mock_wss, output, expected):
    proxy = session.ColabProxyClient(mock_wss)
    assert await proxy.cell_run_status() == {"status": "idle"}
    with pytest.raises(session.ToolError):
        await proxy.start_cell_run("abc")
    mock_wss.connection_live.set()
    proxy.proxy_mcp_client = AsyncMock()
    data = {"outputs": [{"output_type": output}]}
    proxy.proxy_mcp_client.call_tool_mcp.return_value = Mock(
        isError=False, structuredContent=data
    )
    job = await proxy.start_cell_run("abc")
    assert (await proxy.cell_run_status(job["run_id"]))["status"] == "pending"
    with pytest.raises(session.ToolError):
        await proxy.start_cell_run("abc")
    with pytest.raises(session.ToolError):
        await proxy.cell_run_status("stale")
    await proxy.run_task
    status = await proxy.cell_run_status(job["run_id"])
    assert status["status"] == expected
    assert status["result"] == data
    assert status["elapsed_seconds"] >= 0
    proxy.proxy_mcp_client.call_tool_mcp.assert_awaited_once_with(
        "run_code_cell", {"cellId": "abc"}
    )
