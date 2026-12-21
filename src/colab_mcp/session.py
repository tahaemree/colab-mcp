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
from collections.abc import AsyncIterator
import contextlib
from contextlib import AsyncExitStack
import re
import time
from urllib.parse import urlsplit
from uuid import uuid4
from fastmcp import Client
from fastmcp.exceptions import ToolError
from colab_mcp.offline import offline_tools
from fastmcp.client.transports import ClientTransport
from fastmcp.dependencies import CurrentContext
from fastmcp.server.context import Context
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.server.middleware.tool_injection import ToolInjectionMiddleware
from fastmcp.server.proxy import FastMCPProxy
from fastmcp.tools.tool import Tool, ToolResult
from mcp.client.session import ClientSession
from mcp.types import TextContent
import webbrowser

from colab_mcp.websocket_server import ColabWebSocketServer, COLAB, SCRATCH_PATH

UI_CONNECTION_TIMEOUT = 60.0  # secs

FE_CONNECTED_KEY = "fe_connected"
PROXY_TOKEN_KEY = "proxy_token"
PROXY_PORT_KEY = "proxy_port"
INJECTED_TOOL_NAME = "open_colab_browser_connection"


class ColabTransport(ClientTransport):
    def __init__(self, wss: ColabWebSocketServer):
        self.wss = wss

    @contextlib.asynccontextmanager
    async def connect_session(self, **session_kwargs) -> AsyncIterator[ClientSession]:
        async with ClientSession(
            self.wss.read_stream, self.wss.write_stream, **session_kwargs
        ) as session:
            yield session

    def __repr__(self) -> str:
        return "<ColabSessionProxyTransport>"


class ColabProxyClient:
    def __init__(self, wss: ColabWebSocketServer):
        self.wss = wss
        self.stubbed_mcp_client = Client(offline_tools())
        self.proxy_mcp_client: Client | None = None
        self._ready = asyncio.Event()
        self.wss.run_session = self.run_session
        self.run_task: asyncio.Task | None = None
        self.run_info = {}

    async def start_cell_run(self, cellId: str) -> dict:
        """Start one long cell run. Poll cell_run_status with its run_id. Never retry blindly."""
        if not self.is_connected():
            raise ToolError("Call open_colab_browser_connection first.")
        if self.run_task and not self.run_task.done():
            raise ToolError("A tracked run is pending. Check cell_run_status.")
        self.run_info = {"run_id": uuid4().hex, "cellId": cellId, "status": "pending"}
        self.started = time.monotonic()
        self.run_task = asyncio.create_task(
            self._run_cell(self.proxy_mcp_client, cellId)
        )
        return dict(self.run_info)

    async def _run_cell(self, client, cell_id):
        try:
            result = await client.call_tool_mcp("run_code_cell", {"cellId": cell_id})
            data = result.structuredContent or {}
            failed = result.isError or any(
                output.get("output_type") == "error"
                for output in data.get("outputs", [])
            )
            self.run_info.update(
                status="error" if failed else "completed",
                result=data
                or [
                    block.model_dump(mode="json", exclude_none=True)
                    for block in result.content
                ],
            )
        except Exception:
            self.run_info.update(
                status="unknown", message="Check Colab outputs before retrying."
            )
        finally:
            self.run_info["elapsed_seconds"] = round(time.monotonic() - self.started, 2)

    async def cell_run_status(self, run_id: str | None = None) -> dict:
        """Latest tracked call. Pending includes queue time. Inspect the result for Python errors."""
        if run_id and run_id != self.run_info.get("run_id"):
            raise ToolError("Unknown or superseded run ID.")
        if not self.run_info:
            return {"status": "idle"}
        if self.run_info["status"] == "pending":
            return dict(
                self.run_info, elapsed_seconds=round(time.monotonic() - self.started, 2)
            )
        return dict(self.run_info)

    def is_connected(self):
        return self.wss.connection_live.is_set() and self.proxy_mcp_client is not None

    async def await_proxy_connection(self):
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._ready.wait(), timeout=UI_CONNECTION_TIMEOUT)

    def client_factory(self):
        if self.is_connected():
            return self.proxy_mcp_client
        # return a client mapped to a stubbed mcp server if there is no session proxy
        return self.stubbed_mcp_client

    async def run_session(self):
        # The socket handler cancels this task on disconnect, including during setup.
        async with Client(ColabTransport(self.wss)) as client:
            self.proxy_mcp_client = client
            self._ready.set()
            try:
                await asyncio.Future()
            finally:
                self._ready.clear()
                self.proxy_mcp_client = None
                if self.run_task:
                    self.run_task.cancel()
                    await asyncio.gather(self.run_task, return_exceptions=True)
                    self.run_task = None
                    self.run_info = {}


class ColabProxyMiddleware(Middleware):
    def __init__(self, proxy_client: ColabProxyClient):
        self.proxy_client = proxy_client
        self.last_message_connected = self.proxy_client.is_connected()

    async def on_message(self, context: MiddlewareContext, call_next):
        """
        Check for a change to Colab session connectivity on any communication with this MCP server and
        notify the client when the connectivity status has changed.
        """
        context.fastmcp_context.set_state(
            FE_CONNECTED_KEY, self.proxy_client.is_connected()
        )
        context.fastmcp_context.set_state(PROXY_TOKEN_KEY, self.proxy_client.wss.token)
        context.fastmcp_context.set_state(PROXY_PORT_KEY, self.proxy_client.wss.port)

        result = await call_next(context)

        connected = self.proxy_client.is_connected()
        connection_state_changed = connected != self.last_message_connected
        self.last_message_connected = connected
        if connection_state_changed:
            await context.fastmcp_context.send_tool_list_changed()

        return result

    async def on_call_tool(self, context, call_next):
        result = await call_next(context)
        if context.message.name != INJECTED_TOOL_NAME:
            return result
        if result.structured_content == {"result": True}:
            return result
        # if the tool call was for open_colab_browser_connection and there is no existing connection, try to await full connection
        await context.fastmcp_context.report_progress(
            progress=1, total=3, message="The user is not connected to the Colab UI"
        )
        await context.fastmcp_context.report_progress(
            progress=2,
            total=3,
            message="Waiting for user to connect in Colab - will wait for 60s",
        )
        await self.proxy_client.await_proxy_connection()
        if self.proxy_client.is_connected():
            await context.fastmcp_context.report_progress(
                progress=3, total=3, message="The Colab UI is successfully connected!"
            )
            return ToolResult(
                content=[TextContent(type="text", text="true")],
                structured_content={"result": True},
            )
        else:
            await context.fastmcp_context.report_progress(
                progress=3,
                total=3,
                message="Timeout while waiting for the user to connect.",
            )
            return ToolResult(
                content=[TextContent(type="text", text="false")],
                structured_content={"result": False},
            )


def notebook_path(notebook: str | None) -> str:
    if notebook is None:
        return SCRATCH_PATH
    if re.fullmatch(r"[a-zA-Z0-9_-]+", notebook):
        return "/drive/" + notebook
    url = urlsplit(notebook)
    if url.scheme == "https" and url.netloc in (
        "colab.research.google.com",
        "colab.google.com",
    ):
        if re.fullmatch(r"/drive/[a-zA-Z0-9_-]+", url.path):
            return url.path
        if re.fullmatch(
            r"/github/[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+/blob/[a-zA-Z0-9_./-]+[.]ipynb",
            url.path,
        ) and not {"..", "."}.intersection(url.path.split("/")):
            return url.path
    raise ToolError(
        "Use a Drive file ID or an HTTPS Colab /drive/ or /github/ notebook URL."
    )


async def check_session_proxy_tool_fn(
    ctx: Context = CurrentContext(), notebook: str | None = None
) -> bool:
    fe_connected = ctx.get_state(FE_CONNECTED_KEY)
    token = ctx.get_state(PROXY_TOKEN_KEY)
    port = ctx.get_state(PROXY_PORT_KEY)
    if fe_connected:
        if notebook is not None:
            raise ToolError(
                "Close the connected Colab tab before selecting a notebook."
            )
        return True
    url = f"{COLAB}{notebook_path(notebook)}#mcpProxyToken={token}&mcpProxyPort={port}"
    if not await asyncio.to_thread(webbrowser.open_new, url):
        raise RuntimeError(
            "Could not open Colab. Check your default browser and retry."
        )
    return False


async def colab_status(ctx: Context = CurrentContext()) -> bool:
    """Check whether Colab is connected without opening a browser. If false, call open_colab_browser_connection."""
    return ctx.get_state(FE_CONNECTED_KEY)


check_session_proxy_tool = Tool.from_function(
    fn=check_session_proxy_tool_fn,
    name=INJECTED_TOOL_NAME,
    description="Connect to Colab. Pass notebook as a Drive ID or Colab notebook URL, or omit for a scratchpad. Returns true once connected.",
)


class ColabSessionProxy:
    def __init__(self):
        self._exit_stack = AsyncExitStack()
        self.proxy_server: FastMCPProxy | None = None
        # list order matters, see: https://gofastmcp.com/servers/middleware#multiple-middleware
        self.middleware: list[Middleware] = []
        self.wss: ColabWebSocketServer | None = None

    async def start_proxy_server(self):
        self.wss = await self._exit_stack.enter_async_context(ColabWebSocketServer())
        proxy_client = ColabProxyClient(self.wss)
        self.proxy_server = FastMCPProxy(
            client_factory=proxy_client.client_factory,
            instructions="Connects to a user's Google Colab session in a browser and allows for interactions with their Google Colab notebook",
        )
        # ColabProxyMiddleware must be first because it sets the fe_connected state
        self.middleware.append(ColabProxyMiddleware(proxy_client))
        self.middleware.append(
            ToolInjectionMiddleware(
                tools=[
                    check_session_proxy_tool,
                    Tool.from_function(fn=colab_status),
                    Tool.from_function(fn=proxy_client.start_cell_run),
                    Tool.from_function(fn=proxy_client.cell_run_status),
                ]
            )
        )

    async def cleanup(self):
        await self._exit_stack.aclose()
